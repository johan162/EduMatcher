# ZeroMQ lessons learned — EduMatcher, June–December 2026

Status: written 2026-12-16, before the 1.0.0 release. A retrospective, not
a review: every lesson below comes from a defect, a soak or a measurement
in this project. Each one gives the symptom we saw, the mechanism, what we
changed, and the rule to follow. Where it ends in an open recommendation,
it says so.

**Environment for every measured number:** CPython 3.14, pyzmq 27.3,
libzmq 4.3.5, x86-64 Linux (36 hardware threads), loopback TCP unless
stated. Numbers marked *(repro)* were reproduced with a script against the
real code; *(measured)* means timed on this host; *(soak)* means read from
a soak's stores. Absolute values depend on the host; the ratios and
mechanisms do not.

**Sources:**
- Reviews: Messaging (2026-11), Log Server (2026-11), Engine Latency
  (2026-11), the DC, RALF, MD and BALF gateway reviews (2026-11).
- Workplans: Midnight (X69, X81, X85), Engine-Handle-P99 (HPL01–06),
  WP5 soak findings.
- The architecture book's chapter "The Message Architecture"
  (`docs/books/architecture-and-development/part-1-architecture/015-message-architecture.md`),
  which is the current reference for every socket option.
- The commits named in each lesson.

---

## 0. The rules, on one page

1. **PUB/SUB loses messages without a word. Number them.** Put a
   per-topic sequence *and* a per-socket sequence on every published
   message; count gaps in every consumer and alarm on them (§1).
2. **A high-water mark counts messages per peer and per direction, not
   bytes.** The buffer that decides loss is the publisher's send pipe +
   the kernel + the subscriber's receive pipe. Size it from a measured
   burst with 3× headroom, and size it in *rows* when messages vary in
   size (§2, §8).
3. **Set every socket option before `bind()`/`connect()`.** Options set
   later apply only to connections made later (§3).
4. **A SUB socket's subscriptions are outbound messages.** They are
   resent in full on every reconnect and dropped silently past `SNDHWM`.
   Set `SNDHWM=0` on every SUB (§4).
5. **A subscription takes effect asynchronously, on another connection
   than your request.** Never subscribe to a reply topic just before
   sending the request. Subscribe by prefix once, at start-up, and filter
   in the process (§5).
6. **Never rely on a message published once.** A restarted publisher's
   first ~100–170 ms go to nobody. Announce after a grace period *and*
   give every listener a periodic probe (§6).
7. **`make_subscriber(addr)` with no topics subscribes to everything.**
   A catch-all subscription fills the receive buffer with traffic you
   then discard (§7).
8. **A PUB send never fails.** `except zmq.Again` around a PUB send is
   dead code; a message dropped at the HWM was already counted as sent.
   Count losses at the receiver (§8).
9. **Fail fast on commands: `SNDTIMEO=0`, `IMMEDIATE=1`, bounded
   `SNDHWM`.** But a send right after `connect()` fails until the
   handshake completes; retry for a bounded time (§10).
10. **Bound is not ready.** A restarted process's PULL accepts and queues
    commands before the process can act on them. A command sent around a
    restart may reach the *new* instance (§11).
11. **On Python the socket API is the cost.** Use plain-int flags, one
    metadata frame, and pre-encoded topics. A ZeroMQ send releases the
    GIL, so any thread that holds the GIL for long stalls your sends (§12–§14).
12. **Latency measured on a sleeping core is 5–7× the code's cost.**
    Tune the host or pin the process before you optimise code (§15).
13. **Measure lag with the sender's timestamp, not the receiver's.** A
    loop-lag gauge does not show a backlog (§17).
14. **Behind every ZeroMQ queue there is your own queue.** Batch the
    hand-off, filter before enqueueing, and give it a bound and a loss
    counter (§19).
15. **Messages still in a libzmq pipe die with the process, whatever
    `LINGER` says,** unless the context is terminated. Drain consumers on
    SIGTERM and stop publishers before consumers (§21).
16. **Tests: wait for the subscription (`XPUB_VERBOSE`), never `sleep`.**
    Test reconnect behaviour over real TCP with real restarts (§24).

---

## Part A — Delivery and loss on PUB/SUB

### 1. PUB/SUB drops silently; only a sequence number tells you

**Symptom.** Early runs lost trades in pm-stats and nothing anywhere said
so: the record was simply short. ZeroMQ gives a subscriber no error, no
counter and no marker when a message was dropped for it.

**Mechanism.** A PUB socket that finds a subscriber's pipe full drops the
message *for that subscriber only* and carries on. This is the intended
behaviour (a slow consumer must never stall the publisher), but it is
invisible.

**What we did.** `SequencedPublisher` (`messaging/bus.py`) stamps every
published message with two counters:

- **`seq`, per topic.** A subscriber that filters, which is most of them,
  sees a contiguous sequence on each topic it takes. A socket-wide counter
  would jump on every message it filtered out, and report a constant
  stream of phantom gaps.
- **`eseq`, per socket.** A subscriber that takes every topic (pm-audit)
  can prove the whole stream complete.

Every consumer counts holes. pm-stats writes `feed_gaps` rows, the
gateways report `*.bus_gaps` / `gwy.feed_gaps`, pm-audit counts missed
`eseq`, and pm-monitor has a rule per counter (commits `d2f63bc31`,
`20a504723`, `e0725970a`, `6b499c05d`, `8a1db75c7`).

