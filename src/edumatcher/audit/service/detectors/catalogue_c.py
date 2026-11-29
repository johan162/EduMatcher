"""Detectors C (design §4.2, AG30): liquidity withdrawal before stress,
preferential counterparty concentration, repeated adverse-selection
asymmetry, pre-publication positioning, cross-symbol lead/lag.

Built as detectors A and B. Pre-publication reads the simulator's news on
the engine's clock through the measured offset (AG30, AGF70) and the trail's
own index and corporate-action events; without a measured offset the news
cannot be placed, and with nothing else to read the detector is unsupported
(design §11.2 scenario 12). Lead/lag is exploratory: every (gateway, symbol,
related symbol) triple is tested, and a candidate must beat a Bonferroni
bound over all of them.

A candidate merits examination; none establishes knowledge, intent or a
relationship between participants.
"""

from __future__ import annotations

import bisect
import math
from collections import defaultdict
from collections.abc import Iterable
from typing import Any, ClassVar

from edumatcher.audit.service.detectors.catalogue_a import (
    RATIO,
    Episode,
    EpisodeDetector,
    span_runs,
)
from edumatcher.audit.service.detectors.catalogue_b import SIGN, aggressor, by_symbol, symbol_keys  # fmt: skip
from edumatcher.audit.service.detectors.contract import Parameter, ScanContext, Spec
from edumatcher.audit.service.detectors.tape import Tape, tape
from edumatcher.audit.service.simcontext import engine_time, pre_publication
from edumatcher.models.generated.order import PREFIX_ORDER_CANCELLED, TOPIC_ORDER_NEW
from edumatcher.models.generated.trade import TOPIC_TRADE_EXECUTED


def _bps(move: int, price: int) -> float:
    return move / price * 10_000 if price else 0.0


def _last_price(trades: list[Any], times: list[int], at: int) -> int | None:
    """The last trade price at or before *at* (*times*: the trades' times)."""
    i = bisect.bisect_right(times, at) - 1
    return trades[i].price if i >= 0 else None


def binomial_tail(k: int, n: int, p: float) -> float:
    """P(X >= k) for X ~ Binomial(n, p)."""
    if k <= 0:
        return 1.0
    if p <= 0.0:
        return 0.0
    if p >= 1.0:
        return 1.0
    return min(1.0, sum(math.comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k, n + 1)))  # fmt: skip


# --- liquidity withdrawal before stress -------------------------------------------


