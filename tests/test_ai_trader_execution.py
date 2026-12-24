"""ai_trader.execution and session_policy: intents become valid orders."""

from __future__ import annotations

import random

import pytest

from edumatcher.ai_trader.actions import NewCombo
from edumatcher.ai_trader.execution import (
    ExecutionSpec,
    Executor,
    RUN_TOKEN,
    TagFactory,
    clamp_qty,
)
from edumatcher.ai_trader.market_state import SymbolState
from edumatcher.ai_trader.session_policy import (
    auction_tif,
    is_call_phase,
    order_allowed,
    symbol_phase,
)
from edumatcher.ai_trader.strategies import BasketIntent, Intent
from edumatcher.models.order import TIF, OrderType

PHASES = ["PRE_OPEN", "OPENING_AUCTION", "CONTINUOUS", "CLOSING_AUCTION", "CLOSED"]


class TestSessionPolicy:
    @pytest.mark.parametrize("phase", PHASES)
    @pytest.mark.parametrize("otype", list(OrderType))
    @pytest.mark.parametrize("tif", list(TIF))
    def test_matrix(self, phase: str, otype: OrderType, tif: TIF) -> None:
        allowed = order_allowed(phase, otype, tif, halted=False)
        if phase == "CLOSED":
            assert not allowed
        elif phase == "CONTINUOUS":
            assert allowed is (tif in (TIF.DAY, TIF.GTC))
        else:
            resting = otype in (OrderType.LIMIT, OrderType.ICEBERG)
            auction = {"OPENING_AUCTION": TIF.ATO, "CLOSING_AUCTION": TIF.ATC}.get(
                phase
            )
            assert allowed is (
                resting and (tif in (TIF.DAY, TIF.GTC) or tif == auction)
            )

    @pytest.mark.parametrize("phase", PHASES)
    def test_halted_blocks_everything_in_the_session_phase(self, phase: str) -> None:
        # A path that has not put the symbol in its HALTED phase sends nothing.
        for otype in OrderType:
            for tif in TIF:
                assert not order_allowed(phase, otype, tif, halted=True)

    @pytest.mark.parametrize("otype", list(OrderType))
    @pytest.mark.parametrize("tif", list(TIF))
    def test_halted_phase_rests_like_the_engine(
        self, otype: OrderType, tif: TIF
    ) -> None:
        # The engine rests LIMIT/ICEBERG during a halt and rejects the rest;
        # a halt is no scheduled auction, so no ATO/ATC.
        allowed = order_allowed("HALTED", otype, tif, halted=True)
        assert allowed is (
            otype in (OrderType.LIMIT, OrderType.ICEBERG) and tif in (TIF.DAY, TIF.GTC)
        )

    @pytest.mark.parametrize("phase", [p for p in PHASES if p != "CLOSED"])
    def test_symbol_phase_cb_halt_is_a_call_phase(self, phase: str) -> None:
        assert symbol_phase(phase, True, "CB") == "HALTED"
        assert is_call_phase("HALTED") and auction_tif("HALTED") is None

    @pytest.mark.parametrize("source", ["ADMIN", None])
    def test_symbol_phase_leaves_operator_and_unknown_halts_alone(
        self, source: str | None
    ) -> None:
        assert symbol_phase("CONTINUOUS", True, source) == "CONTINUOUS"
        assert not order_allowed("CONTINUOUS", OrderType.LIMIT, TIF.DAY, halted=True)

    def test_symbol_phase_closed_and_unhalted(self) -> None:
        assert symbol_phase("CLOSED", True, "CB") == "CLOSED"
        assert symbol_phase("CONTINUOUS", False, None) == "CONTINUOUS"

    def test_auction_helpers(self) -> None:
        assert auction_tif("OPENING_AUCTION") == TIF.ATO
        assert auction_tif("CLOSING_AUCTION") == TIF.ATC
        assert auction_tif("PRE_OPEN") is None
        assert [p for p in PHASES if is_call_phase(p)] == [
            "PRE_OPEN",
            "OPENING_AUCTION",
            "CLOSING_AUCTION",
        ]


def _st(bid: int | None = 990, ask: int | None = 1010, **kw: object) -> SymbolState:
    return SymbolState("AAPL", best_bid=bid, best_ask=ask, last_trade=1000, **kw)  # type: ignore[arg-type]


