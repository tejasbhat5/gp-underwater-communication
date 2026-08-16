from __future__ import annotations

from pathlib import Path
from datetime import date
import math

from PIL import Image, ImageDraw, ImageFont
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "UDC_GP_COMPLETE_STUDY_REPORT.docx"
ASSET_DIR = ROOT / "tmp" / "docx" / "assets"
ASSET_DIR.mkdir(parents=True, exist_ok=True)

NAVY = "17365D"
BLUE = "2E74B5"
TEAL = "1B7F8C"
LIGHT_BLUE = "E8F1F8"
LIGHT_GRAY = "F2F4F7"
MID_GRAY = "667085"
DARK = "1F2937"
GREEN = "1F7A4D"
GOLD = "9A6700"
RED = "A61B1B"
WHITE = "FFFFFF"


def rgb(hex_value: str) -> RGBColor:
    return RGBColor.from_string(hex_value)


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=80, start=120, bottom=80, end=120) -> None:
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for margin, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{margin}"))
        if node is None:
            node = OxmlElement(f"w:{margin}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_repeat_table_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    tbl_header = OxmlElement("w:tblHeader")
    tbl_header.set(qn("w:val"), "true")
    tr_pr.append(tbl_header)


def set_table_geometry(table, widths_dxa: list[int], indent_dxa: int = 120) -> None:
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(sum(widths_dxa)))
    tbl_w.set(qn("w:type"), "dxa")
    tbl_ind = tbl_pr.find(qn("w:tblInd"))
    if tbl_ind is None:
        tbl_ind = OxmlElement("w:tblInd")
        tbl_pr.append(tbl_ind)
    tbl_ind.set(qn("w:w"), str(indent_dxa))
    tbl_ind.set(qn("w:type"), "dxa")

    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths_dxa:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(width))
        grid.append(col)

    for row in table.rows:
        for index, cell in enumerate(row.cells):
            width = widths_dxa[min(index, len(widths_dxa) - 1)]
            cell.width = Inches(width / 1440)
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_w = tc_pr.find(qn("w:tcW"))
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                tc_pr.append(tc_w)
            tc_w.set(qn("w:w"), str(width))
            tc_w.set(qn("w:type"), "dxa")
            set_cell_margins(cell)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def add_page_field(paragraph) -> None:
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = paragraph.add_run("Page ")
    run.font.name = "Calibri"
    run.font.size = Pt(9)
    run.font.color.rgb = rgb(MID_GRAY)
    fld_char = OxmlElement("w:fldChar")
    fld_char.set(qn("w:fldCharType"), "begin")
    instr_text = OxmlElement("w:instrText")
    instr_text.set(qn("xml:space"), "preserve")
    instr_text.text = " PAGE "
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run._r.extend([fld_char, instr_text, fld_sep, fld_end])


def set_last_image_alt(doc: Document, description: str) -> None:
    """Attach useful alternative text to the most recently inserted image."""
    shape = doc.inline_shapes[-1]
    shape._inline.docPr.set("descr", description)
    shape._inline.docPr.set("title", description)


def set_run_font(run, name="Calibri", size=None, color=DARK, bold=None, italic=None):
    run.font.name = name
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), name)
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), name)
    if size is not None:
        run.font.size = Pt(size)
    if color:
        run.font.color.rgb = rgb(color)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic


def configure_document(doc: Document) -> None:
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(0.82)
    section.bottom_margin = Inches(0.78)
    section.left_margin = Inches(0.9)
    section.right_margin = Inches(0.9)
    section.header_distance = Inches(0.4)
    section.footer_distance = Inches(0.42)

    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = "Calibri"
    normal._element.rPr.rFonts.set(qn("w:ascii"), "Calibri")
    normal._element.rPr.rFonts.set(qn("w:hAnsi"), "Calibri")
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = rgb(DARK)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.16

    heading_tokens = {
        "Heading 1": (17, BLUE, 18, 9),
        "Heading 2": (13.5, BLUE, 14, 7),
        "Heading 3": (11.5, NAVY, 10, 5),
    }
    for style_name, (size, color, before, after) in heading_tokens.items():
        style = styles[style_name]
        style.font.name = "Calibri"
        style._element.rPr.rFonts.set(qn("w:ascii"), "Calibri")
        style._element.rPr.rFonts.set(qn("w:hAnsi"), "Calibri")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = rgb(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True
    styles["Heading 1"].paragraph_format.page_break_before = True

    for style_name in ("List Bullet", "List Number"):
        style = styles[style_name]
        style.font.name = "Calibri"
        style.font.size = Pt(10.5)
        style.paragraph_format.left_indent = Inches(0.38)
        style.paragraph_format.first_line_indent = Inches(-0.19)
        style.paragraph_format.space_after = Pt(4)
        style.paragraph_format.line_spacing = 1.16

    for style_name, color in (("Intense Quote", NAVY), ("Quote", MID_GRAY)):
        style = styles[style_name]
        style.font.name = "Calibri"
        style.font.size = Pt(10.5)
        style.font.color.rgb = rgb(color)
        style.paragraph_format.left_indent = Inches(0.25)
        style.paragraph_format.right_indent = Inches(0.2)
        style.paragraph_format.space_before = Pt(6)
        style.paragraph_format.space_after = Pt(8)

    if "Code Block" not in styles:
        code = styles.add_style("Code Block", WD_STYLE_TYPE.PARAGRAPH)
        code.font.name = "Consolas"
        code._element.rPr.rFonts.set(qn("w:ascii"), "Consolas")
        code._element.rPr.rFonts.set(qn("w:hAnsi"), "Consolas")
        code.font.size = Pt(8.7)
        code.font.color.rgb = rgb(DARK)
        code.paragraph_format.left_indent = Inches(0.18)
        code.paragraph_format.right_indent = Inches(0.1)
        code.paragraph_format.space_before = Pt(4)
        code.paragraph_format.space_after = Pt(7)
        code.paragraph_format.line_spacing = 1.05

    header = section.header
    hp = header.paragraphs[0]
    hp.alignment = WD_ALIGN_PARAGRAPH.LEFT
    hr = hp.add_run("UDC-GP  |  Complete Study and Implementation Guide")
    set_run_font(hr, size=8.5, color=MID_GRAY, bold=True)

    footer = section.footer
    fp = footer.paragraphs[0]
    add_page_field(fp)


def add_title_page(doc: Document) -> None:
    for _ in range(5):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(12)

    kicker = doc.add_paragraph()
    kicker.alignment = WD_ALIGN_PARAGRAPH.CENTER
    kr = kicker.add_run("TECHNICAL STUDY GUIDE")
    set_run_font(kr, size=10, color=TEAL, bold=True)
    kicker.paragraph_format.space_after = Pt(15)

    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    tr = title.add_run("Genetic Programming for\nUnderwater Data Centre Communication")
    set_run_font(tr, size=27, color=NAVY, bold=True)
    title.paragraph_format.space_after = Pt(14)

    subtitle = doc.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sr = subtitle.add_run("Complete project flow, methodology, implementation, testing, and study reference")
    set_run_font(sr, size=13, color=BLUE, italic=True)
    subtitle.paragraph_format.space_after = Pt(35)

    line = doc.add_paragraph()
    line.alignment = WD_ALIGN_PARAGRAPH.CENTER
    lr = line.add_run("Simulator  |  GP Engine  |  Evaluation and Statistics")
    set_run_font(lr, size=10.5, color=MID_GRAY, bold=True)
    line.paragraph_format.space_after = Pt(55)

    meta = doc.add_paragraph()
    meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
    mr = meta.add_run(
        "Students: Tejas Bhat, Sumedha, Stavina Nicole Dsouza\n"
        "Repository revision: 63bcee0\n"
        "Verified test status: 170 passed, 2 expected failures\n"
        "Prepared: 7 August 2026"
    )
    set_run_font(mr, size=10.5, color=DARK)
    meta.paragraph_format.line_spacing = 1.35

    status = doc.add_paragraph()
    status.alignment = WD_ALIGN_PARAGRAPH.CENTER
    status.paragraph_format.space_before = Pt(38)
    rr = status.add_run("IMPLEMENTATION VERIFIED  |  CORRECTED FULL CAMPAIGN PENDING")
    set_run_font(rr, size=9.5, color=GOLD, bold=True)
    doc.add_page_break()


def add_para(doc, text, bold_prefix=None, style=None, align=None):
    p = doc.add_paragraph(style=style)
    if align is not None:
        p.alignment = align
    if bold_prefix and text.startswith(bold_prefix):
        r1 = p.add_run(bold_prefix)
        r1.bold = True
        p.add_run(text[len(bold_prefix):])
    else:
        p.add_run(text)
    return p


def add_bullets(doc, items, level=0):
    for item in items:
        p = doc.add_paragraph(style="List Bullet" if level == 0 else "List Bullet 2")
        p.add_run(item)


def add_numbers(doc, items):
    for item in items:
        p = doc.add_paragraph(style="List Number")
        p.add_run(item)


def add_code(doc, text):
    p = doc.add_paragraph(style="Code Block")
    p.add_run(text)
    p_pr = p._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), "F5F7FA")
    p_pr.append(shd)


