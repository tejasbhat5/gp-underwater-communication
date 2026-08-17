"""Run simulation episodes and compute the Methodology section 6.2 outputs."""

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
    unweighted_pdr,
    weighted_pdr,
)
from .network import Network


@dataclass(frozen=True)
class EpisodeResult:
    """Objective values followed by diagnostic-only values."""

    weighted_pdr: float
    unweighted_pdr: float
    penalised_latency_ms: float
    critical_pdr: float
    jfi: float
    expiry_rate: float
    overflow_rate: float
    hold_rate: float
    throughput_bps: float
    mean_queue_bytes: float


class EpisodeRunner:
    """Run one deterministic-seed episode and aggregate its block outcomes."""

    def __init__(self, config_path: str = "config/default.yaml"):
        self.config_path = config_path

    def run_episode(
        self,
        controller: Controller,
        scenario_name: str,
        seed: int,
    ) -> Tuple[EpisodeResult, List[BlockRecord]]:
        net = Network(config_path=self.config_path, seed=seed)
        states = net.run(controller, scenario_name)

        generated: dict[str, Block] = {}
        delivered: dict[str, tuple[Block, float]] = {}
        dropped_channel: dict[str, Block] = {}
        dropped_overflow: dict[str, Block] = {}
        expired: dict[str, Block] = {}
        residual: dict[str, Block] = {}
        held_count = 0
        bytes_delivered = 0
        queue_bytes_samples: list[float] = []
        allocations: dict[str, float] = {lid: 0.0 for lid in net.link_ids}

        def add_once(bucket: dict[str, Block], block: Block, label: str) -> None:
            assert block.block_id not in bucket, (
                f"Block {block.block_id} recorded twice as {label}"
            )
            bucket[block.block_id] = block

        for state in states:
            for block in state.generated:
                add_once(generated, block, "generated")
            queue_bytes_samples.extend(
                link_state.queue_bytes for link_state in state.states.values()
            )
            for block in state.delivered:
                assert block.block_id not in delivered, (
                    f"Block {block.block_id} delivered twice"
                )
                delivered[block.block_id] = (
                    block,
                    state.t - block.arrival_time,
                )
                bytes_delivered += block.size_bytes
            for block in state.dropped_channel:
                add_once(dropped_channel, block, "dropped_channel")
            for block in state.dropped_overflow:
                add_once(dropped_overflow, block, "dropped_overflow")
            for block in state.expired:
                add_once(expired, block, "expired")
            held_count += len(state.held)
            for block in state.residual:
                add_once(residual, block, "residual")

        outcomes = {
            "delivered": set(delivered),
            "dropped_channel": set(dropped_channel),
            "dropped_overflow": set(dropped_overflow),
            "expired": set(expired),
            "residual": set(residual),
        }
        names = list(outcomes)
        for index, name in enumerate(names):
            for other in names[index + 1:]:
                overlap = outcomes[name] & outcomes[other]
                assert not overlap, (
                    f"Blocks appear in both {name} and {other}: "
                    f"{sorted(overlap)}"
                )

        generated_ids = set(generated)
        accounted_ids = set().union(*outcomes.values())
        assert generated_ids == accounted_ids, (
            "Accounting identity failed by block identity: "
            f"missing={sorted(generated_ids - accounted_ids)}, "
            f"unknown={sorted(accounted_ids - generated_ids)}"
        )

        assert accounting_identity_holds(
            generated=len(generated),
            delivered=len(delivered),
            dropped_channel=len(dropped_channel),
            dropped_overflow=len(dropped_overflow),
            expired=len(expired),
            residual_at_end=len(residual),
        ), (
            "Accounting identity failed by count: "
            f"generated={len(generated)}, delivered={len(delivered)}, "
            f"channel={len(dropped_channel)}, "
            f"overflow={len(dropped_overflow)}, expired={len(expired)}, "
            f"residual={len(residual)}"
        )

        block_records: list[BlockRecord] = []
        for block_id, block in generated.items():
            delivered_record = delivered.get(block_id)
            block_records.append(
                BlockRecord(
                    priority=int(block.priority),
                    delivered=delivered_record is not None,
                    latency_ms=(
                        delivered_record[1] * 1000.0
                        if delivered_record is not None
                        else 0.0
                    ),
                    ttl_ms=block.ttl_s * 1000.0,
                )
            )

        duration = states[-1].t if states else 0.0
        generated_count = len(generated)
        result = EpisodeResult(
            weighted_pdr=weighted_pdr(block_records),
            unweighted_pdr=unweighted_pdr(block_records),
            penalised_latency_ms=penalised_latency(block_records),
            critical_pdr=critical_pdr(block_records),
            jfi=jains_fairness_index(list(allocations.values())),
            expiry_rate=(
                len(expired) / generated_count if generated_count else 0.0
            ),
            overflow_rate=(
                len(dropped_overflow) / generated_count
                if generated_count else 0.0
            ),
            hold_rate=(held_count / generated_count if generated_count else 0.0),
            throughput_bps=(
                bytes_delivered * 8.0 / duration if duration > 0 else 0.0
            ),
            mean_queue_bytes=(
                sum(queue_bytes_samples) / len(queue_bytes_samples)
                if queue_bytes_samples else 0.0
            ),
        )
        return result, block_records
