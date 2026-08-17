from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "STUDENT_C_COMPREHENSIVE_REPORT.docx"

BLUE = "2E74B5"
DARK_BLUE = "1F4D78"
NAVY = "17365D"
INK = "202124"
MUTED = "5F6368"
LIGHT = "F2F4F7"
PALE_BLUE = "E8EEF5"
GREEN = "2E7D32"
WHITE = "FFFFFF"


def rgb(value: str) -> RGBColor:
    return RGBColor.from_string(value)


def set_run(run, *, size=None, bold=None, italic=None, color=INK, font="Calibri"):
    run.font.name = font
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), font)
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), font)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic
    if color:
        run.font.color.rgb = rgb(color)


def shade(cell, fill: str):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def margins(cell, top=90, start=120, bottom=90, end=120):
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for side, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{side}"))
        if node is None:
            node = OxmlElement(f"w:{side}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def repeat_header(row):
    tr_pr = row._tr.get_or_add_trPr()
    node = OxmlElement("w:tblHeader")
    node.set(qn("w:val"), "true")
    tr_pr.append(node)


def set_table_geometry(table, widths: list[int], indent=120):
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(sum(widths)))
    tbl_w.set(qn("w:type"), "dxa")
    tbl_ind = tbl_pr.find(qn("w:tblInd"))
    if tbl_ind is None:
        tbl_ind = OxmlElement("w:tblInd")
        tbl_pr.append(tbl_ind)
    tbl_ind.set(qn("w:w"), str(indent))
    tbl_ind.set(qn("w:type"), "dxa")
    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(width))
        grid.append(col)
    for row in table.rows:
        for cell, width in zip(row.cells, widths):
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_w = tc_pr.find(qn("w:tcW"))
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                tc_pr.append(tc_w)
            tc_w.set(qn("w:w"), str(width))
            tc_w.set(qn("w:type"), "dxa")
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            margins(cell)


def page_field(paragraph):
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = paragraph.add_run("Page ")
    set_run(run, size=9, color=MUTED)
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    text = OxmlElement("w:instrText")
    text.set(qn("xml:space"), "preserve")
    text.text = " PAGE "
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend([begin, text, separate, end])


def configure(doc: Document):
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(1)
    section.right_margin = Inches(1)
    section.bottom_margin = Inches(1)
    section.left_margin = Inches(1)
    section.header_distance = Inches(0.492)
    section.footer_distance = Inches(0.492)

    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal._element.rPr.rFonts.set(qn("w:ascii"), "Calibri")
    normal._element.rPr.rFonts.set(qn("w:hAnsi"), "Calibri")
    normal.font.size = Pt(11)
    normal.font.color.rgb = rgb(INK)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.10

    for name, size, color, before, after in (
        ("Heading 1", 16, BLUE, 16, 8),
        ("Heading 2", 13, BLUE, 12, 6),
        ("Heading 3", 12, DARK_BLUE, 8, 4),
    ):
        style = doc.styles[name]
        style.font.name = "Calibri"
        style._element.rPr.rFonts.set(qn("w:ascii"), "Calibri")
        style._element.rPr.rFonts.set(qn("w:hAnsi"), "Calibri")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = rgb(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True

    for name in ("List Bullet", "List Number"):
        style = doc.styles[name]
        style.font.name = "Calibri"
        style.font.size = Pt(11)
        style.paragraph_format.left_indent = Inches(0.5)
        style.paragraph_format.first_line_indent = Inches(-0.25)
        style.paragraph_format.space_after = Pt(8)
        style.paragraph_format.line_spacing = 1.167

    header = section.header
    p = header.paragraphs[0]
    p.text = "UDC-GP  |  Student C - Evaluation, Statistics and Writing"
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    set_run(p.runs[0], size=9, bold=True, color=MUTED)
    footer = section.footer
    page_field(footer.paragraphs[0])

    doc.core_properties.title = "Student C Comprehensive Report"
    doc.core_properties.subject = "Expected responsibilities, completed implementation, verification, and outputs"
    doc.core_properties.author = "UDC-GP Project Team"
    doc.core_properties.keywords = "Student C, Sumedha, metrics, statistics, baselines, evaluation, figures"


def para(doc, text="", *, bold_prefix=None, style=None, align=None):
    p = doc.add_paragraph(style=style)
    if bold_prefix and text.startswith(bold_prefix):
        r1 = p.add_run(bold_prefix)
        set_run(r1, bold=True)
        r2 = p.add_run(text[len(bold_prefix):])
        set_run(r2)
    else:
        r = p.add_run(text)
        set_run(r)
    if align is not None:
        p.alignment = align
    return p


def bullets(doc, items):
    for item in items:
        para(doc, item, style="List Bullet")


def numbers(doc, items):
    for item in items:
        para(doc, item, style="List Number")


def code(doc, text):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Inches(0.22)
    p.paragraph_format.right_indent = Inches(0.22)
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(8)
    p.paragraph_format.line_spacing = 1.0
    p_pr = p._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), "F7F8FA")
    p_pr.append(shd)
    for index, line in enumerate(text.splitlines()):
        if index:
            p.add_run().add_break()
        r = p.add_run(line)
        set_run(r, size=9.3, font="Consolas", color=NAVY)
    return p