class LiquidityWithdrawal(EpisodeDetector):
    spec: ClassVar[Spec] = Spec(
        id="liquidity_withdrawal",
        version="1",
        rule="A gateway withdraws displayed quantity, and stress follows: other gateways' aggressive flow moves the price, or a breaker halts the symbol.",  # fmt: skip
        requires=(TOPIC_ORDER_NEW, PREFIX_ORDER_CANCELLED, TOPIC_TRADE_EXECUTED),
        phases=("CONTINUOUS",),
        order_types=(),
        formulas=(
            "withdrawal = the gateway's owner cancels in the symbol within cancel_span_ns, their remaining quantity summed",  # fmt: skip
            "stress = within stress_ns after the last cancel, a breaker halt, or other gateways' aggressive trades into the withdrawn side (sells after bids withdrawn, buys after offers) moving the price >= min_move_bps",  # fmt: skip
            "qualifies = withdrawn quantity >= min_withdrawn_qty and stress",
            "value = withdrawn quantity",
        ),
        parameters=(
            Parameter("cancel_span_ns", "ns", "The withdrawal's span", minimum=1),
            Parameter("min_withdrawn_qty", "count", "Quantity withdrawn", minimum=1),
            Parameter("stress_ns", "ns", "How soon after the withdrawal the stress comes", minimum=1),  # fmt: skip
            Parameter("min_move_bps", "ratio", "The stress's price move, in basis points", minimum=0.0),  # fmt: skip
            RATIO,
        ),
        baseline="The same gateway's earlier windows on the symbol",
        inputs=("cancels", "withdrawn_qty", "stress", "stress_move_bps", "stress_gateways", "delay_ns"),  # fmt: skip
        alternatives=(
            "Ordinary risk control: a participant pulls quotes when it expects volatility",
            "A shared public response: everyone withdraws on the same visible signal (design §4.2)",  # fmt: skip
            "No inference of private knowledge: withdrawal before a move is also what a careful participant does",  # fmt: skip
        ),
    )

    def episodes(self, t: Tape, p: dict[str, Any]) -> tuple[Iterable[str], Iterable[Episode]]:  # fmt: skip
        filled: dict[str, int] = defaultdict(int)
        for f in t.fills:
            filled[f.order] += f.qty
        cancels: dict[tuple[str, str, str], list[tuple[int, Any]]] = defaultdict(list)
        for oid, (when, reason) in t.cancels.items():
            e = t.entries.get(oid)
            if reason is None and e is not None and e.qty - filled[oid] > 0:
                cancels[(e.gateway, e.symbol, e.side)].append((when, e))
        trades = by_symbol(t)
        out = []
        for (gw, sym, withdrawn), mine in cancels.items():
            # Withdrawn bids are hit by sells, withdrawn offers by buys.
            into = "SELL" if withdrawn == "BUY" else "BUY"
            mine.sort(key=lambda x: x[0])
            for run in span_runs(mine, p["cancel_span_ns"], 1):
                qty = sum(e.qty - filled[e.id] for _, e in run)
                if qty < p["min_withdrawn_qty"]:
                    continue
                last = run[-1][0]
                halt = next((h for h in t.halts if h.symbol == sym and h.source != "ADMIN" and last < h.t <= last + p["stress_ns"]), None)  # fmt: skip
                move, by, first_stress = 0.0, set(), None
                for side in (into,):
                    flow = [x for x in trades.get(sym, ()) if last < x.t <= last + p["stress_ns"] and x.aggressor == side and aggressor(x) not in (None, gw)]  # fmt: skip
                    if flow:
                        extreme = max(x.price * SIGN[side] for x in flow) * SIGN[side]
                        m = _bps((extreme - flow[0].price) * SIGN[side], flow[0].price)
                        if m > move:
                            move, by, first_stress = (
                                m,
                                {aggressor(x) for x in flow},
                                flow[0].t,
                            )
                if halt is None and move < p["min_move_bps"]:
                    continue
                when = halt.t if halt is not None else (first_stress or last)
                inputs = {"cancels": len(run), "withdrawn_qty": qty, "stress": "halt" if halt is not None else "aggressive_flow", "stress_move_bps": round(move, 2), "stress_gateways": sorted(g for g in by if g), "delay_ns": str(when - last)}  # fmt: skip
                out.append(Episode(f"{gw}|{sym}", run[0][0], when, float(qty), inputs, tuple(e.id for _, e in run)))  # fmt: skip
        return symbol_keys(t), out


# --- preferential counterparty concentration ------------------------------------------