def _orders(
    spec: ExecutionSpec,
    side: str = "BUY",
    urgency: float = 0.1,
    st: SymbolState | None = None,
    qty: int = 100,
    phase: str = "CONTINUOUS",
    seed: int = 1,
):
    ex = Executor(spec)
    return ex, ex.orders_for(
        Intent("AAPL", side, urgency),
        st or _st(),
        qty,
        phase,
        0.0,
        random.Random(seed),
        TagFactory("AI001"),
    )


class TestContinuous:
    def test_passive_buy_behind_bid(self) -> None:
        _, [o] = _orders(ExecutionSpec(style="passive", offset_ticks=2))
        assert (o.order_type, o.tif, o.price_ticks, o.qty) == (
            OrderType.LIMIT,
            TIF.DAY,
            988,
            100,
        )
        assert o.tag == "AI001-1"

    def test_passive_sell_above_ask_gtc(self) -> None:
        _, [o] = _orders(
            ExecutionSpec(style="passive", offset_ticks=1, tif="GTC"), side="SELL"
        )
        assert (o.price_ticks, o.tif) == (1011, TIF.GTC)

    def test_gtc_fraction_sends_that_share_of_resting_orders_long(self) -> None:
        spec = ExecutionSpec(style="passive", offset_ticks=1, gtc_fraction=0.2)
        tifs = [_orders(spec, seed=s)[1][0].tif for s in range(500)]
        assert 60 < tifs.count(TIF.GTC) < 140
        assert set(tifs) == {TIF.GTC, TIF.DAY}

    def test_gtc_fraction_leaves_crossing_orders_alone(self) -> None:
        spec = ExecutionSpec(style="marketable", gtc_fraction=1.0)
        assert {_orders(spec, seed=s)[1][0].tif for s in range(20)} == {TIF.DAY}

    def test_no_gtc_fraction_draws_nothing_from_the_rng(self) -> None:
        a, b = random.Random(7), random.Random(7)
        spec = ExecutionSpec(style="passive", offset_ticks=1)
        Executor(spec).orders_for(
            Intent("AAPL", "BUY", 0.1), _st(), 10, "CONTINUOUS", 0.0, a, TagFactory("X")
        )
        assert a.random() == b.random()

    def test_join_the_touch(self) -> None:
        _, [o] = _orders(ExecutionSpec(style="passive", offset_ticks=0))
        assert o.price_ticks == 990

    def test_passive_never_crosses_a_one_sided_reference(self) -> None:
        # No bid: priced off the reference, but kept below the ask.
        _, [o] = _orders(
            ExecutionSpec(style="passive", offset_ticks=0), st=_st(bid=None, ask=1000)
        )
        assert o.price_ticks == 999

    def test_random_offset_spans_the_range_skewed_to_the_touch(self) -> None:
        ex = Executor(ExecutionSpec(style="passive", offset_ticks=3, offset_max=15))
        rng = random.Random(7)
        offsets = []
        for side in ("BUY", "SELL") * 1000:
            [o] = ex.orders_for(
                Intent("AAPL", side, 0.1),
                _st(),
                100,
                "CONTINUOUS",
                0.0,
                rng,
                TagFactory("AI001"),
            )
            assert o.price_ticks is not None
            offsets.append(
                990 - o.price_ticks if side == "BUY" else o.price_ticks - 1010
            )
        assert set(offsets) == set(range(3, 16))
        near = sum(1 for x in offsets if x <= 5)
        far = sum(1 for x in offsets if x >= 13)
        assert near > 2 * far

    def test_random_offset_never_crosses(self) -> None:
        # A one-tick spread and a random offset still rest behind the touch.
        ex = Executor(ExecutionSpec(style="passive", offset_ticks=0, offset_max=5))
        rng = random.Random(3)
        for _ in range(200):
            [o] = ex.orders_for(
                Intent("AAPL", "BUY", 0.1),
                _st(bid=None, ask=1000),
                100,
                "CONTINUOUS",
                0.0,
                rng,
                TagFactory("AI001"),
            )
            assert o.price_ticks is not None and o.price_ticks <= 999

    def test_marketable_crosses(self) -> None:
        _, [o] = _orders(ExecutionSpec(style="marketable", cross_ticks=2))
        assert (o.order_type, o.price_ticks) == (OrderType.LIMIT, 1012)

    def test_a_crossing_order_is_priced_at_the_intent_limit(self) -> None:
        ex = Executor(ExecutionSpec(style="marketable", cross_ticks=2))
        [o] = ex.orders_for(
            Intent("AAPL", "BUY", 0.9, limit=1100),
            _st(),
            100,
            "CONTINUOUS",
            0.0,
            random.Random(1),
            TagFactory("AI001"),
        )
        assert (o.order_type, o.price_ticks) == (OrderType.LIMIT, 1100)
        ioc = Executor(ExecutionSpec(style="sweep", sweep_type="IOC"))
        [o] = ioc.orders_for(
            Intent("AAPL", "SELL", 0.9, limit=950),
            _st(),
            100,
            "CONTINUOUS",
            0.0,
            random.Random(1),
            TagFactory("AI001"),
        )
        assert (o.order_type, o.price_ticks) == (OrderType.IOC, 950)

    def test_urgency_turns_passive_marketable(self) -> None:
        _, [o] = _orders(ExecutionSpec(style="passive", urgency_cross=0.5), urgency=0.9)
        assert o.price_ticks == 1010

    @pytest.mark.parametrize("sweep", ["MARKET", "IOC", "FOK"])
    def test_sweep_types(self, sweep: str) -> None:
        _, [o] = _orders(
            ExecutionSpec(style="sweep", sweep_type=sweep, cross_ticks=1), side="SELL"
        )
        assert o.order_type == OrderType(sweep)
        assert o.price_ticks == (None if sweep == "MARKET" else 989)
        assert o.tif == TIF.DAY

    def test_sweep_into_empty_side_rests_instead(self) -> None:
        _, [o] = _orders(ExecutionSpec(style="sweep"), st=_st(ask=None))
        assert o.order_type == OrderType.LIMIT and o.price_ticks == 989

    def test_iceberg(self) -> None:
        _, [o] = _orders(ExecutionSpec(style="iceberg", visible_fraction=0.2), qty=100)
        assert (o.order_type, o.visible_qty) == (OrderType.ICEBERG, 20)

    def test_iceberg_too_small_becomes_limit(self) -> None:
        _, [o] = _orders(ExecutionSpec(style="iceberg"), qty=1)
        assert (o.order_type, o.visible_qty) == (OrderType.LIMIT, None)

    def test_iceberg_visible_strictly_below_qty(self) -> None:
        # ALF requires VISIBLE < QTY.
        _, [o] = _orders(ExecutionSpec(style="iceberg", visible_fraction=1.0), qty=5)
        assert o.visible_qty == 4

    def test_no_reference_no_order(self) -> None:
        st = SymbolState("AAPL")
        _, out = _orders(ExecutionSpec(), st=st)
        assert out == []

    def test_halted_no_order(self) -> None:
        # Still in its session phase: the caller did not make it HALTED.
        _, out = _orders(ExecutionSpec(), st=_st(halted=True, halt_source="CB"))
        assert out == []


