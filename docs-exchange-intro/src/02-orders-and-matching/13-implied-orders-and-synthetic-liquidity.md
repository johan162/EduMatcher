# Implied Orders and Synthetic Liquidity

This concept trips up almost every person who meets a derivatives exchange for the first time, and for good reason: it is the first place in this book where a single incoming order can trade against orders resting in *other* order books. The arithmetic is school-level, but it arrives wrapped in an unusual sign convention, the quantity rules are less obvious than they look, the priority rules are subtle, and the engineering consequences are severe. This chapter therefore climbs in explicit levels. Each level introduces one new idea and works it through with numbers before the next level begins. The numbers carry over from level to level, so read every example even when the idea feels obvious.

By the end of the chapter you should be able to write a correct first-generation implied-matching module: compute implied prices and quantities, execute them atomically, keep them consistent as the books change, and test them. The chapter after this one then asks the obvious follow-up question, *why not imply from implied orders, and from those, and so on?*, and shows why every exchange stops after a few steps.

One promise before we begin, which the rest of the chapter proves over and over: **implied orders do not create liquidity out of nothing.** An implied order is a different *view* of commitments that already rest in other books. It never adds a single lot to the total that can be traded; it only makes existing lots reachable from one more place. Hold on to that sentence. Every level below is, in the end, a demonstration of it.

Here, in one paragraph, is the situation the whole chapter is about. A refinery wants to buy February crude oil. It looks at the February order book and finds it empty. Yet two other traders, one in the January book and one in a book that trades the *difference* between January and February, are between them perfectly willing to sell February. Nothing in the February book says so, and the refinery has no reason to look anywhere else. Implied orders are how an exchange tells the refinery that a seller exists, and lets it trade with a single ordinary order. To show that properly we first need some vocabulary, so the chapter starts with futures (Level 0) and the spread instrument (Level 1), and then returns to the refinery's problem with all the pieces in place.

**The $77 trade at a glance.** Prices here are per barrel; one *lot* is one futures contract.

1. **Two orders are waiting.** A offers to sell 50 January lots at $75.00. B's spread order is for 30 lots: for each January lot B buys, B must sell one February lot at the same time for at least $2.00 more.
2. **The exchange derives a February offer.** A's $75.00 offer lets B sell February at $75.00 + $2.00 = **$77.00**. The engine shows 30 February lots at that price, even though no one placed an order in the February book. Each February lot needs one lot from each resting order, and B's 30 lots are the smaller supply.
3. **One order triggers both trades.** The refinery buys 20 February lots at $77.00. A sells 20 January lots to B at $75.00, and B sells 20 February lots to the refinery at $77.00. Both trades happen together or neither happens. The refinery never trades January.

A has 30 January lots left and B has 10 spreads left, so the implied February offer shrinks to **10 lots at $77.00**. The offer is another way to reach the two resting orders, not an independent pool of lots.

Implied orders are used almost exclusively in futures markets, because that is where one commodity is listed as many closely related instruments: one per delivery month, plus instruments for the differences between months. Everything in this chapter is therefore about futures.

**A map of the chapter.** Each step depends on the ones before it:

- **Level 0** – futures in one page: what a futures contract is, why different months have different prices, and why traders want to trade the difference between them.
- **Level 1** – the spread instrument, its sign convention, and the four things that confuse every beginner.
- **Why implied orders exist** – too many books, too little liquidity, and the seller who is in the wrong book.
- **Level 2** – the developer's model: every order as a vector, and the one rule (add the vectors) from which all implied prices follow.
- **Levels 3 and 4** – the two basic kinds of implied order, worked through trade by trade, and then both again for a wider March/June spread.
- **Level 5** – the promise kept: why implied orders never create liquidity.
- **Levels 6 to 10** – the engineering details: quantities, priority, price improvement, tick rounding and market data.
- **Engineering deep-dive, history, real-world venues and exercises.**

Readers who only want the concept can stop after Level 5. Readers who will build or test a matching engine need all of it.

## Level 0: Futures in One Page

You do not need a finance background for this chapter, but you do need five facts about futures and the people who trade them.

**1. A futures contract is a promise, not a purchase.** A futures contract is a standardised agreement to buy or sell a fixed quantity of something (crude oil, wheat, a stock index) at a price agreed *today*, for delivery on a fixed date in the *future*. Nothing changes hands at the moment of the trade except a good-faith deposit (the *margin*, covered in the clearing chapter of Part III). If you agree to buy, you are **long**; if you agree to sell, you are **short**. If the price later rises, the long side gains and the short side loses the same amount, and vice versa. Futures are a zero-sum game between the two sides of each trade.

Every contract **expires**. Each contract names a delivery month, and trading in it stops shortly before that month begins (for WTI crude, in the second half of the preceding month). Whoever is still long at that point must take delivery of 1,000 barrels per contract at the delivery point in Cushing, Oklahoma, and whoever is still short must deliver them. Most participants never want physical oil: they close their positions, or *roll* them into a later month, before expiry. Rolling turns out to be one of the main reasons spreads exist.

*A note on words.* A **forward** is the same kind of promise as a future, buy or sell at a fixed price on a later date, but usually agreed privately rather than in standardised form on an exchange. In Swedish both are commonly called "terminskontrakt" or "terminer". Because Swedish has one name for what in English are two distinct instruments, keep the context in mind when discussing them; in practice Swedish traders simply use the English terms when they need to avoid ambiguity.

**2. Everything in this chapter uses crude oil.** The running example is modelled on NYMEX WTI Light Sweet Crude Oil futures (symbol CL) at CME Group. One contract, also called one **lot**, covers **1,000 barrels**. Prices are quoted in **US dollars per barrel**, and the minimum price step (the **tick**, see the *Tick Sizes* chapter) is **$0.01 per barrel, worth $10 per contract** [CME Group, NYMEX Rulebook Chapter 200]. So when this chapter says "a price of $75.00", it means $75.00 per barrel, and one lot at that price represents $75,000 worth of oil.

**3. Every delivery month is a separate instrument with its own order book.** January crude and February crude are *different products*: different delivery dates, different buyers and sellers, different prices. An exchange lists many months at once, and each month has its own independent order book exactly like the ones in the *Order Book* chapter. Throughout this chapter we use two of them, **January** (the *near* month, delivered sooner) and **February** (the *far* month). An ordinary order for a single delivery month is called an **outright** order, and its book an outright book, to distinguish it from the spread instruments introduced next. The whole row of listed months for one commodity (January, February, March, and so on, often for years ahead) is called the **strip**.

**4. Different months have different prices, and the difference means something.** Why should a barrel delivered in February cost anything different from a barrel delivered in January? Because between the two dates somebody has to *hold* the oil. Imagine you own an oil tank. You could buy January oil, take delivery, keep it in your tank for a month, and deliver it against a February sale. That costs money: tank rent, insurance, and the interest on the $75 you tied up in each barrel for a month. The total is called the **cost of carry**.

