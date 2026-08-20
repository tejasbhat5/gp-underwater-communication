# UDC-GP Student-wise Progress and Verification Report

**Project:** Genetic Programming for Underwater Data Centre Communication  
**Students:** Tejas Bhat, Sumedha, Stavina Nicole Dsouza  
**Report date:** 7 August 2026  
**Repository revision reviewed:** `63bcee0` - `Apply simulation methodology defect fixes`  
**Status:** Core implementation verified; corrected full experimental campaign still pending

## 1. Purpose and evidence

This report compares each student's assigned responsibilities with the current repository implementation and its verifiable outputs. It is based on:

- the corrected methodology in `docs/Methodology.pdf`;
- the supplied individual-work and supervisor-assignment text;
- the current source code, tests, Git history, and saved artifacts;
- a fresh complete test run on 7 August 2026.

The report distinguishes implementation completion from experimental completion. Passing unit and integration tests establishes software behavior, but it does not replace the required corrected 20-run GP campaign.

## 2. Executive progress summary

| Area | Owner | Current status | Evidence | Main remaining work |
|---|---|---|---|---|
| Simulator and physics | Stavina | Core implementation complete and tested | `channel.py`, `traffic.py`, `scenarios.py`, `network.py`; simulator and accounting tests | Run the exact full G1 calibration gate; obtain approval for diagnostic definitions |
| GP engine and evolution | Tejas | Core GP engine complete and tested | `gp.py`, `evolve.py`; 64 GP unit tests plus interpreter/integration tests | Approve DCD/parsimony composition and generation representative rule; rerun 20 evolutions |
| Metrics, statistics, baselines, reporting | Sumedha | Core metrics/statistics pipeline implemented | `metrics.py`, `baselines.py`, `analysis.py`, `run_evaluation.py`; analysis and evaluation tests | Download six reference PDFs; rerun corrected evaluation; regenerate final figures/report |
| Shared contract | Team | Committed and frozen | `src/udc/contract.py`; contract tests | Send the committed file/hash to the supervisor if not already done |
| Configuration | Team/Stavina | Committed and locked at 125 arrivals/s | Commit `3144a56`; `config/default.yaml` | Provide the complete G1 calibration log supporting 125 arrivals/s |
| Corrected experiment | Team | Not completed | Old outputs preserved with `invalid_pre_fix` names | Complete approvals, rerun 20 runs, evaluate 20 paired seeds, regenerate statistics |

## 3. Shared Day 1-2 requirements

### 3.1 Expected

- Understand service time: `size_bytes * 8 / rate_bps`.
- Read and question the corrected methodology.
- Install Python, DEAP, NumPy, SciPy, Matplotlib, PyYAML, and pytest.
- Establish the repository structure and Git workflow.
- Finalize and freeze `contract.py`.
- Complete and commit `config/default.yaml`.
- Download every cited paper into `refs/`.
- Define individual responsibilities and work independently after the interface freeze.

### 3.2 Current team output

- The repository structure and Python test environment work.
- `contract.py` and `config/default.yaml` are tracked in Git.
- All three major subsystems integrate through the frozen contract.
- The current configuration uses `arrival_rate_per_s: 125`, committed as a G1 calibration lock.
- No reference PDFs are currently present in `refs/`; this shared prerequisite remains incomplete.

### 3.3 Capacity calculations requested by the supervisor

The configured expected block size is:

`0.60(50 KB) + 0.15(10 KB) + 0.15(500 KB) + 0.05(20 MB) + 0.05(2 KB) = 1,106,600 bytes/block`.

- At the original methodology rate of 20 blocks/s, offered load is approximately **177.056 Mbps**.
- At the currently locked rate of 125 blocks/s, offered load is approximately **1,106.6 Mbps**.
- When fiber is cut, nominal surviving capacity is **100.05 Mbps**: optical 100 Mbps plus acoustic 0.05 Mbps.
- Under the cable-severed scenario's `D = 0.3` degradation assumptions, effective capacity is lower and stochastic.

## 4. Stavina - Simulator and Physics

### 4.1 Expected responsibilities

Stavina was expected to implement:

1. `config/default.yaml` with documented numerical sources and assumptions.
2. `channel.py` with degradation, Gaussian noise, failure events, queue-state integration, and `LinkState` construction.
3. `traffic.py` with Poisson arrivals, five block types, lognormal sizes, and truncated-normal TTLs.
4. `scenarios.py` with five methodology presets.
5. `network.py` with three links, score-ordered queues, HOLD handling, and byte-budget transmission.
6. The accounting identity:
   `generated = delivered + dropped_channel + dropped_overflow + expired + residual`.
7. Calibration evidence for normal, cable-severed, random-baseline performance, and 100 accounting episodes.

### 4.2 Work present in the repository

#### Channel model

