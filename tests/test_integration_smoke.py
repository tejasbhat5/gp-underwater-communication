"""Integration smoke test for Student A modules: channel, traffic, scenarios, network."""
from src.udc.contract import Block, Controller, LinkState
from src.udc.network import Network


class StubController:
    """Minimal controller that always routes to the first available link."""

    def decide(self, blk: Block, states: dict, t: float):
        for lid, ls in states.items():
            if ls.available:
                return lid
        return None  # HOLD

    def score(self, blk: Block, state: LinkState, t: float) -> float:
        return float(blk.priority)


def test_network_init():
    net = Network(seed=42)
    assert set(net.link_ids) == {"fiber", "optical", "acoustic"}
    assert "normal" in net.scenario_names
    print("Network init OK: links =", net.link_ids)


def test_short_episode_normal():
    net = Network(seed=42)
    ctrl = StubController()
    steps = net.run(ctrl, "normal")
    total_delivered = sum(len(s.delivered) for s in steps)
    total_dropped = sum(len(s.dropped) for s in steps)
    total_expired = sum(len(s.expired) for s in steps)
    total_held = sum(len(s.held) for s in steps)
    print(
        f"normal episode: steps={len(steps)} delivered={total_delivered} "
        f"dropped={total_dropped} expired={total_expired} held={total_held}"
    )
    assert len(steps) > 0


def test_cable_severed_fiber_unavailable():
    net = Network(seed=42)
    net.select_scenario("cable_severed")
    net.reset()
    ctrl = StubController()
    s = net.step(ctrl)
    assert s.states["fiber"].available is False
    assert s.states["fiber"].rate_bps == 0.0
    print("cable_severed: fiber unavailable, rate=0 OK")


def test_acoustic_jamming_snr_hit():
    net = Network(seed=42)
    net.select_scenario("acoustic_jamming")
    net.reset()
    ctrl = StubController()
    s = net.step(ctrl)
    # I_jam_db=40 from YAML; snr_jam = max(0, ~15 - 40) = 0
    assert s.states["acoustic"].snr_db == 0.0
    print(f"acoustic_jamming: acoustic snr={s.states['acoustic'].snr_db} OK")


def test_traffic_generates_blocks():
    from src.udc.traffic import TrafficGenerator
    import yaml
    with open("config/default.yaml") as f:
        cfg = yaml.safe_load(f)
    # pyrefly: ignore [missing-import]
    import numpy as np 
    rng = np.random.default_rng(0)
    tg = TrafficGenerator(cfg["traffic"], rng)
    blocks = tg.generate_for_interval(0.0, 10.0)
    print(f"traffic: {len(blocks)} blocks in 10s")
    assert len(blocks) > 0
    for b in blocks:
        assert b.size_bytes > 0
        assert b.deadline > b.arrival_time


if __name__ == "__main__":
    test_network_init()
    test_short_episode_normal()
    test_cable_severed_fiber_unavailable()
    test_acoustic_jamming_snr_hit()
    test_traffic_generates_blocks()
    print("\nAll integration smoke tests passed.")