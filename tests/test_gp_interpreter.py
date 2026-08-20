"""Pipeline correctness tests (§10.4, Gate G2) — updated for new gp.py API.

Student B updated gp.py:
- GPPrimitiveSet  -> create_pset()
- GPInterpreter   -> Interpreter
- EvaluationContext -> Ctx  (fields: blk, st, t)

The addTerminal bug is now FIXED (terminals registered as addPrimitive with
[Ctx] -> Float). All previously-xfail tests now pass.
"""

from __future__ import annotations

from dataclasses import replace

import deap.gp as deap_gp
import pytest

from src.udc.baselines import StaticPriorityHeuristic
from src.udc.contract import Block, BlockType, LinkState, Priority, HOLD
from src.udc.gp import (
    GPController,
    Interpreter,
    Ctx,
    build_handwritten_static_priority_tree,
    create_pset,
)


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _make_ctx(
    snr_db: float = 40.0,
    rate_bps: float = 200e6,
    loss_rate: float = 0.001,
    latency_ms: float = 1.0,
    queue_bytes: float = 0.0,
    priority: Priority = Priority.CRITICAL,
    size_bytes: int = 2000,
    available: bool = True,
    link_id: str = "fiber",
    t: float = 0.0,
) -> Ctx:
    blk = Block("B1", BlockType.EMERGENCY, size_bytes, priority, 0.0, 30.0, 30.0)
    ls = LinkState(
        link_id=link_id,
        available=available,
        rate_bps=rate_bps,
        latency_ms=latency_ms,
        loss_rate=loss_rate,
        snr_db=snr_db,
        queue_bytes=queue_bytes,
        queue_depth=int(queue_bytes / 1000),
        degradation=0.0,
    )
    return Ctx(blk=blk, st=ls, t=t)


def _make_states(
    fiber_avail: bool = True,
    optical_avail: bool = True,
    acoustic_avail: bool = True,
) -> dict:
    def _ls(lid: str, avail: bool, snr: float, rate: float) -> LinkState:
        return LinkState(
            link_id=lid, available=avail, rate_bps=rate,
            latency_ms=1.0, loss_rate=0.001, snr_db=snr,
            queue_bytes=0, queue_depth=0, degradation=0.0,
        )
    return {
        "fiber":    _ls("fiber",    fiber_avail,    40.0, 200e6),
        "optical":  _ls("optical",  optical_avail,  25.0, 100e6),
        "acoustic": _ls("acoustic", acoustic_avail, 15.0,  50e3),
    }


# ---------------------------------------------------------------------------
# Structural tests — always pass
# ---------------------------------------------------------------------------

def test_gp_primitive_set_construction():
    """create_pset() returns a pset with all expected float and bool primitives."""
    from src.udc.gp import Float, Bool
    pset = create_pset()
    assert pset is not None

    # Float feature primitives (arity-1, Ctx -> Float)
    float_prims = {p.name for p in pset.primitives.get(Float, [])}
    for expected in (
        "snr_norm", "loss_rate", "priority_norm", "rate_norm",
        "latency_norm", "queue_bytes_norm", "block_size_norm",
        "ttl_frac", "service_time_norm",
    ):
        assert expected in float_prims, f"Missing Float primitive: {expected}"

    # Bool feature primitives (arity-1, Ctx -> Bool)
    bool_prims = {p.name for p in pset.primitives.get(Bool, [])}
    for expected in ("is_available", "is_congested", "is_critical", "will_expire"):
        assert expected in bool_prims, f"Missing Bool primitive: {expected}"


def test_gp_tree_from_string_valid_names():
    """Trees built from registered primitive names parse without error."""
    pset = create_pset()
    for expr in (
        "snr_norm(ctx)",
        "loss_rate(ctx)",
        "add(snr_norm(ctx), loss_rate(ctx))",
        "mul(snr_norm(ctx), rate_norm(ctx))",
    ):
        tree = deap_gp.PrimitiveTree.from_string(expr, pset)
        assert len(tree) > 0, f"Empty tree for: {expr!r}"


