"""Calibrate arrival_rate_per_s for the corrected G1 gate.

Searches upward from the methodology value (20 blocks/s, §2.2) for the
SMALLEST arrival rate that puts NORMAL Weighted PDR in [0.85, 0.98].

Calibration uses ONLY seeds 800-819 (the calibration seed pool).
Seeds 900-919 are SEALED TEST SEEDS and are NEVER accessed here.

The queue capacity is already set to 64 MB in config/default.yaml so a
single STORAGE block (~20 MB) does not auto-trigger congestion.

This script writes its results to tmp/calibration_results.json and does
NOT modify config/default.yaml. The selected rate is frozen manually
after review.
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
import json
from pathlib import Path
from statistics import mean

import yaml

from src.udc.baselines import StaticPriorityHeuristic
from src.udc.episode import EpisodeRunner

# Calibration seed pool ONLY (sealed test seeds 900-919 are never used).
CALIBRATION_SEEDS_PATH = Path("results/calibration_seeds.json")
CALIBRATION_SEEDS = json.loads(
    CALIBRATION_SEEDS_PATH.read_text(encoding="utf-8")
)
if CALIBRATION_SEEDS != list(range(800, 820)):
    raise ValueError("Calibration requires the locked seed band 800..819")

# G1 corrected normal range.
NORMAL_LOWER = 0.85
NORMAL_UPPER = 0.98

# Methodology starting value (§2.2).
START_RATE = 20
# Coarse sweep step, then fine sweep step.
COARSE_STEP = 20
FINE_STEP = 1
# Safety ceiling to avoid an unbounded search.
MAX_RATE = 2000

BASE_CONFIG = "config/default.yaml"
SCENARIO = "normal"


def _make_config(rate: int) -> str:
    """Write a temporary config with the given arrival rate (64 MB queues)."""
    base = yaml.safe_load(Path(BASE_CONFIG).read_text(encoding="utf-8"))
    base["traffic"]["arrival_rate_per_s"] = rate
    path = Path(f"tmp/calib_rate_{rate}.yaml")
    path.write_text(yaml.safe_dump(base), encoding="utf-8")
    return str(path)


def _eval_rate(task: tuple[int, int, str]) -> tuple[int, int, float]:
    """Run one (rate, seed) episode and return (rate, seed, normal weighted PDR).

    ``config_path`` is created once per rate in the parent process (in
    ``_mean_normal_pdr``) BEFORE workers are spawned, so multiple workers
    never race on the same temp config file.
    """
    rate, seed, config_path = task
    runner = EpisodeRunner(config_path)
    heuristic = StaticPriorityHeuristic.from_config(config_path)
    result, _ = runner.run_episode(heuristic, SCENARIO, seed)
    return rate, seed, result.weighted_pdr


def _mean_normal_pdr(rate: int, max_workers: int = 4) -> float:
    """Mean Normal Weighted PDR over the calibration seeds for one rate.

    The temp config for this rate is written ONCE here (parent process)
    before the worker pool starts, avoiding a write/read race on the same
    file across 20 parallel episodes.
    """
    config_path = _make_config(rate)
    tasks = [(rate, seed, config_path) for seed in CALIBRATION_SEEDS]
    values: list[float] = []
    with ProcessPoolExecutor(max_workers=max_workers) as executor:
        futures = [executor.submit(_eval_rate, task) for task in tasks]
        for future in as_completed(futures):
            _, _, pdr = future.result()
            values.append(pdr)
    return mean(values)


def main() -> None:
    # --- Coarse sweep upward from the methodology value -------------------
    coarse: list[dict] = []
    rate = START_RATE
    entered = False
    while rate <= MAX_RATE:
        pdr = _mean_normal_pdr(rate)
        coarse.append({"rate": rate, "normal_weighted_pdr": pdr})
        print(f"[coarse] rate={rate} normal_wpdr={pdr:.6f}", flush=True)
        if pdr <= NORMAL_UPPER:
            entered = True
            break
        rate += COARSE_STEP

    if not entered:
        raise RuntimeError(
            f"No arrival rate up to {MAX_RATE} produced Normal Weighted PDR "
            f"<= {NORMAL_UPPER}. Aborting."
        )

    # --- Fine sweep to find the SMALLEST rate in [0.85, 0.98] -------------
    # The coarse rate `rate` is the first one with PDR <= 0.98. The answer
    # lies between the previous coarse rate and `rate`.
    prev_rate = rate - COARSE_STEP if rate > START_RATE else START_RATE
    fine: list[dict] = []
    selected_rate: int | None = None
    for r in range(prev_rate, rate + 1):
        pdr = _mean_normal_pdr(r)
        fine.append({"rate": r, "normal_weighted_pdr": pdr})
        print(f"[fine] rate={r} normal_wpdr={pdr:.6f}", flush=True)
        if NORMAL_LOWER <= pdr <= NORMAL_UPPER:
            selected_rate = r
            break

    if selected_rate is None:
        raise RuntimeError(
            "No arrival rate found in the fine sweep with Normal Weighted "
            "PDR in [0.85, 0.98]. Aborting."
        )

    report = {
        "selected_arrival_rate_per_s": selected_rate,
        "normal_range": [NORMAL_LOWER, NORMAL_UPPER],
        "calibration_seeds": CALIBRATION_SEEDS,
        "queue_capacity_bytes": 64_000_000,
        "coarse_sweep": coarse,
        "fine_sweep": fine,
        "note": (
            "Seeds 900-919 (sealed test seeds) were NOT used. "
            "Calibration used only seeds 800-819."
        ),
    }
    out = Path("tmp/calibration_results.json")
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k not in ("coarse_sweep", "fine_sweep")}, indent=2))
    print(f"REPORT={out}", flush=True)


if __name__ == "__main__":
    main()
