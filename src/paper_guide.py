"""
paper_guide.py: Paper-aligned flow diagram, obfuscation/metric glossaries,
and result-reading legends for Light-Weight PowerShell Framework (Li et al., CCS '19).
"""
from typing import List, Tuple


def get_report_legend_sections() -> List[Tuple[str, List[Tuple[str, str]], str]]:
    """Return structured Vietnamese glossary & threshold sections for Table 4, 5, and 6."""
    return [
        (
            "1. Cách đọc nhanh 4 bảng kết quả & phân biệt 2 bài toán cốt lõi",
            [
                (
                    "Bảng 0 (Tổng quan dữ liệu)",
                    "Ma trận 2×2: Benign/Malicious × Full Scripts/Execution One-liners, tách theo GitHub Repo (GroupKFold) để train/val không trùng kho mã nguồn với tập test.",
                ),
                (
                    "Bảng 1 / Table 4 (Phân loại Sạch vs Làm rối — KHÔNG phải bắt mã độc)",
                    "Mục tiêu: Lọc nhánh xem script nào bị làm rối (nhãn 1) để chỉ đưa phần đó qua bộ giải mã C#, giữ script sạch (nhãn 0) đi thẳng.\n"
                    "Ngưỡng đọc tốt: TPR (Recall) càng gần 100% càng tốt (không bỏ sót script rối); FPR càng thấp càng tốt (bài báo đạt 1.80% nhờ kiểm chứng emulation; nếu FPR cao tức là phân loại nhầm script sạch sang giải mã).",
                ),
                (
                    "Bảng 2 / Table 5 (Algorithm 1 — Độ tương đồng AST Trước ➔ Sau gỡ)",
                    "Thước đo: Đo mức giống nhau cấu trúc cây cú pháp AST (0%..100%) so với bản gốc original.ps1 trên 4 kịch bản S1_token, S2_encoding, S3_launcher, S4_multilayer.\n"
                    "Cách đọc: So cột 'Trước gỡ', 'Sau gỡ' và 'Mức khôi phục (Δ%)'. Parse hợp lệ gần 100% nghĩa là code sau gỡ còn chạy/parse AST chuẩn; S2–S4 trên Host dùng C# Heuristic (chưa có model ML.NET nên thấp hơn mốc 79.70% của paper).",
                ),
                (
                    "Bảng 3A & 3B / Table 6 (FP-Growth OOA — Phát hiện mã độc ngữ nghĩa)",
                    "Cách khai phá: Tự động rút luật kết hợp Order-Of-Action (confidence >= 0.90, ngưỡng support co giãn theo tỷ lệ lớp độc) từ tập train/val, sau đó test độc lập trên test_clean + deob_unseen.\n"
                    "Bẫy mất cân bằng (Imbalanced Trap): Nếu tập test có nhiều mẫu lành hơn mẫu độc (vd 7:1), Precision cao & FPR thấp (< 1%) vẫn có thể đi kèm Accuracy ~88% dù F1 thấp nếu TPR chưa cao — luôn đối chiếu thêm dòng 'Tập con cân bằng 1:1'.",
                ),
            ],
            "bold bright_green",
        ),
        (
            "2. Giải thích các chỉ số & cột kỹ thuật (Glossary)",
            [
                (
                    "TPR (Recall) & FPR",
                    "TPR = TP / (TP + FN) (tỷ lệ bắt đúng dương tính). FPR = FP / (FP + TN) (tỷ lệ báo nhầm âm tính thành dương tính).",
                ),
                (
                    "Precision, F1-Score & Accuracy",
                    "Precision = TP / (TP + FP) (độ tin cậy khi báo dương). F1 = trung bình điều hòa Precision & Recall (rất nhạy khi dữ liệu lệch). Accuracy dễ bị thổi phồng khi lớp Lành chiếm đa số.",
                ),
                (
                    "GroupKFold theo Repository",
                    "Toàn bộ script cùng 1 kho GitHub phải nằm chung một fold khi cross-validation — chặn rò rỉ style tác giả giữa train và test.",
                ),
                (
                    "Archive Snapshots (results/runs/) vs Active Workspace (results/evaluation/)",
                    "Workspace evaluation/ giữ kết quả lần chạy hiện tại; mỗi khi detect xong (hoặc chọn snapshot), kết quả hoàn chỉnh được lưu thành một Archive Snapshot riêng theo Ngày-Giờ để so sánh mà không ghi đè mất lịch sử.",
                ),
            ],
            "bold bright_cyan",
        ),
    ]


