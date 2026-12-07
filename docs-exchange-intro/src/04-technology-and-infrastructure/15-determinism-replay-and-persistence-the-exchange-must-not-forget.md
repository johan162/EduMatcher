# Determinism, Replay, and Persistence, The Exchange Must Not Forget


These three properties, determinism, replay, and persistence, are the engineering foundations that allow an exchange to be trusted over long periods. They are closely related and each depends on the others.

## Deterministic Replay

A matching engine is **deterministic** if, given the same initial state, the same configuration and software version, and the same ordered sequence of input messages, it always produces exactly the same outputs: the same fills, the same cancellations, the same book state, and the same sequence of events.

Determinism matters because:

**Auditing and disputes.** An exchange must keep a complete record of every order event and make it available to its regulators. In the EU, MiFIR Article 25(2) requires a trading venue to keep the relevant data on all orders for at least five years, in the form specified by RTS 24; in the US, exchanges report every order event to the Consolidated Audit Trail (CAT). Supervisors and surveillance teams mostly work from this recorded *output*. Determinism adds something stronger. If the exchange keeps the complete ordered log of *inputs*, it can re-execute that log and show that every decision the engine made followed from its inputs and its published rules. When a member asks why its order did not fill, the exchange can replay the day and show exactly where the order stood in the queue at every moment. A non-deterministic engine could produce different results on the replay, and the answer would prove nothing.

**Debugging.** When a bug is discovered in exchange software, the developer needs to reproduce the exact sequence of events that triggered it. A deterministic engine with a complete message log can be replayed in a test environment to reproduce the bug precisely.

**Disaster recovery.** If the primary matching engine crashes, a standby rebuilds the book by loading the last snapshot and replaying the input log from that point. Because the engine is deterministic, the rebuilt state is identical to the primary's state after the last input that reached the log.

### Hidden Inputs

The key implication for software design: anything that can influence a matching decision must either be removed from the matching path or enter it as a recorded input. Anything else is a **hidden input**: it changed what the engine did but is missing from the log, so a replay cannot reproduce it. Hidden inputs are rarely obvious, and the list is longer than one might expect:

- **The clock.** The engine must not read the system clock in the middle of processing. Time enters as data: each message is timestamped once, when it is sequenced into the engine, and the timestamp is logged with it. Time priority itself comes from that arrival sequence, never from a timestamp supplied by the client, which the exchange has no reason to trust.
- **Timers.** Much of what an exchange does is triggered by time rather than by a participant: the end of an auction call period, a session transition, the expiry of GTD orders, the reopening after a volatility interruption, or a gateway that has stopped sending heartbeats and whose orders are cancelled on disconnect. Each of these must enter the engine as a sequenced message, just like an order, so that a replay fires it at exactly the same point in the input stream.
- **Randomness.** Some market models use randomness deliberately: Xetra and the London Stock Exchange, for example, end an auction call phase at a random moment to discourage last-second gaming. The random draw must be made once, recorded, and fed in as an input. A replay that draws again ends the auction at a different moment and produces a different uncross.
- **Configuration and reference data.** Tick tables, price collars, circuit-breaker thresholds and the instrument list all shape matching decisions. Replaying Tuesday's log with Wednesday's configuration is a different experiment. The configuration in force must be written into the log itself, at start-up and at every change, rather than left in a file that someone may edit later.
- **The software version.** Replaying a log through a newer engine tests the new code, not the original run. When the outputs differ, a version change is as likely an explanation as non-determinism, so the log must name the version that produced it, and a determinism check must use that version.
- **The starting state.** If the engine started the day from restored orders, the replay must start from the same orders. A log that begins with "restored 118 orders" but does not contain them cannot be replayed from that point.
- **The trading date.** "What day is it?" sounds trivial, but an engine that derives its trading date from the clock can disagree with itself around midnight, especially when its servers run on UTC and its market on local time. The trading date is state, set by an explicit session event, not the result of a clock read.
- **Iteration order and arithmetic.** Iterating over a hash-based collection whose order is unspecified can change which of two equal-priority items is handled first. Java's `HashMap` makes no ordering guarantee, and Python randomises string hashing per process, so the iteration order of a set of strings can differ from one run to the next. When one event triggers several others, such as a trade that triggers several stop orders, the processing order must be defined by the rules (for example, the order in which the stops were entered) and implemented exactly that way. Prices are held as integer ticks rather than floating-point numbers, so that no result depends on rounding behaviour that can differ between compilers or hardware.

> **Key idea:** The matching engine's determinism is a design requirement, not an implementation detail. Every source of variation, the clock, timers, random draws, configuration, iteration order, must either be removed from the matching path or turned into a recorded input.

### Two Kinds of Replay

The word *replay* covers two different operations, and it pays to keep them apart.

**Re-reading the output record.** The exchange's outputs, acknowledgements, fills, cancellations, trades and book updates, are themselves an account of what happened. An order's full story, or the state of the book at 10:31:04, can be reconstructed by reading the outputs in order, without running the engine at all. Most audit questions are answered this way. It does not require determinism, only a record that is complete and correctly ordered.

