# Implementation Plan

[Overview]
Build the Genetic Programming evolution engine (`gp.py` and `evolve.py`) that evolves interpretable, strongly-typed decision trees for underwater data centre communication policy, using DEAP's `PrimitiveSetTyped`, NSGA-II multi-objective optimization, and the frozen `contract.py` interface.

This implementation plan covers Student B's responsibilities: the GP primitive set definitions, the tree interpreter, the DEAP toolbox configuration, and the NSGA-II evolution loop. The plan is derived from the Corrected Methodology Specification (Sections 4, 6, and 10) and the frozen `contract.py` (already committed). The GP controller must implement the `Controller` protocol from `contract.py`, meaning it must provide both `decide()` and `score()` methods. The `decide()` method implements the per-link scoring model described in Methodology Section 4.2: the same GP tree scores every available link, the highest-scoring link is selected, and if the best score falls below a deferral threshold, the block is held. The `score()` method evaluates the tree for a single (block, link) pair and is reused as the priority-queue key inside each link's service queue.

The implementation is split across two files: `gp.py` (primitives, interpreter, GPController) and `evolve.py` (DEAP NSGA-II loop with `ProcessPoolExecutor`). The primitive set uses 10 floating-point terminals, 4 Boolean terminals, 6 float→float primitives, 3 Boolean→Boolean primitives, 2 comparison primitives, and the `if_then_else` branching primitive. All terminals are normalized to dimensionless ranges to prevent the search space from becoming pathological due to raw magnitudes spanning 10⁻³ to 10⁷.

[Types]
Define the strongly-typed primitive set with two output types (`float` and `bool`) and the `Ctx` context dataclass that bundles block and link state for tree evaluation.

**New Types:**

1. **`Ctx` (dataclass)** — Context object passed to every GP terminal during evaluation.
   - Fields: `blk: Block`, `st: LinkState`, `t: float`
   - Purpose: Bundles the block metadata and link state into a single object so that every terminal function receives a uniform argument. This avoids passing multiple arguments through the GP tree and keeps the primitive signatures clean.
   - Location: `src/udc/gp.py`

2. **`FitnessMulti` (DEAP Fitness subclass)** — Three-objective fitness with weights `(1.0, -1.0, 1.0)`.
   - Objective 1 (maximize): Weighted PDR → weight +1.0
   - Objective 2 (minimize): Penalised mean latency → weight -1.0
   - Objective 3 (maximize): CRITICAL-class PDR → weight +1.0
   - Location: `src/udc/gp.py`

3. **Type hierarchy for STGP:**
   - `float` — Return type of all arithmetic primitives and the root of the GP tree. The tree must evaluate to a `float` (the link score).
   - `bool` — Return type of Boolean terminals and logical primitives. Used as the condition input to `if_then_else`.

[Files]
Create two new files and modify none. The contract is frozen; no changes to `contract.py` are permitted.

**New files:**

1. **`src/udc/gp.py`** — Core GP module.
   - `Ctx` dataclass
   - `FitnessMulti` definition
   - `create_pset()` — builds the `PrimitiveSetTyped` with all terminals and primitives
   - `Interpreter` class — compiles and evaluates a GP tree given a `Ctx`
   - `GPController` class — implements the `Controller` protocol using an evolved tree
   - All primitive functions (protected math operations, comparisons, `if_then_else`)

2. **`src/udc/evolve.py`** — Evolution orchestration.
   - `run_one_evolution(run_index: int)` — runs a single independent NSGA-II evolution
   - `configure_toolbox(pset)` — registers all DEAP operators on a `Toolbox`
   - `evaluate_individual()` — evaluates one tree across K seeds × training scenarios
   - `main()` — entry point that spawns `ProcessPoolExecutor` for 20 independent runs

**Existing files (read-only for Student B):**

- `src/udc/contract.py` — `Block`, `LinkState`, `Priority`, `Controller`, `EpisodeResult`, `HOLD`. Frozen; must not be modified.
- `config/default.yaml` — to be created by Student A. Student B reads evolution parameters from here (population size, generations, crossover/mutation probabilities, max tree depth, etc.).

[Functions]
Define all primitive functions, the interpreter, the controller, and the evolution loop.

**New functions in `src/udc/gp.py`:**

1. **`protected_div(a: float, b: float) -> float`**
   - Returns `a / b` if `|b| > 1e-10`, else returns `1.0`.
   - Purpose: Prevents division-by-zero errors during tree evaluation. DEAP's GP trees evaluate arbitrary expressions, and division by zero would crash the interpreter.

2. **`safe_exp(x: float) -> float`**
   - Returns `math.exp(x)` clamped to `[1e-10, 1e10]`.
   - Purpose: Not in the primitive set per se, but available as a safety wrapper if needed for any exponential operations.