def get_flow_detail_sections() -> List[Tuple[str, List[Tuple[str, str]], str]]:
    """Return paper-aligned deep mechanism & concrete walkthrough sections below the 2D Light-Weight diagram."""
    return [
        (
            "1. Trong từng Stage: AI / Công cụ đổi CÁI GÌ ➔ Ra file GÌ?",
            [
                (
                    "Stage 1 (Host — collect ➔ clean ➔ split)",
                    "Ai chạy: Script Python + PowerShell 5.1 AST parser cục bộ.\n"
                    "Xử lý gì: Cào repo benign & malware corpus (PowerSploit, Empire, Nishang...), lọc 6 tầng cú pháp & khử trùng lặp SHA-256/AST.\n"
                    "Sinh ra gì: Kho 2×2 (Lành/Độc × Full Script/One-liner) + chia GroupKFold theo Repo (train/val/test/pilot) trong data/splits/.",
                ),
                (
                    "Stage 2 (VMware Win10-Lab — pack-vm ➔ serve ➔ vm_cli)",
                    "Ai chạy: Máy ảo Windows 10 (Invoke-Obfuscation + PowershellDeobfuscation.exe C# Bottom-Up).\n"
                    "Xử lý gì: Giữ nhánh gốc S0 đối chứng; biến hình tập pilot qua 4 kịch bản làm rối (S1 Token, S2 Encoding, S3 Launcher, S4 Multi-Layer) rồi dùng C# gỡ ngược AST thành *_deob.ps1.\n"
                    "Sinh ra gì: Nén mã độc an toàn vào data/obfuscated_results.zip + xuất 2 bảng sạch là data/features.csv (71 đặc trưng AST) và results/vm_pulled/transactions.json (chuỗi lệnh AST).",
                ),
                (
                    "Stage 3 (Host/Kaggle — train ➔ Table 4 Classifier)",
                    "Ai chạy: Logistic Regression (+ Random Forest) trên 71 đặc trưng AST trong features.csv.\n"
                    "Mục tiêu: PHÂN BIỆT RỐI VS SẠCH (nhãn 1=Rối, 0=Sạch) — KHÔNG phải phát hiện mã độc. Đóng vai trò cổng lọc nhanh để chỉ đưa script rối sang giải mã C#, tiết kiệm chi phí.\n"
                    "Sinh ra gì: table4_results.json và trọng số bộ phân loại lr_weights.json.",
                ),
                (
                    "Stage 4a (Host — detect ➔ Table 5 Algorithm 1)",
                    "Ai chạy: Trình phân tích AST Algorithm 1 đọc trực tiếp cặp (original.ps1, *_deob.ps1) TRONG RAM từ obfuscated_results.zip.\n"
                    "Mục tiêu: Đo mức khôi phục cấu trúc cây AST (%) trước khi gỡ vs sau khi C# gỡ trên từng lớp S1–S4 và tỷ lệ Parse Valid.\n"
                    "Sinh ra gì: table5_similarity.json.",
                ),
                (
                    "Stage 4b (Host — detect ➔ Table 6 FP-Growth OOA)",
                    "Ai chạy: Thuật toán khai phá luật kết hợp FP-Growth (ngưỡng confidence ≥ 0.90) trên transactions.json.\n"
                    "Mục tiêu: PHÁT HIỆN MÃ ĐỘC thực sự dựa trên tổ hợp lệnh đặc trưng (Order-Of-Action); train luật trên tập train/val tách kho rồi kiểm thử độc lập trên nhánh test gốc + biến thể S1–S4 đã giải rối.\n"
                    "Sinh ra gì: table6_rules.json, detection_report.json và lưu Archive Snapshot vào results/runs/<ngày-giờ>/.",
                ),
            ],
            "bold bright_green",
        ),
        (
            "2. Ví dụ 1 script đi trọn pipeline (Từ làm rối ➔ gỡ rối ➔ bắt mã độc)",
            [
                (
                    "Bước 1 — Script gốc [S0] & Làm rối [S2/S4]",
                    "Script độc gốc (original.ps1): chứa lệnh tải payload 'IEX (New-Object Net.WebClient).DownloadString(...)'.\n"
                    "Sang Stage 2 (VMware): Invoke-Obfuscation bọc thành S2 ('-f' ghép chuỗi & [char]) hoặc S4 đa tầng ➔ chữ ký tĩnh thông thường bị mù hoàn toàn.",
                ),
                (
                    "Bước 2 — Cổng gác Stage 3 (LR Table 4) & Gỡ AST C#",
                    "Trích 71 đặc trưng AST (mật độ ngoặc, backtick, string concat, entropy...): Stage 3 chấm script rối = 1 ➔ chuyển vào PowershellDeobfuscation.exe.\n"
                    "Bộ gỡ C# rút gọn biểu thức từ nhánh lá lên gốc (Bottom-Up AST), khôi phục lại lời gọi Invoke-Expression & URL rõ nghĩa trong *_deob.ps1.",
                ),
                (
                    "Bước 3 — Chấm phục hồi (T5) & Bắt mã độc OOA (T6)",
                    "Algorithm 1 (Table 5) đối chiếu AST sau gỡ với original.ps1 (vd S1 phục hồi >90%, S2–S4 phục hồi cấu trúc lệnh cốt lõi).\n"
                    "FP-Growth (Table 6) trích các lệnh AST từ bản sau gỡ; chỉ cần khớp một luật OOA nhạy cao (vd {WebClient, DownloadString, IEX} ➔ Malicious) là kết luận ĐỘC HẠI.",
                ),
            ],
            "bold bright_yellow",
        ),
        (
            "3. Tại sao phải tách Host ⇄ VMware & chú ý bảo toàn dữ liệu",
            [
                (
                    "An toàn tuyệt đối cho máy Host",
                    "Toàn bộ quá trình tạo & giải rối mã độc chạy trong VMware Win10-Lab (pack-vm ➔ serve qua 192.168.200.1:8080); khi về Host, Table 5 đọc zip trực tiếp trên RAM nên Windows Defender không xóa nhầm mẫu.",
                ),
                (
                    "Đối chiếu Toàn tập vs Tập con cân bằng 1:1 (Table 6)",
                    "Vì kho test thực tế thường có số mẫu Lành nhiều hơn Độc, report in song song 2 dòng: Toàn tập tách kho & Tập con cân bằng 1:1 (theo chuẩn 75/75 bài báo) để đánh giá công bằng không bị nhiễu Accuracy.",
                ),
                (
                    "Chống trùng & giữ lịch sử Snapshot",
                    "Nếu đổi dữ liệu Stage 1–2 hoặc config mới, status/check tự động gắn STALE từ giai đoạn tương ứng trở xuống; các lần chạy hoàn chỉnh được lưu riêng trong results/runs/.",
                ),
            ],
            "bold bright_cyan",
        ),
    ]


