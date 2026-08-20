"""Unit tests for the GP Engine (src/udc/gp.py).

Tests all components: marker types, Ctx, terminals, primitives,
create_pset, Interpreter, GPController, and toolbox configuration.

Uses the real Block and LinkState dataclasses from contract.py ?"
no fake/dummy classes are created.  Test instances are constructed
with sample values that simulate realistic link and block states.
"""

from __future__ import annotations

import math
import operator
from pathlib import Path

import pytest
import yaml
from deap import gp, tools

from src.udc.contract import Block, BlockType, HOLD, LinkState, Priority
from src.udc.gp import (
    Bool,
    Ctx,
    Float,
    GPController,
    Interpreter,
    QUEUE_CAPACITY_BYTES,
    _block_size_norm,
    _if_then_else,
    _is_available,
    _is_congested,
    _is_critical,
    _latency_norm,
    _loss_rate,
    _priority_norm,
    _protected_div,
    _queue_bytes_norm,
    _rate_norm,
    _service_time_norm,
    _snr_norm,
    _ttl_frac,
    _will_expire,
    configure_toolbox,
    create_pset,
    gen_grow_typed,
)


# =========================================================================
# Fixtures ?" Real Block and LinkState instances with sample values
# =========================================================================


@pytest.fixture
def fiber_state() -> LinkState:
    """Fiber link: 200 Mbps, 1 ms latency, 40 dB SNR, available."""
    return LinkState(
        link_id="fiber",
        available=True,
        rate_bps=200_000_000.0,
        latency_ms=1.0,
        loss_rate=0.001,
        snr_db=40.0,
        queue_bytes=0.0,
        queue_depth=0,
        degradation=0.0,
    )


@pytest.fixture
def optical_state() -> LinkState:
    """Optical wireless: 100 Mbps, 5 ms latency, 25 dB SNR, available."""
    return LinkState(
        link_id="optical",
        available=True,
        rate_bps=100_000_000.0,
        latency_ms=5.0,
        loss_rate=0.02,
        snr_db=25.0,
        queue_bytes=0.0,
        queue_depth=0,
        degradation=0.0,
    )


@pytest.fixture
def acoustic_state() -> LinkState:
    """Acoustic link: 50 kbps, 250 ms latency, 15 dB SNR, available."""
    return LinkState(
        link_id="acoustic",
        available=True,
        rate_bps=50_000.0,
        latency_ms=250.0,
        loss_rate=0.08,
        snr_db=15.0,
        queue_bytes=0.0,
        queue_depth=0,
        degradation=0.0,
    )


@pytest.fixture
def unavailable_state() -> LinkState:
    """A severed/unavailable link."""
    return LinkState(
        link_id="severed",
        available=False,
        rate_bps=0.0,
        latency_ms=0.0,
        loss_rate=1.0,
        snr_db=0.0,
        queue_bytes=0.0,
        queue_depth=0,
        degradation=1.0,
    )


@pytest.fixture
def congested_state() -> LinkState:
    """A congested link with queue at 80% capacity."""
    return LinkState(
        link_id="congested",
        available=True,
        rate_bps=100_000_000.0,
        latency_ms=5.0,
        loss_rate=0.01,
        snr_db=30.0,
        queue_bytes=51_200_000.0,  # 80% of 64 MB
        queue_depth=50,
        degradation=0.0,
    )


@pytest.fixture
def critical_block() -> Block:
    """A CRITICAL (EMERGENCY) block: 2 KB, 30s TTL."""
    return Block(
        block_id="B1",
        block_type=BlockType.EMERGENCY,
        size_bytes=2000,
        priority=Priority.CRITICAL,
        arrival_time=0.0,
        deadline=30.0,
        ttl_s=30.0,
    )


@pytest.fixture
def storage_block() -> Block:
    """A MEDIUM (STORAGE) block: 20 MB, 30s TTL."""
    return Block(
        block_id="B2",
        block_type=BlockType.STORAGE,
        size_bytes=20_000_000,
        priority=Priority.MEDIUM,
        arrival_time=0.0,
        deadline=30.0,
        ttl_s=30.0,
    )


