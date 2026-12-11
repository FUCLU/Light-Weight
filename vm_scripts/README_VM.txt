=== HƯỚNG DẪN THỰC THI TRONG MÁY ẢO VMWARE (Win10-Lab) ===

1. Trên Host chạy `python cli.py` -> `4 (pack-vm)` -> `5 (serve)` -> `1 (start)`.
2. Trong VMware Win10-Lab (PowerShell Admin), chạy 1 dòng đồng bộ thông minh:
   irm http://192.168.200.1:8080/vm_run_pipeline.ps1 | iex
   (Tự kiểm tra SHA-256 từng file, chỉ tải file code/tools/pilot mới hoặc thiếu, giữ nguyên dữ liệu cũ trên VM.)

3. Các phím chính trong vm_cli.ps1:
   - [1] Thu thập dữ liệu (Track A / Track B)
   - [2] Làm sạch & Chia tập + Tạo Track B Telemetry
   - [B] Chạy theo LÔ an toàn: Làm rối -> Trích features.csv -> Giải rối C# đa luồng theo từng lô -> Đẩy checkpoint nhẹ về Host mỗi lô
   - [R] Resume nhanh nếu VM bị ngắt giữa chừng (tự dọn file 0-byte/cụt [V] và chạy tiếp)
   - [U] hoặc gõ `reload`: Kiểm tra & đồng bộ code mới từ Host, tự động Reload vm_cli.ps1
   - [V] Kiểm tra toàn vẹn dữ liệu hiện có trên VM
   - [S] Cấu hình số Workers (luồng), TimeoutSec, BatchSize, AutoPush
   - [D] Xóa / Reset dữ liệu theo từng Stage (Raw / Clean / Splits / Stage 2 / Track B) và lọc sạch lại
   - [P] Đẩy nhanh checkpoint nhẹ (features.csv + transactions.json) về Host
   - [5] Đóng gói & Đẩy đầy đủ host_artifacts.zip về Host (POST /upload)

4. Chạy lẻ bằng tay nếu cần:
   cd C:\Light-Weight
   powershell -ExecutionPolicy Bypass -File vm_scripts\obfuscate.ps1
   powershell -ExecutionPolicy Bypass -File vm_scripts\deob_batch.ps1 -Workers 3 -TimeoutSec 15
   powershell -ExecutionPolicy Bypass -File vm_scripts\deob_telemetry.ps1 -Workers 3 -TimeoutSec 10
