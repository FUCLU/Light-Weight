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

function Initialize-2x2Layout {
    $dirs = @(
        "data\benign_raw",
        "data\malicious_raw",
        "data\benign\full_scripts",
        "data\benign\execution_oneliners",
        "data\malicious\full_scripts",
        "data\malicious\execution_oneliners",
        "data\obfuscated\benign\full_scripts",
        "data\obfuscated\benign\execution_oneliners",
        "data\obfuscated\malicious\full_scripts",
        "data\obfuscated\malicious\execution_oneliners",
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
    Write-Host ("  • 2x2 Sạch    : benign/full = {0} | benign/oneliner = {1}" -f (Get-Ps1Count "data\benign\full_scripts"), (Get-Ps1Count "data\benign\execution_oneliners")) -ForegroundColor Green
    Write-Host ("                  malicious/full = {0} | malicious/oneliner = {1}" -f (Get-Ps1Count "data\malicious\full_scripts"), (Get-Ps1Count "data\malicious\execution_oneliners")) -ForegroundColor Red
    Write-Host ("  • Tập chia    : train = {0} | val = {1} | test = {2} | pilot = {3}" -f (Get-Ps1Count "data\splits\train"), (Get-Ps1Count "data\splits\val"), (Get-Ps1Count "data\splits\test"), (Get-Ps1Count "data\splits\pilot")) -ForegroundColor Yellow
    $featStatus = if (Test-Path (Join-Path $RootDir "data\features.csv")) { "ĐÃ CÓ (data\features.csv)" } else { "Chưa có" }
    $telStatus = if (Test-Path (Join-Path $RootDir "data\telemetry_corpus.jsonl")) { "ĐÃ CÓ (Track B JSONL)" } else { "Chưa có" }
    Write-Host ("  • Làm rối/Feat: obfuscated = {0} files | features.csv = {1} | Track B = {2}" -f (Get-Ps1Count "data\obfuscated"), $featStatus, $telStatus) -ForegroundColor Magenta
}

function Invoke-VmCollect {
    Initialize-2x2Layout
    Write-Host "`n--- THU THẬP DỮ LIỆU TRONG VM (AN TOÀN, KHÔNG BỊ DEFENDER HOST CHẶN) ---" -ForegroundColor Yellow
    Write-Host "  1. Cào Benign từ GitHub (collect_benign.py -> data\benign_raw\)"
    Write-Host "  2. Cào Malicious từ nguồn CCS '19 + Atomic YAML (collect_malicious.py -> data\malicious_raw\)"
    Write-Host "  3. Cào CẢ HAI (Benign + Malicious)"
    Write-Host "  4. Cào Track B Online (Atomic Red Team YAML + CI/CD Benign -> telemetry_corpus.jsonl)"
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
    Initialize-2x2Layout
    Write-Host "`n>>> Đang chạy làm sạch & phân loại 2x2 (clean_benign.py)..." -ForegroundColor Yellow
    python scripts\clean_benign.py --data-dir data
    if ($LASTEXITCODE -eq 0 -and (Test-Path "data\manifest_clean.jsonl")) {
        Write-Host "`n>>> Đang chia tập Train/Val/Test/Pilot cân bằng 1:1 (split_dataset.py)..." -ForegroundColor Yellow
        python scripts\split_dataset.py --data-dir data --splits-dir data\splits --balance-ratio 1.0 --max-per-repo 80 --archive-malicious
        Write-Host "`n>>> Đang xây Track B Fileless Telemetry (data\telemetry_corpus.jsonl)..." -ForegroundColor Magenta
        python scripts\collect_telemetry.py --data-dir data --out data\telemetry_corpus.jsonl
    }
}

function Invoke-VmObfAndDeob {
    param([string]$SplitChoice = "")
    if ([string]::IsNullOrWhiteSpace($SplitChoice)) {
        Write-Host "`nChọn tập dữ liệu để làm rối & giải rối:" -ForegroundColor Yellow
        Write-Host "  1. pilot (Test nhanh, cân bằng 2x2)"
        Write-Host "  2. train (Chỉ tập huấn luyện)"
        Write-Host "  3. all   (Đầy đủ train + val + test — khuyến nghị cho đánh giá cuối)"
        $sc = (Read-Host "Chọn [1/2/3, mặc định 3]").Trim()
        $SplitChoice = if ($sc -eq "1") { "pilot" } elseif ($sc -eq "2") { "train" } else { "all" }
    }

    Write-Host "`n>>> Đang chạy làm rối S1-S4 và giải rối AST bằng C# cho tập [$SplitChoice]..." -ForegroundColor Yellow
    $obfBase = Join-Path $RootDir "data\obfuscated"
    $legacyPilot = Join-Path $RootDir "data\pilot"

    if ($SplitChoice -eq "all") {
        if (Test-Path $obfBase) { Remove-Item -Path $obfBase -Recurse -Force -ErrorAction SilentlyContinue }
        foreach ($sp in @("train", "val", "test")) {
            $splitRoot = Join-Path $RootDir "data\splits\$sp"
            if (Test-Path $splitRoot) {
                foreach ($cat in @("benign", "malicious")) {
                    foreach ($gran in @("full_scripts", "execution_oneliners")) {
                        $inDir = Join-Path $splitRoot "$cat\$gran"
                        $outDir = Join-Path $obfBase "$cat\$gran"
                        if ((Test-Path $inDir) -and ((Get-ChildItem $inDir -Filter "*.ps1" -ErrorAction SilentlyContinue).Count -gt 0)) {
                            Write-Host "  [*] Xử lý ô 2x2: $sp/$cat/$gran" -ForegroundColor Cyan
                            powershell -ExecutionPolicy Bypass -File vm_scripts\obfuscate.ps1 -InputDir $inDir -OutputDir $outDir
                        }
                    }
                }
            }
        }
    } else {
        $splitRoot = Join-Path $RootDir "data\splits\$SplitChoice"
        if (Test-Path $splitRoot) {
            foreach ($cat in @("benign", "malicious")) {
                foreach ($gran in @("full_scripts", "execution_oneliners")) {
                    $inDir = Join-Path $splitRoot "$cat\$gran"
                    $outDir = Join-Path $obfBase "$cat\$gran"
                    if ((Test-Path $inDir) -and ((Get-ChildItem $inDir -Filter "*.ps1" -ErrorAction SilentlyContinue).Count -gt 0)) {
                        Write-Host "  [*] Xử lý ô 2x2: $SplitChoice/$cat/$gran" -ForegroundColor Cyan
                        powershell -ExecutionPolicy Bypass -File vm_scripts\obfuscate.ps1 -InputDir $inDir -OutputDir $outDir
                    }
                }
            }
        } elseif ($SplitChoice -eq "pilot" -and (Test-Path $legacyPilot)) {
            powershell -ExecutionPolicy Bypass -File vm_scripts\obfuscate.ps1 -InputDir $legacyPilot -OutputDir $obfBase
        } else {
            Write-Host "[!] Không tìm thấy dữ liệu tại $splitRoot" -ForegroundColor Red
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
    Write-Host "`n>>> Đang đóng gói các file sạch & đẩy về Server Host (${HostIp}:${HostPort})..." -ForegroundColor Yellow
    $stageDir = Join-Path $RootDir "_host_stage"
    if (Test-Path $stageDir) { Remove-Item -Path $stageDir -Recurse -Force -ErrorAction SilentlyContinue }
    New-Item -ItemType Directory -Path (Join-Path $stageDir "data") -Force | Out-Null
    New-Item -ItemType Directory -Path (Join-Path $stageDir "results") -Force | Out-Null

    # Chỉ đẩy dữ liệu sạch (KHÔNG đẩy telemetry_corpus.jsonl hay mã độc thô về Host để tránh Defender chặn)
    $cleanItems = Get-ChildItem -Path (Join-Path $RootDir "data") -Recurse -Include "features.csv","DATA_CARD.md","TELEMETRY_CARD.md","SPLIT_SUMMARY.md","manifest_*.jsonl","transactions.json","deob_timings.csv","deob_telemetry_timings.csv" -File -ErrorAction SilentlyContinue
    foreach ($ci in $cleanItems) {
        Copy-Item -Path $ci.FullName -Destination (Join-Path $stageDir ("data\" + $ci.Name)) -Force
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
    Initialize-2x2Layout
    Invoke-VmObfAndDeob -SplitChoice "pilot"
    Invoke-VmExtractFeatures
    Push-ArtifactsToHost
    exit 0
}

while ($true) {
    Show-VmBanner
    Write-Host "  [1] Thu thập dữ liệu (Track A 2x2 / Track B Online Atomic + CI/CD)" -ForegroundColor White
    Write-Host "  [2] Làm sạch & Chia tập 2x2 + Tạo Track B Telemetry (JSONL)" -ForegroundColor White
    Write-Host "  [3] Làm rối S1-S4 (Track A) & Giải rối C# (Track A + Track B --stdin)" -ForegroundColor White
    Write-Host "  [4] Trích xuất AST -> features.csv & transactions.json (Track A + B)" -ForegroundColor White
    Write-Host "  [5] Đóng gói file sạch (không gửi mã độc thô) & Đẩy về Host" -ForegroundColor Green
    Write-Host "  [6] Xem trạng thái & đường dẫn data trên VM (C:\Light-Weight\data)" -ForegroundColor Cyan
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
        "A" {
            Initialize-2x2Layout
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
