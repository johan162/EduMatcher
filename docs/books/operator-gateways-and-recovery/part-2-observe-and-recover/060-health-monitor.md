# Health Monitoring (`pm-monitor`)

<a id="pm-monitor-health-collector"></a>
<a id="pm-monitor-cli-health-query-cli"></a>

!!! note "Learning objectives"
    After reading this page you will understand:

    - What a health beacon is and which processes send one
    - How `pm-monitor` judges each process (HEALTHY, DEGRADED, HUNG,
      SILENT, DEAD, MISSING, STOPPED) and the exchange as a whole
    - How to start `pm-monitor`, configure it, and where `metrics.db` lives
    - What the thresholds watch and how breaches and events are reported
    - Every `pm-monitor-cli` command, its options and exit codes
    - How to troubleshoot the common situations



## Overview

`pm-opctl-cli list` answers "is the process there?": a PID and a TCP or
health-ping probe. It cannot tell a process whose main loop is stuck from one
that is working, it knows nothing about processes on other hosts, and it has
no history. `pm-monitor` answers "is the exchange working?".

Every long-running `pm-*` process sends a small **health beacon** every two
seconds: its memory, CPU, threads, how long ago its main loop last completed
an iteration, and its own counters (orders in, messages out, clients
connected, …). `pm-monitor` collects them, judges every process, turns the
counters into rates, watches thresholds, keeps history, and publishes a live
snapshot once a second.

| Component | Role | Type |
|---|---|---|
| **Health beacon** | Sent by a background thread in every long-running process to `pm-monitor` (ZeroMQ PUSH to port `5610`) | Built into each process |
| **`pm-monitor`** | Collector: judges health, computes rates, evaluates thresholds, stores history, publishes `health.snapshot` and `health.event` on port `5611` | Long-running process |
| **`metrics.db`** | History: samples, 1-minute roll-ups, daily totals, events | SQLite file in the data directory |
| **`pm-monitor-cli`** | Query tool: health, exchange status, event log | One-shot CLI |
| **[Operator Dashboard](070-operator-dashboard.md)** | The browser view of the same snapshot and history (`pm-dash-ui`) | Web app |

```mermaid
flowchart LR
    subgraph procs["Every long-running pm-* process"]
        ENG["pm-engine"]
        GW["gateways"]
        SVC["recorders, scheduler, index, bots …"]
    end
    ENG -->|"health.beacon (PUSH :5610)"| MON["pm-monitor"]
    GW -->|"health.beacon"| MON
    SVC -->|"health.beacon"| MON
    ENG -->|"engine bus :5556<br/>connects, halts, session"| MON
    MON -->|"appends"| DB[("metrics.db")]
    MON -->|"health.snapshot / health.event<br/>(PUB :5611)"| CLI["pm-monitor-cli"]
    MON -->|"PUB :5611"| DASH["operator dashboard"]
    CLI -->|"read-only"| DB
```

The beacon is sent from a background thread, not the main loop, that is the
point. When a main loop hangs, the thread keeps reporting with a growing
*loop age*, so `pm-monitor` can tell a hung loop (beacons arrive, loop stuck)
from a stuck interpreter (no beacons, process alive) from a dead process (no
beacons, no process). A beacon sent from the main loop would simply stop, and
silence cannot make that distinction.

A process never waits for `pm-monitor`: beacons are sent without blocking,
at most ten queue up, and when `pm-monitor` is down they are dropped and
counted. Starting the exchange without `pm-monitor` costs nothing.

### Which processes beacon

`pm-engine`, `pm-alf-gwy`, `pm-balf-gwy`, `pm-md-gwy`, `pm-ralf-gwy`,
`pm-dc-gwy`, `pm-api-gwy` (one per `--instance`), `pm-log-srv`, `pm-stats`,
`pm-audit`, `pm-clearing`, `pm-scheduler`, `pm-index`, `pm-market-sim`,
`pm-monitor` itself, and the participant bots `pm-mm-bot` and `pm-ai-swarm`
(shown in their own group; they never affect the exchange status).
Short-lived tools (the CLIs, consoles, viewers) do not.

