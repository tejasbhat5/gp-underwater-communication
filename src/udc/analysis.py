"""analysis.py
Student C's single unified evaluation, plotting, and analysis module.
Adheres strictly to the 12-file methodology structure.

Responsibilities:
1. Plotting wrappers (matplotlib)
2. Evaluation Bridge: parses evolve.py output, reconstructs GPController,
   evaluates against heuristic on 20 locked seeds (evaluate mode).
3. Statistical Pipeline: runs paired Wilcoxon, Cliff's delta, and Holm-Bonferroni
   on the evaluation output (gp_vs_heuristic mode).
4. Descriptive/Convergence analysis on a single run (sample mode).
"""

from __future__ import annotations

import csv
import json
import math
import os
from typing import Any, Dict, List, Optional, Sequence
import matplotlib.pyplot as plt

import deap.gp as deap_gp

from .baselines import StaticPriorityHeuristic
from .episode import EpisodeRunner
from .gp import GPController, create_pset
from .metrics import (
    bootstrap_summary_95,
    cliffs_delta_bootstrap_ci,
    confidence_interval_95,
    critical_pdr,
    fitness_convergence,
    holm_bonferroni,
    paired_wilcoxon,
    penalised_latency,
    weighted_pdr,
)

# Canonical test scenarios and objectives (§9.3 declared family)
SCENARIOS  = ["normal", "cable_severed", "acoustic_degraded",
               "acoustic_jamming", "compound_failure"]
OBJECTIVES = ["weighted_pdr", "penalised_latency", "critical_pdr"]

_OBJ_FN = {
    "weighted_pdr":      weighted_pdr,
    "penalised_latency": penalised_latency,
    "critical_pdr":      critical_pdr,
}


# ===========================================================================
# 1. PLOTTING (formerly plotting.py)
# ===========================================================================

def _save(fig, out_path: Optional[str]):
    if out_path:
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        fig.savefig(out_path, dpi=150, bbox_inches="tight")
        plt.close(fig)
    else:
        plt.show()

def line_plot(
    x: Sequence[float], y: Sequence[float], xlabel: str, ylabel: str,
    title: str, out_path: Optional[str] = None, label: Optional[str] = None,
):
    fig, ax = plt.subplots(figsize=(7, 4.5))
    ax.plot(x, y, marker="o", markersize=3, label=label)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.grid(alpha=0.3)
    if label:
        ax.legend()
    _save(fig, out_path)

def multi_line_plot(
    x: Sequence[float], series: Dict[str, Sequence[float]], xlabel: str,
    ylabel: str, title: str, out_path: Optional[str] = None,
):
    fig, ax = plt.subplots(figsize=(7, 4.5))
    for name, y in series.items():
        ax.plot(x, y, marker="o", markersize=3, label=name)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.legend()
    ax.grid(alpha=0.3)
    _save(fig, out_path)

def box_plot(
    data: Dict[str, Sequence[float]], ylabel: str, title: str,
    out_path: Optional[str] = None,
):
    fig, ax = plt.subplots(figsize=(7, 4.5))
    ax.boxplot(data.values(), tick_labels=list(data.keys()))
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.grid(alpha=0.3, axis="y")
    _save(fig, out_path)

def convergence_plot(
    generations: Sequence[float], fitness: Sequence[float],
    converged_at: Optional[int], out_path: Optional[str] = None,
):
    fig, ax = plt.subplots(figsize=(7, 4.5))
    ax.plot(generations, fitness, marker="o", markersize=3, color="tab:blue")
    if converged_at is not None:
        ax.axvline(
            converged_at, color="tab:red", linestyle="--",
            label=f"Converged @ gen {converged_at}",
        )
        ax.legend()
    ax.set_xlabel("Generation")
    ax.set_ylabel("Fitness")
    ax.set_title("Fitness Convergence")
    ax.grid(alpha=0.3)
    _save(fig, out_path)


# ===========================================================================
# 2. ANALYSIS CORE
# ===========================================================================

