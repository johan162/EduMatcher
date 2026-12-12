# EduMatcher — engine handle-p99 alarms and checkpoint stalls (workplan)

Status: WP-HPL01 committed (44549c1c9); WP-HPL02 committed (786f2ae67).
wp16 soak 2026-12-10 (§4): checkpoint fix confirmed, one p99 CRIT left
(off-CPU, after a close), one forensics oracle bug (X61). X61, WP-HPL03 and the
10 s checkpoint committed (ca9feb440). wp17 soak 2026-12-11 (§6): 53/53;
the checkpoint writer's serialisation holds the GIL and is now the main
source of slow dispatches. WP-HPL04 committed (6ce424253, §7). §8:
pm-audit needs no change; order queueing at the opens comes from
halt-forced full checkpoints. WP-HPL05 and WP-HPL06 released in
v0.89.0 (§9). wp18 soak 2026-12-11 (§10): 53/53, open p99 wait
2.5 s -> 0.66 s, no order waited 1 s. Follows the wp15
soak (Sim-Time-Scale workplan §9).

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

## 4. wp16 soak (2026-12-10, 10:02–17:02)

Same set-up as wp15 (Sim-Time-Scale §9): image `0.88.0-wp16` from
154951928 (HPL01 + HPL02 + e2e fixes), clean data directory, 300 AI traders,
`EM_SPEED=24`, 7 h, then `pm-sim-forensics --jobs 4 --slow`.

| | wp15 | wp16 |
|---|---|---|
| Forensics | 53/53 PASS | 52 PASS, 1 FAIL (C7, oracle bug X61) |
| Halts (L1/L2/L3) | 2,993 (2,926/66/1) | 3,193 (3,110/80/3) |
| Median wall L1 / L2 | 8.1 s / 25.9 s | 8.1 s / 25.8 s |
| Longest L1 | 14.4 s | 26.2 s |
| Max concurrent halts | 26 | 27 |
| Reopen no-cross | 24 of 2,989 (0.8 %) | 38 of 3,190 (1.2 %) |
| `engine.msgs_in` p99 / max per s | 1,584 / – | 1,860 / 2,109 |
| Engine thread CPU mean | 12.8 % | 11.7 % (+ `engine-checkpoint` 2.1 %) |
| `engine.gtc_flush_ms` p50/p90/p99/max | 27 / 128 / 192 / 632 | 14 / 57 / 82 / 121 |
| `engine.checkpoint_write_ms` p50/p90/p99/max | – | 21 / 87 / 125 / 436 |
| `handle_us_p99` p99 / max | 2,141 / 26,593 µs | 2,424 / 43,569 µs |
| `handle_us_p99_cpu` p99 / max | – | 2,037 / 2,372 µs |
| p99 CRIT events | 2 | 1 |
| stats / audit feed lag max | 0.9 / 1.8 s | 1.1 / 2.5 s |

The load was about 7 % higher than wp15's (halts, msgs_in p99).

**HPL02 works.** The loop's share of the checkpoint (the snapshot) fell
from p99 192 ms / max 632 ms to 82 / 121 ms. The disk time, up to 436 ms, is
now on the writer thread, and no write failed (no `Checkpoint failed`). The
target "p99 well under 50 ms" was not met: the snapshot of ~9,000 orders
plus book stats is the loop stall that remains (p90 57 ms). Making it
incremental is the next step if that matters; not planned.

**No PRE_OPEN spike recurred.** The one CRIT (36.3 ms at 13:21:21Z, cleared
33 s later) came 47 s after a `CLOSING_AUCTION -> CLOSED`, not after a
PRE_OPEN. A1 settles where the time went: the window's wall p99 was
43.6 ms while its CPU p99 was 1.1 ms. With 179 samples the nearest-rank p99
is the second slowest, so at least one sampled dispatch waited ≥ 43 ms
off the CPU (GIL, OS or I/O), not in matching code. The second spike over
5 ms (7.9 ms, 15:21:31Z, also ~1 min after a close) had 14 samples and was
not judged (A3).

