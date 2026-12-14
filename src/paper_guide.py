"""
paper_guide.py: Paper-aligned Dual-Track flow diagram, obfuscation/metric glossaries,
and result-reading legends for Light-Weight PowerShell Framework (Li et al., CCS '19).
"""
from typing import List, Tuple


def get_report_legend_sections() -> List[Tuple[str, List[Tuple[str, str]], str]]:
    """Return structured Vietnamese legend sections with explicit Paper vs Repo scope & evaluation thresholds."""
    return [
        (
            "1. Cách đọc nhanh 3 bước & Ngưỡng đánh giá (Tốt / Trung bình / Kém — Bảng 1, 2, 3A, 3C)",
            [
                (
                    "Bước 1 · Bộ lọc Rối vs. Sạch (Bảng 1 / Table 4 — Stage 3)",
                    "Mục tiêu: Nhận diện script bị làm rối (1) hay sạch (0) để chỉ đẩy mẫu rối vào C# Emulation tốn thời gian (KHÔNG phải phát hiện mã độc).\n"
                    "Ngưỡng TPR (Recall): >= 95.0% = Rất tốt (lọt ít mẫu rối); 85.0–94.9% = Trung bình; < 85.0% = Kém (bỏ sót nhiều script rối).\n"
                    "Ngưỡng FPR (Báo nhầm sạch): <= 2.0% = Lý tưởng (sát mốc 1.80% của Paper CCS '19); 2.1–10.0% = Vừa; > 10.0% = CẢNH BÁO (đẩy nhầm nhiều script sạch sang emulator hoặc bộ dữ liệu hiện tại làm rối nhẹ / thiếu đặc trưng 75–77).\n"
                    "So sánh LR vs. Random Forest: LR tái lập mô hình tuyến tính của Paper; RF (Repo bổ sung) kiểm tra khả năng giảm FPR khi tách kho nguồn GroupKFold.",
                ),
                (
                    "Bước 2 · Bộ Gỡ rối AST & Health Gate (Bảng 2 / Table 5 — Stage 4a)",
                    "Ngưỡng Sau gỡ & Δ%: Sau gỡ >= 70.0% và Δ% >= +25.0% (từ nền Trước gỡ < 15%) = Khôi phục tốt (tầm ML.NET 79.70% của Paper); 10.0–69.9% = Trung bình; Δ% < +1.0% khi Trước < 50% = STAGE2_DEOB_FAILED (Health Gate: lỗi khâu làm rối/gỡ rối ở Stage 2, chưa được kết luận bộ OOA kém!).\n"
                    "Ngưỡng nền Trước gỡ: S1..S4 nên < 15% (như Paper 0.004%–1.80%); nếu S1_token Trước gỡ >= 50% = mẫu làm rối còn nhẹ, chưa phản ánh đúng sức gỡ.\n"
                    "Ngưỡng Parse hợp lệ (Parse OK): >= 95.0% = Tốt (code sau gỡ đúng cú pháp AST); 80.0–94.9% = Trung bình; < 80.0% = Kém (gỡ tạo lỗi cú pháp, làm rụng lệnh OOA).\n"
                    "Ngưỡng Độ trễ (Fig. 9): Mean < 500 ms/mẫu & p95 < 1000 ms = Đạt chuẩn Light-Weight thời gian thực; >= 500 ms = Cần tối ưu timeout/vòng lặp.",
                ),
                (
                    "Bước 3 · Phát hiện Mã độc Ngữ nghĩa OOA (Bảng 3A Track A & Bảng 3C Track B — Stage 4b)",
                    "Ngưỡng An toàn (FPR & Precision): FPR <= 1.0% (lý tưởng 0.00% như Paper) và Precision >= 85.0% = Ít báo động giả cho SOC; Precision < 70% hoặc FPR > 3% = Nhiễu luật.\n"
                    "Ngưỡng Độ phủ (TPR & F1): TPR >= 75.0% = Tốt; 30.0–74.9% = Trung bình; < 30.0% = CẢNH BÁO THIẾU ĐỘ PHỦ (do luật FP-Growth ít/hẹp hoặc Stage 2 chưa gỡ hết payload).\n"
                    "Cảnh báo lệch lớp & Cỡ mẫu: Khi Benign >> Malicious, KHÔNG dựa vào Accuracy (VD 87.97% vẫn có thể chỉ bắt được 6.92% độc); luôn đọc TPR + FPR + F1 và đối chiếu dòng 'Cân bằng 1:1'. Dòng gắn nhãn (<30đ) có < 30 mẫu độc, chỉ tham khảo.\n"
                    "Đánh giá riêng Track B (Bảng 3C): Giá trị thực chiến thể hiện ở độ tăng TPR từ Trước Unwrap ➔ Sau Unwrap (nhất là bề mặt cmdline_4688 vốn ~0% khi còn bọc -Enc/GZip).",
                ),
            ],
            "bold bright_green",
        ),
        (
            "2. Những điểm REPO BỔ SUNG ngoài Paper gốc CCS '19 (Tránh nhầm với Paper)",
            [
                (
                    "[Bổ sung 1] Track B · Fileless & Non-Staged Telemetry (Event 4688 & 4104 -> Bảng 3C)",
                    "Paper CCS '19 chỉ thử trên file .ps1 hoàn chỉnh trên đĩa (S1–S4), thiếu kịch bản không chạm đĩa.\n"
                    "Repo bổ sung Track B từ Command-Line Event 4688 (-NoP/-W Hidden/-Enc, GZip/Deflate+Base64, Download Cradle), Event 4104 ScriptBlock RAM, Atomic Red Team YAML và đối trọng lành tính CI/CD (chocolatey/scoop/dotnet).\n"
                    "Vai trò trong Pipeline: Track B dùng giải mã 2 tầng (Tầng 1 cmdline_unwrap + Tầng 2 C# --stdin trên VM) để chấm PHÁT HIỆN OOA (Bảng 3C: Trước ➔ Sau Unwrap); KHÔNG chấm AST Similarity ở Table 5 và hiện chưa gộp vào Table 4.",
                ),
                (
                    "[Bổ sung 2] Chống rò rỉ dữ liệu & Bắt lỗi kỹ thuật (Hardening)",
                    "GroupKFold theo Repository: Chia tách toàn bộ script cùng kho GitHub vào chung fold/split — khắc chế rò rỉ style tác giả (khắt khe hơn Paper).\n"
                    "Đối chứng Random Forest + Cân bằng 1:1: So với LR của Paper ở Table 4 và bổ sung phép thử 1:1 bên cạnh tập tự nhiên lệch lớp ở Table 6A/6C.\n"
                    "Stage 2 Health Gate & FN Error Taxonomy: Tự phát hiện S2–S4 chưa gỡ rối (Δ% ~ 0%) và phân tách 3 nguyên nhân bỏ sót FN (Stage2 lỗi / Staged cradle ngắn / Thiếu luật OOA).",
                ),
                (
                    "[Bổ sung 3] Kiến trúc An toàn 2 vùng (VMware Win10-Lab ⇄ Host Clean-Only)",
                    "Toàn bộ thu mẫu độc, làm rối S1–S4, C# Emulation (Track A) và C# --stdin Track B chạy cách ly trong VMware Win10-Lab (vm_cli.ps1).\n"
                    "Trên Host, Python/PowerShell chỉ đọc JSONL hoặc obfuscated_results.zip thuần trong RAM (Parser::ParseInput), không giải nén hay thực thi mã độc trên đĩa máy thật.",
                ),
            ],
            "bold bright_cyan",
        ),
        (
            "3. Từ điển toàn bộ cột & chỉ số trong Bảng 0, 1, 2, 3A, 3B, 3C (Metrics Glossary)",
            [
                (
                    "Các cột Bảng 1, 3A, 3B, 3C (Phân loại & Phát hiện)",
                    "Độc/Lành: Số mẫu dương tính / âm tính thực tế trong tập đánh giá | TP|FP: Số bắt đúng (True Positive) và báo nhầm (False Positive).\n"
                    "TPR (Recall) = TP/(TP+FN): Tỷ lệ bắt đúng đối tượng mục tiêu (rối ở T4, mã độc ở T6) — càng cao càng tốt.\n"
                    "FPR = FP/(FP+TN): Tỷ lệ báo nhầm mẫu sạch/lành — càng gần 0% càng tốt.\n"
                    "Prec (Precision) = TP/(TP+FP) | F1 = 2·Prec·TPR/(Prec+TPR) | Acc = (TP+TN)/Tổng (không dùng Acc làm thước đo chính khi lệch lớp).",
                ),
                (
                    "Các cột Bảng 2 (Table 5 — Độ tương đồng AST & Tốc độ)",
                    "Trước / Sau / Δ%: Độ giống đa tập nút-cạnh AST (Ruzicka Jaccard) so với original.ps1 trước khi gỡ, sau khi gỡ và mức tăng (Δ% = Sau - Trước).\n"
                    "Parse (Parse OK): Tỷ lệ script sau gỡ vẫn parse thành công 0 lỗi cú pháp PowerShell (lệnh dùng cho OOA không bị rụng).\n"
                    "P.Tr / P.ML / P.Reg: Số đối chứng gốc trong Paper Li et al. (9,968 mẫu Invoke-Obfuscation): Trước gỡ | Sau gỡ ML.NET+Emulation | PSDEM Regex.",
                ),
                (
                    "3 Nhóm nguyên nhân bỏ sót mã độc (FN Error Taxonomy)",
                    "1. Stage2/Decode lỗi: Payload vẫn rỗng AST hoặc còn bọc FromBase64String/GZipStream/SecureString chưa gỡ xong.\n"
                    "2. Staged cradle ngắn: Chỉ có 1 dòng tải mạng (DownloadString/irm + iex <= 4 lệnh) — bản chất log thiếu stage 2 tải từ internet.\n"
                    "3. Thiếu luật OOA: Payload đã giải mã sạch sẽ thành lệnh tường minh nhưng bộ luật FP-Growth hiện tại chưa phủ tổ hợp lệnh đó.",
                ),
            ],
            "bold bright_yellow",
        ),
    ]


