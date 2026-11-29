"""Replay illustrations as frames (workplan AG22, design §9.11.2).

Each kind turns recorded records (``/events`` rows), the market model's
recorded observations and lifelines, or a ``queue`` job's re-run readings
into frames in canonical order; a frame carries the state it leaves in
``state``. A gap or halt in the window is a freeze frame, never tweened
across. Each kind keeps its source rule:

``queue_ladder``
    per-order blocks in priority order only from a ``queue`` job's re-run
    of the book (``reproduced``); otherwise the recorded level bars, and
    the queue order is not determinable;
``layering``
    the recorded book and one gateway's live orders (its lifelines), with
    the trades;
``domino``
    each stop's trigger linked to the trade that fired it: ``RECORDED``
    when the trigger names its trade, ``HEURISTIC`` (the trade before it)
    otherwise;
``momentum``
    the trades, each with its aggressor, and one gateway's live orders;
``corridor``
    the trades and the engine's halts with its own reference and corridor;
    thresholds only from the recorded configuration;
``auction``
    the call phase's recorded book (the curves), the indicatives and the
    uncross; without a book during the call, the indicative price alone;
``smp``
    each self-match prevention: the gateway's resting orders, the incoming
    order and the cancel, with the policy from the order or the
    configuration;
``swimlane``
    one order's records between lanes, each with its own clocks; a delta
    is only ever between two stamps of one clock, and a finding on the
    order (a missing message) is a ``missing`` frame.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from typing import Any

from edumatcher.audit.replay import kinds as k
from edumatcher.audit.replay.rerun import command_topics
from edumatcher.audit.service.market import Span

QUEUE_LADDER = "queue_ladder"
LAYERING = "layering"
DOMINO = "domino"
MOMENTUM = "momentum"
CORRIDOR = "corridor"
AUCTION = "auction"
SMP = "smp"
SWIMLANE = "swimlane"
KINDS = frozenset({QUEUE_LADDER, LAYERING, DOMINO, MOMENTUM, CORRIDOR, AUCTION, SMP, SWIMLANE})  # fmt: skip
#: The kinds that follow one gateway's orders.
BY_GATEWAY = frozenset({LAYERING, MOMENTUM})
NOT_DETERMINABLE = "QUEUE_ORDER_NOT_DETERMINABLE"
RECORDED, HEURISTIC = "RECORDED", "HEURISTIC"
SMP_REASON = "SELF_MATCH_PREVENTED"
CALL_PHASES = ("OPENING_AUCTION", "CLOSING_AUCTION", "REOPENING_AUCTION")

Row = dict[str, Any]
Frame = dict[str, Any]
Levels = Sequence[tuple[int, int]]


def _t(row: Row) -> int:
    return int(row["receipt_ns"])


def _f(row: Row, name: str) -> Any:
    return row["fields"].get(name)


def levels(bids: Levels, asks: Levels) -> dict[str, list[dict[str, int]]]:
    """Recorded level bars, best first: no order inside them."""
    return {
        "bids": [{"price_ticks": p, "qty": q} for p, q in sorted(bids, reverse=True)],
        "asks": [{"price_ticks": p, "qty": q} for p, q in sorted(asks)],
    }


# -- every kind -------------------------------------------------------------


def with_freezes(frames: list[Frame], masks: Iterable[Span]) -> list[Frame]:
    """*frames* (each with ``t_ns``) and a freeze frame at each mask, in time
    order; a mask goes before the frames at or after its start."""
    out: list[Frame] = []
    pending = sorted(masks, key=lambda m: m.start)
    for f in sorted(frames, key=lambda f: int(f["t_ns"])):
        while pending and pending[0].start <= int(f["t_ns"]):
            out.append(_freeze(pending.pop(0)))
        out.append(f)
    return out + [_freeze(m) for m in pending]


def _freeze(m: Span) -> Frame:
    return {"event": m.kind, "from_ns": m.start, "to_ns": m.end, "freeze": True, "detail": m.detail}  # fmt: skip


def bucketed(frames: list[Frame], start: int, end: int, budget: int) -> tuple[list[Frame], bool]:  # fmt: skip
    """Within the budget, the frames; over it, one frame per equal bucket of
    the window: its last state, how many records it holds, and its freezes
    kept as they are (a freeze is never merged away)."""
    if len(frames) <= budget:
        return frames, False
    span = -(-(end - start) // budget)
    groups: dict[int, list[Frame]] = {}
    out: list[Frame] = []
    for f in frames:
        if f.get("freeze"):
            out.append(f)
            continue
        groups.setdefault((int(f["t_ns"]) - start) // span, []).append(f)
    for i, group in groups.items():
        last = group[-1]
        out.append(
            {
                "event": "bucket",
                "t_ns": last["t_ns"],
                "from_ns": start + i * span,
                "to_ns": min(start + (i + 1) * span, end),
                "trades": len(group),
                "first_key": group[0].get("key"),
                "last_key": last.get("key"),
                "state": last.get("state"),
            }
        )
    return sorted(out, key=lambda f: int(f.get("t_ns") or f["from_ns"])), True


def numbered(frames: list[Frame]) -> list[Frame]:
    return [{"seq": i, **f} for i, f in enumerate(frames)]


# -- queue ladder -------------------------------------------------------------


def ladder_recorded(observations: Iterable[tuple[int, Levels, Levels]]) -> list[Frame]:
    """One frame per recorded book observation: level bars only."""
    return [{"event": "book", "t_ns": t, "state": levels(b, a)} for t, b, a in observations]  # fmt: skip


def ladder_reproduced(rows: Iterable[Row], to_ns: Callable[[str], int]) -> list[Frame]:
    """One frame per change of the re-run's book: a block per order, in the
    engine's priority order (a ``queue`` job's ladder readings)."""
    return [{"event": "book", "t_ns": to_ns(str(r["ts"])), "state": r["book"]} for r in rows]  # fmt: skip


# -- layering and momentum ------------------------------------------------------


def live_orders(lives: Iterable[Row], gateway: str, t: int) -> list[Row]:
    """*gateway*'s orders resting at *t*, from its lifelines' segments."""
    out = []
    for life in lives:
        if life.get("gateway") != gateway:
            continue
        for seg in life["segments"]:
            end = seg["end_ns"]
            if int(seg["start_ns"]) <= t < (int(end) if end is not None else t + 1):
                out.append(
                    {
                        "order_id": life["order_id"],
                        "gateway": gateway,
                        "side": life.get("side"),
                        "price_ticks": seg["price_ticks"],
                        "qty": seg["displayed_qty"],
                        "state": seg["state"],
                    }
                )
    return out


def _trade_state(row: Row) -> dict[str, Any]:
    return {
        "trade_id": _f(row, "id"),
        "price_ticks": _f(row, "price_ticks"),
        "qty": _f(row, "quantity"),
        "buyer": _f(row, "buy_gateway_id"),
        "seller": _f(row, "sell_gateway_id"),
        "aggressor": _f(row, "aggressor_side"),
    }


def layering(
    trades: Sequence[Row],
    lives: Sequence[Row],
    gateway: str,
    book_at: Callable[[int], dict[str, Any] | None],
) -> list[Frame]:
    """A frame per trade and per change of *gateway*'s orders: the recorded
    levels then valid, *gateway*'s live orders, and the trade."""
    changes = sorted(
        {
            int(t)
            for life in lives
            if life.get("gateway") == gateway
            for seg in life["segments"]
            for t in (seg["start_ns"], seg["end_ns"])
            if t is not None
        }
    )
    frames: list[Frame] = [
        {"event": "order", "t_ns": t, "state": {"levels": book_at(t), "mine": live_orders(lives, gateway, t)}}  # fmt: skip
        for t in changes
    ]
    for row in trades:
        t = _t(row)
        frames.append(
            {
                "event": "trade",
                "key": row["key"],
                "t_ns": t,
                "state": {"levels": book_at(t), "mine": live_orders(lives, gateway, t), **_trade_state(row)},  # fmt: skip
            }
        )
    return sorted(frames, key=lambda f: (int(f["t_ns"]), f["event"] != "order"))


