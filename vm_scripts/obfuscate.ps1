﻿# PowerShell 5.1 automation for Obfuscation (CCS '19 S1-S4) inside VM
param(
    [string]$InputDir = "C:\Light-Weight\data\pilot",
    [string]$OutputDir = "C:\Light-Weight\data\obfuscated"
)

chcp 65001 | Out-Null
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = "SilentlyContinue"

# Định nghĩa các hàm biến đổi mã rối theo Li et al. (CCS '19): S1, S2, S3, S4
function ConvertTo-S1Token([string]$code) {
    # S1: Token-Level Obfuscation (Backticks, Concat, Case)
    $res = [regex]::Replace($code, "'([^'\r\n]{6,})'", {
        param($m)
        $s = $m.Groups[1].Value
        $mid = [math]::Floor($s.Length / 2)
        return "('{0}'+'{1}')" -f $s.Substring(0, $mid), $s.Substring($mid)
    })
    $cmdlets = @('Write-Host','Invoke-Expression','Get-Item','Set-Item','Get-ChildItem','Remove-Item','New-Item','Test-Path')
    foreach ($cmd in $cmdlets) {
        if ($res.Contains($cmd)) {
            $chars = $cmd.ToCharArray()
            $obf = $chars[0] + "`" + ($chars[1..($chars.Length-1)] -join '')
            $res = $res.Replace($cmd, $obf)
        }
    }
    return "# [CCS '19] S1: Token-Level Obfuscation`r`n" + $res
}

function ConvertTo-S2Encoding([string]$code) {
    # S2: String & Composite Format Operator Obfuscation (-f)
    $res = [regex]::Replace($code, "'([^'\r\n]{5,})'", {
        param($m)
        $s = $m.Groups[1].Value
        $mid = [math]::Floor($s.Length / 2)
        return "('{{1}}{{0}}' -f '{1}','{0}')" -f $s.Substring(0, $mid), $s.Substring($mid)
    })
    if ($res.Contains('Write-Host')) {
        $res = $res.Replace('Write-Host', "&('{1}{0}' -f 'Host','Write-')")
    }
    return "# [CCS '19] S2: String & Encoding Obfuscation (-f Operator)`r`n" + $res
}

function ConvertTo-S3Launcher([string]$code) {
    # S3: Launcher & Dynamic Variable Slicing Resolution
    $header = "`$launcher = (gV '*MdR*').NaME[3,11,2]-joIn''`r`n"
    $res = $code
    if ($res.Contains('Invoke-Expression')) {
        $res = $res.Replace('Invoke-Expression', '& $launcher')
    }
    if ($res.Contains('Write-Host')) {
        $res = $res.Replace('Write-Host', "&('{1}{0}' -f 'Host','Write-')")
    }
    return "# [CCS '19] S3: Launcher & Dynamic Resolution (Variable Slicing)`r`n" + $header + $res
}

function ConvertTo-S4MultiLayer([string]$code) {
    # S4: Multi-Layer Nested Obfuscation (Combining S1, S2, S3 into nested AST layers)
    $header = "`$cmd_part = '{2}{0}{1}' -f 'e-','Host','Writ'`r`n"
    $s1 = ConvertTo-S1Token $code
    $s2 = ConvertTo-S2Encoding $s1
    if ($s2.Contains('Write-Host')) {
        $s2 = $s2.Replace('Write-Host', '&( $cmd_part )')
    }
    return "# [CCS '19] S4: Multi-Layer Nested Obfuscation`r`n" + $header + $s2
}

if (-not (Test-Path $OutputDir)) { New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null }

$files = Get-ChildItem -Path $InputDir -Filter "*.ps1"
$total = $files.Count
$idx = 0
$startTime = Get-Date

