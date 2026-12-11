#!/usr/bin/env python3
"""
Parallel PowerShell S1-S4 obfuscation runner with tqdm progress bar,
atomic per-sample writes, resume support, and clean Ctrl+C / Q interruption.
"""

import argparse
import json
import os
import queue
import subprocess
import sys
import threading
from pathlib import Path
from typing import List, Optional, Tuple

from vm_progress import InterruptMonitor, create_progress_bar, kill_proc_tree

REQUIRED_OUTFILES = (
    "original.ps1",
    "S1_token.ps1",
    "S2_encoding.ps1",
    "S3_launcher.ps1",
    "S4_multilayer.ps1",
)


def _default_workers(requested: int) -> int:
    if requested > 0:
        return requested
    cpu = os.cpu_count() or 2
    return max(2, min(4, cpu))


def _is_sample_ready(out_sub: Path) -> bool:
    if not out_sub.is_dir():
        return False
    for name in REQUIRED_OUTFILES:
        fp = out_sub / name
        if not fp.is_file() or fp.stat().st_size <= 0:
            return False
    return True


def _cleanup_tmp_files(out_dir: Path) -> None:
    if not out_dir.is_dir():
        return
    for tmp in out_dir.rglob("*.tmp"):
        try:
            if tmp.is_file():
                tmp.unlink()
        except Exception:
            pass


