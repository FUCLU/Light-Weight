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
    """Return deep paper-mechanism sections displayed below the 2D Light-Weight dataflow diagram."""
    return [
        (
            "1. Ma trận 2×2 & 4 kịch bản làm rối Invoke-Obfuscation (Stage 1 ➔ Stage 2)",
            [
                (
                    "Lành vs Độc & Full Script vs One-liner",
                    "Dữ liệu được chuẩn hóa thành 2×2 nhánh trong data/{benign,malicious}/{full_scripts,execution_oneliners} sau lọc 6 tầng AST tĩnh & loại trùng SHA-256/AST.",
                ),
                (
                    "S1_token (Token-level)",
                    "Chèn ký tự thoát backtick (`), ghép chuỗi và đổi hoa-thường tên lệnh/tham số.",
                ),
                (
                    "S2_encoding (Encoding)",
                    "Biến đổi chuỗi lệnh qua toán tử format (-f), mảng [char], Base64 hoặc XOR/ASCII.",
                ),
                (
                    "S3_launcher (Launcher / Wrapping)",
                    "Bọc payload bằng Invoke-Expression (IEX), đọc biến môi trường/Get-Variable (gV) hoặc pipe cmd/stdin.",
                ),
                (
                    "S4_multilayer (Đa tầng lồng nhau)",
                    "Kết hợp nhiều lớp S1–S3 chồng lên nhau; C# Engine phải giải nén từng lớp theo thứ tự Bottom-Up trên cây AST.",
                ),
            ],
            "bold bright_green",
        ),
        (
            "2. Cầu nối Host ⇄ VMware Win10-Lab (Tại sao Stage 2 chạy trong máy ảo?)",
            [
                (
                    "Cách ly an toàn mã độc PowerShell",
                    "Stage 2 chạy Invoke-Obfuscation & PowerShell 5.1 AST trên cả script độc hại (PowerSploit, Empire, Nishang...). Thực thi trong Win10-Lab qua HTTP bridge (pack-vm ➔ serve) giúp bảo vệ tuyệt đối máy Host.",
                ),
                (
                    "Đóng gói an toàn khi kéo về Host",
                    "Các file đã làm rối/giải rối được nén nguyên trong data/obfuscated_results.zip (khi chạy Table 5 trên Host chỉ đọc trực tiếp trong RAM mà không bung file độc ra ổ đĩa), kèm 2 file sạch là features.csv và transactions.json.",
                ),
            ],
            "bold bright_yellow",
        ),
        (
            "3. Huấn luyện Stage 3 (Host hoặc Kaggle Cloud) & Đánh giá Stage 4",
            [
                (
                    "Kaggle Cloud Bridge (manage_kaggle.py)",
                    "Khi đẩy lên Kaggle bằng '6 train', hệ thống tự tách metadata cá nhân sang notebooks/.kaggle_build/ và notebooks/kernel-metadata.json (đã ignore Git), đồng thời lưu fingerprint features.csv để biết lúc nào dữ liệu thay đổi cần push/train lại.",
                ),
                (
                    "Kiểm soát chạy dở & trùng lặp Snapshot",
                    "Khi bắt đầu đợt chạy mới (collect/clean/split/pack-vm/restart) mà active workspace đang có kết quả dở/cũ (STALE/PARTIAL), CLI hỏi hoàn tất nốt hay dọn workspace dở mà vẫn bảo toàn các bản hoàn chỉnh trong results/runs/.",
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
        "[bright_white]┌──────────────────────────────────────────────────────────────────────┐[/]",
        "[bright_white]│ MỤC TIÊU (CCS '19): Gỡ rối AST nhẹ + Phân loại + Luật OOA PowerShell │[/]",
        "[bright_white]└──┬───────────────────────────────────────────────────────────────────┘[/]",
        "   [dim]│ (Dữ liệu 2×2: Benign + Malicious × Full Scripts + One-liners)[/]",
        "   [dim]▼[/]",
        "[cyan]┌──────────────────────────────────────────────────────────────────────┐[/]",
        "[cyan]│ STAGE 1 · THU THẬP, LỌC AST 6 TẦNG & CHIA TẬP (collect➔clean➔split)  │[/]",
        "[cyan]│ • GroupKFold theo Repo: train (70%) / val (15%) / test (15%) + pilot │[/]",
        "[cyan]│ • Out: data/{benign,malicious}/, manifest_*.jsonl, data/splits/      │[/]",
        "[cyan]└────────────────────────────┬─────────────────────────────────────────┘[/]",
        "                             [dim]│ pack-vm (vm_pilot_package.zip) ➔ serve[/]",
        "                             [dim]▼[/]",
        "[yellow]┌──────────────────────────────────────────────────────────────────────┐[/]",
        "[yellow]│ STAGE 2 · VMWARE WIN10-LAB: LÀM RỐI S1–S4 & GIẢI RỐI C# (vm_cli)     │[/]",
        "[yellow]│ • Làm rối: Invoke-Obfuscation (S1_token, S2_encoding, S3, S4)        │[/]",
        "[yellow]│ • Giải rối: PowershellDeobfuscation.exe (Bottom-Up AST)              │[/]",
        "[yellow]│ • Kéo về Host: obfuscated_results.zip + features.csv + transactions  │[/]",
        "[yellow]└────────────┬───────────────────────────────────────┬─────────────────┘[/]",
        "             [dim]│ features.csv (76 AST)                 │ zip + transactions[/]",
        "             [dim]▼                                       ▼[/]",
        "[magenta]┌───────────────────────────────────┐[/]  [green]┌───────────────────────────────┐[/]",
        "[magenta]│ STAGE 3 · PHÂN LOẠI (train)       │[/]  [green]│ STAGE 4 · PHÁT HIỆN (detect)  │[/]",
        "[magenta]│ • Kaggle Cloud hoặc Host Local    │[/]  [green]│ • T5: Algorithm 1 AST Sim     │[/]",
        "[magenta]│ • Logistic Regression (T4) + RF   │[/][dim]─▶[/][green]│ • T6: FP-Growth OOA Rules     │[/]",
        "[magenta]│ • Out: table4_results, lr_weights │[/]  [green]│ • Out: T5/T6 + Archive Run    │[/]",
        "[magenta]└───────────────────────────────────┘[/]  [green]└──────────────┬────────────────┘[/]",
        "                                                      [dim]▼[/]",
        "                [bold green]results/evaluation/ (Active)  ⇄  results/runs/<stamp>/[/]",
    ]
    notes = [
        "• Không lẫn bài toán: Table 4 lọc script bị làm rối; Table 5 đo phục hồi AST; Table 6 mới là phát hiện mã độc.",
        "• Cách ly an toàn: Mã độc chỉ chạy trong VMware; trên Host đọc thẳng obfuscated_results.zip trong RAM.",
        "• GitHub ⇄ Kaggle sạch: config.json, notebooks/kernel-metadata.json & .kaggle_build/ đều bị ignore khỏi Git.",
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
