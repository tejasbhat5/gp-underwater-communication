"""Unit tests for src.udc.baselines."""

from src.udc.baselines import RandomBaseline, StaticPriorityHeuristic
from src.udc.contract import Block, BlockType, HOLD, LinkState, Priority


def _make_state(lid: str, available: bool = True, queue_bytes: float = 0) -> LinkState:
    return LinkState(
        link_id=lid,
        available=available,
        rate_bps=100e6,
        latency_ms=10.0,
        loss_rate=0.01,
        snr_db=30.0,
        queue_bytes=queue_bytes,
        queue_depth=int(queue_bytes / 1000),
        degradation=0.0,
    )


def test_heuristic_critical_routing():
    heuristic = StaticPriorityHeuristic(
        {"fiber": 10e6, "optical": 10e6, "acoustic": 10e6}
    )
    blk = Block("B1", BlockType.EMERGENCY, 2000, Priority.CRITICAL, 0.0, 30.0, 30.0)

    states = {
        "fiber": _make_state("fiber", available=True),
        "optical": _make_state("optical", available=True),
        "acoustic": _make_state("acoustic", available=True),
    }
    # Priority R2: CRITICAL routes to fiber first
    assert heuristic.decide(blk, states, 0.0) == "fiber"

    # If fiber unavailable, routes to optical
    states["fiber"] = _make_state("fiber", available=False)
    assert heuristic.decide(blk, states, 0.0) == "optical"


def test_heuristic_uses_methodology_congestion_threshold():
    heuristic = StaticPriorityHeuristic(
        {"fiber": 10e6, "optical": 10e6, "acoustic": 10e6}
    )
    blk = Block(
        "B-high", BlockType.CONTROL, 10_000, Priority.HIGH,
        0.0, 30.0, 30.0,
    )
    states = {
        "fiber": _make_state("fiber", queue_bytes=7_000_000),
        "optical": _make_state("optical"),
        "acoustic": _make_state("acoustic"),
    }

    # The methodology uses a strict greater-than comparison.
    assert heuristic.decide(blk, states, 0.0) == "fiber"
    states["fiber"] = _make_state("fiber", queue_bytes=7_000_001)
    assert heuristic.decide(blk, states, 0.0) == "optical"


def test_random_baseline():
    rand = RandomBaseline(seed=42)
    blk = Block("B2", BlockType.SENSOR, 50000, Priority.LOW, 0.0, 30.0, 30.0)

    states = {
        "fiber": _make_state("fiber", available=True),
        "optical": _make_state("optical", available=True),
    }
    decision = rand.decide(blk, states, 0.0)
    assert decision in ("fiber", "optical")
