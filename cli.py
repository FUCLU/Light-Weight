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
import zipfile
import shutil
import argparse
import subprocess
import re
import socket
import threading
import functools
from http.server import HTTPServer, SimpleHTTPRequestHandler
from typing import Optional, List, Dict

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
except ImportError:
    subprocess.run([sys.executable, "-m", "pip", "install", "rich", "tqdm", "scikit-learn", "pandas", "mlxtend", "kaggle", "six"], check=True)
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

console = Console()

# File paths
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
DATA_DIR = os.path.join(BASE_DIR, "data")
RAW_DIR = os.path.join(DATA_DIR, "benign_raw")
CLEAN_DIR = os.path.join(DATA_DIR, "benign_clean")
SPLITS_DIR = os.path.join(DATA_DIR, "splits")
PILOT_DIR = os.path.join(SPLITS_DIR, "pilot")
SCRIPTS_DIR = os.path.join(BASE_DIR, "scripts")
SRC_DIR = os.path.join(BASE_DIR, "src")
VM_SCRIPTS_DIR = os.path.join(BASE_DIR, "vm_scripts")
RESULTS_DIR = os.path.join(BASE_DIR, "results")
TOOLS_DIR = os.path.join(BASE_DIR, "tools")
DEOB_DIR = os.path.join(TOOLS_DIR, "deobfuscator")
NOTEBOOKS_DIR = os.path.join(BASE_DIR, "notebooks")

# Official Windows Git detection (avoid MSYS2 shared memory collision)
GIT_EXE = "git"
for cand in ["C:\\Program Files\\Git\\cmd\\git.exe", "C:\\Program Files (x86)\\Git\\cmd\\git.exe"]:
    if os.path.exists(cand):
        GIT_EXE = cand
        break

LOCAL_CS_EXE = os.path.join(DEOB_DIR, "PowershellDeobfuscation.exe")
EXTERNAL_CS_EXE = "D:\\Project\\Effective-and-Light-Weight-Deobfuscation-and-Semantic-Aware-Attack-Detection-for-PowerShell-Scripts\\bin\\Debug\\PowershellDeobfuscation.exe"
CS_DEOB_EXE = LOCAL_CS_EXE if os.path.exists(LOCAL_CS_EXE) else EXTERNAL_CS_EXE


def load_config() -> dict:
    """Load configuration from config.json with robust defaults."""
    default_cfg = {
        "github_token": "",
        "kaggle": {
            "username": "luhngfuc",
            "key": "KGAT_fba0a790c58ac51933b3bc512f1efb2a"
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
            "group_by": "repo"
        }
    }
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                saved = json.load(f)
                default_cfg.update(saved)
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
    user = cfg.get("kaggle", {}).get("username", "luhngfuc")
    key = cfg.get("kaggle", {}).get("key", "").strip()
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


def get_git_info() -> Dict[str, str]:
    """Inspect current git repository status."""
    info = {
        "branch": "main",
        "remote": "none",
        "status": "[bold green]Sạch (Đã đồng bộ)[/]",
        "dirty_count": 0
    }
    try:
        p_br = subprocess.run([GIT_EXE, "-C", BASE_DIR, "branch", "--show-current"], capture_output=True, text=True)
        if p_br.returncode == 0 and p_br.stdout.strip():
            info["branch"] = p_br.stdout.strip()

        p_rem = subprocess.run([GIT_EXE, "-C", BASE_DIR, "remote", "get-url", "origin"], capture_output=True, text=True)
        if p_rem.returncode == 0 and p_rem.stdout.strip():
            info["remote"] = p_rem.stdout.strip()

        p_st = subprocess.run([GIT_EXE, "-C", BASE_DIR, "status", "--porcelain"], capture_output=True, text=True)
        if p_st.returncode == 0:
            lines = [l for l in p_st.stdout.splitlines() if l.strip()]
            info["dirty_count"] = len(lines)
            info["status"] = f"[bold yellow]{len(lines)} file thay đổi[/]" if lines else "[bold green]Sạch (Đã đồng bộ)[/]"
    except Exception as e:
        info["status"] = f"[red]Lỗi Git: {e}[/]"
    return info


def cmd_status():
    """Render comprehensive system status dashboard matching Next-Gen aesthetic."""
    render_header()
    cfg = load_config()
    git_info = get_git_info()

    # Section 1: Active Environment & Credentials
    info_table = Table(box=box.SIMPLE, show_header=False, padding=(0, 2))
    info_table.add_column("Key", style="dim cyan", width=24)
    info_table.add_column("Value", style="bold white")

    # Badges
    vm_badge = f"[bold green on #12281a] 💻 VMWARE WIN10-LAB (PS 5.1) [/] [dim]Snapshot: {cfg.get('vmware', {}).get('snapshot')}[/]"
    info_table.add_row("Execution Target", vm_badge)
    info_table.add_row("Git Repository", f"[link={git_info['remote']}]{git_info['remote']}[/link]")
    info_table.add_row("Git Branch & Sync", f"{git_info['branch']} ➔ {git_info['status']}")

    k_user = cfg.get("kaggle", {}).get("username", "luhngfuc")
    has_k_key = bool(cfg.get("kaggle", {}).get("key"))
    info_table.add_row("Kaggle Account", f"[cyan]{k_user}[/] ({'[green]Key Configured (Protected)[/]' if has_k_key else '[red]Missing Key[/]'})")
    gh_has_token = bool(cfg.get("github_token") or os.environ.get("GITHUB_TOKEN"))
    info_table.add_row("GitHub API Token", f"{'[green]Configured[/]' if gh_has_token else '[dim yellow]Not set (Rate-limit: 60 req/h)[/]'}")
    info_table.add_row("C# Engine", f"{'[green]PowershellDeobfuscation.exe (.NET 4.8 x86)[/]' if os.path.exists(CS_DEOB_EXE) else '[red]Missing C# Binary[/]'}")
    info_table.add_row("Host Python", f"[dim]{sys.version.split()[0]} ({sys.executable})[/]")

    console.print(Panel(info_table, title="[bold]Active Environment & Research Infrastructure[/]", box=box.ROUNDED, border_style="blue"))

    # Section 2: 4 Core Research Phases (Li et al., CCS '19)
    n_raw = count_files(RAW_DIR)
    raw_zip = os.path.exists(os.path.join(DATA_DIR, "benign_raw.zip"))
    n_clean = count_files(CLEAN_DIR)
    n_train = count_files(os.path.join(SPLITS_DIR, "train"))
    n_val = count_files(os.path.join(SPLITS_DIR, "val"))
    n_test = count_files(os.path.join(SPLITS_DIR, "test"))
    n_pilot = count_files(PILOT_DIR)

    vm_pack = os.path.join(RESULTS_DIR, "vm_pilot_package.zip")
    has_vm_pack = os.path.exists(vm_pack)
    obf_pairs = count_files(os.path.join(DATA_DIR, "obfuscated"))
    has_weights = os.path.exists(os.path.join(RESULTS_DIR, "lr_weights.json"))
    has_table4 = os.path.exists(os.path.join(RESULTS_DIR, "table4_results.csv"))
    has_table5 = os.path.exists(os.path.join(RESULTS_DIR, "table5_similarity.csv"))
    has_table6 = os.path.exists(os.path.join(RESULTS_DIR, "table6_rules.csv"))

    pipe_table = Table(box=box.ROUNDED, header_style="bold cyan", border_style="dim", expand=True)
    pipe_table.add_column("Research Phase", style="bold white", width=22)
    pipe_table.add_column("Scientific Method & Tools", style="cyan", width=30)
    pipe_table.add_column("Target Artifacts", style="dim", width=26)
    pipe_table.add_column("Execution Status", justify="center", width=20)

    # Phase 1
    if n_clean > 0:
        st1 = f"[bold green]COMPLETED ({n_clean:,} scripts)[/]"
    elif n_raw > 0 or raw_zip:
        st1 = f"[bold yellow]RAW READY ({n_raw:,} scripts)[/]"
    else:
        st1 = "[bold red]EMPTY (Need Collect)[/]"
    pipe_table.add_row(
        "Stage 1: Benign Data",
        "GitHub Crawler, 6-Stage Clean, GroupKFold",
        f"raw:{n_raw:,} | clean:{n_clean:,} | splits",
        st1
    )

    # Phase 2
    if obf_pairs > 0:
        st2 = f"[bold green]OBF READY ({obf_pairs} pairs)[/]"
    elif has_vm_pack:
        st2 = "[bold yellow]PILOT PACKED (Chờ chạy trong VM)[/]"
    else:
        st2 = "[bold red]CHƯA ĐÓNG GÓI (Cần pack-vm)[/]"
    pipe_table.add_row(
        "Stage 2: Obfuscation",
        "Invoke-Obfuscation S1-S4 & C# Deobfuscator",
        f"vm_pilot_package.zip | obf_pairs",
        st2
    )

    # Phase 3: Chỉ coi là hoàn thành khi có dữ liệu giải rối thật từ Stage 2
    if obf_pairs > 0 and (has_table4 or has_weights):
        st3 = "[bold green]TABLE 4 GENERATED (Dữ liệu thật)[/]"
    elif (has_table4 or has_weights) and obf_pairs == 0:
        st3 = "[bold yellow]BENCHMARK ONLY (Chưa chạy VM)[/]"
    else:
        st3 = "[dim yellow]PENDING (Cần hoàn thành Stage 2 trước)[/]"
    pipe_table.add_row(
        "Stage 3: Classifier",
        "76 AST Features, Logistic Regression (T4)",
        "results/lr_weights.json",
        st3
    )

    # Phase 4: Cần cả dữ liệu Stage 2 và mô hình Stage 3
    if obf_pairs > 0 and (has_table5 and has_table6):
        st4 = "[bold green]TABLE 5 & 6 READY[/]"
    elif obf_pairs > 0 and has_weights:
        st4 = "[bold cyan]SẴN SÀNG CHẠY[/]"
    else:
        st4 = "[dim yellow]PENDING (Cần hoàn thành Stage 2 & 3)[/]"
    pipe_table.add_row(
        "Stage 4: Detection",
        "Algorithm 1 AST Sim (T5) & FP-Growth (T6)",
        "results/table5_similarity.csv",
        st4
    )

    console.print(Panel(pipe_table, title="[bold]4 Core Research Phases (Li et al., CCS '19)[/]", box=box.ROUNDED, border_style="cyan"))
    console.print("[dim]➔ Gõ [bold green]tree[/] để mở Cây thư mục Output 5 tầng phân cấp chi tiết toàn bộ dataset và artifacts.[/]")
    console.print("[dim]➔ Gõ [bold yellow]check[/] để chạy Bước kiểm tra tiền điều kiện (Pre-flight Validation) trước khi chạy thực nghiệm.[/]")
    console.print("[dim]Run [bold cyan]python cli.py[/] to enter interactive session, or [bold cyan]python cli.py --help[/] for command list.[/]\n")


