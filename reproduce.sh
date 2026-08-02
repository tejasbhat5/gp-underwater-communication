#!/usr/bin/env bash
# reproduce.sh — End-to-end pipeline for UDC GP Controller
#
# Student ownership:
#   Steps 1-4  : Student C (metrics, calibration, sample analysis)
#   Step 5     : Student B (GP evolution) — auto-demo if missing
#   Step 6     : Student C (evaluation bridge)
#   Step 7     : Student C (§9.3 statistical analysis)

set -e

echo "=== 1. Running Unit Test Suite ==="
python -m pytest tests/ -m "not slow"

echo ""
echo "=== 2. Generating Sample Data ==="
python -m src.udc.generate_sample_data

echo ""
echo "=== 3. Running Sample Analysis (convergence + descriptive figures) ==="
python -m src.udc.analysis --mode sample

echo ""
echo "=== 4. Checking Calibration Gate G1 ==="
python -m pytest tests/test_calibration.py -v

echo ""
echo "=== 5. GP Evolution Campaign (Student B) ==="
CAMPAIGN_FILE="results/logs/campaign_results.json"
if [ -f "$CAMPAIGN_FILE" ]; then
    echo "  Found $CAMPAIGN_FILE (real GP campaign) — using it."
else
    echo "  REAL campaign not found. Using DEMO campaign from generate_sample_data."
    echo "  (Student B must run evolve.py for production results.)"
    python -m src.udc.generate_sample_data
    echo "  Demo campaign written -> $CAMPAIGN_FILE"
fi

echo ""
echo "=== 6. Evaluation Bridge — best tree x test scenarios/seeds (§9.2) ==="
if [ -f "$CAMPAIGN_FILE" ]; then
    # Use --n-seeds 5 for the demo/CI run. Remove flag for full 20-seed production run.
    NSEED_ARG=""
    if [ "${QUICK:-0}" = "1" ]; then
        NSEED_ARG="--n-seeds 5"
        echo "  QUICK=1: using 5 seeds per scenario (set QUICK=0 for full 20-seed run)"
    fi
    python -m src.udc.run_evaluation \
        --campaign "$CAMPAIGN_FILE" \
        --seeds    results/test_seeds.json \
        --out-dir  results \
        $NSEED_ARG
else
    echo "  SKIP: No campaign file available."
fi

echo ""
echo "=== 7. GP vs Heuristic Statistical Analysis (§9.3) ==="
RESULTS_FILE="results/logs/per_seed_results.json"
if [ -f "$RESULTS_FILE" ]; then
    python -m src.udc.analysis --mode gp_vs_heuristic --input "$RESULTS_FILE"
else
    echo "  SKIP: per_seed_results.json not found. Complete step 6 first."
fi

echo ""
echo "=== End-to-end pipeline complete ==="
echo "  Figures : results/figures/"
echo "  Stats   : results/statistics/"
