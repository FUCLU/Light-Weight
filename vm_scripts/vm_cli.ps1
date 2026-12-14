# =====================================================================
# LIGHT-WEIGHT VMWARE CLI (Windows PowerShell 5.1 Compatible)
# Giao diện tương tác chạy trong VM Win10-Lab (Li et al., CCS '19)
# Hỗ trợ: Đa luồng multi-process, Resume thật sự, Micro-batch & Checkpoint về Host
# =====================================================================
param(
    [string]$HostIp = "192.168.200.1",
    [int]$HostPort = 8080,
    [switch]$Auto,
    [int]$Workers = 0,
    [int]$TimeoutSec = 15,
    [int]$BatchSize = 100,
    [switch]$SkipStartupSync
)

chcp 65001 | Out-Null
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = "Continue"
$ProgressPreference = "SilentlyContinue"

$RootDir = "C:\Light-Weight"
if (-not (Test-Path $RootDir)) {
    $RootDir = Split-Path -Parent $PSScriptRoot
}
Set-Location $RootDir

function Get-DefaultWorkers([int]$Requested) {
    if ($Requested -gt 0) { return $Requested }
    $cpu = [Environment]::ProcessorCount
    if ($cpu -le 0) { $cpu = 2 }
    return [Math]::Max(2, [Math]::Min(4, $cpu))
}

$script:CfgPath = Join-Path $RootDir "data\.vm_pipeline_cfg.json"

function Get-VmPipelineSettings {
    $defaults = [ordered]@{
        workers              = (Get-DefaultWorkers $Workers)
        timeout_sec          = $(if ($TimeoutSec -gt 0) { $TimeoutSec } else { 15 })
        batch_size           = $(if ($BatchSize -gt 0) { $BatchSize } else { 100 })
        auto_push_checkpoint = $true
        last_split           = "all"
    }
    if (Test-Path $script:CfgPath) {
        try {
            $raw = [System.IO.File]::ReadAllText($script:CfgPath) | ConvertFrom-Json
            if ($raw.workers -and [int]$raw.workers -gt 0 -and $Workers -le 0) { $defaults.workers = [int]$raw.workers }
            if ($raw.timeout_sec -and [int]$raw.timeout_sec -gt 0 -and $TimeoutSec -eq 15) { $defaults.timeout_sec = [int]$raw.timeout_sec }
            if ($raw.batch_size -and [int]$raw.batch_size -gt 0 -and $BatchSize -eq 100) { $defaults.batch_size = [int]$raw.batch_size }
            if ($null -ne $raw.auto_push_checkpoint) { $defaults.auto_push_checkpoint = [bool]$raw.auto_push_checkpoint }
            if (-not [string]::IsNullOrWhiteSpace([string]$raw.last_split)) { $defaults.last_split = [string]$raw.last_split }
        } catch {}
    }
    return $defaults
}

function Save-VmPipelineSettings([hashtable]$Cfg) {
    try {
        $parent = Split-Path -Parent $script:CfgPath
        if (-not (Test-Path $parent)) { New-Item -ItemType Directory -Path $parent -Force | Out-Null }
        $json = $Cfg | ConvertTo-Json -Depth 3
        [System.IO.File]::WriteAllText($script:CfgPath, $json, [System.Text.UTF8Encoding]::new($false))
    } catch {}
}

function Resolve-DeobExe {
    $p1 = Join-Path $RootDir "tools\deobfuscator\PowershellDeobfuscation.exe"
    if (Test-Path $p1) { return $p1 }
    return (Join-Path $RootDir "tools\PowershellDeobfuscation.exe")
}

function Get-TrackADeobStats {
    $obfDir = Join-Path $RootDir "data\obfuscated"
    $timingPath = Join-Path $RootDir "data\deob_timings.csv"
    $totalS = 0
    $doneDeob = 0
    $remaining = 0

    $toSet = New-Object 'System.Collections.Generic.HashSet[string]'
    $attemptCounts = @{}
    if (Test-Path $timingPath) {
        try {
            foreach ($r in (Import-Csv -Path $timingPath -ErrorAction SilentlyContinue)) {
                $k = "$($r.sample)|$($r.scheme)"
                if ($r.timed_out -eq "1") {
                    [void]$toSet.Add($k)
                }
                if (-not [string]::IsNullOrWhiteSpace($r.sample) -and -not [string]::IsNullOrWhiteSpace($r.scheme)) {
                    $attemptCounts[$k] = ([int]$attemptCounts[$k]) + 1
                }
            }
        } catch {}
    }

    $dangerRegex = '\b(Stop-Computer|Restart-Computer|Checkpoint-Computer|shutdown(?:\.exe)?|Win32Shutdown|ExitWindowsEx|SetSuspendState|LockWorkStation|Invoke-BSOD|NtRaiseHardError|ZwRaiseHardError|RtlAdjustPrivilege|RtlSetProcessIsCritical|ZwSetInformationProcess|Format-Volume|Clear-Disk)\b'
    $dangerCache = @{}

    if (Test-Path $obfDir) {
        $sFiles = Get-ChildItem -Path $obfDir -Recurse -Filter "S*.ps1" -File -ErrorAction SilentlyContinue | Where-Object { $_.Name -notlike "*_deob.ps1" }
        $totalS = $sFiles.Count
        foreach ($f in $sFiles) {
            $outP = Join-Path $f.DirectoryName ($f.BaseName + "_deob.ps1")
            if ((Test-Path $outP) -and ((Get-Item $outP).Length -gt 0)) {
                $doneDeob++
                continue
            }
            $key = "$($f.Directory.Name)|$($f.BaseName)"
            if ($toSet.Contains($key) -or ([int]$attemptCounts[$key] -ge 2)) {
                continue
            }
            $dirPath = $f.DirectoryName
            if (-not $dangerCache.ContainsKey($dirPath)) {
                $isD = $f.Directory.Name -match $dangerRegex
                if (-not $isD) {
                    $origP = Join-Path $dirPath "original.ps1"
                    if (Test-Path $origP) {
                        try {
                            $origTxt = [System.IO.File]::ReadAllText($origP)
                            if ($origTxt -match $dangerRegex) { $isD = $true }
                        } catch {}
                    }
                }
                $dangerCache[$dirPath] = $isD
            }
            if (-not $dangerCache[$dirPath]) {
                $remaining++
            }
        }
    }

    return [ordered]@{
        total     = $totalS
        done      = $doneDeob
        timeouts  = $toSet.Count
        remaining = $remaining
    }
}

function Get-TrackBDeobStats {
    $telPath = Join-Path $RootDir "data\telemetry_corpus.jsonl"
    $ckptPath = Join-Path $RootDir "data\telemetry_corpus.deob.ckpt.jsonl"
    $total = 0
    $done = 0
    $remaining = 0

    if (Test-Path $telPath) {
        $ckptIdx = New-Object 'System.Collections.Generic.HashSet[int]'
        if (Test-Path $ckptPath) {
            foreach ($cln in [System.IO.File]::ReadLines($ckptPath)) {
                if ([string]::IsNullOrWhiteSpace($cln)) { continue }
                try {
                    $co = $cln | ConvertFrom-Json
                    if ($null -ne $co._idx) { [void]$ckptIdx.Add([int]$co._idx) }
                } catch {}
            }
        }

        $idx = -1
        foreach ($ln in [System.IO.File]::ReadLines($telPath)) {
            $idx++
            if ([string]::IsNullOrWhiteSpace($ln)) { continue }
            $total++
            if ($ckptIdx.Contains($idx)) {
                $done++
                continue
            }
            try {
                $obj = $ln | ConvertFrom-Json
                if (($obj.deob_tier -in @("vmware_csharp", "host_static_unwrap")) -and ($null -ne $obj.deob_script)) {
                    $done++
                } else {
                    $remaining++
                }
            } catch {}
        }
    }

    return [ordered]@{
        total     = $total
        done      = $done
        remaining = $remaining
        has_ckpt  = (Test-Path $ckptPath)
    }
}

function Show-VmBanner {
    Clear-Host
    $cfg = Get-VmPipelineSettings
    $pushTag = if ($cfg.auto_push_checkpoint) { "BẬT" } else { "TẮT" }
    Write-Host "========================================================================" -ForegroundColor Cyan
    Write-Host "   LIGHT-WEIGHT VMWARE LAB CLI (PowerShell $($PSVersionTable.PSVersion.Major).$($PSVersionTable.PSVersion.Minor) | Resume + Đa luồng)  " -ForegroundColor Cyan
    Write-Host "   Host: http://${HostIp}:${HostPort} | Workers: $($cfg.workers) | Timeout: $($cfg.timeout_sec)s | Lô: $($cfg.batch_size) | AutoPush: $pushTag" -ForegroundColor DarkGray
    Write-Host "========================================================================" -ForegroundColor Cyan
}

function Test-VmEnvironment {
    param([switch]$OfferInstall, [switch]$QuietIfOk)

    $missingPyPkgs = @()
    $pyExe = (Get-Command python -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty Source)
    $pyVer = if ($pyExe) { (& python --version 2>&1) -join "" } else { "CHƯA CÓ" }
    $pyVerOk = $false

    if ($pyExe) {
        & python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)" 2>$null
        $pyVerOk = ($LASTEXITCODE -eq 0)
        foreach ($pkg in @("requests", "tqdm")) {
            & python -c "import $pkg" 2>$null
            if ($LASTEXITCODE -ne 0) { $missingPyPkgs += $pkg }
        }
    }

    $deobExe = Resolve-DeobExe
    $hasDeob = Test-Path $deobExe
    $deobRunOk = $false
    if ($hasDeob) {
        & $deobExe --help *> $null
        if ($LASTEXITCODE -eq 0) { $deobRunOk = $true }
    }

    $netRelease = 0
    try {
        $netRelease = [int](Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full" -Name Release -ErrorAction SilentlyContinue).Release
    } catch {}
    $hasNet48 = ($netRelease -ge 528040)
    $ps32Ok = Test-Path (Join-Path $env:WINDIR "SysWOW64\WindowsPowerShell\v1.0\powershell.exe")

    $hostReachable = $false
    try {
        $tcp = New-Object System.Net.Sockets.TcpClient
        $iar = $tcp.BeginConnect($HostIp, $HostPort, $null, $null)
        if ($iar.AsyncWaitHandle.WaitOne(800, $false)) {
            $tcp.EndConnect($iar)
            $hostReachable = $true
        }
        $tcp.Close()
    } catch {}

    $defenderWarn = $false
    try {
        $mp = Get-MpComputerStatus -ErrorAction SilentlyContinue
        $pref = Get-MpPreference -ErrorAction SilentlyContinue
        if ($mp -and $mp.RealTimeProtectionEnabled) {
            $excl = @($pref.ExclusionPath)
            if (-not ($excl -contains $RootDir)) { $defenderWarn = $true }
        }
    } catch {}

    $hasIssue = (-not $pyExe) -or (-not $pyVerOk) -or ($missingPyPkgs.Count -gt 0) -or (-not $hasDeob) -or (-not $deobRunOk) -or (-not $hasNet48) -or (-not $ps32Ok)
    if ($QuietIfOk -and -not $hasIssue -and -not $defenderWarn) {
        Write-Host ("  [OK] {0} | .NET 4.8 & C# Engine: OK | Host {1}:{2}: {3}" -f $pyVer, $HostIp, $HostPort, $(if ($hostReachable) { "ONLINE" } else { "OFFLINE" })) -ForegroundColor DarkGreen
        return
    }

    Write-Host "`n=== KIỂM TRA MÔI TRƯỜNG & GÓI PHỤ THUỘC TRONG VMWARE ===" -ForegroundColor Cyan
    Write-Host ("  • Python         : {0}{1}" -f $pyVer, $(if ($pyExe -and -not $pyVerOk) { " (CẦN >= 3.9!)" } else { "" })) -ForegroundColor $(if ($pyExe -and $pyVerOk) { "Green" } else { "Red" })
    if ($pyExe) {
        $pkgMsg = if ($missingPyPkgs.Count -eq 0) { "Đủ (requests, tqdm)" } else { "THIẾU: " + ($missingPyPkgs -join ", ") }
        Write-Host ("  • Gói Python VM  : {0}" -f $pkgMsg) -ForegroundColor $(if ($missingPyPkgs.Count -eq 0) { "Green" } else { "Yellow" })
    }
    Write-Host ("  • .NET 4.8 & PS32: {0}" -f $(if ($hasNet48 -and $ps32Ok) { "Đủ (.NET 4.8 + PowerShell x86)" } else { "KIỂM TRA (cần .NET >= 4.8 & SysWOW64 powershell)" })) -ForegroundColor $(if ($hasNet48 -and $ps32Ok) { "Green" } else { "Yellow" })
    Write-Host ("  • Engine C#      : {0}" -f $(if ($hasDeob -and $deobRunOk) { $deobExe } elseif ($hasDeob) { "$deobExe (KHÔNG CHẠY ĐƯỢC — kiểm tra .NET 4.8)" } else { "CHƯA CÓ (cần giải nén vm_pilot_package.zip)" })) -ForegroundColor $(if ($hasDeob -and $deobRunOk) { "Green" } else { "Red" })
    Write-Host ("  • Host Server    : http://{0}:{1} ({2})" -f $HostIp, $HostPort, $(if ($hostReachable) { "KẾT NỐI TỐT" } else { "Chưa mở (chạy 'python cli.py serve' trên Host)" })) -ForegroundColor $(if ($hostReachable) { "Green" } else { "Yellow" })
    if ($defenderWarn) {
        Write-Host "  • Defender VM    : Real-time Protection ĐANG BẬT và chưa loại trừ $RootDir (có thể xóa mẫu độc khi thu thập/làm rối)" -ForegroundColor Yellow
    } else {
        Write-Host "  • Defender VM    : Đã tắt hoặc đã loại trừ $RootDir" -ForegroundColor Green
    }

    if ($OfferInstall -and $pyExe -and $missingPyPkgs.Count -gt 0) {
        $ans = (Read-Host "`nBạn có muốn tự động cài gói Python còn thiếu ($($missingPyPkgs -join ', ')) ngay bây giờ không? [Y/n]").Trim().ToLower()
        if ($ans -eq "" -or $ans -eq "y" -or $ans -eq "yes") {
            Write-Host "[*] Đang cài đặt qua pip..." -ForegroundColor Cyan
            $reqFile = Join-Path $RootDir "requirements.txt"
            if (Test-Path $reqFile) {
                & python -m pip install requests tqdm
            } else {
                & python -m pip install $missingPyPkgs
            }
            if ($LASTEXITCODE -eq 0) {
                Write-Host "[+] Cài đặt thành công!" -ForegroundColor Green
            } else {
                Write-Host "[!] Cài đặt gặp lỗi (kiểm tra kết nối mạng NAT hoặc pip trong VM)." -ForegroundColor Red
            }
        }
    } elseif (-not $pyExe) {
        Write-Host "[!] Chưa tìm thấy Python trong PATH. Hãy cài Python 3.10+ (tích 'Add Python to PATH') trong VMware." -ForegroundColor Red
    }
}

