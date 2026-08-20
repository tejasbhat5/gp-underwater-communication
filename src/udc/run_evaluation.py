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
from pathlib import Path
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

# Supervisor-approved seed map (2026-08-20). The methodology's original
# 501..600 validation pool is superseded by 820..839 so validation cannot
# reuse training (1..500) or calibration (800..819) observations.
LOCKED_VALIDATION_SEEDS = list(range(820, 840))
DEFAULT_VALIDATION_SEEDS_PATH = Path("results/validation_seeds.json")
DEFAULT_SELECTIONS_PATH = Path("results/logs/selected_policies.json")
SELECTION_RULE = (
    "Per run, normalize the three validation objectives to [0,1] across "
    "that run's Pareto front; minimize Euclidean distance to ideal point "
    "(1,0,1); break ties by smaller node count."
)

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


def load_locked_validation_seeds(
    path: str | Path = DEFAULT_VALIDATION_SEEDS_PATH,
) -> List[int]:
    """Load and verify the supervisor-frozen validation band 820..839."""
    with Path(path).open("r", encoding="utf-8") as stream:
        seeds = json.load(stream)
    if seeds != LOCKED_VALIDATION_SEEDS:
        raise ValueError(
            "validation seed file must contain exactly the locked band "
            "820..839 in ascending order"
        )
    return seeds


def _validate_validation_seeds(validation_seeds: List[int]) -> None:
    """Reject empty, duplicate, or out-of-band validation seed sets."""
    if not validation_seeds:
        raise ValueError("validation seeds must not be empty")
    if len(set(validation_seeds)) != len(validation_seeds):
        raise ValueError("validation seeds must not contain duplicates")
    if any(seed not in LOCKED_VALIDATION_SEEDS for seed in validation_seeds):
        raise ValueError("validation seeds must be within 820..839")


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
    _validate_validation_seeds(validation_seeds)

    run_indices = [run.get("run_index") for run in runs]
    if any(index is None for index in run_indices):
        raise ValueError("every campaign run must have a run_index")
    if len(set(run_indices)) != len(run_indices):
        raise ValueError("campaign run_index values must be unique")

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
            "selection_rule": SELECTION_RULE,
            "validated_candidate_count": len(validated_front),
            "policy": select_best_tree_from_pareto(validated_front),
        })
    return selected


