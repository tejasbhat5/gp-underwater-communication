"""evolve.py
DEAP NSGA-II multiobjective evolution loop for UDC GP policies.

Aligned with Methodology §6.3 (Evolution configuration) and §6.4 (Fitness evaluation).
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
import logging
import random
from typing import Any, Dict, List, Tuple

import deap.gp as gp
from deap import base, creator, tools

from .episode import EpisodeRunner
from .gp import GPController, GPPrimitiveSet

logger = logging.getLogger(__name__)

# Training scenarios (Methodology §8)
TRAINING_SCENARIOS = ["normal", "cable_severed", "acoustic_degraded"]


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

    Returns dictionary containing run history, Pareto front, and generation logs.
    """
    run_seed = 1000 + run_index
    random.seed(run_seed)

    # Fixed 3 seeds for fitness evaluation during this run
    eval_seeds = [run_seed * 10 + i for i in range(seeds_k)]

    gp_pset = GPPrimitiveSet()
    pset = gp_pset.pset

    toolbox = base.Toolbox()
    toolbox.register("expr", gp.genHalfAndHalf, pset=pset, min_=1, max_=3)
    toolbox.register("individual", tools.initIterate, creator.Individual, toolbox.expr)
    toolbox.register("population", tools.initRepeat, list, toolbox.individual)

    # Operators
    toolbox.register("mate", gp.cxOnePoint)
    toolbox.register("expr_mut", gp.genFull, min_=0, max_=2)
    toolbox.register("mutate", gp.mutUniform, expr=toolbox.expr_mut, pset=pset)
    toolbox.decorate("mate", gp.staticLimit(key=len, max_value=6))
    toolbox.decorate("mutate", gp.staticLimit(key=len, max_value=6))

    toolbox.register("select", tools.selNSGA2)

    # Initial population
    pop = toolbox.population(n=pop_size)

    # Initial evaluation
    for ind in pop:
        ind.fitness.values = evaluate_individual(ind, pset, eval_seeds, config_path)

    pop = toolbox.select(pop, len(pop))

    history: List[Dict[str, Any]] = []

    for gen in range(1, generations + 1):
        offspring = tools.selTournamentDCD(pop, len(pop))
        offspring = [toolbox.clone(ind) for ind in offspring]

        # Apply Crossover and Mutation
        for i in range(0, len(offspring) - 1, 2):
            if random.random() < 0.7:
                toolbox.mate(offspring[i], offspring[i + 1])
                del offspring[i].fitness.values
                del offspring[i + 1].fitness.values

        for i in range(len(offspring)):
            if random.random() < 0.2:
                toolbox.mutate(offspring[i])
                del offspring[i].fitness.values

        # Evaluate invalid offspring
        invalid_ind = [ind for ind in offspring if not ind.fitness.valid]
        for ind in invalid_ind:
            ind.fitness.values = evaluate_individual(ind, pset, eval_seeds, config_path)

        # Environmental selection (NSGA-II)
        pop = toolbox.select(pop + offspring, pop_size)

        # Record best fitness per gen
        best_w_pdr = max(ind.fitness.values[0] for ind in pop)
        best_lat = min(ind.fitness.values[1] for ind in pop)
        best_crit = max(ind.fitness.values[2] for ind in pop)

        history.append({
            "generation": gen,
            "best_weighted_pdr": best_w_pdr,
            "best_latency_ms": best_lat,
            "best_critical_pdr": best_crit,
        })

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
        "history": history,
        "pareto_front": pareto_data,
    }


def run_campaign(
    n_runs: int = 20,
    pop_size: int = 48,
    generations: int = 40,
    max_workers: int = 4,
) -> List[Dict[str, Any]]:
    """Runs parallel multi-run GP campaign over n_runs."""
    results: List[Dict[str, Any]] = []
    logger.info("Starting GP evolution campaign: %d runs, %d pop, %d gens", n_runs, pop_size, generations)

    with ProcessPoolExecutor(max_workers=max_workers) as executor:
        futures = [
            executor.submit(run_one_evolution, r, pop_size, generations)
            for r in range(n_runs)
        ]
        for f in futures:
            results.append(f.result())

    return results
