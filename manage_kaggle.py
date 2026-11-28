#!/usr/bin/env python3
"""
manage_kaggle.py: Professional Kaggle Automation Bridge for Light-Weight (CCS '19).
Features:
  - Secure credential configuration (syncs config.json and writes ~/.kaggle/kaggle.json)
  - Rich colored terminal UI matching Next-Gen and Light-Weight design standards
  - Real progress reporting without artificial delays
  - Pushes notebook and metadata to Kaggle (luhngfuc/lightweight-classifier)
  - Live watcher that monitors kernel execution state on Kaggle
  - Pulls output artifacts directly into results/ or results/kaggle/ and auto-unzips
"""
import os
import sys
import json
import time
import zipfile
import shutil
import hashlib
import subprocess
import argparse

try:
    from rich.console import Console
    from rich.panel import Panel
    from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TimeRemainingColumn
    from rich.table import Table
    from rich.prompt import Prompt, Confirm
    from rich import box
except ImportError:
    subprocess.run([sys.executable, "-m", "pip", "install", "rich", "kaggle", "six", "tqdm"], check=True)
    from rich.console import Console
    from rich.panel import Panel
    from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TimeRemainingColumn
    from rich.table import Table
    from rich.prompt import Prompt, Confirm
    from rich import box

console = Console()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
NOTEBOOKS_DIR = os.path.join(BASE_DIR, "notebooks")
RESULTS_DIR = os.path.join(BASE_DIR, "results")
KAGGLE_OUT_DIR = os.path.join(RESULTS_DIR, "kaggle")
METADATA_PATH = os.path.join(NOTEBOOKS_DIR, "kernel-metadata.json")
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
SYNC_STATE_PATH = os.path.join(NOTEBOOKS_DIR, ".sync_state.json")


def load_config() -> dict:
    """Load configuration from config.json."""
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_config(cfg: dict):
    """Save configuration to config.json."""
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)


def get_notebook_hash() -> str:
    """Tính mã băm SHA-256 của notebook và metadata để phát hiện thay đổi."""
    h = hashlib.sha256()
    nb_file = os.path.join(NOTEBOOKS_DIR, "kaggle_classifier.ipynb")
    if os.path.exists(nb_file):
        with open(nb_file, "rb") as f:
            h.update(f.read())
    if os.path.exists(METADATA_PATH):
        with open(METADATA_PATH, "rb") as f:
            h.update(f.read())
    return h.hexdigest()


