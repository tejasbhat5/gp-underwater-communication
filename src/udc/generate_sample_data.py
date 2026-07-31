"""generate_sample_data.py
Produces fake per-generation and per-seed data so metrics.py / analysis.py
can be built and tested WITHOUT waiting on Student A (channel/network) or
Student B (GP controller). Per feedback point 7: build against fake
EpisodeResult objects.
"""

from __future__ import annotations

import json
import os
import random
from typing import Any, Dict, List


def generate_convergence_log(
    path: str = "results/logs/sample_experiment.json",
    generations: int = 50,
    seed: int = 1,
):
    rng = random.Random(seed)
    records: List[Dict[str, Any]] = []
    fitness = 0.3
    for g in range(generations):
        fitness = min(0.98, fitness + rng.uniform(0.0, 0.02))
        records.append(
            {
                "generation": g,
                "fitness": round(fitness, 4),
                "latency": round(120 - g * 1.1 + rng.uniform(-5, 5), 2),
                "throughput": round(40 + g * 0.6 + rng.uniform(-3, 3), 2),
                "pdr": round(
                    min(0.99, 0.5 + g * 0.008 + rng.uniform(-0.02, 0.02)), 4
                ),
            }
        )
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(records, f, indent=2)
    print(f"Wrote {len(records)} fake generation records -> {path}")


def generate_fake_blocks(n: int = 200, seed: int = 1) -> List[Dict[str, Any]]:
    """Fake BlockRecord-shaped dicts for metrics.py unit testing."""
    rng = random.Random(seed)
    blocks: List[Dict[str, Any]] = []
    for _ in range(n):
        priority = rng.choices([0, 1, 2, 3], weights=[0.1, 0.2, 0.3, 0.4])[0]
        ttl = rng.uniform(500, 5000)
        delivered = rng.random() < [0.95, 0.9, 0.8, 0.7][priority]
        latency = rng.uniform(10, ttl * 0.8) if delivered else 0.0
        blocks.append(
            {
                "priority": priority,
                "delivered": delivered,
                "latency_ms": latency,
                "ttl_ms": ttl,
            }
        )
    return blocks


if __name__ == "__main__":
    generate_convergence_log()
