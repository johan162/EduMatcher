"""The behavioural lane and the threshold workbench (Audit GUI AG32,
design §4.3, §4.4, §9.6).

The framework's ``Table`` test detector (values per key and window, set by
each test) makes every count below worked out by hand:

- the lane shows the latest scan's state, the rule's and the profile's
  versions, every threshold, and per-rule strength and escalation: never a
  severity; without a succeeded scan it says ``NO_SCAN``, not "none";
- a ``threshold_sweep`` makes one new profile version per value and
  rewrites nothing (no scan result, no baseline-store row), and shows the
  candidate counts beside the labelled hit/miss counts.

With ``ratio`` r, window 3 of key ``A|AAA`` (value 9 against a mean of 1)
qualifies for r <= 9, and window 5 (9 against a mean of 13/5 = 2.6, window
3 now in its baseline) for r <= 3.46.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from edumatcher.audit.service.detectors import baselines, registry, sweep
from edumatcher.sim_scenarios import labels as scenario_labels
from tests.audit_gui_world import World, build, run_jobs
from tests.test_api_gateway_audit import _get, _post, _snapshot
from tests.test_audit_service_detectors import WINDOW, Table, _app, _extent, _params

KEYS = ("A|AAA", "B|BBB")


@pytest.fixture(autouse=True)
def table(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(registry.REGISTRY, Table.spec.id, Table)
    monkeypatch.setattr(Table, "KEYS", KEYS)
    monkeypatch.setattr(Table, "VALUES", {("A|AAA", 3): 9.0, ("A|AAA", 5): 9.0})
    monkeypatch.setattr(Table, "SEEN", [])
    monkeypatch.setattr(Table, "MEASURED", [])


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> World:
    return build(tmp_path_factory.mktemp("behaviour-world"))


@pytest.fixture
def app(world: World, tmp_path: Path) -> Any:
    return _app(world, tmp_path)


def _profile(version: str = "1", **over: Any) -> dict[str, Any]:
    return {"id": "test-profile", "version": version, "detectors": {"test.table": _params(**over)}}  # fmt: skip


def _job(app: Any, kind: str, sid: str, options: dict[str, Any], run: bool = True) -> str:  # fmt: skip
    status, job = _post(app, "/jobs", {"kind": kind, "snapshot_id": sid, "options": options})  # fmt: skip
    assert status == 202, job
    if run:
        run_jobs(app)
        assert _get(app, f"/jobs/{job['job_id']}")[1]["state"] == "succeeded"
    return str(job["job_id"])


def _lane(app: Any, sid: str, query: str = "") -> dict[str, Any]:
    status, body = _get(app, f"/behaviour?snapshot_id={sid}{query}")
    assert status == 200, body
    return body


def _table(lane: dict[str, Any]) -> dict[str, Any]:
    return next(d for d in lane["detectors"] if d["detector"]["id"] == "test.table")


# --- The lane -----------------------------------------------------------------------


def test_without_a_succeeded_scan_the_lane_says_so_never_none(app: Any) -> None:
    sid = _snapshot(app)
    assert _lane(app, sid) == {"snapshot_id": sid, "symbol": None, "scan": None, "result": None, "detectors": []}  # fmt: skip
    assert _get(app, f"/summary?snapshot_id={sid}")[1]["findings"]["behaviour"] == {"available": False, "reason": "NO_SCAN", "count": None}  # fmt: skip
    assert _get(app, f"/findings?snapshot_id={sid}")[1]["lanes"]["behaviour"]["reason"] == "NO_SCAN"  # fmt: skip
    coverage = _get(app, f"/snapshots/{sid}/coverage")[1]
    assert (coverage["behaviour"]["available"], coverage["behaviour"]["reason"]) == (False, "NO_SCAN")  # fmt: skip


def test_the_lane_shows_the_scan_its_versions_and_per_rule_strength(app: Any) -> None:
    sid = _snapshot(app)
    job = _job(app, "scan", sid, {"profile": _profile()})
    lane = _lane(app, sid)
    assert lane["scan"]["job_id"] == lane["result"]["job_id"] == job
    assert lane["scan"]["state"] == "succeeded"
    assert lane["result"]["profile"] == {"id": "test-profile", "version": "1"}
    t = _table(lane)
    assert (t["detector"]["version"], t["state"], t["thresholds"]) == ("1", "completed", _params())  # fmt: skip
    assert t["comparisons"] > 0
    assert (t["groups"], t["escalated"], t["no_candidates"]) == (2, 2, False)
    first = t["candidates"][0]
    assert first["ref"] == f"test.table:{first['id']}"
    assert (first["key"], first["gateways"], first["symbols"]) == ("A|AAA", ["A"], ["AAA"])  # fmt: skip
    assert (
        first["strength"] == 9.0 and first["escalated"] is True
    )  # strength, not severity
    assert "severity" not in first and first["disposition"] is None
    assert _get(app, f"/summary?snapshot_id={sid}")[1]["findings"]["behaviour"] == {"available": True, "reason": None, "count": 2}  # fmt: skip
    coverage = _get(app, f"/snapshots/{sid}/coverage")[1]["behaviour"]
    assert coverage["available"] and "test-profile 1" in coverage["detail"]


def test_the_lane_of_one_symbol_and_an_unknown_one(app: Any) -> None:
    sid = _snapshot(app)
    _job(app, "scan", sid, {"profile": _profile()})
    t = _table(_lane(app, sid, "&symbol=BBB"))
    assert (t["groups"], t["no_candidates"], t["candidates"]) == (0, True, [])
    assert _table(_lane(app, sid, "&symbol=AAA"))["groups"] == 2
    status, body = _get(app, f"/behaviour?snapshot_id={sid}&symbol=ZZZ")
    assert (status, body["error"]["code"]) == (404, "UNKNOWN_ENTITY")


def test_a_candidate_shows_its_disposition(app: Any) -> None:
    sid = _snapshot(app)
    _job(app, "scan", sid, {"profile": _profile()})
    ref = _table(_lane(app, sid))["candidates"][0]["ref"]
    status, body = _post(app, "/dispositions", {"snapshot_id": sid, "subject": {"kind": "candidate", "ref": ref}, "state": "escalated", "reason": "Recurs."})  # fmt: skip
    assert status == 201, body
    assert _table(_lane(app, sid))["candidates"][0]["disposition"] == "escalated"


def test_a_newer_scan_still_running_leaves_the_last_result_shown(app: Any) -> None:
    sid = _snapshot(app)
    done = _job(app, "scan", sid, {"profile": _profile()})
    queued = _job(app, "scan", sid, {"profile": _profile("2")}, run=False)
    lane = _lane(app, sid)
    assert (lane["scan"]["job_id"], lane["scan"]["state"]) == (queued, "queued")
    assert lane["result"]["job_id"] == done


def test_the_findings_route_does_not_list_the_behavioural_lane(app: Any) -> None:
    sid = _snapshot(app)
    status, body = _get(app, f"/findings?snapshot_id={sid}&lane=behaviour")
    assert (status, body["error"]["code"], body["error"]["field"]) == (400, "VALIDATION", "lane")  # fmt: skip
    assert "/behaviour" in body["error"]["message"]


# --- The threshold workbench ----------------------------------------------------------


def _sweep(sid: str, **over: Any) -> dict[str, Any]:
    return {"profile": _profile(), "detector": "test.table", "parameter": "ratio", "values": [2.0, 5.0, 10.0], **over}  # fmt: skip


@pytest.mark.parametrize(
    ("over", "field"),
    [
        ({"detector": None}, "options.detector"),
        ({"detector": "layering"}, "options.detector"),
        ({"parameter": "nope"}, "options.parameter"),
        ({"values": [2.0, 2.0]}, "options.values"),
        ({"values": [2.0, 0.5]}, "options.values[1]"),
        ({"order": "0" * 32}, "options.order"),
    ],
)
def test_a_sweep_is_checked_before_it_is_queued(app: Any, over: dict[str, Any], field: str) -> None:  # fmt: skip
    sid = _snapshot(app)
    options = {k: v for k, v in _sweep(sid, **over).items() if v is not None}
    status, body = _post(app, "/jobs", {"kind": "threshold_sweep", "snapshot_id": sid, "options": options})  # fmt: skip
    assert (status, body["error"]["code"], body["error"]["field"]) == (400, "VALIDATION", field)  # fmt: skip


def test_a_sweep_names_other_snapshots_that_exist_and_a_scan_takes_none_of_its_fields(app: Any) -> None:  # fmt: skip
    sid = _snapshot(app)
    status, body = _post(app, "/jobs", {"kind": "threshold_sweep", "snapshot_id": sid, "options": _sweep(sid, snapshots=[sid])})  # fmt: skip
    assert (status, body["error"]["field"]) == (400, "options.snapshots")
    status, body = _post(app, "/jobs", {"kind": "threshold_sweep", "snapshot_id": sid, "options": _sweep(sid, snapshots=["s-0123456789abcdef0123"])})  # fmt: skip
    assert (status, body["error"]["code"]) == (404, "UNKNOWN_SNAPSHOT")
    status, body = _post(app, "/jobs", {"kind": "scan", "snapshot_id": sid, "options": {"profile": _profile(), "values": [1, 2]}})  # fmt: skip
    assert (status, body["error"]["field"]) == (400, "options.values")


def _baseline_rows(app: Any) -> int:
    with closing(sqlite3.connect(app.state.audit.store / baselines.FILE)) as conn:
        return int(conn.execute("SELECT count(*) FROM samples").fetchone()[0])


def _labels(world: World, sid_start: int) -> None:
    def window(i: int) -> tuple[int, int]:
        return sid_start + i * WINDOW, sid_start + (i + 1) * WINDOW - 1

    found, missed = window(3), window(8)
    scenario_labels.write(
        world.data / scenario_labels.FILE,
        scenario_labels.Manifest(
            scenario="test.table",
            seed=0,
            minutes=1.0,
            labels=(
                scenario_labels.Label("test.table", False, ("A",), "AAA", *found),
                scenario_labels.Label("test.table", False, ("A",), "AAA", *missed),
            ),
        ),
    )


def test_a_sweep_makes_new_versions_rewrites_nothing_and_scores_the_labels(app: Any, world: World) -> None:  # fmt: skip
    plain = _snapshot(app)
    scanned = _job(app, "scan", plain, {"profile": _profile()})
    before = _get(app, f"/results/{scanned}")[1]
    rows = _baseline_rows(app)
    start, _ = _extent(app, plain)
    _labels(world, start)
    try:
        labelled = _snapshot(app)
    finally:
        (world.data / scenario_labels.FILE).unlink()
    assert labelled != plain

    job = _job(app, "threshold_sweep", plain, _sweep(plain, snapshots=[labelled]))
    sweep = _get(app, f"/results/{job}")[1]["content"]
    assert (sweep["detector"]["id"], sweep["parameter"]) == ("test.table", "ratio")
    assert sweep["base"] == {"id": "test-profile", "version": "1", "value": 2.0}
    by_value = {v["value"]: v for v in sweep["values"]}
    assert [v["profile"]["version"] for v in sweep["values"]] == ["1+ratio=2.0", "1+ratio=5.0", "1+ratio=10.0"]  # fmt: skip
    assert by_value[5.0]["profile"]["detectors"] == {"test.table": _params(ratio=5.0)}

    # Candidate counts beside the labelled hit/miss counts.
    def counts(value: float, which: str) -> tuple[Any, ...]:
        row = next(r for r in by_value[value]["snapshots"] if r["snapshot_id"] == which)
        return (row["groups"], row["labels"], row["found"], row["missed"], row["true_groups"], row["false_groups"])  # fmt: skip

    assert [counts(v, labelled) for v in (2.0, 5.0, 10.0)] == [(2, 2, 1, 1, 1, 1), (1, 2, 1, 1, 1, 0), (0, 2, 0, 2, 0, 0)]  # fmt: skip
    assert counts(2.0, plain) == (
        2,
        None,
        None,
        None,
        None,
        None,
    )  # counted, never judged
    totals = by_value[2.0]["totals"]
    assert (totals["groups"], totals["labels"], totals["found"], totals["sessions_not_completed"]) == (4, 2, 1, 0)  # fmt: skip
    assert next(r for r in by_value[2.0]["snapshots"] if r["snapshot_id"] == labelled)["scenario"] == "test.table"  # fmt: skip

    # Nothing was rewritten: the scan's result, the baseline store, the lane.
    assert _get(app, f"/results/{scanned}")[1] == before
    assert _baseline_rows(app) == rows
    assert _lane(app, plain)["result"]["job_id"] == scanned


def test_a_sweeps_profile_version_is_a_profile_a_scan_takes(app: Any) -> None:
    sid = _snapshot(app)
    job = _job(app, "threshold_sweep", sid, _sweep(sid))
    version = _get(app, f"/results/{job}")[1]["content"]["values"][1]["profile"]
    _job(app, "scan", sid, {"profile": version})
    assert _lane(app, sid)["result"]["profile"] == {
        "id": "test-profile",
        "version": "1+ratio=5.0",
    }
    assert _table(_lane(app, sid))["groups"] == 1


def test_a_snapshot_the_sweep_cannot_read_is_reported_and_the_others_still_run(app: Any) -> None:  # fmt: skip
    sid = _snapshot(app)
    gone = "s-0123456789abcdef0123"  # removed after the sweep was queued, say
    result = sweep.run_sweep(app.state.audit.store, [sid, gone], _sweep(sid, values=[2.0, 5.0]), lambda _: None)  # fmt: skip
    for v in result["values"]:
        ok, missing = v["snapshots"]
        assert (ok["snapshot_id"], ok["state"]) == (sid, "completed")
        assert (missing["snapshot_id"], missing["state"], missing["reason"], missing["groups"]) == (gone, "unavailable", "UNKNOWN_SNAPSHOT", None)  # fmt: skip
        assert v["totals"]["sessions_not_completed"] == 1