def add_callout(doc, label, text, kind="note"):
    color = {"note": BLUE, "success": GREEN, "warning": GOLD, "risk": RED}[kind]
    table = doc.add_table(rows=1, cols=1)
    set_table_geometry(table, [9360], indent_dxa=120)
    cell = table.cell(0, 0)
    set_cell_shading(cell, LIGHT_BLUE if kind in ("note", "success") else "FFF7E6")
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(0)
    r = p.add_run(f"{label}: ")
    set_run_font(r, size=10.2, color=color, bold=True)
    r2 = p.add_run(text)
    set_run_font(r2, size=10.2, color=DARK)
    doc.add_paragraph().paragraph_format.space_after = Pt(1)


def add_table(doc, headers, rows, widths, caption=None):
    if caption:
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(4)
        p.paragraph_format.space_after = Pt(4)
        r = p.add_run(caption)
        set_run_font(r, size=9.5, color=MID_GRAY, italic=True)
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    set_table_geometry(table, widths)
    header = table.rows[0]
    set_repeat_table_header(header)
    for i, value in enumerate(headers):
        cell = header.cells[i]
        set_cell_shading(cell, LIGHT_BLUE)
        p = cell.paragraphs[0]
        p.paragraph_format.space_after = Pt(0)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(str(value))
        set_run_font(r, size=9.2, color=NAVY, bold=True)
    for row_values in rows:
        row = table.add_row()
        for i, value in enumerate(row_values):
            cell = row.cells[i]
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            r = p.add_run(str(value))
            set_run_font(r, size=9.1, color=DARK)
    set_table_geometry(table, widths)
    doc.add_paragraph().paragraph_format.space_after = Pt(1)
    return table


def add_formula(doc, title, formula, explanation):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(5)
    p.paragraph_format.space_after = Pt(2)
    r = p.add_run(title)
    set_run_font(r, size=10.3, color=NAVY, bold=True)
    code = doc.add_paragraph(style="Code Block")
    cr = code.add_run(formula)
    set_run_font(cr, name="Consolas", size=10, color=TEAL, bold=True)
    add_para(doc, explanation)


def _font(size: int, bold: bool = False):
    filename = "arialbd.ttf" if bold else "arial.ttf"
    path = Path("C:/Windows/Fonts") / filename
    return ImageFont.truetype(str(path), size=size)


def _center_multiline(draw, box, text, font, fill):
    x0, y0, x1, y1 = box
    bbox = draw.multiline_textbbox((0, 0), text, font=font, spacing=8, align="center")
    width, height = bbox[2] - bbox[0], bbox[3] - bbox[1]
    draw.multiline_text(((x0 + x1 - width) / 2, (y0 + y1 - height) / 2), text, font=font, fill=fill, spacing=8, align="center")


def _arrow(draw, start, end, color="#667085", width=5):
    draw.line([start, end], fill=color, width=width)
    angle = math.atan2(end[1] - start[1], end[0] - start[0])
    length = 18
    spread = 0.55
    p1 = (end[0] - length * math.cos(angle - spread), end[1] - length * math.sin(angle - spread))
    p2 = (end[0] - length * math.cos(angle + spread), end[1] - length * math.sin(angle + spread))
    draw.polygon([end, p1, p2], fill=color)


