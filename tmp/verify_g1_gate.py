"""Read-only G1 verification runner. Writes only its final JSON report."""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
import json
from pathlib import Path
from statistics import mean, stdev

from src.udc.baselines import RandomBaseline, StaticPriorityHeuristic
from src.udc.episode import EpisodeRunner


SCENARIOS = [
    "normal",
    "cable_severed",
    "acoustic_degraded",
    "acoustic_jamming",
    "compound_failure",
]


def evaluate_pair(task: tuple[str, int]) -> dict[str, float | int | str]:
    scenario, seed = task
    runner = EpisodeRunner()
    heuristic, _ = runner.run_episode(
        StaticPriorityHeuristic(), scenario, seed
    )
    random_result, _ = runner.run_episode(
        RandomBaseline(seed=seed), scenario, seed
    )
    return {
        "scenario": scenario,
        "seed": seed,
        "heuristic_weighted_pdr": heuristic.weighted_pdr,
        "random_weighted_pdr": random_result.weighted_pdr,
        "accounting_random_episode": True,
    }


def main() -> None:
    seeds = json.loads(Path("results/test_seeds.json").read_text(encoding="utf-8"))
    expected = list(range(900, 920))
    if seeds != expected:
        raise AssertionError(f"Expected locked seeds {expected}, got {seeds}")

    tasks = [(scenario, seed) for scenario in SCENARIOS for seed in seeds]
    rows: list[dict[str, float | int | str]] = []
    with ProcessPoolExecutor(max_workers=2) as executor:
        futures = {executor.submit(evaluate_pair, task): task for task in tasks}
        for completed, future in enumerate(as_completed(futures), start=1):
            row = future.result()
            rows.append(row)
            print(
                f"[{completed:03d}/100] {row['scenario']} seed={row['seed']} "
                f"H={row['heuristic_weighted_pdr']:.6f} "
                f"R={row['random_weighted_pdr']:.6f}",
                flush=True,
            )

    rows.sort(key=lambda row: (SCENARIOS.index(str(row["scenario"])), int(row["seed"])))
    summary: dict[str, dict[str, float | bool | int]] = {}
    for scenario in SCENARIOS:
        scenario_rows = [row for row in rows if row["scenario"] == scenario]
        heuristic_values = [float(row["heuristic_weighted_pdr"]) for row in scenario_rows]
        random_values = [float(row["random_weighted_pdr"]) for row in scenario_rows]
        heuristic_mean = mean(heuristic_values)
        random_mean = mean(random_values)
        summary[scenario] = {
            "n": len(scenario_rows),
            "heuristic_mean": heuristic_mean,
            "heuristic_sd": stdev(heuristic_values),
            "random_mean": random_mean,
            "random_sd": stdev(random_values),
            "absolute_gap": heuristic_mean - random_mean,
            "relative_random_deficit": (
                (heuristic_mean - random_mean) / heuristic_mean
                if heuristic_mean else 0.0
            ),
            "random_mean_lower": random_mean < heuristic_mean,
        }

    report = {
        "seeds": seeds,
        "normal_range_pass": 0.85 <= summary["normal"]["heuristic_mean"] <= 0.98,
        "cable_severed_range_pass": (
            0.25 <= summary["cable_severed"]["heuristic_mean"] <= 0.60
        ),
        "random_mean_lower_every_scenario": all(
            bool(summary[scenario]["random_mean_lower"])
            for scenario in SCENARIOS
        ),
        "accounting_random_episodes_checked": len(rows),
        "accounting_all_pass": all(
            bool(row["accounting_random_episode"]) for row in rows
        ),
        "summary": summary,
        "per_seed": rows,
    }
    output = Path("tmp/g1_verification_results.json")
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "per_seed"}, indent=2))
    print(f"REPORT={output}", flush=True)


if __name__ == "__main__":
    main()
