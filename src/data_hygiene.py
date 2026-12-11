"""Status-driven Data Hygiene, Overlap/Leak Detection, Duplicate Detection, and Safe Reset for Light-Weight."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from collections import Counter, defaultdict
from typing import Any, Callable, Optional

from rich import box
from rich.markup import escape as _esc
from rich.panel import Panel
from rich.prompt import Confirm, Prompt
from rich.table import Table


def _fmt_bytes(n: int) -> str:
    if n >= 1024 * 1024:
        return f"{n / (1024 * 1024):.2f} MB"
    if n >= 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n} B"


def _sha256_file(path: str) -> str:
    if not path or not os.path.isfile(path):
        return ""
    h = hashlib.sha256()
    try:
        with open(path, "rb") as stream:
            while True:
                chunk = stream.read(1024 * 1024)
                if not chunk:
                    break
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return ""


def _read_json_safe(path: str, default: Any = None) -> Any:
    if not path or not os.path.isfile(path):
        return default
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as stream:
            return json.load(stream)
    except Exception:
        return default


def _resolve_split_manifest(data_dir: str, splits_dir: str, part: str) -> str:
    """Resolve canonical split manifest path, preferring data/splits/<part>/ over top-level data/."""
    fname = f"manifest_{part}.jsonl"
    for cand in (
        os.path.join(splits_dir, part, fname),
        os.path.join(splits_dir, fname),
        os.path.join(data_dir, fname),
    ):
        if os.path.isfile(cand):
            return cand
    return ""


def _read_manifest_audit(path: str) -> dict[str, Any]:
    """Read manifest JSONL to extract counts, benign repos, malicious groups, and SHA-256 duplicates."""
    res: dict[str, Any] = {
        "count": 0,
        "benign_repos": set(),
        "malicious_groups": set(),
        "shas": set(),
        "dup_shas": 0,
    }
    if not path or not os.path.isfile(path):
        return res
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as stream:
            for line in stream:
                s = line.strip()
                if not s:
                    continue
                res["count"] += 1
                try:
                    obj = json.loads(s)
                except Exception:
                    continue
                if not isinstance(obj, dict):
                    continue
                cat = str(obj.get("category") or "benign").lower()
                if cat == "malicious":
                    gkey = str(obj.get("group_key") or obj.get("repo") or "").strip()
                    if gkey:
                        res["malicious_groups"].add(gkey)
                else:
                    rkey = str(obj.get("repo") or "").split("#", 1)[0].strip()
                    if rkey:
                        res["benign_repos"].add(rkey)
                sha = str(obj.get("sha256") or "").strip()
                if sha:
                    if sha in res["shas"]:
                        res["dup_shas"] += 1
                    else:
                        res["shas"].add(sha)
    except OSError:
        pass
    return res


def _path_size_bytes(path: str) -> int:
    if not os.path.exists(path):
        return 0
    if os.path.isfile(path):
        try:
            return os.path.getsize(path)
        except OSError:
            return 0
    total = 0
    for root, _, files in os.walk(path):
        for fn in files:
            fp = os.path.join(root, fn)
            try:
                total += os.path.getsize(fp)
            except OSError:
                pass
    return total


def inspect_data_hygiene(
    base_dir: str,
    data_dir: str,
    splits_dir: str,
    eval_dir: str,
    kaggle_res_dir: str,
    runs_dir: str,
    vm_bridge_dir: str,
    vm_pulled_dir: str,
    pipe_state: Optional[dict[str, Any]] = None,
    snaps: Optional[list[dict[str, Any]]] = None,
    cfg: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Audit Track A, Track B, Stage 2, and Results for leaks, orphaned/stale artifacts, duplicates, and ratio drift."""
    issues: list[dict[str, Any]] = []
    stale_delete_paths: list[str] = []
    strip_tx_track_a = False

    def _add_issue(code: str, severity: str, scope: str, detail: str, fix_hint: str, paths: list[str] | None = None) -> None:
        valid_paths = [p for p in (paths or []) if p and os.path.exists(p)]
        sz = sum(_path_size_bytes(p) for p in valid_paths)
        issues.append({
            "code": code,
            "severity": severity,  # LEAK | ORPHANED | STALE | DUPLICATE | DRIFT
            "scope": scope,
            "detail": detail,
            "fix_hint": fix_hint,
            "paths": valid_paths,
            "size_bytes": sz,
        })
        for p in valid_paths:
            if p not in stale_delete_paths:
                stale_delete_paths.append(p)

    # 1. Track A split repo/group/SHA-256 leak & stale top-level copy check
    tr_mf = _resolve_split_manifest(data_dir, splits_dir, "train")
    va_mf = _resolve_split_manifest(data_dir, splits_dir, "val")
    te_mf = _resolve_split_manifest(data_dir, splits_dir, "test")
    a_tr = _read_manifest_audit(tr_mf)
    a_va = _read_manifest_audit(va_mf)
    a_te = _read_manifest_audit(te_mf)
    n_tr, n_va, n_te = a_tr["count"], a_va["count"], a_te["count"]
    leak_overlap_count = 0
    if n_tr and (n_va or n_te):
        ov_ben = (
            (a_tr["benign_repos"] & a_va["benign_repos"])
            | (a_tr["benign_repos"] & a_te["benign_repos"])
            | (a_va["benign_repos"] & a_te["benign_repos"])
        )
        ov_mal = (
            (a_tr["malicious_groups"] & a_va["malicious_groups"])
            | (a_tr["malicious_groups"] & a_te["malicious_groups"])
            | (a_va["malicious_groups"] & a_te["malicious_groups"])
        )
        ov_sha = (
            (a_tr["shas"] & a_va["shas"])
            | (a_tr["shas"] & a_te["shas"])
            | (a_va["shas"] & a_te["shas"])
        )
        leak_overlap_count = len(ov_ben) + len(ov_mal) + len(ov_sha)
        if leak_overlap_count > 0:
            split_artifacts = [
                os.path.join(data_dir, "manifest_train.jsonl"),
                os.path.join(data_dir, "manifest_val.jsonl"),
                os.path.join(data_dir, "manifest_test.jsonl"),
                os.path.join(data_dir, "manifest_pilot.jsonl"),
                os.path.join(data_dir, "SPLIT_SUMMARY.md"),
                os.path.join(data_dir, "split_ratios.json"),
                splits_dir,
            ]
            parts_msg = []
            if ov_ben:
                parts_msg.append(f"{len(ov_ben)} benign repo")
            if ov_mal:
                parts_msg.append(f"{len(ov_mal)} malicious group")
            if ov_sha:
                parts_msg.append(f"{len(ov_sha)} SHA-256")
            _add_issue(
                code="split_repo_overlap",
                severity="LEAK",
                scope="Track A Splits",
                detail=f"Phát hiện rò rỉ giữa Train/Val/Test: {', '.join(parts_msg)} trùng nhau.",
                fix_hint="Chạy 'split' để chia lại chống rò rỉ hoặc 'reset stale' để dọn bản cũ.",
                paths=split_artifacts,
            )

    # Check stale top-level data/manifest_<part>.jsonl differing from splits/<part>/
    stale_top_splits: list[str] = []
    for part in ("train", "val", "test", "pilot"):
        sp_p = os.path.join(splits_dir, part, f"manifest_{part}.jsonl")
        top_p = os.path.join(data_dir, f"manifest_{part}.jsonl")
        if os.path.isfile(sp_p) and os.path.isfile(top_p) and _sha256_file(sp_p) != _sha256_file(top_p):
            stale_top_splits.append(top_p)
    if stale_top_splits:
        _add_issue(
            code="stale_top_split_manifests",
            severity="DUPLICATE",
            scope="data/manifest_*.jsonl",
            detail=f"{len(stale_top_splits)} manifest_*.jsonl ở top-level data/ bị lệch so với data/splits/ mới nhất.",
            fix_hint="Dùng 'reset stale' để xóa bản sao cũ ở top-level data/.",
            paths=stale_top_splits,
        )

    # Check in-file SHA-256 duplicates in manifest_clean.jsonl & telemetry_corpus.jsonl
    clean_mf_path = os.path.join(data_dir, "manifest_clean.jsonl")
    if os.path.isfile(clean_mf_path):
        clean_audit = _read_manifest_audit(clean_mf_path)
        if clean_audit["dup_shas"] > 0:
            _add_issue(
                code="duplicate_clean_sha",
                severity="DUPLICATE",
                scope="manifest_clean.jsonl",
                detail=f"Phát hiện {clean_audit['dup_shas']:,} bản ghi trùng SHA-256 trong manifest_clean.jsonl.",
                fix_hint="Chạy lại 'clean' (chọn Ghi đè sạch) để khử trùng lặp SHA-256 + AST.",
                paths=[],
            )

    tel_jsonl_p = os.path.join(data_dir, "telemetry_corpus.jsonl")
    tx_b_p = os.path.join(data_dir, "transactions_track_b.json")
    if os.path.isfile(tel_jsonl_p):
        tel_audit = _read_manifest_audit(tel_jsonl_p)
        if tel_audit["dup_shas"] > 0:
            _add_issue(
                code="duplicate_telemetry_sha",
                severity="DUPLICATE",
                scope="telemetry_corpus.jsonl",
                detail=f"Phát hiện {tel_audit['dup_shas']:,} bản ghi Track B trùng SHA-256 trong telemetry_corpus.jsonl.",
                fix_hint="Chạy lại 'telemetry' (chọn Ghi đè sạch) để loại bỏ mẫu trùng.",
                paths=[],
            )
        if not os.path.isfile(tx_b_p):
            _add_issue(
                code="track_b_missing_tx",
                severity="STALE",
                scope="Track B Transactions",
                detail="Có telemetry_corpus.jsonl nhưng thiếu transactions_track_b.json.",
                fix_hint="Chạy 'telemetry' để trích xuất transactions Track B.",
                paths=[],
            )
        elif os.path.getmtime(tel_jsonl_p) > os.path.getmtime(tx_b_p) + 2.0:
            _add_issue(
                code="track_b_stale_tx",
                severity="STALE",
                scope="Track B Transactions",
                detail="telemetry_corpus.jsonl mới hơn transactions_track_b.json.",
                fix_hint="Chạy lại 'telemetry' để đồng bộ transactions_track_b.json.",
                paths=[],
            )
    elif os.path.isfile(tx_b_p):
        _add_issue(
            code="orphan_tx_track_b",
            severity="ORPHANED",
            scope="transactions_track_b.json",
            detail="Còn data/transactions_track_b.json nhưng không có telemetry_corpus.jsonl.",
            fix_hint="Dùng 'reset stale' hoặc 'reset track_b' để dọn.",
            paths=[tx_b_p],
        )

    # 2. Orphaned Stage 1/2/Eval artifacts
    has_clean_mf = os.path.isfile(os.path.join(data_dir, "manifest_clean.jsonl")) or os.path.isfile(os.path.join(vm_pulled_dir, "manifest_clean.jsonl"))
    has_raw = os.path.isdir(os.path.join(data_dir, "benign_raw")) or os.path.isdir(os.path.join(data_dir, "malicious_raw"))
    has_pilot = (
        os.path.isfile(os.path.join(data_dir, "manifest_pilot.jsonl"))
        or os.path.isfile(os.path.join(vm_pulled_dir, "manifest_pilot.jsonl"))
        or os.path.isdir(os.path.join(splits_dir, "pilot"))
    )
    has_vm_sync = (
        os.path.isfile(os.path.join(vm_pulled_dir, "vm_sync_meta.json"))
        or os.path.isfile(os.path.join(data_dir, "checkpoint_status.json"))
        or os.path.isfile(os.path.join(vm_pulled_dir, "checkpoint_status.json"))
        or os.path.isfile(os.path.join(data_dir, "DATA_CARD.md"))
        or os.path.isfile(os.path.join(vm_pulled_dir, "DATA_CARD.md"))
    )

    obf_zip = os.path.join(data_dir, "obfuscated_results.zip")
    obf_dir = os.path.join(data_dir, "obfuscated")
    feat_csv = os.path.join(data_dir, "features.csv")
    kaggle_ds_dir = os.path.join(data_dir, "_kaggle_dataset")
    tx_json = os.path.join(data_dir, "transactions.json")

    stage2_files = [p for p in (obf_zip, obf_dir, feat_csv, kaggle_ds_dir) if os.path.exists(p)]
    if stage2_files and not has_clean_mf and not has_pilot and not has_vm_sync:
        _add_issue(
            code="orphan_stage2",
            severity="ORPHANED",
            scope="Stage 2 / AST Features",
            detail="Có artifacts Stage 2 (features.csv / obfuscated* / _kaggle_dataset) nhưng thiếu manifest_clean/pilot (dữ liệu Stage 2 từ đợt cũ).",
            fix_hint="Dùng 'reset stale' để xóa bản cũ mồ côi hoặc chạy lại quy trình VMware.",
            paths=stage2_files,
        )

    # Stale _kaggle_dataset copy relative to features.csv
    kd_feat = os.path.join(kaggle_ds_dir, "features.csv")
    if os.path.isfile(feat_csv) and os.path.isfile(kd_feat):
        if _sha256_file(feat_csv) != _sha256_file(kd_feat):
            _add_issue(
                code="stale_kaggle_copy",
                severity="DUPLICATE",
                scope="data/_kaggle_dataset",
                detail="Bản sao data/_kaggle_dataset/features.csv bị lệch SHA-256 so với data/features.csv.",
                fix_hint="Dùng 'reset stale' xóa thư mục đệm _kaggle_dataset/ (sẽ tự tạo mới khi train Kaggle).",
                paths=[kaggle_ds_dir],
            )
    elif os.path.isdir(kaggle_ds_dir) and not os.path.isfile(feat_csv):
        _add_issue(
            code="orphan_kaggle_copy",
            severity="ORPHANED",
            scope="data/_kaggle_dataset",
            detail="Thư mục đệm data/_kaggle_dataset/ còn sót lại khi data/features.csv đã không còn.",
            fix_hint="Dùng 'reset stale' để giải phóng.",
            paths=[kaggle_ds_dir],
        )

    # Check transactions.json orphan Track A rows & VM-pulled Track B presence
    tx_data = _read_json_safe(tx_json, default=[])
    has_tx_b_in_tx = isinstance(tx_data, list) and any(
        isinstance(r, dict) and r.get("track") == "fileless_telemetry" for r in tx_data
    )
    has_tel_card = (
        os.path.isfile(os.path.join(data_dir, "TELEMETRY_CARD.md"))
        or os.path.isfile(os.path.join(vm_pulled_dir, "TELEMETRY_CARD.md"))
    )
    has_track_a_s2 = os.path.isfile(obf_zip) or os.path.isdir(obf_dir)
    if isinstance(tx_data, list) and tx_data:
        n_tx_a = sum(1 for r in tx_data if isinstance(r, dict) and r.get("track") != "fileless_telemetry")
        n_tx_b = len(tx_data) - n_tx_a
        if n_tx_a > 0 and not has_track_a_s2:
            strip_tx_track_a = True
            _add_issue(
                code="orphan_tx_track_a",
                severity="ORPHANED",
                scope="data/transactions.json",
                detail=f"transactions.json còn chứa {n_tx_a:,} bản ghi Track A cũ dù không có Stage 2 Track A (Track B hiện có {n_tx_b:,}).",
                fix_hint="Dùng 'reset stale' để lọc bỏ phần Track A mồ côi khỏi transactions.json.",
                paths=[] if n_tx_b > 0 else [tx_json],
            )

    # Raw zip + unpacked benign_raw duplicate
    raw_dir = os.path.join(data_dir, "benign_raw")
    raw_zip = os.path.join(data_dir, "benign_raw.zip")
    if os.path.isdir(raw_dir) and os.path.isfile(raw_zip) and has_clean_mf:
        _add_issue(
            code="duplicate_raw_zip",
            severity="DUPLICATE",
            scope="data/benign_raw",
            detail="Tồn tại đồng thời data/benign_raw/ và data/benign_raw.zip sau khi đã có manifest_clean.jsonl.",
            fix_hint="Chạy 'cleanup' hoặc 'reset -> raw' để giải phóng dung lượng thô.",
            paths=[],  # Advisory only unless user runs raw cleanup
        )

    # VM bridge & pulled duplicates
    if os.path.isdir(vm_pulled_dir):
        dup_pulled = []
        for fn in os.listdir(vm_pulled_dir):
            vp = os.path.join(vm_pulled_dir, fn)
            dp = os.path.join(data_dir, fn)
            if os.path.isfile(vp) and os.path.isfile(dp) and _sha256_file(vp) == _sha256_file(dp):
                dup_pulled.append(vp)
        if dup_pulled:
            _add_issue(
                code="duplicate_vm_pulled",
                severity="DUPLICATE",
                scope="results/vm_pulled",
                detail=f"{len(dup_pulled)} file trong results/vm_pulled/ trùng SHA-256 100% với file đã đồng bộ sang data/.",
                fix_hint="Có thể xóa bằng 'reset stale' để đỡ tốn dung lượng.",
                paths=dup_pulled,
            )

    # Stage 1/2 metadata staleness from pipe_state
    if pipe_state:
        if pipe_state.get("stage2_stale"):
            _add_issue(
                code="stage2_stale",
                severity="STALE",
                scope="Stage 2 / VM Bridge",
                detail="Stage 2 (obfuscated_results.zip / features.csv) không khớp Stage 1/pack hiện tại.",
                fix_hint="Chạy 'pack-vm' ➔ 'serve' để làm mới Stage 2 trên VMware.",
                paths=[],
            )
        if pipe_state.get("stage3_stale") or pipe_state.get("stage4_stale"):
            eval_targets = []
            for d in (eval_dir, kaggle_res_dir):
                if os.path.isdir(d) and any(os.scandir(d)):
                    eval_targets.append(d)
            _add_issue(
                code="eval_stale",
                severity="STALE",
                scope="results/evaluation & kaggle",
                detail="Kết quả Table 4/5/6 trong results/evaluation/ được tính từ bộ dữ liệu/cấu hình cũ hơn hiện tại.",
                fix_hint="Chạy lại 'train' ➔ 'detect' hoặc xóa workspace eval cũ bằng 'clean-results active' / 'reset stale'.",
                paths=eval_targets,
            )

    # Orphaned evaluation artifacts whose upstream features/obf_zip no longer exist
    has_eval_files = any(
        os.path.isdir(d) and any(os.scandir(d))
        for d in (eval_dir, kaggle_res_dir)
    )
    eval_meta = _read_json_safe(os.path.join(eval_dir, "run_meta.json"), default={}) or {}
    has_any_upstream = os.path.isfile(feat_csv) or os.path.isfile(obf_zip) or os.path.isfile(tel_jsonl_p) or has_tx_b_in_tx
    if has_eval_files and not has_any_upstream:
        _add_issue(
            code="orphan_eval",
            severity="ORPHANED",
            scope="results/evaluation & kaggle",
            detail="Có kết quả Table 4/5/6 trên đĩa nhưng thiếu dữ liệu Stage 2 / Track B gốc.",
            fix_hint="Dùng 'reset stale' hoặc 'clean-results' để dọn workspace kết quả cũ.",
            paths=[d for d in (eval_dir, kaggle_res_dir) if os.path.isdir(d)],
        )
    elif has_eval_files and eval_meta.get("legacy_seeded") and not has_clean_mf and not os.path.isfile(tel_jsonl_p):
        _add_issue(
            code="legacy_seeded_eval",
            severity="STALE",
            scope="results/evaluation",
            detail="results/evaluation/ đang giữ kết quả legacy_seeded từ đợt cũ.",
            fix_hint="Dùng 'reset stale' để dọn trước khi train/detect lại.",
            paths=[d for d in (eval_dir, kaggle_res_dir) if os.path.isdir(d)],
        )

    # Duplicate snapshots in results/runs/
    if snaps:
        seen_eval_sig: dict[str, dict[str, Any]] = {}
        dup_snaps: list[str] = []
        partial_superseded: list[str] = []
        finished_by_data = {s.get("data_sig") for s in snaps if s.get("status") == "FINISHED" and s.get("data_sig")}
        for s in snaps:  # assumed newest-first
            esig = s.get("eval_sig") or ""
            dsig = s.get("data_sig") or ""
            if esig and esig in seen_eval_sig:
                dup_snaps.append(s["path"])
            elif esig:
                seen_eval_sig[esig] = s
            if s.get("status") != "FINISHED" and dsig and dsig in finished_by_data and s["path"] not in dup_snaps:
                partial_superseded.append(s["path"])
        if dup_snaps:
            _add_issue(
                code="duplicate_snapshots",
                severity="DUPLICATE",
                scope="results/runs/",
                detail=f"Có {len(dup_snaps)} snapshot trong results/runs/ trùng eval_sig 100% với bản mới hơn.",
                fix_hint="Dùng 'reset stale' hoặc 'clean-results' để giữ 1 bản duy nhất.",
                paths=dup_snaps,
            )
        if partial_superseded:
            _add_issue(
                code="partial_snapshots",
                severity="STALE",
                scope="results/runs/",
                detail=f"Có {len(partial_superseded)} snapshot PARTIAL cũ đã có bản FINISHED cùng data_sig thay thế.",
                fix_hint="Dùng 'reset stale' để xóa các bản PARTIAL dư thừa.",
                paths=partial_superseded,
            )

    # Ratio & dataset config drift check between split_ratios.json and config.json
    sr_meta = _read_json_safe(os.path.join(data_dir, "split_ratios.json"), default={}) or {}
    if cfg and sr_meta and isinstance(cfg.get("dataset"), dict):
        ds_cfg = cfg["dataset"]
        cfg_tr = float(ds_cfg.get("train_balance", 4.0))
        cfg_te = float(ds_cfg.get("test_balance", 1.0))
        cfg_seed = int(ds_cfg.get("seed", 42))
        sr_tr = sr_meta.get("train_balance")
        sr_te = sr_meta.get("test_balance")
        sr_seed = sr_meta.get("seed")
        drift_parts = []
        if sr_tr is not None and sr_te is not None and (float(sr_tr) != cfg_tr or float(sr_te) != cfg_te):
            drift_parts.append(f"tỷ lệ (Data Tr 1:{float(sr_tr):g}, Te 1:{float(sr_te):g} ≠ Config Tr 1:{cfg_tr:g}, Te 1:{cfg_te:g})")
        if sr_seed is not None and int(sr_seed) != cfg_seed:
            drift_parts.append(f"seed (Data={sr_seed} ≠ Config={cfg_seed})")
        if drift_parts:
            _add_issue(
                code="ratio_drift",
                severity="DRIFT",
                scope="Config vs Data",
                detail="Khác cấu hình lúc chia gần nhất: " + "; ".join(drift_parts) + ".",
                fix_hint="Chạy lại 'split' / 'telemetry' để đồng bộ cấu hình mới.",
                paths=[],
            )

    # VM bridge orphaned only if packed with Host pilot scripts that no longer exist (VMware-first toolkit packs have pilot_count == 0)
    vm_pack = os.path.join(vm_bridge_dir, "vm_pilot_package.zip")
    pack_meta = _read_json_safe(os.path.join(vm_bridge_dir, "pack_meta.json"), default={}) or {}
    packed_pilot_cnt = int(pack_meta.get("pilot_count") or 0)
    if os.path.isfile(vm_pack) and packed_pilot_cnt > 0 and not has_pilot and not has_clean_mf and not has_vm_sync:
        _add_issue(
            code="orphan_vm_bridge",
            severity="ORPHANED",
            scope="results/vm_bridge",
            detail="Có gói results/vm_bridge/vm_pilot_package.zip cũ (chứa pilot từ Host) nhưng trên Host không còn manifest_clean/pilot.",
            fix_hint="Dùng 'reset stale' để dọn gói VMware cũ.",
            paths=[vm_bridge_dir],
        )

    status_level = "CLEAN"
    if any(i["severity"] == "LEAK" for i in issues):
        status_level = "LEAK"
    elif any(i["severity"] in ("ORPHANED", "STALE") for i in issues):
        status_level = "STALE"
    elif issues:
        status_level = "ATTENTION"

    issue_codes = {i["code"] for i in issues}
    return {
        "status": status_level,
        "issues": issues,
        "issue_codes": issue_codes,
        "leak_overlap_count": leak_overlap_count,
        "stale_delete_paths": stale_delete_paths,
        "strip_tx_track_a": strip_tx_track_a,
        "total_reclaimable_bytes": sum(_path_size_bytes(p) for p in stale_delete_paths),
        "has_track_a_data": bool(has_clean_mf or has_raw or n_tr or stage2_files or has_vm_sync),
        "has_track_b_data": os.path.isfile(tel_jsonl_p) or os.path.isfile(tx_b_p) or has_tx_b_in_tx or has_tel_card,
    }


