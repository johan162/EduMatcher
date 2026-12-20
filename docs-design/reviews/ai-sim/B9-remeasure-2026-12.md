# B9: re-measurement of the AI Traders book's numbers, 2026-12-17

The numbers in *AI Traders and Market Simulation* (price/value gap, the
tuning recipes, the gap at higher speeds, disk growth) were measured in
October 2026 (B1, B7) with a swarm budget of 80. The shipped `s300-sim`
budget is now 156 and several profile settings changed, so every number was
measured again.

## Set-up

- Release 0.92.0 from PyPI (pipx), the repository's
  `deployment/docker/entrypoint.sh` as the container runs it, `EM_CONFIG=s300-sim`,
  `EM_PROFILE=ai-sim`, `EM_RESTART_DEAD=1`, a fresh data directory per run.
- The shipped defaults: budget 156, symmetric market maker anchored at 0.3,
  `market_sim.yaml` news rates 20 / 0.6 / 0.4.
- The exchange pinned to two CPU cores (`taskset -c 2,3`), the observer to a
  third, on a 36-core Fedora host with nothing else heavy running.
- Harness: `harness/2026-12/` (adapted from `harness/`): `recipes.py` builds
  each run, `simwatch2.py` samples once a minute (every 10 s for
  `speed600s`), `summ.py` averages the continuous-trading samples after the
  first four, as B1 did.
- Real-speed runs start at simulated 09:28 (opening auction) and are observed
  for 16 minutes, about 9 steady minutes of continuous trading. Runs at
  `EM_SPEED=24` start at 08:58 and cover one trading day; `speed600s` covers
  about eight trading days.
- Every run was done once. Treat differences of about a tenth of a
  percentage point in the RMS gap as noise.

## Results

Gap = RMS of ln(mid / value) over the 300 symbols. One-minute move = RMS of
the one-minute change of ln(mid).

| Run | Change | RMS gap | Median \|gap\| | > 2 % (avg / max) | 1-min move | Median spread | Trades/min | Symbols in 5 min | CPU (cores) |
|---|---|---|---|---|---|---|---|---|---|
| default | none | 0.66 % | 0.05 % | 6.4 / 11 | 0.59 % | 0.066 % | 7,550 | 300, 299 | 1.2 |
| calm | vol × 0.5, no jumps, no news, budget 30 | 0.14 % | 0.03 % | 0.2 / 1 | 0.19 % | 0.098 % | 980 | 293, 293 | 0.57 |
| wild | vol × 2, jump_rate 0.2, trend 20, scalper 15, taker 8 | 0.83 % | 0.07 % | 11.9 / 17 | 0.73 % | 0.078 % | 7,220 | 300, 300 | 1.2 |
| inefficient | value 5, institutional 2, no MM | 1.72 % | 0.52 % | 41.9 / 55 | 0.88 % | 0.087 % | 7,360 | 298, 297 | 1.2 |
| efficient | value 40, institutional 15, anchor 0.5 | 0.64 % | 0.05 % | 7.0 / 10 | 0.62 % | 0.075 % | 7,310 | 300, 300 | 1.2 |
| auction | auction-player 20 | 0.74 % | 0.06 % | 10 / 12 | 0.67 % | 0.066 % | 7,520 | 300, 299 | 1.2 |
| thin100 | per_agent 5, MM qty 100 | 0.35 % | 0.06 % | 1.1 / 3 | 0.51 % | 0.088 % | 3,800 | 267, 275 | 0.97 |
| anchor0 | MM `--anchor-sim 0` | 1.39 % | 0.54 % | 24.2 / 28 | 0.93 % | 0.102 % | 7,320 | 298, 295 | 1.2 |
| speed24 | `EM_SPEED=24`, one day | 0.41 % | 0.10 % | 2.0 / 4 | 0.70 % | 0.099 % | 2,750 | 300, 300 | 0.88 |
| newsday24 | rate_symbol 60, rate_sector 3, news-trader 15 | 0.58 % | 0.11 % | 2.6 / 6 | 0.83 % | 0.094 % | 2,820 | 299, 300 | 0.88 |
| rumourmill24 | rumour_share 0.7, rumour_confirm 0.5, no MM | 1.10 % | 0.68 % | 18.2 / 25 | 0.94 % | 0.095 % | 2,240 | 296, 297 | 0.73 |
| nomm24 | no MM | 1.28 % | 0.69 % | 22.9 / 28 | 1.00 % | 0.095 % | 2,260 | 294, 296 | 0.73 |
| speed600s | `EM_SPEED=600`, 10 s samples | 0.80 % (0.51 to 1.55) | 0.34 % | 9.2 / 34 | n/a | 0.124 % | 610 | varies | 1.06 |

