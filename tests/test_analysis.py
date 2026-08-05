"""Unit and integration tests for src.udc.analysis.

Tests cover:
- load_records() for JSON and CSV inputs
- select_best_tree_from_pareto() §9.2 ideal-point selection
- run_gp_vs_heuristic() §9.3 pipeline with synthetic paired data
- run_full_analysis() smoke test with generated sample data

All tests use only synthetic / in-memory data; no simulation required.
"""

from __future__ import annotations

import csv
import json
import os
import tempfile
from typing import Any, Dict, List

import pytest

from src.udc.analysis import (
    load_records,
    run_full_analysis,
    run_gp_vs_heuristic,
    select_best_tree_from_pareto,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _write_json(path: str, data: Any) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)


def _fake_convergence_records(n: int = 10) -> List[Dict[str, Any]]:
    """Fake per-generation records matching the expected schema."""
    return [
        {
            "generation": g,
            "weighted_pdr": round(0.5 + g * 0.04, 4),
            "penalised_latency_ms": round(200.0 - g * 5.0, 2),
            "critical_pdr": round(min(0.99, 0.5 + g * 0.04), 4),
        }
        for g in range(n)
    ]


def _fake_per_seed_data(
    scenarios: List[str],
    objectives: List[str],
    n_seeds: int = 8,
    gp_boost: float = 0.12,
) -> tuple:
    """Returns (gp_by_seed, heuristic_by_seed) dicts with n_seeds values each.

    GP values are uniformly gp_boost higher than heuristic values so that
    statistical tests reliably detect a difference.
    """
    import random
    rng = random.Random(42)
    gp_by_seed: Dict[str, List[float]] = {}
    h_by_seed: Dict[str, List[float]] = {}
    for s in scenarios:
        for o in objectives:
            key = f"{s}|{o}"
            if "latency" in o:
                # lower is better; GP has lower latency
                h_vals = [rng.uniform(150, 250) for _ in range(n_seeds)]
                g_vals = [h - rng.uniform(10, 30) for h in h_vals]
            else:
                # higher is better; GP is higher
                h_vals = [rng.uniform(0.60, 0.80) for _ in range(n_seeds)]
                g_vals = [min(1.0, h + gp_boost + rng.uniform(0, 0.05))
                          for h in h_vals]
            gp_by_seed[key] = g_vals
            h_by_seed[key] = h_vals
    return gp_by_seed, h_by_seed


# ---------------------------------------------------------------------------
# load_records
# ---------------------------------------------------------------------------

class TestLoadRecords:
    def test_load_json_list(self, tmp_path):
        records = [{"generation": 0, "weighted_pdr": 0.5},
                   {"generation": 1, "weighted_pdr": 0.6}]
        p = tmp_path / "run.json"
        p.write_text(json.dumps(records))
        loaded = load_records(str(p))
        assert len(loaded) == 2
        assert loaded[0]["generation"] == 0
        assert loaded[1]["weighted_pdr"] == 0.6

    def test_load_json_single_object_wrapped(self, tmp_path):
        """A bare JSON object (not array) is wrapped in a list."""
        record = {"generation": 0, "weighted_pdr": 0.5}
        p = tmp_path / "run.json"
        p.write_text(json.dumps(record))
        loaded = load_records(str(p))
        assert len(loaded) == 1
        assert loaded[0]["weighted_pdr"] == 0.5

    def test_load_csv(self, tmp_path):
        p = tmp_path / "run.csv"
        with open(p, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=["generation", "weighted_pdr"])
            writer.writeheader()
            writer.writerow({"generation": "0", "weighted_pdr": "0.75"})
            writer.writerow({"generation": "1", "weighted_pdr": "0.80"})
        loaded = load_records(str(p))
        assert len(loaded) == 2
        # Numeric strings should be coerced
        assert loaded[0]["generation"] == 0
        assert isinstance(loaded[1]["weighted_pdr"], float)

    def test_unsupported_extension_raises(self, tmp_path):
        p = tmp_path / "data.txt"
        p.write_text("not supported")
        with pytest.raises(ValueError, match="Unsupported file type"):
            load_records(str(p))


