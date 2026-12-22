"""X87 (R-D18 (a)): pm-mm-bot keeps its quotes inside the published bands.

A market maker's quote is not collared by the engine (documented), and
pm-mm-bot prices from pm-market-sim's value. On HMC's day 6 of the rel17
soak it quoted 294.37 while the market traded at 241.99; the quote's bid
traded, 21.6 % above the open, and halted HMC for the rest of the day. The
bot now clamps its prices into the static band of the last ``risk.band``
and the dynamic band around the last trade, as the AI traders do.
"""

from __future__ import annotations

from collections import OrderedDict
from typing import Any

import pytest

from edumatcher.mm_bot.bot import MMBot, _SymbolState
from edumatcher.mm_bot.pricer import QuotePricer
from edumatcher.models.generated.risk import topic_band
from edumatcher.models.generated.trade import TOPIC_TRADE_EXECUTED
from edumatcher.models.message import decode

SYM = "HMC"


def _bot() -> tuple[MMBot, QuotePricer, list[dict[str, Any]]]:
    bot = object.__new__(MMBot)
    st = _SymbolState()
    pricer = QuotePricer(0.01, 0.20, 3)
    st.pricer = pricer
    bot._symbols_state = {SYM: st}
    bot._symbol_topics = {topic_band(SYM): ("band", SYM)}
    bot.gateway_id = "MM01"
    bot._quote_id_to_symbol = OrderedDict()
    bot._quote_id_index_cap = 32
    bot._set_state = lambda *_: None
    bot._msgs_in = 0
    bot._dbg_count = lambda *_: None
    bot._debug = lambda msg: None
    sent: list[dict[str, Any]] = []

    def _send(frames: list[bytes]) -> None:
        topic, payload = decode(frames)
        if topic == "quote.new":
            sent.append(payload)

    bot._send = _send
    return bot, pricer, sent


def _band(bot: MMBot, ref: int, low: int, high: int, dynamic: float = 0.03) -> None:
    bot._dispatch(
        topic_band(SYM),
        {
            "symbol": SYM,
            "kind": "COLLAR",
            "reference_price_ticks": ref,
            "static_low_ticks": low,
            "static_high_ticks": high,
            "dynamic_band_pct": dynamic,
            "tick_decimals": 2,
        },
    )


def _trade(bot: MMBot, ticks: int) -> None:
    bot._dispatch(
        TOPIC_TRADE_EXECUTED,
        {"symbol": SYM, "price": ticks / 100, "price_ticks": ticks, "quantity": 10},
    )


def test_a_value_anchored_quote_is_clamped_into_the_bands() -> None:
    """Day 6 with R-D18's band (211.80-317.70) and the open at 241.99: the
    engine accepts 234.73-249.24; a quote around 294.4 used to go out as
    is."""
    bot, pricer, sent = _bot()
    _band(bot, 26475, 21180, 31770)
    _trade(bot, 24199)
    pricer.set_mid(294.47)

    bot._send_quote(SYM)

    (q,) = sent
    assert 23473 <= q["bid_price_ticks"] < q["ask_price_ticks"] <= 24924


def test_a_quote_inside_the_bands_is_unchanged() -> None:
    bot, pricer, sent = _bot()
    _band(bot, 24199, 19359, 29038)
    _trade(bot, 24199)
    pricer.set_mid(242.00)

    bot._send_quote(SYM)

    (q,) = sent
    assert (q["bid_price_ticks"], q["ask_price_ticks"]) == (24190, 24210)


def test_without_a_band_the_quote_is_as_before() -> None:
    """The engine publishes the bands at its start and at every close; a
    bot that has not seen one yet quotes as it always did."""
    bot, pricer, sent = _bot()
    _trade(bot, 24199)
    pricer.set_mid(294.47)

    bot._send_quote(SYM)

    (q,) = sent
    assert (q["bid_price_ticks"], q["ask_price_ticks"]) == (29437, 29457)


def test_a_shut_collar_sends_no_quote() -> None:
    """A last trade 28 % above the reference: no price is inside both
    bands, so any quote would trade where every order is refused."""
    bot, pricer, sent = _bot()
    _band(bot, 24188, 19350, 29025)
    _trade(bot, 31000)
    pricer.set_mid(310.00)

    bot._send_quote(SYM)

    assert sent == []


@pytest.mark.parametrize("mid", [180.00, 400.00])
def test_a_quote_pushed_to_one_edge_stays_two_sided(mid: float) -> None:
    """Clamped to the same edge, bid and ask stay one tick apart."""
    bot, pricer, sent = _bot()
    _band(bot, 24199, 19359, 29038)
    _trade(bot, 24199)
    pricer.set_mid(mid)

    bot._send_quote(SYM)

    (q,) = sent
    assert q["ask_price_ticks"] - q["bid_price_ticks"] == 1
    assert 23473 <= q["bid_price_ticks"] and q["ask_price_ticks"] <= 24924
