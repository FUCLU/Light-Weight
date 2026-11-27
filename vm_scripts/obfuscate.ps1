# PowerShell 5.1 automation for Invoke-Obfuscation inside VM
param(
    [string]$InputDir = "C:\Light-Weight\data\pilot",
    [string]$OutputDir = "C:\Light-Weight\data\obfuscated",
    [string]$ModulePath = "C:\Light-Weight\tools\Invoke-Obfuscation\Invoke-Obfuscation.psd1"
)

Import-Module $ModulePath -Force
if (-not (Test-Path $OutputDir)) { New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null }

$files = Get-ChildItem -Path $InputDir -Filter "*.ps1"
$total = $files.Count
$idx = 0

Write-Host "=== Bắt đầu làm rối $total scripts với Invoke-Obfuscation (S1-S4) ===" -ForegroundColor Cyan
foreach ($f in $files) {
    $idx++
    Write-Progress -Activity "Obfuscating Pilot Scripts" -Status "[$idx / $total] $($f.Name)" -PercentComplete (($idx / $total) * 100)
    
    $outSub = Join-Path $OutputDir ($f.BaseName)
    if (-not (Test-Path $outSub)) { New-Item -ItemType Directory -Path $outSub -Force | Out-Null }
    
    # Sao chép bản gốc
    Copy-Item $f.FullName -Destination (Join-Path $outSub "original.ps1") -Force
    
    # S1: Token All
    try {
        $s1 = Out-ObfuscatedStringCommand -ScriptPath $f.FullName -TokenAll -NoNewLines
        Set-Content -Path (Join-Path $outSub "S1_token.ps1") -Value $s1 -Encoding UTF8
    } catch { }

    # S2: AST Encoding
    try {
        $s2 = Out-ObfuscatedStringCommand -ScriptPath $f.FullName -Ascii -NoNewLines
        Set-Content -Path (Join-Path $outSub "S2_encoding.ps1") -Value $s2 -Encoding UTF8
    } catch { }

    # S3: Launcher Rnd
    try {
        $s3 = Out-ObfuscatedStringCommand -ScriptPath $f.FullName -Launcher Rnd -NoNewLines
        Set-Content -Path (Join-Path $outSub "S3_launcher.ps1") -Value $s3 -Encoding UTF8
    } catch { }
}

Write-Host "Hoàn tất làm rối tập Pilot!" -ForegroundColor Green
