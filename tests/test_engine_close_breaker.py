"""The close never trips a circuit breaker (decided 2026-12-06).

The closing print can release stops, and a stop's trade far from the
reference used to trip a breaker: the symbol halted, its market maker's
quotes were cancelled, and the closing backstop lifted the halt again in
the same transition (2026-12-06 soak, ILMN). Every trade printed while the
session closes -- the closing uncross and the backstop's uncross -- joins
the reference window but fires no level. Since WP-REL26 (R-D22) those
prints release no stops either (test_engine_close_stops.py).
"""

from __future__ import annotations

from pathlib import Path

import pytest

import edumatcher.engine.main as engine_main
from edumatcher.engine.circuit_breaker import CircuitBreakerConfig, CircuitBreakerLevel
from edumatcher.engine.config_loader import SymbolConfig
from edumatcher.engine.main import Engine
from edumatcher.models.order import OrderType, Side
from tests.engine_harness import (
    SYMBOL,
    FakeSock,
    connect,
    make_engine,
    msgs,
    order_payload,
)

SELLER = "GW01"
BUYER = "GW02"
MIN = 60_000_000_000


def _engine(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> tuple[Engine, FakeSock]:
    monkeypatch.setattr(engine_main, "DATA_DIR", tmp_path)
    cb = CircuitBreakerConfig(
        symbol=SYMBOL, levels=[CircuitBreakerLevel("L1", 0.05, 5 * MIN)]
    )
    engine, pub = make_engine(
        monkeypatch,
        tmp_path,
        gateways=(SELLER, BUYER),
        symbol_configs={
            SYMBOL: SymbolConfig(name=SYMBOL, last_buy_price=100.0, circuit_breaker=cb)
        },
        sessions_enabled=True,
    )
    engine._load_config()
    connect(engine, SELLER, BUYER)
    for state in ("PRE_OPEN", "OPENING_AUCTION", "CONTINUOUS"):
        engine._handle_session_transition({"to_state": state})
    return engine, pub


def _crossing_close_with_a_stop(engine: Engine) -> None:
    """The close prints 10 at 100.00 and releases a buy stop, which lifts
    the ask at 112.00: 12 % from the reference, past L1's 5 %."""
    for side, price, gw in (
        (Side.BUY, 100.0, BUYER),
        (Side.SELL, 100.0, SELLER),
        (Side.SELL, 112.0, SELLER),
    ):
        engine._handle_new_order(order_payload(side, OrderType.LIMIT, 10, gw, price=price))  # fmt: skip
    engine._handle_new_order(
        order_payload(Side.BUY, OrderType.STOP, 10, BUYER, stop_price=100.0)
    )


def test_the_closing_print_does_not_trip_a_breaker(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The close prints at 112.00, 12 % from the reference."""
    engine, pub = _engine(monkeypatch, tmp_path)
    engine._handle_session_transition({"to_state": "CLOSING_AUCTION"})
    for side, gw in ((Side.BUY, BUYER), (Side.SELL, SELLER)):
        engine._handle_new_order(order_payload(side, OrderType.LIMIT, 10, gw, price=112.0))  # fmt: skip
    pub.sent.clear()

    engine._handle_session_transition({"to_state": "CLOSED"})

    prices = [t["price"] for t in msgs(pub, "trade.executed")]
    assert prices == [112.0]
    assert msgs(pub, f"circuit_breaker.halt.{SYMBOL}") == []
    assert msgs(pub, f"circuit_breaker.resume.{SYMBOL}") == []
    cb = engine._circuit_breakers[SYMBOL]
    assert not cb.halted and not engine._halted_symbols.get(SYMBOL)
    # The print joined the reference window.
    assert [p for _, p in cb.trade_history][-1:] == [11200]


def test_the_same_cascade_trips_it_in_continuous_trading(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Only the close is exempt: a stop's trade 12 % off halts the symbol."""
    engine, pub = _engine(monkeypatch, tmp_path)
    _crossing_close_with_a_stop(engine)

    assert [t["price"] for t in msgs(pub, "trade.executed")] == [100.0, 112.0]
    assert len(msgs(pub, f"circuit_breaker.halt.{SYMBOL}")) == 1
    assert engine._halted_symbols[SYMBOL] is True


def test_the_backstop_leaves_the_symbol_open(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A symbol still halted at the close reopens by the backstop, and
    stays open; its print releases no stop (R-D22)."""
    engine, pub = _engine(monkeypatch, tmp_path)
    engine._check_circuit_breaker(SYMBOL, 10600, 0)  # 6 %: L1 halts
    assert engine._halted_symbols[SYMBOL]
    _crossing_close_with_a_stop(engine)
    pub.sent.clear()

    engine._handle_session_transition({"to_state": "CLOSED"})

    assert [t["price"] for t in msgs(pub, "trade.executed")] == [100.0]
    (resume,) = msgs(pub, f"circuit_breaker.resume.{SYMBOL}")
    assert resume["reason"] == "CLOSING_BACKSTOP"
    assert msgs(pub, f"circuit_breaker.halt.{SYMBOL}") == []
    assert not engine._halted_symbols[SYMBOL]
