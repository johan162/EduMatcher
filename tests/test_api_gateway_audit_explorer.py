"""Explorer: episodes, raw scope, the causal graph and Pivot (Audit GUI
AG12, design §9.3, §8 ``/episodes``, ``/graph``, ``/analyze``; §11.2
scenario 3).

Expectations come from the world's tables (``LIVES``, ``OWNER_CANCELS``)
and the script's phases, and from the replay's own index, never from what
the routes print.
"""

from __future__ import annotations

import asyncio
import re
from collections import Counter
from contextlib import closing
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest

from edumatcher.audit.replay import index as episode_index
from edumatcher.audit.replay import reader
from edumatcher.audit.service import session as audit_session
from tests import audit_gui_world as aw
from tests.api_gateway_harness import call
from tests.audit_gui_world import World, build, make_audit_app
from tests.test_api_gateway_audit import _V1, _all_events, _get, _snapshot

#: Admitted in the opening and the closing auction (the script); every other
#: named order in continuous trading.
OPENING = {"open_buy", "open_sell_1", "open_sell_2", "bbb_open_buy", "bbb_open_sell"}
CLOSING = {"close_buy_1", "close_buy_2"}


def _phase(name: str) -> str:
    return "OPENING_AUCTION" if name in OPENING else "CLOSING_AUCTION" if name in CLOSING else "CONTINUOUS"  # fmt: skip


def _q(text: str) -> str:
    return "&q=" + quote(text, safe="")