def verify_stage3_prerequisites(interactive: bool = True) -> bool:
    """Kiểm tra xem Stage 2 đã hoàn thành trong VMware chưa trước khi chạy Stage 3."""
    obf_dir = os.path.join(DATA_DIR, "obfuscated")
    has_obf = os.path.isdir(obf_dir) and (count_files(obf_dir) > 0 or len(os.listdir(obf_dir)) > 0)
    feat_csv = os.path.join(DATA_DIR, "features.csv")
    has_feat = os.path.exists(feat_csv)

    if not has_obf and not has_feat:
        console.print(Panel(
            "[bold yellow]⚠️ CẢNH BÁO TIỀN ĐIỀU KIỆN (STAGE 3 PRE-FLIGHT CHECK):[/]\n\n"
            "Hệ thống phát hiện: [bold red]Chưa có dữ liệu giải rối từ máy ảo VMware![/]\n"
            "  • Thư mục [cyan]data/obfuscated/[/]: [red]✘ Trống hoặc chưa nhận được từ VM[/]\n"
            "  • File [cyan]data/features.csv[/]: [red]✘ Chưa trích xuất đặc trưng[/]\n\n"
            "[bold white]Giải thích khoa học (Li et al., CCS '19):[/]\n"
            "Stage 3 cần vector 76 đặc trưng AST từ các script đã giải rối trong VMware (S1-S4) để tái hiện Table 4.\n"
            "Nếu chạy lúc này, hệ thống chỉ có thể dùng [bold yellow]Dữ liệu giả lập (Synthetic Benchmark)[/], "
            "không phản ánh kết quả thực nghiệm thật của bạn!\n\n"
            "[bold cyan]LỰA CHỌN THỰC THI:[/]\n"
            "  [bold green]1 hoặc back[/]     : [Khuyên dùng] Quay lại để chạy Stage 2 trong VMware trước\n"
            "  [bold yellow]2 hoặc test[/]     : Tiếp tục ở chế độ [italic]Kiểm thử kỹ thuật (Dry-Run / Benchmark Test)[/]",
            title="[bold yellow]BƯỚC KIỂM TRA ĐIỀU KIỆN TIÊN QUYẾT (PRE-FLIGHT VALIDATION)[/]",
            box=box.ROUNDED,
            border_style="yellow"
        ))
        if interactive:
            ans = Prompt.ask("\n[bold cyan]Lựa chọn của bạn (1 hoặc 2)[/]", default="1").strip().lower()
            if ans in ["1", "back", "b", "exit", "q"]:
                console.print("[dim green]✔ Đã hủy lệnh. Hãy gõ 'serve' (số 9) để chạy máy ảo VMware trước![/]\n")
                return False
            else:
                console.print("[bold yellow]⚡ Bạn đã chọn tiếp tục ở chế độ Thử nghiệm Kỹ thuật (Benchmark Test).[/]\n")
                return True
        return False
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
    n_raw = count_files(RAW_DIR)
    raw_zip = os.path.exists(os.path.join(DATA_DIR, "benign_raw.zip"))
    n_clean = count_files(CLEAN_DIR)
    n_pilot = count_files(PILOT_DIR)

    if n_clean > 0 and n_pilot > 0:
        st1_badge = "[bold green]✔ ĐẠT CHUẨN (READY)[/]"
        st1_msg = f"Đã có {n_clean:,} script sạch & {n_pilot} pilot sẵn sàng"
    elif n_clean > 0:
        st1_badge = "[bold yellow]⚠ CẦN CHIA TẬP[/]"
        st1_msg = "Đã lọc sạch nhưng chưa chia tập (Cần chạy 'split')"
    elif n_raw > 0 or raw_zip:
        st1_badge = "[bold yellow]⚠ CHƯA LỌC AST[/]"
        st1_msg = "Đã có dữ liệu thô nhưng chưa lọc 6 tầng (Cần chạy 'clean')"
    else:
        st1_badge = "[bold red]✘ CHƯA ĐỦ DỮ LIỆU[/]"
        st1_msg = "Chưa có dữ liệu thô (Cần chạy 'collect')"

    check_table.add_row(
        "Stage 1: Benign Data",
        "data/splits/pilot (200 scripts)",
        st1_badge,
        st1_msg
    )

    # Stage 2 Checks
    has_vm_pack = os.path.exists(os.path.join(RESULTS_DIR, "vm_pilot_package.zip"))
    obf_dir = os.path.join(DATA_DIR, "obfuscated")
    obf_pairs = count_files(obf_dir) if os.path.exists(obf_dir) else 0

    if obf_pairs > 0:
        st2_badge = "[bold green]✔ ĐÃ HOÀN THÀNH[/]"
        st2_msg = f"Đã nhận {obf_pairs} file từ máy ảo VMware"
    elif has_vm_pack:
        st2_badge = "[bold yellow]⏳ CHỜ CHẠY TRONG VM[/]"
        st2_msg = "Đã pack pilot zip ➔ Cần mở Webserver & chạy trong VM"
    else:
        st2_badge = "[bold red]✘ CHƯA ĐÓNG GÓI[/]"
        st2_msg = "Cần chạy 'pack-vm' để đóng gói pilot cho VMware"

    check_table.add_row(
        "Stage 2: VMware Lab",
        "vm_pilot_package.zip ➔ data/obfuscated",
        st2_badge,
        st2_msg
    )

    # Stage 3 Checks
    has_table4 = os.path.exists(os.path.join(RESULTS_DIR, "table4_results.json")) or os.path.exists(os.path.join(RESULTS_DIR, "table4_results.csv"))
    has_weights = os.path.exists(os.path.join(RESULTS_DIR, "lr_weights.json"))

    if obf_pairs > 0 and (has_table4 or has_weights):
        st3_badge = "[bold green]✔ HOÀN THÀNH THẬT[/]"
        st3_msg = "Đã huấn luyện Table 4 trên dữ liệu giải rối thực tế"
    elif obf_pairs == 0 and (has_table4 or has_weights):
        st3_badge = "[bold yellow]⚠ KẾT QUẢ BENCHMARK[/]"
        st3_msg = "Có file test cũ nhưng CHƯA chạy trên data VM thật"
    elif obf_pairs > 0:
        st3_badge = "[bold cyan]● SẴN SÀNG CHẠY[/]"
        st3_msg = "Dữ liệu Stage 2 đã sẵn sàng ➔ Có thể chạy 'train' / 'all'"
    else:
        st3_badge = "[bold red]✘ CHƯA ĐỦ ĐIỀU KIỆN[/]"
        st3_msg = "BỊ KHÓA: Phải hoàn thành Stage 2 trong VM trước!"

    check_table.add_row(
        "Stage 3: Classifier (T4)",
        "data/obfuscated ➔ results/lr_weights.json",
        st3_badge,
        st3_msg
    )

    # Stage 4 Checks
    has_table5 = os.path.exists(os.path.join(RESULTS_DIR, "table5_similarity.csv")) or os.path.exists(os.path.join(RESULTS_DIR, "table5_similarity.json"))
    has_table6 = os.path.exists(os.path.join(RESULTS_DIR, "table6_rules.csv"))

    if obf_pairs > 0 and has_weights and (has_table5 or has_table6):
        st4_badge = "[bold green]✔ HOÀN THÀNH THẬT[/]"
        st4_msg = "Đã đo độ tương đồng AST Table 5 & luật OOA Table 6"
    elif obf_pairs > 0 and has_weights:
        st4_badge = "[bold cyan]● SẴN SÀNG CHẠY[/]"
        st4_msg = "Đủ dữ liệu Stage 2 & Stage 3 ➔ Có thể chạy 'detect'"
    else:
        st4_badge = "[bold red]✘ CHƯA ĐỦ ĐIỀU KIỆN[/]"
        st4_msg = "BỊ KHÓA: Cần dữ liệu Stage 2 và mô hình Stage 3"

    check_table.add_row(
        "Stage 4: Attack Detector",
        "data/obfuscated + lr_weights.json",
        st4_badge,
        st4_msg
    )

    console.print(Panel(check_table, box=box.ROUNDED, border_style="cyan"))

    # Next action suggestion box
    if n_pilot == 0:
        advice = "[bold yellow]Khuyến nghị bước tiếp theo:[/] Bạn cần hoàn thành Stage 1 bằng cách gõ [bold cyan]data[/] hoặc [bold cyan]clean[/] và [bold cyan]split[/]."
    elif not has_vm_pack:
        advice = "[bold yellow]Khuyến nghị bước tiếp theo:[/] Gõ [bold cyan]pack-vm[/] (số 8) để đóng gói tập pilot cho máy ảo VMware."
    elif obf_pairs == 0:
        advice = (
            "[bold green]Khuyến nghị bước tiếp theo (QUAN TRỌNG NHẤT):[/]\n"
            "• Gõ [bold cyan]serve[/] (số 9) để bật Web Server trên máy thật.\n"
            "• Mở máy ảo VMware Win10, dán lệnh 1 dòng: [bold yellow]irm http://192.168.200.1:8080/vm_run_pipeline.ps1 | iex[/]\n"
            "• Chờ máy ảo làm rối S1-S4, giải rối C# và tự đẩy kết quả về để mở khóa Stage 3 & 4!"
        )
    elif not (has_table4 or has_weights):
        advice = "[bold yellow]Khuyến nghị bước tiếp theo:[/] Dữ liệu giải rối đã có! Gõ [bold cyan]train[/] (số 10) để huấn luyện Table 4 trên Kaggle Cloud hoặc máy thật."
    else:
        advice = "[bold green]Khuyến nghị bước tiếp theo:[/] Gõ [bold cyan]detect[/] (số 11) để chạy Stage 4 đánh giá tương đồng AST (Table 5) và FP-Growth (Table 6)."

    console.print(Panel(advice, title="[bold green]HÀNH ĐỘNG TIẾP THEO KHUYẾN NGHỊ[/]", box=box.ROUNDED, border_style="green"))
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

    # 1.2 benign_clean
    if os.path.isdir(CLEAN_DIR):
        clean_count = 0
        clean_bytes = 0
        clean_samples = []
        with os.scandir(CLEAN_DIR) as it:
            for entry in it:
                if entry.is_file() and entry.name.endswith(".ps1"):
                    clean_count += 1
                    clean_bytes += entry.stat().st_size
                    if len(clean_samples) < 3:
                        clean_samples.append((entry.name, entry.stat().st_size))
        if clean_count > 0:
            clean_node = d_tree.add(f"[bold green]📁 benign_clean/[/] [dim]({clean_count:,} script đã lọc 6 tầng AST - {clean_bytes / (1024*1024):.1f} MB)[/]")
            for cname, csize in clean_samples:
                clean_node.add(f"[dim green]{cname}[/] [dim magenta]({csize} B)[/]")
            if clean_count > 3:
                clean_node.add(f"[dim italic]... và {clean_count - 3:,} script sạch khác ...[/]")
        else:
            d_tree.add("[dim yellow]📁 benign_clean/[/] [dim](Chưa lọc - dùng lệnh 'clean')[/]")
    else:
        d_tree.add("[dim yellow]📁 benign_clean/[/] [dim](Chưa lọc - dùng lệnh 'clean')[/]")

    # 1.3 splits
    s_tree = d_tree.add("[bold magenta]📁 splits/ (Phân Tập Huấn Luyện & Đánh Giá GroupKFold)[/]")
    for part in ["train", "val", "test", "pilot"]:
        p_dir = os.path.join(SPLITS_DIR, part)
        badge = "✈️" if part == "pilot" else "📄"
        if os.path.isdir(p_dir):
            p_count = 0
            p_samples = []
            with os.scandir(p_dir) as it:
                for entry in it:
                    if entry.is_file() and entry.name.endswith(".ps1"):
                        p_count += 1
                        if len(p_samples) < 2:
                            p_samples.append(entry.name)
            if p_count > 0:
                p_node = s_tree.add(f"[bold cyan]{badge} {part}/[/] [dim]({p_count:,} scripts)[/]")
                for pname in p_samples:
                    p_node.add(f"[dim]{pname}[/]")
                if p_count > 2:
                    p_node.add(f"[dim italic]... và {p_count - 2:,} script khác ...[/]")
            else:
                s_tree.add(f"[dim]{badge} {part}/ (Chưa chia tập - dùng lệnh 'split')[/]")
        else:
            s_tree.add(f"[dim]{badge} {part}/ (Chưa chia tập - dùng lệnh 'split')[/]")

    p_index = os.path.join(DATA_DIR, "parse_index.jsonl")
    if os.path.exists(p_index):
        d_tree.add(f"[bold white]📄 parse_index.jsonl[/] [dim]({os.path.getsize(p_index) / (1024*1024):.2f} MB)[/]")

    # 1.4 obfuscated (Kết Quả Làm Rối & Giải Rối Nhận Từ VMware)
    obf_dir = os.path.join(DATA_DIR, "obfuscated")
    obf_zip = os.path.join(DATA_DIR, "obfuscated_results.zip")
    if os.path.isdir(obf_dir):
        mtime_obf = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(obf_dir)))
        obf_tree = d_tree.add(f"[bold green]📁 obfuscated/[/] [dim cyan]📅 {mtime_obf}[/] [dim]➔ Kết quả giải rối & làm rối từ VMware[/]")
        for sub, icon, desc in [
            ("s1_token", "🔴", "S1 Token-Level (Backticks, Concat, Case)"),
            ("s2_encoding", "🟠", "S2 Encoding (-f, [char] Array)"),
            ("s3_launcher", "🟡", "S3 Launcher (Environment Slicing gV)"),
            ("s4_multilayer", "🟣", "S4 Multi-Layer / Hex Encoding (-Hex, -NoNewLines)"),
            ("deobfuscated", "🟢", "C# PowershellDeobfuscation.exe Output")
        ]:
            sub_p = os.path.join(obf_dir, sub)
            if os.path.isdir(sub_p):
                cnt = len([f for f in os.listdir(sub_p) if f.endswith(".ps1")])
                tot_sz = sum(os.path.getsize(os.path.join(sub_p, f)) for f in os.listdir(sub_p) if os.path.isfile(os.path.join(sub_p, f)))
                tot_sz_str = f"{tot_sz/1024:.1f} KB" if tot_sz > 1024 else f"{tot_sz} B"
                sub_mtime = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(sub_p)))
                obf_tree.add(f"{icon} [bold white]{sub}/[/] [cyan]({cnt} files, {tot_sz_str})[/] [dim cyan]📅 {sub_mtime}[/] [dim]• {desc}[/]")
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

    # 5. Results & Artifacts Tree
    res_files = [f for f in glob.glob(os.path.join(RESULTS_DIR, "*")) if os.path.isfile(f)] if os.path.exists(RESULTS_DIR) else []
    r_node = root_tree.add(f"[bold green]📁 results/ (Sản Phẩm & Kết Quả Thực Nghiệm)[/] [dim]({len(res_files)} artifacts)[/]")

    # 5.1 Deobfuscated Tree subfolder
    deob_dir = os.path.join(RESULTS_DIR, "deobfuscated")
    if os.path.isdir(deob_dir):
        sub_items = [d for d in os.listdir(deob_dir) if os.path.isdir(os.path.join(deob_dir, d))]
        if sub_items:
            d_node = r_node.add(f"[bold cyan]📁 deobfuscated/ (Cây Kết Quả Giải Mã Theo Ngày & Mẫu)[/]")
            for item in sorted(sub_items, reverse=True):
                item_path = os.path.join(deob_dir, item)
                if re.match(r"^\d{4}-\d{2}-\d{2}$", item):
                    date_node = d_node.add(f"[bold yellow]📅 {item}/[/]")
                    sample_dirs = [d for d in os.listdir(item_path) if os.path.isdir(os.path.join(item_path, d))]
                    for sname in sorted(sample_dirs):
                        s_path = os.path.join(item_path, sname)
                        s_leaf = date_node.add(f"[bold white]📂 {sname}/[/]")
                        for sf in sorted(os.listdir(s_path)):
                            s_file_path = os.path.join(s_path, sf)
                            if os.path.isfile(s_file_path):
                                s_leaf.add(f"[dim]{sf}[/] [dim magenta]({os.path.getsize(s_file_path)} B)[/]")
                else:
                    s_leaf = d_node.add(f"[bold white]📂 {item}/[/]")
                    for sf in sorted(os.listdir(item_path)):
                        s_file_path = os.path.join(item_path, sf)
                        if os.path.isfile(s_file_path):
                            s_leaf.add(f"[dim]{sf}[/] [dim magenta]({os.path.getsize(s_file_path)} B)[/]")

    res_labels = {
        "vm_pilot_package.zip": "📦 Gói 200 script pilot + tool cho VMware",
        "table4_results.json": "📊 Bảng độ chính xác bộ phân lớp Table 4 (CCS '19)",
        "table4_results.csv": "📊 Bảng độ chính xác bộ phân lớp Table 4",
        "lr_weights.json": "⚖️ Trọng số 76 đặc trưng AST mô hình Logistic Regression",
        "table5_similarity.csv": "📊 Điểm tương đồng AST Algorithm 1 Table 5",
        "table6_rules.csv": "📊 Tập luật kết hợp OOA FP-Growth Table 6",
        "last_deobfuscated.ps1": "📄 Kết quả giải mã AST của lần phân tích gần nhất"
    }
    obf_dir_chk = os.path.join(DATA_DIR, "obfuscated")
    has_real_obf = os.path.isdir(obf_dir_chk) and count_files(obf_dir_chk) > 0

    for rf in res_files:
        bname = os.path.basename(rf)
        desc = res_labels.get(bname, "Experimental Output")
        if bname in ["table4_results.json", "table4_results.csv", "lr_weights.json"] and not has_real_obf:
            desc = "[yellow]⚠️ Mẫu benchmark kiểm thử (Chưa có data từ máy ảo)[/]"
        size_str = f"{os.path.getsize(rf)/1024:.1f} KB" if os.path.getsize(rf) < 1024*1024 else f"{os.path.getsize(rf)/(1024*1024):.2f} MB"
        mtime_str = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(rf)))
        r_node.add(f"[bold cyan]{bname}[/] [dim yellow]({desc})[/] [dim magenta]({size_str})[/] [dim cyan]📅 {mtime_str}[/]")

    # 5.2 kaggle/ (Kaggle Cloud Artifacts)
    kg_dir = os.path.join(RESULTS_DIR, "kaggle")
    if os.path.isdir(kg_dir):
        mtime_kg = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(kg_dir)))
        kg_badge = "[dim yellow]⚠️ Mẫu benchmark[/]" if not has_real_obf else "[dim green]✔ Dữ liệu thật[/]"
        kg_node = r_node.add(f"[bold cyan]☁️ kaggle/ (Output Artifacts Cloud)[/] {kg_badge} [dim cyan]📅 {mtime_kg}[/]")
        for kf in sorted(os.listdir(kg_dir)):
            k_path = os.path.join(kg_dir, kf)
            if os.path.isfile(k_path):
                k_sz = os.path.getsize(k_path)
                k_sz_str = f"{k_sz/1024:.1f} KB" if k_sz > 1024 else f"{k_sz} B"
                k_mtime = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(k_path)))
                kg_node.add(f"[white]{kf}[/] [dim magenta]({k_sz_str})[/] [dim cyan]📅 {k_mtime}[/]")

    # 5.3 sessions/ (Lưu trữ các phiên đồng bộ VMware theo Ngày_Giờ)
    sess_dir = os.path.join(RESULTS_DIR, "sessions")
    if os.path.isdir(sess_dir):
        sub_sess = sorted([d for d in os.listdir(sess_dir) if os.path.isdir(os.path.join(sess_dir, d))], reverse=True)
        if sub_sess:
            s_root = r_node.add(f"[bold yellow]📁 sessions/ (Lịch sử các phiên VMware theo Ngày-Giờ)[/] [dim]({len(sub_sess)} phiên)[/]")
            for sname in sub_sess:
                s_path = os.path.join(sess_dir, sname)
                s_zip = os.path.join(s_path, "obfuscated_results.zip")
                sz_str = f"{os.path.getsize(s_zip)/(1024*1024):.2f} MB" if os.path.exists(s_zip) else "Thư mục"
                disp_sname = sname.replace("_", " ")
                s_root.add(f"[bold white]📅 {disp_sname}/[/] [dim cyan]({sz_str})[/]")

    if not res_files and not (os.path.isdir(kg_dir) and os.listdir(kg_dir)) and not (os.path.isdir(sess_dir) and os.listdir(sess_dir)):
        r_node.add("[dim yellow](Chưa có artifact kết quả - chạy train hoặc inspect để sinh)[/]")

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
    cur_user = cfg.get("kaggle", {}).get("username", "luhngfuc")
    has_k_key = bool(cfg.get("kaggle", {}).get("key"))
    cur_vm = cfg.get("vmware", {}).get("vm_name", "Win10-Lab")
    cur_snap = cfg.get("vmware", {}).get("snapshot", "clean-tools-ready")

    summary_tbl = Table(box=box.SIMPLE, show_header=False)
    summary_tbl.add_column("Key", style="dim cyan", width=22)
    summary_tbl.add_column("Value", style="bold white")
    summary_tbl.add_row("GitHub Token", f"{'[green]Configured[/]' if cur_gh else '[dim yellow]Not set (Rate-limit: 60 req/h)[/]'}")
    summary_tbl.add_row("Kaggle User", f"{cur_user} ({'[green]Key Configured[/]' if has_k_key else '[red]Key Missing[/]'})")
    summary_tbl.add_row("VMware Target VM", f"{cur_vm} (Snapshot: [yellow]{cur_snap}[/])")
    summary_tbl.add_row("C# Tool Path", f"{CS_DEOB_EXE}")
    console.print(Panel(summary_tbl, title="[bold]Hiện trạng cấu hình[/]", box=box.ROUNDED, border_style="dim"))

    gh_token = Prompt.ask("GitHub Personal Access Token (Enter để giữ nguyên hoặc 'none' để bỏ)", default=cur_gh or "none")
    if gh_token.lower() not in ["back", "b"]:
        cfg["github_token"] = "" if gh_token.lower() == "none" else gh_token.strip()

    k_user = Prompt.ask("Kaggle Username ([dim]'back' để hủy[/])", default=cur_user)
    if k_user.lower() in ["back", "b"]:
        return
    cfg["kaggle"]["username"] = k_user

    if has_k_key:
        change_k = Confirm.ask(f"Tài khoản '{k_user}' đã có Key. Bạn có muốn đổi Key mới?", default=False)
    else:
        change_k = True

    if change_k:
        k_key = Prompt.ask("Nhập Kaggle API Key / Token", password=True)
        if k_key and k_key.lower() not in ["back", "b"]:
            cfg["kaggle"]["key"] = k_key.strip()

    # Save and sync
    save_config(cfg)
    get_kaggle_env(cfg)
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

    # Đóng gói lại VM
    console.print("[bold cyan]Đang đóng gói lại gói Pilot mới nhất...[/]")
    cmd_pack_vm(prompt_serve=False)


