"""The records a detector reads, once per scan (AG28, AG29).

One pass over the generation's events in the scan's scope, kept as plain
rows and shared by every detector of the scan: orders entered, amended and
cancelled, quotes, fills and trades; stop triggers and iceberg refills (the
engine's recorded links, operator-only); breaker halts; auction indicative
prices and results; session phases. Times are receipt ns, prices ticks.
"""

from __future__ import annotations

import bisect
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from edumatcher.audit.service.filters import EVENTS, parse
from edumatcher.models.generated.auction import (
    PREFIX_AUCTION_INDICATIVE,
    PREFIX_AUCTION_RESULT,
)
from edumatcher.models.generated.circuit_breaker import PREFIX_CIRCUIT_BREAKER_HALT
from edumatcher.models.generated.index import (
    TOPIC_INDEX_CONSTITUENT_CHANGE,
    TOPIC_INDEX_CORP_ACTION,
    TOPIC_INDEX_REBALANCE,
)
from edumatcher.models.generated.order import (
    PREFIX_ENGINE_TRACE,
    PREFIX_ORDER_CANCELLED,
    PREFIX_ORDER_FILL,
    PREFIX_ORDER_TRIGGERED,
    TOPIC_ORDER_AMEND,
    TOPIC_ORDER_CANCEL,
    TOPIC_ORDER_NEW,
)
from edumatcher.models.generated.session import TOPIC_SESSION_STATE
from edumatcher.models.generated.quote import TOPIC_QUOTE_NEW
from edumatcher.models.generated.trade import TOPIC_TRADE_EXECUTED

#: The cancel reason of self-match prevention (``order.cancelled``).
SMP = "SELF_MATCH_PREVENTED"
#: An iceberg's refill, as the engine traces it (``engine.trace``).
REFILL = "ICEBERG_REFILL"
#: The call phases a session has (``session.state``).
CALLS = ("OPENING_AUCTION", "CLOSING_AUCTION")
_PAGE = 5000


@dataclass(frozen=True)
class Entry:
    id: str
    gateway: str
    symbol: str
    side: str
    qty: int
    price: int | None
    type: str
    t: int


@dataclass(frozen=True)
class Trade:
    id: str
    symbol: str
    buyer: str
    seller: str
    qty: int
    price: int
    aggressor: str
    buy_order: str
    sell_order: str
    t: int


@dataclass(frozen=True)
class Fill:
    order: str
    gateway: str
    symbol: str
    side: str
    qty: int
    liquidity: str
    t: int


@dataclass(frozen=True)
class Trigger:
    """A stop the engine triggered, and the trade that triggered it."""

    order: str
    symbol: str
    trade: str
    t: int


@dataclass(frozen=True)
class Halt:
    symbol: str
    source: str
    level: str | None
    trigger_price: float | None
    reference_price: float | None
    t: int


@dataclass(frozen=True)
class Uncross:
    symbol: str
    reason: str
    price: int | None
    qty: int
    t: int


@dataclass
class Tape:
    entries: dict[str, Entry] = field(default_factory=dict)
    #: order id -> (time, reason); an owner cancel has no reason.
    cancels: dict[str, tuple[int, str | None]] = field(default_factory=dict)
    fills: list[Fill] = field(default_factory=list)
    trades: list[Trade] = field(default_factory=list)
    #: (time, gateway, topic) of every order and quote command.
    commands: list[tuple[int, str, str]] = field(default_factory=list)
    triggers: list[Trigger] = field(default_factory=list)
    #: (time, symbol, order) of every iceberg refill.
    refills: list[tuple[int, str, str]] = field(default_factory=list)
    halts: list[Halt] = field(default_factory=list)
    #: symbol -> (time, equilibrium price in ticks or None), in order.
    indicative: dict[str, list[tuple[int, int | None]]] = field(default_factory=lambda: defaultdict(list))  # fmt: skip
    uncrosses: list[Uncross] = field(default_factory=list)
    #: (time, state) of every session phase change.
    phases: list[tuple[int, str]] = field(default_factory=list)
    #: (time, kind, symbol) of every index or corporate-action event the
    #: trail records (a rebalance once per symbol it updates).
    corporate: list[tuple[int, str, str]] = field(default_factory=list)
    activity_times: dict[str | None, list[int]] = field(default_factory=lambda: defaultdict(list))  # fmt: skip

    def calls(self) -> list[tuple[int, int, str]]:
        """(start, end, phase) of each call phase of the session."""
        out = []
        for (t, state), nxt in zip(self.phases, [*self.phases[1:], None]):
            if state in CALLS:
                out.append((t, nxt[0] if nxt else 2**62, state))
        return out

    def activity(self, symbol: str | None, start: int, end: int) -> int:
        """Order entries in [start, end): in *symbol*, or anywhere (None)."""
        times = self.activity_times.get(symbol, [])
        return bisect.bisect_left(times, end) - bisect.bisect_left(times, start)


