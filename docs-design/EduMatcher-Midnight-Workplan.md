# EduMatcher — trading across midnight (workplan)

Status: wp19 soak analysed 2026-12-13 (§1–§2). Finding X62 (engine) and
one minor sim-output finding (§2.2). Option A chosen 2026-12-13 (§3).
WP-MN01 done 2026-12-13, uncommitted (§5); its two additions confirmed by
Johan (§6). WP-MN02 done 2026-12-13, uncommitted (§7). New pre-existing finding
X63 (§7), cause found, WP-MN04 (§8). WP-MN03 done 2026-12-13, uncommitted
(§9). WP-MN04 done 2026-12-13, uncommitted (§10). §8's product question decided:
every PRE_OPEN seeds again, centred on the last trade; WP-MN05 done 2026-12-13,
uncommitted (§11). wp20 soak (engine and pm-market-sim restarted
after midnight) analysed 2026-12-14 (§13): the engine's restore holds live;
forensics 43 PASS / 10 FAIL, of which eight from four forensics oracle bugs
(X64–X67, each verified on the data but X67), B6 and the ALF lock-out open
(X68, X69), and WP-AIS03 missed its target. Decisions D1–D4 taken as
recommended 2026-12-14 (§13.5). WP-MN12 and WP-AIS09 done 2026-12-14,
uncommitted (§13.7). WP-MN06–MN09 done 2026-12-14, uncommitted (§13.8).
WP-MN10 done 2026-12-14, uncommitted (§13.9). WP-MN11 done 2026-12-14,
uncommitted (§13.10): all wp20 work packages done; open: the other services'
final beacons (§13.9), and a soak with an engine restart to confirm
MN10, MN11 and AIS09 live. wp21 soak (engine restart) analysed 2026-12-14 (§15): MN10,
MN11, MN12 and X62's restore confirmed live; forensics 52/53, the one FAIL a
forensics oracle bug (X70, 53/53 with its fix); STOP_LIMIT collar refusals
1 342 → 650, races (D5 accepted as recommended); pm-index warning X71
(Low). WP-MN14 and WP-MN15 done 2026-12-14, uncommitted (§15.8). Lessons,
logging and latency WPs planned (§16): new finding X72 (AI orders orphaned
after an engine restart), decisions D6–D7 taken as
recommended, WP-MN16–MN24; WP-MN16–MN23 done 2026-12-14, uncommitted
(§16.5–§16.12); soak tools now in tools/soak/. wp22 soak planned 2026-12-14 22:50
(across midnight, engine kill 00:02, pm-alf-gwy kill 02:57), criteria §17.
wp22 analysed 2026-12-15 (§18): MN12, MN14–MN18 and MN21 confirmed live
across midnight and both restarts. Forensics 51/53; both FAILs are oracle
bugs (X73 F2, X74 C12), and H6's 10 538 s is a third (X75; 8.8 s measured).
Product finding X76: 22 AI sessions closed by pm-alf-gwy during the engine
outage got no KILL, orphaning 375 restored orders. X77 (pre-existing): an
engine restart applies a market-sim overnight move. Smaller: X78–X80.
Decisions D8–D10 taken as recommended 2026-12-15; WP-MN25–MN31 planned. WP-MN25–MN27 done 2026-12-15, uncommitted (§18.12–§18.14): forensics 53/53 judged on wp22. WP-MN28–MN31 done 2026-12-15, uncommitted (§18.15–§18.18): all §18 WPs done. WP-MN24 review done 2026-12-15 (§19): X81 (engine start broadcasts missed by subscribers, 6 of 10 restarts on a small book; BALF, api-gwy and the scheduler have no fallback), X82 (forensics times some events by pm-audit's write time), X83 (shutdown checkpoints called EOD); decisions D11–D12 taken as recommended 2026-12-15; WP-MN32–MN35 planned. WP-MN32–MN35 done 2026-12-15, uncommitted (§19.7–§19.10): all §19 WPs done. wp23 soak planned and started 2026-12-15 11:50 (§20): engine held down ~60 s at 13:57, pm-market-sim killed at 15:57. wp23 analysed 2026-12-15 (§21): MN28–MN35 confirmed live (engine down 65 s, 0 MAX_ERRORS, all 300 AI gateways KILL within 0.56 s of logon, 0 restored orders left live, SHUTDOWN checkpoints, no false scheduler restart). Forensics 52/53; the FAIL is an oracle bug (X84, E6). Product finding X85: after a pm-market-sim restart pm-mm-bot stops following the values (reproduced; mechanism open). Decisions D13–D15 taken as recommended 2026-12-15. WP-MN36–MN37 done 2026-12-15, uncommitted (§21.7–§21.8): E6 0/14 on wp23; X85 was ZeroMQ dropping resent subscriptions past a SUB's send HWM, fixed in make_subscriber. wp24 soak (D15) run 2026-12-15 22:50 (§22) and analysed 2026-12-16 (§23): forensics 53/53, every criterion met; MN36 and MN37 confirmed live (prices follow the values after a pm-market-sim restart: share 0.86, end gap 0.16 %). No new finding. D16 accepted 2026-12-16: soak series closed. wp25 regression soak (0.92.0) analysed 2026-12-17 (§25): 53/53, no finding. wp26 regression soak after the ai-trader `config_ref` fix run 2026-12-17/18 (§26) and analysed 2026-12-18 (§27): 53/53, every criterion met, one tooling nit (T1: `halts.py` skips `.zst` audit days).

## 1. The wp19 soak

The soak deliberately crossed local midnight (Europe/Stockholm) in the
middle of a session's continuous trading. wp15 and wp17 had been started at
00:15 to avoid that; the B4 fix and the B6 allowance (0.90.0) had not yet
been checked on a live midnight crossing.

| Item | Value |
|---|---|
| Image | `localhost/edumatcher-ai-sim:0.90.2-wp19`, clean HEAD e57d5d07a (wheel identical to the v0.90.2 release) |
| Run | 2026-12-12 20:50:00 → 2026-12-13 03:50:10 CET, 300 traders, `EM_SPEED=24`, `EM_START=2026-12-07T08:55`, `EM_RESTART_DEAD=1`, forensics `--slow` |
| Timing | The scheduler's clock starts ~11.5 s after the container (measured on wp18), and one simulated day takes a wall hour. CONTINUOUS runs from start + 1m39s to start + 17m54s in every hour. Midnight fell in session 4's continuous phase, ~8 min in. |
| Health | One engine start, every process running at the end, no feed gaps, no loss |
| Forensics | **52 PASS, 1 FAIL (E6)** |

### 1.1 Checks across midnight

| Check | Result |
|---|---|
| B4, clearing daily row across midnight | PASS: the fix holds live |
| B6, pm-monitor daily counters | PASS, within the 15 s allowance |
| A5, audit completeness | PASS: `audit-2026-12-12` compressed at the date change, 12-13 went on in 28 files |
| A1–A3, F1, stats vs clearing | PASS: session 4 splits cleanly, trades before midnight on 12-12 and after it on 12-13 (`daily_stats` 300 rows per date, `gateway_daily_summary` 9,284 / 9,260) |
| G3, archived closing books | PASS for both dates |
| pm-eod | One `--on-close command exited 3`, at session 4's close (00:08 local): "the close snapshot of 2026-12-12 changed after it was settled". The known several-closes-per-date warning (G3 family), not new |

### 1.2 Load (not about midnight)

Same as wp18 or a little better: `engine.handle_us_p99` max 4.0 ms
(wp18 10.0 ms), `stats.feed_lag_ms` p99 756 ms, `audit.feed_lag_ms` p99
225 ms, `engine.msgs_in` p99 1,538/s. No threshold alarms. 284
slow-dispatch WARNINGs, the same off-CPU `book.snapshot_request ... in
CLOSED` as before (wp18 307).

## 2. Findings

### 2.1 X62: a restart after midnight discards the session's DAY orders

E6 FAIL 356, all at restart 20, the first restart the harness takes after
00:00 local, still inside session 4. The restored engine lacks resting
orders and 476 OCO groups that the uninterrupted engine has.

Every missing order is a TIF=DAY order accepted before 00:00 local. In AMD,
`c07daed3` (ACK 22:59:57Z) is gone and `1689c594` (ACK 23:00:05Z) is kept.

Cause: `Engine._restore_gtc` (`engine/main.py` ~1856) discards a DAY order
whose entry date in the session timezone is before today's date, and does
the same for DAY combos (~2016). Live, a DAY order ends at the session's
close (`_expire_tif(TIF.DAY)` on the transition to CLOSED; C14 PASS). The
two rules agree only while no session spans midnight. A real engine restart
after midnight, with the session still open, drops every live DAY order
entered before midnight. Participants learn of it only through
`DISCARDED_STALE_DAY` recovery items.

E6 is right: it reproduces what the engine would do (X49 made it pass the
session-timezone date at the restart).

The same calendar-date rule also gates two other restores:

- the collar reference (X58, `main.py:1545`);
- the circuit breaker's reference window (`main.py:1573`).

A restart after midnight in an open session re-centres the collars on the
restored price and seeds the breaker afresh: the X58 and X38 defects come
back for that restart. E6's samples (the first 10) show only the order
differences, so it is not known whether this changed any refusal or halt in
wp19.

Severity: impossible with a real Stockholm schedule. Possible in every
accelerated simulation, and `EM_RESTART_DEAD=1` makes a restart there
likely.

### 2.2 The swarm's day summaries are filed by UTC date

`ai_trader/worker.py:356` names `<DATA_DIR>/ai_swarm/<date>-<worker>.jsonl`
by the UTC date of `closed_at`. Session 4 closed at 00:08 local on 12-13
(pm-eod settled it as 12-13) but was written to the `2026-12-12-*` files.
Sim output only.

## 3. Design for X62 (decided: option A)

Facts the design rests on:

- A restarted engine always boots CLOSED. The scheduler then replays the
  day's transitions from PRE_OPEN up to the current phase (catch-up, A2).
- Orders are refused while CLOSED (`MARKET_CLOSED`). So every DAY order
  resting at a checkpoint was accepted since the last PRE_OPEN, and belongs
  to that one session.
- The engine alone cannot tell "restart within the same session, after
  midnight" from "restart after a close the engine missed while it was
  down". Both look the same: a checkpoint from an earlier calendar date. Only
  the scheduler knows which session it is running. Under `EM_SPEED` its
  clock has its own date: one simulated date per session.

**Option A (chosen 2026-12-13): the scheduler names the session.** The field
is called `schedule_day`, not `session_date`: forensics and stats already
use "session date" and "trading date" for the calendar date of an instant.

- Every scheduler-driven `session.transition` carries `schedule_day`: the
  date of the day the scheduler is running, by its own clock (the simulated
  date under `EM_SPEED`). Catch-up steps carry the same date.
- The engine keeps the session date of the last PRE_OPEN and persists it
  with the checkpoint (`book_stats.json`).
- The restore no longer date-gates DAY orders or combos when sessions are
  enabled.
- At a PRE_OPEN whose `session_date` differs from the persisted one, the
  engine expires resting DAY orders and combos (`order.expired`, as at a
  close). That is the close the engine missed.
- With sessions disabled, the calendar rule stays: there is no close then.
- Collar and breaker-window restores (WP-MN02) use the same identity.
- A manual or admin PRE_OPEN carries no date. As built (§5) it ends the DAY
  orders of an earlier calendar date, so a classroom without the scheduler
  keeps the old behaviour.

Pros: one rule for live and restart. Handles midnight, a missed close and
accelerated time. Visible to participants, because a missed close's
expiries are published like a close's. It is the first piece of the time
model the soak review proposed (R2), and could later end the G3
several-closes-per-date problem in pm-eod.

Cons: spec change (`session.transition`), scheduler and engine both
change. C14 must accept DAY expiry at a PRE_OPEN, and E6 needs a co-change
(R7).

**Option B: the engine records its last close.** Persist the instant of
the last transition to CLOSED. A DAY order is stale if it was entered
before that close. A close missed while the engine was down is caught only
by keeping the calendar rule as a fallback, which brings X62 back for
"down over midnight in an open session". Engine-only and smaller, but it
leaves a hole.

**Option C: document.** Call it a limit of accelerated simulations and
let E6 skip DAY orders entered on an earlier date. Restart and live stay
different.

## 4. Work packages

| WP | Scope | Depends | Status |
|---|---|---|---|
| WP-MN01 | X62 for DAY orders and combos, option A. Spec, scheduler, engine, C14/E6 co-change, docs. Test first: a restart after midnight in an open session keeps the DAY orders; a restart after a missed close expires them at the next PRE_OPEN. | — | done 2026-12-13 (§5) |
| WP-MN02 | Collar reference (X58) and breaker window restore gated by the same session identity instead of the calendar date | MN01 | done 2026-12-13 (§7) |
| WP-MN03 | Swarm day summaries filed by the session-timezone date of the close (§2.2; decided §6) | — | done 2026-12-13 (§9) |
| WP-MN04 | X63: E6 leaves out a market maker's combo seeded again at a restart, as it does for re-seeded quotes; its link message names extra links too (§8) | — | done 2026-12-13 (§10) |
| WP-MN05 | The market makers' seeds at every PRE_OPEN where none is live, every seed centred on its symbol's last trade (§11) | — | done 2026-12-13 (§11) |
| — | Soak with midnight inside a session, and an engine restart after midnight (`podman exec ... pm-opctl-cli restart engine`) to test the live restore | MN01–MN03 | open |

## 5. WP-MN01 — done 2026-12-13 (uncommitted)

**Wire.** `session.transition` has an optional `schedule_day` (spec
`session.yaml`, bindings regenerated, message reference regenerated).
`make_session_transition_msg(..., schedule_day=)`. pm-scheduler sends it on
every transition: `_run_scheduled` with its `today` (the accelerated clock's
date under `EM_SPEED`), `--now` with the clock's date. Catch-up steps carry
the same day.

**Engine.**

- `Engine._schedule_day`, loaded by `_restore_gtc` from
  `<DATA_DIR>/schedule_day.json` (`load_schedule_day`: a missing file or
  one it cannot read is no day; an unreadable one is kept aside and logged
  at CRITICAL).
- Written with every full checkpoint, after `gtc_orders.json`, and at
  shutdown. The order matters: a day newer than the DAY orders on disk would
  keep them past a close the engine then misses. The writer keeps insertion
  order.
- `_restore_gtc` no longer date-gates DAY orders and combos when sessions
  are enabled. Without sessions the calendar rule is unchanged.
- At a PRE_OPEN with a `schedule_day` different from the stored one, the
  engine expires every resting DAY order (`order.expired`, reason
  `Trading day ended`), then stores the new day.
- At a PRE_OPEN without a day (manual, admin), it expires the DAY orders
  entered before today's midnight in the session timezone. Not in the §3
  design: found while updating the training guide. A classroom with
  sessions but no scheduler would otherwise have kept yesterday's DAY orders
  trading until someone closed by hand, where the old restore discarded
  them. Manual sessions do not run past midnight, so X62 cannot arise there.
  Confirmed by Johan (§6).
- After either expiry, the market makers' quotes are seeded again for every
  pair without a live quote (`_seed_market_makers(only_missing=True)`, the
  seeding block moved out of `_load_config`). Found while updating the
  docs. A restored DAY quote made the startup skip its `seed_once` seed;
  without the re-seed the expiry at PRE_OPEN left the market maker with no
  quote for the day. The old restore discarded the legs, so the seed fired.
- The manual fallback judges "today" on the clock that stamps orders
  (`now_ns()`), not `datetime.now()`. A replay (E2, pm-audit-replay) runs
  on the audit's clock: judged by the host's date, a replayed engine
  expired the startup seeds of an older audit at its first PRE_OPEN, and E2
  failed on three forensics feature tests.

**Forensics (R7 co-change).** C14 allows a DAY expiry at a PRE_OPEN whose
`schedule_day` differs from the previous PRE_OPEN's (it tracks the day
across engine starts, as the engine persists it). The "outlived" check
applies there too, and ignores orders acked in the same dispatch (the
re-seeded quotes). At a manual PRE_OPEN, DAY expiries are allowed, with no
"outlived" check: today's DAY orders may live on. E6 and the replay
harnesses redirect `SCHEDULE_DAY_FILE` like the other state files, so a
restored engine gets the day from the checkpoint.

**Tests.**

- `tests/test_engine_schedule_day.py`: restart after midnight keeps DAY
  orders (fails on the old code); a missed close expires them at the next
  day's PRE_OPEN and checkpoints the new day; manual PRE_OPEN ends only
  earlier-date DAY orders; sessions off keeps the calendar rule; the
  market-maker DAY quote is seeded again; loader tests.
- `tests/test_scheduler_closed_loop.py`: a restarted engine learns the
  accelerated clock's day from the catch-up; `--now` names the day.
- `tests/test_sim_forensics_expiry.py`: C14 passes a missed close and a
  manual restart, and finds a DAY order kept past a missed close, and an
  expiry at a same-day PRE_OPEN. `Run` in `tests/sim_forensics_features.py`
  gained `schedule_day=` and `restart()`.
- Every test that redirects the engine's state files now also redirects
  `SCHEDULE_DAY_FILE`; `make_engine` points it into the test's `tmp_path`.

**On the wp19 data.** E6 alone, re-run with the fix: **PASS, 0** (was 356),
38 restarts. Restart 20 (just after midnight) now restores the DAY orders and
OCO groups. The calendar-dated collar and breaker-window restores (WP-MN02)
made no difference E6 could see in its 20,000-command window there.

**Checks.** Full suite 17,538 passed (coverage 92.5 %), `make _check`
clean, `make test-e2e` 49 passed.

**Docs.** Operator persistence chapter (file table, shutdown and startup
steps, the business-day section and diagram rewritten, corrupt-file note),
architecture book (file formats, overview tables, guided tour, order-flow
lifecycle and its code excerpts), participant guide (trading day, order
types, market-making tables), training guide ch. 16, and a superseded note
on `EduMatcher-Revised-Quote-Persistence.md` §13.

## 6. Decisions 2026-12-13 (interview)

| Q | Decision |
|---|---|
| MN01 addition 1: re-seed market makers after a missed-close expiry | Keep |
| MN01 addition 2: a manual PRE_OPEN expires DAY orders of an earlier date | Keep |
| MN02 rule for collar reference and breaker window | Session day: always restore with sessions; the first PRE_OPEN of a new day after a restart does what the close does for the collars (centre on the last trade) and seeds the breakers from the last price, as a later-date restore used to |
| MN03 file date for the swarm's day summaries | Calendar date of the close in the session timezone, as pm-eod |

## 7. WP-MN02 — done 2026-12-13 (uncommitted)

**What "a new day" means here.** An uninterrupted engine sees a new
schedule day at every morning's PRE_OPEN and must keep its collars and
breaker windows (the window empties by age at the next trade). So the reset
applies only to the **first PRE_OPEN after a start, with no close in between**
(`Engine._fresh_start`, cleared by any PRE_OPEN or CLOSED), and only on a new
day:

- scheduler PRE_OPEN: its `schedule_day` differs from the one in
  `schedule_day.json`;
- manual PRE_OPEN: the restored `book_stats.json` was saved (latest
  `collar`/`cb_window` `saved_ns`, `Engine._checkpoint_ns`) before today's
  midnight on the engine's clock.

That covers the engine missing the close and the engine stopped after the
close and started the next morning. Both start afresh, as a later-date
restore did before.

**Engine.** With sessions enabled `_load_config` restores the collar
reference and the breaker window whatever their `saved_ns` date. Without
sessions the calendar-date test is unchanged. `_start_risk_afresh()` calls
`_centre_collars_on_close()` (publishes `risk.band`), then empties each
breaker's window and seeds it from the book's last buy (else sell) price.

**Forensics (R7).** E6: a restored engine that starts afresh at a new day
marks every collared and breaker symbol as different by design, with a note
("books started afresh at a new day after the restart (by design) not
compared"). The uninterrupted reference keeps them.

**X63 (pre-existing, found writing the E6 test).** On s3-complex, an E6
restart after the close gives "restored combo links differ" (missing 0, so
an extra link) and a `combo.status.MM` the live engine did not publish at
the next order. Reproduced on clean HEAD (0.90.2) with no schedule day, so
not from MN01 or MN02. Probably a market maker's seed combo: its links
after the close against a fresh seed at the restart. Not investigated
further; ledger row added, open.

**Tests.** `tests/test_engine_schedule_day.py::TestRiskStateAcrossDays`:
- a restart after midnight in a session keeps collar and window (fails on
  the old code);
- a restart over a day change starts both afresh at the open, with
  `risk.band` published;
- an uninterrupted engine keeps its window into the next day;
- a restart after the close starts afresh at the next open (fails on the
  old code);
- a manual open after a restart judges by the checkpoint's date.

`tests/test_sim_forensics_differential.py::test_e6_leaves_out_books_a_new_day_starts_afresh`
covers the E6 note. Existing X38/X58 tests (sessions off) unchanged and
passing.

**Docs.** The same-day wording for the collar and breaker window is replaced
everywhere: operator persistence chapter (file table, `book_stats.json`
fields, business-day section and diagram), risk-controls chapter, config-file
chapter, reference manual (collar reference order), architecture overview
and guided tour. Training-guide passages on DAY orders that WP-MN01 had
missed (ch. 06, 09, 10, 16) are fixed too.

**Checks.** Full suite 17,545 passed (coverage 92.5 %), `make _check`
clean. `make test-e2e`: first run 2 failed (output not kept), the rerun 49
passed; not reproduced.

## 8. WP-MN04 — X63: a re-seeded market-maker combo in E6

**Cause (reproduced 2026-12-13, s3-complex, clean 0.90.2 and the MN01/MN02
tree alike).** s3-complex seeds a DAY market-maker combo,
`SEED-PAIR-AAPL-MSFT` (AAPL + MSFT). In the uninterrupted engine the close
expires its DAY legs and the combo goes FAILED; nothing seeds it again,
because seeds run only at startup. An E6 restart after that close finds no
live seed combo (`restored_seeds` is empty) and seeds a fresh one. From
there the two engines differ: the restored engine has two extra combo links
and publishes `combo.status.MM` at the next order on AAPL, the reference
nothing.

This is the asymmetry E6 already accepts for quotes. A restart seeds a
market maker's quote again where none is live ("books re-seeded at a restart
(by design) not compared", the `is_seed` acks), but E6 does not do the same
for combos. So X63 is a **check gap, not an engine defect**: the engine does
what Revised-Quote-Persistence §5.4 specifies for seeds.

E6's message also hid the cause. "restored combo links differ" prints only
links the restored engine lacks (`missing 0`, `example []`), never extra
ones.

**Not seen on a soak** because the s300 simulation configures no
`market_maker_combos`. Any example with a DAY seed combo and an E6 restart
after a close shows it.

**Scope.**

1. E6, at a restart: a combo the restored engine seeded at startup (a combo
   ack or status for `gateway_id` MM with `is_seed`, or simply a combo id in
   the restored engine's `_combos` that the reference does not have live) is
   left out by design. Taint it (its messages are not compared) and mark its
   legs' books as diverged, as for a re-seeded quote. Count it in the note:
   "combos re-seeded at a restart (by design) not compared".
2. Leave the seeded combo's links out of the "combo links" comparison, as
   the "quotes" comparison skips re-seeded symbols.
3. The engine-state messages ("restored ... differ") name extra entries as
   well as missing ones (`missing`, `extra`, an example of each).

**Test first.** In `tests/test_sim_forensics_differential.py`, on
s3-complex: a day with a close, then an E6 restart before the next open. E6
passes, with the new note. A planted fault, a seed combo restored with a
wrong leg id, is still found, and its message names the extra link.

**Open question (product, not needed for this WP).** Should a new day's
PRE_OPEN seed the market makers' DAY quotes and combos again in an
uninterrupted engine too? Then a restart and an uninterrupted engine would
agree, and E6 would need neither exclusion. Today a seed is a startup-only
bootstrap, and the market maker re-quotes for itself (pm-mm-bot). WP-MN01
already seeds again after a missed close. Ask Johan before changing it.

## 9. WP-MN03 — done 2026-12-13 (uncommitted)

`Worker.close_day` (`ai_trader/worker.py`) names
`<DATA_DIR>/ai_swarm/<date>-<worker>.jsonl` by the date of the close in the
session timezone, the date pm-eod settles it under. `closed_at` inside stays
UTC. The worker takes the zone as `session_tz`, by default the engine
config's `locale.session_timezone` (`audit.archive.session_timezone()`, as
pm-audit reads it). Session 4 of wp19 (closed 00:08 local) now lands in the
12-13 file.

Test first: `tests/test_ai_trader_worker.py::test_a_day_summary_is_filed_by_the_session_date_of_its_close`
(23:08:12Z closes → `2026-12-13-t.jsonl`), failed before the change. Docs:
ai-traders book ch. 12 (accelerated time) and ch. 13 (watching the market)
say which date names the file.

Checks: full suite 17,546 passed (coverage 92.5 %), `make _check` clean,
`make test-e2e` 49 passed.

## 10. WP-MN04 — done 2026-12-13 (uncommitted)

E6 (`sim_forensics/checks/differential.py`, `_Recovery.restart`) now tells
a combo the restart seeded from one it restored. The seeded ones are the
restored engine's live combos whose id is not in the checkpoint's
`gtc_combos.json`, the file the restored engine started from. Each is
tainted (its messages are not compared), its legs' books are marked
different, and it counts in the note: "combos re-seeded at a restart (by
design) not compared". Their links are left out of the "combo links"
comparison (`_engine_state(..., skip_combos)`). A combo restored from the
checkpoint is still compared in full.

The engine-state findings ("restored OCO groups / quotes / combo links
differ") now name both sides: `missing` and `example` (in the reference,
not restored) as before, and `extra` and `example_extra` (restored, not in
the reference). X63's "missing 0, example []" would have read "extra 2"
with the links.

