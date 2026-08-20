"""evolve.py
DEAP NSGA-II multiobjective evolution loop for UDC GP policies.

Aligned with Methodology §6.3 (Evolution configuration) and §6.4 (Fitness evaluation).
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import logging
import math
import os
import random
import statistics
from typing import Any, Dict, List, Tuple

import deap.gp as gp
from deap import base, creator, tools

from .episode import EpisodeRunner
from .gp import GPController, create_pset, configure_toolbox

logger = logging.getLogger(__name__)

# Training scenarios (Methodology §8)
TRAINING_SCENARIOS = ["normal", "cable_severed", "acoustic_degraded"]


def _front(pop: List[gp.PrimitiveTree]) -> List[gp.PrimitiveTree]:
    """Return the current NSGA-II first front, including exact duplicates."""
    return tools.sortNondominated(pop, len(pop), first_front_only=True)[0]


def _normalised_ideal_representative(
    front: List[gp.PrimitiveTree],
) -> gp.PrimitiveTree:
    """Choose one diagnostic representative without combining individuals.

    This mirrors the direction of the pre-declared ideal point (1, 0, 1), but
    uses training fitness only for convergence diagnostics.  It does *not*
    replace the validation-only policy selection in Section 9.2.
    """
    columns = list(zip(*(ind.fitness.values for ind in front)))
    lows = [min(col) for col in columns]
    highs = [max(col) for col in columns]

    def distance(ind: gp.PrimitiveTree) -> Tuple[float, int, str]:
        values = ind.fitness.values
        scaled = [
            0.0 if highs[i] == lows[i]
            else (values[i] - lows[i]) / (highs[i] - lows[i])
            for i in range(3)
        ]
        d = math.sqrt(
            (1.0 - scaled[0]) ** 2
            + scaled[1] ** 2
            + (1.0 - scaled[2]) ** 2
        )
        return d, len(ind), str(ind)

    return min(front, key=distance)


def _generation_record(
    generation: int,
    pop: List[gp.PrimitiveTree],
) -> Dict[str, Any]:
    """Capture sufficient raw data for reproducible G3 diagnostics."""
    front = _front(pop)
    representative = _normalised_ideal_representative(front)
    unique_population = len({str(ind) for ind in pop})
    duplicate_pct = 100.0 * (len(pop) - unique_population) / len(pop)
    population_fitness = [ind.fitness.values for ind in pop]

    return {
        "generation": generation,
        # Raw front values are retained so hypervolume can be recomputed with
        # one fixed, campaign-wide normalization after every run completes.
        "front_fitness": [list(ind.fitness.values) for ind in front],
        "front_size": len(front),
        "unique_front_size": len({str(ind) for ind in front}),
        "duplicate_pct": duplicate_pct,
        "population_mean_weighted_pdr": statistics.fmean(
            values[0] for values in population_fitness
        ),
        "population_mean_latency_ms": statistics.fmean(
            values[1] for values in population_fitness
        ),
        "population_mean_critical_pdr": statistics.fmean(
            values[2] for values in population_fitness
        ),
        "population_mean_nodes": statistics.fmean(len(ind) for ind in pop),
        "population_mean_height": statistics.fmean(ind.height for ind in pop),
        "representative": {
            "str": str(representative),
            "nodes": len(representative),
            "height": representative.height,
            "fitness": list(representative.fitness.values),
        },
    }


def _hypervolume_3d_minimisation(
    points: List[List[float]], reference: Tuple[float, float, float]
) -> float:
    """Exact union volume of 3-D minimisation boxes ending at reference."""
    rx, ry, rz = reference
    clipped = [
        (float(x), float(y), float(z))
        for x, y, z in points
        if x <= rx and y <= ry and z <= rz
    ]
    if not clipped:
        return 0.0

    xs = sorted({p[0] for p in clipped} | {rx})
    volume = 0.0
    for x0, x1 in zip(xs, xs[1:]):
        active_x = [p for p in clipped if p[0] <= x0]
        ys = sorted({p[1] for p in active_x} | {ry})
        area = 0.0
        for y0, y1 in zip(ys, ys[1:]):
            active_z = [p[2] for p in active_x if p[1] <= y0]
            if active_z:
                area += (y1 - y0) * (rz - min(active_z))
        volume += (x1 - x0) * area
    return volume


def _mean_ci95(values: List[float]) -> Dict[str, float]:
    """Mean and two-sided 95% Student-t CI across independent runs."""
    mean = statistics.fmean(values)
    if len(values) < 2:
        return {"mean": mean, "ci95_low": mean, "ci95_high": mean}
    # Critical values for n=2..30; n=20 (df=19) is the production case.
    t975 = {
        1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571,
        6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228,
        11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131,
        16: 2.120, 17: 2.110, 18: 2.101, 19: 2.093, 20: 2.086,
        21: 2.080, 22: 2.074, 23: 2.069, 24: 2.064, 25: 2.060,
        26: 2.056, 27: 2.052, 28: 2.048, 29: 2.045,
    }.get(len(values) - 1, 1.960)
    half_width = t975 * statistics.stdev(values) / math.sqrt(len(values))
    return {
        "mean": mean,
        "ci95_low": mean - half_width,
        "ci95_high": mean + half_width,
    }


def build_convergence_report(results: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Compute reproducible G3 curves from the raw per-generation fronts.

    Section 10.4 requires hypervolume convergence but does not prescribe a
    reference point.  We therefore retain the convention in report metadata:
    all front values are normalized once using campaign-wide observed bounds,
    maximization objectives are converted to losses, and reference=(1.1,1.1,1.1).
    This fixed transform makes generations comparable without claiming an
    unspecified numerical plateau threshold.
    """
    if not results:
        raise ValueError("cannot build convergence report for an empty campaign")
    all_points = [
        point
        for run in results
        for record in run["history"]
        for point in record["front_fitness"]
    ]
    lows = [min(point[i] for point in all_points) for i in range(3)]
    highs = [max(point[i] for point in all_points) for i in range(3)]

    def loss_point(point: List[float]) -> List[float]:
        scaled = [
            0.0 if highs[i] == lows[i]
            else (point[i] - lows[i]) / (highs[i] - lows[i])
            for i in range(3)
        ]
        return [1.0 - scaled[0], scaled[1], 1.0 - scaled[2]]

    for run in results:
        for record in run["history"]:
            record["hypervolume"] = _hypervolume_3d_minimisation(
                [loss_point(point) for point in record["front_fitness"]],
                (1.1, 1.1, 1.1),
            )

    generations = sorted(
        {record["generation"] for run in results for record in run["history"]}
    )
    fields = {
        "hypervolume": lambda r: r["hypervolume"],
        "front_size": lambda r: float(r["front_size"]),
        "duplicate_pct": lambda r: r["duplicate_pct"],
        "mean_nodes": lambda r: r["population_mean_nodes"],
        "mean_height": lambda r: r["population_mean_height"],
        "representative_weighted_pdr": lambda r: r["representative"]["fitness"][0],
        "representative_latency_ms": lambda r: r["representative"]["fitness"][1],
        "representative_critical_pdr": lambda r: r["representative"]["fitness"][2],
    }
    curves = []
    for generation in generations:
        records = [
            record
            for run in results
            for record in run["history"]
            if record["generation"] == generation
        ]
        row: Dict[str, Any] = {"generation": generation, "n_runs": len(records)}
        for name, getter in fields.items():
            row[name] = _mean_ci95([getter(record) for record in records])
        curves.append(row)

    return {
        "schema_version": 1,
        "run_count": len(results),
        "hypervolume": {
            "objective_directions": ["max", "min", "max"],
            "normalization": "fixed min-max bounds over all saved campaign fronts",
            "observed_lows": lows,
            "observed_highs": highs,
            "loss_space_reference_point": [1.1, 1.1, 1.1],
        },
        "duplicate_definition": (
            "100 * (population size - unique exact tree strings) / population size"
        ),
        "ci_method": "two-sided 95% Student-t CI across independent runs",
        "plateau_rule": None,
        "plateau_note": (
            "Methodology requires a plateau in at least 15/20 runs but does not "
            "define a numerical plateau threshold; curves are reported without "
            "an invented automatic pass/fail decision."
        ),
        "curves": curves,
    }


