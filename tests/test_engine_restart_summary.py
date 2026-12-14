"""WP-MN17: the engine logs what a restart restored, once.

pm-engine ships only WARNING and above to pm-log-srv, so the figures of
``system.startup_recovery`` reached operators only through the audit (wp20,
wp21). Every start logs one summary line. It is a WARNING when the start came
inside a trading day (DAY orders restored: the close expires them, so a start
after a close restores none) or when anything was discarded or failed; a
planned start that brings back only GTC orders logs it at INFO.
"""

from __future__ import annotations

import logging
from typing import Any

import pytest

from edumatcher.models.order import Order, OrderType, Side, TIF

from .engine_harness import make_engine

SUMMARY = "engine start (run "


def _order(gateway_id: str = "GW01", tif: TIF = TIF.GTC, symbol: str = "AAPL") -> Order:
    return Order.create(
        symbol=symbol,
        side=Side.BUY,
        order_type=OrderType.LIMIT,
        quantity=10,
        gateway_id=gateway_id,
        tif=tif,
        price_ticks=9000,
    )


def _summaries(
    monkeypatch: Any,
    tmp_path: Any,
    caplog: pytest.LogCaptureFixture,
    orders: list[Order],
) -> list[logging.LogRecord]:
    engine, _pub = make_engine(
        monkeypatch, tmp_path, gtc_orders=orders, sessions_enabled=True, run_seq=4
    )
    with caplog.at_level(logging.INFO, logger="edumatcher.engine.main"):
        engine._restore_gtc()
    return [r for r in caplog.records if r.getMessage().startswith(SUMMARY)]


def test_a_restart_inside_the_trading_day_warns_with_its_figures(
    monkeypatch: Any, tmp_path: Any, caplog: pytest.LogCaptureFixture
) -> None:
    (line,) = _summaries(
        monkeypatch, tmp_path, caplog, [_order(tif=TIF.DAY), _order(tif=TIF.GTC)]
    )
    assert line.levelno == logging.WARNING
    assert line.getMessage() == (
        "engine start (run 4): restored 2 resting order(s), 1 of them DAY; "
        "discarded 0 stale DAY and 0 unconfigured; 0 failed; "
        "rebuilt 0 quote(s), restored 0 combo(s)"
    )


def test_a_start_that_brings_back_only_gtc_orders_is_info(
    monkeypatch: Any, tmp_path: Any, caplog: pytest.LogCaptureFixture
) -> None:
    (line,) = _summaries(monkeypatch, tmp_path, caplog, [_order(tif=TIF.GTC)])
    assert line.levelno == logging.INFO


def test_a_discarded_order_warns(
    monkeypatch: Any, tmp_path: Any, caplog: pytest.LogCaptureFixture
) -> None:
    (line,) = _summaries(
        monkeypatch, tmp_path, caplog, [_order(gateway_id="GONE", tif=TIF.GTC)]
    )
    assert line.levelno == logging.WARNING
    assert "discarded 0 stale DAY and 1 unconfigured" in line.getMessage()
