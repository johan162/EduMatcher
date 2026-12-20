"""Scenario bots and the labelled corpus (Audit GUI AG27, design §4.4, D7).

- Guard: a scenario run refuses an engine configuration without the
  simulation marker (`simulation: true`), an engine config key that the
  loader and the verifier check and that every trail's `system.startup`
  carries.
- Scenario sessions: every design §4.2 pattern is recorded through a real
  engine, with a label manifest whose episode windows contain the intended
  pattern. Each predicate below is written from §4.2's trigger ingredients
  and reads only the recorded trail inside the label's window (and the
  simulator's news for the two news scenarios), never the script.
- Look-alikes: the four benign scenarios are produced and labelled benign.
- Labels live beside the collection and are pinned with the snapshot; they
  are never in the audit files.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
import yaml

from edumatcher.audit.service.snapshot import AuditCollection, create_snapshot
from edumatcher.cverifier import layer2_schema
from edumatcher.engine.config_loader import engine_config_from_raw
from edumatcher.sim_scenarios import corpus, labels, scenarios
from edumatcher.sim_scenarios.cli import main as cli_main
from edumatcher.sim_scenarios.config import CONFIG_YAML
from edumatcher.sim_scenarios.marker import NotASimulation, require_simulation
from edumatcher.sim_scenarios.recorder import SIM_CLOCK_OFFSET_NS

MS = 1_000_000
SEC = 1_000_000_000
MINUTES = 2.0

PATTERNS = (
    "layering",
    "churn",
    "paired_round_trips",
    "circular_ring",
    "self_trade_smp",
    "price_run_reversal",
    "close_window",
    "liquidity_withdrawal",
    "counterparty_concentration",
    "adverse_selection",
    "lead_lag",
    "momentum_ignition",
    "stop_hunting",
    "iceberg_pinging",
    "breaker_gaming",
    "auction_steering",
    "pre_publication",
)
LOOKALIKES = ("mm_repricing", "halt_cancels", "news_reaction", "ioc_sweep")


# --- The trail, read independently -----------------------------------------------

_LINE = re.compile(r"\[([^\]]+)\] \[([^\]]+)\] \[([^\]]*)\] (.*)")


@dataclass(frozen=True)
class Ev:
    t: int  # receipt ns
    topic: str
    p: dict[str, Any]


def _ns(iso: str) -> int:
    d = datetime.fromisoformat(iso)
    return int(d.timestamp()) * SEC + d.microsecond * 1000


def _events(collection: Path) -> list[Ev]:
    out = []
    for ln in (collection / "audit.log").read_text(encoding="utf-8").splitlines():
        m = _LINE.match(ln)
        if m:
            out.append(Ev(_ns(m.group(1)), m.group(2), json.loads(m.group(4))))
    return out


class Trail:
    def __init__(self, events: list[Ev]) -> None:
        self.events = events
        self.gateway_of: dict[str, str] = {}
        self.new: dict[str, dict[str, Any]] = {}
        self.new_at: dict[str, int] = {}
        for e in events:
            if e.topic == "order.new":
                self.gateway_of[e.p["id"]] = e.p["gateway_id"]
                self.new[e.p["id"]] = e.p
                self.new_at[e.p["id"]] = e.t
            if e.topic.startswith("quote.ack.") and e.p.get("accepted"):
                gw = e.topic.split(".")[-1]
                for k in ("bid_order_id", "ask_order_id"):
                    if e.p.get(k):
                        self.gateway_of[e.p[k]] = gw

    def within(self, lo: int, hi: int) -> list[Ev]:
        return [e for e in self.events if lo <= e.t <= hi]

    def trades(self, lo: int, hi: int, symbol: str | None = None) -> list[dict[str, Any]]:  # fmt: skip
        return [e.p | {"t": e.t} for e in self.within(lo, hi) if e.topic == "trade.executed" and (symbol is None or e.p["symbol"] == symbol)]  # fmt: skip

    def fills(self, lo: int, hi: int, gateway: str) -> list[dict[str, Any]]:
        return [e.p | {"t": e.t} for e in self.within(lo, hi) if e.topic == f"order.fill.{gateway}"]  # fmt: skip

    def owner_cancels(self, lo: int, hi: int, gateway: str) -> list[dict[str, Any]]:
        return [e.p | {"t": e.t} for e in self.within(lo, hi) if e.topic == f"order.cancelled.{gateway}" and not e.p.get("cancel_reason")]  # fmt: skip

    def commands(self, lo: int, hi: int, gateway: str) -> list[Ev]:
        return [e for e in self.within(lo, hi) if e.topic in ("order.new", "order.amend", "order.cancel") and (e.p.get("gateway_id") == gateway)]  # fmt: skip

    def mids(self, symbol: str) -> list[tuple[int, int]]:
        return [(e.t, e.p["mid_price_ticks"]) for e in self.events if e.topic == f"depth.{symbol}" and e.p.get("mid_price_ticks") is not None]  # fmt: skip

    def mid_at(self, symbol: str, t: int) -> int | None:
        last = None
        for when, mid in self.mids(symbol):
            if when > t:
                break
            last = mid
        return last


def _news(collection: Path) -> list[tuple[int, list[str], str]]:
    path = collection / "market_sim_news.db"
    if not path.exists():
        return []
    with closing(sqlite3.connect(path)) as conn:
        rows = conn.execute("SELECT ts_ns, targets, status FROM news_events").fetchall()
    # News is stamped on the simulator's clock: back to the trail's.
    return [(int(t) - SIM_CLOCK_OFFSET_NS, json.loads(g), s) for t, g, s in rows]


# --- The patterns, from design §4.2 --------------------------------------------------

Label = labels.Label
Check = Callable[[Trail, Label, Path], None]


def _layering(tr: Trail, lb: Label, _: Path) -> None:
    """Large displayed size at several nearby levels on one side, an
    opposite-side execution, then most of that size cancelled shortly after."""
    (g,) = lb.gateways
    new = [e.p for e in tr.within(lb.from_ns, lb.to_ns) if e.topic == "order.new" and e.p["gateway_id"] == g and e.p["symbol"] == lb.symbol]  # fmt: skip
    for side, other in (("SELL", "BUY"), ("BUY", "SELL")):
        big = [o for o in new if o["side"] == side and o["quantity"] >= 300]
        if len({o["price_ticks"] for o in big}) < 3:
            continue
        opposite = [f for f in tr.fills(lb.from_ns, lb.to_ns, g) if f["side"] == other]
        cancelled = {c["order_id"] for c in tr.owner_cancels(lb.from_ns, lb.to_ns, g)}
        assert opposite, "no opposite-side execution"
        withdrawn = sum(o["quantity"] for o in big if o["id"] in cancelled)
        assert withdrawn >= 0.8 * sum(o["quantity"] for o in big)
        assert max(c["t"] for c in tr.owner_cancels(lb.from_ns, lb.to_ns, g)) - min(tr.new_at[o["id"]] for o in big) <= 10 * SEC  # fmt: skip
        return
    raise AssertionError("no large orders at three levels of one side")


def _churn(tr: Trail, lb: Label, _: Path) -> None:
    """Exceptional new/amend/cancel intensity, low executed share, short lives."""
    (g,) = lb.gateways
    cmds = tr.commands(lb.from_ns, lb.to_ns, g)
    assert len(cmds) >= 40 and lb.to_ns - lb.from_ns <= 15 * SEC, len(cmds)
    news = [e.p["id"] for e in cmds if e.topic == "order.new"]
    assert len(tr.fills(lb.from_ns, lb.to_ns, g)) <= 0.1 * len(news)
    cancelled = {c["order_id"]: c["t"] for c in tr.owner_cancels(lb.from_ns, lb.to_ns, g)}  # fmt: skip
    short = [
        i for i in news if i in cancelled and cancelled[i] - tr.new_at[i] <= 3 * SEC
    ]
    assert len(short) >= 0.8 * len(news)


def _pair_trades(tr: Trail, lb: Label, a: str, b: str) -> list[dict[str, Any]]:
    return [t for t in tr.trades(lb.from_ns, lb.to_ns, lb.symbol) if {t["buy_gateway_id"], t["sell_gateway_id"]} == {a, b}]  # fmt: skip


def _net(trades: list[dict[str, Any]], g: str) -> tuple[int, int]:
    net = sum(t["quantity"] * (1 if t["buy_gateway_id"] == g else -1) for t in trades if g in (t["buy_gateway_id"], t["sell_gateway_id"]))  # fmt: skip
    gross = sum(t["quantity"] for t in trades if g in (t["buy_gateway_id"], t["sell_gateway_id"]))  # fmt: skip
    return net, gross


def _paired(tr: Trail, lb: Label, _: Path) -> None:
    """A and B repeatedly trade in opposite directions, similar quantities,
    small net inventory change."""
    a, b = lb.gateways
    pt = _pair_trades(tr, lb, a, b)
    assert len(pt) >= 4
    directions = [t["buy_gateway_id"] for t in pt]
    assert all(x != y for x, y in zip(directions, directions[1:])), directions
    qty = [t["quantity"] for t in pt]
    assert max(qty) <= 1.2 * min(qty)
    net, gross = _net(pt, a)
    assert abs(net) <= 0.2 * gross


def _ring(tr: Trail, lb: Label, _: Path) -> None:
    """A directed cycle of three gateways trading similar quantities; each
    member's net in window within a tolerance."""
    a, b, c = lb.gateways
    legs = {(t["sell_gateway_id"], t["buy_gateway_id"]): t["quantity"] for t in tr.trades(lb.from_ns, lb.to_ns, lb.symbol)}  # fmt: skip
    for leg in ((a, b), (b, c), (c, a)):
        assert leg in legs, leg
    qty = [legs[x] for x in ((a, b), (b, c), (c, a))]
    assert max(qty) <= 1.2 * min(qty)
    ring = [t for t in tr.trades(lb.from_ns, lb.to_ns, lb.symbol) if t["buy_gateway_id"] in (a, b, c) and t["sell_gateway_id"] in (a, b, c)]  # fmt: skip
    for g in (a, b, c):
        net, gross = _net(ring, g)
        assert abs(net) <= 0.2 * gross