Why A3 did not stop it: the window drains after the close. At 13:21:12 the
60 s window held 896 samples, so the slow dispatches during the closing
auction were hidden below the p99. Eleven seconds later the busy minute
before the close had left the window, 179 samples remained (above the
100 floor), and the p99 became the second slowest of them. The floor stops
a p99 on a quiet window but not on the tail end of a busy one.

**A2 was not seen.** The slow-dispatch line is logged at INFO, and pm-engine
runs at WARNING by default (`_configure_logging`): log.db has no pm-engine
row at all, and `emo/engine.log` is empty. So the topic and phase of the
43 ms dispatch are unknown, and B3 (beacon size) versus OS/I/O cannot yet be
decided. The writer thread is a new candidate: it serialises ~6 MB of JSON
while the loop runs. (Corrected after wp17, §6: on Python 3.14 `json.dumps`
uses the C encoder also with `indent`, so it holds the GIL for the whole
call; the guess at the time, a pure-Python encoder with 5 ms switches, was
wrong.)

**C7 FAIL is an oracle bug (X61), not an engine bug.** In a LIN
circuit-breaker reopen (chain `01M9FXE0F9AF6X20PTHN3434JJ`, 12:04:15Z) the
uncross at 118.57 filled OCO leg `5340230c` (SELL LIMIT 116.76). The engine
pulled its sibling, SELL STOP 113.69 `799c57230e…`, at once (X15:
`oco.cancelled` before the stop cascade). Trailing stops released by the
print then sold down to 113.68, which triggered the other 113.69 stops. The
replay triggered `799c57230e…` as well: `_uncross` fills the printed orders
with `book.fill` but never calls `_leg_filled`, so `oco_filled` stays
empty and `_checkpoint` does not pull the sibling. Continuous fills
(`_continuous_trade`) do call it. E2 (fresh-engine re-run) passed, so the
engine is consistent with itself. Fix: call `self._leg_filled(buyer)` and
`self._leg_filled(seller)` after the uncross fills, with a matching test of
an OCO leg filled in a reopen whose stop sibling would trigger in the
cascade.

### Proposed next steps

- **X61** (forensics): the fix above, test-first. Small.
- **WP-HPL03**: make A2 visible. Either log the slow-dispatch line at
  WARNING (one per beacon window at most, with a log-ledger entry), or run
  pm-engine at INFO in the soak image. WARNING is better: an operator
  sees it too, and the classroom default stays quiet otherwise.
- **CRIT on the window's tail**: raise the CRIT only when the 100-sample
  floor held for the previous beacon too, or let CRIT wait
  `WINDOWED_RAISE_AFTER` as WARN does. Decide after HPL03 shows what the
  slow dispatches are.
- Then a soak to read the slow-dispatch lines at the closes (B3 or not).

## 5. Follow-up from wp16

### X61: the replay pulls the OCO sibling of a leg an uncross fills

**Done 2026-12-10.** `sim_forensics/checks/matching.py` `_uncross` calls
`_leg_filled` for the buyer and the seller of each print, as
`_continuous_trade` does, so `_checkpoint` pulls the sibling (X15) before
the print's stop cascade. Test:
`test_a_reopen_cascade_does_not_trigger_the_stop_sibling_of_a_leg_it_filled`
(a reopen fills K1; the print triggers X, whose trade is past K2's stop),
C7 before the fix, clean after. C7 re-run on the full wp16 data with the
fix: PASS (96,721 stops).

### WP-HPL03: the slow-dispatch line reaches the operator

**Done 2026-12-10.** `engine/metrics.py` logs the line at WARNING (pm-engine
logs at WARNING by default, so at INFO it never left the process). At most
one per health beacon; a session transition (~120 ms CPU) logs one too,
which the new ledger entry (`edumatcher.engine.metrics`, "Slow dispatch: …")
calls normal and explains how to read the CPU/GC/wait split. The
slow-dispatch tests capture at WARNING, so they fail on INFO. Docs:
performance chapter.

### Checkpoint every 10 s (decision 2026-12-10)

`_PERSIST_INTERVAL_SEC` 5 → 10 s: the loop's snapshot (p90 57 ms, max
121 ms in wp16) is paid half as often; an abrupt exit can lose up to 10 s of
book changes. A halt change is still checkpointed at once. Test:
`test_engine_durability::test_the_checkpoint_runs_every_ten_seconds`
(fails at 5 s). Docs: every "5 s" for the engine checkpoint in the
architecture book (overview, message architecture, file formats, guided
tour, order flow, performance) and the reference manual.

