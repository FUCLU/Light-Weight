#!/usr/bin/env python3
"""
Light-Weight PowerShell Deobfuscation CLI
Reproduction Framework for Li et al., CCS '19
Engineered with Antigravity (AGY) aesthetic.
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
except ImportError:
    subprocess.run([sys.executable, "-m", "pip", "install", "rich", "tqdm", "scikit-learn", "pandas", "mlxtend"], check=True)
    from rich.console import Console
    from rich.panel import Panel
    from rich.table import Table
    from rich.text import Text
    from rich.prompt import Prompt, Confirm
    from rich import box
    from rich.align import Align
    from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TimeRemainingColumn

console = Console()

# File paths
DATA_DIR = os.path.join(BASE_DIR, "data")
RAW_DIR = os.path.join(DATA_DIR, "benign_raw")
CLEAN_DIR = os.path.join(DATA_DIR, "benign_clean")
SPLITS_DIR = os.path.join(DATA_DIR, "splits")
PILOT_DIR = os.path.join(SPLITS_DIR, "pilot")
SCRIPTS_DIR = os.path.join(BASE_DIR, "scripts")
VM_SCRIPTS_DIR = os.path.join(BASE_DIR, "vm_scripts")
RESULTS_DIR = os.path.join(BASE_DIR, "results")
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")

# Git executable detection (prefer Windows Git over MSYS)
GIT_EXE = "git"
for cand in ["C:\\Program Files\\Git\\cmd\\git.exe", "C:\\Program Files (x86)\\Git\\cmd\\git.exe"]:
    if os.path.exists(cand):
        GIT_EXE = cand
        break


def render_header():
    """Render centered ANSI banner in AGY/Next-Gen style."""
    banner = """
