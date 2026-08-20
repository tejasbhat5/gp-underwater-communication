import json
import os
import time
from src.udc.evolve import build_convergence_report, run_campaign
from src.udc.run_evaluation import run_validation_selection

def main():
    print("Starting full GP campaign (20 runs, 48 pop, 40 generations)...")
    start_time = time.time()
    
    # 1. Run the massive evolution campaign
    campaign_results = run_campaign(
        n_runs=20,
        pop_size=48,
        generations=40,
        max_workers=2,  # Conservative for the available 8 GB RAM.
        checkpoint_path="results/logs/campaign_checkpoint.json",
    )
    
    os.makedirs("results/logs", exist_ok=True)
    campaign_path = "results/logs/campaign_results.json"
    
    with open(campaign_path, "w", encoding="utf-8") as f:
        json.dump(campaign_results, f, indent=2)

    convergence_path = "results/logs/g3_convergence_report.json"
    with open(convergence_path, "w", encoding="utf-8") as f:
        json.dump(build_convergence_report(campaign_results), f, indent=2)
        
    print(f"Evolution complete in {time.time() - start_time:.1f}s. Saved to {campaign_path}")
    print(f"G3 convergence diagnostics saved to {convergence_path}")
    
    # 2. Freeze one policy per run using validation seeds only.  This phase
    # deliberately does not read results/test_seeds.json; final evaluation
    # remains blocked until the supervisor authorises opening that file.
    print("Selecting one policy per run on validation seeds 820-839...")
    selection = run_validation_selection(
        campaign_path=campaign_path,
        validation_seeds_path="results/validation_seeds.json",
        out_path="results/logs/selected_policies.json",
    )
    print(
        f"Validation selection complete: "
        f"{selection['selected_policy_count']} policies frozen."
    )
    print("Test seeds 900-919 remain sealed; final evaluation was not run.")

if __name__ == "__main__":
    main()