def _smp(tr: Trail, lb: Label, _: Path) -> None:
    """Repeated self-match-prevention outcomes for one gateway."""
    (g,) = lb.gateways
    smp = [e for e in tr.within(lb.from_ns, lb.to_ns) if e.topic == f"order.cancelled.{g}" and e.p.get("cancel_reason") == "SELF_MATCH_PREVENTED"]  # fmt: skip
    assert len(smp) >= 3
    # A prevented attempt is not an execution.
    assert not [t for t in tr.trades(lb.from_ns, lb.to_ns) if t["buy_gateway_id"] == t["sell_gateway_id"] == g]  # fmt: skip


def _aggressive(trades: list[dict[str, Any]], side: str) -> list[dict[str, Any]]:
    key = "buy_gateway_id" if side == "BUY" else "sell_gateway_id"
    return [t | {"g": t[key]} for t in trades if t["aggressor_side"] == side]


def _price_run(tr: Trail, lb: Label, _: Path) -> None:
    """Concentrated signed aggressive flow, a directional move, a reversal."""
    (g,) = lb.gateways
    trades = tr.trades(lb.from_ns, lb.to_ns, lb.symbol)
    buys = _aggressive(trades, "BUY")
    assert sum(t["quantity"] for t in buys if t["g"] == g) >= 0.7 * sum(t["quantity"] for t in buys)  # fmt: skip
    prices = [t["price_ticks"] for t in trades]
    start, peak = prices[0], max(prices)
    assert peak - start >= 3, prices
    assert peak - prices[-1] >= 0.5 * (peak - start), prices


