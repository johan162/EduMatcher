"""The metric registry (workplan AG12, AG14; design §3.2: the backend owns
metric definitions, and every view uses the same).

:data:`METRICS` defines every descriptive metric ``/summary``,
``/participants`` and ``/symbols`` report (versioned: :data:`VERSION`), and
the functions below shape their rows from the counts the ``prepare`` job
materialised (:mod:`aggregates`). A ratio with a zero denominator is null
with its numerator, never zero or infinity. Money is a symbol's integer
ticks at its recorded scale (:func:`money`), never a sum across symbols.

``/analyze`` (the Explorer's Pivot) computes one :data:`MEASURES` entry over
the admitted orders that match a filter, grouped by up to two
:data:`DIMENSIONS`. Both are enumerated: no expression, column name or
code comes from a request. A dimension is also a field of the episodes
filter grammar under the same name, so a cell's rows are one
``/episodes`` filter away.
"""

from __future__ import annotations

import statistics
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Any

from edumatcher.audit.replay import kinds
from edumatcher.audit.service.market import END_OWNER

#: The population every measure here is over.
POPULATION = (
    "Admitted orders and quote legs (order episodes that reached the book), "
    "in the snapshot or window, that pass the filter"
)


@dataclass(frozen=True)
class Cell:
    value: float | int | None
    numerator: int | None
    denominator: int | None
    #: The rows the value is computed over.
    n: int


@dataclass(frozen=True)
class Measure:
    id: str
    label: str
    unit: str
    definition: str
    compute: Callable[[Sequence[dict[str, Any]]], Cell]


@dataclass(frozen=True)
class Dimension:
    id: str
    label: str
    #: The column of the episodes table (build.py) it groups by.
    column: str


def _orders(rows: Sequence[dict[str, Any]]) -> Cell:
    return Cell(len(rows), None, None, len(rows))


def _owner_cancel_rate(rows: Sequence[dict[str, Any]]) -> Cell:
    cancelled = sum(r["end_kind"] == END_OWNER for r in rows)
    return Cell(
        cancelled / len(rows) if rows else None, cancelled, len(rows), len(rows)
    )


def _median_lifetime(rows: Sequence[dict[str, Any]]) -> Cell:
    ended = [r["lifetime_ns"] for r in rows if r["lifetime_ns"] is not None]
    value = int(statistics.median(ended)) if ended else None
    return Cell(value, None, None, len(ended))


MEASURES: dict[str, Measure] = {
    m.id: m
    for m in (
        Measure("orders", "Orders", "orders", "How many admitted orders", _orders),
        Measure(
            "owner_cancel_rate",
            "Owner-cancel rate",
            "share",
            "Orders cancelled by their own gateway (cancel.owner: its cancel, "
            "a quote cancel or an OCO cancel) over admitted orders",
            _owner_cancel_rate,
        ),
        Measure(
            "median_lifetime",
            "Median lifetime",
            "ns",
            "The median time from admission to the order's end, over orders "
            "that ended (one still resting has no lifetime); receipt clock",
            _median_lifetime,
        ),
    )
}

DIMENSIONS: dict[str, Dimension] = {
    d.id: d
    for d in (
        Dimension("gateway", "Gateway", "actor"),
        Dimension("symbol", "Symbol", "symbol"),
        Dimension("phase", "Phase at admission", "phase"),
        Dimension("type", "Order type", "type"),
        Dimension("side", "Side", "side"),
        Dimension("end", "End", "end_kind"),
        Dimension("run", "Engine run", "run"),
    )
}

#: At most this many dimensions per pivot (design §8: up to two).
MAX_DIMENSIONS = 2

#: The registry's version: a changed definition is a new version.
VERSION = 1
#: The fill ratio's amendment policy: an order's admitted shares are the
#: largest quantity it carried (admitted, or amended up); a reduction does
#: not shrink them, and the final quantity is never silently used.
FILL_POLICY = "max_quantity@1"
#: Command families the message-to-trade ratio counts (order entry,
#: amendment, cancellation and quoting; not risk, admin or session commands).
COUNTED_COMMANDS = (
    kinds.ORDER_NEW,
    kinds.ORDER_AMEND,
    kinds.ORDER_CANCEL,
    kinds.ORDER_OCO,
    kinds.ORDER_OCO_CANCEL,
    kinds.ORDER_COMBO,
    kinds.ORDER_COMBO_CANCEL,
    kinds.QUOTE_NEW,
    kinds.QUOTE_CANCEL,
)
NO_TICK_SCALE = "NO_TICK_SCALE"


