param(
    [string]$InputDir = "C:\Light-Weight\data\pilot",
    [string]$OutputDir = "C:\Light-Weight\data\obfuscated",
    [switch]$Force,
    [switch]$WorkerMode
)

chcp 65001 | Out-Null
[Console]::InputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = "SilentlyContinue"
$ProgressPreference = if ($WorkerMode) { "SilentlyContinue" } else { "Continue" }

# Định nghĩa 4 scheme làm rối theo đúng Table 2 & Figure 1 trong Li et al. (CCS '19)
function ConvertTo-RandomCase([string]$text) {
    $chars = $text.ToCharArray()
    for ($i = 0; $i -lt $chars.Length; $i++) {
        if (($i % 2) -eq 0) { $chars[$i] = [char]::ToUpperInvariant($chars[$i]) }
        else { $chars[$i] = [char]::ToLowerInvariant($chars[$i]) }
    }
    return ($chars -join '')
}

function ConvertTo-FormatSplit([string]$s) {
    # Chia chuỗi thành 2-3 mảnh đảo thứ tự bằng toán tử -f (giống Invoke-Obfuscation O1+O2)
    $esc = $s.Replace("'", "''")
    if ($esc.Length -lt 2) { return "'$esc'" }
    if ($esc.Length -ge 6) {
        $t1 = [math]::Floor($esc.Length / 3)
        $t2 = [math]::Floor(2 * $esc.Length / 3)
        $p0 = $esc.Substring(0, $t1)
        $p1 = $esc.Substring($t1, $t2 - $t1)
        $p2 = $esc.Substring($t2)
        return "('{2}{0}{1}' -f '$p1','$p2','$p0')"
    }
    $mid = [math]::Floor($esc.Length / 2)
    $a = $esc.Substring(0, $mid)
    $b = $esc.Substring($mid)
    return "('{1}{0}' -f '$b','$a')"
}

function ConvertTo-S1Token([string]$code) {
    # S1: O1 + O2 (Full Token-level via PSParser::Tokenize: mọi Command, Member sau dấu chấm, và String literal)
    $errs = $null
    $tokens = [System.Management.Automation.PSParser]::Tokenize($code, [ref]$errs)
    if ($null -eq $tokens -or $tokens.Count -eq 0) {
        return "# [CCS '19 S1] O1+O2 Token-Level Obfuscation`r`n" + $code
    }

    $sb = New-Object System.Text.StringBuilder($code)
    # Duyệt ngược từ cuối file để không làm lệch offset các token đứng trước
    for ($i = $tokens.Count - 1; $i -ge 0; $i--) {
        $tk = $tokens[$i]
        $prev = if ($i -gt 0) { $tokens[$i - 1] } else { $null }
        $next = if ($i -lt ($tokens.Count - 1)) { $tokens[$i + 1] } else { $null }

        if ($tk.Type -eq [System.Management.Automation.Language.TokenKind]::Command -or $tk.Type -eq 'Command') {
            $name = $tk.Content
            if (-not [string]::IsNullOrWhiteSpace($name) -and $name.Length -ge 2) {
                $rc = ConvertTo-RandomCase $name
                # Chỉ bọc &('...') nếu không nằm sau toán tử '.' hoặc '&' hoặc đứng đầu pipeline/statement
                $isFirstInCmd = ($null -eq $prev) -or ($prev.Type -in @('NewLine', 'StatementSeparator', 'Operator', 'GroupStart'))
                if ($isFirstInCmd -and $name -notmatch '^[.&\\]|^(function|filter|if|elseif|else|for|foreach|while|switch|try|catch|finally|param|return|throw|break|continue)$') {
                    $rep = "&(" + (ConvertTo-FormatSplit $rc) + ")"
                    [void]$sb.Remove($tk.Start, $tk.Length)
                    [void]$sb.Insert($tk.Start, $rep)
                }
            }
        }
        elseif ($tk.Type -eq 'Member' -and $null -ne $prev -and $prev.Content -eq '.' -and $null -ne $next -and $next.Content -eq '(') {
            # Biến đổi lời gọi method động: .DownloadString(...) -> .('{1}{0}' -f ...)(...)
            $mname = $tk.Content
            if (-not [string]::IsNullOrWhiteSpace($mname) -and $mname.Length -ge 3) {
                $rc = ConvertTo-RandomCase $mname
                $rep = "(" + (ConvertTo-FormatSplit $rc) + ")"
                [void]$sb.Remove($tk.Start, $tk.Length)
                [void]$sb.Insert($tk.Start, $rep)
            }
        }
        elseif ($tk.Type -eq 'String' -and $tk.Length -ge 5) {
            # Chỉ tách chuỗi nháy đơn '...' (không đụng chuỗi nháy kép có biến nội suy $var)
            $rawTok = $code.Substring($tk.Start, $tk.Length)
            if ($rawTok.StartsWith("'") -and $rawTok.EndsWith("'") -and $tk.Content.Length -ge 3) {
                $rcStr = $tk.Content
                $rep = ConvertTo-FormatSplit $rcStr
                [void]$sb.Remove($tk.Start, $tk.Length)
                [void]$sb.Insert($tk.Start, $rep)
            }
        }
    }
    return "# [CCS '19 S1] O1+O2 Full Token-Level Obfuscation`r`n" + $sb.ToString()
}

