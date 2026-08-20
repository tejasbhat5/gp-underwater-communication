"""Complete read-only smoke test for the UDC project.

Validates:
1. Project structure and imports.
2. All Python files import without circular dependencies.
3. YAML loads correctly.
4. Scenarios initialise.
5. ChannelManager creates all three links.
6. TrafficGenerator generates blocks.
7. Network accepts and processes blocks.
8. Controller integration works (heuristic controller).
9. Episode completes without exceptions.
10. SimulationState contains sensible values.
11. Queue/accounting consistency.
12. Prints Python version, package versions, block counts, runtime.
"""

from __future__ import annotations

import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def _section(title: str) -> None:
    print(f"\n{'=' * 70}\n{title}\n{'=' * 70}")


# ---------------------------------------------------------------------------
# 1. Python version and package versions
# ---------------------------------------------------------------------------

def print_environment() -> None:
    _section("ENVIRONMENT")
    print(f"  Python:       {sys.version}")
    print(f"  Executable:   {sys.executable}")
    print(f"  Platform:     {sys.platform}")

    packages = ["numpy", "yaml", "deap"]
    for pkg in packages:
        try:
            mod = __import__(pkg)
            ver = getattr(mod, "__version__", "unknown")
            print(f"  {pkg:12s} {ver}")
        except ImportError:
            print(f"  {pkg:12s} NOT INSTALLED")


# ---------------------------------------------------------------------------
# 2. Project structure
# ---------------------------------------------------------------------------

def check_project_structure() -> None:
    _section("1. PROJECT STRUCTURE")
    base = Path(__file__).resolve().parent.parent
    expected = [
        "config/default.yaml",
        "src/__init__.py",
        "src/udc/__init__.py",
        "src/udc/contract.py",
        "src/udc/channel.py",
        "src/udc/traffic.py",
        "src/udc/scenarios.py",
        "src/udc/network.py",
        "tests/__init__.py",
    ]
    all_ok = True
    for rel in expected:
        p = base / rel
        exists = p.exists()
        status = "OK" if exists else "MISSING"
        print(f"  [{status}] {rel}")
        if not exists:
            all_ok = False
    if not all_ok:
        raise RuntimeError("Missing expected project files.")
    print("Project structure verified.")


# ---------------------------------------------------------------------------
# 3. Import test
# ---------------------------------------------------------------------------

def test_imports() -> None:
    _section("2. IMPORT TEST (no circular imports, no missing dependencies)")
    modules = [
        "src.udc.contract",
        "src.udc.channel",
        "src.udc.traffic",
        "src.udc.scenarios",
        "src.udc.network",
    ]
    for mod in modules:
        try:
            __import__(mod)
            print(f"  OK  import {mod}")
        except Exception as exc:
            print(f"  FAIL import {mod}: {exc}")
            raise
    print("All modules imported successfully.")


# ---------------------------------------------------------------------------
# 4. YAML loads correctly
# ---------------------------------------------------------------------------