def render_hygiene_summary(console: Any, hygiene: dict[str, Any]) -> None:
    """Render concise status-driven Data Hygiene & Overwrite Policy panel inside cmd_status()."""
    issues = hygiene.get("issues") or []
    if not issues:
        console.print(Panel(
            "[bold green]✔ SỨC KHỎE DỮ LIỆU: ĐỒNG BỘ & SẠCH (0 trùng repo, 0 bản ghi mồ côi, 0 bản sao dư thừa)[/]\n"
            "[dim]• Quy tắc ghi đè: 'split' luôn xóa sạch tập chia cũ trước khi ghi; 'collect'/'telemetry' hỏi rõ Ghi đè vs Bổ sung; "
            "'train/detect' tự phát hiện snapshot trùng để ghi đè.[/]",
            border_style="green",
            box=box.ROUNDED,
        ))
        return

    tbl = Table(box=box.SIMPLE, header_style="bold yellow", padding=(0, 1), expand=True)
    tbl.add_column("Trạng thái", style="bold", width=13, no_wrap=True)
    tbl.add_column("Vùng dữ liệu", style="cyan", width=24)
    tbl.add_column("Phát hiện thực tế", style="white", overflow="fold")
    tbl.add_column("Cách xử lý", style="dim green", overflow="fold")

    sev_style = {
        "LEAK": "[bold red]⚠ LEAK[/]",
        "ORPHANED": "[bold red]✘ ORPHANED[/]",
        "STALE": "[bold yellow]↻ STALE[/]",
        "DUPLICATE": "[yellow]⧉ DUPLICATE[/]",
        "DRIFT": "[magenta]≈ RATIO[/]",
    }
    for it in issues:
        sz_tag = f" ({_fmt_bytes(it['size_bytes'])})" if it.get("size_bytes") else ""
        tbl.add_row(
            sev_style.get(it["severity"], it["severity"]),
            _esc(it["scope"]),
            _esc(it["detail"] + sz_tag),
            _esc(it["fix_hint"]),
        )
    console.print(Panel(
        tbl,
        title=f"[bold yellow]DATA HYGIENE · CẦN XỬ LÝ ({len(issues)} vấn đề | có thể giải phóng {_fmt_bytes(hygiene.get('total_reclaimable_bytes', 0))})[/]",
        border_style="yellow",
        box=box.ROUNDED,
    ))
    console.print(
        "[dim]➔ Gõ [bold yellow]reset stale[/] (hoặc [bold yellow]reset[/] ➔ chọn mục 1) để dọn tự động dữ liệu cũ/mồ côi/trùng theo status.[/]"
    )


