# Log Operator Console (`pm-log-ui`)

!!! note "Learning objectives"
    After reading this page you will understand:

    - What the Log Operator Console is for, and the one question it is built to answer
    - How it relates to `pm-log-srv` and `pm-log-cli`, and why it replaces neither
    - Where LALF and LALF-PS fit, and why the console speaks only one of them
    - Every way to start the application, and what each one needs
    - What each of the six views shows and how to work with it
    - The acknowledgement model, and why it is shared rather than per-browser
    - How to configure, secure, and troubleshoot a deployment

## Overview

The **Log Operator Console** (`pm-log-ui`) is a browser-based console over the
logging collected by [`pm-log-srv`](040-log-server.md). Where `pm-log-cli`
answers "what did this process log?", the console answers a different and more
operational question:

> **Is anything wrong right now, and has someone dealt with it?**

That second clause is the part no CLI provides. A `diagnose` report tells you
something is broken; it cannot tell you that a colleague already looked at it
twenty minutes ago and decided it was benign. The console adds a shared
acknowledgement layer on top of the same data, so a room full of operators
converges on one view of what is outstanding rather than each re-investigating
the same recurring error.

| Component | Role | Type |
|---|---|---|
| **`pm-log-srv`** | Collector: receives LALF from every `pm-*` process, appends to `log.db`, republishes live rows over LALF-PS | Long-running process |
| **`pm-log-cli`** | Query/troubleshooting CLI: reads `log.db` directly | One-shot CLI |
| **`pm-log-ui` bridge** | Backend: one LALF-PS subscription, read-only `log.db` access, WebSocket fan-out, acknowledgement store | Long-running process |
| **`pm-log-ui` web** | Frontend: six views over the bridge's REST + WebSocket API | Browser application |

The console is **strictly additive**. It never writes to `log.db`, never
alters `pm-log-srv`'s behaviour, and can be stopped at any time without
affecting log collection. Everything it displays remains available through
`pm-log-cli` whether the console is running or not.

```mermaid
flowchart LR
    subgraph procs["Any pm-* process"]
        ENGINE["pm-engine"]
        GWY["pm-*-gwy"]
        OTHER["...every other pm-* process"]
    end

    ENGINE -->|"LALF / TCP :5600"| LOGSRV["pm-log-srv"]
    GWY -->|"LALF / TCP :5600"| LOGSRV
    OTHER -->|"LALF / TCP :5600"| LOGSRV

    LOGSRV -->|"appends"| DB[("log.db (SQLite)")]
    LOGSRV -->|"LALF-PS PUB :5601"| BRIDGE["pm-log-ui bridge"]
    BRIDGE -->|"LALF-PS PUSH :5602"| LOGSRV
    DB -->|"read-only SQL"| BRIDGE
    BRIDGE -->|"read-write"| ACK[("log-ui-acks.db")]
    BRIDGE -->|"REST + WebSocket :8091"| WEB["Browser"]
    CLI["pm-log-cli"] -->|"read-only SQL"| DB
    BRIDGE -. "execFile --format json diagnose" .-> CLI
```

## How it relates to the log server

The console is a **consumer** of `pm-log-srv`, and it consumes it through two
independent channels that fail independently: a distinction that matters
because the UI reports them separately rather than collapsing them into one
"connected" light.

| | Live channel | History channel |
|---|---|---|
| Source | LALF-PS (ZeroMQ) from `pm-log-srv` | `log.db` read directly from disk |
| Carries | New rows as they land, server heartbeats | Search, aggregation, counts, export |
| Works when `pm-log-srv` is stopped | No | **Yes** |
| Works when `log.db` is unreachable | **Yes** | No |
| Latency | Pushed on commit | Query-time |

Because history comes from the file rather than the wire, the console
deliberately **never sends `log.backfill_request`**. Backfill exists in
LALF-PS for subscribers with no filesystem access to `log.db`; this bridge has
that access, so replaying history over ZeroMQ would be strictly worse: slower,
bounded by the server's backfill limits, and competing with live delivery.

Three consequences worth internalising before you deploy:

- **Stop `pm-log-srv` and the console still works** for everything historical.
  The top bar shows *log server down*, the live tail stops, and search,
  aggregation and export continue unaffected.
- **Move `log.db` out from under the bridge and the live tail still works.**
  The top bar shows *log.db unavailable*, and history views return a clean
  503 rather than a blank page.
- **The bridge holds exactly one LALF-PS subscription** no matter how many
  browser tabs are open. Ten operators watching the console cost
  `pm-log-srv` one subscriber, not ten. Fan-out to tabs happens over the
  bridge's own WebSocket.

!!! warning "The console is not a substitute for `pm-log-cli`"
    `pm-log-cli` remains the tool of record for scripting, for exporting large
    ranges, for hosts with no browser, and for any situation where you need
    the log data without a running service. The console is a *viewing* layer;
    `pm-log-cli` is the *access* layer. The Diagnostics view makes this
    explicit by shelling out to `pm-log-cli` rather than reimplementing it.

## LALF, LALF-PS, and where the console sits

This is the single most common source of confusion, so it is worth stating
plainly:

**The Log Operator Console does not speak LALF.**

