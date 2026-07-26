"""Smoke test for src.udc.contract — validates import, construction, and invariants."""
from src.udc.contract import Block, BlockType, LinkState, Priority, Controller, HOLD


def test_block_construction():
    b = Block(
        block_id="B1",
        block_type=BlockType.EMERGENCY,
        size_bytes=2000,
        priority=Priority.CRITICAL,
        arrival_time=0.0,
        deadline=30.0,
        ttl_s=30.0,
    )
    assert b.block_id == "B1"
    assert b.priority == Priority.CRITICAL
    assert b.deadline == 30.0
    print("Block OK:", b.block_id, b.priority, b.deadline)


def test_linkstate_construction():
    ls = LinkState(
        link_id="acoustic",
        available=True,
        rate_bps=50000,
        latency_ms=250,
        loss_rate=0.08,
        snr_db=15.0,
        queue_bytes=0,
        queue_depth=0,
        degradation=0.0,
    )
    assert ls.link_id == "acoustic"
    assert ls.loss_rate == 0.08
    assert ls.queue_depth == 0
    print("LinkState OK:", ls.link_id, ls.loss_rate, ls.degradation, ls.queue_depth)


def test_hold_sentinel():
    assert HOLD is None
    print("HOLD:", HOLD)


def test_priority_ordering():
    ordered = sorted([Priority.LOW, Priority.CRITICAL, Priority.MEDIUM])
    assert ordered == [Priority.CRITICAL, Priority.MEDIUM, Priority.LOW]
    print("Priority order:", ordered)


def test_block_validation_nonpositive_size():
    # Negative size must be rejected.
    try:
        Block("B2", BlockType.SENSOR, -1, Priority.LOW, 0, 0, 0)
        raise AssertionError("Expected ValueError for negative size")
    except ValueError as e:
        print("Validation OK (negative size):", e)
    # Zero size must also be rejected (a zero-byte block is not meaningful).
    try:
        Block("B3", BlockType.SENSOR, 0, Priority.LOW, 0, 0, 0)
        raise AssertionError("Expected ValueError for zero size")
    except ValueError as e:
        print("Validation OK (zero size):", e)


def test_linkstate_validation_loss_rate():
    try:
        LinkState("x", True, 1, 1, 1.5, 1, 0, 0, 0)
        raise AssertionError("Expected ValueError for loss_rate > 1")
    except ValueError as e:
        print("Validation OK (loss_rate):", e)


def test_linkstate_validation_nonnegative_fields():
    # rate_bps < 0
    try:
        LinkState("x", True, -1, 1, 0.1, 1, 0, 0, 0)
        raise AssertionError("Expected ValueError for rate_bps < 0")
    except ValueError as e:
        print("Validation OK (rate_bps):", e)
    # latency_ms < 0
    try:
        LinkState("x", True, 1, -1, 0.1, 1, 0, 0, 0)
        raise AssertionError("Expected ValueError for latency_ms < 0")
    except ValueError as e:
        print("Validation OK (latency_ms):", e)
    # snr_db < 0
    try:
        LinkState("x", True, 1, 1, 0.1, -1, 0, 0, 0)
        raise AssertionError("Expected ValueError for snr_db < 0")
    except ValueError as e:
        print("Validation OK (snr_db):", e)
    # queue_depth < 0
    try:
        LinkState("x", True, 1, 1, 0.1, 1, 0, -1, 0)
        raise AssertionError("Expected ValueError for queue_depth < 0")
    except ValueError as e:
        print("Validation OK (queue_depth):", e)


if __name__ == "__main__":
    test_block_construction()
    test_linkstate_construction()
    test_hold_sentinel()
    test_priority_ordering()
    test_block_validation_nonpositive_size()
    test_linkstate_validation_loss_rate()
    test_linkstate_validation_nonnegative_fields()
    print("\nAll smoke tests passed.")
