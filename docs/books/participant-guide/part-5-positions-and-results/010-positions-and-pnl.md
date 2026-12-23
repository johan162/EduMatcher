# Positions and P&L

<a id="pm-clearing-clearing-pl"></a>
<a id="pm-clearing-cli-clearing-query-cli"></a>

!!! note "Learning objectives"
    After reading this page you will understand:

    - What P&L and clearing mean in an exchange context
    - How long and short positions are tracked and how VWAP average cost works
    - The difference between realized and unrealized P&L
    - How the `pm-clearing` process subscribes to trade and lifecycle events
    - The SQLite database schema and what each table stores
    - How to query clearing data using every `pm-clearing-cli` command verb
    - How to inspect end-of-day marks and gateway session history
    - A practical cookbook for answering clearing-house questions from the command line
    - How to read your own clearing record over the REST API

    **Prerequisite**: Complete [Your First Trade](../../quick-start/part-1-see-it-run/030-your-first-trade.md).


## What this page covers

**P&L** stands for **Profit and Loss**: the running tally of how much money
each trader has made or lost. **Clearing** in an exchange context follows
executed trades, establishes the participants' obligations and records
their positions and transaction history.

In a real exchange, clearing involves counterparty risk management, margin
calls, and settlement cycles (T+1 or T+2). EduMatcher instead records
trades and maintains positions and P&L during the day, without credit risk.
After a close, `pm-eod` separately records settlement of the change in
close-to-close P&L. This is a simulation, not a transfer of real money;
see [Your End-of-Day Statement](020-your-end-of-day-statement.md).

EduMatcher v2 uses a **two-component clearing system**:

| Component | Role |
|-----------|------|
| `pm-clearing` | Long-running subscriber: reads every `trade.executed` event, maintains in-memory positions and P&L, and writes batched results to `clearing.db` (SQLite) |
| `pm-clearing-cli` | One-shot query tool: reads from `clearing.db` and prints human-friendly or machine-readable output without SQL |


## Starting the clearing process

```bash
pm-clearing
```

