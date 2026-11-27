=== HƯỚNG DẪN THỰC THI TRONG MÁY ẢO VMWARE (Win10-Lab) ===

1. Kéo hoặc giải nén file vm_pilot_package.zip vào thư mục C:\Light-Weight\ trong VM.
2. Cấu trúc thư mục trong VM cần có:
   C:\Light-Weight\
     ├── tools\
     │    ├── Invoke-Obfuscation\ (Đã cài sẵn theo snapshot clean-tools-ready)
     │    └── PowershellDeobfuscation.exe
     ├── data\
     │    └── pilot\ (200 scripts có sẵn trong package này)
     └── vm_scripts\
          ├── obfuscate.ps1
          └── deob_batch.ps1

3. Mở PowerShell 5.1 trong VM (chạy as Administrator):
   cd C:\Light-Weight
   powershell -ExecutionPolicy Bypass -File vm_scripts\obfuscate.ps1
   powershell -ExecutionPolicy Bypass -File vm_scripts\deob_batch.ps1

4. Sau khi chạy xong, nén thư mục C:\Light-Weight\data\obfuscated thành file zip và copy ngược lại Host (thư mục D:\Project\Light-Weight\data\) để tiến hành huấn luyện và đo đạc.