function ConvertTo-S2Encoding([string]$code) {
    # S2: O1 + O2 (Script block-level: split 3 mảnh đảo thứ tự + -f + gọi động IEX)
    $b64 = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($code))
    $t1 = [math]::Floor($b64.Length / 3)
    $t2 = [math]::Floor(2 * $b64.Length / 3)
    $p0 = $b64.Substring(0, $t1)
    $p1 = $b64.Substring($t1, $t2 - $t1)
    $p2 = $b64.Substring($t2)
    $sb = @(
        "# [CCS '19 S2] O1+O2 Script Block-Level Obfuscation",
        "`$p = '{2}{0}{1}' -f '$p1', '$p2', '$p0'",
        "`$dec = [SyStEm.TeXt.EnCoDiNg]::UTF8.GetString([CoNvErT]::FromBase64String(`$p))",
        "& ('{1}{0}' -f 'ExPrEsSiOn','InVoKe-') `$dec"
    ) -join "`r`n"
    return $sb
}

function ConvertTo-S3Launcher([string]$code) {
    # S3: O1 + O3 (Script block-level, SecureString encoding có khóa - Figure 1b & Table 2)
    $key = 1..16
    $sec = ConvertTo-SecureString -String $code -AsPlainText -Force
    $enc = ((ConvertFrom-SecureString -SecureString $sec -Key $key) -join '') -replace '\s+', ''
    $sb = @(
        "# [CCS '19 S3] O1+O3 Script Block-Level (SecureString Encoding)",
        "`$SecstringEncoding = [RuNtImE.InTeRoPsErViCeS.MaRsHaL]::PtRtOsTrInGaUtO([RuNtImE.InTeRoPsErViCeS.MaRsHaL]::SeCuReStRiNgToBsTr(('" + $enc + "' | CoNvErTtO-SeCuReStRiNg -KeY (1..16))))",
        "& ('{1}{0}' -f 'e-Expression','InVoK') `$SecstringEncoding"
    ) -join "`r`n"
    return $sb
}

function ConvertTo-S4MultiLayer([string]$code) {
    # S4: O1 + O3 (Script block-level, Hex encoding không khóa + Dynamic Launcher - Table 2)
    $bytes = [System.Text.Encoding]::UTF8.GetBytes($code)
    $hex = if ($bytes.Length -gt 0) { [System.BitConverter]::ToString($bytes).Replace('-', '') } else { '' }
    $sb = @(
        "# [CCS '19 S4] O1+O3 Script Block-Level (Hex Encoding + Dynamic Launcher)",
        "`$hx = '$hex'",
        "`$arr = for (`$i = 0; `$i -lt `$hx.Length; `$i += 2) { [Convert]::ToByte(`$hx.Substring(`$i, 2), 16) }",
        "`$launcher = (gV '*MdR*').NaME[3,11,2]-joIn''",
        "& `$launcher ([System.Text.Encoding]::UTF8.GetString(`$arr))"
    ) -join "`r`n"
    return $sb
}

function Write-TextAtomic([string]$TargetPath, [string]$TextContent) {
    $tmpPath = "$TargetPath.tmp"
    [System.IO.File]::WriteAllText($tmpPath, $TextContent, [System.Text.UTF8Encoding]::new($true))
    Move-Item -Path $tmpPath -Destination $TargetPath -Force
}

function Test-SampleReady([string]$OutSub) {
    if (-not (Test-Path $OutSub)) { return $false }
    $reqFiles = @("original.ps1", "S1_token.ps1", "S2_encoding.ps1", "S3_launcher.ps1", "S4_multilayer.ps1")
    foreach ($rf in $reqFiles) {
        $rp = Join-Path $OutSub $rf
        if (-not (Test-Path $rp) -or ((Get-Item $rp).Length -le 0)) {
            return $false
        }
    }
    return $true
}