## Starting `pm-monitor`

Every built-in `pm-opctl-cli` profile except `micro` starts `pm-monitor`,
right after `pm-log-srv` (so it can log) and before `pm-engine` (so the
engine's first beacons are received). Its profile entry checks it with
`pm-monitor-cli health -q`, so `pm-opctl-cli list` shows `healthcheck
passed` only when its collector loop is actually publishing.

To start it by hand:

```
pm-monitor [--log-level LEVEL] [-v|-vv] [-q]
           [--log-target server|stdout|file] [--log-file PATH]
           [--log-failover-timeout SEC] [--version]
```

There are no other flags: everything comes from the `monitor` section of the
deployed configuration ([Configuration](#configuration)). It binds
`127.0.0.1:5610` (beacons in) and `127.0.0.1:5611` (snapshots and events
out) by default, subscribes to the engine bus, and opens
`<data dir>/metrics.db`.

At start-up it logs, at INFO, the session timezone it judges "today" by:
the engine's `locale.session_timezone`, exactly as `pm-stats` does, so
"orders today" here and the statistics' daily rollup always agree.

It exits with code 1 when it cannot bind its ports, or in two cases when it
cannot use `metrics.db`:

- **Another `pm-monitor` already writes this `metrics.db`**: one
  `pm-monitor` per data directory; two would each add their own counts to the
  same daily totals.
- **`metrics.db` was recorded with another session timezone**: its daily
  totals would mean two different things. Put
  `locale.session_timezone` back, or move `metrics.db` aside to start a new
  history.

Any other failure to open `metrics.db` (a read-only or full data directory)
costs history, not monitoring: `pm-monitor` logs the error and runs on
without history, and the `metrics_store_errors` rule (below) shows it
DEGRADED until it is restarted with a usable data directory. A write that
fails later is counted the same way; while writes keep failing (a full
disk), `pm-monitor` holds the last ten minutes of 1-minute rows for the
next write that succeeds, and drops and counts older ones, so its memory
stays bounded.

With `monitor.enabled: false` it prints that monitoring is disabled and then
**idles** until stopped (exit 0), binding nothing and writing nothing. It does
not exit at once on purpose: the profiles run it, and the container restarts
dead profile processes every minute.

On SIGTERM it keeps collecting for 1.5 seconds, because `pm-opctl-cli stop`
and `docker stop` signal every process at once and their final beacons arrive
just after its own signal; it then records the last picture (every process
STOPPED) in `metrics.db` and exits.

### In the container

The image `EXPOSE`s 5610 and 5611, but no compose file publishes them: every
process that beacons runs inside the container, and the operator dashboard
reaches 5611 over the compose network. `EDUMATCHER_GATEWAY_BIND_HOST=0.0.0.0`
(set by the compose file) makes `pm-monitor` bind all interfaces inside the
container. Run `pm-monitor-cli` inside the container (`make shell`).

## How health is judged

Every second `pm-monitor` judges each process. The first matching rule wins:

| State | Means | Rule |
|---|---|---|
| **STOPPED** | Stopped cleanly | Its last beacon was the final one a process sends when it shuts down |
| **MISSING** | Expected but never seen | The active `pm-opctl-cli` profile runs it, and it has not sent a beacon since `pm-monitor` started (judged once `pm-monitor` has run for one silence period, 6 s by default) |
| **DEAD** | Gone | No beacon for `silent_after_beacons` × its beacon interval (6 s by default), and its process no longer exists. For a process on another host, which cannot be checked, after twice that |
| **SILENT** | Stuck, still there | No beacon for that long, but the process still exists: the whole interpreter is stuck, or beacons cannot reach `pm-monitor` |
| **HUNG** | Main loop stuck | Beacons arrive, but the main loop has not completed an iteration for more than `hung_after_sec` (5 s). While a process is still starting up (its loop has not run once yet) it gets 120 s instead. Time the whole process stood still (reported SILENT, after a `kill -STOP` or a suspended host) does not count |
| **DEGRADED** | Working, but something is off | A threshold on this process is in breach, for example `loop_age_ms` or `loop_lag_ms` (its loop more than 1 s late), `rss_growth_pct_1h` or `engine_handle_p99_us`. The `PROCESS_STATUS` event names the breach(es) |
| **HEALTHY** | — | None of the above |

A process that restarted (a new incarnation of the same name, instance and
host) shows a *restarted* badge for ten minutes. A process killed or stopped
by hand that the profile does not expect is forgotten after an hour without
a beacon.

**Exchange status**: the one-line answer:

| Status | When |
|---|---|
| **DOWN** | No `pm-engine` is running: it is DEAD, SILENT, HUNG, MISSING or STOPPED, or `pm-monitor` has never heard of one |
| **IMPAIRED** | Another expected exchange process is DEAD, SILENT, HUNG or MISSING, or STOPPED while the active profile expects it |
| **DEGRADED** | An exchange process is DEGRADED, or a threshold that belongs to no process (host CPU, memory or disk, the reject ratio, a book) is in breach |
| **OPERATIONAL** | Otherwise |

The participant bots never affect the exchange status. Without an active
profile (processes started by hand) every beaconing exchange process counts,
and nothing is MISSING.

## Thresholds and events

| Rule | Subject | Warn | Critical |
|---|---|---|---|
| `host_cpu_pct` | `host` | > 80 % | > 95 % |
| `host_mem_pct` (total − available) | `host` | > 80 % | > 92 % |
| `disk_free_pct` (data directory) | `host` | < 15 % | < 5 % |
| `engine_handle_p99_us` | the engine | > 5 000 µs | > 20 000 µs |
| `reject_pct_5m`: rejected over all inbound requests (orders, cancels, amends, quotes), judged from 20 requests in 5 min; `MARKET_CLOSED` rejects are left out (see below) | `exchange` | > 10 % | > 30 % |
| `rss_growth_pct_1h`: judged once a process has been watched for 10 min, only when the hour added at least 100 MB and each quarter of the hour (15 min) added at least a tenth of that growth. A leak grows across the whole hour; a step, such as memory filling over the first quarter of an hour of continuous trading, grows in one part of it and is not a leak. The percentage is of the RSS an hour ago, so a leak that goes on for hours shows a falling figure and eventually clears: watch the RSS chart, not only the alarm | a process | > 50 % | > 100 % |
| `heap_bloat_ratio`: a book's heap size over the size compaction tolerates; 1 is the limit | a symbol | > 1.5 | > 3 |
| `engine_queue_p99_ms`: how long orders waited before the engine began handling them, from the time their gateway sent them, 99th percentile over the engine's last minute | the engine | > 500 ms | > 2 000 ms |
| `stats_feed_lag_ms`: how far `pm-stats` runs behind the engine: the age of the oldest message it recorded since its previous beacon | `pm-stats` | > 10 000 ms | > 30 000 ms |
| `loop_age_ms` (fixed): time since the main loop last ticked | a process | > 1 000 ms | (HUNG) |
| `loop_lag_ms` (fixed): the longest gap between two ticks since the previous beacon | a process | > 1 000 ms | — |
| `slow_client_disconnects`, `api_dropped_events`, `api_throttled`, `stats_feed_gaps` (fixed) | a process | any increase in 5 min | — |
| `audit_archive_errors` (fixed): `pm-audit`'s archiver exited with an error | `pm-audit` | any increase in 5 min | — |
| `md_bus_gaps` (fixed): engine or `pm-index` messages that never reached `pm-md-gwy` (dropped at its receive buffer), so no CALF client saw them; `md.bus_gaps` counts them by topic family | `pm-md-gwy` | any increase in 5 min | — |
| `dc_feed_gaps` (fixed): fills of a watched participant that never reached `pm-dc-gwy` (dropped at its receive buffer), so its DC1 clients saw a `SEQ` gap; `gwy.feed_gaps` counts them | `pm-dc-gwy` | any increase in 5 min | — |
| `ralf_bus_gaps` (fixed): trades or end-of-day messages that never reached `pm-ralf-gwy` (dropped at its receive buffer); RALF numbers the lines it emits, so no client's `SEQ` shows the loss; `gwy.bus_gaps` counts them by engine topic | `pm-ralf-gwy` | any increase in 5 min | — |
| `audit_write_errors` (fixed): `pm-audit` could not write the trail (disk full, I/O error); the lines wait in memory and are retried every 300 ms | `pm-audit` | any increase in 5 min | — |
| `metrics_store_errors` (fixed): history `pm-monitor` could not write | `pm-monitor` | any increase in 5 min | — |

`reject_pct_5m` does not count requests the engine refused as
`MARKET_CLOSED`: neither the reject nor the request it answers is in the
ratio, and they do not count towards the 20 requests it needs. Agents and
clients that send an order in the last moments of the closing auction see the
session still open; if the order reaches the engine after the close it is
refused as `MARKET_CLOSED`. That is an ordinary race at the end of every
trading day, not a sign of trouble, and counting it made the exchange
DEGRADED a few minutes after the close, when the busy minutes had left the
window. Orders sent while the market is closed for longer are no race, but
they are not counted either; "Rejects today by reason" on the dashboard still
lists every `MARKET_CLOSED` reject, and the participants table's own reject
percentage still includes them.

The configurable rules take their levels from `monitor.thresholds`. A breach
is raised after five consecutive seconds over a warn level, so one noisy
sample, or one late loop iteration, is not a breach. Exceptions: a critical
level, an "any increase" rule and a loop already past the HUNG limit are
raised at once; `engine_handle_p99_us` and `engine_queue_p99_ms` wait 90
seconds, because their figures cover the engine's last minute and a burst of
a few slow messages holds them there for the whole minute. Both are also
judged only when they stand on at least 100 sampled orders
(`engine.handle_samples`): below that the p99 is just the slowest order of
the minute, as after a quiet spell before the open. It clears (or eases
from critical to warning) only after thirty consecutive seconds at the lower
level, each with the value back inside 80 % of the threshold it crossed, so a
value hovering around a threshold produces one breach and one clear, not a
flood. Each breach and
each clear is one `THRESHOLD` event and one log line through the log server
(`threshold host_cpu_pct WARN 81 > 80 on host` at WARNING, critical at ERROR,
a clear at INFO), so the log console's alerting already covers notification.
A breach that holds while its value is already back inside the limit reads
`host_cpu_pct WARN clearing (6.5)`; a rule that stops judging (it declined,
or the process went away) clears as `cleared (no longer judged; last …)`.

**What the latency and lag gauges cover.** Each figure in a beacon covers
either a rolling window or the interval since the process's previous beacon
(`monitor.beacon_interval_sec`, 2 s by default), and some stand on a sample
of the messages. Read a p99 together with what it stands on:

| Gauge | From | Covers | Stands on |
|---|---|---|---|
| `engine.handle_us_p50`, `_p99`, `_max` | `pm-engine` | Order entry (new, cancel, amend, quote, combo, OCO): handling time, last 60 s | 1 message in 16, at most the last 1 024 (`engine.handle_samples`). The thresholds judge the p99 only on 100 samples or more |
| `engine.handle_us_p99_ex_gc`, `engine.handle_us_p99_cpu` | `pm-engine` | The same samples, without collection time / on the CPU only | As above |
| `engine.queue_ms_p99` | `pm-engine` | The same sampled orders: from the time in the order's message id (the gateway's send) to the start of its handling | As above, the orders whose id carries a time |
| `engine.other_us_p99`, `_max` | `pm-engine` | Every other message (heartbeats, queries, admin), last 60 s | 1 message in 16 |
| `engine.gc_pause_us_max` | `pm-engine` | The longest collection, last 60 s | Every collection |
| `engine.busy_pct`, `engine.gc_time_pct` | `pm-engine` | Share of wall time handling messages and maintenance / collecting, since the previous beacon | Busy time is the sampled mean times the count |
| `stats.feed_lag_ms`, `clearing.feed_lag_ms`, `audit.feed_lag_ms` | the recorders | The age of the oldest message received since the previous beacon; 0 when idle. `pm-audit` leaves out the commands it echoes | Every message |
| `stats.wal_frames_max`, `clearing.wal_frames_max` | `pm-stats`, `pm-clearing` | The most frames (about 4 KB each) one WAL checkpoint pass found since the previous beacon | Every pass (5 a second when idle) |
| `swarm.feed_lag_ms` | `pm-ai-swarm`, per worker | How stale the worker's market view was since the previous beacon | Every message |
| `gwy.order_ack_ms_p99`, `_max` | `pm-alf-gwy`, `pm-balf-gwy` | From the gateway forwarding an order to its ack arriving, since the previous beacon; 0 when no ack came | Every ack; with few acks the p99 is the slowest of them |

The bands of `engine_queue_p99_ms` were checked against the soaks: in four
7-hour runs at 300 traders, each with an engine restart, the order wait's
p99 peaked at 1.2 to 1.4 s in the minute after the restart and stayed above
500 ms for at most 42 s at a time, so neither level was raised. The opens
reach a few hundred milliseconds.

**Events**: the event log `pm-monitor-cli events` shows:

| Kind | From | Subject · detail |
|---|---|---|
| `PROCESS_STATUS` | a state change | process key · the change and, after a colon, why: `HEALTHY -> DEGRADED: engine_handle_p99_us CRIT 25000 > 20000; host: host_cpu_pct CRIT 97.1 > 95`, `HEALTHY -> HUNG: loop_age_ms 6000 > 5000`, `HEALTHY -> DEAD: no beacon for 7.0 s, process gone` (a process first seen HEALTHY is not news) |
| `THRESHOLD` | a breach or clear | the subject · `host_cpu_pct WARN 81 > 80` |
| `CONNECT` / `AUTH_REJECT` | engine bus | gateway id · description or reason |
| `DISCONNECT` | engine bus | gateway id · reason (`heartbeat_timeout` is a WARN) |
| `DIAGNOSTIC` | engine bus | component · `detail (xN): error` |
| `SESSION` | engine bus | `session` · `CLOSED -> PRE_OPEN` |
| `HALT` / `RESUME` | engine bus | symbol · level and source, or reason |

## Rates and "today"

Processes report counters as totals since they started; `pm-monitor` turns
them into increments, so a process restart neither loses nor double-counts
(a value that drops means a restart). For orders and trades it shows:

- **today**: the sum since local midnight in the session timezone;
- **per minute now**: the last 60 seconds;
- **average per minute**: the last 60 minutes;
- **average per hour**: today divided by the hours since the session opened
  today (else since midnight). After a restart the opening time comes from
  today's `SESSION` event in `metrics.db`;
- **average per day**: the mean daily total over the last 7 trading days
  with data.

When `pm-monitor` restarts on the same trading date it resumes from
`metrics.db`: today's totals come back, and the first beacon of a process
that kept running counts exactly what happened while `pm-monitor` was down.
When it was down across a trading-date change, there is no such point: what a
process counted meanwhile is partly the earlier day's (and the engine resets
its daily trade counters at PRE_OPEN), so `pm-monitor` begins the day at zero
for processes that started on an earlier day, as on the first start of a new
`metrics.db`. A process that started today counts in full.

At midnight the day's totals are exact only to one beacon interval. A
process reports each counter as a running total every 2 seconds, and
`pm-monitor` books each increase to the date on which it receives it. The
increase reported by the first beacon after midnight belongs partly to the day
before, and all of it is counted in the new day: with trading across
midnight, a few seconds of trades move to the next date. The totals over
both days are right. For trades by day to the trade, use clearing, which
dates every trade by its own time.

## `metrics.db`

`<data dir>/metrics.db` (SQLite, WAL mode) holds:

| Table | Content | Kept |
|---|---|---|
| `series` | One row per (source, metric, label); the sample tables refer to it | — |
| `samples_raw` | The latest value of every unlabelled series, every 10 s | `retention.raw_hours` (6 h) |
| `samples_1m` | Per series and minute: min, average, max, last, samples, and for counters the increment (a counter only in the minutes it moved) | `retention.minute_days` (7 days) |
| `daily_totals` | Per trading date and series, the day's increments, by the date they were received (exact to one beacon interval at midnight) | For good |
| `counter_last` | The last value of every counter, for an exact restart on the same trading date; written when it changes and once a day | `minute_days` after the series was last heard |
| `events` | Every event; its `seq` is the event's sequence number | `minute_days` |
| `metrics_meta` | The session timezone the file was recorded under | — |

The views `v_samples_raw` and `v_samples_1m` show the samples with their
source, metric name and label spelled out, for SQL by hand:

```sql
SELECT ts, value FROM v_samples_raw
WHERE source LIKE 'pm-engine@%' AND name = 'proc.rss_bytes'
ORDER BY ts DESC LIMIT 10;
```

Sources are process keys (`pm-api-gwy/desk@host`) or `host`. A labelled
series (one per participant, symbol, channel or core) is kept by the minute
only. Of the engine's, only those the dashboard reads are kept (orders,
rejects and the other request counters, fills, trades and traded value,
resting orders, and the books' resting orders, memory and heap bloat, plus
`engine.rejects_by_code` and `engine.diagnostics`); `daily_totals` keeps
every counter. Besides each process's own metrics, `pm-monitor` stores every process's vitals as
`proc.rss_bytes`, `proc.cpu_pct`, `proc.threads`, `proc.fds`,
`proc.loop_age_ms` and `proc.loop_lag_ms`, and the host as `host.*` and
`files.size_bytes` (labelled `metrics.db`, `log.db`, `stats.db`, `audit`,
`clearing.db`, `gtc`).

