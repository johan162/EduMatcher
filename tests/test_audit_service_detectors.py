"""The behavioural detector framework (Audit GUI AG26, design §4.3, §8 `scan`).

A trivial test detector proves the framework: it reads no evidence, its
value per (key, window) comes from a table the test sets, so every window,
baseline, comparison and group below is worked out from the contract, not
from the code. The framework's duties are:

- a detector declares ID/version, rule, eligibility, formulas, thresholds,
  windows, minimum samples, clock basis and gap policy;
- results carry the six states, and "no candidates" only for `completed`;
- a baseline is the same key's **earlier** eligible windows (this scan's,
  and earlier sessions' from the baseline store); a later one is refused;
- grouping is deterministic; the number of comparisons is reported;
- a window overlapping a recording gap is excluded, and the result says so.
"""

from __future__ import annotations

import random
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Any, ClassVar

import pytest

from edumatcher.audit.service import jobs as jobs_module
from edumatcher.audit.service.detectors import baselines, grouping, registry, scan
from edumatcher.audit.service.detectors.contract import (
    COMPLETED,
    FAILED,
    INSUFFICIENT_DATA,
    NOT_RUN,
    RUNNING,
    STATES,
    UNSUPPORTED,
    Baseline,
    Detector,
    Measurement,
    Parameter,
    ScanContext,
    Spec,
    Verdict,
)
from edumatcher.audit.service.market import epoch_ns
from edumatcher.audit.service.session import AuditService
from edumatcher.models.generated.order import TOPIC_ORDER_NEW
from tests.audit_gui_world import World, build, make_audit_app, run_jobs
from tests.test_api_gateway_audit import _get, _post, _snapshot

S = 1_000_000_000
WINDOW = 10 * S


class Table(Detector):
    """Value of (key, window index) from ``VALUES`` (default 1.0); a window
    qualifies when its value is at least ``ratio`` x the baseline's mean
    and at least ``floor``."""

    spec: ClassVar[Spec] = Spec(
        id="test.table",
        version="1",
        rule="A key's value in a window is at least `ratio` times its earlier windows' mean, and at least `floor`.",  # fmt: skip
        requires=(TOPIC_ORDER_NEW,),
        phases=("CONTINUOUS",),
        order_types=("LIMIT",),
        formulas=("value = table[key][window]", "qualifies = value >= ratio * mean(baseline) and value >= floor"),  # fmt: skip
        parameters=(
            Parameter("ratio", "ratio", "How far above the baseline's mean", minimum=1.0),  # fmt: skip
            Parameter("floor", "count", "The least value that may qualify", minimum=0),
        ),
        baseline="The same key's earlier eligible windows",
    )
    KEYS: ClassVar[tuple[str, ...]] = ("A", "B")
    VALUES: ClassVar[dict[tuple[str, int], float]] = {}
    #: (key, window index, the baseline's values) for every test applied.
    SEEN: ClassVar[list[tuple[str, int, tuple[float, ...]]]] = []
    MEASURED: ClassVar[list[tuple[str, int]]] = []

    def keys(self, ctx: ScanContext, params: dict[str, Any]) -> list[str]:
        return list(self.KEYS)

    def measure(self, ctx: ScanContext, key: str, start: int, end: int) -> Measurement:
        i = (start - ctx.scope_start) // WINDOW
        Table.MEASURED.append((key, i))
        return Measurement(
            value=self.VALUES.get((key, i), 1.0),
            n=1,
            inputs={"window": i},
            evidence=(f"{key}:{i}",),
        )

    def test(self, m: Measurement, baseline: Baseline, params: dict[str, Any]) -> Verdict:  # fmt: skip
        i = int(m.inputs["window"])
        Table.SEEN.append((ctx_key(m), i, tuple(baseline.values)))
        mean = sum(baseline.values) / len(baseline.values)
        hit = m.value >= params["ratio"] * mean and m.value >= params["floor"]
        return Verdict(hit, m.value / mean if mean else None, f"{m.value:g} against a mean of {mean:g}")  # fmt: skip