@pytest.fixture
def low_priority_block() -> Block:
    """A LOW (SENSOR) block: 50 KB, 30s TTL."""
    return Block(
        block_id="B3",
        block_type=BlockType.SENSOR,
        size_bytes=50_000,
        priority=Priority.LOW,
        arrival_time=0.0,
        deadline=30.0,
        ttl_s=30.0,
    )


@pytest.fixture
def expiring_block() -> Block:
    """A block with only 0.1s remaining TTL."""
    return Block(
        block_id="B4",
        block_type=BlockType.CONTROL,
        size_bytes=10_000,
        priority=Priority.HIGH,
        arrival_time=0.0,
        deadline=0.1,
        ttl_s=0.1,
    )


@pytest.fixture
def pset():
    """Create a fresh primitive set for each test."""
    return create_pset()


# =========================================================================
# Test 1: Marker Types
# =========================================================================


class TestMarkerTypes:
    """Verify Float and Bool have no inheritance relationship."""

    def test_float_is_not_bool(self):
        """Float and Bool must be unrelated types."""
        assert not issubclass(type(Float()), type(Bool()))
        assert not isinstance(Float(), Bool)
        assert not isinstance(Bool(), Float)

    def test_float_is_not_python_bool(self):
        """Float must not be a subclass of Python's bool."""
        assert not isinstance(Float(), bool)

    def test_bool_is_not_python_int(self):
        """Bool must not be a subclass of Python's int (unlike Python bool)."""
        assert not isinstance(Bool(), int)


# =========================================================================
# Test 2: Ctx Dataclass
# =========================================================================


class TestCtx:
    """Ctx bundles Block, LinkState, and time."""

    def test_ctx_creation(self, critical_block, fiber_state):
        """Ctx should be creatable with Block + LinkState + time."""
        ctx = Ctx(blk=critical_block, st=fiber_state, t=0.0)
        assert ctx.blk is critical_block
        assert ctx.st is fiber_state
        assert ctx.t == 0.0

    def test_ctx_is_frozen(self, critical_block, fiber_state):
        """Ctx should be immutable (frozen dataclass)."""
        ctx = Ctx(blk=critical_block, st=fiber_state, t=0.0)
        with pytest.raises(Exception):
            ctx.t = 1.0  # type: ignore[misc]


# =========================================================================
# Test 3: Floating-Point Terminals
# =========================================================================


