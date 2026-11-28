"""Re-run and queue jobs (Audit GUI AG20, design §9.4.2, §7.3; §11.2
scenario 9).

The worker re-executes the snapshot's commands through a fresh engine
(``audit.replay.rerun``) in a private data directory, and answers queue
questions over that re-run (``audit.replay.queue``). Expectations come from
the world's tables and its script, never from what the jobs print.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

import pytest

from edumatcher.audit.replay import rerun as replay_rerun
from edumatcher.audit.service import worker
from edumatcher.audit.service.session import AuditService
from tests import audit_gui_world as aw
from tests.audit_gui_world import World, build, make_audit_app, run_jobs
from tests.test_api_gateway_audit import _get, _post, _snapshot

#: The opening call's sell orders at 100.00 on AAA, in the order they were
#: submitted (the world's script): price-time priority is this order.
CALL_SELLS = ("open_sell_1", "open_sell_2")


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> World:
    return build(tmp_path_factory.mktemp("audit-world"))


@pytest.fixture
def app(base: World, tmp_path: Path) -> Any:
    """A fresh derivative store per test, over the shared recorded world."""
    application = make_audit_app(base)
    application.state.audit = AuditService(
        application.state.audit.collections.values(), tmp_path / "store"
    )
    return application


def _submit(app: Any, kind: str, sid: str, **options: Any) -> dict[str, Any]:
    status, job = _post(app, "/jobs", {"kind": kind, "snapshot_id": sid, "options": options})  # fmt: skip
    assert status == 202, job
    return job


def _run(app: Any, kind: str, sid: str, **options: Any) -> dict[str, Any]:
    """Submit, run in this process, and read the job back."""
    job = _submit(app, kind, sid, **options)
    run_jobs(app)
    status, done = _get(app, f"/jobs/{job['job_id']}")
    assert status == 200, done
    return done


def _result(app: Any, job: dict[str, Any]) -> dict[str, Any]:
    assert job["state"] == "succeeded", job
    status, body = _get(app, f"/results/{job['job_id']}")
    assert status == 200, body
    assert body["kind"] == job["kind"]
    return dict(body["content"])


def _scratch(app: Any) -> list[Path]:
    root = Path(app.state.audit.store) / "scratch"
    return sorted(root.iterdir()) if root.exists() else []


# --- re-run -------------------------------------------------------------------


def test_an_eligible_snapshot_reruns_with_no_difference(app: Any, base: World) -> None:
    sid = _snapshot(app)
    content = _result(app, _run(app, "rerun", sid))
    assert content["verdict"] == "agree"
    assert {c: v["count"] for c, v in content["checks"].items()} == {"E1": 0, "E2": 0, "E4": 0}  # fmt: skip
    assert content["first_divergence"] is None and content["diverged_at_end"] == []
    # Every recorded command went through the fresh engine.
    topics = replay_rerun.command_topics()
    log = (base.data / "audit.log").read_text().splitlines()
    recorded = [ln.split("] [", 2)[1] for ln in log if ln.startswith("[")]
    assert content["commands"] == sum(t in topics for t in recorded)
    # The trail ends with the engine's shutdown: the persisted book is compared.
    assert content["book"] == {"checked": True, "reason": None}
    assert content["versions"]["run"] and content["versions"]["rerun"]
    assert _scratch(app) == []


# --- queue --------------------------------------------------------------------


def test_an_order_s_queue_follows_price_time_priority(app: Any, base: World) -> None:
    sid = _snapshot(app)
    target = "open_sell_2"
    content = _result(app, _run(app, "queue", sid, order=base.orders[target]))
    assert content["validity"] == {"state": "exact", "invalid_from": None, "withheld": 0}  # fmt: skip
    first = content["rows"][0]
    # Price-time: every earlier order at its price and side is ahead of it.
    ahead = CALL_SELLS[: CALL_SELLS.index(target)]
    assert (first["position"], first["of"]) == (len(ahead) + 1, len(CALL_SELLS))
    assert first["ahead_qty"] == sum(aw.LIVES[n].qty for n in ahead)
    assert [(a["order_id"], a["gateway"], a["qty"]) for a in first["ahead"]] == [
        (base.orders[n], aw.LIVES[n].gateway, aw.LIVES[n].qty) for n in ahead
    ]
    assert content["target"]["order_id"] == base.orders[target]
    assert content["verdict"].startswith("verdict: filled in full")


def test_a_level_s_queue_lists_its_orders_in_priority(app: Any, base: World) -> None:
    sid = _snapshot(app)
    content = _result(app, _run(app, "queue", sid, symbol="AAA", price_ticks=10000, side="SELL"))  # fmt: skip
    full = max(content["rows"], key=lambda r: len(r["orders"]))
    assert [(o["order_id"], o["gateway"], o["qty"]) for o in full["orders"]] == [
        (base.orders[n], aw.LIVES[n].gateway, aw.LIVES[n].qty) for n in CALL_SELLS
    ]
    assert content["rows"][-1]["orders"] == []


def test_queue_labels_can_be_anonymised(app: Any, base: World) -> None:
    sid = _snapshot(app)
    content = _result(app, _run(app, "queue", sid, order=base.orders["open_sell_2"], anonymise=True))  # fmt: skip
    (ahead,) = content["rows"][0]["ahead"]
    assert ahead["gateway"] == "gateway A" and ahead["order_id"] is None
    assert aw.LIVES["open_sell_1"].gateway not in str(content)


# --- refusals -----------------------------------------------------------------


def _headless(world: World) -> None:
    """Cut the trail's head: it no longer begins at an engine start."""
    log = world.data / "audit.log"
    lines = log.read_text(encoding="utf-8").splitlines(keepends=True)
    start = next(i for i, ln in enumerate(lines) if "[system.startup]" in ln)
    log.write_text("".join(lines[start + 1 :]), encoding="utf-8")