def _write_checkpoint(path: str, results: List[Dict[str, Any]]) -> None:
    """Atomically preserve completed runs so a long campaign can resume safely."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    temporary = f"{path}.tmp"
    with open(temporary, "w", encoding="utf-8") as stream:
        json.dump(sorted(results, key=lambda run: run["run_index"]), stream, indent=2)
    os.replace(temporary, path)


def training_seeds_for_run(run_index: int, seeds_k: int = 3) -> List[int]:
    """Return this run's fixed fitness seeds from the locked 1..500 pool."""
    if run_index < 0 or seeds_k <= 0:
        raise ValueError("run_index must be non-negative and seeds_k positive")
    first_seed = 1 + run_index * seeds_k
    seeds = list(range(first_seed, first_seed + seeds_k))
    if seeds[-1] > 500:
        raise ValueError("training evaluation seeds must remain within 1..500")
    return seeds


# Create DEAP Fitness & Individual types safely
if not hasattr(creator, "FitnessMulti"):
    # Objective weights: max weighted_pdr (+1), min penalised_latency (-1), max critical_pdr (+1)
    creator.create("FitnessMulti", base.Fitness, weights=(1.0, -1.0, 1.0))

if not hasattr(creator, "Individual"):
    creator.create("Individual", gp.PrimitiveTree, fitness=creator.FitnessMulti)


