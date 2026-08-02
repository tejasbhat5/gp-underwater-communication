"""run_evaluation.py
Student C's evaluation bridge between evolve.py and the §9.3 statistics pipeline.

Responsibility:
  1. Load the GP campaign results produced by Student B's evolve.py
     (a JSON file with a list of run dicts, each containing a Pareto front).
  2. Pool all Pareto-front individuals across all runs.
  3. Select the single best tree using §9.2 ideal-point selection
     (from analysis.select_best_tree_from_pareto).
  4. Reconstruct the GPController from the tree's string representation.
  5. Evaluate the best GP tree AND the StaticPriorityHeuristic baseline on
     every combination of (5 scenarios) × (20 locked test seeds).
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
from .baselines import StaticPriorityHeuristic
from .episode import EpisodeRunner
from .gp import GPController, create_pset
from .metrics import critical_pdr, penalised_latency, weighted_pdr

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


def run_evaluation(
    campaign_path: str,
    seeds_path: str = "results/test_seeds.json",
    out_dir: str = "results",
    scenarios: Optional[List[str]] = None,
    n_seeds: Optional[int] = None,
) -> Dict[str, Any]:
    """Full Student C evaluation pipeline (§9.2 + §9.3 setup).

    Steps
    -----
    1. Load campaign results from evolve.py.
    2. Pool and select the best GP tree (§9.2 ideal-point).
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

    # ---- 2. Select best tree (§9.2) ----------------------------------------
    pool = pool_pareto_front(runs)
    if not pool:
        raise ValueError(
            "No Pareto-front individuals found in campaign file. "
            "Check that evolve.py completed successfully."
        )
    print(f"  Pareto pool size (across all runs): {len(pool)} individuals.")
    best = select_best_tree_from_pareto(pool)
    print(
        f"  Best tree selected: nodes={best['nodes']}, "
        f"fitness={[round(f, 4) for f in best['fitness']]}"
    )
    print(f"  Tree: {best['str']}")

    # ---- 3. Reconstruct GP controller --------------------------------------
    gp_controller = reconstruct_controller(best["str"])
    heuristic     = StaticPriorityHeuristic()
    runner        = EpisodeRunner()

    # ---- 3. Load test seeds ------------------------------------------------
    with open(seeds_path, "r", encoding="utf-8") as f:
        seeds: List[int] = json.load(f)
    if n_seeds is not None:
        seeds = seeds[:n_seeds]
        print(f"  Quick mode: using first {n_seeds} of {n_seeds + (len(seeds) - n_seeds)} seeds.")
    print(f"  Evaluating on {len(seeds)} test seeds × {len(scenarios)} scenarios ...")

    # ---- 5. Run all episodes ------------------------------------------------
    gp_by_seed: Dict[str, List[float]] = {
        f"{s}|{o}": [] for s in scenarios for o in OBJECTIVES
    }
    h_by_seed: Dict[str, List[float]] = {
        f"{s}|{o}": [] for s in scenarios for o in OBJECTIVES
    }

    for scenario in scenarios:
        for seed in seeds:
            # GP controller
            _, gp_blocks = runner.run_episode(gp_controller, scenario, seed)
            # Heuristic baseline
            _, h_blocks  = runner.run_episode(heuristic,      scenario, seed)

            for obj in OBJECTIVES:
                fn = _OBJ_FN[obj]
                gp_by_seed[f"{scenario}|{obj}"].append(fn(gp_blocks))
                h_by_seed[f"{scenario}|{obj}"].append(fn(h_blocks))

            print(
                f"    [{scenario} seed={seed}] "
                f"GP w-PDR={_OBJ_FN['weighted_pdr'](gp_blocks):.3f}  "
                f"H w-PDR={_OBJ_FN['weighted_pdr'](h_blocks):.3f}"
            )

    # ---- 6. Write per_seed_results.json ------------------------------------
    out = {"seeds": seeds, "gp": gp_by_seed, "heuristic": h_by_seed}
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
        # Normalise field names to match analysis.run_full_analysis expectations
        records = [
            {
                "generation": h["generation"],
                "fitness":    h.get("best_weighted_pdr", h.get("fitness", 0.0)),
                "latency":    h.get("best_latency_ms",   h.get("latency", 0.0)),
                "throughput": h.get("throughput", 0.0),
                "pdr":        h.get("best_critical_pdr", h.get("pdr", 0.0)),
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
