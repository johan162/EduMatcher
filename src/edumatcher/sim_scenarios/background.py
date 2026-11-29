"""Ordinary market activity around a scenario (AG27).

A detector compares a window with the same key's earlier windows, so a
scenario session needs a normal market around its pattern: two market
makers quoting every symbol around a fair value that walks, and six noise
traders entering small passive orders, crossing the spread now and then,
and cancelling what rests too long. Everything is drawn from one seeded
generator, so a recording of the same scenario and seed is the same
session.
"""

from __future__ import annotations

import random

from edumatcher.models.order import Side
from edumatcher.sim_scenarios.config import MARKET_MAKERS, NOISE, REFERENCE
from edumatcher.sim_scenarios.recorder import SEC, Session

#: Market makers' half-spreads, in ticks (MM02 quotes AAA and CCC only).
HALF_SPREAD = {"MM01": 3, "MM02": 4}
QUOTED = {"MM01": ("AAA", "BBB", "CCC"), "MM02": ("AAA", "CCC")}
QUOTE_QTY = 200
#: Seconds between two quote refreshes.
QUOTE_EVERY = 5
#: A noise order resting longer than this is cancelled by its owner.
LIFETIME_NS = 15 * SEC


class Background:
    def __init__(self, s: Session, rng: random.Random) -> None:
        self.s = s
        self.rng = rng
        self.fair = dict(REFERENCE)
        self.symbols = tuple(sorted(REFERENCE))
        self._resting: list[tuple[str, str, int]] = []  # (order id, gateway, entered)
        self._ticks = 0

    def resync(self, symbol: str) -> None:
        """The fair value follows the market after a scenario moved it."""
        self.fair[symbol] = self.s.last(symbol)

    def quote_all(self) -> None:
        for mm in MARKET_MAKERS:
            for sym in QUOTED[mm]:
                h = HALF_SPREAD[mm]
                self.s.quote(mm, sym, self.fair[sym] - h, self.fair[sym] + h, QUOTE_QTY, f"{mm}-{sym}")  # fmt: skip

    def tick(self, *, call: bool = False) -> None:
        """One second of ordinary activity. In a call phase noise orders sit
        near the fair value on both sides, so the uncross has volume."""
        started = self.s.now
        if self._ticks % QUOTE_EVERY == 0:
            self.quote_all()
        for _ in range(1 if call else 2):
            self._noise(call)
        self._expire()
        for sym in self.symbols:
            self.fair[sym] += self.rng.choice((-1, 0, 0, 1))
        self._ticks += 1
        self.s.wait(max(0, started + SEC - self.s.now))

    def run(self, seconds: float, *, call: bool = False) -> None:
        for _ in range(int(seconds)):
            self.tick(call=call)

    def _noise(self, call: bool) -> None:
        gw = self.rng.choice(NOISE)
        sym = self.rng.choice(self.symbols)
        side = self.rng.choice((Side.BUY, Side.SELL))
        qty = self.rng.choice(range(10, 60 if call else 110, 10))
        sign = 1 if side == Side.BUY else -1
        if call:
            price = self.fair[sym] + sign * self.rng.randint(-1, 1)
        elif self.rng.random() < 0.15 and not self.opposite(gw, sym, side):
            # Crosses the market makers' quote; never the trader's own resting
            # orders (people do not trade with themselves: SMP's job).
            price = self.fair[sym] + sign * 3
        else:
            price = self.fair[sym] - sign * self.rng.randint(2, 7)
        order = self.s.order(gw, sym, side, qty, price)
        self._resting.append((order, gw, self.s.now))

    def _expire(self) -> None:
        keep = []
        cancelled = 0
        for order, gw, entered in self._resting:
            if not self.s.resting(order):
                continue
            if cancelled < 2 and self.s.now - entered > LIFETIME_NS:
                self.s.cancel(order, gw)
                cancelled += 1
            else:
                keep.append((order, gw, entered))
        self._resting = keep

    def opposite(self, gateway: str, symbol: str, side: Side) -> bool:
        """Whether *gateway* rests an order on the other side of *symbol*."""
        return any(self.s.side_of(o) not in (None, side) for o in self.s.orders_of(gateway, symbol))  # fmt: skip
