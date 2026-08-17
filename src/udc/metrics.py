"""metrics.py
Evaluation metrics for the UDC GP experiment, aligned to
Corrected_Methodology_Specification.pdf, Section 6.2 (objectives)
and Section 9.3 (statistical analysis).

Pure functions only — no tight coupling to specific internal structures.
Operates on BlockRecord sequences or dict lists so it can be developed
and tested against fake data or real EpisodeResult outputs.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import random
from typing import Any, Dict, List, Sequence, Union

try:
    from scipy.stats import wilcoxon
except ImportError:
    wilcoxon = None

# ---------------------------------------------------------------------
# Priority weights (contract.py Priority enum: CRITICAL=0 ... LOW=3)
# ---------------------------------------------------------------------
PRIORITY_WEIGHTS = {0: 8, 1: 4, 2: 2, 3: 1}  # CRITICAL, HIGH, MEDIUM, LOW


@dataclass(frozen=True)
class BlockRecord:
    """Minimal per-block record needed to compute the three objectives.
    Mirrors the fields EpisodeRunner will emit per block;
    stand in with fake data until episode.py exists.
    """
    priority: int       # 0=CRITICAL .. 3=LOW
    delivered: bool
    latency_ms: float   # actual end-to-end latency if delivered
    ttl_ms: float       # full TTL, used as the penalty if undelivered


def _get_attr(obj: Any, name: str, default: Any = None) -> Any:
    """Helper to extract attribute from either a dataclass or a dict."""
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


# ---------------------------------------------------------------------
# §6.2 O1 — Weighted PDR
# ---------------------------------------------------------------------
def weighted_pdr(blocks: Sequence[Union[BlockRecord, Dict[str, Any]]]) -> float:
    """Sum(w * delivered) / Sum(w * generated), weights per PRIORITY_WEIGHTS."""
    if not blocks:
        return 0.0
    num = sum(
        PRIORITY_WEIGHTS[_get_attr(b, "priority")]
        for b in blocks
        if _get_attr(b, "delivered")
    )
    den = sum(PRIORITY_WEIGHTS[_get_attr(b, "priority")] for b in blocks)
    return num / den if den > 0 else 0.0


def unweighted_pdr(blocks: Sequence[Union[BlockRecord, Dict[str, Any]]]) -> float:
    """Sum(delivered) / Sum(generated), unweighted block count."""
    if not blocks:
        return 0.0
    delivered = sum(1 for b in blocks if _get_attr(b, "delivered"))
    return float(delivered) / len(blocks)


# ---------------------------------------------------------------------
# §6.2 O2 — Penalised mean latency
# Undelivered blocks contribute their FULL TTL, not zero and not "ignored".
# ---------------------------------------------------------------------
def penalised_latency(blocks: Sequence[Union[BlockRecord, Dict[str, Any]]]) -> float:
    """Mean end-to-end latency across all blocks, undelivered contributing full TTL."""
    if not blocks:
        return 0.0
    total = sum(
        _get_attr(b, "latency_ms")
        if _get_attr(b, "delivered")
        else _get_attr(b, "ttl_ms")
        for b in blocks
    )
    return total / len(blocks)


# ---------------------------------------------------------------------
# §6.2 O3 — CRITICAL-class PDR
# ---------------------------------------------------------------------
def critical_pdr(blocks: Sequence[Union[BlockRecord, Dict[str, Any]]]) -> float:
    """Delivery ratio restricted to CRITICAL (priority == 0) blocks."""
    critical = [b for b in blocks if _get_attr(b, "priority") == 0]
    if not critical:
        return 0.0
    return sum(1 for b in critical if _get_attr(b, "delivered")) / len(critical)


# ---------------------------------------------------------------------
# Diagnostic only (NOT an objective) — Jain's fairness index
# Kept per feedback point 1: retained as a diagnostic on per-link
# throughput allocation, not used anywhere in fitness or hypothesis tests.
# ---------------------------------------------------------------------
def jains_fairness_index(allocations: Sequence[float]) -> float:
    """Jain's fairness index, in (0, 1]. 1 = perfectly fair. Diagnostic only."""
    if not allocations:
        return 0.0
    n = len(allocations)
    num = sum(allocations) ** 2
    den = n * sum(x ** 2 for x in allocations)
    return num / den if den > 0 else 0.0


# ---------------------------------------------------------------------
# Accounting identity check (§4.3)
# Asserted every episode to prevent deferral exploit.
# ---------------------------------------------------------------------
def accounting_identity_holds(
    generated: int,
    delivered: int,
    dropped_channel: int,
    dropped_overflow: int,
    expired: int,
    residual_at_end: int,
) -> bool:
    """Asserts generated == delivered + dropped_channel + dropped_overflow + expired + residual_at_end."""
    return generated == (
        delivered
        + dropped_channel
        + dropped_overflow
        + expired
        + residual_at_end
    )


# ---------------------------------------------------------------------
# Convergence diagnostic (kept — not an objective, not a hypothesis test)
# ---------------------------------------------------------------------
def fitness_convergence(
    fitness_by_generation: Sequence[float],
    tol: float = 1e-4,
    patience: int = 5,
) -> Dict[str, Any]:
    """Evaluates generation-by-generation fitness plateau."""
    if not fitness_by_generation:
        return {"converged_at": None, "final_fitness": None}
    stable_count = 0
    converged_at = None
    for i in range(1, len(fitness_by_generation)):
        delta = fitness_by_generation[i] - fitness_by_generation[i - 1]
        if abs(delta) < tol:
            stable_count += 1
            if stable_count >= patience and converged_at is None:
                converged_at = i - patience + 1
        else:
            stable_count = 0
    return {
        "converged_at": converged_at,
        "final_fitness": fitness_by_generation[-1],
        "best_fitness": max(fitness_by_generation),
    }


