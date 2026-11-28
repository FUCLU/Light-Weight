param(
    [string]$ObfDir = "D:\Project\Light-Weight\data\obfuscated",
    [string]$Exe = "D:\Project\Light-Weight\tools\deobfuscator\PowershellDeobfuscation.exe",
    [string]$OutCsv = "D:\Project\Light-Weight\data\features.csv",
    [int]$Limit = 0
)

$ErrorActionPreference = "SilentlyContinue"
$ProgressPreference = "SilentlyContinue"

Write-Host "=== TRÍCH XUẤT 71 ĐẶC TRƯNG AST (Li et al., CCS '19) ==="
$asm = [System.Reflection.Assembly]::LoadFrom($Exe)

$subdirs = Get-ChildItem -Path $ObfDir -Directory
if ($Limit -gt 0) {
    $subdirs = $subdirs | Select-Object -First $Limit
}
$total = $subdirs.Count
Write-Host "Tổng số mẫu cần trích xuất: $total"

$w = [System.IO.StreamWriter]::new($OutCsv, $false, [System.Text.Encoding]::UTF8)

# Header: 71 features (f_0 to f_70)
$featCols = (0..70 | ForEach-Object { "f_$_" }) -join ","
$w.WriteLine("repo,$featCols,label")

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
            $s2v = [PowershellDeobfuscation.Script2Vector]::new($code)
            $v = $s2v.ToAstString().TrimEnd(',')
            $w.WriteLine(('"{0}",{1},0' -f $repo, $v))
        } catch {}
    }

    # 2. Obfuscated variants S1-S4 (Label 1)
    foreach ($variant in @("S1_token.ps1", "S2_encoding.ps1", "S3_launcher.ps1", "S4_multilayer.ps1")) {
        $vFile = Join-Path $dir.FullName $variant
        if (Test-Path $vFile) {
            try {
                $code = [System.IO.File]::ReadAllText($vFile)
                $s2v = [PowershellDeobfuscation.Script2Vector]::new($code)
                $v = $s2v.ToAstString().TrimEnd(',')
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
