"""The worker, its jobs and the job API (Audit GUI AG9, design §7.3, §8,
§11.2 scenarios 8 and 10).

Most tests run the worker's job code in this process (``run_jobs``: the
test app starts no worker); the ones about the process itself -- killing
it, and the API never reconstructing -- start the real worker process.
"""

from __future__ import annotations

import os
import signal
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from edumatcher.audit.service import build as build_module
from edumatcher.audit.service import generations, worker
from edumatcher.audit.service.session import AuditService, WorkerLauncher
from tests.audit_gui_world import World, build, make_audit_app, run_jobs
from tests.test_api_gateway_audit import _all_events, _get, _post


def _pin(app: Any) -> dict[str, Any]:
    status, body = _post(app, "/snapshots", {"collection_id": "world"})
    assert status == 201, body
    return body


def _job(app: Any, job_id: str) -> dict[str, Any]:
    status, body = _get(app, f"/jobs/{job_id}")
    assert status == 200, body
    return body


def _until(check: Any, what: str, timeout: float = 30.0) -> Any:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        got = check()
        if got:
            return got
        time.sleep(0.05)
    raise AssertionError(f"timed out waiting for {what}")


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


def _snapshot_dir(app: Any, sid: str) -> Path:
    return Path(app.state.audit.store) / "snapshots" / sid


def _scratch(app: Any) -> list[Path]:
    root = Path(app.state.audit.store) / "scratch"
    return sorted(root.iterdir()) if root.exists() else []


def test_worker_memory_limit_allows_startup_address_space() -> None:
    import subprocess
    import sys

    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            "from edumatcher.audit.service.worker import _limit_memory; "
            "_limit_memory(4096)",
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_queued_jobs_fail_when_worker_exits_before_claiming(app: Any) -> None:
    body = _pin(app)
    service = app.state.audit
    launcher = WorkerLauncher(Path(service.store), ["--memory-mb", "-1"])
    service.launcher = launcher
    launcher.ensure()
    try:
        pid = launcher.pid
        assert pid is not None
        _until(lambda: launcher.exit_code is not None, "the worker to exit")

        lost = service.reconcile()
        job = service.jobs.get(body["prepare"]["job_id"])

        assert job is not None
        assert (job.state, job.reason) == ("failed", "WORKER_LOST")
        assert "exit code 1" in (job.detail or "")
        assert [ended.job_id for ended in lost] == [job.job_id]
        assert launcher.pid == pid, "reconciliation restarted the failed worker"
    finally:
        launcher.stop()


# --- Preparing ------------------------------------------------------------------


def test_pinning_queues_prepare_and_reads_wait_for_it(app: Any) -> None:
    body = _pin(app)
    sid = body["snapshot_id"]
    assert body["generation"] is None
    prepare = body["prepare"]
    assert (prepare["kind"], prepare["state"], prepare["progress"]) == (
        "prepare",
        "queued",
        None,
    )
    status, err = _get(app, f"/events?snapshot_id={sid}")
    assert (status, err["error"]["code"], err["error"]["job_id"]) == (409, "NOT_PREPARED", prepare["job_id"])  # fmt: skip
    assert run_jobs(app) == 1
    job = _job(app, prepare["job_id"])
    assert (job["state"], job["result_id"], job["reason"]) == (
        "succeeded",
        prepare["job_id"],
        None,
    )
    status, result = _get(app, f"/results/{prepare['job_id']}")
    assert status == 200 and result["content"]["generation"] == 1
    status, snap = _get(app, f"/snapshots/{sid}")
    assert (snap["generation"], snap["prepare"]["state"]) == (1, "succeeded")
    status, page = _get(app, f"/events?snapshot_id={sid}")
    assert (status, page["generation"]) == (200, 1)
    assert _scratch(app) == []


