"""Build the JanMitra technical document PDF.

Reads CLAUDE.md / JanMitra-Project-Plan.md / janmitra_schema.sql verbatim and
composes a long-form pitch / engineering reference for the Government of
Odisha. The output is fully self-contained — no live LLM calls.

Run: uv run python scripts/build_technical_pdf.py
"""

from __future__ import annotations

import os
from pathlib import Path

from reportlab.graphics.shapes import Drawing, Group, Line, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm, mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

ROOT = Path("/Users/viswanath/Desktop/ALL/JanMitra")
OUT = ROOT / "JanMitra-Technical-Document.pdf"


# ── Fonts ────────────────────────────────────────────────────────────────────
# Register Indic fonts so Odia, Bengali, and Telugu strings render correctly.
# .ttc files are TrueType Collections; subfontIndex=0 picks the regular face.
def _try_register(name: str, path: str, idx: int = 0) -> bool:
    if not Path(path).exists():
        return False
    try:
        pdfmetrics.registerFont(TTFont(name, path, subfontIndex=idx))
        return True
    except Exception:
        return False


HAS_ORIYA = _try_register("NotoOriya", "/System/Library/Fonts/NotoSansOriya.ttc")
# Kohinoor Bangla / Telugu use CFF (PostScript) outlines that reportlab's
# TTFont cannot parse. The Sangam MN family on macOS uses TrueType outlines
# and renders the same Unicode block cleanly.
HAS_BANGLA = _try_register(
    "BanglaMN", "/System/Library/Fonts/Supplemental/Bangla Sangam MN.ttc")
HAS_TELUGU = _try_register(
    "TeluguMN", "/System/Library/Fonts/Supplemental/Telugu Sangam MN.ttc")


def indic(text: str, script: str) -> str:
    """Wrap text in the right inline font tag if available, else strip.

    script ∈ {"or", "bn", "te"}.
    """
    f = {"or": "NotoOriya" if HAS_ORIYA else None,
         "bn": "BanglaMN" if HAS_BANGLA else None,
         "te": "TeluguMN" if HAS_TELUGU else None}.get(script)
    if f:
        return f"<font name='{f}'>{text}</font>"
    # Fallback: surround with [] to flag that script-rendering was unavailable
    return f"[{script}: {text}]"


# ── Colours ────────────────────────────────────────────────────────────────
BRAND_DEEP = colors.HexColor("#0B3D91")       # deep navy
BRAND_ACCENT = colors.HexColor("#C2410C")     # warm orange
BRAND_LIGHT = colors.HexColor("#DBEAFE")      # pale navy fill
BRAND_LIGHT2 = colors.HexColor("#FFEDD5")     # pale accent fill
TEXT_BODY = colors.HexColor("#1F2937")
TEXT_MUTED = colors.HexColor("#4B5563")
RULE_GREY = colors.HexColor("#E5E7EB")
CODE_BG = colors.HexColor("#F3F4F6")
TABLE_HEAD_BG = colors.HexColor("#0B3D91")
TABLE_ZEBRA = colors.HexColor("#F8FAFC")
DIAG_FILL_CITIZEN = colors.HexColor("#FEF3C7")  # amber
DIAG_FILL_EDGE = colors.HexColor("#E0F2FE")     # sky
DIAG_FILL_AI = colors.HexColor("#DCFCE7")       # green
DIAG_FILL_DATA = colors.HexColor("#F3E8FF")     # purple
DIAG_BORDER = colors.HexColor("#374151")


# ── Styles ─────────────────────────────────────────────────────────────────
def make_styles() -> dict[str, ParagraphStyle]:
    s = getSampleStyleSheet()

    base = ParagraphStyle(
        "Body",
        parent=s["BodyText"],
        fontName="Helvetica",
        fontSize=10,
        leading=14,
        textColor=TEXT_BODY,
        spaceAfter=6,
        alignment=TA_LEFT,
    )

    h1 = ParagraphStyle("H1", parent=base, fontName="Helvetica-Bold",
                        fontSize=20, leading=24, textColor=BRAND_DEEP,
                        spaceBefore=16, spaceAfter=10, keepWithNext=True)
    h2 = ParagraphStyle("H2", parent=base, fontName="Helvetica-Bold",
                        fontSize=14, leading=18, textColor=BRAND_DEEP,
                        spaceBefore=12, spaceAfter=6, keepWithNext=True)
    h3 = ParagraphStyle("H3", parent=base, fontName="Helvetica-Bold",
                        fontSize=11, leading=15, textColor=BRAND_ACCENT,
                        spaceBefore=8, spaceAfter=4, keepWithNext=True)

    bullet = ParagraphStyle("Bullet", parent=base,
                            leftIndent=14, bulletIndent=2, spaceAfter=3)

    code = ParagraphStyle("Code", parent=base, fontName="Courier",
                          fontSize=8, leading=10.5, textColor=TEXT_BODY,
                          backColor=CODE_BG, borderColor=RULE_GREY,
                          borderWidth=0.5, borderPadding=6,
                          leftIndent=2, rightIndent=2,
                          spaceBefore=4, spaceAfter=8)

    # For table cells that need wrapping
    cell = ParagraphStyle("Cell", parent=base, fontSize=9, leading=12,
                          spaceBefore=0, spaceAfter=0)
    cell_head = ParagraphStyle("CellHead", parent=cell,
                               fontName="Helvetica-Bold",
                               textColor=colors.white)

    pull = ParagraphStyle("Pull", parent=base, fontName="Helvetica-Oblique",
                          fontSize=11, leading=16, textColor=TEXT_MUTED,
                          leftIndent=12, rightIndent=12,
                          spaceBefore=6, spaceAfter=10)

    cover_title = ParagraphStyle("CoverTitle", parent=base,
                                 fontName="Helvetica-Bold",
                                 fontSize=32, leading=38,
                                 alignment=TA_CENTER, textColor=BRAND_DEEP,
                                 spaceAfter=10)
    cover_sub = ParagraphStyle("CoverSub", parent=base,
                               fontSize=14, leading=20, alignment=TA_CENTER,
                               textColor=TEXT_MUTED, spaceAfter=24)
    cover_meta = ParagraphStyle("CoverMeta", parent=base,
                                fontSize=10, leading=14,
                                alignment=TA_CENTER, textColor=TEXT_BODY)
    cover_deck = ParagraphStyle("CoverDeck", parent=base,
                                fontSize=11, leading=18,
                                alignment=TA_CENTER, textColor=TEXT_MUTED,
                                leftIndent=2 * cm, rightIndent=2 * cm)

    diag_caption = ParagraphStyle("DiagCaption", parent=base,
                                  fontSize=9, leading=12, alignment=TA_CENTER,
                                  textColor=TEXT_MUTED, spaceBefore=4,
                                  spaceAfter=12)

    return dict(body=base, h1=h1, h2=h2, h3=h3, bullet=bullet, code=code,
                cell=cell, cell_head=cell_head, pull=pull,
                cover_title=cover_title, cover_sub=cover_sub,
                cover_meta=cover_meta, cover_deck=cover_deck,
                diag_caption=diag_caption)


# ── Page templates ─────────────────────────────────────────────────────────
def _on_body(canvas, doc) -> None:  # type: ignore[no-untyped-def]
    canvas.saveState()
    page_w, page_h = A4
    canvas.setStrokeColor(RULE_GREY)
    canvas.setLineWidth(0.5)
    canvas.line(2 * cm, page_h - 1.4 * cm, page_w - 2 * cm, page_h - 1.4 * cm)
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(TEXT_MUTED)
    canvas.drawString(2 * cm, page_h - 1.1 * cm,
                      "JanMitra Odisha — Technical Document")
    canvas.drawRightString(page_w - 2 * cm, page_h - 1.1 * cm,
                           "Mo Bhasa, Mo Adhikara")
    canvas.drawString(2 * cm, 1.0 * cm,
                      "Pilot — Mayurbhanj, Koraput, Khordha")
    canvas.drawRightString(page_w - 2 * cm, 1.0 * cm, f"Page {doc.page}")
    canvas.restoreState()


def _on_cover(canvas, doc) -> None:  # type: ignore[no-untyped-def]
    canvas.saveState()
    page_w, page_h = A4
    canvas.setFillColor(BRAND_DEEP)
    canvas.rect(0, page_h - 4 * mm, page_w, 4 * mm, fill=1, stroke=0)
    canvas.setFillColor(BRAND_ACCENT)
    canvas.rect(0, page_h - 4 * mm - 2 * mm, page_w * 0.4, 2 * mm,
                fill=1, stroke=0)
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(TEXT_MUTED)
    canvas.drawCentredString(page_w / 2, 1.0 * cm,
                             "Confidential — Government of Odisha pitch deliverable")
    canvas.restoreState()


# ── Flowable helpers ───────────────────────────────────────────────────────
def para(text: str, style: ParagraphStyle) -> Paragraph:
    return Paragraph(text, style)


def bullets(items: list[str], style: ParagraphStyle) -> list:
    return [Paragraph(f"• {it}", style) for it in items]


def code_block(text: str, style: ParagraphStyle) -> Paragraph:
    """Code block — preserves whitespace, monospace. Wraps with non-breaking space."""
    safe = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    safe = safe.replace(" ", "&nbsp;").replace("\n", "<br/>")
    return Paragraph(safe, style)


def _cells(rows: list[list[str]], st: dict, head: bool = True) -> list[list]:
    """Convert string rows into Paragraph rows so long text wraps inside cells."""
    out = []
    for ri, row in enumerate(rows):
        new_row = []
        for c in row:
            if head and ri == 0:
                new_row.append(Paragraph(c, st["cell_head"]))
            else:
                new_row.append(Paragraph(c, st["cell"]))
        out.append(new_row)
    return out


def make_table(rows: list[list[str]], col_widths: list[float], st: dict,
               head: bool = True) -> Table:
    data = _cells(rows, st, head=head)
    t = Table(data, colWidths=col_widths, repeatRows=1 if head else 0)
    style = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LINEBELOW", (0, 0), (-1, -1), 0.25, RULE_GREY),
        ("BOX", (0, 0), (-1, -1), 0.5, RULE_GREY),
    ]
    if head:
        style.append(("BACKGROUND", (0, 0), (-1, 0), TABLE_HEAD_BG))
        for i in range(1, len(rows)):
            if i % 2 == 0:
                style.append(("BACKGROUND", (0, i), (-1, i), TABLE_ZEBRA))
    t.setStyle(TableStyle(style))
    return t


# ── Diagram primitives ─────────────────────────────────────────────────────
def _box(d: Drawing, x: float, y: float, w: float, h: float, label: str,
         fill, border=DIAG_BORDER, *, sub: str | None = None,
         label_size: int = 10, label_bold: bool = True) -> None:
    """Draw a rounded rectangle with a label (and optional sub-label)."""
    d.add(Rect(x, y, w, h, rx=4, ry=4,
               fillColor=fill, strokeColor=border, strokeWidth=0.8))
    font = "Helvetica-Bold" if label_bold else "Helvetica"
    if sub:
        d.add(String(x + w / 2, y + h - 14, label,
                     fontName=font, fontSize=label_size,
                     fillColor=TEXT_BODY, textAnchor="middle"))
        d.add(String(x + w / 2, y + h - 26, sub,
                     fontName="Helvetica", fontSize=8,
                     fillColor=TEXT_MUTED, textAnchor="middle"))
    else:
        d.add(String(x + w / 2, y + h / 2 - 3, label,
                     fontName=font, fontSize=label_size,
                     fillColor=TEXT_BODY, textAnchor="middle"))


def _down_arrow(d: Drawing, x: float, y_from: float, y_to: float,
                label: str | None = None) -> None:
    """Draw a vertical down-pointing arrow with an optional label to the right."""
    d.add(Line(x, y_from, x, y_to + 6,
               strokeColor=DIAG_BORDER, strokeWidth=1.2))
    # Arrowhead
    d.add(Polygon(points=[x - 4, y_to + 6, x + 4, y_to + 6, x, y_to],
                  fillColor=DIAG_BORDER, strokeColor=DIAG_BORDER))
    if label:
        d.add(String(x + 8, (y_from + y_to) / 2 - 3, label,
                     fontName="Helvetica-Oblique", fontSize=8,
                     fillColor=TEXT_MUTED, textAnchor="start"))


def _right_arrow(d: Drawing, x_from: float, x_to: float, y: float,
                 label: str | None = None) -> None:
    d.add(Line(x_from, y, x_to - 6, y,
               strokeColor=DIAG_BORDER, strokeWidth=1.0,
               strokeDashArray=[2, 2]))
    d.add(Polygon(points=[x_to - 6, y - 3, x_to - 6, y + 3, x_to, y],
                  fillColor=DIAG_BORDER, strokeColor=DIAG_BORDER))
    if label:
        d.add(String((x_from + x_to) / 2, y + 4, label,
                     fontName="Helvetica-Oblique", fontSize=7.5,
                     fillColor=TEXT_MUTED, textAnchor="middle"))


