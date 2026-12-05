param(
    [string]$ObfDir = "D:\Project\Light-Weight\data\obfuscated",
    [string]$Exe = "D:\Project\Light-Weight\tools\deobfuscator\PowershellDeobfuscation.exe",
    [string]$OutCsv = "D:\Project\Light-Weight\data\features.csv",
    [int]$Limit = 0
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

# PowershellDeobfuscation.exe là binary .NET 4.8 x86 -> tự chuyển sang PowerShell 32-bit nếu đang chạy x64
if ([Environment]::Is64BitProcess) {
    $ps32 = Join-Path $env:WINDIR "SysWOW64\WindowsPowerShell\v1.0\powershell.exe"
    if (Test-Path $ps32) {
        & $ps32 -ExecutionPolicy Bypass -File $PSCommandPath -ObfDir $ObfDir -Exe $Exe -OutCsv $OutCsv -Limit $Limit
        exit $LASTEXITCODE
    }
}

Write-Host "=== TRÍCH XUẤT 75 ĐẶC TRƯNG AST + ENTROPY/TOKEN (Li et al., CCS '19) ==="
$asm = [System.Reflection.Assembly]::LoadFrom($Exe)
$fbField = [PowershellDeobfuscation.Script2Vector].GetField("featureVectorB", [System.Reflection.BindingFlags]"Instance,NonPublic")
$inv = [System.Globalization.CultureInfo]::InvariantCulture

$subdirs = Get-ChildItem -Path $ObfDir -Recurse -Filter "original.ps1" -File | ForEach-Object { $_.Directory }
if ($Limit -gt 0) {
    $subdirs = $subdirs | Select-Object -First $Limit
}
$total = $subdirs.Count
Write-Host "Tổng số mẫu cần trích xuất: $total"

$w = [System.IO.StreamWriter]::new($OutCsv, $false, [System.Text.Encoding]::UTF8)

# Header: 75 features (f_0..f_70 AST node counts + f_71 entropy, f_72 length, f_73 maxToken, f_74 meanToken)
$featCols = (0..74 | ForEach-Object { "f_$_" }) -join ","
$w.WriteLine("repo,$featCols,label")

function Get-FeatureVector75([string]$code) {
    $s2v = [PowershellDeobfuscation.Script2Vector]::new($code)
    $vecA = $s2v.ToAstString().TrimEnd(',')
    $fb = $fbField.GetValue($s2v)
    if ($fb -and $fb.Count -ge 4) {
        $vecB = ($fb | ForEach-Object { ([double]$_).ToString("G17", $inv) }) -join ","
        return "$vecA,$vecB"
    }
    return "$vecA,0,0,0,0"
}

$count = 0
$sw = [System.Diagnostics.Stopwatch]::StartNew()

foreach ($dir in $subdirs) {
    $count++
    $repo = $dir.Name
    
    # 1. Original (Label 0)
    $origFile = Join-Path $dir.FullName "original.ps1"
    if (Test-Path $origFile) {
        try {
            $code = [System.IO.File]::ReadAllText($origFile)
            $v = Get-FeatureVector75 $code
            $w.WriteLine(('"{0}",{1},0' -f $repo, $v))
        } catch {}
    }

    # 2. Obfuscated variants S1-S4 (Label 1)
    foreach ($variant in @("S1_token.ps1", "S2_encoding.ps1", "S3_launcher.ps1", "S4_multilayer.ps1")) {
        $vFile = Join-Path $dir.FullName $variant
        if (Test-Path $vFile) {
            try {
                $code = [System.IO.File]::ReadAllText($vFile)
                $v = Get-FeatureVector75 $code
                $w.WriteLine(('"{0}",{1},1' -f $repo, $v))
            } catch {}
        }
    }

    if ($count % 50 -eq 0 -or $count -eq $total) {
        $elapsed = $sw.Elapsed.ToString("mm\:ss")
        Write-Host "  [$count/$total - $([math]::Round($count*100/$total))%] Đã xử lý $count/$total mẫu | Thời gian: $elapsed"
    }
}

$w.Close()
Write-Host "`n[+] HOÀN TẤT! Đã lưu đặc trưng vào $OutCsv ($($sw.Elapsed.ToString('mm\:ss')))"
