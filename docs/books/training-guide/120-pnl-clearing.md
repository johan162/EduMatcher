# P&L & Clearing

## Objective

Understand how the DB-backed clearing process tracks positions, computes VWAP
average cost, and reports realized and unrealized P&L per trader per symbol.
Gain hands-on proficiency with every `pm-clearing-cli` command verb — during
the trading day, at the close, and afterwards — and learn which of them are
meaningful in which of those three states.

!!! important "This chapter has three phases — check which one you are in"
    Clearing is the one subsystem whose most important behaviour only happens
    when the exchange **stops**. End-of-day marks are applied when the engine
    broadcasts `system.eod`, and it broadcasts that exactly once, during a
    graceful shutdown. So this chapter deliberately runs the exchange, then
    closes it, then keeps working on the data it left behind.

    Each part below is labelled with the state it needs. If an exercise returns
    nothing, the first thing to check is whether the engine is in the state
    that part assumes.

    | Part | Engine | Why |
    |---|---|---|
    | **A** — Intraday (Ex 1–9) | **Running**, with trading activity | You are watching positions and P&L change as trades arrive |
    | **B** — End of day (Ex 11–15) | **Stopped** — cleanly | The EOD sentinel and the official daily rollup only exist after `system.eod` |
    | **C** — Ongoing operations (Ex 16–17) | Either | Retention and restart behaviour are independent of a live session |

    `pm-clearing` itself keeps running throughout — it is the *engine* that
    stops between Part A and Part B.


!!! abstract "Background reading"
    - [Positions and P&L](../participant-guide/part-5-positions-and-results/010-positions-and-pnl.md)

## Prerequisites

- Chapters 01–11 completed.
- Live trading activity available (manual trading, AI traders, or both).


!!! note "Dates in this chapter"
    The commands use `$(date +%F)` — today's date — rather than a fixed one,
    so they return your own session's rows. If a query comes back empty, check
    with `pm-clearing-cli dates` which trading dates actually have data.

## Background

### What pm-clearing stores

`pm-clearing` subscribes to `trade.executed` events and persists all state in
`clearing.db` (SQLite WAL mode). There is no CSV artifact — everything is in
the database.

| Table | Purpose |
|---|---|
| `trade_events` | Append-only trade audit log |
| `gateway_symbol_positions` | Running live position per gateway/symbol |
| `gateway_daily_summary` | Daily rollup aggregates |
| `session_events` | EOD sentinel rows written on `system.eod` |
| `gateway_sessions` | Gateway connect/disconnect history |

### What pm-clearing maintains per position

- **net_qty** — signed quantity (positive = long, negative = short, 0 = flat)
- **avg_cost** — VWAP of entry prices (per unit; never multiplied by quantity)
- **realized_pnl** — profit/loss locked in by closing or crossing trades
- **unrealized_pnl** — paper profit/loss: `net_qty × (mark_price − avg_cost)`

### Position state machine

A position starts flat and transitions as fills arrive:

```
Flat → Long  (BUY fill opens a long)
Flat → Short (SELL fill opens a short)
Long → Flat  (SELL fill closes the full position, close_qty == net_qty)
Long → Short (SELL fill exceeds net_qty — cross-zero)
Short → Flat (BUY fill closes the full position)
Short → Long (BUY fill exceeds abs(net_qty) — cross-zero)
```

A cross-zero fill realizes P&L on the closing portion and sets `avg_cost` to
the fill price for the newly-opened side.

---

## Part A — Intraday exercises

!!! info "Engine: **running**"
    Everything in Part A assumes a live exchange with the market open and a
    market maker quoting AAPL — the market orders below need someone to trade
    with. Chapters 05–11 cleared AAPL several times; re-quote it from
    `MM_AAPL_01` (the chapter 02 `QUOTE` command) or start
    `pm-mm-bot --symbol AAPL --gap 0.10 --qty 500 --initial_min 149 --initial_max 151`.
    Keep the `--initial_*` range: after chapter 11's reset AAPL has no
    trades, and a bot that finds neither a trade nor a moving book refuses to
    start (`startup failed: no reference price available`). Prefer the bot: a manual
    quote under `INACTIVATE_ON_ANY_FILL` pulls its other side on the first fill
    (Chapter 03), so with a manual quote you must re-send `QUOTE` before every
    market order that needs the opposite side — the sell orders in Exercises 5
    and 6 would otherwise find no bid and be cancelled unfilled.