@dataclass(frozen=True)
class Metric:
    label: str
    unit: str
    definition: str
    formula: str
    denominator: str | None = None
    policy: str | None = None


METRICS: dict[str, Metric] = {
    "executions": Metric(
        "Executions",
        "executions",
        "Venue executions: one per trade.executed identity within its run, whatever "
        "fills and drop copies say; a repeated identity is a duplicate, not counted. "
        "For a gateway, those it was buyer or seller in (a self-trade once).",
        "count(distinct (run, trade id))",
    ),
    "commands": Metric(
        "Commands",
        "commands",
        "Commands the gateway submitted, per family (the engine's command topics), "
        "accepted or not.",
        "count per command family",
    ),
    "orders_admitted": Metric(
        "Admitted orders",
        "orders",
        "Orders the engine admitted to the book (their lifelines); quote legs counted "
        "apart.",
        "count(admitted orders)",
    ),
    "quote_legs": Metric(
        "Quote legs",
        "legs",
        "Legs of two-sided quotes the engine admitted; a quote update is not an order.",
        "count(admitted quote legs)",
    ),
    "owner_cancels": Metric(
        "Owner cancellations",
        "orders",
        "Admitted orders and legs that ended by their own gateway's cancel (an order, "
        "quote or OCO cancel). Not cancel requests.",
        "count(end = cancel.owner)",
    ),
    "system_cancels": Metric(
        "System cancellations",
        "orders",
        "Admitted orders and legs the engine cancelled, per its reason (a quote "
        "replacement, a halt, self-match prevention, insufficient liquidity, ...).",
        "count(end = cancel.system) per cancel_reason",
    ),
    "cancelled_order_rate": Metric(
        "Cancelled-order rate",
        "share",
        "Owner cancellations over the entry cohort: every order and leg admitted in "
        "the snapshot. Orders still open at its end are censored, shown, and stay in "
        "the cohort.",
        "owner_cancels / (orders_admitted + quote_legs)",
        "orders and legs admitted in the snapshot",
    ),
    "message_to_trade": Metric(
        "Message-to-trade ratio",
        "messages per execution",
        "Counted commands (order entry, amendment, cancel, OCO, combo, quote, quote "
        "cancel) over the executions the gateway took part in. With no execution the "
        "ratio is undefined: null, with its numerator.",
        "counted commands / executions",
        "executions involving the gateway",
    ),
    "fill_ratio": Metric(
        "Fill ratio",
        "share",
        "Shares executed over shares admitted, per symbol, under the amendment policy: "
        "an order's admitted shares are the largest quantity it carried.",
        "executed shares / admitted shares",
        "admitted shares (max_quantity@1)",
        FILL_POLICY,
    ),
    "lifetime": Metric(
        "Order lifetime",
        "ns",
        "Admission to the order's end on the receipt clock. Orders still open are "
        "right-censored: counted, and left out of the median.",
        "median(end - admission) over ended orders",
        "ended orders (n); censored apart",
    ),
    "volume": Metric(
        "Volume",
        "shares of the symbol",
        "Shares executed in the symbol, once per execution. Never summed across symbols.",  # fmt: skip
        "sum(quantity)",
    ),
    "value": Metric(
        "Traded value",
        "the symbol's price unit",
        "Price times quantity per execution, in integer ticks, and in money only at "
        "the symbol's recorded tick scale (null, NO_TICK_SCALE, without one).",
        "sum(price_ticks * quantity) / 10^tick_decimals",
    ),
    "price_range": Metric(
        "Price range",
        "the symbol's price unit",
        "The lowest, highest, first and last execution price, in ticks and at the "
        "recorded scale.",
        "min, max, first, last of price_ticks",
    ),
}


