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
STAGING_DIR = os.path.join(NOTEBOOKS_DIR, ".kaggle_build")
RESULTS_DIR = os.path.join(BASE_DIR, "results")
KAGGLE_OUT_DIR = os.path.join(RESULTS_DIR, "kaggle")
METADATA_PATH = os.path.join(NOTEBOOKS_DIR, "kernel-metadata.json")
METADATA_EXAMPLE_PATH = os.path.join(NOTEBOOKS_DIR, "kernel-metadata.example.json")
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
CONFIG_EXAMPLE_PATH = os.path.join(BASE_DIR, "config.example.json")
SYNC_STATE_PATH = os.path.join(NOTEBOOKS_DIR, ".sync_state.json")


def _file_sha256(path: str) -> str:
    """Compute SHA-256 hex digest of a file if it exists."""
    if not path or not os.path.isfile(path):
        return ""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _find_active_features_csv(features_csv: str = None) -> str:
    """Locate active features.csv across explicit path, results/vm_pulled, and data/."""
    for cand in (
        features_csv,
        os.path.join(BASE_DIR, "results", "vm_pulled", "features.csv"),
        os.path.join(BASE_DIR, "data", "features.csv"),
    ):
        if cand and os.path.isfile(cand):
            return cand
    return ""


def _resolve_kaggle_username(cfg: dict = None, require: bool = False) -> str:
    """Return configured Kaggle username (never falling back to placeholder/hardcoded owner)."""
    cfg = load_config() if cfg is None else cfg
    user = str((cfg.get("kaggle") or {}).get("username", "") or "").strip()
    if user.startswith("YOUR_"):
        user = ""
    if require and not user:
        raise ValueError("Chưa cấu hình Kaggle username trong config.json. Hãy chạy 'python cli.py config' hoặc 'python manage_kaggle.py auth'.")
    return user


def load_config() -> dict:
    """Load configuration from config.json (seeded safely with config.example.json defaults)."""
    cfg = {}
    if os.path.exists(CONFIG_EXAMPLE_PATH):
        try:
            with open(CONFIG_EXAMPLE_PATH, "r", encoding="utf-8") as f:
                ex = json.load(f)
                if isinstance(ex, dict):
                    cfg.update(ex)
        except Exception:
            pass
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                saved = json.load(f)
                if isinstance(saved, dict):
                    for k, v in saved.items():
                        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                            cfg[k] = {**cfg[k], **v}
                        else:
                            cfg[k] = v
        except Exception:
            pass
    return cfg


def save_config(cfg: dict):
    """Save configuration to config.json."""
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)


def get_notebook_hash() -> str:
    """Tính mã băm SHA-256 của notebook, metadata và user Kaggle hiện tại để phát hiện thay đổi."""
    h = hashlib.sha256()
    nb_file = os.path.join(NOTEBOOKS_DIR, "kaggle_classifier.ipynb")
    if os.path.exists(nb_file):
        with open(nb_file, "rb") as f:
            h.update(f.read())
    if os.path.exists(METADATA_PATH):
        with open(METADATA_PATH, "rb") as f:
            h.update(f.read())
    h.update(_resolve_kaggle_username().encode("utf-8"))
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
    """Kiểm tra Notebook, metadata, hoặc features.csv có thay đổi so với lần push gần nhất không."""
    cur_hash = get_notebook_hash()
    state = get_sync_state()
    if cur_hash != state.get("last_pushed_hash"):
        return True
    feat_sha = _file_sha256(_find_active_features_csv())
    if feat_sha and state.get("last_features_sha256") and feat_sha != state.get("last_features_sha256"):
        return True
    return False


def check_and_auto_push(force: bool = False) -> bool:
    """Tự động kiểm tra thay đổi và chỉ push lên Kaggle nếu có sửa đổi mới (hoặc force=True)."""
    if is_notebook_changed() or force:
        console.print("[bold yellow]⚡ Phát hiện Notebook, Metadata hoặc dữ liệu có thay đổi mới! Đang tự động Push lên Kaggle...[/]")
        return push_notebook()
    else:
        console.print("[bold green]✔ Notebook trên Cloud đã đồng bộ mới nhất (không có thay đổi so với lần push trước).[/]")
        return True


