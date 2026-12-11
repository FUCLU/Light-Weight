param(
    [string]$DeobExe = "C:\Light-Weight\tools\PowershellDeobfuscation.exe",
    [string]$TargetDir = "C:\Light-Weight\data\obfuscated",
    [int]$TimeoutSec = 15,
    [int]$Workers = 0,
    [int]$MaxSamples = 0,
    [switch]$Fresh,
    [switch]$RetryTimeouts,
    [switch]$NoParallel
)

chcp 65001 | Out-Null
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = "SilentlyContinue"
$ProgressPreference = "SilentlyContinue"

if (-not (Test-Path $DeobExe)) {
    $altExe = "C:\Light-Weight\tools\deobfuscator\PowershellDeobfuscation.exe"
    if (Test-Path $altExe) { $DeobExe = $altExe }
}

$pyExe = (Get-Command python -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty Source)
$parallelPy = Join-Path $PSScriptRoot "deob_parallel.py"

if (-not $NoParallel -and $pyExe -and (Test-Path $parallelPy)) {
    $pyArgs = @(
        $parallelPy, "track-a",
        "--deob-exe", $DeobExe,
        "--target-dir", $TargetDir,
        "--timeout-sec", $TimeoutSec,
        "--workers", $Workers,
        "--max-samples", $MaxSamples
    )
    if ($Fresh) { $pyArgs += "--fresh" }
    if ($RetryTimeouts) { $pyArgs += "--retry-timeouts" }
    & $pyExe @pyArgs
    exit $LASTEXITCODE
}

# Fallback tuần tự (có resume + ghi append từng dòng CSV ngay sau mỗi mẫu)
$obfFiles = Get-ChildItem -Path $TargetDir -Recurse -Filter "S*.ps1" | Where-Object { $_.Name -notlike "*_deob.ps1" }
$total = $obfFiles.Count
$idx = 0
$skipped = 0
$timedOut = 0
$processed = 0
$startTime = Get-Date
$dangerPattern = '\b(Stop-Computer|Restart-Computer|shutdown(?:\.exe)?|Win32Shutdown|ExitWindowsEx)\b'
$timingPath = Join-Path (Split-Path -Parent $TargetDir) "deob_timings.csv"

if ($Fresh -and (Test-Path $timingPath)) {
    Remove-Item $timingPath -Force -ErrorAction SilentlyContinue
}

$prevTimeouts = New-Object 'System.Collections.Generic.HashSet[string]'
if (-not $Fresh -and -not $RetryTimeouts -and (Test-Path $timingPath)) {
    foreach ($row in (Import-Csv -Path $timingPath -ErrorAction SilentlyContinue)) {
        if ($row.timed_out -eq "1") {
            [void]$prevTimeouts.Add("$($row.sample)|$($row.scheme)")
        }
    }
}

$needHeader = (-not (Test-Path $timingPath)) -or ((Get-Item $timingPath).Length -eq 0)
$csvWriter = [System.IO.StreamWriter]::new($timingPath, $true, [System.Text.UTF8Encoding]::new($false))
if ($needHeader) {
    $csvWriter.WriteLine("sample,scheme,bytes,elapsed_ms,timed_out")
    $csvWriter.Flush()
}

Write-Host "`n=== BẮT ĐẦU GIẢI RỐI $total MẪU BẰNG POWERSHELLDEOBFUSCATION.EXE (Timeout: ${TimeoutSec}s/mẫu) ===" -ForegroundColor Cyan
Write-Host "Chế độ Resume & ghi checkpoint CSV liên tục (tự bỏ qua file đã giải mã)`n" -ForegroundColor DarkGray

$sandboxDir = Join-Path (Split-Path -Parent $TargetDir) "_deob_sandbox"
if (Test-Path $sandboxDir) { Remove-Item $sandboxDir -Recurse -Force -ErrorAction SilentlyContinue }
New-Item -ItemType Directory -Path $sandboxDir -Force | Out-Null