#: Market quality (AG15, design §3.3), per share in the symbol's price units.
METRICS.update(
    {
        "quoted_spread": Metric(
            "Quoted spread",
            "the symbol's price unit",
            "Best ask minus best bid, weighted by the time each recorded book observation "
            "was valid, over eligible time: continuous trading, two-sided, outside gaps "
            "and halts. Never averaged per event.",
            "sum((ask - bid) * valid time) / eligible time",
            "eligible time",
        ),
        "depth": Metric(
            "Depth",
            "shares",
            "Displayed shares within N ticks of the best price on each side, weighted by "
            "time over eligible time.",
            "sum(shares within N ticks * valid time) / eligible time",
            "eligible time",
        ),
        "presence": Metric(
            "Two-sided presence",
            "share",
            "The two-sided share of the observed continuous time outside gaps and halts.",  # fmt: skip
            "two-sided time / (two-sided + one-sided time)",
            "observed continuous time",
        ),
        "effective_spread": Metric(
            "Effective spread",
            "the symbol's price unit",
            "Per share, from the taker's side: 2 * side_sign * (price - mid(t-)), mid(t-) "
            "the last eligible observation that began strictly before the trade. Auction "
            "prints and trades with no eligible mid are excluded and counted.",
            "2 * side_sign * (price - mid(t-))",
            "benchmarked continuous trades (share- and trade-weighted)",
        ),
        "price_impact": Metric(
            "Price impact",
            "the symbol's price unit",
            "Per share, from the taker's side, at a declared horizon: "
            "2 * side_sign * (mid(t + horizon) - mid(t-)).",
            "2 * side_sign * (mid(t + h) - mid(t-))",
            "trades with an eligible mid at both ends",
        ),
        "realized_spread": Metric(
            "Realized spread",
            "the symbol's price unit",
            "Effective spread less price impact: 2 * side_sign * (price - mid(t + horizon)).",  # fmt: skip
            "2 * side_sign * (price - mid(t + h))",
            "trades with an eligible mid at both ends",
        ),
    }
)


#: The Overview's strip and the Participants funnel (AG18).
METRICS.update(
    {
        "activity": Metric(
            "Activity",
            "events per bin",
            "Per time bin on the receipt clock: orders and quote legs admitted (at "
            "admission), executions (once per trade), owner and system cancellations "
            "(at the order's end) and order entries the engine refused.",
            "count per bin and layer",
        ),
        "outcomes": Metric(
            "Order outcomes",
            "orders",
            "The gateway's order entries (quote legs apart): refused by the engine "
            "(per reject code) or admitted; each admitted order ends once, filled, "
            "owner-cancelled, system-cancelled (per reason), expired, or is still "
            "open. Partially filled orders are counted within their end.",
            "submitted = rejected + admitted = rejected + sum(ends)",
            "order entries the engine answered",
        ),
        "roles": Metric(
            "Role",
            "shares of the symbol",
            "A gateway's executed shares in the symbol as maker (its resting order "
            "was hit), taker (it was the aggressor) or in an auction uncross (no "
            "aggressor); volume_share is its bought plus sold over twice the "
            "symbol's volume (each share has two sides).",
            "sum(quantity) per side and role",
            "twice the symbol's volume",
        ),
    }
)


#: Counterparty flows (AG17).
METRICS.update(
    {
        "flow_volume": Metric(
            "Flow",
            "shares of the symbol",
            "Shares the seller sold to the buyer in the symbol, once per execution "
            "(a self-trade once, from a gateway to itself).",
            "sum(quantity) per (seller, buyer, symbol)",
        ),
        "flow_share": Metric(
            "Pair share",
            "share",
            "A pair's volume over all its seller sold (seller_share), and over all "
            "its buyer bought (buyer_share), in the symbol and window.",
            "pair volume / side's volume",
            "the seller's or the buyer's volume in the symbol",
        ),
    }
)


def definitions(*ids: str) -> dict[str, dict[str, Any]]:
    """The registry entries *ids*, as API metadata."""
    return {i: {k: v for k, v in asdict(METRICS[i]).items()} for i in ids}


