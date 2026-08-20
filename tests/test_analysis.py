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
import yaml

from src.udc.analysis import (
    load_records,
    run_full_analysis,
    run_gp_vs_heuristic,
    select_best_tree_from_pareto,
    load_campaign,
    pool_pareto_front,
    reconstruct_controller,
    run_evaluation,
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


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _fake_individual(
    tree_str: str = "snr_norm(ctx)",
    nodes: int = 1,
    fitness: List[float] = None,
) -> Dict[str, Any]:
    return {
        "str":     tree_str,
        "nodes":   nodes,
        "height":  1,
        "fitness": fitness or [0.85, 130.0, 0.90],
    }


def _fake_run(
    run_index: int = 0,
    n_pareto: int = 3,
    with_history: bool = True,
) -> Dict[str, Any]:
    pareto = [
        _fake_individual(
            tree_str="add(snr_norm(ctx), priority_norm(ctx))",
            nodes=5,
            fitness=[0.80 + i * 0.05, 150.0 - i * 10, 0.85 + i * 0.04],
        )
        for i in range(n_pareto)
    ]
    history = [
        {
            "generation":       g,
            "best_weighted_pdr": 0.5 + g * 0.01,
            "best_latency_ms":   200 - g * 2.0,
            "best_critical_pdr": 0.6 + g * 0.008,
        }
        for g in range(1, 6)
    ] if with_history else []
    return {"run_index": run_index, "pareto_front": pareto, "history": history}


def _write_json(path: str, data: Any) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)


# ---------------------------------------------------------------------------
# load_campaign
# ---------------------------------------------------------------------------

class TestLoadCampaign:
    def test_load_list(self, tmp_path):
        runs = [_fake_run(0), _fake_run(1)]
        p = tmp_path / "campaign.json"
        p.write_text(json.dumps(runs))
        loaded = load_campaign(str(p))
        assert len(loaded) == 2
        assert loaded[0]["run_index"] == 0

    def test_load_single_dict_wrapped(self, tmp_path):
        """A bare dict (single run) is wrapped in a list."""
        run = _fake_run(0)
        p = tmp_path / "campaign.json"
        p.write_text(json.dumps(run))
        loaded = load_campaign(str(p))
        assert len(loaded) == 1

    def test_file_not_found_raises(self):
        with pytest.raises(FileNotFoundError):
            load_campaign("/nonexistent/path/campaign.json")


# ---------------------------------------------------------------------------
# pool_pareto_front
# ---------------------------------------------------------------------------

class TestPoolParetoFront:
    def test_pools_across_runs(self):
        runs = [_fake_run(0, n_pareto=3), _fake_run(1, n_pareto=2)]
        pool = pool_pareto_front(runs)
        assert len(pool) == 5

    def test_empty_runs_gives_empty_pool(self):
        runs = [{"run_index": 0, "pareto_front": [], "history": []}]
        pool = pool_pareto_front(runs)
        assert pool == []

    def test_skips_malformed_records(self):
        """Records missing 'fitness' or 'str' are silently skipped."""
        runs = [
            {
                "run_index": 0,
                "pareto_front": [
                    {"str": "snr_norm(ctx)", "nodes": 1, "fitness": [0.9, 100.0, 0.95]},
                    {"nodes": 1, "fitness": [0.8, 110.0, 0.85]},      # missing 'str'
                    {"str": "loss_rate(ctx)", "nodes": 1},             # missing 'fitness'
                ],
            }
        ]
        pool = pool_pareto_front(runs)
        assert len(pool) == 1  # only the valid record


# ---------------------------------------------------------------------------
# reconstruct_controller
# ---------------------------------------------------------------------------

class TestReconstructController:
    def test_basic_tree(self):
        ctrl = reconstruct_controller("snr_norm(ctx)")
        from src.udc.gp import GPController
        assert isinstance(ctrl, GPController)

    def test_compound_tree(self):
        ctrl = reconstruct_controller("add(snr_norm(ctx), priority_norm(ctx))")
        from src.udc.gp import GPController
        assert isinstance(ctrl, GPController)

    def test_controller_produces_decision(self):
        from src.udc.contract import Block, BlockType, LinkState, Priority
        ctrl = reconstruct_controller("add(snr_norm(ctx), priority_norm(ctx))")
        blk = Block("B1", BlockType.EMERGENCY, 2000, Priority.CRITICAL, 0.0, 30.0, 30.0)
        states = {
            "fiber": LinkState(
                link_id="fiber", available=True, rate_bps=200e6,
                latency_ms=1.0, loss_rate=0.001, snr_db=40.0,
                queue_bytes=0, queue_depth=0, degradation=0.0,
            )
        }
        decision = ctrl.decide(blk, states, t=0.0)
        assert decision == "fiber"

    def test_unknown_tree_string_raises(self):
        """A tree string with unregistered primitives must raise."""
        with pytest.raises(Exception):
            reconstruct_controller("totally_unknown_primitive(ctx)")


# ---------------------------------------------------------------------------
# run_evaluation — end-to-end with synthetic campaign + 1 scenario
# ---------------------------------------------------------------------------

