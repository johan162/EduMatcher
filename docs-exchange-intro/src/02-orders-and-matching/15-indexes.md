# Indexes, The Market's Single Number


Every concept so far has been about a single instrument: one order, one book, one matching engine, one symbol's price. But participants, journalists, regulators, and pension trustees all ask a broader question every day: *how did the market do?* Answering that question with one number is the job of a **market index**.

> **Key idea:** An index is a number computed from a defined basket using a stated methodology. The index itself is a calculation, not a security you can buy; investors can get exposure through products such as ETFs and derivatives linked to it. Some contracts settle against an index value, while others use a separately defined settlement calculation.

## What an Index Is, and Why Exchanges Maintain Them

An index reduces hundreds or thousands of individual prices to one figure that rises and falls with the market it tracks. The S&P 500 summarises 500 large US companies; the FTSE 100 tracks the largest 100 on the London Stock Exchange; the DAX follows 40 major German firms; the Nikkei 225 covers Japan. When the news says "the market was up 1.2% today," it is quoting an index.

Exchanges and specialist index providers maintain indexes for several reasons:

- **A benchmark.** Investors measure their own performance against an index. A fund that returned 8% when its benchmark returned 12% underperformed, even though it made money.
- **A reference for products.** You cannot trade the index calculation directly, but you can trade *derivatives* linked to it, or ETFs that seek to track it. An ETF is a fund share with its own market price; it does not make the index itself tradable.
- **A risk-control reference.** As we will see, market-wide safety mechanisms such as circuit breakers are triggered by index moves, not by individual stocks.
- **An economic signal.** Central banks, governments, and businesses watch indexes as a barometer of economic confidence.

A single exchange or index provider typically maintains *many* indexes at once: a broad market index, sector sub-indexes (technology, financials, energy), size-segmented indexes (large-cap, mid-cap, small-cap), and themed indexes. Each is just a different basket and a different set of rules applied to the same underlying prices.

## How Indexes Are Weighted

The central design question for any index is: *when AAPL moves 1% and a small company moves 1%, should they affect the index equally?* The answer is the index's **weighting methodology**, and there are three common approaches.

**Price-weighted.** Each constituent contributes in proportion to its *share price*. The Dow Jones Industrial Average works this way: before divisor adjustment, a $400 stock's one-dollar move has four times the effect of a $100 stock's one-dollar move, regardless of company size. A divisor adjustment prevents a split from mechanically changing the index level, but it does not make the stocks' future influence reflect their market capitalisations. Price weighting is a legacy methodology, not a measure of each company's economic importance.

**Equal-weighted.** Every constituent is assigned the same weight regardless of size or price. The weights drift as prices change, so the index must periodically rebalance to restore equality. This gives small constituents the same starting influence as giants and can create more turnover than cap weighting.

**Market-capitalisation-weighted.** Each constituent contributes in proportion to a defined measure of its **market capitalisation**. Broad indexes such as the S&P 500, FTSE 100 and DAX use float-adjusted market-cap weighting, with methodology-specific adjustments and, for some indexes, constituent weight caps.

### Market Capitalisation and Normalisation

A company's full market capitalisation is:

```
market cap = share price × shares outstanding
```

A company trading at $200 with one billion shares of that class has a market capitalisation of $200 billion. Many indexes do not use all shares outstanding: they apply an **investable weight** or free-float factor, and may cap constituent weights. In a simple uncapped, float-adjusted index, a $400 billion constituent in an index with $4 trillion of adjusted market value has a 10% weight. If its price rises 1% and nothing else changes, it contributes about 0.1 percentage points to the index return. A $40 billion constituent has a 1% weight and, on the same assumptions, contributes about 0.01 percentage points. These are weights in this particular index, not a claim that the index always should give the largest companies the most influence.

But there is a problem. Adding the index market values of hundreds of companies gives an unwieldy total, and that total can change when prices, index share counts or constituents change. The solution in a divisor-based index is **normalisation against a divisor**.

> **Key idea:** In a divisor-based, capitalisation-weighted index, the level is the index market value divided by a **divisor**. The divisor sets the scale and is adjusted, under the provider's methodology, when specified non-market changes would otherwise cause a discontinuity.

```
index level = aggregate market cap / divisor
```

At launch, the divisor is set so the index equals its chosen **base value**. If the constituents' index market value totals $7 trillion and the base value is 1000, the divisor is $7 trillion ÷ 1000 = $7 billion. When prices move, the index market value changes; the divisor is unchanged unless the methodology calls for an adjustment.

**A worked example.** Suppose a small index has three constituents:

| Company | Price | Shares outstanding | Market cap |
|---|---|---|---|
| Alpha | $209.50 | 15,000,000,000 | $3,142,500,000,000 |
| Beta | $415.00 | 7,400,000,000 | $3,071,000,000,000 |
| Gamma | $248.00 | 3,200,000,000 | $793,600,000,000 |
| **Total** | | | **$7,007,100,000,000** |

