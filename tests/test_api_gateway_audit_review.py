"""Review state: dispositions, cases, notes and their change log (Audit GUI
AG31, design §4.3 dispositions, §9.8 cases, §8 "narrowly scoped review
routes and their change audit").

- Dispositions: the five states (unreviewed, in review, explained, needs
  follow-up, escalated) change with reviewer, time and reason. A change
  supersedes the previous disposition, which is kept. "Explained" changes no
  threshold and deletes nothing.
- Cases: hold basket items and the snapshots they come from, and notes.
- Auditing and authorization: every change is in the review log; only ADMIN
  keys read or write review state.
- Storage: everything is in the store's own `review.db`; nothing is written
  to the audit files, the read models or the scan results.
"""

from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path
from typing import Any

import pytest

from edumatcher.audit.service.detectors import registry
from edumatcher.audit.service.review import FILE as REVIEW_DB
from edumatcher.audit.service.session import AuditService
from tests import audit_gui_world as aw
from tests.api_gateway_harness import call
from tests.audit_gui_world import World, build, make_audit_app, run_jobs
from tests.test_api_gateway_audit import _get, _post, _snapshot
from tests.test_audit_service_detectors import Table, _profile

_V1 = "/api/v1/audit"


def _send(app: Any, method: str, path: str, body: dict[str, Any] | None = None, key: str = aw.ADMIN_KEY) -> tuple[int, dict[str, Any]]:  # fmt: skip
    status, _headers, reply = asyncio.run(call(app, method, f"{_V1}{path}", body=body, authorization=f"Bearer {key}"))  # fmt: skip
    return status, reply


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> World:
    return build(tmp_path_factory.mktemp("audit-world"))