Test first, in `tests/test_sim_forensics_differential.py` (both failed
before the change):

- `test_e6_leaves_out_a_combo_a_restart_seeds_again`: a day over a close
  on s3-complex, with a restart while CLOSED. E6 passes with the new note.
- `test_e6_names_an_extra_link_on_a_restored_combo`: a restored engine
  (not the reference) links an order to a restored live combo. Found, with
  `extra` 1 naming it.

The WP-MN02 E6 test, which had to tolerate X63's two samples, now expects
none. The module docstring lists what E6 leaves out by design.

Checks: full suite 17,548 passed (coverage 92.5 %), `make _check` clean,
`make test-e2e` 49 passed.

## 11. WP-MN05 — done 2026-12-13 (uncommitted)

**Decisions (Johan, 2026-12-13).** §8's question: yes, a PRE_OPEN seeds the
market makers' DAY quotes and combos again in an engine that never stopped.
Asked before building it, because of what the wp19 data showed: all 300
s300 seeds are DAY quotes with a 0.20 spread at the day-1 config prices, and
after the seven simulated days **293 of 300 were on the wrong side of the last
trade** (median 3.7 %, worst ZS 20.8 %). The seed path has no collar check,
so a daily seed at config prices would have traded the market maker at stale
prices in every opening auction. The restart and missed-close seeds already
had that hazard. Decided: **every seed is centred on its symbol's last
trade**, at startup, at a restart and at every PRE_OPEN; combo legs follow the
same rule; config prices only for a symbol that has never traded.

**Engine.**

- `_seed_shift(symbol, base)`: ticks from *base* to the book's
  `last_trade_price`; 0 when the symbol has never traded (a fresh start: no
  `prev_close` restored).
- A quote seed keeps its configured spread and sizes around the last trade:
  shift = last − (bid + ask) // 2; bid ≥ 1 tick, ask > bid.
- A combo seed's legs (`_seed_leg`) move by last − the symbol's configured
  `last_buy_price` (else `last_sell_price`), limit and stop prices alike; the
  config's legs are not modified.
- Every PRE_OPEN, scheduler or manual, calls
  `_seed_market_makers(only_missing=True)`: a pair with a live quote, or a
  seed combo still live, keeps it, whatever `seed_once`. This replaces
  WP-MN01's re-seed after a missed close. The seeds enter before the state
  changes, so in CLOSED, without matching, and wait for the opening auction.

**Tests first** (`tests/test_engine_schedule_day.py::TestDailySeeds`): a
fresh engine seeds at config prices; the next day's PRE_OPEN seeds the DAY
quote again around the last trade (80/120 → 85/125 after a trade at 105); a
manual PRE_OPEN too; a live GTC seed is kept; a restart's seeds are centred on
the restored last trade; a combo seed's legs move with their symbols. Four
failed before the change.

Two existing tests changed with the behaviour:

- `tools/mutate_engine.py` M20 (DAY orders not expired at the close)
  anchors on the close's two lines; the missed-close expiry had made the
  pattern match twice.
- `tests/test_sim_forensics_breakers.py`: the D12 scenario switches the
  market makers' TSLA quotes off again after the next open, which now seeds
  them.

**Docs.** Reference manual (quote and combo seeds), participant guide
(market-maker quotes, the `seed_once` table), the configuration-file
chapter, and the operator persistence chapter (startup steps 7-8, the
business-day consequences).

**Checks.** Full suite 17,554 passed (coverage 92.5 %), `make _check`
clean, `make test-e2e` 49 passed.

**To watch on the next soak.** Every symbol's opening auction now holds a
fresh MM01 seed at the last trade ± half the configured spread. Check the
opening prints, the market maker's P&L and the no-cross rate against wp19.

## 12. wp20 soak — planned 2026-12-13 20:50

Image `localhost/edumatcher-ai-sim:0.90.2-wp20` from a clean export of
`7a8e71388` (MN01–MN05 and the AI-sim review's WP-AIS01–08 all committed).
Run dir `~/.copilot/session-state/4561740c-…/files/wp20-runs`, `run.sh` as
wp19 (300 traders, `EM_SPEED=24`, 7 h, forensics `--slow`) plus two timed
SIGTERMs, each restarted by `EM_RESTART_DEAD` within a minute and followed
two minutes later by `pm-opctl-cli list` (`300-after-<name>-kill.txt`):

| When (local) | What | Tests |
|---|---|---|
| 00:02 (session 4, continuous 23:51:39–00:07:54) | `pkill -TERM -f bin/pm-engine` | the live restore after midnight inside a session (X62, MN01/MN02) |
| 01:55 (session 6, continuous 01:51:39–02:07:54) | `pkill -TERM -f bin/pm-market-sim` | the values keep the day's pace (WP-AIS05) |

Ends about 03:50; forensics about 04:40.

**Pass criteria.**

- Forensics: 53/53 expected, with two engine starts in the audit. E6 0.
- The engine restart: `system.startup_recovery` shows the restored DAY
  orders and no `DISCARDED_STALE_DAY`; the scheduler catches up to
  CONTINUOUS before the closing auction; collars and breaker windows carry
  on (no `risk.band` reset to the previous close in session 4; first
  breaker halts after the restart judged by D12). Note: the gateways close
  every session on the engine's restart, so `CANCEL_ALL` then cancels the AI
  traders' restored orders; the restore itself is judged by the recovery
  items, not by those orders surviving.
- pm-market-sim's restart: `sim.value` keeps moving at the session's pace
  (compare the per-step log moves in the 10 minutes before and after);
  no 6.5-hour-day slow-down.
- MN05: every PRE_OPEN seeds MM01 again around the last trade; compare
  opening prints, the market maker's P&L and the no-cross rate with wp19.
- AI-sim review: AI `STATIC_COLLAR_BREACH` near 0 (wp19 600); STOP_LIMIT
  refusals in the first minute of continuous trading near 0 (wp19 ~1 000);
  `raced` counts in the stop summaries; no `ALF error` warnings except at
  shutdown.
- B4, B6, A5, G3 still pass across midnight.

Caveat (soak lessons R9): many changes in one soak. A surprise may need a
follow-up run to attribute.

## 13. The wp20 soak — analysed 2026-12-14

| Item | Value |
|---|---|
| Image | `localhost/edumatcher-ai-sim:0.90.2-wp20`, clean `7a8e71388` |
| Run | 2026-12-13 20:50:00 → 2026-12-14 03:50:10 CET, as planned in §12; forensics until 04:36 |
| Restarts | `pm-engine` SIGTERM 00:02:48, back 00:03:41 (53 s; session 4's continuous phase, after midnight). `pm-market-sim` SIGTERM 01:55:15, back 01:56:07 |
| Health | Every process running at the end, no feed gaps, no loss (B7, A5: 2 engine starts, 0 messages missing) |
| Forensics | **43 PASS, 10 FAIL** (B6, C8, C10, D2, D4, D6, D9, D12, E1, E2); E6 **PASS** (wp19: FAIL 356) |

### 13.1 What the run confirms

| Change | Evidence |
|---|---|
| X62 / MN01–MN02, live restore after midnight | `system.startup_recovery` at 00:03:45: 8 216 orders restored, **0 `discarded_stale_day_orders`**, 169 quotes rebuilt. The scheduler brought the engine CLOSED → PRE_OPEN → OPENING_AUCTION → CONTINUOUS within a second. The breaker windows were kept (D12 agrees once its oracle follows the same rule, §13.2) |
| MN04, E6 | PASS: 37 restarts compared, 6 607 re-seeded books and 209 ended halts left out by design |
| MN05, a seed every day | MM01 trades in every opening auction: 230–317 opening trades per session (wp19: 263 on day 1, then 0) |
| WP-AIS05, pm-market-sim restart | Cross-sectional sd of log price moves, CONTINUOUS +5:10 → +16:00, per session: 0.018, 0.017, 0.022, 0.030 (engine restart), 0.022, **0.015 (pm-market-sim restart)**, 0.018. wp19's restarted session: 0.003 |
| WP-AIS02, static collar | AI `STATIC_COLLAR_BREACH` on new orders 600 → 15 (LIMIT), amends 3 |
| WP-AIS04, raced | `raced` 317 in the stop summaries (wp19: none counted) |
| B4, A5, G3 | PASS across midnight, with the restart |
| Load | No feed gaps; `stats.feed_lag_ms` p99 677 ms; slow dispatches 269 (wp19 284). `engine.handle_us_p99` max 26 ms (wp19 4.0 ms), 11 s after day 2's PRE_OPEN: MN05's re-seed is one 112 ms dispatch per day (`Slow dispatch: session.transition in PRE_OPEN took 112.7 ms`), before any trading |

### 13.2 Forensics oracle bugs (the engine is right)

**X64 — D2, D4, D6, D9 (1 131, 146, 54, 79): the book replay loses OCO
sibling cancels of restored orders.** `oco.cancelled` carries no symbol, so
`_Replay._symbol_step` finds the cancelled order's book through `symbol_of`
(`sim_forensics/checks/matching.py:779`). Only a command fills `symbol_of`
(`:679`); a restart clears it (`:436`) and `_adopt` (a checkpoint) never
fills it. After the restart, every OCO leg the engine restored stays in the
replayed book when its sibling ends it. First case: AI297's BUY 129.43 MO
(`407a32a3`), cancelled at 00:03:47 when pm-mm-bot's first quote traded at
140.29 and triggered its sibling stop `c0a2721c` (stop 138.30). The engine's
snapshot no longer shows it; the replay does (D9). From there the phantom
bids cross later asks (D2), "trade through" (D4) and skew uncrosses (D6).
*(repro)* Replaying the trail from the restart to session 4's close (files
.1–.3) with the run's config: as is, D2 1 131, D4 146, D6 54, D9 79 (the full
run's counts exactly); with `_adopt` recording the symbol of every adopted
order and stop, **0 of each**, C12 0.

**X65 — D12 (11): the breaker oracle keeps wp19's calendar rule.**
`_Pass.startup` (`checks/breakers.py:153`) empties every window when the
restart's local date differs from the previous start's. Since MN02 the engine
keeps the windows through a restart and starts them afresh only at the first
PRE_OPEN of a new schedule day (`Engine._start_risk_afresh`,
`engine/main.py:6740`). After midnight in session 4 the oracle re-seeded and
the engine did not: "the halt's numbers are not the breach's" (ABNB reference
18 836 engine, 18 808 oracle) ×10, and AMZN "halted, but no print breached".
*(repro)* D12 on the full run with the windows kept at the restart: **0**.
MN02 changed the engine and E6 but missed this oracle.

**X66 — C8, C10 (1 631 each): the quote oracle assumes a quote id is used
once.** The engine names a configured seed `SEED-<gw>-<sym>-<n>`
(`engine/main.py:1341`) at every seeding; MN05 seeds every day, so day 2
re-uses day 1's id. `_quote_pass` keys quotes by (gateway, id): the day-2
seed's ACTIVE lands on the CANCELLED day-1 quote (C8 "ACTIVE after the quote
ended"), and its first leg is paired with day 1's ask, which C10 then reports
as "still live". 1 631 ≈ 6 re-seeds × 300 symbols, less the pairs whose quote
was still live. The oracle already accepts the reuse at an engine restart
(it forgets its quotes at `system.startup`). *(repro)* C8 and C10 on the full
run, a seed leg acked in another dispatch than the quote's earlier seed
starting a new quote: **0 and 0**. See decision D1.

**X67 — E1, E2 (6 each, the six re-seeding PRE_OPENs): the re-run reader
ends a command at its first book message.** `audit/replay/rerun.py:836`
yields the current command as soon as a `book.<SYM>` line arrives. MN05's
PRE_OPEN publishes the transition, 1 500 seed messages, **300 `book.*`
snapshots** (`_seed_market_makers`, `engine/main.py:1511`), then
`session.state` and 300 checkpoints, all in the transition's chain. The
reader closes the command at the first book, so `session.state` becomes a
unit with no command (E1) and the live side is one message short of the
re-run's (E2: re-run 1 501, live 1 500, the difference `session.state`, in
all six episodes). Before MN05 a PRE_OPEN changed no book. By inspection
and the counts above; the fix's WP re-runs E1/E2 to confirm.

### 13.3 Open findings

**X68 — B6 (12): pm-monitor's 12-14 counters are a few short after the
engine restart.** 5 `engine.trades` (ANET 2 688 counted, 2 697 rows) and 5
`engine.fills` labels, 3–15 each, all on 12-14, the day of the restart. The
engine sends a final beacon on SIGTERM (`health/reporter.py:221`) and
pm-monitor received it (`pm-engine HEALTHY -> STOPPED` at 23:02:49.223Z); a
new boot counts its whole value (`monitor/rates.py:166`). ANET had 15 trades
in the 5 s before the stop. Where the counts are lost is **not yet known**.

**X69 — 14 AI traders locked out for 3 minutes after the engine restart.**
279 `ALF error: AUTH_FAILED Gateway already connected: AI055 — … freed within
178 s` from 23:03:48 to 23:06:46Z, for 14 participants, until the engine's
`Gateway AI… missed 3 heartbeats (interval 60s) — disconnecting` (14, all at
23:06:46Z); all 300 sessions were back by 23:06:56. pm-alf-gwy closed 183
sessions at the restart ("so their clients log on again"); the 14 appear to
have logged on to the new engine before that close, and the engine kept
them as connected. Cause in the engine/pm-alf-gwy restart path **not yet
confirmed**.

**WP-AIS03 missed its target.** STOP_LIMIT refused for
`DYNAMIC_COLLAR_BREACH`: whole run 1 429 → **1 342**, first minute of
continuous 1 017 → **917**. WP-AIS03 assumed the refusals came before the
symbol's first trade of the phase; they come about 2 s after it. Over the 771
such refusals in the first two audit files the dynamic band's half-width
is a median **3.0 %**, the stop-limit's limit price a median **4.3 %** from
the band's centre and its stop **5.7 %**: the protection the presets ask for
lies outside the band, so the engine refuses it at entry and the position
stays unprotected. They cluster after the open because that is when the
opening auction's fills are protected. OCO brackets meet the same refusal on
their stop leg ("OCO: Leg 1: DYNAMIC_COLLAR_BREACH"). See D2.

### 13.4 Observations

- **A SIGTERM ends the day downstream.** `Engine._shutdown` publishes
  `system.eod` (`engine/main.py:8205`). At 00:02:49, mid-session, pm-stats
  ("EOD received; flushed 300 symbol(s)"), pm-clearing ("300 symbol mark(s)
  applied, session_events row written for 2026-12-14") and pm-index
  ("finalizing EOD for 1 index(es)") all handled it as an end of day, while
  the engine's own comment there says a process exit is not a day boundary.
  B4, F1 and G3 still pass. See D3.
- **INTERNAL_ERROR in the AI stop summaries**: 7 694, the orders sent during
  the engine's 53 s absence. pm-alf-gwy answers them ENGINE_UNAVAILABLE,
  which its reject mapping turns into INTERNAL_ERROR
  (`alf_gwy/protocol.py:54`). Expected refusals under a misleading name; the
  reject breaker tripped only 4 times (wp19 11).
- Outside the five minutes around the engine restart the swarm's ALF errors
  are wp19's: 273 GATEWAY_SHUTDOWN at the end.
- pm-eod: one `--on-close command exited 3`, as in wp19.
- Market model: H4 median share of a value jump in the price after 60 s 101 %.

### 13.5 Decisions (Johan, 2026-12-14: all as recommended)

| # | Question | Recommendation |
|---|---|---|
| D1 | X66: give each seeding its own quote id, or accept the reuse? | Accept it in the oracle, as at an engine restart: the id names the configured seed, and readers of `quote.status` take a new ACTIVE after a seed's ack as a new quote |
| D2 | WP-AIS03's refusals: how should protection meet a ±3 % dynamic band? | The agent clamps a stop-limit's limit into its estimate of the dynamic band (as WP-AIS02 does for other prices), and places a STOP instead when the stop itself is outside it |
| D3 | Should an engine shutdown publish `system.eod` when sessions run? | Only from CLOSED: with sessions, the close is the end of day; a stop in an open session is not |
| D4 | X68 and X69: investigate now, or after the forensics fixes? | Now, test-first, each as its own WP; both only show with an engine restart, which every accelerated sim with `EM_RESTART_DEAD=1` can have |

### 13.6 Work packages (proposed)

| WP | Fixes | Kind |
|---|---|---|
| WP-MN06 | X64: `_adopt` records `symbol_of` for adopted orders and stops | forensics |
| WP-MN07 | X65: D12 follows `_start_risk_afresh` (keep at restart, afresh at a new schedule day's PRE_OPEN) | forensics |
| WP-MN08 | X66 per D1 | forensics |
| WP-MN09 | X67: a book snapshot in the current command's chain stays in the command | forensics (audit replay) |
| WP-MN10 | X68 | pm-monitor |
| WP-MN11 | X69 | engine / pm-alf-gwy |
| WP-AIS09 | WP-AIS03's target, per D2 | ai_trader |
| WP-MN12 | D3 | engine |

After MN06–MN09, re-run the forensics on wp20's data dir (no new soak
needed): expected 52 PASS + B6.

### 13.7 WP-MN12 and WP-AIS09 — done 2026-12-14 (uncommitted)

**WP-MN12 (D3).** `Engine._shutdown` still publishes the `EOD` book
checkpoints (the audit's end of run, used by E4 and the re-run reader), but
with sessions enabled it sends `system.eod` only when the session is
`CLOSED`; a stop in an open session logs "Stopping in CONTINUOUS: no end of
day sent". Without sessions the stop still ends the day. Tests in
`test_negative_engine_state.py`: a stop in CONTINUOUS sends none (failed
first: one was sent), from CLOSED one, without sessions one; each with one
EOD checkpoint. Texts: reference manual (pm-stats), training guide 120,
participant guide positions chapter, operator-market 070 (pm-index: the
"mid-session included" sentence), architecture 015 (shutdown waves).
pm-index's handling of a mid-session EOD stays; it no longer gets one.

**WP-AIS09 (D2).** The agent already clamped a stop-limit's limit into its
band estimate (WP-AIS02); wp20 shows why that was not enough: with the stop
outside the band the limit sits at the estimate's edge, and the estimate
lags the engine's band after the open (LIN: limit 119.17 at the agent's
floor, the engine's band 120.81–128.28). Now a `stop_limit` protection whose
stop lies outside the agent's band is sent as a plain STOP (no price for the
collar to refuse); inside the band it stays a STOP_LIMIT. Tests in
`test_ai_trader_agent.py::TestProtection`: outside a ±3 % band a STOP (failed
first: a STOP_LIMIT at 973), inside a ±20 % band a STOP_LIMIT with its limit in
the band; `test_stop_limit` (no collar) unchanged. WP-AIS03's comment no
longer credits it with wp19's refusals. Participant guide 020 describes the
rule. Expected on the next soak: STOP_LIMIT `DYNAMIC_COLLAR_BREACH` near 0
(wp20 1 342); not measured yet. The bracket's take-profit LIMIT is still
clamped to the band's edge (wp20: 88 OCO refusals in all); left as is.

`make _check` clean, `mkdocs build` clean, full suite 17 601 passed,
2 skipped.

**The "other session's" failures.** The 18 failures read from a task file
under another session's directory were this session's own WP-MN01 run of
2026-12-13 08:04Z (the stubs for `dispatch` lacked MN01's `schedule_day`
argument), fixed at 08:05 the same day. All pass now; no WP needed.

### 13.8 WP-MN06–MN09 — done 2026-12-14 (uncommitted)

**WP-MN06 (X64).** `_Replay._adopt` records the symbol of every order and
stop it takes from a checkpoint, so an `oco.cancelled` of an order known
only from a restart's checkpoint reaches its book. Test
`test_an_oco_leg_restored_at_a_restart_leaves_with_its_sibling`
(`test_sim_forensics_checkpoints.py`, real engines on s3-basic): a long
position's bracket placed before the restart, its stop fired after it, the
take-profit ended by `oco.cancelled` only, as in wp20. Failed first on D9
once the run ended with the engine's checkpoint. (Without one nothing
compares the books: this harness publishes no `book.*`.)

**WP-MN07 (X65).** D12 follows the engine. At a start with sessions the
windows are kept; without sessions only on the same day, as before. At the
first PRE_OPEN after a start that opens a new schedule day (without one,
a later date than the last line before the start), every window is seeded
afresh from the symbol's last buy, else sell, price. D12 tracks those prices
from the STARTUP checkpoints and the non-auction trades, as
`Engine._start_risk_afresh` takes them from the book. Test
`test_d12_keeps_or_renews_the_windows_at_a_restart_as_the_engine_does`
(s3-complex, its own clock): a restart after midnight, then a print 6.3 %
off the kept reference and 8.6 % off a renewed one. With the same schedule
day the engine does not halt, and D12 agreed only after the fix (failed
first: "a print breached a level, but no halt followed"). With a new
schedule day the engine halts and D12 agrees.

**WP-MN08 (X66, D1).** C8/C10's quote pass starts a new quote when a seed
leg arrives in another chain than the id's earlier seeding (it already did
so at an engine start). Tests in `test_sim_forensics_quotes.py`: a day-2 seed
under day 1's id passes C8 and C10 (both failed first), and an ended seed
turning ACTIVE with no seeding is still found.

**WP-MN09 (X67).** `audit/replay/rerun.inputs` keeps a `book.*` line of
the current command's chain inside the command and yields it right after
the command, so the re-run's book is still compared, after the whole
command. Test `test_a_new_days_seeding_keeps_its_books_inside_the_transition`
(`test_sim_forensics_rerun.py`, a real engine on s3-complex): the market
makers' quotes killed, a close, and a new day's PRE_OPEN that seeds them
again and publishes books before `session.state`. Failed first with E1 1 and
E2 1, the wp20 shape.

`make _check` clean; full suite 17 612 passed, 2 skipped.

**On the wp20 data.** `pm-sim-forensics --slow` from this tree on wp20's data
dir: **52 PASS, 1 FAIL (B6, 12, X68), 5 INFO**, as §13.6 expected. C8, C10,
D2, D4, D6, D9, D12, E1 and E2 all pass.

### 13.9 WP-MN10 (X68) — done 2026-12-14 (uncommitted)

**Cause.** The engine hands its health reporter a snapshot of its metrics
only when a beacon is due (`Engine._flush_metrics`, once per interval).
`HealthReporter.stop()` sends the final beacon (`final=True`) with the last
snapshot, so whatever the engine counted after it never reaches pm-monitor.
On a SIGTERM, those are the trades and fills of the stop's last interval.
pm-monitor counts the final beacon and a new boot's whole value correctly;
the loss is in the engine. On wp20, boot 1's actual counts minus
pm-monitor's last value for that boot (the 23:02 minute, which holds the
final beacon):

| Counter | Label | Lost at the stop | B6 shortfall beyond its slack |
|---|---|---|---|
| engine.trades | ANET / ED / EL / NOC / UPS | 5 / 3 / 3 / 3 / 5 | 3 / 1 / 2 / 1 / 2 |
| engine.fills | AI091 / AI119 / AI120 / AI189 / AI204 | 3 / 2 / 2 / 6 / 3 | 2 / 1 / 1 / 1 / 2 |

The loss covers every sampled shortfall. Fills count legs, so a self-trade
counts twice: AI120's boot 2 has 3 959 trades + 3 self-trades = 3 962 =
its counter.

**Fix.** `Engine._shutdown` publishes `metric_samples()` to the reporter
right before `stop()`. Test
`test_the_final_beacon_carries_the_counters_as_they_end`
(`test_negative_engine_state.py`): a trade after the last due beacon, then a
shutdown. The reporter must get fresh samples with `engine.trades` AAPL 1
before `stop()`. It failed first: `stop()` alone. `make _check` clean; full
suite 17 613 passed, 2 skipped. Confirming it live needs a soak with an
engine restart; wp20's data cannot show it.

**Other services: see WP-MN13 (§13.11).** As first noted: The other 14 processes with a reporter
(gateways, pm-stats, pm-clearing, pm-audit, pm-index, pm-mm-bot, pm-ai-swarm,
pm-scheduler, pm-market-sim, pm-log-srv, pm-monitor) stop the same way. Their
counters' last interval is lost at every stop too. B6 checks only the
engine's, so nothing fails, but the dashboards' daily figures are a little
low after any restart. Proposed: give `HealthReporter.stop()` the final
samples (`stop(samples)`) and pass them from every service, in one WP.

### 13.10 WP-MN11 (X69) — done 2026-12-14 (uncommitted)

**Cause.** AI055 in wp20:

| UTC | What |
|---|---|
| 23:02:48 | engine SIGTERM |
| 23:03:33 | AI055's session closed by pm-alf-gwy; the swarm reconnects and sends a LOGON. pm-alf-gwy forwards `system.gateway_connect`, which waits in the PUSH socket: the engine is down |
| 23:03:44.9 | the engine starts |
| 23:03:45.211 | pm-alf-gwy sees the restart and closes every session, the one still waiting for its logon's answer included. `_drop_lost_session` clears `connect_emitted` ("nothing to disconnect"), so no disconnect is sent |
| 23:03:46.112 | the new engine takes the queued `gateway_connect` and **accepts** it, for a session no gateway has |
| 23:03:48.281 | the swarm's new logon: refused, "Gateway already connected … freed within 178 s" |
| 23:06:46 | the engine's heartbeat timeout (3 × 60 s) frees the 14 IDs |

The rule "a restarted engine holds no session" is right for sessions the old
engine had answered, and wrong for one whose logon is unanswered: that logon
may still reach the new engine.

