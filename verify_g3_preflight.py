"""Small, test-seed-safe preflight for the G3 campaign pipeline."""

from __future__ import annotations

import json
import os
import sys

from src.udc.evolve import build_convergence_report, run_campaign


OUTPUT_PATH = "results/logs/g3_preflight_results.json"
CHECKPOINT_PATH = "results/logs/g3_preflight_checkpoint.json"


def main() -> None:
    if "--reuse-results" in sys.argv:
        with open(OUTPUT_PATH, encoding="utf-8") as stream:
            results = json.load(stream)["runs"]
    else:
        results = run_campaign(
            n_runs=1,
            pop_size=4,
            generations=1,
            max_workers=1,
            checkpoint_path=CHECKPOINT_PATH,
        )
    report = build_convergence_report(results)
    payload = {
        "purpose": "G3 logging and multiprocessing preflight only",
        "test_seeds_used": False,
        "configuration": {
            "runs": 1,
            "population_size": 4,
            "generations": 1,
            "training_scenarios": [
                "normal", "cable_severed", "acoustic_degraded"
            ],
        },
        "runs": results,
        "convergence_report": report,
    }
    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    with open(OUTPUT_PATH, "w", encoding="utf-8") as stream:
        json.dump(payload, stream, indent=2)
    print(json.dumps({
        "output": OUTPUT_PATH,
        "training_seeds": results[0]["training_seeds"],
        "history_records": len(results[0]["history"]),
        "curve_records": len(report["curves"]),
        "final_generation": report["curves"][-1],
        "test_seeds_used": False,
    }, indent=2))


if __name__ == "__main__":
    main()