def load_records(path: str) -> List[Dict[str, Any]]:
    ext = os.path.splitext(path)[1].lower()
    if ext == ".json":
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else [data]
    elif ext == ".csv":
        with open(path, "r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            return [{k: _coerce(v) for k, v in row.items()} for row in reader]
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
        norm_w = (f[0] - min_w) / (max_w - min_w) if max_w > min_w else 1.0
        norm_l = (f[1] - min_l) / (max_l - min_l) if max_l > min_l else 0.0
        norm_c = (f[2] - min_c) / (max_c - min_c) if max_c > min_c else 1.0
        dist = math.sqrt((1.0 - norm_w) ** 2 + (0.0 - norm_l) ** 2 + (1.0 - norm_c) ** 2)
        nodes = ind.get("nodes", 100)
        if dist < best_dist or (abs(dist - best_dist) < 1e-6 and nodes < best_nodes):
            best_dist = dist
            best_nodes = nodes
            best_ind = ind
    return best_ind or pareto_front[0]

def reconstruct_controller(tree_str: str, defer_threshold: float = 0.0) -> GPController:
    pset = create_pset()
    tree = deap_gp.PrimitiveTree.from_string(tree_str, pset)
    return GPController(tree=tree, pset=pset, defer_threshold=defer_threshold)


# ===========================================================================
# 3. PIPELINE EXECUTIONS
# ===========================================================================

def run_full_analysis(input_path: str = "results/logs/sample_experiment.json", out_dir: str = "results") -> Dict[str, Any]:
    """Mode: sample -> Descriptive / convergence analysis for a single run.

    Supports two convergence log schemas:
    - §6.2 schema: weighted_pdr, penalised_latency_ms, critical_pdr  (from test fixtures & new run_evaluation.py)
    - Legacy schema: fitness, latency, throughput, pdr  (from older generate_sample_data.py logs)
    """
    records = load_records(input_path)
    records.sort(key=lambda r: r.get("generation", 0))
    generations = [r.get("generation", 0) for r in records]

    first = records[0] if records else {}
    if "weighted_pdr" in first:
        # §6.2 schema
        w_pdr = [r.get("weighted_pdr", 0.0) for r in records]
        lat   = [r.get("penalised_latency_ms", 0.0) for r in records]
        c_pdr = [r.get("critical_pdr", 0.0) for r in records]
        conv = fitness_convergence(w_pdr)
        convergence_plot(generations, w_pdr, conv["converged_at"], out_path=f"{out_dir}/figures/weighted_pdr_convergence.png")
        line_plot(generations, lat, "Generation", "Penalised Latency (ms)", "Latency vs Generation", out_path=f"{out_dir}/figures/latency_vs_generation.png")
        line_plot(generations, c_pdr, "Generation", "Critical PDR", "Critical PDR vs Generation", out_path=f"{out_dir}/figures/critical_pdr_vs_generation.png")
        summary = {
            "weighted_pdr_convergence": conv,
            "latency_ci95": summarize(records, "penalised_latency_ms"),
            "critical_pdr_ci95": summarize(records, "critical_pdr"),
        }
    else:
        # Legacy schema
        fitness    = [r.get("fitness", 0.0) for r in records]
        latency    = [r.get("latency", 0.0) for r in records]
        throughput = [r.get("throughput", 0.0) for r in records]
        pdr        = [r.get("pdr", 0.0) for r in records]
        conv = fitness_convergence(fitness)
        convergence_plot(generations, fitness, conv["converged_at"], out_path=f"{out_dir}/figures/fitness_convergence.png")
        line_plot(generations, latency, "Generation", "Latency (ms)", "Latency vs Generation", out_path=f"{out_dir}/figures/latency_vs_generation.png")
        multi_line_plot(generations, {"Throughput": throughput, "PDR (x100)": [p * 100 for p in pdr]}, "Generation", "Value", "Throughput & PDR vs Generation", out_path=f"{out_dir}/figures/throughput_pdr.png")
        summary = {
            "fitness_convergence": conv,
            "latency_ci95": summarize(records, "latency"),
            "throughput_ci95": summarize(records, "throughput"),
            "pdr_ci95": summarize(records, "pdr"),
        }

    os.makedirs(f"{out_dir}/statistics", exist_ok=True)
    with open(f"{out_dir}/statistics/summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(f"Analysis complete. Figures -> {out_dir}/figures/, stats -> {out_dir}/statistics/summary.json")
    return summary


def load_campaign(path: str) -> List[Dict[str, Any]]:
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        data = [data]
    return data

def pool_pareto_front(runs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    pool: List[Dict[str, Any]] = []
    for run in runs:
        for ind in run.get("pareto_front", []):
            if "fitness" in ind and "str" in ind:
                pool.append(ind)
    return pool

def _legacy_run_evaluation_disabled(
    campaign_path: str, seeds_path: str = "results/test_seeds.json",
    out_dir: str = "results", scenarios: Optional[List[str]] = None,
    n_seeds: Optional[int] = None,
) -> Dict[str, Any]:
    """Disabled legacy path that pooled fronts and selected on training fitness."""
    raise RuntimeError(
        "legacy evaluation is disabled; use the validation-locked "
        "src.udc.run_evaluation pipeline"
    )
    if scenarios is None: scenarios = SCENARIOS
    print(f"Loading campaign from {campaign_path} ...")
    runs = load_campaign(campaign_path)
    print(f"  {len(runs)} run(s) loaded.")

    pool = pool_pareto_front(runs)
    if not pool:
        raise ValueError("No Pareto-front individuals found in campaign file.")
    print(f"  Pareto pool size: {len(pool)} individuals.")
    best = select_best_tree_from_pareto(pool)
    print(f"  Best tree selected: nodes={best['nodes']}, fitness={[round(f, 4) for f in best['fitness']]}")
    print(f"  Tree: {best['str']}")

    gp_controller = reconstruct_controller(best["str"])
    heuristic     = StaticPriorityHeuristic.from_config()
    runner        = EpisodeRunner()

    with open(seeds_path, "r", encoding="utf-8") as f:
        seeds: List[int] = json.load(f)
    if n_seeds is not None:
        seeds = seeds[:n_seeds]
        print(f"  Quick mode: using first {n_seeds} seeds.")
    print(f"  Evaluating on {len(seeds)} test seeds × {len(scenarios)} scenarios ...")

    gp_by_seed = {f"{s}|{o}": [] for s in scenarios for o in OBJECTIVES}
    h_by_seed  = {f"{s}|{o}": [] for s in scenarios for o in OBJECTIVES}

    for scenario in scenarios:
        for seed in seeds:
            _, gp_blocks = runner.run_episode(gp_controller, scenario, seed)
            _, h_blocks  = runner.run_episode(heuristic,      scenario, seed)
            for obj in OBJECTIVES:
                fn = _OBJ_FN[obj]
                gp_by_seed[f"{scenario}|{obj}"].append(fn(gp_blocks))
                h_by_seed[f"{scenario}|{obj}"].append(fn(h_blocks))
            print(f"    [{scenario} seed={seed}] GP w-PDR={_OBJ_FN['weighted_pdr'](gp_blocks):.3f}  H w-PDR={_OBJ_FN['weighted_pdr'](h_blocks):.3f}")

    out = {"seeds": seeds, "gp": gp_by_seed, "heuristic": h_by_seed}
    os.makedirs(f"{out_dir}/logs", exist_ok=True)
    out_path = f"{out_dir}/logs/per_seed_results.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(f"\nper_seed_results.json -> {out_path}")

    # Write per-run convergence logs for run_full_analysis
    for run in runs:
        history = run.get("history", [])
        if not history: continue
        records = []
        for h in history:
            representative = h.get("representative", {})
            rep_fitness = representative.get("fitness")
            records.append({
                "generation": h["generation"],
                "fitness": (
                    rep_fitness[0] if rep_fitness is not None
                    else h.get("best_weighted_pdr", h.get("fitness", 0.0))
                ),
                "latency": (
                    rep_fitness[1] if rep_fitness is not None
                    else h.get("best_latency_ms", h.get("latency", 0.0))
                ),
                "throughput": h.get("throughput", 0.0),
                "pdr": (
                    rep_fitness[2] if rep_fitness is not None
                    else h.get("best_critical_pdr", h.get("pdr", 0.0))
                ),
                "hypervolume": h.get("hypervolume"),
                "front_size": h.get("front_size"),
                "duplicate_pct": h.get("duplicate_pct"),
                "nodes": representative.get("nodes"),
                "height": representative.get("height"),
            })
        with open(f"{out_dir}/logs/gp_run_{run['run_index']}.json", "w", encoding="utf-8") as f:
            json.dump(records, f, indent=2)
    print(f"Convergence logs -> {out_dir}/logs/gp_run_*.json")
    return out


def run_evaluation(
    campaign_path: str,
    seeds_path: str = "results/test_seeds.json",
    out_dir: str = "results",
    scenarios: Optional[List[str]] = None,
    n_seeds: Optional[int] = None,
    validation_seeds: Optional[List[int]] = None,
    selected_policies_path: Optional[str] = None,
    config_path: str = "config/default.yaml",
) -> Dict[str, Any]:
    """Delegate evaluation to the validation-locked section 9.2 pipeline."""
    from .run_evaluation import run_evaluation as run_locked_evaluation

    return run_locked_evaluation(
        campaign_path=campaign_path,
        seeds_path=seeds_path,
        out_dir=out_dir,
        scenarios=scenarios,
        n_seeds=n_seeds,
        validation_seeds=validation_seeds,
        selected_policies_path=selected_policies_path,
        config_path=config_path,
    )


def run_gp_vs_heuristic(
    gp_by_seed: Dict[str, List[float]],
    heuristic_by_seed: Dict[str, List[float]],
    scenarios: List[str],
    objectives: List[str],
    out_dir: str = "results",
    alpha: float = 0.05,
    random_by_seed: Dict[str, List[float]] | None = None,
) -> Dict[str, Any]:
    """Mode: gp_vs_heuristic -> The real §9.3 statistical hypothesis test pipeline."""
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

    for o in objectives:
        data: Dict[str, List[float]] = {}
        for s in scenarios:
            data[f"{s}\n(GP)"] = gp_by_seed[f"{s}|{o}"]
            data[f"{s}\n(H)"] = heuristic_by_seed[f"{s}|{o}"]
            if random_by_seed is not None:
                data[f"{s}\n(Random)"] = random_by_seed[f"{s}|{o}"]
        box_plot(
            data,
            ylabel=o,
            title=f"{o}: GP vs Heuristic (paired, n=20)",
            out_path=f"{out_dir}/figures/box_{o}.png",
        )

    print(f"GP-vs-heuristic analysis complete. Stats -> {out_dir}/statistics/gp_vs_heuristic.json, Figures -> {out_dir}/figures/box_*.png")
    return per_cell


# ===========================================================================
# CLI ENTRY POINT
# ===========================================================================

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="UDC-GP Analysis Pipeline (Student C §9.2/§9.3)")
    parser.add_argument(
        "--mode", choices=["sample", "evaluate", "gp_vs_heuristic"], default="sample",
        help=(
            "sample: descriptive analysis on a single run. "
            "evaluate: run GP on all test scenarios and seeds. "
            "gp_vs_heuristic: run statistical pipeline on per-seed results."
        ),
    )
    parser.add_argument(
        "--campaign", default="results/logs/campaign_results.json",
        help="Path to campaign_results.json from evolve.py (for evaluate mode).",
    )
    parser.add_argument(
        "--input", default="results/logs/sample_experiment.json",
        help="Input file for 'sample' or 'gp_vs_heuristic' modes.",
    )
    parser.add_argument(
        "--seeds", default="results/test_seeds.json",
        help="Path to test_seeds.json (for evaluate mode).",
    )
    parser.add_argument(
        "--selections", default="results/logs/selected_policies.json",
        help="Frozen validation-selected policies (for production evaluate mode).",
    )
    parser.add_argument(
        "--out-dir", default="results",
        help="Output directory (default: results/).",
    )
    parser.add_argument(
        "--n-seeds", type=int, default=None,
        help="Use only first N test seeds (for evaluate mode smoke-tests).",
    )
    args = parser.parse_args()

    if args.mode == "sample":
        run_full_analysis(input_path=args.input, out_dir=args.out_dir)

    elif args.mode == "evaluate":
        res = run_evaluation(
            campaign_path=args.campaign, seeds_path=args.seeds,
            out_dir=args.out_dir, n_seeds=args.n_seeds,
            selected_policies_path=(
                args.selections if args.n_seeds is None else None
            ),
        )
        print(f"\nDone. {len(res['seeds'])} seeds evaluated.")
        print("Next: python -m src.udc.analysis --mode gp_vs_heuristic --input results/logs/per_seed_results.json")

    elif args.mode == "gp_vs_heuristic":
        with open(args.input, "r", encoding="utf-8") as f:
            data = json.load(f)
        scens = list(dict.fromkeys(k.split("|")[0] for k in data["gp"]))
        objs = ["weighted_pdr", "penalised_latency", "critical_pdr"]
        run_gp_vs_heuristic(
            gp_by_seed=data["gp"],
            heuristic_by_seed=data["heuristic"],
            scenarios=scens,
            objectives=objs,
            random_by_seed=data.get("random"),
            out_dir=args.out_dir,
        )
