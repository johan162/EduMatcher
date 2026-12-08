# The Opening and Closing Auction


On many equity exchanges, the regular session begins and ends with a **call auction** (also called a **fixing**). Unlike continuous trading, which matches orders as they arrive, the auction brings eligible orders together for a batch match at one price. That match is called the **uncross**. An auction can collect orders while a separate session is trading, or, as at the close, while regular continuous trading is still under way.

## The Problem an Auction Solves

Imagine important news arrives overnight. Many participants have new orders to submit. If the exchange simply opened and started matching immediately, the first orders to meet would set the first trade price, before much of that interest had arrived.

Instead, exchanges run an **opening auction**:

1. **Collect orders.** During the pre-open period, participants submit orders for the opening auction. A bid can overlap an ask without triggering a trade: the auction waits for the uncross. Depending on the venue, regular orders eligible for the auction can join auction-only orders. Entry, amendment and cancellation may have different cut-offs.

2. **Choose a price.** At the uncross, the exchange evaluates the eligible interest at valid prices. A common rule is to maximise the quantity that can trade, subject to the venue's price protections, then break ties. The selected price is the **clearing price** (also called the **equilibrium price** or **auction price**).

3. **Allocate fills.** A buy can fill at the clearing price only if it is willing to pay that much; a sell can fill only if it is willing to accept that much. If one side has more eligible quantity, the venue's allocation rules decide which orders on that side fill. Every fill uses the same clearing price.

4. **Handle what is left.** Auction-only orders cannot carry into continuous trading. An unfilled regular order, or the remainder of a partial fill, can carry over only if its instructions and the venue's rules allow it.

The opening price is thus based on the eligible interest present at the uncross, not just the first pair of orders to meet. Arrival time can still matter for allocation among orders at the same price.

## Finding the Equilibrium Price

Start with a simple **maximum executable volume** auction. At each candidate price, count **shares, not orders**:

- **Buy quantity:** shares in eligible buy orders with limits at or above that price, plus eligible market buys.
- **Sell quantity:** shares in eligible sell orders with limits at or below that price, plus eligible market sells.

Executable volume is `min(buy_quantity, sell_quantity)`. Count the matched shares once: a trade of 100 shares uses 100 from each side but adds only 100 to volume. The **signed imbalance** at a price is `buy_quantity − sell_quantity`: positive for excess buys, negative for excess sells. This counts only eligible interest at that price, not every unfilled order in the book.

**A worked example.** Assume $1 ticks, no auction price protection binding, and only these eligible orders:

*Buy orders:* 500 shares at $152, 1,000 shares at $151, 800 shares at $150

*Sell orders:* 600 shares at $150, 900 shares at $151, 800 shares at $152

The equilibrium algorithm evaluates each candidate price:

| Candidate Price | Buyers willing to pay ≥ price | Sellers willing to accept ≤ price | Executable (min) |
|---|---|---|---|
| $150 | 500+1,000+800 = 2,300 | 600 | **600** |
| $151 | 500+1,000 = 1,500 | 600+900 = 1,500 | **1,500** ← maximum |
| $152 | 500 | 600+900+800 = 2,300 | **500** |

The equilibrium price is **$151**, the single price at which the most volume (1,500 shares) can trade. At $151, buy and sell quantities are equal, so all the eligible interest at that price fills. The buyer who bid $152 pays only $151, $1 per share better than its limit. The seller who asked $150 receives $151, $1 above its minimum. The 800-share buy at $150 and the 800-share sell at $152 do not qualify at the clearing price. If both are regular orders allowed to carry over, the continuous book opens with a best bid of $150 and a best ask of $152.

It helps to see the table as two curves. As the candidate price rises, cumulative buy quantity can only stay the same or fall; cumulative sell quantity can only stay the same or rise. Executable volume is the smaller of the two. In this example it peaks where the curves meet, but the winner need not have equal buy and sell quantities.

![The worked example as curves. Blue: shares buyers will take at each price or higher. Red: shares sellers will give at each price or lower. The orange bars show the executable volume min(buy, sell), which peaks at $151, where both curves stand at 1,500 shares.](assets/auction-equilibrium-small.png)

**When two or more prices tie.** There is no universal tie-break sequence. A common next step is to minimise the *absolute* imbalance. Some rules also use the side of the imbalance or the distance to a reference price. The venue must define the candidate prices, the order of the tests, and how any final tie is resolved.

For a small tie example, replace the book with bids for 500 at $152 and 200 at $150, and an ask for 500 at $150. At $150, $151 and $152, 500 shares can trade. At $150 there are 200 excess buys; at $151 and $152 the imbalance is zero. Minimising the imbalance drops $150 but still leaves two prices. Assume all three ticks are candidates, even though no order is priced at $151. If the next rule is to choose the price closest to a $151 reference, the auction clears at **$151**. The volume formula alone could not tell you that.

