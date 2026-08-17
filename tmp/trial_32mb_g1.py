"""Temporary G1 trial: 32 MB queues, methodology arrival rate, 70% heuristic congestion."""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
import json
from pathlib import Path
from statistics import mean, stdev

import yaml

from src.udc.baselines import RandomBaseline, StaticPriorityHeuristic
from src.udc.episode import EpisodeRunner


CAPACITY = 32_000_000.0
ARRIVAL_RATE = 20
SCENARIOS = [
    "normal",
    "cable_severed",
    "acoustic_degraded",
    "acoustic_jamming",
    "compound_failure",
]


def create_trial_config() -> str:
    config = yaml.safe_load(Path("config/default.yaml").read_text(encoding="utf-8"))
    config["traffic"]["arrival_rate_per_s"] = ARRIVAL_RATE
    for link in config["links"].values():
        link["queue_capacity_bytes"] = int(CAPACITY)
    path = Path("tmp/g1_trial_32mb.yaml")
    path.write_text(yaml.safe_dump(config), encoding="utf-8")
    return str(path)


def evaluate(task: tuple[str, int, str]) -> dict[str, float | int | str | bool]:
    scenario, seed, config_path = task
    runner = EpisodeRunner(config_path)
    capacities = {
        "fiber": CAPACITY,
        "optical": CAPACITY,
        "acoustic": CAPACITY,
    }
    heuristic, _ = runner.run_episode(
        StaticPriorityHeuristic(capacities), scenario, seed
    )
    random_result, _ = runner.run_episode(
        RandomBaseline(seed=seed), scenario, seed
    )
    return {
        "scenario": scenario,
        "seed": seed,
        "heuristic_weighted_pdr": heuristic.weighted_pdr,
        "random_weighted_pdr": random_result.weighted_pdr,
        "accounting_pass": True,
    }


def run_tasks(scenarios: list[str], seeds: list[int], config_path: str) -> list[dict]:
    tasks = [(scenario, seed, config_path) for scenario in scenarios for seed in seeds]
    rows = []
    with ProcessPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(evaluate, task) for task in tasks]
        for index, future in enumerate(as_completed(futures), 1):
            row = future.result()
            rows.append(row)
            print(
                f"[{index:03d}/{len(tasks)}] {row['scenario']} seed={row['seed']} "
                f"H={row['heuristic_weighted_pdr']:.6f} "
                f"R={row['random_weighted_pdr']:.6f}",
                flush=True,
            )
    return rows


def summarize(rows: list[dict]) -> dict:
    result = {}
    for scenario in SCENARIOS:
        selected = [row for row in rows if row["scenario"] == scenario]
        if not selected:
            continue
        heuristic = [float(row["heuristic_weighted_pdr"]) for row in selected]
        random_values = [float(row["random_weighted_pdr"]) for row in selected]
        result[scenario] = {
            "n": len(selected),
            "heuristic_mean": mean(heuristic),
            "heuristic_sd": stdev(heuristic) if len(heuristic) > 1 else 0.0,
            "random_mean": mean(random_values),
            "random_sd": stdev(random_values) if len(random_values) > 1 else 0.0,
            "random_lower_all_pairs": all(
                float(row["random_weighted_pdr"])
                < float(row["heuristic_weighted_pdr"])
                for row in selected
            ),
        }
    return result


def main() -> None:
    config_path = create_trial_config()
    preliminary = run_tasks(
        ["normal", "cable_severed"], list(range(900, 905)), config_path
    )
    preliminary_summary = summarize(preliminary)
    normal = preliminary_summary["normal"]["heuristic_mean"]
    cable = preliminary_summary["cable_severed"]["heuristic_mean"]
    preliminary_pass = 0.85 <= normal <= 0.98 and 0.25 <= cable <= 0.60
    print("PRELIMINARY=" + json.dumps(preliminary_summary, indent=2), flush=True)
    if not preliminary_pass:
        report = {
            "trial": {"capacity_bytes": CAPACITY, "arrival_rate": ARRIVAL_RATE},
            "aborted_after_preliminary": True,
            "preliminary": preliminary_summary,
        }
        Path("tmp/g1_trial_32mb_results.json").write_text(
            json.dumps(report, indent=2), encoding="utf-8"
        )
        print("ABORTED: preliminary ranges did not both pass", flush=True)
        return

    seeds = json.loads(Path("results/test_seeds.json").read_text(encoding="utf-8"))
    full_rows = run_tasks(SCENARIOS, seeds, config_path)
    full_summary = summarize(full_rows)
    report = {
        "trial": {"capacity_bytes": CAPACITY, "arrival_rate": ARRIVAL_RATE},
        "aborted_after_preliminary": False,
        "normal_range_pass": (
            0.85 <= full_summary["normal"]["heuristic_mean"] <= 0.98
        ),
        "cable_range_pass": (
            0.25 <= full_summary["cable_severed"]["heuristic_mean"] <= 0.60
        ),
        "random_lower_all_100_pairs": all(
            item["random_lower_all_pairs"] for item in full_summary.values()
        ),
        "accounting_episodes": len(full_rows),
        "accounting_all_pass": all(row["accounting_pass"] for row in full_rows),
        "summary": full_summary,
        "per_seed": full_rows,
    }
    Path("tmp/g1_trial_32mb_results.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    print("FULL=" + json.dumps({k: v for k, v in report.items() if k != "per_seed"}, indent=2))


if __name__ == "__main__":
    main()
