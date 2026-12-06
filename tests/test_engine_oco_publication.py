"""What the engine publishes about an OCO pair: one end per leg, cause first.

Sim forensics C5 failed once in the 2026-12-05 300-trader soak
(docs-design/EduMatcher-WP5-Soak-Findings-and-Actions.md §7.4). In one
dispatch an OCO limit leg traded, the print cascaded through a third party's
stop into the OCO stop leg, which filled, and the book's OCO hook pulled the
limit leg. The engine executed correctly but published:

    oco.cancelled  limit leg   (sent from the hook, mid-sweep)
    order.fill     limit leg   13, PARTIAL
    order.cancelled limit leg  (a second end, no reason)
    order.fill     stop leg    348, FILLED   <- the cause, after its effect

Every earlier OCO test asserted *what* happened (who traded, what rests)
but none read the stream the way a consumer does, so neither the second
end nor the inverted order was seen. ``oco_stream_violations`` does: it is
applied to named scenarios and to seeded random cascades around a pair.
"""

from __future__ import annotations

import random
from typing import Any

import pytest

from edumatcher.models.message import decode
from edumatcher.models.order import OrderType, Side
from tests.engine_harness import SYMBOL, connect, make_engine
from tests.test_engine_oco_cascade import new_order, oco

GATEWAYS = ("GW01", "GW02", "GW03", "GW04", "GW05")


def oco_stream_violations(engine: Any, pub: Any, legs: tuple[str, str]) -> list[str]:  # fmt: skip
    """Read the published stream as a consumer would, for one OCO pair.

    - Each leg ends exactly once: a FILLED fill, an ``order.cancelled``, a
      rejected NEW, or ``oco.cancelled``; nothing about it follows its end.
    - At most one leg ends on its own; the other then ends by the OCO rule
      (``oco.cancelled``, naming the leg that ended), *after* that end --
      or earlier, while that leg is still live, because it crossed it (X44).
    - A leg that ended is gone from the book; one that did not is still in it.
    - Each leg's fills add up to the trades that name it.
    """
    stream = [decode(frames) for frames in pub.sent]
    ended: dict[str, tuple[int, str]] = {}
    crossed: set[str] = set()  # pulled because the other leg crossed it
    filled = dict.fromkeys(legs, 0)
    traded = dict.fromkeys(legs, 0)
    out: list[str] = []
    for i, (topic, p) in enumerate(stream):
        oid = p.get("cancelled_order_id") if topic.startswith("oco.cancelled.") else p.get("order_id")  # fmt: skip
        if topic == "trade.executed":
            for leg in legs:
                if leg in (p["buy_order_id"], p["sell_order_id"]):
                    traded[leg] += p["quantity"]
            continue
        if oid not in legs:
            continue
        end = None
        if topic.startswith("order.fill."):
            filled[oid] += p["fill_qty"]
            end = "FILLED" if p["status"] == "FILLED" else None
        elif topic.startswith("order.cancelled."):
            end = "CANCELLED"
        elif topic.startswith("order.expired."):
            end = "EXPIRED"
        elif topic.startswith("oco.cancelled."):
            end = "OCO_CANCELLED"
            sibling = legs[1] if oid == legs[0] else legs[0]
            if sibling[:8] not in p.get("reason", ""):
                out.append(f"#{i} oco.cancelled for {oid[:8]} does not name {sibling[:8]}: {p.get('reason')!r}")  # fmt: skip
            if p.get("reason", "").endswith("crossed it"):
                crossed.add(oid)
        elif topic.startswith("order.ack."):
            if p.get("request") != "NEW":
                continue  # a reply to a cancel request, not a leg event
            end = None if p["accepted"] else "REJECTED"
        elif topic.startswith("order.triggered."):
            pass
        else:
            continue
        if oid in ended:
            out.append(f"#{i} {topic} for {oid[:8]} after its end {ended[oid][1]} at #{ended[oid][0]}")  # fmt: skip
        elif end is not None:
            ended[oid] = (i, end)
    own = {leg: e for leg, e in ended.items() if e[1] != "OCO_CANCELLED"}
    if len(own) == 2:
        out.append(f"both legs ended on their own: {own}")
    for t, p in stream:
        if t == "trade.executed" and {p["buy_order_id"], p["sell_order_id"]} == set(legs):  # fmt: skip
            out.append(f"the legs traded with each other: {p['id']}")
    for leg, (i, why) in own.items():
        sibling = legs[1] if leg == legs[0] else legs[0]
        if sibling not in ended:
            out.append(f"{leg[:8]} ended {why} at #{i} but {sibling[:8]} never ended")
        elif (
            ended[sibling][1] == "OCO_CANCELLED"
            and ended[sibling][0] < i
            and sibling not in crossed
        ):
            out.append(
                f"oco.cancelled for {sibling[:8]} at #{ended[sibling][0]} precedes "
                f"its cause, {leg[:8]} {why} at #{i}"
            )
    for leg, (i, why) in ended.items():
        if why == "OCO_CANCELLED" and not own and leg not in crossed:
            out.append(f"{leg[:8]} OCO-cancelled at #{i} but no leg ended on its own")
    book = engine.books[SYMBOL]
    for leg in legs:
        live = book.get_order(leg) is not None or leg in book._triggered
        if live == (leg in ended):
            out.append(f"{leg[:8]} live={live} but published end={ended.get(leg)}")
        if filled[leg] != traded[leg]:
            out.append(f"{leg[:8]} fills {filled[leg]} != trades {traded[leg]}")
    return out


