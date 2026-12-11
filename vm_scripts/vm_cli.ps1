# =====================================================================
# LIGHT-WEIGHT VMWARE CLI (Windows PowerShell 5.1 Compatible)
# Giao diện tương tác chạy trong VM Win10-Lab (Li et al., CCS '19)
# =====================================================================
param(
    [string]$HostIp = "192.168.200.1",
    [int]$HostPort = 8080,
    [switch]$Auto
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

function Show-VmBanner {
    Clear-Host
    Write-Host "=================================================================" -ForegroundColor Cyan
    Write-Host "   LIGHT-WEIGHT VMWARE LAB CLI (PowerShell $($PSVersionTable.PSVersion.Major).$($PSVersionTable.PSVersion.Minor))   " -ForegroundColor Cyan
    Write-Host "   Host Server: http://${HostIp}:${HostPort}  |  Thư mục: $RootDir" -ForegroundColor DarkGray
    Write-Host "=================================================================" -ForegroundColor Cyan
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

    $deobExe = Join-Path $RootDir "tools\deobfuscator\PowershellDeobfuscation.exe"
    if (-not (Test-Path $deobExe)) { $deobExe = Join-Path $RootDir "tools\PowershellDeobfuscation.exe" }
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
    Write-Host "`n=== TRẠNG THÁI DỮ LIỆU TRÊN VMWARE ($RootDir\data) ===" -ForegroundColor Cyan
    Write-Host ("  • Dữ liệu thô : benign_raw = {0} | malicious_raw = {1}" -f (Get-Ps1Count "data\benign_raw"), (Get-Ps1Count "data\malicious_raw")) -ForegroundColor White
    Write-Host ("  • Track A Sạch: benign = {0} | malicious = {1}" -f (Get-Ps1Count "data\benign"), (Get-Ps1Count "data\malicious")) -ForegroundColor Green
    Write-Host ("  • Tập chia    : train = {0} | val = {1} | test = {2} | pilot = {3}" -f (Get-Ps1Count "data\splits\train"), (Get-Ps1Count "data\splits\val"), (Get-Ps1Count "data\splits\test"), (Get-Ps1Count "data\splits\pilot")) -ForegroundColor Yellow
    $featStatus = if (Test-Path (Join-Path $RootDir "data\features.csv")) { "ĐÃ CÓ (data\features.csv)" } else { "Chưa có" }
    $telStatus = if (Test-Path (Join-Path $RootDir "data\telemetry_corpus.jsonl")) { "ĐÃ CÓ (Track B JSONL)" } else { "Chưa có" }
    Write-Host ("  • Làm rối/Feat: obfuscated = {0} files | features.csv = {1} | Track B = {2}" -f (Get-Ps1Count "data\obfuscated"), $featStatus, $telStatus) -ForegroundColor Magenta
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

function Invoke-VmObfAndDeob {
    param([string]$SplitChoice = "")
    if ([string]::IsNullOrWhiteSpace($SplitChoice)) {
        Write-Host "`nChọn tập dữ liệu để làm rối & giải rối:" -ForegroundColor Yellow
        Write-Host "  1. pilot (Test nhanh cân bằng 1:1 theo Train/Val/Test)"
        Write-Host "  2. train (Chỉ tập huấn luyện)"
        Write-Host "  3. all   (Đầy đủ train + val + test — khuyến nghị cho đánh giá cuối)"
        $sc = (Read-Host "Chọn [1/2/3, mặc định 3]").Trim()
        $SplitChoice = if ($sc -eq "1") { "pilot" } elseif ($sc -eq "2") { "train" } else { "all" }
    }

    Write-Host "`n>>> Đang chạy làm rối S1-S4 và giải rối AST bằng C# cho tập [$SplitChoice]..." -ForegroundColor Yellow
    $obfBase = Join-Path $RootDir "data\obfuscated"
    $legacyPilot = Join-Path $RootDir "data\pilot"

    $splitsToProcess = if ($SplitChoice -eq "all") { @("train", "val", "test") } else { @($SplitChoice) }
    if (Test-Path $obfBase) {
        Remove-Item -Path $obfBase -Recurse -Force -ErrorAction SilentlyContinue
    }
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
                        Write-Host "  [*] Xử lý Track A ($sp/$cat): $($flatFiles.Count) scripts" -ForegroundColor Cyan
                        powershell -ExecutionPolicy Bypass -File vm_scripts\obfuscate.ps1 -InputDir $catDir -OutputDir $outDir
                        $processedAny = $true
                    } else {
                        foreach ($gran in @("full_scripts", "execution_oneliners")) {
                            $inDir = Join-Path $catDir $gran
                            $outDir = Join-Path $obfBase "$cat\$gran"
                            if ((Test-Path $inDir) -and ((Get-ChildItem $inDir -Filter "*.ps1" -ErrorAction SilentlyContinue).Count -gt 0)) {
                                Write-Host "  [*] Xử lý ($sp/$cat/$gran)" -ForegroundColor Cyan
                                powershell -ExecutionPolicy Bypass -File vm_scripts\obfuscate.ps1 -InputDir $inDir -OutputDir $outDir
                                $processedAny = $true
                            }
                        }
                    }
                }
            }
        }
    }
    if (-not $processedAny) {
        if ($SplitChoice -eq "pilot" -and (Test-Path $legacyPilot)) {
            powershell -ExecutionPolicy Bypass -File vm_scripts\obfuscate.ps1 -InputDir $legacyPilot -OutputDir $obfBase
        } else {
            Write-Host "[!] Không tìm thấy dữ liệu tại data\splits\$SplitChoice" -ForegroundColor Red
            return
        }
    }

    $deobExe = Join-Path $RootDir "tools\deobfuscator\PowershellDeobfuscation.exe"
    if (-not (Test-Path $deobExe)) { $deobExe = Join-Path $RootDir "tools\PowershellDeobfuscation.exe" }
    powershell -ExecutionPolicy Bypass -File vm_scripts\deob_batch.ps1 -DeobExe $deobExe -TargetDir (Join-Path $RootDir "data\obfuscated")
    if (Test-Path (Join-Path $RootDir "data\telemetry_corpus.jsonl")) {
        powershell -ExecutionPolicy Bypass -File vm_scripts\deob_telemetry.ps1 -DeobExe $deobExe -TelemetryJsonl (Join-Path $RootDir "data\telemetry_corpus.jsonl")
    }
}