def test_each_job_kind_is_accepted_and_identical_requests_share_a_job(app: Any) -> None:
    sid = _pin(app)["snapshot_id"]
    run_jobs(app)
    for kind in ("prepare", "verify", "forensics_import"):
        status, job = _post(app, "/jobs", {"kind": kind, "snapshot_id": sid})
        assert status == 202, job
    status, a = _post(app, "/jobs", {"kind": "verify", "snapshot_id": sid})
    status, b = _post(app, "/jobs", {"kind": "verify", "snapshot_id": sid})
    assert a["job_id"] == b["job_id"]
    # A prepared snapshot's prepare is answered by the job that prepared it.
    status, again = _post(app, "/jobs", {"kind": "prepare", "snapshot_id": sid})
    assert (again["state"], again["result_id"]) == ("succeeded", again["job_id"])


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"kind": "reindex", "snapshot_id": "s-0123456789abcdef0123"}, "kind"),
        ({"kind": "verify", "snapshot_id": "s-0123456789abcdef0123", "options": {"force": True}}, "options.force"),  # fmt: skip
        ({"kind": "prepare", "snapshot_id": "s-0123456789abcdef0123", "options": {"deep": 1}}, None),  # fmt: skip
        (
            {
                "kind": "prepare",
                "snapshot_id": "s-0123456789abcdef0123",
                "path": "/etc",
            },
            None,
        ),
    ],
)
def test_unknown_kinds_and_options_are_400(
    app: Any, body: dict[str, Any], field: str | None
) -> None:
    status, err = _post(app, "/jobs", body)
    assert (status, err["error"]["code"]) == (400, "VALIDATION")
    if field == "options.force":
        assert err["error"]["field"] == field


def test_jobs_of_unknown_things_are_404(app: Any) -> None:
    status, err = _post(
        app, "/jobs", {"kind": "verify", "snapshot_id": "s-0123456789abcdef0123"}
    )
    assert (status, err["error"]["code"]) == (404, "UNKNOWN_SNAPSHOT")
    for method, path in (
        ("GET", "/jobs/j-nope"),
        ("POST", "/jobs/j-nope/cancel"),
        ("GET", "/results/j-nope"),
    ):
        status, err = _get(app, path) if method == "GET" else _post(app, path, {})
        assert (status, err["error"]["code"]) == (404, "UNKNOWN_JOB"), path


def test_a_result_is_only_for_a_succeeded_job(app: Any) -> None:
    sid = _pin(app)["snapshot_id"]
    run_jobs(app)
    status, job = _post(app, "/jobs", {"kind": "verify", "snapshot_id": sid})
    status, err = _get(app, f"/results/{job['job_id']}")
    assert (status, err["error"]["code"], err["error"]["state"]) == (
        409,
        "JOB_NOT_SUCCEEDED",
        "queued",
    )


# --- Generations: rebuilds never move a reader (scenario 8) ------------------------


def test_a_rebuild_publishes_a_new_generation_and_keeps_the_previous(app: Any) -> None:
    sid = _pin(app)["snapshot_id"]
    run_jobs(app)
    for expected in (2, 3):
        status, job = _post(app, "/jobs", {"kind": "prepare", "snapshot_id": sid, "options": {"force": True}})  # fmt: skip
        assert status == 202
        run_jobs(app)
        assert (
            _get(app, f"/results/{job['job_id']}")[1]["content"]["generation"]
            == expected
        )
    gens = sorted(p.name for p in (_snapshot_dir(app, sid) / "generations").iterdir())
    assert gens == ["2", "3"]


def test_a_read_during_a_rebuild_stays_on_its_generation(app: Any) -> None:
    sid = _pin(app)["snapshot_id"]
    run_jobs(app)
    whole = _all_events(app, sid)
    status, first = _get(app, f"/events?snapshot_id={sid}&limit=100")
    assert first["generation"] == 1
    _post(
        app,
        "/jobs",
        {"kind": "prepare", "snapshot_id": sid, "options": {"force": True}},
    )
    run_jobs(app)
    status, second = _get(app, f"/events?snapshot_id={sid}&limit=1000&after={first['next_cursor']}")  # fmt: skip
    assert (status, second["generation"]) == (200, 1)
    assert [e["key"] for e in first["events"] + second["events"]][: len(whole)] == [e["key"] for e in whole][: 100 + second["count"]]  # fmt: skip
    # Two rebuilds later the first generation is gone: said so, not moved.
    for _ in range(2):
        _post(
            app,
            "/jobs",
            {"kind": "prepare", "snapshot_id": sid, "options": {"force": True}},
        )
        run_jobs(app)
    status, err = _get(
        app, f"/events?snapshot_id={sid}&limit=1000&after={first['next_cursor']}"
    )
    assert (status, err["error"]["code"], err["error"]["generation"]) == (
        409,
        "GENERATION_EXPIRED",
        1,
    )