### Exercise 1: Start the clearing service

Chapter 11 told you to stop `pm-clearing` before clearing the exchange state,
so start it again (only one copy — two would record every trade twice):

```bash
pm-clearing -v
```

Without `-v`, `pm-clearing` logs at WARNING level and starts silently. Keep
`-v` for this chapter: it is how you will see it handle the end of the day in
Exercise 10. The last startup line reads (prefix and timestamp vary):

```
pm-clearing waiting for pm-engine events
```

:material-checkbox-blank-outline: **Checkpoint:** clearing service is running.

---

### Exercise 2: Check DB health

In a second terminal:

```bash
pm-clearing-cli health
```

Expected: `pm-clearing process: OK`, `clearing ZMQ ping: OK` and `health: OK`.
The database line says `skipped` — the database itself is only checked when
you ask for it:

```bash
pm-clearing-cli health --extended --verbose
```

Expected: `clearing database: OK`, followed by the DB path, row counts for
each table, the last trade and last flush timestamps, and `journal mode: wal`.

Run `health --extended --verbose` again after a few trades to see the row
counts grow.

:material-checkbox-blank-outline: **Checkpoint:** `health` reports `OK`, and `--extended --verbose` shows WAL journal mode.

---

### Exercise 3: Build a long position and query it

From TRADER01:

```
[TRADER01]> NEW|SYM=AAPL|SIDE=BUY|TYPE=MARKET|QTY=200
[TRADER01]> NEW|SYM=AAPL|SIDE=BUY|TYPE=MARKET|QTY=100
```

Query the position:

```bash
pm-clearing-cli positions --gateway TRADER01 --symbol AAPL
```

`pm-clearing` writes trades to its database in batches, at most every 5
seconds. If the second fill is missing, wait a moment and ask again.

Confirm:

- `net_qty` ≈ 300
- `avg_cost` is the VWAP of the two fills (not the last price alone)
- `buy_qty` is 300, `sell_qty` is 0

Query all open positions across every gateway and symbol:

```bash
pm-clearing-cli positions
```

:material-checkbox-blank-outline: **Checkpoint:** `positions` shows the AAPL long for TRADER01 with correct VWAP avg_cost.

---

### Exercise 4: Inspect the raw trade event log

```bash
pm-clearing-cli trades --gateway TRADER01 --symbol AAPL --limit 10
```

Each row is one matched fill. Observe: `id`, `trade_date`, `symbol`,
`quantity`, `price`, `tick_decimals`, `buy_gateway_id`, `sell_gateway_id`,
`aggressor_side`.

Switch format to JSON:

```bash
pm-clearing-cli --format json trades --gateway TRADER01 --symbol AAPL --limit 3
```

Export all trades for a date to CSV for a spreadsheet:

```bash
pm-clearing-cli --format csv trades --date "$(date +%F)" > trades_today.csv
```

:material-checkbox-blank-outline: **Checkpoint:** you can retrieve fills in table, JSON, and CSV formats.

---

### Exercise 5: Realize P&L by partially closing

Sell part of the AAPL position:

```
[TRADER01]> NEW|SYM=AAPL|SIDE=SELL|TYPE=MARKET|QTY=100
```

Expected accounting:

```
realized_pnl += (sell_price - avg_cost) x 100
net_qty = 200
```

Query:

```bash
pm-clearing-cli pnl --gateway TRADER01 --symbol AAPL
```

Confirm `realized_pnl` is non-zero and `total_pnl = realized_pnl + unrealized_pnl`.

Query the exchange-wide P&L, one row per gateway and symbol:

```bash
pm-clearing-cli pnl
```

:material-checkbox-blank-outline: **Checkpoint:** `pnl` shows realized P&L on the partial close.

---

### Exercise 6: Cross-zero position

This is the most complex accounting path. Starting from the 200-share AAPL long:

```
[TRADER01]> NEW|SYM=AAPL|SIDE=SELL|TYPE=MARKET|QTY=300
```

This single order closes all 200 long shares **and** opens a 100-share short.

Expected accounting after the cross:

```
realized_pnl += (sell_price - avg_cost) x 200   ← the closing portion
net_qty      = -100                              ← new short side
avg_cost     = sell_price                        ← reset to open price of new side
```

Verify:

```bash
pm-clearing-cli positions --gateway TRADER01 --symbol AAPL
pm-clearing-cli pnl      --gateway TRADER01 --symbol AAPL
```

Close the short:

```
[TRADER01]> NEW|SYM=AAPL|SIDE=BUY|TYPE=MARKET|QTY=100
```

```bash
pm-clearing-cli pnl --gateway TRADER01 --symbol AAPL
```

Position should return to flat (`net_qty = 0`) with `realized_pnl` reflecting
both the original long close and the short round-trip.

:material-checkbox-blank-outline: **Checkpoint:** cross-zero P&L is realized correctly on the closing portion.

---

### Exercise 7: Exposure — net and gross notional

Exercise 6 left `TRADER01` flat, and a flat position has no exposure. Open
one again:

```
[TRADER01]> NEW|SYM=AAPL|SIDE=BUY|TYPE=MARKET|QTY=200
```

Then:

```bash
pm-clearing-cli exposure
```

Default sort is `gross_notional` (largest exposure first). Try other sorts:

```bash
pm-clearing-cli exposure --sort total_pnl
pm-clearing-cli exposure --sort net_notional
```

Fields include `net_qty`, `mark_price`, `net_notional`, `gross_notional`,
`realized_pnl`, `unrealized_pnl`, `total_pnl`.

This is the clearing house **risk concentration view**: a large `gross_notional`
with small `net_notional` means a participant is running offsetting positions that
could unwind rapidly.

:material-checkbox-blank-outline: **Checkpoint:** you can rank all positions by exposure and P&L.

---

### Exercise 8: Totals per gateway and per symbol

To see every participant's P&L in a single query:

```bash
pm-clearing-cli gateways
```

Output: one row per gateway with `realized_pnl_total`, `unrealized_pnl_total`,
`total_pnl`, `net_qty_total`.

Filter to one participant:

```bash
pm-clearing-cli gateways --gateway TRADER01
```

Export for downstream reporting:

```bash
pm-clearing-cli --format csv gateways > gateway_pnl.csv
pm-clearing-cli --format json gateways > gateway_pnl.json
```

This is the clearing house **top-level risk snapshot**: one row per participant,
usable without knowing which symbols they traded.

The same totals per symbol, across all gateways:

```bash
pm-clearing-cli symbols
```

Sort by traded volume or P&L:

```bash
pm-clearing-cli symbols --sort traded_qty
pm-clearing-cli symbols --sort realized_pnl
```

Fields include `symbol`, `traded_qty`, `traded_notional`, `realized_pnl`,
`open_net_qty`, `open_unrealized_pnl`.

`traded_qty` and `traded_notional` here are **gross participant-side
activity**: a trade is included once for the buyer and once for the seller.
For example, one 800-share AAPL trade contributes 800 to each gateway's
`daily` row and 1,600 to the symbol total. This is not market volume; use
`pm-stats-cli daily` for volume counted once per executed trade.

:material-checkbox-blank-outline: **Checkpoint:** `gateways` returns one P&L row per participant, and you can explain why `symbols` reports twice the shares that actually traded.

---

### Exercise 9: Normalized vs raw-output

By default, price-derived fields are divided by `10^tick_decimals` to produce
display-currency units. Use `--raw-output` to see the raw integer tick values:

```bash
pm-clearing-cli positions --gateway TRADER01 --symbol AAPL
pm-clearing-cli --raw-output positions --gateway TRADER01 --symbol AAPL
```

Rules:
- `avg_cost` **is** normalized like the other price columns. It holds fractional ticks, so without normalization it would render 100x off next to `mark_price`
- Fields like `mark_price`, `realized_pnl`, `unrealized_pnl`, `buy_notional`, `sell_notional` are normalized by default

With the 200-share position from Exercise 7 still open, the raw row shows
`avg_cost` and `mark_price` as whole ticks (`14503` for 145.03).

Use `--raw-output` when piping into scripts that expect tick integers, or when
debugging a suspected normalization issue.

:material-checkbox-blank-outline: **Checkpoint:** you can explain which fields are normalized and why `--raw-output` exists.

---

## Interlude — Closing the trading day

Everything in Part A was a *running* view: positions and unrealized P&L that
change with the next trade. Part B is about the *official* numbers — the ones a
clearing house would settle on. Those do not exist yet, and this section is how
you create them.

### Why the engine has to stop

The engine broadcasts `system.eod` from its **graceful shutdown path** and
nowhere else. There is no "run EOD now" command: closing the session moves the
phase to `CLOSED`, but the end-of-day marks are applied when the engine exits
cleanly. That single message is what turns a live position into a settled one.
With sessions configured, the engine sends it only when it stops in `CLOSED`:
close the session first, then stop the engine.

```mermaid
flowchart LR
    A["Part A
Engine running
live positions, moving P&L"]
    B["Ctrl+C on pm-engine
system.eod broadcast"]
    C["Part B
Engine stopped
official marks, daily rollup"]
    A --> B --> C
```

### Exercise 10: Close the day

Do these in order. The order matters: `pm-clearing` must still be running when
the engine sends `system.eod`, or the message has nobody to receive it.

**1. Note your open positions**, so you can compare them with the settled
numbers afterwards:

```bash
pm-clearing-cli positions > positions-before-eod.txt
cat positions-before-eod.txt
```

**2. Close the session** from the operator console:

```
[GW_ADMIN|ADMIN]> SESSION|STATE=CLOSED
```

**3. Stop the engine cleanly.** Press `Ctrl+C` in the `pm-engine` terminal —
**not** `kill -9`. Wait for the shutdown messages; the engine saves GTC state,
book statistics, and then broadcasts EOD.

**4. Leave `pm-clearing` running.** It receives `system.eod` and applies the
marks. With `-v` its terminal shows both steps — a snapshot when the session
closed, and the EOD itself when the engine exited:

```
close snapshot: 2 position(s)
EOD received — 1 symbol mark(s) applied, session_events row written for <today>
```

!!! warning "A hard kill skips EOD entirely"
    `kill -9` gives the engine no chance to run its shutdown path, so no
    `system.eod` is ever sent, no marks are applied, and every exercise in Part
    B returns nothing. If that happens, restart the engine, generate a trade or
    two, and close it properly this time.

:material-checkbox-blank-outline: **Checkpoint:** the engine has exited cleanly,
`pm-clearing` is still running, and its log shows it handled the EOD message.

---

## Part B — End-of-day exercises

!!! info "Engine: **stopped** (cleanly). `pm-clearing` still running."
    If you skipped the Interlude, go back and do it — none of the rows these
    exercises query exist until the engine has broadcast `system.eod`.

End-of-day (EOD) is when the clearing house finalizes marks, settles daily P&L,
and prepares tomorrow's opening state. `pm-clearing` handles this automatically
when the engine sends `system.eod`, but as a clearing operator you need to
verify and audit the result.

### What happens at EOD

When `pm-clearing` receives `system.eod`:

1. **Force-flushes** any buffered trades immediately
2. Applies official EOD **mark-to-market** using each book's last-trade price
   (or the mid of its best bid and ask if the symbol has never traded), at the
   book's own tick precision, to update `mark_price` and `unrealized_pnl`
