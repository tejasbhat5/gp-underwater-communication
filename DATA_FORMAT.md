# DATA_FORMAT.md — Experiment Output Specification
**Owner:** Student C (consumer)
**Audience:** Student B (producer — `evolve.py`)

This document specifies the exact JSON schemas that `evolve.py` must write so
that Student C's analysis pipeline (`analysis.py`) can consume them without
manual editing.

---

## Overview

Student B must write **two files** after each evolution campaign:

| File | Purpose | Consumer |
|---|---|---|
| `results/logs/gp_run_{scenario}.json` | Per-generation convergence log | `run_full_analysis()` |
| `results/logs/per_seed_results.json` | Per-seed objective values (GP + Heuristic) | `run_gp_vs_heuristic()` |

---

## File 1 — Per-Generation Convergence Log

**Path:** `results/logs/gp_run_{scenario}.json`
(one file per scenario, e.g. `gp_run_normal.json`)

**Format:** JSON array, one object per generation.

```json
[
  {
    "generation": 0,
    "fitness": 0.612,
    "latency": 430.5,
    "throughput": 38.2,
    "pdr": 0.612
  },
  {
    "generation": 1,
    "fitness": 0.638,
    "latency": 415.0,
    "throughput": 41.0,
    "pdr": 0.638
  }
]
```

### Field definitions

| Field | Type | Description |
|---|---|---|
| `generation` | `int` | 0-indexed generation number |
| `fitness` | `float` | Best individual's `weighted_pdr` on training seeds this generation |
| `latency` | `float` | Best individual's `penalised_latency` (ms) on training seeds |
| `throughput` | `float` | Best individual's mean throughput (Mbps) on training seeds |
| `pdr` | `float` | Best individual's `critical_pdr` on training seeds |

> **Note:** `fitness`, `latency`, `throughput`, `pdr` all refer to the **best**
> non-dominated individual on the Pareto front at that generation, evaluated
> on the training seeds (`seeds 0..N_train-1` from the run config, NOT the
> locked test seeds 900–919).

---

## File 2 — Per-Seed Results

**Path:** `results/logs/per_seed_results.json`
(single file covering all 5 scenarios × 3 objectives × 20 test seeds)

**Format:**

```json
{
  "seeds": [900, 901, 902, 903, 904, 905, 906, 907, 908, 909,
            910, 911, 912, 913, 914, 915, 916, 917, 918, 919],
  "gp": {
    "normal|weighted_pdr":         [0.91, 0.89, 0.92, 0.88, 0.90, 0.91, 0.89, 0.93, 0.87, 0.92,
                                    0.90, 0.88, 0.91, 0.89, 0.92, 0.90, 0.91, 0.88, 0.93, 0.90],
    "normal|penalised_latency":    [118.2, 124.5, 110.0, 130.1, 121.0, 115.5, 127.3, 109.8, 133.2, 112.0,
                                    119.4, 126.0, 114.5, 123.1, 111.8, 120.0, 116.3, 128.5, 108.9, 122.4],
    "normal|critical_pdr":         [0.95, 0.93, 0.96, 0.92, 0.94, 0.95, 0.93, 0.97, 0.91, 0.95,
                                    0.94, 0.92, 0.95, 0.93, 0.96, 0.94, 0.95, 0.92, 0.97, 0.94],
    "cable_severed|weighted_pdr":  [...20 values...],
    "cable_severed|penalised_latency": [...20 values...],
    "cable_severed|critical_pdr":  [...20 values...],
    "acoustic_degraded|weighted_pdr":  [...20 values...],
    "acoustic_degraded|penalised_latency": [...20 values...],
    "acoustic_degraded|critical_pdr":  [...20 values...],
    "acoustic_jamming|weighted_pdr":   [...20 values...],
    "acoustic_jamming|penalised_latency": [...20 values...],
    "acoustic_jamming|critical_pdr":   [...20 values...],
    "compound_failure|weighted_pdr":   [...20 values...],
    "compound_failure|penalised_latency": [...20 values...],
    "compound_failure|critical_pdr":   [...20 values...]
  },
  "heuristic": {
    "normal|weighted_pdr":         [...20 values, same seed order...],
    "normal|penalised_latency":    [...20 values...],
    "normal|critical_pdr":         [...20 values...],
    "cable_severed|weighted_pdr":  [...20 values...],
    ... (same 15 keys as "gp" above)
  }
}
```

### Key format

All 15 keys follow the pattern `"{scenario}|{objective}"`:

**Scenarios (5):**
- `normal`
- `cable_severed`
- `acoustic_degraded`
- `acoustic_jamming`
- `compound_failure`

**Objectives (3):**
- `weighted_pdr` — float in [0, 1]
- `penalised_latency` — float in ms (lower = better)
- `critical_pdr` — float in [0, 1]

### Seed order

The 20 values in every list correspond **exactly** to the seeds in
`results/test_seeds.json` = `[900, 901, ..., 919]`, in that order.

```
index 0  → seed 900
index 1  → seed 901
...
index 19 → seed 919
```

⚠️ **Critical:** The lists for `"gp"` and `"heuristic"` must use **identical
seed order**. `run_gp_vs_heuristic()` treats `gp[key][i]` and
`heuristic[key][i]` as a paired observation from the same seed.
Mismatching seeds invalidates the Wilcoxon test.

---

## How Student B should produce this

```python
# In evolve.py — after the full evolution campaign completes:
import json, os
from src.udc.episode import EpisodeRunner
from src.udc.baselines import StaticPriorityHeuristic
from src.udc.metrics import weighted_pdr, penalised_latency, critical_pdr

SCENARIOS  = ["normal", "cable_severed", "acoustic_degraded",
               "acoustic_jamming", "compound_failure"]
OBJECTIVES = ["weighted_pdr", "penalised_latency", "critical_pdr"]
OBJ_FN     = {
    "weighted_pdr":      weighted_pdr,
    "penalised_latency": penalised_latency,
    "critical_pdr":      critical_pdr,
}

seeds = json.load(open("results/test_seeds.json"))

runner    = EpisodeRunner()
heuristic = StaticPriorityHeuristic()
best_gp   = <your best GPController from select_best_tree_from_pareto()>

gp_results  = {}
h_results   = {}

for scenario in SCENARIOS:
    for obj in OBJECTIVES:
        key = f"{scenario}|{obj}"
        gp_vals, h_vals = [], []
        for seed in seeds:
            # GP
            res_gp, blocks_gp = runner.run_episode(best_gp, scenario, seed)
            gp_vals.append(OBJ_FN[obj](blocks_gp))
            # Heuristic
            res_h, blocks_h = runner.run_episode(heuristic, scenario, seed)
            h_vals.append(OBJ_FN[obj](blocks_h))
        gp_results[key] = gp_vals
        h_results[key]  = h_vals

os.makedirs("results/logs", exist_ok=True)
with open("results/logs/per_seed_results.json", "w") as f:
    json.dump({"seeds": seeds, "gp": gp_results, "heuristic": h_results},
              f, indent=2)
```

> After writing this file, Student C runs:
> `python -m src.udc.analysis --mode gp_vs_heuristic`

---

## Validation

Student C's `tests/test_analysis.py` validates that files matching this
schema are consumed correctly. Run before handing over data:

```bash
python -m pytest tests/test_analysis.py -v
```
