"""Methodology section 10.4 calibration gate (G1).

This is intentionally a slow, 20-seed gate.  It preserves the published
acceptance ranges instead of weakening them to match observed output.
``EpisodeRunner`` asserts the section 4.3 accounting identity on every
episode, so the 100 random-baseline episodes below also implement the fourth
G1 condition.
"""

from __future__ import annotations

import json
from pathlib import Path
from statistics import mean

import pytest

from src.udc.baselines import RandomBaseline, StaticPriorityHeuristic
from src.udc.episode import EpisodeRunner


SCENARIOS = (
    "normal",
    "cable_severed",
    "acoustic_degraded",
    "acoustic_jamming",
    "compound_failure",
)
EXPECTED_TEST_SEEDS = list(range(900, 920))


@pytest.fixture(scope="module")
def g1_results() -> tuple[dict[str, list[float]], dict[str, list[float]]]:
    """Run the paired episodes once for all independently reported checks."""
    seeds = json.loads(
        Path("results/test_seeds.json").read_text(encoding="utf-8")
    )
    assert seeds == EXPECTED_TEST_SEEDS, "G1 requires locked seeds 900..919"

    runner = EpisodeRunner()
    heuristic = StaticPriorityHeuristic.from_config(runner.config_path)
    heuristic_pdr: dict[str, list[float]] = {
        scenario: [] for scenario in SCENARIOS
    }
    random_pdr: dict[str, list[float]] = {
        scenario: [] for scenario in SCENARIOS
    }

    for scenario in SCENARIOS:
        for seed in seeds:
            heuristic_result, _ = runner.run_episode(
                heuristic, scenario, seed
            )
            # A fresh controller makes the random policy deterministic and
            # paired to the simulator seed for every episode.
            random_result, _ = runner.run_episode(
                RandomBaseline(seed=seed), scenario, seed
            )
            heuristic_pdr[scenario].append(heuristic_result.weighted_pdr)
            random_pdr[scenario].append(random_result.weighted_pdr)
            # No separate accounting assertion is needed here: run_episode
            # raises immediately unless the exact block identity closes.

    return heuristic_pdr, random_pdr


@pytest.mark.slow
def test_g1_normal_heuristic_range(
    g1_results: tuple[dict[str, list[float]], dict[str, list[float]]],
) -> None:
    heuristic_pdr, _ = g1_results
    normal_mean = mean(heuristic_pdr["normal"])
    assert 0.85 <= normal_mean <= 0.98, (
        f"G1 normal heuristic weighted PDR {normal_mean:.6f} is outside "
        "[0.85, 0.98]"
    )


@pytest.mark.slow
def test_g1_cable_severed_heuristic_range(
    g1_results: tuple[dict[str, list[float]], dict[str, list[float]]],
) -> None:
    heuristic_pdr, _ = g1_results
    cable_mean = mean(heuristic_pdr["cable_severed"])
    assert 0.25 <= cable_mean <= 0.60, (
        f"G1 cable-severed heuristic weighted PDR {cable_mean:.6f} is "
        "outside [0.25, 0.60]"
    )


@pytest.mark.slow
def test_g1_random_is_below_heuristic_on_every_scenario(
    g1_results: tuple[dict[str, list[float]], dict[str, list[float]]],
) -> None:
    heuristic_pdr, random_pdr = g1_results
    # Section 10.4 says random must be much worse on every scenario but does
    # not define a numerical margin.  Enforce only the unambiguous direction;
    # a quantitative meaning of "much" requires supervisor clarification.
    for scenario in SCENARIOS:
        heuristic_mean = mean(heuristic_pdr[scenario])
        random_mean = mean(random_pdr[scenario])
        assert random_mean < heuristic_mean, (
            f"G1 random weighted PDR {random_mean:.6f} is not below the "
            f"heuristic {heuristic_mean:.6f} on {scenario}"
        )


@pytest.mark.slow
def test_g1_accounting_closes_on_100_random_episodes(
    g1_results: tuple[dict[str, list[float]], dict[str, list[float]]],
) -> None:
    _, random_pdr = g1_results
    # EpisodeRunner asserted exact closure while building the shared fixture.
    assert sum(len(values) for values in random_pdr.values()) == 100
