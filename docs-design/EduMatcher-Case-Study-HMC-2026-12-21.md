# Case study: two lost trading days in HMC (rel17 soak, 2026-12-21)

Status: written 2026-12-22 from the rel17 soak (Release workplan §11, finding
X87, with X88 on the trader side). Every time, price and quantity below comes
from the run's audit (`~/soaks/rel17-runs/300/audit/audit-2026-12-21.log.zst`)
or `stats.db` *(measured)*. Every rule is cited from the code or the books
*(by inspection)*. The figures are hand-written SVG
(`assets/case-study-hmc/*.svg`), rendered to PNG with `rsvg-convert -z 2`.

## Why this case is worth keeping

No component broke. Every step below is a documented rule doing what its
documentation says, and each rule is sensible alone. Together they did this:
one 39-lot market order took a thin stock down 18% in a millisecond and
halted it for the rest of the day. The next day's price band then sat around
that one bad print, and the market maker's first quote of the day halted the
stock again. HMC lost two of the seven simulated days. In the same run, the
other symbols traded normally.

![HMC on sim days 5, 6 and 7: every trade, the two halts and the static price bands](assets/case-study-hmc/fig3-three-days.png)

*Figure 1. The whole story in one picture. Day 5 trades for 24 seconds, then halts for the rest of the day. Day 6 trades for less than half a second, then halts again. Day 7 is normal.*

Nobody wrote a test for this sequence, and it is hard to see how anyone
would have. It needs a thin book, a trailing stop placed seconds earlier, a
two-day-old GTC bid far below the market, a market maker that quotes from a
value model, and a breaker that halts for the rest of the day, all lined up
at one instant. The soak found it only because the AI traders' collar
refusals jumped tenfold (`verdict.py` §5).

## Background: the mechanisms in this case

This section is for readers new to how an exchange works. Each part explains
one mechanism and how EduMatcher implements it, with the numbers HMC had in
this run. The timeline after it uses all of them.

### The order book

An exchange keeps, for each stock, a list of the orders waiting to trade:
the **order book**. Buy orders are **bids** and sell orders are **asks**.
The highest bid and the lowest ask are the **best bid** and **best ask**, and
the gap between them is the **spread**. When a new order can trade against
a waiting one, the exchange matches them. The waiting (resting) order sets
the price, and among orders at the same price, the earliest goes first
(**price-time priority**).

How many shares wait near the best prices is the book's **depth**. A
**thin** book has few. In a thin book, a modest order can use up several
price levels at once, and each level it reaches is a worse price than the
last. Trading activity and depth are different things: on days 1–4, HMC
traded about as often as the median stock, but at the moment of the cascade
its bids added up to only 529 shares.

### Order types used in this case

- A **limit order** names a price: buy at that price or lower, sell at that
  price or higher. What cannot trade now waits in the book.
- A **market order** names no price. It trades at whatever prices the book
  offers, level after level, until it is filled. In EduMatcher, what cannot
  be filled because the book has run out is cancelled
  (`INSUFFICIENT_LIQUIDITY`); a market order never waits.
- **IOC** (immediate or cancel) trades what it can at once and cancels the
  rest. It has a limit price, and it can trade at a better price than that
  limit: a sell limited at 241.98 that meets a bid at 294.37 trades at
  294.37.
- **DAY** orders expire at the close. **GTC** (good till cancelled) orders
  stay in the book from day to day until they fill or are cancelled.
- An **OCO** (one cancels other) pair is two orders where a fill of one
  cancels the other, for example a profit target and a stop loss.

### Stop orders and trailing stops

A **stop order** waits outside the book, invisible to other traders, until
the market reaches its **stop price**. A sell stop at 285.19 does nothing
while HMC trades above 285.19. The first trade at or below 285.19
**triggers** it, and it then becomes a market order (in EduMatcher, a STOP
becomes MARKET and a STOP_LIMIT becomes LIMIT). Traders use sell stops to
limit a loss ("get me out if it falls below X") and to follow a trend.

A **trailing stop** moves its stop price behind the market. AI145's
trailing sell stop had a trail of 2.93: whenever HMC made a new high, the
stop moved up to 2.93 below it. The high of 298.44 put the stop at 295.51.
It never moves down, so a fall of 2.93 from the high triggers it.

A stop watches the **last trade price**, whichever side started that
trade. A buy that trades at a lower price than the last trade can trigger a
sell stop.