def _strip_transactions_by_track(tx_path: str, remove_track: str, console: Any = None) -> int:
    """Remove only 'track_a' or 'fileless_telemetry' records from transactions.json without losing the other track."""
    data = _read_json_safe(tx_path, default=None)
    if not isinstance(data, list):
        return 0
    if remove_track == "track_a":
        kept = [r for r in data if isinstance(r, dict) and r.get("track") == "fileless_telemetry"]
    else:
        kept = [r for r in data if isinstance(r, dict) and r.get("track") != "fileless_telemetry"]
    removed = len(data) - len(kept)
    if removed <= 0:
        return 0
    if not kept:
        try:
            os.remove(tx_path)
            if console is not None:
                console.print(f"[bold green]✔ Đã xóa:[/] {tx_path} (không còn bản ghi nào sau khi lọc '{remove_track}')")
        except OSError:
            pass
        return removed
    with open(tx_path, "w", encoding="utf-8") as stream:
        json.dump(kept, stream, ensure_ascii=False)
    if console is not None:
        console.print(f"[bold green]✔ Đã lọc bỏ {removed:,} bản ghi '{remove_track}' khỏi[/] {tx_path} (còn {len(kept):,} bản ghi)")
    return removed


def preview_and_delete(
    console: Any,
    base_dir: str,
    label: str,
    targets: list[str],
    interactive: bool = True,
    post_action_note: str = "",
) -> int:
    """Show exact matched paths & total size before deletion (Next-Gen style)."""
    unique = sorted({os.path.abspath(p) for p in targets if p and os.path.exists(p)})
    if not unique and not post_action_note:
        console.print(f"[yellow]Không tìm thấy dữ liệu nào thuộc phạm vi '{_esc(label)}'.[/]")
        return 0

    tot_bytes = sum(_path_size_bytes(p) for p in unique)
    preview_lines = []
    for p in unique[:12]:
        rel = os.path.relpath(p, base_dir).replace("\\", "/")
        kind = "DIR" if os.path.isdir(p) else "FILE"
        preview_lines.append(f"  • [{kind}] [dim]{_esc(rel)}[/] ([magenta]{_fmt_bytes(_path_size_bytes(p))}[/])")
    if len(unique) > 12:
        preview_lines.append(f"  [dim]... và {len(unique) - 12} mục khác[/]")
    if post_action_note:
        preview_lines.append(f"  • [cyan]{_esc(post_action_note)}[/]")

    console.print(Panel(
        f"[bold yellow]Mục tiêu xử lý:[/] {_esc(label)}\n"
        f"[bold yellow]Số mục trên đĩa:[/] [cyan]{len(unique)}[/] ([magenta]{_fmt_bytes(tot_bytes)}[/])\n\n"
        + "\n".join(preview_lines),
        title="[bold red]Xem Trước Trước Khi Xóa / Dọn Dẹp[/]",
        box=box.ROUNDED,
        border_style="red",
    ))

    if interactive and sys_stdin_isatty():
        if not Confirm.ask(f"[bold red]Xác nhận xóa / làm sạch '{label}'?[/]", default=False):
            console.print("[dim]Đã hủy thao tác.[/]")
            return -1

    deleted = 0
    for p in unique:
        try:
            if os.path.isdir(p):
                shutil.rmtree(p, ignore_errors=True)
            elif os.path.isfile(p):
                os.remove(p)
            deleted += 1
        except Exception as exc:
            console.print(f"[bold red]✘ Lỗi xóa {_esc(p)}:[/] {_esc(str(exc))}")
    if deleted:
        console.print(f"[bold green]✔ Đã xóa {deleted} mục (giải phóng {_fmt_bytes(tot_bytes)}).[/]")
    return deleted


