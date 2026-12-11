"""Collect benign PowerShell (.ps1) scripts from top-starred GitHub repositories.

Downloads repository zipballs directly (no git clone needed) and extracts only
.ps1 files within the configured byte size range, writing metadata to manifest.jsonl.
Uses tqdm for real progress bar, elapsed time, and ETA.
"""

import argparse
import hashlib
import io
import json
import os
import re
import time
import zipfile
from pathlib import Path

import requests
from tqdm import tqdm


GITHUB_SEARCH_URL = "https://api.github.com/search/repositories"


def safe_name(text: str) -> str:
    """Convert a repository or file name into a filesystem-safe identifier."""
    return re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("_")


def build_headers() -> dict:
    """Build GitHub API headers, using GITHUB_TOKEN if present in environment."""
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "ps-deob-benign-collector",
    }
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def search_powershell_repos(max_repos: int, headers: dict) -> list[dict]:
    """Fetch top-starred PowerShell repositories from GitHub Search API."""
    repos = []
    page = 1
    with tqdm(total=max_repos, desc="Searching GitHub", unit="repo") as pbar:
        while len(repos) < max_repos:
            per_page = min(100, max_repos - len(repos))
            params = {
                "q": "language:PowerShell",
                "sort": "stars",
                "order": "desc",
                "per_page": per_page,
                "page": page,
            }
            resp = requests.get(GITHUB_SEARCH_URL, params=params, headers=headers, timeout=30)
            if resp.status_code == 403:
                reset = int(resp.headers.get("X-RateLimit-Reset", time.time() + 60))
                wait_s = max(5, reset - int(time.time()) + 2)
                tqdm.write(f"[!] GitHub API rate limit reached, waiting {wait_s}s...")
                time.sleep(wait_s)
                continue
            resp.raise_for_status()
            items = resp.json().get("items", [])
            if not items:
                break
            repos.extend(items)
            pbar.update(len(items))
            page += 1
            time.sleep(0.5)
    return repos[:max_repos]


def download_repo_ps1(
    repo: dict,
    out_dir: Path,
    min_bytes: int,
    max_bytes: int,
    headers: dict,
) -> list[dict]:
    """Download a repo zipball in memory and extract matching .ps1 files."""
    full_name = repo["full_name"]
    branch = repo.get("default_branch", "main")
    license_info = repo.get("license") or {}
    license_id = license_info.get("spdx_id") or "NONE"

    zip_url = f"https://codeload.github.com/{full_name}/zip/refs/heads/{branch}"
    resp = requests.get(zip_url, headers=headers, timeout=60)
    if resp.status_code != 200:
        return []

    repo_dir = out_dir / safe_name(full_name)
    repo_dir.mkdir(parents=True, exist_ok=True)
    records = []

    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        idx = 0
        for info in zf.infolist():
            if info.is_dir() or not info.filename.lower().endswith(".ps1"):
                continue
            if info.file_size < min_bytes or info.file_size > max_bytes:
                continue

            data = zf.read(info.filename)
            if len(data) < min_bytes or len(data) > max_bytes:
                continue

            idx += 1
            parts = info.filename.split("/", 1)
            rel_path = parts[1] if len(parts) > 1 else info.filename
            out_file = repo_dir / f"{idx:04d}_{safe_name(Path(rel_path).name)}"
            out_file.write_bytes(data)

            records.append(
                {
                    "repo": full_name,
                    "stars": repo.get("stargazers_count", 0),
                    "branch": branch,
                    "license": license_id,
                    "rel_path": rel_path,
                    "local_path": str(out_file),
                    "bytes": len(data),
                    "sha256": hashlib.sha256(data).hexdigest(),
                }
            )
    return records


def main() -> None:
    parser = argparse.ArgumentParser(description="Collect benign .ps1 scripts from GitHub")
    parser.add_argument("--max-repos", type=int, default=10, help="Number of top repos to fetch")
    parser.add_argument("--out", "--out-dir", dest="out", default="data/benign_raw", help="Output directory")
    parser.add_argument("--min-bytes", type=int, default=200, help="Minimum script size in bytes")
    parser.add_argument("--max-bytes", type=int, default=51200, help="Maximum script size in bytes")
    args = parser.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = out_dir / "manifest.jsonl"
    done_path = out_dir / "done_repos.txt"

    done_repos = set()
    if done_path.exists():
        done_repos = {line.strip() for line in done_path.read_text(encoding="utf-8").splitlines() if line.strip()}

    seen_shas: set[str] = set()
    if manifest_path.exists():
        for ln in manifest_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            if not ln.strip():
                continue
            try:
                obj = json.loads(ln)
                if obj.get("sha256"):
                    seen_shas.add(obj["sha256"])
                if obj.get("repo"):
                    done_repos.add(obj["repo"])
            except Exception:
                continue

    headers = build_headers()
    has_token = "Authorization" in headers
    print(f"[*] Searching top {args.max_repos} PowerShell repos on GitHub (token={'yes' if has_token else 'no'})...")
    repos = search_powershell_repos(args.max_repos, headers)
    pending = [r for r in repos if r["full_name"] not in done_repos]
    print(f"[*] Found {len(repos)} repos ({len(repos) - len(pending)} already done, {len(pending)} new to download).")

    if not pending:
        print("[+] Nothing new to download.")
        return

    total_files = 0
    errors = 0

    with manifest_path.open("a", encoding="utf-8") as mf, done_path.open("a", encoding="utf-8") as df:
        pbar = tqdm(pending, desc="Downloading repos", unit="repo")
        for repo in pbar:
            full_name = repo["full_name"]
            pbar.set_postfix(files=total_files, err=errors, repo=full_name[:25])
            try:
                recs = download_repo_ps1(repo, out_dir, args.min_bytes, args.max_bytes, headers)
                for rec in recs:
                    sha = rec.get("sha256", "")
                    if sha and sha in seen_shas:
                        continue
                    if sha:
                        seen_shas.add(sha)
                    mf.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    total_files += 1
                mf.flush()
            except Exception as exc:
                errors += 1
                tqdm.write(f"[error] {full_name}: {exc}")

            df.write(full_name + "\n")
            df.flush()
            time.sleep(0.25 if has_token else 0.5)

    print(f"[+] Done! New .ps1 files saved: {total_files} (errors={errors}). Manifest: {manifest_path}")


if __name__ == "__main__":
    main()