def money(ticks: int | None, decimals: int | None) -> str | None:
    """*ticks* in money at the symbol's recorded scale, exactly; None without one."""
    if ticks is None or decimals is None:
        return None
    return str(Decimal(ticks).scaleb(-decimals))


def _ratio(numerator: int, denominator: int, reason: str) -> dict[str, Any]:
    return {
        "value": numerator / denominator if denominator else None,
        "numerator": numerator,
        "denominator": denominator,
        "reason": None if denominator else reason,
    }


def _price(ticks: int | None, decimals: int | None) -> dict[str, Any]:
    return {"ticks": ticks, "money": money(ticks, decimals)}


def _value(ticks: int, decimals: int | None) -> dict[str, Any]:
    return {
        "ticks": ticks,
        "money": money(ticks, decimals),
        "reason": None if decimals is not None else NO_TICK_SCALE,
    }


def participant(name: str, g: Mapping[str, Any]) -> dict[str, Any]:
    """A gateway's row: counts and ratios, no quantity summed across symbols."""
    admitted = g["orders_admitted"] + g["quote_legs"]
    counted = sum(n for kind, n in g["commands"].items() if kind in COUNTED_COMMANDS)
    cancelled = _ratio(g["owner_cancels"], admitted, "no admitted order")
    life = g["lifetime"]
    return {
        "gateway": name,
        "commands": g["commands"],
        "executions": g["executions"],
        "orders_admitted": g["orders_admitted"],
        "quote_legs": g["quote_legs"],
        "owner_cancels": g["owner_cancels"],
        "system_cancels": g["system_cancels"],
        "open": g["open"],
        "cancelled_order_rate": {**cancelled, "censored": g["open"]},
        "message_to_trade": _ratio(counted, g["executions"], "no execution involving the gateway"),  # fmt: skip
        "lifetime": {
            "median_ns": None if life["median_ns"] is None else str(life["median_ns"]),
            "n": life["n"],
            "censored": life["censored"],
        },
        "symbols": sorted(g["symbols"]),
        "outcomes": g["outcomes"],
    }


def participant_symbols(g: Mapping[str, Any], scales: Mapping[str, int]) -> list[dict[str, Any]]:  # fmt: skip
    """A gateway's activity per symbol, in that symbol's shares and ticks."""
    rows = []
    for symbol, side in g["symbols"].items():
        decimals = scales.get(symbol)
        fill = _ratio(side["executed_qty"], side["admitted_qty"], "no admitted shares")
        rows.append(
            {
                "symbol": symbol,
                "tick_decimals": decimals,
                "orders": side["orders"],
                "bought_qty": side["bought_qty"],
                "sold_qty": side["sold_qty"],
                "bought_value": _value(side["bought_ticks"], decimals),
                "sold_value": _value(side["sold_ticks"], decimals),
                "admitted_qty": side["admitted_qty"],
                "executed_qty": side["executed_qty"],
                "fill_ratio": {**fill, "policy": FILL_POLICY},
            }
        )
    return rows


def symbol(name: str, s: Mapping[str, Any]) -> dict[str, Any]:
    """A symbol's row, in its own shares and its own price scale."""
    decimals = s["tick_decimals"]
    return {
        "symbol": name,
        "tick_decimals": decimals,
        "executions": s["executions"],
        "volume": s["volume"],
        "value": _value(s["value_ticks"], decimals),
        "low": _price(s["low"], decimals),
        "high": _price(s["high"], decimals),
        "first": _price(s["first"], decimals),
        "last": _price(s["last"], decimals),
        "orders_admitted": s["orders_admitted"],
        "quote_legs": s["quote_legs"],
        "owner_cancels": s["owner_cancels"],
        "system_cancels": s["system_cancels"],
        "gateways": s["gateways"],
    }


__all__ = [
    "COUNTED_COMMANDS",
    "FILL_POLICY",
    "METRICS",
    "VERSION",
    "Metric",
    "definitions",
    "money",
    "participant",
    "participant_symbols",
    "symbol",
    "DIMENSIONS",
    "MAX_DIMENSIONS",
    "MEASURES",
    "POPULATION",
    "Cell",
    "Dimension",
    "Measure",
]