**Traps found on the way.**
- **A loss at the end of a burst is invisible until the next message on
  that topic arrives** *(measured)*. A subscriber with the default receive
  HWM, not reading during a 100 000-message burst, received seq 1–14 000
  and saw nothing wrong. The hole of 86 000 appeared only when seq 100 001
  arrived. A quiet topic can hide a loss for a long time. The per-socket
  `eseq` shortens that, because on a busy bus the next message on *some*
  topic comes quickly.
- **Counters reset when the publisher restarts.** A sequence that goes
  *down* is a restart, not a gap; treat it as one (pm-stats and pm-md-gwy
  log "publisher restart" at INFO).
- **Per-topic counters cost memory per topic, for ever.** One dict entry
  per topic in the publisher, and the same in every subscriber that tracks
  sequences. A client that sends `HELLO` with 50 000 made-up gateway ids
  created 50 007 publisher topics, 337 B each, 16.8 MB *(repro, Messaging
  review §9, L031)*. A sequence counter cannot be forgotten without
  breaking gap detection, so the fix belongs at the source: refuse unknown
  ids *before* you publish on a topic named after them.
- **External feeds need an epoch, not just a sequence.** A client resuming
  with "last seq 1234" after a gateway restart would get a replay from a
  different run. CALF and RALF now send `EPOCH` in `WELCOME`, and `RESUME`
  must quote it (MD and RALF reviews).

**Rule.** Number every published message per topic and per socket.
Detect, count, log once, and alarm in every consumer. Treat a decrease as
a restart. Never create topics from untrusted input.

### 2. The HWM is per pipe, per direction, in messages, and three buffers deep

**Symptom.** WP5 soak: pm-stats lost data at every opening auction of a
300-trader run. The engine's PUB had `SNDHWM` 20 000 and pm-stats' SUB had
`RCVHWM` 100 000.

**Mechanism.** A ZeroMQ socket keeps **one pipe per connected peer**. The
high-water mark limits each pipe **in messages**, separately for send and
receive. The default is 1 000. Behind the pipes are the kernel's TCP
buffers (a few MB on loopback). What decides whether a subscriber loses
messages is the sum along its path:

```
publisher SNDHWM (its pipe for this subscriber)
  + kernel TCP send/receive buffers
  + subscriber RCVHWM
```

The measured 14 000 of §1 is roughly 1 000 + 1 000 plus what the kernel
held. When a SUB pipe is full, the SUB stops reading its connection, the
publisher's pipe for it fills, and the *publisher* drops.

**Measured backlog** *(soak, WP5 §6.4)*. The backlog was estimated from
engine input × 2.45 stats records per engine message, minus the measured
drain:

| Day | Peak arrival rec/s | Peak drain rec/s | Peak `stats.feed_lag_ms` | Est. peak backlog |
|---:|---:|---:|---:|---:|
| 1 | 7 160 | 8 550 | 631 | 10 000 |
| 3 | 10 310 | 7 100 | 15 852 | 93 000 |
| 7 | 9 020 | 5 700 | 18 811 | 94 000 |

94 000 messages used 78 % of the 120 000 (`RCVHWM` + `SNDHWM`) budget.
The drain fell from 8 550/s to 5 700/s as `stats.db` grew to 3.25 GB: a
consumer's speed is not a constant.

**What we did.** pm-stats `RCVHWM` went from 100 000 to 300 000 (3.4×
headroom, about 200 MB held only during a burst at ~0.7 kB per message).
Group commit doubled the drain (§18). The engine PUB `SNDHWM` was raised
from the default 1 000 to 20 000 (`f7cb8e606`). Current sizes:

| Socket | HWM | Reason |
|---|---|---|
| Engine PUB | `SNDHWM` 20 000 per subscriber | absorbs a short stall in a subscriber's I/O thread |
| pm-stats SUB | `RCVHWM` 300 000 | measured 94 000 at an open, 3× headroom |
| pm-audit, ALF/BALF gateways, AI worker SUB | `RCVHWM` 200 000 | must see every message they take |
| pm-clearing, md/ralf/dc gateways SUB | `RCVHWM` 100 000 | fewer topics, same burst |
| pm-monitor engine SUB | `RCVHWM` 20 000 | counts and samples only; a loss costs a figure |
| Every PUSH to the engine | `SNDHWM` 1 000 | fail fast, see §10 |
| Health beacon PUSH | `SNDHWM` 10, `LINGER` 0 | a beacon is stale in seconds |

**What a deep queue costs.** Memory, only while used: 200 000 messages of
500 B is about 100 MB. And time: 200 000 messages at 10 000/s is 20 s
behind. A deep queue rides out a burst. It does not fix a consumer that is
too slow *on average*, and it cannot survive a restart or a disconnect.
That is why each recorder reports its lag (§17) and pm-monitor watches it.

**Rule.** Size every HWM from a measured worst burst (soak at target
scale), give it about 3× headroom, write the reason next to the number, and
measure the consumer's drain rate as its store grows. Never treat a bigger
buffer as the cure for a consumer that is slow on average.

### 3. Set options before `connect()` or `bind()`

**Mechanism.** libzmq applies `SNDHWM`/`RCVHWM` (and most pipe options)
only to connections created *after* the option is set. Setting `RCVHWM`
after `connect()` changes nothing and raises nothing.

**What we did.** `make_subscriber(addr, *topics, rcvhwm=…)` sets `SNDHWM`
and `RCVHWM` before `connect()`, and the architecture book says why. A
socket that later connects to a *second* publisher (pm-mm-bot,
`sock.connect(SIM_PUB_ADDR)`) inherits the options, because they were set
first.

**Rule.** All options first, then `bind`/`connect`. Put sockets behind
factories so nobody has to remember.

### 4. A SUB socket's subscriptions are messages, resent on every reconnect (X85)

