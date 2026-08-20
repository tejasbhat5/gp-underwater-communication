"""Unit tests for src.udc.metrics."""

from src.udc.metrics import (
    bootstrap_summary_95,
    BlockRecord,
    accounting_identity_holds,
    cliffs_delta,
    cliffs_delta_bootstrap_ci,
    critical_pdr,
    fitness_convergence,
    holm_bonferroni,
    jains_fairness_index,
    paired_wilcoxon,
    penalised_latency,
    unweighted_pdr,
    weighted_pdr,
)


def test_bootstrap_summary_reports_sd_and_reproducible_ci():
    first = bootstrap_summary_95([1.0, 2.0, 3.0, 4.0], n_boot=200, seed=7)
    second = bootstrap_summary_95([1.0, 2.0, 3.0, 4.0], n_boot=200, seed=7)
    assert first == second
    assert first["mean"] == 2.5
    assert first["sd"] > 0.0
    assert first["lower"] <= first["mean"] <= first["upper"]


def test_objectives_calculation():
    blocks = [
        BlockRecord(priority=0, delivered=True, latency_ms=100.0, ttl_ms=1000.0),
        BlockRecord(priority=0, delivered=False, latency_ms=0.0, ttl_ms=1000.0),
        BlockRecord(priority=3, delivered=True, latency_ms=200.0, ttl_ms=2000.0),
    ]

    # Weighted PDR: CRITICAL w=8, LOW w=1
    # Generated weights: 8 + 8 + 1 = 17
    # Delivered weights: 8 + 1 = 9 -> 9 / 17
    assert abs(weighted_pdr(blocks) - (9.0 / 17.0)) < 1e-6

    # Unweighted PDR: 2 delivered blocks out of 3 generated blocks.
    assert abs(unweighted_pdr(blocks) - (2.0 / 3.0)) < 1e-6

    # Penalised latency: (100 + 1000 + 200) / 3 = 1300 / 3 = 433.333
    assert abs(penalised_latency(blocks) - (1300.0 / 3.0)) < 1e-6

    # Critical PDR: 1 delivered out of 2 = 0.5
    assert abs(critical_pdr(blocks) - 0.5) < 1e-6


def test_jains_fairness():
    assert abs(jains_fairness_index([10.0, 10.0, 10.0]) - 1.0) < 1e-6
    assert jains_fairness_index([10.0, 0.0]) < 1.0


def test_accounting_identity():
    assert accounting_identity_holds(
        generated=100,
        delivered=70,
        dropped_channel=10,
        dropped_overflow=5,
        expired=10,
        residual_at_end=5,
    )
    assert not accounting_identity_holds(
        generated=100,
        delivered=70,
        dropped_channel=10,
        dropped_overflow=5,
        expired=10,
        residual_at_end=0,
    )


def test_statistical_tests():
    # n=6 same-direction pairs → two-tailed Wilcoxon W=21, p=0.03125 < 0.05.
    # (n=5 gives minimum p=0.0625 which is not reliably < 0.05.)
    gp_vals = [0.9, 0.85, 0.88, 0.92, 0.87, 0.91]
    h_vals  = [0.7, 0.65, 0.68, 0.72, 0.67, 0.71]

    res_wilc = paired_wilcoxon(gp_vals, h_vals)
    assert res_wilc["p_value"] < 0.05

    delta = cliffs_delta(gp_vals, h_vals)
    assert delta == 1.0

    ci = cliffs_delta_bootstrap_ci(gp_vals, h_vals, n_boot=100)
    assert ci["point"] == 1.0

    p_vals = [0.001, 0.02, 0.5, 0.03, 0.049]
    h_res = holm_bonferroni(p_vals, alpha=0.05)
    assert len(h_res) == 5
    assert h_res[0]["reject"] is True