**Fix.** pm-alf-gwy (`_drop_lost_session`) and pm-balf-gwy
(`_handle_engine_restart`) keep `connect_emitted` for a session whose logon
is unanswered. Its close sends `system.gateway_disconnect`, which the same
PUSH socket delivers after the queued logon: the new engine connects and
disconnects the ID, and the client's next logon is accepted. If the logon had
reached the old engine instead, the new engine gets a disconnect for an ID it
does not hold and applies the participant's disconnect behaviour to its
restored orders, as a lost session does. pm-api-gwy needs no change: a late
auth reply resolves its waiter (`_late_auth`). Tests:
`test_alf_gwy_gateway_unit.py::test_an_engine_restart_releases_a_logon_still_on_its_way`
(a pending and an authenticated session; only the pending one's close sends a
disconnect) and the same in `test_balf_gwy_sessions.py` against the real
bridge (connect, then disconnect). Both failed first. `make _check` clean;
full suite 17 615 passed, 2 skipped. Confirming it live needs a soak with an
engine restart: 0 `AUTH_FAILED … already connected` expected (wp20: 279).

## 14. wp21 soak — started 2026-12-14 10:00

Image `localhost/edumatcher-ai-sim:0.91.0-wp21` from a clean export of
`60bed2828` (everything through WP-MN11 committed). Run dir
`wp21-runs/`, `run.sh` as wp20 (300 traders, `EM_SPEED=24`, 7 h, forensics
`--slow`) with one timed SIGTERM: `pm-engine` at 11:05, 5 min into session
2's continuous trading (11:01:39–11:17:54). Ends 17:00; forensics about
17:45.

**Pass criteria.**

- Forensics 53/53 with 2 engine starts in the audit (B6 included: WP-MN10).
- No `AUTH_FAILED … Gateway already connected` after the restart (wp20:
  279; WP-MN11). All 300 sessions back within about 15 s of the engine.
- No `system.eod` at the SIGTERM; pm-stats, pm-clearing and pm-index log no
  EOD at 11:05 (WP-MN12). The `EOD` book checkpoints are still there.
- STOP_LIMIT `DYNAMIC_COLLAR_BREACH` from AI traders near 0 (wp20: 1 342;
  WP-AIS09). *Changed by D5 (§15.6): at most 3 % of the stop-limits sent.*
- `startup_recovery`: no stale DAY order discarded; the scheduler catches
  up to CONTINUOUS.

### 13.11 WP-MN13 — every service's final beacon is fresh (done 2026-12-14, uncommitted)

`HealthReporter.tick_and_publish` remembers its samples function, and
`stop()` asks it once more and publishes the result before the final beacon.
Every service but the engine hands its metrics over through
`tick_and_publish`: pm-ai-swarm, pm-alf-gwy, pm-audit, pm-balf-gwy,
pm-clearing, pm-dc-gwy, pm-md-gwy, pm-mm-bot, pm-scheduler, pm-ralf-gwy,
pm-stats, pm-monitor, pm-log-srv. Each calls `stop()` after its loop, on the
loop's thread, or (pm-audit) after joining it. pm-stats stops from `close()`
while its receive thread may still run, but its samples are plain counters,
so a late read is harmless. pm-index and pm-market-sim publish no
application metrics (`tick()` only). The engine keeps its explicit
publication (WP-MN10). If the samples function raises at the stop, the final
beacon still goes out with the last samples, and a new rate-limited WARNING
says so ("final health samples failed: %s", log-ledger entry in
`health.yaml`).

Tests (`test_health_reporter.py::TestStop`): a counter raised after the last
due publication is in the final beacon (failed first: the stale value), and a
samples function that fails at the stop keeps the last samples and the final
beacon. `make _check` clean; full suite 17 617 passed, 2 skipped (run
before the wp21 soak started). Not in the wp21 image (built from
`60bed2828`); the next soak shows it.

## 15. The wp21 soak — analysed 2026-12-14

| Item | Value |
|---|---|
| Image | `localhost/edumatcher-ai-sim:0.91.0-wp21`, clean `60bed2828` (through WP-MN11; not MN13) |
| Run | 2026-12-14 10:00:00 → 17:00 CET, as planned in §14; forensics until 17:48 |
| Restart | `pm-engine` SIGTERM 11:05:20, `system.startup` 11:05:26.8 (6.8 s; wp20 53 s). pm-mm-bot stops and starts with it, as in wp20 |
| Health | Every process running at the end, no feed gaps, no loss (B7; A5: 2 engine starts, 0 messages missing) |
| Forensics | **52 PASS, 1 FAIL** (C6, 19); with X70's fix (§15.2) **53/53** *(repro)* |

### 15.1 The pass criteria of §14

| Criterion | Result |
|---|---|
| Forensics 53/53, B6 included | B6 **PASS** (WP-MN10 confirmed live). C6 FAIL 19 is a forensics oracle bug (X70, §15.2); without it 53/53. X64–X67's checks (C8, C10, D2, D4, D6, D9, D12, E1, E2) all PASS across the restart |
| No `AUTH_FAILED … already connected` | **0** (wp20 279). pm-alf-gwy closed 300 sessions at 10:05:27.033Z and pm-clearing saw all 301 gateways connect again by 10:05:28.011Z: every session back within a second (WP-MN11 confirmed) |
| No `system.eod` at the SIGTERM | **None**: no EOD in pm-stats, pm-clearing or pm-index around 11:05 (wp20: all three). The only shutdown EOD is the final stop at 17:00, from CLOSED, as D3 decided. E6 and G3 PASS (WP-MN12 confirmed) |
| STOP_LIMIT `DYNAMIC_COLLAR_BREACH` near 0 | **650** (wp20 1 342): **not met**. The engine is right; the refusals are races against the engine's own last trade (§15.3) |
| `startup_recovery` | 8 119 orders restored, **0 stale DAY discarded**, 0 failed, 120 quote remnants, 147 quotes rebuilt. The scheduler caught up PRE_OPEN → OPENING_AUCTION → CONTINUOUS from 10:05:27.24 to 10:05:27.57Z. A market-wide L1 halt (10:05:13, resume due 10:05:20.84) had expired by the restart, and the engine ended it ("Ended the L1 halt on ALL at the restart") |

### 15.2 X70 — C6 (19): the reject reconciliation times rows by pm-stats' clock

C6 compares the engine's `engine.rejects` counter per gateway with the
`*_REJECT` rows of `stats.order_events` (`sim_forensics/checks/lifecycle.py:514`),
through `counter_mismatches` (`checks/bookkeeping.py:502`). That function counts
the rows up to the counter's last sample time (`metrics.counter_last.ts`, the
moment pm-monitor wrote it). But `order_events.ts` is the moment pm-stats
*stored* the row (`datetime.now()`, `stats/main.py:2044`), not the engine's time.
All 19 are one gateway each, one row short, and the missing row is the
last reject of the run: "Market is closed" for an ATC order sent just after the
close. For AI013 (`d256dfc0`):

| Clock | Time (UTC) |
|---|---|
| Engine's ack `ts_ns` | 15:18:06.834 |
| Audit line | 15:18:07.467 |
| pm-monitor writes `counter_last` (total 19, the reject included) | 15:18:08.106 |
| pm-stats stores the row (`order_events.ts`) | 15:18:08.274 |

pm-stats was 1.4 s behind at the close burst, so the row lands after the
counter's sample, which already counts it. Over the whole run pm-stats' ingest
lag on reject rows is p50 2 ms, p99 2.2 s, max 3.0 s. B6 times its rows by the
engine (`clearing.trade_events.ts_ns`), which is why it was not hit.
*(repro)* C6 with each row timed by its `msg_id` (a ULID minted by the engine
when it publishes; `checks/ops.py:50` `ulid_ns`): **0** (as is: 19). All 14 960
reject rows carry a `msg_id`.

### 15.3 The collar refusals that remain (not a defect)

WP-AIS09 changed the mix of protections, as D2 intended: STOP_LIMIT/DAY sent
239 236 → **27 710**, STOP/DAY 118 989 → **329 409** (the AI stop summaries;
corrected during WP-MN23: first given as 319 935 → 532 667, which also
counted TRAILING_STOP/DAY).
The 650 refusals are 2.3 % of the remaining stop-limits. *(measured, audit +
`clearing.trade_events`)*:

- **No limit price is at the agent's band edge**: none was clamped. When the
  agent decided, the stop and the limit were inside its band (±3 % × 0.9
  around its last trade).
- **376**: a print came in **after** the order was stamped and **before** it was
  matched (median 39 ms, p90 287 ms later), and it moved the last trade by
  4–8 % (one sweep in a thin book; for example DVN 27 655 → 28 848). The engine
  checked the order against that print. All of these prints are CONTINUOUS
  trades, not auction uncrosses.
- **274**: the engine's last trade was already different when the order was
  stamped. The newest print that would have held the stop inside a 2.7 % band
  was a median 0.3 s old (p90 0.9 s, p99 1.9 s): the agent's view lagged a
  fast market. *(Corrected in §18.8: MN19 measured the feed at p99 about
  50 ms; the 0.3 s is the age of the price the agent decided on, not feed lag.)*

