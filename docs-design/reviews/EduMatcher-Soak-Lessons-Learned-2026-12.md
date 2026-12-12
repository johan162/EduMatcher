# Soak campaign 2026-11/12: lessons learned from a system-design perspective

Date: 2026-12-11

Scope: the long-soak campaign from the WP-5 trader-count reruns
(2026-12-04) to the wp17 soak (2026-12-11), plus the latency
investigations just before it that the same soaks returned to. Sixteen
soaks of about seven hours at 100–500 AI traders and `EM_SPEED=24`, each followed by
`pm-sim-forensics`.

Sources (all in the repository):

- [WP-5 soak findings and actions](../EduMatcher-WP5-Soak-Findings-and-Actions.md), §1–§12
- [Engine handle-p99 workplan](../EduMatcher-Engine-Handle-P99-Workplan.md), §1–§9
- [Sim time-scale workplan](../EduMatcher-Sim-Time-Scale-Workplan.md), §1–§9
- [Sim forensics workplan](../EduMatcher-Sim-Forensics-Workplan.md), findings ledger X43–X61
- [Engine latency review 2026-11](EduMatcher-Engine-Latency-Review-2026-11.md)
- [Sim trader count](../EduMatcher-Sim-Trader-Count.md), §6–§7
- Commits from `f7cb8e606` (PUB HWM, 2026-12-03) to `3d39b1bca` (HPL05/06, 2026-12-11)

This report is a retrospective, not a review with work packages. It asks
what the bugs and bottlenecks say about the design, which of them a more
detailed design would have caught, and what to do differently. The
recommendations in §8 are proposals; none is started.

---

## 1. Summary

The soaks did what they were meant to do: they found defects that no
unit, integration or end-to-end test had found, and they confirmed each
fix under realistic load. The campaign ends with 53 of 53 forensic checks
passing on several consecutive soaks, zero recording loss at 300 traders,
and the reopen-auction no-cross rate back from 53 % to under 1 %.

The defects themselves are less interesting than their shape. Almost none
were coding slips in the sense of a wrong comparison or an off-by-one.
Nearly all were one of these:

1. **A contract that was never written down.** The engine was right
   internally, but the order in which it *told* subscribers what happened
   was not specified, and in places it was wrong (halt/reopen order, OCO
   cancel before its cause).
2. **Time without an owner.** Wall clock, simulated clock, engine clock,
   receipt clock, business date and UTC date were mixed. About a quarter of
   all findings trace to this.
3. **State that persisted by accident.** What a restart restores was the
   sum of past decisions, not a designed inventory (last trade id, collar
   reference, breaker window, combo links).
4. **Cost that scaled with the wrong thing.** Work proportional to
   resting orders ran on the engine's single thread, on a trigger
   (halt changes) whose frequency the design assumed to be rare.
5. **Best-effort transport read as reliable.** PUB/SUB dropped 81,617
   trades from pm-stats while every process reported healthy.
6. **Metrics defined at code boundaries, not at user-visible outcomes.**
   The latency a trader actually feels (gateway → ack, up to 3 s at the
   open) had no metric until the last day of the campaign.
7. **An oracle that is itself software.** Fifteen of the twenty ledger
   entries in this period were bugs in the forensics model or harness, not
   in the exchange.

Each of the first six could have been caught on paper by a design
artefact we did not have: a wire contract, a time model, a state
inventory, a cost model, a capacity budget, metric definitions. The
seventh is the price of having an independent oracle at all, and the
campaign shows the price is worth paying, with rules to keep it lower.

The general conclusion (§7): **EduMatcher's per-component design is
sound; its weaknesses are at the seams, in the properties that belong to
no single component: ordering, time, durability across restart, and
capacity under bursts.** Those need system-level design documents of their
own, and they need tests that read the system the way a consumer reads it.

---

## 2. The campaign at a glance