Retention runs hourly and returns freed pages, so the file stops growing once
it holds its window. Measured on the AI-trader simulation (300 symbols, 112
participants, some 3 000 orders a minute) it grows about 0.2 MB a minute while
trading, which comes to about 0.75 GB at the default retention with its seven
trading hours a day; a 30-symbol exchange holds a fraction of that. Most of it
is the minute rows of the per-symbol and per-participant series; a shorter
`retention.minute_days` shrinks it in proportion. `pm-opctl-cli clear
--all` deletes it (it is history, like `log.db`), together with its
`metrics.db-wal` and `-shm`; `clear --state` keeps it.

## Configuration

The optional top-level `monitor` block of `engine_config.yaml`; an absent
block means all defaults, with monitoring on. Every process reads it: the
beaconing processes for where and how often to send, `pm-monitor` for
everything.

```yaml
monitor:
  enabled: true
  bind_address: 127.0.0.1
  host: 127.0.0.1
  pull_port: 5610
  pub_port: 5611
  beacon_interval_sec: 2
  hung_after_sec: 5
  silent_after_beacons: 3
  book_metrics_interval_sec: 10
  retention:
    raw_hours: 6
    minute_days: 7
  thresholds:
    host_cpu_pct: {warn: 80, crit: 95}
    disk_free_pct: {warn: 15, crit: 5}
```

