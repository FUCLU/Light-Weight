"""Split Track A CCS '19 PowerShell scripts into leak-free train/val/test/pilot sets.

Splits strictly at the two-class level ('benign' vs 'malicious', no 2x2 grid) with:
  1. Strict zero benign repository overlap across train (70%), val (15%), and test (15%).
  2. Balanced repository diversity across splits (prevents val/test repo starvation).
  3. Canonical fork-family + module grouping for malicious frameworks (Empire/Nishang/PowerSploit)
     so every split covers multiple frameworks without leaking modules between train and test.
  4. Balanced 1:1 benign:malicious pilot subset stratified across train/val/test for Stage 2 VMware.
"""

import argparse
import json
import random
import shutil
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from tqdm import tqdm


def _canon_malicious_family(repo: str) -> str:
    """Merge closely related framework forks under a single canonical family label."""
    low = (repo or "unknown").lower()
    if "empire" in low:
        return "framework:empire"
    if "nishang" in low:
        return "framework:nishang"
    if "powersploit" in low:
        return "framework:powersploit"
    if "powershell-suite" in low:
        return "framework:ps-suite"
    if "powerupsql" in low:
        return "framework:powerupsql"
    return f"repo:{low}"


def build_group_key(rec: dict, is_malicious: bool, repo_size: int) -> str:
    """Build leak-free group key for benign repos and malicious framework modules."""
    repo = str(rec.get("repo") or "unknown")
    if not is_malicious:
        # Group strictly by whole repository so benign repos never leak across splits
        return repo.split("#", 1)[0]

    family = _canon_malicious_family(repo)
    if repo_size < 15 or "#" in repo:
        return repo if "#" in repo else family

    rel_parts = [p for p in Path(str(rec.get("rel_path", ""))).parts[:-1] if p]
    # Normalize Empire module paths (both EmpireProject & BC-SECURITY use module_source/<cat>)
    if "module_source" in [p.lower() for p in rel_parts]:
        idx = [p.lower() for p in rel_parts].index("module_source")
        mod_parts = rel_parts[idx + 1 : idx + 3]
        if mod_parts:
            return f"{family}::{'/'.join(mod_parts).lower()}"
    if rel_parts:
        return f"{family}::{rel_parts[0].lower()}"

    stable_id = str(rec.get("sha256") or rec.get("id") or "")
    bucket = int(stable_id[:4], 16) % max(2, repo_size // 12) if stable_id else 0
    return f"{family}#c{bucket}"


def cap_per_repo(
    repo_groups: dict[str, list[dict]],
    max_per_repo: int,
    seed: int,
) -> dict[str, list[dict]]:
    """Cap oversized repos/groups so a single source cannot dominate train, val, or test."""
    if max_per_repo <= 0:
        return repo_groups
    rng = random.Random(seed)
    capped: dict[str, list[dict]] = {}
    for repo, recs in repo_groups.items():
        if len(recs) > max_per_repo:
            copy_recs = list(recs)
            rng.shuffle(copy_recs)
            capped[repo] = copy_recs[:max_per_repo]
        else:
            capped[repo] = list(recs)
    return capped


def sample_round_robin_by_repo(recs: list[dict], target_n: int, seed: int) -> list[dict]:
    """Downsample records to target_n while maximizing repository/group diversity."""
    if target_n <= 0 or len(recs) <= target_n:
        return list(recs)
    rng = random.Random(seed)
    by_repo: dict[str, list[dict]] = defaultdict(list)
    for r in recs:
        by_repo[str(r.get("repo") or "unknown")].append(r)
    repo_keys = list(by_repo.keys())
    rng.shuffle(repo_keys)
    for k in repo_keys:
        rng.shuffle(by_repo[k])

    selected: list[dict] = []
    while len(selected) < target_n and repo_keys:
        next_keys = []
        for k in repo_keys:
            if by_repo[k] and len(selected) < target_n:
                selected.append(by_repo[k].pop())
            if by_repo[k]:
                next_keys.append(k)
        repo_keys = next_keys
    return selected


def assign_repos_balanced(
    repo_groups: dict[str, list[dict]],
    ratios: dict[str, float],
    seed: int,
) -> dict[str, list[dict]]:
    """Assign whole groups to splits matching both sample counts and repo diversity."""
    rng = random.Random(seed)
    items = list(repo_groups.items())
    rng.shuffle(items)
    items.sort(key=lambda kv: len(kv[1]), reverse=True)

    total_samples = sum(len(v) for _, v in items)
    total_groups = len(items)
    t_samples = {k: max(total_samples * r, 1.0) for k, r in ratios.items()}
    t_groups = {k: max(total_groups * r, 1.0) for k, r in ratios.items()}

    assigned: dict[str, list[dict]] = {k: [] for k in ratios}
    g_counts: dict[str, int] = {k: 0 for k in ratios}

    for _group_key, recs in items:
        best_split = max(
            ratios.keys(),
            key=lambda s: (
                0.65 * (t_samples[s] - len(assigned[s])) / t_samples[s]
                + 0.35 * (t_groups[s] - g_counts[s]) / t_groups[s]
            ),
        )
        assigned[best_split].extend(recs)
        g_counts[best_split] += 1

    return assigned


def _stratified_pilot_pick(
    all_splits: dict[str, list[dict]],
    cat: str,
    target_n: int,
    seed: int,
) -> list[dict]:
    """Select balanced repo-diverse pilot records stratified across test (40%), train (40%), val (20%)."""
    split_quotas = [
        ("test", max(1, int(round(target_n * 0.40)))),
        ("train", max(1, int(round(target_n * 0.40)))),
        ("val", max(1, target_n - 2 * max(1, int(round(target_n * 0.40))))),
    ]
    picked: list[dict] = []
    picked_ids: set[str] = set()
    for sp, q in split_quotas:
        pool = [r for r in all_splits[sp] if r.get("category", "benign") == cat]
        chosen = sample_round_robin_by_repo(pool, q, seed=seed + hash((sp, cat)) % 997)
        for r in chosen:
            key = str(r.get("sha256") or r.get("clean_path") or r.get("id"))
            if key not in picked_ids:
                picked_ids.add(key)
                picked.append(r)
    if len(picked) < target_n:
        rem = [
            r for sp in ("test", "val", "train")
            for r in all_splits[sp]
            if r.get("category", "benign") == cat
            and str(r.get("sha256") or r.get("clean_path") or r.get("id")) not in picked_ids
        ]
        picked.extend(sample_round_robin_by_repo(rem, target_n - len(picked), seed=seed + 77))
    return picked[:target_n]


def main() -> None:
    parser = argparse.ArgumentParser(description="Create leak-free Track A CCS '19 train/val/test/pilot splits")
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--splits-dir", default="data/splits")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--pilot-size", type=int, default=200)
    parser.add_argument("--max-per-repo", type=int, default=80, help="Cap max scripts per repo (0 = unlimited)")
    parser.add_argument(
        "--train-balance",
        type=float,
        default=None,
        help="Benign per 1 Malicious for train (& synced to val; default 4.0, 0 = keep all capped benign)",
    )
    parser.add_argument(
        "--val-balance",
        type=float,
        default=None,
        help="Optional override for val (defaults to --train-balance so val syncs automatically)",
    )
    parser.add_argument(
        "--test-balance",
        type=float,
        default=1.0,
        help="Benign per 1 Malicious for test (default 1.0 = 1:1 per Paper Table 6, 0 = keep all capped benign)",
    )
    parser.add_argument(
        "--balance-ratio",
        type=float,
        default=None,
        help="Legacy alias for --train-balance",
    )
    parser.add_argument("--archive-malicious", action="store_true", help="Archive malicious splits into data/archives/")
    args = parser.parse_args()

    train_bal = args.train_balance if args.train_balance is not None else (args.balance_ratio if args.balance_ratio is not None else 4.0)
    val_bal = args.val_balance if args.val_balance is not None else train_bal
    test_bal = args.test_balance

    data_dir = Path(args.data_dir)
    manifest_path = data_dir / "manifest_clean.jsonl"
    if not manifest_path.exists():
        legacy = data_dir / "benign_clean" / "manifest_clean.jsonl"
        manifest_path = legacy if legacy.exists() else manifest_path
    if not manifest_path.exists():
        raise SystemExit(f"Khong tim thay {manifest_path}. Hay chay clean_benign.py truoc.")

    records = [json.loads(ln) for ln in manifest_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not records:
        raise SystemExit("Tap du lieu sach dang rong.")

    splits_dir = Path(args.splits_dir)
    for stale_top in (
        data_dir / "manifest_train.jsonl",
        data_dir / "manifest_val.jsonl",
        data_dir / "manifest_test.jsonl",
        data_dir / "manifest_pilot.jsonl",
        data_dir / "SPLIT_SUMMARY.md",
    ):
        if stale_top.exists():
            try:
                stale_top.unlink()
            except OSError:
                pass
    for split_name in ["train", "val", "test", "pilot"]:
        out_dir = splits_dir / split_name
        if out_dir.exists():
            shutil.rmtree(out_dir, ignore_errors=True)
        out_dir.mkdir(parents=True, exist_ok=True)

    # Group strictly by category ('benign' / 'malicious') — NO 2x2 cell split
    by_cat: dict[str, list[dict]] = defaultdict(list)
    repo_totals: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for rec in records:
        cat = rec.get("category", "benign")
        by_cat[cat].append(rec)
        repo_totals[cat][str(rec.get("repo") or "unknown").split("#", 1)[0]] += 1

    ratios = {"train": 0.70, "val": 0.15, "test": 0.15}
    raw_cat_splits: dict[str, dict[str, list[dict]]] = {}
    ben_overlap_total = 0
    mal_group_overlap_total = 0

    for cat, cat_recs in sorted(by_cat.items()):
        is_mal = cat == "malicious"
        repo_groups: dict[str, list[dict]] = defaultdict(list)
        for r in cat_recs:
            raw_repo = str(r.get("repo") or "unknown").split("#", 1)[0]
            gkey = build_group_key(r, is_mal, repo_totals[cat][raw_repo])
            r["group_key"] = gkey
            repo_groups[gkey].append(r)

        if args.max_per_repo > 0:
            cap_val = args.max_per_repo if not is_mal else max(40, args.max_per_repo // 2)
            repo_groups = cap_per_repo(repo_groups, cap_val, seed=args.seed + (13 if is_mal else 0))

        cat_splits = assign_repos_balanced(repo_groups, ratios, seed=args.seed + (7 if is_mal else 0))
        g_sets = {s: {str(r.get("group_key") or r.get("repo") or "unknown") for r in cat_splits[s]} for s in ratios}
        ov = len((g_sets["train"] & g_sets["val"]) | (g_sets["train"] & g_sets["test"]) | (g_sets["val"] & g_sets["test"]))
        if is_mal:
            mal_group_overlap_total += ov
        else:
            ben_overlap_total += ov
        raw_cat_splits[cat] = cat_splits

    # Apply per-split benign:malicious ratio (synced Train/Val vs balanced Test)
    split_bal_targets = {"train": train_bal, "val": val_bal, "test": test_bal}
    if "benign" in raw_cat_splits and "malicious" in raw_cat_splits:
        for sp_idx, (sp, sp_ratio) in enumerate(split_bal_targets.items()):
            mal_n = len(raw_cat_splits["malicious"][sp])
            if sp_ratio > 0 and mal_n > 0:
                target_ben = max(1, int(round(mal_n * sp_ratio)))
                raw_cat_splits["benign"][sp] = sample_round_robin_by_repo(
                    raw_cat_splits["benign"][sp], target_ben, seed=args.seed + 19 + sp_idx
                )

    all_splits: dict[str, list[dict]] = {"train": [], "val": [], "test": []}
    summary_rows: list[str] = []

    for cat, cat_splits in sorted(raw_cat_splits.items()):
        total_kept = sum(len(cat_splits[s]) for s in ratios)
        for split_name in ["train", "val", "test"]:
            out_dir = splits_dir / split_name / cat
            out_dir.mkdir(parents=True, exist_ok=True)
            copied = 0
            u_groups = set()
            for rec in tqdm(cat_splits[split_name], desc=f"Copy {split_name}/{cat}", unit="file"):
                src = Path(rec["clean_path"])
                if not src.exists():
                    continue
                dst = out_dir / src.name
                try:
                    shutil.copy2(src, dst)
                except OSError:
                    continue
                new_rec = dict(rec)
                new_rec["split"] = split_name
                new_rec["split_path"] = str(dst)
                all_splits[split_name].append(new_rec)
                u_groups.add(str(rec.get("group_key") or rec.get("repo") or "unknown"))
                copied += 1

            pct = copied * 100.0 / max(total_kept, 1)
            summary_rows.append(f"| {cat} | {split_name} | {copied} | {pct:.1f}% | {len(u_groups)} |")

    for split_name in ["train", "val", "test"]:
        mf = splits_dir / split_name / f"manifest_{split_name}.jsonl"
        lines = [json.dumps(r, ensure_ascii=False) for r in all_splits[split_name]]
        mf.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")

    # Balanced 1:1 pilot subset (benign vs malicious) stratified across test/train/val
    half_pilot = max(1, args.pilot_size // 2)
    pilot_ben = _stratified_pilot_pick(all_splits, "benign", half_pilot, seed=args.seed + 1)
    pilot_mal = _stratified_pilot_pick(all_splits, "malicious", args.pilot_size - len(pilot_ben), seed=args.seed + 2)
    pilot_lines: list[str] = []
    for cat_lbl, subset in (("benign", pilot_ben), ("malicious", pilot_mal)):
        out_dir = splits_dir / "pilot" / cat_lbl
        out_dir.mkdir(parents=True, exist_ok=True)
        for rec in subset:
            src = Path(rec["clean_path"])
            if not src.exists():
                continue
            dst = out_dir / src.name
            try:
                shutil.copy2(src, dst)
            except OSError:
                continue
            new_rec = dict(rec)
            new_rec["pilot_path"] = str(dst)
            pilot_lines.append(json.dumps(new_rec, ensure_ascii=False))

    (splits_dir / "pilot" / "manifest_pilot.jsonl").write_text(
        "\n".join(pilot_lines) + ("\n" if pilot_lines else ""), encoding="utf-8"
    )

    if args.archive_malicious:
        arch_dir = data_dir / "archives"
        arch_dir.mkdir(parents=True, exist_ok=True)
        mal_zip = arch_dir / "malicious_splits.zip"
        with zipfile.ZipFile(mal_zip, "w", zipfile.ZIP_DEFLATED) as zf:
            for p in splits_dir.rglob("*.ps1"):
                if "malicious" in p.parts:
                    zf.write(p, p.relative_to(data_dir))
        print(f"[+] Archived malicious splits -> {mal_zip}")

    split_totals = {
        s: (
            sum(1 for r in all_splits[s] if r.get("category") == "benign"),
            sum(1 for r in all_splits[s] if r.get("category") == "malicious"),
        )
        for s in ["train", "val", "test"]
    }
    ben_repo_counts = {
        s: len({str(r.get("repo") or "").split("#", 1)[0] for r in all_splits[s] if r.get("category") == "benign"})
        for s in ["train", "val", "test"]
    }
    mal_fw_counts = {
        s: dict(Counter(_canon_malicious_family(str(r.get("repo") or "")) for r in all_splits[s] if r.get("category") == "malicious"))
        for s in ["train", "val", "test"]
    }

    # Save active split ratio metadata so Track B / cli / report automatically sync
    track_b_train_sync = 1.0 if 0 < train_bal <= 1.0 else (min(train_bal, 2.0) if train_bal > 0 else 1.5)
    split_ratios_meta = {
        "train_balance": train_bal,
        "val_balance": val_bal,
        "test_balance": test_bal,
        "pilot_balance": 1.0,
        "track_b_train_balance": track_b_train_sync,
        "track_b_test_balance": test_bal if test_bal > 0 else 1.0,
        "max_per_repo": args.max_per_repo,
        "seed": args.seed,
        "counts": {s: {"benign": split_totals[s][0], "malicious": split_totals[s][1]} for s in ("train", "val", "test")},
    }
    (data_dir / "split_ratios.json").write_text(json.dumps(split_ratios_meta, indent=2), encoding="utf-8")

    def _fmt_bal(v: float) -> str:
        return "all capped" if v <= 0 else f"1:{v:g}"

    summary_md = f"""# Dataset Split Summary — Track A CCS '19 (Group Split)

- **Seed:** {args.seed}
- **Total clean scripts (pool):** {len(records)}
- **Kept in splits:** {sum(len(v) for v in all_splits.values())} (train={len(all_splits['train'])} [{split_totals['train'][0]} ben / {split_totals['train'][1]} mal], val={len(all_splits['val'])} [{split_totals['val'][0]} ben / {split_totals['val'][1]} mal], test={len(all_splits['test'])} [{split_totals['test'][0]} ben / {split_totals['test'][1]} mal])
- **Max per benign repo:** {args.max_per_repo} | **Balance targets (Mal:Ben):** Train={_fmt_bal(train_bal)}, Val={_fmt_bal(val_bal)}, Test={_fmt_bal(test_bal)}, Pilot=1:1
- **Synced Track B targets (Mal:Ben):** Train/Val=1:{track_b_train_sync:g}, Test=1:{split_ratios_meta['track_b_test_balance']:g}
- **Benign repo overlap across train/val/test:** {ben_overlap_total} (must be 0)
- **Malicious module group overlap across train/val/test:** {mal_group_overlap_total} (must be 0)
- **Distinct benign repos:** train={ben_repo_counts['train']}, val={ben_repo_counts['val']}, test={ben_repo_counts['test']}
- **Malicious families:** train={mal_fw_counts['train']}, val={mal_fw_counts['val']}, test={mal_fw_counts['test']}

## Splits by Class (Paper CCS '19)
| Class | Split | Scripts | Share | Unique Groups |
|---|---|---|---|---|
{chr(10).join(summary_rows)}

## Pilot Balanced Subset (1:1 for Stage 2 VMware)
- **Folder:** `data/splits/pilot/<benign|malicious>`
- **Scripts:** {len(pilot_lines)} ({len(pilot_ben)} benign / {len(pilot_mal)} malicious)
"""
    summary_path = splits_dir / "SPLIT_SUMMARY.md"
    summary_path.write_text(summary_md, encoding="utf-8")

    print(f"[+] Track A Group Split complete! Benign overlap={ben_overlap_total}, Malicious group overlap={mal_group_overlap_total}")
    print(f"    Ratios (Mal:Ben): Train={_fmt_bal(train_bal)} | Val={_fmt_bal(val_bal)} | Test={_fmt_bal(test_bal)} | Pilot=1:1 -> Track B Train=1:{track_b_train_sync:g}")
    print(f"    Train={split_totals['train']} (ben_repos={ben_repo_counts['train']}) | Val={split_totals['val']} (ben_repos={ben_repo_counts['val']}) | Test={split_totals['test']} (ben_repos={ben_repo_counts['test']})")
    print(f"    Summary -> {summary_path}")


if __name__ == "__main__":
    main()
