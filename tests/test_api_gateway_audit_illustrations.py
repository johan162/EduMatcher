"""Replay illustrations: the frame kinds of ``/frames`` (Audit GUI AG22,
design §9.11.2): queue ladder, layering, domino chain, momentum path,
corridor, auction curves, SMP collision and swimlane.

Every frame is a recorded event or a re-run observation; each kind's frames
are compared with the records they come from, a gap freezes each, and each
kind keeps its source rule.
"""

from __future__ import annotations

from typing import Any

import pytest

from edumatcher.audit.service import illustrations
from edumatcher.config_artifact import decode as decode_artifact
from tests import audit_gui_world as aw
from tests.audit_gui_world import World, build, make_audit_app, run_jobs
from tests.test_api_gateway_audit import _all_events, _get, _post, _snapshot

#: The opening call's sells at 100.00, in submission order (price-time).
CALL_SELLS = ("open_sell_1", "open_sell_2")


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> World:
    return build(tmp_path_factory.mktemp("audit-world"))


@pytest.fixture(scope="module")
def app(base: World) -> Any:
    return make_audit_app(base)


@pytest.fixture(scope="module")
def sid(app: Any) -> str:
    return _snapshot(app)


@pytest.fixture(scope="module")
def gapped(tmp_path_factory: pytest.TempPathFactory) -> tuple[World, Any, str]:
    world = build(tmp_path_factory.mktemp("gap"), gap=True)
    app = make_audit_app(world)
    return world, app, _snapshot(app)


def _frames(app: Any, sid: str, query: str) -> dict[str, Any]:
    status, body = _get(app, f"/frames?snapshot_id={sid}&{query}")
    assert status == 200, body
    return body


def _of(body: dict[str, Any], event: str) -> list[dict[str, Any]]:
    return [f for f in body["frames"] if f["event"] == event]


# --- every kind --------------------------------------------------------------


def _query(kind: str, world: World) -> str:
    return {
        "queue_ladder": "kind=queue_ladder&symbol=AAA",
        "layering": f"kind=layering&symbol=AAA&gateway={aw.T3}",
        "domino": "kind=domino&symbol=AAA",
        "momentum": f"kind=momentum&symbol=AAA&gateway={aw.T2}",
        "corridor": "kind=corridor&symbol=AAA",
        "auction": "kind=auction&symbol=AAA",
        "smp": "kind=smp&symbol=AAA",
        "swimlane": f"kind=swimlane&order={world.orders['burst_3']}",
    }[kind]


@pytest.mark.parametrize("kind", sorted(illustrations.KINDS))
def test_a_gap_freezes_every_illustration(gapped: tuple[World, Any, str], kind: str) -> None:  # fmt: skip
    world, app, sid = gapped
    heat = _get(app, f"/market/AAA/heatmap?snapshot_id={sid}")[1]
    (gap,) = [m for m in heat["masks"] if m["kind"] == "gap"]
    body = _frames(app, sid, _query(kind, world))
    assert body["source"] in ("recorded", "reproduced") and body["kind"] == kind
    (freeze,) = _of(body, "gap")
    assert (freeze["freeze"], freeze["from_ns"], freeze["to_ns"]) == (True, gap["from_ns"], gap["to_ns"])  # fmt: skip
    times = [int(f["t_ns"]) for f in body["frames"] if f.get("t_ns")]
    assert times == sorted(times)
    assert [f["seq"] for f in body["frames"]] == list(range(len(body["frames"])))


# --- queue ladder --------------------------------------------------------------


def test_the_recorded_ladder_has_level_bars_and_no_queue(app: Any, sid: str) -> None:
    body = _frames(app, sid, "kind=queue_ladder&symbol=AAA")
    assert body["source"] == "recorded"
    assert body["context"]["blocks"] is False
    assert body["context"]["reason"] == "QUEUE_ORDER_NOT_DETERMINABLE"
    books = [e for e in _all_events(app, sid, "&topic=book.AAA")]
    frames = _of(body, "book")
    assert [f["t_ns"] for f in frames] == [e["receipt_ns"] for e in books]
    first = frames[0]["state"]
    assert set(first) == {"bids", "asks"} and all("order_id" not in lv for lv in first["bids"] + first["asks"])  # fmt: skip


def test_the_reproduced_ladder_has_a_block_per_order_in_priority(
    app: Any, sid: str, base: World
) -> None:
    status, job = _post(app, "/jobs", {"kind": "queue", "snapshot_id": sid, "options": {"symbol": "AAA"}})  # fmt: skip
    assert status == 202, job
    run_jobs(app)
    body = _frames(app, sid, f"kind=queue_ladder&symbol=AAA&job={job['job_id']}")
    assert (body["source"], body["context"]["blocks"]) == ("reproduced", True)
    asks = [f["state"]["asks"] for f in _of(body, "book")]
    full = max(asks, key=lambda side: sum(lv["price_ticks"] == 10000 for lv in side))
    at_100 = [(b["order_id"], b["gateway"], b["qty"]) for b in full if b["price_ticks"] == 10000]  # fmt: skip
    assert at_100 == [(base.orders[n], aw.LIVES[n].gateway, aw.LIVES[n].qty) for n in CALL_SELLS]  # fmt: skip


