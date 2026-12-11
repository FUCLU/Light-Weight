#!/usr/bin/env python3
"""Shared progress bar (tqdm), process-tree cleanup, and interrupt handling for VM scripts."""

import os
import signal
import subprocess
import sys
import threading
import time
from typing import Any, Optional, Set


def kill_proc_tree(proc: Optional[subprocess.Popen]) -> None:
    """Terminate a subprocess and its children without raising."""
    if proc is None:
        return
    try:
        if proc.poll() is not None:
            return
    except Exception:
        pass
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


class _FallbackProgressBar:
    """Minimal tqdm-compatible fallback when tqdm is unavailable."""

    def __init__(self, total: int, desc: str = "", unit: str = "it") -> None:
        self.total = max(total, 1)
        self.desc = desc
        self.unit = unit
        self.n = 0
        self._postfix = ""
        self._t0 = time.perf_counter()

    def set_postfix(self, ordered_dict=None, refresh: bool = True, **kwargs: Any) -> None:
        parts = [f"{k}={v}" for k, v in kwargs.items()]
        self._postfix = ", ".join(parts)

    def update(self, n: int = 1) -> None:
        self.n += n
        if self.n % 10 == 0 or self.n >= self.total:
            pct = (self.n * 100.0) / self.total
            elapsed = time.perf_counter() - self._t0
            rate = self.n / max(elapsed, 0.001)
            extra = f" | {self._postfix}" if self._postfix else ""
            print(
                f"  {self.desc}: [{self.n}/{self.total} - {pct:5.1f}%] {rate:.1f} {self.unit}/s{extra}",
                flush=True,
            )

    def write(self, msg: str) -> None:
        print(msg, flush=True)

    def close(self) -> None:
        pass


def create_progress_bar(total: int, desc: str, unit: str = "item") -> Any:
    """Create a tqdm progress bar, falling back cleanly if tqdm is not installed."""
    try:
        from tqdm import tqdm

        return tqdm(
            total=total,
            desc=desc,
            unit=unit,
            dynamic_ncols=True,
            leave=True,
        )
    except Exception:
        return _FallbackProgressBar(total=total, desc=desc, unit=unit)


class InterruptMonitor:
    """Handles Ctrl+C (SIGINT or console input) and Q key to stop workers immediately."""

    def __init__(self) -> None:
        self.stop_event = threading.Event()
        self.reason = ""
        self._lock = threading.Lock()
        self._active_procs: Set[subprocess.Popen] = set()
        self._prev_sigint = None
        self._closed = threading.Event()
        self._key_thread: Optional[threading.Thread] = None

    def __enter__(self) -> "InterruptMonitor":
        try:
            self._prev_sigint = signal.getsignal(signal.SIGINT)
            signal.signal(signal.SIGINT, self._on_sigint)
        except Exception:
            self._prev_sigint = None

        if os.name == "nt":
            try:
                if sys.stdin and sys.stdin.isatty():
                    self._key_thread = threading.Thread(
                        target=self._watch_console_keys, daemon=True
                    )
                    self._key_thread.start()
            except Exception:
                pass
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self._closed.set()
        if self._prev_sigint is not None:
            try:
                signal.signal(signal.SIGINT, self._prev_sigint)
            except Exception:
                pass

    def _on_sigint(self, signum, frame) -> None:
        self.trigger("Ctrl+C")

    def _watch_console_keys(self) -> None:
        try:
            import msvcrt
        except Exception:
            return
        while not self._closed.is_set() and not self.stop_event.is_set():
            try:
                if msvcrt.kbhit():
                    ch = msvcrt.getwch()
                    if ch in ("\x03", "q", "Q"):
                        self.trigger("Ctrl+C" if ch == "\x03" else "Q")
                        return
                    if ch in ("\x00", "\xe0") and msvcrt.kbhit():
                        msvcrt.getwch()
            except Exception:
                return
            time.sleep(0.08)

    def trigger(self, reason: str = "người dùng") -> None:
        with self._lock:
            if not self.stop_event.is_set():
                self.reason = reason
                self.stop_event.set()
                procs = list(self._active_procs)
            else:
                procs = []
        for p in procs:
            kill_proc_tree(p)

    def track_proc(self, proc: subprocess.Popen) -> None:
        with self._lock:
            if self.stop_event.is_set():
                kill_proc_tree(proc)
                return
            self._active_procs.add(proc)

    def untrack_proc(self, proc: subprocess.Popen) -> None:
        with self._lock:
            self._active_procs.discard(proc)

    def kill_all(self) -> None:
        with self._lock:
            procs = list(self._active_procs)
        for p in procs:
            kill_proc_tree(p)