3. Writes the re-marked positions to `gateway_symbol_positions` (the
   `end_*` columns of `gateway_daily_summary` are not rewritten: they hold the
   position after the day's last trade)
4. Without a scheduler, takes the day's close snapshot (with one, the snapshot
   taken at `CLOSED` stands)
5. Inserts an `EOD` sentinel row into `session_events`

---

### Exercise 11: Verify the EOD sentinel

The sentinel is your proof that marks were applied — the first thing to check
before trusting any settled number:

```bash
pm-clearing-cli eod --limit 5
```

Each row shows the timestamp and a `payload_json` containing the mark prices
applied, in ticks: `{"eod_marks": {"AAPL": 14503}, "symbols_count": 1}` means
AAPL was marked at 145.03.

:material-checkbox-blank-outline: **Checkpoint:** `eod` returns at least one row with mark prices in `payload_json`.

---

### Exercise 12: Inspect the daily rollup, and compare it with Part A

Query the official daily summary for today:

```bash
pm-clearing-cli daily --date "$(date +%F)"
```

Now compare the positions with the copy you saved in Exercise 10:

```bash
diff positions-before-eod.txt <(pm-clearing-cli positions) || true
```

Most likely only `updated_ts_ns` changed. `pm-clearing` re-marks every open
position in a symbol to the price of each new trade, so by the close the live
mark already *is* the last trade, and the official EOD mark (the book's last
trade) agrees with it. A symbol that did not trade today keeps its last trade
from an earlier day, which is also the mark it already had. Only a symbol
that has never traded is marked at the mid of its book. What EOD adds is the
record: the `eod` sentinel, and (without a scheduler) the close snapshot that
settlement starts from.

:material-checkbox-blank-outline: **Checkpoint:** you can say which column the
EOD pass changed in your `diff`, and when the EOD mark would differ from the
live one (a symbol that has never traded).

Filter to one gateway:

```bash
pm-clearing-cli daily --date "$(date +%F)" --gateway TRADER01
```

Key fields:
- `traded_qty`, `traded_notional` — this gateway's activity for the day; across
  gateways the same trade contributes once to each counterparty
- `buy_qty`, `sell_qty`, `buy_notional`, `sell_notional` — side breakdown
- `end_net_qty`, `end_avg_cost`, `end_unrealized_pnl` — official EOD position state

Export the day's summary for settlement reporting:

```bash
pm-clearing-cli --format csv daily --date "$(date +%F)" > daily_settlement_$(date +%F).csv
```

Query across multiple days:

```bash
pm-clearing-cli daily --from "$(date +%F)" --to "$(date +%F)" --gateway TRADER01
```

:material-checkbox-blank-outline: **Checkpoint:** daily rollup contains `end_*` fields populated by the EOD mark pass.

---

### Exercise 13: Browse available trading dates

```bash
pm-clearing-cli dates
```

Add volume and net-amount totals per date:

```bash
pm-clearing-cli dates --with-totals
```

Filter by symbol to see on which days that symbol traded:

```bash
pm-clearing-cli dates --symbol AAPL
```

:material-checkbox-blank-outline: **Checkpoint:** you can navigate which dates have clearing data.

---

### Exercise 14: Reconciliation check

After EOD, verify that raw `trade_events` aggregates match `gateway_daily_summary`:

```bash
pm-clearing-cli reconcile --from "$(date +%F)" --to "$(date +%F)"
```

Expected:
- `OK — no discrepancies found.` when consistent
- Rows showing side / date / gateway / symbol / quantity-diff / notional-diff if not

Reconcile across the last week (the `date -d` form is GNU `date`; on macOS use
`date -v-7d +%F`):

```bash
pm-clearing-cli reconcile --from "$(date -d '7 days ago' +%F)" --to "$(date +%F)"
```

If discrepancies appear, use `trades` to investigate the affected gateway/symbol/date.

:material-checkbox-blank-outline: **Checkpoint:** you can run a full reconciliation and interpret the result.

---

