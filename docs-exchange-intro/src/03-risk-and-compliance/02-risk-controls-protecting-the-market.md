# Risk Controls, Protecting the Market


An exchange has a duty not just to its participants but to market stability as a whole. The risk controls described in this chapter exist because markets can go very wrong, very fast.

## Circuit Breakers

A **circuit breaker** is a rule that interrupts trading when a specified market or security condition is met. The name comes from electrical circuit breakers, but the analogy has limits: a trading halt cannot reverse a price move or guarantee that a market will reopen calmly. Exchanges and regulators use different mechanisms, including market-wide halts, single-security pauses, and volatility auctions.

**Why they exist:** A rapid price move can reflect new information, a temporary liquidity imbalance, or an erroneous order; a halt can give participants time to assess the situation and can support a more orderly reopening. It cannot determine which explanation is correct or prevent every cascade. The **2010 Flash Crash** saw the Dow Jones Industrial Average fall nearly 1,000 points in minutes before recovering [7]. The event informed later reforms, including the US single-stock LULD plan, but the present LULD rules were not in place to stop the 2010 episode.

The origin of circuit breakers is the **Black Monday crash of 19 October 1987**, when the Dow Jones Industrial Average fell 22.6% in a single day. The Presidential Task Force on Market Mechanisms (the Brady Commission) recommended coordinated market-wide pause mechanisms in its January 1988 report, directly leading to the first exchange circuit breakers being implemented. The full history is in the *Black Monday and the Origin of Circuit Breakers* section of Part I.

**The basic mechanism:** The exact trigger and response depend on the rule. A venue may monitor a reference price and interrupt trading when an auction's indicative price or the market's quotes move outside a permitted range. Some rules prohibit trades outside price bands and trigger a pause only if the market remains at a limit state; others halt all covered securities when an index crosses a threshold. During many pauses, orders can still be submitted or cancelled, and the affected instrument later reopens through an auction. These are common patterns, not universal behaviour: order handling, expiry and the reopening process are venue-specific.

The circuit breaker introduces its own small state machine within the trading session, shown in the figure in this section.

![The circuit-breaker state machine. A price move beyond the threshold halts continuous trading; when the halt expires a resumption auction finds the reopening price, extending itself while the indicative price is still outside the band, and trading then returns to CONTINUOUS. A Level 3 halt, or the end of the day during a halt, ends the session.](assets/risk-halt-states-small.png)

Note that this is a sub-machine nested within the full trading session state machine (which is described in Part II). A halt can occur multiple times during a single session; each time the circuit breaker trips in CONTINUOUS, the session cycles through HALTED → RESUMPTION_AUCTION → CONTINUOUS before continuing.

## How Should Halt Duration Be Chosen?

There is no general rule that halt duration should rise in proportion to the size of the price move. Different controls have different goals. US market-wide circuit breakers use escalating index thresholds and, at the most severe level, close trading for the day; a US LULD trading pause is normally a fixed five minutes, regardless of how far the quote moved. European venues set instrument- and market-specific interruption and auction rules. The choice balances time for participants to respond, continued access to trading, and the risk that a scheduled reopening creates another rush of orders.

**A fixed pause** is predictable and can be followed by a scheduled reopening. **An auction with extensions** gives orders more time to arrive when the proposed reopening price remains outside a venue's range, but the exact reopening time may be uncertain. Other rules use longer pauses for more severe market-wide events or end the session altogether. Margin calls and clearing risk are managed under separate clearing-house rules; a trading pause does not itself calculate or collect margin.

## Tiered Thresholds and Durations: How Major Markets Actually Work

**US market-wide circuit breakers (S&P 500 index)**

US market-wide circuit breakers use three S&P 500 decline thresholds, all measured from the previous day's close. Levels 1 and 2 have the same 15-minute duration; Level 3 ends the regular trading session in covered securities.