Stops create a feedback loop:
1. A trade at a low price triggers sell stops.
2. These become market sell orders, which trade at lower prices still.
3. Those trades trigger the next stops below.

This is a **stop cascade**. In a thin book, each step can move the price a
long way. EduMatcher runs the stops a trade triggers at once, in the same
matching step as that trade (`book.run_stops`), before any other trader can
send an order. Nobody can step in between the steps of a cascade.

### Market makers and quotes

A **market maker** keeps a buy and a sell price in the book at the same
time, so that others can always trade. The pair is a **quote**. In
EduMatcher, a quote is one unit: when one side fills, the other side is
cancelled and the market maker sends a new quote (`QUOTE_LEG_FILLED`). So a
small trade against a quote can briefly take away the quote's whole other
side. Here, a 39-share buy against MM01's ask removed its 200-share bid,
which was most of the bid side.

pm-mm-bot, the simulation's market maker, sets its prices around
pm-market-sim's **value** for the stock, the price the value model thinks
is fair (`mm_bot/bot.py:1380–1386`). It does not read the exchange's price
bands.

### Price collars

A **collar** refuses a limit order whose price is too far from where the
stock is trading. It exists to stop mistakes, the **fat finger**: a trader
who means 29.40 and types 294.0. EduMatcher has two bands, and an order must
pass both (`engine/collar.py`):

- The **static band** is fixed for the day: ±20% around the **reference
  price**, which is the previous day's last trade. For HMC on day 6 that was
  241.88, so the band was 193.50–290.25.
- The **dynamic band** moves with the market: ±3% around the last trade.
  After a trade at 294.37 it was 285.53–303.20.

An order outside either band is refused at once (`COLLAR_BREACH`). It never
reaches the book. Two kinds of order are not collared, by design and as
documented:
- **Market orders**, which have no price to check.
- **Market makers' quotes.** A market maker is meant to keep prices
  available, and the exchange trusts it.

The engine publishes the bands (`risk.band`) at its start and at every
close, so traders can keep their prices inside.

### Circuit breakers and halts

A collar looks at one order. A **circuit breaker** looks at what the trades
do. When a trade's price moves too far from the recent average, the
exchange stops trading in the stock: a **halt**. The idea is to give
traders time to think, rather than let a fall feed on itself.

In EduMatcher (`engine/circuit_breaker.py`), the recent average is the
average price of the trades of the last 12.5 s of wall time, which is 5
minutes of sim time at this run's speed. Every trade is compared with that
average. HMC's levels in this run:

| Level | Move from the average | Halt |
|---|---|---|
| L1 | 4% | 7.5 s wall (3 sim minutes) |
| L2 | 8% | 25 s wall (10 sim minutes) |
| L3 | 15% | the rest of the day |

The breaker checks each trade after the matching step that produced it
(`engine/main.py:3912–3924`). By then the whole order that caused it has
traded, so the halt follows the trades. It does not prevent them.

A halt in EduMatcher is the waiting phase of a **reopening auction**.
- Traders can send limit orders, which wait in the book without trading.
  Market, IOC and FOK orders are refused.
- The collars still apply, and the dynamic band still centres on the last
  trade.
- When an L1 or L2 halt ends, the auction finds one price for everything
  that crosses (the uncross, below), and continuous trading starts again.
  That price must lie inside a **corridor** of ±10% around the average the
  breaker used. If it does not, the halt is extended and the corridor
  widened.
- An **L3 halt never reopens** on its own. It lasts until the close.

### Auctions, the uncross and the closing backstop

An **auction** collects orders for a while without trading, then trades
them all at one price, the **equilibrium price**: the price at which the
most shares can trade. Doing this is the **uncross**. Every trading day in
EduMatcher starts with an opening auction and ends with a closing one.

A stock that is still halted at the close goes through the **closing
backstop** (`engine/main.py:4230`). The engine computes the equilibrium of
the halted book. If that price lies outside the corridor, it is **clamped**
to the corridor's edge, and the engine publishes it as the stock's print
price. Then the uncross runs at that price, and only orders willing to
trade at it can trade. If no buyer is willing to pay the clamped price,
nothing trades, though the price was published.

### The next day's reference

At every close the engine moves each stock's static band to the day's
**last trade** (`_centre_collars_on_close`, `engine/main.py:1761`). That is
the usual rule ("the reference is typically the last closing price"), and
it works when the last trade is a fair price. This case is about a day
whose last trade was not.

### The AI traders

