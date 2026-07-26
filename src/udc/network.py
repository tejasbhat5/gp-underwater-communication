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
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

# pyrefly: ignore [missing-import]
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
        Blocks dropped this step (channel loss or queue overflow).
    expired : list[Block]
        Blocks whose deadline passed before delivery this step (includes
        backlog blocks and in-flight blocks that expired mid-transmission).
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

    Each link has a real FIFO transmission queue (``deque[Block]``) plus at
    most one in-flight block.  When a block is enqueued it is appended to the
    link's queue; if the link is idle the head of the queue is immediately
    promoted to in-flight.  When an in-flight block finishes, the next queued
    block (if any) is automatically promoted, so queued blocks are never lost
    after the first transmission.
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

        Raises:
            FileNotFoundError: If ``config_path`` does not exist.
            ValueError: If the YAML is missing a required section
                (``simulation``, ``links``, ``channel``, ``traffic``, or
                ``scenarios``).
        """
        path = Path(config_path)
        if not path.exists():
            raise FileNotFoundError(
                f"Configuration file not found: {path}"
            )
        with path.open("r", encoding="utf-8") as fh:
            self._cfg = yaml.safe_load(fh)

        # --- Validate required top-level sections ----------------------
        required = ("simulation", "links", "channel", "traffic", "scenarios")
        missing = [s for s in required if s not in self._cfg]
        if missing:
            raise ValueError(
                f"Configuration missing required section(s): {missing}"
            )

        self._rng = np.random.default_rng(seed)

        sim = self._cfg["simulation"]
        self._timestep_s = float(sim["timestep_s"])
        self._episode_duration_s = float(sim["episode_duration_s"])

        self._channels = ChannelManager(
            self._cfg["links"], self._cfg["channel"], self._rng
        )
        self._traffic = TrafficGenerator(self._cfg["traffic"], self._rng)
        self._scenarios = ScenarioRegistry(self._cfg["scenarios"])

        # Per-link FIFO transmission queue (deque[Block]).
        self._link_queues: dict[str, deque[Block]] = {
            lid: deque() for lid in self._channels.link_ids
        }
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

        Clears queue bytes/depth (via :meth:`ChannelManager.reset`), the
        per-link ``deque`` queues, in-flight blocks, and the backlog.  Base
        link parameters and the RNG state are preserved.
        """
        self._t = 0.0
        self._backlog.clear()
        self._channels.reset()
        for lid in self._channels.link_ids:
            self._link_queues[lid].clear()
            self._in_flight[lid] = None
        logger.debug("Network reset to t=0")

    def _promote_if_idle(self, link_id: str) -> None:
        """Promote the head of ``link_id``'s queue to in-flight if idle.

        Called after a successful enqueue and after an in-flight block
        finishes, so that queued blocks are never stranded once the link
        becomes idle.
        """
        if self._in_flight[link_id] is not None:
            return
        q = self._link_queues[link_id]
        if q:
            blk = q.popleft()
            self._in_flight[link_id] = _InFlight(
                block=blk, remaining_bytes=float(blk.size_bytes)
            )

    def step(self, controller: Controller) -> SimulationState:
        """Advance the simulation by one timestep.

        Order of operations per step (§10.2):
        1. Generate new arrivals for ``[t, t + dt)``.
        2. Update channel states (degradation + noise + scenario effects).
        3. Expire blocks in the backlog whose deadline has passed.
        4. Route backlog blocks via ``controller.decide()``; enqueue or HOLD.
        5. Service in-flight blocks using the byte budget; promote the next
           queued block when transmission completes.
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
            # Enqueued successfully — store the Block in the link's queue and
            # promote it to in-flight if the link is idle.
            self._link_queues[decision].append(blk)
            self._promote_if_idle(decision)
            # Block leaves the backlog (it is now queued or in-flight).
        self._backlog = remaining

        # 5. Service in-flight blocks (byte-budget serialisation, §10.2).
        for lid in self._channels.link_ids:
            ls = states[lid]
            inflight = self._in_flight[lid]
            if inflight is None:
                # Nothing in flight; nothing to do this step.
                continue

            # 5a. Expire the in-flight block if its deadline has passed.
            # This prevents expired blocks from occupying the transmission
            # slot indefinitely (§4.3 accounting identity).  This check runs
            # even when the link is unavailable, so that blocks stranded on
            # a severed link still expire and free the slot.
            if inflight.block.deadline <= self._t:
                expired.append(inflight.block)
                self._channels.dequeue(lid, inflight.block.size_bytes)
                self._in_flight[lid] = None
                # Immediately promote the next queued block, if any.
                self._promote_if_idle(lid)
                continue

            # Skip transmission if the link is unavailable this step.
            if not ls.available:
                continue

            # 5b. Byte budget for this step = rate_bps / 8 * dt (§10.2).
            budget = ls.rate_bps / 8.0 * dt
            inflight.remaining_bytes -= budget
            if inflight.remaining_bytes <= 0.0:
                # Block fully serialised — apply channel loss.
                if self._rng.random() < ls.loss_rate:
                    dropped.append(inflight.block)
                else:
                    delivered.append(inflight.block)
                # Update ChannelManager queue statistics.
                self._channels.dequeue(lid, inflight.block.size_bytes)
                self._in_flight[lid] = None
                # Automatically start the next queued block, if any.
                self._promote_if_idle(lid)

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