def voice_flow_diagram() -> Drawing:
    """Compact diagram of one citizen voice turn end-to-end.

    Sized so the section heading + intro paragraph + diagram + caption all
    fit on a single A4 page (frame height ≈ 725pt; diagram ≈ 600pt).
    """
    W, H = 500, 600
    d = Drawing(W, H)

    # Title strip
    d.add(Rect(0, H - 26, W, 26, fillColor=BRAND_DEEP, strokeColor=BRAND_DEEP))
    d.add(String(W / 2, H - 17, "User Voice Journey — One Turn End to End",
                 fontName="Helvetica-Bold", fontSize=12,
                 fillColor=colors.white, textAnchor="middle"))

    # Layout — central column of boxes with side annotations.
    cx = 130
    bw = 245
    bh = 32

    boxes = [
        ("Citizen", "speaks in Odia · Hindi · Bengali · Telugu · 4 more",
         DIAG_FILL_CITIZEN),
        ("Browser MediaRecorder", "audio/webm; codecs=opus",
         DIAG_FILL_EDGE),
        ("Next.js BFF Proxy", "req.arrayBuffer() — binary-safe forward",
         DIAG_FILL_EDGE),
        ("voice-gateway  :8009", "POST /voice/audio (multipart)",
         DIAG_FILL_EDGE),
        ("asr-tts  :8008  →  Sarvam STT", "saaras:v3 (od/hi/bn/te/...)",
         DIAG_FILL_AI),
        ("orchestrator  :8000  →  gpt-4o-mini", "tool-calling agent loop",
         DIAG_FILL_AI),
        ("asr-tts  :8008  →  OpenAI TTS", "gpt-4o-mini-tts (alloy voice)",
         DIAG_FILL_AI),
        ("voice-gateway returns JSON envelope",
         "user_text · assistant_text · audio_base64",
         DIAG_FILL_EDGE),
        ("Browser plays audio + updates transcript",
         "Audio() + setTurns()", DIAG_FILL_CITIZEN),
    ]

    annotations = {
        3: "tracer.event('gateway.received')  ·  save_audio('citizen')",
        4: "tracer.stage('asr')  ·  PyAV transcode → WAV 16k mono",
        5: "tracer.stage('orchestrator')  ·  Postgres + Redis state",
        6: "tracer.stage('tts')",
        7: "tracer.event('gateway.respond')  ·  save_audio('agent')  ·  flush()",
    }

    n = len(boxes)
    top_y = H - 50
    bottom_y = 110
    span = top_y - bottom_y
    step = span / (n - 1)

    box_centers = []
    for i, (lab, sub, fill) in enumerate(boxes):
        y = top_y - i * step - bh / 2
        _box(d, cx - bw / 2, y, bw, bh, lab, fill, sub=sub, label_size=9)
        box_centers.append((cx, y, bh))

    # Arrows between consecutive boxes
    for i in range(n - 1):
        _, y_top, _ = box_centers[i]
        _, y_bot, _ = box_centers[i + 1]
        _down_arrow(d, cx, y_top, y_bot + bh)

    # Side annotations
    ann_x = cx + bw / 2 + 14
    for idx, label in annotations.items():
        _, y, _ = box_centers[idx]
        d.add(String(ann_x, y + bh / 2 - 3, label,
                     fontName="Helvetica-Oblique", fontSize=7.5,
                     fillColor=TEXT_MUTED, textAnchor="start"))

    # Data-tier banner
    banner_y = 50
    d.add(Rect(0, banner_y, W, 40,
               fillColor=DIAG_FILL_DATA, strokeColor=BRAND_DEEP,
               strokeWidth=0.6))
    d.add(String(W / 2, banner_y + 26,
                 "Persisted to PostgreSQL on every turn",
                 fontName="Helvetica-Bold", fontSize=9.5,
                 fillColor=BRAND_DEEP, textAnchor="middle"))
    d.add(String(W / 2, banner_y + 12,
                 "voice_turn_events (5 stage rows per turn)  ·  "
                 "message_audio (citizen WebM + agent WAV, BYTEA)",
                 fontName="Helvetica", fontSize=8.5,
                 fillColor=TEXT_BODY, textAnchor="middle"))

    # Legend
    legend_y = 14
    items = [
        ("Citizen / UI", DIAG_FILL_CITIZEN),
        ("Edge / Gateway", DIAG_FILL_EDGE),
        ("AI / LLM", DIAG_FILL_AI),
        ("Data Tier", DIAG_FILL_DATA),
    ]
    lx = 30
    for lbl, fill in items:
        d.add(Rect(lx, legend_y, 11, 11, fillColor=fill,
                   strokeColor=DIAG_BORDER, strokeWidth=0.5))
        d.add(String(lx + 16, legend_y + 2, lbl,
                     fontName="Helvetica", fontSize=8,
                     fillColor=TEXT_BODY, textAnchor="start"))
        lx += 115

    return d


def orchestrator_loop_diagram() -> Drawing:
    """Orchestrator agentic loop — clean two-column layout.

    LEFT column: main flow (user in → pre-checks → LLM → final text).
    RIGHT branch off the LLM box: tool-execution sub-loop that comes back.
    Generous vertical gap between boxes; sub-labels are short to avoid
    overflowing the box width.
    """
    W, H = 500, 520
    d = Drawing(W, H)

    # Title strip
    d.add(Rect(0, H - 26, W, 26, fillColor=BRAND_DEEP, strokeColor=BRAND_DEEP))
    d.add(String(W / 2, H - 17,
                 "Orchestrator — Agentic Loop with Tool Use",
                 fontName="Helvetica-Bold", fontSize=12,
                 fillColor=colors.white, textAnchor="middle"))

    # Main column geometry (LEFT side)
    cx = 145             # main column centre x
    bw = 250             # box width
    bh = 48              # box height — taller so label+sub fit comfortably
    gap = 22             # vertical gap between consecutive boxes

    # Five main boxes top-down
    main = [
        ("User utterance in",
         "from STT or text channel",
         DIAG_FILL_CITIZEN),
        ("Safety pre-checks",
         "injection guard + conversation guardrails",
         DIAG_FILL_EDGE),
        ("Build system prompt",
         "inject citizen UUID, language hint",
         DIAG_FILL_AI),
        ("LLM call — gpt-4o-mini",
         "messages + tools + max_tokens=2048",
         DIAG_FILL_AI),
        ("Final assistant text",
         "persist to messages, return JSON",
         DIAG_FILL_CITIZEN),
    ]

    # Top of first box
    top_y = H - 26 - 16
    centres_main: list[tuple[float, float]] = []
    y = top_y
    for lab, sub, fill in main:
        box_y = y - bh
        _box(d, cx - bw / 2, box_y, bw, bh, lab, fill,
             sub=sub, label_size=10)
        centres_main.append((cx, box_y))
        y = box_y - gap

    # Arrows connecting the main boxes
    for i in range(len(main) - 1):
        x_top, y_top = centres_main[i]
        x_bot, y_bot = centres_main[i + 1]
        # From bottom of top box to top of bottom box
        _down_arrow(d, x_top, y_top, y_bot + bh)

    # RIGHT side — tool-execution sub-loop.
    # The LLM box (index 3) is where the branch lives.
    llm_x, llm_y = centres_main[3]
    final_x, final_y = centres_main[4]

    # Right column geometry
    rx_centre = cx + bw / 2 + 50 + 95   # main column right edge + arrow + box half-width
    rbw = 190                              # right box width
    rbh = 44

    # Two right-side boxes (decision implicit via labelled arrows)
    branch_box_y = llm_y + 2              # align with LLM box vertically
    _box(d, rx_centre - rbw / 2, branch_box_y, rbw, rbh,
         "execute_tool(name, args)",
         DIAG_FILL_AI,
         sub="fetch_with_retry  •  3 attempts",
         label_size=10)

    result_box_y = branch_box_y - rbh - 22
    _box(d, rx_centre - rbw / 2, result_box_y, rbw, rbh,
         "append tool_result",
         DIAG_FILL_EDGE,
         sub="log agent_actions  •  tracer.stage",
         label_size=10)

    # Horizontal arrow LLM → execute_tool (with label "tool_calls? → yes")
    llm_right_edge = llm_x + bw / 2
    exec_left_edge = rx_centre - rbw / 2
    arrow_y = branch_box_y + rbh / 2
    d.add(Line(llm_right_edge, arrow_y, exec_left_edge - 6, arrow_y,
               strokeColor=DIAG_BORDER, strokeWidth=1.1))
    d.add(Polygon(points=[exec_left_edge - 6, arrow_y - 4,
                          exec_left_edge - 6, arrow_y + 4,
                          exec_left_edge, arrow_y],
                  fillColor=DIAG_BORDER, strokeColor=DIAG_BORDER))
    d.add(String((llm_right_edge + exec_left_edge) / 2, arrow_y + 6,
                 "tool_calls? → yes",
                 fontName="Helvetica-Oblique", fontSize=8,
                 fillColor=TEXT_MUTED, textAnchor="middle"))

    # Down arrow inside the right column (execute → append)
    _down_arrow(d, rx_centre, branch_box_y, result_box_y + rbh)

    # Return arrow from append-result back to the LLM box (left side of LLM)
    # Route: left from result box → down a touch → left into LLM box left edge.
    llm_left_edge = llm_x - bw / 2
    return_y_mid = result_box_y + rbh / 2
    return_y_top = llm_y + bh / 2
    # 1. horizontal segment leaving result box
    d.add(Line(exec_left_edge, return_y_mid,
               exec_left_edge - 30, return_y_mid,
               strokeColor=DIAG_BORDER, strokeWidth=1.1))
    # 2. vertical segment up to the LLM-row height
    d.add(Line(exec_left_edge - 30, return_y_mid,
               exec_left_edge - 30, return_y_top,
               strokeColor=DIAG_BORDER, strokeWidth=1.1))
    # 3. horizontal segment into LLM left edge (with arrowhead)
    d.add(Line(exec_left_edge - 30, return_y_top,
               llm_right_edge + 8, return_y_top,
               strokeColor=DIAG_BORDER, strokeWidth=1.1))
    d.add(Polygon(points=[llm_right_edge + 8, return_y_top - 4,
                          llm_right_edge + 8, return_y_top + 4,
                          llm_right_edge + 2, return_y_top],
                  fillColor=DIAG_BORDER, strokeColor=DIAG_BORDER))
    d.add(String(exec_left_edge - 30 + 4, (return_y_mid + return_y_top) / 2,
                 "re-prompt LLM",
                 fontName="Helvetica-Oblique", fontSize=8,
                 fillColor=TEXT_MUTED, textAnchor="start"))

    # Label the LLM → Final arrow on the main column ("tool_calls? → no")
    arrow_x = llm_x
    mid_y = (llm_y + final_y + bh) / 2
    d.add(String(arrow_x + 8, mid_y,
                 "tool_calls? → no",
                 fontName="Helvetica-Oblique", fontSize=8,
                 fillColor=TEXT_MUTED, textAnchor="start"))

    # Legend at the bottom
    items = [("Citizen / I-O", DIAG_FILL_CITIZEN),
             ("Safety / Edge", DIAG_FILL_EDGE),
             ("AI / Tools", DIAG_FILL_AI)]
    lx = 40
    ly = 18
    for lbl, fill in items:
        d.add(Rect(lx, ly, 11, 11, fillColor=fill,
                   strokeColor=DIAG_BORDER, strokeWidth=0.5))
        d.add(String(lx + 16, ly + 2, lbl,
                     fontName="Helvetica", fontSize=8.5,
                     fillColor=TEXT_BODY, textAnchor="start"))
        lx += 140

    return d