def run_validation_selection(
    campaign_path: str,
    validation_seeds_path: str | Path = DEFAULT_VALIDATION_SEEDS_PATH,
    out_path: str | Path = DEFAULT_SELECTIONS_PATH,
    config_path: str = "config/default.yaml",
) -> Dict[str, Any]:
    """Select and save one policy per run without reading any test seeds."""
    runs = load_campaign(campaign_path)
    if not pool_pareto_front(runs):
        raise ValueError(
            "No Pareto-front individuals found in campaign file. "
            "Check that evolve.py completed successfully."
        )
    validation_seeds = load_locked_validation_seeds(validation_seeds_path)
    selected = select_run_policies(runs, validation_seeds, config_path)
    payload = {
        "campaign_path": str(campaign_path),
        "validation_seed_file": str(validation_seeds_path),
        "validation_seeds": validation_seeds,
        "selection_rule": SELECTION_RULE,
        "test_seed_file_read": False,
        "selected_policy_count": len(selected),
        "selected_policies": selected,
    }
    destination = Path(out_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def load_frozen_selections(
    path: str | Path = DEFAULT_SELECTIONS_PATH,
) -> List[Dict[str, Any]]:
    """Load selections frozen before the final test-seed file is opened."""
    with Path(path).open("r", encoding="utf-8") as stream:
        payload = json.load(stream)
    if payload.get("validation_seeds") != LOCKED_VALIDATION_SEEDS:
        raise ValueError("frozen selections do not use validation seeds 820..839")
    if payload.get("test_seed_file_read") is not False:
        raise ValueError("selection artifact does not prove test seeds stayed sealed")
    selected = payload.get("selected_policies")
    if not isinstance(selected, list) or not selected:
        raise ValueError("frozen selection artifact contains no selected policies")
    if payload.get("selected_policy_count") != len(selected):
        raise ValueError("frozen selected-policy count is inconsistent")
    run_indices = [item.get("run_index") for item in selected]
    if any(index is None for index in run_indices):
        raise ValueError("frozen selection is missing a run_index")
    if len(set(run_indices)) != len(run_indices):
        raise ValueError("frozen selections contain duplicate run_index values")
    if any(
        item.get("validation_seeds") != LOCKED_VALIDATION_SEEDS
        for item in selected
    ):
        raise ValueError("a frozen policy was not selected on all seeds 820..839")
    return selected


def run_evaluation(
    campaign_path: str,
    seeds_path: str = "results/test_seeds.json",
    out_dir: str = "results",
    scenarios: Optional[List[str]] = None,
    n_seeds: Optional[int] = None,
    validation_seeds: Optional[List[int]] = None,
    validation_seeds_path: str | Path = DEFAULT_VALIDATION_SEEDS_PATH,
    selected_policies_path: Optional[str | Path] = None,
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
    if selected_policies_path is not None:
        selected = load_frozen_selections(selected_policies_path)
        print(f"  Loaded {len(selected)} policy/policies frozen on validation data.")
    else:
        if n_seeds is None:
            raise ValueError(
                "production test evaluation requires a frozen selection "
                "artifact created before test seeds are opened"
            )
        if validation_seeds is None:
            validation_seeds = load_locked_validation_seeds(validation_seeds_path)
        selected = select_run_policies(runs, validation_seeds, config_path)
        print(
            f"  Selected {len(selected)} policy/policies independently on "
            "validation data for this non-production smoke evaluation."
        )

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
        records = []
        for h in history:
            representative = h.get("representative", {})
            rep_fitness = representative.get("fitness")
            records.append({
                "generation": h["generation"],
                "fitness": (
                    rep_fitness[0] if rep_fitness is not None
                    else h.get("best_weighted_pdr", 0.0)
                ),
                "latency": (
                    rep_fitness[1] if rep_fitness is not None
                    else h.get("best_latency_ms", 0.0)
                ),
                "throughput": h.get("best_throughput_mbps", 0.0),
                "pdr": (
                    rep_fitness[2] if rep_fitness is not None
                    else h.get("best_critical_pdr", 0.0)
                ),
                "hypervolume": h.get("hypervolume"),
                "front_size": h.get("front_size"),
                "duplicate_pct": h.get("duplicate_pct"),
                "nodes": representative.get("nodes"),
                "height": representative.get("height"),
            })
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
        "--validation-seeds",
        default=str(DEFAULT_VALIDATION_SEEDS_PATH),
        help="Locked validation seed file (must contain 820..839).",
    )
    parser.add_argument(
        "--selections",
        default=str(DEFAULT_SELECTIONS_PATH),
        help="Frozen validation-selection artifact.",
    )
    parser.add_argument(
        "--select-only",
        action="store_true",
        help=(
            "Select and freeze one policy per run on validation seeds only; "
            "do not open or evaluate test seeds."
        ),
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

    if args.select_only:
        selection_result = run_validation_selection(
            campaign_path=args.campaign,
            validation_seeds_path=args.validation_seeds,
            out_path=args.selections,
        )
        print(
            f"\nDone. {selection_result['selected_policy_count']} policies "
            "selected without opening test seeds."
        )
        raise SystemExit(0)

    result = run_evaluation(
        campaign_path=args.campaign,
        seeds_path=args.seeds,
        out_dir=args.out_dir,
        n_seeds=args.n_seeds,
        validation_seeds_path=args.validation_seeds,
        selected_policies_path=(
            args.selections if args.n_seeds is None else None
        ),
    )
    print(f"\nDone. {len(result['seeds'])} seeds evaluated.")
    print("Next: python -m src.udc.analysis --mode gp_vs_heuristic")