No arguments are required. The process connects to the engine's PUB socket
(port 5556), creates or opens `data/clearing.db`, and begins tracking P&L. It
also binds a health socket (`127.0.0.1:5563` by default) that answers
[`pm-clearing-cli health`](#health-process-liveness-and-database-health) pings.
It can be started before or after trading begins: it will pick up all trades
from the moment it subscribes.

**Warm start on restart.** If `clearing.db` already contains positions,
`pm-clearing` rebuilds its in-memory ledger from `gateway_symbol_positions`
before it subscribes, so a restart *accumulates* onto the durable position
state instead of resetting every position to flat and overwriting it. This
means `pm-clearing` can be stopped and restarted mid-session without corrupting
positions or P&L.

### Message flow

```mermaid
sequenceDiagram
    participant E  as pm-engine
    participant C  as pm-clearing
    participant DB as clearing.db (SQLite WAL)
    participant Q  as pm-clearing-cli

    E->>C: trade.executed (price + tick_decimals)
    C->>C: buffer trade in memory (dedup on (id, ts_ns))
    note over C: repeat until size=100 or 5s elapsed
    C->>DB: BEGIN TRANSACTION
    C->>DB: INSERT OR IGNORE → trade_events
    C->>DB: UPSERT → gateway_symbol_positions
    C->>DB: UPSERT → gateway_daily_summary
    C->>DB: COMMIT

    E->>C: system.eod (book.snapshot() list)
    C->>C: force-flush buffer, apply EOD marks (last_price → ticks)
    C->>DB: UPSERT updated positions + EOD row → session_events

    E->>C: system.gateway_auth.{id} (connect accepted)
    C->>DB: INSERT → gateway_sessions (connect row)

    E->>C: system.gateway_bye.{id} (disconnect)
    C->>C: force-flush the trade buffer
    C->>DB: UPDATE gateway_sessions (disconnect time + reason)

    E->>C: session.state (phase transition)
    C->>DB: INSERT → session_events (PHASE row)

    Q->>DB: SELECT (read-only, WAL allows concurrent reads)
    DB-->>Q: rows
```

### Optional arguments

```text
pm-clearing [OPTIONS]

  --datapath PATH        Data directory or explicit .db file path
  --db-name NAME         SQLite filename within data dir (default: clearing.db)
  --flush-size N         Max buffered trades before flush (1..100, default: 100)
  --flush-interval SEC   Max seconds between flushes (>=0.1, default: 5)
  --print-every N        Print a P&L table of every position every N trades
                         (0 = never, the default)
  --retention-days N     Delete trade_events rows and close snapshots older
                         than N days on startup and at every close; the
                         newest close snapshot is kept (default: 90; 0 =
                         disable pruning)
  --log-level LEVEL      Explicit log level: CRITICAL, ERROR, WARNING,
                         INFO, DEBUG (default: WARNING)
  --log-target TARGET    Where operational logs go: server (default,
                         auto-detected pm-log-srv), stdout, or file
  --log-file PATH        Log file path (required with --log-target file)
  --log-failover-timeout SEC
                         Grace window before falling back to a local log file
                         when pm-log-srv is unreachable (default: 30)
  -v, --verbose          Increase verbosity (-v: INFO, -vv: DEBUG)
  -q, --quiet            Explicit WARNING log level (the default)
  --sql-trace            Log executed SQLite SQL statements (off by default)
  --version              Show version and exit
  --help                 Show help and exit
```

!!! note "Trade-date bucketing and the session timezone"
    Each trade is assigned a `trade_date` (used by `gateway_daily_summary`,
    the `daily`/`dates` verbs, and the EOD row) based on the calendar day of
    its timestamp in the deployed config's `locale.session_timezone`. The
    default is `Europe/Stockholm`. Set it to the exchange's local timezone so
    an evening session, or any session that straddles 00:00 UTC, stays in
    a single `trade_date` bucket instead of being split across two days.

### What pm-clearing subscribes to

`pm-clearing` subscribes to these topics on the engine PUB socket:

| Topic | Required | Action |
|---|---|---|
| `trade.executed` | Yes | De-duplicate on `(id, ts_ns)`, buffer, apply to ledger, batch-write to DB |
| `system.eod` | No (secondary) | Force-flush, apply EOD marks from the book snapshot, write `session_events` row |
| `system.gateway_auth.{id}` | No (secondary) | Record a `gateway_sessions` connect row when a gateway's auth is accepted |
| `system.gateway_bye.{id}` | No (secondary) | Force-flush the whole trade buffer, update the `gateway_sessions` row with the disconnect |
| `session.state` | No (secondary) | Write a `PHASE` row to `session_events` recording the new and previous session state |

The secondary subscriptions add contextual information without affecting the core
P&L accuracy. If they are not received (for example, engine was killed hard
rather than gracefully shut down), position data is still complete.

!!! note "Gateway lifecycle is read from the PUB broadcasts"
    `system.gateway_connect` / `system.gateway_disconnect` are **gateway → engine**
    messages on the engine's PULL socket: they are never seen by a PUB
    subscriber. The engine broadcasts the corresponding lifecycle events on PUB
    as `system.gateway_auth.{id}` (on connect) and `system.gateway_bye.{id}`
    (on disconnect), and `pm-clearing` records sessions from those. The inbound
    topic names are still accepted for direct-injection tooling and tests.

#### `system.eod`: end-of-day finalisation

On receipt, `pm-clearing`:

1. **Force-flushes** any buffered trades immediately, bypassing the 100-trade
   and 5-second thresholds.
2. Applies EOD **mark-to-market**. The `system.eod` message carries a list of
   `book.snapshot()` dicts, so `pm-clearing` reads each book's `last_price`
   (a display price), or the top-of-book `bids[0]`/`asks[0]` mid when no trade
   occurred, and converts it to integer ticks with `to_ticks(...)` to update
   `mark_price` and `unrealized_pnl` in every open position.
3. Writes the re-marked positions to `gateway_symbol_positions` only.
   `gateway_daily_summary.end_unrealized_pnl` is **not** touched by the EOD
   pass: it keeps the value from the last trade flush.
4. Inserts an `EOD` sentinel row into `session_events` with the timestamp and
   the mark prices applied (in ticks). This lets `pm-clearing-cli eod` report
   exact session-close times.

#### `system.gateway_auth.{id}` / `system.gateway_bye.{id}`: gateway lifecycle

On an **accepted connect** (`system.gateway_auth.{id}` with `accepted=true`),
`pm-clearing` inserts a row into `gateway_sessions` recording `gateway_id` and
the ingestion timestamp; a refused auth opens no session. On **disconnect**
(`system.gateway_bye.{id}`), it updates that row with `disconnected_at_ns` and
the disconnect reason, and immediately force-flushes the entire trade buffer (not just that gateway's
trades) so no fill is lost before the engine processes its order
cancellations.

#### `session.state`: session phase transitions

On receipt, `pm-clearing` inserts a `PHASE` row into `session_events` recording
the new state and the previous state (e.g. `CONTINUOUS` → `CLOSING_AUCTION`),
stamped with the engine's time of the change (the broadcast's `ts_ns`, the same
clock as the trades), not the time `pm-clearing` received it. This is purely informational (it does not affect P&L, positions, or the EOD
mark) and gives `session_events` a running record of every phase transition
the engine went through during the session. See [`session_events`](#session_events)
below for the full event-type reference, including which types are (and are not)
surfaced by `pm-clearing-cli`.


## Data folder location

`pm-clearing` writes to `clearing.db` in the same data directory used by
all other EduMatcher processes:

| Running mode | Default location | Override |
|---|---|---|
| Source checkout | `<repo>/src/data/clearing.db` | `EDUMATCHER_DATA_DIR` |
| Installed (`pipx`) | `~/.local/share/edumatcher/clearing.db` | `EDUMATCHER_DATA_DIR` |

Pass `--datapath` to use a different directory or file:

```bash
# Use a custom directory
pm-clearing --datapath ~/trading/sessions/morning

# Use an explicit db file
pm-clearing --datapath ~/trading/clearing_2026.db
```


## SQLite database schema

`pm-clearing` creates and maintains six tables and two views in `clearing.db`.
All tables are created idempotently on startup so the same DB file can be
re-opened safely across process restarts.

### Table overview

| Table | Purpose |
|---|---|
| `trade_events` | Append-only fact table; one row per `trade.executed` event |
| `gateway_symbol_positions` | Running position state; one row per `(gateway_id, symbol)` |
| `gateway_daily_summary` | Daily rollup aggregates; one row per `(trade_date, gateway_id, symbol)` |
| `session_events` | Clearing-significant events (`EOD`, `PHASE` session-state transitions, plus `GAP` integrity alarms) |
| `gateway_sessions` | Gateway connect / disconnect history |
| `position_close_snapshot` | Every position as it stood at each session close; the input of the end-of-day settlement |

### `trade_events`

Append-only audit log. Populated by `pm-clearing` from `trade.executed` using
`INSERT OR IGNORE`, idempotent on the durable trade ID `id`.

The engine's trade `id` is durable across restarts, formatted as
`run_seq-counter` (for example, `000042-000000001`), and is the sole database
identity. A genuine duplicate delivery is therefore de-duplicated even if its
delivery timestamp differs. Databases created before durable IDs are rejected
and must be recreated; the system does not migrate historical short IDs.

| Column | Type | Description |
|---|---|---|
| `id` | TEXT (PK) | Durable engine trade id, formatted as `run_seq-counter` |
| `ts_ns` | INTEGER | Engine event timestamp in nanoseconds |
| `trade_date` | TEXT | Session-timezone date (`YYYY-MM-DD`) derived from `ts_ns` (default `Europe/Stockholm`; see `locale.session_timezone`) |
| `symbol` | TEXT | Instrument symbol |
| `quantity` | INTEGER | Matched trade size |
| `price` | INTEGER | Execution price in ticks |
| `tick_decimals` | INTEGER | Symbol precision (`10^-d`) |
| `buy_order_id` | TEXT | Buy-side order reference |
| `sell_order_id` | TEXT | Sell-side order reference |
| `buy_gateway_id` | TEXT | Gateway credited with the buy fill |
| `sell_gateway_id` | TEXT | Gateway credited with the sell fill |
| `aggressor_side` | TEXT | `BUY`, `SELL`, `AUCTION` (uncross prints, where both sides rested), or NULL for legacy payloads |
| `ingest_ts_ns` | INTEGER | Ingestion timestamp (local wall clock) |

Retention: rows older than `--retention-days` (default 90, compared against
the UTC date; a row exactly N days old stays) are deleted on startup, at
every close of the market (`session.state` `CLOSED`), on each `system.eod`,
and on demand via `pm-clearing-cli prune` (`--days N`, `--dry-run`). The same
rule, at the same moments, prunes `position_close_snapshot`, except the
newest close, which the next settlement starts from. `--retention-days 0`
disables all three automatic prunes; `pm-clearing-cli prune` refuses
`--days 0`.

### `gateway_symbol_positions`

Live running state for every `(gateway_id, symbol)` key seen so far.
Upserted on every flush (`INSERT … ON CONFLICT(gateway_id, symbol) DO UPDATE`).
On startup, `pm-clearing` warm-starts its in-memory ledger from this table (see
[Warm start on restart](#starting-the-clearing-process)), so a restart resumes
from the persisted positions rather than overwriting them from flat.

| Column | Type | Description |
|---|---|---|
| `gateway_id` | TEXT | Gateway identifier |
| `symbol` | TEXT | Instrument symbol |
| `net_qty` | INTEGER | Signed net quantity (+ long, − short) |
| `avg_cost` | REAL | VWAP average entry cost, in ticks (fractional because of VWAP division; `pm-clearing-cli` divides by `10^tick_decimals` for display) |
| `realized_pnl` | REAL | Cumulative realized P&L, in ticks |
| `unrealized_pnl` | REAL | Current open mark-to-market, in ticks |
| `mark_price` | INTEGER | Latest trade price in ticks; updated on `system.eod` |
| `tick_decimals` | INTEGER | Precision for this symbol |
| `buy_qty` | INTEGER | Cumulative buy-side filled quantity |
| `sell_qty` | INTEGER | Cumulative sell-side filled quantity |
| `buy_notional` | INTEGER | Cumulative buy-side notional in ticks |
| `sell_notional` | INTEGER | Cumulative sell-side notional in ticks |
| `last_trade_ts_ns` | INTEGER | Latest trade timestamp for this key |
| `updated_ts_ns` | INTEGER | Flush timestamp |

### `gateway_daily_summary`

Daily incremental aggregates. Updated in the same transaction as
`gateway_symbol_positions`.

| Column | Type | Description |
|---|---|---|
| `trade_date` | TEXT | Session-timezone date (`YYYY-MM-DD`); default `Europe/Stockholm` (see `locale.session_timezone`) |
| `gateway_id` | TEXT | Gateway identifier |
| `symbol` | TEXT | Instrument symbol |
| `traded_qty` | INTEGER | Daily total filled quantity for this key |
| `traded_notional` | INTEGER | Daily total notional in ticks |
| `buy_qty` | INTEGER | Daily buy-side filled quantity |
| `sell_qty` | INTEGER | Daily sell-side filled quantity |
| `buy_notional` | INTEGER | Daily buy-side notional in ticks |
| `sell_notional` | INTEGER | Daily sell-side notional in ticks |
| `net_amount` | INTEGER | `buy_notional − sell_notional` |
| `realized_pnl` | REAL | Daily realized P&L contribution, in ticks |
| `end_net_qty` | INTEGER | Net quantity at the last flush for this date; never including a later date's trades, even when one flush holds trades from both sides of midnight |
| `end_avg_cost` | REAL | Average cost at last flush, in ticks (the same rule) |
| `end_unrealized_pnl` | REAL | Unrealized P&L at the last trade flush, in ticks (not re-marked at EOD) |
| `tick_decimals` | INTEGER | Symbol precision |
| `last_trade_ts_ns` | INTEGER | Latest trade timestamp |
| `updated_ts_ns` | INTEGER | Flush timestamp |

### `session_events`

Append-only log of clearing-significant events. Three event types are written:

| `event_type` | Written when | `payload_json` |
|---|---|---|
| `EOD` | `system.eod` received on graceful engine shutdown | `{"eod_marks": {symbol: price_ticks, ...}, "symbols_count": N}` |
| `PHASE` | `session.state` received (session phase transition) | `{"state": ..., "prev_state": ...}` |
| `GAP` | The engine's trade-id suffix jumps forward within a run, i.e. the lossy PUB feed dropped one or more trades | `{"run_seq": R, "last_seq": L, "next_seq": N, "missing_trades": M}` |

| Column | Type | Description |
|---|---|---|
| `id` | INTEGER (autoincrement) | Surrogate key |
| `event_type` | TEXT | `EOD`, `PHASE`, or `GAP` |
| `ts_ns` | INTEGER | Ingestion timestamp; for `PHASE`, the engine's time of the change (`session.state` `ts_ns`) |
| `trade_date` | TEXT | Session-timezone date derived from `ts_ns` (default `Europe/Stockholm`; see `locale.session_timezone`) |
| `payload_json` | TEXT | Event-specific JSON (see table above) |

`EOD` rows are surfaced by `pm-clearing-cli eod` and `GAP` rows by
`pm-clearing-cli gaps`. `GAP` is a durable integrity alarm, recorded so a
dropped trade is visible after the fact rather than silently corrupting
positions. `PHASE` is not surfaced by any `pm-clearing-cli` verb; query it
directly from `session_events` by `event_type`. A trade id that is re-sent is silently ignored by the archive
(`INSERT OR IGNORE` on the trade-id primary key); no alarm row is written.

### `position_close_snapshot`

One row per position at each session close, **whether or not it traded that
day**. It exists because `gateway_daily_summary` only has rows for symbols a
gateway *traded*, so a position that was merely held while the price moved would
otherwise be invisible to the end-of-day settlement
([Closing the Day](../../operator-market/part-2-measure-and-close/100-closing-the-day.md)).
It is written when the session reaches `CLOSED` (after the buffered trades are
flushed) and on `system.eod` when the engine shuts down gracefully (with
sessions, only from `CLOSED`), replacing
that date's rows, **unless the date's snapshot is final**: the date's latest
session phase is `CLOSED`, the market was open earlier that day, and a snapshot
exists. A final snapshot is the real
close and may already be settled, so neither a shutdown nor the `CLOSED` an
engine restart announces after the close replaces it. Every position is
copied, flat ones included, so a date is a full position table: dates older
than `--retention-days` are pruned with `trade_events`, except the newest
close, which pm-eod settles the next day from. pm-eod keeps each settled
date's equity in `eod.db`, so a pruned snapshot does not change a
settlement.

| Column | Type | Description |
|---|---|---|
| `trade_date` | TEXT | Trading date of the close (session timezone) |
| `gateway_id`, `symbol` | TEXT | The position (primary key with `trade_date`) |
| `net_qty` | INTEGER | Signed quantity at the close (negative = short; 0 = flat) |
| `realized_pnl` | REAL | **Cumulative** realized P&L, in ticks |
| `unrealized_pnl` | REAL | Unrealized P&L at `mark_price`, in ticks |
| `mark_price` | INTEGER | The closing mark, in ticks (the last trade price) |
| `tick_decimals` | INTEGER | Decimal places of the symbol (ticks → currency) |

Query with `pm-clearing-cli snapshots`.

### `gateway_sessions`

One row per accepted gateway connection. Updated with disconnect time when the
engine's `system.gateway_bye.{id}` broadcast is received.

| Column | Type | Description |
|---|---|---|
| `gateway_id` | TEXT | Gateway identifier |
| `connected_at_ns` | INTEGER | Ingestion timestamp of connect event |
| `disconnected_at_ns` | INTEGER | Ingestion timestamp of disconnect; NULL if session still open |
| `disconnect_reason` | TEXT | Reason string from disconnect message; NULL if not provided |

Query with `pm-clearing-cli sessions`.


## Position tracking

For each `(gateway_id, symbol)` pair, `pm-clearing` tracks:

| Field | Description |
|---|---|
| `net_qty` | Net quantity held. Positive = long, negative = short, zero = flat. |
| `avg_cost` | Volume-weighted average entry price (VWAP). |
| `realized_pnl` | Accumulated P&L from trades that reduced the position. |
| `unrealized_pnl` | Paper P&L on the remaining open position. |
| `mark_price` | Latest observed trade price, used to value the open position. |

!!! note "A position is the exchange's record, not the sum of your fills"
    In 1.0.0 every change to a position comes from a fill. From EduMatcher
    1.1.0 a corporate action can change one without a fill: a 2:1 split
    doubles `net_qty` and halves `avg_cost`. A client that keeps its own
    position from its fills should check it against the exchange's
    (`POS|GW=` in ALF, `GET /api/v1/positions` in REST) and take the
    exchange's when the two differ.

### Position state machine

```mermaid
stateDiagram-v2
    [*] --> Flat : no fills yet
    Flat --> Long : BUY fill (+qty)
    Flat --> Short : SELL fill (-qty)
    Long --> Long : BUY fill (adds to position)
    Long --> Flat : SELL fill, close_qty == net_qty
    Long --> Short : SELL fill, close_qty > net_qty (cross-zero)
    Short --> Short : SELL fill (adds to short)
    Short --> Flat : BUY fill, close_qty == ABS(net_qty)
    Short --> Long : BUY fill, close_qty > ABS(net_qty) (cross-zero)
```

Realized P&L is calculated on every state transition that reduces an open position.


## VWAP average cost

When you build a position through multiple trades at different prices, the
**volume-weighted average price (VWAP)** gives your blended entry cost:

$$
\text{avg\_cost}_\text{new} = \frac{\text{avg\_cost}_\text{old} \times \lvert \text{net\_qty}_\text{old} \rvert + \text{fill\_price} \times \text{fill\_qty}}{\lvert \text{net\_qty}_\text{new} \rvert}
$$

This is recalculated on every fill that increases an existing position.


## Realized P&L

**Realized P&L** is profit or loss that is locked in: it comes from trades
that **reduce** your position.

**Closing a long position (via SELL):**
$$
\text{realized} += (\text{fill\_price} - \text{avg\_cost}) \times \text{closed\_qty}
$$

**Closing a short position (via BUY):**
$$
\text{realized} += (\text{avg\_cost} - \text{fill\_price}) \times \text{closed\_qty}
$$

When a fill crosses zero (e.g. closes a 100-share long and opens a 30-share
short in one trade), P&L is realized on the full close and `avg_cost` is
reset to the fill price for the new-side position.


## Unrealized P&L

**Unrealized P&L** is the theoretical value of the remaining open position
at the current mark price:

$$
\text{unrealized} = \text{net\_qty} \times (\text{mark\_price} - \text{avg\_cost})
$$

For a short position `net_qty` is negative, so a falling mark price produces
positive unrealized P&L.


## Worked example

| Step | Event | Calculation | net_qty | avg_cost | realized_pnl |
|---|---|---|---|---|---|
| 1 | BUY 10 @ 100 | Open long | +10 | 100.00 | 0 |
| 2 | BUY 10 @ 110 | Add to long. avg = (1000+1100)/20 | +20 | 105.00 | 0 |
| 3 | SELL 20 @ 115 | Full close. realized = (115−105)×20 | 0 | 0 | 200 |
| 4 | SELL 15 @ 108 | Open short from flat | −15 | 108.00 | 200 |
| 5 | BUY 20 @ 105 | Close 15 short, open 5 long. realized += (108−105)×15 | +5 | 105.00 | 245 |


## Position arithmetic in depth

This section walks through every position transition step by step, starting
from scratch. It is written for readers who find the formulas above abstract
or who are puzzled by how cross-zero trades work internally.

### What a position actually is

A position is EduMatcher's record of three things for every `(gateway_id, symbol)` pair:

1. **How many units are currently held** (`net_qty`): positive means long (you own them), negative means short (you owe them), zero means flat (no exposure).
2. **At what blended price they were acquired** (`avg_cost`): the VWAP of all fills that built the current open position.
3. **How much profit has already been locked in** (`realized_pnl`): gains and losses from fills that *reduced* the position.

Every `trade.executed` message produces exactly two fill applications: one crediting the buyer's gateway and one crediting the seller's. Each application runs through the same position-update logic described below.

### The four fill outcomes

There are four things that can happen when a fill is applied to a position:

| Outcome | When it happens | Effect on avg_cost | Realized P&L? |
|---|---|---|---|
| **Open** | position is flat | set to fill price | No |
| **Add** | fill is same direction as existing position | recalculated (VWAP) | No |
| **Reduce / Close** | fill opposes existing position, does not exceed it | unchanged | Yes, on closed qty |
| **Cross-zero** | fill opposes existing position and exceeds it | reset to fill price (for new side) | Yes, on closed qty only |


### Opening a position (flat → long or flat → short)

When `net_qty = 0`, the position is flat and any fill simply opens it.

**Example: BUY 10 @ 100:**

```
Before:  net_qty = 0,  avg_cost = 0.00,  realized_pnl = 0

Step 1:  net_qty  = 0 + 10 = 10
Step 2:  avg_cost = 100.00      (fill price becomes the entry cost)

After:   net_qty = +10,  avg_cost = 100.00,  realized_pnl = 0
```

Nothing is realized here. You now own 10 units at an average cost of 100.


### Adding to an existing position (VWAP update)

When a fill is in the **same direction** as the current position (buying while already long, or selling while already short) the position grows and `avg_cost` is recalculated as a volume-weighted average.

**Example: BUY 10 @ 110 (already long 10 @ 100):**

```
Before:  net_qty = +10,  avg_cost = 100.00

existing_notional = 100.00 × 10 = 1,000
incoming_notional = 110.00 × 10 = 1,100

net_qty  = 10 + 10 = 20
avg_cost = (1,000 + 1,100) / 20 = 105.00

After:   net_qty = +20,  avg_cost = 105.00,  realized_pnl = 0
```

The VWAP of 105 reflects the blended cost of all 20 shares: 10 bought at 100
and 10 bought at 110.


### Reducing a position (partial or full close)

When a fill **opposes** the current position but does not exceed it in
size, the position shrinks. P&L is realized on the closed portion only.
`avg_cost` is **not** changed: it reflects your entry basis and stays fixed
until you either go flat or cross zero.

**Example: SELL 5 @ 115 (long 20 @ 105):**

```
Before:  net_qty = +20,  avg_cost = 105.00,  realized_pnl = 0

close_qty = min(5, 20) = 5

realized_delta = (fill_price − avg_cost) × close_qty
               = (115 − 105) × 5 = 50

net_qty = 20 − 5 = 15          (still long)
avg_cost unchanged at 105.00   (entry basis of remaining shares)

After:   net_qty = +15,  avg_cost = 105.00,  realized_pnl = 50
```

The $50 is now permanent regardless of what price does next.

**Full close: SELL 15 @ 115 (long 15 @ 105):**

```
close_qty = min(15, 15) = 15

realized_delta = (115 − 105) × 15 = 150

net_qty  = 15 − 15 = 0
avg_cost = 0.00    (reset to zero when flat)

After:   net_qty = 0,  avg_cost = 0.00,  realized_pnl = 200
```

Position is flat. `avg_cost` resets to zero because there is nothing left to
track an entry basis against.


### Cross-zero: the confusing case

**Cross-zero** happens when a single fill is large enough to close the entire
existing position *and* still have excess quantity left over, which opens a
new position on the **opposite** side: all in one step.

Think of it as two things happening at once:

1. The fill closes the existing position (realizing P&L on the full open quantity).
2. The leftover quantity opens a brand-new position on the other side at the fill price.

#### Long-side example: SELL 25 @ 115 when long 15 @ 105

```
Before:  net_qty = +15,  avg_cost = 105.00,  realized_pnl = 0
```

**Step 1: how much closes the long?**

```
open_qty  = abs(+15) = 15
close_qty = min(25, 15) = 15    ← only 15 units can close a 15-unit long
excess    = 25 − 15 = 10        ← these 10 open a new short
```

**Step 2: realize P&L on the closed portion:**

```
realized_delta = (fill_price − avg_cost) × close_qty
               = (115 − 105) × 15 = 150
```

**Step 3: update net_qty:**

```
net_qty = +15 + (−25) = −10    ← positive → zero → negative: crossed zero
```

**Step 4: the position flipped sides, so reset avg_cost to the fill price:**

```
avg_cost = 115.00    ← entry cost of the new 10-unit short
```

**Final state:**

```
net_qty       = −10
avg_cost      = 115.00
realized_pnl  = 150
unrealized_pnl = −10 × (115 − 115) = 0   (mark = fill price, no gain yet)
```

The 10-unit short contributes *zero* realized P&L at this moment. Its P&L
will only become realized when a future buy reduces or closes it.

!!! note "Realized P&L is only for the closing portion"
    In a cross-zero fill, `close_qty = min(fill_qty, open_qty)` caps
    the realized calculation at the original position size. The excess
    quantity that opens the new side starts with zero realized P&L.
    This prevents double-counting: the new position's entry cost is the
    fill price, so any future P&L from it starts from that baseline.


#### Short-side example: BUY 30 @ 105 when short 20 @ 108

The mirror image applies when crossing zero from a short position.

```
Before:  net_qty = −20,  avg_cost = 108.00,  realized_pnl = 0
```

**Step 1: how much closes the short?**

```
open_qty  = abs(−20) = 20
close_qty = min(30, 20) = 20
excess    = 30 − 20 = 10
```

**Step 2: realize P&L on the short close:**

```
realized_delta = (avg_cost − fill_price) × close_qty
               = (108 − 105) × 20 = 60
```

For a short, falling price is profit, so the formula subtracts in the
opposite order: `avg_cost − fill_price`.

**Step 3: update net_qty:**

```
net_qty = −20 + 30 = +10    ← negative → zero → positive: crossed zero
```

**Step 4: reset avg_cost for new long:**

```
avg_cost = 105.00
```

**Final state:**

```
net_qty       = +10
avg_cost      = 105.00
realized_pnl  = 60
```


### How the code tells the three outcomes apart

When a fill opposes an existing position, the code applies `net_qty += signed_qty`
first, then reads the resulting sign to decide what happened:

| Scenario (long 15, SELL N) | `net_qty` after | Sign check result | Outcome |
|---|---|---|---|
| SELL 5 (partial close) | +10 | still positive, fill was SELL → no match | avg_cost unchanged, partial close |
| SELL 15 (full close) | 0 | zero → first `if net_qty == 0` branch fires | avg_cost reset to 0 |
| SELL 25 (cross-zero) | −10 | negative and fill was SELL → **match** | avg_cost reset to fill price |

The sign check reads: *"after the update, does `net_qty` agree with the fill direction?"* The only way that can be true when entering the reduce/close branch is if the fill exceeded the open quantity: i.e., it crossed zero.

Checking **after** the update is intentional and precise. Before the update, the position is on the opposing side by definition (that is the condition that got us into this branch). After the update, a sign that agrees with the fill direction is the unambiguous fingerprint of a cross-zero event.


### Unrealized P&L after every fill

After every fill, regardless of outcome, unrealized P&L is recalculated:

$$
\text{unrealized} = \text{net\_qty} \times (\text{mark\_price} - \text{avg\_cost})
$$

`mark_price` is set to the latest fill price after each trade. For a flat position (`net_qty = 0`) unrealized P&L is always zero.

For a **short** position `net_qty` is negative, so the formula naturally
produces positive unrealized P&L when the price falls below `avg_cost`:

```
net_qty = −10,  avg_cost = 115,  mark_price = 110
unrealized = −10 × (110 − 115) = −10 × (−5) = +50
```


### All five outcomes side by side

The table below shows a single gateway trading `AAPL` through all five
position transitions in sequence:

| # | Fill | open_qty before | close_qty | Outcome | net_qty | avg_cost | realized_pnl |
|---|---|---|---|---|---|---|---|
| 1 | BUY 10 @ 100 | 0 | — | Open long | +10 | 100.00 | 0 |
| 2 | BUY 10 @ 110 | — | — | Add (VWAP) | +20 | 105.00 | 0 |
| 3 | SELL 5 @ 115 | 20 | 5 | Partial close | +15 | 105.00 | 50 |
| 4 | SELL 15 @ 115 | 15 | 15 | Full close | 0 | 0.00 | 200 |
| 5 | SELL 15 @ 108 | 0 | — | Open short (from flat) | −15 | 108.00 | 200 |
| 6 | BUY 20 @ 105 | 15 | 15 | Cross-zero: close 15 short + open 5 long | +5 | 105.00 | 245 |

Row 6 is cross-zero: the BUY 20 closes 15 units of the short (realizing `(108−105)×15 = 45`) and opens a new 5-unit long at 105, accounting for the cumulative jump from 200 to 245.


## Your clearing record over REST

`pm-clearing-cli` reads the database directly, which only an operator on the
exchange host can do. As a participant you read the same ledger through the
API gateway, with your own API key: every `/clearing` route that returns
gateway rows answers with **your gateway's rows only**. Leave out `gateway`
and you are scoped to yourself; name another gateway (or the `EXCHANGE`
account) and the answer is `403 SCOPE_DENIED`: you are never silently given
your own rows instead. A read-only key reads no clearing data.

| Route | What you get |
|---|---|
| `GET /api/v1/clearing/participants/{gateway_id}` | Your totals and positions (`gateway_id` must be yours) |
| `GET /api/v1/clearing/positions` | Your current positions at their marks |
| `GET /api/v1/clearing/position-replay` | How one of your positions was built through a day (`symbol` required, `date` optional): each fill, what it did (`open`, `add`, `reduce`, `close`, `flip`) and the average cost and realized P&L after it, by clearing's own rules |
| `GET /api/v1/clearing/exposure` | Net and gross notional and P&L per position |
| `GET /api/v1/clearing/trades` | Your retained executions, newest first, with `match_type` and the audit `msg_id`; the counterparty's gateway and order id are `null` |
| `GET /api/v1/clearing/daily` | Per day and symbol: traded quantities and values, realized P&L, end-of-day position |
| `GET /api/v1/clearing/netting` | One day's trades netted: what you bought and sold, and the one net amount you are left with (bought − sold; positive is what you pay). Not your settlement, which moves your change in P&L |
| `GET /api/v1/clearing/close-snapshots` | Your position and cumulative P&L at every close (the close-to-close series your settlement is computed from) |
| `GET /api/v1/clearing/gateway-sessions` | When clearing saw you connect and disconnect |
| `GET /api/v1/clearing/settlements` | Your daily [end-of-day settlement](020-your-end-of-day-statement.md) amounts and the run status |
| `GET /api/v1/clearing/balances` | Your opening balance, settlements to date, and the derived balance |

```bash
curl -s -H "Authorization: Bearer $KEY" \
  "http://localhost:8080/api/v1/clearing/trades?date=2026-11-03&limit=50"
```

Read the numbers with these rules:

- **Two money units.** Clearing values come as `<name>_ticks` (stored, in
  ticks of the row's `tick_decimals`) and `<name>` (display currency).
  Add display values across symbols, never ticks: a tick of a 4-decimal
  symbol is a hundredth of a tick of a 2-decimal one. Settlement values are
  integer minor units (`amount_minor`: `1234` is `12.34`) with a decimal
  string beside them.
- **Lag.** `pm-clearing` writes fills in batches, so a fill can take up to
  5 seconds (one flush) to appear.
- **Retention.** Raw trades and close snapshots are kept for 90 days by
  default (`retained_from` on `/trades`; the newest close always stays);
  daily rows stay.
- **Settlement is not margin.** A settlement moves the day's close-to-close
  P&L; the balance is your opening balance plus those amounts. Neither is
  cash, equity or collateral, and neither exists until `pm-eod` has run.

The field-by-field contract is the
[Clearing](../../protocols-and-clients/part-2-specifications/060-rest-and-websocket.md#clearing)
chapter of the REST reference.


## Using pm-clearing-cli

`pm-clearing-cli` provides verb-based access to all clearing data without writing SQL.
It always reads from the same `clearing.db` used by `pm-clearing`.
For a process-level command matrix and operational notes, see
[Processes — pm-clearing-cli](../../reference-manual/part-1-command-line/010-processes-environment-and-ports.md#pm-clearing-cli-clearing-query-cli).

```bash
pm-clearing-cli [GLOBAL_OPTIONS] <verb> [verb-options]

Global options:
  --datapath PATH      Data directory or explicit .db file path
  --db-name NAME       SQLite filename if datapath is a directory
  --format FMT         table | json | csv  (default: table)
  --no-header          Suppress the header row (table and csv)
  --raw-output         Disable normalization and show raw tick-unit values
  --version
  --help
```

`--format`, `--no-header` and `--raw-output` are global options and must come
**before** the verb (`pm-clearing-cli --format json gateways`); the verbs
themselves do not accept them.



### Command verb reference

| Verb | Primary source table | What it returns | Key options |
|---|---|---|---|
| `gateways` | `gateway_pnl_totals` view | One row per gateway with total realized, unrealized, and total P&L | `--gateway`, `--limit` |
| `positions` | `gateway_symbol_positions` | Live position state for every `(gateway, symbol)` key | `--gateway`, `--symbol`, `--limit` |
| `pnl` | `gateway_symbol_positions` | Realized / unrealized / total P&L, one row per `(gateway, symbol)` | `--gateway`, `--symbol`, `--limit` |
| `daily` | `gateway_daily_summary` | Daily rollup totals and end-of-day snapshots | `--gateway`, `--symbol`, `--date`, `--from`, `--to`, `--limit` |
| `trades` | `trade_events` | Raw trade-level audit log | `--gateway`, `--symbol`, `--date`, `--from`, `--to`, `--limit` |
| `exposure` | `gateway_symbol_positions` | Net and gross notional exposure, sorted by size | `--gateway`, `--symbol`, `--sort`, `--limit` |
| `symbols` | `gateway_daily_summary` + `gateway_symbol_positions` | Symbol-level cleared volume, notional, P&L, and open position | `--date`, `--from`, `--to`, `--sort`, `--limit` |
| `dates` | `trade_events` / `daily_exchange_totals` | Available trading dates; add `--with-totals` for per-date volume and net amount | `--gateway`, `--symbol`, `--from`, `--to`, `--with-totals`, `--limit` |
| `health` | `pm-clearing` process + health socket; with `--extended`, the whole DB | Liveness of `pm-clearing`; with `--extended`, DB integrity and read/write access; with `--extended -v`, row counts, last trade/flush time and journal mode | `--extended`, `-v`, `-q` |
| `reconcile` | `trade_events` vs `gateway_daily_summary` | Discrepancies between raw facts and aggregates (both sides), including keys present only in the summaries | `--gateway`, `--symbol`, `--from`, `--to`, `--retention-days` |
| `sessions` | `gateway_sessions` | Gateway connect and disconnect history written from the engine's `system.gateway_auth` / `system.gateway_bye` broadcasts | `--gateway`, `--from`, `--to`, `--connected-only`, `--limit` |
| `snapshots` | `position_close_snapshot` | Every position saved at each session close (quantity, cumulative realized and unrealized P&L, closing price) | `--gateway`, `--symbol`, `--date`, `--from`, `--to`, `--limit` |
| `eod` | `session_events` | End-of-day sentinel rows written on `system.eod`, including mark prices applied | `--from`, `--to`, `--limit` |
| `gaps` | `session_events` | Trade-feed gaps: trades the engine executed that never reached `pm-clearing`, so were never booked | `--from`, `--to`, `--limit` |
| `prune` | `trade_events`, `position_close_snapshot` | Deletes rows older than N days (default 90; the newest close snapshot is kept); write-access verb (does not VACUUM) | `--days`, `--dry-run` |
| `rebuild` | pm-audit's trail → a new database | Replays every `trade.executed` from the audit trail into a **new** `clearing.db` and lists the positions that differ from the live one (exit 0 none, 3 some, 1 refused); the live file is only read. See [Repairing `clearing.db`](../../operator-gateways-and-recovery/part-2-observe-and-recover/010-persistence.md#repairing-clearingdb-after-a-feed-gap) | `--from-audit DATA_DIR`, `--output PATH` |


### gateways: live gateway P&L totals

Returns the cumulative P&L and net position for every gateway that has traded. A clearing house uses this as the **top-level risk snapshot**: it answers "who is exposed and by how much" in a single query, without needing to filter by symbol or date.

| Option | Type | Default | Description |
|---|---|---|---|
| `--gateway GW_ID` | string | all gateways | Return only this gateway |
| `--limit N` | integer | 1000 | Maximum rows returned |

```bash
# All gateways
pm-clearing-cli gateways

# One gateway
pm-clearing-cli gateways --gateway TRADER01

# Machine-readable output
pm-clearing-cli --format json gateways
```

Output fields: `gateway_id`, `realized_pnl_total`, `unrealized_pnl_total`,
`total_pnl`, `net_qty_total`

!!! note "Totals are in display currency"
    The P&L totals in the `gateway_pnl_totals` view are normalized to display
    currency *per symbol* before being summed, because one tick is worth a
    different amount at different `tick_decimals` (100 ticks is 1.00 at 2
    decimals but 0.01 at 4). This lets a gateway's totals combine symbols with
    different precisions correctly. The same applies to the per-date totals in
    `dates --with-totals`. Quantity columns (`net_qty_total`, `traded_qty_total`)
    are raw share counts and are not scaled.


### positions: current positions by gateway and symbol

Returns the full live position state for every `(gateway, symbol)` key. A clearing house uses this to **drill into the detail behind a gateway's aggregate P&L**: it shows exact quantities, average cost, mark price, and the breakdown between buy-side and sell-side notional, which is the starting point for any margin or exposure calculation.

| Option | Type | Default | Description |
|---|---|---|---|
| `--gateway GW_ID` | string | all | Filter to one gateway |
| `--symbol SYMBOL` | string | all | Filter to one symbol |
| `--limit N` | integer | 10 000 | Maximum rows returned |

```bash
# All positions
pm-clearing-cli positions

# One gateway, all symbols
pm-clearing-cli positions --gateway MM01

# One symbol across all gateways
pm-clearing-cli positions --symbol AAPL

# CSV export
pm-clearing-cli --format csv positions > positions.csv
```

Output fields include `net_qty`, `avg_cost`, `mark_price`, `tick_decimals`,
`realized_pnl`, `unrealized_pnl`, buy/sell quantities and notionals.

Price-derived fields in CLI output (including `avg_cost`, which renders in the
same display units as `mark_price`) are normalized using each row's
`tick_decimals` (table, JSON, and CSV formats). Use `--raw-output` to see the
underlying tick-unit values instead.


### pnl: realized/unrealized/total P&L

Returns a focused P&L view without the quantity and notional detail of `positions`. A clearing house uses this as a **daily P&L report**: compliance and risk officers can see at a glance which gateways or symbols are profitable, which are running losses, and whether unrealized exposure is within acceptable bounds.

| Option | Type | Default | Description |
|---|---|---|---|
| `--gateway GW_ID` | string | all | Filter to one gateway |
| `--symbol SYMBOL` | string | all | Filter to one symbol |
| `--limit N` | integer | 10 000 | Maximum rows returned |

```bash
# Exchange-wide P&L
pm-clearing-cli pnl

# One gateway
pm-clearing-cli pnl --gateway TRADER01

# One symbol across all gateways
pm-clearing-cli pnl --symbol MSFT
```


### daily: daily rollup summaries

Returns per-day aggregates for every `(gateway, symbol)` key, including end-of-day position snapshots. A clearing house uses this for **day-end reconciliation and settlement records**: it provides the official closing quantities, average costs, and P&L figures that feed downstream reporting, fee calculation, and regulatory filings.

| Option | Type | Default | Description |
|---|---|---|---|
| `--gateway GW_ID` | string | all | Filter to one gateway |
| `--symbol SYMBOL` | string | all | Filter to one symbol |
| `--date YYYY-MM-DD` | date | — | Exact date match |
| `--from YYYY-MM-DD` | date | — | Inclusive start date |
| `--to YYYY-MM-DD` | date | — | Inclusive end date |
| `--limit N` | integer | 1 000 | Maximum rows returned |

```bash
# Today's summary for all gateways
pm-clearing-cli daily --date 2026-07-05

# A date range
pm-clearing-cli daily --from 2026-07-01 --to 2026-07-05

# One gateway's week
pm-clearing-cli daily --gateway MM01 --from 2026-07-01 --to 2026-07-05

# JSON export for a spreadsheet
pm-clearing-cli --format json daily --date 2026-07-05 > daily_2026-07-05.json
```


### trades: raw trade events

Returns the append-only trade fact log exactly as captured from the engine. A clearing house uses this as the **primary audit and investigation tool**: it provides an immutable, timestamped record of every matched fill, which is the source of truth for dispute resolution, trade reconstruction, and regulatory trade reporting.

| Option | Type | Default | Description |
|---|---|---|---|
| `--gateway GW_ID` | string | all | Match either the buy-side or sell-side gateway |
| `--symbol SYMBOL` | string | all | Filter to one symbol |
| `--date YYYY-MM-DD` | date | — | Exact date match |
| `--from YYYY-MM-DD` | date | — | Inclusive start date |
| `--to YYYY-MM-DD` | date | — | Inclusive end date |
| `--limit N` | integer | 200 | Maximum rows returned |

```bash
# All trades today
pm-clearing-cli trades --date 2026-07-05

# One symbol, paginated
pm-clearing-cli trades --symbol AAPL --limit 50

# Everything a gateway touched today
pm-clearing-cli trades --gateway TRADER07 --date 2026-07-05

# Date range
pm-clearing-cli trades --from 2026-07-01 --to 2026-07-05 --symbol MSFT
```

The `trades` verb includes `tick_decimals`; `price` is rendered in display
units using that precision for all output formats.


### exposure: net and gross notional exposure

Returns net and gross notional exposure ranked by size. A clearing house uses this for **real-time risk concentration monitoring**: large gross notional positions signal potential margin pressure, while a high gross-to-net ratio indicates a participant is running offsetting positions that could unwind rapidly.

| Option | Type | Default | Description |
|---|---|---|---|
| `--gateway GW_ID` | string | all | Filter to one gateway |
| `--symbol SYMBOL` | string | all | Filter to one symbol |
| `--sort FIELD` | string | `gross_notional` | Order rows; see allowed values below |
| `--limit N` | integer | 1 000 | Maximum rows returned |

```bash
# Largest exposures first (default sort: gross_notional)
pm-clearing-cli exposure

# Sort by total P&L
pm-clearing-cli exposure --sort total_pnl

# One symbol
pm-clearing-cli exposure --symbol AAPL

# JSON for a risk dashboard
pm-clearing-cli --format json exposure > exposure.json
```

Allowed `--sort` values: `gross_notional`, `net_notional`, `realized_pnl`,
`unrealized_pnl`, `total_pnl`


### symbols: symbol-level clearing totals

Aggregates all gateways together to show exchange-wide traded volume, notional, and open interest per symbol. A clearing house uses this for **market-level overview and settlement totalling**: it answers which instruments drove the most activity and identifies symbols with large aggregate open positions that may carry overnight risk.

| Option | Type | Default | Description |
|---|---|---|---|
| `--date YYYY-MM-DD` | date | — | Restrict daily rollup to an exact date |
| `--from YYYY-MM-DD` | date | — | Inclusive start date for daily rollup |
| `--to YYYY-MM-DD` | date | — | Inclusive end date for daily rollup |
| `--sort FIELD` | string | `symbol` | Order rows; see allowed values below |
| `--limit N` | integer | 1 000 | Maximum rows returned |

```bash
# All symbols traded
pm-clearing-cli symbols

# Sort by traded notional (descending)
pm-clearing-cli symbols --sort traded_notional

# Filter to one date
pm-clearing-cli symbols --date 2026-07-05
```

Allowed `--sort` values: `symbol`, `traded_qty`, `traded_notional`,
`realized_pnl`, `open_net_qty`


### dates: available trading dates

Lists every date for which clearing data exists in the DB. A clearing house uses this as an **index for date-range reporting**: before running a `daily` or `trades` query over a period, use `dates` to confirm which days have data and, with `--with-totals`, to get a quick exchange-wide volume summary per day without querying the full trade log.

| Option | Type | Default | Description |
|---|---|---|---|
| `--gateway GW_ID` | string | all | Restrict dates to those where this gateway traded |
| `--symbol SYMBOL` | string | all | Restrict dates to those where this symbol traded |
| `--from YYYY-MM-DD` | date | — | Inclusive start date |
| `--to YYYY-MM-DD` | date | — | Inclusive end date |
| `--with-totals` | flag | off | Add `traded_qty_total`, `traded_notional_total`, `net_amount_total` columns per date (reads the exchange-wide totals view, so `--gateway`/`--symbol` are ignored) |
| `--limit N` | integer | 1 000 | Maximum rows returned |

```bash
# List all dates in the DB
pm-clearing-cli dates

# With per-date volume and net amount
pm-clearing-cli dates --with-totals

# Filter by symbol
pm-clearing-cli dates --symbol AAPL

# Narrow date window with totals
pm-clearing-cli dates --from 2026-07-01 --to 2026-07-05 --with-totals
```


### health: process liveness and database health

Checks that `pm-clearing` is alive and actually processing messages. A
clearing house uses this as a **liveness and monitoring check**: it detects a
stalled or dead clearing process before it causes a gap in positions and P&L.
By default two fast checks run:

- **Process**: a `pm-clearing` process is running (found with `pgrep`).
- **ZMQ ping**: `pm-clearing` answers a ping on its health socket (port
  `5563`) with its current UTC time. The reply comes from the clearing
  process's own receive loop, so it proves the loop is running, not just that
  the process exists.

The database check is opt-in with `--extended`, because it runs a full-file
`PRAGMA quick_check` that can take many seconds on a large `clearing.db`. It
checks that the database passes the integrity check, contains the
`trade_events`, `gateway_symbol_positions` and `gateway_daily_summary` tables
with the current trade-identity schema, and accepts a (rolled-back) write. The
file is never created if it is missing. The check is allowed up to 45 seconds
before it is reported as failed.

| Option | Type | Default | Description |
|---|---|---|---|
| `--extended` | flag | off | Also check `clearing.db` integrity, schema and read/write access (up to 45 s) |
| `-v`, `--verbose` | flag | off | List exactly which checks ran; with `--extended`, also print the database size, row counts, last trade and last flush time, and journal mode |
| `-q`, `--quiet` | flag | off | Print nothing; report only through the exit code |

```bash
pm-clearing-cli health
pm-clearing-cli health --extended
pm-clearing-cli health --extended --verbose
pm-clearing-cli --format json health
pm-clearing-cli health --quiet
```

```text
pm-clearing process: OK - pm-clearing is running
clearing database:   OK - skipped (pass --extended to check integrity and read/write access)
clearing ZMQ ping:   OK - replied at 2026-10-17T14:23:37.797827+00:00
health: OK
```

With `--extended --verbose` the report ends with the checks performed and the
database metadata: the row counts and freshness figures earlier versions of
`health` printed as a table row:

```text
Checks performed:
  pm-clearing process (pgrep):   yes
  ZMQ health ping:                yes
  Database integrity/read-write: yes

Database stats:
  path: data/clearing.db
  size: 18.4MB
  trade_events rows: 48211
  gateway_symbol_positions rows: 312
  gateway_daily_summary rows: 1904
  last trade: 2026-07-08T15:59:58.412000+00:00
  last flush: 2026-07-08T16:00:02.977000+00:00
  journal mode: wal
```

The exit code is `0` when healthy and `1` otherwise. With `--quiet` nothing is
printed and the exit code is the same. `--format json` prints the same report as a JSON object (`csv`
prints the same text as `table`); `--raw-output` does not apply.

Unlike the query verbs, `health` runs even when `clearing.db` does not exist; a
missing database is only reported as a failure under `--extended`.

The health socket binds to `127.0.0.1:5563` by default; set
`EDUMATCHER_CLEARING_BIND_HOST` / `EDUMATCHER_CLEARING_HEALTH_PORT` to change
where `pm-clearing` binds it, and `EDUMATCHER_ENGINE_HOST` /
`EDUMATCHER_CLEARING_HEALTH_PORT` to change where `pm-clearing-cli` connects.


### reconcile: verify aggregate consistency (buy and sell sides)

Cross-checks raw `trade_events` fact totals against the pre-computed aggregates in `gateway_daily_summary` for both the buy side and the sell side. A clearing house uses this as a **data integrity gate**: it should return zero rows on a healthy DB, and any discrepancy identifies exactly which date, gateway, symbol, and direction has diverged: pointing directly to the rows that need investigation.

The comparison is a **full outer** one: it is driven by the union of keys on
*both* sides, so a `(date, gateway, symbol)` key that exists only in the
summaries, the shape produced when every raw row for a key is lost, is
reported rather than being invisible. Because `prune` removes raw rows while
keeping summaries, pass `--retention-days` (matching the `pm-clearing`
retention window) to ignore dates older than the raw-retention window and avoid
false positives for legitimately pruned days.

| Option | Type | Default | Description |
|---|---|---|---|
| `--gateway GW_ID` | string | both sides | Restrict to one gateway on either buy or sell side |
| `--symbol SYMBOL` | string | all | Restrict to one symbol |
| `--from YYYY-MM-DD` | date | — | Inclusive start date |
| `--to YYYY-MM-DD` | date | — | Inclusive end date |
| `--retention-days N` | integer | off | Ignore dates older than N days (match `pm-clearing --retention-days`) so pruned-raw days are not flagged |

Output columns: `side` (`BUY` or `SELL`), `trade_date`, `gateway_id`, `symbol`,
`raw_qty`, `summary_qty`, `qty_diff`, `raw_notional`, `summary_notional`,
`notional_diff` (in currency; ticks with `--raw-output`), `tick_decimals`.

Raw trades are pruned after the retention window while the daily summaries
stay, so days older than the oldest retained trade cannot be compared. They
are left out and counted on a line of their own, for example
`3 day(s) before 2026-07-01 not reconciled (raw trades pruned).`

```bash
# Full reconciliation (both sides)
pm-clearing-cli reconcile

# Scope to one gateway or date range
pm-clearing-cli reconcile --gateway TRADER01
pm-clearing-cli reconcile --from 2026-07-01 --to 2026-07-05

# Ignore days older than N days as well (pruned days are skipped anyway)
pm-clearing-cli reconcile --retention-days 90

# JSON output: only the discrepancy list on stdout; the "OK" and
# "not reconciled" lines go to stderr
pm-clearing-cli --format json reconcile
```


### sessions: gateway connection and disconnection history

Returns the timeline of every gateway connection recorded by `pm-clearing` from the engine's `system.gateway_auth` (accepted connect) and `system.gateway_bye` (disconnect) broadcasts. A clearing house uses this for **participant access auditing**: it establishes exactly when each participant was active, how long they were connected, and whether a disconnect was clean or forced: context that is essential when investigating missing trades or unexpected position changes.

| Option | Type | Default | Description |
|---|---|---|---|
| `--gateway GW_ID` | string | all | Filter to one gateway |
| `--from YYYY-MM-DD` | date | — | Inclusive first trading day of the connect (matched on `connect_date`) |
| `--to YYYY-MM-DD` | date | — | Inclusive last trading day of the connect (matched on `connect_date`) |
| `--connected-only` | flag | off | Return only sessions where `disconnected_at_ns` is NULL |
| `--limit N` | integer | 500 | Maximum rows returned |

```bash
# All sessions today
pm-clearing-cli sessions --from 2026-07-05

# History for one gateway
pm-clearing-cli sessions --gateway TRADER07

# Only currently-open sessions (no recorded disconnect)
pm-clearing-cli sessions --connected-only

# Date range
pm-clearing-cli sessions --from 2026-07-01 --to 2026-07-05

# JSON export
pm-clearing-cli --format json sessions > sessions.json
```

Output fields: `gateway_id`, `connect_date`, `connected_at_ns`,
`disconnected_at_ns`, `disconnect_reason`

`connect_date` is the trading day of the connect in the venue's session
timezone (the one `pm-clearing` recorded), not its UTC date, so `--from` and
`--to` select the same rows as `GET /api/v1/clearing/gateway-sessions`.

!!! tip
    If a gateway has trades in `trade_events` but no row in `gateway_sessions`,
    `pm-clearing` was not running when the gateway's `system.gateway_auth`
    broadcast was published. Restart `pm-clearing` to start capturing session
    history going forward.


### eod: end-of-day sentinel events

Returns the end-of-day sentinel rows written to `session_events` when `pm-clearing` receives `system.eod` from a graceful engine shutdown. A clearing house uses this to **confirm official session close and validate end-of-day marks**: it answers exactly when the day closed, which mark prices were applied to all open positions at that moment, and provides the authoritative reference point for overnight P&L, margin calls, and daily settlement statements.

| Option | Type | Default | Description |
|---|---|---|---|
| `--from YYYY-MM-DD` | date | — | Inclusive start date |
| `--to YYYY-MM-DD` | date | — | Inclusive end date |
| `--limit N` | integer | 100 | Maximum rows returned |

```bash
# Latest EOD markers
pm-clearing-cli eod

# Date range
pm-clearing-cli eod --from 2026-07-01 --to 2026-07-05

# Most recent session close
pm-clearing-cli eod --limit 1
```

Output fields: `id`, `event_type` (always `EOD`), `ts_ns`, `trade_date`,
`payload_json` (JSON object with `eod_marks` dict and `symbols_count`).

To extract the EOD mark prices for AAPL from the JSON payload:

```bash
pm-clearing-cli --format json eod --limit 1 \
  | python3 -c "
import json, sys
row = json.load(sys.stdin)[0]
marks = json.loads(row['payload_json'])['eod_marks']
print('AAPL EOD mark:', marks.get('AAPL', 'n/a'))
"
```

!!! note
    `EOD` rows are only written when `pm-clearing` receives `system.eod` from a
    graceful engine shutdown. If the engine was killed hard (e.g. `kill -9`),
    no EOD row is written and the positions retain the last intraday mark.


### gaps: trades pm-clearing never received

Returns the `GAP` rows `pm-clearing` writes to `session_events` when the
engine's trade numbering jumps: trades between `last_seq` and `next_seq` were
executed but never reached `pm-clearing`, so they are not booked and the
positions and P&L of the participants in them are wrong. Nothing re-books them.
An empty result means no trade was lost.

| Option | Type | Default | Description |
|---|---|---|---|
| `--from YYYY-MM-DD` | date | — | Inclusive start date |
| `--to YYYY-MM-DD` | date | — | Inclusive end date |
| `--limit N` | integer | 500 | Maximum rows returned |

```bash
# Every recorded gap, newest first
pm-clearing-cli gaps

# One trading day
pm-clearing-cli gaps --from 2026-07-04 --to 2026-07-04
```

Output fields: `trade_date`, `ts_ns` (the trade after the gap), `run_seq` (the
engine run the trade ids belong to), `last_seq` and `next_seq` (the trade ids
either side of the gap), `missing_trades`. A trade id is the run and the
sequence, zero-padded (`000042-000000101` is run 42, trade 101), so the missing
trades can be looked up in `pm-stats-cli trades` or `pm-audit-cli trades`.


### snapshots: positions as they stood at each close

Returns the rows of `position_close_snapshot`: every position at the moment the
session closed, valued at the closing price. This is the data the end-of-day
settlement is calculated from (see
[Closing the Day](../../operator-market/part-2-measure-and-close/100-closing-the-day.md)),
so it is the place to look when someone asks "which closing positions did the
settlement use?". Values are normalised to display currency unless
`--raw-output` is given.

| Option | Type | Default | Description |
|---|---|---|---|
| `--gateway GW_ID` | string | — | One gateway |
| `--symbol SYMBOL` | string | — | One symbol |
| `--date YYYY-MM-DD` | date | — | One trading date |
| `--from` / `--to YYYY-MM-DD` | date | — | Inclusive range |
| `--limit N` | integer | 10000 | Maximum rows returned |

```bash
# All closing positions of the last day
pm-clearing-cli snapshots --date 2026-11-03

# One trader's closing positions over time
pm-clearing-cli snapshots --gateway GW_BOB --from 2026-11-01
```

Output fields: `trade_date`, `gateway_id`, `symbol`, `net_qty`, `mark_price`,
`tick_decimals`, `realized_pnl`, `unrealized_pnl` (cumulative since the start).

### prune: remove old raw trade events

Deletes `trade_events` rows older than the given number of days. It does not run `VACUUM`, so the file does not shrink until you run `sqlite3 clearing.db VACUUM` yourself. A clearing house uses this for **storage lifecycle management**: raw fill records accumulate indefinitely; periodic pruning keeps the DB file at a manageable size while preserving all aggregate tables (`gateway_daily_summary`, `gateway_symbol_positions`) that hold the long-running reporting value beyond the raw-event window.

!!! warning
    `prune` is the only write-access verb. It opens `clearing.db` in read/write mode
    and runs a `DELETE`. It does not need `pm-clearing` to be stopped first:
    SQLite WAL mode lets readers run alongside a writer, and the prune serializes
    with `pm-clearing`'s own flushes, but for safety prefer running it during a
    quiet period.

| Option | Type | Default | Description |
|---|---|---|---|
| `--days N` | integer | 90 | Delete rows older than N days; minimum 1 |
| `--dry-run` | flag | off | Report how many rows would be deleted without deleting any |

```bash
# Delete rows older than 90 days
pm-clearing-cli prune

# Custom retention window
pm-clearing-cli prune --days 180

# See what would be deleted without deleting
pm-clearing-cli prune --dry-run
```

!!! tip
    `pm-clearing` also prunes automatically on startup and on each `system.eod`, so manual pruning is
    rarely needed. Use `--dry-run` first if you are uncertain.


## Clearing cookbook: common questions and answers

### "What is our live P&L right now?"

```bash
pm-clearing-cli pnl
```

Or for a specific gateway:

```bash
pm-clearing-cli pnl --gateway TRADER01
```

### "Which gateway/symbol positions have the largest open exposure?"

```bash
pm-clearing-cli exposure --sort gross_notional --limit 10
```

`exposure` returns one row per (gateway, symbol); use `pm-clearing-cli gateways`
for per-gateway P&L totals.

### "Show me every trade TRADER07 did today"

```bash
pm-clearing-cli trades --gateway TRADER07 --date 2026-07-05
```

### "What was the total exchange volume and notional today?"

```bash
pm-clearing-cli dates --from 2026-07-05 --to 2026-07-05 --with-totals
```

(`daily --date` returns one row per gateway and symbol, not exchange totals.)

Or for a date range, including net amounts:

```bash
pm-clearing-cli dates --from 2026-07-01 --to 2026-07-05 --with-totals
```

### "Which symbols generated the biggest P&L swings?"

```bash
pm-clearing-cli symbols --date 2026-07-05 --sort realized_pnl
```

### "Did clearing stop updating? When was the last flush?"

```bash
pm-clearing-cli health
pm-clearing-cli health --extended --verbose
```

The first command tells you whether `pm-clearing` is running and its receive
loop still answers. The second also shows `last flush`: if it is more than a few
minutes stale during active trading, `pm-clearing` may be alive but no longer
receiving trades: check that the engine is up.

### "What was the official EOD mark for AAPL yesterday?"

```bash
pm-clearing-cli eod --from 2026-07-04 --to 2026-07-04
```

This returns the sentinel row written by `pm-clearing` on `system.eod`,
including the exact close timestamp and the `payload_json` field which
contains the EOD mark prices applied to each symbol.

### "When did TRADER07 connect and disconnect today?"

```bash
pm-clearing-cli sessions --gateway TRADER07 --from 2026-07-05
```

### "Which gateways were connected during today's session?"

```bash
pm-clearing-cli sessions --from 2026-07-05
```

### "Which gateways are currently connected (no recorded disconnect)?"

```bash
pm-clearing-cli sessions --connected-only
```

### "Why does TRADER07 have no trades today: was it ever connected?"

Run the session history first:

```bash
pm-clearing-cli sessions --gateway TRADER07 --from 2026-07-05
```

This tells you whether the gateway connected at all. If no rows are returned,
TRADER07 never authenticated. If a row is present with a rapid
`disconnected_at_ns`, the gateway was kicked mid-session. Then check trades:

```bash
pm-clearing-cli trades --gateway TRADER07 --date 2026-07-05
```

### "Export today's daily summary for the finance team"

```bash
pm-clearing-cli --format csv daily --date 2026-07-05 > clearing_2026-07-05.csv
```

### "Verify the database is internally consistent"

```bash
pm-clearing-cli reconcile
# OK — no discrepancies found.
# 2 day(s) before 2026-07-01 not reconciled (raw trades pruned).
# No rows found.
```

If the reconcile output shows rows, contact the EduMatcher operations team.
Days reported as "not reconciled" are not a problem: their individual trades
were pruned after the retention window, so there is nothing left to compare.

### "How do I isolate per-session data?"

Set `EDUMATCHER_DATA_DIR` before starting:

```bash
export EDUMATCHER_DATA_DIR="$HOME/sessions/morning"
pm-clearing &
pm-clearing-cli pnl  # reads morning/clearing.db
```


## Notes

- P&L figures are **gross of transaction costs**: no fees or commissions are
  deducted.
- Bilateral netting (netting across multiple gateways controlled by the same
  participant) is not supported; P&L is tracked per individual gateway ID.
- Settlement date tracking (T+1/T+2) is not implemented; all positions are
  marked intraday.
- `mark_price` is the most recent `trade.executed` price for that symbol during
  a trading session. On graceful engine shutdown, `pm-clearing` updates
  `mark_price` to the official EOD `last_price` from the `system.eod` book
  snapshot (converted to ticks).
- Duplicate trade deliveries (retransmission or replay) are de-duplicated on
  `(id, ts_ns)` before they reach the ledger, so a replayed trade never
  double-counts a position; the archive and positions always agree.
- `pm-clearing` raises durable integrity alarms in `session_events`: a `GAP`
  row when the engine trade-id sequence jumps forward (the PUB feed dropped
  trades: they cannot be recovered without a replay feed, but the loss is no
  longer silent). A re-sent trade id is ignored by the archive without an alarm.
- `session_events` and `gateway_sessions` are populated only if `pm-clearing`
  is running at the time the corresponding messages arrive. A hard engine kill
  produces no `EOD` row. Gateway sessions whose `system.gateway_auth` broadcast
  was published before `pm-clearing` was launched will not have a connect row.

## Quick-reference: P&L formulas

| Metric | Formula | When computed |
|---|---|---|
| **Avg cost** (adding to position) | $\frac{\text{old\_avg} \times \lvert\text{old\_qty}\rvert + \text{price} \times \text{qty}}{\lvert\text{new\_qty}\rvert}$ | Fill increases same-side position |
| **Realized P&L** (long closing) | $(\text{fill\_price} - \text{avg\_cost}) \times \text{close\_qty}$ | Sell reduces a long position |
| **Realized P&L** (short closing) | $(\text{avg\_cost} - \text{fill\_price}) \times \text{close\_qty}$ | Buy reduces a short position |
| **Unrealized P&L** | $\text{net\_qty} \times (\text{mark\_price} - \text{avg\_cost})$ | After every trade event |
| **Total P&L** | $\text{realized} + \text{unrealized}$ | Always |

## See also

**In this book:**

- [Order Types](../part-2-orders/020-order-types.md): which order types produce fills

**Operator's Guide:**

- [Statistics and Reporting](../../operator-market/part-2-measure-and-close/060-statistics-and-reporting.md): `pm-stats-cli` for market data queries
- [Audit Trail](../../operator-gateways-and-recovery/part-2-observe-and-recover/020-audit-trail.md): `pm-audit-cli` for querying the full event log

**Reference Manual:**

- [Processes](../../reference-manual/part-1-command-line/010-processes-environment-and-ports.md): how `pm-clearing` connects to the engine

**Protocols and Clients:**

- [Messages](../../protocols-and-clients/part-5-message-reference/010-message-reference.md): `trade.executed` fields consumed by `pm-clearing`