def architecture_diagram() -> Drawing:
    """OpenG2P-aligned architecture: services in tiers + external integrations."""
    W, H = 480, 540
    d = Drawing(W, H)

    # All boxes start at BOX_X, leaving the left column clear for tier labels.
    BOX_X: float = 92

    # Title strip
    d.add(Rect(0, H - 28, W, 28, fillColor=BRAND_DEEP, strokeColor=BRAND_DEEP))
    d.add(String(W / 2, H - 18,
                 "JanMitra System Architecture — OpenG2P-Aligned",
                 fontName="Helvetica-Bold", fontSize=12,
                 fillColor=colors.white, textAnchor="middle"))

    # Thin vertical separator between label column and box area
    d.add(Line(BOX_X - 6, 28, BOX_X - 6, H - 28,
               strokeColor=RULE_GREY, strokeWidth=0.5))

    # ── Tier 1: Citizen channels ───────────────────────────────────────────
    # 3 boxes × 118pt wide, 12pt gap → 378pt total → ends at 92+378=470
    bw1, gap1 = 118, 12
    t1_y = H - 110  # 430
    _box(d, BOX_X,              t1_y, bw1, 38, "Phone call",     DIAG_FILL_CITIZEN,
         sub="Exotel / Twilio IVR",    label_size=9)
    _box(d, BOX_X + bw1 + gap1, t1_y, bw1, 38, "Browser mic",   DIAG_FILL_CITIZEN,
         sub="WebRTC MediaRecorder",   label_size=9)
    _box(d, BOX_X + 2*(bw1+gap1), t1_y, bw1, 38, "Mo Seva Kendra", DIAG_FILL_CITIZEN,
         sub="Kiosk integration",      label_size=9)

    # ── Tier 2: Edge & voice ───────────────────────────────────────────────
    t2_y = H - 190  # 350
    _box(d, BOX_X,              t2_y, bw1, 38, "Next.js BFF proxy",   DIAG_FILL_EDGE,
         sub="admin-ui :3001",         label_size=9)
    _box(d, BOX_X + bw1 + gap1, t2_y, bw1, 38, "voice-gateway :8009", DIAG_FILL_EDGE,
         sub="Exotel + WebRTC",        label_size=9)
    _box(d, BOX_X + 2*(bw1+gap1), t2_y, bw1, 38, "asr-tts :8008",    DIAG_FILL_EDGE,
         sub="STT + TTS",              label_size=9)

    # ── Tier 3: Agent orchestration ────────────────────────────────────────
    # Orchestrator (wide) left; Sarvam + OpenAI stacked on the right
    t3_y = H - 270  # 270
    orch_w = 185
    _box(d, BOX_X, t3_y, orch_w, 38,
         "orchestrator :8000  →  gpt-4o-mini", DIAG_FILL_AI,
         sub="LangGraph + Redis state + 4 tools", label_size=9)

    ai_x = BOX_X + orch_w + 14   # 291
    ai_w = 103
    _box(d, ai_x, t3_y + 22, ai_w, 34, "Sarvam saaras:v3",
         DIAG_FILL_AI, sub="Indic ASR",       label_size=8)
    _box(d, ai_x, t3_y - 20, ai_w, 34, "OpenAI TTS",
         DIAG_FILL_AI, sub="gpt-4o-mini-tts", label_size=8)
    _right_arrow(d, BOX_X + orch_w, ai_x, t3_y + 39)   # → Sarvam
    _right_arrow(d, BOX_X + orch_w, ai_x, t3_y + 19)   # → OpenAI TTS

    # ── Tier 4: OpenG2P core services (4+4 grid) ──────────────────────────
    svc_w, svc_h, gap_x = 86, 30, 10
    row1_y = H - 380   # 160
    row2_y = row1_y - svc_h - 8  # 122
    services_r1 = [("social-registry", ":8001"), ("scheme", ":8002"),
                   ("grievance", ":8003"), ("beneficiary-registry", ":8004")]
    services_r2 = [("spar", ":8005"), ("notification", ":8006"),
                   ("audit", ":8007"), ("auth", ":8010")]
    for i, (lab, sub) in enumerate(services_r1):
        _box(d, BOX_X + i * (svc_w + gap_x), row1_y, svc_w, svc_h, lab,
             DIAG_FILL_EDGE, sub=sub, label_size=8)
    for i, (lab, sub) in enumerate(services_r2):
        _box(d, BOX_X + i * (svc_w + gap_x), row2_y, svc_w, svc_h, lab,
             DIAG_FILL_EDGE, sub=sub, label_size=8)

    # ── Tier 5: Data & integrations ────────────────────────────────────────
    t5_y = H - 480   # 60
    _box(d, BOX_X,       t5_y, 118, 36, "PostgreSQL 15", DIAG_FILL_DATA,
         sub="pgvector · pgcrypto · pg_trgm",        label_size=9)
    _box(d, BOX_X + 126, t5_y,  90, 36, "Redis 7",      DIAG_FILL_DATA,
         sub="state · Pub/Sub",                       label_size=9)
    _box(d, BOX_X + 224, t5_y, 160, 36, "External APIs", DIAG_FILL_DATA,
         sub="e-Abhijoga · NPCI · PFMS · Bhashini",  label_size=9)

    # ── Tier labels (drawn LAST so they render over everything) ────────────
    # Boxes start at BOX_X=92, so x=0..86 is always clear — no overlap risk.
    tier_labels = [
        ("Citizen\nchannels",      t1_y + 19),
        ("Edge &\nvoice",          t2_y + 19),
        ("Agent\norchestration",   t3_y + 19),
        ("OpenG2P\ncore services", row1_y + 28),
        ("Data &\nintegrations",   t5_y + 19),
    ]
    for label, mid_y in tier_labels:
        lines = label.split("\n")
        line_h = 11
        start_y = mid_y + (len(lines) - 1) * line_h / 2
        for j, ln in enumerate(lines):
            d.add(String(6, start_y - j * line_h, ln,
                         fontName="Helvetica-Bold", fontSize=8,
                         fillColor=TEXT_MUTED, textAnchor="start"))

    # ── Legend ─────────────────────────────────────────────────────────────
    items = [("Citizen", DIAG_FILL_CITIZEN), ("Edge", DIAG_FILL_EDGE),
             ("AI / LLM", DIAG_FILL_AI), ("Data", DIAG_FILL_DATA)]
    lx: float = 20
    ly: float = 10
    for lbl, fill in items:
        d.add(Rect(lx, ly, 12, 12, fillColor=fill,
                   strokeColor=DIAG_BORDER, strokeWidth=0.5))
        d.add(String(lx + 18, ly + 2, lbl, fontName="Helvetica",
                     fontSize=8, fillColor=TEXT_BODY, textAnchor="start"))
        lx += 110

    return d


# ── Section builders ───────────────────────────────────────────────────────
def build_cover(st: dict) -> list:
    flow: list = [Spacer(1, 5 * cm),
                  para("JanMitra Odisha", st["cover_title"]),
                  para("Agentic Voice-First Grievance &amp; Service Delivery Platform",
                       st["cover_sub"])]
    if HAS_ORIYA:
        tagline_style = ParagraphStyle("Tagline", parent=st["cover_sub"],
                                       fontName="NotoOriya", fontSize=18,
                                       leading=24, textColor=BRAND_ACCENT)
        flow.append(para("ମୋ ଭାଷା, ମୋ ଅଧିକାର", tagline_style))
    flow.append(para("Mo Bhasa, Mo Adhikara — My Language, My Right",
                     st["cover_sub"]))
    flow.append(Spacer(1, 3 * cm))
    flow.append(para(
        "An OpenG2P-aligned, multi-agent AI platform that lets every Odia "
        "citizen access government services and file grievances by speaking "
        "in Odia, Hindi, English, Bengali, Telugu, Santali, Kui or Ho — over "
        "a phone call. No app. No internet. No literacy required.",
        st["cover_deck"]))
    flow.append(Spacer(1, 3 * cm))
    flow.append(para("Technical Document &amp; Pilot Proposal",
                     st["cover_meta"]))
    flow.append(para("90-day pilot in Mayurbhanj, Koraput &amp; Khordha",
                     st["cover_meta"]))
    flow.append(Spacer(1, 0.4 * cm))
    flow.append(para("Prepared for the Government of Odisha",
                     st["cover_meta"]))
    return flow


def build_toc(st: dict) -> list:
    flow: list = [para("Table of Contents", st["h1"])]
    entries = [
        ("1.",  "Executive Summary"),
        ("2.",  "The Problem &amp; Why Odisha"),
        ("3.",  "Why Agentic, Not a Chatbot"),
        ("4.",  "OpenG2P-Aligned Architecture (with diagram)"),
        ("5.",  "Microservice Topology &amp; Ports"),
        ("6.",  "Canonical Data Model"),
        ("7.",  "Voice Pipeline (with user-journey diagram)"),
        ("8.",  "Inside the Orchestrator — Classification, Tools, Retrieval, Response"),
        ("9.",  "Step-by-Step Voice Tracing"),
        ("10.", "Phase Delivery Log (Phase 1 → Phase 5)"),
        ("11.", "Recurring Gotchas &amp; Lessons Learned"),
        ("12.", "Testing &amp; Quality Strategy"),
        ("13.", "Language Coverage"),
        ("14.", "Pilot KPIs, Cost &amp; Government Talking Points"),
        ("15.", "Repository Layout &amp; Conventions"),
        ("16.", "Operational Playbook"),
        ("17.", "References"),
    ]
    data = [[Paragraph(n, st["body"]), Paragraph(t, st["body"])] for n, t in entries]
    t = Table(data, colWidths=[1.4 * cm, 14.5 * cm])
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LINEBELOW", (0, 0), (-1, -1), 0.25, RULE_GREY),
    ]))
    flow.append(t)
    return flow


def build_summary(st: dict) -> list:
    flow: list = [para("1. Executive Summary", st["h1"])]
    flow.append(para(
        "Odisha has built one of India's most ambitious citizen-service stacks "
        "under the 5T framework — Mo Seva Kendra, Odisha One, e-Abhijoga, Mo "
        "Sarkar, plus flagship schemes like Subhadra Yojana, KALIA, Biju "
        "Swasthya Kalyana Yojana, Khushi, Akankshya and OSFSS. Three structural "
        "gaps remain: language exclusion, scheme discoverability, and grievance "
        "follow-through.", st["body"]))
    flow.append(para(
        "JanMitra closes all three gaps with one voice-first, multilingual, "
        "agentic AI layer that sits on top of existing Odisha infrastructure "
        "— fully compliant with OpenG2P, G2P-Connect, and India Stack standards. "
        "The citizen speaks naturally; the agent orchestrator classifies intent, "
        "calls tools across 11 microservices, files e-Abhijoga grievances, "
        "tracks SLAs, and schedules callbacks.", st["body"]))

    flow.append(para("What this document covers", st["h3"]))
    flow.extend(bullets([
        "The end-state architecture (11 services, 23 base tables + voice tracing tables, OpenG2P mapping) with a system diagram.",
        "The voice pipeline in detail with a full user-journey flow diagram — Sarvam saaras:v3 STT, gpt-4o-mini orchestrator, OpenAI TTS, PyAV transcoding.",
        "The step-by-step traceability layer added in the most recent work: voice_turn_events for stage tracing and message_audio for raw-byte archival.",
        "Every phase delivered (Phase 1 foundation through Phase 5 cloud + admin UI) with test counts.",
        "The catalogue of recurring engineering gotchas resolved during the build — proxy binary-safety, streaming WAV duration headers, asyncpg type-inference pitfalls, and more.",
        "Pilot KPIs, cost estimates, and a 90-day rollout plan for Mayurbhanj, Koraput and Khordha.",
    ], st["bullet"]))
    flow.append(para(
        "Status: 213 / 213 Python tests pass; ruff, mypy --strict, biome, and "
        "tsc --noEmit all clean; live end-to-end voice loop verified for Odia, "
        "Bengali and Telugu through the production proxy.", st["pull"]))
    return flow


def build_problem(st: dict) -> list:
    flow: list = [para("2. The Problem &amp; Why Odisha", st["h1"])]
    flow.append(para(
        "Odisha's flagship Subhadra Yojana alone has roughly 1 crore "
        "beneficiaries; KALIA serves 50 lakh farmers. e-Abhijoga handles "
        "state-wide grievance redressal. Yet most portals still require "
        "Odia literacy or English, excluding women, elderly, tribal "
        "populations (Santali, Kui, Ho speakers), and the roughly 26% of "
        "the state below the poverty line.", st["body"]))
    flow.append(para("Three structural gaps", st["h3"]))
    flow.extend(bullets([
        "<b>Language</b>: Most portals require Odia literacy or English — excluding tribal speakers and the non-literate.",
        "<b>Discovery</b>: A citizen rarely knows which of 400+ services applies to them, which department owns it, or which documents qualify.",
        "<b>Follow-through</b>: Grievances are filed but not proactively tracked or escalated; SLA breaches go unnoticed until the citizen calls back.",
    ], st["bullet"]))
    flow.append(para("Illustrative citizen call", st["h3"]))
    odia_quote = indic("ମୋର ସୁଭଦ୍ରା ଟଙ୍କା ଆସିନାହିଁ, ଦୁଇ ମାସ ହେଲା", "or")
    flow.append(para(
        f"A citizen says: {odia_quote} — \"My Subhadra payment hasn't arrived "
        "in two months.\"", st["body"]))
    flow.append(para("The agent must execute, in one continuous voice exchange:",
                     st["body"]))
    flow.extend(bullets([
        "Detect language (Odia) and authenticate via Aadhaar-linked OTP.",
        "Look up the citizen in the Social Registry and Beneficiary Registry.",
        "Check disbursement status in the SPAR (Social Payments Account Registry).",
        "Diagnose: failed NPCI mapping? E-KYC expired? Bank account dormant?",
        "If diagnosable, guide the citizen through fix steps in Odia.",
        "Otherwise file an e-Abhijoga grievance against W&amp;CD with diagnostic context attached.",
        "Set the SLA timer per Odisha Public Services Act, 2012.",
        "Schedule a callback in Odia once status changes or the SLA breaches.",
        "Log every decision to an append-only audit trail.",
    ], st["bullet"]))
    return flow


