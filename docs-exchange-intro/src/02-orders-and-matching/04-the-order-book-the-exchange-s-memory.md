# The Order Book, The Exchange's Memory


The **order book** (also called the **limit order book** or **LOB**) is the central data structure of a matching engine [1] [2]. It records the buy and sell orders resting for one instrument at one venue, organised by price. Another venue trading the same instrument has its own book. A public feed may show only part of what the engine knows.

![The Order Book](assets/order-book-illustration-small2.png)

***Figure 1:** The most important data structure in an Exchange - the book.*

> **Key idea:** A continuous book records quantities still waiting to trade, including the remainder of a partly filled order. The best bid and ask describe current quotes; the last trade describes an execution that already happened. Neither is a single price at which the whole market trades.

Think of it as two sorted lists:

**The bid side**, all resting buy orders, sorted from the highest price (most attractive for sellers) down to the lowest. A buyer bidding $150.34 is at the top of the bid side if no one else is bidding more.

**The ask side** (also called the **offer side**), all resting sell orders, sorted from the lowest price (most attractive for buyers) up to the highest. A seller asking $150.35 is at the top of the ask side if no one is asking less.

**What a real order book looks like.** Here is a simplified snapshot of displayed AAPL depth on one venue. Each row aggregates the quantity at a price on each side; the two sides are independent.

| Bid Qty | Bid Price |                                  | Ask Price | Ask Qty |
|--------:|:---------:|----------------------------------|:---------:|:--------|
|   2,000 |  $150.34  | ← **best bid** \| **best ask** → |  $150.35  | 1,500   |
|   1,500 |  $150.33  |                                  |  $150.36  | 2,800   |
|   3,200 |  $150.32  |                                  |  $150.37  | 1,000   |
|     800 |  $150.31  |                                  |  $150.38  | 4,200   |

The **spread** here is $150.35 − $150.34 = $0.01. The **mid price** is ($150.34 + $150.35) / 2 = $150.345. Assume the quoted orders are still there and eligible when a market sell for 3,500 shares reaches the engine, with no hidden liquidity, protections or routing changing the result. It fills 2,000 shares at $150.34 (exhausting that level), then 1,500 at $150.33 (also exhausting that level). The new best bid is $150.32 with 3,200 shares remaining at that level.

## A Note on Implementation

It is probably safe to say that no other data structure in an exchange is as heavily optimised as the order book. A modern exchange may maintain tens of thousands of order books simultaneously (one per tradeable symbol) and process millions of operations per second across them. Shaving a microsecond ($10^{-6}$s) from each operation or reducing the per-order memory footprint by a few bytes can translate directly into measurable throughput and latency gains at scale. Understanding *why* involves looking at how software architecture is shaped by hardware constraints.

### Principles of order book design

**Constant-time best price access.** Caching a pointer or an index to the best price level on each side makes *reading* the best price constant time. Maintaining that cache is a separate cost: when the best level empties, the engine must find the next occupied level or record that the side is empty.

**O(1) insertion at an existing price level.** Once the correct price level is located, a FIFO queue can append a new order in constant time. A doubly-linked list with a tail pointer is one classic choice: it gives O(1) append and O(1) removal given a pointer to the node. This does not include looking up the order ID or removing an empty price level.

**Efficient price-level lookup.** Finding the correct price level for a new limit order requires a structure keyed on price. Options include sorted arrays, red-black trees, skip lists, and direct-indexed arrays (when the price range is bounded and the tick size is fixed). Direct indexing by price offset gives $O(1)$ access to a *known* price, at the cost of space for empty ticks. A plain array can still have to scan a long gap to find the next occupied price; a bitmap or a separate index can help.

**Minimise allocations on the hot path.** General-purpose allocation can introduce latency spikes. Pre-allocated pools of order objects and price-level nodes avoid that work while the pools have capacity. A production design still needs an explicit policy for pool exhaustion.

### Aligning software architecture with hardware

