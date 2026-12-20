"""Counterparty flows and illustration frames (workplan AG17, design §8
``/flows`` and ``/frames``, §9.11.1).

Both read the market model's executions: one per trade identity within its
run, each with its seller and buyer gateway. A trade is one flow, seller ->
buyer, in the flows, in the ring and in the Sankey alike (design §11.2
scenario 14); a self-trade is one flow from a gateway to itself.

Flows are per symbol: volume and value are the symbol's own shares and
ticks, never summed across symbols. A pair's share of each side is its
volume over all its seller sold, and over all its buyer bought, in that
symbol and window.

A frame carries the state it leaves: the cumulative pair flows since the
window start, and for the ring each gateway's net traded in window too.

Frames are a playback, not a simulation (design §9.11.1): one frame per
recorded execution in canonical order, a freeze frame for every gap or halt
in the window (never tweened across), and the idle spans a player skips
listed with their length. Over the frame budget the window is cut into
buckets of equal length, each one frame that aggregates its trades, and the
response says so.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from typing import TYPE_CHECKING, Any

from edumatcher.audit.service.metrics import money

if TYPE_CHECKING:
    from edumatcher.audit.service.market import Span
    from edumatcher.audit.service.quality import Trade

FLOW_RING = "flow_ring"
SANKEY = "sankey"
NEWS_ABSORPTION = "news_absorption"
#: Kinds this release builds frames for (AG22 adds the replay-attached ones).
KINDS = (FLOW_RING, SANKEY, NEWS_ABSORPTION)
#: Every frame here is a recorded event (design §9.11.1 rule 3).
RECORDED = "recorded"


def _value(ticks: int, decimals: int | None) -> dict[str, Any]:
    return {
        "ticks": ticks,
        "money": money(ticks, decimals),
        "reason": None if decimals is not None else "NO_TICK_SCALE",
    }


def pairs(
    trades: Iterable[Trade], symbol: str, decimals: int | None
) -> list[dict[str, Any]]:
    """Seller -> buyer per pair of *symbol*'s trades, with each side's share."""
    count: Counter[tuple[str, str]] = Counter()
    volume: Counter[tuple[str, str]] = Counter()
    value: Counter[tuple[str, str]] = Counter()
    sold: Counter[str] = Counter()
    bought: Counter[str] = Counter()
    for t in trades:
        if t.seller is None or t.buyer is None:
            continue
        key = (t.seller, t.buyer)
        count[key] += 1
        volume[key] += t.qty
        value[key] += t.qty * t.price_ticks
        sold[t.seller] += t.qty
        bought[t.buyer] += t.qty
    return [
        {
            "seller": seller,
            "buyer": buyer,
            "symbol": symbol,
            "trades": count[(seller, buyer)],
            "volume": volume[(seller, buyer)],
            "value": _value(value[(seller, buyer)], decimals),
            "seller_share": volume[(seller, buyer)] / sold[seller],
            "buyer_share": volume[(seller, buyer)] / bought[buyer],
        }
        for seller, buyer in sorted(count)
    ]


def roles(trades: Iterable[Trade], symbol: str) -> list[dict[str, Any]]:
    """Each gateway's bought and sold shares in *symbol*, as maker, taker or
    in an auction (no aggressor), and its share of the symbol's two sides."""
    rows: dict[str, Counter[str]] = {}
    total = 0
    for t in trades:
        if t.seller is None or t.buyer is None:
            continue
        total += t.qty
        for gateway, side in ((t.buyer, "BUY"), (t.seller, "SELL")):
            c = rows.setdefault(gateway, Counter())
            c["bought" if side == "BUY" else "sold"] += t.qty
            if t.aggressor not in ("BUY", "SELL"):
                c["auction"] += t.qty
            else:
                c["taker" if t.aggressor == side else "maker"] += t.qty
    return [
        {
            "gateway": gateway,
            "symbol": symbol,
            **{k: c[k] for k in ("bought", "sold", "maker", "taker", "auction")},
            "volume_share": (c["bought"] + c["sold"]) / (2 * total),
        }
        for gateway, c in sorted(rows.items())
    ]


