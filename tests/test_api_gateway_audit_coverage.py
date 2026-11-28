"""Integrity & Coverage (Audit GUI AG11, design §9.7, §2.2).

The four kinds of confidence are reported separately and never folded into
one "verified"; an engine-wide gap whose lost topics are unknown affects
every conclusion that depends on completeness; re-run eligibility names the
earliest missing prerequisite, and agrees with what the re-run itself
refuses; a rebuilt read model never moves an open view.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from edumatcher.audit.rawlines import Unavailable
from edumatcher.audit.replay import rerun as replay_rerun
from tests import audit_gui_world as aw
from tests.audit_gui_world import World, build, make_audit_app, run_jobs
from tests.test_api_gateway_audit import _V1, _get, _post, _snapshot

#: Capabilities that depend on the trail being complete (an unknown-scope
#: gap affects all of them).
DEPENDENT = {"stories", "causality", "book", "rerun", "queue", "forensics"}
PREREQUISITES = [
    "sequenced",
    "engine_start",
    "run_config",
    "whole_sequence",
    "recorder_continuous",
]


def _world(tmp_path: Path, **variants: bool) -> tuple[World, Any, str]:
    world = build(tmp_path / "w", **variants)
    app = make_audit_app(world)
    return world, app, _snapshot(app)


def _coverage(app: Any, sid: str, extra: str = "") -> dict[str, Any]:
    status, body = _get(app, f"/snapshots/{sid}/coverage{extra}")
    assert status == 200, body
    return body


@pytest.fixture(scope="module")
def gap(tmp_path_factory: pytest.TempPathFactory) -> tuple[World, Any, str]:
    return _world(tmp_path_factory.mktemp("gap"), gap=True)


# --- The four kinds of confidence -----------------------------------------------


def test_the_four_kinds_of_confidence_are_reported_separately(
    gap: tuple[World, Any, str],
) -> None:
    _, app, sid = gap
    body = _coverage(app, sid)
    assert {"integrity", "coverage", "links", "behaviour"} <= set(body)
    # No single verdict stands in for all four.
    assert not {"verified", "ok", "status", "verdict"} & set(body)
    links = body["links"]
    assert set(links["by_confidence"]) == {"RECORDED", "CERTAIN", "STRONG", "HEURISTIC", "NONE"}  # fmt: skip
    assert sum(links["by_confidence"].values()) == links["total"] > 0
    assert links["records"] > 0 and 0 < links["with_envelope"] <= links["records"]
    assert body["behaviour"] == {
        "available": False,
        "reason": "NOT_IN_RELEASE",
        "detail": body["behaviour"]["detail"],
    }
    assert body["integrity"]["state"] == "absent"  # nothing archived yet
    assert body["coverage"]["entries"] > 0


def test_a_checked_chain_is_unanchored_not_verified(tmp_path: Path) -> None:
    _, app, sid = _world(tmp_path, zstd_archive=True)
    integrity = _coverage(app, sid)["integrity"]
    assert integrity["state"] == "checked_unanchored"
    assert (integrity["manifest"]["chain_ok"], integrity["manifest"]["content_ok"]) == (True, True)  # fmt: skip
    assert integrity["manifest"]["anchored"] is False


def test_a_failed_manifest_is_never_summarised_as_verified(tmp_path: Path) -> None:
    world = build(tmp_path / "w", zstd_archive=True)
    manifest = world.parts_dir / "manifest.jsonl"
    manifest.write_text(manifest.read_text().replace('"lines":', '"lines": 1, "x":', 1))
    app = make_audit_app(world)
    sid = _snapshot(app)
    integrity = _coverage(app, sid)["integrity"]
    assert integrity["state"] == "failed"
    assert integrity["manifest"]["problems"]
    assert "verified" not in json.dumps(integrity)


def test_a_changed_source_is_reported_not_hidden_behind_a_503(tmp_path: Path) -> None:
    world, app, sid = _world(tmp_path, rotated=True)
    part = next(world.data.glob("audit/audit-*.log"))
    part.write_text(part.read_text().replace("TRADER02", "TRADER09", 1))
    assert _get(app, f"/events?snapshot_id={sid}")[0] == 503
    integrity = _coverage(app, sid)["integrity"]
    assert integrity["state"] == "failed"
    assert integrity["sources"]["reason"] == "SOURCE_CHANGED"
    assert part.name in integrity["sources"]["detail"]
    assert "verified" not in json.dumps(integrity)


def test_the_latest_verify_is_shown_with_what_it_found(tmp_path: Path) -> None:
    world, app, sid = _world(tmp_path, rotated=True)
    assert _coverage(app, sid)["integrity"]["verify"] is None
    status, job = _post(app, "/jobs", {"kind": "verify", "snapshot_id": sid})
    run_jobs(app)
    verify = _coverage(app, sid)["integrity"]["verify"]
    assert (verify["job_id"], verify["state"], verify["changed"], verify["missing"]) == (job["job_id"], "succeeded", [], [])  # fmt: skip
    assert verify["checked_at"]


# --- Coverage: the gap map ------------------------------------------------------


def test_an_engine_wide_gap_is_mapped_with_its_scope(
    gap: tuple[World, Any, str],
) -> None:
    world, app, sid = gap
    assert world.gap_eseq is not None
    first, last = world.gap_eseq
    status, snap = _get(app, f"/snapshots/{sid}")
    gaps = snap["gaps"]
    assert len(gaps) == 1
    g = gaps[0]
    assert (g["kind"], g["after_eseq"], g["next_eseq"], g["missing"]) == ("gap", first - 1, last + 1, last - first + 1)  # fmt: skip
    assert g["before_ts"] < g["after_ts"] and g["file"] and g["line"] > 0
    # Each lost topic is accounted for by a later message on it, so the
    # scope is known; a known scope still affects re-run and queue.
    assert g["topics"] is not None and sum(g["topics"].values()) == g["missing"]
    assert {"rerun", "queue", "stories", "causality"} <= set(g["affects"])
    # The replay's own finding agrees.
    assert _coverage(app, sid)["coverage"]["evidence"]["ESEQ_GAP"]["count"] == 1
    assert _coverage(app, sid)["coverage"]["gaps"] == gaps


def test_a_gap_whose_lost_topics_are_unknown_affects_every_dependent_capability(
    tmp_path: Path,
) -> None:
    """The lost message's topic never speaks again: nothing says what was
    lost, so no capability's scope may be claimed unaffected."""
    world = build(tmp_path / "w")
    lines = world.audit_log.read_text().splitlines(keepends=True)
    # The last system.shutdown-era line of a one-off topic: drop one message
    # whose topic appears exactly once in the trail.
    topics = [
        ln.split("] [", 1)[1].split("]", 1)[0] for ln in lines if ln.startswith("[")
    ]
    once = next(
        i
        for i, ln in enumerate(lines)
        if ln.startswith("[")
        and " eseq=" in ln
        and topics.count(ln.split("] [", 1)[1].split("]", 1)[0]) == 1
        and i > len(lines) // 2
    )
    world.audit_log.write_text("".join(lines[:once] + lines[once + 1 :]))
    app = make_audit_app(world)
    sid = _snapshot(app)
    (g,) = _get(app, f"/snapshots/{sid}")[1]["gaps"]
    assert g["missing"] == 1
    assert g["topics"] is None
    assert set(g["affects"]) == DEPENDENT