def build_agentic(st: dict) -> list:
    flow: list = [para("3. Why Agentic, Not a Chatbot", st["h1"])]
    flow.append(para(
        "Multi-step reasoning, tool use, memory across turns, conditional "
        "branching by detected language and citizen status, plus proactive "
        "callbacks on SLA breach — that is the definition of an agent. A "
        "retrieval-augmented chatbot can answer \"What is Subhadra?\"; it "
        "cannot file the grievance, diagnose the NPCI failure, schedule the "
        "callback, and emit a Hindi callback once the disbursement clears.",
        st["body"]))
    flow.append(para("Agents implemented as graph nodes", st["h3"]))
    flow.append(make_table([
        ["Agent", "Responsibility"],
        ["SchemeFinderAgent",
         "Semantic search over the scheme catalogue (pgvector + BM25 hybrid)."],
        ["EligibilityCheckerAgent",
         "Evaluates declarative JSON-Logic rules against citizen profile."],
        ["GrievanceFilerAgent",
         "Files into e-Abhijoga / department portals; mints tracking number."],
        ["StatusTrackerAgent",
         "Polls disbursement + grievance status; emits state-change events."],
        ["EscalationAgent",
         "Triggers next-level escalation on SLA breach (Cloud Run scheduled)."],
        ["CallbackAgent",
         "Schedules proactive callbacks in the citizen's language."],
    ], [4.5 * cm, 11.5 * cm], st))
    return flow


def build_architecture(st: dict) -> list:
    flow: list = [para("4. OpenG2P-Aligned Architecture", st["h1"])]
    flow.append(para(
        "JanMitra mirrors the OpenG2P reference architecture so it slots "
        "cleanly into India's emerging DPI stack and is interoperable with "
        "national systems (DigiLocker, Aadhaar, MOSIP, NPCI, PFMS).",
        st["body"]))

    flow.append(architecture_diagram())
    flow.append(para(
        "Figure 1 — Architecture overview: citizen channels feed the edge tier "
        "(Next.js BFF, voice-gateway, asr-tts) which orchestrates calls to the "
        "gpt-4o-mini agent and the eight OpenG2P-aligned backend services. "
        "External AI providers Sarvam (Indic STT) and OpenAI (TTS) sit beside "
        "the orchestrator. PostgreSQL and Redis hold all state.",
        st["diag_caption"]))

    flow.append(para("OpenG2P module mapping", st["h2"]))
    flow.append(make_table([
        ["OpenG2P Module", "JanMitra Implementation"],
        ["Social Registry (SR)",
         "social_registry + households + household_members — demographic source of truth"],
        ["Beneficiary Registry (BR)",
         "beneficiary_registry — per-program enrolments, minimal PII"],
        ["PBMS",
         "programs + eligibility_rules + entitlements — scheme catalogue + rule engine"],
        ["SPAR",
         "financial_addresses — Aadhaar-to-bank/UPI mapping"],
        ["Verification Service",
         "id_mappings + Aadhaar OTP integration"],
        ["Disbursement",
         "disbursements with NPCI/PFMS status tracking"],
        ["Consent / DEPA",
         "consent_records — granular, revocable data-sharing consent"],
    ], [5 * cm, 11 * cm], st))

    flow.append(para("Compliance posture", st["h3"]))
    flow.extend(bullets([
        "<b>Sovereignty</b>: All PII stays in Odisha SDC; uses Bhashini (GoI sovereign AI) in production. The OSS demo stack also runs entirely on-prem with Ollama qwen2.5:7b + faster-whisper + Piper.",
        "<b>Consent on every PII read</b>: reads of encrypted columns in social_registry / households / id_mappings must check consent_records for a valid non-revoked record matching the purpose, and write an audit_log row.",
        "<b>Never log decrypted PII</b>: logs, traces, error messages, exception payloads — none contain phone numbers, Aadhaar, names or addresses. All hashed or redacted before leaving the encrypted boundary.",
        "<b>Odia text round-trips cleanly</b>: UTF-8 everywhere; no ASCII assumptions in slugs, IDs, or log formatters.",
        "<b>5T alignment</b>: Transparency (audit trail), Technology (AI), Teamwork (cross-dept), Time (SLA tracking), Transformation (proactive outreach).",
    ], st["bullet"]))
    return flow


def build_microservices(st: dict) -> list:
    flow: list = [para("5. Microservice Topology &amp; Ports", st["h1"])]
    flow.append(para(
        "Eleven services run in production. Each exposes /healthz, /readyz "
        "and /metrics (Prometheus) and writes structured JSON logs to stdout. "
        "Ports below are the local-dev pinning — production uses ClusterIP "
        "service names inside GKE.", st["body"]))
    flow.append(make_table([
        ["Service", "Port", "Responsibility"],
        ["voice-gateway", "8009",
         "Telephony webhooks (Exotel TwiML), WebRTC multipart audio, voice-turn orchestration."],
        ["asr-tts-service", "8008",
         "Sarvam saaras:v3 STT + OpenAI gpt-4o-mini-tts (Bhashini-real + OSS Whisper+Piper behind a single client interface)."],
        ["orchestrator", "8000",
         "Agentic graph (gpt-4o-mini planner), Redis state, 4 tools: search_schemes, check_eligibility, file_grievance, check_disbursement_status."],
        ["social-registry", "8001",
         "OpenG2P SR — citizen CRUD, household lookup, consent-gated PII read."],
        ["scheme-service", "8002",
         "Program catalogue, pgvector + pg_trgm search, json_logic eligibility evaluator."],
        ["grievance-service", "8003",
         "Ticket CRUD, SLA calculator, e-Abhijoga adapter (FakeEAbhijogaClient in pilot)."],
        ["beneficiary-registry", "8004",
         "OpenG2P BR — enrolments, id_mappings, eKYC, entitlements."],
        ["spar-service", "8005",
         "Financial addresses (encrypted), disbursements, v_pending_payments view."],
        ["notification-service", "8006",
         "Redis Pub/Sub subscriber — SMS / WhatsApp stub channels."],
        ["audit-service", "8007",
         "audit_log read API + SLA-breach alerting via Redis PUBLISH."],
        ["auth", "8010",
         "OTP-over-SMS officer login + JWT HS256 issuance, OfficerClaims middleware."],
        ["admin-ui (Next.js)", "3001",
         "Dashboard pages: /home /grievances /conversations /evals /audit /sla /try plus /login /help /settings."],
    ], [4 * cm, 1.6 * cm, 10.4 * cm], st))

    flow.append(para("Infrastructure components", st["h3"]))
    flow.append(make_table([
        ["Component", "Local development", "Production (Odisha SDC / GKE)"],
        ["Postgres", "pgvector/pgvector:pg15 (:5432)",
         "Cloud SQL Postgres 15 HA"],
        ["Redis", "redis:7 (:6379)", "Memorystore Redis 7"],
        ["Object storage", "MinIO (:9000/:9001)",
         "GCS bucket / MinIO on SDC"],
        ["LLM", "Ollama qwen2.5:7b (:11434) or OpenAI / Anthropic",
         "Provider-abstracted via shared/clients/llm.py"],
        ["Tracing", "Langfuse (:3000)", "Self-hosted Langfuse"],
    ], [3.4 * cm, 6.3 * cm, 6.3 * cm], st))
    return flow


def build_schema(st: dict) -> list:
    flow: list = [para("6. Canonical Data Model", st["h1"])]
    flow.append(para(
        "<b>The schema is the source of truth.</b> Column names, types, "
        "constraints, and enum values in janmitra_schema.sql are canonical. "
        "Pydantic models, Alembic migrations, and service code must agree "
        "with the SQL — not the other way around.", st["body"]))

    flow.append(para("Extensions required", st["h3"]))
    flow.append(code_block(
        "CREATE EXTENSION IF NOT EXISTS \"uuid-ossp\";\n"
        "CREATE EXTENSION IF NOT EXISTS pgcrypto;\n"
        "CREATE EXTENSION IF NOT EXISTS pg_trgm;\n"
        "CREATE EXTENSION IF NOT EXISTS vector;", st["code"]))

    flow.append(para("Six logical groups (21 base tables + 2 views + 2 new tracing tables)",
                     st["h2"]))
    flow.append(make_table([
        ["Group", "Tables"],
        ["Identity &amp; Social Registry",
         "social_registry, households, household_members, id_mappings, consent_records"],
        ["Programs &amp; Beneficiaries (PBMS)",
         "departments, programs, eligibility_rules, beneficiary_registry, entitlements"],
        ["Payments (SPAR)", "financial_addresses, disbursements"],
        ["Grievance Redressal",
         "grievance_categories, sla_policies, grievances, grievance_events"],
        ["Agent / Conversation", "conversations, messages, agent_actions"],
        ["Audit &amp; Observability", "audit_log, eval_runs"],
        ["Voice Tracing (new — 2026-06-15)",
         "voice_turn_events, message_audio"],
        ["Helper Views", "v_sla_breaches, v_pending_payments"],
    ], [5.5 * cm, 10.5 * cm], st))

    flow.append(para("Highlights", st["h3"]))
    flow.extend(bullets([
        "All sensitive columns use pgcrypto for column-level encryption (full_name_enc, phone_enc, id_value_enc, account_no_enc).",
        "consent_records enforces DEPA-style granular, revocable consent before any cross-program data access.",
        "agent_actions records every tool call with input, output, latency, cost, and reasoning trace — full explainability for RTI compliance.",
        "id_mappings supports multiple ID types per person (Aadhaar, ration card, voter ID, MOSIP, MSK) — UNIQUE on (id_type, id_value_hash).",
        "JSONB fields allow low-code extensibility — new schemes added without DDL changes.",
        "embedding vector(1024) on programs for pgvector + multilingual-e5-large semantic search; ivfflat index with lists=50.",
    ], st["bullet"]))

    flow.append(para("Seed coverage at provisioning time", st["h3"]))
    flow.extend(bullets([
        "<b>Departments (8)</b>: WCD, AGRI, HEALTH, FCS, SME, ST_SC, REV, GA — with Odia names and e-Abhijoga mappings.",
        "<b>Programs (6)</b>: SUBHADRA, KALIA, BSKY, KHUSHI, AKANKSHYA, OSFSS — names in English + Odia, benefit metadata, launch dates, portal URLs.",
        "<b>Grievance categories (8)</b>: PAYMENT_FAILURE, EKYC_PENDING, ELIGIBILITY_REJECT, DOC_MISSING, RATION_NOT_RECEIVED, SCHEME_INFO, STATUS_INQUIRY, CORRUPTION.",
        "<b>SLA policies (6+)</b>: aligned with Odisha Public Services Act, 2012 — e.g. WCD/PAYMENT_FAILURE = 24h first response, 336h (14 days) resolution; GA/CORRUPTION = 30 days.",
        "<b>Synthetic citizens (10,000)</b>: distributed across Mayurbhanj (0.41), Koraput (0.23), Khordha (0.36) by Census-2011 weight; Verhoeff-invalid Aadhaar + synthetic 9000-XXXXXX phone range.",
    ], st["bullet"]))

    flow.append(PageBreak())
    flow.append(para("Key DDL excerpts", st["h2"]))
    flow.append(para("social_registry (PII, encrypted, consent-gated)", st["h3"]))
    flow.append(code_block(
        "CREATE TABLE social_registry (\n"
        "    citizen_id          UUID PRIMARY KEY\n"
        "                        DEFAULT uuid_generate_v4(),\n"
        "    full_name_enc       BYTEA NOT NULL,   -- pgp_sym_encrypt\n"
        "    full_name_odia      TEXT,\n"
        "    date_of_birth       DATE NOT NULL,\n"
        "    gender              TEXT CHECK\n"
        "                        (gender IN ('M','F','O','U')),\n"
        "    phone_enc           BYTEA,            -- encrypted\n"
        "    phone_hash          TEXT,             -- SHA-256 lookup\n"
        "    preferred_language  TEXT NOT NULL DEFAULT 'or'\n"
        "        CHECK (preferred_language IN\n"
        "          ('or','hi','en','sat','kui','ho','bn','te')),\n"
        "    district            TEXT NOT NULL,\n"
        "    caste_category      TEXT CHECK\n"
        "                        (caste_category IN\n"
        "                         ('GEN','OBC','SC','ST','PVTG')),\n"
        "    bpl_status          BOOLEAN DEFAULT FALSE,\n"
        "    household_id        UUID REFERENCES households(household_id)\n"
        ");", st["code"]))

    flow.append(para("grievances (SLA-tracked, channel-aware, multilingual)",
                     st["h3"]))
    flow.append(code_block(
        "CREATE TABLE grievances (\n"
        "    grievance_id         UUID PRIMARY KEY\n"
        "                         DEFAULT uuid_generate_v4(),\n"
        "    tracking_no          TEXT UNIQUE NOT NULL,\n"
        "    eabhijoga_ref        TEXT,\n"
        "    citizen_id           UUID NOT NULL\n"
        "                         REFERENCES social_registry(citizen_id),\n"
        "    department_id        TEXT NOT NULL\n"
        "                         REFERENCES departments(department_id),\n"
        "    category_id          TEXT\n"
        "                         REFERENCES grievance_categories(category_id),\n"
        "    description          TEXT NOT NULL,    -- original language\n"
        "    description_en       TEXT,             -- translation\n"
        "    language             TEXT DEFAULT 'or',\n"
        "    channel              TEXT NOT NULL CHECK (channel IN\n"
        "       ('voice','whatsapp','sms','web','msk','agent')),\n"
        "    status               TEXT NOT NULL DEFAULT 'open' CHECK\n"
        "       (status IN ('open','acknowledged','in_progress',\n"
        "                   'resolved','closed','escalated','reopened')),\n"
        "    sla_first_response_by TIMESTAMPTZ,\n"
        "    sla_resolution_by     TIMESTAMPTZ\n"
        ");", st["code"]))

    flow.append(para("New: voice_turn_events", st["h3"]))
    flow.append(code_block(
        "CREATE TABLE voice_turn_events (\n"
        "    event_id        UUID PRIMARY KEY\n"
        "                    DEFAULT uuid_generate_v4(),\n"
        "    conversation_id UUID NOT NULL\n"
        "        REFERENCES conversations(conversation_id) ON DELETE CASCADE,\n"
        "    turn_no         INT  NOT NULL,\n"
        "    stage           TEXT NOT NULL,   -- gateway.received | asr |\n"
        "                                     -- orchestrator | tts |\n"
        "                                     -- gateway.respond\n"
        "    started_at      TIMESTAMPTZ NOT NULL DEFAULT now(),\n"
        "    duration_ms     INT,\n"
        "    ok              BOOLEAN NOT NULL,\n"
        "    error_type      TEXT,\n"
        "    error_message   TEXT,\n"
        "    metadata        JSONB\n"
        ");\n"
        "CREATE INDEX idx_voice_turn_events_conv\n"
        "    ON voice_turn_events (conversation_id, turn_no, started_at);",
        st["code"]))

    flow.append(para("New: message_audio (raw bytes archived per turn)", st["h3"]))
    flow.append(code_block(
        "CREATE TABLE message_audio (\n"
        "    audio_id        UUID PRIMARY KEY\n"
        "                    DEFAULT uuid_generate_v4(),\n"
        "    conversation_id UUID NOT NULL\n"
        "        REFERENCES conversations(conversation_id) ON DELETE CASCADE,\n"
        "    turn_no         INT  NOT NULL,\n"
        "    role            TEXT NOT NULL\n"
        "                    CHECK (role IN ('citizen','agent')),\n"
        "    mime_type       TEXT NOT NULL,\n"
        "    audio_bytes     BYTEA NOT NULL,\n"
        "    bytes_len       INT  NOT NULL,\n"
        "    sample_rate_hz  INT,\n"
        "    duration_ms     INT\n"
        ");", st["code"]))
    return flow