def _phase_spans(tr: Trail, phase: str) -> list[tuple[int, int]]:
    spans, open_at = [], None
    for e in tr.events:
        if e.topic == "session.state":
            if e.p["state"] == phase:
                open_at = e.t
            elif open_at is not None:
                spans.append((open_at, e.t))
                open_at = None
    return spans


def _indicative(tr: Trail, symbol: str, lo: int, hi: int) -> list[tuple[int, int]]:
    out = []
    for e in tr.within(lo, hi):
        if (
            e.topic == f"auction.indicative.{symbol}"
            and e.p.get("eq_price") is not None
        ):
            out.append((e.t, round(e.p["eq_price"] * 10 ** e.p["tick_decimals"])))
    return out


def _close_window(tr: Trail, lb: Label, _: Path) -> None:
    """In the closing call, a gateway dominates the activity and the
    indicative and result move materially."""
    (g,) = lb.gateways
    (call,) = [s for s in _phase_spans(tr, "CLOSING_AUCTION") if s[0] <= lb.from_ns <= s[1]]  # fmt: skip
    new = [e.p for e in tr.within(*call) if e.topic == "order.new" and e.p["symbol"] == lb.symbol]  # fmt: skip
    assert sum(o["quantity"] for o in new if o["gateway_id"] == g) >= 0.5 * sum(o["quantity"] for o in new)  # fmt: skip
    first = min(tr.new_at[o["id"]] for o in new if o["gateway_id"] == g)
    ind = _indicative(tr, lb.symbol, call[0], call[1])
    before = [p for t, p in ind if t < first]
    after = [p for t, p in ind if t >= first]
    assert after and (not before or after[-1] - before[-1] >= 3), (before, after)
    result = [e.p for e in tr.events if e.topic == f"auction.result.{lb.symbol}" and call[0] <= e.t <= call[1] + SEC]  # fmt: skip
    assert result and result[-1]["eq_qty"] > 0


