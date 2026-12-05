# WP-5 soak: findings and actions

Date: 2026-12-04

Status: stats-ingest part of P0/P1 implemented and verified by one clean
seven-hour 300-trader soak (2026-12-05, [§6](#6-outcome-stats-ingest-fix-and-300-trader-soak-2026-12-05));
durable replay/repair (P1 items 3–4), the halt/reopen P1 and P2 remain open

## Summary

The [WP-5 rerun](EduMatcher-Sim-Trader-Count.md) used the 0.86.2 image
containing the 20,000-message publisher high-water mark, with 100, 300 and
500 AI traders in separate seven-hour runs at `EM_SPEED=24`.

| Traders | Missing trade IDs in stats | Missing publisher sequence numbers on stats subscriptions | Failed forensic checks |
|---:|---:|---:|---:|
| 100 | 0 | 0 | 5 |
| 300 | 81,617 | 482,529 | 20 |
| 500 | 144,317 | 828,159 | 20 |

These are different measurements, not additive totals. The sequence-number
count includes multiple topics, including the trade messages already counted
in the trade-ID total. A failed check can report many violations; different
checks can report consequences of the same missing event.

**Conclusions:**

1. The 300- and 500-trader runs lost substantial data on the **stats
   subscriber path**, not demonstrably at the engine. A burst overwhelming
   its bounded PUB/SUB path is strongly supported, but the precise queue
   that overflowed and the costs of individual operations were not measured.
2. The forensic failures have **multiple causes**: real missing stats data;
   a misleading engine halt/resume publication order; and demonstrated
   mistakes or clock assumptions in individual forensic checks. Other
   independent replay disagreements remain unexplained. A failure is not
   automatically an engine defect or a false alarm.
3. Audit A5 found no missing sequence numbers in these three runs. This is
   evidence for these recordings, not a guarantee of future audit
   completeness. Healthy containers do not establish data completeness.
   The 300- and 500-trader configurations are **not signed off**.

**Update (2026-12-05).** The stats bottleneck was measured. It was
per-message SQLite commits, plus WAL checkpointing and a random-key index on
a multi-GB `stats.db`. It was fixed by group commit, tuned pragmas and a
deeper subscriber buffer. A repeat seven-hour 300-trader soak then recorded
**no stats feed gaps, no dropped records and no missed audit messages**, and
every forensic check that depends on complete stats data passed. On this
evidence the safe upper limit is **300 AI traders**; 500 is not supported.
See [§6](#6-outcome-stats-ingest-fix-and-300-trader-soak-2026-12-05).

## 1. What a missing stats trade ID means

The engine assigns each execution an ID of the form `run_seq-counter`, with a
dense counter within an engine start. `pm-stats` subscribes to
`trade.executed` and records executions in `stats.db`'s `trade_log`; clearing
records them independently in `clearing.db`'s `trade_events`.

In the 500-trader run, stats has a gap from `000001-000028119` through
`000001-000034399`, inclusive: **6,281 executions**. For example,
`000001-000028119` is a NEM trade for 9 units at 224.45. It is present in
clearing and the audit but absent from stats. The audit has it at
`08:04:35.519Z`, topic sequence 28119, engine sequence 304324; the next
trade stats received after the gap is `000001-000034400` at `08:04:40.653Z`.
Stats' `feed_gaps` records both a `trade.executed` publisher-sequence jump
and a trade-ID jump for this interval. They are two observations of the
same missing trades, **not 12,562 lost trades**.

For the full 500-trader common comparison cut, A1 finds exactly 144,317
clearing-only IDs, and A2 finds 21 missing ranges in stats and none in
clearing. A5 finds no global or per-topic audit sequence gaps. These
observations establish that stats is incomplete; they do not prove every
other subscriber received every message.

The affected stats trade log and its derived volume, turnover, OHLC and VWAP
can be incomplete or wrong. Missing order ACKs, fills and other lifecycle
messages can also make stats' order history incomplete. The consequences
depend on which events were lost; do not assume that every aggregate or every
individual forensic violation is wrong in the same way.

## 2. Why stats lost data

### Observed

- All 21 trade-gap ranges in each of the 300- and 500-trader runs cluster
  around the opening bursts of the accelerated sessions. The 100-trader run
  had no detected stats gaps.
- In the 500-trader example above, audit records 64,798 engine messages
  between the first missing and first later received trade, inclusive. Of
  these, **35,728 match stats' subscribed engine-topic prefixes**, including
  6,282 trade messages, over approximately 5.13 seconds. Audit subscribes
  to more topics; the 64,798 total is not the stats input rate.
- The publisher-sequence gap was recorded by stats at `08:05:02.156Z`,
  approximately 21.5 seconds after the first post-gap trade's engine/audit
  timestamp. This is evidence of substantial processing delay, not a direct
  measurement of queue occupancy. The trade-ID gap row uses the trade's
  engine timestamp, not its detection time.
- At 500 traders, `pm-stats` reached 90% process CPU; the early `08:05`
  minute averaged 78.45% and had a 561 ms maximum measured loop lag. The
  largest loop lag over the run was 1,045.7 ms. Neither metric isolates the
  cause of the bottleneck.
- There were no stats log messages reporting failed decoding or failed
  recording in the 300- and 500-trader runs.

### Mechanism and confidence

The engine's publisher has `SNDHWM=20,000`; stats uses an independent
subscriber with `RCVHWM=100,000`. Its
[subscriber and receive loop](../src/edumatcher/stats/main.py) process
subscribed messages on one receive thread. Trade recording synchronously
inserts the trade and updates the daily rollup in a SQLite transaction;
order events also use individual transactions. Detecting a topic gap logs
and writes a separate `feed_gaps` row. Audit is a separate subscriber.

The evidence strongly supports this chain: **arrival bursts outrun stats'
ability to drain its bounded PUB/SUB path, messages are dropped, and the
next received sequence exposes the gaps**. Synchronous per-event work and
gap handling are plausible contributors by inspection. This run did not
measure the exact queue occupancy, identify which ZeroMQ queue dropped each
message, profile the individual operations, or prove that a particular
transaction is the sole bottleneck. Investigate those rather than treating a
larger buffer as a demonstrated cure.

PUB/SUB is not a durable recovery protocol. A larger finite buffer can absorb
a longer burst but cannot guarantee delivery through sustained overload,
restart or disconnect. The audit's larger subscriber buffer and its passing
A5 explain why it can provide independent evidence here; they do not make
it an infallible recovery source in future runs.

## 3. What the forensic failures mean

`pm-sim-forensics` compares recorded facts with other stores, an independent
matching replay, and a fresh engine replay. **FAIL** means a check found a
disagreement or rule violation; the violation count is not a count of lost
messages. The following table covers every check that failed in at least one
rerun. Numbers are violations at 100 / 300 / 500 traders; zero means that
check passed in that run.

| Check | 100 / 300 / 500 | Meaning and evidence |
|---|---:|---|
| A1 | 0 / 81,617 / 144,317 | Trade IDs differ between stats and clearing: confirmed stats-only loss through the common cut. |
| A2 | 0 / 21 / 21 | Missing trade-ID **ranges**, all reported in stats. |
| A4 | 11 / 0 / 0 | Trade timestamp or session-phase mismatch. The ACN example is a demonstrated phase-clock false positive; other instances need classification (§3.2). |
| B1 | 0 / 163,208 / 288,580 | Trade-side versus recorded FILL references disagree. Missing stats order events can cause this; individual cases need reconciliation. |
| B2 | 0 / 92,041 / 158,304 | Recorded FILL quantity versus clearing executions disagrees. Missing stats events can cause this; not every case has been proved. |
| B7 | 0 / 24,459 / 37,668 | Loss/error indicators and recorded feed gaps are nonzero. These are check violations, not the number of missing messages. |
| C1 | 0 / 52,734 / 84,006 | Order starts/acceptance history disagrees. One missing-ACK example is confirmed (§3.1). |
| C2 | 0 / 21 / 62 | Recorded event after a terminal state; loss can distort lifecycle reconstruction. Individual cases remain to be checked. |
| C3 | 0 / 4,625 / 5,035 | Recorded fill/remaining quantity progression disagrees; missing events can contribute. |
| C4 | 0 / 47,034 / 67,779 | Stats-derived live orders disagree with persisted book; missing events can contribute. |
| C5 | 0 / 4 / 10 | OCO/combo lifecycle disagreement; missing events can contribute, but no blanket false-positive claim is justified. |
| C6 | 0 / 216 / 472 | Cancel reasons or recorded rejects versus engine counter disagree; incomplete order history can contribute. |
| C7 | 0 / 3 / 3,305 | Independent audit replay disagrees on stop triggers. Root causes remain open; do not attribute these to stats loss. |
| C12 | 0 / 1,351 / 3,518 | Refusal versus reconstructed state/book. A specific halt-state false positive is confirmed (§3.3); other refusal and preflight cases remain open. |
| D1 | 0 / 4,146 / 10,227 | Snapshot appears crossed while replay thinks the symbol is continuous. A specific halt-state false positive is confirmed (§3.3). |
| D2 | 0 / 6,460 / 18,316 | Replay's post-dispatch book appears crossed while continuous. A specific halt-state false positive is confirmed (§3.3). |
| D6 | 4 / 1 / 9 | Auction price/quantity versus replay. MU's clamped closing backstop is a demonstrated comparison mistake (§3.5); remaining cases need classification. |
| D9 | 8 / 19 / 97 | Independent book replay/remaining quantity discrepancies. A specific quote/stop false positive is reproduced (§3.6); remaining cases are open. |
| D11 | 41 / 1,676 / 3,902 | Continuous trade while replay thinks a symbol is halted. A specific reopen timing false positive is established (§3.4); other instances remain open. |
| D12 | 0 / 15 / 7 | Independent circuit-breaker reference/window or transition disagreement; root causes remain open. |
| G3 | 3 / 2 / 2 | Archived close versus checkpoint/next start. A 500-trader accelerated-clock overwrite/comparison artifact is confirmed (§3.7); classify other instances separately. |

### 3.1 Confirmed missing ACK behind one C1

At 500 traders, order `000007740dad342500c88fbe502dddca` (AI053, IFF)
appears in stats as a FILL at `08:07:52.553Z` without its ACK. The audit
contains the corresponding `order.new` and accepted `order.ack.AI053` at
`08:04:51.301Z`, and the later FILL. For this order the C1 finding is caused
by an incomplete stats history, **not evidence that the engine failed to
acknowledge it**. This does not classify the other C1 cases.

### 3.2 A4 compares two different clocks

In the 100-trader run, A4 reports ACN trade `000001-000210763` as continuous
matching during `OPENING_AUCTION`. The audit shows `session.state
CONTINUOUS` at `20:39:15.637Z`, engine sequence 4648436, before the
`quote.new` dispatch and trade at engine sequence 4649113. The trade's
engine timestamp is `20:39:15.678095391Z`. Clearing's `PHASE CONTINUOUS`
row is stamped at **clearing receipt**, `20:39:15.680113819Z`.

[A4](../src/edumatcher/sim_forensics/checks/trades.py) compares engine
trade timestamps to those clearing-receipt timestamps;
[clearing](../src/edumatcher/clearing/main.py) assigns the latter on
receipt. The clock mismatch places this trade on the wrong side of the
transition. Use a trustworthy engine-side phase boundary/order for this
check; do not simply add an arbitrary tolerance that could hide a genuine
out-of-phase trade. Classify the other A4 findings too.

### 3.3 Halt/resume messages can describe the wrong current state

In the 500-trader LVS reopen chain `01M901W3QPECJCGW1QK4KX4B9B`, a
reopening auction and stop cascade result in a **new**
`circuit_breaker.halt.LVS` at engine sequence 1801481. The old
`circuit_breaker.resume.LVS` is then published at sequence 1801484. An IOC
order shortly afterwards is rejected with `CIRCUIT_BREAKER_ACTIVE`: the
engine really is newly halted although the last wire event says resume.

In [the engine](../src/edumatcher/engine/main.py), the old breaker is
deactivated, `_run_uncross` runs triggered stops and can publish a new halt,
and only then is the old resume published. The forensic replay consumes
halt/resume in publication order. This explains a specific LVS C12 rejection
finding and later D1/D2 crossed-book findings: crossing is permitted while
actually halted, but the replay believes the old resume made the book
continuous. It is a real externally misleading event-order problem, even
when the resulting forensic violations are false positives.

Another trade in this dispatch appears after the new halt message. Matching
can produce a batch before its trades are published and checked by the
breaker, so publication order alone does not establish an illegal new
dispatch. Define and test the intended atomic-dispatch and halt semantics
before deciding whether that trade is a separate engine-rule violation.
Do not extrapolate this one chain to every C12, D1 or D2 finding.

### 3.4 D11 can apply the pre-reopen halt to the entire chain

In PFE chain `01M901GAJ48WEM8M9M2R9YX2NN`, the engine deactivates the old
halt before the reopening uncross; an auction print triggers stops that
produce continuous trades `000001-000093328` and `000001-000093329` before
the old resume notification is sent. D11 checks the halted state held
**before the whole dispatch** in
[matching replay](../src/edumatcher/sim_forensics/checks/matching.py), so
it flags those trades even though the old halt was internally deactivated.
The late notification alone is not proof of trading during the old halt.
Whether all such stop-cascade trades are allowed must be decided against the
market contract; other D11 findings need independent classification.

### 3.5 D6 treats a clamped backstop as an ordinary equilibrium

In the 100-trader MU close chain `01M8YV233S5XECHNH4AR2VNKJ2`, the
audit's `UNCROSS_PRICE` has `rule=OVERRIDE`, price 244.51 and indicative
quantity 135. The `auction.result` has `reason=BACKSTOP`, price 244.51,
quantity 0 and zero trades; the resume says `CLOSING_BACKSTOP` and
`clamped=true`. D6 reports no print versus its ordinary replay equilibrium
of 245.44 and 135.

The [replay comparison](../src/edumatcher/sim_forensics/checks/matching.py)
skips the ordinary *decision* comparison for `OVERRIDE`, but still compares
the actual prints against the unmodified ordinary equilibrium. That
comparison does not model this clamped backstop. This establishes the
mechanism for the MU finding, not the remaining D6 cases.

### 3.6 D9 applies a later cancellation too early

In the 500-trader CRWD chain `01M901D3W4D0QC9T7VC8DH6P0E`, quote bid
`75904c3b27e928183c3527588cf0bc93` first trades, rests, and is the passive
side of triggered-stop trade `000001-000074040`. A later
`CIRCUIT_BREAKER_HALT` cancellation removes its remaining 80 units.
The audit records both the trade and that later cancellation.

The matching replay collects every cancellation in a dispatch into `dying`
before replaying its trades. `_process` does not rest a quote leg in that
set, so the triggered stop cannot find the still-live passive quote. A
focused call to the actual replay code, using the same trade/trigger and
later-cancellation pattern, produced **0 D9 findings without the future
cancellation and 1 D9 finding with it**: “trade against an order the
replayed book does not hold.” The later cancellation is being applied too
early in this reproduced case. This does not explain every D9 or C7 finding.

### 3.7 G3 compares different accelerated closes on one wall date

The engine's [archive code](../src/edumatcher/engine/main.py) uses the
session-timezone **wall date** for `eod/<date>/gtc_orders.json`. The
accelerated scheduler makes several simulated closes on that date, each
overwriting the same archive. [G3](../src/edumatcher/sim_forensics/checks/persistence.py)
selects the **first** `PHASE/CLOSED` checkpoint for that wall date and
compares it with the one archive left at the end.

In the 500-trader 2026-12-04 data, the archive has 379 orders. The first
close has 309: 379 archive-only and 309 checkpoint-only. The **seventh**
close has 379, matching the archive exactly with zero missing, extra or
changed orders. This is a demonstrated first-close-versus-last-archive
comparison artifact, not proof the last close is corrupt. It is also a real
limitation: the earlier simulated closes are not separately archived.
Classify other G3 instances individually. Do not silently change normal
production business-date semantics to accommodate accelerated tests.

### 3.8 What the passing checks and scan failure do—and do not—say

- A5 found no audit sequence gaps in these runs; A1/A2 compare only the
  available trade stores through their common cut. B3/B4/B5 passed clearing's
  own position, summary and conservation checks. B8 passed its applicable
  fill/trade checks. None establishes that stats or all consumers are whole.
- E1/E2/E4 passed their engine command-replay and final-book checks. A
  deterministic reproduction of engine behavior is not independent proof
  that every market rule or wire notification is correct.
- E5, E6 and E7 were **skipped** because `--slow` was not requested; they
  did not pass. Earlier pilot reports used a different forensic-tool version,
  so their failure counts are not a controlled comparison.
- The first 100-trader forensic **invocation** could not open SQLite WAL
  databases using a read-only container bind mount. Repeating with a writable
  bind mount allowed SQLite's WAL access and produced the report; the
  forensic code opens the databases read-only. This operational mount failure
  is separate from the report's failed checks.
- Wall time did not advance with the simulation clock, so these runs did
  not exercise multi-day retention expiry.

## 4. Recommended actions and acceptance criteria

### P0 — Preserve evidence and prevent use of incomplete stats

1. Retain the three run directories and forensic outputs, including audit
   rotations, before the session scratch storage is cleaned up. Preserve
   originals; work on copies and record checksums and the common cut.
2. Treat the affected 300/500 stats histories and derived summaries as
   incomplete. Surface feed gaps as an actionable integrity/degraded state,
   distinct from process liveness, and identify the affected interval,
   run, topics and sequence ranges. Do not claim recovery merely because
   later messages resume.
3. Until a fix is validated, reduce load/burst rate or use a configuration
   that demonstrates no loss. Increasing buffers with a memory budget may
   help absorb bursts but is only a temporary mitigation.

**Acceptance:** an injected gap makes the affected interval visibly
incomplete; a normal healthy process cannot mask it. Operators can locate
and preserve the exact source records and know when a repair is complete.

**Outcome (2026-12-05).**
- *Item 1:* the runs, including the new one, are retained in session
  storage ([§5](#5-evidence-and-reproduction)); they are still not a
  repository fixture.
- *Item 2:* this already held. A gap writes a `feed_gaps` row, logs an
  ERROR and makes pm-stats DEGRADED through the `stats_feed_gaps` rule
  (seven times in the 2026-12-04 run). New: a batch SQLite could not
  commit is counted in `stats.records_dropped` and logged as "lost N
  recorded event(s)", so loss inside stats can no longer be silent.
  `stats.feed_lag_ms` and `audit.feed_lag_ms` now show how far behind each
  recorder is *before* it loses anything.
- *Item 3:* superseded by the P1 fix and the clean soak in §6; the limit
  is 300 traders.

### P1 — Measure, then make stats ingest and recovery reliable

1. Measure subscribed arrival and persistence rates by topic, end-to-end
   lag, transaction latency, CPU, backlog and gap-detection overhead during
   opening bursts. Instrument what can actually be measured; do not infer
   ZeroMQ queue occupancy from an HWM alone.
2. Profile and improve the bottleneck. Consider transaction batching and
   separating receive from persistence, while preserving event ordering,
   trade/rollup atomicity, bounded memory and explicit backpressure/loss
   reporting. Moving data to another finite in-memory queue is not recovery.
3. Design a **durable, sequence-aware** capture/replay or reconciliation
   path. For these runs, a verified complete audit is a possible source,
   but an audit gap must itself be detected and treated as unrecoverable
   without another authoritative source. Rebuild both trades and the needed
   order events and recompute affected rollups; trade-only backfill does not
   repair lifecycle history. A recovery facility is proposed here, not
   asserted to exist today.
4. Make restart, duplicate replay, partial repair and crash-during-repair
   idempotent and observable. Preserve the original data until the repaired
   store has been independently reconciled.

**Acceptance:** targeted multi-actor burst, forced-overflow, restart and
interrupted-repair tests compare exact trade IDs, order events and rollups
with authoritative records, demonstrate no duplicates, and prove an
unrecoverable source gap is reported rather than silently accepted. Repeat
the seven-hour 100/300/500 runs with measured lag and resource use; require
zero unexplained publisher or trade-ID gaps and exact cross-store equality
through the verified common cut. Repeat enough runs to characterize
variability; a single clean run is not a reliability guarantee.

**Outcome (2026-12-05).**
- *Items 1–2:* done (§6.1–6.3). Group commit, pragmas, a 300 000-message
  `RCVHWM` and feed-lag gauges; one clean 300-trader soak.
- *Items 3–4 (durable replay and repair):* **not done**. PUB/SUB is still
  best effort. The fix removes the cause at 300 traders and makes any
  remaining loss visible; it does not make loss recoverable.
- *Acceptance:* only one run was made, at 300 traders only. 100 traders
  had no loss before the fix. 500 is outside the supported limit (§6.5).

### P1 — Fix halt/reopen state publication and define dispatch semantics

Fix the producer's observable ordering so a new halt cannot be overwritten
by an older resume notification. Define whether trades already computed in a
dispatch may be published after a halt and what subscribers may infer from
each event. Make the replay model the same documented contract.

**Acceptance:** a test drives a reopen, auction, stop cascade and immediate
new halt; wire event order, final engine state, a subsequent rejection and
subscriber/replay state agree. Also test a normal reopen and a no-trade
reopen. Investigate the other C12/D1/D2/D11 findings rather than dismissing
them by category.

### P2 — Correct the forensic comparisons and resolve independent findings

1. A4: use a reliable engine-side session boundary rather than comparing
   engine trade time with clearing receipt time; cover delayed receipt and
   a genuinely illegal out-of-phase trade.
2. D6: implement the contract for overridden/clamped backstops, including
   no-print outcomes; retain tests that detect genuinely wrong auction
   prices and quantities.
3. D9: model cancellation at its actual point relative to matching and stop
   cascades; cover the CRWD example and a real missing passive order.
4. G3: give accelerated sessions distinct archival identities if historical
   per-session archives are required, or explicitly scope the comparison to
   the archive that exists. Test multiple closes on one wall date and the
   ordinary one-close-per-business-day case.
5. Classify remaining C7, C12, D1/D2, D6, D9, D11 and D12 samples against
   audit chains, engine state and market rules; add focused regression tests
   for each proven mechanism. Do not suppress a check merely to obtain PASS.

**Acceptance:** the identified examples no longer produce false violations,
deliberately invalid scenarios still fail, and every remaining failed check
is either fixed or has a documented, individually supported explanation.
Rerun the forensic suite including E5–E7 where practical and report any
skips.

## 5. Evidence and reproduction

The captured data is currently session scratch data, not a permanent
repository fixture:

```text
/home/ljp/.copilot/session-state/4561740c-fb74-4d39-b617-e53fffe6c216/files/wp5-hwm-runs/
  100/, 300/, 500/                  stopped-run databases, logs and audit
  100-forensics/, 300-forensics/,
    500-forensics/                  report.md and findings.json
  summarize.py                      run summaries
  investigate_g3.py                 all-close archive comparison
```

In the 500-trader data, `audit/audit-2026-12-04.1.log` lines 304326 and
369123 contain the first missing and first later received trades.
`audit-2026-12-04.2.log` contains the CRWD chain at lines 354055 onward.
Search audit rotations by the chain IDs in this document; for the compressed
100-trader audit use `zstdcat` before searching.

To confirm the NEM example on a retained copy, query `trade_events` by
`id='000001-000028119'` in clearing and `trade_log` by
`trade_id='000001-000028119'` in stats; inspect stats `feed_gaps` for
`stream`, `source`, `expected_id`, `received_id` and `missing_count`.
Open SQLite databases read-only and close connections; do not modify the
originals. For the archive comparison, run the retained `investigate_g3.py`
against the same data. The forensic `report.md` and `findings.json` contain
the full check results, samples, comparison cut and tool version.

The run after the stats-ingest fix (§6) is retained alongside:

```text
/home/ljp/.copilot/session-state/4561740c-fb74-4d39-b617-e53fffe6c216/files/wp6-runs/
  300/                      stopped-run data directory (all databases, audit, logs)
  300-forensics/            report.md and findings.json
  300-threads.csv           per-thread CPU ticks, every 10 s, every container process
  300-container.log, 300-*-health.txt, 300-*-processes.txt, 300-resources.csv
  300-analysis.txt          output of analyze.py
  run.sh, thread_sampler.py, analyze.py
../wp6-stats-bench/         bench2.py, bench_audit.py, burst300.pkl (replayed opening burst)
```

## 6. Outcome: stats ingest fix and 300-trader soak (2026-12-05)

### 6.1 What the bottleneck was (measured)

The measurement replayed a real 300-trader opening burst of 395,008
messages, captured from the 2026-12-04 run's audit trail. It drove the real
`StatsRecorder` receive path, using a fake socket in place of ZeroMQ. All
rates are messages per second.

| Configuration | Empty `stats.db` | Real 3.1 GB `stats.db` |
|---|---:|---:|
| Before: one transaction per message | 4,100 | **2,700** |
| One transaction per drained batch (≤ 1000 messages) | 7,100 | 4,500 |
| + `wal_autocheckpoint = 40000` | 13,800 | 5,600 |
| + `mmap_size = 4 GiB` (shipped) | — | **6,400** |
| Not shipped: + drop `idx_oe_order_id` | — | 8,900 |

- **Commits.** With one transaction per message, `COMMIT` took about 71%
  of the time.
- **Large database.** On the large database the cost moves to page I/O.
  One reason is the default WAL checkpoint, which runs every 1,000 pages.
  The other is the `order_events(order_id)` index: order ids are random
  UUID hex, so every insert dirties a random leaf page.
- **No effect:** `cache_size` made no difference, and batches larger than
  1,000 messages helped only marginally.

pm-audit drained the same kind of burst at about 20,500 messages/s, well
above the 12,800/s all-topic peak, so audit needed no throughput change.

### 6.2 What changed

- **Group commit** in `pm-stats`
  ([`stats/main.py`](../src/edumatcher/stats/main.py)).
  - The receive loop wraps each wake-up's drain (up to 1,000 messages) in
    one transaction. Each message runs in its own `SAVEPOINT`, so a failing
    message rolls back only itself, as before.
  - If SQLite aborts the whole transaction, or the final `COMMIT` fails,
    the batch's records are counted in `stats.records_dropped` and logged
    once at ERROR. The in-memory rollups and the trade-id cursor are then
    re-seeded from the database, so no later row builds on data that was
    never stored.
  - Shutdown drains unbatched, as before.
- **Pragmas** `wal_autocheckpoint = 40000` and `mmap_size = 4 GiB`.
- **`RCVHWM` 100 000 → 300 000** on both stats subscribers, and
  pm-monitor's engine SUB 10 000 → 20 000. The buffer table in the
  architecture book is corrected, including the engine PUB `SNDHWM`, which
  was still shown as the default 1000.
- **New gauges** `stats.feed_lag_ms` and `audit.feed_lag_ms`.
  - Each is the largest age (wall clock, from the envelope's ULID) of any
    message the recorder took since its previous sample.
  - These measure backlog directly; `proc.loop_lag_ms` does not.
- **Tests.** Five contract tests in `tests/test_stats_group_commit.py` and
  one in `tests/test_audit_main_runtime.py`; all six failed before the
  change. Full suite: 16,668 passed, 2 skipped.

### 6.3 The soak

The soak used image `0.87.0-wp6` (HEAD `8f4134f80` plus these changes),
300 AI traders, `EM_SPEED=24`, and seven wall-clock hours (seven trading
days). It used the same profile and orchestration as the 2026-12-04 run.
It also sampled per-thread CPU every 10 s from `/proc/<pid>/task/*/stat`.
All processes were healthy at the end.

| Measure | 2026-12-04 (before) | 2026-12-05 (after) |
|---|---:|---:|
| Stats feed gaps: publisher seq / trade ids (missing) | 482,529 / 81,617 | **0 / 0** |
| `stats.records_dropped` | 0 | **0** |
| `audit.missed_messages` | 0 | **0** |
| Stats events recorded | 11,074,227 | 11,373,556 |
| ERROR log lines | 24,459 (stats gaps) | 2 (engine p99 CRIT) |
| Forensics FAIL / PASS (E5–E7 skipped) | 20 / 30 | **13 / 37** |

**Forensic checks now passing:** A1, A2, B1, B2, B7, C1, C3, C4 and C5,
every check that compares stats with clearing or needs complete order
lifecycles. A1's cross-store trade-id equality now holds exactly
(1,470,758 trades).

**Forensic checks still failing** (C2, C6, C7, C12, D1, D2, D6, D9, D11,
D12, G3) are the engine/forensic-model findings of §3 and the P1/P2
halt/reopen and forensic actions above. Their violation counts moved
between runs, since this was a different random market, but none of them
depends on stats completeness.

**B4 and B6 newly fail.** Both are midnight-boundary artefacts, not data
loss. This run crossed local midnight (Europe/Stockholm) inside the fourth
simulated trading session; the 2026-12-04 run never crossed midnight.
- **B6.** pm-monitor charges a counter delta to the date of the flush
  that writes it. As a result, 379 `engine.trades` that clearing dates
  12-04 were counted on 12-05. The run totals are equal (1,470,758 on each
  side).
- **B4.** Clearing's `gateway_daily_summary` row for 12-04 was last
  updated 0.33 s after midnight, and its `end_net_qty` took the live
  position, including the first 12-05 trade. AI199/JBHT shows −345 instead
  of −358 (a 13-share buy at 00:00:00.04); AI121/HSY shows −184 instead of
  −249 (65 shares). Buy and sell quantities per day are correct. This is
  a small clearing defect that only appears when trading spans midnight,
  which happens in accelerated simulations; it is a For-Later candidate.

The scheduler logged one `--on-close command exited 3`. That is pm-eod's
"warn" status: the 12-04 close snapshot changed after it was settled,
because several accelerated closes fall on one wall date (as G3, §3.7). It
also happened in the earlier 100-trader run.

### 6.4 Headroom at 300 traders

The worst stats lag came at each opening auction and continuous-trading
start. The backlog is estimated from engine input × the burst's
stats-records-per-engine-message ratio (≈ 2.45), minus the measured drain.

| Day | Peak arrival (records/s) | Peak drain (records/s) | Peak `stats.feed_lag_ms` | Est. peak backlog | Peak `audit.feed_lag_ms` |
|---:|---:|---:|---:|---:|---:|
| 1 | 7,160 | 8,550 | 631 | 10,000 | 703 |
| 2 | 9,080 | 7,300 | 6,785 | 47,000 | 1,619 |
| 3 | 10,310 | 7,100 | 15,852 | 93,000 | 2,438 |
| 4 | 7,210 | 5,700 | 8,645 | 49,000 | 4,235 |
| 5 | 7,810 | 6,300 | 12,569 | 62,000 | 2,265 |
| 6 | 8,470 | 5,400 | 7,475 | 48,000 | 6,804 |
| 7 | 9,020 | 5,700 | 18,811 | 94,000 | 3,592 |

- **Stats.** The worst backlog, about 94,000 messages, used 78% of the
  120,000 (RCVHWM + SNDHWM) budget the soak image had. That margin was too
  thin, which is why the shipped `RCVHWM` is 300,000: about 3.4× headroom
  for about 200 MB of memory, held only during a burst (about 0.7 kB per
  message).
- **Drain slows as the DB grows.** Peak drain fell from 8,550/s to
  5,700/s as `stats.db` grew to 3.25 GB. Accelerated runs pack seven
  trading days into seven hours, so wall-clock retention
  (`--keep-order-events-days`) never prunes; in real-time operation the
  database stays bounded by retention.
- **Single-core use.** The stats receive thread reached 95.7% of one core
  in the worst 10 s window (p99 82.8%). The engine main thread reached
  89.8% (p99 78.1%); `engine.busy_pct` showed 100% in 95 samples, but it
  is an estimate (sampled mean × count, clamped) and overstates load.
  Audit's receive thread peaked at 85.2%. No other thread exceeded 76%,
  apart from brief spikes in the AI worker processes.

### 6.5 Safe upper limit and what would raise it

The limiting resources are single Python threads, one core each, not the
host, which has 36 hardware threads and 125 GB.

| Thread | Peak use at 300 traders | Consequence when exceeded |
|---|---|---|
| pm-stats receive | 96% of a core at the open; drain 5.4–8.5k records/s | Backlog grows; data is lost once it passes the HWM |
| pm-engine main | 90% of a core at the open; about 4,200 msgs/s in | Latency: p99 handle time reached 24 ms (two CRIT events); intake is the ceiling |
| pm-audit receive | 85% of a core | Backlog; audit drains about 20k/s, so it is not the first limit |

Engine input peaked at about 4,200 msgs/s (10 s) here, against 4,455/s at
500 traders in the earlier run. The engine is therefore close to the most
it can take in during an opening, and adding traders mainly stretches the
burst. Modelling the earlier runs' arrival curves against this drain gives
these stats backlogs:
- 100 traders: none.
- 300 traders: 60–95k.
- 500 traders: about 140–200k, assuming drain stays at 5.7k/s.

**Recommendation.**
- **300 AI traders is the supported maximum.** It is validated by one
  clean seven-hour run, with about 3× stats buffer headroom after the
  `RCVHWM` change.
- **350–400 is plausible but unverified.** The engine would run saturated
  for longer at each open.
- **500 is not supported.** The engine main thread saturates at the open,
  and the stats backlog would approach even the new 300k HWM as the
  database grows.

**Steps that would raise the limit or the margin,** in order of value for
cost:
1. **A `stats_feed_lag_ms` threshold rule** (WARN, for example, at 30 s)
   so an operator is warned before loss rather than after. The gauge
   exists; the rule needs a `MonitorThresholds` band and its config,
   verifier and documentation.
2. **Replace or drop the `idx_oe_order_id` index.** Measured at 6.4k →
   8.9k/s on the 3.1 GB database. This needs a decision, because order
   lookups by `order_id` use the index.
3. **Stagger the AI traders' opening activity,** or lower the opening
   target. That flattens the burst both the engine and stats must absorb,
   without code in either.
4. **Split stats receive from persistence** (P1 item 2). This only helps
   with a bounded, loss-reporting queue between them; it removes the GIL
   contention between `recv` and SQLite.
5. **Durable replay and repair** (P1 items 3–4). This is the only step
   that makes loss *recoverable* rather than merely rare and visible.
6. **Repeat the 300-trader soak** at least twice more, and run a 350/400
   soak, before raising the documented limit.