def sys_stdin_isatty() -> bool:
    import sys
    return bool(sys.stdin.isatty())


def guard_stage_overwrite(
    console: Any,
    stage_label: str,
    existing_items: list[tuple[str, str]],
    status_hint: str = "",
    interactive: bool = True,
    allow_append: bool = True,
    clean_callback: Optional[Callable[[], None]] = None,
) -> str:
    """Status-aware overwrite guard before running collect/clean/split/telemetry.

    Returns 'overwrite', 'append', or 'cancel'.
    """
    present = [(lbl, p) for lbl, p in existing_items if p and os.path.exists(p)]
    if not present or not interactive or not sys_stdin_isatty():
        return "append" if allow_append else "overwrite"

    lines = []
    for lbl, p in present[:8]:
        lines.append(f"  • [white]{_esc(lbl)}[/]: [dim]{_esc(os.path.basename(p))}[/] ([magenta]{_fmt_bytes(_path_size_bytes(p))}[/])")
    status_row = f"\n[yellow]Trạng thái hiện tại:[/] {_esc(status_hint)}\n" if status_hint else "\n"
    opts = (
        "  [bold red]1[/] : [bold white]Ghi đè sạch[/] — Xóa dữ liệu cũ của bước này trước khi chạy mới (tránh trùng/lẫn dữ liệu)\n"
        + ("  [bold cyan]2[/] : [bold white]Giữ cũ & Chạy tiếp/Bổ sung[/] — Cập nhật đè trùng khóa/SHA-256\n" if allow_append else "")
        + "  [dim]0 : Hủy thao tác[/]"
    )
    console.print(Panel(
        f"[bold yellow]Phát hiện dữ liệu hiện có trước khi chạy [white]{_esc(stage_label)}[/]:[/]\n"
        + "\n".join(lines)
        + status_row
        + "\n"
        + opts,
        title="[bold yellow]Kiểm Soát Ghi Đè Theo Status (Overwrite Guard)[/]",
        box=box.ROUNDED,
        border_style="yellow",
    ))
    choices = ["0", "1", "2"] if allow_append else ["0", "1"]
    pick = Prompt.ask("Chọn hướng xử lý", choices=choices, default="1").strip()
    if pick == "0":
        console.print(f"[dim]Đã hủy {stage_label}.[/]")
        return "cancel"
    if pick == "1":
        for _, p in present:
            try:
                if os.path.isdir(p):
                    shutil.rmtree(p, ignore_errors=True)
                elif os.path.isfile(p):
                    os.remove(p)
            except Exception:
                pass
        if clean_callback is not None:
            clean_callback()
        console.print(f"[green]✔ Đã dọn dữ liệu cũ trước khi {stage_label}.[/]")
        return "overwrite"
    return "append"


