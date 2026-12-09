"""Collect malicious PowerShell (.ps1) scripts from paper-referenced sources.

Downloads public security/red-team repositories referenced in Li et al. (CCS '19)
directly as zipballs in memory (PowerSploit, Empire, Nishang, PowerShell-RAT,
InQuest/malware-samples) into data/malicious_raw/ and writes manifest.jsonl.

NOTE: Should be executed inside the isolated VMware Win10-Lab to avoid Windows
Defender quarantine on the host machine.
"""

import argparse
import hashlib
import io
import json
import os
import re
import zipfile
from pathlib import Path

import requests
from tqdm import tqdm


DEFAULT_SOURCES = [
    # Nguồn chính theo Li et al. (CCS '19) & các kho .ps1 tấn công/malware kinh điển (Track A)
    {"repo": "PowerShellMafia/PowerSploit", "branch": "master", "tag": "framework", "group_by_subdir": True},
    {"repo": "EmpireProject/Empire", "branch": "master", "tag": "framework", "group_by_subdir": True},
    {"repo": "BC-SECURITY/Empire", "branch": "main", "tag": "framework", "group_by_subdir": True},
    {"repo": "samratashok/nishang", "branch": "master", "tag": "framework", "group_by_subdir": True},
    {"repo": "FuzzySecurity/PowerShell-Suite", "branch": "master", "tag": "offensive", "group_by_subdir": True},
    {"repo": "NetSPI/PowerUpSQL", "branch": "master", "tag": "offensive", "group_by_subdir": True},
    {"repo": "Viralmaniar/Powershell-RAT", "branch": "master", "tag": "rat"},
    {"repo": "InQuest/malware-samples", "branch": "master", "tag": "real_world"},
    {"repo": "das-lab/mpsd", "branch": "master", "tag": "benchmark_mpsd", "include_prefixes": ["malicious_pure/"], "bucket_size": 25},
    {"repo": "Fa2y/Malicious-PowerShell-Dataset", "branch": "main", "tag": "benchmark_fa2y", "exclude_keywords": ["benign"], "bucket_size": 25},
    # Lưu ý: Atomic Red Team YAML & PayloadsAllTheThings one-liners đã tách sang Track B (scripts/collect_telemetry.py).
]

ONELINER_RE = re.compile(
    r"(?:powershell(?:\.exe)?(?:\s+-[A-Za-z]+\s+\S+)*\s+[\"']([^\"'\r\n]{20,800})[\"'])",
    re.IGNORECASE,
)

MD_PS_BLOCK_RE = re.compile(
    r"```(?:powershell|ps1|posh)\s*\r?\n(.*?)```",
    re.IGNORECASE | re.DOTALL,
)


def extract_atomic_powershell_commands(yaml_text: str) -> list[str]:
    """Extract PowerShell command blocks from Atomic Red Team YAML without external PyYAML."""
    commands: list[str] = []
    lines = yaml_text.splitlines()
    i = 0
    in_ps_executor = False
    exec_indent = -1
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        indent = len(line) - len(line.lstrip(" "))

        if re.match(r"^\s*executor:\s*$", line):
            in_ps_executor = False
            exec_indent = indent
            i += 1
            continue

        if exec_indent >= 0 and indent <= exec_indent and stripped and not stripped.startswith("#"):
            in_ps_executor = False
            exec_indent = -1

        if re.match(r"^\s*name:\s*powershell\b", line, re.IGNORECASE):
            in_ps_executor = True
            i += 1
            continue

        if in_ps_executor and re.match(r"^\s*command:\s*(.*)$", line):
            m = re.match(r"^\s*command:\s*(.*)$", line)
            cmd_indent = indent
            tail = (m.group(1) or "").strip()
            if tail in ("|", "|-", "|+", ">", ">-", ">+"):
                block_lines: list[str] = []
                i += 1
                base_indent = None
                while i < len(lines):
                    cur = lines[i]
                    if not cur.strip():
                        block_lines.append("")
                        i += 1
                        continue
                    cur_indent = len(cur) - len(cur.lstrip(" "))
                    if cur_indent <= cmd_indent:
                        break
                    if base_indent is None:
                        base_indent = cur_indent
                    block_lines.append(cur[min(base_indent, len(cur)):])
                    i += 1
                cmd_text = "\n".join(block_lines).strip()
                if cmd_text:
                    commands.append(cmd_text)
                in_ps_executor = False
                continue
            elif tail:
                commands.append(tail.strip("\"'"))
                in_ps_executor = False
        i += 1
    return commands


