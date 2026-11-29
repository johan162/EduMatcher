"""The audit routes' typed filters, counts, ID lookup and ``reproduce``
blocks (Audit GUI AG10, design §8.1).

Driven through the whole ASGI stack over the recorded audit world;
expectations come from the world's tables (``EXECUTIONS``, ``LIVES``,
``PHASES``), not from what the routes print.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest

from edumatcher.audit.service import session as audit_session
from tests import audit_gui_world as aw
from tests.audit_gui_world import World, build, make_audit_app
from tests.test_api_gateway_audit import _V1, _all_events, _get, _snapshot


def _q(text: str) -> str:
    return "&q=" + quote(text, safe="")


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
def gap_world(tmp_path_factory: pytest.TempPathFactory) -> World:
    return build(tmp_path_factory.mktemp("audit-gap"), gap=True)


@pytest.fixture(scope="module")
def gap_app(gap_world: World) -> Any:
    return make_audit_app(gap_world)


@pytest.fixture(scope="module")
def gap_sid(gap_app: Any) -> str:
    return _snapshot(gap_app)


def _keys(rows: list[dict[str, Any]]) -> list[str]:
    return [r["key"] for r in rows]


# --- /events --------------------------------------------------------------------


def test_q_parses_to_chips_and_selects_what_the_parameters_select(
    app: Any, sid: str
) -> None:
    status, body = _get(
        app, f"/events?snapshot_id={sid}{_q('topic:order.  symbol:AAA')}"
    )
    assert status == 200, body
    assert body["filter"] == {
        "text": "symbol:AAA topic:order.",
        "clauses": [
            {"field": "symbol", "op": ":", "values": ["AAA"], "text": "symbol:AAA"},
            {"field": "topic", "op": ":", "values": ["order."], "text": "topic:order."},
        ],
    }
    by_q = _all_events(app, sid, _q("symbol:AAA topic:order."))
    by_params = _all_events(app, sid, "&symbol=AAA&topic=order.")
    assert by_q and _keys(by_q) == _keys(by_params)
    assert all(e["symbol"] == "AAA" and e["topic"].startswith("order.") for e in by_q)


def test_a_gateway_filter_finds_the_gateways_trades(app: Any, sid: str) -> None:
    """A trade names its gateways as buyer and seller, not as actor."""
    for gateway in aw.TRADING_GATEWAYS:
        rows = _all_events(app, sid, f"&topic=trade.executed&gateway={gateway}")
        expected = sum(gateway in (e.buyer, e.seller) for e in aw.EXECUTIONS)
        assert len(rows) == expected, gateway
    both = _all_events(app, sid, _q(f"topic:trade.executed gateway:{aw.T1},{aw.T3}"))
    assert len(both) == sum(
        bool({aw.T1, aw.T3} & {e.buyer, e.seller}) for e in aw.EXECUTIONS
    )


def test_time_and_run_bound_the_records(app: Any, sid: str) -> None:
    every = _all_events(app, sid)
    ns = sorted(int(e["receipt_ns"]) for e in every)
    lo, hi = ns[len(ns) // 4], ns[3 * len(ns) // 4]
    rows = _all_events(app, sid, _q(f"time>={lo} time<{hi}"))
    assert _keys(rows) == _keys([e for e in every if lo <= int(e["receipt_ns"]) < hi])
    run = every[0]["run"]
    assert len(_all_events(app, sid, _q(f"run:{run}"))) == len(every)
    assert _all_events(app, sid, _q(f"run:{run + 1}")) == []


@pytest.mark.parametrize(
    "text",
    [
        "symbol:\"AAA' OR '1'='1\"",
        "order:x')OR(1=1",
        "gateway:TRADER01'--",
        'topic:"\') OR 1=1 --"',
        'symbol:"x; DROP TABLE events; --"',
        "topic:%",  # a prefix is not a LIKE pattern
        "topic:_",
    ],
)
def test_values_reach_sql_only_as_bound_parameters(
    app: Any, sid: str, text: str
) -> None:
    before = len(_all_events(app, sid))
    status, body = _get(app, f"/events?snapshot_id={sid}{_q(text)}")
    assert (status, body["count"]) == (200, 0), body
    assert body["total"] == {"value": 0, "qualifier": "exact"}
    assert len(_all_events(app, sid)) == before


def test_totals_are_exact_or_a_lower_bound(
    app: Any, sid: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    every = _all_events(app, sid)
    status, body = _get(app, f"/events?snapshot_id={sid}&limit=10")
    assert (body["count"], body["total"]) == (10, {"value": len(every), "qualifier": "exact"})  # fmt: skip
    # The total is the filter's, not what is left after a cursor.
    status, second = _get(app, f"/events?snapshot_id={sid}&limit=10&after={body['next_cursor']}")  # fmt: skip
    assert second["total"] == body["total"]
    monkeypatch.setattr(audit_session, "COUNT_CAP", 25)
    status, capped = _get(app, f"/events?snapshot_id={sid}&limit=10")
    assert capped["total"] == {"value": 25, "qualifier": "lower_bound"}


def test_a_cursor_is_stable_and_bound_to_its_snapshot_and_filter(
    app: Any, sid: str
) -> None:
    pages: list[dict[str, Any]] = []
    after = ""
    while True:
        status, body = _get(app, f"/events?snapshot_id={sid}{_q('symbol:AAA')}&limit=7{after}")  # fmt: skip
        assert status == 200, body
        pages.append(body)
        if not body["has_more"]:
            break
        after = f"&after={body['next_cursor']}"
    assert len(pages) > 2
    assert _keys([e for p in pages for e in p["events"]]) == _keys(_all_events(app, sid, "&symbol=AAA"))  # fmt: skip
    cursor = pages[0]["next_cursor"]
    # The same cursor gives the same page again, under either spelling.
    for spelling in (_q("symbol:AAA"), "&symbol=AAA"):
        status, again = _get(app, f"/events?snapshot_id={sid}{spelling}&limit=7&after={cursor}")  # fmt: skip
        assert again["events"] == pages[1]["events"]
    for other in (_q("symbol:BBB"), "", "&symbol=AAA&topic=order."):
        status, err = _get(app, f"/events?snapshot_id={sid}{other}&limit=7&after={cursor}")  # fmt: skip
        assert (status, err["error"]["code"], err["error"]["field"]) == (400, "VALIDATION", "after")  # fmt: skip
    status, err = _get(app, f"/events?snapshot_id=s-00000000000000000000{_q('symbol:AAA')}&after={cursor}")  # fmt: skip
    assert status == 400 and err["error"]["field"] == "after"


# --- Errors ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("route", "text", "suggestions"),
    [
        ("/market/AAA/lifelines", "gatway:TRADER02", ["gateway"]),
        ("/events", "lifetime<1s", None),  # a lifelines field
        ("/findings", "severity>=fatal", ["error", "info", "warn"]),
        ("/market/AAA/lifelines", "end:filed", ["filled"]),
    ],
)
def test_an_unknown_field_or_value_is_400_with_suggestions(
    app: Any, sid: str, route: str, text: str, suggestions: list[str] | None
) -> None:
    status, err = _get(app, f"{route}?snapshot_id={sid}{_q(text)}")
    assert (status, err["error"]["code"], err["error"]["field"]) == (400, "VALIDATION", "q")  # fmt: skip
    assert err["error"]["clause"] == text
    assert err["error"]["term"] and err["error"]["term"] in text
    if suggestions is not None:
        assert sorted(err["error"]["suggestions"]) == suggestions
    else:
        assert err["error"]["suggestions"]


def test_a_parameter_and_q_naming_one_field_is_400(app: Any, sid: str) -> None:
    status, err = _get(app, f"/events?snapshot_id={sid}&symbol=AAA{_q('symbol:BBB')}")
    assert (status, err["error"]["code"]) == (400, "VALIDATION")


# --- /findings ------------------------------------------------------------------


def test_findings_take_the_grammar(gap_app: Any, gap_sid: str) -> None:
    status, every = _get(gap_app, f"/findings?snapshot_id={gap_sid}&limit=1000")
    rows = every["findings"]
    assert {f["severity"] for f in rows} >= {"info", "error"}
    cases = {
        "severity>=warn": lambda f: f["severity"] in ("warn", "error"),
        "lane:evidence": lambda f: f["lane"] == "evidence",
        "kind:order lane:consistency": lambda f: f["episode_kind"] == "order" and f["lane"] == "consistency",  # fmt: skip
        "code:ESEQ_GAP,TERMINAL_MISSING": lambda f: f["code"] in ("ESEQ_GAP", "TERMINAL_MISSING"),  # fmt: skip
        "origin:forensics": lambda f: f["origin"] == "forensics",
    }
    for text, keep in cases.items():
        status, body = _get(
            gap_app, f"/findings?snapshot_id={gap_sid}&limit=1000{_q(text)}"
        )
        assert status == 200, body
        assert body["findings"] == [f for f in rows if keep(f)], text
        assert body["total"] == {"value": len(body["findings"]), "qualifier": "exact"}
    # ?severity= is the same clause as severity>=.
    status, param = _get(
        gap_app, f"/findings?snapshot_id={gap_sid}&limit=1000&severity=warn"
    )
    assert param["filter"]["text"] == "severity>=warn"


# --- /market/{symbol}/lifelines -------------------------------------------------


def _lives(app: Any, sid: str, symbol: str, extra: str = "") -> dict[str, Any]:
    status, body = _get(app, f"/market/{symbol}/lifelines?snapshot_id={sid}{extra}")
    assert status == 200, body
    return body


def _ids(body: dict[str, Any]) -> set[str]:
    return {lf["order_id"] for lf in body["lifelines"]}


def test_lifelines_take_the_designs_filters(app: Any, sid: str, base: World) -> None:
    def named(keep: Any) -> set[str]:
        return {base.orders[n] for n, life in aw.LIVES.items() if keep(life)}

    owner = named(lambda f: f.symbol == "AAA" and f.end == "cancel.owner")
    body = _lives(app, sid, "AAA", _q("end:cancel.owner"))
    assert _ids(body) == owner
    assert body["total"] == {"value": len(owner), "qualifier": "exact"}
    t2 = named(lambda f: f.symbol == "AAA" and f.end == "cancel.owner" and f.gateway == aw.T2)  # fmt: skip
    assert _ids(_lives(app, sid, "AAA", _q(f"gateway:{aw.T2} end:cancel.owner"))) == t2
    assert (
        _ids(_lives(app, sid, "AAA", f"&gateway={aw.T2}{_q('end:cancel.owner')}")) == t2
    )
    buys = named(lambda f: f.symbol == "AAA" and f.gateway == aw.T3 and f.side == "BUY")
    assert _ids(_lives(app, sid, "AAA", _q(f"gateway:{aw.T3} side:buy"))) == buys


def test_lifetime_is_admission_to_end(app: Any, sid: str) -> None:
    every = _lives(app, sid, "AAA")["lifelines"]

    def lifetime(lf: dict[str, Any]) -> int | None:
        return None if lf["end_ns"] is None else int(lf["end_ns"]) - int(lf["start_ns"])

    ended = sorted(t for lf in every if (t := lifetime(lf)) is not None)
    cut = ended[len(ended) // 2]
    got = _lives(app, sid, "AAA", _q(f"lifetime<{cut}ns"))["lifelines"]
    assert got == [lf for lf in every if (t := lifetime(lf)) is not None and t < cut]
    # An order that never ended has no lifetime: no bound admits it.
    assert all(lf["end"] != "open" for lf in _lives(app, sid, "AAA", _q("lifetime>=0ns"))["lifelines"])  # fmt: skip


def test_phase_is_the_phase_at_admission(app: Any, sid: str) -> None:
    status, heat = _get(app, f"/market/AAA/heatmap?snapshot_id={sid}")
    spans = heat["phases"]
    every = _lives(app, sid, "AAA")["lifelines"]
    seen = 0
    for phase in aw.PHASES:
        got = _lives(app, sid, "AAA", _q(f"phase:{phase.lower()}"))["lifelines"]
        for lf in got:
            t = int(lf["start_ns"])
            assert any(
                s["phase"] == phase and int(s["from_ns"]) <= t < int(s["to_ns"])
                for s in spans
            ), (phase, lf["order_id"])
        seen += len(got)
    assert seen == len(every)


# --- Ids ------------------------------------------------------------------------


def test_an_ambiguous_prefix_lists_its_matches(
    app: Any, sid: str, base: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = sorted(base.orders.values())
    prefix = next(i[:1] for i in ids if sum(x.startswith(i[:1]) for x in ids) >= 2)
    status, err = _get(app, f"/stories/order/{prefix}?snapshot_id={sid}")
    assert (status, err["error"]["code"]) == (409, "AMBIGUOUS_ID"), err
    matches = err["error"]["matches"]
    assert matches == sorted(matches) and all(m.startswith(prefix) for m in matches)
    assert {i for i in ids if i.startswith(prefix)} <= set(matches)
    assert err["error"]["more"] is False
    monkeypatch.setattr(audit_session, "MAX_MATCHES", 1)
    status, err = _get(app, f"/stories/order/{prefix}?snapshot_id={sid}")
    assert (len(err["error"]["matches"]), err["error"]["more"]) == (1, True)
    # A unique prefix resolves, and the story names the id in full.
    full = base.orders["layer_1"]
    status, story = _get(app, f"/stories/order/{full[:12]}?snapshot_id={sid}")
    assert (status, story["entity_id"]) == (200, full)


# --- reproduce ------------------------------------------------------------------


def _routes(sid: str, base: World) -> list[str]:
    return [
        f"/events?snapshot_id={sid}&limit=5{_q('symbol:AAA topic:order.')}",
        f"/events?snapshot_id={sid}&gateway={aw.T2}&limit=3",
        f"/findings?snapshot_id={sid}&severity=info",
        f"/stories/order/{base.orders['layer_1'][:10]}?snapshot_id={sid}&depth=1",
        f"/market/AAA/heatmap?snapshot_id={sid}&bins=40",
        f"/market/AAA/lifelines?snapshot_id={sid}&gateway={aw.T2}{_q('end:cancel.owner')}",
    ]


def test_every_reproduce_block_reissued_returns_the_same_page(
    app: Any, sid: str, base: World
) -> None:
    for path in _routes(sid, base):
        status, body = _get(app, path)
        assert status == 200, (path, body)
        api = body["reproduce"]["api"]
        assert api["method"] == "GET" and api["url"].startswith(_V1), api
        status, again = _get(app, api["url"][len(_V1) :])
        assert (status, again) == (200, body), path
        if body.get("next_cursor"):
            status, page = _get(app, f"{path}&after={body['next_cursor']}")
            status, again = _get(app, page["reproduce"]["api"]["url"][len(_V1) :])
            assert again == page and "after=" in page["reproduce"]["api"]["url"]


def _run_cli(command: str, collection: Path, tmp_path: Path) -> Any:
    """Run a ``reproduce`` command line as an operator would, with
    ``AUDIT_COLLECTION`` set to the collection's directory."""
    env = {
        **os.environ,
        "AUDIT_COLLECTION": str(collection),
        "TMPDIR": str(tmp_path),
        "PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}",
    }
    done = subprocess.run(
        ["bash", "-c", command], env=env, capture_output=True, text=True, timeout=120
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_a_story_command_line_yields_the_same_episodes(
    app: Any, sid: str, base: World, tmp_path: Path
) -> None:
    status, story = _get(app, f"/stories/order/{base.orders['layer_1']}?snapshot_id={sid}&depth=1")  # fmt: skip
    cli = story["reproduce"]["cli"]
    assert cli["collection_id"] == "world" and "$AUDIT_COLLECTION" in cli["command"]
    assert str(base.data) not in json.dumps(story["reproduce"])
    out = _run_cli(cli["command"], base.data, tmp_path)
    episodes = {
        (o["kind"], o["anchor"]) for o in out["objects"] if o["type"] == "episode"
    }
    assert episodes == {(e["kind"], e["anchor"]) for e in story["episodes"]}
    # A run the command line cannot select: no command, and why.
    run = story["episodes"][0]["run"]
    status, pinned = _get(app, f"/stories/order/{base.orders['layer_1']}?snapshot_id={sid}&depth=1&run_id={run}")  # fmt: skip
    assert status == 200, pinned
    assert pinned["reproduce"]["cli"] is None and pinned["reproduce"]["cli_reason"]


def test_a_findings_command_line_yields_the_same_findings(
    gap_app: Any, gap_sid: str, gap_world: World, tmp_path: Path
) -> None:
    for text in ("", "severity>=warn", "kind:order"):
        status, body = _get(gap_app, f"/findings?snapshot_id={gap_sid}&limit=1000{_q(text) if text else ''}")  # fmt: skip
        cli = body["reproduce"]["cli"]
        assert cli is not None, (text, body["reproduce"])
        out = _run_cli(cli["command"], gap_world.data, tmp_path)
        assert sorted((o["code"], o["anchor"], o["receipt_ts"]) for o in out) == sorted(
            (f["code"], f["anchor"], f["receipt_ts"]) for f in body["findings"]
        ), text
    # A filter no command line can express: no command, and why.
    status, body = _get(
        gap_app, f"/findings?snapshot_id={gap_sid}{_q('lane:evidence')}"
    )
    assert (
        body["reproduce"]["cli"] is None and "lane" in body["reproduce"]["cli_reason"]
    )


def test_routes_without_a_command_line_say_why(app: Any, sid: str) -> None:
    for path in (
        f"/events?snapshot_id={sid}",
        f"/market/AAA/heatmap?snapshot_id={sid}",
        f"/market/AAA/lifelines?snapshot_id={sid}",
    ):
        status, body = _get(app, path)
        assert (
            body["reproduce"]["cli"] is None and body["reproduce"]["cli_reason"]
        ), path
