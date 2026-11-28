$asm = [System.Reflection.Assembly]::LoadFrom('D:\Project\Light-Weight\tools\deobfuscator\PowershellDeobfuscation.exe')
$s2v = [PowershellDeobfuscation.Script2Vector]::new('Write-Host Hello')
$str = $s2v.ToAStString()
Write-Output "Output string: $str"