def get_kernel_id() -> str:
    """Read kernel id from local gitignored kernel-metadata.json synced with config.json."""
    cfg = load_config()
    cfg_user = _resolve_kaggle_username(cfg, require=False)
    owner = cfg_user or "YOUR_KAGGLE_USERNAME"
    expected_id = f"{owner}/lightweight-classifier"
    expected_ds = f"{owner}/lightweight-features"

    os.makedirs(NOTEBOOKS_DIR, exist_ok=True)
    meta = {
        "id": expected_id,
        "title": "lightweight-classifier",
        "code_file": "kaggle_classifier.ipynb",
        "language": "python",
        "kernel_type": "notebook",
        "is_private": True,
        "enable_gpu": False,
        "enable_tpu": False,
        "enable_internet": True,
        "dataset_sources": [],
        "competition_sources": [],
        "kernel_sources": [],
        "model_sources": []
    }
    if os.path.exists(METADATA_EXAMPLE_PATH):
        try:
            with open(METADATA_EXAMPLE_PATH, "r", encoding="utf-8") as f:
                ex = json.load(f)
                if isinstance(ex, dict):
                    meta.update(ex)
        except Exception:
            pass

    if os.path.exists(METADATA_PATH):
        try:
            with open(METADATA_PATH, "r", encoding="utf-8") as f:
                loaded = json.load(f)
                if isinstance(loaded, dict):
                    meta.update(loaded)
        except Exception:
            pass

    meta["id"] = expected_id
    meta["title"] = "lightweight-classifier"
    cleaned_sources = []
    for ds in meta.get("dataset_sources") or []:
        ds_str = str(ds).strip()
        if not ds_str or ds_str.startswith("YOUR_"):
            continue
        if cfg_user and ds_str.endswith("/lightweight-features"):
            ds_str = expected_ds
        if ds_str not in cleaned_sources:
            cleaned_sources.append(ds_str)
    meta["dataset_sources"] = cleaned_sources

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
    user = _resolve_kaggle_username(cfg, require=False)
    key = str(cfg.get("kaggle", {}).get("key", "")).strip()
    if key.startswith("YOUR_"):
        key = ""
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
    username = (username or _resolve_kaggle_username(cfg, require=False)).strip()
    if not username or username.startswith("YOUR_"):
        raise ValueError("Username Kaggle không hợp lệ. Hãy truyền --username <ten_tai_khoan>.")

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


def preflight_kaggle(require_notebook: bool = True, features_csv: str = None) -> tuple:
    """
    Validate Kaggle CLI, credentials, API connectivity, notebook template, and features.csv rows
    before packaging or uploading to Kaggle. Returns (ok: bool, error_msg: str).
    """
    cfg = load_config()
    try:
        _resolve_kaggle_username(cfg, require=True)
    except ValueError as exc:
        msg = str(exc)
        console.print(f"[bold red]✘ Preflight Kaggle thất bại:[/] {msg}")
        return False, msg

    k_key = str((cfg.get("kaggle") or {}).get("key") or os.environ.get("KAGGLE_API_TOKEN") or os.environ.get("KAGGLE_KEY") or "").strip()
    if not k_key or k_key.startswith("YOUR_"):
        msg = "Thiếu Kaggle API Key (chạy 'config' hoặc thiết lập ~/.kaggle/kaggle.json)."
        console.print(f"[bold red]✘ Preflight Kaggle thất bại:[/] {msg}")
        return False, msg

    k_cmd = get_kaggle_cmd()
    if k_cmd == ["kaggle"] and not shutil.which("kaggle"):
        msg = "Không tìm thấy Kaggle CLI (`kaggle`). Hãy cài: pip install kaggle"
        console.print(f"[bold red]✘ Preflight Kaggle thất bại:[/] {msg}")
        return False, msg

    if require_notebook:
        nb_path = os.path.join(NOTEBOOKS_DIR, "kaggle_classifier.ipynb")
        if not os.path.isfile(nb_path):
            msg = f"Thiếu notebook nguồn: {nb_path}"
            console.print(f"[bold red]✘ Preflight Kaggle thất bại:[/] {msg}")
            return False, msg

    if features_csv is not None:
        if not os.path.isfile(features_csv):
            msg = f"Không tìm thấy features CSV: {features_csv}"
            console.print(f"[bold red]✘ Preflight Kaggle thất bại:[/] {msg}")
            return False, msg
        try:
            with open(features_csv, "r", encoding="utf-8", errors="ignore") as f:
                line_cnt = sum(1 for ln in f if ln.strip())
            if line_cnt <= 1:
                msg = f"File features CSV đang rỗng (chỉ có {line_cnt} dòng): {features_csv}"
                console.print(f"[bold red]✘ Preflight Kaggle thất bại:[/] {msg}")
                return False, msg
        except OSError as exc:
            msg = f"Không đọc được {features_csv}: {exc}"
            console.print(f"[bold red]✘ Preflight Kaggle thất bại:[/] {msg}")
            return False, msg

    env = get_kaggle_env(cfg)
    with console.status("[bold cyan]Preflight Kaggle: đang kiểm tra xác thực API & kết nối...", spinner="dots"):
        try:
            probe = subprocess.run(
                k_cmd + ["kernels", "list", "--mine", "--page-size", "1"],
                capture_output=True,
                text=True,
                env=env,
                timeout=15,
            )
        except Exception as exc:
            probe = subprocess.CompletedProcess(k_cmd, 1, "", str(exc))

    if probe.returncode != 0:
        err = (probe.stderr or probe.stdout or "Unknown Kaggle auth error").strip()
        console.print(Panel(
            f"[bold red]Không xác thực hoặc kết nối được Kaggle API![/]\n"
            f"  • Chi tiết: [red]{err[:240]}[/]\n"
            f"[dim]Kiểm tra lại username/key trong `config` hoặc kết nối mạng trước khi đẩy.[/]",
            title="[bold red]✘ Kaggle Preflight Failed[/]",
            border_style="red",
        ))
        return False, err

    console.print("[bold green]✔ Preflight Kaggle OK:[/] Tài khoản & API hoạt động bình thường.")
    return True, ""