def engine_with(monkeypatch: Any, tmp_path: Any) -> tuple[Any, Any]:
    engine, pub = make_engine(monkeypatch, tmp_path, gateways=GATEWAYS)
    connect(engine, *GATEWAYS)
    return engine, pub


def limit(engine: Any, gw: str, side: Side, qty: int, price: float) -> str:
    return new_order(engine, side=side, order_type=OrderType.LIMIT, qty=qty, gateway_id=gw, price=price)  # fmt: skip


def stop(engine: Any, gw: str, side: Side, qty: int, stop_price: float) -> str:
    return new_order(engine, side=side, order_type=OrderType.STOP, qty=qty, gateway_id=gw, stop_price=stop_price)  # fmt: skip


def ends(pub: Any, legs: tuple[str, str]) -> list[tuple[str, str]]:
    """(message kind, leg) for every fill or end of a leg, in stream order."""
    out = []
    for frames in pub.sent:
        topic, p = decode(frames)
        oid = p.get("cancelled_order_id") or p.get("order_id")
        if oid in legs and topic.startswith(("order.fill.", "order.cancelled.", "oco.cancelled.")):  # fmt: skip
            out.append((topic.rsplit(".", 1)[0], "L1" if oid == legs[0] else "L2"))
    return out


# --------------------------------------------------------------- scenarios


@pytest.mark.parametrize("side", [Side.SELL, Side.BUY])
def test_leg_that_traded_then_was_pulled_by_a_cascade_ends_once_after_its_cause(
    monkeypatch, tmp_path, side
) -> None:
    """The soak's case and its mirror. The limit leg trades 3; the print
    triggers GW03's stop, which sweeps GW04's level; that print triggers the
    OCO stop leg, which fills; only then may the limit leg be reported
    pulled -- once, by oco.cancelled."""
    engine, pub = engine_with(monkeypatch, tmp_path)
    sell = side is Side.SELL
    other = Side.BUY if sell else Side.SELL
    limit(engine, "GW04", other, 30, 98.0 if sell else 102.0)
    legs = oco(
        engine,
        "GW01",
        10,
        {"side": side.value, "order_type": "LIMIT", "price_ticks": 10100 if sell else 9900},  # fmt: skip
        {"side": side.value, "order_type": "STOP", "stop_price_ticks": 9900 if sell else 10100},  # fmt: skip
    )
    stop(engine, "GW03", side, 5, 101.0 if sell else 99.0)
    pub.sent.clear()

    limit(engine, "GW02", other, 3, 101.0 if sell else 99.0)

    assert ends(pub, legs) == [
        ("order.fill", "L1"),
        ("order.fill", "L2"),
        ("oco.cancelled", "L1"),
    ]
    assert oco_stream_violations(engine, pub, legs) == []