██╗     ██╗ ██████╗ ██╗  ██╗████████╗   ██╗    ██╗███████╗██╗ ██████╗ ██╗  ██╗████████╗
██║     ██║██╔════╝ ██║  ██║╚══██╔══╝   ██║    ██║██╔════╝██║██╔════╝ ██║  ██║╚══██╔══╝
██║     ██║██║  ███╗███████║   ██║█████╗██║ █╗ ██║█████╗  ██║██║  ███╗███████║   ██║   
██║     ██║██║   ██║██╔══██║   ██║╚════╝██║███╗██║██╔══╝  ██║██║   ██║██╔══██║   ██║   
███████╗██║╚██████╔╝██║  ██║   ██║      ╚███╔███╔╝███████╗██║╚██████╔╝██║  ██║   ██║   
╚══════╝╚═╝ ╚═════╝ ╚═╝  ╚═╝   ╚═╝       ╚══╝╚══╝ ╚══════╝╚═╝ ╚═════╝ ╚═╝  ╚═╝   ╚═╝   
"""
    console.print(Align.center(Text(banner, style="bold cyan")))
    console.print(Align.center(Text(
        "Effective and Light-Weight PowerShell Deobfuscation & Attack Detection (CCS '19)\n"
        "Unified CLI Management & Reproduction Center\n",
        style="dim italic"
    )))


def count_files(folder: str, ext: str = ".ps1") -> int:
    """Safely count files in a folder without loading all into memory."""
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
    return cnt


def get_git_info() -> Dict[str, str]:
    """Inspect current git repository status."""
    info = {
        "branch": "unknown",
        "remote": "none",
        "status": "clean",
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
    """Display comprehensive status dashboard for all 4 stages of the paper."""
    render_header()
    git_info = get_git_info()

    # 1. Pipeline Stages
    tbl = Table(title="[bold yellow]★ TIẾN ĐỘ 4 GIAI ĐOẠN PAPER CCS '19[/]", box=box.ROUNDED, expand=True)
    tbl.add_column("Giai đoạn", style="bold cyan", width=22)
    tbl.add_column("Mục tiêu bài báo", style="white")
    tbl.add_column("Tài nguyên & Trạng thái", style="magenta")
    tbl.add_column("Tiến độ", justify="center", width=16)

    # Stage 1: Benign Dataset
    n_raw = count_files(RAW_DIR)
    raw_zip = os.path.exists(os.path.join(DATA_DIR, "benign_raw.zip"))
    n_clean = count_files(CLEAN_DIR)
    n_train = count_files(os.path.join(SPLITS_DIR, "train"))
    n_val = count_files(os.path.join(SPLITS_DIR, "val"))
    n_test = count_files(os.path.join(SPLITS_DIR, "test"))
    n_pilot = count_files(PILOT_DIR)

    st1_desc = f"Clean: {n_clean:,} | Splits: {n_train:,} tr / {n_val:,} val / {n_test:,} te | Pilot: {n_pilot}"
    if raw_zip:
        st1_desc += " (Raw archived)"
    tbl.add_row(
        "Stage 1: Benign Data",
        "Thu thập GitHub, lọc 6 tầng, chia GroupKFold",
        st1_desc,
        "[bold green]✔ HOÀN THÀNH[/]" if n_clean > 0 else "[yellow]Đang chờ[/]"
    )

    # Stage 2: Obfuscation & Features
    vm_pack = os.path.join(RESULTS_DIR, "vm_pilot_package.zip")
    st2_has_pack = os.path.exists(vm_pack)
    obf_pairs = count_files(os.path.join(DATA_DIR, "obfuscated"))
    tbl.add_row(
        "Stage 2: Obfuscation",
        "Invoke-Obfuscation S1-S4 & trích xuất 76 đặc trưng AST",
        f"Gói VM: {'Sẵn sàng (' + os.path.basename(vm_pack) + ')' if st2_has_pack else 'Chưa tạo'} | Cặp obf: {obf_pairs}",
        "[bold green]Sẵn sàng test VM[/]" if st2_has_pack else "[bold yellow]Cần pack VM[/]"
    )

    # Stage 3: Classifier (Table 4)
    model_file = os.path.join(RESULTS_DIR, "lr_weights.json")
    st3_done = os.path.exists(model_file)
    tbl.add_row(
        "Stage 3: Classifier",
        "Huấn luyện Logistic Regression tái lập Table 4",
        f"Mô hình: {'lr_weights.json có sẵn' if st3_done else 'Chưa huấn luyện'} | Baseline Kaggle",
        "[bold green]✔ Đã có model[/]" if st3_done else "[dim]Đang chờ Stage 2[/]"
    )

    # Stage 4: Attack Detection (Table 5 & 6)
    st4_res = os.path.exists(os.path.join(RESULTS_DIR, "table5_similarity.json"))
    tbl.add_row(
        "Stage 4: Detection",
        "Algorithm 1 AST Similarity (Table 5) & FP-Growth OOA (Table 6)",
        f"Kết quả Table 5 & 6: {'Đã sinh' if st4_res else 'Chưa chạy'}",
        "[bold green]✔ Hoàn tất[/]" if st4_res else "[dim]Đang chờ Stage 3[/]"
    )

    console.print(tbl)

    # 2. Environment & Git Status
    env_tbl = Table(title="[bold green]⚙ THÔNG TIN MÔI TRƯỜNG & GIT REPO[/]", box=box.ROUNDED, expand=True)
    env_tbl.add_column("Hạng mục", style="bold cyan", width=22)
    env_tbl.add_column("Giá trị", style="white")

    env_tbl.add_row("Git Repository", git_info["remote"])
    env_tbl.add_row("Git Branch & Status", f"{git_info['branch']} ➔ {git_info['status']}")
    env_tbl.add_row("Python Host", f"{sys.version.split()[0]} ({sys.executable})")
    env_tbl.add_row("Máy ảo VMware", "Win10-Lab (PowerShell 5.1, Snapshot: clean-tools-ready)")
    cs_bin = "D:\\Project\\Effective-and-Light-Weight-Deobfuscation-and-Semantic-Aware-Attack-Detection-for-PowerShell-Scripts\\bin\\Debug\\PowershellDeobfuscation.exe"
    env_tbl.add_row("C# Tool Deobfuscation", f"{'✔ Sẵn sàng (.NET 4.8 x86)' if os.path.exists(cs_bin) else '[red]Chưa tìm thấy[/]'}")

    console.print(env_tbl)


def cmd_push(commit_msg: Optional[str] = None):
    """Safely commit and push updates to GitHub origin main."""
    console.print(Panel("[bold cyan]── ĐỒNG BỘ MÃ NGUỒN LÊN GITHUB ───────────────────────[/]", border_style="cyan"))
    git_info = get_git_info()
    console.print(f"[bold]Remote:[/] {git_info['remote']}")
    console.print(f"[bold]Branch:[/] {git_info['branch']}")

    try:
        p_st = subprocess.run([GIT_EXE, "-C", BASE_DIR, "status", "--porcelain"], capture_output=True, text=True)
        changes = [l.strip() for l in p_st.stdout.splitlines() if l.strip()]

        if not changes:
            console.print("[bold green]✔ Mã nguồn đã sạch sẽ và hoàn toàn đồng bộ với GitHub![/]")
            return

        console.print(f"\n[yellow]Phát hiện {len(changes)} thay đổi chưa commit:[/]")
        for c in changes[:8]:
            console.print(f"  [dim]{c}[/]")
        if len(changes) > 8:
            console.print(f"  [dim]... và {len(changes) - 8} thay đổi khác[/]")

        if not commit_msg:
            commit_msg = Prompt.ask("\n[bold cyan]Nhập commit message[/]", default="feat: update Light-Weight pipeline and automation scripts")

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

    # 1. obfuscate.ps1
    obf_ps1 = os.path.join(VM_SCRIPTS_DIR, "obfuscate.ps1")
    if not os.path.exists(obf_ps1):
        content = """# PowerShell 5.1 automation for Invoke-Obfuscation inside VM