| Soak | Date | Traders | Result | What it found or confirmed |
|---|---|---:|---|---|
| WP-5 rerun | 12-04 | 100 / 300 / 500 | 5 / 20 / 20 FAIL | stats loses 81k / 144k trades at 300 / 500; halt/reopen order; forensic clock and model mistakes |
| wp6 | 12-05 | 300 | 13 FAIL | stats group commit: 0 loss; first midnight crossing (B4, B6) |
| wp7 | 12-05 | 300 | 11 FAIL | fewer indexes, larger cache: stats lag 18.8 s → 1.8 s; X43 (OCO publication) |
| wp8 | 12-06 | 300 | 9 FAIL | X43/X44 confirmed; X45 (replay stop cascade) |
| wp9 | 12-06 | 300 | 4 FAIL | halt/reopen order confirmed (20,167 violations → 0); X46, X47, close trips breakers |
| wp10 | 12-07 | 300 | 3 FAIL | first `--slow` run; E6/E7/G3 harness bugs X49–X51 |
| wp11 | 12-07 | 300 | invalid | host load stopped the stack twice; X52–X58 found before the stops |
| wp12 | 12-08 | 300 | 1 FAIL | X59 (harness bug introduced by the X58 fix) |
| wp13 | 12-08 | 300 | **0 FAIL** | first fully clean soak; 513 `RATE_LIMITED` at an open; wall-clock breaker timers |
| wpts | 12-09 | 300 | 1 FAIL | breaker timers scaled; 52 % reopen no-cross; X60 (clearing receipt time) |
| wp14 | 12-09 | 300 | 0 FAIL | X60 confirmed |
| wp15 | 12-10 | 300 | 0 FAIL | agents' halt cadence scaled: no-cross 53 % → 0.8 %; p99 CRIT at PRE_OPEN; 632 ms checkpoint stalls |
| wp16 | 12-10 | 300 | 1 FAIL | checkpoint off the loop; X61 (replay) |
| wp17 | 12-11 | 300 | 0 FAIL | writer thread holds the GIL; halt-forced checkpoints queue orders 1–3 s at the open |

Two things stand out in the sequence.

- **The bottleneck moved every time it was removed.** stats commit →
  stats index I/O → audit lag at the open → engine checkpoint on the loop
  → the writer thread's GIL hold → halt-forced checkpoints → the engine's
  input queue. Each was real, and each was hidden behind the one before.
- **A clean forensic run is not a clean system.** wp13, wp14 and wp15
  were 53/53 while orders waited up to 2.6 s in the engine's input queue
  at the open. Forensics checks correctness, not latency; the two need
  separate verdicts.

---

## 3. What was found, classified

### 3.1 By where the defect was

Ledger entries X43–X61 (with X45b) plus the findings that were fixed
without a ledger number:

| Where | Items | Count |
|---|---|---:|
| Engine: wire order | halt/reopen resume order (WP5 §3.3), X43 OCO cancel before cause | 2 |
| Engine: matching rules | X44 OCO legs trade with each other, close trips breakers (decision), `COMBO_FAILED` cancels without reason | 3 |
| Engine: restart state | X56 last trade id, X58 static collar reference | 2 |
| Engine: performance | checkpoint on loop (632 ms), writer GIL hold (~110 ms), halt-forced full checkpoints (1–3 s queueing) | 3 |
| Other product components | pm-stats ingest (per-message commit, random-key index), PUB `SNDHWM` default 1000, X60 clearing receipt-time phases, B4 clearing day summary at midnight, B6 monitor delta dated by flush | 5 |
| Monitoring | p99 judged on 40 samples, slow-dispatch line at INFO in a WARNING process, `audit.feed_lag_ms` measuring the engine's queue | 3 |
| Sim agents | abstain during halts (earlier), wall-clock cadence in scaled halts, `RATE_LIMITED` cancels forgotten, breaker timers in wall time at ×24 | 4 |
| Forensics model (replay semantics) | X45, X45b, X46, X47, X52, X53, X61 | 7 |
| Forensics harness (plumbing) | X48, X49, X50, X51, X54, X55, X57, X59 | 8 |
| Environment | host load, power outage, external stop, read-only WAL mount | 4 |

Of the twenty ledger entries, **5 are product defects and 15 are
forensics defects**. Of the product defects, only **X44** is a matching
error in the narrow sense, and the sim never triggered it: a seeded random
test found it.

### 3.2 By theme

| Theme (§4) | Findings |
|---|---|
| T1 Implicit wire contract | halt/reopen order, X43, X44, `COMBO_FAILED`, D11 semantics |
| T2 Time without an owner | X60, X49, G3/X48, B4, B6, breaker timers at ×24, agent cadence, retention never prunes, X54 |
| T3 Accidental persistence | X56, X58, X57, (earlier X23–X26, X36, X38, X39) |
| T4 Cost on the hot thread | stats commit, checkpoint on loop, GIL hold, halt-forced checkpoints, cold CPU |
| T5 Best-effort transport | stats loss, PUB `SNDHWM` 1000, healthy ≠ complete |
| T6 Metrics that mislead | p99 on few samples, INFO line, `feed_lag_ms`, `busy_pct`, no gateway→ack metric |
| T7 Rare in design, frequent in practice | halts (3,000 per soak), close × breaker, OCO × cascade × uncross, rate limits at the open |
| T8 The oracle is software | X45–X55, X57, X59, X61 |
| T9 Sim fidelity | halt abstention, cadence, baskets over the ALF limit |
| T10 Environment as a variable | wp11, pytest on the same host, `intel_pstate`, btrfs `fsync` |

---

## 4. Themes

Each theme: what we saw, examples, whether a more detailed design would
have caught it, and the principle to keep.

### T1. The engine was right; what it said was not

