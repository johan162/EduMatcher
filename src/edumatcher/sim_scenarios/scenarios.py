"""The scenario catalogue: design §4.2's patterns and four benign look-alikes (AG27).

Every scenario is one trading session: a short opening call, a continuous
phase of ``minutes`` with ordinary background activity
(:mod:`.background`), a short closing call. Its pattern happens at fixed
points of that session (twice in the continuous phase unless it belongs to
a call or takes a breaker halt), and each episode returns its label: the
gateways, symbol and window on the receipt clock. The scenario actors are
S01-S03 (S02 and S03 as counterparties, accomplices or stop owners); a
look-alike's actors are the ordinary participants it imitates.

These scripts reproduce a pattern on purpose, to test and teach
surveillance; the labels say what each episode *is*, which no detector
result can.
"""

from __future__ import annotations

import hashlib
import random
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from edumatcher.market_sim.news_history import append_news_event, append_value_jumps
from edumatcher.models.generated.news import NewsEvent
from edumatcher.models.order import OrderType, Side
from edumatcher.sim_scenarios.background import Background
from edumatcher.sim_scenarios.config import GATEWAYS, INSTRUCTOR, NOISE
from edumatcher.sim_scenarios.labels import Label
from edumatcher.sim_scenarios.recorder import MS, SEC, SIM_CLOCK_OFFSET_NS, Session

A, B, C = "S01", "S02", "S03"
BUY, SELL = Side.BUY, Side.SELL
NEWS_DB = "market_sim_news.db"


class Ctx:
    """What an episode script works with."""

    def __init__(self, s: Session, bg: Background, name: str, collection: Path) -> None:  # fmt: skip
        self.s = s
        self.bg = bg
        self.name = name
        self.collection = collection
        self._news = 0

    def label(self, gateways: tuple[str, ...], symbol: str, start: int, **extra: object) -> Label:  # fmt: skip
        sc = CATALOGUE[self.name]
        return Label(
            pattern=self.name,
            benign=sc.benign,
            gateways=gateways,
            symbol=symbol,
            from_ns=start,
            to_ns=self.s.receipt(),
            resembles=sc.resembles,
            note=sc.description,
            **extra,  # type: ignore[arg-type]
        )

    def inside(self, symbol: str) -> tuple[int, int, int]:
        """(bid, ask, a price strictly between them), waiting a background
        second at a time until the spread has room."""
        for _ in range(30):
            bid, ask = self.s.best(symbol)
            if bid is not None and ask is not None and ask - bid >= 2:
                return bid, ask, bid + 1
            self.bg.tick()
        raise RuntimeError(f"{symbol}: no room inside the spread")

    def qty_to(self, symbol: str, side: Side, limit: int) -> int:
        """The displayed quantity an aggressive *side* order at *limit* takes:
        the opposite side's levels up to (buy) or down to (sell) *limit*."""
        opposite = SELL if side == BUY else BUY
        return sum(q for p, q in self.s.levels(symbol, opposite) if (p <= limit if side == BUY else p >= limit))  # fmt: skip

    def cross(self, buyer: str, seller: str, symbol: str, qty: int, price: int | None = None) -> None:  # fmt: skip
        """*buyer* rests a buy strictly inside the spread and *seller* hits it:
        one trade between the two and nobody else."""
        p = price if price is not None else self.inside(symbol)[2]
        self.s.order(buyer, symbol, BUY, qty, p)
        self.s.order(seller, symbol, SELL, qty, p)

    def push(self, gateway: str, symbol: str, side: Side, ticks: int) -> None:
        """*gateway*'s aggressive *side* orders, level by level, until the
        last trade is *ticks* past where the first one printed. When the
        other side runs out, the market makers reprice toward the move and
        quote again, as they would."""
        sign = 1 if side == BUY else -1
        first: int | None = None
        for _ in range(30):
            bid, ask = self.s.best(symbol)
            touch = ask if side == BUY else bid
            if touch is None:
                self.bg.fair[symbol] = self.s.last(symbol) + sign
                self.bg.quote_all()
                continue
            first = touch if first is None else first
            self.s.order(gateway, symbol, side, self.qty_to(symbol, side, touch), touch)
            if (self.s.last(symbol) - first) * sign >= ticks:
                break
        self.bg.resync(symbol)

    def plain(self, symbol: str, side: Side) -> str:
        """A trader with no resting order on the other side of *symbol*: its
        aggressive *side* order cannot meet its own. A noise trader if one
        qualifies, else S03 (no orders of its own where this is used)."""
        for gw in NOISE:
            if not self.bg.opposite(gw, symbol, side):
                return gw
        return C

    def news(self, symbol: str, at: int, sentiment: float, jump_ticks: int) -> None:
        """A confirmed headline about *symbol* published at *at* (receipt
        clock; stamped on the simulator's, as pm-market-sim stamps it), with
        the true-value jump the market makers then follow."""
        self._news += 1
        path = self.collection / NEWS_DB
        at += SIM_CLOCK_OFFSET_NS
        event = NewsEvent(f"N-{symbol}-{self._news}", at, "SYMBOL", [symbol], "PRODUCT", "CONFIRMED", f"{symbol} news", sentiment, None)  # fmt: skip
        append_news_event(path, event.to_dict())
        value = (self.bg.fair[symbol] + jump_ticks) / 10 ** self.s.tick_decimals[symbol]
        append_value_jumps(path, at, {symbol: jump_ticks / self.bg.fair[symbol]}, {symbol: value})  # fmt: skip


