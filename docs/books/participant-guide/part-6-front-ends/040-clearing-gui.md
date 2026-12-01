# Clearing GUI (`pm-clearing-ui`)

!!! note "Learning objectives"
    After reading this page you will understand:

    - Why to use the Clearing GUI after trading, and what it does not show
    - How to follow a trade through a position, P&L and EOD settlement
    - How to log in, and what each role (trader, market maker, ADMIN) sees
    - How to read its money columns: ticks, display currency and minor units
    - Why a fill can take a few seconds to appear, and how far back trades go
    - What an EOD settlement and the derived balance are — and are not
    - How to tell "nothing there" from "could not be read"
    - How Explain mode shows where each number comes from
    - How to deploy the GUI, use its ADMIN screens and diagnose failures
    - What the GUI requests from the exchange


## Overview

The **Clearing GUI** helps you answer: *What did I trade, what do I hold now,
and how did that affect my result?* After a trade, use it to inspect your
position and profit or loss (P&L), trace the fills behind them, and later
check the session close and end-of-day settlement. An operator can also
check the whole venue for missing trades, clearing health and settlement
problems.

It is a read-only browser view of the post-trade record. It reads only what
[`pm-clearing`](../part-5-positions-and-results/010-positions-and-pnl.md) and
[`pm-eod`](../part-5-positions-and-results/020-your-end-of-day-statement.md)
recorded; it does not send orders or change the ledger. Use the
[Trading GUI](020-trading-platform-gui.md) to trade, and this application to
see what clearing recorded. The deployment is called `pm-clearing-ui`; the
on-screen wordmark is `pm-clearing-gui`.

P&L is your gain or loss: **realized** when you reduce or close a position,
and **unrealized** on a position you still hold at its current mark.
`pm-clearing` records those figures during trading; `pm-eod` separately
records a day's change in P&L after the close. This is a teaching model:
the money is fictional and a settlement row is not a completed payment.

It shows no margin, equity, collateral, buying power or open interest. The
exchange computes none of them, so the GUI does not invent them.

## Logging in