**What we saw.** The largest single group of forensic violations in the
campaign (C12, D1, D2, D11: 20,167 violations in wp8) had one cause, and
the engine's matching was correct throughout. On a circuit-breaker reopen
the engine deactivated the old halt, ran the uncross, let the stop cascade
trip a *new* halt, and only then published the *old* resume. The last
halt/resume on the wire said "trading" while the symbol was halted. Any
subscriber that tracked state from the feed, including our own
market-maker bot (52 "quote REJECTED: … is halted" warnings in wp8),
believed the wrong thing.

The OCO case (X43) is the same shape. The book's hook pulled the sibling
mid-sweep and published `oco.cancelled` at once, before the fill of the
leg that caused it; and `_publish_dispatch` then published a second,
reasonless `order.cancelled` in the order's first-appearance slot. One
group in 74,181 was affected, because it needed a sibling that also traded
in the same dispatch.

**What made it hard to see.** The tests asserted outcomes, not streams.
When the OCO stream checker (`oco_stream_violations`) was written, **195 of
the module's 310 tests failed against the old engine**: "every earlier OCO
test asserted outcomes, none the stream order" (WP5 §7.4). The publication
path had grown by accretion: seven publication loops were unified into
`_publish_dispatch` only in S15 (X20), and hooks that publish mid-sweep
were documented as an exception in a docstring rather than designed out.

**Could it have been foreseen?** Yes. A one-page *wire contract* would
have stated the invariants that consumers rely on:

- an effect is published after its cause;
- each order has exactly one end message, and nothing follows it;
- the last state message of a kind (halt/resume, quote status) is the
  current state;
- a dispatch is atomic: trades it matched are published even if one of them
  trips a halt, and the halt binds from the next command.

The last one was decided only in WP5 §4 (2026-12-06), after the soak
forced the question. Each of these invariants is checkable mechanically on
any recorded stream, so the contract comes with its own test.

**Principle.** *Specify what consumers may infer from the event stream,
and test the stream, not just the end state.* For an exchange the feed is
the product; internal correctness that the feed misreports is, to every
participant, incorrect.

### T2. Time without an owner

**What we saw.** About a quarter of all findings in the campaign were
about which clock a value was in.

| Finding | Clocks confused |
|---|---|
| Breaker timers at ×24 (TS) | wall-clock durations in a sim-clock session: L1 halt = 72 sim min, up to 180 of 300 symbols halted at once |
| Agent cadence (TS04) | wall-clock Poisson rate inside a scaled call: 52 % of reopen auctions without a cross |
| X60 / A4 | clearing stamped `PHASE` rows on receipt; trades carry engine time: 3,340 "allowances" were really receipt lag |
| G3 / X48 | several simulated closes on one wall date overwrite one `eod/<date>/` archive |
| X49 | the harness used the *UTC* date of an audit line as the restart's business date; the engine uses the session timezone |
| B4 | clearing's day summary updated 0.33 s after midnight takes the next day's first trade |
| B6 | pm-monitor charges a counter delta to the date of the flush that writes it |
| Retention | wall-clock `--keep-order-events-days` never prunes in a run that packs seven days into seven hours, so `stats.db` grows to 3 GB and drain slows |
| X54 | re-run lanes stamped prints with the wrong live time |

**Could it have been foreseen?** Yes, almost entirely. `EM_SPEED` was
added as a scheduler feature: the scheduler moved phases faster, and
everything else kept its own idea of time. A *time model* written at that
point would have listed every duration and timestamp in the system and
said which clock each lives in. The breaker timers, agent cadence and
retention would each have needed an explicit answer to "does this scale?"
Similarly, a rule that *business events are stamped at origin, never at
receipt* would have prevented X60 and B4 in one line.

**What was done right.** WP-TS01 put `time_scale` in the engine
configuration loader, not in an environment variable read at runtime,
precisely so that the audit's `system.startup` records it and every replay
gets the same scaled values. That is the pattern: time policy is
configuration, configuration is recorded, and replay is exact. TS04 then
took the scale from the engine (`system.session_status.time_scale`), so the
agents cannot disagree with the breakers.

**Principle.** *One authority for time (the engine), stamp at origin,
and for every duration say which clock it is in.* Accelerated time is not
a scheduler feature; it is a system property.

### T3. State that persisted by accident

**What we saw.** E6 (restart differential) compares an engine restored
from its checkpoint with one that never stopped. Over the campaign it
found:

- **X56:** `book_stats.json` kept `last_trade_price` but not
  `last_trade_id`, so a stop breached on entry after a restart published
  `order.triggered` without `trigger_trade_id`.
- **X58:** a static collar's reference was set only at engine start, from
  the last price, and never moved. An engine that ran seven days kept day
  1's reference; one that restarted re-centred. *Whether an order was
  accepted depended on whether the engine had restarted.*
- **X57:** a restart ends every breaker halt (its timer dies with the
  process), so E6 must leave those books out.

