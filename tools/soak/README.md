# Soak tools

A soak runs the whole exchange with the AI swarm in one container for hours,
then checks the records it left (`pm-sim-forensics`). These tools are the ones
wp5–wp21 used, kept here so they are versioned with the code they measure
(Midnight workplan WP-MN23, decision D7).

| File | What it does |
|---|---|
| `build-image.sh NAME [COMMIT]` | Builds `localhost/edumatcher-ai-sim:<version>-NAME` from a clean `git archive` of COMMIT (default HEAD), never the working tree; labels it with the commit |
| `run.sh --root DIR --image IMAGE [...]` | One soak: start, sample CPU/RSS/disk and per-thread CPU, timed SIGTERMs (`--kill`; with `long` as a fourth word the process stays down ~60 s instead of 0–60 s by chance), stop, forensics. `--help` lists the options |
| `thread_sampler.py` | Per-thread CPU ticks of every container process (started by `run.sh`) |
| `verdict.py ROOT [--previous ROOT] [--watch DIR --previous-watch DIR]` | The standard verdict, against the previous run: forensics, lags, restarts (H6), logons, collar refusals by order type, AI stop summaries, new WARNING templates; then the checks every release analysis redid by hand (WP-REL29): the p99 of the per-minute maxima and the highest minute per run hour, the engine queue at each open, collar refusals static and dynamic with the worst gateway-day, MM01's quotes and trades against the bands in audit order and the backstop reference, and the WAL frame gauge and (with `--watch`, walwatch.sh's directory) the WAL file sizes. About 3 minutes for a 7-hour run; `--no-audit` skips the two audit sections. Run with `poetry run python` |
| `analyze.py ROOT N` | The longer dump: every gauge, counters, monitor events, WARNING templates, per-thread CPU |
| `halts.py DATA_DIR` | Circuit-breaker halts, their wall durations, reopen auctions and no-crosses |
| `acklat.py < lines` | Order round trip from audit `order.ack` lines (`zstdgrep -ah '\[order.ack\.' DATA_DIR/audit/*.log* \| python3 acklat.py`; `zstdgrep` reads the plain and the compressed parts and the day archives); `gwy.order_ack_ms_p99` measures this live now |

## A soak, step by step

```bash
# 1. Image from a committed tree (the soak tests one commit).
tools/soak/build-image.sh wp22

# 2. Schedule it (a transient systemd timer survives the terminal closing).
root=$HOME/soaks/wp22-runs
systemd-run --user --unit edumatcher-wp22-soak --on-calendar '2026-12-15 20:50' \
    /bin/bash -c "exec $PWD/tools/soak/run.sh --root $root \
        --image localhost/edumatcher-ai-sim:0.92.0-wp22 \
        --kill '2026-12-16 00:02 bin/pm-engine engine' \
        >> $root.log 2>&1"

# 3. Follow it.
cat $root/status                     # START, KILL, AFTER, FORENSICS, COMPLETE
podman exec edumatcher-soak-wp22-runs-300 pm-opctl-cli list

# 4. Judge it, against the previous soak.
poetry run python tools/soak/verdict.py $root --previous $HOME/soaks/wp21-runs
```

## Protocol

These rules come from the soak campaigns' lessons
(`docs-design/reviews/EduMatcher-Soak-Lessons-Learned-2026-12.md`, R9; Midnight
workplan §16.1):

1. **One change per soak.** Write down beforehand what the soak is to confirm
   and its pass criteria.
2. **Every soak restarts something.** One `pm-engine` SIGTERM during continuous
   trading, after midnight in the session timezone. On alternate soaks, also
   kill `pm-market-sim` or a gateway. Most of wp19–wp21's findings showed only
   around a restart or a new day (L1).
3. **Criteria as ratios with their mechanism.** For example "STOP_LIMIT collar
   refusals ≤ 3 % of stop-limits sent, races against the engine's last
   trade", not "near 0" (L5).
4. **Leave the host alone.**
   - No `pytest` while a soak runs; it shares the CPUs and shows up as
     latency and recorder lag. If you must, pin it with `taskset`.
   - Before starting, check the load (`uptime`), the free disk (about 20 GB
     for a 7-hour, 300-trader run) and that no other soak container is running.
5. **Separate verdicts.**
   - *Correctness*: forensics FAILs, after checking each against the oracle.
     In wp20 and wp21, 9 of 11 FAILs were oracle bugs.
   - *Completeness*: B6, B7, feed gaps.
   - *Latency*: the lags of `verdict.py` section 2.
6. **Read every FAIL before calling it.** A FAIL may be the engine's or the
   oracle's. Reproduce it on the data dir with `pm-sim-forensics --check ID`
   before writing a work package.
7. **Prices.** `clearing.trade_events.price` is already in ticks; stats'
   tables hold display prices.
8. **Storage.** On btrfs, `run.sh` turns copy-on-write off for the run root
   (`chattr +C`) before any file is made in it, and writes the filesystem and
   attributes to `status` (`storage fs=btrfs attrs=…C…`). Copy-on-write made
   the recorders' database checkpoints and `pm-audit`'s fsync 2–3 times
   slower, more so as the run went on. Every soak up to rel14
   (2026-12-21) ran with it on, so their recorder lags
   (`audit`/`clearing`/`stats.feed_lag_ms`) do not compare with later runs
   (Release workplan §9).
