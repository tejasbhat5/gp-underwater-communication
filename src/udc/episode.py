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
        dropped_channel_count = 0
        dropped_overflow_count = 0
        expired_count = 0
        held_count = 0
        bytes_delivered = 0
        queue_bytes_samples: List[float] = []
        allocations: dict[str, float] = {lid: 0.0 for lid in net.link_ids}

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
                dropped_channel_count += 1
            for blk in state.expired:
                all_generated.add(blk.block_id)
                expired_count += 1
            for blk in state.held:
                all_generated.add(blk.block_id)
                held_count += 1

        delivered_ids = {b.block_id for b, _ in delivered_blocks}
        delivered_map = {b.block_id: (b, lat) for b, lat in delivered_blocks}

        # Build BlockRecords
        # Residual at end: generated blocks that were not delivered, expired, or dropped_channel
        # Note: blocks still in queue/backlog at end of episode count as residual_at_end.
        block_records: List[BlockRecord] = []

        # We construct block records for all delivered blocks and all undelivered blocks
        # We need the full collection of blocks
        # Reconstruct all generated blocks:
        # Delivered blocks
        for b, lat in delivered_blocks:
            block_records.append(
                BlockRecord(
                    priority=int(b.priority),
                    delivered=True,
                    latency_ms=lat * 1000.0,  # convert s to ms
                    ttl_ms=b.ttl_s * 1000.0,
                )
            )

        # Non-delivered blocks
        # For non-delivered blocks, we retrieve their records from expired/dropped/pending states
        non_delivered_blocks: set[Block] = set()
        for state in states:
            for blk in state.expired:
                if blk.block_id not in delivered_ids:
                    non_delivered_blocks.add(blk)
            for blk in state.dropped:
                if blk.block_id not in delivered_ids:
                    non_delivered_blocks.add(blk)
            for blk in state.pending:
                if blk.block_id not in delivered_ids:
                    non_delivered_blocks.add(blk)

        for b in non_delivered_blocks:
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
        expiry_rate = expired_count / n_gen if n_gen > 0 else 0.0
        overflow_rate = dropped_overflow_count / n_gen if n_gen > 0 else 0.0
        hold_rate = held_count / n_gen if n_gen > 0 else 0.0
        mean_qb = sum(queue_bytes_samples) / len(queue_bytes_samples) if queue_bytes_samples else 0.0

        jfi = jains_fairness_index(list(allocations.values())) if allocations else 1.0

        # Assert accounting identity
        residual_at_end = n_gen - n_del - dropped_channel_count - dropped_overflow_count - expired_count
        assert accounting_identity_holds(
            generated=n_gen,
            delivered=n_del,
            dropped_channel=dropped_channel_count,
            dropped_overflow=dropped_overflow_count,
            expired=expired_count,
            residual_at_end=max(0, residual_at_end),
        ), f"Accounting identity failed: gen={n_gen}, del={n_del}, residual={residual_at_end}"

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