### Exercise 15: Session history

Query gateway connect and disconnect events recorded during the session:

```bash
pm-clearing-cli sessions
```

Show only sessions that have not yet disconnected (still open):

```bash
pm-clearing-cli sessions --connected-only
```

This is the operational audit trail for: who connected, when, and whether
they disconnected cleanly or the engine was killed unexpectedly.

Only connections made while `pm-clearing` was running are recorded. A gateway
that was still connected when the engine stopped has no `disconnected_at_ns`
— the engine exited without saying goodbye on its behalf — so it shows up in
`--connected-only` even though nothing is running now.

:material-checkbox-blank-outline: **Checkpoint:** `sessions` returns a row for each gateway that connected after `pm-clearing` started, and you can say why some rows have no disconnect time.

---

## Part C — Ongoing operations

!!! info "Engine: **either**"
    Retention and restart behaviour do not depend on a live session. You can do
    these with the exchange still down, or after restarting it.

### Exercise 16: Data retention and pruning

`pm-clearing` prunes old `trade_events` rows on startup and at every close of
the market. The default window is 90 days. Control it with `--retention-days`:

```bash
# Start clearing with 30-day retention
pm-clearing --retention-days 30
```

Use `pm-clearing-cli prune` for on-demand pruning without restarting:

```bash
# Dry run — see how many rows would be deleted
pm-clearing-cli prune --days 30 --dry-run

# Actually prune (the file keeps its size; SQLite reuses the freed pages)
pm-clearing-cli prune --days 30
```

Use `--dry-run` first to avoid unintended data loss.
`prune` is the only `pm-clearing-cli` verb that writes to the database.

:material-checkbox-blank-outline: **Checkpoint:** you can run a dry-run prune and interpret the row count.

---

### Exercise 17: Reopen the exchange and confirm the settled day survives

The last thing a clearing operator needs to trust is that yesterday's settled
numbers are still there tomorrow, and that a new session does not disturb them.

**1. Restart the exchange** — engine, scheduler, gateways and market makers, as
in Chapter 01 (restart your consoles too, and reopen the market). `pm-clearing` can keep running throughout, or be restarted; both
work, because the state lives in `clearing.db`, not in memory.

**2. Confirm the closed day is intact:**

```bash
pm-clearing-cli dates
pm-clearing-cli daily --date "$(date +%F)"
```

The row you inspected in Exercise 12 should be unchanged.

**3. Trade once, then look again.** Submit a single order from a trader console
and let it fill (the market maker needs its `--initial_*` range again), then:

```bash
pm-clearing-cli positions
pm-clearing-cli daily --date "$(date +%F)"
pm-clearing-cli eod
```

`positions` moves — that is the new session's live state. `daily` for today
moves too: you reopened on the **same trading date**, so the new trade is
added to today's row and its `end_*` columns follow the live position until
the next EOD marks them again. Only `eod` is untouched — its sentinel row is
written once per close and never edited. On a real exchange the reopen
happens on the next business day: yesterday's row then stays exactly as it
was settled, and the new trade starts a row for the new date.

:material-checkbox-blank-outline: **Checkpoint:** the closed day's data survives
the restart, and you can explain why today's `daily` row changed while the
`eod` sentinel did not.

!!! tip "This is the whole mental model of the chapter"
    `positions` and `pnl` answer *"where do we stand right now?"* and change
    with every fill. `daily`, `eod` and `sessions` answer *"what did we settle
    for that day?"* and are written once. Knowing which question a verb answers
    tells you whether the engine needs to be running for it to mean anything.

---

## Key Formulas

| Metric | Formula |
|--------|---------|
| Average cost (long) | $\frac{\sum(\text{buy\_price} \times \text{buy\_qty})}{\sum \text{buy\_qty}}$ |
| Realized P&L (closing sell) | $(\text{sell\_price} - \text{avg\_cost}) \times \text{qty\_closed}$ |
| Unrealized P&L (long) | $(\text{mark\_price} - \text{avg\_cost}) \times \text{net\_qty}$ |
| Unrealized P&L (short) | $(\text{avg\_cost} - \text{mark\_price}) \times \lvert\text{net\_qty}\rvert$ |
| Cross-zero realized | $(\text{fill\_price} - \text{avg\_cost}) \times \lvert\text{old\_net\_qty}\rvert$ |

