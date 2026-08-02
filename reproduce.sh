#!/usr/bin/env bash
# reproduce.sh — End-to-end pipeline execution for UDC GP Controller
#
# Steps owned by each student:
#   1. Unit tests             (Student C)
#   2. Sample data            (Student C)
#   3. Sample analysis        (Student C)
#   4. Gate G1 calibration    (Student C)
#   5. GP evolution campaign  (Student B — produces campaign_results.json)
#   6. Evaluation bridge      (Student C — produces per_seed_results.json)
#   7. GP vs Heuristic stats  (Student C — §9.3 final analysis)

set -e

echo "=== 1. Running Unit Test Suite ==="
python -m pytest tests/ -m "not slow"

echo "=== 2. Generating Sample Data ==="
python -m src.udc.generate_sample_data

echo "=== 3. Running Sample Analysis ==="
python -m src.udc.analysis --mode sample

echo "=== 4. Checking Calibration Gate G1 ==="
python -m tests.test_calibration

echo "=== 5. GP Evolution Campaign (Student B) ==="
CAMPAIGN_FILE="results/logs/campaign_results.json"
if [ -f "$CAMPAIGN_FILE" ]; then
    echo "Found $CAMPAIGN_FILE — skipping evolution (already complete)."
else
    echo "SKIP: $CAMPAIGN_FILE not found."
    echo "      Student B must run evolve.py to produce this file."
    echo "      Example: python -m src.udc.evolve"
fi

echo "=== 6. Evaluation Bridge — best tree x all test scenarios/seeds ==="
if [ -f "$CAMPAIGN_FILE" ]; then
    echo "Running Student C evaluation bridge (§9.2 tree selection + §9.3 data collection)..."
    python -m src.udc.run_evaluation \
        --campaign "$CAMPAIGN_FILE" \
        --seeds    results/test_seeds.json \
        --out-dir  results
else
    echo "SKIP: No campaign file. Complete step 5 first."
fi

echo "=== 7. GP vs Heuristic Statistical Analysis (§9.3) ==="
RESULTS_FILE="results/logs/per_seed_results.json"
if [ -f "$RESULTS_FILE" ]; then
    echo "Found $RESULTS_FILE — running full §9.3 pipeline..."
    python -m src.udc.analysis --mode gp_vs_heuristic --input "$RESULTS_FILE"
else
    echo "SKIP: $RESULTS_FILE not found. Complete steps 5 and 6 first."
fi

echo "=== End-to-end verification complete ==="