def build_voice_pipeline(st: dict) -> list:
    flow: list = [para("7. Voice Pipeline — Sarvam ASR + gpt-4o-mini + OpenAI TTS",
                       st["h1"])]
    flow.append(para(
        "The voice loop crosses three services and four external API calls "
        "per turn. End-to-end latency on a 2-second Odia utterance: about "
        "5.4 seconds (Sarvam ~0.4s + orchestrator ~2.0s + TTS ~3.0s).",
        st["body"]))

    flow.append(voice_flow_diagram())
    flow.append(para(
        "Figure 2 — End-to-end user voice journey. Every box on the path "
        "writes a row to voice_turn_events; citizen and agent audio bytes "
        "land in message_audio. A single SQL query reconstructs any "
        "conversation step-by-step.", st["diag_caption"]))

    flow.append(para("JSON response envelope (new shape)", st["h3"]))
    flow.append(code_block(
        "{\n"
        "  \"conversation_id\":   \"46d238f5-9dcc-4822-a889-a6ded89677ad\",\n"
        "  \"turn_no\":           1,\n"
        "  \"user_text\":         \"...\",    // transcribed citizen speech\n"
        "  \"assistant_text\":    \"...\",    // agent reply in citizen lang\n"
        "  \"language_detected\": \"or\",\n"
        "  \"reply_language\":    \"or\",\n"
        "  \"audio_base64\":      \"UklGRiQ...\",  // synthesized WAV\n"
        "  \"audio_mime\":        \"audio/wav\"\n"
        "}", st["code"]))
    flow.append(para(
        "Before this change, /voice/audio returned only raw WAV bytes; the "
        "admin-ui relied on a separate SSE stream to deliver the transcript, "
        "which never fired on the voice path. With the new envelope the UI "
        "resolves the user-turn skeleton, appends the assistant turn, and "
        "starts playback — all from one round-trip.", st["body"]))

    flow.append(para("Why Sarvam saaras:v3", st["h3"]))
    flow.extend(bullets([
        "<b>Native Indic coverage</b>: Odia, Hindi, Bengali, Tamil, Telugu, Marathi, Gujarati, Kannada, Malayalam, Punjabi — all first-class. OpenAI's transcription API rejects language=or with HTTP 400 (Odia not in its ISO allowlist).",
        "<b>Built and hosted in India</b>: stronger sovereignty story for a Government of Odisha pilot than US-hosted transcription.",
        "<b>Trade-off accepted</b>: 30-second max audio per realtime call. We work around this with PyAV pre-transcoding (browser MediaRecorder's missing EBML duration causes Sarvam to treat finite clips as unbounded).",
    ], st["bullet"]))

    flow.append(para("OSS demo mode (fully offline)", st["h3"]))
    flow.append(para(
        "Toggle JANMITRA_LOCAL_LLM=1 and JANMITRA_VOICE_MODE=oss to swap "
        "every external provider for a locally-hosted equivalent: Ollama "
        "qwen2.5:7b (4 GB, ~2 s/token on M2/M4 Metal) for the LLM, "
        "faster-whisper base (74 MB) for ASR, and Piper TTS (~150 MB voices) "
        "for synthesis. Total cost per turn: Rs.&nbsp;0.00. Cloud mode (gpt-4o-mini) "
        "averages roughly Rs.&nbsp;0.04 per turn.", st["body"]))
    return flow