def test_limit_leg_filled_by_an_aggressor_pulls_the_stop_leg(monkeypatch, tmp_path) -> None:  # fmt: skip
    engine, pub = engine_with(monkeypatch, tmp_path)
    legs = oco(
        engine,
        "GW01",
        10,
        {"side": "SELL", "order_type": "LIMIT", "price_ticks": 10100},
        {"side": "SELL", "order_type": "STOP", "stop_price_ticks": 9900},
    )
    limit(engine, "GW02", Side.BUY, 10, 101.0)
    assert ends(pub, legs) == [("order.fill", "L1"), ("oco.cancelled", "L2")]
    assert oco_stream_violations(engine, pub, legs) == []


def test_limit_leg_partly_filled_keeps_the_pair_until_the_stop_leg_fills_later(
    monkeypatch, tmp_path
) -> None:
    """Two dispatches: a partial fill ends nothing; the stop leg's later
    fill pulls the limit leg's rest."""
    engine, pub = engine_with(monkeypatch, tmp_path)
    limit(engine, "GW04", Side.BUY, 20, 98.0)
    legs = oco(
        engine,
        "GW01",
        10,
        {"side": "SELL", "order_type": "LIMIT", "price_ticks": 10100},
        {"side": "SELL", "order_type": "STOP", "stop_price_ticks": 9900},
    )
    limit(engine, "GW02", Side.BUY, 4, 101.0)
    assert oco_stream_violations(engine, pub, legs) == []
    assert ends(pub, legs) == [("order.fill", "L1")]

    new_order(engine, side=Side.SELL, order_type=OrderType.MARKET, qty=1, gateway_id="GW05")  # fmt: skip

    assert ends(pub, legs) == [
        ("order.fill", "L1"),
        ("order.fill", "L2"),
        ("oco.cancelled", "L1"),
    ]
    assert oco_stream_violations(engine, pub, legs) == []


def test_stop_leg_without_liquidity_is_cancelled_and_pulls_the_limit_leg(
    monkeypatch, tmp_path
) -> None:
    engine, pub = engine_with(monkeypatch, tmp_path)
    limit(engine, "GW04", Side.BUY, 1, 99.0)
    legs = oco(
        engine,
        "GW01",
        10,
        {"side": "SELL", "order_type": "LIMIT", "price_ticks": 10500},
        {"side": "SELL", "order_type": "STOP", "stop_price_ticks": 9900},
    )
    new_order(engine, side=Side.SELL, order_type=OrderType.MARKET, qty=1, gateway_id="GW05")  # fmt: skip
    assert ends(pub, legs) == [("order.cancelled", "L2"), ("oco.cancelled", "L1")]
    assert oco_stream_violations(engine, pub, legs) == []


def test_bracket_of_two_limits_one_side_filled(monkeypatch, tmp_path) -> None:
    engine, pub = engine_with(monkeypatch, tmp_path)
    legs = oco(
        engine,
        "GW01",
        10,
        {"side": "BUY", "order_type": "LIMIT", "price_ticks": 9800},
        {"side": "SELL", "order_type": "LIMIT", "price_ticks": 10200},
    )
    limit(engine, "GW02", Side.SELL, 10, 98.0)
    assert ends(pub, legs) == [("order.fill", "L1"), ("oco.cancelled", "L2")]
    assert oco_stream_violations(engine, pub, legs) == []


def test_owner_cancels_a_leg_and_the_sibling_follows(monkeypatch, tmp_path) -> None:
    engine, pub = engine_with(monkeypatch, tmp_path)
    legs = oco(
        engine,
        "GW01",
        10,
        {"side": "SELL", "order_type": "LIMIT", "price_ticks": 10100},
        {"side": "SELL", "order_type": "STOP", "stop_price_ticks": 9900},
    )
    engine._handle_cancel({"order_id": legs[1], "gateway_id": "GW01"})
    assert ends(pub, legs) == [("order.cancelled", "L2"), ("oco.cancelled", "L1")]
    assert oco_stream_violations(engine, pub, legs) == []


