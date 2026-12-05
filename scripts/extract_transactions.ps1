# =====================================================================
# TRÍCH XUẤT TẬP LỆNH CHUẨN HÓA AST (Li et al., CCS '19 - Section 5.1)
# Hỗ trợ PowerShell 5.1 (VMware) & pwsh (Host). Không thực thi script!
# =====================================================================
param(
    [string]$DataDir = "C:\Light-Weight\data",
    [string]$OutJson = "C:\Light-Weight\data\transactions.json"
)

chcp 65001 | Out-Null
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = "SilentlyContinue"
$ProgressPreference = "SilentlyContinue"

$AliasMap = @{
    "iex"   = "invoke-expression"
    "irm"   = "invoke-restmethod"
    "iwr"   = "invoke-webrequest"
    "curl"  = "invoke-webrequest"
    "wget"  = "invoke-webrequest"
    "gv"    = "get-variable"
    "saps"  = "start-process"
    "start" = "start-process"
    "sal"   = "set-alias"
    "gcm"   = "get-command"
    "gci"   = "get-childitem"
    "gi"    = "get-item"
    "si"    = "set-item"
    "ri"    = "remove-item"
    "ni"    = "new-item"
    "gc"    = "get-content"
    "sc"    = "set-content"
    "icm"   = "invoke-command"
}

function Normalize-CmdToken([string]$raw) {
    if ([string]::IsNullOrWhiteSpace($raw)) { return "" }
    $t = $raw.ToLowerInvariant() -replace '[`''"\s]', ''
    if ($AliasMap.ContainsKey($t)) { return $AliasMap[$t] }
    return $t
}

function Get-AstCommandSet([string]$filePath) {
    $tokens = $null
    $errors = $null
    $ast = [System.Management.Automation.Language.Parser]::ParseFile($filePath, [ref]$tokens, [ref]$errors)
    if ($null -eq $ast) { return @() }

    $cmdSet = New-Object 'System.Collections.Generic.HashSet[string]'
    $cmdNodes = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.CommandAst] }, $true)
    foreach ($cn in $cmdNodes) {
        $name = Normalize-CmdToken ($cn.GetCommandName())
        if (-not [string]::IsNullOrWhiteSpace($name) -and $name.Length -gt 1) {
            [void]$cmdSet.Add($name)
        }
    }

    $invNodes = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.InvokeMemberExpressionAst] }, $true)
    foreach ($in in $invNodes) {
        if ($null -ne $in.Member) {
            $mName = Normalize-CmdToken ($in.Member.Extent.Text)
            if (-not [string]::IsNullOrWhiteSpace($mName) -and $mName.Length -gt 1) {
                [void]$cmdSet.Add($mName)
            }
        }
    }
    return @($cmdSet)
}

$records = New-Object 'System.Collections.Generic.List[object]'
$seenPaths = New-Object 'System.Collections.Generic.HashSet[string]'

# 1. Thu từ data/splits/{train,val,test}/{benign,malicious}/{full_scripts,execution_oneliners}
$splitsDir = Join-Path $DataDir "splits"
if (Test-Path $splitsDir) {
    foreach ($sp in @("train", "val", "test")) {
        foreach ($cat in @("benign", "malicious")) {
            foreach ($gran in @("full_scripts", "execution_oneliners")) {
                $dirPath = Join-Path $splitsDir "$sp\$cat\$gran"
                if (Test-Path $dirPath) {
                    foreach ($f in (Get-ChildItem -Path $dirPath -Filter "*.ps1" -File)) {
                        [void]$seenPaths.Add($f.FullName.ToLowerInvariant())
                        $cmds = Get-AstCommandSet $f.FullName
                        if ($cmds.Count -gt 0) {
                            $records.Add([ordered]@{
                                id          = $f.BaseName
                                category    = $cat
                                granularity = $gran
                                split       = $sp
                                commands    = $cmds
                            })
                        }
                    }
                }
            }
        }
    }
}

# 2. Thu thêm từ các bản đã giải mã trong data/obfuscated/{benign,malicious}/{full_scripts,execution_oneliners}/*/*_deob.ps1
$obfDir = Join-Path $DataDir "obfuscated"
if (Test-Path $obfDir) {
    foreach ($cat in @("benign", "malicious")) {
        foreach ($gran in @("full_scripts", "execution_oneliners")) {
            $dirPath = Join-Path $obfDir "$cat\$gran"
            if (Test-Path $dirPath) {
                foreach ($f in (Get-ChildItem -Path $dirPath -Recurse -Filter "*_deob.ps1" -File)) {
                    $cmds = Get-AstCommandSet $f.FullName
                    if ($cmds.Count -gt 0) {
                        $records.Add([ordered]@{
                            id          = $f.Directory.Name + "_" + $f.BaseName
                            category    = $cat
                            granularity = $gran
                            split       = "deob_test"
                            commands    = $cmds
                        })
                    }
                }
            }
        }
    }
}

$outParent = Split-Path -Parent $OutJson
if (-not (Test-Path $outParent)) { New-Item -ItemType Directory -Path $outParent -Force | Out-Null }

$jsonText = $records | ConvertTo-Json -Depth 4
if ($records.Count -eq 1) { $jsonText = "[$jsonText]" }
if ($records.Count -eq 0) { $jsonText = "[]" }
[System.IO.File]::WriteAllText($OutJson, $jsonText, [System.Text.UTF8Encoding]::new($false))
Write-Host "[+] Đã trích xuất $($records.Count) bản ghi AST commands -> $OutJson" -ForegroundColor Green