def push_dataset(features_csv: str = None, slug: str = "lightweight-features", skip_preflight: bool = False) -> bool:
    """Upload features.csv to Kaggle Datasets and attach it to local kernel-metadata.json."""
    src_csv = _find_active_features_csv(features_csv)
    if not src_csv:
        console.print("[yellow]⚠ Không tìm thấy features.csv để đẩy lên Kaggle Dataset.[/]")
        return False
    if not skip_preflight:
        ok_pre, _ = preflight_kaggle(require_notebook=False, features_csv=src_csv)
        if not ok_pre:
            return False
    cfg = load_config()
    try:
        user = _resolve_kaggle_username(cfg, require=True)
    except ValueError as exc:
        console.print(f"[bold red]✘ {exc}[/]")
        return False
    env = get_kaggle_env(cfg)

    stage_dir = os.path.join(BASE_DIR, "data", "_kaggle_dataset")
    os.makedirs(stage_dir, exist_ok=True)
    shutil.copy2(src_csv, os.path.join(stage_dir, "features.csv"))
    manifest_src = os.path.join(os.path.dirname(src_csv), "manifest_clean.jsonl")
    if not os.path.exists(manifest_src):
        manifest_src = os.path.join(BASE_DIR, "data", "manifest_clean.jsonl")
    if os.path.exists(manifest_src):
        shutil.copy2(manifest_src, os.path.join(stage_dir, "manifest_clean.jsonl"))

    dataset_id = f"{user}/{slug}"
    meta = {
        "title": slug,
        "id": dataset_id,
        "licenses": [{"name": "CC0-1.0"}],
    }
    with open(os.path.join(stage_dir, "dataset-metadata.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)

    status_res = subprocess.run(
        get_kaggle_cmd() + ["datasets", "status", dataset_id],
        capture_output=True,
        text=True,
        env=env,
    )
    if status_res.returncode == 0:
        cmd = get_kaggle_cmd() + ["datasets", "version", "-p", stage_dir, "-m", f"Sync features ({time.strftime('%Y-%m-%d %H:%M')})"]
    else:
        cmd = get_kaggle_cmd() + ["datasets", "create", "-p", stage_dir]

    with console.status(f"[bold green]Đang đẩy {src_csv} lên Kaggle Dataset ({dataset_id})...", spinner="dots"):
        res = subprocess.run(cmd, capture_output=True, text=True, env=env)

    if res.returncode != 0:
        err = res.stderr.strip() or res.stdout.strip()
        console.print(f"[bold red]✘ Lỗi đẩy Dataset lên Kaggle:[/] {err}")
        return False

    get_kernel_id()
    if os.path.exists(METADATA_PATH):
        with open(METADATA_PATH, "r", encoding="utf-8") as f:
            kmeta = json.load(f)
        sources = [
            ds for ds in (kmeta.get("dataset_sources") or [])
            if isinstance(ds, str) and not ds.startswith("YOUR_")
        ]
        if dataset_id not in sources:
            sources.append(dataset_id)
        kmeta["dataset_sources"] = sources
        with open(METADATA_PATH, "w", encoding="utf-8") as f:
            json.dump(kmeta, f, indent=2)

    console.print(f"[bold green]✔ Đã đồng bộ Dataset [cyan]{dataset_id}[/] và gắn vào kernel-metadata.json cục bộ![/]")
    return True


def stage_kaggle_push_bundle(user: str = "") -> str:
    """Stage kernel-metadata.json & notebook into gitignored notebooks/.kaggle_build/."""
    os.makedirs(STAGING_DIR, exist_ok=True)
    dst_meta = os.path.join(STAGING_DIR, "kernel-metadata.json")
    dst_nb = os.path.join(STAGING_DIR, "kaggle_classifier.ipynb")
    if os.path.exists(METADATA_PATH):
        shutil.copy2(METADATA_PATH, dst_meta)
    src_nb = os.path.join(NOTEBOOKS_DIR, "kaggle_classifier.ipynb")
    if os.path.exists(src_nb):
        txt = open(src_nb, "r", encoding="utf-8").read()
        if user:
            txt = txt.replace("YOUR_KAGGLE_USERNAME/lightweight-features", f"{user}/lightweight-features")
        with open(dst_nb, "w", encoding="utf-8") as f:
            f.write(txt)
    return STAGING_DIR


def push_notebook(features_csv: str = None) -> bool:
    """Push notebook to Kaggle via isolated gitignored staging bundle (auto-syncing features CSV)."""
    cfg = load_config()
    active_csv = _find_active_features_csv(features_csv)
    ok_pre, _ = preflight_kaggle(require_notebook=True, features_csv=active_csv)
    if not ok_pre:
        return False
    user = _resolve_kaggle_username(cfg, require=True)

    if active_csv:
        if not push_dataset(features_csv=active_csv, skip_preflight=True):
            return False

    kernel_id = get_kernel_id()
    push_dir = stage_kaggle_push_bundle(user=user)
    kaggle_url = f"https://www.kaggle.com/code/{kernel_id}"

    console.print(Panel(
        f"[bold cyan]Đang đẩy Notebook lên Kaggle Cloud...[/]\n"
        f"Target Kernel : [bold yellow]{kernel_id}[/]\n"
        f"Thư mục đẩy   : [cyan]{push_dir}[/] [dim](đã cách ly khỏi Git)[/]\n"
        f"Đường dẫn Web : [bold cyan link={kaggle_url}]{kaggle_url}[/]",
        title="[bold cyan]Kaggle Kernels Push[/]",
        border_style="cyan"
    ))

    with console.status("[bold green]Đang tải mã nguồn và metadata lên Kaggle...", spinner="dots"):
        res = subprocess.run(
            get_kaggle_cmd() + ["kernels", "push", "-p", push_dir],
            capture_output=True,
            text=True,
            env=get_kaggle_env(cfg)
        )

    if res.returncode == 0:
        cur_hash = get_notebook_hash()
        save_sync_state({
            "last_pushed_hash": cur_hash,
            "last_pushed_time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "last_features_sha256": _file_sha256(active_csv),
            "kernel_id": kernel_id,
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

    env = get_kaggle_env(cfg)
    max_attempts = 3
    res = None
    err = ""
    for attempt in range(1, max_attempts + 1):
        spinner_msg = (
            f"[bold green]Đang gọi Kaggle API để lấy kết quả output (lần {attempt}/{max_attempts})..."
            if attempt > 1 else
            "[bold green]Đang gọi Kaggle API để lấy kết quả output..."
        )
        with console.status(spinner_msg, spinner="arrow3"):
            try:
                res = subprocess.run(
                    get_kaggle_cmd() + ["kernels", "output", kernel_id, "-p", target_dir, "--force"],
                    capture_output=True,
                    text=True,
                    env=env,
                    timeout=60,
                )
            except subprocess.TimeoutExpired:
                res = None
                err = "Quá thời gian kết nối tới Kaggle (timeout 60s)."
                if attempt < max_attempts:
                    console.print(f"[yellow]⚠ Lần {attempt} bị timeout, đang thử lại sau 2 giây...[/]")
                    time.sleep(2)
                continue

        if res.returncode == 0:
            break

        err = res.stderr.strip() or res.stdout.strip() or f"Mã thoát {res.returncode}"
        is_transient = any(k in err.lower() for k in ("timed out", "timeout", "connection", "max retries"))
        if is_transient and attempt < max_attempts:
            console.print(f"[yellow]⚠ Lỗi mạng tạm thời (lần {attempt}/{max_attempts}), đang thử lại sau 2 giây...[/]")
            time.sleep(2)
            continue
        break

    if res is None or res.returncode != 0:
        console.print(f"[bold red]✘ Lỗi khi tải kết quả:[/] {err}")
        if "403" in err or "404" in err or "forbidden" in err.lower():
            console.print(Panel(
                "[bold yellow]GỢI Ý KHẮC PHỤC:[/]\n"
                f"1. Mở link Web Kaggle: [cyan link=https://www.kaggle.com/code/{kernel_id}]https://www.kaggle.com/code/{kernel_id}[/]\n"
                "2. Kiểm tra xem notebook đã được chạy xong chưa (Trạng thái Complete).\n"
                "3. Nếu chưa chạy, bấm nút [bold green]Run All[/] trên thanh công cụ web.\n"
                "4. Sau khi chạy xong trên web, hãy quay lại đây và chọn lại [bold cyan]3 (pull)[/] để tải file!",
                border_style="yellow"
            ))
        elif any(k in err.lower() for k in ("timed out", "timeout", "connection", "max retries")):
            console.print(Panel(
                "[bold yellow]GỢI Ý KHẮC PHỤC LỖI MẠNG (TIMEOUT):[/]\n"
                "• Kết nối tới [cyan]www.kaggle.com[/] / [cyan]www.kaggleusercontent.com[/] đang bị nghẽn hoặc chặn.\n"
                "• Hãy thử chạy lại [bold cyan]3 (pull)[/] sau vài giây, đổi DNS (1.1.1.1 / 8.8.8.8), hoặc bật/tắt VPN.\n"
                f"• Hoặc tải thủ công từ tab Output tại: [cyan link=https://www.kaggle.com/code/{kernel_id}]https://www.kaggle.com/code/{kernel_id}[/]",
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

    # Sao chép file kết quả quan trọng sang results/evaluation/ (cấu trúc 5 nhánh thống nhất)
    eval_dir = os.path.join(RESULTS_DIR, "evaluation")
    os.makedirs(eval_dir, exist_ok=True)
    t4_src = os.path.join(target_dir, "table4_results.json")
    if os.path.exists(t4_src):
        shutil.copy2(t4_src, os.path.join(eval_dir, "table4_results.json"))
        try:
            with open(t4_src, "r", encoding="utf-8") as f:
                res_data = json.load(f)
            log_path = os.path.join(target_dir, f"{kernel_id.split('/')[-1]}.log")
            ds_note = ""
            if os.path.exists(log_path):
                try:
                    log_txt = open(log_path, "r", encoding="utf-8", errors="replace").read()
                    import re as _re
                    m_fm = _re.search(r"Feature matrix:\s*\((\d+),\s*(\d+)\)", log_txt)
                    m_rp = _re.search(r"Unique Repositories for GroupKFold:\s*(\d+)", log_txt)
                    if m_fm:
                        ds_note = f" ({int(m_fm.group(1)):,} mẫu × {m_fm.group(2)} features"
                        ds_note += f", {m_rp.group(1)} nhóm)" if m_rp else ")"
                except Exception:
                    pass
            try:
                import pandas as pd
                rows = []
                for m_name, m_metrics in res_data.items():
                    if isinstance(m_metrics, dict):
                        for mk, mv in m_metrics.items():
                            rows.append({"Model": m_name, "Metric": mk, "Value": mv})
                if rows:
                    pd.DataFrame(rows).to_csv(os.path.join(eval_dir, "table4_results.csv"), index=False)
            except Exception:
                pass
            t_tbl = Table(title=f"[bold green]Bảng Table 4 (Phân loại Subtree - Kaggle){ds_note}[/]", box=box.ROUNDED)
            t_tbl.add_column("Mô hình / Nhóm đánh giá", style="bold cyan")
            t_tbl.add_column("TPR (Recall)", justify="right", style="bold green")
            t_tbl.add_column("FPR", justify="right", style="bold yellow")
            t_tbl.add_column("Precision", justify="right")
            t_tbl.add_column("F1-Score", justify="right", style="bold white")
            t_tbl.add_column("Accuracy", justify="right")

            for m_name, m_metrics in res_data.items():
                if isinstance(m_metrics, dict):
                    tpr_v = m_metrics.get("TPR (Recall)", m_metrics.get("Recall", 0))
                    fpr_v = m_metrics.get("FPR")
                    fpr_s = f"{fpr_v*100:.2f}%" if isinstance(fpr_v, (int, float)) else "—"
                    t_tbl.add_row(
                        m_name,
                        f"{tpr_v*100:.2f}%",
                        fpr_s,
                        f"{m_metrics.get('Precision', 0)*100:.2f}%",
                        f"{m_metrics.get('F1-Score', 0)*100:.2f}%",
                        f"{m_metrics.get('Accuracy', 0)*100:.2f}%"
                    )
            console.print(t_tbl)
        except Exception:
            pass

    weights_src = os.path.join(target_dir, "lr_weights.json")
    if os.path.exists(weights_src):
        shutil.copy2(weights_src, os.path.join(eval_dir, "lr_weights.json"))
        console.print("[bold green]✔ Đã đồng bộ trọng số mô hình [white]lr_weights.json[/white] vào results/evaluation/![/]")

    # Ghi nhận dấu vết dữ liệu Stage 3 vào results/evaluation/run_meta.json để status/report nhận diện thay đổi cấu hình/data
    active_csv = _find_active_features_csv()
    meta_path = os.path.join(eval_dir, "run_meta.json")
    eval_meta = {}
    if os.path.exists(meta_path):
        try:
            with open(meta_path, "r", encoding="utf-8") as mf:
                loaded_m = json.load(mf)
                if isinstance(loaded_m, dict):
                    eval_meta = loaded_m
        except Exception:
            pass
    raw_ds = dict(cfg.get("dataset") or {})
    canonical_ds = {
        "max_repos": raw_ds.get("max_repos", 500),
        "min_stars": raw_ds.get("min_stars", 10),
        "seed": raw_ds.get("seed", 42),
        "pilot_size": raw_ds.get("pilot_size", 200),
        "train_balance": float(raw_ds.get("train_balance", 4.0)),
        "test_balance": float(raw_ds.get("test_balance", 1.0)),
        "group_by": raw_ds.get("group_by", "repo"),
    }
    eval_meta.update({
        "stage3_source": "kaggle",
        "kaggle_kernel_id": kernel_id,
        "features_sha256": _file_sha256(active_csv),
        "table4_sha256": _file_sha256(os.path.join(eval_dir, "table4_results.json")),
        "dataset_config": canonical_ds,
        "stage3_updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    })
    try:
        with open(meta_path, "w", encoding="utf-8") as mf:
            json.dump(eval_meta, mf, indent=2, ensure_ascii=False)
    except Exception:
        pass

    # Cây cấu trúc đồ họa kết quả (Results Artifacts Tree with Timestamps & Sizes)
    from rich.tree import Tree
    now_str = time.strftime("%Y-%m-%d %H:%M:%S")
    root_tree = Tree(f"[bold cyan]📁 {RESULTS_DIR}[/] [dim]• Thu hoạch lúc: {now_str}[/]")

    if os.path.exists(t4_src):
        sz = os.path.getsize(t4_src)
        root_tree.add(f"[bold green]📊 table4_results.json[/] [dim magenta]({sz:,} B)[/] ➔ [white]Bảng đánh giá mô hình phân loại (Table 4 CCS '19)[/]")

    if os.path.exists(weights_src):
        sz = os.path.getsize(weights_src)
        n_w = "?"
        try:
            with open(weights_src, "r", encoding="utf-8") as wf:
                w_data = json.load(wf)
            n_w = len(w_data.get("coefficients", {}))
        except Exception:
            pass
        root_tree.add(f"[bold yellow]⚖️ lr_weights.json[/] [dim magenta]({sz:,} B)[/] ➔ [white]{n_w} hệ số trọng số phân lớp Logistic Regression[/]")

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
    auth_parser.add_argument("--username", default="", help="Tên đăng nhập Kaggle")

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
