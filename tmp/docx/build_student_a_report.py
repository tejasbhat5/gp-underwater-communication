from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt

from build_student_c_report import (
    BLUE, DARK_BLUE, MUTED, NAVY, bullets, callout, code, configure,
    numbers, para, set_run, table,
)


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "STUDENT_A_COMPREHENSIVE_REPORT.docx"


def configure_a(doc: Document) -> None:
    configure(doc)
    normal = doc.styles["Normal"]
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.25
    for name, before, after in (
        ("Heading 1", 18, 10), ("Heading 2", 14, 7), ("Heading 3", 10, 5)
    ):
        style = doc.styles[name]
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
    for name in ("List Bullet", "List Number"):
        style = doc.styles[name]
        style.paragraph_format.left_indent = Inches(0.375)
        style.paragraph_format.first_line_indent = Inches(-0.188)
        style.paragraph_format.space_after = Pt(4)
        style.paragraph_format.line_spacing = 1.25
    header = doc.sections[0].header.paragraphs[0]
    header.text = "UDC-GP  |  Student A - Simulator"
    set_run(header.runs[0], size=9, bold=True, color=MUTED)
    doc.core_properties.title = "Student A Comprehensive Report"
    doc.core_properties.subject = "Simulator implementation, methodology alignment, tests, open work, and supervisor preparation"
    doc.core_properties.author = "UDC-GP Project Team"
    doc.core_properties.keywords = "Student A, Stavina, simulator, underwater links, traffic, accounting"


def title_page(doc: Document) -> None:
    p = para(doc, "STUDENT A TECHNICAL STUDY REPORT", align=WD_ALIGN_PARAGRAPH.CENTER)
    p.paragraph_format.space_before = Pt(76)
    p.paragraph_format.space_after = Pt(16)
    set_run(p.runs[0], size=12, bold=True, color=BLUE)
    p = para(doc, "Underwater Network Simulator", align=WD_ALIGN_PARAGRAPH.CENTER)
    p.paragraph_format.space_after = Pt(8)
    set_run(p.runs[0], size=30, bold=True, color=NAVY)
    p = para(doc, "Complete flow, methodology alignment, verification, remaining work, and supervisor preparation", align=WD_ALIGN_PARAGRAPH.CENTER)
    p.paragraph_format.space_after = Pt(32)
    set_run(p.runs[0], size=13.5, color=DARK_BLUE)
    table(doc, ["Student", "Primary ownership", "Fresh verification"], [
        ("Stavina (Student A)", "Channel, traffic, scenarios, queues, service, latency, and accounting", "48 tests passed"),
    ], [2050, 4810, 2500])
    p = para(doc, "Prepared from the corrected methodology, supervisor allocation, current source code, configuration, and focused test execution.", align=WD_ALIGN_PARAGRAPH.CENTER)
    p.paragraph_format.space_before = Pt(24)
    set_run(p.runs[0], size=10, italic=True, color=MUTED)
    callout(doc, "Revision snapshot", "Repository revision 63bcee0. The report separates implemented behavior from calibration evidence and definitions that still require approval.")
    doc.add_page_break()


def qa(doc: Document, question: str, answer: str) -> None:
    doc.add_heading(question, level=3)
    para(doc, answer)