def cleanup_workspace_scope(
    scope: str,
    console: Any,
    base_dir: str,
    data_dir: str,
    raw_dir: str,
    clean_dir: str,
    splits_dir: str,
    results_dir: str,
    eval_dir: str,
    kaggle_res_dir: str,
    runs_dir: str,
    vm_bridge_dir: str,
    vm_pulled_dir: str,
    hygiene: Optional[dict[str, Any]] = None,
    interactive: bool = True,
    keep_runs: Optional[bool] = None,
    meta_paths: Optional[dict[str, str]] = None,
) -> dict[str, Any]:
    """Execute previewed, status-aware data/results cleanup for the selected scope."""
    scope = scope.strip().lower()
    raw_paths = [
        raw_dir,
        os.path.join(data_dir, "malicious_raw"),
        os.path.join(data_dir, "benign_raw.zip"),
    ]
    clean_paths = [
        clean_dir,
        os.path.join(data_dir, "benign"),
        os.path.join(data_dir, "malicious"),
        os.path.join(data_dir, "manifest_clean.jsonl"),
        os.path.join(data_dir, "DATA_CARD.md"),
        os.path.join(data_dir, "parse_index.jsonl"),
    ]
    split_paths = [
        splits_dir,
        os.path.join(data_dir, "archives"),
        os.path.join(data_dir, "manifest_train.jsonl"),
        os.path.join(data_dir, "manifest_val.jsonl"),
        os.path.join(data_dir, "manifest_test.jsonl"),
        os.path.join(data_dir, "manifest_pilot.jsonl"),
        os.path.join(data_dir, "SPLIT_SUMMARY.md"),
        os.path.join(data_dir, "split_ratios.json"),
    ]
    stage2_paths = [
        os.path.join(data_dir, "obfuscated"),
        os.path.join(data_dir, "obfuscated_results.zip"),
        os.path.join(data_dir, "features.csv"),
        os.path.join(data_dir, "deob_timings.csv"),
        os.path.join(data_dir, "deob_telemetry_timings.csv"),
        os.path.join(data_dir, "_kaggle_dataset"),
        vm_bridge_dir,
        vm_pulled_dir,
        os.path.join(results_dir, "vm_pilot_package.zip"),
    ]
    track_b_paths = [
        os.path.join(data_dir, "telemetry_corpus.jsonl"),
        os.path.join(data_dir, "TELEMETRY_CARD.md"),
        os.path.join(data_dir, "transactions_track_b.json"),
        os.path.join(data_dir, "telemetry_meta.json"),
    ]
    active_eval_paths = [
        eval_dir,
        kaggle_res_dir,
        os.path.join(results_dir, "sessions"),
        os.path.join(results_dir, "deobfuscated"),
    ]
    tx_json = os.path.join(data_dir, "transactions.json")

    strip_mode = ""
    targets: list[str] = []
    label = scope
    post_note = ""

    if scope == "stale":
        hyg = hygiene or inspect_data_hygiene(
            base_dir=base_dir,
            data_dir=data_dir,
            splits_dir=splits_dir,
            eval_dir=eval_dir,
            kaggle_res_dir=kaggle_res_dir,
            runs_dir=runs_dir,
            vm_bridge_dir=vm_bridge_dir,
            vm_pulled_dir=vm_pulled_dir,
        )
        targets = list(hyg.get("stale_delete_paths") or [])
        if hyg.get("strip_tx_track_a"):
            strip_mode = "track_a"
            post_note = "Lọc bỏ bản ghi Track A cũ/mồ côi khỏi data/transactions.json (giữ Track B)."
        label = "Dữ liệu Cũ / Mồ côi / Trùng / Rò rỉ theo Status (Smart Stale Clean)"
    elif scope == "raw":
        targets = raw_paths
        label = "Dữ liệu thô (benign_raw / malicious_raw)"
    elif scope == "clean":
        targets = clean_paths
        label = "Dữ liệu sạch Track A (benign_clean / manifest_clean / DATA_CARD)"
    elif scope == "splits":
        targets = split_paths
        label = "Tập chia Track A (data/splits & manifest_train/val/test/pilot)"
    elif scope == "stage2":
        targets = stage2_paths
        strip_mode = "track_a"
        label = "Stage 2 & VM Bridge (obfuscated*, features.csv, _kaggle_dataset, vm_*)"
        post_note = "Lọc bỏ bản ghi Track A khỏi data/transactions.json (giữ Track B)."
    elif scope == "track_a":
        targets = raw_paths + clean_paths + split_paths + stage2_paths + active_eval_paths
        strip_mode = "track_a"
        label = "Toàn bộ Track A + Eval cũ (giữ Track B & Archive Snapshots trong runs/)"
        post_note = "Lọc bỏ bản ghi Track A khỏi data/transactions.json (giữ Track B)."
    elif scope == "track_b":
        targets = track_b_paths
        strip_mode = "fileless_telemetry"
        label = "Toàn bộ Track B (telemetry_corpus, TELEMETRY_CARD, transactions_track_b)"
        post_note = "Lọc bỏ bản ghi Track B khỏi data/transactions.json (giữ Track A nếu có)."
    elif scope == "all":
        targets = raw_paths + clean_paths + split_paths + stage2_paths + track_b_paths + [tx_json] + active_eval_paths
        if keep_runs is None and interactive and sys_stdin_isatty() and os.path.isdir(runs_dir) and any(os.scandir(runs_dir)):
            keep_runs = Confirm.ask(
                "Giữ lại Archive Snapshots trong [cyan]results/runs/[/] (chỉ xóa data/ và workspace đang chạy)?",
                default=False,
            )
        if keep_runs is False:
            targets.append(runs_dir)
        label = "TOÀN BỘ Dữ liệu data/ & Kết quả" + (" (giữ runs/)" if keep_runs else " (sạch 100%)")
    else:
        if console is not None:
            console.print(f"[bold yellow]⚠ Phạm vi reset không hợp lệ: '{_esc(scope)}'. Hỗ trợ: stale, track_a, track_b, stage2, raw, clean, splits, all.[/]")
        return {"deleted": 0, "stripped": 0}

    # Include metadata files when deleting full scopes
    meta_map = meta_paths or {}
    if scope in ("track_a", "all") and meta_map:
        for k in ("stage1", "pack", "vm_sync"):
            if meta_map.get(k):
                targets.append(meta_map[k])
    elif scope == "stage2" and meta_map:
        for k in ("pack", "vm_sync"):
            if meta_map.get(k):
                targets.append(meta_map[k])

    deleted = preview_and_delete(
        console=console,
        base_dir=base_dir,
        label=label,
        targets=targets,
        interactive=interactive,
        post_action_note=post_note,
    )
    stripped = 0
    if strip_mode and deleted >= 0 and (deleted > 0 or not targets) and os.path.isfile(tx_json):
        stripped = _strip_transactions_by_track(tx_json, strip_mode, console=console)

    # Recreate expected empty container directories after full/eval wipe
    for ensure_dir in (eval_dir, kaggle_res_dir, vm_pulled_dir, vm_bridge_dir, runs_dir):
        os.makedirs(ensure_dir, exist_ok=True)

    # Prune stale keys from stage1_meta.json when deleting sub-stages partially
    s1_path = meta_map.get("stage1", "")
    if deleted >= 0 and s1_path and os.path.isfile(s1_path) and scope in ("raw", "clean", "splits"):
        s1 = _read_json_safe(s1_path, default={})
        if isinstance(s1, dict):
            key_groups = {
                "raw": ("raw_ts", "raw_updated_at", "raw_count", "raw_zip_sha256"),
                "clean": ("clean_ts", "clean_updated_at", "clean_raw_ts", "clean_count", "manifest_clean_sha256"),
                "splits": ("split_ts", "split_updated_at", "split_clean_sha256", "pilot_sig", "train_count", "val_count", "test_count", "pilot_count"),
            }
            for k in key_groups.get(scope, ()):
                s1.pop(k, None)
            with open(s1_path, "w", encoding="utf-8") as stream:
                json.dump(s1, stream, ensure_ascii=False, indent=2)

    return {"deleted": deleted, "stripped": stripped}