To launch at a base value of 1000:

```
divisor = 7,007,100,000,000 / 1000 = 7,007,100,000
index level = 7,007,100,000,000 / 7,007,100,000 = 1000.00
```

Now if Alpha rises from $209.50 to $230 (up 9.8%), its market cap grows by $20.50 × 15 billion = $307.5 billion, the aggregate cap rises to $7,314,600,000,000, and the index reads 7,314,600,000,000 / 7,007,100,000 ≈ 1043.9, up about 4.4%. Notice that Alpha, the largest constituent, moved the index more than an identical percentage move in tiny Gamma would have. That is cap weighting doing its job.

Many indexes use **free-float adjustment**: they estimate the shares available to public investors and exclude or discount holdings considered unavailable for investment, such as strategic government or insider stakes. The provider's rules determine which holdings count and may apply rounding bands or a separate investability factor. A family owning 60% does not automatically mean every index will use exactly 40% of the shares; the factor is methodology-specific.

Some companies have more than one listed share class. An index may include one class or several, and the index provider's rules determine which classes and share counts enter the calculation. The market value used by an index is therefore not always simply the company's total shares multiplied by one quoted share price.

## Corporate Actions and the Divisor

Here is where index maintenance becomes genuinely delicate. Some corporate actions change the inputs to the index calculation without representing a market gain or loss. The provider's methodology specifies how to handle each one.

**Stock splits.** A company does a 2-for-1 split: every share becomes two, and the price halves. A $200 stock becomes a $100 stock with twice as many shares. The market cap is *unchanged*: the company is worth exactly what it was a second earlier. In a cap-weighted index nothing else needs to happen, *provided* the new price and the new share count are switched in at the same moment. If the index plugged in the new $100 price without noticing the doubled share count, it would appear to halve that constituent's contribution, and the index would drop for no real reason. (In a price-weighted index such as the Dow, a split really does change the sum of the prices, so there the divisor must be adjusted.)

**Dividends.** When a company goes ex-dividend, its share price often falls by roughly the dividend amount, all else being equal. A **price-return** index reflects that price movement; a **total-return** index also accounts for dividends according to its reinvestment convention. The headline DAX is a performance (total-return) index, but DAX price-index variants also exist. Treatment of special dividends is methodology-specific; some providers adjust index shares or the divisor to avoid treating a distribution as an unexplained market loss.

**Share changes, mergers, and spin-offs.** Index providers update constituent share counts and membership under defined schedules and corporate-action rules. An issuance or buyback can change the index market value used in the calculation even if the quoted price does not move. A merger, acquisition, rights issue or spin-off can change the constituents or the value assigned to them; the provider specifies the effective time and any divisor adjustment.

> **Key idea:** When the methodology treats a change in constituents, index shares, or a corporate action as a non-market event, the provider may adjust the divisor (or another index input) so the level does not jump solely because of the calculation change. The exact adjustments and timing are set by that index's methodology.

For a divisor adjustment that holds the index level constant, if the index market value changes from old value to new value with prices held constant, the divisor is rescaled by the same ratio:

```
new divisor = old divisor × (new aggregate cap / old aggregate cap)
```

Because the level is `index market value ÷ divisor`, multiplying both by the same factor leaves the level unchanged at the moment of adjustment. This is the divisor method described by S&P Dow Jones Indices. Which events trigger an adjustment, and how the index shares or float factors are updated, are defined by the particular index methodology [S&P Dow Jones Indices, *Index Mathematics Methodology*].

![The five steps of a divisor adjustment. When the methodology treats a change in index market value as a non-market event, the divisor can be rescaled to keep the index level continuous; subsequent price moves then change the level.](assets/index-divisor-steps-small.png)

**A worked example.** Continue with the three-company index from above, now standing at 1043.9 after Alpha's rise (aggregate cap $7,314.6 billion, divisor 7,007,100,000). The index committee replaces Gamma (market cap $793.6 billion) with a new company, Delta, worth $1,200 billion. Nothing has happened to any price, but the basket's aggregate cap jumps to 7,314.6 − 793.6 + 1,200 = $7,721.0 billion. Divided by the old divisor that would read 1101.9, a fake 5.6% rise. So the divisor is rescaled:

```
new divisor = 7,007,100,000 × (7,721.0 / 7,314.6) ≈ 7,396,415,265
index level = 7,721,000,000,000 / 7,396,415,265 ≈ 1043.9   (unchanged)
```

From then on, Delta's price moves feed into the index just as Gamma's used to.

![The worked example over a few hours of trading. At the moment Gamma is replaced by Delta, the naive calculation (old divisor) jumps by 5.6% although no price moved; with the rescaled divisor the index carries on from exactly where it was.](assets/index-divisor-continuity-small.png)

