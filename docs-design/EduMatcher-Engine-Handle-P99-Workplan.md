# EduMatcher — engine handle-p99 alarms and checkpoint stalls (workplan)

Status: WP-HPL01 committed (44549c1c9); WP-HPL02 done 2026-12-10, uncommitted. Next: a soak to confirm both. Follows the wp15 soak
(Sim-Time-Scale workplan §9).

## 1. What the wp15 soak showed

`engine_handle_p99_us` went CRIT twice (21.2 ms at 01:15:40Z, 26.6 ms at
04:15:42Z), each 10–20 s after a `PRE_OPEN`, and cleared within a minute.
WP-TS03 had one such spike (15.4 ms); wp14 none.

- **The alarm is a small-sample artefact.** At those moments the 60 s window
  held 40–89 sampled orders (1 in 16 is timed), so the nearest-rank p99 was
  their maximum. CRIT is raised at once (only WARN waits
  `WINDOWED_RAISE_AFTER`), so one slow order made the engine DEGRADED.
- **The slow orders are real but not GC**: `handle_us_p99_ex_gc` equalled the
  p99 (12.1 ms and 26.6 ms single messages, normal median 0.28 ms).
- **The matching code is not the cause.** The whole wp15 audit (3.1 M orders)
  re-run through a fresh engine with every dispatch timed: not one order
  dispatch of 5 ms or more. Only session transitions are slow (into
  CONTINUOUS and CLOSED ~120 ms, CLOSING_AUCTION 54 ms, OPENING_AUCTION
  26 ms), all CPU. So the live spikes come from something only the live
  process has: the health sampler thread holding the GIL (a beacon of about
  4,000 series costs ~6 ms of GIL), ZMQ, or the OS. Today's metrics cannot
  tell which.
- **A larger, invisible stall: the 5 s checkpoint.** `_flush_persistence`
  runs on the engine loop every 5 s and serialises every resting DAY and GTC
  order (~9,000 intraday, ~6 MB of indented JSON) plus `book_stats.json`,
  with three `fsync`s on btrfs: ~76 ms on a quiet disk; in the soak
  `engine.gtc_flush_ms` p90 128 ms, max 632 ms. Measured split at 8,766
  orders: snapshot (`to_dict`) 18 ms, `json.dumps` 28 ms, the rest file
  writes and `fsync`. Orders that arrive meanwhile wait; handle p99 never
  sees it.

## 2. Work packages

### WP-HPL01: measure what the p99 cannot (A1–A3)

- **A1 — on-CPU time per sample.** The run loop reads the thread's CPU clock
  around each sampled dispatch; the ring keeps it; the beacon gains
  `engine.handle_us_p99_cpu`. Wall far above CPU means the engine thread was
  not running (GIL, OS, blocking I/O), not that the code was slow.
- **A2 — name the slow message.** The slowest sampled dispatch of each beacon
  window at or above 10 ms is logged once (INFO) with topic, symbol, phase,
  wall, CPU and GC time.