def test_without_a_rerun_the_ladder_stays_level_bars(gapped: tuple[World, Any, str]) -> None:  # fmt: skip
    _, app, sid = gapped
    body = _frames(app, sid, "kind=queue_ladder&symbol=AAA")
    assert body["context"]["blocks"] is False
    assert "SEQUENCE_GAP" in body["context"]["detail"] or "sequence" in body["context"]["detail"]  # fmt: skip


# --- layering and momentum -------------------------------------------------------


def test_layering_follows_one_gateway_s_orders_against_the_book(app: Any, sid: str, base: World) -> None:  # fmt: skip
    body = _frames(app, sid, f"kind=layering&symbol=AAA&gateway={aw.T2}")
    layers = {base.orders[f"layer_{i}"] for i in (1, 2, 3)}
    most = max((f["state"]["mine"] for f in body["frames"] if f.get("state")), key=len)
    assert layers <= {o["order_id"] for o in most}
    # Everyone else's orders are not singled out: only the levels.
    assert all(o["gateway"] == aw.T2 for f in body["frames"] if f.get("state") for o in f["state"]["mine"])  # fmt: skip
    trades = _of(body, "trade")
    assert len(trades) == sum(e.symbol == "AAA" for e in aw.EXECUTIONS)


def test_momentum_is_the_price_path_with_its_aggressors(app: Any, sid: str) -> None:
    body = _frames(app, sid, f"kind=momentum&symbol=AAA&gateway={aw.T2}")
    recorded = _all_events(app, sid, "&topic=trade.executed&symbol=AAA")
    trades = _of(body, "trade")
    assert [f["key"] for f in trades] == [e["key"] for e in recorded]
    assert [f["state"]["aggressor"] for f in trades] == [e["fields"].get("aggressor_side") for e in recorded]  # fmt: skip


# --- domino chain ----------------------------------------------------------------


def test_the_domino_chain_links_each_stop_to_the_trade_that_fired_it(app: Any, sid: str) -> None:  # fmt: skip
    body = _frames(app, sid, "kind=domino&symbol=AAA")
    fired = _all_events(app, sid, "&topic=order.triggered&symbol=AAA")
    triggers = _of(body, "trigger")
    assert [f["key"] for f in triggers] == [e["key"] for e in fired] and triggers
    trade_keys = {f["state"]["trade_id"]: f["key"] for f in _of(body, "trade")}
    for f, e in zip(triggers, fired, strict=True):
        link = f["state"]["link"]
        assert link["confidence"] == "RECORDED"
        assert link["from_key"] == trade_keys[e["fields"]["trigger_trade_id"]]


def test_a_trigger_without_its_trade_id_is_linked_heuristically() -> None:
    rows = [
        {"key": "k1", "receipt_ns": "10", "topic": "trade.executed", "kind": "trade.executed", "fields": {"id": "t1", "price_ticks": 100, "quantity": 5}},  # fmt: skip
        {"key": "k2", "receipt_ns": "11", "topic": "order.triggered.GW", "kind": "order.triggered", "fields": {"order_id": "o", "stop_price_ticks": 100}},  # fmt: skip
    ]
    frames = illustrations.domino(rows)
    (trigger,) = [f for f in frames if f["event"] == "trigger"]
    assert trigger["state"]["link"] == {"from_key": "k1", "confidence": "HEURISTIC"}


# --- corridor --------------------------------------------------------------------


def test_the_corridor_takes_its_thresholds_from_the_recorded_configuration(app: Any, sid: str) -> None:  # fmt: skip
    body = _frames(app, sid, "kind=corridor&symbol=AAA")
    (startup,) = [e for e in _all_events(app, sid, "&topic=system.startup") if e["topic"] == "system.startup"]  # fmt: skip
    engine = decode_artifact(startup["fields"]["config"]).engine
    cfg = body["context"]["config"]
    assert cfg["source"] == "recorded configuration"
    assert (cfg["enforce_circuit_breakers"], cfg["enforce_collars"]) == (engine.enforce_circuit_breakers, engine.enforce_collars)  # fmt: skip
    cb = engine.symbols["AAA"].circuit_breaker
    assert cfg["levels"] == ([{"name": lv.name, "price_shift_pct": lv.price_shift_pct, "halt_duration_ns": None if lv.halt_duration_ns is None else str(lv.halt_duration_ns)} for lv in cb.levels] if cb else [])  # fmt: skip
    halts = _all_events(app, sid, "&topic=circuit_breaker.halt.AAA")
    assert len(_of(body, "halted")) == len(halts)
    assert len(_of(body, "trade")) == sum(e.symbol == "AAA" for e in aw.EXECUTIONS)


