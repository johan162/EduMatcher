"""ai_trader.agent: decisions, risk, housekeeping, protection, events."""

from __future__ import annotations

import math
from dataclasses import replace
from typing import Any

import pytest

from edumatcher.ai_trader.actions import (
    AmendOrder,
    CancelOco,
    CancelOrder,
    NewCombo,
    NewOco,
    NewOrder,
)
from edumatcher.ai_trader.agent import Agent, intraday_multiplier
from edumatcher.ai_trader.market_state import MarketState
from edumatcher.ai_trader.orders import LiveOrder, OrderState
from edumatcher.ai_trader.preset import TempoSpec, get_preset
from edumatcher.ai_trader.risk import RiskSpec
from edumatcher.models.order import TIF, OrderType


def _market(
    symbols: tuple[str, ...] = ("AAPL", "MSFT"), session: str = "CONTINUOUS"
) -> MarketState:
    m = MarketState()
    m.on_session_status({"state": session, "sessions_enabled": True}, wall=0.0)
    for sym in symbols:
        st = m.get(sym)
        st.best_bid, st.best_ask, st.last_trade = 990, 1010, 1000
    return m


def _agent(preset: str = "noise-retail", **risk: Any) -> Agent:
    p = get_preset(preset)
    if risk:
        p = replace(p, risk=replace(p.risk, **risk))
    # very fast tempo so tests need few steps
    p = replace(
        p,
        tempo=TempoSpec(
            600.0, p.tempo.size_min, p.tempo.size_max, p.tempo.size_distribution
        ),
    )
    return Agent("AI001", p, ["AAPL", "MSFT"], seed=3, now=0.0)


def _run(
    agent: Agent, market: MarketState, seconds: float, dt: float = 0.05, t0: float = 0.0
):
    out = []
    t = t0
    while t < t0 + seconds:
        out += agent.step(t, t, market)
        t += dt
    return out


def _ack_all(agent: Agent, actions: list) -> None:
    for i, a in enumerate(actions):
        if isinstance(a, NewOrder):
            agent.on_ack(
                0.0,
                order_id=f"E{a.tag}",
                tag=a.tag,
                accepted=True,
                code=None,
                reason="",
                request_tag=None,
            )


class TestDeterminism:
    def test_same_seed_same_actions(self) -> None:
        a = _run(_agent(), _market(), 30)
        b = _run(_agent(), _market(), 30)
        assert a and a == b

    def test_different_seed_differs(self) -> None:
        p = get_preset("noise-retail")
        x = _run(Agent("AI001", p, ["AAPL", "MSFT"], 1, 0.0), _market(), 120)
        y = _run(Agent("AI001", p, ["AAPL", "MSFT"], 2, 0.0), _market(), 120)
        assert x != y


class TestGating:
    def test_closed_market_does_nothing(self) -> None:
        assert _run(_agent(), _market(session="CLOSED"), 30) == []

    def test_breaker_pauses_decisions(self) -> None:
        agent = _agent()
        for _ in range(agent.breaker.max_rejects):
            agent.on_ack(
                0.0,
                order_id="x",
                tag=None,
                accepted=False,
                code="PRICE_OUT_OF_RANGE",
                reason="bad",
                request_tag=None,
            )
        assert agent.stats.breaker_trips == 1
        assert _run(agent, _market(), 4.0, t0=0.0) == []

    @pytest.mark.parametrize("code", ["ORDER_NOT_FOUND", "MARKET_CLOSED"])
    def test_benign_rejects_do_not_trip(self, code: str) -> None:
        agent = _agent()
        for _ in range(100):
            agent.on_ack(
                0.0,
                order_id="x",
                tag=None,
                accepted=False,
                code=code,
                reason="",
                request_tag=None,
            )
        assert agent.stats.breaker_trips == 0

    def test_refused_cancel_is_not_counted_as_reject(self) -> None:
        agent = _agent()
        agent.on_ack(
            0.0,
            order_id="E1",
            tag=None,
            accepted=False,
            code="NOT_OWNER",
            reason="",
            request_tag="CXL-AI001-1",
        )
        assert sum(agent.stats.rejected.values()) == 0

    @pytest.mark.parametrize("order_id", ["E-D", None])
    def test_a_cancel_refused_for_another_reason_leaves_the_order_live(
        self, order_id: str | None
    ) -> None:
        """wp13 soak: pm-alf-gwy refused cancels with RATE_LIMITED (an ERR
        with no order id). The order stayed live in the engine, but the agent
        kept it CANCEL_PENDING and forgot it 15 s later. Now it is LIVE again
        at once, and the next sweep decides again."""
        agent = _agent()
        o = LiveOrder(
            "D", "AAPL", "BUY", OrderType.LIMIT, TIF.DAY, 5, 5, 900, 0.0,
            order_id="E-D", state=OrderState.LIVE,
        )  # fmt: skip
        agent.orders.track(o)
        agent.orders._by_id["E-D"] = "D"
        agent.orders.mark_cancel(o, 1.0)
        agent.on_ack(
            1.1, order_id=order_id, tag=None, accepted=False, code="RATE_LIMITED",
            reason="Too many commands per second", request_tag="CXL-D",
        )  # fmt: skip
        assert agent.orders.orders["D"] is o
        assert o.state == OrderState.LIVE and o.cancel_sent_at is None

    def test_a_gateway_order_not_found_on_a_cancel_drops_the_order_by_tag(
        self,
    ) -> None:
        agent = _agent()
        o = LiveOrder(
            "D", "AAPL", "BUY", OrderType.LIMIT, TIF.DAY, 5, 5, 900, 0.0,
            order_id="E-D", state=OrderState.LIVE,
        )  # fmt: skip
        agent.orders.track(o)
        agent.orders.mark_cancel(o, 1.0)
        agent.on_ack(
            1.1, order_id=None, tag=None, accepted=False, code="ORDER_NOT_FOUND",
            reason="", request_tag="CXL-D",
        )  # fmt: skip
        assert agent.orders.orders == {}


