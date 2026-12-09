param(
    [string]$ObfDir = "D:\Project\Light-Weight\data\obfuscated",
    [string]$Exe = "D:\Project\Light-Weight\tools\deobfuscator\PowershellDeobfuscation.exe",
    [string]$OutCsv = "D:\Project\Light-Weight\data\features.csv",
    [string]$TelemetryJsonl = "",
    [int]$Limit = 0
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

# PowershellDeobfuscation.exe là binary .NET 4.8 x86 -> tự chuyển sang PowerShell 32-bit nếu đang chạy x64
if ([Environment]::Is64BitProcess) {
    $ps32 = Join-Path $env:WINDIR "SysWOW64\WindowsPowerShell\v1.0\powershell.exe"
    if (Test-Path $ps32) {
        $fwdArgs = @("-ExecutionPolicy", "Bypass", "-File", $PSCommandPath, "-ObfDir", $ObfDir, "-Exe", $Exe, "-OutCsv", $OutCsv, "-Limit", $Limit)
        if (-not [string]::IsNullOrWhiteSpace($TelemetryJsonl)) {
            $fwdArgs += @("-TelemetryJsonl", $TelemetryJsonl)
        }
        & $ps32 @fwdArgs
        exit $LASTEXITCODE
    }
}

Write-Host "=== TRÍCH XUẤT 77 ĐẶC TRƯNG AST + ENTROPY/TOKEN/DEPTH (Li et al., CCS '19) ==="
$asm = [System.Reflection.Assembly]::LoadFrom($Exe)
$fbField = [PowershellDeobfuscation.Script2Vector].GetField("featureVectorB", [System.Reflection.BindingFlags]"Instance,NonPublic")
$inv = [System.Globalization.CultureInfo]::InvariantCulture

# Probe featureVectorB count from current Script2Vector binary (4 legacy or 6 updated)
$probe = [PowershellDeobfuscation.Script2Vector]::new("Write-Host 'probe'")
$probeFb = $fbField.GetValue($probe)
$nExtra = if ($probeFb) { [int]$probeFb.Count } else { 4 }
$nTotalFeat = 71 + $nExtra

$w = [System.IO.StreamWriter]::new($OutCsv, $false, [System.Text.Encoding]::UTF8)
$featCols = (0..($nTotalFeat - 1) | ForEach-Object { "f_$_" }) -join ","
$w.WriteLine("repo,$featCols,label")

function Get-FeatureVector([string]$code) {
    $s2v = [PowershellDeobfuscation.Script2Vector]::new($code)
    $vecA = $s2v.ToAstString().TrimEnd(',')
    $fb = $fbField.GetValue($s2v)
    if ($fb -and $fb.Count -ge $nExtra) {
        $vecB = ($fb | ForEach-Object { ([double]$_).ToString("G17", $inv) }) -join ","
        return "$vecA,$vecB"
    }
    $zeros = ((1..$nExtra) | ForEach-Object { "0" }) -join ","
    return "$vecA,$zeros"
}

$sw = [System.Diagnostics.Stopwatch]::StartNew()

if (-not [string]::IsNullOrWhiteSpace($TelemetryJsonl) -and (Test-Path $TelemetryJsonl)) {
    # In-memory extraction from Track B telemetry JSONL (fileless / non-staged)
    $lines = [System.IO.File]::ReadAllLines($TelemetryJsonl)
    $total = $lines.Count
    if ($Limit -gt 0 -and $Limit -lt $total) { $total = $Limit }
    Write-Host "Trích xuất in-memory từ Telemetry JSONL: $total bản ghi"
    for ($i = 0; $i -lt $total; $i++) {
        $ln = $lines[$i]
        if ([string]::IsNullOrWhiteSpace($ln)) { continue }
        try {
            $obj = $ln | ConvertFrom-Json
            $repo = ($obj.repo -replace '"', '')
            $rawCode = [string]$obj.raw_text
            $decCode = [string]$obj.decoded_script
            $isObf = if ($obj.unwrap_ok -or $obj.delivery -match 'non_staged') { 1 } else { 0 }
            if (-not [string]::IsNullOrWhiteSpace($rawCode)) {
                $v = Get-FeatureVector $rawCode
                $w.WriteLine(('"{0}",{1},{2}' -f $repo, $v, $isObf))
            }
            if ($isObf -eq 1 -and -not [string]::IsNullOrWhiteSpace($decCode) -and $decCode -ne $rawCode) {
                $vDec = Get-FeatureVector $decCode
                $w.WriteLine(('"{0}",{1},0' -f $repo, $vDec))
            }
        } catch {}
    }
}
else {
    $subdirs = Get-ChildItem -Path $ObfDir -Recurse -Filter "original.ps1" -File | ForEach-Object { $_.Directory }
    if ($Limit -gt 0) {
        $subdirs = $subdirs | Select-Object -First $Limit
    }
    $total = $subdirs.Count
    Write-Host "Tổng số mẫu cần trích xuất: $total (số đặc trưng = $nTotalFeat)"
    $count = 0

    foreach ($dir in $subdirs) {
        $count++
        $repo = $dir.Name

        $origFile = Join-Path $dir.FullName "original.ps1"
        if (Test-Path $origFile) {
            try {
                $code = [System.IO.File]::ReadAllText($origFile)
                $v = Get-FeatureVector $code
                $w.WriteLine(('"{0}",{1},0' -f $repo, $v))
            } catch {}
        }

        foreach ($variant in @("S1_token.ps1", "S2_encoding.ps1", "S3_launcher.ps1", "S4_multilayer.ps1")) {
            $vFile = Join-Path $dir.FullName $variant
            if (Test-Path $vFile) {
                try {
                    $code = [System.IO.File]::ReadAllText($vFile)
                    $v = Get-FeatureVector $code
                    $w.WriteLine(('"{0}",{1},1' -f $repo, $v))
                } catch {}
            }
        }

        if ($count % 50 -eq 0 -or $count -eq $total) {
            $elapsed = $sw.Elapsed.ToString("mm\:ss")
            Write-Host "  [$count/$total - $([math]::Round($count*100/$total))%] Đã xử lý $count/$total mẫu | Thời gian: $elapsed"
        }
    }
}

$w.Close()
Write-Host "`n[+] HOÀN TẤT! Đã lưu $nTotalFeat đặc trưng vào $OutCsv ($($sw.Elapsed.ToString('mm\:ss')))"
