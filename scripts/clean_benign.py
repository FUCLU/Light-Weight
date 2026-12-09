"""Clean, filter, and deduplicate Track A PowerShell (.ps1) scripts per Paper CCS '19.

Separates verified scripts cleanly into two class folders:
  - benign/
  - malicious/

Calls scripts/clean_benign.ps1 for pure static AST parsing (no execution) using
either `pwsh` or Windows PowerShell 5.1 (`powershell`).
"""

import argparse
import hashlib
import json
import re
import shutil
import subprocess
from collections import Counter
from datetime import datetime
from pathlib import Path

from tqdm import tqdm


OFFENSIVE_PATTERN = re.compile(
    r"(Invoke-Mimikatz|Invoke-Shellcode|Invoke-ReflectivePEInjection|"
    r"Invoke-DllInjection|Invoke-TokenManipulation|PowerSploit|Nishang|"
    r"Invoke-Empire|Get-Keystrokes|Invoke-CredentialInjection)",
    re.IGNORECASE,
)

REDTEAM_REPO_PATTERN = re.compile(
    r"(pentest|revshell|redteam|stealer|bypass|exploit|powershell-rat|\bc2\b|oscp|offensive|payload)",
    re.IGNORECASE,
)


def classify_granularity(text: str, byte_len: int) -> str:
    """Classify a script into 'execution_oneliners' or 'full_scripts'."""
    non_empty = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    if len(non_empty) <= 5 and byte_len <= 1500:
        return "execution_oneliners"
    return "full_scripts"


def find_ps_exe() -> str:
    """Return pwsh if available, else Windows PowerShell 5.1 (powershell)."""
    return shutil.which("pwsh") or shutil.which("powershell") or "powershell"


def run_ast_parser(raw_dir: Path, parse_index_path: Path) -> dict[str, dict]:
    """Run static PowerShell AST parser and load parse_index.jsonl."""
    ps_script = Path(__file__).with_name("clean_benign.ps1")
    ps_exe = find_ps_exe()
    print(f"[*] Running static PowerShell AST parser ({ps_exe})...")
    subprocess.run(
        [
            ps_exe,
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(ps_script),
            "-RawDir",
            str(raw_dir),
            "-OutIndex",
            str(parse_index_path),
        ],
        check=True,
    )
    parse_map: dict[str, dict] = {}
    for line in parse_index_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        parse_map[str(Path(item["local_path"]).resolve()).lower()] = item
    return parse_map