param(
    [string]$InputDir = "C:\\Light-Weight\\data\\pilot",
    [string]$OutputDir = "C:\\Light-Weight\\data\\obfuscated",
    [string]$ModulePath = "C:\\Light-Weight\\tools\\Invoke-Obfuscation\\Invoke-Obfuscation.psd1"
)

Import-Module $ModulePath -Force
if (-not (Test-Path $OutputDir)) { New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null }

$files = Get-ChildItem -Path $InputDir -Filter "*.ps1"
$total = $files.Count
$idx = 0

Write-Host "=== Bắt đầu làm rối $total scripts với Invoke-Obfuscation (S1-S4) ===" -ForegroundColor Cyan
foreach ($f in $files) {
    $idx++
    Write-Progress -Activity "Obfuscating Pilot Scripts" -Status "[$idx / $total] $($f.Name)" -PercentComplete (($idx / $total) * 100)
    
    $outSub = Join-Path $OutputDir ($f.BaseName)
    if (-not (Test-Path $outSub)) { New-Item -ItemType Directory -Path $outSub -Force | Out-Null }
    
    # Sao chép bản gốc
    Copy-Item $f.FullName -Destination (Join-Path $outSub "original.ps1") -Force
    
    # S1: Token All
    try {
        $s1 = Out-ObfuscatedStringCommand -ScriptPath $f.FullName -TokenAll -NoNewLines
        Set-Content -Path (Join-Path $outSub "S1_token.ps1") -Value $s1 -Encoding UTF8
    } catch { }

    # S2: AST Encoding
    try {
        $s2 = Out-ObfuscatedStringCommand -ScriptPath $f.FullName -Ascii -NoNewLines
        Set-Content -Path (Join-Path $outSub "S2_encoding.ps1") -Value $s2 -Encoding UTF8
    } catch { }

    # S3: Launcher Rnd
    try {
        $s3 = Out-ObfuscatedStringCommand -ScriptPath $f.FullName -Launcher Rnd -NoNewLines
        Set-Content -Path (Join-Path $outSub "S3_launcher.ps1") -Value $s3 -Encoding UTF8
    } catch { }
}

Write-Host "Hoàn tất làm rối tập Pilot!" -ForegroundColor Green
"""
        with open(obf_ps1, "w", encoding="utf-8") as fp:
            fp.write(content)

    # 2. deob_batch.ps1
    deob_ps1 = os.path.join(VM_SCRIPTS_DIR, "deob_batch.ps1")
    if not os.path.exists(deob_ps1):
        content = """# Batch deobfuscation using PowershellDeobfuscation.exe inside VM
param(
    [string]$DeobExe = "C:\\Light-Weight\\tools\\PowershellDeobfuscation.exe",
    [string]$TargetDir = "C:\\Light-Weight\\data\\obfuscated"
)

$obfFiles = Get-ChildItem -Path $TargetDir -Recurse -Filter "S*.ps1"
$total = $obfFiles.Count
$idx = 0

Write-Host "=== Giải rối $total mẫu bằng PowershellDeobfuscation.exe ===" -ForegroundColor Cyan
foreach ($f in $obfFiles) {
    $idx++
    $outPath = Join-Path $f.DirectoryName ($f.BaseName + "_deob.ps1")
    Write-Progress -Activity "Deobfuscating" -Status "[$idx / $total] $($f.Name)" -PercentComplete (($idx / $total) * 100)
    
    & $DeobExe $f.FullName $outPath
}
Write-Host "Hoàn tất giải rối!" -ForegroundColor Green
"""
        with open(deob_ps1, "w", encoding="utf-8") as fp:
            fp.write(content)

    # 3. README_VM.txt
    readme_vm = os.path.join(VM_SCRIPTS_DIR, "README_VM.txt")
    if not os.path.exists(readme_vm):
        content = """=== HƯỚNG DẪN THỰC THI TRONG MÁY ẢO VMWARE (Win10-Lab) ===