### Halt outliers in wp16 (look only, no code)

- **Longest L1, 26.2 s (UAL, 13:07:29Z)**: two extensions (8 s halt plus
  two ~9 s extensions), the first double extension in a soak. Every other L1
  over 12 s (10 of them; wp15: 8) has exactly one extension. Extensions
  31 vs 22, in line with the higher load. The mechanism, not a stall.
- **Reopen no-cross 38 vs 24**: all after L1 halts; no symbol dominates
  (SONY 3, K and UNP 2 each); spread over the day; not tied to many
  concurrent halts (median 4 concurrent halts at a no-cross reopen against
  5 at all reopens). The rise is about 2.4 σ on a Poisson count: watch it
  in the next soak, no action now.

### Decisions (2026-12-10)

- p99 CRIT on a draining window: no change until the next soak's
  slow-dispatch lines show which messages wait.
- Next soak: after this work is committed, same set-up as wp15/wp16,
  analysed automatically.
- Snapshot on the loop: checkpoint interval 10 s (above), no incremental
  snapshot.
- Halt drift: looked at the outliers (above); nothing to fix.

Checks (X61, HPL03 and the 10 s interval together): full suite 17,414
passed (92 %), black, flake8, mypy, pyright, `make _check` clean. An
earlier run had one failure in
`test_log_srv_pubsub::test_a_wedged_subscriber_does_not_grow_the_server`,
which passes alone 3 of 3 times (timing under `-n logical`, unrelated).

## 6. wp17 soak (2026-12-11, 00:15–07:15)

Image `0.88.0-wp17` from ca9feb440 (X61, WP-HPL03, 10 s checkpoint, plus
80f9b072e), clean data directory, the wp15/wp16 set-up. Started at 00:15
so the run does not cross a date change.

| | wp15 | wp16 | wp17 |
|---|---|---|---|
| Forensics | 53/53 | 52/53 (C7, X61) | **53/53** |
| Halts (L1/L2/L3) | 2,993 (2,926/66/1) | 3,193 (3,110/80/3) | 2,920 (2,847/69/4) |
| Median wall L1 / L2 | 8.1 / 25.9 s | 8.1 / 25.8 s | 8.2 / 25.7 s |
| Longest L1 | 14.4 s | 26.2 s (2 ext.) | 14.3 s |
| Max concurrent halts | 26 | 27 | 32 |
| Reopen no-cross | 0.8 % (24) | 1.2 % (38) | 0.9 % (27) |
| `engine.msgs_in` p99 / max per s | 1,584 / – | 1,860 / 2,109 | 1,935 / 2,225 |
| `gtc_flush_ms` p90 / p99 / max | 128 / 192 / 632 | 57 / 82 / 121 | 58 / 79 / 96 |
| `checkpoint_write_ms` p99 / max | – | 125 / 436 | 135 / 563 |
| Beacons with a dispatch ≥ 20 ms / ≥ 50 ms | 145 / 0 | 448 / 312 | 389 / 253 |
| Slowest sampled dispatch | 47.1 ms | 121.1 ms | 113.4 ms |
| `engine_handle_p99_us` CRIT | 2 | 1 | 0 |
| Other THRESHOLD | – | – | `host_cpu_pct` CRIT 95.6 % for 31 s (05:58Z) |

(wp14, before WP-TS04 and HPL: 146 / 0 beacons ≥ 20 / ≥ 50 ms, slowest
47.3 ms, so wp15 is the baseline before HPL02.)

**X61 confirmed**: C7 passes. **No-cross is back to 0.9 %**: wp16's 1.2 %
was noise. **The 10 s interval** left `gtc_flush_ms` per checkpoint as it
was (the snapshot, max 96 ms) and halves how often it happens.

