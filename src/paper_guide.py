"""
paper_guide.py: Paper-aligned Dual-Track flow diagram, obfuscation/metric glossaries,
and result-reading legends for Light-Weight PowerShell Framework (Li et al., CCS '19).
"""
from typing import List, Tuple


def get_report_legend_sections() -> List[Tuple[str, List[Tuple[str, str]], str]]:
    """Return structured Vietnamese glossary & threshold sections for Table 4, 5, and 6."""
    return [
        (
            "1. Nguyên tắc đọc Báo cáo 2 Track (Tái lập Paper vs. Dữ liệu Fileless Thực tế)",
            [
                (
                    "Track A (Tái lập CCS '19 — Script & S1–S4)",
                    "Giữ nguyên để đối chiếu với bài báo gốc Li et al. (CCS '19) trên các phép biến đổi O1–O3 (S1 Token, S2 Encoding, S3 Launcher, S4 Multi-Layer).",
                ),
                (
                    "Track B (Fileless & Non-Staged Telemetry — Bề mặt 4688 & 4104)",
                    "Mô hình hóa đúng thực tế không có file .ps1 trên đĩa:\n"
                    "• Surface A (Event 4688 / Sysmon 1): Command-line có cờ né tránh (-NoP, -W Hidden, -Enc) hoặc non-staged GZip/Deflate+Base64 và staged download cradles (đối trọng với benign CI/CD & admin inline).\n"
                    "• Surface B (Event 4104 / AMSI): Nội dung Script Block trong RAM — khớp trực tiếp với giả định AST + OOA của bài báo.",
                ),
                (
                    "Bảng 1 / Table 4 (Phân loại Rối vs. Sạch — Bước lọc đầu vào)",
                    "Đo trên toàn script/payload static (75–77 đặc trưng AST + entropy/token/depth). Mục tiêu: FPR thấp để tránh đẩy nhầm script sạch sang emulator (ghi rõ khác biệt với mốc 1.80% của PDF vốn đo ở mức subtree + kiểm chứng emulation).",
                ),
                (
                    "Bảng 2 / Table 5 (Độ tương đồng AST & Stage 2 Health Gate)",
                    "Đo trước gỡ ➔ sau gỡ (Δ%), tỷ lệ Parse Valid và độ trễ trung bình (ms/mẫu, mốc Light-Weight PDF < 500ms).\n"
                    "Health Gate: Nếu bất kỳ scheme S2–S4 nào có Δ% < 1% từ mức nền thấp (< 50%), hệ thống tự gắn cờ STAGE2_DEOB_FAILED để không hiểu nhầm lỗi gỡ rối thành lỗi detector OOA.",
                ),
                (
                    "Bảng 3A & 3B / Table 6 (OOA FP-Growth — So sánh Trước gỡ vs. Sau gỡ + Error Analysis)",
                    "Báo cáo cặp Before vs. After (hoặc Raw vs. Unwrapped) theo từng scheme và bề mặt, kèm cả tập tự nhiên lẫn cân bằng 1:1.\n"
                    "Phân tích lỗi False Negative (FN): tách rõ sót do (1) Stage 2 chưa gỡ rối xong, (2) Staged cradle quá ngắn chưa có stage 2, và (3) Thiếu luật OOA phủ hành vi.",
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
                    "Precision = TP / (TP + FP). F1 = trung bình điều hòa Precision & Recall (chuẩn khi dữ liệu lệch lớp). Không dùng Accuracy làm chỉ số chính khi mẫu Lành chiếm đa số.",
                ),
                (
                    "GroupKFold theo Repository",
                    "Toàn bộ script/telemetry cùng kho nguồn phải nằm chung một fold — chặn rò rỉ style tác giả giữa train và test.",
                ),
                (
                    "In-Memory Processing (ParseInput & --stdin)",
                    "Mọi bước parse AST (`Parser::ParseInput`) và giải mã C# (`PowershellDeobfuscation.exe --stdin`) chạy thuần trong RAM trên chuỗi JSONL/ZIP, không ghi mã độc ra đĩa Host.",
                ),
            ],
            "bold bright_cyan",
        ),
    ]