A matching loop that follows pointers from one order to the next can spend more time waiting for memory than doing arithmetic. As an order-of-magnitude guide, an L1 hit can take about a nanosecond, while fetching from main memory can take tens of nanoseconds or more. The exact costs depend on the hardware and workload. This gap drives several architectural choices:

**Cache-line-friendly data layout.** Order book structures are laid out so that the data accessed together during a match (the top-of-book price level, the first few orders in the queue, the quantity and price fields) resides in adjacent cache lines. This often means using arrays of structs (AoS) or structs of arrays (SoA) tuned so that the hot fields pack into 64-byte cache-line boundaries.

**Hot-path fits in L3 (or even L2).** Engineers measure the working set of the critical matching path, the code and data touched for every single incoming order, and ensure it fits within the processor's L2 or L3 cache. If the hot path spills to main memory on every invocation, latency degrades dramatically. This constrains both the code size (keeping the matching loop tight and branchless where possible) and the data footprint per book.

**NUMA awareness.** On multi-socket servers, accessing memory attached to another socket can be slower than accessing local memory. Pinning a matching thread to a core and allocating the book on its local NUMA node can avoid those remote accesses.

**Branch prediction and prefetching.** Critical paths are written to minimise unpredictable branches. Where future memory accesses are known (e.g. walking a price-level queue), software prefetch instructions are inserted manually so data arrives in cache before it is needed.

### How real exchanges achieve speed

**Single-writer book partitions.** One common design is to assign each book to a partition with one thread applying its events in sequence. A thread can own many books, and related instruments may need to share a partition if they can match together. This avoids concurrent writes and locks on that book's mutable state; networking, sequencing and communication between partitions can still add contention and delay.

**Kernel bypass networking (DPDK / FPGA NICs).** User-space networking frameworks such as DPDK can bypass the normal kernel packet path; FPGA-based network cards can also offload work such as protocol parsing. Neither implies a fixed latency saving. Hardware timestamps can have nanosecond resolution without being accurate to a nanosecond.

**Busy-polling instead of interrupts.** A network or matching thread can poll its input queue instead of sleeping when no message is pending. This uses a CPU core even while idle, but avoids the wake-up delay. It does not remove delays caused by a backlog of messages.

**FPGA and ASIC acceleration.** Some exchanges (and many trading firms) implement parts of the matching logic or the entire order book in FPGAs, achieving sub-microsecond matching latency. The trade-off is development complexity and reduced flexibility for protocol changes.

**Huge pages and locked memory.** Using 2MB or 1GB huge pages reduces TLB (Translation Lookaside Buffer) misses, which are another source of unpredictable latency. Critical memory regions are also locked (mlock) to prevent the OS from swapping them to disk.

**Co-location and deterministic networking.** Some exchanges let participants place servers in the same data centre and use measures such as equalised cable lengths to reduce differences in one part of the network path. Equal cable lengths do not guarantee identical end-to-end latency.

The cumulative effect of these techniques is that a modern exchange can process an order, match it against resting liquidity, update the book, generate execution reports, and publish market data within a few tens of microseconds of the network packet arriving, and the fastest venues advertise internal latencies in single-digit microseconds.

## The Data Structure in Detail: Three Operations, Step by Step

The principles above describe *what* properties the structure should have. Here we walk through three core operations in a continuous **price-time** book with displayed limit orders only. The sweep assumes the incoming order has already passed its checks; it does not implement all-or-none conditions, self-match prevention or price bands. Auctions, hidden liquidity and other allocation rules are outside the example. The goal is to make the costs of individual steps, such as unlinking a node or reading the best price, tangible enough to implement.

**The concrete layout.** We assume the classic arrangement the previous sections described:

- Each **side** (bid, ask) owns a price-indexed map from price to a **price-level** object. For a bounded, fixed-tick instrument this map is a direct-indexed array (price offset → slot); for an unbounded one it is a balanced tree or skip list. Either way, we treat "find the level for price P" as its own step, and note its cost.
- Each **price level** holds a **doubly-linked list** of resting orders in strict time priority: head = oldest (front of queue), tail = newest (back of queue). It also caches its own `total_quantity` so depth queries need not walk the list.
- Each **side** caches a pointer to its **best** price level (`best_bid_level` / `best_ask_level`), so top-of-book access never searches.
- An **order-ID → order-node** hash map lets a cancel or amend find the exact node in expected O(1) time without knowing its price. Each order node stores back-pointers to its price level and its neighbours in the linked list. The engine assigns unique IDs within the scope of the index.

```
Side (ASK)
 ├── best_ask_level ───────────────┐
 ├── price_map: {                   ▼
 │     15035 ──► PriceLevel(150.35, total=1500)
 │                 head► [O:501 q=1000 t=09:31:02] ◄──► [O:502 q=500 t=09:31:40] ◄tail
 │     15036 ──► PriceLevel(150.36, total=2800)
 │                 head► [O:503 q=2800 t=09:30:59] ◄tail
 │   }
 └── ...

order_index: { 501 ► node@150.35, 502 ► node@150.35, 503 ► node@150.36, ... }
```

The pseudocode records events for publication after the book update; `emit_trade` and the depth updates capture values, not references to objects that may be returned to the pool. A depth update with zero quantity removes the price level from the displayed book. Removing an empty level also updates the engine's price map and, if necessary, the best pointer before returning the detached level to the pool.

### Operation 1: Insert a resting limit order

A limit buy for 400 shares at $150.33 arrives and does **not** cross the ask (we handle the crossing case as Operation 3). It must be filed at the back of the queue for its price level, creating that level if it does not yet exist.

```
function insert_resting(order):                 # order: {id, side, price, qty, ts}
    level = side(order.side).price_map.find(order.price)
    if level is null:
        level = pool.acquire_level(order.price)  # from pre-allocated pool, no malloc
        side(order.side).price_map.insert(order.price, level)
        update_best_pointer_on_insert(order.side, level)   # see note below
    node = pool.acquire_node(order)              # from pre-allocated pool
    list_append_tail(level, node)                # O(1): level.tail.next = node; ...
    level.total_quantity += order.qty            # keep cached depth correct
    order_index[order.id] = node                 # expected O(1) hash-map insert
    record_depth_change(order.side, level.price, level.total_quantity)
```

Cost analysis, tying back to the design principles:

- `price_map.find` / `insert` costs O(1) for a direct-indexed array or O(log n) for a balanced tree with n occupied levels. Appending and adjusting the cached total are O(1); the ID index is a separate hash-map cost and resizing it can be expensive.
- `list_append_tail` is O(1) because the level caches its tail pointer, this is why time priority (append at back) is cheap, while an order that sets a new best price is handled purely by the best-pointer update.
- `update_best_pointer_on_insert` points to the new level if that side was empty, or if the price is higher for a bid or lower for an ask. It does not have to search.
- Both `acquire_level` and `acquire_node` come from startup-allocated pools, honouring "no allocation on the hot path."

### Operation 2: Cancel a resting order

To cancel, look up the ID and unlink the node. If that was the last order at its price, remove the level as well:

```
function cancel(order_id):
    node = order_index.get(order_id)
    if node is null: return REJECT_UNKNOWN_ORDER     # already filled/cancelled
    level = node.level
    list_unlink(node)                 # O(1): node.prev.next = node.next; node.next.prev = node.prev
    level.total_quantity -= node.qty
    order_index.remove(order_id)
    record_depth_change(node.side, level.price, level.total_quantity)
    if list_is_empty(level):
        side(node.side).price_map.remove(level.price)
        if side(node.side).best_pointer == level:
            recompute_best_pointer(node.side)   # only when the *best* level empties
        pool.release_level(level)
    pool.release_node(node)
```

