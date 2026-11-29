"""Detectors A (design §4.2, AG28): layering-like episodes, high-rate churn,
repeated paired round trips, circular trading rings, self-trade / SMP clusters.

Each finds its episodes once over the scan's scope (:mod:`.tape`) and
assigns each to the window it *starts* in, so an episode across a window
boundary is not split. A window's value is its strongest episode for the
key (0 without one); its observations are the venue's order entries in
that window, so a key's quiet windows are part of its baseline. A window qualifies when
its episode meets the rule and is at least ``baseline_ratio`` times the
key's earlier windows' mean.

A candidate is a pattern that merits examination; it establishes neither
intent nor common ownership.
"""

from __future__ import annotations

import bisect
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, ClassVar

from edumatcher.audit.service.detectors.contract import (
    Baseline,
    Detector,
    Measurement,
    Parameter,
    ScanContext,
    Spec,
    Verdict,
)
from edumatcher.audit.service.detectors.tape import SMP, Tape, tape
from edumatcher.models.generated.order import (
    PREFIX_ORDER_CANCELLED,
    PREFIX_ORDER_FILL,
    TOPIC_ORDER_NEW,
)
from edumatcher.models.generated.trade import TOPIC_TRADE_EXECUTED

RATIO = Parameter("baseline_ratio", "ratio", "How far above the key's earlier windows' mean a window must be", minimum=1.0)  # fmt: skip


@dataclass(frozen=True)
class Episode:
    key: str
    start: int
    end: int
    value: float
    inputs: dict[str, Any]
    evidence: tuple[str, ...]


@dataclass
class _Found:
    keys: list[str]
    by_key: dict[str, list[Episode]] = field(default_factory=lambda: defaultdict(list))


class EpisodeDetector(Detector):
    """Find episodes once; measure a window as its key's strongest episode."""

    _found: _Found

    def episodes(self, t: Tape, p: dict[str, Any]) -> tuple[Iterable[str], Iterable[Episode]]:  # fmt: skip
        """Every key searched, and the episodes that meet the rule."""
        raise NotImplementedError

    def keys(self, ctx: ScanContext, params: dict[str, Any]) -> list[str]:
        searched, found = self.episodes(tape(ctx), params)
        self._found = _Found(sorted(set(searched)))
        for e in found:
            self._found.by_key[e.key].append(e)
        for eps in self._found.by_key.values():
            eps.sort(key=lambda e: e.start)
        return self._found.keys

    def measure(self, ctx: ScanContext, key: str, start: int, end: int) -> Measurement:
        # The venue's activity: the market was open and trading (a quiet
        # symbol's window is still a measured zero for its keys).
        n = tape(ctx).activity(None, start, end)
        eps = [e for e in self._found.by_key.get(key, ()) if start <= e.start < end]
        if not eps:
            return Measurement(0.0, n, dict.fromkeys(self.spec.inputs, 0), ())
        best = max(eps, key=lambda e: e.value)
        return Measurement(best.value, n, best.inputs, best.evidence)

    def test(self, m: Measurement, baseline: Baseline, params: dict[str, Any]) -> Verdict:  # fmt: skip
        if m.value <= 0:
            return Verdict(False, None, "no episode")
        mean = sum(baseline.values) / len(baseline.values)
        if m.value < params["baseline_ratio"] * mean:
            return Verdict(False, m.value / mean, f"{m.value:g} is under {params['baseline_ratio']:g} x the earlier mean {mean:g}")  # fmt: skip
        strength = m.value / mean if mean else None
        return Verdict(
            True, strength, f"{m.value:g} against an earlier mean of {mean:g}"
        )


def span_runs(times: list[tuple[int, Any]], span: int, least: int) -> list[list[tuple[int, Any]]]:  # fmt: skip
    """Non-overlapping runs of at least *least* items each within *span* of
    the run's first, earliest first."""
    runs, i = [], 0
    while i < len(times):
        j = bisect.bisect_left([t for t, _ in times], times[i][0] + span, i)
        if j - i >= least:
            runs.append(times[i:j])
            i = j
        else:
            i += 1
    return runs


# --- layering-like episodes ------------------------------------------------------