3. **`if_then_else(cond: bool, true_val: float, false_val: float) -> float`**
   - Returns `true_val` if `cond` is truthy, else `false_val`.
   - Purpose: The branching primitive that allows the GP tree to make decisions. This is the key primitive that enables the tree to encode rules like "if the link is congested, score it lower."

4. **`create_pset() -> PrimitiveSetTyped`**
   - Builds and returns the strongly-typed primitive set.
   - Input type: `Ctx` (single argument)
   - Return type: `float`
   - Registers all 10 float terminals, 4 bool terminals, 6 arithmetic primitives, 4 logical primitives, 2 comparison primitives, and `if_then_else`.
   - Registers ephemeral constants in `[-1, 1]`.

5. **`Interpreter.__init__(self, pset: PrimitiveSetTyped)`**
   - Stores the primitive set for later compilation.

6. **`Interpreter.evaluate(self, tree: PrimitiveTree, ctx: Ctx) -> float`**
   - Compiles the tree into a callable function using `deap.gp.compile()`.
   - Calls the compiled function with the `Ctx` as the single argument.
   - Returns the float score.

7. **`GPController.__init__(self, tree: PrimitiveTree, pset: PrimitiveSetTyped, defer_threshold: float = 0.0)`**
   - Stores the tree, interpreter, and deferral threshold.

8. **`GPController.decide(self, blk: Block, states: dict[str, LinkState], t: float) -> Optional[str]`**
   - Implements the per-link scoring model from Methodology Section 4.2.
   - For each available link, creates a `Ctx(blk, st, t)` and evaluates the tree.
   - Returns the `link_id` with the highest score, or `HOLD` if the best score < `defer_threshold` or no links are available.

9. **`GPController.score(self, blk: Block, state: LinkState, t: float) -> float`**
   - Evaluates the tree for a single (block, link) pair.
   - Used as the priority-queue key inside each link's service queue.

**New functions in `src/udc/evolve.py`:**

10. **`configure_toolbox(pset: PrimitiveSetTyped, config: dict) -> Toolbox`**
    - Registers `mate` (cxOnePoint), `mutate` (mutUniform + genHalfAndHalf), `select` (selNSGA2), `mating_select` (selTournamentDCD), and `evaluate`.
    - Applies `staticLimit` decorator to crossover and mutation with `max_tree_depth` from config.
    - Creates the `FitnessMulti` type with weights `(1.0, -1.0, 1.0)`.

11. **`evaluate_individual(individual: PrimitiveTree, pset: PrimitiveSetTyped, episodes: list[EpisodeRunner], seeds: list[int]) -> tuple[float, float, float]`**
    - Runs the individual through K seeds × training scenarios episodes.
    - Returns the element-wise mean of the three objectives across all episodes.

12. **`run_one_evolution(run_index: int, config: dict) -> tuple[list, Logbook]`**
    - Seeds `random` with `1000 + run_index`.
    - Creates the primitive set, toolbox, and initial population (genHalfAndHalf).
    - Runs `eaMuPlusLambda` for `ngen` generations with `mu = pop_size`, `lambda_ = pop_size`.
    - Returns the final population and logbook.

13. **`main() -> None`**
    - Loads configuration from `config/default.yaml`.
    - Spawns `ProcessPoolExecutor(max_workers=20)`.
    - Maps `run_one_evolution` across 20 run indices.
    - Saves all Pareto fronts and logbooks to `results/`.

**No functions are removed.**

[Classes]
Define the `Ctx` dataclass, `Interpreter`, and `GPController`. No existing classes are modified.

**New classes:**

1. **`Ctx`** — `src/udc/gp.py`
   - A frozen dataclass with fields `blk: Block`, `st: LinkState`, `t: float`.
   - This is the single input type to the GP tree. Every terminal function receives a `Ctx` and extracts the fields it needs.

2. **`Interpreter`** — `src/udc/gp.py`
   - Key methods: `__init__(pset)`, `evaluate(tree, ctx) -> float`.
   - Uses `deap.gp.compile()` to convert a `PrimitiveTree` into a callable Python function.
   - The compiled function is cached per tree to avoid recompilation on every evaluation.

3. **`GPController`** — `src/udc/gp.py`
   - Implements the `Controller` protocol from `contract.py`.
   - Key methods: `decide(blk, states, t) -> Optional[str]`, `score(blk, state, t) -> float`.
   - Stores the evolved tree, the interpreter, and the deferral threshold.
   - The `decide()` method implements the per-link scoring model: score every available link, pick the max, hold if below threshold.

**No classes are removed.**

[Dependencies]
No new external packages beyond what is already specified in the methodology. The implementation uses only `deap`, `numpy`, `random`, `dataclasses`, `typing`, and `concurrent.futures`.