**Price protections and no-trade outcomes.** A venue may limit the prices at which an auction can execute, or delay the uncross if its result fails a price check. If no eligible buy and sell interest can match, there is no auction trade. The opening can be set on a quote where the rules allow it; at the close, a separate fallback rule can establish an official price without an auction print. Neither an indicative price nor a fallback price is a fill.

## Who Fills at the Clearing Price?

Go back to the first book. Replace the 1,000-share bid at $151 with two bids at that price: one for 700 shares that arrived first and one for 500 that arrived later. At $151 there are now 1,700 eligible buys and 1,500 eligible sells. At $150 only 600 shares can trade; at $152 only 500 can trade. The auction still clears at **$151 for 1,500 shares**, but there is a buy imbalance of 200.

Assume the auction allocates these limit orders by price, then by time at the same price:

| Buy order | Fills at $151 | Unfilled |
|---|---:|---:|
| 500 at $152 | 500 | 0 |
| 700 at $151, earlier | 700 | 0 |
| 500 at $151, later | 300 | 200 |
| 800 at $150 | 0 | 800 |

Both eligible sellers fill: 600 shares from the $150 ask and 900 from the $151 ask, all at $151. The later $151 buyer fills only 300 because there are only 300 eligible shares left to sell when its turn comes. The $150 buy and $152 sell did not qualify at that price and do not count towards the 200-share imbalance.

If the later bid is a regular order allowed to carry, its remaining 200 shares rest at its original limit of $151. If it is an auction-only bid, those 200 shares expire instead. Assuming the $150 bid and $152 ask can both carry, the continuous book opens at $151 bid / $152 ask in the first case and $150 bid / $152 ask in the second. Real venues can prioritise different order classes ahead of time; use the exchange's allocation rule, not the continuous book's queue rule by default.

## What Participants See Before the Uncross

Many venues publish **indicative prices** and **imbalance information** while orders are still arriving. The feed may show paired shares, the side and quantity of the excess, and an estimate of where the auction could trade. These are snapshots, not promises of a price or a fill. The feed may calculate paired shares and imbalance at a published **reference price** that differs from the indicative clearing price. It can also report at fixed intervals rather than after every order. On NYSE, closing imbalance publication begins at 3:50pm Eastern and can update every second until the security closes [NYSE, *Opening and Closing Auctions* fact sheet].

## Auction-Only Order Types

Auctions add a small, specialised vocabulary of their own. Some instructions are an ordinary market or limit order with an auction-only lifetime; others change how an order is priced or allocated. What matters to the engine is when an order is eligible, how it is ranked, and what happens to its remainder, not how the protocol names it.

**Market-on-Open / Market-on-Close (MOO / MOC).** An instruction to participate in the opening or closing auction without specifying a limit price. An eligible MOC buy contributes buy quantity at every candidate price; an eligible MOC sell contributes sell quantity. Neither guarantees a fill: a market order can still go unfilled or fill only partly if there is not enough opposing interest under the auction's rules.

**Limit-on-Open / Limit-on-Close (LOO / LOC).** The same idea with a price limit. An LOC to buy at $151 can execute at $151 or lower, never higher. If the auction clears at $150, it can fill at $150; if it clears at $152, this order cannot fill. An LOC sell has the opposite constraint. As with market-on-close, any unfilled quantity is limited to the auction, not carried into a post-close book.

**Imbalance-only orders (IO).** Nasdaq uses priced IO orders to supply liquidity against eligible auction interest. The opening and closing crosses have different rules for relating an IO order to the prevailing quote. At the close, for example, an IO buy priced above Nasdaq's best bid at the cross is adjusted down to that bid; an IO sell priced below Nasdaq's best offer is adjusted up to that offer [Nasdaq, *Closing Cross FAQ*]. The order can still miss the cross if its effective price does not qualify. The latest published imbalance is not a promise that an IO order will trade.

**Closing Offset orders (CO).** An NYSE CO is a limit order that yields to other closing interest and can execute only to offset a remaining imbalance. NYSE does not require it to offset the *published* imbalance at entry. A CO sell can be accepted even when the last update shows a sell imbalance, but it needs an eligible buy imbalance to get a fill [NYSE, *Opening and Closing Auctions* fact sheet].

**Why these types need dedicated handling.** In the simple model above, an eligible market order contributes quantity on its own side at all candidate prices; a limit order contributes only at prices its limit permits. For special offset orders, the venue also specifies when they enter the price calculation, how their effective prices are set, and what they may match against. Do not implement a generic second pass that takes a published imbalance, adds offset orders and reruns the uncross. Price formation, allocation and feed calculations are separate rules.

