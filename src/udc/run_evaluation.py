"""run_evaluation.py
Student C's evaluation bridge between evolve.py and the §9.3 statistics pipeline.

Responsibility:
  1. Load the GP campaign results produced by Student B's evolve.py
     (a JSON file with a list of run dicts, each containing a Pareto front).
  2. Evaluate each run's Pareto front independently on validation seeds.
  3. Select exactly one tree per run using the §9.2 ideal-point rule.
  4. Reconstruct the GPController from the tree's string representation.
  5. Map run i's selected tree to test seed i and evaluate GP, heuristic,
     and random baselines on all five scenarios.
  6. Write results/logs/per_seed_results.json in the format expected by
     analysis.run_gp_vs_heuristic (see DATA_FORMAT.md).
  7. Optionally also write the per-generation convergence log for each run
     (results/logs/gp_run_{scenario}.json) for use with run_full_analysis.

Usage:
    python -m src.udc.run_evaluation \\
        --campaign results/logs/campaign_results.json \\
        --seeds    results/test_seeds.json \\
        --out-dir  results

References:
    - Methodology §9.2 (best-tree selection)
    - Methodology §9.3 (hypothesis test pipeline)
    - DATA_FORMAT.md (output schema)
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

import deap.gp as deap_gp

from .analysis import select_best_tree_from_pareto
from .baselines import RandomBaseline, StaticPriorityHeuristic
from .episode import EpisodeRunner
from .gp import GPController, create_pset
from .metrics import critical_pdr, penalised_latency, weighted_pdr
from .evolve import TRAINING_SCENARIOS

# Canonical test scenarios and objectives (§9.3 declared family)
SCENARIOS  = ["normal", "cable_severed", "acoustic_degraded",
               "acoustic_jamming", "compound_failure"]
OBJECTIVES = ["weighted_pdr", "penalised_latency", "critical_pdr"]

_OBJ_FN = {
    "weighted_pdr":      weighted_pdr,
    "penalised_latency": penalised_latency,
    "critical_pdr":      critical_pdr,
}


# ---------------------------------------------------------------------------
# Public functions
# ---------------------------------------------------------------------------

def load_campaign(path: str) -> List[Dict[str, Any]]:
    """Load GP campaign results JSON produced by evolve.py.

    Expected format: a JSON list of run-dicts, each containing at minimum:
        {
            "run_index": int,
            "pareto_front": [
                {"str": "<tree string>", "nodes": int, "fitness": [f0, f1, f2]},
                ...
            ],
            "history": [...]   # optional per-generation records
        }
    See DATA_FORMAT.md §Campaign Results for full spec.
    """
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        data = [data]
    return data


def pool_pareto_front(runs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Collect all Pareto-front individuals across all runs into one pool.

    Individuals from different runs may dominate each other; the §9.2
    selection criterion (ideal-point distance) handles this automatically.
    """
    pool: List[Dict[str, Any]] = []
    for run in runs:
        for ind in run.get("pareto_front", []):
            if "fitness" in ind and "str" in ind:
                pool.append(ind)
    return pool


def reconstruct_controller(
    tree_str: str,
    defer_threshold: float = 0.0,
) -> GPController:
    """Rebuild a GPController from its DEAP tree string representation.

    Parameters
    ----------
    tree_str : str
        The string produced by ``str(individual)`` in DEAP, e.g.
        ``"add(snr_norm(ctx), priority_norm(ctx))"``.
    defer_threshold : float
        Score below which the controller HOLDs rather than routing.

    Returns
    -------
    GPController
        Ready-to-use controller implementing the Controller protocol.
    """
    pset = create_pset()
    tree = deap_gp.PrimitiveTree.from_string(tree_str, pset)
    return GPController(tree=tree, pset=pset, defer_threshold=defer_threshold)


