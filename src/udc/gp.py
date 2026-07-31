"""gp.py
Strongly-typed Genetic Programming (GP) primitives, tree interpreter, and GPController.

Aligned with Methodology §6.1 (Primitive set) and §4.2 (Per-link scoring model).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import random
from typing import Any, Callable, Dict, Optional, Tuple

import deap.gp as gp
from deap import base, creator, tools

from .contract import Block, Controller, HOLD, LinkState, Priority


@dataclass(frozen=True)
class EvaluationContext:
    """Context passed to GP tree terminals during evaluation of a (Block, LinkState, t) tuple."""
    blk: Block
    state: LinkState
    t: float


# Protected primitives
def protected_div(left: float, right: float) -> float:
    """Protected division avoiding DivisionByZero."""
    try:
        if abs(right) < 1e-9:
            return 1.0
        return left / right
    except (ZeroDivisionError, OverflowError):
        return 1.0


def max_val(a: float, b: float) -> float:
    return max(a, b)


def min_val(a: float, b: float) -> float:
    return min(a, b)


def if_then_else(cond: bool, out1: float, out2: float) -> float:
    return out1 if cond else out2


def and_op(a: bool, b: bool) -> bool:
    return a and b


def or_op(a: bool, b: bool) -> bool:
    return a or b


def not_op(a: bool) -> bool:
    return not a


def gt_op(a: float, b: float) -> bool:
    return a > b


def lt_op(a: float, b: float) -> bool:
    return a < b


def add_op(a: float, b: float) -> float:
    return a + b


def sub_op(a: float, b: float) -> float:
    return a - b


def mul_op(a: float, b: float) -> float:
    return a * b


class GPPrimitiveSet:
    """Constructs and manages the DEAP PrimitiveSetTyped for UDC policy evolution."""

    def __init__(self):
        # Define PrimitiveSetTyped with output type float
        # Input types: 1 EvaluationContext parameter
        self.pset = gp.PrimitiveSetTyped("MAIN", [EvaluationContext], float)
        self._register_primitives()

    def _register_primitives(self):
        pset = self.pset
        # Terminals -> float extracted from EvaluationContext ctx
        pset.addTerminal(lambda ctx: ctx.state.rate_bps / 200e6, float, name="rate_norm")
        pset.addTerminal(lambda ctx: ctx.state.latency_ms / 200.0, float, name="latency_norm")
        pset.addTerminal(lambda ctx: ctx.state.loss_rate, float, name="loss_rate")
        pset.addTerminal(lambda ctx: ctx.state.snr_db / 40.0, float, name="snr_norm")
        pset.addTerminal(lambda ctx: ctx.state.queue_bytes / 20e6, float, name="queue_bytes_norm")
        pset.addTerminal(lambda ctx: ctx.blk.size_bytes / 20e6, float, name="block_size_norm")
        pset.addTerminal(lambda ctx: (3 - int(ctx.blk.priority)) / 3.0, float, name="priority_norm")

        def _ttl_frac(ctx: EvaluationContext) -> float:
            ttl_rem = max(0.0, ctx.blk.deadline - ctx.t)
            return ttl_rem / max(0.1, ctx.blk.ttl_s)

        pset.addTerminal(_ttl_frac, float, name="ttl_frac")

        def _service_time_norm(ctx: EvaluationContext) -> float:
            ttl_rem = max(0.001, ctx.blk.deadline - ctx.t)
            if ctx.state.rate_bps <= 0:
                return 10.0
            serv_time = (ctx.blk.size_bytes * 8.0) / ctx.state.rate_bps
            return serv_time / ttl_rem

        pset.addTerminal(_service_time_norm, float, name="service_time_norm")

        # Ephemeral float constants in [-1, 1]
        pset.addEphemeralConstant("rand101", lambda: random.uniform(-1.0, 1.0), float)

        # Terminals -> bool
        pset.addTerminal(lambda ctx: ctx.state.available, bool, name="is_available")
        pset.addTerminal(lambda ctx: ctx.state.queue_bytes > 0.7 * 20e6 or ctx.state.queue_depth > 0, bool, name="is_congested")
        pset.addTerminal(lambda ctx: ctx.blk.priority == Priority.CRITICAL, bool, name="is_critical")

        def _will_expire(ctx: EvaluationContext) -> bool:
            ttl_rem = max(0.0, ctx.blk.deadline - ctx.t)
            if ctx.state.rate_bps <= 0:
                return True
            serv_time = (ctx.blk.size_bytes * 8.0) / ctx.state.rate_bps
            return serv_time > ttl_rem

        pset.addTerminal(_will_expire, bool, name="will_expire")

        # Primitives: float, float -> float
        pset.addPrimitive(add_op, [float, float], float, name="add")
        pset.addPrimitive(sub_op, [float, float], float, name="sub")
        pset.addPrimitive(mul_op, [float, float], float, name="mul")
        pset.addPrimitive(protected_div, [float, float], float, name="protected_div")
        pset.addPrimitive(max_val, [float, float], float, name="max")
        pset.addPrimitive(min_val, [float, float], float, name="min")

        # Primitives: bool, bool -> bool
        pset.addPrimitive(and_op, [bool, bool], bool, name="and_")
        pset.addPrimitive(or_op, [bool, bool], bool, name="or_")
        pset.addPrimitive(not_op, [bool], bool, name="not_")

        # Primitives: float, float -> bool
        pset.addPrimitive(gt_op, [float, float], bool, name="gt")
        pset.addPrimitive(lt_op, [float, float], bool, name="lt")

        # Primitives: bool, float, float -> float
        pset.addPrimitive(if_then_else, [bool, float, float], float, name="if_then_else")


class GPInterpreter:
    """Evaluates a DEAP GP individual tree against an EvaluationContext."""

    def __init__(self, pset: gp.PrimitiveSetTyped):
        self.pset = pset

    def evaluate(self, tree: gp.PrimitiveTree, ctx: EvaluationContext) -> float:
        """Compiles and runs the GP tree on context ctx."""
        try:
            func = gp.compile(tree, self.pset)
            val = func(ctx)
            if math.isnan(val) or math.isinf(val):
                return -1e6
            return float(val)
        except Exception:
            return -1e6


class GPController(Controller):
    """GP-evolved link and data-priority controller implementing Controller protocol.

    Uses per-link scoring model (Methodology §4.2):
    Evaluates the evolved symbolic tree on each available link.
    """

    def __init__(
        self,
        tree: gp.PrimitiveTree,
        pset: gp.PrimitiveSetTyped,
        defer_threshold: float = 0.0,
    ):
        self.tree = tree
        self.pset = pset
        self.interpreter = GPInterpreter(pset)
        self.defer_threshold = defer_threshold

    def decide(
        self, blk: Block, states: Dict[str, LinkState], t: float
    ) -> Optional[str]:
        scores: Dict[str, float] = {}
        for lid, st in states.items():
            if st.available:
                ctx = EvaluationContext(blk=blk, state=st, t=t)
                scores[lid] = self.interpreter.evaluate(self.tree, ctx)

        if not scores:
            return HOLD

        best = max(scores, key=scores.get)
        return best if scores[best] >= self.defer_threshold else HOLD

    def score(self, blk: Block, state: LinkState, t: float) -> float:
        """Service-order key inside each link queue (Methodology §4.2)."""
        ctx = EvaluationContext(blk=blk, state=state, t=t)
        return self.interpreter.evaluate(self.tree, ctx)