The continuity this provides is not a nicety, it is the whole point. An index is only meaningful if a move from 4000 to 4040 always means "the market rose 1%," never "a constituent happened to split last night."

## Getting Into the Index: The S&P 500 Example

Membership in a major index is coveted, and the criteria are strict. The S&P 500 is instructive because it is *not* purely mechanical, a committee makes the final call, which surprises many people who assume it is simply "the 500 biggest US companies."

To be eligible for the S&P 500, a company must broadly satisfy rules such as [S&P Dow Jones Indices, *U.S. Indices Methodology*]:

- **Domicile.** It must meet S&P's methodology for a US-domiciled company, which considers more than the location of its stock listing.
- **Market capitalisation.** It must exceed a minimum threshold that is raised periodically to keep pace with the market (in the billions of dollars, and revised upward over the years).
- **Liquidity.** Its shares must meet the methodology's liquidity tests, which include minimum trading and float-adjusted value requirements.
- **Public float.** It must meet the methodology's minimum public-float requirement.
- **Profitability.** GAAP earnings under the methodology must be positive for the most recent quarter and for the sum of the most recent four quarters. This rule has kept some very large, fast-growing-but-unprofitable companies out.
- **Committee approval.** Even meeting every numeric rule does not guarantee entry. An index committee selects constituents to keep the index representative of the US large-cap economy.

This contrasts with rules-based indexes like the Russell families, whose annual reconstitution follows published ranking and eligibility rules, subject to the provider's treatment of corporate events and exceptions. Index providers also conduct interim changes and periodic reviews. Both philosophies exist; the trade-off is between rules-based selection and committee judgement, not between a schedule and no rules.

Index membership and index shares are reviewed on schedules that differ by provider. Some changes are announced in advance; others take effect following corporate events or other methodology-defined circumstances. Advance notice gives index-tracking investors time to plan, and can also let other traders anticipate the resulting demand.

## The Consequences of Being Included

Being added to a major index can produce substantial trading in a company's shares, because of a structural feature of modern markets: **passive investing**.

Large sums are invested in **index funds** and **ETFs** that aim to track an index. A fund may hold the full basket, sample it, or use other permitted tools to reduce tracking error; its prospectus and mandate govern how it follows the index. When a constituent is added, funds that closely track the index generally need to adjust their exposure around the effective date. They are not all contractually required to buy the shares at any price or in a single closing-auction order.

> **Key idea:** Index inclusion can create predictable demand from funds that track the index, while other investors may trade in anticipation of that demand. The size, timing and price effect depend on the index, the funds' tracking methods, and how much the market has already anticipated the change.

Tesla's addition to the S&P 500 in December 2020 is a well-known example of a closely watched index change. Its share price rose substantially between the announcement and the effective date, and index funds had to adjust their exposure. But the price move cannot be attributed solely to index demand: anticipated flows, other trading, and changing views of the company all mattered. Inclusion is not a guaranteed source of a lasting price rise.

Possible consequences of inclusion (and its mirror image, *removal*) include:

- **Portfolio adjustments** by funds that track the index, around the effective date.
- **Anticipatory trading** by others, which can move the price before the effective date.
- **Potential changes in ownership and trading.** More index-tracking funds may hold the stock, but liquidity and the long-term shareholder base do not automatically improve.
- **Portfolio reductions** after removal by funds that track the index. The resulting pressure can be temporary, and is not guaranteed to depress the stock over the long term.

This is also why the integrity of index *membership decisions* matters: index changes can cause substantial trading, so the selection criteria, review process and effective dates need to be clear and consistently applied.

## Why Correct Index Calculation Is Critical

It is tempting to treat an index as a cosmetic summary. It is anything but. Consider everything that depends, in legally and financially binding ways, on the published number:

- **Some derivatives settle against an index value.** The contract specifies the settlement value and calculation time; it may not be the ordinary closing index level. An error in the value used for settlement can change contract payments.
- **Index-tracking funds use it as a target.** An ETF's market price is set by trading and can differ from its net asset value. An incorrect index value can affect tracking calculations and derivative products, but does not directly set every ETF trade price.
- **Performance is judged against it.** Fund manager bonuses, fund inflows, and investor decisions all hinge on the benchmark.
- **Risk controls fire on it.** Market-wide circuit breakers (below) are triggered by index moves.

Because so much can rely on it, index calculation must be **deterministic, auditable, and reproducible**. Record the prices, index shares, float factors, currency rates, corporate-action inputs and methodology version used for each calculation. The **closing value** needs special care, but it is not automatically the settlement value for every linked derivative or the price at which an ETF trades.

Index calculation is commonly performed outside the matching loop so constituent aggregation and persistence do not delay order matching. The calculator needs authoritative input data, which can include eligible prices or quotes as well as corporate actions, index shares, float factors and currency rates; it is not necessarily just a subscriber to the trade feed. If an index drives a circuit breaker, the halt-control system must receive the index value through a defined, monitored interface.