Opening auction (trades with `match_type = OPENING_AUCTION` in `stats.db`):
default 281 symbols crossed, 19,943 shares; auction recipe 296 symbols,
25,456 shares (+28 %).

Headlines published (new headlines, not resolutions; `market_sim_news.db`):
speed24 17 in the day (5 rumours); newsday24 54 (20 rumours, 1 sector);
rumourmill24 17 (10 rumours); speed600s about 170 symbol, 5 sector and 3
market headlines in about eight trading days.

Disk at real speed (default run): the data directory grew 88 MB a minute of
continuous trading. By file, from the end state and `dbstat`: audit trail
about 75 MB/min; `stats.db` order events and their two indexes about
13 MB/min, trades and their indexes about 3.5 MB/min; `clearing.db` about
4 MB/min.

## Findings

1. **The thin-market recipe in the book was invalid.** `--qty 50` is below
   `s300-sim`'s `mm_min_qty` obligation of 100; `pm-mm-bot` refuses every
   symbol and exits ("--qty 50 is below the mm_min_qty obligation 100"), and
   the container restarts it once a minute. The book now uses `--qty 100`.
2. **Product defect, fixed (2026-12-17, uncommitted).** In that `thin` run
   the swarm made decisions for 16 minutes but submitted no order at all
   (`submitted=0` for every agent). Cause: `pm-mm-bot` logged on as `MM01`,
   failed its startup checks and disconnected, and `MM01`'s
   `CANCEL_QUOTES_ONLY` removed the engine's seed quotes before anything
   traded. On a fresh data directory the engine has no previous close, so
   the symbols reply carries no `prev_close` and book snapshots no
   `last_price`. `SymbolState.reference()` (mid, last trade, best bid, best
   ask, indicative, prev_close) then returned None for every symbol, and
   every strategy dropped its decision. The engine does send the
   configuration's `last_buy_price` / `last_sell_price` in every book
   snapshot; the trader ignored them. It hit any swarm started on a fresh
   exchange whose books are empty: a `-nomm` configuration, or a market
   maker that fails at the first start. Per_agent 5 was a coincidence: with
   30 symbols and no market-maker process the seed quotes stayed in the
   books.

   Fix: `MarketState.on_book` keeps the book's last buy and sell prices
   (their midpoint) as `SymbolState.config_ref`, and `reference()` falls
   back to it after `prev_close`. Tests:
   `test_ai_trader_market_state.py` (`test_empty_book_on_a_fresh_exchange_uses_the_configured_prices`,
   `test_one_configured_price_is_enough`, `test_prev_close_wins_over_the_configured_prices`)
   and `test_ai_trader_strategies.py`
   (`test_noise_trades_an_empty_book_with_a_configured_price`), all failing
   before the fix. Rerun of the same scenario from the source tree
   (`results/thin-fixed.watch.jsonl`, market maker failing and restarted 15
   times): about 690 trades a minute, 112 to 122 symbols traded in any five
   minutes, against none before. Full suite: 17,754 passed.

3. **News rates in the book were the model's built-in defaults** (6, 0.5,
   0.3), not the `s300-sim` values (20, 0.6, 0.4). Fixed.
4. **The gap is larger than the book said** (0.66 % against 0.29 % at real
   speed), measured over the first quarter hour of continuous trading, when
   the values move fastest. Over a whole day at `EM_SPEED=24` it is 0.41 %.
5. **Several recipe conclusions changed**: no market maker no longer narrows
   the median spread (0.095 % against 0.099 %); extra rumours without a
   market maker made no measurable difference; an un-anchored market maker
   is about as good as none (1.39 % against 1.28 %), not worse; the gap at
   `EM_SPEED=600` is 0.8 %, not 3.5 %.
6. **Disk is much larger than the book said**: about 35 GB a trading day at
   real speed before compression, about 35 GB settled after a week and about
   65 GB on a weekday evening, against "2 GB for 30 days".
