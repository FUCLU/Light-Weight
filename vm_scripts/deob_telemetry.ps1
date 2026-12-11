param(
    [string]$DeobExe = "C:\Light-Weight\tools\deobfuscator\PowershellDeobfuscation.exe",
    [string]$TelemetryJsonl = "C:\Light-Weight\data\telemetry_corpus.jsonl",
    [int]$TimeoutSec = 10,
    [int]$Workers = 0,
    [int]$MaxSamples = 0,
    [switch]$Fresh,
    [switch]$NoParallel
)

chcp 65001 | Out-Null
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = "SilentlyContinue"
$ProgressPreference = "SilentlyContinue"

if (-not (Test-Path $DeobExe)) {
    $altExe = "C:\Light-Weight\tools\PowershellDeobfuscation.exe"
    if (Test-Path $altExe) { $DeobExe = $altExe }
}
if (-not (Test-Path $TelemetryJsonl)) {
    Write-Host "[!] Không tìm thấy $TelemetryJsonl" -ForegroundColor Yellow
    exit 0
}
if (-not (Test-Path $DeobExe)) {
    Write-Host "[!] Không tìm thấy $DeobExe" -ForegroundColor Red
    exit 1
}

$pyExe = (Get-Command python -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty Source)
$parallelPy = Join-Path $PSScriptRoot "deob_parallel.py"

if (-not $NoParallel -and $pyExe -and (Test-Path $parallelPy)) {
    $pyArgs = @(
        $parallelPy, "track-b",
        "--deob-exe", $DeobExe,
        "--telemetry-jsonl", $TelemetryJsonl,
        "--timeout-sec", $TimeoutSec,
        "--workers", $Workers,
        "--max-samples", $MaxSamples
    )
    if ($Fresh) { $pyArgs += "--fresh" }
    & $pyExe @pyArgs
    exit $LASTEXITCODE
}

# Fallback tuần tự có checkpoint .deob.ckpt.jsonl (chống mất dữ liệu nếu VM sụp)
$lines = [System.IO.File]::ReadAllLines($TelemetryJsonl)
$total = $lines.Count
$ckptPath = [System.IO.Path]::ChangeExtension($TelemetryJsonl, ".deob.ckpt.jsonl")
$timingPath = Join-Path (Split-Path -Parent $TelemetryJsonl) "deob_telemetry_timings.csv"

if ($Fresh) {
    if (Test-Path $ckptPath) { Remove-Item $ckptPath -Force -ErrorAction SilentlyContinue }
    if (Test-Path $timingPath) { Remove-Item $timingPath -Force -ErrorAction SilentlyContinue }
}

$doneMap = @{}
if (Test-Path $ckptPath) {
    foreach ($cln in [System.IO.File]::ReadLines($ckptPath)) {
        if ([string]::IsNullOrWhiteSpace($cln)) { continue }
        try {
            $cobj = $cln | ConvertFrom-Json
            if ($null -ne $cobj._idx) {
                $doneMap[[int]$cobj._idx] = $cln
            }
        } catch {}
    }
}

$hintRegex = '(?i)(-f\s+[''"]|-f\(|-join|-replace|\[char\]|frombase64string|convertto-securestring|securestringtobstr|ptrtostring|gzipstream|deflatestream|`|\bgv\s+)'
$dangerRegex = '\b(Stop-Computer|Restart-Computer|shutdown(?:\.exe)?|Win32Shutdown|ExitWindowsEx)\b'
$deobCount = 0
$timedOut = 0
$processed = 0

$utf8NoBom = [System.Text.UTF8Encoding]::new($false)
$ckptWriter = [System.IO.StreamWriter]::new($ckptPath, $true, $utf8NoBom)
$needHeader = (-not (Test-Path $timingPath)) -or ((Get-Item $timingPath).Length -eq 0)
$timingWriter = [System.IO.StreamWriter]::new($timingPath, $true, $utf8NoBom)
if ($needHeader) {
    $timingWriter.WriteLine("id,surface,delivery,deob_triggered,elapsed_ms,timed_out")
    $timingWriter.Flush()
}

Write-Host "`n=== TRACK B TẦNG 2 (VMWARE): GIẢI RỐI C# --stdin CHO $total BẢN GHI (Có Resume Checkpoint) ===" -ForegroundColor Cyan

$sandboxDir = Join-Path (Split-Path -Parent $TelemetryJsonl) "_deob_sandbox"
if (Test-Path $sandboxDir) { Remove-Item $sandboxDir -Recurse -Force -ErrorAction SilentlyContinue }
New-Item -ItemType Directory -Path $sandboxDir -Force | Out-Null

