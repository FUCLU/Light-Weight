# PowerShell 5.1 automation for Invoke-Obfuscation inside VM
param(
    [string]$InputDir = "C:\Light-Weight\data\pilot",
    [string]$OutputDir = "C:\Light-Weight\data\obfuscated",
    [string]$ModulePath = "C:\Light-Weight\tools\Invoke-Obfuscation\Invoke-Obfuscation.psd1"
)

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8

if (Test-Path $ModulePath) {
    Import-Module $ModulePath -Force
} else {
    Write-Host "[!] Canh bao: Khong tim thay Invoke-Obfuscation tai $ModulePath" -ForegroundColor Red
}

if (-not (Test-Path $OutputDir)) { New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null }

$files = Get-ChildItem -Path $InputDir -Filter "*.ps1"
$total = $files.Count
$idx = 0
$startTime = Get-Date

Write-Host "`n=== BAT DAU LAM ROI $total SCRIPTS (INVOKE-OBFUSCATION S1-S4) ===" -ForegroundColor Cyan
Write-Host "Moi script sinh ra 4 bien the: S1 Token, S2 Encoding, S3 Launcher, S4 Multi-Layer (Hex)`n" -ForegroundColor DarkGray

foreach ($f in $files) {
    $idx++
    $elapsed = ((Get-Date) - $startTime).TotalSeconds
    $secRemain = if ($idx -gt 0) { [math]::Round(($total - $idx) * ($elapsed / $idx)) } else { 0 }
    $percent = [math]::Round(($idx / $total) * 100, 1)
    $remainMin = [int]($secRemain / 60)
    $remainSec = [int]($secRemain % 60)
    
    # 1. Thanh tiến trình đồ họa phía trên PowerShell
    Write-Progress -Activity "Dang lam roi Scripts Pilot (CCS '19)" `
                   -Status "[$idx / $total - $percent%] $($f.Name)" `
                   -PercentComplete $percent `
                   -SecondsRemaining $secRemain
    
    # 2. Dòng trạng thái cố định độ rộng trong Terminal (chống tràn viền)
    $shortName = if ($f.Name.Length -gt 35) { $f.Name.Substring(0, 32) + "..." } else { $f.Name.PadRight(35) }
    $statusMsg = ("`r  [{0,3}/{1} - {2,5}%] Xu ly: {3} | Con lai: {4:D2}:{5:D2}    " -f $idx, $total, $percent, $shortName, $remainMin, $remainSec)
    Write-Host -NoNewline $statusMsg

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

    # S4: Multi-Layer / Hex (CCS '19 S4)
    try {
        $s4 = Out-ObfuscatedStringCommand -ScriptPath $f.FullName -Hex -NoNewLines
        Set-Content -Path (Join-Path $outSub "S4_multilayer.ps1") -Value $s4 -Encoding UTF8
    } catch { }
}

Write-Progress -Activity "Dang lam roi Scripts Pilot (CCS '19)" -Completed
$totalElapsed = [math]::Round(((Get-Date) - $startTime).TotalSeconds)
$totalMin = [int]($totalElapsed / 60)
$totalSec = [int]($totalElapsed % 60)
Write-Host ("`n`n[+] HOAN TAT LAM ROI $total SCRIPTS TRONG {0:D2}:{1:D2}!" -f $totalMin, $totalSec) -ForegroundColor Green
Write-Host "Tong so mau da tao tai $OutputDir (moi mau 4 bien the roi S1-S4 + 1 ban goc)." -ForegroundColor Cyan