1. Kéo hoặc giải nén file vm_pilot_package.zip vào thư mục C:\\Light-Weight\\ trong VM.
2. Cấu trúc thư mục trong VM cần có:
   C:\\Light-Weight\\
     ├── tools\\
     │    ├── Invoke-Obfuscation\\ (Đã cài sẵn theo snapshot)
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
        with open(readme_vm, "w", encoding="utf-8") as fp:
            fp.write(content)


def cmd_pack_vm():
    """Package pilot dataset and VM automation scripts into a portable zip package."""
    render_header()
    ensure_vm_scripts()
    os.makedirs(RESULTS_DIR, exist_ok=True)

    zip_target = os.path.join(RESULTS_DIR, "vm_pilot_package.zip")
    console.print(Panel(
        f"[bold cyan]── ĐÓNG GÓI BỘ THỬ NGHIỆM PILOT CHO MÁY ẢO VMWARE ─────[/]\n"
        f"Mục tiêu: Đóng gói 200 script sạch từ [yellow]{PILOT_DIR}[/] + bộ script tự động hóa trong [yellow]{VM_SCRIPTS_DIR}[/].",
        border_style="cyan"
    ))

    if not os.path.exists(PILOT_DIR) or count_files(PILOT_DIR) == 0:
        console.print(f"[bold red]✘ Lỗi: Thư mục pilot chưa có dữ liệu tại {PILOT_DIR}. Hãy chạy split_dataset.py trước.[/]")
        return

    pilot_files = glob.glob(os.path.join(PILOT_DIR, "*.ps1"))
    vm_script_files = glob.glob(os.path.join(VM_SCRIPTS_DIR, "*"))

    total_items = len(pilot_files) + len(vm_script_files)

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

    sz_mb = os.path.getsize(zip_target) / (1024 * 1024)
    console.print(Panel(
        f"[bold green]✔ ĐÃ ĐÓNG GÓI THÀNH CÔNG GÓI PILOT CHO VMWARE![/]\n\n"
        f"• File nén: [bold yellow]{zip_target}[/] ({sz_mb:.2f} MB)\n"
        f"• Chứa: [bold]{len(pilot_files)} script pilot[/] và [bold]{len(vm_script_files)} script automation[/].\n\n"
        f"[bold cyan]Các bước tiếp theo trong VMware Win10-Lab:[/]\n"
        f"1. Copy file [yellow]{zip_target}[/] vào máy ảo qua Shared Folder hoặc kéo thả.\n"
        f"2. Giải nén vào [bold]C:\\Light-Weight\\[/].\n"
        f"3. Chạy [italic]powershell -ExecutionPolicy Bypass -File vm_scripts\\obfuscate.ps1[/] để làm rối S1-S4.\n"
        f"4. Chạy [italic]powershell -ExecutionPolicy Bypass -File vm_scripts\\deob_batch.ps1[/] để giải rối.\n"
        f"5. Copy kết quả thư mục [bold]data/obfuscated/[/] về lại Host để đối chiếu Table 4 & 5.",
        border_style="green"
    ))


def cmd_cleanup():
    """Compress data/benign_raw into a zip archive to free up inodes and disk space."""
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
            shutil.rmtree(RAW_DIR)
        console.print("[bold green]✔ Đã dọn dẹp xong! Ổ đĩa của bạn đã được giải phóng hoàn toàn.[/]")


def cmd_train():
    """Module for Stage 3: Train Logistic Regression model with GroupKFold."""
    render_header()
    console.print(Panel(
        "[bold cyan]── HUẤN LUYỆN BỘ PHÂN LỚP LOGISTIC REGRESSION (TABLE 4) ──[/]\n"
        "Tái lập bộ phân loại với 76 đặc trưng AST và kỹ thuật phân cụm GroupKFold theo Repo.",
        border_style="cyan"
    ))
    feat_csv = os.path.join(DATA_DIR, "features.csv")
    if not os.path.exists(feat_csv):
        console.print(Panel(
            f"[bold yellow]Chưa tìm thấy file đặc trưng tại {feat_csv}.[/]\n\n"
            f"Quy trình chuẩn:\n"
            f"1. Chạy gói pilot trong VMware Win10-Lab ([bold]python cli.py pack-vm[/]).\n"
            f"2. Trích xuất đặc trưng bằng script [italic]export_features.ps1[/].\n"
            f"3. Đặt file kết quả [italic]features.csv[/italic] vào [bold]data/[/].\n"
            f"4. Chạy lại lệnh [bold]python cli.py train[/bold] để sinh bảng Table 4.",
            border_style="yellow"
        ))
        return

    console.print("[bold green]Tìm thấy features.csv! Bắt đầu huấn luyện...[/]")
    # Placeholder for actual training logic once features are extracted