def momentum(trades: Sequence[Row], lives: Sequence[Row], gateway: str) -> list[Frame]:  # fmt: skip
    """The price path: a frame per trade with its aggressor, and *gateway*'s
    live orders pinned beside it."""
    return [
        {"event": "trade", "key": r["key"], "t_ns": _t(r), "state": {**_trade_state(r), "mine": live_orders(lives, gateway, _t(r))}}  # fmt: skip
        for r in trades
    ]


# -- domino chain -------------------------------------------------------------


def domino(rows: Sequence[Row]) -> list[Frame]:
    """Trades and stop triggers in canonical order; each trigger linked to
    the trade it names (``RECORDED``) or the trade before it (``HEURISTIC``)."""
    # The engine publishes a trigger before the trade that fired it: the
    # trade it names is looked up over the whole window.
    by_id = {str(_f(r, "id")): r["key"] for r in rows if r["kind"] == k.TRADE_EXECUTED}  # fmt: skip
    last_trade: str | None = None
    frames: list[Frame] = []
    for row in rows:
        if row["kind"] == k.TRADE_EXECUTED:
            last_trade = row["key"]
            frames.append({"event": "trade", "key": row["key"], "t_ns": _t(row), "state": _trade_state(row)})  # fmt: skip
            continue
        named = _f(row, "trigger_trade_id")
        if named is not None and str(named) in by_id:
            link = {"from_key": by_id[str(named)], "confidence": RECORDED}
        else:
            link = {"from_key": last_trade, "confidence": HEURISTIC}
        frames.append(
            {
                "event": "trigger",
                "key": row["key"],
                "t_ns": _t(row),
                "state": {
                    "order_id": _f(row, "order_id"),
                    "gateway": _f(row, "gateway_id"),
                    "stop_price_ticks": _f(row, "stop_price_ticks"),
                    "trigger_price_ticks": _f(row, "trigger_price_ticks"),
                    "becomes": _f(row, "becomes"),
                    "link": link,
                },
            }
        )
    return frames