class Layering(EpisodeDetector):
    spec: ClassVar[Spec] = Spec(
        id="layering",
        version="1",
        rule="A gateway enters large orders at several nearby levels of one side, executes on the other side, and cancels most of that size shortly after.",  # fmt: skip
        requires=(TOPIC_ORDER_NEW, PREFIX_ORDER_CANCELLED, PREFIX_ORDER_FILL),
        phases=(),
        order_types=("LIMIT",),
        formulas=(
            "layer = the gateway's orders on one side of a symbol with quantity >= min_order_qty, entered within cancel_within_ns of the first",  # fmt: skip
            "qualifies = distinct prices >= min_levels and an opposite-side fill between the first entry and the last cancel and owner-cancelled quantity / layered quantity >= min_cancel_share",  # fmt: skip
            "value = owner-cancelled layered quantity",
        ),
        parameters=(
            Parameter("min_levels", "count", "Distinct prices of the layer", minimum=2),
            Parameter("min_order_qty", "count", "The least quantity of a layered order", minimum=1),  # fmt: skip
            Parameter("cancel_within_ns", "ns", "A layered order is cancelled within this of its entry", minimum=1),  # fmt: skip
            Parameter("min_cancel_share", "ratio", "Of the layered quantity, cancelled by its owner", minimum=0.0, maximum=1.0),  # fmt: skip
            RATIO,
        ),
        baseline="The same gateway's earlier windows on the symbol",
        inputs=("levels", "layered_qty", "cancelled_qty", "cancelled_share", "opposite_fills", "longest_life_ns"),  # fmt: skip
        alternatives=(
            "Market-maker repricing: a market maker moves its quotes after the price moves (its quote legs are replaced by the engine, not cancelled by their owner)",  # fmt: skip
            "Risk limits or a strategy change can withdraw orders that were meant to trade",
            "A halt cancels resting interest; check the session context",
            "Cancellation does not show the orders were not meant to trade (design §4.2)",
        ),
    )

    def episodes(self, t: Tape, p: dict[str, Any]) -> tuple[Iterable[str], Iterable[Episode]]:  # fmt: skip
        keys = {f"{e.gateway}|{e.symbol}" for e in t.entries.values()}
        big: dict[tuple[str, str, str], list[Any]] = defaultdict(list)
        for e in t.entries.values():
            if e.qty >= p["min_order_qty"] and e.price is not None:
                big[(e.gateway, e.symbol, e.side)].append(e)
        fills = defaultdict(list)
        for f in t.fills:
            fills[(f.gateway, f.symbol, f.side)].append(f)
        out = []
        for (gw, sym, side), orders in big.items():
            orders.sort(key=lambda e: e.t)
            for run in span_runs([(e.t, e) for e in orders], p["cancel_within_ns"], p["min_levels"]):  # fmt: skip
                layer = [e for _, e in run]
                if len({e.price for e in layer}) < p["min_levels"]:
                    continue
                cancelled = [e for e in layer if e.id in t.cancels and t.cancels[e.id][1] is None and t.cancels[e.id][0] - e.t <= p["cancel_within_ns"]]  # fmt: skip
                qty = sum(e.qty for e in layer)
                gone = sum(e.qty for e in cancelled)
                if not cancelled or gone < p["min_cancel_share"] * qty:
                    continue
                first, last = layer[0].t, max(t.cancels[e.id][0] for e in cancelled)
                other = "BUY" if side == "SELL" else "SELL"
                opposite = [f for f in fills[(gw, sym, other)] if first <= f.t <= last]
                if not opposite:
                    continue
                inputs = {"levels": len({e.price for e in layer}), "layered_qty": qty, "cancelled_qty": gone, "cancelled_share": round(gone / qty, 4), "opposite_fills": len(opposite), "longest_life_ns": str(max(t.cancels[e.id][0] - e.t for e in cancelled))}  # fmt: skip
                evidence = tuple(e.id for e in layer) + tuple(dict.fromkeys(f.order for f in opposite))  # fmt: skip
                out.append(
                    Episode(f"{gw}|{sym}", first, last, float(gone), inputs, evidence)
                )
        return keys, out


# --- high-rate churn ------------------------------------------------------------


