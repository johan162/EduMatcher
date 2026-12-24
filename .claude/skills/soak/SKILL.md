---
name: soak
description: Plan, build, schedule, follow and analyse an EduMatcher soak (the whole exchange plus the AI swarm in one container for hours, then pm-sim-forensics), with the tools in tools/soak/, and write the analysis up as a workplan section with findings, decisions and work packages. Use when asked to prepare, start or schedule a soak or sim run, check on a running one, or analyse a finished one ("the soak is done, analyse it").
---

# Soak (EduMatcher)

A soak runs the exchange and 300 AI traders in one container (image
`edumatcher-ai-sim`) for hours at `EM_SPEED=24`, so **one wall hour is one
trading day**. When it stops, `pm-sim-forensics` checks the records the run
left against each other. The tools live in `tools/soak/`; read
`tools/soak/README.md` first. Supporting files in this skill, to read as
well:

- `data-sources.md`: every file and store a run leaves, what each one is
  for, and which clock its timestamps use.
- `report-template.md`: how to write up and present the analysis.

The lessons behind this skill are in
`docs-design/reviews/EduMatcher-Soak-Lessons-Learned-2026-12.md` and the
Midnight workplan §13, §15 and §16 (`docs-design/EduMatcher-Midnight-Workplan.md`).
Those are the wp20 and wp21 analyses; match their style.

## Ground rules

- **Follow the user's CLAUDE.md.** Never commit. Poetry commands. Scratch
  scripts go in the session scratchpad, never in the repo.
- **Leave the host alone while a soak runs**: no `pytest`, no forensics
  re-runs, no image builds. Host CPU shows up in the soak as latency and
  recorder lag. Run the full suite *before* the soak starts, and say so in
  the plan.
- **Open stores read-only**: `sqlite3.connect(f"file:{p}?immutable=1",
  uri=True)` from Python. The host has no `sqlite3` CLI.
- **The shell prints a zoxide warning on every command.** Ignore it; filter
  it out of long outputs.
- **No guessing in the analysis.** Every number comes from a query or a
  script, and every cause is reproduced on the data or shown by inspection
  with `file.py:line`. Say which.

## 1. Plan

Write a section in the workplan that owns the soak (for example "§N. wp22
soak — planned <date>"). It names:

- **The image's commit**, and what the soak is to confirm: the work packages
  since the last soak, one theme per soak.
- **The timed kills.** Every soak kills `pm-engine` with SIGTERM during
  continuous trading. A midnight soak does it after midnight in the session
  timezone (Europe/Stockholm). On alternate soaks, also kill `pm-market-sim`
  or a gateway. `EM_RESTART_DEAD=1` restarts the process within a minute,
  at a phase nobody controls (wp22: engine down 24 s, gateway 14 s); add
  `long` as the kill's fourth word to keep it down ~60 s
  (`--kill 'DAY HH:MM bin/pm-engine engine long'`), e.g. to test what
  clients do during an outage. pm-mm-bot restarts with the engine.
- **When to kill.** At speed 24 each sim day takes one wall hour, counted
  **from the run's start minute**, not from the clock hour:
  - pre-open and the opening auction come right after the start minute;
  - continuous trading runs from start + 1:39 to start + 17:54 of each hour;
  - the close comes at about start + 18:00;
  - the rest of the hour is CLOSED.

  wp21 started at 10:00, so its continuous phases ran :01:39–:17:54. wp20
  started at 20:50, so its ran :51:39–:07:54, and one of them crossed
  midnight (23:51:39–00:07:54). Aim for about 5 minutes into a continuous
  phase, and check the minutes against the last run's `session.state` lines
  in the audit.
- **Crossing midnight.** The hard case is a session that *starts before*
  midnight and is restarted *after* it (X62). Only a start minute near :50
  puts a continuous phase across midnight. A run that starts on the hour has
  no session spanning midnight, and one that starts after midnight tests no
  date change at all.
- **Pass criteria** written as ratios with their mechanism, each checkable
  by a query, e.g. "STOP_LIMIT collar refusals ≤ 3 % of stop-limits sent",
  not "near 0". A clean forensics run is **53 PASS + 6 INFO** (59 checks;
  H1–H6 are INFO, never FAIL).

## 2. Build and schedule

```bash
tools/soak/build-image.sh wpNN            # from HEAD's committed tree
```

It builds from `git archive`, so uncommitted changes are **not** in the
image. If the user wants them tested, they commit first; say so. Record
the image tag and commit in the plan.

Schedule with a transient user timer, so the run survives the session:

```bash
root=$HOME/soaks/wpNN-runs        # or the run root the user names
systemd-run --user --unit edumatcher-wpNN-soak --on-calendar 'YYYY-MM-DD HH:MM' \
  /bin/bash -c "exec $PWD/tools/soak/run.sh --root $root --image <tag> \
     --kill 'YYYY-MM-DD HH:MM bin/pm-engine engine' >> $root.log 2>&1"
systemctl --user list-timers edumatcher-wpNN-soak.timer
```

Defaults: 300 traders, 7 hours, forensics about 50 minutes after the stop.
The run needs about 20 GB of disk.

## 3. Follow

`$root/status` is the timeline: START, PLANNED KILL, KILL, AFTER (a process
list two minutes after each kill), FORENSICS, FORENSICS_EXIT, COMPLETE or
FAILED. Also:

- `podman ps`;
- `podman exec edumatcher-soak-<root name>-300 pm-opctl-cli list` (a process's
  uptime shows whether it restarted);
- `$root/300-after-<label>-kill.txt`.

When the user asks how it is going, report from these files; do not
predict.

## 4. Analyse

Do it in this order:

1. **The verdict.** `poetry run python tools/soak/verdict.py $root --previous
   <last run root>`, with `--watch <watcher dir> --previous-watch <its dir>`
   when walwatch.sh ran (about 3 minutes; `--no-audit` skips the audit
   passes). Sections 8-12 are the checks the release analyses redid by hand:
   use them, and write a new scratch script only for what they do not
   cover. Then
   `python3 tools/soak/analyze.py $root 300` for every gauge, monitor events,
   WARNING templates and per-thread CPU. `python3 tools/soak/halts.py
   $root/300` gives breakers and reopens.
2. **Forensics**: `$root/300-forensics/report.md` and `findings.json`.
   - **Every FAIL is a question, not a verdict.** Decide whether the engine
     or the oracle is wrong (in wp20/wp21, 9 of 11 FAILs were the oracle).
     Read the check's code in `src/edumatcher/sim_forensics/checks/`, take
     one sample, and follow it through the audit and the stores.
   - Reproduce a fix by re-running only that check:
     `poetry run pm-sim-forensics --data $root/300 --out <scratch> --check ID`.
     Never re-run the whole suite (about 50 minutes).
3. **The pass criteria**, one by one, each with the query that answers it.
4. **The restart**: H6's row (down time, restore, back in phase, sessions
   back, first trade), the engine's `engine start (run N)` WARNING, and the
   gateways' "all N session(s) … are back in … s" line.
