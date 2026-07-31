#!/usr/bin/env bash
# reproduce.sh — End-to-end pipeline execution for UDC GP Controller

set -e

echo "=== 1. Running Unit Test Suite ==="
python -m pytest tests/ -m "not slow"

echo "=== 2. Generating Sample Data ==="
python -m src.udc.generate_sample_data

echo "=== 3. Running Sample Analysis ==="
python -m src.udc.analysis --mode sample

echo "=== 4. Checking Calibration Gate G1 ==="
python -m tests.test_calibration

echo "=== 5. GP vs Heuristic Statistical Analysis (§9.3) ==="
RESULTS_FILE="results/logs/per_seed_results.json"
if [ -f "$RESULTS_FILE" ]; then
    echo "Found $RESULTS_FILE — running full §9.3 pipeline..."
    python -m src.udc.analysis --mode gp_vs_heuristic --input "$RESULTS_FILE"
else
    echo "SKIP: $RESULTS_FILE not found."
    echo "      Run evolve.py and log per-seed results first (see DATA_FORMAT.md)."
    echo "      Student B must produce this file before step 5 can run."
fi

echo "=== End-to-end verification complete ==="
