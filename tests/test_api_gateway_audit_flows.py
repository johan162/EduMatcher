"""Counterparty flows and illustration frames: ``/flows`` and ``/frames``
(Audit GUI AG17, design §8, §9.11.1; §11.2 scenario 14).

Expectations come from the world's ``EXECUTIONS`` table and the
``/events`` records, never from what the routes print.
"""

from __future__ import annotations

from collections import Counter
from decimal import Decimal
from typing import Any

import pytest

from edumatcher.audit.service import session as audit_session
from tests import audit_gui_world as aw
from tests.audit_gui_world import World, build, make_audit_app
from tests.test_api_gateway_audit import _all_events, _get, _snapshot


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> World:
    return build(tmp_path_factory.mktemp("audit-world"))


@pytest.fixture(scope="module")
def app(base: World) -> Any:
    return make_audit_app(base)


@pytest.fixture(scope="module")
def sid(app: Any) -> str:
    return _snapshot(app)


def _read(app: Any, path: str) -> dict[str, Any]:
    status, body = _get(app, path)
    assert status == 200, body
    return body


def _pairs(body: dict[str, Any]) -> dict[tuple[str, str, str], dict[str, Any]]:
    return {(p["seller"], p["buyer"], p["symbol"]): p for p in body["pairs"]}


# --- /flows ---------------------------------------------------------------------


def test_flows_are_the_executions_seller_to_buyer(app: Any, sid: str) -> None:
    pairs = _pairs(_read(app, f"/flows?snapshot_id={sid}"))
    trades: Counter[tuple[str, str, str]] = Counter()
    volume: Counter[tuple[str, str, str]] = Counter()
    for e in aw.EXECUTIONS:
        trades[(e.seller, e.buyer, e.symbol)] += 1
        volume[(e.seller, e.buyer, e.symbol)] += e.qty
    assert {k: p["trades"] for k, p in pairs.items()} == dict(trades)
    assert {k: p["volume"] for k, p in pairs.items()} == dict(volume)
    # Scenario 14: each trade once, in one direction.
    assert sum(p["trades"] for p in pairs.values()) == len(aw.EXECUTIONS)


def test_each_pair_carries_its_share_of_both_sides(app: Any, sid: str) -> None:
    pairs = _pairs(_read(app, f"/flows?snapshot_id={sid}"))
    for (seller, buyer, symbol), p in pairs.items():
        sold = sum(
            e.qty for e in aw.EXECUTIONS if e.seller == seller and e.symbol == symbol
        )
        bought = sum(
            e.qty for e in aw.EXECUTIONS if e.buyer == buyer and e.symbol == symbol
        )
        assert p["seller_share"] == pytest.approx(p["volume"] / sold)
        assert p["buyer_share"] == pytest.approx(p["volume"] / bought)
        value = sum(e.qty * e.price_ticks for e in aw.EXECUTIONS if (e.seller, e.buyer, e.symbol) == (seller, buyer, symbol))  # fmt: skip
        assert p["value"]["ticks"] == value
        assert Decimal(p["value"]["money"]) == Decimal(value).scaleb(
            -aw.TICK_DECIMALS[symbol]
        )


def test_flows_per_bucket_add_up_to_the_window(app: Any, sid: str) -> None:
    body = _read(app, f"/flows?snapshot_id={sid}&symbol=BBB&bucket=10s")
    assert body["bucket"] == "10s" and body["buckets"]
    summed: Counter[tuple[str, str]] = Counter()
    for b in body["buckets"]:
        assert int(b["to_ns"]) - int(b["from_ns"]) <= 10_000_000_000
        for p in b["pairs"]:
            summed[(p["seller"], p["buyer"])] += p["volume"]
    assert dict(summed) == {
        (p["seller"], p["buyer"]): p["volume"] for p in body["pairs"]
    }
    assert all(p["symbol"] == "BBB" for p in body["pairs"])
    assert _get(app, f"/flows?snapshot_id={sid}&bucket=7s")[0] == 400
    assert (
        _get(app, f"/flows?snapshot_id={sid}&symbol=ZZZ")[1]["error"]["code"]
        == "UNKNOWN_ENTITY"
    )


# --- /frames --------------------------------------------------------------------


def _frames(app: Any, sid: str, extra: str) -> dict[str, Any]:
    return _read(app, f"/frames?snapshot_id={sid}{extra}")


def test_one_frame_per_canonical_trade_the_static_table_holds(
    app: Any, sid: str
) -> None:
    body = _frames(app, sid, "&kind=flow_ring&symbol=AAA")
    assert (body["source"], body["bucketed"]) == ("recorded", False)
    trades = [f for f in body["frames"] if f["event"] == "trade"]
    events = _all_events(app, sid, "&topic=trade.executed&symbol=AAA")
    assert [f["key"] for f in trades] == [e["key"] for e in events]
    assert [f["seq"] for f in body["frames"]] == list(range(len(body["frames"])))
    for f, e in zip(trades, events, strict=True):
        assert (f["seller"], f["buyer"], f["qty"]) == (e["fields"]["sell_gateway_id"], e["fields"]["buy_gateway_id"], e["fields"]["quantity"])  # fmt: skip


def test_the_ring_and_the_flows_agree_on_every_pair(app: Any, sid: str) -> None:
    """Scenario 14: one trade, one direction, the same count everywhere."""
    ring = Counter((f["seller"], f["buyer"]) for f in _frames(app, sid, "&kind=flow_ring&symbol=AAA")["frames"] if f["event"] == "trade")  # fmt: skip
    flows = {(p["seller"], p["buyer"]): p["trades"] for p in _read(app, f"/flows?snapshot_id={sid}&symbol=AAA")["pairs"]}  # fmt: skip
    assert dict(ring) == flows