# -- corridor -----------------------------------------------------------------


def corridor(rows: Sequence[Row], decimals: int | None) -> list[Frame]:
    """Trades, and the engine's halts (its own reference and corridor) and
    resumptions."""

    def ticks(v: Any) -> int | None:
        return None if v is None or decimals is None else round(float(v) * 10**decimals)

    frames: list[Frame] = []
    for row in rows:
        kind = row["kind"]
        if kind == k.TRADE_EXECUTED:
            frames.append({"event": "trade", "key": row["key"], "t_ns": _t(row), "state": _trade_state(row)})  # fmt: skip
        elif kind.endswith("halt"):
            frames.append(
                {
                    "event": "halted",
                    "key": row["key"],
                    "t_ns": _t(row),
                    "state": {
                        "source": _f(row, "halt_source"),
                        "level": _f(row, "level"),
                        "reference_ticks": ticks(_f(row, "reference_price")),
                        "corridor_low_ticks": ticks(_f(row, "corridor_low")),
                        "corridor_high_ticks": ticks(_f(row, "corridor_high")),
                        "trigger_ticks": ticks(_f(row, "trigger_price")),
                    },
                }
            )
        else:
            frames.append({"event": "resumed", "key": row["key"], "t_ns": _t(row), "state": {}})  # fmt: skip
    return frames


def corridor_config(engine: Any, symbol: str) -> dict[str, Any]:
    """The thresholds the run's recorded configuration declares for
    *symbol*: nothing else is drawn as a threshold."""
    sym = engine.symbols.get(symbol)
    cb = getattr(sym, "circuit_breaker", None)
    collar = getattr(sym, "collar", None)
    return {
        "source": "recorded configuration",
        "enforce_circuit_breakers": bool(engine.enforce_circuit_breakers),
        "enforce_collars": bool(engine.enforce_collars),
        "levels": [
            {"name": lv.name, "price_shift_pct": lv.price_shift_pct, "halt_duration_ns": lv.halt_duration_ns}  # fmt: skip
            for lv in (cb.levels if cb else [])
        ],
        "collar": (
            None
            if collar is None
            else {
                "reference_ticks": collar.reference_price,
                "static_band_pct": collar.static_band_pct,
                "dynamic_band_pct": collar.dynamic_band_pct,
            }
        ),
    }


# -- auction curves -------------------------------------------------------------


def auction(
    rows: Sequence[Row], observations: Sequence[tuple[int, Levels, Levels]]
) -> tuple[list[Frame], dict[str, Any]]:
    """The call phases' recorded book (from which the curves are drawn),
    the indicatives and the uncrosses; without a book during a call, the
    indicative price alone, and the context says so."""
    frames: list[Frame] = [{"event": "book", "t_ns": t, "state": levels(b, a)} for t, b, a in observations]  # fmt: skip
    for row in rows:
        if row["kind"] == k.AUCTION_INDICATIVE:
            state = {
                "price_ticks": _f(row, "eq_price_ticks"),
                "qty": _f(row, "eq_qty"),
                "imbalance_qty": _f(row, "imbalance_qty"),
                "imbalance_side": _f(row, "imbalance_side"),
            }
            frames.append({"event": "indicative", "key": row["key"], "t_ns": _t(row), "state": state})  # fmt: skip
        else:
            state = {"price_ticks": _f(row, "eq_price_ticks"), "volume": _f(row, "eq_qty"), "trades": _f(row, "trades_count"), "reason": _f(row, "reason")}  # fmt: skip
            frames.append({"event": "uncross", "key": row["key"], "t_ns": _t(row), "state": state})  # fmt: skip
    curves = bool(observations)
    context = {
        "curves": curves,
        "reason": (
            None
            if curves
            else "no book was observed during the call: only the recorded indicative price and imbalance are drawn"
        ),
    }
    return sorted(frames, key=lambda f: int(f["t_ns"])), context


# -- SMP collision --------------------------------------------------------------