def _spawn_ps_worker(ps_exe: str, obf_ps1: Path, monitor: InterruptMonitor) -> subprocess.Popen:
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    proc = subprocess.Popen(
        [
            ps_exe,
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(obf_ps1),
            "-WorkerMode",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        creationflags=creationflags,
    )
    monitor.track_proc(proc)
    ready_line = proc.stdout.readline().strip() if proc.stdout else ""
    if ready_line != "READY":
        monitor.untrack_proc(proc)
        kill_proc_tree(proc)
        raise RuntimeError(f"PowerShell worker failed to start (got: {ready_line!r})")
    return proc


def _close_ps_worker(proc: Optional[subprocess.Popen], monitor: InterruptMonitor) -> None:
    if proc is None:
        return
    try:
        if proc.poll() is None and proc.stdin:
            proc.stdin.write("__EXIT__\n")
            proc.stdin.flush()
            proc.wait(timeout=2)
    except Exception:
        kill_proc_tree(proc)
    finally:
        monitor.untrack_proc(proc)


def run_obfuscation(args: argparse.Namespace) -> int:
    input_dir = Path(args.input_dir)
    output_dir = Path(args.output_dir)
    obf_ps1 = Path(args.obf_ps1)

    if not input_dir.is_dir():
        print(f"[!] Không tìm thấy thư mục đầu vào: {input_dir}", file=sys.stderr)
        return 1
    if not obf_ps1.is_file():
        print(f"[!] Không tìm thấy script làm rối: {obf_ps1}", file=sys.stderr)
        return 1

    output_dir.mkdir(parents=True, exist_ok=True)
    _cleanup_tmp_files(output_dir)

    all_files = sorted(p for p in input_dir.glob("*.ps1") if p.is_file())
    total = len(all_files)
    if total == 0:
        print(f"[i] Không có file .ps1 nào trong {input_dir}")
        return 0

    pending: List[Tuple[Path, Path]] = []
    skipped = 0
    for src in all_files:
        out_sub = output_dir / src.stem
        if not args.force and _is_sample_ready(out_sub):
            skipped += 1
        else:
            pending.append((src, out_sub))

    label = args.label or input_dir.name
    workers = min(_default_workers(args.workers), max(1, len(pending)))

    print(
        f"\n=== LÀM RỐI S1-S4 [{label}] ({workers} workers) | "
        f"Tổng: {total} | Bỏ qua sẵn có: {skipped} | Cần xử lý: {len(pending)} ===",
        flush=True,
    )
    if not pending:
        print(f"[+] Đã có đủ {total}/{total} mẫu làm rối cho [{label}]!", flush=True)
        return 0

    print("    (Nhấn [Q] hoặc [Ctrl+C] để ngắt an toàn — có thể Resume/Chạy lại từ menu)", flush=True)

    job_q: "queue.Queue[Tuple[Path, Path]]" = queue.Queue()
    for item in pending:
        job_q.put(item)

    ps_exe = args.powershell_exe or "powershell.exe"
    lock = threading.Lock()
    stats = {"ok": 0, "skip": 0, "err": 0}
    worker_errors: List[str] = []

    pbar = create_progress_bar(total=len(pending), desc=f"Obfuscate {label}", unit="file")

    with InterruptMonitor() as monitor:
        def _worker_loop() -> None:
            proc: Optional[subprocess.Popen] = None
            try:
                while not monitor.stop_event.is_set():
                    try:
                        src, out_sub = job_q.get_nowait()
                    except queue.Empty:
                        break

                    if monitor.stop_event.is_set():
                        job_q.task_done()
                        break

                    status_str = ""
                    try:
                        if proc is None or proc.poll() is not None:
                            if proc is not None:
                                monitor.untrack_proc(proc)
                            proc = _spawn_ps_worker(ps_exe, obf_ps1, monitor)

                        payload = json.dumps(
                            {"in": str(src), "out": str(out_sub), "force": bool(args.force)},
                            ensure_ascii=False,
                        )
                        assert proc.stdin is not None and proc.stdout is not None
                        proc.stdin.write(payload + "\n")
                        proc.stdin.flush()
                        status_str = proc.stdout.readline().strip()
                        if not status_str:
                            raise RuntimeError("Worker closed stdout unexpectedly")
                    except Exception as exc:
                        if not monitor.stop_event.is_set():
                            status_str = f"ERR|{exc}"
                        if proc is not None:
                            kill_proc_tree(proc)
                            monitor.untrack_proc(proc)
                            proc = None

                    if not monitor.stop_event.is_set():
                        with lock:
                            if status_str == "OK":
                                stats["ok"] += 1
                            elif status_str == "SKIP":
                                stats["skip"] += 1
                            else:
                                stats["err"] += 1
                                if len(worker_errors) < 5:
                                    worker_errors.append(f"{src.name}: {status_str}")
                            pbar.set_postfix(
                                ok=stats["ok"],
                                skip=stats["skip"],
                                err=stats["err"],
                                refresh=False,
                            )
                            pbar.update(1)
                    job_q.task_done()
            finally:
                _close_ps_worker(proc, monitor)

        threads = [threading.Thread(target=_worker_loop, daemon=True) for _ in range(workers)]
        for t in threads:
            t.start()

        try:
            while any(t.is_alive() for t in threads):
                for t in threads:
                    t.join(timeout=0.2)
                if monitor.stop_event.is_set():
                    monitor.kill_all()
        except KeyboardInterrupt:
            monitor.trigger("Ctrl+C")
            monitor.kill_all()
        finally:
            for t in threads:
                t.join(timeout=2.0)
            pbar.close()
            _cleanup_tmp_files(output_dir)

        if monitor.stop_event.is_set():
            done_now = stats["ok"] + stats["skip"]
            print(
                f"\n[!] Đã ngắt làm rối [{label}] ({monitor.reason}). "
                f"Đã xử lý {done_now}/{len(pending)} mẫu — tiến độ sạch được giữ nguyên để Resume hoặc chạy lại!",
                flush=True,
            )
            return 130

    if worker_errors:
        print(f"[!] Một số mẫu lỗi ({stats['err']}):", flush=True)
        for we in worker_errors:
            print(f"    • {we}", flush=True)

    print(
        f"[+] Hoàn tất làm rối [{label}]: Tạo mới={stats['ok']} | Bỏ qua={stats['skip'] + skipped} | Lỗi={stats['err']}",
        flush=True,
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Parallel S1-S4 obfuscator with tqdm & interrupt")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--obf-ps1", default=str(Path(__file__).with_name("obfuscate.ps1")))
    parser.add_argument("--powershell-exe", default="powershell.exe")
    parser.add_argument("--label", default="")
    parser.add_argument("--workers", type=int, default=0)
    parser.add_argument("--force", action="store_true")
    return run_obfuscation(parser.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