class TestRisk:
    def test_position_limit_counts_open_orders(self) -> None:
        agent = _agent(
            max_position=30, max_live_orders_per_symbol=100, max_order_age_sec=1e9
        )
        actions = _run(agent, _market(), 60)
        new = [a for a in actions if isinstance(a, NewOrder)]
        for sym in ("AAPL", "MSFT"):
            for side in ("BUY", "SELL"):
                assert (
                    sum(a.qty for a in new if a.symbol == sym and a.side == side) <= 30
                )

    def test_live_order_cap(self) -> None:
        agent = _agent(max_live_orders_per_symbol=1, max_order_age_sec=1e9)
        actions = _run(agent, _market(), 60)
        _ack_all(agent, actions)
        assert all(len(agent.orders.live(s)) <= 1 for s in ("AAPL", "MSFT"))


class TestHousekeeping:
    def test_old_orders_are_cancelled_once(self) -> None:
        agent = _agent(max_order_age_sec=5.0, max_live_orders_per_symbol=1)
        m = _market()
        first = _run(agent, m, 1.0)
        _ack_all(agent, first)
        later = _run(agent, m, 10.0, t0=1.0)
        cancels = [a for a in later if isinstance(a, CancelOrder)]
        assert cancels
        assert len({c.order_id for c in cancels}) == len(cancels)

    def test_pre_open_orders_wait_for_the_uncross(self) -> None:
        """Pre-open lasts 25 min, an order's age limit 20-120 s: swept in a
        call phase, no DAY order ever reached the opening uncross (sim run
        2026-10-28: all 55 792 cancelled). Left over after it, they go."""
        agent = _agent(max_order_age_sec=5.0, max_live_orders_per_symbol=1)
        m = _market(session="PRE_OPEN")
        first = _run(agent, m, 1.0)
        sent = {f"E{a.tag}" for a in first if isinstance(a, NewOrder)}
        assert sent
        _ack_all(agent, first)
        later = _run(agent, m, 30.0, t0=1.0)
        assert not any(isinstance(a, CancelOrder) for a in later)
        m.on_session_state({"state": "CONTINUOUS"}, wall=31.0)
        after = _run(agent, m, 2.0, t0=31.0)
        assert sent <= {a.order_id for a in after if isinstance(a, CancelOrder)}

    @pytest.mark.parametrize("phase", ["OPENING_AUCTION", "CLOSING_AUCTION"])
    def test_a_resting_day_order_stays_through_an_auction_call(
        self, phase: str
    ) -> None:
        """Far behind the touch and past its age, but in the call it waits
        for the uncross."""
        agent = _agent(max_order_age_sec=5.0, max_live_orders_per_symbol=1)
        agent.orders.track(
            LiveOrder(
                "D", "AAPL", "BUY", OrderType.LIMIT, TIF.DAY, 5, 5, 900, 0.0,
                order_id="E-D", state=OrderState.LIVE,
            )
        )  # fmt: skip
        out = _run(agent, _market(("AAPL",), session=phase), 30.0)
        assert not any(isinstance(a, CancelOrder) for a in out)

    def test_unacked_orders_are_not_cancelled_by_id(self) -> None:
        agent = _agent(max_order_age_sec=1.0)
        later = _run(agent, _market(), 10.0)
        assert not any(isinstance(a, CancelOrder) for a in later)

    def test_unanswered_cancel_is_forgotten(self) -> None:
        agent = _agent(max_order_age_sec=1.0, max_live_orders_per_symbol=1)
        # Every stale order cancelled, none re-priced instead.
        agent.preset = replace(
            agent.preset, execution=replace(agent.preset.execution, amend_fraction=0.0)
        )
        m = _market()
        _ack_all(agent, _run(agent, m, 0.5))
        _run(agent, m, 2.0, t0=0.5)
        n_pending = sum(
            1 for o in agent.orders.orders.values() if o.state.value == "CANCEL_PENDING"
        )
        assert n_pending
        agent.preset = replace(
            agent.preset, tempo=TempoSpec(0.01, 1, 1)
        )  # stop new orders
        agent.next_decision_at = 1e9
        _run(agent, m, 20.0, t0=2.5, dt=0.5)
        assert agent.orders.orders == {}


class TestLongOrders:
    def _gtc_agent(self) -> Agent:
        p = get_preset("noise-retail")
        p = replace(p, execution=replace(p.execution, gtc_fraction=1.0))
        p = replace(p, risk=replace(p.risk, max_order_age_sec=1.0))
        p = replace(p, tempo=TempoSpec(600.0, 1, 5, "balanced"))
        return Agent("AI001", p, ["AAPL"], seed=3, now=0.0)

    def test_one_long_order_per_symbol_and_it_is_never_cancelled(self) -> None:
        agent, m = self._gtc_agent(), _market(("AAPL",))
        first = _run(agent, m, 3.0)
        _ack_all(agent, first)
        later = _run(agent, m, 30.0, t0=3.0)
        _ack_all(agent, later)
        sent = [a for a in first + later if isinstance(a, NewOrder)]
        assert sum(a.tif == TIF.GTC for a in sent) == 1
        assert any(a.tif == TIF.DAY for a in sent)  # the others were downgraded
        gtc = [o for o in agent.orders.orders.values() if o.tif == TIF.GTC]
        assert len(gtc) == 1
        cancelled = {a.order_id for a in later if isinstance(a, CancelOrder)}
        assert f"E{gtc[0].tag}" not in cancelled

    def test_long_orders_do_not_use_up_the_live_order_cap(self) -> None:
        agent = _agent(max_live_orders_per_symbol=1, max_order_age_sec=1e9)
        agent.orders.track(
            LiveOrder("G", "AAPL", "BUY", OrderType.LIMIT, TIF.GTC, 5, 5, 900, 0.0)
        )
        actions = _run(agent, _market(("AAPL",)), 20.0)
        assert any(isinstance(a, NewOrder) for a in actions)


