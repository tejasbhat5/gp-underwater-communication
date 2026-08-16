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

Per-link queues are ordered by ``Controller.score()`` (higher score = earlier
service), not FIFO.  When scores are equal, insertion order is preserved
(stable sort).

References: §2.1, §2.2, §4.3, §5, §8, §10.2.
"""

from __future__ import annotations

import bisect
import logging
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
        Blocks still in the *backlog* — i.e. blocks that have arrived but
        have not yet been routed to a link (the controller may HOLD them or
        they may be waiting for the next routing pass).  This does NOT
        include blocks already accepted into a per-link queue.
    delivered : list[Block]
        Blocks fully serialised and delivered this step.
    dropped : list[Block]
        Blocks dropped this step (channel loss or queue overflow).
    expired : list[Block]
        Blocks whose deadline passed before delivery this step (includes
        backlog blocks, queued blocks, and in-flight blocks that expired
        mid-transmission).
    held : list[Block]
        Blocks the controller chose to defer (HOLD) this step.
    residual : list[Block]
        Blocks still in the system at the end of an episode — i.e. blocks
        waiting in per-link queues, in-flight, or in the backlog when the
        final step completes.  Populated only on the last step of an
        episode; empty on all intermediate steps.  This ensures the §4.3
        accounting identity closes exactly:

            generated = delivered + dropped + expired + residual
    """

    t: float
    states: dict[str, LinkState]
    pending: list[Block] = field(default_factory=list)
    generated: list[Block] = field(default_factory=list)
    delivered: list[Block] = field(default_factory=list)
    dropped: list[Block] = field(default_factory=list)
    dropped_channel: list[Block] = field(default_factory=list)
    dropped_overflow: list[Block] = field(default_factory=list)
    expired: list[Block] = field(default_factory=list)
    held: list[Block] = field(default_factory=list)
    residual: list[Block] = field(default_factory=list)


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


@dataclass
class _InTransit:
    """A serialised block waiting for propagation/modem delay to elapse."""

    block: Block
    delivery_time: float
    lost: bool


# ---------------------------------------------------------------------------
# Priority-ordered queue entry
# ---------------------------------------------------------------------------


@dataclass
class _QueueEntry:
    """A block waiting in a per-link priority queue.

    The queue is kept sorted by descending score so that the highest score
    is served first and ties are broken by insertion order (stable).

    Attributes
    ----------
    block : Block
        The queued block.
    score : float
        Controller-assigned service-order score (higher = earlier service).
    seq : int
        Monotonic insertion counter for stable tie-breaking.
    """

    block: Block
    score: float
    seq: int

    def __lt__(self, other: _QueueEntry) -> bool:
        """Order by descending score, then insertion sequence (stable)."""
        if self.score != other.score:
            return self.score > other.score
        return self.seq < other.seq


# ---------------------------------------------------------------------------
# Network
# ---------------------------------------------------------------------------