**HPL03 works: 413 slow-dispatch lines, and they settle the question.**

- 405 were off the CPU (on CPU < 50 % of the wall time): `order.new` 181,
  `book.snapshot_request` 86, `system.session_state_request` 45,
  `quote.new` 41, `system.gateways_request` 22, cancels. Wall p50 18.5 ms,
  p90 69 ms, max 113 ms, with 0.4–2.7 ms on the CPU. Even a session-state
  request (trivial) in CLOSED waited 10+ ms. GC was over 1 ms in one line.
- 8 were real CPU: the 7 `session.transition` into PRE_OPEN (18–32 ms) and
  one reference request (10.7 ms).

So the slow dispatches are the engine thread waiting for the GIL, not the
matching code, and the wait grew with HPL02: windows with a dispatch of
50 ms or more went from 0 (wp14, wp15) to 250–310 per run, the worst from
47 to ~120 ms. The health beacon (B3) was there in wp14/wp15 too, so it is
at most the ≤ 47 ms baseline.

**Why the writer thread does this.** On Python 3.14 `json.dumps` (also
with `indent`) is the C encoder: it holds the GIL for the whole call,
~30–60 ms for the order file at 9,000 orders, then the book stats. A
dispatch that is running when it starts cannot go on until it ends, and a
dispatch releases the GIL at every ZeroMQ send, so it can wait behind the
writer more than once. In wp15 the same serialising ran on the loop
between dispatches: arriving orders queued for it (invisible to
`handle_us`), and the disk time came on top. Now the disk time is gone from
the loop, but the serialising shows inside dispatches. Real waits are
still shorter than wp15's (no 632 ms disk stalls), but up to ~110 ms every
10 s is avoidable.

Measured (stand-in loop thread doing 20 GIL releases per dispatch, writer
serialising 18,000 order dicts):

| Writer | Writer time | Loop's worst dispatch meanwhile |
|---|---|---|
| one `json.dumps` (now) | 77–114 ms | the whole dump (loop got 1 turn) |
| chunks of 250, `sleep(0)` between | 66–91 ms | 48–66 ms (the writer takes the GIL straight back) |
| chunks of 100, `sleep(0.001)` between | ~425 ms | ~14 ms, p99 < 1 ms |
| chunks of 50, `sleep(0.002)` between | ~1,040 ms | ~15 ms, p99 < 1 ms |

### Proposed: WP-HPL04 — the writer serialises in small slices

`write_json` in the writer thread encodes a list payload in slices of about
100 entries (`json.dumps` of each slice, joined), sleeping 1 ms between
slices, so it never holds the GIL for more than ~1–2 ms; the book-stats
dict likewise by symbol. The output stays the same JSON (a test compares
it with `json.dumps(payload, indent=2)` byte for byte, or at least loads
equal). The synchronous saves (shutdown, end-of-day archive, audit re-run)
need no pause. A checkpoint then takes ~0.5 s of writer time, well inside
the 10 s interval; newest-wins already covers a slow one.

Expected in the next soak: beacons with a dispatch ≥ 50 ms back to ~0, the
slowest sampled dispatch at or below wp15's 47 ms, `checkpoint_write_ms`
higher (it includes the pauses).

Not proposed: serialising on the loop again (orders queue for it, as in
wp15); `sys.setswitchinterval` (process-wide, hides the cause); B3 (the
beacon is not the source of the new tail).

## 7. WP-HPL04: the writer serialises in slices (done 2026-12-11)

As built (`engine/persistence.py`):

- `json_slices(payload, pause)` yields the text of
  `json.dumps(payload, indent=2)` in pieces: a list or dict is encoded
  `SLICE_ENTRIES` (100) top-level entries at a time, each slice's text
  between its bracket lines, with `pause()` between slices. A scalar or an
  empty payload is one piece.
- `write_json(path, payload, pause=None)`: no pause, one `json.dumps` as
  before (shutdown, end-of-day archive, audit re-run); with a pause, the
  pieces. `CheckpointWriter` passes a 1 ms sleep (`SLICE_PAUSE_SEC`).