def select_run_policies(
    runs: List[Dict[str, Any]],
    validation_seeds: List[int],
    config_path: str = "config/default.yaml",
) -> List[Dict[str, Any]]:
    """Select one policy per run using validation data only (§9.2)."""
    if not validation_seeds or any(seed < 501 or seed > 600 for seed in validation_seeds):
        raise ValueError("validation seeds must be within 501..600")

    runner = EpisodeRunner(config_path=config_path)
    selected: List[Dict[str, Any]] = []
    for run in sorted(runs, key=lambda item: item.get("run_index", 0)):
        validated_front: List[Dict[str, Any]] = []
        for ind in run.get("pareto_front", []):
            if "str" not in ind:
                continue
            controller = reconstruct_controller(ind["str"])
            totals = [0.0, 0.0, 0.0]
            count = 0
            for seed in validation_seeds:
                for scenario in TRAINING_SCENARIOS:
                    result, _ = runner.run_episode(controller, scenario, seed)
                    totals[0] += result.weighted_pdr
                    totals[1] += result.penalised_latency_ms
                    totals[2] += result.critical_pdr
                    count += 1
            candidate = dict(ind)
            candidate["training_fitness"] = ind.get("fitness")
            candidate["fitness"] = [value / count for value in totals]
            validated_front.append(candidate)
        if not validated_front:
            raise ValueError(f"run {run.get('run_index')} has no valid Pareto individuals")
        selected.append({
            "run_index": run.get("run_index"),
            "validation_seeds": list(validation_seeds),
            "policy": select_best_tree_from_pareto(validated_front),
        })
    return selected


