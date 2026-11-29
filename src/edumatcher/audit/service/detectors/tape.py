"""The records a detector reads, once per scan (AG28).

One pass over the generation's events in the scan's scope (orders entered,
amended and cancelled, quotes, fills and trades), kept as plain rows and
shared by every detector of the scan. Times are receipt ns, prices ticks.
"""

from __future__ import annotations

import bisect
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from edumatcher.audit.service.filters import EVENTS, parse
from edumatcher.models.generated.order import (
    PREFIX_ORDER_CANCELLED,
    PREFIX_ORDER_FILL,
    TOPIC_ORDER_AMEND,
    TOPIC_ORDER_CANCEL,
    TOPIC_ORDER_NEW,
)
from edumatcher.models.generated.quote import TOPIC_QUOTE_NEW
from edumatcher.models.generated.trade import TOPIC_TRADE_EXECUTED

#: The cancel reason of self-match prevention (``order.cancelled``).
SMP = "SELF_MATCH_PREVENTED"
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


@dataclass
class Tape:
    entries: dict[str, Entry] = field(default_factory=dict)
    #: order id -> (time, reason); an owner cancel has no reason.
    cancels: dict[str, tuple[int, str | None]] = field(default_factory=dict)
    fills: list[Fill] = field(default_factory=list)
    trades: list[Trade] = field(default_factory=list)
    #: (time, gateway, topic) of every order and quote command.
    commands: list[tuple[int, str, str]] = field(default_factory=list)
    activity_times: dict[str | None, list[int]] = field(default_factory=lambda: defaultdict(list))  # fmt: skip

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
    topics = ",".join((TOPIC_ORDER_NEW, TOPIC_ORDER_AMEND, TOPIC_ORDER_CANCEL, PREFIX_ORDER_FILL, TOPIC_QUOTE_NEW, TOPIC_TRADE_EXECUTED))  # fmt: skip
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