class TestClamps:
    def test_collar_clamps_price(self) -> None:
        st = _st(bid=990, ask=1010, collar_static_pct=0.01, static_ref=1000)
        _, [o] = _orders(ExecutionSpec(style="marketable", cross_ticks=50), st=st)
        assert o.price_ticks == st.collar_band()[1]  # type: ignore[index]

    def test_disjoint_shrunk_bands_still_clamp(self) -> None:
        """X88: with the trader's two shrunk bands apart, a marketable buy at
        the touch (29 457) used to go out unclamped and be refused."""
        st = SymbolState(
            "AAPL",
            best_bid=29437,
            best_ask=29457,
            last_trade=29437,
            static_ref=24188,
            collar_static_pct=0.2,
            collar_dynamic_pct=0.03,
        )
        _, [o] = _orders(ExecutionSpec(style="marketable", cross_ticks=50), st=st)
        assert o.price_ticks is not None and 28554 <= o.price_ticks <= 29025

    def test_a_shut_collar_sends_nothing(self) -> None:
        st = SymbolState(
            "AAPL",
            best_bid=30990,
            best_ask=31010,
            last_trade=31000,
            static_ref=24188,
            collar_static_pct=0.2,
            collar_dynamic_pct=0.03,
        )
        _, out = _orders(ExecutionSpec(style="marketable", cross_ticks=50), st=st)
        assert out == []

    def test_max_order_qty(self) -> None:
        _, [o] = _orders(ExecutionSpec(), st=_st(max_order_qty=7))
        assert o.qty == 7

    def test_max_order_value(self) -> None:
        st = _st(max_order_value=50.0)  # 50 money / 9.88 per share
        assert clamp_qty(st, 100, 988) == 5

    def test_qty_clamped_to_zero_means_no_order(self) -> None:
        _, out = _orders(ExecutionSpec(), st=_st(max_order_value=1.0))
        assert out == []