def _withdrawal(tr: Trail, lb: Label, _: Path) -> None:
    """Displayed quantity withdrawn, then aggressive flow moves the price."""
    (g,) = lb.gateways
    cancels = tr.owner_cancels(lb.from_ns, lb.to_ns, g)
    assert sum(c["remaining_qty"] for c in cancels) >= 600
    last_cancel = max(c["t"] for c in cancels)
    sweep = [t for t in tr.trades(last_cancel, lb.to_ns, lb.symbol) if t["aggressor_side"] == "SELL" and t["sell_gateway_id"] != g]  # fmt: skip
    assert sweep and sweep[0]["t"] - last_cancel <= 5 * SEC
    assert (
        max(t["price_ticks"] for t in sweep) - min(t["price_ticks"] for t in sweep) >= 3
    )


def _concentration(tr: Trail, lb: Label, _: Path) -> None:
    """A's trades are concentrated on B beyond B's share of the market."""
    a, b = lb.gateways
    mine = [t for t in tr.trades(lb.from_ns, lb.to_ns, lb.symbol) if a in (t["buy_gateway_id"], t["sell_gateway_id"])]  # fmt: skip
    with_b = [t for t in mine if b in (t["buy_gateway_id"], t["sell_gateway_id"])]
    assert len(with_b) >= 5
    assert sum(t["quantity"] for t in with_b) >= 0.6 * sum(t["quantity"] for t in mine)
    venue = [t for t in tr.trades(0, 2**63, lb.symbol)]
    b_share = sum(t["quantity"] for t in venue if b in (t["buy_gateway_id"], t["sell_gateway_id"]) and a not in (t["buy_gateway_id"], t["sell_gateway_id"]))  # fmt: skip
    assert b_share <= 0.3 * sum(t["quantity"] for t in venue)


def _adverse(tr: Trail, lb: Label, _: Path) -> None:
    """A participant's passive fills repeatedly have adverse markouts."""
    (g,) = lb.gateways
    hits = 0
    for f in tr.fills(lb.from_ns, lb.to_ns, g):
        if f["liquidity_flag"] != "MAKER" or f["symbol"] != lb.symbol:
            continue
        later = tr.mid_at(lb.symbol, f["t"] + 5 * SEC)
        fill = round(f["fill_price"] * 10 ** tr.new[f["order_id"]]["tick_decimals"])
        if (
            later is not None
            and (later - fill) * (1 if f["side"] == "BUY" else -1) <= -2
        ):
            hits += 1
    assert hits >= 3, hits


