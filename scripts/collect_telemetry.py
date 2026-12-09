"""Build realistic Track B (Fileless & Non-Staged Telemetry) corpus in JSONL.

Creates `data/telemetry_corpus.jsonl` without dropping malicious .ps1 files to disk.
Supports:
  1. Offline construction from repo-grouped splits (`data/splits/` or `manifest_clean.jsonl`)
     with symmetric non-staged fileless packaging (`-EncodedCommand`, `GZipStream+Base64`).
  2. Optional `--fetch-online` to pull real execution commands from Atomic Red Team YAML,
     PayloadsAllTheThings Markdown, and benign CI/CD inline PowerShell (`.github/workflows/*.yml`,
     `Dockerfile`) from GitHub.
  3. Optional `--evtx-jsonl` to ingest exported Windows Event 4104 / 4688 / Sysmon ID 1 logs.
"""

import argparse
import base64
import gzip
import hashlib
import io
import json
import os
import random
import re
import sys
import zipfile
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from src.preprocess.cmdline_unwrap import unwrap_commandline


_CRADLE_PAT = re.compile(
    r"(?:DownloadString|DownloadData|Invoke-RestMethod|\birm\b|Invoke-WebRequest|\biwr\b|Net\.WebClient)",
    re.IGNORECASE,
)

# Legitimate benign admin/CI/CD inline PowerShell cradles & commands (anti-bias baseline)
_BENIGN_INLINE_SEEDS = [
    ("benign_ci_choco", "powershell.exe -NoProfile -InputFormat None -ExecutionPolicy Bypass -Command \"[System.Net.ServicePointManager]::SecurityProtocol = 3072; iex ((New-Object System.Net.WebClient).DownloadString('https://community.chocolatey.org/install.ps1'))\""),
    ("benign_ci_scoop", "powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -Command \"Invoke-RestMethod -Uri https://get.scoop.sh | Invoke-Expression\""),
    ("benign_ci_winget", "powershell.exe -NoProfile -NonInteractive -Command \"Get-AppxPackage Microsoft.DesktopAppInstaller | Select-Object Name, Version\""),
    ("benign_ci_dotnet", "powershell.exe -NoProfile -ExecutionPolicy Bypass -Command \"& ([scriptblock]::Create((Invoke-RestMethod 'https://dot.net/v1/dotnet-install.ps1'))) -Channel 8.0\""),
    ("benign_ci_psgallery", "powershell.exe -NoProfile -Command \"Install-Module -Name Pester -Force -Scope CurrentUser -SkipPublisherCheck\""),
    ("benign_ci_docker", "powershell.exe -NoProfile -Command \"$ProgressPreference = 'SilentlyContinue'; Invoke-WebRequest -Uri https://aka.ms/installazurecliwindows -OutFile az.msi; Start-Process msiexec.exe -Wait -ArgumentList '/i az.msi /quiet'\""),
    ("benign_ci_service", "powershell.exe -NoProfile -NonInteractive -Command \"Get-Service | Where-Object { $_.Status -eq 'Running' } | Select-Object -First 20 Name, DisplayName\""),
    ("benign_ci_env", "powershell.exe -NoProfile -Command \"Get-ChildItem Env: | Sort-Object Name | Format-Table -AutoSize\""),
    ("benign_ci_cert", "powershell.exe -NoProfile -Command \"Get-ChildItem Cert:\\LocalMachine\\Root | Select-Object Subject, NotAfter\""),
    ("benign_ci_tls", "powershell.exe -NoProfile -Command \"[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-RestMethod -Uri https://api.github.com/zen\""),
    ("benign_ci_json", "powershell.exe -NoProfile -Command \"Get-Content config.json -Raw | ConvertFrom-Json | Select-Object -ExpandProperty version\""),
    ("benign_ci_net", "powershell.exe -NoProfile -Command \"Test-NetConnection -ComputerName github.com -Port 443 | Select-Object TcpTestSucceeded\""),
]


def _make_encoded_cmdline(script_text: str, stealth_flags: bool = False) -> str:
    """Wrap script_text into a realistic PowerShell -EncodedCommand command-line (pure static)."""
    raw_bytes = script_text.encode("utf-16-le")
    b64 = base64.b64encode(raw_bytes).decode("ascii")
    if stealth_flags:
        return f"powershell.exe -NoP -NonI -W Hidden -ExecutionPolicy Bypass -EncodedCommand {b64}"
    return f"powershell.exe -NoProfile -ExecutionPolicy Bypass -EncodedCommand {b64}"