The critical detail is `list_unlink`: the node holds pointers to both neighbours, so unlinking takes constant time, including any update to the head or tail. An ordinary singly-linked list would need to search for the predecessor unless it stored an equivalent handle. If the level empties, removal also costs a price-map deletion, and deleting the best level costs a search for its replacement. The cost of a full cancel is not always O(1).

### Operation 3: An aggressive order sweeps the book

Now the case that generates trades. A market buy for 3,500 shares (or a **marketable** limit buy, one whose limit price is high enough to trade immediately) arrives against the ask side. It must consume resting liquidity from best price outward, in time priority within each level, until filled or until it runs out of book (or, for a limit, out of acceptable price).

```
function match_aggressive_buy(incoming):        # incoming: {qty, limit_price or ∞ for market}
    while incoming.qty > 0:
        level = ask_side.best_ask_level
        if level is null: break                       # book exhausted on this side
        if incoming.limit_price < level.price: break  # limit no longer marketable
        node = level.head                             # oldest order first: time priority
        while node is not null and incoming.qty > 0:
            traded = min(incoming.qty, node.qty)
            incoming.qty     -= traded
            node.qty         -= traded
            level.total_quantity -= traded
            emit_trade(buyer=incoming, seller=node, price=level.price, qty=traded)
            record_depth_change(ASK, level.price, level.total_quantity)
            if node.qty == 0:                         # resting order fully filled
                next_node = node.next
                list_unlink(node)
                order_index.remove(node.id)
                pool.release_node(node)
                node = next_node
            else:
                break                                 # resting order partly filled: incoming is done
        if list_is_empty(level):
            ask_side.price_map.remove(level.price)
            recompute_best_pointer(ASK)               # advance to next-best level
            pool.release_level(level)
    if incoming.qty > 0:
        if incoming.is_limit and incoming.can_rest:
            insert_resting(incoming)                  # unfilled remainder rests (Operation 1)
        else:
            record_cancelled_remainder(incoming)
```

Trace it against the individual orders in the layout above:

1. At **$150.35**, the buy fills 1,000 shares against order 501 and then 500 against order 502. That is two fills at the same price. The buy still needs 2,000 shares; the level empties and the best pointer advances.
2. At **$150.36**, the buy fills 2,000 shares against order 503. The buy is complete. Order 503 keeps its remaining 800 shares at the front of the $150.36 queue, which is now the best ask.

Two properties of this loop are worth making explicit because both were asserted earlier in the chapter without proof:

- **One incoming order can fill at several prices.** The first two fills print at $150.35; the next prints at $150.36. A continuous sweep can also fill entirely at one price if there is enough eligible liquidity there. A call auction instead sets one clearing price for its matches.
- **The inner loop preserves time priority**: it starts at `level.head` and moves on only after fully filling the order in front. In this model a partial fill of a resting order means the incoming order is done, so the resting remainder keeps its place. If the book or the price limit stops the sweep instead, a limit remainder rests only if its time-in-force permits; the market remainder is cancelled in this model.

> **Key idea:** Separate the cost of finding a price level, finding or unlinking an order, and maintaining the best-price pointer. A sweep does work for every resting order it fills and every level it removes, even if reading the best pointer itself is constant time. These three operations form the core of this simple continuous book, not the entire contract of a production matching engine.

### A note on determinism

Nothing in the three functions above reads a clock, consults a random source, or depends on iteration order of a hash map during matching (the `order_index` is used only for direct point lookups, never iterated during a match). This is deliberate, and it is what makes the engine replayable in the sense the *Determinism, Replay, and Persistence* chapter requires: given the same book state and the same ordered input, these functions produce identical trades in identical order. Introducing, say, a `map` whose iteration order varies between runs, or reading wall-clock time to break a tie, would silently destroy that guarantee.

## The Spread