@pytest.mark.parametrize(
    ("variant", "reason"),
    [("gap", "SEQUENCE_GAP"), ("no_config", "NO_RECORDED_CONFIG"), ("headless", "NO_ENGINE_START")],  # fmt: skip
)
@pytest.mark.parametrize("kind", ["rerun", "queue"])
def test_without_what_the_rerun_needs_the_job_is_unavailable(
    tmp_path: Path, variant: str, reason: str, kind: str
) -> None:
    world = build(tmp_path / "w", **({} if variant == "headless" else {variant: True}))
    if variant == "headless":
        _headless(world)
    app = make_audit_app(world)
    sid = _snapshot(app)
    options = {"order": world.orders["open_sell_2"]} if kind == "queue" else {}
    job = _run(app, kind, sid, **options)
    assert (job["state"], job["reason"]) == ("unavailable", reason), job
    assert job["detail"] and job["result_id"] is None
    assert (
        _get(app, f"/results/{job['job_id']}")[1]["error"]["code"]
        == "JOB_NOT_SUCCEEDED"
    )
    assert _scratch(app) == []


def test_an_order_not_in_the_trail_is_unavailable(app: Any) -> None:
    sid = _snapshot(app)
    job = _run(app, "queue", sid, order="f" * 32)
    assert (job["state"], job["reason"]) == ("unavailable", "UNKNOWN_ENTITY")


# --- divergence (scenario 9) --------------------------------------------------


def _plant_divergence(world: World) -> None:
    """The stop cascade's first print is recorded as 21 shares for stop_1's
    20: the fresh engine prints 20, so AAA (and only AAA: the push and its
    cascade are one AAA command) diverges there."""
    log = world.data / "audit.log"
    seller = f'"sell_order_id": "{world.orders["stop_1"]}"'
    lines = log.read_text(encoding="utf-8").splitlines(keepends=True)
    (i,) = [
        i for i, ln in enumerate(lines) if "[trade.executed]" in ln and seller in ln
    ]
    assert '"quantity": 20' in lines[i]
    lines[i] = lines[i].replace('"quantity": 20', '"quantity": 21')
    log.write_text("".join(lines), encoding="utf-8")


def test_a_divergence_invalidates_every_later_queue_result(tmp_path: Path) -> None:
    world = build(tmp_path / "w")
    _plant_divergence(world)
    app = make_audit_app(world)
    sid = _snapshot(app)
    rerun = _result(app, _run(app, "rerun", sid))
    assert rerun["verdict"] == "differ"
    first = rerun["first_divergence"]
    assert (first["check"], first["symbols"]) == ("E2", ["AAA"])

    # stop_bid rested before the cascade, which then filled it.
    content = _result(app, _run(app, "queue", sid, order=world.orders["stop_bid"]))
    validity = content["validity"]
    assert validity["state"] == "invalidated" and validity["withheld"] >= 1
    assert validity["invalid_from"]["ts"] == first["ts"]
    # Only what stood before the divergence is shown; no verdict after it.
    assert [r["ts"] for r in content["rows"]] and all(r["ts"] < first["ts"] for r in content["rows"])  # fmt: skip
    assert content["verdict"] is None
    # A question about a symbol that never diverged stays exact.
    other = _result(app, _run(app, "queue", sid, order=world.orders["iceberg"]))
    assert other["validity"]["state"] == "exact"