The simulation's AI traders read the published bands and keep their prices
inside them, shrunk by 10% for safety (`SymbolState.collar_band`,
`ai_trader/market_state.py:144`). When the two shrunk bands do not overlap,
the trader treats that as no band at all and sends its price unchanged.
That is defect X88. It is why, on day 6, they sent thousands of orders the
engine refused.

## The setting

- **HMC** traded 495–777 times a day on sim days 1–4, about as often as the
  median stock (4 342 trades over the run, about 620 a day). On days 5 and 6
  it traded 68 and 20 times, and on day 7 719.
- Its collar: static ±20%, dynamic ±3%. Its breaker: L1 4%, L2 8%, L3 15%
  against the average of the last 12.5 s, with a ±10% reopening corridor
  (`ref_data/engine_config.json`).
- MM01 (pm-mm-bot) quoted HMC throughout. 300 AI traders in 13 presets
  (market-taker, scalper, contrarian, trend-follower, value investor,
  institutional, noise-retail and six more) traded it alongside.

Times are wall-clock UTC. The run went at `EM_SPEED=24`, one wall hour per
sim day. Sim day 5 ran 20:50:41–21:50:41Z: the opening auction uncrossed at
20:52:13Z and continuous trading ran to the close at 21:08:40Z. Day 6 is the
same an hour later. Prices are in currency units with two decimals
(241.88 = 24 188 ticks).

## Sim day 5: the cascade

### The book a moment before

`book.HMC` at 20:52:37.096Z, 24 seconds after the opening auction (which
printed 293.43). Continuous trading had since printed as high as 298.44.

| Bids (qty @ price) | Owner | Asks (qty @ price) | Owner |
|---|---|---|---|
| 9 @ 294.74 | AI199, AI042 (noise-retail) | 200 @ 294.93 | MM01 (quote ask leg) |
| 200 @ 294.73 | MM01 (quote bid leg) | 1 @ 294.96 | |
| 18 @ 294.47 | AI016 (patient-liquidity) | 25 @ 294.97 | |
| 126 @ 286.11 | AI277 (contrarian, OCO leg) | 10 @ 294.99 | |
| 83 @ 285.55 | AI077 (contrarian, OCO leg) | | |
| 72 @ 285.51 | AI177 (contrarian, OCO leg) | | |
| 21 @ 241.88 | AI277 (contrarian, GTC) | | |