class CounterpartyConcentration(EpisodeDetector):
    spec: ClassVar[Spec] = Spec(
        id="counterparty_concentration",
        version="1",
        rule="Most of a gateway's trading in a symbol is with one counterparty, far beyond that counterparty's share of the market.",  # fmt: skip
        requires=(TOPIC_TRADE_EXECUTED,),
        phases=(),
        order_types=(),
        formulas=(
            "run = trades between gateways A and B in the symbol, within span_ns of the first",  # fmt: skip
            "share = the pair's quantity / all of A's quantity in the run's span, for whichever of the two concentrates more (A)",  # fmt: skip
            "partner_share = B's quantity in the symbol over the scope, without its trades with A, / all quantity without A's (the activity-conditioned baseline)",  # fmt: skip
            "lift = share / partner_share (about 1 when A's trades meet B as often as B's market share predicts)",  # fmt: skip
            "qualifies = run trades >= min_trades against >= min_orders distinct orders of B (one resting order is one execution, not a relationship) and share >= min_share and lift >= min_lift",  # fmt: skip
            "value = share",
        ),
        parameters=(
            Parameter("span_ns", "ns", "The run's length", minimum=1),
            Parameter("min_trades", "count", "Trades between the two in the run", minimum=2),  # fmt: skip
            Parameter("min_orders", "count", "Distinct orders of the counterparty in the run", minimum=1),  # fmt: skip
            Parameter("min_share", "ratio", "A's share with B", minimum=0.0, maximum=1.0),  # fmt: skip
            Parameter("min_lift", "ratio", "A's share with B over B's own market share (a dominant market maker is everyone's counterparty)", minimum=1.0),  # fmt: skip
            RATIO,
        ),
        baseline="The same pair's earlier windows on the symbol",
        inputs=("concentrating", "pair_trades", "partner_orders", "pair_qty", "gateway_qty", "share", "partner_market_share", "lift", "prices"),  # fmt: skip
        alternatives=(
            "A small venue or a dominant market maker naturally concentrates counterparties (design §4.2)",  # fmt: skip
            "Two participants trading the same strategy at the same times meet each other more often",  # fmt: skip
            "Concentration is not collusion: common ownership and intent are not recorded",
        ),
    )

    def episodes(self, t: Tape, p: dict[str, Any]) -> tuple[Iterable[str], Iterable[Episode]]:  # fmt: skip
        out = []
        keys: set[str] = set()
        for sym, trades in by_symbol(t).items():
            total_by: dict[str, int] = defaultdict(int)
            pair_qty: dict[frozenset[str], int] = defaultdict(int)
            for x in trades:
                total_by[x.buyer] += x.qty
                total_by[x.seller] += x.qty
                pair_qty[frozenset((x.buyer, x.seller))] += x.qty
            venue = sum(x.qty for x in trades) * 2
            by_pair: dict[tuple[str, str], list[Any]] = defaultdict(list)
            for x in trades:
                if x.buyer != x.seller:
                    g1, g2 = sorted((x.buyer, x.seller))
                    by_pair[(g1, g2)].append(x)
            for (g1, g2), mine in by_pair.items():
                key = f"{g1},{g2}|{sym}"
                keys.add(key)
                for run in span_runs([(x.t, x) for x in mine], p["span_ns"], p["min_trades"]):  # fmt: skip
                    run_trades = [x for _, x in run]
                    lo, hi = run_trades[0].t, run_trades[-1].t
                    with_pair = sum(x.qty for x in run_trades)
                    best = None
                    for a, b in ((g1, g2), (g2, g1)):
                        own = sum(x.qty for x in trades if lo <= x.t <= hi and a in (x.buyer, x.seller))  # fmt: skip
                        share = with_pair / own if own else 0.0
                        if best is None or share > best[2]:
                            best = (a, b, share, own)
                    assert best is not None
                    a, b, share, own = best
                    partner_orders = {x.sell_order if x.seller == b else x.buy_order for x in run_trades}  # fmt: skip
                    rest = venue - 2 * total_by[a]
                    partner = (total_by[b] - pair_qty[frozenset((a, b))]) / rest if rest > 0 else 0.0  # fmt: skip
                    lift = share / partner if partner > 0 else float("inf")
                    if len(partner_orders) < p["min_orders"] or share < p["min_share"] or lift < p["min_lift"]:  # fmt: skip
                        continue
                    inputs = {"concentrating": a, "pair_trades": len(run_trades), "partner_orders": len(partner_orders), "pair_qty": with_pair, "gateway_qty": own, "share": round(share, 4), "partner_market_share": round(partner, 4), "lift": None if lift == float("inf") else round(lift, 2), "prices": [x.price for x in run_trades]}  # fmt: skip
                    out.append(Episode(key, lo, hi, round(share, 4), inputs, tuple(x.id for x in run_trades)))  # fmt: skip
        return keys, out


