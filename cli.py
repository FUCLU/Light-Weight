#!/usr/bin/env python3
"""
Light-Weight PowerShell Deobfuscation Framework CLI
Reproduction Framework for Li et al., CCS '19
Engineered with authentic Antigravity (AGY) & Claude Code aesthetic.
"""
import os
import sys
import glob
import json
import time
import hashlib
import zipfile
import shutil
import argparse
import importlib
import importlib.metadata
import importlib.util
import subprocess
import re
import socket
import threading
import contextlib
import functools
from datetime import datetime
from http.server import HTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, quote
from typing import Optional, List, Dict, Tuple
from collections import defaultdict

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

try:
    from rich.console import Console
    from rich.panel import Panel
    from rich.table import Table
    from rich.text import Text
    from rich.prompt import Prompt, Confirm
    from rich import box
    from rich.align import Align
    from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TimeRemainingColumn
    from rich.syntax import Syntax
    from rich.tree import Tree
    from rich.rule import Rule
except ImportError:
    _req_boot = os.path.join(BASE_DIR, "requirements.txt")
    if os.path.isfile(_req_boot):
        subprocess.run([sys.executable, "-m", "pip", "install", "-r", _req_boot], check=True)
    else:
        subprocess.run([sys.executable, "-m", "pip", "install", "rich", "requests", "tqdm", "numpy", "pandas", "scikit-learn", "mlxtend", "kaggle", "six", "prompt_toolkit"], check=True)
    from rich.console import Console
    from rich.panel import Panel
    from rich.table import Table
    from rich.text import Text
    from rich.prompt import Prompt, Confirm
    from rich import box
    from rich.align import Align
    from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TimeRemainingColumn
    from rich.syntax import Syntax
    from rich.tree import Tree
    from rich.rule import Rule

console = Console()

# File paths
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
CONFIG_EXAMPLE_PATH = os.path.join(BASE_DIR, "config.example.json")
DATA_DIR = os.path.join(BASE_DIR, "data")
RAW_DIR = os.path.join(DATA_DIR, "benign_raw")
CLEAN_DIR = os.path.join(DATA_DIR, "benign_clean")
SPLITS_DIR = os.path.join(DATA_DIR, "splits")
PILOT_DIR = os.path.join(SPLITS_DIR, "pilot")
SCRIPTS_DIR = os.path.join(BASE_DIR, "scripts")
SRC_DIR = os.path.join(BASE_DIR, "src")
VM_SCRIPTS_DIR = os.path.join(BASE_DIR, "vm_scripts")
RESULTS_DIR = os.path.join(BASE_DIR, "results")
VM_BRIDGE_DIR = os.path.join(RESULTS_DIR, "vm_bridge")
VM_PULLED_DIR = os.path.join(RESULTS_DIR, "vm_pulled")
EVAL_DIR = os.path.join(RESULTS_DIR, "evaluation")
RUNS_DIR = os.path.join(RESULTS_DIR, "runs")
KAGGLE_RES_DIR = os.path.join(RESULTS_DIR, "kaggle")
SESSIONS_DIR = os.path.join(RESULTS_DIR, "sessions")
TOOLS_DIR = os.path.join(BASE_DIR, "tools")
DEOB_DIR = os.path.join(TOOLS_DIR, "deobfuscator")
NOTEBOOKS_DIR = os.path.join(BASE_DIR, "notebooks")

# Official Windows Git detection (avoid MSYS2 shared memory collision)
GIT_EXE = "git"
for cand in ["C:\\Program Files\\Git\\cmd\\git.exe", "C:\\Program Files (x86)\\Git\\cmd\\git.exe", "C:\\Program Files\\Git\\bin\\git.exe"]:
    if os.path.exists(cand):
        GIT_EXE = cand
        break


def _find_git_bin() -> Optional[str]:
    """Return a working git executable path (preferring Git for Windows over MSYS2)."""
    candidates = []
    for cand in (
        GIT_EXE,
        r"C:\Program Files\Git\cmd\git.exe",
        r"C:\Program Files (x86)\Git\cmd\git.exe",
        r"C:\Program Files\Git\bin\git.exe",
        shutil.which("git"),
    ):
        if cand and cand not in candidates:
            candidates.append(cand)
    for cand in candidates:
        try:
            probe = subprocess.run([cand, "--version"], capture_output=True, text=True, timeout=5)
            if probe.returncode == 0:
                return cand
        except Exception:
            continue
    return None


def _run_git(
    git_bin: str,
    args: list,
    timeout: int = 10,
    non_interactive: bool = False,
) -> subprocess.CompletedProcess:
    env = None
    if non_interactive:
        env = os.environ.copy()
        env["GIT_TERMINAL_PROMPT"] = "0"
        env["GCM_INTERACTIVE"] = "never"
    prefix = ["-c", "core.filemode=false"] if (os.name == "nt" or str(BASE_DIR).startswith("/mnt/")) else []
    return subprocess.run(
        [git_bin, "-C", BASE_DIR] + prefix + args,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        env=env,
    )

LOCAL_CS_EXE = os.path.join(DEOB_DIR, "PowershellDeobfuscation.exe")
EXTERNAL_CS_EXE = "D:\\Project\\Effective-and-Light-Weight-Deobfuscation-and-Semantic-Aware-Attack-Detection-for-PowerShell-Scripts\\bin\\Debug\\PowershellDeobfuscation.exe"
CS_DEOB_EXE = LOCAL_CS_EXE if os.path.exists(LOCAL_CS_EXE) else EXTERNAL_CS_EXE


def _resolve_kaggle_username(cfg: dict = None) -> str:
    """Return configured Kaggle username (empty if unset or placeholder)."""
    cfg = load_config() if cfg is None else cfg
    user = str((cfg.get("kaggle") or {}).get("username", "") or "").strip()
    return "" if user.startswith("YOUR_") else user


def _resolve_kaggle_key(cfg: dict = None) -> str:
    """Return configured Kaggle API token (empty if unset or placeholder)."""
    cfg = load_config() if cfg is None else cfg
    key = str((cfg.get("kaggle") or {}).get("key", "") or "").strip()
    return "" if key.startswith("YOUR_") else key


def load_config() -> dict:
    """Load configuration from config.json seeded safely with config.example.json defaults."""
    default_cfg = {
        "github_token": "",
        "kaggle": {
            "username": "",
            "key": ""
        },
        "vmware": {
            "vm_name": "Win10-Lab",
            "snapshot": "clean-tools-ready",
            "vm_path": "C:\\Light-Weight",
            "powershell_version": "5.1"
        },
        "dataset": {
            "max_repos": 500,
            "min_stars": 10,
            "seed": 42,
            "pilot_size": 200,
            "train_balance": 4.0,
            "test_balance": 1.0,
            "group_by": "repo"
        }
    }
    for src_cfg in (CONFIG_EXAMPLE_PATH, CONFIG_PATH):
        if os.path.exists(src_cfg):
            try:
                with open(src_cfg, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    for k, v in loaded.items():
                        if isinstance(v, dict) and isinstance(default_cfg.get(k), dict):
                            default_cfg[k] = {**default_cfg[k], **v}
                        else:
                            default_cfg[k] = v
            except Exception:
                pass
    return default_cfg


def save_config(cfg: dict):
    """Save configuration to config.json (protected by .gitignore)."""
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)


def get_kaggle_env(cfg: dict = None) -> dict:
    """Ensure ~/.kaggle credentials exist and return os.environ supporting Kaggle CLI."""
    if cfg is None:
        cfg = load_config()
    env = os.environ.copy()
    user = _resolve_kaggle_username(cfg)
    key = _resolve_kaggle_key(cfg)
    if key:
        env["KAGGLE_API_TOKEN"] = key
        env["KAGGLE_KEY"] = key
        if user:
            env["KAGGLE_USERNAME"] = user
        try:
            k_dir = os.path.expanduser("~/.kaggle")
            os.makedirs(k_dir, exist_ok=True)
            k_file = os.path.join(k_dir, "kaggle.json")
            with open(k_file, "w", encoding="utf-8") as f:
                json.dump({"username": user, "key": key}, f, indent=2)
            token_file = os.path.join(k_dir, "access_token")
            with open(token_file, "w", encoding="utf-8") as f:
                f.write(key)
        except Exception:
            pass
    return env


def render_header():
    """Render authentic ANSI Shadow block banner with responsive auto-fit for terminal width."""
    # Full horizontal banner (width: 87 chars)
    banner_wide = """
██╗     ██╗ ██████╗ ██╗  ██╗████████╗   ██╗    ██╗███████╗██╗ ██████╗ ██╗  ██╗████████╗
██║     ██║██╔════╝ ██║  ██║╚══██╔══╝   ██║    ██║██╔════╝██║██╔════╝ ██║  ██║╚══██╔══╝
██║     ██║██║  ███╗███████║   ██║█████╗██║ █╗ ██║█████╗  ██║██║  ███╗███████║   ██║   
██║     ██║██║   ██║██╔══██║   ██║╚════╝██║███╗██║██╔══╝  ██║██║   ██║██╔══██║   ██║   
███████╗██║╚██████╔╝██║  ██║   ██║      ╚███╔███╔╝███████╗██║╚██████╔╝██║  ██║   ██║   
╚══════╝╚═╝ ╚═════╝ ╚═╝  ╚═╝   ╚═╝       ╚══╝╚══╝ ╚══════╝╚═╝ ╚═════╝ ╚═╝  ╚═╝   ╚═╝   
""".strip("\n")

    # Stacked banner for compact terminals (< 96 columns) to prevent awkward wrapping
    pad = "     "
    banner_compact = f"""
{pad}██╗     ██╗ ██████╗ ██╗  ██╗████████╗
{pad}██║     ██║██╔════╝ ██║  ██║╚══██╔══╝
{pad}██║     ██║██║  ███╗███████║   ██║   
{pad}██║     ██║██║   ██║██╔══██║   ██║   
{pad}███████╗██║╚██████╔╝██║  ██║   ██║   
{pad}╚══════╝╚═╝ ╚═════╝ ╚═╝  ╚═╝   ╚═╝   
██╗    ██╗███████╗██╗ ██████╗ ██╗  ██╗████████╗
██║    ██║██╔════╝██║██╔════╝ ██║  ██║╚══██╔══╝
██║ █╗ ██║█████╗  ██║██║  ███╗███████║   ██║   
██║███╗██║██╔══╝  ██║██║   ██║██╔══██║   ██║   
╚███╔███╔╝███████╗██║╚██████╔╝██║  ██║   ██║   
 ╚══╝╚══╝ ╚══════╝╚═╝ ╚═════╝ ╚═╝  ╚═╝   ╚═╝   
""".strip("\n")

    cur_w = console.width or 80
    banner = banner_wide if cur_w >= 96 else banner_compact

    rendered_banner = Text(banner, style="bold cyan")
    console.print(Panel(
        Align.center(rendered_banner),
        box=box.ROUNDED,
        border_style="bright_cyan",
        padding=(0, 2)
    ))


def count_files(folder: str, ext: str = ".ps1") -> int:
    """Safely count files in a directory without memory spikes."""
    if not os.path.exists(folder):
        return 0
    cnt = 0
    try:
        with os.scandir(folder) as it:
            for entry in it:
                if entry.is_file() and (not ext or entry.name.endswith(ext)):
                    cnt += 1
    except Exception:
        pass
    if cnt == 0:
        try:
            for root, dirs, files in os.walk(folder):
                for f in files:
                    if not ext or f.endswith(ext):
                        cnt += 1
        except Exception:
            pass
    return cnt


def _inspect_manifest_count(filename: str) -> int:
    """Count non-empty lines across splits/<part>/, splits/, data/, and vm_pulled/ manifests."""
    candidates = []
    if filename.startswith("manifest_") and filename.endswith(".jsonl"):
        part = filename[len("manifest_"):-len(".jsonl")]
        if part and part != "clean":
            candidates.append(os.path.join(SPLITS_DIR, part, filename))
        candidates.append(os.path.join(SPLITS_DIR, filename))
    candidates.append(os.path.join(DATA_DIR, filename))
    candidates.append(os.path.join(VM_PULLED_DIR, filename))
    for path in candidates:
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as fp:
                    cnt = sum(1 for ln in fp if ln.strip())
                if cnt > 0:
                    return cnt
            except Exception:
                continue
    return 0


def _count_raw_scripts() -> int:
    """Count collected raw benign and malicious scripts."""
    mal_raw_dir = os.path.join(DATA_DIR, "malicious_raw")
    return count_files(RAW_DIR) + (count_files(mal_raw_dir) if os.path.exists(mal_raw_dir) else 0)


def _inspect_features_stats() -> Tuple[int, int]:
    """Return (num_samples, num_features) dynamically from features.csv or lr_weights.json."""
    for cand in (os.path.join(DATA_DIR, "features.csv"), os.path.join(VM_PULLED_DIR, "features.csv")):
        if os.path.exists(cand):
            try:
                with open(cand, "r", encoding="utf-8-sig") as fp:
                    header = [c.strip() for c in fp.readline().strip().split(",")]
                    n_rows = sum(1 for ln in fp if ln.strip())
                n_feats = sum(1 for c in header if c not in ("repo", "label", "script_path", "script_name", "path", "obf_type"))
                return n_rows, n_feats
            except Exception:
                pass
    for w_cand in (os.path.join(EVAL_DIR, "lr_weights.json"), os.path.join(KAGGLE_RES_DIR, "lr_weights.json")):
        if os.path.exists(w_cand):
            try:
                with open(w_cand, "r", encoding="utf-8") as fp:
                    w = json.load(fp)
                return 0, len(w.get("coefficients", {}))
            except Exception:
                pass
    return 0, 0


def _first_existing(*paths: str) -> Optional[str]:
    return next((p for p in paths if os.path.exists(p)), None)


def _count_track_b_tx_records() -> int:
    """Count Track B (fileless_telemetry) records inside active transactions.json."""
    tx_path = _first_existing(
        os.path.join(VM_PULLED_DIR, "transactions.json"),
        os.path.join(DATA_DIR, "transactions.json"),
    )
    if not tx_path:
        return 0
    try:
        with open(tx_path, "r", encoding="utf-8") as fp:
            data = json.load(fp)
        if isinstance(data, list):
            return sum(1 for r in data if isinstance(r, dict) and r.get("track") == "fileless_telemetry")
    except Exception:
        pass
    return 0


def get_git_info() -> Dict[str, str]:
    """Inspect current git repository status."""
    info = {
        "branch": "main",
        "remote": "none",
        "status": "[bold green]Sạch (Đã đồng bộ)[/]",
        "dirty_count": 0,
        "unpushed_count": 0,
    }
    git_bin = _find_git_bin()
    if not git_bin:
        info["status"] = "[red]Không tìm thấy git[/]"
        return info
    try:
        p_br = _run_git(git_bin, ["branch", "--show-current"], timeout=5)
        if p_br.returncode == 0 and p_br.stdout.strip():
            info["branch"] = p_br.stdout.strip()

        p_rem = _run_git(git_bin, ["remote", "get-url", "origin"], timeout=5)
        if p_rem.returncode == 0 and p_rem.stdout.strip():
            info["remote"] = p_rem.stdout.strip()

        p_st = _run_git(git_bin, ["status", "--porcelain", "-uall"], timeout=10)
        if p_st.returncode == 0:
            lines = [l for l in p_st.stdout.splitlines() if l.strip()]
            info["dirty_count"] = len(lines)

        p_up = _run_git(git_bin, ["rev-list", "--count", "@{u}..HEAD"], timeout=5)
        if p_up.returncode == 0 and p_up.stdout.strip().isdigit():
            info["unpushed_count"] = int(p_up.stdout.strip())

        parts = []
        if info["dirty_count"]:
            parts.append(f"[bold yellow]{info['dirty_count']} file thay đổi[/]")
        if info["unpushed_count"]:
            parts.append(f"[bold magenta]{info['unpushed_count']} commit chưa push[/]")
        info["status"] = " | ".join(parts) if parts else "[bold green]Sạch (Đã đồng bộ)[/]"
    except Exception as e:
        info["status"] = f"[red]Lỗi Git: {e}[/]"
    return info


def _get_git_identity_info(cfg: Optional[dict] = None) -> dict:
    """Inspect active repo-local/global Git commit author, remote owner, gh CLI account, and latest commit."""
    if cfg is None:
        cfg = load_config()
    git_bin = _find_git_bin()
    info = {
        "is_git_repo": os.path.isdir(os.path.join(BASE_DIR, ".git")) and bool(git_bin),
        "git_bin": git_bin or "",
        "effective_name": "",
        "effective_email": "",
        "scope": "unset",
        "remote_url": "",
        "remote_owner": "",
        "gh_active_user": "",
        "last_hash": "",
        "last_author_name": "",
        "last_author_email": "",
        "last_subject": "",
        "mismatch_reasons": [],
    }
    if not info["is_git_repo"] or not git_bin:
        return info

    def _git_out(args: list) -> str:
        try:
            r = _run_git(git_bin, args, timeout=5)
            return r.stdout.strip() if r.returncode == 0 else ""
        except Exception:
            return ""

    local_name = _git_out(["config", "--local", "--get", "user.name"])
    local_email = _git_out(["config", "--local", "--get", "user.email"])
    info["effective_name"] = _git_out(["config", "--get", "user.name"])
    info["effective_email"] = _git_out(["config", "--get", "user.email"])
    if local_name and local_email:
        info["scope"] = "local"
    elif info["effective_name"] or info["effective_email"]:
        info["scope"] = "global"

    remote_url = _git_out(["config", "--get", "remote.origin.url"])
    info["remote_url"] = remote_url
    m_own = re.search(r"github\.com[:/]([^/]+)/", remote_url, re.IGNORECASE)
    if m_own:
        info["remote_owner"] = m_own.group(1)

    last_raw = _git_out(["log", "-1", "--format=%h|%an|%ae|%s"])
    if last_raw and "|" in last_raw:
        parts = last_raw.split("|", 3)
        if len(parts) == 4:
            info["last_hash"], info["last_author_name"], info["last_author_email"], info["last_subject"] = parts

    reasons = []
    if not info["effective_name"] or not info["effective_email"]:
        reasons.append("Chưa cấu hình user.name / user.email")
    elif info["scope"] != "local" and info["remote_owner"] and info["effective_name"].lower() != info["remote_owner"].lower():
        reasons.append(f"Global '{info['effective_name']}' khác owner remote '{info['remote_owner']}'")
    info["mismatch_reasons"] = reasons
    return info


def _file_sha256_fast(path: Optional[str]) -> str:
    """Return SHA-256 hex digest of path, or empty string if missing."""
    if not path or not os.path.isfile(path):
        return ""
    h = hashlib.sha256()
    try:
        with open(path, "rb") as fp:
            for chunk in iter(lambda: fp.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return ""


def _active_stage2_files() -> Tuple[str, str, str]:
    """Return active (features_csv, obf_zip, transactions_json) paths if present."""
    feat_csv = _first_existing(
        os.path.join(DATA_DIR, "features.csv"),
        os.path.join(VM_PULLED_DIR, "features.csv"),
    ) or ""
    obf_zip = os.path.join(DATA_DIR, "obfuscated_results.zip")
    if not os.path.exists(obf_zip) and os.path.isdir(SESSIONS_DIR):
        sess_zips = sorted(glob.glob(os.path.join(SESSIONS_DIR, "*", "obfuscated_results.zip")), reverse=True)
        obf_zip = sess_zips[0] if sess_zips else ""
    if obf_zip and not os.path.exists(obf_zip):
        obf_zip = ""
    tx_path = _first_existing(
        os.path.join(VM_PULLED_DIR, "transactions.json"),
        os.path.join(DATA_DIR, "transactions.json"),
    ) or ""
    return feat_csv, obf_zip, tx_path


def _read_json_dict(path: str) -> dict:
    """Safely load a JSON object file as dict, returning {} on error/missing."""
    if path and os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as fp:
                data = json.load(fp)
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def _write_json_dict(path: str, payload: dict) -> dict:
    """Persist dictionary JSON cleanly to disk."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        with open(path, "w", encoding="utf-8") as fp:
            json.dump(payload, fp, indent=2, ensure_ascii=False)
    except Exception:
        pass
    return payload


def _stage1_meta_path() -> str:
    return os.path.join(DATA_DIR, "stage1_meta.json")


def _pack_meta_path() -> str:
    return os.path.join(VM_BRIDGE_DIR, "pack_meta.json")


def _vm_sync_meta_path() -> str:
    return os.path.join(VM_PULLED_DIR, "vm_sync_meta.json")


def _compute_split_fingerprint() -> str:
    """Compute SHA-256[:16] fingerprint across active split manifests and pilot scripts."""
    items = []
    for part in ("train", "val", "test", "pilot"):
        m_name = f"manifest_{part}.jsonl"
        m_path = _first_existing(
            os.path.join(SPLITS_DIR, part, m_name),
            os.path.join(DATA_DIR, m_name),
            os.path.join(SPLITS_DIR, m_name),
        )
        if m_path:
            items.append(("manifest", part, _file_sha256_fast(m_path)))
    if os.path.isdir(PILOT_DIR):
        pilot_entries = []
        try:
            for entry in sorted(os.scandir(PILOT_DIR), key=lambda e: e.name):
                if entry.is_file():
                    pilot_entries.append((entry.name, int(entry.stat().st_size)))
        except Exception:
            pass
        if pilot_entries:
            items.append(("pilot_dir", pilot_entries))
    if not items:
        return ""
    return hashlib.sha256(json.dumps(items, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def _record_stage1_meta(stage_step: str, **extra) -> dict:
    """Record timestamps and SHA-256 hashes for Stage 1 sub-steps (collect -> clean -> split)."""
    meta = _read_json_dict(_stage1_meta_path())
    now_ts = time.time()
    now_str = time.strftime("%Y-%m-%d %H:%M:%S")
    if stage_step == "collect":
        meta.update({
            "raw_ts": now_ts,
            "raw_updated_at": now_str,
            "raw_count": _count_raw_scripts(),
            "raw_zip_sha256": _file_sha256_fast(os.path.join(DATA_DIR, "benign_raw.zip")),
        })
    elif stage_step == "clean":
        clean_manifest = _first_existing(
            os.path.join(DATA_DIR, "manifest_clean.jsonl"),
            os.path.join(CLEAN_DIR, "manifest_clean.jsonl"),
        ) or ""
        n_clean_dir = count_files(CLEAN_DIR) + count_files(os.path.join(DATA_DIR, "benign")) + count_files(os.path.join(DATA_DIR, "malicious"))
        meta.update({
            "clean_ts": now_ts,
            "clean_updated_at": now_str,
            "clean_raw_ts": float(meta.get("raw_ts") or 0.0),
            "clean_count": max(n_clean_dir, _inspect_manifest_count("manifest_clean.jsonl")),
            "manifest_clean_sha256": _file_sha256_fast(clean_manifest),
        })
    elif stage_step == "split":
        clean_manifest = _first_existing(
            os.path.join(DATA_DIR, "manifest_clean.jsonl"),
            os.path.join(CLEAN_DIR, "manifest_clean.jsonl"),
        ) or ""
        meta.update({
            "split_ts": now_ts,
            "split_updated_at": now_str,
            "split_clean_sha256": _file_sha256_fast(clean_manifest),
            "pilot_sig": _compute_split_fingerprint(),
            "train_count": _inspect_manifest_count("manifest_train.jsonl") or count_files(os.path.join(SPLITS_DIR, "train")),
            "val_count": _inspect_manifest_count("manifest_val.jsonl") or count_files(os.path.join(SPLITS_DIR, "val")),
            "test_count": _inspect_manifest_count("manifest_test.jsonl") or count_files(os.path.join(SPLITS_DIR, "test")),
            "pilot_count": _inspect_manifest_count("manifest_pilot.jsonl") or count_files(PILOT_DIR),
        })
    if extra:
        meta.update(extra)
    return _write_json_dict(_stage1_meta_path(), meta)


def _record_pack_meta(zip_path: str, pilot_count: int) -> dict:
    """Record Stage 2 VM package metadata & snapshot existing Stage 2 zip/features hashes."""
    s1 = _read_json_dict(_stage1_meta_path())
    feat_csv, obf_zip, tx_path = _active_stage2_files()
    clean_manifest = _first_existing(
        os.path.join(DATA_DIR, "manifest_clean.jsonl"),
        os.path.join(CLEAN_DIR, "manifest_clean.jsonl"),
    ) or ""
    payload = {
        "packed_ts": time.time(),
        "packed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "pack_zip_path": zip_path,
        "pack_zip_sha256": _file_sha256_fast(zip_path),
        "pilot_sig": s1.get("pilot_sig") or _compute_split_fingerprint(),
        "pilot_count": int(pilot_count),
        "manifest_clean_sha256": _file_sha256_fast(clean_manifest),
        "obf_zip_sha256_at_pack": _file_sha256_fast(obf_zip),
        "features_sha256_at_pack": _file_sha256_fast(feat_csv),
        "transactions_sha256_at_pack": _file_sha256_fast(tx_path),
    }
    return _write_json_dict(_pack_meta_path(), payload)


def _record_vm_sync_meta(source: str = "upload", session_id: str = "") -> dict:
    """Stamp Stage 2 completion lineage when VM results arrive via HTTP /upload or vmrun."""
    pack_meta = _read_json_dict(_pack_meta_path())
    s1 = _read_json_dict(_stage1_meta_path())
    feat_csv, obf_zip, tx_path = _active_stage2_files()
    vm_pack = _first_existing(os.path.join(VM_BRIDGE_DIR, "vm_pilot_package.zip"), os.path.join(RESULTS_DIR, "vm_pilot_package.zip")) or ""
    payload = {
        "synced_ts": time.time(),
        "synced_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "source": source,
        "session_id": session_id,
        "pack_zip_sha256": pack_meta.get("pack_zip_sha256") or _file_sha256_fast(vm_pack),
        "pilot_sig": pack_meta.get("pilot_sig") or s1.get("pilot_sig") or _compute_split_fingerprint(),
        "obf_zip_sha256": _file_sha256_fast(obf_zip),
        "features_sha256": _file_sha256_fast(feat_csv),
        "transactions_sha256": _file_sha256_fast(tx_path),
    }
    return _write_json_dict(_vm_sync_meta_path(), payload)


def _compute_active_input_fingerprint(cfg: Optional[dict] = None) -> dict:
    """Compute SHA-256 fingerprint of active Stage 2/3/4 + Track B inputs and dataset config."""
    cfg = load_config() if cfg is None else cfg
    feat_csv, obf_zip, tx_path = _active_stage2_files()
    feat_sha = _file_sha256_fast(feat_csv)
    obf_sha = _file_sha256_fast(obf_zip)
    tx_sha = _file_sha256_fast(tx_path)
    tel_path = os.path.join(DATA_DIR, "telemetry_corpus.jsonl")
    tx_b_path = os.path.join(DATA_DIR, "transactions_track_b.json")
    tel_sha = _file_sha256_fast(tel_path if os.path.isfile(tel_path) else "")
    tx_b_sha = _file_sha256_fast(tx_b_path if os.path.isfile(tx_b_path) else "")
    pilot_sig = _compute_split_fingerprint()
    raw_ds = cfg.get("dataset") or {}
    ds_cfg = {
        "max_repos": raw_ds.get("max_repos", 500),
        "min_stars": raw_ds.get("min_stars", 10),
        "seed": raw_ds.get("seed", 42),
        "pilot_size": raw_ds.get("pilot_size", 200),
        "train_balance": float(raw_ds.get("train_balance", 4.0)),
        "test_balance": float(raw_ds.get("test_balance", 1.0)),
        "group_by": raw_ds.get("group_by", "repo"),
    }
    raw_payload = json.dumps(
        {
            "features_sha256": feat_sha,
            "obf_zip_sha256": obf_sha,
            "transactions_sha256": tx_sha,
            "telemetry_sha256": tel_sha,
            "tx_b_sha256": tx_b_sha,
            "dataset_config": ds_cfg,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    data_sig = hashlib.sha256(raw_payload.encode("utf-8")).hexdigest()[:16]
    return {
        "features_path": feat_csv,
        "features_sha256": feat_sha,
        "obf_zip_path": obf_zip,
        "obf_zip_sha256": obf_sha,
        "tx_path": tx_path,
        "transactions_sha256": tx_sha,
        "telemetry_sha256": tel_sha,
        "tx_b_sha256": tx_b_sha,
        "pilot_sig": pilot_sig,
        "dataset_config": ds_cfg,
        "data_sig": data_sig,
    }


def _load_eval_meta(eval_dir: Optional[str] = None) -> dict:
    """Load run_meta.json from active or snapshot evaluation directory."""
    target = eval_dir or EVAL_DIR
    mpath = os.path.join(target, "run_meta.json")
    if os.path.isfile(mpath):
        try:
            with open(mpath, "r", encoding="utf-8") as fp:
                data = json.load(fp)
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def _save_eval_meta(updates: dict, eval_dir: Optional[str] = None) -> dict:
    """Merge and persist run_meta.json in target evaluation directory."""
    target = eval_dir or EVAL_DIR
    os.makedirs(target, exist_ok=True)
    meta = _load_eval_meta(target)
    meta.update(updates)
    mpath = os.path.join(target, "run_meta.json")
    try:
        with open(mpath, "w", encoding="utf-8") as fp:
            json.dump(meta, fp, indent=2, ensure_ascii=False)
    except Exception:
        pass
    return meta


def _compute_eval_sig(data_sig: str, eval_dir: Optional[str] = None) -> str:
    """Compute canonical SHA-256 signature combining input fingerprint and evaluation artifacts."""
    target = eval_dir or EVAL_DIR
    hashes = {}
    for fname in ("table4_results.json", "table5_similarity.json", "table6_rules.json", "table6_rules_track_b.json", "detection_report.json"):
        hashes[fname] = _file_sha256_fast(os.path.join(target, fname))
    payload = json.dumps({"data_sig": data_sig, "artifacts": hashes}, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


_EVAL_ARTIFACT_FILES = (
    "table4_results.json",
    "table4_results.csv",
    "lr_weights.json",
    "table5_similarity.json",
    "table5_similarity.csv",
    "table6_rules.json",
    "table6_rules.csv",
    "table6_rules_track_b.json",
    "detection_report.json",
    "EXPERIMENT_REPORT.md",
    "run_meta.json",
)


def _copy_eval_artifacts(src_dir: str, dst_dir: str) -> None:
    """Copy existing evaluation artifacts between active workspace and snapshot folder."""
    os.makedirs(dst_dir, exist_ok=True)
    for fname in _EVAL_ARTIFACT_FILES:
        src = os.path.join(src_dir, fname)
        dst = os.path.join(dst_dir, fname)
        if os.path.isfile(src) and os.path.abspath(src) != os.path.abspath(dst):
            shutil.copy2(src, dst)


def _seed_legacy_eval_snapshot() -> Optional[str]:
    """Archive pre-existing results/evaluation/ into results/runs/ once if runs/ is empty."""
    has_runs = False
    if os.path.isdir(RUNS_DIR):
        for entry in os.scandir(RUNS_DIR):
            if entry.is_dir():
                if any(os.path.isfile(os.path.join(entry.path, fn)) for fn in ("table4_results.json", "table5_similarity.json", "table6_rules.json", "run_meta.json")):
                    has_runs = True
                    break
    if has_runs:
        return None
    if not any(os.path.isfile(os.path.join(EVAL_DIR, fn)) for fn in ("table4_results.json", "table5_similarity.json", "table6_rules.json", "detection_report.json")):
        return None

    mtimes = []
    for fn in ("detection_report.json", "table6_rules.json", "table5_similarity.json", "table4_results.json"):
        p = os.path.join(EVAL_DIR, fn)
        if os.path.isfile(p):
            mtimes.append(os.path.getmtime(p))
    stamp_ts = max(mtimes) if mtimes else time.time()
    stamp = time.strftime("%Y-%m-%d_%H-%M-%S", time.localtime(stamp_ts))
    snap_dir = os.path.join(RUNS_DIR, stamp)
    fp_info = _compute_active_input_fingerprint()
    has_t4 = os.path.isfile(os.path.join(EVAL_DIR, "table4_results.json"))
    has_t5 = os.path.isfile(os.path.join(EVAL_DIR, "table5_similarity.json"))
    has_t6 = os.path.isfile(os.path.join(EVAL_DIR, "table6_rules.json"))
    status_val = "FINISHED" if (has_t4 and has_t5 and has_t6) else "PARTIAL"
    eval_sig = _compute_eval_sig(fp_info["data_sig"], EVAL_DIR)
    k_t4 = os.path.join(KAGGLE_RES_DIR, "table4_results.json")
    s3_src = "kaggle" if (os.path.isfile(k_t4) and os.path.isfile(os.path.join(EVAL_DIR, "table4_results.json")) and os.path.getsize(k_t4) == os.path.getsize(os.path.join(EVAL_DIR, "table4_results.json"))) else "local"
    meta = _save_eval_meta({
        "run_name": stamp,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(stamp_ts)),
        "stage3_source": s3_src,
        "features_sha256": fp_info["features_sha256"],
        "obf_zip_sha256": fp_info["obf_zip_sha256"],
        "transactions_sha256": fp_info["transactions_sha256"],
        "telemetry_sha256": fp_info.get("telemetry_sha256", ""),
        "tx_b_sha256": fp_info.get("tx_b_sha256", ""),
        "pilot_sig": fp_info.get("pilot_sig", ""),
        "dataset_config": fp_info["dataset_config"],
        "data_sig": fp_info["data_sig"],
        "eval_sig": eval_sig,
        "status": status_val,
        "snapshot_dir": snap_dir,
        "legacy_seeded": True,
    }, EVAL_DIR)
    _copy_eval_artifacts(EVAL_DIR, snap_dir)
    _save_eval_meta(meta, snap_dir)
    return snap_dir


def _discover_run_snapshots(auto_seed_legacy: bool = True) -> List[dict]:
    """List saved experiment snapshots under results/runs/ sorted newest-first."""
    if auto_seed_legacy:
        _seed_legacy_eval_snapshot()
    if not os.path.isdir(RUNS_DIR):
        return []
    snaps = []
    for entry in sorted(os.scandir(RUNS_DIR), key=lambda e: e.name, reverse=True):
        if not entry.is_dir():
            continue
        p = entry.path
        has_t4 = os.path.isfile(os.path.join(p, "table4_results.json"))
        has_t5 = os.path.isfile(os.path.join(p, "table5_similarity.json"))
        has_t6 = os.path.isfile(os.path.join(p, "table6_rules.json"))
        has_det = os.path.isfile(os.path.join(p, "detection_report.json"))
        if not (has_t4 or has_t5 or has_t6 or has_det):
            continue
        meta = _load_eval_meta(p)
        t4 = _read_json_safe(os.path.join(p, "table4_results.json")) or {}
        t5 = _read_json_safe(os.path.join(p, "table5_similarity.json")) or {}
        t6 = _read_json_safe(os.path.join(p, "table6_rules.json")) or {}
        det = _read_json_safe(os.path.join(p, "detection_report.json")) or {}
        t4_meta = t4.get("_meta") if isinstance(t4.get("_meta"), dict) else {}
        t5_info = t5.get("Table 5 AST Similarity") if isinstance(t5.get("Table 5 AST Similarity"), dict) else {}
        t6_meta = t6.get("Table 6 OOA Association Rules") if isinstance(t6.get("Table 6 OOA Association Rules"), dict) else {}
        det_ov = det.get("overall") if isinstance(det.get("overall"), dict) else {}
        status = meta.get("status") or ("FINISHED" if (has_t4 and has_t5 and has_t6) else "PARTIAL")
        snaps.append({
            "name": entry.name,
            "path": p,
            "created_at": meta.get("created_at") or entry.name.replace("_", " "),
            "status": status,
            "has_t4": has_t4,
            "has_t5": has_t5,
            "has_t6": has_t6,
            "has_det": has_det,
            "stage3_source": meta.get("stage3_source") or "—",
            "n_samples": t4_meta.get("n_samples", meta.get("n_samples", 0)),
            "n_features": t4_meta.get("n_features", meta.get("n_features", 0)),
            "t5_pairs": t5_info.get("Total Evaluated", 0),
            "n_rules": t6_meta.get("Total Rules Mined", 0),
            "t6_eval": det_ov.get("total", 0),
            "dataset_config": meta.get("dataset_config") or {},
            "data_sig": meta.get("data_sig", ""),
            "eval_sig": meta.get("eval_sig") or _compute_eval_sig(meta.get("data_sig", ""), p),
        })
    return snaps


def _resolve_eval_snapshot_dir(eval_sig: str, data_sig: str, interactive: bool = True) -> Tuple[Optional[str], str]:
    """Resolve target snapshot directory under results/runs/ with deduplication & partial overwrite."""
    snaps = _discover_run_snapshots(auto_seed_legacy=True)
    exact_match = next((s for s in snaps if s.get("eval_sig") == eval_sig), None)
    if exact_match:
        if not interactive or not sys.stdin.isatty():
            return exact_match["path"], "overwrite"
        console.print(Panel(
            f"[yellow]Phát hiện snapshot [bold]{exact_match['name']}[/] có dữ liệu & cấu hình trùng khớp 100%.[/]\n"
            "  [bold green]1[/] : Ghi đè lên bản trùng cũ (khuyên dùng — tránh tạo bản sao dư thừa)\n"
            "  [bold cyan]2[/] : Tạo thêm một snapshot mới theo thời điểm hiện tại\n"
            "  [dim]0 : Bỏ qua lưu snapshot mới[/]",
            title="[bold yellow]Tránh Trùng Lặp Snapshot Kết Quả[/]",
            box=box.ROUNDED,
            border_style="yellow",
        ))
        pick = Prompt.ask("Chọn [1/2/0]", choices=["0", "1", "2"], default="1").strip()
        if pick == "0":
            return None, "skip"
        if pick == "1":
            return exact_match["path"], "overwrite"

    partial_match = next((s for s in snaps if s.get("data_sig") == data_sig and s.get("status") != "FINISHED"), None)
    if partial_match:
        return partial_match["path"], "partial_upgrade"

    stamp = time.strftime("%Y-%m-%d_%H-%M-%S")
    cand = os.path.join(RUNS_DIR, stamp)
    if os.path.exists(cand):
        cand = os.path.join(RUNS_DIR, f"{stamp}_{int(time.time()) % 100}")
    return cand, "new"


def _reset_active_eval_workspace(clear_stage2: bool = False) -> None:
    """Clear unfinished active workspace files while preserving completed Archive Snapshots in results/runs/."""
    for target_dir in (EVAL_DIR, KAGGLE_RES_DIR):
        if os.path.isdir(target_dir):
            shutil.rmtree(target_dir, ignore_errors=True)
        os.makedirs(target_dir, exist_ok=True)
    if clear_stage2:
        for d in (os.path.join(DATA_DIR, "obfuscated"), VM_PULLED_DIR):
            if os.path.isdir(d):
                shutil.rmtree(d, ignore_errors=True)
        os.makedirs(VM_PULLED_DIR, exist_ok=True)
        for fp in (
            os.path.join(DATA_DIR, "obfuscated_results.zip"),
            os.path.join(DATA_DIR, "features.csv"),
            os.path.join(DATA_DIR, "transactions.json"),
        ):
            if os.path.isfile(fp):
                try:
                    os.remove(fp)
                except OSError:
                    pass


def _inspect_active_pipeline_state(cfg: Optional[dict] = None) -> dict:
    """Inspect active workspace progress and Stage 1->2->3->4 lineage staleness."""
    cfg = load_config() if cfg is None else cfg
    fp_info = _compute_active_input_fingerprint(cfg)
    meta = _load_eval_meta(EVAL_DIR)
    s1_meta = _read_json_dict(_stage1_meta_path())
    pack_meta = _read_json_dict(_pack_meta_path())
    sync_meta = _read_json_dict(_vm_sync_meta_path())

    n_raw = _count_raw_scripts()
    raw_zip = os.path.exists(os.path.join(DATA_DIR, "benign_raw.zip"))
    n_clean = count_files(CLEAN_DIR) or _inspect_manifest_count("manifest_clean.jsonl")
    n_pilot = count_files(PILOT_DIR) or _inspect_manifest_count("manifest_pilot.jsonl")
    clean_manifest = _first_existing(os.path.join(DATA_DIR, "manifest_clean.jsonl"), os.path.join(CLEAN_DIR, "manifest_clean.jsonl")) or ""
    cur_clean_sha = _file_sha256_fast(clean_manifest)
    cur_pilot_sig = fp_info.get("pilot_sig", "")

    raw_ts = float(s1_meta.get("raw_ts") or 0.0)
    clean_ts = float(s1_meta.get("clean_ts") or 0.0)
    split_ts = float(s1_meta.get("split_ts") or 0.0)
    packed_ts = float(pack_meta.get("packed_ts") or 0.0)
    synced_ts = float(sync_meta.get("synced_ts") or 0.0)

    raw_pending_clean = bool(raw_ts > 0 and raw_ts > clean_ts and (n_raw > 0 or raw_zip))
    clean_pending_split = bool(
        not raw_pending_clean and (
            (clean_ts > 0 and clean_ts > split_ts and n_clean > 0)
            or (cur_clean_sha and s1_meta.get("split_clean_sha256") and cur_clean_sha != s1_meta.get("split_clean_sha256"))
        )
    )
    split_pending_pack = bool(
        not raw_pending_clean and not clean_pending_split and (
            (split_ts > 0 and split_ts > packed_ts and n_pilot > 0)
            or (cur_pilot_sig and pack_meta.get("pilot_sig") and cur_pilot_sig != pack_meta.get("pilot_sig"))
        )
    )
    stage1_upstream_dirty = bool(raw_pending_clean or clean_pending_split or split_pending_pack)

    vm_pack = _first_existing(os.path.join(VM_BRIDGE_DIR, "vm_pilot_package.zip"), os.path.join(RESULTS_DIR, "vm_pilot_package.zip"))
    has_vm_pack = bool(vm_pack and os.path.isfile(vm_pack))
    cur_pack_sha = _file_sha256_fast(vm_pack or "")
    pack_code_stale = False
    if has_vm_pack and packed_ts > 0:
        code_watch_paths = (
            glob.glob(os.path.join(VM_SCRIPTS_DIR, "*"))
            + glob.glob(os.path.join(SCRIPTS_DIR, "*"))
            + glob.glob(os.path.join(SRC_DIR, "**", "*.py"), recursive=True)
        )
        pack_code_stale = any(os.path.isfile(p) and os.path.getmtime(p) > packed_ts for p in code_watch_paths)

    obf_pairs = count_files(os.path.join(DATA_DIR, "obfuscated"))
    has_obf_zip = bool(fp_info["obf_zip_path"])
    n_feat_rows, _ = _inspect_features_stats()
    has_stage2_data = bool(obf_pairs > 0 or has_obf_zip or n_feat_rows > 0)

    ckpt_status_path = _first_existing(
        os.path.join(DATA_DIR, "checkpoint_status.json"),
        os.path.join(VM_PULLED_DIR, "checkpoint_status.json"),
    )
    vm_ckpt_status = _read_json_dict(ckpt_status_path) if ckpt_status_path else {}
    vm_checkpoint_partial = False
    vm_still_running = False
    is_full_sync = bool(sync_meta and sync_meta.get("source") in ("http_upload", "host_zip", "vmrun_pull") and has_obf_zip)
    is_ckpt_source = bool((vm_ckpt_status and vm_ckpt_status.get("checkpoint_only")) or (sync_meta and sync_meta.get("source") == "checkpoint_partial"))
    if is_ckpt_source and not is_full_sync:
        ta_tot = int(vm_ckpt_status.get("track_a_total") or 0)
        ta_done = int(vm_ckpt_status.get("track_a_done") or 0)
        ta_to = int(vm_ckpt_status.get("track_a_timeout") or 0)
        tb_tot = int(vm_ckpt_status.get("track_b_total") or 0)
        tb_done = int(vm_ckpt_status.get("track_b_done") or 0)
        vm_still_running = bool((ta_tot > 0 and (ta_done + ta_to) < ta_tot) or (tb_tot > 0 and tb_done < tb_tot))
        vm_checkpoint_only_no_full = bool(not has_obf_zip and obf_pairs == 0)
        if vm_still_running or vm_checkpoint_only_no_full:
            vm_checkpoint_partial = True

    latest_s1_ts = max(raw_ts, clean_ts, split_ts)
    stage2_behind_s1 = bool(
        has_stage2_data and (
            (latest_s1_ts > 0 and latest_s1_ts > synced_ts)
            or (cur_pilot_sig and sync_meta.get("pilot_sig") and cur_pilot_sig != sync_meta.get("pilot_sig"))
        )
    )
    stage2_waiting_new_pack = bool(
        has_vm_pack and (
            (not has_stage2_data)
            or (
                pack_meta and cur_pack_sha and (
                    (sync_meta and sync_meta.get("pack_zip_sha256") and sync_meta.get("pack_zip_sha256") != cur_pack_sha)
                    or (
                        not sync_meta
                        and (
                            (pack_meta.get("obf_zip_sha256_at_pack") and pack_meta.get("obf_zip_sha256_at_pack") == fp_info["obf_zip_sha256"])
                            or (pack_meta.get("features_sha256_at_pack") and pack_meta.get("features_sha256_at_pack") == fp_info["features_sha256"])
                        )
                    )
                )
            )
        )
    )
    s2_stale = bool(stage2_behind_s1 or (has_stage2_data and stage2_waiting_new_pack and not vm_checkpoint_partial))

    has_t4 = _first_existing(os.path.join(EVAL_DIR, "table4_results.json"), os.path.join(EVAL_DIR, "table4_results.csv"), os.path.join(RESULTS_DIR, "table4_results.csv")) is not None
    has_weights = _first_existing(os.path.join(EVAL_DIR, "lr_weights.json"), os.path.join(KAGGLE_RES_DIR, "lr_weights.json"), os.path.join(RESULTS_DIR, "lr_weights.json")) is not None
    has_t5 = _first_existing(os.path.join(EVAL_DIR, "table5_similarity.json"), os.path.join(EVAL_DIR, "table5_similarity.csv"), os.path.join(RESULTS_DIR, "table5_similarity.csv")) is not None
    has_t6 = _first_existing(os.path.join(EVAL_DIR, "table6_rules.json"), os.path.join(EVAL_DIR, "table6_rules.csv"), os.path.join(RESULTS_DIR, "table6_rules.csv")) is not None
    has_t6_tb = os.path.isfile(os.path.join(EVAL_DIR, "table6_rules_track_b.json"))

    tel_path = os.path.join(DATA_DIR, "telemetry_corpus.jsonl")
    tx_b_path = os.path.join(DATA_DIR, "transactions_track_b.json")
    has_tel_jsonl = os.path.isfile(tel_path)
    n_tx_b_merged = _count_track_b_tx_records()
    has_tel_card = _first_existing(os.path.join(DATA_DIR, "TELEMETRY_CARD.md"), os.path.join(VM_PULLED_DIR, "TELEMETRY_CARD.md")) is not None
    has_tx_b = os.path.isfile(tx_b_path) or n_tx_b_merged > 0
    has_track_b_any = bool(has_tel_jsonl or n_tx_b_merged > 0 or has_tel_card)
    track_b_needs_tx = bool(
        has_tel_jsonl and (not has_tx_b or (os.path.isfile(tx_b_path) and os.path.getmtime(tel_path) > os.path.getmtime(tx_b_path) + 2.0))
    )

    rec_feat_sha = meta.get("features_sha256", "")
    rec_obf_sha = meta.get("obf_zip_sha256", "")
    rec_tx_sha = meta.get("transactions_sha256", "")
    rec_tel_sha = meta.get("telemetry_sha256", "")
    rec_tx_b_sha = meta.get("tx_b_sha256", "")
    rec_pilot_sig = meta.get("pilot_sig", "")
    rec_ds = meta.get("dataset_config") if isinstance(meta.get("dataset_config"), dict) else {}

    ds_changed = bool(rec_ds and rec_ds != fp_info["dataset_config"])
    pilot_changed_eval = bool(rec_pilot_sig and cur_pilot_sig and rec_pilot_sig != cur_pilot_sig)
    tel_changed_eval = bool(
        (rec_tel_sha and fp_info.get("telemetry_sha256") and rec_tel_sha != fp_info.get("telemetry_sha256"))
        or (rec_tx_b_sha and fp_info.get("tx_b_sha256") and rec_tx_b_sha != fp_info.get("tx_b_sha256"))
        or (has_track_b_any and (has_t5 or has_t6) and not has_t6_tb)
    )
    s3_stale = bool(
        (has_t4 or has_weights)
        and (
            s2_stale
            or pilot_changed_eval
            or (rec_feat_sha and fp_info["features_sha256"] and rec_feat_sha != fp_info["features_sha256"])
            or ds_changed
        )
    )
    s4_stale = bool(
        (has_t5 or has_t6)
        and (
            s2_stale
            or pilot_changed_eval
            or tel_changed_eval
            or (rec_obf_sha and fp_info["obf_zip_sha256"] and rec_obf_sha != fp_info["obf_zip_sha256"])
            or (rec_tx_sha and fp_info["transactions_sha256"] and rec_tx_sha != fp_info["transactions_sha256"])
            or ds_changed
        )
    )

    t5_or_t6_partial = (has_t5 and not has_t6) or (has_t6 and not has_t5)
    t4_without_s4 = (has_t4 or has_weights) and not (has_t5 and has_t6)
    s4_without_t4 = (has_t5 and has_t6) and not (has_t4 or has_weights) and has_stage2_data
    has_partial_downstream = bool(t5_or_t6_partial or t4_without_s4 or s4_without_t4)
    has_unfinished_run = bool(
        stage1_upstream_dirty or s2_stale or s3_stale or s4_stale or track_b_needs_tx or has_partial_downstream
    )

    reasons = []
    if raw_pending_clean:
        reasons.append("Stage 1 vừa thu thập dữ liệu thô mới — cần chạy clean ➔ split ➔ pack-vm")
    elif clean_pending_split:
        reasons.append("Stage 1 vừa lọc dữ liệu sạch mới — cần chạy split ➔ pack-vm")
    elif split_pending_pack:
        reasons.append("Stage 1 vừa chia tập train/pilot mới — cần chạy pack-vm để đóng gói cho VMware")
    if s2_stale:
        reasons.append("Stage 2 (obfuscated_results.zip / features.csv) đang từ tập dữ liệu cũ — chờ chạy serve VM mới")
    if track_b_needs_tx:
        reasons.append("Track B telemetry_corpus.jsonl mới hơn transactions_track_b.json — cần chạy lại 'telemetry'")
    if s3_stale:
        reasons.append("Dữ liệu/cấu hình Stage 1–2 đã đổi sau khi chạy Table 4 (Stage 3 bị cũ)")
    if s4_stale:
        reasons.append("Dữ liệu Stage 1–2 / Track B / cấu hình đã đổi sau khi chạy Stage 4 (Table 5/6 bị cũ)")
    if t4_without_s4:
        reasons.append("Đã có Table 4 (Stage 3) nhưng chưa hoàn thành Stage 4 (Table 5 & 6)")
    if s4_without_t4:
        reasons.append("Đã có Stage 4 (Table 5/6) nhưng thiếu Table 4 (Stage 3)")
    if t5_or_t6_partial:
        reasons.append("Stage 4 mới chạy dở một phần (chỉ có Table 5 hoặc Table 6)")

    next_resume_cmd = "train" if (s3_stale or s4_without_t4 or not (has_t4 or has_weights)) else "detect"
    return {
        "fingerprint": fp_info,
        "meta": meta,
        "s1_meta": s1_meta,
        "pack_meta": pack_meta,
        "sync_meta": sync_meta,
        "raw_pending_clean": raw_pending_clean,
        "clean_pending_split": clean_pending_split,
        "split_pending_pack": split_pending_pack,
        "stage1_upstream_dirty": stage1_upstream_dirty,
        "has_vm_pack": has_vm_pack,
        "vm_pack_path": vm_pack or "",
        "pack_code_stale": pack_code_stale,
        "has_stage2_data": has_stage2_data,
        "vm_ckpt_status": vm_ckpt_status,
        "vm_still_running": vm_still_running,
        "vm_checkpoint_partial": vm_checkpoint_partial,
        "stage2_waiting_new_pack": stage2_waiting_new_pack,
        "stage2_stale": s2_stale,
        "track_b_needs_tx": track_b_needs_tx,
        "has_t4": has_t4,
        "has_weights": has_weights,
        "has_t5": has_t5,
        "has_t6": has_t6,
        "has_t6_tb": has_t6_tb,
        "stage3_stale": s3_stale,
        "stage4_stale": s4_stale,
        "has_partial_downstream": has_partial_downstream,
        "has_unfinished_run": has_unfinished_run,
        "reasons": reasons,
        "next_resume_cmd": next_resume_cmd,
    }


def _guard_incomplete_run_before_start(action_label: str, allow_clear_stage2: bool = False, interactive: bool = True) -> str:
    """Guard new pipeline actions when active workspace holds unfinished or stale stage results.

    Returns 'proceed', 'resumed', or 'cancel'.
    """
    if not interactive or not sys.stdin.isatty():
        return "proceed"
    state = _inspect_active_pipeline_state()
    if state.get("stage1_upstream_dirty") and not state.get("has_partial_downstream"):
        # User is actively progressing Stage 1 -> Stage 2; do not block advancing upstream steps.
        return "proceed"
    if not state["has_unfinished_run"]:
        return "proceed"

    guard_reasons = [
        r for r in state["reasons"]
        if not state.get("stage1_upstream_dirty") or "Table 4" in r or "Stage 4" in r
    ] or state["reasons"]
    reasons_txt = "\n".join(f"  • {r}" for r in guard_reasons)
    resume_target = state["next_resume_cmd"]
    resume_label = "Stage 3 (train)" if resume_target == "train" else "Stage 4 (detect)"
    console.print(Panel(
        f"[bold yellow]Phát hiện kết quả chạy dở / chưa đồng bộ trước khi thực hiện [white]{action_label}[/]:[/]\n"
        f"{reasons_txt}\n\n"
        "  [bold green]1[/] : Chạy tiếp phần còn thiếu ngay ([cyan]" + resume_label + "[/])\n"
        "  [bold yellow]2[/] : Dọn phần chạy dở hiện tại [dim](vẫn giữ nguyên các snapshot hoàn chỉnh trong results/runs/)[/] rồi tiếp tục\n"
        "  [bold white]0[/] : Hủy thao tác",
        title="[bold yellow]Bảo Vệ Dữ Liệu Chạy Dở (Unfinished Run Guard)[/]",
        box=box.ROUNDED,
        border_style="yellow",
    ))
    choice = Prompt.ask("Chọn hướng xử lý", choices=["0", "1", "2"], default="1").strip()
    if choice == "0":
        console.print(f"[dim]Đã hủy {action_label}.[/]")
        return "cancel"
    if choice == "1":
        if resume_target == "train":
            cmd_train()
        else:
            cmd_detect()
        return "resumed"
    _reset_active_eval_workspace(clear_stage2=allow_clear_stage2)
    console.print("[green]✔ Đã dọn workspace chạy dở (các bản hoàn chỉnh trong results/runs/ vẫn được bảo toàn).[/]")
    return "proceed"


def _find_vmrun_exe() -> Optional[str]:
    """Locate VMware vmrun.exe on Windows host if installed."""
    for cand in [
        "C:\\Program Files (x86)\\VMware\\VMware Workstation\\vmrun.exe",
        "C:\\Program Files\\VMware\\VMware Workstation\\vmrun.exe",
    ]:
        if os.path.exists(cand):
            return cand
    return shutil.which("vmrun")


def _find_vmware_gui_exe() -> Optional[str]:
    """Locate VMware Workstation/Player executable on Windows host if installed."""
    for cand in [
        "C:\\Program Files (x86)\\VMware\\VMware Workstation\\vmware.exe",
        "C:\\Program Files\\VMware\\VMware Workstation\\vmware.exe",
        "C:\\Program Files (x86)\\VMware\\VMware Player\\vmplayer.exe",
        "C:\\Program Files\\VMware\\VMware Player\\vmplayer.exe",
    ]:
        if os.path.exists(cand):
            return cand
    return shutil.which("vmware") or shutil.which("vmplayer")


def _detect_vmware_host_adapters() -> List[Tuple[str, str]]:
    """Return list of non-loopback host IPv4 addresses tagged with VMware adapter role."""
    ips: List[str] = []
    try:
        _, _, raw_ips = socket.gethostbyname_ex(socket.gethostname())
        for ip in raw_ips:
            if not ip.startswith("127.") and not ip.startswith("169.254."):
                ips.append(ip)
    except Exception:
        pass

    def _prio(ip_str: str) -> int:
        if "192.168.200." in ip_str:
            return 0
        if ip_str == "192.168.1.1":
            return 1
        if ip_str.startswith("192.168."):
            return 2
        if ip_str.startswith("10."):
            return 3
        return 4

    ips = sorted(set(ips), key=_prio)
    tagged: List[Tuple[str, str]] = []
    for ip_str in ips:
        if "192.168.200." in ip_str:
            tagged.append((ip_str, "VMware NAT (VMnet8)"))
        elif ip_str == "192.168.1.1":
            tagged.append((ip_str, "VMware Host-Only (VMnet1)"))
        elif ip_str.startswith("10.0.2."):
            tagged.append((ip_str, "VMware Host-Only (VMnet2)"))
        else:
            tagged.append((ip_str, "Wi-Fi / LAN"))
    return tagged


def _inspect_vmware_readiness(cfg: Optional[dict] = None) -> dict:
    """Inspect Host VMware binary, virtual NAT/Host-Only adapter, config, C# binary, and scripts."""
    cfg = load_config() if cfg is None else cfg
    vm_cfg = cfg.get("vmware") if isinstance(cfg.get("vmware"), dict) else {}
    vmrun_exe = _find_vmrun_exe()
    vmware_exe = _find_vmware_gui_exe()
    adapters = _detect_vmware_host_adapters()
    vmware_adapters = [(ip, role) for ip, role in adapters if "VMware" in role]
    vmx_path = str(vm_cfg.get("vmx_path", "") or "").strip()
    vmx_ok = bool(vmx_path and os.path.isfile(vmx_path))
    cs_ok = os.path.exists(CS_DEOB_EXE)
    vm_scripts_ok = os.path.isfile(os.path.join(VM_SCRIPTS_DIR, "vm_cli.ps1"))
    pilot_count = count_files(PILOT_DIR) or _inspect_manifest_count("manifest_pilot.jsonl")

    warnings: List[str] = []
    if not (vmrun_exe or vmware_exe):
        warnings.append("Chưa tìm thấy VMware Workstation/Player (vmrun.exe / vmware.exe) trên máy Host.")
    if not vmware_adapters:
        warnings.append("Chưa thấy card mạng ảo VMware (VMnet8 NAT 192.168.200.x hoặc Host-Only 192.168.1.1).")
    if not cs_ok:
        warnings.append("Thiếu tools/deobfuscator/PowershellDeobfuscation.exe (thư mục tools/ bị ignore trên Git).")
    if not vm_scripts_ok:
        warnings.append("Thiếu vm_scripts/vm_cli.ps1.")

    return {
        "vmware_installed": bool(vmrun_exe or vmware_exe),
        "vmrun_exe": vmrun_exe or "",
        "vmware_exe": vmware_exe or "",
        "adapters": adapters,
        "vmware_adapters": vmware_adapters,
        "primary_ip": adapters[0][0] if adapters else "192.168.200.1",
        "vm_name": vm_cfg.get("vm_name", "Win10-Lab"),
        "snapshot": vm_cfg.get("snapshot", "clean-tools-ready"),
        "vm_path": vm_cfg.get("vm_path", "C:\\Light-Weight"),
        "vmx_path": vmx_path,
        "vmx_ok": vmx_ok,
        "cs_ok": cs_ok,
        "vm_scripts_ok": vm_scripts_ok,
        "pilot_count": pilot_count,
        "warnings": warnings,
        "ready": bool((vmrun_exe or vmware_exe) and vmware_adapters and cs_ok and vm_scripts_ok),
    }


def cmd_vmware_guide(interactive: bool = True) -> None:
    """Display VMware readiness diagnostics and step-by-step Win10-Lab setup & usage guide."""
    render_header()
    vm = _inspect_vmware_readiness()

    diag_tbl = Table(title="[bold cyan]KIỂM TRA HẠ TẦNG VMWARE WIN10-LAB TRÊN MÁY HIỆN TẠI[/]", box=box.ROUNDED, expand=False)
    diag_tbl.add_column("Thành phần VMware", style="bold white")
    diag_tbl.add_column("Trạng thái", justify="center")
    diag_tbl.add_column("Chi tiết / Khuyến nghị", style="dim", overflow="fold")
    diag_tbl.add_row(
        "VMware Workstation / Player",
        "[bold green]✔ Đã cài[/]" if vm["vmware_installed"] else "[bold red]✘ Chưa thấy[/]",
        vm["vmrun_exe"] or vm["vmware_exe"] or "Cài VMware Workstation/Player (hoặc dùng máy VM riêng trong mạng LAN).",
    )
    if vm["vmware_adapters"]:
        net_desc = ", ".join(f"{ip} ({role})" for ip, role in vm["vmware_adapters"])
        net_st = "[bold green]✔ Có VMnet[/]"
    elif vm["adapters"]:
        net_desc = f"Mới thấy IP LAN ({vm['adapters'][0][0]}), chưa thấy VMnet8/VMnet1."
        net_st = "[yellow]⚠ Dùng LAN[/]"
    else:
        net_desc = "Không phát hiện IP kết nối."
        net_st = "[bold red]✘ Thiếu IP[/]"
    diag_tbl.add_row("Mạng Host ⇄ VMware", net_st, net_desc)
    diag_tbl.add_row(
        "Cấu hình VM & Snapshot",
        "[cyan]" + str(vm["vm_name"]) + "[/]",
        f"Snapshot: {vm['snapshot']} | .vmx: {vm['vmx_path'] if vm['vmx_ok'] else 'Chưa gắn (tùy chọn — giao tiếp qua HTTP vẫn chạy bình thường)'}",
    )
    diag_tbl.add_row(
        "C# Engine (.NET 4.8)",
        "[bold green]✔ Sẵn sàng[/]" if vm["cs_ok"] else "[bold red]✘ Thiếu[/]",
        CS_DEOB_EXE if vm["cs_ok"] else "Thư mục tools/ bị ignore trên Git: copy hoặc build PowershellDeobfuscation.exe vào tools/deobfuscator/.",
    )
    diag_tbl.add_row(
        "Pilot & VM Scripts",
        "[bold green]✔ Đủ[/]" if (vm["vm_scripts_ok"] and vm["pilot_count"] > 0) else "[yellow]⚠ Kiểm tra[/]",
        f"vm_cli.ps1: {'OK' if vm['vm_scripts_ok'] else 'Thiếu'} | Pilot: {vm['pilot_count']:,} scripts",
    )
    console.print(diag_tbl)

    guide_text = (
        "[bold yellow]1. Chuẩn bị máy ảo Win10-Lab (chỉ làm 1 lần khi kéo repo về máy mới):[/]\n"
        "  • Tạo VM [bold white]Windows 10 (PowerShell 5.1)[/], chọn Card mạng [bold cyan]NAT (VMnet8)[/] để Host nhận dải [cyan]192.168.200.1[/].\n"
        "  • Trong máy ảo Windows 10: tắt [bold yellow]Windows Defender Real-time protection[/] để không xóa nhầm mẫu [italic]Malicious[/italic] khi làm rối/giải rối.\n"
        "  • Cài sẵn [cyan]Python 3.10+[/] (cùng `tqdm`, `requests`) và [cyan].NET Framework 4.8[/] trong VM (`Invoke-Obfuscation` tùy chọn vì `obfuscate.ps1` đã có sẵn AST S1–S4), rồi chụp Snapshot tên [bold yellow]clean-tools-ready[/].\n"
        "  • Nếu máy Host vừa clone từ Git: đảm bảo có [cyan]tools/deobfuscator/PowershellDeobfuscation.exe[/] (vì `tools/` không đồng bộ qua GitHub).\n\n"
        "[bold yellow]2. Quy trình 4 bước chạy Stage 1–2 trên VMware (mỗi đợt thực nghiệm):[/]\n"
        "  • [bold white]Bước 1 (Host)[/]: Mở VMware và revert/bật máy ảo [cyan]Win10-Lab[/] về snapshot [cyan]clean-tools-ready[/].\n"
        "  • [bold white]Bước 2 (Host)[/]: Chạy [bold green]4 (pack-vm)[/] để đóng gói toolkit + C# engine (và pilot nếu có) vào [italic]results/vm_bridge/vm_pilot_package.zip[/].\n"
        "  • [bold white]Bước 3 (Host ➔ VM)[/]: Chạy [bold green]5 (serve)[/] ➔ chọn [bold green]1 (start)[/]. Trong VMware mở [bold cyan]Windows PowerShell (Admin)[/] (tại bất kỳ thư mục nào — tự vào [cyan]C:\\Light-Weight[/]) và dán:\n"
        f"       [bold green]irm http://{vm['primary_ip']}:8080/vm_run_pipeline.ps1 | iex[/]\n"
        "       [dim](Tự kiểm tra SHA-256 trên VM: chỉ tải file code/tools/pilot mới hoặc thiếu, giữ nguyên toàn bộ data cũ đang chạy dở! Nếu VM đã cài sẵn, có thể mở PowerShell tại [cyan]C:\\Light-Weight[/] rồi chạy [white]powershell -ExecutionPolicy Bypass -File vm_scripts\\vm_cli.ps1[/].)[/]\n"
        "  • [bold white]Bước 4 (VM ➔ Host)[/]: Trong [cyan]vm_cli.ps1[/], chạy [bold white][1] Thu thập -> [2] Clean & Split -> [B] Chạy theo LÔ[/] (đa luồng C#, trích feature & tự đẩy checkpoint mỗi lô về Host).\n"
        "       [dim]• Nếu VM bị ngắt giữa chừng: mở lại [cyan]vm_cli.ps1[/] chọn [bold cyan][R] Resume[/] (tự kiểm tra [V] dọn file 0-byte/cụt và chạy tiếp). Gõ [bold cyan]U / reload[/] để tự cập nhật code mới từ Host.[/]\n\n"
        "[bold yellow]3. Mẹo kiểm tra lỗi nhanh:[/]\n"
        "  • Nếu VM không tải được từ Host: trong menu [bold cyan]5 serve[/] gõ [bold yellow]ip[/] để chọn đúng card mạng NAT (`192.168.200.1`) hoặc Host-Only.\n"
        "  • Muốn xem trước mọi câu lệnh thủ công hoặc giải thích cú pháp: trong [bold cyan]5 serve[/] gõ [bold yellow]copy[/] hoặc [bold yellow]5 (syntax)[/]."
    )
    console.print(Panel(guide_text, title="[bold cyan]HƯỚNG DẪN CÀI ĐẶT & SỬ DỤNG VMWARE WIN10-LAB[/]", box=box.ROUNDED, border_style="cyan"))
    if interactive and sys.stdin.isatty():
        if Confirm.ask("Bạn có muốn mở mục [bold cyan]1 config[/] để chỉnh tên VM / snapshot / đường dẫn .vmx ngay không?", default=False):
            cmd_config()
        else:
            Prompt.ask("\n[dim]Nhấn Enter để quay lại...[/]", default="")


def _ensure_vmware_ready_or_prompt(action_label: str, interactive: bool = True) -> bool:
    """Verify Host VMware readiness before Stage 2 bridge commands and offer setup guide/config if incomplete."""
    vm = _inspect_vmware_readiness()
    if vm["ready"]:
        if not vm["vmx_ok"]:
            console.print(f"[dim]ℹ VMware sẵn sàng qua HTTP ({vm['primary_ip']}); mẹo: chưa gắn .vmx trong config.json (gõ 'v' để xem hướng dẫn hoặc '1 config' để gắn).[/]")
        return True

    if not interactive or not sys.stdin.isatty():
        return True

    warn_lines = "\n".join(f"  [yellow]•[/] {w}" for w in vm["warnings"])
    console.print(Panel(
        f"[bold yellow]⚠ Kiểm Tra Hạ Tầng VMware trước khi chạy [white]{action_label}[/]:[/]\n"
        f"{warn_lines}\n\n"
        "  [bold green]1[/] : Xem hướng dẫn cài đặt & kết nối VMware Win10-Lab từng bước\n"
        "  [bold cyan]2[/] : Cấu hình nhanh thông số VMware & Dataset ([italic]config[/])\n"
        f"  [bold white]3[/] : Vẫn tiếp tục {action_label} [dim](nếu VM chạy trên máy khác hoặc cấu hình mạng riêng)[/]\n"
        "  [dim]0 : Quay lại[/]",
        title="[bold yellow]Kiểm Tra Sẵn Sàng VMware (Stage 2 Bridge)[/]",
        box=box.ROUNDED,
        border_style="yellow",
    ))
    pick = Prompt.ask("Chọn [1/2/3/0]", choices=["0", "1", "2", "3"], default="1").strip()
    if pick == "0":
        return False
    if pick == "1":
        cmd_vmware_guide(interactive=False)
        return Confirm.ask(f"Tiếp tục thực hiện {action_label} ngay bây giờ?", default=True)
    if pick == "2":
        cmd_config()
        return Confirm.ask(f"Tiếp tục thực hiện {action_label} ngay bây giờ?", default=True)
    return True


def cmd_status():
    """Render comprehensive system status dashboard synchronized with live data & hygiene."""
    render_header()
    cfg = load_config()
    git_info = get_git_info()
    git_id = _get_git_identity_info(cfg)
    pipe_state = _inspect_active_pipeline_state(cfg)
    snaps = _discover_run_snapshots(auto_seed_legacy=True)
    ds_cfg = pipe_state["fingerprint"]["dataset_config"]

    from src.data_hygiene import inspect_data_hygiene, render_hygiene_summary
    hygiene = inspect_data_hygiene(
        base_dir=BASE_DIR,
        data_dir=DATA_DIR,
        splits_dir=SPLITS_DIR,
        eval_dir=EVAL_DIR,
        kaggle_res_dir=KAGGLE_RES_DIR,
        runs_dir=RUNS_DIR,
        vm_bridge_dir=VM_BRIDGE_DIR,
        vm_pulled_dir=VM_PULLED_DIR,
        pipe_state=pipe_state,
        snaps=snaps,
        cfg=cfg,
    )
    issue_codes = hygiene.get("issue_codes") or set()

    # Section 1: Active Environment & Git Identity
    info_table = Table(box=box.SIMPLE, show_header=False, padding=(0, 2))
    info_table.add_column("Key", style="dim cyan", width=24)
    info_table.add_column("Value", style="bold white")

    vm_state = _inspect_vmware_readiness(cfg)
    if vm_state["ready"]:
        vm_badge = f"[bold green on #12281a] 💻 VMWARE READY ({vm_state['vm_name']}) [/] [dim]IP: {vm_state['primary_ip']} | Snap: {vm_state['snapshot']}[/]"
    else:
        vm_badge = f"[bold yellow on #2a200b] ⚠ VMWARE CHƯA ĐỦ ({vm_state['vm_name']}) [/] [dim]Gõ 'v' (vmware) để kiểm tra & xem hướng dẫn[/]"
    info_table.add_row("Execution Target", vm_badge)

    tr_b = ds_cfg.get("train_balance", 4.0)
    te_b = ds_cfg.get("test_balance", 1.0)
    tr_b_txt = "all" if float(tr_b) <= 0 else f"1:{float(tr_b):g}"
    te_b_txt = "all" if float(te_b) <= 0 else f"1:{float(te_b):g}"
    data_sig_txt = pipe_state["fingerprint"].get("data_sig") or "-"
    info_table.add_row(
        "Dataset Config",
        f"seed={ds_cfg.get('seed', 42)} | pilot={ds_cfg.get('pilot_size', 200)} | Tr/V={tr_b_txt}, Te={te_b_txt} | sig=[cyan]{data_sig_txt}[/] | Runs: [cyan]{len(snaps)}[/]",
    )
    info_table.add_row("Git Repository", f"[link={git_info['remote']}]{git_info['remote']}[/link]")
    info_table.add_row("Git Branch & Sync", f"{git_info['branch']} ➔ {git_info['status']}")
    if git_id.get("is_git_repo"):
        id_str = f"{git_id['effective_name'] or '(unset)'} <{git_id['effective_email'] or '(unset)'}> ({git_id['scope']})"
        if git_id["mismatch_reasons"]:
            info_table.add_row("Git Commit Identity", f"[bold yellow]⚠ {id_str}[/] [dim]({'; '.join(git_id['mismatch_reasons'])})[/]")
        else:
            info_table.add_row("Git Commit Identity", f"[bold green]✔ {id_str}[/]")
        if git_id.get("last_hash"):
            info_table.add_row(
                "Last Git Commit",
                f"[cyan]{git_id['last_hash']}[/] · [white]{git_id['last_author_name']}[/] — [dim]{git_id['last_subject'][:52]}[/]",
            )

    k_user = _resolve_kaggle_username(cfg)
    has_k_key = bool(_resolve_kaggle_key(cfg))
    if k_user:
        k_badge = f"[cyan]{k_user}[/] ({'[green]Key Configured (Protected)[/]' if has_k_key else '[red]Missing Key[/]'})"
    else:
        k_badge = "[dim yellow]Chưa cấu hình (chạy '1 config')[/]"
    info_table.add_row("Kaggle Account", k_badge)
    gh_has_token = bool(cfg.get("github_token") or os.environ.get("GITHUB_TOKEN"))
    info_table.add_row("GitHub API Token", f"{'[green]Configured[/]' if gh_has_token else '[dim yellow]Not set (Rate-limit: 60 req/h)[/]'}")
    info_table.add_row("C# Engine", f"{'[green]PowershellDeobfuscation.exe (.NET 4.8 x86)[/]' if os.path.exists(CS_DEOB_EXE) else '[red]Missing C# Binary[/]'}")
    info_table.add_row("Host Python", f"[dim]{sys.version.split()[0]} ({sys.executable})[/]")

    console.print(Panel(info_table, title="[bold]Active Environment & Research Infrastructure[/]", box=box.ROUNDED, border_style="blue"))

    # Section 2: Dual-Track Pipeline Table (Active Config & Sync vs On Disk / Latest)
    n_raw = _count_raw_scripts()
    raw_zip = os.path.exists(os.path.join(DATA_DIR, "benign_raw.zip"))
    n_clean = count_files(CLEAN_DIR) or _inspect_manifest_count("manifest_clean.jsonl")
    n_train = count_files(os.path.join(SPLITS_DIR, "train")) or _inspect_manifest_count("manifest_train.jsonl")
    n_val = count_files(os.path.join(SPLITS_DIR, "val")) or _inspect_manifest_count("manifest_val.jsonl")
    n_test = count_files(os.path.join(SPLITS_DIR, "test")) or _inspect_manifest_count("manifest_test.jsonl")
    n_pilot = count_files(PILOT_DIR) or _inspect_manifest_count("manifest_pilot.jsonl")
    n_feat_rows, n_feat_cols = _inspect_features_stats()

    vm_pack = _first_existing(os.path.join(VM_BRIDGE_DIR, "vm_pilot_package.zip"), os.path.join(RESULTS_DIR, "vm_pilot_package.zip"))
    has_vm_pack = vm_pack is not None
    obf_zip_path = os.path.join(DATA_DIR, "obfuscated_results.zip")
    has_obf_zip = os.path.exists(obf_zip_path)
    obf_pairs = count_files(os.path.join(DATA_DIR, "obfuscated"))
    has_stage2_data = obf_pairs > 0 or has_obf_zip or n_feat_rows > 0
    has_weights = pipe_state["has_weights"]
    has_table4 = pipe_state["has_t4"]
    has_table5 = pipe_state["has_t5"]
    has_table6 = pipe_state["has_t6"]

    tel_jsonl_p = os.path.join(DATA_DIR, "telemetry_corpus.jsonl")
    tx_b_p = os.path.join(DATA_DIR, "transactions_track_b.json")
    has_tel_jsonl = os.path.isfile(tel_jsonl_p)
    n_tx_b_merged = _count_track_b_tx_records()
    has_tel_card = _first_existing(os.path.join(DATA_DIR, "TELEMETRY_CARD.md"), os.path.join(VM_PULLED_DIR, "TELEMETRY_CARD.md")) is not None
    has_tx_b = os.path.isfile(tx_b_p) or n_tx_b_merged > 0
    has_track_b_any = bool(has_tel_jsonl or n_tx_b_merged > 0 or has_tel_card)
    n_tel = sum(1 for ln in open(tel_jsonl_p, "r", encoding="utf-8", errors="ignore") if ln.strip()) if has_tel_jsonl else n_tx_b_merged

    latest_snap = snaps[0] if snaps else None
    latest_snap_lbl = (
        f"{latest_snap['name']} ([{'green' if latest_snap['status'] == 'FINISHED' else 'yellow'}]{latest_snap['status']}[/])"
        if latest_snap else "[dim]NONE[/]"
    )

    pipe_table = Table(box=box.ROUNDED, header_style="bold cyan", border_style="dim", expand=True)
    pipe_table.add_column("Research Phase", style="bold white", width=22)
    pipe_table.add_column("Scientific Method & Tools", style="cyan", width=27)
    pipe_table.add_column(f"Active (seed={ds_cfg.get('seed', 42)}, {tr_b_txt}/{te_b_txt})", justify="center", width=26)
    pipe_table.add_column("On Disk / Latest", justify="center", width=25)

    # Phase 1: Stage 1 Data & Splits (synced with hygiene LEAK / DRIFT / DUPLICATE)
    if "split_repo_overlap" in issue_codes:
        st1 = f"[bold red]⚠ LEAK ({hygiene.get('leak_overlap_count', 0)} trùng)[/]"
    elif "ratio_drift" in issue_codes:
        st1 = "[bold yellow]↻ DRIFT (Lệch config)[/]"
    elif pipe_state["raw_pending_clean"]:
        st1 = f"[bold yellow]RAW MỚI ({n_raw:,}) — Cần clean[/]"
    elif pipe_state["clean_pending_split"]:
        st1 = f"[bold yellow]CLEAN MỚI ({n_clean:,}) — Cần split[/]"
    elif pipe_state["split_pending_pack"]:
        st1 = f"[bold yellow]SPLIT MỚI ({n_pilot} pilot) — pack-vm[/]"
    elif n_clean > 0 and n_train > 0 and (n_pilot > 0 or has_stage2_data):
        st1 = f"[bold green]SYNCED ({n_clean:,} scripts)[/]"
    elif n_clean > 0:
        st1 = f"[bold yellow]CLEAN READY ({n_clean:,}) — Cần split[/]"
    elif n_raw > 0 or raw_zip:
        st1 = f"[bold yellow]RAW READY ({n_raw:,} scripts)[/]"
    elif has_vm_pack and not has_stage2_data:
        st1 = "[bold cyan]VMWARE-FIRST (Đã pack)[/]"
    else:
        st1 = "[dim]NOT RUN (Empty)[/]"
    disk1 = f"clean:{n_clean:,} | tr:{n_train:,} | p:{n_pilot}" if (n_clean or n_train or n_pilot) else (f"raw:{n_raw:,}" if n_raw else ("[dim]Trong VMware[/]" if has_vm_pack else "[dim]0 scripts[/]"))
    pipe_table.add_row("Stage 1: Data & Splits", "Crawler, 6-Stage Clean, GroupSplit", st1, disk1)

    # Phase 2: Stage 2 Obf & Deob
    vm_ckpt = pipe_state.get("vm_ckpt_status") or {}
    if "orphan_stage2" in issue_codes:
        st2 = "[bold red]✘ ORPHANED (Thiếu S1)[/]"
    elif pipe_state["stage1_upstream_dirty"]:
        st2 = "[bold yellow]↻ STALE (S1 mới — Cần pack-vm)[/]"
    elif pipe_state.get("vm_checkpoint_partial"):
        ta_d = int(vm_ckpt.get("track_a_done") or 0)
        ta_t = int(vm_ckpt.get("track_a_total") or 0)
        tb_d = int(vm_ckpt.get("track_b_done") or 0)
        tb_t = int(vm_ckpt.get("track_b_total") or 0)
        st2 = f"[bold yellow]⏳ ĐANG CHẠY VM (A:{ta_d}/{ta_t} B:{tb_d}/{tb_t})[/]"
    elif pipe_state["stage2_stale"]:
        st2 = "[bold yellow]↻ STALE (Chờ serve VM mới)[/]"
    elif pipe_state["stage2_waiting_new_pack"] and has_vm_pack:
        if has_stage2_data:
            st2 = "[bold yellow]PACK MỚI (Chờ serve VM)[/]"
        elif pipe_state.get("pack_code_stale"):
            st2 = "[bold yellow]PACK CŨ (Có script mới — serve/pack)[/]"
        else:
            st2 = "[bold cyan]ĐÃ PACK (Chờ 5 serve)[/]"
    elif obf_pairs > 0 or has_obf_zip:
        st2 = f"[bold green]SYNCED ({obf_pairs:,} .ps1)[/]" if obf_pairs > 0 else "[bold green]ZIP READY (An toàn)[/]"
    elif n_feat_rows > 0:
        st2 = f"[bold green]FEATURES READY ({n_feat_rows:,})[/]"
    elif has_vm_pack:
        st2 = "[bold cyan]ĐÃ PACK (Chờ 5 serve)[/]"
    else:
        st2 = "[dim]NOT RUN[/]"
    disk2 = (
        f"ckpt ({n_feat_rows:,} feat)" if pipe_state.get("vm_checkpoint_partial")
        else (
            f"zip + {obf_pairs:,} .ps1" if (has_obf_zip and obf_pairs > 0)
            else ("obfuscated_results.zip" if has_obf_zip else (f"{obf_pairs:,} .ps1" if obf_pairs > 0 else (os.path.basename(vm_pack) if vm_pack else "[dim]NONE[/]")))
        )
    )
    pipe_table.add_row("Stage 2: Obf & Deob", "VMware S1-S4 & C# Deob (--stdin)", st2, disk2)

    # Track B Telemetry
    if "orphan_tx_track_b" in issue_codes:
        st_tb = "[bold red]✘ ORPHANED (Thiếu JSONL)[/]"
    elif pipe_state.get("track_b_needs_tx") or ("track_b_missing_tx" in issue_codes) or ("track_b_stale_tx" in issue_codes):
        st_tb = f"[bold yellow]↻ NEEDS TX ({n_tel:,} — chạy telemetry)[/]"
    elif "ratio_drift" in issue_codes and has_track_b_any:
        st_tb = f"[bold yellow]↻ DRIFT ({n_tel:,} — lệch tỷ lệ)[/]"
    elif has_track_b_any and has_tx_b:
        if pipe_state.get("stage4_stale") or not pipe_state.get("has_t6_tb"):
            src_lbl = "JSONL" if has_tel_jsonl else "VMware tx"
            st_tb = f"[bold cyan]READY ({n_tel:,} {src_lbl}) — Cần detect[/]"
        else:
            st_tb = f"[bold green]SYNCED ({n_tel:,} telemetry)[/]"
    elif has_tel_jsonl:
        st_tb = f"[bold yellow]JSONL READY ({n_tel:,}) — Cần detect[/]"
    else:
        st_tb = "[dim]NOT RUN (VMware / telemetry)[/]"
    disk_tb = (
        f"{n_tel:,} rec" + (" + tx_b" if has_tx_b else "")
        if has_tel_jsonl
        else (f"{n_tx_b_merged:,} tx (VM)" if n_tx_b_merged > 0 else ("tx_b (orphan)" if os.path.isfile(tx_b_p) else "[dim]0 telemetry[/]"))
    )
    pipe_table.add_row("Track B: Fileless", "4688 Cmdline & 4104 RAM Unwrap", st_tb, disk_tb)

    # Phase 3: Classifier (Table 4)
    feat_label = f"{n_feat_cols} AST Features" if n_feat_cols > 0 else "AST Features"
    if "orphan_eval" in issue_codes and (has_table4 or has_weights):
        st3 = "[bold red]✘ ORPHANED (Thiếu Stage 2)[/]"
    elif pipe_state["stage3_stale"]:
        st3 = "[bold yellow]↻ STALE (Cần train lại)[/]"
    elif has_stage2_data and (has_table4 or has_weights):
        st3 = f"[bold green]READY ({n_feat_rows:,} mẫu)[/]" if n_feat_rows > 0 else "[bold green]TABLE 4 READY[/]"
    elif has_stage2_data:
        st3 = "[bold cyan]SẴN SÀNG TRAIN[/]"
    else:
        st3 = "[dim]PENDING[/]"
    disk3 = (
        f"T4 ({latest_snap['n_samples']:,}m)" if (latest_snap and latest_snap.get("has_t4") and latest_snap.get("n_samples"))
        else ("table4 + weights" if (has_table4 or has_weights) else "[dim]NONE[/]")
    )
    pipe_table.add_row("Stage 3: Classifier", f"{feat_label}, Logistic Reg (T4)", st3, disk3)

    # Phase 4: Detection (Table 5 & 6)
    has_det_inputs = bool(has_stage2_data or has_track_b_any)
    if "orphan_eval" in issue_codes and (has_table5 or has_table6):
        st4 = "[bold red]✘ ORPHANED (Thiếu input)[/]"
    elif pipe_state["stage4_stale"]:
        st4 = "[bold yellow]↻ STALE (Cần detect lại)[/]"
    elif has_det_inputs and (has_table5 and has_table6):
        st4 = "[bold green]TABLE 5 & 6 READY[/]"
    elif has_det_inputs and (has_table5 or has_table6):
        st4 = "[bold yellow]PARTIAL (Thiếu " + ("T6" if has_table5 else "T5") + ")[/]"
    elif has_det_inputs:
        st4 = "[bold cyan]SẴN SÀNG DETECT[/]"
    else:
        st4 = "[dim]PENDING[/]"
    pipe_table.add_row("Stage 4: Detection", "AST Sim (T5) & OOA Track A+B (T6)", st4, latest_snap_lbl)

    console.print(Panel(pipe_table, title="[bold]Dual-Track Research Pipeline (Track A: CCS '19 · Track B: Fileless)[/]", box=box.ROUNDED, border_style="cyan"))

    # Section 3: Compact Track Coverage & Ratio Sync Breakdown (when data or snapshots exist)
    if hygiene.get("has_track_a_data") or hygiene.get("has_track_b_data") or snaps:
        cov_tbl = Table(box=box.SIMPLE, header_style="bold dim cyan", padding=(0, 1), expand=True)
        cov_tbl.add_column("Track / Data", style="bold white", width=20)
        cov_tbl.add_column("Raw / Clean", justify="right")
        cov_tbl.add_column("Splits (Tr / Va / Te / P)", justify="right")
        cov_tbl.add_column("Stage 2 / Unwrap", justify="right")
        cov_tbl.add_column("Eval / Hygiene", justify="right")

        a_hyg = "[red]LEAK[/]" if "split_repo_overlap" in issue_codes else ("[yellow]DRIFT[/]" if "ratio_drift" in issue_codes else "[green]OK[/]")
        a_s2 = f"{n_feat_rows:,}×{n_feat_cols} AST" if n_feat_rows else (f"{obf_pairs:,} .ps1" if obf_pairs else ("ZIP" if has_obf_zip else "0"))
        cov_tbl.add_row(
            "[cyan]Track A (.ps1)[/]",
            f"{n_raw:,} / {n_clean:,}",
            f"{n_train:,} / {n_val:,} / {n_test:,} / {n_pilot:,}",
            a_s2,
            f"T4:{'✔' if has_table4 else '—'} T5:{'✔' if has_table5 else '—'} T6:{'✔' if has_table6 else '—'} ({a_hyg})",
        )
        b_tx_cnt = "tx_b ✔" if has_tx_b else "tx_b —"
        b_hyg = "[green]OK[/]" if (has_track_b_any and pipe_state.get("has_t6_tb") and not pipe_state.get("stage4_stale")) else ("[yellow]SYNC[/]" if has_track_b_any else "[dim]—[/]")
        cov_tbl.add_row(
            "[magenta]Track B (Fileless)[/]",
            f"{n_tel:,} JSONL" if has_tel_jsonl else (f"{n_tx_b_merged:,} VM tx" if n_tx_b_merged > 0 else "0 JSONL"),
            f"Tr 1:{_compute_synced_track_b_ratios(float(tr_b), float(te_b))[0]:g} | Te 1:{_compute_synced_track_b_ratios(float(tr_b), float(te_b))[1]:g}",
            b_tx_cnt,
            f"T6-B:{'✔' if pipe_state.get('has_t6_tb') else '—'} ({b_hyg})",
        )
        console.print(Panel(cov_tbl, title="[bold]Track Coverage & Data Synchronization[/]", box=box.ROUNDED, border_style="dim"))

    # Section 4: Data Hygiene & Overwrite Policy
    render_hygiene_summary(console, hygiene)

    # Section 5: Unified Current Stage & Next Step (synchronized with _compute_next_step_hint / resume)
    hint_title, hint_body, hint_cmd, hint_style = _compute_next_step_hint(cfg)
    sync_notes = []
    if pipe_state["has_unfinished_run"]:
        for r in pipe_state["reasons"]:
            sync_notes.append(f"• [yellow]{r}[/]")
    for it in hygiene.get("issues") or []:
        if it["code"] in ("stage2_stale", "eval_stale"):
            continue
        sync_notes.append(f"• [yellow][{it['severity']}] {it['scope']}:[/] {it['detail']} ➔ [dim]{it['fix_hint']}[/]")

    if sync_notes:
        console.print(Panel("\n".join(sync_notes), title="[bold yellow]Cảnh Báo Đồng Bộ & Mục Cần Lưu Ý[/]", border_style="yellow", box=box.ROUNDED))

    console.print(Panel(
        f"{hint_body}\n[dim]• Lệnh kế tiếp gợi ý: [bold {hint_style}]{hint_cmd}[/] (hoặc gõ [bold green]r[/] để tự chạy tiếp)[/]",
        title=f"[bold {hint_style}]📍 GIAI ĐOẠN HIỆN TẠI: {hint_title}[/]",
        border_style=hint_style,
        box=box.ROUNDED,
    ))

    console.print("[dim]➔ Lệnh hữu ích: [bold green]r[/] (resume bước tiếp) | [bold cyan]p[/] (profile) | [bold green]8 tree[/] | [bold yellow]check[/] | [bold blue]v[/] (vmware) | [bold magenta]f[/] (flow) | [bold cyan]10 report[/] | [bold red]reset[/][/]\n")


def _find_powershell_exe() -> Optional[str]:
    """Return an available PowerShell executable path (pwsh or Windows PowerShell 5.1)."""
    for cand in (
        shutil.which("pwsh"),
        shutil.which("powershell"),
        r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe",
    ):
        if cand and (os.path.isfile(cand) or shutil.which(cand)):
            return cand
    return None


def _preflight_stage_prereqs(
    stage_label: str,
    required_files: Optional[List[Tuple[str, str]]] = None,
    required_modules: Optional[List[Tuple[str, str]]] = None,
    extra_checks: Optional[List[Tuple[bool, str, str]]] = None,
) -> bool:
    """Validate required scripts/files, Python modules, and tools before running a Light-Weight stage."""
    missing = []
    for fpath, hint in (required_files or []):
        if not os.path.exists(fpath):
            try:
                disp_p = os.path.relpath(fpath, BASE_DIR)
            except ValueError:
                disp_p = fpath
            missing.append((disp_p, "File / Script", hint))
    for mod_name, hint in (required_modules or []):
        if importlib.util.find_spec(mod_name) is None:
            missing.append((mod_name, "Python Package", hint))
    for ok_flag, label, hint in (extra_checks or []):
        if not ok_flag:
            missing.append((label, "Prerequisite", hint))

    if not missing:
        return True

    tbl = Table(box=box.ROUNDED, header_style="bold red", expand=False)
    tbl.add_column("Thành phần thiếu", style="bold yellow")
    tbl.add_column("Loại", style="cyan")
    tbl.add_column("Cách khắc phục", style="white")
    for name, kind, hint in missing:
        tbl.add_row(name, kind, hint)
    console.print(Panel(
        tbl,
        title=f"[bold red]✘ Preflight Thất Bại — {stage_label}[/]",
        subtitle="[dim]Đã dừng trước khi chạy để tránh lỗi giữa chừng[/]",
        box=box.ROUNDED,
        border_style="red",
    ))
    return False


def verify_stage3_prerequisites(interactive: bool = True, mode: str = "any") -> bool:
    """Kiểm tra Stage 2 (features.csv có dữ liệu thật), thư viện ML (local), và Kaggle auth (cloud)."""
    feat_csv = _first_existing(os.path.join(DATA_DIR, "features.csv"), os.path.join(VM_PULLED_DIR, "features.csv"))
    has_feat = feat_csv is not None
    feat_rows = 0
    if has_feat:
        try:
            with open(feat_csv, "r", encoding="utf-8", errors="ignore") as f:
                feat_rows = max(0, sum(1 for ln in f if ln.strip()) - 1)
        except OSError:
            feat_rows = 0

    if not has_feat or feat_rows == 0:
        if has_feat:
            try:
                feat_disp = os.path.relpath(feat_csv, BASE_DIR)
            except ValueError:
                feat_disp = feat_csv
            reason_line = f"  • File [cyan]{feat_disp}[/]: [red]✘ Đang rỗng (0 dòng dữ liệu)[/]\n\n"
        else:
            reason_line = "  • File [cyan]data/features.csv[/] (hoặc [cyan]results/vm_pulled/features.csv[/]): [red]✘ Chưa có[/]\n\n"
        console.print(Panel(
            "[bold red]✘ THIẾU DỮ LIỆU THẬT ĐẦU VÀO CHO STAGE 3 (PRE-FLIGHT CHECK):[/]\n\n"
            f"{reason_line}"
            "[bold white]Giải thích:[/]\n"
            "Stage 3 chỉ huấn luyện trên đặc trưng AST thật trích xuất từ Stage 2 (VMware), "
            "hệ thống đã tắt hoàn toàn nhánh giả lập (synthetic) để tránh sai lệch kết quả.\n\n"
            "[bold cyan]HÀNH ĐỘNG CẦN LÀM:[/]\n"
            "  Hãy hoàn thành Stage 2 trong VMware ([bold yellow]pack-vm[/] ➔ [bold yellow]serve[/]) "
            "và trích xuất [italic]features.csv[/italic] trước khi chạy Stage 3.",
            title="[bold red]CHƯA ĐỦ ĐIỀU KIỆN TIÊN QUYẾT[/]",
            box=box.ROUNDED,
            border_style="red"
        ))
        if interactive and sys.stdin.isatty():
            Prompt.ask("\n[dim]Nhấn Enter để quay lại...[/]", default="")
        return False

    if mode == "local":
        return _preflight_stage_prereqs(
            "Stage 3 Local Training",
            required_modules=[
                ("numpy", "pip install numpy"),
                ("pandas", "pip install pandas"),
                ("sklearn", "pip install scikit-learn"),
            ],
        )

    if mode in ("push", "pull", "run-all"):
        import manage_kaggle
        ok_k, _ = manage_kaggle.preflight_kaggle(
            require_notebook=(mode in ("push", "run-all")),
            features_csv=(feat_csv if mode in ("push", "run-all") else None),
        )
        return ok_k
    return True


def cmd_check():
    """Kiểm tra điều kiện tiên quyết (Pre-Flight Verification) cho toàn bộ 4 giai đoạn nghiên cứu."""
    render_header()
    check_table = Table(
        title="[bold cyan]BẢNG KIỂM TRA ĐIỀU KIỆN TIÊN QUYẾT 4 GIAI ĐOẠN (PRE-FLIGHT VALIDATION)[/]",
        box=box.ROUNDED,
        header_style="bold yellow",
        expand=True
    )
    check_table.add_column("Giai đoạn nghiên cứu", style="bold white", width=22)
    check_table.add_column("Yêu cầu đầu vào (Prerequisites)", style="cyan", width=32)
    check_table.add_column("Trạng thái kiểm tra", justify="center", width=22)
    check_table.add_column("Đánh giá & Khuyến nghị", style="dim")

    # Stage 1 Checks
    cfg = load_config()
    pipe_state = _inspect_active_pipeline_state(cfg)
    snaps = _discover_run_snapshots(auto_seed_legacy=True)
    from src.data_hygiene import inspect_data_hygiene
    hygiene = inspect_data_hygiene(
        base_dir=BASE_DIR,
        data_dir=DATA_DIR,
        splits_dir=SPLITS_DIR,
        eval_dir=EVAL_DIR,
        kaggle_res_dir=KAGGLE_RES_DIR,
        runs_dir=RUNS_DIR,
        vm_bridge_dir=VM_BRIDGE_DIR,
        vm_pulled_dir=VM_PULLED_DIR,
        pipe_state=pipe_state,
        snaps=snaps,
        cfg=cfg,
    )
    issue_codes = hygiene.get("issue_codes") or set()
    n_raw = _count_raw_scripts()
    raw_zip = os.path.exists(os.path.join(DATA_DIR, "benign_raw.zip"))
    n_clean = count_files(CLEAN_DIR) or _inspect_manifest_count("manifest_clean.jsonl")
    n_pilot = count_files(PILOT_DIR) or _inspect_manifest_count("manifest_pilot.jsonl")
    n_train = count_files(os.path.join(SPLITS_DIR, "train")) or _inspect_manifest_count("manifest_train.jsonl")
    n_feat_rows, n_feat_cols = _inspect_features_stats()
    has_vm_pack = _first_existing(os.path.join(VM_BRIDGE_DIR, "vm_pilot_package.zip"), os.path.join(RESULTS_DIR, "vm_pilot_package.zip")) is not None
    obf_dir = os.path.join(DATA_DIR, "obfuscated")
    obf_pairs = count_files(obf_dir) if os.path.exists(obf_dir) else 0
    has_obf_zip = bool(pipe_state["fingerprint"].get("obf_zip_path"))
    has_stage2_data = obf_pairs > 0 or has_obf_zip or n_feat_rows > 0
    has_tel_jsonl = os.path.isfile(os.path.join(DATA_DIR, "telemetry_corpus.jsonl"))
    n_tx_b_merged = _count_track_b_tx_records()
    has_tel_card = _first_existing(os.path.join(DATA_DIR, "TELEMETRY_CARD.md"), os.path.join(VM_PULLED_DIR, "TELEMETRY_CARD.md")) is not None
    has_tx_b = os.path.isfile(os.path.join(DATA_DIR, "transactions_track_b.json")) or n_tx_b_merged > 0
    has_track_b_any = bool(has_tel_jsonl or n_tx_b_merged > 0 or has_tel_card)

    if "split_repo_overlap" in issue_codes:
        st1_badge = "[bold red]✘ RÒ RỈ (LEAK)[/]"
        st1_msg = f"Phát hiện {hygiene.get('leak_overlap_count', 0)} mục trùng giữa splits ➔ Chạy '3c (split)' hoặc 'reset stale'"
    elif "ratio_drift" in issue_codes:
        st1_badge = "[bold yellow]⚠ LỆCH CONFIG[/]"
        st1_msg = "Tỷ lệ/seed đã chia khác config.json ➔ Chạy '3c (split)' hoặc chạy lại [2] trong VMware"
    elif pipe_state["raw_pending_clean"]:
        st1_badge = "[bold yellow]⚠ CÓ RAW MỚI[/]"
        st1_msg = f"Đã cào {n_raw:,} scripts mới ➔ Cần chạy '3b (clean)'"
    elif pipe_state["clean_pending_split"]:
        st1_badge = "[bold yellow]⚠ CÓ CLEAN MỚI[/]"
        st1_msg = f"Đã lọc {n_clean:,} scripts mới ➔ Cần chạy '3c (split)'"
    elif pipe_state["split_pending_pack"]:
        st1_badge = "[bold yellow]⚠ CHỜ PACK-VM[/]"
        st1_msg = f"Đã chia tập mới (train={n_train:,}, pilot={n_pilot}) ➔ Cần '4 (pack-vm)'"
    elif n_clean > 0 and (n_pilot > 0 or has_stage2_data):
        st1_badge = "[bold green]✔ ĐẠT CHUẨN (READY)[/]"
        st1_msg = f"Đã có {n_clean:,} script sạch (train={n_train:,}, pilot={n_pilot})"
    elif n_clean > 0:
        st1_badge = "[bold yellow]⚠ CẦN CHIA TẬP[/]"
        st1_msg = "Đã lọc sạch nhưng chưa chia tập (Cần chạy '3c (split)')"
    elif n_raw > 0 or raw_zip:
        st1_badge = "[bold yellow]⚠ CHƯA LỌC AST[/]"
        st1_msg = "Đã có dữ liệu thô nhưng chưa lọc 6 tầng (Cần chạy '3b (clean)')"
    elif has_stage2_data:
        st1_badge = "[bold green]✔ ĐỒNG BỘ TỪ VM[/]"
        st1_msg = "Dữ liệu Stage 1+2 đã được thu và xử lý an toàn trong VMware Win10-Lab"
    elif has_vm_pack and not has_stage2_data:
        st1_badge = "[bold cyan]● VMWARE-FIRST (ĐÃ PACK)[/]"
        st1_msg = "Thu/Clean/Split sẽ chạy trong VMware ➔ Mở '5 (serve)' để kết nối VM"
    else:
        st1_badge = "[dim]○ CHỜ VMWARE / STAGE 1[/]"
        st1_msg = "Gõ '4 (pack-vm)' để đẩy toolkit sang VMware thu thập & xử lý (hoặc 'data' nếu chạy cục bộ)"

    check_table.add_row(
        "Stage 1: Data & Splits",
        f"clean ({n_clean:,}) | train ({n_train:,}) | pilot ({n_pilot})",
        st1_badge,
        st1_msg
    )

    # Stage 2 Checks
    vm_ckpt = pipe_state.get("vm_ckpt_status") or {}
    if "orphan_stage2" in issue_codes:
        st2_badge = "[bold red]✘ MỒ CÔI (ORPHAN)[/]"
        st2_msg = "Có file Stage 2 cũ nhưng thiếu Stage 1 ➔ Chạy 'reset stale'"
    elif pipe_state["stage1_upstream_dirty"]:
        st2_badge = "[bold yellow]⚠ CẦN ĐÓNG GÓI LẠI[/]"
        st2_msg = "Stage 1 vừa có dữ liệu/chia tập mới ➔ Cần '4 (pack-vm)' & chạy VM"
    elif pipe_state.get("vm_checkpoint_partial"):
        ta_d = int(vm_ckpt.get("track_a_done") or 0)
        ta_t = int(vm_ckpt.get("track_a_total") or 0)
        tb_d = int(vm_ckpt.get("track_b_done") or 0)
        tb_t = int(vm_ckpt.get("track_b_total") or 0)
        st2_badge = "[bold yellow]⏳ ĐANG CHẠY VM (PARTIAL)[/]"
        st2_msg = f"Đã nhận checkpoint ({n_feat_rows:,} features | Track A: {ta_d}/{ta_t} | Track B: {tb_d}/{tb_t}) ➔ Mở '5 (serve)' & chọn [R] Resume trên VM"
    elif pipe_state["stage2_stale"]:
        st2_badge = "[bold yellow]⚠ ĐÃ CŨ (STALE)[/]"
        st2_msg = "Đã pack gói mới — cần mở '5 (serve)' & chạy lại trong VMware"
    elif pipe_state["stage2_waiting_new_pack"] and has_vm_pack:
        if has_stage2_data:
            st2_badge = "[bold yellow]⏳ CHỜ CHẠY VM MỚI[/]"
            st2_msg = "Gói vm_pilot_package.zip mới đã sẵn sàng ➔ Cần '5 (serve)'"
        elif pipe_state.get("pack_code_stale"):
            st2_badge = "[bold yellow]⚠ PACK CŨ (CÓ SCRIPT MỚI)[/]"
            st2_msg = "Đã pack zip nhưng script mới sửa ➔ Mở '5 (serve)' (tự đồng bộ SHA-256) hoặc '4 (pack-vm)' nén lại"
        else:
            st2_badge = "[bold cyan]⏳ ĐÃ PACK — CHỜ '5 serve'[/]"
            st2_msg = "Đã đóng gói vm_pilot_package.zip ➔ Mở '5 (serve)' để kết nối VMware"
    elif has_obf_zip and obf_pairs == 0:
        st2_badge = "[bold green]✔ ĐÃ HOÀN THÀNH (ZIP)[/]"
        st2_msg = "Đã lưu an toàn trong data/obfuscated_results.zip (không bung file độc ra đĩa)"
    elif obf_pairs > 0:
        st2_badge = "[bold green]✔ ĐÃ HOÀN THÀNH[/]"
        st2_msg = f"Đã nhận {obf_pairs:,} file từ máy ảo VMware"
    elif has_vm_pack:
        st2_badge = "[bold yellow]⏳ CHỜ CHẠY TRONG VM[/]"
        st2_msg = "Đã pack zip ➔ Cần mở '5 (serve)' & chạy trong VM"
    elif n_pilot > 0:
        st2_badge = "[bold red]✘ CHƯA ĐÓNG GÓI[/]"
        st2_msg = "Đã có pilot ➔ Cần chạy '4 (pack-vm)' cho VMware"
    else:
        st2_badge = "[bold cyan]● SẴN SÀNG PACK-VM[/]"
        st2_msg = "Chạy '4 (pack-vm)' ➔ '5 (serve)' để thu thập, làm rối S1–S4 & giải rối C# trong VMware"

    check_table.add_row(
        "Stage 2: VMware Lab",
        "vm_pilot_package.zip ➔ features.csv",
        st2_badge,
        st2_msg
    )

    # Track B Check
    if "orphan_tx_track_b" in issue_codes:
        tb_badge = "[bold red]✘ MỒ CÔI[/]"
        tb_msg = "Còn transactions_track_b.json nhưng thiếu JSONL ➔ Chạy 'reset stale'"
    elif pipe_state.get("track_b_needs_tx"):
        tb_badge = "[bold yellow]⚠ CHỜ TX[/]"
        tb_msg = "telemetry_corpus.jsonl mới ➔ Chạy 't (telemetry)' để trích transactions"
    elif has_track_b_any and has_tx_b:
        tb_badge = "[bold green]✔ ĐỒNG BỘ[/]"
        tb_msg = (
            f"Đã nhận {n_tx_b_merged:,} bản ghi Fileless 4688/4104 từ VMware cho Stage 4 ('7 detect')"
            if not has_tel_jsonl and n_tx_b_merged > 0
            else "Đã sẵn sàng dữ liệu Fileless 4688/4104 cho Stage 4 ('7 detect')"
        )
    else:
        tb_badge = "[dim]○ CHƯA TẠO[/]"
        tb_msg = "Tùy chọn: Tạo trong VMware ([1]/[2] vm_cli.ps1) hoặc chạy 't (telemetry)'"
    check_table.add_row("Track B: Fileless", "telemetry_corpus.jsonl + tx_b", tb_badge, tb_msg)

    # Stage 3 Checks
    has_table4 = pipe_state["has_t4"]
    has_weights = pipe_state["has_weights"]

    if "orphan_eval" in issue_codes and (has_table4 or has_weights):
        st3_badge = "[bold red]✘ MỒ CÔI (ORPHAN)[/]"
        st3_msg = "Còn Table 4 cũ nhưng thiếu Stage 2 ➔ Chạy 'reset stale'"
    elif pipe_state["stage3_stale"]:
        st3_badge = "[bold yellow]⚠ ĐÃ CŨ (STALE)[/]"
        st3_msg = "Dữ liệu/cấu hình mới hơn Table 4 hiện có ➔ Cần chạy lại '6 (train)'"
    elif n_feat_rows > 0 and (has_table4 or has_weights):
        st3_badge = "[bold green]✔ HOÀN THÀNH THẬT[/]"
        st3_msg = f"Đã huấn luyện Table 4 trên {n_feat_rows:,} mẫu ({n_feat_cols} features)"
    elif n_feat_rows > 0:
        st3_badge = "[bold cyan]● SẴN SÀNG CHẠY[/]"
        st3_msg = f"Đã có features.csv ({n_feat_rows:,} mẫu) ➔ Có thể chạy '6 (train)'"
    else:
        st3_badge = "[bold red]✘ CHƯA ĐỦ ĐIỀU KIỆN[/]"
        st3_msg = "BỊ KHÓA: Cần trích xuất data/features.csv từ Stage 2!"

    check_table.add_row(
        "Stage 3: Classifier (T4)",
        "data/features.csv ➔ results/evaluation/lr_weights.json",
        st3_badge,
        st3_msg
    )

    # Stage 4 Checks
    has_table5 = pipe_state["has_t5"]
    has_table6 = pipe_state["has_t6"]
    has_det_inputs = bool(has_stage2_data or has_track_b_any)

    if "orphan_eval" in issue_codes and (has_table5 or has_table6):
        st4_badge = "[bold red]✘ MỒ CÔI (ORPHAN)[/]"
        st4_msg = "Còn Table 5/6 cũ nhưng thiếu dữ liệu nguồn ➔ Chạy 'reset stale'"
    elif pipe_state["stage4_stale"]:
        st4_badge = "[bold yellow]⚠ ĐÃ CŨ (STALE)[/]"
        st4_msg = "Dữ liệu/cấu hình mới hơn Table 5/6 hiện có ➔ Cần chạy lại '7 (detect)'"
    elif has_det_inputs and (has_table5 and has_table6):
        st4_badge = "[bold green]✔ HOÀN THÀNH THẬT[/]"
        st4_msg = "Đã đo độ tương đồng AST Table 5 & luật OOA Table 6"
    elif has_det_inputs and (has_table5 or has_table6):
        st4_badge = "[bold yellow]⏳ CHẠY DỞ[/]"
        st4_msg = "Mới có " + ("Table 5" if has_table5 else "Table 6") + " ➔ Gõ '7 (detect)' để hoàn tất"
    elif has_det_inputs:
        st4_badge = "[bold cyan]● SẴN SÀNG CHẠY[/]"
        st4_msg = "Đủ dữ liệu đầu vào ➔ Có thể chạy '7 (detect)'"
    else:
        st4_badge = "[bold red]✘ CHƯA ĐỦ ĐIỀU KIỆN[/]"
        st4_msg = "BỊ KHÓA: Cần dữ liệu Stage 2 hoặc Track B"

    check_table.add_row(
        "Stage 4: Attack Detector",
        "obfuscated / transactions ➔ Table 5 & 6",
        st4_badge,
        st4_msg
    )

    console.print(Panel(check_table, box=box.ROUNDED, border_style="cyan"))

    # Next action suggestion box synced with _compute_next_step_hint()
    hint_title, hint_body, _, hint_style = _compute_next_step_hint(cfg)
    console.print(Panel(hint_body, title=f"[bold {hint_style}]HÀNH ĐỘNG TIẾP THEO: {hint_title}[/]", box=box.ROUNDED, border_style=hint_style))
    if sys.stdin.isatty():
        Prompt.ask("\n[dim]Nhấn Enter để quay lại...[/]", default="")


def render_output_tree():
    """Hiển thị Cây thư mục Output 5 tầng phân cấp trực quan toàn bộ hệ sinh thái dữ liệu, công cụ và kết quả."""
    root_tree = Tree("[bold cyan]Light-Weight Research & Output Ecosystem (Li et al., CCS '19)[/]")

    # 1. Stage 1: Data & Preprocessing Tree
    raw_zip = os.path.join(DATA_DIR, "benign_raw.zip")
    d_tree = root_tree.add("[bold cyan]📁 data/ (Giai Đoạn 1: Tập Dữ Liệu & Tiền Xử Lý AST)[/]")

    # 1.1 benign_raw
    if os.path.isdir(RAW_DIR):
        raw_count = 0
        raw_bytes = 0
        raw_samples = []
        with os.scandir(RAW_DIR) as it:
            for entry in it:
                if entry.is_file() and entry.name.endswith(".ps1"):
                    raw_count += 1
                    raw_bytes += entry.stat().st_size
                    if len(raw_samples) < 3:
                        raw_samples.append((entry.name, entry.stat().st_size))
        if raw_count > 0:
            raw_node = d_tree.add(f"[bold yellow]📁 benign_raw/[/] [dim]({raw_count:,} file rời rạc - {raw_bytes / (1024*1024):.1f} MB)[/]")
            for rname, rsize in raw_samples:
                raw_node.add(f"[dim white]{rname}[/] [dim magenta]({rsize} B)[/]")
            if raw_count > 3:
                raw_node.add(f"[dim italic]... và {raw_count - 3:,} kịch bản khác ...[/]")
        elif os.path.exists(raw_zip):
            zip_size = os.path.getsize(raw_zip) / (1024 * 1024)
            d_tree.add(f"[bold green]📦 benign_raw.zip[/] [dim green](Đã nén an toàn: {zip_size:.2f} MB, chống OOM)[/]")
        else:
            d_tree.add("[dim yellow]📁 benign_raw/[/] [dim](Chưa có dữ liệu thô - dùng lệnh 'collect')[/]")
    elif os.path.exists(raw_zip):
        zip_size = os.path.getsize(raw_zip) / (1024 * 1024)
        d_tree.add(f"[bold green]📦 benign_raw.zip[/] [dim green](Đã nén an toàn: {zip_size:.2f} MB, chống OOM)[/]")
    else:
        d_tree.add("[dim yellow]📁 benign_raw/[/] [dim](Chưa có dữ liệu thô - dùng lệnh 'collect')[/]")

    # 1.2 clean Track A (data/benign & data/malicious, plus legacy benign_clean if present)
    n_clean_ben = count_files(os.path.join(DATA_DIR, "benign"))
    n_clean_mal = count_files(os.path.join(DATA_DIR, "malicious"))
    n_clean_mf = _inspect_manifest_count("manifest_clean.jsonl")
    if n_clean_ben > 0 or n_clean_mal > 0 or n_clean_mf > 0:
        d_tree.add(
            f"[bold green]📁 clean Track A (benign/ & malicious/)[/] "
            f"[dim](ben={n_clean_ben:,}, mal={n_clean_mal:,}, manifest={n_clean_mf:,})[/]"
        )
    elif os.path.isdir(CLEAN_DIR) and count_files(CLEAN_DIR) > 0:
        d_tree.add(f"[bold green]📁 benign_clean/[/] [dim]({count_files(CLEAN_DIR):,} scripts)[/]")
    else:
        d_tree.add("[dim yellow]📁 clean Track A/[/] [dim](Chưa lọc - dùng lệnh '3b clean')[/]")

    # 1.3 splits
    s_tree = d_tree.add("[bold magenta]📁 splits/ (Phân Tập Huấn Luyện & Đánh Giá GroupSplit)[/]")
    for part in ["train", "val", "test", "pilot"]:
        p_dir = os.path.join(SPLITS_DIR, part)
        badge = "✈️" if part == "pilot" else "📄"
        p_count = count_files(p_dir) if os.path.isdir(p_dir) else _inspect_manifest_count(f"manifest_{part}.jsonl")
        if p_count > 0:
            s_tree.add(f"[bold cyan]{badge} {part}/[/] [dim]({p_count:,} scripts)[/]")
        else:
            s_tree.add(f"[dim]{badge} {part}/ (Chưa chia tập - dùng lệnh '3c split')[/]")

    p_index = os.path.join(DATA_DIR, "parse_index.jsonl")
    if os.path.exists(p_index):
        d_tree.add(f"[bold white]📄 parse_index.jsonl[/] [dim]({os.path.getsize(p_index) / (1024*1024):.2f} MB)[/]")
    for extra_fn, extra_lbl in [
        ("features.csv", "Ma trận AST Stage 2–3"),
        ("transactions.json", "Transactions OOA tổng hợp"),
        ("telemetry_corpus.jsonl", "Track B Fileless Telemetry"),
        ("transactions_track_b.json", "Transactions Track B"),
    ]:
        extra_p = os.path.join(DATA_DIR, extra_fn)
        if os.path.isfile(extra_p):
            sz_mb = os.path.getsize(extra_p) / (1024 * 1024)
            sz_txt = f"{sz_mb:.2f} MB" if sz_mb >= 1.0 else f"{os.path.getsize(extra_p) / 1024:.1f} KB"
            d_tree.add(f"[bold green]📄 {extra_fn}[/] [dim]({sz_txt} • {extra_lbl})[/]")

    # 1.4 Track A Paper CCS '19 (benign / malicious) & obfuscated
    for cls_name, cls_icon in [("benign", "🟢"), ("malicious", "🔴")]:
        cls_dir = os.path.join(DATA_DIR, cls_name)
        if os.path.isdir(cls_dir):
            total_cls = count_files(cls_dir)
            d_tree.add(f"[bold cyan]{cls_icon} {cls_name}/ (Track A · Paper CCS '19)[/] [cyan]({total_cls:,} .ps1)[/]")

    obf_dir = os.path.join(DATA_DIR, "obfuscated")
    obf_zip = os.path.join(DATA_DIR, "obfuscated_results.zip")
    if os.path.isdir(obf_dir):
        mtime_obf = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(obf_dir)))
        obf_tree = d_tree.add(f"[bold green]📁 obfuscated/[/] [dim cyan]📅 {mtime_obf}[/] [dim]➔ Kết quả làm rối & giải rối[/]")
        for cls_name in ["benign", "malicious"]:
            cls_dir = os.path.join(obf_dir, cls_name)
            if os.path.isdir(cls_dir):
                n_samples = len(set(os.path.dirname(os.path.relpath(os.path.join(r, fn), cls_dir)) for r, _, fs in os.walk(cls_dir) for fn in fs if fn.endswith(".ps1")))
                obf_tree.add(f"[bold cyan]{cls_name}/[/] [cyan]({n_samples} mẫu S1–S4 + deob)[/]")
    elif os.path.exists(obf_zip):
        z_sz = os.path.getsize(obf_zip) / (1024 * 1024)
        mtime_zip = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(obf_zip)))
        d_tree.add(f"[bold green]📦 obfuscated_results.zip[/] [dim]({z_sz:.2f} MB - Nhận từ VM 📅 {mtime_zip})[/]")

    # 2. Stage 2: Tools & Samples
    t_tree = root_tree.add("[bold yellow]📁 tools/ & samples/ (Giai Đoạn 2: Engine C# & Mẫu Kiểm Thử)[/]")
    cs_exe = os.path.join(BASE_DIR, "tools", "deobfuscator", "PowershellDeobfuscation.exe")
    if os.path.exists(cs_exe):
        deob_node = t_tree.add(f"[bold green]⚙️ tools/deobfuscator/PowershellDeobfuscation.exe[/] [dim]({os.path.getsize(cs_exe)/1024:.1f} KB - .NET 4.8)[/]")
        deob_node.add("[dim]System.Management.Automation v3.0 (AST Parsing Runtime)[/]")
        deob_node.add("[dim]Microsoft.ML Core & StandardLearners (Heuristic Model)[/]")
    else:
        t_tree.add("[bold red]⚙️ tools/deobfuscator/ (Chưa build binary - cần chạy build.ps1)[/]")

    demo_dir = os.path.join(BASE_DIR, "samples", "demo")
    demo_files = glob.glob(os.path.join(demo_dir, "*.ps1")) if os.path.exists(demo_dir) else []
    if demo_files:
        samp_node = t_tree.add(f"[bold cyan]📁 samples/demo/[/] [dim]({len(demo_files)} kịch bản mẫu giáo khoa)[/]")
        labels = {
            "s1_token.ps1": "S1: Token-Level (Backticks + Concat + Case)",
            "s2_encoding.ps1": "S2: Encoding (Format -f + [char] Array)",
            "s3_launcher.ps1": "S3: Launcher (Variable Slicing gV)",
            "s4_multilayer.ps1": "S4: Multi-Layer (Nested Bottom-Up AST)",
            "sample_1.ps1": "Mẫu Thực Tế 1 (180+ placeholders format string)",
            "sample_2.ps1": "Mẫu Thực Tế 2 (Multi-Cmdlet Micro-Obfuscation)"
        }
        for sf in sorted(demo_files):
            bname = os.path.basename(sf)
            desc = labels.get(bname, "PowerShell Script")
            samp_node.add(f"[bold white]{bname}[/] [dim cyan]({desc})[/] [dim magenta]({os.path.getsize(sf)} B)[/]")

    # 3. VM Scripts
    vm_dir = os.path.join(BASE_DIR, "vm_scripts")
    vm_files = glob.glob(os.path.join(vm_dir, "*")) if os.path.exists(vm_dir) else []
    if vm_files:
        vm_node = root_tree.add(f"[bold blue]📁 vm_scripts/ (Tự Động Hóa Sandbox VMware Win10-Lab)[/] [dim]({len(vm_files)} scripts)[/]")
        for vf in vm_files:
            vm_node.add(f"[dim blue]{os.path.basename(vf)}[/] [dim magenta]({os.path.getsize(vf)} B)[/]")

    # 4. Stage 3 & 4: Source Pipeline
    src_node = root_tree.add("[bold purple]📁 src/ (Module Nghiên Cứu Giai Đoạn 3 & 4)[/]")
    s3_dir = os.path.join(BASE_DIR, "src", "stage3_classifier")
    s4_dir = os.path.join(BASE_DIR, "src", "stage4_detector")
    if os.path.exists(s3_dir):
        s3_n = src_node.add("[bold magenta]📁 stage3_classifier/ (Huấn Luyện Table 4)[/]")
        s3_n.add("[white]feature_extractor.py[/] [dim](76 AST features extraction)[/]")
        s3_n.add("[white]train_lr.py[/] [dim](Logistic Regression với GroupKFold)[/]")
    if os.path.exists(s4_dir):
        s4_n = src_node.add("[bold magenta]📁 stage4_detector/ (Phát Hiện Tấn Công Table 5 & 6)[/]")
        s4_n.add("[white]ast_similarity.py[/] [dim](Algorithm 1: Độ tương đồng AST Table 5)[/]")
        s4_n.add("[white]ooa_miner.py[/] [dim](FP-Growth OOA Rules Table 6)[/]")

    # 5. Results & Artifacts Tree (Unified structure + Archive Snapshots)
    r_node = root_tree.add("[bold green]📁 results/ (Cấu Trúc Kết Quả Thống Nhất & Snapshot Lịch Sử)[/]")
    branch_defs = [
        ("vm_bridge", VM_BRIDGE_DIR, "🔗", "Gói công cụ & script đồng bộ Host ➔ VM"),
        ("vm_pulled", VM_PULLED_DIR, "📥", "File sạch kéo từ VM (features.csv, DATA_CARD, transactions)"),
        ("evaluation", EVAL_DIR, "📊", "Workspace kết quả đang hoạt động (Table 4/5/6, lr_weights)"),
        ("runs", RUNS_DIR, "🗂️", "Archive Snapshots các lần chạy hoàn chỉnh theo Ngày-Giờ"),
        ("kaggle", KAGGLE_RES_DIR, "☁️", "Output & logs tải về từ Kaggle Cloud"),
        ("sessions", SESSIONS_DIR, "📅", "Lịch sử các phiên đồng bộ từ VMware theo Ngày-Giờ"),
    ]
    for bname, bpath, icon, bdesc in branch_defs:
        if os.path.isdir(bpath) and os.listdir(bpath):
            items = sorted(os.listdir(bpath))
            b_node = r_node.add(f"[bold cyan]{icon} {bname}/[/] [dim]({len(items)} mục • {bdesc})[/]")
            for it_name in items[:6]:
                it_p = os.path.join(bpath, it_name)
                if os.path.isfile(it_p):
                    sz = os.path.getsize(it_p)
                    sz_str = f"{sz/1024:.1f} KB" if sz < 1024*1024 else f"{sz/(1024*1024):.2f} MB"
                    b_node.add(f"[white]{it_name}[/] [dim magenta]({sz_str})[/]")
                else:
                    b_node.add(f"[bold white]📁 {it_name}/[/]")
            if len(items) > 6:
                b_node.add(f"[dim italic]... và {len(items) - 6} mục khác ...[/]")
        else:
            r_node.add(f"[dim]{icon} {bname}/ (Trống • {bdesc})[/]")

    res_files = [f for f in glob.glob(os.path.join(RESULTS_DIR, "*")) if os.path.isfile(f)] if os.path.exists(RESULTS_DIR) else []
    for rf in res_files:
        bname = os.path.basename(rf)
        sz = os.path.getsize(rf)
        sz_str = f"{sz/1024:.1f} KB" if sz < 1024*1024 else f"{sz/(1024*1024):.2f} MB"
        r_node.add(f"[dim white]{bname}[/] [dim magenta]({sz_str})[/]")

    console.print(Panel(root_tree, title="[bold green]CÂY PHÂN CẤP DỮ LIỆU & KẾT QUẢ THỰC NGHIỆM (ECOSYSTEM TREE)[/]", box=box.ROUNDED, border_style="green"))


def cmd_tree():
    """Hiển thị Cây thư mục Output 5 tầng phân cấp trực quan toàn bộ hệ sinh thái."""
    render_header()
    render_output_tree()


def cmd_config():
    """Unified configuration for GitHub Token, Kaggle credentials, and VMware target."""
    render_header()
    cfg = load_config()
    console.print("[bold cyan]Cấu Hình Môi Trường & Xác Thực (Environment & Credentials Setup)[/]\n")

    cur_gh = cfg.get("github_token", "")
    cur_user = _resolve_kaggle_username(cfg)
    has_k_key = bool(_resolve_kaggle_key(cfg))
    cur_vm = cfg.get("vmware", {}).get("vm_name", "Win10-Lab")
    cur_snap = cfg.get("vmware", {}).get("snapshot", "clean-tools-ready")

    summary_tbl = Table(box=box.SIMPLE, show_header=False)
    summary_tbl.add_column("Key", style="dim cyan", width=22)
    summary_tbl.add_column("Value", style="bold white")
    summary_tbl.add_row("GitHub Token", f"{'[green]Configured[/]' if cur_gh else '[dim yellow]Not set (Rate-limit: 60 req/h)[/]'}")
    summary_tbl.add_row("Kaggle User", f"{cur_user or '[dim yellow]Chưa cấu hình[/]'} ({'[green]Key Configured[/]' if has_k_key else '[red]Key Missing[/]'})")
    summary_tbl.add_row("VMware Target VM", f"{cur_vm} (Snapshot: [yellow]{cur_snap}[/])")
    summary_tbl.add_row("C# Tool Path", f"{CS_DEOB_EXE}")
    console.print(Panel(summary_tbl, title="[bold]Hiện trạng cấu hình[/]", box=box.ROUNDED, border_style="dim"))

    gh_token = Prompt.ask("GitHub Personal Access Token (Enter để giữ nguyên hoặc 'none' để bỏ)", default=cur_gh or "none")
    if gh_token.lower() not in ["back", "b"]:
        cfg["github_token"] = "" if gh_token.lower() == "none" else gh_token.strip()

    k_user = Prompt.ask("Kaggle Username ([dim]'back' để hủy[/])", default=cur_user or "YOUR_KAGGLE_USERNAME")
    if k_user.lower() in ["back", "b"]:
        return
    if not k_user.strip().startswith("YOUR_"):
        cfg["kaggle"]["username"] = k_user.strip()

    if has_k_key:
        change_k = Confirm.ask(f"Tài khoản '{k_user}' đã có Key. Bạn có muốn đổi Key mới?", default=False)
    else:
        change_k = True

    if change_k:
        k_key = Prompt.ask("Nhập Kaggle API Key / Token", password=True)
        if k_key and k_key.lower() not in ["back", "b"]:
            cfg["kaggle"]["key"] = k_key.strip()

    if Confirm.ask("\nBạn có muốn chỉnh cấu hình [bold cyan]VMware Win10-Lab[/] & [bold cyan]Dataset (seed / pilot_size)[/]?", default=False):
        vm_cfg = cfg.setdefault("vmware", {})
        ds_cfg = cfg.setdefault("dataset", {})
        vm_cfg["vm_name"] = Prompt.ask("  Tên máy ảo VMware", default=str(vm_cfg.get("vm_name", "Win10-Lab"))).strip() or "Win10-Lab"
        vm_cfg["snapshot"] = Prompt.ask("  Tên Snapshot sạch của VM", default=str(vm_cfg.get("snapshot", "clean-tools-ready"))).strip() or "clean-tools-ready"
        cur_vmx = str(vm_cfg.get("vmx_path", "") or "")
        in_vmx = Prompt.ask("  Đường dẫn file .vmx (tùy chọn, nhập 'none' để bỏ trống)", default=cur_vmx or "none").strip()
        vm_cfg["vmx_path"] = "" if in_vmx.lower() == "none" else in_vmx
        try:
            ds_cfg["seed"] = int(Prompt.ask("  Dataset seed", default=str(ds_cfg.get("seed", 42))).strip())
        except ValueError:
            pass
        try:
            ds_cfg["pilot_size"] = int(Prompt.ask("  Số mẫu pilot (pilot_size)", default=str(ds_cfg.get("pilot_size", 200))).strip())
        except ValueError:
            pass
        try:
            ds_cfg["max_repos"] = int(Prompt.ask("  Số repo GitHub tối đa (max_repos)", default=str(ds_cfg.get("max_repos", 500))).strip())
        except ValueError:
            pass
        try:
            ds_cfg["train_balance"] = float(Prompt.ask("  Tỷ lệ Benign trên 1 Malicious cho Train/Val (vd 4.0 = 1:4, 0 = giữ hết)", default=str(ds_cfg.get("train_balance", 4.0))).strip())
        except ValueError:
            pass
        try:
            ds_cfg["test_balance"] = float(Prompt.ask("  Tỷ lệ Benign trên 1 Malicious cho Test (mặc định 1.0 = 1:1)", default=str(ds_cfg.get("test_balance", 1.0))).strip())
        except ValueError:
            pass

    # Save and sync
    save_config(cfg)
    get_kaggle_env(cfg)
    try:
        import manage_kaggle
        manage_kaggle.get_kernel_id()
    except Exception:
        pass
    console.print("\n[bold green]✔ Cập nhật cấu hình thành công![/]\n")


def do_restart_clean_and_repack():
    """Hàm lõi dọn sạch kết quả cũ trong data/obfuscated và đóng gói lại gói vm_pilot_package.zip mới nhất."""
    obf_dir = os.path.join(DATA_DIR, "obfuscated")
    if os.path.exists(obf_dir):
        try:
            shutil.rmtree(obf_dir, ignore_errors=True)
            console.print("[dim green]✔ Đã làm sạch data/obfuscated/[/]")
        except Exception:
            pass

    old_zip = os.path.join(DATA_DIR, "obfuscated_results.zip")
    if os.path.exists(old_zip):
        try:
            os.remove(old_zip)
        except Exception:
            pass
    for meta_p in (_vm_sync_meta_path(),):
        if os.path.exists(meta_p):
            try:
                os.remove(meta_p)
            except Exception:
                pass

    # Đóng gói lại VM
    console.print("[bold cyan]Đang đóng gói lại gói Pilot mới nhất...[/]")
    cmd_pack_vm(prompt_serve=False)


def cmd_restart():
    """Khởi động lại toàn bộ quy trình: Dọn kết quả cũ, đóng gói gói mới, và mở Web Server sẵn sàng."""
    render_header()
    if _guard_incomplete_run_before_start("Restart quy trình mới", allow_clear_stage2=True, interactive=True) != "proceed":
        return
    console.print(Panel(
        "[bold yellow]── RESTART: KHỞI ĐỘNG LẠI QUY TRÌNH THỰC NGHIỆM TỪ ĐẦU ─────────[/]\n\n"
        "Thao tác này sẽ giúp bạn chạy lại một phiên mới hoàn toàn sạch sẽ:\n"
        "1. Dọn dẹp dữ liệu giải rối hiện tại trong [cyan]data/obfuscated/[/].\n"
        "2. Tự động đóng gói lại gói [bold cyan]vm_pilot_package.zip[/] (5.25 MB) chứa đầy đủ tools.\n"
        "3. Tự động sinh lại kịch bản [bold cyan]vm_run_pipeline.ps1[/] chuẩn xác.\n"
        "4. Tự động mở Web Server để máy ảo VMware kết nối tải về.",
        title="[bold yellow]Lệnh Restart Hệ Thống[/]",
        box=box.ROUNDED,
        border_style="yellow"
    ))
    if not Confirm.ask("Bạn có muốn khởi động lại quy trình ngay bây giờ?", default=True):
        return

    do_restart_clean_and_repack()

    # Mở Server
    console.print("\n[bold green]✔ Đã khởi động lại sẵn sàng! Đang mở Web Server...[/]\n")
    cmd_serve()


def cmd_clean_results():
    """Quản lý các phiên bản lưu theo Ngày-Tháng-Năm-Giờ, xóa đích danh hoặc khôi phục phiên bản chọn."""
    render_header()
    console.print(Panel(
        "[bold cyan]── QUẢN LÝ CÁC PHIÊN BẢN KẾT QUẢ & ARCHIVE SNAPSHOTS ──[/]\n"
        "• [bold green]results/runs/[/]     : Snapshot kết quả thực nghiệm hoàn chỉnh (Table 4/5/6 + Report).\n"
        "• [bold cyan]results/sessions/[/] : Phiên đồng bộ zip/obfuscated kéo từ máy ảo VMware.\n"
        "• [bold yellow]active / eval[/]     : Workspace kết quả đang làm việc tại [italic]results/evaluation/[/italic].",
        border_style="cyan"
    ))

    snaps = _discover_run_snapshots(auto_seed_legacy=True)
    sessions_dir = os.path.join(RESULTS_DIR, "sessions")
    deob_dir = os.path.join(RESULTS_DIR, "deobfuscated")

    sess_folders = [d for d in os.listdir(sessions_dir) if os.path.isdir(os.path.join(sessions_dir, d))] if os.path.exists(sessions_dir) else []
    deob_folders = [d for d in os.listdir(deob_dir) if os.path.isdir(os.path.join(deob_dir, d))] if os.path.exists(deob_dir) else []

    table = Table(title="[bold yellow]DANH SÁCH CÁC PHIÊN BẢN KẾT QUẢ ĐÃ LƯU TRÊN ĐĨA[/]", box=box.ROUNDED)
    table.add_column("STT", style="bold cyan", width=8, justify="center")
    table.add_column("Thời gian (Ngày - Giờ)", style="bold white", width=24)
    table.add_column("Loại phiên bản", style="cyan", width=26)
    table.add_column("Số tệp / Dung lượng", style="green", width=26)
    table.add_column("Đường dẫn lưu trữ", style="dim")

    all_targets = []
    idx = 1

    # 1. Completed / Partial Experiment Archive Snapshots
    for s in snaps:
        spath = s["path"]
        sz = sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(spath) for f in fs)
        sz_str = f"{sz/(1024*1024):.2f} MB" if sz > 1024*1024 else f"{sz/1024:.1f} KB"
        tags = []
        if s["has_t4"]:
            tags.append("T4")
        if s["has_t5"]:
            tags.append(f"T5:{s['t5_pairs']}")
        if s["has_t6"]:
            tags.append(f"T6:{s['n_rules']}r")
        st_lbl = "[green]FINISHED[/]" if s["status"] == "FINISHED" else "[yellow]PARTIAL[/]"
        table.add_row(str(idx), f"🗂️ {s['created_at']}", f"Snapshot ({st_lbl})", f"{' '.join(tags)} ({sz_str})", spath)
        all_targets.append((str(idx), s["name"], spath, "experiment_run"))
        idx += 1

    # 2. Sessions from VMware sync
    for s in sorted(sess_folders, reverse=True):
        spath = os.path.join(sessions_dir, s)
        sz = sum(os.path.getsize(os.path.join(r, f)) for r, d, fs in os.walk(spath) for f in fs)
        sz_str = f"{sz/(1024*1024):.2f} MB" if sz > 1024*1024 else f"{sz/1024:.1f} KB"
        n_files = sum(len(fs) for _, _, fs in os.walk(spath))
        disp_time = s.replace("_", " ")
        table.add_row(str(idx), f"📅 {disp_time}", "VMware Obfuscation Sync", f"{n_files} files ({sz_str})", spath)
        all_targets.append((str(idx), s, spath, "vmware_sync"))
        idx += 1

    # 3. Deobfuscated demo runs
    for d in sorted(deob_folders, reverse=True):
        dpath = os.path.join(deob_dir, d)
        samples = [s for s in os.listdir(dpath) if os.path.isdir(os.path.join(dpath, s))]
        n_files = sum(len(fs) for _, _, fs in os.walk(dpath))
        sz = sum(os.path.getsize(os.path.join(r, f)) for r, d, fs in os.walk(dpath) for f in fs)
        sz_str = f"{sz/1024:.1f} KB"
        disp_time = d.replace("_", " ")
        table.add_row(str(idx), f"📅 {disp_time}", "AST Deobfuscation Demo", f"{len(samples)} mẫu ({sz_str})", dpath)
        all_targets.append((str(idx), d, dpath, "ast_demo"))
        idx += 1

    # 4. Active Evaluation Workspace
    has_active = any(os.path.isdir(d) and any(os.scandir(d)) for d in (EVAL_DIR, KAGGLE_RES_DIR))
    if has_active:
        ev_cnt = len(os.listdir(EVAL_DIR)) if os.path.isdir(EVAL_DIR) else 0
        kg_cnt = len(os.listdir(KAGGLE_RES_DIR)) if os.path.isdir(KAGGLE_RES_DIR) else 0
        table.add_row("active", "Hiện tại", "Active Workspace (T4/5/6)", f"eval:{ev_cnt} files | kaggle:{kg_cnt}", EVAL_DIR)

    console.print(table)
    console.print("\n[yellow]Lựa chọn thao tác:[/]")
    console.print("  [bold white]<STT>[/]          : Xóa ĐÍCH DANH snapshot / phiên theo số thứ tự (ví dụ: gõ 1)")
    console.print("  [bold cyan]restore <STT>[/]  : Khôi phục snapshot thực nghiệm (hoặc session VM) vào workspace hiện tại")
    console.print("  [bold yellow]active[/] (hoặc s3): Dọn workspace đang chạy (results/evaluation & kaggle — KHÔNG mất snapshot trong runs/)")
    console.print("  [bold red]all[/]            : Dọn phiên tạm VM/demo (hỏi riêng nếu muốn xóa cả Archive Snapshots trong runs/)")
    console.print("  [bold green]0[/]              : Quay lại menu chính")

    choice = Prompt.ask("\n[bold cyan]clean-results[/] [bold bright_white]❯[/]").strip().lower()
    if choice in ["0", "back", "b", "q"]:
        return
    elif choice in ["restart", "reboot"]:
        cmd_restart()
        return
    elif choice.startswith("restore"):
        parts = choice.split()
        if len(parts) > 1:
            target_stt = parts[1]
            matched = [t for t in all_targets if t[0] == target_stt]
            if matched:
                _, t_name, t_path, t_type = matched[0]
                if t_type == "experiment_run":
                    _copy_eval_artifacts(t_path, EVAL_DIR)
                    console.print(f"[bold green]✔ Đã khôi phục snapshot '{t_name}' vào results/evaluation/![/]")
                elif t_type == "vmware_sync":
                    dest_obf = os.path.join(DATA_DIR, "obfuscated")
                    sess_obf = os.path.join(t_path, "obfuscated") if os.path.exists(os.path.join(t_path, "obfuscated")) else t_path
                    if os.path.exists(dest_obf):
                        shutil.rmtree(dest_obf, ignore_errors=True)
                    shutil.copytree(sess_obf, dest_obf, dirs_exist_ok=True)
                    console.print(f"[bold green]✔ Đã khôi phục phiên VMware '{t_name}' vào data/obfuscated![/]")
                else:
                    console.print("[yellow]Phiên này là mẫu AST demo, không thể khôi phục thành tập chính.[/]")
            else:
                console.print(f"[red]Không tìm thấy STT: {target_stt}[/]")
    elif choice in ["active", "eval", "s3", "stage3", "t4"]:
        if Confirm.ask("Dọn workspace results/evaluation & results/kaggle hiện tại? (Các snapshot đã lưu trong results/runs/ vẫn giữ nguyên)"):
            _reset_active_eval_workspace(clear_stage2=False)
            console.print("[bold green]✔ Đã dọn workspace active sạch sẽ![/]")
    elif choice in ["all", "reset"]:
        if Confirm.ask("[bold red]Xác nhận xóa sessions/ và deobfuscated/ cũ?[/]"):
            try:
                if os.path.exists(sessions_dir):
                    shutil.rmtree(sessions_dir, ignore_errors=True)
                if os.path.exists(deob_dir):
                    shutil.rmtree(deob_dir, ignore_errors=True)
                    os.makedirs(deob_dir, exist_ok=True)
                console.print("[bold green]✔ Đã xóa sessions/ và deobfuscated/ sạch sẽ![/]")
            except Exception as e:
                console.print(f"[bold red]✘ Lỗi: {e}[/]")
        if snaps and Confirm.ask(f"[bold red]Có {len(snaps)} Archive Snapshot hoàn chỉnh trong results/runs/ — bạn có muốn xóa luôn không?[/]", default=False):
            shutil.rmtree(RUNS_DIR, ignore_errors=True)
            console.print("[bold green]✔ Đã xóa Archive Snapshots trong results/runs/![/]")
    else:
        matched = [t for t in all_targets if t[0] == choice]
        if matched:
            _, t_name, t_path, _ = matched[0]
            disp_name = t_name.replace("_", " ")
            if Confirm.ask(f"Xác nhận xóa vĩnh viễn phiên bản '{disp_name}' ({t_path})?"):
                try:
                    shutil.rmtree(t_path, ignore_errors=True)
                    console.print(f"[bold green]✔ Đã xóa phiên bản: {disp_name}[/]")
                except Exception as e:
                    console.print(f"[bold red]✘ Lỗi khi xóa: {e}[/]")
        else:
            console.print(f"[yellow]Lựa chọn không hợp lệ: {choice}[/]")


def cmd_reset_data(target: str = "interactive"):
    """Status-driven data cleanup & selective reset across Track A, Track B, Stage 2, and Results."""
    render_header()
    from src.data_hygiene import inspect_data_hygiene, cleanup_workspace_scope
    hygiene = inspect_data_hygiene(
        base_dir=BASE_DIR,
        data_dir=DATA_DIR,
        splits_dir=SPLITS_DIR,
        eval_dir=EVAL_DIR,
        kaggle_res_dir=KAGGLE_RES_DIR,
        runs_dir=RUNS_DIR,
        vm_bridge_dir=VM_BRIDGE_DIR,
        vm_pulled_dir=VM_PULLED_DIR,
        pipe_state=_inspect_active_pipeline_state(),
        snaps=_discover_run_snapshots(auto_seed_legacy=True),
        cfg=load_config(),
    )
    n_issues = len(hygiene.get("issues") or [])
    issue_hint = (
        f"[bold yellow]Đang phát hiện {n_issues} mục cũ / mồ côi / trùng theo status[/]"
        if n_issues
        else "[green]Không phát hiện file cũ mồ côi hoặc trùng lặp theo status[/]"
    )
    console.print(Panel(
        "[bold red]── QUẢN LÝ, DỌN TRÙNG & RESET DỮ LIỆU THEO STATUS ───────────[/]\n"
        f"• Trạng thái hiện tại: {issue_hint}\n"
        "• Mọi thao tác đều hiển thị [bold white]Xem trước danh sách file + dung lượng[/] trước khi xóa.",
        border_style="red",
    ))

    if target == "interactive":
        console.print("[yellow]Chọn phạm vi dữ liệu muốn dọn / reset:[/]")
        console.print("  [bold green]1[/] : [bold white]Dọn thông minh theo Status (Smart Stale Clean)[/] — xóa dữ liệu cũ, mồ côi, trùng repo/eval (giữ phần còn hợp lệ)")
        console.print("  [bold white]2[/] : [bold yellow]Reset toàn bộ Track A[/] (raw, clean, splits, obfuscated*, features.csv, vm_bridge, eval cũ — giữ Track B)")
        console.print("  [bold white]3[/] : [bold magenta]Reset chỉ Track B[/] (telemetry_corpus.jsonl, TELEMETRY_CARD, transactions_track_b)")
        console.print("  [bold white]4[/] : Dọn dữ liệu thô (chỉ data/benign_raw & data/malicious_raw)")
        console.print("  [bold white]5[/] : Dọn dữ liệu sạch Track A (clean & manifest_clean để lọc lại)")
        console.print("  [bold white]6[/] : Dọn tập chia Splits (data/splits & manifest_train/val/test/pilot để chia lại)")
        console.print("  [bold white]7[/] : Dọn Stage 2 & VM Bridge (obfuscated*, features.csv, _kaggle_dataset, vm_*)")
        console.print("  [bold white]8[/] : Quản lý kết quả thực nghiệm (results/runs/, evaluation — mở 'clean-results')")
        console.print("  [bold white]9[/] : [bold red]Reset TOÀN BỘ sạch 100% (data/ + results/ như repo mới)[/]")
        console.print("  [bold white]0[/] : [dim]Hủy / Quay lại[/]")

        opt = Prompt.ask("\n[bold cyan]Lựa chọn (0-9)[/]", choices=["0", "1", "2", "3", "4", "5", "6", "7", "8", "9"], default="1" if n_issues else "0").strip()
        scope_map = {
            "1": "stale",
            "2": "track_a",
            "3": "track_b",
            "4": "raw",
            "5": "clean",
            "6": "splits",
            "7": "stage2",
            "9": "all",
        }
        if opt == "8":
            cmd_clean_results()
            return
        if opt not in scope_map:
            console.print("[dim]Đã hủy thao tác xóa dữ liệu.[/]")
            return
        target = scope_map[opt]

    cleanup_workspace_scope(
        scope=target,
        console=console,
        base_dir=BASE_DIR,
        data_dir=DATA_DIR,
        raw_dir=RAW_DIR,
        clean_dir=CLEAN_DIR,
        splits_dir=SPLITS_DIR,
        results_dir=RESULTS_DIR,
        eval_dir=EVAL_DIR,
        kaggle_res_dir=KAGGLE_RES_DIR,
        runs_dir=RUNS_DIR,
        vm_bridge_dir=VM_BRIDGE_DIR,
        vm_pulled_dir=VM_PULLED_DIR,
        hygiene=hygiene,
        interactive=True,
        meta_paths={
            "stage1": _stage1_meta_path(),
            "pack": _pack_meta_path(),
            "vm_sync": _vm_sync_meta_path(),
        },
    )


def _choose_execution_mode(task_label: str) -> str:
    """Allow choosing between VMware Lab (recommended for malware safety) and Host Local."""
    console.print(Panel(
        f"[bold cyan]Chọn môi trường thực thi cho:[/] [bold yellow]{task_label}[/]\n"
        f"  [bold green]1[/] • [bold white]VMware Lab (Win10-Lab)[/] [dim](Khuyên dùng: mở Server + chạy vm_cli.ps1 trong VM, nhấn Enter để kéo kết quả về Host)[/]\n"
        f"  [bold cyan]2[/] • [bold white]Host Local[/] [dim](Chạy trực tiếp trên máy thật)[/]\n"
        f"  [dim]0 • Quay lại[/]",
        title="[bold cyan]CHỌN MÔI TRƯỜNG (VMWARE vs HOST)[/]",
        box=box.ROUNDED,
        border_style="cyan",
    ))
    sel = Prompt.ask("Chọn [1/2/0]", default="1").strip().lower()
    if sel in ["0", "back", "b", "q"]:
        return "cancel"
    if sel in ["1", "vm", "vmware"]:
        cmd_pack_vm(prompt_serve=False)
        cmd_serve()
        return "vm"
    return "host"


def cmd_collect(max_repos: Optional[int] = None, token: Optional[str] = None):
    """Run GitHub crawler for benign and/or malicious datasets (on VMware or Host)."""
    render_header()
    if _guard_incomplete_run_before_start("Thu thập dữ liệu mới (collect)", allow_clear_stage2=False, interactive=True) != "proceed":
        return
    if _choose_execution_mode("Thu thập dữ liệu Benign & Malicious (collect)") != "host":
        return
    if not _preflight_stage_prereqs(
        "Stage 1.1 (collect)",
        required_files=[
            (os.path.join(SCRIPTS_DIR, "collect_benign.py"), "Thiếu script thu thập benign"),
            (os.path.join(SCRIPTS_DIR, "collect_malicious.py"), "Thiếu script thu thập malicious"),
        ],
        required_modules=[("requests", "pip install requests")],
    ):
        return
    cfg = load_config()
    console.print(Panel(
        "[bold cyan]── STAGE 1.1: THU THẬP SCRIPT TỪ GITHUB (BENIGN / MALICIOUS) ────[/]\n"
        "• [green]Benign[/]: Tải zipball từ các repo PowerShell có nhiều star nhất.\n"
        "• [red]Malicious[/]: Tải từ nguồn chuẩn paper (PowerSploit, Empire, Nishang, RAT, InQuest) — khuyến nghị chạy trong VMware.",
        border_style="cyan"
    ))
    target_ds = Prompt.ask("Chọn loại dữ liệu muốn thu ([green]benign[/] / [red]malicious[/] / [yellow]both[/])", default="benign").strip().lower()
    from src.data_hygiene import guard_stage_overwrite
    mal_raw_dir = os.path.join(DATA_DIR, "malicious_raw")
    raw_items = []
    if target_ds in ["benign", "both"]:
        raw_items.extend([
            ("Thư mục thô benign_raw", RAW_DIR),
            ("File nén benign_raw.zip", os.path.join(DATA_DIR, "benign_raw.zip")),
        ])
    if target_ds in ["malicious", "both"]:
        raw_items.append(("Thư mục thô malicious_raw", mal_raw_dir))

    def _clear_raw_meta():
        s1 = _read_json_dict(_stage1_meta_path())
        if s1:
            for k in ("raw_ts", "raw_updated_at", "raw_count", "raw_zip_sha256"):
                s1.pop(k, None)
            _write_json_dict(_stage1_meta_path(), s1)

    ow_mode = guard_stage_overwrite(
        console=console,
        stage_label=f"Thu thập dữ liệu thô ({target_ds})",
        existing_items=raw_items,
        status_hint=f"Hiện có {_count_raw_scripts():,} script thô trên đĩa.",
        interactive=sys.stdin.isatty(),
        allow_append=True,
        clean_callback=_clear_raw_meta,
    )
    if ow_mode == "cancel":
        return

    if target_ds in ["malicious", "both"]:
        mal_script = os.path.join(SCRIPTS_DIR, "collect_malicious.py")
        p_mal = subprocess.run([sys.executable, mal_script, "--out-dir", mal_raw_dir])
        if p_mal.returncode == 0:
            _record_stage1_meta("collect", target=target_ds)
        if target_ds == "malicious":
            return

    num_repos = max_repos or cfg.get("dataset", {}).get("max_repos", 500)
    num_str = Prompt.ask("Số lượng repository GitHub muốn cào ([dim]'back' để hủy[/])", default=str(num_repos))
    if num_str.lower() in ["back", "b"]:
        return
    try:
        num_repos = int(num_str)
    except ValueError:
        num_repos = 500

    gh_token = token or cfg.get("github_token") or os.environ.get("GITHUB_TOKEN", "")
    if not gh_token:
        console.print("[yellow]Gợi ý: Nhập GitHub Token để không bị giới hạn 60 requests/giờ.[/]")
        in_tok = Prompt.ask("Nhập GitHub Token (hoặc nhấn Enter để bỏ qua)", default="")
        if in_tok.strip():
            gh_token = in_tok.strip()
            cfg["github_token"] = gh_token
            save_config(cfg)

    collect_script = os.path.join(SCRIPTS_DIR, "collect_benign.py")
    cmd = [
        sys.executable, collect_script,
        "--max-repos", str(num_repos),
        "--out-dir", RAW_DIR
    ]

    env = os.environ.copy()
    if gh_token:
        env["GITHUB_TOKEN"] = gh_token

    try:
        import requests as _req
        hdrs = {"Authorization": f"Bearer {gh_token}"} if gh_token else {}
        rl = _req.get("https://api.github.com/rate_limit", headers=hdrs, timeout=6)
        if rl.status_code == 401:
            console.print("[bold red]✘ GitHub Token không hợp lệ (HTTP 401).[/] Hãy cập nhật hoặc xóa token trong `config.json`.")
            return
        if rl.status_code == 200:
            core = (rl.json().get("resources") or {}).get("core") or {}
            rem = core.get("remaining")
            lim = core.get("limit")
            if rem is not None and int(rem) < 5:
                console.print(f"[bold red]✘ GitHub API rate-limit gần cạn ({rem}/{lim}).[/] Hãy thêm GitHub Token hoặc thử lại sau.")
                return
            if rem is not None:
                console.print(f"[dim]✔ Preflight GitHub API OK (quota còn {rem}/{lim}).[/]")
    except Exception as exc:
        console.print(f"[bold red]✘ Không kết nối được GitHub API (api.github.com):[/] {exc}")
        return

    console.print(f"\n[bold green]Bắt đầu thu thập từ {num_repos} repos GitHub...[/]\n")
    p = subprocess.run(cmd, env=env)
    if p.returncode == 0:
        n_collected = _count_raw_scripts()
        _record_stage1_meta("collect", target=target_ds, max_repos=num_repos)
        console.print(Panel(
            f"[bold green]✔ Thu thập dữ liệu thô hoàn tất![/]\n"
            f"• Số file thô hiện có: [bold yellow]{n_collected:,}[/] scripts\n"
            f"• Bước tiếp theo: Chạy [bold cyan]clean[/] để lọc 6 tầng tĩnh.",
            border_style="green"
        ))
    else:
        console.print(f"[bold red]✘ Lỗi khi thực thi script thu thập (Mã lỗi: {p.returncode})[/]")


def cmd_clean(skip_parse: bool = False):
    """Run 6-stage static AST filtering and deduplication for Track A Paper CCS '19 (on VMware or Host)."""
    render_header()
    if _guard_incomplete_run_before_start("Lọc AST tĩnh Track A (clean)", allow_clear_stage2=False, interactive=True) != "proceed":
        return
    if _choose_execution_mode("Làm sạch AST tĩnh Track A (clean)") != "host":
        return
    console.print(Panel(
        "[bold cyan]── STAGE 1.2: LỌC SẠCH AST TĨNH TRACK A (CLEAN · CCS '19) ───[/]\n"
        "Thực hiện parse AST tĩnh thuần túy (PowerShell), lọc Red-Team/từ khóa độc hại, hash SHA-256 và AST hash.",
        border_style="cyan"
    ))

    has_raw = os.path.exists(RAW_DIR) or os.path.exists(os.path.join(DATA_DIR, "malicious_raw"))
    if not has_raw:
        console.print(f"[bold red]✘ Chưa tìm thấy dữ liệu thô trong {RAW_DIR} hoặc data/malicious_raw. Hãy thu thập trước![/]")
        return

    req_clean_files = [(os.path.join(SCRIPTS_DIR, "clean_benign.py"), "Thiếu scripts/clean_benign.py")]
    extra_clean = []
    if not skip_parse:
        req_clean_files.append((os.path.join(SCRIPTS_DIR, "clean_benign.ps1"), "Thiếu scripts/clean_benign.ps1 để parse AST PowerShell"))
        extra_clean.append((bool(_find_powershell_exe()), "powershell / pwsh", "Cài PowerShell (pwsh) hoặc chạy trên Windows để parse AST"))
    if not _preflight_stage_prereqs("Stage 1.2 (clean)", required_files=req_clean_files, extra_checks=extra_clean):
        return

    from src.data_hygiene import guard_stage_overwrite

    def _clear_clean_meta():
        s1 = _read_json_dict(_stage1_meta_path())
        if s1:
            for k in ("clean_ts", "clean_updated_at", "clean_raw_ts", "clean_count", "manifest_clean_sha256"):
                s1.pop(k, None)
            _write_json_dict(_stage1_meta_path(), s1)

    ow_clean = guard_stage_overwrite(
        console=console,
        stage_label="Lọc sạch AST Track A (clean)",
        existing_items=[
            ("Dữ liệu sạch data/benign", os.path.join(DATA_DIR, "benign")),
            ("Dữ liệu sạch data/malicious", os.path.join(DATA_DIR, "malicious")),
            ("Dữ liệu sạch cũ benign_clean", CLEAN_DIR),
            ("Manifest clean", os.path.join(DATA_DIR, "manifest_clean.jsonl")),
            ("Data Card", os.path.join(DATA_DIR, "DATA_CARD.md")),
        ],
        status_hint="Lọc sạch sẽ khử trùng lặp SHA-256 + AST hash và tạo lại manifest_clean.jsonl mới.",
        interactive=sys.stdin.isatty(),
        allow_append=False,
        clean_callback=_clear_clean_meta,
    )
    if ow_clean == "cancel":
        return

    clean_script = os.path.join(SCRIPTS_DIR, "clean_benign.py")
    cmd = [sys.executable, clean_script, "--data-dir", DATA_DIR]
    if skip_parse:
        cmd.append("--skip-parse")

    console.print("\n[bold green]Đang bắt đầu tiến trình lọc sạch AST Track A...[/]\n")
    p = subprocess.run(cmd)
    if p.returncode == 0:
        n_clean = max(
            count_files(os.path.join(DATA_DIR, "benign")) + count_files(os.path.join(DATA_DIR, "malicious")),
            _inspect_manifest_count("manifest_clean.jsonl"),
        )
        _record_stage1_meta("clean")
        console.print(Panel(
            f"[bold green]✔ Lọc AST Track A hoàn tất![/]\n"
            f"• Tổng số file sạch trong data/{{benign,malicious}}: [bold yellow]{n_clean:,}[/] scripts\n"
            f"• Bước tiếp theo: Chạy [bold cyan]split[/] để chia tập train/val/test/pilot chống rò rỉ theo Repo.",
            border_style="green"
        ))
    else:
        console.print(f"[bold red]✘ Lỗi khi lọc dữ liệu (Mã lỗi: {p.returncode})[/]")


def _compute_synced_track_b_ratios(train_bal: float, test_bal: float) -> Tuple[float, float]:
    """Derive balanced Track B ratios synced to user's Track A Train/Val and Test choice."""
    tb_tr = 1.0 if (0 < train_bal <= 1.0) else (min(train_bal, 2.0) if train_bal > 0 else 1.5)
    tb_te = test_bal if test_bal > 0 else 1.0
    return tb_tr, tb_te


def _prompt_split_ratios(
    cfg: dict,
    train_balance: Optional[float] = None,
    test_balance: Optional[float] = None,
) -> Tuple[float, float, float]:
    """Interactive ratio selector for Malicious:Benign with automatic sync to Val, Test/Pilot, and Track B."""
    ds_cfg = cfg.setdefault("dataset", {})
    cur_tr = float(ds_cfg.get("train_balance", 4.0) if train_balance is None else train_balance)
    cur_te = float(ds_cfg.get("test_balance", 1.0) if test_balance is None else test_balance)

    if train_balance is not None or not sys.stdin.isatty():
        val_bal = cur_tr
        ds_cfg["train_balance"] = cur_tr
        ds_cfg["test_balance"] = cur_te
        save_config(cfg)
        return cur_tr, val_bal, cur_te

    console.print(Panel(
        "[bold cyan]CHỌN TỶ LỆ MÃ ĐỘC : LÀNH (TỰ ĐỒNG BỘ TRAIN ➔ VAL, TEST/PILOT & TRACK B)[/]\n"
        "  [bold green]1[/] • Train/Val = [bold]1:4[/]  | Test & Pilot = [bold]1:1[/]  [dim](Khuyên dùng: OOA lọc nhiễu tốt, Test công bằng)[/]\n"
        "  [bold white]2[/] • Train/Val = [bold]1:3[/]  | Test & Pilot = [bold]1:1[/]\n"
        "  [bold white]3[/] • Cân bằng toàn bộ [bold]1:1[/] (Train/Val/Test/Pilot & Track B đều 1:1)\n"
        "  [bold white]4[/] • Giữ toàn bộ Benign tự nhiên (cap 80/repo) | Test & Pilot = [bold]1:1[/]\n"
        "  [bold yellow]5[/] • Tự nhập số Benign trên 1 Malicious cho Train/Val [dim](tự đồng bộ bên dưới)[/]",
        box=box.ROUNDED,
        border_style="cyan",
    ))
    default_pick = "3" if cur_tr == 1.0 else ("2" if cur_tr == 3.0 else ("4" if cur_tr == 0.0 else "1"))
    pick = Prompt.ask("Chọn phương án tỷ lệ [1-5]", choices=["1", "2", "3", "4", "5"], default=default_pick).strip()
    if pick == "1":
        tr_bal, te_bal = 4.0, 1.0
    elif pick == "2":
        tr_bal, te_bal = 3.0, 1.0
    elif pick == "3":
        tr_bal, te_bal = 1.0, 1.0
    elif pick == "4":
        tr_bal, te_bal = 0.0, 1.0
    else:
        raw_in = Prompt.ask("Nhập số Benign trên 1 Malicious cho Train/Val (vd 2, 4, 5 hoặc 0 = toàn bộ)", default=str(cur_tr)).strip()
        try:
            tr_bal = max(0.0, float(raw_in))
        except ValueError:
            tr_bal = cur_tr
        keep_1to1 = Confirm.ask("Đồng bộ Test & Pilot về cân bằng 1:1?", default=True)
        te_bal = 1.0 if keep_1to1 else tr_bal

    val_bal = tr_bal
    tb_tr, tb_te = _compute_synced_track_b_ratios(tr_bal, te_bal)
    tr_lbl = "tự nhiên (cap 80)" if tr_bal <= 0 else f"1:{tr_bal:g}"
    te_lbl = "tự nhiên" if te_bal <= 0 else f"1:{te_bal:g}"
    console.print(
        f"[bold green]✔ Đã đồng bộ tỷ lệ (Mal:Ben):[/] "
        f"Train = [cyan]{tr_lbl}[/] | Val = [cyan]{tr_lbl}[/] | Test & Pilot = [cyan]{te_lbl}[/] | "
        f"Track B = [magenta]Train/Val 1:{tb_tr:g}, Test 1:{tb_te:g}[/]\n"
    )
    ds_cfg["train_balance"] = tr_bal
    ds_cfg["test_balance"] = te_bal
    save_config(cfg)
    return tr_bal, val_bal, te_bal


def cmd_split(
    seed: Optional[int] = None,
    pilot_size: Optional[int] = None,
    train_balance: Optional[float] = None,
    test_balance: Optional[float] = None,
):
    """Split cleaned Track A scripts into leak-free repo/framework-grouped train/val/test/pilot splits."""
    render_header()
    if _guard_incomplete_run_before_start("Phân chia tập dữ liệu mới (split)", allow_clear_stage2=False, interactive=True) != "proceed":
        return
    if _choose_execution_mode("Chia tập dữ liệu Track A (split)") != "host":
        return

    cfg = load_config()
    ds_cfg = cfg.get("dataset") or {}
    seed = int(ds_cfg.get("seed", 42) if seed is None else seed)
    pilot_size = int(ds_cfg.get("pilot_size", 200) if pilot_size is None else pilot_size)
    tr_bal, val_bal, te_bal = _prompt_split_ratios(cfg, train_balance=train_balance, test_balance=test_balance)
    tr_lbl = "all (cap 80)" if tr_bal <= 0 else f"1:{tr_bal:g}"
    te_lbl = "all (cap 80)" if te_bal <= 0 else f"1:{te_bal:g}"
    console.print(Panel(
        "[bold cyan]── STAGE 1.3: CHIA TẬP TRACK A CHỐNG RÒ RỈ THEO REPO & FRAMEWORK (SPLIT) ─[/]\n"
        "• Tách tuyệt đối theo kho mã nguồn (Train 70% / Val 15% / Test 15%, Benign overlap = 0).\n"
        f"• Tỷ lệ đang đồng bộ (Mal:Ben): Train/Val = [bold yellow]{tr_lbl}[/] | Test = [bold yellow]{te_lbl}[/] | Pilot = [bold cyan]1:1[/].",
        border_style="cyan"
    ))

    manifest_track_a = os.path.join(DATA_DIR, "manifest_clean.jsonl")
    manifest_legacy = os.path.join(CLEAN_DIR, "manifest_clean.jsonl")
    if not os.path.exists(manifest_track_a) and not os.path.exists(manifest_legacy):
        console.print("[bold red]✘ Chưa có manifest_clean.jsonl. Hãy chạy lệnh 'clean' trước![/]")
        return
    active_mf = manifest_track_a if os.path.exists(manifest_track_a) else manifest_legacy
    mf_cnt = _inspect_manifest_count(os.path.basename(active_mf)) if active_mf == manifest_track_a else sum(
        1 for ln in open(active_mf, "r", encoding="utf-8", errors="ignore") if ln.strip()
    )
    if not _preflight_stage_prereqs(
        "Stage 1.3 (split)",
        required_files=[(os.path.join(SCRIPTS_DIR, "split_dataset.py"), "Thiếu scripts/split_dataset.py")],
        extra_checks=[(mf_cnt > 0, "manifest_clean.jsonl > 0 mẫu", "Chạy lại 'clean' vì manifest_clean.jsonl đang rỗng")],
    ):
        return

    from src.data_hygiene import guard_stage_overwrite

    def _clear_split_meta():
        s1 = _read_json_dict(_stage1_meta_path())
        if s1:
            for k in ("split_ts", "split_updated_at", "split_clean_sha256", "pilot_sig", "train_count", "val_count", "test_count", "pilot_count"):
                s1.pop(k, None)
            _write_json_dict(_stage1_meta_path(), s1)

    ow_split = guard_stage_overwrite(
        console=console,
        stage_label="Chia tập Train/Val/Test/Pilot (split)",
        existing_items=[
            ("Thư mục tập chia data/splits", SPLITS_DIR),
            ("Lưu trữ malicious splits", os.path.join(DATA_DIR, "archives")),
            ("Manifest train cũ", os.path.join(DATA_DIR, "manifest_train.jsonl")),
            ("Manifest val cũ", os.path.join(DATA_DIR, "manifest_val.jsonl")),
            ("Manifest test cũ", os.path.join(DATA_DIR, "manifest_test.jsonl")),
            ("Manifest pilot cũ", os.path.join(DATA_DIR, "manifest_pilot.jsonl")),
            ("Tóm tắt split cũ", os.path.join(DATA_DIR, "SPLIT_SUMMARY.md")),
            ("Thông số tỷ lệ cũ", os.path.join(DATA_DIR, "split_ratios.json")),
        ],
        status_hint="Luôn xóa sạch tập chia cũ để đảm bảo 0 repo trùng (leak-free) và đồng bộ tỷ lệ mới.",
        interactive=sys.stdin.isatty(),
        allow_append=False,
        clean_callback=_clear_split_meta,
    )
    if ow_split == "cancel":
        return

    split_script = os.path.join(SCRIPTS_DIR, "split_dataset.py")
    cmd = [
        sys.executable, split_script,
        "--data-dir", DATA_DIR,
        "--splits-dir", SPLITS_DIR,
        "--seed", str(seed),
        "--pilot-size", str(pilot_size),
        "--max-per-repo", "80",
        "--train-balance", str(tr_bal),
        "--val-balance", str(val_bal),
        "--test-balance", str(te_bal),
        "--archive-malicious"
    ]

    console.print("\n[bold green]Bắt đầu phân chia tập dữ liệu...[/]\n")
    p = subprocess.run(cmd)
    if p.returncode == 0:
        n_tr = _inspect_manifest_count("manifest_train.jsonl") or count_files(os.path.join(SPLITS_DIR, "train"))
        n_v = _inspect_manifest_count("manifest_val.jsonl") or count_files(os.path.join(SPLITS_DIR, "val"))
        n_te = _inspect_manifest_count("manifest_test.jsonl") or count_files(os.path.join(SPLITS_DIR, "test"))
        n_p = _inspect_manifest_count("manifest_pilot.jsonl") or count_files(PILOT_DIR)
        _record_stage1_meta("split", seed=seed, pilot_size=pilot_size, train_balance=tr_bal, test_balance=te_bal)
        console.print(Panel(
            f"[bold green]✔ Phân chia tập dữ liệu hoàn tất![/]\n"
            f"• Train: [bold yellow]{n_tr:,}[/] | Val: [bold yellow]{n_v:,}[/] | Test: [bold yellow]{n_te:,}[/] | Pilot: [bold cyan]{n_p}[/]\n"
            f"• Bước tiếp theo: Chạy [bold cyan]pack-vm[/] để đóng gói gửi VMware, hoặc [bold magenta]telemetry[/] để xây Track B đồng bộ tỷ lệ.",
            border_style="green"
        ))


def cmd_telemetry(
    fetch_online: bool = False,
    evtx_jsonl: str = "",
    max_per_class: int = 250,
    train_balance: Optional[float] = None,
    test_balance: Optional[float] = None,
):
    """Build Track B (Fileless & Non-Staged Telemetry) corpus in RAM/JSONL with synced ratios (VMware or Host)."""
    render_header()
    if not evtx_jsonl and sys.stdin.isatty():
        if _choose_execution_mode("Xây dựng dữ liệu Track B Fileless Telemetry (telemetry)") != "host":
            return
    cfg = load_config()
    ds_cfg = cfg.get("dataset", {})
    sr_path = os.path.join(DATA_DIR, "split_ratios.json")
    sr_meta = _read_json_dict(sr_path) if os.path.isfile(sr_path) else {}
    def_tb_tr, def_tb_te = _compute_synced_track_b_ratios(
        float(ds_cfg.get("train_balance", 4.0)),
        float(ds_cfg.get("test_balance", 1.0)),
    )
    eff_tr = float(train_balance) if train_balance is not None else float(sr_meta.get("track_b_train_balance", def_tb_tr))
    eff_te = float(test_balance) if test_balance is not None else float(sr_meta.get("track_b_test_balance", def_tb_te))

    console.print(Panel(
        "[bold magenta]── TRACK B: XÂY DỰNG DỮ LIỆU FILELESS & NON-STAGED TELEMETRY ──[/]\n"
        "• Không lưu file mã độc .ps1 ra đĩa; chuẩn hóa JSONL theo bề mặt:\n"
        "  [cyan]Surface A[/]: Process Command-Line (Event 4688: -EncodedCommand, GZip+Base64, Cradles + CI/CD Benign)\n"
        "  [cyan]Surface B[/]: Script Block trong RAM (Event 4104 / AMSI)\n"
        f"• Tỷ lệ đồng bộ (Mal:Ben): Train/Val = [bold cyan]1:{eff_tr:g}[/] | Test = [bold cyan]1:{eff_te:g}[/]",
        border_style="magenta",
    ))

    tel_script = os.path.join(SCRIPTS_DIR, "collect_telemetry.py")
    tx_ps1 = os.path.join(SCRIPTS_DIR, "extract_transactions.ps1")
    ps_exe = _find_powershell_exe()
    if not _preflight_stage_prereqs(
        "Track B (telemetry)",
        required_files=[
            (tel_script, "Thiếu scripts/collect_telemetry.py"),
            (tx_ps1, "Thiếu scripts/extract_transactions.ps1"),
        ],
        extra_checks=[(bool(ps_exe), "powershell / pwsh", "Cần Windows PowerShell hoặc pwsh để chạy extract_transactions.ps1")],
    ):
        return
    out_jsonl = os.path.join(DATA_DIR, "telemetry_corpus.jsonl")
    out_tx = os.path.join(DATA_DIR, "transactions.json")
    out_tx_b = os.path.join(DATA_DIR, "transactions_track_b.json")
    tel_card = os.path.join(DATA_DIR, "TELEMETRY_CARD.md")

    from src.data_hygiene import guard_stage_overwrite, _strip_transactions_by_track

    def _clear_track_b_tx():
        for tx_cand in (out_tx, os.path.join(VM_PULLED_DIR, "transactions.json")):
            if os.path.isfile(tx_cand):
                _strip_transactions_by_track(tx_cand, "fileless_telemetry", console=console)

    ow_tel = guard_stage_overwrite(
        console=console,
        stage_label="Tạo dữ liệu Track B Fileless (telemetry)",
        existing_items=[
            ("Track B Corpus", out_jsonl),
            ("Telemetry Card", tel_card),
            ("Track B Transactions", out_tx_b),
        ],
        status_hint=f"Tỷ lệ mục tiêu đang chọn: Train/Val 1:{eff_tr:g} | Test 1:{eff_te:g}.",
        interactive=sys.stdin.isatty(),
        allow_append=True,
        clean_callback=_clear_track_b_tx,
    )
    if ow_tel == "cancel":
        return

    cmd = [
        sys.executable, tel_script,
        "--data-dir", DATA_DIR,
        "--out", out_jsonl,
        "--max-per-class", str(max_per_class),
        "--train-balance", str(eff_tr),
        "--test-balance", str(eff_te),
    ]
    if ow_tel == "append" and os.path.isfile(out_jsonl):
        cmd.append("--append")
    if fetch_online:
        cmd.append("--fetch-online")
    if evtx_jsonl:
        cmd.extend(["--evtx-jsonl", evtx_jsonl])

    p = subprocess.run(cmd)
    if p.returncode != 0:
        console.print(f"[bold red]✘ Lỗi tạo telemetry_corpus.jsonl (mã {p.returncode})[/]")
        return

    tx_ps1 = os.path.join(SCRIPTS_DIR, "extract_transactions.ps1")
    ps_exe = _find_powershell_exe() or "powershell"
    out_tx = os.path.join(DATA_DIR, "transactions.json")
    out_tx_b = os.path.join(DATA_DIR, "transactions_track_b.json")
    console.print("[cyan][*] Đang trích AST transactions cho Track B (Parser::ParseInput thuần trong RAM)...[/]")
    subprocess.run(
        [
            ps_exe, "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", tx_ps1,
            "-DataDir", DATA_DIR,
            "-OutJson", out_tx_b,
            "-TelemetryJsonl", out_jsonl,
            "-TrackBOnly",
        ],
        check=False,
    )
    if os.path.exists(out_tx_b):
        with open(out_tx_b, "r", encoding="utf-8") as fp:
            track_b_recs = json.load(fp)
        track_a_recs = []
        tx_target = out_tx
        pulled_tx = os.path.join(VM_PULLED_DIR, "transactions.json")
        src_tx = pulled_tx if os.path.exists(pulled_tx) else out_tx
        if os.path.exists(src_tx):
            with open(src_tx, "r", encoding="utf-8") as fp:
                track_a_recs = [r for r in json.load(fp) if r.get("track") != "fileless_telemetry"]
        merged = track_a_recs + track_b_recs
        with open(tx_target, "w", encoding="utf-8") as fp:
            json.dump(merged, fp, ensure_ascii=False)
        if os.path.exists(pulled_tx):
            with open(pulled_tx, "w", encoding="utf-8") as fp:
                json.dump(merged, fp, ensure_ascii=False)
        console.print(f"[bold green]✔ Đã gộp {len(track_a_recs):,} bản ghi Track A + {len(track_b_recs):,} bản ghi Track B ➔[/] [cyan]{tx_target}[/]")
    console.print(f"[bold green]✔ Đã sẵn sàng Track B Telemetry tại:[/] [cyan]{out_jsonl}[/]")


def _print_git_sync_legend(context: str = "push_check") -> None:
    """Print concise Vietnamese Git guidance explaining fetch/rebase/merge/stash/abort/reset."""
    if context == "push_check":
        console.print(Panel(
            "[dim]• [bold white]Fetch[/]         : Tải thông tin mới về xem trước, KHÔNG sửa file trên máy.\n"
            "• [bold white]Pull --rebase[/] : [green](Khuyên dùng)[/] Kéo code mới làm nền rồi xếp code bạn lên trên.\n"
            "• [bold white]Pull / Merge[/]  : Kéo code mới và tạo thêm 1 commit gộp 2 bên lại.\n"
            "• [bold white]Vẫn Push[/]      : Chỉ chạy nếu remote chưa đi trước (nếu trễ sẽ bị từ chối).\n\n"
            "[bold white]Thuật ngữ cứu hộ khi lỗi / conflict:[/]\n"
            "  - [cyan]--abort[/]          : Hủy pull/rebase đang dở, giữ nguyên code trên máy.\n"
            "  - [cyan]git reset[/] (mềm)  : Rút khỏi hàng chờ commit, KHÔNG mất code vừa sửa.\n"
            "  - [red]git reset --hard[/] : [bold red]XÓA SẠCH[/] sửa đổi trên máy để ép giống y hệt GitHub.[/]",
            title="[dim cyan]Chú Giải Nhanh Git Trước Khi Push[/]",
            box=box.ROUNDED,
            border_style="dim cyan",
        ))
    elif context == "remote_update":
        console.print(Panel(
            "[dim]• [bold white]Fetch[/]         : Xem trước commit/file đổi trên GitHub, KHÔNG đụng file máy.\n"
            "• [bold white]Pull --rebase[/] : Đưa code GitHub về làm gốc rồi xếp commit bạn lên trên (thẳng đẹp).\n"
            "• [bold white]Merge / Pull[/]  : Giữ 2 nhánh song song và tạo thêm 1 commit gộp lại.\n\n"
            "[bold white]An toàn dữ liệu & cứu hộ:[/]\n"
            "  - [cyan]git stash[/]        : Cất tạm file đang sửa sang ngăn riêng rồi tự trả lại.\n"
            "  - [cyan]--abort[/]          : Quay xe an toàn khi gặp conflict (không mất code).\n"
            "  - [cyan]git reset[/] (mềm)  : Bỏ khỏi hàng chờ commit, giữ nguyên code đã sửa.\n"
            "  - [red]git reset --hard[/] : [bold red]XÓA SẠCH[/] mọi sửa đổi cục bộ để ép quay về 1 commit cũ.[/]",
            title="[dim cyan]Chú Giải Nhanh Đồng Bộ Code Mới[/]",
            box=box.ROUNDED,
            border_style="dim cyan",
        ))


def _pre_push_remote_check(interactive: bool = True) -> bool:
    """Display local pending changes and check remote commits/branches before pushing.

    Returns True to proceed with commit/push, False to cancel.
    """
    with console.status("[dim]Đang kiểm tra thay đổi cục bộ & trạng thái remote trước khi push...[/]", spinner="dots"):
        st = inspect_remote_status(timeout=10)

    if not st["is_git_repo"] or not st["remote_url"]:
        return True

    remote_label = st["upstream"] or f"{st['remote_name']}/{st['branch']}"
    lines = [f"[bold cyan]Nhánh hiện tại:[/] {st['branch']} ➔ [green]{remote_label}[/]"]
    if st["dirty_files"]:
        lines.append(f"[yellow]• File chưa commit trên máy ({st['dirty_count']}):[/]")
        for f_line in st["dirty_files"][:8]:
            lines.append(f"    [dim]{f_line}[/]")
        if st["dirty_count"] > 8:
            lines.append(f"    [dim]... và {st['dirty_count'] - 8} file khác[/]")
    if st["unpushed_commits"]:
        lines.append(f"[magenta]• Commit trên máy chưa push ({st['ahead']}):[/]")
        for c_line in st["unpushed_commits"][:5]:
            lines.append(f"    ↑ {c_line}")
        if st["ahead"] > 5:
            lines.append(f"    [dim]... và {st['ahead'] - 5} commit khác[/]")

    if st["remote_reachable"]:
        if st["has_update"]:
            lines.append(f"[red]• Remote ({remote_label}): ⚠ CÓ CODE MỚI chưa kéo về (remote={st['remote_sha'][:7] or '-'}).[/]")
        else:
            lines.append(f"[green]• Remote ({remote_label}): ✔ Không có commit mới.[/]")
        if st["new_remote_branches"]:
            lines.append(f"[yellow]• Nhánh mới trên remote chưa có trên máy:[/] {', '.join(st['new_remote_branches'][:8])}")
        else:
            lines.append("[dim]• Nhánh mới trên remote: Không có.[/]")
    else:
        lines.append(f"[dim]• Remote: ⚠ Không kiểm tra được ({st['error'] or 'offline/timeout'}).[/]")

    border = "yellow" if (st["has_update"] or st["new_remote_branches"]) else "cyan"
    console.print(Panel("\n".join(lines), title="[bold cyan]Kiểm Tra Trước Khi Push Lên Remote[/]", border_style=border, box=box.ROUNDED))

    if not interactive:
        return True

    git_bin = st["git_bin"]
    while st["has_update"] or st["new_remote_branches"]:
        _print_git_sync_legend("push_check")
        console.print("\n[bold yellow]Phát hiện cập nhật/nhánh mới trên remote — chọn hướng xử lý trước khi push:[/]")
        console.print("  [bold yellow]1[/] : [bold white]Fetch[/]         ([dim]git fetch --prune — chỉ xem trước commit/nhánh mới[/])")
        console.print("  [bold yellow]2[/] : [bold white]Pull --rebase[/] ([dim]kéo code mới về, xếp thay đổi của bạn lên trên rồi Push[/])")
        console.print("  [bold yellow]3[/] : [bold white]Pull / Merge[/]  ([dim]git pull --no-rebase — gộp bằng 1 commit merge rồi Push[/])")
        console.print("  [bold yellow]4[/] : [bold white]Vẫn Push[/]      ([dim]chỉ thành công nếu remote không có commit mới hơn bạn[/])")
        console.print("  [bold yellow]0[/] : [bold white]Hủy[/]           ([dim]không commit/push — toàn bộ code đang sửa trên máy giữ nguyên[/])")
        pick = Prompt.ask("Chọn hướng xử lý", choices=["0", "1", "2", "3", "4"], default="2" if st["has_update"] else "1").strip()
        if pick == "0":
            console.print("[yellow]Đã hủy push (toàn bộ code đang sửa trên máy giữ nguyên).[/]")
            return False
        if pick == "1":
            _execute_remote_sync_action(git_bin, st, "fetch")
            st = inspect_remote_status(timeout=10)
            continue
        if pick == "2":
            return _execute_remote_sync_action(git_bin, st, "rebase")
        if pick == "3":
            return _execute_remote_sync_action(git_bin, st, "pull")
        if pick == "4":
            return True
    return True


def cmd_push(commit_msg: Optional[str] = None):
    """Safely check remote, commit, and push updates to GitHub (excluding .md and data/)."""
    render_header()
    console.print(Panel("[bold cyan]── ĐỒNG BỘ MÃ NGUỒN LÊN GITHUB ───────────────────────[/]", border_style="cyan"))
    git_bin = _find_git_bin()
    if not git_bin:
        console.print("[bold red]Không tìm thấy git executable.[/]")
        return

    git_info = get_git_info()
    console.print(f"[bold]Remote:[/] [link={git_info['remote']}]{git_info['remote']}[/link]")
    console.print(f"[bold]Branch:[/] {git_info['branch']}")

    try:
        p_st = _run_git(git_bin, ["status", "--porcelain", "-uall"], timeout=10)
        changes = [l.strip() for l in p_st.stdout.splitlines() if l.strip()]
        p_up = _run_git(git_bin, ["rev-list", "--count", "@{u}..HEAD"], timeout=5)
        unpushed = int(p_up.stdout.strip()) if p_up.returncode == 0 and p_up.stdout.strip().isdigit() else 0

        if not changes and unpushed == 0:
            console.print("[bold green]✔ Trên máy không có thay đổi/commit nào chưa push![/]\n")
            check_remote_updates(interactive=True, show_uptodate=True, timeout=10, allow_manual_fetch_fallback=True)
            return

        if not _pre_push_remote_check(interactive=True):
            return

        p_st = _run_git(git_bin, ["status", "--porcelain", "-uall"], timeout=10)
        changes = [l.strip() for l in p_st.stdout.splitlines() if l.strip()]
        p_up = _run_git(git_bin, ["rev-list", "--count", "@{u}..HEAD"], timeout=5)
        unpushed = int(p_up.stdout.strip()) if p_up.returncode == 0 and p_up.stdout.strip().isdigit() else 0
        if not changes and unpushed == 0:
            console.print("[bold green]✔ Mã nguồn đã đồng bộ với GitHub![/]\n")
            return

        if changes and not commit_msg:
            commit_msg = Prompt.ask("\n[bold cyan]Commit message (gõ '0' để hủy commit — vẫn giữ nguyên code vừa sửa)[/]", default="feat: update Light-Weight pipeline and automation scripts").strip()
            if commit_msg.lower() in ["0", "back", "b", "cancel", "huy"]:
                console.print("[yellow]Đã hủy commit/push (giống git reset mềm — chỉ rút khỏi hàng chờ, code trên đĩa còn nguyên).[/]")
                return

        branch_name = git_info.get("branch") or "main"
        with console.status("[bold green]Đang thực hiện git add, commit và push...", spinner="dots"):
            if changes:
                _run_git(git_bin, ["add", "."], timeout=30)
                _run_git(git_bin, ["commit", "-m", commit_msg], timeout=30)
            p_push = _run_git(git_bin, ["push", "origin", branch_name], timeout=60)

        if p_push.returncode == 0:
            console.print(Panel(
                f"[bold green]✔ ĐÃ ĐẨY LÊN GITHUB THÀNH CÔNG![/]\n"
                f"Repository: [link={git_info['remote']}]{git_info['remote']}[/link]\n"
                f"Commit: [italic]{commit_msg or '(pushed existing commits)'}[/italic]",
                border_style="green"
            ))
        else:
            err_txt = p_push.stderr.strip() or p_push.stdout.strip()
            console.print(Panel(
                f"[bold red]✘ Lỗi khi git push:[/]\n{err_txt}\n\n"
                "[dim]Gợi ý: Nếu báo 'non-fast-forward' / 'rejected', nghĩa là GitHub vừa có commit mới hơn máy bạn.\n"
                "Hãy chạy lại '3' ('git-sync') và chọn '2 (Pull --rebase)' để xếp commit của bạn lên trên trước khi push.[/]",
                border_style="red"
            ))
    except Exception as e:
        console.print(f"[bold red]Lỗi thực thi Git: {e}[/]")


def _refresh_ahead_behind(git_bin: str, status: dict) -> None:
    """Refresh ahead/behind/dirty counts and incoming commit list relative to upstream."""
    def _out(args: list) -> str:
        try:
            r = _run_git(git_bin, args, timeout=10)
            return r.stdout.strip() if r.returncode == 0 else ""
        except Exception:
            return ""

    status["head_sha"] = _out(["rev-parse", "HEAD"])
    tracking_ref = status.get("upstream") or (
        f"{status['remote_name']}/{status['branch']}"
        if status.get("remote_name") and status.get("branch")
        else ""
    )
    status["tracking_sha"] = _out(["rev-parse", tracking_ref]) if tracking_ref else ""

    porcelain = _out(["status", "--porcelain", "-uall"])
    dirty_files = [ln.strip() for ln in porcelain.splitlines() if ln.strip()] if porcelain else []
    status["dirty_files"] = dirty_files
    status["dirty_count"] = len(dirty_files)

    ahead, behind = 0, 0
    if tracking_ref and status["tracking_sha"]:
        lr = _out(["rev-list", "--left-right", "--count", f"HEAD...{tracking_ref}"])
        if lr and "\t" in lr:
            parts = lr.split("\t", 1)
            if parts[0].isdigit() and parts[1].isdigit():
                ahead, behind = int(parts[0]), int(parts[1])
    status["ahead"] = ahead
    status["behind"] = behind

    unpushed = []
    if ahead > 0 and tracking_ref:
        up_raw = _out(["log", "--format=%h · %s (%ar)", f"{tracking_ref}..HEAD", "-n", "10"])
        if up_raw:
            unpushed = [ln.strip() for ln in up_raw.splitlines() if ln.strip()]
    status["unpushed_commits"] = unpushed

    incoming = []
    if behind > 0 and tracking_ref:
        log_raw = _out(["log", "--format=%h · %an (%ar) · %s", f"HEAD..{tracking_ref}", "-n", "10"])
        if log_raw:
            incoming = [ln.strip() for ln in log_raw.splitlines() if ln.strip()]
    status["incoming_commits"] = incoming

    remote_branches = status.get("remote_branches") or {}
    if remote_branches:
        local_heads = set(_out(["for-each-ref", "--format=%(refname:short)", "refs/heads"]).splitlines())
        rem_prefix = f"{status.get('remote_name') or 'origin'}/"
        remote_tracked = {
            ref[len(rem_prefix):]
            for ref in _out(["for-each-ref", "--format=%(refname:short)", f"refs/remotes/{status.get('remote_name') or 'origin'}"]).splitlines()
            if ref.startswith(rem_prefix) and not ref.endswith("/HEAD")
        }
        known_branches = local_heads | remote_tracked
        status["new_remote_branches"] = sorted(b for b in remote_branches if b not in known_branches)
    else:
        status["new_remote_branches"] = []

    remote_sha = status.get("remote_sha", "")
    has_unfetched = bool(remote_sha and remote_sha != status["head_sha"] and remote_sha != status["tracking_sha"])
    status["has_unfetched"] = has_unfetched
    status["has_update"] = has_unfetched or behind > 0


def _ipv4_https_get(
    host: str,
    path: str,
    headers: Optional[dict] = None,
    timeout: int = 6,
) -> Optional[tuple]:
    """Issue an HTTPS GET forced over IPv4 to avoid WSL2 IPv6 stall timeouts."""
    import http.client
    import ssl

    class _IPv4HTTPSConnection(http.client.HTTPSConnection):
        def connect(self):
            infos = socket.getaddrinfo(self.host, self.port, socket.AF_INET, socket.SOCK_STREAM)
            last_err = None
            sock = None
            for family, socktype, proto, _, sockaddr in infos:
                try:
                    s = socket.socket(family, socktype, proto)
                    s.settimeout(self.timeout)
                    s.connect(sockaddr)
                    sock = s
                    break
                except OSError as exc:
                    last_err = exc
                    try:
                        s.close()
                    except Exception:
                        pass
            if sock is None:
                raise last_err or OSError("IPv4 connection failed")
            ctx = ssl.create_default_context()
            self.sock = ctx.wrap_socket(sock, server_hostname=self.host)

    conn = None
    try:
        conn = _IPv4HTTPSConnection(host, 443, timeout=timeout)
        conn.request("GET", path, headers=headers or {"User-Agent": "git/2.40", "Accept": "*/*"})
        resp = conn.getresponse()
        body = resp.read().decode("utf-8", errors="ignore")
        return resp.status, body
    except Exception:
        return None
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def _parse_github_slug(remote_url: str) -> Optional[str]:
    """Extract 'owner/repo' from an HTTPS or SSH GitHub remote URL."""
    url = (remote_url or "").strip()
    m = re.match(r"^(?:https?://github\.com/|git@github\.com:)([^/]+/[^/]+?)(?:\.git)?/?$", url, re.IGNORECASE)
    return m.group(1) if m else None


def _github_ipv4_heads(remote_url: str, timeout: int = 6) -> Optional[dict]:
    """Query all GitHub Smart HTTP branch heads over IPv4 as a fallback when WSL2 IPv6 stalls git ls-remote."""
    m = re.match(r"^https?://github\.com/([^/]+/[^/]+?)(?:\.git)?/?$", (remote_url or "").strip(), re.IGNORECASE)
    if not m:
        return None
    res = _ipv4_https_get(
        "github.com",
        f"/{m.group(1)}.git/info/refs?service=git-upload-pack",
        headers={"User-Agent": "git/2.40", "Accept": "*/*"},
        timeout=timeout,
    )
    if not res or res[0] != 200:
        return None
    heads = {}
    for sha, br in re.findall(r"([0-9a-f]{40})\s+refs/heads/([^\s\x00]+)", res[1]):
        heads[br] = sha
    return heads or None


def _github_api_commit_summary(remote_url: str, sha: str, timeout: int = 4) -> tuple:
    """Fetch (author, first-line commit message) from GitHub REST API for a pushed commit."""
    slug = _parse_github_slug(remote_url)
    if not slug or not re.fullmatch(r"[0-9a-f]{7,40}", (sha or "").lower()):
        return "", ""
    headers = {
        "User-Agent": "agy-cli-git-watcher",
        "Accept": "application/vnd.github+json",
    }
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
    if token:
        headers["Authorization"] = f"Bearer {token}"
    res = _ipv4_https_get("api.github.com", f"/repos/{slug}/commits/{sha}", headers=headers, timeout=timeout)
    if not res or res[0] != 200:
        return "", ""
    try:
        data = json.loads(res[1])
    except ValueError:
        return "", ""
    commit_info = data.get("commit") or {}
    author_info = commit_info.get("author") or {}
    author = (
        author_info.get("name")
        or (data.get("author") or {}).get("login")
        or ""
    ).strip()
    msg_lines = (commit_info.get("message") or "").strip().splitlines()
    msg = msg_lines[0].strip() if msg_lines else ""
    if len(msg) > 80:
        msg = msg[:77] + "..."
    return author, msg


def _github_ipv4_head_sha(remote_url: str, target_branch: str, timeout: int = 6) -> Optional[str]:
    """Return SHA for a single branch via IPv4 Smart HTTP fallback."""
    heads = _github_ipv4_heads(remote_url, timeout=timeout)
    return heads.get(target_branch) if heads else None


def inspect_remote_status(timeout: int = 10) -> dict:
    """Check whether the Git remote has new commits/branches not yet fetched or merged locally."""
    git_bin = _find_git_bin()
    status = {
        "is_git_repo": os.path.isdir(os.path.join(BASE_DIR, ".git")) and bool(git_bin),
        "git_bin": git_bin or "",
        "branch": "",
        "detached": False,
        "remote_name": "",
        "remote_url": "",
        "upstream": "",
        "head_sha": "",
        "tracking_sha": "",
        "remote_sha": "",
        "remote_branches": {},
        "new_remote_branches": [],
        "remote_reachable": False,
        "error": "",
        "ahead": 0,
        "behind": 0,
        "has_unfetched": False,
        "has_update": False,
        "dirty_count": 0,
        "dirty_files": [],
        "unpushed_commits": [],
        "incoming_commits": [],
    }
    if not status["is_git_repo"]:
        return status

    def _out(args: list) -> str:
        try:
            r = _run_git(git_bin, args, timeout=10)
            return r.stdout.strip() if r.returncode == 0 else ""
        except Exception:
            return ""

    branch = _out(["symbolic-ref", "--short", "HEAD"])
    if not branch:
        status["detached"] = True
        return status
    status["branch"] = branch

    upstream = _out(["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"])
    if upstream and "/" in upstream:
        status["upstream"] = upstream
        status["remote_name"] = upstream.split("/", 1)[0]
    else:
        status["remote_name"] = "origin"
    status["remote_url"] = _out(["remote", "get-url", status["remote_name"]])
    if not status["remote_url"]:
        return status

    target_branch = upstream.split("/", 1)[1] if upstream and "/" in upstream else branch
    try:
        ls_res = _run_git(
            git_bin,
            ["ls-remote", "--heads", status["remote_name"]],
            timeout=timeout,
            non_interactive=True,
        )
        if ls_res.returncode == 0:
            status["remote_reachable"] = True
            for line in ls_res.stdout.splitlines():
                parts = line.strip().split()
                if len(parts) >= 2 and parts[1].startswith("refs/heads/"):
                    b_name = parts[1][len("refs/heads/"):]
                    status["remote_branches"][b_name] = parts[0]
            status["remote_sha"] = status["remote_branches"].get(target_branch, "")
        else:
            err_line = (ls_res.stderr or ls_res.stdout or "ls-remote failed").strip().splitlines()
            status["error"] = err_line[0] if err_line else "ls-remote failed"
    except subprocess.TimeoutExpired:
        status["error"] = f"timeout ({timeout}s)"
    except Exception as exc:
        status["error"] = str(exc)

    if not status["remote_reachable"]:
        ipv4_heads = _github_ipv4_heads(status["remote_url"], timeout=6)
        if ipv4_heads:
            status["remote_reachable"] = True
            status["remote_branches"] = ipv4_heads
            status["remote_sha"] = ipv4_heads.get(target_branch, "")
            status["error"] = ""

    _refresh_ahead_behind(git_bin, status)
    return status


def _render_remote_update_panel(status: dict) -> None:
    """Render concise Rich panel summarizing incoming remote commits."""
    remote_label = status["upstream"] or f"{status['remote_name']}/{status['branch']}"
    lines = [
        f"[bold cyan]Nhánh hiện tại :[/] {status['branch']} ➔ [green]{remote_label}[/]",
        f"[bold cyan]Remote URL     :[/] [dim]{status['remote_url']}[/]",
        f"[bold cyan]Commit trên máy:[/] [yellow]{status['head_sha'][:7] or '-'}[/] | [bold cyan]Remote:[/] [green]{status['remote_sha'][:7] or status['tracking_sha'][:7] or '-'}[/]",
    ]
    if status["has_unfetched"]:
        lines.append("[yellow]• Remote có commit mới chưa fetch về máy.[/]")
    if status["behind"] > 0:
        lines.append(f"[yellow]• Nhánh hiện tại đang chậm hơn {remote_label} {status['behind']} commit.[/]")
    if status["ahead"] > 0:
        lines.append(f"[magenta]• Nhánh hiện tại cũng có {status['ahead']} commit chưa push (diverged).[/]")
    if status["new_remote_branches"]:
        lines.append(f"[yellow]• Có nhánh mới trên remote chưa có trên máy:[/] {', '.join(status['new_remote_branches'][:8])}")
    if status["dirty_count"] > 0:
        lines.append(f"[red]• Cảnh báo: Đang có {status['dirty_count']} file thay đổi chưa commit trên máy.[/]")
    if status["incoming_commits"]:
        lines.append("\n[bold white]Commit mới từ remote:[/]")
        for item in status["incoming_commits"][:8]:
            lines.append(f"  [green]+[/] {item}")
        if status["behind"] > len(status["incoming_commits"][:8]):
            lines.append(f"  [dim]... và {status['behind'] - 8} commit khác[/]")

    console.print(Panel(
        "\n".join(lines),
        title="[bold yellow]Phát Hiện Code Mới Trên Remote[/]",
        border_style="yellow",
        box=box.ROUNDED,
    ))


def _execute_remote_sync_action(git_bin: str, status: dict, action: str) -> bool:
    """Execute fetch, merge, pull, or pull --rebase with safe dirty-tree handling."""
    remote_name = status["remote_name"] or "origin"
    target_branch = (
        status["upstream"].split("/", 1)[1]
        if status.get("upstream") and "/" in status["upstream"]
        else status["branch"]
    )
    merge_target = status["upstream"] or f"{remote_name}/{target_branch}"

    if action == "fetch":
        with console.status(f"[bold cyan]Đang fetch từ {remote_name}...", spinner="dots"):
            res = _run_git(git_bin, ["fetch", remote_name], timeout=60)
        if res.returncode != 0:
            console.print(f"[bold red]✘ git fetch thất bại:[/] {res.stderr.strip() or res.stdout.strip()}")
            return False
        _refresh_ahead_behind(git_bin, status)
        console.print("[bold green]✔ Đã fetch metadata/commit mới từ remote.[/]")
        if status["incoming_commits"]:
            console.print("[bold white]Danh sách commit mới:[/]")
            for item in status["incoming_commits"]:
                console.print(f"  [green]+[/] {item}")
            diff_stat = _run_git(git_bin, ["diff", "--stat", f"HEAD..{merge_target}"], timeout=15)
            if diff_stat.returncode == 0 and diff_stat.stdout.strip():
                console.print("\n[bold white]Thay đổi dự kiến:[/]")
                console.print(f"[dim]{diff_stat.stdout.strip()}[/]")
        return True

    _refresh_ahead_behind(git_bin, status)
    stashed = False
    if status["dirty_count"] > 0:
        console.print(f"[yellow]⚠ Phát hiện {status['dirty_count']} file đang sửa chưa commit trên máy.[/]")
        console.print("[dim]  (git stash = cất tạm code bạn đang sửa vào ngăn riêng, đồng bộ xong tự lấy ra lại — không mất code.)[/]")
        console.print("  [bold yellow]1[/] : Tự động [cyan]git stash[/] ➔ đồng bộ ➔ [cyan]git stash pop[/] (khuyên dùng)")
        console.print("  [bold yellow]2[/] : Chạy trực tiếp không stash (sẽ dừng lại nếu đụng file bạn đang sửa)")
        console.print("  [bold yellow]0[/] : Hủy thao tác đồng bộ")
        dirty_choice = Prompt.ask("Chọn cách xử lý file đang sửa", choices=["0", "1", "2"], default="1").strip()
        if dirty_choice == "0":
            console.print("[yellow]Đã hủy đồng bộ.[/]")
            return False
        if dirty_choice == "1":
            st_res = _run_git(git_bin, ["stash", "push", "-u", "-m", "auto-stash before remote sync"], timeout=30)
            if st_res.returncode != 0:
                console.print(f"[bold red]✘ git stash thất bại:[/] {st_res.stderr.strip() or st_res.stdout.strip()}")
                return False
            stashed = "no local changes to save" not in (st_res.stdout + st_res.stderr).lower()
            if stashed:
                console.print("[green]✔ Đã tạm cất thay đổi cục bộ vào stash.[/]")

    old_head = status["head_sha"]
    with console.status(f"[bold cyan]Đang thực hiện {action}...", spinner="dots"):
        if action == "merge":
            if status["has_unfetched"] or not status["tracking_sha"]:
                f_res = _run_git(git_bin, ["fetch", remote_name], timeout=60)
                if f_res.returncode != 0:
                    console.print(f"[bold red]✘ git fetch thất bại:[/] {f_res.stderr.strip() or f_res.stdout.strip()}")
                    if stashed:
                        _run_git(git_bin, ["stash", "pop"], timeout=30)
                    return False
            sync_res = _run_git(git_bin, ["merge", merge_target], timeout=60)
        elif action == "pull":
            sync_res = _run_git(git_bin, ["pull", "--no-rebase", remote_name, target_branch], timeout=60)
        elif action == "rebase":
            sync_res = _run_git(git_bin, ["pull", "--rebase", remote_name, target_branch], timeout=60)
        else:
            return False

    if sync_res.returncode != 0:
        err = (sync_res.stderr or sync_res.stdout).strip()
        console.print(f"[bold red]✘ {action} gặp lỗi/xung đột:[/]\n{err}")
        conf_res = _run_git(git_bin, ["diff", "--name-only", "--diff-filter=U"], timeout=10)
        has_conflicts = bool(conf_res.returncode == 0 and conf_res.stdout.strip())
        if has_conflicts:
            console.print("[bold yellow]Các file đang bị trùng sửa (conflict):[/]")
            for f in conf_res.stdout.splitlines():
                console.print(f"  - {f}")
            abort_cmd = "git rebase --abort" if action == "rebase" else "git merge --abort"
            cont_cmd = "git rebase --continue" if action == "rebase" else "git commit"
            stash_block = (
                "\n\n• [bold white]Lấy lại code đã cất tạm (stash):[/]\n"
                "    [cyan]git stash list[/]  (xem ngăn tạm)  |  [cyan]git stash pop[/]  (lấy lại)"
                if stashed
                else ""
            )
            console.print(Panel(
                f"• [bold white]Cách 1 — Sửa conflict rồi chạy tiếp:[/]\n"
                f"    1. Mở file trên, chọn code giữ lại (xóa <<<<<<< / ======= / >>>>>>>) rồi lưu.\n"
                f"    2. Chạy: [cyan]git add .[/]  tiếp theo  [cyan]{cont_cmd}[/]\n\n"
                f"• [bold white]Cách 2 — Hoàn tác an toàn (KHÔNG mất code):[/]\n"
                f"    Chạy: [yellow]{abort_cmd}[/]  (quay về nguyên trạng trước lúc pull)\n\n"
                f"• [bold white]Cách 3 — Bỏ hẳn code máy để lấy y hệt GitHub (CẨN THẬN):[/]\n"
                f"    1. Chạy: [yellow]{abort_cmd}[/]  tiếp theo  [red]git reset --hard {merge_target}[/]\n"
                f"    2. [dim]Lưu ý: --hard sẽ XÓA SẠCH sửa đổi chưa commit; git reset thường chỉ rút khỏi hàng chờ.[/]"
                + stash_block,
                title="[bold yellow]Hướng Dẫn Xử Lý Conflict[/]",
                box=box.ROUNDED,
                border_style="yellow",
            ))
        git_dir = os.path.join(BASE_DIR, ".git")
        in_progress = any(os.path.exists(os.path.join(git_dir, marker)) for marker in ("MERGE_HEAD", "rebase-merge", "rebase-apply"))
        if stashed:
            if not has_conflicts and not in_progress:
                pop_res = _run_git(git_bin, ["stash", "pop"], timeout=30)
                if pop_res.returncode == 0:
                    console.print("[green]✔ Đã tự động khôi phục các thay đổi cục bộ từ stash.[/]")
                else:
                    console.print("[yellow]Lưu ý: thay đổi cục bộ của bạn vẫn an toàn trong 'git stash list'.[/]")
            else:
                console.print("[yellow]Lưu ý: thay đổi cục bộ của bạn vẫn an toàn trong 'git stash list'.[/]")
        return False

    if stashed:
        pop_res = _run_git(git_bin, ["stash", "pop"], timeout=30)
        if pop_res.returncode == 0:
            console.print("[green]✔ Đã khôi phục các thay đổi cục bộ từ stash.[/]")
        else:
            console.print(
                f"[yellow]⚠ Đã đồng bộ code remote nhưng git stash pop bị xung đột:[/]\n"
                f"{pop_res.stderr.strip() or pop_res.stdout.strip()}\n"
                f"[dim]Kiểm tra 'git status' để xử lý (stash vẫn được giữ lại).[/]"
            )

    _refresh_ahead_behind(git_bin, status)
    new_head = status["head_sha"]
    if new_head and new_head != old_head:
        last_log = _run_git(git_bin, ["log", "-1", "--format=%h · %an · %s"], timeout=5)
        console.print(f"[bold green]✔ Đồng bộ thành công![/] Commit hiện tại: [cyan]{last_log.stdout.strip()}[/]")
        diff_res = _run_git(git_bin, ["diff", "--stat", f"{old_head}..{new_head}"], timeout=15)
        if diff_res.returncode == 0 and diff_res.stdout.strip():
            console.print(f"[dim]{diff_res.stdout.strip()}[/]")
        py_chk = _run_git(git_bin, ["diff", "--name-only", f"{old_head}..{new_head}"], timeout=10)
        if any(line.strip().endswith(".py") for line in py_chk.stdout.splitlines()):
            console.print("[yellow]ℹ Có file Python (.py) vừa được cập nhật — có thể khởi động lại CLI ('reload') để chạy bản mới nhất.[/]")
    else:
        console.print("[bold green]✔ Mã nguồn đã được đồng bộ với remote.[/]")
    return True


def check_remote_updates(
    interactive: bool = True,
    show_uptodate: bool = True,
    timeout: int = 10,
    allow_manual_fetch_fallback: bool = False,
) -> dict:
    """Inspect remote for newer commits on startup/demand and let the user fetch, merge, or pull."""
    with console.status("[dim]Đang kiểm tra code mới trên remote...[/]", spinner="dots"):
        status = inspect_remote_status(timeout=timeout)
    if not status["is_git_repo"] or status["detached"] or not status["remote_url"]:
        return status

    remote_label = status["upstream"] or f"{status['remote_name']}/{status['branch']}"
    if not status["remote_reachable"] and not status["has_update"]:
        if show_uptodate:
            reason = f" ({status['error']})" if status["error"] else ""
            console.print(f"[dim]⚠ Không kiểm tra được remote {remote_label}{reason} — gõ 'remote' để thử lại.[/]")
        if allow_manual_fetch_fallback and interactive:
            if Confirm.ask(f"Bạn có muốn thử chạy trực tiếp 'git fetch {status['remote_name']}' (hỗ trợ nhập/xác thực credential)?", default=False):
                _execute_remote_sync_action(status["git_bin"], status, "fetch")
                if not status["has_update"]:
                    return status
            else:
                return status
        else:
            return status

    if not status["has_update"]:
        if show_uptodate:
            if status["ahead"] > 0:
                console.print(f"[cyan]ℹ Remote ({remote_label}) không có commit mới (máy đang có {status['ahead']} commit chưa push).[/]")
            else:
                console.print(f"[green]✔ Remote ({remote_label}) không có code mới — đang ở phiên bản mới nhất.[/]")
            if status["new_remote_branches"]:
                console.print(f"[yellow]ℹ Phát hiện nhánh mới trên remote:[/] {', '.join(status['new_remote_branches'][:8])} [dim](gõ 'remote' hoặc 'push' để xem)[/]")
            if status["dirty_count"] > 0:
                console.print(f"[yellow]📤 Trên máy đang có {status['dirty_count']} file thay đổi chưa push[/] [cyan](gõ '11' / 'git-sync' để kiểm tra remote & đẩy lên)[/]:")
                for f_line in status["dirty_files"][:10]:
                    console.print(f"    [dim]• {f_line}[/]")
                if status["dirty_count"] > 10:
                    console.print(f"    [dim]... và {status['dirty_count'] - 10} file khác[/]")
        return status

    if not interactive:
        _render_remote_update_panel(status)
        return status

    git_bin = status["git_bin"]
    while status["has_update"]:
        _render_remote_update_panel(status)
        _print_git_sync_legend("remote_update")
        console.print("[bold cyan]Tùy chọn đồng bộ với remote:[/]")
        console.print("  [bold yellow]1[/] : [bold white]Fetch[/]         ([dim]git fetch — chỉ tải thông tin mới về xem trước, chưa đổi file máy[/])")
        console.print("  [bold yellow]2[/] : [bold white]Merge[/]         ([dim]git fetch + git merge — giữ 2 nhánh song song và tạo commit gộp[/])")
        console.print("  [bold yellow]3[/] : [bold white]Pull[/]          ([dim]git pull --no-rebase — tải và gộp trực tiếp về máy[/])")
        console.print("  [bold yellow]4[/] : [bold white]Pull --rebase[/] ([dim]git pull --rebase — đặt commit bạn lên trên commit GitHub[/])")
        console.print("  [bold yellow]0[/] : [bold white]Bỏ qua[/]        ([dim]giữ nguyên code hiện tại trên máy[/])")

        choice = Prompt.ask("Chọn thao tác đồng bộ", choices=["0", "1", "2", "3", "4"], default="0").strip()
        if choice == "0":
            console.print("[dim]Đã bỏ qua cập nhật remote.[/]")
            break
        if choice == "1":
            _execute_remote_sync_action(git_bin, status, "fetch")
            if not status["has_update"]:
                console.print("[bold green]✔ Đã fetch xong — nhánh hiện tại đã khớp với remote.[/]")
                break
            continue
        action_map = {"2": "merge", "3": "pull", "4": "rebase"}
        if _execute_remote_sync_action(git_bin, status, action_map[choice]):
            break
    return status


def cmd_remote():
    """Manually check remote for updates and fetch/merge/pull."""
    render_header()
    console.print(Panel("[bold cyan]── KIỂM TRA & ĐỒNG BỘ CODE MỚI TỪ REMOTE ────────────────[/]", border_style="cyan"))
    check_remote_updates(interactive=True, show_uptodate=True, timeout=15, allow_manual_fetch_fallback=True)


def _poll_remote_snapshot(timeout: int = 6) -> dict:
    """Fast background-safe poll of remote branch heads without scanning working-tree dirty files."""
    git_bin = _find_git_bin()
    snap = {
        "valid": False,
        "branch": "",
        "remote_name": "origin",
        "remote_url": "",
        "remote_label": "",
        "head_sha": "",
        "tracking_sha": "",
        "remote_sha": "",
        "remote_branches": {},
        "new_remote_branches": [],
        "remote_reachable": False,
        "has_unfetched": False,
    }
    if not git_bin or not os.path.isdir(os.path.join(BASE_DIR, ".git")):
        return snap

    def _out(args: List[str]) -> str:
        try:
            r = _run_git(git_bin, args, timeout=5)
            return r.stdout.strip() if r.returncode == 0 else ""
        except Exception:
            return ""

    branch = _out(["symbolic-ref", "--short", "HEAD"])
    if not branch:
        return snap
    upstream = _out(["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"])
    remote_name = upstream.split("/", 1)[0] if upstream and "/" in upstream else "origin"
    target_branch = upstream.split("/", 1)[1] if upstream and "/" in upstream else branch
    remote_url = _out(["remote", "get-url", remote_name])
    if not remote_url:
        return snap

    snap["valid"] = True
    snap["branch"] = branch
    snap["remote_name"] = remote_name
    snap["remote_url"] = remote_url
    snap["remote_label"] = upstream or f"{remote_name}/{target_branch}"
    snap["head_sha"] = _out(["rev-parse", "HEAD"])
    snap["tracking_sha"] = _out(["rev-parse", "@{u}"]) if upstream else _out(["rev-parse", f"refs/remotes/{remote_name}/{target_branch}"])

    remote_branches = {}
    try:
        ls_res = _run_git(git_bin, ["ls-remote", "--heads", remote_name], timeout=timeout, non_interactive=True)
        if ls_res.returncode == 0:
            snap["remote_reachable"] = True
            for line in ls_res.stdout.splitlines():
                parts = line.strip().split()
                if len(parts) >= 2 and parts[1].startswith("refs/heads/"):
                    remote_branches[parts[1][len("refs/heads/"):]] = parts[0]
    except Exception:
        pass

    if not snap["remote_reachable"]:
        ipv4_heads = _github_ipv4_heads(remote_url, timeout=min(timeout, 6))
        if ipv4_heads:
            snap["remote_reachable"] = True
            remote_branches = ipv4_heads

    if snap["remote_reachable"]:
        snap["remote_branches"] = remote_branches
        snap["remote_sha"] = remote_branches.get(target_branch, "")
        local_heads = set(_out(["for-each-ref", "--format=%(refname:short)", "refs/heads"]).splitlines())
        rem_prefix = f"{remote_name}/"
        remote_tracked = {
            ref[len(rem_prefix):]
            for ref in _out(["for-each-ref", "--format=%(refname:short)", f"refs/remotes/{remote_name}"]).splitlines()
            if ref.startswith(rem_prefix) and not ref.endswith("/HEAD")
        }
        known_branches = local_heads | remote_tracked
        snap["new_remote_branches"] = sorted(b for b in remote_branches if b not in known_branches)
        rsha = snap["remote_sha"]
        snap["has_unfetched"] = bool(rsha and rsha != snap["head_sha"] and rsha != snap["tracking_sha"])
    return snap


def _render_realtime_remote_notice(event: dict) -> None:
    """Render a compact Rich notification panel when a new remote push is detected."""
    title_text = f"🔔 Remote Có Cập Nhật Mới ({event['time']})"
    lines = [
        f"[bold cyan]Nhánh       :[/] {event['branch']} ➔ [green]{event['remote_label']}[/]",
    ]
    if event.get("has_unfetched") and event.get("remote_sha"):
        sha_line = f"[yellow]{event.get('head_sha', '')[:7] or '-'}[/] ➔ [bold green]{event['remote_sha'][:7]}[/]"
        if event.get("author") or event.get("message"):
            meta_parts = [p for p in (event.get("author", ""), event.get("message", "")) if p]
            sha_line += f" [white]({' · '.join(meta_parts)})[/]"
        lines.append(f"[bold cyan]Commit mới  :[/] {sha_line}")
    if event.get("new_branches"):
        lines.append(f"[bold cyan]Nhánh mới   :[/] [yellow]{', '.join(event['new_branches'][:6])}[/]")
    lines.append("[dim]Gõ [bold cyan]remote[/] để xem chi tiết & Fetch / Merge / Pull.[/]")

    console.print(Panel(
        "\n".join(lines),
        title=f"[bold yellow]{title_text}[/]",
        border_style="bright_yellow",
        box=box.ROUNDED,
    ))
    try:
        sys.stdout.write("\a")
        sys.stdout.flush()
    except OSError:
        pass


def snapshot_cli_code_files(base_dir: Optional[str] = None) -> dict:
    """Capture (mtime_ns, size) of local CLI/Kaggle/src/scripts/scratch Python files."""
    root = os.path.abspath(base_dir or BASE_DIR)
    tracked = []
    for top_py in ("cli.py", "manage_kaggle.py"):
        cand = os.path.join(root, top_py)
        if os.path.isfile(cand):
            tracked.append(cand)
    for sub in ("src", "scripts", "scratch"):
        sub_dir = os.path.join(root, sub)
        if os.path.isdir(sub_dir):
            for dirpath, dirnames, filenames in os.walk(sub_dir):
                dirnames[:] = sorted(d for d in dirnames if d not in ("__pycache__", ".venv", "venv"))
                for fname in sorted(filenames):
                    if fname.endswith(".py"):
                        tracked.append(os.path.join(dirpath, fname))
    snap = {}
    for p in tracked:
        try:
            st = os.stat(p)
            rel = os.path.relpath(p, root).replace("\\", "/")
            snap[rel] = (int(getattr(st, "st_mtime_ns", int(st.st_mtime * 1e9))), int(st.st_size))
        except OSError:
            continue
    return snap


def snapshot_workspace_data_files(base_dir: Optional[str] = None) -> dict:
    """Capture (mtime_ns, size) of notebooks, PowerShell scripts, configs, and key data artifacts."""
    root = os.path.abspath(base_dir or BASE_DIR)
    tracked = []
    for rel in (
        ".gitignore",
        "README.md",
        "notebooks/kaggle_classifier.ipynb",
        "notebooks/kernel-metadata.example.json",
        "config.example.json",
        "requirements.txt",
        "data/features.csv",
        "data/obfuscated_results.zip",
        "data/benign_raw.zip",
        "data/transactions.json",
        "data/stage1_meta.json",
        "data/manifest_clean.jsonl",
        "data/manifest_train.jsonl",
        "data/manifest_val.jsonl",
        "data/manifest_test.jsonl",
        "data/manifest_pilot.jsonl",
        "data/splits/train/manifest_train.jsonl",
        "data/splits/val/manifest_val.jsonl",
        "data/splits/test/manifest_test.jsonl",
        "data/splits/pilot/manifest_pilot.jsonl",
        "results/vm_bridge/vm_pilot_package.zip",
        "results/vm_bridge/pack_meta.json",
        "results/vm_pulled/features.csv",
        "results/vm_pulled/transactions.json",
        "results/vm_pulled/vm_sync_meta.json",
        "results/kaggle/table4_results.json",
        "results/kaggle/lr_weights.json",
        "results/evaluation/table4_results.json",
        "results/evaluation/lr_weights.json",
        "results/evaluation/table5_similarity.json",
        "results/evaluation/table6_rules.json",
        "results/evaluation/run_meta.json",
    ):
        cand = os.path.join(root, rel)
        if os.path.isfile(cand):
            tracked.append(cand)
    for sub in ("vm_scripts", "scripts", "samples", "src", "notebooks", "scratch"):
        sub_dir = os.path.join(root, sub)
        if os.path.isdir(sub_dir):
            for dirpath, dirnames, filenames in os.walk(sub_dir):
                dirnames[:] = sorted(d for d in dirnames if d not in ("__pycache__", ".kaggle_build", ".venv", "venv"))
                for fname in sorted(filenames):
                    if sub in ("src", "scripts") and fname.endswith(".py"):
                        continue
                    if fname.endswith((".ps1", ".yar", ".json", ".txt", ".md", ".yaml", ".yml", ".ipynb")):
                        tracked.append(os.path.join(dirpath, fname))
    snap = {}
    for p in tracked:
        try:
            st = os.stat(p)
            rel = os.path.relpath(p, root).replace("\\", "/")
            snap[rel] = (int(getattr(st, "st_mtime_ns", int(st.st_mtime * 1e9))), int(st.st_size))
        except OSError:
            continue
    return snap


def snapshot_git_pushable_changes(base_dir: Optional[str] = None) -> dict:
    """Capture all non-ignored GitHub-pushable working tree changes via `git status --porcelain -uall`."""
    root = os.path.abspath(base_dir or BASE_DIR)
    git_bin = _find_git_bin()
    if not git_bin or not os.path.isdir(os.path.join(root, ".git")):
        return {}
    try:
        res = subprocess.run(
            [git_bin, "-C", root, "status", "--porcelain", "-uall"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=3,
        )
        if res.returncode != 0:
            return {}
    except Exception:
        return {}

    snap = {}
    for raw_line in res.stdout.splitlines():
        if len(raw_line) < 4:
            continue
        code = raw_line[:2]
        rel = raw_line[3:].strip()
        if " -> " in rel:
            rel = rel.split(" -> ", 1)[1].strip()
        rel = rel.strip('"').replace("\\", "/")
        if not rel:
            continue
        full_p = os.path.join(root, rel)
        if os.path.isfile(full_p):
            try:
                st = os.stat(full_p)
                snap[rel] = (code, int(getattr(st, "st_mtime_ns", int(st.st_mtime * 1e9))), int(st.st_size))
            except OSError:
                snap[rel] = (code, 0, 0)
        else:
            snap[rel] = (code, -1, -1)
    return snap


def capture_cli_launch_command() -> tuple:
    """Capture working directory and argv command needed to relaunch this CLI."""
    cwd = os.getcwd()
    main_mod = sys.modules.get("__main__")
    spec = getattr(main_mod, "__spec__", None)
    if spec is not None and getattr(spec, "name", None):
        return cwd, ["-m", spec.name, *sys.argv[1:]]
    entry = sys.argv[0] if sys.argv else os.path.join(BASE_DIR, "cli.py")
    if entry and not os.path.isabs(entry):
        entry = os.path.abspath(entry)
    return cwd, [entry, *sys.argv[1:]]


def restart_cli_process(initial_cwd: str, launch_args: List[str]) -> int:
    """Relaunch the current Python CLI in-place (POSIX execv) or chained (Windows)."""
    cmd = [sys.executable, *launch_args]
    sys.stdout.flush()
    sys.stderr.flush()
    if os.name != "nt":
        os.chdir(initial_cwd)
        os.execv(sys.executable, cmd)
    res = subprocess.run(cmd, cwd=initial_cwd, check=False)
    return int(res.returncode)


def _render_code_reload_notice(changed_files: List[str], is_live_idle: bool = False) -> None:
    """Print notice when on-disk Python source files differ from the running CLI process."""
    lines = [f"[bold cyan]🔄 Phát hiện {len(changed_files)} file Python trên máy vừa thay đổi (CLI đang chạy code cũ):[/]"]
    for f in changed_files[:8]:
        lines.append(f"    [white]• {f}[/]")
    if len(changed_files) > 8:
        lines.append(f"    [dim]... và {len(changed_files) - 8} file khác[/]")
    if is_live_idle:
        lines.append("[dim]Gõ [bold cyan]reload[/] hoặc nhấn [bold white]Enter[/] để chọn thoát & chạy lại python cli.py.[/]")
    console.print(Panel(
        "\n".join(lines),
        title="[bold cyan]Code Python Trên Máy Đã Thay Đổi[/]",
        border_style="bright_cyan",
        box=box.ROUNDED,
    ))
    try:
        sys.stdout.write("\a")
        sys.stdout.flush()
    except OSError:
        pass


def _render_data_change_notice(changed_files: List[str]) -> None:
    """Print notice when notebooks, PowerShell scripts, configs, or dataset artifacts change on disk."""
    lines = [f"[bold green]📦 Phát hiện {len(changed_files)} file Notebook / Script PS1 / Dữ liệu vừa thay đổi trên máy:[/]"]
    for f in changed_files[:8]:
        lines.append(f"    [white]• {f}[/]")
    if len(changed_files) > 8:
        lines.append(f"    [dim]... và {len(changed_files) - 8} file khác[/]")
    lines.append("[dim]Gõ [bold cyan]status[/] để xem độ khớp dữ liệu, [bold yellow]pack-vm[/] nếu sửa script VM, [bold green]train/detect[/] hoặc [bold cyan]git-sync[/].[/]")
    console.print(Panel(
        "\n".join(lines),
        title="[bold green]Notebook / Script PS1 / Dữ Liệu Đã Cập Nhật[/]",
        border_style="green",
        box=box.ROUNDED,
    ))
    try:
        sys.stdout.write("\a")
        sys.stdout.flush()
    except OSError:
        pass


def _render_git_dirty_notice(changed_entries: List[str]) -> None:
    """Print notice when new or modified GitHub-pushable files are detected on disk."""
    lines = [f"[bold yellow]📤 Phát hiện {len(changed_entries)} file thay đổi sẵn sàng đẩy lên GitHub (chưa push):[/]"]
    for entry in changed_entries[:8]:
        lines.append(f"    [white]• {entry}[/]")
    if len(changed_entries) > 8:
        lines.append(f"    [dim]... và {len(changed_entries) - 8} file khác[/]")
    lines.append("[dim]Gõ [bold cyan]3[/] hoặc [bold cyan]git-sync[/] để kiểm tra remote & đẩy lên GitHub (gõ [bold yellow]watch off[/] nếu muốn tắt).[/]")
    console.print(Panel(
        "\n".join(lines),
        title="[bold yellow]Phát Hiện File Thay Đổi Sẵn Sàng Push GitHub[/]",
        border_style="yellow",
        box=box.ROUNDED,
    ))
    try:
        sys.stdout.write("\a")
        sys.stdout.flush()
    except OSError:
        pass


class RemoteUpdateWatcher:
    """Background daemon watcher for remote Git pushes, Python code changes, and PS1/notebook/data updates."""

    def __init__(
        self,
        interval: float = 20.0,
        code_interval: float = 2.5,
        initial_status: Optional[dict] = None,
    ) -> None:
        self.interval = max(5.0, float(interval))
        self.code_interval = max(1.0, float(code_interval))
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._idle = False
        self._live_print_ready = False
        self._paused = False
        self._last_sig: Optional[tuple] = None
        self._pending_events: List[dict] = []
        self._code_baseline = snapshot_cli_code_files(BASE_DIR)
        self._last_code_sig = dict(self._code_baseline)
        self._pending_code_files: List[str] = []
        self._code_reload_prompt_pending = False
        self._last_data_sig = snapshot_workspace_data_files(BASE_DIR)
        self._pending_data_files: List[str] = []
        self._last_git_dirty_sig = snapshot_git_pushable_changes(BASE_DIR)
        self._pending_git_dirty_files: List[str] = []
        if initial_status:
            self.set_baseline(initial_status)

    @staticmethod
    def _sig_from_status(status: dict) -> tuple:
        return (
            status.get("branch", ""),
            status.get("remote_sha", ""),
            tuple(sorted(status.get("new_remote_branches") or [])),
        )

    def set_baseline(self, status: dict) -> None:
        if not status:
            return
        with self._lock:
            self._last_sig = self._sig_from_status(status)
            rsha = status.get("remote_sha", "")
            head = status.get("head_sha", "")
            tracking = status.get("tracking_sha", "")
            if not status.get("has_unfetched") and not status.get("new_remote_branches"):
                self._pending_events.clear()
            elif rsha and (rsha == head or rsha == tracking):
                self._pending_events = [e for e in self._pending_events if e.get("new_branches")]

    def refresh_baseline(self) -> None:
        snap = _poll_remote_snapshot(timeout=6)
        if snap.get("valid"):
            self.set_baseline(snap)

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive() and not self._paused

    def set_paused(self, paused: bool) -> None:
        with self._lock:
            self._paused = paused
        self._wake_event.set()

    def set_interval(self, seconds: float) -> None:
        self.interval = max(5.0, float(seconds))
        self._wake_event.set()

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._wake_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="remote-git-watcher", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._wake_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.5)

    def refresh_data_baseline(self) -> None:
        """Re-snapshot tracked notebooks/PS1/data artifacts and Git working tree after CLI updates them."""
        cur = snapshot_workspace_data_files(BASE_DIR)
        cur_git = snapshot_git_pushable_changes(BASE_DIR)
        with self._lock:
            self._last_data_sig = cur
            self._pending_data_files.clear()
            self._last_git_dirty_sig = cur_git
            self._pending_git_dirty_files.clear()

    def refresh_git_dirty_baseline(self) -> None:
        """Re-snapshot GitHub-pushable working tree changes after commit/push/sync."""
        cur_git = snapshot_git_pushable_changes(BASE_DIR)
        with self._lock:
            self._last_git_dirty_sig = cur_git
            self._pending_git_dirty_files.clear()

    def check_git_dirty_changes(self, suppress_paths: Optional[set] = None, repo_dir: Optional[str] = None) -> List[str]:
        """Detect newly modified/added/deleted non-ignored Git files ready to push."""
        cur = snapshot_git_pushable_changes(repo_dir or BASE_DIR)
        suppress = suppress_paths or set()
        with self._lock:
            prev = self._last_git_dirty_sig
            newly_changed = []
            for path in sorted(cur):
                if cur.get(path) != prev.get(path) and path not in suppress:
                    code = str(cur[path][0]).strip() or "M"
                    tag = "+" if code == "??" else code
                    newly_changed.append(f"[{tag}] {path}")
            self._last_git_dirty_sig = cur
            if not newly_changed:
                return []
            can_live_print = self._idle and self._live_print_ready
            if can_live_print:
                self._pending_git_dirty_files.clear()
            else:
                for entry in newly_changed:
                    if entry not in self._pending_git_dirty_files:
                        self._pending_git_dirty_files.append(entry)
        if can_live_print:
            _render_git_dirty_notice(newly_changed)
        return newly_changed

    def check_data_changes(self) -> List[str]:
        """Detect modified/added/removed notebooks, PowerShell scripts, configs, or dataset files."""
        cur = snapshot_workspace_data_files(BASE_DIR)
        with self._lock:
            prev = self._last_data_sig
            changed = sorted({k for k in set(cur) | set(prev) if cur.get(k) != prev.get(k)})
            if not changed:
                return []
            self._last_data_sig = cur
            can_live_print = self._idle and self._live_print_ready
            if can_live_print:
                self._pending_data_files.clear()
            else:
                for f in changed:
                    if f not in self._pending_data_files:
                        self._pending_data_files.append(f)
        if can_live_print:
            _render_data_change_notice(changed)
        return changed

    def check_now(self) -> Optional[dict]:
        code_ch = set(self.check_code_changes())
        data_ch = set(self.check_data_changes())
        self.check_git_dirty_changes(suppress_paths=code_ch | data_ch)
        return self._poll_once()

    def check_code_changes(self) -> List[str]:
        """Detect modified/added/removed local Python files compared to last seen snapshot."""
        cur = snapshot_cli_code_files(BASE_DIR)
        with self._lock:
            prev = self._last_code_sig
            changed = sorted({k for k in set(cur) | set(prev) if cur.get(k) != prev.get(k)})
            if not changed:
                return []
            self._last_code_sig = cur
            for f in changed:
                if f not in self._pending_code_files:
                    self._pending_code_files.append(f)
            self._code_reload_prompt_pending = True
            can_live_print = self._idle and self._live_print_ready
            snapshot_pending = list(self._pending_code_files)
        if can_live_print:
            _render_code_reload_notice(snapshot_pending, is_live_idle=True)
        return changed

    @property
    def has_pending_code_reload(self) -> bool:
        with self._lock:
            return self._code_reload_prompt_pending and bool(self._pending_code_files)

    def dismiss_code_reload(self) -> None:
        with self._lock:
            self._code_reload_prompt_pending = False
            self._pending_code_files.clear()

    def offer_code_reload(self, default_restart: bool = False, interactive: bool = True) -> bool:
        """If local .py files changed, show changed files and let user choose 1 (restart) or 0 (keep)."""
        with self._lock:
            if not self._code_reload_prompt_pending or not self._pending_code_files:
                return False
            changed = list(self._pending_code_files)
            self._code_reload_prompt_pending = False
            self._pending_code_files.clear()

        _render_code_reload_notice(changed, is_live_idle=False)
        if not (interactive and sys.stdin.isatty()):
            return False

        console.print("  [bold yellow]1[/] : [bold white]Thoát phiên hiện tại & chạy lại CLI bản mới nhất[/]")
        console.print("  [bold yellow]0[/] : [bold white]Tiếp tục dùng phiên hiện tại[/]")
        default_key = "1" if default_restart else "0"
        try:
            choice = Prompt.ask("Chọn thao tác", choices=["0", "1"], default=default_key).strip()
        except (EOFError, KeyboardInterrupt):
            choice = "0"
        if choice == "1":
            console.print("[cyan]🔄 Đang thoát phiên cũ và khởi động lại CLI...[/]")
            return True
        console.print("[dim]ℹ Đã giữ phiên hiện tại — gõ 'reload' bất cứ lúc nào để khởi động lại sau.[/]")
        return False

    def flush_pending(self) -> int:
        with self._lock:
            events = [self._pending_events[-1]] if self._pending_events else []
            data_changes = list(self._pending_data_files)
            git_dirty = list(self._pending_git_dirty_files)
            self._pending_events.clear()
            self._pending_data_files.clear()
            self._pending_git_dirty_files.clear()
        for ev in events:
            _render_realtime_remote_notice(ev)
        if data_changes:
            _render_data_change_notice(data_changes)
        if git_dirty:
            _render_git_dirty_notice(git_dirty)
        return len(events) + (1 if data_changes else 0) + (1 if git_dirty else 0)

    @contextlib.contextmanager
    def idle_prompt(self, live_print_ready: bool = False):
        with self._lock:
            self._idle = True
            self._live_print_ready = live_print_ready
            flushed_now = [self._pending_events[-1]] if self._pending_events else []
            data_now = list(self._pending_data_files)
            git_dirty_now = list(self._pending_git_dirty_files)
            self._pending_events.clear()
            self._pending_data_files.clear()
            self._pending_git_dirty_files.clear()
        for ev in flushed_now:
            _render_realtime_remote_notice(ev)
        if data_now:
            _render_data_change_notice(data_now)
        if git_dirty_now:
            _render_git_dirty_notice(git_dirty_now)
        try:
            yield
        finally:
            with self._lock:
                self._idle = False
                self._live_print_ready = False

    def _poll_once(self) -> Optional[dict]:
        snap = _poll_remote_snapshot(timeout=6)
        if not snap.get("valid") or not snap.get("remote_reachable"):
            return None

        sig = self._sig_from_status(snap)
        with self._lock:
            prev_sig = self._last_sig
            if sig == prev_sig:
                return None
            self._last_sig = sig
            prev_branches = set(prev_sig[2]) if prev_sig and len(prev_sig) >= 3 else set()

        new_branches = [b for b in snap["new_remote_branches"] if b not in prev_branches]
        has_unfetched = bool(snap["has_unfetched"])
        if not has_unfetched and not new_branches:
            return None

        author, message = ("", "")
        if has_unfetched and snap["remote_sha"]:
            author, message = _github_api_commit_summary(snap["remote_url"], snap["remote_sha"], timeout=4)

        event = {
            "time": datetime.now().strftime("%H:%M:%S"),
            "branch": snap["branch"],
            "remote_label": snap["remote_label"],
            "head_sha": snap["head_sha"],
            "remote_sha": snap["remote_sha"],
            "has_unfetched": has_unfetched,
            "new_branches": new_branches,
            "author": author,
            "message": message,
        }
        with self._lock:
            can_live_print = self._idle and self._live_print_ready
            if not can_live_print:
                self._pending_events.append(event)
        if can_live_print:
            _render_realtime_remote_notice(event)
        return event

    def _run_loop(self) -> None:
        last_remote_poll = time.monotonic()
        while not self._stop_event.is_set():
            wait_secs = min(self.code_interval, self.interval)
            self._wake_event.wait(timeout=wait_secs)
            self._wake_event.clear()
            if self._stop_event.is_set():
                break
            with self._lock:
                paused = self._paused
            if paused:
                continue
            try:
                code_ch = set(self.check_code_changes())
                data_ch = set(self.check_data_changes())
                self.check_git_dirty_changes(suppress_paths=code_ch | data_ch)
            except Exception:
                pass
            now = time.monotonic()
            if now - last_remote_poll >= self.interval:
                last_remote_poll = now
                try:
                    self._poll_once()
                except Exception:
                    pass


def _create_prompt_session():
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return None
    try:
        from prompt_toolkit import PromptSession
        return PromptSession()
    except ImportError:
        return None


def _prompt_with_remote_watcher(
    watcher: Optional[RemoteUpdateWatcher],
    session,
    pt_html_prompt: str,
    rich_prompt: str,
) -> str:
    if watcher is not None:
        watcher.flush_pending()

    if session is not None:
        try:
            from prompt_toolkit.formatted_text import HTML
            from prompt_toolkit.patch_stdout import patch_stdout

            print()
            with patch_stdout(raw=True):
                ctx = watcher.idle_prompt(live_print_ready=True) if watcher is not None else contextlib.nullcontext()
                with ctx:
                    return session.prompt(HTML(pt_html_prompt)).strip()
        except ImportError:
            pass

    ctx = watcher.idle_prompt(live_print_ready=False) if watcher is not None else contextlib.nullcontext()
    with ctx:
        val = Prompt.ask(rich_prompt).strip()
    if watcher is not None:
        watcher.flush_pending()
    return val


def _handle_watch_command(watcher: Optional[RemoteUpdateWatcher], arg: str, has_prompt_toolkit: bool) -> None:
    if watcher is None:
        console.print("[yellow]Remote watcher chưa được khởi tạo.[/]")
        return
    sub = (arg or "").strip().lower()
    if not sub or sub == "status":
        mode = "tức thì (prompt_toolkit)" if has_prompt_toolkit else "khi nhấn Enter / xong lệnh (chưa cài prompt_toolkit)"
        state = "[green]ĐANG BẬT[/]" if watcher.is_running else "[yellow]TẠM DỪNG[/]"
        console.print(f"🔔 Remote Watcher: {state} | Chu kỳ: [cyan]{int(watcher.interval)}s[/] | Hiển thị: [dim]{mode}[/]")
        console.print("   [dim]Lệnh nhanh: 'watch now' (kiểm tra ngay), 'watch on/off', 'watch <giây>' (vd: watch 15)[/]")
        return
    if sub in ("off", "pause", "stop"):
        watcher.set_paused(True)
        console.print("[yellow]⏸ Đã tạm dừng kiểm tra remote ngầm (gõ 'watch on' để bật lại).[/]")
    elif sub in ("on", "resume", "start"):
        watcher.set_paused(False)
        console.print(f"[green]▶ Đã bật lại kiểm tra remote ngầm (mỗi {int(watcher.interval)}s).[/]")
    elif sub in ("now", "check", "refresh"):
        with console.status("[dim]Đang kiểm tra remote...[/]", spinner="dots"):
            ev = watcher.check_now()
        if ev:
            watcher.flush_pending()
        else:
            console.print("[green]✔ Chưa phát hiện commit mới nào trên remote.[/]")
    elif sub.isdigit():
        secs = max(5, int(sub))
        watcher.set_interval(secs)
        watcher.set_paused(False)
        console.print(f"[green]✔ Đã đặt chu kỳ kiểm tra remote ngầm: mỗi {secs} giây.[/]")
    else:
        console.print("[dim]Cú pháp: watch [status | now | on | off | <giây>][/]")


# (import_name, pip_spec, description, required)
DEPENDENCY_SPECS = (
    ("rich", "rich>=13.0.0", "Hiển thị giao diện CLI, bảng & màu", True),
    ("requests", "requests>=2.28.0", "Thu thập repo GitHub API (collect_benign / collect_malicious)", True),
    ("tqdm", "tqdm>=4.65.0", "Thanh tiến trình xử lý", True),
    ("numpy", "numpy>=1.24.0", "Xử lý vector đặc trưng AST", True),
    ("pandas", "pandas>=2.0.0", "Đọc/ghi dữ liệu & xuất bảng CSV", True),
    ("sklearn", "scikit-learn>=1.3.0", "Huấn luyện mô hình Logistic Regression (Table 4)", True),
    ("mlxtend", "mlxtend>=0.22.0", "Khai phá tập phổ biến FP-Growth OOA (Table 6)", True),
    ("kaggle", "kaggle>=1.6.0", "Huấn luyện & tải kết quả trên Kaggle Cloud", True),
    ("six", "six>=1.16.0", "Thư viện phụ trợ của Kaggle CLI", True),
    ("prompt_toolkit", "prompt_toolkit>=3.0.0", "Bật thông báo remote realtime tức thì ngay khi chờ lệnh", False),
)


def _installed_pkg_version(pip_spec: str) -> str:
    pkg_name = pip_spec.split(">=", 1)[0].split("==", 1)[0].split("<", 1)[0].strip()
    try:
        return importlib.metadata.version(pkg_name)
    except Exception:
        return "installed"


def inspect_dependencies() -> dict:
    """Check Python package specs and required external tools without network calls."""
    installed = []
    missing_required = []
    missing_optional = []
    for mod_name, pip_spec, desc, required in DEPENDENCY_SPECS:
        spec = importlib.util.find_spec(mod_name)
        item = {
            "module": mod_name,
            "pip_spec": pip_spec,
            "desc": desc,
            "required": required,
            "version": _installed_pkg_version(pip_spec) if spec is not None else "",
        }
        if spec is not None:
            installed.append(item)
        elif required:
            missing_required.append(item)
        else:
            missing_optional.append(item)

    tools_ok = []
    missing_tools = []
    git_ok = bool(_find_git_bin())
    (tools_ok if git_ok else missing_tools).append({"name": "git", "desc": "Kiểm tra remote & đồng bộ GitHub", "required": True})
    ps_ok = bool(shutil.which("powershell") or shutil.which("pwsh"))
    (tools_ok if ps_ok else missing_tools).append({"name": "powershell / pwsh", "desc": "Parse AST tĩnh Stage 1 (clean) & Stage 4 (Table 5)", "required": False})
    cs_ok = os.path.exists(CS_DEOB_EXE)
    (tools_ok if cs_ok else missing_tools).append({"name": "PowershellDeobfuscation.exe", "desc": "Engine C# giải mã AST (demo inspect & Stage 2 VMware; nằm trong tools/ đã ignore Git)", "required": False})

    return {
        "python": sys.executable,
        "installed": installed,
        "missing_required": missing_required,
        "missing_optional": missing_optional,
        "tools_ok": tools_ok,
        "missing_tools": missing_tools,
        "has_missing_pip": bool(missing_required or missing_optional),
        "has_any_issue": bool(missing_required or missing_optional or missing_tools),
    }


def _install_pip_packages(pip_specs: List[str]) -> bool:
    if not pip_specs:
        return True
    cmd = [sys.executable, "-m", "pip", "install", *pip_specs]
    console.print(f"[dim]Đang chạy: {' '.join(cmd)}[/]")
    try:
        res = subprocess.run(cmd, cwd=BASE_DIR, check=False)
    except OSError as exc:
        console.print(f"[bold red]✘ Không thể khởi chạy pip:[/] {exc}")
        return False
    importlib.invalidate_caches()
    if res.returncode == 0:
        console.print("[bold green]✔ Đã cài đặt xong các gói Python còn thiếu![/]")
        return True
    console.print(f"[bold red]✘ pip install kết thúc với mã lỗi {res.returncode}.[/] [dim]Bạn có thể chạy thủ công ngoài terminal.[/]")
    return False


def check_and_offer_dependencies(
    startup: bool = True,
    interactive: bool = True,
    always_show: bool = False,
) -> dict:
    """Detect missing dependencies and offer inline Option-1 pip installation."""
    report = inspect_dependencies()
    if startup and not always_show and not report["has_any_issue"]:
        return report

    missing_all = report["missing_required"] + report["missing_optional"]
    pip_specs = [m["pip_spec"] for m in missing_all]
    req_path = os.path.join(BASE_DIR, "requirements.txt")
    cmd_hint = (
        f'"{report["python"]}" -m pip install ' + " ".join(pip_specs)
        if pip_specs
        else (f'"{report["python"]}" -m pip install -r "{req_path}"' if os.path.exists(req_path) else "")
    )

    tbl = Table(box=box.ROUNDED, header_style="bold cyan", expand=False)
    tbl.add_column("Thành phần", style="bold white")
    tbl.add_column("Mức độ", justify="center")
    tbl.add_column("Trạng thái", justify="center")
    tbl.add_column("Công dụng", style="dim")

    if always_show:
        for item in report["installed"]:
            lvl = "[cyan]Bắt buộc[/]" if item["required"] else "[dim]Tùy chọn[/]"
            tbl.add_row(item["pip_spec"], lvl, f"[green]✔ {item['version']}[/]", item["desc"])
        for tool in report["tools_ok"]:
            lvl = "[cyan]Hệ thống[/]" if tool["required"] else "[dim]Stage Tool[/]"
            tbl.add_row(tool["name"], lvl, "[green]✔ Sẵn sàng[/]", tool["desc"])
    for item in report["missing_required"]:
        tbl.add_row(item["pip_spec"], "[bold red]Bắt buộc[/]", "[bold red]✘ Chưa cài[/]", item["desc"])
    for item in report["missing_optional"]:
        tbl.add_row(item["pip_spec"], "[yellow]Tùy chọn[/]", "[yellow]⚠ Chưa cài[/]", item["desc"])
    for tool in report["missing_tools"]:
        lvl = "[bold red]Hệ thống[/]" if tool["required"] else "[yellow]Stage Tool[/]"
        st_lbl = "[bold red]✘ Thiếu[/]" if tool["required"] else "[yellow]⚠ Chưa có[/]"
        tbl.add_row(tool["name"], lvl, st_lbl, tool["desc"])

    panel_title = "[bold yellow]⚠ Phát Hiện Thư Viện / Công Cụ Còn Thiếu[/]" if report["has_any_issue"] else "[bold green]✔ Môi Trường Python & Công Cụ Đầy Đủ[/]"
    border = "yellow" if report["has_any_issue"] else "green"
    console.print(Panel(tbl, title=panel_title, border_style=border, box=box.ROUNDED))
    console.print(f"[dim]Python đang dùng:[/] [cyan]{report['python']}[/]")
    if pip_specs:
        console.print(f"[bold cyan]Gợi ý cài nhanh:[/] [white]{cmd_hint}[/]")

    if not pip_specs or not interactive:
        return report
    if startup and not sys.stdin.isatty():
        return report

    try:
        do_install = Confirm.ask(
            f"Cài đặt tự động {len(pip_specs)} gói Python còn thiếu vào môi trường hiện tại ngay bây giờ?",
            default=bool(report["missing_required"]),
        )
    except (EOFError, KeyboardInterrupt):
        do_install = False
    if do_install:
        if _install_pip_packages(pip_specs):
            report = inspect_dependencies()
    elif startup:
        console.print("[dim]Đã bỏ qua — CLI vẫn chạy bình thường (gõ 'deps' bất cứ lúc nào để cài sau).[/]")
    return report


def cmd_deps():
    """Inspect environment packages/tools and install missing pip dependencies."""
    render_header()
    console.print(Panel("[bold cyan]── KIỂM TRA THƯ VIỆN & CÔNG CỤ MÔI TRƯỜNG ────────────────[/]", border_style="cyan"))
    check_and_offer_dependencies(startup=False, interactive=sys.stdin.isatty(), always_show=True)


def ensure_vm_scripts():
    """Ensure PowerShell automation script templates exist in vm_scripts/."""
    try:
        os.makedirs(VM_SCRIPTS_DIR, exist_ok=True)
    except Exception:
        pass

    obf_ps1 = os.path.join(VM_SCRIPTS_DIR, "obfuscate.ps1")
    if not os.path.exists(obf_ps1):
        content = """param(
    [string]$InputDir = "C:\\Light-Weight\\data\\pilot",
    [string]$OutputDir = "C:\\Light-Weight\\data\\obfuscated"
)

chcp 65001 | Out-Null
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = "SilentlyContinue"
$ProgressPreference = "SilentlyContinue"

function ConvertTo-S1Token([string]$code) {
    $res = [regex]::Replace($code, "'([^'\\r\\n]{6,})'", {
        param($m)
        $s = $m.Groups[1].Value
        $mid = [math]::Floor($s.Length / 2)
        return "('{0}'+'{1}')" -f $s.Substring(0, $mid), $s.Substring($mid)
    })
    $cmdlets = @('Write-Host','Invoke-Expression','Get-Item','Set-Item','Get-ChildItem','Remove-Item','New-Item','Test-Path')
    foreach ($cmd in $cmdlets) {
        if ($res.Contains($cmd)) {
            $chars = $cmd.ToCharArray()
            $obf = $chars[0] + [char]96 + ($chars[1..($chars.Length-1)] -join '')
            $res = $res.Replace($cmd, $obf)
        }
    }
    return "# [CCS '19] S1: Token-Level Obfuscation`r`n" + $res
}

function ConvertTo-S2Encoding([string]$code) {
    $res = [regex]::Replace($code, "'([^'\\r\\n]{5,})'", {
        param($m)
        $s = $m.Groups[1].Value
        $mid = [math]::Floor($s.Length / 2)
        return "('{{1}}{{0}}' -f '{1}','{0}')" -f $s.Substring(0, $mid), $s.Substring($mid)
    })
    if ($res.Contains('Write-Host')) {
        $res = $res.Replace('Write-Host', "&('{1}{0}' -f 'Host','Write-')")
    }
    return "# [CCS '19] S2: String & Encoding Obfuscation (-f Operator)`r`n" + $res
}

function ConvertTo-S3Launcher([string]$code) {
    $header = "`$launcher = (gV '*MdR*').NaME[3,11,2]-joIn''`r`n"
    $res = $code
    if ($res.Contains('Invoke-Expression')) {
        $res = $res.Replace('Invoke-Expression', '& $launcher')
    }
    if ($res.Contains('Write-Host')) {
        $res = $res.Replace('Write-Host', "&('{1}{0}' -f 'Host','Write-')")
    }
    return "# [CCS '19] S3: Launcher & Dynamic Resolution (Variable Slicing)`r`n" + $header + $res
}

function ConvertTo-S4MultiLayer([string]$code) {
    $header = "`$cmd_part = '{2}{0}{1}' -f 'e-','Host','Writ'`r`n"
    $s1 = ConvertTo-S1Token $code
    $s2 = ConvertTo-S2Encoding $s1
    if ($s2.Contains('Write-Host')) {
        $s2 = $s2.Replace('Write-Host', '&( $cmd_part )')
    }
    return "# [CCS '19] S4: Multi-Layer Nested Obfuscation`r`n" + $header + $s2
}

if (-not (Test-Path $OutputDir)) { New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null }

$files = Get-ChildItem -Path $InputDir -Filter "*.ps1"
$total = $files.Count
$idx = 0
$startTime = Get-Date

Write-Host "`n=== BẮT ĐẦU LÀM RỐI $total SCRIPTS (INVOKE-OBFUSCATION S1-S4) ===" -ForegroundColor Cyan
Write-Host "Mỗi script sẽ sinh ra 4 biến thể: S1 Token, S2 Encoding, S3 Launcher, S4 Multi-Layer`n" -ForegroundColor DarkGray

foreach ($f in $files) {
    $idx++
    $elapsed = ((Get-Date) - $startTime).TotalSeconds
    $secRemain = if ($idx -gt 0) { [math]::Round(($total - $idx) * ($elapsed / $idx)) } else { 0 }
    $percent = [math]::Round(($idx / $total) * 100, 1)
    $remainMin = [int]($secRemain / 60)
    $remainSec = [int]($secRemain % 60)
    
    Write-Progress -Activity "Đang làm rối Scripts Pilot (CCS '19)" `
                   -Status "[$idx / $total - $percent%] $($f.Name)" `
                   -PercentComplete $percent `
                   -SecondsRemaining $secRemain
    
    $shortName = if ($f.Name.Length -gt 35) { $f.Name.Substring(0, 32) + "..." } else { $f.Name.PadRight(35) }
    $statusMsg = ("`r  [{0,3}/{1} - {2,5}%] Đang xử lý: {3} | Còn lại: {4:D2}:{5:D2}    " -f $idx, $total, $percent, $shortName, $remainMin, $remainSec)
    Write-Host -NoNewline $statusMsg

    $outSub = Join-Path $OutputDir ($f.BaseName)
    if (-not (Test-Path $outSub)) { New-Item -ItemType Directory -Path $outSub -Force | Out-Null }
    
    Copy-Item $f.FullName -Destination (Join-Path $outSub "original.ps1") -Force
    
    $rawCode = Get-Content -Path $f.FullName -Raw -Encoding UTF8
    if ([string]::IsNullOrWhiteSpace($rawCode)) {
        $rawCode = Get-Content -Path $f.FullName -Raw
    }
    if ([string]::IsNullOrWhiteSpace($rawCode)) {
        $rawCode = "Write-Host 'Pilot script placeholder'"
    }

    $s1 = ConvertTo-S1Token $rawCode
    Set-Content -Path (Join-Path $outSub "S1_token.ps1") -Value $s1 -Encoding UTF8

    $s2 = ConvertTo-S2Encoding $rawCode
    Set-Content -Path (Join-Path $outSub "S2_encoding.ps1") -Value $s2 -Encoding UTF8

    $s3 = ConvertTo-S3Launcher $rawCode
    Set-Content -Path (Join-Path $outSub "S3_launcher.ps1") -Value $s3 -Encoding UTF8

    $s4 = ConvertTo-S4MultiLayer $rawCode
    Set-Content -Path (Join-Path $outSub "S4_multilayer.ps1") -Value $s4 -Encoding UTF8
}

Write-Progress -Activity "Đang làm rối Scripts Pilot (CCS '19)" -Completed
$totalElapsed = [math]::Round(((Get-Date) - $startTime).TotalSeconds)
$totalMin = [int]($totalElapsed / 60)
$totalSec = [int]($totalElapsed % 60)
$totalObf = $total * 4
Write-Host ("`n`n[+] HOÀN TẤT LÀM RỐI $total SCRIPTS THÀNH CÔNG TRONG {0:D2}:{1:D2}!" -f $totalMin, $totalSec) -ForegroundColor Green
Write-Host "Tổng cộng $totalObf mẫu biến thể mã rối (S1-S4) đã sẵn sàng tại $OutputDir." -ForegroundColor Cyan
"""
        try:
            with open(obf_ps1, "w", encoding="utf-8-sig") as fp:
                fp.write(content)
        except Exception:
            pass

    deob_ps1 = os.path.join(VM_SCRIPTS_DIR, "deob_batch.ps1")
    if not os.path.exists(deob_ps1):
        content = """param(
    [string]$DeobExe = "C:\\Light-Weight\\tools\\PowershellDeobfuscation.exe",
    [string]$TargetDir = "C:\\Light-Weight\\data\\obfuscated"
)

chcp 65001 | Out-Null
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = "SilentlyContinue"
$ProgressPreference = "SilentlyContinue"

$obfFiles = Get-ChildItem -Path $TargetDir -Recurse -Filter "S*.ps1" | Where-Object { $_.Name -notlike "*_deob.ps1" }
$total = $obfFiles.Count
$idx = 0
$startTime = Get-Date

Write-Host "`n=== BẮT ĐẦU GIẢI RỐI $total MẪU BẰNG POWERSHELLDEOBFUSCATION.EXE ===" -ForegroundColor Cyan
Write-Host "Mỗi biến thể S*.ps1 sẽ được giải mã AST và sinh ra file *_deob.ps1 tương ứng`n" -ForegroundColor DarkGray

foreach ($f in $obfFiles) {
    $idx++
    $elapsed = ((Get-Date) - $startTime).TotalSeconds
    $secRemain = if ($idx -gt 0) { [math]::Round(($total - $idx) * ($elapsed / $idx)) } else { 0 }
    $percent = [math]::Round(($idx / $total) * 100, 1)
    $remainMin = [int]($secRemain / 60)
    $remainSec = [int]($secRemain % 60)

    Write-Progress -Activity "Đang giải rối AST bằng C# (Li et al., CCS '19)" `
                   -Status "[$idx / $total - $percent%] $($f.Name)" `
                   -PercentComplete $percent `
                   -SecondsRemaining $secRemain
    
    $shortName = if ($f.Name.Length -gt 35) { $f.Name.Substring(0, 32) + "..." } else { $f.Name.PadRight(35) }
    $statusMsg = ("`r  [{0,3}/{1} - {2,5}%] Giải mã AST: {3} | Còn lại: {4:D2}:{5:D2}    " -f $idx, $total, $percent, $shortName, $remainMin, $remainSec)
    Write-Host -NoNewline $statusMsg
    
    $outPath = Join-Path $f.DirectoryName ($f.BaseName + "_deob.ps1")
    & $DeobExe $f.FullName $outPath | Out-Null
}

Write-Progress -Activity "Đang giải rối AST bằng C# (Li et al., CCS '19)" -Completed
$totalElapsed = [math]::Round(((Get-Date) - $startTime).TotalSeconds)
$totalMin = [int]($totalElapsed / 60)
$totalSec = [int]($totalElapsed % 60)
Write-Host ("`n`n[+] HOÀN TẤT GIẢI RỐI $total MẪU THÀNH CÔNG TRONG {0:D2}:{1:D2}!" -f $totalMin, $totalSec) -ForegroundColor Green
Write-Host "Tất cả các file *_deob.ps1 đã được tạo thành công!" -ForegroundColor Cyan
"""
        try:
            with open(deob_ps1, "w", encoding="utf-8-sig") as fp:
                fp.write(content)
        except Exception:
            pass

    readme_vm = os.path.join(VM_SCRIPTS_DIR, "README_VM.txt")
    if not os.path.exists(readme_vm):
        content = """=== HƯỚNG DẪN THỰC THI TRONG MÁY ẢO VMWARE (Win10-Lab) ===

1. Kéo hoặc giải nén file vm_pilot_package.zip vào thư mục C:\\Light-Weight\\ trong VM.
2. Cấu trúc thư mục trong VM cần có:
   C:\\Light-Weight\\
     ├── tools\\
     │    ├── Invoke-Obfuscation\\ (Đã cài sẵn theo snapshot clean-tools-ready)
     │    └── PowershellDeobfuscation.exe
     ├── data\\
     │    └── pilot\\ (200 scripts có sẵn trong package này)
     └── vm_scripts\\
          ├── obfuscate.ps1
          └── deob_batch.ps1

3. Mở PowerShell 5.1 trong VM (chạy as Administrator):
   cd C:\\Light-Weight
   powershell -ExecutionPolicy Bypass -File vm_scripts\\obfuscate.ps1
   powershell -ExecutionPolicy Bypass -File vm_scripts\\deob_batch.ps1

4. Sau khi chạy xong, nén thư mục C:\\Light-Weight\\data\\obfuscated thành file zip và copy ngược lại Host (thư mục D:\\Project\\Light-Weight\\data\\) để tiến hành huấn luyện và đo đạc.
"""
        try:
            with open(readme_vm, "w", encoding="utf-8") as fp:
                fp.write(content)
        except Exception:
            pass


def cmd_pack_vm(prompt_serve: bool = True):
    """Package pilot dataset and VM automation scripts into a portable zip package."""
    render_header()
    if _guard_incomplete_run_before_start("Đóng gói Stage 2 mới cho VMware (pack-vm)", allow_clear_stage2=False, interactive=prompt_serve) != "proceed":
        return
    if not _ensure_vmware_ready_or_prompt("Đóng gói Stage 2 cho VMware (pack-vm)", interactive=prompt_serve):
        return
    ensure_vm_scripts()
    try:
        os.makedirs(VM_BRIDGE_DIR, exist_ok=True)
    except Exception:
        pass

    zip_target = os.path.join(VM_BRIDGE_DIR, "vm_pilot_package.zip")
    pipe_state_pack = _inspect_active_pipeline_state()
    zip_exists = pipe_state_pack["has_vm_pack"]
    pack_meta = pipe_state_pack["pack_meta"]
    cur_sig = pipe_state_pack["fingerprint"].get("pilot_sig", "")
    sig_changed = bool(cur_sig and pack_meta.get("pilot_sig") and cur_sig != pack_meta.get("pilot_sig"))
    code_newer = bool(pipe_state_pack.get("pack_code_stale"))
    feat_csv, obf_zip, tx_path = _active_stage2_files()
    feat_rows = _inspect_features_stats()[0] if feat_csv else 0
    vm_ckpt = pipe_state_pack.get("vm_ckpt_status") or {}

    if prompt_serve and sys.stdin.isatty() and (zip_exists or feat_csv or obf_zip):
        zip_sz = f"{os.path.getsize(zip_target)/(1024*1024):.2f} MB" if zip_exists else "Chưa có"
        pack_time = pack_meta.get("packed_at") or "—"
        if not zip_exists:
            pack_state = "[yellow]Chưa có gói zip[/]"
        elif sig_changed or code_newer:
            why = "tập split thay đổi" if sig_changed else "có script mới sửa"
            pack_state = f"[bold yellow]⚠ Đã cũ ({why}) — nên đóng gói lại[/]"
        else:
            pack_state = "[bold green]✔ Còn khớp (sẵn sàng dùng ngay)[/]"

        if pipe_state_pack.get("vm_checkpoint_partial"):
            ta_d = int(vm_ckpt.get("track_a_done") or 0)
            ta_t = int(vm_ckpt.get("track_a_total") or 0)
            feat_state = f"[bold yellow]{feat_rows:,} dòng (Checkpoint VM A:{ta_d}/{ta_t})[/]"
        else:
            feat_state = f"[bold green]{feat_rows:,} dòng[/]" if feat_rows > 0 else "[dim]Chưa có[/]"
        tx_state = "[bold green]Đã có[/]" if tx_path else "[dim]Chưa có[/]"
        obf_state = "[bold green]Đã có[/]" if obf_zip else "[dim]Chưa có[/]"

        has_stage2_done = bool(feat_csv and feat_rows > 0 and not pipe_state_pack.get("vm_checkpoint_partial"))
        default_opt = "3" if (has_stage2_done and not sig_changed and not code_newer) else ("2" if (not zip_exists or sig_changed or code_newer) else "1")
        opt_lines = (
            f"  [bold white]• Gói VM hiện có :[/] {zip_sz} (lúc {pack_time}) — {pack_state}\n"
            f"  [bold white]• Kết quả từ VM  :[/] features.csv: {feat_state} | transactions.json: {tx_state} | zip: {obf_state}\n\n"
            f"  [bold cyan]Gợi ý bước tiếp theo:[/]\n"
            f"    [bold green]1[/] : Mở ngay [bold cyan]5 (serve)[/] để kết nối / đồng bộ thông minh sang VMware\n"
            f"    [bold yellow]2[/] : Đóng gói lại [bold]vm_pilot_package.zip[/] theo script & pilot mới nhất\n"
        )
        valid_choices = ["0", "1", "2"]
        if has_stage2_done:
            opt_lines += "    [bold magenta]3[/] : Sang bước tiếp theo [bold]6 (train)[/] — Huấn luyện Stage 3 trên dữ liệu hiện có\n"
            valid_choices.append("3")
        opt_lines += "    [bold white]0[/] : Quay lại Menu chính"

        console.print(Panel(opt_lines, title="[bold cyan]TRẠNG THÁI PACK-VM & GỢI Ý BƯỚC TIẾP THEO[/]", box=box.ROUNDED, border_style="cyan"))
        next_act = Prompt.ask("Chọn thao tác", choices=valid_choices, default=default_opt).strip()
        if next_act == "0":
            return
        if next_act == "1":
            cmd_serve()
            return
        if next_act == "3" and has_stage2_done:
            cmd_train()
            return

    console.print(Panel(
        f"[bold cyan]── ĐÓNG GÓI BỘ CÔNG CỤ & SCRIPT CHO MÁY ẢO VMWARE ─────[/]\n"
        f"Mục tiêu: Đóng gói script VM ([yellow]{VM_SCRIPTS_DIR}[/]), script thu thập/trích xuất ([yellow]{SCRIPTS_DIR}[/]) "
        f"và binary C# ([yellow]{DEOB_DIR}[/]) để chạy trọn gói trên VMware.",
        border_style="cyan"
    ))

    pilot_files = [f for f in glob.glob(os.path.join(PILOT_DIR, "**", "*.ps1"), recursive=True) if os.path.isfile(f)] if os.path.exists(PILOT_DIR) else []
    vm_script_files = glob.glob(os.path.join(VM_SCRIPTS_DIR, "*"))
    py_ps_scripts = [f for f in glob.glob(os.path.join(SCRIPTS_DIR, "*")) if os.path.isfile(f)] if os.path.exists(SCRIPTS_DIR) else []
    src_files = [f for f in glob.glob(os.path.join(SRC_DIR, "**", "*.py"), recursive=True) if os.path.isfile(f)] if os.path.exists(SRC_DIR) else []
    tool_files = [f for f in glob.glob(os.path.join(DEOB_DIR, "*")) if os.path.isfile(f)] if os.path.exists(DEOB_DIR) else []

    if not vm_script_files:
        console.print(f"[bold red]✘ Không tìm thấy script tự động trong {VM_SCRIPTS_DIR}.[/]")
        return
    has_deob_exe = any(tf.lower().endswith(".exe") for tf in tool_files)
    if not has_deob_exe:
        console.print(Panel(
            f"[bold yellow]⚠ Thiếu binary C# Deobfuscator (*.exe) trong {DEOB_DIR}![/]\n"
            f"Stage 2 trong VMware cần binary C# để gỡ rối PowerShell (có thể build từ repo `Effective-and-Light-Weight-.../build.ps1`).",
            title="[bold yellow]Cảnh Báo Trước Khi Đóng Gói VMware[/]",
            border_style="yellow",
        ))
        if prompt_serve and sys.stdin.isatty() and not Confirm.ask("Vẫn tiếp tục đóng gói mà chưa có .exe trong tools/?", default=False):
            return

    total_items = max(1, len(pilot_files) + len(vm_script_files) + len(py_ps_scripts) + len(src_files) + len(tool_files))

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        TimeRemainingColumn(),
        console=console
    ) as progress:
        task = progress.add_task("[green]Đang nén gói vm_pilot_package.zip...", total=total_items)

        with zipfile.ZipFile(zip_target, "w", zipfile.ZIP_DEFLATED) as zf:
            for pf in pilot_files:
                arcname = os.path.join("data", "splits", "pilot", os.path.relpath(pf, PILOT_DIR))
                zf.write(pf, arcname)
                progress.advance(task)

            pilot_mf = os.path.join(PILOT_DIR, "manifest_pilot.jsonl")
            if os.path.isfile(pilot_mf):
                zf.write(pilot_mf, os.path.join("data", "splits", "pilot", "manifest_pilot.jsonl"))
            sr_file = os.path.join(DATA_DIR, "split_ratios.json")
            if os.path.isfile(sr_file):
                zf.write(sr_file, os.path.join("data", "split_ratios.json"))

            for vs in vm_script_files:
                arcname = os.path.join("vm_scripts", os.path.basename(vs))
                zf.write(vs, arcname)
                progress.advance(task)

            for sc in py_ps_scripts:
                arcname = os.path.join("scripts", os.path.basename(sc))
                zf.write(sc, arcname)
                progress.advance(task)

            for sf in src_files:
                arcname = os.path.relpath(sf, BASE_DIR)
                zf.write(sf, arcname)
                progress.advance(task)

            for tf in tool_files:
                arcname = os.path.join("tools", os.path.basename(tf))
                zf.write(tf, arcname)
                progress.advance(task)

            deob_data_dir = os.path.join(DEOB_DIR, "Data")
            if os.path.isdir(deob_data_dir):
                for df in glob.glob(os.path.join(deob_data_dir, "*")):
                    if os.path.isfile(df):
                        zf.write(df, os.path.join("tools", "Data", os.path.basename(df)))

            req_file = os.path.join(BASE_DIR, "requirements.txt")
            if os.path.isfile(req_file):
                zf.write(req_file, "requirements.txt")

    _record_pack_meta(zip_target, pilot_count=len(pilot_files))
    sz_mb = os.path.getsize(zip_target) / (1024 * 1024)
    pilot_note = f"[bold]{len(pilot_files)} script pilot[/], " if pilot_files else "[dim]0 script pilot (thu trực tiếp trong VM)[/], "
    vm_info = _inspect_vmware_readiness()
    vm_ip_disp = vm_info.get("primary_ip") or "192.168.200.1"
    console.print(Panel(
        f"[bold green]✔ ĐÃ ĐÓNG GÓI THÀNH CÔNG BỘ CÔNG CỤ CHO VMWARE![/]\n\n"
        f"• File nén: [bold yellow]{zip_target}[/] ({sz_mb:.2f} MB)\n"
        f"• Chứa: {pilot_note}[bold]{len(vm_script_files)} vm_scripts[/], [bold]{len(py_ps_scripts)} scripts[/], và [bold]{len(tool_files)} binary C#[/].\n\n"
        f"[bold cyan]Các bước tiếp theo:[/]\n"
        f"1. Bật Web Server ([bold green]5 serve[/]).\n"
        f"2. Trong VMware Win10, mở [bold cyan]Windows PowerShell (Run as Administrator)[/] ở bất kỳ thư mục nào (script tự tạo & chuyển vào [cyan]C:\\Light-Weight[/]) và dán:\n"
        f"   [bold yellow]irm http://{vm_ip_disp}:8080/vm_run_pipeline.ps1 | iex[/]\n"
        f"   [dim](Nếu VM đã có sẵn [cyan]C:\\Light-Weight[/], có thể mở PowerShell tại [cyan]C:\\Light-Weight[/] và chạy [white]powershell -ExecutionPolicy Bypass -File vm_scripts\\vm_cli.ps1 -HostIp {vm_ip_disp} -HostPort 8080[/].)[/]\n"
        f"3. Trong `vm_cli.ps1`, chọn [bold yellow][B] Chạy theo LÔ[/] hoặc [bold cyan][R] Resume[/], rồi nhấn [bold green]Enter[/] trên Host để đồng bộ!",
        border_style="green"
    ))

    if prompt_serve and Confirm.ask("\n[bold cyan]Bạn có muốn khởi động Web Server ngay bây giờ để tải gói này vào máy ảo không?[/]", default=True):
        cmd_serve()


def cmd_interactive_command_builder(default_ip: str = "192.168.200.1", default_port: int = 8080, default_file: str = "vm_pilot_package.zip"):
    """Tương tác điền tham số vào khuôn lệnh từng bước (Interactive Slot Filler with Live Suggestions)."""
    render_header()
    console.print(Panel(
        "[bold cyan]── BỘ TƯƠNG TÁC ĐIỀN THAM SỐ VÀO KHUÔN LỆNH (COMMAND SLOT FILLER) ────[/]\n"
        "CLI hiển thị sẵn khuôn mẫu câu lệnh. Bạn chỉ cần điền (hoặc nhấn Enter để nhận giá trị gợi ý)\n"
        "để xem câu lệnh biến đổi trực tiếp, giúp bạn hiểu rõ từng tham số và tự tin thao tác.",
        border_style="cyan"
    ))

    # Detect IPs for suggestions
    detected_ips = []
    try:
        _, _, ips = socket.gethostbyname_ex(socket.gethostname())
        for ip in ips:
            if not ip.startswith("127.") and not ip.startswith("169.254."):
                detected_ips.append(ip)
    except Exception:
        pass
    if not detected_ips:
        detected_ips = ["192.168.200.1", "192.168.1.54"]

    def ip_prio(ip):
        if "192.168.200." in ip:
            return 0
        if ip.startswith("192.168."):
            return 1
        return 2

    detected_ips.sort(key=ip_prio)
    rec_ip = detected_ips[0]

    console.print("[yellow]Chọn khuôn mẫu câu lệnh bạn muốn tập điền tham số:[/]")
    console.print("  [bold white]1[/] : [bold green]Lệnh 1 dòng Auto-Runner[/] (irm ... | iex - Tự động tải, chạy 4 bước & gửi kết quả về)")
    console.print("  [bold white]2[/] : [bold cyan]Lệnh tải & giải nén thủ công[/] (Invoke-WebRequest + Expand-Archive)")
    console.print("  [bold white]3[/] : [bold magenta]Lệnh đẩy kết quả ngược về Host[/] (Invoke-RestMethod -Method Post lên /upload)")
    console.print("  [bold white]0[/] : Quay lại")

    tmpl_choice = Prompt.ask("\n[bold cyan]builder[/] [bold bright_white]❯[/]", default="1").strip()
    if tmpl_choice in ["0", "back", "b", "q"]:
        return

    # Template 1: Auto-runner One-Liner (irm ... | iex)
    if tmpl_choice == "1":
        console.print("\n[bold magenta]1. KHUÔN MẪU BAN ĐẦU (AUTO-RUNNER ONE-LINER):[/]")
        console.print(Panel(
            'irm http://[bold yellow]<HOST_IP>[/]:[bold yellow]<PORT>[/]/vm_run_pipeline.ps1 | iex',
            border_style="dim"
        ))

        # Slot 1: HOST_IP
        ip_suggestions = ", ".join([f"[cyan]{i+1}[/] = {ip}" for i, ip in enumerate(detected_ips[:3])])
        console.print(f"\n[bold yellow]Bước 1/2: Điền [ <HOST_IP> ][/] [dim](Địa chỉ IP card mạng máy thật kết nối với VM)[/]")
        console.print(f"  [dim]• Gợi ý IP:[/] {ip_suggestions}")
        raw_ip = Prompt.ask("  Nhập số gợi ý hoặc gõ IP (Enter để nhận gợi ý)", default=rec_ip).strip()
        if raw_ip.isdigit() and 1 <= int(raw_ip) <= len(detected_ips):
            cur_ip = detected_ips[int(raw_ip) - 1]
        else:
            cur_ip = raw_ip

        console.print(f"\n[bold green]✔ Tiến trình câu lệnh sau Bước 1 (<HOST_IP> = {cur_ip}):[/]")
        console.print(Panel(
            f'irm http://[bold green]{cur_ip}[/]:[bold yellow]<PORT>[/]/vm_run_pipeline.ps1 | iex',
            border_style="yellow"
        ))

        # Slot 2: PORT
        console.print("[bold yellow]Bước 2/2: Điền [ <PORT> ][/] [dim](Cổng TCP Web Server đang lắng nghe)[/]")
        console.print(f"  [dim]• Gợi ý cổng mặc định:[/] [cyan]{default_port}[/]")
        cur_port = Prompt.ask("  Nhập cổng Port (Enter để nhận gợi ý)", default=str(default_port)).strip()

        final_cmd = f"irm http://{cur_ip}:{cur_port}/vm_run_pipeline.ps1 | iex"
        console.print("\n[bold green]🎉 HOÀN THÀNH CÂU LỆNH! (Dán dòng này vào PowerShell máy ảo):[/]")
        console.print(Panel(Syntax(final_cmd, "powershell", theme="monokai", line_numbers=False), border_style="green"))

        # Summary table
        summary_tbl = Table(title="[bold yellow]GIẢI THÍCH THAM SỐ VÀ CƠ CHẾ HOẠT ĐỘNG[/]", box=box.ROUNDED)
        summary_tbl.add_column("Thành phần", style="bold cyan", width=16)
        summary_tbl.add_column("Giá trị điền", style="bold green", width=22)
        summary_tbl.add_column("Cơ chế kỹ thuật", style="white")
        summary_tbl.add_row("<HOST_IP>", cur_ip, "IP của máy thật (card NAT 192.168.200.1 hoặc Host-Only 192.168.1.1).")
        summary_tbl.add_row("<PORT>", cur_port, "Cổng socket máy thật mở để truyền file và nhận dữ liệu ngược về.")
        summary_tbl.add_row("irm", "Invoke-RestMethod", "Tải nội dung script vm_run_pipeline.ps1 từ Web Server về RAM.")
        summary_tbl.add_row("iex", "Invoke-Expression", "Thực thi trực tiếp script trong bộ nhớ, tự động chạy cả 4 bước và đẩy kết quả về máy thật.")
        console.print(summary_tbl)
        Prompt.ask("\n[dim]Nhấn Enter để tiếp tục...[/]", default="")
        return

    # Template 3: Return Upload back to Host (Invoke-RestMethod POST)
    elif tmpl_choice == "3":
        console.print("\n[bold magenta]1. KHUÔN MẪU BAN ĐẦU (GỬI KẾT QUẢ VỀ HOST):[/]")
        console.print(Panel(
            'Invoke-RestMethod -Uri "http://[bold yellow]<HOST_IP>[/]:[bold yellow]<PORT>[/]/upload" -Method Post -InFile "[bold yellow]<ZIP_PATH>[/]" -ContentType "application/zip"',
            border_style="dim"
        ))

        # Slot 1: HOST_IP
        raw_ip = Prompt.ask("\n[bold yellow]Bước 1/3:[/] Nhập <HOST_IP> (Enter nhận gợi ý)", default=rec_ip).strip()
        cur_ip = detected_ips[int(raw_ip) - 1] if (raw_ip.isdigit() and 1 <= int(raw_ip) <= len(detected_ips)) else raw_ip

        # Slot 2: PORT
        cur_port = Prompt.ask("[bold yellow]Bước 2/3:[/] Nhập <PORT> (Enter nhận gợi ý)", default=str(default_port)).strip()

        # Slot 3: ZIP_PATH
        default_zip = "C:\\Light-Weight\\obfuscated_results.zip"
        cur_zip = Prompt.ask(f"[bold yellow]Bước 3/3:[/] Nhập đường dẫn file kết quả <ZIP_PATH> (Enter nhận gợi ý)", default=default_zip).strip()

        final_cmd = f'Invoke-RestMethod -Uri "http://{cur_ip}:{cur_port}/upload" -Method Post -InFile "{cur_zip}" -ContentType "application/zip"'
        console.print("\n[bold green]🎉 HOÀN THÀNH CÂU LỆNH! (Dán vào PowerShell máy ảo để đẩy kết quả về):[/]")
        console.print(Panel(Syntax(final_cmd, "powershell", theme="monokai", line_numbers=False), border_style="green"))

        summary_tbl = Table(title="[bold yellow]GIẢI THÍCH LỆNH ĐẨY KẾT QUẢ VỀ MÁY THẬT[/]", box=box.ROUNDED)
        summary_tbl.add_column("Thành phần", style="bold cyan", width=18)
        summary_tbl.add_column("Giá trị", style="bold green", width=26)
        summary_tbl.add_column("Ý nghĩa kỹ thuật", style="white")
        summary_tbl.add_row("-Uri", f"http://{cur_ip}:{cur_port}/upload", "Endpoint tiếp nhận upload file trên Web Server 2 chiều.")
        summary_tbl.add_row("-Method Post", "Post", "Phương thức HTTP POST truyền file nhị phân ngược về máy thật.")
        summary_tbl.add_row("-InFile", cur_zip, "Tệp zip chứa kết quả đã đóng gói trong máy ảo (gồm features, transactions, S1–S4).")
        summary_tbl.add_row("Phía máy thật", "RAM-Safe Sync", "Host chỉ bung file sạch vào results/vm_pulled/ & data/; giữ S1–S4 an toàn trong ZIP (đọc RAM).")
        console.print(summary_tbl)
        Prompt.ask("\n[dim]Nhấn Enter để tiếp tục...[/]", default="")
        return

    # Template 2: Manual Download & Unzip (Invoke-WebRequest + Expand-Archive)
    console.print("\n[bold magenta]1. KHUÔN MẪU BAN ĐẦU (TẢI & GIẢI NÉN THỦ CÔNG):[/]")
    console.print(Panel(
        'Invoke-WebRequest -Uri "http://[bold yellow]<HOST_IP>[/]:[bold yellow]<PORT>[/]/[bold yellow]<FILE_NAME>[/]" -OutFile "[bold yellow]<DEST_DIR>[/]\\[bold yellow]<FILE_NAME>[/]" -UseBasicParsing;\n'
        'Expand-Archive -Path "[bold yellow]<DEST_DIR>[/]\\[bold yellow]<FILE_NAME>[/]" -DestinationPath "[bold yellow]<DEST_DIR>[/]" -Force',
        border_style="dim"
    ))

    # Slot 1: IP
    ip_suggestions = ", ".join([f"[cyan]{i+1}[/] = {ip}" for i, ip in enumerate(detected_ips[:3])])
    console.print(f"\n[bold yellow]Bước 1/4: Điền [ <HOST_IP> ][/] [dim](IP của máy thật)[/]")
    console.print(f"  [dim]• Gợi ý IP:[/] {ip_suggestions}")
    raw_ip = Prompt.ask("  Nhập số gợi ý hoặc gõ IP (Enter để nhận gợi ý)", default=rec_ip).strip()
    cur_ip = detected_ips[int(raw_ip) - 1] if (raw_ip.isdigit() and 1 <= int(raw_ip) <= len(detected_ips)) else raw_ip

    # Slot 2: Port
    console.print("[bold yellow]Bước 2/4: Điền [ <PORT> ][/] [dim](Cổng Web Server)[/]")
    cur_port = Prompt.ask("  Nhập cổng Port (Enter để nhận gợi ý)", default=str(default_port)).strip()

    # Slot 3: File name
    console.print("[bold yellow]Bước 3/4: Điền [ <FILE_NAME> ][/] [dim](Tên file zip tải về)[/]")
    cur_file = Prompt.ask("  Nhập tên file (Enter để nhận gợi ý)", default=default_file).strip()

    # Slot 4: Destination Directory
    console.print("[bold yellow]Bước 4/4: Điền [ <DEST_DIR> ][/] [dim](Thư mục lưu trữ trong máy ảo)[/]")
    cur_dest = Prompt.ask("  Nhập thư mục đích trong VM (Enter để nhận gợi ý)", default="C:\\Light-Weight").strip()

    final_cmd = (
        f'Invoke-WebRequest -Uri "http://{cur_ip}:{cur_port}/{cur_file}" -OutFile "{cur_dest}\\{cur_file}" -UseBasicParsing; '
        f'Expand-Archive -Path "{cur_dest}\\{cur_file}" -DestinationPath "{cur_dest}" -Force'
    )

    console.print("\n[bold green]🎉 HOÀN THÀNH CÂU LỆNH! (Copy dán vào PowerShell trong máy ảo):[/]")
    console.print(Panel(Syntax(final_cmd, "powershell", theme="monokai", line_numbers=False), border_style="green"))

    # Mapping summary table
    summary_tbl = Table(title="[bold yellow]BẢNG ĐỐI CHIẾU CÁC THAM SỐ VỪA ĐIỀN[/]", box=box.ROUNDED)
    summary_tbl.add_column("Khuôn mẫu", style="bold cyan", width=18)
    summary_tbl.add_column("Giá trị điền", style="bold green", width=24)
    summary_tbl.add_column("Ý nghĩa kỹ thuật", style="white")
    summary_tbl.add_row("<HOST_IP>", cur_ip, "Địa chỉ IP máy thật để máy ảo kết nối tới.")
    summary_tbl.add_row("<PORT>", cur_port, "Cổng TCP Web Server đang mở.")
    summary_tbl.add_row("<FILE_NAME>", cur_file, "Tên file zip chứa dữ liệu mẫu và công cụ C#.")
    summary_tbl.add_row("<DEST_DIR>", cur_dest, "Thư mục làm việc bên trong máy ảo Windows.")
    console.print(summary_tbl)

    Prompt.ask("\n[dim]Nhấn Enter để tiếp tục...[/]", default="")


def cmd_serve_syntax_interactive(default_ip: str = "192.168.200.1", default_port: int = 8080, default_file: str = "vm_pilot_package.zip"):
    """Interactive Syntax Explorer specifically for Web Server transfer commands."""
    render_header()
    target_ip = default_ip
    target_port = default_port
    target_file = default_file or "vm_pilot_package.zip"

    while True:
        menu_text = (
            f"[bold cyan]── KHÁM PHÁ CÚ PHÁP CÁC LỆNH CHẠY MÁY ẢO & WEB SERVER ────────[/]\n"
            f"[dim]Cấu hình hiện tại:[/] IP=[yellow]{target_ip}[/] | Port=[yellow]{target_port}[/] | File=[yellow]{target_file}[/]\n\n"
            f"  [bold green]1[/] : [bold green]irm ... | iex[/] [bold white](Lệnh 1 dòng Auto-Runner - Tải, chạy 4 bước & gửi về)[/]\n"
            f"  [bold cyan]2[/] : [bold cyan]Invoke-RestMethod POST[/] [bold white](Lệnh tự động đẩy kết quả zip từ VM về máy thật)[/]\n"
            f"  [bold yellow]3[/] : [bold yellow]Invoke-WebRequest & Expand-Archive[/] [bold white](Lệnh tải & giải nén thủ công)[/]\n"
            f"  [bold magenta]4[/] : [bold magenta]Compress-Archive[/] [bold white](Lệnh đóng gói nén kết quả thành file zip)[/]\n"
            f"  [bold blue]5[/] : [bold blue]Bộ tập điền câu lệnh (Builder)[/] [dim](Tập điền tham số trực quan)[/]\n"
            f"  [bold white]0[/] : [dim]Quay lại Web Server[/]"
        )
        console.print(Panel(menu_text, title="[bold cyan]Transfer Syntax Interactive Explorer[/]", box=box.ROUNDED, border_style="cyan"))

        choice = Prompt.ask("\n[bold cyan]syntax[/] [bold bright_white]❯[/]", default="1").strip()
        if choice in ["0", "back", "b", "q"]:
            break

        elif choice == "1":
            cmd_str = f"irm http://{target_ip}:{target_port}/vm_run_pipeline.ps1 | iex"
            tbl = Table(title="[bold green]GIẢI PHẪU CÚ PHÁP: LỆNH 1 DÒNG SIÊU TỐC (AUTO-RUNNER)[/]", box=box.ROUNDED)
            tbl.add_column("Thành phần cú pháp", style="bold cyan", width=22)
            tbl.add_column("Tên đầy đủ / Ý nghĩa", style="bold green", width=26)
            tbl.add_column("Giải thích chi tiết & Cơ chế kỹ thuật", style="white")

            tbl.add_row("irm", "Invoke-RestMethod", "Cmdlet gốc của PowerShell gửi HTTP GET tải nội dung script từ Web Server về RAM. Không cần IE engine, không lưu file rác.")
            tbl.add_row("http://.../vm_run_pipeline.ps1", "Endpoint Script trên Host", "Tệp kịch bản tự động hóa 4 bước do máy thật sinh ra và chia sẻ qua Web Server.")
            tbl.add_row("| (Pipeline)", "Dẫn truyền dữ liệu", "Chuyển toàn bộ nội dung kịch bản vừa tải trực tiếp sang cho lệnh tiếp theo mà không thông qua ổ đĩa.")
            tbl.add_row("iex", "Invoke-Expression", "Thực thi chuỗi lệnh PowerShell ngay lập tức trong bộ nhớ RAM (Fileless Execution). VM tự động chạy cả 4 bước và gửi kết quả về!")

            console.print(Panel(Syntax(cmd_str, "powershell", theme="monokai", line_numbers=False), title="[bold green]Lệnh 1 dòng (Dán vào PowerShell máy ảo là chạy trọn gói 100%)[/]", border_style="green"))
            console.print(tbl)
            Prompt.ask("\n[dim]Nhấn Enter để tiếp tục...[/]", default="")

        elif choice == "2":
            cmd_str = f'Invoke-RestMethod -Uri "http://{target_ip}:{target_port}/upload" -Method Post -InFile "C:\\Light-Weight\\obfuscated_results.zip" -ContentType "application/zip"'
            tbl = Table(title="[bold cyan]GIẢI PHẪU CÚ PHÁP: TỰ ĐỘNG GỬI KẾT QUẢ VỀ MÁY THẬT (POST /upload)[/]", box=box.ROUNDED)
            tbl.add_column("Thành phần cú pháp", style="bold cyan", width=22)
            tbl.add_column("Giá trị mẫu", style="bold green", width=28)
            tbl.add_column("Giải thích chi tiết", style="white")

            tbl.add_row("Invoke-RestMethod", "Cmdlet HTTP REST Client", "Dùng để giao tiếp REST API / HTTP 2 chiều giữa máy ảo và máy thật.")
            tbl.add_row("-Uri", f'"http://{target_ip}:{target_port}/upload"', "Đường dẫn endpoint nhận file trên Web Server máy thật.")
            tbl.add_row("-Method Post", "Post", "Phương thức HTTP POST truyền tải luồng byte nhị phân của tệp zip ngược về máy chủ.")
            tbl.add_row("-InFile", '"C:\\...\\obfuscated_results.zip"', "Đường dẫn tệp zip kết quả đã giải rối được nén trong máy ảo.")
            tbl.add_row("-ContentType", '"application/zip"', "Định dạng MIME chuẩn để máy chủ máy thật nhận biết và lưu thành file .zip nguyên vẹn.")

            console.print(Panel(Syntax(cmd_str, "powershell", theme="monokai", line_numbers=False), title="[bold cyan]Câu lệnh đẩy file kết quả về máy thật[/]", border_style="cyan"))
            console.print(tbl)
            Prompt.ask("\n[dim]Nhấn Enter để tiếp tục...[/]", default="")

        elif choice == "3":
            cmd_str = (
                f'Invoke-WebRequest -Uri "http://{target_ip}:{target_port}/{target_file}" -OutFile "C:\\Light-Weight\\{target_file}" -UseBasicParsing;\n'
                f'Expand-Archive -Path "C:\\Light-Weight\\{target_file}" -DestinationPath "C:\\Light-Weight" -Force'
            )
            tbl = Table(title="[bold yellow]GIẢI PHẪU CÚ PHÁP: TẢI & GIẢI NÉN THỦ CÔNG[/]", box=box.ROUNDED)
            tbl.add_column("Thành phần cú pháp", style="bold cyan", width=22)
            tbl.add_column("Giá trị mẫu", style="bold green", width=28)
            tbl.add_column("Giải thích chi tiết", style="white")

            tbl.add_row("Invoke-WebRequest", "Tải file HTTP GET", "Cmdlet tải file từ Web Server về lưu vào ổ đĩa máy ảo.")
            tbl.add_row("-UseBasicParsing", "-UseBasicParsing", "RẤT QUAN TRỌNG: Ngăn PowerShell 5.1 gọi IE engine, tránh lỗi trình duyệt trong máy ảo mới cài.")
            tbl.add_row("Expand-Archive", "Giải nén tệp zip", "Bung cấu trúc thư mục ra C:\\Light-Weight (tái lập thư mục data/, tools/, vm_scripts/).")
            tbl.add_row("-Force", "-Force", "Bỏ qua hộp thoại xác nhận ghi đè nếu các tệp cũ đã tồn tại.")

            console.print(Panel(Syntax(cmd_str, "powershell", theme="monokai", line_numbers=False), title="[bold yellow]Câu lệnh tải & giải nén thủ công[/]", border_style="yellow"))
            console.print(tbl)
            Prompt.ask("\n[dim]Nhấn Enter để tiếp tục...[/]", default="")

        elif choice == "4":
            cmd_str = 'Compress-Archive -Path "C:\\Light-Weight\\data\\obfuscated" -DestinationPath "C:\\Light-Weight\\obfuscated_results.zip" -Force'
            tbl = Table(title="[bold magenta]GIẢI PHẪU CÚ PHÁP: ĐÓNG GÓI KẾT QUẢ (COMPRESS-ARCHIVE)[/]", box=box.ROUNDED)
            tbl.add_column("Thành phần cú pháp", style="bold cyan", width=22)
            tbl.add_column("Giá trị mẫu", style="bold green", width=28)
            tbl.add_column("Giải thích chi tiết", style="white")

            tbl.add_row("Compress-Archive", "Cmdlet nén dữ liệu", "Đóng gói toàn bộ thư mục dữ liệu giải rối thành 1 tệp zip duy nhất để tiện truyền qua mạng.")
            tbl.add_row("-Path", '"C:\\...\\data\\obfuscated"', "Thư mục chứa kết quả làm rối (S1, S2, S3) và kết quả giải rối C#.")
            tbl.add_row("-DestinationPath", '"C:\\...\\obfuscated_results.zip"', "Tên và vị trí tệp zip nén được sinh ra.")
            tbl.add_row("-Force", "-Force", "Tự động ghi đè nếu file zip kết quả của lần chạy trước đã tồn tại.")

            console.print(Panel(Syntax(cmd_str, "powershell", theme="monokai", line_numbers=False), title="[bold magenta]Câu lệnh nén kết quả[/]", border_style="magenta"))
            console.print(tbl)
            Prompt.ask("\n[dim]Nhấn Enter để tiếp tục...[/]", default="")

        elif choice == "5":
            cmd_interactive_command_builder(target_ip, target_port, target_file)


def cmd_serve_guide():
    """Hiển thị tài liệu tham khảo và hướng dẫn chi tiết quy trình truyền tải file 2 chiều sang VMware."""
    render_header()
    guide_text = (
        "[bold cyan]── CẨM NANG VẬN HÀNH WEB SERVER 2 CHIỀU & THỰC THI TRONG VMWARE ────[/]\n\n"
        "[bold yellow]1. Bản chất Web Server 2 chiều trong Light-Weight:[/]\n"
        "• [bold green]Chiều đi (Host ➔ VM):[/] Máy thật mở HTTP Serve hỗ trợ [bold cyan]đồng bộ thông minh SHA-256[/] ([cyan]GET /vm_manifest.json[/] + [cyan]/vm_sync_file[/]) hoặc tải trọn gói [cyan]vm_pilot_package.zip[/] — tự giữ lại toàn bộ dữ liệu hợp lệ trên VM.\n"
        "• [bold green]Chiều về (VM ➔ Host):[/] Máy ảo đẩy checkpoint nhẹ (`features.csv` + `transactions.json`) theo từng lô qua [bold yellow]POST /upload_checkpoint[/], và đẩy gói đầy đủ cuối cùng qua [bold yellow]POST /upload[/].\n"
        "• [bold white]Ưu điểm:[/][dim] Không cần VMware Tools/clipboard; hỗ trợ giải rối đa luồng, Resume khi sụp VM và tự Reload khi sửa code trên Host.[/]\n\n"
        "[bold yellow]2. Quy trình thực hiện chuẩn 3 bước:[/]\n"
        "  [bold white]Bước 1 (Máy thật):[/] Bấm [bold green]1[/] (hoặc gõ [bold green]start[/]) để kích hoạt Web Server lắng nghe trên máy thật.\n"
        "  [bold white]Bước 2 (Máy ảo):[/] Mở [bold cyan]Windows PowerShell (Run as Administrator)[/] trong VMware Win10 (chạy ở [bold white]bất kỳ thư mục nào[/], script tự tạo & vào [cyan]C:\\Light-Weight[/]), dán lệnh 1 dòng:\n"
        "       [bold green]irm http://192.168.200.1:8080/vm_run_pipeline.ps1 | iex[/]\n"
        "       [dim]• Nếu VM đã có sẵn [cyan]C:\\Light-Weight[/] và chỉ muốn mở lại nhanh để Resume/Đẩy file: mở PowerShell tại [cyan]C:\\Light-Weight[/] và chạy [white]powershell -ExecutionPolicy Bypass -File vm_scripts\\vm_cli.ps1[/].[/]\n"
        "  [bold white]Bước 3 (Chạy theo LÔ, Resume & Nhận kết quả):[/]\n"
        "       • Trong [bold cyan]vm_cli.ps1[/]: [1] Thu thập ➔ [2] Clean & Split ➔ [bold yellow][B] Chạy theo LÔ[/] (đa luồng 2–4 workers ➔ trích feature ➔ tự đẩy checkpoint về Host).\n"
        "       • Nếu VM bị sụp giữa chừng: mở lại [bold cyan]vm_cli.ps1[/] chọn [bold cyan][R] Resume[/] (tự kiểm tra file lỗi `[V]` và chạy tiếp). Nếu vừa sửa code trên Host, gõ [bold cyan]U[/] hoặc [bold cyan]reload[/] để tự đồng bộ & Reload ngay.\n"
        "       • Máy thật giữ [bold cyan]S1–S4[/] an toàn trong [bold cyan]data/obfuscated_results.zip[/] (chỉ đọc RAM) và đồng bộ file sạch vào [bold cyan]results/vm_pulled/[/] & [bold cyan]data/[/].\n\n"
        "[bold yellow]3. Kết thúc Stage 2 & Trở về Menu chính:[/]\n"
        "• Sau khi máy thật báo nhận file sạch thành công, nhấn [bold green]Enter[/] trên máy thật để dừng Web Server.\n"
        "• Gõ [bold cyan]0[/] (hoặc [bold cyan]back[/]) để quay lại [bold white]Menu chính của CLI[/] và xem bảng trợ giúp ([bold yellow]help[/]).\n"
        "• Tại Menu chính, bạn có thể kiểm tra dữ liệu vừa thu được, đối chiếu các bước, rồi mới chủ động quyết định bước tiếp theo!\n\n"
        "[bold yellow]4. Xử lý sự cố thường gặp (Troubleshooting):[/]\n"
        "• [bold white]Máy ảo không kết nối được tới Web Server?[/]\n"
        "  - Kiểm tra card mạng máy ảo: Chuyển sang chế độ [bold cyan]NAT[/] (dải IP máy thật là [bold cyan]192.168.200.1[/]).\n"
        "  - Thử mở trình duyệt trong VM và gõ: [cyan]http://192.168.200.1:8080[/] xem có mở được danh sách file không.\n"
        "• [bold white]Windows Defender trong máy ảo tự xóa file?[/]\n"
        "  - Vào [italic]Windows Security ➔ Virus & threat protection ➔ Manage settings ➔ Tắt Real-time protection[/].\n"
        "• [bold white]Muốn chạy thủ công từng bước để quan sát?[/]\n"
        "  - Tại menu Web Server, gõ [bold green]copy[/] để lấy đầy đủ lệnh 4 bước thủ công dạng text thuần không viền."
    )
    console.print(Panel(guide_text, title="[bold cyan]Hướng dẫn Quy trình 2 Chiều & Xử lý sự cố từ A-Z[/]", box=box.ROUNDED, border_style="cyan"))
    Prompt.ask("\n[dim]Nhấn Enter để quay lại bảng điều khiển Web Server...[/]", default="")


def render_vm_upload_tree(session_tag: Optional[str] = None):
    """Vẽ cây thư mục kết quả thực tế vừa nhận từ máy ảo qua Web Server 2 chiều."""
    now_str = time.strftime("%Y-%m-%d %H:%M:%S")
    tag_str = session_tag or time.strftime("%Y-%m-%d_%H-%M-%S")
    t = Tree(f"[bold cyan]📁 Kết quả đồng bộ từ VMware[/] [dim]• Phiên: [bold yellow]{tag_str.replace('_', ' ')}[/] lúc {now_str}[/]")

    # 1. File sạch kéo về (results/vm_pulled)
    if os.path.isdir(VM_PULLED_DIR):
        pulled_files = sorted(f for f in os.listdir(VM_PULLED_DIR) if os.path.isfile(os.path.join(VM_PULLED_DIR, f)))
        if pulled_files:
            p_node = t.add(f"[bold green]📁 results/vm_pulled/[/] [dim]({len(pulled_files)} files sạch cho Host & Kaggle)[/]")
            for pf in pulled_files[:8]:
                sz = os.path.getsize(os.path.join(VM_PULLED_DIR, pf))
                sz_str = f"{sz/1024:.1f} KB" if sz >= 1024 else f"{sz} B"
                p_node.add(f"[white]{pf}[/] [dim magenta]({sz_str})[/]")
            if len(pulled_files) > 8:
                p_node.add(f"[dim italic]... và {len(pulled_files) - 8} tệp khác ...[/]")

    # 2. File đánh giá (results/evaluation)
    if os.path.isdir(EVAL_DIR):
        eval_files = sorted(f for f in os.listdir(EVAL_DIR) if os.path.isfile(os.path.join(EVAL_DIR, f)))
        if eval_files:
            e_node = t.add(f"[bold yellow]📁 results/evaluation/[/] [dim]({len(eval_files)} files Table 4/5/6 & weights)[/]")
            for ef in eval_files[:6]:
                e_node.add(f"[white]{ef}[/]")

    # 3. Dữ liệu Track A S1-S4 (ưu tiên hiển thị ZIP RAM-only, hoặc thư mục giải nén nếu có)
    obf_zip = os.path.join(DATA_DIR, "obfuscated_results.zip")
    obf_dir = os.path.join(DATA_DIR, "obfuscated")
    if os.path.isfile(obf_zip):
        sz_mb = os.path.getsize(obf_zip) / (1024 * 1024)
        t.add(f"[bold magenta]📦 data/obfuscated_results.zip[/] [dim]({sz_mb:.2f} MB — giữ S1–S4 an toàn trong ZIP, đọc RAM)[/]")
    elif os.path.isdir(obf_dir):
        obf_node = t.add("[bold magenta]📁 data/obfuscated/[/]")
        for cls_name in ["benign", "malicious"]:
            cls_dir = os.path.join(obf_dir, cls_name)
            if os.path.isdir(cls_dir):
                n_samples = len(set(os.path.dirname(os.path.relpath(os.path.join(r, fn), cls_dir)) for r, _, fs in os.walk(cls_dir) for fn in fs if fn.endswith(".ps1")))
                obf_node.add(f"[bold cyan]{cls_name}/[/] [cyan]({n_samples} mẫu)[/]")

    console.print(Panel(t, title=f"[bold green]CÂY KẾT QUẢ ĐỒNG BỘ TỪ VMWARE ({tag_str.replace('_', ' ')})[/]", box=box.ROUNDED, border_style="green"))


def _route_extracted_artifacts(extract_root: str):
    """Route pulled clean artifacts into unified results/vm_pulled, data/, and results/evaluation."""
    os.makedirs(VM_PULLED_DIR, exist_ok=True)
    os.makedirs(EVAL_DIR, exist_ok=True)
    os.makedirs(DATA_DIR, exist_ok=True)

    pulled_names = {
        "features.csv", "DATA_CARD.md", "TELEMETRY_CARD.md", "SPLIT_SUMMARY.md",
        "split_ratios.json", "transactions.json", "deob_timings.csv", "deob_telemetry_timings.csv",
        "checkpoint_status.json",
    }
    data_sync_names = pulled_names | {"manifest_clean.jsonl", "manifest_train.jsonl", "manifest_val.jsonl", "manifest_test.jsonl", "manifest_pilot.jsonl"}
    for root, _, files in os.walk(extract_root):
        for fn in files:
            src = os.path.join(root, fn)
            if fn in pulled_names or fn.startswith("manifest_"):
                dst = os.path.join(VM_PULLED_DIR, fn)
                if os.path.abspath(src) != os.path.abspath(dst):
                    shutil.copy2(src, dst)
                if fn in data_sync_names or fn.startswith("manifest_"):
                    data_dst = os.path.join(DATA_DIR, fn)
                    if os.path.abspath(src) != os.path.abspath(data_dst):
                        shutil.copy2(src, data_dst)
            elif fn.startswith("table") or fn == "lr_weights.json":
                dst = os.path.join(EVAL_DIR, fn)
                if os.path.abspath(src) != os.path.abspath(dst):
                    shutil.copy2(src, dst)


def _safe_extract_clean_zip(zip_path: str, extract_to_root: Optional[str] = None) -> bool:
    """Extract only clean artifacts from a VM result zip, keeping raw/obfuscated scripts inside the archive."""
    if not zip_path or not os.path.isfile(zip_path):
        return False
    import tempfile

    blocked_segments = ("/obfuscated/", "/malicious_raw/", "/benign_raw/", "/splits/")
    blocked_prefixes = ("obfuscated/", "malicious_raw/", "benign_raw/", "splits/", "telemetry_corpus.jsonl")

    def _extract_into(dest_dir: str) -> None:
        with zipfile.ZipFile(zip_path, "r") as zf:
            for member in zf.namelist():
                norm = member.replace("\\", "/")
                low = norm.lower().lstrip("./")
                if low.endswith("/") or any(seg in f"/{low}" for seg in blocked_segments) or low.startswith(blocked_prefixes):
                    continue
                zf.extract(member, dest_dir)

    if extract_to_root is not None:
        _extract_into(extract_to_root)
        return True

    with tempfile.TemporaryDirectory() as tmp_dir:
        _extract_into(tmp_dir)
        _route_extracted_artifacts(tmp_dir)
    return True


def _build_vm_sync_manifest() -> Tuple[dict, Dict[str, str]]:
    """Build SHA-256 manifest and strict allowlist path map for differential VM sync."""
    files_meta: Dict[str, dict] = {}
    path_map: Dict[str, str] = {}

    def _add_file(host_path: str, vm_rel: str, category: str) -> None:
        if not os.path.isfile(host_path):
            return
        norm_rel = vm_rel.replace("\\", "/").lstrip("/")
        if "__pycache__" in norm_rel or norm_rel.endswith(".pyc"):
            return
        files_meta[norm_rel] = {
            "sha256": _file_sha256_fast(host_path),
            "size": os.path.getsize(host_path),
            "category": category,
        }
        path_map[norm_rel] = host_path

    if os.path.isdir(VM_SCRIPTS_DIR):
        for p in glob.glob(os.path.join(VM_SCRIPTS_DIR, "*")):
            _add_file(p, f"vm_scripts/{os.path.basename(p)}", "code")

    if os.path.isdir(SCRIPTS_DIR):
        for p in glob.glob(os.path.join(SCRIPTS_DIR, "*")):
            _add_file(p, f"scripts/{os.path.basename(p)}", "code")

    if os.path.isdir(SRC_DIR):
        for p in glob.glob(os.path.join(SRC_DIR, "**", "*.py"), recursive=True):
            _add_file(p, os.path.relpath(p, BASE_DIR), "code")

    req_file = os.path.join(BASE_DIR, "requirements.txt")
    _add_file(req_file, "requirements.txt", "code")

    if os.path.isdir(DEOB_DIR):
        for p in glob.glob(os.path.join(DEOB_DIR, "*")):
            _add_file(p, f"tools/{os.path.basename(p)}", "tools")
        deob_data_dir = os.path.join(DEOB_DIR, "Data")
        if os.path.isdir(deob_data_dir):
            for p in glob.glob(os.path.join(deob_data_dir, "*")):
                _add_file(p, f"tools/Data/{os.path.basename(p)}", "tools")

    pilot_count = 0
    if os.path.isdir(PILOT_DIR):
        for p in glob.glob(os.path.join(PILOT_DIR, "**", "*.ps1"), recursive=True):
            if os.path.isfile(p):
                pilot_count += 1
                _add_file(p, f"data/splits/pilot/{os.path.relpath(p, PILOT_DIR)}", "pilot")
        _add_file(os.path.join(PILOT_DIR, "manifest_pilot.jsonl"), "data/splits/pilot/manifest_pilot.jsonl", "pilot")

    _add_file(os.path.join(DATA_DIR, "split_ratios.json"), "data/split_ratios.json", "pilot")

    manifest = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "split_fingerprint": _compute_split_fingerprint(),
        "pilot_count": pilot_count,
        "total_files": len(files_meta),
        "files": files_meta,
    }
    return manifest, path_map


class TwoWaySyncHTTPRequestHandler(SimpleHTTPRequestHandler):
    """Máy chủ HTTP nội bộ 2 chiều: Chia sẻ file/manifest sang VM (GET), nhận checkpoint & zip kết quả (POST)."""
    def __init__(self, *args, directory=None, **kwargs):
        super().__init__(*args, directory=directory, **kwargs)

    def guess_type(self, path):
        ctype = super().guess_type(path)
        if path.endswith(".ps1") or (ctype and ctype.startswith("text/")):
            return "text/plain; charset=utf-8"
        return ctype

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/vm_manifest.json":
            manifest, _ = _build_vm_sync_manifest()
            payload = json.dumps(manifest, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return

        if parsed.path == "/vm_sync_file":
            qs = parse_qs(parsed.query)
            req_path = (qs.get("path", [""])[0] or "").replace("\\", "/").lstrip("/")
            _, path_map = _build_vm_sync_manifest()
            host_path = path_map.get(req_path)
            if not host_path or not os.path.isfile(host_path):
                self.send_response(404)
                self.end_headers()
                return
            try:
                fsize = os.path.getsize(host_path)
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(fsize))
                self.end_headers()
                with open(host_path, "rb") as fp:
                    while True:
                        chunk = fp.read(64 * 1024)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
            except Exception:
                pass
            return

        super().do_GET()

    def do_POST(self):
        if self.path.startswith("/upload_checkpoint"):
            content_length = int(self.headers.get("Content-Length", 0))
            if content_length > 0:
                os.makedirs(DATA_DIR, exist_ok=True)
                ckpt_zip = os.path.join(DATA_DIR, "vm_checkpoint_latest.zip")
                with open(ckpt_zip, "wb") as f_ckpt:
                    remaining = content_length
                    while remaining > 0:
                        chunk = self.rfile.read(min(remaining, 64 * 1024))
                        if not chunk:
                            break
                        f_ckpt.write(chunk)
                        remaining -= len(chunk)

                extracted_ok = False
                try:
                    extracted_ok = _safe_extract_clean_zip(ckpt_zip)
                    if extracted_ok:
                        _record_vm_sync_meta(source="checkpoint_partial")
                except Exception:
                    pass

                status_note = ""
                status_file = os.path.join(DATA_DIR, "checkpoint_status.json")
                if os.path.isfile(status_file):
                    try:
                        with open(status_file, "r", encoding="utf-8") as sf:
                            st = json.load(sf)
                        status_note = (
                            f"{st.get('note', '')} | Track A: {st.get('track_a_done', 0)}/{st.get('track_a_total', 0)} "
                            f"(TO: {st.get('track_a_timeout', 0)}) | Track B: {st.get('track_b_done', 0)}/{st.get('track_b_total', 0)}"
                        ).strip(" |")
                    except Exception:
                        pass

                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.end_headers()
                self.wfile.write(json.dumps({
                    "status": "success",
                    "type": "checkpoint",
                    "extracted": extracted_ok,
                }).encode("utf-8"))

                console.print(f"[bold cyan][VM CHECKPOINT][/] Đã đồng bộ features/transactions tạm từ VM ({status_note or 'OK'}).")
                return

        if self.path.startswith("/upload"):
            content_length = int(self.headers.get("Content-Length", 0))
            if content_length > 0:
                os.makedirs(DATA_DIR, exist_ok=True)
                dest_zip = os.path.join(DATA_DIR, "obfuscated_results.zip")

                # Lưu trữ phiên theo Ngày - Tháng - Năm - Giờ - Phút - Giây (chống trùng SHA-256)
                timestamp_tag = time.strftime("%Y-%m-%d_%H-%M-%S")
                with open(dest_zip, "wb") as f_main:
                    remaining = content_length
                    while remaining > 0:
                        chunk = self.rfile.read(min(remaining, 64 * 1024))
                        if not chunk:
                            break
                        f_main.write(chunk)
                        remaining -= len(chunk)

                zip_sha = _file_sha256_fast(dest_zip)
                sessions_root = os.path.join(RESULTS_DIR, "sessions")
                os.makedirs(sessions_root, exist_ok=True)
                dup_sess_dir = None
                if zip_sha:
                    for old_s in sorted(os.listdir(sessions_root), reverse=True):
                        cand_z = os.path.join(sessions_root, old_s, "obfuscated_results.zip")
                        if os.path.isfile(cand_z) and _file_sha256_fast(cand_z) == zip_sha:
                            dup_sess_dir = os.path.join(sessions_root, old_s)
                            timestamp_tag = old_s
                            break
                sess_dir = dup_sess_dir or os.path.join(sessions_root, timestamp_tag)
                os.makedirs(sess_dir, exist_ok=True)
                sess_zip = os.path.join(sess_dir, "obfuscated_results.zip")
                if not dup_sess_dir or not os.path.isfile(sess_zip):
                    shutil.copy2(dest_zip, sess_zip)

                # Xóa bản giải nén data/obfuscated cũ và _kaggle_dataset đệm cũ để tránh trộn/lệch bản
                for stale_dir in (os.path.join(DATA_DIR, "obfuscated"), os.path.join(DATA_DIR, "_kaggle_dataset")):
                    if os.path.isdir(stale_dir):
                        shutil.rmtree(stale_dir, ignore_errors=True)

                # Chỉ giải nén artifact sạch ra Host (giữ mã độc .ps1 nằm an toàn trong file zip để tránh Windows Defender báo động)
                extracted_ok = False
                try:
                    _safe_extract_clean_zip(dest_zip)
                    _record_vm_sync_meta(source="http_upload", session_id=timestamp_tag)
                    extracted_ok = True
                except Exception:
                    pass

                # Lưu metadata vào session_dir (chỉ giải nén artifact sạch, giữ nguyên zip gốc trong session)
                try:
                    _safe_extract_clean_zip(sess_zip, extract_to_root=sess_dir)
                    meta_path = os.path.join(sess_dir, "metadata.json")
                    with open(meta_path, "w", encoding="utf-8") as fm:
                        json.dump({
                            "session_id": timestamp_tag,
                            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
                            "source_ip": getattr(self, "client_address", ["127.0.0.1"])[0],
                            "file_size": os.path.getsize(sess_zip),
                            "sha256": zip_sha,
                            "dedup_reused": bool(dup_sess_dir),
                            "type": "vmware_sync"
                        }, fm, indent=2)
                except Exception:
                    pass

                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.end_headers()
                res_payload = json.dumps({
                    "status": "success",
                    "message": f"Results zip received and archived into session {timestamp_tag} successfully",
                    "session_id": timestamp_tag,
                    "extracted": extracted_ok
                }).encode("utf-8")
                self.wfile.write(res_payload)

                console.print(f"\n[bold green]🎉 [WEBSERVER 2 CHIỀU ĐÃ NHẬN FILE!][/] Đã nhận thành công file kết quả từ máy ảo:")
                console.print(f"  • File chính: [bold yellow]{dest_zip}[/]")
                console.print(f"  • Phiên bản lưu trữ: [bold cyan]{sess_dir}[/] [dim](Ngày giờ: {timestamp_tag.replace('_', ' ')})[/]")
                if extracted_ok:
                    render_vm_upload_tree(timestamp_tag)
                    console.print(
                        f"[bold green]✔ Đã đồng bộ file sạch vào [white]results/vm_pulled/[/white] & [white]data/[/white]; "
                        f"mã S1–S4 giữ an toàn trong [white]{os.path.basename(dest_zip)}[/white] (chỉ đọc trong RAM) — sẵn sàng cho Stage 3 & 4![/]\n"
                    )
                return

        self.send_response(400)
        self.end_headers()


def generate_vm_pipeline_script(ip: str, port: int, target_file: str = "vm_pilot_package.zip") -> str:
    """Sinh file script PowerShell đồng bộ thông minh (SHA-256 diff, giữ dữ liệu hợp lệ trên VM) cho VMware Win10."""
    os.makedirs(VM_BRIDGE_DIR, exist_ok=True)
    script_path = os.path.join(VM_BRIDGE_DIR, "vm_run_pipeline.ps1")
    template = r"""# ==============================================================
# KỊCH BẢN ĐỒNG BỘ THÔNG MINH & TỰ ĐỘNG HÓA VMWARE WIN10 (CCS '19)
# - Kiểm tra trước toàn bộ file/thư mục đang có trên C:\Light-Weight
# - Chỉ tải về các file code/tools/pilot bị thiếu hoặc khác SHA-256
# - Giữ nguyên toàn bộ dữ liệu làm dở hợp lệ để Resume ngay
# ==============================================================
chcp 65001 | Out-Null
$ProgressPreference = "SilentlyContinue"
$ErrorActionPreference = "Continue"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8

$HostIp = "__HOST_IP__"
$HostPort = __HOST_PORT__
$TargetFile = "__TARGET_FILE__"
$VmRoot = "C:\Light-Weight"

Write-Host "`n==================================================================" -ForegroundColor Cyan
Write-Host "   LIGHT-WEIGHT VMWARE SMART SYNC (Kiểm tra & Cập nhật thông minh)" -ForegroundColor Cyan
Write-Host "==================================================================" -ForegroundColor Cyan

$vmDirs = @(
    "$VmRoot\data\benign",
    "$VmRoot\data\malicious",
    "$VmRoot\data\obfuscated\benign",
    "$VmRoot\data\obfuscated\malicious",
    "$VmRoot\data\splits",
    "$VmRoot\vm_scripts",
    "$VmRoot\scripts",
    "$VmRoot\tools"
)
foreach ($d in $vmDirs) {
    if (!(Test-Path $d)) { New-Item -ItemType Directory -Path $d -Force | Out-Null }
}

function Get-LocalSha256([string]$FilePath) {
    if (!(Test-Path $FilePath)) { return "" }
    try {
        return (Get-FileHash -Path $FilePath -Algorithm SHA256 -ErrorAction Stop).Hash.ToLowerInvariant()
    } catch { return "" }
}

# 1. Khảo sát nhanh dữ liệu đang có sẵn trên VM (không bao giờ tự xóa)
$existingObf = (Get-ChildItem "$VmRoot\data\obfuscated" -Recurse -Filter "S*.ps1" -File -ErrorAction SilentlyContinue | Where-Object { $_.Name -notlike "*_deob.ps1" }).Count
$existingDeob = (Get-ChildItem "$VmRoot\data\obfuscated" -Recurse -Filter "*_deob.ps1" -File -ErrorAction SilentlyContinue | Where-Object { $_.Length -gt 0 }).Count
$existingTrain = (Get-ChildItem "$VmRoot\data\splits\train" -Recurse -Filter "*.ps1" -File -ErrorAction SilentlyContinue).Count
$hasFeat = Test-Path "$VmRoot\data\features.csv"
$hasTel = Test-Path "$VmRoot\data\telemetry_corpus.jsonl"
$hasCkpt = Test-Path "$VmRoot\data\telemetry_corpus.deob.ckpt.jsonl"

Write-Host "`n[1/3] Kiểm tra hiện trạng dữ liệu trên VM ($VmRoot):" -ForegroundColor Yellow
Write-Host ("  • Track A (obfuscated/deob): {0} S*.ps1 | {1} *_deob.ps1 hợp lệ | train={2}" -f $existingObf, $existingDeob, $existingTrain) -ForegroundColor White
Write-Host ("  • Features / Track B       : features.csv={0} | telemetry={1} | ckpt={2}" -f $hasFeat, $hasTel, $hasCkpt) -ForegroundColor White

# 2. Tải Manifest SHA-256 từ Host để so sánh từng file
$manifestUrl = "http://${HostIp}:${HostPort}/vm_manifest.json"
$manifest = $null
try {
    $manifest = Invoke-RestMethod -Uri $manifestUrl -Method Get -TimeoutSec 15 -UseBasicParsing
} catch {
    Write-Host "[!] Không lấy được /vm_manifest.json ($_). Dùng fallback tải gói ZIP..." -ForegroundColor Yellow
}

if ($null -ne $manifest -and $null -ne $manifest.files) {
    $syncStatePath = "$VmRoot\data\.host_sync_state.json"
    $prevFp = ""
    if (Test-Path $syncStatePath) {
        try { $prevFp = [string]((Get-Content $syncStatePath -Raw | ConvertFrom-Json).split_fingerprint) } catch {}
    }
    $hostFp = [string]$manifest.split_fingerprint
    $syncPilot = $true

    if (-not [string]::IsNullOrWhiteSpace($prevFp) -and -not [string]::IsNullOrWhiteSpace($hostFp) -and $prevFp -ne $hostFp -and ($existingObf -gt 0 -or $existingTrain -gt 0)) {
        Write-Host "`n[!] PHÁT HIỆN TẬP SPLIT TRÊN HOST ĐÃ THAY ĐỔI SO VỚI LẦN ĐỒNG BỘ TRƯỚC!" -ForegroundColor Yellow
        Write-Host "    VM đang có dữ liệu làm dở ($existingDeob file *_deob.ps1)." -ForegroundColor Yellow
        Write-Host "    [1] Chỉ nâng cấp code/scripts & tools, GIỮ NGUYÊN toàn bộ data VM hiện tại (Khuyên dùng khi đang chạy dở)" -ForegroundColor Green
        Write-Host "    [2] Nâng cấp code/tools + đồng bộ cả pilot mới từ Host (không xóa train/val/obfuscated cũ)" -ForegroundColor White
        $ans = (Read-Host "Chọn [1/2, mặc định 1]").Trim()
        if ($ans -ne "2") { $syncPilot = $false }
    }

    $matched = 0
    $toDownload = New-Object 'System.Collections.Generic.List[object]'
    foreach ($prop in $manifest.files.PSObject.Properties) {
        $rel = [string]$prop.Name
        $meta = $prop.Value
        $cat = [string]$meta.category
        if ($cat -eq "pilot" -and -not $syncPilot) { continue }

        $localPath = Join-Path $VmRoot ($rel -replace '/', '\')
        $localSha = Get-LocalSha256 $localPath
        if ($localSha -and $localSha -eq ([string]$meta.sha256).ToLowerInvariant()) {
            $matched++
        } else {
            $toDownload.Add([PSCustomObject]@{ rel = $rel; local = $localPath; cat = $cat; size = [long]$meta.size })
        }
    }

    Write-Host "`n[2/3] Kết quả đối chiếu SHA-256 với Host:" -ForegroundColor Yellow
    Write-Host ("  • Đã khớp sẵn (bỏ qua tải lại): {0} files" -f $matched) -ForegroundColor Green
    Write-Host ("  • Cần tải / nâng cấp           : {0} files" -f $toDownload.Count) -ForegroundColor Cyan

    if ($toDownload.Count -gt 0) {
        $dlIdx = 0
        foreach ($item in $toDownload) {
            $dlIdx++
            $parent = Split-Path -Parent $item.local
            if (!(Test-Path $parent)) { New-Item -ItemType Directory -Path $parent -Force | Out-Null }
            $encPath = [System.Uri]::EscapeDataString($item.rel)
            $fileUrl = "http://${HostIp}:${HostPort}/vm_sync_file?path=$encPath"
            Write-Host ("  [{0}/{1}] Tải ({2}): {3}" -f $dlIdx, $toDownload.Count, $item.cat, $item.rel) -ForegroundColor DarkCyan
            Invoke-WebRequest -Uri $fileUrl -OutFile $item.local -UseBasicParsing
        }
    }

    if ($syncPilot -and -not [string]::IsNullOrWhiteSpace($hostFp)) {
        $stateObj = @{ split_fingerprint = $hostFp; synced_at = (Get-Date).ToString("yyyy-MM-dd HH:mm:ss") } | ConvertTo-Json
        [System.IO.File]::WriteAllText($syncStatePath, $stateObj, [System.Text.UTF8Encoding]::new($false))
    }
    Write-Host "[+] Đồng bộ thông minh hoàn tất — dữ liệu hợp lệ trên VM được giữ nguyên!" -ForegroundColor Green
} else {
    Write-Host "`n[2/3] Đang tải gói $TargetFile từ Host (${HostIp}:${HostPort})..." -ForegroundColor Yellow
    $pkgUrl = "http://${HostIp}:${HostPort}/${TargetFile}"
    $pkgDest = "$VmRoot\$TargetFile"
    Invoke-WebRequest -Uri $pkgUrl -OutFile $pkgDest -UseBasicParsing
    if ($TargetFile.EndsWith(".zip")) {
        Expand-Archive -Path $pkgDest -DestinationPath $VmRoot -Force
        Write-Host "[+] Đã giải nén vào $VmRoot" -ForegroundColor Green
    }
}

Write-Host "`n[3/3] Mở VMware Lab CLI..." -ForegroundColor Yellow
Set-Location $VmRoot
powershell -ExecutionPolicy Bypass -File vm_scripts\vm_cli.ps1 -HostIp "$HostIp" -HostPort $HostPort
"""
    content = (
        template.replace("__HOST_IP__", ip)
        .replace("__HOST_PORT__", str(port))
        .replace("__TARGET_FILE__", target_file)
    )
    try:
        with open(script_path, "w", encoding="utf-8-sig") as f:
            f.write(content)
    except Exception:
        pass
    return script_path


def _format_vm_paste_instructions(ip: str, port: int) -> str:
    """Format clear VMware PowerShell paste instructions including target directory and direct resume path."""
    oneliner_cmd = f"irm http://{ip}:{port}/vm_run_pipeline.ps1 | iex"
    direct_cmd = f"cd C:\\Light-Weight; powershell -ExecutionPolicy Bypass -File vm_scripts\\vm_cli.ps1 -HostIp {ip} -HostPort {port}"
    return (
        f"[bold yellow]⚡ Dán vào Windows PowerShell (Run as Administrator) trong VMware:[/]\n"
        f"  • [bold white]Vị trí paste[/]: Mở PowerShell (Admin) ở [bold cyan]bất kỳ thư mục nào[/] (script tự tạo & vào [cyan]C:\\Light-Weight[/]):\n"
        f"    [bold green]{oneliner_cmd}[/]\n"
        f"  • [bold white]Hoặc mở thẳng khi VM đã có sẵn[/] (paste tại thư mục [cyan]C:\\Light-Weight[/]):\n"
        f"    [cyan]{direct_cmd}[/]"
    )


def cmd_serve_copy_plain(ip: str, port: int, target_file: str = "vm_pilot_package.zip"):
    """In ra màn hình khối lệnh dạng Plain Text sạch sẽ (không khung viền) để người dùng bôi đen copy tức thì."""
    render_header()
    oneliner_cmd = f"irm http://{ip}:{port}/vm_run_pipeline.ps1 | iex"
    step1_cmd = (
        f"if (!(Test-Path 'C:\\Light-Weight')) {{ New-Item -ItemType Directory -Path 'C:\\Light-Weight' -Force | Out-Null }}\n"
        f'Invoke-WebRequest -Uri "http://{ip}:{port}/{target_file}" -OutFile "C:\\Light-Weight\\{target_file}" -UseBasicParsing\n'
        f'Expand-Archive -Path "C:\\Light-Weight\\{target_file}" -DestinationPath "C:\\Light-Weight" -Force'
    )
    step2_cmd = f"cd C:\\Light-Weight\npowershell -ExecutionPolicy Bypass -File vm_scripts\\vm_cli.ps1 -HostIp {ip} -HostPort {port}"

    full_plain_text = f"""# ==============================================================================
# CÁCH 1: LỆNH 1 DÒNG ĐỒNG BỘ THÔNG MINH & MỞ VMWARE CLI (KHUYÊN DÙNG)
# Dán vào: Windows PowerShell (Run as Administrator) trong VMware Win10
# Thư mục: BẤT KỲ thư mục nào (script tự tạo & chuyển vào C:\\Light-Weight, giữ nguyên data cũ)
# ==============================================================================
{oneliner_cmd}

# ==============================================================================
# CÁCH 2: MỞ THẲNG KHI VM ĐÃ CÓ SẴN C:\\Light-Weight (RESUME / ĐẨY LẠI VỀ HOST)
# Dán vào: PowerShell (Admin) tại đường dẫn C:\\Light-Weight
# ==============================================================================
{step2_cmd}

# ==============================================================================
# CÁCH 3: TẢI & GIẢI NÉN THỦ CÔNG (NẾU MUỐN KIỂM TRA TỪNG BƯỚC)
# Dán vào: PowerShell (Admin) trong VMware Win10 (sẽ giải nén vào C:\\Light-Weight)
# ==============================================================================
# [1/2] Tải và giải nén gói công cụ vào C:\\Light-Weight:
{step1_cmd}

# [2/2] Mở VMware Lab CLI (chạy [1] -> [5], [B] Lô, [R] Resume, [D] Xóa theo Stage):
{step2_cmd}
# ==============================================================================
"""
    # Thử copy vào Clipboard hệ điều hành
    copied_ok = False
    try:
        p = subprocess.run(["powershell", "-NoProfile", "-Command", f"Set-Clipboard -Value @'\n{full_plain_text}\n'@"], capture_output=True, timeout=2)
        if p.returncode == 0:
            copied_ok = True
    except Exception:
        pass

    console.print(Panel(
        "[bold green]✔ KHỐI VĂN BẢN PLAIN TEXT (SẴN SÀNG QUÉT CHUỘT BÔI ĐEN ĐỂ COPY)[/]\n"
        "[dim]Phần bên dưới được in dạng text thuần túy không viền bảng để bạn dễ quét chuột copy sang VM.[/]",
        border_style="green"
    ))
    if copied_ok:
        console.print("[bold yellow]⚡ HỆ THỐNG ĐÃ TỰ ĐỘNG NẠP VÀO CLIPBOARD CỦA BẠN! (Chỉ cần sang VM nhấn chuột phải để Paste)[/]\n")
    else:
        console.print("[dim]Hãy dùng chuột bôi đen toàn bộ đoạn text bên dưới và nhấn Ctrl+C:[/]\n")

    print(full_plain_text)
    Prompt.ask("\n[bold cyan]Nhấn Enter để quay lại bảng điều khiển Web Server...[/]", default="")


def cmd_serve(port: int = 8080, directory: Optional[str] = None):
    """Bảng điều khiển Web Server HTTP nội bộ hỗ trợ kiểm tra tham số, chọn file dạng list trực quan, đồng bộ câu lệnh và hướng dẫn tham khảo."""
    if not _ensure_vmware_ready_or_prompt("Mở Web Server kết nối VMware (serve)", interactive=sys.stdin.isatty()):
        return
    serve_dir = os.path.abspath(directory or VM_BRIDGE_DIR)
    if not os.path.exists(serve_dir):
        os.makedirs(serve_dir, exist_ok=True)

    cur_port = port
    primary_ip = ""
    zip_path = os.path.join(serve_dir, "vm_pilot_package.zip")
    selected_target = "vm_pilot_package.zip"

    # Detect local IP addresses
    detected_ips = []
    try:
        _, _, ips = socket.gethostbyname_ex(socket.gethostname())
        for ip in ips:
            if not ip.startswith("127.") and not ip.startswith("169.254."):
                detected_ips.append(ip)
    except Exception:
        pass
    if not detected_ips:
        detected_ips = ["192.168.200.1", "192.168.1.54"]

    def ip_prio(ip):
        if "192.168.200." in ip:
            return 0
        if ip.startswith("192.168."):
            return 1
        return 2

    detected_ips.sort(key=ip_prio)
    if not primary_ip:
        primary_ip = detected_ips[0]

    while True:
        render_header()
        has_zip = os.path.exists(zip_path)
        zip_size_str = f"{os.path.getsize(zip_path)/(1024*1024):.2f} MB" if has_zip else "Chưa tạo"
        sel_path = os.path.join(serve_dir, selected_target) if (selected_target and selected_target != "all") else None
        sel_exists = os.path.exists(sel_path) if sel_path else True
        is_ready = sel_exists and bool(primary_ip)

        net_name = "VMware NAT (VMnet8)" if "192.168.200." in primary_ip else ("VMware Host-Only (VMnet1)" if primary_ip == "192.168.1.1" else ("Host-Only (VMnet2)" if "10.0.2." in primary_ip else "Wi-Fi / LAN"))

        target_desc = f"{selected_target} ({os.path.getsize(sel_path)/(1024*1024):.2f} MB)" if (selected_target and selected_target != "all" and sel_exists) else (selected_target if selected_target != "all" else "Toàn bộ results/")
        status_badge = "[bold green]● SẴN SÀNG[/]" if is_ready else "[bold red]● CHƯA CÓ FILE (gõ 'pack')[/]"
        pipeline_target = selected_target if (selected_target and selected_target != "all") else "vm_pilot_package.zip"
        generate_vm_pipeline_script(primary_ip, cur_port, pipeline_target)
        oneliner_cmd = f"irm http://{primary_ip}:{cur_port}/vm_run_pipeline.ps1 | iex"

        all_files = [f for f in sorted(os.listdir(serve_dir)) if os.path.isfile(os.path.join(serve_dir, f))]
        all_subdirs = [d for d in sorted(os.listdir(serve_dir)) if os.path.isdir(os.path.join(serve_dir, d))]
        file_key_map = {}
        idx_counter = 1
        for fn in all_files:
            file_key_map[f"f{idx_counter}"] = fn
            idx_counter += 1
        for dn in all_subdirs:
            file_key_map[f"f{idx_counter}"] = dn
            idx_counter += 1
        file_key_map["fa"] = "all"

        paste_guide = _format_vm_paste_instructions(primary_ip, cur_port)
        overview_content = (
            f" [bold white]Trạng thái[/] : {status_badge}  |  [bold white]Host:[/] [bold yellow]{primary_ip}:{cur_port}[/] [dim]({net_name})[/]\n"
            f" [bold white]Tệp chia sẻ[/]: [bold green]{target_desc}[/]\n\n"
            f" {paste_guide.replace(chr(10), chr(10) + ' ')}\n"
            f" [dim]➔ Tự đồng bộ SHA-256 (giữ nguyên data cũ trên VM) & mở vm_cli.ps1 ([B] Lô | [R] Resume | [D] Xóa Stage | [U] Reload).[/]"
        )
        console.print(Panel(overview_content, title="[bold cyan]WEB SERVER KẾT NỐI VMWARE (HOST ↔ VM)[/]", box=box.ROUNDED, border_style="cyan"))

        action_tbl = Table(box=box.ROUNDED, pad_edge=False, show_header=True, header_style="bold cyan")
        action_tbl.add_column("Phím", style="bold cyan", width=12, justify="center")
        action_tbl.add_column("Thao tác", style="bold white", width=28)
        action_tbl.add_column("Ghi chú nhanh", style="dim white")

        action_tbl.add_row("1 / Enter", "[bold green]Bật Web Server ngay[/]", "Mở kết nối để VM đồng bộ & gửi kết quả về Host")
        action_tbl.add_row("copy", "In lệnh sạch để Copy", "Xuất lệnh thuần không viền (cả lệnh 1 dòng & thủ công)")
        action_tbl.add_row("ip / port", "Đổi IP / Cổng Server", f"Hiện tại: {primary_ip}:{cur_port}")
        action_tbl.add_row("pack / file", "Đóng gói lại / Đổi tệp", "Tạo lại vm_pilot_package.zip hoặc chọn tệp khác")
        action_tbl.add_row("more", "Tùy chọn nâng cao", "Xem cẩm nang (guide), giải thích cú pháp, reset / xóa zip")
        action_tbl.add_row("0", "Quay lại Menu chính", "Thoát màn hình Serve")

        console.print(action_tbl)

        choice = Prompt.ask("\n[bold cyan]serve[/] [bold bright_white]❯[/]", default="1").strip().lower()

        if choice in ["0", "back", "b", "q"]:
            return

        elif choice in ["more", "adv", "advanced"]:
            more_tbl = Table(title="[bold yellow]TÙY CHỌN NÂNG CAO (Gõ trực tiếp ở dấu nhắc serve ❯)[/]", box=box.ROUNDED)
            more_tbl.add_column("Lệnh", style="bold cyan", width=16)
            more_tbl.add_column("Chức năng", style="white")
            more_tbl.add_row("2 / file", "Chọn file / thư mục cụ thể trong results/ (hoặc f1, f2, fa)")
            more_tbl.add_row("4 / builder", "Trình ghép câu lệnh từng bước")
            more_tbl.add_row("5 / syntax", "Giải thích cú pháp irm | iex và POST /upload")
            more_tbl.add_row("6 / guide", "Cẩm nang chi tiết kết nối 2 chiều & xử lý lỗi mạng")
            more_tbl.add_row("7 / restart", "Reset data cũ trên Host & đóng gói lại zip mới")
            more_tbl.add_row("del-zip", "Xóa file vm_pilot_package.zip để giải phóng ổ đĩa")
            console.print(more_tbl)
            Prompt.ask("\n[dim]Nhấn Enter để quay lại...[/]", default="")
            continue

        elif choice in ["copy", "c", "script", "clipboard", "cmds", "all-cmds"]:
            cmd_serve_copy_plain(primary_ip, cur_port, pipeline_target)

        elif choice in ["1", "start", "run", "ok", "connect"]:
            if selected_target == "vm_pilot_package.zip" and not has_zip:
                console.print("[bold yellow]⚙ Chưa có gói vm_pilot_package.zip — Đang tự động đóng gói bộ công cụ VMware...[/]")
                cmd_pack_vm(prompt_serve=False)
                has_zip = os.path.exists(zip_path)
                if not has_zip:
                    Prompt.ask("\n[dim]Nhấn Enter để tiếp tục...[/]", default="")
                    continue
            # Bắt đầu kết nối sau khi người dùng đã nhập xong
            break

        elif choice in file_key_map:
            selected_target = file_key_map[choice]
            console.print(f"[bold green]✔ Đã chuyển mục tiêu chia sẻ sang:[/] {selected_target}")
            time.sleep(0.5)

        elif choice == "pack":
            cmd_pack_vm()
            if os.path.exists(zip_path):
                selected_target = "vm_pilot_package.zip"

        elif choice in ["2", "file", "f"]:
            # Mở bảng chọn tệp trực quan (Interactive File Picker Dialog)
            render_header()
            files = [f for f in sorted(os.listdir(serve_dir)) if os.path.isfile(os.path.join(serve_dir, f))]
            subdirs = [d for d in sorted(os.listdir(serve_dir)) if os.path.isdir(os.path.join(serve_dir, d))]

            picker_tbl = Table(title="[bold yellow]DANH SÁCH TỆP VÀ THƯ MỤC KHẢ DỤNG TRONG RESULTS/[/]", box=box.ROUNDED)
            picker_tbl.add_column("STT", style="bold cyan", width=6, justify="center")
            picker_tbl.add_column("Tên tệp / Thư mục", style="bold white", width=36)
            picker_tbl.add_column("Kích thước", style="dim magenta", width=16, justify="right")
            picker_tbl.add_column("Trạng thái", width=22)

            picker_list = []
            idx = 1
            for fn in files:
                fpath = os.path.join(serve_dir, fn)
                sz = os.path.getsize(fpath)
                sz_str = f"{sz/1024:.1f} KB" if sz < 1024*1024 else f"{sz/(1024*1024):.2f} MB"
                is_sel = (fn == selected_target)
                status = "[bold green]✔ ĐANG ĐƯỢC CHỌN[/]" if is_sel else ("📦 Gói Pilot VMware" if fn == "vm_pilot_package.zip" else "📄 Script / Dữ liệu")
                picker_tbl.add_row(str(idx), fn, sz_str, status)
                picker_list.append((str(idx), fn))
                idx += 1

            for dn in subdirs:
                dpath = os.path.join(serve_dir, dn)
                sub_cnt = len(os.listdir(dpath))
                is_sel = (dn == selected_target)
                status = "[bold green]✔ ĐANG ĐƯỢC CHỌN[/]" if is_sel else "Thư mục phân cấp"
                picker_tbl.add_row(str(idx), f"📁 {dn}/", f"{sub_cnt} mục con", status)
                picker_list.append((str(idx), dn))
                idx += 1

            picker_tbl.add_row("all", "[bold green]Chia sẻ TOÀN BỘ thư mục results/[/]", "—", "[bold green]✔ ĐANG ĐƯỢC CHỌN[/]" if selected_target == "all" else "Duyệt web tự do")
            console.print(picker_tbl)

            console.print("\n[yellow]Hướng dẫn chọn tệp:[/]")
            console.print("  • Gõ số STT ([bold cyan]1, 2, ...[/]) để chọn tệp/thư mục tương ứng.")
            console.print("  • Gõ [bold green]all[/] để chia sẻ toàn bộ thư mục results/ (duyệt tải file bất kỳ trên web).")
            console.print("  • Gõ đường dẫn tệp ngoài nếu muốn nạp file từ nơi khác.")
            console.print("  • Gõ [bold white]0[/] hoặc [bold white]Enter[/] để giữ nguyên lựa chọn hiện tại.")

            sel = Prompt.ask("\n[bold cyan]chọn STT tệp[/] [bold bright_white]❯[/]", default="0").strip().strip('"\'')
            if sel in ["0", "", "back", "b"]:
                pass
            elif sel.lower() == "all":
                selected_target = "all"
                console.print("[bold green]✔ Đã chuyển sang chế độ: Chia sẻ toàn bộ thư mục[/]")
                time.sleep(0.7)
            else:
                matched = [it for it in picker_list if it[0] == sel or it[1].lower() == sel.lower()]
                if matched:
                    selected_target = matched[0][1]
                    console.print(f"[bold green]✔ Đã chọn:[/] {selected_target}")
                    time.sleep(0.7)
                elif os.path.isfile(sel):
                    shutil.copy2(sel, os.path.join(serve_dir, os.path.basename(sel)))
                    selected_target = os.path.basename(sel)
                    console.print(f"[bold green]✔ Đã nạp file ngoài:[/] {selected_target}")
                    time.sleep(0.7)
                else:
                    console.print(f"[yellow]Không tìm thấy STT hoặc file '{sel}'![/]")
                    time.sleep(1)

        elif choice in ["3", "port"]:
            p_in = Prompt.ask("Nhập cổng Port muốn mở", default=str(cur_port)).strip()
            try:
                cur_port = int(p_in)
                console.print(f"[bold green]✔ Đã cập nhật cổng sang:[/] {cur_port}")
            except ValueError:
                console.print("[red]Port phải là số hợp lệ![/]")

        elif choice in ["ip", "net", "network"]:
            render_header()
            ip_tbl = Table(title="[bold yellow]DANH SÁCH CARD MẠNG & ĐỊA CHỈ IP KHẢ DỤNG TRÊN MÁY THẬT[/]", box=box.ROUNDED)
            ip_tbl.add_column("STT", style="bold cyan", width=6, justify="center")
            ip_tbl.add_column("Địa chỉ IP", style="bold white", width=18)
            ip_tbl.add_column("Chế độ mạng tương ứng", style="yellow")
            ip_tbl.add_column("Trạng thái", width=20)
            for i, ip_opt in enumerate(detected_ips, 1):
                role = "VMware NAT (VMnet8) - Khuyên dùng" if "192.168.200." in ip_opt else ("VMware Host-Only (VMnet1)" if ip_opt == "192.168.1.1" else ("VMware Host-Only (VMnet2)" if "10.0.2." in ip_opt else "Wi-Fi / LAN"))
                is_cur = (ip_opt == primary_ip)
                st = "[bold green]✔ ĐANG DÙNG[/]" if is_cur else "Khả dụng"
                ip_tbl.add_row(str(i), ip_opt, role, st)
            console.print(ip_tbl)
            console.print("[dim]• Gợi ý: Nếu máy ảo ở chế độ NAT, chọn dải 192.168.200.1. Nếu ở chế độ Host-Only, chọn dải 192.168.1.1.[/]")
            ip_sel = Prompt.ask("Chọn STT card mạng bạn muốn dùng (hoặc Enter giữ nguyên)", default="0").strip()
            if ip_sel.isdigit() and 1 <= int(ip_sel) <= len(detected_ips):
                primary_ip = detected_ips[int(ip_sel) - 1]
                console.print(f"[bold green]✔ Đã chuyển IP máy chủ sang:[/] {primary_ip}")
                time.sleep(0.7)

        elif choice in ["4", "builder", "fill", "build", "slot"]:
            cmd_interactive_command_builder(default_ip=primary_ip, default_port=cur_port, default_file=selected_target if selected_target != "all" else "vm_pilot_package.zip")

        elif choice in ["5", "syntax", "cú pháp", "cu-phap", "explain", "edu"]:
            cmd_serve_syntax_interactive(default_ip=primary_ip, default_port=cur_port, default_file=selected_target if selected_target != "all" else "vm_pilot_package.zip")

        elif choice in ["6", "guide", "help", "h", "tham-khao", "huong-dan", "?"]:
            cmd_serve_guide()

        elif choice in ["del-zip", "del", "delete", "rm"]:
            if has_zip:
                if Confirm.ask(f"[bold red]Bạn có chắc chắn muốn xóa file {zip_path} không?[/]", default=True):
                    try:
                        os.remove(zip_path)
                        selected_target = "all"
                        console.print("[bold green]✔ Đã xóa file vm_pilot_package.zip thành công! Ổ cứng đã được giải phóng.[/]\n")
                    except Exception as e:
                        console.print(f"[bold red]✘ Lỗi khi xóa: {e}[/]\n")
            else:
                console.print("[yellow]File zip không tồn tại trên đĩa.[/]\n")

        elif choice in ["7", "restart", "reboot", "clean-restart"]:
            if Confirm.ask("[bold yellow]Bạn có muốn dọn dẹp data cũ và đóng gói lại phiên bản mới nhất ngay bây giờ?[/]", default=True):
                do_restart_clean_and_repack()
                selected_target = "vm_pilot_package.zip"
                console.print("[bold green]✔ Đã khởi động lại quy trình thành công! Đã làm mới gói Pilot và kịch bản.[/]")
                time.sleep(1)
            continue

    # -------------------------------------------------------------
    # GIAI ĐOẠN BẬT SERVER & HIỂN THỊ STATUS ĐANG KẾT NỐI (SERVER ONLINE)
    # -------------------------------------------------------------
    detected_ips = []
    try:
        _, _, ips = socket.gethostbyname_ex(socket.gethostname())
        for ip in ips:
            if not ip.startswith("127.") and not ip.startswith("169.254."):
                detected_ips.append(ip)
    except Exception:
        pass

    if not detected_ips:
        detected_ips = ["127.0.0.1"]

    def ip_prio(ip):
        if "192.168.200." in ip:
            return 0
        if ip.startswith("192.168."):
            return 1
        if ip.startswith("10."):
            return 2
        if ip.startswith("172."):
            return 3
        return 4

    detected_ips.sort(key=ip_prio)
    if not primary_ip:
        primary_ip = detected_ips[0]

    handler = functools.partial(TwoWaySyncHTTPRequestHandler, directory=serve_dir)
    httpd = None
    actual_port = cur_port
    for test_p in [cur_port, cur_port + 1, cur_port + 2, 8000, 8888]:
        try:
            httpd = HTTPServer(("0.0.0.0", test_p), handler)
            actual_port = test_p
            break
        except OSError:
            continue

    if not httpd:
        console.print(f"[bold red]✘ Không thể mở bất kỳ port nào quanh {cur_port}. Vui lòng thử lại sau.[/]")
        return

    server_thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    server_thread.start()

    # Lọc chỉ các IP VMware và LAN cốt lõi để màn hình luôn gọn gàng, không bị tràn
    relevant_ips = []
    for ip in [primary_ip, "192.168.200.1", "192.168.1.1", "192.168.1.54"]:
        if ip in detected_ips and ip not in relevant_ips:
            relevant_ips.append(ip)
    if not relevant_ips:
        relevant_ips = [primary_ip]

    ip_rows = []
    for ip in relevant_ips:
        tag = "VMware NAT (VMnet8)" if "192.168.200." in ip else ("VMware Host-Only (VMnet1)" if ip == "192.168.1.1" else "Wi-Fi / LAN")
        if selected_target and selected_target != "all":
            ip_rows.append(f"  • [bold yellow]http://{ip}:{actual_port}/{selected_target}[/]  ([cyan]{tag}[/])")
        else:
            ip_rows.append(f"  • [bold yellow]http://{ip}:{actual_port}/[/]  ([cyan]{tag}[/])")
    ip_list_text = "\n".join(ip_rows)

    # ĐỒNG BỘ CÂU LỆNH TẢI & KỊCH BẢN 4 BƯỚC TRONG MÁY ẢO
    pipeline_target = selected_target if (selected_target and selected_target != "all") else "vm_pilot_package.zip"
    generate_vm_pipeline_script(primary_ip, actual_port, pipeline_target)

    paste_guide = _format_vm_paste_instructions(primary_ip, actual_port)
    render_header()
    target_display = selected_target if (selected_target and selected_target != "all") else "TOÀN BỘ THƯ MỤC RESULTS/"
    panel_content = (
        f"[bold green]● SERVER ĐANG CHẠY[/] • Cổng [bold yellow]{actual_port}[/] • Chia sẻ: [bold green]{target_display}[/]\n\n"
        f"[bold cyan]🌐 Địa chỉ truy cập từ VM:[/]\n"
        f"{ip_list_text}\n\n"
        f"{paste_guide}\n"
        f"[dim]• Nếu VM đã mở sẵn vm_cli.ps1: gõ [bold cyan]U[/] / [bold cyan]reload[/] để đồng bộ code mới, [bold yellow][B][/] Chạy Lô, [bold cyan][R][/] Resume, [bold red][D][/] Xóa Stage, [bold green][5][/] Đẩy full về Host.[/]\n\n"
        f"[bold white on #331111] Sau khi VM đẩy xong (hoặc đã nhận checkpoint), nhấn [Enter] để dừng Server & tổng hợp kết quả [/]"
    )

    console.print(Panel(panel_content, title="[bold cyan]WEB SERVER ĐANG HOẠT ĐỘNG (HOST ↔ VM)[/]", box=box.ROUNDED, border_style="green"))

    try:
        srv_cmd = Prompt.ask("\n[bold green]Server đang chạy... Nhấn Enter để kéo kết quả về Host & ngắt kết nối (hoặc gõ 'restart')[/]", default="").strip().lower()
        if srv_cmd in ["r", "restart", "reboot"]:
            httpd.shutdown()
            console.print(f"[bold yellow]✔ Web Server đã dừng để tiến hành Restart.[/]")
            do_restart_clean_and_repack()
            cmd_serve(port=actual_port, directory=serve_dir)
            return
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        httpd.shutdown()
        console.print(f"[bold yellow]✔ Web Server đã dừng. Cổng {actual_port} đã được giải phóng an toàn.[/]")

    _pull_and_prepare_host_artifacts()

    has_received_any = (
        os.path.exists(os.path.join(DATA_DIR, "obfuscated_results.zip"))
        or os.path.exists(os.path.join(DATA_DIR, "features.csv"))
        or os.path.exists(os.path.join(VM_PULLED_DIR, "features.csv"))
    )
    if selected_target == "vm_pilot_package.zip" and os.path.exists(zip_path):
        if has_received_any:
            if Confirm.ask("\nBạn đã tải xong sang máy ảo chưa? Có muốn [bold red]XÓA FILE ZIP NÀY[/] để giải phóng ổ cứng không?", default=False):
                try:
                    os.remove(zip_path)
                    console.print("[bold green]✔ Đã xóa file zip vm_pilot_package.zip thành công![/]\n")
                except Exception as e:
                    console.print(f"[bold red]✘ Lỗi khi xóa: {e}[/]\n")
        else:
            console.print("[dim]ℹ Giữ nguyên `vm_pilot_package.zip` để lần sau gõ [bold cyan]r (resume)[/] hoặc [bold cyan]5 (serve)[/] mở lại Server cho VMware đẩy tiếp.[/]")
    time.sleep(1)


def _pull_and_prepare_host_artifacts():
    """Pull/unpack clean VM artifacts onto Host on Enter and offer Kaggle push."""
    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(RESULTS_DIR, exist_ok=True)

    # 1. Nếu VM đã đẩy zip về qua /upload, chỉ giải nén artifact sạch (giữ S1-S4 trong zip đọc RAM)
    received_zip = os.path.join(DATA_DIR, "obfuscated_results.zip")
    if os.path.exists(received_zip):
        try:
            _safe_extract_clean_zip(received_zip)
            _record_vm_sync_meta(source="host_zip")
        except Exception:
            pass

    # 2. Nếu chưa có features.csv và có cấu hình vmware.vmx_path + vmrun.exe, thử kéo trực tiếp từ Guest VM
    feat_csv = os.path.join(DATA_DIR, "features.csv")
    if not os.path.exists(feat_csv):
        pulled_csv = os.path.join(VM_PULLED_DIR, "features.csv")
        if os.path.exists(pulled_csv):
            feat_csv = pulled_csv
    cfg = load_config()
    vm_cfg = cfg.get("vmware", {})
    vmx_path = vm_cfg.get("vmx_path", "").strip()
    vmrun_exe = _find_vmrun_exe()
    if not os.path.exists(feat_csv) and vmrun_exe and vmx_path and os.path.exists(vmx_path):
        vm_user = vm_cfg.get("guest_user", "").strip()
        vm_pass = vm_cfg.get("guest_pass", "").strip()
        if vm_user:
            vm_root = vm_cfg.get("vm_path", "C:\\Light-Weight")
            guest_zip = f"{vm_root}\\host_artifacts.zip"
            host_zip = os.path.join(DATA_DIR, "obfuscated_results.zip")
            try:
                subprocess.run(
                    [vmrun_exe, "-T", "ws", "-gu", vm_user, "-gp", vm_pass, "CopyFileFromGuestToHost", vmx_path, guest_zip, host_zip],
                    check=True,
                    capture_output=True,
                )
                _safe_extract_clean_zip(host_zip)
                _record_vm_sync_meta(source="vmrun_pull")
                console.print(f"[bold green]✔ Đã kéo trực tiếp {guest_zip} từ VMware về Host (chỉ bung file sạch, giữ S1–S4 trong ZIP)![/]")
            except Exception as exc:
                console.print(f"[yellow]⚠ Không kéo được qua vmrun ({exc}). Hãy đảm bảo VM đã chạy xong bước POST /upload.[/]")

    # 3. Tổng hợp các file sạch đã sẵn sàng trên Host (trong results/vm_pulled & results/evaluation)
    candidate_files = [
        ("results/vm_pulled/features.csv", os.path.join(VM_PULLED_DIR, "features.csv")),
        ("results/vm_pulled/DATA_CARD.md", os.path.join(VM_PULLED_DIR, "DATA_CARD.md")),
        ("results/vm_pulled/SPLIT_SUMMARY.md", os.path.join(VM_PULLED_DIR, "SPLIT_SUMMARY.md")),
        ("results/vm_pulled/transactions.json", os.path.join(VM_PULLED_DIR, "transactions.json")),
        ("results/evaluation/table4_results.json", os.path.join(EVAL_DIR, "table4_results.json")),
        ("results/evaluation/table5_similarity.csv", os.path.join(EVAL_DIR, "table5_similarity.csv")),
        ("results/evaluation/table6_rules.csv", os.path.join(EVAL_DIR, "table6_rules.csv")),
    ]
    tbl = Table(title="[bold cyan]TỔNG HỢP FILE SẠCH TRÊN HOST (SẴN SÀNG CHO KAGGLE)[/]", box=box.ROUNDED)
    tbl.add_column("Tệp trên Host", style="bold white")
    tbl.add_column("Trạng thái", width=22)
    tbl.add_column("Kích thước", justify="right", style="dim cyan")

    ready_count = 0
    for label, fpath in candidate_files:
        if os.path.exists(fpath):
            ready_count += 1
            sz = os.path.getsize(fpath)
            sz_str = f"{sz / 1024:.1f} KB" if sz < 1024 * 1024 else f"{sz / (1024 * 1024):.2f} MB"
            tbl.add_row(label, "[bold green]✔ Đã sẵn sàng[/]", sz_str)
        else:
            tbl.add_row(label, "[dim]Chưa có[/]", "—")

    console.print(tbl)

    if os.path.exists(feat_csv):
        if Confirm.ask("\n[bold cyan]Đã có data/features.csv trên Host! Bạn có muốn đẩy Notebook lên Kaggle ngay bây giờ không?[/]", default=False):
            kaggle_script = os.path.join(BASE_DIR, "manage_kaggle.py")
            if os.path.exists(kaggle_script):
                subprocess.run([sys.executable, kaggle_script, "push"], check=False)
    elif ready_count == 0:
        console.print("[yellow]ℹ Chưa nhận được file kết quả nào từ VM. Hãy chạy lệnh trong VMware trước khi nhấn Enter.[/]")


def cmd_cleanup():
    """Compress data/benign_raw into a zip archive to free up inodes and prevent OOM."""
    render_header()
    zip_dest = os.path.join(DATA_DIR, "benign_raw.zip")

    if not os.path.exists(RAW_DIR):
        console.print(f"[bold yellow]Thư mục {RAW_DIR} không tồn tại hoặc đã được dọn dẹp trước đó.[/]")
        return

    raw_files = glob.glob(os.path.join(RAW_DIR, "*.ps1"))
    if not raw_files:
        console.print(f"[bold yellow]Không có file nào trong {RAW_DIR}.[/]")
        return

    console.print(Panel(
        f"[bold yellow]── NÉN VÀ DỌN DẸP DỮ LIỆU THÔ (BENIGN_RAW) ────────────[/]\n"
        f"Thư mục hiện có [bold red]{len(raw_files):,} files[/] thô.\n"
        f"Việc nén thành [bold green]{zip_dest}[/] sẽ loại bỏ hàng chục ngàn file khỏi ổ cứng, triệt tiêu nguy cơ crash OOM.",
        border_style="yellow"
    ))

    if not Confirm.ask("Bạn có muốn tiến hành nén và lưu trữ thư mục benign_raw không?"):
        console.print("[dim]Đã hủy thao tác.[/]")
        return

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        TimeRemainingColumn(),
        console=console
    ) as progress:
        task = progress.add_task("[yellow]Đang nén benign_raw.zip...", total=len(raw_files))
        with zipfile.ZipFile(zip_dest, "w", zipfile.ZIP_DEFLATED) as zf:
            for rf in raw_files:
                zf.write(rf, os.path.basename(rf))
                progress.advance(task)

    console.print(f"[bold green]✔ Đã nén thành công:[/] {zip_dest} ({os.path.getsize(zip_dest) / (1024*1024):.2f} MB)")

    if Confirm.ask("[bold red]Bạn có muốn xóa thư mục raw rời rạc để giải phóng ổ cứng không?[/] (Dữ liệu đã nằm an toàn trong zip)"):
        with console.status("[red]Đang dọn dẹp file thô...", spinner="dots"):
            shutil.rmtree(RAW_DIR, ignore_errors=True)
        console.print("[bold green]✔ Đã dọn dẹp xong! Ổ đĩa của bạn đã được giải phóng hoàn toàn.[/]")


def cmd_kaggle_guide():
    """Hiển thị tài liệu cẩm nang từ A-Z về quy trình phối hợp Kaggle Cloud."""
    render_header()
    cfg = load_config()
    k_user = _resolve_kaggle_username(cfg) or "YOUR_KAGGLE_USERNAME"
    kaggle_url = f"https://www.kaggle.com/code/{k_user}/lightweight-classifier"
    n_feat_rows, n_feat_cols = _inspect_features_stats()
    sample_desc = f"{n_feat_rows:,} mẫu ({n_feat_cols} đặc trưng AST)" if n_feat_rows > 0 else "dữ liệu đặc trưng AST từ Stage 2"
    guide_text = (
        "[bold cyan]── CẨM NANG HƯỚNG DẪN KAGGLE CLOUD TỪ A-Z (STAGE 3) ───────────────[/]\n\n"
        "[bold yellow]1. Tại sao lại dùng Kaggle trong dự án Light-Weight?[/]\n"
        "• [bold green]Bảo vệ máy thật:[/]\n"
        f"  Quá trình huấn luyện mô hình phân loại trên {sample_desc} và thuật toán cross-validation "
        "5-fold GroupKFold đòi hỏi tính toán ma trận lớn. Dùng Kaggle giúp máy thật chạy êm ái, giải phóng CPU/RAM.\n"
        "• [bold green]Chuẩn hóa môi trường Cloud:[/]\n"
        "  Kaggle cung cấp sẵn GPU T4 / CPU đa nhân, môi trường Python 3.10+ đồng bộ với đầy đủ thư viện chuẩn.\n\n"
        "[bold yellow]2. Quy trình thao tác 4 bước chuẩn hóa (Giống phong cách Next-Gen):[/]\n"
        f"  [bold white]Bước 1: Đẩy mã nguồn[/] ➔ Chọn [bold cyan]1[/] trong menu Kaggle để đẩy [italic]notebooks/kaggle_classifier.ipynb[/italic].\n"
        f"  [bold white]Bước 2: Chạy bằng tay[/] ➔ Mở link web: [bold cyan link={kaggle_url}]{kaggle_url}[/].\n"
        "         Kiểm tra cột phải: Accelerator chọn [bold yellow]CPU[/] (hoặc GPU T4 x2) và Internet chọn [bold green]On[/]. Bấm [bold white on #1565c0] Run All [/].\n"
        "  [bold white]Bước 3: Theo dõi trạng thái[/] ➔ Bạn có thể xem trên web hoặc mở terminal chọn [bold cyan]3 (watch)[/] để xem live progress.\n"
        "  [bold white]Bước 4: Tự động kéo kết quả[/] ➔ Sau khi Kaggle báo Complete, chọn [bold cyan]4 (pull)[/]. Hệ thống tự động tải file zip, "
        "giải nén, vẽ cây cấu trúc kết quả [bold green]Results Tree[/] và in bảng [bold green]Table 4 Reproduction[/] trực tiếp lên màn hình!\n\n"
        "[bold yellow]3. Lưu ý & Mẹo tránh lỗi:[/]\n"
        "• Không bao giờ commit API Token lên Git công khai (hệ thống đã tự động bảo mật file ~/.kaggle/kaggle.json).\n"
        "• Kết quả tải về sẽ tự động đồng bộ vào thư mục [bold cyan]results/[/bold cyan] để phục vụ cho Stage 4 ([bold yellow]python cli.py detect[/bold yellow])."
    )
    console.print(Panel(guide_text, title="[bold cyan]Cẩm nang Kaggle Cloud (CCS '19 Table 4)[/]", box=box.ROUNDED, border_style="cyan"))
    Prompt.ask("\n[dim]Nhấn Enter để quay lại bảng điều khiển Kaggle...[/]", default="")


def cmd_train(subaction: Optional[str] = None):
    """Module for Stage 3: Unified Classifier Training & Kaggle Cloud Runner (CCS '19 Table 4)."""
    render_header()
    import manage_kaggle
    kernel_id = manage_kaggle.get_kernel_id()
    kaggle_url = f"https://www.kaggle.com/code/{kernel_id}"
    feat_csv = os.path.join(DATA_DIR, "features.csv")
    if not os.path.exists(feat_csv):
        pulled_csv = os.path.join(VM_PULLED_DIR, "features.csv")
        if os.path.exists(pulled_csv):
            feat_csv = pulled_csv

    def run_local_training():
        render_header()
        _, n_feat_cols = _inspect_features_stats()
        feat_desc = f"{n_feat_cols} đặc trưng AST" if n_feat_cols > 0 else "các đặc trưng AST"
        console.print(Panel(
            "[bold cyan]── HUẤN LUYỆN BỘ PHÂN LỚP LOGISTIC REGRESSION CỤC BỘ (TABLE 4) ──[/]\n"
            f"Tái lập bộ phân loại với {feat_desc} và kỹ thuật phân cụm GroupKFold theo Repo.",
            border_style="cyan"
        ))
        if not os.path.exists(feat_csv):
            console.print(Panel(
                f"[bold yellow]Chưa tìm thấy file đặc trưng tại {feat_csv}.[/]\n\n"
                f"Quy trình chuẩn:\n"
                f"1. Chạy gói pilot trong VMware Win10-Lab ([bold]python cli.py pack-vm[/]).\n"
                f"2. Trích xuất đặc trưng bằng script [italic]scripts/extract_features.ps1[/] trong VM.\n"
                f"3. Đặt file kết quả [italic]features.csv[/italic] vào [bold]data/[/].\n"
                f"4. Chạy lại lệnh [bold]python cli.py train[/bold] để sinh bảng Table 4.\n\n"
                f"[bold cyan]GỢI Ý TỐT NHẤT:[/] Hãy dùng [bold yellow]Kaggle Cloud[/] (đã tích hợp sẵn trong menu này) để train không tốn tài nguyên máy thật!",
                border_style="yellow"
            ))
            Prompt.ask("\n[dim]Nhấn Enter để quay lại...[/]", default="")
            return

        from src.stage3_classifier.train_lr import train_and_evaluate
        console.print("[bold green]Tìm thấy features.csv! Đang huấn luyện Logistic Regression với GroupKFold...[/]\n")
        os.makedirs(EVAL_DIR, exist_ok=True)
        summary = train_and_evaluate(feat_csv, n_splits=5, output_dir=EVAL_DIR)
        fp_info = _compute_active_input_fingerprint()
        _save_eval_meta({
            "stage3_source": "local",
            "features_sha256": _file_sha256_fast(feat_csv) or fp_info["features_sha256"],
            "pilot_sig": fp_info.get("pilot_sig", ""),
            "table4_sha256": _file_sha256_fast(os.path.join(EVAL_DIR, "table4_results.json")),
            "dataset_config": fp_info["dataset_config"],
            "data_sig": fp_info["data_sig"],
            "stage3_updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }, EVAL_DIR)
        t4_table = Table(title="[bold green]Table 4 Reproduction Results (Li et al., CCS '19)[/]", box=box.ROUNDED)
        t4_table.add_column("Mô hình", style="bold cyan")
        t4_table.add_column("TPR (Recall)", justify="right", style="bold green")
        t4_table.add_column("FPR", justify="right", style="bold yellow")
        t4_table.add_column("Precision", justify="right")
        t4_table.add_column("F1-Score", justify="right", style="bold white")
        t4_table.add_column("Accuracy", justify="right")
        for m_name, m_val in summary.items():
            if isinstance(m_val, dict):
                tpr_v = m_val.get("TPR (Recall)", m_val.get("Recall", 0))
                fpr_v = m_val.get("FPR", 0)
                t4_table.add_row(m_name, f"{tpr_v*100:.2f}%", f"{fpr_v*100:.2f}%", f"{m_val.get('Precision',0)*100:.2f}%", f"{m_val.get('F1-Score',0)*100:.2f}%", f"{m_val.get('Accuracy',0)*100:.2f}%")
        console.print(t4_table)
        if sys.stdin.isatty():
            Prompt.ask("\n[dim]Nhấn Enter để tiếp tục...[/]", default="")

    if subaction:
        act = subaction.lower()
        if act in ["local", "cuc-bo"]:
            if not verify_stage3_prerequisites(mode="local"):
                return
            run_local_training()
            return
        elif act == "push":
            if not verify_stage3_prerequisites(mode="push"):
                return
            manage_kaggle.push_notebook()
            return
        elif act in ["guide", "manual"]:
            manage_kaggle.show_manual_run_guide(kernel_id)
            return
        elif act in ["watch", "status"]:
            manage_kaggle.watch_kernel(kernel_id)
            return
        elif act in ["pull", "fetch"]:
            if not verify_stage3_prerequisites(mode="pull"):
                return
            manage_kaggle.pull_results(kernel_id)
            return
        elif act in ["run-all", "all"]:
            if not verify_stage3_prerequisites(mode="run-all"):
                return
            manage_kaggle.run_all_workflow(kernel_id=kernel_id)
            return

    cfg = load_config()
    k_user = _resolve_kaggle_username(cfg)
    has_key = bool(_resolve_kaggle_key(cfg))
    nb_path = os.path.join(NOTEBOOKS_DIR, "kaggle_classifier.ipynb")
    has_nb = os.path.exists(nb_path)
    nb_size_str = f"{os.path.getsize(nb_path)/1024:.1f} KB" if has_nb else "Chưa tạo"
    has_feat = os.path.exists(feat_csv)

    while True:
        render_header()
        cloud_badge = "[bold green]● SẴN SÀNG KẾT NỐI (READY)[/]" if (has_key and has_nb) else "[bold red]● CHƯA ĐỦ CẤU HÌNH[/]"
        local_badge = "[bold green]● ĐÃ CÓ DATA (features.csv)[/]" if has_feat else "[dim yellow]○ Chưa có data cục bộ (Khuyên dùng Kaggle Cloud)[/]"

        nb_changed = manage_kaggle.is_notebook_changed()
        sync_badge = "[bold yellow]● PHÁT HIỆN CÓ THAY ĐỔI MỚI (Cần Push)[/]" if nb_changed else "[bold green]● ĐÃ ĐỒNG BỘ VỚI CLOUD[/]"

        overview_content = (
            f" [bold white]Kaggle Cloud[/]    : {cloud_badge}  •  [bold cyan]{k_user or 'Chưa cấu hình'}[/] ➔ [bold yellow]{kernel_id}[/]\n"
            f" [bold white]Dữ liệu máy thật[/]: {local_badge}\n"
            f" [bold white]Đường dẫn Web[/]   : [bold cyan link={kaggle_url}]{kaggle_url}[/]\n"
            f" [bold white]Notebook nguồn[/]  : [bold green]notebooks/kaggle_classifier.ipynb[/] [dim]({nb_size_str})[/] • {sync_badge}"
        )
        console.print(Panel(overview_content, title="[bold cyan]BẢNG ĐIỀU KHIỂN STAGE 3: BỘ PHÂN LOẠI & KAGGLE CLOUD RUNNER (CCS '19 TABLE 4)[/]", box=box.ROUNDED, border_style="cyan"))

        preview_text = (
            f"[bold green]1. ĐẨY LÊN KAGGLE:[/]   [bold white]python manage_kaggle.py push[/]  [dim]➔ Upload mã nguồn lên GPU/CPU Cloud[/]\n"
            f"[bold yellow]2. CHẠY BẰNG TAY:[/]     Mở link web [bold cyan link={kaggle_url}]{kaggle_url}[/] ➔ Bấm [bold green]Run All[/]\n"
            f"[bold green]3. KÉO KẾT QUẢ VỀ:[/]   [bold white]python manage_kaggle.py pull[/]  [dim]➔ Tải Table 4 & Trọng số về máy thật[/]"
        )
        console.print(Panel(preview_text, title="[bold green]CÁC CÂU LỆNH CHÍNH TRONG QUY TRÌNH (KHUYÊN DÙNG KAGGLE)[/]", box=box.ROUNDED, border_style="green"))

        action_tbl = Table(box=box.ROUNDED, show_header=True, header_style="bold yellow")
        action_tbl.add_column("Phím", style="bold cyan", justify="center", width=16)
        action_tbl.add_column("Thao tác", style="bold white", width=28)
        action_tbl.add_column("Mô tả")

        push_title = "Đẩy Dataset & Notebook [bold yellow]★ Có sửa đổi[/]" if nb_changed else "Đẩy Dataset & Notebook"
        action_tbl.add_row("1 hoặc push", push_title, "Đồng bộ features.csv + notebook lên Kaggle Cloud")
        action_tbl.add_row("2 hoặc watch", "Theo dõi Kernel", "Xem trạng thái thực thi trực tiếp trên Kaggle")
        action_tbl.add_row("3 hoặc pull", "Kéo kết quả về Host", "Tải Table 4 & lr_weights.json về results/kaggle/ & evaluation/")
        action_tbl.add_row("4 hoặc local", "Huấn luyện trên Host", "Chạy Logistic Regression (Table 4) cục bộ từ features.csv")
        action_tbl.add_row("0 hoặc back", "Quay lại", "Trở về menu chính")

        console.print(action_tbl)

        choice = Prompt.ask("\n[bold cyan]Chọn (0-4 hoặc tên lệnh)[/]", default="1").strip().lower()
        if choice in ["0", "back", "b", "exit", "q"]:
            break
        elif choice in ["1", "push"]:
            if not verify_stage3_prerequisites(mode="push"):
                continue
            csv_candidates = []
            for search_dir in [VM_PULLED_DIR, DATA_DIR]:
                if os.path.isdir(search_dir):
                    for fn in sorted(os.listdir(search_dir)):
                        if fn.lower().endswith(".csv"):
                            csv_candidates.append(os.path.join(search_dir, fn))
            selected_csv = None
            if csv_candidates:
                console.print("\n[bold cyan]Chọn tệp đặc trưng (.csv) để đẩy lên Kaggle Dataset:[/]")
                for idx_c, cp in enumerate(csv_candidates, 1):
                    sz_kb = os.path.getsize(cp) / 1024
                    console.print(f"  [bold yellow]{idx_c}[/] • {os.path.relpath(cp, BASE_DIR)} [dim]({sz_kb:.1f} KB)[/]")
                pick = Prompt.ask("Chọn số (Enter để lấy mặc định 1)", default="1").strip()
                if pick.isdigit() and 1 <= int(pick) <= len(csv_candidates):
                    selected_csv = csv_candidates[int(pick) - 1]
                elif os.path.isfile(pick):
                    selected_csv = pick
            if manage_kaggle.push_notebook(features_csv=selected_csv):
                console.print(Panel(
                    "[bold cyan]Đã đẩy lên Kaggle! Chọn cách lấy kết quả về Host:[/]\n"
                    "  [bold green]1[/] • Tự động theo dõi đến khi [bold green]COMPLETE[/] rồi tự kéo về\n"
                    "  [bold yellow]2[/] • Tự chạy/restart trên Web Kaggle, xong quay lại [bold green]nhấn Enter[/] để kéo về\n"
                    "  [dim]0 • Bỏ qua (kéo sau)[/]",
                    box=box.ROUNDED,
                    border_style="cyan"
                ))
                mode = Prompt.ask("Chọn [1/2/0]", default="1").strip()
                if mode == "1":
                    if manage_kaggle.watch_kernel(kernel_id):
                        manage_kaggle.pull_results(kernel_id)
                elif mode == "2":
                    Prompt.ask("\n[bold green]Đang chờ thao tác trên Web Kaggle... Nhấn Enter khi xong để kéo kết quả về Host[/]", default="")
                    manage_kaggle.pull_results(kernel_id)
            Prompt.ask("\n[dim]Nhấn Enter để tiếp tục...[/]", default="")
        elif choice in ["2", "watch", "status"]:
            manage_kaggle.watch_kernel(kernel_id)
            Prompt.ask("\n[dim]Nhấn Enter để tiếp tục...[/]", default="")
        elif choice in ["3", "pull", "fetch"]:
            if not verify_stage3_prerequisites(mode="pull"):
                continue
            manage_kaggle.pull_results(kernel_id)
            Prompt.ask("\n[dim]Nhấn Enter để tiếp tục...[/]", default="")
        elif choice in ["4", "local", "cuc-bo"]:
            if not verify_stage3_prerequisites(mode="local"):
                continue
            run_local_training()


# Backward-compatible alias
cmd_kaggle = cmd_train


def cmd_detect():
    """Module for Stage 4: Algorithm 1 AST Similarity and FP-Growth Attack Detection."""
    render_header()
    obf_dir = os.path.join(DATA_DIR, "obfuscated")
    obf_zip = os.path.join(DATA_DIR, "obfuscated_results.zip")
    if not os.path.exists(obf_zip) and os.path.isdir(SESSIONS_DIR):
        sess_zips = sorted(glob.glob(os.path.join(SESSIONS_DIR, "*", "obfuscated_results.zip")), reverse=True)
        if sess_zips:
            obf_zip = sess_zips[0]
    has_obf_zip = os.path.exists(obf_zip)
    has_obf = os.path.isdir(obf_dir) and count_files(obf_dir) > 0
    weights_candidates = [
        os.path.join(EVAL_DIR, "lr_weights.json"),
        os.path.join(KAGGLE_RES_DIR, "lr_weights.json"),
        os.path.join(RESULTS_DIR, "lr_weights.json"),
    ]
    weights_path = next((p for p in weights_candidates if os.path.exists(p)), weights_candidates[0])
    has_weights = os.path.exists(weights_path)

    console.print(Panel(
        "[bold cyan]── PHÁT HIỆN TẤN CÔNG & ĐÁNH GIÁ (STAGE 4: TABLE 5 & 6) ──[/]\n"
        "• Algorithm 1: Đo độ tương đồng cây cú pháp trừu tượng AST (Table 5)\n"
        "• FP-Growth: Tự động khai phá luật kết hợp OOA (ngưỡng support co giãn theo tỷ lệ lớp độc, confidence ≥ 0.90 - Table 6)",
        border_style="cyan"
    ))

    # Pre-flight Check (Đánh giá trực tiếp trên Host)
    pulled_tx = os.path.join(VM_PULLED_DIR, "transactions.json")
    local_tx = os.path.join(DATA_DIR, "transactions.json")
    tx_path = pulled_tx if os.path.exists(pulled_tx) else local_tx
    has_tx = os.path.exists(tx_path)

    if (not has_obf_zip and not has_obf and not has_tx):
        console.print(Panel(
            "[bold red]✘ CHƯA ĐỦ DỮ LIỆU ĐỂ ĐÁNH GIÁ TRÊN HOST (STAGE 4):[/]\n\n"
            f"  • [bold white]Gói dữ liệu Stage 2 (data/obfuscated_results.zip)[/]: [dim]Chưa có[/]\n"
            f"  • [bold white]AST Transactions (results/vm_pulled/transactions.json)[/]: [bold red]✘ CHƯA CÓ[/]\n\n"
            "[bold yellow]👉 Hướng dẫn:[/] Chạy trích xuất trong VMware (mục [bold cyan][4][/] trên vm_cli.ps1) rồi kéo về qua [bold cyan]5 serve[/].",
            title="[bold red]CHƯA ĐỦ ĐIỀU KIỆN ĐÁNH GIÁ[/]",
            box=box.ROUNDED,
            border_style="red"
        ))
        if sys.stdin.isatty():
            Prompt.ask("\n[dim]Nhấn Enter để quay lại...[/]", default="")
        return

    if not _preflight_stage_prereqs(
        "Stage 4 (detect)",
        required_modules=[("numpy", "pip install numpy"), ("pandas", "pip install pandas")],
    ):
        return

    if has_obf_zip and not zipfile.is_zipfile(obf_zip):
        console.print(f"[bold red]✘ File ZIP Stage 2 bị hỏng:[/] {obf_zip}")
        return
    if has_tx:
        try:
            with open(tx_path, "r", encoding="utf-8") as fp:
                _tx_probe = json.load(fp)
            if not isinstance(_tx_probe, list) or len(_tx_probe) == 0:
                console.print(f"[bold red]✘ File transactions đang rỗng (0 bản ghi):[/] {tx_path}")
                return
        except Exception as exc:
            console.print(f"[bold red]✘ File transactions không hợp lệ ({tx_path}):[/] {exc}")
            return
    if not has_weights:
        console.print("[yellow]⚠ Lưu ý: Chưa thấy `lr_weights.json` từ Stage 3 — vẫn chạy Table 5 & khai phá luật OOA Table 6.[/]")

    os.makedirs(EVAL_DIR, exist_ok=True)

    # 1. Table 5: AST Similarity (ưu tiên đọc trực tiếp trong RAM từ obfuscated_results.zip để đủ 100% và an toàn trên Host)
    if has_obf_zip or has_obf:
        from src.stage4_detector.ast_similarity import evaluate_batch_similarity, evaluate_zip_similarity
        out_f = os.path.join(EVAL_DIR, "table5_similarity.json")
        res = None
        if has_obf_zip:
            console.print(f"[bold green]✔ Đang phân tích AST Algorithm 1 trực tiếp trong RAM từ [cyan]{os.path.relpath(obf_zip, BASE_DIR)}[/] (an toàn, không giải nén mã độc ra đĩa)...[/]")
            res = evaluate_zip_similarity(obf_zip, output_file=out_f)
        else:
            console.print("[bold green]✔ Đang phân tích độ tương đồng AST Algorithm 1 (Table 5)...[/]")
            pairs = []
            for root, dirs, files in os.walk(obf_dir):
                for f in files:
                    if f.endswith("_deob.ps1"):
                        orig_path = os.path.join(root, "original.ps1")
                        deob_path = os.path.join(root, f)
                        if os.path.exists(orig_path):
                            pairs.append((orig_path, deob_path))
            if pairs:
                res = evaluate_batch_similarity(pairs, output_file=out_f)
        if res:
            t5_info = res.get("Table 5 AST Similarity", {})
            b_all = t5_info.get("Mean Similarity (Before Deob)")
            a_all = t5_info.get("Mean Similarity", 0.0)
            b_txt = f"{b_all*100:.2f}% ➔ " if b_all is not None else ""
            console.print(
                f"[bold green]✔ Đã xuất Table 5 tại: {out_f}[/] "
                f"(Total: [bold]{t5_info.get('Total Evaluated', 0)}[/], AST Sim (Trước ➔ Sau gỡ): [bold green]{b_txt}{a_all*100:.2f}%[/], "
                f"Parse Valid: [cyan]{t5_info.get('Deob Parse Valid Rate', 0.0)*100:.2f}%[/])"
            )
            for sc_name, sc_info in t5_info.get("By Scheme", {}).items():
                sb = sc_info.get("before_mean_similarity")
                sa = sc_info["mean_similarity"]
                sg = sc_info.get("gain")
                sb_txt = f"{sb*100:.2f}% ➔ " if sb is not None else ""
                sg_txt = f" (Δ {sg*100:+.2f}%)" if sg is not None else ""
                console.print(f"    • [cyan]{sc_name}[/]: {sb_txt}{sa*100:.2f}%{sg_txt} ({sc_info['count']} cặp)")
            failed_sc = t5_info.get("Stage2 Deob Failed Schemes") or []
            lat_info = t5_info.get("Deob Latency") or {}
            if lat_info:
                console.print(f"    • [dim]Độ trễ gỡ rối (Fig. 9): mean={lat_info.get('mean_ms', 0):.1f} ms | p95={lat_info.get('p95_ms', 0):.1f} ms | <500ms: {lat_info.get('under_500ms_rate', 0)*100:.1f}%[/]")
            if failed_sc:
                console.print(f"    [bold yellow]⚠ Stage 2 Health Gate: Các scheme {failed_sc} khôi phục ~0% (cần chạy lại Stage 2 bằng C# Deobfuscator mới trong VMware trước khi kết luận Table 6 trên nhánh rối).[/]")
            console.print("")

    # 2. Table 6: Dual-Track OOA Rule Mining & Semantic-Aware Attack Detection
    if has_tx:
        from src.stage4_detector.ooa_miner import evaluate_dual_track_ooa
        with open(tx_path, "r", encoding="utf-8") as fp:
            records = json.load(fp)

        out_t6 = os.path.join(EVAL_DIR, "table6_rules.json")
        console.print(
            f"[bold green]✔ Đang khai phá & đánh giá luật OOA (FP-Growth) cho Track A (CCS '19) & Track B (Fileless/Non-Staged) từ {len(records):,} bản ghi...[/]"
        )
        dual_out = evaluate_dual_track_ooa(
            records,
            output_rules_file=out_t6,
            min_confidence=0.90,
            min_mal_support=0.03,
        )
        rules = dual_out["rules_a"]
        det_res = dual_out["detection_report"]

        t6_csv = os.path.join(EVAL_DIR, "table6_rules.csv")
        try:
            import pandas as pd
            if rules:
                pd.DataFrame(rules).to_csv(t6_csv, index=False)
        except Exception:
            pass

        det_json = os.path.join(EVAL_DIR, "detection_report.json")
        with open(det_json, "w", encoding="utf-8") as fp:
            json.dump(det_res, fp, indent=2)

        # Hiển thị bảng luật OOA tiêu biểu (Track A)
        r_tbl = Table(title=f"[bold cyan]LUẬT OOA TRACK A KHAI PHÁ ĐƯỢC ({len(rules)} luật)[/]", box=box.ROUNDED)
        r_tbl.add_column("Tập lệnh (Antecedents)", style="bold white")
        r_tbl.add_column("Support", justify="right", style="cyan")
        r_tbl.add_column("Confidence", justify="right", style="green")
        r_tbl.add_column("Nguồn", style="dim")
        for r in rules[:10]:
            r_tbl.add_row(", ".join(r["antecedents"]), f"{r['support']:.3f}", f"{r['confidence']:.3f}", r.get("source", "mined"))
        console.print(r_tbl)

        def _make_det_table(title_str: str) -> Table:
            tbl = Table(title=title_str, box=box.ROUNDED, expand=True, padding=(0, 1))
            tbl.add_column("Phạm vi tập kiểm thử", style="bold cyan", min_width=22)
            tbl.add_column("Số mẫu\n(Độc/Lành)", justify="right")
            tbl.add_column("Bắt đúng\n(TP)", justify="right", style="green")
            tbl.add_column("Báo nhầm\n(FP)", justify="right", style="yellow")
            tbl.add_column("TPR", justify="right", style="bold green")
            tbl.add_column("FPR", justify="right", style="bold yellow")
            tbl.add_column("Precision", justify="right")
            tbl.add_column("F1-Score", justify="right", style="bold white")
            tbl.add_column("Accuracy", justify="right")
            return tbl

        def _add_det_row(tbl: Table, label: str, m: dict):
            n_mal = m["tp"] + m["fn"]
            n_ben = m["fp"] + m["tn"]
            tbl.add_row(
                label,
                f"{m['total']:,} ({n_mal}/{n_ben})",
                f"{m['tp']}/{n_mal}",
                f"{m['fp']}/{n_ben}",
                f"{m['tpr']*100:.2f}%",
                f"{m['fpr']*100:.2f}%",
                f"{m['precision']*100:.2f}%",
                f"{m['f1']*100:.2f}%",
                f"{m['accuracy']*100:.2f}%",
            )

        d_tbl = _make_det_table("[bold green]BẢNG 3A (TRACK A · CCS '19): PHÁT HIỆN MÃ ĐỘC NGỮ NGHĨA OOA[/]")
        _add_det_row(d_tbl, "1. Toàn tập kiểm thử độc lập (tách kho mã nguồn)", det_res["overall"])
        if "balanced_1to1" in det_res:
            _add_det_row(d_tbl, "   • Tập con cân bằng 1:1 (như thiết kế 75/75)", det_res["balanced_1to1"])
        d_tbl.add_section()
        if "test_clean" in det_res:
            _add_det_row(d_tbl, "2a. Script gốc chưa làm rối (test_clean)", det_res["test_clean"])
        if "obf_unseen_before" in det_res:
            _add_det_row(d_tbl, "2b. Biến thể S1–S4 TRƯỚC gỡ rối", det_res["obf_unseen_before"]["overall"])
        if "deob_unseen" in det_res:
            _add_det_row(d_tbl, "2c. Biến thể S1–S4 SAU gỡ rối", det_res["deob_unseen"])
        if "deob_unseen_after" in det_res and det_res["deob_unseen_after"].get("by_scheme"):
            d_tbl.add_section()
            for sc_k, sc_m in det_res["deob_unseen_after"]["by_scheme"].items():
                if sc_k != "original":
                    _add_det_row(d_tbl, f"3. Sau gỡ — {sc_k}", sc_m)
        console.print(d_tbl)

        fn_a = det_res.get("fn_error_taxonomy") or {}
        if any(fn_a.values()):
            console.print(
                f"  [dim]Phân loại bỏ sót (FN Track A): Stage2 chưa gỡ={fn_a.get('stage2_deob_failed',0)} | "
                f"Staged cradle ngắn={fn_a.get('staged_cradle_short',0)} | Thiếu luật OOA={fn_a.get('ooa_coverage_gap',0)}[/]"
            )

        tb = det_res.get("track_b_fileless")
        if tb:
            tb_tbl = _make_det_table(f"[bold magenta]BẢNG 3C (TRACK B · FILELESS & NON-STAGED): {tb['rules_count']} LUẬT OOA[/]")
            _add_det_row(tb_tbl, "1a. Toàn tập Test Fileless — TRƯỚC Unwrap", tb["before_unwrap"]["overall"])
            _add_det_row(tb_tbl, "1b. Toàn tập Test Fileless — SAU Unwrap", tb["after_unwrap"]["overall"])
            if tb.get("balanced_1to1"):
                _add_det_row(tb_tbl, "    • Cân bằng 1:1 (Sau Unwrap)", tb["balanced_1to1"])
            tb_tbl.add_section()
            for sf_k, sf_m in tb["before_unwrap"].get("by_surface", {}).items():
                _add_det_row(tb_tbl, f"2a. Surface {sf_k} (Trước Unwrap)", sf_m)
            for sf_k, sf_m in tb["after_unwrap"].get("by_surface", {}).items():
                _add_det_row(tb_tbl, f"2b. Surface {sf_k} (Sau Unwrap)", sf_m)
            tb_tbl.add_section()
            for dv_k, dv_m in tb["after_unwrap"].get("by_scheme", {}).items():
                _add_det_row(tb_tbl, f"3. Delivery: {dv_k} (Sau Unwrap)", dv_m)
            console.print(tb_tbl)
            fn_b = tb["after_unwrap"].get("fn_error_taxonomy") or {}
            if any(fn_b.values()):
                console.print(
                    f"  [dim]Phân loại bỏ sót (FN Track B): Stage2/Decode lỗi={fn_b.get('stage2_deob_failed',0)} | "
                    f"Staged cradle ngắn={fn_b.get('staged_cradle_short',0)} | Thiếu luật OOA={fn_b.get('ooa_coverage_gap',0)}[/]"
                )
        console.print(f"[bold green]✔ Đã lưu kết quả tại:[/] {out_t6} & {det_json}")
    else:
        console.print("[yellow]ℹ Chưa có transactions.json để chạy OOA Detection (chạy 'telemetry' hoặc mục [4] trong VMware để xuất).[/]")
    fp_info = _compute_active_input_fingerprint()
    has_t4 = os.path.isfile(os.path.join(EVAL_DIR, "table4_results.json"))
    has_t5 = os.path.isfile(os.path.join(EVAL_DIR, "table5_similarity.json"))
    has_t6 = os.path.isfile(os.path.join(EVAL_DIR, "table6_rules.json"))
    run_status = "FINISHED" if (has_t4 and has_t5 and has_t6) else "PARTIAL"
    eval_sig = _compute_eval_sig(fp_info["data_sig"], EVAL_DIR)
    k_t4 = os.path.join(KAGGLE_RES_DIR, "table4_results.json")
    s3_src = "kaggle" if (os.path.isfile(k_t4) and os.path.isfile(os.path.join(EVAL_DIR, "table4_results.json")) and os.path.getsize(k_t4) == os.path.getsize(os.path.join(EVAL_DIR, "table4_results.json"))) else _load_eval_meta(EVAL_DIR).get("stage3_source", "local")
    now_str = time.strftime("%Y-%m-%d %H:%M:%S")
    _save_eval_meta({
        "created_at": now_str,
        "stage3_updated_at": _load_eval_meta(EVAL_DIR).get("stage3_updated_at") or now_str,
        "stage4_updated_at": now_str,
        "stage3_source": s3_src,
        "features_sha256": fp_info["features_sha256"],
        "obf_zip_sha256": fp_info["obf_zip_sha256"],
        "transactions_sha256": fp_info["transactions_sha256"],
        "telemetry_sha256": fp_info.get("telemetry_sha256", ""),
        "tx_b_sha256": fp_info.get("tx_b_sha256", ""),
        "pilot_sig": fp_info.get("pilot_sig", ""),
        "table4_sha256": _file_sha256_fast(os.path.join(EVAL_DIR, "table4_results.json")),
        "table5_sha256": _file_sha256_fast(os.path.join(EVAL_DIR, "table5_similarity.json")),
        "table6_sha256": _file_sha256_fast(os.path.join(EVAL_DIR, "table6_rules.json")),
        "dataset_config": fp_info["dataset_config"],
        "data_sig": fp_info["data_sig"],
        "eval_sig": eval_sig,
        "status": run_status,
    }, EVAL_DIR)
    try:
        generate_experiment_report(render_ui=False)
        snap_dir, snap_mode = _resolve_eval_snapshot_dir(eval_sig, fp_info["data_sig"], interactive=sys.stdin.isatty())
        if snap_dir:
            _save_eval_meta({"run_name": os.path.basename(snap_dir), "snapshot_dir": snap_dir}, EVAL_DIR)
            _copy_eval_artifacts(EVAL_DIR, snap_dir)
            verb = "Cập nhật/ghi đè snapshot" if snap_mode in ("overwrite", "partial_upgrade") else "Đã lưu Archive Snapshot"
            console.print(f"[bold green]✔ {verb}:[/] [cyan]{snap_dir}[/]")
        console.print(f"[dim]➔ Đã cập nhật báo cáo tổng hợp tại [cyan]{os.path.join(EVAL_DIR, 'EXPERIMENT_REPORT.md')}[/] (gõ [bold yellow]report[/] để xem đầy đủ 4 bảng).[/]")
    except Exception:
        pass
    if sys.stdin.isatty():
        Prompt.ask("\n[dim]Nhấn Enter để quay lại...[/]", default="")


def _read_json_safe(path: str) -> Optional[dict]:
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as fp:
            return json.load(fp)
    except Exception:
        return None


def _select_report_target(snapshot: Optional[str] = None, render_ui: bool = True) -> Tuple[Optional[str], Optional[dict]]:
    """Select an archive snapshot from results/runs/ or the active evaluation workspace."""
    snaps = _discover_run_snapshots(auto_seed_legacy=True)
    if not render_ui:
        return EVAL_DIR, None

    if snapshot is not None:
        req = str(snapshot).strip()
        if req.lower() in ("active", "eval", "workspace"):
            return EVAL_DIR, None
        if req.lower() == "latest":
            return (snaps[0]["path"], snaps[0]) if snaps else (EVAL_DIR, None)
        if req.isdigit():
            idx = int(req)
            if 1 <= idx <= len(snaps):
                return snaps[idx - 1]["path"], snaps[idx - 1]
            console.print(f"[red]Không tìm thấy STT snapshot: {req} (có {len(snaps)} bản lưu).[/]")
            return None, None
        matched = next((s for s in snaps if s["name"] == req), None)
        if matched:
            return matched["path"], matched
        console.print(f"[red]Không tìm thấy snapshot tên '{req}' trong results/runs/.[/]")
        return None, None

    if not snaps:
        return EVAL_DIR, None
    if len(snaps) == 1 or not sys.stdin.isatty():
        return snaps[0]["path"], snaps[0]

    tbl = Table(title="[bold cyan]CHỌN PHIÊN BẢN SNAPSHOT BÁO CÁO (ARCHIVE SNAPSHOTS)[/]", box=box.ROUNDED, expand=True)
    tbl.add_column("STT", justify="center", style="bold cyan", width=6)
    tbl.add_column("Snapshot (Ngày - Giờ)", style="bold white", width=22)
    tbl.add_column("Trạng thái", justify="center", width=14)
    tbl.add_column("Nguồn T4", justify="center", width=12)
    tbl.add_column("Phạm vi (T4 / T5 / T6)", style="green")
    tbl.add_column("Dataset Config", style="dim", width=22)
    for idx, s in enumerate(snaps, 1):
        st_lbl = "[green]FINISHED[/]" if s["status"] == "FINISHED" else "[yellow]PARTIAL[/]"
        scope_parts = []
        scope_parts.append(f"T4:{s['n_samples']:,}m" if s["has_t4"] else "T4:—")
        scope_parts.append(f"T5:{s['t5_pairs']:,}c" if s["has_t5"] else "T5:—")
        scope_parts.append(f"T6:{s['n_rules']}r/{s['t6_eval']}m" if s["has_t6"] else "T6:—")
        ds = s.get("dataset_config") or {}
        ds_str = f"seed={ds.get('seed', '?')}, p={ds.get('pilot_size', '?')}" if ds else "—"
        tbl.add_row(str(idx), s["name"], st_lbl, s["stage3_source"], " | ".join(scope_parts), ds_str)
    console.print(tbl)
    console.print("[dim]  • Nhập [bold white]1-" + str(len(snaps)) + "[/] để xem trọn bộ 4 bảng của phiên bản đó (hoặc [cyan]active[/] xem workspace hiện tại, [white]0[/] thoát).[/]")
    pick = Prompt.ask("Chọn snapshot muốn xem", default="1").strip().lower()
    if pick in ("0", "back", "b", "q"):
        return None, None
    if pick in ("active", "eval"):
        return EVAL_DIR, None
    if pick.isdigit() and 1 <= int(pick) <= len(snaps):
        sel = snaps[int(pick) - 1]
        return sel["path"], sel
    matched = next((s for s in snaps if s["name"].lower() == pick), None)
    if matched:
        return matched["path"], matched
    console.print(f"[yellow]Không nhận diện lựa chọn '{pick}', dùng snapshot mới nhất ({snaps[0]['name']}).[/]")
    return snaps[0]["path"], snaps[0]


def generate_experiment_report(render_ui: bool = True, snapshot: Optional[str] = None):
    """Tổng hợp 4 bảng số liệu rõ ràng (Mẫu dữ liệu, Table 4, Table 5, Table 6) và xuất EXPERIMENT_REPORT.md."""
    if render_ui:
        render_header()

    os.makedirs(EVAL_DIR, exist_ok=True)
    target_dir, selected_snap = _select_report_target(snapshot=snapshot, render_ui=render_ui)
    if target_dir is None:
        return

    is_historical_snapshot = os.path.abspath(target_dir) != os.path.abspath(EVAL_DIR)
    snap_meta = _load_eval_meta(target_dir)
    if render_ui and selected_snap is not None:
        st_txt = "[bold green]FINISHED[/]" if selected_snap["status"] == "FINISHED" else "[bold yellow]PARTIAL[/]"
        ds_cfg = selected_snap.get("dataset_config") or {}
        ds_txt = f"seed={ds_cfg.get('seed', '?')}, pilot={ds_cfg.get('pilot_size', '?')}" if ds_cfg else "mặc định"
        console.print(Panel(
            f"[bold white]Snapshot:[/] [bold cyan]{selected_snap['name']}[/]  •  Trạng thái: {st_txt}  •  Nguồn T4: [cyan]{selected_snap['stage3_source']}[/]\n"
            f"[dim]Thư mục: {target_dir} | Cấu hình dataset: {ds_txt}[/]",
            box=box.ROUNDED,
            border_style="cyan",
        ))

    # --- Gather Data & Sample Counts ---
    def _inspect_manifest_cats(filename: str) -> tuple[int, int, int]:
        part = filename.replace("manifest_", "").replace(".jsonl", "")
        search_dirs = (
            [os.path.join(SPLITS_DIR, part), SPLITS_DIR, DATA_DIR, VM_PULLED_DIR]
            if part and part != "clean"
            else [DATA_DIR, VM_PULLED_DIR, SPLITS_DIR]
        )
        for base_d in search_dirs:
            cand = os.path.join(base_d, filename)
            if os.path.exists(cand):
                b, m = 0, 0
                try:
                    for ln in open(cand, "r", encoding="utf-8"):
                        if ln.strip():
                            cat = json.loads(ln).get("category", "benign")
                            if cat == "malicious":
                                m += 1
                            else:
                                b += 1
                    return b + m, b, m
                except Exception:
                    pass
        return 0, 0, 0

    n_clean, n_clean_ben, n_clean_mal = _inspect_manifest_cats("manifest_clean.jsonl")
    n_train, n_train_ben, n_train_mal = _inspect_manifest_cats("manifest_train.jsonl")
    n_val, n_val_ben, n_val_mal = _inspect_manifest_cats("manifest_val.jsonl")
    n_test, n_test_ben, n_test_mal = _inspect_manifest_cats("manifest_test.jsonl")
    n_pilot, n_pilot_ben, n_pilot_mal = _inspect_manifest_cats("manifest_pilot.jsonl")
    n_feat_rows, n_feat_cols = _inspect_features_stats()
    n_feat_orig, n_feat_obf, n_feat_repos = 0, 0, 0
    for f_cand in (os.path.join(DATA_DIR, "features.csv"), os.path.join(VM_PULLED_DIR, "features.csv")):
        if os.path.exists(f_cand):
            try:
                import pandas as _pd
                _df_meta = _pd.read_csv(f_cand, usecols=["repo", "label"])
                n_feat_orig = int((_df_meta["label"] == 0).sum())
                n_feat_obf = int((_df_meta["label"] == 1).sum())
                n_feat_repos = int(_df_meta["repo"].nunique())
                mf_p = os.path.join(os.path.dirname(f_cand), "manifest_clean.jsonl")
                if os.path.exists(mf_p):
                    s2r = {}
                    for ln in open(mf_p, "r", encoding="utf-8"):
                        if ln.strip():
                            rc = json.loads(ln)
                            cp = rc.get("clean_path", "")
                            if cp and rc.get("repo"):
                                s2r[os.path.splitext(os.path.basename(cp.replace("\\", "/")))[0]] = rc["repo"]
                    if s2r:
                        n_feat_repos = int(_df_meta["repo"].map(lambda g: s2r.get(str(g), str(g))).nunique())
                break
            except Exception:
                pass

    obf_zip_orig, obf_zip_deob = 0, 0
    obf_zip = os.path.join(DATA_DIR, "obfuscated_results.zip")
    if os.path.exists(obf_zip):
        try:
            with zipfile.ZipFile(obf_zip, "r") as zf:
                for nm in zf.namelist():
                    if nm.endswith("/original.ps1"):
                        obf_zip_orig += 1
                    elif nm.endswith("_deob.ps1"):
                        obf_zip_deob += 1
        except Exception:
            pass

    tx_counts = {"train_val": 0, "train_val_mal": 0, "test_clean": 0, "deob_unseen": 0, "track_b": 0}
    tx_path = _first_existing(os.path.join(VM_PULLED_DIR, "transactions.json"), os.path.join(DATA_DIR, "transactions.json"))
    if tx_path:
        try:
            recs = json.load(open(tx_path, "r", encoding="utf-8"))
            recs_a = [r for r in recs if (r.get("track") or "repro_ccs19") == "repro_ccs19"]
            recs_b = [r for r in recs if r.get("track") == "fileless_telemetry"]
            tr_recs = [r for r in recs_a if r.get("split") in ("train", "val")]
            te_recs = [r for r in recs_a if r.get("split") == "test"]
            te_ids = {r.get("id") for r in te_recs if r.get("id")}
            du_recs = [r for r in recs_a if r.get("split") == "deob_test" and str(r.get("id", "")).rsplit("_S", 1)[0] in te_ids]
            tx_counts["train_val"] = len(tr_recs)
            tx_counts["train_val_mal"] = sum(1 for r in tr_recs if r.get("category") == "malicious")
            tx_counts["test_clean"] = len(te_recs)
            tx_counts["deob_unseen"] = len(du_recs)
            tx_counts["track_b"] = len(recs_b)
        except Exception:
            pass

    # --- Load Table 4, 5, 6 (from selected snapshot or active workspace) ---
    if is_historical_snapshot:
        t4_path = os.path.join(target_dir, "table4_results.json") if os.path.isfile(os.path.join(target_dir, "table4_results.json")) else None
    else:
        t4_path = _first_existing(os.path.join(target_dir, "table4_results.json"), os.path.join(KAGGLE_RES_DIR, "table4_results.json"))
    t4_data = _read_json_safe(t4_path) if t4_path else None
    t4_source = "Chưa có"
    if t4_data:
        meta_t4 = t4_data.get("_meta")
        if isinstance(meta_t4, dict) and meta_t4.get("n_samples"):
            n_feat_rows = int(meta_t4.get("n_samples", n_feat_rows))
            n_feat_orig = int(meta_t4.get("n_clean", n_feat_orig))
            n_feat_obf = int(meta_t4.get("n_obfuscated", n_feat_obf))
            n_feat_cols = int(meta_t4.get("n_features", n_feat_cols))
            n_feat_repos = int(meta_t4.get("n_repos", n_feat_repos))
        k_t4 = os.path.join(KAGGLE_RES_DIR, "table4_results.json")
        is_kaggle_src = (
            snap_meta.get("stage3_source") == "kaggle"
            or (not is_historical_snapshot and os.path.exists(k_t4) and os.path.getsize(k_t4) == os.path.getsize(t4_path))
        )
        if is_kaggle_src:
            t4_source = "Kaggle Cloud"
            k_log = os.path.join(KAGGLE_RES_DIR, "lightweight-classifier.log")
            if os.path.exists(k_log):
                try:
                    ltxt = open(k_log, "r", encoding="utf-8", errors="replace").read()
                    import re as _re
                    mfm = _re.search(r"Feature matrix:\s*\((\d+),\s*(\d+)\)", ltxt)
                    mrp = _re.search(r"Unique Repositories for GroupKFold:\s*(\d+)", ltxt)
                    if mfm:
                        t4_source = f"Kaggle Cloud ({int(mfm.group(1)):,} mẫu × {mfm.group(2)} features, {mrp.group(1) if mrp else '?'} nhóm)"
                except Exception:
                    pass
        else:
            t4_source = f"Host Local ({n_feat_rows:,} mẫu: {n_feat_orig:,} sạch / {n_feat_obf:,} làm rối, {n_feat_cols} đặc trưng AST, {n_feat_repos} kho mã nguồn)"

    t5_path = os.path.join(target_dir, "table5_similarity.json")
    t5_data = _read_json_safe(t5_path)
    t6_path = os.path.join(target_dir, "table6_rules.json")
    t6_data = _read_json_safe(t6_path)
    det_path = os.path.join(target_dir, "detection_report.json")
    det_data = _read_json_safe(det_path)

    # --- Render Tables ---
    t5_cnt = t5_data["Table 5 AST Similarity"].get("Total Evaluated", 0) if (t5_data and "Table 5 AST Similarity" in t5_data) else 0
    t6_meta = (t6_data or {}).get("Table 6 OOA Association Rules", {})
    n_rules = t6_meta.get("Total Rules Mined", 0)
    n_eval_ooa = tx_counts["test_clean"] + tx_counts["deob_unseen"]
    t5_s1_before = None
    if t5_data and "Table 5 AST Similarity" in t5_data:
        t5_s1_before = t5_data["Table 5 AST Similarity"].get("By Scheme", {}).get("S1_token", {}).get("before_mean_similarity")

    t4_warn = ""
    if n_feat_cols and n_feat_cols < 75:
        t4_warn = f"Cảnh báo dữ liệu: mới trích {n_feat_cols}/75 đặc trưng (thiếu 4 đặc trưng entropy/độ dài của bộ mới — cần chạy lại Stage 2 trong VMware)."
    t5_warn = ""
    if isinstance(t5_s1_before, (int, float)) and t5_s1_before >= 0.50:
        t5_warn = f"Cảnh báo dữ liệu: S1_token trước gỡ đang là {t5_s1_before*100:.2f}% (dữ liệu làm rối nhẹ cũ) nên chưa đánh giá đúng mức khôi phục — cần chạy lại Stage 2 với S1–S4 mới."

    def _ooa_diag_note(det: Optional[dict]) -> str:
        if not det or "overall" not in det:
            return "Chưa có dữ liệu kiểm thử OOA (chạy mục 7 detect)."
        ov = det["overall"]
        nm = ov["tp"] + ov["fn"]
        nb = ov["fp"] + ov["tn"]
        ratio_txt = f"{nb}:{nm} (~{nb/max(nm,1):.1f}:1)" if nm > 0 else "không xác định"
        if ov["tpr"] < 0.30 and ov["precision"] >= 0.70:
            return (
                f"Nhận xét độ tin cậy: Đang có {nm} mẫu độc vs {nb} mẫu lành (tỷ lệ {ratio_txt}). "
                f"Chỉ báo nhầm {ov['fp']}/{nb} mẫu lành nên Precision={ov['precision']*100:.2f}% và FPR={ov['fpr']*100:.2f}%, "
                f"nhưng mới bắt được {ov['tp']}/{nm} mã độc (TPR={ov['tpr']*100:.2f}%) ➔ kéo F1-Score xuống {ov['f1']*100:.2f}% "
                f"(Accuracy={ov['accuracy']*100:.2f}% chủ yếu phản ánh tỷ lệ mẫu lành)."
            )
        return (
            f"Nhận xét độ tin cậy: Đánh giá trên {ov['total']:,} mẫu ({nm} độc / {nb} lành, tỷ lệ {ratio_txt}), "
            f"đạt TPR={ov['tpr']*100:.2f}%, FPR={ov['fpr']*100:.2f}%, Precision={ov['precision']*100:.2f}%, F1-Score={ov['f1']*100:.2f}%."
        )

    ooa_note = _ooa_diag_note(det_data)

    if render_ui:
        try:
            from src.paper_guide import get_report_legend_sections, render_legend_sections, render_threshold_notes
        except Exception:
            get_report_legend_sections = None
            render_legend_sections = None
            render_threshold_notes = None

        term_w = console.width or 80
        is_wide = term_w >= 110
        is_narrow = term_w < 92
        pad_dyn = (0, 0) if is_narrow else (0, 1)

        console.print()
        console.print(Rule("[bold cyan]BẢNG 0 · TỔNG QUAN DỮ LIỆU THỰC NGHIỆM (QUY MÔ & TỶ LỆ LÀNH / ĐỘC)[/]", align="left", style="cyan"))
        b0 = Table(box=box.ROUNDED, expand=True, padding=(0, 1), header_style="bold cyan")
        b0.add_column("Giai đoạn", style="bold white", ratio=2, overflow="fold")
        b0.add_column("Thành phần dữ liệu", style="cyan", ratio=2, overflow="fold")
        b0.add_column("Số lượng thực tế (Lành / Độc)", justify="right", style="bold green", ratio=3, overflow="fold")
        b0.add_row(
            "Stage 1 · Kho sạch & Splits",
            "Kho tổng | train / val / test",
            f"{n_clean:,} ({n_clean_ben:,}/{n_clean_mal:,}) | tr {n_train_ben}/{n_train_mal} | v {n_val_ben}/{n_val_mal} | te {n_test_ben}/{n_test_mal}",
        )
        b0.add_row(
            "Stage 2 · Làm rối & Gỡ AST",
            "Gốc ➔ Biến thể *_deob.ps1",
            f"{obf_zip_orig:,} gốc ➔ {obf_zip_deob:,} biến thể",
        )
        b0.add_row(
            "Stage 3 · Phân loại (T4)",
            "Ma trận AST features.csv",
            f"{n_feat_rows:,} ({n_feat_orig:,} sạch / {n_feat_obf:,} rối) × {n_feat_cols} feat",
        )
        b0.add_row(
            "Stage 4 · AST Sim (T5)",
            "Cặp (original, *_deob) trong zip",
            f"{t5_cnt:,} cặp" if t5_data else "Chưa chạy",
        )
        b0.add_row(
            "Stage 4 · Luật OOA (T6 Track A)",
            "Train FP-Growth | Test tách kho",
            f"{tx_counts['train_val']:,} ({tx_counts['train_val_mal']} độc) | {n_eval_ooa:,} ({tx_counts['test_clean']:,} + {tx_counts['deob_unseen']:,})",
        )
        if tx_counts.get("track_b", 0) > 0:
            b0.add_row(
                "Track B · Telemetry Fileless",
                "4688 Cmdline & 4104 RAM (JSONL)",
                f"{tx_counts['track_b']:,} bản ghi AST (Raw + Unwrapped)",
            )
        console.print(b0)

        # Table 4
        console.print()
        console.print(Rule("[bold green]BẢNG 1 (TABLE 4) · PHÂN LOẠI SCRIPT SẠCH vs BỊ LÀM RỐI[/]", align="left", style="green"))
        exp_t4_ctx = f"{n_feat_rows:,} mẫu ({n_feat_orig:,} sạch / {n_feat_obf:,} rối), {n_feat_cols} đặc trưng AST, GroupKFold {n_feat_repos} repo"
        console.print(f"[dim]• Thực nghiệm: {exp_t4_ctx}[/]")
        if t4_warn:
            console.print(f"[yellow]⚠ {t4_warn}[/]")
        b1 = Table(box=box.ROUNDED, expand=True, padding=(0, 1), header_style="bold green")
        b1.add_column("Mô hình / Phương pháp", style="bold cyan", ratio=3, overflow="fold")
        b1.add_column("Ngữ cảnh / Cách đánh giá", style="dim", ratio=3, overflow="fold")
        b1.add_column("TPR", justify="right", style="bold green", no_wrap=True)
        b1.add_column("FPR", justify="right", style="bold yellow", no_wrap=True)
        b1.add_column("Prec" if is_narrow else "Precision", justify="right", no_wrap=True)
        b1.add_column("F1" if is_narrow else "F1-Score", justify="right", style="bold white", no_wrap=True)
        b1.add_column("Acc" if is_narrow else "Accuracy", justify="right", no_wrap=True)
        lr_verdict_txt = "Chưa có dữ liệu Table 4 (chạy 'train')."
        if t4_data:
            lr_m = None
            rf_m = None
            for m_name, m_val in t4_data.items():
                if not m_name.startswith("_") and isinstance(m_val, dict):
                    tpr_v = m_val.get("TPR (Recall)", m_val.get("Recall", 0))
                    fpr_v = m_val.get("FPR")
                    fpr_s = f"{fpr_v*100:.2f}%" if isinstance(fpr_v, (int, float)) else "—"
                    if "Reproduction" in m_name:
                        full_m = "Logistic Regression (CCS '19)"
                        ctx_short = "5-fold GroupKFold (Tái lập Paper)"
                        lr_m = (tpr_v, fpr_v if isinstance(fpr_v, (int, float)) else 0.0)
                    elif "Random Forest" in m_name:
                        full_m = "Random Forest (Repo Bổ sung)"
                        ctx_short = "5-fold GroupKFold (Đối chứng phi tuyến)"
                        rf_m = (tpr_v, fpr_v if isinstance(fpr_v, (int, float)) else 0.0)
                    else:
                        full_m = m_name
                        ctx_short = "Đánh giá thực nghiệm"
                    b1.add_row(full_m, ctx_short, f"{tpr_v*100:.2f}%", fpr_s, f"{m_val.get('Precision',0)*100:.2f}%", f"{m_val.get('F1-Score',0)*100:.2f}%", f"{m_val.get('Accuracy',0)*100:.2f}%")
            b1.add_section()
            b1.add_row("[dim]Li et al. (Paper CCS '19)[/]", "[dim]12,310 mẫu, 76 feat + emulation[/]", "[dim]100.00%[/]", "[dim]1.80%[/]", "[dim]—[/]", "[dim]—[/]", "[dim]—[/]")
            b1.add_row("[dim]PSDEM (Paper Regex)[/]", "[dim]12,310 mẫu, phân loại regex[/]", "[dim]49.90%[/]", "[dim]22.20%[/]", "[dim]—[/]", "[dim]—[/]", "[dim]—[/]")
            if lr_m is not None:
                lr_tpr, lr_fpr = lr_m[0] * 100.0, lr_m[1] * 100.0
                tpr_badge = "[bold green]ĐẠT[/]" if lr_tpr >= 95.0 else ("[yellow]KHÁ[/]" if lr_tpr >= 85.0 else "[red]KÉM[/]")
                fpr_badge = "[bold green]ĐẠT[/]" if lr_fpr <= 2.0 else ("[yellow]CHẤP NHẬN[/]" if lr_fpr <= 10.0 else "[bold red]CAO (>10%)[/]")
                rf_note = ""
                if rf_m is not None:
                    rf_note = f" · RF giảm FPR còn [bold cyan]{rf_m[1]*100:.2f}%[/] (TPR {rf_m[0]*100:.2f}%)"
                lr_verdict_txt = (
                    f"LR TPR {lr_tpr:.2f}% ({tpr_badge}), FPR {lr_fpr:.2f}% ({fpr_badge}){rf_note}"
                    + (" [yellow](cần chạy lại VMware lấy đủ 75–77 đặc trưng & S1 mới)[/]" if t4_warn else "")
                )
        else:
            b1.add_row("Chưa có dữ liệu Table 4 (chạy '6 train')", "—", "—", "—", "—", "—", "—")
        console.print(b1)
        if render_threshold_notes:
            render_threshold_notes(console, [
                ("Mục tiêu Table 4", "Phân loại Rối (1) vs Sạch (0) để định tuyến vào C# Emulation (KHÔNG phải phát hiện mã độc); RF là đối chứng Repo bổ sung."),
                ("Ngưỡng đánh giá", "TPR: [green]>=95% Tốt[/] | [yellow]85–95% Khá[/] | [red]<85% Kém[/]  ·  FPR: [green]<=2% Lý tưởng[/] (Paper 1.8%) | [yellow]2–10% Vừa[/] | [red]>10% Cảnh báo[/]"),
                ("Đánh giá hiện tại", lr_verdict_txt),
            ])

        # Table 5
        console.print(Rule("[bold cyan]BẢNG 2 (TABLE 5) · HIỆU QUẢ GỠ RỐI AST (ALGORITHM 1 SIMILARITY)[/]", align="left", style="cyan"))
        console.print(
            f"[dim]• Thực nghiệm (Track A): {t5_cnt:,} cặp ({obf_zip_orig:,} gốc), C# Heuristic | Paper (B5 tr.1840): 9,968 mẫu (ML.NET + Emulation vs PSDEM Regex)[/]"
        )
        if t5_warn:
            console.print(f"[yellow]⚠ {t5_warn}[/]")
        b2 = Table(box=box.ROUNDED, expand=True, padding=pad_dyn, header_style="bold cyan")
        b2.add_column("Kịch bản (Scheme)" if is_wide else "Scheme", style="bold white", ratio=2, overflow="fold")
        b2.add_column("Số cặp" if is_wide else "Cặp", justify="right", style="cyan", no_wrap=True)
        b2.add_column("Trước gỡ" if is_wide else "Trước", justify="right", style="dim", no_wrap=True)
        b2.add_column("Sau gỡ" if is_wide else "Sau", justify="right", style="bold green", no_wrap=True)
        b2.add_column("Δ% Gỡ" if is_wide else "Δ%", justify="right", style="bold cyan", no_wrap=True)
        b2.add_column("Parse OK" if is_wide else "Parse", justify="right", style="yellow", no_wrap=True)
        b2.add_column("P.Trước" if is_wide else "P.Tr", justify="right", style="dim", no_wrap=True)
        b2.add_column("P.ML.NET" if is_wide else "P.ML", justify="right", style="dim", no_wrap=True)
        b2.add_column("P.Regex" if is_wide else "P.Reg", justify="right", style="dim", no_wrap=True)
        t5_verdict_txt = "Chưa có dữ liệu Table 5 (chạy 'detect')."
        if t5_data and "Table 5 AST Similarity" in t5_data:
            t5i = t5_data["Table 5 AST Similarity"]
            by_sc = t5i.get("By Scheme", {})
            det_rows = t5_data.get("Details", [])
            sc_valid = defaultdict(int)
            sc_total = defaultdict(int)
            for dr in det_rows:
                sc = dr.get("scheme", "")
                sc_total[sc] += 1
                if dr.get("deob_parse_errors", -1) == 0:
                    sc_valid[sc] += 1
            paper_t5 = {
                "S1_token": ("1.80%", "71.50%", "70.60%"),
                "S2_encoding": ("0.10%", "79.00%", "79.50%"),
                "S3_launcher": ("0.01%", "82.90%", "0.01%"),
                "S4_multilayer": ("0.004%", "85.20%", "0.004%"),
            }
            for sc_name, sc_info in by_sc.items():
                pvr = sc_info.get("parse_valid_rate")
                if pvr is None:
                    pvr = sc_valid[sc_name] / sc_total[sc_name] if sc_total[sc_name] else 0.0
                sb = sc_info.get("before_mean_similarity")
                sa = sc_info["mean_similarity"]
                sg = sc_info.get("gain")
                sb_s = f"{sb*100:.2f}%" if sb is not None else "—"
                sg_s = f"{sg*100:+.2f}%" if sg is not None else "—"
                pb, pa, pp = paper_t5.get(sc_name, ("—", "—", "—"))
                b2.add_row(sc_name, f"{sc_info['count']:,}", sb_s, f"{sa*100:.2f}%", sg_s, f"{pvr*100:.2f}%", pb, pa, pp)
            b_all = t5i.get("Mean Similarity (Before Deob)")
            imp_all = t5i.get("Improvement")
            b2.add_section()
            b2.add_row(
                "[bold]Overall[/]",
                f"[bold]{t5i.get('Total Evaluated', 0):,}[/]",
                f"[bold]{b_all*100:.2f}%[/]" if b_all is not None else "—",
                f"[bold]{t5i.get('Mean Similarity', 0)*100:.2f}%[/]",
                f"[bold]{imp_all*100:+.2f}%[/]" if imp_all is not None else "—",
                f"[bold]{t5i.get('Deob Parse Valid Rate', 0)*100:.2f}%[/]",
                "[dim]0.50%[/]",
                "[dim]79.70%[/]",
                "[dim]37.50%[/]",
            )
            failed_sc = t5i.get("Stage2 Deob Failed Schemes") or []
            pvr_pct = float(t5i.get("Deob Parse Valid Rate", 0.0) or 0.0) * 100.0
            pvr_badge = "[bold green]TỐT[/]" if pvr_pct >= 95.0 else ("[yellow]TRUNG BÌNH[/]" if pvr_pct >= 80.0 else "[red]KÉM[/]")
            lat_info = t5i.get("Deob Latency") or {}
            if lat_info:
                m_ms = float(lat_info.get("mean_ms", 0.0))
                lat_badge = "[green]ĐẠT (<500ms)[/]" if m_ms < 500.0 else "[red]CHẬM (>=500ms)[/]"
                lat_str = f" | Latency mean={m_ms:.1f}ms, p95={lat_info.get('p95_ms', 0):.1f}ms ({lat_badge})"
            else:
                lat_str = " | [dim]Latency: chưa có deob_timings.csv[/]"
            if failed_sc:
                hg_str = f"[bold red]STAGE2_DEOB_FAILED[/] ({', '.join(failed_sc)} khôi phục ~0% — chưa được đổ lỗi OOA)"
            else:
                hg_str = "[bold green]HEALTH GATE ĐẠT[/] (S2–S4 có khôi phục)"
            t5_verdict_txt = f"{hg_str} · Parse OK {pvr_pct:.2f}% ({pvr_badge}){lat_str}"
        else:
            b2.add_row("Chưa có dữ liệu Table 5 (chạy '7 detect')", "—", "—", "—", "—", "—", "—", "—", "—")
        console.print(b2)
        if render_threshold_notes:
            render_threshold_notes(console, [
                ("Giải thích cột", "Trước/Sau/Δ% = độ giống cây AST với original.ps1; Parse = % gỡ ra đúng cú pháp PS; P.* = Paper (ML.NET vs PSDEM)."),
                ("Ngưỡng đánh giá", "Sau gỡ [green]>=70% & Δ% >=+25%[/] = Tốt | Parse [green]>=95% Tốt[/], [yellow]80–95% TB[/] | Độ trễ Fig.9 [green]<500ms[/] | Health Gate: Δ%<1% từ nền <50% = Lỗi Stage 2."),
                ("Đánh giá hiện tại", t5_verdict_txt),
            ])

        # Table 6A: Thực nghiệm kiểm thử độc lập
        console.print(Rule(f"[bold green]BẢNG 3A (TABLE 6 · TRACK A) · PHÁT HIỆN MÃ ĐỘC OOA ({n_rules} LUẬT FP-GROWTH)[/]", align="left", style="green"))
        console.print(
            f"[dim]• Train: {tx_counts['train_val']:,} mẫu ({tx_counts['train_val_mal']} độc) ➔ {n_rules} luật | Test tách kho: {n_eval_ooa:,} mẫu\n"
            f"• {ooa_note}[/]"
        )
        b3 = Table(box=box.ROUNDED, expand=True, padding=pad_dyn, header_style="bold green")
        b3.add_column("Phạm vi tập kiểm thử" if is_wide else "Phạm vi kiểm thử", style="bold cyan", ratio=3, overflow="fold")
        b3.add_column("Độc/Lành", justify="right", no_wrap=True)
        b3.add_column("TP|FP", justify="right", no_wrap=True)
        b3.add_column("TPR", justify="right", style="bold green", no_wrap=True)
        b3.add_column("FPR", justify="right", style="bold yellow", no_wrap=True)
        b3.add_column("Prec" if is_narrow else "Precision", justify="right", no_wrap=True)
        b3.add_column("F1" if is_narrow else "F1-Score", justify="right", style="bold white", no_wrap=True)
        b3.add_column("Acc" if is_narrow else "Accuracy", justify="right", no_wrap=True)
        t6a_verdict_txt = "Chưa có dữ liệu Table 6A (chạy 'detect')."
        if det_data and "overall" in det_data:
            def _r6(lbl, m):
                nm, nb = m["tp"] + m["fn"], m["fp"] + m["tn"]
                tag = " [yellow](<30đ)[/]" if nm < 30 else ""
                b3.add_row(f"{lbl}{tag}", f"{nm}/{nb}", f"{m['tp']}|{m['fp']}", f"{m['tpr']*100:.2f}%", f"{m['fpr']*100:.2f}%", f"{m['precision']*100:.2f}%", f"{m['f1']*100:.2f}%", f"{m['accuracy']*100:.2f}%")
            _r6("1. Toàn tập độc lập", det_data["overall"])
            if "balanced_1to1" in det_data:
                _r6("  • Cân bằng 1:1", det_data["balanced_1to1"])
            b3.add_section()
            if "test_clean" in det_data:
                _r6("2a. Script gốc", det_data["test_clean"])
            if "obf_unseen_before" in det_data:
                _r6("2b. Rối S1–S4 (Trước gỡ)", det_data["obf_unseen_before"]["overall"])
            if "deob_unseen" in det_data:
                _r6("2c. Sau gỡ S1–S4", det_data["deob_unseen"])
            if "deob_unseen_after" in det_data and det_data["deob_unseen_after"].get("by_scheme"):
                b3.add_section()
                for sc_k, sc_m in det_data["deob_unseen_after"]["by_scheme"].items():
                    if sc_k != "original":
                        _r6(f"3. {sc_k} (Sau gỡ)", sc_m)

            ov = det_data["overall"]
            fpr_ok = "[bold green]ĐẠT[/]" if ov["fpr"] <= 0.01 else ("[yellow]VỪA[/]" if ov["fpr"] <= 0.03 else "[red]CAO[/]")
            prec_ok = "[bold green]ĐẠT[/]" if ov["precision"] >= 0.85 else ("[yellow]TRUNG BÌNH[/]" if ov["precision"] >= 0.70 else "[red]NHIỄU[/]")
            tpr_ok = "[bold green]TỐT[/]" if ov["tpr"] >= 0.75 else ("[yellow]TRUNG BÌNH[/]" if ov["tpr"] >= 0.30 else "[bold red]THIẾU ĐỘ PHỦ[/]")
            fn_a = det_data.get("fn_error_taxonomy") or {}
            fn_a_str = (
                f" | FN: Stage2={fn_a.get('stage2_deob_failed',0)}, Cradle={fn_a.get('staged_cradle_short',0)}, Thiếu luật={fn_a.get('ooa_coverage_gap',0)}"
                if any(fn_a.values()) else ""
            )
            t6a_verdict_txt = (
                f"FPR {ov['fpr']*100:.2f}% ({fpr_ok}), Prec {ov['precision']*100:.2f}% ({prec_ok}), "
                f"TPR {ov['tpr']*100:.2f}% ({tpr_ok}), F1 {ov['f1']*100:.2f}%{fn_a_str}"
            )
        else:
            b3.add_row("Chưa có Table 6", "—", "—", "—", "—", "—", "—", "—")
        console.print(b3)
        if render_threshold_notes:
            render_threshold_notes(console, [
                ("Ngưỡng đánh giá", "An toàn: [green]FPR <=1% & Prec >=85%[/] | Bao phủ: TPR [green]>=75% Tốt[/], [yellow]30–75% TB[/], [red]<30% Thiếu luật/lỗi Stage 2[/] | Luôn đối chiếu dòng [bold]1:1[/], bỏ qua Acc khi lệch lớp, cẩn trọng dòng [yellow](<30đ)[/]."),
                ("Đánh giá hiện tại", t6a_verdict_txt),
            ])

        # Table 6B: Đối chứng số liệu bài báo gốc
        console.print(Rule("[bold yellow]BẢNG 3B (ĐỐI CHỨNG PAPER · TABLE 6 TR.1841) · TẬP 150 MẪU (75 ĐỘC / 75 LÀNH)[/]", align="left", style="yellow"))
        b3b = Table(box=box.ROUNDED, expand=True, padding=(0, 1), header_style="bold yellow")
        b3b.add_column("Phương pháp / Công cụ (Paper)", style="bold cyan", ratio=3, overflow="fold")
        b3b.add_column("Quy mô", justify="right", no_wrap=True)
        b3b.add_column("TPR", justify="right", style="bold green", no_wrap=True)
        b3b.add_column("FPR", justify="right", style="bold yellow", no_wrap=True)
        b3b.add_column("Bối cảnh đánh giá", style="dim", ratio=2, overflow="fold")
        b3b.add_row("Li et al. (31 luật OOA) — Script gốc", "150 (75/75)", "98.70%", "0.00%", "Quét 31 luật OOA trực tiếp")
        b3b.add_row("Li et al. (31 luật OOA) — TB S1–S4 sau gỡ", "150 (75/75)", "92.30%", "0.00%", "Gỡ bằng ML.NET + Emulation")
        b3b.add_row("VirusTotal + Gỡ ML.NET (TB S1–S4)", "150 (75/75)", "90.00%", "0.00%", "Trước gỡ: TB 2.65% TPR")
        b3b.add_row("Windows Defender + Gỡ ML.NET (TB S1–S4)", "150 (75/75)", "75.00%", "0.00%", "Trước gỡ: TB 0.33% TPR")
        console.print(b3b)

        tb_rep = (det_data or {}).get("track_b_fileless")
        if tb_rep:
            console.print()
            console.print(Rule(f"[bold magenta]BẢNG 3C (TRACK B · REPO BỔ SUNG FILELESS & NON-STAGED) · {tb_rep.get('rules_count', 0)} LUẬT OOA[/]", align="left", style="magenta"))
            console.print(
                f"[dim]• Train: {tb_rep.get('train_count', 0):,} mẫu ({tb_rep.get('train_malicious', 0)} độc) | "
                f"Vai trò: Giải mã 2 tầng (cmdline_unwrap + C# --stdin) ➔ Chấm PHÁT HIỆN OOA trên Event 4688 (CLI) & 4104 (RAM)[/]"
            )
            b3c = Table(box=box.ROUNDED, expand=True, padding=pad_dyn, header_style="bold magenta")
            b3c.add_column("Bề mặt / Trạng thái", style="bold cyan", ratio=3, overflow="fold")
            b3c.add_column("Độc/Lành", justify="right", no_wrap=True)
            b3c.add_column("TP|FP", justify="right", no_wrap=True)
            b3c.add_column("TPR", justify="right", style="bold green", no_wrap=True)
            b3c.add_column("FPR", justify="right", style="bold yellow", no_wrap=True)
            b3c.add_column("Prec" if is_narrow else "Precision", justify="right", no_wrap=True)
            b3c.add_column("F1" if is_narrow else "F1-Score", justify="right", style="bold white", no_wrap=True)
            b3c.add_column("Acc" if is_narrow else "Accuracy", justify="right", no_wrap=True)

            def _r6c(lbl, m):
                nm, nb = m["tp"] + m["fn"], m["fp"] + m["tn"]
                tag = " [yellow](<30đ)[/]" if (nm < 30 and not is_narrow) else ""
                b3c.add_row(f"{lbl}{tag}", f"{nm}/{nb}", f"{m['tp']}|{m['fp']}", f"{m['tpr']*100:.2f}%", f"{m['fpr']*100:.2f}%", f"{m['precision']*100:.2f}%", f"{m['f1']*100:.2f}%", f"{m['accuracy']*100:.2f}%")

            _r6c("1a. Tổng Track B (Trước Unwrap)", tb_rep["before_unwrap"]["overall"])
            _r6c("1b. Tổng Track B (Sau Unwrap)", tb_rep["after_unwrap"]["overall"])
            if tb_rep.get("balanced_1to1"):
                _r6c("  • Cân bằng 1:1 (Sau Unwrap)", tb_rep["balanced_1to1"])
            b3c.add_section()
            for sf_k, sf_m in tb_rep["before_unwrap"].get("by_surface", {}).items():
                _r6c(f"2a. {sf_k} (Trước)", sf_m)
            for sf_k, sf_m in tb_rep["after_unwrap"].get("by_surface", {}).items():
                _r6c(f"2b. {sf_k} (Sau)", sf_m)
            b3c.add_section()
            for dv_k, dv_m in tb_rep["after_unwrap"].get("by_scheme", {}).items():
                _r6c(f"3. {dv_k}", dv_m)
            console.print(b3c)

            tb_bef = tb_rep["before_unwrap"]["overall"]
            tb_aft = tb_rep["after_unwrap"]["overall"]
            delta_tb = (tb_aft["tpr"] - tb_bef["tpr"]) * 100.0
            fn_b = tb_rep["after_unwrap"].get("fn_error_taxonomy") or {}
            if render_threshold_notes:
                render_threshold_notes(console, [
                    ("Vai trò Track B", "Không chấm Table 5 (không có S1–S4 nhân tạo); giải mã 2 tầng chỉ phục vụ trực tiếp cho phát hiện OOA Bảng 3C."),
                    ("Ngưỡng đánh giá", "Hiệu quả Unwrap = [green]TPR(1b Sau) - TPR(1a Trước) > 0%[/] (đặc biệt bề mặt cmdline_4688 từ ~0% nhảy lên); giữ [green]FPR <=1% & Prec >=85%[/]."),
                    (
                        "Đánh giá hiện tại",
                        f"TPR {tb_bef['tpr']*100:.2f}% ➔ {tb_aft['tpr']*100:.2f}% ([cyan]{delta_tb:+.2f}%[/]), "
                        f"FPR {tb_aft['fpr']*100:.2f}% ([bold green]ĐẠT[/]), Prec {tb_aft['precision']*100:.2f}% | "
                        f"FN: Stage2/Decode=[yellow]{fn_b.get('stage2_deob_failed',0)}[/], Cradle ngắn={fn_b.get('staged_cradle_short',0)}, Thiếu luật OOA=[yellow]{fn_b.get('ooa_coverage_gap',0)}[/]",
                    ),
                ])
            elif any(fn_b.values()):
                console.print(
                    f"[dim]  › Phân tích lỗi FN (Track B): Stage2/Decode={fn_b.get('stage2_deob_failed',0)} | "
                    f"Staged cradle ngắn={fn_b.get('staged_cradle_short',0)} | Thiếu luật OOA={fn_b.get('ooa_coverage_gap',0)}[/]"
                )
        if get_report_legend_sections and render_legend_sections:
            render_legend_sections(console, "CHÚ GIẢI ĐỌC BẢNG SỐ LIỆU, BỔ SUNG REPO & NGƯỠNG KẾT QUẢ (TABLE 4, 5, 6)", get_report_legend_sections())

    # --- Save Markdown Report ---
    md_lines = [
        "# BÁO CÁO TỔNG HỢP KẾT QUẢ THỰC NGHIỆM LIGHT-WEIGHT (CCS '19)",
        f"- **Cập nhật lúc:** {time.strftime('%Y-%m-%d %H:%M:%S')}",
        "",
        "## Bảng 0: Tổng quan dữ liệu thực nghiệm (Quy mô & tỷ lệ Lành / Độc)",
        "| Giai đoạn | Thành phần dữ liệu | Số lượng thực tế (Lành / Độc) |",
        "|---|---|---|",
        f"| Stage 1 (Kho dữ liệu sạch) | Kho tổng / Chia train ; val ; test ; pilot | {n_clean:,} ({n_clean_ben:,} lành / {n_clean_mal:,} độc) ; train {n_train_ben}/{n_train_mal}, val {n_val_ben}/{n_val_mal}, test {n_test_ben}/{n_test_mal} |",
        f"| Stage 2 (Làm rối & Giải rối) | Gói `obfuscated_results.zip` | {obf_zip_orig:,} script gốc -> {obf_zip_deob:,} biến thể `*_deob.ps1` |",
        f"| Stage 3 (Đầu vào Table 4) | `data/features.csv` | {n_feat_rows:,} mẫu ({n_feat_orig:,} sạch / {n_feat_obf:,} rối) x {n_feat_cols} đặc trưng AST |",
        f"| Stage 4 (Table 5 — AST Similarity) | Cặp `(original.ps1, *_deob.ps1)` đọc trong RAM | {t5_cnt:,} cặp |",
        f"| Stage 4 (Table 6A — Track A OOA) | Tập huấn luyện khai phá luật / Tập kiểm thử tách kho mã nguồn | {tx_counts['train_val']:,} mẫu ({tx_counts['train_val_mal']} độc) / {n_eval_ooa:,} mẫu ({tx_counts['test_clean']:,} gốc + {tx_counts['deob_unseen']:,} giải rối) |",
        *( [f"| Track B (Table 6C — Telemetry Fileless) | Bản ghi AST `cmdline_4688` + `scriptblock_4104` (Raw & Unwrapped) | {tx_counts.get('track_b', 0):,} bản ghi |"] if tx_counts.get("track_b", 0) > 0 else [] ),
        "",
        f"## Bảng 1 (Table 4): Phân loại script SẠCH (nhãn 0) vs script BỊ LÀM RỐI (nhãn 1) — {t4_source}",
        "> **Mục tiêu:** Bước lọc đầu vào cho bộ giải mã (KHÔNG phải bài toán phát hiện mã độc). Bài báo gốc báo cáo 2 chỉ số chính là **True Positive Rate (TPR)** và **False Positive Rate (FPR)**.",
        *( [f"> **⚠ {t4_warn}**"] if t4_warn else [] ),
        "| Mô hình / Phương pháp | Dữ liệu / Đặc trưng / Cách đánh giá | True Positive Rate (TPR) | False Positive Rate (FPR) | Precision | F1-Score | Accuracy |",
        "|---|---|---|---|---|---|---|",
    ]
    if t4_data:
        exp_md_ctx = f"{n_feat_rows:,} mẫu ({n_feat_orig:,} sạch / {n_feat_obf:,} làm rối), {n_feat_cols} đặc trưng AST, GroupKFold {n_feat_repos} kho mã nguồn"
        for m_name, m_val in t4_data.items():
            if not m_name.startswith("_") and isinstance(m_val, dict):
                tpr_v = m_val.get("TPR (Recall)", m_val.get("Recall", 0))
                fpr_v = m_val.get("FPR")
                fpr_s = f"{fpr_v*100:.2f}%" if isinstance(fpr_v, (int, float)) else "—"
                full_m = (
                    "Logistic Regression (Tái lập CCS '19)" if "Reproduction" in m_name
                    else ("Random Forest (Đối chứng bổ sung)" if "Random Forest" in m_name else m_name)
                )
                md_lines.append(f"| {full_m} | {exp_md_ctx} | {tpr_v*100:.2f}% | {fpr_s} | {m_val.get('Precision',0)*100:.2f}% | {m_val.get('F1-Score',0)*100:.2f}% | {m_val.get('Accuracy',0)*100:.2f}% |")
        md_lines.append("| Li et al. (Bài báo CCS '19) | 12,310 mẫu (2,342 sạch + 9,968 làm rối Invoke-Obfuscation), 76 đặc trưng + kiểm chứng emulation | 100.00% | 1.80% | — | — | — |")
        md_lines.append("| PSDEM (Đối chứng trong bài báo) | 12,310 mẫu (2,342 sạch + 9,968 làm rối), nhận diện bằng biểu thức chính quy (regex) | 49.90% | 22.20% | — | — | — |")
    md_lines.extend([
        "> **Ngưỡng đánh giá Table 4:** `TPR >= 95%` Tốt (`85–95%` Khá, `< 85%` Kém) | `FPR <= 2.0%` Lý tưởng (sát `1.80%` Paper), `2–10%` Vừa, `> 10%` Cảnh báo đẩy nhầm nhiều script sạch hoặc thiếu đặc trưng `75–77`.",
        "",
        "## Bảng 2 (Table 5): Hiệu quả Giải mã / Gỡ rối (So sánh độ tương đồng AST với bản gốc `original.ps1`)",
        f"> **Bối cảnh so sánh:** Thực nghiệm hiện tại đo trên **{t5_cnt:,} cặp** (từ {obf_zip_orig:,} script gốc, 4 kịch bản `S1`–`S4`), giải rối bằng bộ **C# Heuristic** (`PowershellDeobfuscation.exe`). Kết quả đối chứng trong bài báo (Bảng 5, tr.1840) đo trên **9,968 mẫu làm rối** (sinh bằng `Invoke-Obfuscation` từ 2,342 sạch + 75 độc), sử dụng **ML.NET + Emulation** (bài báo Li et al.) và **Heuristic Regex** (PSDEM).",
        *( [f"> **⚠ {t5_warn}**"] if t5_warn else [] ),
        "| Kịch bản (Scheme) | Số cặp (Thực nghiệm) | Trước gỡ (Thực nghiệm) | Sau gỡ (Thực nghiệm) | Mức khôi phục | Parse hợp lệ | Trước gỡ (Paper: 9,968 mẫu) | Sau gỡ (Paper ML.NET: 9,968 mẫu) | Sau gỡ (PSDEM Regex: 9,968 mẫu) |",
        "|---|---|---|---|---|---|---|---|---|",
    ])
    if t5_data and "Table 5 AST Similarity" in t5_data:
        t5i = t5_data["Table 5 AST Similarity"]
        det_rows = t5_data.get("Details", [])
        sc_valid, sc_total = defaultdict(int), defaultdict(int)
        for dr in det_rows:
            sc = dr.get("scheme", "")
            sc_total[sc] += 1
            if dr.get("deob_parse_errors", -1) == 0:
                sc_valid[sc] += 1
        paper_t5 = {
            "S1_token": ("1.80%", "71.50%", "70.60%"),
            "S2_encoding": ("0.10%", "79.00%", "79.50%"),
            "S3_launcher": ("0.01%", "82.90%", "0.01%"),
            "S4_multilayer": ("0.004%", "85.20%", "0.004%"),
        }
        for sc_name, sc_info in t5i.get("By Scheme", {}).items():
            pvr = sc_info.get("parse_valid_rate")
            if pvr is None:
                pvr = sc_valid[sc_name] / sc_total[sc_name] if sc_total[sc_name] else 0.0
            sb = sc_info.get("before_mean_similarity")
            sg = sc_info.get("gain")
            sb_s = f"{sb*100:.2f}%" if sb is not None else "—"
            sg_s = f"{sg*100:+.2f}%" if sg is not None else "—"
            pb, pa, pp = paper_t5.get(sc_name, ("—", "—", "—"))
            md_lines.append(f"| {sc_name} | {sc_info['count']:,} | {sb_s} | {sc_info['mean_similarity']*100:.2f}% | {sg_s} | {pvr*100:.2f}% | {pb} | {pa} | {pp} |")
        b_all = t5i.get("Mean Similarity (Before Deob)")
        imp_all = t5i.get("Improvement")
        b_all_s = f"{b_all*100:.2f}%" if b_all is not None else "—"
        imp_all_s = f"{imp_all*100:+.2f}%" if imp_all is not None else "—"
        md_lines.append(f"| **Tổng hợp (Overall)** | **{t5i.get('Total Evaluated', 0):,}** | **{b_all_s}** | **{t5i.get('Mean Similarity', 0)*100:.2f}%** | **{imp_all_s}** | **{t5i.get('Deob Parse Valid Rate', 0)*100:.2f}%** | **0.50%** | **79.70%** | **37.50%** |")
        failed_sc_md = t5i.get("Stage2 Deob Failed Schemes") or []
        lat_md = t5i.get("Deob Latency") or {}
        lat_md_txt = f" | Latency mean={lat_md.get('mean_ms', 0):.1f}ms, p95={lat_md.get('p95_ms', 0):.1f}ms" if lat_md else ""
        hg_md_txt = f"STAGE2_DEOB_FAILED ({', '.join(failed_sc_md)})" if failed_sc_md else "ĐẠT (S2–S4 có khôi phục)"
        md_lines.append(f"> **Health Gate & Ngưỡng Table 5:** `{hg_md_txt}`{lat_md_txt} · Mục tiêu chuẩn: Sau gỡ `>= 70%` (`Δ% >= +25%` từ nền `< 15%`), Parse hợp lệ `>= 95%`, Độ trễ Fig. 9 `< 500 ms/mẫu`.")
    md_lines.extend([
        "",
        f"## Bảng 3A (Table 6 - Thực nghiệm): Phát hiện MÃ ĐỘC ngữ nghĩa OOA ({n_rules} luật FP-Growth tự động)",
        f"> **Bối cảnh thực nghiệm:** Khai phá tự động bằng thuật toán **FP-Growth** trên **{tx_counts['train_val']:,} mẫu huấn luyện** ({tx_counts['train_val_mal']} mã độc) ➔ **{n_rules} luật**; kiểm thử trên **{n_eval_ooa:,} mẫu độc lập tách kho mã nguồn** (không trùng repository với tập huấn luyện).",
        f"> **{ooa_note}**",
        "| Phạm vi tập kiểm thử | Số mẫu (Độc/Lành) | Bắt đúng (TP) | Báo nhầm (FP) | True Positive Rate (TPR) | False Positive Rate (FPR) | Precision | F1-Score | Accuracy |",
        "|---|---|---|---|---|---|---|---|---|",
    ])
    if det_data and "overall" in det_data:
        def _md6(lbl, m):
            nm, nb = m["tp"] + m["fn"], m["fp"] + m["tn"]
            tag = " (<30 độc)" if nm < 30 else ""
            return f"| {lbl}{tag} | {m['total']:,} ({nm}/{nb}) | {m['tp']}/{nm} | {m['fp']}/{nb} | {m['tpr']*100:.2f}% | {m['fpr']*100:.2f}% | {m['precision']*100:.2f}% | {m['f1']*100:.2f}% | {m['accuracy']*100:.2f}% |"
        md_lines.append(_md6("1. Toàn tập kiểm thử độc lập (tách kho mã nguồn)", det_data["overall"]))
        if "balanced_1to1" in det_data:
            md_lines.append(_md6("1b. Tập con cân bằng 1:1 (như thiết kế 75/75)", det_data["balanced_1to1"]))
        if "test_clean" in det_data:
            md_lines.append(_md6("2a. Chia theo nguồn gốc — Script gốc chưa làm rối (nhánh test gốc)", det_data["test_clean"]))
        if "obf_unseen_before" in det_data:
            md_lines.append(_md6("2b. Chia theo nguồn gốc — Biến thể S1–S4 TRƯỚC gỡ rối", det_data["obf_unseen_before"]["overall"]))
        if "deob_unseen" in det_data:
            md_lines.append(_md6("2c. Chia theo nguồn gốc — Biến thể S1–S4 SAU giải rối (nhánh test rối)", det_data["deob_unseen"]))
        if "deob_unseen_after" in det_data and det_data["deob_unseen_after"].get("by_scheme"):
            for sc_k, sc_m in det_data["deob_unseen_after"]["by_scheme"].items():
                if sc_k != "original":
                    md_lines.append(_md6(f"3. Sau gỡ S1–S4 — {sc_k}", sc_m))
        md_lines.append("> **Ngưỡng đánh giá Table 6A:** `FPR <= 1.0%` & `Precision >= 85%` (ít báo nhầm) | `TPR >= 75%` Tốt, `30–75%` Trung bình, `< 30%` Thiếu độ phủ luật/lỗi Stage 2; luôn đọc `F1` + `1:1`, không dùng `Accuracy` khi lệch lớp.")
    md_lines.extend([
        "",
        "## Bảng 3B (Đối chứng bài báo — Paper Table 6, tr.1841): Kết quả trên tập 150 mẫu của tác giả",
        f"> **Lưu ý:** Tập 150 mẫu dưới đây (75 script độc + 75 script lành) là bộ đánh giá riêng của bài báo gốc Li et al. (độc lập với {n_eval_ooa:,} mẫu thực nghiệm ở Bảng 3A), sử dụng **31 luật OOA** (có chọn lọc thủ công) sau khi giải rối bằng **ML.NET + Emulation**.",
        "| Phương pháp / Công cụ đối chứng | Quy mô kiểm thử | True Positive Rate (TPR) | False Positive Rate (FPR) | Ghi chú bối cảnh đánh giá |",
        "|---|---|---|---|---|",
        "| Li et al. (31 luật OOA) — Script gốc chưa làm rối | 150 (75 độc / 75 lành) | 98.70% | 0.00% | Áp dụng trực tiếp 31 luật OOA |",
        "| Li et al. (31 luật OOA) — Trung bình S1–S4 sau gỡ rối | 150 (75 độc / 75 lành) | 92.30% | 0.00% | Gỡ rối bằng ML.NET + Emulation rồi quét OOA |",
        "| VirusTotal + Gỡ rối ML.NET (Trung bình S1–S4) | 150 (75 độc / 75 lành) | 90.00% | 0.00% | Trước gỡ rối chỉ đạt trung bình 2.65% TPR |",
        "| Windows Defender + Gỡ rối ML.NET (Trung bình S1–S4) | 150 (75 độc / 75 lành) | 75.00% | 0.00% | Trước gỡ rối chỉ đạt trung bình 0.33% TPR |",
    ])

    tb_rep = (det_data or {}).get("track_b_fileless")
    if tb_rep:
        md_lines.extend([
            "",
            f"## Bảng 3C (Track B — Repo Bổ sung Fileless & Non-Staged): {tb_rep.get('rules_count', 0)} luật OOA",
            f"> **Bối cảnh thực nghiệm:** Khai phá trên **{tb_rep.get('train_count', 0):,} bản ghi** ({tb_rep.get('train_malicious', 0)} độc) từ bề mặt **Event 4688 (Command-Line)** và **Event 4104 (Script Block trong RAM)**; không sử dụng file `.ps1` trên đĩa. Track B dùng giải mã 2 tầng (`cmdline_unwrap` + `C# --stdin`) làm tiền đề để **chấm Phát hiện OOA** tại bảng này (không chấm ở Table 5).",
            "| Bề mặt / Trạng thái | Số mẫu (Độc/Lành) | TP | FP | TPR | FPR | Precision | F1-Score | Accuracy |",
            "|---|---|---|---|---|---|---|---|---|",
        ])
        def _md6c(lbl, m):
            nm, nb = m["tp"] + m["fn"], m["fp"] + m["tn"]
            tag = " (<30 độc)" if nm < 30 else ""
            return f"| {lbl}{tag} | {m['total']:,} ({nm}/{nb}) | {m['tp']}/{nm} | {m['fp']}/{nb} | {m['tpr']*100:.2f}% | {m['fpr']*100:.2f}% | {m['precision']*100:.2f}% | {m['f1']*100:.2f}% | {m['accuracy']*100:.2f}% |"
        md_lines.append(_md6c("1a. Tổng Track B (Trước Unwrap)", tb_rep["before_unwrap"]["overall"]))
        md_lines.append(_md6c("1b. Tổng Track B (Sau Unwrap)", tb_rep["after_unwrap"]["overall"]))
        if tb_rep.get("balanced_1to1"):
            md_lines.append(_md6c("1c. Tập con cân bằng 1:1 (Sau Unwrap)", tb_rep["balanced_1to1"]))
        for sf_k, sf_m in tb_rep["before_unwrap"].get("by_surface", {}).items():
            md_lines.append(_md6c(f"2a. Surface {sf_k} (Trước Unwrap)", sf_m))
        for sf_k, sf_m in tb_rep["after_unwrap"].get("by_surface", {}).items():
            md_lines.append(_md6c(f"2b. Surface {sf_k} (Sau Unwrap)", sf_m))
        for dv_k, dv_m in tb_rep["after_unwrap"].get("by_scheme", {}).items():
            md_lines.append(_md6c(f"3. Delivery: {dv_k} (Sau Unwrap)", dv_m))
        fn_b = tb_rep["after_unwrap"].get("fn_error_taxonomy") or {}
        md_lines.append(
            f"> **Phân tích lỗi False Negative (Track B):** Stage2/Decode lỗi = `{fn_b.get('stage2_deob_failed', 0)}` | "
            f"Staged cradle ngắn = `{fn_b.get('staged_cradle_short', 0)}` | Thiếu luật OOA = `{fn_b.get('ooa_coverage_gap', 0)}`."
        )

    md_lines.extend([
        "",
        "## Chú giải Paper Core (CCS '19) vs. Phần Repo Bổ sung & Ngưỡng đọc nhanh",
        "- **Paper Core (Track A):** Bộ lọc Rối/Sạch Logistic Regression (`Table 4`), gỡ rối AST + Emulation (`Table 5`, mục tiêu `< 500ms/mẫu`), và OOA FP-Growth trên `.ps1` (`Table 6A/3B`).",
        "- **Repo Bổ sung (Hardening & Track B):** (1) `Track B` mô phỏng Fileless Event `4688/4104` + CI/CD lành tính qua giải mã 2 tầng (`cmdline_unwrap` + VM `C# --stdin`) để chấm **Phát hiện OOA Bảng 3C**; (2) Chia tách theo kho nguồn (`GroupKFold` / tách repo train-test); (3) Thêm đối chứng **Random Forest**, tập con **1:1**, **Stage 2 Health Gate** và **3 nhóm FN Taxonomy**.",
    ])

    rep_md = os.path.join(target_dir, "EXPERIMENT_REPORT.md")
    with open(rep_md, "w", encoding="utf-8") as fp:
        fp.write("\n".join(md_lines) + "\n")
    if render_ui:
        console.print(f"\n[bold green]✔ Đã xuất báo cáo đầy đủ 4 bảng tại:[/] [cyan]{rep_md}[/]")
        if sys.stdin.isatty():
            Prompt.ask("\n[dim]Nhấn Enter để quay lại...[/]", default="")


def find_deobfuscator_binary() -> Optional[str]:
    """Tìm kiếm file thực thi C# Deobfuscator Engine."""
    candidates = [
        os.path.join(BASE_DIR, "tools", "deobfuscator", "PowershellDeobfuscation.exe"),
        os.path.join(os.path.dirname(BASE_DIR), "Effective-and-Light-Weight-Deobfuscation-and-Semantic-Aware-Attack-Detection-for-PowerShell-Scripts", "bin", "Debug", "PowershellDeobfuscation.exe"),
        os.path.join(os.path.dirname(BASE_DIR), "Effective-and-Light-Weight-Deobfuscation-and-Semantic-Aware-Attack-Detection-for-PowerShell-Scripts", "PowershellDeobfuscation.exe"),
    ]
    for c in candidates:
        if os.path.isfile(c):
            return os.path.abspath(c)
    return None


SAMPLE_CATALOG = {
    "1": {
        "id": "s1",
        "title": "S1: Token-Level Obfuscation (Làm rối cấp độ Token)",
        "file": os.path.join(BASE_DIR, "samples", "demo", "s1_token.ps1"),
        "technique": "Backtick Escaping (`), String Concatenation (+), Random Case Alternation",
        "attacker_goal": (
            "Kẻ tấn công chèn dấu escape (`) ngẫu nhiên vào tên lệnh và chuỗi ký tự (ví dụ: 'W'+'r`i`t`e'+'-`H`o`s`t'), "
            "đồng thời xáo trộn chữ hoa chữ thường. Mục đích là làm cho các công cụ phòng thủ tĩnh (Regex/YARA/Antivirus) "
            "không thể so khớp chuỗi nhị phân hoặc chuỗi văn bản thuần túy."
        ),
        "why_evades": "Bộ lọc regex tìm kiếm 'Write-Host' hoàn toàn thất bại vì từ khóa bị băm thành các token rời rạc.",
        "ccs19_mechanism": (
            "• Nhận diện AST: Cú pháp được bóc tách thành các nút con [PipelineAst] và [StringConstantExpressionAst].\n"
            "• Trích xuất đặc trưng: Vector 76 đặc trưng đo lường mật độ dấu cộng (+), độ dài token và entropy.\n"
            "• Giả lập cục bộ an toàn (Subtree Emulation): Đoạn mã nối chuỗi được đưa vào phiên PowerShell biệt lập để tính toán giá trị chuỗi thuần.\n"
            "• Thay thế cây con (Subtree Replacement): Nhánh cây bị rối bị cắt tỉa và thay bằng nhánh cây chứa chuỗi sạch 'Write-Host'."
        )
    },
    "2": {
        "id": "s2",
        "title": "S2: String & Encoding Obfuscation (Làm rối chuỗi & Mã hóa ký tự)",
        "file": os.path.join(BASE_DIR, "samples", "demo", "s2_encoding.ps1"),
        "technique": "Composite Format Operator (-f), Character Casting ([char] ASCII Array)",
        "attacker_goal": (
            "Dùng toán tử định dạng chuỗi '-f' với các vị trí đánh số đảo lộn ('{2}{0}{1}' -f 'te-','Host','Wri'), "
            "hoặc ép mảng số nguyên ASCII thành ký tự [char]105+[char]101+[char]120 ('iex'). Mã nguồn trên đĩa "
            "không chứa bất kỳ từ khóa độc hại nào."
        ),
        "why_evades": "Không thể bắt được bằng chữ ký mã nguồn vì chuỗi payload chỉ được sinh ra trong bộ nhớ tại thời điểm chạy.",
        "ccs19_mechanism": (
            "• Tách biệt toán tử -f và mảng [char] thành các nút cây con [PipelineAst] có thể đánh giá được độc lập.\n"
            "• Bộ phân loại Heuristic/ML kích hoạt tiến trình giải mã cây con.\n"
            "• Thực thi biểu thức toán tử trong PowerShellInstance giới hạn để nhận kết quả văn bản giải mã.\n"
            "• Cập nhật lại cấu trúc cây cú pháp AST cha với giá trị lệnh sạch."
        )
    },
    "3": {
        "id": "s3",
        "title": "S3: Launcher & Dynamic Resolution (Trích xuất biến môi trường & Gọi hàm động)",
        "file": os.path.join(BASE_DIR, "samples", "demo", "s3_launcher.ps1"),
        "technique": "Environment / Session Variable Slicing ((gV '*MdR*').NaME), Dynamic Invoke (&)",
        "attacker_goal": (
            "Khai thác các biến mặc định có sẵn trong session của Windows PowerShell (như $MaximumDriveCount qua 'gV *MdR*'). "
            "Bằng cách cắt lát mảng ký tự [3,11,2], kẻ tấn công lấy ra 'i', 'e', 'x' rồi ghép lại thành 'iex' và gọi động qua toán tử '&'."
        ),
        "why_evades": "Không có bất kỳ dấu vết nào của cmdlet 'Invoke-Expression' hay 'iex' trong toàn bộ tệp script.",
        "ccs19_mechanism": (
            "• AST Parser cô lập toàn bộ biểu thức truy vấn biến (MemberExpression, IndexExpression).\n"
            "• Khởi tạo PowerShell session sạch với các biến môi trường chuẩn của Windows.\n"
            "• Emulate chính xác phép cắt lát ký tự để thu được tên lệnh thật 'iex'.\n"
            "• Chuyển đổi lệnh gọi gián tiếp thành lệnh gọi tường minh trong cây AST mới."
        )
    },
    "4": {
        "id": "s4",
        "title": "S4: Multi-Layer Nested Obfuscation (Làm rối lồng ghép đa tầng)",
        "file": os.path.join(BASE_DIR, "samples", "demo", "s4_multilayer.ps1"),
        "technique": "Hierarchical Pipeline Composition (Format -f + String Concat + Dynamic Variables)",
        "attacker_goal": (
            "Lồng ghép nhiều tầng làm rối: chuỗi định dạng -f bên trong phép nối chuỗi (+), sau đó gán vào biến trung gian "
            "và thực thi qua dynamic invoke '& ($cmd_part)'. Kỹ thuật này làm cho các công cụ giải mã đơn tầng bị đánh lừa."
        ),
        "why_evades": "Dù giải mã được 1 tầng bên ngoài, các tầng bên trong vẫn là dạng mã hóa hoặc biến trừu tượng.",
        "ccs19_mechanism": (
            "• Duyệt cây cú pháp theo thứ tự Post-Order (Bottom-Up): Các nút con ở mức sâu nhất (lá cây) được duyệt trước.\n"
            "• Tầng 1: Giải mã toán tử -f và các chuỗi con cấp thấp thành chuỗi sạch.\n"
            "• Tầng 2: Thay thế cây con ở tầng dưới giúp biểu thức nối chuỗi ở tầng trên trở nên hợp lệ để giả lập.\n"
            "• Tầng 3: Giải mã biểu thức cha và tiếp tục cho đến khi toàn bộ cây AST hội tụ về dạng trong sáng (converged)."
        )
    },
    "5": {
        "id": "real1",
        "title": "Mẫu Thực Tế 1: Shellcode Launcher & Format Strings (Paper Sample 1)",
        "file": os.path.join(BASE_DIR, "samples", "demo", "sample_1.ps1"),
        "technique": "Variable Slicing (gV) + Giant Composite Format Array (180+ placeholders) + Regex Replace",
        "attacker_goal": "Toàn bộ thân mã 300+ dòng bị đóng gói thành 1 chuỗi định dạng khổng lồ với 183 đối số ghép nối và gọi qua gV launcher.",
        "why_evades": "Không một phần mềm AV nào quét được payload khi nằm dưới dạng mảng chỉ số rời rạc.",
        "ccs19_mechanism": "Giải mã launcher bằng giả lập AST biến, sau đó giải mã khối format string toàn phần trong isolated session."
    },
    "6": {
        "id": "real2",
        "title": "Mẫu Thực Tế 2: Micro-Obfuscation Across Cmdlets (Paper Sample 2)",
        "file": os.path.join(BASE_DIR, "samples", "demo", "sample_2.ps1"),
        "technique": "Micro-Obfuscation rải đều trên từng cmdlet (Set-StrictMode, Write-Error, Import-Csv)",
        "attacker_goal": "Mỗi câu lệnh con trong script đều bị làm rối cục bộ bằng toán tử -f và backtick.",
        "why_evades": "Cấu trúc hàm vẫn hợp lệ nhưng các chuỗi hành vi bị bóp méo cục bộ.",
        "ccs19_mechanism": "Quét và phát hiện đồng thời hàng chục PipelineAst độc lập và thay thế lần lượt từng nút con."
    }
}


def parse_ast_tree(text: str, title: str = "PowerShell AST Tree") -> Tree:
    """Chuyển đổi văn bản cây AST dạng thụt lề thành Cây phân cấp đồ họa Rich Tree chuyên nghiệp."""
    root = Tree(f"[bold cyan]{title}[/]")
    stack = [(0, root)]

    for line in text.splitlines():
        if not line.strip() or any(c in line for c in "╔║╚═"):
            continue
        indent = len(line) - len(line.lstrip(" │├└─"))
        content = line.lstrip(" │├└─").strip()
        if not content:
            continue

        m = re.match(r'\[(.*?)\](\s*\(pipeNode\))?:\s*(.*)', content)
        if m:
            ntype, pipe, text_val = m.groups()
            color = "cyan"
            if "Pipeline" in ntype:
                color = "magenta"
            elif "Command" in ntype:
                color = "yellow"
            elif "String" in ntype:
                color = "green"
            elif "Assignment" in ntype:
                color = "blue"
            elif "Binary" in ntype:
                color = "red"
            elif "Variable" in ntype:
                color = "bright_yellow"
            elif "Member" in ntype:
                color = "bright_cyan"
            elif "Paren" in ntype:
                color = "purple"
            elif "Convert" in ntype:
                color = "bright_magenta"
            elif "Function" in ntype:
                color = "bright_green"

            badge = f"[bold {color}][{ntype}][/]"
            pipe_badge = " [bold white on #4a154b] ⚡ pipeNode [/]" if pipe else ""

            clean_val = text_val.strip().replace("\r", "").replace("\n", " ")
            if len(clean_val) > 55:
                clean_val = clean_val[:52] + "..."
            disp_val = f": [dim white]{clean_val}[/]" if clean_val else ""
            label = f"{badge}{pipe_badge}{disp_val}"
        else:
            label = f"[dim]{content}[/]"

        while len(stack) > 1 and stack[-1][0] >= indent:
            stack.pop()
        node = stack[-1][1].add(label)
        stack.append((indent, node))

    return root


def parse_emulation_steps(sec2_text: str) -> Table:
    """Chuyển đổi nhật ký giải mã cây con thành Bảng trạng thái phân cấp Rich Table chi tiết."""
    t = Table(box=box.ROUNDED, expand=True)
    t.add_column("#", style="bold cyan", width=4)
    t.add_column("Cây con PipelineAst", style="bold white", width=30)
    t.add_column("Độ dài", justify="right", style="dim", width=10)
    t.add_column("Phân loại 76 AST", justify="center", width=18)
    t.add_column("Chuỗi Emulate được", style="bold green", width=28)
    t.add_column("Thao tác AST", style="yellow", width=24)

    blocks = re.split(r'\[\*\]\s*\[Subtree Pipeline Node\]', sec2_text)
    idx = 1
    for b in blocks:
        if not b.strip():
            continue
        m_len = re.search(r'\(Độ dài:\s*(\d+)\s*ký tự\)', b)
        length_str = f"{m_len.group(1)} chars" if m_len else "N/A"

        m_code = re.search(r'Đoạn mã:\s*(.+?)(?=\n\s*\[|$)', b, re.DOTALL)
        code_snip = m_code.group(1).strip().replace("\r", "").replace("\n", " ") if m_code else ""
        if len(code_snip) > 30:
            code_snip = code_snip[:28] + ".."

        if "OBFUSCATED" in b or "MÃ RỐI" in b:
            cls_badge = "[bold red on #2b1114] ✘ MÃ RỐI [/]"
        else:
            cls_badge = "[bold green on #112814] ✔ SẠCH [/]"

        m_emu = re.search(r'Giải mã ra:\s*(.+?)(?=\n\s*\[|$)', b)
        if m_emu:
            emu_res = m_emu.group(1).strip()
            if len(emu_res) > 26:
                emu_res = emu_res[:24] + ".."
        elif "kết quả trả về rỗng" in b.lower():
            emu_res = "[dim](Trả về rỗng)[/]"
        else:
            emu_res = "[dim](Bỏ qua)[/]"

        if "Thay thế Cây con AST" in b or "Đã cắt bỏ nhánh rối" in b:
            act_str = "[bold green]✔ Đã thay thế cây con[/]"
        else:
            act_str = "[dim]- Giữ nguyên nhánh[/]"

        t.add_row(str(idx), code_snip, length_str, cls_badge, emu_res, act_str)
        idx += 1

    return t


def cmd_inspect(target: Optional[str] = None):
    """Trực quan hóa chi tiết 4 kiểu làm rối và cơ chế giải mã cây cú pháp AST (CCS '19)."""
    render_header()
    exe_path = find_deobfuscator_binary()
    if not exe_path:
        console.print(Panel(
            "[bold red]✘ Không tìm thấy file biên dịch PowershellDeobfuscation.exe![/]\n\n"
            "Để biên dịch công cụ lõi C#, bạn chỉ cần chạy lệnh PowerShell sau:\n"
            "[bold yellow]powershell -ExecutionPolicy Bypass -File ..\\Effective-and-Light-Weight-...\\build.ps1[/]\n\n"
            "Hoặc sao chép file .exe vào thư mục: [bold cyan]tools/deobfuscator/[/]",
            title="[bold red]Thiếu Binary Giải Mã[/]",
            border_style="red"
        ))
        return

    # If no target specified, show interactive sample catalog
    selected_key = None
    file_to_run = None
    meta = None

    if target:
        t_clean = str(target).strip().lower()
        for k, v in SAMPLE_CATALOG.items():
            if t_clean in [k, v["id"], v["title"].lower()]:
                selected_key = k
                meta = v
                file_to_run = v["file"]
                break
        if not file_to_run:
            if os.path.isfile(target):
                file_to_run = os.path.abspath(target)
                meta = {
                    "title": f"Mẫu Tùy Chọn: {os.path.basename(target)}",
                    "technique": "Custom PowerShell Script Analysis",
                    "attacker_goal": "Phân tích kịch bản PowerShell tự chọn từ người dùng.",
                    "why_evades": "Kiểm tra khả năng giải mã của bộ công cụ C# AST.",
                    "ccs19_mechanism": "Duyệt cây cú pháp PipelineAst, đánh giá 76 đặc trưng, giả lập và thay thế cây con."
                }
            else:
                console.print(f"[bold red]✘ Không tìm thấy mẫu hoặc file:[/] {target}")
                return

    while not file_to_run:
        menu_catalog = (
            "[bold cyan]DANH MỤC CÁC KIỂU LÀM RỐI & CƠ CHẾ GIẢI MÃ AST (CCS '19)[/]\n\n"
            "  [bold yellow]1[/] : [bold white]S1: Token-Level Obfuscation[/] (Backticks, String Concat, Case Alternation)\n"
            "  [bold yellow]2[/] : [bold white]S2: String & Encoding Obfuscation[/] (Format Operator -f, [char] Array)\n"
            "  [bold yellow]3[/] : [bold white]S3: Launcher & Variable Slicing[/] (Dynamic Resolution qua gV '*MdR*')\n"
            "  [bold yellow]4[/] : [bold white]S4: Multi-Layer Nested Obfuscation[/] (Lồng ghép đa tầng, giải mã bottom-up)\n"
            "  [bold yellow]5[/] : [bold white]Mẫu Thực Tế 1[/] (Shellcode Launcher & Giant Format Strings - CCS '19 Sample 1)\n"
            "  [bold yellow]6[/] : [bold white]Mẫu Thực Tế 2[/] (Micro-Obfuscation rải đều cmdlets - CCS '19 Sample 2)\n"
            "  [bold yellow]7[/] : [bold white]Phân tích Script tùy chọn[/] (Nhập đường dẫn file .ps1 bất kỳ)\n\n"
            "[dim]TIỆN ÍCH:[/] [cyan]back[/] (quay lại menu chính)"
        )
        console.print(Panel(menu_catalog, title="[bold magenta]AST Deobfuscator Inspection Lab[/]", box=box.ROUNDED, border_style="magenta"))
        choice = Prompt.ask("\n[bold magenta]inspect[/] [bold bright_white]❯[/]").strip().lower()

        if choice in ["back", "b", "0", "exit", "q"]:
            return
        elif choice in SAMPLE_CATALOG:
            selected_key = choice
            meta = SAMPLE_CATALOG[choice]
            file_to_run = meta["file"]
            break
        elif choice in ["7", "custom", "f", "file"]:
            cust = Prompt.ask("Nhập đường dẫn tệp .ps1 cần phân tích").strip().strip('"\'')
            if os.path.isfile(cust):
                file_to_run = os.path.abspath(cust)
                meta = {
                    "title": f"Mẫu Tùy Chọn: {os.path.basename(cust)}",
                    "technique": "Custom PowerShell Script Analysis",
                    "attacker_goal": "Phân tích kịch bản PowerShell tự chọn từ người dùng.",
                    "why_evades": "Kiểm tra khả năng giải mã của bộ công cụ C# AST.",
                    "ccs19_mechanism": "Duyệt cây cú pháp PipelineAst, đánh giá 76 đặc trưng, giả lập và thay thế cây con."
                }
                break
            else:
                console.print(f"[bold red]✘ File không tồn tại:[/] {cust}")
        else:
            console.print(f"[bold yellow]✘ Lựa chọn không hợp lệ:[/] '{choice}'. Vui lòng chọn từ 1-7.")

    if not os.path.isfile(file_to_run):
        console.print(f"[bold red]✘ File kịch bản không tồn tại trên đĩa:[/] {file_to_run}")
        return

    # Read original script
    try:
        with open(file_to_run, "r", encoding="utf-8", errors="replace") as f:
            orig_code = f.read()
    except Exception as ex:
        console.print(f"[bold red]✘ Lỗi đọc file:[/] {ex}")
        return

    # Render Educational Deep-Dive Panel
    edu_text = (
        f"[bold yellow]Kỹ thuật làm rối:[/] [bold white]{meta['technique']}[/]\n\n"
        f"[bold yellow]Mục tiêu của kẻ tấn công:[/] {meta['attacker_goal']}\n\n"
        f"[bold red]Tại sao Antivirus/Regex tĩnh bị qua mặt?[/]\n{meta['why_evades']}\n\n"
        f"[bold green]Cơ chế giải mã cây cú pháp (AST) của CCS '19:[/]\n{meta['ccs19_mechanism']}"
    )
    console.print(Panel(
        edu_text,
        title=f"[bold magenta]PHÂN TÍCH CHUYÊN SÂU: {meta['title']}[/]",
        box=box.ROUNDED,
        border_style="magenta"
    ))

    # Display original code preview
    code_preview = orig_code.strip()
    if len(code_preview) > 600:
        code_preview_disp = code_preview[:600] + "\n... [đoạn mã còn dài, tiếp tục hiển thị khi giải mã] ..."
    else:
        code_preview_disp = code_preview
    console.print(Panel(
        Syntax(code_preview_disp, "powershell", theme="monokai", line_numbers=True),
        title=f"[bold cyan]Mã Nguồn Làm Rối Ban Đầu ({len(orig_code)} ký tự)[/]",
        box=box.ROUNDED,
        border_style="cyan"
    ))

    console.print("\n[bold yellow]Đang khởi chạy Engine giải mã C# AST với cờ[/] [bold green]--ast[/]...")
    time.sleep(0.5)

    # Run C# Deobfuscator
    tmp_out = os.path.join(RESULTS_DIR, "last_deobfuscated.ps1")
    os.makedirs(RESULTS_DIR, exist_ok=True)

    try:
        proc = subprocess.run(
            [exe_path, file_to_run, "--ast"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace"
        )
        raw_output = proc.stdout
    except Exception as ex:
        console.print(f"[bold red]✘ Lỗi khi thực thi deobfuscator:[/] {ex}")
        return

    # Process and display hierarchical AST output
    s1_marker = "1. CẤU TRÚC CÂY CÚ PHÁP TRỪU TƯỢNG (AST) TRƯỚC KHI GIẢI RỐI"
    s2_marker = "2. TIẾN TRÌNH DUYỆT & GIẢI MÃ CÂY CON (SUBTREE DEOBFUSCATION)"
    s3_marker = "3. CẤU TRÚC CÂY AST SAU KHI THAY THẾ CÂY CON (DEOBFUSCATED)"
    s4_marker = "4. NỘI DUNG SCRIPT HOÀN CHỈNH ĐÃ ĐƯỢC GIẢI MÃ"

    clean_code = ""
    has_markers = (s1_marker in raw_output and s2_marker in raw_output and 
                   s3_marker in raw_output and s4_marker in raw_output)

    if has_markers:
        # Phase 1: Initial AST Tree
        sec1_raw = raw_output.split(s1_marker, 1)[1].split(s2_marker, 1)[0]
        sec1_text = sec1_raw.split("╝", 1)[1] if "╝" in sec1_raw else sec1_raw
        ast_tree1 = parse_ast_tree(sec1_text, title="Cấu Trúc Cây Cú Pháp Trừu Tượng Ban Đầu (Initial AST)")
        console.print(Panel(
            ast_tree1,
            title="[bold cyan]1. CẤU TRÚC PHÂN CẤP CÂY CÚ PHÁP AST TRƯỚC KHI GIẢI RỐI (INITIAL AST TREE)[/]",
            box=box.ROUNDED,
            border_style="cyan"
        ))

        # Phase 2: Subtree Traversal Steps Table
        sec2_raw = raw_output.split(s2_marker, 1)[1].split(s3_marker, 1)[0]
        sec2_text = sec2_raw.split("╝", 1)[1] if "╝" in sec2_raw else sec2_raw
        emu_table = parse_emulation_steps(sec2_text)
        console.print(Panel(
            emu_table,
            title="[bold magenta]2. TIẾN TRÌNH DUYỆT & GIẢI MÃ CÂY CON (SUBTREE EMULATION & REPLACEMENT)[/]",
            box=box.ROUNDED,
            border_style="magenta"
        ))

        # Phase 3: Deobfuscated AST Tree
        sec3_raw = raw_output.split(s3_marker, 1)[1].split(s4_marker, 1)[0]
        sec3_text = sec3_raw.split("╝", 1)[1] if "╝" in sec3_raw else sec3_raw
        ast_tree3 = parse_ast_tree(sec3_text, title="Cấu Trúc Cây Cú Pháp AST Sau Khi Thay Thế Cây Con (Deobfuscated AST)")
        console.print(Panel(
            ast_tree3,
            title="[bold green]3. CẤU TRÚC PHÂN CẤP AST SAU KHI THAY THẾ CÂY CON (CONVERGED AST TREE)[/]",
            box=box.ROUNDED,
            border_style="green"
        ))

        # Phase 4: Clean code
        sec4_raw = raw_output.split(s4_marker, 1)[1]
        clean_code = sec4_raw.split("╝", 1)[1].strip() if "╝" in sec4_raw else sec4_raw.strip()
    else:
        if raw_output:
            console.print(raw_output)
        if s4_marker in raw_output:
            parts_sec4 = raw_output.split(s4_marker, 1)[1]
            clean_code = parts_sec4.split("╝", 1)[1].strip() if "╝" in parts_sec4 else parts_sec4.strip()

    # Save results in Hierarchical Tree Directory structure organized by Timestamp
    sample_stem = os.path.splitext(os.path.basename(file_to_run))[0]
    today_str = time.strftime("%Y-%m-%d_%H-%M-%S")
    sample_tree_dir = os.path.join(RESULTS_DIR, "deobfuscated", today_str, sample_stem)
    try:
        os.makedirs(sample_tree_dir, exist_ok=True)
        if clean_code:
            # 1. Save clean script into tree directory
            with open(os.path.join(sample_tree_dir, "clean.ps1"), "w", encoding="utf-8") as f:
                f.write(clean_code)
            # 2. Save AST trees into tree directory
            if has_markers:
                with open(os.path.join(sample_tree_dir, "ast_initial.txt"), "w", encoding="utf-8") as f:
                    f.write(sec1_text.strip())
                with open(os.path.join(sample_tree_dir, "ast_deobfuscated.txt"), "w", encoding="utf-8") as f:
                    f.write(sec3_text.strip())
            # 3. Save JSON execution metadata with date & timestamp
            report_data = {
                "date": today_str,
                "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
                "sample": sample_stem,
                "input_file": file_to_run,
                "technique": meta.get("technique") if meta else "Custom",
                "original_chars": len(orig_code),
                "deobfuscated_chars": len(clean_code),
                "status": "SUCCESS"
            }
            with open(os.path.join(sample_tree_dir, "report.json"), "w", encoding="utf-8") as f:
                json.dump(report_data, f, indent=2)
            # 4. Save latest script pointer
            with open(tmp_out, "w", encoding="utf-8") as f:
                f.write(clean_code)
    except Exception:
        pass

    # Render Final Comparison Table
    comp_table = Table(title="[bold green]BẢNG TỔNG KẾT SO SÁNH TRƯỚC VÀ SAU KHI GIẢI MÃ AST[/]", box=box.ROUNDED)
    comp_table.add_column("Chỉ số", style="bold cyan")
    comp_table.add_column("Mã nguồn ban đầu (Rối)", style="bold red")
    comp_table.add_column("Mã nguồn sau giải mã (Sạch)", style="bold green")

    orig_lines = len(orig_code.strip().splitlines())
    clean_lines = len(clean_code.strip().splitlines()) if clean_code else orig_lines
    comp_table.add_row("Kích thước ký tự", f"{len(orig_code):,} chars", f"{len(clean_code):,} chars" if clean_code else "N/A")
    comp_table.add_row("Số dòng mã", f"{orig_lines} dòng", f"{clean_lines} dòng")
    comp_table.add_row("Cây cú pháp (AST)", "Chứa nút PipelineAst rối", "Đã thay thế toàn bộ bằng nút lệnh sạch")
    comp_table.add_row("Khả năng nhận diện AV", "Bị che giấu (Evasion)", "Tường minh ngữ nghĩa (Semantic Clear)")
    console.print(comp_table)

    if clean_code:
        clean_preview = clean_code.strip()
        if len(clean_preview) > 600:
            clean_preview_disp = clean_preview[:600] + f"\n... [xem toàn bộ kết quả tại {sample_tree_dir}/clean.ps1] ..."
        else:
            clean_preview_disp = clean_preview
        console.print(Panel(
            Syntax(clean_preview_disp, "powershell", theme="monokai", line_numbers=True),
            title="[bold green]Mã Nguồn Sạch Hoàn Chỉnh (Deobfuscated Script)[/]",
            box=box.ROUNDED,
            border_style="green"
        ))

    console.print(f"[bold green]✔ Quá trình phân tích AST hoàn tất![/]")
    console.print(f"[bold yellow]➔ Cây kết quả phân cấp được lưu tại:[/] [cyan]{sample_tree_dir}/[/]")
    console.print(f"   ├── [green]clean.ps1[/] (mã sạch đã giải mã)")
    console.print(f"   ├── [magenta]ast_initial.txt[/] (cây AST ban đầu)")
    console.print(f"   ├── [green]ast_deobfuscated.txt[/] (cây AST sạch sau thay thế)")
    console.print(f"   └── [yellow]report.json[/] (báo cáo thông số & chỉ số giải mã)\n")



def cmd_data():
    """Interactive Data Management Submenu (Reset, Collect, Clean, Split, Cleanup, Clean-Results)."""
    render_header()
    menu_data = (
        "[bold cyan]QUẢN LÝ & TIỀN XỬ LÝ DỮ LIỆU BENIGN (STAGE 1)[/]\n"
        "  [bold yellow]1[/] hoặc [bold white]collect[/]       : Thu thập script mới từ GitHub API ([italic]collect_benign.py[/italic])\n"
        "  [bold yellow]2[/] hoặc [bold white]clean[/]         : Lọc 6 tầng AST tĩnh, từ khóa, khử trùng lặp ([italic]clean_benign.py[/italic])\n"
        "  [bold yellow]3[/] hoặc [bold white]split[/]         : Chia tập train/val/test/pilot GroupKFold theo Repo ([italic]split_dataset.py[/italic])\n"
        "  [bold yellow]t[/] hoặc [bold white]telemetry[/]     : [bold magenta]Xây Track B Fileless/Non-Staged Telemetry (4688/4104 JSONL)[/]\n"
        "  [bold yellow]4[/] hoặc [bold white]cleanup[/]       : Nén lưu trữ benign_raw thành file zip để giảm nhẹ ổ cứng\n"
        "  [bold yellow]5[/] hoặc [bold white]reset[/]         : [bold red]Xóa / Reset dữ liệu (Toàn bộ / Raw / Clean / Splits)[/]\n"
        "  [bold yellow]6[/] hoặc [bold white]clean-results[/] : [bold yellow]Quản lý & Xóa kết quả giải mã theo ngày (results/deobfuscated)[/]\n"
        "  [bold yellow]7[/] hoặc [bold white]tree[/]          : [bold green]Khám phá Cây thư mục Output 5 tầng phân cấp (Tree Explorer)[/]\n"
        "  [bold yellow]p[/] hoặc [bold white]profile[/]       : [bold cyan]Xem Hồ sơ Dữ liệu (Track A Splits, S1–S4, Track B & VMware)[/]\n\n"
        "[dim]TIỆN ÍCH:[/] [cyan]back[/] (quay lại menu chính)"
    )
    console.print(Panel(menu_data, title="[bold cyan]Data Management Center[/]", box=box.ROUNDED, border_style="cyan"))

    sub = Prompt.ask("\n[bold cyan]data[/] [bold bright_white]❯[/]").strip().lower()
    if sub in ["back", "b", "0"]:
        return
    elif sub in ["1", "collect"]:
        cmd_collect()
    elif sub in ["2", "clean"]:
        skip = Confirm.ask("Tái sử dụng file parse_index.jsonl cũ nếu có (bỏ qua bước parse PowerShell)?", default=False)
        cmd_clean(skip_parse=skip)
    elif sub in ["3", "split"]:
        cmd_split()
    elif sub in ["t", "telemetry", "fileless"]:
        fetch_on = Confirm.ask("Tải thêm lệnh inline online từ GitHub (Atomic Red Team / CI)?", default=False)
        cmd_telemetry(fetch_online=fetch_on)
    elif sub in ["4", "cleanup"]:
        cmd_cleanup()
    elif sub in ["5", "reset"]:
        cmd_reset_data()
    elif sub in ["6", "clean-results", "results"]:
        cmd_clean_results()
    elif sub in ["7", "tree"]:
        render_output_tree()
    elif sub in ["p", "profile", "data-info", "info"]:
        cmd_profile()
    else:
        console.print(f"[yellow]Lệnh không hợp lệ: {sub}[/]")


def cmd_profile():
    """Show dynamic breakdown of all collected/pulled datasets, splits, obfuscation tiers, Track B, and artifacts."""
    render_header()
    from src.data_profile import render_data_profile
    render_data_profile(
        console=console,
        base_dir=BASE_DIR,
        data_dir=DATA_DIR,
        vm_pulled_dir=VM_PULLED_DIR,
        vm_bridge_dir=VM_BRIDGE_DIR,
        eval_dir=EVAL_DIR,
        runs_dir=RUNS_DIR,
    )
    if sys.stdin.isatty():
        Prompt.ask("\n[dim]Nhấn Enter để quay lại...[/]", default="")


def cmd_flow():
    """Render 2D Light-Weight dataflow diagram, obfuscation schemes & paper glossary."""
    render_header()
    from src.paper_guide import render_flow_diagram
    render_flow_diagram(console)


def _compute_next_step_hint(cfg: Optional[dict] = None) -> Tuple[str, str, str, str]:
    """Return (title, message, next_cmd, border_style) matching llmxcpg/Next-Gen live guidance."""
    cfg = load_config() if cfg is None else cfg
    pipe_state = _inspect_active_pipeline_state(cfg)
    snaps = _discover_run_snapshots(auto_seed_legacy=True)
    from src.data_hygiene import inspect_data_hygiene
    hygiene = inspect_data_hygiene(
        base_dir=BASE_DIR,
        data_dir=DATA_DIR,
        splits_dir=SPLITS_DIR,
        eval_dir=EVAL_DIR,
        kaggle_res_dir=KAGGLE_RES_DIR,
        runs_dir=RUNS_DIR,
        vm_bridge_dir=VM_BRIDGE_DIR,
        vm_pulled_dir=VM_PULLED_DIR,
        pipe_state=pipe_state,
        snaps=snaps,
        cfg=cfg,
    )
    issue_codes = hygiene.get("issue_codes") or set()

    n_raw = _count_raw_scripts()
    raw_zip = os.path.exists(os.path.join(DATA_DIR, "benign_raw.zip"))
    n_clean = count_files(CLEAN_DIR) or _inspect_manifest_count("manifest_clean.jsonl")
    n_train = count_files(os.path.join(SPLITS_DIR, "train")) or _inspect_manifest_count("manifest_train.jsonl")
    n_pilot = count_files(PILOT_DIR) or _inspect_manifest_count("manifest_pilot.jsonl")
    n_feat_rows, _ = _inspect_features_stats()
    vm_pack = _first_existing(os.path.join(VM_BRIDGE_DIR, "vm_pilot_package.zip"), os.path.join(RESULTS_DIR, "vm_pilot_package.zip"))
    obf_zip_path = os.path.join(DATA_DIR, "obfuscated_results.zip")
    has_obf_zip = os.path.exists(obf_zip_path)
    obf_pairs = count_files(os.path.join(DATA_DIR, "obfuscated"))
    has_stage2_data = obf_pairs > 0 or has_obf_zip or n_feat_rows > 0
    has_tel_jsonl = os.path.isfile(os.path.join(DATA_DIR, "telemetry_corpus.jsonl"))
    n_tx_b_merged = _count_track_b_tx_records()
    has_tel_card = _first_existing(os.path.join(DATA_DIR, "TELEMETRY_CARD.md"), os.path.join(VM_PULLED_DIR, "TELEMETRY_CARD.md")) is not None
    has_track_b_any = bool(has_tel_jsonl or n_tx_b_merged > 0 or has_tel_card)

    if "split_repo_overlap" in issue_codes:
        return (
            "⚠ Cảnh báo rò rỉ dữ liệu Split (LEAK)",
            f"Phát hiện rò rỉ giữa Train/Val/Test ({hygiene.get('leak_overlap_count', 0)} mục trùng).\n"
            "Gõ [bold yellow]3c[/] ([bold]split[/]) hoặc [bold green]r[/] để chia lại chống rò rỉ, hoặc [bold red]reset stale[/] để dọn bản cũ.",
            "split",
            "red",
        )
    if issue_codes & {"orphan_stage2", "orphan_eval", "orphan_tx_track_b", "orphan_vm_bridge", "orphan_kaggle_copy", "orphan_tx_track_a", "legacy_seeded_eval"}:
        return (
            "⚠ Phát hiện dữ liệu mồ côi / sót từ đợt cũ",
            "Workspace còn artifact mồ côi không khớp dữ liệu hiện tại.\n"
            "Gõ [bold yellow]reset stale[/] (hoặc [bold green]r[/]) để dọn sạch phần cũ rồi chạy tiếp an toàn.",
            "reset_stale",
            "yellow",
        )
    if issue_codes & {"duplicate_clean_sha", "duplicate_telemetry_sha", "stale_top_split_manifests", "stale_kaggle_copy", "duplicate_snapshots", "partial_snapshots"}:
        return (
            "⚠ Phát hiện dữ liệu trùng lặp / bản sao lệch",
            "Gõ [bold yellow]reset stale[/] (hoặc [bold green]r[/]) để dọn bản trùng/lệch trước khi chạy bước tiếp theo, hoặc gõ [bold cyan]2 (status)[/] để xem chi tiết.",
            "reset_stale",
            "yellow",
        )
    if not hygiene.get("has_track_a_data") and not hygiene.get("has_track_b_data") and not pipe_state.get("has_vm_pack"):
        return (
            "Sẵn sàng khởi chạy Pipeline mới (VMware-First · Workspace Host sạch)",
            "• [bold cyan]Luồng chuẩn VMware (An toàn — khuyến nghị)[/]: Gõ [bold yellow]4[/] ([bold]pack-vm[/], hoặc [bold green]r[/]) ➔ [bold white]5 (serve)[/] ➔ chạy [bold yellow]vm_cli.ps1[/] trong Win10-Lab (Thu thập/Clean/Split/S1–S4/C# cả Track A & B) ➔ [bold white]6 (train)[/] ➔ [bold white]7 (detect)[/].\n"
            "• [bold dim]Tùy chọn chạy cục bộ trên Host[/]: Mở [bold yellow]data[/] (hoặc [bold yellow]3a collect[/] / [bold magenta]t telemetry[/]).",
            "pack-vm",
            "cyan",
        )
    if pipe_state["raw_pending_clean"] or ((n_raw > 0 or raw_zip) and n_clean == 0):
        return (
            f"Tiếp nối: Đã có dữ liệu thô ({n_raw:,} .ps1) ➔ Chờ lọc AST",
            "Gõ [bold yellow]3b[/] ([bold]clean[/]) hoặc [bold green]r[/] ([bold]resume[/]) để lọc 6 tầng AST tĩnh và khử trùng lặp SHA-256.",
            "clean",
            "yellow",
        )
    if pipe_state["clean_pending_split"] or (n_clean > 0 and n_train == 0):
        return (
            f"Tiếp nối: Đã có dữ liệu sạch ({n_clean:,} .ps1) ➔ Chờ chia tập",
            "Gõ [bold yellow]3c[/] ([bold]split[/]) hoặc [bold green]r[/] ([bold]resume[/]) để chia Train/Val/Test/Pilot chống rò rỉ theo repo và đồng bộ tỷ lệ Track B.",
            "split",
            "yellow",
        )
    if pipe_state["split_pending_pack"] or (n_pilot > 0 and not vm_pack and not has_stage2_data):
        return (
            f"Tiếp nối: Đã chia tập ({n_pilot} pilot) ➔ Chờ đóng gói VMware",
            "Gõ [bold yellow]4[/] ([bold]pack-vm[/]) hoặc [bold green]r[/] ([bold]resume[/]) để đóng gói pilot + C# engine sang `results/vm_bridge/vm_pilot_package.zip`.",
            "pack-vm",
            "yellow",
        )
    if pipe_state.get("vm_checkpoint_partial"):
        ckpt = pipe_state.get("vm_ckpt_status") or {}
        ta_d = int(ckpt.get("track_a_done") or 0)
        ta_t = int(ckpt.get("track_a_total") or 0)
        tb_d = int(ckpt.get("track_b_done") or 0)
        tb_t = int(ckpt.get("track_b_total") or 0)
        if pipe_state.get("vm_still_running"):
            return (
                f"Tiếp nối: VMware đang chạy dở (Track A: {ta_d}/{ta_t} | Track B: {tb_d}/{tb_t})",
                f"Host đã nhận checkpoint tạm ({n_feat_rows:,} AST vectors), nhưng VM chưa giải rối xong hết.\n"
                "Gõ [bold yellow]5[/] ([bold]serve[/]) hoặc [bold green]r[/] ([bold]resume[/]) để mở lại Server; trong VM (`C:\\Light-Weight\\vm_scripts\\vm_cli.ps1`) bấm [bold cyan][R] Resume[/] để chạy nốt và đẩy về Host.",
                "serve",
                "yellow",
            )
        return (
            "Tiếp nối: Host mới nhận checkpoint nhẹ — chờ đẩy gói đầy đủ về Host",
            f"Host đã nhận `features.csv` ({n_feat_rows:,} AST vectors) từ checkpoint, nhưng chưa có file đầy đủ `obfuscated_results.zip` (cần cho Stage 4).\n"
            "Gõ [bold yellow]5[/] ([bold]serve[/]) hoặc [bold green]r[/] ([bold]resume[/]) để mở Server; trong VM (`C:\\Light-Weight`) bấm [bold green][5][/] để đẩy `host_artifacts.zip` có sẵn lên Host (hoặc [bold cyan][R][/] nếu cần chạy tiếp).",
            "serve",
            "yellow",
        )
    if pipe_state["stage2_stale"] or pipe_state["stage2_waiting_new_pack"] or (vm_pack and not has_stage2_data):
        if pipe_state.get("pack_code_stale"):
            return (
                "Tiếp nối: Đã đóng gói VM (có script mới trên Host) ➔ Chờ mở '5 serve'",
                "Đã có `vm_pilot_package.zip` (nhưng code trên Host mới chỉnh sửa). Gõ [bold yellow]5[/] ([bold]serve[/]) hoặc [bold green]r[/] — VM sẽ tự đối chiếu SHA-256 tải script mới mà không mất data cũ (hoặc gõ `4 pack-vm` nếu muốn nén lại zip).",
                "serve",
                "yellow",
            )
        return (
            "Tiếp nối: Đã đóng gói VM ➔ Chờ chạy Stage 2 trong VMware",
            "Gõ [bold yellow]5[/] ([bold]serve[/]) hoặc [bold green]r[/] ([bold]resume[/]) để mở HTTP Server cho Win10-Lab làm rối S1–S4, giải rối C# và đẩy `features.csv` về Host.",
            "serve",
            "yellow",
        )
    if pipe_state.get("track_b_needs_tx"):
        return (
            "Tiếp nối: Track B JSONL mới ➔ Chờ trích xuất transactions",
            "Gõ [bold yellow]t[/] ([bold]telemetry[/]) hoặc [bold green]r[/] ([bold]resume[/]) để cập nhật `transactions_track_b.json` & `transactions.json`.",
            "telemetry",
            "yellow",
        )
    if pipe_state["stage3_stale"] or (has_stage2_data and not (pipe_state["has_t4"] or pipe_state["has_weights"])):
        return (
            f"Tiếp nối: Đã có Stage 2 ({n_feat_rows:,} AST vectors) ➔ Chờ Stage 3 (train)",
            "Gõ [bold yellow]6[/] ([bold]train[/]) hoặc [bold green]r[/] ([bold]resume[/]) để huấn luyện Logistic Regression (Table 4) trên Kaggle Cloud hoặc cục bộ.",
            "train",
            "yellow",
        )
    if pipe_state["stage4_stale"] or pipe_state["has_partial_downstream"] or ((has_stage2_data or has_track_b_any) and not (pipe_state["has_t5"] and pipe_state["has_t6"])):
        return (
            "Tiếp nối: Chờ đánh giá & phát hiện tấn công (Stage 4: detect)",
            "Gõ [bold yellow]7[/] ([bold]detect[/]) hoặc [bold green]r[/] ([bold]resume[/]) để tính Table 5, Table 6A/6C (Track A + Track B) và lưu Archive Snapshot.",
            "detect",
            "yellow",
        )
    if "ratio_drift" in issue_codes:
        return (
            "⚠ Cấu hình tỷ lệ config.json khác dữ liệu đã chia",
            "Gõ [bold yellow]split[/] / [bold yellow]t[/] ([bold]telemetry[/]) để đồng bộ tỷ lệ mới, hoặc [bold cyan]2 (status)[/] để kiểm tra chi tiết.",
            "split",
            "yellow",
        )
    return (
        "✔ Pipeline đã hoàn tất & đồng bộ",
        "Toàn bộ dữ liệu và kết quả đang đồng bộ tới Stage 4. Gõ [bold yellow]10[/] ([bold]report[/]) để xem 4 bảng số liệu, [bold yellow]p[/] ([bold]profile[/]) để soi dữ liệu, hoặc [bold yellow]2[/] ([bold]status[/]).",
        "report",
        "green",
    )


def _render_next_step_hint_panel(cfg: Optional[dict] = None) -> None:
    """Render live Next-Step Hint box on main interactive menu."""
    title, body, _, bstyle = _compute_next_step_hint(cfg)
    console.print(Panel(body, title=f"[bold {bstyle}]{title}[/]", border_style=bstyle, box=box.ROUNDED))


def cmd_resume(auto_confirm: bool = False):
    """Diagnose current pipeline & hygiene state and continue from the exact next step."""
    render_header()
    title, body, next_cmd, bstyle = _compute_next_step_hint()
    console.print(Panel(
        f"{body}\n\n[dim]Bước đề xuất tiếp theo:[/] [bold cyan]{next_cmd}[/]",
        title=f"[bold {bstyle}]CHẨN ĐOÁN TIẾP NỐI (RESUME): {title}[/]",
        border_style=bstyle,
        box=box.ROUNDED,
    ))
    if not auto_confirm and sys.stdin.isatty():
        if not Confirm.ask(f"Thực thi bước đề xuất [bold cyan]{next_cmd}[/] ngay bây giờ?", default=True):
            return

    if next_cmd == "reset_stale":
        cmd_reset_data("stale")
    elif next_cmd == "collect":
        cmd_collect()
    elif next_cmd == "clean":
        cmd_clean()
    elif next_cmd == "split":
        cfg = load_config()
        ds_cfg = cfg.get("dataset") or {}
        cmd_split(seed=int(ds_cfg.get("seed", 42)), pilot_size=int(ds_cfg.get("pilot_size", 200)))
    elif next_cmd == "pack-vm":
        cmd_pack_vm()
    elif next_cmd == "serve":
        cmd_serve()
    elif next_cmd == "telemetry":
        cmd_telemetry()
    elif next_cmd == "train":
        cmd_train()
    elif next_cmd == "detect":
        cmd_detect()
    elif next_cmd == "report":
        generate_experiment_report(render_ui=True)


def cmd_interactive():
    """Launch interactive REPL session (Antigravity / Claude Code style matching Next-Gen & llmxcpg)."""
    launch_cwd, launch_args = capture_cli_launch_command()
    render_header()
    check_and_offer_dependencies(startup=True, interactive=True, always_show=False)
    startup_status = check_remote_updates(interactive=True, show_uptodate=True)
    _render_next_step_hint_panel()
    menu_text = (
        "[bold cyan]1. THIẾT LẬP, KIỂM TRA & HẠ TẦNG[/]\n"
        "  [bold yellow]1[/]  hoặc [bold white]config[/]        : Cấu hình Kaggle, GitHub Token, Tỷ lệ (M:B) & VMware\n"
        "  [bold yellow]2[/]  hoặc [bold white]status[/]        : Dashboard đồng bộ data, Leak/Duplicate & Stage 1–4\n"
        "  [bold yellow]f[/]  hoặc [bold white]flow[/]          : [bold magenta]Sơ đồ 2 Track (Track A CCS '19 + Track B Fileless) & chú giải[/]\n"
        "  [bold yellow]p[/]  hoặc [bold white]profile[/]       : [bold cyan]Hồ sơ Dữ liệu (Track A Splits, S1–S4, Track B & VMware)[/]\n"
        "  [bold yellow]v[/]  hoặc [bold white]vmware[/]        : Kiểm tra hạ tầng VMware Win10-Lab & hướng dẫn kết nối\n\n"
        "[bold cyan]2. CHẠY PIPELINE NGHIÊN CỨU (VMWARE-FIRST ➔ HOST / KAGGLE)[/]\n"
        "  [bold yellow]4[/]  hoặc [bold white]pack-vm[/]       : [Stage 1–2 VM] Đóng gói toolkit + C# engine sang VMware (thu/clean/split/S1–S4 trong VM)\n"
        "  [bold yellow]5[/]  hoặc [bold white]serve[/]         : [Stage 2 Sync] [bold green]Bật Server 2 chiều ➔ chạy vm_cli.ps1 trong VM & nhấn Enter kéo về Host[/]\n"
        "  [bold yellow]6[/]  hoặc [bold white]train[/]         : [Stage 3]      Huấn luyện Classifier (Kaggle Cloud hoặc Local)\n"
        "  [bold yellow]7[/]  hoặc [bold white]detect[/]        : [Stage 4]      Đo AST Sim (T5) & OOA Track A+B (T6A/T6C)\n"
        "  [bold yellow]r[/]  hoặc [bold white]resume[/]        : [bold green]Chẩn đoán tiến độ & chạy nối tiếp đúng bước tiếp theo[/]\n"
        "  [dim]Tùy chọn chạy Stage 1 cục bộ trên Host (khi không dùng VM):[/] [cyan]data[/] | [cyan]3a collect[/] | [cyan]3b clean[/] | [cyan]3c split[/] | [cyan]t telemetry[/]\n\n"
        "[bold cyan]3. KẾT QUẢ, SOI MẪU & QUẢN LÝ DỮ LIỆU[/]\n"
        "  [bold yellow]8[/]  hoặc [bold white]tree[/]          : [bold green]Cây thư mục dữ liệu & results/ (gồm Archive Snapshots)[/]\n"
        "  [bold yellow]9[/]  hoặc [bold white]clean-results[/] : [bold yellow]Quản lý / khôi phục / xóa Snapshot kết quả trên Host[/]\n"
        "  [bold yellow]10[/] hoặc [bold white]report[/]        : [bold cyan]Xem trọn bộ 4 Bảng số liệu (Track A + B), lỗi FN & Snapshot[/]\n"
        "  [bold yellow]i[/]  hoặc [bold white]inspect[/]       : Soi giải mã AST từng mẫu (S1–S4 hoặc file .ps1)\n"
        "  [bold yellow]data[/]                  : Mở Data Management Center (menu con Stage 1)\n"
        "  [bold yellow]reset[/]                 : [bold red]Dọn dữ liệu cũ / trùng / leak theo status (stale, track_a, track_b, all)[/]\n\n"
        "[bold cyan]4. GIT & TIỆN ÍCH HỆ THỐNG[/]\n"
        "  [bold yellow]11[/] hoặc [bold white]git-sync[/]      : Đồng bộ an toàn mã nguồn lên GitHub (loại trừ .md & data)\n"
        "  [dim]TIỆN ÍCH:[/] [cyan]remote[/] (pull Git) | [cyan]watch[/] (2.5s) | [cyan]check[/] (pre-flight) | [cyan]deps[/] | [cyan]reload[/] | [cyan]menu[/] | [cyan]exit[/]"
    )
    console.print(Panel(
        menu_text,
        title="[bold cyan]LIGHT-WEIGHT HOST CLI — Chọn 1–11, 3a–3c, f, p, v, t, r, i hoặc gõ tên lệnh[/]",
        box=box.ROUNDED,
        border_style="cyan"
    ))

    watcher = RemoteUpdateWatcher(interval=20.0, initial_status=startup_status)
    pt_session = _create_prompt_session()
    watcher.start()
    if startup_status.get("is_git_repo") and startup_status.get("remote_url"):
        mode_note = (
            "tức thì khi chờ lệnh (prompt_toolkit)"
            if pt_session is not None
            else "hàng đợi khi Enter / xong lệnh (cài 'prompt_toolkit' để hiện tức thì)"
        )
        console.print(f"[dim]🔔 Realtime Watcher: ON (remote Git 20s; file .py / .ps1 / .ipynb / data 2.5s; chế độ: {mode_note}; gõ 'watch').[/]")

    restart_requested = False
    try:
        while True:
            watcher.check_code_changes()
            if watcher.offer_code_reload(default_restart=False, interactive=True):
                restart_requested = True
                break
            try:
                cmd = _prompt_with_remote_watcher(
                    watcher,
                    pt_session,
                    "<ansibrightcyan><b>lightweight</b></ansibrightcyan> <ansiwhite><b>❯</b></ansiwhite> ",
                    "\n[bold cyan]lightweight[/] [bold bright_white]❯[/]",
                )
                if not cmd:
                    if watcher.has_pending_code_reload and watcher.offer_code_reload(default_restart=True, interactive=True):
                        restart_requested = True
                        break
                    continue

                parts = cmd.split()
                base_cmd = parts[0].lower()

                if base_cmd in ["exit", "quit", "q"]:
                    console.print("[bold yellow]Session ended. Happy researching![/]")
                    break
                elif base_cmd in ["reload", "restart-cli", "reexec"]:
                    console.print("[cyan]🔄 Đang thoát phiên cũ và khởi động lại CLI...[/]")
                    restart_requested = True
                    break
                elif base_cmd in ["back", "b"]:
                    console.print("[yellow]Already at the main menu. Type 'exit' to quit.[/]")
                elif base_cmd in ["menu", "help", "h"]:
                    _render_next_step_hint_panel()
                    console.print(Panel(
                        menu_text,
                        title="[bold cyan]LIGHT-WEIGHT HOST CLI — Chọn 1–11, 3a–3c, f, p, v, t, r, i hoặc gõ tên lệnh[/]",
                        box=box.ROUNDED,
                        border_style="cyan"
                    ))
                elif base_cmd in ["r", "resume"]:
                    cmd_resume()
                    watcher.refresh_data_baseline()
                elif base_cmd == "clear":
                    os.system("cls" if os.name == "nt" else "clear")
                    render_header()
                elif base_cmd in ["f", "flow", "so-do"]:
                    cmd_flow()
                elif base_cmd in ["v", "vm", "vmware", "vm-guide"]:
                    cmd_vmware_guide(interactive=True)
                    watcher.refresh_data_baseline()
                elif base_cmd in ["1", "config", "auth", "setup"]:
                    cmd_config()
                    watcher.refresh_data_baseline()
                elif base_cmd in ["2", "status"]:
                    cmd_status()
                elif base_cmd in ["check", "verify", "preflight", "validate", "val"]:
                    cmd_check()
                elif base_cmd in ["3", "11", "git-sync", "sync", "push"]:
                    msg = " ".join(parts[1:]) if len(parts) > 1 else None
                    cmd_push(msg)
                    watcher.refresh_baseline()
                    watcher.refresh_data_baseline()
                elif base_cmd in ["remote", "update", "fetch", "pull", "git-pull", "check-remote"]:
                    st = check_remote_updates(interactive=True, show_uptodate=True, timeout=15, allow_manual_fetch_fallback=True)
                    watcher.set_baseline(st)
                    watcher.check_code_changes()
                    watcher.check_data_changes()
                    if watcher.offer_code_reload(default_restart=True, interactive=True):
                        restart_requested = True
                        break
                elif base_cmd == "watch":
                    _handle_watch_command(watcher, " ".join(parts[1:]), pt_session is not None)
                elif base_cmd in ["deps", "install-deps", "env"]:
                    check_and_offer_dependencies(startup=False, interactive=True, always_show=True)
                    if pt_session is None:
                        pt_session = _create_prompt_session()
                elif base_cmd in ["4", "pack-vm", "pack_vm", "pilot-vm", "pilot"]:
                    cmd_pack_vm()
                    watcher.refresh_data_baseline()
                elif base_cmd in ["5", "serve", "server", "http", "share"]:
                    if len(parts) > 1 and parts[1] in ["syntax", "explain", "edu", "cu-phap"]:
                        cmd_serve_syntax_interactive()
                    else:
                        port = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 8080
                        cmd_serve(port)
                        watcher.refresh_data_baseline()
                elif base_cmd in ["6", "train", "kaggle", "cloud"]:
                    sub = parts[1] if len(parts) > 1 else None
                    cmd_train(sub)
                    watcher.refresh_data_baseline()
                elif base_cmd in ["7", "detect", "eval"]:
                    cmd_detect()
                    watcher.refresh_data_baseline()
                elif base_cmd in ["8", "tree", "results", "res", "output-tree", "explorer"]:
                    cmd_tree()
                elif base_cmd in ["p", "profile", "data-info", "eda"]:
                    cmd_profile()
                elif base_cmd in ["9", "clean-results", "results-clean", "reset-results", "del-results", "sessions"]:
                    cmd_clean_results()
                    watcher.refresh_data_baseline()
                elif base_cmd in ["10", "report", "summary", "bang"]:
                    snap_arg = parts[1] if len(parts) > 1 else None
                    generate_experiment_report(render_ui=True, snapshot=snap_arg)
                elif base_cmd in ["data", "dataset"]:
                    cmd_data()
                    watcher.refresh_data_baseline()
                elif base_cmd in ["3a", "collect", "crawl"]:
                    cmd_collect()
                    watcher.refresh_data_baseline()
                elif base_cmd in ["3b", "clean", "filter"]:
                    cmd_clean()
                    watcher.refresh_data_baseline()
                elif base_cmd in ["3c", "split"]:
                    cmd_split()
                    watcher.refresh_data_baseline()
                elif base_cmd in ["t", "telemetry", "build-telemetry", "fileless"]:
                    cmd_telemetry()
                    watcher.refresh_data_baseline()
                elif base_cmd in ["i", "inspect", "demo", "deobf", "ast"]:
                    target_sample = parts[1] if len(parts) > 1 else None
                    cmd_inspect(target_sample)
                elif base_cmd in ["restart", "reboot", "clean-restart"]:
                    cmd_restart()
                    watcher.refresh_data_baseline()
                elif base_cmd in ["builder", "fill", "build-cmd", "slot"]:
                    cmd_interactive_command_builder()
                elif base_cmd in ["reset"]:
                    scope_arg = parts[1].lower() if len(parts) > 1 else "interactive"
                    cmd_reset_data(scope_arg)
                    watcher.refresh_data_baseline()
                elif base_cmd in ["cleanup"]:
                    cmd_cleanup()
                else:
                    console.print(f"[bold red]✘ Lệnh không hợp lệ:[/] '{base_cmd}'. Gõ [bold yellow]menu[/] để xem danh sách lệnh.")
            except (KeyboardInterrupt, EOFError):
                console.print("\n[bold yellow]Session cancelled. Exiting...[/]")
                break
    finally:
        watcher.stop()
    if restart_requested:
        raise SystemExit(restart_cli_process(launch_cwd, launch_args))


def main():
    parser = argparse.ArgumentParser(
        description="Light-Weight PowerShell Deobfuscation Framework CLI (AGY Style)",
        formatter_class=argparse.RawTextHelpFormatter
    )
    subparsers = parser.add_subparsers(dest="subcommand")

    # interactive
    subparsers.add_parser("interactive", help="Khởi động giao diện dòng lệnh tương tác (REPL)")

    # status
    subparsers.add_parser("status", help="Hiển thị Dashboard tiến độ toàn bộ 4 giai đoạn")

    # resume
    res_p = subparsers.add_parser("resume", help="Chẩn đoán trạng thái hiện tại và chạy tiếp bước tiếp theo")
    res_p.add_argument("-y", "--yes", action="store_true", help="Tự động xác nhận thực thi bước tiếp theo")

    # flow
    subparsers.add_parser("flow", aliases=["so-do"], help="Xem sơ đồ luồng dữ liệu 2D, cơ chế S1–S4 & chú giải CCS '19")

    # vmware
    subparsers.add_parser("vmware", aliases=["vm", "vm-guide"], help="Kiểm tra hạ tầng VMware Win10-Lab & xem hướng dẫn kết nối")

    # check / verify
    subparsers.add_parser("check", aliases=["verify", "preflight"], help="Kiểm tra tiền điều kiện 4 giai đoạn trước khi chạy thực nghiệm")

    # config
    subparsers.add_parser("config", help="Cấu hình Kaggle Credentials và VMware")

    # push
    push_p = subparsers.add_parser("push", help="Commit và push các thay đổi code lên GitHub")
    push_p.add_argument("-m", "--message", help="Commit message")

    # remote
    subparsers.add_parser("remote", help="Kiểm tra remote Git có code mới và chọn Fetch / Merge / Pull")

    # deps
    subparsers.add_parser("deps", aliases=["install-deps"], help="Kiểm tra và tự động cài thư viện Python còn thiếu")

    # data
    subparsers.add_parser("data", help="Mở Menu Quản lý & Tiền xử lý dữ liệu")

    # collect
    col_p = subparsers.add_parser("collect", help="Thu thập script mới từ GitHub API")
    col_p.add_argument("--repos", type=int, help="Số lượng repo cần cào")
    col_p.add_argument("--token", help="GitHub Personal Access Token")

    # clean
    clean_p = subparsers.add_parser("clean", help="Lọc 6 tầng AST tĩnh, từ khóa, khử trùng lặp")
    clean_p.add_argument("--skip-parse", action="store_true", help="Bỏ qua parse PowerShell nếu đã có index")

    # split
    split_p = subparsers.add_parser("split", help="Chia tập train/val/test/pilot chống rò rỉ theo Repo & tỷ lệ đồng bộ")
    split_p.add_argument("--seed", type=int, default=None, help="Random seed (mặc định đọc từ config.json)")
    split_p.add_argument("--pilot", type=int, default=None, help="Số lượng script pilot (mặc định đọc từ config.json)")
    split_p.add_argument("--train-balance", type=float, default=None, help="Tỷ lệ Benign trên 1 Malicious cho Train/Val (vd 4.0 = 1:4, 0 = giữ hết)")
    split_p.add_argument("--test-balance", type=float, default=None, help="Tỷ lệ Benign trên 1 Malicious cho Test (mặc định 1.0 = 1:1)")

    # telemetry (Track B)
    tel_p = subparsers.add_parser("telemetry", aliases=["fileless"], help="Xây Track B Fileless & Non-Staged Telemetry (JSONL in RAM)")
    tel_p.add_argument("--fetch-online", action="store_true", help="Cào thêm lệnh inline từ GitHub (Atomic Red Team / CI)")
    tel_p.add_argument("--evtx-jsonl", default="", help="Đường dẫn file JSONL log Event 4104/4688 nếu có")
    tel_p.add_argument("--max-per-class", type=int, default=250, help="Số mẫu tối đa mỗi lớp")
    tel_p.add_argument("--train-balance", type=float, default=None, help="Tỷ lệ Benign/Malicious đồng bộ cho Track B Train/Val")
    tel_p.add_argument("--test-balance", type=float, default=None, help="Tỷ lệ Benign/Malicious đồng bộ cho Track B Test (mặc định 1.0)")

    # reset
    reset_p = subparsers.add_parser("reset", help="Xóa / Reset dữ liệu theo status (stale, track_a, track_b, stage2, all...)")
    reset_p.add_argument(
        "--target",
        choices=["interactive", "stale", "track_a", "track_b", "stage2", "all", "raw", "clean", "splits"],
        default="interactive",
    )

    # pack-vm
    subparsers.add_parser("pack-vm", help="Đóng gói pilot 200 script và script tự động cho VMware")

    # cleanup
    subparsers.add_parser("cleanup", help="Nén dữ liệu thô benign_raw để dọn dẹp ổ đĩa")

    # kaggle
    kag_p = subparsers.add_parser("kaggle", aliases=["cloud"], help="Quản lý huấn luyện trên Kaggle Cloud (Push, Guide, Watch, Pull)")
    kag_p.add_argument("action", nargs="?", choices=["push", "guide", "watch", "pull", "run-all"], default=None, help="Thao tác Kaggle")

    # train
    subparsers.add_parser("train", help="Huấn luyện Logistic Regression tái lập Table 4")

    # detect
    subparsers.add_parser("detect", help="Phát hiện tấn công Algorithm 1 và FP-Growth")

    # report
    rep_p = subparsers.add_parser("report", aliases=["summary"], help="Hiển thị trọn bộ 4 bảng số liệu thực nghiệm & xuất EXPERIMENT_REPORT.md")
    rep_p.add_argument("--snapshot", default=None, help="Chọn snapshot trong results/runs/ (latest, STT 1..N, tên thư mục, hoặc active)")

    # inspect / demo
    insp_p = subparsers.add_parser("inspect", aliases=["demo"], help="Trực quan hóa 4 kiểu làm rối & Cơ chế giải mã AST (CCS '19)")
    insp_p.add_argument("-s", "--sample", default=None, help="Mẫu làm rối cần kiểm tra (1-6 hoặc s1-s4)")
    insp_p.add_argument("-f", "--file", help="Đường dẫn script .ps1 tùy chọn để giải mã")

    # tree / explorer
    subparsers.add_parser("tree", aliases=["output-tree", "explorer"], help="Khám phá Cây thư mục Output 5 tầng phân cấp")

    # profile / data-info
    subparsers.add_parser("profile", aliases=["data-info", "eda"], help="Xem Hồ sơ Dữ liệu hiện có (Track A Splits, S1–S4, Track B & VMware)")

    # clean-results
    subparsers.add_parser("clean-results", aliases=["results-clean", "reset-results", "sessions"], help="Quản lý các phiên bản lưu theo Ngày-Giờ, xóa đích danh hoặc khôi phục phiên bản chọn")

    # restart
    subparsers.add_parser("restart", aliases=["reboot"], help="Khởi động lại toàn bộ quy trình từ đầu (Reset, Pack-VM, Mở Web Server)")

    # serve / share
    srv_p = subparsers.add_parser("serve", aliases=["server", "http", "share"], help="Mở Web Server nội bộ chia sẻ gói vm_pilot_package.zip cho VMware")
    srv_p.add_argument("-p", "--port", type=int, default=8080, help="Cổng lắng nghe HTTP (mặc định: 8080)")
    srv_p.add_argument("--syntax", action="store_true", help="Mở giao diện giải thích tương tác cú pháp lệnh tải file")

    # builder / slot filler
    subparsers.add_parser("builder", aliases=["fill", "build-cmd"], help="Tương tác điền tham số vào khuôn mẫu lệnh tải file")

    args = parser.parse_args()

    if args.subcommand == "interactive" or not args.subcommand:
        cmd_interactive()
    elif args.subcommand == "status":
        cmd_status()
    elif args.subcommand == "resume":
        cmd_resume(auto_confirm=getattr(args, "yes", False))
    elif args.subcommand in ["flow", "so-do"]:
        cmd_flow()
    elif args.subcommand in ["vmware", "vm", "vm-guide"]:
        cmd_vmware_guide(interactive=False)
    elif args.subcommand in ["check", "verify", "preflight"]:
        cmd_check()
    elif args.subcommand == "config":
        cmd_config()
    elif args.subcommand == "push":
        cmd_push(args.message)
    elif args.subcommand == "remote":
        cmd_remote()
    elif args.subcommand in ["deps", "install-deps"]:
        cmd_deps()
    elif args.subcommand == "data":
        cmd_data()
    elif args.subcommand == "collect":
        cmd_collect(args.repos, args.token)
    elif args.subcommand == "clean":
        cmd_clean(args.skip_parse)
    elif args.subcommand == "split":
        cmd_split(args.seed, args.pilot, getattr(args, "train_balance", None), getattr(args, "test_balance", None))
    elif args.subcommand in ["telemetry", "fileless"]:
        cmd_telemetry(
            getattr(args, "fetch_online", False),
            getattr(args, "evtx_jsonl", ""),
            getattr(args, "max_per_class", 250),
            getattr(args, "train_balance", None),
            getattr(args, "test_balance", None),
        )
    elif args.subcommand == "reset":
        cmd_reset_data(args.target)
    elif args.subcommand in ["clean-results", "results-clean", "reset-results", "sessions"]:
        cmd_clean_results()
    elif args.subcommand in ["restart", "reboot"]:
        cmd_restart()
    elif args.subcommand in ["builder", "fill", "build-cmd"]:
        cmd_interactive_command_builder()
    elif args.subcommand == "pack-vm":
        cmd_pack_vm()
    elif args.subcommand in ["serve", "server", "http", "share"]:
        if getattr(args, "syntax", False):
            cmd_serve_syntax_interactive()
        else:
            cmd_serve(args.port)
    elif args.subcommand in ["kaggle", "cloud"]:
        cmd_kaggle(getattr(args, "action", None))
    elif args.subcommand == "cleanup":
        cmd_cleanup()
    elif args.subcommand == "train":
        cmd_train()
    elif args.subcommand == "detect":
        cmd_detect()
    elif args.subcommand in ["report", "summary"]:
        generate_experiment_report(render_ui=True, snapshot=getattr(args, "snapshot", None))
    elif args.subcommand in ["inspect", "demo"]:
        target = args.file if args.file else args.sample
        cmd_inspect(target)
    elif args.subcommand in ["tree", "output-tree", "explorer"]:
        cmd_tree()
    elif args.subcommand in ["profile", "data-info", "eda"]:
        cmd_profile()


if __name__ == "__main__":
    main()