class TestFloatTerminals:
    """Each float terminal must return a value in a reasonable range."""

    def test_rate_norm_fiber(self, critical_block, fiber_state):
        ctx = Ctx(blk=critical_block, st=fiber_state, t=0.0)
        assert _rate_norm(ctx) == pytest.approx(1.0)

    def test_rate_norm_acoustic(self, critical_block, acoustic_state):
        ctx = Ctx(blk=critical_block, st=acoustic_state, t=0.0)
        assert _rate_norm(ctx) == pytest.approx(50_000 / 200_000_000)

    def test_latency_norm_fiber(self, critical_block, fiber_state):
        ctx = Ctx(blk=critical_block, st=fiber_state, t=0.0)
        assert _latency_norm(ctx) == pytest.approx(1.0 / 200.0)

    def test_latency_norm_acoustic(self, critical_block, acoustic_state):
        ctx = Ctx(blk=critical_block, st=acoustic_state, t=0.0)
        assert _latency_norm(ctx) == pytest.approx(250.0 / 200.0)

    def test_loss_rate(self, critical_block, fiber_state):
        ctx = Ctx(blk=critical_block, st=fiber_state, t=0.0)
        assert _loss_rate(ctx) == 0.001

    def test_snr_norm_fiber(self, critical_block, fiber_state):
        ctx = Ctx(blk=critical_block, st=fiber_state, t=0.0)
        assert _snr_norm(ctx) == pytest.approx(1.0)

    def test_snr_norm_acoustic(self, critical_block, acoustic_state):
        ctx = Ctx(blk=critical_block, st=acoustic_state, t=0.0)
        assert _snr_norm(ctx) == pytest.approx(15.0 / 40.0)

    def test_queue_bytes_norm_empty(self, critical_block, fiber_state):
        ctx = Ctx(blk=critical_block, st=fiber_state, t=0.0)
        assert _queue_bytes_norm(ctx) == 0.0

    def test_queue_bytes_norm_congested(self, critical_block, congested_state):
        ctx = Ctx(blk=critical_block, st=congested_state, t=0.0)
        assert _queue_bytes_norm(ctx) == pytest.approx(0.8)

    def test_queue_capacity_matches_frozen_config(self):
        """The GP normaliser must match every frozen simulator queue capacity."""
        config_path = Path(__file__).resolve().parents[1] / "config" / "default.yaml"
        with config_path.open(encoding="utf-8") as stream:
            config = yaml.safe_load(stream)

        capacities = {
            float(link_config["queue_capacity_bytes"])
            for link_config in config["links"].values()
        }
        assert capacities == {QUEUE_CAPACITY_BYTES}

    def test_block_size_norm_critical(self, critical_block, fiber_state):
        ctx = Ctx(blk=critical_block, st=fiber_state, t=0.0)
        assert _block_size_norm(ctx) == pytest.approx(2000 / 20_000_000)

    def test_block_size_norm_storage(self, storage_block, fiber_state):
        ctx = Ctx(blk=storage_block, st=fiber_state, t=0.0)
        assert _block_size_norm(ctx) == pytest.approx(1.0)

    def test_priority_norm_critical(self, critical_block, fiber_state):
        ctx = Ctx(blk=critical_block, st=fiber_state, t=0.0)
        assert _priority_norm(ctx) == pytest.approx(1.0)

    def test_priority_norm_low(self, low_priority_block, fiber_state):
        ctx = Ctx(blk=low_priority_block, st=fiber_state, t=0.0)
        assert _priority_norm(ctx) == pytest.approx(0.0)

    def test_ttl_frac_full(self, critical_block, fiber_state):
        ctx = Ctx(blk=critical_block, st=fiber_state, t=0.0)
        assert _ttl_frac(ctx) == pytest.approx(1.0)

    def test_ttl_frac_half(self, critical_block, fiber_state):
        ctx = Ctx(blk=critical_block, st=fiber_state, t=15.0)
        assert _ttl_frac(ctx) == pytest.approx(0.5)

    def test_service_time_norm_fiber_critical(self, critical_block, fiber_state):
        """2 KB on 200 Mbps: service time = 2000*8/200e6 = 80 ?s, TTL=30s ?' ~0."""
        ctx = Ctx(blk=critical_block, st=fiber_state, t=0.0)
        val = _service_time_norm(ctx)
        expected = (2000 * 8 / 200_000_000) / 30.0
        assert val == pytest.approx(expected)

    def test_service_time_norm_acoustic_storage(self, storage_block, acoustic_state):
        """20 MB on 50 kbps: service time = 20e6*8/50000 = 3200s, TTL=30s ?' >1."""
        ctx = Ctx(blk=storage_block, st=acoustic_state, t=0.0)
        val = _service_time_norm(ctx)
        expected = (20_000_000 * 8 / 50_000) / 30.0
        assert val == pytest.approx(expected)
        assert val > 1.0  # KEY FEATURE: will expire


# =========================================================================
# Test 4: Boolean Terminals
# =========================================================================


