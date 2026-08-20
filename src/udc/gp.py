"""Strongly Typed Genetic Programming engine for UDC link scoring.

Implements the complete STGP primitive set from Methodology §6.1, including:
- 9 floating-point terminals (normalised link/block features)
- 4 Boolean terminals (link/block conditions)
- 12 primitive functions (arithmetic, logical, comparison, branching)
- Interpreter (tree compilation and evaluation)
- GPController (implements the Controller protocol from contract.py)
- DEAP toolbox configuration for NSGA-II evolution

References
----------
- Methodology §6.1 — primitive set specification
- Methodology §4.1 — per-link scoring model
- Methodology §6.3 — evolution configuration
- contract.py — Block, LinkState, Priority, Controller, HOLD
"""

from __future__ import annotations

import operator
import random
from dataclasses import dataclass
from functools import partial
from typing import Callable, Optional

from deap import base, creator, gp, tools

from src.udc.contract import Block, HOLD, LinkState, Priority

# Supervisor-approved and frozen after corrected G1 (2026-08-13).
# LinkState intentionally remains the frozen contract and therefore does not
# carry queue capacity.  All three configured links use this same capacity.
QUEUE_CAPACITY_BYTES = 64_000_000.0

# ===========================================================================
# Phase 1: Marker Types (no inheritance relationship — avoids bool-is-int)
# ===========================================================================


class Float:
    """Return type of all arithmetic primitives and the tree root.

    A custom marker type with no inheritance relationship to ``Bool``.
    This prevents Python's ``bool``-is-subclass-of-``int`` problem from
    silently accepting a ``Bool`` where a ``Float`` is expected in the
    strongly-typed primitive set.
    """

    pass


class Bool:
    """Return type of Boolean terminals and logical primitives.

    A custom marker type with no inheritance relationship to ``Float``.
    See :class:`Float` for the rationale.
    """

    pass


# ===========================================================================
# Phase 1: Context Dataclass
# ===========================================================================


@dataclass(frozen=True)
class Ctx:
    """Bundles block and link state into a single object for tree evaluation.

    Every terminal function receives a ``Ctx`` and extracts the fields it
    needs.  This keeps primitive signatures clean (single argument) and
    avoids the DEAP limitation that all primitives must accept the same
    number of arguments.

    Attributes
    ----------
    blk : Block
        The block awaiting a routing decision (§2.2).
    st : LinkState
        Effective state of the link under consideration (§5).
    t : float
        Current simulation time (seconds).
    """

    blk: Block
    st: LinkState
    t: float


# ===========================================================================
# Phase 1: Floating-Point Terminal Functions (9)
# ===========================================================================
# Each terminal is a function (Ctx) -> Float that extracts and normalises
# one field from the Block or LinkState.  Normalisation maps raw values
# spanning orders of magnitude into comparable [0, 1]-ish ranges.


def _rate_norm(ctx: Ctx) -> Float:
    """Normalised effective bandwidth: ``rate_bps / 200_000_000``.

    Maps the 50 kbps–200 Mbps range to approximately [0, 1].
    """
    return ctx.st.rate_bps / 200_000_000.0


def _latency_norm(ctx: Ctx) -> Float:
    """Normalised one-way latency: ``latency_ms / 200.0``.

    Maps the ~1 ms (fiber) to ~250 ms (acoustic) range to [0, ~1.25].
    The methodology specifies 200.0 as the divisor.
    """
    return ctx.st.latency_ms / 200.0


def _loss_rate(ctx: Ctx) -> Float:
    """Effective packet loss probability (already in [0, 1]).

    No additional normalisation needed — the field is already dimensionless.
    """
    return ctx.st.loss_rate


def _snr_norm(ctx: Ctx) -> Float:
    """Normalised signal-to-noise ratio: ``snr_db / 40.0``.

    Maps the 0 dB (jammed) to 40 dB (fiber) range to [0, 1].
    """
    return ctx.st.snr_db / 40.0


def _queue_bytes_norm(ctx: Ctx) -> Float:
    """Normalised queue occupancy: ``queue_bytes / queue_capacity``.

    Corrected G1 froze every link queue at 64 MB. Normalising by that capacity
    maps an empty/full queue to 0/1 and keeps this terminal consistent with
    the simulator and the Static Priority Heuristic.
    """
    return ctx.st.queue_bytes / QUEUE_CAPACITY_BYTES


