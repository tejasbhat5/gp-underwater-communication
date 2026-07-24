"""Frozen interface contract for the UDC research project.

This module defines the stable public API shared by all project components.
After the interface freeze, this file must not be modified without explicit
supervisor approval, as every module depends on these definitions.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from typing import Optional, Protocol


class Priority(IntEnum):
    """Priority levels assigned to data blocks."""

    CRITICAL = 0
    HIGH = 1
    MEDIUM = 2
    LOW = 3


@dataclass(frozen=True)
class LinkState:
    """Immutable snapshot of the current state of a communication link."""

    link_id: str
    rate_bps: float          # 0.0 if the link is unavailable or severed
    latency_ms: float        # Propagation + modem latency
    loss_rate: float
    snr_db: float
    available: bool
    queue_bytes: float
    queue_depth: int


@dataclass(frozen=True)
class Block:
    """Immutable representation of a data block awaiting transmission."""

    block_id: str
    btype: str
    priority: Priority
    size_bytes: float
    creation_time: float
    ttl_s: float


# Sentinel value returned by Controller.decide() to defer transmission.
HOLD = None


class Controller(Protocol):
    """Common interface implemented by every routing controller.

    This protocol allows heuristic, random, GP-based, or future controllers
    to be used interchangeably by the simulation engine.
    """

    def decide(
        self,
        blk: Block,
        states: dict[str, LinkState],
        t: float,
    ) -> Optional[str]:
        """Return a link_id or HOLD (None) to defer transmission."""
        ...

    def score(
        self,
        blk: Block,
        state: LinkState,
        t: float,
    ) -> float:
        """Return the service-order priority score for a block."""
        ...


@dataclass(frozen=True)
class EpisodeResult:
    """Aggregated metrics produced after a simulation episode."""

    # Primary optimization objectives
    weighted_pdr: float
    penalised_latency_ms: float
    critical_pdr: float

    # Diagnostic metrics
    jfi: float
    expiry_rate: float
    overflow_rate: float
    hold_rate: float
    throughput_bps: float
    mean_queue_bytes: float