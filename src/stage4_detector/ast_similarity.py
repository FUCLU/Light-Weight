"""
Algorithm 1: AST Tree Similarity Comparison (Table 5 in Li et al., CCS '19).
Compares PowerShell AST structure (node types, parent-child AST edges, and
normalized command/member tokens) between original and deobfuscated scripts
using static parsing only (Parser::ParseFile / ParseInput, never executes scripts).
Supports reading directly from obfuscated_results.zip in memory so raw malicious
scripts never need to be extracted onto the Host disk.
"""
import csv
import json
import os
import shutil
import subprocess
import tempfile
import zipfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Tuple


def compute_ast_similarity(orig_ast_nodes: List[str], deob_ast_nodes: List[str]) -> float:
    """Compute multiset Jaccard (Ruzicka) similarity between two AST token/node lists."""
    if not orig_ast_nodes or not deob_ast_nodes:
        return 0.0

    c_orig = Counter(orig_ast_nodes)
    c_deob = Counter(deob_ast_nodes)
    keys = set(c_orig.keys()) | set(c_deob.keys())
    inter = sum(min(c_orig[k], c_deob[k]) for k in keys)
    union = sum(max(c_orig[k], c_deob[k]) for k in keys)
    return float(inter / union) if union > 0 else 0.0


def _find_powershell_exe() -> str:
    """Locate Windows PowerShell 5.1 or PowerShell 7 for static AST parsing."""
    for cand in (
        shutil.which("powershell"),
        r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe",
        shutil.which("pwsh"),
    ):
        if cand and os.path.exists(cand):
            return cand
    raise FileNotFoundError("PowerShell executable not found for static AST parsing.")


