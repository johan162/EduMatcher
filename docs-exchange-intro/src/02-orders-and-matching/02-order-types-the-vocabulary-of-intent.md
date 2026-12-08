# Order Types, The Vocabulary of Intent

The type of an order describes the conditions under which it should execute. Understanding order types is fundamental to understanding exchange system code, because the matching engine has different logic for each type.

## Limit Orders

A **limit order** says: "I am willing to trade at this price or better, but no worse."

- A buy limit order at $150.30 says: "Fill me at $150.30 or cheaper, but never at $150.31 or higher."
- A sell limit order at $150.35 says: "Fill me at $150.35 or higher, but never at $150.34 or lower."

The word "limit" refers to the price limit the participant is imposing. Any quantity an incoming limit order cannot fill immediately at an acceptable price **rests** in the order book, provided its time-in-force allows it to rest. For example, an immediate-or-cancel order cancels that remainder instead (see the next chapter). Resting orders are also called **passive orders**: they wait for another order to trade with them.

Limit orders are by far the most common order type in most markets.

### You Trade at the Resting Order's Price

An important and often surprising behaviour in the continuous limit order book used in this book: **an incoming limit order that crosses an ordinary resting limit order trades at the resting order's price, not at its own limit price**. An auction works differently: it sets a single clearing price for the orders it matches.

Example: the best ask is $150.30 (someone is selling at $150.30). You submit a buy limit order at $150.40. Your order says "I am willing to pay up to $150.40", but since the best available seller is only asking $150.30, you trade at $150.30, $0.10 per share better than your limit. Your limit of $150.40 was the *worst* price you were willing to accept, not the target.

This applies in both directions:

- A buy limit at $150.40 crossing a $150.30 ask → fills at **$150.30** (better for the buyer)
- A sell limit at $150.25 crossing a $150.30 bid → fills at **$150.30** (better for the seller)

The limit price is a *floor* for sellers and a *ceiling* for buyers. The actual execution price is set by the resting order, and it will always be at least as good as the limit.

### Price Improvement

Traders sometimes loosely call that $0.10 "improvement over the limit", but in the industry the term **price improvement** means something narrower: a fill at a better price than the best price publicly quoted at that moment. If the best displayed ask across the market is $150.30 and your buy order fills at $150.28, you received $0.02 of price improvement. This happens when your order meets hidden liquidity inside the spread, for example a midpoint order (described later in this chapter), or a market maker who chooses to fill you at a better price than its public quote.

Price improvement matters for execution quality analysis. In the US, SEC Rule 605 requires covered firms to publish monthly execution-quality statistics, including measures of price improvement relative to the **national best bid and offer** (NBBO). The NBBO is the consolidated best eligible displayed bid and offer, not necessarily the best price at the venue that executes the order.

## Market Orders

A **market order** says: "Trade now at the best available prices." The participant sets no limit price, though the venue may apply price protections of its own. In continuous trading, the order takes eligible resting liquidity, starting at the best available price.

Market orders prioritise immediacy over control of price. Even during normal continuous trading, they can fill partially or not at all: the other side may be too thin, or a price band may prevent the next fill. During a trading halt there is no immediate execution; what happens to the order depends on the venue's rules.

**The slippage danger in thin markets.** If you submit a market buy for 10,000 shares but only 100 shares are available at the best ask, the order takes those first, then moves to more expensive levels until it fills or runs out of eligible liquidity. The gap between the price you expected and the price you actually paid is **slippage**. The effect your own buying has on prices, for example by consuming the cheapest offers and moving the best ask higher, is **market impact**. It is one reason for slippage, but prices can also move before your order arrives.