def build_orchestrator(st: dict) -> list:
    flow: list = [para("8. Inside the Orchestrator — Classification, Tools, Retrieval, Response",
                       st["h1"])]
    flow.append(para(
        "After the speech-to-text stage returns user_text, the orchestrator "
        "service (port 8000) runs a single bounded agentic loop. There is no "
        "separate \"intent classifier\" model — the LLM itself classifies the "
        "request through its choice of which tool to call (or to skip tools "
        "and answer directly). All five tools, their JSON Schemas, and the "
        "behavioural guardrails are defined in services/orchestrator/.",
        st["body"]))

    flow.append(orchestrator_loop_diagram())
    flow.append(para(
        "Figure 3 — The orchestrator agentic loop. Each turn flows through "
        "two safety pre-checks, a system prompt augmented with the citizen's "
        "social-registry ID, and a tool-use loop that re-prompts the LLM "
        "after every batch of tool results until the model emits a final "
        "natural-language answer.", st["diag_caption"]))

    # ─── Classification ────────────────────────────────────────────
    flow.append(para("8.1  How the user query gets classified", st["h2"]))
    flow.append(para(
        "Classification is implicit. The LLM (gpt-4o-mini by default; "
        "overridable via JANMITRA_AGENT_MODEL) receives the system prompt, "
        "the conversation history, and the full list of tool definitions. "
        "Its first decision per turn is one of:", st["body"]))
    flow.extend(bullets([
        "<b>Direct answer</b> — the request is conversational, a follow-up clarification, or an out-of-scope question the agent should politely decline. The LLM emits text-only output and the turn ends.",
        "<b>One or more tool_use blocks</b> — the LLM has classified the request as actionable. The orchestrator executes every tool call, returns the JSON results to the LLM, and re-prompts. The loop continues until the LLM emits a final text answer with no further tool calls.",
        "<b>Refusal</b> — guardrail or injection guard tripped pre-LLM (see pre-checks below). No LLM call is made.",
    ], st["bullet"]))
    flow.append(para(
        "The system prompt (services/orchestrator/graph.py::SYSTEM_PROMPT) "
        "instructs the LLM to be voice-first (no Markdown, short sentences), "
        "to call get_citizen_profile <i>first</i> before recommending any "
        "scheme, to limit search_schemes to AT MOST TWICE per turn, and to "
        "apply a quick demographic sanity-check against target_population "
        "text before calling check_eligibility. This is how the LLM is "
        "steered toward correct scheme recommendations rather than blanket "
        "guessing.", st["body"]))

    flow.append(para("Pre-LLM safety pipeline", st["h3"]))
    flow.append(make_table([
        ["Check", "Configuration", "On hit"],
        ["PromptInjectionGuard (regex)",
         "20+ patterns in shared/security/guard.py; multilingual; "
         "matches \"ignore previous instructions\", roleplay attempts, "
         "system-prompt extraction, scheme-fabrication requests.",
         "audit_log('guard.blocked'), polite refusal in citizen's language, "
         "no LLM call."],
        ["ConversationGuardrails",
         "max_turns=30 · max_cost_inr=Rs. 8.00 · max_total_tokens=50,000 · "
         "max_same_tool_in_a_row=6.",
         "audit_log('guardrail.blocked'), handoff=True, multilingual refusal."],
    ], [4 * cm, 8 * cm, 4 * cm], st))

    # ─── Tools ────────────────────────────────────────────────────
    flow.append(para("8.2  Tools available to the agent (5 total)", st["h2"]))
    flow.append(para(
        "Tool definitions live in services/orchestrator/tools.py with full "
        "JSON Schemas. The LLM receives them in Anthropic native format; "
        "the OpenAI compatibility layer in shared/clients/llm.py translates "
        "tool_use / tool_result blocks on the wire.", st["body"]))
    flow.append(make_table([
        ["Tool", "Purpose", "Backend service"],
        ["get_citizen_profile",
         "Fetch the citizen's demographics (age, gender, caste, district, "
         "household_income annualised, BPL, disability). Must be called "
         "first before scheme recommendations.",
         "social-registry :8001 — GET /citizens/{id} + /households/{id}"],
        ["search_schemes",
         "Keyword search over the Odisha scheme catalogue. Returns up to 5 "
         "candidates with code, name, benefit_type, benefit_amount, and "
         "target_population — used for the demographic sanity check.",
         "scheme :8002 — GET /schemes/search?q=...&amp;limit=5 (pgvector + pg_trgm)"],
        ["check_eligibility",
         "Evaluates each eligibility_rules row for a specific program code "
         "against the citizen's profile via json_logic. Returns a "
         "rule-by-rule pass/fail breakdown plus an all_passed boolean.",
         "scheme :8002 — POST /schemes/{code}/eligibility"],
        ["file_grievance",
         "Files a formal grievance against an Odisha department. Mints a "
         "tracking_no (GRIV-YYYYMMDD-NNNNNN), sets SLA timers from "
         "sla_policies, and (in production) forwards to e-Abhijoga.",
         "grievance :8003 — POST /grievances"],
        ["check_disbursement_status",
         "Queries pending disbursements for the citizen — entitlement_id, "
         "scheme, amount, due_date, disbursement_status (initiated / "
         "processing / failed / on-hold), failure_reason.",
         "spar :8005 — GET /citizens/{id}/pending-payments (v_pending_payments view)"],
    ], [4 * cm, 7 * cm, 5 * cm], st))

    # ─── Retrieval ─────────────────────────────────────────────────
    flow.append(para("8.3  How data is retrieved", st["h2"]))
    flow.append(para(
        "Every tool invocation is a typed cross-service HTTP call wrapped in "
        "shared/clients/http_retry.py::fetch_with_retry — three attempts with "
        "exponential backoff on 5xx, ConnectError, and ReadTimeout. The "
        "orchestrator never touches Postgres directly for citizen data; it "
        "always goes through the owning microservice so the consent gate, "
        "audit log, and encryption boundary stay enforced.",
        st["body"]))

    flow.append(para("Single-tool example — search_schemes implementation",
                     st["h3"]))
    flow.append(code_block(
        "async def _search_schemes(args: dict[str, Any]) -> Any:\n"
        "    async with httpx.AsyncClient(timeout=10) as client:\n"
        "        resp = await fetch_with_retry(\n"
        "            client, \"GET\",\n"
        "            f\"{SCHEME_URL}/schemes/search\",\n"
        "            params={\"q\": args[\"query\"], \"limit\": 5},\n"
        "        )\n"
        "    resp.raise_for_status()\n"
        "    results = resp.json()\n"
        "    return {\n"
        "        \"schemes\": [\n"
        "            {\n"
        "                \"code\": r[\"code\"],\n"
        "                \"name\": r[\"name_en\"],\n"
        "                \"benefit_type\": r.get(\"benefit_type\"),\n"
        "                \"benefit_amount\": str(r[\"benefit_amount\"])\n"
        "                                  if r.get(\"benefit_amount\") else None,\n"
        "                \"target_population\": r.get(\"target_population\"),\n"
        "            }\n"
        "            for r in results\n"
        "        ]\n"
        "    }", st["code"]))

    flow.append(para("Why retrieval flows through services, not direct SQL",
                     st["h3"]))
    flow.extend(bullets([
        "<b>Consent gate</b>: PII reads in social-registry go through shared/security/pii.py::read_pii_with_consent — checks consent_records, writes audit_log. Direct SQL would bypass this.",
        "<b>Encryption boundary</b>: full_name_enc / phone_enc / id_value_enc / account_no_enc stay encrypted at the column level; only the owning service holds the key and decrypts via pgp_sym_decrypt.",
        "<b>Schema isolation</b>: each service owns its tables. The orchestrator never imports the SR/BR Pydantic models directly — it talks to HTTP endpoints, so a schema change in one service cannot accidentally break the agent.",
        "<b>Error handling</b>: execute_tool() catches httpx.HTTPStatusError, RequestError, and any unexpected Exception, returning a JSON {error, detail} blob. The LLM sees the error and can decide whether to retry, ask the citizen, or apologise gracefully — it never sees a Python traceback.",
        "<b>Observability</b>: each tool call writes an agent_actions row (conversation_id, agent_name, tool_name, tool_input JSONB, tool_output JSONB, model_used, latency_ms, tokens, cost, status). One SELECT reconstructs every action the agent took.",
    ], st["bullet"]))

    # ─── Response ──────────────────────────────────────────────────
    flow.append(para("8.4  How the response is generated", st["h2"]))
    flow.append(para(
        "After zero or more tool-call iterations, the LLM eventually emits "
        "text-only output. This is the assistant's final reply for the turn. "
        "The orchestrator returns a JSON response to the caller and persists "
        "the transcript:", st["body"]))
    flow.append(code_block(
        "{\n"
        "  \"conversation_id\": \"<uuid>\",\n"
        "  \"assistant_text\":  \"...\",   // final natural-language reply\n"
        "  \"language\":        \"or\"     // matches the citizen's language\n"
        "}", st["code"]))
    flow.append(para("Per-turn side effects", st["h3"]))
    flow.extend(bullets([
        "<b>messages table</b>: durable transcript — one row for the citizen turn (role='citizen', content_original=user_text) and one for the agent (role='agent', content_original=assistant_text).",
        "<b>agent_actions table</b>: one row per tool call with full JSONB input/output and timing.",
        "<b>conversations.total_tokens / total_cost_inr</b>: incremented by every LLM call; powers the ConversationGuardrails cost cap.",
        "<b>Langfuse spans</b>: best-effort tracing of the LLM call and each tool span (LANGFUSE_SECRET_KEY env; gracefully no-ops if absent).",
        "<b>voice_turn_events row \"orchestrator\"</b>: written by the voice-gateway's VoicePipelineTracer with duration_ms, ok, and the redacted assistant_text length.",
    ], st["bullet"]))

    flow.append(para("Worked example — a Subhadra payment query", st["h3"]))
    flow.append(make_table([
        ["Step", "What the agent does", "Why"],
        ["1",
         "get_citizen_profile(citizen_id) → {age: 34, gender: F, district: Khordha, household_income: 180000, bpl_status: true}",
         "Establishes the demographic context for any subsequent eligibility decision."],
        ["2",
         "search_schemes(query=\"subhadra payment\") → 1 result, code=SUBHADRA, target_population=\"Women aged 21-60 in Odisha, income &lt; 2.5L\"",
         "Citizen asked specifically about Subhadra; one targeted catalogue lookup."],
        ["3",
         "check_eligibility(SUBHADRA, profile) → all_passed=true (age, gender, income, residence rules pass)",
         "Confirms the citizen qualifies before answering with confidence."],
        ["4",
         "check_disbursement_status(citizen_id) → 1 pending payment, scheme=SUBHADRA, amount=5000, disbursement_status='failed', failure_reason='aadhaar_unmapped'",
         "Citizen reported non-receipt; verifies the actual disbursement state."],
        ["5",
         "file_grievance(citizen_id, department_id=\"WCD\", title=\"Subhadra payment not received\", description=\"...\", channel=\"voice\") → tracking_no=GRIV-20260615-000123",
         "Citizen confirms; agent files the grievance with full diagnostic context."],
        ["6",
         "Final text reply (in Odia): explains that the issue is an unmapped Aadhaar-bank link, gives the tracking number, and tells the citizen the W&amp;CD helpline (181) plus the SLA (14 days).",
         "Conversational close — voice-first, no Markdown, short sentences."],
    ], [1 * cm, 9 * cm, 6 * cm], st))

    return flow


def build_tracing(st: dict) -> list:
    flow: list = [para("9. Step-by-Step Voice Tracing", st["h1"])]
    flow.append(para(
        "Every voice turn is now persisted to the database stage-by-stage. "
        "A single SQL query reconstructs the complete trajectory of any "
        "conversation — useful for live debugging, RTI replies, eval "
        "harnesses, and pitch demos.", st["body"]))

    flow.append(para("Stages persisted per turn", st["h3"]))
    flow.append(make_table([
        ["Stage", "Description", "Captured fields"],
        ["gateway.received",
         "voice-gateway received the multipart upload.",
         "audio_bytes, source_language, mime"],
        ["asr",
         "asr-tts-service → SarvamASRClient → saaras:v3.",
         "detected_language, user_text_redacted, latency_ms, model"],
        ["orchestrator",
         "POST /conversations/{id}/turn → gpt-4o-mini tool-calling loop.",
         "assistant_text_redacted, reply_language"],
        ["tts",
         "OpenAI gpt-4o-mini-tts synthesis.",
         "language, wav_bytes, latency_ms"],
        ["gateway.respond",
         "JSON envelope built and returned.",
         "response_bytes, user_text_len, assistant_text_len"],
    ], [3.4 * cm, 6.6 * cm, 6 * cm], st))

    flow.append(para("Tracer API (Python)", st["h3"]))
    flow.append(code_block(
        "tracer = VoicePipelineTracer(conversation_id, turn_no, session_factory)\n"
        "try:\n"
        "    await tracer.event('gateway.received', audio_bytes=len(blob))\n"
        "    await tracer.save_audio('citizen', blob, mime='audio/webm')\n"
        "    async with tracer.stage('asr', source_language='or') as obs:\n"
        "        result = await sarvam.transcribe(blob, source_language='or')\n"
        "        obs['detected_language'] = result['language_detected']\n"
        "        obs['user_text']         = result['text']\n"
        "    # ... orchestrator + tts stages ...\n"
        "finally:\n"
        "    await tracer.flush()   # batched INSERT, runs on success AND fail",
        st["code"]))

    flow.append(para("Operator queries", st["h3"]))
    flow.append(code_block(
        "-- Full trace of a single conversation, in order\n"
        "SELECT turn_no, stage, ok, duration_ms,\n"
        "       error_type, error_message\n"
        "FROM   voice_turn_events\n"
        "WHERE  conversation_id = $1\n"
        "ORDER  BY turn_no, started_at;", st["code"]))
    flow.append(code_block(
        "-- Replay the citizen audio (debugging / RTI)\n"
        "SELECT mime_type, bytes_len, audio_bytes\n"
        "FROM   message_audio\n"
        "WHERE  conversation_id = $1\n"
        "  AND  turn_no = $2\n"
        "  AND  role = 'citizen';", st["code"]))
    flow.append(code_block(
        "-- Pipeline latency p95 by stage, last 24 hours\n"
        "SELECT stage,\n"
        "       percentile_cont(0.50) WITHIN GROUP\n"
        "         (ORDER BY duration_ms) AS p50,\n"
        "       percentile_cont(0.95) WITHIN GROUP\n"
        "         (ORDER BY duration_ms) AS p95,\n"
        "       count(*) FILTER (WHERE NOT ok) AS failures,\n"
        "       count(*)                       AS total\n"
        "FROM   voice_turn_events\n"
        "WHERE  started_at > now() - interval '24 hours'\n"
        "GROUP  BY stage\n"
        "ORDER  BY p95 DESC;", st["code"]))

    flow.append(para("PII contract preserved", st["h3"]))
    flow.extend(bullets([
        "Text fields (text, user_text, assistant_text, transcript) go through redact_text() before JSON-encoding into the metadata JSONB column — Aadhaar / phone / PAN / email regex-scrubbed.",
        "Raw bytes are reduced to <name>_bytes length only in metadata.",
        "Audio bytes themselves are stored in message_audio (encrypted at rest at the Postgres layer). Export requires an officer with the right role + a written justification, audited in audit_log.",
    ], st["bullet"]))
    return flow


def build_phases(st: dict) -> list:
    flow: list = [para("10. Phase Delivery Log (Phase 1 → Phase 5)", st["h1"])]
    flow.append(para(
        "Each phase shipped with passing tests, ruff-clean code, mypy --strict "
        "clean, and updated rolling state in CLAUDE.md.", st["body"]))

    sections = [
        ("Phase 1 — Foundation (27 tests)", [
            "Monorepo scaffold (pyproject.toml, docker-compose, Makefile, .env.example).",
            "shared/models — Pydantic mirroring SQL (identity, programs, grievances, payments, audit, conversation, views).",
            "shared/clients — db.py, llm.py (provider abstraction, cost-tracking), redis_client.py.",
            "shared/security/pii.py — consent gate + PII encrypt/decrypt with audit_log writes.",
            "Alembic initial migration embeds janmitra_schema.sql verbatim.",
            "10,000 Census-derived synthetic citizens via Ollama — Verhoeff-invalid Aadhaar, synthetic 9000-XXXXXX phones.",
            "3 services live: social-registry (8001), scheme (8002), grievance (8003).",
            "Orchestrator skeleton with 4 tools + typer CLI demo harness.",
        ]),
        ("Phase 2 — Remaining services + Redis state (40 tests)", [
            "beneficiary-registry (8004): OpenG2P BR — households, enrolments, id_mappings, eKYC, entitlements.",
            "spar-service (8005): financial addresses (encrypted), disbursements, v_pending_payments view.",
            "notification-service (8006): Redis Pub/Sub → SMS/WhatsApp stubs.",
            "audit-service (8007): audit_log read APIs, SLA-breach stats + alerting.",
            "RedisStateStore for orchestrator multi-turn state.",
        ]),
        ("Phase 3 — Voice (17 tests)", [
            "asr-tts-service (8008): Bhashini-compatible interface (Fake / Real / OpenSource), STT/TTS/lang-detect.",
            "voice-gateway (8009): Exotel incoming + recording webhooks, WebRTC multipart /voice/audio, text-bypass /voice/text.",
            "Orchestrator HTTP API: /conversations + /conversations/{id}/turn lifecycle endpoints.",
            "End-to-end Odia voice turn working through CLI.",
        ]),
        ("Phase 4 — Safety, evals, observability (52 tests)", [
            "ConversationGuardrails — max-turns, max-cost-inr, max-tokens, max-same-tool with multilingual refusal.",
            "PromptInjectionGuard with 20+ adversarial patterns; multilingual canned refusal.",
            "shared/observability/redaction.py — Aadhaar / phone / email / PAN scrubber as structlog processor.",
            "Langfuse trace integration in shared/clients/llm.py.",
            "tests/eval/scenarios.yaml — 50 scenarios across 6 categories.",
            "tests/eval/run_eval.py — CLI runner, FakeLLMClient + real-LLM mode, writes eval_runs DB row.",
        ]),
        ("Phase 5 — Cloud + Admin UI + Pitch (23 tests)", [
            "services/admin-ui — Next.js 15 App Router with dark-mode design system; pages /home /grievances /conversations /evals /audit /sla /try plus /login /help /settings/*.",
            "services/auth (8010) — OTP-over-SMS + JWT HS256 + OfficerClaims middleware.",
            "Terraform modules for GKE / Cloud SQL / Memorystore / GCS.",
            "Helm umbrella chart with sub-charts per service, ingress-nginx + cert-manager + HPA.",
            "GitHub Actions CI/CD: lint + typecheck + pytest on PR; build + push + helm upgrade on merge.",
        ]),
        ("Post-Phase-5 hardening (2026-06-13 → 2026-06-15)", [
            "OSS demo stack default (Whisper + Piper + Ollama) — full offline mode for Government demos.",
            "Live cloud stack: OpenAI gpt-4o-mini for LLM (cost discipline: gpt-4o-mini only), OpenAI gpt-4o-mini-tts for TTS.",
            "Sarvam saaras:v3 STT for Indic-native transcription — replaces OpenAI for Odia, Hindi, Bengali, Telugu.",
            "Critical fix: Next.js BFF proxy was UTF-8-decoding multipart bodies (corrupting audio). Switched to req.arrayBuffer() + streamed upstream.body.",
            "voice_turn_events + message_audio tables and the VoicePipelineTracer.",
            "JSON response envelope for /voice/audio fixes \"stuck transcribing\" UX bug.",
            "Telugu + Bengali added to language picker — both verified end-to-end through Sarvam.",
        ]),
    ]
    for title, items in sections:
        flow.append(para(title, st["h2"]))
        flow.extend(bullets(items, st["bullet"]))
    return flow