def test_gate_g2_controller_hold_on_no_links():
    """Controller returns HOLD when all links unavailable, regardless of tree."""
    pset = create_pset()
    tree = deap_gp.PrimitiveTree.from_string("add(snr_norm(ctx), priority_norm(ctx))", pset)
    controller = GPController(tree=tree, pset=pset)
    blk = Block("B1", BlockType.EMERGENCY, 2000, Priority.CRITICAL, 0.0, 30.0, 30.0)
    states_none = _make_states(fiber_avail=False, optical_avail=False, acoustic_avail=False)
    assert controller.decide(blk, states_none, 0.0) is None


# ---------------------------------------------------------------------------
# Interpreter evaluation tests — NOW PASS (addPrimitive fix applied)
# ---------------------------------------------------------------------------

def test_gp_interpreter_snr_norm():
    """snr_norm(ctx) returns snr_db / 40.0 correctly."""
    pset = create_pset()
    interp = Interpreter(pset)
    tree = deap_gp.PrimitiveTree.from_string("snr_norm(ctx)", pset)

    assert abs(interp.evaluate(tree, _make_ctx(snr_db=40.0)) - 1.0) < 1e-6
    assert abs(interp.evaluate(tree, _make_ctx(snr_db=20.0)) - 0.5) < 1e-6
    assert abs(interp.evaluate(tree, _make_ctx(snr_db=0.0))  - 0.0) < 1e-6


def test_gp_interpreter_loss_rate():
    """loss_rate(ctx) returns st.loss_rate directly."""
    pset = create_pset()
    interp = Interpreter(pset)
    tree = deap_gp.PrimitiveTree.from_string("loss_rate(ctx)", pset)

    assert abs(interp.evaluate(tree, _make_ctx(loss_rate=0.0))   - 0.0) < 1e-9
    assert abs(interp.evaluate(tree, _make_ctx(loss_rate=0.05))  - 0.05) < 1e-9
    assert abs(interp.evaluate(tree, _make_ctx(loss_rate=1.0))   - 1.0) < 1e-9


def test_gp_interpreter_add_snr_loss():
    """add(snr_norm, loss_rate) == snr_db/40 + loss_rate."""
    pset = create_pset()
    interp = Interpreter(pset)
    tree = deap_gp.PrimitiveTree.from_string(
        "add(snr_norm(ctx), loss_rate(ctx))", pset
    )
    ctx = _make_ctx(snr_db=40.0, loss_rate=0.001)
    assert abs(interp.evaluate(tree, ctx) - 1.001) < 1e-6


def test_gp_interpreter_protected_div_by_zero():
    """protected_div returns 1.0 when denominator is zero."""
    pset = create_pset()
    interp = Interpreter(pset)
    tree = deap_gp.PrimitiveTree.from_string(
        "protected_div(snr_norm(ctx), loss_rate(ctx))", pset
    )
    ctx = _make_ctx(snr_db=40.0, loss_rate=0.0)   # denominator = 0
    assert interp.evaluate(tree, ctx) == 1.0


def test_gp_interpreter_priority_norm():
    """priority_norm: CRITICAL=1.0, HIGH=0.667, MEDIUM=0.333, LOW=0.0."""
    pset = create_pset()
    interp = Interpreter(pset)
    tree = deap_gp.PrimitiveTree.from_string("priority_norm(ctx)", pset)

    assert abs(interp.evaluate(tree, _make_ctx(priority=Priority.CRITICAL)) - 1.0)   < 1e-6
    assert abs(interp.evaluate(tree, _make_ctx(priority=Priority.HIGH))     - 2/3.0) < 1e-6
    assert abs(interp.evaluate(tree, _make_ctx(priority=Priority.MEDIUM))   - 1/3.0) < 1e-6
    assert abs(interp.evaluate(tree, _make_ctx(priority=Priority.LOW))      - 0.0)   < 1e-6


# ---------------------------------------------------------------------------
# Gate G2 — routing decision level (now passes with fixed terminals)
# ---------------------------------------------------------------------------