def build() -> None:
    doc = Document()
    configure_a(doc)
    title_page(doc)

    doc.add_heading("1. Executive summary", level=1)
    para(doc, "Student A owns the discrete-time physical simulator used by every controller and evaluation result. The current implementation generates heterogeneous blocks, computes three time-varying link states through the required channel pipeline, routes blocks into score-ordered queues, serves queues using a byte budget, preserves exact serialization completion offsets, models propagation and modem delay with an in-transit state, and records delivery, channel loss, overflow, expiry, and end-of-episode residuals.")
    para(doc, "The focused Student A verification run completed with 48 passing tests in 52.18 seconds. It covers construction contracts, all five scenarios, traffic generation, queue ordering, byte-budget service, propagation delay, in-transit expiry, channel loss, overflow, reset behavior, and accounting closure. The exact supervisor G1 calibration remains distinct from these mechanics tests.")
    callout(doc, "Overall status", "The simulator mechanics are implemented and test-clean. Remaining work is principally experimental: produce the exact 20-seed gate evidence, preserve the calibration log supporting 125 arrivals/s, and obtain approval for diagnostic denominators and the test-seed access protocol.")

    doc.add_heading("2. What Student A was expected to do", level=1)
    doc.add_heading("2.1 Original allocation", level=2)
    bullets(doc, [
        "Implement channel.py using the five-stage pipeline: degradation multiplier, Gaussian noise, failure events, queue-state integration, and LinkState construction.",
        "Implement network.py with three links, controller-score priority queues, and a byte-budget service loop of rate_bps / 8 x timestep seconds.",
        "Implement traffic.py with Poisson arrivals, five block types, lognormal sizes, and truncated-normal TTL values.",
        "Implement scenarios.py with the five presets already declared in config/default.yaml.",
        "Write an accounting-identity test proving that no generated block disappears.",
        "Confirm that config/default.yaml is committed and calculate offered load and surviving capacity after a fibre cut.",
        "Report package compatibility problems because Python 3.14 is unusually new.",
    ])
    doc.add_heading("2.2 Deliverable status", level=2)
    table(doc, ["Deliverable", "Expected behavior", "Current result"], [
        ("channel.py", "Five-stage channel-state pipeline", "Implemented and tested"),
        ("network.py", "Three queues, byte budgets, exact latency/accounting", "Implemented and tested"),
        ("traffic.py", "Poisson, five types, lognormal sizes, truncated TTL", "Implemented and tested"),
        ("scenarios.py", "Five validated scenario presets", "Implemented and tested"),
        ("Accounting test", "Generated equals all terminal outcomes plus residual", "Implemented; focused tests pass"),
        ("Calibration gate", "Exact G1 on all 20 locked seeds", "Final evidence still to be produced"),
    ], [1900, 3860, 3600], "Table 1. Student A assignment and implementation state")

    doc.add_heading("3. End-to-end simulator flow", level=1)
    code(doc, "select scenario and reset episode\n        |\nfor every timestep:\n  generate Poisson arrivals -> construct Blocks\n  update fibre/optical/acoustic LinkState objects\n  ask controller for link or HOLD\n  insert routed blocks by descending controller score\n  expire queued blocks whose deadlines passed\n  serve rate_bps / 8 * dt bytes on each available link\n  move completed serializations into _in_transit\n  resolve arrival as delivered, channel-dropped, or expired\n        |\nfinal step: expose queues + active serialization + in-transit + HOLD backlog as residual\n        |\nverify generated = delivered + dropped_channel + dropped_overflow + expired + residual")
    para(doc, "The flow deliberately separates routing, serialization, physical latency, and terminal accounting. A controller can influence link selection and queue order, but it cannot bypass physical rate, loss, latency, availability, or deadline rules.")

    doc.add_heading("4. Physical link model", level=1)
    table(doc, ["Link", "Nominal rate", "Distance / propagation", "Modem", "Loss / SNR"], [
        ("Fibre", "200 Mbps", "20 km / about 0.10 ms", "1 ms", "0.001 / 40 dB"),
        ("Optical", "100 Mbps", "50 m / about 0.00022 ms", "5 ms", "0.02 / 25 dB"),
        ("Acoustic", "0.05 Mbps", "300 m / 200 ms", "50 ms", "0.08 / 15 dB"),
    ], [1500, 1700, 2700, 1300, 2160], "Table 2. Nominal link properties")
    para(doc, "Total nominal capacity is 200 + 100 + 0.05 = 300.05 Mbps. When fibre is cut, the surviving nominal capacity is optical plus acoustic: 100 + 0.05 = 100.05 Mbps. This is nominal service capacity; degradation and random variation can reduce effective capacity further.")

    doc.add_heading("4.1 Serialization-time examples", level=2)
    table(doc, ["Representative block", "Size", "Fibre", "Optical", "Acoustic"], [
        ("EMERGENCY", "2 KB", "0.00008 s", "0.00016 s", "0.32 s"),
        ("CONTROL", "10 KB", "0.0004 s", "0.0008 s", "1.6 s"),
        ("SENSOR", "50 KB", "0.002 s", "0.004 s", "8 s"),
        ("TELEMETRY", "500 KB", "0.02 s", "0.04 s", "80 s"),
        ("STORAGE", "20 MB", "0.8 s", "1.6 s", "3200 s"),
    ], [1900, 1500, 1900, 1900, 2160], "Table 3. Size x 8 / rate service-time intuition")
    callout(doc, "Key physical insight", "Acoustic is not merely a higher-latency link; its 50 kbps rate makes large blocks physically infeasible within ordinary TTLs. This is why byte-budget service is essential.")

    doc.add_heading("5. Offered-load calculation", level=1)
    table(doc, ["Block type", "Probability", "Representative mean size", "Weighted contribution"], [
        ("SENSOR", "0.60", "50,000 B", "30,000 B"),
        ("CONTROL", "0.15", "10,000 B", "1,500 B"),
        ("TELEMETRY", "0.15", "500,000 B", "75,000 B"),
        ("STORAGE", "0.05", "20,000,000 B", "1,000,000 B"),
        ("EMERGENCY", "0.05", "2,000 B", "100 B"),
        ("Total", "1.00", "-", "1,106,600 B/block"),
    ], [1900, 1500, 2600, 3360], "Table 4. Mean offered bytes per generated block")
    code(doc, "mean block size = 1,106,600 bytes\noffered load = arrival_rate * mean_size * 8\n\nmethodology value 20/s: 20 * 1,106,600 * 8 = 177.056 Mbps\ncurrent calibrated value 125/s: 125 * 1,106,600 * 8 = 1,106.6 Mbps")
    para(doc, "The current configuration uses 125 arrivals/s under the supervisor rule that only arrival_rate_per_s may be adjusted if the calibration gate fails. The 125/s value therefore creates substantial overload and must be supported by a saved calibration record, not only by a code comment.")

    doc.add_heading("6. Traffic generation", level=1)
    doc.add_heading("6.1 Poisson arrivals", level=2)
    para(doc, "TrafficGenerator models independent arrivals at rate lambda. Inter-arrival times are exponentially distributed, which yields a Poisson count over an interval. Sampling is seeded through the episode RNG, giving reproducible but stochastic workloads.")
    doc.add_heading("6.2 Block type, size, priority, and TTL", level=2)
    para(doc, "Each arrival first selects one of five block types using configured probabilities. The block size is sampled from that type's lognormal distribution, ensuring positive right-skewed values. TTL is sampled from a normal distribution and rejected or clipped below the configured minimum of 5 seconds, producing a truncated-normal deadline budget. Absolute deadline equals creation time plus TTL.")
    table(doc, ["Type", "Share", "Typical size", "Operational meaning"], [
        ("SENSOR", "60%", "50 KB", "Frequent sensor measurements"),
        ("CONTROL", "15%", "10 KB", "Control and coordination traffic"),
        ("TELEMETRY", "15%", "500 KB", "Larger monitoring records"),
        ("STORAGE", "5%", "20 MB", "Bulk storage transfer"),
        ("EMERGENCY", "5%", "2 KB", "Small urgent traffic"),
    ], [1700, 1200, 1700, 4760], "Table 5. Configured traffic mixture")

    doc.add_heading("7. Five-stage channel pipeline", level=1)
    numbers(doc, [
        "Degradation multiplier: apply global D through each link's configured sensitivity to rate, latency, loss, and SNR.",
        "Gaussian noise: add seeded bounded random variation to the degraded quantities.",
        "Failure events: force fibre down when severed, apply optical/failure effects, and apply acoustic degradation or fixed jamming intensity.",
        "Queue-state integration: attach current queue bytes and queue depth maintained by the network.",
        "LinkState construction: return one immutable controller-visible record per link.",
    ])
    para(doc, "The order matters. Environmental degradation establishes the underlying physical condition; noise adds stochastic variation; scenario events then impose failures; only afterward is the live queue state added. Controllers therefore observe the same state that the simulator will enforce for that step.")
    callout(doc, "Methodology boundary", "Gaussian-noise standard deviations and some sensitivity constants are configuration assumptions because the methodology describes the structure but does not numerically define every value. They must remain traceable and should not be silently retuned after test data is opened.")

    doc.add_heading("8. Scenario registry", level=1)
    table(doc, ["Scenario", "D", "Failure behavior", "Use"], [
        ("normal", "0.0", "No forced failure", "Training"),
        ("cable_severed", "0.3", "Fibre unavailable", "Training"),
        ("acoustic_degraded", "0.6", "Acoustic SNR reduced by 70%", "Training"),
        ("acoustic_jamming", "0.2", "Fixed 40 dB acoustic jamming", "Held out"),
        ("compound_failure", "0.4", "Fibre cut plus 50% acoustic SNR reduction", "Held out"),
    ], [2200, 900, 3900, 2360], "Table 6. Five configuration-driven presets")
    para(doc, "ScenarioRegistry validates that D and acoustic-specific degradation fractions stay in [0,1], preserves configuration order, exposes training and held-out names, and rejects unknown scenarios. The fixed 40 dB jamming value avoids a YAML-key ambiguity that previously made the condition inconsistent.")

    doc.add_heading("9. Queueing and byte-budget service", level=1)
    doc.add_heading("9.1 Global score convention", level=2)
    para(doc, "The project now uses one convention everywhere: higher score means better. GP link selection chooses the highest-scoring link; network queues serve the highest-scoring block first; StaticPriorityHeuristic returns CRITICAL=8, HIGH=4, MEDIUM=2, and LOW=1. A stable sequence number resolves equal scores reproducibly.")
    doc.add_heading("9.2 Byte budget", level=2)
    code(doc, "bytes_available_this_step = effective_rate_bps / 8 * timestep_s\n\nwhile bytes_available_this_step > 0 and the link has work:\n    serialize min(bytes_remaining, bytes_available_this_step)\n    if block completes, promote the next highest-score block\n    otherwise carry remaining bytes into the next step")
    para(doc, "This loop allows a fast link to complete several small blocks in one step while a slow link may need many steps for one block. A one-packet-per-step model would erase the 4,000-fold nominal rate difference between fibre and acoustic.")
    doc.add_heading("9.3 Overflow and HOLD", level=2)
    para(doc, "A routed block that exceeds the selected link's queue-byte capacity is immediately classified as overflow. A controller HOLD decision returns None and leaves the block in the backlog for later reconsideration. Both states remain explicit so a block cannot vanish between generation and accounting.")

    doc.add_heading("10. Exact timing and in-transit state", level=1)
    para(doc, "Serialization can finish between timestep boundaries. If a block completes while unused budget remains, Network reconstructs its sub-step completion time from the leftover bytes. It then adds propagation plus modem delay to obtain an exact delivery time.")
    code(doc, "completion_time = (step_start + dt) - budget_left / (rate_bps / 8)\ndelivery_time = completion_time + link_latency_ms / 1000")
    para(doc, "The block moves into _in_transit after serialization and is not reported delivered until delivery_time is reached. At arrival, it becomes expired if delivery_time exceeds its deadline, dropped if the channel-loss draw was true, or delivered otherwise. In-transit blocks are included in the final residual.")
    callout(doc, "Why this correction matters", "Counting a block as delivered at serialization completion makes slow propagation links unrealistically attractive and understates penalised latency. Tracking in transit preserves both physics and the accounting identity.")

    doc.add_heading("11. Lifecycle and accounting", level=1)
    table(doc, ["Outcome", "When assigned", "Included in identity"], [
        ("Delivered", "Arrival succeeds before deadline", "Yes"),
        ("Dropped - channel", "Loss outcome resolves at physical arrival", "Yes"),
        ("Dropped - overflow", "Queue byte capacity rejects admission", "Yes"),
        ("Expired", "Deadline passes in backlog, queue, serialization, or transit", "Yes"),
        ("Residual", "Still present at episode end", "Yes"),
    ], [2200, 4300, 2860], "Table 7. Mutually exclusive accounting categories")
    code(doc, "generated == delivered + dropped_channel + dropped_overflow + expired + residual_at_end")
    para(doc, "Residual is not an error. It is the required terminal category for blocks still in the HOLD backlog, waiting queue, active serializer, or propagation/modem transit when the episode ends. The identity must close exactly, not approximately.")

    doc.add_heading("12. Methodology-alignment matrix", level=1)
    table(doc, ["Requirement", "Implementation evidence", "Assessment"], [
        ("Five-stage channel pipeline", "ChannelManager.update and _compute_link", "Aligned"),
        ("Three heterogeneous links", "YAML link definitions and ChannelManager", "Aligned"),
        ("Score-ordered service", "Descending _QueueEntry comparison", "Aligned"),
        ("Byte-budget loop", "rate_bps / 8 x dt with repeated promotion", "Aligned"),
        ("Physical latency", "Exact completion plus _in_transit arrival", "Aligned after correction"),
        ("Five traffic classes", "Configured weighted type selection", "Aligned"),
        ("Poisson/lognormal/truncated normal", "TrafficGenerator sampling", "Aligned"),
        ("Five presets", "Validated ScenarioRegistry", "Aligned"),
        ("Exact accounting", "Residual plus assertion/tests", "Aligned"),
        ("Exact G1 thresholds", "Current quick gate is relaxed and uses 3 seeds", "Not yet evidenced"),
    ], [2700, 4520, 2140], "Table 8. Simulator requirements mapped to the current repository")

    doc.add_heading("13. Fresh test evidence", level=1)
    para(doc, "A focused Student A test run was executed while preparing this report. It used an isolated pytest temporary directory and disabled pytest's cache provider so no project result files were modified.")
    code(doc, ".venv\\Scripts\\python.exe -m pytest\n  tests\\test_contract_smoke.py\n  tests\\test_full_smoke.py\n  tests\\test_comprehensive_smoke.py\n  tests\\test_integration_smoke.py\n  tests\\test_methodology_corrections.py\n  -q --basetemp=tmp\\pytest-student-a-report -p no:cacheprovider\n\n48 passed in 52.18s")
    table(doc, ["Coverage area", "What the focused run checks"], [
        ("Contracts", "Block, LinkState, HOLD sentinel, validation, priority ordering"),
        ("Configuration", "YAML sections, arrival rate, scenarios, fixed jamming"),
        ("Traffic", "Positive generation and reproducible construction"),
        ("Channel", "All link states, reset, degradation and failure effects"),
        ("Network", "Routing, score queues, tie stability, promotion, byte budget"),
        ("Timing", "Propagation/modem delay and in-transit deadline expiry"),
        ("Outcomes", "Channel loss, overflow, queued expiry, residual"),
        ("Integration", "Short episodes and every scenario without exceptions"),
    ], [2500, 6860], "Table 9. Scope of current simulator evidence")
    callout(doc, "Interpretation", "Passing mechanics tests does not substitute for the supervisor's exact 20-seed performance gate. Unit/integration correctness and experimental calibration are separate claims.")

    doc.add_heading("14. Work still left", level=1)
    bullets(doc, [
        "Run and save the exact G1 evidence on all 20 locked test seeds: heuristic weighted PDR 0.85-0.98 in normal and 0.25-0.60 in cable_severed; random materially worse in every scenario; accounting exact across 100 random episodes.",
        "Preserve a machine-readable calibration log demonstrating why arrival_rate_per_s was changed to and locked at 125/s. If G1 fails, change only that parameter and then re-lock.",
        "Resolve the protocol conflict between using test seeds for the G1 calibration gate and the standing instruction not to inspect final test results early.",
        "Obtain supervisor definitions for diagnostic JFI, overflow rate, HOLD rate, throughput, and mean queue bytes. JFI must remain diagnostic and never become an optimization objective.",
        "Record the relevant configuration commit/hash and avoid changing frozen interfaces or calibrated values without written approval.",
        "Report any Python 3.14 dependency installation failure instead of silently changing packages or methodology.",
    ])

    doc.add_heading("15. Risks and controls", level=1)
    table(doc, ["Risk", "Why it matters", "Control"], [
        ("Test-seed leakage", "Can bias calibration and invalidate final comparison", "Use supervisor-approved gate protocol and immutable seed files"),
        ("Silent retuning", "Produces results chosen after observing outcomes", "Change only arrival_rate_per_s when authorized; log every revision"),
        ("Score-direction mismatch", "Artificially disadvantages one controller", "Keep higher-is-better tests across controller and network"),
        ("Premature delivery", "Inflates PDR and lowers latency", "Use exact _in_transit timing tests"),
        ("Lost blocks", "Invalidates every metric", "Assert the accounting identity each episode"),
        ("Undefined diagnostics", "Makes plots incomparable or misleading", "Approve denominators before implementation/reporting"),
    ], [2100, 3600, 3660], "Table 10. Main simulator risks and safeguards")

    doc.add_heading("16. Questions Student A should ask the supervisor", level=1)
    numbers(doc, [
        "May the 20 locked test seeds be used for G1 calibration despite the instruction not to inspect final test results before Day 13?",
        "Is the current 125 arrivals/s calibration accepted, and which saved log should be treated as its authoritative evidence?",
        "Should HOLD rate mean the proportion of routing decisions returning HOLD, unique blocks ever held, or time spent in the backlog?",
        "Should overflow rate use generated blocks, attempted admissions, or all dropped blocks as its denominator?",
        "Should throughput count delivered payload bytes per simulated second, and should it be reported per link and overall?",
        "Is mean queue bytes time-averaged per link, summed across links, or averaged across link-time samples?",
        "Is Jain's fairness computed across priority classes, traffic types, or links? Confirmation is needed even though it is diagnostic only.",
        "When a lost block would also arrive after its deadline, should expiry or channel loss take precedence in the reported category?",
        "Are the configured Gaussian noise scales and degradation sensitivities now frozen assumptions?",
        "Which exact commit hash should be cited for config/default.yaml and the simulator gate?",
    ])

    doc.add_heading("17. Supervisor question bank with model answers", level=1)
    doc.add_heading("17.1 Core questions and concise model answers", level=2)
    questions = [
        ("Q1. What is Student A's central responsibility?", "To build the physical and discrete-event simulator that turns traffic, scenario, controller decisions, link rates, queues, failures, and deadlines into traceable per-block outcomes."),
        ("Q2. What are the five channel stages?", "Degradation multiplier, Gaussian noise, failure events, queue-state integration, and LinkState construction, in that order."),
        ("Q3. Why must queue state be added after physical effects?", "Queue bytes and depth are live network state, whereas degradation, noise, and failures determine the physical link state. LinkState must combine the final physical values with the current queue snapshot."),
        ("Q4. What does D represent?", "D is the global scenario degradation knob in [0,1]. Each link applies D through its own sensitivity coefficients."),
        ("Q5. Why is Gaussian noise seeded?", "It gives realistic stochastic variation while preserving reproducibility for paired experiments and debugging."),
        ("Q6. What happens when fibre is severed?", "The fibre LinkState is unavailable and its effective rate is zero; traffic must use optical, acoustic, or HOLD."),
        ("Q7. What is the surviving nominal capacity after a fibre cut?", "100.05 Mbps: 100 Mbps optical plus 0.05 Mbps acoustic."),
        ("Q8. What is total nominal capacity normally?", "300.05 Mbps: 200 fibre + 100 optical + 0.05 acoustic."),
        ("Q9. What is the mean block size?", "1,106,600 bytes using the configured five-type probability-weighted representative sizes."),
        ("Q10. What is offered load at 20 arrivals/s?", "177.056 Mbps, computed as 20 x 1,106,600 x 8."),
        ("Q11. What is offered load at the current 125 arrivals/s?", "1,106.6 Mbps, computed as 125 x 1,106,600 x 8."),
        ("Q12. Why is offered load above nominal capacity?", "The calibration intentionally creates contention so policies face meaningful scheduling trade-offs. The exact load must still satisfy the supervisor's baseline gate."),
        ("Q13. Why use Poisson arrivals?", "Poisson arrivals model independent events with a stable mean rate; exponential inter-arrival times are simple, standard, and reproducible under a seed."),
        ("Q14. Why use lognormal sizes?", "Block sizes are positive and often right-skewed; a lognormal distribution represents many ordinary blocks plus occasional large ones."),
        ("Q15. Why use truncated-normal TTL?", "It concentrates deadlines around a configured mean while preventing impossible or non-positive TTL values through a lower bound."),
        ("Q16. Name the five traffic types.", "SENSOR, CONTROL, TELEMETRY, STORAGE, and EMERGENCY."),
        ("Q17. Why is STORAGE difficult on acoustic?", "A representative 20 MB block needs about 3,200 seconds to serialize at 50 kbps, far beyond the ordinary 30-second TTL scale."),
        ("Q18. Why is service based on bytes rather than packets?", "Links transmit bits at physical rates. Byte budgeting makes completion time proportional to size and makes fast and slow links genuinely different."),
        ("Q19. State the service budget formula.", "effective_rate_bps divided by 8, multiplied by timestep_s."),
        ("Q20. Can one link finish multiple blocks in one timestep?", "Yes. The loop repeatedly promotes and serializes blocks while budget remains."),
        ("Q21. What happens to an unfinished block?", "Its remaining serialization bytes stay active and continue in a later step."),
        ("Q22. What is the global queue-score convention?", "Higher score is better and is served earlier."),
        ("Q23. How are equal scores handled?", "A stable insertion sequence preserves deterministic ordering; controller link-choice ties also use a deterministic link identifier rule."),
        ("Q24. Why was score direction a critical defect?", "If the heuristic and GP used opposite ordering, one policy could be unfairly served in reverse priority, invalidating comparisons."),
        ("Q25. What is HOLD?", "A controller returns None, so the block remains in a backlog and can be reconsidered later instead of being forced onto a bad link."),
        ("Q26. What causes overflow?", "Admission would make the selected link's queued bytes exceed its configured queue-byte capacity."),
        ("Q27. What is serialization latency?", "size_bytes x 8 / effective_rate_bps, excluding propagation, modem delay, and queue waiting."),
        ("Q28. Why track sub-timestep completion?", "A block may finish before the step boundary; exact completion time is needed for correct latency, deadlines, and the next block's use of leftover budget."),
        ("Q29. What is _in_transit?", "It stores blocks that finished serialization but have not yet completed propagation and modem delay."),
        ("Q30. When is a block called delivered?", "Only when its exact physical arrival time is reached, it is not lost, and arrival is not after its deadline."),
        ("Q31. Can a block expire in transit?", "Yes. If exact delivery time is later than its absolute deadline, the outcome is expired under the implemented precedence."),
        ("Q32. Why not deliver at serialization completion?", "That omits propagation and modem delay, favoring high-latency links and artificially lowering measured latency."),
        ("Q33. State the accounting identity.", "generated = delivered + dropped_channel + dropped_overflow + expired + residual_at_end."),
        ("Q34. What belongs in residual?", "Blocks still in HOLD backlog, waiting queues, active serialization, or in-transit propagation at episode end."),
        ("Q35. Is residual a simulator failure?", "No. It is an explicit accounting category for unfinished work at the fixed episode horizon."),
        ("Q36. Why must accounting close exactly?", "Blocks are discrete objects. Any mismatch means a block was duplicated or lost, so every metric derived from the episode is unreliable."),
        ("Q37. What are the five scenarios?", "normal, cable_severed, acoustic_degraded, acoustic_jamming, and compound_failure."),
        ("Q38. Which scenarios are held out?", "acoustic_jamming and compound_failure; the GP should not see them during evolution."),
        ("Q39. What is special about acoustic_jamming?", "It uses a fixed 40 dB acoustic interference penalty for a reproducible held-out shock."),
        ("Q40. What does compound_failure combine?", "A fibre cut with acoustic degradation, leaving optical as the principal surviving high-rate path."),
        ("Q41. How does reset prevent cross-episode leakage?", "It clears time, queues, active serialization, transit, backlog, and channel queue counters before the next scenario/seed."),
        ("Q42. What did the fresh test run prove?", "Forty-eight focused tests passed, covering contracts, generation, scenarios, queues, service, timing, outcomes, accounting, and integration."),
        ("Q43. Does 48 passing tests prove the performance gate?", "No. It proves tested mechanics. G1 additionally requires exact performance ranges and random-baseline comparisons on the locked protocol."),
        ("Q44. What are the exact G1 weighted-PDR ranges?", "Heuristic 0.85-0.98 in normal and 0.25-0.60 in cable_severed, plus random materially worse in every scenario."),
        ("Q45. What is the 100-episode G1 requirement?", "The accounting identity must close exactly across 100 random episodes."),
        ("Q46. What may be changed if G1 fails?", "Only arrival_rate_per_s, followed by re-locking; nothing else may be tuned to force the gate."),
        ("Q47. Why is the seed protocol unresolved?", "The gate asks for the 20 test seeds, while a standing rule says not to inspect final test results early. The supervisor must define the allowed procedure."),
        ("Q48. Is Jain's fairness an objective?", "No. It is diagnostic only; the objectives are weighted PDR, penalised latency, and CRITICAL-class PDR."),
        ("Q49. Why do diagnostic denominators need approval?", "HOLD, overflow, throughput, queue occupancy, and fairness can be defined several defensible ways. A written definition prevents inconsistent reports."),
        ("Q50. What should happen if a Python 3.14 package fails?", "Report the package and error to the supervisor; do not silently substitute a dependency or change methodology."),
    ]
    for q, a in questions:
        qa(doc, q, a)

    doc.add_heading("18. Recommended completion sequence", level=1)
    numbers(doc, [
        "Obtain written decisions for test-seed access and diagnostic denominators.",
        "Confirm and record the frozen simulator/configuration commit hash.",
        "Run the exact G1 protocol and save raw per-seed logs without manually retyping results.",
        "If and only if G1 fails, adjust arrival_rate_per_s, commit the change, re-lock, and rerun the whole gate.",
        "Execute the 100-random-episode accounting check and archive its exact output.",
        "Hand the locked simulator and machine-readable gate artifacts to Students B and C for the corrected campaign and evaluation.",
    ])

    doc.add_heading("19. Final assessment", level=1)
    para(doc, "Student A's core simulator is implemented and currently passes the focused mechanical and integration test suite. The most important corrections—consistent score ordering, rate-based byte service, exact sub-step completion, propagation/modem transit, expiry in transit, and residual accounting—are present. These corrections align the simulator with the methodology's physical and accounting requirements and remove defects that could artificially inflate controller performance.")
    para(doc, "The remaining work should be treated as controlled experimental completion, not as casual code tuning. Exact G1 evidence, calibration provenance, and approved diagnostic definitions are required before the simulator can be called fully locked for final reported results.")
    callout(doc, "Study takeaway", "Student A should be able to explain the lifecycle of one block from Poisson arrival to its final accounting category, calculate service and offered load by hand, justify the five-stage channel order, and distinguish mechanics verification from performance calibration.")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUT)
    print(OUT)


if __name__ == "__main__":
    build()
