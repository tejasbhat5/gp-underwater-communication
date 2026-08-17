import json
import statistics
import sys
import random
from concurrent.futures import ProcessPoolExecutor

from src.udc.baselines import StaticPriorityHeuristic, RandomBaseline
from src.udc.episode import EpisodeRunner
from src.udc.metrics import cliffs_delta_bootstrap_ci, holm_bonferroni, paired_wilcoxon

SCENARIOS = [
    "normal",
    "cable_severed",
    "acoustic_degraded",
    "acoustic_jamming",
    "compound_failure"
]

def _eval_heuristic(args):
    seed, scenario = args
    runner = EpisodeRunner()
    res, _ = runner.run_episode(StaticPriorityHeuristic.from_config(runner.config_path), scenario, seed)
    return res.weighted_pdr, res.unweighted_pdr

def _eval_random(args):
    seed, scenario = args
    runner = EpisodeRunner()
    res, _ = runner.run_episode(RandomBaseline(seed), scenario, seed)
    return res.weighted_pdr

def _eval_stress(args):
    seed, scenario = args
    runner = EpisodeRunner()
    runner.run_episode(RandomBaseline(seed), scenario, seed)
    return True

def main():
    with open("results/test_seeds.json") as f:
        seeds = json.load(f)
    
    print("Testing on 20 seeds (parallel)...")
    
    h_args = [(seed, scenario) for scenario in SCENARIOS for seed in seeds]
    r_args = [(seed, scenario) for scenario in SCENARIOS for seed in seeds]
    
    with ProcessPoolExecutor() as executor:
        h_results = list(executor.map(_eval_heuristic, h_args))
        r_results = list(executor.map(_eval_random, r_args))
        
        gate_passed = True
        
        # Organize results
        h_w_pdr = {s: [] for s in SCENARIOS}
        h_uw_pdr = {s: [] for s in SCENARIOS}
        r_w_pdr = {s: [] for s in SCENARIOS}
        
        for i, (seed, scenario) in enumerate(h_args):
            w, uw = h_results[i]
            h_w_pdr[scenario].append(w)
            h_uw_pdr[scenario].append(uw)
            r_w_pdr[scenario].append(r_results[i])
            
        hn_mean = statistics.mean(h_w_pdr["normal"])
        hc_uw_mean = statistics.mean(h_uw_pdr["cable_severed"])
        hc_w_mean = statistics.mean(h_w_pdr["cable_severed"])
        rn_mean = statistics.mean(r_w_pdr["normal"])
        rc_mean = statistics.mean(r_w_pdr["cable_severed"])
        
        print(f"Heuristic Normal PDR: {hn_mean:.3f}")
        print(f"Heuristic Cable Severed Unweighted PDR: {hc_uw_mean:.3f}")
        print(f"Diagnostic: Heuristic Cable Severed Weighted PDR floor: {hc_w_mean:.3f}")
        print(f"Random Normal PDR: {rn_mean:.3f}")
        print(f"Random Cable Severed PDR: {rc_mean:.3f}")
        
        if not (0.85 <= hn_mean <= 0.98):
            print("FAIL: Heuristic Normal PDR out of [0.85, 0.98]")
            gate_passed = False
        if not (0.25 <= hc_uw_mean <= 0.60):
            print("FAIL: Heuristic Cable Severed Unweighted PDR out of [0.25, 0.60]")
            gate_passed = False
            
        p_values = []
        for scenario in SCENARIOS:
            h_vals = h_w_pdr[scenario]
            r_vals = r_w_pdr[scenario]
            
            h_mean = statistics.mean(h_vals)
            r_mean = statistics.mean(r_vals)
            if (h_mean - r_mean) < 0.15:
                print(f"FAIL: Random baseline gap < 0.15 on {scenario}")
                gate_passed = False
            
            delta = cliffs_delta_bootstrap_ci(h_vals, r_vals)["point"]
            if delta < 0.474:
                print(f"FAIL: Random baseline Cliff's delta < 0.474 on {scenario}")
                gate_passed = False
                
            test_result = paired_wilcoxon(h_vals, r_vals)
            p_values.append(test_result["p_value"])
            
        holm_results = holm_bonferroni(p_values, alpha=0.05)
        for scenario, holm_res in zip(SCENARIOS, holm_results):
            if not holm_res["reject"]:
                print(f"FAIL: Random baseline not strictly worse than Heuristic on {scenario} (Holm-Bonferroni reject=False)")
                gate_passed = False
            
        print("Running 100 random episodes for accounting identity (parallel)...")
        stress_args = [(i, random.choice(["normal", "cable_severed"])) for i in range(100)]
        try:
            list(executor.map(_eval_stress, stress_args))
        except AssertionError as e:
            print(f"FAIL: Accounting identity failed: {e}")
            gate_passed = False
            
        if gate_passed:
            print("GATE PASSED")
        else:
            print("GATE FAILED")

if __name__ == "__main__":
    main()