def buckets(
    trades: Sequence[Trade], start: int, end: int, bucket_ns: int
) -> list[dict[str, Any]]:
    """The window's non-empty buckets, each with its pairs' trades and volume."""
    out: dict[int, Counter[tuple[str, str]]] = {}
    counts: dict[int, Counter[tuple[str, str]]] = {}
    for t in trades:
        if t.seller is None or t.buyer is None:
            continue
        i = (t.t - start) // bucket_ns
        out.setdefault(i, Counter())[(t.seller, t.buyer)] += t.qty
        counts.setdefault(i, Counter())[(t.seller, t.buyer)] += 1
    return [
        {
            "from_ns": start + i * bucket_ns,
            "to_ns": min(start + (i + 1) * bucket_ns, end),
            "pairs": [
                {"seller": s, "buyer": b, "trades": counts[i][(s, b)], "volume": v}
                for (s, b), v in sorted(out[i].items())
            ],
        }
        for i in sorted(out)
    ]


def frames(
    kind: str,
    trades: Sequence[Trade],
    masks: Sequence[Span],
    start: int,
    end: int,
    decimals: int | None,
    *,
    budget: int,
    idle_ns: int,
) -> dict[str, Any]:
    """The playback frames of *kind* (``flow_ring`` or ``sankey``)."""
    net: Counter[str] = Counter()
    flow: Counter[tuple[str, str]] = Counter()
    flow_n: Counter[tuple[str, str]] = Counter()

    def state() -> dict[str, Any]:
        pairs = {
            "pairs": [
                {"seller": s, "buyer": b, "trades": flow_n[(s, b)], "volume": v}
                for (s, b), v in sorted(flow.items())
            ]
        }
        # The ring draws the pair flows as edges and the net as node bars.
        return (
            {"net": dict(sorted(net.items())), **pairs} if kind == FLOW_RING else pairs
        )

    def apply(t: Trade) -> None:
        if t.seller is None or t.buyer is None:
            return
        net[t.buyer] += t.qty
        net[t.seller] -= t.qty
        flow[(t.seller, t.buyer)] += t.qty
        flow_n[(t.seller, t.buyer)] += 1

    times = [t.t for t in trades]
    skipped = [
        {"from_ns": a, "to_ns": b, "duration_ns": b - a}
        for a, b in zip(times, times[1:], strict=False)
        if b - a > idle_ns
    ]
    body: dict[str, Any] = {
        "source": RECORDED,
        "budget": budget,
        "skipped": skipped,
        "skipped_ns": sum(s["duration_ns"] for s in skipped),
    }
    if len(trades) + len(masks) <= budget:
        out: list[dict[str, Any]] = []
        pending = list(masks)
        for t in trades:
            while pending and pending[0].start <= t.t:
                out.append(_freeze(pending.pop(0)))
            apply(t)
            out.append(
                {
                    "event": "trade",
                    "key": t.key,
                    "t_ns": t.t,
                    "seller": t.seller,
                    "buyer": t.buyer,
                    "qty": t.qty,
                    "price": {
                        "ticks": t.price_ticks,
                        "money": money(t.price_ticks, decimals),
                    },
                    **state(),
                }
            )
        out += [_freeze(m) for m in pending]
        return {**body, "bucketed": False, "frames": _numbered(out)}
    span = -(-(end - start) // budget)  # ceil
    grouped: dict[int, list[Trade]] = {}
    for t in trades:
        grouped.setdefault((t.t - start) // span, []).append(t)
    out = []
    for i in sorted(grouped):
        lo, hi = start + i * span, min(start + (i + 1) * span, end)
        group = grouped[i]
        for t in group:
            apply(t)
        out.append(
            {
                "event": "bucket",
                "from_ns": lo,
                "to_ns": hi,
                "trades": len(group),
                "volume": sum(t.qty for t in group),
                "first_key": group[0].key,
                "last_key": group[-1].key,
                "masks": sorted(
                    {m.kind for m in masks if m.kind and m.start < hi and m.end > lo}
                ),
                **state(),
            }
        )
    return {**body, "bucketed": True, "frames": _numbered(out)}


def _freeze(m: Span) -> dict[str, Any]:
    return {"event": m.kind, "from_ns": m.start, "to_ns": m.end, "freeze": True, "detail": m.detail}  # fmt: skip


def _numbered(out: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"seq": i, **f} for i, f in enumerate(out)]


def bucket_count(start: int, end: int, bucket_ns: int) -> int:
    return -(-(end - start) // bucket_ns)


__all__ = [
    "FLOW_RING",
    "KINDS",
    "NEWS_ABSORPTION",
    "RECORDED",
    "SANKEY",
    "bucket_count",
    "buckets",
    "frames",
    "pairs",
    "roles",
]
