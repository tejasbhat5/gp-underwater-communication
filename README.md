# UDC-GP: Genetic Programming for Underwater Data Centre Communication

## Overview

UDC-GP is a research project that investigates the use of **Genetic Programming (GP)** to evolve interpretable communication policies for underwater data centres. The simulated network consists of three heterogeneous communication links—**Fiber**, **Optical Wireless**, and **Acoustic**—operating under varying degradation and failure conditions.

Instead of learning black-box policies, the system evolves compact symbolic decision trees that determine:
- Which communication link should carry each data block.
- The transmission priority of queued blocks.
- Whether a block should be transmitted immediately or deferred (HOLD).

## Features

- Three-link underwater communication model
- Stochastic channel degradation and acoustic jamming
- Poisson traffic generation with heterogeneous data blocks
- Five predefined operating scenarios
- FIFO queues with byte-budget transmission
- Modular architecture with a frozen interface contract
- Support for Genetic Programming and baseline controllers
- Reproducible simulations using deterministic random seeds

## Simulation Scenarios

### Training
- Normal
- Cable Severed
- Acoustic Degraded

### Held-Out
- Acoustic Jamming
- Compound Failure

## Optimisation Objectives

The GP controller is evolved to optimise three objectives:

- **Weighted Packet Delivery Ratio (PDR)**
- **Penalised Mean Latency**
- **Critical-Class Packet Delivery Ratio**

## Current Status

The project currently includes the implementation of:

- Communication channel model
- Traffic generator
- Scenario manager
- Network simulation engine

Future work includes the GP evolution engine, baseline controllers, metrics, statistical analysis, and experimental evaluation.

## License

This repository was developed as part of an academic research project on interpretable Genetic Programming for underwater data centre communication systems.