**A note on cut-off times.** NYSE uses 3:50pm Eastern as its regular MOC/LOC entry cut-off. After that, it accepts new MOC/LOC orders only on the opposite side of the designated significant MOC/LOC imbalance, and ordinary amendments and cancellations are no longer allowed. This is not a freeze on all closing interest, and the significant imbalance used for entry is not just any imbalance update a participant sees. Verify entry, amendment and cancellation deadlines separately in the current rulebook [NYSE, *Opening and Closing Auctions* fact sheet].

## The Named Crosses: Opening Cross and Closing Cross

Real venues give their auctions names. The names identify specific rules for which orders enter, which prices are allowed, who fills, and what the venue publishes. The two examples below use the same single-price idea without implementing identical auctions.

**The Nasdaq Opening Cross and Closing Cross.** Nasdaq runs two electronic crosses and disseminates auction information through its **Net Order Imbalance Indicator (NOII)**. In the closing feed, the *near* indicative price takes eligible continuous-book interest into account; the *far* indicative price uses closing interest only. They can differ because they describe different sets of orders. The Closing Cross normally sets the **Nasdaq Official Closing Price (NOCP)** when it executes for a Nasdaq-listed security [Nasdaq, *Opening and Closing Crosses*; *Closing Cross FAQ*].

**NYSE and the Designated Market Maker.** The **Designated Market Maker (DMM)** facilitates the opening and closing auction for each assigned security under NYSE's rules. The scheduled time is when the process begins, not a guarantee that every security opens or closes at exactly that instant. NYSE's opening fact sheet describes both algorithmic and manual openings, and allows an opening on a quote when there is no crossing interest [NYSE, *Opening and Closing Auctions* fact sheet].

## The Closing Auction

At the open, the auction hands off to the regular session. At the close, closing-only orders can accumulate while continuous trading is still running. At the cutover, the engine determines which orders and quantities remain eligible for the batch: a continuous order already filled before the cutover cannot also trade those shares in the auction. The engine runs the uncross, expires auction-only remainders, and handles any surviving regular orders under the end-of-session rules. There is no automatic handoff to after-hours trading.

**Why the closing print matters.** Closing prices are used in fund valuations, performance benchmarks and some derivatives settlement rules. Index funds often trade in the auction on rebalancing days to reduce tracking error against a benchmark based on closing prices. BMLL estimates that US equity closing auctions matched about $50 billion in **notional** value (price times shares) on a typical day in 2024, roughly 9% of daily traded value. On the Russell reconstitution day of 28 June 2024, more than 34% of the day's traded value for a sample of major Russell 1000 additions went through the closing auction. That figure is for the sample, not the whole US market [BMLL, *Into the Close*, 2025].

## Manipulating the Close, and Why the Auction Is Policed

Because so much value references the closing price, the close is a standing target for manipulation. **Marking the close** means trying to move that benchmark artificially. The relevant trading can take place in the auction or in the continuous market leading up to it. A large order or a sharp change in the closing price is not proof by itself: an index rebalance can generate both for legitimate reasons.

Imbalance publication can attract offsetting interest, and price protections can bound where an auction trades. Neither prevents manipulation on its own. Surveillance needs the sequence of orders, amendments, cancellations and executions, including relevant continuous trading before the uncross, to reconstruct what happened and distinguish suspicious behaviour from normal demand.

> **Historic Note: Marking the Close by Algorithm, Athena Capital, 2014**
>
> In October 2014 the U.S. Securities and Exchange Commission settled charges against **Athena Capital Research** over manipulation of Nasdaq-listed stocks' closing prices in 2009. According to the SEC's order, the firm took positions in the closing auction and used aggressive trades in the final seconds of continuous trading to move closing prices in its favour. Athena agreed to pay a $1 million penalty without admitting or denying the findings. The lesson for exchange developers is that an auction's own order log is not enough: the events immediately before the auction can help explain the closing result. [U.S. Securities and Exchange Commission, *In the Matter of Athena Capital Research, LLC*, Administrative Proceeding File No. 3-16199, 16 October 2014; SEC press release 2014-229.]

**For the developer: make the cutover replayable.** A cancel and an uncross can appear to have the same timestamp. The event order, not the displayed time alone, must settle whether the cancel changed the eligible book. Record the cutoff and uncross events in sequence with the orders, retain the reference inputs and rules used to select the price, and reconcile the result: total buy fills must equal total sell fills, every fill must use the clearing price, and each remainder must carry or expire according to its instructions.

> **Key idea:** Price selection tells you *where* and *how much* can trade; allocation tells you *who* trades. The auction is not finished until the engine has also handled the remainders. That sequence is common to the opening and closing examples here; eligibility, tie-breaks, priority and cut-offs are venue rules.
