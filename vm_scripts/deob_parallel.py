#!/usr/bin/env python3
"""
Multi-process parallel orchestrator with true resume & incremental checkpointing
for PowershellDeobfuscation.exe inside VMware (Windows PowerShell 5.1 / Python 3.9+).

Supports:
  - track-a: Parallel S*.ps1 -> *_deob.ps1 with per-sample resume, timeout kill,
             batch limit, and immediate CSV timing flush.
  - track-b: Parallel --stdin deobfuscation for telemetry_corpus.jsonl with
             per-record JSONL checkpoint (.ckpt.jsonl) so crashes never lose work.
"""

import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from vm_progress import InterruptMonitor, create_progress_bar, kill_proc_tree

DANGER_REGEX = re.compile(
    r"\b(Stop-Computer|Restart-Computer|Checkpoint-Computer|shutdown(?:\.exe)?|"
    r"Win32Shutdown|ExitWindowsEx|SetSuspendState|LockWorkStation|"
    r"Invoke-BSOD|NtRaiseHardError|ZwRaiseHardError|RtlAdjustPrivilege|"
    r"RtlSetProcessIsCritical|ZwSetInformationProcess|Format-Volume|Clear-Disk)\b",
    re.IGNORECASE,
)

HINT_REGEX = re.compile(
    r"(-f\s+['\"]|-f\(|-join|-replace|\[char\]|frombase64string|convertto-securestring|"
    r"securestringtobstr|ptrtostring|gzipstream|deflatestream|`|\bgv\s+)",
    re.IGNORECASE,
)


def _default_workers(requested: int) -> int:
    if requested > 0:
        return requested
    cpu = os.cpu_count() or 2
    return max(2, min(4, cpu))


def _run_deob_file(
    deob_exe: str,
    in_path: Path,
    out_path: Path,
    timeout_sec: int,
    monitor: Optional[InterruptMonitor] = None,
    sandbox_root: Optional[Path] = None,
) -> Tuple[float, int, int, bool]:
    """Run PowershellDeobfuscation.exe <in> <out> inside an isolated cwd sandbox.

    Falls back to `--stdin` when Windows Defender blocks CreateProcess because
    of sensitive keywords in the input path command line (WinError 5).
    """
    if monitor and monitor.stop_event.is_set():
        return 0.0, 0, -1, True
    t0 = time.perf_counter()
    timed_out = 0
    cancelled = False
    rc = -1
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    task_cwd = tempfile.mkdtemp(
        prefix="t_",
        dir=str(sandbox_root) if sandbox_root else None,
    )
    proc = None
    need_stdin_fallback = False
    try:
        proc = subprocess.Popen(
            [str(Path(deob_exe).resolve()), str(in_path.resolve()), str(out_path.resolve())],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            cwd=task_cwd,
            creationflags=creationflags,
        )
    except PermissionError:
        need_stdin_fallback = True
    finally:
        if proc is None:
            shutil.rmtree(task_cwd, ignore_errors=True)

    if need_stdin_fallback:
        if monitor and monitor.stop_event.is_set():
            return (time.perf_counter() - t0) * 1000.0, 0, -1, True
        script_text = in_path.read_text(encoding="utf-8-sig", errors="replace").lstrip("\ufeff")
        out_text, stdin_ms, timed_out, cancelled = _run_deob_stdin(
            deob_exe,
            script_text,
            timeout_sec,
            monitor=monitor,
            sandbox_root=sandbox_root,
        )
        if not cancelled and not timed_out and out_text:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(out_text, encoding="utf-8")
            rc = 0
        return stdin_ms, timed_out, rc, cancelled

    if monitor:
        monitor.track_proc(proc)
    try:
        rc = proc.wait(timeout=timeout_sec)
        if monitor and monitor.stop_event.is_set():
            cancelled = True
    except subprocess.TimeoutExpired:
        if monitor and monitor.stop_event.is_set():
            cancelled = True
        else:
            timed_out = 1
        kill_proc_tree(proc)
        try:
            proc.wait(timeout=2)
        except Exception:
            pass
    finally:
        if monitor:
            monitor.untrack_proc(proc)
        shutil.rmtree(task_cwd, ignore_errors=True)
    if cancelled:
        try:
            if out_path.is_file() and out_path.stat().st_size == 0:
                out_path.unlink()
        except Exception:
            pass
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return elapsed_ms, timed_out, rc, cancelled


