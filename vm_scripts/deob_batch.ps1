# Batch deobfuscation using PowershellDeobfuscation.exe inside VM
param(
    [string]$DeobExe = "C:\Light-Weight\tools\PowershellDeobfuscation.exe",
    [string]$TargetDir = "C:\Light-Weight\data\obfuscated"
)

$obfFiles = Get-ChildItem -Path $TargetDir -Recurse -Filter "S*.ps1" | Where-Object { $_.Name -notlike "*_deob.ps1" }
$total = $obfFiles.Count
$idx = 0
$startTime = Get-Date

Write-Host "`n=== BẮT ĐẦU GIẢI RỐI $total MẪU BẰNG POWERSHELLDEOBFUSCATION.EXE ===" -ForegroundColor Cyan
Write-Host "Mỗi biến thể S*.ps1 sẽ được giải mã AST và sinh ra file *_deob.ps1 tương ứng`n" -ForegroundColor DarkGray

foreach ($f in $obfFiles) {
    $idx++
    $elapsed = ((Get-Date) - $startTime).TotalSeconds
    $secRemain = if ($idx -gt 0) { [math]::Round(($total - $idx) * ($elapsed / $idx)) } else { 0 }
    $percent = [math]::Round(($idx / $total) * 100, 1)
    $remainMin = [int]($secRemain / 60)
    $remainSec = [int]($secRemain % 60)

    # 1. Thanh tiến trình đồ họa phía trên PowerShell
    Write-Progress -Activity "Đang giải rối AST bằng C# (Li et al., CCS '19)" `
                   -Status "[$idx / $total - $percent%] $($f.Name)" `
                   -PercentComplete $percent `
                   -SecondsRemaining $secRemain
    
    # 2. Dòng trạng thái động trong Terminal
    $statusMsg = "`r  [$idx/$total - $percent%] Đang giải mã: $($f.Name) | Còn lại: {0:D2}:{1:D2} " -f $remainMin, $remainSec
    Write-Host -NoNewline $statusMsg
    
    $outPath = Join-Path $f.DirectoryName ($f.BaseName + "_deob.ps1")
    & $DeobExe $f.FullName $outPath
}

Write-Progress -Activity "Đang giải rối AST bằng C# (Li et al., CCS '19)" -Completed
$totalElapsed = [math]::Round(((Get-Date) - $startTime).TotalSeconds)
$totalMin = [int]($totalElapsed / 60)
$totalSec = [int]($totalElapsed % 60)
Write-Host "`n`n✔ HOÀN TẤT GIẢI RỐI $total MẪU TRONG {0:D2}:{1:D2}!" -f $totalMin, $totalSec -ForegroundColor Green
Write-Host "Tất cả các file *_deob.ps1 đã được tạo thành công!" -ForegroundColor Cyan
