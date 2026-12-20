"""The `scan` job: run a profile's detectors over a snapshot (AG26).

For each detector of the profile:

1. The scope (the snapshot's receipt extent, or ``from_ns``/``to_ns``) is
   cut into whole windows of ``window_ns`` from its start. A shorter tail
   is excluded (``partial``), and so is every window a recording gap of the
   pin-time gap map touches (``gap``): both are listed in the result.
2. A detector whose required records the snapshot lacks is
   ``unsupported`` (``MISSING_EVENTS``).
3. Each key is measured in each eligible window. A window with fewer than
   ``min_samples`` observations is not compared. A measured window is
   compared with the same key's baseline: its earlier measured windows in
   this scan, and other snapshots' windows in the baseline store that end
   before this snapshot's first record (an earlier session; a later pin of
   the same session would count its windows twice), if there are at least
   ``min_baseline`` of them.
   Every comparison is counted.
4. Qualifying windows are grouped (:mod:`.grouping`). A key with at least
   ``escalate_after`` groups has them all escalated: a pattern that recurs
   (design §4.3); one occurrence alone is never escalated unless the profile
   says 1. No comparison at all is ``insufficient_data``, never "no
   candidates".

A detector that raises is ``failed`` with the error; the others still run.
A completed (or insufficient) detector's measured windows go to the
baseline store for later sessions.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from edumatcher.audit.service.detectors import baselines, grouping, profiles, registry
from edumatcher.audit.service.detectors.contract import (
    COMPLETED,
    FAILED,
    INSUFFICIENT_DATA,
    NOT_RUN,
    RUNNING,
    UNSUPPORTED,
    Baseline,
    Detector,
    ScanContext,
)
from edumatcher.audit.service.market import epoch_ns

#: Groups kept per detector; more are counted and flagged ``truncated``.
MAX_GROUPS = 1000
#: Windows per detector: a profile asking for more is ``unsupported``
#: before anything is measured.
MAX_WINDOWS = 50_000


def states(job: Any, detector_ids: list[str]) -> dict[str, str]:
    """Each detector's state for the latest `scan` *job* (None: none ran)."""
    if job is None or job.state == "cancelled":
        return dict.fromkeys(detector_ids, NOT_RUN)
    if job.state in ("queued", "running"):
        return dict.fromkeys(detector_ids, RUNNING)
    if job.state == "failed":
        return dict.fromkeys(detector_ids, FAILED)
    if job.state == "unavailable":
        return dict.fromkeys(detector_ids, UNSUPPORTED)
    ran = {d["detector"]["id"]: d["state"] for d in (job.result or {}).get("detectors", [])}  # fmt: skip
    return {i: ran.get(i, NOT_RUN) for i in detector_ids}


def _ns(iso: str) -> int:
    return epoch_ns(datetime.fromisoformat(iso))


def run_scan(store: Path, snapshot: Any, options: Mapping[str, Any], report: Callable[[str], None]) -> dict[str, Any]:  # fmt: skip
    profile = profiles.load(options["profile"], registry.REGISTRY)
    s = setup(snapshot, options)
    store_ = baselines.BaselineStore(store / baselines.FILE)
    out = []
    for detector_id in sorted(profile.params):
        report(f"scanning: {detector_id}")
        cls = registry.REGISTRY[detector_id]
        out.append(
            run_detector(cls(), s.ctx, profile, s.gaps, store_, s.snapshot_id, s.first)
        )
    return {
        "snapshot_id": s.snapshot_id,
        "generation": s.generation,
        "profile": {"id": profile.id, "version": profile.version},
        "detectors": out,
    }


@dataclass(frozen=True)
class Setup:
    """What every detector of a scan reads: the scope's context, the pin's
    recording gaps, and the session's first record."""

    snapshot_id: str
    generation: int
    ctx: ScanContext
    gaps: list[tuple[int, int, str]]
    first: int