# ---------------------------------------------------------------------------
# select_best_tree_from_pareto
# ---------------------------------------------------------------------------

class TestSelectBestTreeFromPareto:
    def _ind(self, w_pdr: float, lat: float, c_pdr: float,
             nodes: int = 10) -> Dict[str, Any]:
        return {"fitness": (w_pdr, lat, c_pdr), "nodes": nodes}

    def test_single_item_returns_that_item(self):
        front = [self._ind(0.85, 200.0, 0.90)]
        best = select_best_tree_from_pareto(front)
        assert best is front[0]

    def test_empty_front_raises(self):
        with pytest.raises((ValueError, IndexError)):
            select_best_tree_from_pareto([])

    def test_ideal_point_selected(self):
        """Individual closest to (1, 0, 1) in normalised space is selected."""
        # ind_a: perfect PDR, high latency — not ideal
        # ind_b: moderate PDR, low latency — better balance
        # ind_c: near-perfect on all three → should win
        ind_a = self._ind(w_pdr=1.0,  lat=500.0, c_pdr=0.50)
        ind_b = self._ind(w_pdr=0.70, lat=100.0, c_pdr=0.70)
        ind_c = self._ind(w_pdr=0.95, lat=110.0, c_pdr=0.95)
        best = select_best_tree_from_pareto([ind_a, ind_b, ind_c])
        assert best is ind_c, (
            f"Expected ind_c (closest to ideal), got fitness={best['fitness']}"
        )

    def test_tiebreak_by_fewer_nodes(self):
        """When two individuals are equidistant from ideal, prefer fewer nodes."""
        # Both have identical fitness → identical distance
        ind_big   = self._ind(w_pdr=0.9, lat=150.0, c_pdr=0.9, nodes=50)
        ind_small = self._ind(w_pdr=0.9, lat=150.0, c_pdr=0.9, nodes=10)
        best = select_best_tree_from_pareto([ind_big, ind_small])
        assert best["nodes"] == 10, "Tie should be broken by fewer nodes"

    def test_all_same_fitness_returns_fewest_nodes(self):
        front = [
            self._ind(0.8, 200.0, 0.8, nodes=30),
            self._ind(0.8, 200.0, 0.8, nodes=15),
            self._ind(0.8, 200.0, 0.8, nodes=45),
        ]
        best = select_best_tree_from_pareto(front)
        assert best["nodes"] == 15

    def test_handles_degenerate_front_single_value(self):
        """When all Pareto-front members have the same fitness value on one
        objective, normalisation should not divide by zero."""
        front = [
            self._ind(0.9, 200.0, 0.8),
            self._ind(0.9, 200.0, 0.9),   # same lat as first
            self._ind(0.9, 200.0, 0.95),
        ]
        best = select_best_tree_from_pareto(front)
        # Should not raise; best c_pdr wins
        assert best["fitness"][2] == 0.95


# ---------------------------------------------------------------------------
# run_gp_vs_heuristic
# ---------------------------------------------------------------------------

SCENARIOS  = ["normal", "cable_severed"]
OBJECTIVES = ["weighted_pdr", "penalised_latency", "critical_pdr"]