Suppose carrying one barrel for one month costs $2.00. (That is a generous figure, chosen to keep this chapter's numbers round. In calm markets a month of carry is often well below a dollar; when the world is awash with oil and tanks are filling up, it can be far more.) Then:

- If February traded much more than $2.00 above January, say January at $75.00 and February at $80.00, every tank owner would buy January, store it and sell February, locking in $5.00 − $2.00 = $3.00 per barrel without caring at all where the oil price goes next. Their buying lifts January and their selling depresses February until the gap shrinks back towards the cost of carry.
- So when oil is plentiful today, later months usually trade *above* earlier ones, by up to about the cost of carry. A market in this state is said to be in **contango**.
- When oil is scarce today, the opposite happens. Refiners pay a premium to get barrels *now* rather than later, and January trades *above* February. This is called **backwardation**. Storage puts no ceiling on it, because nobody can carry oil backwards in time.

The difference between two months is therefore not noise. It is the market's price for *time*: for having oil in January rather than in February. That price moves for its own reasons, such as tank space running out, a refinery outage or a cold winter, often quite independently of the overall oil price. That is why people want to trade it.

**5. Traders often care about the *difference* between two months more than about either price.** Four common reasons, each with a typical trader:

1. **Storage (carry) trading.** The tank owner above buys the near month and sells the far month at the same time, and earns the difference minus the cost of storage. Whether oil goes to $50 or to $100 does not matter to the tank owner; only the gap between the two months does.
2. **Rolling a position.** Most futures traders never intend to take delivery (fact 1). A fund that wants to stay long oil beyond January's expiry must sell its January contracts and buy February ones before January expires. Doing that as two separate trades exposes it to the market moving between the two fills.
3. **Relative-value trading.** A trader may believe February is too expensive *relative to* January without having any opinion at all on where oil itself is going. The only thing they want exposure to is the difference.
4. **Margin efficiency.** Long January plus short February is largely protected against the overall oil price moving (if oil rises, one month gains roughly what the other loses), so clearing houses require much less margin for the pair than for two unrelated positions. CME's margin methodology grants explicit *intra-commodity spread credits* for exactly this reason.

The naive way to get exposure to the difference is to submit two ordinary orders and hope both fill. That carries **leg risk**: one part fills, the other does not, and the trader is left holding an outright position they never wanted. Exchanges solved this by listing the difference itself as a tradeable instrument, with its own order book. That instrument is where our story starts.

### The cast

The traders in this chapter's examples are not just letters. Each has a reason to be in the market, and knowing that reason makes their orders easier to follow:

| Trader | Who they are | What they want |
|---|---|---|
| A | An oil producer | To sell January oil it will pump, at $75.00 or more. |
| B | A tank-farm owner | To buy January and sell February at the same time, as long as February sells for at least $2.00 more than January costs: $2.00 is B's cost of carry. |
| C | A refinery | To buy February crude for its February production runs. |
| D | A refinery | To buy January crude, at $74.40 or less. |
| E | A producer | To sell February output, at $76.60 or more. |
| F | A fund | To *roll* its long position: swap 10 January contracts for 10 February contracts in one step, before January expires. |

Other letters (G, H, K and so on) are bit players who appear in a single example. The exercises use their own letters.

## Level 1: The Spread Instrument and Its Sign Convention

A **calendar spread** is a single listed instrument whose price is *defined* as the difference between two delivery months. Throughout this chapter we use the convention CME and most futures venues use for calendar spreads:

```
spread price   S  =  Near-month price  −  Far-month price
                     (here: S = January − February)
```

**Buying one spread** means buying one lot of the near month *and* selling one lot of the far month, simultaneously, as one instruction. **Selling one spread** is the mirror image: sell the near month, buy the far month. CME's own description of Treasury calendar spreads states this directly: "buying the calendar spread entails buying the nearby month ... and selling the deferred month" [CME Group, *Treasury Futures Calendar Spreads*, 2016]. Each of the two months inside a spread is called a **leg**: the January leg and the February leg.

A memory hook: a spread is named with the near month first ("Jan/Feb"), and **everything follows the first-named month**. Buying the spread buys the first-named month; the spread price is the first-named month *minus* the second. In the cast from Level 0, tank-owner B *buys* the Jan/Feb spread (buy January, sell February), and fund F, rolling its long position forward, *sells* it (sell January, buy February).

!!! warning "Two meanings of the word *spread*"

    Earlier chapters used "spread" for the **bid-ask spread**: the gap between the best bid and the best ask in one order book. This chapter mostly uses it for a **calendar spread**: an instrument that trades the difference between two delivery months. The two are unrelated, and both appear below. A calendar spread has its own order book, and therefore its own bid-ask spread. When the meaning is not obvious from context, this chapter says "bid-ask spread" or "calendar spread" in full.

### Why this convention makes sense

The convention is chosen so that **buying the spread is a bet that the number S goes up**, exactly as buying anything else is a bet that its price goes up.

Start with what you actually hold. Buying one Jan/Feb spread means you are **long January and short February**. You gain when January rises and lose when February rises. So a rising February is *not* good news for a spread buyer. It is good news only for someone who owns February, and the spread buyer has sold it. What the spread buyer wants is for **January to do better than February**: rise more, or fall less.

Work it through:

- You buy one Jan/Feb spread at S = −$2.00. Concretely, suppose you buy January at $75.00 and sell February at $77.00 (75.00 − 77.00 = −2.00).
- A week later January is $76.00 and February is $77.50, so S = 76.00 − 77.50 = **−$1.50**.
- Your January long gained $1.00 per barrel. Your February short lost $0.50 per barrel. Net: **+$0.50 per barrel**, which is exactly the change in S: (−1.50) − (−2.00) = +0.50.
- Per lot that is $0.50 × 1,000 barrels = **$500**.

Both months rose, but January rose more, and that is all that mattered.

**"But the spread got smaller. Shouldn't its price have fallen?"**

That depends on which meaning of "spread" you have in mind:

| | Before | After | Change |
|---|---|---|---|
| The **gap** between the months (how far apart they are) | $2.00 | $1.50 | narrowed |
| The **spread price** S = Jan − Feb (a signed number) | −2.00 | −1.50 | **rose** |

Both lines describe the same market. On a number line, moving from −2.00 to −1.50 is a move *up*, towards zero, even though the distance between the two months got smaller. The order book, the matching engine and your profit and loss all work with the second line, the signed number S. The first line is only how people sometimes talk about the market.

Don't use "wider" and "narrower" to judge a spread position, because they flip meaning with the sign of S. In contango (S negative), a narrowing gap means S is rising. In backwardation (S positive, January above February), a narrowing gap means S is *falling*. Use one rule instead:

> **Spread buyer's P&L = (S now − S paid) × 1,000 barrels per lot.**
> If S went up, the buyer gained. If S went down, the buyer lost. The sign of S, and whether oil as a whole rose or fell, play no part.

**Three scenarios from the same starting point.**

Start each one with the position above: long January at $75.00, short February at $77.00, S = −2.00.

| Scenario | Jan | Feb | New S | Jan leg | Feb leg | Net per lot |
|---|---|---|---|---|---|---|
| A: January outperforms | 76.00 | 77.50 | −1.50 | +$1.00 | −$0.50 | **+$500** |
| B: both rise equally | 76.00 | 78.00 | −2.00 | +$1.00 | −$1.00 | **$0** |
| C: February outperforms | 75.50 | 78.50 | −3.00 | +$0.50 | −$1.50 | **−$1,000** |

Oil rose in all three scenarios, so the overall oil price tells you nothing. Only the *relative* move of the two months decides the result. Scenario B shows why: when both legs move together, the spread position does not notice. That insensitivity to the overall price is the whole point of trading the spread, and it is why clearing houses give spread positions lower margin (Level 0, fact 5, reason 4). Scenario C is the case where February rising faster helps, but it helps whoever is *short* the spread, not the buyer.

### The four things that confuse every beginner

The convention is logical, but it produces four effects that look wrong the first time you see them. Name them now, and they will not ambush you later.

**Confusion 1: spread prices are routinely negative.** When the far month is more expensive than the near month (a market in **contango**, normal when oil is plentiful and has to be stored, Level 0 fact 4), S is negative. When the near month is more expensive (**backwardation**, when oil is scarce today), S is positive. Both are completely normal. Read S = −$2.00 in plain words as "the market charges $2.00 per barrel to have the oil one month later", the cost of carry from Level 0:

| Spread price | Meaning | A spread *buyer* does, for example |
|---|---|---|
| S = −$2.00 | January trades $2.00 **below** February | buys Jan at $75.00 and sells Feb at $77.00 |
| S = +$0.50 | January trades $0.50 **above** February | buys Jan at $76.50 and sells Feb at $76.00 |

A negative price is not an error code, and your engine must not treat it as one. Nor are negative prices limited to spreads. On 20 April 2020, with storage at the Cushing, Oklahoma delivery point nearly full and the May 2020 WTI contract one day from expiry, May crude *settled at −$37.63 per barrel* [CFTC, Interim Staff Report, November 2020], while the June contract closed at $20.43 [Congressional Research Service, IN11354]. Holders of May contracts were, in effect, paying people to take oil off their hands, and the May/June spread was roughly −$58 per barrel. CME had warned its clearing members in early April that some energy contracts could trade below zero and had opened a test environment for negative prices [CME Clearing Advisories 20-152 and 20-160, April 2020]. Not every system was ready. The CFTC later found that at one large retail broker "negative prices were not displayed to customers and customers were unable to place orders with negative-priced limit orders", and ordered it to pay a $1.75 million penalty plus about $82.6 million in restitution to customers [CFTC press release 8432-21, 28 September 2021]. An assumption of `price > 0`, buried in one validation function, turned out to be an eight-figure bug.

**Confusion 2: "higher" and "better" need care.** −1.50 is *higher* than −2.00. A spread bid of −1.90 is therefore a *better* (more generous) bid than −2.00, and a spread ask of −2.10 is a better (cheaper) ask than −2.00. Price-time priority works exactly as in any other book, provided your comparison operators are signed. Storing spread prices as signed integer tick counts (−200 ticks for −$2.00) makes this automatic.

**Confusion 3: buying the spread *sells* the far month.** A spread *buyer* is a *seller* of February. So a resting spread **bid** is, among other things, a standing offer to **sell** February. This side-flip is the single most important fact in this chapter, and it is where most implementation bugs come from.

**Confusion 4: subtracting a negative number adds.** Because S = Jan − Feb, it follows that Feb = Jan − S. With S = −2.00 and Jan = 75.00, Feb = 75.00 − (−2.00) = **77.00**. Every time you see "minus a spread price" in this chapter, check the sign twice.

> **Sign-convention cheat sheet.** Keep this box at hand; every formula in the chapter follows from it.
>
> - S = Near − Far = Jan − Feb. Rearranged: Feb = Jan − S, and Jan = Feb + S.
> - **Buy** one spread = buy 1 Jan + sell 1 Feb. Profits when S *rises*.
> - **Sell** one spread = sell 1 Jan + buy 1 Feb. Profits when S *falls*.
> - "Higher" always means "further towards +∞": −1.50 > −2.00 > −2.50.
> - The best bid is the *highest* signed price; the best ask is the *lowest* signed price.
> - A spread bid is (also) an offer to sell Feb; a spread ask is (also) a bid to buy Feb.

![The sign convention in one picture. Top: S is the step from the far month (February) to the near month (January). It is negative in contango and positive in backwardation. Bottom: spread prices are ordinary signed numbers, so "higher" means further right, even below zero.](assets/implied-sign-convention-small.png)

> **Convention warning.** Near-minus-far is the norm for calendar spreads on CME, and most futures venues use the same convention, but it is not a law of nature. Inter-commodity spreads, ratio spreads, and some venues' products define their price differently (some as a ratio of legs, some with legs weighted 2:3, and so on). CME's Treasury inter-commodity spreads, for instance, are not quoted as a simple difference of leg prices at all, but as a ratio-weighted difference of each leg's net change since the previous day's settlement [Wilson, CME Group, *Liquidity in implied inter-commodity spread markets*, 2024]. Always read the product's definition before writing a single formula.

### Leg prices

When a spread trades at −$2.00, the clearing house still needs a concrete price for each leg, because positions, profit and loss, and margin are tracked per month. The exchange assigns leg prices using a documented rule. On CME, for example, one leg is anchored to a recent reference price for that month (its latest trade price, a current price indication, or its settlement price) and the other leg is derived so that the two legs differ by exactly the spread price [CME Group, *Treasury Futures Calendar Spreads*]. The spread traders' economics depend only on the difference; the leg prices exist so every system downstream can do per-instrument bookkeeping. We will return to leg prices at Level 9, where they stop being a formality.

## Why Implied Orders Exist

You now know what a spread is and why people trade one. Before any more arithmetic, it is worth seeing the problem that implied orders solve, because once the problem is clear the solution feels almost inevitable. This is the refinery's problem from the start of the chapter, told properly.

### The problem: too many books, too little liquidity in each

A futures exchange does not list one crude oil contract; it lists one per delivery month, often for years ahead. Traders also want to trade the *differences* between months (Level 0 showed why), so the exchange lists spread instruments as well, each with its own order book. Count what that means for a modest strip of 12 monthly contracts: 12 outright books, and up to 12 × 11 / 2 = 66 calendar-spread books if every pair of months is listed. That is 78 books for what is, economically, one commodity.

![Twelve delivery months, and a spread between every pair of them. Each circle is an outright book and each line is a calendar-spread book: 12 + 66 = 78 separate order books for one commodity.](assets/implied-78-books-small.png)

The traders, however, do not multiply. The same population of buyers and sellers is now spread thinly across 78 queues, and each queue can only match orders that happen to arrive in *that* queue. Three symptoms follow, and each will reappear later in this chapter with numbers attached:

1. **Empty or thin books.** A trader who wants to buy a far-dated month may find its book empty. Yet other participants may be perfectly willing to sell that month. They just expressed that willingness as *part* of an order in a different book, so it never shows up where the buyer is looking. The example below shows how that can happen.
2. **Leg risk.** A trader who wants a spread, and finds the spread book empty, can build it by trading the two months separately. Between the two trades the market can move, and the trader may end up with one half of the position and not the other.
3. **Inconsistent prices.** Because nothing connects the books, their prices can drift out of line with each other, creating risk-free gaps that only the fastest arbitrageur can collect.

### An example: the seller who is in the wrong book

The first symptom sounds like a contradiction: how can nobody be offering February if somebody is willing to sell it? The answer is that a willingness to sell February does not have to be a February order. Consider three order books, each a separate queue in the matching engine, and three traders:

| Book | Resting order | Who | What the trader actually wants |
|---|---|---|---|
| January | Sell 50 lots at $75.00 | Trader A, the producer | To sell January oil. |
| Jan/Feb spread | Buy 30 spreads, February at least $2.00 above January | Trader B, the tank-farm owner | To buy January **and** sell February in one go, as long as February sells for at least $2.00 more than January costs, which covers B's cost of storing the oil for a month. |
| February | *empty* | | |

B's order is the storage business from Level 0: take January oil into the tank, deliver it in February, and keep the $2.00 difference to pay for the tank. The point to notice here is that Trader B's order, although it sits in the spread book, *contains a sale of February*. B is a February seller with a condition attached: B will only sell February if B can buy January at the same moment, at least $2.00 cheaper.

Now Trader C, the refinery, arrives, wanting to buy 20 lots of February. C has no interest in January or in spreads and, quite reasonably, looks only at the February book. It is empty. Without help from the exchange, C concludes that nobody will sell February today.

But look at the three books together:

- B is willing to sell February, *provided* B can buy January at the same time for $2.00 less.
- A is willing to sell January at $75.00, so B's condition can be met: B buys January from A at $75.00.
- B can then sell February at $75.00 + $2.00 = **$77.00**, and that is exactly what C wants to buy.

So a February seller at $77.00 does exist. It is just split across two orders in two other books, and neither of them, on its own, looks like a February offer. C should not have to know about the January book or the spread book, and that is precisely the problem. Nothing in C's own book tells C that a seller is available, and even a C who spotted the opportunity would have to coordinate trades in other books to reach it.

An exchange with implied orders does that work for C. It notices that A's January offer and B's spread order *together* amount to an offer to sell February, and it displays that offer in the February book: **sell 30 lots of February at $77.00**, the quantity limited by the smaller of the two ingredients (B's 30 spreads). When C buys 20 lots, the engine executes all three pieces at once: A sells January to B, B completes its spread, and C receives February. From C's point of view it was an ordinary February trade. B's spread order is now partly filled: 20 of its 30 spreads are done, and the other 10 simply stay in the spread book, exactly as any partly filled limit order would. So the February book keeps showing an implied offer of 10 lots at $77.00 for the next buyer. Level 3 works through this exact example in full, once Level 2 has given us the tool to do it precisely.

![The three books and the three traders. The engine shows C an implied February offer built from A's and B's orders. When C buys, the oil moves from A to B (January) and from B to C (February).](assets/implied-wrong-book-small.png)

Notice who actually traded with whom. C never dealt with A. C bought February from B, and B bought January from A. A's role was indirect: B was only willing to sell February if it could buy January at the same moment, so A's January offer was what made B's February sale possible. It was a precondition for C's trade, not a part of it. And notice what did *not* happen: no new oil appeared. The February that C bought came from B, who was willing to sell it all along; the engine merely supplied the January purchase that B's order required. This idea, that implied orders connect existing liquidity rather than create new liquidity, runs through the whole chapter.

On a trading floor, the connection between a spread and its legs could be made by people: a trader who heard a spread bid and an outright offer could combine them mentally and act on both. An electronic order book has no such person. Each book is an isolated queue, unless the matching engine itself connects them. **Implied orders are that connection**: the engine continuously asks "which combinations of orders resting in *other* books would amount to an order in *this* book?", displays the answer, and lets it trade. A 2001 patent filing by the New York Mercantile Exchange describes the purpose in one line: implied orders are generated "to provide order combinations which could not be directly entered into a trading system" [US Patent 7,039,610].

## Level 2: The Developer's Model, Orders as Vectors

The rest of the chapter becomes mechanical, and much easier to implement correctly, once you describe every order with two pieces of information.

**The position vector v.** For each instrument, how many lots does *one unit* of this order buy (+1) or sell (−1)?

**The cash amount c.** How much money (per barrel) does one unit of this order *pay*? A negative c means the order *receives* money.

For the four basic kinds of order:

| Order | Position vector v | Cash paid c (per barrel) |
|---|---|---|
| Buy January at price P | (Jan +1) | +P |
| Sell January at price P | (Jan −1) | −P |
| Buy Jan/Feb spread at price S | (Jan +1, Feb −1) | +S (pays the Jan price, receives the Feb price; Jan − Feb = S) |
| Sell Jan/Feb spread at price S | (Jan −1, Feb +1) | −S |

The one rule that powers everything else is this:

> **Combining orders adds their vectors and signed cash amounts.** If a set of resting orders is executed together, the combined effect on positions is the sum of their vectors, and the signed per-barrel price amounts add too.

Here, `c` is an accounting convention for deriving and checking prices, not the cash paid upfront for a barrel of oil. A futures trade does not transfer the contract's full notional; gains and losses are settled through margin. Keep the two questions separate: the **position vector** says whether the combined order buys or sells, and the signed amount `c` gives the price.

An **implied order** is simply a set of resting orders whose vectors add up to something that *looks like a single order in some other book*. Here is the canonical case. Take one resting January ask at $75.00 and one resting spread bid at −$2.00:

```
  Sell Jan at 75.00          v = (Jan −1)            c = −75.00
+ Buy spread at −2.00        v = (Jan +1, Feb −1)    c = −2.00
  ----------------------------------------------------------------
  Combined                   v = (Feb −1)            c = −77.00
```

![The same addition drawn as blocks. Green is a purchase (+1), red a sale (−1). In the January column the two blocks cancel; what remains is a sale of one February lot for $77.00.](assets/implied-vector-sum-small.png)

The January legs cancel. What remains sells one February lot and receives $77.00: that is precisely **an offer to sell February at $77.00**, even though nobody has placed an order in the February book. This is the complete theory of implied pricing. Everything else in this chapter (quantities, priority, rounding, market data) is engineering around this addition.

**Whose side is this?** The combined vector describes what the *resting group* of orders does together: A and B, between them, sell one February lot and receive $77.00. The trader who trades against that implied quote does the exact opposite: buys one February lot and pays $77.00. Add the incoming trader's vector and cash to the group's and everything comes to zero, which is why every correct implied trade balances (Level 3 checks it line by line).

**Why the words "implied" and "synthetic"?** Nobody typed a February offer. The February price is *implied by* two other prices: it follows from them logically, the way a conclusion follows from two premises. Some venues prefer "synthetic", for the same reason: the offer is built from parts rather than placed by anyone. Both words mean the same thing, and both make the same point as the chapter's promise: the quote is derived from real orders, not added to them.

Two consequences follow immediately and should be memorised:

1. **Implied prices come from adding cash amounts**, so they are *exact* sums and differences of real order prices, no averaging, no estimation.
2. **Legs must cancel against an order on the opposite side.** The January leg of the spread bid (+1) cancels only against a January *sell* (−1). A January *bid* would add +1 to +1 and produce a two-lot January purchase, which is not an order in any book. This is the formal version of "an implied order needs every leg to be executable".

### The six first-generation implied prices

Apply the rule to every pair of orders that can cancel a leg, and exactly six implied quotes appear. To turn a combined vector into a quote, use one reading rule:

> **Reading rule.** Once the unwanted legs have cancelled, read the combined vector v and cash c like this:
>
> - +1 in one outright month: an implied **bid** in that month's book, at price c.
> - −1 in one outright month: an implied **ask** in that month's book, at price −c.
> - (near +1, far −1), the shape of a spread purchase: an implied spread **bid**, at price c.
> - (near −1, far +1), the shape of a spread sale: an implied spread **ask**, at price −c.
>
> **Read the side from the vector, never from the sign of c.** For example, a spread bid at −$2.00 still has a buy-spread vector; the negative price does not turn it into a seller. Once the vector identifies the side, read the quote price from c as above.

The canonical case above is the second line: v = (Feb −1), c = −77.00, so an ask at −c = $77.00. The table below applies the rule to every pair, and is the reference for the whole chapter.

| Implied quote | Ingredients (both must be resting) | Vector check | Formula |
|---|---|---|---|
| Feb **ask** | Jan ask + Spread **bid** | (Jan −1) + (Jan +1, Feb −1) = (Feb −1) | Jan_ask − S_bid |
| Feb **bid** | Jan bid + Spread **ask** | (Jan +1) + (Jan −1, Feb +1) = (Feb +1) | Jan_bid − S_ask |
| Jan **ask** | Feb ask + Spread **ask** | (Feb −1) + (Jan −1, Feb +1) = (Jan −1) | Feb_ask + S_ask |
| Jan **bid** | Feb bid + Spread **bid** | (Feb +1) + (Jan +1, Feb −1) = (Jan +1) | Feb_bid + S_bid |
| Spread **ask** | Jan ask + Feb **bid** | (Jan −1) + (Feb +1) = (Jan −1, Feb +1) | Jan_ask − Feb_bid |
| Spread **bid** | Jan bid + Feb **ask** | (Jan +1) + (Feb −1) = (Jan +1, Feb −1) | Jan_bid − Feb_ask |

*(Reading the "Spread ask" row: the combined vector is (Jan −1, Feb +1), which is what one unit of a spread **sell** looks like; a resting set of orders that together behave like a seller is an **ask**. Its price is −c = −(−Jan_ask + Feb_bid) = Jan_ask − Feb_bid.)*

Check the sign-flip from Confusion 3 in the table: an implied February **ask** is built from a spread **bid**. The rule of thumb: an implied **near-month** (January) quote has the *same* side as the spread order inside it (Jan ask uses a spread ask, Jan bid uses a spread bid), while an implied **far-month** (February) quote has the *opposite* side (Feb ask uses a spread bid, Feb bid uses a spread ask).

The whole table fits in one picture. There are only three books, and any two of them can imply a quote in the third:

![Three books, any two imply the third. Each row highlights one target book (dashed) and the two books whose orders feed it, with the bid and ask formulas for that target.](assets/implied-triangle-small.png)

**Terminology.** CME defines the two families as follows [CME Group Client Systems Wiki, *Implied Orders*]:

- **Implied IN**: "an order CME Globex identifies as existing in the spread market based on orders in the outright market" (the bottom two rows: two outrights imply a spread quote).
- **Implied OUT**: "an order CME Globex identifies as existing in the outright market based on orders in the spread market" (the top four rows: a spread plus an outright imply an outright quote).

A mnemonic: implied **in**to the spread book, implied **out** of the spread book. Informal industry usage is not always consistent, so when reading another venue's documentation, check its definitions rather than assuming.

!!! note "Two spreads can imply a third"

    The examples in Levels 2 and 3 focus on the two combinations just described: a spread plus an outright implies an outright, or two outrights imply a spread. There is another first-generation combination: two calendar spreads that share a month can cancel that leg and imply a third spread. For example, Jan/Feb and Feb/Mar orders can combine to imply Jan/Mar. To force an enhanced understanding this is partly (under adult supervision) left to the reader to work through exercise E18 to discover how, step by step. This is in keeping with the spirit of Richard Feynmann to give the reader "the pleasure of finding thngs out"!

**How to never get a formula wrong.** Do not memorise the table. When you need a formula, write down the two vectors and add them. If the unwanted legs cancel, you have an implied order and its price falls out of the cash sum. If they do not cancel, there is no implied order, however tempting the arithmetic looks. Exercise E2 at the end of the chapter is a deliberate trap built on exactly this point.

## Level 3: Implied OUT, a Complete Worked Example

A spread order plus an outright order jointly produce a quote in a book that may otherwise be completely empty.

**The books before anything happens:**

| Book | Side | Price | Lots | Who |
|---|---|---|---|---|
| January (outright) | Ask | $75.00 | 50 | Trader A |
| Jan/Feb spread | Bid | −$2.00 | 30 | Trader B |
| February (outright) | – | *empty* | – | – |

Trader A, the producer, will sell up to 50 January lots at $75.00 or more. Trader B, the tank-farm owner, will buy up to 30 spreads at −$2.00 or less, meaning B will buy January and sell February whenever February can be sold for at least $2.00 more than January costs.

**The operational question.** Could anyone, right now, firmly *buy* February, even though the February book is empty? Yes. Trader B is willing to sell February, *provided* B can simultaneously buy January $2.00 cheaper. Trader A is willing to sell January at $75.00. Chain the two commitments: B buys January from A at $75.00, so B can sell February at $75.00 − (−$2.00) = **$77.00**. This is row one of the table: implied Feb ask = Jan_ask − S_bid = 75.00 − (−2.00) = 77.00.

**Quantity** is capped by the scarcer ingredient: min(50, 30) = **30 lots**. B only wants 30 spreads, however much January A offers.

The engine therefore publishes in the February book:

| Book | Side | Price | Lots | Source |
|---|---|---|---|---|
| February | Ask | $77.00 | 30 | **Implied** (A's January ask + B's spread bid) |

**Execution.** Trader C, the refinery, submits an order to buy 20 February at $77.00. Matching it against the implied quote requires three fills that happen *together or not at all*:

```{.mermaid width=600}
sequenceDiagram
    participant C as Trader C (Feb buyer)
    participant ME as Matching Engine
    participant A as Trader A (Jan ask 75.00)
    participant B as Trader B (Spread bid −2.00)

    C->>ME: BUY 20 FEB @ 77.00
    Note over ME: Implied Feb ask 77.00 × 30 found.<br/>All three fills validated, then committed atomically.
    ME->>A: Fill 1: A SELLS 20 JAN @ 75.00 (to B)
    ME->>B: Fill 2: B BUYS 20 SPREADS @ −2.00
    ME->>C: Fill 3: C BUYS 20 FEB @ 77.00 (from B)
    Note over ME: Three trade prints: JAN 20@75.00,<br/>SPREAD 20@−2.00, FEB 20@77.00
```

Check that every party got exactly what its order asked for, and nothing it did not ask for:

- **A** sold 20 January at $75.00, precisely A's limit.
- **B** bought 20 spreads at −$2.00: long 20 January at $75.00 and short 20 February at $77.00; 75.00 − 77.00 = −2.00 ✓. B's margin is computed on the much smaller spread risk.
- **C** bought 20 February at $77.00, precisely C's limit. C need not know, and on most venues cannot tell from the fill, that the counterparty's February sale was part of a spread.

And check the vector bookkeeping: A's (Jan −20), B's (Jan +20, Feb −20) and C's (Feb +20) sum to zero in every instrument, and the cash sums to zero too. Using "cash paid" per barrel: A pays −(20 × 75.00) = −1,500, C pays +(20 × 77.00) = +1,540, and B pays 20 × (−2.00) = −40, that is, B *receives* the $2.00 difference on each of its 20 spreads. −1,500 + 1,540 − 40 = 0 (multiply by 1,000 barrels per lot for real dollars). Nothing was created and nothing was lost. Every correct implied execution balances to zero like this, and your test suite should assert it.

**The books after the match:**

| Book | Side | Price | Lots remaining |
|---|---|---|---|
| January (outright) | Ask | $75.00 | 30 *(was 50)* |
| Jan/Feb spread | Bid | −$2.00 | 10 *(was 30)* |
| February (implied) | Ask | $77.00 | **10** = min(30, 10) |

**What happens to B's other 10 spreads?** Nothing dramatic: they stay where they were. B's spread order is an ordinary resting limit order, and, as with any resting limit order (see the chapters on order types and the order book), a partial fill leaves the remainder in the book at the same price and with its time priority intact. After C's trade, B holds a 20-lot spread position and still has a working order to buy 10 more. Three consequences follow:

1. **The implied quote shrinks; it does not disappear.** The engine recomputes the February offer from what is left of its ingredients: min(30 January lots, 10 spreads) = 10 lots at $77.00. The next February buyer can take those 10, or a January/February spread seller can trade directly against B's 10 in the spread book. Whichever arrives first gets them, and once they are gone the implied February offer disappears too.
2. **B is never left half-hedged.** This is why a partial fill is acceptable to B. Each of the 20 spreads B bought came as a complete pair, one January bought and one February sold, both filled in the same atomic event. A partial fill leaves B with *fewer* spreads than wanted, but never with an unmatched January or February leg. That is exactly the leg risk B used a spread order to avoid, and implication does not reintroduce it.
3. **B stays in control.** B can cancel the remaining 10 spreads at any moment. The engine then withdraws the implied February offer, because one of its ingredients has gone.

**What if B would not accept a partial fill?** Fill-Or-Kill (FOK) and Immediate-Or-Cancel (IOC) orders both execute on arrival and never rest in a book, so neither can become an ingredient of an implied quote. They differ in what happens to a partial fill: **FOK** fills the entire quantity or none; **IOC** fills whatever is immediately available and cancels the remainder. A resting order, by contrast, may be partially filled, with its remaining quantity left in the book. A trader who wants all 30 spreads or none can wait until 30 lots are available, implied or real, and then send a FOK order.

## Level 4: Implied IN, Two Outrights Produce a Spread Quote

Now the other direction: the *spread* book is empty, and the outright books are live.

**The books:**

| Book | Side | Price | Lots | Who |
|---|---|---|---|---|
| January (outright) | Bid | $74.40 | 25 | Trader D (refinery) |
| February (outright) | Ask | $76.60 | 40 | Trader E (producer) |
| Jan/Feb spread | – | *empty* | – | – |

Add the vectors: D's January bid is (Jan +1) with c = +74.40; E's February ask is (Feb −1) with c = −76.60. Together: (Jan +1, Feb −1), which is the shape of a spread **buy**, paying 74.40 − 76.60 = **−$2.20**. The two outrights jointly *bid* −$2.20 for the spread.

In words: anyone who wants to **sell** the spread (sell January, buy February) can do it right now by selling January to D at $74.40 and buying February from E at $76.60, which is a spread sale at 74.40 − 76.60 = −2.20.

```
Implied S_bid = Jan_bid − Feb_ask = 74.40 − 76.60 = −2.20
Quantity      = min(25, 40)       = 25 lots
```

Who would want to sell the spread? Trader F, the fund from Level 0. F is long 10 January contracts, January is about to expire, and F wants to stay long oil without taking delivery in Cushing. So F must *roll*: sell its 10 January and buy 10 February. That is exactly one spread sale per lot. F is willing to pay up to $2.20 per barrel more for February than it receives for January, so it sends an order to sell 10 spreads at −$2.20. The spread book is empty, but the implied bid is there. The engine executes atomically:

1. **January fill:** F sells 10 January at $74.40 to D.
2. **February fill:** F buys 10 February at $76.60 from E.
3. **Spread print:** F sold 10 spreads at 74.40 − 76.60 = −$2.20 ✓.

Look at what F holds now. Its 10 long January contracts are gone (sold to D), and it is long 10 February (bought from E). The roll is complete, in one atomic step, with no moment in which F held neither month or both. Without implied functionality F would have had to sell January and buy February as two separate trades, and the price of the second could have moved after the first had filled: the leg risk from Level 0.

D and E each received an entirely ordinary outright fill at their own limit price. Afterwards the January bid has 15 lots left, the February ask has 30, and the implied spread bid is recomputed as 15 lots (min(15, 30)) at −$2.20.

The *opposite* implied quote needs the opposite ingredients. An implied spread **ask** requires a January *ask* and a February *bid* (Jan_ask − Feb_bid). With only D and E in the books, no implied spread ask exists: add the vectors of D and E any other way and nothing cancels.

### A wider spread: March/June

Every example so far has used neighbouring months. Venues also list spreads between months further apart, such as March/June: buy March and sell June in one order (a quarter's worth of storage for a tank owner, or a three-month roll for a fund). The convention does not change: S = March − June, and buying the spread buys the first-named month.

**Which outright books does the engine need to look at?** Write down the spread's vector: (Mar +1, Jun −1). It has entries only for March and June. To cancel one of those legs, an ingredient needs an opposite entry in March or June, which only a March order or a June order has. An April order is (Apr ±1) and a May order is (May ±1). Adding either one cancels nothing, so **April and May play no part in first-generation implication for Mar/Jun**, even though they lie between the two legs in time. A spread book forms a triangle with its two leg months and nothing else, however far apart they are, and the six formulas of Level 2 apply unchanged, with March in January's place and June in February's.

Here is a strip with orders in all four months and on both sides of the Mar/Jun spread. Trader N is a tank-farm owner who will store March oil until June for $6.00 a barrel ($2.00 a month, as in Level 0). Trader Z is a fund rolling a long position from March to June, willing to pay up to $5.70 more for June than it receives for March.

| Book | Bid | Ask |
|---|---|---|
| March | $75.90 × 25 | $76.00 × 30 |
| April | $77.85 × 8 | $78.05 × 12 |
| May | $79.90 × 6 | $80.10 × 9 |
| June | $81.80 × 25 | $82.10 × 15 |
| Mar/Jun spread | −$6.00 × 20 (N) | −$5.70 × 10 (Z) |

The six implied quotes, four OUT and two IN:

| Implied quote | Type | Ingredients | Price | Lots | Compared with the real book |
|---|---|---|---|---|---|
| June ask | OUT | March ask + spread bid | 76.00 − (−6.00) = **82.00** | min(30, 20) = 20 | **better** than the real 82.10 |
| June bid | OUT | March bid + spread ask | 75.90 − (−5.70) = 81.60 | min(25, 10) = 10 | worse than the real 81.80 |
| March ask | OUT | June ask + spread ask | 82.10 + (−5.70) = 76.40 | min(15, 10) = 10 | worse than the real 76.00 |
| March bid | OUT | June bid + spread bid | 81.80 + (−6.00) = 75.80 | min(25, 20) = 20 | worse than the real 75.90 |
| Spread ask | IN | March ask + June bid | 76.00 − 81.80 = **−5.80** | min(30, 25) = 25 | **better** than the real −5.70 |
| Spread bid | IN | March bid + June ask | 75.90 − 82.10 = −6.20 | min(25, 15) = 15 | worse than the real −6.00 |

![The Mar/Jun example. The spread book connects to March and June only; the April and May books are not ingredients of any first-generation implied quote. Two of the six implied quotes beat the real book.](assets/implied-wide-spread-small.png)

An implied quote that is worse than the real book still exists and is still published. It simply trades only after the better real orders have gone. Two of these quotes are the best prices in their books, so trade them one after the other.

**An OUT trade.** A refinery sends an order to buy 15 June at up to $82.05. The best June ask is the implied $82.00 (the real $82.10 is above the refinery's limit), so 15 lots trade atomically:

1. The March seller sells 15 March to N at $76.00.
2. N buys 15 Mar/Jun spreads at −$6.00.
3. The refinery buys 15 June from N at $82.00, $0.05 better than its limit.

Cash per barrel: the March seller pays −1,140.00, N pays 15 × (−6.00) = −90.00 and the refinery pays +1,230.00, which sums to zero. Afterwards the March ask has 15 lots left and N has 5 spreads left, so the engine recomputes. The implied June ask shrinks to min(15, 5) = **5** lots. So does a quote in another book: the implied spread ask also used the March ask, and it shrinks from 25 to min(15, 25) = **15** lots.

**An IN trade.** A second tank-farm owner sends an order to buy 10 Mar/Jun spreads at −$5.75 or lower. The best spread ask is the implied −$5.80 (the real −$5.70 is above the limit), so 10 lots trade atomically:

1. The tank-farm owner buys 10 March from the March seller at $76.00.
2. The tank-farm owner sells 10 June to the June bidder at $81.80.
3. The spread fill prints at 76.00 − 81.80 = **−$5.80**, 0.05 better than the limit, or $50 per lot.

Cash per barrel: −58.00 for the tank-farm owner, −760.00 for the March seller and +818.00 for the June bidder, which sums to zero. The March ask now has 5 lots left, so both quotes built on it shrink again: the implied spread ask to min(5, 15) = 5 lots, and the implied June ask to min(5, 5) = 5 lots.

Four points carry over to every wider spread:

1. **Only the two leg months count.** At generation 1, every spread book has exactly two relevant outright books, however wide it is. The reverse direction is where the work grows: the June book is a leg of *every* spread that contains June, up to 11 of them in a 12-month strip, so one June order can change quotes in all of them. *Engineering Deep-Dive* below counts this fan-out.
2. **The formulas do not care about distance.** Only the names change.
3. **Wider spreads have larger prices.** Three months of carry makes the spread about three times as wide as a one-month spread (−6.00 rather than −2.00). The tick size and the arithmetic are unchanged.
4. **A route through the middle months is a different, deeper construction.** Mar/Apr, Apr/May and May/Jun spread orders together *do* add up to a Mar/Jun spread, because the April and May legs cancel. But that combination uses three real orders, which makes it a second-generation implied quote, and building implied quotes from spreads alone is a subject of the next chapter.

## Level 5: The Promise Kept, Implied Orders Create No Liquidity

It is time to make the introduction's promise precise, because it is the single most important idea in the chapter, and because misunderstanding it leads directly to the most dangerous bugs.

**Argument 1: an implied trade is a trade anyone could have done by hand.** Go back to Level 3. Trader C wanted February and could have assembled it manually, without any implied functionality:

1. Sell 20 spreads to Trader B at −$2.00. (C now: sell 20 Jan, buy 20 Feb. Selling a spread at S has cash c = −S = −(−2.00) = +2.00, so C *pays* $2.00 per barrel on the difference: the February C bought costs $2.00 more than the January C sold.)
2. Buy 20 January from Trader A at $75.00. (C's January sale and purchase cancel.)

C's net result: long 20 February at an effective $75.00 + $2.00 = $77.00 per barrel, the same position and price as the implied trade. The counterparties and trade prints differ: assembling it by hand has C trade the spread with B and January with A; the implied execution has A trade January with B, then B sell February to C. The implied engine did not find any liquidity that was not already reachable. It connects the orders **atomically**, eliminating C's leg risk (the danger that A's January offer disappears between C's two trades) and letting C trade with a single ordinary order.

**Argument 2: the same lot must never be counted twice.** In Level 3's books, A's 50 January lots appear on screens in *two places*: as 50 lots in the January book, and (30 of them) inside the 30-lot implied February ask. It is tempting to add up what the screens show and conclude that 80 lots are for sale. That is wrong. If a January buyer takes all 50 of A's lots, the implied February ask **disappears**, because one of its ingredients is gone. The displayed quantities across related books are *alternative* uses of the same underlying commitments, not additional ones.

**Argument 3: the removal test.** Cancel A's January order and the implied February ask vanishes in the same processing step: there is nothing left to build it from. Cancel B's spread order and it vanishes too. An implied quote that survives the cancellation of one of its ingredients is not a harmless display glitch; it is the engine advertising a price it cannot honour.

**Argument 4: conservation in the arithmetic.** In Level 3, before the match, the system held 50 committed January lots and 30 committed spread lots. After C's trade, it held 30 January lots and 10 spread lots, and C held 20 February lots that each consumed *exactly one* of A's lots and *exactly one* of B's spreads. The vector sum of every trade is zero (Level 3). No lot was ever used twice, and none was conjured.

> **Implied orders move liquidity between books; they never add to it.** Every implied lot is a real lot from a real order, reachable by one more route. When it trades through one route, it is gone from all the others.

!!! note "Questions every first-time reader asks"

    **Is the exchange a party to the trade?** No. In every implied trade, each fill is between two real participants: in Level 3, A and B trade January, and B and C trade February. The exchange never buys or sells for itself and never holds a position. It only finds the combination and executes it. (After the trade, the clearing house steps in between buyer and seller, exactly as for any other trade; see the clearing chapter in Part III.)

    **Who owns an implied order, and can it be cancelled?** Nobody owns it, so nobody can cancel it directly. It disappears by itself as soon as one of its ingredients is filled, amended or cancelled (argument 3 above).

    **Can I place an implied order?** No. You place ordinary orders, outright or spread, and the engine derives implied quotes from them. Your resting orders may become ingredients of implied quotes without you doing anything.

    **Did A agree to trade with a spread trader?** A agreed to a price and a quantity, not to a particular counterparty. On an anonymous order book that is all any order ever promises, so A's fill is an ordinary January fill.

    **Does an implied quote keep its place in the queue?** No. Implied quotes have no time priority, and at the same price real orders trade first (Level 7).

    **Is implication always switched on?** No. Each venue decides, product by product, which kinds of implication run (see *Real-World Implementations*, and the next chapter for why the limits exist).

## Level 6: Quantity Rules, min(), Shared Legs, Depth, and Recomputation

The min() rule from Level 3 generalises, and the generalisation is where implementations start to acquire bugs.

**Shared legs.** Suppose a second spread bidder joins Level 3's original books:

| Book | Side | Price | Lots | Who |
|---|---|---|---|---|
| January | Ask | $75.00 | 50 | Trader A |
| Spread | Bid | −$2.00 | 30 | Trader B |
| Spread | Bid | −$2.00 | 15 | Trader H |

Both spread bids combine with the *same* January ask to imply February asks at $77.00. The correct implied quantity is min(50, 30 + 15) = **45**. Here that happens to equal the naive calculation min(50, 30) + min(50, 15) = 45, which is exactly why the naive calculation survives code review. Now shrink A's order to 40 lots. The correct answer is min(40, 45) = **40**. The naive "pairwise min, then sum" still says 30 + 15 = 45 and over-advertises by 5 lots that do not exist. A's January order is a **shared leg**: every construction that uses it draws from the same 40 lots.

![A shared leg. B's and H's spread bids both need A's January lots. Taking the min of each pair separately and adding the results counts 5 of A's lots twice.](assets/implied-shared-leg-small.png)

The general statement: *the implied quantity is the largest quantity that can be routed through the contributing orders simultaneously, with no order used beyond its own size.* For a single chain that is the smallest ingredient; when chains share an order, the shared order caps their total. (Readers who know graph algorithms will recognise a maximum-flow problem; for first-generation implieds between two months it reduces to the simple sums and mins shown here.)

**Depth beyond the best price.** Books have more than one price level, and so do implied books. Suppose:

| Book | Side | Price | Lots |
|---|---|---|---|
| January | Ask | $75.00 | 10 |
| January | Ask | $75.01 | 20 |
| Spread | Bid | −$2.00 | 15 |
| Spread | Bid | −$2.02 | 10 |

Each implied February lot costs (January ask) − (spread bid), so the cheapest February lots come from pairing the cheapest January lots with the most generous spread bids. The correct implied February ask ladder is built by walking both ladders together, best against best, exactly like a merge of two sorted lists:

| Implied Feb ask | Lots | Built from |
|---|---|---|
| $77.00 | 10 | Jan 75.00 (all 10) with spread −2.00 (10 of 15) |
| $77.01 | 5 | Jan 75.01 (5 of 20) with spread −2.00 (remaining 5) |
| $77.03 | 10 | Jan 75.01 (10 of remaining 15) with spread −2.02 (all 10) |

Total: 25 lots, which equals min(30 January lots, 25 spread lots), as conservation demands. Now compare a naive implementation that pairs every January level with every spread level independently, taking the min of each pair. It would publish $77.00 × 10, **$77.01 × 15**, **$77.02 × 10** (Jan 75.00 with spread −2.02) and $77.03 × 10: 45 lots in total, when only 25 exist. The $77.02 level is entirely fictitious, because the January lots at $75.00 are already committed to the $77.00 level, and the $77.01 level is overstated, because 10 of the 15 spread lots at −2.00 are likewise already used. Buy everything the naive ladder shows and the engine runs out of January oil before the order is filled. Because a correct implied depth ladder is *path-dependent* in this way, venues typically compute and publish only the top one or two implied levels (see Level 10).

**Recompute, never decrement.** After any event that touches a contributing order (a fill, a cancel, an amendment, a new order at a better price), the engine re-derives the affected implied quotes from the current state of the real books. Level 3's post-trade figure (implied 10 = min(30, 10)) is a recomputation, not "30 minus 20". The two happen to agree there, but Exercise E6 shows a case where they do not.

## Level 7: Priority, Real Orders Before Implied Orders

Suppose the February book contains both a real resting ask and an implied ask at the same price:

| February book | Price | Lots | Source |
|---|---|---|---|
| Ask | $77.00 | 5 | **Real**, Trader G, resting since 09:31 |
| Ask | $77.00 | 30 | Implied (A + B, as in Level 3) |

Trader C's order to buy 20 at $77.00 arrives. Who fills?

On CME, the answer for futures is explicit: "Outrights (generation 0) always trades first, then followed by spreads (1st generation)" [CME Group Client Systems Wiki, *Futures Implied Order Matching Priority*], and "implied quantity in futures markets does not have time priority" [CME, *Implied Orders*]. So at the same price, **real orders trade before implied orders**, no matter how long the implied quote has been displayed. C's order therefore fills 5 lots against G (an ordinary two-party trade) and 15 lots through the implied construction (the three-fill atomic execution from Level 3).

The rationale mirrors the displayed-before-hidden logic from the *Order Types* chapter: a participant who committed directly in this book is rewarded ahead of a price that is only a reflection of commitments elsewhere. There is also an engineering benefit: a two-party fill is cheaper and simpler than a multi-book atomic one, so using real liquidity first minimises the expensive path. When several *implied* constructions compete at the same price, CME breaks the tie with a documented sequence of criteria (strategy type, product codes, leg expirations, number of legs, and finally instrument identifiers), not by time. Real-before-implied priority is the CME rule illustrated here, not a universal exchange default; check the relevant venue and product rules.

Two further CME rules are worth distinguishing from the continuous-trading examples in this chapter [CME, *Implied Orders*]:

- **"Implication requires at minimum two orders in related markets in the proper combination."** An implied quote is never built from a single order.
- **"Implied bids do not trade against implied offers."** In the continuous-trading model used in this chapter, a real incoming order aggresses against a resting implied quote; two implied quotes do not match each other. That is not the only way a venue can trigger matching: CME also documents *side-effect trading* when the market enters a trading state, such as at the open. Actual matching triggers and eligibility depend on venue rules and market state.

## Level 8: Price Improvement and Closing Cross-Book Gaps

Implication does not just fill empty books; it can *beat* the real book. Suppose:

| Book | Side | Price | Lots |
|---|---|---|---|
| January | Ask | $74.95 | 40 |
| Spread | Bid | −$2.00 | 25 |
| February | Ask (real) | $77.00 | 60 |

The implied February ask is 74.95 − (−2.00) = **$76.95**, which is 5 ticks ($0.05, or $50 per lot) *better* than the real February ask. An incoming order to buy 20 February at $77.00 fills all 20 at $76.95 through the implied construction, and the real $77.00 seller is not touched. The buyer was willing to pay $77.00 and paid $76.95, better than its limit and better than anything the real February book had to offer.

**Closing gaps that would otherwise be free money.** Now add one more resting order: Trader K bids $76.97 for 10 February lots. Is anything wrong with these books?

| Book | Side | Price | Lots |
|---|---|---|---|
| January | Ask | $74.95 | 40 |
| Spread | Bid | −$2.00 | 25 |
| February | Bid (real, Trader K) | $76.97 | 10 |

Yes: they are **crossed across books**. K will buy February at $76.97, while the January seller and B together will sell February at $76.95. In a single book, a bid above an ask can never rest (the incoming one would have traded). Across books, without implied functionality, it can. And then it is free money for whoever notices first. An arbitrageur could:

1. Sell 10 spreads to B at −$2.00 (sell January at some price p, buy February at p + 2.00),
2. buy 10 January from the January seller at $74.95, and
3. sell 10 February to K at $76.97.

The arbitrageur's January trades cancel, the February trades cancel, and the cash is p − 74.95 + 76.97 − (p + 2.00) = **+$0.02 per barrel**, $20 per lot, with no risk, provided all three fills happen before anyone else acts. (The next chapter redraws these three orders as a closed loop in a graph, where "crossed across books" becomes "a loop whose prices add up to a profit".)

In continuous trading, this state is normally prevented because the last arriving order is matched against eligible implied quotes before it can rest. A venue may also resolve such a cross when the market enters a trading state, as in CME's side-effect trading; the exact behavior depends on its rules and whether implied matching is enabled in that state. Suppose K's bid rested first and B's spread bid is the last of the three orders to arrive. At that moment the engine already publishes an implied spread **ask** built from A's January ask and K's February bid: Jan_ask − Feb_bid = 74.95 − 76.97 = **−$2.02**. B's incoming bid of −$2.00 is willing to pay up to −2.00, and −2.02 is cheaper, so B trades immediately:

1. B buys 10 January from the January seller at $74.95.
2. B sells 10 February to K at $76.97.
3. B's spread fill prints at 74.95 − 76.97 = **−$2.02**, two ticks better than B's limit.

K's bid is now used up, so the implied spread ask disappears, and B's remaining 15 spreads rest as a bid at −$2.00 (where, together with the 30 January lots still offered, they again imply a February ask at $76.95 × 15).

The $0.02 that an arbitrageur would have pocketed goes instead to B, a real participant, as a better price than B asked for. (Had K's February bid been the last order to arrive instead, K would have been the incoming order: it would have bought 10 February from the implied ask at $76.95, and the same $0.02 would have gone to K. Either way, the improvement goes to whichever real order arrives last, because trades happen at the resting side's price.) This is the deeper purpose of implied functionality: it keeps the whole *family* of related books mutually consistent, so that cross-book gaps are closed by the exchange in favour of real participants rather than harvested by the fastest outsider.

There is one limit to this guarantee, and it explains the rule "implied bids do not trade against implied offers". An arriving order is checked only against real quotes and first-generation implied quotes, which means against combinations of at most two other real orders. An implied bid and an implied offer in the same book together involve **four** real orders, one step beyond what a first-generation engine ever checks. Such a pair can therefore be locked or crossed without any bug, and CME states plainly that implied bids "can exist at the same or inverted price levels with implied offers" and do not trade against them [Wilson, CME Group, *Liquidity in implied inter-commodity spread markets*, 2024]. The rule is not a bug guard but a scope boundary: closing gaps that need more real orders than the engine checks is left to participants. The next chapter, which has the tools to look at four orders at once, works through a concrete example and shows why venues do not simply check deeper.

## Level 9: Tick Alignment and Leg Prices, Where Arithmetic Meets Reality

The formulas of Level 2 are exact arithmetic; real books live on price grids. Two complications follow, both descendants of the *Tick Sizes and Fractional Ticks* chapter.

**Spread grids can differ from outright grids.** Some venues list a spread on a finer tick grid than its legs, because spreads move less than outright prices. The moment the grids differ, an implied outright price computed from a spread price may land *between* valid outright ticks. For illustration, take a hypothetical product whose outright tick is 0.25 and whose spread tick is 0.05:

```
January ask        100.00   (valid outright tick)
Spread bid          −0.35   (valid spread tick)
Implied Feb ask  = 100.00 − (−0.35) = 100.35   ← not a multiple of 0.25
```

The engine cannot print a February trade at 100.35. The standard remedy is to **round outwards**, meaning in the direction that is worse for the party trading against the implied quote: an implied ask is rounded *up*, an implied bid *down*. So the implied Feb ask is published at **100.50**. Carruthers' analysis of CME's Treasury inter-commodity spreads describes exactly this rule: "For price-priority purposes, implied prices are rounded outwards to the nearest tick", with direct liquidity at the rounded price keeping priority over implied liquidity [Carruthers, *Inter-Commodity Spreads and Implied Pricing*, 2018].

Who gets the 0.15 difference when someone buys February at 100.50? Follow the money through the construction: the February buyer pays 100.50; A sells January at 100.00; so B's spread executes at 100.00 − 100.50 = **−0.50**. B was willing to buy the spread at −0.35 or lower, and −0.50 is lower, so B receives the 0.15 as a better price than its limit. Every party trades at or better than its own limit, and all prints are on their grids (−0.50 is a valid 0.05 spread tick). Rounding outwards is what guarantees this: it never forces any real order to trade worse than its limit.

Who receives the rounding gain depends on the direction of implication. In the implied OUT example above, the passive spread order (B) receives it. For **implied IN** (a spread quote built from two outrights), both outright orders fill at their own limit prices, so the spread *aggressor* sees the rounded price on screen but effectively trades at the unrounded one, and the gain goes to the aggressor. CME documents exactly this split for its inter-commodity spread markets [Wilson, CME Group, *Liquidity in implied inter-commodity spread markets*, 2024].

Whatever the rounding rule, it must be documented and implemented in **exactly one function**, shared by matching, market-data publication, and clearing. Two components that round differently will disagree about which prices exist.

**Leg prices must land on-tick and inside limits.** Every leg of every implied execution needs a price that is (a) a valid tick for its instrument, (b) consistent with every order involved, so that each spread's legs still differ by exactly its trade price, and (c) inside that instrument's price limits for the session. In the first-generation examples above, the real outright orders pin down the leg prices naturally. In the multi-layer constructions of the next chapter, some legs trade only *between two spread orders*, where no real outright price exists, and the engine must manufacture one by rule. Venues publish these leg-pricing algorithms. An engine that assigns an off-tick or out-of-limits leg price produces trades that clearing systems reject, a far worse failure than refusing the implied match up front.

## Level 10: How Implied Liquidity Appears in Market Data

Participants need to know that implied liquidity exists, and sophisticated participants need to know *which part* of a displayed quantity is implied, because an implied quote can vanish for reasons invisible in its own book (one of its ingredients in another book was cancelled or filled). Venues handle this in one of three ways:

Keep three states distinct: a venue may **calculate** an implied price, **publish** it in market data, and **allow matching** against it under different rules. For example, CME may calculate certain locked or crossed implied quotes without disseminating them, while other market states can make implied quantity unavailable altogether. A displayed quote is therefore not a complete description of every implied price the engine knows about, and venue rules determine which calculated quotes can actually trade.

1. **Publish implied quotes as a separate book** next to the real book. CME's MDP 3.0 market data feed disseminates a "2-deep best bid and ask ... for each implied-eligible futures contract" as a distinct implied book [CME Group Client Systems Wiki, *MDP 3.0 – Implied Book*], and documents how a client should consolidate it with the real book.
2. **Aggregate real and implied quantity** into one displayed number per price level.
3. **Show only the real book**, and let implied liquidity surface only at execution.

To make this concrete, here is the February book from Level 7 as the engine holds it, with a few more resting orders added on both sides: a real ask of 5 lots from Trader G at $77.00, the 30-lot implied ask built from A and B at the same price, one more real ask above it, and two real bids.

| Bid lots | Price | Ask lots (real) | Ask lots (implied) |
|---|---|---|---|
| | $77.05 | 12 | |
| | $77.00 | 5 | 30 |
| 8 | $76.95 | | |
| 15 | $76.90 | | |

Under the three policies, a trader's screen shows the $77.00 level differently:

1. **Separate implied book:** two numbers, "5" in the real book and "30" in the implied book. Many trading screens merge them into one ladder and mark the implied part, for example "5 + 30i".
2. **Aggregated:** a single "35". The trader cannot tell that 30 of those lots will vanish if somebody cancels a *spread* order.
3. **Real only:** "5". The other 30 lots are invisible, but a buyer of 35 at $77.00 would still get all 35.

In every case, a trader who buys at $77.00 gets G's 5 lots first (Level 7) and then the implied 30 through the three-way atomic trade of Level 3.

Even a venue that publishes an implied book may not publish everything it calculates. CME, for example, calculates but does not disseminate implied bids that are locked or crossed with implied offers (Level 8), nor implied OUT quotes from inter-commodity spreads whose leg ratio is not 1:1; that liquidity is hidden but can still be traded against [Wilson, CME Group, *Liquidity in implied inter-commodity spread markets*, 2024].

A market-data consumer must know which policy a venue uses, or its reconstructed book will disagree with the venue's, a classic source of "our depth doesn't match the exchange's" support tickets. And recall Level 6: implied depth beyond the first level or two is path-dependent, which is one reason venues keep the published implied book shallow.

## Engineering Deep-Dive

With the mechanics established, the engineering can be stated precisely.

### A minimal first-generation algorithm

For one pair of months (January, February) and their spread, the core of implied matching fits in a page of pseudocode. Prices are signed integer ticks throughout. This incoming-order loop describes continuous trading; a venue may have additional matching triggers on market-state changes. The implied ladder can aggregate several constructions at the same price for publication, but matching must select a specific construction and its available quantity. It must not treat an aggregated displayed level as one executable source.

```python
# Real books: jan, feb, spr. Each side is a price-time-ordered queue of real orders.

function implied_quotes():                      # recomputed after EVERY event in the group
    return {
      FEB_ASK: pair(jan.asks, spr.bids, price = a.price - b.price),   # Jan_ask - S_bid
      FEB_BID: pair(jan.bids, spr.asks, price = a.price - b.price),   # Jan_bid - S_ask
      JAN_ASK: pair(feb.asks, spr.asks, price = a.price + b.price),   # Feb_ask + S_ask
      JAN_BID: pair(feb.bids, spr.bids, price = a.price + b.price),   # Feb_bid + S_bid
      SPR_ASK: pair(jan.asks, feb.bids, price = a.price - b.price),   # Jan_ask - Feb_bid
      SPR_BID: pair(jan.bids, feb.asks, price = a.price - b.price),   # Jan_bid - Feb_ask
    }

function pair(a_side, b_side, price, max_levels = 2):
    # a_side, b_side: real orders, best price first, in queue order.
    # Returns the implied ladder: [(price, qty, ingredients), ...], best first.
    ladder = []
    if a_side is empty or b_side is empty: return ladder

    i, j = 0, 0
    a_left, b_left = a_side[0].qty, b_side[0].qty   # working copies only

    while i < len(a_side) and j < len(b_side):
        a, b = a_side[i], b_side[j]
        p = round_outwards(price(a, b))             # to the target's grid (Level 9)
        q = min(a_left, b_left)                     # the most this pair can trade

        if ladder is not empty and ladder.last.price == p:
            ladder.last.qty += q                    # same price: same level
        elif len(ladder) == max_levels:
            break                                   # published depth reached
        else:
            ladder.append(level(price = p, qty = q, ingredients = []))
        ladder.last.ingredients.append((a, b, q))

        a_left -= q                                 # consume from both sides, so
        b_left -= q                                 # no lot can be used twice
        if a_left == 0:
            i += 1
            a_left = a_side[i].qty if i < len(a_side) else 0
        if b_left == 0:
            j += 1
            b_left = b_side[j].qty if j < len(b_side) else 0
    return ladder
```

cont.

```python
function on_incoming(order):                    # order is always REAL: implied never aggresses
    while order.qty > 0:
        real = best_real_opposite(order.book)
        impl_source = best_eligible_implied_source(order.book, implied_quotes())
        # One concrete pair of resting orders, not an aggregated price level.
        best = better_price(real, impl_source, tie -> real)  # CME priority (Level 7)
        if best is none or not marketable(order, best): break
        if best is real:
            fill_two_party(order, best)
        else:
            q = min(order.qty, impl_source.available_qty)
            validate_all_legs(impl_source.orders, q)     # ticks and limits before commit
            commit_atomically(order, impl_source.orders, q)  # N fills, one sequence number
        # loop re-reads books and recomputes implied quotes: never decrements them
    rest_or_cancel_remainder(order)
    publish_real_and_implied_market_data()
```

`pair()` is the merge from Level 6 written out. Run it on that section's ladders and it produces exactly the table shown there: $77.00 × 10, $77.01 × 5, $77.03 × 10. Three details carry the correctness. Because each side is sorted best first, every step yields a price no better than the one before, so the ladder comes out sorted without a separate sort. Because `q` is subtracted from *both* working quantities, no lot is counted twice, which is the bug in the naive ladder. And because the function only changes its working copies, computing a quote never alters a real order: only `commit_atomically` does that.

Everything else in this section explains why each line of that pseudocode is the way it is.

**Recalculation triggers and fan-out.** Every order event on any instrument in a related group (new order, cancel, amendment, partial fill) can change implied quotes in every *other* book of the group. One cancelled spread order can move implied prices in two outright books at once, each change generating market data. Implied-enabled products therefore have a structurally higher ratio of market-data messages to order messages, which must be budgeted in the publishing path, not discovered in production. The sections *From one triangle to the whole strip* and *What one book change costs* below put numbers on this.

**Atomicity.** All legs of an implied match commit together or not at all. The single-threaded-per-book design from *The Matching Engine* chapter now shows its limits: an implied match spans several books. Either the whole related group of instruments is assigned to one sequencing thread (the common production choice: "partition by symbol" becomes "partition by *related instrument group*"), or a cross-book commit protocol is required, with all the latency and complexity that implies.

**Double-execution prevention.** Trader A's January order participates in the January book *and*, simultaneously, in the implied February ask. If a January buyer and a February buyer arrive in adjacent events, both paths claim A's lots, and only one may win. Serialised processing within the instrument group resolves this naturally: whichever event is sequenced first consumes the lots, and recomputation (Level 6) shrinks or removes the implied quote before the second event is processed. Any design that evaluates implied quotes against a stale copy of the contributing books reintroduces the race.

**Determinism.** Implied recomputation must itself be deterministic: given the same event sequence, the same implied quotes must appear, in the same order, with the same rounding. Iterating over candidate combinations in hash-map order, or letting floating-point arithmetic creep into spread prices, breaks the replay guarantees of the *Determinism, Replay, and Persistence* chapter.

**Testing invariants.** Implied logic is an ideal target for property-based testing, because its correctness conditions are crisp global invariants rather than example-shaped assertions:

1. *Conservation:* every implied execution's fills sum to zero in every instrument and in cash (Level 3), and no real order's quantity is ever consumed twice or driven negative.
2. *Firmness:* every published implied quote is executable at that instant: each ingredient exists with sufficient quantity, including shared legs (Level 6).
3. *Grid consistency:* no published implied price and no assigned leg price is off-grid for its book (Level 9).
4. *No cross-book crossing:* after every event, no combination within the enabled implication depth is crossed (Level 8).
5. *Removal:* cancelling any single ingredient removes or correctly shrinks every implied quote built on it, within the same event.
6. *Limits respected:* every party to every implied execution trades at or better than its own limit price.

A fuzzer that generates random order flow across three related books and asserts these six properties after every event will find more implied-matching bugs than any hand-written example suite.

### From one triangle to the whole strip

The pseudocode above handles one triangle: January, February and their spread. A 12-month strip with every calendar spread listed has 66 such triangles, one per spread, and each contributes the same six formulas:

**66 triangles × 6 formulas = 396 `pair()` computations**

The formulas are identical for every triangle. Only the names change. With `N` the near month, `F` the far month and `S` their spread:

| Target | Formula | Type |
|---|---|---|
| `F` ask | `N` ask − `S` bid | OUT |
| `F` bid | `N` bid − `S` ask | OUT |
| `N` ask | `F` ask + `S` ask | OUT |
| `N` bid | `F` bid + `S` bid | OUT |
| `S` ask | `N` ask − `F` bid | IN |
| `S` bid | `N` bid − `F` ask | IN |

A new complication appears at strip scale: **one target now has several routes**. February's implied ask can come from January plus the Jan/Feb spread, from March plus the Feb/Mar spread, and so on through all 11 other months. The engine must merge those 11 ladders into one. Written by hand, the code for just one book side looks like this:

```
function recalc_FEB_ASK():
    return merge_best(
        pair(jan.asks, jan_feb.bids, price = a.price - b.price),   # Feb is far
        pair(mar.asks, feb_mar.asks, price = a.price + b.price),   # Feb is near
        pair(apr.asks, feb_apr.asks, price = a.price + b.price),
        pair(may.asks, feb_may.asks, price = a.price + b.price),
        # ... Jun, Jul, Aug, Sep, Oct, Nov ...
        pair(dec.asks, feb_dec.asks, price = a.price + b.price),
    )

function recalc_JAN_FEB_ASK():                     # a spread has one IN route
    return pair(jan.asks, feb.bids, price = a.price - b.price)

# ... and so on: 24 outright functions with 11 routes each (264 pairs)
# plus 132 spread functions with 1 route each (132 pairs): 396 in total.
```

`merge_best()` can safely add quantities at equal prices, because the routes into one target go through different months and therefore never share an order. Quotes in *different* target books can share an order, as Level 6 showed. Each is firm on its own, but they cannot all be traded at once, which is why every fill triggers a recomputation.

Nobody should type this by hand. A single wrong sign among 396 lines produces a plausible-looking price that is wrong, and the list changes whenever a contract expires and a new month is listed. The code is a mechanical function of the product definition, so it should be **generated** from it, together with the table that records which quotes depend on which book side:

```
function generate(months):
    RECALC, ON_CHANGE = {}, {}

    function rule(target, a, b, op):
        RECALC[target].append((a, b, op))
        ON_CHANGE[a].add(target)
        ON_CHANGE[b].add(target)

    for each pair (N, F) in months with N earlier than F:
        S = spread(N, F)
        rule(F.ask, N.ask, S.bid, MINUS)
        rule(F.bid, N.bid, S.ask, MINUS)
        rule(N.ask, F.ask, S.ask, PLUS)
        rule(N.bid, F.bid, S.bid, PLUS)
        rule(S.ask, N.ask, F.bid, MINUS)
        rule(S.bid, N.bid, F.ask, MINUS)

    emit_code_or_tables(RECALC, ON_CHANGE)
```

The generator's output can be source code compiled into the engine or compact tables loaded at the start of the session. Tables are usually the better choice, because a new listing then needs no new engine build. Either way, the six rules exist in one place and can be tested once.

The `ON_CHANGE` table is what makes the fan-out manageable. It lets the engine recalculate only the quotes that a change can affect:

```
ON_CHANGE[JUN_ASK] = [
    JAN_ASK, FEB_ASK, MAR_ASK, APR_ASK, MAY_ASK,                 # OUT
    JUL_ASK, AUG_ASK, SEP_ASK, OCT_ASK, NOV_ASK, DEC_ASK,        # OUT
    JAN_JUN_BID, FEB_JUN_BID, MAR_JUN_BID, APR_JUN_BID, MAY_JUN_BID,  # IN
    JUN_JUL_ASK, JUN_AUG_ASK, JUN_SEP_ASK, JUN_OCT_ASK,
    JUN_NOV_ASK, JUN_DEC_ASK,                                    # IN
]
ON_CHANGE[JUN_SEP_BID] = [ SEP_ASK, JUN_BID ]                    # OUT, OUT

function on_book_side_changed(side):
    for target in ON_CHANGE[side]:
        new = RECALC[target]()                      # merge all of its routes
        if new != published[target]:
            published[target] = new
            queue_market_data(target, new)
```

Note the mixed sides in the June list. A June ask is the *near* leg of June/July, so it feeds that spread's ask. It is the *far* leg of Jan/Jun, so it feeds that spread's bid. The figure shows both cases:

![The fan-out of one change in a 12-month strip. Left: a June ask feeds the ask of all 11 other months (implied OUT) and one side of all 11 spreads containing June (implied IN). Right: a Jun/Sep spread bid feeds only two quotes, the September ask and the June bid.](assets/implied-fanout-matrix-small.png)

The asymmetry matters. An outright sits in 11 triangles, so one changed side dirties **22 quotes**. A spread sits in only one triangle, so it dirties **2**. But each of those 2 outright quotes has 11 routes to merge, so the work is larger than the count of quotes suggests:

| One side of this book changes | Dirty quotes | pair() computations |
|---|---|---|
| A spread | 2 outright | 2 × 11 = **22** |
| An outright | 11 outright + 11 spread | 11 × 11 + 11 × 1 = **132** |
| Recompute everything instead | all 156 | **396** |

Enabling the spread-from-spread implication of the next chapter (Jan/Feb + Feb/Mar implies Jan/Mar) raises the total from 396 to **1,716**, and every book side, spread or outright, then dirties 22 quotes with 242 pair computations.

### What one book change costs

To give these counts a time, the recalculation was implemented in C and measured on a single core of an Intel Xeon W-2295 (Cascade Lake, 18 cores, 3.0 GHz base clock, running in turbo). The model holds five aggregated price levels per book side, computes the top two implied levels per quote, and applies random quantity and best-price changes. "Warm" means the books are already in the CPU cache. "Cold" means the L1 and L2 caches were evicted before each event, as they would be after the core has done other work.

| Scenario | Quotes | pair() | Median, warm | Median, cold | p99, cold |
|---|---|---|---|---|---|
| Spread changes, dirty quotes only | 2 | 22 | 0.21 µs | 0.43 µs | 0.57 µs |
| Outright changes, dirty quotes only | 22 | 132 | 1.15 µs | 1.47 µs | 2.16 µs |
| Outright changes, recompute all | 156 | 396 | 3.41 µs | 3.65 µs | 4.65 µs |
| With spread-from-spread: spread changes, dirty only | 22 | 242 | 2.50 µs | 3.01 µs | 5.19 µs |
| With spread-from-spread: spread changes, recompute all | 156 | 1,716 | 13.44 µs | 14.27 µs | 28.48 µs |

![Measured recalculation time for one book change. Recalculating only the dirty quotes takes between 0.21 and 3.01 µs. Recomputing every quote takes about 3.4 to 14 µs.](assets/implied-fanout-latency-small.png)

Four conclusions follow:

1. **The dependency table is worth about a factor of 3 to 16.** An outright change costs 1.15 µs instead of 3.41 µs. A spread change costs 0.21 µs instead of about 3.3 µs.
2. **One outright event adds roughly 1 to 1.5 µs.** On an engine whose ordinary matching path takes a microsecond or two, that is a large increase on every event in the product group, including events that never trade.
3. **Aggressive orders pay repeatedly.** The loop in `on_incoming` recomputes after each fill. An implied fill changes at least two book sides, such as a January ask (22 quotes) and a spread bid (2 quotes), or about 1.4 to 1.9 µs per fill. An order that sweeps three implied levels spends roughly 4 to 6 µs on recalculation alone.
4. **Throughput is consumed before latency looks bad.** At 1.47 µs per event, a burst of 200,000 outright events per second uses about 29% of the core for implied recalculation alone. Because the group is serialised on one thread (see *Atomicity* above), that capacity cannot be recovered by adding cores, and queueing delay rises sharply as the core approaches saturation.

Treat these as indicative figures, not a specification. They exclude order validation, matching, persistence, order-level ingredient lists, tick rounding and message encoding. Market data is a real addition: an outright event can change up to 22 quotes, so at an *assumed* 50 to 100 ns to encode each one, publication could add another 1.1 to 2.2 µs, as much as the calculation itself. A server Xeon with a lower all-core clock will be proportionally slower. The measurement core was also not isolated from the operating system, and interrupts pushed the slowest 0.1% of outright events to between 11 and 17 µs when cold, which is why production engines pin and isolate their matching cores. Across two runs the medians agreed within 4%, while the p99 values differed by up to about 65%, so read the p99 column as a rough guide. The benchmark source, with build instructions, is `scripts/implied_fanout_benchmark.c` in the book's source directory.

The practical optimisations follow directly from the table: use `ON_CHANGE` rather than recomputing everything, stop each `pair()` at the published depth, keep the top of each book in compact arrays that fit in the cache, and publish only quotes that actually changed. The next chapter shows why this comfortable microsecond budget disappears once implied quotes may themselves be used as ingredients.

> **Key idea:** Implied orders are not free liquidity. They are the engine expressing, in one book, commitments already resting in others, so that related markets stay consistent, empty months stay tradeable, and cross-book price gaps are closed by the exchange rather than harvested by the fastest participant. When an implied order matches, real orders in real books are consumed, exactly once, atomically. Everything difficult about implementing implied orders (shared-leg quantities, depth, priority, tick rounding, fan-out, double-execution races) follows from taking that atomic, exactly-once consumption seriously.

## A Short History

The precise date and venue of the very first implied order is not well documented in public sources, so this section sticks to what primary documents show.

- **By 2001, first-generation implication was established practice.** The background section of NYMEX's patent application *Implied market trading system* (filed 4 October 2001 by Matt N. Morano, Iain West and Kai Neumann) already treats implied orders derived from real outright and spread orders as known technology. The invention it claimed went one step further: deriving implied markets from other implied, or even non-tradeable "bridge", markets (helper prices that exist only inside the engine), so as to create "all implied markets that are inherent in the combination of futures, calendar spread and inter-commodity spread real orders" [US Patent 7,039,610, granted 2 May 2006]. The patent was filed by NYMEX; patent records now list ICE Futures Europe (the former International Petroleum Exchange of London) as its owner. Chaining implied orders in this way is exactly the subject of the next chapter.
- **2003–2004: implied spreads help move Eurodollars to the screen.** CME's Eurodollar futures (contracts on short-term US dollar interest rates, listed quarterly for years ahead and therefore a long strip with many spreads), then the world's most actively traded short-term interest rate contract, were still traded almost entirely in the Chicago pit: electronic trading accounted for "nearly 4 percent" of total Eurodollar volume in 2003. CME had expanded Globex functionality "to improve spread trading capabilities for Eurodollar futures" in January 2003 [CME news release, 12 January 2004]. By March 2004 Globex offered implied calendar spreads for Eurodollars across "the first five years of the yield curve" [CME press release, 8 March 2004], and in October 2004 CME added implied butterfly spreads (three-month combinations, covered in the next chapter), generating both implied IN and implied OUT prices, "unlike most other futures exchanges". In the same release CME reported that Globex carried about 65 percent of Eurodollar futures volume in September 2004 [CME press release, 18 October 2004]. Many factors drove that migration, but CME's own announcements consistently presented spread and implied functionality as part of making the electronic market usable for the spread-heavy trading that dominated Eurodollars.
- **Today: a standard feature of futures venues.** CME Globex, ICE Futures and Eurex (under the name *synthetic matching*) all offer implied functionality, each with its own rules about which combinations are implied; the *Real-World Implementations* section below summarises them.

The pattern behind this history is the one this chapter has made precise: once trading moves from people to an engine, the engine must take over the job of connecting related books, or liquidity fragments and spread traders stay away.

## Real-World Implementations

**CME Globex** is the reference implementation for futures: implied IN and implied OUT per product, implied depth disseminated on MDP 3.0, and per-product documentation of which implied types are enabled. CME has extended implied functionality steadily for two decades; in 2004, for example, it announced that its revised implied functionality would "link contract liquidity in butterfly spread trades on GLOBEX with that in underlying markets" for Eurodollar futures, then among the most actively traded futures in the world [CME press release, 8 March 2004]. **Eurex T7** offers the same idea under the name *synthetic matching*: "orders of different simple and complex instruments are executed against each other", supported for futures spreads and inter-product spreads [Eurex, *Matching principles*]. **ICE Futures** runs implied pricing across its energy futures and their spreads, including implied prices derived from other implied prices, the subject of the next chapter [ICE, *ICE Futures Implied Prices* FAQ]. The vocabulary differs from venue to venue; the three-book mechanics of this chapter are the common core.

## What You Can Now Do

If the chapter has done its job, you can now:

- Explain why one commodity is listed as dozens of order books, and why months have different prices (cost of carry, contango, backwardation).
- Read a spread price with its sign: say what buying or selling a spread does, who profits when S rises, and why −1.95 is a better bid than −2.00.
- Add order vectors to find every first-generation implied quote, and recognise when two orders imply nothing.
- Walk through an implied trade fill by fill, and check that every party traded within its limit and that positions and cash sum to zero.
- Explain why implied orders never create liquidity, and why recomputation (not decrementing) and shared-leg quantities follow from that.
- Apply the priority, price-improvement, tick-rounding and market-data rules, and state the invariants a test suite must check.
- Explain why a wide spread such as March/June is implied from its two leg months only, and what that means when a June order changes.
- Count how many implied quotes one book change makes dirty across a strip, and estimate what recalculating them costs.

The exercises below test each of these.

## Self-Check Exercises

*Answers follow; attempt each before reading on. Convention throughout: S = Near − Far, and all prices are per barrel with a $0.01 tick.*

**E1.** January: bid $74.20, ask $74.60. February: bid $76.10, ask $76.55. The spread book is empty. Compute the implied Jan/Feb spread bid and ask.

**E2.** The only two orders in the market are a February bid at $76.40 × 12 lots and a Jan/Feb spread ask at −$1.80 × 20 lots. What implied quote do they create, at what price and quantity?

**E3.** In Level 3's original books, Trader C instead submits an order to buy 40 February at $77.00. Describe the outcome, including every book afterwards.

**E4.** January ask $75.00 × 10; two spread bids at −$2.00 of 8 and 6 lots. What implied February quantity is published at $77.00, and why is 8 + 6 = 14 the wrong answer?

**E5.** You bought 3 Jan/Feb spreads at +$0.40. The spread now trades at +$0.15. What is your profit or loss, in dollars? (1 lot = 1,000 barrels.)

**E6.** A colleague's implementation decrements implied quantities on fills in the implied book instead of recomputing them, "for performance". Give a concrete sequence of events in which this publishes a quote the engine cannot honour.

**E7.** The books hold: January ask $75.10 × 10 and a spread bid of −$2.00 × 10, plus a real February bid of $77.05 × 10 that arrived last. What happens when the February bid arrives, and at what prices?

**E8.** The January book is empty. The February book holds a real ask of $76.80 × 15 lots (Trader P). The spread book holds a real ask of −$1.90 × 25 lots (Trader Q). (a) Which implied quote exists, at what price and quantity? (b) Trader R sends an order to buy 10 January at $74.90. List every fill, check that every party traded within its limit, and verify that the cash sums to zero. (c) What do the books look like afterwards?

**E9.** The market is in backwardation. January bid $78.30 × 12 lots (Trader S); Jan/Feb spread ask +$0.45 × 20 lots (Trader T); the February book is empty. (a) Compute the implied quote in the February book. (b) Trader U sends an order to sell 12 February at $77.80. At what price does U trade, and who gives up what?

**E10.** The February book holds two real asks: $77.00 × 4 (Trader G2) and $77.02 × 8 (Trader G). In addition, January ask $75.00 × 10 and spread bid −$2.00 × 12 are resting. Trader V sends an order to buy 20 February at $77.02. Which orders fill, in what sequence, at what prices, and what is V's average price? What remains afterwards?

**E11.** You *sold* 5 Jan/Feb spreads at −$1.20. A week later the spread trades at −$1.65. (a) Did you make or lose money, and how much? (b) In words, what happened to the shape of the market that helped or hurt you?

**E12.** January bid $75.20 × 10 (Trader W); February ask $77.10 × 10 (Trader X); the spread book is empty. Trader Y sends an order to sell 5 spreads at −$2.00. Does Y trade? If so, at what price, and how much better or worse than Y's limit, in dollars?

**E13.** A hypothetical product has an outright tick of 0.25 and a spread tick of 0.05. Resting: January bid 99.75 × 10 (Trader J); spread ask +0.10 × 10 (Trader L). (a) Compute the exact and the published implied February quote. (b) Trader M sends an order to sell 5 February at 99.50. Show every fill. (c) Show why rounding the other way would have broken a rule.

**E14.** A developer stores spread prices as an absolute value plus a "negative" flag and sorts the bid side by absolute value, largest first ("the bigger the number, the better the bid"). Two spread bids arrive: −$2.00 at 09:00:01 and −$1.95 at 09:00:02. Explain what goes wrong when a spread seller arrives, and what the correct design is.

**E15.** Resting orders: April ask $78.00 × 10; May ask $80.10 × 5; July bid $83.95 × 6; Apr/Jul spread bid −$6.20 × 8. No other orders rest. (a) List every first-generation implied quote, with type (IN or OUT), price and quantity. (b) Which resting order plays no part, and why?

**E16.** March asks: $76.00 × 5, then $76.02 × 10. Mar/Jun spread bids: −$6.00 × 8, then −$6.03 × 10. Run `pair()` from the *Engineering Deep-Dive* by hand, with `max_levels = 2`, to build the implied June ask ladder. Show each step and the ingredients of each level.

**E17.** An exchange lists six consecutive months and every calendar spread between them, with implied IN and OUT only. (a) How many order books are there, and how many `pair()` computations does recomputing every implied quote take? (b) One side of an outright book changes. How many implied quotes become dirty, and how many `pair()` computations does recalculating them take? (c) The same for one side of a spread book.

**E18. Discovery exercise: can two spreads make a third?** In this chapter, every implied quote has had at least one *outright* order among its ingredients: a spread plus an outright implied an outright (OUT), and two outrights implied a spread (IN). This exercise asks what happens when there is no outright order at all. Take it one step at a time. Each step uses only tools from Levels 1 to 3, and the solution goes through every step in detail.

We now use three months, January, February and March, and three calendar-spread books: Jan/Feb, Feb/Mar and Jan/Mar. All three follow the usual convention, S = Near − Far. These are the only resting orders:

| Book | Side | Price | Lots | Who |
|---|---|---|---|---|
| January, February, March (outright) | – | *empty* | – | – |
| Jan/Feb spread | Bid | −$2.00 | 30 | Trader B1, a tank-farm owner who will store January oil until February for $2.00 a barrel |
| Feb/Mar spread | Bid | −$1.50 | 20 | Trader B2, a second tank-farm owner who will store February oil until March for $1.50 a barrel |
| Jan/Mar spread | – | *empty* | – | – |

Trader F2 is a fund that is long 10 January contracts. It wants to roll them straight into March, skipping February. F2 will pay up to $3.60 per barrel more for March than it receives for January, so it wants to **sell 10 Jan/Mar spreads at −$3.60 or higher**. The Jan/Mar book is empty.

(a) Go through the six formulas in the Level 2 table. Can any of them produce a quote from these orders? What does F2 see?

(b) *Do it by hand.* F2 ignores the empty Jan/Mar book and trades the two resting orders directly. First it sells 10 Jan/Feb spreads to B1, then it sells 10 Feb/Mar spreads to B2. After each trade, write down F2's position in every month and the cash F2 has paid. What does F2 hold at the end, and what did the roll cost it per barrel? *Hint:* selling a spread at S means selling the near month and buying the far month, with cash c = −S.

(c) *Now use vectors.* Write down the vector v and cash c for one unit of B1's order and one unit of B2's order, as in Level 2, and add them. Which month cancels, and why is that allowed? Use the reading rule to name the book, the side and the price of the result.

(d) How many lots does the implied quote have?

(e) F2 sends its order. List every fill: who trades which month with whom. Check that every party traded within its limit, and that positions and cash sum to zero.

(f) *The February puzzle.* At what price did February change hands in (e)? Does any order say? Try two different February prices and see whether anyone's result changes. What must the engine do about it?

(g) What do the books look like afterwards?

(h) *The whole triangle.* The three spread books form a triangle, just like January, February and Jan/Feb in Level 2. Find all six formulas for it: a bid and an ask for each of the three spreads. *Hint:* start from (Jan − Feb) + (Feb − Mar) = Jan − Mar, and check each formula by adding vectors.

&nbsp;

<div style="page-break-after: always;"></div>

&nbsp;

### Solutions

**E1.** Implied S_bid = Jan_bid − Feb_ask = 74.20 − 76.55 = **−$2.35**. Implied S_ask = Jan_ask − Feb_bid = 74.60 − 76.10 = **−$1.50**. Sanity check: the implied calendar-spread market is 0.85 wide, which is the January bid-ask spread (0.40) plus the February bid-ask spread (0.45). Trading the calendar spread through the outrights means paying both outright bid-ask spreads at once.

**E2.** This is a trap, and the trap is the point: **these two orders imply nothing.** Add the vectors. The February bid is (Feb +1). The spread ask is a committed spread *seller*: (Jan −1, Feb +1). Their sum is (Jan −1, Feb +2), which cancels nothing and is not the shape of any single order. In words: the spread seller needs to *buy* February to complete its legs, and the only February order present is another *buyer*. Cross-check against the Level 2 table: Feb_bid pairs with S_**bid** (implied Jan bid), and S_ask pairs with Feb_**ask** (implied Jan ask) or Jan_**bid** (implied Feb bid); "Feb_bid + S_ask" appears in no row. If you mechanically computed 76.40 + (−1.80) = $74.60 and published it as an implied January quote, you manufactured a price with nothing executable behind it, precisely the class of bug that testing invariant 2 exists to catch.

**E3.** The implied ask at $77.00 is 30 lots (min(50, 30)). C fills 30 lots through the three-fill construction: A sells 30 January at $75.00, B's spread fills 30 at −$2.00 (B's order is now complete), and C buys 30 February at $77.00. With B's order gone, the implied February ask recomputes to nothing, so C's remaining 10 lots rest as a real February bid at $77.00. Afterwards: January ask $75.00 × 20 (A); spread book empty of real orders; February bid $77.00 × 10 (C). And one more thing happens, which is easy to miss: C's new February bid is itself an ingredient. Together with A's January ask it implies a spread **ask** at Jan_ask − Feb_bid = 75.00 − 77.00 = **−$2.00**, quantity min(20, 10) = **10**. Every new real order is a candidate ingredient in every related book.

**E4.** Published quantity = min(10, 8 + 6) = **10**. The January ask is a shared leg: both spread bids route their February selling through the same 10 January lots, so together they can deliver at most 10. Pairwise-min-then-sum (min(10, 8) + min(10, 6) = 14) counts the shared leg twice and over-advertises by 4 lots that the engine could not deliver if a buyer took them.

**E5.** The spread price fell from +0.40 to +0.15, a change of −0.25 per barrel. You are long the spread, so you lose: −0.25 × 1,000 barrels × 3 lots = **−$750**. (Check with legs: suppose you bought January at $76.40 and sold February at $76.00; later January is $76.00 and February $75.85. January: −0.40; February short: +0.15; net −0.25 per barrel.)

**E6.** Books: January ask $75.00 × 20 (A); spread bid −$2.00 × 20 (B), so implied February ask $77.00 × 20. Event 1: an ordinary January buyer takes 15 of A's lots. A has 5 left, so the true implied quantity is min(5, 20) = 5. The decrement-only implementation saw no fill *in the February implied book* and still advertises 20. Event 2: a February buyer sends an order to buy 12 at $77.00. The engine can construct only 5 lots: it must either reject a fill against a quote it published, fill against a phantom, or (worst of all) begin an atomic commit that cannot complete. Recomputation on every event in the group is not an optimisation opportunity; it is the correctness mechanism.

**E7.** Before the February bid arrives, the engine publishes an implied February ask of 75.10 − (−2.00) = $77.10 × 10. The incoming bid of $77.05 is below $77.10, so it does **not** cross: nothing trades, and the bid rests. Now look for implied quotes involving the new order: January ask plus February bid imply a spread ask of 75.10 − 77.05 = **−$1.95**, and the resting spread bid is −$2.00, which does not reach −1.95 either. The books are consistent and nothing trades. (Had the February bid been $77.10 or higher, it would have traded 10 lots at $77.10 through the implied construction. The price is always the *resting* side's price, and here the resting side is the implied ask.)

**E8.**

*(a) Find the implied quote by adding vectors.* P's February ask is (Feb −1) with c = −76.80. Q's spread ask is a spread *sell*: (Jan −1, Feb +1) with c = −S = −(−1.90) = +1.90. Sum: (Jan −1), c = −76.80 + 1.90 = −74.90. A combined effect of "sell one January, receive $74.90" is an **implied January ask at $74.90**. This is the Level 2 formula Jan_ask = Feb_ask + S_ask = 76.80 + (−1.90) = 74.90. Quantity = min(15, 25) = **15 lots**. Notice the side rule: an implied *near-month* quote has the same side as its spread order (spread ask → January ask).

In words: Q wants to sell January and buy February, as long as February costs no more than $1.90 above January. P sells February at $76.80, so Q can afford to sell January at 76.80 − 1.90 = $74.90.

*(b) Execution.* R's bid of $74.90 meets the implied ask of $74.90, so 10 lots trade atomically:

1. Q sells 10 January to R at $74.90.
2. Q buys 10 February from P at $76.80.
3. Q's spread fill prints at 74.90 − 76.80 = −$1.90.

Limits: R bought at $74.90, exactly R's limit. P sold at $76.80, exactly P's limit. Q sold the spread at −$1.90, exactly Q's limit (a spread seller wants −1.90 *or higher*). All three are satisfied.

Cash (per barrel, "cash paid" convention): R pays 10 × 74.90 = +749.00; P pays −(10 × 76.80) = −768.00 (P receives); Q pays 10 × (−S) = 10 × 1.90 = +19.00. Total: 749.00 − 768.00 + 19.00 = **0**. Positions: R (Jan +10), P (Feb −10), Q (Jan −10, Feb +10) also sum to zero.

*(c) Afterwards:* February ask $76.80 × 5 (P); spread ask −$1.90 × 15 (Q); January book still has no real orders, and the implied January ask is recomputed to $74.90 × min(5, 15) = **5 lots**. R holds a long position of 10 January.

**E9.**

*(a)* S's January bid is (Jan +1), c = +78.30. T's spread ask is a spread sell, (Jan −1, Feb +1), c = −0.45. Sum: (Feb +1), c = 78.30 − 0.45 = 77.85: "buy one February, pay $77.85". That is an **implied February bid at $77.85 × min(12, 20) = 12 lots**, matching the formula Feb_bid = Jan_bid − S_ask. Note the side flip: a spread *ask* produces a February *bid*. The positive spread price simply means January is the more expensive month (backwardation); none of the arithmetic changes.

*(b)* U is willing to sell at $77.80 or more. The best bid available is the implied $77.85, so U trades all 12 lots at **$77.85**, the resting side's price, which is $0.05 better than U's limit ($50 per lot, $600 in total). The fills:

1. T sells 12 January to S at $78.30 (S's limit).
2. T buys 12 February from U at $77.85.
3. T's spread prints at 78.30 − 77.85 = **+$0.45** (T's limit).

Nobody gave anything up: S and T traded exactly at their limits, and U got a better price than its limit because the best available bid happened to be higher than U required. Cash check: S pays 12 × 78.30 = 939.60; U pays −(12 × 77.85) = −934.20; T pays 12 × (−0.45) = −5.40. Sum: 939.60 − 934.20 − 5.40 = 0. Afterwards: S's bid is used up, T has 8 spreads left at +$0.45, and with no January bid left there is no implied February bid.

**E10.**

First, build the February ask side as the engine sees it. The implied ask is Jan_ask − S_bid = 75.00 − (−2.00) = $77.00, quantity min(10, 12) = 10. So:

| February ask | Lots | Source | Priority at that price |
|---|---|---|---|
| $77.00 | 4 | Real (G2) | 1st (real before implied) |
| $77.00 | 10 | Implied (Jan ask + spread bid) | 2nd |
| $77.02 | 8 | Real (G) | 3rd (worse price) |

V wants 20 lots at up to $77.02, so V walks down the ladder (price first, then real before implied):

1. **4 lots at $77.00 from G2** (ordinary two-party trade). V needs 16 more.
2. **10 lots at $77.00 through the implied construction**: the January seller sells 10 January at $75.00 to the spread bidder, the spread bidder buys 10 spreads at −$2.00, and V buys 10 February at $77.00 from the spread bidder. V needs 6 more.
3. The engine recomputes. The January ask is now gone, so there is **no implied ask any more**, even though the spread bid still has 2 lots. The best remaining ask is G's real $77.02.
4. **6 lots at $77.02 from G**.

Average price: (14 × 77.00 + 6 × 77.02) / 20 = (1,078.00 + 462.12) / 20 = **$77.006** per barrel.

Afterwards: February ask $77.02 × 2 (G); January book empty; spread bid −$2.00 × 2. Does that spread bid imply anything? It could only combine with a January ask (none left) or a February bid (none exist), so no implied quotes are published. Step 3 is the lesson: the implied quantity was capped by the January leg, not by the spread leg, and only recomputation reveals that.

**E11.**

*(a)* A spread seller profits when S *falls*. S moved from −1.20 to −1.65, a change of (−1.65) − (−1.20) = −0.45. The number went down (it moved further below zero), so you **made money**: +0.45 per barrel × 1,000 barrels × 5 lots = **+$2,250**.

Leg check: suppose you sold January at $74.80 and bought February at $76.00 (74.80 − 76.00 = −1.20 ✓). Later January is $74.35 and February is still $76.00 (74.35 − 76.00 = −1.65 ✓). Your January short gained 74.80 − 74.35 = +0.45; your February long gained 0. Net +0.45 per barrel, as computed.

*(b)* The market was in contango (February above January) and the contango *deepened*: February's premium over January grew from $1.20 to $1.65. Selling the Jan/Feb spread is a bet on exactly that. A common beginner slip is to think "the spread went from 1.20 to 1.65, it went up". It did not: with signs, −1.65 is lower than −1.20.

**E12.**

The spread book has no real orders, but W and X imply a spread bid: W's January bid (Jan +1, c = +75.20) plus X's February ask (Feb −1, c = −77.10) sum to (Jan +1, Feb −1), the shape of a spread buyer, paying 75.20 − 77.10 = **−$1.90**, quantity min(10, 10) = 10.

Y will sell the spread at −$2.00 *or higher*. Is −1.90 higher than −2.00? Yes: on the number line −1.90 lies to the right of −2.00. So Y trades 5 spreads at **−$1.90** (the resting, implied price):

1. Y sells 5 January to W at $75.20.
2. Y buys 5 February from X at $77.10.
3. Y's spread prints at 75.20 − 77.10 = −$1.90.

Y does better than its limit by 0.10 per barrel × 1,000 × 5 = **$500** compared with its limit. Intuitively: Y was prepared for February to cost up to $2.00 more than the January it sells, and it only cost $1.90 more. Cash check: W pays 376.00, X pays −385.50, Y pays 5 × (−S) = 5 × 1.90 = 9.50; sum 0. Afterwards: January bid $75.20 × 5, February ask $77.10 × 5, implied spread bid −$1.90 × 5.

**E13.**

*(a)* J's January bid (Jan +1, c = 99.75) plus L's spread ask (Jan −1, Feb +1, c = −0.10) sum to (Feb +1), c = 99.65: an implied **February bid**. The exact price 99.75 − 0.10 = 99.65 is not a multiple of 0.25. Rounding outwards means rounding a *bid down* (worse for whoever sells into it), so the published implied bid is **99.50**, quantity min(10, 10) = 10.

*(b)* M sells 5 February at 99.50, which meets the implied bid:

1. L sells 5 January to J at 99.75 (J's limit).
2. L buys 5 February from M at 99.50 (M's limit).
3. L's spread prints at 99.75 − 99.50 = **+0.25**, a valid 0.05 spread tick.

L asked for at least +0.10 and received +0.25: 0.15 better than its limit, the leftover from rounding.

*(c)* Rounding *inwards* would publish the bid at 99.75. If M then sold at 99.75, L's spread would print at 99.75 − 99.75 = 0.00, which is *below* L's limit of +0.10. The engine would have sold L's spread cheaper than L allowed, a violation of the most basic matching rule. Outward rounding is the only choice that guarantees every real order trades at or better than its limit.

**E14.**

The correct bid priority is **−1.95 first**: it is the higher signed price, so it is the more generous bid (that bidder accepts a smaller February premium). Sorting by absolute value puts −2.00 first because 2.00 > 1.95.

Now a spread seller arrives: sell 1 spread at −$2.00. The buggy book matches it against the −2.00 bid at −2.00. The correct book matches it against the −1.95 bid at −1.95. The bug therefore (1) violates price priority, because the better −1.95 bid was skipped, and (2) gives the seller a worse price than the market offered: −2.00 instead of −1.95, 0.05 × 1,000 = $50 per lot. On the ask side the same bug sorts −1.95 ahead of −2.00, so buyers pay more than the best available offer. Note that the bug is invisible while all spread prices are positive, which is exactly why it survives testing in backwardated markets and appears in production on the first day of contango.

The correct design is the one from Confusion 2: store prices as **signed integer ticks** (−200 and −195) and use ordinary numeric comparison. Bids sort descending (−195 before −200), asks sort ascending, with no special cases for sign.

**E15.**

*(a)* The spread's vector is (Apr +1, Jul −1), so only April and July orders can cancel its legs. Three quotes exist:

| Implied quote | Type | Ingredients | Price | Lots |
|---|---|---|---|---|
| July ask | OUT | April ask + spread bid | 78.00 − (−6.20) = **$84.20** | min(10, 8) = 8 |
| April bid | OUT | July bid + spread bid | 83.95 + (−6.20) = **$77.75** | min(6, 8) = 6 |
| Spread ask | IN | April ask + July bid | 78.00 − 83.95 = **−$5.95** | min(10, 6) = 6 |

The other three formulas each need an order that does not exist (a July ask, an April bid or a spread ask). Nothing is crossed: the implied July ask is above the real July bid, the implied April bid is below the real April ask, and the implied spread ask is above the real spread bid.

*(b)* The May ask. Its vector (May −1) has no April or July entry, so adding it to any of the other orders cancels nothing. That May lies between April and July in time is irrelevant. A May order could only take part through spreads that contain May, such as Apr/May and May/Jul, and combining those is a construction for the next chapter.

**E16.** Follow the loop, keeping working copies of the remaining quantities:

1. Best against best: 76.00 − (−6.00) = 82.00, quantity min(5, 8) = 5. New level **$82.00 × 5**, built from (March 76.00 × 5, spread −6.00 × 5). The March level is used up; 3 spreads at −6.00 remain.
2. Next March level against the remaining spreads: 76.02 − (−6.00) = 82.02, quantity min(10, 3) = 3. A new price, and the ladder has room, so new level **$82.02 × 3**. The −6.00 spreads are used up; 7 March lots at 76.02 remain.
3. Next pair: 76.02 − (−6.03) = 82.05. A new price, but the ladder already holds 2 levels, so the loop stops.

Result: $82.00 × 5, $82.02 × 3. Without the depth limit, the next level would be $82.05 × 7. No order is used beyond its size: 5 + 3 = 8 spreads at −6.00, and March lots 5 at 76.00 plus 3 at 76.02.

**E17.**

*(a)* 6 outright books and 6 × 5 / 2 = **15** spread books, **21** in all. Each spread forms one triangle with its two legs, and each triangle has 6 formulas: 15 × 6 = **90** `pair()` computations.

*(b)* An outright month is a leg of 5 spreads, so one changed side dirties 5 outright quotes (OUT) and 5 spread quotes (IN): **10** quotes. Each outright quote has 5 routes, one through each other month, and each spread quote has 1: 5 × 5 + 5 × 1 = **30** `pair()` computations.

*(c)* A spread sits in one triangle, so one changed side dirties **2** outright quotes, each with 5 routes: **10** `pair()` computations.

In general, with M months an outright side dirties 2(M − 1) quotes costing M(M − 1) computations, and a spread side dirties 2 quotes costing 2(M − 1). For M = 12 that gives the chapter's 22 quotes and 132 computations, and 2 quotes and 22 computations. The outright cost grows with the square of the strip length.

**E18.**

*(a) The six formulas find nothing.* Every row of the Level 2 table has at least one outright ingredient: a January or February bid or ask. All the outright books are empty, so no formula applies. There is a second way to see it. The engine in this chapter only looks inside one triangle at a time, made up of two months and the spread between them. B1's order sits in the Jan/Feb triangle and B2's in the Feb/Mar triangle, while the triangle F2 is looking at (January, March and Jan/Mar) holds no orders at all. So the engine publishes nothing, and F2 sees an empty Jan/Mar book. It looks as if nobody will trade with F2.

*(b) By hand: February is just a stepping stone.* F2 starts long 10 January. Selling a spread at S means selling the near month, buying the far month, and paying c = −S per barrel per lot.

| Step | Trade | F2's position afterwards | Cash F2 paid (per barrel, all lots) |
|---|---|---|---|
| Start | – | Jan +10 | – |
| 1 | Sell 10 Jan/Feb spreads to B1 at −$2.00 | Jan 0, Feb +10 | 10 × 2.00 = 20.00 |
| 2 | Sell 10 Feb/Mar spreads to B2 at −$1.50 | Jan 0, Feb 0, Mar +10 | 20.00 + 10 × 1.50 = 35.00 |

At the end F2 holds 10 March and no January: the roll is done. F2 bought February in step 1 and sold it again in step 2, so February cancelled out and was only a stepping stone. The total cost is 35.00 / 10 = **$3.50 per barrel per lot**: F2 paid $3.50 more for March than it received for January. That is exactly what selling one Jan/Mar spread at −$3.50 means, and −3.50 is higher than F2's limit of −3.60, so F2 would be happy.

The trouble is the gap between steps 1 and 2. After step 1, F2 holds February, which it never wanted. If B2 cancels or lowers its bid before step 2, F2 is stuck in February or has to finish the roll at a worse price. That is leg risk again (Level 0, fact 5), just as in Level 5, Argument 1. So the next question is whether the engine can do both steps for F2, atomically.

*(c) The vectors show what to quote.* Use the Level 2 table, remembering that the Feb/Mar spread follows the same rule as Jan/Feb: buying it buys February (the near month) and sells March.

```
  Buy Jan/Feb at −2.00 (B1)   v = (Jan +1, Feb −1)    c = −2.00
+ Buy Feb/Mar at −1.50 (B2)   v = (Feb +1, Mar −1)    c = −1.50
  ----------------------------------------------------------------
  Combined                    v = (Jan +1, Mar −1)    c = −3.50
```

The February legs cancel. This is allowed because they are on *opposite* sides: B1 sells February (−1) and B2 buys February (+1), so each fills the other's February leg (Level 2, consequence 2). Had both been spread *bids* on the same side of February, for example two Jan/Feb bids, nothing would cancel, just as in Exercise E2.

What remains is (Jan +1, Mar −1): buy January, sell March. That is the shape of a **Jan/Mar spread purchase** (near +1, far −1), so the reading rule gives an **implied Jan/Mar spread bid at c = −$3.50**. As a formula:

```
Implied JanMar_bid = JanFeb_bid + FebMar_bid = (−2.00) + (−1.50) = −3.50
```

Why do the two spread prices simply add? Because the months in the middle cancel: (Jan − Feb) + (Feb − Mar) = Jan − Mar. In storage terms, B1 will store oil from January to February for $2.00 and B2 from February to March for $1.50, so together they will store it from January to March for $3.50. The two tank-farm owners, taken together, are a two-month tank-farm owner.

*(d) Quantity.* Each implied Jan/Mar spread uses exactly one of B1's spreads and one of B2's: quantity = min(30, 20) = **20 lots**. This is the min() rule from Level 3, unchanged.

*(e) Execution.* F2 sells 10 at −$3.60 or higher, and the best bid is the implied −$3.50. Since −3.50 is higher than −3.60, 10 lots trade at **−$3.50**, the resting side's price. One atomic event fills three participants in three months:

1. **January:** F2 sells 10 January to B1.
2. **February:** B1 sells 10 February to B2.
3. **March:** B2 sells 10 March to F2.

Three spread fills are printed: Jan/Feb 10 at −$2.00 (B1), Feb/Mar 10 at −$1.50 (B2), and Jan/Mar 10 at −$3.50 (F2). Two things differ from every earlier example. No outright order is involved, and every month trades between two *spread* traders. February in particular passes straight from B1 to B2. F2 never touches it, unlike in the by-hand route of (b), so F2 never holds a position it did not want.

Limits:

- **B1** bought 10 Jan/Feb spreads at −$2.00, exactly its limit.
- **B2** bought 10 Feb/Mar spreads at −$1.50, exactly its limit.
- **F2** sold 10 Jan/Mar spreads at −$3.50, better than its −$3.60 limit by 0.10 per barrel: 0.10 × 1,000 × 10 = **$1,000**.

Positions sum to zero in every month:

| Trader | Jan | Feb | Mar |
|---|---|---|---|
| F2 | −10 | 0 | +10 |
| B1 | +10 | −10 | 0 |
| B2 | 0 | +10 | −10 |
| **Sum** | **0** | **0** | **0** |

Cash (per barrel, using the "cash paid" convention): B1 pays 10 × (−2.00) = −20.00; B2 pays 10 × (−1.50) = −15.00; F2 sells at −3.50 and so pays 10 × 3.50 = +35.00. Total: −20.00 − 15.00 + 35.00 = **0**. F2's 10 long January have been replaced by 10 long March in a single step, which is the roll it wanted.

*(f) The February puzzle.* Look at the fills in (e) again: none of them has a price. In Level 3, A's real January ask fixed the January price at $75.00, and the February price followed from the spread. Here no order names any month's price. The orders fix only differences:

```
Jan − Feb = −2.00     (B1's spread)
Feb − Mar = −1.50     (B2's spread)
```

That is two equations for three unknowns, so one price can be chosen freely and the other two follow from it. Try two choices:

| Leg prices | Jan | Feb | Mar | B1 (Jan − Feb) | B2 (Feb − Mar) | F2 (Jan − Mar) |
|---|---|---|---|---|---|---|
| Feb set to $77.00 | 75.00 | 77.00 | 78.50 | −2.00 | −1.50 | −3.50 |
| Feb set to $80.00 | 78.00 | 80.00 | 81.50 | −2.00 | −1.50 | −3.50 |

Nobody's result changes. Each trader is long one month and short another, so moving every month by the same amount adds to one leg exactly what it takes from the other, as in Scenario B of Level 1. (Per-month profit and loss, when the legs are later marked to settlement prices, can be split differently between the legs, but each trader's total is always the same.) This is why the engine is *free* to choose. But it still *must* choose, because the clearing house keeps positions per month and needs a price for every leg (see *Leg prices* in Level 1). So the engine has to **manufacture** the leg prices with a fixed, documented rule: typically it sets one month to a reference price, such as its latest trade or settlement price, and derives the others from the spread prices. Every manufactured price must be on its month's tick grid and inside that month's price limits. With February's settlement price of $77.00 as the reference, the legs are January $75.00, February $77.00 and March $78.50. This is the first implied trade in the chapter in which *no* leg has a price taken from a real outright order. The next chapter returns to this under *When leg prices must be manufactured*.

*(g) Afterwards.* B1 has 20 spreads left at −$2.00, B2 has 10 left at −$1.50, and F2's order is complete. The engine recomputes, rather than decrementing (Level 6): the implied Jan/Mar bid is −$3.50 × min(20, 10) = **10 lots**. The three outright books are still empty, and nobody has placed an order in them.

*(h) The whole triangle.* Start from S_JanMar = S_JanFeb + S_FebMar and rearrange it to get each spread in terms of the other two. Then check each formula by adding vectors, exactly as in Level 2:

| Implied quote | Ingredients | Vector check | Formula |
|---|---|---|---|
| Jan/Mar **bid** | Jan/Feb bid + Feb/Mar bid | (Jan +1, Feb −1) + (Feb +1, Mar −1) = (Jan +1, Mar −1) | JanFeb_bid + FebMar_bid |
| Jan/Mar **ask** | Jan/Feb ask + Feb/Mar ask | (Jan −1, Feb +1) + (Feb −1, Mar +1) = (Jan −1, Mar +1) | JanFeb_ask + FebMar_ask |
| Jan/Feb **bid** | Jan/Mar bid + Feb/Mar **ask** | (Jan +1, Mar −1) + (Feb −1, Mar +1) = (Jan +1, Feb −1) | JanMar_bid − FebMar_ask |
| Jan/Feb **ask** | Jan/Mar ask + Feb/Mar **bid** | (Jan −1, Mar +1) + (Feb +1, Mar −1) = (Jan −1, Feb +1) | JanMar_ask − FebMar_bid |
| Feb/Mar **bid** | Jan/Mar bid + Jan/Feb **ask** | (Jan +1, Mar −1) + (Jan −1, Feb +1) = (Feb +1, Mar −1) | JanMar_bid − JanFeb_ask |
| Feb/Mar **ask** | Jan/Mar ask + Jan/Feb **bid** | (Jan −1, Mar +1) + (Jan +1, Feb −1) = (Feb −1, Mar +1) | JanMar_ask − JanFeb_bid |

The pattern is the one from Level 2: *any two books imply the third*, with one bid formula and one ask formula per target. The side rule follows from the arithmetic. To imply the wide spread (Jan/Mar), you *add* two narrow spreads on the same side. To imply a narrow spread, you *subtract* the other narrow spread from the wide one, and subtracting flips the side, just as a spread bid becomes a February ask in Confusion 3. A quick check with this exercise's numbers: if a real Jan/Mar bid at −$3.50 and a real Feb/Mar ask at −$1.50 were resting, they would imply a Jan/Feb bid of −3.50 − (−1.50) = **−$2.00**, which is B1's price. That is how it should be, since the three prices satisfy −2.00 + (−1.50) = −3.50.

Why did the chapter leave these quotes out? They use only two real orders, so they are as "first-generation" as anything in Levels 3 and 4. However, they fit neither of CME's definitions, because both implied IN and implied OUT involve the outright market. They also need manufactured leg prices, as (f) showed. Most importantly, they multiply the work: in a 12-month strip every set of three months forms such a triangle of spreads, which is 220 triangles of 6 formulas each, raising the 396 `pair()` computations of the *Engineering Deep-Dive* to **1,716**. The next chapter starts from exactly this point.