def make_flow_diagram(path: Path) -> None:
    image = Image.new("RGB", (1800, 980), "white")
    draw = ImageDraw.Draw(image)
    title_font = _font(42, True)
    box_font = _font(24, True)
    note_font = _font(22, False)
    title = "UDC-GP end-to-end data and experiment flow"
    tb = draw.textbbox((0, 0), title, font=title_font)
    draw.text(((1800 - (tb[2] - tb[0])) / 2, 55), title, font=title_font, fill="#17365D")
    boxes = [
        (50, 210, 365, 365, "Configuration\n+ seed + scenario", "#E8F1F8"),
        (480, 210, 795, 365, "Channel + traffic\nstate generation", "#EAF7F5"),
        (910, 210, 1225, 365, "Controller\ndecide + score", "#FFF4DF"),
        (1340, 210, 1655, 365, "Network queues\n+ byte budget", "#E8F1F8"),
        (1340, 555, 1655, 710, "Propagation / modem\nin-transit stage", "#EAF7F5"),
        (910, 555, 1225, 710, "Block outcomes\n+ accounting", "#FFF4DF"),
        (480, 555, 795, 710, "Episode objectives\n+ diagnostics", "#E8F1F8"),
        (50, 555, 365, 710, "Evolution / validation\n/ final statistics", "#EAF7F5"),
    ]
    for x0, y0, x1, y1, label, fill in boxes:
        draw.rounded_rectangle((x0, y0, x1, y1), radius=24, fill=fill, outline="#2E74B5", width=4)
        _center_multiline(draw, (x0, y0, x1, y1), label, box_font, "#17365D")
    for start, end in [
        ((365, 287), (480, 287)), ((795, 287), (910, 287)), ((1225, 287), (1340, 287)),
        ((1497, 365), (1497, 555)), ((1340, 632), (1225, 632)), ((910, 632), (795, 632)),
        ((480, 632), (365, 632)),
    ]:
        _arrow(draw, start, end)
    note = "Every final number must trace back to saved run, seed, tree, scenario, and block outcomes."
    nb = draw.textbbox((0, 0), note, font=note_font)
    draw.text(((1800 - (nb[2] - nb[0])) / 2, 850), note, font=note_font, fill="#667085")
    image.save(path)


def make_seed_diagram(path: Path) -> None:
    image = Image.new("RGB", (1800, 720), "white")
    draw = ImageDraw.Draw(image)
    title_font = _font(42, True)
    head_font = _font(28, True)
    body_font = _font(22, False)
    title = "Strict seed separation"
    tb = draw.textbbox((0, 0), title, font=title_font)
    draw.text(((1800 - (tb[2] - tb[0])) / 2, 55), title, font=title_font, fill="#17365D")
    pools = [
        (100, 240, 530, 535, "Training\n1-500", "Evolution fitness\n3 fixed seeds/run", "#E8F1F8"),
        (685, 240, 1115, 535, "Validation\n501-600", "Select one tree\nfrom each run", "#EAF7F5"),
        (1270, 240, 1700, 535, "Final test\n900-919", "20 policy-seed pairs\nfinal comparison", "#FFF4DF"),
    ]
    for x0, y0, x1, y1, heading, body, fill in pools:
        draw.rounded_rectangle((x0, y0, x1, y1), radius=26, fill=fill, outline="#2E74B5", width=4)
        _center_multiline(draw, (x0, y0 + 20, x1, y0 + 150), heading, head_font, "#17365D")
        _center_multiline(draw, (x0, y0 + 140, x1, y1 - 15), body, body_font, "#1F2937")
    _arrow(draw, (530, 388), (685, 388))
    _arrow(draw, (1115, 388), (1270, 388))
    image.save(path)


