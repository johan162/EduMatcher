"""The simulation marker (design §4.4, AG27).

Scenario bots exist only to test and teach surveillance: a run refuses an
engine configuration that does not say ``simulation: true``. The key is an
engine config key (``EngineConfig.simulation``), so every trail's
``system.startup`` records whether its session was a simulation.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


class NotASimulation(RuntimeError):
    """The configuration is not marked as a simulation."""


def require_simulation(raw: Mapping[str, Any], source: str = "the engine configuration") -> None:  # fmt: skip
    if raw.get("simulation") is not True:
        raise NotASimulation(
            f"{source} does not say `simulation: true`: scenario bots run only "
            "in a deployment marked as a simulation"
        )