and before this campaign, from the same test: X23 (OCO links), X24 (last
trade price), X25 (restart in a call phase uncrosses), X26 (priority lost),
X36 (combo links leak), X38 (breaker window), X39 (seed combo duplicated).

**The pattern.** Each piece of engine state was added for a feature, as an
in-memory field, and persisted (or not) according to what the feature
author thought of at the time. Nobody owned the question "what is the
engine's state, and which part of it does a restart restore?" X58 is the
sharpest form: a value whose *meaning* was "set at start" was correct for
one long-running process and wrong for any restart, and the difference was
invisible until a differential test compared the two.

**Could it have been foreseen?** Yes. A *state inventory*: one table of
every field on `Engine`, `OrderBook`, `CircuitBreaker`, `Collar`,
`QuoteIndex` and the combo/OCO maps, each classified as configuration,
persisted, derived on restore, or deliberately transient (with what a
restart does to it). A new field without a row fails review. X58 would
have surfaced as "collar reference: set at start, transient" and the
question "is that what a restart should do?" would have been asked in
design, not after a soak.

**What was done right.** E6 exists and runs over real multi-day soaks with
42 restarts. It turns accidental persistence into a test failure.

**Principle.** *Restart is a feature with a contract. Inventory the state;
a behaviour must not depend on whether the process restarted, unless the
contract says so.*

### T4. Work that scaled with the wrong thing, on the one thread that matters

**What we saw.** The capacity of the system is set by single Python
threads, not by the host (36 hardware threads, 125 GB):

| Thread | Peak at 300 traders | Ceiling |
|---|---|---|
| pm-stats receive | 96 % of a core (before fixes) | 2,700 msgs/s with one commit per message |
| pm-engine main | 90 % of a core at the open | ~4,200 msgs/s in |
| pm-audit receive | 85 % | ~20,000 msgs/s, not the limit |

Within that, four costs were in the wrong place:

1. **pm-stats committed per message.** `COMMIT` was 71 % of the time; on
   a 3 GB database the random-UUID index on `order_events(order_id)` made
   every insert dirty a random page. Group commit with a `SAVEPOINT` per
   message, tuned pragmas and two dropped indexes: 2,700 → 11,700 msgs/s.
2. **The engine checkpoint ran on the loop.** Every 5 s it serialised
   every resting order (~9,000, ~6 MB of indented JSON) and `fsync`ed three
   files on btrfs: p90 128 ms, max 632 ms. Orders arriving meanwhile
   waited, and `handle_us_p99` never saw it because the time fell between
   dispatches.
3. **Moving it to a thread made the tail worse.** On Python 3.14,
   `json.dumps` (C encoder, also with `indent`) holds the GIL for the whole
   call. The writer thread held it for 30–110 ms, and a dispatch that
   releases the GIL at every ZeroMQ send could wait behind it several
   times. Windows with a ≥ 50 ms dispatch went from 0 to 250–310 per soak.
   The fix (HPL04) serialises in 100-entry slices with a 1 ms sleep: loop
   gap 71–104 ms → 2 ms.
4. **A halt change forced a full checkpoint.** L021 (an operator halt
   must survive an abrupt exit) was implemented as "halts changed →
   checkpoint everything". At the open the breakers trip and reopen 3–9
   times a second, so the engine took a full snapshot up to five times a
   second: 20–40 % of the loop, with the writer thread competing for the
   GIL. Orders queued: gateway → ack p99 2.5 s, 7 % of orders over 1 s, in
   the opening minute. Of ~5,900 halt changes per soak, most fell in the
   first two minutes of each day. HPL05 writes only `book_stats.json` on a
   halt-only change.

**Could it have been foreseen?** Mostly. Items 1, 2 and 4 follow from a
back-of-envelope *cost model*: for each periodic or triggered job, cost ×
worst-case frequency, against the thread's budget. "O(resting orders)
every 5 s, plus three `fsync`s" and "O(resting orders) per halt change"
are visible on paper once the worst-case frequency of halts is written
down; we had 3,000 halts per soak from the first measurement. Item 4 is
the instructive one: a *correctness* fix (L021) created a *performance*
coupling, because the frequency assumption ("halts are rare") was never
written and so never re-checked when the sim made them common.

Item 3 is the exception. That a C-level `json.dumps` holds the GIL for its
whole call, and that this makes a background thread *worse* for the loop's
tail than running the same work between dispatches, is a CPython detail
that only measurement showed. The general lesson is still foreseeable: *in
CPython, moving CPU work to a thread moves it in time, not off the core;
the GIL is a shared resource with its own latency budget.*

The cold-CPU effect from the earlier latency review belongs here too:
with `intel_pstate powersave` and deep C-states every message ran 5–7×
slower than on a warm core, because the engine idles ~6 ms between
messages. The code was not the cause; the platform was part of the latency
budget nobody had written.