class Churn(EpisodeDetector):
    spec: ClassVar[Spec] = Spec(
        id="churn",
        version="1",
        rule="A gateway sends an exceptional burst of new, amend, cancel and quote commands, few of which execute, most cancelled soon after entry.",  # fmt: skip
        requires=(TOPIC_ORDER_NEW,),
        phases=(),
        order_types=(),
        formulas=(
            "burst = the gateway's commands (order new, amend, cancel; quote new) within span_ns of the first",  # fmt: skip
            "qualifies = commands >= min_commands and filled orders / new orders <= max_fill_share and orders cancelled within max_lifetime_ns / new orders >= min_short_share",  # fmt: skip
            "value = commands in the burst",
        ),
        parameters=(
            Parameter("span_ns", "ns", "The burst's length", minimum=1),
            Parameter("min_commands", "count", "Commands in the burst", minimum=2),
            Parameter("max_fill_share", "ratio", "Of the burst's new orders, filled at all", minimum=0.0, maximum=1.0),  # fmt: skip
            Parameter("max_lifetime_ns", "ns", "A short-lived order is cancelled within this", minimum=1),  # fmt: skip
            Parameter("min_short_share", "ratio", "Of the burst's new orders, short-lived", minimum=0.0, maximum=1.0),  # fmt: skip
            RATIO,
        ),
        baseline="The same gateway's earlier windows, venue-wide",
        inputs=("commands", "new_orders", "filled_orders", "fill_share", "short_lived_share", "quote_commands"),  # fmt: skip
        alternatives=(
            "High activity alone does not show disruption: receipt timing cannot establish harm to matching (design §4.2)",  # fmt: skip
            "A market maker requoting a fast market sends many quotes",
            "A client restarting or reconciling can resend and cancel orders in a burst",
        ),
    )

    def episodes(self, t: Tape, p: dict[str, Any]) -> tuple[Iterable[str], Iterable[Episode]]:  # fmt: skip
        by_gw: dict[str, list[tuple[int, str]]] = defaultdict(list)
        for when, gw, topic in t.commands:
            by_gw[gw].append((when, topic))
        filled = {f.order for f in t.fills}
        out = []
        for gw, cmds in by_gw.items():
            cmds.sort()
            for run in span_runs(cmds, p["span_ns"], p["min_commands"]):
                lo, hi = run[0][0], run[-1][0]
                new = [
                    e for e in t.entries.values() if e.gateway == gw and lo <= e.t <= hi
                ]
                if not new:
                    continue
                fills = sum(1 for e in new if e.id in filled)
                short = sum(1 for e in new if e.id in t.cancels and t.cancels[e.id][0] - e.t <= p["max_lifetime_ns"])  # fmt: skip
                if fills > p["max_fill_share"] * len(new) or short < p["min_short_share"] * len(new):  # fmt: skip
                    continue
                inputs = {"commands": len(run), "new_orders": len(new), "filled_orders": fills, "fill_share": round(fills / len(new), 4), "short_lived_share": round(short / len(new), 4), "quote_commands": sum(1 for _, x in run if x.startswith("quote."))}  # fmt: skip
                out.append(Episode(gw, lo, hi, float(len(run)), inputs, tuple(e.id for e in new)))  # fmt: skip
        return by_gw, out


# --- repeated paired round trips ---------------------------------------------------


class PairedRoundTrips(EpisodeDetector):
    spec: ClassVar[Spec] = Spec(
        id="paired_round_trips",
        version="1",
        rule="Two gateways repeatedly trade a symbol with each other in alternating directions, in similar quantities, with little net change.",  # fmt: skip
        requires=(TOPIC_TRADE_EXECUTED,),
        phases=(),
        order_types=(),
        formulas=(
            "run = consecutive trades between the pair on the symbol, each in the other direction from the last, within span_ns of the first, each quantity within qty_tolerance of the first",  # fmt: skip
            "qualifies = trades >= min_trades and |net of the first gateway| / gross <= max_net_share",  # fmt: skip
            "value = trades in the run",
        ),
        parameters=(
            Parameter("span_ns", "ns", "The run's length", minimum=1),
            Parameter("min_trades", "count", "Trades in the run", minimum=2),
            Parameter("qty_tolerance", "ratio", "Quantities within this share of the first", minimum=0.0, maximum=1.0),  # fmt: skip
            Parameter("max_net_share", "ratio", "Net over gross quantity", minimum=0.0, maximum=1.0),  # fmt: skip
            RATIO,
        ),
        baseline="The same pair's earlier windows on the symbol",
        inputs=("trades", "gross_qty", "net_qty", "span_ns", "prices"),
        alternatives=(
            "Separate gateways may be independent participants: common ownership is not recorded",  # fmt: skip
            "Activity outside this venue or this window is unknown (design §4.2)",
            "A market maker trades with everyone; alternating fills against it are its business",  # fmt: skip
        ),
    )

    def episodes(self, t: Tape, p: dict[str, Any]) -> tuple[Iterable[str], Iterable[Episode]]:  # fmt: skip
        pairs: dict[str, list[Any]] = defaultdict(list)
        for tr in t.trades:
            if tr.buyer != tr.seller:
                pairs[f"{','.join(sorted((tr.buyer, tr.seller)))}|{tr.symbol}"].append(
                    tr
                )
        out = []
        for key, trades in pairs.items():
            trades.sort(key=lambda x: x.t)
            i = 0
            while i < len(trades):
                run = [trades[i]]
                for nxt in trades[i + 1 :]:
                    if nxt.t - run[0].t > p["span_ns"] or nxt.buyer == run[-1].buyer:
                        break
                    if abs(nxt.qty - run[0].qty) > p["qty_tolerance"] * run[0].qty:
                        break
                    run.append(nxt)
                a = key.split(",")[0]
                gross = sum(x.qty for x in run)
                net = sum(x.qty if x.buyer == a else -x.qty for x in run)
                if (
                    len(run) >= p["min_trades"]
                    and abs(net) <= p["max_net_share"] * gross
                ):
                    inputs = {"trades": len(run), "gross_qty": gross, "net_qty": net, "span_ns": str(run[-1].t - run[0].t), "prices": [x.price for x in run]}  # fmt: skip
                    out.append(Episode(key, run[0].t, run[-1].t, float(len(run)), inputs, tuple(x.id for x in run)))  # fmt: skip
                    i += len(run)
                else:
                    i += 1
        return pairs, out