---

## pm-clearing-cli verb reference

The **Answers** column is the one to internalise: a *live* verb changes with
the next fill, a *settled* verb is written once and then never moves.

| Verb | Answers | What it returns | Key options |
|---|---|---|---|
| `gateways` | live | One row per gateway: total realized, unrealized, total P&L | `--gateway`, `--limit` |
| `positions` | live | Full live position state per gateway/symbol | `--gateway`, `--symbol`, `--limit` |
| `pnl` | live | Focused P&L view (no qty/notional detail) | `--gateway`, `--symbol`, `--limit` |
| `exposure` | live | Net/gross notional exposure, sorted by size | `--gateway`, `--symbol`, `--sort`, `--limit` |
| `health` | live | DB row counts, last flush, WAL mode | — |
| `trades` | historical | Raw trade-level audit log | `--gateway`, `--symbol`, `--date`, `--from`, `--to`, `--limit` |
| `symbols` | historical | Symbol-level volume, notional, P&L | `--date`, `--from`, `--to`, `--sort`, `--limit` |
| `dates` | historical | Available trading dates | `--gateway`, `--symbol`, `--from`, `--to`, `--limit`, `--with-totals` |
| `sessions` | historical | Gateway connect/disconnect history | `--gateway`, `--from`, `--to`, `--limit`, `--connected-only` |
| `daily` | **settled** | Daily rollup + EOD snapshots | `--gateway`, `--symbol`, `--date`, `--from`, `--to`, `--limit` |
| `eod` | **settled** | EOD sentinel rows with mark prices | `--from`, `--to`, `--limit` |
| `reconcile` | historical | Raw vs summary discrepancies | `--gateway`, `--symbol`, `--from`, `--to`, `--retention-days` |
| `prune` | maintenance | Delete old `trade_events` (**writes**; refuses a missing database) | `--days`, `--dry-run` |

The two **settled** verbs are the ones that return nothing until the engine has
shut down cleanly at least once — that is the whole reason this chapter has an
Interlude in the middle.

Global options apply to all verbs and must be given **before** the verb:
`--format table|json|csv`, `--no-header`, `--raw-output`, `--datapath PATH`,
`--db-name NAME`.

```bash
# checkdocs: ignore  — the second line is a deliberate counter-example
pm-clearing-cli --format json positions      # correct
pm-clearing-cli positions --format json      # argparse error: unrecognized arguments
```

---

## Reflection

Why does realized P&L use the trade price at the moment of the closing fill,
while unrealized P&L keeps recalculating against the current mark? In the
cross-zero scenario, why is realized P&L computed only on the closing portion
and not the new opening portion?

At end-of-day, which three `pm-clearing-cli` commands would you run in order
to: (1) confirm the EOD mark was applied, (2) export the official daily
settlement file, and (3) check the audit integrity of the day's clearing?

An operator reports that `daily` returns no rows for yesterday, even though
`trades` clearly shows yesterday's activity. Give two different explanations
that are both consistent with that evidence, and say which command you would
run to tell them apart.

---

## Further Reading

- [Positions and P&L](../participant-guide/part-5-positions-and-results/010-positions-and-pnl.md)
- [Messages](../protocols-and-clients/part-5-message-reference/010-message-reference.md)
- [Statistics and Reporting](../operator-market/part-2-measure-and-close/060-statistics-and-reporting.md)
- [Your First Trade](../quick-start/part-1-see-it-run/030-your-first-trade.md)
- [20 — Closing the Day](195-closing-the-day.md) — turning these numbers into a
  daily settlement with `pm-eod`

**Next:** [13 — Market Data & Drop Copy](130-market-data-drop-copy.md)