5. **Lags and load**: against the previous run, and against what the host
   was doing (daytime runs share it with the user).
6. **Anything new**: section 7 of the verdict (new WARNING templates),
   unexplained counts, and a number that changed a lot from the last run.
   Chase each one until it is explained or becomes a finding.

### Traps (each one cost an earlier analysis time)

- **Which clock.**
  - `stats.order_events.ts` is when pm-stats *stored* the row; it ran up to
    3 s behind at bursts (X70). Use the row's `msg_id`, a ULID minted by the
    engine (`sim_forensics/checks/ops.py` `ulid_ns`).
  - `metrics.counter_last.ts` is pm-monitor's flush time.
  - An audit line's time is pm-audit's write time.
  - `clearing.trade_events.ts_ns` and payload `ts_ns` are the engine's.
- **Prices.** `clearing.trade_events.price` is already in **ticks**; stats
  tables hold display prices. Reject reasons quote ticks.
- **pm-engine ships only WARNING and above to log.db.** Its INFO lines are
  only in the container's own log. Restart figures are in the audit
  (`system.startup_recovery`, `system.recovery_item`) and the
  `engine start (run N)` WARNING.
- **Substring matches.** `STOP/DAY` also matches `TRAILING_STOP/DAY`, and
  `order.ack.AI1` also matches `AI10`. Anchor your patterns.
- **An accepted logon is no proof** that a participant is back. In wp20 the
  restarted engine accepted queued logons and then refused the real ones for
  3 minutes (X69).
- **`SESSION_LOST`** is sent at an engine restart *and* when the gateway's
  probe finds a session the engine dropped.
- **Restart side effects.** A process restart resets topic sequences to 1:
  pm-stats and pm-md-gwy log "publisher restart" at INFO, which is not a
  gap. AUTH_REQUIRED refusals right after the restart are orders that
  arrived before their logon; the engine is right.
- **Expected noise.** "Slow dispatch … in CLOSED", about 5 per 10 minutes
  overnight, is a known pattern. Look for changes against the previous run,
  not for absolute counts.
- **`pm-eod` exit 3** means warnings, not failure.
- **Storage changed after rel14.** From WP-REL16 on, `run.sh` turns btrfs
  copy-on-write off for the run root (the `storage` line in `status`). The
  soaks up to rel14 ran with it on, and their recorder lags are 2–3 times
  higher at the opens and grow over the run (Release workplan §9). Compare
  lags only between runs with the same `storage` line.

## 5. Write up and present

Follow `report-template.md`:

1. Write the analysis section into the workplan.
2. Propose test-first work packages for each finding.
3. Put the decisions that are genuinely the user's in a table, with a
   recommendation.
4. Update the project memory: one line on what the run showed and what is
   open.
5. Hand over in chat, briefly: the verdict first, then the criteria table,
   then findings and decisions.