def _block_size_norm(ctx: Ctx) -> Float:
    """Normalised block size: ``size_bytes / 20_000_000``.

    Maps the 2 KB (EMERGENCY) to 20 MB (STORAGE) range to [0, 1].
    """
    return ctx.blk.size_bytes / 20_000_000.0


def _priority_norm(ctx: Ctx) -> Float:
    """Normalised block priority: ``(3 - priority.value) / 3.0``.

    Inverts the 0–3 scale so that CRITICAL=1.0 and LOW=0.0.
    Higher values mean more important blocks.
    """
    return (3 - ctx.blk.priority.value) / 3.0


def _ttl_frac(ctx: Ctx) -> Float:
    """Fraction of time-to-live remaining: ``(deadline - t) / ttl_s``.

    Uses the contract's ``Block.deadline`` field directly.  A value near 0
    means the block is about to expire; a value near 1 means it just arrived.
    Guarded against division by zero with ``max(ttl_s, 1e-10)``.
    """
    remaining = ctx.blk.deadline - ctx.t
    return remaining / max(ctx.blk.ttl_s, 1e-10)


def _service_time_norm(ctx: Ctx) -> Float:
    """Normalised serialisation time relative to remaining TTL.

    Formula: ``(size_bytes * 8 / max(rate_bps, 1.0)) / max(deadline - t, 1e-10)``

    This is the methodology's KEY FEATURE (§6.1).  It tells the GP whether
    the block can physically be transmitted before its deadline on this link.
    Values > 1.0 mean the block will expire before transmission completes.
    """
    remaining = ctx.blk.deadline - ctx.t
    service_time = (ctx.blk.size_bytes * 8) / max(ctx.st.rate_bps, 1.0)
    return service_time / max(remaining, 1e-10)


# ===========================================================================
# Phase 1: Boolean Terminal Functions (4)
# ===========================================================================
# Each terminal is a function (Ctx) -> Bool.


def _is_available(ctx: Ctx) -> Bool:
    """Whether the link is operational.

    A severed or zero-rate link cannot transmit.  This is a hard constraint.
    """
    return ctx.st.available


def _is_congested(ctx: Ctx) -> Bool:
    """Whether the link queue is near overflow.

    True when queue occupancy exceeds 70% of the frozen 64 MB capacity.
    This matches the methodology's ``queue_bytes > 0.7 * capacity`` definition.
    """
    return ctx.st.queue_bytes > 0.7 * QUEUE_CAPACITY_BYTES


def _is_critical(ctx: Ctx) -> Bool:
    """Whether the block has CRITICAL priority (EMERGENCY type).

    Critical blocks must be delivered at all costs.
    """
    return ctx.blk.priority == Priority.CRITICAL


def _will_expire(ctx: Ctx) -> Bool:
    """Whether the block will expire before transmission completes on this link.

    Compares remaining TTL against the serialisation time.  If the block
    cannot be physically transmitted before its deadline, routing to this
    link is pointless.
    """
    remaining = ctx.blk.deadline - ctx.t
    transmission_time = (ctx.blk.size_bytes * 8) / max(ctx.st.rate_bps, 1.0)
    return remaining < transmission_time


# ===========================================================================
# Phase 1: Custom Primitive Functions (2)
# ===========================================================================
# These are the only primitives that cannot be directly mapped to Python
# builtins or operator functions.


def _protected_div(a: float, b: float) -> float:
    """Safe division: returns ``a / b`` if ``|b| > 1e-10``, else ``1.0``.

    Prevents division-by-zero errors that would crash tree evaluation.
    """
    return a / b if abs(b) > 1e-10 else 1.0


def _if_then_else(cond: bool, true_val: float, false_val: float) -> float:
    """Branching primitive: returns ``true_val`` if ``cond`` else ``false_val``.

    The type system guarantees ``cond`` is always a ``Bool`` — see §7 of
    the implementation plan for the detailed explanation.
    """
    return true_val if cond else false_val


# ===========================================================================
# Phase 1: create_pset() — Build the Strongly Typed Primitive Set
# ===========================================================================