def setup(snapshot: Any, options: Mapping[str, Any]) -> Setup:
    """The scan's reading of *snapshot* over the scope in *options*
    (``symbol``, ``from_ns``, ``to_ns``); ``JobUnavailable`` when it has no
    read models or no records."""
    from edumatcher.audit.service import generations
    from edumatcher.audit.service.rerunjob import JobUnavailable
    from edumatcher.audit.service.session import GenerationView

    snapshot.check_sources(set())
    current = generations.current(snapshot.directory)
    if current is None:
        raise JobUnavailable("NOT_PREPARED", "the snapshot's read models are not built yet")  # fmt: skip
    d = snapshot.descriptor
    view = GenerationView(d, snapshot.directory, current)
    if d.first_ts is None or d.last_ts is None:
        raise JobUnavailable("NO_RECORDS", "the snapshot holds no records")
    first, end = _ns(d.first_ts), _ns(d.last_ts) + 1
    start = max(first, int(options.get("from_ns", first)))
    stop = min(end, int(options.get("to_ns", end)))
    ctx = ScanContext(view, d, options.get("symbol"), start, stop)
    gaps = [(_ns(g.before_ts), _ns(g.after_ts), f"{g.kind} in run {g.run}: engine eseq {g.after_eseq}->{g.next_eseq}, {g.missing} message(s) missing") for g in d.gaps]  # fmt: skip
    return Setup(d.snapshot_id, current, ctx, gaps, first)


def _windows(ctx: ScanContext, size: int, gaps: list[tuple[int, int, str]]) -> tuple[int, list[tuple[int, int]], list[dict[str, str]]]:  # fmt: skip
    """How many whole windows the scope holds, the eligible ones, and the
    excluded spans (consecutive windows with the same reason merged)."""
    eligible: list[tuple[int, int]] = []
    excluded: list[dict[str, str]] = []

    def exclude(s: int, e: int, reason: str, detail: str) -> None:
        last = excluded[-1] if excluded else None
        if last and (last["reason"], last["detail"], last["to_ns"]) == (reason, detail, str(s)):  # fmt: skip
            last["to_ns"] = str(e)
        else:
            excluded.append({"reason": reason, "from_ns": str(s), "to_ns": str(e), "detail": detail})  # fmt: skip

    total = 0
    s = ctx.scope_start
    while s + size <= ctx.scope_end:
        total += 1
        e = s + size
        # Records were lost strictly between the records either side.
        hit = next((g for g in gaps if g[0] < e and g[1] > s), None)
        if hit is None:
            eligible.append((s, e))
        else:
            exclude(s, e, "gap", hit[2])
        s = e
    if s < ctx.scope_end:
        exclude(s, ctx.scope_end, "partial", "shorter than the window")
    return total, eligible, excluded


def _missing(ctx: ScanContext, requires: tuple[str, ...]) -> list[str]:
    from edumatcher.audit.service.filters import EVENTS, FilterError, parse

    missing = []
    for topic in requires:
        try:
            rows, _ = ctx.view.events(parse(EVENTS, f"topic:{topic}"), 0, 1)
        except FilterError:
            rows = []
        if not rows:
            missing.append(topic)
    return missing