class TestProtection:
    def _filled(self, preset: str, qty: int = 100) -> tuple[Agent, MarketState]:
        agent = _agent(preset)
        agent.next_decision_at = 1e9  # no trading decisions, protection only
        agent.on_fill(
            order_id="E1",
            tag=None,
            symbol="AAPL",
            side="BUY",
            fill_qty=qty,
            fill_price_ticks=1000,
            remaining=0,
        )
        m = _market()
        for sym in m.symbols:  # it has traded in this continuous phase
            _print(m, sym, 10.00)
        return agent, m

    def test_stop(self) -> None:
        agent, m = self._filled("trend-follower")
        [o] = agent.step(0.0, 0.0, m)
        assert isinstance(o, NewOrder)
        assert (o.order_type, o.side, o.qty) == (OrderType.STOP, "SELL", 100)
        assert o.stop_price_ticks == math.floor(
            1000 * (1 - agent.preset.risk.protection_pct)
        )

    def test_stop_limit(self) -> None:
        agent, m = self._filled("block-taker")
        [o] = agent.step(0.0, 0.0, m)
        assert o.order_type == OrderType.STOP_LIMIT  # type: ignore[union-attr]
        assert o.price_ticks < o.stop_price_ticks  # type: ignore[union-attr,operator]

    def _collared(self, dynamic_pct: float) -> tuple[Agent, MarketState]:
        agent, m = self._filled("block-taker")
        m.symbols["AAPL"].collar_dynamic_pct = dynamic_pct
        return agent, m

    def test_stop_limit_outside_the_band_is_sent_as_a_stop(self) -> None:
        """WP-AIS09: a stop the dynamic band does not reach (wp20: the
        protection's limit 4.3 % and stop 5.7 % off the last trade, the band
        ±3 %) would put the limit at the band's edge, where a band that has
        moved refuses it. The position is protected by a plain STOP."""
        agent, m = self._collared(0.03)  # agent band 973..1027
        [o] = agent.step(0.0, 0.0, m)
        assert isinstance(o, NewOrder)
        pct = agent.preset.risk.protection_pct
        assert (o.order_type, o.side, o.qty, o.price_ticks) == (OrderType.STOP, "SELL", 100, None)  # fmt: skip
        assert o.stop_price_ticks == math.floor(1000 * (1 - pct)) < 973
        assert agent.stats.order_types == {"STOP/DAY": 1}

    def test_stop_limit_inside_the_band_stays_a_stop_limit(self) -> None:
        """WP-AIS09: with the stop inside the band the stop-limit is sent,
        its limit inside the band too."""
        agent, m = self._collared(0.20)  # agent band 820..1180
        [o] = agent.step(0.0, 0.0, m)
        assert isinstance(o, NewOrder) and o.order_type == OrderType.STOP_LIMIT
        assert o.stop_price_ticks is not None and o.price_ticks is not None
        assert 820 <= o.price_ticks < o.stop_price_ticks

    def test_trailing(self) -> None:
        agent, m = self._filled("scalper")
        [o] = agent.step(0.0, 0.0, m)
        assert o.order_type == OrderType.TRAILING_STOP and o.trail_offset_ticks == 10  # type: ignore[union-attr]

    def test_bracket_is_one_oco_with_tracked_legs(self) -> None:
        agent, m = self._filled("contrarian")
        [o] = agent.step(0.0, 0.0, m)
        assert isinstance(o, NewOco)
        assert o.leg1.order_type == OrderType.LIMIT and o.leg1.price_ticks > 1000  # type: ignore[operator]
        assert o.leg2.order_type == OrderType.STOP and o.leg2.stop_price_ticks < 1000  # type: ignore[operator]
        assert len(agent.orders.live("AAPL", None)) == 2
        # Position grows: the bracket is cancelled as one OCO, then replaced.
        agent.on_oco_ack(o.tag, True, ("L1", "L2"), "")
        agent.on_fill(
            order_id="E2",
            tag=None,
            symbol="AAPL",
            side="BUY",
            fill_qty=50,
            fill_price_ticks=1000,
            remaining=0,
        )
        out = agent.step(1.0, 1.0, m)
        assert out == [CancelOco(tag=o.tag, symbol="AAPL")]

    def test_a_shut_collar_protects_with_a_plain_stop(self) -> None:
        """X88: when the engine's bands do not meet (a last trade 25 % above
        the static reference), a bracket's limit leg would be refused. The
        position is protected by a plain STOP, which has no price."""
        agent, m = self._filled("contrarian")
        st = m.symbols["AAPL"]
        st.collar_static_pct, st.collar_dynamic_pct, st.static_ref = 0.2, 0.03, 800
        assert st.collar_shut()
        [o] = agent.step(0.0, 0.0, m)
        assert isinstance(o, NewOrder)
        assert (o.order_type, o.side, o.price_ticks) == (OrderType.STOP, "SELL", None)

    def test_short_position_protects_with_a_buy_above(self) -> None:
        agent = _agent("trend-follower")
        agent.next_decision_at = 1e9
        agent.on_fill(
            order_id="E1",
            tag=None,
            symbol="AAPL",
            side="SELL",
            fill_qty=10,
            fill_price_ticks=1000,
            remaining=0,
        )
        m = _market()
        _print(m, "AAPL", 10.00)  # traded in this continuous phase
        [o] = agent.step(0.0, 0.0, m)
        assert o.side == "BUY" and o.stop_price_ticks > 1010  # type: ignore[union-attr,operator]

    def test_no_protection_outside_continuous(self) -> None:
        agent, _ = self._filled("trend-follower")
        assert agent.step(0.0, 0.0, _market(session="CLOSING_AUCTION")) == []

    def test_flat_position_cancels_protection(self) -> None:
        agent, m = self._filled("trend-follower")
        [o] = agent.step(0.0, 0.0, m)
        agent.on_ack(
            0.0,
            order_id="S1",
            tag=o.tag,
            accepted=True,
            code=None,
            reason="",
            request_tag=None,
        )
        agent.on_fill(
            order_id="E9",
            tag=None,
            symbol="AAPL",
            side="SELL",
            fill_qty=100,
            fill_price_ticks=1000,
            remaining=0,
        )
        assert agent.step(2.0, 2.0, m) == [
            CancelOrder(order_id="S1", tag=o.tag, symbol="AAPL")
        ]

    def test_replacement_is_rate_limited(self) -> None:
        agent, m = self._filled("trend-follower")
        [o] = agent.step(0.0, 0.0, m)
        agent.on_done(order_id=None, tag=o.tag)
        assert agent.step(1.5, 1.5, m) == []  # within PROTECTION_INTERVAL
        assert len(agent.step(6.0, 6.0, m)) == 1


