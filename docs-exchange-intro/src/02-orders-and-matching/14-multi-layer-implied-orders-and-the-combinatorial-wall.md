# Multi-Layer Implied Orders and the Combinatorial Wall

The previous chapter combined exactly two real orders at a time. A January ask plus a spread bid implied a February ask; a January bid plus a February ask implied a spread bid. A curious developer immediately asks the next question: *if an implied February ask can be traded against, can it also be used as an ingredient?* Combine it with a Feb/Mar spread and you get an implied March ask. Combine that with a Mar/Apr spread and you get an implied April ask. Why stop?

This chapter answers that question. It starts with a real multi-generation example from ICE, then uses a graph to explain what is easy to calculate and where the work grows. That growth is **the combinatorial wall**: why venues limit which routes can trade, how much depth they publish, or when implication runs.

The short version: in the simple, uncrossed market model used here, a shortest-path search finds the *single best* implied price without listing every route. But a price is not yet an executable quote. The engine must know which orders back it, how many lots they can supply without being counted twice, and which route gets priority. The number of possible routes grows factorially; execution, validation and market-data work also grow as more books become connected.

## Generations: Counting the Links in the Chain

We need a precise way to say how "deep" an implied quote is. This chapter uses the convention implied by the ICE example below:

- **Generation 0**: a real order, resting in its own book.
- **Generation 1**: an implied quote backed by **two** distinct real orders.
- **Generation 2**: an implied quote backed by **three** distinct real orders. One way to find it is to extend a generation-1 route by one more real order.
- **Generation *k***: backed by ***k* + 1** distinct real orders, not counting the order that trades against it.

Venues word this differently. CME's matching-priority documentation, for instance, labels outright orders "generation 0" and spread orders "1st generation" when ordering sources for allocation [CME Group Client Systems Wiki, *Futures Implied Order Matching Priority*]. What matters is the underlying quantity: *how many real orders must execute together for one implied lot to trade*. That number drives every cost in this chapter.

## A Real Multi-Generation Example (ICE)

Trader X wants to **sell five Sep/Nov spreads**: sell September and buy November in one order. No one has placed a bid in the Sep/Nov book. A generation-1 engine still finds no bid there, but a generation-2 engine can fill all five spreads at **−1.45**. What can the deeper engine see that the other one cannot?