# --- circular trading rings ---------------------------------------------------------


class CircularRing(EpisodeDetector):
    spec: ClassVar[Spec] = Spec(
        id="circular_ring",
        version="1",
        rule="Three or more gateways trade a symbol around a directed cycle (A sells to B, B to C, ... back to A) in similar quantities within a window, each member's net near zero.",  # fmt: skip
        requires=(TOPIC_TRADE_EXECUTED,),
        phases=(),
        order_types=(),
        formulas=(
            "cycle = trades seller -> buyer, each after the last, within span_ns of the first, of at most max_length legs, each quantity >= min_qty and within qty_tolerance of the first, back to the first seller",  # fmt: skip
            "qualifies = every member's |net| over the cycle / its gross <= max_net_share",
            "value = legs of the cycle; escalated when the same members recur (escalate_after)",  # fmt: skip
        ),
        parameters=(
            Parameter("span_ns", "ns", "The cycle's length", minimum=1),
            Parameter("max_length", "count", "Legs searched, at most (the search's bound)", minimum=3, maximum=6),  # fmt: skip
            Parameter("min_qty", "count", "The least quantity of a leg", minimum=1),
            Parameter("qty_tolerance", "ratio", "Leg quantities within this share of the first", minimum=0.0, maximum=1.0),  # fmt: skip
            Parameter("max_net_share", "ratio", "A member's net over its gross on the cycle", minimum=0.0, maximum=1.0),  # fmt: skip
            RATIO,
        ),
        baseline="The same members' earlier windows on the symbol",
        inputs=("legs", "members", "path", "qty", "span_ns", "max_net_share"),
        alternatives=(
            "In a small venue with a dominant market maker, rings occur by chance: escalation needs the same members to recur",  # fmt: skip
            "The members may be independent: common ownership is not recorded",
            "Activity outside this venue or this window is unknown",
        ),
    )

    def episodes(self, t: Tape, p: dict[str, Any]) -> tuple[Iterable[str], Iterable[Episode]]:  # fmt: skip
        by_sym: dict[str, list[Any]] = defaultdict(list)
        for tr in t.trades:
            if tr.qty >= p["min_qty"] and tr.buyer != tr.seller:
                by_sym[tr.symbol].append(tr)
        found: dict[tuple[str, int], Episode] = {}
        # Each symbol searched is a key of its own ("*"), so a search that
        # finds no ring still counts as compared, never as unmeasured.
        keys: set[str] = {f"*|{e.symbol}" for e in t.entries.values()}
        for sym, trades in by_sym.items():
            trades.sort(key=lambda x: x.t)
            for i, first in enumerate(trades):
                for cycle in self._cycles(trades, i, p):
                    members = sorted({x.seller for x in cycle})
                    key = f"{','.join(members)}|{sym}"
                    keys.add(key)
                    nets = {m: sum(x.qty if x.buyer == m else -x.qty for x in cycle if m in (x.buyer, x.seller)) for m in members}  # fmt: skip
                    gross = {m: sum(x.qty for x in cycle if m in (x.buyer, x.seller)) for m in members}  # fmt: skip
                    worst = max(abs(nets[m]) / gross[m] for m in members)
                    if worst > p["max_net_share"] or (key, first.t) in found:
                        continue
                    inputs = {"legs": len(cycle), "members": members, "path": [first.seller, *(x.buyer for x in cycle)], "qty": [x.qty for x in cycle], "span_ns": str(cycle[-1].t - first.t), "max_net_share": round(worst, 4)}  # fmt: skip
                    found[(key, first.t)] = Episode(key, first.t, cycle[-1].t, float(len(cycle)), inputs, tuple(x.id for x in cycle))  # fmt: skip
        return keys, found.values()

    @staticmethod
    def _cycles(trades: list[Any], i: int, p: dict[str, Any]) -> list[list[Any]]:
        """Directed cycles starting with trade *i* (bounded depth-first)."""
        first = trades[i]
        limit = first.t + p["span_ns"]
        out: list[list[Any]] = []

        def walk(path: list[Any], j: int) -> None:
            last = path[-1]
            for k in range(j, len(trades)):
                nxt = trades[k]
                if nxt.t > limit:
                    return
                if nxt.seller != last.buyer or abs(nxt.qty - first.qty) > p["qty_tolerance"] * first.qty:  # fmt: skip
                    continue
                if nxt.buyer == first.seller and len(path) + 1 >= 3:
                    out.append([*path, nxt])
                elif len(path) + 1 < p["max_length"] and nxt.buyer not in {x.seller for x in path}:  # fmt: skip
                    walk([*path, nxt], k + 1)

        walk([first], i + 1)
        return out