class TestArrivals:
    def test_poisson_rate_and_exponential_gaps(self) -> None:
        p = replace(get_preset("noise-retail"), tempo=TempoSpec(60.0, 1, 1))  # 1/s
        agent = Agent("AI001", p, ["AAPL"], seed=11, now=0.0)
        gaps = [agent._interval(1.0) for _ in range(20_000)]
        mean = sum(gaps) / len(gaps)
        assert mean == pytest.approx(1.0, rel=0.03)
        # Exponential: P(gap > mean) = e^-1
        assert sum(g > 1.0 for g in gaps) / len(gaps) == pytest.approx(
            math.exp(-1), abs=0.01
        )

    def test_rate_scale_and_ceiling(self) -> None:
        p = replace(get_preset("noise-retail"), tempo=TempoSpec(60.0, 1, 1))
        agent = Agent("AI001", p, ["AAPL"], seed=11, now=0.0)
        agent.rate_scale = 4.0
        assert sum(
            agent._interval(1.0) for _ in range(20_000)
        ) / 20_000 == pytest.approx(0.25, rel=0.05)
        agent.rate_scale = 1e6
        assert sum(
            agent._interval(1.0) for _ in range(20_000)
        ) / 20_000 == pytest.approx(0.1, rel=0.05)


class TestIntraday:
    def test_u_shape(self) -> None:
        m = _market()
        m.phase_since, m.next_at = 0.0, 100.0
        ends = intraday_multiplier(m, 0.0), intraday_multiplier(m, 100.0)
        mid = intraday_multiplier(m, 50.0)
        assert (
            ends[0] == pytest.approx(2.2 * 15 / 17 * 1.4 / 1.3) and ends[1] == ends[0]
        )
        assert mid == pytest.approx(0.6 * 15 / 17)
        avg = sum(intraday_multiplier(m, x / 10) for x in range(1001)) / 1001
        assert avg == pytest.approx(1.0 + (1.4 / 1.3 - 1) * 0.52 * 15 / 17, abs=0.01)

    def test_unknown_boundaries_or_other_phase(self) -> None:
        assert intraday_multiplier(_market(), 5.0) == 1.0
        m = _market(session="PRE_OPEN")
        m.phase_since, m.next_at = 0.0, 100.0
        assert intraday_multiplier(m, 0.0) == 1.0


def test_summary_mentions_preset_and_types() -> None:
    agent = _agent()
    _run(agent, _market(), 5)
    s = agent.summary()
    assert "preset=noise-retail" in s and "types=LIMIT/DAY:" in s


def test_session_close_drops_twaps() -> None:
    agent = _agent("institutional")
    market = _market()
    for st in market.symbols.values():
        st.true_value = 1100.0  # 10% above the market: the value agent buys
    _run(agent, market, 10)
    assert agent.executor.twaps
    agent.on_session_closed()
    assert agent.executor.twaps == {}


def test_riskspec_defaults() -> None:
    assert RiskSpec().protection == "none"


def test_fok_kill_is_not_a_reject() -> None:
    agent = _agent()
    for _ in range(100):
        agent.on_ack(
            0.0,
            order_id="x",
            tag=None,
            accepted=False,
            code="INSUFFICIENT_LIQUIDITY",
            reason="Insufficient liquidity",
            request_tag=None,
        )
    assert agent.stats.killed == 100
    assert sum(agent.stats.rejected.values()) == 0 and agent.stats.breaker_trips == 0


class TestEndOfDay:
    def _order(self, tag: str, tif: TIF) -> LiveOrder:
        return LiveOrder(tag, "AAPL", "BUY", OrderType.LIMIT, tif, 5, 5, 990, 0.0)

    def test_drops_expired_orders_and_reports_the_day(self) -> None:
        agent, market = _agent(), _market()
        agent.orders.track(self._order("D", TIF.DAY))
        agent.orders.track(self._order("A", TIF.ATC))
        agent.orders.track(self._order("G", TIF.GTC))
        agent.stats.submitted = 3
        # bought 10 @ 9.80, sold 4 @ 10.10 -> realized 4 x 0.30
        agent.on_fill(
            order_id=None,
            tag=None,
            symbol="AAPL",
            side="BUY",
            fill_qty=10,
            fill_price_ticks=980,
            remaining=None,
        )
        agent.on_fill(
            order_id=None,
            tag=None,
            symbol="AAPL",
            side="SELL",
            fill_qty=4,
            fill_price_ticks=1010,
            remaining=None,
        )
        day = agent.end_of_day(market)
        assert list(agent.orders.orders) == ["G"]
        assert day["unseen_expiries"] == 2 and day["gtc_orders"] == 1
        assert (day["submitted"], day["fills"], day["filled_qty"]) == (3, 2, 14)
        assert day["gross_position"] == 6
        assert day["pnl_realized"] == pytest.approx(1.20)
        # 6 left at 9.80, marked at the last trade 10.00
        assert day["pnl_mtm"] == pytest.approx(1.20 + 6 * 0.20)

        agent.stats.submitted = 5
        nxt = agent.end_of_day(market)
        assert (nxt["submitted"], nxt["fills"], nxt["unseen_expiries"]) == (2, 0, 0)


