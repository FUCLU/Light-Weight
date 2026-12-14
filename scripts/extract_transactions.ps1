# =====================================================================
# TRÍCH XUẤT TẬP LỆNH CHUẨN HÓA AST (Li et al., CCS '19 - Section 5.1)
# Hỗ trợ cả Track A (splits + S1..S4 trước/sau gỡ) & Track B (telemetry_corpus.jsonl)
# Dùng Parser::ParseInput thuần trong RAM — không thực thi script!
# =====================================================================
param(
    [string]$DataDir = "D:\Project\Light-Weight\data",
    [string]$OutJson = "D:\Project\Light-Weight\data\transactions.json",
    [string]$TelemetryJsonl = "",
    [switch]$TrackBOnly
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

function Get-AstCommandSetFromText([string]$codeText) {
    $outList = New-Object 'System.Collections.Generic.List[string]'
    if ([string]::IsNullOrWhiteSpace($codeText)) { return ,$outList }
    $tokens = $null
    $errors = $null
    $ast = [System.Management.Automation.Language.Parser]::ParseInput($codeText, [ref]$tokens, [ref]$errors)
    if ($null -eq $ast) { return ,$outList }

    $cmdSet = New-Object 'System.Collections.Generic.HashSet[string]'
    $cmdNodes = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.CommandAst] }, $true)
    foreach ($cn in $cmdNodes) {
        $name = Normalize-CmdToken ($cn.GetCommandName())
        if (-not [string]::IsNullOrWhiteSpace($name) -and $name.Length -gt 1) {
            if ($cmdSet.Add($name)) { [void]$outList.Add($name) }
        }
    }

    $invNodes = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.InvokeMemberExpressionAst] }, $true)
    foreach ($in in $invNodes) {
        if ($null -ne $in.Member) {
            $mName = Normalize-CmdToken ($in.Member.Extent.Text)
            if (-not [string]::IsNullOrWhiteSpace($mName) -and $mName.Length -gt 1) {
                if ($cmdSet.Add($mName)) { [void]$outList.Add($mName) }
            }
        }
    }
    return ,$outList
}

function Get-AstCommandSet([string]$filePath) {
    $emptyList = New-Object 'System.Collections.Generic.List[string]'
    if (-not (Test-Path $filePath)) { return ,$emptyList }
    $text = [System.IO.File]::ReadAllText($filePath)
    return ,(Get-AstCommandSetFromText $text)
}

$records = New-Object 'System.Collections.Generic.List[object]'
$hasTrackASource = $false

