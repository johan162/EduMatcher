# WP-5 soak: findings and actions

Date: 2026-12-04

Status: stats-ingest part of P0/P1 implemented and verified by one clean
seven-hour 300-trader soak (2026-12-05, [§6](#6-outcome-stats-ingest-fix-and-300-trader-soak-2026-12-05));
durable replay/repair (P1 items 3–4), the halt/reopen P1 and P2 remain open.
Follow-up §7 (indexes, cache, OCO fixes X43/X44) confirmed by a final
seven-hour soak on 2026-12-06 with zero loss
([§8](#8-final-confirmation-soak-2026-12-06)). The halt/reopen P1 is fixed
and confirmed by a further soak the same day: C12, D1, D2 and D11 pass
([§9](#9-reopen-order-soak-2026-12-06)). A midnight soak on 2026-12-07 with
the close rule, X46–X48 and the slow checks: 0 loss, 50 of 53 pass; the
three failures (E6, E7, G3) are forensics-harness bugs, none in the engine,
fixed as X49–X51; E6 and E7 then pass on that data
([§10](#10-midnight-soak-with-the-slow-checks-2026-12-07)). The next soak
(wp11, 2026-12-07) is not a valid verification: host load stopped the whole
stack twice; of its nine failures, five follow from those stops and four
came before them or do not depend on them: X52–X55 (forensics model and
harness bugs) and two engine gaps a restart exposes, X56 (last trade id)
and X58 (static collar); all fixed
([§11](#11-wp11-soak-disturbed-2026-12-07)).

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

**Outcome (2026-12-06), uncommitted.**
- *Contract:* every reopen path (the breaker's timed reopen, an operator
  resume, the closing backstop) publishes `circuit_breaker.resume` first,
  then the auction's prints and the stop cascade, then any halt a cascade
  trade trips; `auction.result` still closes the uncross. `ADMIN_MANUAL`
  already did this. A dispatch stays atomic: trades it already matched are
  published after a halt one of them tripped, and the halt binds from the
  next command. The last halt or resume on the wire is now always the
  symbol's state.
- *Engine:* `_flush_circuit_breakers`, `_admin_reopen` and
  `_run_closing_backstop` send the resume before `_run_uncross`.
- *Replay:* a halt or resume published before any trade of its symbol in a
  dispatch applies to the whole dispatch, so a reopen's cascade trades are
  no D11. Later ones still apply after it. The audit re-run (E1) recognises
  a timer reopen by the chain's *first* message.
- *Tests:* `tests/test_engine_reopen_publication.py` (cascade with new
  halt, normal and no-trade reopen; each across the reopen paths, with the
  next IOC refused `CIRCUIT_BREAKER_ACTIVE` or accepted), the replay test
  `test_a_reopen_resumes_before_its_cascade_halts_it_again` (D11 1 without
  the replay change), and the X29 and D11 tests updated to the new order.
- *Measured* ([§9](#9-reopen-order-soak-2026-12-06)): a seven-hour soak
  with 3,266 halts and reopens gives C12, D1, D2 and D11 all 0 (wp8: 2,132,
  5,961, 10,289 and 1,785). All four were this one cause. The audits of the
  earlier soaks hold the old order; E1 on them now reports their timer
  reopens as hidden inputs.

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
  1,000 messages helped only marginally. (On top of the shipped pragmas it
  does help; see [§7](#7-follow-up-fewer-indexes-and-a-larger-page-cache-2026-12-05).)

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

*Status 2026-12-12:* B4 fixed in the clearing ledger (a batch across
midnight closes each day at its own last trade). B6 accepted and documented:
daily totals are exact to one beacon interval at midnight, and the forensics
check allows it (Engine-Handle-P99 workplan §11).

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

## 7. Follow-up: fewer indexes and a larger page cache (2026-12-05)

### 7.1 What changed

- **Two `order_events` indexes dropped:** `idx_oe_symbol_ts` and
  `idx_oe_type_ts`. Every reader names the gateway (history, lifecycle) or
  the order (forensics) and filters symbol and event type within those rows.
  In the 3.25 GB `stats.db` the two indexes were 172k pages (~700 MB, 21 %
  of the file). Forensics' `event_type` queries now scan the table, which
  costs at most ~0.6 s each on a 7-day file.
- **Pragmas** `cache_size = -65536` (64 MB) and `temp_store = MEMORY` on the
  writer connection.
- **Schema version 12 → 13.** Dropping indexes is a schema change, so a
  v12 `stats.db` is refused like any other version mismatch; move or delete
  it and let pm-stats create a new one.
- **Considered and not done:** `trade_log` as `WITHOUT ROWID`. The recorder's
  rehydration and pruning and the REST `/history/trades` cursor use its
  rowid, and trade ids are strictly increasing, so the hidden `trade_id`
  index only appends (10k pages, 0.3 % of the file).
- **Tests:** `tests/test_stats_write_load.py` pins the index set and the
  pragmas, and checks that every `order_events` reader query is answered from
  an index (`EXPLAIN QUERY PLAN` of the SQL it actually sends).

### 7.2 Replay benchmark

`wp7-stats-bench/bench3.py` replays the same 395,008-message 300-trader
opening (`burst300.pkl`) through the real `StatsProcess` on a copy of the
2026-12-05 run's 3.25 GB `stats.db`, on disk (not tmpfs), pinned to one
core. Two runs each, in opposite order; all recorded 329,623 records, 0
dropped, 0 gaps.

| Variant | msgs/s | CPU s | Bytes written |
|---|---:|---:|---:|
| Before (§6 shipped) | 7,600–7,700 | 38.8 | 4.07 GB |
| Drop the two indexes | 10,200 | 29.8 | 3.10 GB |
| 64 MB cache + `temp_store` | 9,800–10,000 | 28.4 | 4.02 GB |
| **Both (shipped)** | **11,600–11,800** | **24.8** | **3.07 GB** |

256 MB of cache measured the same as 64 MB.

### 7.3 The soak

Image `0.87.0-wp7` (HEAD `a08c3cb0a` plus this change), same profile and
orchestration as §6.3. The run stopped after **6 h 07 min** (six full
trading days) instead of seven: the orchestrator's `du -sb` hit a temp file
the engine renamed mid-walk, exited 1, and `set -e` stopped the container
cleanly. `run.sh` now tolerates that.

| Measure | §6 (7 h) | This run (6.1 h) |
|---|---:|---:|
| Stats feed gaps (publisher seq / trade ids) | 0 / 0 | **0 / 0** |
| `stats.records_dropped` / `audit.missed_messages` | 0 / 0 | **0 / 0** |
| Stats events recorded | 11,373,556 | 10,427,070 |
| Engine input, peak 1-min mean | 1,643/s | 2,153/s |
| Peak `stats.feed_lag_ms` | 18,811 | **1,817** |
| `stats.feed_lag_ms` p99 | 6,900 | **806** |
| pm-stats receive thread, peak / p99 of 10 s windows | 95.7 % / 82.8 % | **85.3 % / 66.3 %** |
| `stats.db` bytes per order event | 446 | **350** |
| Forensics FAIL / PASS | 13 / 37 | 11 / 39 |

Peak stats lag per trading day no longer grows with the database:

| Day | 1 | 2 | 3 | 4 | 5 | 6 |
|---|---:|---:|---:|---:|---:|---:|
| §6, ms | 1,790 | 6,785 | 15,852 | 8,645 | 12,569 | 7,475 |
| This run, ms | 563 | 867 | 819 | 962 | 1,412 | 1,104 |

pm-stats is no longer the first thread to fall behind at the open: pm-audit
now shows the largest feed lag (peak 6.1 s; it was 6.8 s in §6).

**Forensics.** B4 and B6 pass because this run did not cross local
midnight; C6 passes. **C5 newly fails once** (1 of 74,181 OCO groups):
an engine publication-order defect, not a recording loss and not a wrong
execution. In one dispatch an OCO limit leg traded first (13 lots), the
print cascaded through another stop into the OCO stop leg, which filled,
and the OCO rule then pulled the limit leg. `_publish_dispatch` published
the limit leg's `order.cancelled` in the leg's first-appearance slot,
before the stop leg's fill that caused it, so C5 sees "fill after sibling
CANCELLED". Triage and fix options:
[§7.4](#74-c5-triage-oco-cancel-published-before-the-fill-that-caused-it).
The other failures are the §3 engine/forensic-model findings.

Data: `wp7-runs/` beside `wp6-runs/` (same layout), `wp7-stats-bench/`.

### 7.4 C5 triage: OCO cancel published before the fill that caused it

**Case.** BKNG, OCO `AI237-MXAJUSZJ-B5B`: limit leg `d386dd10` (SELL 56.59,
13 of 348 filled earlier, 135 left after this dispatch) and stop leg
`53edbcb6` (SELL STOP 55.10, 348). One dispatch (chain
`01M93PFY7W0P7J4HR30DQDHDK7`, AI041's BUY 13 @ 56.59).

**What the engine did (trade-id order, correct):**

1. Trade `…175`: AI041 buys 13 from the limit leg at 56.59.
2. That print triggers AI095's trailing stop: MARKET sell, trades `…176`,
   `…177` at 55.04.
3. Trade `…177` triggers the OCO stop leg: MARKET sell 348, trades `…178`,
   `…179`, FILLED.
4. The book's `on_oco_leg_done` hook pulls the limit leg (135 left).

No trade involved a dead order.

**What it published (eseq order):**

| eseq | Message | Note |
|---:|---|---|
| …485 | `oco.cancelled.AI237` limit leg, "sibling 53edbcb6 reached FILLED" | sent from the hook, mid-sweep |
| …486–487 | `order.triggered` AI095, AI237 stop leg | trace flush |
| …489 | `order.fill.AI237` limit leg 13, PARTIAL | |
| …490 | `order.cancelled.AI237` limit leg, **no `cancel_reason`** | second report of the same cancel |
| …494 | `order.fill.AI237` stop leg 348, FILLED | the cause, published after its effect |
| …496–500 | `trade.executed` ×5 | |

Reproduced deterministically with the engine harness (SELL limit + SELL
stop OCO, a third party's sell stop that the limit-leg print triggers,
one resting bid below the OCO stop).

**Ordering mistakes in code** (`src/edumatcher/engine/main.py`):

1. **`_publish_dispatch` step 2 (≈ line 3858)** walks `events` in
   first-appearance order and publishes each order's *final* state once.
   The limit leg first appears with trade `…175`, but its final state is
   CANCELLED, set later in the sweep by the OCO hook. So its
   `order.cancelled` goes out in that early slot, before the stop leg's
   fill that caused it. This is what C5 flags: the second cancel is not
   preceded by an `OCO_CANCEL` row, so C5 treats it as the leg's own end
   and the stop leg's later fill as "fill after sibling CANCELLED".
2. **The cancel is published twice, inconsistently.** The hook
   (`_check_oco_after_event`, called via `OrderBook._oco_leg_ended`) sends
   `oco.cancelled` immediately; `_publish_dispatch` then sends an
   `order.cancelled` with an empty reason. Only a sibling that also
   *traded* in the same dispatch is in `events`, so only that rare case
   gets the second message. This explains why only 1 group in 74k is
   affected.

Mid-sweep publication by the hook is documented (the C12 paragraph in
`_publish_dispatch`'s docstring) and C5 already tolerates `oco.cancelled`
first. What it cannot tolerate is mistake 1.

**Fix options considered:**

- **A. Skip the duplicate.** The hook records the sibling ids it pulled in
  this dispatch, and step 2 publishes no `order.cancelled` for them. This
  is the smallest change and makes the stream the one C5 already accepts.
- **B. Publish in causal order.** The hook still cancels in the book
  mid-sweep (required, X15), but it queues `oco.cancelled` instead of
  sending it. Step 2 sends it right after the fill of the leg that ended,
  where `_check_oco_after_event(evt)` is reached today. Every path that
  can fire the hook must flush the queue. This also removes the C12 caveat
  for OCO; quote hooks are unchanged.

**Implemented (2026-12-05): B, which includes A** (finding X43 in the
forensics workplan).

- The book's hook still pulls the sibling at once (X15), but
  `_check_oco_after_event(defer=True)` queues its `oco.cancelled` and
  records the sibling in `_oco_pulled`.
- `_publish_dispatch` sends no `order.cancelled` for a pulled sibling, and
  sends the queued `oco.cancelled` after the whole per-order loop, i.e.
  after every fill of the dispatch, and before the trades. The end of the
  loop rather than the ending leg's slot, because fills are aggregated per
  order: a slot could still precede a sibling fill.
- Safety net: anything still queued is flushed after each command and
  after maintenance, as the stop trace is.
- Cancels and expiries outside a dispatch (`_after_engine_cancel`) publish
  at once, after the leg's own end message, as before.

**Tests:** `tests/test_engine_oco_publication.py`:
- `oco_stream_violations` reads the stream as a consumer does: one end per
  leg, nothing after it, the OCO-rule end after its cause, the book agreeing
  with the stream, fills matching trades.
- Named scenarios, including this case and its buy-side mirror.
- 300 seeded random cascades around a same-side pair, plus a guard that
  they keep reaching the OCO-pull-inside-a-cascade path.
- Against the engine before the fix, 195 of the module's 310 tests failed;
  every earlier OCO test asserted outcomes, none the stream order.

**Finding X44 (fixed 2026-12-06).** The random test, given opposite-side
pairs, found the two legs of one OCO trading *with each other* in continuous
matching: both legs filled, or one kept resting after the other filled. The
sim never sends such pairs; a REST or ALF client can.

- **Rule (decided):** the leg in flight -- a triggered stop or stop-limit, or
  leg 2 entering across leg 1 -- pulls its resting sibling and sweeps on.
  The sibling ends by the OCO rule: one `oco.cancelled`, reason "OCO sibling
  … crossed it", sent after the dispatch's fills as above. This happens
  before SMP and whatever the gateway's SMP policy: it is not a self-match
  cancel.
- **Differs from the uncross, deliberately.** There, both legs are resting
  and neither is executing, and `auction._resolve_self_match` cancels both
  (one leg, then its sibling by the OCO rule). In continuous matching the
  leg in flight is the one executing; cancelling it too would, for example,
  throw away a triggered stop-loss because its own take-profit stood in the
  way.
- **Code:** `OrderBook._sweep` step 3a and `_pull_oco_sibling` (with a
  fallback cancel when no engine is attached), the new book callback
  `on_oco_sibling_crossed` wired to `Engine._on_oco_sibling_crossed`, and
  the FOK pre-check `fillable_quantity(oco_group_id=...)`, which no longer
  counts the FOK leg's own sibling.
- **Tests:** five scenarios (triggered stop-limit; stop leg sweeping past
  its sibling to other liquidity; leg 2 entering across leg 1; FOK leg,
  filling and killed; bare `OrderBook`) and 300 seeded random crossing
  pairs, all through the stream checker, which now also fails on any
  leg-to-leg trade. Without the fix 161 of the module's 616 tests fail.
- **Docs:** ALF reference (OCO semantics), participant guide (order types'
  OCO table; combo and OCO chapter), architecture book (order-book deep
  dive: hooks, sweep, FOK pre-check).

## 8. Final confirmation soak (2026-12-06)

### 8.1 Run

Image `0.87.0-wp8`: HEAD `a08c3cb0a` plus everything uncommitted in §7 (the
stats indexes and cache, schema 13, X43 and X44). Fresh data directory and
logs, 300 AI traders, `EM_SPEED=24`, seven hours (00:11–07:12 local, seven
trading days, no local-midnight crossing), then forensics. `stats.db` was
created as schema 13 with only `idx_oe_order_id` and `idx_oe_gateway_ts`.
All 19 processes were healthy at start and end; no process restarted.

### 8.2 Load and losses

| Measure | §6 (7 h) | §7 (6.1 h) | This run (7 h) |
|---|---:|---:|---:|
| Stats feed gaps (publisher seq / trade ids) | 0 / 0 | 0 / 0 | **0 / 0** |
| `stats.records_dropped` / `audit.missed_messages` / `gwy.events_lost` | 0 / 0 / 0 | 0 / 0 / 0 | **0 / 0 / 0** |
| Stats events recorded | 11,373,556 | 10,427,070 | 11,409,407 |
| Engine input, peak 1-min mean | 1,643/s | 2,153/s | 1,803/s |
| Peak `stats.feed_lag_ms` | 18,811 | 1,817 | **2,251** |
| `stats.feed_lag_ms` p99 | 6,900 | 806 | **885** |
| pm-stats receive thread, peak / p99 of 10 s windows | 95.7 % / 82.8 % | 85.3 % / 66.3 % | **83.0 % / 63.8 %** |
| `stats.db` bytes per order event | 446 | 350 | **350** |
| Forensics FAIL / PASS | 13 / 37 | 11 / 39 | **9 / 41** (8 / 42 with X45) |

Peak feed lag per trading day (ms):

| Day | 1 | 2 | 3 | 4 | 5 | 6 | 7 |
|---|---:|---:|---:|---:|---:|---:|---:|
| §6 stats | 1,790 | 6,785 | 15,852 | 8,645 | 12,569 | 7,475 | 18,811 |
| This run, stats | 457 | 1,277 | 1,378 | 1,010 | 850 | 1,527 | 2,251 |
| This run, audit | 594 | 1,029 | 2,315 | 7,290 | 4,093 | 3,069 | 5,935 |

The §7 result holds over the full seven days: stats lag stays near one to
two seconds and does not grow with the database. pm-audit remains the
laggiest consumer at the open (peak 7.3 s, no loss).

One monitor alarm: `engine_handle_p99_us` CRIT 21.9 ms at 23:31 UTC (day 1),
and 13.8 ms at 04:12 UTC. Both were in quiet 10 s windows (engine busy
0.3 % and 12 %, a few hundred messages), so the p99 is one slow message;
the first window had GC time 2.4 % against a usual 0.1 %. Neither repeated or
coincided with lag or loss. Watch item, not a regression: §7's engine p99
peak was 4.2 ms.

### 8.3 Forensics

| Check | §6 | §7 | This run | Note |
|---|---:|---:|---:|---|
| C5 (OCO) | PASS | 1 | **PASS** | 79,948 groups; X43 confirmed |
| C2 (nothing after the end) | 2 | 2 | **PASS** | |
| C7 (stop triggers) | 448 | 3 | 457 | one episode, forensic replay bug X45 (§8.4) |
| C12 | 2,170 | 1,522 | 2,132 | `CIRCUIT_BREAKER_ACTIVE` refusals, §3 |
| D1 / D2 | 5,458 / 8,888 | 4,746 / 7,676 | 5,961 / 10,289 | known crossed-book finding; no OCO leg among the 50 D2 samples |
| D11 / D12 | 1,737 / 7 | 1,463 / 9 | 1,785 / 5 | halt/reopen, §3.3–3.4 |
| D6 / D9 / G3 | 12 / 40 / 4 | 7 / 31 / 2 | 4 / 26 / 2 | §3.5–3.7; D9 13 with X45 |

No OCO, crossing or self-trade check fails: C5, C8, D7 (no continuous
self-trade under SMP) and E1/E2/E4 (the engine re-run reproduces the run)
all pass. The X44 rule did not occur in this run (the AI traders send only
same-side OCO pairs), as expected.

### 8.4 C7 triage: the replay's uncross cascade (X45)

**Case.** T, 02:22:19 UTC. A circuit-breaker reopen printed at 60.92 and
released two buy trailing stops. The first swept the book to 63.15, which
released two buy stops (one an OCO leg). The engine ran them first in, first
out: second trailing stop, then the two plain stops. All four filled and the
OCO sibling was cancelled after the fills (X43 order). T halted again 40 ms
later.

**Cause.** A forensics model bug, not an engine defect. Since 44261c2f
(2026-10-27) `Engine._run_uncross` calls `book.run_stops`, the same FIFO
cascade a continuous trade runs. The replay's `_uncross` still gave each
stop the print released its own depth-first cascade. So it ran the plain
stops before the second trailing stop, found no trade for them, and kept one
re-armed although the engine had filled it. That stop was flagged again on
every later trigger check in T, which is how one episode became 457
violations. §6's 448 had the same signature (LH, SBUX): with the fix, that
run's data gives C7 448 → 1 and D9 40 → 27.

**Second cause (X45b).** That remaining 1, and §7's 3, are a different
model gap. Each is an OCO stop leg that the OCO rule pulled in the dispatch
where its sibling filled. In two cases the sibling filled on entry; in the
other, the sibling filled inside a cascade. The engine pulls the leg the
moment its sibling fills, mid-sweep (X15). The replay removed dead orders
only at the end of the dispatch, so the cascade (or the leg's own entry)
still triggered it, and C7 found one stop more than the engine's
`order.triggered`. The replay now notes each pair a leg of which filled;
a leg of that pair which the dispatch ends as `OCO_SIBLING` then neither
arms, rests nor triggers. Tests:
`test_an_oco_leg_filled_on_entry_never_arms_its_sibling` and
`test_a_cascade_does_not_trigger_a_pulled_oco_stop_leg` (C7 1 each without
the fix).

**Result on all three soaks** (C7, D2 and D9 re-run with both fixes):

| Soak | C7 before → after | D9 before → after | D2 |
|---|---:|---:|---:|
| §6 (2026-12-04) | 448 → **0** | 40 → 27 | 8,888 (unchanged) |
| §7 (2026-12-05) | 3 → **0** | 31 → 26 | 7,676 (unchanged) |
| This run | 457 → **0** | 26 → 13 | 10,289 (unchanged) |

C7 now passes on every soak.

**Fix.** `matching.py` `_uncross` now runs the released stops as one FIFO
queue, the stops their trades release queuing behind them, as the continuous
path does. Regression test `test_an_uncross_runs_its_stops_as_one_fifo_cascade`
(an uncross releasing P1 and P2, P1's trade releasing P3) gives C7 1 + D9 1
without the fix. Re-running C7 and D9 on this run's data gives **C7 457 → 0**
and **D9 26 → 13**.

### 8.5 Verdict

The final soak confirms §7 and the OCO fixes on seven full trading days:
zero recording loss anywhere, stats lag bounded at about two seconds, C5 and
C2 clean. Every remaining FAIL is one of the §3 findings (halt/reopen
publication, crossed-book D1/D2, D6/D9/G3 model cases). At the same
dispatch count as §6, D2 is 16 % and D1 9 % higher; their samples show no
OCO leg, so this is read as run-to-run variance of the known finding, not an
effect of X44. Next levers: pm-audit lag at the open, and
`idx_oe_order_id` (§6.5).

Data: `wp8-runs/` beside `wp6-runs/` and `wp7-runs/` (container log, all
DBs, audit log, `log.db`, forensics report, `300-analysis.txt`), plus
`300-c7-triage/` (C7/D2/D9 with the image's code, all samples) and
`300-c7-fixed/` (with the X45 fix).

## 9. Reopen-order soak (2026-12-06)

### 9.1 Run

Image `0.87.0-wp9`: the wp8 tree plus the X45/X45b replay fixes (§8.4) and
the halt/reopen fix (§4, P1 outcome): every reopen publishes its resume
before its uncross. Fresh data directory and logs, 300 AI traders,
`EM_SPEED=24`, seven hours (12:43–19:43 local, seven trading days, no
midnight crossing), then forensics. All 19 processes were healthy at start
and end; none restarted. The run had 3,266 breaker halts, 3,266 reopens and
4 ACE extensions.

### 9.2 Load and losses

| Measure | §8 (wp8) | This run (wp9) |
|---|---:|---:|
| Stats feed gaps (publisher seq / trade ids) | 0 / 0 | **0 / 0** |
| `stats.records_dropped` / `audit.missed_messages` / `gwy.events_lost` | 0 / 0 / 0 | **0 / 0 / 0** |
| Stats events recorded | 11,409,407 | 11,385,871 |
| Engine input, peak 1-min mean / p99 | 1,803/s / 1,455/s | 2,360/s / 2,047/s |
| Peak `stats.feed_lag_ms` / p99 | 2,251 / 885 | **2,372 / 836** |
| Peak `audit.feed_lag_ms` | 7,290 | 4,041 |
| pm-stats receive thread, peak / p99 of 10 s windows | 83.0 % / 63.8 % | 86.7 % / 62.9 % |
| Engine `handle_us_p99`, max | 21.9 ms (CRIT alarm) | 5.0 ms (no alarm) |
| `stats.db` bytes per order event | 350 | 350 |
| Forensics FAIL / PASS | 9 / 41 | **4 / 46** |

Peak feed lag per trading day (ms; the run split into seven equal parts):

| Day | 1 | 2 | 3 | 4 | 5 | 6 | 7 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Stats | 535 | 1,124 | 842 | 1,909 | 1,406 | 964 | 2,372 |
| Audit | 412 | 2,845 | 3,863 | 4,041 | 1,837 | 3,080 | 1,881 |

Load was higher than in wp8 (peak engine input +31 %) with the same stats
lag and no loss. The engine p99 spike of §8.2 did not recur. The log has
no ERROR. The market-maker bot's 52 "quote REJECTED: … is halted" warnings
of wp8 are gone: it had quoted into symbols whose stale resume told it they
were trading. The only new warnings are 71 `GATEWAY_SHUTDOWN` lines from the
AI swarm, all within 23 ms of the container stop at 19:43:22.

### 9.3 Forensics

| Check | §8 (wp8) | This run | Note |
|---|---:|---:|---|
| C12 | 2,132 | **PASS** | halt/reopen order, §3.3 |
| D1 / D2 | 5,961 / 10,289 | **PASS / PASS** | halt/reopen order |
| D11 | 1,785 | **PASS** | halt/reopen order, §3.4 |
| C7 | 457 (0 with X45) | **PASS** | X45/X45b |
| C5 / C2 / E1 | PASS | **PASS** | E1 recognises the new timer chain |
| D9 | 26 (13 with X45) | 13 | §3.6 |
| D6 | 4 | 6 | §3.5 |
| G3 | 2 | 2 | §3.7 |
| D12 | 5 | 15 (0 with X46) | see below |

The four checks the halt/reopen order drove went from 20,167 violations to
none, with a comparable number of halts (3,233 in wp8). They had no other
cause in this run.

**D12 (15): a check bug, now fixed (X46).** Eleven were "halted, but no
print breached a level", three "a print breached a level, but no halt
followed" and one "the halt's numbers are not the breach's". All have one
cause. At the close, the scheduled uncross's stop cascade can trip a
breaker, and the closing backstop then lifts that halt in the same chain.
For ILMN at 16:01:21 the chain was: closing print at 283.41, a cascade trade
at 283.41 (5.7 % from the 268.19 reference), `circuit_breaker.halt`,
`auction.result`, then the backstop's resume. D12 applied every resume in a
chain before the chain's trades, which modelled the old reopen order. Here
it applied the resume first and the breach after, and so held ILMN halted
overnight. It then skipped ILMN's prints and reported the engine's next real
halt (16:44:56, an OCO's entry trade) as having no breach. The skipped prints
also made its reference window drift, which gave the other two kinds (NRG,
ITW, MCO, the same pattern). D12 now reads a chain in publication order,
which is state order since the reopen fix. Re-run on this data with the fix:
**D12 15 → 0**. A real-engine test drives a closing-cascade halt, the
backstop and a next-day halt; it gives the soak's signature (1 D12) without
the fix. The earlier soaks' 5–9 D12 were very likely the same; their audits
hold the old reopen order, which the in-order D12 no longer reads.
§10 confirms it: the wp10 soak, with the close rule, has D12 0.

**Decision: the close never trips a breaker (2026-12-06).** Such a halt
cancelled the symbol's market-maker quotes and was lifted by the backstop
within a fraction of a second, or, tripped by the backstop's own uncross,
outlived the close. The engine now fires no level for a trade printed while
the session closes (the closing print's stop cascade, the backstop's
uncross); those trades still join the reference window, as auction prints
do. D12 applies the same rule to a close-transition chain. Re-run on this
data, recorded before the rule, D12 names the 23 halts the engine tripped
at the close, in 6 of the 7 closes; a new soak should give D12 0.

**D6 (6) and D9 (13): check bugs, now fixed (X47).** All 13 D9 were MM01
quote bids that traded in a dispatch whose trade tripped a breaker; the
halt cancelled the rest of the quote. The engine cancels quotes for a halt
when it publishes the tripping trade, after the dispatch matched, but the
replay took the cancel as applying from the dispatch's start, so the bid
never rested (the §3.6 mechanism). Four D6 were clamped closing backstops
compared with the ordinary equilibrium (§3.5): at the corridor edge the
book executes less, often nothing, and stays crossed beyond it. The other
two were LLY's day-5 close: KR's closing uncross cancelled an all-or-none
combo leg by SMP, the combo failed, and its LLY leg was cancelled before
LLY's uncross; the replay still held it. With the fixes, D6 6 → 0 and D9
13 → 0 on this data; C7, D2 and D11 stay 0. Engine follow-up: those
combo-failure cancels carried no `cancel_reason`; they now carry the new
member `COMBO_FAILED` (BALF code 9).

### 9.4 Verdict

The halt/reopen fix is confirmed: on seven trading days with 3,266 reopens,
no subscriber-visible state disagrees with the engine, and C12, D1, D2 and
D11 pass. With zero recording loss at higher load, 46 of 50 checks pass;
with the D12 fix (X46), 47, with X47 (D6, D9), 49, and with X48 (G3
compares the archive with the date's last close, §3.7), all 50. None of
the findings pointed at the engine.

Data: `wp9-runs/` (container log, all DBs, audit log, `log.db`, forensics
report, `300-analysis.txt`, the tested-tree diff), plus `300-d12-triage/`
(D12 with all 15 samples) and `300-d12-fixed/` (D12 with the X46 fix).

## 10. Midnight soak with the slow checks (2026-12-07)

### 10.1 Run

Image `0.87.0-wp10`: the wp9 tree plus the close rule (§9.3), X46 (D12),
X47 (D6, D9, `COMBO_FAILED`) and X48 (G3). Fresh data directory and logs,
300 AI traders, `EM_SPEED=24`, seven hours (00:05–07:05 local, seven
trading days, one calendar date), then forensics **with `--slow`**, so E5–E7
ran for the first time on a soak. All 19 processes were healthy at start and
end; none restarted. The run had 3,091 breaker halts and 3,091 reopens.

### 10.2 Load and losses

| Measure | §9 (wp9) | This run (wp10) |
|---|---:|---:|
| Stats feed gaps (publisher seq / trade ids) | 0 / 0 | **0 / 0** |
| `stats.records_dropped` / `audit.missed_messages` / `gwy.events_lost` | 0 / 0 / 0 | **0 / 0 / 0** |
| Stats events recorded | 11,385,871 | 11,582,540 |
| Engine input, peak 1-min mean / p99 | 2,360/s / 2,047/s | 2,051/s / 1,584/s |
| Peak `stats.feed_lag_ms` / p99 | 2,372 / 836 | **1,973 / 870** |
| Peak `audit.feed_lag_ms` / p99 | 4,041 / 912 | 6,070 / 1,119 |
| pm-stats receive thread, peak / p99 of 10 s windows | 86.7 % / 62.9 % | 87.8 % / 61.4 % |
| Engine `handle_us_p99`, max | 5.0 ms | 3.1 ms |
| `stats.db` bytes per order event | 350 | 349 |
| Forensics FAIL / PASS | 4 / 46 (of 50) | **3 / 50 (of 53)** |

Peak feed lag per trading day (ms; the run split into seven equal parts):

| Day | 1 | 2 | 3 | 4 | 5 | 6 | 7 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Stats | 343 | 502 | 1,973 | 1,466 | 1,285 | 1,598 | 1,803 |
| Audit | 736 | 2,523 | 1,847 | 6,070 | 2,545 | 2,732 | 4,098 |

Same load as wp9 (+1.7 % events) with zero loss. The audit's single 6.1 s
peak (day 4) is the highest since §8 (7.3 s); its p99 rose from 0.9 to
1.1 s, and nothing was missed. The log has no ERROR. The market-maker bot's
25 warnings are the same mix as in wp9 (spread 21 > 20 ticks, a quote just
after a halt); 122 `GATEWAY_SHUTDOWN` lines all come from the container stop.

### 10.3 Forensics

| Check | §9 (wp9) | This run | Note |
|---|---:|---:|---|
| D12 | 15 (0 with X46) | **PASS** | X46 + the close rule: no halt at a close |
| D6 / D9 | 6 / 13 | **PASS / PASS** | X47 |
| C12, D1, D2, D11, C7, E1 | PASS | **PASS** | |
| E5 | — | **PASS** | first run: no state shared between symbols |
| E6 | — | 524 (0 with X49) | harness bug X49, below |
| E7 | — | 214 (0 with X50) | harness bug X50, below |
| G3 | 2 (0 with X48) | 1 | harness bug X51, below |

All three failures are in the forensics harness, not the engine. The
differential pass was re-run with 50 samples kept, on a read-only mount of
the data (`300-e567/`); it gives the same counts (E7 215, see below).

**E6 (524): the restart's business date is the UTC date (X49).** All
violations are "restored breaker window differ" at restarts 1 and 2 (about
262 symbols each), the two restarts that fall between 00:00 and 01:00
Stockholm time; restarts 3–38 are clean. `_Recovery.step` passes
`datetime.fromisoformat(ts).date()`, the **UTC** date of the audit line, to
`fresh_engine` as `today`. The engine restores a breaker window only when its
save time, taken in the session timezone (Europe/Stockholm), falls on
`_business_date()`. At 23:07 UTC on 2026-12-06 that is 2026-12-06 against a
save stamped 2026-12-07 00:07, so the restarted engine discards the window
and seeds the breaker afresh from the last price. wp9 (12:43–19:43) never
straddled midnight UTC. Fix: give `fresh_engine` the date of the live clock
in the session timezone.

**E7 (214): the re-run engines share their collar objects (X50).**
`Engine._load_config` writes the collar reference into the config's own
`CollarConfig` and uses that object as the engine's collar. The differential
pass starts every engine from the same `EngineConfig`: the reference, each
E5 lane, the rename lane and every E6 restart. Each start re-centres the
reference engine's static collar on that engine's restored last price
(verified: the reference engine's and a restarted engine's ABNB collar are
the same object). The live engine keeps its start-of-day reference all
session. The first price-shift difference shows it: an ABNB amend at 215.52
(command 3,461,030, after the restart at 3.4 M). Live rejected it as a
static-collar breach (±20 % of 179.28); the shifted lane, which has its own
copy of the collar, also rejected it; only the *reference* accepted it. Four
combos differ the same way. The other ~210 are `auction_id` off by one:
the id counts uncrosses engine-wide, so one extra uncross in the reference
renumbers every later auction. E7 must ignore it, as E5 does. One rename
difference (an OCO reason quoting a sibling's 8-character id prefix that is
not mapped back) varies between runs (214 / 215). Fix: give each engine in
the pass a deep copy of the config, ignore `auction_id` in E7, and map the
quoted prefix of an engine-made id.

**G3 (1): the re-run engines overwrite the soak's EOD archive (X51).** The
harness redirects the engine's three persistence files to a scratch
directory (`_state_files`, `fresh_engine`) but not `DATA_DIR`. Each re-run
engine that replays a close runs `_archive_eod` and rewrites
`DATA_DIR/eod/<business date>/` in the data directory under test: the
container's `/data`, the soak's own directory. Its business date is the
wall-clock date of the forensics run (X49). This run's only archive,
`eod/2026-12-07/`, was rewritten at 07:47:57, 42 minutes after the soak
stopped. The date matched because the soak and its forensics ran on the
same date, so G3 compared the live close with whichever re-run lane wrote
last; the samples show renamed ids. The live archive of 2026-12-07 is lost,
so this run cannot judge G3. wp9's forensics rewrote its archive the same
way, but only with E1/E2's faithful reference, so the X48 re-check still
stands. Fix: point `DATA_DIR` (or `_archive_eod`'s target) into the scratch
directory in `fresh_engine`. Forensics must not write into the data under
test; a test should mount it read-only.

### 10.4 Verdict

The engine is confirmed again: seven trading days, 3,091 reopens, zero
recording loss, no halt at any close, and every matching, state and
persistence check passes. E5 passes on its first run. E6, E7 and G3 fail on
three harness bugs, X49–X51, none in the engine. All three are fixed
(2026-12-07). Re-run on this data with the fixes: **E6 524 → 0, E7 214 →
0**, and the pass wrote nothing into the data directory. The unexplained
rename difference did not recur. G3 cannot be re-judged here, since the
live archive is gone. With the fixes, 52 of 53 pass on this data, and a
next soak should give all 53.

Data: `wp10-runs/` (container log, all DBs, audit log, `log.db`, forensics
report, `300-analysis.txt`, the tested-tree diff), plus `300-e567/` (E6/E7
re-run read-only with 50 samples each) and `300-x49-x51/` (E6/E7 with the
fixes).

## 11. wp11 soak, disturbed (2026-12-07)

### 11.1 Run

Image `0.87.1-wp11`, built from the clean tree at `ced923b20` (X49–X51).
Fresh data directory, 300 AI traders, `EM_SPEED=24`, seven hours, then
forensics with `--slow` on a read-write mount (on purpose, to prove X51).
A first start at 09:59 was cut by a power outage at about 12:13; it is kept
as `wp11-runs-aborted-power/` and not used. The restart ran 13:47–20:47.

Host load (another job, about an hour, host CPU at 99–100 % from 19:31)
disturbed the run. At 19:34 and again at 19:50 every process except
pm-ai-swarm logged `stop requested` within the same millisecond and closed
in order: a stop by signal from outside the stack, not a crash; the host
shows no OOM kill. `EM_RESTART_DEAD` restarted them each time. Until 19:34
the run is clean and comparable with wp10.

**This run does not verify X49–X51.** It needs a repeat on a quiet host.

### 11.2 Forensics

44 of 53 pass; 0 trade loss (A1–A5, B1–B5, B8 pass) and every matching,
breaker and persistence check passes (D1–D8, D10–D12). G3 passes: the
archive was not rewritten (X51 holds). Each failure, by cause:

| Check | Count | Cause | Status |
|---|---:|---|---|
| C1 | 6,391 | orders acked in the minute pm-stats was down after the 19:34 stop | from the stops |
| B7 | 15 | every process dropped about 18 health beacons during the stops | from the stops |
| B6 / C6 | 6 / 7 | monitor counters off by 1–3 across the restart | from the stops |
| C12 | 261 | `AUTH_REQUIRED` refusals at 19:52 while the gateways logged on again | from the stops |
| E7 | 286 of 288 | "Gateway not connected" reasons around 19:52 | from the stops |
| D9 | 3 | the replay's uncross cascade order (X52) and OCO legs (X53) | **fixed: 3 → 0** |
| E7 | 2 of 288 | INCY: lanes stamped their prints with the wrong time (X54) | **fixed: 2 → 0** |
| E2 | 1 | HAL: a quoted id prefix two re-run ids shared (X55) | **fixed** (random; not reproducible) |
| E6 | 2 of 4 | O, WELL: restart forgets the last trade's id (X56) | **fixed (engine)** |
| E6 | 2 of 4 | ABNB: a restart re-centres the static collar (X58) | **fixed (engine)** |

### 11.3 The failures before the stops

**D9 (3): the replay ran the reopen's stops in the wrong order (X52) and
dropped an OCO leg that still rested (X53).** In the COP reopen at 16:59
UTC the uncross released two stop-limits; the first traded and released a
trailing stop. The engine's `run_stops` is first-in first-out, so the
second stop-limit traded nothing and rested before the trailing stop hit
it. The replay's uncross cascade picked the next trade's aggressor instead
and ran the trailing stop first, against a book without the stop-limit (one
D9, and the COP snapshot one more). In NET at 15:52 an OCO limit leg traded
on entry and rested; its print triggered a stop that hit it; only then did
the engine take the stop leg, which found no bid and was cancelled, ending
the limit leg. The replay never rests an order the dispatch ends, but this
leg lived until its sibling ended. Both are forensic-model bugs. Re-run of
the matching checks on this data with the fixes: D9 3 → 0, C7, D2, D4–D6 0.

**E7 (2): the lanes' prints lost their live stamps (X54).** The re-run
gives each print of an input the live engine's stamp from a queue, and the
reference re-run used the queue up: every E5/E6/E7 engine fed the same
input after it stamped its prints with the input's first time. A print on
the breaker window's edge then moved INCY's reference by a tick (107.99
against 107.98), in both transforms. A harness bug; the E6 restarts were
ruled out (the difference stays with E6 off). With the fix, INCY's E7 is
gone on the first 261,000 commands.

**E2 (1): one id prefix stood for two orders (X55).** An OCO reason quotes
its sibling's 8-character id prefix; the re-run maps re-run prefixes to
live ones, one each. Its ids are random, and an instrumented re-run of the
first two hours saw nine prefixes bound twice in 240,784 bindings, the
second replacing the first. The HAL reason then read as another order. A
harness bug, and most likely the random OCO-prefix difference noted in
§10.3; the run's ids are gone, so this one case cannot be replayed. The map
now keeps every pairing.

**E6 (2): a restarted engine forgot its books' last trade id (X56).** `book_stats.json` keeps each book's last trade price but not its
id. A stop that arrives already breached by that price triggers on entry,
and the restored engine publishes its `order.triggered` without
`trigger_trade_id`, where the uninterrupted engine names the trade (O,
WELL, restart 22). It did not happen at the live restarts of this run, but
the code path is there. Fixed in the engine: `book_stats.json` now keeps
`last_trade_id` next to `prev_close`, and the restore sets it with the
price.

**E6 (2): a restart re-centred the static collar (X58).** At E6
restarts 35 and 36 the restored engine accepted and rested an ABNB buy at
216.93 that the uninterrupted reference refused as a static collar breach.
A static collar's reference is set only when the engine starts, from its
last buy price, and never moves after: the reference re-run, which runs
through all seven trading days in one process, still had 179.28 (band up
to 215.13); the restored engine, like the live engine after its 18:34
restart, re-centred on 216.63. Whether an order is accepted depends on
whether the engine restarted. Confirmed with a diagnostic re-run of the
reference. Fixed in the engine (decided: both): at each close the reference
moves to the day's last trade price, the next day's reference, and the new
band is published; `book_stats.json` keeps the day's reference, so a restart
on the same business day keeps the band where the day began.

Chasing it first suggested a breaker halt the restart ended; that was not
the cause here, but it is a real gap in E6 and is fixed as X57 (a restart
ends breaker halts by design, so E6 now leaves those books out).

### 11.4 Status

X52–X58 are fixed with tests (uncommitted); X56 and X58 change the engine.
Black, flake8, mypy and pyright are clean. E6 on the whole wp11 run: 4 → 2 with
X52–X57 (both X58), and 0 with X58 (all 4.28 M commands, 42 restarts).
The full suite passes (17,337 tests, 92.45 % coverage). A next soak on a quiet host should verify X49–X56 together.

Data: `wp11-runs/` (container log, all DBs, audit log, `log.db`, forensics
report).


## 12. wp12 and wp13 soaks: the first clean run (2026-12-08)

### 12.1 Runs

Both use the wp11 tree with X52–X58, the same harness (300 AI traders,
`EM_SPEED=24`, seven hours, forensics with `--slow`), a fresh data directory
and a quiet host. wp12 (image `0.87.2-wp12`, 07:14–14:14) found X59; wp13
(image `0.87.2-wp13`, the same tree plus X59, 15:53–22:53, forensics until
23:42) is the confirmation. Neither run had a stop from outside the stack;
every process ran from start to the final stop.

### 12.2 Load and losses

| Measure | wp12 | wp13 |
|---|---:|---:|
| Stats feed gaps / loss counters (B7) | 0 / 0 | **0 / 0** |
| Stats events recorded | 11,641,702 | 11,486,646 |
| Engine input, peak 1-min mean / p99 | 2,006/s / 1,694/s | 2,182/s / 2,013/s |
| Peak `stats.feed_lag_ms` / p99 | 1,322 / 725 | 1,470 / 713 |
| Peak `audit.feed_lag_ms` / p99 | 5,582 / 971 | 5,296 / 963 |
| Engine `handle_us_p99`, max of samples | 3.2 ms | 2.6 ms |
| Breaker halts / reopens | 3,120 / 3,120 | 3,168 / 3,168 |
| Forensics FAIL / PASS (of 53) | 1 / 52 (E7, X59) | **0 / 53** |

Two things in wp13 that wp12 did not have, neither a recording loss:

- **One engine latency alarm.** pm-monitor raised `engine_handle_p99_us
  CRIT 20,986 > 20,000` six seconds after day 6's `CLOSED -> PRE_OPEN`
  (19:53:56 UTC); it cleared 31 s later (481 µs). No other day start did
  this, and no stored sample is above 2.6 ms. A one-off at a day start.
- **513 `RATE_LIMITED` refusals by pm-alf-gwy, all in the minute of day 2's
  open** (15:55 UTC), all to worker w3 (AI280–AI300, value investors). At
  the start of CONTINUOUS these agents sent their baskets (stop-limit
  protection on many symbols, plus cancels) faster than ALF's 100 commands
  per second per session. The gateway enforced its limit as designed. The
  refusals tripped nine agents' reject breakers (`RATE_LIMITED` is not a
  benign code), and 64 refused cancels were left waiting: the agent handles
  a refused cancel only for `ORDER_NOT_FOUND`, so these stayed pending and
  were "forgotten" after `CANCEL_TIMEOUT` (15 s). The orders stayed live in
  the engine and later filled (checked: AI280-MXETKI39-337/338/339). The
  agent's position stays right (`on_fill` applies untracked fills), but it
  no longer sees those orders in its live-order and position limits. A sim
  agent issue, not an exchange one; see §12.4.

### 12.3 Forensics

wp12: 52 of 53; E7 300 was a harness bug from X58 (X59: the close wrote the
shifted engine's last trade into the collar kept in original prices). wp13:
**53 of 53 pass**, the first fully clean soak. E2 re-ran 3,821,382 commands
with no divergence; E6 compared 38 restarts (3,041 books left out because
the restart ended their halt, X57, and 8,605 re-seeded books); E7 passes
both transforms on every command, which confirms X59.

### 12.4 Verdict and follow-up

X49–X59 are verified together on one clean seven-day soak: zero recording
loss, every matching, state, persistence and replay check passes, and the
data directory was not written by forensics.

Follow-up (not blocking):

- **Sim agent: `RATE_LIMITED` handling.** Treat a cancel refused with
  `RATE_LIMITED` like a lost one at once (back to LIVE, the next sweep
  decides again) rather than forgetting the order after 15 s, and pace a
  basket under the session's command limit. Whether `RATE_LIMITED` should
  count toward the reject breaker is a design choice.
- **Breaker timers at ×24:** the Sim Time Scale workplan (WP-TS01–03); the
  halt counts above are its baseline.

Data: `wp12-runs/` and `wp13-runs/` (container log, all DBs, audit log,
`log.db`, forensics report, tested-tree diff).
