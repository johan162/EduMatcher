"""A DAY order lasts its session, not its calendar date (X62, WP-MN01).

Live, a DAY order ends at the close. A restart used to judge the restored
DAY orders by the calendar date instead, so a restart after midnight in a
session that was still open dropped every DAY order entered before midnight
(wp19 soak, E6). The scheduler now names the schedule day each transition
belongs to (``session.transition.schedule_day``); the engine keeps the day of
its last PRE_OPEN in ``schedule_day.json`` and, at a PRE_OPEN of a later day,
expires the DAY orders a close it missed would have ended.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from edumatcher.engine import main as _engine_main
from edumatcher.engine import persistence
from edumatcher.engine.circuit_breaker import CircuitBreakerConfig, CircuitBreakerLevel
from edumatcher.engine.collar import CollarConfig
from edumatcher.engine.config_loader import ComboSeedConfig, MMQuoteSeed, SymbolConfig
from edumatcher.models.combo import ComboLeg
from edumatcher.engine.persistence import (
    load_book_stats,
    load_gtc_orders,
    load_schedule_day,
)
from edumatcher.models.clock import now_ns
from edumatcher.models.order import OrderType, Side, TIF

from .engine_harness import SYMBOL, all_msgs, connect, make_engine, order_payload

em: Any = _engine_main

_DAY_NS = 86_400 * 1_000_000_000
_OPEN = ("PRE_OPEN", "OPENING_AUCTION", "CONTINUOUS")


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


def _move(engine: Any, *states: str, day: str | None = None) -> None:
    for state in states:
        payload: dict[str, Any] = {"to_state": state}
        if day is not None:
            payload["schedule_day"] = day
        engine._handle_session_transition(payload)
        assert engine._session_state.value == state


def _submit(engine: Any, gw: str, side: Side, price: float, tif: TIF) -> None:
    engine._dispatch_pull_message(
        em.TOPIC_ORDER_NEW,
        order_payload(side, OrderType.LIMIT, 10, gw, price, symbol=SYMBOL, tif=tif),
    )


def _session_with_orders(monkeypatch: pytest.MonkeyPatch, files: Path) -> set[str]:
    """Day 2026-12-12's session: a DAY and a GTC order rest, entered before
    midnight, then a checkpoint. Returns the resting ids."""
    engine, _ = make_engine(monkeypatch, files, sessions_enabled=True)
    engine._restore_gtc()
    engine._load_config()
    connect(engine, "GW01", "GW02")
    _move(engine, *_OPEN, day="2026-12-12")
    _submit(engine, "GW01", Side.BUY, 99.0, TIF.DAY)
    _submit(engine, "GW02", Side.SELL, 101.0, TIF.GTC)
    book = engine._book(SYMBOL)
    for order in book.resting_orders():
        order.ts_ns -= _DAY_NS  # entered "yesterday" by the calendar
    engine._flush_persistence(force=True)
    return {o.id for o in book.resting_orders()}


def _restart(monkeypatch: pytest.MonkeyPatch, files: Path) -> tuple[Any, Any]:
    orders = load_gtc_orders(files / "gtc_orders.json")
    engine, pub = make_engine(
        monkeypatch, files, sessions_enabled=True, gtc_orders=orders, run_seq=2
    )
    engine._restore_gtc()
    engine._load_config()
    connect(engine, "GW01", "GW02")
    return engine, pub


def _expired(pub: Any) -> list[dict[str, Any]]:
    return [p for t, p in all_msgs(pub) if t.startswith("order.expired.")]


def _tifs(engine: Any) -> list[TIF]:
    return sorted(o.tif for o in engine._book(SYMBOL).resting_orders())


class TestScheduleDay:
    def test_a_pre_open_checkpoints_its_schedule_day(
        self, monkeypatch: pytest.MonkeyPatch, files: Path
    ) -> None:
        _session_with_orders(monkeypatch, files)
        saved = json.loads((files / "schedule_day.json").read_text())
        assert saved == {"schedule_day": "2026-12-12"}

    def test_a_restart_after_midnight_in_an_open_session_keeps_day_orders(
        self, monkeypatch: pytest.MonkeyPatch, files: Path
    ) -> None:
        ids = _session_with_orders(monkeypatch, files)
        engine, pub = _restart(monkeypatch, files)
        assert {o.id for o in engine._book(SYMBOL).resting_orders()} == ids
        # The scheduler's catch-up replays the same day's transitions.
        _move(engine, *_OPEN, day="2026-12-12")
        assert {o.id for o in engine._book(SYMBOL).resting_orders()} == ids
        assert _expired(pub) == []

    def test_a_missed_close_expires_day_orders_at_the_next_days_pre_open(
        self, monkeypatch: pytest.MonkeyPatch, files: Path
    ) -> None:
        ids = _session_with_orders(monkeypatch, files)
        engine, pub = _restart(monkeypatch, files)
        assert _tifs(engine) == sorted([TIF.DAY, TIF.GTC])
        _move(engine, "PRE_OPEN", day="2026-12-13")
        assert _tifs(engine) == [TIF.GTC]
        day_id = next(iter(ids - {o.id for o in engine._book(SYMBOL).resting_orders()}))
        expired = _expired(pub)
        assert [(e["order_id"], e["reason"]) for e in expired] == [
            (day_id, "Trading day ended")
        ]
        engine._flush_persistence(force=True)
        saved = json.loads((files / "schedule_day.json").read_text())
        assert saved == {"schedule_day": "2026-12-13"}

    def test_a_manual_pre_open_ends_day_orders_of_an_earlier_date(
        self, monkeypatch: pytest.MonkeyPatch, files: Path
    ) -> None:
        """A manual or admin PRE_OPEN names no day: a classroom without
        pm-scheduler. Its sessions do not run past midnight, so a DAY order
        from an earlier calendar date ends there, with order.expired; one
        from today survives a second restart."""
        _session_with_orders(monkeypatch, files)
        engine, pub = _restart(monkeypatch, files)
        (old,) = [o.id for o in engine._book(SYMBOL).resting_orders() if o.tif == TIF.DAY]  # fmt: skip
        _move(engine, "PRE_OPEN")
        assert [e["order_id"] for e in _expired(pub)] == [old]
        assert _tifs(engine) == [TIF.GTC]
        _submit(engine, "GW01", Side.BUY, 98.0, TIF.DAY)  # today's
        engine._flush_persistence(force=True)
        saved = json.loads((files / "schedule_day.json").read_text())
        assert saved == {"schedule_day": "2026-12-12"}  # a manual day is no day

        engine2, pub2 = _restart(monkeypatch, files)
        _move(engine2, "PRE_OPEN")
        assert _expired(pub2) == []
        assert _tifs(engine2) == sorted([TIF.DAY, TIF.GTC])

    def test_without_sessions_the_calendar_date_still_ends_day_orders(
        self, monkeypatch: pytest.MonkeyPatch, files: Path
    ) -> None:
        """With sessions disabled there is no close: the restore's
        calendar-date test is the only end a DAY order has."""
        engine1, _ = make_engine(monkeypatch, files)
        engine1._restore_gtc()
        engine1._load_config()
        connect(engine1, "GW01", "GW02")
        _submit(engine1, "GW01", Side.BUY, 99.0, TIF.DAY)
        _submit(engine1, "GW02", Side.SELL, 101.0, TIF.GTC)
        for order in engine1._book(SYMBOL).resting_orders():
            order.ts_ns -= _DAY_NS
        engine1._flush_persistence(force=True)
        orders = load_gtc_orders(files / "gtc_orders.json")
        engine2, _ = make_engine(monkeypatch, files, gtc_orders=orders, run_seq=2)
        engine2._restore_gtc()
        engine2._load_config()
        assert _tifs(engine2) == [TIF.GTC]


def test_a_missed_close_seeds_the_market_makers_day_quote_again(
    monkeypatch: pytest.MonkeyPatch, files: Path
) -> None:
    """The restored DAY quote made the startup skip the seed (seed_once);
    when the missed close expires it, the seed must fire, or the market
    maker has no quote all day."""
    seed = MMQuoteSeed("MM01", bid_price_ticks=9800, ask_price_ticks=10200, bid_qty=100, ask_qty=100)  # fmt: skip
    kw: dict[str, Any] = dict(
        gateways=("GW01", "MM01"),
        mm_gateways=("MM01",),
        symbol_configs={SYMBOL: SymbolConfig(name=SYMBOL, market_maker_quotes=[seed])},
        sessions_enabled=True,
    )
    engine1, _ = make_engine(monkeypatch, files, **kw)
    engine1._restore_gtc()
    engine1._load_config()
    _move(engine1, *_OPEN, day="2026-12-12")
    first = engine1._quote_index.get("MM01", SYMBOL)
    assert first is not None
    engine1._flush_persistence(force=True)

    orders = load_gtc_orders(files / "gtc_orders.json")
    engine2, pub = make_engine(monkeypatch, files, gtc_orders=orders, run_seq=2, **kw)
    engine2._restore_gtc()
    engine2._load_config()
    restored = engine2._quote_index.get("MM01", SYMBOL)
    assert restored is not None and restored.quote_id == first.quote_id

    _move(engine2, "PRE_OPEN", day="2026-12-13")

    again = engine2._quote_index.get("MM01", SYMBOL)
    assert again is not None
    assert {again.bid_order_id, again.ask_order_id}.isdisjoint(
        {first.bid_order_id, first.ask_order_id}
    )
    assert {o.id for o in engine2._book(SYMBOL).resting_orders()} == {
        again.bid_order_id,
        again.ask_order_id,
    }
    assert len(_expired(pub)) == 2


class TestLoadScheduleDay:
    def test_no_file_is_no_day(self, tmp_path: Path) -> None:
        assert load_schedule_day(tmp_path / "schedule_day.json") is None

    def test_reads_the_day(self, tmp_path: Path) -> None:
        path = tmp_path / "schedule_day.json"
        path.write_text('{"schedule_day": "2026-12-12"}')
        assert load_schedule_day(path) == "2026-12-12"

    @pytest.mark.parametrize(
        "text", ["{", "[]", '{"schedule_day": 7}', '{"schedule_day": "12/12/2026"}']
    )
    def test_an_unreadable_file_is_no_day_and_kept_aside(
        self, tmp_path: Path, text: str
    ) -> None:
        path = tmp_path / "schedule_day.json"
        path.write_text(text)
        assert load_schedule_day(path) is None
        (kept,) = tmp_path.glob("schedule_day.json.corrupt-*")
        assert kept.read_text() == text


# --- WP-MN02: the collar reference and the breaker window --------------------

_MIN = 60 * 10**9


def _risk_config() -> dict[str, SymbolConfig]:
    cb = CircuitBreakerConfig(symbol=SYMBOL, levels=[CircuitBreakerLevel("L1", 0.05, 5 * _MIN)])  # fmt: skip
    collar = CollarConfig(symbol=SYMBOL, static_band_pct=0.2, dynamic_band_pct=0.05)
    return {
        SYMBOL: SymbolConfig(
            name=SYMBOL, last_buy_price=100.0, circuit_breaker=cb, collar=collar
        )
    }


def _risk_session(
    monkeypatch: pytest.MonkeyPatch, files: Path, *, saved_days_ago: int
) -> Any:
    """Day 2026-12-12's session trades at 100, 101 and 102, then checkpoints,
    *saved_days_ago* calendar days back (0: today)."""
    engine, _ = make_engine(
        monkeypatch, files, sessions_enabled=True, symbol_configs=_risk_config()
    )
    engine._restore_gtc()
    engine._load_config()
    connect(engine, "GW01", "GW02")
    _move(engine, *_OPEN, day="2026-12-12")
    for price in (100.0, 101.0, 102.0):
        _submit(engine, "GW01", Side.SELL, price, TIF.DAY)
        _submit(engine, "GW02", Side.BUY, price, TIF.DAY)
    shift = saved_days_ago * _DAY_NS
    monkeypatch.setattr(persistence, "now_ns", lambda: now_ns() - shift)
    engine._flush_persistence(force=True)
    monkeypatch.setattr(persistence, "now_ns", now_ns)
    return engine


def _risk_restart(monkeypatch: pytest.MonkeyPatch, files: Path) -> tuple[Any, Any]:
    stats, _ = load_book_stats(files / "book_stats.json")
    orders = load_gtc_orders(files / "gtc_orders.json")
    engine, pub = make_engine(
        monkeypatch,
        files,
        sessions_enabled=True,
        symbol_configs=_risk_config(),
        gtc_orders=orders,
        book_stats=stats,
        run_seq=2,
    )
    engine._restore_gtc()
    engine._load_config()
    connect(engine, "GW01", "GW02")
    return engine, pub


def _risk(engine: Any) -> tuple[int, list[tuple[int, int]]]:
    cb = engine._circuit_breakers[SYMBOL]
    return engine._collars[SYMBOL].reference_price, list(cb.trade_history)


class TestRiskStateAcrossDays:
    def test_a_restart_after_midnight_in_a_session_keeps_collar_and_window(
        self, monkeypatch: pytest.MonkeyPatch, files: Path
    ) -> None:
        """Saved "yesterday" by the calendar, in the same session: the
        collar keeps the day's reference (X58) and the breaker its window
        (X38), as the uninterrupted engine does."""
        a = _risk_session(monkeypatch, files, saved_days_ago=1)
        before = _risk(a)
        assert before[0] == 10_000 and len(before[1]) == 4
        b, _ = _risk_restart(monkeypatch, files)
        assert _risk(b) == before
        _move(b, *_OPEN, day="2026-12-12")  # the catch-up
        assert _risk(b) == before

    def test_a_restart_over_a_day_change_starts_both_afresh_at_the_open(
        self, monkeypatch: pytest.MonkeyPatch, files: Path
    ) -> None:
        """The next day's PRE_OPEN after a restart does what the restore did
        on a later day: the collar centres on the last trade, the breaker
        starts from the last price."""
        _risk_session(monkeypatch, files, saved_days_ago=1)
        b, pub = _risk_restart(monkeypatch, files)
        _move(b, "PRE_OPEN", day="2026-12-13")
        reference, window = _risk(b)
        assert reference == 10_200
        assert [p for _, p in window] == [10_200]
        assert b._circuit_breakers[SYMBOL].reference_price == 10_200
        assert [p["symbol"] for t, p in all_msgs(pub) if t.startswith("risk.band.")]

    def test_an_uninterrupted_engine_keeps_its_window_into_the_next_day(
        self, monkeypatch: pytest.MonkeyPatch, files: Path
    ) -> None:
        a = _risk_session(monkeypatch, files, saved_days_ago=0)
        _move(a, "CLOSING_AUCTION", "CLOSED")
        closed = _risk(a)
        _move(a, "PRE_OPEN", day="2026-12-13")
        assert _risk(a) == closed

    def test_a_restart_after_the_close_starts_afresh_at_the_next_open(
        self, monkeypatch: pytest.MonkeyPatch, files: Path
    ) -> None:
        """The engine saw the close, then restarted overnight: a new day
        after a restart, as before."""
        a = _risk_session(monkeypatch, files, saved_days_ago=0)
        _move(a, "CLOSING_AUCTION", "CLOSED")
        a._flush_persistence(force=True)
        b, _ = _risk_restart(monkeypatch, files)
        _move(b, "PRE_OPEN", day="2026-12-13")
        assert [p for _, p in _risk(b)[1]] == [10_200]

    @pytest.mark.parametrize("days_ago, fresh", [(1, True), (0, False)])
    def test_a_manual_open_after_a_restart_judges_by_the_checkpoints_date(
        self, monkeypatch: pytest.MonkeyPatch, files: Path, days_ago: int, fresh: bool
    ) -> None:
        a = _risk_session(monkeypatch, files, saved_days_ago=days_ago)
        before = _risk(a)
        b, _ = _risk_restart(monkeypatch, files)
        _move(b, "PRE_OPEN")
        after = _risk(b)
        assert (after != before) is fresh
        if fresh:
            assert after[0] == 10_200 and [p for _, p in after[1]] == [10_200]


# --- WP-MN05: the market makers' seeds every PRE_OPEN, at today's prices ------


def _seeded(
    monkeypatch: pytest.MonkeyPatch, files: Path, *, tif: TIF = TIF.DAY, **kw: Any
) -> tuple[Any, Any]:
    """A market maker seeds 80.00 / 120.00 (mid 100.00) on a symbol whose
    config price is 100.00; GW01 and GW02 trade at 105.00 between them."""
    seed = MMQuoteSeed("MM01", bid_price_ticks=8000, ask_price_ticks=12000, bid_qty=10, ask_qty=10, tif=tif)  # fmt: skip
    engine, pub = make_engine(
        monkeypatch,
        files,
        gateways=("GW01", "GW02", "MM01"),
        mm_gateways=("MM01",),
        symbol_configs={
            SYMBOL: SymbolConfig(name=SYMBOL, last_buy_price=100.0, market_maker_quotes=[seed])  # fmt: skip
        },
        sessions_enabled=True,
        **kw,
    )
    engine._restore_gtc()
    engine._load_config()
    connect(engine, "GW01", "GW02")
    return engine, pub


def _quote_prices(engine: Any) -> tuple[int, int] | None:
    entry = engine._quote_index.get("MM01", SYMBOL)
    if entry is None:
        return None
    book = engine._book(SYMBOL)
    legs = {o.id: o for o in book.resting_orders()}
    return legs[entry.bid_order_id].price_ticks, legs[entry.ask_order_id].price_ticks


def _trade_at_105_and_close(engine: Any) -> None:
    _move(engine, *_OPEN, day="2026-12-12")
    _submit(engine, "GW01", Side.BUY, 105.0, TIF.DAY)
    _submit(engine, "GW02", Side.SELL, 105.0, TIF.DAY)
    assert engine._book(SYMBOL).last_trade_price == 10_500
    _move(engine, "CLOSING_AUCTION", "CLOSED", day="2026-12-12")


class TestDailySeeds:
    def test_a_fresh_engine_seeds_at_the_config_prices(
        self, monkeypatch: pytest.MonkeyPatch, files: Path
    ) -> None:
        engine, _ = _seeded(monkeypatch, files)
        assert _quote_prices(engine) == (8000, 12000)

    def test_the_next_days_pre_open_seeds_the_day_quote_again_around_the_last_trade(
        self, monkeypatch: pytest.MonkeyPatch, files: Path
    ) -> None:
        engine, _ = _seeded(monkeypatch, files)
        _trade_at_105_and_close(engine)
        assert _quote_prices(engine) is None  # the close ended the DAY quote
        _move(engine, "PRE_OPEN", day="2026-12-13")
        assert _quote_prices(engine) == (8500, 12500)  # the spread, around 105

    def test_a_manual_pre_open_seeds_too(
        self, monkeypatch: pytest.MonkeyPatch, files: Path
    ) -> None:
        engine, _ = _seeded(monkeypatch, files)
        _trade_at_105_and_close(engine)
        _move(engine, "PRE_OPEN")
        assert _quote_prices(engine) == (8500, 12500)

    def test_a_live_gtc_seed_is_kept(
        self, monkeypatch: pytest.MonkeyPatch, files: Path
    ) -> None:
        engine, _ = _seeded(monkeypatch, files, tif=TIF.GTC)
        first = engine._quote_index.get("MM01", SYMBOL)
        _trade_at_105_and_close(engine)
        _move(engine, "PRE_OPEN", day="2026-12-13")
        again = engine._quote_index.get("MM01", SYMBOL)
        assert again is not None and first is not None
        assert again.bid_order_id == first.bid_order_id
        assert _quote_prices(engine) == (8000, 12000)

    def test_a_restart_seeds_around_the_last_trade(
        self, monkeypatch: pytest.MonkeyPatch, files: Path
    ) -> None:
        """A restart's seeds were the config's, however far the market had
        moved (wp19: 293 of 300 on the wrong side of the last trade)."""
        stats = {SYMBOL: {"last_buy_price": 105.0, "last_sell_price": 105.0, "prev_close": 105.0}}  # fmt: skip
        engine, _ = _seeded(monkeypatch, files, book_stats=stats, run_seq=2)
        assert _quote_prices(engine) == (8500, 12500)

    def test_a_combo_seeds_legs_move_with_their_symbols(
        self, monkeypatch: pytest.MonkeyPatch, files: Path
    ) -> None:
        legs = [
            ComboLeg(SYMBOL, Side.BUY, OrderType.LIMIT, 5, tick_decimals=2, price_ticks=9000),  # fmt: skip
            ComboLeg("MSFT", Side.SELL, OrderType.LIMIT, 5, tick_decimals=2, price_ticks=21000),  # fmt: skip
        ]
        engine, _ = make_engine(
            monkeypatch,
            files,
            symbols=(SYMBOL, "MSFT"),
            symbol_configs={
                SYMBOL: SymbolConfig(name=SYMBOL, last_buy_price=100.0),
                "MSFT": SymbolConfig(name="MSFT", last_buy_price=200.0),
            },
            book_stats={SYMBOL: {"prev_close": 105.0}, "MSFT": {"prev_close": 190.0}},
            sessions_enabled=True,
        )
        assert engine._engine_config is not None
        engine._engine_config.market_maker_combos = [ComboSeedConfig("SEED-PAIR", legs=legs)]  # fmt: skip
        engine._restore_gtc()
        engine._load_config()
        (combo,) = engine._combos.values()
        assert [leg.price_ticks for leg in combo.legs] == [9500, 20000]
        assert [leg.price_ticks for leg in legs] == [9000, 21000]  # config untouched
