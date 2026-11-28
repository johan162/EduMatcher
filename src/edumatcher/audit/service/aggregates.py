"""Descriptive aggregates of one generation (workplan AG14, design §3.2),
materialised by the ``prepare`` job into ``aggregates.json``.

The counting rules are design §3.2's:

* a venue execution is one ``trade.executed`` identity (its ``id``) within
  its run, counted once whatever fills and drop copies say; a repeated
  identity is a duplicate, reported and not counted. A trade involves its
  buyer's and its seller's gateway once each (once, for a self-trade);
* submitted commands (per family), admitted orders, quote legs, owner
  cancellations, system cancellations (by the engine's reason, so a quote
  replacement and a halt cancel stay apart) and orders still open are
  separate counts, from the commands and the market model's lifelines;
* quantities and values are kept per symbol, in the symbol's own shares
  and integer ticks; money is only ever a symbol's ticks at its recorded
  ``tick_decimals`` (:func:`metrics.money`), never summed across symbols;
* lifetimes are the lifelines' (admission to end, receipt clock); an order
  still open is right-censored, counted and left out of the median;
* the outcome funnel follows a gateway's order entries (never quote legs):
  each is refused (by the engine's reject code) or admitted, and each
  admitted order ends once (filled, owner-cancelled, system-cancelled by
  reason, expired) or is still open; partially filled orders are counted
  within their end.

The ratios (:mod:`metrics`) are computed from these counts when read.
"""

from __future__ import annotations

import statistics
from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Any

from edumatcher.audit.replay import kinds
from edumatcher.audit.replay.facts import Fact
from edumatcher.audit.replay.rerun import command_topics
from edumatcher.audit.service.market import (
    END_EXPIRED,
    END_FILLED,
    END_OPEN,
    END_OWNER,
    END_SYSTEM,
)

AGGREGATES = "aggregates.json"


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _gateway() -> dict[str, Any]:
    return {
        "commands": Counter(),
        "executions": 0,
        "orders_admitted": 0,
        "quote_legs": 0,
        "owner_cancels": 0,
        "system_cancels": Counter(),
        "open": 0,
        "lifetimes": [],
        "symbols": {},
        "rejects": Counter(),
        "ends": Counter(),
        "partial": Counter(),
    }


#: The funnel's ends, in the order it shows them (system cancels per reason).
_ENDS = (END_FILLED, END_OWNER, END_SYSTEM, END_EXPIRED, END_OPEN)


def _outcomes(g: Mapping[str, Any]) -> dict[str, Any]:
    ends: Counter[tuple[str, str | None]] = g["ends"]
    rank = {end: i for i, end in enumerate(_ENDS)}
    keys = set(ends) | {(e, None) for e in _ENDS if e != END_SYSTEM}
    rejected = sum(g["rejects"].values())
    admitted = sum(ends.values())
    return {
        "submitted": admitted + rejected,
        "rejected": rejected,
        "reject_reasons": dict(sorted(g["rejects"].items())),
        "admitted": admitted,
        "ends": [
            {"end": end, "reason": reason, "orders": ends[(end, reason)], "partially_filled": g["partial"][(end, reason)]}  # fmt: skip
            for end, reason in sorted(keys, key=lambda k: (rank.get(k[0], len(_ENDS)), k[0], k[1] or ""))  # fmt: skip
        ],
    }


def _side() -> dict[str, int]:
    return {
        "bought_qty": 0,
        "sold_qty": 0,
        "bought_ticks": 0,
        "sold_ticks": 0,
        "admitted_qty": 0,
        "executed_qty": 0,
        "orders": 0,
    }


def _symbol() -> dict[str, Any]:
    return {
        "executions": 0,
        "volume": 0,
        "value_ticks": 0,
        "low": None,
        "high": None,
        "first": None,
        "last": None,
        "orders_admitted": 0,
        "quote_legs": 0,
        "owner_cancels": 0,
        "system_cancels": Counter(),
        "gateways": set(),
    }


