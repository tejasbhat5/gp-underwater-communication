"""Explore arrival-rate-only G1 calibration candidates."""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
import json
from pathlib import Path
from statistics import mean

import yaml

from src.udc.baselines import StaticPriorityHeuristic
from src.udc.episode import EpisodeRunner


CANDIDATES = [520, 540, 560, 580]
SEEDS = list(range(900, 905))
SCENARIOS = ["normal", "cable_severed"]


def evaluate(task: tuple[int, str, int, str]) -> tuple[int, str, int, float]:
    rate, scenario, seed, config_path = task
    result, _ = EpisodeRunner(config_path).run_episode(
        StaticPriorityHeuristic(), scenario, seed
    )
    return rate, scenario, seed, result.weighted_pdr


def main() -> None:
    base = yaml.safe_load(Path("config/default.yaml").read_text(encoding="utf-8"))
    config_paths: dict[int, str] = {}
    for rate in CANDIDATES:
        candidate = yaml.safe_load(yaml.safe_dump(base))
        candidate["traffic"]["arrival_rate_per_s"] = rate
        path = Path(f"tmp/g1_rate_{rate}.yaml")
        path.write_text(yaml.safe_dump(candidate), encoding="utf-8")
        config_paths[rate] = str(path)

    tasks = [
        (rate, scenario, seed, config_paths[rate])
        for rate in CANDIDATES
        for scenario in SCENARIOS
        for seed in SEEDS
    ]
    rows = []
    with ProcessPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(evaluate, task) for task in tasks]
        for index, future in enumerate(as_completed(futures), 1):
            row = future.result()
            rows.append(row)
            print(
                f"[{index:02d}/{len(tasks)}] rate={row[0]} "
                f"scenario={row[1]} seed={row[2]} wpdr={row[3]:.6f}",
                flush=True,
            )

    summary = {}
    for rate in CANDIDATES:
        summary[str(rate)] = {
            scenario: mean(
                value for row_rate, row_scenario, _, value in rows
                if row_rate == rate and row_scenario == scenario
            )
            for scenario in SCENARIOS
        }
    Path("tmp/g1_rate_sweep.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, indent=2), flush=True)


if __name__ == "__main__":
    main()