| Level | S&P 500 intraday decline | Halt duration | Notes |
|---|---|---|---|
| **Level 1** | 7% | 15 minutes | Not triggered after 3:25 p.m. ET |
| **Level 2** | 13% | 15 minutes | Not triggered after 3:25 p.m. ET |
| **Level 3** | 20% | Remainder of trading day | May trigger at any time during the regular session |

Level 3 stops trading in NMS stocks for the rest of the day. It does not halt every US market or every asset class. The rule is a backstop for an exceptionally large market-wide decline; it does not presume the move is necessarily an error or predict what happens to prices at the next open.

These market-wide halts are rare; Level 1 was triggered four times in March 2020 during the COVID-19 crash. Level 3 has not been triggered under the current rules.

**US single-stock circuit breakers (LULD, Limit Up-Limit Down)**

For individual stocks, the US LULD system takes a complementary approach: rather than varying the halt duration by severity, it varies the *trigger band* by instrument type, acknowledging that normal volatility differs across stocks.

| Tier | Instruments | Band, 9:30am–3:35pm | Band in the last 25 minutes (3:35–4:00pm) |
|---|---|---|---|
| **Tier 1, above $3** | S&P 500, Russell 1000, selected ETPs | ±5% | ±10% (doubled) |
| **Tier 2, above $3** | Other covered NMS stocks | ±10% | ±10% (not doubled) |
| **Tier 1 and Tier 2, $0.75–$3** | Covered securities in either tier | ±20% | ±40% (doubled) |
| **Tier 1 and Tier 2, below $0.75** | Covered securities in either tier | Lesser of ±$0.15 or ±75% | Doubled, subject to the plan's price-band formula |