def ctx_key(m: Measurement) -> str:
    return m.evidence[0].split(":")[0]


class NeedsNews(Table):
    spec: ClassVar[Spec] = Spec(
        id="test.needs_news",
        version="1",
        rule="Needs simulator news events, which the audit trail does not carry.",
        requires=("news.event",),
        phases=(),
        order_types=(),
        formulas=("value = 1",),
        parameters=(),
        baseline="None used",
    )


class Broken(Table):
    spec: ClassVar[Spec] = Spec(
        id="test.broken",
        version="1",
        rule="Raises while measuring.",
        requires=(TOPIC_ORDER_NEW,),
        phases=(),
        order_types=(),
        formulas=("value = 1 / 0",),
        parameters=(),
        baseline="None used",
    )

    def measure(self, ctx: ScanContext, key: str, start: int, end: int) -> Measurement:
        raise ZeroDivisionError("the test detector divides by zero")


def _params(**over: Any) -> dict[str, Any]:
    base = {"window_ns": str(WINDOW), "min_samples": 1, "min_baseline": 2, "group_gap_ns": "0", "escalate_after": 2, "ratio": 2.0, "floor": 0}  # fmt: skip
    return {**base, **over}


def _profile(**detectors: dict[str, Any]) -> dict[str, Any]:
    return {"id": "test-profile", "version": "1", "detectors": detectors or {"test.table": _params()}}  # fmt: skip


@pytest.fixture(autouse=True)
def detectors(monkeypatch: pytest.MonkeyPatch) -> None:
    """The release ships no detector (AG28 adds them); the tests register theirs."""
    for cls in (Table, NeedsNews, Broken):
        monkeypatch.setitem(registry.REGISTRY, cls.spec.id, cls)
    monkeypatch.setattr(Table, "VALUES", {})
    monkeypatch.setattr(Table, "SEEN", [])
    monkeypatch.setattr(Table, "MEASURED", [])


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> World:
    return build(tmp_path_factory.mktemp("audit-world"))


@pytest.fixture(scope="module")
def gapped(tmp_path_factory: pytest.TempPathFactory) -> World:
    return build(tmp_path_factory.mktemp("audit-gap"), gap=True)


def _app(world: World, tmp_path: Path) -> Any:
    application = make_audit_app(world)
    application.state.audit = AuditService(application.state.audit.collections.values(), tmp_path / "store")  # fmt: skip
    return application


@pytest.fixture
def app(base: World, tmp_path: Path) -> Any:
    return _app(base, tmp_path)


def _scan(app: Any, sid: str, profile: dict[str, Any], **scope: Any) -> dict[str, Any]:
    status, job = _post(app, "/jobs", {"kind": "scan", "snapshot_id": sid, "options": {"profile": profile, **scope}})  # fmt: skip
    assert status == 202, job
    run_jobs(app)
    status, body = _get(app, f"/jobs/{job['job_id']}")
    assert body["state"] == "succeeded", body
    status, result = _get(app, f"/results/{job['job_id']}")
    assert status == 200, result
    return dict(result["content"])