The prices come from the September–October–November example in the [ICE Futures Implied Prices FAQ](https://www.ice.com/publicdocs/technology/Additional_Implieds_FAQ.pdf). The traders and sizes are added for this walkthrough:

| Book | Side | Price | Lots | Who |
|---|---|---|---|---|
| September | Bid | 75.90 | 10 | Trader P |
| October | Ask | 76.83 | 8 | Trader Q |
| Oct/Nov spread | Bid | −0.52 | 5 | Trader R |

Q and R together can sell November at **77.35**; P is already bidding **75.90** for September. X can therefore sell September and buy November at a spread price of **75.90 − 77.35 = −1.45**. Each lot requires one lot from P, Q and R, so R's five spreads cap the fill. The exchange executes the three monthly legs together or not at all.

As before, the spread price is near month minus far month, and a spread bid buys the near month and sells the far month. The vector derivation shows how the engine gets to the same result:

**Generation 1, implied IN: a Sep/Oct spread bid at −0.93.**

```
  Buy Sep at 75.90           v = (Sep +1)              c = +75.90
+ Sell Oct at 76.83          v = (Oct −1)              c = −76.83
  ------------------------------------------------------------------
                             v = (Sep +1, Oct −1)      c =  −0.93   → Sep/Oct spread BID at −0.93
```

**Generation 1, implied OUT: a November ask at 77.35.**

```
  Sell Oct at 76.83          v = (Oct −1)              c = −76.83
+ Buy Oct/Nov at −0.52       v = (Oct +1, Nov −1)      c =  −0.52
  ------------------------------------------------------------------
                             v = (Nov −1)              c = −77.35   → November ASK at 77.35
```

**Generation 2: a Sep/Nov spread bid at −1.45**, built from the real September bid and the *implied* November ask:

```
  Buy Sep at 75.90           v = (Sep +1)              c = +75.90
+ implied Sell Nov at 77.35  v = (Nov −1)              c = −77.35
  ------------------------------------------------------------------
                             v = (Sep +1, Nov −1)      c =  −1.45   → Sep/Nov spread BID at −1.45
```

Unpack the implied November ask and the generation-2 quote is the sum of all **three** real orders: 75.90 − 76.83 − 0.52 = −1.45, with the October legs cancelling. The same number appears if you combine the implied Sep/Oct bid (−0.93) with the real Oct/Nov bid (−0.52). Both calculations use **the same P, Q and R orders**. They describe one five-lot source, not two five-lot sources. For pricing and sizing, expand a route back to its real orders: use their original limits, not a potentially rounded price displayed for an intermediate implied quote, and never reuse a lot.

### Executing a generation-2 trade

Trader X submits an order to **sell** 5 Sep/Nov spreads at −1.45. The engine must commit **four** order fills atomically:

| Participant | Does | Position change | Price(s) |
|---|---|---|---|
| X (incoming) | sells 5 Sep/Nov spreads at −1.45 | Sep −5, Nov +5 | Sep 75.90, Nov 77.35 |
| P | buys 5 September | Sep +5 | 75.90 |
| Q | sells 5 October | Oct −5 | 76.83 |
| R | buys 5 Oct/Nov spreads at −0.52 | Oct +5, Nov −5 | Oct 76.83, Nov 77.35 |

The same trade as a sequence of events. Note that the engine validates every fill before committing any of them, exactly as in the previous chapter's three-party example, only with one more participant:

```{.mermaid width=600}
sequenceDiagram
    participant X as Trader X (sells Sep/Nov)
    participant ME as Matching Engine
    participant P as Trader P (Sep bid 75.90)
    participant Q as Trader Q (Oct ask 76.83)
    participant R as Trader R (Oct/Nov bid −0.52)

    X->>ME: SELL 5 SEP/NOV @ −1.45
    Note over ME: Implied Sep/Nov bid −1.45 × 5 found<br/>(generation 2: P + Q + R).<br/>All four fills validated, then committed atomically.
    ME->>P: Fill 1: P BUYS 5 SEP @ 75.90 (from X)
    ME->>Q: Fill 2: Q SELLS 5 OCT @ 76.83 (to R)
    ME->>R: Fill 3: R BUYS 5 OCT/NOV @ −0.52<br/>(Oct 76.83, Nov 77.35)
    ME->>X: Fill 4: X SELLS 5 SEP/NOV @ −1.45<br/>(Sep 75.90, Nov 77.35)
    Note over ME: Monthly leg trades: SEP 5@75.90,<br/>OCT 5@76.83, NOV 5@77.35
```

Follow the futures positions, month by month: X sells September to P; Q sells October to R; R sells November to X. These are **three leg trades** satisfying **four orders**, not four separate matches. The diagram shows the economic fills, not the exchange's exact trade-report messages.

Check the columns. **Positions** sum to zero in every month: September −5 + 5 = 0; October −5 + 5 = 0; November +5 − 5 = 0. **Leg prices** are consistent with every order: X's legs differ by 75.90 − 77.35 = −1.45 ✓; R's legs differ by 76.83 − 77.35 = −0.52 ✓; P and Q trade exactly at their limits. **Signed price amounts** balance too: X contributes 5 × 1.45 = 7.25, P contributes 5 × 75.90 = 379.50, Q contributes −5 × 76.83 = −384.15, and R contributes 5 × (−0.52) = −2.60. The sum is **0**. This is the previous chapter's `c` bookkeeping, not cash transferred upfront on a futures trade.

**What remains?** P has five lots left, Q has three, and R is fully filled. The implied November ask and Sep/Nov bid disappear because both needed R. The Sep/Oct bid survives at −0.93 for min(5, 3) = **three lots**, down from eight. The same five lots were removed from every route that used them. **Multi-layer implication, like single-layer implication, only adds routes.**

### Why go deeper at all?

If deeper implication only adds routes, why would an exchange bother? Because sometimes the deeper route is the *only* route. Here are the prices available to match against before X trades, without applying any market-data publication limits:

| Book | Real orders in this book | Generation-1 engine | Generation-2 engine |
|---|---|---|---|
| September | P: bid 75.90 × 10 | bid 75.90 × 10 (real) | bid 75.90 × 10 (real) |
| October | Q: ask 76.83 × 8 | ask 76.83 × 8 (real) | ask 76.83 × 8 (real) |
| November | *none* | implied ask 77.35 × 5 (Q + R) | implied ask 77.35 × 5 (Q + R) |
| Sep/Oct spread | *none* | implied bid −0.93 × 8 (P + Q) | implied bid −0.93 × 8 (P + Q) |
| Oct/Nov spread | R: bid −0.52 × 5 | bid −0.52 × 5 (real) | bid −0.52 × 5 (real) |
| Sep/Nov spread | *none* | **nothing** | **implied bid −1.45 × 5 (P + Q + R)** |

Why can the generation-1 engine not price the Sep/Nov spread? It needs a September bid plus a *real* November ask, or, if it supports implication from two spreads, a *real* Sep/Oct bid plus a *real* Oct/Nov bid. Neither pair exists. X can still assemble the position with two orders: sell September to P and buy November against the generation-1 implied ask. With no implication at all, X would need three orders: sell September, buy October, and sell the Oct/Nov spread. In either case, the separate orders expose X to the market moving between fills. The generation-2 route removes that risk for X's single spread order.

Here deeper implication adds a route where none existed in the target book. It can also improve a price the engine could already quote, as the March example below shows. The question is how often deeper search adds executable liquidity or improves its price, and whether that benefit is worth the cost.

### When leg prices must be manufactured

In the ICE example, only September and October have outright orders: their limits fix the prices at 75.90 and 76.83. There is no outright November order. Its price follows from October's price and R's spread: 76.83 − (−0.52) = 77.35. That is a derived price, not a free choice. Now take two spread orders and nothing else:

| Book | Side | Price | Lots |
|---|---|---|---|
| Jan/Feb spread | Bid | −2.00 | 30 |
| Feb/Mar spread | Bid | −1.50 | 20 |

The vectors (Jan +1, Feb −1) and (Feb +1, Mar −1) add up to (Jan +1, Mar −1): an implied **Jan/Mar spread bid** at (−2.00) + (−1.50) = **−3.50**, for min(30, 20) = 20 lots. Only two real orders are involved, so it is a generation-1 quote, but of a third kind that is neither CME's "implied IN" (spread from outrights) nor "implied OUT" (outright from spread): a spread implied from two other spreads.

When a Jan/Mar spread seller hits it for 20 lots, three participants take **six** leg positions (the seller: Jan −20, Mar +20; the Jan/Feb bidder: Jan +20, Feb −20; the Feb/Mar bidder: Feb +20, Mar −20). The two February legs trade *between the two spread bidders*. Only differences are fixed: Jan − Feb = −2.00 and Feb − Mar = −1.50. Unlike the ICE example, no outright order pins down *any* of those prices. The engine must first pick an anchor by a documented rule, for example a last trade or settlement price. With February anchored at 77.00, the legs become January 75.00, February 77.00, March 78.50, and every spread's legs differ by exactly its price. The rule must be deterministic and all the resulting leg prices must be on-tick and within their limits. If no permitted assignment is available, the sum of the spread limits alone is not enough to execute the route.

## The Graph View: Implied Pricing Is a Path Problem

To reason about chains of any length, the vector model becomes a graph. Start with one lot per leg and raw prices, before applying venue rules such as tick rounding and matching eligibility.

- Draw one **node** per delivery month, plus one special node **$** for the pricing side of an outright order. An outright edge has $ at one end; a spread edge joins two months. The $ node is bookkeeping, not a transfer of the futures notional.
- Every resting order becomes a **directed edge** u → v, meaning "this order is willing to go long u and short v". A buy of January is the edge Jan → $ (long January, giving up cash); a sell of January is $ → Jan; a Jan/Feb spread bid is Jan → Feb; a Jan/Feb spread ask is Feb → Jan.
- Give each edge a **weight** equal to the order's cash amount c from the previous chapter: the most it is willing to pay per unit. A negative weight means the order needs to *receive* at least that much.

| Resting order | Edge | Weight (= cash paid c) | Example |
|---|---|---|---|
| Outright bid at P | Month → $ | +P | Jan bid 74.40 → weight +74.40 |
| Outright ask at P | $ → Month | −P | Jan ask 75.00 → weight −75.00 |
| Spread bid at S | Near → Far | +S | Jan/Feb bid −2.00 → weight −2.00 |
| Spread ask at S | Far → Near | −S | Jan/Feb ask −1.80 → weight +1.80 |

Read the spread rows slowly: they are the previous chapter's sign convention in graph form. A spread bid goes *from* the near month (bought) *to* the far month (sold), and its weight is the spread price itself, sign included.

![The four kinds of edge, using the orders from the table. Each book can produce an arrow in each direction: its bids point one way, its asks the other. The arrow always leaves the node the order buys and enters the node it gives up.](assets/implied-edge-rules-small.png)

Step back and look at the whole strip this way, and the previous chapter's circle of 78 books takes on a new meaning. Put $ in the middle. Each outright book is now a spoke between a month and $, and each spread book is a chord between two months:

![The 12-month strip as a graph. Each line is one order book: a spoke for each outright, a chord for each spread. Each line can carry orders in both directions: bids one way, asks the other.](assets/implied-hub-78-edges-small.png)

Every one of the 78 books is now a single line, and every pair of the 13 points is joined. A route follows the arrows from one endpoint to another. Its intermediate nodes cancel; the endpoints tell you which book and which side it quotes.

Now the whole theory of implied pricing fits in one sentence:

> **A path of resting orders from node x to node y is an implied order to go long x and short y, and the most it will pay is the sum of the weights along the path.**

The intermediate nodes cancel, exactly as the October legs cancelled above. Some checks against examples you already know:

- Path $ → Jan → Feb (Jan ask 75.00, weight −75.00; spread bid −2.00, weight −2.00): long nothing, short February, paying −77.00, that is, *receiving* 77.00. An implied **February ask at 77.00** ✓ (previous chapter, Level 3).
- Path Jan → $ → Feb (Jan bid 74.40, weight +74.40; Feb ask 76.60, weight −76.60): long January, short February, paying −2.20. An implied **spread bid at −2.20** ✓ (previous chapter, Level 4).
- Path Sep → $ → Oct → Nov (Sep bid +75.90, Oct ask −76.83, Oct/Nov bid −0.52): long Sep, short Nov, paying −1.45. The ICE generation-2 **Sep/Nov bid at −1.45** ✓.

Figure: the ICE example as a graph. Each arrow is one real order, and together the three arrows form the path of the generation-2 Sep/Nov bid.

```{.mermaid width=560}
flowchart LR
    SEP((Sep))
    CASH(("$"))
    OCT((Oct))
    NOV((Nov))
    SEP == "P: Sep bid 75.90<br/>weight +75.90" ==> CASH
    CASH == "Q: Oct ask 76.83<br/>weight −76.83" ==> OCT
    OCT == "R: Oct/Nov bid −0.52<br/>weight −0.52" ==> NOV
```

Read the picture from left to right and translate each arrow back into words. P will buy September and give up cash (Sep → $). Q will take cash and give up October ($ → Oct). R will take October and give up November (Oct → Nov). Chain them and the intermediate nodes ($ and October) are each entered once and left once, so they cancel: what remains is "long September, short November", the Sep/Nov spread bid. Its price is the sum along the path: +75.90 − 76.83 − 0.52 = −1.45. Every sub-path is an implied quote too: Sep → $ → Oct is the Sep/Oct bid at −0.93, and $ → Oct → Nov is the November ask at 77.35.

The generation of an implied quote is the number of edges in its path, minus one. For these 1:1 instruments, we count only **simple paths**: they never visit the same node twice, including $. Revisiting a node inserts a closed loop with no net position into the route. That loop is a separate trading opportunity if it can match; it is not part of the quote from the start to the end.

**For a given pair of endpoints, start with the maximum-weight path from x to y.** Whether that path is a bid or an ask depends on its direction. A path from a near month to a far month is a spread bid, and its price is the weight. A path in the opposite direction is a spread ask, and its price is minus the weight. Likewise, the best February ask is the maximum-weight path from $ to Feb, with the weight negated (−77.00 means an ask at 77.00). A single edge is a direct order; a route needs at least two edges to be implied. To use a *shortest-path* algorithm, negate all the edge weights and minimise the resulting costs.

**A cycle tests for a cross.** A cycle returns to its starting node, so its position vector is zero. In the raw price arithmetic, a negative total weight leaves a shortfall, zero is a **lock** (prices meet), and a positive total is a **cross** (there is surplus). A January bid at 75.00 and ask at 74.99 form a cycle of weight +0.01. Whether a cycle actually matches also depends on whether the orders are eligible to trade together and whether the engine can assign valid leg prices.

After negating weights, a cross becomes a **negative-cost cycle**. That matters because a shortest-path search that allows repeated nodes can make a route look cheaper by taking a lap around the cycle. If the graph has no negative-cost cycles, removing a loop never worsens the cost, so a cheapest route can always be found among simple paths. That is the condition under which Bellman–Ford gives the best price without enumerating the routes. The next two examples show why a bounded engine must pay attention to this assumption.

The previous chapter's "free money" example (Level 8) is exactly such a cycle. A January ask at 74.95, a Jan/Feb spread bid at −2.00 and a February bid form the loop $ → Jan → Feb → $. Whether the books are crossed depends only on the sign of the loop's total weight:

![The same three-order cycle with two different February bids. On the left the weights sum to −0.02: the February bid is two cents below the implied February ask, and nothing can trade. On the right they sum to +0.02: the three orders could trade with one another with two cents to spare if the engine allows the match.](assets/implied-crossed-cycle-small.png)

### A crossed cycle a first-generation engine cannot see

The previous chapter (Level 8) promised an example of why implied bids are allowed to sit above implied offers. The graph view makes it easy to see. Take four real orders across three months:

| Real order | Price | Edge | Weight |
|---|---|---|---|
| January bid | 75.00 | Jan → $ | +75.00 |
| Jan/Feb spread ask | −2.00 | Feb → Jan | +2.00 |
| March ask | 77.40 | $ → Mar | −77.40 |
| Feb/Mar spread ask | −0.45 | Mar → Feb | +0.45 |

The four edges form the cycle $ → Mar → Feb → Jan → $, with weight −77.40 + 0.45 + 2.00 + 75.00 = **+0.05**. The weight is positive, so the family of books is crossed: the four orders could trade with one another with five cents per barrel to spare. In prices: the January bid and the Jan/Feb spread ask imply a February **bid** of 75.00 − (−2.00) = 77.00, while the March ask and the Feb/Mar spread ask imply a February **ask** of 77.40 + (−0.45) = 76.95. The implied February bid sits five cents above the implied February ask.

Why did a first-generation engine not trade it? When the last of the four orders arrived, closing the cycle would have meant combining it with the *three* others, which is a second-generation construction. A first-generation engine checks an arriving order against at most two other real orders, and the two derived February quotes do not trade against each other. CME documents that it stops disseminating the **implied bid** in a locked or crossed implied market, even though that bid can still be traded against by an eligible order [CME, *Implied Orders*]. An engine that supported and allowed this four-order match could close the cycle when the last order arrived.


### Finding the best route, step by step

How does an engine actually search? The core of Bellman–Ford is easy to run by hand, and doing so once makes "shortest path" concrete. Take a fresh three-month strip (new prices, chosen to keep the arithmetic easy) and ask: **what is the cheapest way to buy one March lot?** That is the best (lowest) March ask, real or implied. The resting orders that can help a buyer are:

| Order | Edge | Cost to the buyer of using this edge |
|---|---|---|
| January ask 70.00 | $ → Jan | 70.00 |
| February ask 70.70 | $ → Feb | 70.70 |
| March ask 71.20 (real) | $ → Mar | 71.20 |
| Jan/Feb spread bid −0.60 | Jan → Feb | 0.60 |
| Feb/Mar spread bid −0.45 | Feb → Mar | 0.45 |
| Jan/Mar spread bid −1.10 | Jan → Mar | 1.10 |

The "cost" column is simply the negated weight, which is easier to read when shopping: it is what you pay to move one step along the edge. For example, the Jan/Feb spread bidder will take January from you and give you February, provided February is priced 0.60 above January, so turning one January lot into one February lot costs 0.60.

By now the same number has appeared in three forms: as a **weight** (what the order pays, used in the graph view), as a **cost** (minus the weight, used in this search) and as a **quoted price** (what traders see on screen). This table keeps them apart:

| | Outright ask at 70.00 | Outright bid at 74.40 | Spread bid at −0.60 | Spread ask at −1.80 |
|---|---|---|---|---|
| Weight (what the order pays) | −70.00 | +74.40 | −0.60 | +1.80 |
| Cost (= −weight) | 70.00 | −74.40 | 0.60 | −1.80 |
| Quoted price | 70.00 | 74.40 | −0.60 | −1.80 |

The rule that ties them together: for an **ask**, the quoted price equals the cost; for a **bid**, the quoted price equals the weight. That is why a search for the cheapest *ask* works with costs, and the best *bid* is a maximum-weight path.

The algorithm keeps a table "cheapest known cost to get long each month" and improves it in **rounds**. Round *k* starts with the previous round's results and tries every edge u → v: "is (best cost of u from the previous round) + (edge cost) cheaper than what I know for v?" If so, it records the cost and the predecessor **in the previous round**, so it can reconstruct the route without exceeding the hop limit. This check is called **relaxing** the edge. Round *k* considers at most *k* edges, which in this uncrossed example gives the best route up to generation *k* − 1:

![One relaxation step, from round 2 of the search below. Going long January costs 70.00, and the Jan/Feb spread bid turns that January lot into a February lot for 0.60 more, which beats the 70.70 of the real February ask.](assets/implied-relaxation-small.png)

| Round (max orders) | Jan | Feb | Mar | What changed |
|---|---|---|---|---|
| 0 | — | — | — | Start: only $ is reachable, at cost 0. |
| 1 (generation 0) | 70.00 | 70.70 | 71.20 | Each month via its own real ask. |
| 2 (generation ≤ 1) | 70.00 | **70.60** | **71.10** | Feb: 70.00 + 0.60 = 70.60 beats 70.70. Mar: candidates 71.20 (real), 70.70 + 0.45 = 71.15 (via real Feb), 70.00 + 1.10 = 71.10 (via Jan/Mar spread); best 71.10. |
| 3 (generation ≤ 2) | 70.00 | 70.60 | **71.05** | Mar: 70.60 (round-2 Feb) + 0.45 = 71.05 beats 71.10. |
| 4 | 70.00 | 70.60 | 71.05 | No change: stop. |

The same four rounds as pictures:

![The search for the cheapest March lot, round by round. Each box holds the cheapest known cost of getting long that month. Orange marks the values that improved in that round and the edges that improved them. The last panel follows the remembered edges back from March to $, which recovers the winning route.](assets/implied-bellman-ford-rounds-small.png)

Read the answer from the table. The best March ask is **71.05**, reached by the route $ → Jan → Feb → Mar (January ask, Jan/Feb bid, Feb/Mar bid): a generation-2 implied quote, 0.15 better than the real March ask. Two observations:

1. **The number of rounds sets the hop budget.** Here a generation-1 search stops after round 2 at 71.10; a generation-2 search runs one more round and finds 71.05. A longer route can beat a shorter one.
2. **A best price does not give you depth.** The search touches each edge once per round rather than listing every route. But the 71.05 and 71.10 routes both depend on the same January ask, so they cannot both be sold in full.

**What a hop limit alone cannot do.** In a five-month strip, take the four-order crossed snapshot above and add just one more order: an April ask at 80.00. A five-edge search can follow $ → Mar → Feb → Jan → $ → Apr. The cycle contributes −0.05 in costs, so the search reports **79.95**. But $ → Apr at **80.00** is the only simple route to April. The search has attached the profit from a separate cycle to the April ask. Counting rounds limits the length of a *walk*, not whether it revisits a node.

!!! info "Bellman–Ford in brief"

    **Origin.** Lester Ford (1956) and Richard Bellman (1958) published the algorithm independently, and Edward Moore found it at about the same time, so it is sometimes called Bellman–Ford–Moore. It solves the *single-source shortest-path* problem: the cheapest route from one starting node to every other node of a graph.

    **The idea.** Give the source cost 0 and every other node "unknown". With the round-by-round update above, round *k* gives the cheapest walk of at most *k* edges. If there are no negative-cost cycles, a cheapest route can be simple (on a tie, prefer fewer edges). A simple route uses at most V − 1 edges in a graph of V nodes: 12 for the 13-node strip graph.

    **Why not Dijkstra?** Dijkstra's algorithm (1959) is faster and better known, but it requires every edge cost to be zero or more. Implied-pricing graphs contain negative costs: every bid edge into $ has cost −P (the bidder pays *you*), and so does a spread bid at a positive price. Bellman–Ford handles negative costs correctly.

    **Negative cycles are crossed markets in the raw model.** If a negative-cost cycle is reachable from the starting node, every extra lap makes routes through it cheaper. Standard Bellman–Ford detects a reachable negative cycle if a cost still improves in round V (see [MIT's Bellman–Ford lecture notes](https://ocw.mit.edu/courses/6-006-introduction-to-algorithms-fall-2011/5edb13fb34cbe7f4cdccc13d131772e7_MIT6_006F11_lec17.pdf)). A stop after fewer rounds to enforce a generation limit is not a negative-cycle check.

    **Generation limits need two checks.** Read only the *previous* round's costs and stop after *g* + 1 rounds for generation *g*. This suffices for pricing simple routes if no negative-cost cycle can fit into a walk within that budget. Otherwise the recurrence is not enough to find the best simple route: discarding a looping winner does not recover the best legal alternative. And a mathematically valid route still needs to pass the venue's execution checks.

    **One search per starting node.** A search from $ prices the best ask in every outright book at once: a route $ → x means "short x". Bids and spreads need routes that *start* at a month (x → $ is a bid for x; x → y is a bid for the x/y spread), so the engine also searches once from each month: 13 searches in all, which together price both sides of all 78 books.

    **Cost.** For raw best-price search, one best price per book side is enough: at most 2 × 78 = 156 edges. One search is at most 12 × 156 = 1,872 relaxation checks, and all 13 together fewer than 25,000. This is a count of work, not a latency estimate: it excludes resolving ties, walking deeper orders when the best ones are ineligible, and computing executable size.

ICE says its engine determines the best bid and offer regardless of generation within the eligible range of a given strip type [ICE, *ICE Futures Implied Prices* FAQ]. That describes the result it offers, not the algorithm it uses. The March example explains why finding one best price need not mean enumerating every possible route.

So where is the wall?

## The Combinatorial Wall

The best price is one number per book side. An exchange needs a great deal more than that, and each additional requirement is where the growth hides.

### 1. The number of routes grows factorially

Start small enough to count by hand. With three months (January, February, March) and every spread listed, the routes from $ to March are:

- **Generation 0:** $ → Mar, the real March ask. 1 route.
- **Generation 1:** $ → Jan → Mar and $ → Feb → Mar. 2 routes.
- **Generation 2:** $ → Jan → Feb → Mar and $ → Feb → Jan → Mar. 2 routes.

That makes five routes in all. Each route picks some of the other months and an *order* in which to visit them, and the number of such choices is what grows. (Exercise E9 asks you to repeat the count for four months.)

Now scale up to a model strip of **M = 12** consecutive monthly contracts, with every outright and every calendar spread between any two months listed: 12 outright books plus 12 × 11 / 2 = 66 spread books. (Real venues list fewer spreads, but many list a lot of them.) In the graph that is 13 nodes (12 months plus $), every pair joined by orders on both sides.

How many distinct *routes* (simple paths) lead from $ to, say, the December node, i.e. how many different constructions could produce an implied December ask? A route with L real orders visits L − 1 intermediate months chosen in order from the 11 others, so there are 11! / (12 − L)! routes of length L. The figure below draws the first four generations for the implied December ask. Each panel's black arrows show one example route. The orange lines show every line that at least one route of that generation uses, darker where more routes share it:

![Routes from $ to December, generation by generation. At generation 1 each route passes through one other month; by generation 3 almost every line in the strip is part of some route.](assets/implied-routes-by-gen-small.png)

The table counts them all:

| Generation (real orders − 1) | Routes of exactly this length | Cumulative routes up to this generation |
|---|---|---|
| 0 (the real December book) | 1 | 1 |
| 1 | 11 | 12 |
| 2 | 110 | 122 |
| 3 | 990 | 1,112 |
| 4 | 7,920 | 9,032 |
| 5 | 55,440 | 64,472 |
| 11 (no limit) | 39,916,800 | 108,505,112 |

On a logarithmic scale, where each gridline is ten times the one below, the cumulative count looks like this:

![Cumulative number of routes from $ to December as the maximum generation grows. Each step multiplies the total several times over, until the very last steps, where few months remain to choose from.](assets/implied-route-wall-small.png)

That is for **one** side of **one** of 78 books, with a single price level per side. More price levels add choices along each route. A best-price search can avoid enumerating those choices, but one winning path does not tell the engine how to allocate fills or what depth it can offer.

### 2. Equal prices still need a priority rule

When several routes offer the same implied price, the price alone does not say which real orders trade. CME's FIFO futures rules rank competing implied sources by generation and then criteria such as strategy type, contract expiries and instrument identifiers. Non-FIFO markets use their own allocation steps and can use the same ranking as a tie-break [CME, *Futures Implied Order Matching Priority*]. The engine needs to follow the applicable rule and make the same decision on replay. It need not always enumerate every tied path: that depends on the allocation rule and how it is implemented.

### 3. Quantity and depth depend on both capacity and priority

One route can supply at most the size of its smallest order. For several routes, think of each order as a pipe with its own capacity. In the simple 1:1 graph, **minimum-cost flow** models a global question: if the engine can choose all allocations together, what is the cheapest way to fill a fixed quantity without exceeding any capacity? That is not necessarily the ladder an engine can execute under price priority. Once a match commits, the engine cannot reroute that fill to make more size available.

Reuse the March example: remove the real March ask and give each remaining order one lot.

| Route to March | Ask | Orders that overlap with the cheapest route |
|---|---|---|
| $ → Jan → Feb → Mar | **71.05** | The cheapest route |
| $ → Jan → Mar | 71.10 | January ask |
| $ → Feb → Mar | 71.15 | Feb/Mar spread bid |

Filling the cheapest route consumes both shared orders. The other two routes disappear, so **only one March lot trades**. A global allocation seeking two lots could instead use the 71.10 and 71.15 routes: they share no orders with *each other*. The arithmetic is valid, but it skips the best-priced route. To predict executable depth, apply the engine's actual priority and update the remaining orders after each fill. Do not add route quantities or publish a globally optimised quantity as if that were the same thing.

### 4. One order change can reach every book

One cancellation can invalidate routes in many books at once. This can change the best price, reduce size at the same price, or leave the displayed quote unchanged if other orders replace the lost route. The number of books with possible dependencies is a bound on the work, not a count of market-data messages.

Even the tiny ICE example shows the effect. Suppose Trader Q cancels the October ask **before** X's trade. A generation-2 engine updates four books; if it publishes every affected level in this example, market data shows these four changes:

| Book | Before Q's cancel | After | Why |
|---|---|---|---|
| October | ask 76.83 × 8 (real) | empty | Q's own order is gone. |
| Sep/Oct spread | implied bid −0.93 × 8 | empty | It was built from P + **Q**. |
| November | implied ask 77.35 × 5 | empty | It was built from **Q** + R. |
| Sep/Nov spread | implied bid −1.45 × 5 | empty | It was built from P + **Q** + R. |

One cancel, four book changes. A generation-1 engine would have had three (it had no Sep/Nov quote). Matching must see the revised order state before it can reuse a route; publication need only send changes to the levels it actually displays. In the previous chapter's first-generation benchmark, one outright side change dirtied 22 implied sides: 11 outright sides with 11 routes each, and 11 spread sides with one route each. At generation 2, a single outright side can have up to 121 implied routes rather than 11 (110 new routes of exactly generation 2).

In the fully connected 12-month strip, the ripple goes further than "dozens". Take a single June ask and ask which books *could* have a quote that depends on it:

![Books whose implied quotes can depend on one June ask, by maximum generation. Each line is one book, as in the strip graph earlier in the chapter.](assets/implied-cancel-ripple-small.png)

- **Generation 0:** only the June book itself.
- **Generation ≤ 1:** add one other real order to the June ask. A spread order with June as one leg turns it into an implied ask in another month (11 outright books). A bid in another month turns it into an implied spread quote against June (11 spread books). Total 1 + 11 + 11 = **23 books**.
- **Generation ≤ 2:** add two other real orders. A bid in month X, the June ask, and a spread order joining June to month Y form an implied X/Y spread quote, for *any* two months other than June. That reaches the remaining 55 spread books: **all 78 books**.

**Books are not sides.** With at most three edges per route, the June ask can affect one side of each of the first 23 books (including its own real ask), but both sides of each of the 55 other spreads: **23 + 2 × 55 = 133 of 156 sides**. In a route such as X → $ → Jun → Y, swapping X and Y gives the opposite side of the X/Y spread and still uses the June ask. These are possible dependencies, not necessarily changed quotes. Tracking which routes use each order can narrow the work; the matching engine must not assume an affected price or size is unchanged without checking.

### 5. Atomic execution grows with the chain

A generation-*k* match fills *k* + 1 resting orders plus the incoming one as one indivisible unit. Every leg must pass the relevant price, tick, risk and self-match checks before anything commits. Leg prices must either follow from existing anchors or be assigned by rule, and each participant needs a correct execution report. The longer the route, the more orders must pass those checks together. One failed leg prevents that route from committing; it does not invalidate other eligible routes.

### 6. Multi-legged strategies leave the world of paths

Everything so far assumed two-legged instruments: edges connect exactly two nodes. Real venues also list **butterflies** (buy 1 near, sell 2 middle, buy 1 far: CME launched implied IN *and* implied OUT functionality for Eurodollar butterflies in 2004, describing the new implied OUT functionality as "an industry first", and covered only the first three years of the Eurodollar curve [CME press release, 18 October 2004]), **condors**, **packs and bundles** (a strip of four or more consecutive contracts traded as one), and **ratio inter-commodity spreads** (for example, CME Treasury spreads in which legs trade in ratios such as 3:2, where implied prices can even fall on a grid finer than the direct spread's ticks [Carruthers, 2018]).

A butterfly's vector has entries (+1, −2, +1). It is not an edge between two nodes; it touches three at once, with a weight of 2 in the middle. In graph language it is a **hyperedge**: an edge that touches three or more nodes at once. Finding a set of resting orders whose vectors, with integer multiplicities, sum exactly to a target vector is no longer a path problem. In general it is an **integer programming** problem (roughly: choose a whole number of each order so that everything adds up exactly, like paying an exact amount using coins of awkward sizes), a class for which no efficient general algorithm is known, and whose best-known methods can take exponential time in the worst case. An exchange cannot afford "exponential in the worst case" inside a matching loop that must answer in microseconds, deterministically, after every event.

### 7. More routes do not guarantee more executable liquidity

Each extra generation adds routes to the same real orders. A new route can make an empty market tradeable (ICE's Sep/Nov example), improve an existing price (March at 71.05 instead of 71.10), or add size if it can use capacity the other routes leave available. It can also add nothing if it loses on price or shares the same bottleneck. Route length alone does not determine price. Measure how often additional routes yield an eligible price or fill that the shallower engine would miss, and compare that benefit with the extra validation, allocation and update work.

## How Real Venues Draw the Line

Venues bound implication in several ways. The examples below are from their own documentation.

**Limit the number of generations.** CME's implied options functionality is limited to generation 1: "all implied options orders must be built directly from customer orders; implied orders cannot be used to create another implied order (second generation implied)" [CME Group Client Systems Wiki, *Implied Options*].

**Limit the set of instruments.** CME's 2004 implied butterfly functionality covered only the first three years of the Eurodollar curve [CME, 18 October 2004]. ICE describes implication regardless of generation within the eligible range of a given strip type (month, quarter, season or calendar) [ICE, *ICE Futures Implied Prices* FAQ]. Restricting the set can mean fewer nodes or fewer edges; Exercise E4 shows how limiting spreads to adjacent months alone cuts the route count.

**Limit what is published.** CME's MDP 3.0 feed carries two implied bid and ask levels for each implied-eligible futures contract [CME, *MDP 3.0 – Implied Book*]. That's a limit on the feed, not on how many routes matching may use. Even the best displayed level still needs the correct quantity and a valid set of backing orders.

**Limit when it runs.** CME implied options can be enabled by a request for quote (RFQ), from a participant or the engine, for a configurable time interval. Further RFQs do not extend an active timer [CME, *Implied Options*].

Two further practical restrictions appear in venue documentation. On some products, implied prices are rounded outwards to the applicable tick and direct liquidity at the rounded price keeps priority (Carruthers documents this for CME Treasury inter-commodity spreads). CME requires the product group to be open before enabling implied options [CME, *Implied Options*], and lists trades outside price limits as a reason to suspend implied calculation [CME, *Implied Orders*].

## What This Means When You Build One

If you are designing an implied-capable engine, the lesson is not "implement Bellman–Ford and you are done". It is:

1. **Make the implication depth an explicit, per-product configuration value**, defaulting to 1, and give every increase a measured latency budget. Depth is a product decision with an engineering price tag, not a free feature.
2. **Bound the instrument graph.** Decide which spreads participate in implication and keep the group small enough to live on one sequencing thread, so that atomicity comes from serialisation rather than from a distributed commit protocol.
3. **Keep candidate prices, executable routes and published depth separate.** A raw price is a candidate until the route passes the relevant checks. Update eligibility and quantities as orders change. Publish only the depth the venue promises; do not use the number of published levels to decide what the matcher can execute.
4. **Keep two-legged and multi-legged implication separate.** Paths are tractable; hyperedges (edges that touch three or more nodes at once, like the butterfly) are not. Support butterflies and packs only through explicitly enumerated, fixed construction templates, never through a general search.
5. **Test the orders behind each route.** Check conservation, available size, leg prices, limits and dependency removal at every depth. Check that two derivations of the same route cannot fill the same orders twice. For crossing, test only combinations the engine is configured and eligible to match in that state. Two calculated implied quotes can be crossed even when no allowed match was missed.

> **Key idea:** More generations expose more routes, not more underlying orders. In the uncrossed 1:1 model, shortest paths can find the best raw price without enumerating the routes. Executing or publishing that price still requires eligible orders, valid leg prices and a quantity that respects shared capacity and priority. The route count is where the factorial growth lies; the engine must measure how much of that work it takes on.

## Self-Check Exercises

*Convention: spread price = near − far; all spreads are calendar spreads of one lot per leg.*

**E1.** Real orders: March bid 80.10 × 6; March/April spread ask −0.40 × 9; April/May spread ask −0.35 × 4. What is the best implied May quote, which side is it on, what generation is it, and what quantity?

**E2.** Using the edge-weight rules of the graph view, write down the weights of: a June ask at 81.00; a June/July spread bid at −0.30; a July bid at 81.25. Is there a cycle among these three orders, and if so, is the family of books crossed?

**E3.** In the ICE example, suppose Trader R's Oct/Nov bid is cancelled. Which of the three implied quotes survive?

**E4.** Using the route table, how many routes of generation 2 or less lead from $ to one month in a fully connected strip of M = 12 months? If an exchange restricts implication to adjacent-month spreads only (Jan/Feb, Feb/Mar, … , Nov/Dec), how many routes lead from $ to December, and why?

**E5.** Real orders in a January–March strip: January ask 70.00 × 10 (Trader A); Jan/Feb spread bid −0.60 × 8 (Trader B); Feb/Mar spread bid −0.45 × 6 (Trader C). The February and March outright books are empty. (a) Find the implied March quote, its generation and its quantity. (b) Trader D sends an order to buy 6 March at 71.05. List every participant's fills with leg prices, and check positions and cash. (c) Which implied quotes remain afterwards?

**E6.** Same orders as E5, but every order is now 5 lots, and a fourth order rests: a Jan/Mar spread bid at −1.00 × 5 (Trader E). (a) List both routes to an implied March ask, with price and generation. (b) Build the correct implied March ask ladder. (c) What would a naive engine that prices each route independently publish, and why is it wrong?

**E7.** The only orders are a Feb/Mar spread bid at −0.50 × 10 (Trader F) and a Mar/Apr spread bid at −0.40 × 10 (Trader G). (a) What implied quote exists? (b) Trader H sells 10 Feb/Apr spreads into it. Assign leg prices if the engine's rule anchors March at its reference price of 80.00. (c) Would any of the three traders be better or worse off if the anchor were 85.00 instead?

**E8.** Three spread orders rest: Jan/Feb bid −0.60, Feb/Mar bid −0.45, and Jan/Mar ask −1.00 (all 5 lots). (a) Draw the three edges with weights and evaluate the cycle. Are the books crossed? (b) A new Jan/Mar ask arrives at −1.08 × 5. What happens?

**E9.** A small, fully connected strip has M = 4 months (Jan, Feb, Mar, Apr): 4 outright books and all 6 calendar spreads, each with one resting order on each side. (a) Count the routes from $ to April for each generation by listing them. (b) How many remain if implication is limited to generation 1?

**E10.** Use this convention for a Jan/Feb/Mar **butterfly**: price B = Jan − 2 × Feb + Mar, and buying one butterfly means buying 1 January, selling 2 February and buying 1 March. Resting: Jan/Feb spread bid −0.60 × 8 and Feb/Mar spread ask −0.40 × 5. (a) Which implied butterfly quote do they create, at what price and quantity? (b) Why can a resting butterfly order not be drawn as an edge in the graph view? (c) Does a resting butterfly bid plus a January ask imply anything?

**E11.** Only three spread orders rest, all 10 lots: Mar/Apr bid −2.00, Apr/May bid −2.00, May/Jun bid −1.90. No outright orders rest. (a) What does a first-generation engine with implied IN and OUT only (the previous chapter) publish in the Mar/Jun book? (b) What does an engine that also builds spreads from spreads publish, at generation 1 and at generation 2? (c) If the generation-2 quote trades, which leg prices must be manufactured?

&nbsp;

<div style="page-break-after: always;"></div>

&nbsp;

### Solutions

**E1.** Chain the orders so that the unwanted legs cancel. The March bid is (Mar +1), weight +80.10. A March/April spread *ask* is a spread seller, (Mar −1, Apr +1), weight +0.40. An April/May spread ask is (Apr −1, May +1), weight +0.35. Sum: (May +1), weight 80.10 + 0.40 + 0.35 = **80.85**. The combination is willing to go long May paying up to 80.85: an implied **May bid at 80.85**. It uses three real orders, so it is **generation 2**, and its quantity is min(6, 9, 4) = **4** lots. (Check in words: someone selling May to this construction delivers May to the Apr/May spread seller, who buys May and sells April 0.35 lower; April goes to the Mar/Apr spread seller, who buys April and sells March 0.40 lower; March goes to the March bidder at 80.10. 80.10 + 0.40 + 0.35 = 80.85.)

**E2.** June ask: edge $ → Jun, weight −81.00. June/July spread bid: edge Jun → Jul, weight −0.30. July bid: edge Jul → $, weight +81.25. They form the cycle $ → Jun → Jul → $, with total weight −81.00 − 0.30 + 81.25 = **−0.05**. The cycle's weight is negative, so the books are **not** crossed. (In prices: the implied July ask from the first two orders is 81.00 + 0.30 = 81.30, which is above the July bid of 81.25: a five-cent-wide, uncrossed market.)

**E3.** The generation-1 Sep/Oct bid at −0.93 survives, because it uses only the September bid and the October ask. The implied November ask at 77.35 disappears, because R's order was one of its two ingredients. The generation-2 Sep/Nov bid at −1.45 disappears too, because it used R's order. The general rule: a cancel invalidates every *route* that used that order. A quote at the same price can survive if other routes still back it.

**E4.** From the table: 1 + 11 + 110 = **122** routes. With adjacent-month spreads only, the graph from $ is: $ to every month (the outright books), plus a line Jan – Feb – … – Dec. A simple path from $ to December leaves $ once, enters the line at some month, and walks along the line to December without revisiting a node. It can enter at any of the 12 months, so there are exactly **12** routes: one direct (generation 0) and one for each possible entry month from January to November. Restricting which spreads participate turned a factorial explosion into a straight line, which is exactly why venues restrict the instrument set.

**E5.**

*(a)* Add the vectors, or follow the graph path $ → Jan → Feb → Mar:

```
  Sell Jan at 70.00          v = (Jan −1)              c = −70.00
+ Buy Jan/Feb at −0.60       v = (Jan +1, Feb −1)      c =  −0.60
+ Buy Feb/Mar at −0.45       v = (Feb +1, Mar −1)      c =  −0.45
  ------------------------------------------------------------------
                             v = (Mar −1)              c = −71.05   → March ASK at 71.05
```

January and February cancel, leaving "sell one March, receive 71.05". It uses three real orders, so it is **generation 2**, with quantity min(10, 8, 6) = **6** lots, bottlenecked by C. In words: A sells January at 70.00; B will sell February 0.60 above the January it buys, so at 70.60; C will sell March 0.45 above the February it buys, so at 71.05.

*(b)* All four fills commit atomically:

| Participant | Does | Position change | Leg prices |
|---|---|---|---|
| D (incoming) | buys 6 March | Mar +6 | 71.05 |
| A | sells 6 January | Jan −6 | 70.00 |
| B | buys 6 Jan/Feb at −0.60 | Jan +6, Feb −6 | Jan 70.00, Feb 70.60 |
| C | buys 6 Feb/Mar at −0.45 | Feb +6, Mar −6 | Feb 70.60, Mar 71.05 |

Every leg price is pinned down by A's real January price, so nothing needs to be manufactured. B's legs differ by 70.00 − 70.60 = −0.60 ✓; C's by 70.60 − 71.05 = −0.45 ✓. Positions: January −6 + 6 = 0, February −6 + 6 = 0, March +6 − 6 = 0 ✓. Cash paid per barrel: D +426.30 (6 × 71.05), A −420.00, B 6 × (−0.60) = −3.60, C 6 × (−0.45) = −2.70. Sum: 426.30 − 420.00 − 3.60 − 2.70 = **0** ✓.

*(c)* Afterwards A has 4 lots, B has 2, C has none. The March route needed C, so the implied March ask is gone. The shorter route $ → Jan → Feb still offers **February at 70.60**, but its size falls from 8 lots to min(4, 2) = **2**. Updating only the book that traded would leave the February quote overstated.

**E6.**

*(a)* Two paths lead from $ to March:

- $ → Jan → Mar (A's January ask, then E's Jan/Mar bid): weight −70.00 − 1.00 = −71.00, so an ask at **71.00**, generation 1.
- $ → Jan → Feb → Mar (A, B, C as in E5): ask at **71.05**, generation 2.

*(b)* Price first: the 71.00 route is better. Its quantity is min(5, 5) = 5, which uses all 5 of A's January lots. The 71.05 route also starts with A's January ask, so after the first level is allocated it has nothing left. The correct ladder is **71.00 × 5**, and nothing more.

*(c)* A naive engine would compute each route's quantity separately, min(5, 5) = 5 and min(5, 5, 5) = 5, and publish 71.00 × 5 **and** 71.05 × 5: ten lots, when the strip contains only five January lots to deliver. This is the shared-leg error of the previous chapter, now hidden inside routes of different lengths.

**E7.**

*(a)* F's bid is (Feb +1, Mar −1), c = −0.50; G's bid is (Mar +1, Apr −1), c = −0.40. Sum: (Feb +1, Apr −1), c = −0.90: an implied **Feb/Apr spread bid at −0.90** × min(10, 10) = 10. Two real orders, so generation 1, of the spread-from-spreads kind.

*(b)* Only the differences are fixed: Feb − Mar = −0.50 and Mar − Apr = −0.40. With March anchored at 80.00: February = 80.00 − 0.50 = **79.50**, April = 80.00 + 0.40 = **80.40**.

| Participant | Position change | Leg prices | Check |
|---|---|---|---|
| H (sells Feb/Apr at −0.90) | Feb −10, Apr +10 | Feb 79.50, Apr 80.40 | 79.50 − 80.40 = −0.90 ✓ |
| F (buys Feb/Mar at −0.50) | Feb +10, Mar −10 | Feb 79.50, Mar 80.00 | 79.50 − 80.00 = −0.50 ✓ |
| G (buys Mar/Apr at −0.40) | Mar +10, Apr −10 | Mar 80.00, Apr 80.40 | 80.00 − 80.40 = −0.40 ✓ |

The March legs trade between F and G, at a price no order specified.

*(c)* No. With an anchor of 85.00 every leg moves up by 5.00 (Feb 84.50, Mar 85.00, Apr 85.40), but each trader's legs still differ by exactly that trader's spread price, and each trader is long one month and short another by the same quantity, so the 5.00 shift cancels in every trader's profit and loss. The anchor matters to the *systems*, not to the traders' economics: every leg price must be on-tick, inside the month's price limits, and produced by the same deterministic rule in matching, market data and clearing. An anchor far from the market (85.00 when March trades near 80.00) might fall outside the daily price limits and get the whole trade rejected, which is why venues anchor to a recent reference price.

**E8.**

*(a)* Jan/Feb bid: edge Jan → Feb, weight −0.60. Feb/Mar bid: Feb → Mar, weight −0.45. Jan/Mar ask: Mar → Jan, weight −(−1.00) = +1.00. These form the cycle Jan → Feb → Mar → Jan with weight −0.60 − 0.45 + 1.00 = **−0.05**. Negative, so the books are **not crossed**. In prices: the two bids imply a Jan/Mar bid of −0.60 + (−0.45) = −1.05, and the real Jan/Mar ask is −1.00. The bid is below the ask, a market 0.05 wide.

*(b)* The new ask at −1.08 adds the edge Mar → Jan with weight +1.08, and the cycle Jan → Feb → Mar → Jan through it weighs −0.60 − 0.45 + 1.08 = **+0.03**: non-negative, so these orders can trade. The seller is willing to sell at −1.08 or higher; the implied bid of −1.05 is higher (−1.05 > −1.08), so all 5 lots trade at **−1.05**, the resting side's price. The seller does 0.03 × 1,000 = $30 per lot better than its limit. No month has a real outright price here, so the engine must manufacture all three leg prices from its anchor rule (for example February at 70.60 gives January 70.00 and March 71.05; the seller's legs then differ by 70.00 − 71.05 = −1.05 ✓). After the trade both spread bids are used up, so nothing crossed remains: the engine closed the cycle the moment it appeared.

**E9.**

*(a)* A route starts at $, buys into one month through its outright ask, then moves between months through spreads, and ends at April, never revisiting a month. Writing only the months visited:

- **Generation 0** (1 order): Apr. → **1** route.
- **Generation 1** (2 orders): Jan → Apr, Feb → Apr, Mar → Apr. → **3** routes.
- **Generation 2** (3 orders): two intermediate months in order, chosen from Jan, Feb, Mar: Jan → Feb → Apr, Jan → Mar → Apr, Feb → Jan → Apr, Feb → Mar → Apr, Mar → Jan → Apr, Mar → Feb → Apr. → **6** routes.
- **Generation 3** (4 orders): all three intermediate months in some order: 3 × 2 × 1 = **6** routes.

Total: 1 + 3 + 6 + 6 = **16**. The chapter's formula with 3 other months gives the same counts: 3! / (4 − L)! for L = 1, 2, 3, 4 real orders is 1, 3, 6, 6.

Routes like Feb → Jan → Apr look odd (going "backwards" in time) but are perfectly valid: the Feb/Jan step uses a Jan/Feb spread *ask*, which is an edge from Feb to Jan.

*(b)* Generation ≤ 1 keeps 1 + 3 = **4** routes, a quarter of the total. With 4 months the full count is still small; the table in the chapter shows how the same counting reaches tens of millions at 12 months.

**E10.**

*(a)* Jan/Feb bid: (Jan +1, Feb −1), c = −0.60. Feb/Mar ask is a spread *seller*: (Feb −1, Mar +1), c = −(−0.40) = +0.40. Sum: (Jan +1, Feb −2, Mar +1), c = −0.20. That vector is exactly one butterfly *purchase*, so the two orders imply a **butterfly bid at −0.20**, quantity min(8, 5) = **5**. Check with leg prices: anchor February at 70.60; then January = 70.60 − 0.60 = 70.00 and March = 70.60 + 0.40 = 71.00 (from Feb − Mar = −0.40). B = 70.00 − 2 × 70.60 + 71.00 = −0.20 ✓. In words: the butterfly is "Jan/Feb spread minus Feb/Mar spread", so buying it means buying the first spread and selling the second, and its price is S(Jan/Feb) − S(Feb/Mar) = −0.60 − (−0.40) = −0.20.

*(b)* An edge records "long one month, short one month, one lot each". The butterfly is long January, long March, and short *two* February at once: three months, with a 2 in the middle. No single arrow from one node to another can express that. Implying *into* the butterfly from two ordinary spreads (part a) still works, because each ingredient is an ordinary edge. Using a resting butterfly as an *ingredient* is the hard direction: the engine must find other orders whose vectors cancel the right entries in the right multiples, which is the integer-programming search described in point 6.

*(c)* Add the vectors: (Jan +1, Feb −2, Mar +1) + (Jan −1) = (Feb −2, Mar +1). That is "sell two February, buy one March", a 2:1 ratio that matches no listed book, so **nothing** is implied. Compare: butterfly bid + Feb/Mar spread *bid* (Feb +1, Mar −1) gives (Jan +1, Feb −1), a valid Jan/Feb spread. Finding which combinations work requires trying them, and with multi-legged instruments the number of combinations to try is what explodes. That is why point 4 of *What This Means When You Build One* recommends a small set of explicitly listed templates instead of a general search.

**E11.**

*(a)* **Nothing.** The first-generation IN/OUT model in part (a) needs at least one outright order, and none is resting. That is a limit of the rules it implements, not a general rule that intermediate months cannot participate at generation 1.

*(b)* Spreads that share a month combine, because that month's legs cancel. At generation 1 (two real orders): Mar/Apr + Apr/May gives a **Mar/May bid at −4.00**, and Apr/May + May/Jun gives an **Apr/Jun bid at −3.90**, each 10 lots. Still nothing in Mar/Jun, which needs all three. At generation 2 (three real orders): (Mar +1, Apr −1) + (Apr +1, May −1) + (May +1, Jun −1) = (Mar +1, Jun −1), paying −2.00 − 2.00 − 1.90 = −5.90: a **Mar/Jun bid at −5.90**, quantity min(10, 10, 10) = 10. The same −5.90 comes from Mar/May (−4.00) plus May/Jun (−1.90), or Mar/Apr (−2.00) plus Apr/Jun (−3.90): the quote belongs to the set of three real orders, not to the order in which they are combined.

*(c)* All four. The seller of Mar/Jun trades March and June, and the April and May legs trade between the spread bidders, but no order states an outright price for any month. The engine anchors one month to a reference price and derives the rest from the spread prices. For example, with March anchored at 76.00: April = 78.00, May = 80.00 and June = 81.90. Each spread's legs then differ by its price, and every derived price must still be on-tick and inside its month's price limits.