def callout(doc, label, text):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Inches(0.18)
    p.paragraph_format.right_indent = Inches(0.18)
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(10)
    p_pr = p._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), PALE_BLUE)
    p_pr.append(shd)
    r1 = p.add_run(f"{label}: ")
    set_run(r1, bold=True, color=NAVY)
    r2 = p.add_run(text)
    set_run(r2, color=INK)


def table(doc, headers, rows, widths, caption=None):
    if caption:
        p = doc.add_paragraph(caption)
        p.paragraph_format.space_before = Pt(4)
        p.paragraph_format.space_after = Pt(4)
        set_run(p.runs[0], size=9, italic=True, color=MUTED)
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Table Grid"
    hdr = t.rows[0]
    repeat_header(hdr)
    for cell, text in zip(hdr.cells, headers):
        shade(cell, PALE_BLUE)
        p = cell.paragraphs[0]
        p.paragraph_format.space_after = Pt(0)
        r = p.add_run(text)
        set_run(r, size=9.5, bold=True, color=NAVY)
    for values in rows:
        row = t.add_row()
        for index, (cell, value) in enumerate(zip(row.cells, values)):
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            r = p.add_run(str(value))
            set_run(r, size=9.3, color=INK)
            if index == 0 and len(headers) <= 3:
                r.bold = True
    set_table_geometry(t, widths)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(2)
    return t


def title_page(doc):
    para(doc, "STUDENT C PROJECT REPORT", align=WD_ALIGN_PARAGRAPH.CENTER)
    p = doc.paragraphs[-1]
    p.paragraph_format.space_before = Pt(80)
    p.paragraph_format.space_after = Pt(14)
    set_run(p.runs[0], size=12, bold=True, color=BLUE)

    p = para(doc, "Evaluation, Statistics and Writing", align=WD_ALIGN_PARAGRAPH.CENTER)
    p.paragraph_format.space_after = Pt(8)
    set_run(p.runs[0], size=28, bold=True, color=NAVY)

    p = para(doc, "Comprehensive assignment-to-implementation report", align=WD_ALIGN_PARAGRAPH.CENTER)
    p.paragraph_format.space_after = Pt(34)
    set_run(p.runs[0], size=14, color=DARK_BLUE)

    table(doc, ["Student", "Project", "Verification snapshot"], [
        ("Sumedha (Student C)", "Genetic Programming for Underwater Data Centre Communication", "38 Student C tests passed"),
    ], [2100, 4760, 2500])

    p = para(doc, "Prepared from the current repository implementation and the original student allocation.", align=WD_ALIGN_PARAGRAPH.CENTER)
    p.paragraph_format.space_before = Pt(24)
    set_run(p.runs[0], size=10, italic=True, color=MUTED)

    callout(doc, "Report focus", "This document records Student C's assigned responsibilities, the implementation completed for those responsibilities, verification evidence, and the outputs produced by the evaluation workflow.")
    doc.add_page_break()