| Protocol | Direction | Transport | Who speaks it |
|---|---|---|---|
| **LALF** | `pm-*` process → `pm-log-srv` | TCP `:5600`, line-oriented text | Every process that logs. Normative spec: [LALF Protocol Reference](../../protocols-and-clients/part-2-specifications/050-lalf.md) |
| **LALF-PS** | `pm-log-srv` → subscriber | ZeroMQ `PUB :5601` / `PULL :5602`, JSON | Live viewers, including this console. Reference: [LALF-PS](040-log-server.md#lalf-ps-the-zeromq-log-distribution-interface) |

LALF is a *producer* protocol: a process opens one long-lived TCP connection,
does a `HELLO`/`WELCOME` handshake, and streams its own `LOG` records until it
exits. It is unidirectional and subscription-free: a LALF client can only
ever send its own logging, never read anyone else's.

That property is exactly why the console cannot use it. A viewer needs to
*read* everything, which is the opposite of what LALF offers. So `pm-log-srv`
exposes a second, separate interface (LALF-PS) and the console subscribes to
that.

Read [LALF Protocol Reference](../../protocols-and-clients/part-2-specifications/050-lalf.md) when you are
instrumenting a process to send its logs. Read it for this console only to
understand the shape of the rows that eventually arrive: the `LOG` header field
set in §"`LOG`" is what becomes a row in every table and detail pane described
below.

### What the bridge does on the LALF-PS wire

The bridge implements the subscriber side in
`web-apps/log-gui/apps/bridge/src/lalf-ps-uplink.ts`. The sequence, in order:

1. Connect `SUB` to `:5601` and `PUSH` to `:5602`.
2. Subscribe to the ZeroMQ topic prefix **`log.`**, not `log.<sub_id>`.
   The server publishes per-subscriber topics as `log.<msgtype>.<sub_id>`
   (plus the broadcast `log.server_state`), so the shared prefix is the only
   filter that catches them all. The bridge then discards anything not
   addressed to its own `sub_id`.
3. Wait 200 ms before sending anything. ZeroMQ's **slow-joiner** behaviour
   silently drops messages published before a `SUB` connection finishes
   establishing; without this settle the first `subscribe_ack` can vanish.
4. Send `log.subscribe` with `mode: STREAM` and a lease.
5. Retry the subscribe if no ack arrives within one second. Subscribe is
   idempotent by `sub_id`, so a duplicate is harmless.
6. Renew at **half the lease interval**, using `renew_before_sec` from the
   ack when the server supplies one.
7. On `log.lease_expired` or a `log.error` with `UNKNOWN_SUB`, re-subscribe
   immediately rather than assuming the old lease survived.

The `sub_id` is `pm-log-bridge-<pid>` by default, so two bridges on one host do
not collide. It is shown in the Health view: quote it if you need to
correlate the console against `pm-log-srv`'s own subscriber list.

The bridge tracks four uplink states, surfaced in the top bar:

| Uplink state | Top bar | Meaning |
|---|---|---|
| `CONNECTING` | reconnecting… | Subscribe sent, no ack yet |
| `ACTIVE` | log-srv up | Lease held, rows flowing |
| `RECONNECTING` | reconnecting… | Lease expired or unknown, or the log server restarted (a new `instance_id`); re-subscribing |
| `SERVER_DOWN` | log server down | `log.server_state` said `DOWN`, or heartbeats stopped |

When the live tail misses rows, the Explorer shows a marker row where they
belong: rows the server shed for the bridge (with their number), a lost
message, or a log-server restart. Switch to history to read them from
`log.db`.

## Running the application

Four supported ways, in increasing order of setup effort. If you are not sure,
use the first.

| Method | Best for | Needs | URL |
|---|---|---|---|
| [The whole stack](#option-1-the-whole-stack-recommended) | Almost everyone: it starts the exchange too | Podman/Docker + Make | `http://localhost:8091` |
| [This app alone, in a container](#option-2-this-app-alone-in-a-container) | An exchange that runs elsewhere | Podman/Docker + Make | `http://localhost:8091` |
| [Pre-built image artifact](#option-3-a-pre-built-image-artifact) | Offline hosts, no repo clone | Podman/Docker only | `http://localhost:8091` |
| [Local development](#option-4-local-development) | Contributing to the console itself | Node.js + npm | `http://localhost:8191` |

### Prerequisites

Whichever method you choose, the console needs to reach **both** of its
sources:

- **`pm-log-srv`'s LALF-PS ports**: `5601` (PUB) and `5602` (PULL) by
  default. Note these are *not* the LALF port `5600`; the console has no use
  for that one.
- **A filesystem path to `log.db`**: read access is sufficient, and
  read-*only* is preferred.

Any modern browser (Chrome/Edge ≥ 110, Firefox ≥ 115, Safari ≥ 16). No
extensions are required.

The console needs two things from the exchange, and this is the whole of it:

| It needs | For | Without it |
|---|---|---|
| `pm-log-srv`'s LALF-PS sockets (5601/5602) | The live tail | History still works; nothing streams |
| The file `log.db` | Search, history, alerts, acknowledgements | The live tail works; the history views are empty |

Note the second one: this console reads a **file**, not just a socket. Any way
of running it has to give it a path to the same `log.db` that `pm-log-srv`
writes.

### Option 1: The whole stack (recommended)

Starts the exchange and the other applications together, with the console
already pointed at the exchange's own data directory:

**A released install:**

```bash
cd ~/.edumatcher
./edumatcher.sh start
```

**From a source checkout:**

```bash
cd deployment/docker
make up-all
```

Open **<http://localhost:8091>**. Nothing needs configuring: the console
reaches `pm-log-srv` at the hostname `edumatcher` on the shared Compose
network, and the exchange's data directory is mounted read-only at
`/backend-data`, so `log.db` is the very file the collector is writing.

Everyday commands from `deployment/docker` (or `./edumatcher.sh` in a released
install):

```bash
make status      # the exchange's process table
make mounts      # which host directory is behind each container path
make down-all    # stop everything
```

`make mounts` is worth knowing about here specifically. The console's health
page reports *container* paths: it will say its database is
`/backend-data/log.db`, which tells you nothing about whose data that is. If
you ever doubt which exchange you are looking at, that command answers it.

### Option 2: This app alone, in a container

Use this when `pm-log-srv` runs somewhere else. From `web-apps/log-gui/`:

```bash
make up
```

`make up` auto-detects Podman or Docker (preferring Podman), starts the Podman
machine on macOS if needed, builds the image, and starts the stack detached.
Open **<http://localhost:8091>**.

```bash
make down      # stop and remove the stack
make restart   # restart it
make logs      # follow the container log
make ps        # show stack status
make help      # list every target
```

Two things need pointing at the exchange, because this container is not beside
it. Set `LOG_SRV_HOST` to wherever `pm-log-srv` is reachable *from inside the
container*: `host.docker.internal` on Docker Desktop,
`host.containers.internal` on Podman, or a real hostname:

```bash
LOG_SRV_HOST=host.containers.internal make up
```

`CALF_HOST` names where `pm-md-gwy` is reachable in the same way; the top bar's
session phase comes from it (see below).

And mount the directory that holds `log.db` at `./logsrv-data`. This app's
compose file mounts two volumes, deliberately:

```yaml
volumes:
  # pm-log-srv's directory, mounted READ-ONLY
  - ./logsrv-data:/app/logsrv-data:ro
  # this project's own ack store, read-write
  - ./ack-data:/app/ack-data
```

The `:ro` on the first mount is not decoration. "This project never writes to
`log.db`" is enforced by the kernel rather than by application code, so a bug
in the console cannot corrupt the collector's database.

### Option 3: A pre-built image artifact

For a host with no repository clone, build a self-contained OCI archive:

```bash
make cdist
```

This produces `dist/edumatcher-log-gui-<version>.tar.xz` containing the Node
runtime, the compiled frontend and the bridge: no external dependencies. On
the target host:

```bash
# Podman
podman load --input edumatcher-log-gui-<version>.tar.xz
podman run -d --name log-gui -p 8091:8091 \
  -e LOG_SRV_HOST=logsrv.example \
  -e CALF_HOST=exchange.example \
  -v /srv/logsrv-data:/app/logsrv-data:ro \
  -v /srv/log-ui-acks:/app/ack-data \
  edumatcher-log-gui:<version>

# Docker — identical, substituting `docker` for `podman`
```

!!! note "No Node.js or npm required"
    The archive is fully self-contained. The host needs only Podman or Docker.

### Option 4: Local development

```bash
cd web-apps/log-gui
make install      # npm ci from the lockfile; once, and after a dependency change
make dev          # web dev server (8191) + bridge (5191) together
```

Open **<http://localhost:8191>**. The Vite dev server hot-reloads on save and
proxies both `/api/*` and `/ws/*` to the bridge on `127.0.0.1:5191`, so you
only ever open the `8191` URL.

Running against the container stack works with no addresses to set (the
bridge defaults to `127.0.0.1`, which is where the stack publishes) with one
exception: **the live tail needs `ZMQ=1`**, because 5601/5602 are ZeroMQ
sockets that the stack does not publish by default.

```bash
cd deployment/docker && make down-all && make up-all ZMQ=1
eval "$(make -s dev-env GUI=log-gui)"     # exports LOG_DB_PATH and ACK_STORE_PATH
cd ../../web-apps/log-gui && make dev
```

Without `ZMQ=1` the history views still work (they read `log.db` directly)
and only the live stream is missing. See
[The Development Loop](../../architecture-and-development/part-4-developing/020-development-workflow.md).

For separate logs, run the two halves in two terminals:

```bash
make dev-bridge   # Fastify: LALF-PS + log.db + WebSocket
make dev-web      # Vite dev server only
```

This assumes `pm-log-srv` is running locally on its default ports and that
`log.db` exists. The bridge resolves `log.db`'s location by mirroring
`edumatcher.config._resolve_data_dir()`'s priority order exactly
(`EDUMATCHER_DATA_DIR`, then `<repo>/src/data`, then the installed-package home
directory fallback) so in a normal checkout neither side needs configuring to
agree with the other. It logs the resolved absolute paths at startup; check
that line first if a view is unexpectedly empty.

!!! warning "A known npm dedup bug"
    If `package-lock.json` is ever deleted and regenerated, some npm versions
    (observed on 11.17.0) crash with `TypeError: Invalid Version:` from
    `@npmcli/arborist`'s dedup step. `make install` already works around this
    by running `npm install --no-dedupe` for the first resolution. If you hit
    the crash by calling `npm install` directly, rerun with `--no-dedupe`.
    See `web-apps/log-gui/README.md` for the full explanation.

### Developer commands

```bash
make test        # Vitest: log-query, fingerprinting, issue index, ack store
make typecheck   # type-check every workspace
make build       # production frontend bundle
make lint        # type-check (lint alias)
make format      # Prettier
make clean       # remove build artifacts and dist/
```

## A tour of the interface

The window is a fixed shell: a **top bar** carrying global state, a **six-item
navigation rail** on the left, and the active view filling the rest.

```
┌────────────────────────────────────────────────────────────────────┐
│ EduMatcher pm-log-ui v1.0  ● log-srv up   ⚠ 3 unacked errors ☾        │
├──────┬─────────────────────────────────────────────────────────────┤
│ ▣ Dash│                                                             │
│ ▤ Logs│                                                             │
│ ⚠ Ale.│                     active view                             │
│ ◈ Conn│                                                             │
│ ⚕ Diag│                                                             │
│ ♥ Heal│                                                             │
└──────┴─────────────────────────────────────────────────────────────┘
```

The top bar is deliberately sparse. After the name and version
(`MarketSim pm-log-ui v<version>`) it holds:

- **Connection**, on the right: *LIVE*, *RECONNECTING*, or *OFFLINE* with
  *log server down* or *log.db unavailable*. The two offline states are distinct
  because they mean different things and have different fixes.
- **Unacked count**: a link to Alerts, styled red when non-zero. It counts
  only issues at `ISSUES_ALERT_LEVEL` or above and says so: `⚠ 3 unacked
  errors` at the default `ERROR`, `unacked warnings+errors` at `WARNING`.
  The Alerts list shows `ISSUES_MIN_LEVEL` and above (default `WARNING`),
  so it can hold more. Also
  mirrored as a badge on the Alerts rail item.
- **Session indicator**: the exchange session phase as a coloured badge, the
  next phase and the time left to it (`Continuous → Closing Auction in 03:08`),
  and the clock in the exchange session timezone, exactly as the Trading GUI
  shows it. The bridge reads it from `pm-md-gwy` over CALF, which needs no
  login or API key. The badge reads `Unknown` until `pm-md-gwy` has reported
  the phase, and whenever it cannot be reached.
- **Theme toggle**: light/dark. The icon shows the theme a click switches
  *to*, not the one currently active. **Settings** next to it holds the theme
  and the font size, and **Help** (`Ctrl+/`) explains the pages.

![The Log Operator Console on the Dashboard, with 17 unacknowledged issues.](../../../assets/log-gui/log-dashboard.png)

*The AI-trader simulation after a `stats.db` lock made pm-stats drop records. The top bar
shows the red `⚠ 17 unacked errors` link, the session phase and the log server
(`LIVE log-srv01`); the Alerts rail item carries the same count. On the Dashboard: the
banner naming the most recent affected process, the four meter tiles, events over time,
top processes by error count, and the five most recent errors.*

### The six views at a glance

| View | Answers | Refresh |
|---|---|---|
| [Dashboard](#dashboard) | Is anything wrong right now? | Live counters + 15–30 s polls |
| [Logs](#logs-the-explorer) | What exactly happened? | Live tail or on-demand query |
| [Alerts](#alerts) | What is outstanding, and who has it? | 10 s |
| [Connections](#connections) | Is everything still reporting in? | 10 s |
| [Diagnostics](#diagnostics) | What would `pm-log-cli diagnose` say? | 60 s |
| [Health](#health) | Which component is degraded? | 10–30 s |

### Dashboard

The at-a-glance view, designed to be readable from across a room.

Top of the view is an **alert banner**, shown only when unacknowledged issues
exist. It pulses, names the most recent affected process, and links straight to
Alerts. When nothing is outstanding the banner is absent entirely: the absence
of red is the signal.

Below it, five meter tiles: total events, current error rate per minute,
warnings in the last 60 s, process count, and log-server state. Then two
charts, events over time (1-minute buckets over the last hour) and top
processes by error count (`ERROR` and `CRITICAL` over the last hour), and a
compact list of the five most recent errors, whatever their age. With no errors
in the last hour the second chart says so rather than staying blank, so it can
be empty while older errors still show in the list below.

The **error-rate tile is banded**: it carries a colour and a word (`normal`,
`elevated`, `high`, `SEVERE`) rather than a bare number, because "18 errors a
minute" means nothing without knowing what this venue considers busy. The
boundaries are the [`ERROR_RATE_*` thresholds](#thresholds).

The error rate and the 60-second warning count come from the **live**
WebSocket stream and update every second. Everything else is polled from
`log.db`. This is why the tiles can briefly disagree during a burst: the live
counters have already seen rows the aggregate query has not yet been re-run
for.

### Logs (the Explorer)

The workhorse view: a virtualised log table that runs in one of two modes,
toggled by the **▶ LIVE / history** button.

- **LIVE** streams from the WebSocket into an in-memory ring buffer of the
  **most recent 2 000 rows**, newest first. Rows flash briefly as they arrive.
- **history** queries `log.db` through the bridge and shows a match count.

The **(?)** beside the button opens a short explanation of the two modes.

The filter bar applies to both modes, and every filter is **kept in the URL
query string**, so a filtered view is a link you can paste into a ticket or a
chat message and a colleague opens exactly what you were looking at.

| Control | Effect |
|---|---|
| `message contains…` | Substring match on the message body |
| `process contains…` | Case-insensitive substring match on the process name |
| Level dropdown | Minimum severity (`WARNING+`, `ERROR+`, …) |
| `exceptions only` | Restrict to rows carrying a traceback |
| ▶ LIVE / history | Switch between the live buffer and `log.db` |

**Scrolling down in LIVE mode pauses the tail.** This is intentional: you
cannot read a fast-moving log that keeps jumping. A banner appears showing how
many rows arrived while paused; clicking it jumps back to the top and resumes.
The rows are not lost, they simply were not rendered.

!!! note "Delivery adapts to the rate"
    Under `LIVE_BATCH_THRESHOLD_PER_SEC` rows per second, each row is sent as
    its own WebSocket frame, which is what makes the tail feel immediate. Above
    it the bridge coalesces rows into batched frames flushed every 100 ms.

    This is automatic in both directions and needs no operator action. It
    matters during a storm: at a few thousand rows a second, one frame per row
    is thousands of encodes, socket writes and React updates per second *per
    tab*, and the browser stops keeping up long before the bridge does.
    Ordering is preserved unconditionally: once anything is buffered, later
    rows queue behind it even if the rate drops back.

Clicking any row opens a **detail pane** on the right with the full `LOG`
header field set (logger, module and line, pid and host, session and sequence
number) plus the untruncated message.

For a `WARNING`, `ERROR` or `CRITICAL` row, two panels below the message say
what it means and what to do:

- **Explanation**: what happened and what it means for the exchange.
- **Suggested actions**: a numbered list; commands are shown in `code`.

The text comes from the **log ledger** that ships with EduMatcher. It is the
same text `pm-log-cli explain SEQ` prints (see
[`explain`, `ledger`](040-log-server.md#explain-ledger-what-a-warning-means-and-what-to-do)).
The bridge loads it once with `pm-log-cli ledger export`. A message without an
entry shows "No ledger entry for this message (tpl=…)"; quote the `tpl` when
you report it. Without `pm-log-cli` on the bridge host, the pane says no
explanations are available, and everything else works as before.

Two actions follow:

- **Copy**: the message text to the clipboard.
- **Filter to this process**: rewrites the URL filter, which is usually the
  next thing you want after spotting one bad row. While that filter is active
  the button reads **Reset filter**, and pressing it removes the process filter
  again.

![The Explorer in LIVE mode, filtered to INFO+, with an error selected.](../../../assets/log-gui/log-explorer.png)

*Rows are coloured by level (`INF`, `WRN`, `ERR`) with a matching left edge on warnings
and errors. The filter (`minLevel=INFO`) is in the URL. The detail pane shows the selected
row's logger, module and line, pid and host, session and sequence number, the full
message, its explanation and suggested actions, and the **Copy** and **Filter to this
process** buttons.*

### Alerts

Where the console earns its keep. `WARNING`-and-above rows are **fingerprinted**:
normalised so that the same fault recurring a thousand times collapses into
one entry with a count, rather than a thousand lines to scroll past.

Each issue card carries the level, process and logger, the occurrence count, a
sample message, and the date with first/last-seen times. Three tabs filter by state:
**unacked**, **acked**, **all**.

An issue covers one calendar day in the session timezone. A fault that keeps
firing past midnight starts a fresh issue for the new day, so a card never
mixes days, and an acknowledgement applies only to the day it was given for.

The acknowledgement model:

- **Acknowledge** marks the issue handled, attributed to the name in the
  operator field, with an optional free-text note recording *what was done*.
- **Un-ack** reverses it.
- **`recurred since ack`** is flagged prominently when a fingerprint fires
  again on the same day after being acknowledged. This is the case that matters most: it means
  the fix did not hold, and it is visually distinct from a fresh issue.

!!! warning "Acknowledgements are shared, not per-browser"
    Acks live in the bridge's own SQLite file, so every operator sees the same
    state. That is the entire point: it is how the console prevents two
    people investigating the same error in parallel. It also means an ack is
    a **statement to your colleagues**, not a personal "hide this" toggle.
    Set your name in the operator field before acknowledging anything;
    unnamed acks are attributed to `unknown` and are much less useful during
    a post-mortem.

Issues with no activity beyond the retention window (7 days by default) are
pruned hourly. The index is rebuilt from `log.db` at startup, so restarting the
bridge loses nothing except issues that had already aged out.

![Alerts on the all tab, with an issue that recurred after it was acknowledged.](../../../assets/log-gui/log-alerts.png)

*Each card is one fingerprint on one day: level, process and logger, the occurrence count, a sample
message and first/last seen. The third card, a web request sent to the BALF port, was
acknowledged by `instructor` with a note, then happened again: hence `recurred since ack`
and **Un-ack** instead of **Acknowledge**. The operator name is set once, top right.*

### Connections

A registry of every connection a process has made to `pm-log-srv`, one row per
connection, with a status glyph:

| Glyph | Meaning |
|---|---|
| `●` | Connected and logging |
| `⚠` | Connected but silent for **`PROCESS_SILENCE_SEC`** or more (30 s by default) |
| `○` | Disconnected |

The `⚠` state is the one to watch. A process that connected and then went
quiet is not obviously broken from any single log line: there is nothing to
see, which is precisely the problem. Alongside each row: pid, host, connect
time, idle time, total log count and error count.
Idle time is shown as `HH:MM:SS ago`, with total hours even after a day.

The threshold is `PROCESS_SILENCE_SEC` (30 s by default) and is stated in the
legend above the table, so the glyph is never ambiguous.

**Hide probes** (on by default) hides each process's start-up probe: before it
starts logging, a process opens a short connection only to find out whether
`pm-log-srv` is reachable, then closes it and opens the one it logs over. That
probe would otherwise appear as a second row for the same PID (connected and
disconnected in the same second, having logged nothing) which looks
alarmingly like a process flapping. The checkbox shows how many it hides.

Clicking any row navigates to the Explorer pre-filtered to that process.

![The Connections board.](../../../assets/log-gui/log-connections.png)

*All three glyphs: `●` logging (pm-stats and the AI traders), `⚠` silent for 30 s or more,
and `○` for the earlier connections of pm-engine, pm-market-sim and pm-mm-bot, which ended
when these were restarted. pm-stats shows its 15 errors. **Hide probes** is on.*

### Diagnostics

Surfaces `pm-log-cli`'s rule-based heuristics on a 60-second schedule, with a
manual **Re-run** button.

Each finding shows the heuristic name, what was found, a recommendation, and
(importantly) the **exact `pm-log-cli` command to reproduce it**. Heuristics
that found nothing are listed compactly at the bottom, because "we checked and
it was fine" is information too.

!!! note "This view calls `pm-log-cli`, it does not reimplement it"
    `GET /api/diagnostics` shells out to `pm-log-cli --format json diagnose`
    so there is exactly one implementation of the heuristics to keep correct.
    The consequence: `pm-log-cli` must be installed and on `PATH` wherever
    **the bridge** runs. The container image installs the `edumatcher`
    package for exactly this reason; a bridge run some other way needs it
    too. If it is missing, this one view reports it and every other view
    keeps working. Override the command with `LOG_CLI_COMMAND`, e.g.
    `LOG_CLI_COMMAND="poetry run pm-log-cli"`.

See [`diagnose`](040-log-server.md#diagnose-rule-based-troubleshooting-report) for
what each heuristic actually checks.

![Diagnostics with three findings.](../../../assets/log-gui/log-diagnostics.png)

*Two error-bordered `error_rate_spike` findings (pm-monitor and pm-stats) and an informational
`process_silence`, each with its recommendation and the `pm-log-cli` command that
reproduces it; the heuristics that found nothing are listed at the bottom.*

### Health

Four panels for four components that **fail independently**, kept separate
rather than merged into a single status light:

| Panel | Shows |
|---|---|
| **`pm-log-srv`** | Up/unknown, server name, lifetime events, connections, truncations, errors sent |
| **LALF-PS** | State, subscriber count, active backfills, last sequence, inbox drops, default lease |
| **`log.db`** | Path, size, row count, oldest retained row |
| **Bridge** | WebSocket client count, fingerprints indexed, acks stored, `sub_id`, `log.db` reachability |

Start here when something looks wrong but you do not yet know what. The
resolved `log.db` **path** in particular answers the most common
misconfiguration: a bridge reading a different database than the one
`pm-log-srv` is writing.

`inbox dropped` is worth a periodic glance: a rising count means `pm-log-srv`
is shedding inbound LALF-PS messages, which is a capacity signal rather than a
console problem.

![The Health view.](../../../assets/log-gui/log-health.png)

*The four independently failing components side by side. The path of `log.db` is the one
the bridge resolved (in a container it is `/backend-data/log.db`, the read-only mount of the
exchange's data directory), and the bridge's LALF-PS subscription is `pm-log-bridge-480`.*

## Exporting

`GET /api/logs/export` returns the current filter's matches as CSV (default)
or JSON:

```bash
curl -o logs.csv \
  'http://localhost:8091/api/logs/export?minLevel=ERROR&processes=pm-engine&format=csv'
```

The CSV carries `seq,client_ts,level,process,logger,message`. Export is capped
at `EXPORT_MAX_ROWS` (1 000 000 by default), and the whole result set is
materialised in memory before it is sent: a full-cap export is a large
allocation in the bridge, so prefer a narrowed filter.

If the cap is reached the response carries `X-Export-Truncated: true` and
`X-Export-Max-Rows`, and the bridge logs a warning. Check that header before
treating an export as complete: a silently short file is the failure mode that
matters here, because nothing about the CSV itself reveals that rows are
missing. For anything larger (or for scripted extraction)
use [`pm-log-cli query --format json`](040-log-server.md#query-filtered-historical-search)
instead; it reads the same database with no HTTP layer in between.

## Configuration reference

All bridge configuration is environment variables.

### Network and serving

| Variable | Default | Purpose |
|---|---|---|
| `HOST` | `127.0.0.1` | Bind address. The container sets `0.0.0.0`. |
| `PORT` | `5191` | HTTP/WebSocket port. The container sets `8091` |
| `CORS_ORIGIN` | `*` | Allowed origin. **Restrict this** when exposed beyond localhost. |
| `STATIC_DIR` | _(unset)_ | Serve the built frontend from here (single-container mode) |
| `LOG_LEVEL` | `info` | The bridge's own logging verbosity |

### Sources

| Variable | Default | Purpose |
|---|---|---|
| `LOG_SRV_HOST` | `127.0.0.1` | Where `pm-log-srv` is reachable |
| `LOG_SRV_PUB_PORT` | `5601` | LALF-PS `PUB` port |
| `LOG_SRV_PULL_PORT` | `5602` | LALF-PS `PULL` port |
| `SUB_ID_PREFIX` | `pm-log-bridge` | Subscriber id prefix; `-<pid>` is appended |
| `LEASE_SEC` | `30` | Subscription lease; renewed at half this |
| `CALF_HOST` / `CALF_PORT` | `127.0.0.1` / `5570` | `pm-md-gwy`, for the session phase in the top bar |
| `CALF_CLIENT_ID` | `pm-log-bridge` | Name the bridge gives in CALF `HELLO` |
| `LOG_DB_PATH` | _resolved data dir_ `/log.db` | The collector's database, read-only |
| `ACK_STORE_PATH` | _resolved data dir_ `/log-ui-acks.db` | This project's own store, read-write |
| `LOG_CLI_COMMAND` | `pm-log-cli` | Command backing the Diagnostics view |

### Issues

| Variable | Default | Purpose |
|---|---|---|
| `ISSUES_RETENTION_DAYS` | `7` | How long an inactive issue is kept, and how far back the startup scan reaches |
| `ISSUES_MIN_LEVEL` | `WARNING` | Minimum level that becomes an issue: applied identically to the startup scan and to live rows |
| `ISSUES_ALERT_LEVEL` | `ERROR` | Minimum issue level counted in the top-bar `⚠ N unacked …` link and the Alerts rail badge; the link's last word names it (`errors`, `warnings+errors`, …) |

Both level variables are validated against the real log-level enum, so a typo
yields the default rather than a silently broken filter. Setting
`ISSUES_ALERT_LEVEL=WARNING` makes the top-bar count include warnings; setting
`ISSUES_MIN_LEVEL=ERROR` stops warnings being fingerprinted at all, which also
empties them from Alerts.

!!! note "The two levels are independent, and order matters"
    `ISSUES_MIN_LEVEL` decides what is *tracked*; `ISSUES_ALERT_LEVEL` decides
    what is *counted as demanding attention*. Setting `ISSUES_ALERT_LEVEL`
    below `ISSUES_MIN_LEVEL` is legal but pointless: nothing below the
    tracking floor exists to be counted.

#### Setting the levels in `.env`

In the container stack both levels come from the stack's `.env` file (next to
`compose.yaml`; `~/.edumatcher/.env` after the one-line installer). The
compose file passes them to the log-gui container, and the bridge reads them
once at startup. To count warnings in the top bar as well:

```bash
# in .env
ISSUES_ALERT_LEVEL=WARNING
```

Then recreate the containers (`./edumatcher.sh restart`, or `make up-all` in a
source checkout) and reload the page. The top-bar link now reads
`⚠ N unacked warnings+errors`. If the line is missing from `.env`, the
defaults (`WARNING` / `ERROR`) apply.

### Thresholds

| Variable | Default | Purpose |
|---|---|---|
| `PROCESS_SILENCE_SEC` | `30` | Seconds of silence after which a connected process is flagged `⚠` on the Connections board |
| `ERROR_RATE_NORMAL_PER_MIN` | `5` | Error rate at which the Dashboard meter leaves **normal** |
| `ERROR_RATE_ELEVATED_PER_MIN` | `20` | …and enters **high** |
| `ERROR_RATE_SEVERE_PER_MIN` | `100` | …and enters **severe** |

Three thresholds, four bands. Each is the rate at which the *next* band
begins, so they read as lower bounds:

| Errors/min | Band | Meter colour |
|---|---|---|
| `< 5` | `normal` | default |
| `5 – 19` | `elevated` | warning |
| `20 – 99` | `high` | error |
| `>= 100` | `severe` | critical |

The classification lives in `@edumatcher/log-types` (`classifyErrorRate`) so
the bridge and the browser cannot drift apart on where a band starts.

### Limits

| Variable | Default | Purpose |
|---|---|---|
| `QUERY_MAX_ROWS` | `5000` | Hard cap on any single history query |
| `EXPORT_MAX_ROWS` | `1000000` | Hard cap on an export |
| `LIVE_BATCH_THRESHOLD_PER_SEC` | `50` | Rows/sec above which live delivery switches from per-row frames to coalesced batches |

Invalid numeric values fall back to the default rather than failing startup.

### How the frontend learns these

`GET /api/ui-config` returns `alertLevel`, `issuesMinLevel`,
`processSilenceSec` and the three error-rate thresholds. The browser fetches it
once and holds it for the session: it has **no local defaults**, deliberately,
because a fallback constant in the UI is exactly how these settings came to be
ignored in the first place. Views render a neutral placeholder until the
config arrives rather than guessing.

One visible consequence: for the first moment after a page load the Connections
board shows no `⚠` glyphs, because flagging every healthy process as silent
would be worse than a fraction of a second's delay.

## Security notes

!!! danger "There is no authentication"
    `pm-log-ui` has **no login, no user accounts, and no authorisation**.
    Anyone who can reach the port can read every log line the exchange has
    produced, which routinely includes internal hostnames, gateway
    identifiers, order ids and tracebacks. Treat the console as an internal
    operations tool:

    - Bind to `127.0.0.1` (the default) or an internal interface only.
    - Put it behind an authenticating reverse proxy if it must be reachable
      beyond the host.
    - Set `CORS_ORIGIN` to your specific site origin rather than leaving `*`.
    - Never expose port `8091` to an untrusted network.

Acknowledgement attribution is a **convention, not an identity claim**: the
operator name is free text typed by whoever is at the keyboard. It is there to
help a post-mortem reconstruct who looked at what, not to prove it.

Beyond that the posture is deliberately narrow: Helmet security headers are
applied, the only writable resource is the ack store, and `log.db` is opened
read-only: enforced by the `:ro` mount in the container deployment.

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| **Top bar shows "log server down"**, history works | `pm-log-srv` is stopped, unreachable, or its heartbeats stopped | Start the server; check `LOG_SRV_HOST` and that `5601`/`5602` are reachable *from the bridge* (inside the container, if containerised). |
| **Top bar shows "log.db unavailable"**, live tail works | The bridge cannot open the database file | Compare the path in **Health → log.db** with where `pm-log-srv` writes. Set `LOG_DB_PATH` explicitly. |
| **Every view is empty, no error shown** | Bridge is reading a *different, valid* `log.db` | Check the resolved-paths line the bridge logs at startup: a valid but empty database looks exactly like a working one. |
| **Live tail stuck, history fine** | Lease not being renewed; slow-joiner drop | Check **Health → LALF-PS** state and `sub_id`. Restart the bridge; the subscribe path retries automatically but a wedged socket does not recover. |
| **Live tail stopped after scrolling** | Expected: scrolling pauses the tail | Click the "*n* new rows — jump to top" banner. |
| **"Diagnostics unavailable"** | `pm-log-cli` not on `PATH` where the bridge runs | Expected in the default container. Set `LOG_CLI_COMMAND`, or run the bridge where the CLI is installed. Every other view is unaffected. |
| **Acks vanish after a restart** | `ACK_STORE_PATH` points at ephemeral storage | Mount a persistent volume for the ack store: it is the only state the console owns. |
| **Acks are not shared between operators** | Each is running their own bridge | Run one bridge and have everyone open the same URL. Acks live in that bridge's store. |
| **`make up` fails: neither podman nor docker found** | No container runtime | Install one, or use [local development](#option-4-local-development). |
| **`make up` on macOS: podman machine not running** | The Podman VM is not started | `make up` starts it automatically; otherwise `podman machine init && podman machine start`. |
| **Container cannot reach `pm-log-srv` on `localhost`** | `localhost` inside a container is the container | Use `host.docker.internal` (Docker Desktop) or `host.containers.internal` (Podman), or a real hostname. |
| **`npm install` crashes: `TypeError: Invalid Version:`** | npm dedup bug | Use `make install`, or rerun with `--no-dedupe`. |
| **Port `8091` or `8191` already in use** | Another process holds it | For the whole stack, set `LOG_GUI_PORT` in `.env`; for this app's own `make up`, set `WEB_PORT` (e.g. `WEB_PORT=8101 make up`). For the dev server, change `server.port` in `web-apps/log-gui/apps/web/vite.config.ts`. |
| **Blank page in production**, API responds | Frontend not built or `STATIC_DIR` wrong | `make build`, then point `STATIC_DIR` at an **absolute** path to `apps/web/dist`. |
| **A client route 404s in production** | Static host with no SPA fallback | Let the bridge serve the UI via `STATIC_DIR`; it falls back to `index.html`. |
| **Explorer shows fewer rows than expected** | `QUERY_MAX_ROWS` cap (5 000) | Narrow the filter, use a time range, or export instead. |
| **An export looks complete but is short** | `EXPORT_MAX_ROWS` cap reached | Check for `X-Export-Truncated: true` on the response. Narrow the filter, raise the cap, or use `pm-log-cli query`. |
| **Top-bar unacked count differs from the Alerts list** | Expected: the badge counts `ISSUES_ALERT_LEVEL` and above (default `ERROR`); Alerts lists `ISSUES_MIN_LEVEL` and above (default `WARNING`) | Set `ISSUES_ALERT_LEVEL` to the same level as `ISSUES_MIN_LEVEL` in `.env` if you want them to agree (see [Setting the levels in `.env`](#setting-the-levels-in-env)). |
| **Warnings never appear in Alerts** | `ISSUES_MIN_LEVEL` raised above `WARNING` | Lower it. Note it gates tracking, so raising it also empties existing warnings on restart. |
| **Numbers on the Dashboard briefly disagree** | Live counters update at 1 Hz; aggregates poll at 15–30 s | Expected. Health and the Explorer are authoritative. |

## Keeping the console in sync with `pm-log-srv`

Three files re-implement pieces of `pm-log-srv`'s Python surface in
TypeScript. Each carries a maintenance comment naming its counterpart, and all
three must be revisited when the server's schema, LALF-PS message set, or query
shape changes:

| TypeScript | Mirrors |
|---|---|
| `packages/log-query/src/filter-to-sql.ts` | `edumatcher.log_srv.pubsub.LogFilter.sql_where()` / `edumatcher.log_cli.queries.query_events()` |
| `apps/bridge/src/lalf-ps-uplink.ts` | The LALF-PS wire messages implemented in `edumatcher.log_srv.pubsub` |
| `apps/bridge/src/config.ts` | `edumatcher.config._resolve_data_dir()`'s priority order |

`apps/bridge/src/fingerprint.ts` has no Python counterpart: issue
fingerprinting is new surface this project introduces. Run `make test` after
any of these changes.

## See Also

**In this book:**

- [Centralized Log Server](040-log-server.md): `pm-log-srv` and `pm-log-cli`, the data this console displays
- [Configuration — Configuring pm-log-srv](../../operator-setup/part-2-configure/010-the-configuration-workflow.md#configuring-pm-log-srv): the `log_server:` block, including the LALF-PS ports
- [Configuration GUI (`pm-config-ui`)](../../operator-setup/part-2-configure/030-config-gui.md): the sibling browser application, same deployment pattern

**Participant Guide:**

- [Trader Information Terminal (TapeDeck)](../../participant-guide/part-6-front-ends/010-trading-info-terminal.md): the other operator-facing UI

**Reference Manual:**

- [Processes — pm-log-srv](../../reference-manual/part-1-command-line/010-processes-environment-and-ports.md#pm-log-srv-centralized-log-server): where `pm-log-srv` sits among the other processes

**Protocols and Clients:**

- [Appendix: LALF Protocol Reference](../../protocols-and-clients/part-2-specifications/050-lalf.md): normative wire spec for the producer protocol
- [Message Reference — LALF-PS messages](../../protocols-and-clients/part-5-message-reference/010-message-reference.md#family-log): normative field tables for every message the bridge sends and receives