`src/udc/channel.py` currently provides:

- base link definitions and derived propagation latency;
- effective rate, latency, loss, and SNR under degradation and Gaussian noise;
- fiber-severance behavior;
- acoustic degradation and 40 dB jamming behavior;
- queue byte/depth integration into immutable `LinkState` records;
- reset and enqueue/dequeue accounting.

#### Traffic and scenarios

`src/udc/traffic.py` and `src/udc/scenarios.py` provide:

- Poisson interval arrivals;
- EMERGENCY, CONTROL, SENSOR, TELEMETRY, and STORAGE blocks;
- lognormal size sampling;
- truncated-normal TTL sampling;
- normal, cable severed, acoustic degraded, acoustic jamming, and compound failure presets.

#### Network service

`src/udc/network.py` provides:

- a shared **higher score = served earlier** convention;
- stable score-ordered per-link queues;
- byte-budget serialization using `rate_bps / 8 * timestep_s`;
- sub-timestep completion offsets when multiple blocks finish in one step;
- a separate in-transit stage for propagation and modem delay;
- expiry and channel-loss resolution for in-transit blocks;
- HOLD/backlog behavior;
- residual accounting for queued, serializing, in-transit, and held blocks.

These changes correct the earlier queue-direction and missing-latency defects that invalidated the pre-fix experiment.

### 4.3 Outputs produced

- Per-step `SimulationState` records.
- Effective `LinkState` values for all three links.
- Delivered, dropped, expired, held, and residual block collections.
- Episode-level weighted PDR, penalized latency, critical PDR, throughput, and diagnostics through `EpisodeRunner`.
- Reproducible episodes from a fixed seed.

### 4.4 Verification evidence

Relevant test modules include:

- `test_methodology_corrections.py` - 15 tests;
- `test_comprehensive_smoke.py` - 13 tests;
- `test_full_smoke.py` - 8 tests;
- `test_integration_smoke.py` - 5 tests;
- simulator portions of `test_gp_integration.py`.

Verified behaviors include:

- CRITICAL service before LOW under positive priority scores;
- stable ordering for equal scores;
- correct byte-budget serialization;
- propagation/modem delay before delivery;
- in-transit deadline expiry;
- in-transit residual accounting;
- queue reset and nonnegative queue accounting;
- acoustic jamming and scenario behavior;
- HOLD and overflow regression behavior.

### 4.5 Remaining Stavina work

- The current `test_calibration.py` uses only the first three locked seeds and relaxed limits. It is a quick regression test, not the supervisor's exact 20-seed G1 gate.
- The exact G1 gate must still demonstrate and save:
  - normal heuristic weighted PDR in `[0.85, 0.98]`;
  - cable-severed heuristic weighted PDR in `[0.25, 0.60]`;
  - random baseline much worse than heuristic on every scenario;
  - exact accounting closure across 100 random episodes.
- The calibration evidence supporting 125 arrivals/s must be saved as a log.
- JFI, overflow-rate, and hold-rate definitions remain pending approval. JFI remains diagnostic only.

## 5. Tejas - GP Engine and Evolution

### 5.1 Expected responsibilities

Tejas was expected to implement:

1. The complete strongly typed primitive set from Methodology 6.1.
2. The GP interpreter.
3. `GPController.decide()` with HOLD and per-link scoring.
4. Reuse of the GP score for queue ordering.
5. DEAP configuration with NSGA-II, DCD mating, parsimony pressure, crossover, mutation, and tree-depth limits.
6. Evolution across three fixed seeds and three training scenarios.
7. A fake-simulator development path so GP work did not wait for the simulator.
8. The Day 8/G2 handwritten-tree correctness gate within 5% of the heuristic.

### 5.2 Work present in the repository

#### Primitive set and interpreter

`src/udc/gp.py` implements the Section 6.1 numerical and Boolean features:

- rate, latency, loss, SNR, queue bytes, block size, priority, remaining TTL, and service-time normalization;
- availability, congestion, critical-class, and will-expire predicates;
- typed arithmetic, comparison, Boolean, and conditional primitives;
- typed ephemeral constants;
- a custom typed tree generator;
- compilation and evaluation through the DEAP interpreter.

The DEAP type system ensures `if_then_else` receives a Boolean condition because its signature is registered as `[Bool, Float, Float] -> Float`; a float-returning subtree cannot occupy the Boolean argument position.

#### GP controller

`GPController` currently:

- scores every available link;
- selects the maximum score;
- returns HOLD when no link is available or the best score is below the defer threshold;
- applies deterministic tie-breaking;
- reuses the same score with the network's higher-score-first service convention.

#### Evolution engine

`src/udc/evolve.py` currently provides:

- three-objective DEAP fitness with directions `(maximize, minimize, maximize)`;
- NSGA-II environmental selection;
- `selTournamentDCD` mating;
- crossover and mutation probabilities from the methodology;
- static tree-depth limiting;
- training seed allocation strictly within 1-500;
- distinct evolutionary RNG seeds using `1000 + run_index`;
- three seeds multiplied by three training scenarios per fitness evaluation;
- campaign-level parallel execution scaffolding;
- saved run seed, training seeds, history, and Pareto front.

### 5.3 Outputs produced

- Typed, human-readable policy trees.
- Three-objective fitness values.
- Per-run Pareto fronts and evolution histories.
- Reconstructable tree strings for later validation and testing.
- Campaign runner for 20 independent runs.

### 5.4 Verification evidence

Relevant test modules include:

- `test_gp.py` - 64 tests;
- `test_gp_interpreter.py` - 10 tests;
- `test_gp_integration.py` - 9 tests;
- GP portions of the smoke suites.

Verified behaviors include:

- normalized feature values and protected operations;
- strong typing of conditionals;
- generation, compilation, crossover, mutation, and depth limits;
- HOLD and deterministic link selection;
- highest-score consistency between link selection and queue service;
- DCD mating after NSGA-II crowding-distance assignment;
- training seed range and run-specific seed separation;
- handwritten heuristic tree behavior within the declared G2 tolerance.

### 5.5 Remaining Tejas work

- The methodology lists both DCD mating and double-tournament parsimony but does not define their composition. `parsimony_select` is registered, but active composition requires supervisor approval.
- Per-generation logs still need an approved rule for selecting one real representative individual instead of independently combining objective extrema.
- A new corrected 20-run evolution campaign has not been executed.
- G3 evidence is pending: hypervolume plateau in at least 15/20 runs and duplicate policies below 20%.
- The final 20 selected tree translations, depth distribution, and node-count distribution remain pending.

## 6. Sumedha - Evaluation, Statistics, Baselines, and Writing

### 6.1 Expected responsibilities

Sumedha was expected to:

1. Remove obsolete energy and plain-PDR objectives.
2. Implement weighted PDR, penalized latency, and CRITICAL-class PDR.
3. Keep Jain's fairness index only as a diagnostic.
4. Implement paired Wilcoxon, Cliff's delta with bootstrap CI, and Holm-Bonferroni.
5. Implement and freeze the expert heuristic before GP experiments.
6. Implement a random baseline.
7. Lock test seeds 900-919 and avoid premature final evaluation.
8. Select policies, run paired analysis, generate figures, and prepare manuscript outputs.
9. Store all cited PDFs under `refs/`.

### 6.2 Work present in the repository

#### Metrics and statistics

`src/udc/metrics.py` currently implements:

- weighted PDR with weights CRITICAL 8, HIGH 4, MEDIUM 2, LOW 1;
- penalized mean latency with full TTL for undelivered blocks;
- CRITICAL-only PDR;
- Jain's fairness index as a diagnostic function;
- the accounting-identity predicate;
- paired `scipy.stats.wilcoxon`;
- Cliff's delta and paired bootstrap confidence intervals;
- Holm-Bonferroni decisions;
- descriptive confidence intervals and convergence helpers.

The three declared objectives, not JFI, are used for GP fitness.

#### Baselines

`src/udc/baselines.py` provides:

- `StaticPriorityHeuristic` following the priority/link rules;
- positive priority service scores consistent with higher-score-first queues;
- `RandomBaseline` with uniform available-link selection.

#### Evaluation and analysis

`src/udc/run_evaluation.py` and `src/udc/analysis.py` provide:

- reconstruction of saved GP trees;
- validation-only evaluation on the supervisor-frozen seeds 820-839;
- one ideal-point policy selected independently per run;
- exact production checks for 20 policies and test seeds 900-919;
- one-to-one `{run_index, test_seed}` mapping;
- paired GP-versus-heuristic data generation;
- one 15-test Holm family across five scenarios and three objectives;
- JSON statistics and box-plot generation;
- compatibility with documented convergence-log fields.

Paired comparisons are appropriate because GP and heuristic observations for each pair share the same simulation seed and therefore the same stochastic conditions. Pairing removes between-seed variation from the comparison.

### 6.3 Outputs produced

The repository contains:

- `results/test_seeds.json` with seeds 900-919;
- convergence and sample JSON logs;
- statistical JSON outputs;
- box plots for all three objectives;
- convergence, latency, and throughput/PDR figures;
- preserved files named `invalid_pre_fix_campaign_results.json` and `invalid_pre_fix_per_seed_results.json`.

The preserved pre-fix campaign contains one run, and the preserved pre-fix per-seed file contains five seeds. These are traceability artifacts only and must not be reported as corrected final results.

### 6.4 Verification evidence

Relevant test modules include:

- `test_analysis.py` - 16 tests;
- `test_run_evaluation.py` - 16 tests;
- `test_metrics.py` - 4 tests;
- `test_baselines.py` - 2 tests;
- `test_calibration.py` - 2 quick calibration tests.

Verified behaviors include:

- all three objective formulas;
- Wilcoxon, Cliff's delta, bootstrap CI, and Holm correction;
- loading JSON/CSV analysis inputs;
- per-run ideal-point selection and size tie-breaking;
- validation seed range enforcement;
- production seed/policy-count enforcement;
- paired result structure and convergence-log writing;
- figure and statistics file generation from synthetic/test data.

### 6.5 Remaining Sumedha work

- `refs/` currently contains **zero PDF files**; the six required reference PDFs remain missing.
- A corrected 20-run campaign does not yet exist, so final paired statistics and claims cannot be generated.
- Existing figures/statistics dated before the defect-fix commit must be treated as stale or pre-fix until regenerated.
- Numeric Holm-adjusted p-values and/or an explicitly approved reporting format should be added; current logic records Holm decisions and thresholds.
- JFI is diagnostic only, and the episode-level per-link allocation data must be defined before reporting it.
- The final manuscript/report PDF is not present in this repository.

## 7. Fresh automated test evidence

### 7.1 Command

```powershell
.venv\Scripts\python.exe -m pytest -q --basetemp=tmp\pytest-progress-report -p no:cacheprovider
```

### 7.2 Exact terminal summary

```text
.......................... [ 41%]
.................xx..................................................... [ 83%]
............................                                             [100%]
170 passed, 2 xfailed in 95.29s (0:01:35)
```

### 7.3 Interpretation

- **170 passed:** all currently runnable unit, integration, smoke, methodology, analysis, and evaluation tests passed.
- **2 xfailed:** two tests are explicitly marked as expected failures; they do not make the run fail.
- **Exit status:** successful.
- Passing tests establish implementation consistency at revision `63bcee0`.
- They do not establish final GP superiority because the corrected campaign has not been rerun.

## 8. Current outputs and their validity

| Output | Current status | Can be used in final paper? |
|---|---|---|
| Source modules and tests | Current and verified | Yes, as implementation evidence |
| `results/test_seeds.json` | Locked production seeds | Yes, subject to test-data handling approval |
| `invalid_pre_fix_campaign_results.json` | Archived flawed one-run campaign | No |
| `invalid_pre_fix_per_seed_results.json` | Archived flawed five-seed evaluation | No |
| Existing `gp_run_0.json` to `gp_run_4.json` | Predate latest defect fix | No, regenerate |
| Existing statistical JSON and figures | Predate latest defect fix | No, regenerate |
| Corrected 20-run Pareto fronts | Not yet generated | Pending |
| Corrected 20-pair final statistics | Not yet generated | Pending |
| Final report/manuscript PDF | Not present | Pending |

## 9. Pending approvals and blockers

1. Approve how double-tournament parsimony is composed with DCD mating without changing the three objectives.
2. Approve the rule for selecting one representative individual per generation for convergence logs.
3. Approve definitions for JFI, hold rate, overflow rate, throughput, and mean queue bytes. These remain diagnostics, not objectives.
4. Confirm that 125 arrivals/s is officially supported by a complete saved G1 calibration record.
5. Resolve whether G1 may use seeds 900-919 despite the instruction that final test seeds remain unopened until final evaluation.
6. Download and verify the six cited PDFs under `refs/`.
7. Approve launching the corrected full 20-run campaign.

## 10. Recommended next sequence

1. Obtain the outstanding methodological approvals.
2. Add the six reference PDFs and record their bibliographic details.
3. Run the exact, logged G1 calibration gate and confirm the arrival-rate lock.
4. Run a small corrected two-run smoke campaign without opening final test results.
5. Review logs, accounting, Pareto fronts, duplicates, and convergence.
6. Launch the corrected 20-run training campaign.
7. Select one policy per run using validation seeds only.
8. With supervisor authorization, open the 20 final test seeds and run the paired evaluation.
9. Regenerate all statistics, figures, and tables from saved logs.
10. Produce and independently verify the final manuscript/report.

## 11. Overall conclusion

The project has progressed from separate module development to a fully integrated and test-clean implementation. Stavina's simulator, Tejas's GP engine, and Sumedha's evaluation pipeline are present and interact through the frozen contract. The latest methodology defect fixes correct the most serious earlier issues: reversed priority ordering, missing physical latency, incorrect training seeds, and pooled rather than per-run policy selection.

The software implementation is substantially complete, but the research experiment is not. The old campaign is correctly preserved as invalid pre-fix evidence, while the corrected 20-run campaign, exact G1 evidence, final statistics, citations, and manuscript remain outstanding. No performance claim should be finalized until those steps are completed.
