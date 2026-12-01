# Capstone Scenario

## Objective

Run a complete exchange session that combines configuration, market making,
trading, risk controls, clearing, market data, persistence, and reporting.

 


!!! abstract "Background reading"
    - [Running the Exchange](../operator-setup/part-3-run/010-running-the-exchange.md)
    - [Processes, Environment and Ports](../reference-manual/part-1-command-line/010-processes-environment-and-ports.md)

## Prerequisites

- Chapters 01–16 completed.
- Ability to run multiple terminals/processes simultaneously.

 

## Scenario

You are running a classroom exchange with three symbols (`AAPL`, `MSFT`, `TSLA`),
two human traders, three AI traders, one admin/operator, one market maker per
symbol and a spare manual market maker. Your goal is to open the market,
provide liquidity, generate trades, trigger a risk event, inspect
P&L/statistics, and verify persistence.

This chapter rebuilds the configuration from scratch rather than continuing
from Chapter 16's. That is deliberate — an operator should be able to stand a
venue up from nothing — but it means Exercise 1 re-declares every gateway the
earlier chapters introduced, so nothing you learned to use disappears.

 

## Exercise 1: Generate a Fresh Config

!!! warning "`--force` overwrites the configuration you have been building"
    This command replaces `engine_config.yaml` outright. Everything you added
    by hand in earlier chapters — `TRADER03` from Chapter 10, the collars,
    circuit breaker and risk levels from Chapter 11 — is gone unless the
    command below re-creates it.

    Back it up first so you can compare, or return to it afterwards:

    ```bash
    cp engine_config.yaml engine_config.pre-capstone.yaml
    ```

The command below deliberately re-declares **every** gateway the earlier
chapters introduced, so the capstone exercises a complete venue rather than a
subset:

```bash
pm-config-gen \
  --symbols AAPL MSFT TSLA \
  --participants TRADER01:TRADER TRADER02:TRADER GW_ADMIN:ADMIN ADMIN_CLI:ADMIN \
             MM_AAPL_01:MARKET_MAKER MM_MSFT_01:MARKET_MAKER MM_TSLA_01:MARKET_MAKER \
             MM_MANUAL_01:MARKET_MAKER \
             AI001:TRADER AI002:TRADER AI003:TRADER \
  --sessions-enabled \
  --static-band 0.10 \
  --dynamic-band 0.05 \
  --no-mm-seed-quotes \
  --output engine_config.yaml --force
```

`--no-mm-seed-quotes` is not optional decoration. Normally every symbol must
have a seeded market-maker quote once a `MARKET_MAKER` gateway exists (the
**M001** rule from Chapter 02); this flag records
`require_mm_seed_quotes: false` instead, so the venue starts with **empty
books** and your market makers open them by hand in Exercise 5 — the way a
venue is stood up from nothing. Seeding random prices with
`--seed-mm-mid-range` would not work here: the hand-typed quotes below assume
AAPL near 150, MSFT near 420 and TSLA near 250, and seeded prices elsewhere
would make the collars and circuit breakers reject them.

Open the file and confirm the symbol and gateway sections are present.