# --- Eligibility ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("variants", "earliest"),
    [
        ({}, None),
        ({"restart": True}, None),  # the recorder restarted, nothing was lost
        ({"run_reset": True}, None),
        ({"gap": True}, "whole_sequence"),
        ({"no_config": True}, "run_config"),
    ],
    ids=["base", "restart", "run_reset", "gap", "no_config"],
)
def test_rerun_eligibility_names_the_earliest_missing_prerequisite(
    tmp_path: Path, variants: dict[str, bool], earliest: str | None
) -> None:
    _, app, sid = _world(tmp_path, **variants)
    status, snap = _get(app, f"/snapshots/{sid}")
    rerun = snap["eligibility"]["rerun"]
    assert [p["id"] for p in rerun["prerequisites"]] == PREREQUISITES
    assert (rerun["eligible"], rerun["earliest_missing"]) == (
        earliest is None,
        earliest,
    )
    for p in rerun["prerequisites"]:
        assert p["label"] and p["state"] in ("met", "missing", "unknown")
        if p["state"] == "missing":
            assert p["detail"] and p["at"]
    queue = snap["eligibility"]["queue"]
    assert queue["eligible"] is rerun["eligible"]
    assert queue["earliest_missing"] == (None if earliest is None else "rerun")
    cap = snap["capabilities"]["rerun"]
    assert cap["available"] is rerun["eligible"]
    if earliest == "whole_sequence":
        assert cap["reason"] == "SEQUENCE_GAP"