class TestAmendsCombosAndSmp:
    """S27: what the sim never exercised before -- amends, combos, explicit
    SMP modes."""

    def _agent_with(self, **execution: Any) -> Agent:
        agent = _agent(max_live_orders_per_symbol=1, max_order_age_sec=1.0)
        agent.preset = replace(agent.preset, execution=replace(agent.preset.execution, **execution))  # fmt: skip
        agent.executor.spec = agent.preset.execution
        return agent

    def test_a_preset_smp_mode_rides_on_every_order(self) -> None:
        agent = self._agent_with(smp="CANCEL_BOTH")
        sent = [a for a in _run(agent, _market(), 5.0) if isinstance(a, NewOrder)]
        assert sent and {a.smp for a in sent} == {"CANCEL_BOTH"}

    def test_a_stale_limit_is_repriced_to_the_touch_instead_of_cancelled(self) -> None:
        agent = self._agent_with(amend_fraction=1.0)
        m = _market()
        _ack_all(agent, _run(agent, m, 0.5))
        for st in m.symbols.values():
            st.best_bid, st.best_ask = 995, 1015  # the touch moved
        out = _run(agent, m, 3.0, t0=0.5)
        amends = [a for a in out if isinstance(a, AmendOrder)]
        assert amends and not any(isinstance(a, CancelOrder) for a in out)
        a = amends[0]
        o = agent.orders.orders[a.tag]
        assert o.state == OrderState.AMEND_PENDING
        assert a.price_ticks == (995 if o.side == "BUY" else 1015)
        agent.on_amended(9.0, order_id=a.order_id, tag=a.tag, price_ticks=a.price_ticks, remaining=None)  # fmt: skip
        assert (o.state, o.price_ticks, o.submitted_at) == (OrderState.LIVE, a.price_ticks, 9.0)  # fmt: skip

    def test_an_old_order_still_at_the_touch_is_trimmed_not_repriced(self) -> None:
        agent = self._agent_with(amend_fraction=1.0)
        o = LiveOrder(tag="T1", symbol="AAPL", side="BUY", order_type=OrderType.LIMIT, tif=TIF.DAY, qty=10, remaining=7, price_ticks=990, submitted_at=0.0, order_id="O1", state=OrderState.LIVE)  # fmt: skip
        agent.orders.track(o)
        (a,) = agent._amend(o, {"AAPL": (990, 1010)}, 5.0)
        # Same price, new total = 3 filled + half the 7 unfilled: keeps priority.
        assert a == AmendOrder(order_id="O1", tag="T1", symbol="AAPL", qty=6)
        assert o.state == OrderState.AMEND_PENDING
        o.state, o.remaining = OrderState.LIVE, 1
        assert agent._amend(o, {"AAPL": (990, 1010)}, 6.0) == []  # nothing to trim

    def test_a_refused_amend_leaves_the_order_or_drops_it_if_gone(self) -> None:
        agent = self._agent_with(amend_fraction=1.0)
        m = _market()
        _ack_all(agent, _run(agent, m, 0.5))
        for st in m.symbols.values():
            st.best_bid, st.best_ask = 995, 1015
        first, second = [a for a in _run(agent, m, 3.0, t0=0.5) if isinstance(a, AmendOrder)][:2]  # fmt: skip
        for a, code in ((first, "PRICE_OUT_OF_RANGE"), (second, "ORDER_NOT_FOUND")):
            agent.on_ack(4.0, order_id=a.order_id, tag=None, accepted=False, code=code, reason="", request_tag=f"AMD-{a.tag}")  # fmt: skip
        assert agent.orders.orders[first.tag].state == OrderState.LIVE
        assert second.tag not in agent.orders.orders

    def test_a_combo_pairs_the_intent_with_the_other_side_elsewhere(self) -> None:
        agent = self._agent_with(combo_fraction=1.0)
        combos = [a for a in _run(agent, _market(), 5.0) if isinstance(a, NewCombo)]
        assert combos
        c = combos[0]
        one, two = c.legs
        assert one.symbol != two.symbol and {one.side, two.side} == {"BUY", "SELL"}
        for leg in c.legs:
            assert leg.price_ticks == (
                1010 if leg.side == "BUY" else 990
            )  # at the touch


class TestComboTrader:
    """The ``combo-trader`` preset: multi-leg all-or-none baskets."""

    SYMBOLS = ("AAPL", "MSFT", "IBM", "ORCL", "SAP", "INTC")

    def _agent(self, **risk: Any) -> Agent:
        p = get_preset("combo-trader")
        p = replace(p, risk=replace(p.risk, **risk))
        p = replace(p, tempo=TempoSpec(decisions_per_min=600, size_min=40, size_max=200))  # fmt: skip
        return Agent("AI001", p, list(self.SYMBOLS), seed=3, now=0.0)

    def _market(self) -> MarketState:
        m = _market(self.SYMBOLS)
        for st in m.symbols.values():
            st.bid_qty = st.ask_qty = 100
        m.sectors = {"a": frozenset(self.SYMBOLS[:3]), "b": frozenset(self.SYMBOLS[3:])}
        return m

    def test_sends_only_combos_of_two_to_five_mixed_legs(self) -> None:
        agent = self._agent()
        out = _run(agent, self._market(), 20.0)
        assert out and all(isinstance(a, NewCombo) for a in out)
        assert {len(c.legs) for c in out} == {2, 3, 4, 5}
        assert {leg.side for c in out for leg in c.legs} == {"BUY", "SELL"}
        for c in out:
            symbols = [leg.symbol for leg in c.legs]
            assert len(set(symbols)) == len(symbols) and c.symbol == symbols[0]
        assert agent.stats.combos == len(out)

    def test_a_leg_without_room_under_the_position_limit_drops_the_basket(self) -> None:  # fmt: skip
        agent = self._agent(max_position=1)
        # a quarter of 40+ is 10+ per leg; only 1 fits: every leg is clamped to 1
        out = _run(agent, self._market(), 5.0)
        assert out and all(leg.qty == 1 for c in out for leg in c.legs)
        for sym in self.SYMBOLS:
            agent.orders.position(sym).qty = 1
        longs = [
            c
            for c in _run(agent, self._market(), 5.0, t0=5.0)
            if any(leg.side == "BUY" for leg in c.legs)
        ]
        assert not longs  # no basket may buy what the agent is full of