def _run_deob_stdin(
    deob_exe: str,
    script_text: str,
    timeout_sec: int,
    monitor: Optional[InterruptMonitor] = None,
    sandbox_root: Optional[Path] = None,
) -> Tuple[str, float, int, bool]:
    """Run PowershellDeobfuscation.exe --stdin inside an isolated cwd sandbox."""
    if monitor and monitor.stop_event.is_set():
        return "", 0.0, 0, True
    t0 = time.perf_counter()
    timed_out = 0
    cancelled = False
    out_text = ""
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    task_cwd = tempfile.mkdtemp(
        prefix="t_",
        dir=str(sandbox_root) if sandbox_root else None,
    )
    try:
        proc = subprocess.Popen(
            [str(Path(deob_exe).resolve()), "--stdin"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=task_cwd,
            creationflags=creationflags,
        )
    except Exception:
        shutil.rmtree(task_cwd, ignore_errors=True)
        raise
    if monitor:
        monitor.track_proc(proc)
    try:
        stdout_bytes, _ = proc.communicate(
            input=(script_text or "").lstrip("\ufeff").encode("utf-8", errors="replace"),
            timeout=timeout_sec,
        )
        if monitor and monitor.stop_event.is_set():
            cancelled = True
        else:
            out_text = stdout_bytes.decode("utf-8", errors="replace").strip()
    except subprocess.TimeoutExpired:
        if monitor and monitor.stop_event.is_set():
            cancelled = True
        else:
            timed_out = 1
        kill_proc_tree(proc)
        try:
            proc.communicate(timeout=2)
        except Exception:
            pass
    except Exception:
        if monitor and monitor.stop_event.is_set():
            cancelled = True
        kill_proc_tree(proc)
    finally:
        if monitor:
            monitor.untrack_proc(proc)
        shutil.rmtree(task_cwd, ignore_errors=True)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return out_text, elapsed_ms, timed_out, cancelled


def _load_track_a_recorded(timing_path: Path) -> Set[Tuple[str, str]]:
    """Read (sample_dir_name, scheme_base) pairs already recorded in deob_timings.csv."""
    recorded: Set[Tuple[str, str]] = set()
    if not timing_path.is_file():
        return recorded
    try:
        with timing_path.open("r", encoding="utf-8", errors="replace", newline="") as fp:
            reader = csv.DictReader(fp)
            for row in reader:
                s = (row.get("sample") or "").strip()
                sch = (row.get("scheme") or "").strip()
                if s and sch:
                    recorded.add((s, sch))
    except Exception:
        pass
    return recorded


def _load_track_a_skip_set(timing_path: Path, max_attempts: int = 2) -> Set[Tuple[str, str]]:
    """Read (sample, scheme) pairs that timed out or failed repeatedly without output."""
    skip: Set[Tuple[str, str]] = set()
    counts: Dict[Tuple[str, str], int] = {}
    if not timing_path.is_file():
        return skip
    try:
        with timing_path.open("r", encoding="utf-8", errors="replace", newline="") as fp:
            reader = csv.DictReader(fp)
            for row in reader:
                s = (row.get("sample") or "").strip()
                sch = (row.get("scheme") or "").strip()
                if not s or not sch:
                    continue
                key = (s, sch)
                if (row.get("timed_out") or "").strip() == "1":
                    skip.add(key)
                counts[key] = counts.get(key, 0) + 1
                if counts[key] >= max_attempts:
                    skip.add(key)
    except Exception:
        pass
    return skip


def _load_track_a_timeouts(timing_path: Path) -> Set[Tuple[str, str]]:
    """Read (sample_dir_name, scheme_base) pairs previously marked timed_out=1."""
    timeouts: Set[Tuple[str, str]] = set()
    if not timing_path.is_file():
        return timeouts
    try:
        with timing_path.open("r", encoding="utf-8", errors="replace", newline="") as fp:
            reader = csv.DictReader(fp)
            for row in reader:
                if (row.get("timed_out") or "").strip() == "1":
                    s = (row.get("sample") or "").strip()
                    sch = (row.get("scheme") or "").strip()
                    if s and sch:
                        timeouts.add((s, sch))
    except Exception:
        pass
    return timeouts


def run_track_a(args: argparse.Namespace) -> int:
    deob_exe = Path(args.deob_exe)
    target_dir = Path(args.target_dir)
    if not deob_exe.is_file():
        print(f"[!] Khong tim thay engine C#: {deob_exe}", file=sys.stderr)
        return 1
    if not target_dir.is_dir():
        print(f"[!] Khong tim thay thu muc: {target_dir}", file=sys.stderr)
        return 0

    timing_path = target_dir.parent / "deob_timings.csv"
    if args.fresh and timing_path.is_file():
        timing_path.unlink()

    recorded_skips = set() if args.retry_timeouts else _load_track_a_skip_set(timing_path)

    all_obf = sorted(
        p for p in target_dir.rglob("S*.ps1") if p.is_file() and not p.name.endswith("_deob.ps1")
    )
    total_found = len(all_obf)
    danger_cache: Dict[Path, bool] = {}

    pending: List[Tuple[Path, Path]] = []
    skipped = 0
    for f in all_obf:
        out_path = f.with_name(f"{f.stem}_deob.ps1")
        if not args.fresh and out_path.is_file() and out_path.stat().st_size > 0:
            skipped += 1
            continue
        if not args.fresh and (f.parent.name, f.stem) in recorded_skips:
            skipped += 1
            continue

        orig_path = f.parent / "original.ps1"
        if orig_path not in danger_cache:
            is_danger = bool(DANGER_REGEX.search(f.parent.name))
            if not is_danger and orig_path.is_file():
                try:
                    txt = orig_path.read_text(encoding="utf-8", errors="replace")
                    is_danger = bool(DANGER_REGEX.search(txt))
                except Exception:
                    is_danger = False
            danger_cache[orig_path] = is_danger
        if danger_cache[orig_path]:
            skipped += 1
            continue

        pending.append((f, out_path))

    if args.max_samples > 0 and len(pending) > args.max_samples:
        pending = pending[: args.max_samples]

    workers = _default_workers(args.workers)
    print(
        f"\n=== TRACK A PARALLEL DEOB ({workers} workers | Timeout: {args.timeout_sec}s/mau) ==="
    )
    print(
        f"Tong S*.ps1: {total_found} | Da xong/bo qua (resume): {skipped} | Can giai roi dot nay: {len(pending)}"
    )

    if not pending:
        print("[+] Khong con mau nao can giai roi them!")
        return 0

    need_header = not timing_path.is_file() or timing_path.stat().st_size == 0
    timing_fp = timing_path.open("a", encoding="utf-8", newline="")
    if need_header:
        timing_fp.write("sample,scheme,bytes,elapsed_ms,timed_out\n")
        timing_fp.flush()

    lock = threading.Lock()
    done_cnt = 0
    to_cnt = 0
    ok_cnt = 0
    t_start = time.perf_counter()
    print("    (Nhấn [Q] hoặc [Ctrl+C] để ngắt an toàn — có thể Resume/Chạy lại từ menu)", flush=True)

    pbar = create_progress_bar(total=len(pending), desc="Deob Track A", unit="mau")
    interrupted = False
    sandbox_root = target_dir.parent / "_deob_sandbox"
    shutil.rmtree(sandbox_root, ignore_errors=True)
    sandbox_root.mkdir(parents=True, exist_ok=True)

    fatal_err: Optional[OSError] = None
    with InterruptMonitor() as monitor:
        def _task(pair: Tuple[Path, Path]) -> Tuple[Path, Path, float, int, bool]:
            in_p, out_p = pair
            ms, is_to, _, was_cancelled = _run_deob_file(
                str(deob_exe), in_p, out_p, args.timeout_sec, monitor=monitor, sandbox_root=sandbox_root
            )
            return in_p, out_p, ms, is_to, was_cancelled

        pool = ThreadPoolExecutor(max_workers=workers)
        futures = []
        try:
            futures = [pool.submit(_task, p) for p in pending]
            for fut in as_completed(futures):
                if monitor.stop_event.is_set():
                    for f_rem in futures:
                        f_rem.cancel()
                    monitor.kill_all()
                    break
                in_p, out_p, ms, is_to, was_cancelled = fut.result()
                if was_cancelled or monitor.stop_event.is_set():
                    for f_rem in futures:
                        f_rem.cancel()
                    monitor.kill_all()
                    break
                size_b = in_p.stat().st_size if in_p.is_file() else 0
                with lock:
                    done_cnt += 1
                    if is_to:
                        to_cnt += 1
                    elif out_p.is_file() and out_p.stat().st_size > 0:
                        ok_cnt += 1
                    elif out_p.is_file() and out_p.stat().st_size == 0:
                        try:
                            out_p.unlink()
                        except Exception:
                            pass
                    timing_fp.write(
                        f"{in_p.parent.name},{in_p.stem},{size_b},{ms:.2f},{is_to}\n"
                    )
                    if done_cnt % 5 == 0 or done_cnt == len(pending):
                        timing_fp.flush()
                    pbar.set_postfix(ok=ok_cnt, to=to_cnt, refresh=False)
                    pbar.update(1)
        except KeyboardInterrupt:
            monitor.trigger("Ctrl+C")
            monitor.kill_all()
        except OSError as exc:
            fatal_err = exc
            for f_rem in futures:
                f_rem.cancel()
            monitor.kill_all()
        finally:
            interrupted = monitor.stop_event.is_set()
            pool.shutdown(wait=not (interrupted or fatal_err is not None), cancel_futures=True)
            pbar.close()
            timing_fp.flush()
            timing_fp.close()
            shutil.rmtree(sandbox_root, ignore_errors=True)

    if fatal_err is not None:
        print(
            f"\n[!] Lỗi hệ thống khi chạy C# deobfuscator: {fatal_err}\n"
            f"    Đã lưu tiến độ {done_cnt}/{len(pending)} mẫu trong đợt (OK: {ok_cnt} | Timeout: {to_cnt}).\n"
            f"    Gợi ý: Kiểm tra Windows Defender / ExclusionPath cho C:\\Light-Weight và PowershellDeobfuscation.exe.",
            file=sys.stderr,
            flush=True,
        )
        return 1

    if interrupted:
        print(
            f"\n[!] Đã ngắt giải rối Track A ({monitor.reason}). "
            f"Đã lưu {done_cnt}/{len(pending)} mẫu trong đợt (OK: {ok_cnt} | Timeout: {to_cnt}).",
            flush=True,
        )
        return 130

    total_sec = int(time.perf_counter() - t_start)
    print(
        f"[+] Xong dot Track A trong {total_sec//60:02d}:{total_sec%60:02d} "
        f"(Thanh cong: {ok_cnt} | Timeout: {to_cnt} | Bo qua truoc do: {skipped})"
    )
    return 0


def _load_ckpt_map(ckpt_path: Path) -> Dict[int, dict]:
    done: Dict[int, dict] = {}
    if not ckpt_path.is_file():
        return done
    with ckpt_path.open("r", encoding="utf-8", errors="replace") as fp:
        for line in fp:
            s = line.strip()
            if not s:
                continue
            try:
                rec = json.loads(s)
                idx = int(rec["_idx"])
                done[idx] = rec
            except Exception:
                continue
    return done


def run_track_b(args: argparse.Namespace) -> int:
    deob_exe = Path(args.deob_exe)
    tel_path = Path(args.telemetry_jsonl)
    if not tel_path.is_file():
        print(f"[!] Khong tim thay {tel_path}")
        return 0
    if not deob_exe.is_file():
        print(f"[!] Khong tim thay {deob_exe}", file=sys.stderr)
        return 1

    ckpt_path = tel_path.with_suffix(".deob.ckpt.jsonl")
    timing_path = tel_path.parent / "deob_telemetry_timings.csv"

    if args.fresh:
        if ckpt_path.is_file():
            ckpt_path.unlink()
        if timing_path.is_file():
            timing_path.unlink()

    raw_records: List[Tuple[int, dict]] = []
    with tel_path.open("r", encoding="utf-8", errors="replace") as fp:
        for idx, ln in enumerate(fp):
            s = ln.strip()
            if not s:
                continue
            try:
                obj = json.loads(s)
                raw_records.append((idx, obj))
            except Exception:
                continue

    total = len(raw_records)
    done_map = _load_ckpt_map(ckpt_path)

    need_header = not timing_path.is_file() or timing_path.stat().st_size == 0
    ckpt_fp = ckpt_path.open("a", encoding="utf-8")
    timing_fp = timing_path.open("a", encoding="utf-8", newline="")
    if need_header:
        timing_fp.write("id,surface,delivery,deob_triggered,elapsed_ms,timed_out\n")
        timing_fp.flush()

    pending_csharp: List[Tuple[int, dict, str]] = []
    static_saved = 0
    resumed_cnt = 0

    for idx, obj in raw_records:
        if idx in done_map:
            resumed_cnt += 1
            continue
        if not args.fresh and obj.get("deob_tier") in ("vmware_csharp", "host_static_unwrap") and "deob_script" in obj:
            obj_out = dict(obj)
            obj_out["_idx"] = idx
            done_map[idx] = obj_out
            resumed_cnt += 1
            continue

        dec_text = str(obj.get("decoded_script") or obj.get("raw_text") or "")
        if HINT_REGEX.search(dec_text) and not DANGER_REGEX.search(dec_text):
            pending_csharp.append((idx, obj, dec_text))
        else:
            obj_out = dict(obj)
            obj_out["deob_script"] = dec_text
            obj_out["deob_tier"] = "host_static_unwrap"
            obj_out["_idx"] = idx
            done_map[idx] = obj_out
            ckpt_fp.write(json.dumps(obj_out, ensure_ascii=False) + "\n")
            timing_fp.write(
                f"{obj.get('id','')},{obj.get('surface','')},{obj.get('delivery','')},0,0.00,0\n"
            )
            static_saved += 1

    ckpt_fp.flush()
    timing_fp.flush()

    workers = _default_workers(args.workers)
    print(
        f"\n=== TRACK B PARALLEL DEOB ({workers} workers | Timeout: {args.timeout_sec}s) ==="
    )
    print(
        f"Tong ban ghi: {total} | Resume tu ckpt: {resumed_cnt} | Static unwrap: {static_saved} | Can C# --stdin: {len(pending_csharp)}"
    )

    if args.max_samples > 0 and len(pending_csharp) > args.max_samples:
        pending_csharp = pending_csharp[: args.max_samples]

    lock = threading.Lock()
    done_cs = 0
    deob_ok = 0
    to_cnt = 0
    interrupted = False
    interrupt_reason = ""

    fatal_err: Optional[OSError] = None
    if pending_csharp:
        print("    (Nhấn [Q] hoặc [Ctrl+C] để ngắt an toàn — có thể Resume/Chạy lại từ menu)", flush=True)
        pbar = create_progress_bar(total=len(pending_csharp), desc="Deob Track B", unit="rec")
        sandbox_root = tel_path.parent / "_deob_sandbox"
        shutil.rmtree(sandbox_root, ignore_errors=True)
        sandbox_root.mkdir(parents=True, exist_ok=True)
        with InterruptMonitor() as monitor:
            def _task_b(item: Tuple[int, dict, str]) -> Tuple[int, dict, str, str, float, int, bool]:
                idx, obj, dec_text = item
                cand, ms, is_to, was_cancelled = _run_deob_stdin(
                    str(deob_exe), dec_text, args.timeout_sec, monitor=monitor, sandbox_root=sandbox_root
                )
                return idx, obj, dec_text, cand, ms, is_to, was_cancelled

            pool = ThreadPoolExecutor(max_workers=workers)
            futures = []
            try:
                futures = [pool.submit(_task_b, it) for it in pending_csharp]
                for fut in as_completed(futures):
                    if monitor.stop_event.is_set():
                        for f_rem in futures:
                            f_rem.cancel()
                        monitor.kill_all()
                        break
                    idx, obj, dec_text, cand, ms, is_to, was_cancelled = fut.result()
                    if was_cancelled or monitor.stop_event.is_set():
                        for f_rem in futures:
                            f_rem.cancel()
                        monitor.kill_all()
                        break
                    out_script = dec_text
                    with lock:
                        done_cs += 1
                        if is_to:
                            to_cnt += 1
                        elif cand:
                            out_script = cand
                            deob_ok += 1
                        obj_out = dict(obj)
                        obj_out["deob_script"] = out_script
                        obj_out["deob_tier"] = "vmware_csharp"
                        obj_out["_idx"] = idx
                        done_map[idx] = obj_out
                        ckpt_fp.write(json.dumps(obj_out, ensure_ascii=False) + "\n")
                        timing_fp.write(
                            f"{obj.get('id','')},{obj.get('surface','')},{obj.get('delivery','')},1,{ms:.2f},{is_to}\n"
                        )
                        if done_cs % 5 == 0 or done_cs == len(pending_csharp):
                            ckpt_fp.flush()
                            timing_fp.flush()
                        pbar.set_postfix(ok=deob_ok, to=to_cnt, refresh=False)
                        pbar.update(1)
            except KeyboardInterrupt:
                monitor.trigger("Ctrl+C")
                monitor.kill_all()
            except OSError as exc:
                fatal_err = exc
                for f_rem in futures:
                    f_rem.cancel()
                monitor.kill_all()
            finally:
                interrupted = monitor.stop_event.is_set()
                interrupt_reason = monitor.reason
                pool.shutdown(wait=not (interrupted or fatal_err is not None), cancel_futures=True)
                pbar.close()
                shutil.rmtree(sandbox_root, ignore_errors=True)

    ckpt_fp.flush()
    ckpt_fp.close()
    timing_fp.flush()
    timing_fp.close()

    if fatal_err is not None:
        print(
            f"\n[!] Lỗi hệ thống khi chạy Track B C# --stdin: {fatal_err}\n"
            f"    Đã lưu checkpoint ({len(done_map)}/{total}) tại {ckpt_path}.",
            file=sys.stderr,
            flush=True,
        )
        return 1

    if interrupted:
        print(
            f"\n[!] Đã ngắt giải rối Track B ({interrupt_reason}). "
            f"Đã lưu checkpoint ({len(done_map)}/{total}) tại {ckpt_path}!",
            flush=True,
        )
        return 130

    if len(done_map) >= total and total > 0:
        tmp_path = tel_path.with_suffix(".jsonl.tmp")
        with tmp_path.open("w", encoding="utf-8") as out_fp:
            for idx, _ in raw_records:
                rec = dict(done_map[idx])
                rec.pop("_idx", None)
                out_fp.write(json.dumps(rec, ensure_ascii=False) + "\n")
        os.replace(tmp_path, tel_path)
        if ckpt_path.is_file():
            try:
                ckpt_path.unlink()
            except Exception:
                pass
        print(
            f"[+] Hoan tat 100% Track B -> {tel_path} (C# --stdin ok: {deob_ok}, Timeout: {to_cnt})"
        )
    else:
        print(
            f"[*] Da luu checkpoint Track B ({len(done_map)}/{total}) tai {ckpt_path} — chay lai de resume phan con lai."
        )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Parallel resumable C# deobfuscation runner")
    sub = parser.add_subparsers(dest="mode", required=True)

    p_a = sub.add_parser("track-a", help="Deobfuscate Track A S*.ps1 in parallel")
    p_a.add_argument("--deob-exe", required=True)
    p_a.add_argument("--target-dir", required=True)
    p_a.add_argument("--timeout-sec", type=int, default=15)
    p_a.add_argument("--workers", type=int, default=0)
    p_a.add_argument("--max-samples", type=int, default=0)
    p_a.add_argument("--fresh", action="store_true")
    p_a.add_argument("--retry-timeouts", action="store_true")

    p_b = sub.add_parser("track-b", help="Deobfuscate Track B telemetry JSONL in parallel")
    p_b.add_argument("--deob-exe", required=True)
    p_b.add_argument("--telemetry-jsonl", required=True)
    p_b.add_argument("--timeout-sec", type=int, default=10)
    p_b.add_argument("--workers", type=int, default=0)
    p_b.add_argument("--max-samples", type=int, default=0)
    p_b.add_argument("--fresh", action="store_true")

    args = parser.parse_args()
    if args.mode == "track-a":
        return run_track_a(args)
    return run_track_b(args)


if __name__ == "__main__":
    raise SystemExit(main())