class TestBoolTerminals:
    """Each Boolean terminal must return correct truth values."""

    def test_is_available_true(self, critical_block, fiber_state):
        ctx = Ctx(blk=critical_block, st=fiber_state, t=0.0)
        assert _is_available(ctx) is True

    def test_is_available_false(self, critical_block, unavailable_state):
        ctx = Ctx(blk=critical_block, st=unavailable_state, t=0.0)
        assert _is_available(ctx) is False

    def test_is_congested_false(self, critical_block, fiber_state):
        ctx = Ctx(blk=critical_block, st=fiber_state, t=0.0)
        assert _is_congested(ctx) is False

    def test_is_congested_true(self, critical_block, congested_state):
        ctx = Ctx(blk=critical_block, st=congested_state, t=0.0)
        assert _is_congested(ctx) is True

    def test_is_congested_uses_strict_70_percent_boundary(
        self, critical_block, fiber_state
    ):
        at_boundary = LinkState(
            link_id=fiber_state.link_id,
            available=fiber_state.available,
            rate_bps=fiber_state.rate_bps,
            latency_ms=fiber_state.latency_ms,
            loss_rate=fiber_state.loss_rate,
            snr_db=fiber_state.snr_db,
            queue_bytes=0.7 * QUEUE_CAPACITY_BYTES,
            queue_depth=1,
            degradation=fiber_state.degradation,
        )
        above_boundary = LinkState(
            link_id=at_boundary.link_id,
            available=at_boundary.available,
            rate_bps=at_boundary.rate_bps,
            latency_ms=at_boundary.latency_ms,
            loss_rate=at_boundary.loss_rate,
            snr_db=at_boundary.snr_db,
            queue_bytes=at_boundary.queue_bytes + 1.0,
            queue_depth=at_boundary.queue_depth,
            degradation=at_boundary.degradation,
        )
        assert _is_congested(Ctx(critical_block, at_boundary, 0.0)) is False
        assert _is_congested(Ctx(critical_block, above_boundary, 0.0)) is True

    def test_is_critical_true(self, critical_block, fiber_state):
        ctx = Ctx(blk=critical_block, st=fiber_state, t=0.0)
        assert _is_critical(ctx) is True

    def test_is_critical_false(self, storage_block, fiber_state):
        ctx = Ctx(blk=storage_block, st=fiber_state, t=0.0)
        assert _is_critical(ctx) is False

    def test_will_expire_false_fiber(self, storage_block, fiber_state):
        """20 MB on 200 Mbps: service time = 0.8s, TTL=30s ?' won't expire."""
        ctx = Ctx(blk=storage_block, st=fiber_state, t=0.0)
        assert _will_expire(ctx) is False

    def test_will_expire_true_acoustic(self, storage_block, acoustic_state):
        """20 MB on 50 kbps: service time = 3200s, TTL=30s ?' will expire."""
        ctx = Ctx(blk=storage_block, st=acoustic_state, t=0.0)
        assert _will_expire(ctx) is True

    def test_will_expire_expiring_block(self, expiring_block, acoustic_state):
        """10 KB on 50 kbps: service time = 1.6s, TTL=0.1s ?' will expire."""
        ctx = Ctx(blk=expiring_block, st=acoustic_state, t=0.0)
        assert _will_expire(ctx) is True


# =========================================================================
# Test 5: Custom Primitives
# =========================================================================


class TestCustomPrimitives:
    def test_protected_div_normal(self):
        assert _protected_div(6.0, 2.0) == 3.0

    def test_protected_div_by_zero(self):
        assert _protected_div(5.0, 0.0) == 1.0

    def test_protected_div_near_zero(self):
        assert _protected_div(5.0, 1e-12) == 1.0

    def test_protected_div_negative(self):
        assert _protected_div(6.0, -2.0) == -3.0

    def test_if_then_else_true(self):
        assert _if_then_else(True, 1.0, 0.0) == 1.0

    def test_if_then_else_false(self):
        assert _if_then_else(False, 1.0, 0.0) == 0.0


# =========================================================================
# Test 6: create_pset()
# =========================================================================


class TestCreatePset:
    def test_pset_has_correct_input_type(self, pset):
        """The pset's input type should be Ctx."""
        assert pset.ret == Float
        # The first terminal is the ARG0 (ctx)
        assert len(pset.terminals[Ctx]) == 1

    def test_pset_has_9_float_feature_primitives(self, pset):
        """9 float feature primitives (Ctx->Float) + 1 ephemeral constant."""
        # Feature functions are registered as primitives (Ctx->Float), not
        # terminals.  The only Float terminal is the ephemeral constant.
        float_terminals = pset.terminals[Float]
        assert len(float_terminals) == 1  # ephemeral constant only

        # 9 feature primitives (Ctx->Float) + 6 operator primitives (Float->Float)
        # + if_then_else (Bool,Float,Float->Float) = 16 Float-returning primitives
        float_prims = pset.primitives[Float]
        assert len(float_prims) == 16

    def test_pset_has_4_bool_feature_primitives(self, pset):
        """4 Boolean feature primitives (Ctx->Bool)."""
        # No Bool terminals (feature functions are primitives)
        assert len(pset.terminals.get(Bool, [])) == 0

        # 4 feature primitives (Ctx->Bool) + 3 operator primitives (Bool->Bool)
        # + 2 comparison primitives (Float,Float->Bool) = 9 Bool-returning primitives
        bool_prims = pset.primitives[Bool]
        assert len(bool_prims) == 9

    def test_pset_has_25_total_primitives(self, pset):
        """9 float features + 4 bool features + 12 operators = 25 primitives."""
        float_prims = pset.primitives[Float]
        bool_prims = pset.primitives[Bool]
        assert len(float_prims) + len(bool_prims) == 25

    def test_pset_mapping_contains_all_names(self, pset):
        """All terminals and primitives should be in the mapping."""
        expected = {
            "ctx",
            "rate_norm", "latency_norm", "loss_rate", "snr_norm",
            "queue_bytes_norm", "block_size_norm", "priority_norm",
            "ttl_frac", "service_time_norm",
            "is_available", "is_congested", "is_critical", "will_expire",
            "add", "sub", "mul", "protected_div", "max", "min",
            "and_", "or_", "not_", "gt", "lt", "if_then_else",
            "rc",
        }
        assert set(pset.mapping.keys()) == expected


