"""Dynamic Host Data Profile renderer for Light-Weight (Track A Splits, S1-S4, Track B, VMware & Results)."""
from __future__ import annotations

import csv
import json
import os
import statistics
import time
import zipfile
from collections import Counter
from typing import Any, Optional

from rich import box
from rich.markup import escape as _esc
from rich.panel import Panel
from rich.table import Table


def _fmt_size(num_bytes: int) -> str:
    if num_bytes >= 1024 * 1024:
        return f"{num_bytes / (1024 * 1024):.2f} MB"
    if num_bytes >= 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes} B"


def _fmt_ratio(mal: int, ben: int) -> str:
    if mal == 0 and ben == 0:
        return "-"
    if ben == 0:
        return f"{mal}:0 (100% M)"
    total = mal + ben
    return f"{mal / total:.1%} M ({mal}/{ben})"


def _read_jsonl(path: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with open(path, "r", encoding="utf-8", errors="ignore") as stream:
        for line in stream:
            s = line.strip()
            if not s:
                continue
            try:
                obj = json.loads(s)
            except Exception:
                continue
            if isinstance(obj, dict):
                records.append(obj)
    return records


def _repo_key(rec: dict[str, Any]) -> str:
    raw = str(rec.get("repo") or "unknown").strip()
    if "/" in raw and rec.get("category") == "malicious":
        parts = raw.split("/")
        return f"{parts[0]}/{parts[1]}"
    return raw or "unknown"


def _summarize_csv_features(path: str) -> dict[str, Any]:
    """Summarize features.csv dynamically without assuming fixed metadata column count."""
    with open(path, "r", encoding="utf-8-sig", errors="ignore", newline="") as stream:
        reader = csv.reader(stream)
        header = [c.lstrip("\ufeff").strip() for c in next(reader, [])]
        if not header:
            return {"rows": 0, "n_features": 0, "labels": Counter(), "repos": 0}
        feat_indices = [i for i, col in enumerate(header) if col.startswith("f_")]
        n_features = len(feat_indices) if feat_indices else max(0, len(header) - sum(1 for c in header if c in ("repo", "label", "category", "split")))
        idx_label = header.index("label") if "label" in header else -1
        idx_repo = header.index("repo") if "repo" in header else -1
        labels: Counter[str] = Counter()
        repos: set[str] = set()
        rows = 0
        for row in reader:
            if not row:
                continue
            rows += 1
            if 0 <= idx_label < len(row):
                labels[str(row[idx_label]).strip()] += 1
            if 0 <= idx_repo < len(row) and row[idx_repo]:
                repos.add(row[idx_repo].strip())
    return {"rows": rows, "n_features": n_features, "labels": labels, "repos": len(repos)}


def _inspect_zip_obfuscation(zip_path: str) -> dict[str, Any]:
    """Count obfuscation stages (original, S1-S4, *_deob.ps1) and category mix inside obfuscated_results.zip."""
    stages = Counter()
    deob = Counter()
    cats = Counter()
    grans = Counter()
    embedded = []
    with zipfile.ZipFile(zip_path, "r") as zf:
        names = zf.namelist()
    for name in names:
        norm = name.replace("\\", "/")
        base = norm.rsplit("/", 1)[-1]
        if norm.startswith("data/") and norm.count("/") == 1 and base:
            embedded.append(base)
        if not base.endswith(".ps1"):
            continue
        parts = norm.split("/")
        # e.g. data/obfuscated/<cat>/<gran>/<sample>/<file>.ps1
        if len(parts) >= 5 and parts[1] == "obfuscated":
            cats[parts[2]] += 1
            grans[parts[3]] += 1
        if base == "original.ps1":
            stages["original"] += 1
        elif base.endswith("_deob.ps1"):
            lvl = base.split("_", 1)[0]
            deob[lvl] += 1
        elif base.startswith(("S1_", "S2_", "S3_", "S4_")):
            lvl = base.split("_", 1)[0]
            stages[lvl] += 1
    return {
        "total_entries": len(names),
        "stages": stages,
        "deob": deob,
        "cats": cats,
        "grans": grans,
        "embedded": embedded,
    }


def _describe_artifact(fpath: str, cached_zip: Optional[dict[str, Any]] = None) -> tuple[str, Optional[dict[str, Any]]]:
    """Return concise dynamic description string (and optional parsed summary) for a data/result artifact."""
    bn = os.path.basename(fpath)
    lower = bn.lower()
    try:
        if lower.startswith("manifest_") and lower.endswith(".jsonl"):
            recs = _read_jsonl(fpath)
            cats = Counter(r.get("category", "?") for r in recs)
            grans = Counter(r.get("granularity", "?") for r in recs)
            repos = {_repo_key(r) for r in recs}
            return (
                f"{len(recs):,} mẫu (Benign {cats['benign']:,} / Mal {cats['malicious']:,}) | "
                f"full={grans['full_scripts']:,}, oneliner={grans['execution_oneliners']:,} | {len(repos)} repo",
                None,
            )
        if lower == "telemetry_corpus.jsonl":
            recs = _read_jsonl(fpath)
            cats = Counter(r.get("category", "?") for r in recs)
            unwrapped = sum(1 for r in recs if r.get("unwrap_ok"))
            splits = Counter(r.get("split", "?") for r in recs)
            sp_txt = "/".join(f"{k}:{v}" for k, v in sorted(splits.items()))
            return (
                f"{len(recs):,} mẫu Track B (Benign {cats['benign']:,} / Mal {cats['malicious']:,}) | "
                f"unwrap_ok={unwrapped:,}/{len(recs):,} | {sp_txt}",
                None,
            )
        if lower == "features.csv":
            info = _summarize_csv_features(fpath)
            n0 = info["labels"].get("0", 0)
            n1 = info["labels"].get("1", 0)
            return (
                f"{info['rows']:,} dòng ({n0:,} gốc [0] / {n1:,} rối [1]) × {info['n_features']} AST features ({info['repos']:,} repo)",
                info,
            )
        if lower in ("transactions.json", "transactions_track_b.json"):
            with open(fpath, "r", encoding="utf-8") as stream:
                tx = json.load(stream)
            if not isinstance(tx, list):
                return f"JSON object ({len(tx)} keys)", None
            tracks = Counter(r.get("track") or "track_a_legacy" for r in tx)
            splits = Counter(r.get("split") or "?" for r in tx)
            states = Counter(r.get("stage_state") for r in tx if r.get("stage_state"))
            tr_txt = ", ".join(f"{k}={v:,}" for k, v in tracks.most_common())
            sp_txt = ", ".join(f"{k}:{v:,}" for k, v in splits.most_common(4))
            st_txt = f" | state: {', '.join(f'{k}={v:,}' for k, v in states.items())}" if states else ""
            return f"{len(tx):,} bản ghi ({tr_txt}) | split: {sp_txt}{st_txt}", None
        if lower == "obfuscated_results.zip":
            zinfo = cached_zip or _inspect_zip_obfuscation(fpath)
            st = zinfo["stages"]
            db = zinfo["deob"]
            s_parts = [f"{lvl}:{st.get(lvl, 0):,}→{db.get(lvl, 0):,}" for lvl in ("S1", "S2", "S3", "S4") if st.get(lvl) or db.get(lvl)]
            return (
                f"{zinfo['total_entries']:,} entries | orig={st.get('original', 0):,} | "
                + (" ".join(s_parts) if s_parts else "chưa có S1–S4"),
                zinfo,
            )
        if lower == "run_meta.json":
            with open(fpath, "r", encoding="utf-8") as stream:
                meta = json.load(stream)
            ts = meta.get("created_at") or meta.get("timestamp") or meta.get("run_name") or "-"
            src = meta.get("stage3_source") or meta.get("mode") or meta.get("training_mode") or "-"
            st = meta.get("status") or "-"
            return f"Metadata đánh giá (source={src}, status={st}, ts={ts})", None
        if lower.endswith(".jsonl"):
            cnt = sum(1 for ln in open(fpath, "r", encoding="utf-8", errors="ignore") if ln.strip())
            return f"{cnt:,} bản ghi JSONL", None
        if lower.endswith(".md"):
            with open(fpath, "r", encoding="utf-8", errors="ignore") as stream:
                lines = [ln.strip() for ln in stream if ln.strip()]
            gen = next((ln.replace("**", "").lstrip("- ").strip() for ln in lines if "Generated:" in ln or "Seed:" in ln), "")
            return f"{len(lines)} dòng Markdown" + (f" ({gen})" if gen else ""), None
        if lower.endswith(".json"):
            with open(fpath, "r", encoding="utf-8") as stream:
                obj = json.load(stream)
            return f"JSON {type(obj).__name__} ({len(obj):,} mục)", None
        if lower.endswith(".zip"):
            with zipfile.ZipFile(fpath, "r") as zf:
                return f"ZIP archive ({len(zf.namelist()):,} entries)", None
    except Exception as exc:
        return f"(Lỗi đọc tóm tắt: {exc})", None
    return "—", None


def _shallow_dir_summary(dir_path: str) -> str:
    """Fast non-blocking directory summary without unbounded recursive stat over 25k+ files."""
    if not os.path.isdir(dir_path):
        return "Không tồn tại"
    entries = sorted(os.listdir(dir_path))
    if not entries:
        return "Thư mục rỗng"
    name = os.path.basename(dir_path).lower()
    if name == "obfuscated":
        parts = []
        for cat in entries:
            cp = os.path.join(dir_path, cat)
            if os.path.isdir(cp):
                sub_cnts = []
                for gr in sorted(os.listdir(cp)):
                    gp = os.path.join(cp, gr)
                    if os.path.isdir(gp):
                        sub_cnts.append(f"{gr}={len(os.listdir(gp)):,}")
                parts.append(f"{cat} ({', '.join(sub_cnts)})" if sub_cnts else cat)
        return "Thư mục sample đã giải nén: " + (" | ".join(parts) if parts else f"{len(entries)} mục")
    return f"{len(entries):,} mục cấp 1 ({', '.join(entries[:4])}{'...' if len(entries) > 4 else ''})"


def render_data_profile(
    console: Any,
    base_dir: str,
    data_dir: str,
    vm_pulled_dir: str,
    vm_bridge_dir: str,
    eval_dir: str,
    runs_dir: str,
) -> None:
    """Render live, dynamic Data Profile for Track A, Track B, VMware bridge, and results artifacts."""
    console.print(Panel(
        "[bold cyan]── HỒ SƠ DỮ LIỆU & ĐẶC TÍNH MẪU TRÊN HOST (DYNAMIC DATA PROFILE) ──[/]\n"
        "Tự động quét toàn bộ file/thư mục thực tế trong [white]data/[/] và [white]results/[/] "
        "(Track A Splits, Obfuscation S1–S4, Track B Fileless & Cầu nối VMware).",
        border_style="cyan",
    ))

    # ------------------------------------------------------------------
    # 1. Dynamic Artifacts Inventory (data/ + results/vm_pulled + bridge + eval/runs)
    # ------------------------------------------------------------------
    art_tbl = Table(title="[bold green]1. TỒN KHO DỮ LIỆU & ARTIFACTS ĐANG CÓ TRÊN HOST[/]", box=box.ROUNDED, expand=False, padding=(0, 1))
    art_tbl.add_column("Vị trí / File", style="bold white", overflow="fold")
    art_tbl.add_column("Kiểu", style="cyan", no_wrap=True)
    art_tbl.add_column("Cỡ", justify="right", no_wrap=True)
    art_tbl.add_column("Cập nhật", style="dim", no_wrap=True)
    art_tbl.add_column("Nội dung / Đặc tính quét động", style="green", overflow="fold")

    cached_zip: Optional[dict[str, Any]] = None
    feat_info: Optional[dict[str, Any]] = None

    def _add_file_row(fpath: str, tag: str = "") -> None:
        nonlocal cached_zip, feat_info
        rel = os.path.relpath(fpath, base_dir).replace("\\", "/")
        ext = os.path.splitext(fpath)[1].upper().lstrip(".") or "FILE"
        ftype = f"{ext} ({tag})" if tag else ext
        sz = _fmt_size(os.path.getsize(fpath))
        mt = time.strftime("%m-%d %H:%M", time.localtime(os.path.getmtime(fpath)))
        desc, parsed = _describe_artifact(fpath, cached_zip=cached_zip if os.path.basename(fpath) == "obfuscated_results.zip" else None)
        if os.path.basename(fpath) == "obfuscated_results.zip" and isinstance(parsed, dict):
            cached_zip = parsed
        elif os.path.basename(fpath) == "features.csv" and isinstance(parsed, dict):
            feat_info = parsed
        art_tbl.add_row(_esc(rel), _esc(ftype), _esc(sz), _esc(mt), _esc(desc))

    if os.path.isdir(data_dir):
        data_entries = sorted(os.listdir(data_dir))
        for fn in data_entries:
            fp = os.path.join(data_dir, fn)
            if os.path.isfile(fp):
                _add_file_row(fp)
        for dn in data_entries:
            dp = os.path.join(data_dir, dn)
            if os.path.isdir(dp):
                mt = time.strftime("%m-%d %H:%M", time.localtime(os.path.getmtime(dp)))
                art_tbl.add_row(f"data/{dn}/", "DIR", "-", mt, _shallow_dir_summary(dp))

    for folder, tag in ((vm_pulled_dir, "VM pull"), (vm_bridge_dir, "VM bridge")):
        if os.path.isdir(folder):
            for fn in sorted(os.listdir(folder)):
                fp = os.path.join(folder, fn)
                if os.path.isfile(fp):
                    _add_file_row(fp, tag=tag)

    eval_meta = os.path.join(eval_dir, "run_meta.json")
    if os.path.isfile(eval_meta):
        _add_file_row(eval_meta, tag="Eval")
    if os.path.isdir(runs_dir):
        runs = sorted(d for d in os.listdir(runs_dir) if os.path.isdir(os.path.join(runs_dir, d)))
        if runs:
            latest = runs[-1]
            lp = os.path.join(runs_dir, latest)
            mt = time.strftime("%m-%d %H:%M", time.localtime(os.path.getmtime(lp)))
            art_tbl.add_row(
                "results/runs/",
                "SNAPSHOTS",
                f"{len(runs)} runs",
                mt,
                f"Mới nhất: {latest} ({len(os.listdir(lp))} files)",
            )

    console.print(art_tbl)

    # ------------------------------------------------------------------
    # 2. Track A: Manifests (Clean + Splits) & Obfuscation S1-S4
    # ------------------------------------------------------------------
    split_order = ["clean", "train", "val", "test", "pilot"]
    manifest_map: dict[str, list[dict[str, Any]]] = {}
    splits_dir = os.path.join(data_dir, "splits")
    for sp_key in split_order:
        cands = (
            [os.path.join(data_dir, "manifest_clean.jsonl")]
            if sp_key == "clean"
            else [
                os.path.join(splits_dir, sp_key, f"manifest_{sp_key}.jsonl"),
                os.path.join(splits_dir, f"manifest_{sp_key}.jsonl"),
                os.path.join(data_dir, f"manifest_{sp_key}.jsonl"),
            ]
        )
        for cand in cands:
            if os.path.isfile(cand):
                recs = _read_jsonl(cand)
                if recs:
                    manifest_map[sp_key] = recs
                    break
    if os.path.isdir(data_dir):
        for fn in sorted(os.listdir(data_dir)):
            if fn.startswith("manifest_") and fn.endswith(".jsonl") and os.path.isfile(os.path.join(data_dir, fn)):
                key = fn[len("manifest_"):-len(".jsonl")]
                if key not in manifest_map:
                    recs = _read_jsonl(os.path.join(data_dir, fn))
                    if recs:
                        manifest_map[key] = recs
    if "clean" not in manifest_map:
        pulled_clean = os.path.join(vm_pulled_dir, "manifest_clean.jsonl")
        if os.path.isfile(pulled_clean):
            recs = _read_jsonl(pulled_clean)
            if recs:
                manifest_map["clean"] = recs

    if manifest_map:
        split_tbl = Table(
            title="[bold cyan]2A. TRACK A · PHÂN BỐ KHO .PS1 & CHIA TẬP (TỪ MANIFEST_*.JSONL)[/]",
            box=box.ROUNDED,
            expand=True,
        )
        split_tbl.add_column("Tập", style="bold cyan", no_wrap=True)
        split_tbl.add_column("Tổng", justify="right", no_wrap=True)
        split_tbl.add_column("Benign", justify="right", style="green", no_wrap=True)
        split_tbl.add_column("Malicious", justify="right", style="red", no_wrap=True)
        split_tbl.add_column("Tỷ lệ M/B", justify="right", no_wrap=True)
        split_tbl.add_column("Full / 1-line", justify="right", no_wrap=True)
        split_tbl.add_column("Repos", justify="right", no_wrap=True)

        repo_sets: dict[str, set[str]] = {}
        for sp_name, recs in manifest_map.items():
            cats = Counter(r.get("category", "?") for r in recs)
            grans = Counter(r.get("granularity", "?") for r in recs)
            rset = {_repo_key(r) for r in recs}
            repo_sets[sp_name] = rset
            label_sp = "CLEAN (Gốc)" if sp_name == "clean" else sp_name.upper()
            split_tbl.add_row(
                label_sp,
                f"{len(recs):,}",
                f"{cats['benign']:,}",
                f"{cats['malicious']:,}",
                _fmt_ratio(cats["malicious"], cats["benign"]),
                f"{grans['full_scripts']:,} / {grans['execution_oneliners']:,}",
                f"{len(rset):,}",
            )
        console.print(split_tbl)

        # Repo overlap & top source breakdown
        base_recs = manifest_map.get("clean") or next(iter(manifest_map.values()))
        mal_repos = Counter(_repo_key(r) for r in base_recs if r.get("category") == "malicious")
        ben_repos = Counter(_repo_key(r) for r in base_recs if r.get("category") == "benign")
        sizes = sorted(int(r.get("bytes", 0)) for r in base_recs if int(r.get("bytes", 0)) > 0)

        t_a = Table(title="[bold cyan]2B. ĐẶC TÍNH NGUỒN, LEAK-FREE & TẦNG LÀM RỐI TRACK A[/]", box=box.ROUNDED, expand=True)
        t_a.add_column("Hạng mục", style="bold cyan", width=28)
        t_a.add_column("Giá trị đo trực tiếp từ dữ liệu", style="white")

        if all(k in repo_sets for k in ("train", "val", "test")):
            ov_tv = len(repo_sets["train"] & repo_sets["val"])
            ov_tt = len(repo_sets["train"] & repo_sets["test"])
            ov_vt = len(repo_sets["val"] & repo_sets["test"])
            ov_total = ov_tv + ov_tt + ov_vt
            ov_badge = "[bold green]PASS (0 repo trùng)[/]" if ov_total == 0 else f"[bold red]CẢNH BÁO ({ov_total} repo trùng!)[/]"
            t_a.add_row(
                "Kiểm tra Leak-Free (Repo)",
                f"{ov_badge} — Train∩Val={ov_tv}, Train∩Test={ov_tt}, Val∩Test={ov_vt}",
            )

        if sizes:
            p95 = sizes[min(len(sizes) - 1, int(0.95 * (len(sizes) - 1)))]
            t_a.add_row(
                "Kích thước script (bytes)",
                f"min={sizes[0]:,} B | median={int(statistics.median(sizes)):,} B | mean={int(statistics.mean(sizes)):,} B | p95={p95:,} B | max={sizes[-1]:,} B",
            )
        t_a.add_row(
            f"Top nguồn Benign ({len(ben_repos)} repo)",
            ", ".join(f"{k} ({v:,})" for k, v in ben_repos.most_common(6)) or "—",
        )
        t_a.add_row(
            f"Top nguồn Malicious ({len(mal_repos)} repo)",
            ", ".join(f"{k} ({v:,})" for k, v in mal_repos.most_common(6)) or "—",
        )
        if cached_zip:
            st = cached_zip["stages"]
            db = cached_zip["deob"]
            lvl_parts = []
            for lvl in ("S1", "S2", "S3", "S4"):
                ob_n, db_n = st.get(lvl, 0), db.get(lvl, 0)
                pct = f"{db_n / ob_n:.1%}" if ob_n else "N/A"
                lvl_parts.append(f"{lvl}: {ob_n:,}→{db_n:,} ({pct})")
            t_a.add_row(
                "Giải mã S1–S4 (obfuscated.zip)",
                f"Gốc={st.get('original', 0):,} | " + " | ".join(lvl_parts),
            )
        if feat_info:
            n0 = feat_info["labels"].get("0", 0)
            n1 = feat_info["labels"].get("1", 0)
            t_a.add_row(
                "Ma trận AST (features.csv)",
                f"{feat_info['rows']:,} vector × {feat_info['n_features']} đặc trưng f_* | Gốc(0)={n0:,}, Rối(1)={n1:,} | {feat_info['repos']:,} repo",
            )
        console.print(t_a)

    # ------------------------------------------------------------------
    # 3. Track B: Fileless & Non-Staged (telemetry_corpus.jsonl + transactions_track_b.json)
    # ------------------------------------------------------------------
    tel_p = os.path.join(data_dir, "telemetry_corpus.jsonl")
    tx_b_p = os.path.join(data_dir, "transactions_track_b.json")
    tx_all_p = os.path.join(data_dir, "transactions.json")

    if os.path.isfile(tel_p):
        t_recs = _read_jsonl(tel_p)
    else:
        t_recs = []
    if t_recs:
        cats = Counter(r.get("category", "?") for r in t_recs)
        repos_b = {str(r.get("repo") or "?") for r in t_recs}
        origins_b = Counter(str(r.get("source_origin") or "?") for r in t_recs)
        split_cat = Counter((r.get("split", "?"), r.get("category", "?")) for r in t_recs)
        sf_c = Counter((r.get("surface", "?"), r.get("category", "?")) for r in t_recs)
        dv_c = Counter((r.get("delivery", "?"), r.get("category", "?")) for r in t_recs)
        fl_c = Counter(f for r in t_recs for f in (r.get("cli_flags") or []))
        unw_ok = sum(1 for r in t_recs if r.get("unwrap_ok"))
        layers_c = Counter(" -> ".join(r.get("unwrap_layers") or []) or "(plaintext / no-layer)" for r in t_recs)

        split_strs = []
        for sp_k in sorted({r.get("split", "?") for r in t_recs}):
            b_n = split_cat.get((sp_k, "benign"), 0)
            m_n = split_cat.get((sp_k, "malicious"), 0)
            split_strs.append(f"{sp_k}: {b_n + m_n:,} (B={b_n}, M={m_n} | {_fmt_ratio(m_n, b_n)})")

        t_b = Table(title="[bold magenta]3. TRACK B · FILELESS & NON-STAGED (TELEMETRY_CORPUS.JSONL)[/]", box=box.ROUNDED, expand=True)
        t_b.add_column("Chiều phân tích", style="bold magenta", width=28)
        t_b.add_column("Phân bố đo trực tiếp trên tập hiện tại", style="white")
        t_b.add_row(
            "Tổng quan & Cân bằng M/B",
            f"{len(t_recs):,} bản ghi | Benign={cats['benign']:,} | Malicious={cats['malicious']:,} ({_fmt_ratio(cats['malicious'], cats['benign'])}) | {len(repos_b)} nguồn repo",
        )
        t_b.add_row("Phân chia Split (Tập con)", " | ".join(split_strs))
        t_b.add_row("Bề mặt (Surface)", " | ".join(f"{s}/{c}: {n:,}" for (s, c), n in sorted(sf_c.items())))
        t_b.add_row("Cơ chế (Delivery)", " | ".join(f"{d}/{c}: {n:,}" for (d, c), n in sorted(dv_c.items())))
        t_b.add_row(
            "Giải bọc tĩnh (Unwrap)",
            f"Giải bọc được: {unw_ok:,}/{len(t_recs):,} ({unw_ok / len(t_recs):.1%}) | Top layers: "
            + ", ".join(f"{k} ({v:,})" for k, v in layers_c.most_common(5)),
        )
        t_b.add_row("Cờ CLI né tránh (4688)", ", ".join(f"-{k}: {v:,}" for k, v in fl_c.most_common()) or "(Chưa có cờ)")
        t_b.add_row(
            f"Nguồn gốc (source_origin: {len(origins_b)})",
            ", ".join(f"{k} ({v})" for k, v in origins_b.most_common(6)),
        )
        console.print(t_b)

    # Also show Track B transactions summary independently (both raw & unwrapped states)
    tx_b_rows: list[dict[str, Any]] = []
    tx_b_src = ""
    if os.path.isfile(tx_b_p):
        try:
            with open(tx_b_p, "r", encoding="utf-8") as stream:
                tx_b_rows = json.load(stream)
            tx_b_src = "data/transactions_track_b.json"
        except Exception:
            tx_b_rows = []
    elif os.path.isfile(tx_all_p):
        try:
            with open(tx_all_p, "r", encoding="utf-8") as stream:
                tx_b_rows = [r for r in json.load(stream) if r.get("track") == "fileless_telemetry"]
            tx_b_src = "data/transactions.json (track=fileless_telemetry)"
        except Exception:
            tx_b_rows = []

    if tx_b_rows:
        st_c = Counter((r.get("stage_state", "?"), r.get("category", "?")) for r in tx_b_rows)
        sp_tx_c = Counter((r.get("split", "?"), r.get("stage_state", "?")) for r in tx_b_rows)
        console.print(Panel(
            f"[bold magenta]Track B Transactions ({tx_b_src}):[/] {len(tx_b_rows):,} bản ghi token/command cho Apriori (Rule Mining)\n"
            f"• Theo trạng thái (`stage_state` × lớp): " + ", ".join(f"{st}/{cat}={n:,}" for (st, cat), n in sorted(st_c.items())) + "\n"
            f"• Theo split × stage_state: " + ", ".join(f"{sp}/{st}={n:,}" for (sp, st), n in sorted(sp_tx_c.items())),
            border_style="magenta",
        ))
