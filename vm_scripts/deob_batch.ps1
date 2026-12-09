param(
    [string]$DeobExe = "C:\Light-Weight\tools\PowershellDeobfuscation.exe",
    [string]$TargetDir = "C:\Light-Weight\data\obfuscated",
    [int]$TimeoutSec = 15
)

chcp 65001 | Out-Null
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = "SilentlyContinue"
$ProgressPreference = "SilentlyContinue"

$obfFiles = Get-ChildItem -Path $TargetDir -Recurse -Filter "S*.ps1" | Where-Object { $_.Name -notlike "*_deob.ps1" }
$total = $obfFiles.Count
$idx = 0
$skipped = 0
$timedOut = 0
$processed = 0
$startTime = Get-Date
$dangerPattern = '\b(Stop-Computer|Restart-Computer|shutdown(?:\.exe)?|Win32Shutdown|ExitWindowsEx)\b'
$timingPath = Join-Path (Split-Path -Parent $TargetDir) "deob_timings.csv"
$timingLines = New-Object 'System.Collections.Generic.List[string]'
$timingLines.Add("sample,scheme,bytes,elapsed_ms,timed_out")

Write-Host "`n=== BẮT ĐẦU GIẢI RỐI $total MẪU BẰNG POWERSHELLDEOBFUSCATION.EXE (Timeout: ${TimeoutSec}s/mẫu) ===" -ForegroundColor Cyan
Write-Host "Mỗi biến thể S*.ps1 sẽ được giải mã AST và sinh ra file *_deob.ps1 tương ứng (tự động bỏ qua file đã giải mã)`n" -ForegroundColor DarkGray

foreach ($f in $obfFiles) {
    $idx++
    $outPath = Join-Path $f.DirectoryName ($f.BaseName + "_deob.ps1")
    if ((Test-Path $outPath) -and ((Get-Item $outPath).Length -gt 0)) {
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

    $processed++
    $elapsed = ((Get-Date) - $startTime).TotalSeconds
    $secRemain = if ($processed -gt 1) { [math]::Round(($total - $idx) * ($elapsed / ($processed - 1))) } else { 0 }
    $percent = [math]::Round(($idx / [math]::Max($total, 1)) * 100, 1)
    $remainMin = [int]($secRemain / 60)
    $remainSec = [int]($secRemain % 60)

    # 1. Thanh tiến trình đồ họa phía trên PowerShell
    Write-Progress -Activity "Đang giải rối AST bằng C# (Li et al., CCS '19)" `
                   -Status "[$idx / $total - $percent%] $($f.Directory.Name)/$($f.Name) | Timeout: $timedOut" `
                   -PercentComplete $percent `
                   -SecondsRemaining $secRemain
    
    # 2. Dòng trạng thái cố định độ rộng trong Terminal (chống tràn viền)
    $label = "$($f.Directory.Name)/$($f.Name)"
    $shortName = if ($label.Length -gt 35) { $label.Substring(0, 32) + "..." } else { $label.PadRight(35) }
    $statusMsg = ("`r  [{0,5}/{1} - {2,5}%] Giải mã: {3} | Còn lại: {4:D2}:{5:D2} | Bỏ qua/Timeout: {6}/{7}   " -f $idx, $total, $percent, $shortName, $remainMin, $remainSec, $skipped, $timedOut)
    Write-Host -NoNewline $statusMsg
    
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $DeobExe
    $psi.Arguments = ('"{0}" "{1}"' -f $f.FullName, $outPath)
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
    $timingLines.Add(("{0},{1},{2},{3:F2},{4}" -f $f.Directory.Name, $f.BaseName, $f.Length, $sampleSw.Elapsed.TotalMilliseconds, $isTo))
    $proc.Dispose()
}

[System.IO.File]::WriteAllLines($timingPath, $timingLines, [System.Text.UTF8Encoding]::new($false))

Write-Progress -Activity "Đang giải rối AST bằng C# (Li et al., CCS '19)" -Completed
$totalElapsed = [math]::Round(((Get-Date) - $startTime).TotalSeconds)
$totalMin = [int]($totalElapsed / 60)
$totalSec = [int]($totalElapsed % 60)
Write-Host ("`n`n[+] HOÀN TẤT GIẢI RỐI $total MẪU TRONG {0:D2}:{1:D2}! (Đã bỏ qua: $skipped | Timeout: $timedOut)" -f $totalMin, $totalSec) -ForegroundColor Green
Write-Host "Tất cả các file *_deob.ps1 đã được tạo thành công!" -ForegroundColor Cyan