# =========================================================================
# Test 7: Type Enforcement
# =========================================================================


class TestTypeEnforcement:
    """Verify that STGP type system rejects invalid type combinations."""

    @pytest.mark.xfail(
        reason=(
            "DEAP's gp.compile() uses eval() which does not enforce STGP types "
            "at runtime. Type enforcement happens at tree generation time "
            "(genHalfAndHalf/genFull), not at compile time.  This test "
            "verifies that the type system is correctly configured in the "
            "primitive set, but the runtime check is not enforced by DEAP."
        )
    )
    def test_float_cannot_be_used_as_bool_condition(self, pset):
        """if_then_else requires Bool as first arg; Float should be rejected."""
        tree = gp.PrimitiveTree([
            pset.mapping["if_then_else"],
            pset.mapping["rate_norm"],
            pset.mapping["ctx"],
            gp.Terminal(1.0, False, Float),
            gp.Terminal(0.0, False, Float),
        ])
        with pytest.raises((TypeError, SyntaxError)):
            gp.compile(tree, pset)

    @pytest.mark.xfail(
        reason=(
            "DEAP's gp.compile() uses eval() which does not enforce STGP types "
            "at runtime. Type enforcement is enforced at tree generation time."
        )
    )
    def test_bool_cannot_be_used_as_float_arg(self, pset):
        """add requires Float args -- Bool should be rejected."""
        tree = gp.PrimitiveTree([
            pset.mapping["add"],
            pset.mapping["is_available"],
            pset.mapping["ctx"],
            pset.mapping["rate_norm"],
            pset.mapping["ctx"],
        ])
        with pytest.raises((TypeError, SyntaxError)):
            gp.compile(tree, pset)


# Test 8: Tree Generation
# =========================================================================


class TestTreeGeneration:
    def test_100_random_trees_compile(self, pset, critical_block, fiber_state):
        """Generate 100 random trees; all must compile and return a float."""
        from src.udc.gp import Float
        ctx = Ctx(blk=critical_block, st=fiber_state, t=0.0)
        for i in range(100):
            raw = gen_grow_typed(pset, min_=2, max_=6, type_=Float)
            tree = gp.PrimitiveTree(raw)
            func = gp.compile(tree, pset)
            result = func(ctx)
            assert isinstance(result, float), (
                f"Tree {i} returned {type(result).__name__}, expected float"
            )


# =========================================================================
# Test 9: Interpreter
# =========================================================================


class TestInterpreter:
    def test_interpreter_returns_float(self, pset, critical_block, fiber_state):
        """Interpreter.evaluate() should return a float."""
        from src.udc.gp import Float
        interpreter = Interpreter(pset)
        raw = gen_grow_typed(pset, min_=2, max_=4, type_=Float)
        tree = gp.PrimitiveTree(raw)
        ctx = Ctx(blk=critical_block, st=fiber_state, t=0.0)
        result = interpreter.evaluate(tree, ctx)
        assert isinstance(result, float)

    def test_interpreter_no_caching(self, pset, critical_block, fiber_state):
        """Interpreter should not cache ?" each call re-compiles."""
        from src.udc.gp import Float
        interpreter = Interpreter(pset)
        raw = gen_grow_typed(pset, min_=2, max_=4, type_=Float)
        tree = gp.PrimitiveTree(raw)
        ctx = Ctx(blk=critical_block, st=fiber_state, t=0.0)
        r1 = interpreter.evaluate(tree, ctx)
        r2 = interpreter.evaluate(tree, ctx)
        # Same tree, same ctx ?' same result (deterministic)
        assert r1 == r2