The **spread**, first met in *The Language of the Market*, is the gap between the best bid (highest price a buyer will pay) and the best ask (lowest price a seller will accept). If the best bid is $150.30 and the best ask is $150.35, the spread is $0.05.

The spread measures one cost of trading immediately. If you buy at the displayed ask and sell at the displayed bid, and both quotes remain available for your size, the round trip costs one spread per share before fees. A larger order can sweep worse prices, while hidden or off-book liquidity can sometimes offer a better price.

A **tight spread** means a low quoted cost for a small immediate trade, not necessarily a deep or resilient book. A **wide spread** means a higher quoted cost and can reflect uncertainty or the risk of holding inventory. A market maker can capture the spread by buying at the bid and later selling at the ask, but the second trade is not guaranteed and prices may move against the position in between.

The **mid price** is the arithmetic average of the best bid and best ask: (150.30 + 150.35) / 2 = $150.325. It is a reference, not a promise that anyone will trade there. If either side has no quote, this midpoint is undefined.

## Depth

**Depth** refers to how much quantity is resting at each price level. A bid side with 50,000 shares within $0.05 of the best bid offers more near-touch depth to a seller than a bid side with only 100 shares in the same range. A large sell in the shallower book may have to reach much lower prices, or may run out of bids entirely.

The names vary by feed. **Level 1** generally includes the best displayed bid and ask and their sizes, and may include trades. **Market-by-price** data (often called **Level 2**) aggregates displayed quantity at each published price level. **Market-by-order** data shows individual displayed orders rather than just price-level totals, usually with order IDs rather than customer identities. Do not assume that a product labelled "Level 3" is a market-by-order feed, or that even a full-depth feed includes hidden orders or reserve quantity.

## Measuring Depth

Depth is not a single number, it is a shape. Practitioners and algorithms use several derived measures to quantify it for different purposes.

**Quantity at a price level.** If three displayed sell orders at $150.35 show 200, 500, and 300 shares respectively, the displayed quantity is 1,000 shares. This is the quantity a market-by-price feed reports for that level. It equals the example's `level.total_quantity` because the example has no hidden liquidity.

**Cumulative depth within N ticks.** If AAPL has a best ask of $150.35 on a one-cent grid, sum displayed ask quantities from $150.35 through $150.45, inclusive. That is the displayed quantity priced at most ten ticks above the best ask in this snapshot. It says nothing about the post-trade best ask if you exhaust those levels, or how quickly new orders will replace what you take.

**Bid-ask imbalance (depth ratio).** Compare the total resting quantity on the bid side to the total on the ask side, within some symmetric window around the mid price:

```
Imbalance = bid_depth / (bid_depth + ask_depth)
```

A value of 0.5 means equal measured quantity; a value near 1.0 means the bid side is heavier, not necessarily that there are more buyers. The ratio is undefined if both depths are zero. If the window is defined around the midpoint and either quote is missing, there is no midpoint to centre it on. Imbalance can be a short-term signal, but its usefulness depends on the market, the window, and the time horizon; it is not a reliable prediction for every snapshot.

**Estimating the cost of sweeping the book.** Given a target order size S and enough displayed liquidity, you can compute the *average price* a sweep would pay if the book did not change before it arrived. If you want to buy 5,000 shares and the book is:

| Ask price | Qty |
|---|---|
| $150.35 | 2,000 |
| $150.40 | 1,500 |
| $150.45 | 2,000 |

Your 5,000-share buy sweeps all three levels: 2,000 at $150.35, 1,500 at $150.40, 1,500 at $150.45. The volume-weighted average price is:

```
VWAP = (2000 × 150.35 + 1500 × 150.40 + 1500 × 150.45) / 5000 = $150.395
```

The estimated **slippage relative to the initial best ask** is $150.395 − $150.35 = $0.045 per share. The sweep also changes the book: $150.45 becomes the new best ask, with 500 shares left. These are different measurements. The first compares execution prices with a benchmark; the second describes the immediate change to the quote. Neither tells you how long the quote change will last. A live book can change before your order arrives, so this read-only version of Operation 3 is an estimate, not a fill guarantee.