_PS_AST_SIM_SCRIPT = r"""
param(
    [string]$PairsTsv,
    [string]$OutTsv,
    [string]$ZipPath = ""
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem

Add-Type -ReferencedAssemblies System.IO.Compression, System.IO.Compression.FileSystem -TypeDefinition @"
using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Text;
using System.Text.RegularExpressions;
using System.Management.Automation.Language;

public static class FastAstSim
{
    private class AstInfo
    {
        public Dictionary<string, int> Map;
        public int Errors;
        public int NodeCount;
    }

    private static readonly Regex CleanRegex = new Regex(@"[`'""\s]+", RegexOptions.Compiled);

    private static void Inc(Dictionary<string, int> map, string key)
    {
        int cur;
        map.TryGetValue(key, out cur);
        map[key] = cur + 1;
    }

    private static AstInfo BuildAstInfo(Ast ast, ParseError[] errors)
    {
        if (ast == null) return null;
        var map = new Dictionary<string, int>(StringComparer.Ordinal);
        int count = 0;
        foreach (Ast n in ast.FindAll(a => true, true))
        {
            count++;
            string tName = n.GetType().Name;
            Inc(map, "N:" + tName);
            if (n.Parent != null)
            {
                Inc(map, "E:" + n.Parent.GetType().Name + "->" + tName);
            }
            var cmd = n as CommandAst;
            if (cmd != null)
            {
                string cname = cmd.GetCommandName();
                if (!string.IsNullOrWhiteSpace(cname))
                {
                    Inc(map, "C:" + CleanRegex.Replace(cname.ToLowerInvariant(), ""));
                }
            }
            else
            {
                var inv = n as InvokeMemberExpressionAst;
                if (inv != null && inv.Member != null)
                {
                    string mname = CleanRegex.Replace(inv.Member.Extent.Text.ToLowerInvariant(), "");
                    if (!string.IsNullOrWhiteSpace(mname))
                    {
                        Inc(map, "M:" + mname);
                    }
                }
            }
        }
        return new AstInfo { Map = map, Errors = errors != null ? errors.Length : 0, NodeCount = count };
    }

    private static AstInfo ParseAstFile(string path)
    {
        if (!File.Exists(path)) return null;
        try
        {
            Token[] tokens;
            ParseError[] errors;
            Ast ast = Parser.ParseFile(path, out tokens, out errors);
            return BuildAstInfo(ast, errors);
        }
        catch
        {
            return null;
        }
    }

    private static AstInfo ParseAstZipEntry(Dictionary<string, ZipArchiveEntry> entryMap, string entryName)
    {
        try
        {
            ZipArchiveEntry entry;
            if (!entryMap.TryGetValue(entryName, out entry) || entry == null) return null;
            string code;
            using (var stream = entry.Open())
            using (var sr = new StreamReader(stream, Encoding.UTF8, true))
            {
                code = sr.ReadToEnd();
            }
            Token[] tokens;
            ParseError[] errors;
            Ast ast = Parser.ParseInput(code, out tokens, out errors);
            return BuildAstInfo(ast, errors);
        }
        catch
        {
            return null;
        }
    }

    private static double MultisetJaccard(Dictionary<string, int> a, Dictionary<string, int> b)
    {
        if (a == null || b == null || a.Count == 0 || b.Count == 0) return 0.0;
        long inter = 0;
        long union = 0;
        foreach (var kv in a)
        {
            int bv;
            b.TryGetValue(kv.Key, out bv);
            if (kv.Value < bv) { inter += kv.Value; union += bv; }
            else { inter += bv; union += kv.Value; }
        }
        foreach (var kv in b)
        {
            if (!a.ContainsKey(kv.Key)) union += kv.Value;
        }
        return union > 0 ? (double)inter / (double)union : 0.0;
    }

    public static void ProcessPairs(string pairsTsv, string outTsv, string zipPath)
    {
        var cache = new Dictionary<string, AstInfo>(StringComparer.OrdinalIgnoreCase);
        ZipArchive zip = null;
        Dictionary<string, ZipArchiveEntry> entryMap = null;
        try
        {
            if (!string.IsNullOrEmpty(zipPath))
            {
                zip = ZipFile.OpenRead(zipPath);
                entryMap = new Dictionary<string, ZipArchiveEntry>(zip.Entries.Count, StringComparer.OrdinalIgnoreCase);
                foreach (var e in zip.Entries)
                {
                    entryMap[e.FullName.Replace('\\', '/')] = e;
                }
            }
            using (var reader = new StreamReader(pairsTsv, Encoding.UTF8))
            using (var writer = new StreamWriter(outTsv, false, new UTF8Encoding(false)))
            {
                writer.WriteLine("orig_path\tdeob_path\tsim_before\tsimilarity\torig_errors\tdeob_errors\torig_nodes\tdeob_nodes");
                string line;
                while ((line = reader.ReadLine()) != null)
                {
                    if (string.IsNullOrWhiteSpace(line)) continue;
                    string[] parts = line.Split('\t');
                    if (parts.Length < 2) continue;
                    string origPath = parts[0];
                    string deobPath = parts[1];
                    string obfPath = parts.Length >= 3 ? parts[2] : "";

                    AstInfo origInfo;
                    if (!cache.TryGetValue(origPath, out origInfo))
                    {
                        origInfo = entryMap != null ? ParseAstZipEntry(entryMap, origPath) : ParseAstFile(origPath);
                        cache[origPath] = origInfo;
                    }
                    AstInfo deobInfo = entryMap != null ? ParseAstZipEntry(entryMap, deobPath) : ParseAstFile(deobPath);
                    AstInfo obfInfo = null;
                    if (!string.IsNullOrEmpty(obfPath))
                    {
                        obfInfo = entryMap != null ? ParseAstZipEntry(entryMap, obfPath) : ParseAstFile(obfPath);
                    }

                    int oe = origInfo != null ? origInfo.Errors : -1;
                    int de = deobInfo != null ? deobInfo.Errors : -1;
                    int on = origInfo != null ? origInfo.NodeCount : 0;
                    int dn = deobInfo != null ? deobInfo.NodeCount : 0;
                    double simBefore = (origInfo != null && obfInfo != null) ? MultisetJaccard(origInfo.Map, obfInfo.Map) : -1.0;
                    double sim = (origInfo != null && deobInfo != null) ? MultisetJaccard(origInfo.Map, deobInfo.Map) : 0.0;

                    writer.WriteLine(string.Format(
                        System.Globalization.CultureInfo.InvariantCulture,
                        "{0}\t{1}\t{2:F6}\t{3:F6}\t{4}\t{5}\t{6}\t{7}",
                        origPath, deobPath, simBefore, sim, oe, de, on, dn));
                }
            }
        }
        finally
        {
            if (zip != null) zip.Dispose();
        }
    }
}
"@ -Language CSharp

[FastAstSim]::ProcessPairs($PairsTsv, $OutTsv, $ZipPath)
"""


def _extract_scheme_name(deob_path: str) -> str:
    base = os.path.basename(deob_path)
    if base.endswith("_deob.ps1"):
        return base[:-9]
    return os.path.splitext(base)[0]