@pytest.fixture
def app(base: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setitem(registry.REGISTRY, Table.spec.id, Table)
    monkeypatch.setattr(Table, "VALUES", {("A", 3): 9.0})
    application = make_audit_app(base)
    application.state.audit = AuditService(application.state.audit.collections.values(), tmp_path / "store")  # fmt: skip
    return application


def _finding(app: Any, sid: str) -> str:
    body = _get(app, f"/findings?snapshot_id={sid}")[1]
    refs = [f["ref"] for f in body["findings"]]
    assert len(refs) == len(set(refs)), "finding refs are unique"
    return str(refs[0])


def _candidate(app: Any, sid: str) -> str:
    status, job = _post(app, "/jobs", {"kind": "scan", "snapshot_id": sid, "options": {"profile": _profile()}})  # fmt: skip
    assert status == 202, job
    run_jobs(app)
    content = _get(app, f"/results/{job['job_id']}")[1]["content"]
    (table,) = [r for r in content["detectors"] if r["detector"]["id"] == "test.table"]
    return f"test.table:{table['candidates'][0]['id']}"


def _dispose(app: Any, sid: str, kind: str, ref: str, state: str, reason: str = "because", key: str = aw.ADMIN_KEY) -> tuple[int, dict[str, Any]]:  # fmt: skip
    return _send(app, "POST", "/dispositions", {"snapshot_id": sid, "subject": {"kind": kind, "ref": ref}, "state": state, "reason": reason}, key)  # fmt: skip


# --- dispositions -------------------------------------------------------------------


def test_a_subject_without_a_disposition_is_unreviewed(app: Any) -> None:
    sid = _snapshot(app)
    ref = _finding(app, sid)
    status, body = _get(app, f"/dispositions?snapshot_id={sid}&kind=finding&ref={ref}")
    assert status == 200, body
    assert (body["state"], body["history"]) == ("unreviewed", [])


def test_dispositions_change_with_reviewer_time_and_reason_and_are_kept(app: Any) -> None:  # fmt: skip
    sid = _snapshot(app)
    ref = _finding(app, sid)
    for state, reason in (("in_review", "looking"), ("needs_follow_up", "ask the instructor"), ("explained", "the recorder restarted")):  # fmt: skip
        status, d = _dispose(app, sid, "finding", ref, state, reason)
        assert status == 201, d
        assert (d["state"], d["reason"], d["reviewer"]) == (state, reason, "OPS01")
        assert d["at"].endswith("+00:00")
    body = _get(app, f"/dispositions?snapshot_id={sid}&kind=finding&ref={ref}")[1]
    assert body["state"] == "explained"
    history = body["history"]  # newest first
    assert [h["state"] for h in history] == [
        "explained",
        "needs_follow_up",
        "in_review",
    ]
    assert history[0]["superseded_by"] is None
    assert [h["superseded_by"] for h in history[1:]] == [
        history[0]["id"],
        history[1]["id"],
    ]


def test_every_state_is_accepted_and_nothing_else(app: Any) -> None:
    sid = _snapshot(app)
    ref = _finding(app, sid)
    for state in (
        "unreviewed",
        "in_review",
        "explained",
        "needs_follow_up",
        "escalated",
    ):
        assert _dispose(app, sid, "finding", ref, state)[0] == 201, state
    status, err = _dispose(app, sid, "finding", ref, "closed")
    assert (status, err["error"]["code"]) == (400, "VALIDATION")
    status, err = _dispose(app, sid, "finding", ref, "explained", reason="")
    assert (status, err["error"]["field"]) == (400, "reason")


def test_a_subject_must_exist(app: Any) -> None:
    sid = _snapshot(app)
    status, err = _dispose(app, sid, "finding", "replay:NOPE:audit.log:1", "in_review")
    assert (status, err["error"]["code"]) == (404, "UNKNOWN_ENTITY")
    status, err = _dispose(app, sid, "candidate", "test.table:0000000000000000", "in_review")  # fmt: skip
    assert (status, err["error"]["code"]) == (404, "UNKNOWN_ENTITY")
    status, err = _dispose(app, "s-00000000000000000000", "finding", "x", "in_review")
    assert (status, err["error"]["code"]) == (404, "UNKNOWN_SNAPSHOT")
    status, err = _dispose(app, sid, "order", "x", "in_review")
    assert status == 400  # only findings and candidates are reviewed


def test_a_behavioural_candidate_can_be_reviewed(app: Any) -> None:
    sid = _snapshot(app)
    ref = _candidate(app, sid)
    status, d = _dispose(app, sid, "candidate", ref, "escalated", "recurs on two days")
    assert status == 201, d
    listed = _get(app, f"/dispositions?snapshot_id={sid}")[1]
    assert [(x["subject"]["kind"], x["subject"]["ref"], x["state"]) for x in listed["subjects"]] == [("candidate", ref, "escalated")]  # fmt: skip


def _tree_hash(*roots: Path, skip: str = REVIEW_DB) -> str:
    digest = hashlib.sha256()
    for root in roots:
        for f in sorted(root.rglob("*")):
            if f.is_file() and f.name != skip and not f.name.startswith(REVIEW_DB):
                digest.update(str(f.relative_to(root)).encode() + f.read_bytes())
    return digest.hexdigest()


def test_explained_changes_no_threshold_and_deletes_nothing(app: Any, base: World) -> None:  # fmt: skip
    sid = _snapshot(app)
    ref = _candidate(app, sid)
    store = Path(app.state.audit.store)
    profile = _profile()
    before = (_tree_hash(store), _tree_hash(base.data), _get(app, f"/findings?snapshot_id={sid}")[1]["findings"])  # fmt: skip
    _dispose(app, sid, "candidate", ref, "in_review")
    _dispose(app, sid, "candidate", ref, "explained", "a market maker repricing")
    after = (_tree_hash(store), _tree_hash(base.data), _get(app, f"/findings?snapshot_id={sid}")[1]["findings"])  # fmt: skip
    assert before == after  # audit files, read models, scan results, baselines
    assert profile == _profile()
    history = _get(app, f"/dispositions?snapshot_id={sid}&kind=candidate&ref={ref}")[1]["history"]  # fmt: skip
    assert [h["state"] for h in history] == ["explained", "in_review"]


# --- cases ----------------------------------------------------------------------------


def test_a_case_holds_items_snapshots_and_notes(app: Any, base: World) -> None:
    sid = _snapshot(app)
    ref = _finding(app, sid)
    status, case = _send(app, "POST", "/cases", {"title": "Layering on AAA?", "question": "Did TRADER02 layer?"})  # fmt: skip
    assert status == 201, case
    assert (case["owner"], case["status"], case["items"], case["snapshots"]) == ("OPS01", "open", [], [])  # fmt: skip
    cid = case["case_id"]
    for kind, item_ref in (("finding", ref), ("order", f"{base.orders['layer_1']}:1"), ("gateway", aw.T2)):  # fmt: skip
        status, item = _send(app, "POST", f"/cases/{cid}/items", {"snapshot_id": sid, "kind": kind, "ref": item_ref})  # fmt: skip
        assert status == 201, item
    _dispose(app, sid, "finding", ref, "needs_follow_up", "check the halt")
    status, note = _send(app, "POST", f"/cases/{cid}/notes", {"body": "The halt explains two of the cancels."})  # fmt: skip
    assert status == 201 and note["author"] == "OPS01"
    case = _get(app, f"/cases/{cid}")[1]
    assert [i["kind"] for i in case["items"]] == ["finding", "order", "gateway"]
    assert case["snapshots"] == [sid]
    assert [n["body"] for n in case["notes"]] == [
        "The halt explains two of the cancels."
    ]
    (finding_item,) = [i for i in case["items"] if i["kind"] == "finding"]
    assert finding_item["disposition"]["state"] == "needs_follow_up"
    assert [c["case_id"] for c in _get(app, "/cases")[1]["cases"]] == [cid]


def test_removing_an_item_keeps_it_marked(app: Any, base: World) -> None:
    sid = _snapshot(app)
    cid = _send(app, "POST", "/cases", {"title": "t", "question": "q"})[1]["case_id"]
    item = _send(app, "POST", f"/cases/{cid}/items", {"snapshot_id": sid, "kind": "gateway", "ref": aw.T2})[1]  # fmt: skip
    status, removed = _send(app, "DELETE", f"/cases/{cid}/items/{item['item_id']}")
    assert status == 200, removed
    (kept,) = _get(app, f"/cases/{cid}")[1]["items"]
    assert (kept["removed_by"], kept["removed_at"] is not None) == ("OPS01", True)
    status, _ = _send(app, "PATCH", f"/cases/{cid}", {"status": "closed"})
    assert status == 200
    assert _get(app, f"/cases/{cid}")[1]["status"] == "closed"
    status, err = _send(app, "POST", f"/cases/{cid}/items", {"snapshot_id": sid, "kind": "gateway", "ref": aw.T1})  # fmt: skip
    assert (status, err["error"]["code"]) == (409, "CASE_CLOSED")


def test_case_validation(app: Any) -> None:
    sid = _snapshot(app)
    assert _send(app, "POST", "/cases", {"title": "", "question": "q"})[0] == 400
    cid = _send(app, "POST", "/cases", {"title": "t", "question": "q"})[1]["case_id"]
    assert _send(app, "POST", f"/cases/{cid}/items", {"snapshot_id": sid, "kind": "spaceship", "ref": "x"})[0] == 400  # fmt: skip
    status, err = _send(app, "POST", f"/cases/{cid}/items", {"snapshot_id": "s-00000000000000000000", "kind": "gateway", "ref": "x"})  # fmt: skip
    assert (status, err["error"]["code"]) == (404, "UNKNOWN_SNAPSHOT")
    status, err = _get(app, "/cases/c-0000000000000000")
    assert (status, err["error"]["code"]) == (404, "UNKNOWN_CASE")


# --- the change log and authorization ---------------------------------------------------


def test_every_change_is_in_the_review_log(app: Any) -> None:
    sid = _snapshot(app)
    ref = _finding(app, sid)
    cid = _send(app, "POST", "/cases", {"title": "t", "question": "q"})[1]["case_id"]
    item = _send(app, "POST", f"/cases/{cid}/items", {"snapshot_id": sid, "kind": "finding", "ref": ref})[1]  # fmt: skip
    _send(app, "POST", f"/cases/{cid}/notes", {"body": "n"})
    _send(app, "DELETE", f"/cases/{cid}/items/{item['item_id']}")
    _send(app, "PATCH", f"/cases/{cid}", {"title": "t2"})
    _dispose(app, sid, "finding", ref, "in_review")
    log = _get(app, "/review-log")[1]["entries"]  # newest first
    assert [e["action"] for e in log] == ["disposition.set", "case.update", "case.item_remove", "case.note", "case.item_add", "case.create"]  # fmt: skip
    assert {e["actor"] for e in log} == {"OPS01"}
    update = log[1]
    assert (update["before"]["title"], update["after"]["title"]) == ("t", "t2")
    mine = _get(app, f"/review-log?case_id={cid}")[1]["entries"]
    # All six: the case's own five, and the disposition of the finding it
    # held (a removed item stays in the case's record, AG33).
    assert [e["action"] for e in mine] == [e["action"] for e in log]


@pytest.mark.parametrize(("key", "code"), [(aw.TRADER_KEY, "ROLE_DENIED"), (aw.MARKET_MAKER_KEY, "ROLE_DENIED"), (aw.READ_ONLY_KEY, "READ_ONLY")])  # fmt: skip
def test_only_admin_keys_read_or_write_review_state(app: Any, key: str, code: str) -> None:  # fmt: skip
    sid = _snapshot(app)
    ref = _finding(app, sid)
    cid = _send(app, "POST", "/cases", {"title": "t", "question": "q"})[1]["case_id"]
    attempts = [
        ("POST", "/dispositions", {"snapshot_id": sid, "subject": {"kind": "finding", "ref": ref}, "state": "explained", "reason": "r"}),  # fmt: skip
        ("GET", f"/dispositions?snapshot_id={sid}", None),
        ("POST", "/cases", {"title": "t", "question": "q"}),
        ("GET", "/cases", None),
        ("GET", f"/cases/{cid}", None),
        ("PATCH", f"/cases/{cid}", {"status": "closed"}),
        ("POST", f"/cases/{cid}/items", {"snapshot_id": sid, "kind": "gateway", "ref": aw.T2}),  # fmt: skip
        ("POST", f"/cases/{cid}/notes", {"body": "n"}),
        ("GET", "/review-log", None),
    ]
    for method, path, body in attempts:
        status, err = _send(app, method, path, body, key)
        assert (status, err["error"]["code"]) == (403, code), (method, path)
    assert (
        len(_get(app, "/review-log")[1]["entries"]) == 1
    )  # only the case.create above


def test_review_state_lives_only_in_its_own_database(app: Any, base: World) -> None:  # fmt: skip
    sid = _snapshot(app)
    ref = _finding(app, sid)
    store = Path(app.state.audit.store)
    before_store = {f: f.stat().st_mtime_ns for f in store.rglob("*") if f.is_file()}
    before_data = _tree_hash(base.data)
    cid = _send(app, "POST", "/cases", {"title": "t", "question": "q"})[1]["case_id"]
    _send(app, "POST", f"/cases/{cid}/items", {"snapshot_id": sid, "kind": "finding", "ref": ref})  # fmt: skip
    _dispose(app, sid, "finding", ref, "escalated")
    changed = {f for f in store.rglob("*") if f.is_file() and before_store.get(f) != f.stat().st_mtime_ns}  # fmt: skip
    assert changed and {f.name for f in changed} <= {REVIEW_DB, f"{REVIEW_DB}-wal", f"{REVIEW_DB}-shm", f"{REVIEW_DB}-journal"}  # fmt: skip
    assert all(f.parent == store for f in changed)
    assert _tree_hash(base.data) == before_data