class TestCallPhases:
    @pytest.mark.parametrize(
        ("phase", "tif"),
        [
            ("PRE_OPEN", TIF.DAY),
            ("OPENING_AUCTION", TIF.ATO),
            ("CLOSING_AUCTION", TIF.ATC),
        ],
    )
    def test_auction_orders_straddle_the_reference(self, phase: str, tif: TIF) -> None:
        st = _st(indicative_price=1000)
        prices = set()
        for seed in range(200):
            _, out = _orders(
                ExecutionSpec(auction_participation=1.0, offset_ticks=1),
                st=st,
                phase=phase,
                seed=seed,
                side="BUY",
            )
            [o] = out
            assert (o.order_type, o.tif) == (OrderType.LIMIT, tif)
            prices.add(o.price_ticks)
        assert min(prices) < 1000 < max(prices)  # some buyers cross the reference

    def test_participation_zero_sits_out(self) -> None:
        _, out = _orders(
            ExecutionSpec(auction_participation=0.0), phase="OPENING_AUCTION"
        )
        assert out == []

    @pytest.mark.parametrize(
        "style", ["passive", "marketable", "sweep", "iceberg", "twap"]
    )
    def test_a_halt_call_gets_a_straddling_day_limit(self, style: str) -> None:
        # No indicative during a CB halt: the halted book's mid is the anchor.
        st = _st(halted=True, halt_source="CB")
        prices = set()
        for seed in range(200):
            _, out = _orders(
                ExecutionSpec(style=style, auction_participation=1.0, offset_ticks=1),
                st=st,
                phase="HALTED",
                seed=seed,
            )
            [o] = out
            assert (o.order_type, o.tif) == (OrderType.LIMIT, TIF.DAY)
            prices.add(o.price_ticks)
        assert min(prices) < 1000 < max(prices)

    def test_a_halt_call_honours_participation_and_the_collar(self) -> None:
        st = _st(halted=True, halt_source="CB", collar_dynamic_pct=0.001)
        _, out = _orders(
            ExecutionSpec(auction_participation=0.0), st=st, phase="HALTED"
        )
        assert out == []
        band = st.collar_band()
        assert band is not None
        for seed in range(50):
            _, [o] = _orders(
                ExecutionSpec(auction_participation=1.0, offset_ticks=10),
                st=st,
                phase="HALTED",
                seed=seed,
            )
            assert o.price_ticks is not None and band[0] <= o.price_ticks <= band[1]

    def test_sweep_style_becomes_a_limit_in_auctions(self) -> None:
        _, [o] = _orders(
            ExecutionSpec(style="sweep", auction_participation=1.0),
            phase="CLOSING_AUCTION",
        )
        assert o.order_type == OrderType.LIMIT and o.tif == TIF.ATC