**Symptom** *(soak, wp23 §21.3)*. After pm-market-sim was killed and
restarted, prices stopped following the value model for the rest of the
run. The median share of a value jump reflected in the price 300 s later
fell from 0.99 to **0.03**, and the end gap between price and value went
from 0.17 % to 2.07 %. pm-market-sim published correct values; restarting
pm-mm-bot alone put the market back on them.

**Mechanism** *(repro, Midnight §21.8)*. A SUB socket sends its
subscriptions to each publisher as messages on its *outbound* pipe. When
a publisher reconnects, the SUB resends **all** of its subscriptions. The
outbound pipe has `SNDHWM`, default 1 000, and **subscriptions past it are
dropped without an error**. pm-mm-bot held 300 symbols × 3 per-symbol
topics + 13 + `sim.value` = 914 subscriptions on one socket connected to
two publishers. `sim.value` was subscribed last, sorted late, and was lost
at every resend:

| Other subscriptions on the socket | `sim.value` received after the sim PUB restarted |
|---:|---|
| 0 | yes |
| 500 | yes |
| 913 (pm-mm-bot) | **never** |
| 2 000 | never, not even from the first publisher |

Note what made this hard to find. The socket was TCP-connected to the new
publisher, other topics kept flowing from the engine, and a minimal repro
socket with a dozen subscriptions worked. The defect only shows with many
subscriptions *and* a reconnect.

**What we did** (`031401b84`, WP-MN37). `make_subscriber` sets
`SNDHWM=0` (no limit) before connecting: a SUB socket sends nothing but
subscriptions, so an unbounded send pipe costs nothing. Tests:
`test_messaging_bus.py::TestSubscriberSurvivesPublisherRestart`, real TCP,
913 and 2 000 subscriptions, plus `test_a_subscriber_sets_no_send_limit`.
wp24 confirmed it live: share 0.86 after the restart, end gap 0.16 %.

**Rule.** Every SUB socket: `SNDHWM=0`. Prefer prefix subscriptions
(`book.`) over per-key ones (`book.AAPL` × 300). Thousands of
subscriptions on one socket are a smell even with the fix, because each
one is resent to every publisher on every reconnect. Audit every SUB built
outside the factory (§25).

### 5. Subscriptions are asynchronous and travel on a different connection than your request

**Symptom.** In logon bursts the gateways' clients timed out:
- pm-balf-gwy: 137 of 300 logons got no `LOGON_ACK`, then ten seconds of
  silence and a close *(repro, BALF review C3)*;
- pm-alf-gwy: `AUTH_TIMEOUT` and `SYMBOLS_NOT_READY`.

**Mechanism.** The gateway subscribed to the session's reply topics
(`system.gateway_auth.<id>`, …) at logon, right before PUSHing
`system.gateway_connect`. The SUBSCRIBE travels on the SUB socket's TCP
connection and the engine's PUB applies it asynchronously. The connect
travels on the PUSH connection to the PULL socket. Nothing orders the two:
an engine that answered first had its reply filtered out at the
publisher.

**What we did.** Both gateways subscribe to every gateway-scoped family
**once, by prefix, for all gateways, at start-up**, and never change it
(`alf_gwy/gateway.py:353-377`, `balf_gwy/gateway.py:452-470`). Events for
gateways with no session in this process are skipped before their payload
is decoded. pm-dc-gwy and pm-alf-gwy's drop-copy socket still subscribe per
id, refcounted (`_dc_subscribe`), because no request waits on those
topics.

**Rule.** A topic you need for a reply must be subscribed *before* there
is any request it could answer: at start-up, by prefix. If you must add a
subscription dynamically and then ask, you cannot know when it took
effect. Retry the request until answered, as the AI worker does with its
reference request every 2 s.

### 6. A message published once may reach nobody: the restart slow-joiner (X81)

**Symptom** *(repro, Midnight §19.1)*. A real `pm-engine` with a small
book, restarted 10 times under a connected subscriber: **both
start-up broadcasts (`system.startup`, `system.startup_recovery`) were
missed in 6 of 10 restarts.** pm-scheduler, pm-balf-gwy and pm-api-gwy
had no other trigger, so a restart mid-session could leave the market
CLOSED, or every API participant refused `AUTH_REQUIRED` for the life of
the process.

**Mechanism.** A subscriber that was connected to the old publisher
rejoins on ZeroMQ's reconnect timer (`ZMQ_RECONNECT_IVL`, default 100 ms).
Then the subscriptions must be resent and applied. Measured on bare
sockets over 40 restarts *(repro)*: rejoined after min 2 ms, median 76 ms,
max 168 ms.

| Publish delay after `bind()` | lost (of 40) |
|---:|---:|
| 50 ms | 27 |
| 100 ms | 12 |
| 150 ms | 2 |

At 300-symbol scale nobody noticed, because the restore took 0.9 s, long
enough for everyone to rejoin. The training-sized books restore in
milliseconds.

The same race exists at first start: the first messages a publisher sends
go to nobody until its subscribers have joined. pm-audit must therefore be
up *and subscribed* before the engine starts. `pm-opctl-cli start` waits
for `pm-audit-cli health` before launching the engine (`549ff7374`).

**What we did.**
- (a) `588d430e3`, WP-MN32: the engine records when it bound its PUB and
  announces itself only once `START_ANNOUNCE_GRACE_SEC` (0.3 s) has
  passed. A large book, already past it, waits nothing. Restarts heard:
  4/8 → 8/8 in three e2e runs.
