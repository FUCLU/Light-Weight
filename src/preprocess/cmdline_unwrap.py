"""Static CLI wrapper and non-staged payload unwrapper for fileless PowerShell telemetry.

Handles Windows Process Creation command-lines (Event ID 4688 / Sysmon ID 1) and
in-memory Script Blocks (Event ID 4104 / AMSI) using pure static decoding only
(never executes any PowerShell or shell code).
"""

import base64
import gzip
import re
import zlib
from typing import Dict, List, Optional


_PS_BIN_RE = re.compile(
    r"^\s*(?:[\"']?(?:[A-Za-z]:\\[^\"'\s]*\\)?(?:cmd(?:\.exe)?\s+/[ck]\s+)?[\"']?"
    r"(?:[A-Za-z]:\\[^\"'\s]*\\)?(?:powershell|pwsh)(?:\.exe)?[\"']?)\s+(?P<rest>.+)$",
    re.IGNORECASE | re.DOTALL,
)

_ENC_FLAG_RE = re.compile(
    r"(?:^|\s)[-/](?:e|ec|en|enc|enco|encod|encoded|encodedc|encodedco|encodedcom|encodedcomm|encodedcomma|encodedcomman|encodedcommand)\s+[\"']?(?P<b64>[A-Za-z0-9+/=]{12,})[\"']?",
    re.IGNORECASE,
)

_CMD_FLAG_RE = re.compile(
    r"(?:^|\s)[-/](?:c|co|com|comm|comma|comman|command)\s+(?P<body>.+)$",
    re.IGNORECASE | re.DOTALL,
)

_SUSPICIOUS_FLAG_PATTERNS = {
    "nop": re.compile(r"(?:^|\s)[-/]nop(?:rofile)?(?=\s|$)", re.IGNORECASE),
    "noni": re.compile(r"(?:^|\s)[-/]noni(?:nteractive)?(?=\s|$)", re.IGNORECASE),
    "hidden": re.compile(r"(?:^|\s)[-/]w(?:indowstyle)?\s+(?:hidden|h|1)(?=\s|$)", re.IGNORECASE),
    "bypass": re.compile(r"(?:^|\s)[-/](?:ep|exec|executionpolicy)\s+(?:bypass|unrestricted)(?=\s|$)", re.IGNORECASE),
    "enc": re.compile(r"(?:^|\s)[-/](?:e|ec|enc|encodedcommand)(?=\s|$)", re.IGNORECASE),
    "sta": re.compile(r"(?:^|\s)[-/]sta(?=\s|$)", re.IGNORECASE),
}

_GZIP_B64_RE = re.compile(
    r"(?:GZipStream|DeflateStream).*?FromBase64String\(\s*[\"']([A-Za-z0-9+/=\s]{16,})[\"']\s*\)|"
    r"FromBase64String\(\s*[\"']([A-Za-z0-9+/=\s]{16,})[\"']\s*\).*?(?:GZipStream|DeflateStream)",
    re.IGNORECASE | re.DOTALL,
)

_PLAIN_B64_IEX_RE = re.compile(
    r"(?:UTF8|Unicode|ASCII)\.GetString\(\s*\[(?:System\.)?Convert\]::FromBase64String\(\s*[\"']([A-Za-z0-9+/=\s]{16,})[\"']\s*\)\s*\)",
    re.IGNORECASE | re.DOTALL,
)

_CRADLE_RE = re.compile(
    r"(?:DownloadString|DownloadData|DownloadFile|Invoke-RestMethod|\birm\b|Invoke-WebRequest|\biwr\b|Net\.WebClient|Msxml2\.XMLHTTP|WinHttp\.WinHttpRequest|Start-BitsTransfer)",
    re.IGNORECASE,
)

_IEX_RE = re.compile(
    r"(?:Invoke-Expression|\biex\b|&\s*\(?\s*['\"]iex['\"]|\.\s*\(\s*\$env:comspec|ScriptBlock\]::Create)",
    re.IGNORECASE,
)