def compute(
    facts: Iterable[Fact],
    orders: Mapping[tuple[str, int], Mapping[str, Any]],
    rejects: Iterable[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """The aggregates of *facts* (canonical order), the admitted *orders*
    (``MarketModel.orders``) and the refused entries (``MarketModel.rejects``),
    as plain JSON."""
    commands = command_topics()
    gateways: dict[str, dict[str, Any]] = {}
    symbols: dict[str, dict[str, Any]] = {}
    scales: dict[str, int] = {}
    seen: set[tuple[int, str]] = set()
    duplicates = 0

    def gw(name: str) -> dict[str, Any]:
        return gateways.setdefault(name, _gateway())

    def sym(name: str) -> dict[str, Any]:
        return symbols.setdefault(name, _symbol())

    for f in facts:
        p = f.payload
        if f.symbol and (decimals := _int(p.get("tick_decimals"))) is not None:
            scales.setdefault(f.symbol, decimals)
        if f.topic in commands:
            who = p.get("gateway_id") or f.actor
            if isinstance(who, str):
                gw(who)["commands"][f.kind] += 1
            continue
        if f.kind != kinds.TRADE_EXECUTED:
            continue
        trade_id, symbol = p.get("id"), p.get("symbol")
        qty, ticks = _int(p.get("quantity")), _int(p.get("price_ticks"))
        if not isinstance(trade_id, str) or not isinstance(symbol, str) or qty is None or ticks is None:  # fmt: skip
            continue
        if (f.publisher_run, trade_id) in seen:
            duplicates += 1
            continue
        seen.add((f.publisher_run, trade_id))
        s = sym(symbol)
        s["executions"] += 1
        s["volume"] += qty
        s["value_ticks"] += qty * ticks
        s["low"] = ticks if s["low"] is None else min(s["low"], ticks)
        s["high"] = ticks if s["high"] is None else max(s["high"], ticks)
        s["first"] = ticks if s["first"] is None else s["first"]
        s["last"] = ticks
        buyer, seller = p.get("buy_gateway_id"), p.get("sell_gateway_id")
        for name in {g for g in (buyer, seller) if isinstance(g, str)}:
            g = gw(name)
            g["executions"] += 1
            side = g["symbols"].setdefault(symbol, _side())
            if name == buyer:
                side["bought_qty"] += qty
                side["bought_ticks"] += qty * ticks
            if name == seller:
                side["sold_qty"] += qty
                side["sold_ticks"] += qty * ticks
            s["gateways"].add(name)

    for a in orders.values():
        owner, symbol = a.get("gateway"), a["symbol"]
        if not isinstance(owner, str):
            continue
        g = gw(owner)
        s = sym(symbol)
        leg = "quote_legs" if a["quote"] else "orders_admitted"
        g[leg] += 1
        s[leg] += 1
        s["gateways"].add(owner)
        side = g["symbols"].setdefault(symbol, _side())
        side["orders"] += 1
        side["admitted_qty"] += a["quantity"]
        side["executed_qty"] += a["filled"]
        if a["end"] == END_OWNER:
            g["owner_cancels"] += 1
            s["owner_cancels"] += 1
        elif a["end"] == END_SYSTEM:
            reason = a.get("reason") or "UNSTATED"
            g["system_cancels"][reason] += 1
            s["system_cancels"][reason] += 1
        if a["end"] == END_OPEN:
            g["open"] += 1
        elif a["lifetime"] is not None:
            g["lifetimes"].append(a["lifetime"])
        if not a["quote"]:
            end = (a["end"], (a.get("reason") or "UNSTATED") if a["end"] == END_SYSTEM else None)  # fmt: skip
            g["ends"][end] += 1
            g["partial"][end] += 0 < a["filled"] < a["quantity"]

    for r in rejects:
        if isinstance(r.get("gateway"), str):
            gw(r["gateway"])["rejects"][str(r["code"])] += 1

    out_gateways = {}
    for name, g in sorted(gateways.items()):
        lifetimes = g.pop("lifetimes")
        outcomes = _outcomes(g)
        for key in ("rejects", "ends", "partial"):
            del g[key]
        out_gateways[name] = {
            **g,
            "outcomes": outcomes,
            "commands": dict(sorted(g["commands"].items())),
            "system_cancels": dict(sorted(g["system_cancels"].items())),
            "lifetime": {
                "median_ns": int(statistics.median(lifetimes)) if lifetimes else None,
                "n": len(lifetimes),
                "censored": g["open"],
            },
            "symbols": dict(sorted(g["symbols"].items())),
        }
    return {
        "gateways": out_gateways,
        "symbols": {
            name: {
                **s,
                "tick_decimals": scales.get(name),
                "system_cancels": dict(sorted(s["system_cancels"].items())),
                "gateways": sorted(s["gateways"]),
            }
            for name, s in sorted(symbols.items())
        },
        "scales": dict(sorted(scales.items())),
        "executions": len(seen),
        "duplicate_trades": duplicates,
    }


__all__ = ["AGGREGATES", "compute"]
