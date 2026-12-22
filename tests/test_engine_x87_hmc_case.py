"""X87 (rel17 soak, Release workplan §11.3; the case study in
docs-design/EduMatcher-Case-Study-HMC-2026-12-21.md).

HMC's book at 20:52:37.583Z, rebuilt order for order: one 39-lot market buy
fills the market maker's ask, the quote's bid leaves with it, the trade
triggers a 516-lot trailing stop, the stop's market sell walks the bids
down to a two-day-old GTC bid at 241.88, that print triggers eight more
stops, and the breaker halts the symbol at L3 for the rest of the day. At
the close the backstop clamps to the corridor and publishes 264.75, which
nobody bids: nothing trades.

The next day's static band used to centre on the last trade, the 241.88
that the breaker had rejected. It now centres on the backstop's published
print (R-D18 (a)), also across a restart before the next open.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from edumatcher.engine import main as _engine_main
from edumatcher.engine.circuit_breaker import (
    CircuitBreakerConfig,
    CircuitBreakerLevel,
    ReopeningConfig,
)
from edumatcher.engine.collar import CollarConfig
from edumatcher.engine.config_loader import SymbolConfig
from edumatcher.engine.persistence import load_book_stats, load_gtc_orders
from edumatcher.models.order import TIF, OrderType, Side
from tests.engine_harness import (
    SYMBOL,
    all_msgs,
    connect,
    make_engine,
    msgs,
    order_payload,
    submit_quote,
)

_SEC = 10**9
em: Any = _engine_main
_OPEN = ("PRE_OPEN", "OPENING_AUCTION", "CONTINUOUS")
_CLOSE = ("CLOSING_AUCTION", "CLOSED")

#: Gateways of the case: the resting bids, the eight stop owners, the two
#: that print the reference trades, the market maker and the market taker.
_BIDS = [  # (gateway, qty, price), oldest first within a price
    ("AI199", 8, 294.74),
    ("AI042", 1, 294.74),
    ("AI273", 9, 294.73),
    ("AI273", 8, 294.73),
    ("AI016", 18, 294.47),
    ("AI277", 126, 286.11),
    ("AI077", 83, 285.55),
    ("AI177", 72, 285.51),
]
_STOPS = [  # (gateway, qty, stop price)
    ("AI076", 97, 285.19),
    ("AI276", 20, 284.62),
    ("AI176", 325, 279.58),
    ("AI258", 1080, 278.98),
    ("AI030", 2000, 276.31),
    ("AI121", 683, 271.43),
    ("AI068", 4179, 263.03),
    ("AI075", 140, 253.79),
]
_TRADERS = tuple(
    sorted({g for g, _, _ in _BIDS + _STOPS} | {"AI141", "AI145", "AI277", "P1", "P2"})
)


@pytest.fixture
def files(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    for name, file in (
        ("GTC_ORDERS_FILE", "gtc_orders.json"),
        ("GTC_COMBOS_FILE", "gtc_combos.json"),
        ("BOOK_STATS_FILE", "book_stats.json"),
        ("SCHEDULE_DAY_FILE", "schedule_day.json"),
    ):
        monkeypatch.setattr(f"edumatcher.engine.main.{name}", tmp_path / file)
    return tmp_path


def _hmc_config() -> dict[str, SymbolConfig]:
    """HMC's settings in the rel17 soak (ref_data/engine_config.json)."""
    cb = CircuitBreakerConfig(
        symbol=SYMBOL,
        reference_window_ns=int(12.5 * _SEC),
        levels=[
            CircuitBreakerLevel("L1", 0.04, int(7.5 * _SEC)),
            CircuitBreakerLevel("L2", 0.08, 25 * _SEC),
            CircuitBreakerLevel("L3", 0.15, None),
        ],
        reopening=ReopeningConfig(initial_band_pct=0.10, random_end_max_ns=0),
    )
    collar = CollarConfig(symbol=SYMBOL, static_band_pct=0.20, dynamic_band_pct=0.03)
    return {
        SYMBOL: SymbolConfig(
            name=SYMBOL, last_buy_price=293.88, circuit_breaker=cb, collar=collar
        )
    }


def _engine(
    monkeypatch: pytest.MonkeyPatch,
    files: Path,
    book_stats: dict[str, Any] | None = None,
    run_seq: int = 1,
) -> tuple[Any, Any]:
    engine, pub = make_engine(
        monkeypatch,
        files,
        gateways=(*_TRADERS, "MM01"),
        mm_gateways=("MM01",),
        sessions_enabled=True,
        symbol_configs=_hmc_config(),
        gtc_orders=load_gtc_orders(files / "gtc_orders.json") if book_stats else None,
        book_stats=book_stats,
        run_seq=run_seq,
    )
    engine._restore_gtc()
    engine._load_config()
    connect(engine, *_TRADERS, "MM01")
    return engine, pub