def render_legend_sections(console, title: str, sections: List[Tuple[str, List[Tuple[str, str]], str]]) -> None:
    """Render colored legend sections cleanly with indented sub-bullets."""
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
                    if ":" in sub and not sub.startswith("http"):
                        k, v = sub.split(":", 1)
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
    """Render 2D color-coded dataflow diagram & paper mechanism guide for Light-Weight."""
    from rich import box
    from rich.panel import Panel

    diagram_lines = [
        "[bright_white]┌────────────────────────────────────────────────────────────────────────┐[/]",
        "[bright_white]│ MỤC TIÊU (CCS '19): Gỡ rối nhẹ AST PowerShell ➔ Phân loại ➔ Luật OOA   │[/]",
        "[bright_white]│ • Lành & Độc (Full/One-liner) ➔ Làm rối S1–S4 ➔ Gỡ C# ➔ Bắt mã độc     │[/]",
        "[bright_white]└──┬─────────────────────────────────────────────────────────────────────┘[/]",
        "   [dim]│ (Host: collect ➔ clean 6 tầng AST ➔ split GroupKFold theo Repo)[/]",
        "   [dim]▼[/]",
        "[cyan]┌────────────────────────────────────────────────────────────────────────┐[/]",
        "[cyan]│ STAGE 1 · CHUẨN HÓA DỮ LIỆU 2×2 TRÊN HOST (data/ + data/splits/)       │[/]",
        "[cyan]│ • Input : GitHub Benign + Malicious Corpus (PowerSploit, Empire...)    │[/]",
        "[cyan]│ • Output: manifest_clean.jsonl ➔ train / val / test / pilot (.ps1)     │[/]",
        "[cyan]└──────────────────────────┬─────────────────────────────────────────────┘[/]",
        "                           [dim]│ pack-vm (vm_pilot_package.zip) ➔ serve[/]",
        "                           [dim]▼[/]",
        "[yellow]┌────────────────────────────────────────────────────────────────────────┐[/]",
        "[yellow]│ STAGE 2 · VMWARE WIN10-LAB CÁCH LY (vm_cli.ps1 — An toàn cho Host)     │[/]",
        "[yellow]│ ┌─────────────────────┐   ┌──────────────────┐   ┌───────────────────┐ │[/]",
        "[yellow]│ │[S0] Pilot gốc       │──▶│[S1..S4] Làm rối  │──▶│C# Deob (BottomUp) │ │[/]",
        "[yellow]│ │(original.ps1 Lành/Đ)│   │Invoke-Obfuscation│   │ra *_deob.ps1      │ │[/]",
        "[yellow]│ └──────────┬──────────┘   └──────────────────┘   └─────────┬─────────┘ │[/]",
        "[yellow]│            └────────────────────────┬──────────────────────┘           │[/]",
        "[yellow]│ • POST /upload Host: zip + features.csv (71 AST) + transactions.json   │[/]",
        "[yellow]└─────────┬────────────────────────┬─────────────────────────┬───────────┘[/]",
        "          [dim]│ [Nhánh A]              │ [Nhánh B]               │ [Nhánh C][/]",
        "          [dim]│ features.csv(71 AST) │ obfuscated_results.zip  │ transactions[/]",
        "          [dim]│ (Kaggle Cloud/Host)  │ (đọc thẳng trong RAM)   │ (tr/te/S*)[/]",
        "          [dim]▼                        ▼                         ▼[/]",
        "[magenta]┌────────────────────┐[/]  [bright_cyan]┌──────────────────────┐[/]  [green]┌──────────────────────┐[/]",
        "[magenta]│STAGE 3·PHÂN LOẠI T4│[/]  [bright_cyan]│STAGE 4a·AST SIM (T5) │[/]  [green]│STAGE 4b·OOA (T6)     │[/]",
        "[magenta]│• LR (+RF) KFold    │[/][dim]─▶[/][bright_cyan]│• Algorithm 1 so khớp │[/]  [green]│• FP-Growth (conf≥.9) │[/]",
        "[magenta]│• Lọc Rối(1)/Sạch(0)│[/]  [bright_cyan]│  original vs *_deob  │[/]  [green]│• Train luật➔Test độc │[/]",
        "[magenta]│• lr_weights.json   │[/]  [bright_cyan]│• table5_sim.json     │[/]  [green]│• table6_rules.json   │[/]",
        "[magenta]└─────────┬──────────┘[/]  [bright_cyan]└──────────┬───────────┘[/]  [green]└──────────┬───────────┘[/]",
        "          [dim]└────────────────────────┴─────────────────────────┘[/]",
        "                                   [dim]▼[/]",
        "        [bold green]results/evaluation/ (Active)  ⇄  results/runs/<ngày-giờ>/[/]",
    ]
    notes = [
        "• Vai trò 3 bảng: Table 4 = lọc nhánh Rối/Sạch (trước khi gỡ); Table 5 = đo % phục hồi cây AST; Table 6 = bắt Mã độc OOA.",
        "• Hai luồng test ở Table 6: nhánh script gốc (test_clean) + nhánh biến thể S1–S4 đã giải rối (deob_unseen) — cả 2 tách kho.",
        "• Cách ly bảo mật: Mã độc PowerShell chỉ thực thi trong VMware Win10-Lab; trên Host chỉ đọc zip trong RAM, không giải nén ra đĩa.",
    ]

    body = "\n".join(diagram_lines) + "\n\n[dim]" + "\n".join(notes) + "[/]"
    console.print()
    console.print(Panel(
        body,
        title="[bold cyan]SƠ ĐỒ LUỒNG DỮ LIỆU & CƠ CHẾ LIGHT-WEIGHT (LI ET AL., CCS '19)[/]",
        border_style="cyan",
        box=box.ROUNDED,
        padding=(0, 1),
    ))
    render_legend_sections(console, "GIẢI THÍCH CHI TIẾT CƠ CHẾ PIPELINE", get_flow_detail_sections())
    render_legend_sections(console, "CHÚ GIẢI ĐỌC BẢNG SỐ LIỆU & NGƯỠNG KẾT QUẢ (TABLE 4, 5, 6)", get_report_legend_sections())
    return 0