def create_pset() -> gp.PrimitiveSetTyped:
    """Build and return the strongly-typed primitive set.

    Registers all 9 float feature primitives (Ctx->Float), 4 bool feature
    primitives (Ctx->Bool), 12 operator primitives, and ephemeral constants
    in [-1, 1].

    Feature functions are registered as **primitives** (arity 1, Ctx->T)
    rather than symbolic terminals.  This ensures ``gp.compile`` generates
    code like ``rate_norm(ctx)`` instead of just ``rate_norm`` (which would
    return the function object, not its result).

    Returns
    -------
    gp.PrimitiveSetTyped
        The configured primitive set with input type ``Ctx`` and return
        type ``Float``.
    """
    pset = gp.PrimitiveSetTyped("main", [Ctx], Float)
    pset.renameArguments(**{"ARG0": "ctx"})

    # -- 9 floating-point feature primitives (Ctx -> Float) -----------------
    pset.addPrimitive(_rate_norm, [Ctx], Float, name="rate_norm")
    pset.addPrimitive(_latency_norm, [Ctx], Float, name="latency_norm")
    pset.addPrimitive(_loss_rate, [Ctx], Float, name="loss_rate")
    pset.addPrimitive(_snr_norm, [Ctx], Float, name="snr_norm")
    pset.addPrimitive(_queue_bytes_norm, [Ctx], Float, name="queue_bytes_norm")
    pset.addPrimitive(_block_size_norm, [Ctx], Float, name="block_size_norm")
    pset.addPrimitive(_priority_norm, [Ctx], Float, name="priority_norm")
    pset.addPrimitive(_ttl_frac, [Ctx], Float, name="ttl_frac")
    pset.addPrimitive(_service_time_norm, [Ctx], Float, name="service_time_norm")

    # -- 4 bool feature primitives (Ctx -> Bool) --
    pset.addPrimitive(_is_available, [Ctx], Bool, name="is_available")
    pset.addPrimitive(_is_congested, [Ctx], Bool, name="is_congested")
    pset.addPrimitive(_is_critical, [Ctx], Bool, name="is_critical")
    pset.addPrimitive(_will_expire, [Ctx], Bool, name="will_expire")

    # -- 12 operator primitives --
    pset.addPrimitive(operator.add, [Float, Float], Float, name="add")
    pset.addPrimitive(operator.sub, [Float, Float], Float, name="sub")
    pset.addPrimitive(operator.mul, [Float, Float], Float, name="mul")
    pset.addPrimitive(_protected_div, [Float, Float], Float, name="protected_div")
    pset.addPrimitive(max, [Float, Float], Float, name="max")
    pset.addPrimitive(min, [Float, Float], Float, name="min")
    pset.addPrimitive(operator.and_, [Bool, Bool], Bool, name="and_")
    pset.addPrimitive(operator.or_, [Bool, Bool], Bool, name="or_")
    pset.addPrimitive(operator.not_, [Bool], Bool, name="not_")
    pset.addPrimitive(operator.gt, [Float, Float], Bool, name="gt")
    pset.addPrimitive(operator.lt, [Float, Float], Bool, name="lt")
    pset.addPrimitive(_if_then_else, [Bool, Float, Float], Float, name="if_then_else")

    # -- Ephemeral constants: random float in [-1, 1] --
    pset.addEphemeralConstant("rc", partial(random.uniform, -1.0, 1.0), Float)

    return pset