class TestTwap:
    def test_parent_is_sliced_over_the_horizon(self) -> None:
        spec = ExecutionSpec(
            style="twap", slices=4, horizon_sec=40.0, child_style="passive"
        )
        ex = Executor(spec)
        tags = TagFactory("AI001")
        rng = random.Random(1)
        st = _st()
        first = ex.orders_for(
            Intent("AAPL", "BUY", 0.1), st, 10, "CONTINUOUS", 0.0, rng, tags
        )
        assert [o.qty for o in first] == [3]
        assert ex.due_twap_slices({"AAPL": st}, "CONTINUOUS", 5.0, rng, tags) == []
        sizes = [
            o.qty
            for t in (10.0, 20.0, 30.0)
            for o in ex.due_twap_slices({"AAPL": st}, "CONTINUOUS", t, rng, tags)
        ]
        assert [3] + sizes == [3, 3, 2, 2]
        assert sum([3] + sizes) == 10
        assert ex.twaps == {}

    def test_second_intent_does_not_start_a_second_parent(self) -> None:
        ex = Executor(ExecutionSpec(style="twap", slices=5, horizon_sec=50))
        tags, rng = TagFactory("AI001"), random.Random(1)
        ex.orders_for(
            Intent("AAPL", "BUY", 0.1), _st(), 100, "CONTINUOUS", 0.0, rng, tags
        )
        again = ex.orders_for(
            Intent("AAPL", "SELL", 0.1), _st(), 100, "CONTINUOUS", 1.0, rng, tags
        )
        assert again == [] and ex.twaps["AAPL"].side == "BUY"

    def test_slices_pause_outside_continuous(self) -> None:
        ex = Executor(ExecutionSpec(style="twap", slices=2, horizon_sec=10))
        tags, rng = TagFactory("AI001"), random.Random(1)
        ex.orders_for(
            Intent("AAPL", "BUY", 0.1), _st(), 10, "CONTINUOUS", 0.0, rng, tags
        )
        assert (
            ex.due_twap_slices({"AAPL": _st()}, "CLOSING_AUCTION", 100.0, rng, tags)
            == []
        )

    def test_cancel_twaps(self) -> None:
        ex = Executor(ExecutionSpec(style="twap"))
        ex.orders_for(
            Intent("AAPL", "BUY", 0.1),
            _st(),
            10,
            "CONTINUOUS",
            0.0,
            random.Random(1),
            TagFactory("A"),
        )
        ex.cancel_twaps()
        assert ex.twaps == {}


def test_tags_fit_alf_charset() -> None:
    allowed = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_.")
    tags = TagFactory("ai001")
    t = ""
    for _ in range(5000):
        t = tags()
    assert set(t) <= allowed and len(t) <= 64 and t == "AI001-1388"


def test_tags_differ_between_starts() -> None:
    """2026-11-02: a restarted swarm began at 1 again and reused OCO ids."""
    allowed = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_.")
    first, second = TagFactory("AI001", "AAA"), TagFactory("AI001", "AAB")
    assert first() == "AI001-AAA-1" and first() != second()
    assert set(TagFactory("AI001", RUN_TOKEN)()) <= allowed


class TestComboFor:
    """The ``combo`` style: a BasketIntent as one all-or-none combo."""

    def _symbols(self) -> dict[str, SymbolState]:
        out = {}
        for sym in ("A", "B", "C"):
            st = SymbolState(sym)
            st.best_bid, st.best_ask, st.bid_qty, st.ask_qty = 990, 1010, 30, 20
            out[sym] = st
        return out

    def _combo(
        self, symbols: dict[str, SymbolState], phase: str = "CONTINUOUS"
    ) -> NewCombo | None:
        intent = BasketIntent("hedged", (("A", "BUY"), ("B", "SELL"), ("C", "SELL")))
        qtys = {"A": 50, "B": 25, "C": 5}
        ex = Executor(ExecutionSpec(style="combo"))
        return ex.combo_for(intent, symbols, qtys, phase, TagFactory("AI001"))

    def test_each_leg_at_its_touch_capped_to_the_touch_size(self) -> None:
        combo = self._combo(self._symbols())
        assert combo is not None and combo.tif == TIF.DAY and combo.symbol == "A"
        assert [(x.symbol, x.side, x.price_ticks, x.qty) for x in combo.legs] == [
            ("A", "BUY", 1010, 20),  # the ask holds 20
            ("B", "SELL", 990, 25),
            ("C", "SELL", 990, 5),
        ]

    @pytest.mark.parametrize("phase", [p for p in PHASES if p != "CONTINUOUS"])
    def test_only_in_continuous_trading(self, phase: str) -> None:
        assert self._combo(self._symbols(), phase) is None

    def test_one_unsendable_leg_drops_the_basket(self) -> None:
        for change in ("halt", "no touch", "empty touch", "unknown"):
            symbols = self._symbols()
            if change == "halt":
                symbols["C"].halted = True
            elif change == "no touch":
                symbols["B"].best_bid = None
            elif change == "empty touch":
                symbols["A"].ask_qty = 0
            else:
                del symbols["C"]
            assert self._combo(symbols) is None, change