def evaluate_individual(
    ind: gp.PrimitiveTree,
    pset: gp.PrimitiveSetTyped,
    seeds: List[int],
    config_path: str = "config/default.yaml",
) -> Tuple[float, float, float]:
    """Evaluates an individual across K seeds x 3 training scenarios = 9 episodes.

    Returns:
        (mean_weighted_pdr, mean_penalised_latency, mean_critical_pdr)
    """
    controller = GPController(tree=ind, pset=pset)
    runner = EpisodeRunner(config_path=config_path)

    total_w_pdr = 0.0
    total_lat = 0.0
    total_crit = 0.0
    count = 0

    for seed in seeds:
        for sc in TRAINING_SCENARIOS:
            res, _ = runner.run_episode(controller, sc, seed)
            total_w_pdr += res.weighted_pdr
            total_lat += res.penalised_latency_ms
            total_crit += res.critical_pdr
            count += 1

    return (
        total_w_pdr / count,
        total_lat / count,
        total_crit / count,
    )


def run_one_evolution(
    run_index: int,
    pop_size: int = 48,
    generations: int = 40,
    seeds_k: int = 3,
    config_path: str = "config/default.yaml",
) -> Dict[str, Any]:
    """Runs a single GP evolution run with seed 1000 + run_index.

    Uses the properly configured toolbox from gp.configure_toolbox() which
    provides:
    - gen_grow_typed for Ctx-aware tree generation (avoids genHalfAndHalf crash)
    - gp.staticLimit with height-based depth limiting
    - selDoubleTournament for mating selection (§6.3 parsimony pressure)
    - selNSGA2 for survival selection (§6.3)

    Returns dictionary containing run history, Pareto front, and generation logs.
    """
    run_seed = 1000 + run_index
    random.seed(run_seed)

    # Fixed 3 seeds for fitness evaluation during this run
    eval_seeds = training_seeds_for_run(run_index, seeds_k)
    if pop_size % 4 != 0:
        raise ValueError("population size must be divisible by 4 for selTournamentDCD")

    pset = create_pset()
    toolbox = configure_toolbox(pset, config={"population_size": pop_size})

    # Initial population
    pop = toolbox.population(n=pop_size)

    # Initial evaluation
    for ind in pop:
        ind.fitness.values = evaluate_individual(ind, pset, eval_seeds, config_path)

    pop = toolbox.select(pop, len(pop))

    history: List[Dict[str, Any]] = [_generation_record(0, pop)]

    for gen in range(1, generations + 1):
        # Mating selection: selDoubleTournament with parsimony pressure (§6.3)
        # The methodology explicitly mandates DCD mating. The exact
        # composition with double-tournament parsimony is pending approval,
        # so parsimony is registered in the toolbox but not silently composed.
        offspring = toolbox.mating_select(pop, len(pop))
        offspring = [toolbox.clone(ind) for ind in offspring]

        # Apply Crossover and Mutation
        for i in range(0, len(offspring) - 1, 2):
            if random.random() < 0.7:
                offspring[i], offspring[i + 1] = toolbox.mate(
                    offspring[i], offspring[i + 1]
                )
                del offspring[i].fitness.values
                del offspring[i + 1].fitness.values

        for i in range(len(offspring)):
            if random.random() < 0.2:
                offspring[i], = toolbox.mutate(offspring[i])
                del offspring[i].fitness.values

        # Evaluate invalid offspring
        invalid_ind = [ind for ind in offspring if not ind.fitness.valid]
        for ind in invalid_ind:
            ind.fitness.values = evaluate_individual(ind, pset, eval_seeds, config_path)

        # Environmental selection (NSGA-II)
        pop = toolbox.select(pop + offspring, pop_size)

        history.append(_generation_record(gen, pop))

    # Return Pareto front individuals as string representations + fitnesses
    pareto_front = tools.sortNondominated(pop, len(pop), first_front_only=True)[0]
    pareto_data = []
    for ind in pareto_front:
        pareto_data.append({
            "str": str(ind),
            "nodes": len(ind),
            "height": ind.height,
            "fitness": list(ind.fitness.values),
        })

    return {
        "run_index": run_index,
        "run_seed": run_seed,
        "training_seeds": eval_seeds,
        "history": history,
        "pareto_front": pareto_data,
    }


def run_campaign(
    n_runs: int = 20,
    pop_size: int = 48,
    generations: int = 40,
    max_workers: int = 4,
    checkpoint_path: str | None = None,
) -> List[Dict[str, Any]]:
    """Runs parallel multi-run GP campaign over n_runs."""
    results: List[Dict[str, Any]] = []
    logger.info("Starting GP evolution campaign: %d runs, %d pop, %d gens", n_runs, pop_size, generations)

    with ProcessPoolExecutor(max_workers=max_workers) as executor:
        futures = [
            executor.submit(run_one_evolution, r, pop_size, generations)
            for r in range(n_runs)
        ]
        for future in as_completed(futures):
            result = future.result()
            results.append(result)
            logger.info(
                "Completed run %d (%d/%d)",
                result["run_index"], len(results), n_runs,
            )
            if checkpoint_path is not None:
                _write_checkpoint(checkpoint_path, results)

    return sorted(results, key=lambda run: run["run_index"])