def get_flow_detail_sections() -> List[Tuple[str, List[Tuple[str, str]], str]]:
    """Return concrete, Q&A-driven pipeline walkthrough sections matching Next-Gen & LLMxCPG style."""
    return [
        (
            "1. Cơ chế gốc & Bản chất 2 Track (Track A: CCS '19 · Track B: Fileless & Non-Staged)",
            [
                (
                    "Không làm rối có phải Mã độc không? (Làm rối ≠ Mã độc)",
                    "Có thể. Nhãn 'Malicious' được xác định theo nguồn gốc & ý đồ tấn công (PowerSploit, Empire, Nishang, Atomic Red Team YAML, PayloadsAllTheThings), KHÔNG dựa vào việc script có bọc -EncodedCommand hay rối chuỗi hay không.\n"
                    "Thực tế 2 chiều: Nhiều payload Event 4104 độc hại viết hoàn toàn bằng chữ rõ (không làm rối), ngược lại nhiều tác vụ quản trị/CI sạch vẫn bọc -EncodedCommand hoặc GZip+Base64.",
                ),
                (
                    "Track A vs. Track B thu dữ liệu gì & đóng góp vào bảng nào?",
                    "Track A (Tái lập Paper CCS '19): Thuần script .ps1 trên đĩa (Benign từ top repo GitHub; Malicious từ PowerSploit, Empire, Nishang, RAT, InQuest, mpsd, Fa2y) qua 4 kịch bản làm rối S1–S4 ➔ đóng góp trực tiếp cho Table 4, Table 5 và Table 6A.\n"
                    "Track B (Thực chiến Fileless & Non-Staged): Mô hình hóa bề mặt không tạo file .ps1 gồm Event 4688 (Command-Line: -NoP, -W Hidden, -Enc, GZip/Deflate+Base64, Download Cradle) và Event 4104 (Script Block RAM), đối trọng với CI/CD sạch (choco, scoop, GitHub Actions) ➔ giải mã 2 tầng làm tiền đề để chấm Phát hiện OOA Trước/Sau Unwrap tại Bảng 3C (không chấm AST Similarity Table 5).",
                ),
                (
                    "Vì sao phải tách VMware Win10-Lab ⇄ Host Clean-Only?",
                    "Windows Defender trên máy thật tự động xóa/cách ly mẫu malicious khi làm rối S1–S4 hoặc chạy C# Emulation, gây mất mẫu và sai lệch số liệu.\n"
                    "Do đó mọi thao tác chạm payload độc (thu mẫu, S1–S4, deob_batch, deob_telemetry --stdin) chạy cô lập trong Win10-Lab; máy Host chỉ nhận các file sạch (features.csv, transactions.json, obfuscated_results.zip, split_ratios.json, cards) và đọc thuần trong RAM.",
                ),
            ],
            "bold bright_yellow",
        ),
        (
            "2. Stage 1 & Stage 2: Làm sạch, Chia tách & Gỡ rối C# ĐỂ LÀM GÌ & TẠI SAO?",
            [
                (
                    "Vì sao bước clean phải khử trùng cả SHA-256 lẫn cấu trúc AST hash?",
                    "Nhiều script sao chép giữa các kho GitHub chỉ đổi tên biến, thêm dấu cách hoặc comment nên khác mã băm SHA-256 nhưng cây cú pháp AST giống hệt nhau. Nếu chỉ lọc SHA-256, cùng một đoạn mã sẽ lọt sang cả tập train lẫn test.",
                ),
                (
                    "Vì sao chia tập theo Repo & họ Framework thay vì chia ngẫu nhiên?",
                    "Các file cùng kho GitHub hoặc cùng fork (như EmpireProject/Empire và BC-SECURITY/Empire) dùng chung phong cách và hàm trợ giúp. Chia theo cụm kho/module giữ benign overlap = 0 và group overlap = 0, buộc mô hình/luật phải kiểm thử trên nguồn chưa từng gặp.",
                ),
                (
                    "Vì sao Train/Val giữ 1:4 còn Test & Pilot cân bằng 1:1?",
                    "Train & Val (Track A 1:4; Track B 1:1.5–1:2 + nền Benign tách kho): Tập học cần Benign nhiều gấp vài lần Malicious để Stage 3 và FP-Growth loại hết lệnh quản trị phổ thông, giữ FPR ≈ 0%.\n"
                    "Test & Pilot (cân bằng 1:1 như thiết kế 75/75 của Paper): Hai lớp bằng nhau giúp Precision, F1 và Accuracy phản ánh đúng khả năng phát hiện, tránh bị Benign áp đảo kéo Accuracy lên 90%+ ảo.\n"
                    "Đồng bộ tự động: Khi chọn tỷ lệ cho Train/Val ở lệnh 'split' hoặc vm_cli [2], hệ thống tự đồng bộ xuống Val, Test/Pilot và Track B qua split_ratios.json.",
                ),
                (
                    "Stage 2 (S1..S4 & Động cơ C# Post-Order) gỡ mã bằng cách nào?",
                    "4 kịch bản làm rối: S1 (Token backtick/`/nối '+'), S2 (Encoding -f/[char]), S3 (Launcher gV/'&'), S4 (đa tầng).\n"
                    "Cách gỡ của Engine C#: Duyệt cây AST từ lá lên gốc (Post-Order), bóc từng nhánh PipelineAst/CommandAst nghi rối chạy giả lập an toàn trong PowerShellInstance cô lập để rút về chuỗi lệnh tường minh và thay thế lại vào cây AST, kèm đo độ trễ từng mẫu (deob_timings.csv).",
                ),
            ],
            "bold bright_cyan",
        ),
        (
            "3. Stage 3 & Stage 4: Từ Đặc trưng AST ➔ Health Gate & Luật OOA",
            [
                (
                    "Vì sao Stage 3 (Table 4) KHÔNG phải bộ phát hiện mã độc?",
                    "Stage 3 dùng 75–77 đặc trưng AST + entropy + độ sâu cây (5-fold GroupKFold với Logistic Regression & Random Forest) chỉ để trả lời 'chuỗi này có bị làm rối không?', giúp giữ FPR thấp và tránh đẩy nhầm script sạch sang emulator. Nếu attacker viết lệnh độc KHÔNG làm rối, Stage 3 cho đi thẳng sang Stage 4b (OOA) để bắt theo hành vi.",
                ),
                (
                    "Vì sao phải có Stage 2 Health Gate ở Table 5?",
                    "Algorithm 1 chấm độ giống đa tập Ruzicka Jaccard (Node/Edge/Command/Member) giữa original.ps1 và *_deob.ps1 ngay trong RAM, kèm tỷ lệ Parse Valid và Latency (mốc < 500 ms/mẫu). Nếu S2–S4 có mức khôi phục Δ% < 1% từ nền < 50%, Health Gate tự bật STAGE2_DEOB_FAILED để không đổ lỗi nhầm từ khâu giải mã sang bộ phát hiện OOA.",
                ),
                (
                    "Stage 4b (OOA FP-Growth) bắt mã độc không làm rối ra sao & khi nào bị hụt?",
                    "Cách bắt: Khai phá luật kết hợp mục tiêu Obj='malicious' trên tập lệnh AST chuẩn hóa (commands) với confidence >= 0.90/0.95 (vd createdecryptor + get-wmiobject, loadwithpartialname + transformfinalblock) — bắt được cả payload chữ rõ không làm rối trong Event 4104.\n"
                    "Khi attacker chỉ gõ 1–2 lệnh ngắn giống Admin (Living-off-the-Land): Các lệnh đơn phổ thông (Get-Process, whoami, hoặc 1 dòng irm ... | iex giống cài choco/scoop) xuất hiện nhiều ở kho Benign nên FP-Growth tự loại để giữ FPR ~0%, hoặc xuất hiện < 3 lần ở tập train. Các ca hụt này được tách minh bạch thành 3 nhóm FN: Stage2/Decode lỗi, Staged cradle ngắn, và Thiếu luật OOA.",
                ),
            ],
            "bold bright_green",
        ),
        (
            "4. Ví dụ chạy trọn vẹn 1 chuỗi Event 4688 (Non-Staged) qua Track B",
            [
                (
                    "Bước 1 — Đầu vào Event 4688 (chỉ có command-line, không có file .ps1)",
                    "powershell.exe -NoP -W Hidden -Enc JABzAD0AWwBJAE8ALgBNAGUAbQBvAHIAeQBT... (hoặc bọc GZipStream+Base64+IEX).",
                ),
                (
                    "Bước 2 — Giải mã Tầng 1 tĩnh (cmdline_unwrap.py trong RAM)",
                    "Bóc tách cờ né tránh [nop, hidden, enc], giải mã Base64 UTF-16LE và giải nén GZipStream ngay trong RAM; gắn surface='cmdline_4688' và delivery='non_staged_encoded/compressed'.",
                ),
                (
                    "Bước 3 — Giải rối Tầng 2 trên VMware (deob_telemetry.ps1 --stdin)",
                    "Nếu chuỗi giải nén ra vẫn còn toán tử -f, [char], SecureString hoặc biến lồng, VMware đưa qua PowershellDeobfuscation.exe --stdin để khôi phục tiếp thành chuỗi lệnh rõ ràng (ghi độ trễ vào deob_telemetry_timings.csv).",
                ),
                (
                    "Bước 4 — Trích AST & Chấm Phát hiện OOA (Bảng 3C: Trước vs. Sau Unwrap)",
                    "Parser::ParseInput tạo cặp bản ghi 'raw' (Trước Unwrap) và 'unwrapped' (Sau Unwrap) ➔ Bảng 3C đo trực tiếp bước nhảy TPR trên bề mặt cmdline_4688 (vd 0.00% ➔ 7.69%+) với FPR = 0.00%.",
                ),
            ],
            "bold bright_white",
        ),
        (
            "5. Cơ sở khoa học & Nguồn gốc từng loại ngưỡng trong Pipeline (Paper vs. Repo)",
            [
                (
                    "Ngưỡng Table 4 (TPR >= 95%, FPR <= 2.0%, Cảnh báo > 10%)",
                    "Mốc bài báo CCS '19: Lấy sát kết quả công bố của Li et al. (TPR = 100.00%, FPR = 1.80% trên 12,310 mẫu Invoke-Obfuscation).\n"
                    "Ngưỡng kỹ thuật (> 10% FPR): Cảnh báo nội bộ khi bộ dữ liệu làm rối nhẹ hoặc thiếu đặc trưng 75–77. Lưu ý: extract_features.ps1 chỉ trích features.csv từ original.ps1 và S1..S4.ps1 (KHÔNG đọc *_deob.ps1), nên sửa bộ gỡ rối KHÔNG cần chạy lại Stage 3.",
                ),
                (
                    "Ngưỡng Table 5 (Sau gỡ >= 70%, Δ% >= +25%, Parse >= 95%, < 500ms, Health Gate)",
                    "Mốc bài báo CCS '19: Sau gỡ >= 70% tham chiếu kết quả ML.NET Table 5 (71.50%–85.20%, trung bình 79.70%); Độ trễ < 500 ms/mẫu lấy từ Figure 9.\n"
                    "Ngưỡng kỹ thuật Repo: Parse >= 95% bảo toàn cú pháp để extract_transactions.ps1 không rụng lệnh AST; Stage 2 Health Gate (báo STAGE2_DEOB_FAILED khi nền < 50% mà Δ% < 1%) giúp chặn tình trạng đổ lỗi Stage 2 sang OOA.",
                ),
                (
                    "Ngưỡng khai phá luật OOA (min_confidence 0.90/0.95, min_mal_support 0.03, max_len 3)",
                    "Cơ sở bài báo (Section 5.1): OOA buộc hậu tố Obj='malicious' và yêu cầu confidence rất cao (0.90 Track A; siết 0.95 ở Track B kèm nền benign mở rộng) để luật mang tính chữ ký hành vi, tránh cmdlet quản trị phổ thông gây báo nhầm (FPR ~ 0%).\n"
                    "Cơ sở toán học chống lệch lớp (Repo): Dùng min_mal_support = 0.03 (tối thiểu max(3%, 3 mẫu độc)) rồi quy đổi thành min_support toàn cục (~0.8%–1.1%) thay cho ngưỡng cố định 10% vốn làm mất hết luật ở tập Benign >> Malicious; max_len = 3 tránh overfit tập train.",
                ),
                (
                    "Cách khảo sát & hiệu chỉnh ngưỡng hợp lệ (Không nhìn tập Test)",
                    "Nguyên tắc ML chuẩn: Khai phá luật trên 'train' và quét (min_mal_support, min_confidence) trên tập 'val' để chọn điểm cân bằng Precision vs. Recall (hoặc tối đa hóa F1 val) rồi mới gộp train+val chấm 1 lần trên 'test'.\n"
                    "Thang đọc Table 6A/6C (FPR <= 1%, Precision >= 85%, TPR >= 75%, gắn nhãn <30đ): Là thước đo thực nghiệm tách kho (GroupSplit) của Repo để đọc nhanh độ an toàn SOC, độ phủ và cảnh báo cỡ mẫu nhỏ.",
                ),
            ],
            "bold bright_magenta",
        ),
    ]


