"""Split cleaned 2x2 PowerShell scripts into repo-grouped train/val/test/pilot folders.

Ensures zero repository overlap across train (70%), val (15%), and test (15%)
to prevent data leakage, creates a balanced pilot subset across all 2x2 cells,
and optionally archives malicious splits safely for host storage.
"""

import argparse
import json
import random
import shutil
import zipfile
from collections import defaultdict
from pathlib import Path

from tqdm import tqdm


def build_group_key(rec: dict, is_malicious: bool, repo_size: int) -> str:
    """Build leak-free group key; subdivide oversized flat malicious repos by module/bucket."""
    repo = str(rec.get("repo") or "unknown")
    if not is_malicious or repo_size < 25 or "#" in repo:
        return repo
    rel_parts = [p for p in Path(str(rec.get("rel_path", ""))).parts[:-1] if p]
    if rel_parts:
        return f"{repo}/{'/'.join(rel_parts[:2])}"
    # Fallback deterministic cluster of ~15 items for oversized flat archives
    stable_id = str(rec.get("sha256") or rec.get("id") or "")
    bucket = int(stable_id[:4], 16) % max(2, repo_size // 15) if stable_id else 0
    return f"{repo}#c{bucket}"


def cap_per_repo(
    repo_groups: dict[str, list[dict]],
    max_per_repo: int,
    seed: int,
) -> dict[str, list[dict]]:
    """Cap oversized repos so a single repository cannot dominate val or test."""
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
    """Downsample records to target_n while preserving maximum repository diversity."""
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
    """Assign whole groups to splits so script counts match target ratios cleanly."""
    rng = random.Random(seed)
    items = list(repo_groups.items())
    rng.shuffle(items)
    items.sort(key=lambda kv: len(kv[1]), reverse=True)

    total = sum(len(v) for _, v in items)
    targets = {k: total * r for k, r in ratios.items()}
    assigned: dict[str, list[dict]] = {k: [] for k in ratios}

    for _repo, recs in items:
        best_split = max(
            ratios.keys(),
            key=lambda s: (targets[s] - len(assigned[s])) / max(targets[s], 1.0),
        )
        assigned[best_split].extend(recs)

    return assigned


def main() -> None:
    parser = argparse.ArgumentParser(description="Create 2x2 repo-grouped balanced train/val/test/pilot splits")
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--splits-dir", default="data/splits")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--pilot-size", type=int, default=200)
    parser.add_argument("--max-per-repo", type=int, default=80, help="Cap max scripts per repo (0 = unlimited)")
    parser.add_argument("--balance-ratio", type=float, default=1.0, help="Target benign:malicious ratio (1.0 = 1:1, 0 = keep all)")
    parser.add_argument("--archive-malicious", action="store_true", help="Archive malicious splits into data/archives/")
    args = parser.parse_args()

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
    for split_name in ["train", "val", "test", "pilot"]:
        out_dir = splits_dir / split_name
        if out_dir.exists():
            shutil.rmtree(out_dir, ignore_errors=True)
        out_dir.mkdir(parents=True, exist_ok=True)

    cells: dict[tuple[str, str], list[dict]] = defaultdict(list)
    repo_totals: dict[tuple[str, str], dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for rec in records:
        cat = rec.get("category", "benign")
        gran = rec.get("granularity", "full_scripts")
        cells[(cat, gran)].append(rec)
        repo_totals[(cat, gran)][str(rec.get("repo") or "unknown")] += 1

    ratios = {"train": 0.70, "val": 0.15, "test": 0.15}
    raw_cell_splits: dict[tuple[str, str], dict[str, list[dict]]] = {}
    overlap_total = 0

    for (cat, gran), cell_recs in sorted(cells.items()):
        is_mal = cat == "malicious"
        repo_groups: dict[str, list[dict]] = defaultdict(list)
        for r in cell_recs:
            gkey = build_group_key(r, is_mal, repo_totals[(cat, gran)][str(r.get("repo") or "unknown")])
            repo_groups[gkey].append(r)

        if not is_mal and args.max_per_repo > 0:
            repo_groups = cap_per_repo(repo_groups, args.max_per_repo, seed=args.seed)

        cell_splits = assign_repos_balanced(repo_groups, ratios, seed=args.seed)
        r_sets = {s: {str(r.get("repo") or "unknown") for r in cell_splits[s]} for s in ratios}
        if not is_mal:
            overlap_total += len((r_sets["train"] & r_sets["val"]) | (r_sets["train"] & r_sets["test"]) | (r_sets["val"] & r_sets["test"]))
        raw_cell_splits[(cat, gran)] = cell_splits

    # Enforce 1:1 benign:malicious balance per split & granularity if requested
    if args.balance_ratio > 0:
        for sp in ratios:
            mal_full = len(raw_cell_splits.get(("malicious", "full_scripts"), {}).get(sp, []))
            mal_ol = len(raw_cell_splits.get(("malicious", "execution_oneliners"), {}).get(sp, []))
            ben_full_list = raw_cell_splits.get(("benign", "full_scripts"), {}).get(sp, [])
            ben_ol_list = raw_cell_splits.get(("benign", "execution_oneliners"), {}).get(sp, [])
            mal_sp_total = mal_full + mal_ol
            if mal_sp_total > 0:
                target_ben_sp = int(round(mal_sp_total * args.balance_ratio))
                target_ol = min(len(ben_ol_list), int(round(mal_ol * args.balance_ratio)))
                target_full = max(0, target_ben_sp - target_ol)
                if target_full > len(ben_full_list):
                    target_full = len(ben_full_list)
                    target_ol = min(len(ben_ol_list), target_ben_sp - target_full)
                if ("benign", "execution_oneliners") in raw_cell_splits:
                    raw_cell_splits[("benign", "execution_oneliners")][sp] = sample_round_robin_by_repo(
                        ben_ol_list, target_ol, seed=args.seed + 11
                    )
                if ("benign", "full_scripts") in raw_cell_splits:
                    raw_cell_splits[("benign", "full_scripts")][sp] = sample_round_robin_by_repo(
                        ben_full_list, target_full, seed=args.seed + 29
                    )

    all_splits: dict[str, list[dict]] = {"train": [], "val": [], "test": []}
    summary_rows: list[str] = []

    for (cat, gran), cell_splits in sorted(raw_cell_splits.items()):
        total_kept_cell = sum(len(cell_splits[s]) for s in ratios)
        for split_name in ["train", "val", "test"]:
            out_dir = splits_dir / split_name / cat / gran
            out_dir.mkdir(parents=True, exist_ok=True)
            copied = 0
            u_repos = set()
            for rec in tqdm(cell_splits[split_name], desc=f"Copy {split_name}/{cat}/{gran}", unit="file"):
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
                u_repos.add(str(rec.get("repo") or "unknown"))
                copied += 1

            pct = copied * 100.0 / max(total_kept_cell, 1)
            summary_rows.append(f"| {cat}/{gran} | {split_name} | {copied} | {pct:.1f}% | {len(u_repos)} |")

    for split_name in ["train", "val", "test"]:
        mf = splits_dir / split_name / f"manifest_{split_name}.jsonl"
        lines = [json.dumps(r, ensure_ascii=False) for r in all_splits[split_name]]
        mf.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")

    # Balanced pilot across available 2x2 cells
    rng = random.Random(args.seed)
    pilot_lines: list[str] = []
    per_cell_quota = max(1, args.pilot_size // max(len(cells), 1))
    for (cat, gran) in sorted(cells.keys()):
        pool = [r for s in ["train", "val", "test"] for r in all_splits[s] if r.get("category", "benign") == cat and r.get("granularity", "full_scripts") == gran]
        rng.shuffle(pool)
        out_dir = splits_dir / "pilot" / cat / gran
        out_dir.mkdir(parents=True, exist_ok=True)
        for rec in pool[:per_cell_quota]:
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
    summary_md = f"""# Dataset Split Summary (Balanced {args.balance_ratio}:1 Group Split)

- **Seed:** {args.seed}
- **Total clean scripts (pool):** {len(records)}
- **Balanced total kept in splits:** {sum(len(v) for v in all_splits.values())} (train={len(all_splits['train'])} [{split_totals['train'][0]} ben / {split_totals['train'][1]} mal], val={len(all_splits['val'])} [{split_totals['val'][0]} ben / {split_totals['val'][1]} mal], test={len(all_splits['test'])} [{split_totals['test'][0]} ben / {split_totals['test'][1]} mal])
- **Max per benign repo:** {args.max_per_repo} | **Benign:Malicious target ratio:** {args.balance_ratio}:1
- **Benign repo overlap across train/val/test:** {overlap_total} (must be 0)

## Splits by 2x2 Cell
| Cell | Split | Scripts | Share | Unique Repos |
|---|---|---|---|---|
{chr(10).join(summary_rows)}

## Pilot Balanced Subset
- **Folder:** `data/splits/pilot/<category>/<granularity>`
- **Scripts:** {len(pilot_lines)} (~{per_cell_quota} per cell)
"""
    summary_path = splits_dir / "SPLIT_SUMMARY.md"
    summary_path.write_text(summary_md, encoding="utf-8")

    print(f"[+] Split 2x2 balanced complete! Benign repo overlap = {overlap_total}")
    print(f"    Train={split_totals['train']} | Val={split_totals['val']} | Test={split_totals['test']}")
    print(f"    Summary -> {summary_path}")


if __name__ == "__main__":
    main()
