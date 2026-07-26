"""Simulation coordinator for the UDC project (Student A).

Integrates Student A's modules (:mod:`channel`, :mod:`traffic`,
:mod:`scenarios`) and exposes a clean interface for Student B's GP controller
via the :class:`udc.contract.Controller` protocol.

Simulation flow (§10.2)::

    Load configuration
        |
        v
    Create communication links (ChannelManager)
        |
        v
    Create traffic generator (TrafficGenerator)
        |
        v
    Select scenario (ScenarioRegistry)
        |
        v
    Advance simulation time (timestep loop)
        |
        +-> Generate blocks (Poisson arrivals)
        +-> Update channel states (degradation + noise + failures)
        +-> Pass (Block, dict[link_id, LinkState]) to Controller.decide()
        +-> Enqueue accepted blocks; handle HOLD
        +-> Service queues (byte-budget serialisation)
        +-> Return simulation state

The GP controller is NOT implemented here.  ``network.py`` only calls the
``Controller`` protocol defined in :mod:`udc.contract`.

References: §2.1, §2.2, §4.3, §5, §8, §10.2.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import numpy as np
import yaml

from .channel import ChannelManager
from .contract import Block, Controller, HOLD, LinkState
from .scenarios import Scenario, ScenarioRegistry
from .traffic import TrafficGenerator

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Simulation result record
# ---------------------------------------------------------------------------


@dataclass
class SimulationState:
    """Mutable snapshot of the simulation at a point in time.

    Returned by :meth:`Network.step` and :meth:`Network.run` so that Student
    C (statistics) can consume the per-step state without coupling to the
    internal loop.  This is a *record*, not a statistics aggregator.

    Attributes
    ----------
    t : float
        Current simulation time (seconds).
    states : dict[str, LinkState]
        Effective link states keyed by ``link_id``.
    pending : list[Block]
        Blocks that arrived this step and await a routing decision.
    delivered : list[Block]
        Blocks fully serialised and delivered this step.
    dropped : list[Block]
        Blocks dropped this step (channel loss or overflow).
    expired : list[Block]
        Blocks whose deadline passed before delivery this step.
    held : list[Block]
        Blocks the controller chose to defer (HOLD) this step.
    """

    t: float
    states: dict[str, LinkState]
    pending: list[Block] = field(default_factory=list)
    delivered: list[Block] = field(default_factory=list)
    dropped: list[Block] = field(default_factory=list)
    expired: list[Block] = field(default_factory=list)
    held: list[Block] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Per-link in-flight block tracker
# ---------------------------------------------------------------------------


@dataclass
class _InFlight:
    """A block currently being serialised on a link.

    Attributes
    ----------
    block : Block
        The block being served.
    remaining_bytes : float
        Bytes left to serialise.  Decremented by the byte budget each step.
    """

    block: Block
    remaining_bytes: float


# ---------------------------------------------------------------------------
# Network
# ---------------------------------------------------------------------------


class Network:
    """Top-level simulation coordinator.

    Owns the channel manager, traffic generator, and scenario registry, and
    drives the discrete-time loop.  The GP controller is injected via the
    :class:`udc.contract.Controller` protocol; ``Network`` never imports or
    instantiates a concrete controller.
    """

    def __init__(
        self,
        config_path: str | Path = "config/default.yaml",
        seed: Optional[int] = None,
    ) -> None:
        """Load configuration and initialise all Student A sub-systems.

        Args:
            config_path: Path to the YAML configuration file.
            seed: Optional RNG seed for reproducibility.  If None, the RNG
                is seeded non-deterministically.
        """
        path = Path(config_path)
        with path.open("r", encoding="utf-8") as fh:
            self._cfg = yaml.safe_load(fh)

        self._rng = np.random.default_rng(seed)

        sim = self._cfg["simulation"]
        self._timestep_s = float(sim["timestep_s"])
        self._episode_duration_s = float(sim["episode_duration_s"])

        self._channels = ChannelManager(
            self._cfg["links"], self._cfg["channel"], self._rng
        )
        self._traffic = TrafficGenerator(self._cfg["traffic"], self._rng)
        self._scenarios = ScenarioRegistry(self._cfg["scenarios"])

        # Per-link in-flight block (one at a time per link, §10.2).
        self._in_flight: dict[str, Optional[_InFlight]] = {
            lid: None for lid in self._channels.link_ids
        }

        # Backlog of blocks awaiting a routing decision, ordered by arrival.
        self._backlog: list[Block] = []

        self._t: float = 0.0
        self._scenario: Optional[Scenario] = None

        logger.debug(
            "Network initialised: timestep=%.3f s, episode=%.1f s, links=%s",
            self._timestep_s, self._episode_duration_s,
            self._channels.link_ids,
        )

    # ------------------------------------------------------------------
    # Configuration accessors
    # ------------------------------------------------------------------

    @property
    def scenario_names(self) -> list[str]:
        """All available scenario names."""
        return self._scenarios.names

    @property
    def link_ids(self) -> list[str]:
        """Canonical link identifiers."""
        return self._channels.link_ids

    @property
    def current_time(self) -> float:
        """Current simulation time (seconds)."""
        return self._t

    # ------------------------------------------------------------------
    # Scenario selection
    # ------------------------------------------------------------------

    def select_scenario(self, name: str) -> Scenario:
        """Select the active scenario for the next episode.

        Args:
            name: Scenario key (e.g. ``"normal"``).

        Returns:
            The selected :class:`Scenario`.

        Raises:
            KeyError: If the scenario is unknown.
        """
        self._scenario = self._scenarios.get(name)
        logger.info("Selected scenario %r (D=%.2f)", name, self._scenario.D)
        return self._scenario

    # ------------------------------------------------------------------
    # Simulation loop
    # ------------------------------------------------------------------

    def reset(self) -> None:
        """Reset the simulation to t=0 for a fresh episode.

        Clears queues, in-flight blocks, and the backlog.  Base link
        parameters and the RNG state are preserved.
        """
        self._t = 0.0
        self._backlog.clear()
        for lid in self._channels.link_ids:
            self._in_flight[lid] = None
            # Reset queue occupancy via the channel manager.
            while self._channels.get_queue_depth(lid) > 0:
                self._channels.dequeue(lid, 0)
        logger.debug("Network reset to t=0")

    def step(self, controller: Controller) -> SimulationState:
        """Advance the simulation by one timestep.

        Order of operations per step (§10.2):
        1. Generate new arrivals for ``[t, t + dt)``.
        2. Update channel states (degradation + noise + scenario effects).
        3. Expire blocks in the backlog whose deadline has passed.
        4. Route backlog blocks via ``controller.decide()``; enqueue or HOLD.
        5. Service in-flight blocks using the byte budget.
        6. Return the per-step :class:`SimulationState`.

        Args:
            controller: An object satisfying the :class:`Controller` protocol.

        Returns:
            The :class:`SimulationState` for this step.
        """
        if self._scenario is None:
            raise RuntimeError("No scenario selected; call select_scenario()")

        dt = self._timestep_s
        t_end = self._t + dt

        # 1. New arrivals.
        new_blocks = self._traffic.generate_for_interval(self._t, t_end)
        self._backlog.extend(new_blocks)

        # 2. Update channel states.
        states = self._channels.update(
            D=self._scenario.D,
            fiber_severed=self._scenario.fiber_severed,
            jamming_active=self._scenario.jamming_active,
            acoustic_snr_degradation=self._scenario.acoustic_snr_degradation,
            i_jam_db=self._scenario.i_jam_db,
        )

        delivered: list[Block] = []
        dropped: list[Block] = []
        expired: list[Block] = []
        held: list[Block] = []

        # 3. Expire overdue blocks in the backlog.
        still_pending: list[Block] = []
        for blk in self._backlog:
            if blk.deadline <= self._t:
                expired.append(blk)
            else:
                still_pending.append(blk)
        self._backlog = still_pending

        # 4. Route backlog blocks via the controller.
        remaining: list[Block] = []
        for blk in self._backlog:
            decision = controller.decide(blk, states, self._t)
            if decision is HOLD:
                held.append(blk)
                remaining.append(blk)
                continue
            # Validate the chosen link exists and is available.
            if decision not in states:
                logger.warning(
                    "Controller returned unknown link %r; holding block %s",
                    decision, blk.block_id,
                )
                held.append(blk)
                remaining.append(blk)
                continue
            ls = states[decision]
            if not ls.available:
                logger.debug(
                    "Link %s unavailable; holding block %s",
                    decision, blk.block_id,
                )
                held.append(blk)
                remaining.append(blk)
                continue
            # Attempt enqueue; reject on overflow.
            if not self._channels.enqueue(decision, blk.size_bytes):
                dropped.append(blk)
                continue
            # Enqueued successfully — start serialisation if the link is idle.
            if self._in_flight[decision] is None:
                self._in_flight[decision] = _InFlight(
                    block=blk, remaining_bytes=float(blk.size_bytes)
                )
            # Block leaves the backlog (it is now queued or in-flight).
        self._backlog = remaining

        # 5. Service in-flight blocks (byte-budget serialisation, §10.2).
        for lid in self._channels.link_ids:
            ls = states[lid]
            if not ls.available:
                continue
            inflight = self._in_flight[lid]
            if inflight is None:
                # Nothing in flight; nothing to do this step.
                continue
            # Byte budget for this step = rate_bps / 8 * dt (§10.2).
            budget = ls.rate_bps / 8.0 * dt
            inflight.remaining_bytes -= budget
            if inflight.remaining_bytes <= 0.0:
                # Block fully serialised — apply channel loss.
                if self._rng.random() < ls.loss_rate:
                    dropped.append(inflight.block)
                else:
                    delivered.append(inflight.block)
                self._channels.dequeue(lid, inflight.block.size_bytes)
                self._in_flight[lid] = None

        # 6. Advance time.
        self._t = t_end

        return SimulationState(
            t=self._t,
            states=states,
            pending=list(self._backlog),
            delivered=delivered,
            dropped=dropped,
            expired=expired,
            held=held,
        )

    def run(self, controller: Controller, scenario_name: str) -> list[SimulationState]:
        """Run a full episode for the given scenario.

        Args:
            controller: An object satisfying the :class:`Controller` protocol.
            scenario_name: Scenario key to run.

        Returns:
            List of per-step :class:`SimulationState` records.
        """
        self.select_scenario(scenario_name)
        self.reset()
        steps: list[SimulationState] = []
        n_steps = int(round(self._episode_duration_s / self._timestep_s))
        for _ in range(n_steps):
            steps.append(self.step(controller))
        logger.info(
            "Episode complete: scenario=%s, steps=%d",
            scenario_name, len(steps),
        )
        return steps