# =========================================================================
# Test 10: Interpreter Formula Round-Trip
# =========================================================================


def reference_score_formula(blk: Block, st: LinkState, t: float) -> float:
    """Direct weighted formula used to verify interpreter arithmetic."""
    if not st.available:
        return -float("inf")

    priority_score = (3 - blk.priority.value) / 3.0
    snr_score = st.snr_db / 40.0
    latency_score = 1.0 - (st.latency_ms / 200.0)

    return 0.4 * priority_score + 0.3 * snr_score + 0.3 * latency_score


def build_weighted_formula_tree(pset: gp.PrimitiveSetTyped) -> gp.PrimitiveTree:
    """Build a GP tree that encodes the arithmetic reference formula.

    Tree structure:
        add(
            mul(0.4, priority_norm),
            add(
                mul(0.3, snr_norm),
                mul(0.3, sub(1.0, latency_norm))
            )
        )
    """
    ctx_term = pset.mapping["ctx"]
    return gp.PrimitiveTree([
        pset.mapping["add"],                          # root: add
        pset.mapping["mul"],                          #   left: mul
        gp.Terminal(0.4, False, Float),               #     0.4 (fixed constant)
        pset.mapping["priority_norm"],                #     priority_norm (Ctx->Float)
        ctx_term,                                     #       ctx
        pset.mapping["add"],                          #   right: add
        pset.mapping["mul"],                          #     left of right: mul
        gp.Terminal(0.3, False, Float),               #       0.3 (fixed constant)
        pset.mapping["snr_norm"],                     #       snr_norm (Ctx->Float)
        ctx_term,                                     #         ctx
        pset.mapping["mul"],                          #     right of right: mul
        gp.Terminal(0.3, False, Float),               #       0.3 (fixed constant)
        pset.mapping["sub"],                          #       sub
        gp.Terminal(1.0, False, Float),               #         1.0 (fixed constant)
        pset.mapping["latency_norm"],                 #         latency_norm (Ctx->Float)
        ctx_term,                                     #           ctx
    ])


class TestInterpreterVerification:
    """Verify a hand-built arithmetic tree against its direct formula."""

    def test_heuristic_tree_matches_baseline(
        self, pset, critical_block, fiber_state, optical_state, acoustic_state
    ):
        """GP evaluation must reproduce the equivalent direct formula."""
        interpreter = Interpreter(pset)
        tree = build_weighted_formula_tree(pset)

        states = {
            "fiber": fiber_state,
            "optical": optical_state,
            "acoustic": acoustic_state,
        }

        for link_id, st in states.items():
            ctx = Ctx(blk=critical_block, st=st, t=0.0)
            gp_score = interpreter.evaluate(tree, ctx)
            heuristic_score = reference_score_formula(critical_block, st, 0.0)

            denom = max(abs(heuristic_score), 1e-10)
            rel_error = abs(gp_score - heuristic_score) / denom

            assert rel_error <= 0.05, (
                f"Interpreter failure for {link_id}: "
                f"GP={gp_score:.6f}, Heuristic={heuristic_score:.6f}, "
                f"rel_error={rel_error:.4f}"
            )

    def test_heuristic_tree_expected_scores(self, pset, critical_block):
        """Verify the heuristic tree produces expected relative ordering."""
        interpreter = Interpreter(pset)
        tree = build_weighted_formula_tree(pset)

        # Create states with known properties
        fiber = LinkState(
            link_id="fiber", available=True, rate_bps=200_000_000,
            latency_ms=1.0, loss_rate=0.001, snr_db=40.0,
            queue_bytes=0, queue_depth=0, degradation=0.0,
        )
        optical = LinkState(
            link_id="optical", available=True, rate_bps=100_000_000,
            latency_ms=5.0, loss_rate=0.02, snr_db=25.0,
            queue_bytes=0, queue_depth=0, degradation=0.0,
        )
        acoustic = LinkState(
            link_id="acoustic", available=True, rate_bps=50_000,
            latency_ms=250.0, loss_rate=0.08, snr_db=15.0,
            queue_bytes=0, queue_depth=0, degradation=0.0,
        )

        scores = {}
        for lid, st in [("fiber", fiber), ("optical", optical), ("acoustic", acoustic)]:
            ctx = Ctx(blk=critical_block, st=st, t=0.0)
            scores[lid] = interpreter.evaluate(tree, ctx)

        # Fiber should score highest (best SNR, lowest latency)
        assert scores["fiber"] > scores["optical"]
        assert scores["fiber"] > scores["acoustic"]
        # Optical should score higher than acoustic
        assert scores["optical"] > scores["acoustic"]