# --- auction curves --------------------------------------------------------------


def test_the_auction_shows_the_call_s_book_its_indicatives_and_the_uncross(app: Any, sid: str) -> None:  # fmt: skip
    body = _frames(app, sid, "kind=auction&symbol=AAA")
    indicatives = _all_events(app, sid, "&topic=auction.indicative.AAA")
    results = _all_events(app, sid, "&topic=auction.result.AAA")
    assert [f["key"] for f in _of(body, "indicative")] == [
        e["key"] for e in indicatives
    ]
    assert [f["key"] for f in _of(body, "uncross")] == [e["key"] for e in results]
    opening = _of(body, "uncross")[0]["state"]
    assert (opening["price_ticks"], opening["volume"]) == (10000, 100)
    assert body["context"]["curves"] is True


def test_without_the_call_s_book_only_the_indicative_price_is_drawn() -> None:
    rows = [
        {"key": "k1", "receipt_ns": "10", "topic": "auction.indicative.AAA", "kind": "auction.indicative", "fields": {"eq_price_ticks": 100, "eq_qty": 5, "imbalance_qty": 0}},  # fmt: skip
    ]
    frames, context = illustrations.auction(rows, observations=[])
    assert [f["event"] for f in frames] == ["indicative"]
    assert context["curves"] is False and "indicative" in context["reason"]


# --- SMP collision ---------------------------------------------------------------


def test_smp_shows_the_resting_order_the_incoming_one_and_the_policy(app: Any, sid: str, base: World) -> None:  # fmt: skip
    body = _frames(app, sid, "kind=smp&symbol=AAA")
    (smp,) = _of(body, "smp")
    assert smp["state"]["cancelled"] == base.orders["smp_sell"]
    assert smp["state"]["reason"] == "SELF_MATCH_PREVENTED"
    (incoming,) = _of(body, "incoming")
    assert incoming["state"]["order_id"] == base.orders["smp_sell"]
    (resting,) = _of(body, "resting")
    assert base.orders["stop_bid"] in {
        o["order_id"] for o in resting["state"]["orders"]
    }
    assert body["context"]["policies"][aw.T1] == "CANCEL_AGGRESSOR"


# --- swimlane --------------------------------------------------------------------


def test_the_swimlane_is_the_order_s_records_and_never_mixes_clocks(app: Any, sid: str, base: World) -> None:  # fmt: skip
    order = base.orders["layer_1"]
    body = _frames(app, sid, f"kind=swimlane&order={order}")
    records = _all_events(app, sid, f"&order_id={order}")
    messages = _of(body, "message")
    assert [f["key"] for f in messages] == [e["key"] for e in records]
    lanes = set(body["context"]["lanes"])
    for f in messages:
        s = f["state"]
        assert s["from_lane"] in lanes and s["to_lane"] in lanes
        # A delta is on one clock: the same clock's stamps, never two clocks'.
        for d in s["deltas"]:
            clock = d["clock"] + "_ns"
            assert clock in s["clocks"]
            prev = next(m for m in messages if m["key"] == d["since_key"])
            assert int(d["delta_ns"]) == int(s["clocks"][clock]) - int(prev["state"]["clocks"][clock])  # fmt: skip
    assert "latency" not in str(body)


def test_a_missing_message_shows_as_a_gap_with_its_finding(gapped: tuple[World, Any, str]) -> None:  # fmt: skip
    world, app, sid = gapped
    body = _frames(app, sid, f"kind=swimlane&order={world.orders['burst_2']}")
    codes = {f["state"]["code"] for f in _of(body, "missing")}
    assert codes and all(c.isupper() for c in codes)


# --- validation ------------------------------------------------------------------


@pytest.mark.parametrize(
    "query",
    ["kind=layering&symbol=AAA", "kind=swimlane", "kind=domino", "kind=queue_ladder&symbol=AAA&job=j-nope"],  # fmt: skip
)
def test_each_kind_names_what_it_needs(app: Any, sid: str, query: str) -> None:
    status, _ = _get(app, f"/frames?snapshot_id={sid}&{query}")
    assert status in (400, 404)


def test_a_window_past_the_record_cap_is_refused_not_cut(
    app: Any, sid: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from edumatcher.audit.service import session as audit_session

    monkeypatch.setattr(audit_session, "ILLUSTRATION_RECORDS", 3)
    status, body = _get(app, f"/frames?snapshot_id={sid}&kind=momentum&symbol=AAA&gateway={aw.T2}")  # fmt: skip
    assert status == 400 and "narrow the window" in body["error"]["message"]