function Invoke-VmExtractFeatures {
    Write-Host "`n>>> Đang trích xuất đặc trưng AST -> data\features.csv & data\transactions.json..." -ForegroundColor Yellow
    $obfBase = Join-Path $RootDir "data\obfuscated"
    $exePath = Join-Path $RootDir "tools\deobfuscator\PowershellDeobfuscation.exe"
    if (-not (Test-Path $exePath)) { $exePath = Join-Path $RootDir "tools\PowershellDeobfuscation.exe" }
    $outCsv = Join-Path $RootDir "data\features.csv"
    if ((Test-Path $obfBase) -and ((Get-ChildItem $obfBase -Recurse -Filter "original.ps1" -File -ErrorAction SilentlyContinue).Count -gt 0)) {
        powershell -ExecutionPolicy Bypass -File scripts\extract_features.ps1 -ObfDir $obfBase -Exe $exePath -OutCsv $outCsv
    }
    $outTx = Join-Path $RootDir "data\transactions.json"
    powershell -ExecutionPolicy Bypass -File scripts\extract_transactions.ps1 -DataDir (Join-Path $RootDir "data") -OutJson $outTx
}

function Push-ArtifactsToHost {
    Write-Host "`n>>> Đang đóng gói các file sạch + cặp AST (chỉ nén ZIP, không bung mã độc ra đĩa Host) & đẩy về Server Host (${HostIp}:${HostPort})..." -ForegroundColor Yellow
    $stageDir = Join-Path $RootDir "_host_stage"
    if (Test-Path $stageDir) { Remove-Item -Path $stageDir -Recurse -Force -ErrorAction SilentlyContinue }
    New-Item -ItemType Directory -Path (Join-Path $stageDir "data") -Force | Out-Null
    New-Item -ItemType Directory -Path (Join-Path $stageDir "results") -Force | Out-Null

    # Chỉ đẩy dữ liệu sạch & các cặp S1-S4 nén trong ZIP (KHÔNG đẩy telemetry_corpus.jsonl, benign_raw/malicious_raw hay splits thô về Host)
    $cleanItems = Get-ChildItem -Path (Join-Path $RootDir "data") -Recurse -Include "features.csv","DATA_CARD.md","TELEMETRY_CARD.md","SPLIT_SUMMARY.md","split_ratios.json","manifest_*.jsonl","transactions.json","deob_timings.csv","deob_telemetry_timings.csv" -File -ErrorAction SilentlyContinue | Sort-Object LastWriteTime
    foreach ($ci in $cleanItems) {
        Copy-Item -Path $ci.FullName -Destination (Join-Path $stageDir ("data\" + $ci.Name)) -Force
    }
    $obfDir = Join-Path $RootDir "data\obfuscated"
    if ((Test-Path $obfDir) -and ((Get-ChildItem -Path $obfDir -Recurse -Filter "*.ps1" -File -ErrorAction SilentlyContinue).Count -gt 0)) {
        Copy-Item -Path $obfDir -Destination (Join-Path $stageDir "data\obfuscated") -Recurse -Force
    }
    $resItems = Get-ChildItem -Path (Join-Path $RootDir "results") -Include "table*.csv","table*.json","lr_weights.json" -File -ErrorAction SilentlyContinue
    foreach ($ri in $resItems) {
        Copy-Item -Path $ri.FullName -Destination (Join-Path $stageDir ("results\" + $ri.Name)) -Force
    }

    $outZip = Join-Path $RootDir "host_artifacts.zip"
    if (Test-Path $outZip) { Remove-Item $outZip -Force -ErrorAction SilentlyContinue }
    Compress-Archive -Path "$stageDir\*" -DestinationPath $outZip -Force
    Remove-Item -Path $stageDir -Recurse -Force -ErrorAction SilentlyContinue

    $uploadUrl = "http://${HostIp}:${HostPort}/upload"
    try {
        Invoke-RestMethod -Uri $uploadUrl -Method Post -InFile $outZip -ContentType "application/zip" | Out-Null
        Write-Host "[+] ĐÃ ĐẨY THÀNH CÔNG host_artifacts.zip VỀ HOST! Hãy nhấn Enter trên máy Host." -ForegroundColor Green
    } catch {
        Write-Host "[!] Chưa gửi qua HTTP được ($_). File vẫn nằm tại: $outZip" -ForegroundColor Yellow
    }
}

if ($Auto) {
    Initialize-VmDataLayout
    Invoke-VmObfAndDeob -SplitChoice "pilot"
    Invoke-VmExtractFeatures
    Push-ArtifactsToHost
    exit 0
}

$firstBootCheck = $true
while ($true) {
    Show-VmBanner
    if ($firstBootCheck) {
        Test-VmEnvironment -OfferInstall -QuietIfOk
        $firstBootCheck = $false
    }
    Write-Host "  [1] Thu thập dữ liệu (Track A CCS '19 .ps1 / Track B Online Atomic + CI/CD)" -ForegroundColor White
    Write-Host "  [2] Làm sạch & Chia tập Track A (Group Split) + Tạo Track B Telemetry (JSONL)" -ForegroundColor White
    Write-Host "  [3] Làm rối S1-S4 (Track A) & Giải rối C# (Track A + Track B --stdin)" -ForegroundColor White
    Write-Host "  [4] Trích xuất AST -> features.csv & transactions.json (Track A + B)" -ForegroundColor White
    Write-Host "  [5] Đóng gói file sạch (không gửi mã độc thô) & Đẩy về Host" -ForegroundColor Green
    Write-Host "  [6] Xem trạng thái & đường dẫn data trên VM (C:\Light-Weight\data)" -ForegroundColor Cyan
    Write-Host "  [C] Kiểm tra môi trường, Defender & tự động cài gói Python còn thiếu" -ForegroundColor Magenta
    Write-Host "  [A] Chạy tự động bước [3 -> 4 -> 5]" -ForegroundColor Yellow
    Write-Host "  [0] Thoát" -ForegroundColor DarkGray
    Write-Host "-----------------------------------------------------------------" -ForegroundColor DarkGray

    $choice = (Read-Host "vm-cli >").Trim().ToUpper()
    switch ($choice) {
        "1" { Invoke-VmCollect; Read-Host "`nNhấn Enter để tiếp tục" | Out-Null }
        "2" { Invoke-VmCleanAndSplit; Show-VmDataSummary; Read-Host "`nNhấn Enter để tiếp tục" | Out-Null }
        "3" { Invoke-VmObfAndDeob; Show-VmDataSummary; Read-Host "`nNhấn Enter để tiếp tục" | Out-Null }
        "4" { Invoke-VmExtractFeatures; Show-VmDataSummary; Read-Host "`nNhấn Enter để tiếp tục" | Out-Null }
        "5" { Push-ArtifactsToHost; Read-Host "`nNhấn Enter để tiếp tục" | Out-Null }
        "6" { Show-VmDataSummary; Read-Host "`nNhấn Enter để tiếp tục" | Out-Null }
        "C" { Test-VmEnvironment -OfferInstall; Read-Host "`nNhấn Enter để tiếp tục" | Out-Null }
        "A" {
            Initialize-VmDataLayout
            Invoke-VmObfAndDeob -SplitChoice "pilot"
            Invoke-VmExtractFeatures
            Push-ArtifactsToHost
            Read-Host "`nNhấn Enter để tiếp tục" | Out-Null
        }
        "0" { break }
        default { Write-Host "[!] Lựa chọn không hợp lệ." -ForegroundColor Red; Start-Sleep -Seconds 1 }
    }
    if ($choice -eq "0") { break }
}