def get_sync_state() -> dict:
    """Đọc trạng thái đồng bộ gần nhất từ .sync_state.json."""
    if os.path.exists(SYNC_STATE_PATH):
        try:
            with open(SYNC_STATE_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_sync_state(state: dict):
    """Lưu lại trạng thái đồng bộ sau khi push thành công."""
    try:
        with open(SYNC_STATE_PATH, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)
    except Exception:
        pass


def is_notebook_changed() -> bool:
    """Kiểm tra xem Notebook hoặc metadata có bị chỉnh sửa so với lần push gần nhất không."""
    cur_hash = get_notebook_hash()
    state = get_sync_state()
    return cur_hash != state.get("last_pushed_hash")


def check_and_auto_push(force: bool = False) -> bool:
    """Tự động kiểm tra thay đổi và chỉ push lên Kaggle nếu có sửa đổi mới (hoặc force=True)."""
    if is_notebook_changed() or force:
        console.print("[bold yellow]⚡ Phát hiện Notebook hoặc Metadata có thay đổi mới! Đang tự động Push lên Kaggle...[/]")
        return push_notebook()
    else:
        console.print("[bold green]✔ Notebook trên Cloud đã đồng bộ mới nhất (không có thay đổi so với lần push trước).[/]")
        return True


def get_kernel_id() -> str:
    """Read kernel id from kernel-metadata.json, dynamically synchronized with config.json."""
    cfg = load_config()
    cfg_user = cfg.get("kaggle", {}).get("username", "luhngfuc").strip() or "luhngfuc"
    expected_id = f"{cfg_user}/lightweight-classifier"

    os.makedirs(NOTEBOOKS_DIR, exist_ok=True)
    meta = {
        "id": expected_id,
        "title": "lightweight-classifier",
        "code_file": "kaggle_classifier.ipynb",
        "language": "python",
        "kernel_type": "notebook",
        "is_private": True,
        "enable_gpu": True,
        "enable_tpu": False,
        "enable_internet": True,
        "dataset_sources": [],
        "competition_sources": [],
        "kernel_sources": [],
        "model_sources": []
    }

    if os.path.exists(METADATA_PATH):
        try:
            with open(METADATA_PATH, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            loaded["id"] = expected_id
            loaded["title"] = "lightweight-classifier"
            meta.update(loaded)
        except Exception:
            pass

    meta["id"] = expected_id
    try:
        with open(METADATA_PATH, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2)
    except Exception:
        pass

    return expected_id


def get_kaggle_cmd() -> list:
    """Return command list to invoke Kaggle CLI reliably on Windows."""
    k = shutil.which("kaggle")
    if k:
        return [k]
    scripts_k = os.path.join(os.path.dirname(sys.executable), "Scripts", "kaggle.exe")
    if os.path.exists(scripts_k):
        return [scripts_k]
    exe_k = os.path.join(os.path.dirname(sys.executable), "kaggle.exe")
    if os.path.exists(exe_k):
        return [exe_k]
    try:
        r = subprocess.run([sys.executable, "-m", "kaggle", "-v"], capture_output=True, text=True)
        if r.returncode == 0:
            return [sys.executable, "-m", "kaggle"]
    except Exception:
        pass
    return ["kaggle"]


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
            try:
                os.chmod(k_file, 0o600)
            except Exception:
                pass
            token_file = os.path.join(k_dir, "access_token")
            with open(token_file, "w", encoding="utf-8") as f:
                f.write(key)
        except Exception:
            pass
    return env


def setup_auth(key: str, username: str = None):
    """Write ~/.kaggle/kaggle.json and synchronize config.json."""
    cfg = load_config()
    username = username or cfg.get("kaggle", {}).get("username", "luhngfuc")

    if "kaggle" not in cfg:
        cfg["kaggle"] = {}
    cfg["kaggle"]["username"] = username
    cfg["kaggle"]["key"] = key.strip()
    save_config(cfg)
    get_kaggle_env(cfg)
    get_kernel_id()

    console.print(Panel(
        f"[bold green]✔ Cấu hình xác thực Kaggle thành công![/]\n"
        f"Tài khoản: [cyan]{username}[/]\n"
        f"API Token: [magenta]Đã được bảo vệ an toàn (chmod 0600 & config.json)[/]",
        title="[bold green]Xác thực Kaggle[/]",
        border_style="green"
    ))


def push_notebook() -> bool:
    """Push notebook to Kaggle via Kaggle CLI."""
    kernel_id = get_kernel_id()
    cfg = load_config()
    user = cfg.get("kaggle", {}).get("username", "luhngfuc")
    kaggle_url = f"https://www.kaggle.com/code/{kernel_id}"

    console.print(Panel(
        f"[bold cyan]Đang đẩy Notebook lên Kaggle Cloud...[/]\n"
        f"Target Kernel : [bold yellow]{kernel_id}[/]\n"
        f"Thư mục nguồn : [cyan]{NOTEBOOKS_DIR}[/]\n"
        f"Đường dẫn Web : [bold cyan link={kaggle_url}]{kaggle_url}[/]",
        title="[bold cyan]Kaggle Kernels Push[/]",
        border_style="cyan"
    ))

    with console.status("[bold green]Đang tải mã nguồn và metadata lên Kaggle...", spinner="dots"):
        res = subprocess.run(
            get_kaggle_cmd() + ["kernels", "push", "-p", NOTEBOOKS_DIR],
            capture_output=True,
            text=True,
            env=get_kaggle_env(cfg)
        )

    if res.returncode == 0:
        cur_hash = get_notebook_hash()
        save_sync_state({
            "last_pushed_hash": cur_hash,
            "last_pushed_time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "kernel_id": kernel_id
        })
        console.print(f"[bold green]✔ Notebook đã được đẩy lên Kaggle thành công![/]")
        if res.stdout.strip():
            console.print(f"[dim]{res.stdout.strip()}[/]")
        
        # In hướng dẫn khởi động bằng tay trên Kaggle
        show_manual_run_guide(kernel_id)
        return True
    else:
        err = res.stderr.strip() or res.stdout.strip() or f"Thoát với mã {res.returncode}"
        console.print(f"[bold red]✘ Lỗi khi đẩy lên Kaggle:[/] {err}", style="red")
        return False


def show_manual_run_guide(kernel_id: str = None):
    """Hiển thị hướng dẫn khởi động chạy bằng tay trên Web Kaggle (tương tự Next-Gen)."""
    kernel_id = kernel_id or get_kernel_id()
    kaggle_url = f"https://www.kaggle.com/code/{kernel_id}"
    guide_text = (
        f"[bold green]BƯỚC 1:[/] Mở notebook trên trình duyệt:\n"
        f"         [bold cyan link={kaggle_url}]{kaggle_url}[/]\n\n"
        f"[bold green]BƯỚC 2:[/] Kiểm tra cấu hình môi trường bên cột phải:\n"
        f"         • [white]Accelerator:[/] [bold yellow]GPU T4 x2[/] (hoặc CPU nếu chỉ train Logistic Regression)\n"
        f"         • [white]Internet:[/] [bold green]On[/]\n\n"
        f"[bold green]BƯỚC 3:[/] [bold yellow]KHỞI ĐỘNG CHẠY BẰNG TAY (MANUAL START):[/]\n"
        f"         • Nhấp nút [bold white on #1565c0] Run All [/] trên thanh công cụ của Notebook\n"
        f"         • HOẶC nhấp [bold white on #2e7d32] Save Version [/] ➔ chọn [bold white]Save & Run All (Commit)[/]\n\n"
        f"[bold green]BƯỚC 4:[/] Sau khi Kaggle chạy xong (trạng thái Complete):\n"
        f"         • Quay lại terminal và chạy lệnh [bold yellow]python manage_kaggle.py pull[/]\n"
        f"         • Hệ thống sẽ tự động kéo file kết quả [italic]table4_results.json[/italic] & [italic]lr_weights.json[/italic] về máy!"
    )
    console.print(Panel(guide_text, title="[bold cyan]HƯỚNG DẪN THỰC THI TRÊN KAGGLE (QUY TRÌNH CHUẨN)[/]", box=box.ROUNDED, border_style="cyan"))


def watch_kernel(kernel_id: str = None, poll_interval: int = 15):
    """Monitor live kernel execution status on Kaggle until complete or error."""
    kernel_id = kernel_id or get_kernel_id()
    cfg = load_config()
    console.print(f"\n[bold yellow]Đang theo dõi tiến độ thực thi Kernel:[/] [cyan]{kernel_id}[/]")

    start_time = time.time()
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        TimeRemainingColumn(),
        console=console
    ) as progress:
        task = progress.add_task("[yellow]Đang truy vấn trạng thái Kaggle...", total=None)

        while True:
            res = subprocess.run(
                get_kaggle_cmd() + ["kernels", "status", kernel_id],
                capture_output=True,
                text=True,
                env=get_kaggle_env(cfg)
            )
            status_text = res.stdout.strip() if res.returncode == 0 else (res.stderr.strip() or res.stdout.strip() or "unknown")

            elapsed = round(time.time() - start_time)
            mins, secs = divmod(elapsed, 60)
            time_str = f"{mins}m {secs}s"

            progress.update(task, description=f"[bold cyan]Trạng thái:[/] [yellow]{status_text}[/] | Thời gian chạy: [green]{time_str}[/]")

            if res.returncode != 0 and ("403" in status_text or "404" in status_text):
                progress.update(task, description="[bold yellow]Chưa tìm thấy Kernel trên Kaggle[/]")
                console.print(f"\n[bold yellow]⚠ Chưa tìm thấy Kernel '{kernel_id}' trên Kaggle![/]")
                console.print("[dim]Hãy chọn 1 (push) để tải notebook lên tài khoản Kaggle của bạn trước khi theo dõi.[/]")
                return False

            if "complete" in status_text.lower():
                progress.update(task, description="[bold green]✔ Kaggle đã chạy hoàn tất (Complete)![/]")
                console.print(f"\n[bold green]✔ Kernel kết thúc thành công sau {time_str}![/] Bạn có thể tải kết quả ngay.")
                return True
            elif "error" in status_text.lower() or "cancel" in status_text.lower():
                progress.update(task, description=f"[bold red]✘ Thất bại: {status_text}[/]")
                console.print(f"\n[bold red]✘ Quá trình chạy trên Kaggle kết thúc với trạng thái: {status_text}[/]")
                return False

            time.sleep(poll_interval)


def pull_results(kernel_id: str = None, destination: str = None) -> bool:
    """Download output artifacts from Kaggle and extract into destination directory."""
    kernel_id = kernel_id or get_kernel_id()
    cfg = load_config()
    target_dir = destination or KAGGLE_OUT_DIR
    os.makedirs(target_dir, exist_ok=True)

    console.print(Panel(
        f"[bold cyan]Đang tải toàn bộ dữ liệu kết quả (Artifacts) từ Kaggle về...[/]\n"
        f"Nguồn Kernel : [yellow]{kernel_id}[/]\n"
        f"Thư mục đích : [cyan]{target_dir}[/]",
        title="[bold cyan]Kéo Dữ Liệu Kaggle (Pull Results)[/]",
        border_style="cyan"
    ))

    with console.status("[bold green]Đang gọi Kaggle API để lấy kết quả output...", spinner="arrow3"):
        res = subprocess.run(
            get_kaggle_cmd() + ["kernels", "output", kernel_id, "-p", target_dir],
            capture_output=True,
            text=True,
            env=get_kaggle_env(cfg)
        )

    if res.returncode != 0:
        err = res.stderr.strip() or res.stdout.strip() or f"Mã thoát {res.returncode}"
        console.print(f"[bold red]✘ Lỗi khi tải kết quả:[/] {err}")
        if "403" in err or "404" in err or "forbidden" in err.lower():
            console.print(Panel(
                "[bold yellow]GỢI Ý KHẮC PHỤC:[/]\n"
                f"1. Mở link Web Kaggle: [cyan link=https://www.kaggle.com/code/{kernel_id}]https://www.kaggle.com/code/{kernel_id}[/]\n"
                "2. Kiểm tra xem notebook đã được chạy xong chưa (Trạng thái Complete).\n"
                "3. Nếu chưa chạy, bấm nút [bold green]Run All[/] trên thanh công cụ web.\n"
                "4. Sau khi chạy xong trên web, hãy quay lại đây và chọn lại [bold cyan]4 (pull)[/] để tải file!",
                border_style="yellow"
            ))
        return False

    if res.stdout.strip():
        console.print(f"[dim]{res.stdout.strip()}[/]")

    # Tự động giải nén các file zip nếu có
    zip_files = [f for f in os.listdir(target_dir) if f.endswith(".zip")]
    for zf in zip_files:
        zip_path = os.path.join(target_dir, zf)
        try:
            with zipfile.ZipFile(zip_path, 'r') as z:
                members = z.namelist()
                with Progress(
                    TextColumn("[progress.description]{task.description}"),
                    BarColumn(),
                    TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
                    console=console
                ) as progress:
                    extract_task = progress.add_task(f"[cyan]Giải nén {zf}...", total=len(members))
                    for member in members:
                        z.extract(member, target_dir)
                        progress.advance(extract_task)
            console.print(f"[bold green]✔ Đã giải nén xong:[/] [white]{zf}[/]")
        except Exception as e:
            console.print(f"[yellow]Không thể giải nén {zf}: {e}[/]")

    # Sao chép file kết quả quan trọng sang results/ và data/ nếu có
    t4_src = os.path.join(target_dir, "table4_results.json")
    if os.path.exists(t4_src):
        shutil.copy2(t4_src, os.path.join(RESULTS_DIR, "table4_results.json"))
        try:
            with open(t4_src, "r", encoding="utf-8") as f:
                res_data = json.load(f)
            t_tbl = Table(title="[bold green]Kết quả Huấn luyện từ Kaggle (Table 4)[/]", box=box.ROUNDED)
            t_tbl.add_column("Mô hình / Nhóm đánh giá", style="bold cyan")
            t_tbl.add_column("Precision", justify="right")
            t_tbl.add_column("Recall", justify="right")
            t_tbl.add_column("F1-Score", justify="right", style="bold green")
            t_tbl.add_column("Accuracy", justify="right")

            for m_name, m_metrics in res_data.items():
                if isinstance(m_metrics, dict):
                    t_tbl.add_row(
                        m_name,
                        f"{m_metrics.get('Precision', 0)*100:.2f}%",
                        f"{m_metrics.get('Recall', 0)*100:.2f}%",
                        f"{m_metrics.get('F1-Score', 0)*100:.2f}%",
                        f"{m_metrics.get('Accuracy', 0)*100:.2f}%"
                    )
            console.print(t_tbl)
        except Exception:
            pass

    weights_src = os.path.join(target_dir, "lr_weights.json")
    if os.path.exists(weights_src):
        shutil.copy2(weights_src, os.path.join(RESULTS_DIR, "lr_weights.json"))
        console.print("[bold green]✔ Đã đồng bộ trọng số mô hình [white]lr_weights.json[/white] vào results/![/]")

    # Cây cấu trúc đồ họa kết quả (Results Artifacts Tree with Timestamps & Sizes)
    from rich.tree import Tree
    now_str = time.strftime("%Y-%m-%d %H:%M:%S")
    root_tree = Tree(f"[bold cyan]📁 {RESULTS_DIR}[/] [dim]• Thu hoạch lúc: {now_str}[/]")

    if os.path.exists(t4_src):
        sz = os.path.getsize(t4_src)
        root_tree.add(f"[bold green]📊 table4_results.json[/] [dim magenta]({sz:,} B)[/] ➔ [white]Bảng đánh giá mô hình phân loại (Table 4 CCS '19)[/]")

    if os.path.exists(weights_src):
        sz = os.path.getsize(weights_src)
        root_tree.add(f"[bold yellow]⚖️ lr_weights.json[/] [dim magenta]({sz:,} B)[/] ➔ [white]76 hệ số trọng số phân lớp Logistic Regression[/]")

    kg_branch = root_tree.add(f"[bold cyan]☁️ kaggle/[/] [dim]• Thư mục lưu trữ artifact gốc từ Cloud ({target_dir})[/]")
    if os.path.exists(target_dir):
        for item in sorted(os.listdir(target_dir)):
            ipath = os.path.join(target_dir, item)
            if os.path.isfile(ipath):
                isz = os.path.getsize(ipath)
                isz_str = f"{isz/1024:.1f} KB" if isz > 1024 else f"{isz} B"
                mtime = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(ipath)))
                kg_branch.add(f"[white]{item}[/] [dim]({isz_str})[/] [cyan]📅 {mtime}[/]")

    console.print(Panel(root_tree, title="[bold green]CẤU TRÚC KẾT QUẢ THU HOẠCH TỪ KAGGLE (RESULTS TREE)[/]", box=box.ROUNDED, border_style="green"))

    console.print(Panel(
        f"[bold green]✔ ĐÃ LẤY KẾT QUẢ TỪ KAGGLE VỀ MÁY THÀNH CÔNG![/]\n"
        f"Thời gian      : [bold white]{now_str}[/]\n"
        f"Thư mục lưu trữ: [cyan]{target_dir}[/]\n"
        f"Bước tiếp theo : Chạy [bold yellow]python cli.py detect[/bold yellow] để đo đạc Table 5 & Table 6.",
        border_style="green"
    ))
    return True