def test_the_ring_carries_net_traded_in_window(app: Any, sid: str) -> None:
    frames = [f for f in _frames(app, sid, "&kind=flow_ring&symbol=AAA")["frames"] if f["event"] == "trade"]  # fmt: skip
    expected: Counter[str] = Counter()
    for e in aw.EXECUTIONS:
        if e.symbol == "AAA":
            expected[e.buyer] += e.qty
            expected[e.seller] -= e.qty
    assert frames[-1]["net"] == {g: n for g, n in expected.items()}


def test_the_sankey_ends_at_the_flows(app: Any, sid: str) -> None:
    frames = _frames(app, sid, "&kind=sankey&symbol=BBB")["frames"]
    last = [f for f in frames if f["event"] == "trade"][-1]
    flows = {(p["seller"], p["buyer"]): p["volume"] for p in _read(app, f"/flows?snapshot_id={sid}&symbol=BBB")["pairs"]}  # fmt: skip
    assert {(p["seller"], p["buyer"]): p["volume"] for p in last["pairs"]} == flows


def test_idle_spans_are_skipped_and_listed(app: Any, sid: str) -> None:
    body = _frames(app, sid, "&kind=flow_ring&symbol=AAA")
    times = [int(f["t_ns"]) for f in body["frames"] if f["event"] == "trade"]
    idle = [(a, b) for a, b in zip(times, times[1:], strict=False) if b - a > audit_session.FRAME_IDLE_NS]  # fmt: skip
    assert [(int(s["from_ns"]), int(s["to_ns"])) for s in body["skipped"]] == idle
    assert int(body["skipped_ns"]) == sum(b - a for a, b in idle)


def test_a_gap_freezes_the_playback(tmp_path: Any) -> None:
    world = build(tmp_path / "w", gap=True)
    app = make_audit_app(world)
    sid = _snapshot(app)
    heat = _read(app, f"/market/AAA/heatmap?snapshot_id={sid}")
    (gap,) = [m for m in heat["masks"] if m["kind"] == "gap"]
    frames = _frames(app, sid, "&kind=flow_ring&symbol=AAA")["frames"]
    (freeze,) = [f for f in frames if f["event"] == "gap"]
    assert (freeze["from_ns"], freeze["to_ns"], freeze["freeze"]) == (gap["from_ns"], gap["to_ns"], True)  # fmt: skip
    before = [int(f["t_ns"]) for f in frames[: freeze["seq"]] if f["event"] == "trade"]
    after = [int(f["t_ns"]) for f in frames[freeze["seq"] :] if f["event"] == "trade"]
    assert all(t <= int(gap["from_ns"]) for t in before) and all(
        t >= int(gap["to_ns"]) for t in after
    )


def test_over_the_budget_frames_are_bucketed_and_flagged(
    app: Any, sid: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    whole = _frames(app, sid, "&kind=flow_ring&symbol=BBB")
    trades = sum(f["event"] == "trade" for f in whole["frames"])
    assert trades > 3
    monkeypatch.setattr(audit_session, "FRAME_BUDGET", 3)
    body = _frames(app, sid, "&kind=flow_ring&symbol=BBB")
    assert (body["bucketed"], body["budget"]) == (True, 3)
    assert len(body["frames"]) <= 3
    assert all(f["event"] == "bucket" for f in body["frames"])
    assert sum(f["trades"] for f in body["frames"]) == trades
    assert body["frames"][-1]["net"] == [f for f in whole["frames"] if f["event"] == "trade"][-1]["net"]  # fmt: skip


def test_news_absorption_needs_the_two_clocks_aligned(
    app: Any, sid: str, tmp_path: Any
) -> None:
    status, err = _get(
        app, f"/frames?snapshot_id={sid}&kind=news_absorption&symbol=AAA"
    )
    assert (status, err["error"]["reason"]) == (409, "NOT_ATTACHED")
    world = build(tmp_path / "w", sim_context=True)
    sim = make_audit_app(world)
    ssid = _snapshot(sim)
    status, err = _get(
        sim, f"/frames?snapshot_id={ssid}&kind=news_absorption&symbol=AAA"
    )
    assert (status, err["error"]["code"], err["error"]["reason"]) == (409, "CAPABILITY_UNAVAILABLE", "CLOCK_OFFSET_UNKNOWN")  # fmt: skip


def test_frames_validate_their_arguments(app: Any, sid: str) -> None:
    assert (
        _get(app, f"/frames?snapshot_id={sid}&kind=queue_ladder&symbol=AAA")[0] == 400
    )
    assert _get(app, f"/frames?snapshot_id={sid}&kind=flow_ring")[0] == 400
    assert _get(app, f"/frames?snapshot_id={sid}&kind=flow_ring&symbol=ZZZ")[1]["error"]["code"] == "UNKNOWN_ENTITY"  # fmt: skip


def test_the_ring_carries_the_pair_flows_it_draws(
    app: Any, sid: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The ring's edges are the cumulative pair flows (AG19): its last frame
    equals /flows, per trade and per bucket alike."""
    flows = {(p["seller"], p["buyer"]): (p["trades"], p["volume"]) for p in _read(app, f"/flows?snapshot_id={sid}&symbol=BBB")["pairs"]}  # fmt: skip
    for budget in (audit_session.FRAME_BUDGET, 3):
        monkeypatch.setattr(audit_session, "FRAME_BUDGET", budget)
        last = _frames(app, sid, "&kind=flow_ring&symbol=BBB")["frames"][-1]
        assert {(p["seller"], p["buyer"]): (p["trades"], p["volume"]) for p in last["pairs"]} == flows  # fmt: skip
        assert last["net"]