class TestRunGpVsHeuristic:
    def test_produces_json_and_box_plots(self, tmp_path):
        gp, h = _fake_per_seed_data(SCENARIOS, OBJECTIVES, n_seeds=8)
        result = run_gp_vs_heuristic(
            gp_by_seed=gp,
            heuristic_by_seed=h,
            scenarios=SCENARIOS,
            objectives=OBJECTIVES,
            out_dir=str(tmp_path),
        )
        # JSON output
        stats_file = tmp_path / "statistics" / "gp_vs_heuristic.json"
        assert stats_file.exists(), "gp_vs_heuristic.json must be written"
        data = json.loads(stats_file.read_text())
        assert len(data) == len(SCENARIOS) * len(OBJECTIVES)

        # All 6 keys present
        for s in SCENARIOS:
            for o in OBJECTIVES:
                assert f"{s}|{o}" in data

        # Box plot PNGs
        for o in OBJECTIVES:
            plot_file = tmp_path / "figures" / f"box_{o}.png"
            assert plot_file.exists(), f"Box plot for {o} must exist"

    def test_result_dict_has_required_keys(self, tmp_path):
        gp, h = _fake_per_seed_data(SCENARIOS, OBJECTIVES, n_seeds=8)
        result = run_gp_vs_heuristic(
            gp_by_seed=gp,
            heuristic_by_seed=h,
            scenarios=SCENARIOS,
            objectives=OBJECTIVES,
            out_dir=str(tmp_path),
        )
        first = result[f"{SCENARIOS[0]}|{OBJECTIVES[0]}"]
        required_keys = {
            "gp_mean_sd", "heuristic_mean_sd",
            "wilcoxon_p", "cliffs_delta", "cliffs_delta_ci95",
            "holm_adjusted_reject", "holm_threshold",
        }
        missing = required_keys - set(first.keys())
        assert not missing, f"Missing keys in result: {missing}"

    def test_holm_correction_applied(self, tmp_path):
        """holm_adjusted_reject must be present and be a bool for every cell."""
        gp, h = _fake_per_seed_data(SCENARIOS, OBJECTIVES, n_seeds=8)
        result = run_gp_vs_heuristic(
            gp_by_seed=gp,
            heuristic_by_seed=h,
            scenarios=SCENARIOS,
            objectives=OBJECTIVES,
            out_dir=str(tmp_path),
        )
        for key, cell in result.items():
            assert isinstance(cell["holm_adjusted_reject"], bool), (
                f"holm_adjusted_reject must be bool for {key}"
            )

    def test_strong_effect_detected(self, tmp_path):
        """With a large GP advantage, at least one cell should be rejected."""
        gp, h = _fake_per_seed_data(
            ["normal"], ["weighted_pdr"], n_seeds=8, gp_boost=0.20
        )
        result = run_gp_vs_heuristic(
            gp_by_seed=gp,
            heuristic_by_seed=h,
            scenarios=["normal"],
            objectives=["weighted_pdr"],
            out_dir=str(tmp_path),
        )
        any_rejected = any(c["holm_adjusted_reject"] for c in result.values())
        # With n=8 same-direction pairs and 20pp gap, should reject
        assert any_rejected, (
            "Expected at least one cell to be rejected with large GP advantage"
        )


# ---------------------------------------------------------------------------
# run_full_analysis — smoke test
# ---------------------------------------------------------------------------

class TestRunFullAnalysis:
    def test_produces_figures_and_summary(self, tmp_path):
        records = _fake_convergence_records(n=15)
        input_file = tmp_path / "logs" / "test_run.json"
        _write_json(str(input_file), records)

        summary = run_full_analysis(
            input_path=str(input_file),
            out_dir=str(tmp_path),
        )

        # Output files
        assert (tmp_path / "figures" / "weighted_pdr_convergence.png").exists()
        assert (tmp_path / "figures" / "latency_vs_generation.png").exists()
        assert (tmp_path / "figures" / "critical_pdr_vs_generation.png").exists()
        assert (tmp_path / "statistics" / "summary.json").exists()

        # Summary schema
        assert "weighted_pdr_convergence" in summary
        assert "latency_ci95" in summary
        assert "critical_pdr_ci95" in summary

    def test_summary_json_parseable(self, tmp_path):
        records = _fake_convergence_records(n=10)
        input_file = tmp_path / "logs" / "run.json"
        _write_json(str(input_file), records)
        run_full_analysis(input_path=str(input_file), out_dir=str(tmp_path))

        stats_file = tmp_path / "statistics" / "summary.json"
        data = json.loads(stats_file.read_text())
        assert "weighted_pdr_convergence" in data
        # convergence dict has expected keys
        conv = data["weighted_pdr_convergence"]
        assert "final_fitness" in conv
        assert "best_fitness" in conv