def _by_id(result: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {d["detector"]["id"]: d for d in result["detectors"]}


def _extent(app: Any, sid: str) -> tuple[int, int]:
    """The snapshot's receipt extent [first, last + 1 ns), from its descriptor."""
    d = _get(app, f"/snapshots/{sid}")[1]
    first, last = (epoch_ns(datetime.fromisoformat(d[k])) for k in ("first_ts", "last_ts"))  # fmt: skip
    return first, last + 1


# --- Declaration ---------------------------------------------------------------


def test_a_detector_declares_its_contract() -> None:
    declared = Table.spec.declaration()
    assert set(declared) == {"id", "version", "rule", "requires", "phases", "order_types", "formulas", "parameters", "baseline", "clock", "gap_policy", "inputs", "alternatives", "privileged"}  # fmt: skip
    assert (declared["clock"], declared["gap_policy"]) == ("receipt", "exclude_window")
    names = [p["name"] for p in declared["parameters"]]
    # Every detector has the framework's five, then its own thresholds.
    assert names == ["window_ns", "min_samples", "min_baseline", "group_gap_ns", "escalate_after", "ratio", "floor"]  # fmt: skip
    assert {p["name"]: p["unit"] for p in declared["parameters"]}["window_ns"] == "ns"
    with pytest.raises(ValueError, match="rule"):
        Spec(id="x", version="1", rule="", requires=(), phases=(), order_types=(), formulas=("f",), parameters=(), baseline="b")  # fmt: skip
    with pytest.raises(ValueError, match="clock"):
        Spec(id="x", version="1", rule="r", requires=(), phases=(), order_types=(), formulas=("f",), parameters=(), baseline="b", clock="engine")  # fmt: skip
    with pytest.raises(ValueError, match="window_ns"):
        Spec(id="x", version="1", rule="r", requires=(), phases=(), order_types=(), formulas=("f",), parameters=(Parameter("window_ns", "ns", "again"),), baseline="b")  # fmt: skip


def test_a_result_states_every_threshold_it_used(app: Any) -> None:
    sid = _snapshot(app)
    table = _by_id(_scan(app, sid, _profile()))["test.table"]
    assert table["thresholds"] == _params()
    assert table["detector"] == Table.spec.declaration()
    assert table["profile"] == {"id": "test-profile", "version": "1"}


# --- Result states ---------------------------------------------------------------


def test_results_carry_all_six_states(app: Any) -> None:
    sid = _snapshot(app)
    ids = ["test.table", "test.needs_news", "test.broken"]
    assert scan.states(None, ids) == dict.fromkeys(ids, NOT_RUN)
    store = jobs_module.JobStore(Path(app.state.audit.store) / "jobs.db")
    queued, _ = store.submit("scan", sid, {"profile": _profile()})
    running = store.claim(0)
    assert running is not None and running.job_id == queued.job_id
    assert scan.states(running, ids) == dict.fromkeys(ids, RUNNING)
    store.cancel(running.job_id)

    Table.VALUES.update({("A", 5): 10.0})
    standard = {k: v for k, v in _params().items() if k not in ("ratio", "floor")}
    profile = _profile(**{"test.table": _params(), "test.needs_news": standard, "test.broken": standard})  # fmt: skip
    result = _by_id(_scan(app, sid, profile))
    table, news, broken = (result[i] for i in ids)
    assert table["state"] == COMPLETED and table["candidates"] and table["no_candidates"] is False  # fmt: skip
    assert (news["state"], news["reason"]) == (UNSUPPORTED, "MISSING_EVENTS")
    assert "news.event" in news["detail"]
    assert (broken["state"], broken["reason"]) == (FAILED, "DETECTOR_ERROR")
    assert "divides by zero" in broken["detail"]
    for r in (news, broken):
        assert (r["candidates"], r["no_candidates"]) == (None, False)

    # A baseline longer than the session: nothing can be compared.
    lean = _by_id(_scan(app, sid, _profile(**{"test.table": _params(min_baseline=1000)})))["test.table"]  # fmt: skip
    assert (lean["state"], lean["reason"]) == (
        INSUFFICIENT_DATA,
        "NO_COMPARABLE_WINDOW",
    )
    assert (lean["candidates"], lean["no_candidates"], lean["comparisons"]) == (None, False, 0)  # fmt: skip
    assert set(STATES) == {NOT_RUN, RUNNING, COMPLETED, INSUFFICIENT_DATA, UNSUPPORTED, FAILED}  # fmt: skip


def test_no_candidates_only_for_a_completed_eligible_scan(app: Any) -> None:
    sid = _snapshot(app)
    table = _by_id(_scan(app, sid, _profile()))[
        "test.table"
    ]  # every value 1.0: none is 2x
    assert (table["state"], table["candidates"], table["no_candidates"]) == (COMPLETED, [], True)  # fmt: skip


# --- Windows, baselines, comparisons -------------------------------------------------


def test_baselines_are_the_same_keys_earlier_windows_only(app: Any) -> None:
    sid = _snapshot(app)
    first, end = _extent(app, sid)
    windows = (end - first) // WINDOW
    Table.VALUES.update({("A", i): float(i + 1) for i in range(windows)})
    table = _by_id(_scan(app, sid, _profile()))["test.table"]
    assert table["windows"]["total"] == windows
    # min_baseline 2: windows 0 and 1 of each key have too few earlier ones.
    for key, i, values in Table.SEEN:
        assert i >= 2
        expected = [float(j + 1) for j in range(i)] if key == "A" else [1.0] * i
        assert list(values) == expected, (key, i)
    assert table["comparisons"] == len(Table.SEEN) == 2 * (windows - 2)
    assert table["baseline"] == {"sources": [sid], "samples_min": 2, "samples_max": windows - 1}  # fmt: skip


def test_earlier_sessions_feed_the_baseline_and_later_ones_never(app: Any) -> None:
    sid = _snapshot(app)
    first, end = _extent(app, sid)
    store = baselines.BaselineStore(Path(app.state.audit.store) / baselines.FILE)
    ident = baselines.Ident("test.table", "1", "test-profile", "1")
    hour = 3600 * S
    store.add(ident, "s-earlier", [("A", first - hour, first - hour + WINDOW, 1.0)] * 1)
    store.add(ident, "s-later", [("A", end + hour, end + hour + WINDOW, 99.0)])
    _scan(app, sid, _profile(**{"test.table": _params(min_baseline=1)}))
    seen_a = {i: v for k, i, v in Table.SEEN if k == "A"}
    assert seen_a[0] == (1.0,)  # the earlier session's window, not the later's 99
    assert all(99.0 not in v for v in seen_a.values())
    # The store refuses to hand a later window to an earlier one.
    later = Baseline(values=(99.0,), ends=(end + hour + WINDOW,), sources=("s-later",))
    with pytest.raises(baselines.FutureBaseline):
        baselines.require_earlier(later, first)


def test_a_completed_scan_records_its_windows_for_later_sessions(app: Any) -> None:
    sid = _snapshot(app)
    first, end = _extent(app, sid)
    _scan(app, sid, _profile())
    path = Path(app.state.audit.store) / baselines.FILE
    with closing(sqlite3.connect(path)) as conn:
        rows = conn.execute("SELECT key, snapshot_id, COUNT(*) FROM samples GROUP BY key, snapshot_id").fetchall()  # fmt: skip
    assert sorted(rows) == [("A", sid, (end - first) // WINDOW), ("B", sid, (end - first) // WINDOW)]  # fmt: skip


def test_a_window_over_a_gap_is_excluded_and_said(gapped: World, tmp_path: Path) -> None:  # fmt: skip
    app = _app(gapped, tmp_path)
    sid = _snapshot(app)
    first, end = _extent(app, sid)
    (gap,) = _get(app, f"/snapshots/{sid}")[1]["gaps"]
    lo, hi = (
        epoch_ns(datetime.fromisoformat(gap[k])) for k in ("before_ts", "after_ts")
    )
    # A window [s, s+w) loses records when the gap's open interval (lo, hi) meets it.
    hit = [i for i in range((end - first) // WINDOW) if lo < first + (i + 1) * WINDOW and hi > first + i * WINDOW]  # fmt: skip
    assert hit  # the world's gap falls inside the session
    table = _by_id(_scan(app, sid, _profile()))["test.table"]
    excluded = table["windows"]["excluded"]
    assert [(e["reason"], e["from_ns"], e["to_ns"]) for e in excluded if e["reason"] == "gap"] == [  # fmt: skip
        ("gap", str(first + hit[0] * WINDOW), str(first + (hit[-1] + 1) * WINDOW))
    ]
    assert "eseq" in next(e for e in excluded if e["reason"] == "gap")["detail"]
    assert all(i not in hit for _, i in Table.MEASURED)
    assert table["windows"]["eligible"] == (end - first) // WINDOW - len(hit)


def test_a_partial_last_window_is_excluded_and_said(app: Any) -> None:
    sid = _snapshot(app)
    first, end = _extent(app, sid)
    table = _by_id(_scan(app, sid, _profile()))["test.table"]
    tail = first + (end - first) // WINDOW * WINDOW
    assert tail < end  # the world's extent is not a whole number of windows
    assert {"reason": "partial", "from_ns": str(tail), "to_ns": str(end), "detail": "shorter than the window"} in table["windows"]["excluded"]  # fmt: skip


def test_a_scope_narrows_the_windows(app: Any) -> None:
    sid = _snapshot(app)
    first, _ = _extent(app, sid)
    table = _by_id(_scan(app, sid, _profile(), from_ns=str(first + 20 * S), to_ns=str(first + 60 * S)))["test.table"]  # fmt: skip
    assert table["scope"] == {"symbol": None, "from_ns": str(first + 20 * S), "to_ns": str(first + 60 * S)}  # fmt: skip
    assert table["windows"]["total"] == 4


# --- Grouping ---------------------------------------------------------------------


def _candidate(key: str, i: int) -> grouping.Candidate:
    return grouping.Candidate(key=key, start=i * WINDOW, end=(i + 1) * WINDOW, value=float(i), strength=2.0, inputs={"i": i}, evidence=(f"{key}:{i}",), explanation="")  # fmt: skip


def test_grouping_is_deterministic_and_keeps_its_components() -> None:
    cands = [_candidate("A", i) for i in (1, 2, 3, 7)] + [
        _candidate("B", i) for i in (2, 3)
    ]
    expected = grouping.group("test.table", "1", cands, gap_ns=0)
    for seed in range(5):
        shuffled = cands[:]
        random.Random(seed).shuffle(shuffled)
        assert grouping.group("test.table", "1", shuffled, gap_ns=0) == expected
    assert [
        (g["key"], [c["evidence"][0] for c in g["components"]]) for g in expected
    ] == [
        ("A", ["A:1", "A:2", "A:3"]),
        ("B", ["B:2", "B:3"]),
        ("A", ["A:7"]),
    ]
    assert len({g["id"] for g in expected}) == 3
    # Within the gap, the two A runs are one episode.
    joined = grouping.group("test.table", "1", cands, gap_ns=3 * WINDOW)
    assert [len(g["components"]) for g in joined if g["key"] == "A"] == [4]


def test_a_scan_repeated_gives_the_same_groups(app: Any) -> None:
    sid = _snapshot(app)
    Table.VALUES.update({("A", 3): 9.0, ("A", 4): 9.0, ("B", 6): 9.0})
    once = _by_id(_scan(app, sid, _profile()))["test.table"]["candidates"]
    again = _by_id(_scan(app, sid, _profile()))["test.table"]["candidates"]
    assert once == again
    assert [(g["key"], len(g["components"])) for g in once] == [("A", 2), ("B", 1)]


# --- The scan job's options ---------------------------------------------------------


@pytest.mark.parametrize(
    ("options", "field"),
    [
        ({}, "options.profile"),
        ({"profile": {"id": "p", "version": "1", "detectors": {"test.nope": {}}}}, "options.profile.detectors.test.nope"),  # fmt: skip
        ({"profile": _profile(**{"test.table": {k: v for k, v in _params().items() if k != "ratio"}})}, "options.profile.detectors.test.table.ratio"),  # fmt: skip
        ({"profile": _profile(**{"test.table": _params(extra=1)})}, "options.profile.detectors.test.table.extra"),  # fmt: skip
        ({"profile": _profile(**{"test.table": _params(window_ns=WINDOW)})}, "options.profile.detectors.test.table.window_ns"),  # fmt: skip
        ({"profile": _profile(**{"test.table": _params(ratio=0.5)})}, "options.profile.detectors.test.table.ratio"),  # fmt: skip
        ({"profile": _profile(**{"test.table": _params(min_samples=1.5)})}, "options.profile.detectors.test.table.min_samples"),  # fmt: skip
        ({"profile": _profile(), "order": "0" * 32}, "options.order"),
    ],
)
def test_a_scan_needs_a_complete_explicit_profile(app: Any, options: dict[str, Any], field: str) -> None:  # fmt: skip
    """Decision D3: no shipped default profile; every parameter is given."""
    sid = _snapshot(app)
    status, err = _post(app, "/jobs", {"kind": "scan", "snapshot_id": sid, "options": options})  # fmt: skip
    assert (status, err["error"]["field"]) == (400, field), err


def test_a_profile_belongs_to_scan_jobs_only(app: Any) -> None:
    sid = _snapshot(app)
    status, err = _post(app, "/jobs", {"kind": "rerun", "snapshot_id": sid, "options": {"profile": _profile()}})  # fmt: skip
    assert (status, err["error"]["field"]) == (400, "options.profile"), err


def test_the_test_detectors_are_not_shipped(monkeypatch: pytest.MonkeyPatch) -> None:
    """The registry holds the release's detectors (AG28); this file's are only
    registered for its tests."""
    for cls in (Table, NeedsNews, Broken):
        monkeypatch.delitem(registry.REGISTRY, cls.spec.id)
    assert not {"test.table", "test.needs_news", "test.broken"} & set(registry.REGISTRY)
    assert {"layering", "churn", "paired_round_trips", "circular_ring", "self_trade_smp"} <= set(registry.REGISTRY)  # fmt: skip


def test_another_snapshot_of_the_same_session_is_not_a_baseline(app: Any) -> None:
    """Re-pinning a collection later makes a snapshot holding the first's
    windows: only windows ending before this session's first record come
    from other snapshots, so none is counted twice."""
    sid = _snapshot(app)
    first, _ = _extent(app, sid)
    store = baselines.BaselineStore(Path(app.state.audit.store) / baselines.FILE)
    ident = baselines.Ident("test.table", "1", "test-profile", "1")
    store.add(ident, "s-overlapping", [("A", first, first + WINDOW, 50.0)])
    table = _by_id(_scan(app, sid, _profile()))["test.table"]
    assert all(50.0 not in v for _, _, v in Table.SEEN)
    assert table["baseline"]["sources"] == [sid]


def test_too_many_windows_are_refused_before_measuring(app: Any) -> None:
    sid = _snapshot(app)
    first, end = _extent(app, sid)
    assert (end - first) // 1_000_000 > scan.MAX_WINDOWS  # 1 ms windows
    table = _by_id(_scan(app, sid, _profile(**{"test.table": _params(window_ns="1000000")})))["test.table"]  # fmt: skip
    assert (table["state"], table["reason"]) == (UNSUPPORTED, "TOO_MANY_WINDOWS")
    assert str(scan.MAX_WINDOWS) in table["detail"]
    assert Table.MEASURED == []


def test_a_key_that_recurs_is_escalated(app: Any) -> None:
    """Design §4.3: escalation needs recurrence. Two groups of key A with
    escalate_after 2 are escalated; one group of B is not; with 3, none is."""
    sid = _snapshot(app)
    Table.VALUES.update({("A", 3): 9.0, ("A", 6): 9.0, ("B", 5): 9.0})
    table = _by_id(_scan(app, sid, _profile()))["test.table"]
    assert {(g["key"], g["escalated"]) for g in table["candidates"]} == {("A", True), ("B", False)}  # fmt: skip
    assert table["escalated"] == 2
    strict = _by_id(_scan(app, sid, _profile(**{"test.table": _params(escalate_after=3)})))["test.table"]  # fmt: skip
    assert strict["escalated"] == 0 and not any(
        g["escalated"] for g in strict["candidates"]
    )
