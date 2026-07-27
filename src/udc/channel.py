"""Underwater communication channel model (Student A).

Implements underwater channels, link degradation (§5), and failure effects
(§8) for the UDC project.  Loads link config from YAML, applies the §5
degradation model + Gaussian noise + scenario effects, maintains queues, and
returns immutable ``LinkState`` snapshots.

References: §2.1 (links), §5 (degradation/jamming), §8 (scenarios), §6.1.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

# pyrefly: ignore [missing-import]
import numpy as np  

from .contract import LinkState

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _LinkBase:
    """Immutable nominal parameters for one link (read once from YAML)."""

    link_id: str
    rate_bps: float
    distance_m: float
    propagation_speed_mps: float
    modem_latency_ms: float
    loss_rate: float
    snr_db: float
    s_rate: float
    s_latency: float
    s_loss: float
    s_snr: float
    queue_capacity_bytes: float

    @property
    def propagation_latency_ms(self) -> float:
        """One-way propagation latency (ms) = distance / v * 1000 (§2.1)."""
        return (self.distance_m / self.propagation_speed_mps) * 1000.0

    @property
    def base_latency_ms(self) -> float:
        """Nominal one-way latency = propagation + modem (§2.1)."""
        return self.propagation_latency_ms + self.modem_latency_ms


class ChannelManager:
    """Builds, degrades, and snapshots the state of every communication link.

    Degradation model (§5)::

        rate_eff = max(0, rate_base*(1 - D*S_rate) + N(0, sigma_rate * rate_base))
        lat_eff  = max(0, lat_base *(1 + D*S_lat)   + N(0, sigma_latency * lat_base))
        loss_eff = clip(0,1, loss_base + D*S_loss*(1 - loss_base) + N(0, sigma_loss))
        snr_eff  = max(0, snr_base  * (1 - D*S_snr)   + N(0, sigma_snr))

    where ``D`` in [0,1] is the global degradation knob and ``S_x`` the
    per-link sensitivity.  Noise sigmas are read from YAML ``channel.noise``:
    ``sigma_rate``/``sigma_latency`` are *fractions* of the base value;
    ``sigma_loss``/``sigma_snr`` are *absolute*.

    Failure effects (§8), applied after degradation:
    - Fibre severance: fibre ``available=False``, ``rate_bps=0``.  Optical
      is physically independent of the shore uplink (§8 note) and unaffected.
    - Acoustic SNR degradation: acoustic SNR *= (1 - acoustic_snr_degradation).
    - Acoustic jamming (§5): SNR -= I_jam_db; loss += 0.4*I_jam_db/I_max.
    """

    def __init__(
        self,
        links_cfg: dict,
        channel_cfg: dict,
        rng: np.random.Generator,
    ) -> None:
        """Initialise from parsed YAML sections.

        Args:
            links_cfg: The ``links`` section of ``config/default.yaml``.
            channel_cfg: The ``channel`` section of ``config/default.yaml``.
            rng: Shared RNG for reproducible Gaussian noise draws.
        """
        self._rng = rng
        self._bases: dict[str, _LinkBase] = {}
        self._queue_bytes: dict[str, float] = {}
        self._queue_depth: dict[str, int] = {}

        for link_id, cfg in links_cfg.items():
            sens = cfg["degradation_sensitivity"]
            base = _LinkBase(
                link_id=link_id,
                rate_bps=float(cfg["rate_bps"]),
                distance_m=float(cfg["distance_m"]),
                propagation_speed_mps=float(cfg["propagation_speed_mps"]),
                modem_latency_ms=float(cfg["modem_latency_ms"]),
                loss_rate=float(cfg["loss_rate"]),
                snr_db=float(cfg["snr_db"]),
                s_rate=float(sens["rate"]),
                s_latency=float(sens["latency"]),
                s_loss=float(sens["loss"]),
                s_snr=float(sens["snr"]),
                queue_capacity_bytes=float(cfg["queue_capacity_bytes"]),
            )
            self._bases[link_id] = base
            self._queue_bytes[link_id] = 0.0
            self._queue_depth[link_id] = 0

        noise = channel_cfg["noise"]
        self._sigma_rate = float(noise["sigma_rate"])
        self._sigma_latency = float(noise["sigma_latency"])
        self._sigma_loss = float(noise["sigma_loss"])
        self._sigma_snr = float(noise["sigma_snr"])

        jam = channel_cfg.get("jamming", {})
        self._i_jam_db_min = float(jam.get("I_jam_db_min", 20.0))
        self._i_jam_db_max = float(jam.get("I_jam_db_max", 60.0))
        self._i_max = float(jam.get("I_max", 60.0))

        logger.debug(
            "ChannelManager initialised with %d links: %s",
            len(self._bases),
            list(self._bases),
        )

    @property
    def link_ids(self) -> list[str]:
        """Canonical link identifiers in insertion order."""
        return list(self._bases)

    def get_queue_bytes(self, link_id: str) -> float:
        """Current queue occupancy in bytes for ``link_id``."""
        return self._queue_bytes[link_id]

    def get_queue_depth(self, link_id: str) -> int:
        """Current number of queued blocks for ``link_id``."""
        return self._queue_depth[link_id]

    def enqueue(self, link_id: str, size_bytes: int) -> bool:
        """Attempt to add ``size_bytes`` to ``link_id``'s queue.

        Returns:
            ``True`` if accepted; ``False`` if the queue would overflow its
            capacity (block rejected, queue unchanged).  Overflow drives the
            ``overflow`` outcome in the §4.3 accounting identity.
        """
        base = self._bases[link_id]
        new_bytes = self._queue_bytes[link_id] + size_bytes
        if new_bytes > base.queue_capacity_bytes:
            logger.debug(
                "Queue overflow on %s: %f + %d > %f",
                link_id, self._queue_bytes[link_id], size_bytes,
                base.queue_capacity_bytes,
            )
            return False
        self._queue_bytes[link_id] = new_bytes
        self._queue_depth[link_id] += 1
        return True

    def dequeue(self, link_id: str, size_bytes: int) -> None:
        """Remove ``size_bytes`` (one block) from ``link_id``'s queue.

        Called by ``network.py`` when a block has been fully serialised.
        Clamps at zero to avoid negative occupancy from rounding drift.
        """
        self._queue_bytes[link_id] = max(
            0.0, self._queue_bytes[link_id] - size_bytes
        )
        self._queue_depth[link_id] = max(0, self._queue_depth[link_id] - 1)

    def reset(self) -> None:
        """Reset all per-link queue occupancy to zero.

        Called by :meth:`udc.network.Network.reset` between episodes so that
        queue bytes/depth are consistent with the cleared per-link queues and
        in-flight blocks.  Base link parameters and the RNG state are
        preserved.
        """
        for link_id in self._bases:
            self._queue_bytes[link_id] = 0.0
            self._queue_depth[link_id] = 0
        logger.debug("ChannelManager queues reset to zero")

    def update(
        self,
        D: float,
        fiber_severed: bool = False,
        jamming_active: bool = False,
        acoustic_snr_degradation: float = 0.0,
        i_jam_db: Optional[float] = None,
    ) -> dict[str, LinkState]:
        """Recompute effective link states and return immutable snapshots.

        Args:
            D: Global degradation knob in ``[0, 1]`` (§5/§8).
            fiber_severed: If True, fibre link is unavailable with zero rate.
            jamming_active: If True, acoustic jamming is applied (§5).
            acoustic_snr_degradation: Fraction of base acoustic SNR to remove
                (``[0, 1]``).  Applied to the acoustic link only.
            i_jam_db: Jamming intensity in dB.  If ``None`` and jamming is
                active, drawn uniformly from ``[I_jam_db_min, I_jam_db_max]``.

        Returns:
            Dict mapping ``link_id`` -> immutable ``LinkState``.

        Raises:
            ValueError: If ``D`` is not in ``[0, 1]`` or
                ``acoustic_snr_degradation`` is not in ``[0, 1]``.
        """
        # --- Input validation (§5/§8: D and snr-degradation in [0,1]) ---
        if not (0.0 <= D <= 1.0):
            raise ValueError(
                f"D must be in [0, 1], got {D}"
            )
        if not (0.0 <= acoustic_snr_degradation <= 1.0):
            raise ValueError(
                f"acoustic_snr_degradation must be in [0, 1], "
                f"got {acoustic_snr_degradation}"
            )

        # Resolve jamming intensity once.
        if jamming_active and i_jam_db is None:
            i_jam_db = float(self._rng.uniform(
                self._i_jam_db_min, self._i_jam_db_max
            ))

        states: dict[str, LinkState] = {}
        for link_id, base in self._bases.items():
            states[link_id] = self._compute_link(
                base, D,
                fiber_severed=(fiber_severed and link_id == "fiber"),
                jamming=(jamming_active and link_id == "acoustic"),
                acoustic_snr_deg=(
                    acoustic_snr_degradation if link_id == "acoustic" else 0.0
                ),
                i_jam_db=i_jam_db if jamming_active else None,
            )
        return states

    def _compute_link(
        self,
        base: _LinkBase,
        D: float,
        fiber_severed: bool,
        jamming: bool,
        acoustic_snr_deg: float,
        i_jam_db: Optional[float],
    ) -> LinkState:
        """Compute one link's effective ``LinkState`` (§5 + §8 effects)."""
        rng = self._rng

        # --- §5 degradation model -------------------------------------
        rate_eff = max(
            0.0,
            base.rate_bps * (1.0 - D * base.s_rate)
            + rng.normal(0.0, self._sigma_rate * base.rate_bps),
        )
        lat_eff = max(
            0.0,
            base.base_latency_ms * (1.0 + D * base.s_latency)
            + rng.normal(0.0, self._sigma_latency * base.base_latency_ms),
        )
        loss_eff = float(np.clip(
            base.loss_rate + D * base.s_loss * (1.0 - base.loss_rate)
            + rng.normal(0.0, self._sigma_loss),
            0.0, 1.0,
        ))
        snr_eff = max(
            0.0,
            base.snr_db * (1.0 - D * base.s_snr)
            + rng.normal(0.0, self._sigma_snr),
        )

        # --- §8 failure effects ---------------------------------------
        available = True
        if fiber_severed:
            available = False
            rate_eff = 0.0

        if acoustic_snr_deg > 0.0:
            snr_eff = max(0.0, snr_eff * (1.0 - acoustic_snr_deg))

        if jamming and i_jam_db is not None:
            # §5: snr_jam = max(0, snr - I_jam_db)
            snr_eff = max(0.0, snr_eff - i_jam_db)
            # §5: loss_jam = min(1, loss + 0.4 * I_jam_db / I_max)
            loss_eff = min(1.0, loss_eff + 0.4 * i_jam_db / self._i_max)

        # A link with zero effective rate is unusable this step.
        if rate_eff <= 0.0:
            available = False
            logger.debug(
                "Link %s unavailable: effective rate %.2f bps <= 0",
                base.link_id, rate_eff,
            )

        return LinkState(
            link_id=base.link_id,
            available=available,
            rate_bps=rate_eff,
            latency_ms=lat_eff,
            loss_rate=loss_eff,
            snr_db=snr_eff,
            queue_bytes=self._queue_bytes[base.link_id],
            queue_depth=self._queue_depth[base.link_id],
            degradation=D,
        )