def run_all_workflow(kernel_id: str = None, destination: str = None) -> bool:
    """Quy trình phối hợp Kaggle Cloud trọn gói (Phong cách Next-Gen):
    1. Tự động kiểm tra thay đổi: Nếu notebook thay đổi thì tự động đẩy lên Kaggle.
    2. Hiện link Web và hướng dẫn bấm 'Run All'.
    3. Dừng lại chờ người dùng chạy trên web xong.
    4. Nhấn Enter để tự động kéo (pull) kết quả về máy thật."""
    kernel_id = kernel_id or get_kernel_id()
    if is_notebook_changed():
        console.print("[bold yellow]⚡ Phát hiện Notebook hoặc Metadata có thay đổi mới! Đang tự động Push lên Cloud...[/]")
        if not push_notebook():
            return False
    else:
        console.print("[bold green]✔ Notebook trên Cloud đã đồng bộ mới nhất (không có thay đổi so với lần push trước).[/]")

    kaggle_url = f"https://www.kaggle.com/code/{kernel_id}"
    console.print(Panel(
        f"[bold yellow]QUY TRÌNH TIẾP THEO (PHONG CÁCH NEXT-GEN):[/]\n"
        f"1. Mở notebook trên trình duyệt: [bold cyan link={kaggle_url}]{kaggle_url}[/]\n"
        f"2. Bấm nút [bold white on #1565c0] Run All [/] (hoặc [bold white on #2e7d32] Save Version [/] ➔ [bold white]Save & Run All[/]).\n"
        f"3. Đợi trên Web Kaggle báo chạy xong (trạng thái [bold green]Complete[/] - chỉ khoảng 5-15 giây trên CPU).\n"
        f"4. Sau khi trên Web đã chạy xong, hãy quay lại đây và nhấn [bold green]Enter[/] để kéo kết quả về!",
        title="[bold green]Chờ Khởi Động Bằng Tay Trên Web Kaggle[/]",
        border_style="green"
    ))

    action = Prompt.ask("\nNhấn [bold green]Enter[/] (hoặc gõ 'pull') khi Kaggle chạy xong để tải kết quả ([dim]'skip' để bỏ qua[/])", default="pull").strip().lower()
    if action not in ["skip", "s", "no", "n", "exit", "q"]:
        return pull_results(kernel_id=kernel_id, destination=destination)
    else:
        console.print("[dim]Đã bỏ qua bước kéo kết quả. Bạn có thể chọn '4 hoặc pull' bất kỳ lúc nào để tải về.[/]")
        return True


