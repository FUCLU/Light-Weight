# Sample 1: Token-Level Obfuscation (S1)
# Kỹ thuật: Chèn dấu backtick (`), ghép chuỗi (+) và viết hoa thường ngẫu nhiên
# Tác hại: Vượt qua bộ lọc chữ ký regex tĩnh tìm kiếm chuỗi "Write-Host" hay "DownloadString"
SEt-iTEm ('vA'+'rIAb'+'Le:target') ('Token Deobfuscation Succeeded!')
&("W"`+"r`i`t`e"+"-`H`o`s`t") (Gi ('vaRIa'+'bLe:t'+'arget')).vAlUe