def build():
    doc = Document()
    configure(doc)
    title_page(doc)

    doc.add_heading("1. Executive summary", level=1)
    para(doc, "Student C owns the scientific evaluation layer of the UDC-GP project. This layer converts block-level simulation outcomes into methodology-aligned objectives, provides expert and random baselines, selects independently evolved GP policies using validation data, performs paired comparisons on locked test seeds, applies non-parametric significance testing and effect-size analysis, and exports machine-readable statistics and publication-ready figures.")
    para(doc, "The implemented work replaces the earlier objective set with weighted delivery, deadline-aware latency, and CRITICAL-class delivery. Jain's fairness index remains available only as a diagnostic. The evaluation pipeline preserves seed pairing and applies one Holm-Bonferroni family across the five scenarios and three objectives.")
    callout(doc, "Verified status", "The focused Student C test suite completed with 38 passing tests in 4.12 seconds.")

    doc.add_heading("2. What Student C was expected to do", level=1)
    doc.add_heading("2.1 Original role", level=2)
    bullets(doc, [
        "Define and implement the project performance metrics.",
        "Perform the statistical comparison between the GP controller and the expert heuristic.",
        "Generate figures suitable for technical analysis and manuscript use.",
        "Support manuscript preparation with traceable numerical outputs.",
        "Understand and explain why the experiment uses paired seeds rather than independent groups.",
    ])

    doc.add_heading("2.2 Corrected methodology requirements", level=2)
    table(doc, ["Expected item", "Methodology requirement", "Implemented result"], [
        ("Objective 1", "Weighted PDR with priority weights 8, 4, 2, 1", "Implemented as weighted_pdr"),
        ("Objective 2", "Penalised latency; every undelivered block contributes its full TTL", "Implemented as penalised_latency"),
        ("Objective 3", "Delivery ratio restricted to CRITICAL blocks", "Implemented as critical_pdr"),
        ("Diagnostic", "Retain Jain's fairness only for diagnostics", "Separated from the optimization objectives"),
        ("Inference", "Paired Wilcoxon signed-rank test", "Implemented for seed-matched controller results"),
        ("Effect size", "Cliff's delta", "Implemented with a paired bootstrap confidence interval"),
        ("Multiplicity", "Holm-Bonferroni correction", "Applied to the complete scenario-objective family"),
        ("Baselines", "Static Priority Heuristic and Random Baseline", "Both implement the shared Controller protocol"),
        ("Evaluation", "Validation selection followed by paired final testing", "Implemented with explicit seed-pool enforcement"),
    ], [1800, 3700, 3860], "Table 1. Expected work and completed implementation")

    doc.add_heading("3. Completed metrics implementation", level=1)
    doc.add_heading("3.1 Common block record", level=2)
    para(doc, "The metrics module defines a minimal immutable BlockRecord containing priority, delivery status, delivered latency, and full TTL. Metric functions also accept dictionaries, which makes the layer usable with synthetic data, real episode records, and saved JSON structures.")

    doc.add_heading("3.2 Weighted packet delivery ratio", level=2)
    code(doc, "Weighted PDR = sum(priority_weight x delivered_indicator)\n               / sum(priority_weight x generated_indicator)\n\nWeights: CRITICAL=8, HIGH=4, MEDIUM=2, LOW=1")
    para(doc, "This objective gives greater scientific importance to delivery of urgent data. A delivered CRITICAL block contributes eight times the numerator weight of a delivered LOW block.")

    doc.add_heading("3.3 Penalised latency", level=2)
    code(doc, "block contribution = actual end-to-end latency, if delivered\n                   = full original TTL, if undelivered\n\nPenalised latency = mean(block contribution over every generated block)")
    para(doc, "The function includes every generated block in the denominator. Channel loss, overflow, expiration, and residual outcomes therefore contribute a meaningful deadline penalty instead of disappearing from the latency result.")

    doc.add_heading("3.4 CRITICAL-class PDR", level=2)
    code(doc, "CRITICAL PDR = delivered CRITICAL blocks / generated CRITICAL blocks")
    para(doc, "This objective isolates emergency and safety-relevant traffic behavior from the aggregate delivery score.")

    doc.add_heading("3.5 Diagnostics and integrity support", level=2)
    bullets(doc, [
        "Jain's fairness index is implemented as a diagnostic function and is not used as an optimization objective.",
        "The accounting-identity helper verifies that every generated block belongs to exactly one terminal or residual category.",
        "The convergence helper detects fitness plateaus and reports final and best observed fitness values.",
        "Descriptive confidence intervals are available for summaries and are kept separate from the Wilcoxon hypothesis test.",
    ])

    doc.add_heading("4. Completed baseline controllers", level=1)
    doc.add_heading("4.1 Static Priority Heuristic", level=2)
    para(doc, "The expert baseline is deterministic and implements the shared Controller interface through decide() and score(). It chooses among available links using the methodology rules and supplies a service-order score using the same higher-is-better convention as the network queues.")
    table(doc, ["Traffic class", "Routing behavior", "Queue score"], [
        ("CRITICAL", "Fiber, then optical, then acoustic", "8"),
        ("HIGH", "Uncongested fiber, then optical, then acoustic", "4"),
        ("MEDIUM", "Least-loaded fiber/optical; acoustic as fallback", "2"),
        ("LOW", "Least-loaded fiber/optical; acoustic as fallback", "1"),
    ], [1700, 5860, 1800], "Table 2. Static Priority Heuristic behavior")
    para(doc, "If no link is available, the heuristic returns HOLD. Its documented limitation is that it does not explicitly compare block size with service time, preserving a legitimate optimization opportunity for GP.")

    doc.add_heading("4.2 Random Baseline", level=2)
    para(doc, "The Random Baseline selects uniformly among available links using a seeded random-number generator. It returns HOLD when no link is available and supplies randomized service scores. The fixed seed makes this sanity baseline reproducible.")

    doc.add_heading("4.3 Version traceability", level=2)
    callout(doc, "Frozen baseline evidence", "Commit e709341, dated 28 July 2026, records the Static Priority Heuristic, the corrected metrics, and the 20-test-seed protocol before GP experimentation.")

    doc.add_heading("5. Completed evaluation pipeline", level=1)
    doc.add_heading("5.1 Complete flow", level=2)
    numbers(doc, [
        "Load the saved evolutionary campaign and validate its Pareto-front records.",
        "Reconstruct each saved GP tree using the typed primitive set.",
        "For every independent evolutionary run, reevaluate that run's Pareto front on validation seeds 501-600 and the training scenarios.",
        "Normalize the three objectives within that run and choose the tree nearest the ideal point (1, 0, 1), breaking ties in favor of fewer nodes.",
        "Map the selected policy from run i to final test seed i, producing one independently selected policy per paired test observation.",
        "Run the GP policy and Static Priority Heuristic on the same scenario and seed.",
        "Compute weighted PDR, penalised latency, and CRITICAL PDR from both block-record sets.",
        "Write seed-level observations, policy identities, and run-to-seed mappings to JSON.",
        "Pass the paired observations into the statistical and figure-generation pipeline.",
    ])

    doc.add_heading("5.2 Seed separation", level=2)
    table(doc, ["Seed pool", "Range", "Implemented use"], [
        ("Training", "1-500", "Fitness evaluation inside independent GP runs"),
        ("Validation", "501-600", "Select one representative policy from each run"),
        ("Final test", "900-919", "Twenty paired GP-versus-heuristic observations"),
    ], [2100, 1700, 5560], "Table 3. Experimental seed discipline")
    para(doc, "Production evaluation validates the exact final seed sequence and requires exactly twenty selected policies. The saved output includes policy_runs, evaluation_pairs, and selected_policies for full traceability.")

    doc.add_heading("5.3 Data contracts and outputs", level=2)
    table(doc, ["Output", "Contents", "Consumer"], [
        ("per_seed_results.json", "Seeds, run-to-seed pairs, selected trees, GP metrics, heuristic metrics", "Statistical comparison"),
        ("gp_run_<i>.json", "Generation-wise objective history for run i", "Convergence plots and summaries"),
        ("gp_vs_heuristic.json", "Means, Wilcoxon p-values, Cliff's delta, confidence intervals, Holm decisions", "Technical report and manuscript"),
        ("summary.json", "Convergence and descriptive summaries", "Progress analysis"),
        ("box_*.png", "GP-versus-heuristic objective distributions", "Figures and presentations"),
    ], [2200, 4700, 2460], "Table 4. Student C output artifacts")

    doc.add_heading("6. Completed statistical methodology", level=1)
    doc.add_heading("6.1 Paired Wilcoxon signed-rank test", level=2)
    para(doc, "For each scenario-objective cell, GP and heuristic values are aligned by seed. The implementation checks that both arrays have equal length, computes the within-seed differences, handles the all-zero-difference case, and calls scipy.stats.wilcoxon for the paired non-parametric test.")
    callout(doc, "Why pairing is correct", "Both controllers experience the same random traffic and channel realization for a given seed. Pairing removes much of that between-seed variability, so the test focuses on the controller difference rather than unrelated random difficulty.")

    doc.add_heading("6.2 Cliff's delta", level=2)
    para(doc, "Cliff's delta reports effect direction and magnitude on a scale from -1 to +1. Positive values favor GP, negative values favor the heuristic, and values near zero indicate little stochastic dominance. A reproducible paired bootstrap routine provides a 95% interval around the effect-size estimate.")

    doc.add_heading("6.3 Holm-Bonferroni family", level=2)
    para(doc, "The analysis assembles all raw p-values before significance decisions are reported. It then applies the Holm step-down procedure to one declared family containing five scenarios multiplied by three objectives, for a total of fifteen hypothesis tests.")
    code(doc, "family size = 5 scenarios x 3 objectives = 15 tests\nordered thresholds = alpha/(15-rank+1)\nstop rejecting after the first non-rejection")

    doc.add_heading("6.4 Descriptive reporting", level=2)
    bullets(doc, [
        "Controller summaries are calculated from saved per-seed values.",
        "Machine-readable JSON stores the exact statistics used by figures and written interpretation.",
        "One comparison box plot is generated for each objective across all scenarios.",
        "Convergence, latency, and CRITICAL-PDR line plots are supported for run histories.",
    ])

    doc.add_heading("7. Completed figure and writing support", level=1)
    para(doc, "The plotting module provides reusable line, multi-line, bar, box, and convergence plots. Each plotting function creates parent directories as needed, uses consistent figure sizing, applies tight layout, saves at publication-friendly resolution, and closes the figure to avoid resource leakage during batch execution.")
    table(doc, ["Figure type", "Implemented use"], [
        ("Weighted-PDR box plot", "Compare paired GP and heuristic delivery performance by scenario"),
        ("Penalised-latency box plot", "Compare deadline-aware latency distributions"),
        ("CRITICAL-PDR box plot", "Compare protection of the highest-priority class"),
        ("Convergence line plot", "Show objective progression across generations"),
        ("Latency line plot", "Track penalised latency across generations"),
        ("CRITICAL-PDR line plot", "Track priority-specific delivery across generations"),
    ], [3000, 6360], "Table 5. Implemented visualization support")
    para(doc, "The analysis functions save statistics before reporting completion, enabling manuscript values and figures to originate from logged artifacts rather than manually retyped numbers.")

    doc.add_heading("8. Implementation file map", level=1)
    table(doc, ["File", "Student C contribution"], [
        ("src/udc/metrics.py", "Three methodology objectives, diagnostic fairness, accounting helper, convergence, Wilcoxon, Cliff's delta, bootstrap interval, Holm correction, descriptive interval"),
        ("src/udc/baselines.py", "Static Priority Heuristic and seeded Random Baseline"),
        ("src/udc/run_evaluation.py", "Campaign loading, GP reconstruction, per-run validation selection, 1-to-1 policy/test mapping, per-seed JSON logs"),
        ("src/udc/analysis.py", "Data loading, ideal-point selection, paired statistical analysis, summaries, JSON export, figure orchestration"),
        ("src/udc/plotting.py", "Reusable publication-oriented plot functions"),
        ("DATA_FORMAT.md", "Documented experiment record and output schemas"),
        ("tests/test_metrics.py", "Objective, diagnostic, integrity, and statistical unit tests"),
        ("tests/test_baselines.py", "Expert and random baseline behavior tests"),
        ("tests/test_analysis.py", "Loading, ideal-point selection, Holm application, statistics, and figure-output tests"),
        ("tests/test_run_evaluation.py", "Campaign, reconstruction, seed count, result schema, output log, and end-to-end evaluation tests"),
    ], [3000, 6360], "Table 6. Student C implementation ownership")

    doc.add_heading("9. Verification evidence", level=1)
    doc.add_heading("9.1 Fresh focused test run", level=2)
    para(doc, "The following Student C-focused test command was executed from the project virtual environment with a workspace-local pytest temporary directory:")
    code(doc, ".venv\\Scripts\\python.exe -m pytest tests\\test_metrics.py tests\\test_baselines.py tests\\test_analysis.py tests\\test_run_evaluation.py -q --basetemp=tmp\\pytest-student-c-report -p no:cacheprovider")
    code(doc, "......................................                                   [100%]\n38 passed in 4.12s")

    doc.add_heading("9.2 What the passing suite verifies", level=2)
    bullets(doc, [
        "Weighted PDR applies the configured priority weights correctly.",
        "Undelivered blocks contribute full TTL to penalised latency.",
        "CRITICAL PDR includes only CRITICAL-class blocks.",
        "Jain's fairness behaves as a diagnostic metric.",
        "Wilcoxon input pairing, Cliff's delta, and Holm-Bonferroni behavior are correct on synthetic data.",
        "The Static Priority Heuristic follows availability, congestion, fallback, HOLD, and service-score rules.",
        "Campaign records and GP tree strings can be loaded and reconstructed.",
        "Validation selection and per-seed evaluation produce the expected JSON schema and convergence logs.",
        "Statistical analysis writes parseable JSON and the required figure files.",
    ])

    doc.add_heading("10. Study explanation: paired seeds", level=1)
    para(doc, "A seed fixes the stochastic traffic arrivals, block sizes, TTL draws, channel noise, and failure realization used by an episode. When GP and the heuristic are run with the same seed, they face the same experimental difficulty. The meaningful observation is therefore the within-seed difference:")
    code(doc, "difference_i = GP_result(seed_i) - heuristic_result(seed_i)")
    para(doc, "An independent-groups design would mix controller effects with random differences between two unrelated collections of episodes. The paired design is more efficient because each seed acts as its own control. It also matches the Wilcoxon signed-rank test, which ranks the magnitudes of paired differences while considering their signs.")

    doc.add_heading("11. Consolidated completion record", level=1)
    table(doc, ["Area", "Completed outcome", "Evidence"], [
        ("Metrics", "Correct three-objective implementation", "metrics.py and metric tests"),
        ("Diagnostics", "Fairness and convergence kept outside optimization", "metrics.py separation and tests"),
        ("Baselines", "Deterministic expert heuristic plus seeded random baseline", "baselines.py and baseline tests"),
        ("Policy selection", "One validation-selected tree per independent run", "select_run_policies"),
        ("Seed protocol", "Training, validation, and final-test ranges enforced", "evolve/evaluation checks"),
        ("Paired evaluation", "One selected run policy mapped to one test seed", "evaluation_pairs output"),
        ("Statistics", "Wilcoxon, Cliff's delta, bootstrap interval, Holm correction", "analysis and metrics tests"),
        ("Figures", "Box, line, bar, multi-line, and convergence plot support", "plotting.py and generated PNG checks"),
        ("Writing support", "Traceable JSON summaries and documented data formats", "statistics outputs and DATA_FORMAT.md"),
        ("Verification", "Focused Student C suite passes", "38 passed in 4.12s"),
    ], [1800, 4680, 2880], "Table 7. Student C completion summary")

    doc.add_heading("12. Key viva-ready answers", level=1)
    table(doc, ["Question", "Concise answer"], [
        ("Why is plain PDR insufficient?", "It treats all blocks equally even though CRITICAL delivery is more valuable than LOW-priority delivery."),
        ("Why penalise undelivered latency with full TTL?", "Otherwise failed blocks vanish from the latency objective and a controller can appear fast by delivering only easy traffic."),
        ("Why retain Jain's fairness?", "It helps diagnose link-use balance, but it is not one of the research objectives."),
        ("Why use Wilcoxon?", "The final comparison is paired and does not require normally distributed differences."),
        ("Why report Cliff's delta?", "A p-value addresses evidence against a null hypothesis; delta describes practical effect direction and magnitude."),
        ("Why apply Holm-Bonferroni?", "Fifteen related tests increase false-positive risk, so the family-wise error rate must be controlled."),
        ("Why use validation seeds?", "They select a representative GP policy without using final test observations."),
        ("Why map one run to one test seed?", "It preserves independence across evolutionary runs and avoids presenting repeated measurements from a single selected policy as independent evidence."),
    ], [3300, 6060], "Table 8. Student C study questions")

    doc.add_heading("13. Final completion statement", level=1)
    para(doc, "Student C's implemented contribution forms the complete evaluation bridge between simulation/evolution outputs and defensible scientific reporting. It includes methodology-correct objectives, diagnostic separation, expert and random baselines, validation-only policy selection, seed-matched final comparisons, non-parametric inference, effect-size reporting, family-wise correction, plot generation, machine-readable logs, and automated verification.")
    callout(doc, "Current verification snapshot", "The repository is at commit 63bcee0, and the focused Student C suite reports 38 passed tests.")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUT)
    print(OUT)


if __name__ == "__main__":
    build()