- (b) WP-MN33: every listener got a fallback that does not depend on a
  broadcast. pm-balf-gwy and pm-api-gwy probe the engine's session list
  every 5 s, as pm-alf-gwy already did. pm-scheduler polls the engine's
  phase while it waits. pm-md-gwy asks the session state every 2 s.

**Rule.** Treat any single broadcast as a hint, not a guarantee. Anything
a listener must act on has to be recoverable by asking: a state query on
a timer, or state carried in every message. Delay one-shot announcements
past the reconnect interval (≥ 3 × `RECONNECT_IVL`). Start recorders
before the producers they record, and check that they are subscribed,
not just alive.

### 7. An empty subscription list means "everything"

**Symptom** *(DC gateway review H1)*. pm-dc-gwy lost fills for a watched
participant during a burst for participants nobody watched.

**Mechanism.** `make_subscriber(addr)` with no topics subscribes to `b""`,
which is everything (by design, for pm-audit). pm-dc-gwy then added its
per-id subscriptions on top. The catch-all filled the 100 000-message
receive buffer with drop-copy events the gateway discarded anyway.

**What we did** (`6b499c05d`). pm-dc-gwy builds its socket with
`make_subscriber(addr, rcvhwm=100_000)` and then `UNSUBSCRIBE b""`,
subscribing only watched ids. The same thought led pm-api-gwy to filter
its event buffer to subscribed events before enqueueing (`9c701beb8`).

**Rule.** Subscribe only to what you process. Filtering at the publisher
is free (on TCP the PUB never sends what no subscriber on that connection
wants); filtering after receipt costs buffer space and CPU.

### 8. A PUB send never raises at the HWM, and messages are not rows

**Symptom** *(repro, Log Server review C5, P1)*. pm-log-srv's live log
feed (LALF-PS) reported `dropped` 19 250 when it had lost 100 900 rows. A
subscriber that was connected but not reading grew the server by
**46 MB per 100 000 rows**, linearly, with no plateau at 1 M rows. The
`max_pending_rows` bound (20 000) never engaged.

**Mechanism.**
1. A PUB socket at the HWM drops silently. It never blocks and never
   raises `EAGAIN`. The `except zmq.Again` branch around the publish was
   dead code, and the message was already counted in `sent_rows`.
2. The server moved every pending row into ZeroMQ on every 10 ms loop
   pass, so its own bounded buffer, the one with the `dropped` counter,
   was always empty. The real backlog sat in ZeroMQ.
3. `pub_sndhwm` counted **messages**, and a message carried up to 500
   rows. The effective bound was 5 million rows per subscriber.

**What we did** (`ba60b906d`, `cc2d08828`, WP-LOG05).
- The PUB `SNDHWM` is now derived from rows:
  `min(pub_sndhwm, max(1, max_pending_rows // backfill_chunk_rows))`, 40
  messages by default, so ZeroMQ holds about `max_pending_rows` rows per
  peer.
- A per-subscription message counter, `msg_no`, lets the receiver detect
  loss even with a filter, where `seq` gaps are ambiguous.
- Live chunks go out when full, or at most 100 ms after the last send.
  Without that, 40 messages would hold one or two rows each, about 0.4 s
  of a slow viewer's backlog.
- The dead `except` is gone.

**Rule.** You cannot observe PUB-side drops in the publisher, so count
messages per subscription and let the receiver detect holes. When message
size varies (batches, chunks), express the bound in your unit (rows,
bytes) and derive the HWM from it. Measure memory with a frozen
subscriber before you claim a bound protects memory.

### 9. Mixed versions on one bus lose fields silently

**Mechanism** *(Messaging review, WP-MSG02)*. The trailing frame went
from three frames (`seq`, `eseq`, envelope) to one
(`seq|eseq|msg_id|cause|chain`). Payloads stay readable across versions,
so a mixed deployment looks healthy, but a newer reader of an older
publisher (or the reverse) finds no sequence and no envelope.

**Rule.** There is no version negotiation on the internal bus. Every
process on a bus runs the same build, and the architecture book says so.
If a subscriber shows no `seq` or envelope after a deploy, suspect mixed
versions first. Any change to frame layout bumps the release.

---

## Part B — Commands on PUSH/PULL

### 10. Fail fast on PUSH, but survive the handshake

**Mechanism.** A PUSH socket blocks the sender at a full pipe, or when no
peer is connected. Every gateway is a single-threaded reactor, so a
blocking send would freeze every client session during an engine restart.

**What we did.** `make_pusher` sets:
- `SNDTIMEO=0`: a send that cannot be queued raises `zmq.Again`;
- `IMMEDIATE=1`: queue only to a completed connection, so nothing is held
  for an engine that is not there;
- `SNDHWM=1000`.

The gateways turn `zmq.Again` into `ENGINE_UNAVAILABLE` at once
(`alf_gwy/gateway.py:2555-2585`). The client retries; a silent queue that
delivers orders minutes later would be worse. During wp23/wp24's 65 s
engine outage that was about 116 refusals a second, all answered at once.

**Trap 1: the first send after `connect()` fails** (`8e1f5ca84`). With
`IMMEDIATE=1` and `SNDTIMEO=0`, a send issued before the ZMTP handshake
completes raises `Again`. On loopback a fixed sleep hid it. Connecting
into a container from outside, the console's logon failed.
`pm-alf-console` now retries the first send every 100 ms until a
deadline.

**Trap 2: one policy does not fit every sender.** pm-scheduler's phase
changes are rare and must not be dropped. Its PUSH uses `SNDTIMEO` 2 000
ms and `LINGER` 1 000 ms: wait up to 2 s for the engine, but never hang
at exit. Health beacons use `SNDHWM` 10 and `LINGER` 0, with a 500 ms
linger only for the final "stopping on purpose" beacon.