**Re-executing the inputs.** The recorded inputs are fed through a fresh engine, and every output it produces is compared with the original. This is the test of determinism itself, and the only way to answer questions such as "would the new release have done the same?". When the two runs disagree, the *first* difference is the one that matters: after it, the two books differ and every later message may differ too. There are only three possible explanations: the engine is non-deterministic, the log is missing an input, or the code has changed since the original run.

A re-execution must also be harmless. A replayed engine behaves exactly like the production engine, including everything it does on the side: persisting its book, writing end-of-day files, publishing market data, sending reports. Unless every one of those effects is redirected into a scratch area, a replay of yesterday's close can overwrite yesterday's real end-of-day records. Parallel replays must not share any mutable state either, for example a single configuration object that each engine updates as it runs, or they will quietly contaminate each other's results.

## Sequence Numbers

Exchange systems use **sequence numbers** pervasively. Every message on a given channel, a market-data stream, a FIX session, a drop-copy feed, carries a sequence number that increases by exactly one per message. Merely increasing is not enough: only consecutive numbering makes a missing message visible. The protocol defines the scope of the numbering (per session, per channel, per day) and when it resets. This enables:

- **Gap detection:** A subscriber that receives sequence 1001 after 999 knows it missed 1000.
- **Replay:** A subscriber can request retransmission of specific sequence numbers.
- **Ordered reconstruction:** In disaster recovery, replaying messages in sequence-number order guarantees correct reconstruction.
- **Effectively-once processing through duplicate detection:** True exactly-once *delivery* is impossible to guarantee in a distributed system, because a sender can never be sure whether a message was lost or only its confirmation. Production systems combine at-least-once delivery (the sender retransmits anything not confirmed) with duplicate detection at the receiver: if a message with sequence number N has already been processed, a second arrival of N is discarded. This gives the effect of exactly-once processing without distributed coordination, on one condition. The receiver must store its last processed sequence number together with the state that message produced, atomically. If it saves one but not the other before a crash, it will either apply a message twice or skip it.

Sequence numbers only detect duplicates within one session. A client that loses its connection and resends an order on a new session sends it under a new sequence number, so the exchange must also recognise the duplicate by the client's own order identifier (in FIX, the `ClOrdID`, with the `PossResend` flag marking a message that may already have been sent).

Choosing the scope of a sequence number is a design decision with consequences. A subscriber that takes only trades from a channel that also carries book updates would see a gap after every update it filtered out, so each separately subscribable stream needs its own consecutive numbering. A recorder that must prove that nothing at all was lost needs the opposite: one number across everything the engine publishes. Many systems carry both. Sequence numbers, and identifiers built from them, also typically restart when the engine restarts. Unless an identifier includes something like a run or session number, trade 1,001 from this morning and trade 1,001 after a midday restart are indistinguishable, and a replay that spans the restart must treat it as an explicit boundary.

Sequence numbers are distinct from order IDs. An order ID identifies an order throughout its lifetime; a sequence number identifies a message in a specific channel at a specific moment. The same order generates multiple messages (new, partial fill, fill, cancel), each message has its own sequence number.

## Trusting the Record

A replay is only as good as the record it reads. Two questions must be answerable from the record itself: is it in the right order, and is it complete?

**Order.** A recorder that listens to the engine over a network can receive messages in a different order from the one in which the engine produced them, particularly when they arrive on different channels. The recorder's own receipt timestamps are therefore not a reliable order, and neither are timestamps supplied by clients. The authority is a sequence number that the engine assigns as it publishes each message, across all its channels. Sorting by that number restores the true order, however the messages happened to arrive.

**Completeness.** Consecutive sequence numbers make a gap a proof of loss. This matters because a missing fill or cancellation does not cause an error during reconstruction: it produces a book that is plausible and wrong. A replay tool should therefore refuse to re-execute a record with a proven gap, and say where the gap is, rather than give a confident answer from incomplete data. The same applies when the recorder itself was restarted while the engine kept running: whatever the engine published in between is gone, and the record must say so.

**Causality.** Order and completeness do not answer *why*. If every message the engine publishes carries the identifier of the message that caused it (often called a **causation ID**), linking a cancellation to the kill-switch command that triggered it is a lookup, not a guess based on timing. Events with no external cause, such as a timer expiring, should say explicitly that they have none. A state change that carries neither a cause nor an explicit "no cause" then points straight at a hidden input.

**Clock accuracy.** Timestamps still matter, for example when regulators compare events across venues and firms. In the EU, RTS 25 requires a trading venue to keep its business clocks within 100 microseconds of UTC, with timestamps of 1 microsecond or finer, if its gateway-to-gateway latency is 1 millisecond or less, and within 1 millisecond otherwise. Clocks synchronised to that standard, typically with PTP, are good enough to compare events *between* systems, but they never replace the engine's own sequence number for ordering events *within* it.

## Persistence and Recovery

A production exchange cannot lose state across restarts or failures. This requires deliberate persistence design.

