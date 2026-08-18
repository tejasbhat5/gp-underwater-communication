# UDC-GP: Genetic Programming for Underwater Data Centre Communication

A research project that evolves **interpretable Genetic Programming (GP) policies** for communication scheduling in underwater data centres. The simulated network consists of three heterogeneous communication links — **Fiber**, **Optical Wireless**, and **Acoustic** — operating under varying degradation and failure conditions.

Instead of learning black-box policies, the system evolves compact symbolic decision trees that determine:

- Which communication link should carry each data block.
- The transmission priority of queued blocks.
- Whether a block should be transmitted immediately or deferred (HOLD).

---

## Table of Contents

1. [Project Overview](#project-overview)
2. [The Three Links](#the-three-links)
3. [Traffic Model](#traffic-model)
4. [Scenarios](#scenarios)
5. [Optimisation Objectives](#optimisation-objectives)
6. [Architecture](#architecture)
7. [Configuration](#configuration)
8. [Seed Discipline](#seed-discipline)
9. [G1 Calibration Gate](#g1-calibration-gate)
10. [Getting Started](#getting-started)
11. [Testing](#testing)
12. [Student Ownership](#student-ownership)
13. [License](#license)

---

## Project Overview

Underwater data centres face a fundamental communication challenge: acoustic links are ~4000× slower than fibre, and optical wireless links have limited range. A controller must decide, for every data block, which link to use and in what order to serve queued blocks — while respecting per-block deadlines (TTL) and heterogeneous block sizes that span 2 KB (EMERGENCY) to 20 MB (STORAGE).

This project uses **Strongly Typed Genetic Programming (STGP)** with NSGA-II multi-objective evolution to discover interpretable routing policies that outperform a static priority heuristic.

---

## The Three Links

| Link | Bandwidth | Distance | Propagation Speed | Modem Latency | Loss | SNR |
|---|---|---|---|---|---|---|
| **Fiber** | 200 Mbps | 20 km | 2.0×10⁸ m/s | 1.0 ms | 0.1% | 40 dB |
| **Optical** | 100 Mbps | 50 m | 2.25×10⁸ m/s | 5.0 ms | 2% | 25 dB |
| **Acoustic** | 50 kbps | 300 m | 1500 m/s | 50 ms | 8% | 15 dB |

> **Note:** The fibre bandwidth is the modelled **per-rack share** of the shore uplink, not the physical fibre capacity. Modelling the full 1000 Mbps would make fibre effectively infinite against any tractable offered load.

Each link degrades according to the §5 degradation model:

```
rate_eff = max(0, rate_base*(1 - D*S_rate) + N(0, sigma_rate * rate_base))
lat_eff  = max(0, lat_base *(1 + D*S_lat)   + N(0, sigma_latency * lat_base))
loss_eff = clip(0,1, loss_base + D*S_loss*(1 - loss_base) + N(0, sigma_loss))
snr_eff  = max(0, snr_base  * (1 - D*S_snr)   + N(0, sigma_snr))
```

where `D ∈ [0,1]` is the global degradation knob and `S_x` is the per-link sensitivity.

---

## Traffic Model

Traffic is generated as **data blocks** (not fixed-size packets) with **Poisson arrivals** (§2.2):

| Parameter | Value |
|---|---|
| Arrival rate | **25 blocks/s** (calibrated, see [G1 Calibration Gate](#g1-calibration-gate)) |
| Block sizes | Lognormal around per-type mean (std = 20% of mean) |
| TTL | Truncated normal: mean 30 s, std 10 s, min 5 s |

### Traffic Mix

| Block Type | Mix | Size | Priority |
|---|---|---|---|
| SENSOR | 60% | 50 KB | LOW |
| CONTROL | 15% | 10 KB | HIGH |
| TELEMETRY | 15% | 500 KB | MEDIUM |
| STORAGE | 5% | 20 MB | MEDIUM |
| EMERGENCY | 5% | 2 KB | CRITICAL |

---

## Scenarios

Five scenarios are defined (§8). Three are used for GP training; two are held out to test generalisation.

### Training Scenarios

| Scenario | D | Fiber | Description |
|---|---|---|---|
| `normal` | 0.0 | Available | Baseline; no degradation. |
| `cable_severed` | 0.3 | **Severed** | Fibre cut at t=0; only optical + acoustic remain. |
| `acoustic_degraded` | 0.6 | Available | High global degradation + acoustic SNR reduced to 30%. |

### Held-Out Scenarios

| Scenario | D | Fiber | Description |
|---|---|---|---|
| `acoustic_jamming` | 0.2 | Available | Acoustic jamming at 40 dB. |
| `compound_failure` | 0.4 | **Severed** | Fibre cut + acoustic degraded to 50% SNR. |

---

## Optimisation Objectives

The GP controller is evolved to optimise three objectives (§6.2):

1. **Weighted PDR** (maximise) — delivery ratio weighted by priority class (CRITICAL=8, HIGH=4, MEDIUM=2, LOW=1).
2. **Penalised Mean Latency** (minimise) — mean end-to-end latency; undelivered blocks contribute their full TTL.
3. **CRITICAL-class PDR** (maximise) — delivery ratio restricted to EMERGENCY (CRITICAL) blocks.

Jain's fairness index is retained **diagnostic only** — it is never an optimisation objective.

---

## Architecture

```
src/udc/
├── contract.py        # Frozen interface: Block, LinkState, Priority, Controller, HOLD
├── channel.py         # ChannelManager: §5 degradation, §8 failure effects, queues
├── traffic.py         # TrafficGenerator: Poisson arrivals, lognormal sizes, TTL
├── scenarios.py       # ScenarioRegistry: loads §8 scenarios from YAML
├── network.py         # Network: discrete-time simulation loop, byte-budget service
├── episode.py         # EpisodeRunner: one seeded episode → EpisodeResult
├── baselines.py       # StaticPriorityHeuristic (§7.1) + RandomBaseline (§7.2)
├── metrics.py         # §6.2 objectives, §4.3 accounting, §9.3 statistics
├── gp.py              # STGP primitive set, interpreter, GPController, DEAP toolbox
├── evolve.py          # NSGA-II evolution loop, training-seed allocation
├── run_evaluation.py  # Validation selection + paired test evaluation
└── analysis.py        # Statistical analysis, figures, JSON export
```

### Simulation Flow (§10.2)

```
Load configuration (config/default.yaml)
        │
        ▼
Create links (ChannelManager) + traffic (TrafficGenerator) + scenario (ScenarioRegistry)
        │
        ▼
Advance simulation time (1 ms timestep)
        │
        ├── Generate blocks (Poisson arrivals)
        ├── Update channel states (degradation + noise + failures)
        ├── Pass (Block, LinkState) to Controller.decide()
        ├── Enqueue accepted blocks; handle HOLD
        ├── Service queues (byte-budget serialisation)
        └── Return per-step SimulationState
```

---

## Configuration

All simulator configuration lives in **`config/default.yaml`** — the single source of truth.

### Current Frozen Values

| Parameter | Value | Notes |
|---|---|---|
| `traffic.arrival_rate_per_s` | **25** | Calibrated on seeds 800–819 (see below). |
| `links.*.queue_capacity_bytes` | **64 MB** | Raised from 10 MB so a single 20 MB STORAGE block does not auto-trigger congestion. |
| `simulation.timestep_s` | 0.001 s | 1 ms byte-budget service loop. |
| `simulation.episode_duration_s` | 60 s | ~1500 blocks/episode at 25 blocks/s. |

---

## Seed Discipline

Strict seed separation is enforced across the experimental pipeline:

| Pool | Seeds | Purpose |
|---|---|---|
| **Training** | 1–500 | GP evolution fitness (run-specific disjoint triples). |
| **Validation** | 501–600 | Select one policy per run (ideal-point rule). |
| **Calibration** | **800–819** | G1 arrival-rate calibration only. |
| **Final Test** | 900–919 | **SEALED** — paired GP-vs-heuristic final comparison. Never used for calibration. |

> ⚠️ **Seeds 900–919 are sealed test seeds.** They must never be accessed, executed, inspected, or used for calibration or tuning.

---

## G1 Calibration Gate

### Corrected Requirement

The original G1 requirement incorrectly required severed Weighted PDR to be in [0.25, 0.60]. This was a **specification flaw**: STORAGE blocks are ~90% of network bytes but contribute only ~5% of Weighted PDR, so severed Weighted PDR stays ~0.80+ even when the cable is severed.

The **corrected** G1 requirement is:

| Scenario | Pass/Fail Metric | Range |
|---|---|---|
| **Normal** | Weighted PDR | **[0.85, 0.98]** |
| **Cable Severed** | Byte-throughput ratio **OR** unweighted PDR | [0.25, 0.60] |
| **Cable Severed** | Weighted PDR | **Diagnostic only** |

### Calibration Result

Starting from the methodology's 20 blocks/s, we searched upward using **only calibration seeds 800–819**:

| Rate (blocks/s) | Normal Weighted PDR |
|---|---|
| 20 | 0.9880 (above 0.98) |
| 21 | 0.9878 |
| 22 | 0.9853 |
| 23 | 0.9809 |
| 24 | 0.9836 |
| **25** | **0.9757** ✅ |

The **smallest valid arrival rate is 25 blocks/s**, now frozen in `config/default.yaml`.

### Why the Queue Capacity Was Raised

A STORAGE block is ~20 MB. The previous 10 MB queue capacity meant a single STORAGE block automatically triggered congestion/overflow. The capacity was raised to **64 MB** so several STORAGE blocks can queue without auto-congestion while still bounding queue growth.

---

## Getting Started

### Prerequisites

- Python 3.10+
- `numpy`, `pyyaml`, `deap`, `scipy`, `pytest`

### Installation

```bash
# Create and activate a virtual environment
python -m venv .venv
.venv\Scripts\activate        # Windows
source .venv/bin/activate     # Linux/macOS

# Install dependencies
pip install numpy pyyaml deap scipy pytest
```

### Running the Simulation

```python
from src.udc.network import Network
from src.udc.baselines import StaticPriorityHeuristic
from src.udc.episode import EpisodeRunner

runner = EpisodeRunner()
heuristic = StaticPriorityHeuristic.from_config("config/default.yaml")
result, blocks = runner.run_episode(heuristic, "normal", seed=800)

print(f"Weighted PDR: {result.weighted_pdr:.4f}")
print(f"Unweighted PDR: {result.unweighted_pdr:.4f}")
```

### Running the G1 Calibration Sweep

```bash
# Uses ONLY seeds 800-819. Never touches 900-919.
$env:PYTHONPATH="."; .venv\Scripts\python.exe tmp\calibrate_arrival_rate.py
```

---

## Testing

```bash
# Run the full test suite (excluding slow gates)
python -m pytest tests/ -m "not slow"

# Run the G1 calibration gate (slow, 20 seeds)
python -m pytest tests/test_calibration.py -v

# Run the full pipeline
./reproduce.sh
```

---

## Student Ownership

| Area | Owner | Files |
|---|---|---|
| **Simulation & Physics** | Student A | `channel.py`, `traffic.py`, `network.py`, `scenarios.py`, `config/default.yaml` |
| **GP Engine & Evolution** | Student B | `gp.py`, `evolve.py` |
| **Metrics, Statistics & Evaluation** | Student C | `metrics.py`, `analysis.py`, `run_evaluation.py`, `baselines.py` |

---

## License

This repository was developed as part of an academic research project on interpretable Genetic Programming for underwater data centre communication systems.