def test_owner_cancel_after_a_partial_fill(monkeypatch, tmp_path) -> None:
    engine, pub = engine_with(monkeypatch, tmp_path)
    legs = oco(
        engine,
        "GW01",
        10,
        {"side": "SELL", "order_type": "LIMIT", "price_ticks": 10100},
        {"side": "SELL", "order_type": "STOP", "stop_price_ticks": 9900},
    )
    limit(engine, "GW02", Side.BUY, 4, 101.0)
    engine._handle_cancel({"order_id": legs[0], "gateway_id": "GW01"})
    assert ends(pub, legs) == [
        ("order.fill", "L1"),
        ("order.cancelled", "L1"),
        ("oco.cancelled", "L2"),
    ]
    assert oco_stream_violations(engine, pub, legs) == []


def test_checker_flags_the_soak_stream(monkeypatch, tmp_path) -> None:
    """The checker itself: the 2026-12-05 stream, replayed onto a fake
    socket, must give both findings."""
    engine, pub = engine_with(monkeypatch, tmp_path)
    legs = oco(
        engine,
        "GW01",
        10,
        {"side": "SELL", "order_type": "LIMIT", "price_ticks": 10500},
        {"side": "SELL", "order_type": "STOP", "stop_price_ticks": 9000},
    )
    from edumatcher.models.message import encode

    a, b = legs
    pub.sent[:] = [
        encode("oco.cancelled.GW01", {"oco_id": "OCO1", "cancelled_order_id": a, "reason": f"OCO sibling {b[:8]} reached FILLED"}),  # fmt: skip
        encode("order.fill.GW01", {"order_id": a, "fill_qty": 3, "status": "PARTIAL"}),
        encode("order.cancelled.GW01", {"order_id": a}),
        encode("order.fill.GW01", {"order_id": b, "fill_qty": 10, "status": "FILLED"}),
    ]
    found = oco_stream_violations(engine, pub, legs)
    assert any("after its end OCO_CANCELLED" in v for v in found), found
    assert any("precedes its cause" in v for v in found), found


# ------------------------------------------------------- random cascades


def _random_leg(rng: random.Random, side: str) -> dict[str, Any]:
    """Prices overlap the market and each other on purpose: a leg may be
    marketable on entry, a stop already breached, a limit leg level with
    the third parties' stops (the soak's case needs a print on the limit
    leg to trigger a stop)."""
    kind = rng.choice(("LIMIT", "STOP", "STOP_LIMIT", "TRAILING_STOP"))
    leg: dict[str, Any] = {"side": side, "order_type": kind}
    if kind == "LIMIT":
        leg["price_ticks"] = rng.randrange(9700, 10300, 10)
    elif kind == "TRAILING_STOP":
        leg["trail_offset_ticks"] = rng.randrange(20, 300, 10)
    else:
        trigger = rng.randrange(9700, 10300, 10)
        leg["stop_price_ticks"] = trigger
        if kind == "STOP_LIMIT":
            slack = rng.randrange(0, 200, 10)
            leg["price_ticks"] = trigger + (slack if side == "BUY" else -slack)
    return leg


def _random_step(
    engine: Any, rng: random.Random, legs: tuple[str, str], anchors: list[int]
) -> None:
    roll = rng.random()
    side = rng.choice((Side.BUY, Side.SELL))
    if roll < 0.55:  # an aggressor, often sweeping levels
        kind = rng.choice((OrderType.LIMIT, OrderType.MARKET, OrderType.IOC))
        price = None if kind is OrderType.MARKET else rng.randrange(9500, 10500, 10) / 100  # fmt: skip
        new_order(engine, side=side, order_type=kind, qty=rng.randint(1, 40), gateway_id=rng.choice(("GW02", "GW05")), price=price)  # fmt: skip
    elif roll < 0.75:  # fresh resting liquidity
        px = rng.randrange(9500, 9990, 10) if side is Side.BUY else rng.randrange(10010, 10500, 10)  # fmt: skip
        limit(engine, "GW04", side, rng.randint(1, 25), px / 100)
    elif roll < 0.95:  # a third party's stop: the cascade fuel, often aimed
        # at a leg's own price, so a print on one leg can reach the other
        if rng.random() < 0.5:
            px = rng.choice(anchors) + rng.randrange(-50, 60, 10)
        else:
            px = rng.randrange(9700, 10300, 10)
        if rng.random() < 0.4:
            new_order(engine, side=side, order_type=OrderType.TRAILING_STOP, qty=rng.randint(1, 30), gateway_id="GW03", trail_offset=rng.randrange(20, 200, 10) / 100)  # fmt: skip
        else:
            stop(engine, "GW03", side, rng.randint(1, 30), px / 100)
    else:  # the owner cancels a leg
        engine._handle_cancel({"order_id": rng.choice(legs), "gateway_id": "GW01"})