def _post(app: Any, path: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    status, _h, reply = asyncio.run(
        call(app, "POST", f"{_V1}{path}", body=body, authorization=f"Bearer {aw.ADMIN_KEY}")  # fmt: skip
    )
    return status, reply


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> World:
    return build(tmp_path_factory.mktemp("audit-world"))


@pytest.fixture(scope="module")
def app(base: World) -> Any:
    return make_audit_app(base)


@pytest.fixture(scope="module")
def sid(app: Any) -> str:
    return _snapshot(app)


def _episodes(app: Any, sid: str, extra: str = "") -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    after = ""
    while True:
        status, body = _get(
            app, f"/episodes?snapshot_id={sid}&limit=1000{extra}{after}"
        )
        assert status == 200, body
        rows += body["episodes"]
        if not body["has_more"]:
            return rows
        after = f"&after={body['next_cursor']}"


def _index(app: Any, sid: str) -> list[Any]:
    gen = Path(app.state.audit.store) / "snapshots" / sid / "generations" / "1"
    with closing(episode_index.open_readonly(gen / "replay.db")) as conn:
        return reader.episodes_in_window(conn)


def _named(base: World, keep: Any) -> set[str]:
    return {base.orders[n] for n, life in aw.LIVES.items() if keep(n, life)}


# --- /episodes ------------------------------------------------------------------


def test_the_list_is_the_replays_episodes_in_its_own_kinds(app: Any, sid: str) -> None:
    rows = _episodes(app, sid)
    indexed = _index(app, sid)
    assert Counter(r["kind"] for r in rows) == Counter(e.kind for e in indexed)
    assert [r["id"] for r in rows] == [e.episode_id for e in sorted(indexed, key=lambda e: e.opened_sort_key)]  # fmt: skip
    status, page = _get(app, f"/episodes?snapshot_id={sid}&limit=5")
    assert page["total"] == {"value": len(rows), "qualifier": "exact"}
    first = page["episodes"][0]
    assert first["summary"] and first["opened"] and first["opened_ns"]
    # Every order episode carries its order's attributes; other kinds none.
    for r in rows:
        assert (r["phase"] is not None) is (r["kind"] == "order"), r


def test_episodes_take_the_grammar(app: Any, sid: str, base: World) -> None:
    def ids(text: str) -> set[str]:
        return {r["anchor"] for r in _episodes(app, sid, _q(text))}

    assert ids(f"kind:order gateway:{aw.T2}") == _named(base, lambda n, f: f.gateway == aw.T2)  # fmt: skip
    assert ids("kind:order end:cancel.owner") == _named(base, lambda n, f: f.end == "cancel.owner")  # fmt: skip
    assert ids("phase:opening_auction") == _named(base, lambda n, f: n in OPENING)
    assert ids("kind:order type:STOP") == {base.orders["stop_1"], base.orders["stop_2"]}
    assert base.orders["gtc_bid"] in ids("code:TERMINAL_MISSING")
    # A finding's lane-independent severity floor and link confidence.
    assert ids("severity>=info") >= {base.orders["gtc_bid"]}
    certain = _episodes(app, sid, _q("confidence<=CERTAIN"))
    assert certain and all(r["weakest_link"] in ("CERTAIN", "STRONG", "HEURISTIC", "NONE") for r in certain)  # fmt: skip


def test_a_narrow_window_shows_censoring_not_a_violation(
    app: Any, sid: str, base: World
) -> None:
    """Scenario 3: a window that cuts an order's beginning and end shows it
    as cut, with its recorded outcome and no finding the cut created."""
    (layer,) = [r for r in _episodes(app, sid, _q("kind:order")) if r["anchor"] == base.orders["layer_1"]]  # fmt: skip
    lo, hi = int(layer["opened_ns"]) + 1, int(layer["closed_ns"])
    rows = _episodes(app, sid, f"&from={lo}&to={hi}")
    (cut,) = [r for r in rows if r["id"] == layer["id"]]
    assert (cut["start_censored"], cut["end_censored"]) == (True, True)
    assert (
        cut["outcome"] == layer["outcome"] and cut["findings"] == layer["findings"] == 0
    )
    assert cut["worst"] is None
    # Only what overlaps the window is listed.
    for r in rows:
        assert int(r["opened_ns"]) < hi and (
            r["closed_ns"] is None or int(r["closed_ns"]) >= lo
        ), r
    whole = _episodes(app, sid)
    assert all(not r["start_censored"] for r in whole)


def test_the_raw_toggle_keeps_the_scope(app: Any, sid: str) -> None:
    rows = _episodes(app, sid, _q("kind:order"))
    lo, hi = int(rows[3]["opened_ns"]), int(rows[-3]["opened_ns"])
    status, body = _get(app, f"/episodes?snapshot_id={sid}&from={lo}&to={hi}{_q(f'kind:order gateway:{aw.T2} symbol:AAA')}")  # fmt: skip
    raw = body["raw"]
    assert raw["dropped"] == ["kind:order"]
    assert (
        raw["q"].startswith(f"gateway:{aw.T2} symbol:AAA time<")
        and "time>=" in raw["q"]
    )
    events = _all_events(app, sid, _q(raw["q"]))
    assert events
    for e in events:
        assert e["symbol"] == "AAA" and lo <= int(e["receipt_ns"]) < hi
    status, page = _get(app, f"/events?snapshot_id={sid}{_q(raw['q'])}")
    assert page["filter"]["text"] == raw["q"]


def test_episodes_page_stably(app: Any, sid: str) -> None:
    whole = [r["id"] for r in _episodes(app, sid)]
    got: list[int] = []
    after = ""
    while True:
        status, body = _get(app, f"/episodes?snapshot_id={sid}&limit=37{after}")
        got += [r["id"] for r in body["episodes"]]
        if not body["has_more"]:
            break
        after = f"&after={body['next_cursor']}"
    assert got == whole
    status, err = _get(app, f"/episodes?snapshot_id={sid}&limit=37{_q('kind:order')}{after or '&after=x'}")  # fmt: skip
    assert (status, err["error"]["field"]) == (400, "after")


def test_unknown_topics_and_enums_are_highlighted_not_dropped(tmp_path: Path) -> None:
    world = build(tmp_path / "w")
    lines = world.audit_log.read_text().splitlines(keepends=True)
    i = next(k for k, ln in enumerate(lines) if "] [order.cancelled." in ln)
    enum = re.sub(r'"cancel_reason": "[A-Z_]+"', '"cancel_reason": "MOONPHASE"', lines[i], count=1)  # fmt: skip
    unknown = re.sub(r" eseq=\d+", "", lines[i].replace("] [order.cancelled.", "] [order.vanished.", 1))  # fmt: skip
    lines[i : i + 1] = [enum, unknown]
    world.audit_log.write_text("".join(lines))
    app = make_audit_app(world)
    sid = _snapshot(app)
    flagged = {e["topic"]: e["flags"] for e in _all_events(app, sid) if e["flags"]}
    assert any(
        t.startswith("order.vanished.") and "UNKNOWN_TOPIC" in f
        for t, f in flagged.items()
    )
    assert any(
        t.startswith("order.cancelled.") and "UNKNOWN_ENUM" in f
        for t, f in flagged.items()
    )
    marked = [r for r in _episodes(app, sid) if r["unknown"]]
    assert {c for r in marked for c in r["unknown"]} == {
        "UNKNOWN_TOPIC",
        "UNKNOWN_ENUM",
    }


# --- /episodes/{id} -------------------------------------------------------------


def test_an_episode_has_its_own_records_and_findings(
    app: Any, sid: str, base: World
) -> None:
    (row,) = [r for r in _episodes(app, sid, _q("kind:order")) if r["anchor"] == base.orders["gtc_bid"]]  # fmt: skip
    status, body = _get(app, f"/episodes/{row['id']}?snapshot_id={sid}")
    assert status == 200, body
    assert body["episode"] == row
    topics = [e["topic"] for e in body["events"]]
    assert topics[0] == "order.new" and any(t.startswith("order.ack.") for t in topics)
    keys = {
        e["key"] for e in _all_events(app, sid, f"&order_id={base.orders['gtc_bid']}")
    }
    assert {e["key"] for e in body["events"]} <= keys
    assert [f["code"] for f in body["findings"]] == ["TERMINAL_MISSING"]
    assert body["findings"][0]["lane"] and body["findings"][0]["source"]["line"] > 0
    assert (
        _get(app, f"/episodes/999999?snapshot_id={sid}")[1]["error"]["code"]
        == "UNKNOWN_ENTITY"
    )


# --- /graph ---------------------------------------------------------------------


def _trade_root(app: Any, sid: str) -> int:
    return int(_episodes(app, sid, _q("kind:trade"))[0]["id"])


def test_the_graph_is_bounded_and_labels_inferred_links(app: Any, sid: str) -> None:
    root = _trade_root(app, sid)
    status, g = _get(app, f"/graph?snapshot_id={sid}&root={root}")
    assert status == 200, g
    assert g["depth"] == 1 and g["node_cap"] == 200
    levels = {n["id"]: n["level"] for n in g["nodes"]}
    assert levels[root] == 0 and set(levels.values()) <= {0, 1}
    for e in g["edges"]:
        assert e["from"] in levels and e["to"] in levels
        assert e["recorded"] is (e["confidence"] == "RECORDED")
    deeper = _get(app, f"/graph?snapshot_id={sid}&root={root}&depth=3")[1]
    assert (
        len(deeper["nodes"]) >= len(g["nodes"])
        and max(n["level"] for n in deeper["nodes"]) <= 3
    )
    assert _get(app, f"/graph?snapshot_id={sid}&root={root}&depth=4")[0] == 400
    assert (
        _get(app, f"/graph?snapshot_id={sid}&root=999999")[1]["error"]["code"]
        == "UNKNOWN_ENTITY"
    )


def test_recorded_links_only_hides_inferred_ones(app: Any, sid: str) -> None:
    roots = [r["id"] for r in _episodes(app, sid, _q("confidence<=CERTAIN"))]
    for root in roots:
        g = _get(app, f"/graph?snapshot_id={sid}&root={root}&depth=2")[1]
        if any(not e["recorded"] for e in g["edges"]):
            break
    else:
        pytest.fail("no graph with an inferred link")
    only = _get(
        app, f"/graph?snapshot_id={sid}&root={root}&depth=2&recorded_only=true"
    )[1]
    assert only["edges"] and all(e["recorded"] for e in only["edges"])
    assert {e["from"] for e in only["edges"]} | {e["to"] for e in only["edges"]} <= {n["id"] for n in only["nodes"]}  # fmt: skip


def test_the_node_cap_reports_what_it_left_out(
    app: Any, sid: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _trade_root(app, sid)
    whole = _get(app, f"/graph?snapshot_id={sid}&root={root}&depth=3")[1]
    assert len(whole["nodes"]) > 3
    monkeypatch.setattr(audit_session, "GRAPH_NODE_CAP", 3)
    capped = _get(app, f"/graph?snapshot_id={sid}&root={root}&depth=3")[1]
    assert len(capped["nodes"]) == 3 and capped["truncated"] is True
    assert (
        capped["omitted"] > 0
        and sum(n["more"] for n in capped["nodes"]) >= capped["omitted"]
    )


# --- /analyze -------------------------------------------------------------------


def test_owner_cancel_rate_by_gateway_and_phase_is_the_expectation_table(
    app: Any, sid: str, base: World
) -> None:
    status, body = _post(
        app,
        "/analyze",
        {"snapshot_id": sid, "measure": "owner_cancel_rate", "dimensions": ["gateway", "phase"]},  # fmt: skip
    )
    assert status == 200, body
    cells = {(c["keys"]["gateway"], c["keys"]["phase"]): c for c in body["cells"]}
    expected: Counter[tuple[str, str]] = Counter()
    cancels: Counter[tuple[str, str]] = Counter()
    for name, life in aw.LIVES.items():
        expected[(life.gateway, _phase(name))] += 1
        cancels[(life.gateway, _phase(name))] += life.end == "cancel.owner"
    for key, n in expected.items():
        c = cells[key]
        assert (c["numerator"], c["denominator"]) == (cancels[key], n), key
        assert c["value"] == pytest.approx(cancels[key] / n)
    assert sum(cancels.values()) == sum(aw.OWNER_CANCELS.values())
    # MM01's quote legs: replaced, halted and expired, never cancelled by it.
    mm = [c for k, c in cells.items() if k[0] == aw.MM]
    assert mm and all(c["numerator"] == 0 for c in mm)
    assert set(cells) - set(expected) == {k for k in cells if k[0] == aw.MM}
    assert (
        body["measure"]["id"] == "owner_cancel_rate" and body["measure"]["definition"]
    )


def test_every_cell_drills_to_its_rows(app: Any, sid: str) -> None:
    for measure in ("owner_cancel_rate", "orders", "median_lifetime"):
        status, body = _post(app, "/analyze", {"snapshot_id": sid, "measure": measure, "dimensions": ["gateway", "phase"]})  # fmt: skip
        for c in body["cells"]:
            rows = _episodes(app, sid, _q(c["drill"]["q"]))
            assert all(r["kind"] == "order" for r in rows)
            if measure == "median_lifetime":
                ended = sorted(int(r["lifetime_ns"]) for r in rows if r["lifetime_ns"] is not None)  # fmt: skip
                assert c["n"] == len(ended)
                if ended:
                    mid = len(ended) // 2
                    want = ended[mid] if len(ended) % 2 else (ended[mid - 1] + ended[mid]) // 2  # fmt: skip
                    assert c["value"] == want
            else:
                assert c["n"] == len(rows), c
            if measure == "owner_cancel_rate":
                assert c["numerator"] == sum(r["end"] == "cancel.owner" for r in rows)


def test_one_dimension_a_filter_and_a_window(app: Any, sid: str) -> None:
    status, body = _post(
        app,
        "/analyze",
        {"snapshot_id": sid, "measure": "orders", "dimensions": ["symbol"], "q": f"gateway:{aw.T1}"},  # fmt: skip
    )
    assert status == 200, body
    by = {c["keys"]["symbol"]: c["n"] for c in body["cells"]}
    assert by == Counter(f.symbol for f in aw.LIVES.values() if f.gateway == aw.T1)
    assert body["total"]["value"] == sum(by.values())


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"measure": "nonsense", "dimensions": ["gateway"]}, "measure"),
        (
            {"measure": "orders", "dimensions": ["gateway", "phase", "symbol"]},
            "dimensions",
        ),
        ({"measure": "orders", "dimensions": ["colour"]}, "dimensions.0"),
        ({"measure": "orders", "dimensions": ["gateway", "gateway"]}, "dimensions"),
        ({"measure": "orders", "dimensions": ["gateway"], "q": "kind:trade"}, "q"),
        (
            {"measure": "orders", "dimensions": ["gateway"], "q": "gateway:MM01"},
            "dimensions",
        ),
        ({"measure": "orders", "dimensions": ["gateway"], "sql": "1"}, "sql"),
    ],
)
def test_only_enumerated_measures_and_dimensions(
    app: Any, sid: str, body: dict[str, Any], field: str
) -> None:
    status, err = _post(app, "/analyze", {"snapshot_id": sid, **body})
    assert (status, err["error"]["code"]) == (400, "VALIDATION"), err
    assert err["error"]["field"] == field