- `atomic_write_text` takes the text or its pieces, and writes the pieces to
  the temporary file as they come. Planned was to join the slices first; a
  measurement showed joining ~10 MB (13 ms) and writing it in one call
  (7 ms) still held the GIL for ~20 ms more, so the pieces are streamed.

Measured with the real `CheckpointWriter` (18,000 order dicts, ~10 MB) and
a stand-in loop thread doing 20 GIL releases per dispatch, the longest gap
between two loop dispatches during the write:

| Writer | Write time | Longest loop gap |
|---|---|---|
| one `json.dumps` (HPL02) | 81–113 ms | 71–104 ms |
| slices, joined, one write | ~460 ms | 28–30 ms |
| slices streamed (HPL04) | ~425 ms | 2.0–2.2 ms |

The file read back equals the payload; the text is byte-identical to the
one-shot text (tested).

Tests (`tests/test_engine_checkpoint_writer.py::TestSlicedSerialisation`):
the pieces join to `json.dumps(indent=2)` for lists over one, at and under
one slice, a dict over one slice, one-entry, empty and nested-empty
payloads (strings with escaped newlines, quotes, non-ASCII); a pause
between slices only, none before the file asks for the pieces; a
synchronous save never slices; the writer thread sleeps `SLICE_PAUSE_SEC`
between slices (twice for three slices) and the file is right. The
`_Gate` fake `write_json` takes the new keyword.

Docs: performance chapter (why a thread is not enough, slices, real sleep),
operator persistence chapter (`checkpoint_write_ms` of a few hundred ms is
normal), Operator-Dashboard metric row.

Checks: full suite 17,425 passed (92 %), black, flake8, mypy, pyright,
`make _check` clean.

Next soak checks: beacons with a dispatch ≥ 50 ms back to ~0 (wp17: 253),
the slowest sampled dispatch ≤ wp15's 47 ms, fewer off-CPU slow-dispatch
lines than wp17's 405, `checkpoint_write_ms` around 0.5 s.

## 8. Does pm-audit need batching or a writer thread? (2026-12-11)

Question: `audit.feed_lag_ms` reached 2.5–2.7 s in wp16/wp17 (p99 ~480 ms).
Is pm-audit too slow, and should it batch writes or write on a thread?

**No.** pm-audit keeps up, and most of what its lag gauge shows is not its
own delay:

- **It already batches.** One `write` per 100 lines (or at least every
  10 s), `fsync` at most once a second, file rolls and zstd archiving in a
  separate process.
- **It keeps up at the open.** wp17's open (02:16:56–02:18:30): pm-audit
  recorded up to 18,700 messages/s; its backlog (messages the engine had
  created, by msg id, minus messages recorded) peaked at ~7,100 for one
  second at the first burst and stayed under ~4,200 (about 0.5 s of
  traffic) after that. No loss all run (`missed_messages`,
  `sequence_discontinuities`, `decode_errors` 0); the 200,000 receive HWM
  is ~40× the largest backlog. Mean receive-thread CPU 9 %.
- **The disk is not the problem.** Writing like pm-audit at the open's rate
  (70 KB `write`s at 150/s, `fsync` every second) on the same btrfs volume:
  `write` p99 0.2 ms, `fsync` ≤ 6 ms, unchanged with a SQLite WAL writer,
  a 6 MB checkpoint and a 10 MB/s appender running next to it.
- **It is off the trading path.** The engine publishes; a slow subscriber
  can only fall behind or (past its HWM) drop, never slow the engine.

**What the 2–3 s really is.** The late lines are all inbound commands
(`order.new`, `order.cancel`, `order.amend`, OCO, combo): in the busiest
minute, half of the `order.new` lines were ≥ 1 s late, while acks, fills,
trades and book messages were not late at all. A command keeps the msg id
its gateway gave it, so its "lag" includes the time it waited in the
engine's input queue. That queue is the finding:

| Gateway msg id → engine `order.ack` | wp15 | wp17 |
|---|---|---|
| p50 / p90 | 5 / 193 ms | 5 / 198 ms |
| p99 / p99.9 / max | 1,124 / 1,790 / 2,592 ms | 1,546 / 2,684 / 3,121 ms |
| orders waiting ≥ 100 ms / ≥ 1 s | 17.5 % / 1.3 % | 17.9 % / 1.8 % |
| minute :17 (the open) p99, share ≥ 1 s | 1,579 ms, 4.9 % | 2,494 ms, 7.2 % |
| continuous minutes :19–:32 p99 | 184–480 ms | 168–402 ms |

(`acklat.py` in the run directory; both stamps are on the same host clock,
and pm-audit's own delay is not in it.)

**Why the engine queues at the open: halt-forced full checkpoints.**
`_flush_persistence` writes a checkpoint whenever the halt set changed
(`halts != self._saved_halts`), not only every 10 s. At the open the
breakers trip and reopen continuously: 3–9 halt/resume events every
second from 02:16:56 to past 02:18:20. So every 200 ms maintenance tick
takes a full checkpoint: a 34–80 ms snapshot of every resting order on
the loop (`gtc_flush_ms` at 02:17), up to five times a second, i.e.
roughly 20–40 % of the loop, plus the writer serialising non-stop (its
thread at 22–39 % CPU in those windows, against ~1 % for one checkpoint
per 10 s), competing for the GIL. The engine thread ran only 54–71 % with
seconds of orders queued, acking 1,000–1,500 orders/s. Over the run there
were ~5,900 halt changes against 2,520 periodic checkpoints, so most
checkpoints are halt-forced, and most of those fall in the first two
minutes of each sim day. wp15 (checkpoint on the loop) had the same
pattern; HPL02/HPL04 make each checkpoint cheaper for the loop but not
fewer.

### Proposed

- **WP-HPL05 — a halt change saves only the halts.** The halts live in
  `book_stats.json` (~340 KB, ~2 ms to build and dump). On a halt-only
  change, checkpoint that file alone and leave the orders and combos to
  the 10 s cadence; a restart already accepts orders up to 10 s old, and
  the halt state stays as fresh as now. Expected: no full snapshot more
  than every 10 s, the open's ack p99 down from ~2.5 s, fewer
  ≥ 1 s orders. Check why halts were made to force a checkpoint (restart
  while halted) and keep that test passing.
- **WP-HPL06 — measure the queue, and keep pm-audit's gauge honest.** An
  engine gauge `engine.queue_ms_p99`: for sampled commands, dispatch start
  minus the time in the command's msg id (gateway send to engine pickup),
  the number traders feel and that no metric shows today. And
  `audit.feed_lag_ms` over engine-originated messages only (or a separate
  gauge for commands), so it measures pm-audit and no longer looks like an
  audit problem.

Not proposed: batching or a writer thread in pm-audit (it is neither
CPU- nor I/O-bound and has 40× buffer headroom).

## 9. WP-HPL05 and WP-HPL06 (done 2026-12-11)

### WP-HPL05: a halt change writes only the halts

Why halts forced a checkpoint: L021 (WP-FL03), so an operator halt
survives an abrupt exit and a restart re-announces it. Only
`book_stats.json` carries the halts, and the restart tests
(`test_engine_restart_contract.py`, halts across a restart) read the halts
from that file and the orders from the live engine, so they hold as
before.

As built (`engine/main.py::_flush_persistence`): a checkpoint is *full*
when forced or when `_PERSIST_INTERVAL_SEC` has passed since the last full
one; a halt change in between submits `BOOK_STATS_FILE` alone and leaves
`_last_persist` as it is, so the next full checkpoint stays on its 10 s
cadence. `engine.gtc_flush_ms` is set by full checkpoints only (a 2 ms
halt-only write would hide the snapshot cost at the open); the debug
counters are `persist_checkpoints` and `persist_halt_checkpoints`.

`CheckpointWriter` newest-wins is now per file (`_pending` is a dict keyed
by path, merged on submit): before, a halt-only submit would have replaced
a full checkpoint still waiting, and its orders would never be written.

Tests: `test_engine_durability.py::test_a_halt_change_writes_only_the_halts_and_keeps_the_interval`
(full at t, halt at t+3 writes the stats file without a snapshot and
leaves `gtc_flush_ms`, nothing at t+6, full at t+10; fails on the old code
with 2 snapshots) and
`test_engine_checkpoint_writer.py::test_a_partial_checkpoint_keeps_the_other_pending_files`.

### WP-HPL06: measure the queue; pm-audit's gauge measures pm-audit

- **`engine.queue_ms_p99`.** For each sampled dispatch the loop reads the
  wall clock and subtracts the time in the sender's ULID (`cause.msg_id`,
  already decoded for causality), clamped at 0; -1 when there is no
  envelope. Stored in the latency ring beside the other per-sample
  figures; the gauge is the p99 over the order-entry samples of the last
  60 s that have a known wait. Cost: one `time.time_ns()` and one
  `ulid_millis` on 1 message in 16.