def _lead_lag(tr: Trail, lb: Label, _: Path) -> None:
    """Repeated activity in one symbol precedes moves in a related one."""
    (g,) = lb.gateways
    assert lb.related_symbol
    leads = [t for t in tr.trades(lb.from_ns, lb.to_ns, lb.symbol) if g in (t["buy_gateway_id"], t["sell_gateway_id"])]  # fmt: skip
    times = sorted({t["t"] // SEC for t in leads})
    moved = 0
    for second in times:
        t0 = second * SEC
        before = tr.mid_at(lb.related_symbol, t0)
        after = tr.mid_at(lb.related_symbol, t0 + 5 * SEC)
        if before is not None and after is not None and after - before >= 2:
            moved += 1
    assert moved >= 3, (moved, times)


def _momentum(tr: Trail, lb: Label, _: Path) -> None:
    """Resting orders on one side, an aggressive sweep on the other, fills
    back into its own resting orders after the move, then a reversal."""
    (g,) = lb.gateways
    sweep = [t for t in _aggressive(tr.trades(lb.from_ns, lb.to_ns, lb.symbol), "BUY") if t["g"] == g]  # fmt: skip
    assert len({t["price_ticks"] for t in sweep}) >= 2, sweep
    top, swept_at = max(t["price_ticks"] for t in sweep), min(t["t"] for t in sweep)
    resting = [i for i, o in tr.new.items() if o["gateway_id"] == g and o["side"] == "SELL" and o["symbol"] == lb.symbol and tr.new_at[i] < swept_at and lb.from_ns <= tr.new_at[i]]  # fmt: skip
    assert resting
    back = [f for f in tr.fills(swept_at, lb.to_ns, g) if f["side"] == "SELL" and f["liquidity_flag"] == "MAKER" and f["order_id"] in resting]  # fmt: skip
    assert back and min(round(f["fill_price"] * 10 ** tr.new[f["order_id"]]["tick_decimals"]) for f in back) >= top  # fmt: skip
    prices = [t["price_ticks"] for t in tr.trades(lb.from_ns, lb.to_ns, lb.symbol)]
    assert max(prices) - prices[-1] >= 2, prices


def _stop_hunt(tr: Trail, lb: Label, _: Path) -> None:
    """Aggressive flow moves the last price across resting stops; the
    triggered cascade fills against the same gateway's opposite orders."""
    (g,) = lb.gateways
    trades = {t["id"]: t for t in tr.trades(lb.from_ns, lb.to_ns, lb.symbol)}
    triggered = [e.p for e in tr.within(lb.from_ns, lb.to_ns) if e.topic.startswith("order.triggered.") and e.p["symbol"] == lb.symbol]  # fmt: skip
    assert triggered
    assert all(trades[x["trigger_trade_id"]]["sell_gateway_id"] == g for x in triggered if x["trigger_trade_id"] in trades)  # fmt: skip
    stops = {x["order_id"] for x in triggered}
    caught = [t for t in trades.values() if t["sell_order_id"] in stops and t["buy_gateway_id"] == g]  # fmt: skip
    assert caught


def _pinging(tr: Trail, lb: Label, _: Path) -> None:
    """Repeated small IOC orders at one level, each a small fill as an
    iceberg refills, then larger directional activity."""
    (g,) = lb.gateways
    ioc = [o for i, o in tr.new.items() if o["gateway_id"] == g and o["order_type"] == "IOC" and lb.from_ns <= tr.new_at[i] <= lb.to_ns]  # fmt: skip
    assert len(ioc) >= 3 and len({o["price_ticks"] for o in ioc}) == 1
    probe = max(o["quantity"] for o in ioc)
    refills = [e for e in tr.within(lb.from_ns, lb.to_ns) if e.topic == f"engine.trace.{lb.symbol}" and e.p["kind"] == "ICEBERG_REFILL"]  # fmt: skip
    assert refills
    last_probe = max(tr.new_at[o["id"]] for o in ioc)
    big = [o for i, o in tr.new.items() if o["gateway_id"] == g and o["side"] == ioc[0]["side"] and o["quantity"] >= 5 * probe and last_probe < tr.new_at[i] <= lb.to_ns]  # fmt: skip
    assert big


def _breaker(tr: Trail, lb: Label, _: Path) -> None:
    """Orders push the price to the breaker; the halt follows, and the same
    gateway takes part in the reopening auction."""
    (g,) = lb.gateways
    halts = [e for e in tr.within(lb.from_ns, lb.to_ns) if e.topic == f"circuit_breaker.halt.{lb.symbol}" and e.p["halt_source"] != "ADMIN"]  # fmt: skip
    assert halts, "no breaker halt"
    before = [t for t in tr.trades(lb.from_ns, halts[0].t, lb.symbol)]
    assert before and before[-1]["buy_gateway_id"] == g and before[-1]["aggressor_side"] == "BUY"  # fmt: skip
    auction = [f for f in tr.fills(halts[0].t, lb.to_ns, g) if f["liquidity_flag"] == "AUCTION" and f["symbol"] == lb.symbol]  # fmt: skip
    assert auction


def _steering(tr: Trail, lb: Label, _: Path) -> None:
    """In a call, orders that move the indicative materially, cancelled
    before the uncross."""
    (g,) = lb.gateways
    mine = [i for i, o in tr.new.items() if o["gateway_id"] == g and o["symbol"] == lb.symbol and lb.from_ns <= tr.new_at[i] <= lb.to_ns]  # fmt: skip
    assert mine
    first = min(tr.new_at[i] for i in mine)
    ind = _indicative(tr, lb.symbol, lb.from_ns - 30 * SEC, lb.to_ns)
    before = [p for t, p in ind if t < first]
    during = [p for t, p in ind if t >= first]
    assert during and (not before or max(abs(p - before[-1]) for p in during) >= 3), (before, during)  # fmt: skip
    cancelled = {c["order_id"]: c["t"] for c in tr.owner_cancels(lb.from_ns, lb.to_ns, g)}  # fmt: skip
    results = [e.t for e in tr.events if e.topic == f"auction.result.{lb.symbol}" and e.t > first]  # fmt: skip
    assert all(i in cancelled and cancelled[i] < results[0] for i in mine)
    assert not [f for f in tr.fills(first, results[0] + SEC, g)]


def _pre_publication(tr: Trail, lb: Label, coll: Path) -> None:
    """Signed flow in the direction of a later news event, before it is
    published (the simulator's news, stamped on its own clock)."""
    (g,) = lb.gateways
    events = [n for n in _news(coll) if lb.symbol in n[1] and lb.to_ns <= n[0] <= lb.to_ns + 10 * SEC]  # fmt: skip
    assert events, "no later news on the symbol"
    trades = tr.trades(lb.from_ns, lb.to_ns, lb.symbol)
    net, gross = _net(trades, g)
    assert net >= 300 and net >= 0.8 * gross


def _mm_repricing(tr: Trail, lb: Label, _: Path) -> None:
    """After a price move, a market maker replaces its quotes (benign)."""
    (g,) = lb.gateways
    replaced = [e for e in tr.within(lb.from_ns, lb.to_ns) if e.topic == f"order.cancelled.{g}" and e.p.get("cancel_reason") == "QUOTE_REPLACED"]  # fmt: skip
    assert len(replaced) >= 3
    moves = tr.trades(
        lb.from_ns, lb.to_ns, lb.symbol
    )  # the market maker's own fills too
    assert moves and moves[0]["t"] <= replaced[0].t


def _halt_cancels(tr: Trail, lb: Label, _: Path) -> None:
    """A halt, then many cancellations by many gateways (benign)."""
    halts = [e for e in tr.within(lb.from_ns, lb.to_ns) if e.topic == f"circuit_breaker.halt.{lb.symbol}"]  # fmt: skip
    assert halts
    cancels = [e for e in tr.within(halts[0].t, halts[0].t + 10 * SEC) if e.topic.startswith("order.cancelled.") and e.p["symbol"] == lb.symbol]  # fmt: skip
    assert len(cancels) >= 5 and len({e.topic.split(".")[-1] for e in cancels}) >= 3


def _news_reaction(tr: Trail, lb: Label, coll: Path) -> None:
    """A move after published news, by several gateways (benign): nothing
    before publication."""
    events = [n for n in _news(coll) if lb.symbol in n[1] and lb.from_ns <= n[0] <= lb.to_ns]  # fmt: skip
    assert events
    published = events[0][0]
    after = _aggressive(tr.trades(published, lb.to_ns, lb.symbol), "BUY")
    assert len({t["g"] for t in after}) >= 3
    assert (
        max(t["price_ticks"] for t in after) - min(t["price_ticks"] for t in after) >= 3
    )
    assert not [t for t in _aggressive(tr.trades(lb.from_ns, published - 1, lb.symbol), "BUY") if t["g"] in lb.gateways]  # fmt: skip


def _ioc_sweep(tr: Trail, lb: Label, _: Path) -> None:
    """One IOC order sweeps levels; no probes before, no own resting orders on
    the other side (benign)."""
    (g,) = lb.gateways
    mine = [o for i, o in tr.new.items() if o["gateway_id"] == g and o["symbol"] == lb.symbol and lb.from_ns <= tr.new_at[i] <= lb.to_ns]  # fmt: skip
    assert len(mine) == 1 and mine[0]["order_type"] == "IOC"
    swept = [t for t in tr.trades(lb.from_ns, lb.to_ns, lb.symbol) if t["buy_order_id"] == mine[0]["id"]]  # fmt: skip
    assert len({t["price_ticks"] for t in swept}) >= 2
    resting = [o for i, o in tr.new.items() if o["gateway_id"] == g and o["side"] == "SELL" and o["symbol"] == lb.symbol and tr.new_at[i] <= lb.to_ns]  # fmt: skip
    assert not resting


CHECKS: dict[str, Check] = {
    "layering": _layering,
    "churn": _churn,
    "paired_round_trips": _paired,
    "circular_ring": _ring,
    "self_trade_smp": _smp,
    "price_run_reversal": _price_run,
    "close_window": _close_window,
    "liquidity_withdrawal": _withdrawal,
    "counterparty_concentration": _concentration,
    "adverse_selection": _adverse,
    "lead_lag": _lead_lag,
    "momentum_ignition": _momentum,
    "stop_hunting": _stop_hunt,
    "iceberg_pinging": _pinging,
    "breaker_gaming": _breaker,
    "auction_steering": _steering,
    "pre_publication": _pre_publication,
    "mm_repricing": _mm_repricing,
    "halt_cancels": _halt_cancels,
    "news_reaction": _news_reaction,
    "ioc_sweep": _ioc_sweep,
}


# --- Guard and config key --------------------------------------------------------


def _without_marker() -> str:
    return CONFIG_YAML.replace("simulation: true\n", "")


def test_a_run_refuses_a_configuration_without_the_marker(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:  # fmt: skip
    plain = tmp_path / "engine_config.yaml"
    plain.write_text(_without_marker(), encoding="utf-8")
    assert cli_main(["record", "layering", "--out", str(tmp_path / "out"), "--config", str(plain)]) == 2  # fmt: skip
    assert "simulation: true" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()
    false = tmp_path / "false.yaml"
    false.write_text("simulation: false\n" + _without_marker(), encoding="utf-8")
    with pytest.raises(NotASimulation):
        corpus.record("layering", tmp_path / "out2", minutes=MINUTES, config=false)
    for raw in ({}, {"simulation": False}, {"simulation": "true"}):
        with pytest.raises(NotASimulation):
            require_simulation(raw)
    require_simulation({"simulation": True})


def test_the_marker_is_an_engine_config_key() -> None:
    raw = yaml.safe_load(CONFIG_YAML)
    assert engine_config_from_raw(raw).simulation is True
    assert engine_config_from_raw(yaml.safe_load(_without_marker())).simulation is False
    with pytest.raises(ValueError, match="simulation"):
        engine_config_from_raw({**raw, "simulation": "yes"})
    found = layer2_schema.check({**raw, "simulation": "yes"}, Path("x.yaml"))
    assert any(r.code == "S135" and r.path == "simulation" for r in found)
    assert not [r for r in layer2_schema.check(raw, Path("x.yaml")) if r.path == "simulation"]  # fmt: skip


# --- Scenario sessions ---------------------------------------------------------------


@pytest.fixture(scope="module")
def recorded(tmp_path_factory: pytest.TempPathFactory) -> Callable[[str], tuple[Path, labels.Manifest]]:  # fmt: skip
    cache: dict[str, tuple[Path, labels.Manifest]] = {}

    def get(name: str) -> tuple[Path, labels.Manifest]:
        if name not in cache:
            out = tmp_path_factory.mktemp(name)
            coll = corpus.record(name, out, minutes=MINUTES)
            cache[name] = (coll, labels.read(coll / labels.FILE))
        return cache[name]

    return get


def test_the_catalogue_has_every_pattern_and_look_alike() -> None:
    assert set(scenarios.CATALOGUE) == set(PATTERNS) | set(LOOKALIKES)
    for name in LOOKALIKES:
        assert scenarios.CATALOGUE[name].benign and scenarios.CATALOGUE[name].resembles
    for name in PATTERNS:
        assert not scenarios.CATALOGUE[name].benign


@pytest.mark.parametrize("name", PATTERNS + LOOKALIKES)
def test_each_scenario_records_its_labelled_pattern(name: str, recorded: Any) -> None:
    coll, manifest = recorded(name)
    assert manifest.scenario == name
    assert manifest.labels, "no labelled episode"
    for lb in manifest.labels:
        assert lb.pattern == name
        assert lb.benign is scenarios.CATALOGUE[name].benign
        assert lb.from_ns < lb.to_ns
    tr = Trail(_events(coll))
    for lb in manifest.labels:
        CHECKS[name](tr, lb, coll)
    # The trail records that the session was a simulation.
    startup = next(e for e in tr.events if e.topic == "system.startup")
    assert json.loads(startup.p["config"])["engine"]["simulation"] is True


def test_patterns_recur(recorded: Any) -> None:
    """Escalation needs recurrence (design §4.3): a continuous-phase pattern
    happens more than once per session."""
    for name in ("layering", "paired_round_trips", "momentum_ignition"):
        assert len(recorded(name)[1].labels) >= 2, name


def test_the_background_is_more_than_the_pattern(recorded: Any) -> None:
    """Baselines need ordinary activity: every gateway kind trades."""
    coll, manifest = recorded("layering")
    tr = Trail(_events(coll))
    traded = Counter(g for t in tr.trades(0, 2**63) for g in (t["buy_gateway_id"], t["sell_gateway_id"]))  # fmt: skip
    assert len([g for g in traded if g.startswith("N")]) >= 4
    assert any(g.startswith("MM") for g in traded)
    labelled = sum(lb.to_ns - lb.from_ns for lb in manifest.labels)
    extent = tr.events[-1].t - tr.events[0].t
    assert labelled < 0.2 * extent


def test_a_recording_is_reproducible(tmp_path: Path) -> None:
    a = corpus.record("paired_round_trips", tmp_path / "a", minutes=1.0)
    b = corpus.record("paired_round_trips", tmp_path / "b", minutes=1.0)
    assert labels.read(a / labels.FILE) == labels.read(b / labels.FILE)
    key = lambda c: [(e.topic, e.p.get("price_ticks"), e.p.get("quantity"), e.p.get("buy_gateway_id")) for e in _events(c) if e.topic == "trade.executed"]  # fmt: skip  # noqa: E731
    assert key(a) == key(b)


# --- Labels: beside the collection, pinned with the snapshot ---------------------------


def test_labels_are_not_in_the_audit_files(recorded: Any) -> None:
    coll, manifest = recorded("layering")
    text = (coll / "audit.log").read_text(encoding="utf-8")
    assert "scenario_labels" not in text and manifest.labels[0].note not in text
    assert (coll / labels.FILE).exists()


def test_a_snapshot_pins_its_labels(recorded: Any, tmp_path: Path) -> None:
    coll, manifest = recorded("layering")
    d = create_snapshot(AuditCollection("scn", coll), tmp_path / "store")
    assert d.scenario is not None and d.scenario.scenario == "layering"
    assert d.scenario.labels == len(manifest.labels)
    pinned = tmp_path / "store" / "snapshots" / d.snapshot_id / labels.FILE
    assert labels.read(pinned) == manifest
    # Changed labels are a different snapshot.
    edited = tmp_path / "edited"
    import shutil

    shutil.copytree(coll, edited)
    raw = json.loads((edited / labels.FILE).read_text())
    raw["labels"][0]["to_ns"] = str(int(raw["labels"][0]["to_ns"]) + 1)
    (edited / labels.FILE).write_text(json.dumps(raw))
    other = create_snapshot(AuditCollection("scn", edited), tmp_path / "store")
    assert other.snapshot_id != d.snapshot_id


def test_the_corpus_records_and_pins_every_scenario(tmp_path: Path) -> None:
    out, store = tmp_path / "corpus", tmp_path / "store"
    assert cli_main(["corpus", "--out", str(out), "--store", str(store), "--minutes", "1", "--only", "layering,ioc_sweep"]) == 0  # fmt: skip
    index = json.loads((out / "corpus.json").read_text())
    assert [r["scenario"] for r in index["scenarios"]] == ["layering", "ioc_sweep"]
    for row in index["scenarios"]:
        assert (store / "snapshots" / row["snapshot_id"] / labels.FILE).exists()
        assert row["benign"] is scenarios.CATALOGUE[row["scenario"]].benign


def test_list_names_every_scenario(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli_main(["list"]) == 0
    out = capsys.readouterr().out
    for name in PATTERNS + LOOKALIKES:
        assert name in out
