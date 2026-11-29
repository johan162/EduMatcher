"""Simulator context: ``/context`` (Audit GUI AG16, design §6, §8;
§11.2 scenario 12).

The simulator's news history and true-value jumps are attached context,
not audit evidence: pinned into the snapshot with their own hash, read on
the simulator's clock, with the clock offset to the engine reported. No
record is observed on both clocks today, so the offset is not measured and
every analysis that needs the two clocks aligned (pre-publication flow) is
disabled, said so per event.
"""

from __future__ import annotations

import math
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from tests import audit_gui_world as aw
from tests.audit_gui_world import World, build, make_audit_app
from tests.test_api_gateway_audit import _get, _snapshot


@pytest.fixture(scope="module")
def sim(tmp_path_factory: pytest.TempPathFactory) -> tuple[World, Any, str]:
    world = build(tmp_path_factory.mktemp("sim"), sim_context=True)
    app = make_audit_app(world)
    return world, app, _snapshot(app)


def _context(app: Any, sid: str, extra: str) -> dict[str, Any]:
    status, body = _get(app, f"/context?snapshot_id={sid}{extra}")
    assert status == 200, body
    return body


def test_the_simulator_database_is_pinned_as_context(
    sim: tuple[World, Any, str],
) -> None:
    _, app, sid = sim
    snap = _get(app, f"/snapshots/{sid}")[1]
    assert snap["capabilities"]["sim_context"] == {"available": True, "reason": None, "detail": ""}  # fmt: skip
    pin = snap["sim_context"]
    assert (pin["news_events"], pin["value_jumps"]) == (4, 1)
    assert pin["source"] == "market_sim_news.db" and len(pin["sha256"]) == 64
    assert pin["clock"] == "simulator" and pin["evidence"] is False
    assert pin["offset"] == {
        "measured": False,
        "offset_ns": None,
        "uncertainty_ns": None,
        "reason": "NO_CO_OBSERVED_EVENTS",
        "detail": pin["offset"]["detail"],
    }


def test_news_is_returned_with_provenance_on_its_own_clock(
    sim: tuple[World, Any, str],
) -> None:
    world, app, sid = sim
    body = _context(app, sid, "&kind=news")
    prov = body["provenance"]
    assert prov["source"] == "market_sim_news.db" and prov["clock"] == "simulator"
    assert prov["sha256"] == _get(app, f"/snapshots/{sid}")[1]["sim_context"]["sha256"]
    events = {e["id"]: e for e in body["news"]}
    assert set(events) == {"N-AAA-1", "N-AAA-2", "N-BBB-1", "N-BBB-2"}
    stamped = {
        "N-AAA-1": "news_rumour",
        "N-AAA-2": "news_confirmed",
        "N-BBB-1": "news_rumour_2",
        "N-BBB-2": "news_retracted",
    }
    for news_id, mark in stamped.items():
        e = events[news_id]
        assert int(e["ts_ns"]) == world.marks[mark] + aw.SIM_CLOCK_OFFSET_NS
        # Unknown offset: no engine-clock time is claimed for it.
        assert e["engine_ts_ns"] is None
    assert (events["N-AAA-1"]["resolution"], events["N-BBB-1"]["resolution"]) == ("CONFIRMED", "RETRACTED")  # fmt: skip
    assert events["N-AAA-2"]["related_id"] == "N-AAA-1"


def test_pre_publication_analysis_is_disabled_without_a_measured_offset(
    sim: tuple[World, Any, str],
) -> None:
    """Scenario 12: an offset that is unknown exceeds any window."""
    _, app, sid = sim
    for window in ("1s", "60s"):
        body = _context(app, sid, f"&kind=news&window={window}")
        assert body["window"] == window
        for e in body["news"]:
            assert e["pre_publication"] == {"available": False, "reason": "CLOCK_OFFSET_UNKNOWN"}  # fmt: skip
    assert _get(app, f"/context?snapshot_id={sid}&kind=news&window=7s")[0] == 400


