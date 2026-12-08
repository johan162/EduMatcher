# Drop Copy, The Shadow Record

A **drop copy** is a private, near-real-time stream of trading reports that an exchange sends to an authorised recipient, such as a firm's central risk system or its clearing broker, separately from the responses on the order-entry connection. Think of it as a carbon copy routed to another desk: the trading desk gets its own fill report, and the risk desk can see the fill without waiting for the trader's software to forward it. The two reports need not arrive at the same instant.

## Why Drop Copy Exists

A firm might have dozens of trading desks sending orders through different sessions. Its central risk system can use drop copy to monitor activity across the sessions covered by its subscription without relying on each desk's software. The scope matters: a feed covering only some of the firm's sessions cannot show its full activity on that venue, and a single venue cannot show positions accumulated elsewhere.

Clearing brokers can use drop copy to book and reconcile client executions during the day. Receiving a fill report does not itself clear or settle the trade. Within the trading firm, a fills feed can update a position from a known starting point; to estimate how much exposure could still come from working orders, the risk system also needs order status information.

Not every drop copy carries the same events. Cboe U.S. Equities, for example, offers a Standard FIX Drop for execution reports on fills and risk-threshold information, and an Order by Order FIX Drop that also carries events such as acknowledgements, replacements, and cancellations. Some events can still be excluded or require configuration [Cboe, *U.S. Equities FIX Specification*].

In the US, the SEC's Market Access Rule requires covered broker-dealers to have controls and procedures reasonably designed to ensure that appropriate surveillance personnel receive immediate post-trade execution reports resulting from market access. Drop copy can help deliver those reports. The rule does not prescribe a particular feed or require that the reports go directly to the regulator, and drop copy does not replace pre-trade checks [Exchange Act Rule 15c3-5(c)(2)(iv)].

## What a Drop Copy Message Contains

The exact fields depend on the venue, protocol, and subscription. A fill report and its message header may include:

| Field | Purpose |
|---|---|
| **Sequence number** | Position of the message in its session or stream |
| **Timestamp** | When the event occurred or when the report was sent; check which time the field represents |
| **Exchange and client order IDs** | References used to link the report to the order |
| **Execution ID** | Reference used to identify the execution and recognise duplicate reports within the venue's defined scope |
| **Instrument and side** | What traded and whether this order bought or sold |
| **Last quantity and price** | How much traded in this fill, and at what price |
| **Cumulative quantity and leaves quantity** | How much has filled on the order so far, and how much remains available to execute |
| **Order status** | Whether the order is now partially filled or fully filled, for example |
| **Liquidity indicator** | If provided, whether the order added or removed liquidity, or another venue-defined classification |

The difference between *last* and *cumulative* quantity matters. If an order first fills 300 shares and then fills another 200, the second report might show a last quantity of 200 and a cumulative quantity of 500. Add **200**, not 500, to the position already updated by the first fill. If the venue later reports a trade break or correction, reconcile it against the original execution rather than booking it as an unrelated fill.

## Drop Copy vs Market Data

Market data tells subscribers **what happened in the market**; drop copy tells an authorised recipient **what happened to the orders or executions it is entitled to see**. A market-data print might show 200 shares trading at $25.00. The drop copy might tell the risk system that one of its desks bought those 200 shares and still has 500 working on that order. The public print does not provide that private order context.

## Sequence Numbers and Gap Recovery

Track sequence numbers within the scope defined by the protocol, not as one exchange-wide counter. In FIX, for example, they are session message numbers, so administrative messages can consume sequence numbers too. A resend can include a **gap fill** that advances the session past administrative messages not replayed; that is not a missing trade report.

**Worked example.** Suppose a session supports replay and the risk system has applied messages through sequence 104. The connection drops, so the system marks its view as stale. After reconnecting, the first message it sees is 107. It expected 105, so it holds 107 and requests the missing range, 105 through 106, using the venue's recovery procedure.

Suppose the position after 104 was 5,000 shares. Message 105 reports a buy of 2,000 shares, and 106 is an order cancellation, which changes the working quantity but not the position. After applying both reports in order, the system has 7,000 shares. It can now apply 107, a sell of 500 shares, leaving 6,500. If recovery also delivers 107, the sale must be booked only once. Until the system has accounted for the missing messages and caught up, the old 5,000-share figure is not a reliable current position.

Replay limits and reset rules vary by venue. If missing reports cannot be replayed, alert the risk desk and reconcile against another trusted source before treating the view as current again. A redundant feed can help, but its sequence numbers may be different. On Cboe Europe Equities' redundant Order by Order FIX Drop ports, the two feeds can even deliver reports in a different order. Use the venue's documented identifiers to recognise the same execution across feeds, not the session sequence number [Cboe Europe Equities, *ODROP Redundancy Guidance Note*].

> **Key idea:** Drop copy gives the risk desk a view of trading activity that does not depend on the order-entry application forwarding its own reports. Know which sessions and events the feed covers, detect gaps, and never count a replayed fill twice.