class Network:
    """Top-level simulation coordinator.

    Owns the channel manager, traffic generator, and scenario registry, and
    drives the discrete-time loop.  The GP controller is injected via the
    :class:`udc.contract.Controller` protocol; ``Network`` never imports or
    instantiates a concrete controller.

    Each link has a priority-ordered transmission queue (``list[_QueueEntry]``
    kept sorted by ``Controller.score()``) plus at most one in-flight block.
    When a block is accepted onto a link, ``Controller.score()`` is called
    and the block is inserted in score order.  When the link is idle the
    highest-priority (highest-score) entry is promoted to in-flight.  When an
    in-flight block finishes, the next queued entry (if any) is automatically
    promoted, so queued blocks are never lost after the first transmission.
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

        # Per-link priority-ordered transmission queue (list[_QueueEntry]).
        # Kept sorted so that index 0 is always the next block to serve.
        self._link_queues: dict[str, list[_QueueEntry]] = {
            lid: [] for lid in self._channels.link_ids
        }
        # Per-link in-flight block (one at a time per link, §10.2).
        self._in_flight: dict[str, Optional[_InFlight]] = {
            lid: None for lid in self._channels.link_ids
        }
        self._in_transit: list[_InTransit] = []

        # Backlog of blocks awaiting a routing decision, ordered by arrival.
        self._backlog: list[Block] = []

        # Monotonic insertion counter for stable queue ordering.
        self._seq_counter = 0

        self._t: float = 0.0
        self._scenario: Optional[Scenario] = None
        self._step_index = 0
        self._n_steps = 0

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
        per-link priority queues, in-flight blocks, the backlog, and the
        insertion counter.  Base link parameters and the RNG state are
        preserved.
        """
        self._t = 0.0
        self._backlog.clear()
        self._channels.reset()
        for lid in self._channels.link_ids:
            self._link_queues[lid].clear()
            self._in_flight[lid] = None
        self._in_transit.clear()
        self._seq_counter = 0
        self._step_index = 0
        logger.debug("Network reset to t=0")

    def _insert_sorted(
        self, link_id: str, blk: Block, score: float
    ) -> None:
        """Insert ``blk`` into ``link_id``'s queue in priority order.

        Uses :func:`bisect.insort` on the sorted ``list[_QueueEntry]`` so
        that index 0 is always the highest-priority (highest-score) block.
        Ties are broken by the monotonic ``seq`` counter (stable ordering).
        """
        entry = _QueueEntry(block=blk, score=score, seq=self._seq_counter)
        self._seq_counter += 1
        bisect.insort(self._link_queues[link_id], entry)

    def _promote_if_idle(self, link_id: str) -> None:
        """Promote the highest-priority queued block to in-flight if idle.

        Called after a successful enqueue and after an in-flight block
        finishes, so that queued blocks are never stranded once the link
        becomes idle.  The block with the highest score (highest priority)
        is always promoted first.
        """
        if self._in_flight[link_id] is not None:
            return
        q = self._link_queues[link_id]
        if q:
            entry = q.pop(0)  # index 0 == highest score == highest priority

            # Queue normally stores scored entries, but allow direct Block insertion
            # for testing/manual injection.
            block = entry.block if hasattr(entry, "block") else entry

            self._in_flight[link_id] = _InFlight(
                block=block,
                remaining_bytes=float(block.size_bytes)
    )

    def step(self, controller: Controller) -> SimulationState:
        """Advance the simulation by one timestep.

        Order of operations per step (§10.2):
        1. Generate new arrivals for ``[t, t + dt)``.
        2. Update channel states (degradation + noise + scenario effects).
        3. Expire blocks in the backlog whose deadline has passed.
        4. Route backlog blocks via ``controller.decide()``; enqueue (using
           ``controller.score()`` for priority ordering) or HOLD.
        5. Expire queued blocks whose deadline has passed, then service
           in-flight blocks using the byte budget; promote the next queued
           block when transmission completes.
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
        dropped_channel: list[Block] = []
        dropped_overflow: list[Block] = []
        expired: list[Block] = []
        held: list[Block] = []
        residual: list[Block] = []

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
                dropped_overflow.append(blk)
                continue
            # Enqueued successfully — compute the controller's service-order
            # score and insert into the priority-ordered queue.
            score = controller.score(blk, ls, self._t)
            self._insert_sorted(decision, blk, score)
            # Promote to in-flight if the link is idle.
            self._promote_if_idle(decision)
            # Block leaves the backlog (it is now queued or in-flight).
        self._backlog = remaining

        # 5. Service in-flight blocks (byte-budget serialisation, §10.2).
        for lid in self._channels.link_ids:
            ls = states[lid]

            # 5a. Expire queued blocks whose deadline has passed.
            # Remove them from the priority queue and update ChannelManager
            # queue statistics so queue_bytes/queue_depth never include
            # expired blocks.
            q = self._link_queues[lid]
            survivors: list[_QueueEntry] = []
            for entry in q:
                if entry.block.deadline <= self._t:
                    expired.append(entry.block)
                    self._channels.dequeue(lid, entry.block.size_bytes)
                else:
                    survivors.append(entry)
            self._link_queues[lid] = survivors

            # 5b. Check the in-flight block for expiry.
            inflight = self._in_flight[lid]
            if inflight is not None:
                # Expire the in-flight block if its deadline has passed.
                # This prevents expired blocks from occupying the transmission
                # slot indefinitely (§4.3 accounting identity).  This check
                # runs even when the link is unavailable, so that blocks
                # stranded on a severed link still expire and free the slot.
                if inflight.block.deadline <= self._t:
                    expired.append(inflight.block)
                    self._channels.dequeue(lid, inflight.block.size_bytes)
                    self._in_flight[lid] = None
                    # Immediately promote the next queued block, if any.
                    self._promote_if_idle(lid)
                    inflight = None

            # 5c. Skip transmission if the link is unavailable this step.
            if not ls.available:
                continue

            # 5d. Byte budget for this step = rate_bps / 8 * dt (§10.2).
            # Use a while loop so that leftover bandwidth from a completed
            # block carries over to the next queued block.  Without this,
            # high-rate links (e.g. fiber at 200 Mbps) waste most of their
            # budget when small blocks finish mid-step.
            rate_bytes_s = ls.rate_bps / 8.0
            remaining_step = dt
            elapsed = 0.0
            while remaining_step > 0.0 and rate_bytes_s > 0.0:
                inflight = self._in_flight[lid]
                if inflight is None:
                    break
                time_needed = inflight.remaining_bytes / rate_bytes_s
                if time_needed <= remaining_step:
                    completion_time = self._t + elapsed + time_needed
                    remaining_step -= time_needed
                    elapsed += time_needed
                    # Block fully serialised — carry over surplus budget.
                    self._in_transit.append(
                        _InTransit(
                            block=inflight.block,
                            delivery_time=completion_time + ls.latency_ms / 1000.0,
                            lost=bool(self._rng.random() < ls.loss_rate),
                        )
                    )
                    # Update ChannelManager queue statistics.
                    self._channels.dequeue(lid, inflight.block.size_bytes)
                    self._in_flight[lid] = None
                    # Promote the next queued block so it can absorb
                    # the remaining budget in the next iteration.
                    self._promote_if_idle(lid)
                else:
                    # Block still transmitting — budget fully consumed.
                    inflight.remaining_bytes -= rate_bytes_s * remaining_step
                    elapsed += remaining_step
                    remaining_step = 0.0
                    break

        # Resolve propagation/modem transit events reached this step. A block
        # whose deadline precedes physical arrival expires before any channel
        # loss is reported.
        still_in_transit: list[_InTransit] = []
        for transit in self._in_transit:
            event_time = min(transit.delivery_time, transit.block.deadline)
            if event_time > t_end:
                still_in_transit.append(transit)
            elif transit.block.deadline < transit.delivery_time:
                expired.append(transit.block)
            elif transit.lost:
                dropped.append(transit.block)
                dropped_channel.append(transit.block)
            else:
                delivered.append(transit.block)
        self._in_transit = still_in_transit

        # 6. Advance time.
        self._t = t_end
        self._step_index += 1

        # 7. End-of-episode residual accounting (§4.3).
        # On the final step, expose blocks still in the system as residual
        # so the accounting identity closes exactly:
        #   generated = delivered + dropped + expired + residual
        is_last_step = self._step_index >= self._n_steps
        if is_last_step:
            for lid in self._channels.link_ids:
                for entry in self._link_queues[lid]:
                    residual.append(entry.block)
                inflight = self._in_flight[lid]
                if inflight is not None:
                    residual.append(inflight.block)
            residual.extend(transit.block for transit in self._in_transit)
            residual.extend(self._backlog)

        return SimulationState(
            t=self._t,
            states=states,
            pending=list(self._backlog),
            generated=list(new_blocks),
            delivered=delivered,
            dropped=dropped,
            dropped_channel=dropped_channel,
            dropped_overflow=dropped_overflow,
            expired=expired,
            held=held,
            residual=residual,
        )

    def run(self, controller: Controller, scenario_name: str) -> list[SimulationState]:
        """Run a full episode for the given scenario.

        Args:
            controller: An object satisfying the :class:`Controller` protocol.
            scenario_name: Scenario key to run.

        Returns:
            List of per-step :class:`SimulationState` records.  The final
            step's ``residual`` field contains all blocks still in the
            system at episode end (§4.3 accounting identity).
        """
        self.select_scenario(scenario_name)
        self.reset()
        self._n_steps = int(round(self._episode_duration_s / self._timestep_s))
        steps: list[SimulationState] = []
        for _ in range(self._n_steps):
            steps.append(self.step(controller))
        logger.info(
            "Episode complete: scenario=%s, steps=%d",
            scenario_name, len(steps),
        )
        return steps