def clean_category(
    category: str,
    raw_dir: Path,
    out_base: Path,
    min_bytes: int,
    max_bytes: int,
    skip_parse: bool,
) -> tuple[Counter, Counter, list[str]]:
    """Clean and AST-deduplicate one Track A category ('benign' or 'malicious') per Paper CCS '19."""
    stats = Counter()
    license_counts = Counter()
    clean_records: list[str] = []

    if not raw_dir.exists():
        return stats, license_counts, clean_records

    manifest_path = raw_dir / "manifest.jsonl"
    parse_index_path = raw_dir / "parse_index.jsonl"
    if skip_parse and parse_index_path.exists():
        parse_map = {
            str(Path(json.loads(ln)["local_path"]).resolve()).lower(): json.loads(ln)
            for ln in parse_index_path.read_text(encoding="utf-8").splitlines()
            if ln.strip()
        }
    else:
        parse_map = run_ast_parser(raw_dir, parse_index_path)

    if manifest_path.exists():
        raw_items = [json.loads(ln) for ln in manifest_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    else:
        raw_items = [
            {"local_path": str(p), "repo": p.parent.name, "rel_path": p.name, "license": "NONE"}
            for p in sorted(raw_dir.rglob("*.ps1"))
        ]

    cat_dir = out_base / category
    cat_dir.mkdir(parents=True, exist_ok=True)
    for old_ps1 in cat_dir.glob("*.ps1"):
        old_ps1.unlink()
    for legacy_sub in ("full_scripts", "execution_oneliners"):
        legacy_dir = cat_dir / legacy_sub
        if legacy_dir.exists():
            shutil.rmtree(legacy_dir, ignore_errors=True)

    seen_sha: set[str] = set()
    seen_ast: set[str] = set()

    for rec in tqdm(raw_items, desc=f"Cleaning {category}", unit="file"):
        stats["total_raw"] += 1
        src = Path(rec["local_path"])
        if not src.exists():
            stats["missing"] += 1
            continue

        repo_name = str(rec.get("repo") or src.parent.name)
        if category == "benign":
            if REDTEAM_REPO_PATTERN.search(repo_name):
                stats["redteam_repo_filtered"] += 1
                continue
            if src.name.lower().endswith(".tests.ps1"):
                stats["pester_test_filtered"] += 1
                continue

        try:
            raw_bytes = src.read_bytes()
        except OSError:
            stats["read_blocked"] += 1
            continue

        if len(raw_bytes) < min_bytes or len(raw_bytes) > max_bytes:
            stats["size_filtered"] += 1
            continue

        sha_hex = hashlib.sha256(raw_bytes).hexdigest()
        if sha_hex in seen_sha:
            stats["dup_sha256"] += 1
            continue
        seen_sha.add(sha_hex)

        text = raw_bytes.decode("utf-8", errors="ignore")
        if category == "benign" and OFFENSIVE_PATTERN.search(text):
            stats["offensive_hit"] += 1
            continue

        pinfo = parse_map.get(str(src.resolve()).lower())
        if not pinfo or not pinfo.get("parse_ok"):
            stats["parse_error"] += 1
            continue

        ast_hash = pinfo["ast_hash"]
        if ast_hash in seen_ast:
            stats["dup_ast"] += 1
            continue
        seen_ast.add(ast_hash)

        granularity = classify_granularity(text, len(raw_bytes))
        stats[f"kept_{granularity}"] += 1
        stats["kept_clean"] += 1
        idx = stats["kept_clean"]

        dst = cat_dir / f"{idx:05d}_{src.name}"
        try:
            dst.write_bytes(raw_bytes)
        except OSError:
            stats["read_blocked"] += 1
            continue

        lic = rec.get("license") or "NONE"
        license_counts[lic] += 1
        clean_records.append(
            json.dumps(
                {
                    "id": idx,
                    "category": category,
                    "granularity": granularity,
                    "repo": repo_name,
                    "license": lic,
                    "rel_path": rec.get("rel_path", src.name),
                    "clean_path": str(dst),
                    "bytes": len(raw_bytes),
                    "sha256": sha_hex,
                    "ast_hash": ast_hash,
                },
                ensure_ascii=False,
            )
        )

    return stats, license_counts, clean_records


def main() -> None:
    parser = argparse.ArgumentParser(description="Clean and deduplicate Track A PowerShell scripts (Paper CCS '19)")
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--raw-dir", default="")
    parser.add_argument("--clean-dir", default="")
    parser.add_argument("--min-bytes", type=int, default=45)
    parser.add_argument("--max-bytes", type=int, default=51200)
    parser.add_argument("--skip-parse", action="store_true", help="Reuse existing parse_index.jsonl")
    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    legacy_clean = data_dir / "benign_clean"
    if legacy_clean.exists():
        shutil.rmtree(legacy_clean, ignore_errors=True)
    all_records: list[str] = []
    summary_sections: list[str] = []

    categories = [
        ("benign", Path(args.raw_dir) if args.raw_dir else data_dir / "benign_raw"),
        ("malicious", data_dir / "malicious_raw"),
    ]

    for cat, rdir in categories:
        if not rdir.exists():
            continue
        stats, lic_counts, recs = clean_category(cat, rdir, data_dir, args.min_bytes, args.max_bytes, args.skip_parse)
        all_records.extend(recs)
        summary_sections.append(
            f"## Category: `{cat}` (Raw: `{rdir}`)\n"
            f"| Stage | Count |\n|---|---|\n"
            f"| Total raw scripts | {stats['total_raw']} |\n"
            f"| Missing / Read blocked | {stats['missing'] + stats['read_blocked']} |\n"
            f"| Red-Team repo / Pester test filtered | {stats['redteam_repo_filtered'] + stats['pester_test_filtered']} |\n"
            f"| Size out of range ({args.min_bytes}..{args.max_bytes} B) | {stats['size_filtered']} |\n"
            f"| Exact SHA-256 duplicates | {stats['dup_sha256']} |\n"
            f"| Offensive keyword matches (benign) | {stats['offensive_hit']} |\n"
            f"| Parse / syntax errors filtered | {stats['parse_error']} |\n"
            f"| Structural AST duplicates | {stats['dup_ast']} |\n"
            f"| **Total clean `{cat}`** | **{stats['kept_clean']}** |\n"
        )

    if not all_records:
        print("[!] Khong co du lieu nao duoc lam sach (kiem tra data/benign_raw hoac data/malicious_raw).")
        return

    out_manifest = data_dir / "manifest_clean.jsonl"
    out_manifest.write_text("\n".join(all_records) + "\n", encoding="utf-8")

    card_path = data_dir / "DATA_CARD.md"
    card = (
        f"# Data Card: Track A Paper CCS '19 Corpus (Light-Weight)\n\n"
        f"- **Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
        f"- **Layout:** Paper CCS '19 two-class `.ps1` corpus (`benign` vs `malicious`, static AST filtered)\n"
        f"- **Safety:** Pure static AST parsing (`Parser::ParseFile`), no scripts executed\n\n"
        + "\n".join(summary_sections)
    )
    card_path.write_text(card, encoding="utf-8")

    print(f"[+] Clean Track A complete: {len(all_records)} clean scripts saved.")
    print(f"    Manifest  : {out_manifest}")
    print(f"    Data Card : {card_path}")


if __name__ == "__main__":
    main()
