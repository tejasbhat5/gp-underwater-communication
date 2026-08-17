from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Inches, Pt

from build_student_c_report import (
    BLUE,
    DARK_BLUE,
    MUTED,
    NAVY,
    callout,
    code,
    configure,
    numbers,
    para,
    set_run,
    table,
    bullets,
)


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "STUDENT_B_COMPREHENSIVE_REPORT.docx"


def configure_b(doc: Document) -> None:
    """Compact-reference-guide preset with an editorial-cover opening."""
    configure(doc)
    normal = doc.styles["Normal"]
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.25
    for name, before, after in (
        ("Heading 1", 18, 10),
        ("Heading 2", 14, 7),
        ("Heading 3", 10, 5),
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
    header.text = "UDC-GP  |  Student B - GP Engine and Evolution"
    set_run(header.runs[0], size=9, bold=True, color=MUTED)
    doc.core_properties.title = "Student B Comprehensive Report"
    doc.core_properties.subject = "GP engine, evolution methodology, progress, open work, tests, and supervisor preparation"
    doc.core_properties.author = "UDC-GP Project Team"
    doc.core_properties.keywords = "Student B, Tejas, genetic programming, DEAP, NSGA-II, STGP"


def title_page(doc: Document) -> None:
    p = para(doc, "STUDENT B TECHNICAL STUDY REPORT", align=WD_ALIGN_PARAGRAPH.CENTER)
    p.paragraph_format.space_before = Pt(76)
    p.paragraph_format.space_after = Pt(16)
    set_run(p.runs[0], size=12, bold=True, color=BLUE)

    p = para(doc, "GP Engine and Evolution", align=WD_ALIGN_PARAGRAPH.CENTER)
    p.paragraph_format.space_after = Pt(8)
    set_run(p.runs[0], size=30, bold=True, color=NAVY)

    p = para(doc, "Implementation, methodology alignment, verification, open work, and supervisor preparation", align=WD_ALIGN_PARAGRAPH.CENTER)
    p.paragraph_format.space_after = Pt(32)
    set_run(p.runs[0], size=13.5, color=DARK_BLUE)

    table(doc, ["Student", "Primary ownership", "Fresh verification"], [
        ("Tejas (Student B)", "Strongly typed GP, interpreter, controller, DEAP toolbox, and evolution", "84 passed; 2 expected failures"),
    ], [2050, 4810, 2500])

    p = para(doc, "Prepared from the corrected methodology, supervisor allocation, current source code, commit history, and focused test execution.", align=WD_ALIGN_PARAGRAPH.CENTER)
    p.paragraph_format.space_before = Pt(24)
    set_run(p.runs[0], size=10, italic=True, color=MUTED)
    callout(doc, "Revision snapshot", "Repository revision 63bcee0. This report distinguishes implemented behavior, test evidence, methodological clarifications, and work that still requires completion or approval.")
    doc.add_page_break()


def qa(doc: Document, question: str, answer: str) -> None:
    doc.add_heading(question, level=3)
    para(doc, answer)


def build() -> None:
    doc = Document()
    configure_b(doc)
    title_page(doc)

    doc.add_heading("1. Executive summary", level=1)
    para(doc, "Student B is responsible for converting live block and link state into interpretable Genetic Programming policies and evolving those policies under three methodology objectives. The current repository contains a strongly typed primitive set, a DEAP-based interpreter, a GPController with HOLD support, deterministic score-based link choice, score reuse for queue priority, a custom typed tree generator, an NSGA-II toolbox, DCD parent selection, bounded crossover and mutation, run-specific training seeds, multi-scenario fitness evaluation, Pareto-front export, and parallel campaign scaffolding.")
    para(doc, "The implementation is broadly test-clean. The focused Student B run completed with 84 passing tests and two declared expected failures. The expected failures expose a real DEAP boundary: typed generation prevents invalid children, but manually assembling a malformed PrimitiveTree can bypass runtime type rejection. This distinction is documented in the testing and supervisor-question sections.")
    callout(doc, "Overall status", "The GP core and integration path are operational. Methodology-sensitive items still requiring action include the exact DCD/parsimony composition, an exact G2 interpretation against the real expert heuristic, representative convergence logging, G3 diagnostics, and execution of the corrected 20-run campaign.")

    doc.add_heading("2. What Student B was expected to do", level=1)
    doc.add_heading("2.1 Original allocation", level=2)
    bullets(doc, [
        "Implement the complete strongly typed GP primitive set from Methodology Section 6.1.",
        "Implement the tree interpreter and GPController.decide().",
        "Support HOLD by returning None when no link should be selected.",
        "Use the same GP score for link selection and score-keyed queue ordering.",
        "Configure DEAP with NSGA-II survival, selTournamentDCD mating, double-tournament parsimony pressure, crossover, mutation, and static tree-depth limits.",
        "Develop against fake LinkState inputs so GP work could proceed independently of the simulator.",
        "Evaluate every individual on three fixed seeds multiplied by three training scenarios.",
        "Run twenty independent evolutionary repetitions with distinct run RNG seeds.",
        "Pass the Day 8 / G2 pipeline-correctness gate using a hand-written GP tree representing the heuristic.",
        "Explain every numeric and Boolean feature and why if_then_else requires a Boolean condition.",
    ])

    doc.add_heading("2.2 Expected deliverables", level=2)
    table(doc, ["Deliverable", "Expected output", "Current implementation"], [
        ("gp.py", "Features, primitives, interpreter, controller, toolbox", "Implemented and unit tested"),
        ("evolve.py", "Three-objective NSGA-II evolution", "Implemented with campaign scaffolding"),
        ("Typed policies", "Readable tree expressions", "Serialized as reconstructable strings"),
        ("Per-run records", "Run seeds, training seeds, history, Pareto front", "Returned as JSON-ready dictionaries"),
        ("Correctness gate", "Hand-written tree within declared tolerance", "Score-level proxy test passes; exact gate interpretation needs closure"),
        ("Campaign", "Twenty independent corrected runs", "Runner exists; corrected campaign execution remains"),
    ], [1900, 3620, 3840], "Table 1. Student B assignment and implementation state")

    doc.add_heading("3. GP policy architecture", level=1)
    doc.add_heading("3.1 Per-link scoring representation", level=2)
    para(doc, "A GP tree does not directly output a link name. Instead, it is evaluated once for each available link using the same context structure. The output is a scalar score. GPController selects the link with the largest score, while the network also serves higher-scored blocks first within that link's queue.")
    code(doc, "for each available link L:\n    score[L] = GP_tree(Ctx(block, state[L], time))\n\nbest_link = argmax(score)\nif best_score < defer_threshold: HOLD\nelse: route to best_link")
    bullets(doc, [
        "Link-agnostic: the tree can score any number of links without changing its structure.",
        "Interpretable: each decision is a symbolic expression over normalized features.",
        "Consistent: higher score means both preferred link and earlier service.",
        "Deterministic ties: alphabetically smallest link identifier wins equal-score ties.",
    ])

    doc.add_heading("3.2 Context object", level=2)
    para(doc, "Ctx is an immutable dataclass containing the Block, one candidate LinkState, and current simulation time. Every feature function receives this same object. This avoids giving the GP tree a long positional argument list and provides a uniform interface for all link/block features.")

    doc.add_heading("4. Strongly typed primitive set", level=1)
    doc.add_heading("4.1 Numeric feature primitives", level=2)
    table(doc, ["Feature", "Definition", "Plain-English meaning"], [
        ("rate_norm", "rate_bps / 200,000,000", "How fast the candidate link currently is"),
        ("latency_norm", "latency_ms / 200", "Fixed propagation/modem delay relative to acoustic scale"),
        ("loss_rate", "effective loss probability", "Chance that transmission is lost"),
        ("snr_norm", "snr_db / 40", "Current signal quality"),
        ("queue_bytes_norm", "queue_bytes / 10,000,000", "How full the candidate link queue is"),
        ("block_size_norm", "size_bytes / 20,000,000", "How large the block is relative to STORAGE"),
        ("priority_norm", "(3-priority)/3", "Importance, with CRITICAL=1 and LOW=0"),
        ("ttl_frac", "remaining TTL / original TTL", "Fraction of deadline time still available"),
        ("service_time_norm", "serialization time / remaining TTL", "Whether the link can finish the block before expiry"),
        ("rc", "uniform random constant in [-1,1]", "Evolvable numeric threshold or coefficient"),
    ], [2000, 3100, 4260], "Table 2. Numeric inputs available to GP")
    para(doc, "The corrected methodology PDF lists nine numeric feature functions plus ephemeral constants. An older supervisor message refers to twelve float terminals. The current implementation follows the corrected PDF and requires explicit confirmation that this is the authoritative count.")

    doc.add_heading("4.2 Boolean feature primitives", level=2)
    table(doc, ["Feature", "Definition", "Meaning"], [
        ("is_available", "link is operational", "The link can currently carry traffic"),
        ("is_congested", "queue > 70% of 10 MB", "The candidate link is near capacity"),
        ("is_critical", "priority == CRITICAL", "The block is in the highest-priority class"),
        ("will_expire", "service time > remaining TTL", "The block cannot serialize before its deadline"),
    ], [2200, 3100, 4060], "Table 3. Boolean conditions available to GP")

    doc.add_heading("4.3 Operator primitives", level=2)
    table(doc, ["Category", "Operators", "Typed signature"], [
        ("Arithmetic", "add, sub, mul, protected_div, max, min", "Float x Float -> Float"),
        ("Logic", "and_, or_", "Bool x Bool -> Bool"),
        ("Logic", "not_", "Bool -> Bool"),
        ("Comparison", "gt, lt", "Float x Float -> Bool"),
        ("Branching", "if_then_else", "Bool x Float x Float -> Float"),
    ], [1800, 3900, 3660], "Table 4. Typed operator set")

    doc.add_heading("4.4 Why normalization matters", level=2)
    para(doc, "Raw values range from small loss probabilities to tens of millions of bytes and hundreds of millions of bits per second. Normalization keeps feature magnitudes broadly comparable, reduces accidental domination by units, and makes evolved constants useful across different physical quantities. service_time_norm is especially important because it encodes the central physical insight: a large block may be impossible to finish on acoustic before its TTL expires.")

    doc.add_heading("4.5 Why if_then_else uses a Boolean condition", level=2)
    para(doc, "The primitive is registered with signature [Bool, Float, Float] -> Float. During typed generation and typed variation, DEAP can only choose a subtree returning Bool for the first child. Numeric feature subtrees return the separate marker type Float, so they are not eligible in that position.")
    callout(doc, "Important technical nuance", "The word 'never' applies to trees produced through the typed generator and typed genetic operators. A developer can manually assemble a malformed raw PrimitiveTree, and gp.compile() may evaluate it because Python accepts numeric truthiness. Saved or externally supplied trees should therefore come from trusted typed evolution or receive an explicit structural type-validation pass.")

    doc.add_heading("5. Tree generation and interpreter", level=1)
    doc.add_heading("5.1 Custom typed generator", level=2)
    para(doc, "DEAP's standard grow/full routines can fail when a required type has terminals but no primitives returning that type. Ctx is exactly such a leaf type: it is the tree input, but there is no operation that constructs a new Ctx. gen_grow_typed forces Ctx positions to terminate at ctx and prefers unary Ctx-to-feature primitives when depth is exhausted. This produces bounded, compilable trees without abandoning strong typing.")

    doc.add_heading("5.2 Interpreter", level=2)
    para(doc, "Interpreter.evaluate() compiles the current PrimitiveTree using deap.gp.compile() and immediately evaluates the resulting callable on one Ctx. The implementation intentionally avoids caching by object identity because DEAP mutation edits a tree in place; an id-based cache could return a stale function for a mutated policy.")

    doc.add_heading("5.3 Protected operations", level=2)
    para(doc, "protected_div returns 1.0 when the denominator magnitude is at most 1e-10. This prevents random trees from crashing an entire evolutionary run because of division by zero. TTL and rate calculations similarly use small positive lower bounds so invalid physics inputs do not produce runtime exceptions.")

    doc.add_heading("6. GPController behavior", level=1)
    table(doc, ["Behavior", "Implementation"], [
        ("Availability filtering", "Unavailable links are not scored or selected"),
        ("Link choice", "Maximum GP score wins"),
        ("HOLD - no links", "Returns None when no candidate is available"),
        ("HOLD - low score", "Returns None when best score is below defer_threshold"),
        ("Tie handling", "Alphabetically smallest link_id is selected"),
        ("Queue priority", "score() reevaluates the same tree for the chosen link"),
        ("Global convention", "Higher score means better and earlier service"),
    ], [2600, 6760], "Table 5. Controller decision contract")

    doc.add_heading("7. DEAP toolbox and evolution", level=1)
    doc.add_heading("7.1 Multi-objective fitness", level=2)
    para(doc, "FitnessMulti uses weights (1.0, -1.0, 1.0): maximize weighted PDR, minimize penalised latency, and maximize CRITICAL-class PDR. The objectives are not collapsed into a weighted sum. NSGA-II keeps non-dominated trade-offs using Pareto rank and crowding distance.")

    doc.add_heading("7.2 Evolution configuration", level=2)
    table(doc, ["Parameter", "Value", "Purpose"], [
        ("Population", "48", "Required to be divisible by four for DCD"),
        ("Generations", "40", "Evolution horizon"),
        ("Fitness seeds", "3", "Fixed within a run"),
        ("Training scenarios", "3", "normal, cable_severed, acoustic_degraded"),
        ("Episodes/fitness", "9", "3 seeds x 3 scenarios"),
        ("Crossover probability", "0.7", "One-point subtree exchange"),
        ("Mutation probability", "0.2", "Uniform typed subtree replacement"),
        ("Tree depth", "6 (+ Ctx leaf allowance)", "Controls bloat"),
        ("Survival", "selNSGA2", "Elitist multi-objective environmental selection"),
        ("Mating", "selTournamentDCD", "Dominance/crowding parent selection"),
        ("Independent runs", "20", "Estimate evolutionary variability"),
        ("Run RNG", "1000 + run_index", "Distinct, reproducible runs"),
    ], [2400, 2200, 4760], "Table 6. Methodology evolution settings")

    doc.add_heading("7.3 Training seed allocation", level=2)
    para(doc, "training_seeds_for_run() allocates deterministic, disjoint triples from the allowed 1-500 pool. Run 0 receives [1,2,3], run 1 receives [4,5,6], and run 19 receives [58,59,60]. The same triple is reused for all individuals within a run, ensuring fair fitness comparison, while different runs use different triples.")

    doc.add_heading("7.4 Evolution loop", level=2)
    numbers(doc, [
        "Seed Python's RNG with 1000 + run_index.",
        "Generate 48 typed individuals and evaluate each on nine episodes.",
        "Apply NSGA-II once to assign crowding distance.",
        "Select parents with selTournamentDCD and clone them.",
        "Apply one-point crossover with probability 0.7 and uniform typed mutation with probability 0.2.",
        "Evaluate only offspring whose fitness became invalid.",
        "Combine parent and offspring populations and retain 48 individuals using NSGA-II.",
        "Record generation metrics and serialize the final first Pareto front.",
        "Repeat independently and optionally distribute runs through ProcessPoolExecutor.",
    ])

    doc.add_heading("7.5 Exported run structure", level=2)
    code(doc, "{\n  run_index,\n  run_seed,\n  training_seeds,\n  history: [{generation, best_weighted_pdr, best_latency_ms, best_critical_pdr}],\n  pareto_front: [{str, nodes, height, fitness}]\n}")
    para(doc, "Tree strings can be reconstructed later by Student C's validation and evaluation pipeline. Node count and height provide direct interpretability measurements.")

    doc.add_heading("8. Methodology alignment review", level=1)
    table(doc, ["Requirement", "State", "Evidence / interpretation"], [
        ("Typed primitive set", "Implemented", "gp.py registers numeric, Boolean, operator, and constant nodes"),
        ("Interpreter", "Implemented", "gp.compile plus per-context evaluation"),
        ("HOLD", "Implemented", "No-link and threshold paths return None"),
        ("Higher-score link choice", "Implemented", "argmax with deterministic ties"),
        ("Score-keyed service", "Implemented", "score() matches controller tree direction"),
        ("NSGA-II survival", "Implemented", "selNSGA2 on parent+offspring population"),
        ("DCD mating", "Implemented", "selTournamentDCD after crowding assignment"),
        ("Depth limit", "Implemented", "staticLimit on crossover and mutation"),
        ("Training seeds 1-500", "Implemented", "Run-specific deterministic triples"),
        ("Nine episodes/fitness", "Implemented", "3 seeds x 3 training scenarios"),
        ("Twenty-run runner", "Implemented", "Parallel campaign function present"),
        ("Double-tournament parsimony", "Registered only", "Composition with DCD awaits approved design"),
        ("Exact G2 against real heuristic", "Partially evidenced", "Proxy score equivalence passes; exact interpretation requires closure"),
        ("G3 diagnostics", "To implement", "Hypervolume plateau and duplicate-policy measurement"),
        ("Corrected full campaign", "To execute", "Must follow methodology approvals and smoke validation"),
    ], [2550, 1750, 5060], "Table 7. Current methodology compliance matrix")

    doc.add_heading("9. Verification and test evidence", level=1)
    doc.add_heading("9.1 Fresh focused test command", level=2)
    code(doc, ".venv\\Scripts\\python.exe -m pytest tests\\test_gp.py tests\\test_gp_integration.py tests\\test_gp_interpreter.py tests\\test_methodology_corrections.py::test_training_seed_pool_is_locked_and_run_specific -q --basetemp=tmp\\pytest-student-b-report -p no:cacheprovider")
    code(doc, "..........................................xx............................ [ 83%]\n..............                                                           [100%]\n84 passed, 2 xfailed in 13.26s")

    doc.add_heading("9.2 What the 84 passing tests cover", level=2)
    bullets(doc, [
        "Separation of Float and Bool marker types.",
        "Every normalized numeric feature and Boolean predicate.",
        "protected_div and if_then_else behavior.",
        "Primitive-set registration and mapping names.",
        "Compilation and evaluation of 100 random typed trees.",
        "Interpreter determinism without stale caching.",
        "Hand-written score tree equivalence to its reference formula within 5%.",
        "GPController link selection, HOLD, unavailable-link filtering, threshold behavior, tie-breaking, and score consistency.",
        "Toolbox population creation, crossover, mutation, static depth limiting, NSGA-II selection, and DCD parent selection.",
        "Integration with real simulator LinkState objects and all three training scenarios.",
        "Routing-level and episode-level G2-style checks.",
        "Training seed range, separation, and error handling.",
    ])

    doc.add_heading("9.3 Why two tests are expected failures", level=2)
    para(doc, "The expected-failure tests manually construct two malformed trees: one gives if_then_else a Float condition, and one gives add a Bool argument. They expect compilation to reject the tree. DEAP's gp.compile() generates a Python expression and evaluates it; Python permits numeric truthiness and booleans in arithmetic. Consequently, runtime compilation alone does not enforce the declared marker types for manually assembled raw node lists.")
    callout(doc, "Interpretation", "This does not mean evolved trees are untyped. The custom typed generator and typed variation operators choose children according to each primitive signature. The xfails document the boundary between the safe evolutionary construction path and unsafe manual raw-tree construction.")

    doc.add_heading("9.4 G2 evidence: what currently passes", level=2)
    bullets(doc, [
        "A hand-written symbolic score tree exactly reproduces a hand-written reference score formula within the 5% assertion across fiber, optical, and acoustic contexts.",
        "A simpler add(snr_norm, priority_norm) tree follows expected link ordering under availability changes.",
        "An episode test compares weighted PDR against StaticPriorityHeuristic on one normal-scenario seed with a 0.15 absolute tolerance.",
    ])
    para(doc, "The methodology wording asks for a tree encoding the heuristic's logic to score within 5% of the heuristic itself. The present score-level reference is a continuous proxy formula rather than the complete rule-based StaticPriorityHeuristic, while the real-heuristic episode comparison uses a wider 0.15 tolerance. This should be resolved explicitly before claiming the exact G2 gate is fully closed.")

    doc.add_heading("10. Work still left", level=1)
    doc.add_heading("10.1 Supervisor approvals and methodology clarifications", level=2)
    numbers(doc, [
        "Approve how selTournamentDCD and selDoubleTournament parsimony are composed. The current toolbox registers both but actively uses DCD only.",
        "Confirm that the corrected PDF's nine numeric features plus ephemeral constants supersede the older instruction requesting twelve float terminals.",
        "Define the exact G2 comparison: score equality to a rule-tree representation, action agreement, episode metric agreement, or a combination; also confirm the 5% denominator and seed/scenario coverage.",
        "Approve the per-generation representative used for convergence logging. Independent maxima/minima may describe different individuals and should not be presented as one policy.",
        "Confirm whether defer_threshold remains fixed at 0.0, is configured, or becomes part of the evolved representation.",
        "Confirm whether the depth limit of six excludes the mandatory ctx leaf or whether max_depth+1 is the approved implementation interpretation.",
    ])

    doc.add_heading("10.2 Engineering work", level=2)
    numbers(doc, [
        "Implement the approved DCD/parsimony composition and add a direct test showing both dominance/crowding selection and size pressure are active.",
        "Add an explicit structural type validator for deserialized or manually supplied trees, or clearly restrict input to trusted typed-evolution output.",
        "Replace per-generation independent objective extrema with one approved, real representative individual and save its tree, fitness, node count, and height.",
        "Implement hypervolume tracking and the G3 plateau rule for at least 15 of 20 runs.",
        "Define and calculate duplicate-policy rate below 20%, specifying whether duplicates are syntactic, canonicalized, or behavioral.",
        "Add direct automated coverage for evaluate_individual(), a one-generation run_one_evolution() smoke run, campaign serialization, and multiprocessing error propagation.",
        "Correct outdated docstrings and test names that still describe mating_select as double tournament even though it currently calls DCD.",
        "Separate the full training command from final-test execution so completing a campaign cannot accidentally open protected test results without authorization.",
    ])

    doc.add_heading("10.3 Experimental work", level=2)
    numbers(doc, [
        "Run a small corrected smoke campaign using training seeds only and inspect Pareto fronts, accounting, depth limits, and saved metadata.",
        "Launch the corrected 20-run campaign after approvals, producing approximately 20 x 40 x 48 x 9 = 345,600 episode evaluations before initialization/re-evaluation overhead.",
        "Evaluate G3 using saved hypervolume and duplicate-policy diagnostics.",
        "Provide the twenty run-specific Pareto fronts to the validation selector without reading final test outcomes.",
        "After authorized selection and evaluation, translate the twenty selected trees into plain English and report tree-depth and node-count distributions.",
    ])

    doc.add_heading("11. Key risks and controls", level=1)
    table(doc, ["Risk", "Why it matters", "Control"], [
        ("Unapproved parsimony composition", "Changes selection pressure and final policy distribution", "Obtain approval; log operator configuration"),
        ("Frankenstein convergence record", "Combines extrema from different policies", "Log one real representative per generation"),
        ("Manual malformed tree", "Can bypass runtime type assumptions", "Trusted sources or structural validator"),
        ("Premature test access", "Invalidates held-out evaluation", "Separate training and authorized final-test commands"),
        ("No hypervolume history", "Cannot demonstrate G3 convergence", "Save hypervolume every generation"),
        ("Undefined duplicate metric", "G3 result becomes irreproducible", "Freeze canonical duplicate definition"),
        ("Configuration drift", "Campaign no longer matches methodology", "Save config, commit hash, seeds, and operator settings with every run"),
        ("Parallel worker failure", "Partial campaign may look complete", "Fail loudly; validate exactly 20 completed run records"),
    ], [2300, 3500, 3560], "Table 8. Student B risk register")

    doc.add_heading("12. Questions Student B should ask the supervisor", level=1)
    bullets(doc, [
        "Which exact algorithm should combine DCD mating and double-tournament parsimony without replacing either requirement?",
        "Does the corrected PDF's nine numeric features plus ephemeral constant satisfy the terminal requirement, or are three numeric terminals missing?",
        "What exactly must be within 5% for G2: link scores, action agreement, weighted PDR, or all three?",
        "Must the G2 tree encode every branch of StaticPriorityHeuristic, including congestion and fallback, or only its score function?",
        "Which single individual should represent each generation in convergence logs: validation ideal point, hypervolume contributor, knee point, or another rule?",
        "What hypervolume reference point and plateau window/tolerance define G3?",
        "Should duplicates mean identical tree strings, canonical algebraic equivalence, or identical behavior on a probe set?",
        "Is defer_threshold fixed at zero, configured globally, or included in evolution?",
        "Does max_tree_depth=6 count the terminal ctx leaf?",
        "May the campaign launcher perform final evaluation automatically, or must training and final testing be separate supervisor-authorized commands?",
    ])

    doc.add_heading("13. Comprehensive supervisor question bank", level=1)
    doc.add_heading("13.1 Project and GP fundamentals", level=2)
    qa(doc, "Q1. What exactly does the evolved GP policy output?", "It outputs a numeric score for one block-link-time context. The controller evaluates the same tree on every available link and selects the maximum score.")
    qa(doc, "Q2. Why use a scoring function instead of returning fiber/optical/acoustic directly?", "A scoring policy is link-agnostic, works when links are added or removed, exposes relative preference, and naturally supplies the queue service priority required by the methodology.")
    qa(doc, "Q3. Why use GP instead of a neural network or reinforcement-learning policy?", "GP produces symbolic trees that can be inspected, translated into rules, measured for size/depth, and audited after failures. The project prioritizes interpretability and justification, not only predictive performance.")
    qa(doc, "Q4. What makes a GP tree interpretable?", "Its nodes are named domain features and simple operators. A tree can be printed as a symbolic expression, and its depth and node count can be reported quantitatively.")
    qa(doc, "Q5. What is a Pareto front?", "It is the set of non-dominated policies for which no other policy is at least as good on all objectives and strictly better on one. It exposes delivery-latency-criticality trade-offs without an arbitrary weighted sum.")

    doc.add_heading("13.2 Features and physical meaning", level=2)
    qa(doc, "Q6. Which feature is the most important methodological addition?", "service_time_norm, supported by will_expire. They reveal when block serialization time consumes more than the remaining TTL, especially for large blocks on acoustic.")
    qa(doc, "Q7. Why is acoustic unsuitable for a 20 MB STORAGE block?", "At 50 kbps, serialization takes roughly 3,200 seconds, far beyond a typical 30-second TTL. A controller should avoid committing that block to acoustic when more valuable feasible traffic exists.")
    qa(doc, "Q8. Why normalize rate by 200 Mbps and size by 20 MB?", "Those are the modeled maximum link rate and largest mean block class. The ratios put features near a common numerical scale and make evolved constants meaningful.")
    qa(doc, "Q9. Why invert priority_norm?", "The contract uses CRITICAL=0 and LOW=3. The formula (3-priority)/3 converts that ordering so larger values mean more important traffic, matching the higher-score-is-better convention.")
    qa(doc, "Q10. What does ttl_frac below zero mean?", "The block deadline has passed. The simulator should normally expire it, but the feature remains mathematically defined and signals extreme urgency/failure if observed.")
    qa(doc, "Q11. Why is queue_bytes_norm hard-coded to 10 MB?", "The current configuration gives each link a 10 MB queue. Hard-coding matches that configuration, although passing capacity through context would be more robust if capacities later differ.")

    doc.add_heading("13.3 Strong typing and interpretation", level=2)
    qa(doc, "Q12. Why create custom Float and Bool marker classes?", "Python bool is a subclass of int, which can blur numeric and logical types. Separate marker classes give DEAP two unrelated return types for tree construction.")
    qa(doc, "Q13. Why can if_then_else not normally receive a float condition?", "Its first argument type is Bool. The typed generator and typed genetic operators therefore choose only Boolean features, comparisons, or logical expressions for that child.")
    qa(doc, "Q14. Can a malformed manually constructed tree still violate the type rule?", "Yes. gp.compile() evaluates generated Python and does not itself validate marker types. The safe guarantee applies to typed generation/variation; manual or external trees require validation or trust.")
    qa(doc, "Q15. Why use protected division?", "Evolution creates arbitrary expressions, including zero denominators. protected_div returns a defined value instead of crashing the episode or campaign.")
    qa(doc, "Q16. Why does the interpreter recompile instead of caching?", "Mutation changes PrimitiveTree objects in place. Caching by object identity could evaluate the pre-mutation program, corrupting fitness values.")
    qa(doc, "Q17. Why was a custom tree generator needed?", "Ctx is a leaf input type with no primitives returning Ctx. Standard generation can try to expand it illegally; the custom generator forces ctx as a terminal and preserves bounded typed construction.")

    doc.add_heading("13.4 Controller decisions", level=2)
    qa(doc, "Q18. How is HOLD represented?", "The controller returns None, the contract's HOLD value. The block remains available for reconsideration rather than being counted as delivered.")
    qa(doc, "Q19. When does the controller HOLD?", "When no link is available or when the maximum score is below defer_threshold.")
    qa(doc, "Q20. How are equal scores resolved?", "The alphabetically smallest link identifier is selected, giving deterministic replay.")
    qa(doc, "Q21. Why must link selection and queue ordering use the same score direction?", "If argmax chose a link but the queue served smaller scores first, the policy would optimize one convention and be executed under another, producing an unfair and incoherent evaluation.")
    qa(doc, "Q22. Can HOLD be exploited to improve delivery metrics?", "Accounting and penalized objectives prevent held blocks from disappearing. At episode end they remain residual/undelivered and must contribute appropriately to the metrics.")

    doc.add_heading("13.5 Evolution mechanics", level=2)
    qa(doc, "Q23. Why NSGA-II?", "It performs elitist multi-objective selection, preserves non-dominated solutions, and uses crowding distance to maintain diversity along the Pareto front.")
    qa(doc, "Q24. What does selTournamentDCD do?", "It selects parents through dominance and crowding-distance comparisons. The population must first receive rank/crowding information from NSGA-II.")
    qa(doc, "Q25. Why must the population be divisible by four?", "DEAP's DCD selection processes individuals in groups of four when selecting a full population, and asserts the divisibility condition.")
    qa(doc, "Q26. Why is parsimony pressure needed?", "Without it, GP trees can grow without meaningful fitness improvement. Smaller trees are faster, easier to audit, and central to the interpretability claim.")
    qa(doc, "Q27. Why is parsimony not currently active?", "The methodology independently specifies DCD mating and double-tournament parsimony but does not define their composition. The implementation preserves DCD and registers double tournament while awaiting an approved composition.")
    qa(doc, "Q28. What does staticLimit do?", "After crossover or mutation, it checks tree height. If an offspring exceeds the limit, DEAP substitutes an original-parent copy, preventing uncontrolled bloat.")
    qa(doc, "Q29. Why are there no separate elites?", "NSGA-II environmental selection is already mu-plus-lambda elitist: parents and offspring compete together, so an extra elite set is unnecessary and could distort population size.")
    qa(doc, "Q30. What are the three fitness directions?", "Maximize weighted PDR, minimize penalized mean latency, and maximize CRITICAL-class PDR, represented by DEAP weights (+1, -1, +1).")

    doc.add_heading("13.6 Seeds, scenarios, and reproducibility", level=2)
    qa(doc, "Q31. Why use the same three seeds for every individual in one run?", "It creates a fair comparison: fitness differences arise from policies rather than different random traffic/channel realizations.")
    qa(doc, "Q32. Why use different seeds across independent runs?", "It measures robustness to evolutionary and episode randomness and prevents all twenty runs from being replicas of one search trajectory.")
    qa(doc, "Q33. Which scenarios are used for training?", "normal, cable_severed, and acoustic_degraded. Acoustic jamming and compound failure are held out to test generalization.")
    qa(doc, "Q34. How many episodes does one fitness evaluation require?", "Nine: three fixed seeds multiplied by three training scenarios.")
    qa(doc, "Q35. Approximately how many episode evaluations are in the planned campaign?", "20 runs x 40 generations x 48 individuals x 9 episodes is about 345,600, plus initial-population and invalid-offspring evaluation details.")
    qa(doc, "Q36. What must be saved for reproducibility?", "Commit hash, configuration, run index, run RNG seed, training seeds, operator settings, generation records, Pareto-front trees, fitnesses, node counts, and heights.")

    doc.add_heading("13.7 Gates, tests, and honest limitations", level=2)
    qa(doc, "Q37. Has G2 definitely passed exactly as written?", "Not yet beyond doubt. The proxy score-tree equivalence passes within 5%, and a real-heuristic episode comparison passes at 0.15 tolerance, but the exact full StaticPriorityHeuristic-within-5% interpretation needs supervisor confirmation and a strengthened test.")
    qa(doc, "Q38. What is G3?", "At least 15 of 20 runs must show a hypervolume plateau, and duplicate policies must remain below 20%. The implementation still needs frozen definitions and logged diagnostics for both.")
    qa(doc, "Q39. Why are two tests marked xfail?", "They deliberately probe manually malformed raw trees. DEAP typed generation is safe, but gp.compile() alone does not reject Python-valid type misuse.")
    qa(doc, "Q40. Do passing tests prove GP is better than the heuristic?", "No. They prove implementation consistency for tested behaviors. Scientific superiority requires the corrected full campaign, validation-only selection, authorized paired final evaluation, and corrected statistics.")
    qa(doc, "Q41. Why should old campaign results not be reused?", "They were produced before corrected queue ordering, propagation latency, seed discipline, and evaluation mapping. Policies evolved against a different effective problem and must be regenerated.")
    qa(doc, "Q42. What is the most important remaining engineering decision?", "The approved combination of DCD parent selection with explicit parsimony pressure, because it directly changes evolutionary search and tree complexity.")

    doc.add_heading("14. Recommended completion sequence", level=1)
    numbers(doc, [
        "Obtain written answers for terminal count, G2 definition, DCD/parsimony composition, representative logging, hypervolume, duplicates, threshold, and depth counting.",
        "Implement the approved selection and logging rules with targeted tests.",
        "Strengthen G2 against the actual StaticPriorityHeuristic using the approved measure and tolerance.",
        "Add hypervolume and duplicate diagnostics plus one-generation evolution smoke tests.",
        "Run a small training-only smoke campaign and inspect every saved field.",
        "Launch and save the corrected twenty independent runs.",
        "Evaluate G3 before handing Pareto fronts to validation selection.",
        "Keep final-test execution separate until explicit authorization.",
        "Translate selected trees and report complexity distributions from saved data.",
    ])

    doc.add_heading("15. Final assessment", level=1)
    para(doc, "Student B has delivered a substantial and test-clean GP foundation: typed domain features, safe arithmetic, a custom generator, a working interpreter, HOLD-aware link scoring, globally consistent queue scores, NSGA-II survival, DCD mating, bounded variation, reproducible training seeds, multi-scenario evaluation, Pareto-front serialization, and parallel campaign scaffolding. The remaining work is concentrated in methodology closure and experimental execution rather than basic GP functionality.")
    callout(doc, "Verification snapshot", "Focused Student B tests: 84 passed and 2 documented expected failures at repository revision 63bcee0.")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUT)
    print(OUT)


if __name__ == "__main__":
    build()