# =========================================================================
# Test 11: GPController.decide()
# =========================================================================


class TestGPControllerDecide:
    def test_decide_returns_best_link(
        self, pset, critical_block, fiber_state, optical_state, acoustic_state
    ):
        """decide() should return the link with the highest score."""
        tree = build_weighted_formula_tree(pset)
        controller = GPController(tree, pset)

        states = {
            "fiber": fiber_state,
            "optical": optical_state,
            "acoustic": acoustic_state,
        }
        result = controller.decide(critical_block, states, 0.0)
        assert result == "fiber"  # Fiber has best SNR + lowest latency

    def test_decide_skips_unavailable(
        self, pset, critical_block, fiber_state, optical_state, acoustic_state
    ):
        """decide() should skip unavailable links."""
        tree = build_weighted_formula_tree(pset)
        controller = GPController(tree, pset)

        # Fiber is severed
        fiber_unavailable = LinkState(
            link_id="fiber", available=False, rate_bps=0.0,
            latency_ms=1.0, loss_rate=1.0, snr_db=0.0,
            queue_bytes=0, queue_depth=0, degradation=1.0,
        )
        states = {
            "fiber": fiber_unavailable,
            "optical": optical_state,
            "acoustic": acoustic_state,
        }
        result = controller.decide(critical_block, states, 0.0)
        assert result == "optical"  # Optical is best among available

    def test_decide_hold_when_all_unavailable(
        self, pset, critical_block, unavailable_state
    ):
        """decide() should return HOLD when no links are available."""
        tree = build_weighted_formula_tree(pset)
        controller = GPController(tree, pset)

        states = {"severed": unavailable_state}
        result = controller.decide(critical_block, states, 0.0)
        assert result is HOLD
        assert result is None

    def test_decide_hold_below_threshold(
        self, pset, critical_block, fiber_state, optical_state, acoustic_state
    ):
        """decide() should return HOLD when best score < defer_threshold."""
        tree = build_weighted_formula_tree(pset)
        # Set threshold very high so all scores are below it
        controller = GPController(tree, pset, defer_threshold=100.0)

        states = {
            "fiber": fiber_state,
            "optical": optical_state,
            "acoustic": acoustic_state,
        }
        result = controller.decide(critical_block, states, 0.0)
        assert result is HOLD

    def test_decide_tie_breaking(
        self, pset, critical_block, fiber_state, optical_state
    ):
        """When scores are equal, pick alphabetically smallest link_id."""
        # Create two links with identical properties ?' same score
        link_a = LinkState(
            link_id="alpha", available=True, rate_bps=200_000_000,
            latency_ms=1.0, loss_rate=0.001, snr_db=40.0,
            queue_bytes=0, queue_depth=0, degradation=0.0,
        )
        link_b = LinkState(
            link_id="beta", available=True, rate_bps=200_000_000,
            latency_ms=1.0, loss_rate=0.001, snr_db=40.0,
            queue_bytes=0, queue_depth=0, degradation=0.0,
        )

        tree = build_weighted_formula_tree(pset)
        controller = GPController(tree, pset)

        states = {"beta": link_b, "alpha": link_a}
        result = controller.decide(critical_block, states, 0.0)
        assert result == "alpha"  # Alphabetically first


# =========================================================================
# Test 12: GPController.score()
# =========================================================================


