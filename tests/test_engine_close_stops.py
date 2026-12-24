"""WP-REL26 (R-D22): the close's prints release no stops.

The stops a closing auction's print triggered used to run as continuous
orders while the session closed: in the rel21 soak UAL's backstop print
released a trailing buy stop, which bought 127 lots from the book after the
transition to CLOSED (Release workplan §14.4); every soak since rc2 had 55
to 62 such trades. The closing auction's and the closing backstop's prints
now set the last trade price but neither trigger nor ratchet a stop. A DAY
stop ends with the day; a GTC stop rests, untriggered, and the next
session's trades judge it.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import edumatcher.engine.main as engine_main
from edumatcher.engine.circuit_breaker import CircuitBreakerConfig, CircuitBreakerLevel
from edumatcher.engine.config_loader import SymbolConfig
from edumatcher.engine.main import Engine
from edumatcher.models.order import TIF, OrderType, Side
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
    _open(engine)
    return engine, pub


def _open(engine: Engine) -> None:
    for state in ("PRE_OPEN", "OPENING_AUCTION", "CONTINUOUS"):
        engine._handle_session_transition({"to_state": state})


def _limit(engine: Engine, side: Side, qty: int, price: float, gw: str) -> None:
    engine._handle_new_order(order_payload(side, OrderType.LIMIT, qty, gw, price=price))


def _buy_stop(engine: Engine, tif: TIF) -> str:
    """A buy stop at 100.00, as a protective stop of a short."""
    p = order_payload(Side.BUY, OrderType.STOP, 10, BUYER, stop_price=100.0, tif=tif)
    engine._handle_new_order(p)
    return str(p["id"])


def _cross_at(engine: Engine, price: float) -> None:
    """A crossing pair, with an ask above for a released stop to lift."""
    _limit(engine, Side.BUY, 10, price, BUYER)
    _limit(engine, Side.SELL, 10, price, SELLER)
    _limit(engine, Side.SELL, 10, price + 2, SELLER)


def _close(engine: Engine, pub: FakeSock) -> list[dict[str, object]]:
    pub.sent.clear()
    engine._handle_session_transition({"to_state": "CLOSED"})
    return msgs(pub, "trade.executed")


@pytest.mark.parametrize("tif", [TIF.DAY, TIF.GTC])
def test_the_closing_print_releases_no_stop(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, tif: TIF
) -> None:
    """The close prints 10 at 100.00, the stop's price. (Fails today: the
    stop bought the ask at 102.00 as a CONTINUOUS trade.)"""
    engine, pub = _engine(monkeypatch, tmp_path)
    stop_id = _buy_stop(engine, tif)
    engine._handle_session_transition({"to_state": "CLOSING_AUCTION"})
    _cross_at(engine, 100.0)

    trades = _close(engine, pub)

    assert [(t["price"], t["match_type"]) for t in trades] == [
        (100.0, "CLOSING_AUCTION")
    ]
    assert msgs(pub, f"order.triggered.{BUYER}") == []
    assert engine.books[SYMBOL].last_trade_price == 10000
    resting = engine.books[SYMBOL].get_order(stop_id)
    if tif is TIF.DAY:
        assert resting is None
        (expired,) = msgs(pub, f"order.expired.{BUYER}")
        assert expired["order_id"] == stop_id
    else:
        assert resting is not None and resting.stop_price_ticks == 10000


def test_a_gtc_stop_is_judged_by_the_next_sessions_trades(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The next day's 99.00 does not reach it, its 101.00 does."""
    engine, pub = _engine(monkeypatch, tmp_path)
    stop_id = _buy_stop(engine, TIF.GTC)
    engine._handle_session_transition({"to_state": "CLOSING_AUCTION"})
    _cross_at(engine, 100.0)
    _close(engine, pub)
    _open(engine)

    _limit(engine, Side.SELL, 10, 99.0, SELLER)
    _limit(engine, Side.BUY, 10, 99.0, BUYER)
    assert engine.books[SYMBOL].get_order(stop_id) is not None

    _limit(engine, Side.SELL, 20, 101.0, SELLER)
    pub.sent.clear()
    _limit(engine, Side.BUY, 10, 101.0, BUYER)

    (triggered,) = msgs(pub, f"order.triggered.{BUYER}")
    assert triggered["order_id"] == stop_id
    assert [t["buy_order_id"] for t in msgs(pub, "trade.executed")][-1] == stop_id


def test_the_closing_print_does_not_ratchet_a_trailing_stop(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A sell trailing stop at 95.00, 2.00 behind: a close at 105.00 used
    to lift it to 103.00. (Fails today.)"""
    engine, pub = _engine(monkeypatch, tmp_path)
    p = order_payload(
        Side.SELL,
        OrderType.TRAILING_STOP,
        10,
        SELLER,
        stop_price=95.0,
        trail_offset=2.0,
        tif=TIF.GTC,
    )
    engine._handle_new_order(p)
    engine._handle_session_transition({"to_state": "CLOSING_AUCTION"})
    _limit(engine, Side.BUY, 10, 105.0, BUYER)
    _limit(engine, Side.SELL, 10, 105.0, BUYER)

    trades = _close(engine, pub)

    assert [t["price"] for t in trades] == [105.0]
    trailing = engine.books[SYMBOL].get_order(str(p["id"]))
    assert trailing is not None and trailing.stop_price_ticks == 9500


def test_the_backstops_print_releases_no_stop(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A symbol still halted at the close reopens by the backstop's print,
    which reaches the GTC stop and leaves it resting. (Fails today.)"""
    engine, pub = _engine(monkeypatch, tmp_path)
    stop_id = _buy_stop(engine, TIF.GTC)
    engine._check_circuit_breaker(SYMBOL, 10600, 0)  # 6 %: L1 halts
    assert engine._halted_symbols[SYMBOL]
    _cross_at(engine, 100.0)

    trades = _close(engine, pub)

    assert [(t["price"], t["match_type"]) for t in trades] == [(100.0, "BACKSTOP")]
    (resume,) = msgs(pub, f"circuit_breaker.resume.{SYMBOL}")
    assert resume["reason"] == "CLOSING_BACKSTOP"
    assert engine.books[SYMBOL].get_order(stop_id) is not None


def test_the_opening_print_still_releases_stops(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Unchanged: only the close is exempt."""
    engine, pub = _engine(monkeypatch, tmp_path)
    stop_id = _buy_stop(engine, TIF.GTC)
    engine._handle_session_transition({"to_state": "CLOSING_AUCTION"})
    engine._handle_session_transition({"to_state": "CLOSED"})
    engine._handle_session_transition({"to_state": "PRE_OPEN"})
    engine._handle_session_transition({"to_state": "OPENING_AUCTION"})
    _cross_at(engine, 100.0)
    pub.sent.clear()

    engine._handle_session_transition({"to_state": "CONTINUOUS"})

    (triggered,) = msgs(pub, f"order.triggered.{BUYER}")
    assert triggered["order_id"] == stop_id
    assert [t["price"] for t in msgs(pub, "trade.executed")] == [100.0, 102.0]