Open <http://localhost:8096> and paste your gateway's API key — the same key
the Trading GUI takes. The key stays in the browser tab's memory only;
reloading the page asks for it again. If the exchange is on another machine,
ask your instructor or operator for the GUI address and your gateway's key.
Operators setting it up can use [Starting it](#starting-it) below.

| Your key | You land on | You can open |
|---|---|---|
| A `TRADER` gateway | My Positions | My Positions, My Trades, Daily & Close History, EOD Settlement, Gateway Sessions |
| A `MARKET_MAKER` gateway | My Positions | The same, plus My Quote Obligations |
| An `ADMIN` gateway | Clearing Overview | The whole venue — see [The ADMIN screens](#the-admin-screens) |
| A read-only key | — | Nothing: a read-only key has no gateway, so it has no clearing record |

The screenshots below show **pm-clearing-gui v0.86.1** and deterministic
demonstration data; the names, dates and amounts are examples.

![The pm-clearing login screen, showing the API-key field and Connect button.](../../../assets/clearing-gui/login.png)

*The key field is empty; the example key is never included in the capture.*

For a TRADER or MARKET_MAKER, every screen shows **your gateway only**. The
API enforces that, not the browser: asking it for another gateway's data is
refused with `SCOPE_DENIED`, and typing an ADMIN address into the address bar
just takes you back to My Positions.

## Follow a trade from execution to settlement

The screenshots show a demonstration venue, not your own account. To follow
along, log in with your trading gateway's key and use your own symbol and
dates; if you have not traded yet, the tables can be empty. Alternatively,
read the example numbers in the screenshots below:

1. **Find the fill.** Open **My Trades**, choose a symbol and dates if
   needed, and press **Apply**. The screenshot's 2 November AAPL closing
   auction row shows a purchase of 50 at 187.50. With **Explain** on, select
   its arrow to follow the match, clearing receipt, position and daily row.
   The earlier purchase of 100 at 187.25 and this fill make 150 long at
   average cost 187.3333.
2. **See the position and result.** Open **My Positions** and expand AAPL.
   On 3 November the example sells 40 at 188.00, leaving 110 long. The sale
   realizes 26.67; the remaining 110 at a mark of 188.00 have 73.33
   unrealized gain, giving 100.00 total AAPL P&L. Select **Show how this
   position was built**, then the fill, to see that sale in the replay. The
   mark and unrealized P&L can change; realized P&L is locked in by the sale.
3. **Compare closes.** Open **Daily & Close History**. The example's
   cumulative P&L across both symbols is 25.00 at the 2 November close and
   98.80 at the 3 November close: 100.00 AAPL gain less 1.20 EURUSD loss.
   That is a 73.80 increase from the first close, not a second copy of the
   total. The chart shows closes, not intraday movements.
4. **Read EOD Settlement.** In the screenshot, 3 November's settlement is
   73.79. To illustrate an `EXCHANGE` rounding residual, the demonstration
   fixture deliberately subtracts 0.01 from this participant's settlement
   and credits it to `EXCHANGE`; it is not a rounding result calculated
   from these particular trades. Along with 25.00 for 2 November, that
   makes 98.79 in settlements; the 10,000.00 opening balance therefore
   gives a derived balance of 10,098.79. Displayed P&L is rounded, so its
   difference does not necessarily reproduce the exact settlement. The
   example's `report-failed` run has a recorded settlement but needs the
   operator's attention; it is not evidence that a payment was made.

On the same EOD screen, 3 November's **Netting** is a different calculation:
7,520.00 sold minus 543.10 bought is 6,976.90 to receive in trade cash.
It is not the 73.79 P&L settlement. A trade's value, a position's value,
cumulative P&L and a day's settlement answer different questions.

If a new fill is missing, check the selected dates and symbol, the clearing
freshness line and the connection indicator. Clearing commits in batches
and the screen then refreshes; allow for both. If it still does not appear,
ask the operator to check clearing and any feed gap. See
[When something looks wrong](#when-something-looks-wrong).


## The screens

**My Positions** — one table, one row per symbol you have traded: signed
quantity (negative is short), average cost, mark, the position's value at
the mark (*net notional*, negative when short, and *gross notional*, its
size), realized, unrealized and total P&L, and what you bought and sold. The
line above the table says when clearing last committed your data. It
refreshes every 5 seconds.

![My Positions for the logged-in trader, with the AAPL Explain card expanded.](../../../assets/clearing-gui/my-positions.png)

*The example trader is long 110 AAPL and short 500 EURUSD; the expanded AAPL row writes out the mark-to-market calculation.*

**My Trades** — every execution clearing still holds for you, newest first.
The server sends them a page at a time; the pager under the table fetches the
next page when you move past the ones loaded (*Rows 1–30 of 200+* means more
are waiting), and the columns do not sort. *Exchange time* is when the
exchange printed the trade; *Clearing ingest* is when clearing wrote it. You
see your own side of each trade; the counterparty gateway is hidden and
order IDs are not shown. *Match type* says how the trade came about
(continuous trading, an auction), and *Audit msg id* links the row to the
exchange's audit trail. Filter by symbol and by date.

![A trade's Explain timeline, from its exchange match through its clearing row to EOD settlement.](../../../assets/clearing-gui/trade-timeline.png)

*The selected AAPL closing-auction trade is followed through its position, daily row and the day's settlement.*

**Daily & Close History** — per day and symbol: what you traded, the day's
realized P&L and your position after the day's last trade; and your
cumulative P&L at every session close, as a table and a chart. The chart has
one point per close: the exchange keeps no intraday history, and the GUI
does not draw one.

![Daily activity and close-to-close P&L history, including the money-in-and-out panel.](../../../assets/clearing-gui/daily-close-history.png)

*The chart has two close snapshots; the cash summary is separate from the P&L history.*

**EOD Settlement** — your daily settlement amounts and the balance they add
up to (see below), with the run status of each day's `pm-eod`.

![EOD Settlement, showing cash netting separately from settlement and the derived balance.](../../../assets/clearing-gui/eod-settlement.png)

*The 3 November example shows a `report-failed` run alongside its recorded settlement; a settlement row is not payment confirmation.*

**Gateway Sessions** — when clearing saw your gateway connect and
disconnect, and why it disconnected.

![The participant's Gateway Sessions table with the connection observed by clearing.](../../../assets/clearing-gui/gateway-sessions.png)

*This market-maker example shows a disconnect and its reason as clearing observed them.*

**My Quote Obligations** (market makers) — for each symbol, whether the
engine enforces a quoting obligation for you, the widest spread and the
smallest size that satisfy it. This is the configuration the engine checks
your quotes against, not a score of how you quoted.

![My Quote Obligations for a market maker, showing the enforced EURUSD spread and minimum size.](../../../assets/clearing-gui/quote-obligations.png)

*This example market maker has a five-tick EURUSD spread limit and a 1,000-unit minimum size.*

## The ADMIN screens

An ADMIN key (for example `OPS01` in the bundled configurations) sees the
venue rather than just one participant.

### An operator's investigation

These screenshots use the same demonstration ledger as the participant
walkthrough. The feed gap and EOD failures were deliberately introduced as
examples; they are not reports about a live exchange.

1. **Start at Overview.** The alert says clearing saw IDs jump from 3 to 6
   on 3 November, so positions and P&L may be incomplete. The last EOD run
   also failed. Health distinguishes the readable database from the
   unresponsive `pm-clearing` process: this fixture writes the ledger without
   running a live clearing process, so that health failure is intentional.
   On a live venue, investigate the process and its health address.

   ![ADMIN Overview with a feed gap, failed EOD run and separate database and process health.](../../../assets/clearing-gui/admin-overview.png)

   *The top of Overview shows the alert, health checks and participants needing attention.*

2. **Inspect a participant.** Open **Participants** and select `TRADER01`.
   The drawer shows 26.07 realized gain, 72.73 unrealized gain and 98.80
   total across AAPL and EURUSD. Use its **Trades**, **History**,
   **Settlement** and **Sessions** tabs to investigate that same gateway;
   expand a position with Explain on to trace it further. These figures
   describe what clearing received, not necessarily every exchange trade.

   ![ADMIN participant drawer showing TRADER01 totals and AAPL and EURUSD positions.](../../../assets/clearing-gui/admin-participant.png)

3. **Reconcile the affected days.** Open **Reconciliation**, enter
   2–3 November, leave gateway and symbol blank for the whole venue, and
   press **Run**. The example says *No discrepancy in the queried retained
   data*. This compares the raw trades clearing received with clearing's
   daily aggregates; trades missing from both cannot be detected by this
   comparison. It therefore does **not** resolve the feed-gap warning.
   Check the exchange's audit trail for the missing IDs and follow the
   operator's recovery procedure. Also check the returned date window:
   pruned raw trades cannot be reconciled.

   ![ADMIN reconciliation for 2–3 November reporting no discrepancy in the queried retained data.](../../../assets/clearing-gui/admin-reconciliation.png)

4. **Investigate EOD separately.** Open **EOD Settlement** and inspect the
   run steps. In the example, 4 November failed its gate and 3 November
   settled but its report failed. A settlement row can therefore exist
   alongside a failed report; check the failed step and `pm-eod status`
   before deciding what recovery is needed. See
   [Closing the Day](../../operator-market/part-2-measure-and-close/100-closing-the-day.md)
   for the operator procedure.

### Screen reference

**Clearing Overview** is the first place to look:

- *Last clearing write / newest trade* shows the latest commit and trade.
  Batching can account for up to 5 seconds of lag.
- *Session phase* is refreshed every 30 seconds. During continuous trading,
  *No new clearing write for at least N s* warns after a write has remained
  unchanged for more than 30 seconds while the page is open. A quiet market
  or a stalled clearing process can both cause it; check Health. The browser
  measures the unchanged interval on its own clock, so even a ledger already
  stale when the page opens is flagged after 30 seconds. The warning is not
  shown outside continuous trading, when fills may only arrive at the uncross.
- *EOD* warns if the last `pm-eod` run did not end `ok`, or the latest
  trading day has closed and has not been settled. The latter is expected
  just after close; once the next day opens, an earlier missed day is no
  longer flagged here, so check EOD Settlement.
- *Feed gap* alerts when `pm-clearing` sees trade IDs jump on the latest
  session date. Trades may have been lost on the bus, while clearing was
  stopped, or at the end of a run; `pm-clearing-cli gaps` distinguishes
  `feed`, `restart` and `end_of_run`. Positions and P&L may be incomplete:
  check the audit trail. The end-of-run check needs the engine's `system.eod`;
  a run ending while clearing was down can hide losses at its end. **No
  gap seen does not prove the feed was complete.**
- *Health* separates the readability, journal mode and row counts of the
  database from whether the `pm-clearing` receive loop answers a ping. A
  readable database with a silent process is frozen at its last write.
- *Needs attention* lists up to five participants with the largest losses
  and the five largest individual open positions by gross notional; select a
  row to open the participant. The overview also shows the last `pm-eod`
  run, recent session events and a link to Reconciliation.

**Participants** lists every gateway with a position row and its P&L.
Click a row or press Enter to open a drawer with totals and the Positions,
Trades, History, Settlement and Sessions tabs; the list stays live behind it.
Escape or × closes the drawer and returns focus to the row. Each tab has a
bookmarkable address, such as `/participants/TRADER01/trades`. A gateway ID
in another table opens the same drawer.

**Symbols** shows traded quantity and value per symbol over a date range and
the aggregate signed position now. That aggregate is zero while every holder
is a gateway; it is not open interest.

**Events** shows `PHASE`, `EOD` and `GAP` events, timed when clearing observed
them. **Gateway Sessions** shows connect/disconnect history, filterable by
gateway and "connected only".

**Reconciliation** compares retained raw trades with daily rows for an
explicit date range, only when **Run** is pressed. It reports the window
actually compared: raw trades are retained for 90 days by default
(`pm-clearing --retention-days`). A discrepancy identifies the side, day,
gateway and symbol, with raw and daily quantities and values. *No discrepancy
in the queried retained data* neither proves the feed was complete nor
proves older history; if no day has raw trades left, nothing was compared.

**EOD Settlement** shows each account's daily settlement in minor units, the
`EXCHANGE` rounding account, derived balances and the steps in each `pm-eod`
run.


## Working with the tables

- **Tooltips.** Every column header and tile explains itself: hover a label
  with a dotted underline.
- **Sorting.** Click a header marked ↕ to sort by it; click again for the
  other direction. Trade lists cannot be sorted: the server pages them newest
  first.
- **Pages.** A table of more than 10 rows has a pager underneath, with 10,
  30, 50, 100 or all rows per page. The selected page size is shared by all
  tables and remembered. In a trade list, *of 200+* means more rows can be
  fetched by paging forward.
- **Symbol, Gateway and Account filters** list known values as you type;
  pick one with the arrow keys and Enter, or click it. An unlisted value
  still filters; empty means all. **Apply** (or Enter) applies the filters.
- **Times** are on the exchange's clock — the venue's session timezone,
  the same zone your trading days are in — with the date and the zone, e.g.
  `2026-11-26 09:00:01 CET`. If the exchange does not tell the GUI its
  timezone, times are shown in UTC and say so.


## Explain mode: where each number comes from

The **Explain** button in the top bar is on when you first log in, and the
GUI remembers your choice. It adds, beside the tables, how each figure is
made. Switch it off for the plain tables and to stop the additional
Explain-mode requests.

- **Under every tile**, its explanation in words.
- **My Positions.** The arrow at the start of a row opens a card that writes
  out the row's unrealized P&L with its own numbers — *Long 110 at average
  187.3333, mark 188.00: (188.00 − 187.3333) × 110 = 73.33 gain* — draws the
  average cost and the mark on a price line, and splits the total into
  realized and unrealized. **Show how this position was built** replays the
  position's latest trading day fill by fill: a small chart of the position
  and of the fill prices against the average cost, and a table of the fills.
  Select a fill to have it written out — *Sold 40 of a 150 long at 188.00:
  realized (188.00 − 187.3333) × 40 = 26.67 gain; average cost unchanged,
  now 110 long.* The replay is made by the clearing server with
  `pm-clearing`'s own rules, so it ends exactly where your position is; if
  it ever does not, a red warning shows both values — report it.

  ![AAPL's position replay, with the selected sale reducing the long position from 150 to 110.](../../../assets/clearing-gui/position-replay.png)

  *The selected 40-share sale realizes 26.67; the replay ends at the stored 110-share position.*

- **My Trades.** The arrow on a trade follows it: when the exchange matched
  it, when clearing received it, what it did to your position, your day's
  row, and `pm-eod`'s settlement of that day (or *not settled yet*).
- **Daily & Close History.** *Money in and out by day*: what you bought
  (money out) and sold (money in) each day, and the net left to pay or
  receive. The arrow on a daily row replays that day.
- **EOD Settlement.** *Netting*: on the latest trading day, what you bought
  and sold and the one amount your trades net to — *you receive 6,976.90*. That
  is cash, buys set against sells. It is **not** your settlement, which moves
  the day's change in P&L; the two are on the same screen to tell them apart.
- **ADMIN Overview.** Venue-wide *Netting* and *Who traded with whom*, a
  buyer × seller grid for up to 20 gateways, with the rest grouped as
  *others*, and a pair list.
- **ADMIN Participants.** *Gains and losses add up to zero* shows each
  gateway's total P&L and their sum.
- **ADMIN Symbols.** *Longs against shorts* separates each symbol's long and
  short quantities and holders.

The ADMIN participant drawer uses the same position, trade, history and
settlement explanations. Each picture has its numbers in a table. The
gateway computes a position replay with `pm-clearing`'s own position code,
from the previous day's stored row through the day's raw trades, and checks
it against the stored daily row and position. Days whose raw trades have
been pruned cannot be replayed or followed.

For operators tracing the extra requests, the position and history replays
use `/clearing/position-replay`; a trade timeline also uses
`/clearing/settlements`. Netting uses `/clearing/netting` (with a gateway
filter in the drawer), and the Overview grid uses `/clearing/flows`. The
participant P&L and long/short pictures use the existing participants and
symbols responses.

Whatever the setting, a position says *long*, *short* or *flat* beside its
quantity, a P&L says *gain* or *loss* beside its amount, and an empty table
says what would fill it and which chapter explains it.


## Reading the numbers

**Ticks and decimals.** Clearing stores money in ticks of each symbol's
precision: 18 750 ticks of a 2-decimal symbol is 187.50, while 10 862 ticks
of a 4-decimal symbol is 1.0862. Every cell is converted with its own row's
precision, so a 4-decimal symbol shows 4 decimals. Totals across symbols —
such as the cumulative P&L of each close in Daily & Close History — are added
up only after that conversion.

**Settlement amounts are a different unit.** They are whole cents of the
display currency (minor units), always shown with 2 decimals, and exact.

**Lag.** `pm-clearing` writes fills in batches — every 100 trades, or every
5 seconds. A fill can take up to 5 seconds to appear; the freshness line
tells you when the shown data was committed.

**Retention.** Raw trades are kept for a retention window (90 days by
default, unless the operator changes it). My Trades states the oldest day
still held. Daily activity aggregates remain after raw trades are pruned,
but close snapshots use the same retention window (the newest close is
always kept). Older close points disappear, and Explain replay cannot
reconstruct a day whose raw trades are gone.

**Empty is zero; an error says so.** An empty table means there really is
nothing to show — you have not traded, or nothing matches the filter. When a
request fails, the screen says why instead: a refused request, the clearing
or EOD ledger being unavailable (`CLEARING_DB`, `EOD_DB`), a reply the GUI
does not understand (an API contract error — the GUI and gateway versions
differ), or the API gateway not answering. The top bar's *API connected* /
*API unreachable* shows the last request's outcome.


## EOD settlement and the derived balance

When `pm-eod` runs after a session closes, it settles the day: for every gateway it
takes the change in cumulative P&L between the previous close and this one,
and records it as that day's **settlement amount**. A positive amount means
the exchange owes you; a negative one, that you owe the exchange. The
amounts of a day add up to zero across all gateways (any rounding cent goes
to the exchange's own `EXCHANGE` account, which only an ADMIN sees).

Your **derived balance** is your opening balance (from the exchange's
roster) plus every settlement up to a date — *Balance as of* picks the date.
It is computed when you ask; it is not an account balance stored anywhere.

Neither is margin, collateral or a completed payment. A day's settlement
exists only after `pm-eod` has settled it; before the first run, the derived
balance is the opening balance. Today's P&L on My Positions is not a
settlement. See [Your End-of-Day Statement](../part-5-positions-and-results/020-your-end-of-day-statement.md).


## When something looks wrong

| You see | Meaning | What to do |
|---|---|---|
| *Invalid API key.* | The gateway does not know the key | Check the key with your instructor or operator |
| *This is a read-only key* | The key has no gateway | Use your trading gateway's key |
| *Not permitted (SCOPE_DENIED)* | You asked for another gateway's data | Nothing to fix: you can see only your own |
| *CLEARING_DB: … unavailable* | The API gateway cannot read the clearing ledger | Tell the operator; `pm-clearing` may not be deployed |
| *EOD_DB: … unavailable* | The settlement ledger cannot be read | Settlement screens only; tell the operator |
| *No settlements* | `pm-eod` has not settled a day in that range | Wait for the end of day |
| *No EOD run yet* | The exchange is new: `pm-eod` has not run here, so each balance is its opening balance | Wait for the first end of day |
| *API unreachable* | The API gateway does not answer | Tell the operator; `pm-api-gwy` may be down |
| A fill is missing | It may not be committed yet | Wait 5 seconds |
| *The replay ends at …, but clearing's daily row holds …: report this.* | Clearing's replay of the day disagrees with its own stored row: a ledger fault | Tell the operator, with the symbol and the date |

### Operator diagnostics

| The GUI says | Cause | Check |
|---|---|---|
| *Cannot reach the API gateway* / top bar *API unreachable* | `pm-api-gwy` down, or the proxy target wrong | `API_PROXY_TARGET`; `curl http://<gateway>:8080/api/v1/healthz` |
| *Gateway reached, but the engine did not answer* (login) | `pm-engine` not running | `pm-opctl-cli status` |
| `CLEARING_DB: … unavailable: not found` | `clearing_db` points at no file | the gateway's `clearing_db`; `pm-clearing-cli health --extended` |
| `CLEARING_DB: … database is locked` | a read waited out a long write | usually transient; retry |
| `EOD_DB: … unavailable` | unreadable `eod.db` or malformed roster | `pm-eod status`; the gateway log names the roster line. A missing `eod.db` before the first run is *No EOD run yet*, not an error |
| Health: *pm-clearing process: not answering* | `pm-clearing` stopped, or the health address differs | `pm-clearing-cli health` from the gateway's host |
| *API contract error* | GUI and gateway versions differ | deploy matching versions |
| Feed gap alert | trades may have been lost between engine and clearing | reconcile the day; compare with the audit trail |
| *No new clearing write for at least N s* | no trades during continuous trading, or `pm-clearing` not writing | Health's process line; `pm-clearing-cli health` |
| *The last EOD run … ended failed* | `pm-eod` failed for that day | EOD Settlement's run steps; `pm-eod status` |
| *Trading day … is closed but not settled* | `pm-eod` has not run yet for the day | normal just after close; otherwise check the scheduler and `pm-eod` |
| Times end in *UTC*; phase *unknown* | `GET /api/v1/session` failed: the engine did not answer | `pm-opctl-cli status` |
| *The replay ends at …, but clearing's daily row holds …* | the stored position disagrees with a replay of its own trades | rebuild into a new file and compare: `pm-clearing-cli rebuild --from-audit DATA_DIR --output NEW.db` |

The gateway logs every unreadable store as a WARNING (`clearing: cannot read
…`), with an explanation in the log ledger (`pm-log-cli explain`).

## Deployment and architecture

The source lives in `web-apps/clearing-gui/`; it is served on port **8096**.
The browser sends `/api` requests to the GUI's static server, which proxies
them to `pm-api-gwy`. The gateway opens `clearing.db` and `eod.db` read-only
and enforces access; no database path, bus address or health socket reaches
the browser. Besides `/api/v1/clearing`, the GUI uses `/api/v1/status`,
`/api/v1/session`, `/api/v1/reference/symbols` and `/api/v1/symbols`.

```text
browser ──/api──▶ pm-clearing-ui-serve (8096) ──▶ pm-api-gwy (8080)
                                                     ├─ clearing.db (read-only) ◀─ pm-clearing
                                                     ├─ eod.db + roster (read-only) ◀─ pm-eod
                                                     └─ pm-clearing health ping (ADMIN health only)
```

## What must be running

| Screen | Needs |
|---|---|
| Everything | `pm-api-gwy` (the `desk` instance in the shipped stack) and `pm-engine` to confirm each key and its role |
| Positions, trades, history, events, sessions, reconciliation, overview | `clearing_db` in the gateway's `api_gateways` block pointing at the file `pm-clearing` writes (default `data/clearing.db`) |
| EOD Settlement, balances | `eod_db` pointing at `pm-eod`'s ledger (default `data/eod.db`); opening balances from `ref_data/roster.yaml` beside it |
| Health's process line | `pm-clearing` on the host the gateway reaches as `EDUMATCHER_ENGINE_HOST`, health port `EDUMATCHER_CLEARING_HEALTH_PORT` (5563); the same check as `pm-clearing-cli health` |
| My Quote Obligations | The engine's resolved symbol settings (`GET /api/v1/symbols`) |
| Venue-clock times and Overview's session phase | `pm-engine` answering `GET /api/v1/session`; otherwise times are labelled UTC and the phase is *unknown* |
| Symbol filter lists | `GET /api/v1/reference/symbols` (any key) |

See [API Gateway](../../operator-gateways-and-recovery/part-1-gateways/050-api-gateway.md)
for the routes, database settings and access rules.

## Starting it

The source-built and released compose stacks run `edumatcher-clearing-gui`
beside the other GUIs, published on `CLEARING_GUI_PORT` (8096 by default) and
proxying to the `desk` gateway. `./edumatcher.sh urls` and `make up-all`
list it.

To run it alone in a container:

```bash
cd web-apps/clearing-gui
API_PROXY_TARGET=http://host.containers.internal:8080 make up   # Podman
make up                                                          # Docker Desktop
```

Without a container (Node.js 22 or newer):

```bash
cd web-apps/clearing-gui
make install && make build
API_PROXY_TARGET=http://localhost:8080 make serve    # production build on :8096
make dev                                             # Vite on :8196, /api → localhost:8080
```

| Variable | Default | Meaning |
|---|---|---|
| `API_PROXY_TARGET` | unset (compose: `http://host.docker.internal:8080`) | Where `/api/*` goes. Unset: `/api/*` answers 503 with an explanation |
| `HOST` / `PORT` | `0.0.0.0` / `8096` | The static server's listener |
| `STATIC_DIR` | `apps/web/dist` | The built application |
| `CLEARING_GUI_PORT` | `8096` | Host port the container is published on |

## Load on the exchange

The GUI is designed to stay cheap when left open:

- Current state — positions, participants, overview summary and the five
  largest positions — refreshes every 5 seconds, matching the clearing flush.
- Health refreshes every 30 seconds, pinging `pm-clearing` once per call;
  while Overview is open, the session phase also refreshes at that cadence.
- The venue's timezone and symbol suggestions are fetched once per login;
  gateway and account suggestions use cached participant and balance reads.
- With Explain on, while Overview or a Settlement screen is open, the
  latest day's netting and (on Overview) who traded with whom refresh every
  30 seconds. Position replays and a trade's settlements are requested when
  opened and then cached.
- Trades, history, events and settlement are requested when a screen or
  filter asks. Daily and close history is also revalidated when a position's
  clearing write changes; reconciliation runs only on **Run**, never
  automatically.
- Lists are bounded (`limit`, at most 5,000 rows); trade audit pages fetch
  200 rows at a time by cursor.

Measured with `tools/clearing_api_bench.py` on a 180,000-trade ledger
(90 days, 40 gateways, 20 symbols), in-process through the real gateway app:

| Request | Cadence | p50 | Response |
|---|---|---:|---:|
| Overview summary | 5 s | 3 ms | 0.3 kB |
| Participants | 5 s | 4 ms | 7 kB |
| One gateway's positions | 5 s | 4 ms | 10 kB |
| Health (bench: silent process and 50 ms ping bound; live: at most 0.5 s ping bound) | 30 s | 52 ms | 0.3 kB |
| A trade page (200 rows, venue or one gateway) | on demand | 10–12 ms | 75 kB |
| One gateway's daily rows (1,000) | on demand | 19–45 ms | 585 kB |
| Symbol activity, 90 days | on demand | 93 ms | 5 kB |
| Reconciliation, 7 days / 90 days | on Run | 0.12 s / 1.2 s | — |
| Netting, venue / one gateway (Explain) | 30 s | 9 ms / 3 ms | 5 kB / 0.3 kB |
| Who traded with whom (Explain, ADMIN) | 30 s | 19 ms | 89 kB |
| A position replay (one gateway, symbol and day) | on demand | 4 ms | 3 kB |

On a busier day — 100,000 trades, 40 gateways — venue netting and who traded
with whom take about 0.1 s each (130 kB for the latter, which grows with the
number of buyer/seller pairs); a gateway's netting takes 7 ms, and a replay
of 250 fills 16 ms. Only an ADMIN Overview with Explain on polls the two
venue-wide requests; switching Explain off stops them.

## What it leaves out

Release 1.0 shows only what the system records. There is no margin,
collateral, equity, buying power, credit limit, intraday P&L history, client
(sub-)account or market-maker presence/compliance figure, and no way to
change anything. The long and short totals per symbol in Explain mode are a
sum of stored positions, not an independently calculated open-interest
measure. The design and conditions for these features are in
`docs-design/EduMatcher-Clearing-GUI.md` §10 and §13.