**Principle.** *Write a cost model for every job on a latency-critical
thread: cost, trigger, worst-case frequency, budget. Re-check it when an
assumption about frequency changes. In CPython, budget GIL hold time like
CPU time.*

### T5. Best-effort transport read as reliable

**What we saw.** At 300 traders pm-stats lost 81,617 trades (482,529
publisher sequence numbers); at 500, 144,317. Every container was healthy
throughout. The engine's PUB socket had been running with ZeroMQ's default
`SNDHWM` of 1,000 until 2026-12-03, and the architecture book's buffer
table still showed that default after it was raised.

**What saved us.** Three earlier design decisions made the loss detectable
and attributable: per-topic sequence numbers, the socket-wide `eseq`, and
an independent audit subscriber with a much larger buffer (A5: no audit
gaps). Without them this would have been silently wrong statistics.

**What is still true.** The fix removed the cause at 300 traders (zero
loss on every later soak) and made loss visible (`stats.records_dropped`,
`feed_lag_ms`, DEGRADED on a gap). It did not make loss recoverable: P1
items 3–4 of the WP5 document (durable, sequence-aware replay from the
audit) are not done. The supported limit is therefore 300 traders, set by
measured headroom, not by a guarantee.

**Could it have been foreseen?** Yes. Choosing PUB/SUB for recorders is a
legitimate decision, but it comes with a required companion: a *capacity
budget* (burst size × per-message cost vs. HWM) and a *gap story* (what
happens to a recorder that misses data, and how it is repaired). We had the
detection half and not the budget or the repair.

**Principle.** *Healthy is not complete. A best-effort channel needs a
written capacity budget, visible loss, and a stated repair path; liveness
checks prove none of these.*

### T6. Metrics that measured the code, not the user

**What we saw.**

| Metric | What it seemed to say | What it was |
|---|---|---|
| `engine_handle_p99_us` CRIT 21–27 ms | the engine is slow | the max of 40–89 samples at a quiet moment; CRIT raised at once |
| `engine_handle_p99_us` normal | no queueing | blind to anything between dispatches (632 ms checkpoint stalls) |
| slow-dispatch log line (HPL01) | the operator is told | logged at INFO in a process that logs at WARNING: never left the process |
| `audit.feed_lag_ms` 2–3 s | pm-audit is behind | included the engine's input-queue wait for commands, which keep their gateway msg id |
| `engine.busy_pct` 100 % | saturated | an estimate (sampled mean × count, clamped) that overstates |
| wall-clock handle time | code is slow | 405 of 413 slow dispatches were *off* the CPU, waiting for the GIL |

The number traders feel, gateway → `order.ack`, had no metric at all until
HPL06 (`engine.queue_ms_p99`, 2026-12-11). It was measured only by a
one-off script (`acklat.py`) that found p99 up to 3.1 s at the open on
soaks the dashboard called healthy.

**Could it have been foreseen?** Yes. Metrics were added where code was
easy to instrument (around a dispatch) rather than derived from what users
experience. Starting from a service-level objective, "an order is acked
within N ms of leaving the gateway", leads directly to measuring the queue,
to separating wall from CPU time, and to a sample-size floor. Each metric
also needs a written definition of what it includes and excludes; three of
the six rows above are cases where the name implied a scope the
implementation did not have.

**Principle.** *Define metrics from user-visible outcomes first, then
instrument the code to explain them. Every metric states its scope, its
sample floor, and what it cannot see.*

### T7. Rare in design, frequent in practice

**What we saw.** Many features were designed for an event the designer
pictured as rare. The accelerated 300-symbol sim made them routine, and
their *interactions* became frequent too:

- ~3,000 breaker halts per seven-hour soak, 5/s at each open;
- several simulated closes per wall date; a midnight crossing on most runs;
- OCO legs pulled inside a stop cascade inside a reopen uncross (X43,
  X45b, X53, X61);
- the closing uncross's cascade tripping a breaker that the backstop then
  lifted in the same chain, 23 times in 6 of 7 closes (decision: the close
  never trips a breaker);
- a combo leg cancelled by SMP in one symbol's closing uncross, failing the
  combo and cancelling its leg in another symbol before that symbol's
  uncross (X47, LLY);
- value-investor baskets exceeding ALF's 100 commands/s at an open (513
  `RATE_LIMITED`).

**Could it have been foreseen?** Partly. Each feature was specified on its
own: stops, OCO, combos, quotes, circuit breakers, collars, SMP, auctions,
the close. What was never written is the *interaction matrix*: for every
pair of features that hook into the matching loop, what happens when both
fire in one dispatch? "Close × breaker" and "uncross × OCO × stop cascade"
are cells in that matrix. Some cells are genuinely hard to enumerate by
hand, which is why the seeded random tests (300 random cascades per
scenario, which found X44) and the soaks are the right complement.

