"""The Audit GUI's reference benchmark (workplan AG25, design §11.1).

    poetry run python tools/audit_gui_bench.py COLLECTION STORE [--out report.json]
                                               [--scan PROFILE [--scan-only [--snapshot SID]]]

COLLECTION is an audit collection directory (``audit.log`` and/or
``audit/``); STORE an empty derivative store. The tool pins the collection,
prepares it in a child process (the worker's own code; its peak RSS is the
child's), then times the read paths the GUI uses, each cold (the first call
in a fresh process) and warm (repeated, p95), and job acknowledgement and
export throughput. It prints a JSON report and writes it to ``--out``.

``--scan PROFILE`` also times a full behavioural ``scan`` with the detector
profile (AG33): its time, its peak RSS, and per detector its state,
comparisons and groups. ``--scan-only`` times just that, on a
snapshot already prepared in STORE (a reference trail's preparation takes
an hour); ``--snapshot`` names that snapshot instead of pinning the
collection again (a pin under another collection id is another snapshot).

Nothing here samples evidence: every read is the API's own.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

#: Symbols timed cold (each one's first market read loads its rows).
SYMBOLS = 10
#: Warm repeats per read.
REPEATS = 20


def _timed(fn: Any) -> tuple[float, Any]:
    t = time.perf_counter()
    out = fn()
    return time.perf_counter() - t, out


#: Appended to every child: its own peak resident set, in MiB.
_PEAK = "\nimport resource as _r\nprint(json.dumps({'peak_rss_mib': round(_r.getrusage(_r.RUSAGE_SELF).ru_maxrss / 1024, 1)}))\n"


def _child(code: str, *args: str) -> dict[str, Any]:
    """Run *code* in a fresh interpreter: its JSON line, its time and its peak RSS."""
    t = time.perf_counter()
    proc = subprocess.run([sys.executable, "-c", code + _PEAK, *args], capture_output=True, text=True, check=False)  # fmt: skip
    seconds = time.perf_counter() - t
    if proc.returncode != 0:
        raise SystemExit(f"child failed:\n{proc.stderr[-4000:]}")
    *_, out, peak = proc.stdout.strip().splitlines()
    return {**json.loads(out), **json.loads(peak), "seconds": round(seconds, 2)}


PREPARE = """
import json, sys, time
from pathlib import Path
from edumatcher.audit.service.jobs import JobStore
from edumatcher.audit.service.worker import run_job
store = Path(sys.argv[1]); sid = sys.argv[2]
jobs = JobStore(store / "jobs.db")
job, _ = jobs.submit("prepare", sid, {"force": True})
claimed = jobs.claim(0)
run_job(store, jobs, claimed, timeout_s=24 * 3600, min_free_mb=1)
done = jobs.get(claimed.job_id)
print(json.dumps({"state": done.state, "reason": done.reason, "detail": done.detail, "result": done.result}))
"""

READS = """
import json, statistics, sys, time
from pathlib import Path
from edumatcher.audit.service.session import AuditService
from edumatcher.audit.service.snapshot import AuditCollection
from edumatcher.audit.service.filters import EVENTS, LIFELINES, parse
from edumatcher.models.generated.order import TOPIC_ORDER_NEW

store, collection, sid, n, repeats = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], int(sys.argv[4]), int(sys.argv[5])
service = AuditService([AuditCollection("bench", collection)], store)
def timed(fn):
    t = time.perf_counter(); fn(); return time.perf_counter() - t
cold, warm = {}, {}
t = time.perf_counter(); view = service.view(sid); cold["open_view"] = [time.perf_counter() - t]
model = view.market_model()
agg = view.aggregates()
ranked = sorted(agg["symbols"], key=lambda s: -agg["symbols"][s]["executions"])
symbols = ranked[:n]
if not symbols:
    raise SystemExit("no symbol traded in this collection: nothing to time")
first, last = model.first, model.last
window = 5 * 60 * 10**9
# The trail's last five minutes: in a session that ends trading, its busiest.
mid = max(first, last - window)
reads = {
    "events_first_page": lambda s: view.events(parse(EVENTS, f"symbol:{s}"), 0, 100),
    "heatmap": lambda s: view.heatmap(s, None, None, 300),
    "lifelines_5min": lambda s: view.lifelines(s, mid, mid + window, parse(LIFELINES, "")),
    "flows": lambda s: view.flows(s, None, None, None),
    "quality": lambda s: view.quality(s, None, None, (10**9, 5 * 10**9), 5),
    "frames_flow_ring": lambda s: view.frames("flow_ring", s, None, None),
    "book_at_cursor": lambda s: view.book(s, mid),
}
for name, fn in reads.items():
    cold[name] = [timed(lambda: fn(s)) for s in symbols]
    warm[name] = [timed(lambda: fn(symbols[i % len(symbols)])) for i in range(repeats)]
# A story neighbourhood: an order of the busiest symbol.
order = next(e["fields"]["id"] for e in view.events(parse(EVENTS, f"topic:{TOPIC_ORDER_NEW} symbol:{symbols[0]}"), 0, 1)[0])
cold["story_order"] = [timed(lambda: view.story("order", order, None, 1))]
warm["story_order"] = [timed(lambda: view.story("order", order, None, 1)) for _ in range(repeats)]
# Job acknowledgement: queueing a job is one row in the job store.
acks = []
for i in range(repeats):
    t = time.perf_counter(); queued, _ = service.jobs.submit("verify", sid, {}); acks.append(time.perf_counter() - t)
