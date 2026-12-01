# CALF Gateway — Market Data

<a id="pm-md-gwy-calf-market-data-gateway"></a>

!!! note "Learning objectives"
    After reading this page you will understand:

    - what `pm-md-gwy` does and why CALF exists as an external feed
    - what data is available on each channel (`TOP`, `TRADE`, `STATE`, `INDEX`, `DEPTH`, `AUCTION`, `CB`)
    - which channels accept the `SYM=*` wildcard (`TOP`, `TRADE`, `STATE`, `AUCTION` — not `INDEX`/`DEPTH`/`CB`)
    - how to detect gateway capability via `WELCOME|CH_SUPPORTED=` before relying on `DEPTH`
    - when to choose CALF over the other available protocols
    - how to start the gateway and verify connectivity from a terminal
    - how to subscribe to a filtered subset of symbols and channels
    - how snapshot delivery works and when to expect a `SNAP`
    - how to detect sequence gaps and recover with `RESUME`
    - how to write a working Python subscriber using the library in `docs/examples/calf/`, or the production `edumatcher.calf_client` package
    - the exact fields carried by every message on every channel
    - what kinds of tools you can build on the feed, and how a browser client
      reaches it through a server-side WebSocket bridge
    - which operational checks to use when debugging connectivity problems


## What this process is

`pm-md-gwy` is the CALF market-data gateway.  The matching engine publishes
market events on an internal ZeroMQ PUB socket (`:5556`), and `pm-index` its
index levels on another (`:5558`); neither is accessible to external clients.
`pm-md-gwy` bridges that gap: it subscribes to both PUB sockets, normalises
their events into CALF lines, and re-publishes them
over TCP (default port `5570`) in a format any language can consume with a plain
socket and line-split logic.

```mermaid
flowchart TB
    E[pm-engine\nZMQ PUB :5556] -->|"book.*, trade.executed\nsession.state\ncircuit_breaker.halt/resume/extend\nauction.result.* / auction.indicative.*"| G
    X[pm-index\nZMQ PUB :5558] -->|"index.*"| G

    subgraph G["pm-md-gwy  (TCP :5570)"]
        direction TB
        N["Normalise & sequence"]
        R["Replay buffer\n(time-bounded)"]
        F["Per-client fanout"]
        N --> R --> F
    end

    G --> C1["Bot / algo\n(Python, C, …)"]
    G --> C2["Recorder\n(CSV, DB)"]
    G --> C3["Display / viewer"]
```

Responsibilities of `pm-md-gwy`:

- translates engine events into CALF lines
- assigns **per-stream sequence numbers** on each `(channel, symbol)` pair
- keeps a **time-bounded replay buffer** so reconnecting clients can recover
  missed messages without a full snapshot
- sends an automatic **baseline snapshot** (`SNAP`) when a client first
  subscribes to a `TOP`, `STATE`, `INDEX`, `DEPTH`, or `CB` stream (a wildcard
  `TOP` subscription gets one real `SNAP` per known symbol, not a single
  `SYM=*` snapshot); `TRADE` and `AUCTION` never send one
- advertises which channels a given gateway build supports via
  `WELCOME|CH_SUPPORTED=`, so clients can detect `DEPTH`/`INDEX`/wildcard
  availability without a protocol version bump
- enforces per-client subscription limits and disconnects slow clients
- asks the engine for its session phase every two seconds, over the engine's
  PULL socket (`:5555`). The engine announces its phase only on a transition,
  so without the query a gateway started after the last transition, or an
  exchange started outside trading hours, would never learn it. Until the
  first answer arrives, `STATE` reports `SESSION=UNKNOWN`.
- on the first answer, and again when the answers show that the engine has
  restarted, asks the engine for every known symbol's book and for the list of
  halted symbols. The engine publishes a book only when it changes, so without
  this a gateway started while the market is quiet would send `SNAP`s with no
  bid or ask; and the list of halts confirms what the restarted engine still
  holds (it restores operator halts, and ends breaker halts with a resume).
  Every configured symbol has a book from the engine's start, so each request
  is answered, if need be with an empty book.


## The feed at a glance

Everything a client needs to know in one place. Read this section first; the rest
of the chapter is detail.

| Property | Value |
|----------|-------|
| Process | `pm-md-gwy` |
| Transport | plain TCP, newline-delimited UTF-8 text |
| Default port | `5570` (`market_data_gateway.port`) |
| Protocol token | `CALF1` (in `HELLO` / `WELCOME`) — unchanged across gateway builds |
| Line format | `MSGTYPE\|KEY=VALUE\|KEY=VALUE\n` |
| Max line length | 4096 bytes (longer → `ERR\|CODE=BAD_MESSAGE`) |
| Channels | `TOP`, `TRADE`, `STATE`, `INDEX`, `DEPTH`, `AUCTION`, `CB` |
| Heartbeat | every `heartbeat_interval_sec` (default 1 s) when a stream is quiet |
| Idle timeout | `EXIT\|REASON=idle_timeout`, then disconnect, after `idle_timeout_sec` (default 5 s) with no traffic in either direction |
| Replay window | `replay_window_sec` (default 30 s), tracked per `(channel, symbol)` stream |
| Values | prices as decimal text, sizes as integers, timestamps ISO-8601 UTC |

Because it is line-based text over TCP, a client needs nothing more than a socket
and a newline split — no ZeroMQ binding, no schema compiler, no dependencies. That
is the whole point of CALF: **any language can read the market in a few lines of
code.**

### Message catalogue

**Client → gateway**

| Message | Purpose |
|---------|---------|
| `HELLO\|CLIENT=..\|PROTO=CALF1` | Open a session |
| `RESUME\|CH=..\|SYM=..\|LASTSEQ=..\|EPOCH=..` | Replay one stream from a known sequence of the gateway run named by `EPOCH`; send one per stream on reconnect |
| `SUB\|CH=..\|SYM=..` | Subscribe. Channels × symbols, comma-separated; `SYM=*` where allowed. Cumulative across lines |
| `SYMBOLS` | Ask which instruments the gateway knows; replies `SYMBOLS\|COUNT=n\|SYMBOLS=..\|REF=..`. Repeatable — use this rather than relying on `WELCOME\|SYMBOLS=`, which is optional and sent once |
| `UNSUB\|CH=..\|SYM=..` | Cancel subscriptions (idempotent) |
| `PING` | Liveness probe — gateway replies `PONG` |
| `EXIT` | Close the session |

**Gateway → client**