def build_handwritten_static_priority_tree(
    pset: gp.PrimitiveSetTyped,
) -> gp.PrimitiveTree:
    """Build the methodology section 10.4 interpreter-gate tree.

    The tree uses only the published section 6.1 primitives and constants in
    the allowed [-1, 1] range.  It encodes the routing logic of section 7.1:

    * CRITICAL prefers fiber, then optical, then acoustic via ``rate_norm``.
    * HIGH prefers uncongested fiber, then optical, then acoustic.
    * MEDIUM/LOW choose the least-loaded fiber/optical link, using acoustic
      only when neither faster link is available.
    * ``GPController`` supplies R1 (HOLD when no link is available).

    A priority-dependent base term preserves CRITICAL > HIGH > MEDIUM > LOW
    service ordering.  A 0.01 routing term is too small to reverse that order
    but is sufficient to distinguish candidate links for ``decide()``.

    This is a fixed verification tree, not an extra evolutionary primitive or
    a replacement baseline.
    """

    ctx = [pset.mapping["ctx"]]

    def constant(value: float) -> list:
        if not -1.0 <= value <= 1.0:
            raise ValueError("handwritten-tree constants must be in [-1, 1]")
        return [gp.Terminal(value, False, Float)]

    def primitive(name: str, *children: list) -> list:
        nodes = [pset.mapping[name]]
        for child in children:
            nodes.extend(child)
        return nodes

    def feature(name: str) -> list:
        return primitive(name, ctx)

    priority = feature("priority_norm")
    queue = feature("queue_bytes_norm")
    critical = feature("is_critical")
    congested = feature("is_congested")

    # 1 + priority_norm preserves the heuristic's four priority levels for
    # queue service while keeping the complete score positive (no accidental
    # HOLD at the controller's zero defer threshold).
    service_order = primitive("add", constant(1.0), priority)

    is_high = primitive("gt", feature("priority_norm"), constant(0.5))
    is_fiber = primitive("gt", feature("rate_norm"), constant(0.75))
    is_optical_or_faster = primitive(
        "gt", feature("rate_norm"), constant(0.1)
    )
    # Stable per-modality ranks avoid allowing small Gaussian rate changes to
    # reorder equal-priority blocks inside one queue. The thresholds remain
    # separated under all five frozen scenario degradations.
    link_preference = primitive(
        "if_then_else",
        is_fiber,
        constant(1.0),
        primitive(
            "if_then_else",
            is_optical_or_faster,
            constant(0.5),
            constant(0.0),
        ),
    )
    congested_fiber = primitive("and_", is_fiber, congested)
    high_route = primitive(
        "if_then_else",
        congested_fiber,
        constant(-1.0),
        link_preference,
    )

    is_acoustic = primitive("lt", feature("rate_norm"), constant(0.1))
    least_loaded_fast_link = primitive(
        "sub", constant(1.0), feature("queue_bytes_norm")
    )
    medium_low_route = primitive(
        "if_then_else",
        is_acoustic,
        constant(-1.0),
        least_loaded_fast_link,
    )

    routing = primitive(
        "if_then_else",
        critical,
        link_preference,
        primitive(
            "if_then_else",
            is_high,
            high_route,
            medium_low_route,
        ),
    )
    expression = primitive(
        "add",
        service_order,
        primitive("mul", constant(0.01), routing),
    )
    return gp.PrimitiveTree(expression)


# ===========================================================================
# Custom Tree Generation (handles Ctx as a leaf type)
# ===========================================================================
# DEAP's built-in genHalfAndHalf / genGrow fail when a type (Ctx) has
# terminals but no primitives returning it.  Our custom generator forces
# Ctx-typed nodes to always be terminals (ARG0), since Ctx is a leaf type.


def gen_grow_typed(
    pset: gp.PrimitiveSetTyped,
    min_: int,
    max_: int,
    type_: type | None = None,
) -> list:
    """Generate a GP tree respecting the Ctx leaf-type constraint.

    A custom ``genGrow`` variant that forces ``Ctx``-typed nodes to always
    be terminals (ARG0).  This is necessary because ``Ctx`` has terminals
    (the input argument) but no primitives returning it, so DEAP's standard
    generators would raise ``IndexError`` when trying to expand a Ctx-typed
    node at a non-terminal depth.

    Parameters
    ----------
    pset : gp.PrimitiveSetTyped
        The strongly-typed primitive set.
    min_ : int
        Minimum tree height.
    max_ : int
        Maximum tree height.
    type_ : type, optional
        The return type of the tree.  Defaults to ``pset.ret``.

    Returns
    -------
    list
        A list of primitives and terminals (depth-first order) suitable
        for ``gp.PrimitiveTree``.
    """
    if type_ is None:
        type_ = pset.ret
    expr: list = []
    height = random.randint(min_, max_)
    stack: list[tuple[int, type]] = [(0, type_)]
    while len(stack) != 0:
        depth, type_ = stack.pop()
        # Force Ctx-typed nodes to be terminals (Ctx is a leaf type with no
        # primitives returning it).  Otherwise use the standard genGrow
        # condition: terminate at max depth or randomly (terminalRatio).
        has_terminals = len(pset.terminals.get(type_, [])) > 0
        has_primitives = len(pset.primitives.get(type_, [])) > 0
        # At or beyond max height: force a terminal if one exists.
        # If no direct terminal exists for this type (e.g. Float or Bool at
        # max depth), pick the shallowest available primitive — a feature
        # primitive of arity 1 that takes a single Ctx argument.  This adds
        # exactly one more node (the Ctx terminal) and terminates cleanly,
        # bounding the tree to max_ + 1 levels at worst (the +1 is the Ctx
        # leaf, which is not counted in `height` since it is a terminal).
        force_terminal = (
            type_ is Ctx
            or (depth >= height and has_terminals)
            or (depth >= min_ and has_terminals
                and random.random() < pset.terminalRatio)
        )
        if force_terminal and has_terminals:
            term = random.choice(pset.terminals[type_])
            if isinstance(term, gp.MetaEphemeral):
                term = term()
            expr.append(term)
        elif has_primitives:
            if depth >= height:
                # No direct terminal exists for this type at max depth.
                # Prefer a unary primitive (arity-1) that takes only Ctx,
                # so it terminates in one more node.  This is the only safe
                # choice that keeps the tree bounded.
                unary = [
                    p for p in pset.primitives[type_]
                    if len(p.args) == 1 and p.args[0] is Ctx
                ]
                prim = random.choice(unary if unary else pset.primitives[type_])
            else:
                prim = random.choice(pset.primitives[type_])
            expr.append(prim)
            for arg in reversed(prim.args):
                stack.append((depth + 1, arg))
        else:
            raise IndexError(
                f"No terminals or primitives available for type {type_} "
                f"at depth {depth} (height {height})"
            )
    return expr


