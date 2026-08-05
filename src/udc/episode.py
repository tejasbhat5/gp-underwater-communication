"""episode.py
EpisodeRunner and EpisodeResult data structures (Methodology §4.1).

Runs full simulation episodes with a given controller, scenario, and seed,
aggregates per-block outcome records, verifies the accounting identity,
and computes Section 6.2 objective values.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple

from .contract import Block, Controller
from .metrics import (
    BlockRecord,
    accounting_identity_holds,
    critical_pdr,
    jains_fairness_index,
    penalised_latency,
    weighted_pdr,
)
from .network import Network


@dataclass(frozen=True)
class EpisodeResult:
    # objectives
    weighted_pdr: float
    penalised_latency_ms: float
    critical_pdr: float
    # diagnostics
    jfi: float
    expiry_rate: float
    overflow_rate: float
    hold_rate: float
    throughput_bps: float
    mean_queue_bytes: float


class EpisodeRunner:
    """Helper to run simulation episodes and collect results."""

    def __init__(self, config_path: str = "config/default.yaml"):
        self.config_path = config_path

    def run_episode(
        self,
        controller: Controller,
        scenario_name: str,
        seed: int,
    ) -> Tuple[EpisodeResult, List[BlockRecord]]:
        """Run an episode using the given controller, scenario name, and RNG seed.

        Returns:
            Tuple of (EpisodeResult, List[BlockRecord]).
        """
        net = Network(config_path=self.config_path, seed=seed)
        states = net.run(controller, scenario_name)

        all_generated: set[str] = set()
        delivered_blocks: List[Tuple[Block, float]] = []
        dropped_count = 0
        expired_count = 0
        held_count = 0
        bytes_delivered = 0
        queue_bytes_samples: List[float] = []
        allocations: dict[str, float] = {lid: 0.0 for lid in net.link_ids}

        # Collect the physical residual from the final step.
        # network.py populates state.residual only on the last step;
        # it contains blocks still queued, in-flight, or in the backlog
        # when the episode ends (§4.3 accounting identity).
        residual_blocks: List[Block] = []

        for state in states:
            # Track states and throughput
            for lid, ls in state.states.items():
                queue_bytes_samples.append(ls.queue_bytes)

            for blk in state.pending:
                all_generated.add(blk.block_id)
            for blk in state.delivered:
                all_generated.add(blk.block_id)
                delivered_blocks.append((blk, state.t - blk.arrival_time))
                bytes_delivered += blk.size_bytes
            for blk in state.dropped:
                all_generated.add(blk.block_id)
                dropped_count += 1
            for blk in state.expired:
                all_generated.add(blk.block_id)
                expired_count += 1
            for blk in state.held:
                all_generated.add(blk.block_id)
                held_count += 1
            # Capture residual (only non-empty on the final step)
            for blk in state.residual:
                all_generated.add(blk.block_id)
                residual_blocks.append(blk)

        delivered_ids = {b.block_id for b, _ in delivered_blocks}

        # Build BlockRecords for objective computation.
        # Delivered blocks: use actual latency.
        block_records: List[BlockRecord] = []
        for b, lat in delivered_blocks:
            block_records.append(
                BlockRecord(
                    priority=int(b.priority),
                    delivered=True,
                    latency_ms=lat * 1000.0,  # convert s to ms
                    ttl_ms=b.ttl_s * 1000.0,
                )
            )

        # Non-delivered blocks: expired, dropped, residual, and pending.
        # Use a set keyed by block_id to avoid double-counting blocks that
        # appear in multiple step snapshots (e.g. a pending block shows up
        # every step until it is routed, dropped, or expired).
        non_delivered_blocks: dict[str, Block] = {}
        for state in states:
            for blk in state.expired:
                if blk.block_id not in delivered_ids:
                    non_delivered_blocks[blk.block_id] = blk
            for blk in state.dropped:
                if blk.block_id not in delivered_ids:
                    non_delivered_blocks[blk.block_id] = blk
            for blk in state.pending:
                if blk.block_id not in delivered_ids:
                    non_delivered_blocks[blk.block_id] = blk
        # Also include residual blocks (queued/in-flight at episode end)
        for blk in residual_blocks:
            if blk.block_id not in delivered_ids:
                non_delivered_blocks[blk.block_id] = blk

        for b in non_delivered_blocks.values():
            block_records.append(
                BlockRecord(
                    priority=int(b.priority),
                    delivered=False,
                    latency_ms=0.0,
                    ttl_ms=b.ttl_s * 1000.0,
                )
            )

        w_pdr = weighted_pdr(block_records)
        pen_lat = penalised_latency(block_records)
        crit_pdr = critical_pdr(block_records)

        duration = states[-1].t if states else 60.0
        throughput_bps = (bytes_delivered * 8.0) / duration if duration > 0 else 0.0

        n_gen = len(block_records)
        n_del = len(delivered_ids)
        n_residual = len(residual_blocks)
        expiry_rate = expired_count / n_gen if n_gen > 0 else 0.0
        # network.py merges channel-loss and overflow drops into a single
        # ``dropped`` list (overflow at enqueue time, channel at transmit
        # time).  We report the combined count; the §4.3 identity uses
        # ``dropped`` as a single bucket:
        #   generated = delivered + dropped + expired + residual
        overflow_rate = 0.0  # not separable from channel drops in current sim
        hold_rate = held_count / n_gen if n_gen > 0 else 0.0
        mean_qb = sum(queue_bytes_samples) / len(queue_bytes_samples) if queue_bytes_samples else 0.0

        jfi = jains_fairness_index(list(allocations.values())) if allocations else 1.0

        # Assert accounting identity using the PHYSICAL residual from the
        # simulator, not an algebraic back-calculation.
        assert accounting_identity_holds(
            generated=n_gen,
            delivered=n_del,
            dropped_channel=dropped_count,  # combined channel + overflow
            dropped_overflow=0,             # already included in dropped_count
            expired=expired_count,
            residual_at_end=n_residual,
        ), (
            f"Accounting identity failed: gen={n_gen}, del={n_del}, "
            f"dropped={dropped_count}, expired={expired_count}, "
            f"residual={n_residual}"
        )

        res = EpisodeResult(
            weighted_pdr=w_pdr,
            penalised_latency_ms=pen_lat,
            critical_pdr=crit_pdr,
            jfi=jfi,
            expiry_rate=expiry_rate,
            overflow_rate=overflow_rate,
            hold_rate=hold_rate,
            throughput_bps=throughput_bps,
            mean_queue_bytes=mean_qb,
        )

        return res, block_records