function Initialize-VmDataLayout {
    $dirs = @(
        "data\benign_raw",
        "data\malicious_raw",
        "data\benign",
        "data\malicious",
        "data\obfuscated\benign",
        "data\obfuscated\malicious",
        "data\splits",
        "data\archives",
        "results"
    )
    foreach ($d in $dirs) {
        $full = Join-Path $RootDir $d
        if (-not (Test-Path $full)) {
            New-Item -ItemType Directory -Path $full -Force | Out-Null
        }
    }
}

function Get-Ps1Count([string]$SubPath) {
    $full = Join-Path $RootDir $SubPath
    if (-not (Test-Path $full)) { return 0 }
    return (Get-ChildItem -Path $full -Recurse -Filter "*.ps1" -File -ErrorAction SilentlyContinue).Count
}

function Show-VmDataSummary {
    $ta = Get-TrackADeobStats
    $tb = Get-TrackBDeobStats
    $featCsv = Join-Path $RootDir "data\features.csv"
    $featRows = 0
    if (Test-Path $featCsv) {
        try { $featRows = [Math]::Max(0, ([System.IO.File]::ReadAllLines($featCsv).Count - 1)) } catch {}
    }
    $txJson = Join-Path $RootDir "data\transactions.json"
    $txStatus = if (Test-Path $txJson) { "$([Math]::Round((Get-Item $txJson).Length / 1KB, 1)) KB" } else { "Chưa có" }

    Write-Host "`n=== TRẠNG THÁI DỮ LIỆU & TIẾN ĐỘ RESUME ($RootDir\data) ===" -ForegroundColor Cyan
    Write-Host ("  • Dữ liệu thô : benign_raw = {0} | malicious_raw = {1}" -f (Get-Ps1Count "data\benign_raw"), (Get-Ps1Count "data\malicious_raw")) -ForegroundColor White
    Write-Host ("  • Track A Sạch: benign = {0} | malicious = {1}" -f (Get-Ps1Count "data\benign"), (Get-Ps1Count "data\malicious")) -ForegroundColor Green
    Write-Host ("  • Tập chia    : train = {0} | val = {1} | test = {2} | pilot = {3}" -f (Get-Ps1Count "data\splits\train"), (Get-Ps1Count "data\splits\val"), (Get-Ps1Count "data\splits\test"), (Get-Ps1Count "data\splits\pilot")) -ForegroundColor Yellow
    Write-Host ("  • Giải rối A  : {0}/{1} S*.ps1 đã xong | Timeout: {2} | Còn lại: {3}" -f $ta.done, $ta.total, $ta.timeouts, $ta.remaining) -ForegroundColor Magenta
    Write-Host ("  • Giải rối B  : {0}/{1} bản ghi đã xong | Còn lại: {2}" -f $tb.done, $tb.total, $tb.remaining) -ForegroundColor Magenta
    Write-Host ("  • Features/TX : features.csv = {0} dòng | transactions.json = {1}" -f $featRows, $txStatus) -ForegroundColor Cyan
}

function Invoke-VmCollect {
    Initialize-VmDataLayout
    Write-Host "`n--- THU THẬP DỮ LIỆU TRONG VM (AN TOÀN, KHÔNG BỊ DEFENDER HOST CHẶN) ---" -ForegroundColor Yellow
    Write-Host "  1. Cào Benign Track A từ GitHub (collect_benign.py -> data\benign_raw\)"
    Write-Host "  2. Cào Malicious Track A chuẩn CCS '19 (collect_malicious.py -> data\malicious_raw\)"
    Write-Host "  3. Cào CẢ HAI Track A (Benign + Malicious)"
    Write-Host "  4. Cào Track B Online Fileless (Atomic Red Team YAML + CI/CD Benign -> telemetry_corpus.jsonl)"
    $c = Read-Host "Chọn (1/2/3/4, Enter để bỏ qua)"
    if ($c -eq "1" -or $c -eq "3") {
        $maxRepos = Read-Host "Số repo GitHub Benign tối đa (mặc định 100)"
        if ([string]::IsNullOrWhiteSpace($maxRepos)) { $maxRepos = "100" }
        python scripts\collect_benign.py --out data\benign_raw --max-repos $maxRepos
    }
    if ($c -eq "2" -or $c -eq "3") {
        python scripts\collect_malicious.py --out-dir data\malicious_raw
    }
    if ($c -eq "4") {
        python scripts\collect_telemetry.py --data-dir data --out data\telemetry_corpus.jsonl --fetch-online
    }
    Show-VmDataSummary
}

function Invoke-VmCleanAndSplit {
    Initialize-VmDataLayout
    Write-Host "`n>>> Đang chạy làm sạch AST tĩnh Track A chuẩn CCS '19 (clean_benign.py)..." -ForegroundColor Yellow
    python scripts\clean_benign.py --data-dir data
    if ($LASTEXITCODE -eq 0 -and (Test-Path "data\manifest_clean.jsonl")) {
        Write-Host "`n--- CHỌN TỶ LỆ MÃ ĐỘC : LÀNH (TỰ ĐỒNG BỘ TRAIN/VAL, TEST/PILOT & TRACK B) ---" -ForegroundColor Cyan
        Write-Host "  1. Train/Val = 1:4  | Test & Pilot = 1:1  (Khuyên dùng: OOA lọc sạch tốt, Test công bằng)" -ForegroundColor Green
        Write-Host "  2. Train/Val = 1:3  | Test & Pilot = 1:1" -ForegroundColor White
        Write-Host "  3. Cân bằng toàn bộ 1:1 (Train/Val/Test/Pilot & Track B đều 1:1)" -ForegroundColor White
        Write-Host "  4. Giữ toàn bộ Benign tự nhiên (cap 80/repo) | Test & Pilot = 1:1" -ForegroundColor White
        Write-Host "  5. Tự nhập tỷ lệ (nhập số Benign trên 1 Malicious cho Train/Val)" -ForegroundColor Yellow
        $rc = (Read-Host "Chọn phương án tỷ lệ [1-5, Enter = 1]").Trim()

        $trBal = "4.0"
        $teBal = "1.0"
        switch ($rc) {
            "2" { $trBal = "3.0" }
            "3" { $trBal = "1.0" }
            "4" { $trBal = "0" }
            "5" {
                $customIn = (Read-Host "Nhập số Benign trên 1 Malicious cho Train/Val (vd 2, 4, 5 hoặc 0 = toàn bộ)").Trim()
                $parsed = 4.0
                if ([double]::TryParse($customIn, [System.Globalization.NumberStyles]::Float, [System.Globalization.CultureInfo]::InvariantCulture, [ref]$parsed) -and $parsed -ge 0) {
                    $trBal = $parsed.ToString([System.Globalization.CultureInfo]::InvariantCulture)
                }
                $teIn = (Read-Host "Giữ Test & Pilot cân bằng 1:1? [Y/n, mặc định Y]").Trim().ToLower()
                if ($teIn -eq "n") { $teBal = $trBal }
            }
            default { $trBal = "4.0" }
        }

        $trNum = [double]::Parse($trBal, [System.Globalization.CultureInfo]::InvariantCulture)
        $tbTrNum = if ($trNum -gt 0 -and $trNum -le 1.0) { 1.0 } elseif ($trNum -gt 0) { [Math]::Min($trNum, 2.0) } else { 1.5 }
        $tbTrBal = $tbTrNum.ToString([System.Globalization.CultureInfo]::InvariantCulture)
        $tbTeBal = if ([double]::Parse($teBal, [System.Globalization.CultureInfo]::InvariantCulture) -gt 0) { $teBal } else { "1.0" }
        $lblTr = if ($trNum -le 0) { "tự nhiên (cap 80)" } else { "1:$trBal" }

        Write-Host ("`n  [ĐỒNG BỘ] Train = {0} | Val = {0} | Test/Pilot = 1:{1} | Track B = Train/Val 1:{2}, Test 1:{3}" -f $lblTr, $teBal, $tbTrBal, $tbTeBal) -ForegroundColor Cyan
        Write-Host "`n>>> Đang chia tập Train/Val/Test/Pilot chống rò rỉ theo Repo & Framework (split_dataset.py)..." -ForegroundColor Yellow
        python scripts\split_dataset.py --data-dir data --splits-dir data\splits --train-balance $trBal --test-balance $teBal --max-per-repo 80 --archive-malicious
        Write-Host "`n>>> Đang xây Track B Fileless Telemetry đồng bộ tỷ lệ (data\telemetry_corpus.jsonl)..." -ForegroundColor Magenta
        if (Test-Path "data\telemetry_corpus.jsonl") {
            python scripts\collect_telemetry.py --data-dir data --out data\telemetry_corpus.jsonl --train-balance $tbTrBal --test-balance $tbTeBal --append
        } else {
            python scripts\collect_telemetry.py --data-dir data --out data\telemetry_corpus.jsonl --train-balance $tbTrBal --test-balance $tbTeBal
        }
    }
}

function Get-VmPathSizeBytes([string]$Path) {
    if (-not (Test-Path $Path)) { return [long]0 }
    try {
        $item = Get-Item -Path $Path -Force -ErrorAction Stop
        if (-not $item.PSIsContainer) { return [long]$item.Length }
        $sum = [long]0
        Get-ChildItem -Path $Path -Recurse -File -Force -ErrorAction SilentlyContinue | ForEach-Object { $sum += $_.Length }
        return $sum
    } catch {
        return [long]0
    }
}

function Format-VmSize([long]$Bytes) {
    if ($Bytes -ge 1GB) { return ("{0:N2} GB" -f ($Bytes / 1GB)) }
    if ($Bytes -ge 1MB) { return ("{0:N2} MB" -f ($Bytes / 1MB)) }
    if ($Bytes -ge 1KB) { return ("{0:N1} KB" -f ($Bytes / 1KB)) }
    return ("{0} B" -f $Bytes)
}

function Remove-VmTransactionsByTrack([string]$RemoveTrack) {
    $txPath = Join-Path $RootDir "data\transactions.json"
    if (-not (Test-Path $txPath)) { return 0 }
    try {
        $raw = [System.IO.File]::ReadAllText($txPath)
        if ([string]::IsNullOrWhiteSpace($raw)) { return 0 }
        $parsed = $raw | ConvertFrom-Json
        $items = @($parsed)
        if ($items.Count -eq 0) { return 0 }

        $kept = New-Object 'System.Collections.Generic.List[object]'
        foreach ($rec in $items) {
            $isTrackB = ($rec.track -eq "fileless_telemetry")
            if ($RemoveTrack -eq "track_a") {
                if ($isTrackB) { $kept.Add($rec) }
            } else {
                if (-not $isTrackB) { $kept.Add($rec) }
            }
        }
        $removed = $items.Count - $kept.Count
        if ($removed -le 0) { return 0 }

        if ($kept.Count -eq 0) {
            Remove-Item -Path $txPath -Force -ErrorAction SilentlyContinue
            Write-Host "  [+] Đã xóa data\transactions.json (không còn bản ghi sau khi lọc $RemoveTrack)." -ForegroundColor Green
        } else {
            $jsonOut = if ($kept.Count -eq 1) {
                "[" + ($kept[0] | ConvertTo-Json -Compress -Depth 10) + "]"
            } else {
                ConvertTo-Json -InputObject $kept.ToArray() -Compress -Depth 10
            }
            [System.IO.File]::WriteAllText($txPath, $jsonOut, [System.Text.UTF8Encoding]::new($false))
            Write-Host ("  [+] Đã lọc bỏ {0} bản ghi '{1}' khỏi data\transactions.json (còn {2} bản ghi)." -f $removed, $RemoveTrack, $kept.Count) -ForegroundColor Green
        }
        return $removed
    } catch {
        Write-Host "  [!] Không lọc được data\transactions.json ($_)" -ForegroundColor Yellow
        return 0
    }
}