# ===========================================================================
# Phase 2: Interpreter — Compile and Evaluate GP Trees
# ===========================================================================


class Interpreter:
    """Compile and evaluate a GP tree given a ``Ctx``.

    Uses ``deap.gp.compile()`` to convert the tree into a callable Python
    function.  **No caching** is performed because DEAP's ``mutUniform``
    mutates trees in place — ``id(tree)``-based caching would return stale
    compiled functions.  Re-compilation is cheap for small trees (max depth 6).

    Parameters
    ----------
    pset : gp.PrimitiveSetTyped
        The primitive set used to compile trees.
    """

    def __init__(self, pset: gp.PrimitiveSetTyped) -> None:
        self.pset = pset

    def evaluate(self, tree: gp.PrimitiveTree, ctx: Ctx) -> float:
        """Compile and evaluate a GP tree.

        Parameters
        ----------
        tree : gp.PrimitiveTree
            The GP tree to evaluate.
        ctx : Ctx
            The context bundle (block + link state + time).

        Returns
        -------
        float
            The link score produced by the tree.
        """
        func: Callable[[Ctx], float] = gp.compile(tree, self.pset)
        return float(func(ctx))


# ===========================================================================
# Phase 2: GPController — Implements the Controller Protocol
# ===========================================================================


class GPController:
    """GP-evolved controller implementing the ``Controller`` protocol.

    The GP tree is a scoring function, not a link selector.  The same tree
    works on 3 links or 30 without retraining (§4.2).  The score is reused
    as the priority-queue key inside each link's service queue.

    Parameters
    ----------
    tree : gp.PrimitiveTree
        The evolved GP tree (the policy).
    pset : gp.PrimitiveSetTyped
        The primitive set used to compile the tree.
    defer_threshold : float, optional
        Minimum score required to route a block.  Scores below this
        threshold result in ``HOLD``.  Default is 0.0.
    """

    def __init__(
        self,
        tree: gp.PrimitiveTree,
        pset: gp.PrimitiveSetTyped,
        defer_threshold: float = 0.0,
    ) -> None:
        self.tree = tree
        self.interpreter = Interpreter(pset)
        self.defer_threshold = defer_threshold

    def decide(
        self,
        blk: Block,
        states: dict[str, LinkState],
        t: float,
    ) -> Optional[str]:
        """Choose a link for ``blk`` at time ``t``.

        1. Filter to only available links.
        2. Evaluate the GP tree for each available link.
        3. If no available links, return ``HOLD``.
        4. If the best score is below ``defer_threshold``, return ``HOLD``.
        5. Return the link_id with the highest score.
        6. Tie-breaking: if multiple links share the max score, pick the
           alphabetically smallest link_id (deterministic).

        Parameters
        ----------
        blk : Block
            The block awaiting a routing decision.
        states : dict[str, LinkState]
            Current effective state of every link, keyed by link_name.
        t : float
            Current simulation time (seconds).

        Returns
        -------
        Optional[str]
            A link_name to route to, or ``HOLD`` (``None``) to defer.
        """
        available = {lid: st for lid, st in states.items() if st.available}
        if not available:
            return HOLD

        scores: dict[str, float] = {}
        for lid, st in available.items():
            ctx = Ctx(blk=blk, st=st, t=t)
            scores[lid] = self.interpreter.evaluate(self.tree, ctx)

        # Find the maximum score, then pick the alphabetically smallest
        # link_id among ties (deterministic tie-breaking).
        best_score = max(scores.values())
        best_lid = min(lid for lid, sc in scores.items() if sc == best_score)

        if best_score < self.defer_threshold:
            return HOLD
        return best_lid

    def score(self, blk: Block, state: LinkState, t: float) -> float:
        """Return the service-order priority score for ``blk`` on a link.

        Higher score == served earlier.  Used by the per-link queue to order
        backlogged blocks (§4.1 priority ordering with GP-learned tie-break).

        Parameters
        ----------
        blk : Block
            The block being scored.
        state : LinkState
            Effective state of the link under consideration.
        t : float
            Current simulation time (seconds).

        Returns
        -------
        float
            Sort key; higher values are served first.
        """
        ctx = Ctx(blk=blk, st=state, t=t)
        return self.interpreter.evaluate(self.tree, ctx)


