# EduMatcher — trading across midnight (workplan)

Status: wp19 soak analysed 2026-12-13 (§1–§2). Finding X62 (engine) and
one minor sim-output finding (§2.2). Option A chosen 2026-12-13 (§3).
WP-MN01 done 2026-12-13, uncommitted (§5); its two additions confirmed by
Johan (§6). WP-MN02 done 2026-12-13, uncommitted (§7). New pre-existing finding
X63 (§7), cause found, WP-MN04 (§8). WP-MN03 done 2026-12-13, uncommitted
(§9). WP-MN04 done 2026-12-13, uncommitted (§10). §8's product question decided:
every PRE_OPEN seeds again, centred on the last trade; WP-MN05 done 2026-12-13,
uncommitted (§11). Open: a midnight soak with an engine restart after midnight.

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