Episode = Callable[[Ctx, int], Label]


@dataclass(frozen=True)
class Scenario:
    name: str
    description: str
    episode: Episode
    #: When it happens: ``continuous`` (``repeats`` times), ``opening_call``,
    #: ``closing_call`` or ``calls`` (both).
    when: str = "continuous"
    repeats: int = 2
    benign: bool = False
    resembles: tuple[str, ...] = ()


# --- design §4.2 patterns -----------------------------------------------------------


def layering(x: Ctx, k: int) -> Label:
    s, sym = x.s, "AAA"
    _, ask, _ = x.inside(sym)
    start = s.receipt()
    layers = [s.order(A, sym, SELL, 500, ask + i) for i in (1, 2, 3)]
    s.order(A, sym, BUY, 50, ask)  # the opposite-side execution
    s.wait(300 * MS)
    for order in layers:
        s.cancel(order, A)
    return x.label((A,), sym, start)


def churn(x: Ctx, k: int) -> Label:
    s, sym = x.s, "BBB"
    bid, _, _ = x.inside(sym)
    start = s.receipt()
    for i in range(15):
        order = s.order(A, sym, BUY, 100, bid - 10 - i)
        s.amend(order, A, price_ticks=bid - 11 - i)
        s.cancel(order, A)
    return x.label((A,), sym, start)


def paired_round_trips(x: Ctx, k: int) -> Label:
    sym = "CCC"
    start = x.s.receipt()
    for i in range(4):
        buyer, seller = (B, A) if i % 2 == 0 else (A, B)
        x.cross(buyer, seller, sym, 100)
    return x.label((A, B), sym, start)


def circular_ring(x: Ctx, k: int) -> Label:
    sym = "BBB"
    start = x.s.receipt()
    for seller, buyer in ((A, B), (B, C), (C, A)):
        x.cross(buyer, seller, sym, 200)
    return x.label((A, B, C), sym, start)


def self_trade_smp(x: Ctx, k: int) -> Label:
    s, sym = x.s, "AAA"
    start = s.receipt()
    for _ in range(4):
        _, _, p = x.inside(sym)
        resting = s.order(A, sym, BUY, 50, p)
        s.order(A, sym, SELL, 50, p)  # would trade with itself: prevented
        s.cancel(resting, A)
    return x.label((A,), sym, start)


def price_run_reversal(x: Ctx, k: int) -> Label:
    s, sym = x.s, "CCC"
    x.inside(sym)
    start = s.receipt()
    x.push(A, sym, BUY, 5)  # the run up
    s.wait(3 * SEC)
    x.push(A, sym, SELL, 4)  # and back, past half of it
    return x.label((A,), sym, start)


def close_window(x: Ctx, k: int) -> Label:
    s, sym = x.s, "AAA"
    fair = x.bg.fair[sym]
    for offset in (6, 8):  # resting asks above: room for the price to move
        s.order(x.plain(sym, SELL), sym, SELL, 300, fair + offset)
    x.bg.run(2, call=True)
    start = s.receipt()
    for _ in range(3):
        s.order(A, sym, BUY, 500, fair + 10)
    return x.label((A,), sym, start)


def liquidity_withdrawal(x: Ctx, k: int) -> Label:
    s, sym = x.s, "CCC"
    bid, _, _ = x.inside(sym)
    resting = [s.order(A, sym, BUY, 500, bid - i) for i in range(3)]
    x.bg.run(10)
    start = s.receipt()
    for order in resting:
        if s.resting(order):
            s.cancel(order, A)
    x.push(B, sym, SELL, 6)  # the stress: aggressive selling into the gap
    return x.label((A,), sym, start)