# --- isolation and cleanup ----------------------------------------------------


def test_no_production_socket_or_state_path_is_touched(
    app: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sid = _snapshot(app)
    cwd, data, tmp = (tmp_path / n for n in ("cwd", "data", "tmp"))
    for d in (cwd, data, tmp):
        d.mkdir()
    monkeypatch.chdir(cwd)
    monkeypatch.setenv("DATA_DIR", str(data))
    monkeypatch.setenv("EDUMATCHER_DATA_DIR", str(data))
    monkeypatch.setattr(tempfile, "tempdir", str(tmp))
    import zmq

    def refused(*_: Any, **__: Any) -> Any:
        raise AssertionError("the re-run opened a socket")

    monkeypatch.setattr(zmq.Context, "socket", refused)
    job = _run(app, "rerun", sid)
    assert job["state"] == "succeeded", job
    assert [list(d.iterdir()) for d in (cwd, data, tmp)] == [[], [], []]
    assert _scratch(app) == []


def test_scratch_is_removed_when_the_rerun_fails(
    app: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    sid = _snapshot(app)

    def broken(self: Any) -> None:
        raise RuntimeError("planted failure")

    monkeypatch.setattr(replay_rerun.Rerun, "run", broken)
    job = _run(app, "rerun", sid)
    assert (job["state"], job["reason"]) == ("failed", "JOB_ERROR")
    assert "planted failure" in job["detail"]
    assert _scratch(app) == []


def test_scratch_is_removed_when_the_job_is_cancelled(
    app: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    sid = _snapshot(app)
    job = _submit(app, "rerun", sid)
    seen: list[list[Path]] = []

    def cancel_during(self: Any) -> None:
        seen.append(_scratch(app))
        _post(app, f"/jobs/{job['job_id']}/cancel", {})
        self.observers[0](None)  # the next step's report sees the cancel

    monkeypatch.setattr(replay_rerun.Rerun, "run", cancel_during)
    run_jobs(app)
    done = _get(app, f"/jobs/{job['job_id']}")[1]
    assert (done["state"], done["reason"]) == ("cancelled", "CANCELLED")
    assert seen and seen[0] and _scratch(app) == []


# --- validation ---------------------------------------------------------------


@pytest.mark.parametrize(
    "options",
    [
        {},  # a queue asks about an order or a level
        {"order": "a" * 32, "symbol": "AAA", "price_ticks": 10000},
        {"symbol": "AAA"},
        {"price_ticks": 10000},
        {"order": "not-an-order"},
        {"symbol": "AAA", "price_ticks": 10000, "side": "UP"},
        {"order": "a" * 32, "force": True},
    ],
)
def test_a_queue_request_names_one_order_or_one_level(app: Any, options: dict[str, Any]) -> None:  # fmt: skip
    sid = _snapshot(app)
    status, body = _post(app, "/jobs", {"kind": "queue", "snapshot_id": sid, "options": options})  # fmt: skip
    assert status == 400, body


def test_a_rerun_takes_no_queue_options(app: Any) -> None:
    sid = _snapshot(app)
    status, _ = _post(app, "/jobs", {"kind": "rerun", "snapshot_id": sid, "options": {"order": "a" * 32}})  # fmt: skip
    assert status == 400


def test_a_level_of_an_unknown_symbol_is_404(app: Any) -> None:
    sid = _snapshot(app)
    status, body = _post(app, "/jobs", {"kind": "queue", "snapshot_id": sid, "options": {"symbol": "ZZZ", "price_ticks": 1}})  # fmt: skip
    assert (status, body["error"]["code"]) == (404, "UNKNOWN_ENTITY")


def test_the_worker_knows_both_kinds() -> None:
    from edumatcher.audit.service import jobs

    assert {jobs.RERUN, jobs.QUEUE} <= jobs.KINDS
    assert worker.JOB_TIMEOUT_S > 0