def _run_similarity_workers(
    pairs: List[Tuple[str, str]],
    output_file: str,
    zip_path: str = "",
) -> dict:
    """Execute static AST similarity across parallel PowerShell/C# workers."""
    results = []
    by_scheme: Dict[str, List[float]] = defaultdict(list)
    by_scheme_before: Dict[str, List[float]] = defaultdict(list)
    by_scheme_valid: Dict[str, int] = defaultdict(int)
    parse_valid = 0

    if pairs:
        ps_exe = _find_powershell_exe()
        grouped: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
        for op, dp in pairs:
            grouped[op].append((op, dp))
        orig_keys = list(grouped.keys())
        n_workers = min(6, max(1, (os.cpu_count() or 4) - 1), len(orig_keys))
        chunks: List[List[Tuple[str, str]]] = [[] for _ in range(n_workers)]
        for idx, ok in enumerate(orig_keys):
            chunks[idx % n_workers].extend(grouped[ok])

        with tempfile.TemporaryDirectory() as tmp_dir:
            ps1_path = os.path.join(tmp_dir, "compute_ast_sim.ps1")
            with open(ps1_path, "w", encoding="utf-8-sig") as fp:
                fp.write(_PS_AST_SIM_SCRIPT)

            def _run_chunk(chunk_idx: int, chunk_pairs: List[Tuple[str, str]]) -> List[dict]:
                pairs_tsv = os.path.join(tmp_dir, f"pairs_{chunk_idx}.tsv")
                out_tsv = os.path.join(tmp_dir, f"out_{chunk_idx}.tsv")
                with open(pairs_tsv, "w", encoding="utf-8") as fp:
                    for orig_path, deob_path in chunk_pairs:
                        obf_path = deob_path[:-9] + ".ps1" if deob_path.endswith("_deob.ps1") else ""
                        fp.write(f"{orig_path}\t{deob_path}\t{obf_path}\n")
                cmd = [
                    ps_exe, "-NoProfile", "-ExecutionPolicy", "Bypass",
                    "-File", ps1_path, "-PairsTsv", pairs_tsv, "-OutTsv", out_tsv,
                ]
                if zip_path:
                    cmd.extend(["-ZipPath", zip_path])
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                if proc.returncode != 0 or not os.path.exists(out_tsv):
                    raise RuntimeError(f"Static AST similarity computation failed: {proc.stderr or proc.stdout}")
                rows = []
                with open(out_tsv, "r", encoding="utf-8-sig") as fp:
                    reader = csv.DictReader(fp, delimiter="\t")
                    for row in reader:
                        rows.append(row)
                return rows

            all_rows: List[dict] = []
            if n_workers == 1:
                all_rows.extend(_run_chunk(0, chunks[0]))
            else:
                with ThreadPoolExecutor(max_workers=n_workers) as pool:
                    for chunk_rows in pool.map(lambda args: _run_chunk(*args), enumerate(chunks)):
                        all_rows.extend(chunk_rows)

            for row in all_rows:
                orig_p = row["orig_path"]
                deob_p = row["deob_path"]
                sim_before = float(row.get("sim_before", -1.0))
                sim = float(row["similarity"])
                deob_err = int(row["deob_errors"])
                deob_nodes = int(row["deob_nodes"])
                scheme = _extract_scheme_name(deob_p)
                sample_id = os.path.basename(os.path.dirname(orig_p))
                if deob_err == 0 and deob_nodes > 0:
                    parse_valid += 1
                    by_scheme_valid[scheme] += 1
                by_scheme[scheme].append(sim)
                if sim_before >= 0.0:
                    by_scheme_before[scheme].append(sim_before)
                results.append({
                    "sample": sample_id,
                    "scheme": scheme,
                    "original": os.path.basename(orig_p),
                    "deobfuscated": os.path.basename(deob_p),
                    "before_ast_similarity": round(sim_before, 6) if sim_before >= 0.0 else None,
                    "ast_similarity": round(sim, 6),
                    "deob_parse_errors": deob_err,
                })

    scheme_summary = {}
    for k, vals in sorted(by_scheme.items()):
        if not vals:
            continue
        after_mean = sum(vals) / len(vals)
        b_vals = by_scheme_before.get(k, [])
        before_mean = sum(b_vals) / len(b_vals) if b_vals else None
        scheme_summary[k] = {
            "count": len(vals),
            "before_mean_similarity": round(before_mean, 6) if before_mean is not None else None,
            "mean_similarity": round(after_mean, 6),
            "gain": round(after_mean - before_mean, 6) if before_mean is not None else None,
            "parse_valid_rate": round(by_scheme_valid[k] / len(vals), 6),
        }

    mean_sim = sum(r["ast_similarity"] for r in results) / len(results) if results else 0.0
    before_all = [r["before_ast_similarity"] for r in results if r["before_ast_similarity"] is not None]
    mean_before = sum(before_all) / len(before_all) if before_all else None

    # Stage 2 Health Gate: flag schemes whose deobfuscation produced ~0% gain from low baseline
    deob_failed_schemes = [
        sc for sc, info in scheme_summary.items()
        if info.get("before_mean_similarity") is not None
        and info["before_mean_similarity"] < 0.50
        and (info.get("gain") or 0.0) < 0.01
    ]

    # Optional latency summary from vm_scripts/deob_batch.ps1 (deob_timings.csv) -> Figure 9 check (< 500 ms)
    timing_summary = {}
    search_bases = [os.path.dirname(output_file), os.path.dirname(zip_path) if zip_path else ""]
    for sb in search_bases:
        if not sb:
            continue
        t_cand = os.path.join(sb, "deob_timings.csv")
        if not os.path.exists(t_cand):
            t_cand = os.path.join(os.path.dirname(sb), "deob_timings.csv")
        if os.path.exists(t_cand):
            try:
                with open(t_cand, "r", encoding="utf-8-sig") as tfp:
                    t_rows = list(csv.DictReader(tfp))
                vals_ms = [float(tr["elapsed_ms"]) for tr in t_rows if tr.get("elapsed_ms")]
                if vals_ms:
                    vals_sorted = sorted(vals_ms)
                    p95_idx = min(len(vals_sorted) - 1, int(0.95 * (len(vals_sorted) - 1)))
                    timing_summary = {
                        "count": len(vals_ms),
                        "mean_ms": round(sum(vals_ms) / len(vals_ms), 2),
                        "p95_ms": round(vals_sorted[p95_idx], 2),
                        "under_500ms_rate": round(sum(1 for v in vals_ms if v < 500.0) / len(vals_ms), 4),
                    }
                    break
            except Exception:
                pass

    summary = {
        "Table 5 AST Similarity": {
            "Total Evaluated": len(results),
            "Mean Similarity (Before Deob)": round(mean_before, 6) if mean_before is not None else None,
            "Mean Similarity": round(mean_sim, 6),
            "Improvement": round(mean_sim - mean_before, 6) if mean_before is not None else None,
            "Deob Parse Valid Rate": round(parse_valid / len(results), 6) if results else 0.0,
            "Source Mode": "in_memory_zip" if zip_path else "disk_files",
            "Similarity Metric": "Ruzicka AST Multiset Jaccard (N/E/C/M)",
            "Stage2 Deob Failed Schemes": deob_failed_schemes,
            "Deob Latency": timing_summary,
            "By Scheme": scheme_summary,
        },
        "Details": results,
    }

    out_dir = os.path.dirname(output_file)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(output_file, "w", encoding="utf-8") as fp:
        json.dump(summary, fp, indent=2)

    csv_file = output_file.replace(".json", ".csv")
    try:
        import pandas as pd
        pd.DataFrame(results).to_csv(csv_file, index=False)
    except Exception:
        pass

    return summary


def evaluate_batch_similarity(
    pairs: List[Tuple[str, str]],
    output_file: str = "results/evaluation/table5_similarity.json",
) -> dict:
    """Evaluate real AST similarity for on-disk (original, deobfuscated) pairs (Table 5)."""
    return _run_similarity_workers(pairs, output_file=output_file, zip_path="")


def evaluate_zip_similarity(
    zip_path: str,
    output_file: str = "results/evaluation/table5_similarity.json",
) -> dict:
    """Evaluate AST similarity directly in RAM from obfuscated_results.zip without writing malicious scripts to disk."""
    if not os.path.exists(zip_path):
        raise FileNotFoundError(f"Zip archive not found: {zip_path}")

    with zipfile.ZipFile(zip_path, "r") as zf:
        names = set(zf.namelist())

    pairs: List[Tuple[str, str]] = []
    for name in sorted(names):
        if name.endswith("_deob.ps1"):
            parent = name.rsplit("/", 1)[0] if "/" in name else ""
            orig_name = f"{parent}/original.ps1" if parent else "original.ps1"
            if orig_name in names:
                pairs.append((orig_name, name))

    return _run_similarity_workers(pairs, output_file=output_file, zip_path=os.path.abspath(zip_path))
