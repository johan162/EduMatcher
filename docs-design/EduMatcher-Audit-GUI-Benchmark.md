# Audit GUI reference benchmark (R1, AG25)

Design §11.1 asks for a repeatable benchmark on a retained session of at
least 10 million events, with the fixture's distribution and measured
resource use published beside the results. This is that record.

Run it with:

```bash
poetry run python tools/audit_gui_bench.py COLLECTION STORE --out report.json
```

The tool pins the collection, prepares it in a child process (the worker's
own `run_job`, **without** the worker's 4 GiB address-space cap, so that it
measures what preparation needs), then times the GUI's read paths in a fresh
process (cold: each read's first call per symbol; warm: 20 repeats, p95),
job acknowledgement, a CSV export of the busiest symbol and a re-run. Every
read is the API's own; nothing is sampled.

## Fixture

An overnight `edumatcher-sim` run, the 25 rotated parts of 2026-11-10's
audit trail plus its `market_sim_news.db` (copied into the git-ignored
`data/bench/`; the source data was not touched).

| | |
|---|---|
| Records | 10,309,633 in 25 files, 6.7 GB, one engine run |
| Extent | 2026-11-09T23:00:00Z – 2026-11-10T09:47:49Z |
| Symbols | 300 |
| Gateways | 96 |
| Executions | 692,669 |

A 3-file slice of the same trail (1,555,833 records, 23:00–08:31 UTC,
36,413 executions) was measured too, to see how the costs scale.

## Machine

36 logical cores, 125 GiB RAM, local NVMe SSD, Python 3.14. This is larger
than the design's reference machine (8 cores, 16 GiB): every job runs on
one core, so the timings carry over, and the memory figures are absolute.

## Results against the targets

| Target (design §11.1) | Measured, 10.3 M records | Verdict |
|---|---|---|
| p95 first page of events ≤ 2 s | cold 0.017 s, warm 0.003 s | met |
| p95 story neighbourhood ≤ 2 s | cold 0.43 s (fresh process, disk cache warm), warm 0.43 s | met |
| p95 heatmap ≤ 2 s | cold 0.25 s, warm 0.025 s | met |
| p95 lifelines ≤ 2 s | slice: cold 0.004 s for the last five minutes (the full run timed an empty mid-session window, see below) | met on the slice |
| p95 flows ≤ 2 s | cold 0.010 s, warm 0.010 s | met |
| Quality, flow-ring frames, book at the cursor | 0.10 s, 0.18 s, < 1 ms | met |
| First read after the gateway starts | 16 s before AG25 (re-hashing all 6.7 GB); a `stat` per file after | fixed (AGF128) |
| Job acknowledgement ≤ 1 s | p95 0.004 s | met |
| Worker memory ≤ 4 GiB | preparation peaks at **105 GiB** (about 10.5 KiB per record; the slice: 15.4 GiB) | **not met** (AGF126) |
| Preparation time, reported separately | **64 min** (2,700 records/s); the slice: 8 min | over the worker's one-hour timeout (AGF126) |
| Generation on disk | 32 GiB (4.8 × the trail) | as documented (AGF32) |
| Pinning | 127 s, synchronous in the request (AGF29) | slow, as documented |
| CSV export, busiest symbol | 18 s, 437 MiB peak, 3.1 MB archive | met |
| Re-run throughput | not measurable: the trail begins with the scheduler, not `system.startup` (`NO_ENGINE_START`) | not measured |

The read processes stayed small (255 MiB for every timed read): the read
model loads one symbol's rows at a time.

The full run timed lifelines and the book at the session's mid-point, which
in an overnight trail is before the open: an empty window, hence the
sub-millisecond figures in its report. The tool now times the trail's last
five minutes; the slice was re-measured with it.

## What this means for R1

Reads meet the targets at 10 M records. Preparation does not: it keeps
every record, the replay's state and the market model in memory at once.
Under the shipped worker (4 GiB, one hour per job) a trail of more than
about 380,000 records fails to prepare, with the job marked failed and
`MemoryError` named (tested: `test_a_build_over_the_memory_cap_fails_its_job_visibly`).
That is the "visible failure rather than host exhaustion" half of the
target; the 4 GiB half needs a streaming build. Until then the operator
guide states the supported scope: a class session, not a full simulated day.

Where the memory goes, on the slice: the canonical records alone are 3.5 KB
each (5.2 GiB for 1.56 M); the reconstruction adds 0.8 GiB; the rest of the
15.4 GiB peak is the index, explorer and market writers holding their own
copies alongside.

## R2: a full behavioural scan (AG33)

`tools/audit_gui_bench.py COLLECTION STORE --scan PROFILE --scan-only
[--snapshot SID]` times one `scan` job in the worker's own code, with the
example profile `classroom-r2` 1 (all seventeen detectors).

| Trail | Records | Scan | Peak RSS | Groups (escalated) |
|---|---|---|---|---|
| The 1.56 M slice (`data/bench/slice3`, snapshot `s-5b5a4e04486ae803011c`) | 1,555,833 | 266 s | 306 MiB | 200 (10) |

The scan stays well inside the worker's 4 GiB and one hour: about
200 bytes per record, and 0.17 ms per record on one core.

**Not measured: the 10.3 M reference trail.** Its snapshot was prepared in
AG25 with a descriptor format that has since changed (AG27 added the pinned
scenario labels, AG30 the clock-offset observations), and the store keeps no
migration (no backwards compatibility). Scanning it means pinning it again
and preparing it, which took 64 minutes and 105 GiB in AG25 (AGF126, still
open). Extrapolating the slice linearly gives about 30 minutes and 2 GiB,
but the slowest rule (`lead_lag`) is bounded by `max_tested`, not by
records, so that is an estimate, not a measurement (AGF178).