def _move(engine: Any, *states: str, day: str) -> None:
    for state in states:
        engine._handle_session_transition({"to_state": state, "schedule_day": day})
        assert engine._session_state.value == state


def _send(
    engine: Any, gw: str, side: Side, otype: OrderType, qty: int, **kw: Any
) -> None:
    engine._dispatch_pull_message(
        em.TOPIC_ORDER_NEW, order_payload(side, otype, qty, gw, **kw)
    )


def _limit(engine: Any, gw: str, side: Side, qty: int, price: float, tif: TIF = TIF.DAY) -> None:  # fmt: skip
    _send(engine, gw, side, OrderType.LIMIT, qty, price=price, tif=tif)


def _cross(engine: Any, price: float, qty: int = 10) -> None:
    _limit(engine, "P1", Side.SELL, qty, price)
    _limit(engine, "P2", Side.BUY, qty, price)


def _hmc_book(engine: Any) -> None:
    """The book of the case study's figure 2, built in an order the collar
    accepts: the GTC bid before any trade, then a print at 294.17, the
    bids within 3 % of it, the stops, the high of 298.44, the trailing stop
    (2.93 behind: 295.51), MM01's quote, and the three small asks."""
    _limit(engine, "AI277", Side.BUY, 21, 241.88, TIF.GTC)
    _cross(engine, 294.17)
    for gw, qty, price in _BIDS:
        _limit(engine, gw, Side.BUY, qty, price)
    for gw, qty, stop in _STOPS:
        _send(engine, gw, Side.SELL, OrderType.STOP, qty, stop_price=stop)
    _cross(engine, 298.44, qty=5)
    _send(engine, "AI145", Side.SELL, OrderType.TRAILING_STOP, 516, trail_offset=2.93)
    submit_quote(engine, "MM01", 294.73, 294.93, bid_qty=200, ask_qty=200)
    for qty, price in ((1, 294.96), (25, 294.97), (10, 294.99)):
        _limit(engine, "P1", Side.SELL, qty, price)


def _day5(engine: Any, pub: Any) -> dict[str, Any]:
    """Day 5 up to the close: the cascade, the halt, the halted book near
    241.9, the backstop. Returns the halt message."""
    _move(engine, *_OPEN, day="2026-12-21")
    _hmc_book(engine)
    pub.sent.clear()
    _send(engine, "AI141", Side.BUY, OrderType.MARKET, 39)
    (halt,) = msgs(pub, f"circuit_breaker.halt.{SYMBOL}")
    # The halted book forms around the last trade (dynamic band 234.62-249.13).
    _limit(engine, "P2", Side.BUY, 100, 241.89)
    _limit(engine, "P1", Side.SELL, 50, 241.86)
    _move(engine, *_CLOSE, day="2026-12-21")
    return halt


def _band(pub: Any) -> dict[str, Any]:
    return [p for t, p in all_msgs(pub) if t == f"risk.band.{SYMBOL}"][-1]


def test_the_cascade_as_it_happened(
    monkeypatch: pytest.MonkeyPatch, files: Path
) -> None:
    """Unchanged behaviour, pinned: the same ten prints in the same order,
    the quote's bid gone, the trailing stop and the eight stops triggered,
    the unfilled rest cancelled, an L3 halt for the rest of the day."""
    engine, pub = _engine(monkeypatch, files)
    _move(engine, *_OPEN, day="2026-12-21")
    _hmc_book(engine)
    pub.sent.clear()

    _send(engine, "AI141", Side.BUY, OrderType.MARKET, 39)

    prices = [t["price"] for t in msgs(pub, "trade.executed")]
    assert prices == [294.93, 294.74, 294.74, 294.73, 294.73, 294.47, 286.11, 285.55, 285.51, 241.88]  # fmt: skip
    cancels = [p for t, p in all_msgs(pub) if t == "order.cancelled.MM01"]
    assert cancels[0]["cancel_reason"] == "QUOTE_LEG_FILLED"
    triggered = [p for t, p in all_msgs(pub) if t.startswith("order.triggered.")]
    assert len(triggered) == 9  # the trailing stop and the eight stops
    unfilled = [
        p["remaining_qty"]
        for t, p in all_msgs(pub)
        if t.startswith("order.cancelled.AI")
        and p["cancel_reason"] == "INSUFFICIENT_LIQUIDITY"
    ]
    assert sorted(unfilled) == sorted([170] + [q for _, q, _ in _STOPS])
    (halt,) = msgs(pub, f"circuit_breaker.halt.{SYMBOL}")
    assert halt["level"] == "L3" and halt["trigger_price"] == 241.88
    assert halt["resume_at_ns"] is None
    assert not [o for o in engine.books[SYMBOL].resting_orders() if o.side == Side.BUY]


