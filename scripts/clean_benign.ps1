<#
.SYNOPSIS
    Pure static AST parser for PowerShell scripts (never executes scripts).
    Outputs parse status and normalized AST hash as JSONL for clean_benign.py,
    using PowerShell's native Write-Progress bar.
#>
param(
    [string]$RawDir = "data\benign_raw",
    [string]$OutIndex = "data\benign_raw\parse_index.jsonl"
)

$ErrorActionPreference = "Stop"
$sha256Alg = [System.Security.Cryptography.SHA256]::Create()

function Get-NormalizedAstHash {
    param([System.Management.Automation.Language.Ast]$AstRoot)
    $nodes = $AstRoot.FindAll({ $true }, $true)
    $sb = [System.Text.StringBuilder]::new()
    foreach ($n in $nodes) {
        [void]$sb.Append($n.GetType().Name).Append(';')
    }
    $bytes = [System.Text.Encoding]::UTF8.GetBytes($sb.ToString())
    $hash = $sha256Alg.ComputeHash($bytes)
    return ([BitConverter]::ToString($hash) -replace '-', '').ToLowerInvariant()
}

$files = Get-ChildItem -Path $RawDir -Recurse -Filter *.ps1 -File
$total = $files.Count
$outLines = [System.Collections.Generic.List[string]]::new()
$sw = [System.Diagnostics.Stopwatch]::StartNew()

for ($i = 0; $i -lt $total; $i++) {
    $f = $files[$i]
    $tokens = $null
    $errors = $null
    $ast = $null
    try {
        $ast = [System.Management.Automation.Language.Parser]::ParseFile($f.FullName, [ref]$tokens, [ref]$errors)
    } catch {
        $ast = $null
    }

    $parseOk = ($null -ne $ast -and $errors.Count -eq 0)
    $astHash = if ($parseOk) { Get-NormalizedAstHash -AstRoot $ast } else { "" }

    $rec = [ordered]@{
        local_path = $f.FullName
        parse_ok   = $parseOk
        ast_hash   = $astHash
    }
    $outLines.Add(($rec | ConvertTo-Json -Compress))

    $done = $i + 1
    if ($done % 25 -eq 0 -or $done -eq $total) {
        $pct = if ($total -gt 0) { [int](($done / $total) * 100) } else { 100 }
        $etaSec = if ($done -gt 0) { [int](($sw.Elapsed.TotalSeconds / $done) * ($total - $done)) } else { 0 }
        Write-Progress -Activity "Parsing PowerShell AST" `
            -Status "$done / $total files ($pct%)" `
            -PercentComplete $pct `
            -SecondsRemaining $etaSec
    }
}

Write-Progress -Activity "Parsing PowerShell AST" -Completed
[System.IO.File]::WriteAllLines($OutIndex, $outLines, [System.Text.UTF8Encoding]::new($false))
Write-Host ("[*] Parsed {0} .ps1 files in {1:mm\:ss} -> {2}" -f $total, $sw.Elapsed, $OutIndex)
