# Sample 4: Multi-Layer Nested Obfuscation (S4)
# Kỹ thuật: Lồng ghép đa tầng - Cắt biến + Format -f + Ghép chuỗi + Gọi hàm động
# Tác hại: Buộc công cụ phân tích phải giải mã tuần tự từ lá cây AST lên gốc
$cmd_part = "{2}{0}{1}" -f 'e-','Host','Writ'
$msg_part = ('Multi-Layer ' + ("{1}{0}" -f 'obfuscation','De')) + (' '+'Fully '+'Resolved!')
& ( $cmd_part ) $msg_part