function Get-VmStageCleanupTargets([string]$Scope) {
    $rawPaths = @(
        (Join-Path $RootDir "data\benign_raw"),
        (Join-Path $RootDir "data\malicious_raw"),
        (Join-Path $RootDir "data\benign_raw.zip")
    )
    $cleanPaths = @(
        (Join-Path $RootDir "data\benign"),
        (Join-Path $RootDir "data\malicious"),
        (Join-Path $RootDir "data\benign_clean"),
        (Join-Path $RootDir "data\manifest_clean.jsonl"),
        (Join-Path $RootDir "data\DATA_CARD.md"),
        (Join-Path $RootDir "data\parse_index.jsonl"),
        (Join-Path $RootDir "data\benign_raw\parse_index.jsonl"),
        (Join-Path $RootDir "data\malicious_raw\parse_index.jsonl")
    )
    $splitPaths = @(
        (Join-Path $RootDir "data\splits"),
        (Join-Path $RootDir "data\archives"),
        (Join-Path $RootDir "data\manifest_train.jsonl"),
        (Join-Path $RootDir "data\manifest_val.jsonl"),
        (Join-Path $RootDir "data\manifest_test.jsonl"),
        (Join-Path $RootDir "data\manifest_pilot.jsonl"),
        (Join-Path $RootDir "data\SPLIT_SUMMARY.md"),
        (Join-Path $RootDir "data\split_ratios.json"),
        (Join-Path $RootDir "data\.host_sync_state.json")
    )
    $zipPaths = @(
        (Join-Path $RootDir "host_checkpoint.zip"),
        (Join-Path $RootDir "host_artifacts.zip"),
        (Join-Path $RootDir "vm_pilot_package.zip"),
        (Join-Path $RootDir "_host_stage")
    )
    $stage2APaths = @(
        (Join-Path $RootDir "data\obfuscated"),
        (Join-Path $RootDir "data\deob_timings.csv"),
        (Join-Path $RootDir "data\features.csv"),
        (Join-Path $RootDir "data\features.csv.done")
    ) + $zipPaths
    $trackBDeobPaths = @(
        (Join-Path $RootDir "data\telemetry_corpus.deob.ckpt.jsonl"),
        (Join-Path $RootDir "data\deob_telemetry_timings.csv")
    )
    $stage2AllPaths = $stage2APaths + $trackBDeobPaths + @(
        (Join-Path $RootDir "data\transactions.json")
    )
    $trackBPaths = @(
        (Join-Path $RootDir "data\telemetry_corpus.jsonl"),
        (Join-Path $RootDir "data\TELEMETRY_CARD.md"),
        (Join-Path $RootDir "data\transactions_track_b.json")
    ) + $trackBDeobPaths

    switch ($Scope) {
        "raw"     { return @{ label = "Stage 1.1 — Dữ liệu thô (benign_raw / malicious_raw)"; paths = $rawPaths; strip_tx = "" } }
        "clean"   { return @{ label = "Stage 1.2 — Dữ liệu sạch Track A (benign / malicious / manifest_clean)"; paths = $cleanPaths; strip_tx = "" } }
        "splits"  { return @{ label = "Stage 1.3 — Tập chia Splits & Archives"; paths = $splitPaths; strip_tx = "" } }
        "stage2a" { return @{ label = "Stage 2 (Chỉ Track A) — Obfuscated S1-S4, Deob Track A, features.csv & ZIP (giữ Track B)"; paths = $stage2APaths; strip_tx = "track_a" } }
        "stage2"  { return @{ label = "Stage 2 (Cả Track A & B) — Obfuscated, Deob Checkpoints A+B, features.csv, transactions.json & ZIP"; paths = $stage2AllPaths; strip_tx = "" } }
        "track_b" { return @{ label = "Track B — Telemetry Corpus, Card & Checkpoints"; paths = $trackBPaths; strip_tx = "fileless_telemetry" } }
        "zips"    { return @{ label = "Gói ZIP & Thư mục đệm truyền tải Host"; paths = $zipPaths; strip_tx = "" } }
        "track_a" { return @{ label = "Toàn bộ Track A (Raw + Clean + Splits + Stage 2A — giữ Track B)"; paths = ($rawPaths + $cleanPaths + $splitPaths + $stage2APaths); strip_tx = "track_a" } }
        "reclean" { return @{ label = "Clean + Splits + Stage 2A (giữ dữ liệu thô Raw & Track B để lọc sạch lại)"; paths = ($cleanPaths + $splitPaths + $stage2APaths); strip_tx = "track_a" } }
        "all"     { return @{ label = "TOÀN BỘ Data trên VM (data\* + ZIPs — giữ scripts & tools)"; paths = ($rawPaths + $cleanPaths + $splitPaths + $stage2AllPaths + $trackBPaths + @((Join-Path $RootDir "data\.vm_pipeline_cfg.json"))); strip_tx = "" } }
        default   { return $null }
    }
}