def test_gate_g2_handwritten_tree_encodes_static_heuristic_rules():
    """Gate G2: the fixed typed tree reproduces heuristic rules R1--R4."""
    pset = create_pset()
    tree = build_handwritten_static_priority_tree(pset)
    controller = GPController(tree=tree, pset=pset)

    def block(priority: Priority, index: int) -> Block:
        block_type = {
            Priority.CRITICAL: BlockType.EMERGENCY,
            Priority.HIGH: BlockType.CONTROL,
            Priority.MEDIUM: BlockType.TELEMETRY,
            Priority.LOW: BlockType.SENSOR,
        }[priority]
        return Block(
            f"B{index}", block_type, 10_000, priority, 0.0, 30.0, 30.0
        )

    def queues(states: dict, fiber: float, optical: float) -> dict:
        updated = dict(states)
        updated["fiber"] = replace(
            states["fiber"], queue_bytes=fiber, queue_depth=int(fiber > 0)
        )
        updated["optical"] = replace(
            states["optical"], queue_bytes=optical, queue_depth=int(optical > 0)
        )
        return updated

    critical = block(Priority.CRITICAL, 1)
    high = block(Priority.HIGH, 2)
    medium = block(Priority.MEDIUM, 3)
    low = block(Priority.LOW, 4)
    cases = [
        (critical, _make_states(False, False, False)),
        (critical, _make_states()),
        (critical, _make_states(fiber_avail=False)),
        (critical, _make_states(False, False, True)),
        (high, _make_states()),
        (high, queues(_make_states(), 50_000_000.0, 0.0)),
        (
            high,
            queues(
                _make_states(optical_avail=False), 50_000_000.0, 0.0
            ),
        ),
        (medium, queues(_make_states(), 20_000_000.0, 10_000_000.0)),
        (medium, queues(_make_states(), 5_000_000.0, 10_000_000.0)),
        (low, queues(_make_states(), 20_000_000.0, 10_000_000.0)),
        (low, _make_states(False, False, True)),
    ]

    heuristic = StaticPriorityHeuristic.from_config()
    for blk, states in cases:
        assert controller.decide(blk, states, 0.0) == heuristic.decide(
            blk, states, 0.0
        )

    # The same tree is also the service key and must retain pure priority
    # ordering after its small routing tie-break term is added.
    fiber = _make_states()["fiber"]
    scores = [
        controller.score(blk, fiber, 0.0)
        for blk in (critical, high, medium, low)
    ]
    assert scores == sorted(scores, reverse=True)


# ---------------------------------------------------------------------------
# Slow episode-based test (excluded from default CI)
# ---------------------------------------------------------------------------

@pytest.mark.slow
def test_gate_g2_episode_pdr_equivalence():
    """Gate G2: section 6.4 mean Weighted PDR is within 5% of heuristic."""
    from src.udc.episode import EpisodeRunner

    pset = create_pset()
    tree = build_handwritten_static_priority_tree(pset)
    controller = GPController(tree=tree, pset=pset)
    heuristic  = StaticPriorityHeuristic.from_config()
    runner     = EpisodeRunner()

    scenarios = ("normal", "cable_severed", "acoustic_degraded")
    seeds = (1, 2, 3)
    tree_values = []
    heuristic_values = []
    for seed in seeds:
        for scenario in scenarios:
            res_tree, _ = runner.run_episode(controller, scenario, seed)
            res_h, _ = runner.run_episode(heuristic, scenario, seed)
            tree_values.append(res_tree.weighted_pdr)
            heuristic_values.append(res_h.weighted_pdr)

    tree_mean = sum(tree_values) / len(tree_values)
    heuristic_mean = sum(heuristic_values) / len(heuristic_values)
    relative_error = abs(tree_mean - heuristic_mean) / max(
        abs(heuristic_mean), 1e-12
    )
    print(
        f"Gate G2 section 6.4 mean: tree={tree_mean:.6f}, "
        f"heuristic={heuristic_mean:.6f}, "
        f"relative_error={relative_error:.6%}"
    )
    assert relative_error <= 0.05
