# Sample 2: String & Format Operator Obfuscation (S2)
# Kỹ thuật: Toán tử định dạng chuỗi hỗn hợp (-f) và ép kiểu ký tự [char]
# Tác hại: Che giấu toàn bộ chuỗi lệnh bên trong mảng chỉ mục hoặc mã ASCII
&("{2}{0}{1}" -f 'te-','Host','Wri') ("{1}{3}{0}{2}" -f 'Format-O','Deobfuscating ','perator','Composite-')
$iex_cmd = [string]::Concat([char]105, [char]101, [char]120)
&("{0}{1}" -f 'Write','-Host') ("Decoded Cmdlet: " + $iex_cmd)