- **`audit.feed_lag_ms`** leaves out topics on the `engine_push` transport
  (`TOPIC_REGISTRY`): every command the engine echoes is one, and nothing
  the engine originates is.

Tests: `test_engine_metrics.py`: the p99 over order entry with a known
wait (unknown and non-order samples left out); the real `run()` loop
records ~500 ms for an order whose id was minted 500 ms earlier (fails
without the loop wiring); the beacon's metric set includes the new gauge.
`test_audit_main_runtime.py::test_feed_lag_leaves_out_the_commands_the_engine_echoes`
(`order.new` and `risk.symbol_halt` 3 s old: recorded, lag 0).

Docs: performance chapter (halt-only write, `queue_ms_p99` and how to read
it), operator persistence chapter (only `book_stats.json` on a halt),
operator audit-trail chapter (what `feed_lag_ms` leaves out and why),
Operator-Dashboard §8.4 row and the `audit.feed_lag_ms` row.

Not done: no dashboard panel or monitor threshold for `queue_ms_p99`; the
beacon carries it, and pm-monitor's snapshot passes it on like every
unlabelled engine gauge, so the soak analysis can read it.

Checks: full suite 17,430 passed, 2 skipped (92.5 %), black, flake8, mypy,
pyright, `make _check` clean.

Next soak checks: `persist_checkpoints` about 2,520 for 7 h with no
halt-forced full ones; at the open (minute :17) the gateway→ack p99 well
under wp17's 2.5 s and the share of orders waiting ≥ 1 s well under 7.2 %
(`acklat.py`); `engine.queue_ms_p99` tracks that p99; `audit.feed_lag_ms`
peaks well under a second; plus the HPL04 checks in §7.

## 10. wp18 soak (2026-12-11, 15:58–22:59)

Built from v0.89.0 (7dea07bb8, clean tree, HPL04–06 in), clean data dir,
same settings as wp17 (300 traders, EM_SPEED=24, 7 h, forensics
`--jobs 4 --slow`). Forensics 53/53 PASS, 5 INFO.

| | wp17 | wp18 |
|---|---|---|
| Gateway msg id → `order.ack` p50 / p90 / p99 | 5 / 198 / 1,546 ms | 4 / 46 / 361 ms |
| p99.9 / max | 2,684 / 3,121 ms | 746 / 860 ms |
| Orders waiting ≥ 100 ms / ≥ 1 s | 17.9 % / 1.8 % | 4.5 % / 0 |
| The open (wp17 :17, wp18 :00): p99 / max | 2,494 / 3,121 ms | 657 / 860 ms |
| Beacons with a dispatch ≥ 50 ms | 253 | 4 |
| `engine.handle_us_max` p90 / p99 | 54.7 / 87.4 ms | 15.6 / 40.7 ms |
| Slow-dispatch lines (≥ 10 ms) / off-CPU / ≥ 50 ms | 413 / 405 / 103 | 307 / 299 / 3 |
| `audit.feed_lag_ms` p99 / max | 481 / 2,658 ms | 279 / 699 ms |
| `engine.busy_pct` p99 | 90.7 | 67.4 |
| `engine.checkpoint_write_ms` p99 / max | 135 / 563 ms | 291 / 659 ms |
| Writer thread CPU mean / max (10 s windows) | — | 0.9 / 15 % |