The **Flash Crash** of 6 May 2010 shows how extreme the result can be when liquidity disappears. The joint SEC/CFTC report describes a fund starting an algorithm at 2:32pm Eastern time to sell 75,000 E-mini S&P 500 futures contracts (about $4.1 billion). The algorithm targeted 9% of the previous minute's trading volume, without adjusting for price. This was a programme that sent orders over time, not one giant market order. As selling pressure mounted and liquidity fell, CME's *Stop Logic* paused E-mini execution for five seconds at 2:45:28pm. Some individual equities briefly traded at $0.01 or $100,000 as orders reached extreme quotes in depleted books [SEC/CFTC, *Findings Regarding the Market Events of May 6, 2010*]. US regulators subsequently introduced or revised safeguards including single-stock price bands and market-wide circuit breakers.

Because they have no price to wait at, market orders cannot rest in the book. On most equity venues, any part that cannot immediately fill (for example, because there are no sellers at all) is cancelled. Some futures venues instead protect the market order with a price limit: CME Globex, for example, converts market orders into limit orders at a "protection" price a set distance from the best price, and any unfilled remainder rests at that limit.

## Stop Orders

A **stop order** sits dormant until its price reference reaches or passes a specified trigger level (the **stop price**). The trigger reference is part of the venue or broker's rule: it may be the last trade or, for a quote-triggered variant, a specified bid or offer. When triggered, the order becomes eligible for execution under its resulting order type. The stop price is a trigger, not a promised execution price.

- A **stop-loss order** is a sell stop: "If the price falls to $145, automatically sell for me." Used by investors to automatically exit a losing position and limit further losses.
- A **buy stop** triggers when the price rises to the stop price. Used to enter a position on upward momentum: "If the stock breaks above $155, buy it, that confirms the uptrend."

Stop orders do not sit in the regular bid/ask book, they are held in a separate dormant queue and injected into the book only when triggered. It is worth noting that stop orders are not universally supported natively at the exchange level: some exchanges handle stops internally as described here; others leave stop order logic to brokers or client-side systems, sending only the resulting limit or market order to the exchange once the trigger is reached. The exchange system you are building handles stops natively, this is a deliberate design choice.

A triggered stop trades, and its trade can trigger the next stop. Such a **stop cascade** looks simple, but it interacts with circuit breakers and reopening auctions in ways that are hard to foresee: the order in which the engine runs the triggered stops can decide which trades happen at all. The last chapter of Part III, *When Simple Rules Collide, Anatomy of a Stop Avalanche*, follows one such cascade millisecond by millisecond, once the auctions and risk controls it depends on have been introduced.

## Stop-Limit Orders

A **stop-limit order** is a stop order that, when triggered, converts to a **limit order** rather than a market order. This gives the trader price protection but introduces the risk of non-execution.

Example: A sell stop-limit with a stop price of $145 and a limit price of $144. When the trigger is reached or crossed, the order converts to a sell limit at $144. It will only execute at $144 or better. If the best eligible bid has already dropped to $140, the sell limit cannot trade and may rest at $144. A plain sell stop would instead become a market order and could trade at $140, if eligible buyers are there.

Neither is universally better: the stop-market prioritises getting out quickly, while the stop-limit sets the worst price the trader will accept. Neither guarantees a fill.

## Trailing Stop Orders

A **trailing stop** is a stop order with a twist: the stop price automatically adjusts as the market moves in a favourable direction, but freezes when it moves against the position.

Example: You bought shares at $150, which is also the reference price when you place the sell trailing stop. You set an offset (also called the **trail distance**) of $5.00. The stop starts at $145. If the price rises to $160, the stop rises to $155. If the price then rises to $170, the stop rises to $165. But if the price then falls back to $167, the stop freezes at $165: it cannot move down. A price of $165 or lower triggers the order.

The mechanism that advances the stop in the favourable direction is called the **ratchet**, like a mechanical ratchet that only moves in one direction. The trail offset is stored as a fixed distance, and the ratchet advances by subtracting this offset from each new high-water-mark price.

![The example as a chart. The stop (dashed) trails $5.00 below the highest price reached so far, so it only ever moves up. When the price falls back to $165 the stop fires and becomes a market sell order, which can trade against eligible bids.](assets/order-trailing-stop-small.png)

## How a Trailing Stop Actually Executes

This is a point of frequent confusion, so it deserves careful explanation.