def decode_base64_ps(b64_text: str) -> Optional[str]:
    """Decode PowerShell Base64 payload (UTF-16LE preferred, UTF-8 fallback)."""
    cleaned = re.sub(r"\s+", "", b64_text or "")
    if len(cleaned) < 8:
        return None
    pad = len(cleaned) % 4
    if pad:
        cleaned += "=" * (4 - pad)
    try:
        raw = base64.b64decode(cleaned, validate=False)
    except Exception:
        return None
    if not raw:
        return None

    # PowerShell -EncodedCommand uses UTF-16LE (many alternating 0x00 bytes for ASCII)
    if len(raw) >= 4 and raw[1::2].count(0) >= max(1, len(raw) // 6):
        try:
            text = raw.decode("utf-16-le", errors="strict").strip("\x00\r\n\t ")
            if text and sum(ch.isprintable() or ch in "\r\n\t" for ch in text) / len(text) >= 0.85:
                return text
        except Exception:
            pass

    for enc in ("utf-8", "utf-16-le", "latin-1"):
        try:
            text = raw.decode(enc, errors="strict").strip("\x00\r\n\t ")
            if text and sum(ch.isprintable() or ch in "\r\n\t" for ch in text) / len(text) >= 0.85:
                return text
        except Exception:
            continue
    return None


def try_decompress_b64(b64_text: str, is_deflate: bool = False) -> Optional[str]:
    """Statically decompress a Base64-encoded GZip or Deflate PowerShell stream."""
    cleaned = re.sub(r"\s+", "", b64_text or "")
    if len(cleaned) < 12:
        return None
    pad = len(cleaned) % 4
    if pad:
        cleaned += "=" * (4 - pad)
    try:
        raw = base64.b64decode(cleaned, validate=False)
    except Exception:
        return None
    if not raw:
        return None

    data = None
    attempts = (
        [lambda b: zlib.decompress(b, -zlib.MAX_WBITS), gzip.decompress, zlib.decompress]
        if is_deflate
        else [gzip.decompress, lambda b: zlib.decompress(b, -zlib.MAX_WBITS), zlib.decompress]
    )
    for fn in attempts:
        try:
            data = fn(raw)
            if data:
                break
        except Exception:
            continue
    if not data:
        return None

    for enc in ("utf-8-sig", "utf-8", "utf-16-le", "latin-1"):
        try:
            text = data.decode(enc, errors="strict").strip("\x00\r\n\t ")
            if text and sum(ch.isprintable() or ch in "\r\n\t" for ch in text) / len(text) >= 0.85:
                return text
        except Exception:
            continue
    return None


def classify_delivery(raw_text: str, decoded_text: str, is_cmdline: bool, unwrap_layers: List[str]) -> str:
    """Classify PowerShell payload delivery mechanism for surface-aware reporting."""
    combined = f"{raw_text}\n{decoded_text}"
    if "gzip_b64" in unwrap_layers or "deflate_b64" in unwrap_layers:
        return "non_staged_compressed"
    if "encoded_command" in unwrap_layers or "b64_getstring" in unwrap_layers:
        if _CRADLE_RE.search(decoded_text) and len(decoded_text.splitlines()) <= 6:
            return "staged_cradle"
        return "non_staged_encoded"
    if _CRADLE_RE.search(combined) and _IEX_RE.search(combined) and len(decoded_text.splitlines()) <= 8:
        return "staged_cradle"
    non_empty = [ln for ln in decoded_text.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    if is_cmdline or (len(non_empty) <= 5 and len(decoded_text) <= 1500):
        return "inline_command"
    return "full_script"


def unwrap_commandline(raw_text: str, surface_hint: str = "") -> Dict:
    """Unwrap PowerShell CLI wrappers, -EncodedCommand, and Base64/GZip streams statically."""
    text = (raw_text or "").strip()
    flags_found: List[str] = []
    unwrap_layers: List[str] = []

    m_bin = _PS_BIN_RE.match(text)
    is_cmdline = bool(m_bin)
    rest = m_bin.group("rest") if m_bin else text

    if is_cmdline:
        for fname, pat in _SUSPICIOUS_FLAG_PATTERNS.items():
            if pat.search(rest):
                flags_found.append(fname)

    current = rest
    m_enc = _ENC_FLAG_RE.search(rest)
    if m_enc:
        dec = decode_base64_ps(m_enc.group("b64"))
        if dec:
            current = dec
            unwrap_layers.append("encoded_command")
    elif is_cmdline:
        m_cmd = _CMD_FLAG_RE.search(rest)
        if m_cmd:
            body = m_cmd.group("body").strip()
            if (body.startswith('"') and body.endswith('"')) or (body.startswith("'") and body.endswith("'")):
                body = body[1:-1]
            current = body
        elif not re.search(r"(?:^|\s)[-/]f(?:ile)?\s+", rest, re.IGNORECASE):
            # e.g. powershell -NoP -W Hidden "IEX (...)"
            stripped = re.sub(
                r"(?:^|\s)[-/](?:nop|noprofile|noni|noninteractive|sta|mta|nologo|noexit|"
                r"w(?:indowstyle)?\s+\S+|(?:ep|exec|executionpolicy)\s+\S+)\b",
                " ",
                rest,
                flags=re.IGNORECASE,
            ).strip()
            if (stripped.startswith('"') and stripped.endswith('"')) or (stripped.startswith("'") and stripped.endswith("'")):
                stripped = stripped[1:-1]
            if stripped:
                current = stripped

    # Iterative static unwrapping for nested -Enc / GZip / Deflate / FromBase64String layers
    for _ in range(4):
        progressed = False
        m_gz = _GZIP_B64_RE.search(current)
        if m_gz:
            b64_val = m_gz.group(1) or m_gz.group(2)
            is_def = "deflatestream" in current.lower()
            dec_gz = try_decompress_b64(b64_val, is_deflate=is_def)
            if dec_gz and dec_gz != current:
                current = dec_gz
                unwrap_layers.append("deflate_b64" if is_def else "gzip_b64")
                progressed = True
                continue

        m_b64 = _PLAIN_B64_IEX_RE.search(current)
        if m_b64:
            dec_b64 = decode_base64_ps(m_b64.group(1))
            if dec_b64 and dec_b64 != current:
                current = dec_b64
                unwrap_layers.append("b64_getstring")
                progressed = True
                continue

        m_nested_enc = _ENC_FLAG_RE.search(current)
        if m_nested_enc:
            dec_nested = decode_base64_ps(m_nested_enc.group("b64"))
            if dec_nested and dec_nested != current:
                current = dec_nested
                unwrap_layers.append("encoded_command")
                progressed = True

        if not progressed:
            break

    surface = surface_hint or ("cmdline_4688" if is_cmdline else "scriptblock_4104")
    delivery = classify_delivery(text, current, is_cmdline, unwrap_layers)
    return {
        "is_cmdline": is_cmdline,
        "flags": flags_found,
        "suspicious_flag_count": len(flags_found),
        "surface": surface,
        "delivery": delivery,
        "decoded_script": current,
        "unwrap_layers": unwrap_layers,
        "unwrap_ok": bool(unwrap_layers),
    }