- **HPL05 works.** Halt changes (3,158 halts, 3,158 resumes) no longer
  queue orders. At the open the p99 wait is a quarter of wp17's, and no
  order waited a second.
- **HPL04 works.** The slow dispatches that remain are short: 75 of 20 ms
  or more (wp17: 202), and the off-CPU worst case was 79 ms (wp17: 113).
  The writer is slower per checkpoint (pauses between slices), as
  designed.
- **HPL06.** `engine.queue_ms_p99`: p50 0, p90 123, p99 336, max 847 ms.
  This agrees with the audit-measured gateway→ack p99 (361 ms) and max
  (860 ms). `audit.feed_lag_ms` now stays under 0.7 s: it was the queue
  all along.
- **One on-CPU slow dispatch:** `session.transition` to CLOSED at 16:16
  took 364 ms (335 ms on CPU), the first close of the run. Transitions are
  ~120 ms by design; this one is a single case. Look at it again if it
  repeats.
- ALF warnings (589) all at 22:58, the container stop at the end of the
  run (wp17 had the same at its end).

Result: the open queueing found in §8 is fixed. No further WP proposed
from this soak.

## 11. Follow-ups from the soak campaign (done 2026-12-12)

From the Soak Lessons Learned review (§8.2 R5, R6; §8.3 B4, B6), done
test-first.

**1. `engine_queue_p99_ms` threshold and the dashboard tile (R6).** A
configurable rule, warn 500 ms, crit 2,000 ms, judged like
`engine_handle_p99_us`: a warning only after 90 s over (the figure covers a
minute), and only on 100 samples or more. wp18 at 300 traders peaked at
847 ms and never stayed above 500 ms for more than ~14 s; wp17's open, with
orders queued for seconds, would have raised CRIT. The snapshot carries
`TradingStats.queue_p99_ms`; the dashboard's Engine latency row has an
*Order wait p99* tile coloured by pm-monitor's breach.

**2. `stats_feed_lag_ms` threshold (R5, interim).** Warn 10 s, crit 30 s,
on pm-stats' beacon. Its receive queue of 300k records holds about 35-50 s
at its drain rate; wp18 peaked at ~1 s.

Both rules reach every mirror: `MonitorThresholds`, the verifier (derived),
pm-config-gen (comment block, `--monitor-threshold` help, zsh completion),
config-gui (schema, defaults, Monitor tab, generated comments), the dash
bridge's defaults, the example configurations' comment block (edited, not
regenerated: they were last generated by v0.79 and regenerating brings
unrelated changes), and the docs (reference manual, operator setup, health
monitor and dashboard chapters, Operator-Dashboard design). A deployed
artifact compiled before this change lacks the two rules: pm-monitor uses
their defaults, but the dash bridge refuses it until it is compiled again
(documented in the dashboard chapter's troubleshooting).

**3. B4: clearing's daily row across midnight.** One flush batch holding
trades of two dates gave the earlier date's row the position at the flush,
including the next date's trades (wp6: AI199/JBHT -345 for -358), and the
next date's marks. `Ledger._close_earlier_days` freezes the end state of a
symbol's pending earlier-date rows when the symbol's first trade of a later
date arrives; the frozen values follow a precision change like the rest of
the row. Tests: `tests/test_clearing_ledger.py::TestABatchAcrossMidnight`
(three fail on the old code).

**4. B6: pm-monitor's daily totals at midnight. Accepted (decided
2026-12-12).** A counter reports a running total every 2 s and pm-monitor
dates the increment by receipt, so the interval spanning midnight goes
whole to the new day. An exact split would need a send time on every beacon
and an extra beacon at the session's midnight from every process; not worth
it for a few seconds of counts that clearing dates exactly. Documented in
the health-monitor chapter and `monitor/store.py`; forensics B6 now lets a
day miss its last slack (15 s) of events and the next day hold them
(`test_b6_allows_the_interval_across_midnight_on_the_next_day`,
`test_b6_still_finds_a_day_booked_well_after_midnight`).