def build_gotchas(st: dict) -> list:
    flow: list = [para("11. Recurring Gotchas &amp; Lessons Learned", st["h1"])]
    flow.append(para(
        "Engineering gotchas catalogued in CLAUDE.md §7 over the build. "
        "Each entry: the symptom and the durable fix. Committed to the "
        "repo so future work doesn't re-discover them.", st["body"]))

    gotchas = [
        ("Next.js Route Handler proxy: NEVER await req.text() on binary",
         "A BFF proxy that reads the request body with await req.text() runs a UTF-8 decoder over the raw bytes; "
         "every byte that isn't valid UTF-8 becomes U+FFFD (EF BF BD). The multipart structure (ASCII boundaries) "
         "survives but every binary part is silently corrupted — Content-Length roughly triples. "
         "Fix: forward with await req.arrayBuffer(); stream upstream.body straight to NextResponse for the response side."),
        ("Voice-gateway form field is source_language, NOT language",
         "/voice/audio reads source_language: str = Form(default='or'). If the frontend sends language=hi, "
         "FastAPI silently keeps the default 'or' (no 422 because of the default) and asr-tts transcribes with the wrong language hint. "
         "Always send source_language."),
        ("OpenAI TTS streaming WAV containers have RIFF size 0xFFFFFFFF",
         "A streamed WAV download leaves the RIFF chunk size as 0xFFFFFFFF (unknown length). Sarvam reads this as "
         "unbounded and rejects with 'Audio duration exceeds 30 seconds' — even for a 2-second file. "
         "Fix: patch the RIFF + data chunk sizes to the actual byte lengths before forwarding."),
        ("Browser MediaRecorder WebM has no EBML duration",
         "MediaRecorder emits 'streaming' WebM clusters without a final EBML Duration element. Sarvam treats it as "
         "unbounded and 400s with the same 'exceeds 30s' error. Fix: decode to mono 16-bit PCM WAV via PyAV before calling Sarvam."),
        ("asyncpg nullable param type ambiguity",
         "text('(:cat IS NULL OR col = :cat)') fails with AmbiguousParameterError when :cat is None. "
         "Split into two queries: one without the param (when None), one with it. Don't try ::TEXT casts."),
        ("pytest-asyncio 1.x event-loop",
         "Session-scoped fixtures share asyncpg connections tied to the session event loop. Requires both "
         "asyncio_default_fixture_loop_scope = 'session' AND asyncio_default_test_loop_scope = 'session' in pyproject.toml."),
        ("httpx.Response.raise_for_status() requires a request",
         "Bare httpx.Response(200, json=...) in tests throws RuntimeError on raise_for_status(). "
         "Use unittest.mock.Mock() with stubbed raise_for_status + json for sync httpx unit tests."),
        ("conversations.channel enum",
         "Valid values are voice / whatsapp / sms / web only. 'cli' is rejected by the CHECK constraint."),
        ("asyncpg JSONB insert",
         "Use CAST(:param AS jsonb) with json.dumps() strings. The ::jsonb inline cast after a named param doesn't work."),
        ("agent_actions NOT NULL columns",
         "agent_name TEXT NOT NULL is required — INSERTs without it raise ProgrammingError swallowed silently by "
         "the best-effort logger. Always include agent_name."),
        ("session.commit() inside a session fixture closes the outer transaction",
         "The session fixture begins an explicit transaction via txn = await s.begin(). Calling session.commit() "
         "inside a test commits THAT transaction, making txn.rollback() at teardown raise ResourceClosedError. "
         "Use session_factory() with explicit commit instead."),
        ("structlog.configure() is a global mutation",
         "PrintLoggerFactory(file=sys.stdout) captures sys.stdout at call time. When capsys is active, sys.stdout "
         "is a capture buffer that is closed after the test. Fix: autouse fixture that calls configure_logging() "
         "after each test that calls structlog.configure()."),
        ("Biome noArrayIndexKey suppression must be inside the JSX element",
         "// biome-ignore ... placed before &lt;div is flagged as suppressions/unused. Place it as a JSX comment "
         "({/* biome-ignore */}) or inside the element directly above the key prop."),
        ("dialog role replacement",
         "biome a11y/useSemanticElements flags &lt;div role='dialog'&gt;. Replace with &lt;dialog open&gt; and "
         "update any useRef&lt;HTMLDivElement&gt; to useRef&lt;HTMLDialogElement&gt;."),
        ("@pytest.mark.slow must be excluded via addopts",
         "Documenting the marker is not enough — tests that require downloaded models will always fail in CI. "
         "Add addopts = \"-m 'not slow'\" to [tool.pytest.ini_options]."),
        ("asyncio.run() in sync test functions",
         "When asyncio_default_test_loop_scope = 'session', pytest-asyncio creates and closes a single event loop. "
         "By the time a sync test runs, that loop may already be closed. Always use asyncio.run(coro)."),
        ("Biome organizeImports order",
         "Biome sorts @/ (path-aliased local) imports BEFORE external package imports, opposite of the ESLint "
         "convention. Run biome format --write or pnpm lint --fix instead of reordering by hand."),
    ]
    for title, body in gotchas:
        flow.append(para(title, st["h3"]))
        flow.append(para(body, st["body"]))
    return flow


def build_testing(st: dict) -> list:
    flow: list = [para("12. Testing &amp; Quality Strategy", st["h1"])]
    flow.append(para(
        "Quality is enforced by automation on every PR. The build is broken "
        "if any of the following fail. As of 2026-06-15: 213 / 213 Python "
        "tests pass; ruff, mypy --strict, biome, and tsc --noEmit are clean.",
        st["body"]))
    flow.append(make_table([
        ["Layer", "Tool", "Configuration"],
        ["Python lint", "ruff",
         "rules: E F W I UP B SIM RUF; line-length 100; py312"],
        ["Python types", "mypy --strict",
         "strict on shared.* and services.*; tests check untyped defs only"],
        ["Python tests", "pytest + pytest-asyncio",
         "asyncio_mode=auto; session-scoped loop; slow tests excluded"],
        ["TypeScript types", "tsc --noEmit", "strict mode"],
        ["TypeScript lint + format", "biome",
         "biome check . / biome format --write"],
        ["End-to-end (voice)", "pytest test_voice_e2e.py",
         "Mocked Sarvam + OpenAI; full FastAPI via httpx ASGI transport"],
        ["Eval harness", "tests/eval/run_eval.py",
         "50 scenarios; passes if pass_rate ≥ 0.80; writes eval_runs row"],
        ["CI/CD", "GitHub Actions",
         "lint + typecheck + pytest on PR; build + push + helm on merge"],
    ], [3.4 * cm, 3.6 * cm, 9 * cm], st))

    flow.append(para("Test breakdown by phase", st["h3"]))
    flow.append(make_table([
        ["Phase", "Added", "Cumulative"],
        ["Phase 1 — Foundation", "27", "27"],
        ["Phase 2 — Remaining services", "40", "67"],
        ["Phase 3 — Voice", "17", "84"],
        ["Phase 4 — Safety + evals", "52", "136"],
        ["Phase 5 — Admin UI + cloud", "23", "159"],
        ["Phase 5 hardening", "29", "188"],
        ["OSS stack + Sarvam + voice tracing", "25", "213"],
    ], [8.5 * cm, 3.5 * cm, 4 * cm], st))

    flow.append(para("Cost discipline", st["h3"]))
    flow.append(para(
        "Every LLM call goes through shared/clients/llm.py — logs tokens, "
        "latency, and INR cost. Default runtime model is gpt-4o-mini "
        "($0.15 / $0.60 per Mtok); Sonnet 4.6 reserved for harder reasoning. "
        "USD→INR conversion lives in a constant. Per-conversation token "
        "budgets enforce a hard ceiling via ConversationGuardrails; overruns "
        "abort the turn and return a multilingual refusal.", st["body"]))
    return flow


def build_languages(st: dict) -> list:
    flow: list = [para("13. Language Coverage", st["h1"])]
    flow.append(para(
        "JanMitra supports eight languages covering the Odisha pilot, all "
        "four neighbouring states, and the three tribal languages spoken in "
        "the pilot districts.", st["body"]))
    flow.append(make_table([
        ["Code", "Language", "Coverage", "Sarvam STT", "OpenAI TTS"],
        ["or", "Odia", "Pilot state (official)",
         "Native (od-IN)", "Native"],
        ["hi", "Hindi", "Jharkhand, Chhattisgarh + non-tribal urban",
         "Native (hi-IN)", "Native"],
        ["en", "English", "Officers, urban citizens",
         "Native (en-IN)", "Native"],
        ["bn", "Bengali", "West Bengal (north-east border)",
         "Native (bn-IN)", "Native"],
        ["te", "Telugu", "Andhra Pradesh (south border)",
         "Native (te-IN)", "Native"],
        ["sat", "Santali", "Mayurbhanj tribal pilot district",
         "Auto-detect fallback", "Hindi voice (intelligible)"],
        ["kxu", "Kui", "Koraput / Kandhamal tribal",
         "Auto-detect fallback", "Hindi voice (intelligible)"],
        ["hoc", "Ho", "Mayurbhanj tribal",
         "Auto-detect fallback", "Hindi voice (intelligible)"],
    ], [1.6 * cm, 2.2 * cm, 4.6 * cm, 3.4 * cm, 4.2 * cm], st))

    flow.append(para("Verification (live, 2026-06-15)", st["h3"]))
    bn_word = indic("নমস্কার।", "bn")
    te_word = indic("నమస్కారం.", "te")
    or_word = indic("ନମସ୍କାର", "or")
    flow.append(para(
        f"Sample Sarvam round-trips: <b>or</b> → {or_word} (417 ms); "
        f"<b>bn</b> → {bn_word} (355 ms); "
        f"<b>te</b> → {te_word} (264 ms). All return model_used='saaras:v3' "
        "and language_detected matching the hint.", st["body"]))
    flow.append(para(
        "Bengali end-to-end turn verified: citizen utterance → Sarvam "
        "transcribed correctly → agent replied in Bengali about KALIA scheme "
        "eligibility → OpenAI TTS synthesized a 559 KB Bengali WAV → played "
        "in the browser. The same round-trip works for Telugu and Odia.",
        st["body"]))
    return flow