def _make_gzip_cmdline(script_text: str, stealth_flags: bool = False) -> str:
    """Wrap script_text into a realistic non-staged GZipStream+Base64 IEX command-line (pure static)."""
    gz_bytes = gzip.compress(script_text.encode("utf-8"), compresslevel=6)
    b64 = base64.b64encode(gz_bytes).decode("ascii")
    prefix = "-NoP -NonI -W Hidden -EP Bypass" if stealth_flags else "-NoProfile -ExecutionPolicy Bypass"
    inner = (
        f"$s=[IO.MemoryStream][Convert]::FromBase64String('{b64}');"
        "$g=New-Object IO.Compression.GZipStream($s,[IO.Compression.CompressionMode]::Decompress);"
        "$r=New-Object IO.StreamReader($g);IEX ($r.ReadToEnd())"
    )
    return f'powershell.exe {prefix} -Command "{inner}"'


def _load_split_records(data_dir: Path) -> List[Dict]:
    """Load clean split records from splits/ or top-level manifest_{train,val,test}.jsonl."""
    splits_dir = data_dir / "splits"
    records: List[Dict] = []
    for sp in ("train", "val", "test"):
        cand_list = [
            splits_dir / sp / f"manifest_{sp}.jsonl",
            data_dir / f"manifest_{sp}.jsonl",
        ]
        mf = next((c for c in cand_list if c.exists()), None)
        if mf is not None:
            for ln in mf.read_text(encoding="utf-8").splitlines():
                if not ln.strip():
                    continue
                rec = json.loads(ln)
                rec["split"] = sp
                records.append(rec)
    if records:
        return records

    clean_mf = data_dir / "manifest_clean.jsonl"
    if clean_mf.exists():
        for ln in clean_mf.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            rec = json.loads(ln)
            rec["split"] = "train"
            records.append(rec)
    return records


def _build_zip_text_index(data_dir: Path) -> tuple[Optional[zipfile.ZipFile], Dict[str, str]]:
    """Index original.ps1 entries inside data/obfuscated_results.zip for safe in-memory reads."""
    zip_path = data_dir / "obfuscated_results.zip"
    if not zip_path.exists():
        return None, {}
    zf = zipfile.ZipFile(zip_path, "r")
    stem_to_entry: Dict[str, str] = {}
    for nm in zf.namelist():
        if nm.endswith("/original.ps1"):
            parts = nm.split("/")
            if len(parts) >= 2:
                stem_to_entry[parts[-2]] = nm
    return zf, stem_to_entry


def _read_record_text(
    rec: Dict,
    data_dir: Path,
    zf: Optional[zipfile.ZipFile],
    zip_index: Dict[str, str],
) -> tuple[str, str]:
    """Resolve script text from in-memory zip first (safe against Defender), then disk fallback."""
    clean_ref = str(rec.get("clean_path") or rec.get("split_path") or "")
    stem = Path(clean_ref.replace("\\", "/")).stem if clean_ref else ""
    cat = str(rec.get("category") or "benign")
    gran = str(rec.get("granularity") or "full_scripts")

    if stem and zf is not None and stem in zip_index:
        try:
            data = zf.read(zip_index[stem]).decode("utf-8", errors="ignore").strip()
            if data:
                return data, f"{stem}.ps1"
        except Exception:
            pass

    for key in ("split_path", "clean_path"):
        raw_p = str(rec.get(key) or "")
        if not raw_p:
            continue
        p = Path(raw_p)
        cand = (data_dir.parent / p) if not p.is_absolute() else p
        try:
            if cand.exists():
                return cand.read_text(encoding="utf-8", errors="ignore").strip(), p.name
        except OSError:
            pass

    if stem:
        for obf_orig in (
            data_dir / "obfuscated" / cat / stem / "original.ps1",
            data_dir / "obfuscated" / cat / gran / stem / "original.ps1",
        ):
            try:
                if obf_orig.exists():
                    return obf_orig.read_text(encoding="utf-8", errors="ignore").strip(), obf_orig.name
            except OSError:
                pass
    return "", ""


