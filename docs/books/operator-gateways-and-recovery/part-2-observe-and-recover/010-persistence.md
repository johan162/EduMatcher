# Persistence: Data Across Trading Sessions

!!! note "Learning objectives"
    After reading this page you will understand:

    - Every data file EduMatcher writes, which process creates it, when, why, and how to query it
    - Which data files survive an engine restart and what each one contains
    - How GTC orders preserve their price-time priority across sessions
    - The exact shutdown and startup sequence that keeps the order book consistent
    - How book statistics allow stop orders to trigger correctly on the first trade of a new day
    - Exactly what changes (and what does not) when the business day rolls over
    - How to safely inspect, edit, or delete persistence files between sessions

EduMatcher models a real exchange behaviour: **Good-Till-Cancelled (GTC)** orders
survive the end of a trading session and are automatically restored when the system
restarts for the next day. A resting **Day (DAY)** order also survives an engine
restart within its session: a process restart is not itself a day boundary.
A DAY order ends at its session's close; if the engine was down over that
close, it ends at the next day's opening instead. See
[Impact of a Business-Day Change](#impact-of-a-business-day-change) below. Several other data files are also maintained across sessions to
preserve market state and historical records.

!!! tip "Where is the data directory?"
    All persistence files live under the **data directory**, which varies by
    installation mode:

    | Mode               | Default path                |
    |--------------------|-----------------------------|
    | Developer (Poetry) | `<repo>/src/data/`          |
    | Installed (pipx)   | `~/.local/share/edumatcher` |
    | Custom             | `$EDUMATCHER_DATA_DIR`      |

    See [Reference Manual → Environment variables](../../reference-manual/part-1-command-line/010-processes-environment-and-ports.md#environment-variables) for override details.



## Data files at a glance

This is the single reference table for **every data file EduMatcher writes**:
what it is, which process creates it, when, why, and how to read it. All
paths are relative to the data directory shown above. Every row on this page
appears in exactly one of the two tables below; there is no persistence file
used by any process that is not listed here.

All data files are stored in the canonical data directory used by all processes

The full resolution order for the data directory is

| Priority | Condition | Resolved path |
|---|---|---|
| 1: Explicit | `EDUMATCHER_DATA_DIR` env var is set | Value of `$EDUMATCHER_DATA_DIR` |
| 2: Installed | Running from a `pipx`/`pip` install | `~/.local/share/edumatcher/` |
| 3: Developer | Running from a source checkout | `<repo>/src/data/` |


For a **clean product install** (`pipx install edumatcher`) the data
directory is `~/.local/share/edumatcher/`: no `src/` prefix is involved.
Run `pm-setup` once after installation to create this directory and copy a
sample config file
A project-root `data/` directory also exists in the repository (used for
sample CSVs) but is never written to by any runtime process.


**Engine state files**: written by `pm-engine` and reloaded at the next
startup so the market resumes where it left off.

| File | Written by | When | Purpose | Read / extract with |
|------|------------|------|---------|---------------------|
| `gtc_orders.json` | `pm-engine` | Periodic checkpoint and clean shutdown (Ctrl-C / SIGTERM) | Resting GTC and DAY orders (including MM quote legs), restored with their price-time priority at next startup: see [Impact of a Business-Day Change](#impact-of-a-business-day-change) for when a restored DAY order ends | JSON; loaded by the engine at startup |
| `gtc_combos.json` | `pm-engine` | Periodic checkpoint and clean shutdown | Working GTC and DAY combo parents and their child-leg links | JSON; loaded by the engine at startup |
| `book_stats.json` | `pm-engine` | Periodic checkpoint and clean shutdown | Last buy/sell price and previous-close per symbol; seeds the collar and circuit-breaker reference at the next open, and the `SYMBOLS` command's `prev_close` field. Also each circuit breaker's reference window (`cb_window`: the trades its reference averages): a restart within the session takes it back, so the breaker goes on with the reference the market had; a new day after a restart seeds the breaker from the last price (with sessions at the first `PRE_OPEN` after the restart, without sessions at a restart on a later date) | JSON; loaded by the engine at startup |
| `schedule_day.json` | `pm-engine` | Periodic checkpoint and clean shutdown, once `pm-scheduler` has opened a day | The schedule day of the last `PRE_OPEN` the scheduler drove, so the session the resting DAY orders belong to. A `PRE_OPEN` of a later day expires them when the engine missed their close | JSON; loaded by the engine at startup |
| `engine_run_seq.json` | `pm-engine` | Once, at the very start of every engine run: **not** checkpointed periodically | A durable, monotonically-increasing run counter, bumped and saved before anything else happens on startup (even before GTC restore). Prefixed into every trade ID (`{run_seq:06d}-{trade_seq:09d}`) so trade IDs never collide across restarts even though the in-memory per-run trade counter resets to zero each time | JSON; loaded and incremented by the engine at startup |

!!! note "Reading the *When* column for engine state files"
    **Periodic checkpoint** = the engine re-saves the current file every
    `_PERSIST_INTERVAL_SEC` while running, so an abrupt exit (a crash,
    `SIGKILL`, container eviction) loses at most one checkpoint interval of
    state rather than the whole session. The engine writes the checkpoint
    on a background thread, so a slow disk does not hold up order handling;
    the `engine.checkpoint_write_ms` metric shows how long the last write
    took (a few hundred milliseconds on a large book is normal: the writer
    pauses between slices so that it never holds up the engine). **Clean shutdown** = the engine
    caught `Ctrl-C`/`SIGINT` or `SIGTERM` (the latter is how container
    orchestrators request a graceful stop) and finished its shutdown sequence, which also
    performs one final save of these same files before exit. `engine_run_seq.json`
    is the one exception: it is written exactly once, at startup, and is
    never touched again for the life of that process: see
    [The `engine_run_seq.json` File](#the-engine_run_seqjson-file) below.

**Accumulating data stores**: written by the optional subscriber processes while
a session runs. They grow across sessions (never auto-truncated) and each has a
dedicated query tool.

| File | Written by | When | Purpose | Read / extract with |
|------|------------|------|---------|---------------------|
| `stats.db` (SQLite) | `pm-stats` | Per trade · a price snapshot every 15 min · at EOD · every `index.update` tick | OHLCV daily stats, intraday price snapshots, per-trade log, index level snapshots and daily OHLC | **`pm-stats-cli`** or SQL: see [Statistics & Reporting](../../operator-market/part-2-measure-and-close/060-statistics-and-reporting.md) · [schema](../../architecture-and-development/part-1-architecture/040-sqlite-schemas.md#statsdb) |
| `clearing.db` (SQLite) | `pm-clearing` | Every 100 trades or 5 seconds · on gateway connect/disconnect · at the close and at EOD | Positions, VWAP cost, realized/unrealized P&L, daily summaries, trade events, sessions | **`pm-clearing-cli`** or SQL: see [Positions and P&L](../../participant-guide/part-5-positions-and-results/010-positions-and-pnl.md) · [schema](../../architecture-and-development/part-1-architecture/040-sqlite-schemas.md#clearingdb) |
| `eod.db` (SQLite) | `pm-eod` | Once per trading date, after the close | The settlement ledger: each trader's amount per trading date and the log of `pm-eod` runs | **`pm-eod balances`** / **`status`** / **`show`**: see [Closing the Day](../../operator-market/part-2-measure-and-close/100-closing-the-day.md) · [schema](../../architecture-and-development/part-1-architecture/040-sqlite-schemas.md#eoddb) |
| `settlement/<date>/` | `pm-eod` | Once per trading date | Trader statements, `instructions.csv`, leaderboard and the exchange summary | Plain files: see [Closing the Day](../../operator-market/part-2-measure-and-close/100-closing-the-day.md#the-files-pm-eod-writes) |
| `backup/<date>/` | `pm-eod` | Once per trading date | Verified, zstd-compressed copies of `clearing.db`, `stats.db` and `eod.db` | `zstd -d`; see [Restoring a backup](../../operator-market/part-2-measure-and-close/100-closing-the-day.md#restoring-a-backup) |
| `audit.log`, `audit/` | `pm-audit` | Continuously (buffered flush); `audit.log` holds today and is closed as `audit/audit-DATE.N.log` at midnight or 10 MB, then compressed to `audit-DATE.N.log.zst`; each past day becomes one `audit/audit-DATE.log.zst` | Full chronological trail of every message on the bus | **`pm-audit-cli`**: see [Audit Trail](020-audit-trail.md) |
| `audit_index.db` (SQLite) | `pm-audit-cli` | On demand, when you run an indexed query | Fast lookup index built over the audit trail; rebuildable | **`pm-audit-cli`**: see [Audit Trail](020-audit-trail.md) · [schema](../../architecture-and-development/part-1-architecture/040-sqlite-schemas.md#audit_indexdb) |
| `indexes/<ID>_history.jsonl` | `pm-index` (triggered by [`pm-index-admin-cli`](../../operator-market/part-2-measure-and-close/080-index-administration.md) for `CORP_ACTION`/`ADD_CONSTITUENT`/`DELIST`, or the API gateway's rebalance endpoint for `REBALANCE`) | On structural events only (`INIT`, `CORP_ACTION`, `ADD_CONSTITUENT`, `DELIST`, `REBALANCE`) | Structural/corporate-action audit trail: **not** level or EOD history (that lives in `stats.db`, written by `pm-stats`) | **`pm-index-cli`** (read-only): see [Market Index](../../operator-market/part-2-measure-and-close/070-market-index.md) |
| `indexes/<ID>_state.json` | `pm-index` | On startup, every trade update, EOD finalization, and every corporate action/constituent change (EOD does **not** also append to `_history.jsonl`) | Divisor, constituent list, per-symbol last prices, day OHLC and last level, so the index resumes correctly after a restart | JSON; loaded by `pm-index` at startup: rejects a mismatched constituent list (use `--reset`); see [Market Index — State file](../../operator-market/part-2-measure-and-close/070-market-index.md#state-file) |
| `audit_replay.db` (SQLite) | `pm-audit-replay` | On demand, when an episode index is built or refreshed | Derived episodes, causal links, anomalies and actors reconstructed from the audit trail; rebuildable | **`pm-audit-replay`**: see [Audit Replay](030-audit-replay.md) · [schema](../../architecture-and-development/part-1-architecture/040-sqlite-schemas.md#audit_replaydb) |
| `log.db` (SQLite) | `pm-log-srv` | Continuously, one row per log event, connection and counter sample; old events pruned per `log_server.retention_days` (default 30) | Log events from every process, their connection sessions and server counters | **`pm-log-cli`** or SQL: see [Log Server](040-log-server.md) · [schema](../../architecture-and-development/part-1-architecture/040-sqlite-schemas.md#logdb) |
| `logs/<name>.log`, `*.log.zst` | every `pm-*` process; compressed by `pm-eod` | Only while a process cannot reach the log server | Fallback log files; `pm-eod` compresses idle ones and removes old archives | Plain text, `zstd -d`: see [Log Server](040-log-server.md) and [Closing the Day](../../operator-market/part-2-measure-and-close/100-closing-the-day.md#logs-compressing-and-tidying-the-fallback-logs) |
| `metrics.db` (SQLite) | `pm-monitor` | Continuously: raw samples and 1-minute rollups, daily totals, health events | History behind the operator dashboard | **`pm-monitor-cli`** or SQL: see [Health Monitoring](060-health-monitor.md#metricsdb) · [schema](../../architecture-and-development/part-1-architecture/040-sqlite-schemas.md#metricsdb) |
| `log-ui-acks.db` (SQLite) | the log-gui bridge | When an operator acknowledges an issue | Acknowledgements and acknowledgement history of the log console | The log console: see [Log Console](050-log-console.md) · [schema](../../architecture-and-development/part-1-architecture/040-sqlite-schemas.md#log-ui-acksdb) |
| `market_sim_state.json` | `pm-market-sim` | Periodically while running | Value-model state, so a restart continues where the simulation left off | JSON; loaded by `pm-market-sim` at startup: see [Market Model](../../operator-market/part-2-measure-and-close/090-market-model.md) |
| `market_sim_news.db` (SQLite) | `pm-market-sim` | Per published news event and value jump; never pruned | History of the simulated market's news and jumps | SQL: see [Market Model](../../operator-market/part-2-measure-and-close/090-market-model.md) · [schema](../../architecture-and-development/part-1-architecture/040-sqlite-schemas.md#market_sim_newsdb) |
| `companies.db` (SQLite) | `pm-compdb-cli` | When you run `pm-compdb-cli init` / `build` / `add` / `update` | Made-up company profiles of the simulated tickers | **`pm-compdb-cli`**, the REST API: see [REST and WebSocket](../../protocols-and-clients/part-2-specifications/060-rest-and-websocket.md) · [schema](../../architecture-and-development/part-1-architecture/040-sqlite-schemas.md#companiesdb) |
| `eod/<date>/` | `pm-engine` | At each close | Copies of `gtc_orders.json`, `gtc_combos.json` and `book_stats.json`: **not** `settlement/` | Plain JSON: see [At the Close](#at-the-close-every-trading-day) |
| `ai_swarm/<date>-<name>.jsonl` | the AI traders | At each session close | One summary file per trader and trading day | JSON Lines: see [Running It for Weeks](../../ai-traders/part-4-watch-and-teach/150-running-it-for-weeks.md) |
| `ref_data/` | `pm-setup`, `pm-config-gen`, you | When configuration is deployed or edited | `engine_config.yaml`/`.json`, the simulation file and `roster.yaml`: configuration, never cleared by `pm-opctl clear` | See [The Configuration Workflow](../../operator-setup/part-2-configure/010-the-configuration-workflow.md) and [The roster file](../../operator-market/part-2-measure-and-close/100-closing-the-day.md#the-roster-file) |
| `emo/` | `pm-opctl` | While it starts and stops processes | Per-process stdout/stderr (`<name>.log`) and the active profile name | Plain text |
| `.container-config` | the container entrypoint | At container start | Name of the example the data directory was set up for | Plain text: see [Container Deployment Walkthrough](../../operator-setup/part-1-install-and-deploy/030-container-deployment-walkthrough.md) |

!!! note "Reading the *When* column for accumulating stores"
    **Per trade** = on every `trade.executed` event. **EOD** (end of day) = when
    the engine broadcasts `system.eod` on a clean shutdown. **Clean shutdown** =
    the engine caught `Ctrl-C`/`SIGINT` or `SIGTERM` and finished its shutdown sequence: a hard
    kill (`SIGKILL`) skips these writes.

!!! note "Not persistence"
    `clearing_report.csv` was v1's CSV mechanism, before clearing moved to
    SQLite-first persistence; the path has since been removed: use
    `pm-clearing-cli ... --format csv` for an ad-hoc export instead. Lock files
    (`.pm-eod.lock`, `audit/.archive.lock`, `stats.db.lock`, `metrics.db.lock`) only stop two
    runs overlapping and hold no data. `-wal` and `-shm` files next to a SQLite database
    are its write-ahead log and shared memory; they belong to the database and go with it.
    `pm-stats` and `pm-clearing` copy their write-ahead log into the database
    from a thread of their own and cut the `-wal` file back to 64 MB each time
    the log starts over, so after a burst the file can stay at up to 64 MB. How
    much the log held at its peak is in the health beacon's
    `stats.wal_frames_max` and `clearing.wal_frames_max`: the most frames
    (about 4 KB each) one checkpoint pass found since the previous beacon.

The engine state files are described in detail in
[Engine State Files In Detail](#engine-state-files-in-detail) below; the
accumulating stores each have their own chapter, linked in the table and
described in [Other Persistent Files](#other-persistent-files).

!!! note "What is deliberately *not* persisted: quote inactivation history"
    The engine keeps a small, bounded, **in-memory-only** ring buffer per
    gateway of recently-inactivated MM quotes (filled or cancelled), used to
    answer the ALF `QLEGS|SHOW=RECENT` / `SHOW=ALL` subcommands and the
    equivalent `system.quote_legs_request` wire message: see
    [ALF Console → QLEGS](../../participant-guide/part-2-orders/010-the-trader-console.md#qlegs-inspect-mm-quote-legs-and-fill-flags)
    and [Messages → `system.quote_legs_request`](../../protocols-and-clients/part-5-message-reference/010-message-reference.md#systemquote_legs_request).
    Unlike `gtc_orders.json`/`gtc_combos.json`, this history is **not** written
    to disk and does not survive an engine restart: a fresh engine process
    starts with empty history for every gateway. This is intentional: the
    persistence files on this page exist to restore **actionable, resting
    exposure** (orders and combos still working in the book) so the market
    resumes correctly after a restart. Quote inactivation history is neither
    resting nor actionable: it is a short operator convenience for "what just
    happened to my quote," and it is safe, by design, for it to reset to empty
    on every engine restart. The buffer's bound (30 entries per gateway by
    default) also does not need to be pre-sized against restart timing; it
    exists only to cap memory use during a single continuous run.



## How it works

### At Shutdown (Ctrl-C / SIGTERM on the engine)

A process exit (clean or otherwise) is **not** a day boundary. `TIF = DAY`
orders are no longer expired here; they are persisted the same as `TIF = GTC`
orders, and when they end is decided by the session (see below). True end-of-day `DAY` expiry is driven separately by
the session scheduler's transition to `CLOSED` (see
[Impact of a Business-Day Change](#impact-of-a-business-day-change) and
[Auctions & Scheduling](../../operator-market/part-1-open-the-market/030-sessions-and-scheduling.md)), not by the engine
process exiting.

1. The engine collects all **resting** orders (status `NEW` or `PARTIAL`) from every order book with `TIF = GTC` or `TIF = DAY`.
2. Those orders are serialized to `<DATA_DIR>/gtc_orders.json`.
3. Working combos (status `PENDING` or `PARTIALLY_MATCHED`), `GTC` and `DAY` alike, are serialized to `<DATA_DIR>/gtc_combos.json`: their `DAY` legs persist as orders (steps 1-2), so their parents must too.
4. Book statistics (`last_buy_price`, `last_sell_price`, and `prev_close` per symbol) are saved to `<DATA_DIR>/book_stats.json`.
4a. The schedule day of the last scheduler-driven `PRE_OPEN` is saved to `<DATA_DIR>/schedule_day.json`.
5. A `system.eod` message is published with final book snapshots for all symbols (allows stats/viewers to record closing state).
6. ZMQ sockets are closed.

The engine also checkpoints steps 1-2, 4 and 4a periodically while running (not
only at shutdown), so an abrupt exit (a crash, `SIGKILL`, container
eviction) loses at most one checkpoint interval of state rather than the
whole session. `engine_run_seq.json` is not part of this shutdown sequence
at all: it is only ever written once, at the following startup.

### At Startup

0. Before anything else (before GTC restore, before config is loaded) the
   engine reads `<DATA_DIR>/engine_run_seq.json`, increments the run
   counter, and saves it back immediately. This guarantees every trade ID
   minted during this run is globally unique, even against trade IDs from
   earlier runs. See [The `engine_run_seq.json` File](#the-engine_run_seqjson-file).
1. The engine reads `<DATA_DIR>/gtc_orders.json` (if it exists).
2. Each `TIF = GTC` order is re-injected into its symbol's order book unconditionally, **with its original timestamp preserved**.
3. Each `TIF = DAY` order is re-injected too. **With sessions enabled** it is re-injected whatever its date: a session can run past midnight, and its DAY orders end at its close, not at a date change. The engine reads `<DATA_DIR>/schedule_day.json`, the day of the session they belong to; if the engine was down over that session's close, the next day's `PRE_OPEN` expires them (see [Impact of a Business-Day Change](#impact-of-a-business-day-change)). **With sessions disabled** there is no close: a `DAY` order is re-injected only if its own timestamp falls on the current business day (the calendar date in the session timezone, `locale.session_timezone`, whatever the host's own zone), and discarded otherwise, logged at `INFO` level. Either rule applies to every resting order regardless of origin, including MM quote legs (step 3a below).
3a. Restored quote-origin orders (from steps 2-3 above) are grouped back into linked bid/ask pairs by `(gateway_id, quote_id)` and re-registered as active quotes in the engine's in-memory `QuoteIndex`, so a surviving quote is fully quote-managed again, not just resting as a plain order. A quote whose sibling leg did not survive (filled, cancelled, or discarded as a `TIF=DAY` order of an earlier date with sessions disabled) restores its surviving leg as an ordinary resting order instead, logged as a "single-leg quote remnant."
3b. Restored OCO legs are linked back into their pairs by `oco_group_id`, so a leg that fills or ends after the restart still ends its sibling. A pair with only one surviving leg is not re-linked: that leg rests as an ordinary order.
4. The engine reads `<DATA_DIR>/gtc_combos.json` (if it exists), and rebuilds the parent-child tracking maps. A `DAY` combo follows its legs: with sessions disabled, one whose business day has passed is discarded (logged at INFO). After a restart in its session a `DAY` combo is back, and `CANCEL|COMBO_ID=` works on it.
4a. The engine logs one summary of steps 1–4: `engine start (run N): restored … resting order(s), … of them DAY; discarded … stale DAY and … unconfigured; … failed; rebuilt … quote(s), restored … combo(s)`. It is a WARNING, so it reaches the log console, when DAY orders came back (the engine stopped and started inside a trading day) or when anything was discarded or failed; otherwise it is INFO. The same figures are published as `system.startup_recovery`, and each order as a `system.recovery_item`.
5. If any orders were restored, initial book snapshots are published. Restoring never matches, so a book saved during pre-open or an auction call comes back crossed. With sessions enabled the engine starts `CLOSED` and the crossed book waits for its auction, as it would have without the restart. With sessions disabled the engine starts in continuous trading, which must not hold a crossed book, so each crossed book is uncrossed at once (`auction.result` reason `RECOVERY`).
6. The engine reads `<DATA_DIR>/book_stats.json` (if it exists) and restores `last_buy_price` / `last_sell_price` / `prev_close` per symbol.  Persisted values take priority over config-seeded values. `prev_close` is also the book's last trade price again (the collar reference, a new trailing stop's starting point, the depth window's centre) unless a `RECOVERY` uncross in step 5 has printed a newer one.
6a. Halts. An **operator halt** (`halt-sym` or `halt-all`, without a level) is restored before the market-maker seeds of step 7, so a seed does not trade on a halted symbol, and is announced again with `circuit_breaker.halt` (`halt_source` `ADMIN`, no `resume_at_ns`): only an operator `resume` lifts it. A halt **at a breaker level** (a tripped circuit breaker, or an operator halt with `--level`) is timed, and its timer means nothing after a restart: it ends, and the engine publishes `circuit_breaker.resume` for it, so every subscriber that cached the halt clears it. Each decision is logged at WARNING.
7. Market-maker quotes from each symbol's `market_maker_quotes` config section are injected as linked bid/ask quote legs, centred on the symbol's last trade price (step 6) with the configured spread, or at the configured prices for a symbol that has never traded, unless `seed_once: true` (the default) and this `(gateway_id, symbol)` pair already has an active entry in `QuoteIndex`: i.e. a live quote was restored in step 3a. **No gateway connection is required**: seeds enter the book before any participant dials in.  If a restored order already crosses a seed price, a trade executes immediately during this step. This can also happen **between two different market makers**: a restored quote leg from one gateway can cross a freshly-injected seed from a different gateway: e.g. one gateway's quote only partially survived the restart (see [Operational edge cases](#operational-edge-cases) below), so `seed_once` still allows a second gateway's seed to fire, and that seed happens to cross the first gateway's surviving leg. Same startup-crossing behaviour as above, just a new pair of counterparties.
8. Market-maker combos from the `market_maker_combos` config section are injected, each leg moved as far as its symbol has moved from its configured price. Both kinds of seed are injected again at every `PRE_OPEN` where none is live.
9. Book snapshots are published for any symbol where MM quotes were injected.
10. Price-time priority carries over: each book's orders are re-injected in their current
    priority (arrival sequence), so an order submitted yesterday still has seniority over a new
    order at the same price submitted today, and an order that had lost its place (an iceberg
    whose slice refilled, an amend that resets priority) does not get it back.



### At the Close (every trading day)

When the session moves to `CLOSED`, after the day's `DAY` orders have
expired, the engine copies what it would persist (`gtc_orders.json`,
`gtc_combos.json` and `book_stats.json`) into
`<DATA_DIR>/eod/<YYYY-MM-DD>/` (the business date in the session timezone,
`locale.session_timezone`). The
regular files are rewritten by every checkpoint; the archive keeps each
day's closing state, so the next morning's book can be compared with it
(the simulation forensics check G3 does). Nothing is ever deleted there.

!!! note "`eod/` is not `settlement/`"
    `<DATA_DIR>/eod/<date>/` is the **engine's** archive of its own persistence
    files. The end-of-day *statements* written by `pm-eod` go to a different
    directory, `<DATA_DIR>/settlement/<date>/`, so the two can never overwrite
    each other. See [Closing the Day](../../operator-market/part-2-measure-and-close/100-closing-the-day.md).

## Impact of a business-day change

The single fact that governs everything on this page: **a process restart is
not a day boundary.** A DAY order ends where its session ends, and only the
session schedule knows where that is. The engine has no clock of its own that
fires at midnight.

**With sessions enabled** (`pm-scheduler` running), a DAY order ends at its
session's close, when the session moves to `CLOSED`. A session may run past
midnight, so a restart is never judged by the calendar date. Every
transition the scheduler sends names the *schedule day* it belongs to, and
the engine keeps the day of the last `PRE_OPEN` in `schedule_day.json`.
After a restart the scheduler replays the day's transitions up to the
current phase:

- the same day's `PRE_OPEN` (a restart within the session) leaves the
  restored DAY orders resting, also after midnight;
- a later day's `PRE_OPEN` means the engine was down over the close:
  it expires the restored DAY orders then, as the close would have, with
  `order.expired` (reason `Trading day ended`), and seeds the market-maker
  quotes that ended with them again.

The collars and circuit breakers follow the same rule. A restart within the
session takes back each collar's reference and each breaker's reference window
(`book_stats.json`), so the restarted engine refuses and halts where an
uninterrupted one would. The first `PRE_OPEN` of a new day after a restart
(whether or not the engine saw the close) centres each collar on the last trade
and seeds each breaker from the last price. An engine that keeps running through
the close keeps both.

A manual `PRE_OPEN` (`pm-admin-cli`, an operator console) names no day and
expires nothing.

**With sessions disabled** there is no close, and the restore judges each DAY
order by its timestamp's calendar date in the session timezone: one from an
earlier date is discarded at startup.

```mermaid
flowchart TD
    RESTART([Engine restarts])
    SESS{Sessions\nenabled?}
    DAYQ{Next PRE_OPEN's\nschedule day}

    subgraph SAME["Same schedule day (restart within the session, also after midnight)"]
        direction TB
        S_DAY[DAY orders and quote legs:\nrestored and kept]
        S_SEED[seed_once market-maker seeds:\nskipped, a live quote was restored]
        S_RISK[collar references and\nbreaker windows: kept]
    end

    subgraph LATER["Later schedule day (the engine missed the close)"]
        direction TB
        L_DAY[DAY orders and quote legs:\nrestored, then expired at PRE_OPEN\norder.expired published]
        L_SEED[market-maker seeds:\nfire at PRE_OPEN for every pair\nwhose quote expired]
        L_COMBO[DAY combos: end with their legs]
        L_RISK[collars: centred on the last trade\nbreakers: seeded from the last price]
    end

    subgraph NOSESS["No sessions: calendar date changed"]
        direction TB
        N_DAY[DAY orders: discarded at restore\nlogged at INFO, no order.expired]
        N_SEED[seed_once seeds fire for pairs\nwhose quote did not survive]
        N_COMBO[DAY combos and their legs: discarded]
    end

    RESTART --> SESS
    SESS -->|yes| DAYQ
    DAYQ -->|same day| SAME
    DAYQ -->|later day| LATER
    SESS -->|no| NOSESS
```

Whichever branch is taken, GTC orders, GTC combos, the last prices in
`book_stats.json` and `engine_run_seq.json` are restored the same way: none of
them depend on the day. `prev_close` exists to carry the prior session's closing price into the
new one.

The practical consequences:

- A DAY order a trader left resting is gone the next trading day: by design,
  this is what `TIF = DAY` means. With sessions it ends with
  `order.expired`, at the close or, after a missed close, at the next
  `PRE_OPEN`. Without sessions it is silently dropped during restore: a
  discard is logged at `INFO` level, but no order-lifecycle message is
  published for it.
- A market maker's `TIF = DAY` quote ends the same way. Its configured
  `market_maker_quotes` seed fires again at every `PRE_OPEN` where the pair
  has no live quote, centred on the last trade, so the market reopens with a
  fresh seed at today's prices rather than none.
- A restart after midnight inside a session that is still trading (common in
  an accelerated simulation, where a simulated day passes in an hour) keeps
  every DAY order.

!!! note "No day-rollover sweep without sessions"
    With `sessions_enabled: false` (no
    [`pm-scheduler`](../../operator-market/part-1-open-the-market/030-sessions-and-scheduling.md)),
    the engine does not watch for midnight: a DAY order from a previous
    business day is only discarded the next time the engine restarts. To
    clear all resting DAY orders between classroom sessions without
    `pm-scheduler`, restart the engine at least once after the date has
    rolled over. See the design rationale in
    `docs-design/EduMatcher-Revised-Quote-Persistence.md` §13 and
    `docs-design/EduMatcher-Midnight-Workplan.md` (repository checkout only).



## Operational edge cases

- If `<DATA_DIR>/gtc_orders.json`, `<DATA_DIR>/gtc_combos.json`, or `<DATA_DIR>/book_stats.json`
  is malformed JSON, startup does **not** fail. The loader returns empty state
  for that file and the engine continues. An unreadable `schedule_day.json`
  is kept aside and treated as no day: the next scheduler `PRE_OPEN` then
  expires nothing, and the close ends the DAY orders as always. `<DATA_DIR>/engine_run_seq.json` is the
  one exception: a corrupt or unreadable run-sequence file **is** fatal at
  startup, because silently restarting the counter risks reissuing a trade ID
  that a downstream store (e.g. `stats.db`'s `trade_log.trade_id` primary key)
  already treats as durable. See
  [The `engine_run_seq.json` File](#the-engine_run_seqjson-file).
- Restored orders for symbols that no longer exist in the current config are
  skipped during restore rather than aborting startup.
- Because config quote seeds run **after** persisted order/quote restore, a
  seeded `market_maker_quotes` entry with `seed_once: false` can duplicate
  already-restored quote inventory on restart: `seed_once: true` (the
  default) avoids this by skipping the seed whenever this `(gateway_id,
  symbol)` pair already has an active entry in `QuoteIndex`, i.e. a live
  quote was actually restored. This is a live-presence check, not a
  trading-history check: a quote that later gets fully hit through (or
  expires as a `TIF=DAY` order) correctly has no `QuoteIndex` entry,
  so the next startup's seed fires again rather than leaving the book with
  no MM presence.
- Quote legs (`origin=QUOTE`) persist by the same `TIF=GTC`/`TIF=DAY` rule
  as any other resting order: they are no longer a special case excluded
  from `gtc_orders.json`. A restored quote is re-registered as a live,
  quote-managed entry in `QuoteIndex` (not just a plain resting order); see
  [At Startup](#at-startup) above, step 3a. See
  `docs-design/EduMatcher-Revised-Quote-Persistence.md` (repository
  checkout only) for the full design rationale, and
  [Market-Maker page](../../participant-guide/part-3-market-making/020-market-making.md#what-happens-on-subsequent-days)
  for the market-maker-specific walkthrough of this behaviour.
- A `TIF = DAY` order now survives an engine restart the same as a `TIF =
  GTC` order does, within its session. This means restarting the engine
  mid-session to pick up a config change, or recovering from a crash, no
  longer cancels traders' DAY orders, only the end of their session does. See [Impact of a Business-Day Change](#impact-of-a-business-day-change)
  above for the full breakdown.



## Engine state files in detail

The four files below are written and read exclusively by `pm-engine` itself
(the engine state files row group in the
[at-a-glance table](#data-files-at-a-glance)). This section is organized
file-by-file; for command syntax to submit or cancel a GTC order, see
[Working with GTC Orders](#working-with-gtc-orders) further down the page.

### The `gtc_orders.json` File

Format: a JSON array of serialized `Order` objects.

```json
[
  {
    "id": "8f3a1b4c9d2e04f7a6b1c8d9e0f1a2b3",
    "symbol": "AAPL",
    "side": "BUY",
    "order_type": "LIMIT",
    "tif": "GTC",
    "quantity": 100,
    "remaining_qty": 100,
    "gateway_id": "GW01",
    "tick_decimals": 2,
    "ts_ns": 1714393921345678000,
    "status": "NEW",
    "price_ticks": 14800,
    "stop_price_ticks": null,
    "trail_offset_ticks": null,
    "oco_group_id": null,
    ...
  }
]
```

The real serialized keys are `price_ticks`, `stop_price_ticks`,
`trail_offset_ticks` and `ts_ns` (`Order.to_dict()`), not `price`,
`stop_price`, `trail_offset` or `timestamp`. `Order.from_dict()` requires
`ts_ns` to be present and raises `KeyError` otherwise, so a hand-edited file
using the wrong key names fails to load (each bad entry is skipped with a
CRITICAL log line, not a hard crash). The full record also carries
`tick_decimals`, `oco_group_id`, `visible_qty`, `displayed_qty`,
`smp_action`, `combo_parent_id`, `leg_index`, `origin`, `is_seed`,
`quote_id`, `client_tag` and `arrival_seq`.

!!! note "Internal representations in the JSON"
    Prices (`price_ticks`, `stop_price_ticks`, `trail_offset_ticks`) are
    stored as **integer tick values**: e.g. `14800` represents `148.00` for
    a symbol with `tick_decimals: 2`. Timestamps (`ts_ns`) are **nanoseconds**
    since the Unix epoch, not seconds.

You can inspect or edit this file between trading sessions. Since this file now
also holds resting TIF=DAY orders (see [How It Works](#how-it-works) above),
deleting it before restarting clears **both** GTC and DAY orders, not
just GTC ones as in earlier versions.

### The `engine_run_seq.json` File

Format: a single JSON object holding the last-issued run number.

```json
{
  "run_seq": 42
}
```

This file exists for exactly one reason: to keep trade IDs globally unique
across engine restarts. Within a single run, trades are numbered `1, 2, 3,
...` in memory; that counter always restarts at `1` on the next process
start. Without something to distinguish runs from each other, the second
run's trade `1` would collide with the first run's trade `1` in any
downstream store that treats trade IDs as a primary key (notably
`stats.db`'s `trade_log` table: see
[the `trade_log` table](#table-trade_log) further down this page).

`engine_run_seq.json` solves this by persisting a run counter that only ever
goes up. At the very start of every `run()` (before GTC restore, before
config is loaded, before anything else) the engine reads the current
`run_seq`, increments it, writes the new value back immediately, and holds
the incremented value in memory for the rest of that process's life. Every
trade ID minted during that run is then formatted as
`{run_seq:06d}-{trade_seq:09d}`, e.g. `000042-000000001` for the first
trade of run 42, so trade IDs from different runs can never collide, even
though each run's own counter starts over at 1.

Unlike the other three engine state files, this file is **not** periodically
checkpointed and is untouched by the shutdown sequence: it is written once,
at startup, and not written again until the next startup. A missing file is
treated as run `0` (so the very first run becomes run `1`); a **corrupt or
unreadable** file is fatal: the engine refuses to start rather than risk
reissuing trade IDs a downstream store already considers durable. See
[Operational edge cases](#operational-edge-cases) above.

### The `book_stats.json` File

Preserves the **last trade price context** per symbol across sessions. This serves two
purposes: it allows the engine to correctly trigger stop orders on the first trade of a
new day (stops compare against `last_trade_price`, which would otherwise be unknown), and
it carries the prior session's closing price forward as `prev_close`, which the engine
reports in its `SYMBOLS` command response so gateways can show a previous-close reference.

Format: a JSON object keyed by symbol. Unlike `gtc_orders.json` and `gtc_combos.json`,
prices here are stored as **display floats** (not integer ticks): the save path
deliberately converts ticks to display prices before writing, and the load path converts
back on restore, so values round-trip exactly regardless of a symbol's `tick_decimals`:

```json
{
  "AAPL": {"last_buy_price": 150.25, "last_sell_price": 149.80, "prev_close": 150.10,
           "last_trade_id": "000003-000189944",
           "collar": {"saved_ns": 1796668829995281020, "reference_price": 15010}},
  "MSFT": {"last_buy_price": null, "last_sell_price": 415.50, "prev_close": 415.50,
           "last_trade_id": "000003-000189901",
           "halt": {"level": "ADMIN_SYMBOL", "source": "ADMIN"}}
}
```

A halted symbol also has a `halt` entry (its level and source). The engine
writes this file as soon as a halt starts or ends, not only at the next
checkpoint, so a crash right after a halt still restarts with it. It writes
only this file then; the orders keep their 10 s checkpoint. What a
restart does with each kind of halt is step 6a of
[At Startup](#at-startup).

- `last_buy_price`: display price of the most recent trade where the buyer was the aggressor
- `last_sell_price`: display price of the most recent trade where the seller was the aggressor
- `prev_close`: display price of the most recent trade overall (`last_trade_price`), carried forward as the next session's previous-close reference
- `collar` (a collared symbol only): the static band's reference in ticks and when it was saved. A restart within the session keeps it, so the day's band does not move; a new day after a restart centres it afresh (with sessions at the first `PRE_OPEN` after the restart, on the last trade; without sessions at a restart on a later date). At each close the engine sets it to the day's last trade price
- `last_trade_id`: the id of that trade. A stop that arrives already breached by `prev_close` after a restart triggers at once, and its `order.triggered` names this trade as `trigger_trade_id`
- `null` means no trade of that type occurred during the session

On startup, persisted values **override** any `last_buy_price` / `last_sell_price` seeded
in `engine_config.yaml`.  Config seeds are only used when no persisted file exists (first run).

This file is never day-sensitive: see
[Impact of a Business-Day Change](#impact-of-a-business-day-change) above.

!!! note "Config seeds are the IPO price; persisted stats are the carried-over close"
    The `last_buy_price` / `last_sell_price` in `engine_config.yaml` are the
    symbol's opening ([IPO](../../operator-setup/part-2-configure/010-the-configuration-workflow.md#adding-or-removing-symbols))
    reference, used **only** on the very first startup. On every later restart
    the persisted `book_stats.json` value wins, so a symbol re-opens from where
    it last traded rather than snapping back to a now-stale config price. Both
    the collar and circuit-breaker references use this same resolved value: see
    [Risk Controls - Day one (IPO) behaviour](../../operator-market/part-1-open-the-market/040-risk-controls.md#day-one-ipo-behaviour).

### The `gtc_combos.json` File

Format: a JSON array of serialized `ComboOrder` objects (combos with TIF=GTC or DAY and
status `PENDING` or `PARTIALLY_MATCHED`):

```json
[
  {
    "id": "internal-uuid",
    "combo_id": "MY-PAIR-01",
    "gateway_id": "GW01",
    "combo_type": "AON",
    "tif": "GTC",
    "timestamp": 1714393921345678000,
    "legs": [ ... ],
    "status": "PARTIALLY_MATCHED",
    "child_order_ids": ["uuid-1", "uuid-2"],
    "leg_fill_qty": {"0": 50, "1": 0},
    "leg_statuses": {"0": "PARTIAL", "1": "NEW"}
  }
]
```

On restore, the engine rebuilds the `_combos` and `_order_to_combo` tracking maps so
that fill events on restored child orders correctly propagate to their parent combo.
Only `TIF=GTC` combo parents are ever written here, so this file is never day-sensitive
either: see [Impact of a Business-Day Change](#impact-of-a-business-day-change) above.



## Working with GTC Orders

### Submitting a GTC Order

Add `TIF=GTC` to any LIMIT, STOP, STOP_LIMIT, or ICEBERG order:

```
NEW|SYM=AAPL|SIDE=BUY|TYPE=LIMIT|QTY=100|PRICE=148.00|TIF=GTC
NEW|SYM=AAPL|SIDE=BUY|TYPE=ICEBERG|QTY=1000|PRICE=149.00|VISIBLE=100|TIF=GTC
```

MARKET, FOK, and IOC orders are always DAY orders: they cannot be GTC because they do not rest.

### Cancelling a GTC Order

Cancel it like any other order while the engine is running:

```
CANCEL|ID=<full-order-id>|RTAG=gtc-cxl-001
```

Cancelled orders are **not** included in the GTC save at shutdown: they are
already marked `CANCELLED`.

!!! tip
    To find the full order ID, type `ORDERS` in your gateway terminal or check the audit log.

### Order ID Stability

GTC order IDs are 32-character random hex strings (`os.urandom(16).hex()`),
generated at submission time: **not** UUID4 strings; EduMatcher deliberately
avoids the `uuid` module's formatting overhead while keeping the same 128
bits of entropy (see `src/edumatcher/models/ids.py`). They **do not change**
across restarts. Gateways and the order monitor will see the same order ID
in all events throughout the order's life.



## General startup / shutdown sequence

The diagram below shows the full mechanical sequence for every restart: the
same steps run whichever branch of
[Impact of a Business-Day Change](#impact-of-a-business-day-change) applies;
only the `DAYCHK` decision differs between them. With sessions enabled
`DAYCHK` keeps every order; a missed close is caught later, at the next
day's `PRE_OPEN`.

```mermaid
flowchart TD
    START([Engine start\nno gateways connected])
    RUNSEQ[Bump + save\nengine_run_seq.json]
    GTC1[Load gtc_orders.json]
    DAYCHK{For each order:\nsessions disabled, TIF=DAY\nand order-date < today?}
    DISCARD[Discard stale DAY order\nlog + debug counter\nno order.expired published]
    REINJ[Re-inject order\nwith original timestamp]
    QIDX[Rebuild QuoteIndex from restored\nquote-origin orders, grouped by\ngateway_id + quote_id]
    GTC2[Load gtc_combos.json\nrebuild parent-child maps]
    SNAP1{Any orders\nrestored?}
    BSTAT[Load book_stats.json\nrestore last_buy/sell prices + prev_close]
    MMQ{seed_once and active\nquote already in\nQuoteIndex?}
    MMQSKIP[Skip seed\na live quote is already resting]
    MMQINJECT[Inject MM seed quote\nfrom config]
    CROSS{Restored/seeded orders\ncross each other?}
    TRADE1[Trades fire immediately]
    MMC[Inject MM combos from config]
    SNAP2[Publish book snapshots\nfor symbols with MM quotes]
    GW([Gateways connect\nMM re-quotes if seed consumed])
    SESSION([Trading session\norders arrive, match, fill])
    SIGTERM([Ctrl-C / SIGTERM])
    SAVEGTC[Save resting GTC + DAY orders\nincl. quote legs → gtc_orders.json]
    SAVECMB[Save working GTC + DAY combos\n→ gtc_combos.json]
    SAVEBST[Save book stats → book_stats.json]
    EOD[Publish system.eod\nfinal book snapshots]
    DONE([Shutdown])

    START --> RUNSEQ --> GTC1 --> DAYCHK
    DAYCHK -->|yes| DISCARD --> GTC2
    DAYCHK -->|no| REINJ --> QIDX --> GTC2
    GTC2 --> SNAP1
    SNAP1 -->|yes| BSTAT
    SNAP1 -->|no| BSTAT
    BSTAT --> MMQ
    MMQ -->|yes| MMQSKIP --> CROSS
    MMQ -->|no| MMQINJECT --> CROSS
    CROSS -->|yes| TRADE1 --> MMC
    CROSS -->|no| MMC
    MMC --> SNAP2 --> GW --> SESSION --> SIGTERM
    SIGTERM --> SAVEGTC --> SAVECMB --> SAVEBST --> EOD --> DONE
```



## Other persistent files

These files are maintained by subscriber processes (not the engine) and accumulate
data continuously across sessions. They are **never truncated automatically**: to
reset them, delete them manually between sessions.

---

### `src/data/audit.log`

**Written by**: `pm-audit`  
**Written**: continuously: one line per ZeroMQ message received  
**Read by**: `pm-audit-cli`, manual inspection, `grep`, log-analysis tools  
**Reset**: delete or rotate manually; the process creates a fresh file on startup  

`pm-audit` subscribes to **all topics** on the engine PUB socket (`:5556`) and
appends every message as a single line:

```
[TIMESTAMP] [TOPIC] {JSON_PAYLOAD}
```

Example lines:

```
[2026-04-29T14:30:00.123+00:00] [system.gateway_auth.GW01] [seq=1] {"accepted": true, "gateway_id": "GW01"}
[2026-04-29T14:30:01.456+00:00] [order.ack.GW01] [seq=2] {"id": "8f3a1b4c9d2e04f7a6b1c8d9e0f1a2b3", "symbol": "AAPL", "accepted": true, "status": "RESTING"}
[2026-04-29T14:30:02.789+00:00] [trade.executed] [seq=3] {"id": "abc123", "symbol": "AAPL", "price": 150.05, "quantity": 200, "buy_gateway_id": "GW01", "sell_gateway_id": "MM01", "ts_ns": 1714399802789000000}
[2026-04-29T14:30:02.791+00:00] [order.fill.GW01] [seq=4] {"id": "8f3a1b4c9d2e04f7a6b1c8d9e0f1a2b3", "symbol": "AAPL", "side": "BUY", "fill_qty": 200, "fill_price": 150.05, "remaining_qty": 0, "status": "FILLED"}
[2026-04-29T16:05:00.000+00:00] [session.state] [seq=5] {"state": "CLOSED"}
```

**Format details**:

| Component        | Description                                                                        |
|------------------|------------------------------------------------------------------------------------|
| `TIMESTAMP`      | ISO 8601 UTC with millisecond precision (`2026-04-29T14:30:01.456+00:00`)          |
| `TOPIC`          | The ZeroMQ topic string, e.g. `order.fill.GW01`, `trade.executed`, `session.state` |
| `[META]`         | Present on almost every line: a bracketed `seq=`/`msg=`/`cause=`/`chain=` section built from the message's sequence and causal envelope; absent only for the rare message with no envelope at all: see [Audit](020-audit-trail.md) |
| `{JSON_PAYLOAD}` | The full message payload as compact JSON: no pretty-printing                      |

The topic is **not** a JSON field inside the payload; it appears as a separate
bracket-delimited token on the same line, and the `[META]` section, when
present, is a further bracketed token between the topic and the payload.

**Day closing**: `audit.log` holds one trading day (session timezone). At the
date change, or at `--max-file-mb` (10 MB), it is closed as
`audit/audit-YYYY-MM-DD.N.log`, and a few seconds later compressed to
`audit/audit-YYYY-MM-DD.N.log.zst` (zstd, ≈ 12:1). Each closed day's parts are
joined into one `audit/audit-YYYY-MM-DD.log.zst`, and
`--keep-days N` deletes archives older than N days. See
[Audit Trail](020-audit-trail.md#day-parts-and-archives).

**Useful grep patterns**:

```bash
# All trades
grep '\[trade\.executed\]' src/data/audit.log

# All fills for gateway GW01
grep '\[order\.fill\.GW01\]' src/data/audit.log

# All session-state changes
grep '\[session\.state\]' src/data/audit.log

# Events in a specific time window
grep '^\[2026-04-29T14:3' src/data/audit.log
```

---

### `src/data/clearing.db`

**Written by**: `pm-clearing`  
**Written**: continuously: on every `trade.executed`, gateway connect/disconnect, and `system.eod` event  
**Read by**: `pm-clearing-cli`, direct SQL queries, post-trade analysis scripts  
**Reset**: delete manually; `pm-clearing` recreates the schema (`CREATE TABLE IF NOT EXISTS`) on startup, so restarting against an existing file is safe. Trades the engine makes while `pm-clearing` is not running never reach it: they are not booked. On its first trade after the restart `pm-clearing` compares the trade id with the last one it stored and records the missing range as a feed gap with reason `restart` (`pm-clearing-cli gaps`); positions of the traders involved stay short of those trades. Restart `pm-clearing` while the market is closed where you can  

A SQLite database that accumulates across sessions. It holds an append-only
`trade_events` fact table plus running-state tables for positions and daily
summaries, and clearing-lifecycle tables for sessions and connections. The full
schema (five tables and two views) and the VWAP/realized/unrealized P&L formulas
are documented in [Positions and P&L](../../participant-guide/part-5-positions-and-results/010-positions-and-pnl.md#sqlite-database-schema).

If `pm-clearing` is not running when a trade executes, that trade is not recorded
here (it is still in `stats.db` and `audit.log`).

#### Repairing `clearing.db` after a feed gap

A trade `pm-clearing` never received shows up as a feed gap
(`pm-clearing-cli gaps`: reasons `feed`, `restart` and `end_of_run`), but
the positions stay without it, and applying it late would not give the same
average cost and realized P&L, which depend on the order of the trades.
pm-audit holds every `trade.executed` in order, so the ledger can be rebuilt
from it:

1. Check that pm-audit's trail is complete for the period (`pm-audit-cli`;
   the rebuild names any hole in it as a GAP of its own).
2. Build a new database next to the live one; the live file is only read:

    ```bash
    pm-clearing-cli --datapath data/clearing.db rebuild \
        --from-audit data --output data/clearing.rebuilt.db
    ```

    `--from-audit` is the data directory that holds `audit.log` and its
    `audit/` archives. The trail must reach back to the live ledger's first
    trading day, because the rebuild starts from flat positions; otherwise it
    refuses and names both dates. The close snapshots are copied over
    unchanged.
3. Read the result: exit `0` means no position differs; exit `3` lists each
   gateway and symbol whose `net_qty`, `avg_cost` or `realized_pnl` differs
   (live and rebuilt side by side); exit `1` means it refused.
4. To use the new ledger: stop `pm-clearing` (with the market closed), keep a
   copy of the live file, move the rebuilt one into its place, and start
   `pm-clearing` again. Nothing replaces the live file for you.

---

### `src/data/stats.db`

**Written by**: `pm-stats`  
**Written**: on every `trade.executed` event, a book snapshot every 15 minutes, and at end-of-day finalization (`daily_stats` only)  
**Read by**: `pm-ticker`, `pm-board`, direct SQL queries, `pm-stats-cli`  
**Reset**: delete manually; `pm-stats` creates a fresh database with the schema on startup  

This SQLite database holds nine tables in total: seven data tables plus an
instrument reference table and a metadata table; this page covers the three
most relevant to session-to-session persistence. See
[Statistics & Reporting — The Statistics Database Schema](../../operator-market/part-2-measure-and-close/060-statistics-and-reporting.md#the-statistics-database-schema)
for the complete schema, including `feed_gaps`, `order_events`,
`index_daily_stats`, and `index_level_snapshots`. The schema is created
automatically by `pm-stats` using `CREATE TABLE IF NOT EXISTS` on startup; it
is safe to restart `pm-stats` against an existing database.

#### Table: `daily_stats`

One row per `(date, symbol)` pair. Upserted on every trade and at end-of-day.

```sql
CREATE TABLE IF NOT EXISTS daily_stats (
    date                TEXT NOT NULL,    -- ISO date string, e.g. '2026-04-29'
    symbol              TEXT NOT NULL,    -- e.g. 'AAPL'
    open_price          INTEGER,          -- first trade price of the day, in ticks
    high_price          INTEGER,          -- highest trade price of the day, in ticks
    low_price           INTEGER,          -- lowest trade price of the day, in ticks
    close_price         INTEGER,          -- most recent trade price, in ticks (updated on every trade)
    open_bid            INTEGER,          -- best bid at session open, in ticks
    open_ask            INTEGER,          -- best ask at session open, in ticks
    close_bid           INTEGER,          -- most recent best bid, in ticks
    close_ask           INTEGER,          -- most recent best ask, in ticks
    volume              INTEGER NOT NULL DEFAULT 0,   -- total shares traded today
    trade_count         INTEGER NOT NULL DEFAULT 0,   -- number of individual executions
    turnover            INTEGER NOT NULL DEFAULT 0,    -- sum(price_ticks x quantity); exact VWAP numerator
    vwap                REAL,             -- turnover / volume, in ticks (derived, hence REAL)
    largest_trade_qty   INTEGER,          -- single largest execution quantity
    largest_trade_price INTEGER,          -- price of that largest execution, in ticks
    tick_decimals       INTEGER NOT NULL DEFAULT 2,     -- decimal scale for this row's tick columns
    PRIMARY KEY (date, symbol)
);
```

!!! note "Prices are ticks, not display decimals"
    Every price column here is an **integer tick count**, converted with the
    row's own `tick_decimals` (`display price = price / 10^tick_decimals`):
the same convention `gtc_orders.json`'s `price_ticks` uses (see
    [Internal representations in the JSON](#the-gtc_ordersjson-file) above).
    `vwap` is the one exception: it's `turnover / volume`, a derived ratio
    stored as `REAL`. See
    [Statistics & Reporting — The conversion rule](../../operator-market/part-2-measure-and-close/060-statistics-and-reporting.md#the-conversion-rule)
    for the full rationale and every table's exceptions.

Example row:

```sql
SELECT * FROM daily_stats WHERE symbol = 'AAPL' ORDER BY date DESC LIMIT 1;
-- date='2026-04-29', symbol='AAPL', open_price=14950, high_price=15200,
-- low_price=14875, close_price=15125, open_bid=14945, open_ask=14955,
-- close_bid=15120, close_ask=15130, volume=42300, trade_count=184,
-- turnover=636065100, vwap=15037.0 (= 150.37 at tick_decimals=2),
-- largest_trade_qty=500, largest_trade_price=15000, tick_decimals=2
```

#### Table: `price_snapshots`

One row per `(timestamp, symbol)` pair, written approximately every 15 minutes
from book-state events. Used by `pm-ticker` and `pm-board` for intraday charts.

```sql
CREATE TABLE IF NOT EXISTS price_snapshots (
    ts            TEXT NOT NULL,   -- ISO datetime string, e.g. '2026-04-29T14:30:00'
    symbol        TEXT NOT NULL,   -- e.g. 'AAPL'
    mid_price     REAL,            -- (best_bid + best_ask) / 2 in ticks; NULL if no quote
    best_bid      INTEGER,         -- top-of-book bid price, in ticks; NULL if empty
    best_ask      INTEGER,         -- top-of-book ask price, in ticks; NULL if empty
    pct_change    REAL,            -- % change from open_price; NULL if no open yet
    tick_decimals INTEGER NOT NULL DEFAULT 2,  -- decimal scale for this row's tick columns
    PRIMARY KEY (ts, symbol)
);
```

`mid_price` is REAL even though `best_bid`/`best_ask` are ticks, because a
midpoint can land on a half tick that no integer can hold: the one
exception on this table; see the conversion-rule link above. The mid-price
fallback chain when the book has no two-sided quote:

1. `(best_bid + best_ask) / 2` if both sides present
2. `best_bid` if only bids present
3. `best_ask` if only asks present
4. `NULL` if the book is completely empty

`INSERT OR IGNORE` is used: duplicate `(ts, symbol)` entries are silently
discarded, so re-sending a snapshot for the same timestamp is safe.

#### Table: `trade_log`

One row per individual trade execution. Written on every `trade.executed` event.

```sql
CREATE TABLE IF NOT EXISTS trade_log (
    ts              TEXT NOT NULL,                  -- ISO datetime string
    trade_id        TEXT NOT NULL,                  -- durable engine trade id
    symbol          TEXT NOT NULL,                  -- e.g. 'AAPL'
    price           INTEGER NOT NULL,                -- execution price, in ticks
    quantity        INTEGER NOT NULL,                -- executed quantity
    tick_decimals   INTEGER NOT NULL DEFAULT 2,      -- decimal scale for price
    buy_gateway_id  TEXT,                            -- gateway that was the buyer
    sell_gateway_id TEXT,                            -- gateway that was the seller
    aggressor_side  TEXT,                            -- BUY, SELL, or AUCTION for an uncrossing print
    PRIMARY KEY (trade_id)
);
```

`INSERT OR IGNORE` on `trade_id` makes duplicate deliveries safe. Engine
trade IDs are durable strings such as `000042-000000001`, where the prefix
is the engine run sequence persisted in `engine_run_seq.json` (see
[The `engine_run_seq.json` File](#the-engine_run_seqjson-file) above) and
the suffix is the trade counter within that run: this is what keeps
`trade_id` collision-free as a primary key across restarts.

**Example queries** (converting ticks to display prices with each row's own `tick_decimals`):

```sql
-- Today's OHLCV for all symbols
SELECT symbol,
       open_price  / power(10, tick_decimals)  AS open_price,
       high_price  / power(10, tick_decimals)  AS high_price,
       low_price   / power(10, tick_decimals)  AS low_price,
       close_price / power(10, tick_decimals)  AS close_price,
       volume
FROM daily_stats
WHERE date = date('now')
ORDER BY symbol;

-- Trade history for AAPL in the last hour
SELECT ts, price / power(10, tick_decimals) AS price, quantity,
       buy_gateway_id, sell_gateway_id, aggressor_side
FROM trade_log
WHERE symbol = 'AAPL'
  AND ts >= datetime('now', '-1 hour')
ORDER BY ts;

-- Intraday mid-price series for charting
SELECT ts, mid_price / power(10, tick_decimals) AS mid_price, pct_change
FROM price_snapshots
WHERE symbol = 'AAPL'
  AND ts >= date('now')
ORDER BY ts;
```

For the full per-table column reference, the complete conversion rule and
its exceptions (`vwap`, `turnover`, `order_events.price`/`fill_price`), and
the other six tables (`stats_meta`, `instruments`, `feed_gaps`,
`order_events`, `index_daily_stats`, `index_level_snapshots`), see
[Statistics & Reporting](../../operator-market/part-2-measure-and-close/060-statistics-and-reporting.md#the-statistics-database-schema).

---

## Summary of all data files

For the complete file-by-file map (every data file, the process that writes it,
its cadence, its purpose, and the tool used to read it) see
[Data files at a glance](#data-files-at-a-glance) near the top of this page. The
engine state files (`gtc_orders.json`, `gtc_combos.json`, `book_stats.json`,
`engine_run_seq.json`) are described in detail in
[Engine State Files In Detail](#engine-state-files-in-detail) above.

!!! note "Data directory path depends on how EduMatcher is run"
    The paths shown above use `src/data/` because that is the default for a
    **developer source checkout** (detected by `config.py` checking whether its
    own parent directory is named `src`).


## See also

**In this book:**

- [Auctions & Scheduling](../../operator-market/part-1-open-the-market/030-sessions-and-scheduling.md): how ATO/ATC orders expire at phase transitions
- [The Configuration Workflow](../../operator-setup/part-2-configure/010-the-configuration-workflow.md): `last_buy_price`/`last_sell_price` config seeds vs persisted values

**Participant Guide:**

- [Order Types](../../participant-guide/part-2-orders/020-order-types.md): TIF: GTC, ATO, and ATC lifetime rules

**Reference Manual:**

- [Processes — pm-stats](../../reference-manual/part-1-command-line/010-processes-environment-and-ports.md#pm-stats-statistics-recorder) writes `stats.db`; [pm-audit](../../reference-manual/part-1-command-line/010-processes-environment-and-ports.md#pm-audit-event-logger) writes `audit.log`
