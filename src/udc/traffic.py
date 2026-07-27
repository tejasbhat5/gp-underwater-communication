"""Traffic generation for the UDC project (Student A).

Implements Poisson arrivals (§2.2), block-type selection via the configured
traffic mix, lognormal block sizes (§2.2 ``size_std_fraction``), and
truncated-normal TTL (§2.2 ``ttl_s``).  Constructs immutable ``Block`` objects
defined in :mod:`udc.contract`.

References: §2.2 (traffic model), §4.1 (Priority), §4.3 (accounting identity).
"""

from __future__ import annotations

import logging
from typing import Optional

# pyrefly: ignore [missing-import]
import numpy as np  

from .contract import Block, BlockType, Priority

logger = logging.getLogger(__name__)


class TrafficGenerator:
    """Generates data blocks following the §2.2 traffic model.

    Arrivals are Poisson with rate ``lambda`` (``arrival_rate_per_s``).  At
    each arrival a block type is drawn from the configured traffic mix, a
    size is drawn lognormal around the type's mean (scaled by
    ``size_std_fraction``), and a TTL is drawn from a truncated normal
    (``ttl_s {mean, std, min}``).  The size is rounded to the nearest whole
    byte before constructing the immutable ``Block`` (per contract.py).
    """

    def __init__(
        self,
        traffic_cfg: dict,
        rng: np.random.Generator,
    ) -> None:
        """Initialise the traffic generator from the parsed YAML section.

        Args:
            traffic_cfg: The ``traffic`` section of ``config/default.yaml``.
            rng: Shared RNG for reproducible draws.
        """
        self._rng = rng
        self._lambda = float(traffic_cfg["arrival_rate_per_s"])
        self._size_std_fraction = float(traffic_cfg["size_std_fraction"])

        if self._lambda <= 0:
            raise ValueError(
                f"arrival_rate_per_s must be > 0, got {self._lambda}"
            )

        if self._size_std_fraction < 0:
            raise ValueError(
                f"size_std_fraction must be >= 0, got {self._size_std_fraction}"
            )

        # Traffic mix — normalised fractions for the categorical draw.
        mix_raw = traffic_cfg["mix"]
        if not mix_raw:
            raise ValueError("Traffic mix cannot be empty.")
        total = sum(mix_raw.values())
        if not np.isclose(total, 1.0):
            logger.warning(
                "Traffic mix sums to %.3f instead of 1.0; normalising.",
                    total,
            )
        self._types: list[BlockType] = []
        self._probs: list[float] = []
        for name, frac in mix_raw.items():
            self._types.append(BlockType(name))
            self._probs.append(float(frac) / total)
        # Ensure exact normalisation.
        s = sum(self._probs)
        self._probs = [p / s for p in self._probs]

        # Per-type mean size and priority (§2.2 block-type table).
        bt = traffic_cfg["block_types"]
        self._mean_size: dict[BlockType, float] = {}
        self._priority: dict[BlockType, Priority] = {}
        for name, spec in bt.items():
            t = BlockType(name)
            self._mean_size[t] = float(spec["size_bytes"])
            self._priority[t] = Priority(int(spec["priority"]))

        # TTL truncated-normal parameters (§2.2).
        ttl = traffic_cfg["ttl"]
        self._ttl_mean = float(ttl["mean_s"])
        self._ttl_std = float(ttl["std_s"])
        self._ttl_min = float(ttl["min_s"])

        if self._ttl_mean <= 0:
            raise ValueError(
                f"TTL mean must be > 0, got {self._ttl_mean}"
            )

        if self._ttl_std < 0:
            raise ValueError(
                f"TTL std must be >= 0, got {self._ttl_std}"
            )

        if self._ttl_min < 0:
            raise ValueError(
                f"TTL minimum must be >= 0, got {self._ttl_min}"
            )

        self._counter = 0
        logger.debug(
            "TrafficGenerator initialised: lambda=%f blocks/s, types=%s",
            self._lambda, [t.value for t in self._types],
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def sample_arrivals(self, t_start: float, t_end: float) -> list[float]:
        """Draw Poisson arrival times within ``[t_start, t_end)``.

        Uses the exponential inter-arrival method: draw successive
        ``Exp(lambda)`` gaps starting from ``t_start`` until ``t_end``.

        Args:
            t_start: Start of the interval (seconds).
            t_end: End of the interval (seconds, exclusive).

        Returns:
            Sorted list of arrival times in ``[t_start, t_end)``.
        """
        if t_end < t_start:
            raise ValueError(
                "t_end must be greater than or equal to t_start."
            )   
        arrivals: list[float] = []
        t = t_start
        while True:
            gap = self._rng.exponential(1.0 / self._lambda)
            t += gap
            if t >= t_end:
                break
            arrivals.append(t)
        return arrivals

    def generate_block(self, arrival_time: float) -> Block:
        """Generate one ``Block`` arriving at ``arrival_time``.

        Draws block type from the mix, size from a lognormal around the type
        mean (rounded to int bytes), and TTL from a truncated normal.  The
        deadline is ``arrival_time + ttl``.

        Args:
            arrival_time: Simulation time of arrival (seconds).

        Returns:
            An immutable :class:`Block` instance.
        """
        if arrival_time < 0:
            raise ValueError(
                "arrival_time cannot be negative."
            )   
        # --- block type (categorical draw from mix) -------------------
        btype = self._types[
            int(self._rng.choice(len(self._types), p=self._probs))
        ]

        # --- size: lognormal around the mean (§2.2) --------------------
        mean = self._mean_size[btype]
        sigma = self._size_std_fraction * mean
        # numpy lognormal: mean of underlying normal = ln(mean), sd = sigma/mean
        # so that E[draw] ≈ mean.  We use the standard parameterisation:
        #   draw = lognormal(mu=ln(mean), sigma=sigma/mean)
        mu = np.log(mean)
        sd = sigma / mean
        raw_size = float(self._rng.lognormal(mu, sd))
        size_bytes = max(1, int(round(raw_size)))

        # --- TTL: truncated normal (§2.2) ------------------------------
        ttl = self._draw_truncated_normal(
            self._ttl_mean, self._ttl_std, self._ttl_min
        )

        # --- block id --------------------------------------------------
        self._counter += 1
        block_id = f"B{self._counter:06d}"

        deadline = arrival_time + ttl

        logger.debug(
            "Generated %s (%s, %d bytes)",
            block_id,
            btype.value,
            size_bytes,
        )   
        return Block(
            block_id=block_id,
            block_type=btype,
            size_bytes=size_bytes,
            priority=self._priority[btype],
            arrival_time=arrival_time,
            deadline=deadline,
            ttl_s=ttl,
        )

    def generate_for_interval(
        self, t_start: float, t_end: float
    ) -> list[Block]:
        """Generate all blocks arriving in ``[t_start, t_end)``.

        Convenience wrapper combining :meth:`sample_arrivals` and
        :meth:`generate_block`.

        Args:
            t_start: Start of the interval (seconds).
            t_end: End of the interval (seconds, exclusive).

        Returns:
            List of :class:`Block` instances, ordered by arrival time.
        """
        blocks: list[Block] = []
        for t in self.sample_arrivals(t_start, t_end):
            blocks.append(self.generate_block(t))
        return blocks

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _draw_truncated_normal(
        self, mean: float, std: float, lower: float
    ) -> float:
        """Draw from a normal truncated below at ``lower`` (§2.2).

        Uses rejection sampling: draw until the value exceeds ``lower``.
        For the methodology parameters (mean=30, std=10, min=5) the
        acceptance probability is ~0.999, so this is efficient and exact.
        """
        # Guard against pathological std == 0.
        if std <= 0.0:
            return max(lower, mean)
        while True:
            v = float(self._rng.normal(mean, std))
            if v >= lower:
                return v