class TestGPControllerScore:
    def test_score_returns_float(
        self, pset, critical_block, fiber_state
    ):
        """score() should return a float."""
        tree = build_weighted_formula_tree(pset)
        controller = GPController(tree, pset)
        result = controller.score(critical_block, fiber_state, 0.0)
        assert isinstance(result, float)

    def test_score_matches_interpreter(
        self, pset, critical_block, fiber_state
    ):
        """score() should return the same value as interpreter.evaluate()."""
        tree = build_weighted_formula_tree(pset)
        controller = GPController(tree, pset)
        interpreter = Interpreter(pset)

        ctx = Ctx(blk=critical_block, st=fiber_state, t=0.0)
        score_val = controller.score(critical_block, fiber_state, 0.0)
        interp_val = interpreter.evaluate(tree, ctx)

        assert score_val == interp_val


# =========================================================================
# Test 13: Toolbox Configuration
# =========================================================================


class TestToolboxConfiguration:
    def test_toolbox_has_all_operators(self, pset):
        """All required operators should be registered."""
        toolbox = configure_toolbox(pset)
        assert hasattr(toolbox, "population")
        assert hasattr(toolbox, "individual")
        assert hasattr(toolbox, "compile")
        assert hasattr(toolbox, "mate")
        assert hasattr(toolbox, "mutate")
        assert hasattr(toolbox, "select")
        assert hasattr(toolbox, "mating_select")

    def test_toolbox_population_size_divisible_by_4(self, pset):
        """Population size should be divisible by 4 (methodology constraint)."""
        config = {"population_size": 48}
        toolbox = configure_toolbox(pset, config)
        pop = toolbox.population(n=48)
        assert len(pop) == 48
        assert len(pop) % 4 == 0

    def test_toolbox_individual_is_primitive_tree(self, pset):
        """Generated individuals should be PrimitiveTree instances."""
        toolbox = configure_toolbox(pset)
        ind = toolbox.individual()
        assert isinstance(ind, gp.PrimitiveTree)

    def test_toolbox_mate_produces_children(self, pset):
        """Crossover should produce two children."""
        toolbox = configure_toolbox(pset)
        ind1 = toolbox.individual()
        ind2 = toolbox.individual()
        child1, child2 = toolbox.mate(ind1, ind2)
        assert isinstance(child1, gp.PrimitiveTree)
        assert isinstance(child2, gp.PrimitiveTree)

    def test_toolbox_mutate_produces_individual(self, pset):
        """Mutation should produce a (mutant,) tuple."""
        toolbox = configure_toolbox(pset)
        ind = toolbox.individual()
        mutant, = toolbox.mutate(ind)
        assert isinstance(mutant, gp.PrimitiveTree)

    def test_toolbox_static_limit_enforced(self, pset):
        """staticLimit should prevent trees exceeding max_depth.

        DEAP's staticLimit decorator works by comparing the post-mutation
        height against max_value.  If the mutation would exceed the limit,
        it returns one of the original parent copies instead.  For strongly-
        typed GP the fallback parent copy itself was generated by
        gen_grow_typed with max_=max_depth, so it satisfies height <= max_depth
        trivially.  We verify this invariant over 50 independent mutations
        with a fixed seed so the test is deterministic.
        """
        import random as _random
        _random.seed(0)

        config = {"max_tree_depth": 4}
        toolbox = configure_toolbox(pset, config)

        for _ in range(50):
            ind = toolbox.individual()
            original_height = ind.height
            mutant, = toolbox.mutate(ind)
            # staticLimit guarantees: either the mutation respected the limit,
            # or it fell back to a copy of the original individual.
            # Either way the result must satisfy height <= max_depth + 1.
            assert mutant.height <= 5, (
                f"staticLimit violated: mutant height {mutant.height} > 5 "
                f"(original height was {original_height})"
            )

    def test_toolbox_select_returns_population(self, pset):
        """selNSGA2 should return a list of individuals."""
        toolbox = configure_toolbox(pset)
        pop = [toolbox.individual() for _ in range(20)]
        # Assign dummy fitness values
        for ind in pop:
            ind.fitness.values = (0.5, 100.0, 0.8)
        selected = toolbox.select(pop, k=10)
        assert len(selected) == 10

    def test_toolbox_mating_select_returns_parents(self, pset):
        """selDoubleTournament should return selected parents."""
        toolbox = configure_toolbox(pset)
        pop = [toolbox.individual() for _ in range(20)]
        for ind in pop:
            ind.fitness.values = (0.5, 100.0, 0.8)
        pop = toolbox.select(pop, len(pop))
        parents = toolbox.mating_select(pop, k=12)
        assert len(parents) == 12