def render_legend_sections(console, title: str, sections: List[Tuple[str, List[Tuple[str, str]], str]]) -> None:
    """Render colored legend sections cleanly with indented sub-bullets."""
    import re
    from rich.markup import escape as _esc
    from rich.padding import Padding
    from rich.text import Text

    console.print()
    console.print(f"[bold bright_white underline]{_esc(title)}[/]")
    for sec_title, items, sec_style in sections:
        console.print(f"\n[{sec_style}]{_esc(sec_title)}[/]")
        for idx, (term, desc) in enumerate(items):
            if "\n" in desc:
                console.print(f"  [{sec_style}]•[/] [bold white]{_esc(term)}[/]")
                for raw_line in desc.splitlines():
                    sub = raw_line.strip()
                    if not sub:
                        continue
                    m_lbl = None if sub.startswith("http") else re.match(r"^([^:\n]{2,44}):\s+(.+)$", sub)
                    if m_lbl:
                        k, v = m_lbl.group(1), m_lbl.group(2)
                        markup = f"[{sec_style}]›[/] [bold cyan]{_esc(k.strip())}:[/] {_esc(v.strip())}"
                    else:
                        markup = f"[{sec_style}]›[/] {_esc(sub)}"
                    console.print(Padding(Text.from_markup(markup), (0, 0, 0, 4)))
                if idx < len(items) - 1:
                    console.print()
            else:
                markup = f"[{sec_style}]•[/] [bold white]{_esc(term)}:[/] {_esc(desc)}"
                console.print(Padding(Text.from_markup(markup), (0, 0, 0, 2)))
    console.print()