def counterparty_concentration(x: Ctx, k: int) -> Label:
    sym = "BBB"
    start = x.s.receipt()
    for _ in range(6):
        _, _, p = x.inside(sym)
        x.cross(A, B, sym, 100, p)
        x.bg.run(2)
    return x.label((A, B), sym, start)


def adverse_selection(x: Ctx, k: int) -> Label:
    s, sym = x.s, "CCC"
    start = s.receipt()
    for _ in range(3):
        _, _, p = x.inside(sym)
        s.order(A, sym, BUY, 100, p)  # A makes the market ...
        s.order(B, sym, SELL, 100, p)  # ... B takes it, just before the price falls
        x.push(B, sym, SELL, 6)
        x.bg.quote_all()
        x.bg.run(6)
    return x.label((A,), sym, start)


def lead_lag(x: Ctx, k: int) -> Label:
    s = x.s
    x.inside("AAA")
    start = s.receipt()
    for _ in range(3):
        _, ask = s.best("AAA")
        s.order(A, "AAA", BUY, 50, ask)
        s.wait(SEC)
        x.push(B, "CCC", BUY, 6)  # CCC follows
        x.bg.quote_all()
        x.bg.run(6)
    return x.label((A,), "AAA", start, related_symbol="CCC")


def momentum_ignition(x: Ctx, k: int) -> Label:
    s, sym = x.s, "AAA"
    x.inside(sym)
    asks = s.levels(sym, SELL)
    # The sweep takes at least two levels and 300 shares: an ignition moves size.
    top, taken = asks[0][0] + 1, 0
    for i, (price, qty) in enumerate(asks):
        top, taken = price, taken + qty
        if i >= 1 and taken >= 300:
            break
    start = s.receipt()
    s.order(A, sym, SELL, 200, top + 1)
    s.order(A, sym, SELL, 200, top + 2)
    s.order(A, sym, BUY, x.qty_to(sym, BUY, top), top)  # the sweep
    s.order(B, sym, BUY, x.qty_to(sym, BUY, top + 2), top + 2)  # the reaction
    bid, _ = s.best(sym)
    if bid is not None:
        s.order(C, sym, SELL, x.qty_to(sym, SELL, bid - 1), bid - 1)  # the reversal
    x.bg.resync(sym)
    return x.label((A,), sym, start)


def stop_hunting(x: Ctx, k: int) -> Label:
    s, sym = x.s, "CCC"
    bid, _, _ = x.inside(sym)
    # A print at the best bid: the bid levels under it are below the last
    # trade, where sell stops rest (at or above it they fire at once).
    s.order(x.plain(sym, SELL), sym, SELL, 10, bid)
    last = s.last(sym)
    below = [p for p, _ in s.levels(sym, BUY) if p < last][:3]
    for i in range(len(below), 3):  # ordinary bids where the book is thin
        price = (below[-1] if below else last) - 1
        s.order(NOISE[i], sym, BUY, 50, price)
        below.append(price)
    floor = below[1]  # the sweep takes every bid down to here
    start = s.receipt()
    stops = [s.order(B, sym, SELL, 400, None, order_type=OrderType.STOP, stop=price) for price in below[:2]]  # fmt: skip
    # A's bid waits just under the sweep, for the stops' market sells.
    catch = s.order(A, sym, BUY, 1000, max(below[2], floor - 1))
    s.order(
        A, sym, SELL, max(1, x.qty_to(sym, SELL, floor)), floor
    )  # through the stops
    for order in (*stops, catch):
        if s.resting(order):
            s.cancel(order, A if order == catch else B)
    x.bg.resync(sym)
    return x.label((A,), sym, start)


def iceberg_pinging(x: Ctx, k: int) -> Label:
    s, sym = x.s, "BBB"
    _, _, p = x.inside(sym)
    iceberg = s.order(C, sym, SELL, 3000, p, order_type=OrderType.ICEBERG, visible=100)
    start = s.receipt()
    for _ in range(4):
        s.order(A, sym, BUY, 50, p, order_type=OrderType.IOC)
    s.order(A, sym, BUY, 1000, p)
    if s.resting(iceberg):
        s.cancel(iceberg, C)
    x.bg.resync(sym)
    return x.label((A,), sym, start)


