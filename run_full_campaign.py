import json
import os
import time
from src.udc.evolve import run_campaign
from src.udc.run_evaluation import run_evaluation

def main():
    print("Starting full GP campaign (20 runs, 48 pop, 40 generations)...")
    start_time = time.time()
    
    # 1. Run the massive evolution campaign
    campaign_results = run_campaign(
        n_runs=20,
        pop_size=48,
        generations=40,
        max_workers=4  # Reduced from 20 to prevent OpenBLAS OOM
    )
    
    os.makedirs("results/logs", exist_ok=True)
    campaign_path = "results/logs/campaign_results.json"
    
    with open(campaign_path, "w", encoding="utf-8") as f:
        json.dump(campaign_results, f, indent=2)
        
    print(f"Evolution complete in {time.time() - start_time:.1f}s. Saved to {campaign_path}")
    
    # 2. Run the evaluation pipeline (extracts best tree and evaluates on test seeds)
    print("Evaluating best trees on held-out test seeds...")
    run_evaluation(
        campaign_path=campaign_path,
        seeds_path="results/test_seeds.json",
        out_dir="results",
        n_seeds=None # Use all 20 test seeds
    )
    
    print("Pipeline finished successfully! You can now run `python -m src.udc.analysis --mode gp_vs_heuristic`")

if __name__ == "__main__":
    main()