**Available depth at cost.** The inverse question is how much you can buy within a price budget. A cap on the *average* fill price is not the same as a buy limit: cheap early fills can offset expensive later ones in the average, but a buy limit applies to every fill. In the example, a $150.40 limit can buy at most 3,500 shares, even though the 5,000-share sweep averages less than $150.40.

**Volume-at-touch vs total displayed depth.** *Volume at touch* is the displayed quantity at the best bid or best ask. *Total displayed depth* includes all displayed price levels; a feed limited to the first few levels shows only part of that depth. Even a full-depth feed does not show iceberg reserves or liquidity resting at another venue, such as a dark pool.

## Price Levels

A **price level** is a single specific price at which one or more orders are resting. All orders at $150.30 form one price level on the bid side. When all orders at a given price level have been filled or cancelled, that price level disappears from the book. (In the implementation above, this is the `pool.release_level` step, and it is also the moment the best pointer may need to advance.)

## The Order Book Is Not the Market Price

This is a subtle but important point: quotes and trades answer different questions. A quote describes interest that is still waiting to trade. A trade records something that already happened. A trading screen can show the last sale and the current quotes side by side; a change to one does not automatically change the other.

This means there are actually several distinct "prices" in play at any moment, each used for a different purpose:

**Last trade price.** The price of the most recent trade eligible to update the last-sale field on the feed you are looking at. A venue's last sale can differ from the consolidated last sale. If the quotes move but there is no new eligible trade, the last-sale price stays where it was.

**Mid price.** The average of the best bid and best ask: (best_bid + best_ask) / 2. Used as a proxy for fair value between trades, particularly when no trade has occurred for a while. Derived from the book, not from any actual transaction.

**Previous session's closing price.** The **official closing price** is determined under the venue's closing-price rules. A closing auction often sets it for listed equities; the venue may specify a fallback if there is no auction execution. After-hours trades can occur without changing the official close. The close is a common benchmark for daily returns and end-of-day valuation, not necessarily the reference for every risk check or the settlement price used for clearing.

!!! info "Closing auction and static price collar"

    Two terms in that paragraph have not been explained yet, so here is a short preview.

    The **closing auction** is a special matching procedure at the end of the regular session. The exchange brings eligible buy and sell interest together at one clearing price. A common rule is to maximise executable quantity subject to the auction's price bounds, then use tie-breaks if several prices qualify. If one side has more eligible quantity than the other, some orders will not fill. The *Opening and Closing Auction* chapter later in this Part covers it in full.

    A **static price collar** defines bounds around a reference that stays fixed until the rules call for a reset. The previous close is one possible reference. Depending on the venue and the control, the bounds may apply to order entry or to execution. An order-entry check can catch an obvious typing error, such as a misplaced decimal point. The *Risk Controls* chapter in Part III covers price collars in full.

When the auction sets the close, it can reflect more competing interest than the final continuous trade, which might have been small. A portfolio worth $10 million at 3:59pm might be marked at a different value at 4:00pm if the auction sets a different price. That difference does not mean the earlier trade was wrong: the two prices came from different sets of orders.

For exchange developers, keep the official close distinct from the last trade, the collar reference and the clearing settlement price, even if they happen to be equal. Persist and publish the official close with its session identifier so downstream systems know which session it belongs to and can use it where their own rules call for it.

## What the World Sees vs What the Engine Knows

A **market-by-price** feed publishes aggregate displayed quantity at each covered level; some feeds also give the order count, but not the individual order details. A **market-by-order** feed provides more detail, but still does not expose the engine's private state. For example, an iceberg with 100 displayed shares and 900 in reserve contributes 100, not 1,000, to displayed depth. In the simple book above, the internal and displayed totals are the same. An engine supporting reserve orders must maintain the distinction on insert, cancel, fill and refresh.
