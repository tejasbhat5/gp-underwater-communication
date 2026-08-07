# Implementation Plan — Student B (Tejas) — GP Engine

> **Scope**: This document covers ONLY Student B's GP Engine work.  
> **Excluded**: Student A (Simulator) and Student C (Metrics/Baselines).  
> **No extra features** beyond the supervisor's instructions.

---

## Table of Contents

1. [Architecture Overview](#1-architecture-overview)
2. [gp.py — Primitive Set, Interpreter, and GPController](#2-gppy--primitive-set-interpreter-and-gpcontroller)
3. [DEAP Toolbox Configuration](#3-deap-toolbox-configuration)
4. [Fake Simulator](#4-fake-simulator)
5. [Interpreter Verification (Day-8 Correctness Check)](#5-interpreter-verification-day-8-correctness-check)
6. [Terminal Documentation](#6-terminal-documentation)
7. [Why `if_then_else` Can Never Receive a Float as Its Condition](#7-why-if_then_else-can-never-receive-a-float-as-its-condition)
8. [Implementation Order](#8-implementation-order)
9. [Testing Strategy](#9-testing-strategy)

---

## 1. Architecture Overview

### Files

| File | Purpose | Status |
|---|---|---|
| `src/udc/gp.py` | Primitive set, interpreter, GPController, toolbox config | **New** |
| `tests/test_gp.py` | Unit tests for all GP components | **New** |
| `src/udc/contract.py` | `Block`, `LinkState`, `Priority`, `Controller`, `HOLD` | **Frozen — read-only** |

### Data Flow

```
Block + LinkState + t
        │
        ▼
      Ctx (frozen dataclass)
        │
        ▼
   GP Tree (PrimitiveTree)
        │
        ▼
   Interpreter.evaluate()
        │
        ▼
   float score
        │
        ▼
   GPController.decide() → Optional[str] (link_id or HOLD)
   GPController.score()  → float (priority queue key)
```

### Type System

Two custom types with **no inheritance relationship** (avoids Python's `bool`-is-subclass-of-`int` problem):

```python
class Float:
    """Return type of all arithmetic primitives and the tree root."""
    pass

class Bool:
    """Return type of Boolean terminals and logical primitives."""
    pass
```

### Context Dataclass

```python
@dataclass(frozen=True)
class Ctx:
    """Bundles block and link state into a single object for tree evaluation.
    
    Every terminal function receives a Ctx and extracts the fields it needs.
    This keeps primitive signatures clean (single argument).
    """
    blk: Block
    st: LinkState
    t: float
```

---

## 2. gp.py — Primitive Set, Interpreter, and GPController

### Goal

Implement the complete Strongly Typed Genetic Programming primitive set from Methodology Section 6.1, including all 9 floating-point terminals, all 4 Boolean terminals, primitive functions, the interpreter, and `GPController.decide()` with HOLD action and score-keyed link ordering.

### 2.1 Floating-Point Terminals (9)

Each terminal is a function `(Ctx) -> Float` that extracts and normalizes one field.

| # | Name | Formula | Source Field(s) | Normalization Divisor |
|---|---|---|---|---|
| 1 | `rate_norm` | `st.rate_bps / 200_000_000` | `LinkState.rate_bps` | Max fiber rate (200 Mbps) |
| 2 | `latency_norm` | `st.latency_ms / 200.0` | `LinkState.latency_ms` | Methodology-specified divisor (200 ms) |
| 3 | `loss_rate` | `st.loss_rate` | `LinkState.loss_rate` | Already in [0, 1] |
| 4 | `snr_norm` | `st.snr_db / 40.0` | `LinkState.snr_db` | Max fiber SNR (40 dB) |
| 5 | `queue_bytes_norm` | `st.queue_bytes / 10_000_000` | `LinkState.queue_bytes` | Queue capacity (10 MB) |
| 6 | `block_size_norm` | `blk.size_bytes / 20_000_000` | `Block.size_bytes` | Max STORAGE block (20 MB) |
| 7 | `priority_norm` | `(3 - blk.priority.value) / 3.0` | `Block.priority` | Priority range (0-3) |
| 8 | `ttl_frac` | `(blk.deadline - t) / max(blk.ttl_s, 1e-10)` | `Block.deadline`, `Block.ttl_s`, `t` | Self-normalizing [0, 1]; uses contract's `deadline` field |
| 9 | `service_time_norm` | `(blk.size_bytes * 8 / max(st.rate_bps, 1.0)) / max(blk.deadline - t, 1e-10)` | `Block.size_bytes`, `LinkState.rate_bps`, `Block.deadline`, `t` | Transmission time / remaining TTL (KEY FEATURE per methodology §6.1) |

**Implementation pattern** (each terminal follows this structure):

```python
def _rate_norm(ctx: Ctx) -> Float:
    return ctx.st.rate_bps / 200_000_000.0
```

### 2.2 Boolean Terminals (4)

Each terminal is a function `(Ctx) -> Bool`.

| # | Name | Formula | Source Field(s) |
|---|---|---|---|
| 1 | `is_available` | `st.available` | `LinkState.available` |
| 2 | `is_congested` | `st.queue_bytes > 0.7 * 10_000_000` | `LinkState.queue_bytes` |
| 3 | `is_critical` | `blk.priority == Priority.CRITICAL` | `Block.priority` |
| 4 | `will_expire` | `(blk.deadline - t) < (blk.size_bytes * 8 / max(st.rate_bps, 1.0))` | `Block.deadline`, `Block.size_bytes`, `LinkState.rate_bps`, `t` |

**Pseudocode** (each terminal follows this structure):

```python
def _is_available(ctx: Ctx) -> bool:
    return ctx.st.available
```

### 2.3 Primitive Functions (12)

| # | Name | Signature | Python Implementation | Notes |
|---|---|---|---|---|
| 1 | `add` | `(Float, Float) -> Float` | `operator.add` | |
| 2 | `sub` | `(Float, Float) -> Float` | `operator.sub` | |
| 3 | `mul` | `(Float, Float) -> Float` | `operator.mul` | |
| 4 | `protected_div` | `(Float, Float) -> Float` | `a / b if abs(b) > 1e-10 else 1.0` | Prevents division-by-zero |
| 5 | `max` | `(Float, Float) -> Float` | `max` | |
| 6 | `min` | `(Float, Float) -> Float` | `min` | |
| 7 | `and_` | `(Bool, Bool) -> Bool` | `operator.and_` | |
| 8 | `or_` | `(Bool, Bool) -> Bool` | `operator.or_` | |
| 9 | `not_` | `(Bool) -> Bool` | `operator.not_` | |
| 10 | `gt` | `(Float, Float) -> Bool` | `operator.gt` | Bridges Float → Bool |
| 11 | `lt` | `(Float, Float) -> Bool` | `operator.lt` | Bridges Float → Bool |
| 12 | `if_then_else` | `(Bool, Float, Float) -> Float` | `true_val if cond else false_val` | Branching primitive |

### 2.4 `create_pset()` Function

**Goal**: Build and return the strongly-typed primitive set.

**Inputs:** None  
**Outputs:** `deap.gp.PrimitiveSetTyped`  
**Dependencies:** All terminal functions, all primitive functions, `Ctx`, `Float`, `Bool`

**Pseudocode:**

```python
def create_pset() -> PrimitiveSetTyped:
    pset = gp.PrimitiveSetTyped("main", [Ctx], Float)
    pset.renameArguments(**{"ARG0": "ctx"})

    # Register 9 float terminals
    pset.addTerminal(_rate_norm, Float, name="rate_norm")
    pset.addTerminal(_latency_norm, Float, name="latency_norm")
    pset.addTerminal(_loss_rate, Float, name="loss_rate")
    pset.addTerminal(_snr_norm, Float, name="snr_norm")
    pset.addTerminal(_queue_bytes_norm, Float, name="queue_bytes_norm")
    pset.addTerminal(_block_size_norm, Float, name="block_size_norm")
    pset.addTerminal(_priority_norm, Float, name="priority_norm")
    pset.addTerminal(_ttl_frac, Float, name="ttl_frac")
    pset.addTerminal(_service_time_norm, Float, name="service_time_norm")

    # Register 4 bool terminals
    pset.addTerminal(_is_available, Bool, name="is_available")
    pset.addTerminal(_is_congested, Bool, name="is_congested")
    pset.addTerminal(_is_critical, Bool, name="is_critical")
    pset.addTerminal(_will_expire, Bool, name="will_expire")

    # Register 12 primitives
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

    # Ephemeral constants: random float in [-1, 1]
    pset.addEphemeralConstant("rc", partial(random.uniform, -1.0, 1.0), Float)

    return pset
```

### 2.5 `Interpreter` Class

**Goal:** Compile and evaluate a GP tree given a `Ctx`.

**Inputs:**
- `__init__(self, pset: PrimitiveSetTyped)` — stores the primitive set
- `evaluate(self, tree: PrimitiveTree, ctx: Ctx) -> float` — compiles and evaluates

**Outputs:** `float` (the link score)

**Dependencies:** `deap.gp.compile`

**Expected Behaviour:**
- Compiles the tree into a callable Python function using `deap.gp.compile()`
- **No caching**: DEAP's `mutUniform` mutates trees in place, so `id(tree)`-based caching would return stale compiled functions. Re-compilation is cheap for small trees (max depth 6).
- Calls the compiled function with the `Ctx` as the single argument
- Returns the float result

**Pseudocode:**

```python
class Interpreter:
    def __init__(self, pset: PrimitiveSetTyped):
        self.pset = pset

    def evaluate(self, tree: PrimitiveTree, ctx: Ctx) -> float:
        func = gp.compile(tree, self.pset)
        return float(func(ctx))
```

### 2.6 `GPController` Class

**Purpose:** Implement the `Controller` protocol from `contract.py`.

**Inputs:**
- `__init__(self, tree: PrimitiveTree, pset: PrimitiveSetTyped, defer_threshold: float = 0.0)`
- `decide(self, blk: Block, states: dict[str, LinkState], t: float) -> Optional[str]`
- `score(self, blk: Block, state: LinkState, t: float) -> float`

**Outputs:**
- `decide()` → `Optional[str]` (link_id or `HOLD`/`None`)
- `score()` → `float` (priority queue sort key)

**Dependencies:** `Interpreter`, `Ctx`, `contract.Block`, `contract.LinkState`, `contract.HOLD`

**Expected Behaviour — `decide()`:**
1. Filter `states` to only available links (`st.available == True`)
2. For each available link: create `Ctx(blk, st, t)`, evaluate tree → score
3. If no available links: return `HOLD` (`None`)
4. If best score < `defer_threshold`: return `HOLD` (`None`)
5. Return `link_id` with highest score
6. **Tie-breaking**: if multiple links have the same max score, sort by `link_id` alphabetically, pick first (deterministic implementation choice; methodology uses `max(scores, key=scores.get)` which is non-deterministic on ties)

**Expected Behaviour — `score()`:**
1. Create `Ctx(blk, state, t)`
2. Evaluate tree → return float score
3. Used as the priority-queue key inside each link's service queue (lower score = served earlier)

**Pseudocode:**

```python
class GPController:
    def __init__(self, tree: PrimitiveTree, pset: PrimitiveSetTyped, defer_threshold: float = 0.0):
        self.tree = tree
        self.interpreter = Interpreter(pset)
        self.defer_threshold = defer_threshold

    def decide(self, blk: Block, states: dict[str, LinkState], t: float) -> Optional[str]:
        available = {lid: st for lid, st in states.items() if st.available}
        if not available:
            return HOLD

        scores = {}
        for lid, st in available.items():
            ctx = Ctx(blk=blk, st=st, t=t)
            scores[lid] = self.interpreter.evaluate(self.tree, ctx)

        # Find the maximum score, then pick the alphabetically smallest link_id among ties
        best_score = max(scores.values())
        best_lid = min(lid for lid, sc in scores.items() if sc == best_score)
        if best_score < self.defer_threshold:
            return HOLD
        return best_lid

    def score(self, blk: Block, state: LinkState, t: float) -> float:
        ctx = Ctx(blk=blk, st=state, t=t)
        return self.interpreter.evaluate(self.tree, ctx)
```

---

## 3. DEAP Toolbox Configuration

### Purpose

Configure the DEAP toolbox with `PrimitiveSetTyped`, `FitnessMulti`, `Individual`, and register all operators: `population`, `individual`, `compile`, `evaluate`, `mate`, `mutate`, `select`.

### Files to Implement

- **`src/udc/gp.py`** — `configure_toolbox()` function

### 3.1 Fitness Definition

```python
creator.create("FitnessMulti", base.Fitness, weights=(1.0, -1.0, 1.0))
```

| Objective | Direction | Weight |
|---|---|---|
| Weighted PDR | Maximize | +1.0 |
| Penalised Mean Latency | Minimize | -1.0 |
| CRITICAL-class PDR | Maximize | +1.0 |

### 3.2 Individual Definition

```python
creator.create("Individual", gp.PrimitiveTree, fitness=creator.FitnessMulti)
```

### 3.3 Toolbox Registration

**Pseudocode:**

```python
def configure_toolbox(pset: PrimitiveSetTyped, config: dict) -> Toolbox:
    toolbox = Toolbox()

    # Population and individual generation
    toolbox.register("population", tools.initRepeat, list, toolbox.individual)
    toolbox.register("individual", gp.genHalfAndHalf, pset=pset,
                     min_=config.get("min_tree_depth", 2),
                     max_=config.get("max_tree_depth", 6))
    toolbox.register("compile", gp.compile, pset=pset)

    # Crossover: one-point crossover with static depth limit
    toolbox.register("mate", gp.cxOnePoint)
    toolbox.decorate("mate", gp.staticLimit(
        key=operator.attrgetter("height"),
        max_value=config["max_tree_depth"]
    ))

    # Mutation: uniform mutation with static depth limit
    toolbox.register("expr", gp.genHalfAndHalf, pset=pset,
                     min_=1, max_=2)
    toolbox.register("mutate", gp.mutUniform, expr=toolbox.expr, pset=pset)
    toolbox.decorate("mutate", gp.staticLimit(
        key=operator.attrgetter("height"),
        max_value=config["max_tree_depth"]
    ))

    # Survival selection: NSGA-II (Pareto non-dominated sorting + crowding distance)
    # This is the core multi-objective selection operator that maintains the Pareto front.
    toolbox.register("select", tools.selNSGA2)

    # Mating selection: Double Tournament with parsimony pressure
    # Per methodology §6.3: selDoubleTournament(fitness_size=1.4, parsimony_size=1.4, fitness_first=True)
    # The inner tournament selects by fitness, the outer tournament penalizes tree size.
    # This applies parsimony pressure during parent selection while NSGA-II handles survival.
    toolbox.register("mating_select", tools.selDoubleTournament,
                     fitness_size=1.4, parsimony_size=1.4, fitness_first=True)

    return toolbox
```

### 3.4 Key Design Decisions

| Decision | Rationale |
|---|---|
| `staticLimit` on both `mate` and `mutate` | Enforces `max_tree_depth` from config; prevents bloat |
| `selNSGA2` for survival selection | Pareto non-dominated sorting + crowding distance; maintains proper multi-objective Pareto front |
| `selDoubleTournament` for mating selection | Per methodology §6.3: applies parsimony pressure (fitness_size=1.4, parsimony_size=1.4, fitness_first=True) during parent selection |
| Population size divisible by 4 | Methodology constraint (not a DEAP requirement); ensures clean tournament brackets |
| `genHalfAndHalf` for initialization | Mix of full and grow methods; ensures diverse initial population |
| No `id(tree)`-based compilation cache | DEAP mutates trees in place; caching by `id()` would return stale compiled functions |

### 3.5 Dependencies

- `deap.base` — `Toolbox`, `Fitness`
- `deap.gp` — `PrimitiveSetTyped`, `PrimitiveTree`, `genHalfAndHalf`, `cxOnePoint`, `mutUniform`, `staticLimit`
- `deap.tools` — `selNSGA2`, `selDoubleTournament`
- `deap.creator` — `create`
- `operator` — `attrgetter`

---

## 4. Fake Simulator

### Purpose

Create dummy objects that imitate `LinkState` and `Block` so that `GPController.decide()` can be tested independently without depending on Student A's simulator.

### Files to Implement

- `tests/test_gp.py` — contains fake simulator fixtures

### 4.1 Fake Objects

```python
from dataclasses import dataclass

@dataclass(frozen=True)
class FakeBlock:
    """Minimal Block imitation for testing GPController independently."""
    block_id: str
    size_bytes: int
    priority: Priority  # Priority enum from contract.py
    creation_time: float
    ttl_s: float
    deadline: float

@dataclass(frozen=True)
class FakeLinkState:
    """Minimal LinkState imitation for testing GPController independently."""
    link_id: str
    available: bool
    rate_bps: float
    latency_ms: float
    loss_rate: float
    snr_db: float
    queue_bytes: float
    queue_depth: int
    degradation: float
```

### 4.2 Test Scenarios Using Fake Simulator

| Test | Setup | Expected Result |
|---|---|---|
| All links available, fiber best | 3 links, fiber has highest rate/SNR | `decide()` returns `"fiber"` |
| One link unavailable | Fiber `available=False` | `decide()` skips fiber, picks best of remaining |
| All scores below threshold | `defer_threshold=100.0`, all scores < 100 | `decide()` returns `HOLD` (`None`) |
| Score-keyed ordering | Optical scores 0.9, acoustic scores 0.3 | `decide()` returns `"optical"` |
| Tie-breaking | Fiber and optical both score 0.5 | `decide()` returns `"fiber"` (alphabetical) |
| No available links | All links `available=False` | `decide()` returns `HOLD` (`None`) |

### 4.3 Dependencies

- `src.udc.contract` — `Priority` enum (for fake block priority)
- **No dependency** on Student A's `channel.py`, `traffic.py`, `network.py`, or `scenarios.py`

---

## 5. Interpreter Verification (Day-8 Correctness Check)

### Purpose

Implement the Day-8 correctness check: manually write the baseline heuristic as a GP tree, compile it, execute it, execute the handwritten heuristic, compare outputs, and ensure the GP score is within 5% of the heuristic.

### 5.1 Step 1: Write the Baseline Heuristic as a Handwritten Function

```python
def baseline_heuristic(blk: Block, st: LinkState, t: float) -> float:
    """Baseline heuristic: weighted sum of priority, SNR, and inverse latency."""
    if not st.available:
        return -float("inf")

    priority_score = (3 - blk.priority.value) / 3.0   # [0, 1], higher = more important
    snr_score = st.snr_db / 40.0                        # [0, 1]
    latency_score = 1.0 - (st.latency_ms / 200.0)       # [0, 1], lower latency = better

    return 0.4 * priority_score + 0.3 * snr_score + 0.3 * latency_score
```

### 5.2 Step 2: Manually Construct the Equivalent GP Tree

The GP tree must encode the same logic using only the registered primitives and terminals:

```
add(
    mul(0.4, priority_norm),
    add(
        mul(0.3, snr_norm),
        mul(0.3, sub(1.0, latency_norm))
    )
)
```

**Tree construction pseudocode:**

```python
def build_heuristic_tree(pset: PrimitiveSetTyped) -> PrimitiveTree:
    """Build a GP tree that encodes the baseline heuristic."""
    # Nodes needed:
    # - add (root)
    #   - mul (left branch)
    #     - 0.4 (fixed constant)
    #     - priority_norm (terminal)
    #   - add (right branch)
    #     - mul
    #       - 0.3 (fixed constant)
    #       - snr_norm (terminal)
    #     - mul
    #       - 0.3 (fixed constant)
    #       - sub
    #         - 1.0 (fixed constant)
    #         - latency_norm (terminal)

    # IMPORTANT: The primitive set only has ephemeral constants (random.uniform(-1,1)),
    # not fixed values like 0.4, 0.3, 1.0. We must use gp.Terminal(value, False, Float)
    # to create fixed-value constant nodes.
    from deap import gp

    return gp.PrimitiveTree([
        pset.mapping["add"],                          # root: add
        pset.mapping["mul"],                          #   left: mul
        gp.Terminal(0.4, False, Float),               #     0.4 (fixed constant)
        pset.mapping["priority_norm"],                #     priority_norm
        pset.mapping["add"],                          #   right: add
        pset.mapping["mul"],                          #     left of right: mul
        gp.Terminal(0.3, False, Float),               #       0.3 (fixed constant)
        pset.mapping["snr_norm"],                     #       snr_norm
        pset.mapping["mul"],                          #     right of right: mul
        gp.Terminal(0.3, False, Float),               #       0.3 (fixed constant)
        pset.mapping["sub"],                          #       sub
        gp.Terminal(1.0, False, Float),               #         1.0 (fixed constant)
        pset.mapping["latency_norm"],                 #         latency_norm
    ])
```

### 5.3 Step 3: Compile and Execute Both

```python
def test_interpreter_verification():
    pset = create_pset()
    interpreter = Interpreter(pset)

    # Build the hand-crafted tree
    tree = build_heuristic_tree(pset)

    # Create fake link states (3 links with realistic values)
    states = {
        "fiber": FakeLinkState(
            link_id="fiber", available=True, rate_bps=200_000_000,
            latency_ms=1.0, loss_rate=0.001, snr_db=40.0,
            queue_bytes=0, queue_depth=0, degradation=0.0
        ),
        "optical": FakeLinkState(
            link_id="optical", available=True, rate_bps=100_000_000,
            latency_ms=5.0, loss_rate=0.02, snr_db=25.0,
            queue_bytes=0, queue_depth=0, degradation=0.0
        ),
        "acoustic": FakeLinkState(
            link_id="acoustic", available=True, rate_bps=50_000,
            latency_ms=250.0, loss_rate=0.08, snr_db=15.0,
            queue_bytes=0, queue_depth=0, degradation=0.0
        ),
    }

    # Create a test block
    block = FakeBlock(
        block_id="B1", size_bytes=2000, priority=Priority.CRITICAL,
        creation_time=0.0, ttl_s=30.0, deadline=30.0
    )

    # Compare GP tree output vs heuristic for each link
    for link_id, st in states.items():
        ctx = Ctx(blk=block, st=st, t=0.0)
        gp_score = interpreter.evaluate(tree, ctx)
        heuristic_score = baseline_heuristic(block, st, 0.0)

        # Relative error
        denom = max(abs(heuristic_score), 1e-10)
        rel_error = abs(gp_score - heuristic_score) / denom

        assert rel_error <= 0.05, (
            f"Interpreter failure for {link_id}: "
            f"GP={gp_score:.6f}, Heuristic={heuristic_score:.6f}, "
            f"rel_error={rel_error:.4f}"
        )
```

### 5.4 Step 4: Assert 5% Tolerance

For each link, compute the relative error. If any link exceeds 5%, report **interpreter failure** with the specific link and scores.

### 5.5 Expected Behaviour

- The GP tree evaluation should produce scores within 5% of the handwritten heuristic for all links
- If not, the interpreter has a bug (likely in terminal normalization formulas or primitive implementations)
- This is a **gate** — if it fails, no evolution should proceed

---

## 6. Terminal Documentation

### 6.1 Floating-Point Terminals

#### 1. `rate_norm`

- **Meaning**: Normalized effective bandwidth of the link
- **Formula**: `st.rate_bps / 200_000_000`
- **Why normalized**: Raw rates span 50 kbps (acoustic) to 200 Mbps (fiber) — a 4000x range. Without normalization, the GP would need to evolve large coefficients to handle this scale, making the search space pathological.
- **Why GP needs it**: Bandwidth is the primary determinant of service time. Higher rate = faster transmission = better link for large blocks.
- **How it helps routing decisions**: The GP can learn rules like "if rate_norm > 0.5, prefer this link for large blocks."

#### 2. `latency_norm`

- **Meaning**: Normalized one-way latency (propagation + modem)
- **Formula**: `st.latency_ms / 200.0`
- **Why normalized**: Latency ranges from ~1 ms (fiber) to ~250 ms (acoustic). Normalization maps to [0, ~1.25]. The methodology specifies 200.0 as the divisor.
- **Why GP needs it**: Latency directly affects whether a block meets its deadline. High latency links risk expiration.
- **How it helps routing decisions**: The GP can learn "if ttl_frac is low AND latency_norm is high, avoid this link."

#### 3. `loss_rate`

- **Meaning**: Effective packet loss probability
- **Formula**: `st.loss_rate` (already in [0, 1])
- **Why normalized**: Already in [0, 1] by definition — no additional normalization needed.
- **Why GP needs it**: Loss causes blocks to be dropped. High-loss links are unreliable.
- **How it helps routing decisions**: The GP can learn to avoid links with high loss rates for critical blocks.

#### 4. `snr_norm`

- **Meaning**: Normalized signal-to-noise ratio
- **Formula**: `st.snr_db / 40.0`
- **Why normalized**: SNR ranges from 0 dB (jammed acoustic) to 40 dB (fiber). Normalizing to [0, 1] makes it comparable with other terminals.
- **Why GP needs it**: SNR is a proxy for link quality. Low SNR means degraded communication.
- **How it helps routing decisions**: The GP can learn "if snr_norm < 0.3, this link is degraded — avoid."

#### 5. `queue_bytes_norm`

- **Meaning**: Normalized queue occupancy in bytes
- **Formula**: `st.queue_bytes / 10_000_000`
- **Why normalized**: Queue capacity is 10 MB. Normalizing to [0, 1] gives a congestion indicator.
- **Why GP needs it**: High queue occupancy means blocks will wait longer. Overflow is possible.
- **How it helps routing decisions**: The GP can learn load-balancing: "if queue_bytes_norm > 0.8, route to a different link."

#### 6. `block_size_norm`

- **Meaning**: Normalized block size
- **Formula**: `blk.size_bytes / 20_000_000`
- **Why normalized**: Block sizes range from 2 KB (EMERGENCY) to 20 MB (STORAGE) — a 10,000x range. Normalization prevents the GP from needing to learn this scale.
- **Why GP needs it**: Block size determines serialization time. Large blocks on slow links = guaranteed expiration.
- **How it helps routing decisions**: The GP can learn "if block_size_norm > 0.5, never route to acoustic."

#### 7. `priority_norm`

- **Meaning**: Normalized block priority (higher = more important)
- **Formula**: `(3 - blk.priority.value) / 3.0`
- **Why normalized**: Priority is an integer 0-3. Normalizing to [0, 1] makes it comparable with other float terminals. The inversion (3 - priority) ensures CRITICAL=1.0 and LOW=0.0.
- **Why GP needs it**: Priority is the primary block-level feature. Critical blocks must be delivered.
- **How it helps routing decisions**: The GP can learn "if priority_norm > 0.66, use the fastest link."

#### 8. `ttl_frac`

- **Meaning**: Fraction of time-to-live remaining
- **Formula**: `(blk.deadline - t) / max(blk.ttl_s, 1e-10)`
- **Why normalized**: TTL is in seconds (5-50s range). Normalizing to [0, 1] makes it a dimensionless urgency signal. Uses the contract's `Block.deadline` field directly.
- **Why GP needs it**: Blocks near their deadline need immediate service. This is the key temporal feature.
- **How it helps routing decisions**: The GP can learn "if ttl_frac < 0.2, route to the fastest link regardless of other factors."

#### 9. `service_time_norm`

- **Meaning**: Normalized serialization time relative to remaining TTL
- **Formula**: `(blk.size_bytes * 8 / max(st.rate_bps, 1.0)) / max(blk.deadline - t, 1e-10)`
- **Why normalized**: This is the methodology's KEY FEATURE (§6.1). It tells the GP whether the block can physically be transmitted before its deadline on this link. Values > 1.0 mean the block will expire before transmission completes.
- **Why GP needs it**: This is the most important derived feature — it enables the GP to discover the paper's central insight: "do not send a 20 MB block over acoustic."
- **How it helps routing decisions**: The GP can learn "if service_time_norm > 1.0, this block will expire on this link — avoid."

### 6.2 Boolean Terminals

#### 1. `is_available`

- **Meaning**: Whether the link is operational
- **Formula**: `st.available`
- **Why GP needs it**: A severed or zero-rate link cannot transmit. This is a hard constraint.
- **How it helps routing decisions**: The GP can use `if_then_else(is_available, score, -inf)` to exclude dead links.

#### 2. `is_congested`

- **Meaning**: Whether the link queue is near overflow
- **Formula**: `st.queue_bytes > 0.7 * 10_000_000`
- **Why GP needs it**: Congestion means the block will wait. This is a soft constraint. The 70% threshold matches the methodology's `queue_bytes > 0.7 * capacity` definition.
- **How it helps routing decisions**: The GP can learn "if is_congested, prefer a different link."

#### 3. `is_critical`

- **Meaning**: Whether the block has CRITICAL priority
- **Formula**: `blk.priority == Priority.CRITICAL`
- **Why GP needs it**: Critical blocks (EMERGENCY type) must be delivered at all costs. This is a hard constraint.
- **How it helps routing decisions**: The GP can learn "if is_critical, always use the fastest available link."

#### 4. `will_expire`

- **Meaning**: Whether the block will expire before transmission completes on this link
- **Formula**: `(blk.deadline - t) < (blk.size_bytes * 8 / max(st.rate_bps, 1.0))`
- **Why GP needs it**: This is the key feasibility check. If a block will expire, routing to this link is pointless. Uses the contract's `Block.deadline` field directly.
- **How it helps routing decisions**: The GP can learn "if will_expire, never route to this link."

---

## 7. Why `if_then_else` Can Never Receive a Float as Its Condition

### Answer

`if_then_else` is registered in the `PrimitiveSetTyped` with the type signature:

```python
pset.addPrimitive(if_then_else, [Bool, Float, Float], Float, name="if_then_else")
```

This means:
- **Argument 1** must be of type `Bool`
- **Argument 2** must be of type `Float`
- **Argument 3** must be of type `Float`
- **Return type** is `Float`

DEAP's `PrimitiveSetTyped` enforces type constraints at **compile time**. When `gp.compile()` walks the tree, it checks that every child node's return type matches the parent primitive's expected input type. If a `Float`-returning node is placed where a `Bool` is expected, `compile()` raises a `SyntaxError`.

The only primitives that return `Bool` are:
- The 4 Boolean terminals (`is_available`, `is_congested`, `is_critical`, `will_expire`)
- The 3 logical primitives (`and_`, `or_`, `not_`)
- The 2 comparison primitives (`gt`, `lt`)

A `Float`-returning node (like `add`, `mul`, `rate_norm`, etc.) can **never** appear as the first child of `if_then_else` because the type system prevents it. This is the fundamental guarantee of Strongly Typed GP: the type system acts as a filter that rejects invalid trees before evaluation.

### Why Custom Types Matter

This is also why Python's `bool`-is-subclass-of-`int` problem is critical to avoid. If we used Python's built-in `bool` and `float` types, a `bool` would be accepted where a `float` is expected (since `bool` is a subclass of `int`), breaking the type safety. Using custom `Bool` and `Float` classes with **no inheritance relationship** prevents this.

---

## 8. Implementation Order

| Step | File | What | Dependencies |
|---|---|---|---|
| 1 | `src/udc/gp.py` | Define `Float`, `Bool`, `Ctx` types | `contract.py` |
| 2 | `src/udc/gp.py` | Implement all 9 float terminal functions | `Ctx`, `contract.py` |
| 3 | `src/udc/gp.py` | Implement all 4 bool terminal functions | `Ctx`, `contract.py` |
| 4 | `src/udc/gp.py` | Implement `protected_div` and `if_then_else` | None |
| 5 | `src/udc/gp.py` | Implement `create_pset()` | All terminals + primitives |
| 6 | `src/udc/gp.py` | Implement `Interpreter` class | `create_pset()`, `deap.gp` |
| 7 | `src/udc/gp.py` | Implement `GPController` class | `Interpreter`, `contract.py` |
| 8 | `src/udc/gp.py` | Implement `configure_toolbox()` | `create_pset()`, `deap` |
| 9 | `tests/test_gp.py` | Implement fake simulator (`FakeBlock`, `FakeLinkState`) | None |
| 10 | `tests/test_gp.py` | Implement `test_pset_creation()` | `create_pset()` |
| 11 | `tests/test_gp.py` | Implement `test_type_enforcement()` | `create_pset()` |
| 12 | `tests/test_gp.py` | Implement `test_tree_generation()` | `create_pset()`, `Interpreter` |
| 13 | `tests/test_gp.py` | Implement `test_interpreter_verification()` (Day-8 gate) | `Interpreter`, fake simulator |
| 14 | `tests/test_gp.py` | Implement `test_gp_controller_decide()` | `GPController`, fake simulator |
| 15 | `tests/test_gp.py` | Implement `test_gp_controller_hold()` | `GPController`, fake simulator |
| 16 | `tests/test_gp.py` | Implement `test_gp_controller_score()` | `GPController`, fake simulator |
| 17 | `tests/test_gp.py` | Implement `test_toolbox_configuration()` | `configure_toolbox()` |
| 18 | `tests/test_gp.py` | Implement `test_population_size_divisible_by_4()` | `configure_toolbox()` |

---

## 9. Testing Strategy

### Test File: `tests/test_gp.py`

| # | Test Name | What It Verifies | Expected Result |
|---|---|---|---|
| 1 | `test_pset_creation` | All 9 float + 4 bool terminals + 12 primitives + ephemeral constants registered | `PrimitiveSetTyped` with correct input type `Ctx` and return type `Float` |
| 2 | `test_type_enforcement` | Invalid type combinations rejected at compile time | `SyntaxError` when `Float` is used where `Bool` is expected |
| 3 | `test_tree_generation` | 100 random trees compile and evaluate without error | All 100 trees compile and return a float |
| 4 | `test_interpreter_verification` | GP tree matches heuristic within 5% (Day-8 gate) | Relative error ≤ 0.05 for all 3 links |
| 5 | `test_gp_controller_decide` | Correct link selected from multiple options | Returns highest-scoring link_id |
| 6 | `test_gp_controller_hold` | HOLD returned when all scores below threshold | Returns `None` |
| 7 | `test_gp_controller_score` | `score()` returns same value as interpreter | `score()` == `interpreter.evaluate()` |
| 8 | `test_gp_controller_tie_breaking` | Alphabetical tie-breaking when scores equal | Returns alphabetically first link_id |
| 9 | `test_gp_controller_no_available` | All links unavailable | Returns `None` |
| 10 | `test_toolbox_configuration` | All operators registered, `staticLimit` applied | `mate`, `mutate`, `select`, `mating_select` all registered |
| 11 | `test_population_size_divisible_by_4` | Population size constraint enforced | `pop_size % 4 == 0` |
| 12 | `test_primitive_protected_div` | Division by zero returns 1.0 | `protected_div(5.0, 0.0) == 1.0` |
| 13 | `test_primitive_if_then_else` | Branching logic correct | `if_then_else(True, 1.0, 0.0) == 1.0` |