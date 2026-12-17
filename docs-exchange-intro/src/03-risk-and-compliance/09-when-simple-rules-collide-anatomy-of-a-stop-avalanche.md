# When Simple Rules Collide, Anatomy of a Stop Avalanche


Knight Capital lost $440 million because one component was broken. This chapter is about the opposite problem: a market in which every component works exactly as designed, and the result is still something nobody designed.

Every rule in this chapter has already appeared in this book, and each one fits in a sentence. A stop order waits for a price and then becomes an ordinary order. A circuit breaker pauses trading when the price moves too far, too fast. A reopening auction collects orders during the pause and crosses them at one price. A market order takes whatever the book offers. None of these is hard to understand on its own, and none is hard to implement on its own.

The trouble starts when they act on each other inside a single millisecond. A trade triggers a stop; the stop trades and triggers another; one of those trades trips a breaker; the auction that ends the halt prints a price that triggers a new batch of stops; and the order in which the engine processes them decides which trades happen at all. Many people who have built or traded on electronic markets have been burnt by exactly this: by underestimating what many individually simple concepts do together.

I did not set out to create the stop avalanche described in this chapter, the sequence was not scripted. it was discovered. It happened during a long, randomised soak test of the reference market simulator that accompanies this book. Over seven simulated trading days, 300 traders placed orders; I would not have been able to come up with the scenario these four milliseconds shows. This (edge case) was only discovered thanks to the randomized tests. COP is a fictional company here; these are not prices from a real market. However, every price, quantity and timestamp below comes from the run's real audit trail whcih is detailed enough to re-create every single print sequence of events the engine goes through with the help of the replay and forensics tools shipped with the simulator.

When I replayed those four milliseconds, the matching engine and the model I had written to check it disagreed about whether a trade had taken place. The mistake was mine: I thought I had specified what happened when one stop triggered another, but I had left room for two different answers. It seems an obvious case to test now that I have seen it. However, I doubt, or rather I know I wouldn't have thought of the way they came together in those four milliseconds beforehand. That is why I value long, randomised soak tests alongside the cases I write by hand. I can write a test for a thin order book, a reopening auction or a queue of stops. What I missed was the particular order in which the three came together. The long run gave that sequence a chance to occur; the audit trail let me get back and understand it.

## The Ingredients

Three rules of this market are worth keeping in mind as you follow the trades:

- **Triggering a stop is not the same as filling it** (*Order Types*, Part II). A sell stop triggers at or below its stop price; a buy stop at or above it. A plain stop becomes a market order: it takes what is available and any unfilled quantity is cancelled. A stop-limit becomes a limit order: if it cannot trade at its limit or better, it can wait in the book.
- **A newly triggered stop joins the back of the queue** (*The Matching Engine*, Part II). The engine runs triggered orders first in, first out. If the first order trades and triggers another stop, that newcomer waits behind the orders already in the queue.
- **The breaker checks after matching, not between fills** (*Risk Controls*, Part III). The engine finishes the incoming order and the stops it sets off before the breaker examines the trades. A trade can cross the halt threshold and another trade can still happen before the halt takes effect.

## The setting: a day compressed into sixteen minutes

The test run simulates seven trading days in seven hours: the session schedule runs **24 times faster** than the wall clock. COP's trading day on 7 December 2026 began with the opening auction at 16:48:57 (engine clock) and its closing auction started at 17:05:12. Six and a half hours of simulated trading took sixteen minutes.

The circuit breaker, however, measures its three-minute halts and its five-minute reference window on the engine's own clock, which does not speed up. Measured against the compressed day, a halt therefore lasted about 72 simulated minutes and the reference window covered two simulated hours. That is a known flaw of the simulation and makes halts far more frequent than they would be in a real market. It does not change any of the mechanics that follow: which order triggers which, in what sequence, and why. Keep it in mind when you read the times.

![COP's simulated trading day, every trade on one chart. Shaded areas are halts; above each halt is the trade that tripped it and the reference price it was measured against. Halt 1 was set off by a rise, halts 2 and 3 by falls, halt 4 by a rise. Halt 3 began four milliseconds after the reopening auction that ended halt 2. COP spent about three quarters of the day's continuous session halted.](assets/avalanche-cop-day-small.png)

COP was halted four times that day. We follow halts 2, 3 and 4, which form one connected story.

## Act 1: a quote update opens an air pocket (16:56:29)

Just before 16:56:29 the last trade was at 177.08, and COP's book was thin:

| Bids (buy) | | Asks (sell) | |
|---|---|---|---|
| 173.49 | 153 | 174.00 | 132 |
| 173.48 | 5 | 174.01 | 1 |
| 167.27 | 13 | 176.90 | 189 (market maker) |
| | | 181.85 | 7 |
| | | 182.78 | 136 |