def _crossing_pair(rng: random.Random) -> tuple[dict[str, Any], dict[str, Any]]:
    """A resting limit leg near the market and an opposite-side leg that can
    reach its price -- the shape that lets the two legs meet (X44)."""
    side = rng.choice(("BUY", "SELL"))
    other = "SELL" if side == "BUY" else "BUY"
    price = rng.randrange(9800, 10200, 10)
    resting = {"side": side, "order_type": "LIMIT", "price_ticks": price}
    kind = rng.choice(("STOP", "STOP_LIMIT", "TRAILING_STOP", "LIMIT"))
    leg: dict[str, Any] = {"side": other, "order_type": kind}
    # A SELL leg crosses a BUY at or below its price, and vice versa.
    across = price - rng.randrange(0, 100, 10) if other == "SELL" else price + rng.randrange(0, 100, 10)  # fmt: skip
    if kind == "LIMIT":
        leg["price_ticks"] = across
    elif kind == "TRAILING_STOP":
        leg["trail_offset_ticks"] = rng.randrange(20, 200, 10)
    else:
        leg["stop_price_ticks"] = rng.randrange(9700, 10300, 10)
        if kind == "STOP_LIMIT":
            leg["price_ticks"] = across
    return resting, leg


def _drive(
    engine: Any, pub: Any, seed: int, crossing: bool = False
) -> tuple[list[str], int, int]:
    """One seeded run: a book around 100, an OCO pair -- same-side (the AI
    traders' brackets) or opposite-side (a straddle, legs that can cross,
    X44) -- then 25 random steps. Returns the first step's violations, and
    how many steps pulled a leg inside a stop cascade (the path whose
    publication order C5 caught) and how many pulled one that was crossed."""
    rng = random.Random(seed)
    for _ in range(rng.randint(4, 10)):
        side = rng.choice((Side.BUY, Side.SELL))
        px = rng.randrange(9500, 9990, 10) if side is Side.BUY else rng.randrange(10010, 10500, 10)  # fmt: skip
        limit(engine, "GW04", side, rng.randint(1, 25), px / 100)
    limit(engine, "GW04", Side.BUY, 1, 99.9)  # a last price to arm the stops
    limit(engine, "GW05", Side.SELL, 1, 99.9)
    if crossing:
        leg1, leg2 = _crossing_pair(rng)
    else:
        leg1 = _random_leg(rng, rng.choice(("BUY", "SELL")))
        leg2 = _random_leg(rng, rng.choice(("BUY", "SELL")))
    anchors = [
        leg.get("price_ticks") or leg.get("stop_price_ticks") or 10000
        for leg in (leg1, leg2)
    ]
    engine._handle_oco_order(
        {
            "oco_id": "OCO1",
            "gateway_id": "GW01",
            "symbol": SYMBOL,
            "quantity": rng.randint(5, 30),
            "tif": "DAY",
            "tick_decimals": 2,
            "leg1": leg1,
            "leg2": leg2,
        }
    )
    (ack,) = [p for t, p in map(decode, pub.sent) if t == "oco.ack.GW01"]
    if not ack["accepted"]:
        return [], 0, 0
    legs = (ack["order_id_1"], ack["order_id_2"])
    cascade_pulls = 0
    for step in range(25):
        start = len(pub.sent)
        _random_step(engine, rng, legs, anchors)
        found = oco_stream_violations(engine, pub, legs)
        if found:
            return [f"seed {seed} step {step}: {v}" for v in found], 0, 0
        new = [decode(frames) for frames in pub.sent[start:]]
        pulls = [p for t, p in new if t.startswith("oco.cancelled.")]
        if pulls and any(t.startswith("order.triggered.") for t, _ in new):
            cascade_pulls += 1
    crosses = sum(reason.endswith("crossed it") for _, reason in pulled(pub))
    return [], cascade_pulls, crosses