## What to Watch Out For

Indexes carry a number of subtle hazards that anyone building or relying on them should respect.

**Stale or asynchronous prices.** If a constituent has not produced a new eligible price, a real-time index may continue using its latest available input under its methodology. Constituents can update at different times, so an index may combine prices that do not all reflect the same instant. This matters when comparing it with an ETF, a portfolio valuation or a derivative settlement value.

**The closing auction and "marking the close."** Many benchmarks and valuations use closing prices, and some contracts use a closing index value in their settlement calculation. The final minutes can attract concentrated trading and, occasionally, attempts to move a constituent's price to influence a benchmark. Surveillance pays special attention here.

**Reconstitution trading.** Index reviews can concentrate trading around an effective date, but the volume and price effect vary. "Triple witching" refers to the quarterly expirations of stock-index futures, stock-index options and single-stock options in the US. It can concentrate activity; unusually high volatility is not guaranteed.

**Reflexivity and concentration.** In a cap-weighted index, new money invested in a tracking fund is generally allocated in proportion to constituent weights, so the largest constituents receive the largest dollar allocations. An inflow by itself does not change those weights; price movements can. How much index investing affects prices or concentration is an empirical question, not a mechanical certainty.

**Survivorship bias in backtests.** A properly maintained historical index includes constituents as they were at each point in time, including companies later removed. A backtest that applies today's constituents to past data drops former members and can overstate historical performance; that is survivorship bias. Index replacement itself does not erase the removed company's earlier returns from the index's history.

**Free-float and corporate-action edge cases.** Splits, special dividends, spin-offs, rights issues and share-count updates must be applied at the times and in the manner the methodology specifies. A wrong price, share count, float factor or divisor can create an artificial index move.

## Indexes in Risk Control

Finally, indexes are not just measured, they are wired directly into the market's safety machinery. The most important example is the market-wide circuit breaker, which Part III discusses in detail.

In the US, **Market-wide circuit breakers** use declines in the **S&P 500** from its previous day's closing value. They pause trading in NMS stocks across the national market system; they do not halt every market or every security in every asset class. The halt rules distinguish the time of day [FINRA Rule 6121]:

| Level | S&P 500 decline from prior close | Action |
|---|---|---|
| Level 1 | 7% | 15-minute halt if reached before 3:25 p.m. ET |
| Level 2 | 13% | 15-minute halt if reached before 3:25 p.m. ET |
| Level 3 | 20% | Trading halted for the remainder of the day |

If a Level 1 or 2 threshold is reached at or after 3:25 p.m. ET, it does not trigger a market-wide halt. A Level 3 decline halts trading for the rest of the day whenever it occurs. Individual stocks have separate Limit Up-Limit Down protections. The index supplies a common trigger for the market-wide pause; it cannot guarantee that cascading price moves will be prevented.

Indexes feed risk control in other ways too:

- **Volatility indexes** such as the VIX are calculated from prices of options on a specified index (the VIX uses S&P 500 index options) and serve as a market-wide measure of expected volatility, which risk managers and regulators may watch.
- **Portfolio risk limits** are frequently expressed relative to an index ("our **tracking error**, how far our returns wander from the benchmark's, must stay below 2%").
- **Margin and stress testing** for index derivatives depend on the index level and its volatility.

> **Key idea:** An index is a *measurement* that can serve as the reference for tradable products and risk controls. In the US, an S&P 500 decline can trigger a coordinated pause in NMS-stock trading under specific time and threshold rules.

## Key Takeaways

- An **index** condenses a basket of instruments into one number; it is a measurement, but enormous sums are invested, settled, and risk-managed against it.
- Many broad indexes are **market-capitalisation-weighted** and **float-adjusted**, though formulas and constituent caps vary.
- In a divisor-based cap-weighted index, the level is **index market value divided by a divisor**; adjustments follow the index methodology.
- **Corporate actions and membership changes** can alter prices, index shares, float factors or constituents. Providers specify how and when those changes enter the index; a split alone leaves market capitalisation unchanged if price and share count update together.
- Major indexes like the **S&P 500** have strict eligibility rules and, in some cases, committee discretion; inclusion is not automatic.
- **Index inclusion** can create portfolio adjustments and anticipatory trading, but price impact and persistence are not guaranteed.
- **Correct, deterministic, auditable** index calculation matters to funds, some derivatives' settlement processes and risk controls that reference it.
- Watch for **stale prices, closing-print manipulation, reconstitution turbulence, reflexivity, and corporate-action edge cases**.
- Indexes can drive **risk controls**: US market-wide circuit breakers use S&P 500 declines of 7%, 13% and 20%, subject to time-of-day rules.
