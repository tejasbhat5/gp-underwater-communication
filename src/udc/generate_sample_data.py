"""generate_sample_data.py
Produces fake data so metrics.py / analysis.py / run_evaluation.py
can be built and tested WITHOUT waiting on Student A or Student B.

Functions
---------
generate_convergence_log  : per-generation JSON for run_full_analysis
generate_fake_blocks      : BlockRecord-shaped dicts for metrics tests
generate_fake_campaign    : campaign_results.json for run_evaluation (pipeline demo)
"""

from __future__ import annotations

import json
import math
import os
import random
from typing import Any, Dict, List


# ---------------------------------------------------------------------------
# 1. Per-generation convergence log (for run_full_analysis)
# ---------------------------------------------------------------------------

def generate_convergence_log(
    path: str = "results/logs/sample_experiment.json",
    generations: int = 50,
    seed: int = 1,
) -> None:
    """Generate a fake per-generation convergence log consumed by run_full_analysis."""
    rng = random.Random(seed)
    records: List[Dict[str, Any]] = []
    fitness = 0.3
    for g in range(generations):
        fitness = min(0.98, fitness + rng.uniform(0.0, 0.02))
        records.append(
            {
                "generation": g,
                "fitness": round(fitness, 4),
                "latency": round(120 - g * 1.1 + rng.uniform(-5, 5), 2),
                "throughput": round(40 + g * 0.6 + rng.uniform(-3, 3), 2),
                "pdr": round(
                    min(0.99, 0.5 + g * 0.008 + rng.uniform(-0.02, 0.02)), 4
                ),
            }
        )
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(records, f, indent=2)
    print(f"Wrote {len(records)} fake generation records -> {path}")


# ---------------------------------------------------------------------------
# 2. Fake block records (for metrics unit tests)
# ---------------------------------------------------------------------------

def generate_fake_blocks(n: int = 200, seed: int = 1) -> List[Dict[str, Any]]:
    """Fake BlockRecord-shaped dicts for metrics.py unit testing."""
    rng = random.Random(seed)
    blocks: List[Dict[str, Any]] = []
    for _ in range(n):
        priority = rng.choices([0, 1, 2, 3], weights=[0.1, 0.2, 0.3, 0.4])[0]
        ttl = rng.uniform(500, 5000)
        delivered = rng.random() < [0.95, 0.9, 0.8, 0.7][priority]
        latency = rng.uniform(10, ttl * 0.8) if delivered else 0.0
        blocks.append(
            {
                "priority": priority,
                "delivered": delivered,
                "latency_ms": latency,
                "ttl_ms": ttl,
            }
        )
    return blocks


# ---------------------------------------------------------------------------
# 3. Fake GP campaign results (for run_evaluation pipeline demo)
# ---------------------------------------------------------------------------

# Hand-crafted trees that actually work with the current gp.py API.
# These represent "plausible evolved individuals" — they can be compiled
# and evaluated for real by run_evaluation.py.
_DEMO_TREES = [
    # Best-performing tree: combines SNR quality + block urgency
    ("add(snr_norm(ctx), priority_norm(ctx))",                          5, 2),
    # Weighted mix: prefer fast-draining links under urgent conditions
    ("mul(snr_norm(ctx), service_time_norm(ctx))",                      5, 2),
    # Branch on criticality
    ("if_then_else(is_critical(ctx), snr_norm(ctx), rate_norm(ctx))",   7, 3),
    # Penalise loss aggressively
    ("sub(snr_norm(ctx), loss_rate(ctx))",                              5, 2),
    # Congestion-aware
    ("if_then_else(is_congested(ctx), snr_norm(ctx), rate_norm(ctx))", 7, 3),
]


def generate_fake_campaign(
    path: str = "results/logs/campaign_results.json",
    n_runs: int = 5,
    generations: int = 40,
    seed: int = 42,
) -> None:
    """Generate a realistic fake GP campaign for end-to-end pipeline demos.

    Uses proven hand-crafted tree strings so run_evaluation.py can compile
    and execute them against the real simulator.  The evolution trajectory
    is synthetic but the Pareto-front trees are real and evaluable.

    NOTE: This is a DEMO/smoke-test artefact, NOT real GP evolution.
    Replace with the real campaign_results.json from evolve.py when available.

    Parameters
    ----------
    path : str
        Output path for campaign_results.json.
    n_runs : int
        Number of simulated evolution runs (default 5, matching methodology §6.3).
    generations : int
        Simulated number of generations per run (default 40).
    seed : int
        Random seed for reproducibility.
    """
    rng = random.Random(seed)
    runs: List[Dict[str, Any]] = []

    for run_idx in range(n_runs):
        # ---- Fake evolution history ----------------------------------------
        history: List[Dict[str, Any]] = []
        w_pdr  = 0.45 + rng.uniform(0, 0.10)
        lat    = 280  + rng.uniform(0, 40)
        c_pdr  = 0.50 + rng.uniform(0, 0.10)

        for g in range(1, generations + 1):
            # Simulated S-curve convergence
            prog = g / generations
            w_pdr  = min(0.97, w_pdr  + rng.uniform(0, 0.022) * (1 - prog * 0.5))
            lat    = max(75,   lat    - rng.uniform(0, 6.5)   * (1 - prog * 0.5))
            c_pdr  = min(0.97, c_pdr  + rng.uniform(0, 0.018) * (1 - prog * 0.5))
            history.append({
                "generation":        g,
                "best_weighted_pdr": round(w_pdr, 4),
                "best_latency_ms":   round(lat, 2),
                "best_critical_pdr": round(c_pdr, 4),
            })

        # ---- Fake Pareto front (3–5 individuals) ---------------------------
        n_pareto = rng.randint(3, min(5, len(_DEMO_TREES)))
        chosen   = rng.sample(_DEMO_TREES, n_pareto)
        pareto: List[Dict[str, Any]] = []

        for tree_str, nodes, height in chosen:
            # Add small noise so individuals are not identical on the front
            pareto.append({
                "str":    tree_str,
                "nodes":  nodes,
                "height": height,
                "fitness": [
                    round(w_pdr  - rng.uniform(0, 0.06), 4),
                    round(lat    + rng.uniform(0, 35),   2),
                    round(c_pdr  - rng.uniform(0, 0.05), 4),
                ],
            })

        runs.append({
            "run_index":    run_idx,
            "history":      history,
            "pareto_front": pareto,
        })

    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(runs, f, indent=2)
    print(
        f"Wrote {n_runs} fake campaign runs ({generations} gens each) -> {path}"
    )
    print(
        "NOTE: Replace with real campaign_results.json from evolve.py "
        "for production analysis."
    )


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    generate_convergence_log()
    generate_fake_campaign()
    print("\nAll sample data generated.")
    print("Next: python -m src.udc.run_evaluation --campaign results/logs/campaign_results.json")