class TestCircuitBreakerHalt:
    """A CB halt is the symbol's reopening auction: the agents supply its
    interest. Sim run 2026-11-21: with nobody sending anything during a
    halt, all 300 reopenings were no-cross."""

    def _agent(self, preset: str = "noise-retail") -> Agent:
        agent = _agent(preset, max_order_age_sec=5.0)
        execution = replace(
            agent.preset.execution, auction_participation=1.0, combo_fraction=1.0
        )
        agent.preset = replace(agent.preset, execution=execution)
        agent.executor.spec = execution
        return agent

    def _halted(self, source: str) -> MarketState:
        m = _market()
        for sym in ("AAPL", "MSFT"):
            m.on_halt(sym, True, source)
        return m

    def test_a_cb_halted_symbol_gets_resting_day_limits(self) -> None:
        out = _run(self._agent(), self._halted("CB"), 5.0)
        assert out
        assert all(isinstance(a, NewOrder) for a in out)  # no combo
        assert {(a.order_type, a.tif) for a in out} == {(OrderType.LIMIT, TIF.DAY)}

    def test_an_operator_halt_is_left_alone(self) -> None:
        assert _run(self._agent(), self._halted("ADMIN"), 5.0) == []

    def test_no_protection_on_a_cb_halted_symbol(self) -> None:
        agent = self._agent("trend-follower")
        agent.next_decision_at = 1e9
        agent.on_fill(
            order_id="E1",
            tag=None,
            symbol="AAPL",
            side="BUY",
            fill_qty=100,
            fill_price_ticks=1000,
            remaining=0,
        )
        assert agent.step(0.0, 0.0, self._halted("CB")) == []

    def test_a_halt_order_waits_for_the_reopen(self) -> None:
        """Past its age and far from the touch, it is not swept while the
        halt lasts; after the reopen the normal sweep takes it."""
        agent = self._agent()
        agent.next_decision_at = 1e9
        agent.orders.track(
            LiveOrder(
                "D", "AAPL", "BUY", OrderType.LIMIT, TIF.DAY, 5, 5, 900, 0.0,
                order_id="E-D", state=OrderState.LIVE,
            )
        )  # fmt: skip
        m = self._halted("CB")
        assert not any(isinstance(a, CancelOrder) for a in _run(agent, m, 30.0))
        m.on_halt("AAPL", False)
        after = _run(agent, m, 2.0, t0=30.0)
        assert [a.order_id for a in after if isinstance(a, CancelOrder)] == ["E-D"]

    def test_an_operator_halt_does_not_shield_from_the_sweep(self) -> None:
        agent = self._agent()
        agent.next_decision_at = 1e9
        agent.orders.track(
            LiveOrder(
                "D", "AAPL", "BUY", OrderType.LIMIT, TIF.DAY, 5, 5, 900, 0.0,
                order_id="E-D", state=OrderState.LIVE,
            )
        )  # fmt: skip
        out = _run(agent, self._halted("ADMIN"), 10.0)
        assert [a.order_id for a in out if isinstance(a, CancelOrder)] == ["E-D"]


class TestHaltClockScale:
    """A halt cut to 1/time_scale by the engine's ``time_scale`` gets
    time_scale times the decisions per second, so its reopening call collects
    what an unscaled one would. Soak WP-TS03 (x24): 52 % of the reopen
    auctions ended without a cross while the agents kept wall-clock pace."""

    SYMBOLS = tuple(f"S{i}" for i in range(10))

    def _orders_on_halted(self, time_scale: int, source: str = "CB") -> int:
        p = get_preset("noise-retail")
        p = replace(
            p,
            tempo=TempoSpec(60.0, 1, 5, p.tempo.size_distribution),
            risk=replace(p.risk, max_live_orders_per_symbol=10_000),
            execution=replace(p.execution, auction_participation=1.0),
        )
        agent = Agent("AI001", p, list(self.SYMBOLS), seed=5, now=0.0)
        m = _market(self.SYMBOLS)
        m.time_scale = time_scale
        m.on_halt("S0", True, source)
        out = _run(agent, m, 60.0)
        return sum(1 for a in out if isinstance(a, NewOrder) and a.symbol == "S0")

    def test_a_halted_symbol_gets_time_scale_times_the_orders(self) -> None:
        plain, scaled = self._orders_on_halted(1), self._orders_on_halted(24)
        # 1 decision/s on 10 symbols for 60 s: about 6 unscaled, 144 at x24.
        assert 1 <= plain <= 15
        assert 100 <= scaled <= 200

    def test_an_operator_halt_gets_no_extra_decisions(self) -> None:
        assert self._orders_on_halted(24, source="ADMIN") == 0

    def test_the_halt_clock_stops_at_the_resume(self) -> None:
        agent = _agent()
        m = _market()
        m.time_scale = 24
        m.on_halt("AAPL", True, "CB")
        agent.step(0.0, 0.0, m)
        assert agent.next_halt_decision_at < math.inf
        m.on_halt("AAPL", False)
        agent.step(0.05, 0.05, m)
        assert agent.next_halt_decision_at == math.inf


# --- WP-AIS01: every gateway refusal reaches what it refused ------------------


def _refusal(line: str) -> Any:
    """The event the real transport makes of a pm-alf-gwy line."""
    from edumatcher.ai_trader.transport import AlfTransport, _Session
    from edumatcher.alf_client.connection import AlfConnection
    from edumatcher.alf_client.protocol import parse_response

    msg = parse_response(line)
    assert msg is not None
    session = _Session(AlfConnection("127.0.0.1", 1, "AI001", "x"))
    return AlfTransport._to_event(session, msg)