# --- Cancel, time-out, failure: nothing partial (scenario 10) -----------------------


def test_cancelling_a_running_prepare_publishes_nothing(
    app: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(worker.STALL_ENV, "20")
    body = _pin(app)
    job_id = body["prepare"]["job_id"]
    runner = threading.Thread(target=run_jobs, args=(app,))
    runner.start()
    _until(
        lambda: _job(app, job_id)["state"] == "running" and _scratch(app),
        "the job to run",
    )
    status, after = _post(app, f"/jobs/{job_id}/cancel", {})
    assert (status, after["state"]) == (202, "running")
    runner.join(timeout=20)
    job = _job(app, job_id)
    assert (job["state"], job["reason"]) == ("cancelled", "CANCELLED")
    assert generations.current(_snapshot_dir(app, body["snapshot_id"])) is None
    assert _scratch(app) == []


def test_a_job_out_of_time_fails_and_publishes_nothing(app: Any) -> None:
    body = _pin(app)
    worker.run_pending(app.state.audit.store, timeout_s=0.0)
    job = _job(app, body["prepare"]["job_id"])
    assert (job["state"], job["reason"]) == ("failed", "TIMEOUT")
    assert generations.current(_snapshot_dir(app, body["snapshot_id"])) is None
    assert _scratch(app) == []


def test_a_failed_rebuild_keeps_the_last_generation_and_a_retry_is_clean(
    app: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    sid = _pin(app)["snapshot_id"]
    run_jobs(app)
    snapshot_dir = _snapshot_dir(app, sid)
    before = sorted(p.name for p in (snapshot_dir / "generations" / "1").iterdir())

    def broken(snapshot: Any, out: Path, report: Any) -> dict[str, Any]:
        out.mkdir(parents=True)
        (out / "events.db").write_text("half written")
        raise RuntimeError("disk on fire")

    monkeypatch.setattr(worker, "build_generation", broken)
    status, job = _post(app, "/jobs", {"kind": "prepare", "snapshot_id": sid, "options": {"force": True}})  # fmt: skip
    run_jobs(app)
    failed = _job(app, job["job_id"])
    assert (failed["state"], failed["reason"]) == ("failed", "JOB_ERROR")
    assert "disk on fire" in failed["detail"]
    assert generations.current(snapshot_dir) == 1
    assert (
        sorted(p.name for p in (snapshot_dir / "generations" / "1").iterdir()) == before
    )
    assert _scratch(app) == []
    assert _get(app, f"/events?snapshot_id={sid}")[0] == 200
    monkeypatch.setattr(worker, "build_generation", build_module.build_generation)
    status, retry = _post(app, "/jobs", {"kind": "prepare", "snapshot_id": sid, "options": {"force": True}})  # fmt: skip
    assert retry["job_id"] != job["job_id"]
    run_jobs(app)
    assert generations.current(snapshot_dir) == 2
    assert sorted(p.name for p in (snapshot_dir / "generations").iterdir()) == [
        "1",
        "2",
    ]


#: A worker child under its own memory cap: a build that needs more than the
#: cap ends as a failed job naming the error, not as an exhausted host.
_CAPPED = """
import json, sys
from pathlib import Path
from edumatcher.audit.service import worker
from edumatcher.audit.service.jobs import JobStore
store = Path(sys.argv[1])
def greedy(snapshot, out, report):
    out.mkdir(parents=True)
    return {"held": bytearray(1024 * 1024 * 1024)}
worker.build_generation = greedy
worker._limit_memory(256)  # 256 MiB above the worker's startup size
jobs = JobStore(store / "jobs.db")
job = jobs.claim(0)
worker.run_job(store, jobs, job, timeout_s=60, min_free_mb=1)
done = jobs.get(job.job_id)
print(json.dumps({"state": done.state, "reason": done.reason, "detail": done.detail}))
"""


def test_a_build_over_the_memory_cap_fails_its_job_visibly(app: Any) -> None:
    """Design §11.1: worker memory is bounded, "with a visible failure
    rather than host exhaustion". The cap is the worker's real
    ``RLIMIT_AS``; the job ends failed with the error named."""
    import json
    import subprocess
    import sys

    sid = _pin(app)["snapshot_id"]
    store = Path(app.state.audit.store)
    proc = subprocess.run([sys.executable, "-c", _CAPPED, str(store)], capture_output=True, text=True, timeout=120, check=False)  # fmt: skip
    assert proc.returncode == 0, proc.stderr[-2000:]
    done = json.loads(proc.stdout.strip().splitlines()[-1])
    assert (done["state"], done["reason"]) == ("failed", "JOB_ERROR"), done
    assert done["detail"].startswith("MemoryError"), done
    assert generations.current(_snapshot_dir(app, sid)) is None
    assert _scratch(app) == []


def test_too_little_disk_is_unavailable(app: Any) -> None:
    body = _pin(app)
    worker.run_pending(app.state.audit.store, min_free_mb=10**12)
    job = _job(app, body["prepare"]["job_id"])
    assert (job["state"], job["reason"]) == ("unavailable", "DISK_LOW")


# --- verify and forensics_import ------------------------------------------------------


def test_verify_reports_each_pinned_file_and_the_manifest_now(tmp_path: Path) -> None:
    world = build(tmp_path / "w", rotated=True)
    app = make_audit_app(world)
    sid = _pin(app)["snapshot_id"]
    run_jobs(app)
    status, job = _post(app, "/jobs", {"kind": "verify", "snapshot_id": sid})
    run_jobs(app)
    content = _get(app, f"/results/{job['job_id']}")[1]["content"]
    assert {f["state"] for f in content["files"]} == {"ok"}
    assert content["manifest"]["state"] == "absent" and content["checked_at"]
    part = next(world.data.glob("audit/audit-*.log"))
    part.write_text(part.read_text().replace("TRADER02", "TRADER09", 1))
    status, job = _post(app, "/jobs", {"kind": "verify", "snapshot_id": sid})
    run_jobs(app)
    states = {f["name"]: f["state"] for f in _get(app, f"/results/{job['job_id']}")[1]["content"]["files"]}  # fmt: skip
    assert states[f"audit/{part.name}"] == "changed"


def test_forensics_import_checks_a_report_against_the_snapshot(tmp_path: Path) -> None:
    world = build(tmp_path / "w", forensics_report=True)
    app = make_audit_app(world)
    sid = _pin(app)["snapshot_id"]
    run_jobs(app)
    status, job = _post(app, "/jobs", {"kind": "forensics_import", "snapshot_id": sid})
    run_jobs(app)
    content = _get(app, f"/results/{job['job_id']}")[1]["content"]
    assert (content["available"], content["inputs_match"]) == (True, True)
    assert content["sha256"] == content["pinned_sha256"]
    assert content["statuses"]["FAIL"] == 1
    assert world.forensics_report is not None
    world.forensics_report.unlink()
    status, job = _post(app, "/jobs", {"kind": "forensics_import", "snapshot_id": sid})
    run_jobs(app)
    gone = _job(app, job["job_id"])
    assert (gone["state"], gone["reason"]) == ("unavailable", "NOT_ATTACHED")


# --- The real worker process ------------------------------------------------------


@pytest.fixture
def launched(base: World, tmp_path: Path) -> Iterator[Any]:
    """The app with a real worker process, as the gateway runs it."""
    application = make_audit_app(base)
    store = tmp_path / "store"
    launcher = WorkerLauncher(store)
    application.state.audit = AuditService(application.state.audit.collections.values(), store, launcher)  # fmt: skip
    try:
        yield application
    finally:
        launcher.stop()


def test_killing_the_worker_fails_its_job_with_a_reason(
    launched: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(worker.STALL_ENV, "60")
    started = time.monotonic()
    body = _pin(launched)
    job_id = body["prepare"]["job_id"]
    running = _until(lambda: (j := _job(launched, job_id))["state"] == "running" and j, "the worker to run it")  # fmt: skip
    assert running["heartbeat_at"]
    # The worker beats while it works.
    beat = running["heartbeat_at"]
    _until(
        lambda: _job(launched, job_id)["heartbeat_at"] != beat,
        "a second heartbeat",
        3.0,
    )
    assert time.monotonic() - started < 15
    service = launched.state.audit
    pid = service.launcher.pid
    assert pid is not None and _until(lambda: _scratch(launched), "its scratch")
    os.kill(pid, signal.SIGKILL)
    _until(lambda: service.launcher.pid != pid or not service.launcher.alive(pid), "the worker to die")  # fmt: skip
    job = _job(launched, job_id)  # the read reconciles
    assert (job["state"], job["reason"]) == ("failed", "WORKER_LOST")
    assert _scratch(launched) == []
    assert generations.current(_snapshot_dir(launched, body["snapshot_id"])) is None


def test_the_api_process_never_reconstructs(
    launched: Any, base: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every read is served from the worker's generation: the replay
    pipeline and the market build are poisoned in this (the API) process."""
    from edumatcher.audit.replay import facts, pipeline
    from edumatcher.audit.service import market

    def poisoned(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("the API process reconstructed")

    monkeypatch.setattr(facts, "normalise", poisoned)
    monkeypatch.setattr(pipeline.Reconstruction, "__init__", poisoned)
    monkeypatch.setattr(market.MarketModel, "__init__", poisoned)
    monkeypatch.setattr(build_module, "build_generation", poisoned)
    t0 = time.monotonic()
    body = _pin(launched)
    ack = time.monotonic() - t0
    sid = body["snapshot_id"]
    _until(
        lambda: _job(launched, body["prepare"]["job_id"])["state"] == "succeeded",
        "prepare",
    )
    assert ack < 5
    for path in (
        f"/events?snapshot_id={sid}",
        f"/findings?snapshot_id={sid}",
        f"/market/AAA/heatmap?snapshot_id={sid}",
        f"/market/AAA/lifelines?snapshot_id={sid}",
        f"/stories/order/{base.orders['layer_1']}?snapshot_id={sid}",
    ):
        status, page = _get(launched, path)
        assert status == 200, (path, page)
    # Job acknowledgement: well under a second once pinned.
    t0 = time.monotonic()
    status, _ = _post(launched, "/jobs", {"kind": "verify", "snapshot_id": sid})
    assert status == 202 and time.monotonic() - t0 < 1.0


def test_the_worker_process_reruns_and_answers_a_queue(
    launched: Any, base: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AG20 in the real worker: the re-run patches clocks and persistence,
    which is why it runs there and never in the API process."""
    from edumatcher.audit.replay import rerun as replay_rerun

    def poisoned(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("the API process re-ran the trail")

    monkeypatch.setattr(replay_rerun.Rerun, "run", poisoned)
    body = _pin(launched)
    sid = body["snapshot_id"]
    _until(lambda: _job(launched, body["prepare"]["job_id"])["state"] == "succeeded", "prepare")  # fmt: skip
    ids = []
    for kind, options in (("rerun", {}), ("queue", {"order": base.orders["open_sell_2"]})):  # fmt: skip
        status, job = _post(launched, "/jobs", {"kind": kind, "snapshot_id": sid, "options": options})  # fmt: skip
        assert status == 202, job
        ids.append(job["job_id"])
    for job_id in ids:
        done = _until(lambda: (j := _job(launched, job_id))["state"] not in ("queued", "running") and j, "the job")  # fmt: skip
        assert done["state"] == "succeeded", done
    assert _get(launched, f"/results/{ids[0]}")[1]["content"]["verdict"] == "agree"
    queue = _get(launched, f"/results/{ids[1]}")[1]["content"]
    assert (queue["rows"][0]["position"], queue["validity"]["state"]) == (2, "exact")
    assert _scratch(launched) == []


def test_a_job_never_carries_a_host_path(app: Any, base: World) -> None:
    sid = _pin(app)["snapshot_id"]
    run_jobs(app)
    status, job = _post(app, "/jobs", {"kind": "verify", "snapshot_id": sid})
    run_jobs(app)
    status, result = _get(app, f"/results/{job['job_id']}")
    assert str(base.data) not in str(job) + str(result)