if (-not $TrackBOnly) {
# 1. Track A: Thu từ data/splits/{train,val,test}/{benign,malicious} (hỗ trợ cả layout phẳng CCS '19 lẫn thư mục con cũ)
$splitsDir = Join-Path $DataDir "splits"
if (Test-Path $splitsDir) {
    $hasTrackASource = $true
    foreach ($sp in @("train", "val", "test")) {
        foreach ($cat in @("benign", "malicious")) {
            $catDir = Join-Path $splitsDir "$sp\$cat"
            if (Test-Path $catDir) {
                foreach ($f in (Get-ChildItem -Path $catDir -Recurse -Filter "*.ps1" -File)) {
                    $parentNm = $f.Directory.Name
                    $gran = if ($parentNm -in @("full_scripts", "execution_oneliners")) { $parentNm } else { "paper_ps1" }
                    $cmds = Get-AstCommandSet $f.FullName
                    if ($cmds.Count -gt 0) {
                        $records.Add([ordered]@{
                            id          = $f.BaseName
                            track       = "repro_ccs19"
                            surface     = "disk_script"
                            scheme      = "original"
                            stage_state = "clean"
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

# 2. Track A: Thu cả biến thể TRƯỚC gỡ (S*.ps1) và SAU gỡ (*_deob.ps1) từ data/obfuscated/
$obfDir = Join-Path $DataDir "obfuscated"
if (Test-Path $obfDir) {
    foreach ($cat in @("benign", "malicious")) {
        $catDir = Join-Path $obfDir $cat
        if (Test-Path $catDir) {
            foreach ($f in (Get-ChildItem -Path $catDir -Recurse -Filter "S*.ps1" -File)) {
                $isDeob = $f.Name -like "*_deob.ps1"
                $schemeName = if ($isDeob) { $f.BaseName -replace '_deob$', '' } else { $f.BaseName }
                $cmds = Get-AstCommandSet $f.FullName
                $records.Add([ordered]@{
                    id          = $f.Directory.Name + "_" + $schemeName
                    track       = "repro_ccs19"
                    surface     = "disk_script"
                    scheme      = $schemeName
                    stage_state = if ($isDeob) { "deobfuscated" } else { "obfuscated" }
                    category    = $cat
                    granularity = "paper_ps1"
                    split       = if ($isDeob) { "deob_test" } else { "obf_test" }
                    commands    = $cmds
                })
            }
        }
    }
}
}

# Nếu không phải TrackBOnly và chạy thiếu data/splits/, giữ lại các bản ghi Track A sẵn có
$hasObfDir = Test-Path (Join-Path $DataDir "obfuscated")
if (-not $TrackBOnly -and -not $hasTrackASource -and (Test-Path $OutJson)) {
    try {
        $existing = [System.IO.File]::ReadAllText($OutJson) | ConvertFrom-Json
        foreach ($er in $existing) {
            if ($er.track -ne "fileless_telemetry") {
                if ((-not $hasObfDir) -or ($er.split -in @("train", "val", "test"))) {
                    $records.Add($er)
                }
            }
        }
        Write-Host "[*] Giữ lại $($records.Count) bản ghi Track A sẵn có trong $OutJson" -ForegroundColor DarkGray
    } catch {}
}

# 3. Track B: Thu in-memory từ telemetry_corpus.jsonl (fileless / non-staged)
if ([string]::IsNullOrWhiteSpace($TelemetryJsonl)) {
    $candTel = Join-Path $DataDir "telemetry_corpus.jsonl"
    if (Test-Path $candTel) { $TelemetryJsonl = $candTel }
}
if (-not [string]::IsNullOrWhiteSpace($TelemetryJsonl) -and (Test-Path $TelemetryJsonl)) {
    # Nếu Track B đang chạy dở (có file .deob.ckpt.jsonl), tự động hợp nhất phần đã giải rối vào RAM
    $ckptMap = @{}
    $ckptCand = [System.IO.Path]::ChangeExtension($TelemetryJsonl, ".deob.ckpt.jsonl")
    if (Test-Path $ckptCand) {
        foreach ($cln in [System.IO.File]::ReadLines($ckptCand)) {
            if ([string]::IsNullOrWhiteSpace($cln)) { continue }
            try {
                $cobj = $cln | ConvertFrom-Json
                if ($null -ne $cobj._idx) {
                    $ckptMap[[int]$cobj._idx] = $cobj
                }
            } catch {}
        }
        if ($ckptMap.Count -gt 0) {
            Write-Host "[*] Hợp nhất $($ckptMap.Count) bản ghi Track B từ checkpoint $ckptCand" -ForegroundColor DarkCyan
        }
    }

    $lineIdx = -1
    foreach ($ln in [System.IO.File]::ReadLines($TelemetryJsonl)) {
        $lineIdx++
        if ([string]::IsNullOrWhiteSpace($ln)) { continue }
        try {
            $obj = if ($ckptMap.ContainsKey($lineIdx)) { $ckptMap[$lineIdx] } else { $ln | ConvertFrom-Json }
            $rawCmds = Get-AstCommandSetFromText ([string]$obj.raw_text)
            $records.Add([ordered]@{
                id          = [string]$obj.id
                track       = "fileless_telemetry"
                surface     = [string]$obj.surface
                delivery    = [string]$obj.delivery
                repo        = [string]$obj.repo
                scheme      = [string]$obj.delivery
                stage_state = "raw"
                category    = [string]$obj.category
                granularity = if ($obj.surface -eq "cmdline_4688") { "cmdline_4688" } else { "scriptblock_4104" }
                split       = [string]$obj.split
                cli_flags   = @($obj.cli_flags)
                commands    = $rawCmds
            })

            $decText = [string]$obj.deob_script
            if ([string]::IsNullOrWhiteSpace($decText)) {
                $decText = [string]$obj.decoded_script
            }
            if (-not [string]::IsNullOrWhiteSpace($decText) -and $decText -ne [string]$obj.raw_text) {
                $decCmds = Get-AstCommandSetFromText $decText
                $records.Add([ordered]@{
                    id          = [string]$obj.id
                    track       = "fileless_telemetry"
                    surface     = [string]$obj.surface
                    delivery    = [string]$obj.delivery
                    deob_tier   = if ($obj.deob_tier) { [string]$obj.deob_tier } else { "host_static_unwrap" }
                    repo        = [string]$obj.repo
                    scheme      = [string]$obj.delivery
                    stage_state = "unwrapped"
                    category    = [string]$obj.category
                    granularity = if ($obj.surface -eq "cmdline_4688") { "cmdline_4688" } else { "scriptblock_4104" }
                    split       = [string]$obj.split
                    cli_flags   = @($obj.cli_flags)
                    commands    = $decCmds
                })
            }
        } catch {}
    }
}

$outParent = Split-Path -Parent $OutJson
if (-not (Test-Path $outParent)) { New-Item -ItemType Directory -Path $outParent -Force | Out-Null }

$jsonText = $records | ConvertTo-Json -Depth 5
if ($records.Count -eq 1) { $jsonText = "[$jsonText]" }
if ($records.Count -eq 0) { $jsonText = "[]" }
$tmpOut = "$OutJson.tmp"
[System.IO.File]::WriteAllText($tmpOut, $jsonText, [System.Text.UTF8Encoding]::new($false))
Move-Item -Path $tmpOut -Destination $OutJson -Force
Write-Host "[+] Đã trích xuất $($records.Count) bản ghi AST commands -> $OutJson" -ForegroundColor Green