# --- self-trade / SMP clusters ------------------------------------------------------


class SelfTradeSmp(EpisodeDetector):
    spec: ClassVar[Spec] = Spec(
        id="self_trade_smp",
        version="1",
        rule="A gateway's own orders repeatedly meet each other: recorded self-trades, or repeated self-match-prevention outcomes, in one symbol within a short span.",  # fmt: skip
        requires=(PREFIX_ORDER_CANCELLED,),
        phases=(),
        order_types=(),
        formulas=(
            "events = the gateway's trades with itself on both sides, and its orders cancelled with SELF_MATCH_PREVENTED, in the symbol",  # fmt: skip
            "qualifies = events within span_ns of the first >= min_events",
            "value = events in the cluster",
        ),
        parameters=(
            Parameter("span_ns", "ns", "The cluster's length", minimum=1),
            Parameter("min_events", "count", "Self-trades and prevented matches in the cluster", minimum=1),  # fmt: skip
            RATIO,
        ),
        baseline="The same gateway's earlier windows on the symbol",
        inputs=("prevented", "self_trades", "span_ns"),
        alternatives=(
            "A prevented match is not an execution: self-match prevention did its job",
            "One gateway id may carry several independent strategies of one participant",
            "A shared gateway is not proof of beneficial ownership (design §4.2)",
        ),
    )

    def episodes(self, t: Tape, p: dict[str, Any]) -> tuple[Iterable[str], Iterable[Episode]]:  # fmt: skip
        keys = {f"{e.gateway}|{e.symbol}" for e in t.entries.values()}
        events: dict[str, list[tuple[int, tuple[str, str]]]] = defaultdict(list)
        for oid, (when, reason) in t.cancels.items():
            e = t.entries.get(oid)
            if reason == SMP and e is not None:
                events[f"{e.gateway}|{e.symbol}"].append((when, ("prevented", oid)))
        for tr in t.trades:
            if tr.buyer == tr.seller:
                events[f"{tr.buyer}|{tr.symbol}"].append((tr.t, ("self_trade", tr.id)))
        out = []
        for key, evs in events.items():
            evs.sort()
            for run in span_runs(evs, p["span_ns"], p["min_events"]):
                kinds = [k for _, (k, _) in run]
                inputs = {"prevented": kinds.count("prevented"), "self_trades": kinds.count("self_trade"), "span_ns": str(run[-1][0] - run[0][0])}  # fmt: skip
                out.append(Episode(key, run[0][0], run[-1][0], float(len(run)), inputs, tuple(x for _, (_, x) in run)))  # fmt: skip
        return keys, out


DETECTORS: tuple[type[EpisodeDetector], ...] = (Layering, Churn, PairedRoundTrips, CircularRing, SelfTradeSmp)  # fmt: skip
