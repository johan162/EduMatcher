"""X60: ``session.state`` carries the engine's clock, between the phase's prints.

pm-clearing files the broadcast beside trades by this ``ts_ns``. It must come
after the transition's uncross prints and before the first trade of the new
phase, on the clock ``trade.executed.ts_ns`` uses.
"""

from __future__ import annotations

from edumatcher.models.order import OrderType, Side
from tests.engine_harness import SYMBOL, connect, make_engine, msgs, order_payload


def test_the_open_is_stamped_between_the_auction_and_the_first_trade(
    monkeypatch, tmp_path
) -> None:
    engine, pub = make_engine(monkeypatch, tmp_path, sessions_enabled=True)
    connect(engine, "GW01", "GW02")
    for state in ("PRE_OPEN", "OPENING_AUCTION"):
        engine._handle_session_transition({"to_state": state})
    for side, gw in ((Side.BUY, "GW01"), (Side.SELL, "GW02")):
        engine._handle_new_order(
            order_payload(side, OrderType.LIMIT, 10, gw, price=100.0)
        )
    engine._handle_session_transition({"to_state": "CONTINUOUS"})
    for side, gw in ((Side.SELL, "GW02"), (Side.BUY, "GW01")):
        engine._handle_new_order(
            order_payload(side, OrderType.LIMIT, 5, gw, price=100.0)
        )

    opened = [s for s in msgs(pub, "session.state") if s["state"] == "CONTINUOUS"]
    trades = [t for t in msgs(pub, "trade.executed") if t["symbol"] == SYMBOL]
    assert [t["aggressor_side"] for t in trades] == ["AUCTION", "BUY"]
    assert trades[0]["ts_ns"] < opened[0]["ts_ns"] < trades[1]["ts_ns"]