**The trailing stop is not a resting sell order in the book.** In this example, the exchange holds the order outside the active book and uses the last trade price as the trigger reference. The order does not compete with other sell orders or queue behind them. It waits for the trigger.

The question "how can a trailing stop ever execute if there is always a better sell order in the book?" contains a false premise: the trailing stop is not *in* the book. Other sellers at higher prices are irrelevant to it.

**What happens when the stop triggers.** When the last traded price falls to or below the stop price, the trailing stop converts into a **market sell order** and is injected into the book. A market sell order goes directly to the *buy side*, it matches against the best available bid. Other sell orders are completely irrelevant at this point. The market sell does not queue behind limit sells; it sweeps across to the buyers.

To make this concrete with the example above: the stop price has ratcheted up to $165. The price starts falling. At $165.50, nothing. At $165.01, nothing. At $165.00, the stop triggers. A market sell order is born and immediately matches against whatever buyer is sitting at the top of the bid queue. If the best bid is $164.95, the fill occurs at $164.95. The trailing stop has executed.

**The common mental model that causes confusion.** People sometimes imagine the trailing stop as a limit sell order sitting in the book at $165. But a sell limit at $165 could trade *before* the price falls, whenever a buyer is willing to pay $165 or more. If the best bid is $164.95 after the fall, it cannot trade at all against that bid. The trailing stop in this example does the opposite: it waits for the fall, then sends a sell order that can trade below $165.

**The trade-off.** The stop triggers at $165, but if the best eligible bid is $162 when the resulting market order is processed, the first fill can be at $162. If buyers offer only part of the required quantity, the order may fill at several prices or not fill completely. The trigger neither sets a floor nor guarantees that the position will be closed.

Trailing stop logic may run at the exchange, at the broker, or in the trading application. The ratchet is the common idea; the reference price and the order sent on trigger depend on the implementation. A trailing stop-limit, for instance, releases a limit order rather than a market order.

## Iceberg Orders

An **iceberg order** (also called a **reserve order**) is a large order that conceals most of its size. (A **hidden order**, which many venues also offer, goes one step further and shows nothing at all.) It shows only a small visible portion, the **peak** or **tip**, to other participants. When the visible portion is consumed by fills, the order automatically replenishes from its hidden reserve, showing a new peak.

Why would someone want this? If you need to buy 100,000 shares, showing the full size in the book signals your intention to the entire market. Sellers may raise their asks, and other traders may buy in anticipation of demand. That is a reaction to public information, not the same as a broker front-running a customer's order by trading on confidential knowledge of it. Showing only 1,000 shares at a time can reduce the signal, although repeated replenishments can still reveal that someone is trading a large quantity.

The trade-off is **queue priority**: on venues that assign a fresh timestamp on refresh, each new peak goes behind displayed orders already waiting at the same price. Other participants may infer that an iceberg is present from repeated replenishments, but the reserve size is not displayed.

Iceberg orders are widely used by institutional investors and market makers on exchanges like the LSE, Euronext, and Deutsche Börse.

## Hidden Liquidity, Priority Rules, and Midpoint Orders

Different exchanges treat hidden liquidity differently, and the rules matter for developers building order management systems.

**Displayed vs hidden priority:** Where the rules put displayed liquidity first at the same price, the displayed peak of an iceberg can compete with other displayed orders. It is the *hidden reserve*, not the entire iceberg, that lacks displayed priority. For example, if a displayed peak is first in the displayed queue and an ordinary limit order arrives behind it, the ordinary order need not jump ahead of that peak. Check the venue's rules for how the reserve is accessed and ranked.

**Reserve refresh priority:** A peak's priority before refresh and its priority after refresh are different questions. Under the fresh-timestamp rule, once that first peak is exhausted the next peak goes behind the ordinary limit order, even though the original iceberg arrived first. Other venues can assign refresh priority differently.

