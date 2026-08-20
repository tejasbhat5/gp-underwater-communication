"""Run the supervisor-corrected G1 calibration gate and save its evidence.

This runner uses only the dedicated calibration seeds in
``results/calibration_seeds.json``.  It never reads the sealed final test
seeds.  The corrected G1 conditions are:

* Normal heuristic Weighted PDR is in [0.85, 0.98].
* Cable-severed heuristic unweighted block-count PDR is in [0.25, 0.60].
* On Weighted PDR, the heuristic beats Random with Cliff's delta >= 0.474
  and a paired Wilcoxon test significant after Holm correction in all five
  scenarios.  The 0.15 absolute gap is recorded only as the supervisor's
  optional fallback diagnostic.
* Accounting closes exactly in 100 RandomBaseline episodes (20 seeds x
  five scenarios).  EpisodeRunner enforces this by block identity and count.
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
from statistics import mean, stdev
import sys
from typing import Any

import yaml

from src.udc.baselines import RandomBaseline, StaticPriorityHeuristic
from src.udc.episode import EpisodeRunner
from src.udc.metrics import (
    cliffs_delta_bootstrap_ci,
    holm_bonferroni,
    paired_wilcoxon,
)


SCENARIOS = (
    "normal",
    "cable_severed",
    "acoustic_degraded",
    "acoustic_jamming",
    "compound_failure",
)
CALIBRATION_SEEDS_PATH = Path("results/calibration_seeds.json")
EXPECTED_CALIBRATION_SEEDS = list(range(800, 820))
CONFIG_PATH = Path("config/default.yaml")
OUTPUT_PATH = Path("results/logs/g1_calibration_results.json")
MAX_WORKERS = 4


def _evaluate_pair(task: tuple[str, int]) -> dict[str, Any]:
    """Evaluate paired heuristic and Random episodes for one scenario/seed."""
    scenario, seed = task
    runner = EpisodeRunner(str(CONFIG_PATH))
    heuristic_result, _ = runner.run_episode(
        StaticPriorityHeuristic.from_config(CONFIG_PATH), scenario, seed
    )
    random_result, _ = runner.run_episode(
        RandomBaseline(seed=seed), scenario, seed
    )
    # Both run_episode calls have already asserted exact accounting closure.
    return {
        "scenario": scenario,
        "seed": seed,
        "heuristic_weighted_pdr": heuristic_result.weighted_pdr,
        "heuristic_unweighted_pdr": heuristic_result.unweighted_pdr,
        "random_weighted_pdr": random_result.weighted_pdr,
        "random_accounting_closed": True,
    }


def _sample_sd(values: list[float]) -> float:
    return stdev(values) if len(values) > 1 else 0.0


def _load_locked_calibration_seeds() -> list[int]:
    seeds = json.loads(CALIBRATION_SEEDS_PATH.read_text(encoding="utf-8"))
    if seeds != EXPECTED_CALIBRATION_SEEDS:
        raise ValueError(
            "G1 requires the locked calibration seeds 800..819; "
            f"found {seeds!r}"
        )
    return seeds


def main() -> int:
    seeds = _load_locked_calibration_seeds()
    config = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    tasks = [(scenario, seed) for scenario in SCENARIOS for seed in seeds]

    print(
        "Running corrected G1 on calibration seeds 800-819 "
        f"({len(tasks)} paired scenario/seed evaluations)...",
        flush=True,
    )
    try:
        with ProcessPoolExecutor(max_workers=MAX_WORKERS) as executor:
            rows = list(executor.map(_evaluate_pair, tasks))
    except Exception as exc:
        OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT_PATH.write_text(
            json.dumps(
                {
                    "gate": "G1 corrected",
                    "passed": False,
                    "calibration_seeds": seeds,
                    "error": f"{type(exc).__name__}: {exc}",
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        raise

    scenario_summary: dict[str, dict[str, Any]] = {}
    raw_p_values: list[float] = []
    for scenario in SCENARIOS:
        selected = [row for row in rows if row["scenario"] == scenario]
        heuristic_weighted = [
            float(row["heuristic_weighted_pdr"]) for row in selected
        ]
        heuristic_unweighted = [
            float(row["heuristic_unweighted_pdr"]) for row in selected
        ]
        random_weighted = [
            float(row["random_weighted_pdr"]) for row in selected
        ]
        wilcoxon = paired_wilcoxon(heuristic_weighted, random_weighted)
        delta = cliffs_delta_bootstrap_ci(
            heuristic_weighted, random_weighted
        )
        raw_p_values.append(float(wilcoxon["p_value"]))
        weighted_gap = mean(heuristic_weighted) - mean(random_weighted)
        scenario_summary[scenario] = {
            "n": len(selected),
            "heuristic_weighted_pdr": {
                "mean": mean(heuristic_weighted),
                "sd": _sample_sd(heuristic_weighted),
                "minimum": min(heuristic_weighted),
                "maximum": max(heuristic_weighted),
            },
            "heuristic_unweighted_pdr": {
                "mean": mean(heuristic_unweighted),
                "sd": _sample_sd(heuristic_unweighted),
            },
            "random_weighted_pdr": {
                "mean": mean(random_weighted),
                "sd": _sample_sd(random_weighted),
            },
            "heuristic_minus_random_weighted_pdr": weighted_gap,
            "absolute_gap_fallback_0_15": weighted_gap >= 0.15,
            "cliffs_delta": delta,
            "cliffs_delta_large": delta["point"] >= 0.474,
            "wilcoxon": {
                "statistic": wilcoxon["statistic"],
                "raw_p_value": wilcoxon["p_value"],
            },
        }

    holm_results = holm_bonferroni(raw_p_values, alpha=0.05)
    for scenario, holm in zip(SCENARIOS, holm_results):
        scenario_summary[scenario]["wilcoxon"]["holm"] = holm

    normal_mean = scenario_summary["normal"]["heuristic_weighted_pdr"]["mean"]
    cable_unweighted_mean = scenario_summary["cable_severed"][
        "heuristic_unweighted_pdr"
    ]["mean"]
    conditions = {
        "normal_weighted_pdr_in_0_85_to_0_98": (
            0.85 <= normal_mean <= 0.98
        ),
        "cable_severed_unweighted_pdr_in_0_25_to_0_60": (
            0.25 <= cable_unweighted_mean <= 0.60
        ),
        "random_large_effect_every_scenario": all(
            summary["cliffs_delta_large"]
            for summary in scenario_summary.values()
        ),
        "random_wilcoxon_holm_significant_every_scenario": all(
            summary["wilcoxon"]["holm"]["reject"]
            for summary in scenario_summary.values()
        ),
        "accounting_closed_100_random_episodes": (
            len(rows) == 100
            and all(row["random_accounting_closed"] for row in rows)
        ),
    }
    report = {
        "gate": "G1 corrected by supervisor on 2026-08-13",
        "passed": all(conditions.values()),
        "metric_choice": {
            "normal": "weighted_pdr",
            "cable_severed": "unweighted_block_count_pdr",
            "cable_severed_weighted_pdr": "diagnostic_only",
        },
        "seed_protocol": {
            "calibration_seed_file": str(CALIBRATION_SEEDS_PATH),
            "calibration_seeds": seeds,
            "final_test_seed_file_read": False,
        },
        "configuration": {
            "path": str(CONFIG_PATH),
            "arrival_rate_per_s": config["traffic"]["arrival_rate_per_s"],
            "queue_capacity_bytes": {
                link_id: link["queue_capacity_bytes"]
                for link_id, link in config["links"].items()
            },
        },
        "conditions": conditions,
        "scenario_summary": scenario_summary,
        "accounting_random_episode_count": len(rows),
        "per_seed": rows,
    }
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(json.dumps({k: v for k, v in report.items() if k != "per_seed"}, indent=2))
    print(f"RESULT_LOG={OUTPUT_PATH}", flush=True)
    print("GATE PASSED" if report["passed"] else "GATE FAILED", flush=True)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
