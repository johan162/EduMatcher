"""The session debrief (Audit GUI AG24, design §9.8 debrief, §9.11.3
clips; journey 10.5): a ``debrief`` job's report, a per-gateway page that
pseudonymises every other gateway, teaching clips under the same rules.

Expectations come from the world's tables and marks.
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path
from typing import Any

import pytest

from edumatcher.audit.service import debrief
from edumatcher.audit.service.session import AuditService
from tests import audit_gui_world as aw
from tests.audit_gui_world import World, build, make_audit_app, run_jobs
from tests.test_api_gateway_audit import _all_events, _get, _post, _snapshot
from tests.test_api_gateway_audit_exports import _download

OTHERS = {aw.MM, aw.T1, aw.T3, aw.OPS}


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> World:
    return build(tmp_path_factory.mktemp("audit-world"))


@pytest.fixture
def app(base: World, tmp_path: Path) -> Any:
    application = make_audit_app(base)
    application.state.audit = AuditService(
        application.state.audit.collections.values(), tmp_path / "store"
    )
    return application


def _debrief(app: Any, sid: str, **options: Any) -> dict[str, Any]:
    status, job = _post(app, "/jobs", {"kind": "debrief", "snapshot_id": sid, "options": options})  # fmt: skip
    assert status == 202, job
    run_jobs(app)
    return _get(app, f"/jobs/{job['job_id']}")[1]


def _zip(app: Any, job: dict[str, Any]) -> zipfile.ZipFile:
    assert job["state"] == "succeeded", job
    status, data = _download(app, job["job_id"])
    assert status == 200
    return zipfile.ZipFile(io.BytesIO(data))


def _text(z: zipfile.ZipFile, name: str) -> str:
    return z.read(name).decode()


# --- the session report ---------------------------------------------------------


def test_the_session_report_has_its_sections(app: Any) -> None:
    sid = _snapshot(app)
    z = _zip(app, _debrief(app, sid))
    assert {"report.md", "report.html", "inventory.json"} <= set(z.namelist())
    md = _text(z, "report.md")
    for heading in ("## Session timeline", "## Market quality", "## Notable episodes", "## Gateways"):  # fmt: skip
        assert heading in md, heading
    for phase in aw.PHASES:
        assert phase in md
    for gw in aw.TRADING_GATEWAYS:
        assert f"### {gw}" in md
    html = _text(z, "report.html")
    assert html.startswith("<!doctype html>") and "<h2>Notable episodes</h2>" in html
    assert "<script" not in html


def test_notable_episodes_follow_the_documented_rules(app: Any, base: World) -> None:
    sid = _snapshot(app)
    z = _zip(app, _debrief(app, sid))
    notable = json.loads(z.read("notable.json"))
    rules = {n["rule"]: n for n in notable}
    assert set(rules) == set(debrief.RULES)
    # Largest move: the largest relative price change between two
    # consecutive executions of a symbol.
    best = None
    for symbol in ("AAA", "BBB"):
        prices = [e.price_ticks for e in aw.EXECUTIONS if e.symbol == symbol]
        for a, b in zip(prices, prices[1:], strict=False):
            move = abs(b - a) / a
            if best is None or move > best[0]:
                best = (move, symbol, a, b)
    assert best is not None
    move = rules["largest_move"]
    assert (move["symbol"], move["from_ticks"], move["to_ticks"]) == best[1:]
    # Longest halt: the operator's halt of AAA, from its halt record to its resume.
    halt = rules["longest_halt"]
    (start,) = _all_events(app, sid, "&topic=circuit_breaker.halt.AAA")
    (end,) = _all_events(app, sid, "&topic=circuit_breaker.resume.AAA")
    assert halt["symbol"] == "AAA"
    assert int(halt["duration_ns"]) == int(end["receipt_ns"]) - int(start["receipt_ns"])
    # Deepest stop cascade: the two stops one push fired.
    assert (rules["deepest_cascade"]["symbol"], rules["deepest_cascade"]["stops"]) == (
        "AAA",
        2,
    )
    for n in notable:
        assert n["link"].startswith("/market?") and "mode=replay" in n["link"] and f"symbol={n['symbol']}" in n["link"]  # fmt: skip
    md = _text(z, "report.md")
    for rule in debrief.RULES.values():
        assert rule in md  # the rule is stated with its result


# --- the per-gateway page -------------------------------------------------------


def test_a_gateway_page_pseudonymises_every_other_gateway(app: Any) -> None:
    sid = _snapshot(app)
    z = _zip(app, _debrief(app, sid, gateway=aw.T2, clips=True))
    names = z.namelist()
    assert "report.md" not in names  # only the student's own page
    page = _text(z, f"gateway-{aw.T2}.md") + _text(z, f"gateway-{aw.T2}.html")
    clips = "".join(_text(z, n) for n in names if n.startswith("clips/"))
    for text in (page, clips, json.dumps(json.loads(z.read("inventory.json")))):
        for other in OTHERS:
            assert other not in text, other
    assert aw.T2 in page
    # Stable aliases: one per other gateway, the same everywhere.
    aliases = set(re.findall(r"Counterparty \d+", page))
    assert aliases and aliases >= set(re.findall(r"Counterparty \d+", clips))
    assert len(aliases) <= len(OTHERS)
    # No reserve or refill data, no other gateway's records.
    for word in ("visible_qty", "reserve", "refill", "iceberg"):
        assert word not in page.lower()


def test_the_page_carries_the_gateway_s_figures(app: Any) -> None:
    sid = _snapshot(app)
    z = _zip(app, _debrief(app, sid, gateway=aw.T2))
    page = _text(z, f"gateway-{aw.T2}.md")
    for section in ("Order outcomes", "Maker and taker", "Net traded in window", "VWAP", "Findings by lane"):  # fmt: skip
        assert section in page, section
    bought_bbb = sum(
        e.qty for e in aw.EXECUTIONS if e.symbol == "BBB" and e.buyer == aw.T2
    )
    assert f"{bought_bbb:,}" in page


def test_the_true_value_only_when_enabled_for_a_finished_session(
    tmp_path: Path,
) -> None:
    world = build(tmp_path / "w", sim_context=True)
    app = make_audit_app(world)
    sid = _snapshot(app)
    without = _text(_zip(app, _debrief(app, sid, gateway=aw.T2)), f"gateway-{aw.T2}.md")
    assert "true value" not in without.lower()
    page = _text(_zip(app, _debrief(app, sid, gateway=aw.T2, true_value=True)), f"gateway-{aw.T2}.md")  # fmt: skip
    assert "Simulator true value" in page and "101" in page
    assert "simulator's clock" in page  # never placed on the engine's
    # Without simulator context there is nothing to include.
    base = build(tmp_path / "b")
    other = make_audit_app(base)
    job = _debrief(other, _snapshot(other), true_value=True)
    assert (job["state"], job["reason"]) == ("unavailable", "NOT_ATTACHED")


def test_a_session_still_running_is_not_finished() -> None:
    startup = {"topic": "system.startup", "receipt_ns": "10", "fields": {}}
    eod = {
        "topic": "system.book_checkpoint.AAA",
        "receipt_ns": "20",
        "fields": {"reason": "SHUTDOWN"},
    }
    later = {"topic": "system.startup", "receipt_ns": "30", "fields": {}}
    assert debrief.finished([startup, eod]) is True
    assert debrief.finished([startup, eod, later]) is False
    assert debrief.finished([startup]) is False


# --- clips ----------------------------------------------------------------------


def test_clips_carry_the_snapshot_and_the_badge(app: Any) -> None:
    sid = _snapshot(app)
    z = _zip(app, _debrief(app, sid, clips=True))
    clips = [n for n in z.namelist() if n.startswith("clips/") and n.endswith(".svg")]
    assert clips
    for name in clips:
        svg = _text(z, name)
        assert svg.startswith("<svg") and sid in svg and "Recorded" in svg
        assert "not evidence" in svg
        assert "<script" not in svg


# --- validation -----------------------------------------------------------------


def test_an_unknown_gateway_is_unavailable(app: Any) -> None:
    sid = _snapshot(app)
    job = _debrief(app, sid, gateway="NOBODY")
    assert (job["state"], job["reason"]) == ("unavailable", "UNKNOWN_ENTITY")


def test_debrief_options_are_validated(app: Any) -> None:
    sid = _snapshot(app)
    for options in ({"format": "csv"}, {"order": "a" * 32}, {"true_value": "yes"}):
        status, _ = _post(app, "/jobs", {"kind": "debrief", "snapshot_id": sid, "options": options})  # fmt: skip
        assert status == 400, options