def test_the_next_days_band_centres_on_the_backstop_print(
    monkeypatch: pytest.MonkeyPatch, files: Path
) -> None:
    """The backstop publishes the corridor's low edge and trades nothing;
    the next day's static band centres there, not on the 241.88 the breaker
    rejected (R-D18 (a))."""
    engine, pub = _engine(monkeypatch, files)
    halt = _day5(engine, pub)

    (resume,) = msgs(pub, f"circuit_breaker.resume.{SYMBOL}")
    assert resume["reason"] == "CLOSING_BACKSTOP" and resume["clamped"] is True
    assert resume["print_price"] == halt["corridor_low"]
    (result,) = [p for t, p in all_msgs(pub) if t == f"auction.result.{SYMBOL}" and p["reason"] == "BACKSTOP"]  # fmt: skip
    assert result["trades_count"] == 0
    assert engine.books[SYMBOL].last_trade_price == 24188

    printed = round(halt["corridor_low"] * 100)
    assert engine._collars[SYMBOL].reference_price == printed
    band = _band(pub)
    assert band["reference_price_ticks"] == printed
    # The band holds both the halted market (~242) and the value (~294).
    assert band["static_low_ticks"] < 24188 and band["static_high_ticks"] > 29437


def test_the_backstop_print_survives_a_restart_before_the_next_open(
    monkeypatch: pytest.MonkeyPatch, files: Path
) -> None:
    """Restarted overnight, the engine starts its risk state afresh at the
    next PRE_OPEN (WP-MN02). The band must centre on the backstop print
    there too, which only the checkpoint still knows."""
    engine, pub = _engine(monkeypatch, files)
    halt = _day5(engine, pub)
    engine._flush_persistence(force=True)

    stats, failed = load_book_stats(files / "book_stats.json")
    assert failed == 0
    b, pub_b = _engine(monkeypatch, files, book_stats=stats, run_seq=2)
    _move(b, "PRE_OPEN", day="2026-12-22")

    assert b._collars[SYMBOL].reference_price == round(halt["corridor_low"] * 100)
    assert _band(pub_b)["reference_price_ticks"] == round(halt["corridor_low"] * 100)


def test_the_print_is_used_once(monkeypatch: pytest.MonkeyPatch, files: Path) -> None:
    """The next day's close centres on that day's last trade again."""
    engine, pub = _engine(monkeypatch, files)
    _day5(engine, pub)
    # A sim hour passes between the days; here milliseconds do, so day 5's
    # trades would still fill the breaker's 12.5 s window.
    engine._circuit_breakers[SYMBOL].restore_window([], None)
    _move(engine, *_OPEN, day="2026-12-22")
    _cross(engine, 245.00)  # inside the dynamic band around 241.88
    _move(engine, *_CLOSE, day="2026-12-22")
    assert engine._collars[SYMBOL].reference_price == 24500


def test_a_backstop_that_trades_keeps_the_last_trade(
    monkeypatch: pytest.MonkeyPatch, files: Path
) -> None:
    """Unchanged: when the clamped print finds a buyer, it is a trade, and
    the last trade is the reference."""
    engine, pub = _engine(monkeypatch, files)
    _move(engine, *_OPEN, day="2026-12-21")
    _hmc_book(engine)
    _send(engine, "AI141", Side.BUY, OrderType.MARKET, 39)
    (halt,) = msgs(pub, f"circuit_breaker.halt.{SYMBOL}")
    _limit(engine, "P2", Side.BUY, 100, 249.00)  # top of the dynamic band
    _limit(engine, "P1", Side.SELL, 50, 241.86)
    engine._collars[SYMBOL].dynamic_band_pct = 0.30  # let a bid reach the corridor
    _limit(engine, "AI141", Side.BUY, 20, 270.00)
    pub.sent.clear()
    _move(engine, *_CLOSE, day="2026-12-21")
    prices = [t["price"] for t in msgs(pub, "trade.executed")]
    assert prices and prices[0] == halt["corridor_low"]
    assert (
        engine._collars[SYMBOL].reference_price == engine.books[SYMBOL].last_trade_price
    )