def safe_name(text: str) -> str:
    """Convert a repository or file name into a filesystem-safe identifier."""
    return re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("_")


def build_headers() -> dict:
    """Build HTTP headers, using GITHUB_TOKEN if present."""
    headers = {"User-Agent": "ps-deob-malicious-collector"}
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def download_repo_malicious(
    source: dict,
    out_dir: Path,
    min_bytes: int,
    max_bytes: int,
    headers: dict,
) -> list[dict]:
    """Download a repository zipball in memory and extract .ps1 files."""
    full_name = source["repo"]
    branch = source.get("branch", "master")
    tag = source.get("tag", "malicious")

    zip_url = f"https://codeload.github.com/{full_name}/zip/refs/heads/{branch}"
    resp = requests.get(zip_url, headers=headers, timeout=90)
    if resp.status_code != 200 and branch == "master":
        zip_url = f"https://codeload.github.com/{full_name}/zip/refs/heads/main"
        resp = requests.get(zip_url, headers=headers, timeout=90)
    if resp.status_code != 200:
        tqdm.write(f"[!] Bo qua {full_name} (HTTP {resp.status_code})")
        return []

    repo_dir = out_dir / safe_name(full_name)
    if repo_dir.exists():
        for old_f in repo_dir.glob("*.ps1"):
            try:
                old_f.unlink()
            except OSError:
                pass
    repo_dir.mkdir(parents=True, exist_ok=True)
    records = []

    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        idx = 0
        extract_ol = bool(source.get("extract_oneliners", False))
        include_prefixes = [p.lower() for p in source.get("include_prefixes", [])]
        exclude_keywords = [k.lower() for k in source.get("exclude_keywords", [])]
        group_by_subdir = bool(source.get("group_by_subdir", False))
        bucket_size = int(source.get("bucket_size", 0) or 0)
        for info in zf.infolist():
            if info.is_dir():
                continue
            parts = info.filename.split("/", 1)
            rel_path = parts[1] if len(parts) > 1 else info.filename
            rel_low = rel_path.lower()
            if include_prefixes and not any(rel_low.startswith(pref) or f"/{pref}" in f"/{rel_low}" for pref in include_prefixes):
                continue
            if exclude_keywords and any(kw in rel_low for kw in exclude_keywords):
                continue
            fname_low = info.filename.lower()
            if fname_low.endswith(".ps1"):
                if info.file_size < min_bytes or info.file_size > max_bytes:
                    continue
                data = zf.read(info.filename)
                if len(data) < min_bytes or len(data) > max_bytes:
                    continue
                idx += 1
                out_file = repo_dir / f"{idx:04d}_{safe_name(Path(rel_path).name)}"
                try:
                    out_file.write_bytes(data)
                except OSError:
                    continue
                if group_by_subdir:
                    rel_parts = [p for p in Path(rel_path).parts[:-1] if p]
                    sub_grp = "/".join(rel_parts[:2]) if rel_parts else "root"
                    rec_repo = f"{full_name}/{sub_grp}"
                elif bucket_size > 0:
                    rec_repo = f"{full_name}#b{(idx - 1) // bucket_size}"
                else:
                    rec_repo = full_name
                records.append(
                    {
                        "repo": rec_repo,
                        "source_tag": tag,
                        "branch": branch,
                        "license": "NONE",
                        "rel_path": rel_path,
                        "local_path": str(out_file),
                        "bytes": len(data),
                        "sha256": hashlib.sha256(data).hexdigest(),
                    }
                )
            elif extract_ol and (fname_low.endswith(".md") or fname_low.endswith(".yaml") or fname_low.endswith(".yml")) and info.file_size <= 262144:
                text = zf.read(info.filename).decode("utf-8", errors="ignore")
                extracted_cmds: list[str] = []
                if fname_low.endswith(".yaml") or fname_low.endswith(".yml"):
                    extracted_cmds.extend(extract_atomic_powershell_commands(text))
                if fname_low.endswith(".md"):
                    for mb in MD_PS_BLOCK_RE.finditer(text):
                        blk = mb.group(1).strip()
                        if blk:
                            extracted_cmds.append(blk)
                for m in ONELINER_RE.finditer(text):
                    extracted_cmds.append(m.group(1).strip())

                seen_local: set[str] = set()
                for cmd_str in extracted_cmds:
                    cmd_str = cmd_str.strip()
                    if not cmd_str or cmd_str in seen_local:
                        continue
                    seen_local.add(cmd_str)
                    data = cmd_str.encode("utf-8")
                    if len(data) < min_bytes or len(data) > 4096:
                        continue
                    idx += 1
                    out_file = repo_dir / f"{idx:04d}_oneliner.ps1"
                    try:
                        out_file.write_bytes(data)
                    except OSError:
                        continue
                    records.append(
                        {
                            "repo": f"{full_name}#{idx // 25}",
                            "source_tag": tag,
                            "branch": branch,
                            "license": "NONE",
                            "surface": "cmdline_4688" if "powershell" in cmd_str.lower() else "scriptblock_4104",
                            "rel_path": info.filename,
                            "local_path": str(out_file),
                            "bytes": len(data),
                            "sha256": hashlib.sha256(data).hexdigest(),
                        }
                    )
    return records