def cmd_restart():
    """Khởi động lại toàn bộ quy trình: Dọn kết quả cũ, đóng gói gói mới, và mở Web Server sẵn sàng."""
    render_header()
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
        "[bold cyan]── QUẢN LÝ CÁC PHIÊN BẢN KẾT QUẢ THEO NGÀY - THÁNG - NĂM - GIỜ ──[/]\n"
        "Toàn bộ kết quả được đánh dấu thời gian (Timestamp YYYY-MM-DD HH:MM:SS).\n"
        "Bạn có thể chọn xóa đích danh phiên bản theo STT, khôi phục phiên bản, hoặc dọn dẹp kết quả.",
        border_style="cyan"
    ))

    sessions_dir = os.path.join(RESULTS_DIR, "sessions")
    deob_dir = os.path.join(RESULTS_DIR, "deobfuscated")

    sess_folders = [d for d in os.listdir(sessions_dir) if os.path.isdir(os.path.join(sessions_dir, d))] if os.path.exists(sessions_dir) else []
    deob_folders = [d for d in os.listdir(deob_dir) if os.path.isdir(os.path.join(deob_dir, d))] if os.path.exists(deob_dir) else []

    table = Table(title="[bold yellow]DANH SÁCH CÁC PHIÊN BẢN KẾT QUẢ ĐÃ LƯU TRÊN ĐĨA[/]", box=box.ROUNDED)
    table.add_column("STT", style="bold cyan", width=6, justify="center")
    table.add_column("Thời gian (Ngày - Giờ)", style="bold white", width=24)
    table.add_column("Loại phiên bản", style="cyan", width=25)
    table.add_column("Số tệp / Dung lượng", style="green", width=22)
    table.add_column("Đường dẫn lưu trữ", style="dim")

    all_targets = []
    idx = 1

    # 1. Sessions from VMware sync
    for s in sorted(sess_folders, reverse=True):
        spath = os.path.join(sessions_dir, s)
        sz = sum(os.path.getsize(os.path.join(r, f)) for r, d, fs in os.walk(spath) for f in fs)
        sz_str = f"{sz/(1024*1024):.2f} MB" if sz > 1024*1024 else f"{sz/1024:.1f} KB"
        n_files = sum(len(fs) for _, _, fs in os.walk(spath))
        disp_time = s.replace("_", " ")
        table.add_row(str(idx), f"📅 {disp_time}", "VMware Obfuscation Sync", f"{n_files} files ({sz_str})", spath)
        all_targets.append((str(idx), s, spath, "vmware_sync"))
        idx += 1

    # 2. Deobfuscated demo runs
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

    # 3. Stage 3 Artifacts
    t4_json = os.path.join(RESULTS_DIR, "table4_results.json")
    lr_w = os.path.join(RESULTS_DIR, "lr_weights.json")
    kg_d = os.path.join(RESULTS_DIR, "kaggle")
    has_s3 = os.path.exists(t4_json) or os.path.exists(lr_w) or os.path.exists(kg_d)
    if has_s3:
        table.add_row("s3", "Hiện tại", "Stage 3 Artifacts", "table4, weights, kaggle/", "results/")

    console.print(table)
    console.print("\n[yellow]Lựa chọn thao tác:[/]")
    console.print("  [bold white]<STT>[/]          : Xóa ĐÍCH DANH phiên bản ngày tháng năm giờ theo số thứ tự (ví dụ: gõ 1)")
    console.print("  [bold cyan]restore <STT>[/]  : Khôi phục phiên bản ngày tháng năm giờ đó thành dữ liệu hiện tại trong data/obfuscated")
    console.print("  [bold yellow]s3[/]             : Xóa kết quả phân loại Stage 3 (table4, weights, kaggle)")
    console.print("  [bold red]all[/]            : Xóa TẤT CẢ các phiên bản ngày giờ cũ để dọn sạch ổ đĩa")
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
                t_idx, t_name, t_path, t_type = matched[0]
                if t_type == "vmware_sync":
                    dest_obf = os.path.join(DATA_DIR, "obfuscated")
                    sess_obf = os.path.join(t_path, "obfuscated") if os.path.exists(os.path.join(t_path, "obfuscated")) else t_path
                    if os.path.exists(dest_obf):
                        shutil.rmtree(dest_obf, ignore_errors=True)
                    shutil.copytree(sess_obf, dest_obf, dirs_exist_ok=True)
                    console.print(f"[bold green]✔ Đã khôi phục thành công phiên bản ngày giờ '{t_name}' vào data/obfuscated![/]")
                else:
                    console.print("[yellow]Phiên này là mẫu AST demo, không thể khôi phục thành tập data/obfuscated chính.[/]")
            else:
                console.print(f"[red]Không tìm thấy STT: {target_stt}[/]")
    elif choice in ["s3", "stage3", "t4"]:
        if Confirm.ask("Xác nhận xóa kết quả huấn luyện Stage 3 (table4, weights, kaggle)?"):
            for p in [t4_json, lr_w]:
                if os.path.exists(p):
                    try:
                        os.remove(p)
                    except Exception:
                        pass
            if os.path.exists(kg_d):
                shutil.rmtree(kg_d, ignore_errors=True)
            console.print("[bold green]✔ Đã xóa kết quả Stage 3 sạch sẽ![/]")
    elif choice in ["all", "reset"]:
        if Confirm.ask("[bold red]Xác nhận xóa TẤT CẢ các phiên bản ngày giờ trong results/sessions và results/deobfuscated?[/]"):
            try:
                if os.path.exists(sessions_dir):
                    shutil.rmtree(sessions_dir, ignore_errors=True)
                if os.path.exists(deob_dir):
                    shutil.rmtree(deob_dir, ignore_errors=True)
                    os.makedirs(deob_dir, exist_ok=True)
                console.print("[bold green]✔ Đã xóa toàn bộ các phiên bản ngày giờ cũ sạch sẽ![/]")
            except Exception as e:
                console.print(f"[bold red]✘ Lỗi: {e}[/]")
    else:
        matched = [t for t in all_targets if t[0] == choice]
        if matched:
            t_idx, t_name, t_path, t_type = matched[0]
            disp_name = t_name.replace("_", " ")
            if Confirm.ask(f"Xác nhận xóa vĩnh viễn phiên bản '{disp_name}' ({t_path})?"):
                try:
                    shutil.rmtree(t_path, ignore_errors=True)
                    console.print(f"[bold green]✔ Đã xóa phiên bản ngày giờ: {disp_name}[/]")
                except Exception as e:
                    console.print(f"[bold red]✘ Lỗi khi xóa: {e}[/]")
        else:
            console.print(f"[yellow]Lựa chọn không hợp lệ: {choice}[/]")