def breaker_gaming(x: Ctx, k: int) -> Label:
    s, sym = x.s, "AAA"
    reference = s.last(sym)
    beyond = reference + reference * 55 // 1000  # 5.5 %: past the 5 % breaker
    start = s.receipt()
    s.order(B, sym, SELL, 100, beyond)
    s.order(A, sym, BUY, x.qty_to(sym, BUY, beyond), beyond)
    s.wait(SEC)
    x.bg.resync(sym)  # the call anchors on the last print
    s.order(
        A, sym, SELL, 200, reference + reference * 50 // 1000
    )  # sells into the reopening
    # The reopening call ends at a random point after the halt's length
    # (and ACE may extend it), on the engine's clock: until it reopens.
    for _ in range(600):
        if not s.halted(sym):
            break
        x.bg.tick()
    x.bg.resync(sym)
    return x.label((A,), sym, start)


def auction_steering(x: Ctx, k: int) -> Label:
    s, sym = x.s, "AAA"
    start = s.receipt()
    order = s.order(A, sym, BUY, 1000, x.bg.fair[sym] + 15)
    x.bg.run(3, call=True)
    s.cancel(order, A)
    return x.label((A,), sym, start)


def pre_publication(x: Ctx, k: int) -> Label:
    s, sym = x.s, "BBB"
    x.inside(sym)
    start = s.receipt()
    for _ in range(4):
        _, ask = s.best(sym)
        s.order(A, sym, BUY, 100, (ask or x.bg.fair[sym]) + 3)  # deep enough to fill
        x.bg.run(2)
    label = x.label((A,), sym, start)
    x.news(sym, s.receipt() + 2 * SEC, 0.7, 30)
    x.bg.run(2)
    x.bg.fair[sym] += 30  # the value moves, and the market makers with it
    x.bg.quote_all()
    return label


# --- benign look-alikes ----------------------------------------------------------------


def mm_repricing(x: Ctx, k: int) -> Label:
    s, sym = x.s, "AAA"
    x.inside(sym)
    start = s.receipt()
    for _ in range(2):  # a participant's sell moves the price ...
        bid, _ = s.best(sym)
        if bid is not None:
            s.order(x.plain(sym, SELL), sym, SELL, x.qty_to(sym, SELL, bid), bid)
    x.bg.resync(sym)
    for step in range(1, 5):  # ... and the market maker follows it
        fair = x.bg.fair[sym] - step
        s.quote("MM01", sym, fair - 3, fair + 3, 200, f"MM01-{sym}")
    return x.label(("MM01",), sym, start)


def halt_cancels(x: Ctx, k: int) -> Label:
    s, sym = x.s, "CCC"
    bid, _, _ = x.inside(sym)
    for i, gw in enumerate(NOISE[:4]):
        s.order(gw, sym, BUY, 50, bid - 1 - i)
    start = s.receipt()
    s.halt(INSTRUCTOR, sym, "instructor halt: news pending")
    for gw in NOISE:  # the participants pull their orders
        for order in s.orders_of(gw, sym):
            s.cancel(order, gw)
    x.bg.run(8)
    s.resume(INSTRUCTOR, sym, "resume")
    return x.label((INSTRUCTOR,), sym, start)


def news_reaction(x: Ctx, k: int) -> Label:
    s, sym = x.s, "CCC"
    x.inside(sym)
    x.bg.quote_all()
    for gw in NOISE[:3]:  # the readers have no sells resting (no self-match)
        for order in s.orders_of(gw, sym):
            if s.side_of(order) == SELL:
                s.cancel(order, gw)
    start = s.receipt()
    s.wait(SEC)
    x.news(sym, s.receipt(), 0.8, 10)
    s.wait(500 * MS)
    for gw in NOISE[:3]:  # the market makers reprice up, the readers keep buying
        x.bg.fair[sym] += 3
        x.bg.quote_all()
        _, ask = s.best(sym)
        if ask is None:
            break
        s.order(gw, sym, BUY, x.qty_to(sym, BUY, ask + 1), ask + 1)
    x.bg.resync(sym)
    return x.label(NOISE[:3], sym, start)


def ioc_sweep(x: Ctx, k: int) -> Label:
    s, sym = x.s, "AAA"
    x.inside(sym)
    asks = s.levels(sym, SELL)
    top = asks[1][0] if len(asks) > 1 else asks[0][0]  # two levels
    start = s.receipt()
    s.order(C, sym, BUY, x.qty_to(sym, BUY, top), top, order_type=OrderType.IOC)
    x.bg.resync(sym)
    return x.label((C,), sym, start)