function Invoke-ObfuscateOneScript([string]$InputFile, [string]$OutSub, [switch]$ForceWrite) {
    if (-not $ForceWrite -and (Test-SampleReady $OutSub)) {
        return "SKIP"
    }
    if (-not (Test-Path $InputFile)) {
        return "ERR|Missing input file"
    }

    $rawCode = [System.IO.File]::ReadAllText($InputFile, [System.Text.Encoding]::UTF8)
    if ([string]::IsNullOrWhiteSpace($rawCode)) {
        $rawCode = Get-Content -Path $InputFile -Raw
    }
    if ([string]::IsNullOrWhiteSpace($rawCode)) {
        return "SKIP"
    }

    if (-not (Test-Path $OutSub)) { New-Item -ItemType Directory -Path $OutSub -Force | Out-Null }

    $origTmp = Join-Path $OutSub "original.ps1.tmp"
    Copy-Item $InputFile -Destination $origTmp -Force
    Move-Item -Path $origTmp -Destination (Join-Path $OutSub "original.ps1") -Force

    Write-TextAtomic (Join-Path $OutSub "S1_token.ps1") (ConvertTo-S1Token $rawCode)
    Write-TextAtomic (Join-Path $OutSub "S2_encoding.ps1") (ConvertTo-S2Encoding $rawCode)
    Write-TextAtomic (Join-Path $OutSub "S3_launcher.ps1") (ConvertTo-S3Launcher $rawCode)
    Write-TextAtomic (Join-Path $OutSub "S4_multilayer.ps1") (ConvertTo-S4MultiLayer $rawCode)
    return "OK"
}

if ($WorkerMode) {
    [Console]::Out.WriteLine("READY")
    [Console]::Out.Flush()
    while ($true) {
        $line = [Console]::In.ReadLine()
        if ($null -eq $line) { break }
        $trimmed = $line.Trim()
        if ($trimmed -eq "" ) { continue }
        if ($trimmed -eq "__EXIT__") { break }
        try {
            $job = $trimmed | ConvertFrom-Json
            $status = Invoke-ObfuscateOneScript -InputFile ([string]$job.in) -OutSub ([string]$job.out) -ForceWrite:([bool]$job.force)
            [Console]::Out.WriteLine($status)
        } catch {
            $errMsg = ($_.Exception.Message -replace '[\r\n]+', ' ')
            [Console]::Out.WriteLine("ERR|$errMsg")
        }
        [Console]::Out.Flush()
    }
    exit 0
}

if (-not (Test-Path $OutputDir)) { New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null }

$files = Get-ChildItem -Path $InputDir -Filter "*.ps1"
$total = $files.Count
$idx = 0
$skipped = 0
$created = 0
$startTime = Get-Date

Write-Host "`n=== BẮT ĐẦU LÀM RỐI $total SCRIPTS (INVOKE-OBFUSCATION S1-S4) ===" -ForegroundColor Cyan
Write-Host "Mỗi script sẽ sinh ra 4 biến thể: S1 Token, S2 Encoding, S3 Launcher, S4 Multi-Layer (tự động skip mẫu đã làm rối)`n" -ForegroundColor DarkGray

foreach ($f in $files) {
    $idx++
    $outSub = Join-Path $OutputDir ($f.BaseName)
    if (-not $Force -and (Test-SampleReady $outSub)) {
        $skipped++
        continue
    }

    $elapsed = ((Get-Date) - $startTime).TotalSeconds
    $secRemain = if ($created -gt 0) { [math]::Round(($total - $idx) * ($elapsed / $created)) } else { 0 }
    $percent = [math]::Round(($idx / [math]::Max($total, 1)) * 100, 1)
    $remainMin = [int]($secRemain / 60)
    $remainSec = [int]($secRemain % 60)

    Write-Progress -Activity "Đang làm rối Scripts (CCS '19 S1-S4)" `
                   -Status "[$idx / $total - $percent%] $($f.Name) | Skip: $skipped" `
                   -PercentComplete $percent `
                   -SecondsRemaining $secRemain

    $shortName = if ($f.Name.Length -gt 35) { $f.Name.Substring(0, 32) + "..." } else { $f.Name.PadRight(35) }
    $statusMsg = ("`r  [{0,3}/{1} - {2,5}%] Đang xử lý: {3} | Skip: {4} | Còn lại: {5:D2}:{6:D2}    " -f $idx, $total, $percent, $shortName, $skipped, $remainMin, $remainSec)
    Write-Host -NoNewline $statusMsg

    $res = Invoke-ObfuscateOneScript -InputFile $f.FullName -OutSub $outSub -ForceWrite:$Force
    if ($res -eq "OK") { $created++ } else { $skipped++ }
}

Write-Progress -Activity "Đang làm rối Scripts (CCS '19 S1-S4)" -Completed
$totalElapsed = [math]::Round(((Get-Date) - $startTime).TotalSeconds)
$totalMin = [int]($totalElapsed / 60)
$totalSec = [int]($totalElapsed % 60)
$totalObf = $total * 4
Write-Host ("`n`n[+] HOÀN TẤT LÀM RỐI $total SCRIPTS TRONG {0:D2}:{1:D2}! (Tạo mới: $created | Bỏ qua sẵn có: $skipped)" -f $totalMin, $totalSec) -ForegroundColor Green
Write-Host "Tổng cộng $totalObf mẫu biến thể mã rối (S1-S4) đã sẵn sàng tại $OutputDir." -ForegroundColor Cyan
