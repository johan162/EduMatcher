# 300-Symbol Simulation Setup

The long-running simulated market of the
[AI Traders and Market Simulation](../../../books/ai-traders/00-front/010-how-to-use-this-book.md)
book, and the default of the `edumatcher-ai-sim` container image.

- Symbols: 300 (the 150 `s150` tickers plus 150 more)
- Participants: `TRADER01`–`TRADER10` (people), `OPS01` (instructor), `MON01` (the admin monitor feed's own API gateway instance `monitor` on port 8082, logged in to with `OPS01`'s key), `MM01` (the market-maker bot), and AI traders `AI001`–`AI100`
- `swarm.yaml`: the default 100 AI traders, each trading 30 symbols (about 10 agents per symbol), with a configured budget of 156 order actions a second
- The `s300-sim` example is the 100-trader default (`engine_config.yaml`, `swarm.yaml`); `s300-sim-150` through `s300-sim-300` select the other sizes in steps of 50, with matching `engine_config-N.yaml` and `swarm-N.yaml` files. Larger counts in the historical soak results below are no longer selectable.
- `market_sim.yaml`: the market model (hidden true values) with generated news and rumours on
- `companies.db`: made-up company profiles for all 300 tickers, matching their sectors and industries, plus 100 Swedish and Nordic companies whose tickers the simulation does not trade; query with `pm-compdb-cli --db companies.db list`, rebuild with `pm-compdb-cli --db companies.db init --force` (the source is `src/edumatcher/compdb/companies/*.yaml`)
- Sessions: enabled, the same 09:00–16:05 schedule on weekdays and weekends, Sweden's calendar and time zone; collars off; market-maker obligations enforced
- Seeded market-maker quotes on every symbol
- Outstanding shares: each symbol's `companies.db` market cap divided by its seeded price, so price × shares starts at the company's market cap
- Index `EDU50`: the 50 largest companies by `companies.db` market cap, cap-weighted, base value 1000 (`NVDA`, `AAPL`, `MSFT`, … `BX`); about 47% technology, the ten largest about 64%. TapeDeck shows it in the Index view (the container sets `INDEX_IDS=EDU50`)
- Market-data gateway: `max_symbols_per_client: 300`
- Run it: `pm-config-deploy --example s300-sim`, then `pm-opctl-cli start ai-sim`
- Regenerate: `./mkrefdata.sh [--seed INTEGER]` (this file was generated with `--seed 844021561`)

## Trader-count capacity soak (2026-12-02/03)

Each size ran in the 0.86.2 container image for seven wall-clock hours at
`EM_SPEED=24`. Rates are AI-only order intake (`engine.orders_in`) or combined
order/cancel/amend actions, averaged over non-zero one-minute buckets; peaks
are the largest one-minute bucket. CPU and RSS sum the profile processes.
Disk values are decimal GB.

| AI traders | Budget / opening target (orders/s) | Orders/s avg / peak | Actions/s avg / peak¹ | CPU % avg / peak | RSS GiB avg / peak² | Data GB peak / final |
|---:|---:|---:|---:|---:|---:|---:|
| 100 | 156 / 326 | 111.78 / 482.23 | 164.11 / 662.25 | 91.77 / 331.3 | 2.31 / 2.76 | 7.85 / 3.78 |
| 300 | 400 / 836 | 307.21 / 1,093.12 | 435.23 / 1,454.93 | 150.83 / 412.4 | 4.21 / 4.95 | 17.87 / 17.87 |
| 500 | 400 / 836 | 323.94 / 1,771.18 | 457.47 / 2,359.52 | 164.61 / 453.7 | 4.38 / 5.05 | 18.66 / 18.66 |

Approximate peak data-directory growth normalized over the seven simulated trading days was
1.09 GB/day at 100 traders, 2.55 GB/day at 300, and 2.66 GB/day at 500. This uses the first
periodic size sample as the baseline and the larger of the periodic high-water mark or post-stop
size; the 100-trader figure includes its midnight archive and is not a linear growth or retention
estimate.

| AI traders | Rejected logons | Forensics FAIL / skipped³ | Missing audit messages | Stats trade-ID gaps (missing) | Stats publisher-sequence gaps (missing) |
|---:|---:|---:|---:|---:|---:|
| 100 | 0 | 4 / 3 | 0 | 0 | 0 |
| 300 | 0 | 21 / 3 | 0 | 90,235 | 521,744 |
| 500 | 0 | 25 / 6 | 106 | 158,126 | 909,140 |

¹ Combined order/cancel/amend actions are not order throughput and are not compared with the
orders/s budget. ² Summed per-process RSS can count shared pages more than once. ³ The default
forensics run skips slow checks E5-E7; at 500 traders, incomplete audit data also skipped E1, E2
and E4. Stats publisher-sequence and trade-ID gaps are separate counters and can overlap.