The same race refuses LIMIT orders (558) and bracket target legs ("OCO Leg 1:
DYNAMIC_COLLAR_BREACH", 635; wp20 579), whose prices the agent also clamps.
The agent places the protection again after `PROTECTION_INTERVAL`
(`ai_trader/agent.py:57`, 5 s), by which time the band has caught up. §14's "near 0"
assumed the agent could see the band the engine applies; with a band that
follows every print, no client can. See D5.

### 15.4 X71 — pm-index warns at once after an EOD the engine does not answer (Low)

`_handle_engine_eod` (`index/main.py:621`) clears `_session_status_received`
so the main loop asks for the session status again (C4). The loop's warning
deadline `status_warning_at` (`:1208`) is set once at process start, so after
an EOD it is long past, and the first unanswered retry logs "engine session
status has not been received; index updates may report an unknown current
phase until the engine replies" at once, not after 3 s of silence. At every
engine stop that sends an EOD the engine is gone, so the warning fires right
away: wp21 at 16:00:07.937Z (the final stop, the same millisecond as
"finalizing EOD"), and wp20 at the SIGTERM (23:02:49.112Z). The once-only
flag `_session_status_warning_logged` is never re-armed either, so a second
long silence later would not be reported. By inspection and the two log lines.

### 15.5 Observations

- **pm-stats and pm-audit ran further behind than in wp20** with the same load
  (`engine.msgs_in` per s p99 1 608 vs 1 575): `stats.feed_lag_ms` p99
  1 199 / max 2 874 ms (wp20 677 / 1 636), `audit.feed_lag_ms` p99 458 / max
  1 173 ms (239 / 624). No feed gaps, no loss. wp21 ran in the daytime on the
  shared host (wp20 overnight); not attributed further.
- `engine.handle_us_p99` max 15.5 ms (wp20 26 ms). 294 `Slow dispatch … in
  CLOSED` (10–20 ms, under 1 ms on CPU), about 5 per 10 minutes in every
  overnight CLOSED phase, as in wp20.
- 196 orders refused `AUTH_REQUIRED` in the second after the restart (wp20 144):
  they reached the new engine before their session logged on again. The
  engine is right.
- AI stop summaries: `INTERNAL_ERROR` 901 (wp20 7 694, the orders sent while
  the engine was away: 6.8 s now, 53 s then). pm-eod `exited 3`: 0 (wp20 1).
- WP-MN13 is not in this image; the next soak shows it.

### 15.6 Decision (Johan, 2026-12-14: as recommended)

| # | Question | Recommendation |
|---|---|---|
| D5 | §15.3: the remaining 650 STOP_LIMIT (and 635 bracket, 558 LIMIT) collar refusals are races against the engine's own last trade. Accept them, or make the agent re-place a refused protection at once as a plain STOP (WP-AIS10)? | **Accept**, and change §14's criterion to "STOP_LIMIT collar refusals ≤ 3 % of stop-limits sent". The engine behaves as a real collar does, the agent recovers within 5 s, and a re-place path would add reject handling only for the sim |

### 15.7 Work packages (proposed)

| WP | Fixes | Kind | Tests (fail today) |
|---|---|---|---|
| WP-MN14 | X70: C6 times each reject row by its `msg_id`'s ULID (`ulid_ns`), not by `order_events.ts` | forensics | `test_sim_forensics_lifecycle.py`: a reject the engine published before pm-monitor's last sample but pm-stats stored after it is reconciled (today: one short) |
| WP-MN15 | X71: the warning deadline lives on the process and restarts when an EOD clears the status (re-arming the once-only flag) | pm-index | `test_index_session_day.py`: after an EOD with no reply, no warning before 3 s; one warning after |
| (WP-AIS10) | Not needed: D5 accepted | — | — |

After MN14, re-run C6 alone on wp21's data dir (`--check C6`): expected PASS.

### 15.8 WP-MN14 and WP-MN15 — done 2026-12-14 (uncommitted)

**WP-MN14 (X70).** C6 times each `*_REJECT` row by its `msg_id`'s ULID
(`checks/ops.py` `ulid_ns`, the engine's publish time) instead of
`order_events.ts`, before `counter_mismatches` compares the rows with
`engine.rejects` (`checks/lifecycle.py`). Test
(`test_sim_forensics_lifecycle.py`):
`test_c6_counts_a_reject_at_the_engines_time_not_when_stats_stored_it`, a
reject the engine published 1 s before pm-monitor's last sample and pm-stats
stored 1 s after it; it failed first with the counter one ahead of the rows.
The existing C6 reject test now gives its row a `msg_id` (new helper `ulid()`
in `tests/sim_forensics_world.py`). C6 alone on wp21's data dir: **PASS, 0**
(was FAIL 19), so wp21 is 53/53.

**WP-MN15 (X71).** pm-index's session-status polling moved from `run()`'s loop
into `_ask_session_status(now)`, with its retry time and warning deadline on
the process (`_next_status_request`, `_status_warning_at`). `_handle_engine_eod`
now starts a new wait: it asks again at once, warns after 3 s of its own
silence, and re-arms the once-only flag, so each unanswered wait warns once.
Tests (`test_index_session_day.py`): after an EOD in a process that started
long ago, a request goes out at once and no warning is logged (failed first:
the warning at once); two unanswered EODs warn once each (failed first: one
warning in all). The `index.yaml` log-ledger entry now says when the warning
comes (3 s without an answer, at the start or after an end of day).

`make _check` clean; full suite 17 634 passed, 2 skipped.

## 16. Lessons from wp19–wp21, logging and latency (planned 2026-12-14)

This section extends the soak campaign review
(`docs-design/reviews/EduMatcher-Soak-Lessons-Learned-2026-12.md`, themes T1–T10,
recommendations R1–R10) with what the three midnight soaks added. Writing
up the logging proposals turned up one new finding (X72, §16.2).

### 16.1 Lessons learned

| # | Lesson | Evidence | Links to |
|---|---|---|---|
| L1 | **A restart is a test dimension of its own**: every soak should carry one | X62, X68, X69, MN12, X72 and the oracle bugs X64–X67 showed only around an engine restart or a new day | R9 (soak protocol) |
| L2 | **Process start and stop are the least-tested paths** | MN10/MN13 (stale final beacons), MN12 (EOD at a mid-session stop), X69 (a logon queued across a restart), X71 (warning clock set once at start) | WP-MN24 |
| L3 | **Time without an owner, again** | X70 compared pm-stats' *storage* time with pm-monitor's sample time, as B4 and B6 did before | R2 (time model); WP-MN24 |
| L4 | **The oracle still raises most false alarms** | wp20: 8 of 10 FAILs were oracle bugs (X64–X67, after engine changes MN02/MN05); wp21: its single FAIL (X70) | R7 (co-change rule) |
| L5 | **Write pass criteria from the mechanism** | §14's "collar refusals near 0" assumed the agent could see the band the engine applies; it cannot (§15.3, D5) | — |
| L6 | **Each analysis re-derives the same queries by hand** | wp20 and wp21 each rebuilt the restart timeline, criteria counts and collar classification in one-off scripts; wp21's lost time on a units slip (`clearing.trade_events.price` is already in ticks) | WP-MN23 |

### 16.2 X72 — after an engine restart the AI agents' restored orders are orphans

On reconnecting, an agent forgets every tracked order (`Agent.on_reconnected`,
`ai_trader/agent.py:756` → `OrderBook.forget_all`). This relies on the
participant's `disconnect_behaviour: CANCEL_ALL` having cancelled them
(`ai_trader/swarm.py:141`, WP-AIS06). At an **engine** restart nothing cancels
them: the new engine never saw those sessions disconnect, and it restores
their orders (X62's restore, by design). pm-alf-gwy only closes the client
sessions ("so their clients log on again"). *(measured, wp21)* The engine
restored 8 119 orders, all but one gateway's (MM01) belonging to 267 AI
gateways. After the restart, by each order's last event:

| Outcome | Orders |
|---|---|
| Filled, untracked by the agent | 3 279 |
| Expired at the close | 2 191 |
| Cancelled for INSUFFICIENT_LIQUIDITY | 1 649 |
| Cancelled by the agent | 53 |

Positions stay right: a fill on an untracked order still moves the position
(`orders.py:168`). But until the close, the agent's live-order count, its
order budgets and its protection logic ignore those orders. An old
protective stop can rest beside a new one and both can fire. The swarm's
summary shows the drop: live orders per worker 2 586 → 1 254 across the
restart. wp20 had the same restart and presumably the same effect. (The
memory note that "gateways close sessions → CANCEL_ALL cancels AI orders"
was wrong for an engine restart.) ALF offers both remedies: `ORDERS` (list
the session's open orders, `alf_gwy/gateway.py:956`) and `KILL` (cancel them
all, `:944`). See D6.

### 16.3 Decisions (Johan, 2026-12-14: both as recommended)

| # | Question | Recommendation |
|---|---|---|
| D6 | X72: after a reconnect that follows an engine restart (ALF `SESSION_LOST … engine restarted`), should the agent cancel its orders (`KILL`, then forget, as today's model assumes), or adopt them (`ORDERS`, then track)? | **`KILL` then forget.** It keeps the agent's one model ("after a lost session I have no orders") true for both kinds of loss, it is a few lines, and the strategies re-place within seconds; protection comes back after `PROTECTION_INTERVAL` (5 s). Adopting would need ORDERS parsing and rebuilding OCO and purpose context the listing does not carry |
| D7 | Where do the soak tools live (`run.sh`, `analyze.py`, `halts.py`, `acklat.py`, the new verdict script)? Today they are copied into each run directory outside the repo | **`tools/soak/` in the repo**, next to the other benches, so they are versioned and reviewed with the code they measure |

### 16.4 Work packages

Order: MN16 (a fidelity defect), then the cheap observability items
MN17–MN18 and MN21, then MN19, MN20, MN22, MN23, MN24. Each test-first, with
log-ledger entries for any new WARNING, and the operator guide's metric
table updated for every new metric. MN16–MN22 change what the next soak can
see, so they should all be in the next soak's image.

| WP | What | Kind | Size |
|---|---|---|---|
| WP-MN16 | X72 per D6 | ai_trader | S |
| WP-MN17 | Engine restart summary as one WARNING | engine | S |
| WP-MN18 | Re-authentication summary after an engine restart | pm-alf-gwy, pm-balf-gwy | S |
| WP-MN19 | `swarm.feed_lag_ms`: how stale the agents' market view is | ai_trader swarm | M |
| WP-MN20 | Order round trip at the gateway (`gwy.order_ack_ms_p99`) | pm-alf-gwy, pm-balf-gwy | M |
| WP-MN21 | `clearing.feed_lag_ms` | pm-clearing | S |
| WP-MN22 | Forensics H6: restart recovery timeline | forensics | M |
| WP-MN23 | Soak tools in the repo + a verdict script + the soak protocol | tools, docs | M |
| WP-MN24 | Review passes: start/stop paths (L2) and forensics time sources (L3) | review | M |

**WP-MN16 — the agent cancels its orders after an engine restart (X72, D6).**
When the transport's reconnect follows a `SESSION_LOST` whose reason is the
engine restart (`ai_trader/transport.py:360`), the agent sends `KILL` on the
new session before trading and then forgets, as today. A session lost for
any other reason stays as it is (CANCEL_ALL already did it). Tests: a
reconnect after an engine-restart loss sends `KILL` before any new order
(fails today: no KILL); a reconnect after an ordinary loss sends none
(unchanged). Exit: next soak, the AI orders restored at the restart end
`CANCEL` with the kill reason within a second of the logon, and the swarm's
live-order count no longer halves.

**WP-MN17 — engine restart summary as one WARNING.** pm-engine ships only
WARNING and above to pm-log-srv, so `system.startup_recovery`'s figures
(`engine/main.py:2131`) reach operators only through the audit. Next to that
publication, when the engine restored anything (`run_seq` > 1 or a
checkpoint was read), log one WARNING: "restarted (run %d): restored %d
orders, discarded %d stale DAY and %d unconfigured, %d failed, rebuilt %d
quotes". A ledger entry explains each figure, and that a non-zero
"discarded" or "failed" is worth a look. Test: a restart from a checkpoint
logs the line with the published figures; a first start logs none.

**WP-MN18 — re-authentication summary after an engine restart.** At the
restart pm-alf-gwy logs "closing %d session(s)" (`alf_gwy/gateway.py:2278`;
BALF `:1652`), but nothing says when they are back. wp20's 3-minute lock-out
(X69) and wp21's one second both had to be pieced together from pm-clearing's
connects. Keep the closed gateway ids; when the last of them has logged on
again, log INFO "all %d sessions closed at the engine restart are back in
%.1f s". If any are still missing after 30 s, log one WARNING naming up to 10
ids and the count. Tests (ALF and BALF): every closed session back → one
INFO with the count; one missing at 30 s → the WARNING with its id; a
gateway that closed 0 sessions logs neither.

**WP-MN19 — `swarm.feed_lag_ms`.** The agents' market view had no
measure. §15.3 had to infer from collar refusals that it lags by p50 0.3 s
and p99 1.9 s. Each worker measures, as pm-stats does (`stats/main.py:2180`,
`ulid_millis` of the envelope against receipt), the age of the oldest market
message it handled since the last sample. Swarm workers are spawned processes
with no metric channel (`ai_trader/swarm.py:269`), so each slot gets a shared
`ctx.Value("d")` the worker raises and the supervisor reads and resets in
`metric_samples` (`:281`). It is published as `swarm.feed_lag_ms` labelled by
worker. Tests: a worker that handles a message minted 800 ms ago reports at
least 800 for that interval and 0 for the next quiet one; the supervisor
publishes one gauge per worker.

**WP-MN20 — order round trip at the gateway.** `engine.queue_ms_p99` covers
only the engine's queue. What a participant waits for, from its order
reaching the gateway to the ack leaving it, was measured once by the
one-off `acklat.py` (p99 up to 3.1 s at the open; lessons-learned T6). The
gateway mints the envelope of each order it forwards; the engine's ack
carries it as `cause` (audit lines: `cause=<msg id>`). On each ack, the
gateway records the ack's arrival time minus the time in the cause's ULID,
into a per-interval p99 and max. These are published as
`gwy.order_ack_ms_p99` and `gwy.order_ack_ms_max` through
`gateway_stats_samples`, next to `gwy.clients_max`. First step: confirm by
inspection that the gateway receives the ack's envelope `cause` (if not, keep
a bounded map msg id → send time). Tests: an ack whose cause was minted 120
ms earlier gives a p99 ≥ 120 that interval; an interval without acks
publishes 0. pm-monitor threshold: none yet; record the baseline from the
next soak first.

**WP-MN21 — `clearing.feed_lag_ms`.** pm-clearing stores `ingest_ts_ns −
ts_ns` per trade but publishes no lag, unlike pm-stats and pm-audit. wp21's
recorder lag rose (pm-stats max 2.9 s against 1.6 s in wp20) with no view of
clearing. Publish the age of the oldest trade received since the last sample,
as pm-stats does, in `metric_samples` (`clearing/main.py:476`). Test: a
trade 500 ms old gives ≥ 500 for its interval, then 0. Add it to
`analyze.py`'s gauge list.

**WP-MN22 — forensics H6: restart recovery timeline (INFO).** For every
engine start after the first in the audit, H6 lists these durations from the
previous start's last message:
- `system.startup`;
- `system.startup_recovery` (with its figures);
- the scheduler's catch-up to the current phase (the last `session.state`
  of the catch-up chain);
- the first order from a pre-restart gateway;
- all pre-restart gateways back (their first order or ack);
- the first continuous trade.

It also counts the `AUTH_REQUIRED` refusals in between. Test: a two-start
world gives each duration; a one-start world reports "no restart". Exit: run
on wp20 and wp21 data. Expected roughly 53 s and 6.8 s down, sessions back
in ~180 s and <1 s.

**WP-MN23 — soak tools in the repo, a verdict script, the protocol (D7).**
Move `run.sh`, `analyze.py`, `halts.py`, `acklat.py` and `thread_sampler.py`
to `tools/soak/`, parameterised (image, kills, duration) instead of edited
per run. New `tools/soak/verdict.py <run_dir> [--previous <run_dir>]` prints
the standard verdict, each item against the previous run:
- forensics summary;
- feed lags and engine p99;
- the restart timeline (or H6's, once it exists);
- AUTH_FAILED/AUTH_REQUIRED counts;
- collar refusals as a share of what was sent, by order type;
- the AI stop-summary reject totals;
- WARNING templates new since the previous run.

Prices are read as ticks everywhere, with a comment at each query. Write
the soak protocol into `tools/soak/README.md`:
- dedicated cores;
- host pre-flight;
- **one engine SIGTERM in continuous trading, after midnight, in every
  soak** (L1), alternating with a pm-market-sim or gateway kill;
- one change per soak;
- criteria written as ratios with their mechanism (L5).

Tests: `verdict.py` on a small fixture run dir (the forensics world) prints
every section without error.

**WP-MN24 — two review passes (L2, L3).** (a) Every service's `stop()`,
`close()` and engine-restart handler: what a peer sees in the last second
before a stop and the first after a start (final messages, beacons, queued
requests, timers and deadlines set once at start). (b) Every forensics check
that reads a recorder's own timestamp (`order_events.ts`, `ingest_ts_ns`,
`server_ts`, `counter_last.ts`), each confirmed as meaning storage time on
purpose or moved to the origin time (msg ULID, `ts_ns`). Findings go in this
section as X-numbers with their own WPs. This review is also the first step
of R2 (time model).

### 16.5 WP-MN16 (X72) — done 2026-12-14 (uncommitted)

pm-alf-gwy sends `SESSION_LOST` when the engine no longer holds a session
(`_drop_lost_session`): at an engine restart (`_handle_engine_restart`), and
when its probe finds a session the engine dropped
(`_handle_session_probe`). In the second case the engine's disconnect already
applied CANCEL_ALL, so the KILL below finds nothing; that is harmless.
(Corrected 2026-12-14 during WP-MN17: first written as "only at an engine
restart".) `AlfTransport` now
remembers that error on the session (`_Session.engine_restarted`, set in
`_to_event`). When that session is logged on again, `maintain` sends `KILL`
(new `alf_client.protocol.kill()`) as the new session's first command,
before it reports the session up. So the kill reaches the engine ahead of
any order the agent sends there. The agent still forgets its orders on
reconnect (`Agent.on_reconnected`, docstring updated). The engine's kill
switch only cancels: it does not block the gateway
(`Engine._handle_kill_switch`).

Tests (`test_ai_trader_alf_transport.py`, through a real pm-alf-gwy):
- After `system.startup_recovery`, each gateway's `risk.kill_switch` reaches
  the engine, and for AI001 before its next `order.new`. This failed first:
  no kill.
- A session lost any other way logs on again without a kill. This passed
  before and after.

Docs:
- Participant guide (part 4, 010 AI traders): the engine-restart exception
  to CANCEL_ALL.
- AI-traders book (150 running it for weeks): the restart row says the AI
  traders cancel their orders, and "GTC orders restored" is corrected to
  "resting orders restored", which has been true since X62.

`make _check` clean; full suite 17 636 passed, 2 skipped. Next soak's exit
check: the AI orders restored at the restart end `KILL_SWITCH` cancels
within about a second of the logons, and the swarm's live-order count no
longer halves across the restart.

### 16.6 WP-MN17 — done 2026-12-14 (uncommitted)

`Engine._restore_gtc` counts the DAY orders it restores and, just before
publishing `system.startup_recovery`, logs one summary of the same figures:
`engine start (run %d): restored %d resting order(s), %d of them DAY;
discarded %d stale DAY and %d unconfigured; %d failed; rebuilt %d quote(s),
restored %d combo(s)`.

**Deviation from §16.4:** it is a WARNING only when DAY orders came back or
anything was discarded or failed; otherwise INFO. §16.4 said to warn
whenever anything was restored, which would warn at every planned start that
brings back GTC orders, such as a classroom's morning start. A restored DAY
order is the sign of a stop inside a trading day: the close expires every
DAY order, so a start after a close restores none. The line is logged at
every start, so it reads "engine start", not "restarted".

Tests (`test_engine_restart_summary.py`, all three failed first, with no
line):
- a DAY and a GTC order restored → one WARNING with the exact figures;
- only a GTC order → INFO;
- an order of an unconfigured participant → WARNING with "1 unconfigured".

Log-ledger entry in `engine.yaml`. Operator guide: the persistence chapter's
startup steps gain step 4a.

Found on the way: §16.5's "SESSION_LOST only at an engine restart" was wrong,
since the session probe sends it too; corrected there and in the transport
comment, and MN16's behaviour stands.

`make _check` clean; full suite 17 639 passed, 2 skipped. Next soak's check:
one `engine start (run 2)` WARNING at the kill with wp21-like figures (8 119
restored, 0 discarded).

### 16.7 WP-MN18 — done 2026-12-14 (uncommitted)

A new shared module, `edumatcher/gateway_restart.py`, holds one class,
`RestartReturn`. pm-alf-gwy and pm-balf-gwy each keep one (labelled "ALF",
"BALF") and call it from three places:

| Call | ALF | BALF |
|---|---|---|
| `closed(ids, now)` | `_handle_engine_restart`, with the IDs of the sessions it closes | the same |
| `logged_on(id, now)` | an accepted logon (`_handle_gateway_auth`) | `_complete_logon` |
| `check(now)` | each housekeeping tick | the same |

What it logs:
- When the last closed ID has logged on again: INFO `"<label>: all %d
  session(s) closed at the engine restart are back in %.1f s"`.
- If any are still missing after 30 s: one WARNING `"<label>: %d of %d
  session(s) closed at the engine restart are not back after %.0f s: <up
  to 10 IDs> [and N more]"`, followed by the INFO once the last is back.
- A restart that closed nothing logs nothing.
- A second restart while still waiting starts the watch over.

Tests:
- `test_gateway_restart.py` (4): all back once, with the time; a straggler
  named once at 30 s, then the INFO; the list cut at 10; nothing for an empty
  restart.
- One gateway test each in `test_alf_gwy_gateway_unit.py` and
  `test_balf_gwy_sessions.py`: closed at a restart, logged on again, one
  INFO. Both failed first: no line.

The BALF test drives a real engine, so the test makes it forget GW01, as a
restarted engine would. Log-ledger entry in the new
`entries/gateway_restart.yaml`. Operator guide: the ALF `SESSION_LOST` row
and the BALF `LOGOUT` troubleshooting row name the two lines.

`make _check` clean; full suite 17 645 passed, 2 skipped. Next soak's check:
`ALF: all 300 session(s) closed at the engine restart are back in ~1 s`, and
no WARNING.

### 16.8 WP-MN21 — done 2026-12-14 (uncommitted)

pm-clearing publishes `clearing.feed_lag_ms`, measured as pm-stats measures
`stats.feed_lag_ms`. It is the age of the oldest engine message received
since the previous sample, from the time in its envelope's ULID; 0 when
idle; reset at each sample.

The receive loop now hands each message to a new `ClearingProcess.receive`,
which notes the lag and then handles it. `replay` (`pm-clearing-cli
rebuild`, which feeds the audit trail through) still calls
`_handle_message` directly, so days-old replayed messages are not counted
as lag.

Tests (`test_clearing_resilience.py`):
- The oldest of three received messages sets the gauge, which reads 0 at
  the next sample. This failed first: no such metric.
- A replayed day-old message leaves it at 0.

The metric catalogue (`EduMatcher-Operator-Dashboard.md`, pm-clearing rows)
gains the row. No threshold, as for MN20: the next soak gives the baseline.
`analyze.py` should list it; that happens in WP-MN23, when the soak tools
move into the repo.

`make _check` clean; full suite 17 647 passed, 2 skipped.

### 16.9 WP-MN19 — done 2026-12-14 (uncommitted)

pm-ai-swarm publishes `swarm.feed_lag_ms`, one gauge per worker (label: the
worker's name, e.g. `w1-AI001-AI100`).

How it is measured:
- Each supervisor slot holds a shared `ctx.Value("d")` (`_Slot.feed_lag`).
  It is passed to the spawned worker (`run_worker` → `Worker(feed_lag=…)`)
  and kept across that worker's restarts.
- The worker raises it once per drain of its market socket
  (`_drain_market` → `_note_feed_lag`), to the age of the drain's **first**
  message, from the time in its envelope's ULID. A socket queues oldest
  first, so that is the message that waited longest. Only one envelope is
  decoded and one lock taken per drain, not per message.
- `Supervisor.metric_samples` reads and resets each value under its lock.
- pm-ai-trader and tests build workers without the value, and measure
  nothing.

Tests:
- `test_ai_trader_worker.py`: a drain of messages minted 900, 300 and
  100 ms ago raises the value to ≥ 900; a later drain of a fresher one leaves
  it there.
- `test_ai_trader_swarm.py`: the supervisor publishes the value labelled
  with the worker's name, then 0. Both failed first: no such parameter or
  attribute.
- `test_monitor_startup.py`, which lists every supervisor metric, gains the
  gauge.

A scratch script confirmed the value crosses a real spawned process (the
tests replace `_spawn`). The metric catalogue gains the row. No threshold
until a soak gives the baseline. wp21's inferred view lag, p50 0.3 s and p99
1.9 s, is the number to compare against.

`make _check` clean; full suite 17 649 passed, 2 skipped.

### 16.10 WP-MN20 — done 2026-12-14 (uncommitted)

**First step, confirmed by inspection:**
- The gateways' pusher (`CausalPusher.send_multipart`,
  `messaging/bus.py:264`) mints a root envelope with a fresh ULID for every
  message it forwards.
- The engine's `order.ack` names that ULID as its cause. In wp21's audit,
  each ack's `cause=` is the order's own `msg=`.

So the round trip needs no table of sent orders: it is the ack's arrival
minus the time in its cause's ULID.

**What changed:**
- A new `AckLatency` in `health/samples.py`, next to
  `gateway_stats_samples`, which both gateways use. `note(topic, frames)`
  takes each engine event; only `PREFIX_ORDER_ACK` topics with a cause
  count. `samples()` gives `gwy.order_ack_ms_p99` (nearest rank, as
  `engine.queue_ms_p99`) and `gwy.order_ack_ms_max` for the interval, then
  starts afresh; both are 0 without acks.
- pm-alf-gwy and pm-balf-gwy call `note` in `_poll_engine_events` for the
  sessions they hold. Events for absent gateways are not decoded, as before.
  Both append the pair to `metric_samples`.

**What it measures:** from the gateway forwarding the order to its ack
arriving back. That is the engine's input queue, its handling and the way
back, but not the client's hop to the gateway or the gateway's parsing.

Tests:
- `test_gateway_ack_latency.py`: 98 acks at 10 ms, one at 300 and one at
  900 give p99 ≈ 300 and max ≈ 900, then 0; a fill and an ack without a
  cause do not count.
- One test each in `test_alf_gwy_gateway_unit.py` and
  `test_balf_gwy_sessions.py`: an ack for an order sent 150 ms ago, through
  the gateway's real receive loop, gives a max ≥ 150.
- All failed first: no such class.

Two existing checks changed:
- `test_gateway_metrics.py`, which lists ALF's metrics exactly, gains the
  pair.
- `test_msgen_literals.py` required the generated `PREFIX_ORDER_ACK`
  instead of a topic literal.

Metric catalogue row added. No threshold yet. Baseline to compare:
`acklat.py` measured p99 up to 3.1 s at the open before WP-HPL05/06.

`make _check` clean; full suite 17 653 passed, 2 skipped.

### 16.11 WP-MN22 — done 2026-12-14 (uncommitted)

New statistical check **H6** (`sim_forensics/checks/restarts.py`). It reads
the audit once and gives one row per engine start after the first:
- `down_s`: from the last audit line before the start;
- from the start: `recovery_s` (with `startup_recovery`'s figures),
  `caught_up_s` (the first `session.state` back in the phase the engine
  stopped in), `first_order_s`, `all_back_s` and `first_trade_s`;
- `gateways_active`, `gateways_back`, `missing` (up to 10 named) and
  `auth_required`.

Times are pm-audit's write times, documented as such. The forensics suite
now has 54 checks; a clean run reports 54/54.

**Design choice found on the data.** "Back" took two tries against
wp20/wp21's audits:
1. *An accepted logon* gave wp20 9.4 s. X69's phantom logons, accepted
   by the restarted engine while the participants stayed locked out, count
   as back.
2. *A first accepted order* gave wp21 42.6 s. Slow presets simply had not
   traded yet.

The rule kept: back at an accepted `system.gateway_auth`, **missing again at
a refused one**, and "all back" when the last of them was last accepted.

| Run | down | restored | in phase | all back | first trade | AUTH_REQUIRED |
|---|---|---|---|---|---|---|
| wp20 | 55.8 s | 8 216 | 1.1 s | **191.2 s** (X69) | 1.1 s | 144 |
| wp21 | 6.0 s | 8 119 | 1.0 s | **1.3 s** | 1.0 s | 196 |

`down_s` is counted from the last audit line before the start, not from
the SIGTERM, so it differs a little from §13/§15's 53 s and 6.8 s, which
were taken from the process logs.

Tests (`test_sim_forensics_restarts.py`, all failed first: no H6):
- a scripted restart gives the full row;
- a logon refused after an accepted one is not back (X69's shape);
- a participant never back is named;
- a run without a restart gives no rows.

`EXPLAIN` entry added; the forensics workplan's check table gains H6.

`make _check` clean; full suite 17 657 passed, 2 skipped.

### 16.12 WP-MN23 — done 2026-12-14 (uncommitted)

The soak tools are in `tools/soak/` (decision D7):

| File | Change |
|---|---|
| `build-image.sh` | **New.** Builds the image from a clean `git archive` of a commit (the repo's Dockerfile, target `ai-sim`, a wheel built from the export), tags `…:<version>-NAME` and labels it with the commit |
| `run.sh` | Parameterised: `--root`, `--image`, `--traders`, `--hours`, `--speed`, `--start`, `--kill` (repeatable); no edits per run. It records the image's commit label and the planned kills in `status` |
| `analyze.py` | Also lists `clearing.feed_lag_ms`, `swarm.feed_lag_ms` (all workers), `gwy.order_ack_ms_p99`/`_max` and `engine.queue_ms_p99` |
| `halts.py`, `acklat.py`, `thread_sampler.py` | Moved as they were |
| `verdict.py` | **New.** Prints the standard verdict, each figure beside the previous run's (details below) |
| `README.md` | The steps and the protocol: one change per soak, a restart in every soak, criteria as ratios with their mechanism, the host left alone, separate verdicts, every FAIL read before calling it, prices in ticks |

`verdict.py`'s seven sections:
1. forensics counts and every FAIL;
2. lags (p50/p99/max per process);
3. H6's restart rows;
4. AUTH_FAILED and AUTH_REQUIRED counts;
5. collar refusals as a share of orders sent, by order type (two audit
   passes, `--no-audit` skips them);
6. the AI stop summaries' orders by type and refusals by code;
7. WARNING templates new since the previous run, keyed by pm-log-srv's
   template id.

**Checked on real data.** wp21 against wp20, 80 s with the audit passes. It
reproduces §15's figures: collar STOP_LIMIT 650 of 27 706 (2.35 %) against
1 342 of 238 984; AUTH_FAILED 0 against 279. It also caught an error in
§15.3: the plain STOP counts there included TRAILING_STOP. Now corrected:
STOP/DAY 118 989 → 329 409. Two parsing slips found on the way were fixed:
- an OCO refusal's free text holds commas and brackets;
- templates must be matched by id, not by message.

`build-image.sh` was run once: it built `0.91.1-mn23check`, labelled with
HEAD; the image was then removed.

Tests (`test_soak_tools.py`), written after the code, which was checked on
the real runs as it was written:
- every section prints on a fixture run, alone and against a previous one,
  with the expected figures: TRAILING_STOP kept apart from STOP, an OCO
  refusal folded into its code, a new template found;
- `--no-audit` skips section 5;
- `run.sh` and `build-image.sh` parse, `run.sh --help` works and it refuses
  a call without `--image`.

`verdict.py` is clean under black, flake8, mypy and pyright (`tools/` is
outside the project's flake8 scope). `make _check` clean; full suite 17 660
passed, 2 skipped.

## 17. wp22 soak — planned 2026-12-14 21:45

| Item | Value |
|---|---|
| Image | `localhost/edumatcher-ai-sim:0.91.1-wp22` from commit `34021f5a6`, built by `tools/soak/build-image.sh wp22`. Contains everything through WP-MN23; this is the first soak with MN13–MN22 |
| Tools | `tools/soak/run.sh`, its first use (D7) |
| Run | 2026-12-14 22:50 → 2026-12-15 05:50 CET (7 h, 300 traders, `EM_SPEED=24`); forensics until about 06:40. Run root `~/soaks/wp22-runs`, timer `edumatcher-wp22-soak` |
| Phases | Continuous trading :51:39–:07:54 of each hour (the start minute is :50). The session of 23:51:39–00:07:54 crosses midnight |
| Kill 1 | `pm-engine` SIGTERM at **00:02**: after midnight, inside the session that began before it. This is wp20's hard case (X62) |
| Kill 2 | `pm-alf-gwy` SIGTERM at **02:57**, about 5 minutes into the 02:51:39 session. Not tried before in this campaign. Three hours after kill 1, so the two restarts' effects stay apart |
| Host | Full suite run before the start: 17 660 passed, 2 skipped. Load 0.2, 458 GB free. Overnight, nothing else running |

Why before midnight: the midnight fixes have not run live since wp20. MN06–MN09 were verified only by re-running wp20's forensics, and MN12 only in the daytime wp21. MN13–MN22 all touch restart paths. A run that starts after midnight would test no date change at all.

**Pass criteria.**

*Forensics and day boundary*
- Forensics **54/54** (H1–H6 INFO) *(miscounted, §18: 53 judged checks + 6 INFO)*, with 2 engine starts in the audit. B4, B6, C6 (MN14) and G3 pass across midnight.
- No `system.eod` at 00:02: pm-stats, pm-clearing and pm-index log no EOD then (MN12).

*Engine restart at 00:02*
- `system.startup_recovery`: 0 stale DAY orders discarded, 0 failed.
- One `engine start (run 2)` **WARNING** whose figures equal `startup_recovery`'s (MN17).
- H6: `missing` is empty and `all_back_s` ≤ 15 s; 0 `AUTH_FAILED … already connected`.
- pm-alf-gwy logs `ALF: all N session(s) closed at the engine restart are back in … s` with no WARNING (MN18).
- MN16: the restored AI orders end as `KILL_SWITCH` cancels within about 2 s of their gateway's logon. The swarm's live-order count does not halve across the restart (wp21: 2 586 → 1 254 per worker). *(Wrong criterion, §18.1: KILL-then-re-place empties it by design.)*
- pm-index: at most one "session status has not been received" WARNING, at least 3 s after the EOD it waits on (MN15). None at the final stop.

*Gateway restart at 02:57*
- The engine applies CANCEL_ALL to every AI session (C13 passes).
- pm-alf-gwy is back within about a minute (`EM_RESTART_DEAD`'s loop), and every AI session logs on again within about 70 s of that (agent backoff capped at 10 s).
- The agents send no `KILL`: no SESSION_LOST, since that error is only for an engine restart or the probe.

*Rates and baselines*
- STOP_LIMIT collar refusals ≤ 3 % of stop-limits sent (D5; wp21 2.35 %).
- **Baselines, no pass mark:** `swarm.feed_lag_ms` (wp21 inferred p50 0.3 s, p99 1.9 s), `gwy.order_ack_ms_p99`/`_max`, `clearing.feed_lag_ms`. Also `stats.feed_lag_ms` and `audit.feed_lag_ms` on an idle host, against wp21's daytime p99 1 199 / 458 ms.

Analysis: `poetry run python tools/soak/verdict.py ~/soaks/wp22-runs --previous <wp21 run root>`, then the soak skill's steps.

## 18. The wp22 soak — analysed 2026-12-15

| Item | Value |
|---|---|
| Image | `localhost/edumatcher-ai-sim:0.91.1-wp22`, commit `34021f5a6` (through WP-MN23; first soak of MN13–MN22) |
| Run | 2026-12-14 22:50:41 → 2026-12-15 05:50:53 CET, as planned in §17; forensics until 06:38:45 (exit 1) |
| Restarts | `pm-engine` SIGTERM 00:02:03.5, `system.startup` 00:02:27.6 (24.1 s; wp21 6.8 s; the difference is the minute-long restart loop, `deployment/docker/entrypoint.sh:254`). `pm-alf-gwy` SIGTERM 02:57:40.2, listening again 02:57:55.9 (15.7 s) |
| Health | Every process running at the end; no feed gaps; B7 and A5 pass (2 engine starts, 0 messages missing) |
| Forensics | **51 PASS, 2 FAIL** (C12 1, F2 7), 6 INFO. Both FAILs are oracle bugs (§18.2, §18.3) *(repro on the data)*. With them fixed: 53/53 judged checks |

The plan's "54/54" was miscounted: forensics has 59 checks, of which 53 are
judged and 6 (H1–H6) are INFO. A clean run is **53 PASS + 6 INFO**.

### 18.1 The pass criteria of §17

| Criterion | Result |
|---|---|
| Forensics clean across midnight; B4, B6, C6, G3 pass | B4, B6, C6 (MN14 confirmed live), G3 **pass**. 51/53: two oracle bugs, **not met as run**, met with X73 and X74 fixed |
| No `system.eod` at 00:02 (MN12) | **Met.** One `system.eod` in the audit, at the final stop (05:50:49). pm-stats, pm-clearing and pm-index logged no EOD at the kill |
| `startup_recovery`: 0 stale DAY discarded, 0 failed | **Met.** Restored 6 885 (6 768 DAY, the session's own), discarded 0, failed 0 |
| One `engine start (run 2)` WARNING with `startup_recovery`'s figures (MN17) | **Met.** "restored 6885 resting order(s), 6768 of them DAY; discarded 0 stale DAY and 0 unconfigured; 0 failed; rebuilt 153 quote(s), restored 2 combo(s)" |
| H6: `missing` empty, `all_back_s` ≤ 15 s; 0 `AUTH_FAILED` | **Met**: 299 of 299 back, last at **8.8 s** *(measured: each gateway's first accepted logon)*; 0 AUTH_FAILED. H6 prints 10 538 s, an oracle bug (X75) |
| pm-alf-gwy "all N session(s) … are back" with no WARNING (MN18) | **Met.** "ALF: all 278 session(s) closed at the engine restart are back in 3.8 s" (INFO) |
| MN16: restored AI orders end as KILL_SWITCH within about 2 s of logon; live orders do not halve | KILL **met** for 260 gateways: 278 KILLs, logon → KILL p50 334 ms, p99 493 ms, max 496 ms; 5 901 restored orders cancelled KILL_SWITCH. **Not met for 22 gateways** (X76). Live orders per worker fell 2 150 → 820 at +30 s and recovered to 1 750 by +3:30. **Not met as written**: the criterion was wrong, because KILL-then-re-place empties the book by design. The right measure is X76's: no restored order outlives its owner's logon untracked |
| pm-index: at most one "has not been received" WARNING, ≥ 3 s after its EOD; none at the final stop (MN15) | **0** "has not been received" WARNINGs. **Not met** at the final stop, though: one other WARNING, "could not request engine session status: Resource temporarily unavailable" (X79, Low) |
| Gateway kill: CANCEL_ALL for every AI session (C13) | **Met.** 300 `system.gateway_bye`, 7 891 GATEWAY_DISCONNECT cancels; C13 passes (disconnect CANCEL_ALL 602, kill_switch 278) |
| pm-alf-gwy back within about a minute; every AI session back within 70 s of that | **Met.** Listening after 15.7 s; 300 accepted logons from 02:57:56.0 to 02:58:06.1 (10.1 s) |
| No `KILL` from the agents after the gateway restart | **Met.** All 278 kill switches fall in the minute after the engine restart; none after 02:57 |
| STOP_LIMIT collar refusals ≤ 3 % | **Met.** 529 of 26 424, **2.00 %** (wp21 650 of 27 706, 2.35 %) |
| Baselines | See §18.9 |

### 18.2 X73 — F2 dates a book message by pm-audit's write time *(oracle)*

All 7 F2 samples are "open bid/ask" mismatches on 2026-12-15, and all 7 are
the same case: a `book.<SYM>` the engine stamped just before midnight and
pm-audit wrote just after it *(repro: every book message whose engine date
and audit date differ, 23:59:50–00:00:10)*:

| Symbol | Engine `ts_ns` (CET) | Audit line (CET) | Bid / ask |
|---|---|---|---|
| CDNS | 23:59:59.997 | 00:00:00.005 | 168.71 / 171.33 |
| JPM | 23:59:59.997 | 00:00:00.006 | 235.06 / 235.14 |
| HMC | 23:59:59.997 | 00:00:00.006 | 293.83 / 294.04 |
| PEP | 23:59:59.998 | 00:00:00.006 | 166.17 / 166.32 |
| CVS | 23:59:59.998 | 00:00:00.006 | 218.65 / 218.87 |
| ROKU | 23:59:59.999 | 00:00:00.006 | 277.72 / — |
| F | 23:59:59.999 | 00:00:00.007 | 244.63 / 244.69 |

pm-stats dates a book by its engine `ts_ns` (`stats/main.py:1806-1818`;
its comment gives the reason). The oracle dates it by the audit line's time
(`sim_forensics/checks/derived.py:259` `day(ln.ts)`, used at :341), so it
takes these 7 books as 2026-12-15's first. CVS's stored open is 218.87 /
218.94; the oracle's is 218.65 / 218.87, which is the book above. Same
family as X70: the oracle used a recorder's clock where the engine's is
there. **pm-stats is right.**

### 18.3 X74 — C12 judges an AUTH_REQUIRED cancel by the order's state *(oracle)*

The one C12 sample: AI019's restored SELL HUBB (`c27c9065…`) filled at
00:02:28.540, in the restart's catch-up opening auction. AI019's cancel
reached the engine at 00:02:28.625, before AI019 had logged on again.
*(Corrected during WP-MN24, §19.2: first written as "queued in pm-alf-gwy
while the engine was down". Its envelope ULID says pm-alf-gwy forwarded it
at 00:02:27.036, after the new engine had bound its socket and 0.55 s
before it announced itself.)* The engine refused it
AUTH_REQUIRED ("Gateway not connected: AI019"). C12 says ORDER_NOT_FOUND
applies.

The engine checks the gateway first (`Engine._gateway_status`,
`engine/main.py:964`), which is right: a participant that is not logged on
is told nothing about orders. C12's `_cancel_or_amend`
(`sim_forensics/checks/refusals.py:328`) leaves an unmodelled refusal
unjudged only when the order is live (`expected is None`). When the order is
gone, it judges AUTH_REQUIRED against ORDER_NOT_FOUND. The module docstring
itself says "a gateway not connected" is counted, not checked. **The engine is
right.** wp22's other 58 AUTH_REQUIRED cancels were of live orders, which
C12 leaves unjudged; wp21's C12 passed.

### 18.4 X75 — H6's `all_back_s` takes each gateway's last logon *(oracle)*

`_Restart.line` (`sim_forensics/checks/restarts.py:97`) overwrites
`back[gw]` at every accepted logon until the next engine start, and `row()`
reports `max(back)`. The gateway restart at 02:57 logged every session on
again, so H6 reports 10 538.5 s: 00:02:27.6 + 10 538.5 s = 02:58:06.1, the
last logon after the *gateway* restart. The real figure is **8.8 s**: the
time `missing` first became empty *(measured)*. The ALF gateway's own line
says 3.8 s for the 278 sessions it closed at the restart. The other 22 were
closed earlier (X76) and came back on the agents' backoff.

### 18.5 X76 — sessions closed while the engine is down get no KILL; their restored orders are orphans *(product: pm-alf-gwy and ai_trader)*

While the engine was down (24 s), pm-alf-gwy answered each forwarded order
with ENGINE_UNAVAILABLE (28 lines in the swarm's log). It counts that as a
client protocol error: `_forward` raises it as a `ValidationError`
(`alf_gwy/gateway.py:2568`), which goes through `_register_error`, and at
`max_errors_before_disconnect` (50) in the error window (`gateway.py:2630`)
the session is closed with MAX_ERRORS. 26 MAX_ERRORS lines; 22 sessions were
closed between 00:02:13.9 and 00:02:26.7, before the engine came back.
Reconnecting then, they ran into AUTH_TIMEOUT (24) until the engine was up.

Those 22 sessions were already closed when the restarted engine's
SESSION_LOST went out, so their agents never set `engine_restarted`
(`ai_trader/transport.py:440`). They sent no KILL (`transport.py:360`) and
forgot their orders on reconnect (`agent.py:765`): this is X72 again,
through a gap in MN16.

Their 375 restored orders ended *(measured, up to the 00:08:48 close)*:

| End | Orders |
|---|---|
| filled | 281 |
| cancelled at the owner's request | 57 |
| cancelled INSUFFICIENT_LIQUIDITY | 35 |
| expired (DAY) at the close | 1 |
| still live after the close (GTC) | 1 |

The other 260 gateways' KILLs ended 5 901 restored orders. The engine is
right throughout. The defect is two client-side assumptions:
- the gateway treats a server-side outage as the client's fault;
- the agent assumes that SESSION_LOST is the only sign of a restart.

wp21 did not show this, because its engine was down 6.8 s, too short to
reach 50 errors.

### 18.6 X77 — an engine restart applies a market-sim overnight move mid-session *(product: pm-market-sim; pre-existing)*

A restarted engine comes up CLOSED. pm-scheduler catches it up to the
schedule: PRE_OPEN 00:02:28.433, OPENING_AUCTION .472, CONTINUOUS .553. On
the CLOSED → PRE_OPEN transition, pm-market-sim applies `model.overnight()`
(`market_sim/main.py:229`), logging "overnight move applied" at 00:02:28.098.
That is an overnight's worth of value variance (`model.py:91`), applied in
the middle of a session. wp21 did the same at its restart (10:05:27.312Z), so
it was not seen until this run.

The catch-up opening auction then uncrosses the restored books before their
owners are back. 194 restored AI orders filled before their gateway's first
logon: 75 in the auction, 119 in the first seconds of CONTINUOUS (wp21: 44,
all in the auction). The agents re-read their positions on reconnect
(`ai_trader/worker.py:467`), so the fills are not lost to them.

### 18.7 Smaller findings

- **X78 (tools).** `verdict.py` reads only `v_samples_raw`
  (`tools/soak/verdict.py:108`). pm-monitor keeps a labelled series in
  `samples_1m` only (`monitor/store.py:17`), so the per-worker
  `swarm.feed_lag_ms` (MN19) is missing from the verdict. The skill's
  `data-sources.md` said the same thing wrongly; corrected with this
  analysis.
- **X79 (Low, pm-index).** At the final stop, the engine's `system.eod`
  makes pm-index ask at once for the session status (MN15,
  `index/main.py:635`). The engine is already gone, the send fails EAGAIN,
  and the first failure logs a WARNING (`index/main.py:738`). The
  3-second WARNING path is the one that should speak.
- **X80 (Low, logging).** The swarm logs "ALF error: CODE DETAIL" without
  the gateway id (`ai_trader/transport.py:438`). X76's 22 sessions could be
  named only through pm-alf-gwy's disconnect lines.

### 18.8 Correction to §15.3

§15.3 inferred from collar refusals that the agent's view lagged a median
0.3 s (p99 1.9 s). MN19 now measures the feed itself. A worker's market
messages are a median 10 ms old at worst within each minute, p99 about
50 ms, 190 ms at most (§18.9). The 0.3 s is therefore not feed lag. It is
the age of the price the agent decided on: its decision cadence plus the
order's round trip (`gwy.order_ack_ms_p99` p99 219 ms). The D5 criterion
stands. Its mechanism is "races between the agent's decision and the
engine's last trade", not a lagging feed.

### 18.9 Observations

| Measure | wp22 (overnight, idle host) | wp21 (daytime) |
|---|---|---|
| `stats.feed_lag_ms` p50 / p99 / max | 0 / 783 / 1 691 | 1 / 1 199 / 2 874 |
| `audit.feed_lag_ms` | 2 / 252 / 1 239 | 2 / 458 / 1 173 |
| `clearing.feed_lag_ms` (MN21, first) | 0 / 447 / 1 228 | — |
| `swarm.feed_lag_ms` per worker (MN19, first; from `samples_1m`, minute maxima) | p50 10–11, p99 47–54, max 67–190 | inferred 300 / 1 900 (§18.8) |
| `gwy.order_ack_ms_p99` pm-alf-gwy (MN20, first) | p99 219, max 430 | — |
| `gwy.order_ack_ms_max` pm-alf-gwy | p99 237, max 454 | — |
| `engine.queue_ms_p99` | 0 / 315 / 714 | 0 / 363 / 1 248 |
| `engine.handle_us_p99` | 0 / 2 953 / 16 091 | 0 / 2 966 / 15 468 |
| Breaker halts (L1/L2/L3); reopen no-cross | 2 751 (2 683/62/6); 28 of 2 743 (1.0 %) | 3 516 (3 429/85/2); 47 of 3 510 (1.3 %) |
| AUTH_REQUIRED after the restart | 184 | 196 |
| Refused INTERNAL_ERROR (AI summaries) | 3 166 | 901 |

- The recorder and engine lags fell on an idle host (stats p99 −35 %, audit
  −45 %). Not otherwise attributed.
- INTERNAL_ERROR is pm-alf-gwy's ENGINE_UNAVAILABLE as clients see it
  (`alf_gwy/protocol.py:54`). It scales with the down time: 3 166 in 24 s
  (132/s) against 901 in 6.8 s (132/s).
- 1 119 "cannot reach ALF gateway … Connection refused" WARNINGs in the
  15.7 s the gateway was down: about 3.7 per agent, the backoff working.
- Restored DAY orders (6 768) are the session's own, because the session
  started before midnight. X62's restore rule rightly discarded none.

### 18.10 Decisions (Johan, 2026-12-15: all three as recommended)

| # | Question | Recommendation |
|---|---|---|
| D8 | X76, agent: when should it send `KILL` on a reconnect? (a) After SESSION_LOST only (today). (b) Also after ENGINE_UNAVAILABLE, MAX_ERRORS or AUTH_TIMEOUT. (c) On every reconnect | **(c) every reconnect.** An agent cannot know what happened to the engine while it was away, and it forgets its orders on every reconnect anyway. After a gateway-side CANCEL_ALL the KILL finds nothing. Cost: one KILL per reconnect. It makes D6's model ("after a lost session I have no orders") true without guessing the cause. (b) would chase error codes |
| D9 | X76, gateway: should ENGINE_UNAVAILABLE count toward `max_errors_before_disconnect`? | **No.** It is the exchange's condition, not the client's error. A client that retries as the message asks should not be disconnected for it. The answer to each command stays as it is |
| D10 | X77: after an engine restart in a session, should the catch-up still run PRE_OPEN and an opening auction? | **Keep the auction; drop the overnight move.** A reopening auction after an outage is what exchanges do, and restored orders taking part is correct. The overnight move is the bug: pm-market-sim should apply it only at a close it saw (CLOSING_AUCTION → CLOSED), not at a CLOSED adopted from a restarted engine |

### 18.11 Work packages (proposed)

| WP | Fixes | Kind | Tests (fail today) |
|---|---|---|---|
| WP-MN25 | X73: F2 dates a book by its payload `ts_ns` in the session timezone, as pm-stats does | oracle | a book at 23:59:59.998 engine / 00:00:00.006 audit is the old day's; re-run `--check F2` on wp22 → 0 |
| WP-MN26 | X74: C12 leaves AUTH_REQUIRED and GATEWAY_NOT_CONFIGURED cancel/amend refusals unjudged, whatever the order's state | oracle | an AUTH_REQUIRED cancel of a filled order is unjudged; re-run `--check C12` on wp22 → 0 |
| WP-MN27 | X75: H6's `all_back_s` is when `missing` first empties; later logons do not move it (a refused one after that still names the gateway missing) | oracle | a second round of logons an hour later leaves `all_back_s`; wp22 → 8.8 s |
| WP-MN28 | X76 per D8 and D9: the agent KILLs on every reconnect; pm-alf-gwy does not count ENGINE_UNAVAILABLE toward MAX_ERRORS | ai_trader, alf_gwy | the transport sends KILL first after a reconnect without SESSION_LOST; 60 ENGINE_UNAVAILABLE answers in the window leave the session open; docs: participant guide (max errors), ai-traders book |
| WP-MN29 | X77 per D10: pm-market-sim applies the overnight move only after a close it saw | market_sim | CLOSED adopted at an engine restart, then PRE_OPEN, leaves the values; a CLOSING_AUCTION → CLOSED → PRE_OPEN still moves them |
| WP-MN30 | X78: `verdict.py` reads labelled series from `v_samples_1m` (minute maxima) and prints `swarm.feed_lag_ms` per worker | tools | the verdict test's metrics.db with a labelled 1-minute series prints it |
| WP-MN31 | X79 + X80: pm-index logs a failed status request at INFO and leaves the WARNING to the 3-second path; the swarm's "ALF error" line names the gateway | index, ai_trader | a failed send at a stop EOD logs no WARNING; the ALF error line carries `[AIxxx]` |

Order: MN25–MN27 first (oracle; each re-run with `--check` on wp22), then
MN28 and MN29, then MN30 and MN31. MN24 (the two review passes) follows.
**The next soak (wp23)** should again kill the engine for at least 50
ENGINE_UNAVAILABLE answers, about 25 s or longer, so MN28 is exercised. Its
criterion: every AI gateway sends a KILL within 2 s of its first logon after
the restart, and no restored order outlives its owner's logon untracked.

### 18.12 WP-MN25 (X73) — done 2026-12-15 (uncommitted)

**Outcome.** F2 now dates each `book.<SYM>` by its engine `ts_ns` in the
session timezone, as pm-stats does, when it picks a day's first bid and
ask (`sim_forensics/checks/derived.py`, `_Market._book`). The date comes
from a new `_Market.day_ns` (cached per hour, like `day`). `ts_ns` is read
from the line's text by `_ts_ns`, so no book is parsed only for its date
(3.4 M books in wp22).

- Test first: `test_f2_dates_a_book_by_the_engines_clock_not_the_audits`
  (`tests/test_sim_forensics_market.py`). A book stamped 23:59:59.998 local
  and written 00:00:00.006 was taken as the next day's open, and the test
  failed with "open bid/ask" on 2026-06-16. It now passes.
- Re-run on the data, `--check F2` only: wp22 **7 → 0** (143.6 s); wp21
  still passes (138.4 s).
- Unchanged: the close bid/ask is still dated by `system.eod`'s audit line.
  An EOD comes at a close or a stop, not on the stroke of midnight, so this
  is only noted here, not fixed.
- `make _check` clean; full suite 17 661 passed, 2 skipped.

### 18.13 WP-MN26 (X74) — done 2026-12-15 (uncommitted)

**Outcome.** C12 leaves a cancel or amend refused AUTH_REQUIRED or
GATEWAY_NOT_CONFIGURED unjudged, whatever the order's state, and counts it
under "not judged here". Before, that happened only while the order was
live. The engine decides both refusals in `Engine._gateway_status` before it
looks the order up (`engine/main.py:7654` then `:7713` for a cancel, `:7767`
then `:7803` for an amend). Whether the gateway was logged on is not
modelled. The change is `_GATEWAY_CODES` and one condition in
`_cancel_or_amend` (`sim_forensics/checks/refusals.py`).

- Test first:
  `test_c12_leaves_a_logged_off_gateways_cancel_unjudged_whatever_the_order`
  (`tests/test_sim_forensics_refusals.py`). An AUTH_REQUIRED cancel of a
  cancelled order, and a GATEWAY_NOT_CONFIGURED cancel of an unknown one,
  were flagged as 2 violations. Now there are 0, each counted.
- Re-run on wp22, `--check C12` only: **1 → 0** (510 s). "order.cancel
  AUTH_REQUIRED" unjudged went from 58 to 59: the AI019 cancel of §18.3.
- `make _check` clean; full suite 17 662 passed, 2 skipped.

### 18.14 WP-MN27 (X75) — done 2026-12-15 (uncommitted)

**Outcome.** H6's `all_back_s` is now the time `missing` *last* became
empty (`_Restart.all_back`, `sim_forensics/checks/restarts.py`):

- an accepted logon counts only for a gateway that is missing;
- a refused logon makes the gateway missing again and clears the time;
- a gateway already back logging on again, as after the 02:57 gateway
  restart, moves nothing.

The plan's wording, "when `missing` first empties", would have broken X69's
case. There a phantom logon is accepted, refused, then accepted again; the
existing test keeps it at 2.0 s. The per-gateway `back` dict is gone; the
module docstring says the new rule.

- Test first: `test_logons_after_every_gateway_is_back_leave_all_back_s`
  (`tests/test_sim_forensics_restarts.py`). Logons an hour later gave
  3 575 s; they now leave 2.0 s. The 4 earlier H6 tests pass unchanged.
- Re-run, `--check H6` only:
  - wp22: **10 538.5 s → 8.777 s**, 299 of 299 back (§18.4 measured 8.8 s);
  - wp21: unchanged, 1.266 s, 286 of 286.
- `make _check` clean; full suite 17 663 passed, 2 skipped.

### 18.15 WP-MN28 (X76, D8, D9) — done 2026-12-15 (uncommitted)

**Outcome.**
- **Agent (D8).** `AlfTransport.maintain` sends `KILL` as the first command
  on *every* restored session, before it reports the session up
  (`ai_trader/transport.py`). MN16's `_Session.engine_restarted` flag and its
  setting on SESSION_LOST are gone. A session the gateway closed while the
  engine was down now cancels its restored orders too. After a CANCEL_ALL
  the KILL finds nothing. `Agent.on_reconnected`'s docstring is updated.
- **Gateway (D9).** `AlfGateway._register_error` still answers and counts
  ENGINE_UNAVAILABLE (`errors_total`, the reject report). It no longer adds
  it to the session's error window, so it never leads to MAX_ERRORS
  (`alf_gwy/gateway.py`). pm-balf-gwy already worked this way
  (`balf_gwy/gateway.py:922`).

Tests first, each failing before the change:
- `test_any_reconnect_sends_kill_first` (`tests/test_ai_trader_alf_transport.py`,
  through a real pm-alf-gwy). It replaces MN16's
  `test_an_ordinary_reconnect_sends_no_kill`, whose premise D8 reversed. A
  reconnect without SESSION_LOST sent no kill; now each gateway's
  `risk.kill_switch` reaches the engine. MN16's engine-restart test (KILL
  before the next `order.new`) passes unchanged.
- `TestEngineUnavailable::test_engine_unavailable_answers_do_not_count_toward_max_errors`
  (`tests/test_alf_gwy_robustness.py`). With the limit at 3, five
  ENGINE_UNAVAILABLE answers gave MAX_ERRORS on the third; now there are
  five answers and the session stays open.

Docs:
- Participant guide (part 4, 010 AI traders): KILL after every reconnect,
  and why.
- AI-traders book (150): the restart row.
- Operator guide (ALF gateway, error escalation) and reference manual (ALF
  limits, step 5): ENGINE_UNAVAILABLE does not count.

`make _check` clean; `pm-log-cli ledger check` OK; full suite 17 664
passed, 2 skipped. A live check is wp23's criterion (§18.11).

### 18.16 WP-MN29 (X77, D10) — done 2026-12-15 (uncommitted)

**Outcome.** No message marks the scheduler's catch-up, so pm-market-sim
infers it.
- `MarketSim.engine_restarted(now)`, called on `system.startup_recovery`,
  records the restart time when the market was open (any phase but CLOSED).
  It replaces `session = None`.
- When the market next leaves CLOSED within `CATCH_UP_SEC` (60 s) of such a
  restart, the overnight move is skipped. The log says "no overnight move:
  catching up after an engine restart". wp22's catch-up left CLOSED 0.3 s
  after the restart (§18.6).
- The overnight move still applies:
  - after a real close;
  - after a restart while CLOSED;
  - after a restart that leaves the engine CLOSED until the next open (in
    the closing auction after its end was due).

The catch-up auction itself is unchanged (D10).

The plan named the rule "only after a close it saw". That is not enough,
because pm-market-sim restarting during the night sees no close either, and
it must still move at the open. Hence the narrower rule.

Tests (`tests/test_market_sim_main.py`):
- `test_an_engine_restart_while_open_makes_no_overnight_move`. It failed
  first, on the missing method; the behaviour it replaces is wp22's measured
  move. It also checks that the next real close still moves the values.
- `test_an_engine_restart_while_closed_keeps_the_overnight_move`.
- `test_a_restart_left_closed_until_the_next_day_keeps_its_overnight_move`.

Docs: operator guide (market, 090 market model), the overnight-move bullet.
`make _check` clean; `pm-log-cli ledger check` OK (the new line is INFO);
full suite 17 667 passed, 2 skipped. A live check: wp23's restart logs the
new line and no "overnight move applied" at the restart.

### 18.17 WP-MN30 (X78) — done 2026-12-15 (uncommitted)

**Outcome.** `verdict.py`'s section 2 reads each lag's labelled series from
`v_samples_1m`, one row per process and label. The values are the minute
maxima, and the row says "(minute maxima)". Unlabelled series still come
from `v_samples_raw` (`tools/soak/verdict.py`, `lags`).

- Test first:
  `test_the_verdict_reads_a_labelled_lag_from_the_minute_table`
  (`tests/test_soak_tools.py`). With a `swarm.feed_lag_ms` series labelled
  `w1-AI001-AI100` in `samples_1m`, the line was missing; now it prints
  "p50 11 p99 50 max 50".
- On wp22 the verdict now prints the three workers: p50 10–11, p99 47–54,
  max 104 / 190 / 67. Those are §18.9's hand-measured figures.
- `make _check` clean; full suite 17 668 passed, 2 skipped. (A `black` run
  over `tools/soak` also reformatted four other scripts; that was reverted,
  as outside this WP.)

### 18.18 WP-MN31 (X79, X80) — done 2026-12-15 (uncommitted)

**Outcome.**
- **X79, pm-index.** A session-status request the engine cannot take
  (`zmq.Again`) is logged at DEBUG, and it no longer sets the
  warning-logged flag (`IndexProcess._request_session_status`,
  `index/main.py`). The one WARNING is `_ask_session_status`'s, after 3 s
  without an answer (MN15). Before, the failed send's own WARNING also used
  up that flag. The `could not request engine session status` ledger entry is
  removed (`log_ledger/entries/index.yaml`).
- **X80, swarm.** An untagged ALF error names its gateway:
  `[AI055] ALF error: MAX_ERRORS …` (`ai_trader/transport.py`, `_to_event`).
  The ledger entry's template and explanation are updated
  (`log_ledger/entries/ai_trader.yaml`).

Tests first, each failing before the change:
- `test_a_request_the_stopping_engine_cannot_take_leaves_the_warning_to_its_deadline`
  (`tests/test_index_session_day.py`). The failed send logged the WARNING at
  once; now nothing is logged at once, and one "has not been received"
  WARNING after 3 s.
- `test_an_untagged_alf_error_names_the_gateway`
  (`tests/test_ai_trader_alf_transport.py`).
- `tests/test_ai_trader_agent.py`'s `_refusal` helper passed `None` as the
  session. It now passes a real `_Session`, because `_to_event` reads its
  gateway id.

`make _check` clean; `pm-log-cli ledger check` OK; full suite 17 670 passed,
2 skipped. **All of §18's work packages are done** (MN25–MN31). Left:
- MN24, the two review passes;
- wp23, with the live checks named in §18.11, §18.15 and §18.16.

## 19. WP-MN24 — review of start/stop paths (L2) and forensics time sources (L3), 2026-12-15

Scope as §16.4 set it:
- (a) what peers see in the last second before an engine stop and the first
  after a start: final messages, start broadcasts, queued requests,
  deadlines set once;
- (b) every forensics check that reads a recorder's own timestamp.

Method:
- read the code paths named below;
- three scratch repros (ZMQ sockets alone, then a real `pm-engine` restarted
  under a subscriber);
- the wp22 audit for the timing at 300-symbol scale.

Nothing in `src/` changed.

### 19.1 X81 — the engine's start broadcasts race its subscribers' reconnect *(engine; Medium)*

The engine binds its PUB in `__init__` (`engine/main.py:930`) and sleeps
50 ms (`:940`). `run()` then publishes `system.startup` (`_announce_startup`,
`:1800`) and, after the restore, `system.startup_recovery` (`:2159`), once
each. A subscriber connected to the old engine rejoins on ZMQ's reconnect
timer (`RECONNECT_IVL` 100 ms, no maximum; `messaging/bus.py:411`, which
sets neither).

*(repro)*
- **Sockets alone**, 40 restarts of a bound PUB under a connected SUB:
  rejoined after min 2 ms, median 76 ms, max 168 ms. A message sent 50 ms
  after the bind is lost by 27 of 40; 100 ms, 12 of 40; 150 ms, 2 of 40.
- **Real `pm-engine`** (empty data dir, so a small book), stopped with SIGTERM
  and started again 1 s later, 10 times under a subscriber to both topics:
  **both broadcasts were missed in 6 of 10 restarts**.
- **At 300-symbol scale** (wp22) they were heard. The restarted engine had
  bound its PULL at least 0.9 s before `system.startup`: 160 commands that
  pm-alf-gwy minted in that window were handled by the new engine. Its
  restore then took 0.41 s more *(by pm-audit's write times; 0.228 s by the engine's message ids, measured with MN34's H6, §19.9)*. The exposure is therefore the small books
  of training, the quick start and the participant guide's exercises.

What a listener does when it misses them *(inspection)*:

| Listener | Its only trigger | Fallback | Missed broadcast means |
|---|---|---|---|
| pm-scheduler | `system.startup` in `_watch_engine` (`scheduler/main.py:982-1000`) | an *unconfirmed* next transition | a restart mid-session leaves the market CLOSED until the next scheduled transition (the close) |
| pm-balf-gwy | `system.startup_recovery` (`balf_gwy/gateway.py:1443`) | none | sessions stay open at the gateway; the engine refuses each of their commands AUTH_REQUIRED until the client reconnects |
| pm-api-gwy | `system.startup_recovery` (`api_gateway/engine_client.py:725`) | none: `_authenticated` shrinks only there and on `gateway_bye` (`:745`); the engine drops heartbeats of unknown sessions silently (`engine/main.py:4955`) | every API participant refused AUTH_REQUIRED for the rest of the process's life (P4 again) |
| pm-alf-gwy | `system.startup_recovery` | session probe every 5 s (`alf_gwy/gateway.py:159`) | sessions closed within 5 s |
| pm-md-gwy | — | session state asked every 2 s (`md_gateway/gateway.py:98-102`) | none |
| pm-market-sim, swarm worker | `system.startup_recovery` | the next `session.state`; the agents' reconnect | the re-read is late; MN29's catch-up rule does not fire, and the catch-up then looks like a plain CONTINUOUS → PRE_OPEN, which applies no overnight move either |
| pm-audit (forensics) | records `system.startup` | none | forensics sees one run where there were two. Not judged here what that does to A5, G1–G3, H6 and C14 |

### 19.2 X82 — several forensics checks time an event by pm-audit's write time *(oracle; Low)*

The audit reader drops each line's envelope. `audit/rawlines.py:46` `Line`
keeps `ts` (pm-audit's write time) but not `msg`, the ULID the engine minted
when it published. A message without `ts_ns` (`circuit_breaker.resume`,
`system.eod`, `system.startup`, `system.book_checkpoint`, gateway auth; per
`spec/messages/*.yaml`) is therefore timed by the recorder. wp22's
`audit.feed_lag_ms` was p99 252 ms, max 1 239 ms.

| Check | Uses the write time for | Effect |
|---|---|---|
| D12 (`checks/breakers.py:335`) | a reopen's time against the call's end (`:290`), an extension against its rung (`:273`), the restart seed (`:146`) | lenient: an engine reopening early by less than the audit lag passes |
| G3 (`checks/persistence.py:146`) | the session date of a checkpoint round | X73's case: a close written across midnight is matched to the wrong `eod/<date>` |
| F2 (`checks/derived.py`, `daily_bid_ask`) | the date of `system.eod`'s close bid/ask | the same, for a close written across midnight (noted in §18.12) |
| H6 (`checks/restarts.py:157`) | `down_s`, `recovery_s`, `all_back_s` | INFO figures blurred by the lag at a restart |
| H1 (`checks/ops.py:100-101`) | a sample's time from `stats.order_events.ts` | storage time (X70) for INFO timing |

Recorder times read **on purpose**, left as they are:
- B6: `counter_last.ts` and `daily_totals`, pm-monitor's own booking (B6
  accepted 2026-12-12);
- `clearing.trades_settled` against `ingest_ts_ns` (pm-clearing counts what
  it ingested);
- B1 `_horizons` (`checks/bookkeeping.py:58`): retention by
  `order_events.ts`, lenient, and only with pruning;
- F2's snapshot windows: pm-stats' receipt lag is modelled;
- `trade_log.ts`: the engine's stamp truncated (`checks/trades.py:20`).

### 19.3 X83 — the stop's book checkpoints are called "EOD" *(engine; Low, readability)*

`Engine._shutdown` publishes `system.book_checkpoint` rounds with
`reason: EOD` (`engine/main.py:8236`) at every stop. Since MN12, a stop in
an open session sends no `system.eod`, yet its checkpoints still say EOD in
phase CONTINUOUS. That is what wp22 showed at 00:02:03 (HUBB, §18.3).
Readers know the value means "shutdown":
- `audit/replay/rerun.py:170` `_SHUTDOWN_CHECKPOINT = "EOD"`;
- G3's docstring;
- the spec's `motivation` ("and at shutdown", `spec/messages/system.yaml:920`).

### 19.4 Checked, no finding

- **Stop flushing.** `pub_sock.close()` uses the default infinite linger
  (`messaging/bus.py`: no LINGER set), so the final checkpoints and `system.eod`
  are sent. The final beacon is MN10/MN13.
- **Commands around a restart.** In wp22, 160 commands (91 new, 59 cancel,
  10 amend) reached the new engine before its `system.startup`. They were
  minted 0.0–0.9 s before it (median 0.5 s), after its socket was bound;
  none was from the dead engine's time. The engine refused those of sessions
  not yet logged on, AUTH_REQUIRED, which is right (H6's 184).
- **Deadlines set once at start**, the pattern of X71. Read:
  - pm-index's status deadlines (MN15/MN31);
  - pm-md-gwy's 2 s session query;
  - pm-alf-gwy's probe and heartbeat (`gateway.py:2232`);
  - the swarm worker's loop timers (`ai_trader/worker.py:376-635`, each
    re-armed on use);
  - pm-audit's archive retry (`audit/main.py:532`).

  None is armed only at start.

### 19.5 Decisions (Johan, 2026-12-15: both as recommended)

| # | Question | Recommendation |
|---|---|---|
| D11 | X81: how should a restart reach every listener? (a) The engine waits after binding until subscribers are back before announcing (e.g. 300 ms, above the 168 ms measured). (b) Listeners that hold sessions also poll, as pm-alf-gwy does: BALF and api-gwy probe the engine's sessions; the scheduler asks the engine's state while it waits. (c) Both | **(c).** (a) is one line and closes the race for every listener, pm-audit included. It cannot be a guarantee: a loaded host can be slower. (b) is pm-alf-gwy's proven probe, applied where a lost session costs the most. Repeating the broadcasts instead would put duplicate run starts in the audit |
| D12 | X83: rename the shutdown checkpoint's reason EOD → SHUTDOWN? | **Yes**: a spec enum value, the engine, `rerun.py`, G3, and the docs that name it. No compatibility shim (old audits keep EOD; the audit GUI shows the value it reads) |

### 19.6 Work packages (proposed)

| WP | Fixes | Kind | Tests (fail today) |
|---|---|---|---|
| WP-MN32 | X81 (a), per D11: the engine announces its start no sooner than a grace after binding | engine | the real-engine restart test (as the repro) hears `system.startup` and `system.startup_recovery` 10 of 10 |
| WP-MN33 | X81 (b), per D11: pm-balf-gwy and pm-api-gwy probe the engine's sessions (pm-alf-gwy's `system.gateways` query) and drop the lost ones; pm-scheduler asks the engine's state during long waits | balf_gwy, api_gateway, scheduler | each, with `system.startup_recovery` withheld: BALF closes the session, api-gwy re-authenticates, the scheduler catches up within its poll interval |
| WP-MN34 | X82: `Line` keeps the envelope's `msg`; D12, G3, F2's close and H6 time messages without `ts_ns` by it; H1 by the order event's `msg_id` | oracle | a reopen 100 ms before the call's end but written 200 ms after it is flagged; a close checkpoint stamped 23:59:59.9 and written 00:00:00.1 is matched to its own day |
| WP-MN35 | X83 per D12: reason SHUTDOWN | engine, spec, audit replay, forensics | a stop's checkpoints say SHUTDOWN; G3 and the replay read it |

Order: MN32 and MN33 first, since they matter for training set-ups; then
MN34; MN35 last. The wp23 soak runs after MN32–MN34. A small-book restart
check, the real-engine repro, belongs in MN32's tests rather than in a soak.

### 19.7 WP-MN32 (X81, part (a) of D11) — done 2026-12-15 (uncommitted)

D11 stays open on part (b) (MN33). Johan's "start mn32" took part (a), the
engine's wait.

**Outcome.**
- `Engine.__init__` no longer sleeps 50 ms after binding. It records
  `_pub_bound_at` instead.
- `_announce_startup` sleeps until `START_ANNOUNCE_GRACE_SEC` (0.3 s) has
  passed since then, and only if it has not yet.
- `system.startup` comes first and the restore's `system.startup_recovery`
  after it, so both are covered (`engine/main.py`).
- At 300-symbol scale the engine was bound at least 0.9 s before announcing
  (§19.4). It now waits nothing there; a small book waits about 0.25 s.

Tests first, each failing before the change:
- `tests/test_engine_start_announce.py`. An announcement 50 ms after the
  bind sleeps out the rest of the grace; one 0.9 s after does not wait. It
  failed on the missing `_pub_bound_at`.
- `tests/test_engine_start_announce_e2e.py` (`-m e2e`, fixed engine ports).
  Real pm-engine processes on an empty data dir are restarted 8 times under
  a connected subscriber, which must hear both announcements each time.
  Before the change, **4 of 8** restarts were unheard. After it, 8 of 8 in
  three runs (15 s each).

Docs: architecture book (015 message architecture, restart rule 2).
`make _check` clean; full suite 17 672 passed, 2 skipped (151.9 s, in the
usual range: `make_engine` already no-ops the engine module's sleep).

### 19.8 WP-MN33 (X81, part (b) of D11) — done 2026-12-15 (uncommitted)

**Outcome.** The three listeners without a fallback get one, each modelled
on pm-alf-gwy's probe.

- **pm-balf-gwy** (`balf_gwy/gateway.py`):
  - every 5 s in housekeeping, `_probe_engine_sessions_if_due` sends
    `system.gateways_request` under `BALF-PROBE-n`, while any session is
    logged on;
  - `_handle_session_probe` closes the sessions logged on before the probe
    that the engine does not hold, with a WARNING naming them;
  - the per-session close (LOGOUT, no disconnect to the engine, MN11's
    unanswered-logon case) moved out of `_handle_engine_restart` into
    `_drop_lost_session`, which both use;
  - new `ClientSession.authenticated_at`;
  - the probe's reply prefix is subscribed.
- **pm-api-gwy** (`api_gateway/engine_client.py`, `main.py`):
  - `EngineClient.probe_sessions()`, run every 5 s by a new task beside the
    heartbeats, asks under a per-process prefix,
    `API-PROBE-<random>-n`, because pm-api-gwy runs one process per
    listener;
  - the reply removes from `_authenticated` the ids authenticated before
    the probe (new `_authenticated_at`) that the engine does not hold, with
    a WARNING;
  - their next request re-authenticates, as after a heard restart (P4).
- **pm-scheduler** (`scheduler/main.py`):
  - while it waits, `_watch_engine` asks the engine's state every
    `STATE_POLL_SEC` (5 s), under its own id `SCHEDULER-WATCH`, so a reply
    never answers `_query_engine_status`'s query;
  - a CLOSED reply while the last state seen was another is a restart, and
    the existing replan brings the market back;
  - the poll is read in the same loop as `session.state`, with no drain, so
    an operator's announced close is seen first and left alone;
  - the new reply topic is subscribed explicitly.

Tests first, each failing before the change:
- BALF (`tests/test_balf_gwy_k11_k12.py`): a session the engine no longer
  holds is dropped by the probe (LOGOUT, no disconnect, out of the active
  map); a held one survives.
- api-gwy (`tests/test_api_gateway_k13_k15.py`): an id the engine lost is
  forgotten; an id authenticated after the probe left is kept; two
  processes probe under different ids.
- Scheduler (`tests/test_scheduler_closed_loop.py`):
  - a silent restart at 15:51 is caught by the watch. The market is
    CONTINUOUS again by 15:5x; it was caught only at 16:00–16:01 before,
    which was the assertion's failure;
  - an operator's early close, with the poll asking every chunk, is still
    left alone (new; it passed, as intended).
- Updated: `test_gateway_k16_k17.py`'s exact list of BALF subscriptions
  gains the probe prefix.

Ledger: one entry each for the BALF and api-gwy WARNINGs.

Docs:
- operator guide: BALF's LOGOUT row, api-gwy's "Stopping and restarting",
  and the scheduler's three ways of noticing a restart;
- architecture book: 015 restart rule 2, and 010's engine-restart row.

`make _check` clean; `pm-log-cli ledger check` OK; full suite 17 679 passed,
2 skipped.

### 19.9 WP-MN34 (X82) — done 2026-12-15 (uncommitted)

**Outcome.**
- **The reader.** `audit.rawlines.Line` keeps the envelope's `msg`.
  `origin_ns(ln)` gives when the message was published: its ULID's time.
  It falls back to the write time when the id is not a ULID, or lies more
  than 60 s from the write time; that covers hand-made ids in tests and a
  skewed gateway host. `ulid_ns` moved there from `checks/ops.py`, decoded
  through `str.translate` + `int(…, 32)` (1.6 µs a line against 0.8 µs for
  the write time alone).
- **The checks.**
  - D12 times every line it reads by `origin_ns`; its unused `_ns` is
    removed.
  - G3 dates checkpoint rounds by it.
  - F2 dates `system.eod`'s close by it (`eod_ns`; MN25 had left this).
  - H6 uses it for everything but `order.new`. A command's id is its
    gateway's, minted before the engine took it, so `first_order_s` keeps
    the write time.
  - H1 times an order by its first event's `msg_id` (storage `ts` only as
    the fallback).

Tests first, each failing before the change:
- `test_audit_rawlines.py`: the id and its time; a hand-made id and a
  missing one fall back to the write time.
- D12: a reopen minted 100 ms before the call's end but written 200 ms
  after it was passed; now it is flagged.
- G3: a close checkpointed at 23:59:59.9 local and written at 00:00:00.1
  was not found ("0 with their close"); now its day holds it.
- F2: such an EOD's close bid/ask were checked against the next day and
  failed; now they pass.
- H6: a `system.startup` written 1 s late gave `down_s` 7.0; now 6.0.
- H1: an order whose row was stored 45 s late was not near the ops event
  10 s before its `msg_id`; now it is.

Re-run on wp22, the five checks only (`--jobs 4`, 3 min):
- D12, G3 and F2 PASS;
- H1 INFO 0;
- H6: `down_s` 24.102, `recovery_s` **0.228** (0.411 by the write times),
  `caught_up_s` 0.844 (0.968), `all_back_s` 8.781 (8.777),
  `first_trade_s` 0.817 (0.941).

H6 alone takes 82 s on wp22 (60 s before): ~22 s more in a 50-minute
forensics run.

`make _check` clean; full suite 17 687 passed, 2 skipped.

### 19.10 WP-MN35 (X83, D12) — done 2026-12-15 (uncommitted)

**Outcome.** The book checkpoints a stop publishes now carry
`reason: SHUTDOWN`, not `EOD`. That holds also where the stop is in an open
session and no end of day is sent (MN12).
- **Spec.** `system.book_checkpoint.reason` is now
  `[STARTUP, PHASE, SHUTDOWN]` (`spec/messages/system.yaml`). `make msgen`
  regenerated `models/generated/system.py`, `rest/system.py` and the message
  reference page.
- **Engine.** `Engine._shutdown` publishes `_publish_checkpoints("SHUTDOWN")`.
- **Readers:**
  - `audit/replay/rerun.py` `_SHUTDOWN_CHECKPOINT` and its docstrings;
  - `audit/service/debrief.py` (`SHUTDOWN`, and its "not finished" text:
    "a shutdown after the last start");
  - the replay lexicon ("SHUTDOWN": "at shutdown");
  - G3's docstring and pm-audit's stop-drain docstring.

No compatibility path (D12): an audit written before this keeps `EOD`.

Tests:
- `test_negative_engine_state.py`'s stop tests count SHUTDOWN checkpoints.
  They failed first, three of them.
- The debrief fixture says SHUTDOWN. It failed first, as the reader did not
  know it.
- Updated to the new value: G3's torn-round fixture
  (`test_eod_archive.py`) and two direct `_publish_checkpoints` calls in
  `test_sim_forensics_checkpoints.py`. Those four tests failed on the
  now-invalid EOD.

Docs:
- reference manual (processes, the engine's shutdown steps): step 3's
  reason. Step 4 also said every stop sends `system.eod`, which MN12 changed;
  corrected.
- operator guide (audit replay, `final book`).

`make _check` clean; full suite 17 687 passed, 2 skipped.

Noted, not changed:
- pm-audit's stop drain (`audit/main.py`, `_DRAIN_SEC`) waits for a
  `system.eod` that a stop in an open session no longer sends (MN12), so
  there it waits out its deadline.
- `test_negative_engine_state.py`'s fake `save_book_stats` takes no
  `collars` argument, so each `_shutdown` there logs an ERROR (pre-existing).

**All of §19's work packages are done** (MN32–MN35). Next: the wp23 soak,
with the live checks of §18.11, §18.15, §18.16 and §19.

## 20. wp23 soak — planned 2026-12-15 11:45

| Item | Value |
|---|---|
| Image | `localhost/edumatcher-ai-sim:0.91.1-wp23` from commit `71c2faaf6`, built by `tools/soak/build-image.sh wp23`. Contains WP-MN25–MN35, the first soak of them all |
| Tools | `tools/soak/run.sh` with a new kill mode, `long` (below). Tried on a throwaway 100-trader container: SIGTERM 31 s after the request, engine gone 0.6 s later and back after **62.8 s** |
| Run | 2026-12-15 11:50 → 18:50 CET (7 h, 300 traders, `EM_SPEED=24`); forensics until about 19:40. Run root `~/soaks/wp23-runs`, timer `edumatcher-wp23-soak` |
| Phases | Continuous trading :51:39–:07:54 of each hour (start minute :50, as wp22) |
| Kill 1 | `pm-engine` SIGTERM, `long`, requested 13:57. It waits for the container's next once-a-minute restart check (by 13:58) and is then down ~60 s, back by ~13:59, inside the 13:51:39–14:07:54 session. wp22's 24 s outage was chance; this one is long enough to have tripped MAX_ERRORS before MN28 |
| Kill 2 | `pm-market-sim` SIGTERM at 15:57, ~5 minutes into a session. Alternating with wp22's gateway kill; not killed since wp20 |
| Host | Daytime, shared with the user's work, so lags are not comparable with wp22's overnight figures. Full suite on this commit before the start: 17 687 passed, 2 skipped. Load 0.7, 641 GB free. No other soak container |

New in `run.sh`: an optional fourth word on `--kill`, `long`. It waits until
the entrypoint's `pm-opctl-cli list --restart` has run and finished, then
sends the SIGTERM, so the next restart is about 60 s away. Without it, the
downtime is 0–60 s by chance. Tested: `tests/test_soak_tools.py` (help and
argument parsing).

**Pass criteria.**

*Forensics*
- **53 PASS + 6 INFO** with 2 engine starts in the audit. The oracle fixes
  MN25–MN27 and MN34 are in the image.

*Engine restart (MN28, MN29, MN32, MN34, MN35)*
- H6 `down_s` ≥ 55 s; `missing` empty.
- **0 `MAX_ERRORS`** in pm-ai-swarm's log during the outage (D9). The ALF
  error lines name their gateway (MN31).
- **Every** AI gateway that holds orders sends a KILL within 2 s of its
  first logon after the restart (D8). No restored AI order is ended other
  than by KILL_SWITCH or a fill before its owner's logon (X76's fate table:
  "cancelled at the owner's request", "INSUFFICIENT_LIQUIDITY", "live" all
  0 for the restored orders).
- pm-market-sim logs "no overnight move: catching up after an engine
  restart" at the restart, and no "overnight move applied" then (MN29).
- The stop's book checkpoints say SHUTDOWN (MN35).
- pm-scheduler: one "engine restarted; bringing it from CLOSED" WARNING,
  and no "engine is in CLOSED, not … as last announced" (MN33's watch
  raises no false restart).
- No "the engine no longer holds" WARNING from pm-balf-gwy or pm-api-gwy
  (MN33 probes; no client sessions there to lose).

*pm-market-sim restart*
- Back within ~60 s; its values continue from its saved state. H2 and H4
  show no jump at 15:57; no overnight move.

*Other*
- No "could not request engine session status" WARNING (MN31).
- STOP_LIMIT collar refusals ≤ 3 % (D5; wp22 2.00 %).
- `verdict.py` prints `swarm.feed_lag_ms` per worker (MN30).

Analysis: `poetry run python tools/soak/verdict.py ~/soaks/wp23-runs --previous ~/soaks/wp22-runs`,
then the soak skill's steps.

## 21. The wp23 soak — analysed 2026-12-15

| Item | Value |
|---|---|
| Image | `localhost/edumatcher-ai-sim:0.91.1-wp23`, commit `71c2faaf6`: WP-MN25–MN35, as planned in §20 |
| Run | 2026-12-15 11:50:41 → 18:50:52 CET; forensics until 19:38:37 (exit 1: one FAIL) |
| Restarts | `pm-engine` SIGTERM 13:58:06 (`long`, requested 13:57), down **65.3 s**, restored 8 274 orders in 0.246 s, back in phase 0.897 s, all 289 trading gateways back 1.194 s, first trade 0.875 s (H6). `pm-market-sim` SIGTERM 15:57:33, started again 15:57:51, "resuming at step 4173" 15:57:52 |
| Health | 19 of 19 processes running at the end; B7 and A5 PASS (no loss counters, no feed gaps, audit complete) |
| Forensics | **52 PASS, 1 FAIL (E6, 14), 6 INFO** (wp22: 51/53). E6 is an oracle bug (§21.2); 13 of its 14 violations go with the first half of its fix *(repro)* |

### 21.1 The pass criteria of §20

| Criterion | Result |
|---|---|
| 53 PASS + 6 INFO, 2 engine starts | **not met**: 52 + E6 FAIL. E6 is the oracle (X84, §21.2), not the engine |
| H6 `down_s` ≥ 55 s; `missing` empty | **65.3 s** (wp22 24.1 s); `missing` []: met |
| 0 `MAX_ERRORS` in pm-ai-swarm (D9); ALF error lines name their gateway (MN31) | **0** (wp22 26); 0 AUTH_TIMEOUT (24); every line reads `[AIxxx] ALF error: …`: met |
| Every AI gateway that holds orders KILLs within 2 s of its first logon (D8) | **300 of 300** gateways logged on and sent a KILL; logon → KILL p50 0.332 s, max **0.563 s**: met |
| No restored AI order ended other than by KILL_SWITCH or a fill before its owner's logon (X76 fate table) | All 8 274 restored orders ended; **0 live**. AI orders: 7 758 KILL_SWITCH, 35 FILLED + 5 PARTIAL before the KILL, 23 cancelled by their owner (each an `order.cancel` sent after the logon, before the KILL: the AI's own retried cancel), **3 INSUFFICIENT_LIQUIDITY** (12:59:12.929–13.220 UTC: ended by matching before the owner's KILL, 2 of them before its logon). The criterion as written is **not met** (23 + 3 ≠ 0), but neither kind is an orphan: the restored book trades from 0.875 s and the KILL comes 0.05–0.56 s after each logon. Better criterion in D13 |
| pm-market-sim "no overnight move: catching up after an engine restart" at the restart, no "overnight move applied" then (MN29) | 12:59:12.407 UTC, 0.5 s after the engine's start; the 7 "overnight move applied" lines are all at a day's :51:05 open: met |
| A stop's book checkpoints say SHUTDOWN (MN35) | **300 SHUTDOWN** at 12:58:06 UTC; 0 EOD; 11 400 PHASE, 600 STARTUP: met |
| pm-scheduler: one "engine restarted; bringing it from CLOSED", no "engine is in CLOSED, not …" (MN33) | 1 (12:59:12.399) and 0: met |
| No "the engine no longer holds" from pm-balf-gwy or pm-api-gwy (MN33) | 0: met |
| pm-market-sim back within ~60 s, values continue from its saved state; no jump at 15:57 | Back after **19 s**, resumed at step 4173, no overnight move, no price jump at 15:57: met. **But prices stopped following the values afterwards** (X85, §21.3) |
| No "could not request engine session status" (MN31) | 0 (wp22 1): met |
| STOP_LIMIT collar refusals ≤ 3 % (D5) | **2.44 %** (513 of 21 041; wp22 2.00 %): met |
| `verdict.py` prints `swarm.feed_lag_ms` per worker (MN30) | Three rows, "(minute maxima)", p99 65–66 ms (wp22 47–54): met |

### 21.2 X84 — E6 compares a KILL right after its own restart point out of order *(oracle)*

E6 restarts a copy of the replay engine from a checkpoint every 100 000
commands and compares it with the uninterrupted re-run for the next 20 000.
Its restart 14 (command 1 400 000) covers the live engine restart, where
all 300 AI gateways send a KILL (MN28). All 14 violations are there, on
those KILLs (commands 1 406 646–1 406 893):

- **13 are the order of the cancels.** A KILL cancels a gateway's orders
  per book in `OrderBook.orders_for_gateway` order, which is insertion
  order (`engine/order_book.py:1025`). A restored engine inserts in its
  checkpoint's order, so a book's cancels come out in another order, e.g.
  AI148 on PSX: `EC0, ED1, …` against `EA1, EC0, …`. The replay's
  `_align` (`audit/replay/rerun.py`, after `_compare`) puts a run of
  `order.cancelled` in the reference's order by bound ids, but an order
  restored from the checkpoint has the same id in both engines and was
  never bound in this lane (`_Ids.same` binds only where the two differ),
  so `_align` leaves it in place and the comparison pairs different
  orders. *(repro: E6 alone on wp23 up to command 1 420 001, with an
  `_align` that also places an id both engines hold: 14 → 1.)*
- **1 is the count in AI119's ack** (20 against 19). The extra order is
  on EL, a book E6 already leaves out by design (its breaker halt ended
  at the restart, X57). The KILL's ack and `admin.action` carry no
  symbol, so they are compared whole, including ids on left-out books.
  *(repro: the lane holds `5a53c739…` on EL, which the reference does not;
  EL is in the lane's diverged set.)*
- Stripping left-out books' ids from those two messages exposes a third
  defect: the ack's `cancelled_order_ids` are compared position by
  position (`_diff` on lists), so a reordered list binds wrong pairs of
  ids, and a later `order.cancelled` run is then aligned on those wrong
  bindings (PSX again). *(repro: with both changes, 2 violations: PSX
  and an AI154 count, 39 against 38, still to be explained once the list
  comparison is fixed.)*

The engine is not at fault in any sample: the live KILLs cancelled
exactly the gateway's orders (C13 PASS, 0 restored orders left live).

### 21.3 X85 — after a pm-market-sim restart pm-mm-bot no longer follows the values *(product: the messaging bus, seen in pm-mm-bot)*

From the restart at 15:57 to the end, prices did not follow the value
model:

| | value jumps ≥ 1 % | median share of the jump in the price after 60 s / 300 s | followed by less than half after 300 s |
|---|---|---|---|
| wp23 before 15:57:33 | 67 | 1.01 / 0.99 | 8 |
| wp23 after | 25 | **0.03 / 0.03** | **20** |
| wp22 (no pm-market-sim kill), same split | 82 + 19 | 1.03 / 1.03 and 0.99 / 0.99 | 9 + 6 |

At the end of the run the median gap between a symbol's last trade and
its value was **2.07 %** (p90 6.4 %, max 14.1 %); wp22 0.17 % (p90 0.8 %).
By 10-minute bucket the share is 0.81–1.26 up to 14:5x and 0.00–0.04 from
15:0x on *(measured: `value_jumps` in market_sim_news.db against
clearing's trades)*.

Reproduced on a throwaway 100-trader container of the same image
(2026-12-15 20:42–20:57):

| Step | Value | Mid | Gap |
|---|---|---|---|
| Control: +10 % news on HMC, 45 s later | 328.00 | 328.29 | +0.09 % |
| Kill pm-market-sim (back 20:47); +10 % news on SNOW, 60 s later | 71.41 | 63.50 | **−11.07 %** |
| Kill only pm-mm-bot (back 20:53), 20 s later | 71.48 | 71.43 | −0.07 % |
| Kill pm-market-sim again; −10 % news on AVB, 60 s later | 159.67 | 176.06 | **+10.26 %** |
| Kill only pm-mm-bot, 20 s later | 159.91 | 159.51 | −0.25 % |

So the restarted pm-market-sim publishes correct values, and restarting
pm-mm-bot alone puts the market back on them. The values do reach a
subscriber: a SUB connected like pm-mm-bot's (engine PUB and sim PUB on
one socket) received `sim.value` again 7 s after pm-market-sim's restart,
both inside the container and on the host *(repro)*. pm-mm-bot's own
socket is a plain `make_subscriber` (`mm_bot/bot.py:829`, sim PUB added at
`:847`) and keeps no sequence or epoch state, so **where pm-mm-bot loses
the values is not found yet**: WP-MN37 starts by finding it in a test.
*(Corrected during WP-MN37: found. ZeroMQ resends a SUB socket's
subscriptions to a publisher that comes back and drops those past the
socket's send high-water mark; pm-mm-bot's 914 subscriptions lost
`sim.value`. The defect is in `messaging/bus.make_subscriber`, see §21.8.)*

Consequence: the market maker (`--anchor-sim 0.3`) quotes around stale
values, the AI swarm trades against those quotes, and the market drifts
away from the model for the rest of the run. pm-market-sim and pm-mm-bot
are simulation processes; no exchange component is affected. Not seen
before because no soak since wp20 killed pm-market-sim, and wp20's
analysis did not measure H4 by period.

### 21.4 Observations

- **MU trades in an L3 halt loop from day 5 (pre-existing).** With seed
  301, MU's value jumps +18 % at 14:07:32 UTC, in the last 22 s of
  day 4's session (wp22 has the same jump, 01:07:33 UTC, and also 2 MU L3 halts). In
  wp23 a MARKET sell from AI191 at 14:52:44 swept 27 151 → 21 016 into
  two GTC bids priced before the jump (AI138 219.38, AI197 210.16, placed
  on day 4) and tripped L3 (rest of day). Day 6 opened at 210.23 and
  tripped L3 at 261.62; day 7 opened at 261.52 and tripped L3 at 210.16
  against the same AI197 GTC bid. By design: the breaker judges a print
  after it happens (`engine/circuit_breaker.py:180`), a MARKET order has
  no collar, and GTC orders keep their price. On day 6 noise-retail and
  contrarian traders sent **5 738** orders on MU around 210 while MU's
  last trade was 261.62, all refused by the dynamic collar. That is why
  LIMIT collar refusals are 6 255 (0.44 %; wp22 473, 0.03 %), why
  pm-ai-swarm's reject breaker tripped 20 times (16:52–17:08 CET), and
  the one pm-monitor `reject_pct_5m WARN 11 > 10`. L3 halts 6 in both runs;
  all halts 3 090 (wp22 2 751); reopen no-cross 0.8 % (1.0 %).
- **ENGINE_UNAVAILABLE scales with the outage.** pm-ai-swarm counts 7 680
  INTERNAL_ERROR refusals (wp22 3 166); pm-alf-gwy maps ENGINE_UNAVAILABLE
  to INTERNAL_ERROR (`alf_gwy/protocol.py:54`). 118 per second of outage
  over 65 s (wp22 132 over 24 s).
- **AUTH_REQUIRED 895** (wp22 184), all in 12:59:12–12:59:13 UTC: orders
  that arrived before their logon after the restart. The engine is right.
  Why it is five times wp22's count is not attributed.
- **AI cancels given up during the outage**: 56 "cancel of … never
  answered; forgetting it" at 12:58 (wp22 1). The KILL after the logon
  ends those orders (0 restored orders live).
- **Lags** (daytime host, shared with the user's work; wp22 overnight):
  `stats.feed_lag_ms` p99 633 ms (783), `audit` 161 (252), `clearing` 234
  (447), `gwy.order_ack_ms_p99` 279 (219), `engine.queue_ms_p99` 505
  (315), `engine.handle_us_p99` 3 033 µs (2 953). The queue's p99 rise is
  not attributed.
- **New WARNING templates** (verdict §7): `[AIxxx] ALF error: …` is MN31's
  new wording, not new behaviour (wp22's 444 GATEWAY_SHUTDOWN + 278
  SESSION_LOST + 28 ENGINE_UNAVAILABLE are 300 + 300 + 4 now); the reject
  breaker and the monitor threshold are MU's day 6 above.

### 21.5 Decisions (Johan, 2026-12-15: all three as recommended)

| # | Question | Recommendation |
|---|---|---|
| D13 | The X76 fate criterion counts owner cancels and matching before the KILL as failures. Replace it for the next soak? | Yes: "every restored order of an AI gateway has ended by the end of its owner's first KILL after the restart, and none is live afterwards" (wp23: 0 live, all 8 274 ended) |
| D14 | MU's L3 loop (stale GTC bids, MARKET sweep, AI anchored to the halted last price): act on it? | No WP now. It is the simulation's behaviour under one seeded +18 % jump, not an exchange defect; revisit in the next AI-sim tuning round |
| D15 | Verify MN36/MN37 with a wp24 soak that again kills pm-market-sim? | Yes: engine `long` again plus pm-market-sim, with H4 by period as a criterion |

### 21.6 Work packages (proposed)

| WP | Fixes | Kind | Tests (fail today) |
|---|---|---|---|
| WP-MN36 | X84 | forensics (E6), audit replay | `_align` places an `order.cancelled` whose id both engines hold (restored) at that id's place; an ack's `cancelled_order_ids` is compared as a set under the id binding, binding nothing by position; E6 leaves out ids on books it has set aside from a symbol-less ack and its counts. Exit: E6 on wp23 0 violations, or the AI154 residue explained as a finding |
| WP-MN37 | X85 | pm-mm-bot | A bot anchored to the sim (`anchor_sim > 0`) whose sim PUB closes and binds again in a new process: its mid follows the new process's values within a few steps (fails today if the mechanism is in the bot, as the repro shows). First step: find where the values are lost, with a test that reproduces it |

### 21.7 WP-MN36 (X84) — done 2026-12-15 (uncommitted)

Three oracle changes, as §21.2 found them:

- `audit/replay/rerun.py` `_align`: an `order.cancelled` whose id both
  runs name alike, and neither has bound to another id, goes to that id's
  place in the reference (an order restored from a checkpoint).
- `_diff` compares `cancelled_order_ids` and `cancelled_quote_order_ids`
  as sets (`_UNORDERED_IDS`, `_diff_id_sets`): each id meets its bound or
  identical counterpart; only the ids left over are bound pairwise. Before,
  a reordered list bound wrong pairs of ids, and the next cancels were
  aligned on them (PSX and the AI154 count in the probe).
- `sim_forensics/checks/differential.py` `_left_out`: before E6 compares
  a command's outputs, the ids on books it has already left out are taken
  out of every symbol-less message's id lists (a KILL's ack and its
  `admin.action` scope), and their counts made to match.

Tests (each failed first, for the reason named):
`test_sim_forensics_rerun.py` — `test_a_restored_orders_cancels_in_another_order_are_no_difference`,
`test_a_kill_acks_ids_in_another_order_are_no_difference` (also: binds
nothing), `test_a_kill_acks_ids_still_bind_ids_only_the_rerun_knows`;
`test_a_cancels_order_still_differs_when_an_id_is_not_in_both` passed
before and after (guard). `test_sim_forensics_differential.py` —
`test_e6_takes_a_kill_after_its_restart_in_another_order` (s1-basic; two
bids per gateway, the first amended to a new price, so it keeps its place
in the gateway's list but gets a fresh `arrival_seq`, and a restore, which
sorts by `arrival_seq` at `engine/main.py:1889`, lists it last; failed with
`remaining_qty: 20 != 10` as wp23 did), and
`test_e6_leaves_a_kills_orders_on_a_set_aside_book_out_of_its_ack` (unit
test of `_left_out`; a day whose set-aside book holds different orders
for the killed gateway in the two engines was not practical to build).

On wp23: E6 alone up to command 1 420 001 (all 14 restarts' violations
lie before it) gives **0 violations** (was 14). E2 and E5–E7 in full on
wp23 with this code (`pm-sim-forensics --check E2 --check E5 --check E6
--check E7 --slow`): **all four PASS, 0 violations** (E2 853 s, E5–E7
2 549 s). With the other 49 checks unchanged from the soak's run, wp23
is 53/53.

### 21.8 WP-MN37 (X85) — done 2026-12-15 (uncommitted)

**The mechanism** *(repro)*. Run by hand in the throwaway container with
`-v`, pm-mm-bot's 5 s flow summary showed `sim.value` (counted as
"other") at 5 per 5 s before a pm-market-sim restart and **none** after,
although its socket was TCP-connected to the new pm-market-sim. A socket
built like pm-mm-bot's (`make_subscriber` on the engine PUB, then the sim
PUB connected and `sim.value` subscribed) received `sim.value` again
after a sim PUB restart with 0 or 500 other subscriptions, and **never**
with 913 (pm-mm-bot's 300 × 3 per-symbol topics + 13); with 2 000 it never
received it at all. ZeroMQ's SUB socket resends every subscription to a
peer that (re)connects and drops, without an error, those that do not fit
under its send high-water mark (default 1 000; a subscription is an
outbound message). `sim.value`, subscribed last, sorted late, was lost.

**The fix.** `messaging/bus.make_subscriber` sets `SNDHWM` to 0 (no limit)
before it connects: a SUB socket sends nothing but subscriptions. Every
subscriber built by it is covered, including the engine PUB's subscribers
at an engine restart. The other SUB sockets (`ai_trader/worker.py`,
`commands/client.py`, `dc_spy`, `market_sim`, `monitor/cli.py`) hold at
most a dozen subscriptions.

Tests: `test_messaging_bus.py::TestSubscriberSurvivesPublisherRestart`,
real ZeroMQ over TCP: `test_every_subscription_holds_across_a_publisher_restart`
with 913 (failed at the second publisher, as in wp23) and 2 000 (failed at
the first), and `test_a_subscriber_sets_no_send_limit` (failed: 1000).
`test_engine_final_gaps.py`'s two `make_subscriber` mock tests counted
every `setsockopt` call; they now assert the subscriptions themselves and
the new option. Docs: the buffer table in
`architecture-and-development/…/015-message-architecture.md` and the
`make_subscriber` excerpt in `020-guided-tour.md`.

**Live check** *(repro)*: the fixed `bus.py` copied into the throwaway
container, pm-mm-bot restarted by hand: after a pm-market-sim kill and
restart its flow summary showed `sim.value` again from the first 5 s
window (2, then 5 per 5 s), and a +10 % news shock on HMC after the
restart was followed (gap +0.01 % to −0.06 % 45–55 s later; before the
fix −11.07 % and +10.26 % on SNOW and AVB).

`make _check` clean; full suite 17 696 passed, 2 skipped.

## 22. wp24 soak — planned 2026-12-15 22:25

| Item | Value |
|---|---|
| Image | `localhost/edumatcher-ai-sim:0.91.1-wp24` from commit `031401b84` (WP-MN36–MN37, D15), built 2026-12-15 22:24 by `tools/soak/build-image.sh wp24`; `make_subscriber`'s `SNDHWM` 0 checked inside the image |
| Run | 2026-12-15 22:50 → 2026-12-16 05:50 CET (7 h, 300 traders, `EM_SPEED=24`); forensics until about 06:40. Run root `~/soaks/wp24-runs`, timer `edumatcher-wp24-soak` |
| Phases | Continuous trading :51:39–:07:54 of each hour (start minute :50, as wp22/wp23); 23:51:39–00:07:54 crosses midnight |
| Kill 1 | `pm-engine` SIGTERM, `long`, requested 00:57: down ~60 s, inside the 00:51:39–01:07:54 session, after midnight (the X62 case, with a session that started after midnight) |
| Kill 2 | `pm-market-sim` SIGTERM at 02:57, ~5 minutes into a session: the X85 case again |
| Host | Overnight; full suite on this tree before the start: 17 696 passed, 2 skipped (§21.8) |

**Pass criteria.**

*Forensics*
- **53 PASS + 6 INFO** with 2 engine starts (wp23 with MN36: 53/53).

*Engine restart (as §20, with D13)*
- H6 `down_s` ≥ 55 s; `missing` empty.
- 0 `MAX_ERRORS` in pm-ai-swarm's log.
- Every AI gateway that holds orders KILLs within 2 s of its first logon.
- **D13:** every restored order of an AI gateway has ended by the end of
  its owner's first KILL after the restart; none is live afterwards.
- pm-market-sim "no overnight move: catching up after an engine restart"
  at the restart; pm-scheduler one "engine restarted; bringing it from
  CLOSED", no "engine is in CLOSED, not …"; 300 SHUTDOWN checkpoints.

*pm-market-sim restart (X85, MN37)*
- Back within ~60 s from its saved state, no overnight move.
- **Prices follow the value model after the restart:** for value jumps
  ≥ 1 % after 02:57, the median share of the jump in the price after
  300 s ≥ 0.8 (wp23 0.03; before the restart 0.99), measured as in §21.3.
- At the end, the median gap between a symbol's last trade and its value
  ≤ 0.5 % (wp23 2.07 %, wp22 0.17 %).

*Other*
- STOP_LIMIT collar refusals ≤ 3 % (wp23 2.44 %).
- No new WARNING template that §21 does not explain.

Analysis: `poetry run python tools/soak/verdict.py ~/soaks/wp24-runs --previous ~/soaks/wp23-runs`,
then the soak skill's steps.

## 23. The wp24 soak — analysed 2026-12-16

| Item | Value |
|---|---|
| Image | `localhost/edumatcher-ai-sim:0.91.1-wp24`, commit `031401b84`: WP-MN36–MN37, as planned in §22 |
| Run | 2026-12-15 22:50:41 → 2026-12-16 05:50:52 CET, overnight; forensics until 06:40:25 (exit 0) |
| Restarts | `pm-engine` SIGTERM 00:58:07 (`long`, requested 00:57), down **65.2 s**, restored 8 158 orders in 0.24 s, back in phase 0.939 s, all 300 ALF sessions back in 1.0 s, first trade 0.917 s (H6). `pm-market-sim` SIGTERM 02:57:34, "resuming at step 4174" 02:57:55 (21 s) |
| Health | 19 of 19 processes running after each kill; no new WARNING template (verdict §7) |
| Forensics | **53 PASS, 6 INFO, 0 FAIL** (wp23: 52 + E6 FAIL). E6 clean across the engine restart's KILLs: MN36 confirmed |

Verdict: every §22 criterion is met. MN36 (E6) and MN37 (X85) are
confirmed live, and MN28–MN35 hold a second time. No new finding.

### 23.1 The pass criteria of §22

| Criterion | Result |
|---|---|
| 53 PASS + 6 INFO, 2 engine starts | **53 + 6**, 1 restart in H6: met |
| H6 `down_s` ≥ 55 s; `missing` empty | **65.2 s**; `missing` [], 0 discarded, 0 failed: met |
| 0 `MAX_ERRORS` in pm-ai-swarm | **0**; 0 AUTH_TIMEOUT: met |
| Every AI gateway that holds orders KILLs within 2 s of its first logon | **300 of 300**; logon → KILL p50 0.352 s, p99 0.514 s, max **0.519 s** (wp23 0.563 s): met |
| **D13:** every restored AI order ended by the end of its owner's first KILL after the restart; none live afterwards | All **8 158** restored orders have a final event after the restart; **0** AI orders end after their owner's KILL ack (timed by the event's engine ULID); 0 live. AI: 7 636 KILL_SWITCH, 48 filled, 18 cancelled by their owner, 5 INSUFFICIENT_LIQUIDITY, 2 OCO sibling; MM01: 449 (quote replaced, leg filled, cancelled, filled). 28 AI orders show a refused cancel *after* their fill ("Order not found", or "Gateway not connected" before the logon); each one's end is the fill: met |
| pm-market-sim "no overnight move: catching up after an engine restart" | 00:59:13.488, 0.5 s after `engine start (run 2)`; the 7 "overnight move applied" are each day's :51:05 open: met |
| pm-scheduler one "engine restarted; bringing it from CLOSED", no "engine is in CLOSED, not …" | 1 (00:59:13.476) and 0; 0 "no longer holds", 0 "could not request engine session status": met |
| 300 SHUTDOWN checkpoints | **300** at 00:58 (and 300 at the run's own stop 05:50, as wp23); 600 STARTUP, 11 400 PHASE: met |
| pm-market-sim back within ~60 s from its saved state, no overnight move | **21 s**, resumed at step 4174, no overnight move at 02:57: met |
| **Prices follow the values after the restart** (median share after 300 s ≥ 0.8) | **0.86** (60 s: 0.98) over 26 jumps ≥ 1 %, 3 followed by less than half (wp23 **0.03**, 20 of 25). Before 02:57:34: 0.97 over 67. By UTC hour after the restart: 0.84, 0.86, 0.77, 0.95, 0.84 against 0.84–1.17 before: met |
| Median gap last trade ↔ value at the end ≤ 0.5 % | **0.16 %** (p90 1.26 %, max 10.48 %); wp23 2.05 %, wp22 0.17 % (p90 0.76 %): met. The widest gaps (JCI, KO, HUM, AVB, KMI) have no value jump at all: the value's drift after the last trade, not stale quoting |
| STOP_LIMIT collar refusals ≤ 3 % | **1.97 %** (544 of 27 595; wp23 2.44 %): met |
| No new WARNING template that §21 does not explain | verdict §7: none. "Ended the L2 halt on BR / L1 halt on CMCSA at the restart" is X57's existing line: met |

Method: end values from `market_sim_state.json`, last trades from
clearing's `trade_events` (ticks / 100); jump shares as §21.3
(`value_jumps` against clearing's trades, cut at the kill's minute);
D13 from the audit's `system.recovery_item` lines of run 2 and each
order's last `stats.order_events` row, timed by its `msg_id` *(measured)*.

### 23.2 Observations

- **MU's L3 loop again (D14, by design).** The seeded +16.8 % value jump
  comes at 02:07:32, in day 4's last seconds as in wp22/wp23. Day 6
  opened at 267.42 and at 04:07:24 printed 206.14 straight after 263.48;
  day 7 opened around 206.2 at 04:52:20 and printed 263.06 one second
  later, its last MU trade of the run. The dynamic collar refused 835
  orders priced around 206 (04:06–04:14, reference 267.44) and 1 460
  around 263 (day 7's open, reference 206.14). That explains pm-monitor's one
  `reject_pct_5m WARN 11.6 > 10` (04:13:51) and the 11 reject-breaker
  trips (04:52–04:53). L3 halts: 2 (wp23 6). LIMIT collar refusals
  0.41 % (0.44 %).
- **Outage noise as wp23, scaled by the outage.** INTERNAL_ERROR
  (ENGINE_UNAVAILABLE) 7 544 (7 680), AUTH_REQUIRED 840 (895), both
  inside the 65 s outage and the second after it. "cancel … never
  answered; forgetting it" **0** (wp23 56): the only retries are 8
  "sending it again" for two OCOs (AI154, AI215) during the outage.
- **Halts and reopens.** 2 525 halts (L1 2 459, L2 64, L3 2); reopen
  no-cross 37 of 2 522 (**1.5 %**; wp23 0.8 %). Small counts, not
  attributed.
- **Lags** (overnight host; wp23 daytime): `stats.feed_lag_ms` p99 685
  ms (633), `audit` 150 (161), `clearing` 300 (234),
  `gwy.order_ack_ms_p99` 197 (279), `engine.queue_ms_p99` 330 (505),
  `engine.handle_us_p99` 2 929 µs (3 033). Nothing out of line.

### 23.3 Decisions

| # | Question | Recommendation |
|---|---|---|
| D16 | wp24 confirms every fix of this workplan (X62–X85) across midnight, an engine restart held down 65 s and a pm-market-sim restart. Close the Midnight soak series? | Yes. Next soak only for a new theme; MU's L3 loop stays with the next AI-sim tuning round (D14) |

Johan, 2026-12-16: D16 accepted. The series is closed; the next soak is the v1.0.0rc1 soak (`EduMatcher-v1.0-Release-Workplan.md`, WP-REL11).

No work packages.

## 24. wp25 soak — planned 2026-12-16 21:30

A regression soak of 0.92.0 (WP-REL01–REL08: engine refuses fractional
amend quantities and off-grid values, config loading CR05, dash-gui CR06,
config-gui CR07), set up exactly as wp24 (§22) so the two compare line by
line. Not the rc1 gate (WP-REL12).

| Item | Value |
|---|---|
| Image | `localhost/edumatcher-ai-sim:0.92.0-wp25` from commit `5bd87a912`, built 2026-12-16 21:27 by `tools/soak/build-image.sh wp25` (image id `6f16e86785b5`) |
| Run | 2026-12-16 21:50 → 2026-12-17 04:50 CET (7 h, 300 traders, `EM_SPEED=24`); forensics until about 05:40. Run root `~/soaks/wp25-runs`, timer `edumatcher-wp25-soak` |
| Phases | Continuous trading :51:39–:07:54 of each hour (start minute :50, as wp22–wp24); 23:51:39–00:07:54 crosses midnight |
| Kill 1 | `pm-engine` SIGTERM, `long`, requested 00:57: down ~60 s, inside the 00:51:39–01:07:54 session, after midnight |
| Kill 2 | `pm-market-sim` SIGTERM at 02:57, ~5 minutes into a session |
| Host | Evening/overnight; full suite on this tree before the start: 17 745 passed, 2 skipped (21:29) |

**Pass criteria.** As §22, compared with wp24 (§23):

- Forensics **53 PASS + 6 INFO** with 2 engine starts.
- H6 `down_s` ≥ 55 s, `missing` empty; 0 `MAX_ERRORS`; every AI gateway
  holding orders KILLs within 2 s of its first logon; no restored order
  live after its owner's first KILL; 300 SHUTDOWN checkpoints; scheduler
  one "engine restarted; bringing it from CLOSED".
- pm-market-sim back within ~60 s, no overnight move; median share of
  value jumps ≥ 1 % followed after 300 s ≥ 0.8 (wp24 0.86); end gap
  ≤ 0.5 % (wp24 0.16 %).
- STOP_LIMIT collar refusals ≤ 3 %.
- **New for 0.92.0:** amend refusals for fractional quantities or
  off-grid prices (WP-REL01/02) ≤ 0.1 % of amends sent (the AI traders
  send whole lots on the grid, so any count is a client or engine bug).
- No new WARNING template against wp24 that this section does not explain.

Analysis: `poetry run python tools/soak/verdict.py ~/soaks/wp25-runs --previous ~/soaks/wp24-runs`,
then the soak skill's steps.

## 25. The wp25 soak — analysed 2026-12-17

| Item | Value |
|---|---|
| Image | `localhost/edumatcher-ai-sim:0.92.0-wp25`, commit `5bd87a912` (0.92.0: WP-REL01–REL08), as planned in §24 |
| Run | 2026-12-16 21:50:41 → 2026-12-17 04:50:53 CET, evening and overnight; forensics until 05:40:09 (exit 0) |
| Restarts | `pm-engine` SIGTERM 00:57:43 (`long`), down **62.9 s**, restored 8 206 orders in 0.24 s, back in phase 1.03 s, all sessions back 1.32 s, first trade 0.98 s (H6). `pm-market-sim` SIGTERM 02:57:11, "resuming at step 5124" 02:57:25 (**14 s**) |
| Forensics | **53 PASS, 6 INFO, 0 FAIL**, as wp24 |

Verdict: every §24 criterion is met. 0.92.0 behaves like wp24's
`031401b84` across midnight, an engine restart held down 63 s and a
pm-market-sim restart. No new finding.

### 25.1 Forensics against wp24

All 53 checks PASS with 0 violations in both runs. Only the INFO checks'
counts differ, and by run-to-run variation (same seed, different timing):

| Check | wp24 | wp25 |
|---|---|---|
| H1 ops events | 8 326; no failed check | 8 738; no failed check |
| H2 outliers | 28 gateway, 291 unexplained lasting jumps, 15 spread | 18 gateway, 246 jumps, 29 spread |
| H3 p99 spikes (> 10×) | 133 of 421 min; Spearman msgs_in +0.74 | 136 of 421 min; +0.75 |
| H4 value jumps followed | 80 measured; 60 s 101 %, 300 s 96 %; 7 below half | 82 measured; 104 %, 105 %; 9 below half |
| H5 coverage | 3 128 048 orders, 54 combinations | 3 108 810 orders, 57 combinations |
| H6 restart | down 65.2 s, restored 8 158, AUTH_REQUIRED 840 | down 62.9 s, restored 8 206, AUTH_REQUIRED 632 |
| Suite time | 5 603 s | 5 586 s |

Method: `findings.json` of both runs, compared check by check *(measured)*.

### 25.2 The pass criteria of §24

| Criterion | Result |
|---|---|
| 53 PASS + 6 INFO, 2 engine starts | **53 + 6**, 1 restart in H6: met |
| H6 `down_s` ≥ 55 s; `missing` empty | **62.9 s**; `missing` [], 0 discarded, 0 failed: met |
| 0 `MAX_ERRORS` | **0**; 0 AUTH_TIMEOUT (log.db): met |
| Every AI gateway holding orders KILLs within 2 s of its first logon | **300 of 300**; p50 0.47 s, max **0.70 s** (wp24 0.52 s): met |
| D13: no restored order live after its owner's first KILL | All **8 206** restored orders have a final event after the restart; **0** AI orders end after their owner's KILL ack (engine ULID). AI: 7 670 KILL_SWITCH, 26 filled, 22 cancelled by owner, 1 INSUFFICIENT_LIQUIDITY; 18 show a refused cancel after their end (17 fill, 1 SMP cancel); MM01: 469 quote cancels/fills: met |
| 300 SHUTDOWN checkpoints; scheduler restart line | **300** at 23:58Z and 300 at the run's stop; 600 STARTUP, 11 400 PHASE (as wp24). One "engine restarted; bringing it from CLOSED", 0 "engine is in CLOSED, not …", 0 "no longer holds": met |
| pm-market-sim "no overnight move" at the engine restart | 23:58:47.102Z, 0.3 s after `engine start (run 2)`; the 7 "overnight move applied" are each day's :50:58: met |
| pm-market-sim back within ~60 s, no overnight move | **14 s**, step 5124, no overnight move at 02:57: met |
| Prices follow the values after the restart (median share at 300 s ≥ 0.8) | **0.96** over 14 jumps ≥ 1 %, 3 below half (wp24 0.86 over 26); before: 0.97 over 77: met |
| End gap last trade ↔ value ≤ 0.5 % | **0.14 %** median, p90 1.34 %, max 5.09 % (CDW) (wp24 0.16 / 1.26 / 10.48 %): met |
| STOP_LIMIT collar refusals ≤ 3 % | **1.98 %** (533 of 26 980; wp24 1.97 %): met |
| Amend refusals for fractional qty / off-grid price ≤ 0.1 % | **0** of 164 083 amends; no reject reason in stats mentions a whole number, a fraction or the grid: met |
| No unexplained new WARNING template | Two new against wp24, both explained (§25.3): met |

Method: wp24's scripts (D13, logon → KILL, H4 split at the kill minute,
end gap from `market_sim_state.json` and clearing's last trade per
symbol), dates moved to this run; log.db for the log lines; the audit's
`system.book_checkpoint.*` for the checkpoints *(measured)*.

### 25.3 Observations

- **`--on-close command exited 3` (new template, once, 00:09 CET).**
  pm-eod's settle step for 2026-12-17 warned: "the close snapshot of
  2026-12-16 changed after it was settled (the date closed again), so the
  difference is booked on 2026-12-17" (`eod_runs.steps_json`;
  `eod/runner.py:423`). Starting at 21:50 puts **two** sim-day closes on
  2026-12-16 (22:08 and 23:08 CET); the first was settled, the second
  rewrote that date's snapshot, and the next date's run noticed it. wp24
  (start 22:50) had only one close before midnight. A soak artefact of
  24 sim days per wall day: pm-eod does what it should, exit 3 = warnings.
- **"cancel … never answered; forgetting it" ×2 (AI214, AI219).** Both
  cancels went out in the engine's outage (23:57:43Z kill, logged
  23:57:58Z after CANCEL_TIMEOUT, `ai_trader/agent.py:416`); both orders
  ended as KILL_SWITCH at 23:58:48Z (stats `order_events`). wp24 0,
  wp23 56: outage noise. The 8 "sending it again" are two OCOs (AI047,
  AI115), as wp24's two.
- **LIMIT collar refusals 0.03 % (wp24 0.41 %).** All 5 454 of wp24's
  STATIC_COLLAR_BREACH refusals were MU's L3 loop (03:0x–04:0x UTC,
  reference 26 744 ticks). wp25 got the same seeded +16.8 % MU jump
  (01:07:25, day 4's end), but no print moved > 10 % from the previous
  one, so there was no loop and 0 static refusals. D14 keeps the loop with
  the AI-sim tuning.
- **Halts.** 2 267 (L1 2 203, L2 63, L3 1; wp24 2 525); reopen no-cross
  35 of 2 262 (**1.5 %**, as wp24). *(Corrected 2026-12-18, §27.3: `halts.py` skipped the archived `.zst` day; the right figures are 3 236 (L1 3 156, L2 78, L3 2) and no-cross 48 of 3 228, 1.5 %.)*
- **Lags** (wp24 in brackets): `stats.feed_lag_ms` p99 630 ms (685),
  `audit` 175 (150), `clearing` 317 (300), `gwy.order_ack_ms_p99` 164
  (197), `engine.queue_ms_p99` 337 (330), `engine.handle_us_p99` 2 962 µs
  (2 929). Nothing out of line.

No findings, no decisions, no work packages. The next soak is still the
rc1 gate (WP-REL12).

## 26. wp26 soak — planned 2026-12-17 23:50

A regression soak after the ai-trader change `f35feb2ad` (traders price
from the configured prices, `SymbolState.config_ref`, when the book is
empty). Same setup as wp25 (§24) so the two compare line by line, except
the start minute (see below). Not the rc1 gate (WP-REL12).

| Item | Value |
|---|---|
| Image | `localhost/edumatcher-ai-sim:0.92.0-wp26` from commit `e8e46d235` (HEAD, ai-trader fix included; only docs differ from `f35feb2ad`), built 2026-12-17 23:49 by `tools/soak/build-image.sh wp26` (image id `424eba592fae`) |
| Run | 2026-12-17 23:55 → 2026-12-18 06:55 CET (7 h, 300 traders, `EM_SPEED=24`); forensics until about 07:45. Run root `~/soaks/wp26-runs`, timer `edumatcher-wp26-soak` |
| Phases | Start minute :55, so continuous trading is :56:39–:12:54 of each hour; the first session, 23:56:39–00:12:54, crosses midnight |
| Kill 1 | `pm-engine` SIGTERM, `long`, requested 00:02: down ~60 s, 5 minutes into the session that began before midnight (the X62 case) |
| Kill 2 | `pm-market-sim` SIGTERM at 03:02, ~5 minutes into a session |
| Host | Idle (load 0.4). The full test suite was **not** run before this start (the user asked for an immediate start); the ai-trader change was tested when it was committed |

**Pass criteria.** As §24, compared with wp25 (§25):

- Forensics **53 PASS + 6 INFO** with 2 engine starts.
- H6 `down_s` ≥ 55 s, `missing` empty; 0 `MAX_ERRORS`; every AI gateway
  holding orders KILLs within 2 s of its first logon; no restored order
  live after its owner's first KILL; 300 SHUTDOWN checkpoints; scheduler
  one "engine restarted; bringing it from CLOSED".
- pm-market-sim back within ~60 s, no overnight move; value-jump follow
  share and end gap no worse than wp25.
- STOP_LIMIT collar refusals ≤ 3 %.
- **New for `f35feb2ad`:** the first orders of day 1 (empty books) are
  priced inside the collar around the configured price: price-related
  refusals (collar, tick grid) among orders sent before the first trade of
  each symbol ≤ 3 % of those orders, and the number of AI orders in the
  first minute after the first open ≥ wp25's.
- No new WARNING template against wp25 that this section does not explain.

Analysis: `poetry run python tools/soak/verdict.py ~/soaks/wp26-runs --previous ~/soaks/wp25-runs`,
then the soak skill's steps.

## 27. The wp26 soak — analysed 2026-12-18

| Item | Value |
|---|---|
| Image | `localhost/edumatcher-ai-sim:0.92.0-wp26`, commit `e8e46d235` (0.92.0 with the ai-trader fix `f35feb2ad`), as planned in §26 |
| Run | 2026-12-17 23:55:41 → 2026-12-18 06:55:55 CET, 7 h; forensics until 07:45:13 (exit 0) |
| Restarts | `pm-engine` SIGTERM 00:03:09 (`long`), down **63.1 s**, 7 967 orders restored in 0.27 s, back in phase 0.98 s, all sessions back 1.21 s, first trade 0.96 s (H6). `pm-market-sim` SIGTERM 03:02:49 (`short`), back **59 s** later, resumed at step 3 230 |
| Health | 0 feed gaps (B7), 0 `AUTH_FAILED`, 35 `AUTH_REQUIRED` after the restart (wp25 632) |
| Forensics | **53 PASS, 6 INFO, 0 FAIL**, as wp25 |

Verdict: every §26 criterion is met. The ai-trader change behaves like
wp25 in a configuration with market makers; no new finding.

### 27.1 The pass criteria of §26

| Criterion | Result |
|---|---|
| 53 PASS + 6 INFO, 2 engine starts | **53 + 6**, 1 restart in H6 (the first start is not a restart): met |
| H6 `down_s` ≥ 55 s; `missing` empty | **63.1 s**; `missing` [], 0 discarded, 0 failed: met |
| 0 `MAX_ERRORS` | 0 new WARNING templates (verdict §7); no `MAX_ERRORS` line in log.db: met |
| Every AI gateway holding orders KILLs within 2 s of its first logon | **300 of 300** killed, 269 of them with orders; logon → KILL p50 **0.42 s**, max **0.59 s** (wp25 max 0.70 s): met |
| No restored order live after its owner's first KILL | **0** fills of an order after its owner's KILL ack (engine `eseq`); the last event of all **7 967** restored orders is terminal (stats `order_events`): met |
| 300 SHUTDOWN checkpoints; scheduler restart line | **300** at 23:03:10Z (233 in audit part 2, 67 in part 1: the audit rolled to a new part during the burst) and **300** at the run's stop; one "engine restarted; bringing it from CLOSED to the schedule": met |
| pm-market-sim back within ~60 s, no overnight move | back after **59 s** (02:02:49Z kill, `using compiled config` 02:03:48Z), resumed at step 3 230; "no overnight move: catching up after an engine restart" at 23:04:13Z; the 6 "overnight move applied" are each day's :55:58: met |
| Prices follow the values after the restart (median share at 300 s) | after the pm-market-sim kill **0.97** over 34 jumps ≥ 1 %, 2 below half; before **1.12** over 46, 6 below half (wp25 after 0.96 over 14): met |
| End gap last trade ↔ value | **0.16 %** median, p90 1.07 %, max 4.97 % (BDX) (wp25 0.14 / 1.34 / 5.09 %): met |
| STOP_LIMIT collar refusals ≤ 3 % | **1.94 %** (510 of 26 292; wp25 1.98 %): met |
| Pre-first-trade orders priced inside the collar (new) | **0 rejects** among the 5 823 orders acked or rejected before each symbol's first trade (wp25 5 801, 0), from 159 gateways in both runs; 105 164 acks and rejects in the 60 s after the run's first trade (wp25 106 446): met |
| No unexplained new WARNING template | verdict §7: **none** new against wp25: met |

Method: `verdict.py` and `analyze.py` for the gauges and templates;
the audit's `system.gateway_auth`, `risk.kill_switch`,
`risk.kill_switch_ack`, `order.fill` and `system.recovery_item` lines of
audit part 2 (23:02–23:10Z) for the restart; stats `order_events` and
`trade_log` for the last events, H4's split and the pre-trade orders;
`market_sim_state.json` against clearing's last trade for the end gap;
log.db for pm-market-sim *(measured)*. The scripts are in the session
scratchpad.

### 27.2 Observations

- **The `f35feb2ad` path is not exercised by this configuration.** The
  fix only matters when the books are empty and there is neither a trade
  nor a previous close (`-nomm`, or a market maker that failed). The soak
  has market makers, so day 1's first orders come off their seed quotes as
  before: 5 823 orders before the first trades (wp25 5 801). The soak shows
  the change does not alter the normal case; the empty-book case is covered
  by the unit tests of the commit, not by a soak.
- **Amends.** 164 720 amends acknowledged (wp25 163 603); 0 reject reasons
  mention a whole number, a fraction or the price grid.
- **Halts.** The monitor records 3 124 HALT events (wp25 3 236, wp24
  2 996); `halts.py` first found 3 045 (L1 2 956, L2 84, L3 5; after WP-SK01
  3 124 (L1 3 035), the monitor's figure), reopen no-cross
  33 of 3 041 (after WP-SK01 33 of 3 117) (**1.1 %**, wp25 1.5 %). §25's 2 267 for wp25 was too low:
  `halts.py` globs only `audit-*.log` (`tools/soak/halts.py:14`) and skips
  the archived `.zst` day, which held wp25's first three hours; here it
  held 5 minutes (3 045 against the monitor's 3 124) *(by inspection)*.
  Tool finding T1.
- **Lags** (wp25 in brackets): `stats.feed_lag_ms` p99 706 ms (630),
  `audit` 224 (175), `clearing` 369 (317), `engine.queue_ms_p99` 336
  (337), `engine.handle_us_p99` 2 939 µs (2 962), swarm lag p99 49–55 ms
  (42–49). `gwy.order_ack_ms_p99` of pm-alf-gwy is **294 ms (164)**, max
  534 ms (421), with the same number of slow minutes (84 of 2 042 at
  ≥ 90 ms, wp25 78 of 2 043) and the engine side unchanged. Not
  attributed: 2.4 % more engine messages (6.39 M, wp25 6.24 M) do not
  explain a longer tail, and no criterion covers it. A look is justified
  if wp27 shows it again.
- **`INTERNAL_ERROR` in the AI stop summaries** 7 231 (wp25 7 090): orders
  sent during the 63 s outage, as since wp20.
- **Warnings.** 517 `GATEWAY_SHUTDOWN` and 379 "session lost" lines from
  pm-ai-swarm, 78 "cancel … never answered" (AI007 and others, the
  outage), 8 "OCO … sending it again": all at the engine restart. 18 MM01
  quote rejections "Spread 21 ticks exceeds max 20".
- Forensics INFO counts against wp25: H2 284 unexplained lasting jumps
  (246), H3 135 spikes (136), H4 80 measured, median 94 % after 60 s and
  102 % after 300 s, 8 below half (wp25 104 %, 105 %, 9), H5 3 113 352 orders
  in 51 combinations (3 108 810, 57).

No finding in the engine, the swarm or the oracle.

### 27.3 Work packages (proposed)

| WP | Fixes | Kind | Tests (fail today) |
|---|---|---|---|
| WP-SK01 | T1: `halts.py` reads the archived `audit-*.log.zst` days | tool | a data dir with one `.zst` day and one plain part: `halts.py` counts both. **Done 2026-12-18, uncommitted**: `tools/soak/halts.py`, `tests/test_soak_tools.py::test_halts_reads_an_archived_zst_day_and_the_plain_parts`; it now gives 3 236 for wp25 and 3 124 for wp26, the monitor's HALT counts |

No decisions open. The next soak is still the rc1 gate (WP-REL12).

## 28. wp27 soak — planned 2026-12-18 21:50

A regression soak after the audit part compression (EduMatcher-Audit-Part-Compression.md,
PC1-PC5): `pm-audit` now compresses each 256 MB part to `audit-D.N.log.zst`
within seconds of closing, by its low-priority archiver child, and the
midnight archive is built from compressed parts. PC6 measured it at real
speed with 100 traders for two hours (§ PC6 of that plan); this is the first
run with 300 traders, at speed 24, across midnight and through two restarts.
Same setup as wp25 (§24) so the runs compare line by line. Not the rc1 gate
(WP-REL12).

| Item | Value |
|---|---|
| Image | `localhost/edumatcher-ai-sim:0.92.1-wp27` from commit `7f8ee9d75` (HEAD, PC5), built 2026-12-18 21:00 by `tools/soak/build-image.sh wp27` (image id `73b2e817b971`, the same as the PC6 run's). The uncommitted PC6 changes (the snapshot `_pin` fix and docs) are not in it; no soak path uses them |
| Run | 2026-12-18 21:50 → 2026-12-19 04:50 CET (7 h, 300 traders, `EM_SPEED=24`); forensics until about 05:40. Run root `~/soaks/wp27-runs`, timer `edumatcher-wp27-soak` |
| Phases | Start minute :50, as wp25: continuous trading :51:39–:07:54 of each hour; 23:51:39–00:07:54 crosses midnight |
| Kill 1 | `pm-engine` SIGTERM, `long`, requested 00:02: down ~60 s, inside the session that began before midnight (the X62 case), and two minutes after the wall-clock midnight at which pm-audit closes 2026-12-18 and archives it from its compressed parts |
| Kill 2 | `pm-alf-gwy` SIGTERM at 02:57, ~5 minutes into a session. Alternating with wp25/wp26's market-sim kill; last done in wp22 |
| Audit watcher | `~/soaks/wp27-watch/auditwatch.py` (a copy of the PC6 watcher) samples `audit/` every second and the footprint every 30 s into `~/soaks/wp27-watch/wp27-audit-*.csv` |
| Host | Idle (load 0.4), 609 GB free. Full suite on this tree at 20:40: 17 819 passed, 2 skipped; `make test-e2e` 50 passed; `tools/verify_audit_trail.sh` passed |

**Pass criteria.** As §24, compared with wp25 (§25) and wp26 (§27):

- Forensics **53 PASS + 6 INFO** with 2 engine starts; A5 (audit
  completeness) reads the day archive of 2026-12-18 and the compressed parts
  of 2026-12-19.
- Engine restart: H6 `down_s` ≥ 55 s, `missing` empty; 0 `MAX_ERRORS`; every
  AI gateway holding orders KILLs within 2 s of its first logon; 300
  SHUTDOWN checkpoints; scheduler one "engine restarted; bringing it from
  CLOSED".
- Gateway restart: the engine applies CANCEL_ALL to every AI session (C13
  passes); pm-alf-gwy back within about a minute and every AI session logged
  on again within about 70 s of that.
- STOP_LIMIT collar refusals ≤ 3 % of stop-limits sent.
- **New for PC1-PC5:**
  - Every closed part is compressed: at any sample at most one plain part
    (two only if a part closes while the previous one is still being
    compressed), each plain part gone within 30 s of appearing; at the end
    no plain part but the last one closed.
  - `audit.parts_compressed` equals the number of parts closed;
    `audit.archive_errors` 0; `audit.archives` 1 (2026-12-18, at midnight),
    with its manifest entry, and `pm-audit-cli verify` passes on the data dir
    after the stop.
  - The audit's disk use stays under the compressed parts plus the active
    file plus two plain parts in every footprint sample.
  - The archiver child costs the exchange nothing visible: engine
    `handle_us_p99`, `queue_ms_p99`, the recorder lags (`audit`, `stats`,
    `clearing`, `swarm.feed_lag_ms`) and `gwy.order_ack_ms_p99` no worse than
    wp26 beyond its own run-to-run spread.
- No new WARNING template against wp26 that this section does not explain.

Analysis: `poetry run python tools/soak/verdict.py ~/soaks/wp27-runs --previous ~/soaks/wp26-runs`,
then the soak skill's steps and the audit criteria from the watcher's CSVs
and `metrics.db`.

## 29. The wp27 soak — analysed 2026-12-19

| Item | Value |
|---|---|
| Image | `localhost/edumatcher-ai-sim:0.92.1-wp27`, commit `7f8ee9d75` (PC1-PC5), as planned in §28 |
| Run | 2026-12-18 21:50:41 → 2026-12-19 04:50:54 CET, 7 h; forensics until 05:40:12 (exit 0) |
| Restarts | `pm-engine` SIGTERM 00:03:07 (`long`), down **63.4 s**, 6 968 orders restored in 0.25 s, back in phase 0.79 s, all sessions back 1.01 s, first trade 0.76 s (H6). `pm-alf-gwy` SIGTERM 02:57:48 (`short`), listening again 02:58:30 (**42 s**) |
| Health | 0 feed gaps (B7), 0 `AUTH_FAILED`, 292 `AUTH_REQUIRED` after the engine restart (wp26 35, wp25 632) |
| Audit | 14.8 GB written, 21.4 M records; 55 parts closed, 54 compressed, the 55th merged plain into the day archive; 1.24 GB on disk at the stop |
| Forensics | **53 PASS, 6 INFO, 0 FAIL**, as wp25 and wp26 |

Verdict: every §28 criterion is met. Two of the new audit criteria were
worded too tightly in §28 and miss in exactly the cases the design
intends (29.1, rows marked *as designed*). No finding.

### 29.1 The pass criteria of §28

| Criterion | Result |
|---|---|
| 53 PASS + 6 INFO, 2 engine starts | **53 + 6**, 1 restart in H6: met. A5 read the 2026-12-18 day archive and the 35 compressed parts of 2026-12-19 |
| H6 `down_s` ≥ 55 s; `missing` empty | **63.4 s**; `missing` [], 0 discarded, 0 failed: met |
| 0 `MAX_ERRORS` | none in log.db or the container log: met |
| Every AI gateway holding orders KILLs within 2 s of its first logon | **300** KILLs after run 2's logons; logon → KILL p50 **0.33 s**, p99 0.54 s, max **0.55 s** (wp26 max 0.59 s): met |
| 300 SHUTDOWN checkpoints; scheduler restart line | **300** at 23:03Z and **300** at the stop; one "engine restarted; bringing it from CLOSED to the schedule": met |
| Gateway restart: CANCEL_ALL to every AI session (C13) | C13 **PASS**: met |
| pm-alf-gwy back within about a minute, sessions back within ~70 s | back after **42 s**; all 300 "ALF session restored" between 01:58:30.5Z and 01:58:40.5Z, **10 s** after it listened: met |
| STOP_LIMIT collar refusals ≤ 3 % | **1.82 %** (452 of 24 875; wp26 1.94 %): met |
| At most one plain part per sample (two while one compresses) | max **1** in 860 footprint samples: met |
| Each plain part gone within 30 s | 54 of 55 gone in 4–8 s (p50 6 s), the compressed part written 6 s after the close (p90 7 s). The 55th, `audit-2026-12-18.20.log` (212 MB, closed at midnight), lived **99 s**: a closed day's plain parts are left to `archive_day`, which reads them directly (`src/edumatcher/audit/archive.py:457`). *As designed*; §28 should have excluded the day's last part |
| No plain part at the end but the last one closed | none at 04:00Z (the watcher's last sample) or at the stop: met |
| `audit.parts_compressed` = parts closed | **54** = 19 compressed parts of 2026-12-18 + 35 of 2026-12-19 (the 55th went into the archive plain): met |
| `archive_errors` 0; `archives` 1 with manifest entry | **0**; **1**, `audit-2026-12-18.log.zst` 412 MB at 23:01:39Z, manifest line with 7 873 934 lines, 5.31 GB plain: met |
| `pm-audit-cli verify` after the stop | "OK: 1 day(s) in the manifest, 0 problem(s)" in 17 s: met |
| Disk use ≤ compressed parts + active + two plain parts | 859 of 860 samples. At 23:01:19Z, during the midnight merge, **1 101 MB** against a bound of 1 020 MB: the day archive (386 MB so far) is written while its 19 compressed parts and the plain 20th still exist. *As designed*; the right bound for that minute is the free-space rule of `020-audit-trail.md` (a quarter of the plain parts plus the compressed ones, 448 MB here, for a 412 MB archive). Peak of the run 1.37 GB at 03:21Z, against 14.8 GB written |
| The archiver costs the exchange nothing visible | wp26 in brackets: `engine.handle_us_p99` p99 2 811 µs (2 939), `engine.queue_ms_p99` p99 315 ms (336), `audit.feed_lag_ms` p99 233 ms (224), `stats` 738 (706), `clearing` 347 (369), swarm 46–54 ms (49–55), `gwy.order_ack_ms_p99` 216 ms (294). Merge minutes 22:59–23:02Z: queue p99 ≤ 98 ms, handle ≤ 2 494 µs, audit lag ≤ 73 ms, as before and after them: met |
| No unexplained new WARNING template | three new against wp26, all explained in 29.2: met |

Method: `verdict.py`, `analyze.py` and `halts.py`; the watcher's
`~/soaks/wp27-watch/wp27-audit-{events,footprint}.csv`; metrics.db
`counter_last` and `samples_1m`; `audit/manifest.jsonl`; `pm-audit-cli
--log-file ~/soaks/wp27-runs/300/audit.log verify`; the audit's
`system.gateway_auth`, `risk.kill_switch` and `system.book_checkpoint`
lines; log.db and the monitor's `PROCESS_STATUS` events for the gateway
kill; eod.db `eod_runs`. The scripts are in the session scratchpad
*(measured)*.

### 29.2 Observations

- **Midnight.** pm-audit closed `audit-2026-12-18.20.log` at 23:00:00Z,
  the archive's `.part` showed up at 23:00:19Z and the archive replaced the
  20 parts at 23:01:39Z: 99 s from the close, in continuous trading
  (the 23:51–00:07 session). The engine kill at 23:03:07Z came after the
  merge, so the two did not overlap. The 2026-12-18 day archive is
  412 MB for 5.31 GB of plain lines (7.8 %), at the same level 9 as the
  parts (`audit/archive.py:35`); its 19 compressed parts held 395 MB before
  the merge, the plain 20th 212 MB.
- **New WARNING templates** against wp26:
  - 2 196 "cannot reach ALF gateway … Connection refused" from pm-ai-swarm,
    all 01:57:48–01:58:30Z: the gateway kill (wp26 killed pm-market-sim
    instead). With them 895 `GATEWAY_SHUTDOWN` and 800 "session lost"
    lines, from both restarts.
  - 4 "reject breaker tripped; pausing 5s" (AI066, AI299 twice, AI135),
    23:03:23–23:03:55Z: during the engine outage.
  - 1 "`--on-close command exited 3`" at 23:09Z (00:09 CET): pm-eod's
    "the close snapshot of 2026-12-18 changed after it was settled (the
    date closed again)". The same warning as wp25 (§25), which also started
    at :50 and so also closes one date twice; wp26 started at 23:55 and
    did not. Exit 3 = warnings.
- **`INTERNAL_ERROR` in the AI stop summaries** 10 632 (wp26 7 231). This is
  pm-alf-gwy's mapping of `ENGINE_UNAVAILABLE` (`alf_gwy/protocol.py:54`,
  raised when the PUSH to the engine is full, `gateway.py:2569`).
  `gwy.errors_total` counts **32 906** errors, all in 23:03–23:04Z (wp26
  30 577, also all in those two minutes); none at the gateway kill. Orders
  sent during the 63 s outage, as since wp20.
- **`AUTH_REQUIRED`** 292 from 84 gateways, all at 00:04 CET (wp26 35 from
  32, wp25 632 from 129): orders that reached the restarted engine before
  their logon. The count varies by an order of magnitude from run to run.
- **Lags.** The longer `gwy.order_ack_ms_p99` tail that §27 left open (wp26
  294 ms against wp25 164) is 216 ms here, max 538 ms, 84 slow minutes of
  2 043 as in wp26. `engine.queue_ms_p99` max 1 205 ms is the restart
  minute 23:04Z, as in wp26 (1 246 ms, same minute).
- **Halts.** 3 371 (L1 3 279, L2 90, L3 2), the monitor's count;
  reopen no-cross 46 of 3 362 (**1.4 %**, wp26 1.1 %, wp25 1.5 %).
- Forensics INFO against wp26: H2 241 unexplained lasting jumps (284), H3
  136 spikes (135), H4 79 measured with median 102 % after 60 s, H5
  3 089 553 orders in 50 combinations (3 113 352, 51). Engine messages
  6.42 M (6.39 M).

No finding in the engine, the swarm, pm-audit or the oracle.

### 29.3 Work packages

None. The PC6 changes (the snapshot `_pin` fix, docs) are committed in
`47ee35996` after this image was built; no soak path uses them. The next
soak is the rc1 gate (WP-REL12); its audit criteria should take the two
corrections of 29.1 (the day's last part is merged plain; the merge minute
needs the free-space rule, not the two-part bound).