try {
    foreach ($f in $obfFiles) {
        $idx++
        $outPath = Join-Path $f.DirectoryName ($f.BaseName + "_deob.ps1")
        if (-not $Fresh -and (Test-Path $outPath) -and ((Get-Item $outPath).Length -gt 0)) {
            $skipped++
            continue
        }
        if (-not $Fresh -and -not $RetryTimeouts -and $prevTimeouts.Contains("$($f.Directory.Name)|$($f.BaseName)")) {
            $skipped++
            continue
        }

        $origPath = Join-Path $f.DirectoryName "original.ps1"
        if (Test-Path $origPath) {
            $origText = Get-Content -Path $origPath -Raw -ErrorAction SilentlyContinue
            if ($origText -match $dangerPattern) {
                $skipped++
                continue
            }
        }

        if ($MaxSamples -gt 0 -and $processed -ge $MaxSamples) {
            break
        }

        $processed++
        $elapsed = ((Get-Date) - $startTime).TotalSeconds
        $secRemain = if ($processed -gt 1) { [math]::Round(($total - $idx) * ($elapsed / ($processed - 1))) } else { 0 }
        $percent = [math]::Round(($idx / [math]::Max($total, 1)) * 100, 1)
        $remainMin = [int]($secRemain / 60)
        $remainSec = [int]($secRemain % 60)

        $label = "$($f.Directory.Name)/$($f.Name)"
        $shortName = if ($label.Length -gt 35) { $label.Substring(0, 32) + "..." } else { $label.PadRight(35) }
        $statusMsg = ("`r  [{0,5}/{1} - {2,5}%] Giải mã: {3} | Còn lại: {4:D2}:{5:D2} | Skip/TO: {6}/{7}   " -f $idx, $total, $percent, $shortName, $remainMin, $remainSec, $skipped, $timedOut)
        Write-Host -NoNewline $statusMsg

        $psi = New-Object System.Diagnostics.ProcessStartInfo
        $psi.FileName = $DeobExe
        $psi.Arguments = ('"{0}" "{1}"' -f $f.FullName, $outPath)
        $psi.WorkingDirectory = $sandboxDir
        $psi.UseShellExecute = $false
        $psi.CreateNoWindow = $true
        $psi.RedirectStandardInput = $true
        $psi.RedirectStandardOutput = $true
        $psi.RedirectStandardError = $true

        $proc = New-Object System.Diagnostics.Process
        $proc.StartInfo = $psi
        $sampleSw = [System.Diagnostics.Stopwatch]::StartNew()
        $isTo = 0
        if ($proc.Start()) {
            $proc.StandardInput.Close()
            $proc.BeginOutputReadLine()
            $proc.BeginErrorReadLine()
            if (-not $proc.WaitForExit($TimeoutSec * 1000)) {
                try { $proc.Kill() } catch {}
                $timedOut++
                $isTo = 1
            }
        }
        $sampleSw.Stop()
        $csvWriter.WriteLine(("{0},{1},{2},{3:F2},{4}" -f $f.Directory.Name, $f.BaseName, $f.Length, $sampleSw.Elapsed.TotalMilliseconds, $isTo))
        if ($processed % 5 -eq 0) { $csvWriter.Flush() }
        $proc.Dispose()
    }
} finally {
    $csvWriter.Flush()
    $csvWriter.Close()
    if (Test-Path $sandboxDir) { Remove-Item $sandboxDir -Recurse -Force -ErrorAction SilentlyContinue }
}

$totalElapsed = [math]::Round(((Get-Date) - $startTime).TotalSeconds)
$totalMin = [int]($totalElapsed / 60)
$totalSec = [int]($totalElapsed % 60)
Write-Host ("`n`n[+] HOÀN TẤT ĐỢT GIẢI RỐI TRONG {0:D2}:{1:D2}! (Xử lý mới: $processed | Skip: $skipped | Timeout: $timedOut)" -f $totalMin, $totalSec) -ForegroundColor Green
