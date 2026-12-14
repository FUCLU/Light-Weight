import csv
import hashlib
import json
import os
import pathlib
import re
import shutil
import sys
import zipfile

BASE = pathlib.Path(__file__).resolve().parent.parent
DATA_DIR = BASE / "data"
PULLED_DIR = BASE / "results" / "vm_pulled"
KAGGLE_DS_DIR = DATA_DIR / "_kaggle_dataset"
SYNC_META_PATH = PULLED_DIR / "vm_sync_meta.json"
PACK_META_PATH = BASE / "results" / "vm_bridge" / "pack_meta.json"

OFFENSIVE_REPO_RE = re.compile(
    r"(empire|poshc2|powertools|powersploit|nishang|fuzzysecurity/powershell-suite|powerupsql|rasta-mouse/sherlock|domainpasswordspray)",
    re.IGNORECASE,
)


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fp:
        for chunk in iter(lambda: fp.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def is_offensive_benign(obj: dict) -> bool:
    if str(obj.get("category") or "").lower() != "benign":
        return False
    repo = str(obj.get("repo") or "")
    return bool(OFFENSIVE_REPO_RE.search(repo))


def main() -> None:
    # 1. Collect all offensive benign stems + SHAs from split manifests & clean manifest
    bad_stems: set[str] = set()
    bad_shas: set[str] = set()
    mal_shas: set[str] = set()
    for part in ("train", "val", "test", "pilot", "clean"):
        mf = DATA_DIR / f"manifest_{part}.jsonl"
        if not mf.is_file():
            continue
        for line in mf.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if not s:
                continue
            obj = json.loads(s)
            if str(obj.get("category") or "").lower() == "malicious" and obj.get("sha256"):
                mal_shas.add(str(obj["sha256"]))

    def _should_drop(obj: dict) -> bool:
        if is_offensive_benign(obj):
            return True
        if str(obj.get("category") or "").lower() == "benign" and str(obj.get("sha256") or "") in mal_shas:
            return True
        return False

    for part in ("train", "val", "test", "pilot", "clean"):
        mf = DATA_DIR / f"manifest_{part}.jsonl"
        if not mf.is_file():
            continue
        for line in mf.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if not s:
                continue
            obj = json.loads(s)
            if _should_drop(obj):
                if obj.get("sha256"):
                    bad_shas.add(str(obj["sha256"]))
                for k in ("split_path", "clean_path"):
                    if obj.get(k):
                        bad_stems.add(pathlib.Path(str(obj[k]).replace("\\", "/")).stem)

    print(f"Identified bad offensive benign stems: {len(bad_stems)}, unique shas: {len(bad_shas)}")

    # 2. Filter manifest_*.jsonl in data/ and results/vm_pulled/
    for target_dir in (DATA_DIR, PULLED_DIR):
        for part in ("clean", "train", "val", "test", "pilot"):
            mf = target_dir / f"manifest_{part}.jsonl"
            if not mf.is_file():
                continue
            kept_lines = []
            removed = 0
            for line in mf.read_text(encoding="utf-8").splitlines():
                s = line.strip()
                if not s:
                    continue
                obj = json.loads(s)
                if _should_drop(obj):
                    removed += 1
                    continue
                kept_lines.append(json.dumps(obj, ensure_ascii=False))
            mf.write_text("\n".join(kept_lines) + ("\n" if kept_lines else ""), encoding="utf-8")
            print(f"[{target_dir.name}] manifest_{part}.jsonl: kept={len(kept_lines)}, removed={removed}")

    # 3. Filter features.csv in data/ and results/vm_pulled/
    for target_dir in (DATA_DIR, PULLED_DIR):
        fcsv = target_dir / "features.csv"
        if not fcsv.is_file():
            continue
        tmp = target_dir / "features.csv.tmp"
        kept_rows = 0
        removed_rows = 0
        with fcsv.open("r", encoding="utf-8", newline="") as fin, tmp.open("w", encoding="utf-8", newline="") as fout:
            reader = csv.reader(fin)
            writer = csv.writer(fout)
            header = next(reader)
            writer.writerow(header)
            for row in reader:
                if row and row[0].strip() in bad_stems:
                    removed_rows += 1
                    continue
                writer.writerow(row)
                kept_rows += 1
        os.replace(tmp, fcsv)
        print(f"[{target_dir.name}] features.csv: kept={kept_rows}, removed={removed_rows}")

    # 4. Filter deob_timings.csv in data/ and results/vm_pulled/
    for target_dir in (DATA_DIR, PULLED_DIR):
        tcsv = target_dir / "deob_timings.csv"
        if not tcsv.is_file():
            continue
        tmp = target_dir / "deob_timings.csv.tmp"
        kept_rows = 0
        removed_rows = 0
        with tcsv.open("r", encoding="utf-8", newline="") as fin, tmp.open("w", encoding="utf-8", newline="") as fout:
            reader = csv.reader(fin)
            writer = csv.writer(fout)
            header = next(reader)
            writer.writerow(header)
            for row in reader:
                if row and row[0].strip() in bad_stems:
                    removed_rows += 1
                    continue
                writer.writerow(row)
                kept_rows += 1
        os.replace(tmp, tcsv)
        print(f"[{target_dir.name}] deob_timings.csv: kept={kept_rows}, removed={removed_rows}")

    # 5. Filter transactions.json in data/ and results/vm_pulled/
    scheme_suffixes = ("_S1_token", "_S2_encoding", "_S3_launcher", "_S4_multilayer")
    for target_dir in (DATA_DIR, PULLED_DIR):
        txp = target_dir / "transactions.json"
        if not txp.is_file():
            continue
        records = json.loads(txp.read_text(encoding="utf-8"))
        kept_tx = []
        removed_tx = 0
        for rec in records:
            if rec.get("track") == "fileless_telemetry":
                if is_offensive_benign(rec):
                    removed_tx += 1
                    continue
            else:
                if str(rec.get("category") or "").lower() == "benign":
                    rid = str(rec.get("id") or "")
                    base_id = rid
                    for suf in scheme_suffixes:
                        if rid.endswith(suf):
                            base_id = rid[: -len(suf)]
                            break
                    if base_id in bad_stems:
                        removed_tx += 1
                        continue
            kept_tx.append(rec)
        tmp = target_dir / "transactions.json.tmp"
        tmp.write_text(json.dumps(kept_tx, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, txp)
        print(f"[{target_dir.name}] transactions.json: kept={len(kept_tx)}, removed={removed_tx}")

    # 6. Filter data/obfuscated_results.zip (remove data/obfuscated/benign/<bad_stem>/...)
    obf_zip = DATA_DIR / "obfuscated_results.zip"
    if obf_zip.is_file():
        tmp_zip = DATA_DIR / "obfuscated_results.zip.tmp"
        kept_z = 0
        removed_z = 0
        with zipfile.ZipFile(obf_zip, "r") as zin, zipfile.ZipFile(
            tmp_zip, "w", compression=zipfile.ZIP_DEFLATED
        ) as zout:
            for info in zin.infolist():
                norm = info.filename.replace("\\", "/")
                parts = norm.split("/")
                # e.g. data/obfuscated/benign/<stem>/...
                is_bad_zip = False
                if "benign" in parts:
                    b_idx = parts.index("benign")
                    if b_idx + 1 < len(parts) and parts[b_idx + 1] in bad_stems:
                        is_bad_zip = True
                if is_bad_zip:
                    removed_z += 1
                    continue
                zout.writestr(info, zin.read(info.filename))
                kept_z += 1
        os.replace(tmp_zip, obf_zip)
        print(f"[data] obfuscated_results.zip: kept_entries={kept_z}, removed_entries={removed_z}")

    # 7. Sync _kaggle_dataset cache
    if KAGGLE_DS_DIR.is_dir():
        for fn in ("features.csv", "manifest_clean.jsonl"):
            src = DATA_DIR / fn
            dst = KAGGLE_DS_DIR / fn
            if src.is_file():
                shutil.copy2(src, dst)
        print("[_kaggle_dataset] Synced features.csv & manifest_clean.jsonl")

    # 8. Update pilot_sig & SHA-256 hashes in vm_sync_meta.json (and pack_meta.json)
    sys.path.insert(0, str(BASE))
    import cli as lw_cli

    fp_info = lw_cli._compute_active_input_fingerprint()
    if SYNC_META_PATH.is_file():
        smeta = json.loads(SYNC_META_PATH.read_text(encoding="utf-8"))
        smeta["pilot_sig"] = fp_info.get("pilot_sig", "")
        smeta["obf_zip_sha256"] = fp_info.get("obf_zip_sha256", "")
        smeta["features_sha256"] = fp_info.get("features_sha256", "")
        smeta["transactions_sha256"] = sha256_file(DATA_DIR / "transactions.json")
        SYNC_META_PATH.write_text(json.dumps(smeta, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"[vm_sync_meta.json] Updated pilot_sig={smeta['pilot_sig']}")

    # 9. Verify data_hygiene & _compute_next_step_hint
    from src.data_hygiene import inspect_data_hygiene

    cfg = lw_cli.load_config()
    pipe_state = lw_cli._inspect_active_pipeline_state(cfg)
    snaps = lw_cli._discover_run_snapshots(auto_seed_legacy=True)
    hygiene = inspect_data_hygiene(
        base_dir=str(BASE),
        data_dir=str(DATA_DIR),
        splits_dir=str(DATA_DIR / "splits"),
        eval_dir=str(BASE / "results" / "evaluation"),
        kaggle_res_dir=str(BASE / "results" / "kaggle"),
        runs_dir=str(BASE / "results" / "runs"),
        vm_bridge_dir=str(BASE / "results" / "vm_bridge"),
        vm_pulled_dir=str(PULLED_DIR),
        pipe_state=pipe_state,
        snaps=snaps,
        cfg=cfg,
    )
    print("HYGIENE STATUS:", hygiene["status"], "LEAK:", hygiene["leak_overlap_count"], "ISSUES:", [i["code"] for i in hygiene["issues"]])
    title, body, next_cmd, _ = lw_cli._compute_next_step_hint(cfg)
    print("NEXT STEP HINT:", title, "| next_cmd=", next_cmd)


if __name__ == "__main__":
    main()