@pytest.mark.parametrize(
    "variant",
    [
        "base",
        "gap",
        "restart",
        "run_reset",
        "no_config",
        "legacy",
        "torn_tail",
        "rotated",
    ],
)
def test_eligibility_agrees_with_what_the_rerun_refuses(
    tmp_path: Path, variant: str
) -> None:
    """The prerequisites are the re-run's own rules, not a second opinion."""
    world, app, sid = _world(tmp_path, **({} if variant == "base" else {variant: True}))
    rerun = _get(app, f"/snapshots/{sid}")[1]["eligibility"]["rerun"]
    try:
        replay_rerun.rerun(world.data)
        refused = None
    except Unavailable as exc:
        refused = str(exc)
    assert rerun["eligible"] is (refused is None), (variant, refused, rerun)
    if refused is not None:
        missing = next(
            p for p in rerun["prerequisites"] if p["id"] == rerun["earliest_missing"]
        )
        words = {
            "sequenced": "empty",
            "engine_start": "reach back",
            "run_config": "config",
            "whole_sequence": "sequence jumps",
            "recorder_continuous": "pm-audit restarted",
        }
        assert words[missing["id"]] in refused, (refused, missing)


# --- The read model -------------------------------------------------------------


def test_a_new_generation_does_not_change_an_open_view(
    gap: tuple[World, Any, str],
) -> None:
    _, app, sid = gap
    first = _coverage(app, sid)
    opened = first["generation"]
    _post(
        app,
        "/jobs",
        {"kind": "prepare", "snapshot_id": sid, "options": {"force": True}},
    )
    run_jobs(app)
    pinned = _coverage(app, sid, f"?generation={opened}")
    assert (pinned["generation"], pinned["current_generation"]) == (opened, opened + 1)
    assert pinned["index"]["generation"] == opened
    latest = _coverage(app, sid)
    assert (latest["generation"], latest["current_generation"]) == (
        opened + 1,
        opened + 1,
    )
    # Reproduce names the generation it read.
    assert f"generation={opened}" in pinned["reproduce"]["api"]["url"]


def test_a_read_model_built_by_another_version_is_stale(
    gap: tuple[World, Any, str],
) -> None:
    _, app, sid = gap
    index = _coverage(app, sid)["index"]
    assert (index["stale"], index["stale_reason"]) == (False, None)
    assert index["rules_version"] == index["current_rules_version"]
    assert index["built_at"] and index["detection"] and index["records"] > 0
    meta = Path(app.state.audit.store) / "snapshots" / sid / "generations" / str(index["generation"]) / "meta.json"  # fmt: skip
    raw = json.loads(meta.read_text())
    meta.write_text(json.dumps({**raw, "version": "0.0.1"}))
    stale = _coverage(app, sid)["index"]
    assert stale["stale"] is True and "0.0.1" in stale["stale_reason"]


def test_coverage_waits_for_prepare(tmp_path: Path) -> None:
    world = build(tmp_path / "w")
    app = make_audit_app(world)
    status, body = _post(app, "/snapshots", {"collection_id": "world"})
    sid = body["snapshot_id"]
    status, err = _get(app, f"/snapshots/{sid}/coverage")
    assert (status, err["error"]["code"]) == (409, "NOT_PREPARED")
    status, err = _get(app, "/snapshots/s-00000000000000000000/coverage")
    assert (status, err["error"]["code"]) == (404, "UNKNOWN_SNAPSHOT")


def test_the_evidence_and_clock_counts_are_measured(
    gap: tuple[World, Any, str],
) -> None:
    _, app, sid = gap
    cov = _coverage(app, sid)["coverage"]
    for code in ("ESEQ_GAP", "UNKNOWN_TOPIC", "TICK_SCALE_UNKNOWN", "RECORDER_RESTART"):
        entry = cov["evidence"][code]
        assert isinstance(entry["count"], int)  # zero is a measured zero
        assert (entry["first"] is None) is (entry["count"] == 0)
    first = cov["evidence"]["ESEQ_GAP"]["first"]
    assert first["receipt_ts"] and first["detail"] and first["source"]["line"] > 0
    clocks = _coverage(app, sid)["clocks"]
    assert set(clocks) == {"CLOCK_SKEW", "CLIENT_CLOCK_ABSURD"}
    assert all(isinstance(c["count"], int) for c in clocks.values())


def test_coverage_reproduce_reissues(gap: tuple[World, Any, str]) -> None:
    _, app, sid = gap
    body = _coverage(app, sid)
    status, again = _get(app, body["reproduce"]["api"]["url"][len(_V1) :])
    assert again == body
    assert body["reproduce"]["cli"] is None and body["reproduce"]["cli_reason"]


def test_coverage_world_tables_hold(gap: tuple[World, Any, str]) -> None:
    """The runs reported are the world's: one run, starting at startup."""
    _, app, sid = gap
    runs = _coverage(app, sid)["coverage"]["runs"]
    assert len(runs) == 1 and runs[0]["started_ts"] is not None
    assert aw.DAY in runs[0]["first_ts"]