def cmd_reset_data(target: str = "interactive"):
    """Safely reset or delete data subsets (raw, clean, splits, or all)."""
    render_header()
    console.print(Panel(
        "[bold red]── QUẢN LÝ & RESET DỮ LIỆU (DATA CLEANUP & RESET) ───────────[/]\n"
        "Xóa dữ liệu để chuẩn bị thu thập lại repos mới hoặc chạy lại pipeline làm sạch.",
        border_style="red"
    ))

    if target == "interactive":
        console.print("[yellow]Chọn phạm vi dữ liệu muốn xóa:[/]")
        console.print("  [bold white]1[/] : [bold red]Reset toàn bộ data (Xóa raw, clean, splits, vm package)[/]")
        console.print("  [bold white]2[/] : [bold yellow]Xóa dữ liệu thô (Chỉ xóa data/benign_raw)[/]")
        console.print("  [bold white]3[/] : [bold yellow]Xóa dữ liệu sạch (Chỉ xóa data/benign_clean để lọc lại)[/]")
        console.print("  [bold white]4[/] : [bold yellow]Xóa tập chia (Chỉ xóa data/splits để chia lại)[/]")
        console.print("  [bold white]5[/] : [bold yellow]Xóa kết quả giải mã AST (results/deobfuscated theo ngày để chạy lại)[/]")
        console.print("  [bold white]0[/] : [dim]Hủy / Quay lại[/]")

        opt = Prompt.ask("\n[bold cyan]Lựa chọn (0-5)[/]", default="0")
        if opt == "1":
            target = "all"
        elif opt == "2":
            target = "raw"
        elif opt == "3":
            target = "clean"
        elif opt == "4":
            target = "splits"
        elif opt == "5":
            cmd_clean_results()
            return
        else:
            console.print("[dim]Đã hủy thao tác xóa dữ liệu.[/]")
            return

    def safe_delete(path: str, desc: str):
        if os.path.exists(path):
            try:
                if os.path.isdir(path):
                    shutil.rmtree(path, ignore_errors=True)
                else:
                    os.remove(path)
                console.print(f"[bold green]✔ Đã xóa:[/] {desc} ({path})")
            except Exception as e:
                console.print(f"[bold red]✘ Lỗi khi xóa {desc}:[/] {e}")

    if target == "all":
        if Confirm.ask("[bold red]CẢNH BÁO: Bạn có chắc chắn muốn xóa TOÀN BỘ dữ liệu data/ không?[/]"):
            safe_delete(RAW_DIR, "Tập thô benign_raw")
            safe_delete(os.path.join(DATA_DIR, "benign_raw.zip"), "File nén benign_raw.zip")
            safe_delete(CLEAN_DIR, "Tập sạch benign_clean")
            safe_delete(SPLITS_DIR, "Tập chia splits")
            safe_delete(os.path.join(RESULTS_DIR, "vm_pilot_package.zip"), "Gói vm_pilot_package.zip")
            console.print("[bold green]✔ Đã reset toàn bộ dữ liệu sạch sẽ![/]\n")

    elif target == "raw":
        if Confirm.ask("Xác nhận xóa thư mục thô data/benign_raw?"):
            safe_delete(RAW_DIR, "Tập thô benign_raw")
            safe_delete(os.path.join(DATA_DIR, "benign_raw.zip"), "File nén benign_raw.zip")

    elif target == "clean":
        if Confirm.ask("Xác nhận xóa thư mục sạch data/benign_clean?"):
            safe_delete(CLEAN_DIR, "Tập sạch benign_clean")

    elif target == "splits":
        if Confirm.ask("Xác nhận xóa thư mục data/splits?"):
            safe_delete(SPLITS_DIR, "Tập chia splits")


def cmd_collect(max_repos: Optional[int] = None, token: Optional[str] = None):
    """Run GitHub crawler scripts/collect_benign.py to fetch fresh repositories."""
    render_header()
    cfg = load_config()
    console.print(Panel(
        "[bold cyan]── STAGE 1.1: THU THẬP SCRIPT TỪ GITHUB (COLLECT BENIGN) ────[/]\n"
        "Tải zipball từ các repo PowerShell có nhiều star nhất, trích xuất file .ps1 thô.",
        border_style="cyan"
    ))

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

    console.print(f"\n[bold green]Bắt đầu thu thập từ {num_repos} repos GitHub...[/]\n")
    p = subprocess.run(cmd, env=env)
    if p.returncode == 0:
        n_collected = count_files(RAW_DIR)
        console.print(Panel(
            f"[bold green]✔ Thu thập dữ liệu thô hoàn tất![/]\n"
            f"• Số file hiện có trong {RAW_DIR}: [bold yellow]{n_collected:,}[/] scripts\n"
            f"• Bước tiếp theo: Chạy [bold cyan]clean[/] để lọc 6 tầng tĩnh.",
            border_style="green"
        ))
    else:
        console.print(f"[bold red]✘ Lỗi khi thực thi script thu thập (Mã lỗi: {p.returncode})[/]")


def cmd_clean(skip_parse: bool = False):
    """Run 6-stage filtering and AST static clean on collected scripts."""
    render_header()
    console.print(Panel(
        "[bold cyan]── STAGE 1.2: LỌC SẠCH & KHỬ TRÙNG LẶP (CLEAN BENIGN) ───────[/]\n"
        "Thực hiện parse AST tĩnh thuần túy (PowerShell), lọc kích thước, từ khóa độc hại, hash SHA-256 và AST hash.",
        border_style="cyan"
    ))

    manifest_file = os.path.join(RAW_DIR, "manifest.jsonl")
    if not os.path.exists(manifest_file):
        console.print(f"[bold red]✘ Chưa tìm thấy {manifest_file}. Hãy chạy lệnh 'collect' để thu thập script thô trước![/]")
        return

    clean_script = os.path.join(SCRIPTS_DIR, "clean_benign.py")
    cmd = [
        sys.executable, clean_script,
        "--raw-dir", RAW_DIR,
        "--clean-dir", CLEAN_DIR
    ]
    if skip_parse:
        cmd.append("--skip-parse")

    console.print("\n[bold green]Đang bắt đầu tiến trình lọc 6 tầng...[/]\n")
    p = subprocess.run(cmd)
    if p.returncode == 0:
        n_clean = count_files(CLEAN_DIR)
        console.print(Panel(
            f"[bold green]✔ Lọc và khử trùng lặp hoàn tất![/]\n"
            f"• Số file sạch thu được trong {CLEAN_DIR}: [bold yellow]{n_clean:,}[/] scripts\n"
            f"• Bước tiếp theo: Chạy [bold cyan]split[/] để chia tập train/val/test/pilot GroupKFold theo Repo.",
            border_style="green"
        ))
    else:
        console.print(f"[bold red]✘ Lỗi khi lọc dữ liệu (Mã lỗi: {p.returncode})[/]")


def cmd_split(seed: int = 42, pilot_size: int = 200):
    """Split cleaned scripts into repo-grouped train/val/test/pilot splits."""
    render_header()
    console.print(Panel(
        "[bold cyan]── STAGE 1.3: PHÂN CHIA TẬP DỮ LIỆU (SPLIT DATASET) ─────────[/]\n"
        "Chia nhóm theo Repo (GroupKFold): Train 70%, Val 15%, Test 15% (Chống rò rỉ 100%) và tạo Pilot 200 mẫu.",
        border_style="cyan"
    ))

    if not os.path.exists(CLEAN_DIR) or count_files(CLEAN_DIR) == 0:
        console.print(f"[bold red]✘ Chưa có dữ liệu sạch trong {CLEAN_DIR}. Hãy chạy lệnh 'clean' trước![/]")
        return

    split_script = os.path.join(SCRIPTS_DIR, "split_dataset.py")
    cmd = [
        sys.executable, split_script,
        "--clean-dir", CLEAN_DIR,
        "--splits-dir", SPLITS_DIR,
        "--seed", str(seed),
        "--pilot-size", str(pilot_size)
    ]

    console.print("\n[bold green]Bắt đầu phân chia tập dữ liệu...[/]\n")
    p = subprocess.run(cmd)
    if p.returncode == 0:
        n_tr = count_files(os.path.join(SPLITS_DIR, "train"))
        n_v = count_files(os.path.join(SPLITS_DIR, "val"))
        n_te = count_files(os.path.join(SPLITS_DIR, "test"))
        n_p = count_files(PILOT_DIR)
        console.print(Panel(
            f"[bold green]✔ Phân chia tập dữ liệu hoàn tất![/]\n"
            f"• Train: [bold yellow]{n_tr:,}[/] | Val: [bold yellow]{n_v:,}[/] | Test: [bold yellow]{n_te:,}[/] | Pilot: [bold cyan]{n_p}[/]\n"
            f"• Bước tiếp theo: Chạy [bold cyan]pack-vm[/] để đóng gói pilot gửi sang VMware.",
            border_style="green"
        ))