service.jobs.cancel(queued.job_id)  # only the acknowledgement was measured
def p95(v):
    return statistics.quantiles(v, n=20, method="inclusive")[18] if len(v) > 1 else v[0]
print(json.dumps({
    "symbols_timed": symbols,
    "cold_p95_s": {k: round(p95(v), 4) for k, v in cold.items()},
    "cold_max_s": {k: round(max(v), 4) for k, v in cold.items()},
    "warm_p95_s": {k: round(p95(v), 4) for k, v in warm.items()},
    "job_ack_p95_s": round(p95(acks), 4),
    "scope": {"gateways": len(agg["gateways"]), "symbols": len(agg["symbols"]), "executions": agg["executions"]},
}))
"""

JOB = """
import json, sys, time
from pathlib import Path
from edumatcher.audit.service.jobs import JobStore
from edumatcher.audit.service.worker import run_job
store, sid, kind, options = Path(sys.argv[1]), sys.argv[2], sys.argv[3], json.loads(sys.argv[4])
jobs = JobStore(store / "jobs.db")
job, _ = jobs.submit(kind, sid, options)
claimed = jobs.claim(0)
run_job(store, jobs, claimed, timeout_s=24 * 3600, min_free_mb=1)
done = jobs.get(claimed.job_id)
print(json.dumps({"state": done.state, "reason": done.reason, "detail": (done.detail or "")[:300], "archive": (done.result or {}).get("archive")}))
"""


SCAN = """
import json, sys, time
from pathlib import Path
from edumatcher.audit.service.jobs import JobStore
from edumatcher.audit.service.worker import run_job
store, sid, profile = Path(sys.argv[1]), sys.argv[2], json.loads(Path(sys.argv[3]).read_text())
jobs = JobStore(store / "jobs.db")
job, _ = jobs.submit("scan", sid, {"profile": profile})
claimed = jobs.claim(0)
run_job(store, jobs, claimed, timeout_s=24 * 3600, min_free_mb=1)
done = jobs.get(claimed.job_id)
rows = [{"id": r["detector"]["id"], "state": r["state"], "reason": r["reason"], "comparisons": r["comparisons"], "groups": len(r["candidates"] or []), "escalated": r["escalated"]} for r in (done.result or {}).get("detectors", [])]
print(json.dumps({"state": done.state, "reason": done.reason, "detail": (done.detail or "")[:300], "profile": (done.result or {}).get("profile"), "detectors": rows}))
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("collection", type=Path)
    parser.add_argument("store", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--symbol", help="The export's symbol (default: the busiest)")
    parser.add_argument("--scan", type=Path, metavar="PROFILE", help="Also time a full scan with this detector profile")  # fmt: skip
    parser.add_argument("--scan-only", action="store_true", help="Time only the scan, on a snapshot already prepared")  # fmt: skip
    parser.add_argument("--snapshot", help="With --scan-only: the prepared snapshot's id (default: pin the collection)")  # fmt: skip
    args = parser.parse_args(argv)
    if args.scan_only and args.scan is None:
        parser.error("--scan-only needs --scan PROFILE")
    if args.snapshot and not args.scan_only:
        parser.error("--snapshot goes with --scan-only")
    from edumatcher.audit.service.snapshot import AuditCollection, create_snapshot, open_snapshot  # fmt: skip

    report: dict[str, Any] = {"machine": {"logical_cores": os.cpu_count(), "python": sys.version.split()[0]}}  # fmt: skip
    if args.snapshot:
        seconds, d = 0.0, open_snapshot(args.store, args.snapshot).descriptor
    else:
        seconds, d = _timed(lambda: create_snapshot(AuditCollection("bench", args.collection), args.store))  # fmt: skip
    sid = d.snapshot_id
    report["fixture"] = {
        "records": d.entries,
        "bytes": sum(f.size for f in d.files),
        "files": len(d.files),
        "runs": len(d.runs),
        "first_ts": d.first_ts,
        "last_ts": d.last_ts,
        "symbols": len(d.symbols),
    }
    report["pin_s"] = round(seconds, 2)
    if args.scan_only:
        report["scan"] = _child(SCAN, str(args.store), sid, str(args.scan))
        return _emit(report, args.out)
    report["prepare"] = _child(PREPARE, str(args.store), sid)
    records = d.entries
    if report["prepare"]["seconds"]:
        report["prepare"]["records_per_s"] = round(
            records / report["prepare"]["seconds"]
        )
    report["reads"] = _child(READS, str(args.store), str(args.collection), sid, str(SYMBOLS), str(REPEATS))  # fmt: skip
    symbol = args.symbol or report["reads"]["symbols_timed"][0]
    report["export_csv_symbol"] = {"symbol": symbol, **_child(JOB, str(args.store), sid, "export", json.dumps({"format": "csv", "symbol": symbol}))}  # fmt: skip
    report["rerun"] = _child(JOB, str(args.store), sid, "rerun", "{}")
    if args.scan is not None:
        report["scan"] = _child(SCAN, str(args.store), sid, str(args.scan))
    return _emit(report, args.out)


def _emit(report: dict[str, Any], out: Path | None) -> int:
    text = json.dumps(report, indent=2)
    print(text)
    if out:
        out.write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
