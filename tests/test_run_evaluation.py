"""Unit and integration tests for src.udc.run_evaluation.

Tests cover:
- load_campaign: JSON loading and single-dict wrapping
- pool_pareto_front: pooling across multiple runs, filtering bad records
- reconstruct_controller: tree string -> GPController round-trip
- run_evaluation: end-to-end with 1 scenario, 3 synthetic seeds

All tests use synthetic data; no real GP campaign required.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List

import deap.gp as deap_gp
import pytest
import yaml

import src.udc.run_evaluation as evaluation_module
from src.udc.gp import create_pset
from src.udc.run_evaluation import (
    LOCKED_VALIDATION_SEEDS,
    load_campaign,
    load_locked_validation_seeds,
    pool_pareto_front,
    reconstruct_controller,
    run_evaluation,
    run_validation_selection,
    select_run_policies,
)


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
# Frozen validation protocol
# ---------------------------------------------------------------------------

class TestValidationProtocol:
    def test_locked_validation_seed_file_and_disjoint_bands(self):
        validation = load_locked_validation_seeds()
        calibration = json.loads(
            Path("results/calibration_seeds.json").read_text(encoding="utf-8")
        )
        assert validation == list(range(820, 840))
        assert validation == LOCKED_VALIDATION_SEEDS
        assert set(validation).isdisjoint(range(1, 501))
        assert set(validation).isdisjoint(calibration)
        assert set(validation).isdisjoint(range(900, 920))

    @pytest.mark.parametrize("bad_seeds", [[501], [800], [900], [820, 820], []])
    def test_selection_rejects_non_validation_or_duplicate_seeds(self, bad_seeds):
        with pytest.raises(ValueError, match="validation seeds"):
            select_run_policies([_fake_run(0, n_pareto=1)], bad_seeds)

    def test_selection_only_freezes_one_policy_per_run_without_test_data(
        self, tmp_path, monkeypatch
    ):
        class FakeRunner:
            def __init__(self, config_path):
                self.config_path = config_path

            def run_episode(self, controller, scenario, seed):
                return SimpleNamespace(
                    weighted_pdr=0.8,
                    penalised_latency_ms=100.0,
                    critical_pdr=0.9,
                ), []

        monkeypatch.setattr(evaluation_module, "EpisodeRunner", FakeRunner)
        runs = [_fake_run(index, n_pareto=1) for index in range(20)]
        campaign = tmp_path / "campaign.json"
        campaign.write_text(json.dumps(runs), encoding="utf-8")
        validation_file = tmp_path / "validation.json"
        validation_file.write_text(
            json.dumps(LOCKED_VALIDATION_SEEDS), encoding="utf-8"
        )
        selections_file = tmp_path / "selected.json"

        payload = run_validation_selection(
            campaign_path=str(campaign),
            validation_seeds_path=validation_file,
            out_path=selections_file,
        )

        assert payload["test_seed_file_read"] is False
        assert payload["selected_policy_count"] == 20
        assert [
            item["run_index"] for item in payload["selected_policies"]
        ] == list(range(20))
        assert all(
            item["validation_seeds"] == LOCKED_VALIDATION_SEEDS
            for item in payload["selected_policies"]
        )
        assert selections_file.exists()

    def test_production_evaluation_requires_pre_frozen_selections(
        self, tmp_path
    ):
        campaign = tmp_path / "campaign.json"
        campaign.write_text(
            json.dumps([_fake_run(0, n_pareto=1)]), encoding="utf-8"
        )
        with pytest.raises(ValueError, match="frozen selection artifact"):
            run_evaluation(
                campaign_path=str(campaign),
                seeds_path=str(tmp_path / "must_not_be_opened.json"),
                out_dir=str(tmp_path),
            )


# ---------------------------------------------------------------------------
# run_evaluation — end-to-end with synthetic campaign + 1 scenario
# ---------------------------------------------------------------------------

class TestRunEvaluation:
    """Run a minimal end-to-end evaluation (1 run, 1 scenario, 3 seeds)."""

    @pytest.fixture
    def minimal_campaign(self, tmp_path):
        run = _fake_run(0, n_pareto=2)
        campaign_path = tmp_path / "logs" / "campaign_results.json"
        _write_json(str(campaign_path), [run])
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
            n_seeds=1,
            validation_seeds=[820],
            config_path=minimal_config,
        )

        out_file = tmp_path / "logs" / "per_seed_results.json"
        assert out_file.exists(), "per_seed_results.json must be written"

        data = json.loads(out_file.read_text())
        assert "seeds"     in data
        assert "gp"        in data
        assert "heuristic" in data
        assert "random"    in data
        assert data["seeds"] == [700]

    def test_result_has_correct_keys(
        self, tmp_path, minimal_campaign, minimal_seeds, minimal_config
    ):
        result = run_evaluation(
            campaign_path=minimal_campaign,
            seeds_path=minimal_seeds,
            out_dir=str(tmp_path),
            scenarios=["normal"],
            n_seeds=1,
            validation_seeds=[820],
            config_path=minimal_config,
        )
        for obj in ("weighted_pdr", "penalised_latency", "critical_pdr"):
            assert f"normal|{obj}" in result["gp"]
            assert f"normal|{obj}" in result["heuristic"]
            assert f"normal|{obj}" in result["random"]

    def test_seed_count_matches(
        self, tmp_path, minimal_campaign, minimal_seeds, minimal_config
    ):
        result = run_evaluation(
            campaign_path=minimal_campaign,
            seeds_path=minimal_seeds,
            out_dir=str(tmp_path),
            scenarios=["normal"],
            n_seeds=1,
            validation_seeds=[820],
            config_path=minimal_config,
        )
        for key, vals in result["gp"].items():
            assert len(vals) == 1, f"{key}: expected 1 value, got {len(vals)}"

    def test_values_in_valid_range(
        self, tmp_path, minimal_campaign, minimal_seeds, minimal_config
    ):
        result = run_evaluation(
            campaign_path=minimal_campaign,
            seeds_path=minimal_seeds,
            out_dir=str(tmp_path),
            scenarios=["normal"],
            n_seeds=1,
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
            n_seeds=1,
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