def render_threshold_notes(console, items: List[Tuple[str, str]], bottom_blank: bool = True) -> None:
    """Render aligned per-metric threshold notes cleanly beneath a Rich table."""
    from rich.markup import escape as _esc
    from rich.padding import Padding
    from rich.text import Text

    if not items:
        return
    width = min(18, max(len(k) for k, _ in items))
    for label, text in items:
        markup = f"[cyan]›[/] [bold white]{_esc(label.ljust(width))}:[/] {text}"
        console.print(Padding(Text.from_markup(markup), (0, 0, 0, 2)))
    if bottom_blank:
        console.print()


def render_flow_diagram(console) -> int:
    """Render responsive 2D left-to-right & top-to-bottom workflow diagram for Light-Weight."""
    from rich import box
    from rich.panel import Panel

    cur_w = console.width or 80

    # Wide 2D diagram (116 chars exact uniform outer width, requires >= 120 cols terminal)
    diagram_wide = [
        "[bright_white]┌──────────────────────────────────────────────────────────────────────────────────────────────────────────────────┐[/]",
        "[bright_white]│  QUY TRÌNH LIGHT-WEIGHT 2 TRACK: TÁI LẬP CCS '19 (TRACK A) + THỰC CHIẾN FILELESS & NON-STAGED (TRACK B)          │[/]",
        "[bright_white]│  • Bảo mật 2 vùng: Mọi thao tác thu mẫu độc / làm rối / C# Emulation chạy TRONG VMWARE  |  Host chỉ chấm SẠCH    │[/]",
        "[bright_white]└────────────────────────────────────────────────────────┬─────────────────────────────────────────────────────────┘[/]",
        "                                                         [dim]│ (scripts + src + C# Engine PowershellDeobfuscation.exe)[/]",
        "[cyan]┌────────────────────────────────────────────────────────▼─────────────────────────────────────────────────────────┐[/]",
        "[cyan]│ BƯỚC 1 · HOST KHỞI TẠO & CẦU NỐI (cli.py)                                                                        │[/]",
        "[cyan]│  ┌──────────────────────────────┐     ┌────────────────────────────────────────────────────────────────────────┐ │[/]",
        "[cyan]│  │ pack-vm (vm_pilot_package)   │────▶│ serve (HTTP 2 chiều 192.168.200.1:8080)                                │ │[/]",
        "[cyan]│  │ • Vào: scripts + src + C#    │     │ • Vào: GET /vm_pilot_package.zip (vào VM)                              │ │[/]",
        "[cyan]│  │ • Ra : vm_pilot_package.zip  │     │ • Ra : POST /upload (nhận host_artifacts.zip SẠCH về Host)             │ │[/]",
        "[cyan]│  └──────────────────────────────┘     └───────────────────────────────────┬────────────────────────────────────┘ │[/]",
        "[cyan]└───────────────────────────────────────────────────────────────────────────┼──────────────────────────────────────┘[/]",
        "                                                                            [dim]│ (vm_pilot_package.zip ➔ Win10-Lab)[/]",
        "[yellow]┌───────────────────────────────────────────────────────────────────────────▼──────────────────────────────────────┐[/]",
        "[yellow]│ BƯỚC 2 · VMWARE WIN10-LAB CÁCH LY  ·  Khởi động: Test-VmEnvironment [C] (auto-pip requests/tqdm, C#, Defender)   │[/]",
        "[yellow]│                                                                                                                  │[/]",
        "[yellow]│ [TRACK A · Tái lập CCS '19 (.ps1 + S1–S4)]                                                                       │[/]",
        "[yellow]│  • Đầu vào: Kho .ps1 GitHub Benign + PowerSploit/Empire/Nishang/mpsd/Fa2y | Ra: features + zip + timings + split │[/]",
        "[yellow]│  ┌──────────────────┐   ┌───────────────────┐   ┌─────────────────┐   ┌──────────────────┐   ┌─────────────────┐ │[/]",
        "[yellow]│  │ [1] Collect      │──▶│ [2] Clean & Split │──▶│ [3a] Obfuscate  │──▶│ [3b] C# Deob     │──▶│ [4a] Features   │ │[/]",
        "[yellow]│  │ • Xử lý: cào zip │   │ • AST+SHA256 dedup│   │ • Xử lý: S1..S4 │   │ • Post-Order AST │   │ • Script2Vector │ │[/]",
        "[yellow]│  │ • Ra: *_raw/*.ps1│   │ • Ra: splits+ratio│   │ • Ra: S*.ps1    │   │ • Ra: *_deob+ms  │   │ • Ra:features   │ │[/]",
        "[yellow]│  └──────────────────┘   └───────────────────┘   └─────────────────┘   └────────┬─────────┘   └────────┬────────┘ │[/]",
        "[yellow]│                                                                                │ *_deob + zip         │          │[/]",
        "[yellow]│ [TRACK B · Fileless & Non-Staged Telemetry (Không file .ps1)]                  │ (vào RAM ParseInput) │          │[/]",
        "[yellow]│  • Đầu vào: Atomic YAML + CI Workflows + EVTX 4104/4688 + splits/ | Ra: telemetry_corpus.jsonl + timings_b.csv   │[/]",
        "[yellow]│  ┌──────────────────┐   ┌───────────────────┐   ┌───────────────────┐          │                      │          │[/]",
        "[yellow]│  │ [1] Collect      │──▶│ [2] Telemetry     │──▶│ [3a] Tầng 1 Tĩnh  │          │                      │          │[/]",
        "[yellow]│  │ • Atomic + CI    │   │ • collect_tel.py  │   │ • cmdline_unwrap  │          │                      │          │[/]",
        "[yellow]│  │ • Ra: nguồn JSONL│   │ • Ra: 4688/4104   │   │ • Ra: decoded+cờ  │          │                      │          │[/]",
        "[yellow]│  └──────────────────┘   └───────────────────┘   └─────────┬─────────┘          │                      │          │[/]",
        "[yellow]│                                                           │ (mẫu còn -f / \\[char] / SecureString)      │          │[/]",
        "[yellow]│                                                           ▼                    │                      │          │[/]",
        "[yellow]│                                                 ┌─────────┴─────────────┐      │                      │          │[/]",
        "[yellow]│                                                 │ [3b] Tầng 2 VM C#     │      │                      │          │[/]",
        "[yellow]│                                                 │ • Vào: decoded_script │      │                      │          │[/]",
        "[yellow]│                                                 │ • Xử lý: C# --stdin   │      │                      │          │[/]",
        "[yellow]│                                                 │ • Ra: deob_script+ms  │      │                      │          │[/]",
        "[yellow]│                                                 └─────────┬─────────────┘      │                      │          │[/]",
        "[yellow]│                                                           ▼                    ▼                      │          │[/]",
        "[yellow]│  ┌────────────────────────────────────────────────────────┴────────────────────┴──────────────────┐   │          │[/]",
        "[yellow]│  │ [4b] extract_transactions.ps1 (Parser::ParseInput trong RAM — gộp Track A + Track B)           │   │          │[/]",
        "[yellow]│  │ • Đầu vào: Track A (splits + S1..S4/*_deob) + Track B (telemetry_corpus.jsonl: raw & unwrapped)│   │          │[/]",
        "[yellow]│  │ • Đầu ra : transactions.json (chỉ chứa tập lệnh AST chuẩn hóa + cli_flags, không payload thô)  │   │          │[/]",
        "[yellow]│  └────────────────────────────────────────────────────────┬───────────────────────────────────────┘   │          │[/]",
        "[yellow]│                                                           ▼                                           ▼          │[/]",
        "[yellow]│  ┌────────────────────────────────────────────────────────┴───────────────────────────────────────────┴────────┐ │[/]",
        "[yellow]│  │ [5] POST /upload host_artifacts.zip ➔ Host                                                                  │ │[/]",
        "[yellow]│  │ • Gửi đi : features.csv, obfuscated_results.zip, transactions.json, timings, split_ratios.json, *_CARD.md   │ │[/]",
        "[yellow]│  │ • Giữ VM : telemetry_corpus.jsonl, malicious_raw/, splits/malicious (CHẶN không đẩy mã độc trần về Host)    │ │[/]",
        "[yellow]│  └───────────┬───────────────────────────────────────┬───────────────────────────────────────┬─────────────────┘ │[/]",
        "[yellow]└──────────────┼───────────────────────────────────────┼───────────────────────────────────────┼───────────────────┘[/]",
        "               [dim]│ features.csv                          │ obfuscated_results.zip + ms           │ transactions.json[/]",
        "               [dim]▼                                       ▼                                       ▼[/]",
        "[magenta]┌──────────────┴──────────────────┐[/]  [bright_cyan]┌─────────────────┴──────────────────┐[/]  [green]┌─────────────────┴───────────────────┐[/]",
        "[magenta]│ BƯỚC 3a · STAGE 3 (TABLE 4)     │[/]  [bright_cyan]│ BƯỚC 3b · STAGE 4a (TABLE 5)       │[/]  [green]│ BƯỚC 3c · STAGE 4b · OOA (T6A & T6C)│[/]",
        "[magenta]│ • Vào  : features.csv (Track A) │[/]  [bright_cyan]│ • Vào  : obfuscated.zip + timings  │[/]  [green]│ • Vào  : transactions.json (A & B)  │[/]",
        "[magenta]│ • Xử lý: GroupKFold (LR + RF)   │[/]  [bright_cyan]│ • Xử lý: AST Sim RAM + HealthGate  │[/]  [green]│ • Xử lý: FP-Growth (conf ≥ 0.90/95) │[/]",
        "[magenta]│ • Đích : Lọc Rối(1) vs Sạch(0)  │[/]  [bright_cyan]│ • Đo   : Trước/Sau, Parse%, Latency│[/]  [green]│ • Chấm : T6A (S1–S4) & T6C (4688/41)│[/]",
        "[magenta]│ • Ra   : table4.json + weights  │[/]  [bright_cyan]│ • Ra   : table5_similarity.json    │[/]  [green]│ • Ra   : table6_rules + FN Taxonomy │[/]",
        "[magenta]└──────────────┬──────────────────┘[/]  [bright_cyan]└─────────────────┬──────────────────┘[/]  [green]└─────────────────┬───────────────────┘[/]",
        "               [dim]└───────────────────────────────────────┼───────────────────────────────────────┘[/]",
        "                                                       [dim]│ (table4/5/6.json + detection_report.json + cards)[/]",
        "[bold green]┌──────────────────────────────────────────────────────▼───────────────────────────────────────────────────────────┐[/]",
        "[bold green]│ BƯỚC 4 · BÁO CÁO & HỒ SƠ DỮ LIỆU TRÊN HOST                                                                       │[/]",
        "[bold green]│  • Đầu vào: table4/5/6, detection_report.json, features.csv, manifests, transactions.json, split_ratios.json     │[/]",
        "[bold green]│  • Đầu ra : report (Bảng 0, 1, 2, 3A/3B, 3C + EXPERIMENT_REPORT.md + results/runs/) | profile (Hồ sơ Track A+B)  │[/]",
        "[bold green]└──────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘[/]",
    ]

    # Compact layout (< 120 cols): 71-col outer width so borders & arrows never wrap in 80-col terminals
    diagram_compact = [
        "[bright_white]┌─────────────────────────────────────────────────────────────────────┐[/]",
        "[bright_white]│ QUY TRÌNH 2 TRACK: TÁI LẬP CCS '19 (TRACK A) + FILELESS (TRACK B)   │[/]",
        "[bright_white]│ • Thu mẫu/Làm rối/Emulation ở VMWARE | Host chỉ nhận & chấm SẠCH    │[/]",
        "[bright_white]└──────────────────────────────────┬──────────────────────────────────┘[/]",
        "                                   [dim]│ (scripts + src + C# Engine)[/]",
        "[cyan]┌──────────────────────────────────▼──────────────────────────────────┐[/]",
        "[cyan]│ BƯỚC 1 (HOST) · pack-vm ➔ serve (http://192.168.200.1:8080)         │[/]",
        "[cyan]│ • Vào: scripts/ + src/ + exe | Ra: vm_pilot_package.zip ⇄ /upload   │[/]",
        "[cyan]└──────────────────────────────────┬──────────────────────────────────┘[/]",
        "                                   [dim]│ (vm_pilot_package.zip ➔ Win10-Lab)[/]",
        "[yellow]┌──────────────────────────────────▼──────────────────────────────────┐[/]",
        "[yellow]│ BƯỚC 2 (VMWARE) · Test-VmEnvironment [C] (auto-pip, C#, Defender)   │[/]",
        "[yellow]│ • TRACK A (CCS '19 .ps1 + S1..S4):                                  │[/]",
        "[yellow]│   Vào: .ps1 Benign/Mal | Xử lý: clean➔split➔S1..S4➔C# deob_batch    │[/]",
        "[yellow]│   Ra : obfuscated_results.zip + features.csv + timings + split_ratio│[/]",
        "[yellow]│ • TRACK B (Fileless 4688/4104):                                     │[/]",
        "[yellow]│   Vào: Atomic+CI/EVTX+splits | Xử lý: unwrap Tầng1 ➔ C# --stdin T2  │[/]",
        "[yellow]│   Ra : telemetry_corpus.jsonl (giữ trên VM) + deob_telemetry_timings│[/]",
        "[yellow]│ • HỘI TỤ RAM & ĐẨY SẠCH:                                            │[/]",
        "[yellow]│   Vào: A+B ➔ extract_transactions (ParseInput RAM)                  │[/]",
        "[yellow]│   Ra : POST /upload (features, zip, tx.json, cards; CẤM mã độc thô) │[/]",
        "[yellow]└─────────┬────────────────────────┬───────────────────────┬──────────┘[/]",
        "          [dim]│ features.csv           │ obfuscated.zip        │ tx.json[/]",
        "          [dim]▼                        ▼                       ▼[/]",
        "[magenta]┌─────────┴──────────┐[/]  [bright_cyan]┌──────────┴──────────┐[/]  [green]┌─────────┴──────────┐[/]",
        "[magenta]│ BƯỚC 3a · STAGE 3  │[/]  [bright_cyan]│ BƯỚC 3b · STAGE 4a  │[/]  [green]│ BƯỚC 3c · STAGE 4b │[/]",
        "[magenta]│ • Vào: features.csv│[/]  [bright_cyan]│ • Vào: obf.zip + ms │[/]  [green]│ • Vào: tx.json(A+B)│[/]",
        "[magenta]│ • Làm: LR+RF KFold │[/]  [bright_cyan]│ • Làm: AST + Health │[/]  [green]│ • Làm: FP-Growth   │[/]",
        "[magenta]│ • Ra : table4+wghts│[/]  [bright_cyan]│ • Ra : table5_sim   │[/]  [green]│ • Ra : T6A+T6C + FN│[/]",
        "[magenta]└─────────┬──────────┘[/]  [bright_cyan]└──────────┬──────────┘[/]  [green]└─────────┬──────────┘[/]",
        "          [dim]└────────────────────────┼───────────────────────┘[/]",
        "                                   [dim]│ (table4/5/6 + report.json + cards)[/]",
        "[bold green]┌──────────────────────────────────▼──────────────────────────────────┐[/]",
        "[bold green]│ BƯỚC 4 (HOST) · report & profile                                    │[/]",
        "[bold green]│ • Vào: table4/5/6, manifests, transactions.json, split_ratios.json  │[/]",
        "[bold green]│ • Ra : Bảng 0, 1, 2, 3A/3B, 3C + EXPERIMENT_REPORT.md + profile     │[/]",
        "[bold green]└─────────────────────────────────────────────────────────────────────┘[/]",
    ]

    diagram_lines = diagram_wide if cur_w >= 120 else diagram_compact
    notes = [
        "• Track A (Paper Core CCS '19) chấm đủ Table 4 (Rối/Sạch), Table 5 (AST Sim) & Table 6A (OOA); Track B (Repo bổ sung Fileless 4688/4104) dùng giải mã 2 tầng làm tiền đề để chấm Phát hiện OOA ở Table 6C (không vào Table 5).",
        "• Track B KHÔNG đẩy telemetry_corpus.jsonl về Host khi chạy trên VMware: Host chỉ nhận transactions.json (tên lệnh AST) & TELEMETRY_CARD.md.",
        "• Stage 2 Health Gate cảnh báo ngay nếu S2–S4 khôi phục ~0%; lệnh 'profile' giúp xem chi tiết kiểu file, nguồn repo và đặc tính mẫu.",
    ]

    body = "\n".join(diagram_lines) + "\n\n[dim]" + "\n".join(notes) + "[/]"
    console.print()
    console.print(Panel(
        body,
        title="[bold cyan]SƠ ĐỒ QUY TRÌNH TOÀN DIỆN LIGHT-WEIGHT (TRACK A: CCS '19 · TRACK B: FILELESS/NON-STAGED)[/]",
        border_style="cyan",
        box=box.ROUNDED,
        padding=(0, 1),
    ))
    render_legend_sections(console, "GIẢI THÍCH CHI TIẾT CƠ CHẾ PIPELINE", get_flow_detail_sections())
    render_legend_sections(console, "CHÚ GIẢI ĐỌC BẢNG SỐ LIỆU & NGƯỠNG KẾT QUẢ (TABLE 4, 5, 6)", get_report_legend_sections())
    return 0