# --- repeated adverse-selection asymmetry ----------------------------------------------


class AdverseSelection(EpisodeDetector):
    spec: ClassVar[Spec] = Spec(
        id="adverse_selection",
        version="1",
        rule="A gateway's passive fills are repeatedly followed by the price moving against it, far more often than for the symbol's other passive fills.",  # fmt: skip
        requires=(TOPIC_TRADE_EXECUTED,),
        phases=("CONTINUOUS",),
        order_types=(),
        formulas=(
            "markout of a passive fill = (last trade price at horizon_ns after it - fill price) x the maker's side, in basis points",  # fmt: skip
            "adverse = markout <= -min_markout_bps",
            "asymmetry = the gateway's adverse share of its passive fills in the symbol over the scope; cohort = every other gateway's passive fills there",  # fmt: skip
            "qualifies = its adverse fills over the scope >= min_events and its adverse share >= min_adverse_share and >= cohort_ratio x the cohort's (repeated, not one sweep's victims)",  # fmt: skip
            "episodes = its adverse fills in clusters within span_ns of the first",
            "value = adverse fills",
        ),
        parameters=(
            Parameter("horizon_ns", "ns", "The markout's horizon", minimum=1),
            Parameter("min_markout_bps", "ratio", "How far against the maker, in basis points", minimum=0.0),  # fmt: skip
            Parameter("span_ns", "ns", "The run's length", minimum=1),
            Parameter("min_events", "count", "Adverse fills in the run", minimum=1),
            Parameter("min_adverse_share", "ratio", "Of the run's passive fills, adverse", minimum=0.0, maximum=1.0),  # fmt: skip
            Parameter("cohort_ratio", "ratio", "Against the cohort's adverse share", minimum=1.0),  # fmt: skip
            RATIO,
        ),
        baseline="The same gateway's earlier windows on the symbol, and the symbol's other passive fills as the comparator cohort",  # fmt: skip
        inputs=("passive_fills", "adverse_fills", "adverse_share", "cohort_adverse_share", "median_markout_bps"),  # fmt: skip
        alternatives=(
            "This is an outcome, not proof of front-running, leakage or unfair access (design §4.2)",  # fmt: skip
            "A slow or stale quoting strategy is picked off by anyone faster: the cause may be its own latency",  # fmt: skip
            "Markouts after news or a halt are moved by the event, not by the counterparty",
        ),
    )

    def episodes(self, t: Tape, p: dict[str, Any]) -> tuple[Iterable[str], Iterable[Episode]]:  # fmt: skip
        out = []
        for sym, trades in by_symbol(t).items():
            times = [x.t for x in trades]
            fills: list[tuple[str, int, float]] = []  # (maker, time, markout bps)
            for x in trades:
                if x.aggressor not in SIGN:
                    continue
                maker, side = (
                    (x.seller, "SELL") if x.aggressor == "BUY" else (x.buyer, "BUY")
                )
                later = _last_price(trades, times, x.t + p["horizon_ns"])
                if later is None:
                    continue
                fills.append(
                    (maker, x.t, _bps((later - x.price) * SIGN[side], x.price))
                )
            for gw in sorted({f[0] for f in fills}):
                mine = [(when, m) for g, when, m in fills if g == gw]
                cohort = [m for g, _, m in fills if g != gw]
                cohort_share = sum(1 for m in cohort if m <= -p["min_markout_bps"]) / len(cohort) if cohort else 0.0  # fmt: skip
                bad = [(when, m) for when, m in mine if m <= -p["min_markout_bps"]]
                share = len(bad) / len(mine)
                if len(bad) < p["min_events"] or share < p["min_adverse_share"] or share < p["cohort_ratio"] * cohort_share:  # fmt: skip
                    continue
                marks = sorted(m for _, m in bad)
                for run in span_runs(bad, p["span_ns"], 1):
                    lo, hi = run[0][0], run[-1][0]
                    inputs = {"passive_fills": len(mine), "adverse_fills": len(bad), "adverse_share": round(share, 4), "cohort_adverse_share": round(cohort_share, 4), "median_markout_bps": round(marks[len(marks) // 2], 2)}  # fmt: skip
                    ids = tuple(x.id for x in trades if lo <= x.t <= hi and gw in (x.buyer, x.seller))  # fmt: skip
                    out.append(
                        Episode(f"{gw}|{sym}", lo, hi, float(len(run)), inputs, ids)
                    )
        return symbol_keys(t), out


# --- pre-publication positioning ----------------------------------------------------


class PrePublication(EpisodeDetector):
    spec: ClassVar[Spec] = Spec(
        id="pre_publication",
        version="1",
        rule="A gateway's signed flow in a symbol, in the window before a later news event (in its direction) or an index or corporate-action event, is large and one-sided.",  # fmt: skip
        requires=(TOPIC_TRADE_EXECUTED,),
        phases=(),
        order_types=(),
        formulas=(
            "events = the simulator's news on the engine's clock (its time minus the measured offset), and the trail's index and corporate-action events",  # fmt: skip
            "net = the gateway's bought minus sold quantity in the symbol in [published - lookback_ns, published); for news, times the headline's sign",  # fmt: skip
            "qualifies = net >= min_net_qty (news) or |net| >= min_net_qty (index and corporate actions, which have no direction) and |net| / gross >= min_share",  # fmt: skip
            "value = |net|",
        ),
        parameters=(
            Parameter("lookback_ns", "ns", "The window before publication", minimum=1),
            Parameter("min_net_qty", "count", "The gateway's net quantity", minimum=1),
            Parameter("min_share", "ratio", "Net over gross: one-sided", minimum=0.0, maximum=1.0),  # fmt: skip
            RATIO,
        ),
        baseline="The same gateway's earlier windows on the symbol (no-event windows)",
        inputs=("source", "event", "published_ns", "offset_ns", "offset_uncertainty_ns", "net_qty", "gross_qty"),  # fmt: skip
        alternatives=(
            "In the simulator nobody can know an event before it is published: a hit points to a timing defect, a leak or chance (design §4.2)",  # fmt: skip
            "Check the clock alignment first: news is placed through a measured offset with an uncertainty",  # fmt: skip
            "Flow before an event is also what a participant trading on public information does",  # fmt: skip
        ),
    )

    def unsupported(self, ctx: ScanContext, params: dict[str, Any]) -> tuple[str, str] | None:  # fmt: skip
        if tape(ctx).corporate:
            return None
        pin = ctx.descriptor.sim_context
        if pin is None:
            return ("NOT_ATTACHED", "no simulator news is attached, and the trail holds no index or corporate-action event")  # fmt: skip
        state = pre_publication(pin, params["lookback_ns"])
        if not state["available"]:
            return (str(state["reason"]), f"the simulator's news cannot be placed on the engine's clock: {pin.offset.detail}")  # fmt: skip
        return None

    def keys(self, ctx: ScanContext, params: dict[str, Any]) -> list[str]:
        self._ctx = ctx
        return super().keys(ctx, params)

    def _events(self, t: Tape) -> list[tuple[int, str, str, str, int]]:
        """(engine time, source, event, symbol, sign) of every event."""
        out = [(when, "trail", kind, sym, 0) for when, kind, sym in t.corporate]
        pin = self._ctx.descriptor.sim_context
        if pin is not None and pin.offset.measured:
            for n in self._ctx.view.context("news", None, None, None):
                when = engine_time(pin, int(n["ts_ns"]))
                if when is None or n.get("status") == "RUMOUR":
                    continue
                sign = 1 if float(n.get("sentiment", 0)) > 0 else -1 if float(n.get("sentiment", 0)) < 0 else 0  # fmt: skip
                for sym in n.get("targets") or ():
                    out.append((when, "simulator_news", str(n["id"]), str(sym), sign))
        return out

    def episodes(self, t: Tape, p: dict[str, Any]) -> tuple[Iterable[str], Iterable[Episode]]:  # fmt: skip
        pin = self._ctx.descriptor.sim_context
        offset = (pin.offset.offset_ns, pin.offset.uncertainty_ns) if pin is not None and pin.offset.measured else (None, None)  # fmt: skip
        trades = by_symbol(t)
        out = []
        for when, source, event, sym, sign in self._events(t):
            lo = when - p["lookback_ns"]
            window = [x for x in trades.get(sym, ()) if lo <= x.t < when]
            by_gw: dict[str, list[int]] = defaultdict(lambda: [0, 0])
            for x in window:
                by_gw[x.buyer][0] += x.qty
                by_gw[x.buyer][1] += x.qty
                by_gw[x.seller][0] -= x.qty
                by_gw[x.seller][1] += x.qty
            for gw, (net, gross) in by_gw.items():
                directed = net * sign if sign else abs(net)
                if directed < p["min_net_qty"] or abs(net) < p["min_share"] * gross:
                    continue
                mine = [x for x in window if gw in (x.buyer, x.seller)]
                inputs = {"source": source, "event": event, "published_ns": str(when), "offset_ns": None if offset[0] is None else str(offset[0]), "offset_uncertainty_ns": None if offset[1] is None else str(offset[1]), "net_qty": net, "gross_qty": gross}  # fmt: skip
                out.append(Episode(f"{gw}|{sym}", mine[0].t, when, float(abs(net)), inputs, tuple(x.id for x in mine) + (event,)))  # fmt: skip
        return symbol_keys(t), out


# --- cross-symbol lead/lag -----------------------------------------------------------


class LeadLag(EpisodeDetector):
    spec: ClassVar[Spec] = Spec(
        id="lead_lag",
        version="1",
        rule="Exploratory: a gateway's trades in one symbol are repeatedly followed, within a lag, by a move of another symbol in the same direction, more often than chance allows across every pair tested.",  # fmt: skip
        requires=(TOPIC_TRADE_EXECUTED,),
        phases=("CONTINUOUS",),
        order_types=(),
        formulas=(
            "occurrences = the gateway's aggressive trades in X (a buy: up, a sell: down), at least lag_ns apart",  # fmt: skip
            "hit = Y's last trade price moves >= min_move_bps in the occurrence's direction within lag_ns",  # fmt: skip
            "base rate = the share of all lag_ns steps over the scope in which Y moves that far up (or down)",  # fmt: skip
            "p = P(Binomial(occurrences, base rate) >= hits); tested = the (gateway, X, Y) with >= min_hits occurrences, at most max_tested of them, those with the most occurrences first (the search's bound; the rest are counted as untested)",  # fmt: skip
            "qualifies = hits >= min_hits and p <= alpha / tested (Bonferroni)",
            "episodes = the qualifying triple's hits, in clusters within span_ns of the first",  # fmt: skip
            "value = hits",
        ),
        parameters=(
            Parameter("lag_ns", "ns", "The lag after each occurrence", minimum=1),
            Parameter("span_ns", "ns", "Hits this close are one episode", minimum=1),
            Parameter(
                "min_move_bps", "ratio", "Y's move, in basis points", minimum=0.0
            ),
            Parameter(
                "min_hits", "count", "Occurrences followed by the move", minimum=1
            ),
            Parameter("max_tested", "count", "Triples tested, at most (the search's bound)", minimum=1),  # fmt: skip
            Parameter("alpha", "ratio", "The family-wise error rate the Bonferroni bound keeps", minimum=0.0, maximum=1.0),  # fmt: skip
            RATIO,
        ),
        baseline="Y's own moves over the scope (the base rate); the same triple's earlier windows",  # fmt: skip
        inputs=(
            "related_symbol",
            "occurrences",
            "hits",
            "cluster_hits",
            "base_rate",
            "p_value",
            "tested",
        ),
        alternatives=(
            "Exploratory: a relationship between the symbols is not established, and many pairs were searched (design §4.2)",  # fmt: skip
            "Both symbols may follow a common driver (an index, a sector, the same news)",
            "A gateway trading many symbols in sequence leads none of them",
        ),
    )

    def episodes(self, t: Tape, p: dict[str, Any]) -> tuple[Iterable[str], Iterable[Episode]]:  # fmt: skip
        by_sym = by_symbol(t)
        if not by_sym:
            return [], []
        start = min(x[0].t for x in by_sym.values())
        end = max(x[-1].t for x in by_sym.values())
        lag = p["lag_ns"]
        series = {s: ([x.t for x in ts], ts) for s, ts in by_sym.items()}

        def moved(sym: str, at: int, sign: int) -> bool:
            times, ts = series[sym]
            before = _last_price(ts, times, at)
            after = _last_price(ts, times, at + lag)
            return before is not None and after is not None and _bps((after - before) * sign, before) >= p["min_move_bps"]  # fmt: skip

        steps = range(start, end, lag)
        base = {(s, sign): sum(moved(s, at, sign) for at in steps) / max(1, len(steps)) for s in by_sym for sign in (1, -1)}  # fmt: skip
        occurrences: dict[tuple[str, str], list[tuple[int, int]]] = defaultdict(list)
        for sym, ts in by_sym.items():
            for x in ts:
                if x.aggressor not in SIGN:
                    continue
                for gw, sign in ((aggressor(x) or "", SIGN[x.aggressor]),):
                    seen = occurrences[(gw, sym)]
                    if not seen or x.t - seen[-1][0] >= lag:
                        seen.append((x.t, sign))
        candidates = []
        triples = sorted(((gw, sym, other) for (gw, sym), occ in occurrences.items() if len(occ) >= p["min_hits"] for other in by_sym if other != sym), key=lambda k: (-len(occurrences[k[:2]]), k))  # fmt: skip
        untested = max(0, len(triples) - p["max_tested"])
        for gw, sym, other in triples[: p["max_tested"]]:
            occ = occurrences[(gw, sym)]
            hits = [(when, sign) for when, sign in occ if moved(other, when, sign)]
            rate = sum(base[(other, sign)] for _, sign in occ) / len(occ)
            candidates.append((gw, sym, other, occ, hits, rate))
        tested = len(candidates)
        out = []
        for gw, sym, other, occ, hits, rate in candidates:
            if len(hits) < p["min_hits"]:
                continue
            pv = binomial_tail(len(hits), len(occ), rate)
            if pv > p["alpha"] / tested:
                continue
            inputs = {"related_symbol": other, "occurrences": len(occ), "hits": len(hits), "base_rate": round(rate, 4), "p_value": pv, "tested": tested, "untested": untested}  # fmt: skip
            # Significance is the triple's, over the scope; each cluster of
            # hits is an episode of its own, where it happened.
            for cluster in span_runs(hits, p["span_ns"], 1):
                at = {when for when, _ in cluster}
                ids = tuple(x.id for x in by_sym[sym] if x.t in at and gw in (x.buyer, x.seller))  # fmt: skip
                out.append(Episode(f"{gw}|{sym}>{other}", cluster[0][0], cluster[-1][0] + lag, float(len(hits)), {**inputs, "cluster_hits": len(cluster)}, ids))  # fmt: skip
        return {f"{gw}|{sym}>{other}" for gw, sym, other, *_ in candidates}, out


DETECTORS: tuple[type[EpisodeDetector], ...] = (LiquidityWithdrawal, CounterpartyConcentration, AdverseSelection, PrePublication, LeadLag)  # fmt: skip
