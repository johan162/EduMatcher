# Running It for Weeks

!!! note "Learning objectives"
    After reading this chapter you will be able to:

    - Prepare the simulation to run unattended for a month or more
    - Say what grows on disk, by how much, and where it stops growing
    - Check its health in a minute a day, and know what the container repairs
      by itself
    - Back it up, upgrade it and restart it without losing the market's history

## Before you leave it

| Check | Why |
|---|---|
| **Pin the version**: `EM_VERSION=<release>` in `.env` | `latest` changes with every release; a restart would bring a different exchange |
| **Free disk**: at least 50 GB for the default 100 traders, more for 300 | See [What grows](#what-grows) and [The nightly backup](#the-nightly-backup) |
| **The machine stays awake** | A laptop that sleeps stops the market; nothing trades while it sleeps, and the day's schedule resumes when it wakes |
| **It starts again after a reboot** | Docker: make Docker start at boot (Docker Desktop: *Start when you sign in*; Linux: `systemctl enable docker`), and the containers follow. Podman does not start containers at boot by default: run `./edumatcher.sh start` after a reboot, or set that up yourself |
| **The trading hours** are the ones you want | They follow the configuration's `locale.session_timezone` (`Europe/Stockholm` in `s300-sim`), not `TZ` and not your computer's clock |
| **`EM_START` is not set** | It would send the calendar back at every restart |

## What the container repairs by itself

| Event | What happens |
|---|---|
| A process dies | Restarted within a minute; the container log notes it (`docker logs edumatcher-sim`). The market maker can take up to four: the engine keeps its old session until it misses three heartbeats, a minute apart, and refuses the new one until then |
| The container dies or the machine reboots | Docker restarts it (`restart: unless-stopped`; with Podman, after a reboot, `./edumatcher.sh start`); the exchange redeploys nothing, keeps its data and starts the profile again |
| The engine restarts during trading | The AI traders and the market maker log on again; the engine restarts flat (positions from zero, resting orders restored) and `CLOSED`. Each AI trader cancels the orders it had (`KILL`, sent after every reconnect) before it trades again. The scheduler sees the engine start and brings the market back to the current phase within seconds (`engine restarted; bringing it from CLOSED to the schedule` in its log) |
| The market model restarts | It continues from the values it saved at most 10 seconds earlier |
| Daylight saving time changes | The scheduler re-reads the wall clock every half second; the next phase happens at the right local time |
| A holiday | No trading that day; nothing to do |

## What grows

The data directory grows during each trading day and stops growing after
about a week, when the oldest records start to be deleted. What the `ai-sim` profile
keeps:

| File | Kept | Notes |
|---|---|---|
| `audit.log`, `audit/` | 7 days of archives | Every bus message, written in 256 MB parts during the day: the biggest writer by far. Each part is compressed, about 12 to 1, a few seconds after it closes, and at midnight the day's parts become one archive |
| `stats.db`, order events | 1 day; your students' own 7 days | Most of `stats.db` |
| `stats.db`, trades and price snapshots | 7 days | |
| `stats.db`, daily statistics | for good | about 1 MB a month |
| `clearing.db`, trades | 7 days, pruned at every close | |
| `clearing.db`, positions and daily summaries | for good | small |
| `log.db` | 30 days | |
| `backup/` | the last 2 days | compressed `clearing.db` and `eod.db` ([below](#the-nightly-backup)) |
| `settlement/`, `eod.db`, `ai_swarm/` | for good | a few hundred KB a trading day |

**Measured.** In seven-hour container soaks of release 0.86.2 at
`EM_SPEED=24` (seven trading days in seven hours of wall time), the data
directory peaked at about **7.8 GB with 100 traders** and about **18 GB with
300**. The 100-trader run crossed midnight: its 5.8 GB of audit parts
compressed to 0.44 GB, and the directory ended at 3.6 GB. (Those runs did
not last long enough for the seven-day deletions to start; disk grows per
wall-clock hour, not per trading day, see below.)

**Measured at real speed.** With release 0.92.0 and the default 100
traders (budget 156, about 7,500 trades a minute), the data directory grew
by about 88 MB a minute of continuous trading:

| Writer | Growth a minute | A trading day (6.5 h) | Kept, so it levels off at about |
|---|---|---|---|
| `audit.log`, `audit/` parts | 75 MB written, 6 MB on disk | 29 GB written, about 2.4 GB on disk once its parts are compressed | 12 GB of archives (7 calendar days) |
| `stats.db` order events and their indexes | 13 MB | 5 GB | 5 GB (1 day) |
| `stats.db` trades | 3.5 MB | 1.4 GB | 7 GB (7 calendar days) |
| `clearing.db` trades | 4 MB | 1.5 GB | 8 GB (7 calendar days) |

So after a week the directory holds **about 30 GB** in the morning and
**about 35 GB** on a weekday evening. On top of that, the nightly backup
briefly needs room for an uncompressed copy of `clearing.db` (below). Keep
at least **50 GB free** for 100 traders and more for 300, and **check the
real figure after the first week** with `du -sh data`. These rates are from
one 16-minute run, extrapolated; a whole week at real speed has not been
measured.

**The audit at real speed.** In a two-hour real-speed run of release 0.92.1
with the default 100 traders, the audit wrote 7.9 GB and never held more
than 0.9 GB on disk: the compressed parts, the active `audit.log` and, for
about 6 seconds after each part closed, that one part uncompressed. It
wrote about 170 MB a minute just after the open, falling to about 35 MB a
minute two hours later, so the 29 GB of a whole day above is likely on the
high side. To use less disk, lower the swarm's `budget`
([Tuning the Traders](../part-2-how-it-works/060-tuning-the-traders.md#the-swarm))
or the audit's `--keep-days`.

**Disk at a faster calendar.** The exchange's work, and so the growth, is
per wall-clock second, not per trading day. At `EM_SPEED=24` a trading day
writes a twenty-fourth of what a real one does, but 24 of them pass in a day,
and the share of the wall-clock time spent trading is the same at any speed
(6.5 hours of every 24, less weekends). So the disk fills at the same rate
per real day at any speed. The seven-day deletions go by the wall
clock, so a fast run keeps many more trading days.

## A minute a day

From `~/.edumatcher-sim`:

```bash
./edumatcher.sh status       # the containers, then one row per process
du -sh data                  # how big the data directory is
df -h .                      # how much disk is left
```

Look for:

1. every process `running`;
2. the disk free comfortably above what the next weeks need;
3. once a week, `docker logs edumatcher-sim 2>&1 | grep Restarting` (with
   Podman, `podman logs`). The same process restarting every day is worth a
   look in its log;
4. one daily summary file per trading day in `data/ai_swarm/`, and one
   folder per trading day in `data/settlement/`.

(From a repository checkout, `make sim-status` in `deployment/docker` prints
the same.)

## The nightly backup

After each close `pm-eod` backs up the money record into `data/backup/<date>/`
(compressed; see
[End of day](../part-3-run-it/110-the-simulation-container.md#end-of-day)).
In the `ai-sim` profile this is deliberately light, because the simulation's
databases are big:

- **Two days are kept**, not the default seven (`--backup-keep-days 2`).
- **`stats.db` is not backed up** (`--backup-skip stats.db`). It is one of the
  largest files here, about 12 GB after the first week, and most of it is order events that are
  thrown away after a day anyway. What cannot be recreated is
  `clearing.db` (the trades) and `eod.db` (the balances), and those are
  backed up.

What the backup costs:

- To take a copy that is safe while a database is open, SQLite first writes an
  uncompressed copy next to the backup. The biggest one is `clearing.db`, about
  **8 GB** at the close after the first week, so the disk needs that much free
  *at the close*, on top of the steady state. The copy is deleted as soon as it
  is compressed.
- Two compressed backups of `clearing.db` and `eod.db` stay in `data/backup/`.
  How small they compress has not been measured for this set-up. **After the
  first week run `du -sh data/backup`** and add it to your disk estimate.
- `data/settlement/` grows by a few hundred kilobytes a trading day (a statement
  for every trader) and is never pruned.

To change this, edit the scheduler's `--on-close` in `emo-config.yaml`
(`./edumatcher.sh shell pm-opctl-cli init` writes the file; see
[Your own traders or process flags](../part-3-run-it/110-the-simulation-container.md#your-own-traders-or-process-flags)).
For example, add `--backup-skip clearing.db` to skip that backup as well, or
remove `--backup-skip stats.db` to back up everything (and keep about 12 GB
more free).

## Backups

The whole state is the install's `data` directory. To copy it consistently,
stop first:

```bash
./edumatcher.sh stop
tar czf sim-backup-$(date +%F).tgz data
./edumatcher.sh start
```

The market is closed at night and at weekends, which is a good time to back up. To restore,
stop, replace `data` with the backup's, start.

## Upgrading during a run

```bash
./edumatcher.sh update          # the newest release
./edumatcher.sh update 0.51.0   # ...or an exact one
```

Do it while the market is closed. The data directory is kept; the deployed
configuration stays as it was (a new release's version of `s300-sim` is
deployed only on a fresh data directory). If you wrote the profiles out with
`pm-opctl-cli init`, your `emo-config.yaml` keeps the old profiles too:
compare it with the new release's built-in ones
with this, which writes them to `/tmp/new/emo-config.yaml` in the container,
away from yours, and prints them:

```bash
./edumatcher.sh shell sh -c 'mkdir -p /tmp/new && EDUMATCHER_DATA_DIR=/tmp/new pm-opctl-cli init && cat /tmp/new/emo-config.yaml'
```

The folder must exist first: for a data directory that does not exist, the
commands fall back to `/data`, and `init` refuses to overwrite your copy.

## The evidence

The numbers in this chapter come from runs of the `edumatcher-ai-sim` set-up
recorded in the repository: a soak covering 34 trading days at accelerated
speed (`EM_SPEED=600`, under two hours), with every daily summary written,
memory within 5 % of where it started, and the market maker killed once on
purpose and back in under three minutes (`docs-design/reviews/ai-sim/`); and
the seven-hour soaks at 100, 300 and 500 traders for the disk, CPU and
memory figures (`docs-design/EduMatcher-Sim-Trader-Count.md`); and the
real-speed runs of release 0.92.0 for the disk growth per minute
(`docs-design/reviews/ai-sim/B9-remeasure-2026-12.md`).