**Rule.** Default PUSH: `SNDTIMEO=0`, `IMMEDIATE=1`, bounded `SNDHWM`, and
an explicit refusal to the caller. Retry only the first send after
connect, for a bounded time. Choose a different policy deliberately, per
sender, and write down why.

### 11. Bound is not ready: commands reach the next instance (X69)

**Symptom** *(soak, wp20, Midnight §13.10)*. After an engine restart, 14
AI traders were refused for 3 minutes: "Gateway already connected".

**What happened.** Around the restart a participant's logon,
`system.gateway_connect`, was forwarded but not answered. The gateway saw
the restart and closed every session, this one included. It cleared
`connect_emitted` ("nothing to disconnect"). The **new** engine then
handled the queued logon and accepted it, for a session no gateway held,
until its 3 × 60 s heartbeat timeout.

**The underlying fact** *(soak, wp22, Midnight §19.1)*. A restarting
engine binds its PULL socket before it has restored its book and
announced itself. At 300-symbol scale the PULL was bound at least 0.9 s
before `system.startup`, and 160 commands minted by pm-alf-gwy in that
window were handled by the new engine. The connection exists, so
`IMMEDIATE` lets the sends through and ZeroMQ queues them at the engine.
From the client's side the engine "is up" well before it can answer.
(How the particular logon of wp20, sent 11 s before the start, survived
is not established in the record. That such commands reach the new
instance is.)

**What we did** (WP-MN11). A gateway keeps `connect_emitted` for a session
whose logon is unanswered. Closing it then sends
`system.gateway_disconnect`, which the same PUSH connection delivers
*after* the queued logon. The new engine connects and disconnects the id,
and the client's next logon is accepted.

**Rule.** Design commands so that one delivered to a different instance
than you expected is harmless: idempotent, or followed by an explicit
release on the same connection (ordering holds per PUSH→PULL connection).
Do not treat "the socket accepted it" as "the service is ready". Readiness
is an application message (here `system.startup`, backed by probes, §6).

---

## Part C — Latency and CPU (Python and ZeroMQ)

### 12. pyzmq's `send_multipart` spent more on an enum than on the send

**Mechanism** *(measured, Engine Latency review P1)*. pyzmq's
`send_multipart` ORs `zmq.SNDMORE | flags` for every frame but the last.
`SNDMORE` is an `IntFlag`, and on Python 3.14 that OR goes through
`enum.Flag.__or__`, which costs more than the send itself. It also
type-checks every frame in Python. In the engine profile it was 15 % of
all time.

| Per message, pinned | µs |
|---|---:|
| raw PUB `send_multipart`, 3 frames | 3.8 |
| per-frame `send(frame, int_flag)`, 3 frames | 1.3 |
| `make_publisher` stack, before / after | 6.9 / 4.0 |

**What we did** (WP-LAT01). `BusSocket(zmq.Socket)` overrides
`send_multipart` with plain-int flag arithmetic. Sockets are created with
`ctx.socket(kind, socket_class=BusSocket)`. Every engine PUB, the
drop-copy PUB and every PUSH use it.

**Rule.** Profile the socket API itself on your Python version. Anything
done per frame in Python is multiplied by frames × messages.

### 13. Frames cost: carry metadata in one frame

**Mechanism** *(measured, Messaging review P1)*. ZeroMQ charges per
frame: a 2-frame raw PUB send cost 2.2 µs, 5 frames 6.6 µs. The publisher
stack added `seq`, `eseq` and the envelope as three frames, plus a ULID
minted in a Python loop. One publish cost 11.7 µs against 2.2 µs raw. An
engine `order.new` (3 publishes) went from 58 µs median raw to 105 µs:
44 % of the order path was stamping.

**What we did** (`16d71c695`, WP-MSG01/02). One ASCII trailer frame
`seq|eseq|msg_id|cause|chain`, a ULID with a per-millisecond cached time
prefix and a 1 024-entry table for the random part, and the envelope built
as bytes rather than through a dataclass. 11.7 → 6.35 µs per publish
(4.0 µs after WP-LAT01), order median 105 → ~77 µs. `decode()` reads only
frames 0 and 1, so no consumer changed.

**Rule.** Metadata goes in one trailing frame, outside the payload, so
stamping never re-encodes the payload. Pre-encode topics. Count frames as
a cost.

### 14. A ZeroMQ send releases the GIL, so every GIL holder stalls you

**Symptom** *(soak, wp17, Engine-Handle-P99 §6)*. Slow dispatches of
50–120 ms every 10 s. They were trivial commands (a session-state request
in CLOSED took 10+ ms) with 0.4–2.7 ms on the CPU.

**Mechanism.** The checkpoint writer thread serialised ~9 000 orders with
`json.dumps`, the C encoder, which holds the GIL for the whole call
(30–60 ms). A dispatch releases the GIL at every ZeroMQ send, so a
dispatch with N publishes can be stopped N times behind a GIL holder. The
health sampler thread had the same effect on a smaller scale: a beacon of
~4 000 series cost ~6 ms of GIL.

| Writer (stand-in loop doing 20 GIL releases per dispatch) | Writer time | Loop's worst dispatch meanwhile |
|---|---:|---:|
| one `json.dumps` | 77–114 ms | the whole dump |
| chunks of 250, `sleep(0)` | 66–91 ms | 48–66 ms (the writer takes the GIL straight back) |
| chunks of 100, `sleep(0.001)` | ~425 ms | ~14 ms, p99 < 1 ms |