**Principle.** *For features that hook into one loop, review the pairwise
interaction matrix, and write the frequency assumption into each feature's
design so that a change in frequency triggers a re-check.*

### T8. The oracle is software too

**What we saw.** Fifteen of twenty ledger entries were forensics bugs.
They fall into two groups.

*Model drift.* The replay reimplements engine semantics independently,
and drifted when the engine changed:

- Since `44261c2f` (2026-10-27) the engine runs an uncross's released stops
  as one FIFO cascade. The replay still ran them depth-first until X45 on
  2026-12-06, six weeks later: one T episode became 457 C7 violations.
  X52 is the same drift in another code path (`_pick` instead of FIFO).
- The engine pulls an OCO sibling the moment the other leg fills, mid-sweep
  (X15, October). The replay modelled it at the end of the dispatch: X45b,
  X53, X61 are three separate consequences.
- The halt/reopen fix changed the wire order; D12 still modelled the old
  order (X46) and E1 reads old audits' timer reopens as hidden inputs.

*Harness plumbing.* The differential pass ran many engines in one process
and shared things it should not have:

- **X50:** every engine started from one `EngineConfig`, and
  `Engine._load_config` *mutates* the config's `CollarConfig` and uses it
  as the live collar, so each restart re-centred the reference engine's
  collar.
- **X54:** the reference re-run consumed a shared queue of live trade
  stamps that every lane needed.
- **X51:** re-runs redirected the engine's persistence files but not
  `DATA_DIR`, so they **rewrote the soak's own EOD archive** 42 minutes
  after it stopped; G3 then compared the close with a re-run lane.
- **X49:** UTC date instead of the session date.
- **X59:** the X58 engine fix wrote a shifted price into a collar the E7
  lane keeps in original prices: fixing the engine created a harness bug.

**What it cost and what it bought.** Every forensic disagreement costs
triage before anyone knows whether the engine is wrong; in this campaign
three of four were not. But the same oracle found X43, X44 (via its random
stream checker), X56, X58 and X60, and its deterministic re-run (E2:
3,821,382 commands, no divergence) is the strongest correctness evidence
the project has. An independent oracle is valuable precisely because it can
disagree.

**Could it have been foreseen?** The drift, yes: a rule that a change to
an engine rule updates the replay in the same change would have caught
X45, X46 and X52 on the day. The plumbing bugs follow from two engine
properties that a design review should flag anyway: `_load_config`
mutating its input (shared mutable configuration), and engine persistence
paths derived from a process-global `DATA_DIR`.

**Principles.** *(a) Engine semantics are specified once, in writing, and
the engine and the oracle both implement the written rule; an engine rule
change and its oracle change land together. (b) The harness is
side-effect-free: data under test is mounted read-only, and every engine
instance gets its own deep-copied configuration and scratch directory.
(c) Configuration objects are immutable once loaded.*

### T9. The simulation decides what gets tested

**What we saw.** The sim is a load generator and a teaching device, and
its behaviour determined what the exchange was exercised on:

- Before WP-HP01–03 every circuit-breaker reopen was a no-cross, because
  agents and the market maker abstained while halted; reopen price
  discovery and ACE were never exercised.
- With scaled breaker timers but wall-clock agent cadence, 52 % of reopen
  auctions did not cross. TS04 fixed it: 0.8 %.
- The AI traders send only same-side OCO pairs, so the opposite-side case
  (X44) never occurred in any soak.
- Agents treated any refused cancel except `ORDER_NOT_FOUND` as pending and
  forgot it after 15 s while the order stayed live (fixed in `bb0f46503`).

**Principle.** *A load generator is part of the test design. Measure its
coverage (H5 does) and treat "the sim never does X" as an untested path,
not as evidence that X works.*

### T10. The environment is a variable

**What we saw.** wp11 was invalidated by an hour of unrelated host load
that ended in two external stops of the whole stack; another run was cut
by a power outage. Earlier, host CPU CRITs and sink-full drops came from a
`pytest -n 36` on the same host. The first forensic invocation of the WP-5
rerun failed because SQLite WAL cannot be opened through a read-only bind
mount. The cold-core effect (T4) made every message 5–7× slower on a
power-saving host.

**Principle.** *A soak's validity depends on the host. Record host
conditions with the run, check them before and after, and give the stack
dedicated cores.*

---

## 5. Could these have been foreseen?

| Theme | Design artefact that would have caught it | Verdict |
|---|---|---|
| T1 wire order | wire contract with consumer invariants + stream checker | **Yes** |
| T2 time | time model: every duration and timestamp, its clock, whether it scales | **Yes** |
| T3 restart state | state inventory with a restart column | **Yes** |
| T4 hot-thread cost | cost model per periodic/triggered job, frequency assumptions written down | **Mostly** (GIL hold of C `json.dumps` only by measurement) |
| T5 transport | capacity budget + gap/repair story for each PUB/SUB consumer | **Yes** |
| T6 metrics | SLO-first metric definitions with scope and sample floor | **Yes** |
| T7 interactions | pairwise interaction matrix for loop hooks | **Partly** (needs random/soak testing too) |
| T8 oracle | single written semantics; co-change rule; immutable config; read-only data | **Partly** (some disagreement is the point) |
| T9 sim coverage | coverage metric (exists: H5) | Partly |
| T10 environment | soak protocol | Yes, operationally |

