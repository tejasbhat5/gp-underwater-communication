import json
import statistics
import sys
import random

from src.udc.baselines import StaticPriorityHeuristic, RandomBaseline
from src.udc.episode import EpisodeRunner

def main():
    with open("results/test_seeds.json") as f:
        seeds = json.load(f)
    
    runner = EpisodeRunner()
    
    heuristic_normal_pdr = []
    heuristic_cable_pdr = []
    random_normal_pdr = []
    random_cable_pdr = []
    
    print("Testing on 20 seeds...")
    for s in seeds:
        # Heuristic
        hn_res, _ = runner.run_episode(StaticPriorityHeuristic(), "normal", s)
        hc_res, _ = runner.run_episode(StaticPriorityHeuristic(), "cable_severed", s)
        heuristic_normal_pdr.append(hn_res.weighted_pdr)
        heuristic_cable_pdr.append(hc_res.weighted_pdr)
        
        # Random
        rn_res, _ = runner.run_episode(RandomBaseline(s), "normal", s)
        rc_res, _ = runner.run_episode(RandomBaseline(s), "cable_severed", s)
        random_normal_pdr.append(rn_res.weighted_pdr)
        random_cable_pdr.append(rc_res.weighted_pdr)
        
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
        
    print("Running 100 random episodes for accounting identity...")
    try:
        for i in range(100):
            runner.run_episode(RandomBaseline(i), random.choice(["normal", "cable_severed"]), i)
    except AssertionError as e:
        print(f"FAIL: Accounting identity failed: {e}")
        gate_passed = False
        
    if gate_passed:
        print("GATE PASSED")
    else:
        print("GATE FAILED")

if __name__ == "__main__":
    main()