| Message | Channel(s) | Meaning |
|---------|-----------|---------|
| `WELCOME` | — | Session accepted; carries `GW`, `HBINT`, `REPLAY`, `SYMBOLS`, `REF`, `CH_SUPPORTED` |
| `SNAP` | TOP, STATE, INDEX, DEPTH, CB | Baseline snapshot for a stream — the `SEQ` you anchor on |
| `MD` | TOP | Incremental top-of-book change (only the fields that changed) |
| `TRADE` | TRADE | One executed trade |
| `STATE` | STATE | Session-phase transition, or a symbol halt/resume |
| `IDX` | INDEX | Index level recalculation |
| `DEPTH` | DEPTH | Full top-N ladder for the changed side(s) |
| `AUCTION` | AUCTION | Auction uncross result (equilibrium price/qty, imbalance) |
| `INDIC` | AUCTION | Indicative uncross price/qty while a call phase is still open — see [CALF protocol → `INDIC`](../../protocols-and-clients/part-2-specifications/030-calf.md#indic) |
| `CB` | CB | Circuit-breaker halt or resume detail for one symbol |
| `HB` | — | Heartbeat while the stream is quiet |
| `PONG` | `TS` | Reply to `PING` |
| `ERR\|CODE=..` | — | Protocol or subscription error (see [Common errors](#common-errors-and-fixes)) |

### The envelope on every market-data line

`SNAP`, `MD`, `TRADE`, `STATE`, `IDX`, `DEPTH`, `AUCTION`, and `CB` all begin
with the same four envelope fields, followed by channel-specific payload
fields:

| Field | Meaning |
|-------|---------|
| `CH` | Channel: `TOP`, `TRADE`, `STATE`, `INDEX`, `DEPTH`, `AUCTION`, or `CB` |
| `SYM` | Symbol; the index id on `INDEX`; or `*` on a session-wide `STATE` line |
| `SEQ` | Per-`(CH, SYM)` sequence number — starts at 1, +1 per message. Your gap detector |
| `TS` | Event time, ISO-8601 UTC with milliseconds (e.g. `2026-06-30T09:30:00.000Z`) |

### The seven channels

| Channel | Incremental msg | Baseline `SNAP`? | `SYM=*`? | Payload fields | Primary use |
|---------|-----------------|------------------|----------|----------------|-------------|
| `TOP` | `MD` | Yes (one per symbol when `SYM=*`) | Yes (1.0.0+) | `BID BIDSZ ASK ASKSZ LAST LASTSZ` | best bid/ask/last, price widgets, algos |
| `TRADE` | `TRADE` | No | Yes (1.0.0+) | `TRADE_ID RUN_SEQ PX QTY SIDE` | time-and-sales tape, VWAP/OHLCV |
| `STATE` | `STATE` | Yes | Yes | `SESSION PREV` | halt gating, session-phase display |
| `INDEX` | `IDX` | Yes (1.0.0+) | No | `LEVEL SESSION OPEN CHG PCTCHG HIGH LOW AGGCAP` | index trackers, benchmarks |
| `DEPTH` | `DEPTH` | Yes | No | `LEVELS BIDS ASKS` | order-book (DOM) widgets, Level-2 teaching |
| `AUCTION` | `AUCTION` | No | Yes | `EQPX EQQTY TRADES IMBSIDE IMBQTY REASON` | auction uncross results, Terminal-style auction views |
| `CB` | `CB` | Yes | No | `STATUS LEVEL TRIGGERPX REFPX RESUMEAT CORRLO CORRHI EXP SRC INDICPX INDICQTY IMB REASON CLAMPED PRINTPX` | circuit-breaker detail beyond `STATE`'s halt/resume flag, including the ACE reopening corridor |

Each channel is detailed under [What information is available](#what-information-is-available); the exact field meanings are in the per-channel field tables there.


## Prerequisites

- `pm-engine` running
- `pm-md-gwy` running
- symbols configured in `engine_config.yaml`

Optional but recommended in config:

```yaml
market_data_gateway:
  enabled: true
  name: "md-gwy01"
  bind_address: "0.0.0.0"
  port: 5570
  heartbeat_interval_sec: 1
  idle_timeout_sec: 5
  replay_window_sec: 30
  max_symbols_per_client: 200
  max_client_queue: 10000
  max_connections: 64
  max_messages_per_second: 200
  depth_levels: 10
```

All keys are optional; the defaults below apply when the block (or a key) is
omitted. `pm-md-gwy` reads only this `market_data_gateway` block — see
[Configuration → Which Process Reads What](../../operator-setup/part-2-configure/010-the-configuration-workflow.md#which-process-reads-what).

| Key | Default | Purpose |
|-----|---------|---------|
| `enabled` | `true` | When `false`, `pm-md-gwy` logs a warning and exits immediately without binding the TCP port |
| `name` | `md-gwy01` | Gateway id reported in `WELCOME\|GW=` |
| `bind_address` | `0.0.0.0` | TCP listen address |
| `port` | `5570` | TCP listen port |
| `heartbeat_interval_sec` | `1` | `HB` cadence when idle; advertised as `WELCOME\|HBINT=` |
| `idle_timeout_sec` | `5` | Disconnect a client after this many seconds with no traffic in **either** direction. Outbound market data and heartbeats reset the timer, so a purely passive consumer stays connected without sending anything; a client is aged out only once writes to it stop succeeding |
| `replay_window_sec` | `30` | Per-stream replay retention; advertised as `WELCOME\|REPLAY=` |
| `max_symbols_per_client` | `200` | Cap on the number of *unique symbol strings* a client has subscribed to, counted once across all channels — `SYM=*` counts as a single entry; exceeding it, by `SUB` or by `RESUME`, returns `ERR\|CODE=SUB_LIMIT` |
| `max_client_queue` | `10000` | Outbound backlog limit; exceeding it drops the backlog, sends `ERR\|CODE=SLOW_CLIENT` and disconnects the client (within 5 s if it has stopped reading) |
| `max_connections` | `64` | Max simultaneous TCP connections; an over-limit connection is accepted at the socket level and then closed immediately with no `HELLO`/`WELCOME` exchange at all |
| `max_messages_per_second` | `200` | Inbound token-bucket rate limit per client; exceeding it returns `ERR\|CODE=RATE_LIMITED` (connection stays open) |
| `depth_levels` | `10` | Price levels per side on the `DEPTH` channel; surfaced as `LEVELS=` |

All values must be positive integers (`port`, the intervals, the limits); the
gateway refuses to start otherwise.

!!! warning "If no configuration has been deployed"
    `pm-md-gwy` takes its symbol list from the compiled configuration that
    `pm-config-deploy` installs. If none is installed, it logs a WARNING
    ("no compiled configuration at …") and starts with an empty known-symbol
    set, which disables known-symbol validation gateway-wide — any non-wildcard
    symbol is then accepted on `SUB`, not just configured ones — and sends no
    `SYMBOLS=` on `WELCOME`. Treat this as a misconfiguration to fix, not a
    supported mode. A deployed file that cannot be read stops the gateway
    instead ("failed to resolve configuration").


## Start the gateway

Installed mode:

```bash
pm-engine --verbose
pm-md-gwy
```

Developer mode:

```bash
poetry run pm-engine --verbose
poetry run pm-md-gwy
```

CLI override options:

| Option | Default | Description |
|---|---|---|
| `--bind ADDR` | from config / `0.0.0.0` | Override TCP bind address |
| `--port PORT` | from config / `5570` | Override TCP listen port |
| `--engine-pub ADDR` | `tcp://127.0.0.1:5556` | Override engine PUB socket address — always the fixed engine-side default; not configurable via the `market_data_gateway` YAML block |
| `--index-pub ADDR` | `tcp://127.0.0.1:5558` | Override the `pm-index` PUB socket address — likewise not configurable via the YAML block |
| `--log-level` | `WARNING` | Explicit level: `CRITICAL`, `ERROR`, `WARNING`, `INFO`, `DEBUG` |
| `-v` / `--verbose` | off | Increase verbosity (`-v` → `INFO`, `-vv` → `DEBUG`) |
| `-q` / `--quiet` | off | Explicit WARNING log level (the default) |
| `--log-target` | auto | Where operational log records go: `server` (default, auto-detected `pm-log-srv`), `stdout`, or `file` |
| `--log-file PATH` | — | Operational log file path — required when `--log-target file` |
| `--log-failover-timeout SECONDS` | `30` | Grace window before falling back to a local log file once `pm-log-srv` becomes unreachable |
| `--version` | — | Print the installed `pm-md-gwy` version and exit |

The `--engine-pub`/`--index-pub` defaults themselves can be shifted for the
whole installation via two environment variables (useful when the engine runs
on another host): `EDUMATCHER_ENGINE_HOST` (default `127.0.0.1`) and
`EDUMATCHER_INDEX_PUB_PORT` (default `5558`). The engine configuration itself
is not overridable: like every other `pm-*` process, `pm-md-gwy` reads
`<EDUMATCHER_DATA_DIR>/ref_data/engine_config.json` — see
[Reference Manual → Environment variables](../../reference-manual/part-1-command-line/010-processes-environment-and-ports.md#environment-variables).

This matters more for `pm-md-gwy` than for most processes. Its symbol
universe comes from that file, and it is what `WELCOME|SYMBOLS=` and the
`SYMBOLS` reply are built from; a gateway reading a different configuration
from the engine would advertise an instrument list no client could trade.

Each symbol's `tick_decimals` comes from the same file and is advertised in
`REF=` (see [CALF protocol → `SYMBOLS`](../../protocols-and-clients/part-2-specifications/030-calf.md)). It is the
only route a market data client has to an instrument's display precision, so a
gateway started without a readable engine config leaves every client rendering
prices at the default of two decimals.


## Quick connect test

Use `nc` (or `telnet`) to validate the line protocol from the command line before
writing any code:

!!! tip "Prefer a ready-made client?"
    [`pm-calf-spy`](../../protocols-and-clients/part-4-writing-clients/040-the-spy-tools-calf.md) does everything below for you —
    handshake, subscribe, and pretty-print every line — without hand-typing
    protocol messages: `pm-calf-spy --channels TOP,TRADE --symbols AAPL`.

```bash
nc 127.0.0.1 5570
```

Then type:

```text
HELLO|CLIENT=demo01|PROTO=CALF1
SUB|CH=TOP,TRADE|SYM=AAPL
```

Expected response pattern:

1. `WELCOME|...` — session open
2. `SNAP|CH=TOP|SYM=AAPL|...` — baseline snapshot
3. `MD|...` when top of book changes
4. `TRADE|...` when a trade executes
5. `HB|...` when the stream is quiet

To verify the STATE channel and the wildcard subscription:

```text
SUB|CH=STATE|SYM=*
```

You should receive an immediate `SNAP|CH=STATE|SYM=*|...` followed by live
`STATE|...` lines on session-phase and halt/resume events.

Since CALF `1.0.0`, `SYM=*` also works for `TOP` and `TRADE` — useful for a
market-wide trade tape or "watch everything" bot:

```text
SUB|CH=TRADE|SYM=*
```

Unlike `STATE`'s wildcard, a wildcard `TOP` subscription does **not** send a
single `SNAP|SYM=*`. It sends one real `SNAP` per symbol the gateway
currently knows about, then live `MD` for any symbol — including ones added
later — through that same subscription.

To verify the `DEPTH` channel (check `WELCOME|CH_SUPPORTED=` first — see
below):

```text
SUB|CH=DEPTH|SYM=AAPL
```

Expect an immediate `SNAP|CH=DEPTH|SYM=AAPL|LEVELS=...|BIDS=...|ASKS=...`,
then a `DEPTH|...` line whenever the top price levels change.

To verify the `AUCTION` channel (fires around auction uncrosses — try it
around the open/close auction or a re-opening after a halt):

```text
SUB|CH=AUCTION|SYM=AAPL
```

There is no `SNAP` — you'll see an `AUCTION|...` line the next time that
symbol's auction uncrosses.

To verify the `CB` channel:

```text
SUB|CH=CB|SYM=AAPL
```

Expect an immediate `SNAP|CH=CB|SYM=AAPL|STATUS=ACTIVE|...` (or `STATUS=HALTED`
plus detail fields if the symbol happens to already be halted), then a
`CB|...` line on the next halt or resume for that symbol.


## What information is available

The gateway exposes seven logical channels.  Each represents a different view of
market activity.

### Channel `TOP` — best bid, ask, and last trade

`TOP` carries incremental updates to the top-of-book for a single symbol.
When the best bid price, bid size, ask price, ask size, or last-trade price/size
changes, the gateway emits one `MD` line containing only the fields that changed.

**When you get it:** Subscribe with `CH=TOP|SYM=<symbol>`.  The gateway
immediately sends a `SNAP` baseline, then streams incremental `MD` events.
Since CALF `1.0.0`, `SYM=*` is also valid on `TOP` — it produces one `SNAP`
per known symbol rather than a single wildcard snapshot (see
[Step 3 — Receive snapshots](#step-3-receive-snapshots) for the full
walkthrough of this burst behaviour).

**Typical use cases:** algo trading, live bid/ask/last widgets, real-time price
tracking.

**Wire example:**

```text
SNAP|CH=TOP|SYM=AAPL|SEQ=1|TS=2026-06-30T09:30:00.000Z|BID=150.10|BIDSZ=1200|ASK=150.12|ASKSZ=900|LAST=150.11|LASTSZ=300
MD|CH=TOP|SYM=AAPL|SEQ=2|TS=2026-06-30T09:30:00.500Z|BID=150.11|BIDSZ=1400
MD|CH=TOP|SYM=AAPL|SEQ=3|TS=2026-06-30T09:30:01.100Z|ASK=150.13|ASKSZ=700|LAST=150.12|LASTSZ=200
```

**Fields** (payload after the `CH SYM SEQ TS` envelope):

| Field | Type | Meaning |
|-------|------|---------|
| `BID` | decimal | Best (highest) bid price |
| `BIDSZ` | integer | Total resting size at the best bid |
| `ASK` | decimal | Best (lowest) ask price |
| `ASKSZ` | integer | Total resting size at the best ask |
| `LAST` | decimal | Last trade price |
| `LASTSZ` | integer | Last trade size |

A `SNAP` carries every field currently known; an `MD` carries **only the fields
that changed**. Fields omitted from an `MD` are unchanged — merge each `MD` into a
per-symbol state object seeded from the `SNAP`.

---

### Channel `TRADE` — every trade print

`TRADE` carries one line per matched trade: its durable trade identity, price,
quantity, and aggressor side.
There is **no baseline `SNAP`** — the stream starts from events that occur after
the subscription becomes active.

**When you get it:** Subscribe with `CH=TRADE|SYM=<symbol>`, or `SYM=*`
(CALF `1.0.0`+) to receive every trade across every symbol on one
subscription — handy for a market-wide tape without enumerating tickers.

**Typical use cases:** time-and-sales tape, VWAP/OHLCV calculation, fill
attribution.

**Wire example:**

```text
TRADE|CH=TRADE|SYM=AAPL|SEQ=44|TS=2026-06-30T09:30:01.100Z|TRADE_ID=000042-000000123|RUN_SEQ=42|PX=150.12|QTY=200|SIDE=BUY
```

**Fields:**

| Field | Type | Meaning |
|-------|------|---------|
| `TRADE_ID` | string | Durable public trade ID; unique across engine restarts |
| `RUN_SEQ` | integer | Persisted engine-run sequence encoded in `TRADE_ID`'s prefix |
| `PX` | decimal | Execution price |
| `QTY` | integer | Executed quantity |
| `SIDE` | enum | Aggressor side — `BUY` or `SELL` (empty when the engine did not report one) |

`TRADE_ID` is the reconciliation key for the public tape. It also makes
reconnect overlap safe: consumers should retain a seen-ID set and ignore a
replayed print whose `TRADE_ID` was already processed. `SEQ` still detects
gaps in the `(TRADE, SYM)` stream; `TRADE_ID` answers whether two deliveries
name the same execution.

---

### Channel `STATE` — session and symbol states

`STATE` carries two kinds of transitions:

- **Session-wide** (e.g. `PRE_OPEN → OPENING_AUCTION → CONTINUOUS`) with `SYM=*`
- **Symbol-level** circuit-breaker halts and resumes with `SYM=<symbol>`

The gateway sends an immediate `SNAP` for each new `(STATE, symbol)` stream.

`STATE` was the first channel to support `SYM=*`. Since CALF `1.0.0`, `TOP`
and `TRADE` also accept it (in any combination with `STATE`). `SYM=*` is
never valid for `INDEX` or `DEPTH` — see "Channel summary" below.

**When you get it:** `CH=STATE|SYM=*` for everything, or `CH=STATE|SYM=<symbol>`
for a single symbol.

**Typical use cases:** gating order flow on halts, session-phase displays,
back-test state annotation.

**Wire example:**

```text
SNAP|CH=STATE|SYM=*|SEQ=1|TS=2026-06-30T09:30:00.000Z|SESSION=PRE_OPEN
STATE|CH=STATE|SYM=*|SEQ=2|TS=2026-06-30T09:30:00.000Z|SESSION=OPENING_AUCTION|PREV=PRE_OPEN
STATE|CH=STATE|SYM=*|SEQ=3|TS=2026-06-30T09:30:05.000Z|SESSION=CONTINUOUS|PREV=OPENING_AUCTION
STATE|CH=STATE|SYM=AAPL|SEQ=1|TS=2026-06-30T10:02:17.000Z|SESSION=HALTED|PREV=CONTINUOUS
STATE|CH=STATE|SYM=AAPL|SEQ=2|TS=2026-06-30T10:05:00.000Z|SESSION=CONTINUOUS|PREV=HALTED
```

**Fields:**

| Field | Type | Meaning |
|-------|------|---------|
| `SESSION` | enum | New state. On `SYM=*`: `PRE_OPEN`, `OPENING_AUCTION`, `CONTINUOUS`, `CLOSING_AUCTION`, `CLOSED`. On a single symbol: `HALTED` (circuit-breaker/operator halt) or `CONTINUOUS` (resume) |
| `PREV` | enum | Previous state; present on transitions and on halt/resume, omitted on the first baseline `SNAP` |

---

### Channel `INDEX` — index level updates

`INDEX` carries one `IDX` line every time the index level is recalculated.
Since CALF `1.0.0`, the gateway sends an immediate baseline `SNAP` on
subscribe — the same pattern as `TOP`/`STATE`/`DEPTH` — followed by live
`IDX` updates.

**When you get it:** `CH=INDEX|SYM=<index_id>` (e.g. `CH=INDEX|SYM=EDU50`).
`SYM=*` is not valid for `INDEX` — an explicit index id is always required.

**Typical use cases:** index trackers, portfolio benchmark display, monitoring
day-open / day-high / day-low for the composite index.

**Wire example:**

```text
SNAP|CH=INDEX|SYM=EDU50|SEQ=1|TS=2026-06-30T09:30:00.000Z|LEVEL=5100.00|SESSION=PRE_OPEN
IDX|CH=INDEX|SYM=EDU50|SEQ=12|TS=2026-06-30T09:30:01.100Z|LEVEL=5123.45|SESSION=CONTINUOUS|OPEN=5100.00|CHG=+23.45|PCTCHG=+0.46|HIGH=5130.10|LOW=5098.20|AGGCAP=418200000
```

**Fields** (on `CH=INDEX`, `SYM` carries the index id):

| Field | Type | Present | Meaning |
|-------|------|---------|---------|
| `LEVEL` | decimal | always | Current index level |
| `SESSION` | enum | always | Session state at this calculation |
| `OPEN` | decimal | when known | Day-open index level |
| `CHG` | signed decimal | when `OPEN` known | `LEVEL − OPEN` |
| `PCTCHG` | signed decimal | when `OPEN` known | Percent change vs `OPEN` |
| `HIGH` | decimal | when known | Day-high level |
| `LOW` | decimal | when known | Day-low level |
| `AGGCAP` | integer | when known | Aggregate market cap of constituents (Σ price × shares) |

---

### Channel `DEPTH` — aggregated multi-level order book

`DEPTH` carries the top N price levels per side (Level 2 — aggregated by
price, never per individual order). Whenever the ladder changes on either
side, the gateway emits a `DEPTH` line carrying the **complete current
ladder for both sides that currently have resting liquidity** — not a
per-level diff, and not filtered down to only the side that changed. A side
is omitted from the line only when it is empty, never because it happens not
to have moved. A client always replaces its in-memory ladder for both sides
on receipt.

**When you get it:** Subscribe with `CH=DEPTH|SYM=<symbol>`. The gateway
immediately sends a `SNAP` baseline, then streams `DEPTH` updates whenever
the top levels change. `SYM=*` is not valid for `DEPTH` — it is deliberately
excluded because a wildcard depth subscription could multiply one client's
bandwidth footprint by the entire symbol count.

**Typical use cases:** order-book visualisation (DOM/ladder widgets), simple
liquidity/depth analysis, teaching Level 2 concepts.

**Wire example:**

```text
SNAP|CH=DEPTH|SYM=AAPL|SEQ=1|TS=2026-06-30T09:30:00.000Z|LEVELS=10|BIDS=150.10:1200:3,150.09:800:2|ASKS=150.12:900:2,150.13:600:1
DEPTH|CH=DEPTH|SYM=AAPL|SEQ=2|TS=2026-06-30T09:30:00.500Z|LEVELS=10|BIDS=150.10:1400:4,150.09:800:2|ASKS=150.12:900:2,150.13:600:1
```

**Fields:**

| Field | Type | Meaning |
|-------|------|---------|
| `LEVELS` | integer | Levels per side the gateway tracks (`market_data_gateway.depth_levels`, default 10) |
| `BIDS` | list | Bid ladder, best (highest) first, comma-separated `PRICE:QTY:COUNT` triples |
| `ASKS` | list | Ask ladder, best (lowest) first, same encoding |

Each level in `BIDS`/`ASKS` is `PRICE:QTY:COUNT`, comma-separated, best price
first. `QTY` is the total resting quantity at that price; `COUNT` is how many
individual orders were aggregated into it. A side with no liquidity omits its
field entirely — not because it wasn't the side that changed. Every `DEPTH`
line (and the `SNAP`) carries the **complete** current ladder for both sides
that have any resting liquidity — replace, don't merge.

The number of levels per side (`LEVELS`, default 10) is a gateway-wide
setting (`market_data_gateway.depth_levels`) — there is no per-client
override in CALF `1.0.0`. Not every gateway build supports `DEPTH` yet; check
`WELCOME|CH_SUPPORTED=` before relying on it (see "Connecting and
subscribing" below).

---

### Channel `AUCTION` — auction uncross results

`AUCTION` carries one line every time a symbol's auction uncrosses: the
equilibrium price, matched quantity, number of trades generated, and any
remaining imbalance. There is **no baseline `SNAP`** — like `TRADE`, the
stream starts from events that occur after the subscription becomes active.

A subscription to `AUCTION` will also deliver `INDIC` lines during a call
phase — indicative uncross updates before the phase actually closes. See
[CALF protocol → `INDIC`](../../protocols-and-clients/part-2-specifications/030-calf.md#indic).

**When you get it:** Subscribe with `CH=AUCTION|SYM=<symbol>`, or `SYM=*` to
receive every symbol's auction results on one subscription — useful for a
market-wide auction monitor without enumerating tickers. Expect events around
the opening auction, closing auction, and any re-opening auction after a
circuit-breaker halt.

**Typical use cases:** auction monitors, Terminal-style auction panels,
open/close imbalance dashboards, halt re-opening confirmation.

**Wire example:**

```text
AUCTION|CH=AUCTION|SYM=AAPL|SEQ=1|TS=2026-07-20T09:30:00.000Z|EQPX=150.10|EQQTY=48200|TRADES=37|IMBSIDE=BUY|IMBQTY=1400
```

A no-cross auction (no matched quantity) omits `EQPX` and `IMBSIDE`:

```text
AUCTION|CH=AUCTION|SYM=MSFT|SEQ=1|TS=2026-07-20T09:30:00.000Z|EQQTY=0|TRADES=0|IMBQTY=0
```

**Fields:**

| Field | Type | Present | Meaning |
|-------|------|---------|---------|
| `EQPX` | decimal | when a cross occurred | Equilibrium (uncross) price |
| `EQQTY` | integer | always | Matched quantity at the equilibrium price |
| `TRADES` | integer | always | Number of trades generated by the uncross |
| `IMBSIDE` | enum | when an imbalance remains | Side of the remaining imbalance — `BUY` or `SELL` |
| `IMBQTY` | integer | always | Remaining imbalance quantity (`0` when fully matched) |

`EQQTY`, `TRADES`, and `IMBQTY` are always present (`0` when there's nothing
to report); `EQPX` and `IMBSIDE` are omitted rather than sent as `0`/empty
when there was no cross or no imbalance, so don't treat a missing `EQPX` as
a literal zero price.

---

### Channel `CB` — circuit-breaker detail

`CB` carries the same halt/resume events already visible on `STATE`, but with
the operational detail `STATE` doesn't carry: trigger price, reference price,
breaker ladder level, scheduled resume time, and re-opening mode. Think of it
as the detail view behind `STATE`'s simple `HALTED`/`CONTINUOUS` flag.

The gateway sends an immediate `SNAP` for each new `(CB, symbol)` stream,
reflecting the symbol's current status — `STATUS=ACTIVE` with no other
fields if it has never been halted, or the current halt detail if it has.

**When you get it:** Subscribe with `CH=CB|SYM=<symbol>`. `SYM=*` is **not**
valid for `CB` — unlike `AUCTION`, a circuit-breaker event is rare and
per-symbol/operator-relevant rather than a firehose case, so an explicit
symbol is always required.

**Typical use cases:** halt detail panels, breaker-ladder-level display,
resume-time countdowns, distinguishing an automatic trigger from an operator
(`ADMIN_ALL`/`ADMIN_SYMBOL`) halt.

**Wire example — automatic halt, then resume:**

```text
SNAP|CH=CB|SYM=AAPL|SEQ=1|TS=2026-07-20T10:02:17.000Z|STATUS=ACTIVE
CB|CH=CB|SYM=AAPL|SEQ=2|TS=2026-07-20T10:02:17.000Z|STATUS=HALTED|LEVEL=L2|TRIGGERPX=148.20|REFPX=150.10|RESUMEAT=2026-07-20T10:20:00.000Z|SRC=CB
CB|CH=CB|SYM=AAPL|SEQ=3|TS=2026-07-20T10:20:00.000Z|STATUS=ACTIVE|SRC=CB
```

**Wire example — a halt extended by ACE before it reopens:**

A halt does not necessarily end when `RESUMEAT` arrives. If the indicative
uncross price falls outside `[CORRLO, CORRHI]` the symbol stays halted, the
corridor widens one rung, and a fresh call phase begins — see
[Risk Controls - Automated Corridor Expansion](../../operator-market/part-1-open-the-market/040-risk-controls.md#automated-corridor-expansion-ace).

```text
CB|CH=CB|SYM=AAPL|SEQ=4|TS=2026-07-20T13:30:00.010Z|STATUS=HALTED|LEVEL=L1|TRIGGERPX=122.00|REFPX=100.00|RESUMEAT=2026-07-20T13:35:00.000Z|CORRLO=90.00|CORRHI=110.00|EXP=0|SRC=CB
CB|CH=CB|SYM=AAPL|SEQ=5|TS=2026-07-20T13:35:00.010Z|STATUS=HALTED|LEVEL=L1|TRIGGERPX=122.00|REFPX=100.00|RESUMEAT=2026-07-20T13:37:00.000Z|CORRLO=80.00|CORRHI=120.00|EXP=1|SRC=CB|INDICPX=122.00|INDICQTY=500|IMB=BUY
CB|CH=CB|SYM=AAPL|SEQ=6|TS=2026-07-20T13:37:00.010Z|STATUS=ACTIVE|SRC=CB
```

**A client that ignores `EXP`/`CORRLO`/`CORRHI` will show a `RESUMEAT` that has
already passed and report the symbol as overdue to reopen.** Note also that no
`STATE` line accompanies an extension: the symbol was halted before it and is
halted after it, so the coarse session state has not changed.

If the trading day ends before ACE resolves, the resume says so and reports the
price it was forced to print at:

```text
CB|CH=CB|SYM=AAPL|SEQ=9|TS=2026-07-20T16:05:00.010Z|STATUS=ACTIVE|SRC=CB|REASON=CLOSING_BACKSTOP|CLAMPED=1|PRINTPX=120.00
```

`CLAMPED=1` means the price was imposed at the corridor boundary rather than
discovered by the book.

Note that `STATE` also emits its own, simpler pair of lines for the same
halt/resume — `CB` and `STATE` fire independently for the same event, so a
client that wants both just subscribes to both channels; they are not
sequenced against each other.

**Fields:**

| Field | Type | Present | Meaning |
|-------|------|---------|---------|
| `STATUS` | enum | always | `ACTIVE` or `HALTED` |
| `LEVEL` | string | on halt | Circuit-breaker ladder level (e.g. `L1`/`L2`/`L3`) |
| `TRIGGERPX` | decimal | on automatic halt | Price that triggered the breaker |
| `REFPX` | decimal | on automatic halt | Reference price the trigger was measured against |
| `RESUMEAT` | string | on halt, when scheduled | Scheduled resume time, ISO-8601 UTC with ms (same format as `TS`) |
| `SRC` | enum | on halt and resume | What halted the symbol: `CB` or `ADMIN` |

An operator-initiated halt (`ADMIN_ALL`/`ADMIN_SYMBOL`) omits `TRIGGERPX`,
`REFPX`, and `RESUMEAT` since there was no automatic trigger and often no
scheduled time. `SRC` is carried on both the halt and the resume line, since
what caused the halt is as relevant on the way out as on the way in.

There is no "re-opening mode" field, because there is no choice to make: a
halt is the call phase of a reopening auction — LIMIT orders rest, matching
is off — and it always ends in an uncross, published on the `AUCTION`
channel with `REASON=REOPEN` just before the resume.

---

### Channel summary

See the [seven-channel overview table](#the-seven-channels) at the top of the
chapter for the at-a-glance comparison (message type, snapshot behaviour,
wildcard support, and payload per channel).


## When to use CALF — protocol comparison

EduMatcher offers several ways to obtain market data.  The right choice depends
on your context.

| Approach | Transport | Data available | Best for | Not suitable for |
|----------|-----------|---------------|----------|------------------|
| **CALF** (`pm-md-gwy`) | TCP text | TOP, TRADE, STATE, INDEX, DEPTH, AUCTION, CB | External clients; any language; snapshot + replay | Internal Python code that already imports edumatcher |
| **Internal ZMQ PUB** (`:5556`) | ZMQ binary | Raw engine events (`book.*`, `trade.executed`, …) | Internal Python processes (`pm-stats`, bots) | External clients; languages without a ZMQ binding |
| **REST API** (`pm-api-gwy`) | HTTP/JSON | Snapshot queries; order status | Web dashboards; one-shot queries | Low-latency streaming; high-frequency incremental data |
| **WebSocket API** (`pm-api-gwy`) | WebSocket/JSON | Streaming market data (JSON) | Browser-based UIs; REST-native stacks | Latency-critical paths |
| **RALF** (`pm-ralf-gwy`) | TCP text | Post-trade events (fills, positions, clearing) | External clearing, drop-copy, audit consumers | Pre-trade market data; top-of-book streaming |
| **Drop Copy** (ZMQ `:5557`) | ZMQ binary | Fill events only | Internal fill-monitoring processes | General market data |

**Key rules:**

- External client in any language → **use CALF**.
- Internal Python process that imports `edumatcher` → use ZMQ PUB directly via `make_subscriber()`.
- Web UI → use the REST/WebSocket API gateway.
- Post-trade / clearing / audit → use RALF.


## Connecting and subscribing

Every CALF session follows this sequence:

```mermaid
sequenceDiagram
    participant C as Client
    participant G as pm-md-gwy

    C->>G: TCP connect :5570
    C->>G: HELLO|CLIENT=mybot|PROTO=CALF1
    G-->>C: WELCOME|PROTO=CALF1|GW=md-gwy01|HBINT=1|REPLAY=30|EPOCH=3f9a01bc|SYMBOLS=AAPL,MSFT|REF=AAPL:2,MSFT:4|CH_SUPPORTED=AUCTION,CB,DEPTH,INDEX,STATE,TOP,TRADE
    C->>G: SUB|CH=TOP,TRADE|SYM=AAPL,MSFT
    G-->>C: SNAP|CH=TOP|SYM=AAPL|SEQ=100|...
    G-->>C: SNAP|CH=TOP|SYM=MSFT|SEQ=55|...
    loop Live stream
        G-->>C: MD / TRADE / HB
    end
    C->>G: EXIT
```

### Step 1 — Send `HELLO`

```text
HELLO|CLIENT=mybot|PROTO=CALF1
```

`CLIENT` is a free-text identifier (max 32 chars) used for gateway logging.
`PROTO` must be exactly `CALF1` — this does **not** change between CALF
`1.0.0` and earlier gateways.  The gateway replies with `WELCOME` or closes
the connection on protocol error.  Check the `SYMBOLS` field in `WELCOME` for
the list of configured symbols — useful for building a dynamic subscription
list.  `SYMBOLS` is **omitted entirely** if the gateway has not learned of any
symbols yet, so treat a missing field the same as an empty list rather than an
error.  Keep `EPOCH`: it names this run of the gateway, and a later `RESUME`
must quote the `EPOCH` its `LASTSEQ` came from (see "Gap detection and replay
recovery").  Also check `CH_SUPPORTED`: if present, it lists every channel this
gateway build actually supports (e.g. `AUCTION,CB,DEPTH,INDEX,STATE,TOP,TRADE`).
If `CH_SUPPORTED` is **absent**, assume a pre-`1.0.0` gateway that only
supports `TOP`/`TRADE`/`STATE` and no `SYM=*` wildcard outside `STATE`;
`AUCTION` and `CB` are newer still, so check for their individual presence
in `CH_SUPPORTED` rather than assuming they ship together with `DEPTH`/`INDEX`.

### Step 2 — Subscribe

```text
SUB|CH=TOP,TRADE|SYM=AAPL,MSFT
```

Multiple channels and symbols are comma-separated.  The subscription is the
Cartesian product of all listed channels × symbols.  Multiple `SUB` lines are
cumulative; existing subscriptions are preserved.

Since CALF `1.0.0`, `SYM=*` also works for `TOP` and `TRADE`:

```text
SUB|CH=TOP,TRADE,STATE|SYM=*
```

### Step 3 — Receive snapshots

For each new `TOP`, `STATE`, `INDEX`, `DEPTH`, or `CB` subscription pair the
gateway sends an immediate `SNAP`.  Store the `SEQ` — it is your baseline
sequence number for that stream.  `TRADE` and `AUCTION` never get a baseline
`SNAP`.

A wildcard `TOP` subscription (`SYM=*`) is the one exception to "one `SNAP`
per pair": it produces **one `SNAP` per symbol the gateway currently knows
about**, not a single `SNAP` with a literal `SYM=*`. Expect a burst of
per-symbol `SNAP` lines, then live `MD` for any symbol — including symbols
that only become known later — through that one subscription.

Build a per-symbol state dictionary seeded from the `SNAP`, then merge each
subsequent `MD` into it.

### Step 4 — Cancel subscriptions

```text
UNSUB|CH=TRADE|SYM=MSFT
```

`UNSUB` is idempotent — removing a pair you are not subscribed to has no effect.

### Step 5 — Handle heartbeats

When the stream is quiet the gateway sends periodic heartbeats (`HB|TS=...`),
which keep the session alive on their own — a listener never has to send
anything to stay connected. You can still probe with `PING`; the gateway
replies `PONG|TS=…`. The connection is closed only when nothing has flowed in
*either* direction for `idle_timeout_sec` seconds, which in practice means
writes to your client have stopped succeeding; the gateway sends
`EXIT|REASON=idle_timeout` first.

### Step 6 — Disconnect

```text
EXIT
```


## Subscribing to a targeted subset

Subscribe only to what you need to minimise gateway-side fanout and parsing
overhead.

| Goal | `SUB` line |
|------|------------|
| Best bid/ask for one symbol | `SUB\|CH=TOP\|SYM=AAPL` |
| Trade tape for one symbol | `SUB\|CH=TRADE\|SYM=AAPL` |
| Everything for one symbol | `SUB\|CH=TOP,TRADE,STATE\|SYM=AAPL` |
| Session state only (all symbols) | `SUB\|CH=STATE\|SYM=*` |
| Top-of-book for every symbol | `SUB\|CH=TOP\|SYM=*` (CALF `1.0.0`+) |
| Market-wide trade tape | `SUB\|CH=TRADE\|SYM=*` (CALF `1.0.0`+) |
| Top and trades for several symbols | `SUB\|CH=TOP,TRADE\|SYM=AAPL,MSFT,GOOG` |
| Index level | `SUB\|CH=INDEX\|SYM=EDU50` |
| Order book ladder for one symbol | `SUB\|CH=DEPTH\|SYM=AAPL` (CALF `1.0.0`+) |
| Auction results for one symbol | `SUB\|CH=AUCTION\|SYM=AAPL` |
| Market-wide auction monitor | `SUB\|CH=AUCTION\|SYM=*` |
| Circuit-breaker detail for one symbol | `SUB\|CH=CB\|SYM=AAPL` |
| Build up incrementally | Multiple `SUB` lines are cumulative |

!!! tip "Symbol discovery"
    The `SYMBOLS` field in `WELCOME` lists all configured symbols as a
    comma-separated string.  Use it instead of hard-coding symbol names.

!!! tip "Capability discovery"
    The `CH_SUPPORTED` field in `WELCOME` lists every channel this gateway
    build supports (e.g. `AUCTION,CB,DEPTH,INDEX,STATE,TOP,TRADE`). Check it
    before subscribing to `DEPTH`/`AUCTION`/`CB` or relying on the
    `TOP`/`TRADE` wildcard so your client degrades gracefully against an
    older gateway instead of handling an `ERR` reactively.


## Gap detection and replay recovery

Every stream has an independent, monotonically increasing `SEQ` starting at 1.
Track `last_seq[(CH, SYM)]` on every received message and check:

```
gap detected when:  received_seq != last_seq + 1
```

**Recovery option 1 — replay within window**

Reconnect, then send one `RESUME` per stream you were following. `EPOCH` is
the `WELCOME|EPOCH=` of the gateway run each `LASTSEQ` was received from, so
keep it with your positions:

```text
HELLO|CLIENT=mybot|PROTO=CALF1
RESUME|CH=TOP|SYM=AAPL|LASTSEQ=99|EPOCH=3f9a01bc
RESUME|CH=TRADE|SYM=AAPL|LASTSEQ=41|EPOCH=3f9a01bc
```

The gateway replays all events with `SEQ` greater than each `LASTSEQ` that are
still inside the replay window (`replay_window_sec`, default 30 s), then
continues live.

**Recovery option 2 — replay miss**

If the requested `LASTSEQ` is older than the window the gateway sends
`ERR|CODE=REPLAY_MISS|...`. On `TOP`, `STATE`, `INDEX`, `DEPTH` and `CB` a
fresh `SNAP` follows: accept it and reset your local state for that stream.

On `TRADE` and `AUCTION` **no `SNAP` follows** — a past print has no current
state to snapshot, so the missed events are gone for good. If you present
`TRADE` as a time-and-sales record, mark the hole rather than closing the two
sides over it; a record with an unmarked gap is worse than one that admits it.

The session stays open either way, so your other `RESUME` requests are
unaffected.

**Recovery option 3 — the gateway cannot place `LASTSEQ`**

If `EPOCH` names another gateway run (the gateway restarted, so its
sequences began again at 1 and nothing it holds continues your position),
the buffer has aged out everything after `LASTSEQ`, or `LASTSEQ` is ahead of
the stream (the gateway has never emitted that `(CH, SYM)` that far), the
answer is also `ERR|CODE=REPLAY_MISS` (with a `SNAP` on the snapshot-backed
channels). The epoch check holds even when the restarted gateway's own stream
has already passed your `LASTSEQ`. Zero replay lines with no error mean only
that you were already up to date.

!!! note "`RESUME` is per stream, and repeatable"
    Each `RESUME` recovers one `(CH, SYM)` stream, because `LASTSEQ` describes
    one stream's position. Send as many as you have streams. Earlier gateway
    builds carried this as a `RESUME=1` flag on `HELLO`, which — since `HELLO`
    is processed once per connection — could only ever recover a single
    stream; multi-stream clients had to fall back on re-`SUB` and lose the gap.

!!! warning "`SYM=*` is never valid on `RESUME`"
    Unlike `SUB`, where `SYM=*` is accepted for `TOP`/`TRADE`/`STATE`/`AUCTION`,
    a `RESUME|...|SYM=*` request is always rejected with
    `ERR|CODE=INVALID_SYMBOL` — even for those same channels. `RESUME` only
    ever replays one concrete symbol. The session stays open, so you can
    correct the request and try again.


## Examples and libraries

`docs/examples/calf/` contains ready-to-run Python and C clients, plus a
standalone gap-recovery library, and the package ships a production-grade
Python client as `edumatcher.calf_client`. Pick based on what you're doing:

```
docs/examples/calf/
├── README.md              # what's here, and when to reach for edumatcher.calf_client instead
├── calf_parser.py         # minimal parser + serializer library (Python)
├── calf_subscriber.py     # full working subscriber example (Python)
├── calf_parser.h          # minimal parser + serializer library (C)
├── calf_parser.c
├── calf_recovery.h        # sequence tracking / gap detection / replay
├── calf_recovery.c        #   reconciliation — pure functions, no sockets
├── calf_recovery_test.c   # self-test for calf_recovery, no gateway needed
├── calf_subscriber.c      # full working subscriber example (C)
└── Makefile               # builds calf_subscriber and calf_recovery_test
```

!!! tip "Writing a real Python client? Don't start from the example."
    [`edumatcher.calf_client`](#the-production-python-client-edumatchercalf_client)
    ships with the package and already handles reconnect, gap repair, `REF`
    precision, and optional cached state. `calf_subscriber.py` is deliberately
    standalone — it exists to show the protocol itself, in a form that ports
    cleanly to a language with no library yet, not to be imported.

Each piece, in order of "how much does it do for you":

| Piece | Language | What it is | When to reach for it |
|---|---|---|---|
| `edumatcher.calf_client` | Python | Production client library: reconnect/backoff, gap repair, `REF` precision, cached `MarketState` | Building a real Python bot, recorder, or dashboard backend |
| `calf_subscriber.py` | Python | Full example: `TOP`/`TRADE`/`STATE`/`DEPTH`/`INDEX`, gap detection **and** `RESUME` repair, `REF`-aware price formatting | Learning the protocol in Python; porting the pattern to a language with no library |
| `calf_subscriber.c` | C | Same coverage as the Python example, prices printed verbatim (no `REF` formatting) | Learning the protocol in C; a latency-sensitive or dependency-free environment |
| `calf_recovery.h`/`.c` | C | Just the sequence-tracking/gap/replay state machine, socket-free | Understanding or reusing the recovery logic in isolation, independent of I/O |
| `calf_parser.py` / `calf_parser.h`+`.c` | Python / C | Just the line parser/serializer (`MSGTYPE\|KEY=VALUE`) | Bootstrapping a client in a new language; no channel semantics, no `REF`, no recovery |

### The production Python client: `edumatcher.calf_client`

For real Python usage — not learning the wire format — use this instead of
`calf_subscriber.py`. It is the same package the engine's own tooling is
built on, so it stays correct as the protocol grows.

```python
from edumatcher.calf_client import CalfClient, CalfClientOptions

client = CalfClient(CalfClientOptions(symbols=["AAPL"]))
client.run(on_frame=lambda f: print(f.msg_type, f.fields))
```

It gives you two layers, and you pick per use case:

- **Raw frames** — every message, already de-duplicated and gap-checked,
  via the `on_frame` callback above.
- **Cached state** — `client.state` (a `MarketState`, present when
  `track_state=True`, the default) folds those frames into current
  top-of-book, depth ladder, session phase, and halt status, so you read
  "what is true now" instead of replaying deltas yourself:

```python
def on_frame(frame):
    book = client.state.top("AAPL")
    if book:
        print(client.reference.format_price("AAPL", book.bid))

client.run(on_frame=on_frame, on_gap=lambda g: print("lost", g.count))
```

`CalfClientOptions` covers the same ground you would otherwise hand-roll:
`host`/`port`/`client_name`, `channels`/`symbols`/`index_ids` to subscribe
on connect and again after every reconnect, `extra_subscriptions` for
additional `(channel, symbol)` pairs held across reconnects the same way —
the route to per-symbol `DEPTH`/`CB` alongside a wildcard `TOP`/`TRADE`/
`STATE` subscription, since those can't ride one wildcard `SUB` together,
`reconnect`/`reconnect_min_sec`/`reconnect_max_sec`/`connect_timeout_sec`
for backoff, `ping_interval_sec` for keepalive, `track_state` to
enable/disable the `MarketState` cache, `request_symbols` to send `SYMBOLS`
after the handshake (on by default, since `WELCOME|SYMBOLS=` is optional),
and `auto_recover` to control whether gaps are repaired automatically or
only reported via `on_gap` — set it `False` for a passive observer (a spy,
a tap, a recorder) that must show the wire exactly as it is, with nothing
sent upstream and nothing withheld.

### Zero-dependency minimal client

For a quick smoke-test or a self-contained script that has no local imports:

```python
import socket

sock = socket.create_connection(("127.0.0.1", 5570))
sock.sendall(b"HELLO|CLIENT=bot01|PROTO=CALF1\n")
sock.sendall(b"SUB|CH=TOP,TRADE|SYM=AAPL\n")

buf = bytearray()
while True:
    chunk = sock.recv(4096)
    if not chunk:
        break
    buf.extend(chunk)
    while b"\n" in buf:
        idx = buf.index(b"\n")
        line = buf[:idx].decode("utf-8").strip()
        del buf[:idx + 1]
        if line:
            print(line)
```

!!! warning "TCP is a byte stream"
    Never assume one `recv()` equals one message.  Always buffer and split on
    newlines as shown above.

### Using the `calf_parser.py` library

`calf_parser.py` in `docs/examples/calf/` provides `parse_calf_line` and
`build_calf_line`:

```python
from calf_parser import parse_calf_line, build_calf_line, CalfMessage

# Parse a line received from the gateway
msg: CalfMessage = parse_calf_line("MD|CH=TOP|SYM=AAPL|SEQ=101|BID=150.11|BIDSZ=1400")
print(msg.msg_type)   # "MD"
print(msg.fields)     # {"CH": "TOP", "SYM": "AAPL", "SEQ": "101", ...}

# Build a line to send to the gateway
line: str = build_calf_line("SUB", {"CH": "TOP,TRADE", "SYM": "AAPL"})
# → "SUB|CH=TOP,TRADE|SYM=AAPL\n"
```

### Annotated end-to-end subscriber

This snippet is a condensed version of `calf_subscriber.py` annotated to
highlight the key CALF patterns.

```python
import socket
from calf_parser import parse_calf_line, build_calf_line


class LineReader:
    """Buffer TCP bytes and yield complete CALF lines."""

    def __init__(self, sock: socket.socket) -> None:
        self.sock = sock
        self.buf = bytearray()

    def recv_line(self) -> str:
        while True:
            nl = self.buf.find(b"\n")
            if nl >= 0:
                line = bytes(self.buf[:nl])
                del self.buf[:nl + 1]
                return line.decode("utf-8", errors="replace")
            chunk = self.sock.recv(4096)
            if not chunk:
                raise RuntimeError("gateway closed connection")
            self.buf.extend(chunk)


def send(sock: socket.socket, msg_type: str, fields: dict[str, str]) -> None:
    sock.sendall(build_calf_line(msg_type, fields).encode())


with socket.create_connection(("127.0.0.1", 5570), timeout=5) as sock:
    reader = LineReader(sock)

    # Authenticate
    send(sock, "HELLO", {"CLIENT": "mybot", "PROTO": "CALF1"})
    welcome = parse_calf_line(reader.recv_line())
    assert welcome.msg_type == "WELCOME", f"unexpected: {welcome}"
    known_symbols = welcome.fields.get("SYMBOLS", "").split(",")
    print(f"Connected. Gateway knows: {known_symbols}")

    # Subscribe
    send(sock, "SUB", {"CH": "TOP,TRADE", "SYM": "AAPL,MSFT"})
    send(sock, "SUB", {"CH": "STATE", "SYM": "*"})

    # Per-stream state
    top: dict[str, dict[str, str]] = {}           # symbol → current top fields
    last_seq: dict[tuple[str, str], int] = {}     # (CH, SYM) → last seen SEQ

    while True:
        msg = parse_calf_line(reader.recv_line())

        if msg.msg_type in ("MD", "TRADE", "STATE", "IDX", "DEPTH", "SNAP"):
            ch  = msg.fields.get("CH", "")
            sym = msg.fields.get("SYM", "")
            seq = int(msg.fields.get("SEQ", "0"))

            # Gap check. A SNAP re-baselines and is never a gap; a SEQ at or
            # below the baseline is a replayed duplicate unless it falls in a
            # range you actually asked RESUME to backfill.
            prev = last_seq.get((ch, sym))
            if msg.msg_type == "SNAP":
                pass                                   # baseline: just record it
            elif prev is not None and seq <= prev:
                continue                               # already seen; drop it
            elif prev is not None and seq != prev + 1:
                print(f"GAP on ({ch},{sym}): expected {prev + 1}, got {seq}")
                # → recover in place: RESUME|CH=..|SYM=..|LASTSEQ=<prev>
            last_seq[(ch, sym)] = seq

            # This example only subscribes to TOP/TRADE/STATE, so it only
            # special-cases CH=="TOP" here. A SNAP for CH=="INDEX" or
            # CH=="DEPTH" carries the same field shape as the IDX/DEPTH
            # message respectively (see the elif branches below) — seed
            # local state for those the same way if you subscribe to them.
            if msg.msg_type == "SNAP" and ch == "TOP":
                # Seed local state from baseline
                top[sym] = {k: v for k, v in msg.fields.items()
                            if k in ("BID", "BIDSZ", "ASK", "ASKSZ", "LAST", "LASTSZ")}
                print(f"SNAP  {sym}: {top[sym]}")

            elif msg.msg_type == "MD":
                # Merge incremental update
                top.setdefault(sym, {}).update(
                    {k: v for k, v in msg.fields.items()
                     if k in ("BID", "BIDSZ", "ASK", "ASKSZ", "LAST", "LASTSZ")}
                )
                print(f"TOP   {sym}: BID={top[sym].get('BID')} ASK={top[sym].get('ASK')}")

            elif msg.msg_type == "TRADE":
                print(f"TRADE {sym}: PX={msg.fields['PX']} QTY={msg.fields['QTY']} SIDE={msg.fields['SIDE']}")

            elif msg.msg_type == "STATE":
                print(f"STATE {sym}: {msg.fields.get('PREV','?')} → {msg.fields['SESSION']}")

            elif msg.msg_type == "IDX":
                print(f"IDX   {sym}: LEVEL={msg.fields['LEVEL']} CHG={msg.fields.get('CHG','n/a')}")

            elif msg.msg_type == "DEPTH":
                bids = msg.fields.get("BIDS", "")
                asks = msg.fields.get("ASKS", "")
                n_bids = bids.count(",") + 1 if bids else 0
                n_asks = asks.count(",") + 1 if asks else 0
                print(f"DEPTH {sym}: {n_bids} bid levels, {n_asks} ask levels")

        elif msg.msg_type == "HB":
            pass  # heartbeat — ignore or use for liveness tracking

        elif msg.msg_type == "ERR":
            print(f"ERR {msg.fields['CODE']}: {msg.fields.get('DETAIL','')}")
            if msg.fields["CODE"] == "SLOW_CLIENT":
                break  # terminal — must reconnect
```

### Run the bundled examples

`calf_subscriber.py` has no `--channels` flag — the channel set is fixed by
design (it demonstrates the Cartesian-subscribe pattern, not a configurable
client): it always subscribes to `TOP,TRADE,STATE,DEPTH` for the symbols you
pass, filtered down to whatever `WELCOME|CH_SUPPORTED=` actually advertises,
plus a separate session-wide `STATE|SYM=*` unless you pass
`--no-state-wildcard`. `INDEX` is opt-in via `--index`, since it needs an
index id rather than a symbol.

```bash
cd docs/examples/calf

# Default run: TOP/TRADE/STATE/DEPTH for one symbol, plus session-wide STATE
python3 calf_subscriber.py --host 127.0.0.1 --port 5570 --symbols AAPL

# Several symbols
python3 calf_subscriber.py --symbols AAPL,MSFT

# Also subscribe an index feed (skipped with a warning if INDEX isn't advertised)
python3 calf_subscriber.py --symbols AAPL --index EDU100

# Skip the extra session-wide STATE|SYM=* subscription
python3 calf_subscriber.py --symbols AAPL --no-state-wildcard

# Send one explicit RESUME after the handshake, to see replay in isolation
# (gaps noticed while running are always resumed automatically, regardless
# of this flag)
# (--epoch defaults to the run this connection reaches)
python3 calf_subscriber.py --resume --resume-ch TOP --resume-sym AAPL --lastseq 1042
```

Run `python3 calf_subscriber.py --help` for the full flag list.

For a C client (useful for latency-sensitive or dependency-free
environments — it prints wire values verbatim and needs no `REF` handling):

```bash
cd docs/examples/calf && make
./calf_subscriber 127.0.0.1 5570 AAPL,MSFT EDU100
```

Arguments are positional: `host [port [symbols [index_id]]]`. `symbols` is
a comma-separated list (default `AAPL`); `index_id` is optional and, if
omitted, the `INDEX` subscription is skipped entirely. Press Ctrl-C for a
clean shutdown — the client traps `SIGINT` and closes the socket instead of
being killed mid-syscall.

### The recovery library in isolation: `calf_recovery`

Both the Python and C examples detect a `SEQ` gap and repair it with
`RESUME` — not just notice it. In the C example that logic is factored out
into `calf_recovery.h`/`.c`: a small state machine with no sockets, threads,
or timers, built around the same three rules documented under
[Gap detection and replay recovery](#gap-detection-and-replay-recovery)
above (replay overlaps live traffic; a `SNAP` re-baselines and is never a
gap; sequence never moves backward within one connection). Feed it
`(msg_type, CH, SYM, SEQ)` for each inbound line and it tells you whether to
process the message and whether to send a `RESUME`:

```c
calf_recovery_t rec;
calf_recovery_init(&rec);
calf_recovery_new_connection(&rec);          // after each connect

calf_gap_t gap;
calf_action_t act = calf_recovery_observe(&rec, msg.msg_type,
                                          ch, sym, seq, &gap);
if (act == CALF_DROP) continue;              // replayed duplicate
if (act == CALF_RESUME) {
    char line[CALF_RESUME_LINE_LEN];
    calf_recovery_build_resume(line, sizeof(line), &gap, epoch);  // WELCOME|EPOCH=
    send_line(fd, line);
}
if (act == CALF_GAP_UNREPAIRABLE) {
    // no RESUME will fill this: TRADE/AUCTION have no SNAP, or the hole is
    // outside the replay window. Surface it -- an unmarked hole is worse
    // than one that admits it -- then use the message.
}
// CALF_PROCESS, or after any of the above: use the message
```

A fourth outcome, `CALF_GAP_UNREPAIRABLE`, means the hole cannot be closed
at all — either the channel has no replay path (`TRADE`/`AUCTION`) or the
gap is already outside the replay window. Don't fold it silently into the
same handling as `CALF_PROCESS`.

Because it takes no socket, it has its own self-test that runs without a
gateway:

```bash
cd docs/examples/calf
make test
```

Worth reading even if you're not writing C: the header comments in
`calf_recovery.h` are a second, denser statement of the same recovery rules
`calf_subscriber.py`'s `SequenceTracker` class implements in Python — seeing
the same logic in two languages is often what makes it click.


## Common errors and fixes

| Error code        | Typical cause                                    | Action                                            |
|-------------------|--------------------------------------------------|---------------------------------------------------|
| `AUTH_REQUIRED`   | `SUB` sent before `HELLO`, or `HELLO` with a missing `CLIENT` or wrong/missing `PROTO` | Send `HELLO\|CLIENT=…\|PROTO=CALF1` first |
| `INVALID_CHANNEL` | Unknown `CH` value                               | Use `TOP`, `TRADE`, `STATE`, `INDEX`, `DEPTH`, `AUCTION`, or `CB` |
| `INVALID_SYMBOL`  | Unknown symbol; or `SYM=*` used with `INDEX`/`DEPTH`/`CB`; or `SYM=*` used at all on `RESUME` | Use configured symbols; `SYM=*` only for `STATE`/`TOP`/`TRADE`/`AUCTION` on `SUB` — never on `RESUME` |
| `SUB_LIMIT`       | Too many subscribed symbols                      | Reduce requested symbol set                       |
| `RATE_LIMITED`    | Client exceeded `max_messages_per_second`        | Slow down the send rate; connection stays open    |
| `REPLAY_MISS`     | Requested replay is outside buffer window        | On `TOP`/`STATE`/`INDEX`/`DEPTH`/`CB`, accept the fresh `SNAP` and reset the baseline. On `TRADE`/`AUCTION` none follows — the events are gone; mark the gap |
| `SLOW_CLIENT`     | Client cannot drain the outbound stream fast enough | Backlog is dropped, this `ERR` is sent, then the connection is closed — reconnect and process faster |
| `BAD_MESSAGE`     | Malformed or oversized line (> 4096 bytes)       | Fix line syntax/framing                           |

!!! note "Connection refused with no CALF response at all"
    If the gateway is already at `max_connections`, it accepts the TCP socket
    and closes it immediately — there is no `HELLO`/`WELCOME` exchange and no
    `ERR` line, so this looks like a bare connection failure, not a protocol
    error. Treat an immediate disconnect right after connecting (before any
    `WELCOME`) as a possible sign the gateway is at its connection cap.


## Operational checklist

1. Confirm `pm-engine` is running and publishing (`pm-engine --verbose`)
2. Confirm `pm-md-gwy` is running
3. Confirm TCP port is reachable (`nc 127.0.0.1 5570`)
4. Confirm `HELLO` receives `WELCOME`
5. Confirm `SUB` receives expected `SNAP` and live flow
6. Track `SEQ` per stream; on reconnect send one `RESUME` per stream with `LASTSEQ`
7. On `REPLAY_MISS`: accept the recovery `SNAP` and reset local state — except on `TRADE`/`AUCTION`, where none is sent and the gap is permanent
8. Drop any replayed message at or below the `SEQ` you already recorded: `RESUME` returns everything past `LASTSEQ`, duplicates included


## Building tools on top of the feed

CALF is deliberately trivial to consume, which makes it a great base for small,
satisfying tools. Each of these is well under a hundred lines on top of the
patterns already shown:

| Tool idea | Channels | Sketch |
|-----------|----------|--------|
| Time-and-sales tape | `TRADE` (`SYM=*`) | print each `TRADE`, colour by `SIDE`, tally volume |
| Live price board | `TOP` (`SYM=*`) | keep a `symbol → top` dict, redraw a table on each `MD` |
| DOM / ladder widget | `DEPTH` | replace the ladder on each `DEPTH` line; render bids/asks |
| VWAP / OHLCV recorder | `TRADE` | accumulate Σ(px·qty) and Σqty per symbol per interval |
| CSV / Parquet recorder | `TRADE`, `TOP` | append every line to disk for replay and back-testing |
| Halt-aware alert bot | `STATE` | alert on `SESSION=HALTED`, clear on resume |
| Index dashboard | `INDEX` | plot `LEVEL` / `PCTCHG` across the day |
| Auction monitor | `AUCTION` (`SYM=*`) | print each uncross; flag large `IMBQTY` remainders |
| Circuit-breaker panel | `CB` | show `STATUS`/`LEVEL`/`RESUMEAT` per halted symbol, clear on resume |

### Anatomy of a robust client

Whatever you build, the same six habits keep it correct:

1. **Frame properly** — buffer TCP bytes and split on `\n`; one `recv()` is *not*
   one message.
2. **Handshake first** — send `HELLO`, wait for `WELCOME`, then read `SYMBOLS` and
   `CH_SUPPORTED` before subscribing.
3. **Seed then update** — initialise state from the `SNAP`, then merge each `MD`
   (TOP) or replace the ladder on each `DEPTH`.
4. **Watch `SEQ`** — track it per `(CH, SYM)`; on a gap, reconnect and `RESUME`
   or re-`SUB` for a fresh `SNAP`.
5. **Stay alive** — treat `HB` as a liveness signal, answer nothing; treat
   `ERR|CODE=SLOW_CLIENT` as a sign to reconnect and consume faster, and
   `EXIT|REASON=…` as the gateway ending the session.
6. **Degrade gracefully** — if `CH_SUPPORTED` lacks `DEPTH`/`INDEX`/`AUCTION`/`CB`,
   fall back instead of subscribing blindly.

### Browser clients need a server-side bridge

A web browser **cannot open a raw TCP socket**, so browser JavaScript cannot
connect to `pm-md-gwy` on `:5570` directly — browsers only speak HTTP, WebSocket,
and WebRTC. You have two options:

1. **Use the built-in WebSocket feed.** The [API Gateway](050-api-gateway.md)
   already exposes streaming market data as JSON over WebSocket — the
   browser-native path, no extra code to write.
2. **Write a small bridge** that holds one TCP CALF connection server-side and
   relays each line to the browser over WebSocket. This keeps the exact CALF
   stream and is an excellent learning project.

```mermaid
flowchart LR
    B["Browser page\n(WebSocket client)"] -- "ws://…" --> P["Bridge\n(WebSocket ⇄ TCP)"]
    P -- "TCP :5570\nHELLO / SUB / CALF lines" --> G["pm-md-gwy"]
    G -- "CALF lines" --> P -- "one line per ws message" --> B
```

A minimal bridge stub (Python, `asyncio` + `websockets`) — enough to stream one
subscription to any number of browser tabs:

```python
import asyncio, websockets   # pip install websockets

CALF_HOST, CALF_PORT = "127.0.0.1", 5570
SUB = b"HELLO|CLIENT=bridge|PROTO=CALF1\nSUB|CH=TOP,TRADE|SYM=*\n"

async def bridge(ws):
    # One upstream CALF connection per browser client (simple 1:1 model).
    reader, writer = await asyncio.open_connection(CALF_HOST, CALF_PORT)
    writer.write(SUB)
    await writer.drain()
    try:
        buf = bytearray()
        while True:
            chunk = await reader.read(4096)
            if not chunk:
                break
            buf.extend(chunk)
            while b"\n" in buf:
                nl = buf.index(b"\n")
                line = bytes(buf[:nl]).decode("utf-8", "replace")
                del buf[:nl + 1]
                if line:
                    await ws.send(line)          # forward CALF line to the browser
    finally:
        writer.close()

async def main():
    async with websockets.serve(bridge, "127.0.0.1", 8080):
        await asyncio.Future()   # run forever

asyncio.run(main())
```

The browser then consumes it with a few lines:

```javascript
const ws = new WebSocket("ws://127.0.0.1:8080");
ws.onmessage = (e) => {
  const [type, ...kv] = e.data.split("|");
  const f = Object.fromEntries(kv.map(p => p.split("=")));
  if (type === "TRADE") console.log(`${f.SYM} ${f.QTY}@${f.PX} ${f.SIDE}`);
};
```

!!! tip "Production hardening"
    The stub keeps one upstream connection **per** browser client for clarity. A
    real bridge would hold a **single** CALF connection and fan its lines out to
    all connected browsers, apply the same `SEQ`/`RESUME` recovery described
    above, and authenticate the WebSocket side. Treat it as a starting point, not
    a finished service.


## See also

**In this book:**

- `docs/examples/calf/README.md` — the examples directory's own guide to what's there and which client to start from
- [Risk Controls](../../operator-market/part-1-open-the-market/040-risk-controls.md) — circuit-breaker mechanics behind the `CB` channel and `STATE` halt/resume events
- [API Gateway](050-api-gateway.md) — REST and WebSocket market data alternative
- [Post-Trade Dissemination (RALF)](040-ralf-gateway.md) — fills and post-trade events

**Reference Manual:**

- [Processes](../../reference-manual/part-1-command-line/010-processes-environment-and-ports.md#pm-md-gwy-calf-market-data-gateway) — where `pm-md-gwy` sits in the process model

**Protocols and Clients:**

- [External Protocols Overview](../../protocols-and-clients/part-1-choosing-and-connecting/010-protocols-overview.md) — ALF, BALF, CALF, RALF at a glance
- [Appendix — CALF Protocol](../../protocols-and-clients/part-2-specifications/030-calf.md) — normative wire format, full field tables, sequencing rules, including the `AUCTION` and `CB` message definitions
- [CALF Protocol Spy (pm-calf-spy)](../../protocols-and-clients/part-4-writing-clients/040-the-spy-tools-calf.md) — read-only CLI for watching the raw feed, human-readable or JSON
- [Messages Reference](../../protocols-and-clients/part-5-message-reference/010-message-reference.md) — CALF messages in the full message catalogue