def build_report() -> None:
    flow_path = ASSET_DIR / "end_to_end_flow.png"
    seed_path = ASSET_DIR / "seed_protocol.png"
    make_flow_diagram(flow_path)
    make_seed_diagram(seed_path)

    doc = Document()
    configure_document(doc)
    props = doc.core_properties
    props.title = "UDC-GP Complete Study and Implementation Guide"
    props.subject = "Underwater data centre communication, simulator, GP, and evaluation"
    props.author = "Tejas Bhat, Sumedha, Stavina Nicole Dsouza"
    props.keywords = "genetic programming, underwater data centre, simulation, NSGA-II, Wilcoxon"
    add_title_page(doc)

    doc.add_heading("Document map", level=1)
    add_para(doc, "This guide is designed for studying, explaining, reviewing, and continuing the project. Read Chapters 1-4 for the system idea, Chapters 5-9 for implementation, Chapters 10-12 for experiments and statistics, and the appendices for revision and viva preparation.")
    add_table(doc, ["Part", "Chapters", "Purpose"], [
        ("Foundations", "1-4", "Problem, physics, traffic, architecture, and frozen interfaces"),
        ("Implementation", "5-9", "Channel, traffic, network, GP engine, evolution, and baselines"),
        ("Evaluation", "10-12", "Objectives, seed discipline, statistical tests, and outputs"),
        ("Project status", "13-15", "Student-wise progress, tests, limitations, and next actions"),
        ("Study appendices", "A-D", "Glossary, formulas, commands, questions, and answers"),
    ], [1500, 1200, 6660])
    add_callout(doc, "Current status", "The implementation is test-clean at revision 63bcee0. The previous experiment was invalidated by simulator/protocol defects and preserved separately. The corrected 20-run campaign has not yet been executed.", "warning")

    doc.add_heading("1. Project overview", level=1)
    doc.add_heading("1.1 Research problem", level=2)
    add_para(doc, "An underwater data centre is physically difficult to access but must continue communicating under changing link conditions and failures. Every generated data block needs a decision: which link should carry it, when should it be served, and whether it should be held temporarily. A fixed controller can encode expert knowledge, but it may fail under unusual combinations of congestion, block size, deadline, and link degradation.")
    add_para(doc, "The project uses strongly typed Genetic Programming (GP) to evolve compact symbolic scoring rules. A single tree observes a block and one candidate link at a time, produces a numerical score, selects the highest-scoring available link, orders that link's queue, and enables HOLD when no score reaches the defer threshold.")
    add_callout(doc, "Core contribution", "The evolved policy remains human-readable. The project treats interpretability as a measured outcome through tree size and depth, not merely as a claim.", "note")

    doc.add_heading("1.2 Research questions", level=2)
    add_numbers(doc, [
        "Does GP produce a statistically detectable and practically meaningful weighted-PDR improvement over the expert heuristic?",
        "What performance-versus-policy-size trade-off appears across selected policies?",
        "Does advantage learned on three training scenarios transfer to two unseen failure scenarios?",
    ])

    doc.add_heading("1.3 What success means", level=2)
    add_para(doc, "The minimum successful research output is a reproducible, honest comparison among GP, the expert heuristic, and a random baseline across five scenarios. GP is not required to win. Correct simulation, locked protocols, saved logs, paired statistics, and transparent negative results are more important than a favorable headline.")

    doc.add_heading("2. Communication physics", level=1)
    doc.add_heading("2.1 Link characteristics", level=2)
    add_table(doc, ["Link", "Rate", "Distance", "Propagation", "Modem", "Base loss", "SNR"], [
        ("Fiber", "200 Mbps", "20 km", "0.10 ms", "1.0 ms", "0.001", "40 dB"),
        ("Optical", "100 Mbps", "50 m", "0.00022 ms", "5.0 ms", "0.02", "25 dB"),
        ("Acoustic", "0.05 Mbps", "300 m", "200 ms", "50 ms", "0.08", "15 dB"),
    ], [1250, 1150, 950, 1500, 1100, 1100, 1100], "Table 1. Baseline communication-link parameters")
    add_para(doc, "Fiber is the fast primary path but can be severed. Optical is a fast local fallback. Acoustic is robust in reach but approximately 4,000 times slower than fiber and has much larger latency and loss. That disparity makes block size and deadline awareness essential.")

    doc.add_heading("2.2 Latency model", level=2)
    add_formula(doc, "End-to-end block latency", "latency = queue_wait + serialization + propagation + modem", "Serialization is `size_bytes * 8 / rate_bps`. The corrected network implementation records the exact sub-step serialization finish, then keeps the block in an in-transit list until propagation and modem delay elapse.")
    add_callout(doc, "Important correction", "A block is not delivered merely because serialization finishes. It can still expire while propagating, and an in-transit block must appear in residual accounting at episode end.", "warning")

    doc.add_heading("3. Traffic and offered load", level=1)
    doc.add_heading("3.1 Block classes", level=2)
    add_table(doc, ["Type", "Mean size", "Priority", "Fiber", "Optical", "Acoustic", "30 s deadline"], [
        ("EMERGENCY", "2 KB", "CRITICAL", "0.00008 s", "0.00016 s", "0.32 s", "All links feasible"),
        ("CONTROL", "10 KB", "HIGH", "0.0004 s", "0.0008 s", "1.6 s", "All links feasible"),
        ("SENSOR", "50 KB", "LOW", "0.002 s", "0.004 s", "8 s", "Acoustic marginal"),
        ("TELEMETRY", "500 KB", "MEDIUM", "0.02 s", "0.04 s", "80 s", "Acoustic infeasible"),
        ("STORAGE", "20 MB", "MEDIUM", "0.8 s", "1.6 s", "3200 s", "Acoustic infeasible"),
    ], [1250, 1050, 1150, 1050, 1050, 1100, 2610], "Table 2. Serialization service time by block type and link")

    doc.add_heading("3.2 Stochastic generation", level=2)
    add_bullets(doc, [
        "Arrivals are Poisson: the number of arrivals in a timestep is sampled from the configured rate.",
        "Block type follows the configured mixture: SENSOR 60%, CONTROL 15%, TELEMETRY 15%, STORAGE 5%, EMERGENCY 5%.",
        "Actual block size is lognormal around the type mean with a 0.2 standard fraction.",
        "TTL is drawn from a normal distribution with mean 30 s and standard deviation 10 s, truncated to a minimum of 5 s.",
    ])

    doc.add_heading("3.3 Offered-load calculation", level=2)
    add_formula(doc, "Expected mean block size", "E[size] = 0.60(50,000) + 0.15(10,000) + 0.15(500,000) + 0.05(20,000,000) + 0.05(2,000) = 1,106,600 bytes", "The STORAGE fraction dominates the byte load even though STORAGE is only 5% of arrivals.")
    add_formula(doc, "Methodology offered load", "20 blocks/s * 1,106,600 bytes/block * 8 = 177.056 Mbps", "This produces moderate normal load and overload after fiber loss.")
    add_formula(doc, "Currently locked configuration", "125 blocks/s * 1,106,600 bytes/block * 8 = 1,106.6 Mbps", "The repository is currently locked at 125 arrivals/s under commit 3144a56. A complete saved G1 calibration record supporting this adjustment is still required.")
    add_formula(doc, "Capacity after fiber cut", "100 Mbps optical + 0.05 Mbps acoustic = 100.05 Mbps nominal", "Scenario degradation and noise reduce the effective instantaneous capacity below the nominal value.")

    doc.add_heading("4. Architecture and complete flow", level=1)
    doc.add_heading("4.1 End-to-end view", level=2)
    doc.add_picture(str(flow_path), width=Inches(6.6))
    set_last_image_alt(doc, "End-to-end flow from configuration and traffic generation through simulation, GP evolution, validation, paired testing, statistics, and saved reports.")
    cap = doc.add_paragraph("Figure 1. Complete simulation, evolution, and evaluation flow")
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.runs[0].italic = True
    cap.runs[0].font.size = Pt(9)
    cap.runs[0].font.color.rgb = rgb(MID_GRAY)
    add_numbers(doc, [
        "Load configuration and initialize the RNG, links, traffic generator, and scenario registry.",
        "At each timestep, generate arrivals and construct effective channel states.",
        "For each backlog block, ask the controller to choose a link or HOLD.",
        "Insert routed blocks into a stable, highest-score-first per-link queue.",
        "Serialize blocks using each link's byte budget; carry leftover budget to the next queued block.",
        "After serialization, keep blocks in transit until propagation/modem delay completes.",
        "Classify each block as delivered, channel-dropped, overflow-dropped, expired, or residual.",
        "Compute episode objectives and diagnostics from block-level outcomes.",
        "Use episode objectives for evolution, validation-only tree selection, and paired final tests.",
    ])

    doc.add_heading("4.2 Frozen contract", level=2)
    add_table(doc, ["Type", "Purpose", "Important fields"], [
        ("Priority", "Shared importance ordering", "CRITICAL=0, HIGH=1, MEDIUM=2, LOW=3"),
        ("Block", "Immutable traffic unit", "id, type, size, priority, arrival, deadline, TTL"),
        ("LinkState", "Immutable effective link snapshot", "rate, latency, loss, SNR, availability, queue state"),
        ("Controller", "Behavioral interface", "decide(block, states, t), score(block, state, t)"),
        ("EpisodeResult", "Objectives and diagnostics", "weighted PDR, latency, critical PDR, JFI, rates, throughput"),
    ], [1500, 2700, 5160], "Table 3. Shared frozen interfaces")
    add_callout(doc, "Interface rule", "The contract is committed and frozen. Any signature change requires written approval because all three student components depend on it.", "risk")

    doc.add_heading("5. Configuration and scenarios", level=1)
    doc.add_heading("5.1 Configuration responsibilities", level=2)
    add_para(doc, "`config/default.yaml` is the single source for simulation duration, timestep, link physics, degradation sensitivity, noise, traffic, and scenario presets. Numerical values are either traced to the methodology or labelled modeling assumptions. After configuration lock, only the approved G1 process may change the arrival rate.")
    add_table(doc, ["Scenario", "Training?", "Core settings", "Controller challenge"], [
        ("normal", "Yes", "D=0; all links available", "Baseline operation"),
        ("cable_severed", "Yes", "Fiber unavailable; D=0.3", "Triage under severe capacity loss"),
        ("acoustic_degraded", "Yes", "D=0.6; acoustic SNR ramp", "Avoid degraded acoustic path"),
        ("acoustic_jamming", "Held out", "D=0.2; 40 dB acoustic penalty", "Generalize to interference"),
        ("compound_failure", "Held out", "Fiber cut; acoustic degradation; D=0.4", "Generalize to combined failure"),
    ], [1800, 1150, 3000, 3410], "Table 4. Scenario protocol")

    doc.add_heading("6. Simulator implementation", level=1)
    doc.add_heading("6.1 Channel pipeline", level=2)
    add_numbers(doc, [
        "Read immutable baseline link parameters.",
        "Apply scenario/global degradation using per-link sensitivity coefficients.",
        "Add Gaussian noise to rate, latency, loss, and SNR.",
        "Apply hard failure events such as fiber severance and acoustic jamming.",
        "Integrate the current queue bytes and queue depth.",
        "Construct a fresh immutable LinkState for controller observation.",
    ])
    add_code(doc, "rate_eff = max(0, rate_base * (1 - D*S_rate) + noise_rate)\nlat_eff  = max(0, lat_base  * (1 + D*S_lat)  + noise_latency)\nloss_eff = clip(loss_base + D*S_loss*(1-loss_base) + noise_loss, 0, 1)\nsnr_eff  = max(0, snr_base * (1 - D*S_snr) + noise_snr)")

    doc.add_heading("6.2 Network timestep", level=2)
    add_code(doc, "for each timestep [t, t+dt):\n    generate new blocks\n    update LinkState for every link\n    expire overdue backlog blocks\n    route each backlog block or HOLD\n    expire queued / serializing blocks\n    serialize using rate_bps / 8 * dt\n    move completed blocks into propagation/modem transit\n    resolve delivery, loss, or expiry events up to t+dt\n    expose residuals on the final step")
    add_para(doc, "The implementation uses exact time-to-finish within the timestep. When one block finishes early, its unused byte budget is converted to remaining time and applied to the next queued block. This avoids wasting fast-link capacity and preserves physical differences among links.")

    doc.add_heading("6.3 Accounting identity", level=2)
    add_formula(doc, "Required invariant", "generated = delivered + dropped_channel + dropped_overflow + expired + residual_at_end", "HOLD is not a successful outcome. A held block must later deliver or remain a failure/residual. The identity prevents a controller from gaming PDR by holding everything.")

    doc.add_heading("7. GP representation", level=1)
    doc.add_heading("7.1 Context and numerical features", level=2)
    add_table(doc, ["Feature", "Definition", "Plain-English meaning"], [
        ("rate_norm", "rate / 200e6", "How fast this candidate link is"),
        ("latency_norm", "latency_ms / 200", "Fixed propagation/modem delay relative to acoustic scale"),
        ("loss_rate", "effective loss fraction", "Current probability of channel loss"),
        ("snr_norm", "SNR / 40", "Current signal quality"),
        ("queue_bytes_norm", "queue bytes / capacity", "How full the link queue is"),
        ("block_size_norm", "size / 20e6", "How large this block is"),
        ("priority_norm", "(3-priority)/3", "Importance, with CRITICAL equal to 1"),
        ("ttl_frac", "remaining TTL / original TTL", "How much deadline time remains"),
        ("service_time_norm", "serialization time / remaining TTL", "Whether the link can finish in time"),
    ], [1800, 2600, 4960], "Table 5. Floating-point link/block features")
    add_table(doc, ["Boolean feature", "Meaning"], [
        ("is_available", "The link is operational and has a positive effective rate"),
        ("is_congested", "Queue occupancy exceeds 70% of configured capacity"),
        ("is_critical", "The block belongs to the CRITICAL priority class"),
        ("will_expire", "Serialization time exceeds remaining TTL"),
    ], [2400, 6960], "Table 6. Boolean features")

    doc.add_heading("7.2 Strong typing", level=2)
    add_para(doc, "DEAP's `PrimitiveSetTyped` gives every primitive an input and output type. Arithmetic accepts floats, Boolean operators accept booleans, comparisons convert floats to booleans, and `if_then_else` has signature `[Bool, Float, Float] -> Float`. Therefore a float-producing subtree cannot be inserted as the condition of `if_then_else`; invalid trees are prevented structurally rather than detected after execution.")
    add_code(doc, "if_then_else(condition: Bool, true_value: Float, false_value: Float) -> Float")

    doc.add_heading("7.3 Shared scoring convention", level=2)
    add_formula(doc, "Link selection", "chosen_link = argmax(score(block, link_state, t))", "The GP tree is evaluated once for each available link.")
    add_formula(doc, "Queue ordering", "highest score is served first", "The same score drives link choice and service order. Stable insertion order breaks equal-score ties.")
    add_formula(doc, "Deferral", "HOLD if no link exists or best_score < defer_threshold", "HOLD keeps the block in ingress for reconsideration on a later timestep.")

    doc.add_heading("8. Evolution engine", level=1)
    doc.add_heading("8.1 DEAP configuration", level=2)
    add_table(doc, ["Setting", "Value", "Role"], [
        ("Population", "48", "Must be divisible by four for DCD"),
        ("Generations", "40", "Evolution length"),
        ("Training episodes", "3 seeds x 3 scenarios", "Nine episodes per individual"),
        ("Crossover", "0.7", "Exchange compatible subtrees"),
        ("Mutation", "0.2", "Generate structural variation"),
        ("Depth", "Maximum 6 (+ context leaf handling)", "Bound complexity and bloat"),
        ("Survival", "selNSGA2", "Pareto rank and crowding distance"),
        ("Mating", "selTournamentDCD", "Dominance/crowding parent selection"),
        ("Runs", "20", "Independent evolutionary repetitions"),
        ("Run RNG", "1000 + run_index", "Reproducible but distinct runs"),
    ], [2000, 2350, 5010], "Table 7. Evolution configuration")
    add_callout(doc, "Pending approval", "The methodology names double-tournament parsimony but does not specify how to compose it with DCD. It is registered in the toolbox but not silently applied until the composition is approved.", "warning")

    doc.add_heading("8.2 Evolution loop", level=2)
    add_numbers(doc, [
        "Create a typed random population and evaluate all individuals.",
        "Apply NSGA-II to assign Pareto rank and crowding distance.",
        "Select parents with DCD, clone them, then apply crossover and mutation.",
        "Evaluate only offspring whose fitness became invalid.",
        "Combine parents and offspring; keep the next population with NSGA-II.",
        "Save generation history and the final first Pareto front.",
        "Repeat independently for 20 run indices.",
    ])

    doc.add_heading("9. Baselines and objectives", level=1)
    doc.add_heading("9.1 Expert heuristic", level=2)
    add_bullets(doc, [
        "If no link is available, HOLD.",
        "CRITICAL: fiber, then optical, then acoustic.",
        "HIGH: fiber if uncongested, otherwise optical, then acoustic.",
        "MEDIUM/LOW: least-loaded fiber or optical; acoustic only when both are unavailable.",
        "Fallback: highest-SNR available link.",
        "Service score: CRITICAL 8, HIGH 4, MEDIUM 2, LOW 1.",
    ])
    add_para(doc, "The heuristic is deliberately blind to block service time. This is the documented gap GP may exploit, not permission to disadvantage the heuristic through reversed queue order.")

    doc.add_heading("9.2 Random baseline", level=2)
    add_para(doc, "The random baseline uniformly chooses among available links and provides a sanity floor. If random performance is not clearly below the expert heuristic, simulator calibration or routing logic must be questioned.")

    doc.add_heading("9.3 Objective functions", level=2)
    add_formula(doc, "O1 - Weighted PDR (maximize)", "sum(weight * delivered) / sum(weight * generated)", "Priority weights are 8, 4, 2, and 1 for CRITICAL through LOW.")
    add_formula(doc, "O2 - Penalized latency (minimize)", "mean(actual_latency if delivered else full_TTL)", "Undelivered blocks cannot disappear from the latency objective.")
    add_formula(doc, "O3 - CRITICAL PDR (maximize)", "delivered_CRITICAL / generated_CRITICAL", "This isolates the most important traffic class.")
    add_callout(doc, "Diagnostic only", "Jain's fairness index is not an objective and must not affect evolution, Pareto ranking, tree selection, or the primary hypothesis tests.", "note")

    doc.add_heading("10. Seed discipline and policy selection", level=1)
    doc.add_picture(str(seed_path), width=Inches(6.6))
    set_last_image_alt(doc, "Separated seed protocol: training seeds 1 to 500, validation seeds 501 to 600, and final test seeds 900 to 919.")
    cap = doc.add_paragraph("Figure 2. Training, validation, and final-test separation")
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.runs[0].italic = True
    cap.runs[0].font.size = Pt(9)
    cap.runs[0].font.color.rgb = rgb(MID_GRAY)
    add_table(doc, ["Pool", "Seeds", "Permitted use", "Forbidden use"], [
        ("Training", "1-500", "Fitness during evolution", "Final selection or final claims"),
        ("Validation", "501-600", "One ideal-point tree per run", "Changing evolution or final hypothesis tests"),
        ("Final test", "900-919", "One authorized final comparison", "Evolution or validation selection"),
    ], [1600, 1400, 3200, 3160], "Table 8. Seed protocol")

    doc.add_heading("10.1 Ideal-point selection", level=2)
    add_numbers(doc, [
        "For one run, reevaluate every Pareto-front tree on validation seeds and the three training scenarios.",
        "Normalize weighted PDR, penalized latency, and critical PDR to [0,1] within that run's front.",
        "Measure Euclidean distance to the ideal point (1,0,1).",
        "Select the smallest-distance tree; break a tie using fewer nodes.",
        "Repeat separately for all 20 runs.",
        "Pair selected policy i with locked test seed i for each final scenario.",
    ])

    doc.add_heading("11. Statistical analysis", level=1)
    doc.add_heading("11.1 Why pairing is required", level=2)
    add_para(doc, "GP and heuristic are evaluated under the same seed so they experience matched traffic and channel randomness. The useful observation is the within-seed difference, not two unrelated groups. Pairing reduces nuisance variation and supports the Wilcoxon signed-rank test.")
    add_formula(doc, "Paired difference", "d_s = GP_run_i(seed_s) - Heuristic(seed_s)", "For penalized latency, lower is better, so interpretation must respect objective direction.")

    doc.add_heading("11.2 Required reporting", level=2)
    add_table(doc, ["Method", "Purpose", "Output"], [
        ("Wilcoxon signed-rank", "Nonparametric paired significance", "Statistic and raw p-value"),
        ("Cliff's delta", "Magnitude/stochastic dominance", "Point estimate and bootstrap 95% CI"),
        ("Holm-Bonferroni", "Control family-wise error across 15 tests", "Adjusted decision/adjusted p-value"),
        ("Descriptive summary", "Communicate practical magnitude", "Mean, SD, CI, n=20, box plots"),
    ], [2000, 3300, 4060], "Table 9. Statistical methods")
    add_callout(doc, "Interpretation rule", "A tiny mean difference may be consistent and statistically significant without being practically important. Report both effect magnitude and corrected significance.", "warning")

    doc.add_heading("12. Outputs and reproducibility", level=1)
    doc.add_heading("12.1 Output chain", level=2)
    add_code(doc, "campaign_results.json\n  -> per-run Pareto fronts + histories + training seeds\nvalidation selection\n  -> 20 selected policies + validation fitness\nper_seed_results.json\n  -> 20 paired observations x 5 scenarios x 3 objectives\nanalysis\n  -> statistical JSON + box plots + convergence figures + manuscript tables")
    add_para(doc, "Every reported value must originate from a saved file. Logs must contain run index, tree string, training seeds, validation seeds, test seed, scenario, objective values, and sufficient metadata to reconstruct the result.")

    doc.add_heading("12.2 Current artifact validity", level=2)
    add_table(doc, ["Artifact", "Current status", "Final-paper use"], [
        ("Source and tests", "Current at 63bcee0", "Valid implementation evidence"),
        ("Locked test seeds", "900-919 present", "Use only after authorization"),
        ("invalid_pre_fix_campaign_results.json", "Archived flawed one-run campaign", "Do not use"),
        ("invalid_pre_fix_per_seed_results.json", "Archived flawed five-seed output", "Do not use"),
        ("Existing figures/statistics", "Predate latest defect correction", "Regenerate"),
        ("Corrected 20-run campaign", "Not generated", "Pending"),
        ("Final report PDF/manuscript", "Not present", "Pending"),
    ], [2600, 3600, 3160], "Table 10. Artifact validity as of 7 August 2026")

    doc.add_heading("13. Student-wise implementation progress", level=1)
    doc.add_heading("13.1 Stavina - simulator and physics", level=2)
    add_para(doc, "Expected: configuration, channels, degradation/failures, traffic, scenarios, score-ordered network queues, byte-budget service, and accounting tests.")
    add_para(doc, "Implemented: channel state construction, all five scenarios, Poisson/lognormal/truncated traffic, queue and serialization service, corrected score direction, propagation/modem transit, and episode accounting.")
    add_para(doc, "Output: reproducible block-level outcomes and episode inputs for both GP and baselines.")
    add_para(doc, "Remaining: exact logged 20-seed G1 calibration; approval of diagnostic formulas; evidence supporting the 125-arrival/s lock.")

    doc.add_heading("13.2 Tejas - GP engine", level=2)
    add_para(doc, "Expected: typed feature set, interpreter, HOLD-aware GP controller, NSGA-II/DCD toolbox, depth controls, evolution, and the handwritten-tree G2 gate.")
    add_para(doc, "Implemented: complete typed feature/operator set, custom typed generator, interpreter, consistent max-score controller, HOLD, NSGA-II, DCD, static limits, locked training seeds, nine-episode fitness, and parallel campaign scaffolding.")
    add_para(doc, "Output: human-readable policy trees, fitness values, histories, and Pareto fronts.")
    add_para(doc, "Remaining: approved parsimony composition, representative generation logging, corrected 20-run campaign, G3 convergence/duplicate evidence, and final tree translations.")

    doc.add_heading("13.3 Sumedha - metrics, statistics, baselines, and writing", level=2)
    add_para(doc, "Expected: the three corrected objectives, paired statistical tests, baselines, test-seed lock, figures, references, and manuscript preparation.")
    add_para(doc, "Implemented: weighted PDR, penalized latency, critical PDR, diagnostic JFI function, Wilcoxon, Cliff's delta with bootstrap CI, Holm correction, expert/random baselines, per-run validation selection, paired output structure, and plotting/statistics pipelines.")
    add_para(doc, "Output: analysis JSON schemas, figure generation, seed pairing, and preserved invalid pre-fix artifacts.")
    add_para(doc, "Remaining: six reference PDFs, corrected final evaluation, regenerated figures/statistics, approved diagnostic reporting, and final manuscript/report.")

    doc.add_heading("14. Verification and current quality", level=1)
    doc.add_heading("14.1 Fresh test run", level=2)
    add_code(doc, ".venv\\Scripts\\python.exe -m pytest -q --basetemp=tmp\\pytest-progress-report -p no:cacheprovider\n\n.......................... [ 41%]\n.................xx..................................................... [ 83%]\n............................                                             [100%]\n170 passed, 2 xfailed in 95.29s (0:01:35)")
    add_para(doc, "The 170 passing tests cover contract validation, channels, traffic, queues, transit latency, accounting, GP typing and operators, G2 interpreter behavior, evolution configuration, objectives, statistics, validation selection, paired output structure, and smoke/integration behavior. The two xfailed tests are intentionally marked expected failures and do not fail the suite.")
    add_callout(doc, "Scope of evidence", "Passing tests show implementation consistency. They do not prove GP superiority and do not replace the corrected full campaign.", "note")

    doc.add_heading("14.2 Important test limitation", level=2)
    add_para(doc, "The automated calibration test is a fast regression proxy: it uses three seeds and relaxed thresholds. It is not the exact supervisor gate requiring all 20 seeds, the original normal/cable ranges, random below heuristic in every scenario, and accounting closure over 100 random episodes. The exact gate must be run and saved separately.")

    doc.add_heading("15. Limitations, approvals, and next steps", level=1)
    doc.add_heading("15.1 Pending approvals", level=2)
    add_numbers(doc, [
        "How double-tournament parsimony should be composed with DCD without altering the three objectives.",
        "How one representative individual should be selected for each generation's convergence log.",
        "Definitions for JFI, overflow rate, hold rate, throughput, and mean queue bytes; these remain diagnostics only.",
        "Whether 125 arrivals/s is officially supported by complete G1 evidence.",
        "Whether G1 may inspect seeds 900-919 despite the final-test lock rule.",
        "Authorization to launch the corrected 20-run campaign and final test evaluation.",
    ])

    doc.add_heading("15.2 Required next sequence", level=2)
    add_numbers(doc, [
        "Obtain written decisions on all pending methodology points.",
        "Place the six verified citation PDFs under refs/.",
        "Run and save the exact G1 calibration gate; confirm the arrival-rate lock.",
        "Run a small two-run corrected smoke campaign without opening final test data.",
        "Inspect accounting, logs, fronts, policy duplicates, and convergence.",
        "Launch all 20 corrected evolution runs.",
        "Select one policy per run using validation data only.",
        "After authorization, evaluate the 20 policy-seed pairs on all five scenarios.",
        "Apply the declared 15-test statistical family and regenerate every figure/table.",
        "Trace every manuscript number to a saved log and complete independent review.",
    ])

    doc.add_heading("Appendix A. Formula sheet", level=1)
    add_table(doc, ["Concept", "Formula / rule"], [
        ("Serialization time", "size_bytes * 8 / rate_bps"),
        ("Propagation time", "distance_m / propagation_speed_mps"),
        ("Total latency", "queue wait + serialization + propagation + modem"),
        ("Byte budget", "rate_bps / 8 * timestep_s"),
        ("Priority normalization", "(3 - priority) / 3"),
        ("TTL fraction", "(deadline - t) / ttl_s"),
        ("Service-time normalization", "serialization_time / remaining_TTL"),
        ("Weighted PDR", "sum(w*delivered) / sum(w*generated)"),
        ("Penalized latency", "mean(actual if delivered else full TTL)"),
        ("Critical PDR", "delivered critical / generated critical"),
        ("Accounting", "generated = delivered + channel drop + overflow + expired + residual"),
        ("Ideal point", "minimum normalized distance to (1,0,1)"),
    ], [3000, 6360])

    doc.add_heading("Appendix B. Glossary", level=1)
    glossary = [
        ("Block", "The heterogeneous unit of generated data; not a fixed-size packet."),
        ("Controller", "An object that selects a link or HOLD and supplies a service-order score."),
        ("Crowding distance", "NSGA-II diversity measure favoring sparsely populated objective regions."),
        ("DCD", "Dominance and crowding-distance tournament used for mating selection."),
        ("Ephemeral constant", "A random numeric constant embedded in a generated GP tree."),
        ("HOLD", "Return value None; retain a block in ingress for later reconsideration."),
        ("Holm-Bonferroni", "Step-down family-wise error correction across multiple tests."),
        ("JFI", "Jain's fairness index; retained only as a diagnostic."),
        ("LinkState", "Immutable effective link snapshot visible to a controller."),
        ("NSGA-II", "Multi-objective evolutionary algorithm using non-dominated sorting and crowding."),
        ("Pareto front", "Policies for which no other policy is at least as good on all objectives and better on one."),
        ("Penalized latency", "Latency metric charging full TTL to every undelivered block."),
        ("Residual", "Block still in backlog, queue, serialization, or transit at episode end."),
        ("SNR", "Signal-to-noise ratio, a measure of communication signal quality."),
        ("Strong typing", "GP constraint that only type-compatible primitives and subtrees can connect."),
        ("TTL", "Time-to-live; the block's delivery deadline interval."),
        ("Wilcoxon signed-rank", "Nonparametric test of paired differences."),
    ]
    add_table(doc, ["Term", "Meaning"], glossary, [2200, 7160])

    doc.add_heading("Appendix C. Study and viva questions", level=1)
    qa = [
        ("Why does acoustic communication create the main scheduling challenge?", "Its 50 kbps rate makes medium/large blocks take 80-3200 seconds, often beyond TTL."),
        ("Why not model one packet per timestep?", "That would make fast and slow links complete one item equally often and destroy rate realism."),
        ("Why is service_time_norm important?", "It exposes whether a specific block can physically finish on a candidate link before its deadline."),
        ("Why must score direction be identical?", "The same GP function claims to control link choice and service order; opposite directions make the representation contradictory."),
        ("Why count residuals as failures?", "Otherwise HOLD-everything can achieve an artificial perfect delivery ratio."),
        ("Why are objectives multi-objective instead of one weighted sum?", "NSGA-II preserves explicit trade-offs rather than hiding value judgments in one arbitrary coefficient set."),
        ("Why use validation seeds?", "They select one tree per run without adapting the tree to final test outcomes."),
        ("Why use paired tests?", "Matching seeds controls traffic/channel randomness and tests within-seed controller differences."),
        ("Why is statistical significance insufficient?", "A consistently tiny difference may have a small p-value but little engineering value."),
        ("What makes a result reproducible?", "Saved configuration, run/tree/seed metadata, deterministic RNG discipline, and logs that regenerate every figure."),
    ]
    for question, answer in qa:
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(5)
        p.paragraph_format.space_after = Pt(2)
        r = p.add_run("Q: " + question)
        set_run_font(r, size=10.5, color=NAVY, bold=True)
        p2 = doc.add_paragraph()
        p2.paragraph_format.left_indent = Inches(0.18)
        p2.paragraph_format.space_after = Pt(6)
        r2 = p2.add_run("A: " + answer)
        set_run_font(r2, size=10.3, color=DARK)

    doc.add_heading("Appendix D. Commands and file map", level=1)
    add_code(doc, "# Activate environment (PowerShell)\n.venv\\Scripts\\Activate.ps1\n\n# Run all tests\npython -m pytest -q\n\n# Run focused GP tests\npython -m pytest tests/test_gp.py tests/test_gp_interpreter.py tests/test_gp_integration.py -v\n\n# Run analysis from a valid per-seed file\npython -m src.udc.analysis --mode gp_vs_heuristic --input results/logs/per_seed_results.json\n\n# Evaluation bridge (production only after approval)\npython -m src.udc.run_evaluation --campaign results/logs/campaign_results.json --seeds results/test_seeds.json --out-dir results")
    add_table(doc, ["File", "Purpose"], [
        ("config/default.yaml", "All simulation, link, traffic, noise, and scenario parameters"),
        ("src/udc/contract.py", "Frozen shared interfaces"),
        ("src/udc/channel.py", "Effective channel-state construction"),
        ("src/udc/traffic.py", "Stochastic block generation"),
        ("src/udc/scenarios.py", "Five failure/degradation presets"),
        ("src/udc/network.py", "Queues, serialization, transit, and accounting"),
        ("src/udc/episode.py", "Episode execution and objective aggregation"),
        ("src/udc/gp.py", "Typed primitives, interpreter, controller, toolbox"),
        ("src/udc/evolve.py", "Evolution runs and Pareto fronts"),
        ("src/udc/baselines.py", "Expert and random controllers"),
        ("src/udc/metrics.py", "Objectives, statistics, and diagnostics"),
        ("src/udc/run_evaluation.py", "Validation selection and paired final evaluation"),
        ("src/udc/analysis.py", "Statistical reporting and figures"),
        ("tests/", "Unit, integration, smoke, methodology, and analysis verification"),
        ("results/", "Saved logs, figures, and statistics"),
        ("refs/", "Required local PDFs for every citation; currently empty"),
    ], [3000, 6360])

    doc.add_heading("Source and revision note", level=1)
    add_para(doc, "Primary methodology source: Corrected Methodology Specification (`docs/Methodology.pdf`). Supporting project source: supervisor assignment and individual-work brief supplied with the task. Implementation evidence: repository revision `63bcee0`, current source files, Git history, and the full pytest run recorded in Chapter 14.")
    add_para(doc, "This document is a study and implementation guide, not a final experimental-results paper. Any performance result generated before the latest defect-fix revision must remain labelled invalid or stale until the corrected campaign is completed.")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUT)
    print(OUT)


if __name__ == "__main__":
    build_report()