**Midpoint peg orders:** A **midpoint peg order** is a non-displayed order that uses the midpoint of a specified reference quote (often the NBBO in US equities). A buy peg with a limit cannot pay more than that limit, even if the midpoint rises above it. Execution requires eligible interest on the other side; whether a fresh order or a change to the reference quote can trigger a match depends on venue rules. Midpoint peg orders are common in dark pools and supported by some lit venues, including IEX.

**Why would any counterparty accept this when there are better-priced limit orders in the book?**

Compare each trader with what they could do *immediately*: the buyer would pay the ask, and the seller would receive the bid. When the spread is positive, the midpoint improves on both prices. A trader could instead post a more favourable limit and wait, but there is no guarantee it would fill.

Consider the numbers:

| | Price |
|---|---|
| Best bid (highest buyer) | $150.30 |
| Best ask (lowest seller) | $150.35 |
| **Mid price** | **$150.325** |

A standard market buy fills at the **ask**: $150.35. A midpoint peg buy fills at the **mid**: $150.325. The midpoint peg buyer pays $0.025 *less* per share than if they had bought at the quoted ask.

A standard market sell fills at the **bid**: $150.30. A midpoint peg sell fills at the **mid**: $150.325. The midpoint peg seller receives $0.025 *more* per share than if they had sold at the quoted bid.

Both parties improve on their respective immediate quoted prices by half the spread. That is a comparison with crossing the displayed spread, not with what either trader might earn by waiting for someone to trade at their own limit.

**A worked example.**

An institutional investor wants to buy 200,000 shares of AAPL. The book shows:
- Best bid: $150.30 / 10,000 shares
- Best ask: $150.35 / 10,000 shares
- Mid: $150.325

*Option A, aggressive market order:* In this displayed book, the first 10,000 shares are available at $150.35. The rest must come from higher-priced levels, if there are enough eligible sell orders. Knowing only the best ask and its size, we cannot tell whether all 200,000 shares will fill or what the average price will be.

*Option B, midpoint peg in a dark pool:* The buyer submits a midpoint peg buy for 200,000 shares in a dark pool. The order sits invisible, pegged at $150.325. Separately, a pension fund that wants to sell 200,000 shares submits a midpoint peg sell in the same dark pool.

The dark pool matches them: 200,000 shares trade at $150.325.

- Buyer paid $150.325 instead of $150.35, saving $0.025 × 200,000 = **$5,000**.
- Seller received $150.325 instead of $150.30, gaining $0.025 × 200,000 = **$5,000**.
- The $0.05 quoted spread was split equally. The $10,000 combined improvement is measured against the quoted prices, not against two executable 200,000-share orders at those prices: the displayed quotes were only 10,000 shares deep.

Neither party displayed its order in the lit book or swept its price levels. Both traded inside the spread. The example works because a seller for the full amount happened to be available in the same pool.

**Who uses midpoint pegs?**

Midpoint pegs can suit an institutional investor with a large order who can wait for a counterparty rather than pay the spread for an immediate fill. They are not exclusive to institutions: a broker can also route a retail order to seek a midpoint execution.

**The trade-offs.**

The critical limitation is that **there is no guarantee of execution**. A midpoint peg buy will only fill if a seller willing to trade at the midpoint appears. In a liquid market this may happen quickly. In a thin or one-sided market the order may wait indefinitely. If the market moves strongly against you while you wait, the price rises while you hold a midpoint peg buy, the opportunity to buy at the original mid price may have passed by the time a counterparty appears. The participant must accept that improved price comes at the cost of execution certainty.

The mid price itself moves. An institution submitting a midpoint buy when the mid is $150.325 may find the mid has moved to $150.50 by the time a seller appears. If the buyer set a limit of $150.40, it cannot pay $150.50. The peg supplies a moving reference; the limit, if supplied, still sets the worst acceptable price.

**Midpoint pegs in dark pools vs lit venues.**

In a dark pool, the entire book is hidden, so a midpoint peg buyer and a midpoint peg seller can find each other without either revealing their interest to the lit market. The dark pool operator runs a separate matching process against the midpoint.