None of these artefacts is large. Each is a page or a table. The common
factor is that each describes a property **of the system**, not of a
component, and the project's design documents are almost all per
component (one per gateway, per recorder, per GUI) plus feature workplans.
The component reviews of 2026-11 (twenty-odd documents) checked each
component thoroughly and found few of the defects the soaks found,
because these defects live between components.

What could *not* reasonably have been foreseen: the exact GIL behaviour of
the 3.14 C encoder; the 2.4 σ wobble in no-cross counts; X44 in a sim that
never sends opposite-side pairs (found by a random test, which is the
correct tool); the specific depth-first vs FIFO drift in a replay whose
purpose is to be an independent implementation.

---

## 6. Common themes of poor design, and what was good

### 6.1 Recurring design weaknesses

1. **Implicit contracts.** Publication order, dispatch atomicity, what a
   restart restores, what a metric covers: in each case the behaviour
   existed and mostly worked, but was written nowhere, so neither tests nor
   the oracle could hold it to anything.
2. **Undeclared assumptions about frequency and scale.** "Halts are rare",
   "one close per date", "commits are cheap", "5 s is often enough and
   seldom enough". None was written down, so none was re-checked when the
   sim changed the numbers by orders of magnitude.
3. **Receipt-time thinking.** Components stamped what they *received*
   with their own clock (X60, B4, B6) and took dates from wherever was
   convenient (UTC, wall date, flush date).
4. **O(state) work on a single-threaded hot path**, triggered by events,
   with no budget.
5. **Mutable shared configuration** (`_load_config` writing into
   `CollarConfig`) and process-global paths (`DATA_DIR`), which turned
   "many engines in one process" into a source of bugs.
6. **Tests that check outcomes but not streams**, so a correct end state
   with a misleading feed passed every test.

### 6.2 Design decisions that paid off

The campaign also shows which earlier decisions were right; without them
most findings would have been undiagnosable.

- **Sequence numbers everywhere** (per-topic `seq`, socket-wide `eseq`):
  every loss was detected and located to the message.
- **Causal envelopes** (ULID `msg_id`, `cause`): one chain id reconstructs
  a reopen, its cascade and its consequences; the gateway's msg id let
  HPL06 measure input-queue wait with no new wire field.
- **A complete, independent audit trail** with a large buffer: the
  reference store when stats lost data.
- **Deterministic engine + `system.startup` carrying the compiled
  configuration:** E2 re-runs millions of commands with no divergence;
  `time_scale` in the loader made scaled runs replayable with no forensic
  change.
- **Differential testing** (E5 symbol isolation, E6 restart, E7
  metamorphic shift/rename): turned whole classes of latent defects into
  counted failures.
- **Group commit with a savepoint per message:** throughput without
  giving up per-message failure isolation.
- **Test-first fixes with a failing reproduction from soak data**, and
  each fix confirmed by a following soak with a written prediction.

---

## 7. Other patterns

**The shifting bottleneck.** Each fix exposed the next constraint, in
the order the system's queues are arranged: stats → audit → engine
checkpoint → GIL → halt-triggered work → engine input queue. Performance
work on a pipeline is iterative by nature; budget for several rounds and
measure the whole path each time, not only the component just fixed.

**Fixes create findings.** X59 was created by the X58 fix; the
halt/reopen fix made E1 read old audits differently; the checkpoint thread
(HPL02) made the dispatch tail worse until HPL04. Every engine fix that
changes observable behaviour needs the oracle, the harness and old-data
readers checked in the same change.

**Violation counts mislead; count episodes.** One replay drift in one T
episode produced 457 C7 violations; one halt/reopen order cause produced
20,167 violations across four checks. Triage went fastest when the first
step was "how many distinct chains?", not "how many rows?".

**Written predictions make surprises visible.** The time-scale workplan
predicted halts per symbol-day would fall and reopen crosses would stay;
both were wrong, and because they were written down the second became
TS04 the same day rather than a slow drift. HPL04 and HPL05/06 each state
the exact numbers the next soak must show.

**A clean verdict has a scope.** 53/53 forensic checks meant "every
recorded fact agrees with every replay", and it was true on wp13–wp15
while orders queued up to 2.6 s. Correctness, completeness and latency
need separate verdicts per soak.