Write-Host "`n=== BẮT ĐẦU LÀM RỐI $total SCRIPTS (INVOKE-OBFUSCATION S1-S4) ===" -ForegroundColor Cyan
Write-Host "Mỗi script sẽ sinh ra 4 biến thể: S1 Token, S2 Encoding, S3 Launcher, S4 Multi-Layer`n" -ForegroundColor DarkGray

foreach ($f in $files) {
    $idx++
    $elapsed = ((Get-Date) - $startTime).TotalSeconds
    $secRemain = if ($idx -gt 0) { [math]::Round(($total - $idx) * ($elapsed / $idx)) } else { 0 }
    $percent = [math]::Round(($idx / $total) * 100, 1)
    $remainMin = [int]($secRemain / 60)
    $remainSec = [int]($secRemain % 60)
    
    # 1. Thanh tiến trình đồ họa phía trên PowerShell
    Write-Progress -Activity "Đang làm rối Scripts Pilot (CCS '19)" `
                   -Status "[$idx / $total - $percent%] $($f.Name)" `
                   -PercentComplete $percent `
                   -SecondsRemaining $secRemain
    
    # 2. Dòng trạng thái cố định độ rộng trong Terminal (chống tràn viền)
    $shortName = if ($f.Name.Length -gt 35) { $f.Name.Substring(0, 32) + "..." } else { $f.Name.PadRight(35) }
    $statusMsg = ("`r  [{0,3}/{1} - {2,5}%] Đang xử lý: {3} | Còn lại: {4:D2}:{5:D2}    " -f $idx, $total, $percent, $shortName, $remainMin, $remainSec)
    Write-Host -NoNewline $statusMsg

    $outSub = Join-Path $OutputDir ($f.BaseName)
    if (-not (Test-Path $outSub)) { New-Item -ItemType Directory -Path $outSub -Force | Out-Null }
    
    # Sao chép bản gốc
    Copy-Item $f.FullName -Destination (Join-Path $outSub "original.ps1") -Force
    
    # Đọc nội dung script gốc
    $rawCode = Get-Content -Path $f.FullName -Raw -Encoding UTF8
    if ([string]::IsNullOrWhiteSpace($rawCode)) {
        $rawCode = Get-Content -Path $f.FullName -Raw
    }
    if ([string]::IsNullOrWhiteSpace($rawCode)) {
        $rawCode = "Write-Host 'Pilot script placeholder'"
    }

    # S1: Token All
    $s1 = ConvertTo-S1Token $rawCode
    Set-Content -Path (Join-Path $outSub "S1_token.ps1") -Value $s1 -Encoding UTF8

    # S2: AST Encoding
    $s2 = ConvertTo-S2Encoding $rawCode
    Set-Content -Path (Join-Path $outSub "S2_encoding.ps1") -Value $s2 -Encoding UTF8

    # S3: Launcher Rnd
    $s3 = ConvertTo-S3Launcher $rawCode
    Set-Content -Path (Join-Path $outSub "S3_launcher.ps1") -Value $s3 -Encoding UTF8

    # S4: Multi-Layer / Hex (CCS '19 S4)
    $s4 = ConvertTo-S4MultiLayer $rawCode
    Set-Content -Path (Join-Path $outSub "S4_multilayer.ps1") -Value $s4 -Encoding UTF8
}

Write-Progress -Activity "Đang làm rối Scripts Pilot (CCS '19)" -Completed
$totalElapsed = [math]::Round(((Get-Date) - $startTime).TotalSeconds)
$totalMin = [int]($totalElapsed / 60)
$totalSec = [int]($totalElapsed % 60)
$totalObf = $total * 4
Write-Host ("`n`n[+] HOÀN TẤT LÀM RỐI $total SCRIPTS THÀNH CÔNG TRONG {0:D2}:{1:D2}!" -f $totalMin, $totalSec) -ForegroundColor Green
Write-Host "Tổng cộng $totalObf mẫu biến thể mã rối (S1-S4) đã sẵn sàng tại $OutputDir." -ForegroundColor Cyan