Notice the gap on the bid side: after 173.48 the next buyer is at 167.27, more than six dollars lower. Traders call such a gap an **air pocket**: a sell order that gets through the first two levels falls straight through it.

Notice too that several traders had placed **sell stops** between 172.63 and 169.98, protection against a fall, and one a **sell stop-limit** with stop 167.29 and limit 163.11. One trader had a **sell trailing stop** at 175.74. None of these are visible in the book; they wait in the engine's dormant stop queue.

Within one millisecond:

1. **The market maker updates its quote.** Its new bid is **176.50** for 200 shares, not far below the last trade of 177.08. But two sellers are resting at 174.00 and 174.01, *below* that bid. A new bid above the best ask is simply a buy order that trades: the market maker buys 132 at 174.00 and 1 at 174.01, and its remaining 67 shares rest as a bid at 176.50.
2. **The engine checks the trailing stop.** Both 174.00 and 174.01 are below its stop price of 175.74. The engine does not check stops between the bid's two fills: it finishes matching the bid, then checks against the last trade, **174.01**. The trailing stop triggers and becomes a **market sell for 439 shares**.
3. **The market sell sweeps the bids:** 67 at 176.50 (the market maker's new bid), 153 at 173.49, 5 at 173.48, and then, through the air pocket, 13 at **167.27**. The bid side is now empty. The remaining 201 shares have nobody to trade with and are cancelled.
4. **The print at 167.27 triggers six more stops**: five sell stops (now market sells) and the stop-limit. The five market sells find no bids at all and are cancelled in full. The stop-limit's limit of 163.11 is below nothing, so it **rests** as an offer at 163.11, the lowest ask in the book.
5. **The breaker examines the trades.** Its first halt threshold (L1) is 4 % either side of the average trade price over the previous five minutes. The reference is 176.27; the print at 167.27 is 5.1 % below it. **COP is halted** for at least three minutes, and the market maker's quotes are cancelled, as they are on every halt.

A quote refresh that bought 133 shares had moved the price by more than 5 % and halted the instrument, through a chain of four rules: the quote crossed the book, the cross triggered a trailing stop, the stop swept an air pocket, and the sweep tripped the breaker. No single participant did anything unreasonable.

## Act 2: three minutes in the dark (16:56:29 – 16:59:42)

During the halt the engine accepts orders but does not match them. 43 new orders arrived. The largest was a **buy of 1,671 shares at 167.26**. Several sellers came back with limit orders between 165.15 and 165.24; four of them were traders whose market stops had just been cancelled in Act 1, now trying to sell again, this time with limits.

Two older orders mattered as well, though nobody could see them. Since 16:53, two traders had **sell stop-limits** waiting in the dormant queue:

- **S1:** sell 342, stop **166.91**, limit 162.79 (a seller who wants out below 166.91 and will accept almost anything).
- **S2:** sell 323, stop **166.73**, limit **171.85**. This is an odd order: a stop meant to sell on the way down, with a limit far *above* the stop. Once triggered, it will only sell at 171.85 or better.

And since 16:55, a trader had a **buy trailing stop**, **T**: buy 65 with a trailing distance of 1.78. As the price fell in Act 1 its stop followed it down to 169.05. It sits 1.78 above the lowest price seen, waiting for a bounce.

At 16:59:42 the book, frozen by the halt, looked like this:

| Bids (buy) | | Asks (sell) | |
|---|---|---|---|
| 167.26 | 1,671 (one buyer) | 163.11 | 707 (the stop-limit from Act 1) |
| 165.21 | 102 | 165.15 | 87 |
| 165.19 | 2,483 | 165.16 | 50 |
| 165.18 | 2,527 | 165.17 | 61 |
| 165.17 | 5,572 | 165.18 | 20 |
| … | | 165.19 – 165.24 | 70 |

The book is crossed (bids above asks), which is normal during a call phase: the auction resolves it.

## Act 3: The Reopening (16:59:42.591 – 16:59:42.595)

The minimum three minutes plus a random 13 seconds had passed. What happened next took four milliseconds.

**Step 1, the auction price.** The auction looks first for the price that trades the most shares. All the asks together come to 995 shares, and at any price from 165.24 up to 167.26 the large buyer can take all 995. How does the engine choose? It looks for the smallest surplus, but throughout that range the same buyer is left wanting another 676 shares. With both volume and surplus tied, this market picks the **lowest** of the tied prices: **165.24**. That price is inside the reopening corridor (within 10 % of the reference, or 158.64 – 193.89), so COP reopens. All 995 shares trade at 165.24, and the buyer's remaining bid for 676 shares stays at its limit of 167.26.

This auction price is about 6 % below the breaker's reference. It does not trip the breaker, because auction trades never do.

**Step 2, the stops wake up.** 165.24 is below both S1's stop (166.91) and S2's stop (166.73): both trigger and join the queue in that order, **S1, S2**. The trailing stop T follows the price down to **167.02** (165.24 + 1.78).

**Step 3, S1 runs.** It is now a sell limit at 162.79. The best bid is the large buyer's 167.26, so S1 sells all 342 shares at **167.26**. A seller who would have accepted 162.79 got 167.26, two dollars more than the auction price. That trade, though, is a new last price: 167.26 is above T's stop of 167.02, so **T triggers** and becomes a market buy for 65. It joins the queue *behind* S2. The queue is now **S2, T**.

Pause here. The auction took every offer off the book, and S2 is still in the queue, not yet in the book. If T could jump the queue, who would sell it those 65 shares? What changes if S2 goes first?

**Step 4, S2 runs.** It is a sell limit at 171.85; the best bid is 167.26. It cannot trade, so it **rests**. The auction has used up every other seller, so S2 is now the only offer in the book.

**Step 5, T runs.** A market buy for 65 shares looks at the ask side and finds one order: S2 at 171.85. It buys 65 at **171.85**, 4 % above the auction price of four milliseconds earlier, from a stop order whose owner had set it up to sell on the way *down*.

**Step 6, the breaker.** Matching is finished; the breaker now looks at the trades. The reference has moved to 175.52: the auction print has entered the five-minute average, and older, higher prints have left it. The trade at 167.26 is 4.7 % below it: **COP is halted again**, four milliseconds after it reopened.

Look at what the market did in those four milliseconds: 165.24, then 167.26, then 171.85, then a halt. Each step was a sensible rule applied correctly.

![The reopening of 16:59:42, step by step. One auction print triggers two stop-limits and moves a trailing stop; the first stop-limit's trade triggers the trailing stop; the order in which the engine then runs the second stop-limit and the trailing stop decides whether a trade at 171.85 happens at all.](assets/avalanche-reopen-cascade-small.png)

### Two small choices, two different markets

**The order of the queue.** The engine runs triggered stops first in, first out. An equally reasonable engine might run a newly triggered stop at once, before the ones already waiting (depth-first, like following each branch of a tree to its end). In that engine T runs before S2. T finds no offer at all, because S2 has not rested yet, and is cancelled. S2 then rests with all 323 shares. There is no trade at 171.85, and the last price is 167.26 instead of 171.85. The same orders arriving at the same times give a different set of trades, a different book, and a different last price feeding the next stop and the next breaker check.

This is not hypothetical. When I tested the reference market simulator by replaying its audit trail through an independent model of the matching rules, written separately to check the engine, the model ran the cascade in the other order. It disagreed with the engine on exactly this reopening: the engine's book held S2 with 258 shares, the model's with 323. Both were plausible readings of "triggered stops are released and executed". The rule had to be written down precisely (first in, first out) and both implementations made to follow it.

**The tie in the auction.** Every price from 165.24 to 167.26 executed the same volume with the same surplus, and the reference exchange's last rule picked the lowest. Other venues break such ties differently. Xetra's market model, for example, picks as a last resort the price closest to a reference price, the last traded price, which here was 167.27 [Deutsche Börse, *T7 Market Model for the Trading Venue Xetra*, Release 14.1]. At 167.26 neither S1's stop (166.91) nor S2's (166.73) would have triggered, and T's stop (169.05) would not have been reached. **Nothing in Act 3 would have happened.** A tie-break rule that most participants never read decided whether COP reopened into a cascade and a new halt, or reopened without incident.

## Act 4: Whipsaw (16:59:42 – 17:05:24)

The second halt ran its three minutes plus 17 seconds. At 17:02:59.99 COP reopened by auction at **171.88**, close to where the cascade had left it, and traded once at 171.92.

Then, at 17:03:03.84, the market maker updated its quote again. This time its new **ask** of 175.82 was *below* bids resting at 176.00 and 176.01, the mirror image of Act 1. The market maker sold into those bids, and the print at 176.00 triggered three **buy** stops: two plain buy stops and another buy trailing stop belonging to the same trader as T. They became market buys and lifted the offers at 175.82, 176.10 and 176.56.

At 17:03:03 the breaker's five-minute window reached back only to 16:58:03. The fall at 16:56:29 in Act 1 had dropped out, but the low reopening price of 165.24 at 16:59:42 was still in the average. The reference was now **167.44**. The trade at 176.01 was 5.1 % *above* it: **COP was halted a fourth time**, this time on the way up. The same averaging that had made the fall look abrupt now made the recovery look abrupt.

The halt was still running when the closing auction began at 17:05:12. Under the rule that the close ends every breaker halt, COP went into the closing auction and closed at **176.57**, almost exactly where it had stood before Act 1.

Follow one participant through the day. In Act 1, a trader's sell stop at 172.01 triggered and was cancelled for want of buyers. During the halt the same trader entered a sell limit and sold 45 shares in the reopening auction at 165.24. In Act 4 the trader's buy stop at 171.93 triggered, and the resulting market order bought 19 shares at 175.82. The trader sold low and bought back high within four minutes, while the stock went round in a circle. Every one of the trader's orders was protection.

## The decisions hidden in each step

Each act turned on a choice that someone designing an exchange has to make, often without realising it is a choice:

| Question | Choices | What the reference exchange does | Effect in this story |
|---|---|---|---|
| In which order do triggered stops run? | First in, first out; newest first; by price; by entry time | First in, first out | Decided whether the trade at 171.85 happened (Act 3) |
| What price triggers a stop? | Last trade; best bid or offer; auction price included or not | Last trade, auction trades included | The auction print 165.24 woke S1 and S2 |
| How is an auction tie broken? | Lowest; highest; closest to reference; side of the surplus | Most volume, then least surplus, then lowest | 165.24 instead of 167.26: the cascade or none |
| What does a market order do with no counterparty? | Cancel; rest at a protected price; reject | Cancel the remainder | Five market sell stops cancelled in Act 1 |
| What is the breaker's reference? | Last trade; average over a window; last auction | Five-minute average | Made the recovery in Act 4 look like a jump |
| Can an auction trade trip a breaker? | Yes; no | No | 165.24 (about −6 %) did not halt; 167.26 (−4.7 %) did |
| When does the breaker look at a trade? | During the cascade; after it | After matching | The trade at 171.85 happened although the halt was already due |
| What happens to a halt at the close? | Continues; ends; instrument skips the close | Ends; joins the closing auction | COP closed at 176.57 instead of staying halted |
| What do halts do to quotes? | Cancel; keep | Cancel market-maker quotes | The market maker came back with a new, stale quote (Act 4) |

None of the answers in the third column is wrong. Several real venues answer the same questions differently, and all of them are defensible. The point is that **the behaviour of the market is the product of all the answers together**, and nobody can predict that product by reading the rules one at a time.

## In real markets

The same mechanics have shaped real market events, at far larger scale.

On **24 August 2015**, US markets opened in turmoil after a sharp fall in Asia. The SEC's staff counted **1,278 Limit Up-Limit Down trading pauses** that day: 1,058 in 327 exchange-traded products and 220 in 144 other stocks, while only eight members of the S&P 500 paused at all [SEC Staff, *Research Note: Equity Market Volatility on August 24, 2015*, December 2015]. Many products paused, reopened and paused again, like COP. The NYSE's own review noted that large numbers of retail market orders reached the exchanges that morning, adding to the selling pressure [NYSE, *Strengthening U.S. Equity Market Structure*]. A stop-loss order that triggers is exactly such a market order, sent into whatever book is left.

The **6 May 2010 Flash Crash**, described in the *Order Types* chapter, showed the market-order half of the problem: when liquidity disappears, a market order trades at whatever price is left, sometimes a penny.

## Lessons for system developers

1. **Specify the order of everything.** "Triggered stops execute" is not a specification. Which ones, in what order, against which book, and when the breaker looks are all part of the rule. Write them down, number them, and make every implementation (the engine, the test model, the documentation) follow the same text.
2. **Make the engine deterministic and replayable.** Only because every input and every output was in the audit trail could I reconstruct these four milliseconds at all, and find that two careful implementations disagreed. The *Determinism, Replay, and Persistence* chapter explains how.
3. **Test the combinations, not just the rules.** Each rule here had passing unit tests. The disagreement surfaced only in a long run with hundreds of traders, checked against an independent model. Long simulated runs and independent models find what example-based tests cannot.
4. **Treat thin books as the normal case after a halt.** Halts and auctions empty the book. Market orders and triggered stops arriving just after a reopening meet a book that may be one-sided.
5. **Check your parameters against your time scale.** A halt length and a reference window that suit a real trading day behaved very differently in a day compressed 24 times. Every duration in a market's rules is tuned to some idea of time.

> **Key idea:** In an electronic market, many simple, individually correct rules act on each other within a millisecond. Which trades happen can depend on details no participant sees: the order of a queue, a tie-break, the moment a check is made. Specify those details precisely, make the engine deterministic, and test the rules together, because no one can reason out their combined effect one rule at a time.