def run_evaluation(
    campaign_path: str,
    seeds_path: str = "results/test_seeds.json",
    out_dir: str = "results",
    scenarios: Optional[List[str]] = None,
    n_seeds: Optional[int] = None,
    validation_seeds: Optional[List[int]] = None,
    config_path: str = "config/default.yaml",
) -> Dict[str, Any]:
    """Full Student C evaluation pipeline (§9.2 + §9.3 setup).

    Steps
    -----
    1. Load campaign results from evolve.py.
    2. Select one tree independently from each run (§9.2 ideal-point).
    3. Load the test seeds (all 20, or first n_seeds if specified).
    4. For each scenario × seed: run GP controller AND heuristic.
    5. Write per_seed_results.json (consumed by run_gp_vs_heuristic).
    6. Optionally write per-run convergence logs.

    Parameters
    ----------
    n_seeds : int, optional
        Use only the first n_seeds test seeds. Default: use all seeds.
        Set to a small number (e.g. 5) for fast smoke-test runs.

    Returns
    -------
    dict
        The per_seed_results structure (same as written to disk).
    """
    if scenarios is None:
        scenarios = SCENARIOS

    # ---- 1. Load campaign --------------------------------------------------
    print(f"Loading campaign from {campaign_path} ...")
    runs = load_campaign(campaign_path)
    print(f"  {len(runs)} run(s) loaded.")

    # ---- 2. Select one policy per run (§9.2) -------------------------------
    if not pool_pareto_front(runs):
        raise ValueError(
            "No Pareto-front individuals found in campaign file. "
            "Check that evolve.py completed successfully."
        )
    if validation_seeds is None:
        validation_seeds = list(range(501, 601))
    selected = select_run_policies(runs, validation_seeds, config_path)
    print(f"  Selected {len(selected)} policy/policies independently on validation data.")

    heuristic = StaticPriorityHeuristic.from_config(config_path)
    runner = EpisodeRunner(config_path=config_path)

    # ---- 3. Load test seeds ------------------------------------------------
    with open(seeds_path, "r", encoding="utf-8") as f:
        seeds: List[int] = json.load(f)
    if n_seeds is not None:
        seeds = seeds[:n_seeds]
        selected = selected[:n_seeds]
        if len(seeds) != n_seeds or len(selected) != n_seeds:
            raise ValueError("quick evaluation requires one run per requested test seed")
    else:
        expected_test_seeds = list(range(900, 920))
        if seeds != expected_test_seeds:
            raise ValueError("production evaluation requires locked test seeds 900..919")
        if len(selected) != 20:
            raise ValueError("production evaluation requires exactly 20 selected policies")
    print(f"  Evaluating on {len(seeds)} test seeds × {len(scenarios)} scenarios ...")

    # ---- 5. Run all episodes ------------------------------------------------
    gp_by_seed: Dict[str, List[float]] = {
        f"{s}|{o}": [] for s in scenarios for o in OBJECTIVES
    }
    h_by_seed: Dict[str, List[float]] = {
        f"{s}|{o}": [] for s in scenarios for o in OBJECTIVES
    }
    random_by_seed: Dict[str, List[float]] = {
        f"{s}|{o}": [] for s in scenarios for o in OBJECTIVES
    }

    for scenario in scenarios:
        for seed, selection in zip(seeds, selected):
            gp_controller = reconstruct_controller(selection["policy"]["str"])
            # GP controller
            _, gp_blocks = runner.run_episode(gp_controller, scenario, seed)
            # Heuristic baseline
            _, h_blocks  = runner.run_episode(heuristic,      scenario, seed)
            # Uniform random baseline, deterministically paired by seed.
            _, random_blocks = runner.run_episode(
                RandomBaseline(seed=seed), scenario, seed
            )

            for obj in OBJECTIVES:
                fn = _OBJ_FN[obj]
                gp_by_seed[f"{scenario}|{obj}"].append(fn(gp_blocks))
                h_by_seed[f"{scenario}|{obj}"].append(fn(h_blocks))
                random_by_seed[f"{scenario}|{obj}"].append(fn(random_blocks))

            print(
                f"    [{scenario} seed={seed}] "
                f"GP w-PDR={_OBJ_FN['weighted_pdr'](gp_blocks):.3f}  "
                f"H w-PDR={_OBJ_FN['weighted_pdr'](h_blocks):.3f}"
            )

    # ---- 6. Write per_seed_results.json ------------------------------------
    out = {
        "seeds": seeds,
        "policy_runs": [item["run_index"] for item in selected],
        "evaluation_pairs": [
            {"run_index": item["run_index"], "test_seed": seed}
            for seed, item in zip(seeds, selected)
        ],
        "selected_policies": selected,
        "gp": gp_by_seed,
        "heuristic": h_by_seed,
        "random": random_by_seed,
    }
    os.makedirs(f"{out_dir}/logs", exist_ok=True)
    out_path = f"{out_dir}/logs/per_seed_results.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(f"\nper_seed_results.json -> {out_path}")

    # ---- 7. Write per-run convergence logs (for run_full_analysis) ---------
    for run in runs:
        history = run.get("history", [])
        if not history:
            continue
        # Map correct Methodology 6.2 objectives
        records = [
            {
                "generation": h["generation"],
                "fitness": h.get("best_weighted_pdr", 0.0),
                "latency": h.get("best_latency_ms", 0.0),
                "throughput": h.get("best_throughput_mbps", 0.0),
                "pdr": h.get("best_critical_pdr", 0.0),
            }
            for h in history
        ]
        log_path = f"{out_dir}/logs/gp_run_{run['run_index']}.json"
        with open(log_path, "w", encoding="utf-8") as f:
            json.dump(records, f, indent=2)
    print(f"Convergence logs -> {out_dir}/logs/gp_run_*.json")

    return out


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description=(
            "Student C §9.2/§9.3 evaluation bridge. "
            "Selects best GP tree from evolve.py Pareto front and evaluates "
            "it on all test scenarios x seeds, writing per_seed_results.json."
        )
    )
    parser.add_argument(
        "--campaign",
        default="results/logs/campaign_results.json",
        help="Path to campaign_results.json from evolve.py (default: results/logs/campaign_results.json)",
    )
    parser.add_argument(
        "--seeds",
        default="results/test_seeds.json",
        help="Path to test_seeds.json (default: results/test_seeds.json)",
    )
    parser.add_argument(
        "--out-dir",
        default="results",
        help="Output directory (default: results/).",
    )
    parser.add_argument(
        "--n-seeds",
        type=int,
        default=None,
        help=(
            "Use only the first N test seeds (default: all 20). "
            "Set e.g. --n-seeds 5 for a fast smoke-test run."
        ),
    )
    args = parser.parse_args()

    result = run_evaluation(
        campaign_path=args.campaign,
        seeds_path=args.seeds,
        out_dir=args.out_dir,
        n_seeds=args.n_seeds,
    )
    print(f"\nDone. {len(result['seeds'])} seeds evaluated.")
    print("Next: python -m src.udc.analysis --mode gp_vs_heuristic")