def get_flow_detail_sections() -> List[Tuple[str, List[Tuple[str, str]], str]]:
    """Return paper-aligned deep mechanism & Dual-Track walkthrough sections."""
    return [
        (
            "1. Luồng xử lý 2 Track (Tại sao vừa tái lập CCS '19 vừa xử lý được Fileless?)",
            [
                (
                    "Track A · Stage 1–2 (On-Disk / S1–S4 trong VMware Win10-Lab)",
                    "Thu thập ➔ làm sạch AST ➔ chia GroupKFold ➔ VMware làm rối S1–S4 và giải rối bằng PowershellDeobfuscation.exe (đã sửa truyền biến AssignmentStatementAst + gỡ IEX cho S2–S4) ➔ xuất obfuscated_results.zip, features.csv (77 feat) và deob_timings.csv.",
                ),
                (
                    "Track B · Telemetry Fileless & Non-Staged (data/telemetry_corpus.jsonl)",
                    "Thu thập chuỗi lệnh thực thi từ Atomic Red Team (YAML executor: powershell), PayloadsAllTheThings, log EVTX 4104/4688 (nếu có), cùng benign CI/CD inline commands (.github/workflows, Dockerfile, Chocolatey/Winget) và đóng gói đối xứng -EncodedCommand / GZipStream+Base64.",
                ),
                (
                    "Tiền xử lý CLI Unwrap (src/preprocess/cmdline_unwrap.py)",
                    "Tách cờ dòng lệnh né tránh (-NoP, -W Hidden, -EP Bypass, -Enc) và giải mã tĩnh Base64 UTF-16LE / GZipStream / DeflateStream trước khi đưa phần body vào ParseInput & OOA — không thực thi payload.",
                ),
                (
                    "Stage 3 & Stage 4 (Host / Kaggle — Đánh giá tách bề mặt & Error Analysis)",
                    "• Table 4: Phân loại Sạch vs Rối (LR/RF GroupKFold) — đo tỷ lệ đẩy nhầm sang emulator.\n"
                    "• Table 5: Đo phục hồi AST (trước ➔ sau gỡ), Parse Valid, Latency (ms/mẫu) & Stage 2 Health Gate.\n"
                    "• Table 6: Khai phá luật OOA FP-Growth riêng cho Track A (S1–S4 Before vs. After) và Track B (4688 Raw vs. Unwrapped & 4104 ScriptBlock), kèm phân loại nguyên nhân bỏ sót FN.",
                ),
            ],
            "bold bright_green",
        ),
        (
            "2. Ví dụ 1 chuỗi Fileless Non-Staged đi trọn pipeline mới",
            [
                (
                    "Đầu vào Event 4688 (không có file .ps1 trên đĩa)",
                    "powershell.exe -NoP -W Hidden -Enc JABzAD0AWwBJAE8ALgBNAGUAbQBvAHIAeQBT... (hoặc GZipStream+Base64+IEX).",
                ),
                (
                    "Bước 1 — CLI Unwrap tĩnh & Phân loại Rối (Table 4)",
                    "cmdline_unwrap tách được cờ [nop, hidden, enc], giải mã Base64 UTF-16LE + GZipStream ngay trong RAM; nếu còn lớp format -f / SecureString thì chuyển qua PowershellDeobfuscation.exe --stdin.",
                ),
                (
                    "Bước 2 — AST ParseInput & Bắt mã độc OOA (Table 6)",
                    "Parser::ParseInput trích tập lệnh chuẩn hóa trong RAM (vd {webclient, downloadstring, invoke-expression}); khớp luật OOA Track B và gắn đúng bề mặt (cmdline_4688 / scriptblock_4104) cùng trạng thái trước/sau giải mã.",
                ),
            ],
            "bold bright_yellow",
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
    """Render 2D color-coded Dual-Track dataflow diagram for Light-Weight."""
    from rich import box
    from rich.panel import Panel

    diagram_lines = [
        "[bright_white]┌─────────────────────────────────────────────────────────────────────┐[/]",
        "[bright_white]│ MỤC TIÊU: Tái lập CCS'19 (Track A) + Fileless/Non-Staged (Track B)  │[/]",
        "[bright_white]│ • Không cần file .ps1: xử lý chuỗi RAM (ParseInput + --stdin)       │[/]",
        "[bright_white]└──┬──────────────────────────────────────────────────────┬───────────┘[/]",
        "   [dim]│ [TRACK A · Paper 1]                                  │ [TRACK B · Fileless][/]",
        "   [dim]▼                                                      ▼[/]",
        "[cyan]┌────────────────────────────────────┐[/]  [bright_magenta]┌──────────────────────────────┐[/]",
        "[cyan]│ STAGE 1 · KHO SẠCH (GroupKFold)    │[/]  [bright_magenta]│ TELEMETRY BUILDER (JSONL)    │[/]",
        "[cyan]│ • Benign GitHub + Malicious Corpus │[/]  [bright_magenta]│ • 4688 Cmdline (-Enc/GZip)   │[/]",
        "[cyan]│ • manifest_clean ➔ train/val/test  │[/]  [bright_magenta]│ • 4104 ScriptBlock + CI/CD   │[/]",
        "[cyan]└─────────────────┬──────────────────┘[/]  [bright_magenta]└──────────────┬───────────────┘[/]",
        "                  [dim]│ pack-vm ➔ serve                    │ cmdline_unwrap (tĩnh)[/]",
        "                  [dim]▼                                    │ (cờ + Base64/GZip)[/]",
        "[yellow]┌────────────────────────────────────┐[/]                 [dim]│[/]",
        "[yellow]│ STAGE 2 · VMWARE WIN10-LAB CÁCH LY │[/]                 [dim]│[/]",
        "[yellow]│ [S0] ➔ [S1..S4] ➔ C# Deob (Var+IEX)│[/]                 [dim]│[/]",
        "[yellow]│ • zip + 77 AST feat + timings.csv  │[/]                 [dim]│[/]",
        "[yellow]└────────┬─────────────────┬─────────┘[/]                 [dim]│[/]",
        "         [dim]│ features.csv    │ zip                         │[/]",
        "         [dim]▼                 ▼                           ▼[/]",
        "[magenta]┌────────────────┐[/] [bright_cyan]┌─────────────────┐[/] [green]┌─────────────────────────────┐[/]",
        "[magenta]│STAGE 3·TABLE 4 │[/] [bright_cyan]│STAGE 4a·TABLE 5 │[/] [green]│STAGE 4b·TABLE 6 (OOA)       │[/]",
        "[magenta]│• LR (+RF) KFold│[/] [bright_cyan]│• AST Sim/Latency│[/] [green]│• Track A: Before vs After   │[/]",
        "[magenta]│• Lọc Rối/Sạch  │[/] [bright_cyan]│• Stage2 Health  │[/] [green]│• Track B: 4688 & 4104       │[/]",
        "[magenta]│  (Whole-script)│[/] [bright_cyan]│• Parse Valid %  │[/] [green]│• FN Error Taxonomy          │[/]",
        "[magenta]└────────┬───────┘[/] [bright_cyan]└────────┬────────┘[/] [green]└──────────────┬──────────────┘[/]",
        "         [dim]└──────────────────┴────────────────────────┘[/]",
        "                            [dim]▼[/]",
        "       [bold green]results/evaluation/ (Active) ⇄ results/runs/<ngày-giờ>/[/]",
    ]
    notes = [
        "• Track A (CCS '19) & Track B (Fileless/Non-Staged) được báo cáo tách biệt, không trộn số đo khác thiết lập.",
        "• Stage 2 Health Gate tự động cảnh báo nếu S2–S4 khôi phục ~0%, tránh đánh giá sai cho Stage 4 OOA.",
        "• An toàn tuyệt đối: mã độc chỉ chạy trong VMware Win10-Lab; trên Host chỉ dùng static ParseInput & Base64/GZip.",
    ]

    body = "\n".join(diagram_lines) + "\n\n[dim]" + "\n".join(notes) + "[/]"
    console.print()
    console.print(Panel(
        body,
        title="[bold cyan]SƠ ĐỒ LUỒNG DỮ LIỆU 2 TRACK & CƠ CHẾ LIGHT-WEIGHT (CẬP NHẬT FILELESS)[/]",
        border_style="cyan",
        box=box.ROUNDED,
        padding=(0, 1),
    ))
    render_legend_sections(console, "GIẢI THÍCH CHI TIẾT CƠ CHẾ PIPELINE", get_flow_detail_sections())
    render_legend_sections(console, "CHÚ GIẢI ĐỌC BẢNG SỐ LIỆU & NGƯỠNG KẾT QUẢ (TABLE 4, 5, 6)", get_report_legend_sections())
    return 0