def cmd_interactive():
    """Main interactive REPL loop in AGY/Next-Gen style."""
    while True:
        cmd_status()
        console.print("\n[bold cyan]╔═══ BẢNG ĐIỀU KHIỂN LIGHT-WEIGHT (CCS '19) ═══════════════╗[/]")
        console.print("[bold cyan]║[/]  [bold white]1.[/] [bold green]Git Sync & Push[/]     - Tự động đẩy code sạch lên GitHub    [bold cyan]║[/]")
        console.print("[bold cyan]║[/]  [bold white]2.[/] [bold yellow]Pack VMware Pilot[/]   - Đóng gói 200 pilot & script cho VM  [bold cyan]║[/]")
        console.print("[bold cyan]║[/]  [bold white]3.[/] [bold magenta]Cleanup Raw Dataset[/] - Nén zip benign_raw, dọn nhẹ ổ đĩa  [bold cyan]║[/]")
        console.print("[bold cyan]║[/]  [bold white]4.[/] [bold blue]Train Classifier[/]    - Huấn luyện Logistic Regression (T4) [bold cyan]║[/]")
        console.print("[bold cyan]║[/]  [bold white]5.[/] [bold red]Attack Detection[/]    - Algorithm 1 & FP-Growth (T5, T6)    [bold cyan]║[/]")
        console.print("[bold cyan]║[/]  [bold white]6.[/] [bold cyan]Làm mới Dashboard[/]   - Quét lại trạng thái dữ liệu/mô hình [bold cyan]║[/]")
        console.print("[bold cyan]║[/]  [bold white]0.[/] [dim]Thoát[/]               - Trở về terminal                     [bold cyan]║[/]")
        console.print("[bold cyan]╚══════════════════════════════════════════════════════════════╝[/]")

        choice = Prompt.ask("\n[bold yellow]Chọn tác vụ (0-6)[/]", default="1")

        if choice == "1":
            cmd_push()
            Prompt.ask("\n[dim]Nhấn Enter để tiếp tục...[/]")
        elif choice == "2":
            cmd_pack_vm()
            Prompt.ask("\n[dim]Nhấn Enter để tiếp tục...[/]")
        elif choice == "3":
            cmd_cleanup()
            Prompt.ask("\n[dim]Nhấn Enter để tiếp tục...[/]")
        elif choice == "4":
            cmd_train()
            Prompt.ask("\n[dim]Nhấn Enter để tiếp tục...[/]")
        elif choice == "5":
            console.print("[dim yellow]Chức năng Attack Detection (Stage 4) sẽ hoạt động sau khi có kết quả Stage 2 & 3.[/]")
            Prompt.ask("\n[dim]Nhấn Enter để tiếp tục...[/]")
        elif choice == "6":
            continue
        elif choice == "0":
            console.print("\n[bold yellow]Tạm biệt! Hẹn gặp lại trong phiên làm việc tiếp theo.[/]")
            break


def main():
    parser = argparse.ArgumentParser(
        description="Light-Weight PowerShell Deobfuscation Framework CLI",
        formatter_class=argparse.RawTextHelpFormatter
    )
    subparsers = parser.add_subparsers(dest="subcommand")

    # interactive
    subparsers.add_parser("interactive", help="Khởi động giao diện dòng lệnh tương tác")

    # status
    subparsers.add_parser("status", help="Hiển thị Dashboard tiến độ toàn bộ 4 giai đoạn")

    # push
    push_p = subparsers.add_parser("push", help="Commit và push các thay đổi code lên GitHub")
    push_p.add_argument("-m", "--message", help="Commit message")

    # pack-vm
    subparsers.add_parser("pack-vm", help="Đóng gói pilot 200 script và script tự động cho VMware")

    # cleanup
    subparsers.add_parser("cleanup", help="Nén dữ liệu thô benign_raw để dọn dẹp ổ đĩa")

    # train
    subparsers.add_parser("train", help="Huấn luyện Logistic Regression tái lập Table 4")

    args = parser.parse_args()

    if args.subcommand == "interactive" or not args.subcommand:
        cmd_interactive()
    elif args.subcommand == "status":
        cmd_status()
    elif args.subcommand == "push":
        cmd_push(args.message)
    elif args.subcommand == "pack-vm":
        cmd_pack_vm()
    elif args.subcommand == "cleanup":
        cmd_cleanup()
    elif args.subcommand == "train":
        cmd_train()


if __name__ == "__main__":
    main()