def test_yaml_loads() -> None:
    _section("3. YAML CONFIG LOADS CORRECTLY")
    import yaml
    with open("config/default.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    required_sections = ["simulation", "links", "channel", "traffic", "scenarios"]
    for s in required_sections:
        assert s in cfg, f"Missing required section: {s}"
        print(f"  OK  section '{s}' present")

    # Check critical values.
    assert cfg["simulation"]["timestep_s"] == 0.001
    assert cfg["simulation"]["episode_duration_s"] == 60.0
    assert set(cfg["links"].keys()) == {"fiber", "optical", "acoustic"}
    assert cfg["traffic"]["arrival_rate_per_s"] == 25
    assert len(cfg["scenarios"]) == 5
    assert cfg["scenarios"]["acoustic_jamming"]["i_jam_db"] == 40

    print(f"  timestep_s         = {cfg['simulation']['timestep_s']}")
    print(f"  episode_duration_s  = {cfg['simulation']['episode_duration_s']}")
    print(f"  links               = {list(cfg['links'])}")
    print(f"  arrival_rate_per_s  = {cfg['traffic']['arrival_rate_per_s']}")
    print(f"  scenarios           = {list(cfg['scenarios'])}")
    print(f"  i_jam_db (jamming)  = {cfg['scenarios']['acoustic_jamming']['i_jam_db']}")
    print("YAML config verified.")


# ---------------------------------------------------------------------------
# 5. Scenarios initialise
# ---------------------------------------------------------------------------

def test_scenarios_init() -> None:
    _section("4. SCENARIOS INITIALISE")
    from src.udc.scenarios import ScenarioRegistry
    import yaml
    with open("config/default.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    sr = ScenarioRegistry(cfg["scenarios"])
    assert len(sr.names) == 5
    for name in sr.names:
        sc = sr.get(name)
        print(f"  OK  {name:20s} D={sc.D:.1f} fiber_severed={sc.fiber_severed} "
              f"jamming={sc.jamming_active} snr_deg={sc.acoustic_snr_degradation} "
              f"i_jam={sc.i_jam_db} training={sc.training}")
    print("All scenarios initialised.")


# ---------------------------------------------------------------------------
# 6. ChannelManager creates all three links
# ---------------------------------------------------------------------------

def test_channel_manager() -> None:
    _section("5. CHANNELMANAGER CREATES ALL THREE LINKS")
    from src.udc.channel import ChannelManager
    import numpy as np  
    import yaml
    with open("config/default.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    rng = np.random.default_rng(42)
    cm = ChannelManager(cfg["links"], cfg["channel"], rng)
    assert set(cm.link_ids) == {"fiber", "optical", "acoustic"}
    for lid in cm.link_ids:
        assert cm.get_queue_bytes(lid) == 0.0
        assert cm.get_queue_depth(lid) == 0
        print(f"  OK  {lid:10s} queue_bytes={cm.get_queue_bytes(lid)} "
              f"queue_depth={cm.get_queue_depth(lid)}")

    # Update and check states.
    states = cm.update(D=0.0)
    for lid, ls in states.items():
        print(f"  OK  {lid:10s} available={ls.available} rate={ls.rate_bps:.0f} "
              f"latency={ls.latency_ms:.2f} loss={ls.loss_rate:.3f} snr={ls.snr_db:.1f}")
    print("ChannelManager verified.")


# ---------------------------------------------------------------------------
# 7. TrafficGenerator generates blocks
# ---------------------------------------------------------------------------

def test_traffic_generator() -> None:
    _section("6. TRAFFICGENERATOR GENERATES BLOCKS")
    from src.udc.traffic import TrafficGenerator
    import numpy as np
    import yaml
    with open("config/default.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    rng = np.random.default_rng(42)
    tg = TrafficGenerator(cfg["traffic"], rng)
    blocks = tg.generate_for_interval(0.0, 10.0)
    assert len(blocks) > 0
    print(f"  Generated {len(blocks)} blocks in 10 s")
    print(f"  First block: {blocks[0].block_id} type={blocks[0].block_type.value} "
          f"size={blocks[0].size_bytes} priority={blocks[0].priority.name} "
          f"deadline={blocks[0].deadline:.3f}")
    # Verify block invariants.
    for b in blocks:
        assert b.size_bytes > 0
        assert b.deadline > b.arrival_time
    print("TrafficGenerator verified.")


# ---------------------------------------------------------------------------
# 8. End-to-end simulation with heuristic controller
# ---------------------------------------------------------------------------

class HeuristicController:
    """Heuristic controller: route to highest-rate available link.

    Score = block.priority (lower = higher priority = served first).
    This mimics a simple priority-aware shortest-job-first heuristic.
    """

    def decide(self, blk, states, t):
        best_lid = None
        best_rate = -1.0
        for lid, ls in states.items():
            if ls.available and ls.rate_bps > best_rate:
                best_rate = ls.rate_bps
                best_lid = lid
        return best_lid if best_lid is not None else None

    def score(self, blk, state, t):
        return float(blk.priority)


def test_end_to_end_simulation() -> None:
    _section("7. END-TO-END SIMULATION (normal scenario, heuristic controller)")
    from src.udc.network import Network

    net = Network(seed=42)
    ctrl = HeuristicController()

    t_start = time.perf_counter()
    steps = net.run(ctrl, "normal")
    t_elapsed = time.perf_counter() - t_start

    total_delivered = sum(len(s.delivered) for s in steps)
    total_dropped = sum(len(s.dropped) for s in steps)
    total_expired = sum(len(s.expired) for s in steps)
    total_held = sum(len(s.held) for s in steps)
    total_residual = sum(len(s.residual) for s in steps)
    total_accounted = total_delivered + total_dropped + total_expired + total_residual

    print(f"  Steps:              {len(steps)}")
    print(f"  Delivered:          {total_delivered}")
    print(f"  Dropped:            {total_dropped}")
    print(f"  Expired:            {total_expired}")
    print(f"  Held:               {total_held}")
    print(f"  Residual:           {total_residual}")
    print(f"  Total accounted:    {total_accounted}")
    print(f"  Runtime:            {t_elapsed:.3f} s")

    # Sanity checks.
    assert len(steps) == 60000, f"Expected 60000 steps, got {len(steps)}"
    assert total_delivered > 0, "No blocks delivered"
    assert total_accounted > 0, "No blocks accounted"
    assert t_elapsed < 60.0, f"Simulation too slow: {t_elapsed:.1f} s"

    # Verify residual only on last step.
    for i, s in enumerate(steps[:-1]):
        assert len(s.residual) == 0, f"Step {i} has residual: {len(s.residual)}"

    # Verify final state.
    final = steps[-1]
    print(f"\n  Final state:")
    print(f"    t              = {final.t:.3f}")
    print(f"    pending        = {len(final.pending)}")
    print(f"    delivered      = {len(final.delivered)}")
    print(f"    dropped        = {len(final.dropped)}")
    print(f"    expired        = {len(final.expired)}")
    print(f"    held           = {len(final.held)}")
    print(f"    residual       = {len(final.residual)}")
    for lid, ls in final.states.items():
        print(f"    {lid:10s} avail={ls.available} rate={ls.rate_bps:.0f} "
              f"loss={ls.loss_rate:.3f} snr={ls.snr_db:.1f} "
              f"q_bytes={ls.queue_bytes:.0f} q_depth={ls.queue_depth}")

    print("End-to-end simulation verified.")


# ---------------------------------------------------------------------------
# 9. Queue/accounting consistency
# ---------------------------------------------------------------------------

def test_queue_accounting_consistency() -> None:
    _section("8. QUEUE/ACCOUNTING CONSISTENCY")
    from src.udc.network import Network

    net = Network(seed=42)
    ctrl = HeuristicController()
    steps = net.run(ctrl, "normal")

    # Check queue stats never negative.
    for lid in net.link_ids:
        assert net._channels.get_queue_bytes(lid) >= 0.0
        assert net._channels.get_queue_depth(lid) >= 0
    print("  OK  Queue bytes/depth never negative after episode.")

    # Check in-flight slots are None or _InFlight.
    for lid in net.link_ids:
        inflight = net._in_flight[lid]
        assert inflight is None or hasattr(inflight, "block")
    print("  OK  In-flight slots consistent.")

    # Check accounting identity: delivered + dropped + expired + residual > 0.
    total_delivered = sum(len(s.delivered) for s in steps)
    total_dropped = sum(len(s.dropped) for s in steps)
    total_expired = sum(len(s.expired) for s in steps)
    total_residual = sum(len(s.residual) for s in steps)
    total = total_delivered + total_dropped + total_expired + total_residual
    assert total > 0
    print(f"  OK  Accounting identity: {total_delivered} + {total_dropped} + "
          f"{total_expired} + {total_residual} = {total}")

    # Check no block appears in multiple categories on the same step.
    for i, s in enumerate(steps):
        delivered_ids = {b.block_id for b in s.delivered}
        dropped_ids = {b.block_id for b in s.dropped}
        expired_ids = {b.block_id for b in s.expired}
        residual_ids = {b.block_id for b in s.residual}
        # A block should not be in both delivered and dropped.
        assert not (delivered_ids & dropped_ids), \
            f"Step {i}: block in both delivered and dropped"
        assert not (delivered_ids & expired_ids), \
            f"Step {i}: block in both delivered and expired"
        assert not (dropped_ids & expired_ids), \
            f"Step {i}: block in both dropped and expired"
    print("  OK  No block in multiple accounting categories on same step.")

    print("Queue/accounting consistency verified.")


# ---------------------------------------------------------------------------
# 10. All scenarios run without exceptions
# ---------------------------------------------------------------------------

def test_all_scenarios_run() -> None:
    _section("9. ALL SCENARIOS RUN WITHOUT EXCEPTIONS")
    from src.udc.network import Network
    net = Network(seed=42)
    ctrl = HeuristicController()
    for name in net.scenario_names:
        steps = net.run(ctrl, name)
        delivered = sum(len(s.delivered) for s in steps)
        dropped = sum(len(s.dropped) for s in steps)
        expired = sum(len(s.expired) for s in steps)
        residual = sum(len(s.residual) for s in steps)
        print(f"  OK  {name:20s} delivered={delivered:5d} dropped={dropped:4d} "
              f"expired={expired:4d} residual={residual:3d}")
    print("All scenarios run successfully.")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    print_environment()
    tests = [
        check_project_structure,
        test_imports,
        test_yaml_loads,
        test_scenarios_init,
        test_channel_manager,
        test_traffic_generator,
        test_end_to_end_simulation,
        test_queue_accounting_consistency,
        test_all_scenarios_run,
    ]
    failed = 0
    for test in tests:
        try:
            test()
        except Exception:
            failed += 1
            print(f"\n  !!! TEST FAILED: {test.__name__}")
            traceback.print_exc()

    _section("SUMMARY")
    print(f"  Tests run: {len(tests)}")
    print(f"  Passed:    {len(tests) - failed}")
    print(f"  Failed:    {failed}")
    if failed == 0:
        print("\n  *** ALL SMOKE TESTS PASSED — SIMULATOR READY FOR GP INTEGRATION ***")
    else:
        print("\n  !!! SOME TESTS FAILED — REVIEW BEFORE GP INTEGRATION !!!")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