**Write-ahead logging (WAL):** Every input message is written to a durable, append-only log before the engine acts on it. The term comes from databases, where the write-ahead log records changes to the data; an exchange's log usually records the inputs themselves, and the engine's determinism turns them back into state. This style is also called an **input journal** or **event sourcing**. The log is the source of truth. The in-memory state (the order book) is a derived, transient representation. If the engine crashes, it recovers by loading a recent **snapshot**, a complete dump of the book state at a known point, and then replaying the log entries that follow it.

*Durable* has a precise meaning here: the record has been forced to disk (with `fsync` or an equivalent) or received by another machine, not merely handed to the operating system, which can still lose it in a power failure. Forcing every message to disk individually is slow, so systems write several messages in one operation (**group commit**). The invariant that matters is simple: no acknowledgement or fill reaches a participant before the input that caused it is durable. LMAX Exchange, whose architecture has been described in public, journals each input to disk and replicates it to its standby nodes before its single-threaded business logic processes it. It does not journal its outputs at all, because the deterministic logic can always recompute them [Martin Fowler, "The LMAX Architecture", 2011].

**Torn writes:** A crash can happen halfway through writing a record. Each record therefore carries its length and a checksum, so recovery can recognise a torn final record and discard it. Its input never became durable, so nothing it caused was ever acknowledged. A tool reading the log of a *running* engine meets the same situation in normal operation: the last record may simply not be finished yet, and must not be reported as corruption.

**Snapshots:** Taking a full snapshot of the order book periodically reduces the amount of log that must be replayed on recovery. A snapshot taken every 5 minutes means recovery replays at most 5 minutes of log entries regardless of how long the engine has been running. A snapshot is useful only if it records the exact log position (sequence number) it corresponds to, and if it is consistent: taken between two input messages, never in the middle of one. It is often taken on a replica so that the primary need not pause. Log entries older than the snapshot are then no longer needed for recovery, but they remain part of the audit record and are archived, not deleted.

!!! warning "**Snapshots alone are not persistence**"

    A design that saves the book every few seconds and on a clean shutdown, but keeps no input log, passes every test that stops the engine politely. After a hard crash (a `kill -9`, a power cut, a kernel panic) it restores the last periodic snapshot, and every order acknowledged since then is silently gone, along with every fill and cancellation of the older orders. Recovery must be tested by killing the process, not by stopping it.

    A useful safeguard is to publish a **checkpoint** into the record whenever the book is saved or restored, carrying the book's contents or a hash of them. A replay can then verify that the book the engine came back with after a restart is the book it had when it went down.

**Recovery reporting:** Recovery should report what it did item by item: which orders it restored, which DAY orders it discarded because their session had ended, and which it could not restore and why. A bare count ("117 restored, 1 failed") leaves the operator unable to tell a member which of its orders is missing.

**Warm restart and cold start:** The terms vary between vendors. A **warm restart** typically begins from a recent snapshot and replays the log entries after it, completing in seconds. A **cold start** begins without recent in-memory state, for example from the start-of-day state with the whole day's log replayed, and takes longer.

**Multi-day orders:** GTC and GTD orders survive session boundaries. At end of day the exchange expires DAY orders and any GTD orders whose date has been reached, and writes the remaining multi-day orders as the starting state for the next session; when a corporate action changes the instrument, many venues cancel or adjust them (see *Corporate Actions*). This end-of-day state is the snapshot from which the next day's log starts. Recovery must therefore know which session it is recovering into. Restoring last night's book into a market that has since closed and reopened, or replaying a session that has already ended, would resurrect expired DAY orders or run a closing auction twice.

**Failover:** When the primary engine fails, the secondary takes over. For failover to be fast, the secondary processes the same sequenced input stream in parallel (shadow mode), so its copy of the book is already current. How the failed primary is fenced off so that two engines never trade at once is covered in *Primary and Secondary Sites*. Three further details separate a fast failover from a correct one:

- **Acknowledge only what the secondary has.** If the primary acknowledges an input that never reached the secondary, the takeover loses an order that a participant believes is live. The input must reach the secondary, or a shared durable log, before any output it causes is released.
- **Continue the output sequence.** Market-data subscribers and drop-copy recipients track sequence numbers. The new primary must continue from exactly the last number the old one published, neither repeating nor skipping, and retransmit on request what subscribers missed. Participants, for their part, resend any order they sent but never saw acknowledged, which is why duplicate detection by client order identifier matters.
- **Expect correlated failures.** Determinism has a dark side. If one input message triggers a bug that crashes the primary, the secondary processes the same message with the same code and crashes on it too. A second copy of the hardware does not help here. What helps is validating every input completely before it touches the book (an in-memory engine has no rollback), and having an operational procedure to reject or remove a poisonous message before restarting.

> **Key idea:** The exchange's promise is precise: nothing it has acknowledged is ever lost. Every production exchange system is built on the assumption that hardware will fail and software will crash, and that after a failure the system must recover, provably and from its own record, to exactly the state that follows the last input it acknowledged.

