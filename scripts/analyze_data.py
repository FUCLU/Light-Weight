"""Profile the cleaned benign PowerShell dataset (EDA / Data Characteristics).

Reads data/benign_clean/manifest_clean.jsonl and computes size, line count,
repository concentration, size-bucket distribution, and license breakdown,
writing a report to data/benign_clean/DATA_PROFILE.md.
"""

import argparse
import json
import statistics
from collections import Counter
from pathlib import Path

from tqdm import tqdm


def percentile(sorted_vals: list[int], p: float) -> float:
    """Compute linear-interpolated percentile on a sorted list."""
    if not sorted_vals:
        return 0.0
    k = (len(sorted_vals) - 1) * p
    f = int(k)
    c = min(f + 1, len(sorted_vals) - 1)
    return sorted_vals[f] + (sorted_vals[c] - sorted_vals[f]) * (k - f)


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze cleaned benign PowerShell dataset")
    parser.add_argument("--clean-dir", default="data/benign_clean")
    args = parser.parse_args()

    clean_dir = Path(args.clean_dir)
    manifest_path = clean_dir / "manifest_clean.jsonl"
    if not manifest_path.exists():
        raise SystemExit(f"Khong tim thay {manifest_path}. Hay chay clean_benign.py truoc.")

    records = [json.loads(ln) for ln in manifest_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not records:
        raise SystemExit("Tap du lieu sach dang rong.")

    sizes: list[int] = []
    line_counts: list[int] = []
    repo_counts = Counter()
    lic_counts = Counter()
    buckets = Counter()

    for r in tqdm(records, desc="Analyzing scripts", unit="file"):
        p = Path(r["clean_path"])
        b = int(r["bytes"])
        sizes.append(b)
        repo_counts[r["repo"]] += 1
        lic_counts[r.get("license", "NONE")] += 1

        if b < 1024:
            buckets["< 1 KB"] += 1
        elif b < 5120:
            buckets["1 KB - 5 KB"] += 1
        elif b < 20480:
            buckets["5 KB - 20 KB"] += 1
        else:
            buckets["20 KB - 50 KB"] += 1

        if p.exists():
            try:
                lines = len(p.read_text(encoding="utf-8", errors="ignore").splitlines())
                line_counts.append(lines)
            except OSError:
                pass

    sizes_sorted = sorted(sizes)
    lines_sorted = sorted(line_counts)
    n = len(records)
    top_repo, top_cnt = repo_counts.most_common(1)[0]
    top_pct = top_cnt * 100.0 / n

    print(f"=== DATA PROFILE ({n} scripts, {len(repo_counts)} repos) ===")
    print(f"Size (bytes): min={sizes_sorted[0]}, median={int(statistics.median(sizes_sorted))}, "
          f"mean={int(statistics.mean(sizes_sorted))}, p95={int(percentile(sizes_sorted, 0.95))}, max={sizes_sorted[-1]}")
    if lines_sorted:
        print(f"Lines/script: min={lines_sorted[0]}, median={int(statistics.median(lines_sorted))}, "
              f"mean={int(statistics.mean(lines_sorted))}, p95={int(percentile(lines_sorted, 0.95))}, max={lines_sorted[-1]}")
    print(f"Top repo    : {top_repo} ({top_cnt} scripts, {top_pct:.1f}%)")
    if top_pct > 15.0:
        print("[!] Warning : Mot repo chiem >15% tap du lieu -> bat buoc dung GroupKFold theo repo khi train!")

    top_repo_rows = "\n".join(
        f"| {repo} | {cnt} | {cnt*100/n:.1f}% |" for repo, cnt in repo_counts.most_common(15)
    )
    bucket_rows = "\n".join(
        f"| {k} | {buckets[k]} | {buckets[k]*100/n:.1f}% |"
        for k in ["< 1 KB", "1 KB - 5 KB", "5 KB - 20 KB", "20 KB - 50 KB"]
    )
    lic_rows = "\n".join(f"| {lic} | {cnt} | {cnt*100/n:.1f}% |" for lic, cnt in lic_counts.most_common())

    report = f"""# Data Profile: Benign PowerShell Scripts

- **Total clean scripts:** {n}
- **Unique GitHub repositories:** {len(repo_counts)}

## 1. Script Size & Line Statistics (Paper ref: 400 B - 400 KB, avg 5.4 KB)
| Metric | Bytes | Lines |
|---|---|---|
| Min | {sizes_sorted[0]} | {lines_sorted[0] if lines_sorted else 0} |
| P25 | {int(percentile(sizes_sorted, 0.25))} | {int(percentile(lines_sorted, 0.25)) if lines_sorted else 0} |
| Median | {int(statistics.median(sizes_sorted))} | {int(statistics.median(lines_sorted)) if lines_sorted else 0} |
| Mean | {int(statistics.mean(sizes_sorted))} | {int(statistics.mean(lines_sorted)) if lines_sorted else 0} |
| P95 | {int(percentile(sizes_sorted, 0.95))} | {int(percentile(lines_sorted, 0.95)) if lines_sorted else 0} |
| Max | {sizes_sorted[-1]} | {lines_sorted[-1] if lines_sorted else 0} |

## 2. Size Buckets
| Bucket | Count | Share |
|---|---|---|
{bucket_rows}

## 3. Top 15 Repositories (Repo Skew Check)
| Repository | Scripts | Share |
|---|---|---|
{top_repo_rows}

## 4. License Distribution
| License | Scripts | Share |
|---|---|---|
{lic_rows}
"""
    out_md = clean_dir / "DATA_PROFILE.md"
    out_md.write_text(report, encoding="utf-8")
    print(f"[+] Saved detailed profile -> {out_md}")


if __name__ == "__main__":
    main()
