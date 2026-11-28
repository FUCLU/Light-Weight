# Batch deobfuscation using PowershellDeobfuscation.exe inside VM
param(
    [string]$DeobExe = "C:\Light-Weight\tools\PowershellDeobfuscation.exe",
    [string]$TargetDir = "C:\Light-Weight\data\obfuscated"
)

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8

$obfFiles = Get-ChildItem -Path $TargetDir -Recurse -Filter "S*.ps1" | Where-Object { $_.Name -notlike "*_deob.ps1" }
$total = $obfFiles.Count
$idx = 0
$startTime = Get-Date

Write-Host "`n=== BAT DAU GIAI ROI $total MAU BANG POWERSHELLDEOBFUSCATION.EXE ===" -ForegroundColor Cyan
Write-Host "Moi bien the S*.ps1 se duoc giai ma AST va sinh ra file *_deob.ps1 tuong ung`n" -ForegroundColor DarkGray

foreach ($f in $obfFiles) {
    $idx++
    $elapsed = ((Get-Date) - $startTime).TotalSeconds
    $secRemain = if ($idx -gt 0) { [math]::Round(($total - $idx) * ($elapsed / $idx)) } else { 0 }
    $percent = [math]::Round(($idx / $total) * 100, 1)
    $remainMin = [int]($secRemain / 60)
    $remainSec = [int]($secRemain % 60)

    # 1. Thanh tiến trình đồ họa phía trên PowerShell
    Write-Progress -Activity "Dang giai roi AST bang C# (Li et al., CCS '19)" `
                   -Status "[$idx / $total - $percent%] $($f.Name)" `
                   -PercentComplete $percent `
                   -SecondsRemaining $secRemain
    
    # 2. Dòng trạng thái cố định độ rộng trong Terminal (chống tràn viền)
    $shortName = if ($f.Name.Length -gt 35) { $f.Name.Substring(0, 32) + "..." } else { $f.Name.PadRight(35) }
    $statusMsg = ("`r  [{0,3}/{1} - {2,5}%] Giai ma: {3} | Con lai: {4:D2}:{5:D2}    " -f $idx, $total, $percent, $shortName, $remainMin, $remainSec)
    Write-Host -NoNewline $statusMsg
    
    $outPath = Join-Path $f.DirectoryName ($f.BaseName + "_deob.ps1")
    & $DeobExe $f.FullName $outPath
}

Write-Progress -Activity "Dang giai roi AST bang C# (Li et al., CCS '19)" -Completed
$totalElapsed = [math]::Round(((Get-Date) - $startTime).TotalSeconds)
$totalMin = [int]($totalElapsed / 60)
$totalSec = [int]($totalElapsed % 60)
Write-Host ("`n`n[+] HOAN TAT GIAI ROI $total MAU TRONG {0:D2}:{1:D2}!" -f $totalMin, $totalSec) -ForegroundColor Green
Write-Host "Tat ca cac file *_deob.ps1 da duoc tao thanh cong!" -ForegroundColor Cyan