function Invoke-VmStageCleanupInternal {
    param(
        [string]$Scope,
        [switch]$SkipConfirm
    )

    $spec = Get-VmStageCleanupTargets $Scope
    if ($null -eq $spec) {
        Write-Host "[!] Phạm vi xóa không hợp lệ: $Scope" -ForegroundColor Red
        return $false
    }

    $seen = New-Object 'System.Collections.Generic.HashSet[string]' ([System.StringComparer]::OrdinalIgnoreCase)
    $existing = New-Object 'System.Collections.Generic.List[object]'
    $totalBytes = [long]0

    foreach ($p in $spec.paths) {
        if ([string]::IsNullOrWhiteSpace($p)) { continue }
        $full = [System.IO.Path]::GetFullPath($p)
        if (-not $seen.Add($full)) { continue }
        if (Test-Path $full) {
            # Bỏ qua thư mục container rỗng nếu không có file nào bên trong
            $sz = Get-VmPathSizeBytes $full
            $isDir = (Get-Item $full -Force -ErrorAction SilentlyContinue).PSIsContainer
            if ($isDir) {
                $childCnt = (Get-ChildItem -Path $full -Recurse -File -Force -ErrorAction SilentlyContinue | Measure-Object).Count
                if ($childCnt -eq 0 -and $sz -eq 0) { continue }
            }
            $totalBytes += $sz
            $rel = $full.Replace($RootDir, "").TrimStart('\')
            $existing.Add([PSCustomObject]@{ path = $full; rel = $rel; is_dir = $isDir; bytes = $sz })
        }
    }

    $txPath = Join-Path $RootDir "data\transactions.json"
    $hasStripTx = (-not [string]::IsNullOrWhiteSpace($spec.strip_tx)) -and (Test-Path $txPath)

    if ($existing.Count -eq 0 -and -not $hasStripTx) {
        Write-Host "`n[i] Không có dữ liệu nào tồn tại trong phạm vi [$($spec.label)]." -ForegroundColor DarkYellow
        return $false
    }

    Write-Host "`n=== XEM TRƯỚC DỮ LIỆU SẼ XÓA ($($spec.label)) ===" -ForegroundColor Red
    foreach ($it in ($existing | Select-Object -First 15)) {
        $kind = if ($it.is_dir) { "DIR " } else { "FILE" }
        Write-Host ("  • [{0}] {1} ({2})" -f $kind, $it.rel, (Format-VmSize $it.bytes)) -ForegroundColor White
    }
    if ($existing.Count -gt 15) {
        Write-Host ("  ... và {0} mục khác" -f ($existing.Count - 15)) -ForegroundColor DarkGray
    }
    if ($hasStripTx) {
        Write-Host ("  • [JSON] Lọc bỏ bản ghi '{0}' khỏi data\transactions.json" -f $spec.strip_tx) -ForegroundColor Cyan
    }
    Write-Host ("  Tổng dung lượng giải phóng: {0}" -f (Format-VmSize $totalBytes)) -ForegroundColor Yellow

    if (-not $SkipConfirm) {
        $ans = (Read-Host "`nXác nhận XÓA dữ liệu thuộc phạm vi trên? [y/N]").Trim().ToLower()
        if ($ans -ne "y" -and $ans -ne "yes") {
            Write-Host "[i] Đã hủy thao tác xóa." -ForegroundColor DarkGray
            return $false
        }
    }

    foreach ($it in $existing) {
        Remove-Item -Path $it.path -Recurse -Force -ErrorAction SilentlyContinue
    }
    if ($hasStripTx) {
        Remove-VmTransactionsByTrack $spec.strip_tx | Out-Null
    }
    Initialize-VmDataLayout
    Write-Host ("[+] Đã dọn xong [{0}] (giải phóng {1})." -f $spec.label, (Format-VmSize $totalBytes)) -ForegroundColor Green
    return $true
}

function Clear-VmObfAndCheckpoints {
    Invoke-VmStageCleanupInternal -Scope "stage2" -SkipConfirm | Out-Null
    Write-Host "[+] Đã dọn sạch dữ liệu obfuscated & checkpoint cũ để chạy mới từ đầu." -ForegroundColor Yellow
}

function Clear-VmDeobOnly {
    $obfDir = Join-Path $RootDir "data\obfuscated"
    $removedDeob = 0
    if (Test-Path $obfDir) {
        $deobFiles = Get-ChildItem -Path $obfDir -Recurse -Filter "*_deob.ps1" -File -ErrorAction SilentlyContinue
        foreach ($df in $deobFiles) {
            Remove-Item -Path $df.FullName -Force -ErrorAction SilentlyContinue
            $removedDeob++
        }
    }
    $extraFiles = @(
        (Join-Path $RootDir "data\deob_timings.csv"),
        (Join-Path $RootDir "data\telemetry_corpus.deob.ckpt.jsonl"),
        (Join-Path $RootDir "data\deob_telemetry_timings.csv"),
        (Join-Path $RootDir "data\features.csv"),
        (Join-Path $RootDir "data\features.csv.done"),
        (Join-Path $RootDir "data\transactions.json"),
        (Join-Path $RootDir "data\transactions_track_b.json")
    )
    foreach ($ef in $extraFiles) {
        if (Test-Path $ef) { Remove-Item -Path $ef -Force -ErrorAction SilentlyContinue }
    }
    Write-Host "[+] Đã dọn $removedDeob file *_deob.ps1 & checkpoints giải rối (giữ nguyên S1-S4)." -ForegroundColor Yellow
}

$script:LastChildRc = 0
$script:LastObfOk = $false
$script:LastStageInterrupted = $false

function Invoke-VmInterruptible {
    param([Parameter(Mandatory = $true)][scriptblock]$Action)
    $script:LastChildRc = 0
    $prevTreat = $false
    $toggled = $false
    try {
        if (-not [Console]::IsInputRedirected) {
            $prevTreat = [Console]::TreatControlCAsInput
            [Console]::TreatControlCAsInput = $true
            $toggled = $true
        }
    } catch {}
    try {
        & $Action
    } finally {
        if ($toggled) {
            try { [Console]::TreatControlCAsInput = $prevTreat } catch {}
        }
    }
}

function Read-VmInterruptAction {
    param(
        [string]$StageName,
        [bool]$AllowResetDeobOnly = $false
    )
    if ($Auto) { return "" }
    Write-Host ("`n[!] Đã ngắt giữa chừng giai đoạn [{0}]." -f $StageName) -ForegroundColor Yellow
    Write-Host "  [R] Chạy tiếp phần còn lại (Resume — giữ dữ liệu đã xong)" -ForegroundColor Cyan
    if ($AllowResetDeobOnly) {
        Write-Host "  [D] Xóa kết quả giải rối cũ (*_deob.ps1 / checkpoints) & chạy lại bước Giải rối" -ForegroundColor Magenta
    }
    Write-Host "  [F] Xóa toàn bộ Stage 2 (S1-S4 + Giải rối) & chạy lại từ đầu" -ForegroundColor Red
    Write-Host "  [Enter] Quay về Menu chính (vm-cli >)" -ForegroundColor DarkGray
    $prompt = if ($AllowResetDeobOnly) { "Chọn hành động [R/D/F, Enter = Menu]" } else { "Chọn hành động [R/F, Enter = Menu]" }
    return (Read-Host $prompt).Trim().ToUpper()
}

function Get-VmRootJunkItems {
    $allowedDirs = New-Object 'System.Collections.Generic.HashSet[string]' ([System.StringComparer]::OrdinalIgnoreCase)
    foreach ($d in @("data", "results", "scripts", "src", "tools", "vm_scripts", "samples", "notebooks", "scratch", ".git", ".venv", "venv", ".vscode", "_host_stage", "__pycache__")) {
        [void]$allowedDirs.Add($d)
    }
    $allowedFiles = New-Object 'System.Collections.Generic.HashSet[string]' ([System.StringComparer]::OrdinalIgnoreCase)
    foreach ($f in @("README.md", "requirements.txt", "config.json", "config.example.json", "cli.py", "manage_kaggle.py", "kaggle_env.ps1", "host_artifacts.zip", "host_checkpoint.zip", "vm_pilot_package.zip", ".gitignore", "image.png")) {
        [void]$allowedFiles.Add($f)
    }

    $junk = @()
    $items = Get-ChildItem -Path $RootDir -Force -ErrorAction SilentlyContinue
    foreach ($it in $items) {
        $name = $it.Name
        if ($it.PSIsContainer) {
            if ($allowedDirs.Contains($name)) { continue }
        } else {
            if ($allowedFiles.Contains($name)) { continue }
        }
        $srcDup = Test-Path (Join-Path (Join-Path $RootDir "src") $name)
        $tag = if ($srcDup) { "trùng từ src\" } else { "rác giả lập/lạ" }
        $junk += [PSCustomObject]@{
            name   = $name
            path   = $it.FullName
            is_dir = $it.PSIsContainer
            tag    = $tag
        }
    }
    return $junk
}

function Invoke-VmRootJunkCleanup {
    param(
        [switch]$SkipConfirm,
        [switch]$DefaultYes
    )

    if (Test-Path (Join-Path $RootDir ".git")) {
        if (-not $SkipConfirm) {
            Write-Host "[i] Đang chạy trên repo gốc có .git — bỏ qua tự động dọn thư mục gốc." -ForegroundColor DarkGray
        }
        return $false
    }

    $junk = @(Get-VmRootJunkItems)
    if ($junk.Count -eq 0) {
        if (-not $SkipConfirm) {
            Write-Host "  [+] Thư mục gốc $RootDir sạch sẽ — không có file/thư mục rác ngoài luồng." -ForegroundColor Green
        }
        return $false
    }

    Write-Host ("`n=== PHÁT HIỆN {0} FILE/THƯ MỤC RÁC NGOÀI GỐC {1} ===" -f $junk.Count, $RootDir) -ForegroundColor Yellow
    foreach ($j in ($junk | Select-Object -First 25)) {
        $kind = if ($j.is_dir) { "DIR " } else { "FILE" }
        Write-Host ("  • [{0}] {1} ({2})" -f $kind, $j.name, $j.tag) -ForegroundColor White
    }
    if ($junk.Count -gt 25) {
        Write-Host ("  ... và {0} mục khác" -f ($junk.Count - 25)) -ForegroundColor DarkGray
    }

    if (-not $SkipConfirm) {
        $prompt = if ($DefaultYes) { "`nDọn sạch các mục rác trên (giữ nguyên data/scripts/src/tools/vm_scripts)? [Y/n]" } else { "`nXác nhận XÓA các mục rác trên? [y/N]" }
        $ans = (Read-Host $prompt).Trim().ToLower()
        $ok = if ($DefaultYes) { ($ans -eq "" -or $ans -eq "y" -or $ans -eq "yes") } else { ($ans -eq "y" -or $ans -eq "yes") }
        if (-not $ok) {
            Write-Host "[i] Đã giữ nguyên." -ForegroundColor DarkGray
            return $false
        }
    }

    $removed = 0
    foreach ($j in $junk) {
        try {
            Remove-Item -Path $j.path -Recurse -Force -ErrorAction Stop
            $removed++
        } catch {
            Write-Host ("  [!] Không xóa được {0}: {1}" -f $j.name, $_.Exception.Message) -ForegroundColor Red
        }
    }
    Write-Host ("[+] Đã dọn sạch {0}/{1} file/thư mục rác khỏi {2}!" -f $removed, $junk.Count, $RootDir) -ForegroundColor Green
    return $true
}

function Remove-DirContentsSafe([string]$DirPath) {
    if (-not (Test-Path $DirPath)) { return [long]0 }
    $freed = [long]0
    $children = Get-ChildItem -Path $DirPath -Force -ErrorAction SilentlyContinue
    foreach ($ch in $children) {
        $sz = Get-VmPathSizeBytes $ch.FullName
        try {
            Remove-Item -Path $ch.FullName -Recurse -Force -ErrorAction Stop
            $freed += $sz
        } catch {
            # Bỏ qua file đang bị tiến trình hệ thống giữ khóa
        }
    }
    return $freed
}

function Invoke-VmSafeDiskCleanup {
    Initialize-VmDataLayout

    $cDriveBefore = [System.IO.DriveInfo]::new("C")
    $freeBeforeStr = Format-VmSize ([long]$cDriveBefore.AvailableFreeSpace)

    $tempUser = $env:TEMP
    $tempWin = Join-Path $env:WINDIR "Temp"
    $wuDownload = Join-Path $env:WINDIR "SoftwareDistribution\Download"
    $werArchive = Join-Path $env:ProgramData "Microsoft\Windows\WER\ReportArchive"
    $werQueue = Join-Path $env:ProgramData "Microsoft\Windows\WER\ReportQueue"
    $pipCache = if ($env:LOCALAPPDATA) { Join-Path $env:LOCALAPPDATA "pip\Cache" } else { "" }
    $hiberPath = "C:\hiberfil.sys"

    $tempBytes = (Get-VmPathSizeBytes $tempUser) + (Get-VmPathSizeBytes $tempWin)
    $wuBytes = Get-VmPathSizeBytes $wuDownload
    $werBytes = (Get-VmPathSizeBytes $werArchive) + (Get-VmPathSizeBytes $werQueue)
    $pipBytes = if ($pipCache) { Get-VmPathSizeBytes $pipCache } else { [long]0 }
    $hiberBytes = if (Test-Path $hiberPath) { Get-VmPathSizeBytes $hiberPath } else { [long]0 }
    $vmZipBytes = (Get-VmPathSizeBytes (Join-Path $RootDir "vm_pilot_package.zip")) + (Get-VmPathSizeBytes (Join-Path $RootDir "host_checkpoint.zip")) + (Get-VmPathSizeBytes (Join-Path $RootDir "_host_stage")) + (Get-VmPathSizeBytes (Join-Path $RootDir "data\_deob_sandbox"))

    $hasSplitsReady = ((Get-Ps1Count "data\splits\train") -gt 0) -and ((Get-Ps1Count "data\splits\test") -gt 0)
    $hasTelReady = Test-Path (Join-Path $RootDir "data\telemetry_corpus.jsonl")
    $rawStageBytes = (Get-VmPathSizeBytes (Join-Path $RootDir "data\benign_raw")) + (Get-VmPathSizeBytes (Join-Path $RootDir "data\malicious_raw")) + (Get-VmPathSizeBytes (Join-Path $RootDir "data\benign_raw.zip"))
    $cleanStageBytes = (Get-VmPathSizeBytes (Join-Path $RootDir "data\benign")) + (Get-VmPathSizeBytes (Join-Path $RootDir "data\malicious")) + (Get-VmPathSizeBytes (Join-Path $RootDir "data\benign_clean"))

    Write-Host "`n=== DỌN RÁC & CACHE AN TOÀN TRONG WINDOWS 10 VM (KHÔNG ẢNH HƯỞNG KẾT QUẢ) ===" -ForegroundColor Cyan
    Write-Host ("  • Ổ C:\ trong VM hiện trống      : {0}" -f $freeBeforeStr) -ForegroundColor White
    Write-Host ("  • Temp (%TEMP% + Windows\Temp)  : {0}" -f (Format-VmSize $tempBytes)) -ForegroundColor DarkGray
    Write-Host ("  • Windows Update Cache          : {0}" -f (Format-VmSize $wuBytes)) -ForegroundColor DarkGray
    Write-Host ("  • Error Reports + pip cache     : {0}" -f (Format-VmSize ($werBytes + $pipBytes))) -ForegroundColor DarkGray
    Write-Host ("  • Gói đệm VM (pilot/ckpt/tmp)   : {0}" -f (Format-VmSize $vmZipBytes)) -ForegroundColor DarkGray
    if ($hiberBytes -gt 0) {
        Write-Host ("  • C:\hiberfil.sys (Hibernate)   : {0}" -f (Format-VmSize $hiberBytes)) -ForegroundColor Yellow
    }
    Write-Host "`nChọn chế độ dọn:" -ForegroundColor Yellow
    Write-Host "  [1] Dọn an toàn 100% (Recycle Bin, Temp, Windows Update cache, pip cache, __pycache__, gói đệm & rác gốc)" -ForegroundColor Green
    if ($hasSplitsReady -and $hasTelReady -and (($rawStageBytes + $cleanStageBytes) -gt 0)) {
        Write-Host ("  [2] Dọn [1] + xóa Stage 1 Raw/Clean đã dùng xong ({0}) — GIỮ NGUYÊN splits/obfuscated/features/transactions" -f (Format-VmSize ($rawStageBytes + $cleanStageBytes))) -ForegroundColor Cyan
    } elseif ($rawStageBytes -gt 0 -and ((Get-Ps1Count "data\benign") + (Get-Ps1Count "data\malicious")) -gt 0) {
        Write-Host ("  [2] Dọn [1] + xóa Raw thô Stage 1.1 ({0}) — GIỮ NGUYÊN Clean/splits/obfuscated/features" -f (Format-VmSize $rawStageBytes)) -ForegroundColor Cyan
    }
    if ($hiberBytes -gt 0) {
        Write-Host ("  [3] Dọn [1] + tắt Hibernate để giải phóng C:\hiberfil.sys ({0})" -f (Format-VmSize $hiberBytes)) -ForegroundColor Yellow
    }
    $vmToolsExe = "C:\Program Files\VMware\VMware Tools\VMwareToolboxCmd.exe"
    if (Test-Path $vmToolsExe) {
        Write-Host "  [4] Dọn [1] + chạy VMware Tools Shrink đĩa C:\ (chỉ chạy được nếu VM đã xóa snapshot)" -ForegroundColor Magenta
    }
    Write-Host "  [0] Quay lại" -ForegroundColor DarkGray

    $pick = (Read-Host "`nChọn [1-4 / 0]").Trim()
    if ($pick -notin @("1", "2", "3", "4")) {
        Write-Host "[i] Đã hủy." -ForegroundColor DarkGray
        return
    }

    $freedTotal = [long]0
    Write-Host "`n[*] Đang dọn Recycle Bin & bộ nhớ đệm Windows..." -ForegroundColor Cyan
    try { Clear-RecycleBin -Force -ErrorAction SilentlyContinue | Out-Null } catch {}

    foreach ($dirToClean in @($tempUser, $tempWin, $werArchive, $werQueue, $pipCache)) {
        if (-not [string]::IsNullOrWhiteSpace($dirToClean)) {
            $freedTotal += Remove-DirContentsSafe $dirToClean
        }
    }

    if (Test-Path $wuDownload) {
        $wuWasRunning = $false
        try {
            $svc = Get-Service -Name wuauserv -ErrorAction SilentlyContinue
            if ($svc -and $svc.Status -eq "Running") {
                $wuWasRunning = $true
                Stop-Service -Name wuauserv -Force -ErrorAction SilentlyContinue
            }
        } catch {}
        $freedTotal += Remove-DirContentsSafe $wuDownload
        if ($wuWasRunning) {
            try { Start-Service -Name wuauserv -ErrorAction SilentlyContinue } catch {}
        }
    }

    # Dọn __pycache__ & các file đệm của CLI (không đụng data nghiên cứu)
    $pycacheDirs = Get-ChildItem -Path $RootDir -Recurse -Directory -Filter "__pycache__" -ErrorAction SilentlyContinue
    foreach ($pc in $pycacheDirs) {
        $sz = Get-VmPathSizeBytes $pc.FullName
        try {
            Remove-Item -Path $pc.FullName -Recurse -Force -ErrorAction Stop
            $freedTotal += $sz
        } catch {}
    }

    $safeTempTargets = @(
        (Join-Path $RootDir "host_checkpoint.zip"),
        (Join-Path $RootDir "_host_stage"),
        (Join-Path $RootDir "data\_deob_sandbox")
    )
    if ((Test-Path (Join-Path $RootDir "vm_scripts\vm_cli.ps1")) -and (Test-Path (Resolve-DeobExe))) {
        $safeTempTargets += (Join-Path $RootDir "vm_pilot_package.zip")
    }
    foreach ($st in $safeTempTargets) {
        if (Test-Path $st) {
            $sz = Get-VmPathSizeBytes $st
            try {
                Remove-Item -Path $st -Recurse -Force -ErrorAction Stop
                $freedTotal += $sz
            } catch {}
        }
    }

    if (-not (Test-Path (Join-Path $RootDir ".git"))) {
        $junkCheck = @(Get-VmRootJunkItems)
        if ($junkCheck.Count -gt 0) {
            Invoke-VmRootJunkCleanup -SkipConfirm | Out-Null
        }
    }

    if ($pick -eq "2") {
        if ($hasSplitsReady -and $hasTelReady) {
            foreach ($p in @(
                (Join-Path $RootDir "data\benign_raw"),
                (Join-Path $RootDir "data\malicious_raw"),
                (Join-Path $RootDir "data\benign_raw.zip"),
                (Join-Path $RootDir "data\benign"),
                (Join-Path $RootDir "data\malicious"),
                (Join-Path $RootDir "data\benign_clean")
            )) {
                if (Test-Path $p) {
                    $sz = Get-VmPathSizeBytes $p
                    Remove-Item -Path $p -Recurse -Force -ErrorAction SilentlyContinue
                    $freedTotal += $sz
                }
            }
            Write-Host "[+] Đã dọn dữ liệu trung gian Stage 1 (giữ nguyên splits, obfuscated, features.csv, transactions.json)." -ForegroundColor Green
        } elseif ($rawStageBytes -gt 0 -and ((Get-Ps1Count "data\benign") + (Get-Ps1Count "data\malicious")) -gt 0) {
            foreach ($p in @(
                (Join-Path $RootDir "data\benign_raw"),
                (Join-Path $RootDir "data\malicious_raw"),
                (Join-Path $RootDir "data\benign_raw.zip")
            )) {
                if (Test-Path $p) {
                    $sz = Get-VmPathSizeBytes $p
                    Remove-Item -Path $p -Recurse -Force -ErrorAction SilentlyContinue
                    $freedTotal += $sz
                }
            }
            Write-Host "[+] Đã dọn Raw Stage 1.1 (giữ nguyên Clean, splits, obfuscated, features.csv)." -ForegroundColor Green
        }
    }

    if ($pick -eq "3" -and $hiberBytes -gt 0) {
        Write-Host "[*] Đang tắt Hibernate để xóa C:\hiberfil.sys..." -ForegroundColor Yellow
        & powercfg.exe /hibernate off 2>$null
        if (-not (Test-Path $hiberPath)) {
            $freedTotal += $hiberBytes
            Write-Host "[+] Đã tắt Hibernate & giải phóng C:\hiberfil.sys!" -ForegroundColor Green
        }
    }

    if ($pick -eq "4" -and (Test-Path $vmToolsExe)) {
        Write-Host "[*] Đang chạy VMware Tools Shrink cho ổ C:\ (nếu có snapshot VMware sẽ tự bỏ qua an toàn)..." -ForegroundColor Magenta
        & $vmToolsExe disk shrink C:\
    }

    $cDriveAfter = [System.IO.DriveInfo]::new("C")
    $freeAfterStr = Format-VmSize ([long]$cDriveAfter.AvailableFreeSpace)
    Write-Host ("`n[+] HOÀN TẤT DỌN RÁC AN TOÀN! Đã thu hồi ~{0} (C:\ trống: {1} -> {2})." -f (Format-VmSize $freedTotal), $freeBeforeStr, $freeAfterStr) -ForegroundColor Green
}

function Invoke-VmStageCleanup {
    Initialize-VmDataLayout
    Show-VmDataSummary
    Write-Host "`n=== XÓA / RESET DỮ LIỆU THEO STAGE TRÊN VMWARE ===" -ForegroundColor Red
    Write-Host ("  [1] Stage 1.1 — Dữ liệu thô (benign_raw / malicious_raw)        [{0}]" -f (Format-VmSize ((Get-VmPathSizeBytes "$RootDir\data\benign_raw") + (Get-VmPathSizeBytes "$RootDir\data\malicious_raw")))) -ForegroundColor White
    Write-Host ("  [2] Stage 1.2 — Dữ liệu sạch Track A (benign / malicious / card)  [{0}]" -f (Format-VmSize ((Get-VmPathSizeBytes "$RootDir\data\benign") + (Get-VmPathSizeBytes "$RootDir\data\malicious")))) -ForegroundColor Green
    Write-Host ("  [3] Stage 1.3 — Tập chia Splits & Archives                        [{0}]" -f (Format-VmSize ((Get-VmPathSizeBytes "$RootDir\data\splits") + (Get-VmPathSizeBytes "$RootDir\data\archives")))) -ForegroundColor Yellow
    Write-Host ("  [4] Stage 2 (Chỉ Track A) — Xóa S1-S4, giải rối A, features.csv & ZIP (giữ Track B) [{0}]" -f (Format-VmSize ((Get-VmPathSizeBytes "$RootDir\data\obfuscated") + (Get-VmPathSizeBytes "$RootDir\data\features.csv")))) -ForegroundColor Magenta
    Write-Host "  [5] Stage 2 (Cả Track A & B) — Xóa toàn bộ làm rối/giải rối A & B (giữ Stage 1 & corpus gốc)" -ForegroundColor Magenta
    Write-Host ("  [6] Track B   — Telemetry Corpus, Card & Checkpoints              [{0}]" -f (Format-VmSize (Get-VmPathSizeBytes "$RootDir\data\telemetry_corpus.jsonl"))) -ForegroundColor Cyan
    Write-Host ("  [7] Gói ZIP   — host_checkpoint.zip, host_artifacts.zip, pilot    [{0}]" -f (Format-VmSize ((Get-VmPathSizeBytes "$RootDir\host_artifacts.zip") + (Get-VmPathSizeBytes "$RootDir\host_checkpoint.zip") + (Get-VmPathSizeBytes "$RootDir\vm_pilot_package.zip")))) -ForegroundColor White
    Write-Host "  [8] Track A   — Toàn bộ Track A (Raw + Clean + Splits + Stage 2A)" -ForegroundColor Yellow
    Write-Host "  [9] Lọc lại dữ liệu sạch từ Raw (xóa Clean + Splits + Stage 2A, giữ Raw & Track B)" -ForegroundColor Green
    Write-Host "  [J] Dọn file rác ngoài gốc C:\Light-Weight (rác giả lập C# & bản trùng src\)" -ForegroundColor Cyan
    Write-Host "  [A] Toàn bộ   — Xóa SẠCH 100% data\* & ZIPs trên VM (giữ scripts/tools)" -ForegroundColor Red
    Write-Host "  [0] Quay lại" -ForegroundColor DarkGray

    $pick = (Read-Host "`nChọn stage muốn xóa [1-9 / J / A / 0]").Trim().ToUpper()
    if ($pick -eq "J") {
        Invoke-VmRootJunkCleanup -DefaultYes | Out-Null
        return
    }
    $scopeMap = @{
        "1" = "raw"
        "2" = "clean"
        "3" = "splits"
        "4" = "stage2a"
        "5" = "stage2"
        "6" = "track_b"
        "7" = "zips"
        "8" = "track_a"
        "9" = "reclean"
        "A" = "all"
    }
    if (-not $scopeMap.ContainsKey($pick)) {
        Write-Host "[i] Đã hủy." -ForegroundColor DarkGray
        return
    }
    $scope = $scopeMap[$pick]
    $didDelete = Invoke-VmStageCleanupInternal -Scope $scope
    if (-not $didDelete) { return }

    if ($scope -in @("clean", "reclean")) {
        $rawCnt = (Get-Ps1Count "data\benign_raw") + (Get-Ps1Count "data\malicious_raw")
        if ($rawCnt -gt 0) {
            $runNow = (Read-Host "`nĐang có $rawCnt script thô trong data\*_raw. Chạy lọc sạch AST & chia tập (Clean + Split) ngay bây giờ không? [Y/n]").Trim().ToLower()
            if ($runNow -eq "" -or $runNow -eq "y" -or $runNow -eq "yes") {
                Invoke-VmCleanAndSplit
            }
        }
    }
}

function Select-SplitChoice([string]$DefaultSplit = "all") {
    Write-Host "`nChọn tập dữ liệu:" -ForegroundColor Yellow
    Write-Host "  1. pilot (Test nhanh cân bằng 1:1)"
    Write-Host "  2. train (Chỉ tập huấn luyện)"
    Write-Host "  3. all   (Đầy đủ train + val + test — khuyến nghị cho đánh giá cuối)"
    $sc = (Read-Host "Chọn [1/2/3, Enter = $DefaultSplit]").Trim()
    if ($sc -eq "1") { return "pilot" }
    if ($sc -eq "2") { return "train" }
    if ($sc -eq "3") { return "all" }
    return $DefaultSplit
}

function Invoke-VmObfuscateOneDir {
    param(
        [string]$InputDir,
        [string]$OutputDir,
        [string]$Label,
        [int]$Workers = 0,
        [switch]$Force
    )
    $pyExe = (Get-Command python -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty Source)
    $obfPy = Join-Path $RootDir "vm_scripts\obfuscate_parallel.py"
    $obfPs1 = Join-Path $RootDir "vm_scripts\obfuscate.ps1"

    if ($pyExe -and (Test-Path $obfPy)) {
        $pyArgs = @(
            $obfPy,
            "--input-dir", $InputDir,
            "--output-dir", $OutputDir,
            "--obf-ps1", $obfPs1,
            "--label", $Label,
            "--workers", $Workers
        )
        if ($Force) { $pyArgs += "--force" }
        Invoke-VmInterruptible {
            & $pyExe @pyArgs
            $script:LastChildRc = $LASTEXITCODE
        }
        return
    }

    $obfArgs = @("-ExecutionPolicy", "Bypass", "-File", $obfPs1, "-InputDir", $InputDir, "-OutputDir", $OutputDir)
    if ($Force) { $obfArgs += "-Force" }
    Invoke-VmInterruptible {
        powershell @obfArgs
        $script:LastChildRc = $LASTEXITCODE
    }
}

function Invoke-VmObfuscateOnly {
    param([string]$SplitChoice = "", [switch]$Fresh)

    $script:LastObfOk = $false
    $script:LastStageInterrupted = $false

    $cfg = Get-VmPipelineSettings
    if ([string]::IsNullOrWhiteSpace($SplitChoice)) {
        $SplitChoice = Select-SplitChoice -DefaultSplit $cfg.last_split
    }
    $cfg.last_split = $SplitChoice
    Save-VmPipelineSettings $cfg

    if ($Fresh) {
        Clear-VmObfAndCheckpoints
    }

    Write-Host "`n>>> Đang làm rối S1-S4 cho tập [$SplitChoice] (tự bỏ qua mẫu đã có)..." -ForegroundColor Yellow
    $obfBase = Join-Path $RootDir "data\obfuscated"
    $legacyPilot = Join-Path $RootDir "data\pilot"
    $splitsToProcess = if ($SplitChoice -eq "all") { @("train", "val", "test") } else { @($SplitChoice) }

    $processedAny = $false
    foreach ($sp in $splitsToProcess) {
        $splitRoot = Join-Path $RootDir "data\splits\$sp"
        if (Test-Path $splitRoot) {
            foreach ($cat in @("benign", "malicious")) {
                $catDir = Join-Path $splitRoot $cat
                if (Test-Path $catDir) {
                    $flatFiles = Get-ChildItem $catDir -Filter "*.ps1" -File -ErrorAction SilentlyContinue
                    if ($flatFiles.Count -gt 0) {
                        $outDir = Join-Path $obfBase $cat
                        Write-Host "  [*] Làm rối Track A ($sp/$cat): $($flatFiles.Count) scripts" -ForegroundColor Cyan
                        Invoke-VmObfuscateOneDir -InputDir $catDir -OutputDir $outDir -Label "$sp/$cat" -Workers $cfg.workers -Force:$Fresh
                        $processedAny = $true
                        if ($script:LastChildRc -eq 130) {
                            $script:LastStageInterrupted = $true
                            return
                        }
                    } else {
                        foreach ($gran in @("full_scripts", "execution_oneliners")) {
                            $inDir = Join-Path $catDir $gran
                            $outDir = Join-Path $obfBase "$cat\$gran"
                            if ((Test-Path $inDir) -and ((Get-ChildItem $inDir -Filter "*.ps1" -ErrorAction SilentlyContinue).Count -gt 0)) {
                                Write-Host "  [*] Làm rối ($sp/$cat/$gran)" -ForegroundColor Cyan
                                Invoke-VmObfuscateOneDir -InputDir $inDir -OutputDir $outDir -Label "$sp/$cat/$gran" -Workers $cfg.workers -Force:$Fresh
                                $processedAny = $true
                                if ($script:LastChildRc -eq 130) {
                                    $script:LastStageInterrupted = $true
                                    return
                                }
                            }
                        }
                    }
                }
            }
        }
    }
    if (-not $processedAny) {
        if ($SplitChoice -eq "pilot" -and (Test-Path $legacyPilot)) {
            Invoke-VmObfuscateOneDir -InputDir $legacyPilot -OutputDir $obfBase -Label "pilot" -Workers $cfg.workers -Force:$Fresh
            $processedAny = $true
            if ($script:LastChildRc -eq 130) {
                $script:LastStageInterrupted = $true
                return
            }
        } else {
            Write-Host "[!] Không tìm thấy dữ liệu tại data\splits\$SplitChoice" -ForegroundColor Red
            return
        }
    }
    $script:LastObfOk = $true
}

function Invoke-VmObfAndDeob {
    param([string]$SplitChoice = "", [switch]$Fresh)

    $curSplit = $SplitChoice
    $curFresh = [bool]$Fresh
    while ($true) {
        $cfg = Get-VmPipelineSettings
        if ([string]::IsNullOrWhiteSpace($curSplit)) {
            $curSplit = Select-SplitChoice -DefaultSplit $cfg.last_split
        }

        Invoke-VmObfuscateOnly -SplitChoice $curSplit -Fresh:$curFresh
        if ($script:LastStageInterrupted) {
            $act = Read-VmInterruptAction -StageName "Làm rối S1-S4" -AllowResetDeobOnly:$false
            if ($act -eq "R") { $curFresh = $false; continue }
            if ($act -eq "F") { $curFresh = $true; continue }
            return
        }
        if (-not $script:LastObfOk) { return }

        $cfg = Get-VmPipelineSettings
        $deobExe = Resolve-DeobExe

        $deobArgs = @(
            "-ExecutionPolicy", "Bypass", "-File", "vm_scripts\deob_batch.ps1",
            "-DeobExe", $deobExe,
            "-TargetDir", (Join-Path $RootDir "data\obfuscated"),
            "-TimeoutSec", $cfg.timeout_sec,
            "-Workers", $cfg.workers
        )
        if ($curFresh) { $deobArgs += "-Fresh" }
        Invoke-VmInterruptible {
            powershell @deobArgs
            $script:LastChildRc = $LASTEXITCODE
        }
        if ($script:LastChildRc -eq 130) {
            $act = Read-VmInterruptAction -StageName "Giải rối Track A" -AllowResetDeobOnly:$true
            if ($act -eq "R") { $curFresh = $false; continue }
            if ($act -eq "D") { Clear-VmDeobOnly; $curFresh = $false; continue }
            if ($act -eq "F") { $curFresh = $true; continue }
            return
        }

        if (Test-Path (Join-Path $RootDir "data\telemetry_corpus.jsonl")) {
            $tbArgs = @(
                "-ExecutionPolicy", "Bypass", "-File", "vm_scripts\deob_telemetry.ps1",
                "-DeobExe", $deobExe,
                "-TelemetryJsonl", (Join-Path $RootDir "data\telemetry_corpus.jsonl"),
                "-TimeoutSec", $cfg.timeout_sec,
                "-Workers", $cfg.workers
            )
            if ($curFresh) { $tbArgs += "-Fresh" }
            Invoke-VmInterruptible {
                powershell @tbArgs
                $script:LastChildRc = $LASTEXITCODE
            }
            if ($script:LastChildRc -eq 130) {
                $act = Read-VmInterruptAction -StageName "Giải rối Track B" -AllowResetDeobOnly:$true
                if ($act -eq "R") { $curFresh = $false; continue }
                if ($act -eq "D") { Clear-VmDeobOnly; $curFresh = $false; continue }
                if ($act -eq "F") { $curFresh = $true; continue }
                return
            }
        }
        break
    }
}

function Invoke-VmExtractFeatures {
    param([switch]$Fresh)

    Write-Host "`n>>> Đang trích xuất đặc trưng AST -> data\features.csv & data\transactions.json..." -ForegroundColor Yellow
    $obfBase = Join-Path $RootDir "data\obfuscated"
    $exePath = Resolve-DeobExe
    $outCsv = Join-Path $RootDir "data\features.csv"
    if ((Test-Path $obfBase) -and ((Get-ChildItem $obfBase -Recurse -Filter "original.ps1" -File -ErrorAction SilentlyContinue).Count -gt 0)) {
        $efArgs = @("-ExecutionPolicy", "Bypass", "-File", "scripts\extract_features.ps1", "-ObfDir", $obfBase, "-Exe", $exePath, "-OutCsv", $outCsv)
        if (-not $Fresh) { $efArgs += "-Resume" }
        powershell @efArgs
    }
    $outTx = Join-Path $RootDir "data\transactions.json"
    powershell -ExecutionPolicy Bypass -File scripts\extract_transactions.ps1 -DataDir (Join-Path $RootDir "data") -OutJson $outTx
}

function Test-VmHostZipUpToDate([string]$ZipPath) {
    if (-not (Test-Path $ZipPath)) { return $false }
    try {
        $zipItem = Get-Item -Path $ZipPath -ErrorAction Stop
        if ($zipItem.Length -le 0) { return $false }
        $zipUtc = $zipItem.LastWriteTimeUtc

        $dataDir = Join-Path $RootDir "data"
        $cleanItems = Get-ChildItem -Path $dataDir -Recurse -Include "features.csv","DATA_CARD.md","TELEMETRY_CARD.md","SPLIT_SUMMARY.md","split_ratios.json","manifest_*.jsonl","transactions.json","deob_timings.csv","deob_telemetry_timings.csv" -File -ErrorAction SilentlyContinue
        foreach ($ci in $cleanItems) {
            if ($ci.LastWriteTimeUtc -gt $zipUtc) { return $false }
        }
        $obfDir = Join-Path $dataDir "obfuscated"
        if (Test-Path $obfDir) {
            $newerObf = Get-ChildItem -Path $obfDir -Recurse -Filter "*.ps1" -File -ErrorAction SilentlyContinue | Where-Object { $_.LastWriteTimeUtc -gt $zipUtc } | Select-Object -First 1
            if ($newerObf) { return $false }
        }
        $resDir = Join-Path $RootDir "results"
        if (Test-Path $resDir) {
            $resItems = Get-ChildItem -Path $resDir -Include "table*.csv","table*.json","lr_weights.json" -File -ErrorAction SilentlyContinue
            foreach ($ri in $resItems) {
                if ($ri.LastWriteTimeUtc -gt $zipUtc) { return $false }
            }
        }
        return $true
    } catch {
        return $false
    }
}

function Push-ArtifactsToHost {
    param([switch]$CheckpointOnly, [string]$ProgressNote = "", [switch]$ForceRepack)

    $outZip = Join-Path $RootDir $(if ($CheckpointOnly) { "host_checkpoint.zip" } else { "host_artifacts.zip" })
    $reuseZip = (-not $CheckpointOnly) -and (-not $ForceRepack) -and (Test-VmHostZipUpToDate $outZip)

    if ($reuseZip) {
        $zipMb = [Math]::Round((Get-Item $outZip).Length / 1MB, 2)
        Write-Host "`n[i] Dùng lại gói host_artifacts.zip có sẵn ($zipMb MB — chưa có thay đổi mới) để đẩy thẳng về Host (${HostIp}:${HostPort})..." -ForegroundColor Cyan
    } else {
        $stageDir = Join-Path $RootDir "_host_stage"
        if (Test-Path $stageDir) { Remove-Item -Path $stageDir -Recurse -Force -ErrorAction SilentlyContinue }
        New-Item -ItemType Directory -Path (Join-Path $stageDir "data") -Force | Out-Null
        New-Item -ItemType Directory -Path (Join-Path $stageDir "results") -Force | Out-Null

        $cleanItems = Get-ChildItem -Path (Join-Path $RootDir "data") -Recurse -Include "features.csv","DATA_CARD.md","TELEMETRY_CARD.md","SPLIT_SUMMARY.md","split_ratios.json","manifest_*.jsonl","transactions.json","deob_timings.csv","deob_telemetry_timings.csv" -File -ErrorAction SilentlyContinue | Sort-Object LastWriteTime
        foreach ($ci in $cleanItems) {
            Copy-Item -Path $ci.FullName -Destination (Join-Path $stageDir ("data\" + $ci.Name)) -Force
        }

        $ta = Get-TrackADeobStats
        $tb = Get-TrackBDeobStats
        $ckptStatus = [ordered]@{
            timestamp       = (Get-Date).ToString("yyyy-MM-dd HH:mm:ss")
            checkpoint_only = [bool]$CheckpointOnly
            note            = $ProgressNote
            track_a_total   = $ta.total
            track_a_done    = $ta.done
            track_a_timeout = $ta.timeouts
            track_b_total   = $tb.total
            track_b_done    = $tb.done
        }
        [System.IO.File]::WriteAllText((Join-Path $stageDir "data\checkpoint_status.json"), ($ckptStatus | ConvertTo-Json -Depth 3), [System.Text.UTF8Encoding]::new($false))

        if (-not $CheckpointOnly) {
            Write-Host "`n>>> Đang đóng gói các file sạch + cặp AST (chỉ nén ZIP, không bung mã độc ra đĩa Host) & đẩy về Server Host (${HostIp}:${HostPort})..." -ForegroundColor Yellow
            $obfDir = Join-Path $RootDir "data\obfuscated"
            if ((Test-Path $obfDir) -and ((Get-ChildItem -Path $obfDir -Recurse -Filter "*.ps1" -File -ErrorAction SilentlyContinue).Count -gt 0)) {
                Copy-Item -Path $obfDir -Destination (Join-Path $stageDir "data\obfuscated") -Recurse -Force
            }
            $resItems = Get-ChildItem -Path (Join-Path $RootDir "results") -Include "table*.csv","table*.json","lr_weights.json" -File -ErrorAction SilentlyContinue
            foreach ($ri in $resItems) {
                Copy-Item -Path $ri.FullName -Destination (Join-Path $stageDir ("results\" + $ri.Name)) -Force
            }
        }

        if (Test-Path $outZip) { Remove-Item $outZip -Force -ErrorAction SilentlyContinue }
        Compress-Archive -Path "$stageDir\*" -DestinationPath $outZip -Force
        Remove-Item -Path $stageDir -Recurse -Force -ErrorAction SilentlyContinue
    }

    if ($CheckpointOnly) {
        $uploadUrl = "http://${HostIp}:${HostPort}/upload_checkpoint"
        try {
            Invoke-RestMethod -Uri $uploadUrl -Method Post -InFile $outZip -ContentType "application/zip" -TimeoutSec 60 | Out-Null
            Write-Host "[+] Đã đồng bộ checkpoint nhẹ (features + transactions) về Host (${HostIp}:${HostPort})." -ForegroundColor DarkGreen
            return $true
        } catch {
            Write-Host "[!] Chưa gửi checkpoint về Host ($_). Dữ liệu vẫn an toàn trên VM." -ForegroundColor DarkYellow
            return $false
        }
    }

    $uploadUrl = "http://${HostIp}:${HostPort}/upload"
    try {
        Invoke-RestMethod -Uri $uploadUrl -Method Post -InFile $outZip -ContentType "application/zip" -TimeoutSec 600 | Out-Null
        $ckptZip = Join-Path $RootDir "host_checkpoint.zip"
        if (Test-Path $ckptZip) { Remove-Item -Path $ckptZip -Force -ErrorAction SilentlyContinue }
        Write-Host "[+] ĐÃ ĐẨY THÀNH CÔNG host_artifacts.zip VỀ HOST! Hãy nhấn Enter trên máy Host." -ForegroundColor Green
        return $true
    } catch {
        Write-Host "[!] Chưa gửi qua HTTP được ($_). File vẫn nằm tại: $outZip" -ForegroundColor Yellow
        return $false
    }
}

function Repair-AndAuditVmData {
    param([switch]$Silent)

    $fixedZeroDeob = 0
    $fixedZeroObf = 0
    $trimmedCsvLines = 0
    $fixedCkptLines = 0

    $obfDir = Join-Path $RootDir "data\obfuscated"
    if (Test-Path $obfDir) {
        $allS = Get-ChildItem -Path $obfDir -Recurse -Filter "S*.ps1" -File -ErrorAction SilentlyContinue
        foreach ($f in $allS) {
            if ($f.Length -le 0) {
                Remove-Item $f.FullName -Force -ErrorAction SilentlyContinue
                if ($f.Name -like "*_deob.ps1") { $fixedZeroDeob++ } else { $fixedZeroObf++ }
            }
        }
    }

    # Kiểm tra features.csv xem dòng cuối có bị cắt cụt do sụp giữa chừng không
    $featCsv = Join-Path $RootDir "data\features.csv"
    if ((Test-Path $featCsv) -and ((Get-Item $featCsv).Length -gt 0)) {
        try {
            $lines = [System.IO.File]::ReadAllLines($featCsv)
            if ($lines.Count -ge 2) {
                $expectedCommas = ($lines[0].Split(",")).Count
                $lastCommas = ($lines[$lines.Count - 1].Split(",")).Count
                if ($lastCommas -ne $expectedCommas) {
                    $truncRepo = ($lines[$lines.Count - 1].Split(",")[0]).Trim('"')
                    $validLines = $lines[0..($lines.Count - 2)]
                    [System.IO.File]::WriteAllLines($featCsv, $validLines, [System.Text.UTF8Encoding]::new($false))
                    $trimmedCsvLines++
                    # Chỉ bỏ dòng cuối trong features.csv.done nếu đúng là repo của dòng bị cắt cụt
                    $doneFile = "$featCsv.done"
                    if ($truncRepo -and (Test-Path $doneFile)) {
                        $dLines = [System.IO.File]::ReadAllLines($doneFile)
                        if ($dLines.Count -ge 1) {
                            $lastDoneName = [System.IO.Path]::GetFileName($dLines[$dLines.Count - 1])
                            if ($lastDoneName -eq $truncRepo) {
                                $keepDone = if ($dLines.Count -gt 1) { $dLines[0..($dLines.Count - 2)] } else { @() }
                                [System.IO.File]::WriteAllLines($doneFile, $keepDone, [System.Text.UTF8Encoding]::new($false))
                            }
                        }
                    }
                }
            }
        } catch {}
    }

    # Kiểm tra deob_timings.csv
    $timCsv = Join-Path $RootDir "data\deob_timings.csv"
    if ((Test-Path $timCsv) -and ((Get-Item $timCsv).Length -gt 0)) {
        try {
            $tLines = [System.IO.File]::ReadAllLines($timCsv)
            if ($tLines.Count -ge 2) {
                $expC = ($tLines[0].Split(",")).Count
                $lastC = ($tLines[$tLines.Count - 1].Split(",")).Count
                if ($lastC -ne $expC) {
                    [System.IO.File]::WriteAllLines($timCsv, $tLines[0..($tLines.Count - 2)], [System.Text.UTF8Encoding]::new($false))
                    $trimmedCsvLines++
                }
            }
        } catch {}
    }

    # Kiểm tra telemetry_corpus.deob.ckpt.jsonl loại bỏ dòng JSON cụt (nếu crash khi đang flush)
    $ckptPath = Join-Path $RootDir "data\telemetry_corpus.deob.ckpt.jsonl"
    if ((Test-Path $ckptPath) -and ((Get-Item $ckptPath).Length -gt 0)) {
        try {
            $rawCkpt = [System.IO.File]::ReadAllLines($ckptPath)
            $validCkpt = New-Object 'System.Collections.Generic.List[string]'
            foreach ($cln in $rawCkpt) {
                if ([string]::IsNullOrWhiteSpace($cln)) { continue }
                try {
                    $null = $cln | ConvertFrom-Json
                    $validCkpt.Add($cln)
                } catch {
                    $fixedCkptLines++
                }
            }
            if ($fixedCkptLines -gt 0) {
                [System.IO.File]::WriteAllLines($ckptPath, $validCkpt, [System.Text.UTF8Encoding]::new($false))
            }
        } catch {}
    }

    $deobSandbox = Join-Path $RootDir "data\_deob_sandbox"
    if (Test-Path $deobSandbox) {
        Remove-Item -Path $deobSandbox -Recurse -Force -ErrorAction SilentlyContinue
    }

    $totalFixed = $fixedZeroDeob + $fixedZeroObf + $trimmedCsvLines + $fixedCkptLines
    if (-not $Silent -or $totalFixed -gt 0) {
        Write-Host "`n=== KIỂM TRA TOÀN VẸN DỮ LIỆU TRÊN VM ===" -ForegroundColor Cyan
        if ($totalFixed -eq 0) {
            Write-Host "  [+] Toàn bộ file trên VM đều hợp lệ (không có file 0-byte hoặc dòng ghi dở) — sẵn sàng Resume!" -ForegroundColor Green
        } else {
            Write-Host ("  [!] Đã tự dọn phần lỗi do ngắt đột ngột (giữ nguyên dữ liệu sạch): 0-byte deob={0} | 0-byte obf={1} | dòng CSV cụt={2} | dòng ckpt lỗi={3}" -f $fixedZeroDeob, $fixedZeroObf, $trimmedCsvLines, $fixedCkptLines) -ForegroundColor Yellow
        }
    }
    if (-not $Silent -and -not (Test-Path (Join-Path $RootDir ".git"))) {
        $junkNow = @(Get-VmRootJunkItems)
        if ($junkNow.Count -gt 0) {
            Invoke-VmRootJunkCleanup -DefaultYes | Out-Null
        }
    }
}

function Invoke-VmCliReload {
    Write-Host "`n[*] Đang tự động Reload vm_cli.ps1 phiên bản mới nhất..." -ForegroundColor Cyan
    $psSelf = (Get-Process -Id $PID -ErrorAction SilentlyContinue).Path
    if (-not $psSelf -or -not (Test-Path $psSelf)) {
        $psSelf = Join-Path $env:WINDIR "System32\WindowsPowerShell\v1.0\powershell.exe"
    }
    $relaunchArgs = @(
        "-ExecutionPolicy", "Bypass",
        "-File", $PSCommandPath,
        "-HostIp", $HostIp,
        "-HostPort", $HostPort,
        "-Workers", $Workers,
        "-TimeoutSec", $TimeoutSec,
        "-BatchSize", $BatchSize,
        "-SkipStartupSync"
    )
    if ($Auto) { $relaunchArgs += "-Auto" }
    & $psSelf @relaunchArgs
    exit $LASTEXITCODE
}

function Get-HostCodeUpdates {
    $changed = New-Object 'System.Collections.Generic.List[string]'
    try {
        $manifest = Invoke-RestMethod -Uri "http://${HostIp}:${HostPort}/vm_manifest.json" -Method Get -TimeoutSec 2 -UseBasicParsing -ErrorAction Stop
        if ($null -eq $manifest -or $null -eq $manifest.files) { return @() }
        foreach ($prop in $manifest.files.PSObject.Properties) {
            $rel = [string]$prop.Name
            $meta = $prop.Value
            if ([string]$meta.category -ne "code") { continue }
            $localPath = Join-Path $RootDir ($rel -replace '/', '\')
            $localSha = ""
            if (Test-Path $localPath) {
                try { $localSha = (Get-FileHash -Path $localPath -Algorithm SHA256 -ErrorAction Stop).Hash.ToLowerInvariant() } catch {}
            }
            if (-not $localSha -or $localSha -ne ([string]$meta.sha256).ToLowerInvariant()) {
                $changed.Add($rel)
            }
        }
    } catch {
        return @()
    }
    return @($changed)
}

function Sync-FromHostSmart {
    param(
        [switch]$CodeOnly,
        [switch]$AutoReload,
        [switch]$QuietIfUpToDate
    )

    if (-not $QuietIfUpToDate) {
        Write-Host "`n=== ĐỒNG BỘ THÔNG MINH TỪ HOST (http://${HostIp}:${HostPort}) ===" -ForegroundColor Cyan
    }
    $manifestUrl = "http://${HostIp}:${HostPort}/vm_manifest.json"
    $manifest = $null
    try {
        $timeout = if ($QuietIfUpToDate) { 2 } else { 15 }
        $manifest = Invoke-RestMethod -Uri $manifestUrl -Method Get -TimeoutSec $timeout -UseBasicParsing -ErrorAction Stop
    } catch {
        if (-not $QuietIfUpToDate) {
            Write-Host "[!] Không kết nối được Host ($manifestUrl): $_" -ForegroundColor Red
            Write-Host "    Hãy chạy 'python cli.py serve' trên máy Host trước." -ForegroundColor Yellow
        }
        return
    }
    if ($null -eq $manifest -or $null -eq $manifest.files) {
        if (-not $QuietIfUpToDate) { Write-Host "[!] Manifest từ Host không hợp lệ." -ForegroundColor Red }
        return
    }

    $syncStatePath = Join-Path $RootDir "data\.host_sync_state.json"
    $prevFp = ""
    if (Test-Path $syncStatePath) {
        try { $prevFp = [string]((Get-Content $syncStatePath -Raw | ConvertFrom-Json).split_fingerprint) } catch {}
    }
    $hostFp = [string]$manifest.split_fingerprint
    $ta = Get-TrackADeobStats
    $syncPilot = -not $CodeOnly

    if ($syncPilot -and -not [string]::IsNullOrWhiteSpace($prevFp) -and -not [string]::IsNullOrWhiteSpace($hostFp) -and $prevFp -ne $hostFp -and $ta.total -gt 0) {
        Write-Host "`n[!] Tập split trên Host đã thay đổi so với lần đồng bộ trước!" -ForegroundColor Yellow
        Write-Host "    VM đang có $($ta.done)/$($ta.total) mẫu *_deob.ps1." -ForegroundColor Yellow
        Write-Host "    [1] Chỉ nâng cấp code/scripts & tools, GIỮ NGUYÊN dữ liệu VM hiện tại" -ForegroundColor Green
        Write-Host "    [2] Nâng cấp code/tools + đồng bộ pilot mới từ Host" -ForegroundColor White
        $ans = (Read-Host "Chọn [1/2, mặc định 1]").Trim()
        if ($ans -ne "2") { $syncPilot = $false }
    }

    $matched = @{ code = 0; tools = 0; pilot = 0 }
    $outdated = New-Object 'System.Collections.Generic.List[object]'
    foreach ($prop in $manifest.files.PSObject.Properties) {
        $rel = [string]$prop.Name
        $meta = $prop.Value
        $cat = [string]$meta.category
        if (-not $matched.ContainsKey($cat)) { $matched[$cat] = 0 }
        if ($CodeOnly -and $cat -ne "code") { continue }
        if ($cat -eq "pilot" -and -not $syncPilot) { continue }

        $localPath = Join-Path $RootDir ($rel -replace '/', '\')
        $localSha = ""
        if (Test-Path $localPath) {
            try { $localSha = (Get-FileHash -Path $localPath -Algorithm SHA256 -ErrorAction Stop).Hash.ToLowerInvariant() } catch {}
        }
        if ($localSha -and $localSha -eq ([string]$meta.sha256).ToLowerInvariant()) {
            $matched[$cat]++
        } else {
            $outdated.Add([PSCustomObject]@{ rel = $rel; local = $localPath; cat = $cat; size = [long]$meta.size })
        }
    }

    if ($outdated.Count -eq 0) {
        if (-not $QuietIfUpToDate) {
            Write-Host ("  • Code/Scripts : {0} khớp | 0 cần cập nhật" -f $matched["code"]) -ForegroundColor White
            Write-Host ("  • Tools C#     : {0} khớp | 0 cần cập nhật" -f $matched["tools"]) -ForegroundColor White
            Write-Host ("  • Pilot Data   : {0} khớp | 0 cần cập nhật" -f $matched["pilot"]) -ForegroundColor White
            Write-Host "`n[+] VM đã đồng bộ 100% với Host — không cần tải thêm file nào!" -ForegroundColor Green
        }
        return
    }

    $outCode = ($outdated | Where-Object { $_.cat -eq "code" }).Count
    $outTools = ($outdated | Where-Object { $_.cat -eq "tools" }).Count
    $outPilot = ($outdated | Where-Object { $_.cat -eq "pilot" }).Count
    Write-Host "`n[*] Phát hiện $($outdated.Count) file mới trên Host (Code: $outCode | Tools: $outTools | Pilot: $outPilot) — đang đồng bộ..." -ForegroundColor Cyan

    $cliUpdated = $false
    $dlIdx = 0
    foreach ($item in $outdated) {
        $dlIdx++
        $parent = Split-Path -Parent $item.local
        if (!(Test-Path $parent)) { New-Item -ItemType Directory -Path $parent -Force | Out-Null }
        $encPath = [System.Uri]::EscapeDataString($item.rel)
        $fileUrl = "http://${HostIp}:${HostPort}/vm_sync_file?path=$encPath"
        Write-Host ("  [{0}/{1}] Cập nhật ({2}): {3}" -f $dlIdx, $outdated.Count, $item.cat, $item.rel) -ForegroundColor Cyan
        Invoke-WebRequest -Uri $fileUrl -OutFile $item.local -UseBasicParsing
        if ($item.rel -eq "vm_scripts/vm_cli.ps1") { $cliUpdated = $true }
    }

    if ($syncPilot -and -not [string]::IsNullOrWhiteSpace($hostFp)) {
        $stateObj = @{ split_fingerprint = $hostFp; synced_at = (Get-Date).ToString("yyyy-MM-dd HH:mm:ss") } | ConvertTo-Json
        [System.IO.File]::WriteAllText($syncStatePath, $stateObj, [System.Text.UTF8Encoding]::new($false))
    }
    Write-Host "`n[+] Đã nâng cấp $($outdated.Count) file — toàn bộ dữ liệu đang làm dở được giữ nguyên!" -ForegroundColor Green
    if ($cliUpdated) {
        if ($AutoReload) {
            Invoke-VmCliReload
        } else {
            Write-Host "[!] vm_cli.ps1 vừa được cập nhật bản mới — gõ 'reload' hoặc chạy lại để dùng bản mới nhất." -ForegroundColor Yellow
        }
    }
}

function Invoke-VmBatchPipeline {
    param(
        [string]$SplitChoice = "",
        [switch]$ResumeOnly,
        [switch]$Fresh
    )

    $curSplit = $SplitChoice
    $curResume = [bool]$ResumeOnly
    $curFresh = [bool]$Fresh

    while ($true) {
        Initialize-VmDataLayout
        if (-not $curFresh) {
            Repair-AndAuditVmData -Silent
        }
        $cfg = Get-VmPipelineSettings
        if (-not $curResume -and [string]::IsNullOrWhiteSpace($curSplit)) {
            $curSplit = Select-SplitChoice -DefaultSplit $cfg.last_split
        }
        $deobExe = Resolve-DeobExe

        if (-not $curResume) {
            Invoke-VmObfuscateOnly -SplitChoice $curSplit -Fresh:$curFresh
            if ($script:LastStageInterrupted) {
                $act = Read-VmInterruptAction -StageName "Làm rối S1-S4" -AllowResetDeobOnly:$false
                if ($act -eq "R") { $curResume = $true; $curFresh = $false; continue }
                if ($act -eq "F") { $curResume = $false; $curFresh = $true; continue }
                return
            }
            if (-not $script:LastObfOk) { return }
        } else {
            $resumeSplit = if (-not [string]::IsNullOrWhiteSpace($curSplit)) { $curSplit } else { $cfg.last_split }
            $curSplit = $resumeSplit
            $hasSplitInputs = $false
            $splitsToCheck = if ($resumeSplit -eq "all") { @("train", "val", "test") } else { @($resumeSplit) }
            foreach ($sp in $splitsToCheck) {
                if ((Get-Ps1Count "data\splits\$sp") -gt 0) { $hasSplitInputs = $true; break }
            }
            if (-not $hasSplitInputs -and $resumeSplit -eq "pilot" -and (Get-Ps1Count "data\pilot") -gt 0) {
                $hasSplitInputs = $true
            }
            if ($hasSplitInputs) {
                Invoke-VmObfuscateOnly -SplitChoice $resumeSplit
                if ($script:LastStageInterrupted) {
                    $act = Read-VmInterruptAction -StageName "Làm rối S1-S4" -AllowResetDeobOnly:$false
                    if ($act -eq "R") { $curResume = $true; $curFresh = $false; continue }
                    if ($act -eq "F") { $curResume = $false; $curFresh = $true; continue }
                    return
                }
                if (-not $script:LastObfOk) { return }
            } elseif ((Get-Ps1Count "data\obfuscated") -le 0) {
                Write-Host "[!] Không tìm thấy dữ liệu splits/$resumeSplit hoặc data\obfuscated để Resume." -ForegroundColor Red
                return
            }
        }

        # Trích xuất ngay features.csv (Stage 3 chỉ cần original + S1..S4, có Resume nên không mất nếu sụp giữa chừng)
        $obfBase = Join-Path $RootDir "data\obfuscated"
        $outCsv = Join-Path $RootDir "data\features.csv"
        if ((Test-Path $obfBase) -and ((Get-ChildItem $obfBase -Recurse -Filter "original.ps1" -File -ErrorAction SilentlyContinue).Count -gt 0)) {
            powershell -ExecutionPolicy Bypass -File scripts\extract_features.ps1 -ObfDir $obfBase -Exe $deobExe -OutCsv $outCsv -Resume
        }

        $batchNo = 0
        $interruptedDeob = $false
        $interruptedTrackName = "Giải rối Track A"
        while ($true) {
            $ta = Get-TrackADeobStats
            if ($ta.remaining -le 0) { break }
            $prevRemaining = $ta.remaining
            $batchNo++
            Write-Host ("`n=== [LÔ TRACK A #{0}] Còn {1}/{2} mẫu S*.ps1 — chạy {3} mẫu/lô ({4} workers) ===" -f $batchNo, $ta.remaining, $ta.total, $cfg.batch_size, $cfg.workers) -ForegroundColor Cyan
            Invoke-VmInterruptible {
                powershell -ExecutionPolicy Bypass -File vm_scripts\deob_batch.ps1 `
                    -DeobExe $deobExe `
                    -TargetDir $obfBase `
                    -TimeoutSec $cfg.timeout_sec `
                    -Workers $cfg.workers `
                    -MaxSamples $cfg.batch_size
                $script:LastChildRc = $LASTEXITCODE
            }

            $outTx = Join-Path $RootDir "data\transactions.json"
            powershell -ExecutionPolicy Bypass -File scripts\extract_transactions.ps1 -DataDir (Join-Path $RootDir "data") -OutJson $outTx
            if ($cfg.auto_push_checkpoint) {
                Push-ArtifactsToHost -CheckpointOnly -ProgressNote ("Track A Batch #$batchNo") | Out-Null
            }
            if ($script:LastChildRc -eq 130) {
                $interruptedDeob = $true
                $interruptedTrackName = "Giải rối Track A"
                break
            }
            if ($script:LastChildRc -ne 0) {
                Write-Host ("[!] Lô Track A #{0} dừng với mã lỗi {1} — tạm dừng để tránh lặp vô tận." -f $batchNo, $script:LastChildRc) -ForegroundColor Red
                return
            }
            $afterTa = Get-TrackADeobStats
            if ($afterTa.remaining -ge $prevRemaining) {
                Write-Host ("[+] Track A không còn mẫu mới khả dụng (còn {0} mẫu bỏ qua/không tạo được output) — chuyển sang bước tiếp theo." -f $afterTa.remaining) -ForegroundColor Yellow
                break
            }
        }

        if ($interruptedDeob) {
            $act = Read-VmInterruptAction -StageName $interruptedTrackName -AllowResetDeobOnly:$true
            if ($act -eq "R") { $curResume = $true; $curFresh = $false; continue }
            if ($act -eq "D") { Clear-VmDeobOnly; $curResume = $true; $curFresh = $false; continue }
            if ($act -eq "F") { $curResume = $false; $curFresh = $true; continue }
            return
        }

        $telPath = Join-Path $RootDir "data\telemetry_corpus.jsonl"
        if (Test-Path $telPath) {
            $tbBatchNo = 0
            while ($true) {
                $tb = Get-TrackBDeobStats
                if ($tb.remaining -le 0) { break }
                $tbBatchNo++
                Write-Host ("`n=== [LÔ TRACK B #{0}] Còn {1}/{2} bản ghi — chạy {3} mẫu/lô ({4} workers) ===" -f $tbBatchNo, $tb.remaining, $tb.total, $cfg.batch_size, $cfg.workers) -ForegroundColor Magenta
                Invoke-VmInterruptible {
                    powershell -ExecutionPolicy Bypass -File vm_scripts\deob_telemetry.ps1 `
                        -DeobExe $deobExe `
                        -TelemetryJsonl $telPath `
                        -TimeoutSec $cfg.timeout_sec `
                        -Workers $cfg.workers `
                        -MaxSamples $cfg.batch_size
                    $script:LastChildRc = $LASTEXITCODE
                }

                $outTx = Join-Path $RootDir "data\transactions.json"
                powershell -ExecutionPolicy Bypass -File scripts\extract_transactions.ps1 -DataDir (Join-Path $RootDir "data") -OutJson $outTx
                if ($cfg.auto_push_checkpoint) {
                    Push-ArtifactsToHost -CheckpointOnly -ProgressNote ("Track B Batch #$tbBatchNo") | Out-Null
                }
                if ($script:LastChildRc -eq 130) {
                    $interruptedDeob = $true
                    $interruptedTrackName = "Giải rối Track B"
                    break
                }
                if ($script:LastChildRc -ne 0) {
                    Write-Host ("[!] Lô Track B #{0} dừng với mã lỗi {1} — tạm dừng để tránh lặp vô tận." -f $tbBatchNo, $script:LastChildRc) -ForegroundColor Red
                    return
                }
            }
        }

        if ($interruptedDeob) {
            $act = Read-VmInterruptAction -StageName $interruptedTrackName -AllowResetDeobOnly:$true
            if ($act -eq "R") { $curResume = $true; $curFresh = $false; continue }
            if ($act -eq "D") { Clear-VmDeobOnly; $curResume = $true; $curFresh = $false; continue }
            if ($act -eq "F") { $curResume = $false; $curFresh = $true; continue }
            return
        }

        # Chốt transactions.json lần cuối và đẩy full host_artifacts.zip
        $outTx = Join-Path $RootDir "data\transactions.json"
        powershell -ExecutionPolicy Bypass -File scripts\extract_transactions.ps1 -DataDir (Join-Path $RootDir "data") -OutJson $outTx
        Push-ArtifactsToHost | Out-Null
        break
    }
}

function Edit-VmPipelineSettings {
    $cfg = Get-VmPipelineSettings
    Write-Host "`n=== CẤU HÌNH CHẠY SONG SONG & LÔ TRÊN VMWARE ===" -ForegroundColor Cyan
    Write-Host "  1. Số luồng giải rối (Workers)      : $($cfg.workers)"
    Write-Host "  2. Timeout mỗi mẫu (giây)           : $($cfg.timeout_sec)s"
    Write-Host "  3. Kích thước mỗi lô (BatchSize)    : $($cfg.batch_size) mẫu S*.ps1/lô"
    Write-Host "  4. Tự đẩy checkpoint về Host mỗi lô : $(if ($cfg.auto_push_checkpoint) { 'BẬT' } else { 'TẮT' })"

    $wIn = (Read-Host "`nNhập số Workers mới (khuyên dùng 2-4, Enter giữ $($cfg.workers))").Trim()
    if ($wIn -match '^\d+$' -and [int]$wIn -ge 1) { $cfg.workers = [int]$wIn }

    $tIn = (Read-Host "Nhập TimeoutSec mới (Enter giữ $($cfg.timeout_sec))").Trim()
    if ($tIn -match '^\d+$' -and [int]$tIn -ge 3) { $cfg.timeout_sec = [int]$tIn }

    $bIn = (Read-Host "Nhập BatchSize mới (Enter giữ $($cfg.batch_size))").Trim()
    if ($bIn -match '^\d+$' -and [int]$bIn -ge 10) { $cfg.batch_size = [int]$bIn }

    $pIn = (Read-Host "Tự động đẩy checkpoint nhẹ (features + transactions) về Host sau mỗi lô? [Y/n, Enter giữ nguyên]").Trim().ToLower()
    if ($pIn -eq "y" -or $pIn -eq "yes") { $cfg.auto_push_checkpoint = $true }
    elseif ($pIn -eq "n" -or $pIn -eq "no") { $cfg.auto_push_checkpoint = $false }

    Save-VmPipelineSettings $cfg
    Write-Host "[+] Đã lưu cấu hình!" -ForegroundColor Green
}

if ($Auto) {
    Initialize-VmDataLayout
    Invoke-VmBatchPipeline -SplitChoice "pilot"
    exit 0
}

$firstBootCheck = $true
while ($true) {
    if ($firstBootCheck -and -not $SkipStartupSync) {
        Initialize-VmDataLayout
        Sync-FromHostSmart -CodeOnly -AutoReload -QuietIfUpToDate
    }
    Show-VmBanner
    if ($firstBootCheck) {
        Test-VmEnvironment -OfferInstall -QuietIfOk
        if (-not (Test-Path (Join-Path $RootDir ".git"))) {
            $bootJunk = @(Get-VmRootJunkItems)
            if ($bootJunk.Count -gt 0) {
                Invoke-VmRootJunkCleanup -DefaultYes | Out-Null
            }
        }
        $firstBootCheck = $false
    }
    $hostDiff = Get-HostCodeUpdates
    if ($hostDiff.Count -gt 0) {
        $preview = ($hostDiff | Select-Object -First 3) -join ", "
        Write-Host ("  [!] PHÁT HIỆN CODE MỚI TRÊN HOST ({0} file: {1}) — gõ [U] hoặc 'reload' để đồng bộ & tự Reload!" -f $hostDiff.Count, $preview) -ForegroundColor Yellow
    }
    Write-Host "  [1] Thu thập dữ liệu (Track A CCS '19 .ps1 / Track B Online Atomic + CI/CD)" -ForegroundColor White
    Write-Host "  [2] Làm sạch & Chia tập Track A (Group Split) + Tạo Track B Telemetry (JSONL)" -ForegroundColor White
    Write-Host "  [3] Làm rối S1-S4 & Giải rối C# đa luồng (Có Resume — giữ dữ liệu cũ)" -ForegroundColor White
    Write-Host "  [4] Trích xuất AST -> features.csv & transactions.json (Có Resume)" -ForegroundColor White
    Write-Host "  [5] Đóng gói & Đẩy về Host (hỗ trợ gửi cả phần đã xong nếu chạy dở)" -ForegroundColor Green
    Write-Host "  [B] Chạy theo LÔ an toàn (Đa luồng -> Extract -> Checkpoint Host mỗi lô)" -ForegroundColor Yellow
    Write-Host "  [R] Resume nhanh phần còn dang dở (tự kiểm tra file lỗi & chạy tiếp)" -ForegroundColor Cyan
    Write-Host "  [U] Kiểm tra & Đồng bộ thông minh từ Host (chỉ tải file mới/thiếu, giữ data)" -ForegroundColor Cyan
    Write-Host "  [V] Kiểm tra toàn vẹn & Dọn file 0-byte/cụt (giữ nguyên dữ liệu sạch)" -ForegroundColor White
    Write-Host "  [P] Đẩy nhanh Checkpoint nhẹ (chỉ features.csv + transactions.json) về Host" -ForegroundColor Green
    Write-Host "  [S] Cấu hình Workers (luồng), Timeout, BatchSize & Auto-Push" -ForegroundColor Magenta
    Write-Host "  [D] Xóa / Reset dữ liệu theo Stage (Raw / Clean / Splits / Stage 2 / Track B)" -ForegroundColor Red
    Write-Host "  [K] Dọn rác Windows & Cache an toàn (Temp, Update, pip, __pycache__ — không mất kết quả)" -ForegroundColor Green
    Write-Host "  [F] Dọn sạch & Chạy lại từ đầu (Fresh Rebuild obfuscated + checkpoints)" -ForegroundColor Red
    Write-Host "  [6] Xem trạng thái & tiến độ chi tiết trên VM (C:\Light-Weight\data)" -ForegroundColor Cyan
    Write-Host "  [C] Kiểm tra môi trường, Defender & tự động cài gói Python còn thiếu" -ForegroundColor Magenta
    Write-Host "  [A] Chạy tự động Pilot theo lô (B -> Push Host)" -ForegroundColor Yellow
    Write-Host "  [0] Thoát" -ForegroundColor DarkGray
    Write-Host "------------------------------------------------------------------------" -ForegroundColor DarkGray

    $rawChoice = Read-Host "vm-cli >"
    if ($null -eq $rawChoice) { break }
    $choice = $rawChoice.Trim().ToUpper()
    switch ($choice) {
        "1" { Invoke-VmCollect; Read-Host "`nNhấn Enter để tiếp tục" | Out-Null }
        "2" { Invoke-VmCleanAndSplit; Show-VmDataSummary; Read-Host "`nNhấn Enter để tiếp tục" | Out-Null }
        "3" { Invoke-VmObfAndDeob; Show-VmDataSummary; Read-Host "`nNhấn Enter để tiếp tục" | Out-Null }
        "4" { Invoke-VmExtractFeatures; Show-VmDataSummary; Read-Host "`nNhấn Enter để tiếp tục" | Out-Null }
        "5" { Push-ArtifactsToHost; Read-Host "`nNhấn Enter để tiếp tục" | Out-Null }
        "B" { Initialize-VmDataLayout; Invoke-VmBatchPipeline; Show-VmDataSummary; Read-Host "`nNhấn Enter để tiếp tục" | Out-Null }
        "R" { Initialize-VmDataLayout; Invoke-VmBatchPipeline -ResumeOnly; Show-VmDataSummary; Read-Host "`nNhấn Enter để tiếp tục" | Out-Null }
        "U" { Initialize-VmDataLayout; Sync-FromHostSmart -AutoReload; Show-VmDataSummary; Read-Host "`nNhấn Enter để tiếp tục" | Out-Null }
        "RELOAD" { Initialize-VmDataLayout; Sync-FromHostSmart -AutoReload; Show-VmDataSummary; Read-Host "`nNhấn Enter để tiếp tục" | Out-Null }
        "V" { Initialize-VmDataLayout; Repair-AndAuditVmData; Show-VmDataSummary; Read-Host "`nNhấn Enter để tiếp tục" | Out-Null }
        "P" { Invoke-VmExtractFeatures; Push-ArtifactsToHost -CheckpointOnly -ProgressNote "Manual checkpoint"; Read-Host "`nNhấn Enter để tiếp tục" | Out-Null }
        "S" { Edit-VmPipelineSettings; Read-Host "`nNhấn Enter để tiếp tục" | Out-Null }
        "D" { Invoke-VmStageCleanup; Show-VmDataSummary; Read-Host "`nNhấn Enter để tiếp tục" | Out-Null }
        "K" { Invoke-VmSafeDiskCleanup; Show-VmDataSummary; Read-Host "`nNhấn Enter để tiếp tục" | Out-Null }
        "F" {
            $confirm = (Read-Host "Xác nhận XÓA toàn bộ data\obfuscated, features.csv và checkpoints cũ để chạy lại từ đầu? [y/N]").Trim().ToLower()
            if ($confirm -eq "y" -or $confirm -eq "yes") {
                Initialize-VmDataLayout
                Invoke-VmBatchPipeline -Fresh
                Show-VmDataSummary
            }
            Read-Host "`nNhấn Enter để tiếp tục" | Out-Null
        }
        "6" { Show-VmDataSummary; Read-Host "`nNhấn Enter để tiếp tục" | Out-Null }
        "C" { Test-VmEnvironment -OfferInstall; Read-Host "`nNhấn Enter để tiếp tục" | Out-Null }
        "A" {
            Initialize-VmDataLayout
            Invoke-VmBatchPipeline -SplitChoice "pilot"
            Read-Host "`nNhấn Enter để tiếp tục" | Out-Null
        }
        "0" { break }
        default { Write-Host "[!] Lựa chọn không hợp lệ." -ForegroundColor Red; Start-Sleep -Seconds 1 }
    }
    if ($choice -eq "0") { break }
}