def smp(cancels: Sequence[Row], news: dict[str, Row], lives: Sequence[Row]) -> list[Frame]:  # fmt: skip
    """For each self-match prevention: the gateway's resting orders when the
    incoming order arrived, the incoming order, and the cancel."""
    frames: list[Frame] = []
    for row in cancels:
        order = str(_f(row, "order_id"))
        new = news.get(order)
        gateway = _f(new, "gateway_id") if new else row.get("actor")
        at = _t(new) if new else _t(row)
        resting = [
            o
            for o in live_orders(lives, str(gateway), at - 1)
            if o["order_id"] != order
        ]
        frames.append({"event": "resting", "t_ns": at - 1, "state": {"gateway": gateway, "orders": resting}})  # fmt: skip
        if new is not None:
            frames.append(
                {
                    "event": "incoming",
                    "key": new["key"],
                    "t_ns": at,
                    "state": {
                        "order_id": order,
                        "gateway": gateway,
                        "side": _f(new, "side"),
                        "price_ticks": _f(new, "price_ticks"),
                        "qty": _f(new, "quantity"),
                        "smp": _f(new, "smp_action") or _f(new, "smp"),
                    },
                }
            )
        frames.append(
            {
                "event": "smp",
                "key": row["key"],
                "t_ns": _t(row),
                "state": {"cancelled": order, "reason": _f(row, "reason") or _f(row, "cancel_reason"), "gateway": gateway},  # fmt: skip
            }
        )
    return frames


def smp_policies(engine: Any) -> dict[str, str]:
    """Each participant's configured SMP action (an order may carry its own)."""
    return {gw: str(getattr(p.smp_action, "value", p.smp_action)) for gw, p in engine.participants.items()}  # fmt: skip


# -- swimlane -----------------------------------------------------------------

LANES = ("gateway", "engine", "book", "counterparty", "drop copy", "recorder")


def _lanes(row: Row, gateway: str | None) -> tuple[str, str]:
    kind, actor = row["kind"], row.get("actor")
    if kind in (k.DROP_COPY_EVENT, k.DROP_COPY_REPLAY):
        return "engine", "drop copy"
    if row["topic"] in command_topics():
        return "gateway", "engine"
    if kind in (k.BOOK, k.TRADE_EXECUTED):
        return "engine", "book"
    if actor and gateway and actor != gateway:
        return "engine", "counterparty"
    return "engine", "gateway"


def swimlane(rows: Sequence[Row], findings: Sequence[Row], gateway: str | None) -> list[Frame]:  # fmt: skip
    """One order's records between lanes, each with its own clocks (the
    recorder's receipt; the engine's ``ts_ns`` when it stamps one). A delta
    is between two stamps of one clock only; a finding on the order is a
    ``missing`` frame at its receipt time."""
    frames: list[Frame] = []
    last: dict[str, tuple[str, int]] = {}
    for row in rows:
        clocks: dict[str, int] = {"receipt_ns": _t(row)}
        engine = _f(row, "ts_ns")
        if isinstance(engine, str) and engine.isdigit():
            clocks["engine_ns"] = int(engine)
        elif isinstance(engine, int) and not isinstance(engine, bool):
            clocks["engine_ns"] = engine
        deltas = [
            {"clock": c.removesuffix("_ns"), "delta_ns": v - last[c][1], "since_key": last[c][0]}  # fmt: skip
            for c, v in clocks.items()
            if c in last
        ]
        for c, v in clocks.items():
            last[c] = (row["key"], v)
        src, dst = _lanes(row, gateway)
        frames.append(
            {
                "event": "message",
                "key": row["key"],
                "t_ns": _t(row),
                "state": {"topic": row["topic"], "from_lane": src, "to_lane": dst, "clocks": clocks, "deltas": deltas},  # fmt: skip
            }
        )
    for f in findings:
        frames.append(
            {
                "event": "missing",
                "t_ns": int(f["t_ns"]),
                "state": {"code": f["code"], "detail": f["detail"]},
            }
        )
    return sorted(frames, key=lambda f: int(f["t_ns"]))


__all__ = [
    "AUCTION",
    "BY_GATEWAY",
    "CORRIDOR",
    "DOMINO",
    "KINDS",
    "LANES",
    "LAYERING",
    "MOMENTUM",
    "NOT_DETERMINABLE",
    "QUEUE_LADDER",
    "SMP",
    "SWIMLANE",
    "auction",
    "bucketed",
    "corridor",
    "corridor_config",
    "domino",
    "ladder_recorded",
    "ladder_reproduced",
    "layering",
    "levels",
    "live_orders",
    "momentum",
    "numbered",
    "smp",
    "smp_policies",
    "swimlane",
    "with_freezes",
]