def ingest_extra_dir(extra_dir: Path, out_dir: Path, min_bytes: int, max_bytes: int) -> list[dict]:
    """Optionally ingest local malicious .ps1 samples into manifest format."""
    if not extra_dir.exists():
        return []
    dest_dir = out_dir / "local_extra"
    dest_dir.mkdir(parents=True, exist_ok=True)
    records = []
    for idx, src in enumerate(sorted(extra_dir.rglob("*.ps1")), 1):
        try:
            data = src.read_bytes()
        except OSError:
            continue
        if len(data) < min_bytes or len(data) > max_bytes:
            continue
        dst = dest_dir / f"{idx:04d}_{safe_name(src.name)}"
        try:
            dst.write_bytes(data)
        except OSError:
            continue
        records.append(
            {
                "repo": "local_extra",
                "source_tag": "local",
                "branch": "local",
                "license": "NONE",
                "rel_path": src.name,
                "local_path": str(dst),
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        )
    return records


def main() -> None:
    parser = argparse.ArgumentParser(description="Collect malicious PowerShell scripts (CCS '19 sources)")
    parser.add_argument("--out-dir", default="data/malicious_raw")
    parser.add_argument("--extra-dir", default="", help="Optional local folder with extra malicious .ps1 samples")
    parser.add_argument("--min-bytes", type=int, default=45)
    parser.add_argument("--max-bytes", type=int, default=51200)
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    headers = build_headers()

    all_records: list[dict] = []
    for src in tqdm(DEFAULT_SOURCES, desc="Collecting malicious repos", unit="repo"):
        recs = download_repo_malicious(src, out_dir, args.min_bytes, args.max_bytes, headers)
        all_records.extend(recs)
        tqdm.write(f"  [+] {src['repo']}: {len(recs)} .ps1 files")

    if args.extra_dir:
        extra_recs = ingest_extra_dir(Path(args.extra_dir), out_dir, args.min_bytes, args.max_bytes)
        all_records.extend(extra_recs)
        print(f"  [+] local_extra: {len(extra_recs)} .ps1 files")

    seen_shas: set[str] = set()
    dedup_records: list[dict] = []
    for rec in all_records:
        sha = rec.get("sha256", "")
        if sha and sha in seen_shas:
            continue
        if sha:
            seen_shas.add(sha)
        dedup_records.append(rec)

    manifest_path = out_dir / "manifest.jsonl"
    with manifest_path.open("w", encoding="utf-8") as fp:
        for rec in dedup_records:
            fp.write(json.dumps(rec, ensure_ascii=False) + "\n")

    print(f"[+] Collected {len(dedup_records)} unique malicious .ps1 scripts (filtered {len(all_records) - len(dedup_records)} dup SHA-256) -> {manifest_path}")


if __name__ == "__main__":
    main()
