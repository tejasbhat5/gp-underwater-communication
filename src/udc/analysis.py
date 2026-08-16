"""analysis.py
Reads CSV/JSON experiment output (see DATA_FORMAT.md), computes the
three §6.2 objectives, runs the §9.3 paired statistical comparison
(Wilcoxon + Cliff's delta + Holm-Bonferroni), and generates the
standard figure set.

Two modes:
1. run_full_analysis() — convergence + descriptive figures for a
                        single run (works with sample/fake data today).
2. run_gp_vs_heuristic() — the actual hypothesis-test pipeline
                           (§9.3), once real per-seed results exist.
"""

from __future__ import annotations

import csv
import json
import math
import os
from typing import Any, Dict, List

from .metrics import (
    bootstrap_summary_95,
    cliffs_delta_bootstrap_ci,
    fitness_convergence,
    holm_bonferroni,
    paired_wilcoxon,
)
from . import plotting


def load_records(path: str) -> List[Dict[str, Any]]:
    """Load a list of experiment records from .csv or .json."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".json":
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else [data]
    elif ext == ".csv":
        with open(path, "r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            return [{k: _coerce(v) for k, v in row.items()} for row in reader]
    else:
        raise ValueError(f"Unsupported file type: {ext}")


def _coerce(v: str) -> Any:
    try:
        return int(v)
    except (ValueError, TypeError):
        try:
            return float(v)
        except (ValueError, TypeError):
            return v


def summarize(records: List[Dict[str, Any]], field: str) -> Dict[str, Any]:
    values = [r[field] for r in records if field in r]
    return bootstrap_summary_95(values)


def run_full_analysis(
    input_path: str = "results/logs/sample_experiment.json",
    out_dir: str = "results",
) -> Dict[str, Any]:
    """Descriptive / convergence analysis for a single run."""
    records = load_records(input_path)
    records.sort(key=lambda r: r.get("generation", 0))
    for record in records:
        record.setdefault("weighted_pdr", record.get("fitness", 0.0))
        record.setdefault("penalised_latency_ms", record.get("latency", 0.0))
        record.setdefault("critical_pdr", record.get("pdr", 0.0))

    generations = [r["generation"] for r in records]
    weighted_pdr = [r["weighted_pdr"] for r in records]
    penalised_latency_ms = [r["penalised_latency_ms"] for r in records]
    critical_pdr = [r["critical_pdr"] for r in records]

    conv = fitness_convergence(weighted_pdr)

    plotting.convergence_plot(
        generations,
        weighted_pdr,
        conv["converged_at"],
        out_path=f"{out_dir}/figures/weighted_pdr_convergence.png",
    )
    plotting.line_plot(
        generations,
        penalised_latency_ms,
        "Generation",
        "Penalised Latency (ms)",
        "Latency vs Generation",
        out_path=f"{out_dir}/figures/latency_vs_generation.png",
    )
    plotting.line_plot(
        generations,
        critical_pdr,
        "Generation",
        "Critical PDR",
        "Critical PDR vs Generation",
        out_path=f"{out_dir}/figures/critical_pdr_vs_generation.png",
    )

    summary = {
        "weighted_pdr_convergence": conv,
        "latency_ci95": summarize(records, "penalised_latency_ms"),
        "critical_pdr_ci95": summarize(records, "critical_pdr"),
    }
    os.makedirs(f"{out_dir}/statistics", exist_ok=True)
    with open(f"{out_dir}/statistics/summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print(
        f"Analysis complete. Figures -> {out_dir}/figures/, "
        f"stats -> {out_dir}/statistics/summary.json"
    )
    return summary


def select_best_tree_from_pareto(
    pareto_front: List[Dict[str, Any]]
) -> Dict[str, Any]:
    """Selects 1 tree from Pareto front by minimizing Euclidean distance to ideal point (1, 0, 1).
    Methodology §9.2 tree selection rule.
    Fitnesses are [weighted_pdr, penalised_latency_ms, critical_pdr].
    """
    if not pareto_front:
        raise ValueError("Pareto front cannot be empty")

    w_pdrs = [ind["fitness"][0] for ind in pareto_front]
    lats = [ind["fitness"][1] for ind in pareto_front]
    c_pdrs = [ind["fitness"][2] for ind in pareto_front]

    min_w, max_w = min(w_pdrs), max(w_pdrs)
    min_l, max_l = min(lats), max(lats)
    min_c, max_c = min(c_pdrs), max(c_pdrs)

    best_ind = None
    best_dist = float("inf")
    best_nodes = float("inf")

    for ind in pareto_front:
        f = ind["fitness"]
        # Normalise to [0,1]
        norm_w = (f[0] - min_w) / (max_w - min_w) if max_w > min_w else 1.0
        norm_l = (f[1] - min_l) / (max_l - min_l) if max_l > min_l else 0.0
        norm_c = (f[2] - min_c) / (max_c - min_c) if max_c > min_c else 1.0

        # Distance to ideal (1, 0, 1)
        dist = math.sqrt((1.0 - norm_w) ** 2 + (0.0 - norm_l) ** 2 + (1.0 - norm_c) ** 2)
        nodes = ind.get("nodes", 100)

        if dist < best_dist or (abs(dist - best_dist) < 1e-6 and nodes < best_nodes):
            best_dist = dist
            best_nodes = nodes
            best_ind = ind

    return best_ind or pareto_front[0]


def run_gp_vs_heuristic(
    gp_by_seed: Dict[str, List[float]],
    heuristic_by_seed: Dict[str, List[float]],
    scenarios: List[str],
    objectives: List[str],
    out_dir: str = "results",
    alpha: float = 0.05,
    random_by_seed: Dict[str, List[float]] | None = None,
) -> Dict[str, Any]:
    """The real §9.3 statistical hypothesis test pipeline.

    gp_by_seed / heuristic_by_seed: {"scenario|objective": [values indexed
    by the SAME seed order]}.
    Declared family (§9.3): 5 scenarios x 3 objectives = 15 tests,
    corrected together via Holm-Bonferroni.
    """
    keys = [f"{s}|{o}" for s in scenarios for o in objectives]
    raw_p = []
    per_cell: Dict[str, Any] = {}

    for key in keys:
        gp_vals = gp_by_seed[key]
        h_vals = heuristic_by_seed[key]
        test = paired_wilcoxon(gp_vals, h_vals)
        delta_ci = cliffs_delta_bootstrap_ci(gp_vals, h_vals)
        per_cell[key] = {
            "gp_mean_sd": bootstrap_summary_95(gp_vals),
            "heuristic_mean_sd": bootstrap_summary_95(h_vals),
            "wilcoxon_p": test["p_value"],
            "cliffs_delta": delta_ci["point"],
            "cliffs_delta_ci95": [delta_ci["lower"], delta_ci["upper"]],
        }
        raw_p.append(test["p_value"])

    holm_results = holm_bonferroni(raw_p, alpha=alpha)
    for key, holm in zip(keys, holm_results):
        per_cell[key]["holm_adjusted_reject"] = holm["reject"]
        per_cell[key]["holm_threshold"] = holm["threshold"]

    os.makedirs(f"{out_dir}/statistics", exist_ok=True)
    with open(f"{out_dir}/statistics/gp_vs_heuristic.json", "w", encoding="utf-8") as f:
        json.dump(per_cell, f, indent=2)

    # Generate one box plot per objective, with scenarios on the x-axis
    for o in objectives:
        data: Dict[str, List[float]] = {}
        for s in scenarios:
            data[f"{s}\n(GP)"] = gp_by_seed[f"{s}|{o}"]
            data[f"{s}\n(H)"] = heuristic_by_seed[f"{s}|{o}"]
            if random_by_seed is not None:
                data[f"{s}\n(Random)"] = random_by_seed[f"{s}|{o}"]
        plotting.box_plot(
            data,
            ylabel=o,
            title=f"{o}: GP vs Heuristic (paired, n=20)",
            out_path=f"{out_dir}/figures/box_{o}.png",
        )

    print(
        f"GP-vs-heuristic analysis complete. "
        f"Stats -> {out_dir}/statistics/gp_vs_heuristic.json, "
        f"Figures -> {out_dir}/figures/box_*.png"
    )
    return per_cell


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="UDC-GP Analysis Pipeline (Student C §9.2/§9.3)"
    )
    parser.add_argument(
        "--mode",
        choices=["sample", "gp_vs_heuristic"],
        default="sample",
        help=(
            "sample: run convergence + descriptive analysis on sample data "
            "(default). "
            "gp_vs_heuristic: run §9.3 statistical pipeline on real per-seed "
            "results from evolve.py (requires --input)."
        ),
    )
    parser.add_argument(
        "--input",
        default="results/logs/sample_experiment.json",
        help=(
            "Input file path. For 'sample' mode: per-generation JSON log. "
            "For 'gp_vs_heuristic' mode: per_seed_results.json from evolve.py "
            "(see DATA_FORMAT.md)."
        ),
    )
    parser.add_argument(
        "--out-dir",
        default="results",
        help="Output directory for figures and statistics (default: results/).",
    )
    args = parser.parse_args()

    if args.mode == "sample":
        run_full_analysis(input_path=args.input, out_dir=args.out_dir)

    elif args.mode == "gp_vs_heuristic":
        import json as _json

        print(f"Loading per-seed results from {args.input} ...")
        with open(args.input, "r", encoding="utf-8") as _f:
            _data = _json.load(_f)

        _scenarios = list(
            dict.fromkeys(k.split("|")[0] for k in _data["gp"])
        )
        _objectives = ["weighted_pdr", "penalised_latency", "critical_pdr"]

        run_gp_vs_heuristic(
            gp_by_seed=_data["gp"],
            heuristic_by_seed=_data["heuristic"],
            scenarios=_scenarios,
            objectives=_objectives,
            random_by_seed=_data.get("random"),
            out_dir=args.out_dir,
        )