![HMC's order book as the cascade began, with the stop orders below and the path of the 516-lot sell](assets/case-study-hmc/fig1-book-before-the-cascade.png)

*Figure 2. The book at the moment of the cascade. The hatched bid vanished with the market maker's ask. Below 285.51 there were no bids for 15%, only stop orders waiting to sell.*

The book was thin, with 529 lots bid over seven levels. Below 285.51 there
was only one order: AI277's GTC bid of 21 lots at 241.88, placed at
19:03:10Z, two sim days earlier, when HMC traded near 290. A contrarian's
"buy a deep dip" order, left resting across days as GTC orders do.

Resting off the book were stop orders. AI145 (scalper) had placed a
**TRAILING_STOP SELL of 516 lots, trail 2.93**, at 20:52:26.491Z, eleven
seconds before. The 298.44 high had ratcheted its stop to **295.51**. Below
the market sat eight STOP SELL orders from trend-followers, value investors
and an institutional trader, with stop prices from 285.19 down to 253.79
and 8 524 lots between them.

### The millisecond

All of the following has one cause message (`chain=01MAD61C1Q5T4YKW4MM6QHTPRE`)
and runs from 20:52:37.583Z to 20:52:37.585Z.

![The seven steps of the cascade, from a 39-lot market buy to an L3 halt](assets/case-study-hmc/fig2-cascade-steps.png)

*Figure 3. The cascade in seven steps. The table below gives every event with its time stamp.*

| # | Time (Z) | Event | Price | Rule at work |
|---|---|---|---|---|
| 1 | 37.583 | AI141 (market-taker) sends a **MARKET BUY of 39 lots** | none | A market order is not collared |
| 2 | 37.583 | It fills 39 against MM01's ask at **294.93** | 294.93 | Price-time priority |
| 3 | 37.583 | MM01's quote goes `INACTIVE_ASK_FILLED`, and its **200-lot bid at 294.73 is cancelled** (`QUOTE_LEG_FILLED`) | | A two-sided quote's legs leave together |
| 4 | 37.583 | 294.93 is at or below AI145's stop of 295.51: the **trailing stop triggers** and becomes a MARKET SELL of 516 | | A buy trade can trigger a sell stop: the stop watches the last price, not the side |
| 5 | 37.584 | The 516-lot sell walks the bid side: 8 + 1 @ 294.74, 9 + 8 @ 294.73, 18 @ 294.47, 126 @ 286.11, 83 @ 285.55, 72 @ 285.51, **21 @ 241.88** | 294.74 → **241.88** | A market order takes every level until it is filled or the book is empty |
| 6 | 37.584 | 346 lots filled (average 284.25), the other **170 cancelled**, `INSUFFICIENT_LIQUIDITY` | | The bid side is now empty |
| 7 | 37.583 | The trade at 241.88 **triggers all eight STOP SELLs** (stops 285.19 down to 253.79), each becoming a MARKET SELL | | Stops run in the same cascade as the trade that reached them |
| 8 | 37.584 | All eight are cancelled unfilled, 8 524 lots, `INSUFFICIENT_LIQUIDITY` | | Nothing left to sell into |
| 9 | 37.584 | The three contrarian OCO pairs cancel their other legs (`OCO sibling … reached FILLED`) | | OCO |
| 10 | 37.585 | MM01's remaining 161-lot ask is cancelled (`CIRCUIT_BREAKER_HALT`) | | |
| 11 | 37.585 | **`circuit_breaker.halt.HMC`, level L3**: trigger 241.88 against reference 294.17 (−17.8%), corridor 264.75–323.58, no resume time | | L3 halts for the rest of the day |

The breaker compared each of these trades with the average of the last
12.5 s, about 294.2. The fills from 294.74 down to 285.51 were within 3% of
it, below even L1's 4%. Only the last one, at 241.88 (−17.8%), crossed a
level, and it crossed L3's 15% directly. The breaker acts after the matching
step (Background, "Circuit breakers and halts"), so that trade had printed
when the halt came. The trade the breaker judged out of line is the day's
last trade.

Who paid:

- AI145 sold 346 lots at an average of 284.25, against a mid of 294.84 a
  moment before. That is 3 663 below the mid, and 170 lots stayed unsold.
- AI277 bought 21 lots at 241.88, 52.29 below the breaker's reference
  price.

### The halt: 16 minutes of wall time, the rest of the sim day

From 20:52:37.585Z to the close at 21:08:40Z, HMC was in the call phase of
a reopening auction that L3 never lets reopen. The dynamic collar still
centred on the last trade, so new limit orders had to sit within ±3% of
241.88 (234.62–249.13). Twenty-five gateways sent 46 LIMIT orders, all
priced 241.85–241.91. At 21:08:32.920Z the halted book held bids of
7 327 lots at 241.85–241.91 and asks of 2 243 lots at 241.85–241.90 (plus
the 36 lots left at 294.96–294.99). It was crossed around 241.9, far below
the corridor's 264.75.

### The close: a price that nobody traded at

| Time (Z) | Event |
|---|---|
| 21:08:40.611 | `circuit_breaker.resume.HMC`, `CLOSING_BACKSTOP`, `clamped: true`, `print_price: 264.75`. The indicative price (about 241.9) was below the corridor, so the backstop clamped it up to the corridor's low edge |
| 21:08:40.611 | `engine.trace UNCROSS_PRICE`: 264.75, rule `OVERRIDE`. Its `eq_qty` 1 140 and surplus 1 488 are the natural equilibrium's, which the override keeps (`engine/main.py:7036–7041`) |
| 21:08:40.612 | `auction.result.HMC`: 264.75, **`eq_qty` 0, 0 trades**. The highest bid was 241.91, so nobody would buy at 264.75 |
| 21:08:40 | The day's DAY orders expire. The book is empty |
| 21:08:41.011 | `risk.band.HMC` for day 6: **reference 241.88**, static band 193.50–290.25. `_centre_collars_on_close` took `book.last_trade_price`, which was still the cascade's last print |

So the backstop announced 264.75 but traded nothing. The next day's
reference became 241.88, a price that one 21-lot order had set and that the
breaker itself had rejected. pm-mm-bot, which anchors its quotes to the
value model, still priced HMC near 294 the next morning (step 3 below): the
value had not followed the cascade.

## Sim day 6: the market maker halts it again

| # | Time (Z) | Event | Price |
|---|---|---|---|
| 1 | 21:52:13.296 | Opening auction: 16 trades, 1 375 lots, at **241.99**. The orders that traded were priced 241.92–242.02, near the last trade | 241.99 |
| 2 | 21:52:13.606 | Three small continuous fills at 242.00–242.04 | 242.00–242.04 |
| 3 | 21:52:13.628 | MM01 quotes **bid 294.37 / ask 294.57**, its value-anchored price, 21.6% above the market. A quote is not collared, so the static band's 290.25 does not apply | |
| 4 | 21:52:13.629 | The bid crosses the asks at 242.00–242.04: MM01 buys 47 lots there. The quote's other leg is cancelled (`QUOTE_LEG_FILLED`). The rest of the bid rests at 294.37 | 242.00–242.04 |
| 5 | 21:52:13.655 | AI269 (scalper) sends an **IOC SELL of 101 at limit 241.98**. It fills at the resting bid, **294.37**: 52.39 a share above its own limit, 5 291 in all, paid by MM01 | **294.37** |
| 6 | 21:52:13.656 | **L3 halt**: trigger 294.37 against reference 241.99 (+21.6%), corridor 217.79–266.18, rest of day. MM01's remaining 52 lots are cancelled (`CIRCUIT_BREAKER_HALT`) | |
| 7 | 21:52:13.657 – 22:08:40 | During the halt, 22 traders send **4 209 orders, 4 205 of them refused** (`STATIC_COLLAR_BREACH`, reference 241.88). The last trade is now 294.37, so the dynamic band is 285.53–303.20 and the static band ends at 290.25. The engine would accept 285.53–290.25. But the traders' 10%-shrunk bands do not overlap, so `collar_band()` returns `None` and they send unclamped prices near 294.4 (**X88**). Four noise-retail traders sent 1 969 of the refused orders, one every 1–2 s each | about 294.4 |
| 8 | 22:08:40.614 | `CLOSING_BACKSTOP`, `clamped: false`, no print | |
| 9 | 22:08:40.982 | `risk.band.HMC` for day 7: reference **294.37**, static band 235.49–353.24 | |

![Day 6's price bands: the engine's static and dynamic bands, their narrow overlap, and the AI traders' shrunk bands that do not overlap](assets/case-study-hmc/fig4-day6-bands.png)

*Figure 4. During day 6's halt the engine accepted only 285.53–290.25. The traders' safety margin made their two bands miss each other, and they then applied no band at all (X88).*

On day 7, HMC traded 719 times between 292.36 and 319.55, back near the
value model's price.

## The rules that lined up

Each of these is documented and intended:

1. A MARKET order is not collared, so it can walk an empty book
   (participant guide "Risk controls you meet"; `engine/collar.py`).
2. A trailing stop triggers on the last trade's price, whichever side
   traded.
3. A market maker's quote is two-sided. When one leg fills, the other is
   cancelled, which removed the 200-lot bid that would have absorbed most of
   AI145's sell.
4. Stops triggered by a trade run in the same cascade, before anyone else
   can act (`book.run_stops`).
5. The breaker trips after the aggressor's fills, so the trade that trips it
   prints.
6. L3 halts for the rest of the day.
7. During a halt the dynamic collar still centres on the last trade, so the
   halted book forms around the outlier.
8. The closing backstop clamps to the corridor and prints only what can
   trade there. Here, nothing.
9. The static reference is the day's last trade (`engine/main.py:1761`).
10. A market maker's quote is not collared, and pm-mm-bot quotes from the
    value model.
11. The AI trader treats an empty shrunk band as no band (X88, a defect).

Rules 1–10 are exchange-like. The gap is in how they combine.
- **Rules 5 and 9.** The price the breaker rejected becomes the next day's
  reference.
- **Rule 10.** The quote that is meant to supply liquidity breaks a band
  that every other order must respect, and trips the breaker in the other
  direction.
- **Rule 7.** It keeps the halted market anchored to the outlier, so the
  backstop finds nothing to print inside the corridor.

## What would have broken the chain

The effect of each change on this sequence, reasoned from the recorded book
*(by inspection, not replayed)*:

| Change | Day 5 | Day 6 |
|---|---|---|
| The breaker checks each fill of an aggressor and stops matching before the first fill outside its threshold | AI145's sell stops before the 241.88 fill; the stops at 253.79–285.19 are not reached, or fewer of them | Would also have stopped the 294.37 fill |
| After a day that closes halted with no closing trade, the static reference is the breaker's reference (294.17), not the last trade | Unchanged | Band 235.33–353.00. The open at 242 and the 294.37 quote both fit, but 294.37 against an open at 241.99 still trips L3 (rule 6) |
| pm-mm-bot clamps its quotes into the band it reads from `risk.band`, as the AI traders do | Unchanged | The quote stays within 290.25 and, with the dynamic band, near 249; no 294.37 print and no halt; the market can climb within the bands |
| Quotes collared in the engine (changes documented behaviour) | Unchanged | As the previous row, for every market maker |
| X88 fixed in the trader | Unchanged | The 4 205 refused orders become orders inside 285.53–290.25 that rest in the halted book |

![Day 6's static band centred on the last trade, on the backstop print and on the breaker reference](assets/case-study-hmc/fig5-reference-choice.png)

*Figure 5. The three candidate references for the next day's band. Only the backstop print's band holds both the halted market and the value, and it still admits a real crash.*

The choice of fix for 1.0.0 is decision R-D18 in Release workplan §11.5: (a), the backstop print as the next day's reference and a market maker that keeps its quotes inside the published bands (decided 2026-12-22, done in WP-REL20 the same day; the breaker check inside the matching walk is For-Later L050).

## Why testing an exchange is so hard

### Every rule passed its tests

Each rule in "The rules that lined up" has unit tests, and they pass. A test
for the trailing stop checks that it triggers at the right price. A test for
the collar checks that an order 21% away is refused, and that a quote is
not. A test for the breaker checks that a 17.8% move halts at L3. A test for
the closing backstop checks that it clamps to the corridor. A test for the
next day's reference checks that it is the last trade. None of these tests
is wrong, and none of them could fail on this case, because the defect is
in no single rule.

### The case needs a combination nobody would list

To write this case down as a test, someone would have had to imagine all of
these together:
- a thin book with a gap of 15% between two bids;
- a resting GTC bid from two days earlier at the bottom of that gap;
- a market maker's quote whose ask is the best ask, so that a small buy
  removes its bid;
- a trailing stop placed eleven seconds earlier, whose trigger is a buy;
- eight sell stops below, so the cascade has more to sell than the book can
  take;
- a breaker that halts for the rest of the day;
- a closing backstop that clamps to a price nobody bids;
- a market maker that prices from a model the cascade did not touch;
- a trader that sells with a limit 18% below the quote it meets.

Each item is ordinary. The list is not something a test author would
write. Rules interact through shared state (the last trade price, the book,
the band, the quote), and the number of ways a dozen rules can meet grows
much faster than the number of rules. Tests encode the cases their authors
foresee. This one was not foreseen, and the next one will not be either.

### Order and time matter

The outcome depends on the order of events within one millisecond, and on
when things happened days apart:
- The quote's bid disappeared in the same step as the buy that triggered the
  stop. Had the market maker replaced its bid first, the sell would have
  met 200 more shares at 294.73.
- The GTC bid at 241.88 was placed when HMC traded near 290. On any other
  day it would have expired unseen or been cancelled.
- The trailing stop was eleven seconds old.

A test sets up a state and checks one step. This case is a path through
time, and the path is what fails.

### Simulation finds what tests cannot

Only a market that behaves like a market produces paths like this. The
soak runs the whole exchange for seven sim days with 300 AI traders of 13
kinds. Each kind has its own habits (stops, trailing stops, GTC orders,
OCO pairs, IOC orders, quotes), and a value model moves underneath them.
Nobody chooses the paths. They come out of the traders' interaction, as
they do on a real exchange.

What makes such a run useful is the checking afterwards:
- **Forensics**: 53 checks compare the records the run left. Here they all
  passed, because nothing was inconsistent. Every step was a rule working.
- **Ratios against the previous run**: LIMIT collar refusals went from
  0.03% to 0.33%. That number led to one symbol, then to one millisecond.
- **The audit's cause chains** (`chain=`, `cause=`): from one message id,
  every consequence of the market order could be listed in order. Without
  them, the reconstruction would have been guesswork.

### Turning a found case into a test

Once found, a case can be written down. The fix's work package (WP-REL20)
starts with a scenario test that rebuilds this book:
- the seven bid levels and four ask levels;
- the trailing stop and the eight stops;
- MM01's quote;
- then the 39-lot market order, the close and the next day's open.

It checks today's sequence first, and the fixed one after. From then on it
guards this path. It does not guard the next path nobody has thought of.
That is why the soak stays part of every release, beside the unit tests.