class TestRunEvaluation:
    """Run a minimal one-policy-per-seed evaluation with synthetic data."""

    @pytest.fixture
    def minimal_campaign(self, tmp_path):
        runs = [_fake_run(index, n_pareto=2) for index in range(3)]
        campaign_path = tmp_path / "logs" / "campaign_results.json"
        _write_json(str(campaign_path), runs)
        return str(campaign_path)

    @pytest.fixture
    def minimal_seeds(self, tmp_path):
        seeds = [700, 701, 702]
        seeds_path = tmp_path / "test_seeds.json"
        seeds_path.write_text(json.dumps(seeds))
        return str(seeds_path)

    @pytest.fixture
    def minimal_config(self, tmp_path):
        with open("config/default.yaml", "r", encoding="utf-8") as stream:
            config = yaml.safe_load(stream)
        config["simulation"]["episode_duration_s"] = 0.01
        config["traffic"]["arrival_rate_per_s"] = 1000
        config_path = tmp_path / "fast_config.yaml"
        config_path.write_text(yaml.safe_dump(config), encoding="utf-8")
        return str(config_path)

    def test_produces_per_seed_results_json(
        self, tmp_path, minimal_campaign, minimal_seeds, minimal_config
    ):
        result = run_evaluation(
            campaign_path=minimal_campaign,
            seeds_path=minimal_seeds,
            out_dir=str(tmp_path),
            scenarios=["normal"],
            n_seeds=3,
            validation_seeds=[820],
            config_path=minimal_config,
        )

        out_file = tmp_path / "logs" / "per_seed_results.json"
        assert out_file.exists(), "per_seed_results.json must be written"

        data = json.loads(out_file.read_text())
        assert "seeds"     in data
        assert "gp"        in data
        assert "heuristic" in data
        assert data["seeds"] == [700, 701, 702]

    def test_result_has_correct_keys(
        self, tmp_path, minimal_campaign, minimal_seeds, minimal_config
    ):
        result = run_evaluation(
            campaign_path=minimal_campaign,
            seeds_path=minimal_seeds,
            out_dir=str(tmp_path),
            scenarios=["normal"],
            n_seeds=3,
            validation_seeds=[820],
            config_path=minimal_config,
        )
        for obj in ("weighted_pdr", "penalised_latency", "critical_pdr"):
            assert f"normal|{obj}" in result["gp"]
            assert f"normal|{obj}" in result["heuristic"]

    def test_seed_count_matches(
        self, tmp_path, minimal_campaign, minimal_seeds, minimal_config
    ):
        result = run_evaluation(
            campaign_path=minimal_campaign,
            seeds_path=minimal_seeds,
            out_dir=str(tmp_path),
            scenarios=["normal"],
            n_seeds=3,
            validation_seeds=[820],
            config_path=minimal_config,
        )
        for key, vals in result["gp"].items():
            assert len(vals) == 3, f"{key}: expected 3 values, got {len(vals)}"

    def test_values_in_valid_range(
        self, tmp_path, minimal_campaign, minimal_seeds, minimal_config
    ):
        result = run_evaluation(
            campaign_path=minimal_campaign,
            seeds_path=minimal_seeds,
            out_dir=str(tmp_path),
            scenarios=["normal"],
            n_seeds=3,
            validation_seeds=[820],
            config_path=minimal_config,
        )
        for label, by_seed in (("gp", result["gp"]), ("heuristic", result["heuristic"])):
            for val in by_seed.get("normal|weighted_pdr", []):
                assert 0.0 <= val <= 1.0, f"{label} weighted_pdr={val} out of [0,1]"
            for val in by_seed.get("normal|critical_pdr", []):
                assert 0.0 <= val <= 1.0, f"{label} critical_pdr={val} out of [0,1]"
            for val in by_seed.get("normal|penalised_latency", []):
                assert val >= 0.0, f"{label} penalised_latency={val} must be >= 0"

    def test_convergence_logs_written(
        self, tmp_path, minimal_campaign, minimal_seeds, minimal_config
    ):
        run_evaluation(
            campaign_path=minimal_campaign,
            seeds_path=minimal_seeds,
            out_dir=str(tmp_path),
            scenarios=["normal"],
            n_seeds=3,
            validation_seeds=[820],
            config_path=minimal_config,
        )
        log_file = tmp_path / "logs" / "gp_run_0.json"
        assert log_file.exists(), "Convergence log gp_run_0.json must be written"
        records = json.loads(log_file.read_text())
        assert len(records) == 5   # 5 history entries in _fake_run
        assert "generation" in records[0]
        assert "fitness" in records[0]

    def test_empty_campaign_raises(self, tmp_path, minimal_seeds, minimal_config):
        empty_path = tmp_path / "logs" / "empty.json"
        _write_json(str(empty_path), [{"run_index": 0, "pareto_front": [], "history": []}])
        with pytest.raises(ValueError, match="No Pareto-front individuals"):
            run_evaluation(
                campaign_path=str(empty_path),
                seeds_path=minimal_seeds,
                out_dir=str(tmp_path),
                scenarios=["normal"],
                n_seeds=1,
                validation_seeds=[820],
                config_path=minimal_config,
            )
