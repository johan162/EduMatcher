"""Detectors B (design §4.2, AG29): price run and reversal, momentum
ignition, stop-trigger hunting, iceberg pinging, breaker gaming, auction
indicative steering, open/close window influence.

Built as detectors A (:mod:`.catalogue_a`): episodes found once over the
scope, each given to the window it starts in. The stop and iceberg detectors
read only the engine's recorded links (``order.triggered``, an iceberg's
``engine.trace`` refill): nothing is inferred from prices or quantities, and
those inputs are marked privileged (operator-only). The call-phase detectors
read the session's recorded phases and indicative prices.

A candidate merits examination; it establishes neither intent nor knowledge.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from typing import Any, ClassVar

from edumatcher.audit.service.detectors.catalogue_a import (
    RATIO,
    Episode,
    EpisodeDetector,
    span_runs,
)
from edumatcher.audit.service.detectors.contract import Parameter, ScanContext, Spec
from edumatcher.audit.service.detectors.tape import Tape, tape
from edumatcher.models.generated.auction import PREFIX_AUCTION_INDICATIVE
from edumatcher.models.generated.order import (
    PREFIX_ENGINE_TRACE,
    PREFIX_ORDER_TRIGGERED,
    TOPIC_ORDER_NEW,
)
from edumatcher.models.generated.session import TOPIC_SESSION_STATE
from edumatcher.models.generated.trade import TOPIC_TRADE_EXECUTED

_SIGN = {"BUY": 1, "SELL": -1}
_STOPS = ("STOP", "STOP_LIMIT", "TRAILING_STOP")


def _aggressor(tr: Any) -> str | None:
    """The gateway whose order took liquidity in *tr* (None in an auction)."""
    return tr.buyer if tr.aggressor == "BUY" else tr.seller if tr.aggressor == "SELL" else None  # fmt: skip


def _by_symbol(t: Tape) -> dict[str, list[Any]]:
    out: dict[str, list[Any]] = defaultdict(list)
    for tr in t.trades:
        out[tr.symbol].append(tr)
    for trades in out.values():
        trades.sort(key=lambda x: x.t)
    return out


def _symbol_keys(t: Tape) -> set[str]:
    return {f"{e.gateway}|{e.symbol}" for e in t.entries.values()}


# --- price run and reversal -----------------------------------------------------


class PriceRunReversal(EpisodeDetector):
    spec: ClassVar[Spec] = Spec(
        id="price_run_reversal",
        version="1",
        rule="A gateway's concentrated aggressive flow moves a symbol's price in one direction, and the price comes back within a declared horizon.",  # fmt: skip
        requires=(TOPIC_TRADE_EXECUTED,),
        phases=("CONTINUOUS",),
        order_types=(),
        formulas=(
            "run = the gateway's aggressive trades on one side, within span_ns of the first",  # fmt: skip
            "share = its quantity / all aggressive quantity on that side during the run",
            "move = (extreme price of the run - first price) x side, in basis points of the first price (a tick means different things across symbols); reversal = how far the price comes back from the extreme within reversal_ns after the run, in ticks",  # fmt: skip
            "qualifies = its distinct orders >= min_orders (flow, not one order's sweep) and its quantity >= min_run_qty and share >= min_share and move >= min_move_bps and reversal >= min_reversal_share x move",  # fmt: skip
            "value = move",
        ),
        parameters=(
            Parameter("span_ns", "ns", "The run's length", minimum=1),
            Parameter("min_orders", "count", "The gateway's distinct aggressive orders in the run", minimum=1),  # fmt: skip
            Parameter("min_run_qty", "count", "The run's aggressive quantity: a thin book moves on little", minimum=1),  # fmt: skip
            Parameter("min_share", "ratio", "The gateway's share of the run's aggressive quantity", minimum=0.0, maximum=1.0),  # fmt: skip
            Parameter("min_move_bps", "ratio", "The move, in basis points of the run's first price", minimum=0.0),  # fmt: skip
            Parameter("reversal_ns", "ns", "How long after the run the reversal is looked for", minimum=1),  # fmt: skip
            Parameter("min_reversal_share", "ratio", "Of the move, given back", minimum=0.0, maximum=1.0),  # fmt: skip
            RATIO,
        ),
        baseline="The same gateway's earlier windows on the symbol",
        inputs=("aggressive_orders", "aggressive_qty", "aggressive_share", "move_ticks", "move_bps", "reversal_ticks", "run_ns"),  # fmt: skip
        alternatives=(
            "A thin book moves on ordinary size: depth, not intent, may explain the move",
            "Genuine information produces the same shape; check news and context",
            "Timing alone does not establish that the flow caused the move (design §4.2)",
        ),
    )

    def episodes(self, t: Tape, p: dict[str, Any]) -> tuple[Iterable[str], Iterable[Episode]]:  # fmt: skip
        out = []
        for sym, trades in _by_symbol(t).items():
            for side in ("BUY", "SELL"):
                agg = [x for x in trades if x.aggressor == side]
                by_gw: dict[str, list[Any]] = defaultdict(list)
                for x in agg:
                    by_gw[_aggressor(x) or ""].append(x)
                for gw, mine in by_gw.items():
                    for run in span_runs([(x.t, x) for x in mine], p["span_ns"], 2):
                        run_trades = [x for _, x in run]
                        lo, hi = run_trades[0].t, run_trades[-1].t
                        everyone = [x for x in agg if lo <= x.t <= hi]
                        share = sum(x.qty for x in run_trades) / sum(
                            x.qty for x in everyone
                        )
                        sign = _SIGN[side]
                        first = run_trades[0].price
                        extreme = max(x.price * sign for x in run_trades) * sign
                        move = (extreme - first) * sign
                        after = [
                            x.price for x in trades if hi < x.t <= hi + p["reversal_ns"]
                        ]
                        back = max(((extreme - a) * sign for a in after), default=0)
                        bps = move / first * 10_000 if first else 0.0
                        orders = {
                            x.buy_order if side == "BUY" else x.sell_order
                            for x in run_trades
                        }
                        if len(orders) < p["min_orders"] or sum(x.qty for x in run_trades) < p["min_run_qty"] or share < p["min_share"] or bps < p["min_move_bps"] or back < p["min_reversal_share"] * move:  # fmt: skip
                            continue
                        inputs = {"aggressive_orders": len(orders), "aggressive_qty": sum(x.qty for x in run_trades), "aggressive_share": round(share, 4), "move_ticks": move, "move_bps": round(bps, 2), "reversal_ticks": back, "run_ns": str(hi - lo)}  # fmt: skip
                        out.append(Episode(f"{gw}|{sym}", lo, hi, round(bps, 2), inputs, tuple(x.id for x in run_trades)))  # fmt: skip
        return _symbol_keys(t), out


# --- momentum ignition ----------------------------------------------------------


class MomentumIgnition(EpisodeDetector):
    spec: ClassVar[Spec] = Spec(
        id="momentum_ignition",
        version="1",
        rule="A gateway rests orders on one side beyond the touch, sweeps levels with aggressive orders on the other side, its resting orders then fill at the moved prices, and the price reverses.",  # fmt: skip
        requires=(TOPIC_ORDER_NEW, TOPIC_TRADE_EXECUTED),
        phases=("CONTINUOUS",),
        order_types=(),
        formulas=(
            "sweep = the gateway's aggressive trades on one side within span_ns, at >= min_levels distinct prices, of quantity >= min_sweep_qty",  # fmt: skip
            "positioned = its orders on the other side entered before the sweep, priced at or beyond the sweep's extreme",  # fmt: skip
            "qualifies = positioned orders fill passively within react_ns after the sweep and the price then reverses by >= min_reversal_ticks within reversal_ns",  # fmt: skip
            "value = the positioned orders' filled quantity",
        ),
        parameters=(
            Parameter("span_ns", "ns", "The sweep's length", minimum=1),
            Parameter(
                "min_levels", "count", "Distinct prices the sweep takes", minimum=2
            ),
            Parameter("min_sweep_qty", "count", "The sweep's quantity", minimum=1),
            Parameter("react_ns", "ns", "How soon after the sweep the positioned orders fill", minimum=1),  # fmt: skip
            Parameter("reversal_ns", "ns", "How long after the fills the reversal is looked for", minimum=1),  # fmt: skip
            Parameter(
                "min_reversal_ticks", "count", "The reversal, in ticks", minimum=1
            ),
            RATIO,
        ),
        baseline="The same gateway's earlier windows on the symbol",
        inputs=("sweep_levels", "sweep_qty", "positioned_qty", "positioned_filled_qty", "reversal_ticks"),  # fmt: skip
        alternatives=(
            "Ordinary execution: a sweep followed by resting orders filling is also how a large order is worked",  # fmt: skip
            "Others' reactive flow, not the gateway, may have moved the price into its orders",  # fmt: skip
            "The recorded causal order shows sequence, not intent (design §4.2)",
        ),
    )

    def episodes(self, t: Tape, p: dict[str, Any]) -> tuple[Iterable[str], Iterable[Episode]]:  # fmt: skip
        out = []
        trades_by_sym = _by_symbol(t)
        for sym, trades in trades_by_sym.items():
            for side, other in (("BUY", "SELL"), ("SELL", "BUY")):
                by_gw: dict[str, list[Any]] = defaultdict(list)
                for x in trades:
                    if x.aggressor == side and _aggressor(x):
                        by_gw[_aggressor(x) or ""].append(x)
                sign = _SIGN[side]
                for gw, mine in by_gw.items():
                    for run in span_runs([(x.t, x) for x in mine], p["span_ns"], 2):
                        sweep = [x for _, x in run]
                        if len({x.price for x in sweep}) < p["min_levels"] or sum(x.qty for x in sweep) < p["min_sweep_qty"]:  # fmt: skip
                            continue
                        lo, hi = sweep[0].t, sweep[-1].t
                        top = max(x.price * sign for x in sweep) * sign
                        positioned = {e.id: e for e in t.entries.values() if e.gateway == gw and e.symbol == sym and e.side == other and e.t < lo and e.price is not None and (e.price - top) * sign >= 0}  # fmt: skip
                        leg = "sell_order" if side == "BUY" else "buy_order"
                        back = [x for x in trades if hi <= x.t <= hi + p["react_ns"] and getattr(x, leg) in positioned and x.aggressor == side]  # fmt: skip
                        if not back:
                            continue
                        peak = max(x.price * sign for x in back) * sign
                        later = [x.price for x in trades if back[-1].t < x.t <= back[-1].t + p["reversal_ns"]]  # fmt: skip
                        reversal = max(((peak - a) * sign for a in later), default=0)
                        if reversal < p["min_reversal_ticks"]:
                            continue
                        inputs = {"sweep_levels": len({x.price for x in sweep}), "sweep_qty": sum(x.qty for x in sweep), "positioned_qty": sum(e.qty for e in positioned.values()), "positioned_filled_qty": sum(x.qty for x in back), "reversal_ticks": reversal}  # fmt: skip
                        evidence = tuple(x.id for x in sweep) + tuple(positioned) + tuple(x.id for x in back)  # fmt: skip
                        out.append(Episode(f"{gw}|{sym}", lo, back[-1].t, float(inputs["positioned_filled_qty"]), inputs, evidence))  # fmt: skip
        return _symbol_keys(t), out


# --- stop-trigger hunting ---------------------------------------------------------


class StopHunting(EpisodeDetector):
    spec: ClassVar[Spec] = Spec(
        id="stop_hunting",
        version="1",
        rule="A gateway's aggressive trades trigger resting stops (the engine's recorded trigger links), and the triggered stops' orders fill against that same gateway's resting orders.",  # fmt: skip
        requires=(TOPIC_ORDER_NEW, TOPIC_TRADE_EXECUTED, PREFIX_ORDER_TRIGGERED),
        phases=(),
        order_types=_STOPS,
        formulas=(
            "hunter of a trigger = the aggressor of the trade the engine names as its trigger (order.triggered trigger_trade_id)",  # fmt: skip
            "cascade = trades of the triggered stop orders whose other side is the hunter",
            "qualifies = within span_ns, triggers by the hunter >= min_stops and cascade quantity >= min_cascade_qty",  # fmt: skip
            "value = cascade quantity",
        ),
        parameters=(
            Parameter(
                "span_ns", "ns", "Triggers this close are one episode", minimum=1
            ),
            Parameter("min_stops", "count", "Stops the gateway's trades triggered", minimum=1),  # fmt: skip
            Parameter("min_cascade_qty", "count", "Quantity the triggered stops traded with the gateway", minimum=1),  # fmt: skip
            RATIO,
        ),
        baseline="The same gateway's earlier windows on the symbol",
        inputs=("triggered_stops", "stop_owners", "trigger_trades", "cascade_qty"),
        alternatives=(
            "Stop prices are not public: a gateway can only guess where stops cluster, so do not assume knowledge (design §4.2)",  # fmt: skip
            "Benign aggressive flow also triggers stops, and a resting order catching the cascade may predate any plan",  # fmt: skip
        ),
        privileged=("triggered_stops", "stop_owners"),
    )

    def missing(self, ctx: ScanContext, absent: list[str]) -> list[str]:
        """No trigger records is only a gap in the trail when a stop order
        traded without one; a session without triggered stops has none."""
        if PREFIX_ORDER_TRIGGERED not in absent:
            return absent
        t = tape(ctx)
        stops = {e.id for e in t.entries.values() if e.type in _STOPS}
        traded = {x.buy_order for x in t.trades} | {x.sell_order for x in t.trades}
        if stops & traded:
            return absent
        return [x for x in absent if x != PREFIX_ORDER_TRIGGERED]

    def episodes(self, t: Tape, p: dict[str, Any]) -> tuple[Iterable[str], Iterable[Episode]]:  # fmt: skip
        trades = {x.id: x for x in t.trades}
        by_hunter: dict[str, list[tuple[int, Any]]] = defaultdict(list)
        for trig in t.triggers:
            tr = trades.get(trig.trade)
            hunter = _aggressor(tr) if tr else None
            if hunter:
                by_hunter[f"{hunter}|{trig.symbol}"].append((trig.t, trig))
        out = []
        for key, triggers in by_hunter.items():
            hunter = key.partition("|")[0]
            triggers.sort(key=lambda x: x[0])
            for run in span_runs(triggers, p["span_ns"], p["min_stops"]):
                stops = {trig.order for _, trig in run}
                cascade = [x for x in t.trades if (x.sell_order in stops and x.buyer == hunter) or (x.buy_order in stops and x.seller == hunter)]  # fmt: skip
                qty = sum(x.qty for x in cascade)
                if qty < p["min_cascade_qty"]:
                    continue
                owners = sorted({t.entries[s].gateway for s in stops if s in t.entries})
                inputs = {"triggered_stops": sorted(stops), "stop_owners": owners, "trigger_trades": sorted({trig.trade for _, trig in run}), "cascade_qty": qty}  # fmt: skip
                end = max(x.t for x in cascade)
                out.append(Episode(key, run[0][0], end, float(qty), inputs, tuple(sorted(stops)) + tuple(x.id for x in cascade)))  # fmt: skip
        return _symbol_keys(t), out


# --- iceberg pinging ------------------------------------------------------------------


class IcebergPinging(EpisodeDetector):
    spec: ClassVar[Spec] = Spec(
        id="iceberg_pinging",
        version="1",
        rule="A gateway sends repeated small IOC orders at one price while an iceberg there refills (the engine's recorded refills), then a much larger order on the same side.",  # fmt: skip
        requires=(TOPIC_ORDER_NEW, PREFIX_ENGINE_TRACE),
        phases=(),
        order_types=("IOC",),
        formulas=(
            "probes = the gateway's IOC orders at one price and side within span_ns, each of quantity <= max_probe_qty",  # fmt: skip
            "refills = the engine's ICEBERG_REFILL traces in the symbol between the first probe and one second after the last",  # fmt: skip
            "qualifies = probes >= min_probes and refills >= 1 and, within follow_ns after the last probe, an order of the gateway on the same side of quantity >= follow_ratio x the largest probe",  # fmt: skip
            "value = probes",
        ),
        parameters=(
            Parameter("span_ns", "ns", "The probes' span", minimum=1),
            Parameter("min_probes", "count", "IOC probes at the price", minimum=2),
            Parameter("max_probe_qty", "count", "The largest quantity a probe may have", minimum=1),  # fmt: skip
            Parameter("follow_ns", "ns", "How soon after the probes the larger order comes", minimum=1),  # fmt: skip
            Parameter("follow_ratio", "ratio", "The larger order against the largest probe", minimum=1.0),  # fmt: skip
            RATIO,
        ),
        baseline="The same gateway's earlier windows on the symbol",
        inputs=("probes", "probe_qty", "price", "refills", "follow_qty"),
        alternatives=(
            "Small IOC orders are also an ordinary way to execute without showing size",
            "Refills are privileged data the prober cannot see; repeated fills at one price are visible to it, the reason it refills is not (design §4.2)",  # fmt: skip
        ),
        privileged=("refills",),
    )

    def episodes(self, t: Tape, p: dict[str, Any]) -> tuple[Iterable[str], Iterable[Episode]]:  # fmt: skip
        probes: dict[tuple[str, str, str, int], list[Any]] = defaultdict(list)
        for e in t.entries.values():
            if e.type == "IOC" and e.qty <= p["max_probe_qty"] and e.price is not None:
                probes[(e.gateway, e.symbol, e.side, e.price)].append(e)
        out = []
        for (gw, sym, side, price), mine in probes.items():
            mine.sort(key=lambda e: e.t)
            for run in span_runs(
                [(e.t, e) for e in mine], p["span_ns"], p["min_probes"]
            ):
                orders = [e for _, e in run]
                lo, hi = orders[0].t, orders[-1].t
                refills = [r for r in t.refills if r[1] == sym and lo <= r[0] <= hi + 1_000_000_000]  # fmt: skip
                largest = max(e.qty for e in orders)
                follow = [e for e in t.entries.values() if e.gateway == gw and e.symbol == sym and e.side == side and hi < e.t <= hi + p["follow_ns"] and e.qty >= p["follow_ratio"] * largest]  # fmt: skip
                if not refills or not follow:
                    continue
                inputs = {"probes": len(orders), "probe_qty": largest, "price": price, "refills": len(refills), "follow_qty": max(e.qty for e in follow)}  # fmt: skip
                out.append(Episode(f"{gw}|{sym}", lo, max(e.t for e in follow), float(len(orders)), inputs, tuple(e.id for e in orders) + tuple(e.id for e in follow)))  # fmt: skip
        return _symbol_keys(t), out


# --- breaker gaming ------------------------------------------------------------------


class BreakerGaming(EpisodeDetector):
    spec: ClassVar[Spec] = Spec(
        id="breaker_gaming",
        version="1",
        rule="A gateway's aggressive trades push a symbol's price into a circuit breaker (the recorded trigger, not an instructor halt), and the same gateway trades in the reopening auction.",  # fmt: skip
        requires=(TOPIC_TRADE_EXECUTED,),
        phases=("CONTINUOUS",),
        order_types=(),
        formulas=(
            "pusher = the aggressor of the last trade before a breaker halt (halt_source not ADMIN), within lookback_ns",  # fmt: skip
            "reopening = the first REOPEN uncross of the symbol after the halt",
            "qualifies = the pusher's fills in the reopening >= min_reopen_qty",
            "value = the pusher's reopening quantity",
        ),
        parameters=(
            Parameter("lookback_ns", "ns", "How far before the halt the pushing trades are read", minimum=1),  # fmt: skip
            Parameter("min_reopen_qty", "count", "The pusher's quantity in the reopening", minimum=1),  # fmt: skip
            RATIO,
        ),
        baseline="The same gateway's earlier windows on the symbol",
        inputs=("halt_level", "trigger_price", "reference_price", "push_qty", "reopen_qty", "reopen_price"),  # fmt: skip
        alternatives=(
            "A halt alone is not evidence of intent: thresholds are crossed by ordinary flow in a thin book (design §4.2)",  # fmt: skip
            "Taking part in a reopening auction is what market participants do",
            "The breaker's thresholds are the recorded configuration's; check that they were known",  # fmt: skip
        ),
    )

    def episodes(self, t: Tape, p: dict[str, Any]) -> tuple[Iterable[str], Iterable[Episode]]:  # fmt: skip
        trades_by_sym = _by_symbol(t)
        out = []
        for halt in t.halts:
            if halt.source == "ADMIN":
                continue
            before = [x for x in trades_by_sym.get(halt.symbol, ()) if halt.t - p["lookback_ns"] <= x.t <= halt.t]  # fmt: skip
            pusher = _aggressor(before[-1]) if before else None
            reopen = next((u for u in t.uncrosses if u.symbol == halt.symbol and u.reason == "REOPEN" and u.t >= halt.t), None)  # fmt: skip
            if not pusher or reopen is None:
                continue
            mine = [x for x in trades_by_sym.get(halt.symbol, ()) if abs(x.t - reopen.t) <= 1_000_000 and pusher in (x.buyer, x.seller) and x.aggressor == "AUCTION"]  # fmt: skip
            qty = sum(x.qty for x in mine)
            if qty < p["min_reopen_qty"]:
                continue
            pushes = [x for x in before if _aggressor(x) == pusher]
            inputs = {"halt_level": halt.level, "trigger_price": halt.trigger_price, "reference_price": halt.reference_price, "push_qty": sum(x.qty for x in pushes), "reopen_qty": qty, "reopen_price": reopen.price}  # fmt: skip
            out.append(Episode(f"{pusher}|{halt.symbol}", pushes[0].t, reopen.t, float(qty), inputs, tuple(x.id for x in pushes) + tuple(x.id for x in mine)))  # fmt: skip
        return _symbol_keys(t), out


# --- the call phases -----------------------------------------------------------------


def _indicative_before(t: Tape, symbol: str, at: int) -> int | None:
    last = None
    for when, price in t.indicative.get(symbol, ()):
        if when >= at:
            break
        if price is not None:
            last = price
    return last


def _uncross_after(t: Tape, symbol: str, at: int, end: int) -> Any:
    return next((u for u in t.uncrosses if u.symbol == symbol and at <= u.t <= end + 1_000_000_000 and u.reason != "REOPEN"), None)  # fmt: skip


class AuctionSteering(EpisodeDetector):
    spec: ClassVar[Spec] = Spec(
        id="auction_steering",
        version="1",
        rule="In a call phase, a gateway's order moves the indicative price materially and is cancelled before the uncross, unfilled.",  # fmt: skip
        requires=(TOPIC_ORDER_NEW, TOPIC_SESSION_STATE, PREFIX_AUCTION_INDICATIVE),
        phases=("OPENING_AUCTION", "CLOSING_AUCTION"),
        order_types=(),
        formulas=(
            "before = the last indicative price before the order's entry",
            "move = the largest |indicative - before| while the order rests, in ticks",
            "qualifies = order quantity >= min_order_qty and the owner cancels it before the call's uncross, unfilled, and move >= min_move_ticks",  # fmt: skip
            "value = move",
        ),
        parameters=(
            Parameter("min_order_qty", "count", "The order's quantity", minimum=1),
            Parameter("min_move_ticks", "count", "The indicative's move while it rests, in ticks", minimum=1),  # fmt: skip
            RATIO,
        ),
        baseline="The same gateway's earlier windows on the symbol",
        inputs=("phase", "order_qty", "indicative_before", "indicative_move_ticks", "cancelled_before_uncross_ns"),  # fmt: skip
        alternatives=(
            "Legitimate price discovery moves the indicative price too, and orders are withdrawn as views change (design §4.2)",  # fmt: skip
            "Indicative cadence limits how finely the move can be timed",
        ),
    )

    def episodes(self, t: Tape, p: dict[str, Any]) -> tuple[Iterable[str], Iterable[Episode]]:  # fmt: skip
        filled = {f.order for f in t.fills}
        out = []
        for start, end, phase in t.calls():
            for e in t.entries.values():
                if (
                    not (start <= e.t < end)
                    or e.qty < p["min_order_qty"]
                    or e.id in filled
                ):
                    continue
                cancel = t.cancels.get(e.id)
                uncross = _uncross_after(t, e.symbol, e.t, end)
                if cancel is None or cancel[1] is not None or uncross is None or cancel[0] >= uncross.t:  # fmt: skip
                    continue
                before = _indicative_before(t, e.symbol, e.t)
                during = [x for when, x in t.indicative.get(e.symbol, ()) if e.t <= when <= cancel[0] and x is not None]  # fmt: skip
                if before is None or not during:
                    continue
                move = max(abs(x - before) for x in during)
                if move < p["min_move_ticks"]:
                    continue
                inputs = {"phase": phase, "order_qty": e.qty, "indicative_before": before, "indicative_move_ticks": move, "cancelled_before_uncross_ns": str(uncross.t - cancel[0])}  # fmt: skip
                out.append(Episode(f"{e.gateway}|{e.symbol}", e.t, cancel[0], float(move), inputs, (e.id,)))  # fmt: skip
        return _symbol_keys(t), out


class CloseWindow(EpisodeDetector):
    spec: ClassVar[Spec] = Spec(
        id="close_window",
        version="1",
        rule="In an opening or closing call, one gateway's interest dominates the call and stays to the uncross, and the indicative price moves materially after it arrives.",  # fmt: skip
        requires=(TOPIC_ORDER_NEW, TOPIC_SESSION_STATE, PREFIX_AUCTION_INDICATIVE),
        phases=("OPENING_AUCTION", "CLOSING_AUCTION"),
        order_types=(),
        formulas=(
            "kept = the gateway's quantity entered in the call and not cancelled before its uncross; share = kept / all quantity entered in the call",  # fmt: skip
            "move = |last indicative before the uncross - last indicative before the gateway's first entry|, in ticks",  # fmt: skip
            "qualifies = kept >= min_gateway_qty and share >= min_share and move >= min_move_ticks and the gateway trades in the uncross",  # fmt: skip
            "value = share",
        ),
        parameters=(
            Parameter(
                "min_gateway_qty", "count", "The gateway's kept quantity", minimum=1
            ),
            Parameter("min_share", "ratio", "Its share of the call's entered quantity", minimum=0.0, maximum=1.0),  # fmt: skip
            Parameter("min_move_ticks", "count", "The indicative's move after it arrives, in ticks", minimum=1),  # fmt: skip
            RATIO,
        ),
        baseline="The same gateway's earlier windows on the symbol",
        inputs=("phase", "gateway_qty", "call_qty", "share", "indicative_move_ticks", "uncross_price"),  # fmt: skip
        alternatives=(
            "Use the session's actual phases: a large closing order is also how index funds and hedgers trade (design §4.2)",  # fmt: skip
            "The last trade is not necessarily the official closing price",
            "Price discovery in a thin call moves the indicative on ordinary size",
        ),
    )

    def episodes(self, t: Tape, p: dict[str, Any]) -> tuple[Iterable[str], Iterable[Episode]]:  # fmt: skip
        out = []
        for start, end, phase in t.calls():
            entered = [e for e in t.entries.values() if start <= e.t < end]
            for sym in sorted({e.symbol for e in entered}):
                mine_all = [e for e in entered if e.symbol == sym]
                uncross = _uncross_after(t, sym, start, end)
                if uncross is None:
                    continue
                total = sum(e.qty for e in mine_all)
                by_gw: dict[str, list[Any]] = defaultdict(list)
                for e in mine_all:
                    if not (e.id in t.cancels and t.cancels[e.id][0] < uncross.t):
                        by_gw[e.gateway].append(e)
                for gw, kept in by_gw.items():
                    qty = sum(e.qty for e in kept)
                    first = min(e.t for e in kept)
                    before = _indicative_before(t, sym, first)
                    final = _indicative_before(t, sym, uncross.t + 1)
                    traded = [x for x in t.trades if x.symbol == sym and abs(x.t - uncross.t) <= 1_000_000 and gw in (x.buyer, x.seller)]  # fmt: skip
                    if before is None or final is None or not traded:
                        continue
                    move = abs(final - before)
                    if qty < p["min_gateway_qty"] or qty < p["min_share"] * total or move < p["min_move_ticks"]:  # fmt: skip
                        continue
                    inputs = {"phase": phase, "gateway_qty": qty, "call_qty": total, "share": round(qty / total, 4), "indicative_move_ticks": move, "uncross_price": uncross.price}  # fmt: skip
                    out.append(Episode(f"{gw}|{sym}", first, uncross.t, round(qty / total, 4), inputs, tuple(e.id for e in kept)))  # fmt: skip
        return _symbol_keys(t), out


DETECTORS: tuple[type[EpisodeDetector], ...] = (PriceRunReversal, MomentumIgnition, StopHunting, IcebergPinging, BreakerGaming, AuctionSteering, CloseWindow)  # fmt: skip