def _deliver(agent: Agent, event: Any, now: float = 0.0) -> None:
    agent.on_ack(
        now,
        order_id=event.order_id,
        tag=event.tag,
        accepted=event.accepted,
        code=event.code,
        reason=event.reason,
        request_tag=event.request_tag,
    )


_LIMITED = "ERR|CODE=RATE_LIMITED|REJECT_CODE=RATE_LIMITED|DETAIL=Rate limit exceeded"


class TestGatewayRefusals:
    def _bracketed(self) -> tuple[Agent, MarketState, NewOco]:
        agent, m = TestProtection()._filled("contrarian")
        [oco] = agent.step(0.0, 0.0, m)
        assert isinstance(oco, NewOco)
        return agent, m, oco

    def test_a_refused_oco_drops_its_legs_and_protection_is_placed_again(
        self,
    ) -> None:
        agent, m, oco = self._bracketed()
        _deliver(agent, _refusal(f"{_LIMITED}|TAG={oco.tag}"))
        assert agent.orders.orders == {}
        again = [
            a for a in _run(agent, m, 10.0, dt=0.5, t0=0.5) if isinstance(a, NewOco)
        ]
        assert again and again[0].qty == 100

    def test_a_refused_oco_cancel_is_sent_again_not_forgotten(self) -> None:
        agent, m, oco = self._bracketed()
        agent.on_oco_ack(oco.tag, True, ("L1", "L2"), "")
        agent.on_fill(order_id="E2", tag=None, symbol="AAPL", side="BUY", fill_qty=50, fill_price_ticks=1000, remaining=0)  # fmt: skip
        assert agent.step(1.0, 1.0, m) == [CancelOco(tag=oco.tag, symbol="AAPL")]
        assert _refusal(_LIMITED) is None  # no tag: nothing reaches the agent
        out = _run(agent, m, 30.0, dt=0.5, t0=1.5)
        assert not [a for a in out if isinstance(a, NewOco)]  # the legs may be live
        assert CancelOco(tag=oco.tag, symbol="AAPL") in out
        # The engine's answer to a cancel of an OCO that is gone ends it.
        agent.on_oco_ack(oco.tag, False, ("", ""), "OCO not found")
        assert agent.orders.live("AAPL", None) == []
        later = _run(agent, m, 10.0, dt=0.5, t0=32.0)
        assert [a.qty for a in later if isinstance(a, NewOco)] == [150]

    def test_a_refused_amend_leaves_the_order_live_and_is_no_reject(self) -> None:
        agent = _agent()
        o = LiveOrder("AI001-T-1", "AAPL", "BUY", OrderType.LIMIT, TIF.DAY, 10, 10, 990, 0.0, order_id="E1", state=OrderState.LIVE)  # fmt: skip
        agent.orders.track(o)
        agent.orders.mark_amend(o, 0.0)
        _deliver(agent, _refusal(f"{_LIMITED}|TAG=AMD-AI001-T-1"))
        assert o.state == OrderState.LIVE
        assert not agent.stats.rejected and not agent.breaker._times

    def test_a_refused_cancel_leaves_the_order_live(self) -> None:
        agent = _agent()
        o = LiveOrder("AI001-T-1", "AAPL", "BUY", OrderType.LIMIT, TIF.DAY, 10, 10, 990, 0.0, order_id="E1", state=OrderState.LIVE)  # fmt: skip
        agent.orders.track(o)
        agent.orders.mark_cancel(o, 0.0)
        _deliver(agent, _refusal(f"{_LIMITED}|TAG=CXL-AI001-T-1"))
        assert o.state == OrderState.LIVE and not agent.stats.rejected

    def test_a_refused_new_order_is_dropped_and_counted(self) -> None:
        agent = _agent()
        o = LiveOrder("AI001-T-2", "AAPL", "BUY", OrderType.LIMIT, TIF.DAY, 10, 10, 990, 0.0)  # fmt: skip
        agent.orders.track(o)
        _deliver(agent, _refusal(f"{_LIMITED}|TAG=AI001-T-2"))
        assert agent.orders.orders == {}
        assert agent.stats.rejected == {"RATE_LIMITED": 1}


# --- WP-AIS02: amends and pair legs inside the collar and the position limit ---


class TestCollarAndLimits:
    def _collared(self) -> MarketState:
        m = _market()
        for st in m.symbols.values():
            st.collar_dynamic_pct = 0.03  # band 973..1027 around 1000 (x0.9)
        return m

    def test_an_amend_to_a_touch_outside_the_band_goes_to_the_band_edge(self) -> None:
        agent = _agent()
        agent.preset = replace(
            agent.preset,
            execution=replace(agent.preset.execution, amend_fraction=1.0),
        )
        m = self._collared()
        m.symbols["AAPL"].best_bid = (
            950  # a thin book: the bid far below the last trade
        )
        o = LiveOrder("T1", "AAPL", "BUY", OrderType.LIMIT, TIF.DAY, 10, 10, 990, 0.0, order_id="O1", state=OrderState.LIVE)  # fmt: skip
        agent.orders.track(o)
        (a,) = agent._amend(o, {"AAPL": (950, 1010)}, 5.0, market=m)
        assert isinstance(a, AmendOrder)
        assert a.price_ticks == math.ceil(1000 * (1 - 0.03 * 0.9))

    def test_a_pair_leg_respects_the_band_and_the_position_limit(self) -> None:
        agent = _agent(max_position=40)
        agent.preset = replace(
            agent.preset,
            execution=replace(agent.preset.execution, combo_fraction=1.0),
        )
        m = self._collared()
        m.symbols["MSFT"].best_bid = 900  # the pair's SELL leg would be priced here
        m.symbols["MSFT"].best_ask = 905
        agent.on_fill(order_id="X", tag=None, symbol="MSFT", side="SELL", fill_qty=35, fill_price_ticks=1000, remaining=0)  # fmt: skip
        combo = agent._combo("AAPL", "BUY", 100, "CONTINUOUS", m)
        assert combo is not None
        aapl, msft = combo.legs
        assert msft.symbol == "MSFT" and msft.side == "SELL"
        assert msft.qty <= 5  # 35 short already, limit 40
        assert msft.price_ticks >= math.ceil(1000 * (1 - 0.03 * 0.9))