The average order-only rate stayed below each configured budget, but the peak one-minute rate
exceeded the 400 orders/s cap at all three sizes (and exceeded each opening target). The 300- and
500-trader runs also had substantial stats feed gaps and forensic failures; the 500-trader run
had 106 missing audit messages. The 100-trader run had no stats feed or audit-sequence gaps, but
four forensic checks failed. These results do not validate peak capacity or data integrity at any
size; treat the configured counts and budgets as configuration, not a capacity guarantee.

The seven simulated trading days elapsed in about seven wall-clock hours; stored trade and audit
timestamps do not accelerate with `EM_SPEED`, so seven-day retention expiry was not exercised.
The 100-trader run crossed local midnight and compressed 5.8 GB of audit parts to 438.8 MB. The
300- and 500-trader runs did not cross midnight. This tests archive compression, not the configured
retention period.

### Rerun with a larger publisher buffer (2026-12-03/04)

The three seven-hour runs were repeated at `EM_SPEED=24` with the publisher send high-water mark
raised to at least 20,000 messages; audit's receive high-water mark was 200,000. The requested
100, 300 and 500 agents started, and all profile health checks passed at the end of each run.
Rates use the same AI-only, non-zero one-minute buckets as above.

| AI traders | Orders/s avg / peak | Actions/s avg / peak | Container CPU % avg / peak¹ | Container RSS GiB avg / peak¹ | Engine CPU % avg / peak² | Engine RSS MiB avg / peak² | Data GB peak / final |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 100 | 116.62 / 431.12 | 171.59 / 586.33 | 121.96 / 364.2 | 2.31 / 2.79 | 11.03 / 105.4 | 103.83 / 112.66 | 7.80 / 3.55 |
| 300 | 305.49 / 1,484.62 | 432.67 / 1,991.97 | 190.73 / 518.2 | 4.21 / 4.99 | 21.60 / 149.8 | 187.51 / 223.45 | 18.13 / 18.11 |
| 500 | 343.90 / 1,554.20 | 485.46 / 2,031.18 | 201.85 / 520.3 | 4.59 / 5.26 | 24.18 / 152.7 | 207.44 / 248.75 | 18.61 / 18.59 |

| AI traders | Rejected logons | Forensics FAIL / skipped³ | Missing audit messages | Stats trade-ID gaps (missing) | Stats publisher-sequence gaps (missing) |
|---:|---:|---:|---:|---:|---:|
| 100 | 0 | 5 / 3 | 0 | 0 | 0 |
| 300 | 0 | 20 / 3 | 0 | 81,617 | 482,529 |
| 500 | 0 | 20 / 3 | 0 | 144,317 | 828,159 |

¹ Sum across container processes, sampled once a minute. CPU is the sum of `ps` lifetime CPU
percentages, not instantaneous utilization; RSS may count shared pages more than once.
² Engine monitor metrics: average of one-minute averages and maximum individual sample.
³ The rerun used `pm-sim-forensics` 0.86.2; the initial reports identified their tool as 0.86.1,
so failure counts are not a controlled comparison. Skipped checks were the optional slow E5–E7.
Stats publisher-sequence and trade-ID gaps can overlap.

The audit check found no missing messages at any size, compared with 106 at 500 traders in the
initial soak. One successful rerun does not guarantee loss-free delivery. Substantial stats-feed
gaps and forensic failures remain at 300 and 500 traders, and every size again exceeded 400
orders/s in a one-minute bucket. Peak capacity and integrity therefore remain unvalidated.

Peak data growth from an initially empty directory was approximately 1.11, 2.59 and 2.66 GB per
simulated day at 100, 300 and 500 traders respectively. These are footprint high-water marks,
not retention estimates. The 100-trader run crossed midnight and archived approximately 6.21 GB
of audit parts into 459 MB; the other runs did not cross midnight. As before, accelerated time
did not exercise wall-clock retention expiry.

### 300 traders after the stats-ingest fix (2026-12-04/05)

`pm-stats` now commits each drained batch of up to 1,000 messages in one transaction, and its
subscriber buffer holds 300,000 messages. A seven-hour 300-trader run at `EM_SPEED=24` then
recorded **no stats feed gaps, no dropped stats records and no missed audit messages**, and all
profile health checks passed at the end.

- **Forensics:** 13 FAIL / 37 PASS. Every check that compares stats with clearing passed. The
  remaining failures are engine/forensic-model findings and two midnight-boundary artefacts.
- **Stats backlog:** the stats subscriber fell up to 19 s behind at the busiest opening, about
  94,000 queued messages.
- **CPU:** the engine's main thread reached 90% of one core at the opens.

**300 AI traders is the largest supported size.** Sizes above 300 can be configured but are not
supported: at 500 the engine and the stats recorder each saturate a core at the open. Details are
in `docs-design/EduMatcher-WP5-Soak-Findings-and-Actions.md` §6.
