"""The reads behind the Overview and Participants workspaces (Audit GUI
AG18, design §9.2, §9.5): the activity strip (``/activity``), the order
outcome funnel (``/participants``) and the per-gateway roles of a symbol's
flows (``/flows``).

Expectations come from the world's tables (``LIVES``, ``EXECUTIONS``,
``OWNER_CANCELS``, ``SYSTEM_CANCELS``) and the ``/events`` records, never
from what the routes print.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

import pytest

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


@pytest.fixture(scope="module")
def rejected(tmp_path_factory: pytest.TempPathFactory) -> tuple[World, Any, str]:
    world = build(tmp_path_factory.mktemp("reject"), reject=True)
    app = make_audit_app(world)
    return world, app, _snapshot(app)


def _read(app: Any, path: str) -> dict[str, Any]:
    status, body = _get(app, path)
    assert status == 200, body
    return body


def _totals(body: dict[str, Any]) -> dict[str, int]:
    layers = ("orders", "executions", "owner_cancels", "system_cancels", "rejects")
    return {k: sum(b[k] for b in body["bins"]) for k in layers}


# --- /activity --------------------------------------------------------------


def test_the_strip_counts_each_layer_once(app: Any, sid: str) -> None:
    body = _read(app, f"/activity?snapshot_id={sid}&bins=40")
    assert len(body["bins"]) == 40
    assert _totals(body) == {
        "orders": len(aw.LIVES) + 10,  # and MM01's ten quote legs
        "executions": len(aw.EXECUTIONS),
        "owner_cancels": sum(aw.OWNER_CANCELS.values()),
        "system_cancels": sum(aw.SYSTEM_CANCELS.values()),
        "rejects": 0,
    }
    # The bins tile the window, end to end.
    edges = [(int(b["from_ns"]), int(b["to_ns"])) for b in body["bins"]]
    assert edges[0][0] == int(body["from_ns"]) and edges[-1][1] == int(body["to_ns"])
    assert all(a[1] == b[0] for a, b in zip(edges, edges[1:], strict=False))


def test_the_strip_carries_phases_and_masks(app: Any, sid: str) -> None:
    body = _read(app, f"/activity?snapshot_id={sid}&symbol=AAA")
    # The run starts CLOSED (its STARTUP checkpoint), then the day's phases.
    assert [p["phase"] for p in body["phases"]] == ["CLOSED", *aw.PHASES]
    (halt,) = [m for m in body["masks"] if m["kind"] == "halt"]
    heat = _read(app, f"/market/AAA/heatmap?snapshot_id={sid}")
    assert [(m["kind"], m["from_ns"], m["to_ns"]) for m in heat["masks"]] == [(halt["kind"], halt["from_ns"], halt["to_ns"])]  # fmt: skip
    # Every symbol: no symbol's halt is market-wide.
    assert _read(app, f"/activity?snapshot_id={sid}")["masks"] == []


def test_a_symbol_strip_counts_that_symbol(app: Any, sid: str) -> None:
    body = _read(app, f"/activity?snapshot_id={sid}&symbol=BBB")
    assert _totals(body)["executions"] == sum(e.symbol == "BBB" for e in aw.EXECUTIONS)
    assert _totals(body)["orders"] == sum(life.symbol == "BBB" for life in aw.LIVES.values())  # fmt: skip


def test_the_strip_shows_the_gap(tmp_path: Any) -> None:
    world = build(tmp_path / "w", gap=True)
    app = make_audit_app(world)
    sid = _snapshot(app)
    (gap,) = _read(app, f"/activity?snapshot_id={sid}")["masks"]
    heat = _read(app, f"/market/AAA/heatmap?snapshot_id={sid}")
    assert (gap["kind"], gap["from_ns"], gap["to_ns"]) == next((m["kind"], m["from_ns"], m["to_ns"]) for m in heat["masks"] if m["kind"] == "gap")  # fmt: skip


def test_news_markers_need_a_measured_clock_offset(app: Any, sid: str, tmp_path: Any) -> None:  # fmt: skip
    assert _read(app, f"/activity?snapshot_id={sid}")["news"] == {"available": False, "reason": "NOT_ATTACHED"}  # fmt: skip
    world = build(tmp_path / "w", sim_context=True)
    sim = make_audit_app(world)
    news = _read(sim, f"/activity?snapshot_id={_snapshot(sim)}")["news"]
    assert news == {"available": False, "reason": "CLOCK_OFFSET_UNKNOWN"}


def test_a_rejected_entry_is_on_the_strip(rejected: tuple[World, Any, str]) -> None:
    world, app, sid = rejected
    body = _read(app, f"/activity?snapshot_id={sid}&symbol=AAA")
    (hit,) = [b for b in body["bins"] if b["rejects"]]
    assert hit["rejects"] == 1
    assert int(hit["from_ns"]) <= world.marks["late_order"] <= int(hit["to_ns"])


def test_the_strip_validates(app: Any, sid: str) -> None:
    assert _get(app, f"/activity?snapshot_id={sid}&bins=1")[0] == 400
    assert _get(app, f"/activity?snapshot_id={sid}&bins=100000")[0] == 400
    assert _get(app, f"/activity?snapshot_id={sid}&symbol=ZZZ")[1]["error"]["code"] == "UNKNOWN_ENTITY"  # fmt: skip


# --- the outcome funnel -----------------------------------------------------


def _expected_ends(gateway: str) -> dict[tuple[str, str | None], tuple[int, int]]:
    out: Counter[tuple[str, str | None]] = Counter()
    partial: Counter[tuple[str, str | None]] = Counter()
    for life in aw.LIVES.values():
        if life.gateway != gateway:
            continue
        end, _, reason = life.end.partition(":")
        key = (end, reason or None)
        out[key] += 1
        partial[key] += 0 < life.filled < life.qty
    return {k: (n, partial[k]) for k, n in out.items()}


def test_the_funnel_follows_every_admitted_order_to_its_end(app: Any, sid: str) -> None:  # fmt: skip
    rows = {p["gateway"]: p for p in _read(app, f"/participants?snapshot_id={sid}")["participants"]}  # fmt: skip
    for gateway in (aw.T1, aw.T2, aw.T3):
        funnel = rows[gateway]["outcomes"]
        ends = {(e["end"], e["reason"]): (e["orders"], e["partially_filled"]) for e in funnel["ends"] if e["orders"]}  # fmt: skip
        assert ends == _expected_ends(gateway)
        admitted = sum(life.gateway == gateway for life in aw.LIVES.values())
        assert (
            funnel["admitted"] == admitted == sum(e["orders"] for e in funnel["ends"])
        )
        assert (funnel["rejected"], funnel["submitted"]) == (0, admitted)
    # Quote legs are not orders a gateway submitted: they stay out of it.
    assert rows[aw.MM]["outcomes"]["admitted"] == 0


def test_a_rejected_entry_is_counted_with_its_reason(rejected: tuple[World, Any, str]) -> None:  # fmt: skip
    _, app, sid = rejected
    funnel = _read(app, f"/participants/{aw.T2}?snapshot_id={sid}")["participant"]["outcomes"]  # fmt: skip
    assert (funnel["rejected"], funnel["reject_reasons"]) == (1, {"MARKET_CLOSED": 1})
    assert funnel["submitted"] == funnel["admitted"] + 1


# --- per-gateway roles in a symbol's flows ----------------------------------


def test_each_gateway_s_role_in_a_symbol(app: Any, sid: str) -> None:
    body = _read(app, f"/flows?snapshot_id={sid}&symbol=AAA")
    rows = {r["gateway"]: r for r in body["gateways"]}
    expected: dict[str, Counter[str]] = {}
    total = 0
    for e in _all_events(app, sid, "&topic=trade.executed&symbol=AAA"):
        f = e["fields"]
        qty, side = f["quantity"], f.get("aggressor_side")
        total += qty
        buyer, seller = f["buy_gateway_id"], f["sell_gateway_id"]
        for gw, mine in ((buyer, "BUY"), (seller, "SELL")):
            c = expected.setdefault(gw, Counter())
            c["bought" if mine == "BUY" else "sold"] += qty
            c["auction" if side not in ("BUY", "SELL") else "taker" if side == mine else "maker"] += qty  # fmt: skip
    for gw, c in expected.items():
        r = rows[gw]
        assert (r["bought"], r["sold"]) == (c["bought"], c["sold"])
        assert (r["maker"], r["taker"], r["auction"]) == (c["maker"], c["taker"], c["auction"])  # fmt: skip
        assert r["volume_share"] == pytest.approx((c["bought"] + c["sold"]) / (2 * total))  # fmt: skip
    assert sum(r["auction"] for r in rows.values()) > 0


# --- findings scoped to a symbol or a gateway ---------------------------------


def test_findings_are_scoped_by_their_episode_s_symbol_and_gateway(app: Any, sid: str) -> None:  # fmt: skip
    every = _read(app, f"/findings?snapshot_id={sid}&limit=1000")["findings"]
    symbols = {f["symbol"] for f in every if f.get("symbol")}
    gateways = {f["gateway"] for f in every if f.get("gateway")}
    assert symbols and gateways
    for field, values in (("symbol", symbols), ("gateway", gateways)):
        for value in values:
            rows = _read(app, f"/findings?snapshot_id={sid}&limit=1000&q={field}:{value}")["findings"]  # fmt: skip
            # A finding with no symbol (gateway) is not in any symbol's scope.
            assert [r["pos"] for r in rows] == [f["pos"] for f in every if f.get(field) == value]  # fmt: skip