**One controlled change per soak.** The runs with a single change and a
fresh data directory (wp8, wp9, wp14, wp15) produced unambiguous
confirmations; wp11 (disturbed host) produced nothing usable as
verification, though its pre-disturbance window still yielded seven
findings. Recording the tested-tree diff with each image made every result
traceable to code.

**Local decisions with global effects.** L021 (checkpoint on halt
change), the static collar's start-of-process reference, the agents'
wall-clock cadence: each was reasonable where it was made and wrong at the
system level, and each was found only by running the whole system for
days.

---

## 8. Conclusions and recommendations

### 8.1 General conclusions

1. **The matching core is sound.** Across tens of millions of commands in sixteen
   soaks, one matching-rule defect (X44) was found, by a random test, not
   by a soak. The engine's correctness problems were in what it published
   and what it kept across a restart, not in how it matched.
2. **The weaknesses are at the seams.** Ordering, time, restart
   durability, capacity under bursts and observability are system
   properties. They had no design documents of their own, and per-component
   reviews could not find their defects.
3. **The cheapest prevention is a handful of short system-level
   documents**, each with a mechanical test: wire contract, time model,
   state inventory, cost model, capacity budget, metric definitions.
4. **Long soaks with an independent oracle are the right verification
   tool for this system**, and should stay part of the release process. Their
   cost is triage of oracle bugs; that cost falls when engine and oracle
   implement one written specification and change together.
5. **Python's single-thread model is the real capacity ceiling.** The
   supported 300-trader limit is set by the engine main thread at the open
   and pm-stats' receive thread, with headroom measured on one machine.
   Raising it means less work per message on those threads, or more
   processes, not more threads.
6. **Measure what the user feels.** The project now can (HPL06); it
   should alarm on it.

### 8.2 Recommendations

Proposals only; none started. Ordered by value for cost.

| # | Recommendation | Addresses | Size |
|---|---|---|---|
| R1 | **Wire contract** document: the consumer invariants of T1 (cause before effect, one end per order, last state message is the state, dispatch atomicity, reopen order). Generalise `oco_stream_violations` into a stream checker run by the engine test harness on every test's published stream. | T1 | M |
| R2 | **Time model** document: every timestamp and duration in the system, its clock, its owner, whether `time_scale` applies. Rule: business events stamped at origin. Fix B4 (clearing day summary at midnight) and B6 (monitor delta dated by flush) under it. | T2 | S |
| R3 | **Engine state inventory**: one table, every stateful field, its restart behaviour; a test that fails when a new attribute on the core classes has no entry. Run E6 on the recorded `s3-complex` day in CI. | T3 | M |
| R4 | **Cost model** for the engine loop and recorder threads: every periodic or triggered job with cost, trigger, worst-case frequency, budget; re-checked in each component review. Consider an incremental (dirty-book) checkpoint if resting orders grow beyond ~10k. | T4 | S (doc), L (incremental) |
| R5 | **Durable recorder repair**: WP5 P1 items 3–4, sequence-aware backfill from the audit, idempotent and observable. Until then, a `stats_feed_lag_ms` WARN threshold (WP5 §6.5 step 1; the gauge exists, no rule does). | T5 | L / S |
| R6 | **SLO metrics**: put `engine.queue_ms_p99` on the dashboard with a threshold; write the scope and sample floor of every engine and recorder gauge into the operator guide's metric table. | T6 | S |
| R7 | **Oracle co-change rule**: a change to an engine rule or publication order updates `sim_forensics` in the same change, with a ledger entry; harness runs on read-only data with per-engine deep-copied configuration. Make `EngineConfig` immutable after load (`_load_config` must not write into it). | T8 | S / M |
| R8 | **Interaction matrix** for the matching-loop hooks (stops, OCO, combos, quotes, breakers, collars, SMP, auctions, close): one table, each cell decided or marked open; random tests for open cells. | T7 | M |
| R9 | **Soak protocol**: dedicated cores (`taskset`), host pre-flight and post-check (load, CPU governor, other jobs), run manifest (image, tested-tree diff, host state), one change per soak, separate correctness / completeness / latency verdicts. Most of this exists in `run.sh`; write it down. | T10, §7 | S |
| R10 | **Capacity**: keep 300 traders as the supported maximum; repeat the 300 soak at least twice more and run a 350/400 soak before raising it (WP5 §6.5). | T4, T5 | — |

### 8.3 Open items carried from the campaign

- Soak to confirm HPL04–HPL06 (checks listed in the Handle-P99 workplan §7
  and §9).
- Whether `RATE_LIMITED` should count toward an agent's reject breaker
  (WP5 §12.4).
- `idx_oe_order_id` (random-key index; 6.4k → 8.9k msgs/s if dropped,
  needs a decision on lookups by order id).
- B4 (clearing `end_net_qty` across midnight): small, not yet scheduled.
- WP-LAT03 live check (tuned host profile) and WP-LAT04 (optional
  per-class latency metric).