try {
    for ($i = 0; $i -lt $total; $i++) {
        if ($doneMap.ContainsKey($i)) { continue }
        $ln = $lines[$i]
        if ([string]::IsNullOrWhiteSpace($ln)) { continue }
        $obj = $null
        try { $obj = $ln | ConvertFrom-Json } catch { continue }

        if (-not $Fresh -and ($obj.deob_tier -in @("vmware_csharp", "host_static_unwrap")) -and ($null -ne $obj.deob_script)) {
            $obj | Add-Member -NotePropertyName "_idx" -NotePropertyValue $i -Force
            $jsonLine = $obj | ConvertTo-Json -Compress -Depth 6
            $doneMap[$i] = $jsonLine
            continue
        }

        $decText = [string]$obj.decoded_script
        if ([string]::IsNullOrWhiteSpace($decText)) { $decText = [string]$obj.raw_text }

        $deobOut = $decText
        $triggered = 0
        $isTo = 0
        $elapsedMs = 0.0

        if (($decText -match $hintRegex) -and ($decText -notmatch $dangerRegex)) {
            if ($MaxSamples -gt 0 -and $processed -ge $MaxSamples) { break }
            $processed++
            $triggered = 1
            $psi = New-Object System.Diagnostics.ProcessStartInfo
            $psi.FileName = $DeobExe
            $psi.Arguments = "--stdin"
            $psi.WorkingDirectory = $sandboxDir
            $psi.UseShellExecute = $false
            $psi.CreateNoWindow = $true
            $psi.RedirectStandardInput = $true
            $psi.RedirectStandardOutput = $true
            $psi.RedirectStandardError = $true
            $psi.StandardOutputEncoding = [System.Text.Encoding]::UTF8

            $proc = New-Object System.Diagnostics.Process
            $proc.StartInfo = $psi
            $sw = [System.Diagnostics.Stopwatch]::StartNew()
            if ($proc.Start()) {
                $proc.StandardInput.Write($decText)
                $proc.StandardInput.Close()
                $stdoutTask = $proc.StandardOutput.ReadToEndAsync()
                $null = $proc.StandardError.ReadToEndAsync()
                if (-not $proc.WaitForExit($TimeoutSec * 1000)) {
                    try { $proc.Kill() } catch {}
                    $timedOut++
                    $isTo = 1
                } else {
                    $cand = $stdoutTask.Result
                    if (-not [string]::IsNullOrWhiteSpace($cand)) {
                        $deobOut = $cand.Trim()
                        $deobCount++
                    }
                }
            }
            $sw.Stop()
            $elapsedMs = $sw.Elapsed.TotalMilliseconds
            $proc.Dispose()
        }

        $obj | Add-Member -NotePropertyName "deob_script" -NotePropertyValue $deobOut -Force
        $obj | Add-Member -NotePropertyName "deob_tier" -NotePropertyValue ($(if ($triggered -eq 1) { "vmware_csharp" } else { "host_static_unwrap" })) -Force
        $obj | Add-Member -NotePropertyName "_idx" -NotePropertyValue $i -Force
        $jsonLine = $obj | ConvertTo-Json -Compress -Depth 6
        $doneMap[$i] = $jsonLine
        $ckptWriter.WriteLine($jsonLine)
        $timingWriter.WriteLine(("{0},{1},{2},{3},{4:F2},{5}" -f $obj.id, $obj.surface, $obj.delivery, $triggered, $elapsedMs, $isTo))

        if ((($i + 1) % 10 -eq 0) -or (($i + 1) -eq $total)) {
            $ckptWriter.Flush()
            $timingWriter.Flush()
        }
        if ((($i + 1) % 50 -eq 0) -or (($i + 1) -eq $total)) {
            Write-Host ("  [{0}/{1}] Đã xử lý | C# --stdin: {2} | Timeout: {3}" -f ($i + 1), $total, $deobCount, $timedOut)
        }
    }
} finally {
    $ckptWriter.Flush()
    $ckptWriter.Close()
    $timingWriter.Flush()
    $timingWriter.Close()
    if (Test-Path $sandboxDir) { Remove-Item $sandboxDir -Recurse -Force -ErrorAction SilentlyContinue }
}

if ($doneMap.Count -ge $total -and $total -gt 0) {
    $outLines = New-Object 'System.Collections.Generic.List[string]'
    for ($i = 0; $i -lt $total; $i++) {
        if ($doneMap.ContainsKey($i)) {
            $o = $doneMap[$i] | ConvertFrom-Json
            $o.PSObject.Properties.Remove("_idx")
            $outLines.Add(($o | ConvertTo-Json -Compress -Depth 6))
        }
    }
    [System.IO.File]::WriteAllLines($TelemetryJsonl, $outLines, $utf8NoBom)
    Remove-Item $ckptPath -Force -ErrorAction SilentlyContinue
    Write-Host "[+] Hoàn tất Track B Tầng 2 -> $TelemetryJsonl (C# --stdin: $deobCount, Timeout: $timedOut)" -ForegroundColor Green
} else {
    Write-Host "[*] Đã lưu checkpoint Track B ($($doneMap.Count)/$total) tại $ckptPath" -ForegroundColor Yellow
}