# --- WP-AIS03: protection waits for the day's first trade ----------------------


def _print(m: MarketState, symbol: str, price: float) -> None:
    m.on_trade({"symbol": symbol, "price": price, "quantity": 1, "aggressor_side": "BUY"}, now=0.0)  # fmt: skip


class TestProtectionAtTheOpen:
    def _overnight(self) -> tuple[Agent, MarketState]:
        """A position carried from yesterday; the market has just opened."""
        agent = _agent("value-investor")  # stop_limit protection
        agent.next_decision_at = 1e9
        agent.on_fill(order_id="E1", tag=None, symbol="AAPL", side="BUY", fill_qty=100, fill_price_ticks=1000, remaining=0)  # fmt: skip
        m = _market(session="CLOSED")
        _print(m, "AAPL", 10.00)  # yesterday's last trade
        m.on_session_state({"state": "PRE_OPEN"}, wall=0.0)
        m.on_session_state({"state": "OPENING_AUCTION"}, wall=0.0)
        m.on_session_state({"state": "CONTINUOUS"}, wall=0.0)
        return agent, m

    def test_no_protection_before_the_symbols_first_trade_of_the_phase(self) -> None:
        agent, m = self._overnight()
        assert not [a for a in _run(agent, m, 5.0, dt=0.5) if isinstance(a, NewOrder)]

    def test_protection_follows_the_first_print(self) -> None:
        agent, m = self._overnight()
        _run(agent, m, 2.0, dt=0.5)
        _print(m, "AAPL", 9.40)  # the market opened 6 % lower
        [o] = [
            a for a in _run(agent, m, 2.0, dt=0.5, t0=2.0) if isinstance(a, NewOrder)
        ]
        # Below the 5 % stop of the 10.00 cost: priced off today's print.
        assert o.order_type == OrderType.STOP_LIMIT and o.stop_price_ticks == 939

    def test_a_symbol_that_traded_this_phase_is_protected_at_once(self) -> None:
        agent, m = self._overnight()
        _print(m, "AAPL", 10.00)
        [o] = agent.step(0.0, 0.0, m)
        assert isinstance(o, NewOrder) and o.order_type == OrderType.STOP_LIMIT


# --- WP-AIS04: only the agent's own faults count as rejects -------------------


class TestRaces:
    def _sent(self, session: str = "CONTINUOUS", halted: bool = False) -> tuple[Agent, MarketState, NewOrder]:  # fmt: skip
        agent = _agent()
        agent.next_decision_at = 1e9
        m = _market(session=session)
        if halted:
            m.on_halt("AAPL", True, "CB")
        agent.step(0.0, 0.0, m)
        order = NewOrder("AI001-R-1", "AAPL", "BUY", OrderType.IOC, TIF.DAY, 10, price_ticks=1010)  # fmt: skip
        agent._send_trade_orders([order], 0.0)
        return agent, m, order

    def _refused(self, agent: Agent, tag: str, code: str) -> None:
        agent.on_ack(1.0, order_id=None, tag=tag, accepted=False, code=code, reason="", request_tag=None)  # fmt: skip

    def test_an_order_that_met_a_phase_change_in_flight_is_no_reject(self) -> None:
        agent, m, o = self._sent()
        m.on_session_state({"state": "CLOSING_AUCTION"}, wall=1.0)
        self._refused(agent, o.tag, "SESSION_NOT_PERMITTED")
        assert not agent.stats.rejected and not agent.breaker._times
        assert agent.stats.raced == 1 and agent.orders.orders == {}

    def test_an_order_refused_in_the_phase_it_was_sent_in_is_a_reject(self) -> None:
        agent, m, o = self._sent()
        self._refused(agent, o.tag, "SESSION_NOT_PERMITTED")
        assert agent.stats.rejected == {"SESSION_NOT_PERMITTED": 1}
        assert len(agent.breaker._times) == 1

    def test_an_order_that_met_a_halt_in_flight_is_no_reject(self) -> None:
        agent, m, o = self._sent()
        m.on_halt("AAPL", True, "CB")
        self._refused(agent, o.tag, "CIRCUIT_BREAKER_ACTIVE")
        assert not agent.stats.rejected and agent.stats.raced == 1

    def test_an_order_sent_to_a_halted_symbol_is_a_reject(self) -> None:
        agent, m, o = self._sent(halted=True)
        self._refused(agent, o.tag, "CIRCUIT_BREAKER_ACTIVE")
        assert agent.stats.rejected == {"CIRCUIT_BREAKER_ACTIVE": 1}

    def test_a_refused_cancel_of_an_ended_oco_ends_it_without_a_reject(self) -> None:
        agent, m = TestProtection()._filled("contrarian")
        [oco] = agent.step(0.0, 0.0, m)
        assert isinstance(oco, NewOco)
        agent.on_oco_ack(oco.tag, True, ("L1", "L2"), "")
        agent.on_fill(order_id="E2", tag=None, symbol="AAPL", side="BUY", fill_qty=50, fill_price_ticks=1000, remaining=0)  # fmt: skip
        assert agent.step(1.0, 1.0, m) == [CancelOco(tag=oco.tag, symbol="AAPL")]
        agent.on_oco_ack(oco.tag, False, ("", ""), "OCO not found")
        assert agent.orders.live("AAPL", None) == [] and not agent.stats.rejected

    def test_a_refused_new_oco_is_still_a_reject(self) -> None:
        agent, m = TestProtection()._filled("contrarian")
        [oco] = agent.step(0.0, 0.0, m)
        assert isinstance(oco, NewOco)
        agent.on_oco_ack(oco.tag, False, ("", ""), "COLLAR_BREACH: …")
        assert agent.stats.rejected == {"OCO: COLLAR_BREACH: …": 1}