- **A3 — no p99 alarm on too few samples.** pm-monitor judges
  `engine_handle_p99_us` only when `engine.handle_samples` is at least 100
  (below that the p99 is the window's maximum), as `reject_pct_5m` is only
  judged above `MIN_REQUESTS_5M`.

Tests: ring and percentile tests for the CPU figure; the slow-dispatch log
line (one per window, the worst, none below 10 ms); the collector gives no
`engine_handle_p99_us` reading under 100 samples and one at 100.

**Done 2026-12-10.** As built:

- `engine/metrics.py`: `_LatencyRing` keeps each sample's thread CPU time;
  `record_dispatch(cpu_ns=None, topic, symbol, phase)` (no CPU time given:
  all of it on the CPU); gauge `engine.handle_us_p99_cpu`;
  `SLOW_DISPATCH_NS` = 10 ms; `timing_samples` logs the window's worst
  (`Slow dispatch: order.new AAPL in PRE_OPEN took 26.6 ms (on CPU 0.5 ms,
  GC 0.0 ms)`) and clears it. The phase is the state after the dispatch, so
  a transition is logged under the state it entered.
- `engine/main.py` run loop: `time.thread_time_ns` either side of a sampled
  dispatch; topic, symbol and phase passed only for sampled messages.
- `monitor/thresholds.py` `MIN_HANDLE_SAMPLES = 100`; `monitor/collector.py`
  reads `engine.handle_samples` from the same beacon and gives no
  `engine_handle_p99_us` reading below it.
- Tests: `TestProcessingMetrics` (CPU apart, default, log once / worst / none
  below the bar / topic only), `TestTheRunLoopSamples::
  test_a_dispatch_that_waits_is_off_the_cpu_and_named` (a 15 ms sleeping
  handler through the real loop: wall >= 15 ms, CPU < 5 ms, logged),
  monitor `test_a_p99_on_too_few_samples_is_not_judged` /
  `..._on_enough_samples_is_judged`; the fake `time` modules of the engine
  harness and the ENG08 loop test gained `thread_time_ns`.
- Docs: operator guide (health monitor: the 100-sample rule), architecture
  book (performance chapter: `p99_cpu` and the slow-dispatch line).
- Checks: full suite 17,403 passed (92.5 % coverage), black, flake8, mypy,
  pyright, `make _check` clean. `make test-e2e`: 7 failures, the same 7 on
  clean HEAD 5953cd94c with this WP stashed (pid-file parsing in
  `tests/e2e_exchange.py`, clearing-gui admin journey, api-gateway
  restart): pre-existing, not this WP.

Insight: the 100-sample floor means the rule is not judged at all below
about 1,600 orders a minute (1 in 16 sampled). That is deliberate: at
classroom rates the p99 is the slowest single order, so a slow engine
there shows on the dashboard and in the slow-dispatch line, not as an
alarm. Next soak: read `handle_us_p99_cpu` and the slow-dispatch lines
around the PRE_OPENs to decide B3 (beacon size) versus OS/ZMQ.

### WP-HPL02: the checkpoint's file work off the loop (B1)

`_flush_persistence` keeps taking the snapshot on the loop (consistency), and
hands the serialising, writing and `fsync` to one writer thread. A flush that
finds the previous write still running is skipped (the next one covers it).
Shutdown and forced flushes wait for the writer. `engine.gtc_flush_ms` then
measures the loop's share only; the writer's own time gets its own gauge.

**Done 2026-12-10.** As built:

- `engine/persistence.py`: each save is split into a `*_payload` function
  (plain data, nothing shared with the live book) and `write_json`;
  `save_*` keep their signatures for shutdown, the end-of-day archive and
  the audit re-run. `CheckpointWriter`: one daemon thread
  (`engine-checkpoint`), `submit`/`drain`/`close`; only the newest pending
  checkpoint is kept (not "skip while busy" as first planned: skipping could
  hold a halt change back for a whole interval, replacing never loses the
  newest state and never queues); failures are logged (`Checkpoint failed`,
  new ledger row for the persistence logger) and counted in `errors`.
- `models/combo.py`: `ComboOrder.to_dict` copies `child_order_ids` (it
  handed out the live list, which the writer would serialise while the loop
  appends to it).
- `engine/main.py`: `run()` starts the writer before the loop and closes it
  (draining what is pending) before `_shutdown`, whose final saves stay
  synchronous. Without a running loop (tests, the audit re-run's restarts)
  `_flush_persistence` writes in place as before. New gauge
  `engine.checkpoint_write_ms`; `engine.gtc_flush_ms` is now the loop's
  share (snapshot); writer failures go to the `persist_errors` debug count.
- Tests: `tests/test_engine_checkpoint_writer.py` (order + drain, newest
  wins with a held disk, failure counted and the next write goes on, close
  drains and stops, payloads do not follow the live combo/order, the loop
  returns while the disk is held, in-place write without a loop);
  `TestTheRunLoopSamples::test_the_checkpoint_writer_is_closed_before_the_shutdown_saves`;
  two durability tests now patch `gtc_orders_payload` / `write_json`.
- Docs: performance chapter (why and how), operator persistence chapter,
  Operator-Dashboard design metric table.
- Checks: full suite 17,412 passed (92.5 %), black, flake8, mypy, pyright,
  `make _check` clean; `make test-e2e` the same 7 pre-existing failures.

Insights:
- A failed write no longer retries on the next tick when the halts changed
  (`_saved_halts` is updated at submit): the next periodic checkpoint, 5 s
  later, covers it. Accepted; disk failures are rare and logged.
- The snapshot (~18 ms at 9,000 orders, plus book stats) stays on the loop.
  If the next soak shows `gtc_flush_ms` still matters, the snapshot could be
  made incremental; not planned.
- Next soak checks: `engine.gtc_flush_ms` p99 well under 50 ms,
  `engine.checkpoint_write_ms` showing the disk time instead, and A1/A2 at
  the PRE_OPENs.

## 3. Not in scope

B2 (shorter session transitions), B3 (smaller health beacon, only if A1 shows
GIL wait), B4 (data directory volume) — see the analysis in §1.
