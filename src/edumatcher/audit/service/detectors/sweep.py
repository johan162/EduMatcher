"""The `threshold_sweep` job: the threshold workbench (design §4.4, AG32).

It re-runs one detector of a profile over pinned snapshots at several
values of one of its parameters and reports, per value, the candidate
counts beside the labelled hit/miss counts:

- Each value is a **new profile version**, ``<version>+<parameter>=<value>``,
  with every other parameter as the base profile gives it. The result holds
  each version's profile, so a reviewer can scan with it. Nothing is
  rewritten: no `scan` result changes, and the sweep adds nothing to the
  baseline store (its measured windows would be another version's), so its
  baselines are each session's own earlier windows.
- A snapshot pinned with scenario labels (``scenario_labels.json``) is
  scored as ``tools/detector_eval.py`` scores the corpus: a label of the
  detector's pattern is **found** when a group overlaps its window (one
  second of slack) on its gateways and symbol, else **missed**; a group
  that finds none is a **false** one. An unlabelled snapshot's groups are
  counted, never judged.
- A snapshot that cannot be read (not prepared, no records, its files gone)
  is reported with its reason; the other snapshots still run.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from edumatcher.audit.service.detectors import baselines, profiles, registry, scan
from edumatcher.audit.service.detectors.contract import COMPLETED
from edumatcher.sim_scenarios import labels as scenario_labels

SEC = 1_000_000_000
#: Values per sweep, and snapshots besides the job's own.
MAX_VALUES = 12
MAX_SNAPSHOTS = 8


def covers(group: Mapping[str, Any], label: Mapping[str, Any]) -> bool:
    """Whether *group* finds *label*: its window overlaps (one second of
    slack), its key names the label's gateways and its symbol (or none)."""
    gateways, _, symbol = str(group["key"]).partition("|")
    overlap = int(group["from_ns"]) <= int(label["to_ns"]) + SEC and int(group["to_ns"]) >= int(label["from_ns"]) - SEC  # fmt: skip
    return overlap and set(label["gateways"]) <= set(gateways.split(",")) and symbol.split(">")[0] in ("", label["symbol"])  # fmt: skip


def version_for(base: str, parameter: str, value: Any) -> str:
    return f"{base}+{parameter}={value}"


def derived(base: Mapping[str, Any], detector: str, parameter: str, value: Any) -> dict[str, Any]:  # fmt: skip
    """The profile version of *value*: the base's one detector, *parameter*
    replaced."""
    return {
        "id": base["id"],
        "version": version_for(str(base["version"]), parameter, value),
        "detectors": {detector: {**base["detectors"][detector], parameter: value}},
    }


def _labels(snapshot: Any, detector: str) -> list[dict[str, Any]] | None:
    """The snapshot's labels of *detector*'s pattern; None when unlabelled."""
    if snapshot.descriptor.scenario is None:
        return None
    manifest = scenario_labels.read(snapshot.directory / scenario_labels.FILE)
    return [
        {"gateways": list(lb.gateways), "symbol": lb.symbol, "from_ns": lb.from_ns, "to_ns": lb.to_ns}  # fmt: skip
        for lb in manifest.labels
        if lb.pattern == detector
    ]


def _score(result: Mapping[str, Any], mine: list[dict[str, Any]] | None) -> dict[str, Any]:  # fmt: skip
    groups = result["candidates"] or []
    row: dict[str, Any] = {
        "state": result["state"],
        "reason": result["reason"],
        "comparisons": result["comparisons"],
        "groups": len(groups),
        "escalated": result["escalated"],
        "labels": None,
        "found": None,
        "missed": None,
        "true_groups": None,
        "false_groups": None,
    }
    if mine is not None:
        found = sum(1 for lb in mine if any(covers(g, lb) for g in groups))
        true = sum(1 for g in groups if any(covers(g, lb) for lb in mine))
        row.update(labels=len(mine), found=found, missed=len(mine) - found, true_groups=true, false_groups=len(groups) - true)  # fmt: skip
    return row


def _unavailable(sid: str, reason: str, detail: str) -> dict[str, Any]:
    return {"snapshot_id": sid, "scenario": None, "state": "unavailable", "reason": reason, "detail": detail, **dict.fromkeys(_TOTALS)}  # fmt: skip


_TOTALS = ("comparisons", "groups", "escalated", "labels", "found", "missed", "true_groups", "false_groups")  # fmt: skip


def run_sweep(store: Path, snapshot_ids: list[str], options: Mapping[str, Any], report: Callable[[str], None]) -> dict[str, Any]:  # fmt: skip
    from edumatcher.audit.service.rerunjob import JobUnavailable
    from edumatcher.audit.service.snapshot import SnapshotUnavailable, open_snapshot

    base, detector, parameter = options["profile"], options["detector"], options["parameter"]  # fmt: skip
    cls = registry.REGISTRY[detector]
    store_ = baselines.BaselineStore(store / baselines.FILE)
    raws = [derived(base, detector, parameter, v) for v in options["values"]]
    versions = [profiles.load(raw, registry.REGISTRY) for raw in raws]
    # One snapshot at a time, every value over it: one tape in memory.
    rows: list[list[dict[str, Any]]] = [[] for _ in raws]
    for sid in snapshot_ids:
        report(f"sweeping: {sid}")
        try:
            snapshot = open_snapshot(store, sid)
            s = scan.setup(snapshot, options)
        except SnapshotUnavailable as exc:
            for r in rows:
                r.append(_unavailable(sid, exc.reason.value, str(exc)))
            continue
        except JobUnavailable as exc:
            for r in rows:
                r.append(_unavailable(sid, exc.reason, exc.detail))
            continue
        scenario = snapshot.descriptor.scenario
        mine = _labels(snapshot, detector)
        for i, profile in enumerate(versions):
            result = scan.run_detector(cls(), s.ctx, profile, s.gaps, store_, sid, s.first, record=False)  # fmt: skip
            rows[i].append({"snapshot_id": sid, "scenario": scenario.scenario if scenario else None, "detail": result["detail"], **_score(result, mine)})  # fmt: skip
    values = []
    for value, raw, per in zip(options["values"], raws, rows, strict=True):
        totals: dict[str, Any] = {}
        for k in _TOTALS:
            counted = [r[k] for r in per if r[k] is not None]
            totals[k] = sum(counted) if counted else None
        totals["sessions_not_completed"] = sum(1 for r in per if r["state"] != COMPLETED)  # fmt: skip
        values.append({"value": value, "profile": raw, "totals": totals, "snapshots": per})  # fmt: skip
    return {
        "detector": cls.spec.declaration(),
        "parameter": parameter,
        "base": {"id": base["id"], "version": base["version"], "value": base["detectors"][detector][parameter]},  # fmt: skip
        "values": values,
    }
