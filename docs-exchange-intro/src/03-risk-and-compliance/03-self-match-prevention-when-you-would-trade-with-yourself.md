# Self-Match Prevention, When You Would Trade with Yourself


**Self-match prevention (SMP)** deserves its own treatment because it is one of the most commonly misunderstood features of exchange systems, and because it has both regulatory and operational dimensions.

## The Problem

Imagine a market maker who runs two algorithms simultaneously: one rests bids in the book, the other trades aggressively whenever its model says so. If the first algorithm is bidding $150.30 and the second decides to sell, sending a sell order at $150.30 or lower, the two orders match against each other. Both sides belong to the same firm, so beneficial ownership does not pass between independent parties, but the exchange has still recorded an execution.

This is a **self-match**. It is not automatically a legally defined wash trade; that depends on the applicable law and facts, including the intent and effect of the transaction. A deliberate self-match that creates a misleading impression of trading may be treated as wash trading or other market manipulation.

- If arranged to create a false impression of activity, repeated self-matches can inflate reported volume and mislead other participants.
- A sequence of such trades can create misleading price or supply-and-demand signals.
- Deliberate wash trading is prohibited under market-manipulation rules in many jurisdictions, including the EU Market Abuse Regulation, Section 9(a)(1) of the US Securities Exchange Act for securities, and the Commodity Exchange Act for futures. Whether a particular self-match violates a rule depends on the applicable law and facts.

## The SMP Mechanism

SMP detects a potential self-match, using the venue's configured identifiers, and applies one of several policies before any fill occurs:

**Cancel the aggressor** (a common default): The incoming order is cancelled. The resting order remains in the book, available to other participants. Use this when you want to protect your standing quotes from being inadvertently swept by your own algorithms.

**Cancel the resting order**: The resting order is cancelled; the incoming order continues to sweep looking for a different counterparty. Use this when the new order reflects a more current view of value and should supersede the old one.

**Cancel both**: Both the resting and incoming order are cancelled. Use this when you want to eliminate both sides cleanly, for example, when re-positioning and wanting neither order to remain active.

**Allow the match (no SMP)**: A venue may permit a match when the orders do not share an SMP key, even if they arrive through the same gateway; sharing a gateway alone does not establish that the orders belong to the same SMP group. Venues differ in the default: some apply SMP to every order, while others (CME, for example) make it optional and leave it to the participant to tag orders that must never match each other. Defaults for the policy differ too: when a CME participant tags its orders but does not say which side to cancel, Globex cancels the *resting* order.

## How SMP Identifies a Self-Match

How the matching engine identifies orders from the same participant is exchange specific.
Exchanges can identify these traders using one or several of the following mechanisms:

- SMP IDs (Self-Match Prevention Identifiers): Market participants register unique identifiers (called SMP IDs at CME, and self-trade prevention or STP/STPF identifiers at other venues, where STPF stands for "Self-Trade Prevention Functionality") with the exchange. When submitting quotes or orders via APIs like FIX or SBE, the trader tags the message with this ID. The matching engine checks for matching SMP IDs on resting and incoming orders to prevent execution.
- Firm/Trader Identifiers: SMP IDs are often paired with firm-level identifiers (such as a Globex Firm ID or Operator ID) to ensure that the cross-matching is coming from the same organization.
- Account Numbers: In some simplified systems, the clearing account or firm account number is used by the exchange to block two orders from the same overarching entity from crossing.
- Cross-Broker Tagging: Where a venue supports it, a participant may configure the same self-match identifier across orders routed through different brokers. Prevention then depends on the venue's identifier scope and the orders actually carrying the same key; it does not identify beneficial ownership on its own.

### What is the SBE?

**SBE** stands for *Simple Binary Encoding*. It is a high-performance, non-textual message protocol designed for electronic trading. It was developed by the FIX Trading Community as a faster alternative to traditional text-based protocols.

- **Binary Format:** Unlike standard FIX protocol which sends data as text (e.g., 35=D;49=FIRM), SBE transmits data as raw binary bytes (zeros and ones).
- **Fixed Position:** SBE uses fixed-length fields or highly predictable schemas. The matching engine knows exactly which byte contains the self-match identifier without needing to scan or parse the entire message.
- **Ultra-Low Latency:** Because computers read binary natively, SBE requires almost zero CPU overhead to decode. This allows algorithmic traders to submit orders, complete with their self-match identifiers, in microseconds.

## Why This Matters for Developers

SMP is implemented inside the matching sweep loop, it runs after price compatibility is checked but before any fill is committed. The code path must handle all three cancellation outcomes, generate appropriate event notifications (the cancelled order receives a cancellation event, not a fill), and continue the sweep to look for non-self counterparties if the resting order was cancelled.

> **Key idea:** Self-match prevention can stop unwanted executions between orders sharing a configured key, but it does not by itself determine whether conduct is market abuse. The rules, identifiers and policies are venue-specific, and participants remain responsible for their trading activity.