!!! note "The configuration is new, the data directory is not"
    The data directory still holds what earlier chapters left in it: resting
    GTC orders (such as chapter 16's bid at 145.00), same-day DAY orders and
    quote legs, and clearing history. They are restored when the engine
    starts, so the books would not be empty. Exercise 3 clears them first.
    See [Starting over](110-risk-controls.md#starting-over) for the complete
    reset matrix.

:material-checkbox-blank-outline: **Checkpoint:** config contains 3 symbols,
5 traders (`TRADER01`, `TRADER02`, `AI001`–`AI003`), 2 admins, and 4 market
makers, `require_mm_seed_quotes: false`, and no `market_maker_quotes`.

 

## Exercise 2: Verify and Deploy

A generated file is not a running configuration. Verify it, then install it —
this is the step that makes everything after it possible:

```bash
pm-cverifier engine_config.yaml       # expect: 0 ERRORS
pm-config-deploy engine_config.yaml
pm-config-deploy --show               # confirm where it landed
```

Warnings and advisories are fine here; errors are not. Expect the warning
`C001` (no reference prices): the books have no price until the market makers
quote. The engine arms a symbol's static collar only when it starts with a
reference price (from the configuration, or from the previous run's
`book_stats.json`), so here the collars take effect from the *next* engine
start after the first trades, not from the first trades. If `pm-cverifier`
reports an error, fix it before deploying — a refused deploy leaves the
*previous* configuration running, which is the confusing case where the
exchange starts but has the wrong gateways.

:material-checkbox-blank-outline: **Checkpoint:** `pm-cverifier` reports 0
errors and `pm-config-deploy` completes.

 

## Exercise 3: Start the Exchange Stack

Stop every process still running from the earlier chapters, then empty the
data directory's working state — orders, prices, statistics and clearing —
so the venue really starts from nothing:

```bash
pm-opctl-cli clear --state --yes
```

Then start the stack, one program per terminal:

```bash
pm-engine --verbose
pm-stats
pm-clearing
pm-audit --terminal
pm-viewer --symbol AAPL
pm-alf-gwy -v
```

`pm-alf-gwy` is the TCP gateway that `pm-ai-trader` logs on through in Exercise 6
(Chapter 14); without it the AI traders report `cannot reach ALF gateway`.

`pm-scheduler` is left out on purpose: you will drive the trading day by hand
from the operator console, as in Chapter 06, so the capstone works at any
time of day.

:material-checkbox-blank-outline: **Checkpoint:** every process starts cleanly and connects.

 

## Exercise 4: Connect Gateways

Open gateway terminals:

```bash
pm-alf-console --id TRADER01
pm-alf-console --id TRADER02
pm-admin        --id GW_ADMIN          # the operator console — a different program
pm-alf-console --id MM_AAPL_01
pm-alf-console --id MM_MSFT_01
pm-alf-console --id MM_TSLA_01
```

`MM_MANUAL_01` and `AI001`–`AI003` are configured but do not need a console of
their own yet: `MM_MANUAL_01` is there if you want to repeat Chapter 09's
manual quoting against this venue, and the AI gateways are driven by
`pm-ai-trader` in Exercise 6 rather than typed at.

Confirm the engine agrees with your configuration:

```
[GW_ADMIN|ADMIN]> GATEWAYS
```

All eleven should be listed, with the six above showing as connected.

:material-checkbox-blank-outline: **Checkpoint:** `GATEWAYS` lists all eleven
configured identities, and the six consoles you opened authenticate.

 

## Exercise 5: Open the Market and Provide Liquidity

Open the trading day from the operator console. You could stop in the opening
auction on the way; here, go straight to continuous trading:

```
[GW_ADMIN|ADMIN]> SESSION|STATE=PRE_OPEN
[GW_ADMIN|ADMIN]> SESSION|STATE=CONTINUOUS
```

Then let each market maker quote its symbol:

```
[MM_AAPL_01]> QUOTE|SYM=AAPL|BID=149.95|ASK=150.05|BID_QTY=500|ASK_QTY=500|TIF=DAY|QUOTE_ID=AAPL-CAP-001
[MM_MSFT_01]> QUOTE|SYM=MSFT|BID=419.90|ASK=420.10|BID_QTY=300|ASK_QTY=300|TIF=DAY|QUOTE_ID=MSFT-CAP-001
[MM_TSLA_01]> QUOTE|SYM=TSLA|BID=249.75|ASK=250.25|BID_QTY=200|ASK_QTY=200|TIF=DAY|QUOTE_ID=TSLA-CAP-001
```

Verify with `QLEGS|SHOW=ALL` on each MM gateway (trader console) and `BOOK|SYM=...` in the operator console.

:material-checkbox-blank-outline: **Checkpoint:** every symbol has a live two-sided market.

 

## Exercise 6: Generate Trades and Amendments

From `TRADER01`:

```
[TRADER01]> NEW|SYM=AAPL|SIDE=BUY|TYPE=MARKET|QTY=100
[TRADER01]> NEW|SYM=MSFT|SIDE=BUY|TYPE=LIMIT|QTY=100|PRICE=419.50|TIF=DAY
[TRADER01]> ORDERS
[TRADER01]> AMEND|ID=<msft_order_id>|PRICE=419.95|RTAG=CAP-AMD-001
```

The amendment improves TRADER01's bid to 419.95 — inside the market maker's
419.90 / 420.10 spread — so it is now the **best bid**. From `TRADER02`, sell
at that price; it trades with TRADER01, not with the market maker, whose bid
is lower:

```
[TRADER02]> NEW|SYM=MSFT|SIDE=SELL|TYPE=LIMIT|QTY=100|PRICE=419.95|TIF=DAY
```

Now add background flow, so the later P&L and statistics exercises have more
than a handful of hand-typed trades to work with. Start the three AI gateways
you configured in Exercise 1, each with a different preset, in their own
terminals:

```bash
pm-ai-trader --id AI001 --preset scalper  --duration 300
pm-ai-trader --id AI002 --preset contrarian    --duration 300
pm-ai-trader --id AI003 --preset noise-retail  --duration 300
```

`--duration 300` stops them after five minutes, which is long enough for the
rest of the capstone and short enough that you are not chasing runaway
processes later. They print nothing unless you add `-v`; check that they are
connected with `GATEWAYS` (`AI001`–`AI003` now show `YES`) and watch
`pm-viewer` — the book should get noticeably busier.

:material-checkbox-blank-outline: **Checkpoint:** you have at least one market
fill, one amended order, one cross-trader fill, and a visible stream of AI
trades in `pm-viewer` and `pm-audit`.

 

## Exercise 7: Trigger an Operator Action

From the admin gateway:

```
[GW_ADMIN|ADMIN]> HALT_SYM|SYM=TSLA
```

The reply, `HALTED  TSLA  <n> quote leg(s) cancelled`, shows that the halt
also pulled `MM_TSLA_01`'s quote. Send a market order for TSLA from a trader
gateway (`NEW|SYM=TSLA|SIDE=BUY|TYPE=MARKET|QTY=10`) and confirm it is
rejected (`code=INSTRUMENT_HALTED`); a limit order would be accepted and rest,
unmatched, until the resume. Then resume, and let the
market maker quote again — the halt did not leave it a quote to come back
to:

```
[GW_ADMIN|ADMIN]> RESUME_SYM|SYM=TSLA
[MM_TSLA_01]> QUOTE|SYM=TSLA|BID=249.75|ASK=250.25|BID_QTY=200|ASK_QTY=200|TIF=DAY|QUOTE_ID=TSLA-CAP-002
```

:material-checkbox-blank-outline: **Checkpoint:** symbol halt blocks trading and resume restores it.

 

## Exercise 8: Inspect P&L, Audit, and Stats

Check the observer terminals and run:

```bash
pm-stats-cli trades --symbol AAPL --limit 10
pm-stats-cli daily
```

(`trades` lists the day's trades oldest first, ten at a time; with the AI
traders running there are more, and the output ends with a notice giving the
`--after` cursor for the next page.)

(`daily` with no `--symbol` filter gives one OHLCV summary row per symbol —
see [15 — Statistics & Reporting](150-statistics-reporting.md) for the full
`pm-stats-cli` verb reference; there is no separate `summary` verb.)

Explain what each observer showed:

- `pm-clearing`: positions and P&L.
- `pm-audit`: raw event stream.
- `pm-stats-cli`: persisted trade/statistics view.
- `pm-viewer`: current book state.

:material-checkbox-blank-outline: **Checkpoint:** you can trace one trade through all observers.

 

## Exercise 9: Persistence Check

Place a GTC order, restart the engine, and confirm whether it restores:

```
[TRADER01]> NEW|SYM=AAPL|SIDE=BUY|TYPE=LIMIT|QTY=100|PRICE=140.00|TIF=GTC
```

Restart `pm-engine` (it comes back in `CLOSED`; reopen it with
`SESSION|STATE=PRE_OPEN` and `SESSION|STATE=CONTINUOUS` if you want to keep
trading), restart your consoles, then run:

```
[TRADER01]> ORDERS
```

:material-checkbox-blank-outline: **Checkpoint:** you can explain what persisted and what expired.

 

## Final Review Questions

Answer these without looking at earlier chapters:

1. Which process owns the order book?
2. Which commands create, amend, cancel, and inspect resting orders?
3. Why does a quote have both a `quote_id` and two child order IDs?
4. What is the difference between public market data and drop-copy?
5. Which order types never rest on the book?
6. What happens to DAY vs GTC orders at session close?
7. How do you halt and resume a single symbol?

:material-checkbox-blank-outline: **Checkpoint:** you can answer every question from memory or by using the other books.

Review map:

- Q1: [Architecture Overview](../architecture-and-development/part-1-architecture/010-architecture-overview.md)
- Q2: [ALF Console (pm-alf-console)](../participant-guide/part-2-orders/010-the-trader-console.md)
- Q3: [MM Quotes Concept](../participant-guide/part-3-market-making/010-market-maker-quotes.md)
- Q4: [Drop Copy](../protocols-and-clients/part-3-session-behaviour/060-drop-copy.md)
- Q5: [Order Types](../participant-guide/part-2-orders/020-order-types.md)
- Q6: [Time-in-Force & Session Lifecycle](../operator-market/part-1-open-the-market/030-sessions-and-scheduling.md)
- Q7: [Controlling the Exchange](../operator-setup/part-3-run/020-admin-console-and-commands.md)

 

## Further Reading

- [How an Exchange Works](../../how-exchange-works.md)
- [Operator's Guide — Running the Exchange](../operator-setup/part-3-run/010-running-the-exchange.md)
- [Architecture Overview](../architecture-and-development/part-1-architecture/010-architecture-overview.md)
- [Glossary](../reference-manual/90-backmatter/010-glossary.md)
- [Exchange Observer Processes](180-exchange-observer-processes.md)
- [Order Book Deep Dive](../architecture-and-development/part-2-inside-the-engine/010-order-book-deep-dive.md)

You have completed the capstone. Finish with
[18 — Exchange Observer Processes](180-exchange-observer-processes.md) to compare
the different live views of the exchange.