**What we did** (WP-HPL04, `6ce424253`). The writer serialises in slices
and streams them, never holding the GIL for more than 1–2 ms.
`engine.handle_us_p99_cpu` was added beside wall time: wall far above CPU
means waiting (GIL, OS, I/O), not slow code.

**Rule.** In a Python process whose main loop does ZeroMQ I/O, no other
thread may hold the GIL for long. Slice big serialisations and yield with
a real sleep, not `sleep(0)`. Measure wall and CPU per dispatch, so you
can tell waiting from working.

### 15. A sleeping core makes every message 5–7× slower

**Symptom** *(measured, Engine Latency review E1)*. The sim's engine p50
was ~260 µs while the same code benchmarked at ~45 µs.

**Mechanism.** At ~160 msg/s the engine blocks in `poll()` for ~6 ms
between messages. Its core drops to a low P-state or a deep C-state (C6
also flushes L1/L2), and the next message runs on a cold, slow core.

| Gap between messages | resting order | cancel | sweep 4 levels |
|---|---:|---:|---:|
| none | 47 µs | 24 µs | 192 µs |
| 1 ms `sleep` | 254 µs | 233 µs | 1 008 µs |
| 6 ms `sleep` | 372 µs | 234 µs | 1 032 µs |
| 1 ms busy-spin | 60 µs | 33 µs | 209 µs |

**What we did** (WP-LAT03, operator guide *Engine latency and the host's
CPU*). `tuned-adm profile latency-performance` (or `cpupower` with a
C-state limit) and pinning the engine process with `taskset -a -cp` (all
threads, not the container). Busy-polling is the fallback for an untunable
host. Not yet live-checked.

**Rule.** Before optimising a ZeroMQ path, benchmark it with realistic
gaps between messages, not back to back, and read the host's governor and
C-state settings. Report which one a number came from.

### 16. Know what your p99 measures, and keep other load off the host

- **p99/p50 is the fan-out ratio** *(measured, Engine Latency review F1)*.
  A median command publishes 2 messages, the p99 18 (combos 13–33, quotes
  10–25, sweeps). About 60 µs per fill. A p99 ≈ 9 × p50 is what this mix
  produces on any machine; it says whether the mix changed, not whether
  the engine got slower.
- **Small samples make p99 = max** (HPL01 A3). A 60 s window with 40–89
  sampled orders raised a CRIT on one slow order. pm-monitor now judges
  the p99 only with at least 100 samples.
- **Host contention shows up as bus loss.** On 2026-11-08 the host ran at
  100 % CPU while `pytest -n 36` shared it with a sim. The single-threaded
  loops stalled (pm-api-gwy loop age 1.4 s) and its market-data sink
  dropped. Threads do not help (GIL). Separate cores: `--cpuset-cpus` for
  the sim, `taskset` for tests. During soaks the host is left alone.

**Rule.** Report latency by message class or by fan-out, require a
minimum sample count for percentiles, and never run load tests next to a
latency measurement.

### 17. Measure lag with the sender's clock

**Symptom.** `proc.loop_lag_ms` looked fine while pm-stats was 18 s
behind. pm-stats' `order_events.ts` is its *storage* time and ran up to
3 s behind at bursts (X70), which made the forensics oracle report false
timing violations.

**Mechanism.** A loop-lag gauge measures how late the loop wakes, not how
old the messages in its queue are. A receiver's timestamp includes its own
queueing.

**What we did.**
- Every message carries a ULID minted at send time (`msg_id`). The
  recorders publish `stats.feed_lag_ms`, `audit.feed_lag_ms` and
  `clearing.feed_lag_ms`: the largest age of any message taken since the
  last sample.
- The swarm publishes `swarm.feed_lag_ms`.
- The engine publishes `engine.queue_ms_p99`: dispatch start minus the
  sender's ULID, the time an order waited in front of the engine, which
  `handle_us` cannot see (WP-HPL06).
- pm-audit's gauge leaves out the commands the engine echoes.
- Forensics times audit lines by the engine's ULID, not by pm-audit's
  write time (X82, `b2109c832`).

**Rule.** Stamp a send time in every message, outside the payload. Compute
backlog and queueing at the consumer from it. Never order or time events
by when a downstream recorder stored them.

---

## Part D — The consumer side

### 18. Drain in batches, commit in groups, and respect edge-triggered FDs

- **Batch the drain.** One `poll()` wakes the loop, then up to 1 000
  queued messages are taken with `poll(0)` before other sockets get a turn
  (`_DRAIN_PER_WAKE`, pm-stats, pm-index, the gateways).
- **Group commit.** pm-stats wraps each wake-up's drain in one SQLite
  transaction, with a `SAVEPOINT` per message so a bad message rolls back
  only itself (WP5). A commit per message was the reason the drain fell
  behind the burst (§2).
- **The ZeroMQ FD is edge-triggered** (`alf_gwy/gateway.py:451-490`).
  `getsockopt(zmq.FD)` can join a `selectors`/epoll loop, but it signals
  only when the socket's state changes. A capped drain that leaves
  messages behind gets no new wake-up. The loop must check
  `getsockopt(zmq.EVENTS) & POLLIN` before it waits and use a zero
  timeout while anything is pending. Also: `select()` breaks past
  descriptor 1 024; use `selectors.DefaultSelector` (epoll).

**Rule.** Batch work per wake-up, not per message. If you put a ZeroMQ
socket in a foreign event loop, re-check `zmq.EVENTS` after every drain.

### 19. Your own queue behind ZeroMQ is the next bottleneck

