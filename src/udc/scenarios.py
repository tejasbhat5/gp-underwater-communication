"""Scenario definitions for the UDC project (Student A).

Implements every scenario defined in the methodology (§8) and the YAML
``scenarios`` section.  Each scenario exposes the global degradation knob
``D`` and failure-event flags consumed by :class:`udc.channel.ChannelManager`.

Scenarios only *describe* the environment; they contain no GP logic, no
channel equations, and no routing decisions.

References: §8 (scenarios), §5 (degradation/jamming), §2.3 (load analysis).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Scenario:
    """Immutable description of one simulation scenario (§8).

    Attributes
    ----------
    name : str
        Canonical scenario key (e.g. ``"normal"``, ``"cable_severed"``).
    D : float
        Global degradation knob in ``[0, 1]`` (§5/§8).
    fiber_severed : bool
        If True, the fibre shore uplink is severed at t=0 (§8).
    jamming_active : bool
        If True, acoustic jamming is active (§5/§8).
    acoustic_snr_degradation : float
        Fraction of base acoustic SNR to remove, in ``[0, 1]`` (§8).
    i_jam_db : float or None
        Fixed jamming intensity in dB for this scenario.  If None and
        jamming is active, ``ChannelManager`` draws uniformly from
        ``[I_jam_db_min, I_jam_db_max]``.  A scenario-level value overrides
        the random range (§8 / YAML note).
    training : bool
        True for scenarios the GP sees during evolution; False for held-out
        scenarios (§8).
    """

    name: str
    D: float
    fiber_severed: bool
    jamming_active: bool
    acoustic_snr_degradation: float
    i_jam_db: float | None
    training: bool


# Scenarios marked as training (§8).  The remaining are held-out.
_TRAINING_SCENARIOS = frozenset({"normal", "cable_severed", "acoustic_degraded"})


class ScenarioRegistry:
    """Loads and serves scenario definitions from the YAML config.

    The registry is a thin read-only wrapper around the ``scenarios`` section
    of ``config/default.yaml``.  It normalises the raw dict into immutable
    :class:`Scenario` records and provides lookup by name.
    """

    def __init__(self, scenarios_cfg: dict) -> None:
        """Build the registry from the parsed YAML ``scenarios`` section.

        Args:
            scenarios_cfg: The ``scenarios`` section of
                ``config/default.yaml``.
        """
        self._scenarios: dict[str, Scenario] = {}
        for name, cfg in scenarios_cfg.items():
            # i_jam_db is optional; absent => None (random draw in channel).
            i_jam = cfg.get("i_jam_db")
            self._scenarios[name] = Scenario(
                name=name,
                D=float(cfg["D"]),
                fiber_severed=bool(cfg["fiber_severed"]),
                jamming_active=bool(cfg["jamming_active"]),
                acoustic_snr_degradation=float(cfg["acoustic_snr_degradation"]),
                i_jam_db=float(i_jam) if i_jam is not None else None,
                training=name in _TRAINING_SCENARIOS,
            )
        logger.debug(
            "ScenarioRegistry loaded %d scenarios: %s",
            len(self._scenarios), list(self._scenarios),
        )

    @property
    def names(self) -> list[str]:
        """All scenario names in insertion order."""
        return list(self._scenarios)

    def get(self, name: str) -> Scenario:
        """Return the :class:`Scenario` named ``name``.

        Raises:
            KeyError: If the scenario is not defined.
        """
        try:
            return self._scenarios[name]
        except KeyError:
            available = ", ".join(self._scenarios)
            raise KeyError(
                f"Unknown scenario {name!r}. Available: {available}"
            ) from None

    def training_names(self) -> list[str]:
        """Names of training scenarios (GP sees these during evolution)."""
        return [n for n, s in self._scenarios.items() if s.training]

    def held_out_names(self) -> list[str]:
        """Names of held-out scenarios (GP never sees these)."""
        return [n for n, s in self._scenarios.items() if not s.training]