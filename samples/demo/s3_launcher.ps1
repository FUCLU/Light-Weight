# Sample 3: Launcher & Environment/Variable Slicing (S3)
# Kỹ thuật: Trích xuất ký tự từ tên biến môi trường hoặc biến phiên (Variable Provider gV)
# Tác hại: Không chứa bất kỳ từ khóa Invoke-Expression/IEX nào trong mã nguồn
$launcher = (gV '*MdR*').NaME[3,11,2]-joIn''
&("{1}{0}" -f 'Host','Write-') ("Launcher extracted dynamically: " + $launcher)