def test_analyze_reproduces(app: Any, sid: str) -> None:
    request = {"snapshot_id": sid, "measure": "orders", "dimensions": ["gateway"]}
    status, body = _post(app, "/analyze", request)
    api = body["reproduce"]["api"]
    assert (api["method"], api["url"]) == ("POST", f"{_V1}/analyze")
    status, again = _post(app, "/analyze", api["body"])
    assert again == body


def test_a_pivot_window_given_as_decimal_strings_is_exact(app: Any, sid: str) -> None:
    """The GUI sends nanoseconds as strings (they exceed a JavaScript number):
    the window is read exactly, and it is the episodes window."""
    rows = _episodes(app, sid, _q("kind:order"))
    lo, hi = rows[5]["opened_ns"], rows[-5]["opened_ns"]
    status, body = _post(
        app,
        "/analyze",
        {"snapshot_id": sid, "measure": "orders", "dimensions": [], "from_ns": lo, "to_ns": hi},  # fmt: skip
    )
    assert status == 200, body
    (cell,) = body["cells"]
    # Every order episode of this world reached the book (46 of 46).
    assert cell["n"] == len(
        _episodes(app, sid, f"&from={lo}&to={hi}{_q('kind:order')}")
    )
    assert 0 < cell["n"] < len(rows)
    # The drill's window goes back as it came: strings, never a JSON number.
    assert (cell["drill"]["from_ns"], cell["drill"]["to_ns"]) == (lo, hi)
    status, err = _post(app, "/analyze", {"snapshot_id": sid, "measure": "orders", "dimensions": [], "from_ns": int(lo)})  # fmt: skip
    assert (status, err["error"]["field"]) == (400, "from_ns"), err