**Symptom** *(sim runs 2026-11-07 and 11-12, `b888adde1`, `5d57edb3`)*.
pm-api-gwy/desk dropped ~204 000 admin-monitor events in 13 minutes at an
opening (~950 engine msgs/s fanned out to ~5 000 events/s), with its loop
at 110–117 % CPU. ZeroMQ lost nothing; the gateway's own asyncio queues
did.

**Mechanisms and fixes.**
- **The receive thread handed each message to the asyncio loop with its
  own `call_soon_threadsafe`.** Now it hands over up to 256 per call, and
  `_handle_event` went from 20 to 8.4 µs per event.
- **Events nobody subscribed to were queued and then discarded.** Now
  they are filtered at enqueue time, and public market data and
  `engine.trace` are not fanned out to the admin feed.
- **The admin queue held 512.** It now holds 32 768, and live frames are
  JSON arrays of up to 256 envelopes.
- **One process cannot use a second core** (GIL). The admin feed moved
  to its own gateway instance (`monitor`, port 8082).
- **pm-md-gwy fanned out each event by scanning every session.** An
  index by stream took it from 1.3 ms to 17 µs per event at 64 clients ×
  600 subscriptions (`e0725970a`).
- **Slow external clients** are cut off with `SLOW_CLIENT` at
  `max_client_queue`, rather than allowed to hold memory. Their own fills
  and acks are kept ahead of the public feed in the last flush.

**Rule.** Every queue you add behind a socket needs a bound, a loss
counter, a batched hand-off between threads, and a filter *before*
enqueueing. Fan-out per event must be indexed, not scanned. When one
consumer of a process is heavy, give it its own process.

### 20. Options that do not fit: `ZMQ_CONFLATE`

`ZMQ_CONFLATE` (keep only the newest message) would suit a viewer that
only needs the latest book, but it does not support multipart messages,
and every bus message has three frames. Throttling at the source does the
job instead: book images at most every `snapshot_interval_sec` (0.5 s) per
symbol, which is the largest single lever on bus volume.

---

## Part E — Lifecycle

### 21. What survives a stop

**Measured** *(architecture book review 2026-11-20)*. With a subscriber
frozen during a 50 000-message burst, about 900 messages still in the
publisher's libzmq pipe were lost when it exited, **whatever `LINGER` was
set to**. `LINGER` applies only when the context is terminated, and pyzmq
does not terminate the shared context at exit. Bytes already in the
kernel's TCP buffer survive.

**Symptom on the consumer side** (`c338a24b4`). Recorders lost the
messages in flight at shutdown: the last trades and `system.eod`.

**What we did.**
- Consumers drain on SIGTERM: pm-audit reads until it has recorded
  `system.eod` (at most 5 s), pm-stats for 0.5 s, pm-clearing until a
  250 ms poll is empty.
- `pm-opctl-cli stop` stops in waves: (1) everything else, (2) the engine,
  (3) the recorders, which are still running while the engine publishes
  its last checkpoints and `system.eod`, (4) the log server.
- Signal handlers only clear a flag. Work happens in the loop.

**Open recommendation** (architecture book "Known limits"). Close the
engine's PUB with a bounded linger and terminate the context after the
final publish. A subscriber that stalled behind its HWM would then still
get `system.eod`. Not implemented; a decision for 1.x.

**Rule.** Plan shutdown as an ordering problem: producers stop first,
consumers drain last. Do not rely on `LINGER` unless you terminate the
context. A consumer that must see the last message needs an explicit end
marker and a drain loop with a deadline.

### 22. One context, one owner thread per socket, explicit closes

- **One shared `zmq.Context` per process** (`bus.get_context()`): one I/O
  thread, no per-socket setup.
- **A socket belongs to one thread.** The ticker closed its SUB from the
  main thread while a daemon thread was still in `recv` (`4ca855304`).
  That is a ZeroMQ thread-safety violation. Hand sockets over, or signal
  the owner to close them.
- **`except zmq.ZMQError: break` was too broad** in seven early loops
  (`f9c0cf490` and neighbours): it turned real errors into silent exits.
  Handle `EINTR`, and log and count the rest.
- **A malformed frame must not end the loop** (`4f9a9e08d`): decode
  inside the guarded receive, count, publish a diagnostic, continue.
- **Close every socket.** Unclosed sockets show up as `ResourceWarning`s
  at GC time, attributed to whatever unrelated test is running
  (`c6762f49f`, test-resource hygiene 2026-11-15).

### 23. Trust ends at the gateways

The internal bus has no authentication. Anything that reaches :5555 can
submit as any gateway (`aa9db5d9c`: KILL, quote cancel and disconnect
carry the gateway they act on, which any client on the PUSH socket can
name). Anything that reaches :5556 can read every participant's events.
The core plane binds `127.0.0.1`; only gateways, which authenticate, bind
the network. L039 (queries carry no requester) is documented for 1.0 on
the same basis. CurveZMQ or network ACLs would be needed before the bus is
exposed.

**Rule.** Treat a ZeroMQ bus as a trusted backplane. Bind it to loopback
or a private network, and put authentication at the gateway in front of
it.

---

## Part F — Testing ZeroMQ code

### 24. Wait for the subscription; test reconnects for real

- **Never `sleep` for a subscription.** RALF and clearing tests relied on
  fixed sleeps (0.1–0.15 s) for the slow-joiner handshake and failed under
  CPU contention (`52f1e3832`, `9d2f44f38`). The fix (`5c8402a65`): the
  test publishes from an `XPUB` socket with `XPUB_VERBOSE=1` and blocks
  until it receives `b"\x01" + topic`, the subscription itself.
