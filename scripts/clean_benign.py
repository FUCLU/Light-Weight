"""Clean, filter, and deduplicate collected benign PowerShell scripts.

Calls scripts/clean_benign.ps1 for pure static AST parsing (no execution),
then filters by byte size, offensive keywords, SHA-256, and AST hash.
Uses tqdm for real progress bar, elapsed time, and ETA.
"""

import argparse
import hashlib
import json
import re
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


def main() -> None:
    parser = argparse.ArgumentParser(description="Clean and deduplicate benign .ps1 scripts")
    parser.add_argument("--raw-dir", default="data/benign_raw")
    parser.add_argument("--clean-dir", default="data/benign_clean")
    parser.add_argument("--min-bytes", type=int, default=200)
    parser.add_argument("--max-bytes", type=int, default=51200)
    parser.add_argument("--skip-parse", action="store_true", help="Reuse existing parse_index.jsonl")
    args = parser.parse_args()

    raw_dir = Path(args.raw_dir)
    clean_dir = Path(args.clean_dir)
    manifest_path = raw_dir / "manifest.jsonl"
    if not manifest_path.exists():
        raise SystemExit(f"Khong tim thay {manifest_path}. Hay chay collect_benign.py truoc.")

    parse_index_path = raw_dir / "parse_index.jsonl"
    if args.skip_parse and parse_index_path.exists():
        print(f"[*] Reusing existing parse index: {parse_index_path}")
    else:
        ps_script = Path(__file__).with_name("clean_benign.ps1")
        print("[*] Running static PowerShell AST parser...")
        subprocess.run(
            [
                "pwsh",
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

    raw_lines = [ln for ln in manifest_path.read_text(encoding="utf-8").splitlines() if ln.strip()]

    clean_dir.mkdir(parents=True, exist_ok=True)
    for old_ps1 in clean_dir.glob("*.ps1"):
        old_ps1.unlink()

    stats = Counter()
    license_counts = Counter()
    seen_sha: set[str] = set()
    seen_ast: set[str] = set()
    clean_records: list[str] = []

    pbar = tqdm(raw_lines, desc="Filtering & dedup", unit="file")
    for line in pbar:
        stats["total_raw"] += 1
        rec = json.loads(line)
        src = Path(rec["local_path"])
        if not src.exists():
            stats["missing"] += 1
            continue

        try:
            raw_bytes = src.read_bytes()
        except OSError:
            stats["read_blocked"] += 1
            continue
        if len(raw_bytes) < args.min_bytes or len(raw_bytes) > args.max_bytes:
            stats["size_filtered"] += 1
            continue

        sha_hex = hashlib.sha256(raw_bytes).hexdigest()
        if sha_hex in seen_sha:
            stats["dup_sha256"] += 1
            continue
        seen_sha.add(sha_hex)

        text = raw_bytes.decode("utf-8", errors="ignore")
        if OFFENSIVE_PATTERN.search(text):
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

        idx = stats["kept_clean"] + 1
        dst = clean_dir / f"{idx:05d}_{src.name}"
        try:
            dst.write_bytes(raw_bytes)
        except OSError:
            stats["read_blocked"] += 1
            continue
        stats["kept_clean"] = idx

        lic = rec.get("license") or "NONE"
        license_counts[lic] += 1
        clean_records.append(
            json.dumps(
                {
                    "id": idx,
                    "repo": rec["repo"],
                    "license": lic,
                    "rel_path": rec["rel_path"],
                    "clean_path": str(dst),
                    "bytes": len(raw_bytes),
                    "sha256": sha_hex,
                    "ast_hash": ast_hash,
                },
                ensure_ascii=False,
            )
        )
        pbar.set_postfix(kept=stats["kept_clean"])

    out_manifest = clean_dir / "manifest_clean.jsonl"
    out_manifest.write_text("\n".join(clean_records) + ("\n" if clean_records else ""), encoding="utf-8")

    lic_rows = "\n".join(f"| {lic} | {cnt} |" for lic, cnt in license_counts.most_common())
    card = f"""# Data Card: Benign PowerShell Scripts (Light-Weight)

- **Generated:** {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
- **Source:** GitHub public repositories (`language:PowerShell`, sorted by stars)
- **Safety:** Parse-only (`Parser::ParseFile`), no scripts executed on host

## Filtering Summary
| Stage | Count |
|---|---|
| Total raw scripts | {stats['total_raw']} |
| Missing files | {stats['missing']} |
| Read blocked (Defender/IO error) | {stats['read_blocked']} |
| Size out of range ({args.min_bytes}..{args.max_bytes} B) | {stats['size_filtered']} |
| Exact SHA-256 duplicates | {stats['dup_sha256']} |
| Offensive keyword matches | {stats['offensive_hit']} |
| Syntax / parse errors | {stats['parse_error']} |
| Structural AST duplicates | {stats['dup_ast']} |
| **Final clean benign scripts** | **{stats['kept_clean']}** |

## License Distribution
| License | Count |
|---|---|
{lic_rows}
"""
    card_path = clean_dir / "DATA_CARD.md"
    card_path.write_text(card, encoding="utf-8")

    print(f"[+] Clean complete: {stats['kept_clean']} / {stats['total_raw']} scripts kept.")
    print(f"    Clean dir : {clean_dir}")
    print(f"    Manifest  : {out_manifest}")
    print(f"    Data Card : {card_path}")


if __name__ == "__main__":
    main()
