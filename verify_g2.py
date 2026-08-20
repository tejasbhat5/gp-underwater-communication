"""Reproduce the methodology section 10.4 G2 interpreter gate.

This script uses only training seeds 1..3 and the three training scenarios.
It never reads calibration, validation, or final test seed files.
"""

from __future__ import annotations

import json
from pathlib import Path

from src.udc.baselines import StaticPriorityHeuristic
from src.udc.episode import EpisodeRunner
from src.udc.gp import (
    GPController,
    build_handwritten_static_priority_tree,
    create_pset,
)


TRAINING_SEEDS = [1, 2, 3]
TRAINING_SCENARIOS = ["normal", "cable_severed", "acoustic_degraded"]
TOLERANCE = 0.05
OUTPUT_PATH = Path("results/logs/g2_interpreter_equivalence.json")


def main() -> None:
    pset = create_pset()
    tree = build_handwritten_static_priority_tree(pset)
    controller = GPController(tree=tree, pset=pset)
    heuristic = StaticPriorityHeuristic.from_config()
    runner = EpisodeRunner()

    records = []
    for seed in TRAINING_SEEDS:
        for scenario in TRAINING_SCENARIOS:
            tree_result, _ = runner.run_episode(controller, scenario, seed)
            heuristic_result, _ = runner.run_episode(heuristic, scenario, seed)
            records.append(
                {
                    "seed": seed,
                    "scenario": scenario,
                    "tree_weighted_pdr": tree_result.weighted_pdr,
                    "heuristic_weighted_pdr": heuristic_result.weighted_pdr,
                }
            )

    tree_mean = sum(row["tree_weighted_pdr"] for row in records) / len(records)
    heuristic_mean = sum(
        row["heuristic_weighted_pdr"] for row in records
    ) / len(records)
    relative_error = abs(tree_mean - heuristic_mean) / max(
        abs(heuristic_mean), 1e-12
    )
    payload = {
        "gate": "G2 interpreter correctness",
        "methodology_sections": ["6.4", "7.1", "10.4"],
        "tree": str(tree),
        "tree_nodes": len(tree),
        "tree_height": tree.height,
        "training_seeds": TRAINING_SEEDS,
        "training_scenarios": TRAINING_SCENARIOS,
        "episode_count_per_controller": len(records),
        "tree_mean_weighted_pdr": tree_mean,
        "heuristic_mean_weighted_pdr": heuristic_mean,
        "relative_error": relative_error,
        "tolerance": TOLERANCE,
        "passed": relative_error <= TOLERANCE,
        "calibration_seed_file_read": False,
        "validation_seed_file_read": False,
        "test_seed_file_read": False,
        "per_episode": records,
    }
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))
    if not payload["passed"]:
        raise SystemExit("G2 failed: relative error exceeds 5%")


if __name__ == "__main__":
    main()
