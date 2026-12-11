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
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

DANGER_REGEX = re.compile(
    r"\b(Stop-Computer|Restart-Computer|shutdown(?:\.exe)?|Win32Shutdown|ExitWindowsEx)\b",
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


def _kill_proc_tree(proc: subprocess.Popen) -> None:
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
            )
        else:
            proc.kill()
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _run_deob_file(
    deob_exe: str,
    in_path: Path,
    out_path: Path,
    timeout_sec: int,
) -> Tuple[float, int, int]:
    """Run PowershellDeobfuscation.exe <in> <out> with hard timeout & tree kill."""
    t0 = time.perf_counter()
    timed_out = 0
    rc = -1
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    proc = subprocess.Popen(
        [deob_exe, str(in_path), str(out_path)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creationflags,
    )
    try:
        rc = proc.wait(timeout=timeout_sec)
    except subprocess.TimeoutExpired:
        timed_out = 1
        _kill_proc_tree(proc)
        try:
            proc.wait(timeout=2)
        except Exception:
            pass
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return elapsed_ms, timed_out, rc


def _run_deob_stdin(
    deob_exe: str,
    script_text: str,
    timeout_sec: int,
) -> Tuple[str, float, int]:
    """Run PowershellDeobfuscation.exe --stdin with hard timeout & tree kill."""
    t0 = time.perf_counter()
    timed_out = 0
    out_text = ""
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    proc = subprocess.Popen(
        [deob_exe, "--stdin"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=creationflags,
    )
    try:
        stdout_bytes, _ = proc.communicate(
            input=(script_text or "").encode("utf-8", errors="replace"),
            timeout=timeout_sec,
        )
        out_text = stdout_bytes.decode("utf-8", errors="replace").strip()
    except subprocess.TimeoutExpired:
        timed_out = 1
        _kill_proc_tree(proc)
        try:
            proc.communicate(timeout=2)
        except Exception:
            pass
    except Exception:
        _kill_proc_tree(proc)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return out_text, elapsed_ms, timed_out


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

    recorded_timeouts = set() if args.retry_timeouts else _load_track_a_timeouts(timing_path)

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
        if not args.fresh and (f.parent.name, f.stem) in recorded_timeouts:
            skipped += 1
            continue

        orig_path = f.parent / "original.ps1"
        if orig_path not in danger_cache:
            is_danger = False
            if orig_path.is_file():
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

    def _task(pair: Tuple[Path, Path]) -> Tuple[Path, Path, float, int]:
        in_p, out_p = pair
        ms, is_to, _ = _run_deob_file(str(deob_exe), in_p, out_p, args.timeout_sec)
        return in_p, out_p, ms, is_to

    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(_task, p) for p in pending]
            for fut in as_completed(futures):
                in_p, out_p, ms, is_to = fut.result()
                size_b = in_p.stat().st_size if in_p.is_file() else 0
                with lock:
                    done_cnt += 1
                    if is_to:
                        to_cnt += 1
                    elif out_p.is_file() and out_p.stat().st_size > 0:
                        ok_cnt += 1
                    timing_fp.write(
                        f"{in_p.parent.name},{in_p.stem},{size_b},{ms:.2f},{is_to}\n"
                    )
                    if done_cnt % 5 == 0 or done_cnt == len(pending):
                        timing_fp.flush()
                    if done_cnt % 10 == 0 or done_cnt == len(pending):
                        elapsed = time.perf_counter() - t_start
                        rate = done_cnt / max(elapsed, 0.001)
                        eta = int((len(pending) - done_cnt) / max(rate, 0.001))
                        pct = (done_cnt * 100.0) / len(pending)
                        print(
                            f"  [{done_cnt:5d}/{len(pending)} - {pct:5.1f}%] "
                            f"OK: {ok_cnt} | Timeout: {to_cnt} | Toc do: {rate:.2f} mau/s | ETA: {eta//60:02d}:{eta%60:02d}"
                        )
    finally:
        timing_fp.flush()
        timing_fp.close()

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
    t_start = time.perf_counter()

    def _task_b(item: Tuple[int, dict, str]) -> Tuple[int, dict, str, str, float, int]:
        idx, obj, dec_text = item
        cand, ms, is_to = _run_deob_stdin(str(deob_exe), dec_text, args.timeout_sec)
        return idx, obj, dec_text, cand, ms, is_to

    try:
        if pending_csharp:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = [pool.submit(_task_b, it) for it in pending_csharp]
                for fut in as_completed(futures):
                    idx, obj, dec_text, cand, ms, is_to = fut.result()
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
                        if done_cs % 10 == 0 or done_cs == len(pending_csharp):
                            pct = (done_cs * 100.0) / len(pending_csharp)
                            print(
                                f"  [{done_cs}/{len(pending_csharp)} - {pct:5.1f}%] C# ok: {deob_ok} | Timeout: {to_cnt}"
                            )
    finally:
        ckpt_fp.flush()
        ckpt_fp.close()
        timing_fp.flush()
        timing_fp.close()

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