_CACHE: dict[tuple[int, int, int], Tape] = {}


def tape(ctx: Any) -> Tape:
    """The scope's records (read once per view and scope)."""
    key = (id(ctx.view), ctx.scope_start, ctx.scope_end)
    if key not in _CACHE:
        _CACHE.clear()
        _CACHE[key] = _read(ctx.view, ctx.scope_start, ctx.scope_end)
    return _CACHE[key]


def _read(view: Any, start: int, end: int) -> Tape:
    topics = ",".join((TOPIC_ORDER_NEW, TOPIC_ORDER_AMEND, TOPIC_ORDER_CANCEL, PREFIX_ORDER_FILL, TOPIC_QUOTE_NEW, TOPIC_TRADE_EXECUTED, PREFIX_ORDER_TRIGGERED, PREFIX_ENGINE_TRACE, PREFIX_CIRCUIT_BREAKER_HALT, PREFIX_AUCTION_INDICATIVE, PREFIX_AUCTION_RESULT, TOPIC_SESSION_STATE, TOPIC_INDEX_CORP_ACTION, TOPIC_INDEX_CONSTITUENT_CHANGE, TOPIC_INDEX_REBALANCE))  # fmt: skip
    flt = parse(EVENTS, f"topic:{topics} time>={start} time<{end}")
    out = Tape()
    pos: int | None = 0
    while pos is not None:
        rows, pos = view.events(flt, pos, _PAGE)
        for r in rows:
            _add(out, r)
    for times in out.activity_times.values():
        times.sort()
    return out


def _add(out: Tape, r: dict[str, Any]) -> None:
    topic, f, t = r["topic"], r["fields"], int(r["receipt_ns"])
    if topic == TOPIC_ORDER_NEW:
        e = Entry(f["id"], f["gateway_id"], f["symbol"], f["side"], int(f["quantity"]), f.get("price_ticks"), f["order_type"], t)  # fmt: skip
        out.entries[e.id] = e
        out.commands.append((t, e.gateway, topic))
        out.activity_times[e.symbol].append(t)
        out.activity_times[None].append(t)
    elif topic in (TOPIC_ORDER_AMEND, TOPIC_ORDER_CANCEL, TOPIC_QUOTE_NEW):
        out.commands.append((t, f["gateway_id"], topic))
    elif topic.startswith(PREFIX_ORDER_CANCELLED):
        out.cancels[f["order_id"]] = (t, f.get("cancel_reason"))
    elif topic.startswith(PREFIX_ORDER_FILL):
        out.fills.append(Fill(f["order_id"], topic[len(PREFIX_ORDER_FILL):], f["symbol"], f["side"], int(f["fill_qty"]), str(f.get("liquidity_flag")), t))  # fmt: skip
    elif topic == TOPIC_TRADE_EXECUTED:
        out.trades.append(Trade(f["id"], f["symbol"], f["buy_gateway_id"], f["sell_gateway_id"], int(f["quantity"]), int(f["price_ticks"]), str(f.get("aggressor_side")), f["buy_order_id"], f["sell_order_id"], t))  # fmt: skip
    elif topic.startswith(PREFIX_ORDER_TRIGGERED):
        out.triggers.append(Trigger(f["order_id"], f["symbol"], str(f.get("trigger_trade_id")), t))  # fmt: skip
    elif topic.startswith(PREFIX_ENGINE_TRACE):
        if f.get("kind") == REFILL:
            out.refills.append((t, f["symbol"], str(f.get("order_id"))))
    elif topic.startswith(PREFIX_CIRCUIT_BREAKER_HALT):
        out.halts.append(Halt(f["symbol"], str(f.get("halt_source")), f.get("level"), f.get("trigger_price"), f.get("reference_price"), t))  # fmt: skip
    elif topic.startswith(PREFIX_AUCTION_INDICATIVE):
        price = f.get("eq_price")
        out.indicative[f["symbol"]].append((t, None if price is None else round(price * 10 ** int(f["tick_decimals"]))))  # fmt: skip
    elif topic.startswith(PREFIX_AUCTION_RESULT):
        out.uncrosses.append(Uncross(f["symbol"], str(f.get("reason")), f.get("eq_price_ticks"), int(f.get("eq_qty") or 0), t))  # fmt: skip
    elif topic == TOPIC_SESSION_STATE:
        out.phases.append((t, str(f["state"])))
    elif topic in (TOPIC_INDEX_CORP_ACTION, TOPIC_INDEX_CONSTITUENT_CHANGE):
        if f.get("symbol"):
            out.corporate.append((t, topic, str(f["symbol"])))
    elif topic == TOPIC_INDEX_REBALANCE:
        for update in f.get("updates") or ():
            if isinstance(update, dict) and update.get("symbol"):
                out.corporate.append((t, topic, str(update["symbol"])))
