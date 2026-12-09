param(
    [string]$DeobExe = "C:\Light-Weight\tools\deobfuscator\PowershellDeobfuscation.exe",
    [string]$TelemetryJsonl = "C:\Light-Weight\data\telemetry_corpus.jsonl",
    [int]$TimeoutSec = 10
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

$lines = [System.IO.File]::ReadAllLines($TelemetryJsonl)
$total = $lines.Count
$outLines = New-Object 'System.Collections.Generic.List[string]'
$timingLines = New-Object 'System.Collections.Generic.List[string]'
$timingLines.Add("id,surface,delivery,deob_triggered,elapsed_ms,timed_out")

$hintRegex = '(?i)(-f\s+[''"]|-f\(|-join|-replace|\[char\]|frombase64string|convertto-securestring|securestringtobstr|ptrtostring|gzipstream|deflatestream|`|\bgv\s+)'
$dangerRegex = '\b(Stop-Computer|Restart-Computer|shutdown(?:\.exe)?|Win32Shutdown|ExitWindowsEx)\b'
$deobCount = 0
$timedOut = 0

Write-Host "`n=== TRACK B TẦNG 2 (VMWARE): GIẢI RỐI C# --stdin CHO $total BẢN GHI TELEMETRY ===" -ForegroundColor Cyan

for ($i = 0; $i -lt $total; $i++) {
    $ln = $lines[$i]
    if ([string]::IsNullOrWhiteSpace($ln)) { continue }
    $obj = $null
    try { $obj = $ln | ConvertFrom-Json } catch { continue }

    $decText = [string]$obj.decoded_script
    if ([string]::IsNullOrWhiteSpace($decText)) { $decText = [string]$obj.raw_text }

    $deobOut = $decText
    $triggered = 0
    $isTo = 0
    $elapsedMs = 0.0

    if (($decText -match $hintRegex) -and ($decText -notmatch $dangerRegex)) {
        $triggered = 1
        $psi = New-Object System.Diagnostics.ProcessStartInfo
        $psi.FileName = $DeobExe
        $psi.Arguments = "--stdin"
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
    $outLines.Add(($obj | ConvertTo-Json -Compress -Depth 6))
    $timingLines.Add(("{0},{1},{2},{3},{4:F2},{5}" -f $obj.id, $obj.surface, $obj.delivery, $triggered, $elapsedMs, $isTo))

    if ((($i + 1) % 50 -eq 0) -or (($i + 1) -eq $total)) {
        Write-Host ("  [{0}/{1}] Đã xử lý | C# --stdin: {2} | Timeout: {3}" -f ($i + 1), $total, $deobCount, $timedOut)
    }
}

[System.IO.File]::WriteAllLines($TelemetryJsonl, $outLines, [System.Text.UTF8Encoding]::new($false))
$timingPath = Join-Path (Split-Path -Parent $TelemetryJsonl) "deob_telemetry_timings.csv"
[System.IO.File]::WriteAllLines($timingPath, $timingLines, [System.Text.UTF8Encoding]::new($false))
Write-Host "[+] Hoàn tất Track B Tầng 2 -> $TelemetryJsonl (C# --stdin: $deobCount, Timeout: $timedOut)" -ForegroundColor Green