**DEAP modules used:**
- `deap.gp` — `PrimitiveSetTyped`, `PrimitiveTree`, `Terminal`, `Primitive`, `genHalfAndHalf`, `genFull`, `cxOnePoint`, `mutUniform`, `compile`, `staticLimit`
- `deap.tools` — `selNSGA2`, `selTournamentDCD`, `selDoubleTournament`, `Logbook`, `Statistics`, `MultiStatistics`, `HallOfFame`, `ParetoFront`
- `deap.base` — `Toolbox`, `Fitness`
- `deap.algorithms` — `eaMuPlusLambda`, `varOr`

**Standard library:**
- `random`, `math`, `operator`, `functools`, `concurrent.futures.ProcessPoolExecutor`, `dataclasses`

**Project-internal dependencies (Student A):**
- `src/udc/contract.py` — `Block`, `LinkState`, `Priority`, `Controller`, `EpisodeResult`, `HOLD`
- `src/udc/episode.py` — `EpisodeRunner` (to be provided by Student A; Student B calls it for fitness evaluation)
- `src/udc/scenarios.py` — scenario presets (to be provided by Student A)
- `config/default.yaml` — configuration values (to be provided by Student A)

[Testing]
Unit tests for `gp.py` and integration tests for the evolution pipeline.

**Test file: `tests/test_gp.py`**

1. **`test_pset_creation()`** — Verify that `create_pset()` returns a `PrimitiveSetTyped` with the correct input type (`Ctx`) and return type (`float`). Verify that all 10 float terminals, 4 bool terminals, and all primitives are registered.

2. **`test_primitive_functions()`** — Unit-test each primitive function:
   - `protected_div(1, 0)` returns `1.0`
   - `protected_div(6, 2)` returns `3.0`
   - `if_then_else(True, 1.0, 0.0)` returns `1.0`
   - `if_then_else(False, 1.0, 0.0)` returns `0.0`
   - `gt(5.0, 3.0)` returns `True`
   - `lt(2.0, 7.0)` returns `True`

3. **`test_tree_generation()`** — Generate 100 trees using `genHalfAndHalf` and verify that every tree compiles and evaluates without error on a sample `Ctx`.

4. **`test_type_enforcement()`** — Attempt to create an invalid tree (e.g., passing a `float` where a `bool` is expected) and verify that `PrimitiveSetTyped` rejects it during generation.

5. **`test_interpreter()`** — Create a hand-crafted tree encoding a simple scoring function (e.g., `add(rate_norm, priority_norm)`), compile it, and verify the output matches manual calculation.

6. **`test_gp_controller_decide()`** — Create a simple tree that always scores fiber highest, verify that `decide()` returns the fiber `link_id`.

7. **`test_gp_controller_hold()`** — Create a tree that always returns a negative score, set `defer_threshold = 0.0`, and verify that `decide()` returns `HOLD`.

8. **`test_gp_controller_score()`** — Verify that `score()` returns the same value as the interpreter for a given (block, link) pair.

9. **`test_accounting_identity()`** — (Integration test) Verify that the accounting identity from Methodology Section 4.3 holds: `generated == delivered + dropped_channel + dropped_overflow + expired + residual_at_end`.

**Test file: `tests/test_evolve.py`**

10. **`test_toolbox_configuration()`** — Verify that `configure_toolbox()` registers all required operators (`mate`, `mutate`, `select`, `evaluate`).

11. **`test_single_generation()`** — Run one generation of evolution with a small population (4 individuals) and verify that the population size remains constant and all individuals have valid fitness.

12. **`test_population_size_divisible_by_4()`** — Verify that `population_size % 4 == 0` (required by `selTournamentDCD`).

[Implementation Order]
Build `gp.py` first (primitives and interpreter), then `evolve.py` (the evolution loop), then tests.

1. **Create `src/udc/gp.py`** — Define `Ctx`, all primitive functions, `create_pset()`, `Interpreter`, and `GPController`. This is the foundation that `evolve.py` depends on.

2. **Create `tests/test_gp.py`** — Write unit tests for the primitive set, interpreter, and controller. Run them to verify correctness before proceeding.

3. **Create `src/udc/evolve.py`** — Define `configure_toolbox()`, `evaluate_individual()`, `run_one_evolution()`, and `main()`. This depends on `gp.py` and `contract.py` being complete.

4. **Create `tests/test_evolve.py`** — Write integration tests for the evolution pipeline. Run a smoke test with a tiny population to verify the pipeline works end-to-end.

5. **Verify G2 pipeline correctness** — Hand-write a tree that encodes the heuristic's logic and verify it scores within 5% of the heuristic itself (Methodology Section 10.4, G2 gate).

6. **Run 20 independent evolutions** — Execute the full 20-run campaign with the configuration from `config/default.yaml`. This is the production run, not a test.