def run_detector(det: Detector, ctx: ScanContext, profile: profiles.Profile, gaps: list[tuple[int, int, str]], store: baselines.BaselineStore, snapshot_id: str, session_start: int, record: bool = True) -> dict[str, Any]:  # fmt: skip
    """One detector's result. With *record* false (a threshold sweep) its
    measured windows are not added to the baseline store."""
    spec = det.spec
    params = profile.params[spec.id]
    total = (ctx.scope_end - ctx.scope_start) // params["window_ns"]
    eligible: list[tuple[int, int]] = []
    excluded: list[dict[str, str]] = []
    if total <= MAX_WINDOWS:
        total, eligible, excluded = _windows(ctx, params["window_ns"], gaps)
    result: dict[str, Any] = {
        "detector": spec.declaration(),
        "profile": {"id": profile.id, "version": profile.version},
        "thresholds": profile.given[spec.id],
        "scope": {"symbol": ctx.symbol, "from_ns": str(ctx.scope_start), "to_ns": str(ctx.scope_end)},  # fmt: skip
        "state": COMPLETED,
        "reason": None,
        "detail": "",
        "windows": {"size_ns": str(params["window_ns"]), "total": total, "eligible": len(eligible), "evaluated": 0, "insufficient": 0, "excluded": excluded},  # fmt: skip
        "comparisons": 0,
        "baseline": {"sources": [], "samples_min": None, "samples_max": None},
        "candidates": None,
        "no_candidates": False,
        "truncated": False,
        "escalated": 0,
        "counter_explanations": list(spec.alternatives) + _context(ctx, gaps),
    }
    if total > MAX_WINDOWS:
        return {**result, "state": UNSUPPORTED, "reason": "TOO_MANY_WINDOWS", "detail": f"{total} windows of {params['window_ns']} ns; at most {MAX_WINDOWS} per detector"}  # fmt: skip
    refused = det.unsupported(ctx, params)
    if refused is not None:
        return {
            **result,
            "state": UNSUPPORTED,
            "reason": refused[0],
            "detail": refused[1],
        }
    missing = det.missing(ctx, _missing(ctx, spec.requires))
    if missing:
        return {**result, "state": UNSUPPORTED, "reason": "MISSING_EVENTS", "detail": f"the snapshot has no record of {', '.join(missing)}"}  # fmt: skip
    ident = baselines.Ident(spec.id, spec.version, profile.id, profile.version)
    candidates: list[grouping.Candidate] = []
    measured: list[tuple[str, int, int, float]] = []
    sources: set[str] = set()
    sizes: list[int] = []
    try:
        for key in det.keys(ctx, params):
            earlier = store.earlier(ident, key, session_start, snapshot_id)
            own: list[tuple[int, float]] = []
            for s, e in eligible:
                m = det.measure(ctx, key, s, e)
                if m.n < params["min_samples"]:
                    result["windows"]["insufficient"] += 1
                    continue
                result["windows"]["evaluated"] += 1
                past = sorted([(pe, v, src) for pe, v, src in earlier if pe <= s] + [(pe, v, snapshot_id) for pe, v in own])  # fmt: skip
                own.append((e, m.value))
                measured.append((key, s, e, m.value))
                if len(past) < params["min_baseline"]:
                    continue
                baseline = Baseline(tuple(v for _, v, _ in past), tuple(pe for pe, _, _ in past), tuple(src for _, _, src in past))  # fmt: skip
                baselines.require_earlier(baseline, s)
                result["comparisons"] += 1
                sources.update(baseline.sources)
                sizes.append(len(past))
                verdict = det.test(m, baseline, params)
                if verdict.qualifies:
                    candidates.append(grouping.Candidate(key, s, e, m.value, verdict.strength, m.inputs, m.evidence, verdict.explanation))  # fmt: skip
    except Exception as exc:  # one detector's failure is its result, not the scan's
        return {**result, "state": FAILED, "reason": "DETECTOR_ERROR", "detail": f"{type(exc).__name__}: {exc}"}  # fmt: skip
    result["baseline"] = {"sources": sorted(sources), "samples_min": min(sizes, default=None), "samples_max": max(sizes, default=None)}  # fmt: skip
    if record:
        store.add(ident, snapshot_id, measured)
    if result["comparisons"] == 0:
        detail = f"{result['windows']['eligible']} eligible window(s), {result['windows']['evaluated']} measured; a baseline needs {params['min_baseline']} earlier window(s)"  # fmt: skip
        return {**result, "state": INSUFFICIENT_DATA, "reason": "NO_COMPARABLE_WINDOW", "detail": detail}  # fmt: skip
    groups = grouping.group(spec.id, spec.version, candidates, params["group_gap_ns"])
    per_key: dict[str, int] = {}
    for g in groups:
        per_key[g["key"]] = per_key.get(g["key"], 0) + 1
    for g in groups:
        g["escalated"] = per_key[g["key"]] >= params["escalate_after"]
    escalated = sum(1 for g in groups if g["escalated"])
    return {**result, "candidates": groups[:MAX_GROUPS], "no_candidates": not groups, "truncated": len(groups) > MAX_GROUPS, "escalated": escalated}  # fmt: skip


def _context(ctx: ScanContext, gaps: list[tuple[int, int, str]]) -> list[str]:
    """Counter-explanations the scope itself raises, after the detector's own."""
    out = []
    inside = [g for g in gaps if g[0] < ctx.scope_end and g[1] > ctx.scope_start]
    if inside:
        out.append(f"{len(inside)} recording gap(s) in the scope: their windows are excluded, and records near them may be incomplete")  # fmt: skip
    halts = ctx.view.events(_halt_filter(ctx), 0, 1)[0]
    if halts:
        out.append("The scope holds halts: cancellations and repricing around a halt are often its effect")  # fmt: skip
    return out


def _halt_filter(ctx: ScanContext) -> Any:
    from edumatcher.audit.service.filters import EVENTS, parse
    from edumatcher.models.generated.circuit_breaker import PREFIX_CIRCUIT_BREAKER_HALT

    return parse(
        EVENTS,
        f"topic:{PREFIX_CIRCUIT_BREAKER_HALT} time>={ctx.scope_start} time<{ctx.scope_end}",
    )
