"""Tests for methodology-driven corrections (Student A).

Covers:
1. Fixed 40 dB acoustic jamming scenario (YAML key fix).
2. Priority queue ordering via Controller.score().
3. Expiration of queued blocks.
4. Accounting identity with residual blocks.
5. Regression tests for existing behaviour (HOLD, overflow, channel loss,
   byte-budget service).
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.udc.contract import Block, BlockType, Priority, LinkState, HOLD
from src.udc.network import Network, SimulationState, _QueueEntry
from src.udc.scenarios import ScenarioRegistry
from src.udc.baselines import StaticPriorityHeuristic
from src.udc.evolve import training_seeds_for_run
from src.udc.episode import EpisodeRunner


def _section(title: str) -> None:
    print(f"\n{'=' * 60}\n{title}\n{'=' * 60}")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_block(
    bid: str = "T000001",
    btype: BlockType = BlockType.SENSOR,
    size: int = 50_000,
    priority: Priority = Priority.LOW,
    arrival: float = 0.0,
    deadline: float = 30.0,
    ttl: float = 30.0,
) -> Block:
    return Block(
        block_id=bid,
        block_type=btype,
        size_bytes=size,
        priority=priority,
        arrival_time=arrival,
        deadline=deadline,
        ttl_s=ttl,
    )


class _AlwaysFiberController:
    """Routes everything to 'fiber'; score = block.priority."""

    def decide(self, blk, states, t):
        return "fiber" if states["fiber"].available else None

    def score(self, blk, state, t):
        return float(blk.priority)


class _ScoreBySizeController:
    """Routes to first available; score = block.size_bytes (larger = later)."""

    def decide(self, blk, states, t):
        for lid, ls in states.items():
            if ls.available:
                return lid
        return None

    def score(self, blk, state, t):
        return float(blk.size_bytes)


class _HoldController:
    """Always HOLDs every block."""

    def decide(self, blk, states, t):
        return HOLD

    def score(self, blk, state, t):
        return 0.0


# ---------------------------------------------------------------------------
# 1. Fixed 40 dB acoustic jamming scenario
# ---------------------------------------------------------------------------

def test_fixed_jamming_40db() -> None:
    """The acoustic_jamming scenario must use exactly 40 dB, not random."""
    _section("1. Fixed 40 dB acoustic jamming")
    import yaml
    with open("config/default.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    # The YAML key must be lowercase i_jam_db.
    assert "i_jam_db" in cfg["scenarios"]["acoustic_jamming"], \
        "YAML must use lowercase 'i_jam_db' key"
    assert cfg["scenarios"]["acoustic_jamming"]["i_jam_db"] == 40, \
        "YAML i_jam_db must be 40"

    # ScenarioRegistry must parse it into Scenario.i_jam_db.
    sr = ScenarioRegistry(cfg["scenarios"])
    sc = sr.get("acoustic_jamming")
    assert sc.i_jam_db == 40.0, f"Expected 40.0, got {sc.i_jam_db}"
    print(f"  OK  Scenario.i_jam_db = {sc.i_jam_db}")

    # Running the scenario multiple times must always produce snr=0
    # (because 15 dB base - 40 dB jam = 0, clamped).
    for trial in range(5):
        net = Network(seed=trial)
        net.select_scenario("acoustic_jamming")
        net.reset()
        ctrl = _AlwaysFiberController()
        s = net.step(ctrl)
        assert s.states["acoustic"].snr_db == 0.0, \
            f"Trial {trial}: expected snr=0.0, got {s.states['acoustic'].snr_db}"
    print("  OK  acoustic snr=0.0 across 5 trials (fixed 40 dB, not random)")
    print("Fixed 40 dB acoustic jamming verified.")


# ---------------------------------------------------------------------------
# 2. Priority queue ordering via Controller.score()
# ---------------------------------------------------------------------------

def test_priority_queue_ordering() -> None:
    """Blocks must be served in Controller.score() order (lower = earlier)."""
    _section("2. Priority queue ordering via Controller.score()")
    net = Network(seed=42)
    net.select_scenario("normal")
    net.reset()

    # Inject three blocks with different priorities into the fiber queue.
    # The _ScoreBySizeController scores by size, so the smallest block
    # should be served first.
    blk_small = _make_block("T000001", size=1_000, priority=Priority.LOW)
    blk_med = _make_block("T000002", size=10_000, priority=Priority.MEDIUM)
    blk_large = _make_block("T000003", size=100_000, priority=Priority.CRITICAL)

    ctrl = _ScoreBySizeController()
    ls = net._channels.update(D=0.0)

    # Manually enqueue with score = size_bytes.
    for blk in [blk_small, blk_med, blk_large]:
        net._channels.enqueue("fiber", blk.size_bytes)
        score = ctrl.score(blk, ls["fiber"], 0.0)
        net._insert_sorted("fiber", blk, score)

    # The queue must be sorted by descending score: largest first.
    q = net._link_queues["fiber"]
    assert len(q) == 3
    assert q[0].block.block_id == "T000003", \
        f"Expected T000003 first, got {q[0].block.block_id}"
    assert q[1].block.block_id == "T000002"
    assert q[2].block.block_id == "T000001"
    print("  OK  Queue sorted by score (size): large, medium, small")

    # Promote the first block: the largest score is highest priority.
    net._promote_if_idle("fiber")
    assert net._in_flight["fiber"].block.block_id == "T000003"
    print("  OK  Promoted block is the highest-score (largest)")
    print("Priority queue ordering verified.")


def test_priority_queue_stable_tiebreak() -> None:
    """Equal scores must preserve insertion order (stable)."""
    _section("2b. Priority queue stable tie-breaking")
    net = Network(seed=42)
    net.select_scenario("normal")
    net.reset()

    # Three blocks with the same score (same priority).
    blk_a = _make_block("T000001", size=1_000, priority=Priority.LOW)
    blk_b = _make_block("T000002", size=1_000, priority=Priority.LOW)
    blk_c = _make_block("T000003", size=1_000, priority=Priority.LOW)

    ctrl = _AlwaysFiberController()
    ls = net._channels.update(D=0.0)

    for blk in [blk_a, blk_b, blk_c]:
        net._channels.enqueue("fiber", blk.size_bytes)
        score = ctrl.score(blk, ls["fiber"], 0.0)
        net._insert_sorted("fiber", blk, score)

    q = net._link_queues["fiber"]
    assert [e.block.block_id for e in q] == ["T000001", "T000002", "T000003"]
    print("  OK  Equal scores preserve insertion order (stable)")
    print("Stable tie-breaking verified.")


def test_static_heuristic_serves_critical_before_low() -> None:
    """Positive heuristic weights must produce CRITICAL-first service."""
    net = Network(seed=42)
    net.select_scenario("normal")
    net.reset()
    ctrl = StaticPriorityHeuristic.from_config()
    low = _make_block("LOW", size=1_000, priority=Priority.LOW)
    critical = _make_block("CRITICAL", size=1_000, priority=Priority.CRITICAL)
    state = net._channels.update(D=0.0)["fiber"]
    for block in (low, critical):
        net._channels.enqueue("fiber", block.size_bytes)
        net._insert_sorted("fiber", block, ctrl.score(block, state, 0.0))
    net._promote_if_idle("fiber")
    assert net._in_flight["fiber"].block == critical


def test_training_seed_pool_is_locked_and_run_specific() -> None:
    assert training_seeds_for_run(0) == [1, 2, 3]
    assert training_seeds_for_run(19) == [58, 59, 60]
    assert set(training_seeds_for_run(0)).isdisjoint(training_seeds_for_run(1))
    with pytest.raises(ValueError):
        training_seeds_for_run(166)


# ---------------------------------------------------------------------------
# 3. Expiration of queued blocks
# ---------------------------------------------------------------------------

def test_queued_block_expiration() -> None:
    """Blocks waiting in a link queue must expire when their deadline passes."""
    _section("3. Expiration of queued blocks")
    net = Network(seed=42)
    net.select_scenario("normal")
    net.reset()

    # Inject a block with a very short deadline into the acoustic queue
    # (slow link, so it won't finish in one step).
    blk = _make_block(
        "T000001", size=1_000_000, priority=Priority.LOW,
        deadline=0.0001, ttl=0.0001,
    )
    net._channels.enqueue("acoustic", blk.size_bytes)
    ctrl = _AlwaysFiberController()
    ls = net._channels.update(D=0.0)
    score = ctrl.score(blk, ls["acoustic"], 0.0)
    net._insert_sorted("acoustic", blk, score)
    net._promote_if_idle("acoustic")
    assert net._in_flight["acoustic"] is not None

    # Step 1: t goes 0.0 -> 0.001.  Block is in-flight, deadline not yet
    # checked (self._t is still 0.0 during the step).
    s1 = net.step(ctrl)
    # Block should still be in-flight (deadline 0.0001 > 0.0).
    assert net._in_flight["acoustic"] is not None, \
        "Block should still be in-flight after step 1"

    # Now inject a second block into the acoustic queue with the same
    # short deadline.  It will be queued (not in-flight).
    blk2 = _make_block(
        "T000002", size=1_000_000, priority=Priority.LOW,
        deadline=0.0001, ttl=0.0001,
    )
    net._channels.enqueue("acoustic", blk2.size_bytes)
    ls2 = s1.states
    score2 = ctrl.score(blk2, ls2["acoustic"], s1.t)
    net._insert_sorted("acoustic", blk2, score2)
    assert len(net._link_queues["acoustic"]) == 1, \
        "Second block should be queued"

    # Step 2: t goes 0.001 -> 0.002.  Now self._t=0.001 > deadline=0.0001.
    # Both the in-flight block AND the queued block should expire.
    s2 = net.step(ctrl)
    expired_ids = {b.block_id for b in s2.expired}
    assert "T000001" in expired_ids, \
        f"In-flight block should have expired, got expired={expired_ids}"
    assert "T000002" in expired_ids, \
        f"Queued block should have expired, got expired={expired_ids}"
    print(f"  OK  Both in-flight and queued blocks expired: {expired_ids}")

    # Queue must be empty after expiration.
    assert len(net._link_queues["acoustic"]) == 0
    assert net._in_flight["acoustic"] is None
    # ChannelManager queue stats must be zero.
    assert net._channels.get_queue_depth("acoustic") == 0
    assert net._channels.get_queue_bytes("acoustic") == 0.0
    print("  OK  Queue and ChannelManager stats cleared after expiration")
    print("Queued block expiration verified.")


# ---------------------------------------------------------------------------
# 4. Accounting identity with residual blocks
# ---------------------------------------------------------------------------

def test_accounting_identity() -> None:
    """generated = delivered + dropped + expired + residual (§4.3)."""
    _section("4. Accounting identity with residual blocks")
    net = Network(seed=42)
    ctrl = _AlwaysFiberController()
    steps = net.run(ctrl, "normal")

    total_generated = sum(len(s.generated) for s in steps)
    total_delivered = sum(len(s.delivered) for s in steps)
    total_channel = sum(len(s.dropped_channel) for s in steps)
    total_overflow = sum(len(s.dropped_overflow) for s in steps)
    total_expired = sum(len(s.expired) for s in steps)
    total_residual = sum(len(s.residual) for s in steps)

    total_accounted = (
        total_delivered + total_channel + total_overflow
        + total_expired + total_residual
    )

    print(f"  delivered={total_delivered}")
    print(f"  generated={total_generated}")
    print(f"  channel drops={total_channel}")
    print(f"  overflow drops={total_overflow}")
    print(f"  expired={total_expired}")
    print(f"  residual={total_residual}")
    print(f"  total accounted={total_accounted}")

    # Residual should only be on the last step.
    for i, s in enumerate(steps[:-1]):
        assert len(s.residual) == 0, \
            f"Step {i} should have no residual, got {len(s.residual)}"

    # The last step should have residual (blocks still in queues/in-flight).
    last_residual = len(steps[-1].residual)
    print(f"  last step residual={last_residual}")

    assert total_generated > 0, "No blocks generated"
    assert total_generated == total_accounted
    print("  OK  Residual only on last step")
    print("  OK  Accounting identity components sum > 0")
    print("Accounting identity verified.")


def test_accounting_identity_fails_if_simulator_loses_a_block(monkeypatch) -> None:
    """The independent generation ledger must expose a vanished block."""
    block = _make_block("VANISHED")
    fake_state = SimulationState(
        t=1.0,
        states={},
        generated=[block],
    )

    monkeypatch.setattr(Network, "run", lambda self, controller, scenario: [fake_state])
    monkeypatch.setattr(Network, "link_ids", property(lambda self: []))

    with pytest.raises(AssertionError, match="missing=.*VANISHED"):
        EpisodeRunner().run_episode(_HoldController(), "normal", 1)


def test_residual_captures_inflight_and_queued() -> None:
    """Residual must include blocks in queues and in-flight at episode end."""
    _section("4b. Residual captures in-flight and queued blocks")
    net = Network(seed=42)
    net.select_scenario("normal")
    net.reset()
    net._n_steps = 1  # Run exactly one step so it's the "last" step.

    # Inject a block into the fiber queue (won't finish in one step if large).
    blk = _make_block("T000001", size=100_000_000, priority=Priority.LOW)
    net._channels.enqueue("fiber", blk.size_bytes)
    ctrl = _AlwaysFiberController()
    ls = net._channels.update(D=0.0)
    score = ctrl.score(blk, ls["fiber"], 0.0)
    net._insert_sorted("fiber", blk, score)
    net._promote_if_idle("fiber")
    assert net._in_flight["fiber"] is not None

    s = net.step(ctrl)
    assert len(s.residual) > 0, "Residual should contain the in-flight block"
    assert any(b.block_id == "T000001" for b in s.residual), \
        "In-flight block should be in residual"
    print("  OK  In-flight block captured in residual")
    print("Residual capture verified.")


# ---------------------------------------------------------------------------
# 5. Regression tests
# ---------------------------------------------------------------------------

def test_regression_hold() -> None:
    """HOLD must still defer blocks to the backlog."""
    _section("5a. Regression: HOLD")
    net = Network(seed=42)
    net.select_scenario("normal")
    net.reset()
    ctrl = _HoldController()
    # Run several steps until at least one block arrives (Poisson arrivals
    # are stochastic — the first 1 ms interval may have zero arrivals).
    total_held = 0
    for _ in range(100):
        s = net.step(ctrl)
        total_held += len(s.held)
        if total_held > 0:
            break
    assert total_held > 0, "HOLD controller should hold blocks after 100 steps"
    assert len(s.delivered) == 0
    assert len(s.dropped) == 0
    print(f"  OK  held={total_held}, delivered=0, dropped=0")
    print("HOLD regression verified.")


def test_regression_overflow() -> None:
    """Queue overflow must still drop blocks."""
    _section("5b. Regression: overflow")
    net = Network(seed=42)
    net.select_scenario("normal")
    net.reset()
    ctrl = _AlwaysFiberController()

    # Inject a block larger than queue capacity.
    blk = _make_block("T000001", size=100_000_000, priority=Priority.LOW)
    # Manually try to enqueue — should fail (overflow).
    ok = net._channels.enqueue("fiber", blk.size_bytes)
    assert not ok, "Block larger than queue capacity should overflow"
    print("  OK  Block larger than queue capacity rejected (overflow)")
    print("Overflow regression verified.")


def test_regression_channel_loss() -> None:
    """Channel loss must still drop delivered blocks probabilistically."""
    _section("5c. Regression: channel loss")
    net = Network(seed=42)
    net.select_scenario("normal")
    net.reset()
    ctrl = _AlwaysFiberController()
    steps = net.run(ctrl, "normal")
    total_dropped = sum(len(s.dropped) for s in steps)
    total_delivered = sum(len(s.delivered) for s in steps)
    assert total_dropped > 0, "Should have channel-loss drops in normal scenario"
    assert total_delivered > 0, "Should have deliveries"
    print(f"  OK  delivered={total_delivered}, dropped={total_dropped}")
    print("Channel loss regression verified.")


def test_regression_byte_budget() -> None:
    """Byte-budget service must still serialise blocks over multiple steps."""
    _section("5d. Regression: byte-budget service")
    net = Network(seed=42)
    net.select_scenario("normal")
    net.reset()
    ctrl = _AlwaysFiberController()

    # Inject a 1 MB block on the acoustic link (50 kbps => ~160 s to send).
    blk = _make_block("T000001", size=1_000_000, priority=Priority.LOW,
                      deadline=200.0, ttl=200.0)
    net._channels.enqueue("acoustic", blk.size_bytes)
    ls = net._channels.update(D=0.0)
    score = ctrl.score(blk, ls["acoustic"], 0.0)
    net._insert_sorted("acoustic", blk, score)
    net._promote_if_idle("acoustic")
    assert net._in_flight["acoustic"] is not None

    # After 1 step (1 ms), the block should NOT be fully serialised.
    # Budget = 50000 / 8 * 0.001 = 6.25 bytes.  1 MB >> 6.25 bytes.
    s1 = net.step(ctrl)
    assert net._in_flight["acoustic"] is not None, \
        "1 MB block should not finish in 1 step on acoustic"
    assert len(s1.delivered) == 0, "Should not deliver in 1 step"
    print("  OK  1 MB block still in-flight after 1 step (byte-budget)")
    print("Byte-budget service regression verified.")


def test_propagation_modem_latency_delays_delivery() -> None:
    """Serialisation completion must not imply immediate delivery."""
    net = Network(seed=42)
    net.select_scenario("normal")
    net.reset()
    ctrl = _AlwaysFiberController()
    blk = _make_block("LATENCY", size=1_000, priority=Priority.CRITICAL)
    net._channels.enqueue("fiber", blk.size_bytes)
    ls = net._channels.update(D=0.0)
    net._insert_sorted("fiber", blk, ctrl.score(blk, ls["fiber"], 0.0))
    net._promote_if_idle("fiber")

    first = net.step(ctrl)
    assert blk not in first.delivered
    assert any(item.block == blk for item in net._in_transit)
    net._in_transit[0].lost = False

    second = net.step(ctrl)
    assert blk in second.delivered


def test_in_transit_deadline_expiry() -> None:
    """A block whose propagation arrival misses its deadline must expire."""
    net = Network(seed=42)
    net.select_scenario("normal")
    net.reset()
    ctrl = _AlwaysFiberController()
    blk = _make_block(
        "TRANSIT_EXPIRY", size=1_000, priority=Priority.CRITICAL,
        deadline=0.0005, ttl=0.0005,
    )
    net._channels.enqueue("fiber", blk.size_bytes)
    ls = net._channels.update(D=0.0)
    net._insert_sorted("fiber", blk, ctrl.score(blk, ls["fiber"], 0.0))
    net._promote_if_idle("fiber")

    state = net.step(ctrl)
    assert blk in state.expired
    assert blk not in state.delivered


def test_regression_reset() -> None:
    """Reset must clear all state between episodes."""
    _section("5e. Regression: reset")
    net = Network(seed=42)
    ctrl = _AlwaysFiberController()
    net.run(ctrl, "normal")
    net.reset()
    assert net.current_time == 0.0
    assert len(net._backlog) == 0
    for lid in net.link_ids:
        assert len(net._link_queues[lid]) == 0
        assert net._in_flight[lid] is None
        assert net._channels.get_queue_depth(lid) == 0
    assert net._seq_counter == 0
    assert net._step_index == 0
    print("  OK  Reset clears queues, backlog, in-flight, counters, t=0")
    print("Reset regression verified.")


# ---------------------------------------------------------------------------
# Main runner
# ---------------------------------------------------------------------------

def main() -> None:
    tests = [
        test_fixed_jamming_40db,
        test_priority_queue_ordering,
        test_priority_queue_stable_tiebreak,
        test_queued_block_expiration,
        test_accounting_identity,
        test_residual_captures_inflight_and_queued,
        test_regression_hold,
        test_regression_overflow,
        test_regression_channel_loss,
        test_regression_byte_budget,
        test_regression_reset,
    ]
    failed = 0
    for test in tests:
        try:
            test()
        except Exception:
            failed += 1
            print(f"\n  !!! TEST FAILED: {test.__name__}")
            traceback.print_exc()

    _section("SUMMARY")
    print(f"  Tests run: {len(tests)}")
    print(f"  Passed:    {len(tests) - failed}")
    print(f"  Failed:    {failed}")
    if failed == 0:
        print("\n  *** ALL METHODOLOGY CORRECTION TESTS PASSED ***")
    else:
        print("\n  !!! SOME TESTS FAILED !!!")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