# =======================================================================
# §9.3 — Statistical analysis
# =======================================================================
def paired_wilcoxon(
    gp_values: Sequence[float], heuristic_values: Sequence[float]
) -> Dict[str, Any]:
    """Wilcoxon signed-rank test on paired per-seed differences.
    gp_values[i] and heuristic_values[i] MUST come from the same seed i —
    this is what makes the comparison paired rather than independent.
    Returns dict with statistic, p-value, and the raw differences.
    """
    if len(gp_values) != len(heuristic_values):
        raise ValueError(
            "gp_values and heuristic_values must be the same length "
            "(one paired observation per seed)"
        )
    if wilcoxon is None:
        raise ImportError("scipy is required: pip install scipy")
    diffs = [g - h for g, h in zip(gp_values, heuristic_values)]
    if all(d == 0 for d in diffs):
        return {"statistic": 0.0, "p_value": 1.0, "diffs": diffs}
    stat, p = wilcoxon(gp_values, heuristic_values)
    return {"statistic": float(stat), "p_value": float(p), "diffs": diffs}


def cliffs_delta(
    gp_values: Sequence[float], heuristic_values: Sequence[float]
) -> float:
    """Cliff's delta effect size, in [-1, 1].
    +1: every GP value > every heuristic value.
    -1: every GP value < every heuristic value.
    0: no stochastic dominance either way.
    """
    n_gp, n_h = len(gp_values), len(heuristic_values)
    if n_gp == 0 or n_h == 0:
        return 0.0
    more = sum(1 for g in gp_values for h in heuristic_values if g > h)
    less = sum(1 for g in gp_values for h in heuristic_values if g < h)
    return (more - less) / (n_gp * n_h)


def cliffs_delta_bootstrap_ci(
    gp_values: Sequence[float],
    heuristic_values: Sequence[float],
    n_boot: int = 2000,
    ci: float = 0.95,
    seed: int = 0,
) -> Dict[str, float]:
    """Bootstrap CI for Cliff's delta by resampling paired (seed-matched) indices."""
    rng = random.Random(seed)
    n = len(gp_values)
    if n == 0 or n != len(heuristic_values):
        return {"point": 0.0, "lower": 0.0, "upper": 0.0}

    point = cliffs_delta(gp_values, heuristic_values)
    boots = []
    for _ in range(n_boot):
        idx = [rng.randrange(n) for _ in range(n)]
        g_s = [gp_values[i] for i in idx]
        h_s = [heuristic_values[i] for i in idx]
        boots.append(cliffs_delta(g_s, h_s))
    boots.sort()
    lo_i = int((1 - ci) / 2 * n_boot)
    hi_i = int((1 + ci) / 2 * n_boot) - 1
    return {"point": point, "lower": boots[lo_i], "upper": boots[hi_i]}


def holm_bonferroni(
    p_values: Sequence[float], alpha: float = 0.05
) -> List[Dict[str, Any]]:
    """Holm-Bonferroni step-down correction.
    Declared family per §9.3: 5 scenarios x 3 objectives = 15 tests.
    Returns a list (in ORIGINAL order) of dicts: {p, rank, threshold, reject}.
    """
    m = len(p_values)
    indexed = sorted(range(m), key=lambda i: p_values[i])
    results: List[Any] = [None] * m
    reject_all_below_this_rank = True
    for rank, i in enumerate(indexed):  # rank is 0-based
        threshold = alpha / (m - rank)
        reject = reject_all_below_this_rank and (p_values[i] <= threshold)
        if not reject:
            reject_all_below_this_rank = False
        results[i] = {
            "p": p_values[i],
            "rank": rank + 1,
            "threshold": threshold,
            "reject": reject,
        }
    return results


def confidence_interval_95(values: Sequence[float]) -> Dict[str, Any]:
    """Mean +/- 95% CI, normal approximation. Used only for descriptive
    reporting (e.g. mean +/- SD across seeds in §9.3), NEVER as a
    substitute for the Wilcoxon test above.
    """
    n = len(values)
    if n == 0:
        return {"mean": 0.0, "lower": 0.0, "upper": 0.0, "n": 0}
    mean = sum(values) / n
    if n > 1:
        variance = sum((x - mean) ** 2 for x in values) / (n - 1)
        std_err = math.sqrt(variance / n)
    else:
        std_err = 0.0
    margin = 1.96 * std_err
    return {"mean": mean, "lower": mean - margin, "upper": mean + margin, "n": n}


def bootstrap_summary_95(
    values: Sequence[float],
    n_boot: int = 2000,
    seed: int = 0,
) -> Dict[str, Any]:
    """Return mean, sample SD, and a percentile-bootstrap 95% CI."""
    n = len(values)
    if n == 0:
        return {
            "mean": 0.0, "sd": 0.0, "lower": 0.0, "upper": 0.0, "n": 0
        }
    mean = sum(values) / n
    sd = (
        math.sqrt(sum((x - mean) ** 2 for x in values) / (n - 1))
        if n > 1 else 0.0
    )
    rng = random.Random(seed)
    bootstrap_means = sorted(
        sum(values[rng.randrange(n)] for _ in range(n)) / n
        for _ in range(n_boot)
    )
    return {
        "mean": mean,
        "sd": sd,
        "lower": bootstrap_means[int(0.025 * n_boot)],
        "upper": bootstrap_means[min(n_boot - 1, int(0.975 * n_boot))],
        "n": n,
    }