def build_pitch(st: dict) -> list:
    flow: list = [para("14. Pilot KPIs, Cost &amp; Government Talking Points",
                       st["h1"])]
    flow.append(para("KPIs the Government cares about", st["h2"]))
    flow.append(make_table([
        ["KPI", "Baseline today", "JanMitra target"],
        ["Avg time-to-resolution for Subhadra grievances", "30–45 days", "&lt; 14 days"],
        ["% grievances resolved at first contact", "~15%", "&gt; 60%"],
        ["Citizen satisfaction (Mo Sarkar feedback)", "3.2 / 5", "&gt; 4.0 / 5"],
        ["Cost per grievance handled", "Rs.&nbsp;120 (call-centre)", "&lt; Rs.&nbsp;15"],
        ["Linguistic coverage", "Odia, English",
         "+ Hindi, Bengali, Telugu, Santali, Kui, Ho"],
        ["Accessibility for non-literate citizens", "Low", "High (voice-only)"],
    ], [7 * cm, 4.5 * cm, 4.5 * cm], st))

    flow.append(para("Why the Government of Odisha should fund this", st["h2"]))
    flow.extend(bullets([
        "<b>Aligned with 5T</b>: Transparency (audit trail), Technology (AI), Teamwork (cross-department), Time (SLA tracking), Transformation (proactive outreach).",
        "<b>Aligned with India Stack</b>: Aadhaar, DigiLocker, UPI, DEPA consent, Bhashini, OpenG2P / G2P-Connect.",
        "<b>Sovereign</b>: All data in Odisha SDC; OSS demo stack works offline (Ollama + Whisper + Piper); no foreign cloud dependency in production.",
        "<b>Inclusive</b>: Reaches tribal and non-literate citizens currently excluded from digital governance.",
        "<b>Affordable</b>: Open-source stack; pilot under Rs.&nbsp;50 lakh; scale-up linear in call volume.",
        "<b>Showcase-worthy</b>: First state-level OpenG2P + agentic AI deployment in India — global precedent.",
    ], st["bullet"]))

    flow.append(para("Cost estimate — 90-day pilot", st["h2"]))
    flow.append(make_table([
        ["Line item", "Cost (INR)"],
        ["Cloud (GKE + Cloud SQL + storage)", "4,00,000"],
        ["Bhashini ASR/TTS (free tier covers pilot)", "0"],
        ["LLM APIs (OpenAI gpt-4o-mini + Sarvam saaras:v3)", "8,00,000"],
        ["Telephony (Exotel)", "3,00,000"],
        ["Engineering (2 devs × 3 months)", "25,00,000"],
        ["Field operations + outreach", "5,00,000"],
        ["Evaluation + audit", "3,00,000"],
        ["<b>Total</b>", "<b>~48,00,000</b>"],
    ], [11 * cm, 5 * cm], st))

    flow.append(para("Pilot scope (90 days, 3 districts)", st["h3"]))
    flow.extend(bullets([
        "<b>Districts</b>: Mayurbhanj (tribal, Santali), Koraput (tribal, Kui), Khordha (urban, Odia/English).",
        "<b>Scheme focus</b>: Subhadra Yojana (highest grievance volume).",
        "<b>Channels</b>: Toll-free IVR + WhatsApp + Mo Seva Kendra kiosk integration.",
        "<b>Targets</b>: 10,000 unique callers, 70% resolution at agent layer, &lt; 24h SLA on filed grievances.",
    ], st["bullet"]))
    return flow


def build_repo(st: dict) -> list:
    flow: list = [para("15. Repository Layout &amp; Conventions", st["h1"])]
    flow.append(code_block(
        "janmitra/\n"
        " ├── CLAUDE.md                       canonical project memory\n"
        " ├── JanMitra-Project-Plan.md        canonical spec\n"
        " ├── janmitra_schema.sql             canonical data model\n"
        " ├── pyproject.toml\n"
        " ├── docker-compose.yml\n"
        " ├── Makefile\n"
        " ├── shared/\n"
        " │   ├── models/                     Pydantic mirroring SQL\n"
        " │   ├── clients/                    llm.py, sarvam_asr.py,\n"
        " │   │                               openai_tts.py, whisper_asr.py,\n"
        " │   │                               bhashini.py, ...\n"
        " │   ├── security/pii.py             consent gate\n"
        " │   └── observability/\n"
        " │       ├── logging.py\n"
        " │       ├── redaction.py\n"
        " │       └── voice_tracing.py        VoicePipelineTracer (new)\n"
        " ├── services/\n"
        " │   ├── voice-gateway/  asr-tts/  orchestrator/\n"
        " │   ├── social-registry/  scheme/  grievance/\n"
        " │   ├── beneficiary-registry/  spar/  notification/  audit/\n"
        " │   ├── auth/\n"
        " │   └── admin-ui/                   Next.js 15 App Router\n"
        " ├── db/\n"
        " │   ├── migrations/versions/        Alembic\n"
        " │   ├── seed/                       depts, programs, rules, SLA\n"
        " │   └── synthetic/                  10k Census-derived citizens\n"
        " ├── tests/\n"
        " │   ├── test_voice_gateway.py\n"
        " │   ├── test_voice_e2e.py\n"
        " │   ├── test_sarvam_asr.py\n"
        " │   ├── test_pii_redaction.py\n"
        " │   └── eval/\n"
        " │       ├── scenarios.yaml          50 multilingual scenarios\n"
        " │       └── run_eval.py\n"
        " ├── terraform/                      GKE, Cloud SQL, Memorystore\n"
        " └── helm/                           umbrella + per-service charts",
        st["code"]))
    flow.append(para("Code conventions", st["h3"]))
    flow.extend(bullets([
        "Python 3.12 / FastAPI / SQLAlchemy 2.x async / Pydantic v2 / Alembic / pytest + testcontainers / ruff / mypy --strict.",
        "Service ports pinned (see section 5). Changing requires updates to docker-compose, the orchestrator client, and CLAUDE.md.",
        "Every service exposes /healthz, /readyz, /metrics. Structured JSON logs to stdout.",
        "Branch naming: phaseN/short-slug. Conventional commits. Always open a PR even when working solo.",
        "Multilingual text: store the original column AND an *_en English-translated column (e.g. grievances.description vs description_en).",
    ], st["bullet"]))
    return flow


def build_playbook(st: dict) -> list:
    flow: list = [para("16. Operational Playbook", st["h1"])]
    flow.append(para(
        "Five commands to bring up the full local demo (postgres, redis, "
        "11 services, admin UI) on a clean checkout.", st["body"]))
    flow.append(code_block(
        "make up               # postgres + redis + ollama; migrate\n"
        "make seed             # depts, programs, rules, SLA, 10k citizens\n"
        "uv run --env-file .env python -m db.seed.officers\n"
        "uv run --env-file .env python -m db.seed.demo_grievances --count 50\n"
        "make download-models  # qwen2.5:7b + Piper voices (idempotent)\n"
        "make services         # 11 services; UI at http://localhost:3001\n"
        "\n"
        "# Or:  make demo   runs steps 1-5 in one shot.", st["code"]))

    flow.append(para("Cold-start costs (OSS mode, no API keys required)",
                     st["h3"]))
    flow.extend(bullets([
        "Ollama qwen2.5:7b — ~4 GB download once; ~2 s/token on M2/M4 Metal.",
        "Piper TTS — ~150 MB voices; 5-15s first synthesis per language; &lt; 2s afterwards.",
        "Whisper ASR base — ~74 MB auto-downloaded on first transcribe(); 5-15s cold; &lt; 2s hot.",
        "LLM cost OSS mode: Rs.&nbsp;0.00 per turn. Cloud mode (gpt-4o-mini): ~Rs.&nbsp;0.04 per turn.",
    ], st["bullet"]))

    flow.append(para("Switching modes", st["h3"]))
    flow.append(code_block(
        "# Cloud mode — OpenAI + Sarvam (production-like)\n"
        "JANMITRA_LOCAL_LLM=0\n"
        "JANMITRA_AGENT_MODEL=gpt-4o-mini\n"
        "OPENAI_API_KEY=sk-...\n"
        "SARVAM_API_KEY=sk-...\n"
        "JANMITRA_VOICE_MODE=oss\n"
        "JANMITRA_ASR_BACKEND=sarvam     # sarvam | openai | whisper\n"
        "JANMITRA_TTS_BACKEND=openai     # openai | piper\n"
        "\n"
        "# OSS / offline demo mode (no API keys)\n"
        "JANMITRA_LOCAL_LLM=1\n"
        "JANMITRA_VOICE_MODE=oss\n"
        "JANMITRA_ASR_BACKEND=whisper\n"
        "JANMITRA_TTS_BACKEND=piper\n"
        "\n"
        "# Bhashini production (when GoI credentials issue)\n"
        "JANMITRA_VOICE_MODE=real", st["code"]))

    flow.append(para("Tracing query — debugging a stuck turn live", st["h3"]))
    flow.append(code_block(
        "$ psql -U janmitra -d janmitra\n"
        "janmitra=> SELECT stage, ok, duration_ms,\n"
        "                  error_type, error_message\n"
        "          FROM   voice_turn_events\n"
        "          WHERE  conversation_id =\n"
        "                 '46d238f5-9dcc-4822-a889-a6ded89677ad'\n"
        "          ORDER  BY started_at;\n"
        "\n"
        "      stage       | ok | duration_ms | error_type\n"
        "------------------+----+-------------+------------\n"
        " gateway.received | t  |           0 |\n"
        " asr              | t  |         370 |\n"
        " orchestrator     | t  |        2032 |\n"
        " tts              | t  |        2949 |\n"
        " gateway.respond  | t  |           0 |\n"
        "(5 rows)", st["code"]))
    return flow


def build_refs(st: dict) -> list:
    flow: list = [para("17. References", st["h1"])]
    flow.extend(bullets([
        "OpenG2P Documentation — https://docs.openg2p.org",
        "G2P-Connect Specification — https://g2pconnect.global",
        "Bhashini Platform — https://bhashini.gov.in",
        "Sarvam AI — https://sarvam.ai",
        "e-Abhijoga (Odisha) — https://www.gaodisha.gov.in",
        "Subhadra Yojana — https://subhadra.odisha.gov.in",
        "KALIA Scheme — https://kalia.odisha.gov.in",
        "Biju Swasthya Kalyana Yojana — https://bsky.odisha.gov.in",
        "5T Initiative (Government of Odisha) — https://5todisha.gov.in",
        "Odisha Public Services Act, 2012",
        "MyScheme catalogue — https://www.myscheme.gov.in",
        "DEPA / Account Aggregator framework — https://depa.world",
        "MOSIP (Modular Open Source Identity Platform) — https://mosip.io",
        "PFMS (Public Financial Management System) — https://pfms.nic.in",
        "data.gov.in — https://data.gov.in",
    ], st["bullet"]))
    flow.append(para("Document sources", st["h3"]))
    flow.extend(bullets([
        "Project plan: JanMitra-Project-Plan.md",
        "Schema: janmitra_schema.sql",
        "Rolling state &amp; gotchas: CLAUDE.md (updated every work-block)",
    ], st["bullet"]))
    flow.append(Spacer(1, 0.6 * cm))
    flow.append(para(
        "<i>Document compiled directly from the canonical source files. "
        "All quoted SQL, command-line examples, latency numbers and test "
        "counts are taken verbatim from the repository state at 2026-06-15.</i>",
        st["pull"]))
    return flow


# ── Document build ─────────────────────────────────────────────────────────
def main() -> None:
    st = make_styles()
    OUT.parent.mkdir(parents=True, exist_ok=True)

    doc = BaseDocTemplate(
        str(OUT), pagesize=A4,
        leftMargin=2 * cm, rightMargin=2 * cm,
        topMargin=2.3 * cm, bottomMargin=1.8 * cm,
        title="JanMitra Odisha — Technical Document",
        author="JanMitra Engineering",
        subject="OpenG2P-aligned agentic voice-first grievance platform for Odisha",
        keywords="JanMitra, OpenG2P, Odisha, Bhashini, Sarvam, e-Abhijoga, Subhadra, KALIA",
    )

    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height,
                  id="body", showBoundary=0)

    doc.addPageTemplates([
        PageTemplate(id="Cover", frames=[frame], onPage=_on_cover),
        PageTemplate(id="Body", frames=[frame], onPage=_on_body),
    ])

    # Compose: cover, then everything on body template. Each major section
    # starts on its own page.
    flow: list = []
    flow.extend(build_cover(st))
    flow.append(NextPageTemplate("Body"))
    flow.append(PageBreak())

    # Build sections in order. Each section's first paragraph is its h1,
    # which gets keepWithNext=True so it doesn't dangle at the bottom.
    sections = [
        build_toc, build_summary, build_problem, build_agentic,
        build_architecture, build_microservices, build_schema,
        build_voice_pipeline, build_orchestrator, build_tracing,
        build_phases, build_gotchas, build_testing, build_languages,
        build_pitch, build_repo, build_playbook, build_refs,
    ]
    for i, builder in enumerate(sections):
        if i > 0:
            flow.append(PageBreak())
        flow.extend(builder(st))

    doc.build(flow)
    size_kb = OUT.stat().st_size // 1024
    print(f"wrote {OUT}  ({size_kb} KB, {doc.page} pages, "
          f"or={'y' if HAS_ORIYA else 'n'} "
          f"bn={'y' if HAS_BANGLA else 'n'} "
          f"te={'y' if HAS_TELUGU else 'n'})")


if __name__ == "__main__":
    main()