- **Test what only real sockets do, with real sockets.** X85 needed real
  TCP, a real publisher restart and 913 subscriptions. A mock that counted
  `setsockopt` calls could only check the option, not the behaviour, and
  broke on the fix. Keep both: a real-socket behaviour test, and a
  focused option test.
- **Restart tests repeat.** X81's e2e restarts a real engine 8 times,
  because the race lost 4 of 8, not 8 of 8.
- **Port allocation races.** `free_ports()` picks a free port, and
  another xdist worker binds it first (`Address already in use`, BALF
  tests). Prefer `bind("tcp://127.0.0.1:*")` and read back
  `LAST_ENDPOINT`, or `inproc://` where reconnect behaviour is not under
  test.
- **Flakes under load are often the race you are testing.** Rerun alone
  before blaming the change; do not "fix" them by lengthening a sleep.

---

## 25. Checklist for a new socket

Before adding a socket, answer each line:

| # | Question | Default |
|---|---|---|
| 1 | Built by a factory in `messaging/bus.py`? If not, why? | Use `make_publisher` / `make_subscriber` / `make_pusher` |
| 2 | All options set before `bind`/`connect`? | Yes |
| 3 | SUB: `SNDHWM=0`? | Set by `make_subscriber`; set it yourself on a raw SUB |
| 4 | SUB: subscribed by prefix, only to what you process, never catch-all by accident? | Prefixes at start-up |
| 5 | SUB: `RCVHWM` sized from a measured burst, the reason written down? | 100 000–300 000 for recorders |
| 6 | PUB: messages numbered per topic and per socket; topics never named from untrusted input? | `make_publisher` |
| 7 | Consumer: counts gaps, treats a decrease as a restart, alarms in pm-monitor? | Yes |
| 8 | Any reply you wait for: subscribed before the request exists? | Yes |
| 9 | Any one-shot broadcast you act on: backed by a periodic query? | Yes |
| 10 | PUSH: fail fast, explicit refusal to the caller, bounded retry of the first send? | `make_pusher` |
| 11 | Commands safe if delivered to a restarted instance? | Idempotent or followed by an explicit release |
| 12 | Loop: batched drain, `zmq.EVENTS` re-checked if the FD is in a foreign loop? | Yes |
| 13 | Queue behind the socket: bound, loss counter, batched hand-off, filter before enqueue? | Yes |
| 14 | Lag gauge from the sender's ULID? | Yes |
| 15 | No other thread holds the GIL for more than ~2 ms? | Slice the work |
| 16 | Shutdown: drained with a deadline, closed from its own thread? | Yes |
| 17 | Test: real sockets for reconnect behaviour; `XPUB_VERBOSE` instead of sleeps? | Yes |

**Sockets outside the factories today** (from the Messaging review, plus
the 2026-12-16 grep). Each holds at most a dozen subscriptions, so X85 does
not reach them, but they do not get the factory's defaults:
- `ai_trader/worker.py:159`
- `commands/client.py:269/272`
- `dc_spy/client.py:99`
- `market_sim/main.py:610/665/669/672`
- `market_sim/news_cli.py`
- `monitor/cli.py:235`
- `monitor/collector.py:243/244`
- `health/reporter.py:222`
- `log_srv/pubsub.py:516/527`
- `engine/drop_copy.py:113` (uses `BusSocket`)
- `healthcheck.py:73`

A 1.x pass could route the SUBs through `make_subscriber`.

## Appendix — incident index

| Id / commit | Lesson | One line |
|---|---|---|
| `d2f63bc31`, `20a504723` | §1 | pm-stats detects and records feed gaps |
| L031 | §1 | made-up gateway ids grow per-topic counters for ever |
| MD/RALF reviews | §1 | resume needs an epoch, not only a sequence |
| WP5 soak, `f7cb8e606` | §2 | 94 000-message backlog at the open; RCVHWM 300 000; engine PUB SNDHWM 20 000 |
| X85, `031401b84` | §4 | subscriptions past SUB SNDHWM dropped on reconnect |
| BALF C3, ALF | §5 | per-session SUBSCRIBE raced the logon reply: 137/300 |
| X81, `588d430e3` | §6 | start broadcasts missed in 6/10 restarts |
| `549ff7374` | §6 | audit started and healthy before the engine |
| DC H1, `6b499c05d` | §7 | catch-all subscription cost watched fills |
| Log C5/P1, `ba60b906d` | §8 | PUB drops uncounted; 46 MB per 100 000 rows |
| WP-MSG02 | §9 | wire layout change, no negotiation |
| `8e1f5ca84` | §10 | first PUSH send before the handshake raises Again |
| X69, WP-MN11 | §11 | queued logon accepted by the restarted engine |
| WP-LAT01 | §12 | IntFlag OR per frame, 3.8 → 1.3 µs |
| WP-MSG01/02, `16d71c695` | §13 | one trailer frame, 11.7 → 4.0 µs per publish |
| WP-HPL04, `6ce424253` | §14 | GIL-holding writer stalled dispatches 50–120 ms |
| Engine latency E1 | §15 | cold core, 5–7× |
| X70, X82, WP-HPL06 | §17 | lag and ordering by the sender's ULID |
| `b888adde1`, `5d57edb3`, `9c701beb8` | §19 | api-gwy's own queues dropped 204 000 events |
| `e0725970a` | §19 | md-gwy fan-out index, 1.3 ms → 17 µs |
| `c338a24b4` | §21 | recorders drain at shutdown |
| `4ca855304` | §22 | socket closed from another thread |
| `5c8402a65`, `52f1e3832` | §24 | tests wait for the subscription, not a sleep |
