import json
import statistics
import sys
import random
from concurrent.futures import ProcessPoolExecutor

from src.udc.baselines import StaticPriorityHeuristic, RandomBaseline
from src.udc.episode import EpisodeRunner

def _eval_heuristic_normal(seed):
    runner = EpisodeRunner()
    res, _ = runner.run_episode(StaticPriorityHeuristic(), "normal", seed)
    return res.weighted_pdr

def _eval_heuristic_cable(seed):
    runner = EpisodeRunner()
    res, _ = runner.run_episode(StaticPriorityHeuristic(), "cable_severed", seed)
    return res.weighted_pdr

def _eval_random_normal(seed):
    runner = EpisodeRunner()
    res, _ = runner.run_episode(RandomBaseline(seed), "normal", seed)
    return res.weighted_pdr

def _eval_random_cable(seed):
    runner = EpisodeRunner()
    res, _ = runner.run_episode(RandomBaseline(seed), "cable_severed", seed)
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
    with ProcessPoolExecutor() as executor:
        heuristic_normal_pdr = list(executor.map(_eval_heuristic_normal, seeds))
        heuristic_cable_pdr = list(executor.map(_eval_heuristic_cable, seeds))
        random_normal_pdr = list(executor.map(_eval_random_normal, seeds))
        random_cable_pdr = list(executor.map(_eval_random_cable, seeds))
        
        hn_mean = statistics.mean(heuristic_normal_pdr)
        hc_mean = statistics.mean(heuristic_cable_pdr)
        rn_mean = statistics.mean(random_normal_pdr)
        rc_mean = statistics.mean(random_cable_pdr)
        
        print(f"Heuristic Normal PDR: {hn_mean:.3f}")
        print(f"Heuristic Cable Severed PDR: {hc_mean:.3f}")
        print(f"Random Normal PDR: {rn_mean:.3f}")
        print(f"Random Cable Severed PDR: {rc_mean:.3f}")
        
        gate_passed = True
        if not (0.85 <= hn_mean <= 0.98):
            print("FAIL: Heuristic Normal PDR out of [0.85, 0.98]")
            gate_passed = False
        if not (0.25 <= hc_mean <= 0.60):
            print("FAIL: Heuristic Cable Severed PDR out of [0.25, 0.60]")
            gate_passed = False
        if rn_mean >= hn_mean or rc_mean >= hc_mean:
            print("FAIL: Random baseline not strictly worse than Heuristic")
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