@pytest.mark.parametrize("seed", range(300))
def test_random_cascades_around_an_oco_pair(monkeypatch, tmp_path, seed) -> None:
    engine, pub = engine_with(monkeypatch, tmp_path)
    found, _, _ = _drive(engine, pub, seed)
    assert found == []


@pytest.mark.parametrize("seed", range(300))
def test_random_cascades_around_a_crossing_oco_pair(monkeypatch, tmp_path, seed) -> None:  # fmt: skip
    engine, pub = engine_with(monkeypatch, tmp_path)
    found, _, _ = _drive(engine, pub, seed, crossing=True)
    assert found == []


def test_random_cascades_reach_the_paths_that_slipped_through(
    monkeypatch, tmp_path
) -> None:
    """The random test is worth its run time only while it drives the paths
    that slipped through: the OCO rule pulling a leg inside a stop cascade
    (C5; against the engine before that fix this module failed 195 of its
    310 tests), and a leg crossing its own sibling (X44). Guard that the
    generator still gets to both."""
    cascade_pulls = crosses = 0
    for seed in range(60):
        (tmp_path / str(seed)).mkdir()
        engine, pub = engine_with(monkeypatch, tmp_path / str(seed))
        cascade_pulls += _drive(engine, pub, seed)[1]
        (tmp_path / f"x{seed}").mkdir()
        engine, pub = engine_with(monkeypatch, tmp_path / f"x{seed}")
        crosses += _drive(engine, pub, seed, crossing=True)[2]
    assert cascade_pulls >= 10, cascade_pulls  # 20 at the time of writing
    assert crosses >= 10, crosses  # 19 at the time of writing


# ----------------------------------------- X44: legs that cross each other


def leg_trades(pub: Any, leg: str) -> list[dict[str, Any]]:
    return [
        p
        for t, p in map(decode, pub.sent)
        if t == "trade.executed" and leg in (p["buy_order_id"], p["sell_order_id"])
    ]


def pulled(pub: Any) -> list[tuple[str, str]]:
    return [
        (p["cancelled_order_id"], p["reason"])
        for t, p in map(decode, pub.sent)
        if t.startswith("oco.cancelled.")
    ]


def test_a_triggered_stop_limit_leg_pulls_the_sibling_it_would_cross(
    monkeypatch, tmp_path
) -> None:
    """The SELL stop-limit leg triggers into a limit at 96 that would cross
    its own BUY limit sibling at 96. The sibling is pulled by the OCO rule;
    with no other bid left, the triggered leg rests."""
    engine, pub = engine_with(monkeypatch, tmp_path)
    limit(engine, "GW04", Side.BUY, 5, 97.5)
    stop_leg, limit_leg = oco(
        engine,
        "GW01",
        10,
        {"side": "SELL", "order_type": "STOP_LIMIT", "stop_price_ticks": 9800, "price_ticks": 9600},  # fmt: skip
        {"side": "BUY", "order_type": "LIMIT", "price_ticks": 9600},
    )
    new_order(engine, side=Side.SELL, order_type=OrderType.MARKET, qty=5, gateway_id="GW02")  # fmt: skip

    assert leg_trades(pub, stop_leg) == leg_trades(pub, limit_leg) == []
    assert pulled(pub) == [(limit_leg, f"OCO sibling {stop_leg[:8]} crossed it")]
    book = engine.books[SYMBOL]
    assert book.get_order(limit_leg) is None
    assert book.get_order(stop_leg) is not None  # rests at 96 as a plain order
    assert ("GW01", "OCO1") not in engine._oco_groups
    assert oco_stream_violations(engine, pub, (stop_leg, limit_leg)) == []


def test_a_stop_leg_sweeps_past_its_sibling_to_other_liquidity(
    monkeypatch, tmp_path
) -> None:
    """The soak run's seed-13 shape: the SELL stop leg becomes a market sell
    whose best bid is its own BUY limit sibling. The sibling is pulled; the
    stop leg fills from GW04's bid behind it."""
    engine, pub = engine_with(monkeypatch, tmp_path)
    limit(engine, "GW04", Side.BUY, 20, 99.0)
    limit(engine, "GW04", Side.BUY, 2, 100.0)
    limit_leg, stop_leg = oco(
        engine,
        "GW01",
        10,
        {"side": "BUY", "order_type": "LIMIT", "price_ticks": 9950},
        {"side": "SELL", "order_type": "STOP", "stop_price_ticks": 10000},
    )
    pub.sent.clear()
    new_order(engine, side=Side.SELL, order_type=OrderType.MARKET, qty=2, gateway_id="GW02")  # fmt: skip

    assert [(t["price"], t["quantity"]) for t in leg_trades(pub, stop_leg)] == [(99.0, 10)]  # fmt: skip
    assert leg_trades(pub, limit_leg) == []
    assert ends(pub, (limit_leg, stop_leg)) == [
        ("order.fill", "L2"),
        ("oco.cancelled", "L1"),
    ]
    assert oco_stream_violations(engine, pub, (limit_leg, stop_leg)) == []