(ETPs, exchange-traded products, are the wider family that includes ETFs. The near-close doubling applies to Tier 1 securities and to Tier 2 securities priced at or below $3. Bands use a rolling five-minute reference price and are updated at least 30 seconds apart when the new reference differs by at least 1%. A Tier 1 or Tier 2 security whose market reaches a **limit state** and remains there for 15 seconds enters a five-minute trading pause; the primary listing exchange may extend it by a further five minutes. A separate **straddle state** can also lead to a discretionary pause when the quotes are outside the bands and trading is behaving abnormally. The price bands are not an order-by-order fat-finger filter, and the plan's conditions for low-priced securities should be read from its current specification. The parameters have changed over time, so they belong in rule data, not hardcoded assumptions.)

## The 2020 COVID-19 Circuit Breaker Events

The most recent real-world test of the US market-wide circuit breaker system was the four Level 1 halts triggered in March 2020. These are the only four Level 1 events under the modern market-wide circuit-breaker rules, through 2026. They show the mechanism's specified pauses in operation; they do not establish that halts prevented losses or reliably calm a market.

| Date | Trigger time (ET) | Prior S&P 500 close | 7% trigger level (93% of prior close) | Context |
|---|---|---|---|---|
| March 9, 2020 | 9:34 AM | 2,972.37 | 2,764.30 | Saudi–Russia oil price war combined with accelerating COVID-19 spread |
| March 12, 2020 | 9:35 AM | 2,741.38 | 2,549.48 | WHO had declared COVID-19 a pandemic the day before; US announced European travel restrictions |
| March 16, 2020 | 9:30 AM | 2,711.02 | 2,521.25 | Triggered at the opening despite an emergency Fed rate cut the previous evening |
| March 18, 2020 | 12:56 PM | 2,529.19 | 2,352.15 | Intraday halt as liquidity withdrew mid-session |

Each halt lasted the mandatory 15 minutes. Trading resumed through reopening procedures coordinated across the US markets. Participants had a window to reassess or cancel orders, but the pauses did not prevent prices from falling further after trading resumed.

Several operational characteristics of these events are worth noting for exchange system developers:

**Level 2 was not triggered**, even though the Dow Jones Industrial Average fell about 13% on March 16. The market-wide circuit breakers use the **S&P 500**, not the Dow. The S&P 500's intraday low was 2,380.94, about 12.2% below the previous close of 2,711.02, short of the 13% threshold [FRED; S&P 500 intraday data]. Every level is measured from the *previous day's close*: the reference does not reset after a Level 1 halt. (A Level 1 or Level 2 halt can occur only once per day; after a Level 1 halt, only a 13% decline can halt trading again that day.) For a developer this is a reminder to implement exactly what the rule says: which index, which reference price, and which percentage.

**Market-wide circuit breakers do not apply before 9:30am.** The March 16 halt triggered at the opening, after CME equity-index futures had also reached their own limit overnight. Futures and cash-equity circuit breakers are distinct systems: the equity rule applies during the regular session, while pre-market stock trading and futures trading have separate venue rules and protections.

**Single-stock LULD pauses ran in parallel.** Independently of the four market-wide halts, individual stock LULD pauses were triggered thousands of times throughout March 2020 as individual securities moved outside their instrument-level bands. Market-wide and single-stock circuit breakers are entirely separate systems with different triggers and separate enforcement.


**European venues: volatility interruptions**

There is no single Europe-wide percentage threshold or pause duration for every stock exchange. **MiFID II Article 48** requires trading venues to have mechanisms to temporarily halt or constrain trading when significant price movements or disorderly trading conditions occur; each venue's rulebook defines the instrument coverage, thresholds and resumption process. On European venues such as Xetra and Eurex, a volatility interruption can pause continuous trading and move an individual instrument to an auction. Call durations, extensions and reopening rules are venue-specific, and should not be inferred from the US market-wide or LULD tables [MiFID II, Article 48; Deutsche Börse, *Protective Mechanisms in Auctions*; Eurex T7 Functional and Interface Overview].

**A cautionary counter-example: China's four-day circuit breaker, January 2016**

It is worth pausing on one prominent case where a circuit breaker design was widely criticised, because it shows how a pause can interact with participant expectations.

On 1 January 2016, China's CSRC introduced a market-wide circuit-breaker system for the CSI 300 index, modelled in broad outline on the US approach described above but with its own thresholds: a 5% decline triggered a 15-minute market-wide halt, and a 7% decline closed the market for the remainder of the day. The system was live for only four trading days. On 4 January 2016, the market fell 5%, triggering the 15-minute halt; trading resumed only to fall through the 7% threshold within minutes, closing the market for the day. On 7 January, the same sequence repeated even faster, the market closed for the day within roughly thirty minutes of the open. The CSRC suspended the entire mechanism after this second event, just four days after introducing it.

The **narrow gap between thresholds** (5% and 7%) was widely criticised. Once the first halt ended, participants could fear that a further small decline would close the market for the day, potentially encouraging them to sell into the reopening. Analysts also pointed to market structure and the operation of the thresholds. It is difficult to attribute the sell-off to a single design feature, but the rapid second declines and suspension of the rule show that a halt can concentrate activity rather than calm it. Thresholds, reopening rules and local market structure all matter; no single spacing formula guarantees a good outcome [CSRC statements, January 2016; Reuters, 7 January 2016].

**Japan: daily price limits**

JPX (Japan Exchange Group) uses **daily price limits** for domestic shares: the allowed price range is set from a reference price, generally the previous close, and depends on the security's price. If the price reaches a limit, orders and trades can continue at the limit price, but not beyond it. This is a continuing constraint rather than a timed halt. For shares, TSE generally broadens the limit from the third business day when qualifying limit-price conditions occur on two consecutive days; the conditions concern trading activity and closing-auction outcomes, not simply two closes at the limit [JPX, *Daily Price Limits*]. The mechanics differ from both an auction interruption and a US LULD pause.

## Design Implications for Exchange System Developers

A well-designed circuit breaker subsystem is not a single boolean "halt or not halt." It is a configurable, multi-tier system with the following parameters per instrument (or instrument group):

- **Reference price source:** Last auction price? Rolling 5-minute reference? Opening price?
- **Measurement window:** How far back does the comparison look? (Some use the last trade; others use the last 5 minutes of trades to avoid single-trade noise.)
- **Trigger thresholds:** One threshold or multiple tiers (7%, 13%, 20%)?
- **Halt duration per tier:** Fixed time, minimum-plus-extension, or auction-until-equilibrium?
- **Extension condition:** If halt duration is extendable, what is the condition for extension? (Indicative price outside a band? Insufficient volume in the resumption auction?)
- **Maximum halt duration:** Is there a ceiling beyond which the halt automatically transitions to session-end?
- **Day-of-session rules:** US Level 1 and 2 market-wide halts cannot be triggered after 3:25 p.m. ET; other rules have their own time-of-day conditions.
- **Resumption mechanism:** Immediate continuous trading or mandatory resumption auction?

These parameters should be explicit, versioned and available to the matching system at runtime. Which values belong in instrument reference data, venue configuration or a rules service depends on the architecture; the important point is that effective changes are controlled, auditable and do not require an unreviewed code change.

> **Key idea:** Circuit breakers are not one universal on/off switch. The trigger, affected instruments, duration and reopening process all depend on the rule. The US market-wide 7%/13%/20% thresholds and single-stock LULD pauses are separate controls; European venues define their own interruptions and auctions.



## Price Collars (Collar Bands)

**Price collars** are venue-specific protections that compare a price or quote with a reference value. Depending on the market design, an out-of-range order may be rejected, become non-executable, or trigger a volatility interruption. The reference and band may be set per instrument or instrument group; a volatile small-cap stock may have a wider band than a large, liquid one on the same venue.

There are typically two bands:

**Static collar (fat-finger filter):** One common design compares a submitted price with a fixed reference, such as the prior close or an auction price. If it is too far away, the venue may reject the order or route the instrument into another protection process. This can catch a "fat finger" error, such as accidentally adding or dropping a zero. The reference, permitted range and action are venue-specific; a low-priced sell limit is not automatically a typo.

The term **fat finger** is industry slang for typing errors, accidentally pressing the wrong key. A famous fat-finger incident occurred in 2005 when a Mizuho Securities trader accidentally sold 610,000 shares of a Japanese company at 1 yen each instead of 1 share at 610,000 yen. The resulting chaos cost the firm hundreds of millions of dollars and prompted stricter controls globally. [16]

**Dynamic collar (reference price filter):** Another design compares the price with a moving reference, which may be based on recent trades or quotes. A narrow moving band can catch a sudden jump from the current market, even after the price has moved far from the previous close. A moving reference can also follow a gradual change, so it does not necessarily limit the instrument's total move over the day.

The two collars serve different purposes:
- The static collar protects against outright mistakes (orders many times the current price).
- The dynamic collar protects against sudden jumps away from the current market, such as a runaway algorithm sweeping a thin book.

![Illustrative static and dynamic price checks with bands of ±10% and ±3%. A far-off order breaches both; a sudden jump breaches the dynamic band; gradual movement can remain inside a moving band while eventually reaching the static boundary. Actual venue rules and responses differ.](assets/risk-collars-static-dynamic-small.png)

### Automated Corridor Expansion (ACE)

A fixed collar can become restrictive after genuine new information. Suppose a company announces overnight that it has been acquired at a 25% premium, while the initial trading range is only ±10% around yesterday's close. The exchange may need a process that permits orderly price discovery without simply allowing an immediate jump to an arbitrary price.

**Automated Corridor Expansion (ACE)** is one family of rules for this problem. Instead of an immediate yes-or-no decision, the venue can collect orders for an affected instrument, calculate an indicative auction price and, if that price is still outside the allowed range, widen the range by a predefined step before checking again. Whether only one instrument pauses, which orders are accepted, and what condition ends the process depend on the venue's rulebook.

A note on the name: *Automated Corridor Expansion* is Deutsche Börse's term for a specific Xetra model, introduced for ETFs and other exchange-traded products in November 2021. Other venues have related reopening protections under different names and parameters; they need not share every step described here. This chapter uses ACE for the general design pattern, and the reference exchange that accompanies this book uses it too.

The Xetra mechanism is publicly described in [Market Model for the Trading Venue Deutsche Börse Xetra](https://www.cashmarket.deutsche-boerse.com/resource/blob/4942824/7f80f5406aab402eb2e5e2436ce0821a/data/T7_Release_14.1_-_Market_Model%20_Xetra.pdf)

**One stepwise design, step by step.** The following pattern is useful for understanding expanding-auction collars; it is not a specification that every venue follows.

1. **A trigger.** The instrument's price has hit its collar or circuit-breaker threshold, and continuous matching stops *for that instrument*. It may enter a **call phase**, similar to an opening auction: orders are accepted and no matching occurs, subject to the venue's order-handling rules.
2. **A reference price.** The venue defines the price from which to calculate the collar. Some designs latch that reference at the trigger so that it does not move while participants are responding; other rules can specify a different reference.
3. **An indicative price.** During or at the end of the call phase, the engine estimates the price at which the auction could execute, using its auction algorithm and the orders then eligible to trade. No trade has occurred yet; orders can still change if the rules permit.
4. **The decision.** If the indicative price satisfies the venue's reopening test, the auction may uncross. The actual execution price is determined by the orders eligible at that time and the venue's auction rules. If the indicative price fails the test, the venue may widen the collar by the next step of a published **expansion ladder** and begin or continue another call phase. Order expiry, cancellation and retention are also rule-dependent.
5. **Termination.** The rule defines what happens if the test keeps failing: further widening, a maximum number of steps, manual intervention, or the end of the trading session. Do not assume a security must reopen automatically.

**A worked example.** Take a stock with a reference price of **$100.00**, an initial collar of ±10%, a first widening of 10 percentage points, and later widenings of 20 points each, with 5-minute call phases. A burst of buying after big news produces an indicative price of **$122.00**, which stays put.

| Time | Collar | Indicative price | Inside? | Outcome |
|---|---|---|---|---|
| Trigger (0 min) | $90.00 – $110.00 (±10%) | – | – | Call phase 1 begins |
| End of call 1 (5 min) | $90.00 – $110.00 (±10%) | $122.00 | No | Widen by 10 points, call phase 2 |
| End of call 2 (10 min) | $80.00 – $120.00 (±20%) | $122.00 | No | Widen by 20 points, call phase 3 |
| End of call 3 (15 min) | $60.00 – $140.00 (±40%) | $122.00 | **Yes** | Reopen: uncross at $122.00 |

![The worked example on a timeline. The collar around the latched $100 reference widens at the end of each call phase in which the indicative price of $122 still lies outside it; after the third call phase it fits, and the instrument reopens with an uncross at $122.](assets/risk-ace-expansion-small.png)

These are the numbers from the SEC's illustration of Nasdaq's rule, described below. The additional call phases give participants time to respond: sellers can enter orders, and those orders may change the indicative price. The expansion does not decide the price; the eventual auction does, under the venue's matching rules.

Note also that in this example the widening is **additive on the reference price**: each step adds a percentage of the *original* $100 reference, so the band grows by a fixed number of dollars per step rather than compounding. Other rules may define their price bands differently.

**Design choices that differ between venues.**

- **Symmetric or directional.** Nasdaq's 2025 Halt Cross price protections widen the collar symmetrically. NYSE's described reopening process after a Limit Up-Limit Down pause widens the collar on the side of the imbalance. Check the current rule for the relevant security and pause type.
- **Step size and interval.** How far to widen and how long each call phase lasts trade speed against safety: big, fast steps reopen quickly but offer less protection; small, slow steps protect but can keep an instrument dark for a long time.
- **Predictable or random end.** A random end after a minimum call duration can reduce the advantage of timing an order to arrive just before a known uncross. Xetra uses random auction endings in specified phases; the timing rules are venue-specific.
- **Automatic or manual last resort.** Some designs have a maximum range or number of steps; others allow market supervision to intervene. Xetra's extended volatility-interruption process can require market supervision if the potential price remains outside its extended range.

**Real-world examples.**

- **NYSE (and the other US primary listing exchanges), 2017.** Since 20 November 2017, when a stock cannot reopen from a Limit Up-Limit Down trading pause inside its auction collar (initially 5% below the auction reference price on the lower side, with the Limit Up-Limit Down upper price band as the upper side), the pause is extended by five minutes and the collar is widened by a further 5% of the reference price, in the direction of the imbalance only, and this repeats until the stock can reopen. With a reference price of $90, each step moves the collar by $4.50 [NYSE, *Enhancement to Reopening Process after LULD Trading Pauses*, 2017].
- **Nasdaq, 2025.** For halts other than LULD pauses (news-pending halts, for example), the SEC approved in February 2025 "Halt Cross" price protections: a reopening must fall within 10% of a reference price; if it cannot, the collar widens by 10% after the first five minutes and by 20% after each subsequent five minutes, exactly as in the worked example above [SEC Release No. 34-102336, 10 February 2025].
- **Xetra (Deutsche Börse).** A volatility interruption extends the auction call phase when the potential price lies outside the static or dynamic price range. Specified auction phases end at a random moment after a minimum duration; an "extended" interruption can require market supervision [Deutsche Börse, *Protective Mechanisms in Auctions*].
- **CME agricultural futures.** A related but different control: under contract-specific rules, a contract that settles at its daily price limit may have a wider limit for a later session [CME Group, *Price Limits*]. No intraday halt is involved; the permitted range for a subsequent session changes.

**What this means for developers.** An expanding-collar process turns price protection into a state machine: *normal → call phase → (recalculate, widen, call phase)*, followed by the venue-defined reopening or termination. An implementation needs a way to calculate an indicative price without executing, well-defined reference-price and collar rules, and a versioned expansion ladder if one applies. Publish and audit rule-driven changes so participants can respond and the exchange can explain the reopening. If call endings are randomised, treat the random choice as a replayable event or input, consistent with the *Determinism, Replay, and Persistence* chapter. Also define what happens if the process reaches the end of the trading day.

> **Key idea:** An expanding-collar auction is one possible way to handle an indicative price outside a permitted range. Its trigger, reference price, order handling, widening steps and termination conditions are venue-specific; do not assume every instrument will reopen automatically.

## Self-Match Prevention (SMP)

A participant may configure **Self-Match Prevention (SMP)** so that orders sharing a venue-defined identifier do not execute against one another. If a participant has a resting sell order at $150.35 and submits a buy order at $150.40 with the same SMP key, the venue applies the configured policy instead of executing the match. A self-match is not automatically a legally defined **wash trade**: that depends on the applicable law and facts, including whether the trade was intended to create a misleading appearance of activity. SMP is an execution control, not a substitute for market-abuse surveillance.

SMP detects a potential match using a venue-defined key, such as a self-match-prevention identifier or configured account/firm relationship. The key is not necessarily a gateway ID, and firms may configure how orders routed through different sessions relate. The next chapter covers the variants in depth:

- **Cancel Aggressor:** Cancel the incoming order. Your resting order remains. This is a common default, though venues differ (CME's default, for example, cancels the resting order).
- **Cancel Resting:** Cancel the resting order and continue looking for a counterparty. Used when the new order supersedes the old one.
- **Cancel Both:** Cancel both orders. Used when you want a clean slate.

Different strategies suit different circumstances. A market maker who is re-quoting (sending new bids and asks continuously) might prefer Cancel Resting to ensure their latest quote is the active one. A participant who wants to protect their standing orders would choose Cancel Aggressor.

## Kill Switch

A **kill switch** is an emergency control intended to stop trading and cancel a defined scope of a participant's unexecuted orders. The scope might be a session, participant, account, gateway or set of instruments; cancellation and reactivation behaviour depend on the venue.

It can be triggered by:
- **The participant themselves:** "Our system is malfunctioning, cancel everything immediately."
- **The exchange:** "This participant's behaviour is disrupting the market; we are cancelling all their orders."
- **Configured disconnect handling:** If a connection is lost, an exchange may cancel orders associated with that session, but this is not automatic on every venue or for every order type. Participants must know the venue's disconnect and order-retention rules.

Activating a kill switch may block new orders until an authorised user or exchange operator re-enables access. A kill request does not undo an execution that has already occurred, and pending cancellations can race with fills; participants must reconcile acknowledgements and executions before restarting.

Regulations require risk controls, and European rules require investment firms and trading venues to be able to cancel unexecuted orders in defined circumstances. The US Market Access Rule (Rule 15c3-5) requires broker-dealers with market access to maintain financial and regulatory risk-management controls. These requirements do **not** make one particular exchange feature, scope, reconnect workflow or label mandatory everywhere. A dedicated kill switch is one way firms and venues implement emergency controls; its operation and testing requirements depend on the applicable rules and venue [MiFID II Articles 17 and 48; Commission Delegated Regulation (EU) 2017/584; Exchange Act Rule 15c3-5].

## Mass Cancel, Not the Same as a Kill Switch

These two mechanisms are frequently confused because they both result in orders being cancelled. They serve entirely different purposes and have entirely different consequences for the participant.

**Mass cancel** is an order management message, a normal, operational request submitted by the participant themselves to cancel multiple orders at once. It is intentional, deliberate, and routine. Examples:

- "Cancel all my resting orders in AAPL", a trader repositioning ahead of earnings.
- "Cancel all DAY orders across all symbols", an end-of-session cleanup.
- "Cancel all my orders on the bid side", a market maker pausing one side of their quotes while reassessing direction.

After a mass cancel executes, the participant's session normally remains active and can submit new orders, subject to the venue's rules and any separate risk action. The mass cancel is a fast way to request cancellation of multiple eligible orders; exact targeting, acknowledgements and whether any orders are excluded are protocol- and venue-specific.

Each cancelled order must be reflected in the exchange's order state and audit records. Outbound cancellation reports may be individual or aggregated according to the venue protocol; a mass-cancel request is not necessarily processed identically to a burst of individual cancel messages.

**The kill switch**, by contrast, is an emergency measure. Its defining characteristics that distinguish it from mass cancel are:

| | Mass Cancel | Kill Switch |
|---|---|---|
| Who initiates | Participant only | Participant, exchange, or auto-triggered |
| New orders | Normally still permitted, subject to other controls | Often blocked until re-enabled |
| Purpose | Routine order management | Emergency: malfunction, regulatory action, disconnect |
| Re-enable | Not normally needed | Venue/user process varies |
| Audit record | Request and affected order-state changes | Trigger, scope, affected orders and re-enable action |
| Can target a subset of orders | Often, within the venue's supported filters | Scope varies; may be broad or configurable |
| Used for scheduled cleanup | Yes | No, misusing it would lock out the participant |

A market maker may use mass cancel to withdraw eligible quotes when a market-maker protection fires or a feed becomes stale. A kill switch is broader: it is intended to stop further order entry until the problem is assessed, though the exact reactivation process is venue-specific.

A kill switch is invoked when a system is out of control. A mass cancel is invoked when a system is in control but wants to change its position quickly.

> **Key idea:** A mass cancel withdraws a selected set of orders while leaving ordinary order entry available. A kill switch is an emergency control that can also restrict further trading. Check the venue's scope, cancellation and reactivation rules; neither mechanism reverses trades that have already executed.

