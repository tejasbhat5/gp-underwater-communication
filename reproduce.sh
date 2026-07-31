#!/usr/bin/env bash
# reproduce.sh — End-to-end pipeline execution for UDC GP Controller

set -e

echo "=== 1. Running Unit Test Suite ==="
python -m pytest tests/

echo "=== 2. Generating Sample Data ==="
python -m src.udc.generate_sample_data

echo "=== 3. Running Sample Analysis ==="
python -m src.udc.analysis

echo "=== 4. Checking Calibration Gate G1 ==="
python -m tests.test_calibration

echo "=== End-to-end verification complete ==="