On IEX (a lit exchange), a non-displayed midpoint peg can match an incoming order that did not itself peg to the midpoint. Suppose the NBBO is $150.30 bid and $150.35 offered. A seller routes a limit order to IEX at $150.32. That limit permits a trade at $150.325 against a resting midpoint buy: the seller gets more than the displayed bid and the buyer pays less than the displayed ask. IEX's 350-microsecond speed bump delays incoming orders, while updates to its view of the NBBO are not subject to that same delay. This gives IEX time to reprice resting pegs when quotes elsewhere change, reducing the chance of a fill at a stale midpoint.

**The developer perspective.**

The matching engine needs an authoritative reference quote and must update the effective peg when that reference changes, even if the local book has not moved. For a midpoint match it must check the venue's priority and eligibility rules, including the orders' limits and what happens when the reference market is one-sided, locked or crossed. A separate priority queue is one implementation, not a requirement. Compute the midpoint as (best_bid + best_ask) / 2 using the reference quote, and apply the venue's execution-price rules: the exact midpoint can be a valid fill price even when it is not a valid quoted price. The *Tick Sizes and Fractional Ticks* chapter works through the arithmetic.

## Post-Only Orders

A **post-only order** is a limit order with an extra instruction to add liquidity rather than take it on arrival. On a venue with strict post-only behaviour, a marketable order is rejected, cancelled or repriced to rest, depending on the venue's rules. Market makers use it to control how they interact with the book. Whether a subsequent fill earns a rebate or incurs a fee depends on the venue's fee schedule; merely resting earns nothing.

## OCO Orders (One-Cancels-Other)

An **OCO order** is a pair of orders linked so that an execution on one can cancel the other. The precise rule matters: a venue or broker may cancel on the first fill, reduce the other order by the filled quantity, or wait for a full fill. Whether a manual cancellation propagates is also implementation-specific.

Classic use case: You own shares bought at $200. You want to take profit if the price rises to $215, but also automatically cut your losses if it falls to $185. You submit:
- Order A: Sell limit at $215 (take-profit)
- Order B: Sell stop at $185 (stop-loss)
- Linkage: these are an OCO pair

Suppose the linkage cancels on the first fill. If A sells shares at $215, B is cancelled; if B triggers and then sells shares, A is cancelled. A stop triggering and a stop filling are not the same event. These are the two exit orders of a **bracket**: the position is "bracketed" between a profit target above and a stop trigger below, not a guaranteed maximum loss.

OCO links are often maintained by the broker or trading front end. If both orders are live and the broker sends a cancellation only after learning about the first fill, the other can fill before that cancellation takes effect. A matching engine that applies the fill and the cancellation atomically can prevent that race for orders it controls.

## Combo Orders

A **combo order** (also called a **spread order** or **strategy order**) is a single instruction to simultaneously execute orders in multiple instruments. Each component is called a **leg**. [12]

Example: A **pairs trade**, buy 100 shares of AAPL and sell 50 shares of MSFT. The trader is betting that AAPL will outperform MSFT. The two positions may offset some broad market risk, but a share ratio alone does not make the trade market-neutral. Whether both legs can be submitted as a single exchange order depends on the venue.

Combo orders are critical in derivatives markets. On CME, a futures trader might simultaneously buy a March contract and sell a June contract on the same underlying, a **calendar spread**. Eurex offers a rich set of combination strategies for options. (A **call** is an option to buy, a **put** is an option to sell, and the **strike** is the fixed price written into the option.) Popular combinations include straddles (buy a call and buy a put at the same strike), strangles (buy a call and buy a put at different strikes), and butterflies (buy one option at a low strike, sell two at a middle strike and buy one at a high strike).

The execution challenge is **leg risk**: if one leg fills and the other does not, the trader is left with an unintended position. In a native strategy that matches atomically, every filled strategy unit includes all its legs in the specified ratio. An order for ten strategy units can fill only three, but those three are complete combinations. A broker or application that sends the legs as separate orders cannot promise the same result: one leg can fill while the other is still waiting.