# ===========================================================================
# Phase 3: DEAP Toolbox Configuration
# ===========================================================================


def configure_toolbox(
    pset: gp.PrimitiveSetTyped,
    config: dict | None = None,
) -> base.Toolbox:
    """Configure the DEAP toolbox for NSGA-II evolution.

    Registers all operators: population generation, individual generation,
    compilation, crossover, mutation, survival selection (NSGA-II), and
    mating selection (double tournament with parsimony pressure).

    Parameters
    ----------
    pset : gp.PrimitiveSetTyped
        The strongly-typed primitive set.
    config : dict, optional
        Configuration dictionary.  Supported keys:
        - ``min_tree_depth`` (int, default 2)
        - ``max_tree_depth`` (int, default 6)
        - ``population_size`` (int, default 48)

    Returns
    -------
    base.Toolbox
        Configured DEAP toolbox ready for evolution.
    """
    if config is None:
        config = {}

    min_depth = config.get("min_tree_depth", 2)
    max_depth = config.get("max_tree_depth", 6)

    # Create fitness and individual types if not already created.
    # We use hasattr to prevent DEAP's creator from emitting a RuntimeWarning
    # and overwriting the class if it has already been created (e.g. during pytest runs).
    if not hasattr(creator, "FitnessMulti"):
        creator.create("FitnessMulti", base.Fitness, weights=(1.0, -1.0, 1.0))

    if not hasattr(creator, "Individual"):
        creator.create("Individual", gp.PrimitiveTree, fitness=creator.FitnessMulti)

    toolbox = base.Toolbox()

    # Individual generation (must be registered BEFORE population)
    # gen_grow_typed returns a list; wrap in creator.Individual (which
    # inherits from PrimitiveTree and has a fitness attribute).
    # We use our custom gen_grow_typed instead of gp.genHalfAndHalf because
    # the latter fails when Ctx (a leaf type) needs to be expanded.
    def _gen_individual() -> creator.Individual:
        return creator.Individual(
            gen_grow_typed(pset, min_=min_depth, max_=max_depth, type_=Float)
        )

    toolbox.register("individual", _gen_individual)
    toolbox.register("population", tools.initRepeat, list, toolbox.individual)
    toolbox.register("compile", gp.compile, pset=pset)

    # Crossover: one-point crossover with static depth limit
    toolbox.register("mate", gp.cxOnePoint)
    toolbox.decorate(
        "mate",
        gp.staticLimit(
            key=operator.attrgetter("height"),
            max_value=max_depth + 1,  # +1 to accommodate Ctx leaf terminals
        ),
    )

    # Mutation: uniform mutation with static depth limit
    # Uses gen_grow_typed for the mutation subtree expression.
    toolbox.register(
        "expr",
        gen_grow_typed,
        pset=pset,
        min_=1,
        max_=2,
        type_=Float,
    )
    toolbox.register("mutate", gp.mutUniform, expr=toolbox.expr, pset=pset)
    toolbox.decorate(
        "mutate",
        gp.staticLimit(
            key=operator.attrgetter("height"),
            max_value=max_depth + 1,  # +1 to accommodate Ctx leaf terminals
        ),
    )

    # Survival selection: NSGA-II (Pareto non-dominated sorting + crowding distance)
    # This is the core multi-objective selection operator that maintains the
    # Pareto front.
    toolbox.register("select", tools.selNSGA2)

    # Mating selection: Double Tournament with parsimony pressure
    # Per methodology §6.3: selDoubleTournament(fitness_size=2,  # was 1.4, but DEAP requires int
    # parsimony_size=1.4, fitness_first=True)
    # The inner tournament selects by fitness, the outer tournament penalises
    # tree size.  This applies parsimony pressure during parent selection
    # while NSGA-II handles survival.
    toolbox.register("mating_select", tools.selTournamentDCD)
    toolbox.register(
        "parsimony_select",
        tools.selDoubleTournament,
        fitness_size=2,  # was 1.4, but DEAP requires int
        parsimony_size=1.4,
        fitness_first=True,
    )

    return toolbox
