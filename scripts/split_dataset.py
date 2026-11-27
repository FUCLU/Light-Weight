"""Split cleaned benign PowerShell scripts into repo-grouped train/val/test/pilot folders.

Ensures zero repository overlap across train (70%), val (15%), and test (15%)
to prevent data leakage, and creates a small pilot subset (200 scripts) for fast
smoke testing in the VMware lab. Uses tqdm for real progress bars.
"""

import argparse
import json
import random
import shutil
from collections import defaultdict
from pathlib import Path

from tqdm import tqdm


def assign_repos_balanced(
    repo_groups: dict[str, list[dict]],
    ratios: dict[str, float],
    seed: int,
) -> dict[str, list[dict]]:
    """Assign whole repositories to splits so script counts match target ratios."""
    rng = random.Random(seed)
    items = list(repo_groups.items())
    rng.shuffle(items)
    # Sort descending by repo size so greedy assignment balances split counts accurately.
    items.sort(key=lambda kv: len(kv[1]), reverse=True)

    total = sum(len(v) for _, v in items)
    targets = {k: total * r for k, r in ratios.items()}
    assigned: dict[str, list[dict]] = {k: [] for k in ratios}

    for _repo, recs in items:
        # Pick the split most behind its target ratio.
        best_split = max(
            ratios.keys(),
            key=lambda s: (targets[s] - len(assigned[s])) / max(targets[s], 1.0),
        )
        assigned[best_split].extend(recs)

    return assigned


def main() -> None:
    parser = argparse.ArgumentParser(description="Create repo-grouped train/val/test/pilot splits")
    parser.add_argument("--clean-dir", default="data/benign_clean")
    parser.add_argument("--splits-dir", default="data/splits")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--pilot-size", type=int, default=200)
    args = parser.parse_args()

    clean_dir = Path(args.clean_dir)
    manifest_path = clean_dir / "manifest_clean.jsonl"
    if not manifest_path.exists():
        raise SystemExit(f"Khong tim thay {manifest_path}. Hay chay clean_benign.py truoc.")

    records = [json.loads(ln) for ln in manifest_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not records:
        raise SystemExit("Tap du lieu sach dang rong.")

    repo_groups: dict[str, list[dict]] = defaultdict(list)
    for rec in records:
        repo_groups[rec["repo"]].append(rec)

    ratios = {"train": 0.70, "val": 0.15, "test": 0.15}
    splits = assign_repos_balanced(repo_groups, ratios, seed=args.seed)

    splits_dir = Path(args.splits_dir)
    for split_name in ["train", "val", "test", "pilot"]:
        out_dir = splits_dir / split_name
        out_dir.mkdir(parents=True, exist_ok=True)
        for old_file in out_dir.glob("*.ps1"):
            old_file.unlink()

    summary_rows: list[str] = []
    total_all = len(records)

    for split_name in ["train", "val", "test"]:
        out_dir = splits_dir / split_name
        recs = splits[split_name]
        manifest_lines: list[str] = []
        repos_in_split = set()

        for rec in tqdm(recs, desc=f"Copying {split_name}", unit="file"):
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
            manifest_lines.append(json.dumps(new_rec, ensure_ascii=False))
            repos_in_split.add(rec["repo"])

        (out_dir / f"manifest_{split_name}.jsonl").write_text(
            "\n".join(manifest_lines) + ("\n" if manifest_lines else ""),
            encoding="utf-8",
        )
        pct = len(manifest_lines) * 100.0 / total_all
        summary_rows.append(
            f"| {split_name} | {len(manifest_lines)} | {pct:.1f}% | {len(repos_in_split)} |"
        )

    # Create small pilot subset (stratified from train/val/test) for quick VM smoke testing.
    rng = random.Random(args.seed)
    pilot_dir = splits_dir / "pilot"
    pilot_quotas = {
        "train": int(args.pilot_size * 0.70),
        "val": int(args.pilot_size * 0.15),
        "test": args.pilot_size - int(args.pilot_size * 0.70) - int(args.pilot_size * 0.15),
    }
    pilot_lines: list[str] = []
    pilot_repos = set()

    for split_name, quota in pilot_quotas.items():
        pool = list(splits[split_name])
        rng.shuffle(pool)
        chosen = pool[:quota]
        for rec in tqdm(chosen, desc=f"Copying pilot ({split_name})", unit="file"):
            src = Path(rec["clean_path"])
            if not src.exists():
                continue
            dst = pilot_dir / src.name
            try:
                shutil.copy2(src, dst)
            except OSError:
                continue
            new_rec = dict(rec)
            new_rec["split"] = split_name
            new_rec["split_path"] = str(dst)
            pilot_lines.append(json.dumps(new_rec, ensure_ascii=False))
            pilot_repos.add(rec["repo"])

    (pilot_dir / "manifest_pilot.jsonl").write_text(
        "\n".join(pilot_lines) + ("\n" if pilot_lines else ""),
        encoding="utf-8",
    )

    # Verify zero repo overlap across train/val/test.
    r_train = {r["repo"] for r in splits["train"]}
    r_val = {r["repo"] for r in splits["val"]}
    r_test = {r["repo"] for r in splits["test"]}
    overlap = (r_train & r_val) | (r_train & r_test) | (r_val & r_test)

    summary_md = f"""# Dataset Split Summary (Group Split by Repo)

- **Seed:** {args.seed}
- **Total clean scripts:** {total_all}
- **Total unique repos:** {len(repo_groups)}
- **Repo overlap across train/val/test:** {len(overlap)} (must be 0)

## Main Splits
| Split | Scripts | Share | Unique Repos |
|---|---|---|---|
{chr(10).join(summary_rows)}

## Pilot Smoke-Test Subset
- **Folder:** `data/splits/pilot`
- **Scripts:** {len(pilot_lines)} (sampled 70/15/15 from train/val/test across {len(pilot_repos)} repos)
"""
    summary_path = splits_dir / "SPLIT_SUMMARY.md"
    summary_path.write_text(summary_md, encoding="utf-8")

    print(f"[+] Split complete! Repo overlap = {len(overlap)}")
    print(f"    Summary -> {summary_path}")


if __name__ == "__main__":
    main()
