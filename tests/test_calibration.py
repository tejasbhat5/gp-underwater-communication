"""Supervisor-corrected methodology section 10.4 calibration gate (G1).

This is intentionally a slow, 20-seed gate.  Calibration uses the dedicated
800--819 seed band; final test seeds 900--919 remain sealed.  Normal is judged
on Weighted PDR, while cable severance is judged on unweighted block-count PDR.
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
from src.udc.metrics import cliffs_delta_bootstrap_ci, holm_bonferroni, paired_wilcoxon


SCENARIOS = (
    "normal",
    "cable_severed",
    "acoustic_degraded",
    "acoustic_jamming",
    "compound_failure",
)
CALIBRATION_SEEDS_PATH = Path("results/calibration_seeds.json")
EXPECTED_CALIBRATION_SEEDS = list(range(800, 820))


@pytest.fixture(scope="module")
def g1_results() -> dict[str, dict[str, list[float]]]:
    """Run the paired episodes once for all independently reported checks."""
    seeds = json.loads(CALIBRATION_SEEDS_PATH.read_text(encoding="utf-8"))
    assert seeds == EXPECTED_CALIBRATION_SEEDS, (
        "G1 requires the locked calibration seeds 800..819"
    )

    runner = EpisodeRunner()
    heuristic = StaticPriorityHeuristic.from_config(runner.config_path)
    heuristic_w_pdr: dict[str, list[float]] = {s: [] for s in SCENARIOS}
    heuristic_uw_pdr: dict[str, list[float]] = {s: [] for s in SCENARIOS}
    random_w_pdr: dict[str, list[float]] = {s: [] for s in SCENARIOS}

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
            heuristic_w_pdr[scenario].append(heuristic_result.weighted_pdr)
            heuristic_uw_pdr[scenario].append(heuristic_result.unweighted_pdr)
            random_w_pdr[scenario].append(random_result.weighted_pdr)
            # No separate accounting assertion is needed here: run_episode
            # raises immediately unless the exact block identity closes.

    return {
        "heuristic_w_pdr": heuristic_w_pdr,
        "heuristic_uw_pdr": heuristic_uw_pdr,
        "random_w_pdr": random_w_pdr,
    }


@pytest.mark.slow
def test_g1_normal_heuristic_range(
    g1_results: dict[str, dict[str, list[float]]],
) -> None:
    heuristic_w_pdr = g1_results["heuristic_w_pdr"]
    normal_mean = mean(heuristic_w_pdr["normal"])
    assert 0.85 <= normal_mean <= 0.98, (
        f"G1 normal heuristic weighted PDR {normal_mean:.6f} is outside "
        "[0.85, 0.98]"
    )


@pytest.mark.slow
def test_g1_cable_severed_heuristic_range(
    g1_results: dict[str, dict[str, list[float]]],
) -> None:
    # Supervisor-approved G1 correction: use unweighted block-count PDR for
    # cable severance. Weighted PDR remains a diagnostic only.
    heuristic_uw_pdr = g1_results["heuristic_uw_pdr"]
    heuristic_w_pdr = g1_results["heuristic_w_pdr"]
    
    cable_uw_mean = mean(heuristic_uw_pdr["cable_severed"])
    cable_w_mean = mean(heuristic_w_pdr["cable_severed"])
    
    print(
        "\nDiagnostic: Cable-severed Heuristic Weighted PDR "
        f"mean={cable_w_mean:.4f}, "
        f"minimum={min(heuristic_w_pdr['cable_severed']):.4f}"
    )
    
    assert 0.25 <= cable_uw_mean <= 0.60, (
        f"G1 cable-severed heuristic unweighted PDR {cable_uw_mean:.6f} is "
        "outside [0.25, 0.60]"
    )


@pytest.mark.slow
def test_g1_random_is_below_heuristic_on_every_scenario(
    g1_results: dict[str, dict[str, list[float]]],
) -> None:
    heuristic_w_pdr = g1_results["heuristic_w_pdr"]
    random_w_pdr = g1_results["random_w_pdr"]
    
    p_values = []
    
    for scenario in SCENARIOS:
        h_vals = heuristic_w_pdr[scenario]
        r_vals = random_w_pdr[scenario]
        
        delta = cliffs_delta_bootstrap_ci(h_vals, r_vals)["point"]
        assert delta >= 0.474, (
            f"G1 random weighted PDR vs heuristic Cliff's delta {delta:.4f} "
            f"is not >= 0.474 on {scenario}"
        )
        
        test_result = paired_wilcoxon(h_vals, r_vals)
        p_values.append(test_result["p_value"])
        
    holm_results = holm_bonferroni(p_values, alpha=0.05)
    for scenario, holm_res in zip(SCENARIOS, holm_results):
        assert holm_res["reject"] is True, (
            f"G1 random weighted PDR vs heuristic is not significant after "
            f"Holm correction on {scenario} (p={holm_res['p']:.4f}, "
            f"threshold={holm_res['threshold']:.4f})"
        )


@pytest.mark.slow
def test_g1_accounting_closes_on_100_random_episodes(
    g1_results: dict[str, dict[str, list[float]]],
) -> None:
    random_w_pdr = g1_results["random_w_pdr"]
    # There are 20 calibration seeds x 5 scenarios = 100 RandomBaseline
    # episodes. EpisodeRunner asserted exact closure for each one.
    assert sum(len(values) for values in random_w_pdr.values()) == 100