def main():
    parser = argparse.ArgumentParser(description="Light-Weight Kaggle Automation Manager")
    subparsers = parser.add_subparsers(dest="action")

    # auth
    auth_parser = subparsers.add_parser("auth", help="Cấu hình Kaggle API Token")
    auth_parser.add_argument("--key", required=True, help="Kaggle API Key/Token")
    auth_parser.add_argument("--username", default="luhngfuc", help="Tên đăng nhập Kaggle")

    # push
    subparsers.add_parser("push", help="Đẩy Notebook và metadata lên Kaggle")

    # guide
    subparsers.add_parser("guide", help="Hiện hướng dẫn khởi động chạy bằng tay trên Kaggle Web")

    # watch
    subparsers.add_parser("watch", help="Theo dõi trạng thái tiến độ Kernel trên Kaggle")

    # pull
    pull_parser = subparsers.add_parser("pull", help="Tải và giải nén toàn bộ kết quả output từ Kaggle")
    pull_parser.add_argument("--dest", default=None, help="Thư mục lưu file tải về")

    # run_all
    subparsers.add_parser("run_all", help="Đẩy notebook, chờ bạn bấm Run All trên web rồi nhấn Enter để tải kết quả")

    args = parser.parse_args()

    if args.action == "auth":
        setup_auth(args.key, args.username)
    elif args.action == "push":
        push_notebook()
    elif args.action == "guide":
        show_manual_run_guide()
    elif args.action == "watch":
        watch_kernel()
    elif args.action == "pull":
        pull_results(destination=args.dest)
    elif args.action == "run_all":
        run_all_workflow(destination=args.dest)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
