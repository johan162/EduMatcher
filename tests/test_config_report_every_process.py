"""Every process that reads the compiled configuration reports which one it
runs, and warns when its source changed since (Config Loading review
2026-12, C4): the staleness warning must not depend on which process's log
the operator reads."""

from __future__ import annotations

import importlib
import sys
from types import SimpleNamespace

import pytest


class _Reported(Exception):
    pass


def _report() -> None:
    raise _Reported


MAINS = [
    ("edumatcher.stats.main", ["pm-stats"]),
    ("edumatcher.clearing.main", ["pm-clearing"]),
    ("edumatcher.scheduler.main", ["pm-scheduler"]),
    ("edumatcher.mm_bot.main", ["pm-mm-bot", "--symbols", "AAPL"]),
    ("edumatcher.market_sim.main", ["pm-market-sim"]),
    ("edumatcher.api_gateway.main", ["pm-api-gwy"]),
    ("edumatcher.audit.main", ["pm-audit"]),
]


@pytest.mark.parametrize("module, argv", MAINS, ids=[m for m, _ in MAINS])
def test_the_process_reports_its_deployment_at_start(
    monkeypatch: pytest.MonkeyPatch, module: str, argv: list[str]
) -> None:
    monkeypatch.setattr("edumatcher.config_artifact.report_deployment", _report)
    monkeypatch.setattr(sys, "argv", argv)
    # pm-market-sim needs the engine's symbols before it configures logging.
    monkeypatch.setattr(
        "edumatcher.market_sim.main.load_compiled_config",
        lambda: SimpleNamespace(engine=SimpleNamespace(symbols={})),
    )
    main = importlib.import_module(module).main

    with pytest.raises(_Reported):
        main()