def test_value_jumps_are_returned(sim: tuple[World, Any, str]) -> None:
    world, app, sid = sim
    body = _context(app, sid, "&kind=value")
    (jump,) = body["value_jumps"]
    assert jump["symbol"] == "AAA" and jump["value"] == 101.0
    assert jump["log_jump"] == pytest.approx(math.log(101 / 100))
    assert int(jump["ts_ns"]) == world.marks["news_confirmed"] + aw.SIM_CLOCK_OFFSET_NS


def test_filters_by_symbol_and_simulator_time(sim: tuple[World, Any, str]) -> None:
    world, app, sid = sim
    assert {e["id"] for e in _context(app, sid, "&kind=news&symbol=BBB")["news"]} == {"N-BBB-1", "N-BBB-2"}  # fmt: skip
    cut = world.marks["news_confirmed"] + aw.SIM_CLOCK_OFFSET_NS
    late = _context(app, sid, f"&kind=news&from={cut}")["news"]
    assert {e["id"] for e in late} == {"N-AAA-2", "N-BBB-1", "N-BBB-2"}
    assert _context(app, sid, "&kind=value&symbol=BBB")["value_jumps"] == []


def test_the_pinned_copy_is_read_not_the_live_database(
    sim: tuple[World, Any, str],
) -> None:
    world, app, sid = sim
    assert world.news_db is not None
    with closing(sqlite3.connect(world.news_db)) as conn:
        conn.execute("DELETE FROM news_events")
        conn.commit()
    assert len(_context(app, sid, "&kind=news")["news"]) == 4


def test_a_world_without_the_database_has_no_context(tmp_path: Path) -> None:
    world = build(tmp_path / "w")
    app = make_audit_app(world)
    sid = _snapshot(app)
    snap = _get(app, f"/snapshots/{sid}")[1]
    assert snap["sim_context"] is None
    assert snap["capabilities"]["sim_context"]["reason"] == "NOT_ATTACHED"
    status, err = _get(app, f"/context?snapshot_id={sid}&kind=news")
    assert (status, err["error"]["code"], err["error"]["reason"]) == (409, "CAPABILITY_UNAVAILABLE", "NOT_ATTACHED")  # fmt: skip


def test_preset_labels_appear_only_with_a_recorded_mapping(
    sim: tuple[World, Any, str],
) -> None:
    _, app, sid = sim
    status, err = _get(app, f"/context?snapshot_id={sid}&kind=preset")
    assert (status, err["error"]["code"], err["error"]["reason"]) == (409, "CAPABILITY_UNAVAILABLE", "NO_PRESET_MAPPING")  # fmt: skip
    status, err = _get(app, f"/context?snapshot_id={sid}&kind=scenario_label")
    assert (status, err["error"]["reason"]) == (409, "NOT_IN_RELEASE")
    assert _get(app, f"/context?snapshot_id={sid}&kind=weather")[0] == 400


def test_non_admin_keys_are_refused(sim: tuple[World, Any, str]) -> None:
    _, app, sid = sim
    status, err = _get(app, f"/context?snapshot_id={sid}&kind=news", key=aw.TRADER_KEY)
    assert (status, err["error"]["code"]) == (403, "ROLE_DENIED")


def test_an_offset_wider_than_the_window_disables_the_analysis() -> None:
    """Scenario 12, for a measured offset: outside the window (with its
    uncertainty) the analysis is disabled; inside it, allowed."""
    from edumatcher.audit.service import simcontext

    def pin(offset: int, uncertainty: int) -> simcontext.SimContextPin:
        return simcontext.SimContextPin(
            "market_sim_news.db", "0" * 64, 1, 0, 0, 0,
            simcontext.ClockOffset(True, offset, uncertainty, None, ""),
        )  # fmt: skip

    assert simcontext.pre_publication(pin(250_000_000, 50_000_000), 1_000_000_000)["available"] is True  # fmt: skip
    assert simcontext.pre_publication(pin(250_000_000, 50_000_000), 200_000_000) == {
        "available": False,
        "reason": "CLOCK_OFFSET_EXCEEDS_WINDOW",
    }
    assert simcontext.engine_time(pin(250, 0), 1_000) == 750
