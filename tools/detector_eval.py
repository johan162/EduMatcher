"""Precision and recall of the behavioural detectors on the labelled corpus (AG28).

    poetry run python tools/detector_eval.py PROFILE [--minutes M] [--seeds 0,1,2,3]
                                             [--jobs N] [--out report.json]

Records every scenario of ``pm-sim-scenarios`` for each seed, pins it,
prepares it with the Audit GUI worker and scans it with PROFILE, then
matches each detector's candidate groups to the labels:

- a label is **found** when a group of the detector of its pattern overlaps
  its window (one second of slack) on its gateways and symbol;
- a group is **true** when it finds a label of its detector's pattern in
  that session, and a **false positive** otherwise (split by where it came
  from: a benign look-alike, another pattern's session, or the background of
  its own pattern's session).

Recall = labels found / labels; precision = true groups / groups, for all
groups and for the escalated ones; time error = how far a found group's
start is from its label's (median, seconds).

``look_alikes`` reports each benign look-alike scenario on its own (design
§4.4, AG33): per detector, the groups and escalations it raised there (all
false), and the patterns the look-alike resembles.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

SEC = 1_000_000_000


def _covers(group: dict[str, Any], lb: dict[str, Any]) -> bool:
    from edumatcher.audit.service.detectors.sweep import covers

    return covers(group, lb)


def _session(args: tuple[str, int, float, str]) -> dict[str, Any]:
    """One scenario and seed: its labels and every detector's groups."""
    name, seed, minutes, profile_path = args
    from edumatcher.audit.service.detectors import scan
    from edumatcher.audit.service.jobs import JobStore
    from edumatcher.audit.service.snapshot import AuditCollection, create_snapshot, open_snapshot  # fmt: skip
    from edumatcher.audit.service.worker import run_pending
    from edumatcher.sim_scenarios import corpus, labels, scenarios

    profile = json.loads(Path(profile_path).read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        coll = corpus.record(name, root / "session", minutes=minutes, seed=seed)
        store = root / "store"
        d = create_snapshot(AuditCollection(name, coll), store)
        JobStore(store / "jobs.db").submit("prepare", d.snapshot_id, {})
        run_pending(store)
        result = scan.run_scan(store, open_snapshot(store, d.snapshot_id), {"profile": profile}, lambda _: None)  # fmt: skip
        manifest = labels.read(coll / labels.FILE)
    return {
        "scenario": name,
        "seed": seed,
        "benign": scenarios.CATALOGUE[name].benign,
        "labels": [{"pattern": lb.pattern, "gateways": list(lb.gateways), "symbol": lb.symbol, "from_ns": lb.from_ns, "to_ns": lb.to_ns} for lb in manifest.labels],  # fmt: skip
        "detectors": {r["detector"]["id"]: {"state": r["state"], "reason": r["reason"], "comparisons": r["comparisons"], "groups": [{k: g[k] for k in ("key", "from_ns", "to_ns", "escalated")} for g in (r["candidates"] or [])]} for r in result["detectors"]},  # fmt: skip
    }


def evaluate(sessions: list[dict[str, Any]]) -> dict[str, Any]:
    detectors = sorted({d for s in sessions for d in s["detectors"]})
    out: dict[str, Any] = {}
    for det in detectors:
        labels_total = found = 0
        groups = true = esc = esc_true = 0
        fp = {"look_alike": 0, "other_pattern": 0, "own_background": 0}
        errors: list[float] = []
        comparisons = 0
        not_completed = 0
        for s in sessions:
            r = s["detectors"][det]
            comparisons += r["comparisons"]
            not_completed += r["state"] != "completed"
            mine = [lb for lb in s["labels"] if lb["pattern"] == det]
            labels_total += len(mine)
            for lb in mine:
                hits = [g for g in r["groups"] if _covers(g, lb)]
                if hits:
                    found += 1
                    errors.append(abs(int(hits[0]["from_ns"]) - lb["from_ns"]) / SEC)
            for g in r["groups"]:
                ok = any(_covers(g, lb) for lb in mine)
                groups += 1
                true += ok
                esc += g["escalated"]
                esc_true += ok and g["escalated"]
                if not ok:
                    kind = "look_alike" if s["benign"] else "own_background" if s["scenario"] == det else "other_pattern"  # fmt: skip
                    fp[kind] += 1
        out[det] = {
            "labels": labels_total,
            "found": found,
            "recall": round(found / labels_total, 3) if labels_total else None,
            "groups": groups,
            "precision": round(true / groups, 3) if groups else None,
            "escalated": esc,
            "escalated_precision": round(esc_true / esc, 3) if esc else None,
            "false_positives": fp,
            "time_error_s_median": (
                round(statistics.median(errors), 3) if errors else None
            ),
            "comparisons": comparisons,
            "sessions_not_completed": not_completed,
        }
    return out


def look_alikes(sessions: list[dict[str, Any]]) -> dict[str, Any]:
    """Per benign look-alike: its sessions, the patterns it resembles, and
    per detector the groups (all false) and escalated groups it raised."""
    from edumatcher.sim_scenarios import scenarios

    out: dict[str, Any] = {}
    for s in sessions:
        if not s["benign"]:
            continue
        row = out.setdefault(s["scenario"], {"sessions": 0, "resembles": sorted(scenarios.CATALOGUE[s["scenario"]].resembles), "detectors": {}})  # fmt: skip
        row["sessions"] += 1
        for det, r in s["detectors"].items():
            d = row["detectors"].setdefault(det, {"groups": 0, "escalated": 0, "not_completed": 0})  # fmt: skip
            d["groups"] += len(r["groups"])
            d["escalated"] += sum(1 for g in r["groups"] if g["escalated"])
            d["not_completed"] += r["state"] != "completed"
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("profile", type=Path)
    parser.add_argument("--minutes", type=float, default=10.0)
    parser.add_argument("--seeds", default="0,1,2,3")
    parser.add_argument("--jobs", type=int, default=8)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    from edumatcher.sim_scenarios import scenarios

    seeds = [int(x) for x in args.seeds.split(",")]
    work = [(name, seed, args.minutes, str(args.profile.resolve())) for seed in seeds for name in scenarios.CATALOGUE]  # fmt: skip
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        sessions = list(pool.map(_session, work))
    report = {"profile": json.loads(args.profile.read_text(encoding="utf-8"))["id"], "minutes": args.minutes, "seeds": seeds, "sessions": len(sessions), "detectors": evaluate(sessions), "look_alikes": look_alikes(sessions)}  # fmt: skip
    text = json.dumps(report, indent=2)
    print(text)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
        (args.out.with_suffix(".sessions.json")).write_text(json.dumps(sessions, indent=1) + "\n", encoding="utf-8")  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main())