| Field | Default | Description |
|---|---|---|
| `enabled` | `true` | When `false` no process sends beacons and `pm-monitor` idles |
| `bind_address` | `127.0.0.1` | Interface `pm-monitor` binds; `EDUMATCHER_GATEWAY_BIND_HOST` overrides it |
| `host` | `127.0.0.1` | Where every process sends its beacons, and where `pm-monitor-cli` and the dashboard connect. Must reach `bind_address` (`M031`) |
| `pull_port` | `5610` | Beacons in |
| `pub_port` | `5611` | Snapshots and events out |
| `beacon_interval_sec` | `2` | How often each process reports |
| `hung_after_sec` | `5` | Loop age above which a process is HUNG; must exceed the beacon interval (`M030`) |
| `silent_after_beacons` | `3` | Missed beacons before SILENT or DEAD |
| `book_metrics_interval_sec` | `10` | How often the engine recomputes its per-book figures |
| `retention.raw_hours` | `6` | Raw sample history |
| `retention.minute_days` | `7` | 1-minute buckets, events and counter state |
| `thresholds.<rule>` | see [Thresholds](#thresholds-and-events) | `{warn, crit}`; warn below crit, except `disk_free_pct` (`M029`). Omit a rule to keep its default |

`pm-config-gen --monitor` writes the whole block, and the `--monitor-*`
options set its fields (see "Monitor options" in
[Generate Configs with `pm-config-gen`](../../operator-setup/part-2-configure/010-the-configuration-workflow.md#generate-configs-with-pm-config-gen)).
`pm-cverifier` checks the block's shape (`S124`–`S131`), its cross-field
rules (`M029`–`M031`) and its ports against every other listener (`M018`); see
[Config Verifier](../../operator-setup/part-2-configure/020-config-verifier.md). Changing
`locale.session_timezone` on an exchange with history makes `pm-monitor`
refuse to start (see above).

## `pm-monitor-cli`

A read-only query tool: it never writes `metrics.db` and holds no read open,
so it never disturbs `pm-monitor`.

```
pm-monitor-cli [--host HOST] [--port PORT] [--db PATH]
               [--format table|json] [--timeout SEC] COMMAND [options]
```

| Option | Default | Description |
|---|---|---|
| `--host` | `monitor.host` | Where `pm-monitor` publishes |
| `--port` | `monitor.pub_port` (`5611`) | Its snapshot/event port |
| `--db` | `<data dir>/metrics.db` | For `events` and `health --extended` |
| `--format` | `table` | `json` for scripts |
| `--timeout` | `3` | Seconds to wait for a snapshot |

### `health`

```
pm-monitor-cli health [-q] [--extended] [-v]
```

Healthy when a snapshot arrives within `--timeout`. Snapshots come from
`pm-monitor`'s main loop, so this proves the loop runs: the same guarantee
the recorders' health pings give, without a port of its own.

- `-q` prints nothing; exit 0 when healthy, 1 otherwise, as without it
  (what `pm-opctl-cli` uses).
- `--extended` also checks `metrics.db`: integrity (`PRAGMA quick_check`),
  that it is a `pm-monitor` database, that its pinned session timezone
  matches the deployed one (`pm-monitor` would refuse to start otherwise), and
  that the file and its directory are writable.
- `-v` adds the `pm-monitor` PIDs and endpoint, and with `--extended` the
  database size, the size of its WAL file, and row counts. A WAL that keeps
  growing means a reader is holding a read open and stopping checkpoints.

```
$ pm-monitor-cli health --extended -v
pm-monitor snapshot: OK - snapshot seq 1520 at 2026-10-19T14:33:22.114Z, 16 processes, exchange OPERATIONAL
metrics.db:          OK - integrity, schema, timezone and write access ok
pm-monitor processes (pgrep): 258541
endpoint: tcp://127.0.0.1:5611
database: /home/me/.local/share/edumatcher/metrics.db
  size: 41.2MB (+ WAL 3.9MB)
  ...
health: OK
```

### `status`

```
pm-monitor-cli status
```

One snapshot: the exchange status and session, today's orders and trades,
the reject ratio and engine latency, every process (state, PID, uptime, RSS,
CPU, loop lag, seconds since its last beacon), and active breaches.
`--format json` prints the snapshot exactly as `pm-monitor` published it.

The exit code is the exchange status, for scripts:

| Exit | Meaning |
|---|---|
| `0` | OPERATIONAL |
| `1` | DEGRADED |
| `2` | Usage error (as every `pm-*` CLI) |
| `3` | IMPAIRED |
| `4` | DOWN |
| `5` | `pm-monitor` unreachable |

### `events`

```
pm-monitor-cli events [--since ISO_TS] [--kind KIND] [--subject TEXT]
                      [--limit N] [--follow [--count N]]
```

The newest `--limit` (50) matching events from `metrics.db`, oldest first.
`--since` takes any ISO-8601 date or time (`2026-10-19`,
`2026-10-19T14:00:00Z`, `2026-10-19 16:00+02:00`); without an offset it is
UTC, the time the `TS` column shows. Anything else is a usage error (exit 2).
`--kind` is one of the kinds above; `--subject` matches part of the subject.
`--follow` then prints live events as they happen until Ctrl-C (`--count N`:
stop after N). No event is lost or repeated between the history and the live
feed: a gap in the sequence numbers is filled from `metrics.db`. When
`pm-monitor` numbers its events anew (it runs without `metrics.db`, or with a
new one), the follow carries on with the new numbers.

### Cookbook

```bash
# Is the exchange OK? (exit code for a script or a cron job)
pm-monitor-cli status > /dev/null || echo "exchange not OPERATIONAL ($?)"

# What happened to the engine today?
pm-monitor-cli events --subject pm-engine --since 2026-10-19T00:00:00Z

# Watch disconnects live
pm-monitor-cli events --kind DISCONNECT --follow

# Every process state as JSON
pm-monitor-cli --format json status | jq '.processes[] | {key, state}'
```

## Troubleshooting

| Symptom | Likely cause | What to do |
|---|---|---|
| `health` fails: no snapshot | `pm-monitor` not running, another `--host`/`--port`, or monitoring disabled | `pm-opctl-cli list`; `pm-monitor-cli health -v`; check `monitor.enabled` |
| A process MISSING | The profile runs it but it never sent a beacon: it failed to start, or it sends to the wrong place | Its log in `<data dir>/emo/<name>.log`; check `monitor.host`/`pull_port` |
| Every process MISSING or SILENT, `pm-monitor` itself fine | Beacons cannot reach `pm-monitor`: `host` does not reach `bind_address` | `pm-cverifier` reports `M031`; align `host` and `bind_address` |
| A process SILENT | Its process exists but sends nothing: the whole interpreter is stuck | A Python stack dump (for example `py-spy dump --pid PID`, if installed) shows where; then restart it |
| A process HUNG | Its main loop is stuck while its beacon thread runs | Its log around the time; restart it |
| A process DEGRADED | A threshold on it: the `PROCESS_STATUS` event names it | `events --subject <key>`; `status` lists the breaches in force. With a `host:` breach beside it, the machine is saturated (another load on the host?) |
| `pm-monitor` exits: another `pm-monitor` writes `metrics.db` | Two started on one data directory | Stop the other one |
| `pm-monitor` exits: recorded with another timezone | `locale.session_timezone` changed | Restore it, or move `metrics.db` aside |
| Today's counts start from zero after a `pm-monitor` restart | First start with this `metrics.db` (or it was cleared), or `pm-monitor` was down across midnight in the session timezone | Expected; later restarts on the same day resume exactly |
| `pm-monitor` DEGRADED by `metrics_store_errors` | It cannot write `metrics.db`: a read-only or full data directory, or a broken file | Its log names the error; free space or fix the permissions, then restart `pm-monitor` |
| The exchange DEGRADED by `reject_pct_5m` | Many rejected requests | The dashboard's "Rejects today by reason" says why; `ORDER_NOT_FOUND` is mostly cancels of orders that had just filled, an ordinary race for an active trader |

## See also

- [Operator Dashboard (`pm-dash-ui`)](070-operator-dashboard.md): the same
  snapshot and history in a browser
- [Running the Exchange](../../operator-setup/part-3-run/010-running-the-exchange.md): `pm-opctl-cli` profiles
- [Centralized Log Server](040-log-server.md): where `pm-monitor`'s
  breach and state-change lines go
- [Config Verifier](../../operator-setup/part-2-configure/020-config-verifier.md): `S124`–`S131`, `M029`–`M031`
- [Message Reference](../../protocols-and-clients/part-5-message-reference/010-message-reference.md): `health.beacon`, `health.snapshot`, `health.event`
- [SQLite Schemas](../../architecture-and-development/part-1-architecture/040-sqlite-schemas.md): `metrics.db` in full