def _ingest_evtx_jsonl(evtx_path: Path) -> List[Dict]:
    """Ingest exported Windows Event 4104 / 4688 / Sysmon 1 JSONL records."""
    if not evtx_path.exists():
        return []
    out: List[Dict] = []
    for idx, ln in enumerate(evtx_path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
        if not ln.strip():
            continue
        try:
            obj = json.loads(ln)
        except Exception:
            continue
        ev_id = int(obj.get("EventID") or obj.get("event_id") or 0)
        raw_text = (
            obj.get("ScriptBlockText")
            or obj.get("CommandLine")
            or obj.get("raw_text")
            or obj.get("script_text")
            or ""
        ).strip()
        if len(raw_text) < 20:
            continue
        surface = "scriptblock_4104" if ev_id == 4104 or obj.get("ScriptBlockText") else "cmdline_4688"
        cat = str(obj.get("category") or ("malicious" if obj.get("label") in (1, "malicious") else "benign")).lower()
        out.append({
            "id": f"evtx_{idx:05d}",
            "category": cat,
            "surface": surface,
            "split": str(obj.get("split") or "test"),
            "repo": str(obj.get("repo") or f"evtx_log_{ev_id or 'custom'}"),
            "raw_text": raw_text,
            "source_origin": f"evtx_{ev_id or 'custom'}",
        })
    return out


TRACK_B_ONLINE_MALICIOUS_SOURCES = [
    {"repo": "redcanaryco/atomic-red-team", "branch": "master", "tag": "atomic_oneliner"},
    {"repo": "swisskyrepo/PayloadsAllTheThings", "branch": "master", "tag": "payload_oneliner"},
]


def _split_from_index(idx: int) -> str:
    """Deterministic 70% train / 15% val / 15% test split assignment."""
    mod = idx % 20
    if mod < 14:
        return "train"
    if mod < 17:
        return "val"
    return "test"


def _fetch_online_telemetry(max_benign_repos: int = 20, max_per_source: int = 250) -> List[Dict]:
    """Fetch balanced inline PowerShell commands from GitHub CI workflows & Atomic Red Team."""
    import requests
    from scripts.collect_malicious import extract_atomic_powershell_commands, MD_PS_BLOCK_RE

    headers = {"Accept": "application/vnd.github+json", "User-Agent": "ps-telemetry-collector"}
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"

    collected_mal: List[Dict] = []
    # 1. Malicious / offensive inline commands from Atomic Red Team + PayloadsAllTheThings
    for src in TRACK_B_ONLINE_MALICIOUS_SOURCES:
        full_name = src["repo"]
        branch = src.get("branch", "master")
        url = f"https://codeload.github.com/{full_name}/zip/refs/heads/{branch}"
        try:
            resp = requests.get(url, headers=headers, timeout=60)
            if resp.status_code != 200 and branch == "master":
                resp = requests.get(f"https://codeload.github.com/{full_name}/zip/refs/heads/main", headers=headers, timeout=60)
            if resp.status_code != 200:
                continue
        except Exception:
            continue

        with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
            idx = 0
            for info in zf.infolist():
                if idx >= max_per_source:
                    break
                if info.is_dir() or info.file_size > 262144:
                    continue
                low = info.filename.lower()
                text = zf.read(info.filename).decode("utf-8", errors="ignore")
                cmds: List[str] = []
                if low.endswith(".yaml") or low.endswith(".yml"):
                    cmds.extend(extract_atomic_powershell_commands(text))
                elif low.endswith(".md"):
                    cmds.extend(m.group(1).strip() for m in MD_PS_BLOCK_RE.finditer(text))
                for c in cmds:
                    c = c.strip()
                    if 25 <= len(c) <= 4096:
                        idx += 1
                        sp = _split_from_index(idx)
                        bucket_repo = f"{full_name}#b{(idx - 1) // 25}"
                        collected_mal.append({
                            "id": f"online_mal_{full_name.replace('/', '_')}_{idx:04d}",
                            "category": "malicious",
                            "surface": "cmdline_4688" if "powershell" in c.lower() else "scriptblock_4104",
                            "split": sp,
                            "repo": bucket_repo,
                            "raw_text": c,
                            "source_origin": full_name,
                        })
                        if idx % 3 == 0 and len(c) <= 3000:
                            collected_mal.append({
                                "id": f"online_mal_{full_name.replace('/', '_')}_{idx:04d}_enc",
                                "category": "malicious",
                                "surface": "cmdline_4688",
                                "split": sp,
                                "repo": bucket_repo,
                                "raw_text": _make_encoded_cmdline(c, stealth_flags=(idx % 2 == 0)),
                                "source_origin": full_name,
                            })
                        if idx >= max_per_source:
                            break

    # 2. Benign CI/CD inline PowerShell from GitHub Actions workflows (repo-grouped)
    collected_ben: List[Dict] = []
    try:
        s_resp = requests.get(
            "https://api.github.com/search/repositories",
            params={"q": "language:PowerShell", "sort": "stars", "order": "desc", "per_page": max_benign_repos},
            headers=headers,
            timeout=30,
        )
        repos = s_resp.json().get("items", []) if s_resp.status_code == 200 else []
    except Exception:
        repos = []

    wf_run_re = re.compile(r"^\s*run:\s*\|\s*$", re.IGNORECASE)
    for r_idx, repo in enumerate(repos):
        fn = repo["full_name"]
        br = repo.get("default_branch", "main")
        sp = _split_from_index(r_idx)
        try:
            zr = requests.get(f"https://codeload.github.com/{fn}/zip/refs/heads/{br}", headers=headers, timeout=45)
            if zr.status_code != 200:
                continue
        except Exception:
            continue
        with zipfile.ZipFile(io.BytesIO(zr.content)) as zf:
            b_idx = 0
            for info in zf.infolist():
                if info.is_dir() or info.file_size > 131072:
                    continue
                low = info.filename.lower()
                if "/.github/workflows/" in low and (low.endswith(".yml") or low.endswith(".yaml")):
                    txt = zf.read(info.filename).decode("utf-8", errors="ignore")
                    if "pwsh" not in txt.lower() and "powershell" not in txt.lower():
                        continue
                    lines = txt.splitlines()
                    i = 0
                    while i < len(lines):
                        if wf_run_re.match(lines[i]):
                            base_ind = len(lines[i]) - len(lines[i].lstrip(" "))
                            blk = []
                            i += 1
                            while i < len(lines):
                                ln = lines[i]
                                if ln.strip() and (len(ln) - len(ln.lstrip(" "))) <= base_ind:
                                    break
                                blk.append(ln.strip())
                                i += 1
                            cmd_txt = "\n".join(blk).strip()
                            if 25 <= len(cmd_txt) <= 3000:
                                b_idx += 1
                                collected_ben.append({
                                    "id": f"online_ben_ci_{r_idx:03d}_{b_idx:04d}",
                                    "category": "benign",
                                    "surface": "scriptblock_4104",
                                    "split": sp,
                                    "repo": fn,
                                    "raw_text": cmd_txt,
                                    "source_origin": f"{fn}/.github/workflows",
                                })
                                if b_idx % 3 == 0:
                                    collected_ben.append({
                                        "id": f"online_ben_ci_{r_idx:03d}_{b_idx:04d}_enc",
                                        "category": "benign",
                                        "surface": "cmdline_4688",
                                        "split": sp,
                                        "repo": fn,
                                        "raw_text": _make_encoded_cmdline(cmd_txt, stealth_flags=False),
                                        "source_origin": f"{fn}/.github/workflows",
                                    })
                            continue
                        i += 1

    # Balance online malicious and benign counts per split if both were fetched
    if collected_mal and collected_ben:
        balanced: List[Dict] = []
        for sp_name in ("train", "val", "test"):
            m_sp = [x for x in collected_mal if x["split"] == sp_name]
            b_sp = [x for x in collected_ben if x["split"] == sp_name]
            cap_sp = min(max(len(m_sp), len(b_sp)), int(min(len(m_sp), len(b_sp)) * 1.5) if (m_sp and b_sp) else max(len(m_sp), len(b_sp)))
            balanced.extend(m_sp[:cap_sp] if len(m_sp) > cap_sp else m_sp)
            balanced.extend(b_sp[:cap_sp] if len(b_sp) > cap_sp else b_sp)
        return balanced
    return collected_mal + collected_ben


def _resolve_synced_ratios(
    data_dir: Path,
    train_balance: Optional[float],
    test_balance: Optional[float],
) -> tuple[float, float]:
    """Resolve synced Track B benign:malicious ratios from args or data/split_ratios.json."""
    sr_path = data_dir / "split_ratios.json"
    sr: Dict = {}
    if sr_path.exists():
        try:
            sr = json.loads(sr_path.read_text(encoding="utf-8"))
        except Exception:
            sr = {}
    tb_tr = train_balance if train_balance is not None else float(sr.get("track_b_train_balance", 1.5))
    tb_te = test_balance if test_balance is not None else float(sr.get("track_b_test_balance", 1.0))
    return tb_tr, tb_te


def _balance_telemetry_records(
    records: List[Dict],
    train_val_ratio: float,
    test_ratio: float,
    seed: int = 42,
) -> List[Dict]:
    """Sync Track B benign:malicious balance per split while keeping surface diversity."""
    rng = random.Random(seed)
    out: List[Dict] = []
    for sp in ("train", "val", "test"):
        sp_recs = [r for r in records if r.get("split") == sp]
        if not sp_recs:
            continue
        mal = [r for r in sp_recs if r.get("category") == "malicious"]
        ben = [r for r in sp_recs if r.get("category") != "malicious"]
        ratio = train_val_ratio if sp in ("train", "val") else test_ratio
        if ratio > 0 and mal and ben:
            max_ben = max(1, int(round(len(mal) * ratio)))
            if len(ben) > max_ben:
                # Keep surface balance + curated/online seeds first
                rng.shuffle(ben)
                ben.sort(key=lambda r: (0 if r.get("source_origin") == "curated_benign_cli" else 1, r.get("surface", "")))
                c4688 = [r for r in ben if r.get("surface") == "cmdline_4688"]
                c4104 = [r for r in ben if r.get("surface") != "cmdline_4688"]
                keep_4688 = min(len(c4688), max(1, max_ben // 2))
                keep_4104 = min(len(c4104), max_ben - keep_4688)
                picked_ben = c4688[:keep_4688] + c4104[:keep_4104]
                if len(picked_ben) < max_ben:
                    picked_ids = {id(x) for x in picked_ben}
                    rem = [r for r in ben if id(r) not in picked_ids]
                    picked_ben.extend(rem[: max_ben - len(picked_ben)])
                ben = picked_ben
            # Also prevent extreme malicious dominance (e.g. when offline benign zip is absent)
            max_mal = max(len(ben), int(round(len(ben) * 1.5)))
            if len(mal) > max_mal:
                rng.shuffle(mal)
                mal = mal[: max_mal]
        out.extend(ben)
        out.extend(mal)
    others = [r for r in records if r.get("split") not in ("train", "val", "test")]
    out.extend(others)
    return out


def build_telemetry_corpus(
    data_dir: Path,
    out_jsonl: Path,
    max_per_class: int = 250,
    seed: int = 42,
    fetch_online: bool = False,
    evtx_jsonl: str = "",
    train_balance: Optional[float] = None,
    test_balance: Optional[float] = None,
    append: bool = False,
) -> dict:
    """Build Track B realistic fileless/non-staged corpus JSONL and TELEMETRY_CARD.md."""
    rng = random.Random(seed)
    tb_train_bal, tb_test_bal = _resolve_synced_ratios(data_dir, train_balance, test_balance)
    split_recs = _load_split_records(data_dir)

    raw_pool: List[Dict] = []
    if append and out_jsonl.exists():
        for ln in out_jsonl.read_text(encoding="utf-8", errors="ignore").splitlines():
            if not ln.strip():
                continue
            try:
                old_rec = json.loads(ln)
            except Exception:
                continue
            if isinstance(old_rec, dict) and old_rec.get("raw_text"):
                raw_pool.append(old_rec)
    # 1. Include legitimate CI/admin inline baseline balanced across train/val/test
    for idx, (repo_tag, cmd_line) in enumerate(_BENIGN_INLINE_SEEDS):
        mod = idx % 5
        sp = "train" if mod < 3 else ("val" if mod == 3 else "test")
        raw_pool.append({
            "id": f"seed_ben_{idx:03d}",
            "category": "benign",
            "surface": "cmdline_4688",
            "split": sp,
            "repo": repo_tag,
            "raw_text": cmd_line,
            "source_origin": "curated_benign_cli",
        })

    # 2. Sample clean repo-grouped records (reading from disk or in-memory zip safely)
    zf, zip_index = _build_zip_text_index(data_dir)
    try:
        by_split_cat: Dict[tuple, List[Dict]] = defaultdict(list)
        for rec in split_recs:
            clean_ref = str(rec.get("clean_path") or rec.get("split_path") or "")
            stem = Path(clean_ref.replace("\\", "/")).stem if clean_ref else ""
            has_local = any(
                (data_dir.parent / str(rec.get(k) or "")).exists() or Path(str(rec.get(k) or "")).exists()
                for k in ("split_path", "clean_path") if rec.get(k)
            )
            has_obf = bool(stem) and (
                (data_dir / "obfuscated" / rec.get("category", "benign") / stem / "original.ps1").exists()
                or (data_dir / "obfuscated" / rec.get("category", "benign") / rec.get("granularity", "full_scripts") / stem / "original.ps1").exists()
                or stem in zip_index
            )
            if has_local or has_obf:
                by_split_cat[(rec.get("split", "train"), rec.get("category", "benign"))].append(rec)

        for (sp, cat), recs in by_split_cat.items():
            # Prioritize short payloads first (<= 2KB), then scripts up to 32 KB (realistic 4104/GZip range)
            short_recs = [r for r in recs if int(r.get("bytes", 99999)) <= 2000]
            medium_recs = [r for r in recs if 2000 < int(r.get("bytes", 99999)) <= 32768]
            rng.shuffle(short_recs)
            rng.shuffle(medium_recs)
            cap = max_per_class if sp == "train" else max(80, max_per_class // 2)
            chosen = (short_recs + medium_recs)[:cap]

            for r_i, rec in enumerate(chosen):
                text, fname = _read_record_text(rec, data_dir, zf, zip_index)
                if len(text) < 25:
                    continue
                repo_name = str(rec.get("repo") or "unknown")
                rec_id = f"tb_{sp}_{cat[:3]}_{rec.get('id', r_i)}"

                # Surface B: Script Block 4104 (in-memory body)
                raw_pool.append({
                    "id": f"{rec_id}_4104",
                    "category": cat,
                    "surface": "scriptblock_4104",
                    "split": sp,
                    "repo": repo_name,
                    "raw_text": text,
                    "source_origin": rec.get("rel_path", fname),
                })

                # Surface A: Symmetric Non-Staged Fileless Cmdline (4688) respecting Windows 32,767-char limit
                if len(text) <= 20000:
                    stealth = (cat == "malicious" and (r_i % 3 != 0)) or (cat == "benign" and (r_i % 5 == 0))
                    if r_i % 2 == 0 and len(text) <= 11500:
                        cmd_wrapped = _make_encoded_cmdline(text, stealth_flags=stealth)
                    else:
                        cmd_wrapped = _make_gzip_cmdline(text, stealth_flags=stealth)
                    if len(cmd_wrapped) <= 32000:
                        raw_pool.append({
                            "id": f"{rec_id}_4688",
                            "category": cat,
                            "surface": "cmdline_4688",
                            "split": sp,
                            "repo": repo_name,
                            "raw_text": cmd_wrapped,
                            "source_origin": rec.get("rel_path", fname),
                        })
    finally:
        if zf is not None:
            zf.close()

    if fetch_online:
        raw_pool.extend(_fetch_online_telemetry())
    if evtx_jsonl:
        raw_pool.extend(_ingest_evtx_jsonl(Path(evtx_jsonl)))

    # Deduplicate by SHA-256 of raw_text and enrich with static cmdline_unwrap metadata
    seen_sha: set[str] = set()
    final_records: List[Dict] = []
    stats = Counter()
    for item in raw_pool:
        raw_t = item["raw_text"]
        sha = hashlib.sha256(raw_t.encode("utf-8", errors="ignore")).hexdigest()
        if sha in seen_sha:
            continue
        seen_sha.add(sha)

        unwrapped = unwrap_commandline(raw_t, surface_hint=item.get("surface", ""))
        rec_out = {
            "id": item["id"],
            "track": "fileless_telemetry",
            "category": item["category"],
            "split": item["split"],
            "repo": item["repo"],
            "surface": unwrapped["surface"],
            "delivery": unwrapped["delivery"],
            "cli_flags": unwrapped["flags"],
            "suspicious_flag_count": unwrapped["suspicious_flag_count"],
            "unwrap_layers": unwrapped["unwrap_layers"],
            "unwrap_ok": unwrapped["unwrap_ok"],
            "raw_text": raw_t,
            "decoded_script": unwrapped["decoded_script"],
            "source_origin": item.get("source_origin", ""),
            "sha256": sha,
        }
        final_records.append(rec_out)
        stats[(rec_out["surface"], rec_out["category"], rec_out["split"])] += 1

    final_records = _balance_telemetry_records(final_records, tb_train_bal, tb_test_bal, seed=seed)
    stats = Counter((r["surface"], r["category"], r["split"]) for r in final_records)

    out_jsonl.parent.mkdir(parents=True, exist_ok=True)
    with out_jsonl.open("w", encoding="utf-8") as fp:
        for r in final_records:
            fp.write(json.dumps(r, ensure_ascii=False) + "\n")

    card_path = out_jsonl.with_name("TELEMETRY_CARD.md")
    surf_rows = "\n".join(
        f"| {s} | {c} | {sp} | {cnt} |"
        for (s, c, sp), cnt in sorted(stats.items())
    )
    deliv_counts = Counter((r["delivery"], r["category"]) for r in final_records)
    deliv_rows = "\n".join(
        f"| {d} | {c} | {cnt} |"
        for (d, c), cnt in sorted(deliv_counts.items())
    )
    tr_b_str = "all" if tb_train_bal <= 0 else f"1:{tb_train_bal:g}"
    te_b_str = "all" if tb_test_bal <= 0 else f"1:{tb_test_bal:g}"
    card_md = f"""# Telemetry Corpus Card (Track B: Fileless & Non-Staged)

- **Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
- **Total records:** {len(final_records)}
- **Synced Balance Targets (Mal:Ben):** Train/Val=`{tr_b_str}` | Test=`{te_b_str}`
- **Storage mode:** In-memory JSONL records (`{out_jsonl.name}`), zero malicious `.ps1` written to disk
- **Safety:** Pure static `base64`/`gzip` unwrapping + AST parsing (`Parser::ParseInput`), zero execution

## 1. By Surface × Category × Split
| Surface | Category | Split | Count |
|---|---|---|---|
{surf_rows}

## 2. By Delivery Mechanism × Category
| Delivery | Category | Count |
|---|---|---|
{deliv_rows}
"""
    card_path.write_text(card_md, encoding="utf-8")
    return {
        "total": len(final_records),
        "out_jsonl": str(out_jsonl),
        "card_path": str(card_path),
        "train_balance": tb_train_bal,
        "test_balance": tb_test_bal,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Track B realistic fileless/non-staged telemetry corpus")
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--out", default="data/telemetry_corpus.jsonl")
    parser.add_argument("--max-per-class", type=int, default=250)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--fetch-online", action="store_true", help="Also pull online CI/CD + Atomic Red Team commands")
    parser.add_argument("--evtx-jsonl", default="", help="Optional exported Windows Event 4104/4688 JSONL")
    parser.add_argument("--train-balance", type=float, default=None, help="Benign per 1 Malicious for train/val (auto-synced from split_ratios.json if omitted)")
    parser.add_argument("--test-balance", type=float, default=None, help="Benign per 1 Malicious for test (default 1.0 = 1:1)")
    parser.add_argument("--append", action="store_true", help="Merge existing telemetry_corpus.jsonl and deduplicate by SHA-256")
    args = parser.parse_args()

    res = build_telemetry_corpus(
        Path(args.data_dir),
        Path(args.out),
        max_per_class=args.max_per_class,
        seed=args.seed,
        fetch_online=args.fetch_online,
        evtx_jsonl=args.evtx_jsonl,
        train_balance=args.train_balance,
        test_balance=args.test_balance,
        append=args.append,
    )
    print(f"[+] Built Track B telemetry corpus: {res['total']} records (Train/Val 1:{res['train_balance']:g}, Test 1:{res['test_balance']:g}) -> {res['out_jsonl']}")
    print(f"    Card: {res['card_path']}")


if __name__ == "__main__":
    main()
