# Batch deobfuscation using PowershellDeobfuscation.exe inside VM
param(
    [string]$DeobExe = "C:\Light-Weight\tools\PowershellDeobfuscation.exe",
    [string]$TargetDir = "C:\Light-Weight\data\obfuscated"
)

$obfFiles = Get-ChildItem -Path $TargetDir -Recurse -Filter "S*.ps1"
$total = $obfFiles.Count
$idx = 0

Write-Host "=== Giải rối $total mẫu bằng PowershellDeobfuscation.exe ===" -ForegroundColor Cyan
foreach ($f in $obfFiles) {
    $idx++
    $outPath = Join-Path $f.DirectoryName ($f.BaseName + "_deob.ps1")
    Write-Progress -Activity "Deobfuscating" -Status "[$idx / $total] $($f.Name)" -PercentComplete (($idx / $total) * 100)
    
    & $DeobExe $f.FullName $outPath
}
Write-Host "Hoàn tất giải rối!" -ForegroundColor Green