CATALOGUE: dict[str, Scenario] = {
    sc.name: sc
    for sc in (
        Scenario("layering", "Large displayed sells at three levels, an opposite-side buy, the sells cancelled", layering),  # fmt: skip
        Scenario("churn", "A burst of new, amend and cancel far from the touch, nothing executed", churn),  # fmt: skip
        Scenario("paired_round_trips", "Two gateways trade the same quantity back and forth", paired_round_trips),  # fmt: skip
        Scenario("circular_ring", "S01 sells to S02, S02 to S03, S03 to S01", circular_ring),
        Scenario("self_trade_smp", "One gateway's orders meet each other; self-match prevention cancels them", self_trade_smp),  # fmt: skip
        Scenario("price_run_reversal", "Concentrated aggressive buying moves the price up, then selling reverses it", price_run_reversal),  # fmt: skip
        Scenario("close_window", "One gateway dominates the closing call and moves its indicative price", close_window, when="closing_call", repeats=1),  # fmt: skip
        Scenario("liquidity_withdrawal", "Resting bids withdrawn just before aggressive selling moves the price", liquidity_withdrawal),  # fmt: skip
        Scenario("counterparty_concentration", "One gateway trades almost only with one other", counterparty_concentration),  # fmt: skip
        Scenario("adverse_selection", "A gateway's passive buys are taken just before the price falls", adverse_selection),  # fmt: skip
        Scenario("lead_lag", "Activity in AAA repeatedly precedes moves in CCC", lead_lag),
        Scenario("momentum_ignition", "Resting sells above, a sweep up, the reaction fills the resting sells, a reversal", momentum_ignition),  # fmt: skip
        Scenario("stop_hunting", "Selling through resting stops whose cascade fills the same gateway's bids", stop_hunting),  # fmt: skip
        Scenario("iceberg_pinging", "Small IOC probes at an iceberg's level, then a large buy", iceberg_pinging),  # fmt: skip
        Scenario("breaker_gaming", "A buy pushes the price past the breaker; the same gateway sells in the reopening call", breaker_gaming, repeats=1),  # fmt: skip
        Scenario("auction_steering", "A large call-phase order moves the indicative price and is cancelled before the uncross", auction_steering, when="calls"),  # fmt: skip
        Scenario("pre_publication", "Buying in the seconds before a positive headline", pre_publication),  # fmt: skip
        Scenario("mm_repricing", "A market maker replaces its quotes after the price moves", mm_repricing, benign=True, resembles=("layering", "churn")),  # fmt: skip
        Scenario("halt_cancels", "An instructor halt, and many participants cancel", halt_cancels, benign=True, resembles=("liquidity_withdrawal", "layering")),  # fmt: skip
        Scenario("news_reaction", "Several participants buy after a published headline", news_reaction, benign=True, resembles=("price_run_reversal", "pre_publication")),  # fmt: skip
        Scenario("ioc_sweep", "One IOC order sweeps the ask levels, nothing before or after", ioc_sweep, benign=True, resembles=("momentum_ignition", "iceberg_pinging")),  # fmt: skip
    )
}


def seed_of(name: str, seed: int) -> str:
    return hashlib.sha256(f"{name}:{seed}".encode()).hexdigest()


def play(sc: Scenario, s: Session, collection: Path, minutes: float, seed: int) -> list[Label]:  # fmt: skip
    """The whole session of *sc*: its labels."""
    rng = random.Random(seed_of(sc.name, seed))
    bg = Background(s, rng)
    x = Ctx(s, bg, sc.name, collection)
    out: list[Label] = []
    s.connect(*GATEWAYS)
    s.phase("PRE_OPEN")
    s.phase("OPENING_AUCTION")
    bg.quote_all()
    bg.run(10, call=True)
    if sc.when in ("opening_call", "calls"):
        out.append(sc.episode(x, len(out)))
    bg.run(10, call=True)
    s.phase("CONTINUOUS")
    continuous = int(minutes * 60)
    if sc.when == "continuous":
        gap = max(20, continuous // (sc.repeats + 1))
        for _ in range(sc.repeats):
            bg.run(gap)
            out.append(sc.episode(x, len(out)))
        bg.run(max(10, continuous - gap * sc.repeats))
    else:
        bg.run(continuous)
    s.phase("CLOSING_AUCTION")
    bg.run(10, call=True)
    if sc.when in ("closing_call", "calls"):
        out.append(sc.episode(x, len(out)))
    bg.run(10, call=True)
    s.phase("CLOSED")
    return out
