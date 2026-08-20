"""Tests for reproducible G3 convergence diagnostics."""

import pytest

from src.udc.evolve import (
    _hypervolume_3d_minimisation,
    build_convergence_report,
)


def _record(generation, front, duplicate_pct, front_size=1):
    return {
        "generation": generation,
        "front_fitness": front,
        "front_size": front_size,
        "unique_front_size": front_size,
        "duplicate_pct": duplicate_pct,
        "population_mean_weighted_pdr": 0.5,
        "population_mean_latency_ms": 100.0,
        "population_mean_critical_pdr": 0.5,
        "population_mean_nodes": 4.0,
        "population_mean_height": 2.0,
        "representative": {
            "str": "rate_norm(ctx)",
            "nodes": 2,
            "height": 1,
            "fitness": front[0],
        },
    }


def test_hypervolume_single_box_is_exact():
    value = _hypervolume_3d_minimisation(
        [[0.2, 0.3, 0.4]], (1.0, 1.0, 1.0)
    )
    assert value == pytest.approx(0.8 * 0.7 * 0.6)


def test_hypervolume_two_overlapping_boxes_is_exact():
    value = _hypervolume_3d_minimisation(
        [[0.2, 0.8, 0.8], [0.8, 0.2, 0.8]],
        (1.0, 1.0, 1.0),
    )
    assert value == pytest.approx(0.032 + 0.032 - 0.008)


def test_convergence_report_records_requested_g3_fields():
    runs = [
        {
            "run_index": 0,
            "history": [
                _record(0, [[0.5, 200.0, 0.4]], 25.0),
                _record(1, [[0.8, 100.0, 0.7]], 0.0),
            ],
        },
        {
            "run_index": 1,
            "history": [
                _record(0, [[0.6, 180.0, 0.5]], 20.0),
                _record(1, [[0.9, 90.0, 0.8]], 5.0),
            ],
        },
    ]

    report = build_convergence_report(runs)

    assert report["run_count"] == 2
    assert report["plateau_rule"] is None
    assert report["hypervolume"]["loss_space_reference_point"] == [1.1, 1.1, 1.1]
    assert [row["generation"] for row in report["curves"]] == [0, 1]
    final = report["curves"][1]
    assert set(final) >= {
        "hypervolume", "front_size", "duplicate_pct", "mean_nodes",
        "mean_height", "representative_weighted_pdr",
        "representative_latency_ms", "representative_critical_pdr",
    }
    assert final["duplicate_pct"]["mean"] == pytest.approx(2.5)