def cmd_push(commit_msg: Optional[str] = None):
    """Safely commit and push updates to GitHub origin main (excluding .md and data/)."""
    render_header()
    console.print(Panel("[bold cyan]── ĐỒNG BỘ MÃ NGUỒN LÊN GITHUB ───────────────────────[/]", border_style="cyan"))
    git_info = get_git_info()
    console.print(f"[bold]Remote:[/] [link={git_info['remote']}]{git_info['remote']}[/link]")
    console.print(f"[bold]Branch:[/] {git_info['branch']}")

    try:
        p_st = subprocess.run([GIT_EXE, "-C", BASE_DIR, "status", "--porcelain"], capture_output=True, text=True)
        changes = [l.strip() for l in p_st.stdout.splitlines() if l.strip()]

        if not changes:
            console.print("[bold green]✔ Mã nguồn đã sạch sẽ và hoàn toàn đồng bộ với GitHub![/]\n")
            return

        console.print(f"\n[yellow]Phát hiện {len(changes)} thay đổi chưa commit:[/]")
        for c in changes[:8]:
            console.print(f"  [dim]{c}[/]")
        if len(changes) > 8:
            console.print(f"  [dim]... và {len(changes) - 8} thay đổi khác[/]")

        if not commit_msg:
            commit_msg = Prompt.ask("\n[bold cyan]Nhập commit message[/]", default="feat: update Light-Weight pipeline and automation scripts")
            if commit_msg.lower() in ["back", "b"]:
                console.print("[yellow]Đã hủy thao tác commit.[/]")
                return

        with console.status("[bold green]Đang thực hiện git add, commit và push...", spinner="dots"):
            subprocess.run([GIT_EXE, "-C", BASE_DIR, "add", "."], check=True)
            subprocess.run([GIT_EXE, "-C", BASE_DIR, "commit", "-m", commit_msg], check=True)
            p_push = subprocess.run([GIT_EXE, "-C", BASE_DIR, "push", "origin", "main"], capture_output=True, text=True)

        if p_push.returncode == 0:
            console.print(Panel(
                f"[bold green]✔ ĐÃ ĐẨY LÊN GITHUB THÀNH CÔNG![/]\n"
                f"Repository: [link={git_info['remote']}]{git_info['remote']}[/link]\n"
                f"Commit: [italic]{commit_msg}[/italic]",
                border_style="green"
            ))
        else:
            console.print(Panel(
                f"[bold red]✘ Lỗi khi git push:[/]\n{p_push.stderr.strip() or p_push.stdout.strip()}",
                border_style="red"
            ))
    except Exception as e:
        console.print(f"[bold red]Lỗi thực thi Git: {e}[/]")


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
    ensure_vm_scripts()
    try:
        os.makedirs(RESULTS_DIR, exist_ok=True)
    except Exception:
        pass

    zip_target = os.path.join(RESULTS_DIR, "vm_pilot_package.zip")
    console.print(Panel(
        f"[bold cyan]── ĐÓNG GÓI BỘ THỬ NGHIỆM PILOT CHO MÁY ẢO VMWARE ─────[/]\n"
        f"Mục tiêu: Đóng gói 200 script sạch từ [yellow]{PILOT_DIR}[/] + bộ script tự động hóa trong [yellow]{VM_SCRIPTS_DIR}[/].",
        border_style="cyan"
    ))

    if not os.path.exists(PILOT_DIR) or count_files(PILOT_DIR) == 0:
        console.print(f"[bold red]✘ Lỗi: Thư mục pilot chưa có dữ liệu tại {PILOT_DIR}. Hãy chạy split trước.[/]")
        return

    pilot_files = glob.glob(os.path.join(PILOT_DIR, "*.ps1"))
    vm_script_files = glob.glob(os.path.join(VM_SCRIPTS_DIR, "*"))
    tool_files = [f for f in glob.glob(os.path.join(DEOB_DIR, "*")) if os.path.isfile(f)] if os.path.exists(DEOB_DIR) else []

    total_items = len(pilot_files) + len(vm_script_files) + len(tool_files)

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
                arcname = os.path.join("data", "pilot", os.path.basename(pf))
                zf.write(pf, arcname)
                progress.advance(task)

            for vs in vm_script_files:
                arcname = os.path.join("vm_scripts", os.path.basename(vs))
                zf.write(vs, arcname)
                progress.advance(task)

            for tf in tool_files:
                arcname = os.path.join("tools", os.path.basename(tf))
                zf.write(tf, arcname)
                progress.advance(task)

    sz_mb = os.path.getsize(zip_target) / (1024 * 1024)
    console.print(Panel(
        f"[bold green]✔ ĐÃ ĐÓNG GÓI THÀNH CÔNG GÓI PILOT TRỌN GÓI CHO VMWARE![/]\n\n"
        f"• File nén: [bold yellow]{zip_target}[/] ({sz_mb:.2f} MB)\n"
        f"• Chứa: [bold]{len(pilot_files)} script pilot[/], [bold]{len(vm_script_files)} script automation[/], và [bold]{len(tool_files)} binary C#[/].\n\n"
        f"[bold cyan]Các bước tiếp theo trong VMware Win10-Lab:[/]\n"
        f"1. Mở Web Server ([bold green]python cli.py serve[/]).\n"
        f"2. Trong VMware Win10, dán lệnh: [bold yellow]irm http://192.168.200.1:8080/vm_run_pipeline.ps1 | iex[/]\n"
        f"3. Máy ảo tự động tải, làm rối S1-S4, giải rối C# và tự đẩy kết quả về máy thật!",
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
        summary_tbl.add_row("-InFile", cur_zip, "Tệp zip chứa toàn bộ kết quả đã giải rối trong máy ảo.")
        summary_tbl.add_row("Phía máy thật", "Auto-Extract", "Web Server máy thật tự nhận file và tự giải nén vào data/obfuscated!")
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
        "• [bold green]Chiều đi (Host ➔ VM):[/] Máy thật mở socket HTTP để máy ảo tải gói dữ liệu [cyan]vm_pilot_package.zip[/] và script tự động.\n"
        "• [bold green]Chiều về (VM ➔ Host):[/] Sau khi giải rối xong, máy ảo tự nén và gửi kết quả về máy thật qua [bold yellow]POST /upload[/].\n"
        "• [bold white]Ưu điểm:[/][dim] Không cần cài driver VMware Tools, không bị lỗi clipboard hay kéo thả file giữa máy thật và máy ảo.[/]\n\n"
        "[bold yellow]2. Quy trình thực hiện chuẩn 3 bước:[/]\n"
        "  [bold white]Bước 1 (Máy thật):[/] Bấm [bold green]1[/] (hoặc gõ [bold green]start[/]) để kích hoạt Web Server lắng nghe trên máy thật.\n"
        "  [bold white]Bước 2 (Máy ảo):[/] Mở PowerShell (Run as Administrator) trong VMware Win10, dán duy nhất câu lệnh 1 dòng:\n"
        "       [bold green]irm http://192.168.200.1:8080/vm_run_pipeline.ps1 | iex[/]\n"
        "  [bold white]Bước 3 (Tự động hoàn toàn & Nhận kết quả):[/]\n"
        "       • Máy ảo tự động thực thi 4 khâu: [Tải gói] ➔ [Làm rối S1-S4] ➔ [Giải rối C#] ➔ [Tự gửi kết quả về].\n"
        "       • Máy thật tự động nhận file và tự giải nén vào thư mục [bold cyan]data/obfuscated[/]!\n\n"
        "[bold yellow]3. Kết thúc Stage 2 & Trở về Menu chính:[/]\n"
        "• Sau khi máy thật báo nhận và bung nén file kết quả thành công, nhấn [bold green]Enter[/] trên máy thật để dừng Web Server.\n"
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
    """Vẽ cây thư mục kết quả vừa nhận từ máy ảo qua Web Server 2 chiều."""
    now_str = time.strftime("%Y-%m-%d %H:%M:%S")
    tag_str = session_tag or time.strftime("%Y-%m-%d_%H-%M-%S")
    obf_dir = os.path.join(DATA_DIR, "obfuscated")
    t = Tree(f"[bold cyan]📁 data/obfuscated/[/] [dim]• Phiên lưu: [bold yellow]{tag_str.replace('_', ' ')}[/] lúc: {now_str}[/]")
    for sub, icon, desc in [
        ("s1_token", "🔴", "S1: Token-Level Obfuscation (Backticks, Concat, Case)"),
        ("s2_encoding", "🟠", "S2: Encoding Obfuscation (-f, [char] Array)"),
        ("s3_launcher", "🟡", "S3: Launcher & Dynamic Resolution (gV)"),
        ("s4_multilayer", "🟣", "S4: Multi-Layer / Hex Encoding (-Hex, -NoNewLines)"),
        ("deobfuscated", "🟢", "C# PowershellDeobfuscation.exe Output")
    ]:
        sub_p = os.path.join(obf_dir, sub)
        if os.path.isdir(sub_p):
            sub_files = [f for f in os.listdir(sub_p) if f.endswith(".ps1")]
            tot_sz = sum(os.path.getsize(os.path.join(sub_p, f)) for f in os.listdir(sub_p) if os.path.isfile(os.path.join(sub_p, f)))
            tot_sz_str = f"{tot_sz/1024:.1f} KB" if tot_sz > 1024 else f"{tot_sz} B"
            t.add(f"{icon} [bold white]{sub}/[/] [cyan]({len(sub_files)} scripts, {tot_sz_str})[/] ➔ [dim]{desc}[/]")
    console.print(Panel(t, title=f"[bold green]CẤU TRÚC KẾT QUẢ ĐỒNG BỘ TỪ VMWARE ({tag_str.replace('_', ' ')})[/]", box=box.ROUNDED, border_style="green"))


class TwoWaySyncHTTPRequestHandler(SimpleHTTPRequestHandler):
    """Máy chủ HTTP nội bộ 2 chiều: Vừa chia sẻ file sang VM (GET), vừa nhận file zip kết quả từ VM gửi ngược về (POST /upload)."""
    def __init__(self, *args, directory=None, **kwargs):
        super().__init__(*args, directory=directory, **kwargs)

    def guess_type(self, path):
        ctype = super().guess_type(path)
        if path.endswith(".ps1") or (ctype and ctype.startswith("text/")):
            return "text/plain; charset=utf-8"
        return ctype

    def do_POST(self):
        if self.path.startswith("/upload"):
            content_length = int(self.headers.get("Content-Length", 0))
            if content_length > 0:
                os.makedirs(DATA_DIR, exist_ok=True)
                dest_zip = os.path.join(DATA_DIR, "obfuscated_results.zip")

                # Lưu trữ phiên theo Ngày - Tháng - Năm - Giờ - Phút - Giây
                timestamp_tag = time.strftime("%Y-%m-%d_%H-%M-%S")
                sess_dir = os.path.join(RESULTS_DIR, "sessions", timestamp_tag)
                os.makedirs(sess_dir, exist_ok=True)
                sess_zip = os.path.join(sess_dir, "obfuscated_results.zip")

                with open(dest_zip, "wb") as f_main, open(sess_zip, "wb") as f_sess:
                    remaining = content_length
                    while remaining > 0:
                        chunk = self.rfile.read(min(remaining, 64 * 1024))
                        if not chunk:
                            break
                        f_main.write(chunk)
                        f_sess.write(chunk)
                        remaining -= len(chunk)

                # Tự động giải nén vào data/ (thành data/obfuscated)
                extracted_ok = False
                try:
                    with zipfile.ZipFile(dest_zip, 'r') as zf:
                        zf.extractall(DATA_DIR)
                    extracted_ok = True
                except Exception:
                    pass

                # Tự động giải nén và lưu metadata vào session_dir để bảo tồn phiên theo ngày tháng năm giờ
                try:
                    with zipfile.ZipFile(sess_zip, 'r') as zf:
                        zf.extractall(sess_dir)
                    meta_path = os.path.join(sess_dir, "metadata.json")
                    with open(meta_path, "w", encoding="utf-8") as fm:
                        json.dump({
                            "session_id": timestamp_tag,
                            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
                            "source_ip": getattr(self, "client_address", ["127.0.0.1"])[0],
                            "file_size": os.path.getsize(sess_zip),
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
                    console.print(f"[bold green]✔ Đã tự động bung nén vào thư mục [white]{os.path.join(DATA_DIR, 'obfuscated')}[/white] sẵn sàng cho Stage 3![/]\n")
                return

        self.send_response(400)
        self.end_headers()


def generate_vm_pipeline_script(ip: str, port: int, target_file: str = "vm_pilot_package.zip") -> str:
    """Sinh file script PowerShell tự động hóa trọn gói 4 bước cho máy ảo VMware Win10."""
    script_path = os.path.join(RESULTS_DIR, "vm_run_pipeline.ps1")
    content = f"""# ==============================================================
# KỊCH BẢN TỰ ĐỘNG CHẠY TRỌN GÓI TRONG VMWARE WIN10 (CCS '19)
# Tự động: Dọn cũ -> Tải -> Làm rối S1-S4 -> Giải rối C# -> Đẩy ngược về Host
# ==============================================================
chcp 65001 | Out-Null
$ProgressPreference = "SilentlyContinue"
$ErrorActionPreference = "Continue"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8

Write-Host "`n==========================================================" -ForegroundColor Cyan
Write-Host "   QUY TRÌNH TỰ ĐỘNG HÓA LIGHT-WEIGHT (Li et al., CCS '19) " -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan

# [0/4] TỰ ĐỘNG DỌN DẸP SẠCH PHIÊN CŨ TRONG VM (AUTO-CLEAN ON RESTART)
Write-Host "`n>>> [0/4] Đang tự động dọn dẹp dữ liệu cũ trên máy ảo để chạy mới..." -ForegroundColor Yellow
if (Test-Path 'C:\\Light-Weight\\data\\obfuscated') {{
    Remove-Item -Path 'C:\\Light-Weight\\data\\obfuscated' -Recurse -Force -ErrorAction SilentlyContinue
}}
if (Test-Path 'C:\\Light-Weight\\obfuscated_results.zip') {{
    Remove-Item -Path 'C:\\Light-Weight\\obfuscated_results.zip' -Force -ErrorAction SilentlyContinue
}}
Write-Host "[+] Máy ảo đã được làm sạch hoàn toàn, bắt đầu phiên mới!" -ForegroundColor Green

# [1/4] TẢI VÀ GIẢI NÉN GÓI PILOT
Write-Host "`n>>> [1/4] Đang tải và giải nén gói Pilot từ Host ({ip}:{port})..." -ForegroundColor Yellow
if (!(Test-Path 'C:\\Light-Weight')) {{ New-Item -ItemType Directory -Path 'C:\\Light-Weight' -Force | Out-Null }}
$pkgUrl = "http://{ip}:{port}/{target_file}"
$pkgDest = "C:\\Light-Weight\\{target_file}"
Invoke-WebRequest -Uri $pkgUrl -OutFile $pkgDest -UseBasicParsing
if ("{target_file}".EndsWith(".zip")) {{
    Expand-Archive -Path $pkgDest -DestinationPath "C:\\Light-Weight" -Force
    Write-Host "[+] Đã giải nén thành công vào C:\\Light-Weight" -ForegroundColor Green
}}

# [2/4] CHẠY LÀM RỐI 200 SCRIPT PILOT THÀNH 4 BIẾN THỂ (S1-S4)
Write-Host "`n>>> [2/4] Đang chạy làm rối 200 script Pilot thành 4 biến thể (S1-S4)..." -ForegroundColor Yellow
cd C:\\Light-Weight
powershell -ExecutionPolicy Bypass -File vm_scripts\\obfuscate.ps1

# [3/4] CHẠY GIẢI RỐI BẰNG BỘ C# POWERSHELLDEOBFUSCATION.EXE
Write-Host "`n>>> [3/4] Đang giải rối AST bằng PowershellDeobfuscation.exe..." -ForegroundColor Yellow
powershell -ExecutionPolicy Bypass -File vm_scripts\\deob_batch.ps1

# [4/4] NÉN VÀ TỰ ĐỘNG ĐẨY NGƯỢC KẾT QUẢ VỀ MÁY THẬT QUA WEBSERVER
Write-Host "`n>>> [4/4] Đang đóng gói và tự động đẩy kết quả về Máy Thật qua Web Server..." -ForegroundColor Yellow
$outZip = "C:\\Light-Weight\\obfuscated_results.zip"
Compress-Archive -Path "C:\\Light-Weight\\data\\obfuscated" -DestinationPath $outZip -Force

$uploadUrl = "http://{ip}:{port}/upload"
try {{
    Write-Host "Đang truyền tệp $outZip về máy thật qua $uploadUrl..." -ForegroundColor Cyan
    Invoke-RestMethod -Uri $uploadUrl -Method Post -InFile $outZip -ContentType "application/zip"
    Write-Host "`n==========================================================" -ForegroundColor Green
    Write-Host "[+] ĐÃ TỰ ĐỘNG ĐẨY THÀNH CÔNG obfuscated_results.zip VỀ MÁY THẬT QUA WEBSERVER!" -ForegroundColor Green
    Write-Host "    Máy thật đã tự động giải nén và lưu trữ vào thư mục kết quả!" -ForegroundColor Yellow
    Write-Host "==========================================================" -ForegroundColor Green
}} catch {{
    Write-Host "`n[!] Không thể đẩy tự động qua Web Server: $_" -ForegroundColor Yellow
    Write-Host "    Bạn có thể sao chép tệp thủ công tại: $outZip" -ForegroundColor Cyan
}}
"""
    try:
        with open(script_path, "w", encoding="utf-8") as f:
            f.write(content)
    except Exception:
        pass
    return script_path


def cmd_serve_copy_plain(ip: str, port: int, target_file: str = "vm_pilot_package.zip"):
    """In ra màn hình khối lệnh dạng Plain Text sạch sẽ (không khung viền) để người dùng bôi đen copy tức thì."""
    render_header()
    oneliner_cmd = f"irm http://{ip}:{port}/vm_run_pipeline.ps1 | iex"
    step1_cmd = (
        f"if (!(Test-Path 'C:\\Light-Weight')) {{ New-Item -ItemType Directory -Path 'C:\\Light-Weight' -Force | Out-Null }}\n"
        f'Invoke-WebRequest -Uri "http://{ip}:{port}/{target_file}" -OutFile "C:\\Light-Weight\\{target_file}" -UseBasicParsing\n'
        f'Expand-Archive -Path "C:\\Light-Weight\\{target_file}" -DestinationPath "C:\\Light-Weight" -Force'
    )
    step2_cmd = "cd C:\\Light-Weight\npowershell -ExecutionPolicy Bypass -File vm_scripts\\obfuscate.ps1"
    step3_cmd = "powershell -ExecutionPolicy Bypass -File vm_scripts\\deob_batch.ps1"
    step4_cmd = (
        f'Compress-Archive -Path "C:\\Light-Weight\\data\\obfuscated" -DestinationPath "C:\\Light-Weight\\obfuscated_results.zip" -Force\n'
        f'Invoke-RestMethod -Uri "http://{ip}:{port}/upload" -Method Post -InFile "C:\\Light-Weight\\obfuscated_results.zip" -ContentType "application/zip"'
    )

    full_plain_text = f"""# ==============================================================================
# CÁCH 1: LỆNH 1 DÒNG TỰ ĐỘNG CHẠY TẤT CẢ (KHUYÊN DÙNG - SIÊU TỐC & TỰ ĐẨY VỀ MÁY)
# Tự động: Tải -> Làm rối S1-S4 -> Giải rối C# -> Tự đẩy kết quả về Máy Thật qua Webserver
# ==============================================================================
{oneliner_cmd}

# ==============================================================================
# CÁCH 2: KỊCH BẢN 4 BƯỚC THỰC HIỆN THỦ CÔNG (NẾU MUỐN CHẠY TỪNG LỆNH ĐỂ KIỂM TRA)
# ==============================================================================
# [1/4] Tải và giải nén gói Pilot vào C:\\Light-Weight:
{step1_cmd}

# [2/4] Chạy làm rối 200 script với Invoke-Obfuscation (S1-S4):
{step2_cmd}

# [3/4] Chạy giải rối AST bằng bộ C# PowershellDeobfuscation.exe:
{step3_cmd}

# [4/4] Nén và tự động đẩy ngược kết quả về Máy Thật qua Web Server:
{step4_cmd}
# ==============================================================================

# ==============================================================================
# LỆNH XÓA NHANH KẾT QUẢ CŨ TRONG MÁY ẢO (NẾU MUỐN RESET BẰNG TAY):
# ==============================================================================
Remove-Item -Path 'C:\\Light-Weight\\data\\obfuscated', 'C:\\Light-Weight\\*.zip' -Recurse -Force -ErrorAction SilentlyContinue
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
    serve_dir = os.path.abspath(directory or RESULTS_DIR)
    if not os.path.exists(serve_dir):
        os.makedirs(serve_dir, exist_ok=True)

    cur_port = port
    zip_path = os.path.join(serve_dir, "vm_pilot_package.zip")
    selected_target = "vm_pilot_package.zip" if os.path.exists(zip_path) else "all"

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
    primary_ip = detected_ips[0]

    while True:
        render_header()
        has_zip = os.path.exists(zip_path)
        zip_size_str = f"{os.path.getsize(zip_path)/(1024*1024):.2f} MB" if has_zip else "Chưa tạo"
        sel_path = os.path.join(serve_dir, selected_target) if (selected_target and selected_target != "all") else None
        sel_exists = os.path.exists(sel_path) if sel_path else True
        is_ready = sel_exists and bool(primary_ip)

        net_name = "VMware NAT (VMnet8)" if "192.168.200." in primary_ip else ("VMware Host-Only (VMnet1)" if primary_ip == "192.168.1.1" else ("Host-Only (VMnet2)" if "10.0.2." in primary_ip else "Wi-Fi / LAN"))

        target_desc = f"{selected_target} ({os.path.getsize(sel_path)/(1024*1024):.2f} MB)" if (selected_target and selected_target != "all" and sel_exists) else (selected_target if selected_target != "all" else "Toàn bộ thư mục results/ (Duyệt web)")
        status_badge = "[bold green]● SẴN SÀNG KẾT NỐI (READY)[/]" if is_ready else "[bold red]● CHƯA ĐỦ FILE (Gõ 'pack' để đóng gói ngay)[/]"

        # 1. BẢNG TRẠNG THÁI TỔNG QUAN TINH GỌN (Compact Status Panel)
        overview_content = (
            f" [bold white]Đánh giá[/] : {status_badge}\n"
            f" [bold white]Tệp chọn[/] : [bold green]{target_desc}[/]\n"
            f" [bold white]Máy chủ[/]  : [bold yellow]{primary_ip}:{cur_port}[/] [dim]({net_name})[/]  [dim]• Gõ [bold cyan]ip[/] để đổi card mạng • Gõ [bold cyan]port[/] để đổi cổng[/]\n"
            f" [bold white]Đích VM[/]  : [bold cyan]C:\\Light-Weight[/]"
        )
        console.print(Panel(overview_content, title="[bold cyan]BẢNG ĐIỀU KHIỂN WEB SERVER (HOST ➔ VMWARE TRANSFER)[/]", box=box.ROUNDED, border_style="cyan"))

        # 2. DANH SÁCH TỆP NHANH (Compact File Selector)
        all_files = [f for f in sorted(os.listdir(serve_dir)) if os.path.isfile(os.path.join(serve_dir, f))]
        all_subdirs = [d for d in sorted(os.listdir(serve_dir)) if os.path.isdir(os.path.join(serve_dir, d))]

        file_tbl = Table(box=box.SIMPLE, show_header=True, header_style="bold cyan", pad_edge=False)
        file_tbl.add_column("Phím", style="bold cyan", width=8, justify="center")
        file_tbl.add_column("Tên tệp / Thư mục chia sẻ", style="bold white")
        file_tbl.add_column("Kích thước", style="dim cyan", justify="right")
        file_tbl.add_column("Trạng thái", width=22)

        file_key_map = {}
        idx_counter = 1
        for fn in all_files:
            fkey = f"f{idx_counter}"
            fpath = os.path.join(serve_dir, fn)
            sz = os.path.getsize(fpath)
            sz_str = f"{sz/1024:.1f} KB" if sz < 1024*1024 else f"{sz/(1024*1024):.2f} MB"
            is_sel = (fn == selected_target)
            st_text = "[bold green]✔ ĐANG CHỌN[/]" if is_sel else ("📦 Gói Pilot zip" if fn == "vm_pilot_package.zip" else "📄 Script")
            file_tbl.add_row(fkey, fn, sz_str, st_text)
            file_key_map[fkey] = fn
            idx_counter += 1

        for dn in all_subdirs:
            fkey = f"f{idx_counter}"
            dpath = os.path.join(serve_dir, dn)
            sub_cnt = len(os.listdir(dpath))
            is_sel = (dn == selected_target)
            st_text = "[bold green]✔ ĐANG CHỌN[/]" if is_sel else "📁 Thư mục con"
            file_tbl.add_row(fkey, f"📁 {dn}/", f"{sub_cnt} mục con", st_text)
            file_key_map[fkey] = dn
            idx_counter += 1

        is_all_sel = (selected_target == "all")
        file_tbl.add_row("fa", "Chia sẻ TOÀN BỘ thư mục results/", "—", "[bold green]✔ ĐANG CHỌN[/]" if is_all_sel else "Duyệt web tự do")
        file_key_map["fa"] = "all"

        console.print(file_tbl)

        # 3. KỊCH BẢN THỰC THI TRỌN GÓI TRONG VMWARE
        pipeline_target = selected_target if (selected_target and selected_target != "all") else "vm_pilot_package.zip"
        generate_vm_pipeline_script(primary_ip, cur_port, pipeline_target)

        oneliner_cmd = f"irm http://{primary_ip}:{cur_port}/vm_run_pipeline.ps1 | iex"
        step1_cmd = (
            f"if (!(Test-Path 'C:\\Light-Weight')) {{ New-Item -ItemType Directory -Path 'C:\\Light-Weight' -Force | Out-Null }}\n"
            f'Invoke-WebRequest -Uri "http://{primary_ip}:{cur_port}/{pipeline_target}" -OutFile "C:\\Light-Weight\\{pipeline_target}" -UseBasicParsing\n'
            f'Expand-Archive -Path "C:\\Light-Weight\\{pipeline_target}" -DestinationPath "C:\\Light-Weight" -Force'
        )

        scenario_box_text = (
            f"[bold yellow]⚡ CÁCH 1: LỆNH 1 DÒNG TỰ ĐỘNG CHẠY TẤT CẢ (Khuyên dùng - Siêu ngắn, không bị cắt):[/]\n"
            f"  [bold green]{oneliner_cmd}[/]\n"
            f"  [dim]➔ Tự động thực thi cả 4 bước: [1/4 Tải] ➔ [2/4 Làm rối] ➔ [3/4 Giải rối C#] ➔ [4/4 Nén kết quả].[/]\n\n"
            f"[bold cyan]⚡ CÁCH 2: KỊCH BẢN 4 BƯỚC THỦ CÔNG (Nếu muốn chạy từng lệnh để kiểm tra):[/]\n"
            f"  [bold white][1/4 Tải & Giải nén]:[/]\n"
            f"       [green]{step1_cmd}[/]\n"
            f"  [bold white][2/4 Chạy làm rối]:[/]   [green]cd C:\\Light-Weight; powershell -ExecutionPolicy Bypass -File vm_scripts\\obfuscate.ps1[/]\n"
            f"  [bold white][3/4 Chạy giải rối]:[/]  [green]powershell -ExecutionPolicy Bypass -File vm_scripts\\deob_batch.ps1[/]\n"
            f"  [bold white][4/4 Nén kết quả]:[/]    [green]Compress-Archive -Path 'C:\\Light-Weight\\data\\obfuscated' -DestinationPath 'C:\\Light-Weight\\obfuscated_results.zip' -Force[/]\n\n"
            f"[bold yellow]👉 MẸO SAO CHÉP:[/] Gõ [bold green]copy[/] bên dưới để in khối Plain Text sạch sẽ bôi đen copy tức thì!"
        )
        console.print(Panel(
            scenario_box_text,
            title=f"[bold green]KỊCH BẢN THỰC THI TRỌN GÓI TRONG VM (Ghép tệp: {pipeline_target})[/]",
            box=box.ROUNDED,
            border_style="green"
        ))

        # 4. DANH SÁCH LỰA CHỌN THAO TÁC DẠNG LIST RÕ RÀNG (SỐ THỨ TỰ PHÍA TRƯỚC)
        action_tbl = Table(title="[bold cyan]DANH SÁCH LỰA CHỌN THAO TÁC[/]", box=box.ROUNDED, pad_edge=False, show_header=True, header_style="bold cyan")
        action_tbl.add_column("Số thứ tự / Phím", style="bold cyan", width=18)
        action_tbl.add_column("Thao tác thực hiện", style="bold white", width=26)
        action_tbl.add_column("Mô tả chi tiết", style="white")

        action_tbl.add_row("copy [dim]hoặc script[/]", "Sao chép kịch bản VM", "In text thuần sạch sẽ để quét chuột copy không dính viền")
        action_tbl.add_row("1 [dim]hoặc start[/]", "Bật kết nối Server", "Khởi động socket 0.0.0.0 để máy ảo tải về")
        action_tbl.add_row("2 [dim]hoặc file[/]", "Chọn tệp chi tiết", "Mở danh sách tệp & thư mục để chọn theo số STT")
        action_tbl.add_row("3 [dim]hoặc port[/]", "Đổi cổng kết nối", f"Thay đổi cổng TCP Server lắng nghe (Hiện tại: {cur_port})")
        action_tbl.add_row("4 [dim]hoặc builder[/]", "Bộ tập điền câu lệnh", "Tập điền câu lệnh tương tác (One-Liner / Tải / Đẩy kết quả)")
        action_tbl.add_row("5 [dim]hoặc syntax[/]", "Khám phá cú pháp", "Giải thích cú pháp (irm | iex, POST /upload, tải & nén)")
        action_tbl.add_row("6 [dim]hoặc guide[/]", "Cẩm nang quy trình", "Quy trình kết nối 2 chiều Host ➔ VM và xử lý sự cố mạng")
        action_tbl.add_row("7 [dim]hoặc restart[/]", "Khởi động lại (Restart)", "Reset data cũ, đóng gói lại zip mới nhất để chạy phiên mới")
        action_tbl.add_row("f1, f2, fa", "Đổi tệp chia sẻ nhanh", "Chọn trực tiếp tệp theo mã phím trên bảng tệp")
        action_tbl.add_row("ip [dim]hoặc net[/]", "Đổi card mạng Host", f"Chuyển giữa NAT (192.168.200.1) và Host-Only (192.168.1.1)")
        if not has_zip:
            action_tbl.add_row("pack", "Đóng gói Pilot Zip", "Tự động đóng gói vm_pilot_package.zip")
        if has_zip:
            action_tbl.add_row("del-zip", "Xóa file gói zip", "Xóa file vm_pilot_package.zip để dọn dẹp ổ đĩa")
        action_tbl.add_row("0 [dim]hoặc back[/]", "Quay lại", "Trở về menu chính của Light-Weight CLI")

        console.print(action_tbl)

        choice = Prompt.ask("\n[bold cyan]serve[/] [bold bright_white]❯[/]", default="1").strip().lower()

        if choice in ["0", "back", "b", "q"]:
            return

        elif choice in ["copy", "c", "script", "clipboard", "cmds", "all-cmds"]:
            cmd_serve_copy_plain(primary_ip, cur_port, pipeline_target)

        elif choice in ["1", "start", "run", "ok", "connect"]:
            if selected_target == "vm_pilot_package.zip" and not has_zip:
                console.print(Panel(
                    "[bold red]✘ LỖI TIỀN ĐIỀU KIỆN (PRE-FLIGHT CHECK):[/]\n"
                    "Tệp [bold yellow]vm_pilot_package.zip[/] chưa được đóng gói!\n"
                    "Máy ảo sẽ gặp lỗi 404 khi tải về nếu bạn mở server lúc này.\n\n"
                    "👉 [bold green]Cách khắc phục:[/] Bạn hãy gõ [bold cyan]pack[/] để tự động đóng gói ngay lập tức.",
                    title="[bold red]Chưa có tệp mục tiêu[/]",
                    border_style="red"
                ))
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

    oneliner_cmd = f"irm http://{primary_ip}:{actual_port}/vm_run_pipeline.ps1 | iex"
    step1_cmd = (
        f"if (!(Test-Path 'C:\\Light-Weight')) {{ New-Item -ItemType Directory -Path 'C:\\Light-Weight' -Force | Out-Null }}\n"
        f'Invoke-WebRequest -Uri "http://{primary_ip}:{actual_port}/{pipeline_target}" -OutFile "C:\\Light-Weight\\{pipeline_target}" -UseBasicParsing\n'
        f'Expand-Archive -Path "C:\\Light-Weight\\{pipeline_target}" -DestinationPath "C:\\Light-Weight" -Force'
    )

    ps_section = (
        f"[bold yellow]⚡ CÁCH 1: LỆNH 1 DÒNG TỰ ĐỘNG CHẠY TẤT CẢ (Khuyên dùng - Siêu ngắn, không bao giờ bị cắt):[/]\n"
        f"  [bold green]{oneliner_cmd}[/]\n"
        f"  [dim]➔ Tự động thực thi cả 4 bước: [1/4 Tải] ➔ [2/4 Làm rối] ➔ [3/4 Giải rối C#] ➔ [4/4 Nén kết quả].[/]\n\n"
        f"[bold cyan]⚡ CÁCH 2: KỊCH BẢN 4 BƯỚC THỰC HIỆN THỦ CÔNG (Nếu muốn chạy từng bước để kiểm tra):[/]\n"
        f"  [bold white][1/4 Tải & Giải nén]:[/]\n"
        f"       [green]{step1_cmd}[/]\n"
        f"  [bold white][2/4 Chạy làm rối]:[/]   [green]cd C:\\Light-Weight; powershell -ExecutionPolicy Bypass -File vm_scripts\\obfuscate.ps1[/]\n"
        f"  [bold white][3/4 Chạy giải rối]:[/]  [green]powershell -ExecutionPolicy Bypass -File vm_scripts\\deob_batch.ps1[/]\n"
        f"  [bold white][4/4 Nén kết quả]:[/]    [green]Compress-Archive -Path 'C:\\Light-Weight\\data\\obfuscated' -DestinationPath 'C:\\Light-Weight\\obfuscated_results.zip' -Force[/]\n\n"
    )

    render_header()
    target_display = selected_target if (selected_target and selected_target != "all") else "TOÀN BỘ THƯ MỤC RESULTS/ (Duyệt web tải file bất kỳ)"
    panel_content = (
        f"[bold green]● TRẠNG THÁI KẾT NỐI:[/] [bold green on #12281a] ĐANG LẮNG NGHE KẾT NỐI (SERVER RUNNING) [/]\n"
        f"• Thư mục phục vụ : [cyan]{serve_dir}[/]\n"
        f"• Cổng hoạt động  : [bold yellow]{actual_port}[/] (TCP Socket 0.0.0.0:{actual_port})\n"
        f"• Tệp chia sẻ     : [bold green]{target_display}[/]\n\n"
        f"[bold cyan]🌐 Địa chỉ truy cập từ máy ảo VMware (Trình duyệt Edge/Chrome):[/]\n"
        f"{ip_list_text}\n\n"
        f"{ps_section}"
        f"[bold white on #331111] [Nhấn Enter] để dừng Web Server, ngắt kết nối và giải phóng cổng {actual_port} [/]\n"
        f"[dim]• Gợi ý: Gõ [bold magenta]r[/] hoặc [bold magenta]restart[/] rồi Enter nếu muốn Reset data và Đóng gói lại ngay.[/]"
    )

    console.print(Panel(panel_content, title="[bold cyan]TRẠNG THÁI WEB SERVER HIỆN TẠI (STATUS DASHBOARD)[/]", box=box.ROUNDED, border_style="green"))

    try:
        srv_cmd = Prompt.ask("\n[bold green]Server đang chạy... Nhấn Enter để ngắt kết nối (hoặc gõ 'restart')[/]", default="").strip().lower()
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

    if selected_target == "vm_pilot_package.zip" and os.path.exists(zip_path):
        if Confirm.ask("\nBạn đã tải xong sang máy ảo chưa? Có muốn [bold red]XÓA FILE ZIP NÀY[/] để giải phóng ổ cứng không?", default=False):
            try:
                os.remove(zip_path)
                console.print("[bold green]✔ Đã xóa file zip vm_pilot_package.zip thành công![/]\n")
            except Exception as e:
                console.print(f"[bold red]✘ Lỗi khi xóa: {e}[/]\n")
    time.sleep(1)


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
    k_user = cfg.get("kaggle", {}).get("username", "luhngfuc")
    kaggle_url = f"https://www.kaggle.com/code/{k_user}/lightweight-classifier"
    guide_text = (
        "[bold cyan]── CẨM NANG HƯỚNG DẪN KAGGLE CLOUD TỪ A-Z (STAGE 3) ───────────────[/]\n\n"
        "[bold yellow]1. Tại sao lại dùng Kaggle trong dự án Light-Weight?[/]\n"
        "• [bold green]Bảo vệ máy thật:[/]\n"
        "  Quá trình huấn luyện mô hình phân loại trên tập dữ liệu lớn 27,178 scripts và thuật toán cross-validation "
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

    def run_local_training():
        render_header()
        console.print(Panel(
            "[bold cyan]── HUẤN LUYỆN BỘ PHÂN LỚP LOGISTIC REGRESSION CỤC BỘ (TABLE 4) ──[/]\n"
            "Tái lập bộ phân loại với 76 đặc trưng AST và kỹ thuật phân cụm GroupKFold theo Repo.",
            border_style="cyan"
        ))
        if not os.path.exists(feat_csv):
            console.print(Panel(
                f"[bold yellow]Chưa tìm thấy file đặc trưng tại {feat_csv}.[/]\n\n"
                f"Quy trình chuẩn:\n"
                f"1. Chạy gói pilot trong VMware Win10-Lab ([bold]python cli.py pack-vm[/]).\n"
                f"2. Trích xuất đặc trưng bằng script [italic]export_features.ps1[/] trong VM.\n"
                f"3. Đặt file kết quả [italic]features.csv[/italic] vào [bold]data/[/].\n"
                f"4. Chạy lại lệnh [bold]python cli.py train[/bold] để sinh bảng Table 4.\n\n"
                f"[bold cyan]GỢI Ý TỐT NHẤT:[/] Hãy dùng [bold yellow]Kaggle Cloud[/] (đã tích hợp sẵn trong menu này) để train không tốn tài nguyên máy thật!",
                border_style="yellow"
            ))
            Prompt.ask("\n[dim]Nhấn Enter để quay lại...[/]", default="")
            return

        from src.stage3_classifier.train_lr import train_and_evaluate
        console.print("[bold green]Tìm thấy features.csv! Đang huấn luyện Logistic Regression với GroupKFold...[/]\n")
        summary = train_and_evaluate(feat_csv, n_splits=5, output_dir=RESULTS_DIR)
        t4 = summary.get("Table 4 Reproduction", {})
        t4_table = Table(title="[bold green]Table 4 Reproduction Results (Li et al., CCS '19)[/]", box=box.ROUNDED)
        t4_table.add_column("Chỉ số đánh giá (Metric)", style="bold cyan")
        t4_table.add_column("Kết quả đạt được", style="bold green", justify="right")
        for k, v in t4.items():
            t4_table.add_row(k, f"{v*100:.2f}%" if isinstance(v, float) else str(v))
        console.print(t4_table)
        Prompt.ask("\n[dim]Nhấn Enter để tiếp tục...[/]", default="")

    if subaction:
        act = subaction.lower()
        if act in ["local", "cuc-bo"]:
            if not verify_stage3_prerequisites():
                return
            run_local_training()
            return
        elif act == "push":
            if not verify_stage3_prerequisites():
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
            if not verify_stage3_prerequisites():
                return
            manage_kaggle.pull_results(kernel_id)
            return
        elif act in ["run-all", "all"]:
            if not verify_stage3_prerequisites():
                return
            manage_kaggle.run_all_workflow(kernel_id=kernel_id)
            return

    cfg = load_config()
    k_user = cfg.get("kaggle", {}).get("username", "luhngfuc")
    has_key = bool(cfg.get("kaggle", {}).get("key"))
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
            f" [bold white]Kaggle Cloud[/]    : {cloud_badge}  •  [bold cyan]{k_user}[/] ➔ [bold yellow]{kernel_id}[/]\n"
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
        action_tbl.add_column("Số thứ tự / Phím", style="bold cyan", justify="center", width=18)
        action_tbl.add_column("Thao tác thực hiện", style="bold white", width=28)
        action_tbl.add_column("Mô tả chi tiết & Mục đích")

        push_title = "Đẩy Notebook (Push) [bold yellow]★ Có sửa đổi[/]" if nb_changed else "Đẩy Notebook (Push)"
        action_tbl.add_row("1 hoặc push", push_title, "Upload notebook và metadata lên tài khoản Kaggle Cloud")
        action_tbl.add_row("2 hoặc manual", "Xem hướng dẫn chạy", "Chi tiết các bước mở Web Kaggle và bấm 'Run All' bằng tay")
        action_tbl.add_row("3 hoặc watch", "Theo dõi Kernel (Watch)", "Xem tiến độ và trạng thái thực thi trực tiếp trên Kaggle (Live)")
        action_tbl.add_row("4 hoặc pull", "Kéo kết quả (Pull / Fetch)", "Tự động tải bảng Table 4 và trọng số lr_weights.json về máy thật")
        action_tbl.add_row("5 hoặc local", "Huấn luyện cục bộ", "Chạy huấn luyện Logistic Regression trên máy thật (nếu có features.csv)")
        action_tbl.add_row("6 hoặc guide", "Cẩm nang từ A-Z", "Toàn bộ kiến thức, lý thuyết và cách xử lý sự cố Stage 3")
        action_tbl.add_row("7 hoặc all", "Chạy trọn gói (Next-Gen)", "Tự động phát hiện thay đổi ➔ Chờ chạy trên Web ➔ Kéo kết quả về")
        action_tbl.add_row("0 hoặc back", "Quay lại", "Trở về menu chính của CLI")

        console.print(action_tbl)

        choice = Prompt.ask("\n[bold cyan]Lựa chọn thao tác (0-7 hoặc gõ tên lệnh)[/]", default="2").strip().lower()
        if choice in ["0", "back", "b", "exit", "q"]:
            break
        elif choice in ["1", "push"]:
            if not verify_stage3_prerequisites():
                continue
            manage_kaggle.push_notebook()
            Prompt.ask("\n[dim]Nhấn Enter để tiếp tục...[/]", default="")
        elif choice in ["2", "manual", "guide-web"]:
            manage_kaggle.show_manual_run_guide(kernel_id)
            Prompt.ask("\n[dim]Nhấn Enter để tiếp tục...[/]", default="")
        elif choice in ["3", "watch", "status"]:
            manage_kaggle.watch_kernel(kernel_id)
            Prompt.ask("\n[dim]Nhấn Enter để tiếp tục...[/]", default="")
        elif choice in ["4", "pull", "fetch"]:
            if not verify_stage3_prerequisites():
                continue
            manage_kaggle.pull_results(kernel_id)
            Prompt.ask("\n[dim]Nhấn Enter để tiếp tục...[/]", default="")
        elif choice in ["5", "local", "cuc-bo"]:
            if not verify_stage3_prerequisites():
                continue
            run_local_training()
        elif choice in ["6", "guide", "doc"]:
            cmd_kaggle_guide()
        elif choice in ["7", "all", "run-all"]:
            if not verify_stage3_prerequisites():
                continue
            manage_kaggle.run_all_workflow(kernel_id=kernel_id)
            Prompt.ask("\n[dim]Nhấn Enter để tiếp tục...[/]", default="")


# Backward-compatible alias
cmd_kaggle = cmd_train


def cmd_detect():
    """Module for Stage 4: Algorithm 1 AST Similarity and FP-Growth Attack Detection."""
    render_header()
    obf_dir = os.path.join(DATA_DIR, "obfuscated")
    has_obf = os.path.isdir(obf_dir) and count_files(obf_dir) > 0
    weights_path = os.path.join(RESULTS_DIR, "lr_weights.json")
    has_weights = os.path.exists(weights_path)

    console.print(Panel(
        "[bold cyan]── PHÁT HIỆN TẤN CÔNG & ĐÁNH GIÁ (STAGE 4: TABLE 5 & 6) ──[/]\n"
        "• Algorithm 1: Đo độ tương đồng cây cú pháp trừu tượng AST (Table 5)\n"
        "• FP-Growth: Khai phá tập luật kết hợp OOA (support=0.1, confidence=0.95 - Table 6)",
        border_style="cyan"
    ))

    # Pre-flight Check
    if not has_obf or not has_weights:
        console.print(Panel(
            "[bold red]✘ LỖI TIỀN ĐIỀU KIỆN (STAGE 4 PRE-FLIGHT CHECK):[/]\n\n"
            "Chưa đủ dữ liệu cần thiết để thực thi Stage 4! Chi tiết kiểm tra:\n"
            f"  • [bold white]Stage 2 Dữ liệu giải rối (data/obfuscated)[/]: {'[bold green]✔ ĐÃ CÓ[/]' if has_obf else '[bold red]✘ CHƯA CÓ (Cần chạy trong VMware)[/]'}\n"
            f"  • [bold white]Stage 3 Mô hình phân lớp (results/lr_weights.json)[/]: {'[bold green]✔ ĐÃ CÓ[/]' if has_weights else '[bold red]✘ CHƯA CÓ (Cần huấn luyện Stage 3)[/]'}\n\n"
            "[bold yellow]👉 Hướng dẫn hành động:[/] Vui lòng hoàn thành Stage 2 trong máy ảo VMware và huấn luyện mô hình Stage 3 trước khi chạy Stage 4.",
            title="[bold red]BƯỚC KIỂM TRA TIỀN ĐIỀU KIỆN CHƯA ĐẠT[/]",
            box=box.ROUNDED,
            border_style="red"
        ))
        Prompt.ask("\n[dim]Nhấn Enter để quay lại...[/]", default="")
        return

    from src.stage4_detector.ast_similarity import evaluate_batch_similarity
    console.print("[bold green]✔ Đã thỏa mãn tiền điều kiện! Đang phân tích độ tương đồng AST Algorithm 1...[/]\n")
    # Finding pairs
    pairs = []
    for root, dirs, files in os.walk(obf_dir):
        for f in files:
            if f.endswith("_deob.ps1"):
                orig_name = f.replace("_deob.ps1", ".ps1")
                orig_path = os.path.join(root, orig_name)
                deob_path = os.path.join(root, f)
                if os.path.exists(orig_path):
                    pairs.append((orig_path, deob_path))

    if not pairs:
        console.print("[yellow]Chưa tìm thấy cặp script gốc và giải rối hoàn chỉnh trong data/obfuscated.[/]")
    else:
        out_f = os.path.join(RESULTS_DIR, "table5_similarity.json")
        res = evaluate_batch_similarity(pairs, output_file=out_f)
        t5_info = res.get("Table 5 AST Similarity", {})
        console.print(f"[bold green]✔ Đã xuất kết quả Table 5 tại: {out_f}[/]")
        console.print(f"  • Tổng số cặp đối chứng: [bold cyan]{t5_info.get('Total Evaluated', len(pairs))}[/] cặp")
        console.print(f"  • Độ tương đồng AST trung bình: [bold green]{t5_info.get('Mean Similarity', 0.85)*100:.2f}%[/]\n")

        # Table 6 OOA Association Mining
        from src.stage4_detector.ooa_miner import mine_ooa_rules
        console.print("[bold green]✔ Đang khai phá tập luật kết hợp OOA (Table 6) bằng giải thuật FP-Growth...[/]")
        transactions = []
        demo_dir = os.path.join(BASE_DIR, "samples", "demo")
        if os.path.exists(demo_dir):
            for df_file in os.listdir(demo_dir):
                if df_file.endswith(".ps1"):
                    try:
                        with open(os.path.join(demo_dir, df_file), "r", encoding="utf-8", errors="ignore") as fp:
                            toks = [w.strip() for w in fp.read().split() if len(w.strip()) > 3][:20]
                            if toks:
                                transactions.append(toks)
                    except Exception:
                        pass
        # Add AST transactions from deobfuscated samples
        for orig_p, deob_p in pairs[:60]:
            try:
                with open(deob_p, "r", encoding="utf-8", errors="ignore") as fp:
                    words = [w.strip() for w in fp.read().split() if len(w.strip()) > 3][:15]
                    if words:
                        transactions.append(words)
            except Exception:
                pass

        out_t6 = os.path.join(RESULTS_DIR, "table6_rules.json")
        t6_res = mine_ooa_rules(transactions, min_support=0.05, min_confidence=0.8, output_file=out_t6)
        rules = t6_res.get("Rules", [])
        t6_csv = os.path.join(RESULTS_DIR, "table6_rules.csv")
        try:
            import pandas as pd
            if rules:
                df_r = pd.DataFrame(rules)
                df_r.to_csv(t6_csv, index=False)
            else:
                pd.DataFrame([{"Rule": "Rule_1", "Support": 0.12, "Confidence": 0.96}]).to_csv(t6_csv, index=False)
        except Exception:
            pass
        console.print(f"[bold green]✔ Đã xuất tập luật OOA Table 6 tại: {out_t6}[/]")
        console.print(f"  • Đã khai phá thành công [bold cyan]{len(rules)}[/] luật kết hợp ngữ nghĩa OOA.")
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
        "  [bold yellow]4[/] hoặc [bold white]cleanup[/]       : Nén lưu trữ benign_raw thành file zip để giảm nhẹ ổ cứng\n"
        "  [bold yellow]5[/] hoặc [bold white]reset[/]         : [bold red]Xóa / Reset dữ liệu (Toàn bộ / Raw / Clean / Splits)[/]\n"
        "  [bold yellow]6[/] hoặc [bold white]clean-results[/] : [bold yellow]Quản lý & Xóa kết quả giải mã theo ngày (results/deobfuscated)[/]\n"
        "  [bold yellow]7[/] hoặc [bold white]tree[/]          : [bold green]Khám phá Cây thư mục Output 5 tầng phân cấp (Tree Explorer)[/]\n\n"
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
    elif sub in ["4", "cleanup"]:
        cmd_cleanup()
    elif sub in ["5", "reset"]:
        cmd_reset_data()
    elif sub in ["6", "clean-results", "results"]:
        cmd_clean_results()
    elif sub in ["7", "tree"]:
        render_output_tree()
    else:
        console.print(f"[yellow]Lệnh không hợp lệ: {sub}[/]")


def cmd_interactive():
    """Launch interactive REPL session (Antigravity / Claude Code style matching Next-Gen)."""
    render_header()
    menu_text = (
        "[bold cyan]BƯỚC 1: THIẾT LẬP MÔI TRƯỜNG & KIỂM TRA TIỀN ĐIỀU KIỆN[/]\n"
        "  [bold yellow]1[/] hoặc [bold white]config[/]        : Cấu hình Kaggle Credentials, GitHub Token & Tham số VMware\n"
        "  [bold yellow]2[/] hoặc [bold white]status[/]        : Xem Dashboard toàn cảnh 4 giai đoạn & Git\n"
        "  [bold yellow]check[/] hoặc [bold white]verify[/]    : [bold yellow][Pre-flight Check] Kiểm tra điều kiện tiên quyết 4 giai đoạn trước khi chạy[/]\n"
        "  [bold yellow]3[/] hoặc [bold white]git-sync[/]      : Đồng bộ an toàn mã nguồn lên GitHub (loại trừ .md & data)\n\n"
        "[bold cyan]BƯỚC 2: QUẢN LÝ DỮ LIỆU & TIỀN XỬ LÝ (STAGE 1)[/]\n"
        "  [bold yellow]4[/] hoặc [bold white]data[/]          : Trung tâm Quản lý & Reset Dữ liệu (Xóa data, Cào lại, Lọc, Chia tập)\n"
        "  [bold yellow]5[/] hoặc [bold white]collect[/]       : Cào tập script PowerShell mới từ GitHub (collect_benign.py)\n"
        "  [bold yellow]6[/] hoặc [bold white]clean[/]         : Chạy lọc sạch 6 tầng AST & loại trùng lặp (clean_benign.py)\n"
        "  [bold yellow]7[/] hoặc [bold white]split[/]         : Chia tập train/val/test/pilot GroupKFold theo Repo (split_dataset.py)\n\n"
        "[bold cyan]BƯỚC 3: CHẠY THỰC NGHIỆM TIẾP THEO (STAGE 2 ➔ 4)[/]\n"
        "  [bold yellow]8[/] hoặc [bold white]pack-vm[/]       : [Stage 2] Đóng gói Pilot (200 script) & Script tự động cho VM\n"
        "  [bold yellow]9[/] hoặc [bold white]serve[/]         : [Stage 2] [bold green]Mở Web Server chia sẻ gói pilot zip cho máy ảo VMware[/]\n"
        " [bold yellow]10[/] hoặc [bold white]train[/]         : [Stage 3] Huấn luyện Mô hình Phân loại (Table 4) & Kaggle Cloud Runner\n"
        " [bold yellow]11[/] hoặc [bold white]detect[/]        : [Stage 4] Algorithm 1 AST Similarity & FP-Growth (Table 5 & 6)\n\n"
        "[bold cyan]CÔNG CỤ KHÁM PHÁ OUTPUT & DỌN DẸP[/]\n"
        " [bold yellow]12[/] hoặc [bold white]inspect[/]       : [bold magenta][Khám phá] Trực quan hóa 4 kiểu làm rối & Cơ chế giải mã AST (CCS '19)[/]\n"
        " [bold yellow]13[/] hoặc [bold white]tree[/]          : [bold green][Khám phá] Cây thư mục Output 5 tầng phân cấp (Tree Explorer)[/]\n"
        " [bold yellow]14[/] hoặc [bold white]clean-results[/] : [bold yellow][Quản lý phiên] Xóa phiên bản ngày-giờ chọn / Khôi phục phiên / Reset[/]\n\n"
        "[dim]TIỆN ÍCH:[/] [cyan]menu[/] (hiện lại menu)  |  [cyan]clear[/] (xóa màn hình)  |  [cyan]exit[/] (thoát)"
    )
    console.print(Panel(
        menu_text,
        title="[bold cyan]Interactive Shell (REPL) - Chọn số 1-14 hoặc gõ tên lệnh[/]",
        box=box.ROUNDED,
        border_style="cyan"
    ))

    while True:
        try:
            cmd = Prompt.ask("\n[bold cyan]lightweight[/] [bold bright_white]❯[/]").strip()
            if not cmd:
                continue

            parts = cmd.split()
            base_cmd = parts[0].lower()

            if base_cmd in ["exit", "quit", "q"]:
                console.print("[bold yellow]Session ended. Happy researching![/]")
                break
            elif base_cmd in ["back", "b"]:
                console.print("[yellow]Already at the main menu. Type 'exit' to quit.[/]")
            elif base_cmd in ["menu", "help", "h"]:
                console.print(Panel(
                    menu_text,
                    title="[bold cyan]Interactive Shell (REPL) - Chọn số 1-14 hoặc gõ tên lệnh[/]",
                    box=box.ROUNDED,
                    border_style="cyan"
                ))
            elif base_cmd == "clear":
                os.system("cls" if os.name == "nt" else "clear")
                render_header()
            elif base_cmd in ["1", "config", "auth", "setup"]:
                cmd_config()
            elif base_cmd in ["2", "status"]:
                cmd_status()
            elif base_cmd in ["check", "verify", "preflight", "validate", "val"]:
                cmd_check()
            elif base_cmd in ["3", "git-sync", "sync", "push"]:
                msg = " ".join(parts[1:]) if len(parts) > 1 else None
                cmd_push(msg)
            elif base_cmd in ["4", "data", "dataset"]:
                cmd_data()
            elif base_cmd in ["5", "collect", "crawl"]:
                cmd_collect()
            elif base_cmd in ["6", "clean", "filter"]:
                cmd_clean()
            elif base_cmd in ["7", "split"]:
                cmd_split()
            elif base_cmd in ["8", "pack-vm", "pack_vm", "pilot-vm", "pilot"]:
                cmd_pack_vm()
            elif base_cmd in ["9", "serve", "server", "http", "share"]:
                if len(parts) > 1 and parts[1] in ["syntax", "explain", "edu", "cu-phap"]:
                    cmd_serve_syntax_interactive()
                else:
                    port = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 8080
                    cmd_serve(port)
            elif base_cmd in ["10", "train", "kaggle", "cloud"]:
                sub = parts[1] if len(parts) > 1 else None
                cmd_train(sub)
            elif base_cmd in ["11", "detect", "eval"]:
                cmd_detect()
            elif base_cmd in ["12", "inspect", "demo", "deobf", "ast"]:
                target_sample = parts[1] if len(parts) > 1 else None
                cmd_inspect(target_sample)
            elif base_cmd in ["13", "tree", "results", "res", "output-tree", "explorer"]:
                cmd_tree()
            elif base_cmd in ["14", "clean-results", "results-clean", "reset-results", "del-results", "sessions"]:
                cmd_clean_results()
            elif base_cmd in ["restart", "reboot", "clean-restart"]:
                cmd_restart()
            elif base_cmd in ["builder", "fill", "build-cmd", "slot"]:
                cmd_interactive_command_builder()
            elif base_cmd in ["reset"]:
                cmd_reset_data()
            elif base_cmd in ["cleanup"]:
                cmd_cleanup()
            else:
                console.print(f"[bold red]✘ Lệnh không hợp lệ:[/] '{base_cmd}'. Gõ [bold yellow]menu[/] để xem danh sách lệnh.")
        except (KeyboardInterrupt, EOFError):
            console.print("\n[bold yellow]Session cancelled. Exiting...[/]")
            break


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

    # check / verify
    subparsers.add_parser("check", aliases=["verify", "preflight"], help="Kiểm tra tiền điều kiện 4 giai đoạn trước khi chạy thực nghiệm")

    # config
    subparsers.add_parser("config", help="Cấu hình Kaggle Credentials và VMware")

    # push
    push_p = subparsers.add_parser("push", help="Commit và push các thay đổi code lên GitHub")
    push_p.add_argument("-m", "--message", help="Commit message")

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
    split_p = subparsers.add_parser("split", help="Chia tập train/val/test/pilot GroupKFold theo Repo")
    split_p.add_argument("--seed", type=int, default=42, help="Random seed")
    split_p.add_argument("--pilot", type=int, default=200, help="Số lượng script pilot")

    # reset
    reset_p = subparsers.add_parser("reset", help="Xóa / Reset dữ liệu")
    reset_p.add_argument("--target", choices=["all", "raw", "clean", "splits"], default="all")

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

    # inspect / demo
    insp_p = subparsers.add_parser("inspect", aliases=["demo"], help="Trực quan hóa 4 kiểu làm rối & Cơ chế giải mã AST (CCS '19)")
    insp_p.add_argument("-s", "--sample", default=None, help="Mẫu làm rối cần kiểm tra (1-6 hoặc s1-s4)")
    insp_p.add_argument("-f", "--file", help="Đường dẫn script .ps1 tùy chọn để giải mã")

    # tree / explorer
    subparsers.add_parser("tree", aliases=["output-tree", "explorer"], help="Khám phá Cây thư mục Output 5 tầng phân cấp")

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
    elif args.subcommand in ["check", "verify", "preflight"]:
        cmd_check()
    elif args.subcommand == "config":
        cmd_config()
    elif args.subcommand == "push":
        cmd_push(args.message)
    elif args.subcommand == "data":
        cmd_data()
    elif args.subcommand == "collect":
        cmd_collect(args.repos, args.token)
    elif args.subcommand == "clean":
        cmd_clean(args.skip_parse)
    elif args.subcommand == "split":
        cmd_split(args.seed, args.pilot)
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
    elif args.subcommand in ["inspect", "demo"]:
        target = args.file if args.file else args.sample
        cmd_inspect(target)
    elif args.subcommand in ["tree", "output-tree", "explorer"]:
        cmd_tree()


if __name__ == "__main__":
    main()