def test_a_leg_entering_across_its_sibling_pulls_it(monkeypatch, tmp_path) -> None:
    """Leg 2 is posted after leg 1: a SELL limit at 100 against its own BUY
    limit at 101 pulls leg 1 and rests (nothing else to trade with)."""
    engine, pub = engine_with(monkeypatch, tmp_path)
    buy_leg, sell_leg = oco(
        engine,
        "GW01",
        10,
        {"side": "BUY", "order_type": "LIMIT", "price_ticks": 10100},
        {"side": "SELL", "order_type": "LIMIT", "price_ticks": 10000},
    )
    assert leg_trades(pub, buy_leg) == []
    assert pulled(pub) == [(buy_leg, f"OCO sibling {sell_leg[:8]} crossed it")]
    assert engine.books[SYMBOL].get_order(sell_leg) is not None
    assert oco_stream_violations(engine, pub, (buy_leg, sell_leg)) == []


@pytest.mark.parametrize("other_bid", [10, 5])
def test_a_fok_leg_never_counts_its_sibling(monkeypatch, tmp_path, other_bid) -> None:
    """The FOK's pre-check must not count its own sibling, which the sweep
    pulls instead of trading with: with 10 other shares it fills in full,
    with 5 it is killed without a partial fill."""
    engine, pub = engine_with(monkeypatch, tmp_path)
    limit(engine, "GW04", Side.BUY, other_bid, 100.0)
    engine._handle_oco_order(
        {
            "oco_id": "OCO1",
            "gateway_id": "GW01",
            "symbol": SYMBOL,
            "quantity": 10,
            "tif": "DAY",
            "tick_decimals": 2,
            "leg1": {"side": "BUY", "order_type": "LIMIT", "price_ticks": 10050},
            "leg2": {"side": "SELL", "order_type": "FOK", "price_ticks": 10000},
        }
    )
    (ack,) = [p for t, p in map(decode, pub.sent) if t == "oco.ack.GW01"]
    assert ack["accepted"], ack
    legs = (ack["order_id_1"], ack["order_id_2"])
    fok_fills = [q for t, q in map(decode, pub.sent) if t == "order.fill.GW01" and q["order_id"] == legs[1]]  # fmt: skip
    if other_bid == 10:
        assert [f["fill_qty"] for f in fok_fills] == [10]
    else:
        assert fok_fills == []
    assert leg_trades(pub, legs[0]) == []
    assert oco_stream_violations(engine, pub, legs) == []


def test_a_bare_book_cancels_a_crossed_sibling_itself() -> None:
    """Without the engine's callback the book still never lets two legs of
    one pair trade: it cancels the resting one and sweeps on."""
    from edumatcher.engine.order_book import OrderBook
    from edumatcher.models.order import Order, OrderStatus

    def make(side: Side, price: int, gw: str, oco_id: str | None) -> Order:
        o = Order.create(symbol=SYMBOL, side=side, order_type=OrderType.LIMIT, quantity=10, gateway_id=gw, price_ticks=price)  # fmt: skip
        o.oco_group_id = oco_id
        return o

    book = OrderBook(SYMBOL)
    sibling = make(Side.BUY, 10100, "GW01", "K")
    other = make(Side.BUY, 10000, "GW02", None)
    book.process(sibling, match=False)
    book.process(other, match=False)
    trades, _ = book.process(make(Side.SELL, 9900, "GW01", "K"))
    assert sibling.status is OrderStatus.CANCELLED
    assert [(t.buy_order_id, t.quantity) for t in trades] == [(other.id, 10)]
