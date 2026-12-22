<!--
  GENERATED FILE - DO NOT EDIT.

  The reference sections below are rendered from spec/messages/*.yaml by
  `pm-msgen generate`. Edit the spec, not this file; `pm-msgen check` fails in
  CI when the two disagree.

  The narrative sections come from ../../../../docs/books/protocols-and-clients/part-5-message-reference/000-preamble.md, which IS
  hand-written and is the right place for anything the spec cannot state.
-->

# Message Reference

!!! note "Learning objectives"
    After reading this page you will understand:

    - What a message is in the context of a distributed bus system and how it
      differs from a function call or shared data structure
    - How messages are defined in real systems (schema registries, IDL, plain JSON)
      and the pragmatic trade-offs EduMatcher makes
    - What ZeroMQ requires of a message — frames, encoding, topic filters
    - Why ZeroMQ has no broker, and what that means for reliability and operational
      complexity compared with broker-based systems (Kafka, RabbitMQ, NATS)
    - The full catalogue of messages used in EduMatcher, their fields, and which
      processes produce and consume each one



!!! info "Where the rest of this page comes from"
    Everything below the narrative sections — the topic index, the record types
    and one section per message — is **generated from `spec/messages/*.yaml`**
    by `pm-msgen generate`, and `pm-msgen check` fails in CI when the page and
    the spec disagree.

    This file, `000-preamble.md`, is the hand-written half: bus concepts,
    transports and the CALF protocol, none of which the spec can state. Edit it
    freely. To change anything about a *message*, edit its spec file.

## Background — Messages in a Bus System

### What is a message?

A function call passes data synchronously inside a process: the caller blocks
until the callee returns.  A **message** is an asynchronous unit of data sent
between processes.  The sender does not wait for a response; it hands the
message to the transport layer and moves on.

Messages carry three things:

1. **Identity** — what kind of event this is (the topic or message type)
2. **Payload** — the data describing the event
3. **Routing metadata** — information the transport needs to deliver it
   (addresses, topic filters, sequence numbers)

### How message formats are defined in real systems

In production systems there are three common approaches to defining what a
message looks like:

**Schema registries (Avro, Protobuf, Thrift)**
: Messages are defined in an Interface Definition Language (IDL) file.
  A code generator produces serialisers and deserialisers for every target
  language.  The registry enforces compatibility: a new field may be added
  but existing fields cannot be removed or re-typed without a version bump.
  Kafka and gRPC use this model.

**Canonical JSON/XML schemas (JSON Schema, OpenAPI, AsyncAPI)**
: Message shapes are described in a human-readable document (like AsyncAPI
  for event-driven systems).  Any process that speaks JSON can produce or
  consume a message without a code generator.  The schema document is the
  contract; violations surface only at runtime unless you add a validation
  library.

**Hardcoded structures**
: The simplest approach — message shape is implicit in the code that creates
  and reads it. No IDL, no registry, no generator. Fast to build, but schema
  drift is invisible until something breaks at runtime.

EduMatcher uses a small, repository-local **IDL and code-generation** workflow.
The YAML definitions in `spec/messages/*.yaml` are the canonical message
contracts. `pm-msgen generate` produces the Python bindings, applicable C
artifacts, and the generated sections of this reference; `pm-msgen check`
fails when any generated output diverges from its specification. Message
producers and consumers still exchange ordinary JSON over ZeroMQ, so the
generated bindings remain readable alongside the wire format they enforce.

### What ZeroMQ requires of a message

ZeroMQ does not impose a message format.  It sees messages as one or more
opaque **frames** — byte arrays that are sent and received atomically as a
group.  It is up to the application to define what those bytes mean.

Every EduMatcher message starts with these **two frames** (the main bus adds
a third, the envelope — see [Message structure](#message-structure); the
drop-copy socket sends the two alone):

```
frame[0]  →  topic string, UTF-8 encoded
             e.g.  b"order.ack.GW01"

frame[1]  →  JSON payload, UTF-8 encoded
             e.g.  b'{"order_id": "3f2a...", "accepted": true}'
```

`frame[0]` doubles as the **PUB/SUB filter key**.  A subscriber that
registers for prefix `"order.ack.GW01"` will receive only messages whose
first frame starts with that string — all other messages are dropped by the
ZeroMQ layer before the application even sees them.  This prefix-match filter
is evaluated in the kernel's socket buffer, not in Python, so it adds almost
no CPU overhead regardless of how many message types are on the bus.

### ZeroMQ without a broker

Most messaging systems interpose a **broker** between producers and consumers:

```
Producer ──▶  Broker  ──▶  Consumer
```

The broker buffers messages, persists them to disk, routes them to the right
queues, and handles consumer acknowledgements.  Examples: RabbitMQ, Apache
Kafka, NATS JetStream, AWS SQS.

ZeroMQ is **brokerless**.  Producers connect directly to consumers (or to the
engine in PUSH/PULL):

```
Gateway ──PUSH──▶  Engine ──PUB──▶  Subscriber A
                                ├──▶  Subscriber B
                                └──▶  Subscriber C
```

There is no third process in the middle.  The advantages and disadvantages
flow directly from that choice:

**Advantages of no broker**

| Advantage | Detail |
|-----------|--------|
| **Lower latency** | No extra network hop; messages go directly from sender to receiver |
| **Fewer moving parts** | No broker process to install, configure, monitor, or restart |
| **No single point of failure** | The engine is the bus; if the engine is up, the bus is up |
| **Simpler deployment** | `pip install pyzmq` is the entire installation |

**Disadvantages of no broker**

| Disadvantage | Detail |
|--------------|--------|
| **No persistence** | If a subscriber is down when a message is published, the message is gone forever |
| **No guaranteed delivery** | PUB/SUB drops messages to slow subscribers without warning |
| **No replay** | You cannot re-consume old messages; there is no commit log |
| **Tight coupling on addresses** | Producers must know the address of the engine; adding a new engine address requires reconfiguring all clients |
| **No backpressure** | A fast publisher can overwhelm a slow subscriber; the subscriber's receive buffer fills and messages are silently discarded |

For EduMatcher these trade-offs are acceptable: the system runs on
localhost, sessions last hours not days, and correctness over time is handled
by the GTC persistence layer rather than the message bus.  For a real exchange,
the audit trail would be written by a Kafka consumer (guaranteed delivery,
infinite replay), and the matching engine would use a persisted queue for order
intake.



## Message structure

Every inter-process communication in EduMatcher is a ZeroMQ multipart
message — an ordered list of byte-array frames sent and received atomically.
ZeroMQ (ZMQ) is a high-performance messaging library; the application, not
ZMQ, decides what the frames mean.

The first two frames are the message itself. Behind them rides one more
frame, the **envelope**: metadata *about* the message — delivery sequences and
a causal trace — rather than content of it, as ASCII fields separated by `|`:

| Frame | PUB (engine → subscribers) | PUSH (client → engine) |
|---|---|---|
| `frame[0]` | Topic string (UTF-8) — used for PUB/SUB prefix filtering | Topic string |
| `frame[1]` | JSON payload (UTF-8) | JSON payload |
| `frame[2]` | `seq`\|`eseq`\|`msg_id`\|`causation_id`\|`correlation_id` | `msg_id`\|`causation_id`\|`correlation_id` |

`seq` counts per topic, so a subscriber can detect a drop on the topics it
takes; `eseq` counts everything the socket published, so a subscriber that
takes every topic (pm-audit) can prove the whole stream complete. The causal
envelope is what lets `pm-audit-replay` (and `pm-audit-cli`'s
`[seq=… eseq=… msg=… cause=… chain=…]` log annotation) state *which submission
caused which fill*, rather than inferring it from timing. An empty field means
absent. `decode()` reads only `frame[0]` and `frame[1]`, so a subscriber that
needs only the message never parses the envelope. The envelope is not free on
the publishing side: stamping it costs about 4 µs per published message
(6.4 µs against 2.3 µs for a bare send, measured 2026-11), most of it the ULID
and the extra frame. The full wire layout, why it is a frame rather than
payload fields, and how to read it programmatically are
covered in the [architecture guide](../../architecture-and-development/part-1-architecture/020-guided-tour.md#message-format).

## Transport channels

| Channel | ZMQ pattern | Address | Direction |
|---|---|---|---|
| Order submission | PUSH → PULL | `tcp://127.0.0.1:5555` | Gateway → Engine |
| Event broadcast | PUB → SUB | `tcp://127.0.0.1:5556` | Engine → all subscribers |
| Drop copy | PUB → SUB | `tcp://127.0.0.1:5557` | Engine → drop-copy consumers |

The dedicated drop-copy channel is implemented in
`src/edumatcher/engine/drop_copy.py` and is documented in more detail on the
[Drop Copy](../part-3-session-behaviour/060-drop-copy.md) page.

```mermaid
flowchart LR
    GW["pm-alf-console"] -- "PUSH\n:5555" --> ENG["pm-engine"]
    SCH["pm-scheduler"] -- "PUSH\n:5555" --> ENG
    ADM["pm-admin"] -- "PUSH\n:5555" --> ENG
    ENG -- "PUB\n:5556" --> GW
    ENG -- "PUB\n:5556" --> VW["pm-viewer"]
    ENG -- "PUB\n:5556" --> ORD["pm-orders"]
    ENG -- "PUB\n:5556" --> CLR["pm-clearing"]
    ENG -- "PUB\n:5556" --> STS["pm-stats"]
    ENG -- "PUB\n:5556" --> AUD["pm-audit"]
    ENG -. "PUB\n:5557" .-> DC["Drop-copy\nconsumers"]
```

### `system.gateway_connect`

**Motivation:** Enables explicit control/state synchronization so clients do not depend on timing of unsolicited events.
**Published by:** Requesting client process (for example pm-alf-console, pm-admin, pm-viewer, pm-stats, bots, or API gateway) via PUSH :5555

Sent by an ALF gateway at startup to authenticate its gateway ID against
`engine_config.yaml`.

```mermaid
sequenceDiagram
    participant GW as pm-alf-console
    participant ENG as pm-engine

    GW->>ENG: system.gateway_connect\n{gateway_id: "TRADER01"} (PUSH :5555)
    alt ID is in participants
        ENG-->>GW: system.gateway_auth.TRADER01\n{accepted: true, description: "..."} (PUB :5556)
        Note over GW: Enters command loop
    else ID not configured
        ENG-->>GW: system.gateway_auth.TRADER01\n{accepted: false, reason: "Gateway not configured: TRADER01"}
        Note over GW: Exits
    end
```

| Field | Type | Description |
|---|---|---|
| `gateway_id` | string | Gateway identifier being requested (e.g. `TRADER01`) |

**Reply:** `system.gateway_auth.{GW_ID}`

| Field | Type | Description |
|---|---|---|
| `gateway_id` | string | Gateway identifier |
| `accepted` | boolean | `true` if ID is configured in `participants` |
| `reason` | string | Rejection reason when `accepted=false` |
| `description` | string | Optional configured description for the gateway |

When `accepted=false`, the gateway must terminate and MUST NOT submit orders.

Only one process may hold a given ID at a time. A connect for an ID that is
already connected is refused with
`reason: "Gateway already connected: TRADER01"`, and the process that was
refused must not send `system.gateway_disconnect` for it, since that would
tear down the live session.

### `system.gateway_heartbeat`

**Motivation:** Frees a participant ID whose process died without sending `system.gateway_disconnect`.
**Published by:** Every process that holds an ID (`pm-admin`, `pm-alf-console`, `pm-alf-gwy`, `pm-balf-gwy`, `pm-api-gwy`, `pm-mm-bot`) via PUSH :5555

Sent every 60 seconds (`GATEWAY_HEARTBEAT_INTERVAL_SEC`) by bots and
gateways, and every 5 seconds (`INTERACTIVE_HEARTBEAT_INTERVAL_SEC`) by the
interactive consoles `pm-alf-console` and `pm-admin`, so a closed console window
frees its ID within seconds; the first beat follows immediately after the
connect is accepted. It is one-way: the engine does not
reply. The payload carries the sender's own `interval_sec`, so the engine needs
no per-client setting. After **3 consecutive missed beats** the engine
disconnects the session exactly as if `system.gateway_disconnect` had arrived,
applying the participant's `disconnect_behaviour` and publishing
`system.gateway_bye.{GW_ID}` with `reason: "heartbeat_timeout"`.

The clock starts when the connect is accepted, at the default 60-second
interval until the first beat carries the sender's own, so a session that never
sends a heartbeat is timed out after three minutes. A heartbeat for an ID that
is not connected is ignored. Heartbeats are not re-published on the audit feed.

| Field | Type | Description |
|---|---|---|
| `gateway_id` | string | The connected participant ID |
| `interval_sec` | integer | Seconds between this sender's beats (1 to 3600) |



### `order.new`

**Motivation:** Keeps order/quote lifecycle state synchronized between the initiating client and all interested subscribers.
**Published by:** Requesting client process (for example pm-alf-console, pm-admin, pm-viewer, pm-stats, bots, or API gateway) via PUSH :5555

Sent by a gateway to submit a new order for matching.

| Field | Type | Description |
|---|---|---|
| `id` | string (UUID) | Unique order identifier |
| `symbol` | string | Instrument ticker, e.g. `MSFT` |
| `side` | `"BUY"` \| `"SELL"` | Order side |
| `order_type` | string | `MARKET`, `LIMIT`, `STOP`, `STOP_LIMIT`, `FOK`, `ICEBERG`, `IOC`, `TRAILING_STOP` |
| `tif` | `"DAY"` \| `"GTC"` \| `"ATO"` \| `"ATC"` | Time-in-force. `FOK`/`IOC` are `order_type` values, not `tif` values — there is no `FOK` time-in-force |
| `quantity` | integer | Total order quantity |
| `remaining_qty` | integer | Unfilled quantity (equals `quantity` on submission) |
| `gateway_id` | string | Originating gateway identifier, e.g. `TRADER01` |
| `ts_ns` | integer | Client-supplied submission time, Unix epoch **nanoseconds**. **Not** what the book uses for time priority — see `arrival_seq` — so a back-dated value cannot jump the queue |
| `arrival_seq` | integer \| absent | Engine-assigned monotonic arrival sequence, and the actual time-priority key. `0` on submission, meaning unassigned |
| `status` | string | Initial status, always `"NEW"` |
| `price_ticks` | integer (ticks) \| null | Limit price **in ticks** (LIMIT, STOP_LIMIT, FOK, IOC, ICEBERG); `null` for MARKET, STOP and TRAILING_STOP, which have none |
| `stop_price_ticks` | integer (ticks) \| null | Trigger price **in ticks** (STOP, STOP_LIMIT, TRAILING_STOP) |
| `visible_qty` | integer \| null | Peak size for ICEBERG orders |
| `displayed_qty` | integer \| null | Current visible slice (ICEBERG) |
| `trail_offset_ticks` | integer (ticks) \| null | Distance **in ticks** to trail the market price (`TRAILING_STOP`) |
| `smp_action` | string \| null | Self-match prevention: `NONE`, `CANCEL_AGGRESSOR`, `CANCEL_RESTING`, `CANCEL_BOTH`. `null` when the client omitted `SMP=`, in which case the engine resolves it to the gateway's configured `participants[].smp_action` default (else `"NONE"`) before the order reaches the book — see [Configuration — Participant Fields](../../operator-setup/part-2-configure/010-the-configuration-workflow.md#participant-fields) |
| `client_tag` | string \| absent | Optional client-supplied tag echoed back on every lifecycle event for this order (ack, fill, cancelled, expired). When present, subscribers can map events back to their submission without a FIFO scheme. |
| `request_tag` | string \| absent | Optional amend/cancel request tag echoed on the resulting `order.amended`, `order.cancelled`, or rejected `order.ack`. Unlike `client_tag`, it identifies one request against an order, not the order itself. |
| `oco_group_id` | string \| null | Set once this order is linked into an OCO pair via `order.oco`; `null` on a plain submission |
| `combo_parent_id` | string \| null | Parent `ComboOrder.id` when this order is a combo child leg; `null` for a standalone order |
| `leg_index` | integer \| null | 0-based position within the parent combo's leg list; `null` for a standalone order |
| `origin` | `"ORDER"` \| `"QUOTE"` \| `"IMPLIED"` | How this order entered the book: a direct order submission, a market-maker quote leg, or an engine-implied order |
| `quote_id` | string \| null | Set when `origin` is `"QUOTE"`, echoing the originating `quote.new`'s identifier; `null` otherwise |

> [!NOTE]
> Prices on `order.new` and `quote.new` are **integer ticks**, not display
> money: 1 tick is `10^-tick_decimals` for the instrument. The replies are the
> other way round — `order.ack.price`, `order.fill.fill_price` and
> `order.amended.price` are display floats — which is why every message field
> carries a `unit:` declaration in `spec/messages/`, and why the generated
> tables below are authoritative when this narrative and the spec disagree.

**Valid field combinations by order type:**

| `order_type` | `price_ticks` | `stop_price_ticks` | `visible_qty` | `trail_offset_ticks` | Notes |
|---|---|---|---|---|---|
| `MARKET` | — | — | — | — | Fills at best available; rejected if symbol halted |
| `LIMIT` | Required | — | — | — | Rests if no match; subject to collar check |
| `STOP` | — | Required | — | — | Triggers a market order when stop price touched |
| `STOP_LIMIT` | Required | Required | — | — | Triggers a limit order when stop price touched |
| `FOK` | Required | — | — | — | Fill fully immediately or cancel entirely |
| `IOC` | Required | — | — | — | Fill as much as possible immediately, cancel remainder |
| `ICEBERG` | Required | — | Required | — | Shows only `visible_qty`; replenishes from hidden reserve |
| `TRAILING_STOP` | — | Optional | — | Required | Stop price follows the last trade price by `trail_offset_ticks`; without `stop_price_ticks` it starts from the last trade |



### `order.cancel`

**Motivation:** Keeps order/quote lifecycle state synchronized between the initiating client and all interested subscribers.
**Published by:** Requesting client process (for example pm-alf-console, pm-admin, pm-viewer, pm-stats, bots, or API gateway) via PUSH :5555

Sent by a gateway to cancel a resting order.

| Field | Type | Description |
|---|---|---|
| `order_id` | string (UUID) | ID of the order to cancel |
| `gateway_id` | string | Gateway that owns the order |



### `order.amend`

**Motivation:** Keeps order/quote lifecycle state synchronized between the initiating client and all interested subscribers.
**Published by:** Requesting client process (for example pm-alf-console, pm-admin, pm-viewer, pm-stats, bots, or API gateway) via PUSH :5555

Sent by a gateway to amend the price and/or quantity of a resting order.

| Field | Type | Description |
|---|---|---|
| `order_id` | string (UUID) | ID of the order to amend |
| `gateway_id` | string | Gateway that owns the order |
| `price` | float \| absent | New limit price (omit to keep current) |
| `qty` | integer \| absent | New total quantity (omit to keep current) |

At least one of `price` or `qty` must be present.

**Priority rules:**

- Quantity decrease only → priority **preserved** (`arrival_seq` unchanged)
- Price change or quantity increase → priority **lost** (new `arrival_seq` assigned)

Priority is keyed on `arrival_seq`, the engine-assigned monotonic counter —
**not** on the order's client-supplied `ts_ns` field (see the `ts_ns`
and `arrival_seq` rows under [`order.new`](#ordernew) above). The `ts_ns`
field is never used by the book to determine queue position.

**Reply:** `order.amended.{GW_ID}` on success, or `order.ack.{GW_ID}` with `accepted=false` on rejection.



### `quote.new`

**Motivation:** Keeps order/quote lifecycle state synchronized between the initiating client and all interested subscribers.
**Published by:** Requesting client process (for example pm-alf-console, pm-admin, pm-viewer, pm-stats, bots, or API gateway) via PUSH :5555

Sent by a market-maker gateway to submit or replace a two-sided quote.
Role requirements and MM obligation controls are documented in
[Configuration - Role Privileges](../../operator-setup/part-2-configure/010-the-configuration-workflow.md#role-privileges).

| Field | Type | Description |
|---|---|---|
| `gateway_id` | string | Originating gateway identifier |
| `symbol` | string | Instrument ticker |
| `quote_id` | string \| absent | Optional client-provided quote label |
| `tick_decimals` | integer | Decimal scale for `bid_price_ticks`/`ask_price_ticks`; 1 tick = `10^-tick_decimals` |
| `bid_price_ticks` | integer (ticks) | Bid price **in ticks** |
| `bid_qty` | integer | Bid quantity |
| `ask_price_ticks` | integer (ticks) | Ask price **in ticks** |
| `ask_qty` | integer | Ask quantity |
| `tif` | string | Quote leg time-in-force — same four values as `order.new.tif` (`DAY`, `GTC`, `ATO`, `ATC`); defaults to `DAY` |

Replies:

- `quote.ack.{GW_ID}`
- `quote.status.{GW_ID}`

### `quote.ack.{GW_ID}`

**Motivation:** Keeps order/quote lifecycle state synchronized between the initiating client and all interested subscribers.
**Published by:** pm-engine via PUB :5556

Acknowledgement of a `quote.new` submission.

| Field | Type | Description |
|---|---|---|
| `quote_id` | string | Client-provided quote label (echoed from request) |
| `accepted` | boolean | `true` = accepted; `false` = rejected |
| `reason` | string | Rejection reason (empty string when accepted) |
| `bid_order_id` | string (UUID) | Order ID of the bid leg *(present when accepted)* |
| `ask_order_id` | string (UUID) | Order ID of the ask leg *(present when accepted)* |

### `quote.status.{GW_ID}`

**Motivation:** Keeps order/quote lifecycle state synchronized between the initiating client and all interested subscribers.
**Published by:** pm-engine via PUB :5556

Published when the quote's lifecycle state changes (e.g. a fill inactivates the quote or a cancel removes it).

| Field | Type | Description |
|---|---|---|
| `quote_id` | string | Client-provided quote label |
| `status` | string | New quote state (see values below) |
| `reason` | string | Additional context (e.g. halt reason); empty when not applicable |

**Status values:**

| Value | Meaning |
|---|---|
| `ACTIVE` | Quote successfully placed on the book (both legs resting) |
| `INACTIVE_BID_FILLED` | Bid leg filled; ask leg auto-cancelled |
| `INACTIVE_ASK_FILLED` | Ask leg filled; bid leg auto-cancelled |
| `CANCELLED` | Quote removed (explicit cancel, replacement by a new quote, kill switch, halt, disconnect, or expiry at the close) |

### `quote.cancel`

**Motivation:** Keeps order/quote lifecycle state synchronized between the initiating client and all interested subscribers.
**Published by:** Requesting client process (for example pm-alf-console, pm-admin, pm-viewer, pm-stats, bots, or API gateway) via PUSH :5555

Cancel the active quote for one symbol.

| Field | Type | Description |
|---|---|---|
| `gateway_id` | string | Gateway identifier |
| `symbol` | string | Instrument ticker |



## CALF TCP protocol (`pm-md-gwy`)

`pm-md-gwy` bridges the internal ZMQ bus documented above to a separate,
external-facing protocol: a newline-delimited UTF-8 text feed on TCP port
`5570` (`MSGTYPE|KEY=VALUE|KEY=VALUE\n` lines), independent of ZMQ topics and
payload shapes. It is not just a passthrough of the messages above — it
normalises, re-sequences, and reshapes them into CALF's own message types.

| Channel | Message type | Wildcard (`SYM=*`) | Baseline `SNAP`? | Carries |
|---|---|---|---|---|
| `TOP` | `MD` | Yes | Yes | Best bid/ask/last |
| `TRADE` | `TRADE` | Yes | No | Individual trade prints |
| `STATE` | `STATE` | Yes | Yes | Session/symbol state transitions |
| `INDEX` | `IDX` | No | Yes | Index level updates |
| `DEPTH` | `DEPTH` | No | Yes | Aggregated multi-level order book (Level 2) |
| `AUCTION` | `AUCTION` | Yes | No | Auction uncross result (equilibrium price/qty, imbalance) |
| `CB` | `CB` | No | Yes | Circuit-breaker halt/resume detail beyond `STATE`'s coarse transition |

Client requests are `HELLO` (authenticate), `SUB`/`UNSUB` (subscribe/cancel),
`RESUME` (replay one stream from a known sequence — repeatable, one per
stream), `SYMBOLS` (ask which instruments exist), `PING`, and `EXIT`. Gateway replies include `WELCOME`, a baseline
`SNAP` per new stream on the five channels that have one, the seven message
types above, periodic `HB` heartbeats, and `ERR` on protocol/subscription
violations.

Four behaviours are easy to get wrong from the table alone:

- **`MD` is a delta, and an empty value is meaningful.** Only changed fields
  are sent; an omitted field means *unchanged*. An explicitly empty `BID=` or
  `ASK=` means that book side is now **empty** and the client must discard the
  price rather than keep the last one it saw.
- **`RESUME` is per stream.** `LASTSEQ` describes one `(CH, SYM)` position, so
  a reconnecting client sends one `RESUME` per stream it was following. It is
  not a flag on `HELLO`.
- **Ask for the symbol universe; do not wait for it.** `WELCOME|SYMBOLS=` is
  optional and omitted entirely by a gateway started without a readable engine
  config. Send `SYMBOLS` after the handshake, and read its `COUNT` — an empty
  universe omits the list rather than sending it empty.
- **Read `REF=` before you format a price.** It carries each symbol's display
  precision as `SYM:DEC` tuples, on both `WELCOME` and the `SYMBOLS` reply, and
  is the only route a market data client has to that value. A gateway that
  predates the field omits it entirely, in which case assume `2` decimals —
  knowingly, because getting this wrong rounds every price the client shows.

The full protocol — every field table, the `WELCOME`/`SNAP` handshake,
sequence-gap detection and `RESUME` recovery, subscription limits, and the
complete error-code table — is maintained in one place to avoid drift:
[Market Data Feed (CALF)](../../operator-gateways-and-recovery/part-1-gateways/030-calf-gateway.md), with the normative
wire-format specification in the
[CALF Protocol Reference](../part-2-specifications/030-calf.md).


## See also

**In this book:**

- [Drop Copy](../part-3-session-behaviour/060-drop-copy.md) — the separate :5557 socket for fill-only event feeds
- [CALF TCP Protocol](#calf-tcp-protocol-pm-md-gwy) — external market-data feed message types

**Participant Guide:**

- [The Trader Console](../../participant-guide/part-2-orders/010-the-trader-console.md) — how participants receive fill, book, and risk events

**Operator's Guide:**

- [The Admin Console and Exchange Commands](../../operator-setup/part-3-run/020-admin-console-and-commands.md) — `ExchangeCommandClient` methods and their underlying message topics
- [Risk Controls](../../operator-market/part-1-open-the-market/040-risk-controls.md) — `risk.*` message payloads in detail

**Reference Manual:**

- [Processes, Environment, and Ports](../../reference-manual/part-1-command-line/010-processes-environment-and-ports.md) — which process subscribes to which topic prefix

## Topic index

Every topic in the system, and which process puts it on the wire.

| Topic | Family | Published by |
|---|---|---|
| `admin.action.{gateway_id}` | `admin` | `engine` |
| `auction.indicative.{symbol}` | `auction` | `engine` |
| `auction.result.{symbol}` | `auction` | `engine` |
| `book.snapshot_request` | `book` | `stats`, `gateway`, `index` |
| `book.{symbol}` | `book` | `engine` |
| `circuit_breaker.extend.{symbol}` | `circuit_breaker` | `engine` |
| `circuit_breaker.halt.{symbol}` | `circuit_breaker` | `engine` |
| `circuit_breaker.resume.{symbol}` | `circuit_breaker` | `engine` |
| `combo.ack.{gateway_id}` | `structure` | `engine` |
| `combo.cancel_ack.{gateway_id}` | `structure` | `engine` |
| `combo.status.{gateway_id}` | `structure` | `engine` |
| `depth.{symbol}` | `book` | `engine` |
| `drop_copy.event.{gateway_id}` | `drop_copy` | `engine` |
| `drop_copy.replay.{recipient_id}` | `drop_copy` | `engine` |
| `engine.trace.{symbol}` | `order` | `engine` |
| `execution_report (no bus topic)` | `order` | `gateway` |
| `health.beacon` | `health` | `health_reporter` |
| `health.event` | `health` | `monitor` |
| `health.snapshot` | `health` | `monitor` |
| `index.constituent_change` | `index` | `admin` |
| `index.constituent_change_ack.{gateway_id}` | `index` | `index` |
| `index.corp_action` | `index` | `admin` |
| `index.corp_action_ack.{gateway_id}` | `index` | `index` |
| `index.error.{gateway_id}` | `index` | `index` |
| `index.history.{gateway_id}` | `index` | `index` |
| `index.history_request` | `index` | `admin`, `api_gateway`, `gateway` |
| `index.rebalance` | `index` | `api_gateway` |
| `index.rebalance_ack.{gateway_id}` | `index` | `index` |
| `index.update` | `index` | `index` |
| `log.backfill.{sub_id}` | `log` | `log_server` |
| `log.backfill_request` | `log` | `log_client` |
| `log.error.{sub_id}` | `log` | `log_server` |
| `log.event.{sub_id}` | `log` | `log_server` |
| `log.lease_expired.{sub_id}` | `log` | `log_server` |
| `log.notify.{sub_id}` | `log` | `log_server` |
| `log.renew` | `log` | `log_client` |
| `log.renew_ack.{sub_id}` | `log` | `log_server` |
| `log.server_state` | `log` | `log_server` |
| `log.status.{sub_id}` | `log` | `log_server` |
| `log.status_request` | `log` | `log_client` |
| `log.subscribe` | `log` | `log_client` |
| `log.subscribe_ack.{sub_id}` | `log` | `log_server` |
| `log.unsubscribe` | `log` | `log_client` |
| `log.unsubscribe_ack.{sub_id}` | `log` | `log_server` |
| `news.event` | `news` | `market_sim` |
| `oco.ack.{gateway_id}` | `structure` | `engine` |
| `oco.cancel_ack.{gateway_id}` | `structure` | `engine` |
| `oco.cancelled.{gateway_id}` | `structure` | `engine` |
| `order.ack.{gateway_id}` | `order` | `engine` |
| `order.amend` | `order` | `gateway` |
| `order.amended.{gateway_id}` | `order` | `engine` |
| `order.cancel` | `order` | `gateway` |
| `order.cancelled.{gateway_id}` | `order` | `engine` |
| `order.combo` | `order` | `gateway` |
| `order.combo_cancel` | `order` | `gateway` |
| `order.expired.{gateway_id}` | `order` | `engine` |
| `order.fill.{gateway_id}` | `order` | `engine` |
| `order.new` | `order` | `gateway` |
| `order.oco` | `order` | `gateway` |
| `order.oco_cancel` | `order` | `gateway` |
| `order.orders.{gateway_id}` | `order` | `engine` |
| `order.orders_request` | `order` | `admin`, `api_gateway`, `gateway` |
| `order.price_level_orders.{gateway_id}` | `order` | `engine` |
| `order.price_level_orders_request` | `order` | `admin` |
| `order.triggered.{gateway_id}` | `order` | `engine` |
| `quote.ack.{gateway_id}` | `quote` | `engine` |
| `quote.cancel` | `quote` | `admin`, `api_gateway`, `gateway` |
| `quote.cancel_ack.{gateway_id}` | `quote` | `engine` |
| `quote.new` | `quote` | `gateway` |
| `quote.status.{gateway_id}` | `quote` | `engine` |
| `risk.band.{symbol}` | `risk` | `engine` |
| `risk.cancel_symbol` | `risk` | `admin`, `api_gateway` |
| `risk.cancel_symbol_ack.{gateway_id}` | `risk` | `engine` |
| `risk.circuit_breaker_halt_all` | `risk` | `admin` |
| `risk.circuit_breaker_halt_all_ack.{gateway_id}` | `risk` | `engine` |
| `risk.circuit_breaker_resume_all` | `risk` | `admin` |
| `risk.circuit_breaker_resume_all_ack.{gateway_id}` | `risk` | `engine` |
| `risk.force_uncross` | `risk` | `admin` |
| `risk.force_uncross_ack.{gateway_id}` | `risk` | `engine` |
| `risk.gateway_kick` | `risk` | `admin`, `api_gateway` |
| `risk.gateway_kick_ack.{gateway_id}` | `risk` | `engine` |
| `risk.kill_switch` | `risk` | `admin`, `api_gateway`, `gateway` |
| `risk.kill_switch_ack.{gateway_id}` | `risk` | `engine` |
| `risk.kill_switch_gateway` | `risk` | `api_gateway` |
| `risk.kill_switch_gateway_ack.{gateway_id}` | `risk` | `engine` |
| `risk.kill_switch_global` | `risk` | `api_gateway` |
| `risk.kill_switch_global_ack.{gateway_id}` | `risk` | `engine` |
| `risk.symbol_halt` | `risk` | `admin`, `api_gateway` |
| `risk.symbol_halt_ack.{gateway_id}` | `risk` | `engine` |
| `risk.symbol_resume` | `risk` | `admin`, `api_gateway` |
| `risk.symbol_resume_ack.{gateway_id}` | `risk` | `engine` |
| `session.next` | `session` | `scheduler` |
| `session.state` | `session` | `engine` |
| `session.transition` | `session` | `scheduler` |
| `session.transition_ack.{gateway_id}` | `session` | `engine` |
| `sim.command` | `sim` | `admin` |
| `sim.command_ack.{gateway_id}` | `sim` | `market_sim` |
| `sim.state` | `sim` | `market_sim` |
| `sim.value` | `sim` | `market_sim` |
| `stop_triggered (no bus topic)` | `order` | `gateway` |
| `system.book_checkpoint.{symbol}` | `system` | `engine` |
| `system.diagnostic` | `system` | `engine` |
| `system.eod` | `system` | `engine` |
| `system.gateway_auth.{gateway_id}` | `system` | `engine` |
| `system.gateway_bye.{gateway_id}` | `system` | `engine` |
| `system.gateway_connect` | `system` | `admin`, `api_gateway`, `gateway` |
| `system.gateway_disconnect` | `system` | `admin`, `api_gateway`, `gateway` |
| `system.gateway_heartbeat` | `system` | `api_gateway`, `gateway` |
| `system.gateway_reject` | `system` | `api_gateway`, `gateway` |
| `system.gateways.{gateway_id}` | `system` | `engine` |
| `system.gateways_request` | `system` | `admin`, `api_gateway` |
| `system.halt_status.{gateway_id}` | `system` | `engine` |
| `system.halt_status_request` | `system` | `api_gateway` |
| `system.position_request` | `system` | `gateway` |
| `system.position_snapshot.{gateway_id}` | `system` | `engine` |
| `system.quote_bootstrap.{gateway_id}` | `system` | `engine` |
| `system.quote_bootstrap_request` | `system` | `admin`, `api_gateway`, `gateway` |
| `system.quote_legs.{gateway_id}` | `system` | `engine` |
| `system.quote_legs_request` | `system` | `api_gateway`, `gateway` |
| `system.quote_seed_skipped` | `system` | `engine` |
| `system.recovery_item` | `system` | `engine` |
| `system.reference.{gateway_id}` | `system` | `engine` |
| `system.reference_reload` | `system` | `api_gateway` |
| `system.reference_reload_ack.{gateway_id}` | `system` | `engine` |
| `system.reference_request` | `system` | `api_gateway` |
| `system.risk_state.{gateway_id}` | `system` | `engine` |
| `system.risk_state_request` | `system` | `api_gateway` |
| `system.session_schedule.{gateway_id}` | `system` | `engine` |
| `system.session_schedule_request` | `system` | `admin`, `api_gateway` |
| `system.session_state_request` | `system` | `admin`, `api_gateway`, `gateway`, `scheduler` |
| `system.session_status.{gateway_id}` | `system` | `engine` |
| `system.startup` | `system` | `engine` |
| `system.startup_recovery` | `system` | `engine` |
| `system.symbols.{gateway_id}` | `system` | `engine` |
| `system.symbols_request` | `system` | `admin`, `api_gateway`, `gateway`, `stats` |
| `system.volume.{gateway_id}` | `system` | `engine` |
| `system.volume_request` | `system` | `admin` |
| `trade.executed` | `trade` | `engine` |

## Family `admin`

### Record types

#### `AdminActionScope`

What one admin command acted on, and what it did. Every field is optional because every action uses a different subset -- see the family header on why that is a stated limitation rather than a variant type. The name is inherited from the wire key rather than chosen: three of the seven fields are outcome counts rather than scope, which makes "AdminActionScope" a slightly generous reading of its own contents. It was kept because renaming the key is a wire change for every `/admin/monitor` client and buys nothing a reader can use.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `symbol` | `string` | omitted when unset | max_len 16 | The instrument, when the command named one. `kill_switch.self` used to emit this as an explicit `null` when unscoped while its siblings omitted the key -- two spellings of one absence, and this is now the second. |
| `target_gateway_id` | `string` | omitted when unset | max_len 32 | The participant acted upon, for `kill_switch.gateway` and `gateway.kick`. |
| `quotes_only` | `bool` | omitted when unset | — | For `kill_switch.gateway`: only the target's quotes were cancelled. |
| `level` | `string` | omitted when unset | max_len 32 | The circuit-breaker rung, for `circuit_breaker.trigger`. Not an enum: the ladder is per-symbol configuration, so the value set differs per deployment. Bounded to match `circuit_breaker.halt.level`, which carries the same name onward. |
| `note` | `string` | omitted when empty | max_len 256 | The operator's free-text reason, when one was supplied. Regime 4 to match `risk.kill_switch`'s own `note`, which is where this value arrives from -- a field that omits on one message and emits `""` on the next would be two answers to one question. |
| `cancelled_orders` | `int` | omitted when unset | ge 0, unit `dimensionless` | Outcome, on accepted kill-switch actions only. |
| `cancelled_order_ids` | list of `string` | omitted when empty | — | AR-0.5: the order ids counted in cancelled_orders, mirroring risk.kill_switch_ack (and friends) — see risk.yaml for why this is the right key even for the quote-cancellation counterpart below. |
| `cancelled_quotes` | `int` | omitted when unset | ge 0, unit `dimensionless` | Outcome, on accepted kill-switch actions only. |
| `cancelled_quote_order_ids` | list of `string` | omitted when empty | — | AR-0.5: the order ids counted in cancelled_quotes. |
| `affected_gateways` | `int` | omitted when unset | ge 0, unit `dimensionless` | Outcome, on an accepted `kill_switch.global` only. |
| `affected_gateway_ids` | list of `string` | omitted when empty | — | AR-0.5: the gateway ids counted in affected_gateways. |

### `admin.action.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to the admin monitor: one admin-gated command ran, who ran it, what it acted on, and whether it was accepted.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 | The ADMIN caller. Topic-only; the body says the same thing as `initiator_gateway_id`. |
| `command_id` | `string` | required | max_len 64 |  |
| `initiator_gateway_id` | `string` | required | max_len 32 |  |
| `action` | enum: `kill_switch.self`, `kill_switch.gateway`, `kill_switch.global`, `kill_switch.symbol`, `circuit_breaker.trigger`, `circuit_breaker.resume`, `auction.reopen`, `gateway.kick` | required | — | Which command ran. The eight the engine publishes, enumerated rather than left a free string: a ninth admin command that forgets to declare itself here fails loudly at its first invocation, which is better than appearing in the monitor as a value no client renders. The values look like topics and are not: `circuit_breaker.trigger` is the action behind `risk.symbol_halt`, and there is no `circuit_breaker.trigger` topic anywhere. `auction.reopen` is the action behind `risk.force_uncross`, `gateway.kick` the one behind `risk.gateway_kick`. |
| `scope` | [`AdminActionScope`](#adminactionscope) | required | — |  |
| `accepted` | `bool` | required | — |  |
| `reason` | `string` | defaults to `''` | max_len 512 | Why it was rejected; "" on an accepted action. |

!!! note

    This is the one topic in the system addressed to a gateway that is **not** for that gateway.

    The suffix names the ADMIN caller so a monitor can filter by operator, but the event must never reach that caller's own private trading stream -- `EngineClient._handle_event` checks the prefix before the private/market-data split for exactly that reason, and `ADMIN_ACTION_PREFIX` is deliberately absent from `PRIVATE_PREFIXES`.

    `initiator_gateway_id` repeats the topic suffix in the body.

    That is redundant on the live wire and load-bearing off it: an event stored, forwarded or rendered without its topic still says who ran the command.

    Publishing is a no-op without a `command_id` — with nothing to correlate against, a monitor record is an entry no client can tie to a request.

**See also:** `risk.kill_switch`, `risk.symbol_halt`, `circuit_breaker.halt.{SYMBOL}`

## Family `auction`

### `auction.indicative.{symbol}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to all: where one symbol would uncross if the call phase ended now. Published repeatedly while an opening or closing auction collects orders.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `symbol` | `string` | required | max_len 16 |  |
| `phase` | enum: `OPENING_AUCTION`, `CLOSING_AUCTION` | required | — | Which call phase is running. These are the only two states `models/session.py::is_auction_phase` admits, and the producer returns early for every other one. |
| `eq_price` | `float` | `null` when unset | gt 0, unit `display_price` | Indicative equilibrium price, or null if the book would not cross. |
| `eq_qty` | `int` | required | ge 0, unit `shares` | Quantity that would execute. Zero is a true reading and is always emitted, unlike `eq_price`, which has no zero. |
| `imbalance_side` | enum: `BUY`, `SELL` | omitted when unset | — | Which side would be left unfilled. Absent when the book is balanced at the indicative price. |
| `imbalance_qty` | `int` | required | ge 0, unit `shares` | Surplus on `imbalance_side`; zero when balanced. |
| `tick_decimals` | `int` | omitted when unset | ge 0, le 9, unit `dimensionless` | Decimal scale of the `*_ticks` prices in this message (1 tick = 10^-tick_decimals) -- the symbol's. Every message that carries a tick price carries its scale, so a reader of one line can turn it into money without guessing. |
| `eq_price_ticks` | `ticks` | omitted when unset | unit `ticks` | `eq_price` in engine ticks. Canonical; the float beside it is for display. Scale: the symbol's tick_decimals. |

!!! note

    The difference from `auction.result` is tense.

    That one reports what happened; this one reports what would happen if the phase ended now, and a client must not mistake the second for the first -- which is why `md_gateway` projects it to a CALF `INDIC` rather than an `AUCTION`.

    `eq_price` is null when the book would not cross at all.

    That is a real and informative state during a call phase -- nothing would trade yet -- and is not the same as a price of zero, so it is a null rather than an omission.

    Field names are shared with `circuit_breaker.extend`'s indicative deliberately.

    A reopening auction and a scheduled one are the same mechanism, and a client that learned to read one should not have to learn the other.

**See also:** `auction.result.{SYMBOL}`, `circuit_breaker.extend.{SYMBOL}`

### `auction.result.{symbol}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to all: one symbol's uncross has completed. Published for every uncross, including the ones that printed nothing.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `symbol` | `string` | required | max_len 16 |  |
| `eq_price` | `float` | `null` when unset | gt 0, unit `display_price` | Uncross price, or null when there was no crossable interest. |
| `eq_qty` | `int` | required | ge 0, unit `shares` | Quantity executed; zero when nothing crossed. |
| `trades_count` | `int` | required | ge 0, unit `dimensionless` | How many trades the uncross printed. |
| `imbalance_side` | enum: `BUY`, `SELL` | omitted when unset | — | Which side was left unfilled. Absent when the book was balanced at the uncross price. |
| `imbalance_qty` | `int` | required | ge 0, unit `shares` | Surplus on `imbalance_side`; zero when balanced. |
| `reason` | enum: `SCHEDULED`, `REOPEN`, `RECOVERY`, `BACKSTOP`, `ADMIN_MANUAL` | required | — | Which of the five uncross paths produced this event. |
| `tick_decimals` | `int` | omitted when unset | ge 0, le 9, unit `dimensionless` | Decimal scale of the `*_ticks` prices in this message (1 tick = 10^-tick_decimals) -- the symbol's. Every message that carries a tick price carries its scale, so a reader of one line can turn it into money without guessing. |
| `eq_price_ticks` | `ticks` | omitted when unset | unit `ticks` | `eq_price` in engine ticks. Canonical; the float beside it is for display. Scale: the symbol's tick_decimals. |
| `auction_id` | `string` | omitted when unset | max_len 32 | This uncross, `AUC-<run_seq>-<n>`: every print it made carries it as `trade.executed.auction_id`. |

!!! note

    `reason` says which uncross this was, because the five are otherwise indistinguishable to a consumer and a client cannot tell a circuit breaker reopening from the closing one: SCHEDULED - leaving an auction or other non-matching session phase REOPEN - a halted symbol reopening at the end of its halt RECOVERY - restored GTC orders uncrossed at engine startup BACKSTOP - the closing backstop forcing a still-halted symbol to reopen, printing at the corridor boundary rather than at the outlying equilibrium ADMIN_MANUAL - an operator force-uncrossed one symbol via `pm-admin-cli reopen`, optionally asserting the print price when no natural equilibrium exists There is no persistent state to snapshot here, unlike TOP or DEPTH: every event is forwarded as its own independent CALF event.

**See also:** `auction.indicative.{SYMBOL}`, `trade.executed`

## Family `book`

### Record types

#### `BookLevel`

One aggregated price level. Iceberg orders contribute only their displayed quantity, so `qty` is what a viewer should show rather than what is actually resting.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `price` | `float` | required | unit `display_price` |  |
| `qty` | `int` | required | unit `shares` | Aggregate visible size at this level. |
| `count` | `int` | required | unit `dimensionless` | How many orders make up the level. |

#### `RecentTrade`

One entry of the book's trade tape. A trimmed view of the public trade.executed print - the last five, carried with the snapshot so a viewer that has just subscribed has some history to draw.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `id` | `string` | required | max_len 64 |  |
| `symbol` | `string` | required | max_len 16 |  |
| `buy_order_id` | `string` | required | max_len 64 |  |
| `sell_order_id` | `string` | required | max_len 64 |  |
| `buy_gateway_id` | `string` | required | max_len 32 |  |
| `sell_gateway_id` | `string` | required | max_len 32 |  |
| `price` | `float` | required | unit `display_price` |  |
| `quantity` | `int` | required | unit `shares` |  |
| `ts_ns` | `int` | required | ge 0, unit `epoch_nanos` | Epoch nanoseconds, carried through unscaled -- identical to the trade.executed print this row mirrors. |

### `book.{symbol}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Broadcast an aggregated view of one instrument's order book, on a timer. What every viewer and terminal renders.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `symbol` | `string` | required | max_len 16 |  |
| `tick_decimals` | `int` | required | unit `dimensionless` | The tick scale the display prices here were produced at. Subscribers that store prices exactly need it to convert back to integer ticks; without it they must guess, and guessing 2 for a 4-decimal symbol rounds the price away. |
| `ts_ns` | `int` | required | ge 0, unit `epoch_nanos` | When this snapshot was produced (AR-0.4). Previously book.{symbol} carried no time field at all, so nothing could establish whether a snapshot reflects a given trade; ordering against trade.executed.ts_ns (and recent_trades[].ts_ns, which this mirrors) was impossible. Monotonic per edumatcher.models.clock.now_ns(). |
| `bids` | list of [`BookLevel`](#booklevel) | required | — | Descending by price. |
| `asks` | list of [`BookLevel`](#booklevel) | required | — | Ascending by price. |
| `last_price` | `float` | `null` when unset | unit `display_price` | Null until the instrument has traded. |
| `last_qty` | `int` | `null` when unset | unit `shares` |  |
| `last_buy_price` | `float` | `null` when unset | unit `display_price` |  |
| `last_sell_price` | `float` | `null` when unset | unit `display_price` |  |
| `recent_trades` | list of [`RecentTrade`](#recenttrade) | required | — | The last five prints, oldest first. |

!!! note

    Every key is always present; the four last_* fields carry null on a book that has not traded.

    The payload is OrderBook.snapshot() exactly.

**See also:** `depth.{SYMBOL}`, `book.snapshot_request`

### `book.snapshot_request`

**Published by:** `stats`, `gateway`, `index`

**Transport:** `engine_push`

**Since:** 1.0

Ask the engine to publish one symbol's book immediately.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `symbol` | `string` | required | max_len 16 |  |

**See also:** `book.{SYMBOL}`

### `depth.{symbol}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Book-depth metrics within a tolerance band of the last trade: how much size sits nearby, which way it leans, and what it costs to move.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `symbol` | `string` | required | max_len 16 |  |
| `ts_ns` | `int` | required | ge 0, unit `epoch_nanos` | When this depth snapshot was produced (AR-0.4). Previously depth.{symbol} carried no time field at all. Monotonic per edumatcher.models.clock.now_ns(). |
| `tick_decimals` | `int` | required | ge 0, le 8, unit `dimensionless` | Decimal scale for the `_ticks` fields below; 1 tick = 10^-tick_decimals. Same field, same name and same meaning as `book.tick_decimals`. |
| `mid_price_ticks` | `ticks` | required | unit `ticks` | The last trade price, in ticks; the band is centred here. |
| `mid_price` | `float` | required | unit `display_price` |  |
| `tolerance_ticks` | `ticks` | required | unit `ticks` | Half-width of the band, in ticks. |
| `bid_depth` | `int` | required | unit `shares` | Total resting size between mid - tolerance and mid. |
| `ask_depth` | `int` | required | unit `shares` | Total resting size between mid and mid + tolerance. |
| `imbalance` | `float` | required | ge -1, le 1, unit `dimensionless` | (bid - ask) / total, in [-1, 1]; positive means more bids. |
| `microprice` | `float` | required | unit `display_price` | Imbalance-weighted mid; falls back to mid_price. |
| `cost_to_move` | `float` | required | unit `money` | Display notional a buyer must spend to sweep every ask in the band. Summed in ticks and converted once, not per level. |

!!! note

    Not published at all for a book with no last trade - depth_snapshot returns an empty dict and the engine skips it - so every field here is required rather than nullable.

**See also:** `book.{SYMBOL}`

## Family `circuit_breaker`

### `circuit_breaker.halt.{symbol}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to all: one symbol has stopped trading. New orders rest rather than match until the halt ends, and every resting quote on the symbol has already been cancelled by the time this is published.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `symbol` | `string` | required | max_len 16 |  |
| `trigger_price` | `float` | `null` when unset | gt 0, unit `display_price` | The trade price that breached the level. Null on an ADMIN halt. |
| `reference_price` | `float` | `null` when unset | gt 0, unit `display_price` | The price the breach was measured against. Null on an ADMIN halt. |
| `resume_at_ns` | `int` | `null` when unset | unit `epoch_nanos` | When the current call phase ends. Null means indefinite: the halt lasts until an operator resumes it. ACE moves this on every extension, so a consumer that ignores `circuit_breaker.extend` will hold a value that has already passed. |
| `halt_source` | enum: `CB`, `ADMIN` | omitted when unset | — | What put the symbol into the halt. Mirrors `CircuitBreakerState.halt_source`, which is `None` only while no halt is in effect -- so the key is present on every halt event. |
| `level` | `string` | omitted when unset | max_len 32 | Which rung of the ladder fired -- a name from the symbol's `circuit_breaker.levels` config -- or `ADMIN_ALL` / `ADMIN_SYMBOL` for an operator halt. Not an enum: the ladder is configuration, so the value set differs per deployment. |
| `corridor_low` | `float` | omitted when unset | gt 0, unit `display_price` | Lower bound of the ACE reopening corridor. Absent when the halt has no corridor: either ACE is disabled or the halt began with no reference price to centre one on. |
| `corridor_high` | `float` | omitted when unset | gt 0, unit `display_price` | Upper bound of the ACE reopening corridor. Absent with the low. |
| `expansion` | `int` | omitted when unset | ge 0, unit `dimensionless` | Rungs of the expansion ladder consumed so far; 0 in the initial call phase. Absent whenever the corridor is, because a halt that cannot have a corridor can never widen one. |

!!! note

    `halt_source` says what caused the halt, not how it will end: every halt ends in a reopening auction call, because LIMIT orders accumulate freely while a symbol is halted and resuming without an uncross would start continuous trading on a crossed book.

    `trigger_price` and `reference_price` are the price that fired the breaker and the price it was measured against.

    Both are null on an ADMIN halt, which fires on an operator's decision rather than on a price, and both may be null on a price-triggered halt that had no reference to latch.

    `resume_at_ns` is null for an indefinite halt -- `halt_all` and a per-symbol halt named without a level both produce one, and it lasts until an explicit resume.

    Such an operator halt also outlasts an engine restart: the engine checkpoints it and publishes it again at start-up, with its `level` (`ADMIN_ALL`, or `ADMIN_SYMBOL` when the symbol has no breaker).

**See also:** `circuit_breaker.extend.{SYMBOL}`, `circuit_breaker.resume.{SYMBOL}`

### `circuit_breaker.extend.{symbol}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to all: the call phase ended with the indicative price outside the corridor, so the symbol stays halted, the corridor widens by one rung and a fresh call phase begins.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `symbol` | `string` | required | max_len 16 |  |
| `indicative_price` | `float` | required | gt 0, unit `display_price` | Where the symbol would have reopened, outside the corridor. |
| `indicative_qty` | `int` | required | gt 0, unit `shares` | Quantity that would have executed. Always above zero: the producer only extends when the indicative uncross would have traded. |
| `imbalance_side` | enum: `BUY`, `SELL` | omitted when unset | — | Which side is unfilled at the indicative price. Absent when the book is balanced there. |
| `resume_at_ns` | `int` | required | unit `epoch_nanos` | End of the new call phase. Always set; `extend()` computes it. |
| `corridor_low` | `float` | required | gt 0, unit `display_price` | Lower bound of the widened corridor. |
| `corridor_high` | `float` | required | gt 0, unit `display_price` | Upper bound of the widened corridor. |
| `expansion` | `int` | required | gt 0, unit `dimensionless` | Rungs consumed after this widening -- at least 1, since the event is published by the widening itself. |

!!! note

    The symbol's state does not change here -- an extension is a continuation of the same halt -- so `md_gateway` deliberately does not re-emit a STATE event for it, only the moved corridor and resume time.

    The corridor fields are the corridor *after* widening, and unlike on `circuit_breaker.halt` they are always present: this event can only be produced on a path that has just asserted a corridor exists.

    `indicative_price` and `indicative_qty` are the imbalance indicator a real venue disseminates during a reopening.

    They are what lets a participant supply the offsetting interest that resolves the halt, which only works while there is still time to act.

**See also:** `circuit_breaker.halt.{SYMBOL}`

### `circuit_breaker.resume.{symbol}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to all: the symbol is trading again. It rejoins whatever the exchange is currently doing rather than returning to continuous trading -- a halt that expires near the close resumes into CLOSING_AUCTION or CLOSED. It comes before the reopening auction's prints and the stops they trigger; a stop's trade can halt the symbol again, and that halt follows it, so the last halt or resume is always the symbol's state.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `symbol` | `string` | required | max_len 16 |  |
| `halt_source` | enum: `CB`, `ADMIN` | omitted when unset | — | What had put the symbol into the halt that just ended. |
| `reason` | `string` | omitted when empty | max_len 64 | Why the halt ended, when that is not simply "its call phase expired". Only the closing backstop sets it, to CLOSING_BACKSTOP. |
| `clamped` | `bool` | omitted when unset | — | True when the print price was forced to the corridor boundary instead of the equilibrium. A client showing a clamped price as a discovered one would mislead. Absent on the three ordinary resumes, where no price is imposed at all -- which is a different statement from `false`, and worth keeping distinct. |
| `print_price` | `float` | omitted when unset | gt 0, unit `display_price` | The price the backstop uncross printed at. Absent when there was no crossing interest to print, and on the three ordinary resumes. |

!!! note

    Five producers, two shapes.

    Four of them -- ACE expiry, ADMIN resume-all, ADMIN per-symbol resume, and an engine start that ended a breaker-level halt its checkpoint held (its timer does not survive the restart) -- send `symbol` and `halt_source` alone.

    The closing backstop sends three fields more, because it is the one resume where the reopening price was imposed rather than discovered: it prints *at* the corridor boundary for a symbol that could not reopen inside it, which can leave the book crossed by design.

    The three extra fields are regime 3 and 4 rather than always-present nulls, so the four ordinary producers keep the two-key payload they have always sent.

    `normalise_cb_resume` reads each through a falsy guard, so an absent key and an empty one are the same event to it.

**See also:** `circuit_breaker.halt.{SYMBOL}`

## Family `drop_copy`

### `drop_copy.event.{gateway_id}`

**Published by:** `engine`

**Transport:** `drop_copy_pub`

**Since:** 1.0

Engine to a participant's clearing broker, prime broker or in-house risk system: one execution, as it happens.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `seq` | `int` | required | gt 0, unit `dimensionless` | Monotone counter for this gateway's stream, starting at 1 so that 0 can mean "no events yet". Independent of other gateways and resets when the engine restarts. A recipient detects loss from a gap and a duplicate from a repeat within this stream. |
| `timestamp` | `int` | required | unit `epoch_nanos` | When the engine published the event (`models/clock.py::now_ns`). |
| `gateway_id` | `string` | required | max_len 32 | The participant whose order executed. Carried in the body as well as in the topic, because `drop_copy.replay` names the *recipient* in its topic instead and a replayed event would otherwise not say whose fill it was. |
| `event_type` | enum: `order.fill` | required | — | One value today. An enum rather than a free string so that a second event type is a spec change with a regenerated binding, rather than a new dict key no reader knows about -- `DropCopyPublisher`'s own docstring promised "every fill and cancel" while only fills existed, which is how the gap went unnoticed. Section 27.3. |
| `order_id` | `string` | required | max_len 64 | The resting or aggressing order this execution belongs to. |
| `trade_ids` | list of `string` | required | min_items 1 | Public trade.executed id(s) for this execution. One ID today; kept as a list so consumers can use the same representation as coalesced order.fill messages when an order sweeps multiple price levels. |
| `symbol` | `string` | required | max_len 16 |  |
| `fill_qty` | `int` | required | gt 0, unit `shares` |  |
| `fill_price` | `float` | required | gt 0, unit `display_price` | Display money, not ticks -- converted once in `_publish_trade`. |
| `liquidity_flag` | enum: `MAKER`, `TAKER`, `AUCTION` | required | — | Derived from the trade's aggressor side: the aggressor is the TAKER and the resting side the MAKER. Exactly one of the two events a continuous trade produces is TAKER. An uncross print (`aggressor_side` AUCTION) has no aggressor: neither side took liquidity, and both events are AUCTION. |

!!! note

    Fed from the engine's single trade-publication path, so it covers every fill-producing flow -- new orders, quotes, combo legs, OCO legs, auction uncrosses, stop cascades and amend-rematches.

    It was once wired only into the new-order loop, and quote and auction fills were invisible to clearing as a result.

    This is a *derived copy* of `order.fill.{GW_ID}`, not the same message: it is sequenced, buffered for replay, carries the liquidity flag, and travels on a socket the trading gateway does not subscribe to.

    The two are deliberately allowed to differ.

    Every trade produces two of these, one per counterparty, so a recipient watching both sides of a matched pair sees the same execution twice under different `gateway_id`s.

**See also:** `drop_copy.replay.{RECIPIENT_ID}`, `order.fill.{GW_ID}`

### `drop_copy.replay.{recipient_id}`

**Published by:** `engine`

**Transport:** `drop_copy_pub`

**Since:** 1.0

Engine to one named recipient: buffered events re-published on request, so a participant that reconnects mid-session can close its sequence gap.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `recipient_id` | `string` | required | max_len 32 | Who asked for the replay. Topic-only — deliberately not in the body, which is byte-identical to the live event. |
| `seq` | `int` | required | gt 0, unit `dimensionless` | Original sequence number in this gateway's live stream. |
| `timestamp` | `int` | required | unit `epoch_nanos` |  |
| `gateway_id` | `string` | required | max_len 32 | Whose fill this was — not the recipient the topic names. |
| `event_type` | enum: `order.fill` | required | — |  |
| `order_id` | `string` | required | max_len 64 |  |
| `trade_ids` | list of `string` | required | min_items 1 |  |
| `symbol` | `string` | required | max_len 16 |  |
| `fill_qty` | `int` | required | gt 0, unit `shares` |  |
| `fill_price` | `float` | required | gt 0, unit `display_price` |  |
| `liquidity_flag` | enum: `MAKER`, `TAKER`, `AUCTION` | required | — |  |

!!! note

    The body is byte-identical to the live event, including the original `seq` and `timestamp` -- a replayed fill is the same fill, not a new one.

    Only the topic differs, and it names the *recipient* rather than the gateway, so two simultaneous replays do not interleave.

    `recipient_id` is therefore not the same thing as `gateway_id`, which is why the body keeps carrying the latter.

    The in-process replay method takes `gateway_id` as a required argument and replays only that gateway's events.

    There is no request message.

    `DropCopyPublisher.replay()` is in-process only, callable from the engine and reachable by no protocol -- the module docstring described a `drop_copy.replay_request` that was never built.

    Section 27.3.

**See also:** `drop_copy.event.{GW_ID}`

## Family `health`

### Record types

#### `MetricSample`

One application metric of a process at the time of its beacon. A list entry rather than a map value, so the dimension (`label`) is a field and a metric with no dimension simply carries the empty label.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `name` | `string` | required | max_len 64, min_len 1 | Dotted name, `<family>.<metric>`, e.g. `engine.orders_in`. |
| `kind` | enum: `COUNTER`, `GAUGE` | required | — | A COUNTER is monotonic since process start; a GAUGE is a level. |
| `label` | `string` | defaults to `''` | max_len 32 | The single dimension: a gateway id, a symbol, a component, a reason. Bounded by configuration or by a closed set in code, never by what a client sends. |
| `value` | `float` | required | unit `dimensionless` |  |

#### `FileSize`

The size of one data file pm-monitor watches under the data directory.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `name` | `string` | required | max_len 32 | Logical file name, e.g. `log.db`, `audit`, `metrics.db`. |
| `size_bytes` | `int` | required | ge 0, unit `bytes` | 0 when the file does not exist. |

#### `ExchangeStatus`

The one-line answer to "is the exchange OK?" (design section 10).

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `status` | enum: `OPERATIONAL`, `DEGRADED`, `IMPAIRED`, `DOWN` | required | — | DOWN when no pm-engine is running: it is DEAD, SILENT, HUNG, MISSING or STOPPED, or pm-monitor has never heard of one. IMPAIRED when any other expected exchange process is DEAD, SILENT, HUNG or MISSING (or STOPPED while the active emo profile expects it). DEGRADED when any exchange process is DEGRADED. Otherwise OPERATIONAL. Participant bots never count. |
| `session_state` | `string` | required | max_len 32 | The engine's session state name; empty before the engine reports one. |
| `trading_date` | `string` | required | max_len 10 | YYYY-MM-DD in the session timezone; what "today" means below. |
| `session_timezone` | `string` | required | max_len 64 | IANA name from engine.locale.session_timezone. |

#### `HostStats`

The host pm-monitor runs on (design section 8.1).

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `cpu_pct` | `float` | required | ge 0, unit `percent` |  |
| `cpu_per_core` | list of `float` | required | — | Percent per logical CPU, in psutil order. |
| `load1` | `float` | required | unit `dimensionless` |  |
| `load5` | `float` | required | unit `dimensionless` |  |
| `load15` | `float` | required | unit `dimensionless` |  |
| `mem_total_bytes` | `int` | required | ge 0, unit `bytes` |  |
| `mem_used_bytes` | `int` | required | ge 0, unit `bytes` |  |
| `mem_available_bytes` | `int` | required | ge 0, unit `bytes` |  |
| `swap_used_bytes` | `int` | required | ge 0, unit `bytes` |  |
| `disk_free_bytes` | `int` | required | ge 0, unit `bytes` | On the filesystem holding the data directory. |
| `disk_total_bytes` | `int` | required | ge 0, unit `bytes` |  |
| `files` | list of [`FileSize`](#filesize) | required | — |  |

#### `Sparkline`

The last samples of a process, oldest first, for inline sparklines.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `rss` | list of `int` | required | max_items 60 | RSS in bytes, one per beacon. |
| `cpu` | list of `float` | required | max_items 60 | CPU percent of one core, one per beacon. |

#### `ProcessHealth`

One process as pm-monitor sees it: a process that beacons, or one the active emo profile expects and that has never beaconed (MISSING, with zero figures and an empty host).

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `key` | `string` | required | max_len 200, min_len 1 | `process/instance@host`, or `process@host` without an instance; a MISSING process has no host and no `@`. Stable identity for routes and history. |
| `process` | `string` | required | max_len 32 |  |
| `instance` | `string` | `null` when unset | max_len 32 |  |
| `host` | `string` | required | max_len 128 |  |
| `group` | enum: `EXCHANGE`, `BOT` | required | — | BOT for participant bots (pm-mm-bot, pm-ai-swarm), which never affect the exchange status. |
| `pid` | `int` | required | ge 0, unit `dimensionless` | 0 when the process has never beaconed. |
| `state` | enum: `HEALTHY`, `DEGRADED`, `HUNG`, `SILENT`, `DEAD`, `MISSING`, `STOPPED` | required | — | Design section 10; first matching rule wins. |
| `restarted_recently` | `bool` | required | — | boot_id changed within the last 10 minutes. |
| `starting` | `bool` | defaults to `False` | — | The latest beacon said the main loop has not ticked yet. The state stays HEALTHY through a start-up grace, so this is what tells a process still starting from one that is running. |
| `uptime_sec` | `float` | required | ge 0, unit `duration_seconds` |  |
| `rss_bytes` | `int` | required | ge 0, unit `bytes` |  |
| `cpu_pct` | `float` | required | ge 0, unit `percent` | Percent of one core; may exceed 100 for a multi-threaded process. |
| `threads` | `int` | required | ge 0, unit `dimensionless` |  |
| `fds` | `int` | `null` when unset | unit `dimensionless` | null where the OS has no file-descriptor count. |
| `loop_age_ms` | `float` | required | ge 0, unit `duration_millis` |  |
| `loop_lag_ms` | `float` | required | ge 0, unit `duration_millis` |  |
| `last_beacon_age_ms` | `float` | required | ge 0, unit `duration_millis` | Measured with pm-monitor's receive clock. |
| `spark` | [`Sparkline`](#sparkline) | required | — |  |
| `metrics` | list of [`MetricSample`](#metricsample) | required | — | The application metrics of the latest beacon, as sent -- except pm-engine's labelled samples (one per participant or symbol, thousands at 300 symbols): the trading, participants and books blocks carry those derived, and metrics.db keeps them. Its unlabelled samples and engine.diagnostics are kept. |

#### `RateStats`

A counter turned into the figures of design section 9.4. Every increment is reset-corrected, so a process restart neither loses nor double-counts.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `today` | `int` | required | ge 0, unit `dimensionless` | Sum of increments since the start of the trading date. |
| `per_sec_now` | `float` | required | ge 0, unit `dimensionless` | Increments over the last 60 s divided by 60. |
| `avg_per_min` | `float` | required | ge 0, unit `dimensionless` | Increments over the last 60 min divided by 60. |
| `avg_per_hour` | `float` | required | ge 0, unit `dimensionless` | today divided by hours since the session opened (else midnight). |
| `avg_per_day` | `float` | `null` when unset | unit `dimensionless` | Mean daily total over the last 7 trading days with data; null before the first full day. |

#### `RejectCount`

Rejects of one reason today: a RejectCode, or a label the engine gives a reject known only by its text (MM_MAX_SPREAD, MM_MIN_QTY, UNKNOWN).

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `code` | `string` | required | max_len 32, min_len 1 |  |
| `count` | `int` | required | ge 0, unit `dimensionless` |  |

#### `TradingStats`

Exchange-wide trading activity, summed over gateways and symbols.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `orders` | [`RateStats`](#ratestats) | required | — | engine.orders_in: inbound new orders, including those then rejected. |
| `trades` | [`RateStats`](#ratestats) | required | — |  |
| `traded_value_today` | `float` | required | ge 0, unit `money` |  |
| `reject_pct_5m` | `float` | required | ge 0, unit `percent` | Rejected acks over inbound requests (new orders, combos, OCOs, cancels, amends, quotes) in the last 5 minutes, the same set engine.rejects counts, except that MARKET_CLOSED rejects and their requests are left out; 0 when none. |
| `handle_p50_us` | `float` | required | ge 0, unit `duration_micros` | engine.handle_us_p50: order-entry messages, sampled 1 in 16, over the last minute. |
| `handle_p99_us` | `float` | required | ge 0, unit `duration_micros` | engine.handle_us_p99, over the same samples. |
| `handle_p99_ex_gc_us` | `float` | required | ge 0, unit `duration_micros` | engine.handle_us_p99_ex_gc: the same p99 with each sample's garbage-collection time taken out. |
| `handle_samples` | `int` | required | ge 0, unit `dimensionless` | engine.handle_samples: how many samples the percentiles stand on; below 100 the p99 is their maximum. |
| `queue_p99_ms` | `float` | required | ge 0, unit `duration_millis` | engine.queue_ms_p99: how long order-entry messages waited before the engine began handling them (since their gateway minted the message id), p99 over the same samples. |
| `other_p99_us` | `float` | required | ge 0, unit `duration_micros` | engine.other_us_p99: every message but order entry -- heartbeats, connects, queries, admin. |
| `gc_pause_max_us` | `float` | required | ge 0, unit `duration_micros` | engine.gc_pause_us_max: the engine's longest garbage collection in the last minute, sampled or not. |
| `gc_time_pct` | `float` | required | ge 0, unit `percent` | engine.gc_time_pct: share of the engine's last beacon interval spent collecting garbage. |
| `busy_pct` | `float` | required | ge 0, unit `percent` | Engine share of wall time spent handling; near 100 means saturated. |
| `rejects_by_code` | list of [`RejectCount`](#rejectcount) | required | — | Today's rejects (engine.rejects_by_code) by reason, most first: what makes reject_pct_5m actionable. |

#### `ParticipantStats`

One configured participant (gateway id) as the engine counts it.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `id` | `string` | required | max_len 32 |  |
| `role` | `string` | required | max_len 32 |  |
| `connected` | `bool` | required | — |  |
| `connected_since` | `string` | `null` when unset | max_len 32 | ISO-8601 UTC of the current session's connect; null when not connected or not seen. |
| `orders` | [`RateStats`](#ratestats) | required | — |  |
| `reject_pct` | `float` | required | ge 0, unit `percent` | Rejected acks over inbound requests today (as TradingStats.reject_pct_5m); 0 when none. |
| `fills_today` | `int` | required | ge 0, unit `dimensionless` |  |
| `resting_orders` | `int` | required | ge 0, unit `dimensionless` |  |
| `connects_today` | `int` | required | ge 0, unit `dimensionless` |  |
| `disconnects_today` | `int` | required | ge 0, unit `dimensionless` |  |
| `heartbeat_timeouts_today` | `int` | required | ge 0, unit `dimensionless` |  |

#### `BookStats`

One order book (design section 8.3); refreshed every book_metrics_interval_sec.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `symbol` | `string` | required | max_len 16 |  |
| `resting_orders` | `int` | required | ge 0, unit `dimensionless` |  |
| `gtc_orders` | `int` | required | ge 0, unit `dimensionless` | Resting orders with TIF=GTC: the long orders that survive the close. A subset of resting_orders. |
| `stop_orders` | `int` | required | ge 0, unit `dimensionless` |  |
| `bid_levels` | `int` | required | ge 0, unit `dimensionless` |  |
| `ask_levels` | `int` | required | ge 0, unit `dimensionless` |  |
| `est_bytes` | `int` | required | ge 0, unit `bytes` | An estimate from measured per-object constants, never an exact figure. |
| `heap_bloat_ratio` | `float` | required | ge 0, unit `dimensionless` | Heap entries over the size compaction tolerates; at most 1.0 in a healthy book. |
| `trades_today` | `int` | required | ge 0, unit `dimensionless` |  |
| `halted` | `bool` | required | — |  |

#### `GatewayStats`

One process that holds client connections: the ALF, BALF, MD, RALF and drop-copy gateways, the API gateway (WebSocket sessions) and pm-log-srv (LALF sessions). One shape for all, so row 6 of the dashboard is a loop.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `key` | `string` | required | max_len 200, min_len 1 | The ProcessHealth key of the same process. |
| `kind` | enum: `ALF`, `BALF`, `MD`, `RALF`, `DC`, `API`, `LOG` | required | — |  |
| `clients` | `int` | required | ge 0, unit `dimensionless` |  |
| `clients_max` | `int` | `null` when unset | unit `dimensionless` | The configured connection limit; null where none exists. |
| `msgs_per_sec` | `float` | required | ge 0, unit `dimensionless` | Main traffic counter of the kind (commands in, messages out, log events in) over the last 60 s. |
| `disconnects_today` | `int` | required | ge 0, unit `dimensionless` |  |
| `slow_disconnects_today` | `int` | required | ge 0, unit `dimensionless` | Clients cut off for not reading; the back-pressure signal. |

#### `ApiKeyStats`

One API key of one API gateway as the dashboard's REST API row shows it. The key is named by its configured description (else its gateway id), never by the key itself.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `label` | `string` | required | max_len 32 | The key's description; `(unauth)` for requests that did not authenticate. |
| `requests_total` | `int` | required | ge 0, unit `dimensionless` | Requests answered since the API gateway started. |
| `requests_today` | `int` | required | ge 0, unit `dimensionless` |  |
| `per_sec_now` | `float` | required | ge 0, unit `dimensionless` | Over the last 60 s. |
| `per_sec_hour` | `float` | required | ge 0, unit `dimensionless` | Over the last 60 min, or as long as pm-monitor has known the gateway if that is shorter (at least 60 s). |
| `share_pct` | `float` | required | ge 0, unit `percent` | Of all the gateway's requests since it started. |
| `peak_per_sec` | `int` | required | ge 0, unit `dimensionless` | This key's busiest one-second bucket since the gateway started. |
| `throttled_total` | `int` | required | ge 0, unit `dimensionless` | Writes refused (429) by the rate limiter since the gateway started. |
| `throttled_today` | `int` | required | ge 0, unit `dimensionless` |  |
| `throttled_5m` | `int` | required | ge 0, unit `dimensionless` |  |

#### `ApiStats`

One API gateway process (one per `--instance`): its HTTP request load in total and per API key, and how much the rate limiter refused.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `key` | `string` | required | max_len 200, min_len 1 | The ProcessHealth key of the same process. |
| `requests_total` | `int` | required | ge 0, unit `dimensionless` | api.http_requests: every HTTP request since the gateway started, authenticated or not. |
| `requests_today` | `int` | required | ge 0, unit `dimensionless` |  |
| `per_sec_now` | `float` | required | ge 0, unit `dimensionless` | Over the last 60 s. |
| `per_sec_hour` | `float` | required | ge 0, unit `dimensionless` | Over the last 60 min, or as long as pm-monitor has known the gateway if that is shorter (at least 60 s). |
| `peak_per_sec` | `int` | required | ge 0, unit `dimensionless` | The busiest one-second bucket since the gateway started. |
| `peak_key` | `string` | required | max_len 32 | The key with the highest own peak; empty before any request. |
| `throttled_total` | `int` | required | ge 0, unit `dimensionless` | Writes refused (429) since the gateway started, over all keys. |
| `throttled_5m` | `int` | required | ge 0, unit `dimensionless` |  |
| `keys` | list of [`ApiKeyStats`](#apikeystats) | required | — |  |

#### `ActiveBreach`

One threshold currently in breach (design section 9.6).

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `rule` | `string` | required | max_len 64 | The configuration key, e.g. `engine_handle_p99_us`. |
| `subject` | `string` | required | max_len 200 | What breached: a process key, `host`, a symbol or `exchange`. |
| `level` | enum: `WARN`, `CRIT` | required | — |  |
| `value` | `float` | required | unit `dimensionless` |  |
| `threshold` | `float` | required | unit `dimensionless` |  |
| `since` | `string` | required | max_len 32 | ISO-8601 UTC of the breach. |

### `health.beacon`

**Published by:** `health_reporter`

**Transport:** `monitor_push`

**Since:** 1.2

Every long-running pm-* process to pm-monitor, every beacon_interval_sec: the process's own memory, CPU, threads and file descriptors, how long ago its main loop last completed an iteration, and its application counters and gauges. Sent from a daemon thread, not from the main loop. That is the point: when the main loop hangs the thread keeps reporting, with a growing loop_age_ms, so pm-monitor can tell HUNG (beacons arrive, loop stuck) from SILENT (no beacons, PID alive) from DEAD (no beacons, no PID). A beacon built on the main loop would simply stop, and silence cannot make that distinction.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `process` | `string` | required | max_len 32, min_len 1 | The name the process uses in its LALF HELLO, e.g. `pm-engine`. |
| `instance` | `string` | omitted when unset | max_len 32 | The --instance name where a process runs more than once, e.g. `desk`. |
| `pid` | `int` | required | gt 0, unit `dimensionless` |  |
| `host` | `string` | required | max_len 128, min_len 1 | socket.gethostname(). |
| `boot_id` | `string` | required | max_len 16, min_len 1 | Random per process start; a change means a restart even when the PID is reused. |
| `seq` | `int` | required | ge 0, unit `dimensionless` | Per boot_id; a gap means lost beacons. |
| `started_at_ns` | `int` | required | ge 0, unit `epoch_nanos` | Process start, for uptime only; ages use pm-monitor's receive clock. |
| `interval_sec` | `float` | required | gt 0, unit `duration_seconds` | The sender's beacon interval; pm-monitor's silence timers scale with it. |
| `rss_bytes` | `int` | required | ge 0, unit `bytes` |  |
| `cpu_pct` | `float` | required | ge 0, unit `percent` | Percent of one core since the previous beacon. |
| `threads` | `int` | required | ge 0, unit `dimensionless` |  |
| `fds` | `int` | omitted when unset | ge 0, unit `dimensionless` | Open file descriptors; absent where the OS has no such count. |
| `loop_age_ms` | `float` | required | ge 0, unit `duration_millis` | Time since the main loop last called tick(). |
| `loop_lag_ms` | `float` | required | ge 0, unit `duration_millis` | Longest gap between two tick() calls since the previous beacon. |
| `final` | `bool` | defaults to `False` | — | True on the last beacon of a clean shutdown: STOPPED, not DEAD. |
| `starting` | `bool` | defaults to `False` | — | True until the main loop has ticked once. The reporter starts before a process's loop exists (restoring state, loading config), and that time is not a hung loop; loop_age_ms still grows, so a process stuck starting stays visible. |
| `metrics` | list of [`MetricSample`](#metricsample) | required | — | Application metrics (design section 8); may be empty. |

!!! note

    PUSH with SNDHWM 10, LINGER 0 and a non-blocking send to pm-monitor's PULL (monitor.pull_port, default 5610).

    When pm-monitor is down the beacon is dropped and counted in health.beacons_dropped; an exchange process never blocks on it.

**See also:** `health.snapshot`

### `health.snapshot`

**Published by:** `monitor`

**Transport:** `monitor_pub`

**Since:** 1.2

pm-monitor to the dashboard bridge, once a second: everything the dashboard shows live, already derived. Rates, averages, health states and thresholds are computed once here, so every browser shows the same figures and none re-derives them.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `ts` | `string` | required | max_len 32 | ISO-8601 UTC with milliseconds; pm-monitor's clock. |
| `seq` | `int` | required | ge 0, unit `dimensionless` | Per pm-monitor start. |
| `exchange` | [`ExchangeStatus`](#exchangestatus) | required | — |  |
| `host` | [`HostStats`](#hoststats) | required | — |  |
| `processes` | list of [`ProcessHealth`](#processhealth) | required | — |  |
| `trading` | [`TradingStats`](#tradingstats) | required | — |  |
| `participants` | list of [`ParticipantStats`](#participantstats) | required | — |  |
| `books` | list of [`BookStats`](#bookstats) | required | — |  |
| `gateways` | list of [`GatewayStats`](#gatewaystats) | required | — |  |
| `api` | list of [`ApiStats`](#apistats) | required | — | One per API gateway process; empty without one. |
| `thresholds` | list of [`ActiveBreach`](#activebreach) | required | — | Breaches active now; empty when all is well. |

!!! note

    PUB on monitor.pub_port (default 5611).

    About 120 KB at 112 participants and 300 symbols (the AI-trader simulation), most of it the participants and books blocks; pm-engine's own per-participant and per-symbol samples are left out of its process record.

    A bridge that has seen no snapshot for 3 s reports pm-monitor as down.

**See also:** `health.beacon`, `health.event`

### `health.event`

**Published by:** `monitor`

**Transport:** `monitor_pub`

**Since:** 1.2

pm-monitor to the dashboard bridge, as it happens: an engine lifecycle event (connect, disconnect, diagnostic, session transition, halt) or one pm-monitor generated itself (a process changed health state, a threshold was breached or cleared). These are the dashboard's annotations and its event log, and the rows of metrics.db `events`.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `seq` | `int` | required | ge 0, unit `dimensionless` | The metrics.db events.seq of this event. |
| `ts` | `string` | required | max_len 32 | ISO-8601 UTC with milliseconds. |
| `kind` | enum: `CONNECT`, `AUTH_REJECT`, `DISCONNECT`, `DIAGNOSTIC`, `SESSION`, `HALT`, `RESUME`, `PROCESS_STATUS`, `THRESHOLD` | required | — |  |
| `severity` | enum: `INFO`, `WARN`, `CRIT` | required | — | How the dashboard colours it; a heartbeat_timeout disconnect is WARN. |
| `subject` | `string` | required | max_len 200 | A gateway id, a process key, a symbol, or a threshold rule. |
| `detail` | `string` | defaults to `''` | max_len 512 | e.g. `heartbeat_timeout`, `HEALTHY -> HUNG`, `CONTINUOUS -> CLOSING_AUCTION`. |

**See also:** `health.snapshot`, `system.gateway_auth.{gateway_id}`, `system.gateway_bye.{gateway_id}`, `system.diagnostic`

## Family `index`

### Record types

#### `DaySummary`

The session's open, high and low index level. All three arrive together or not at all: _update_day_ohlc sets open, high and low in one branch and _reset_for_new_session clears all three, so there has never been a state where one is known and another is not. As three flat keys under one guard that was a convention; as a nullable record it is unrepresentable otherwise, which is design section 16.2's whole argument.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `open` | `float` | required | unit `dimensionless` | The first level computed this session. |
| `high` | `float` | required | unit `dimensionless` |  |
| `low` | `float` | required | unit `dimensionless` |  |

#### `RebalanceUpdate`

One entry of a rebalance batch. Mechanically a SHARES_ISSUANCE corporate action, applied to every named existing constituent as one batch with a single recompute and publish rather than one round-trip per symbol.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `symbol` | `string` | required | max_len 16 |  |
| `new_shares_outstanding` | `int` | required | gt 0, unit `shares` |  |

#### `HistoryRecord`

One structural audit entry, replayed verbatim from pm-index's append-only JSONL archive. This is a union of five shapes discriminated by `type`, and the IDL has no variant construct (section 20.3). Every field the five do not share is therefore optional, and the spec cannot state "a CORP_ACTION always carries action and detail" - that rule lives in _handle_corp_action. What it can state is the field set, the units and the types, which is what every consumer needs: all six read the records with `.get(key, default)` and dispatch on `type`. The optional fields omit rather than null because the archive omits: a record written before this spec existed must read back and re-emit unchanged, or specifying the family would rewrite history.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `type` | enum: `INIT`, `CORP_ACTION`, `ADD_CONSTITUENT`, `DELIST`, `REBALANCE` | required | — | The discriminator. IndexHistory.query drops any other value with a warning, so an unknown type never reaches the wire. |
| `ts_ns` | `int` | required | unit `epoch_nanos` |  |
| `index_id` | `string` | required | max_len 32 |  |
| `level` | `float` | required | unit `dimensionless` | The index level immediately after the event was applied. |
| `symbol` | `string` | omitted when empty | max_len 16 | CORP_ACTION, ADD_CONSTITUENT and DELIST. |
| `action` | `string` | omitted when empty | max_len 32 | CORP_ACTION only. |
| `detail` | `string` | omitted when empty | max_len 128 | CORP_ACTION only; a rendered summary such as 'shares=1000'. |
| `old_divisor` | `float` | omitted when unset | unit `dimensionless` | Every type but INIT. |
| `new_divisor` | `float` | omitted when unset | unit `dimensionless` | Every type but INIT. |
| `base_value` | `float` | omitted when unset | unit `dimensionless` | INIT only. |
| `divisor` | `float` | omitted when unset | unit `dimensionless` | INIT only, and the odd one out: every other type reports the divisor as an old/new pair. Kept as written rather than normalised, because the archive on disk already says this. |
| `constituents` | list of `string` | omitted when empty | — | INIT only. |
| `shares_outstanding` | `int` | omitted when unset | unit `shares` | ADD_CONSTITUENT only, and absent on records written before 5.2e: the handler used the share count to weight the constituent and then dropped it from the audit entry, so what a constituent was added with was durably recorded nowhere. Optional rather than required because the archive on disk still holds records without it. |
| `reference_price` | `float` | omitted when unset | unit `display_price` | ADD_CONSTITUENT only. |
| `symbols` | list of `string` | omitted when empty | — | REBALANCE only: the symbols the batch actually applied to. |
| `updates` | list of [`RebalanceUpdate`](#rebalanceupdate) | omitted when empty | — | REBALANCE only: each symbol's new share count, so the archive says what the batch set and not only which symbols it touched. |

### `index.update`

**Published by:** `index`

**Transport:** `engine_pub`

**Since:** 1.0

pm-index to subscribers: the current level of one index, published on every constituent trade subject to a rate limit, and forced on a structural change or at end of day.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `index_id` | `string` | required | max_len 32 |  |
| `level` | `float` | required | unit `dimensionless` |  |
| `aggregate_cap` | `float` | required | unit `money` | Sum of constituent market capitalisations. |
| `divisor` | `float` | required | unit `dimensionless` | Level = aggregate_cap / divisor. |
| `session_state` | `string` | required | max_len 32 | Mirrors session.state; a plain string there and here. |
| `ts_ns` | `int` | required | unit `epoch_nanos` |  |
| `day` | [`DaySummary`](#daysummary) | omitted when unset | — |  |

!!! note

    `day` is absent before the first level of a session is computed and after _reset_for_new_session clears it.

    All three consumers - alf_console's display, pm-stats' snapshot writer and md_gateway's CALF normaliser - read it with `.get` and test `is not None`, so absent and null are the same thing to every one of them.

**See also:** `session.state`

### `index.history_request`

**Published by:** `admin`, `api_gateway`, `gateway`

**Transport:** `engine_pub`

**Since:** 1.0

Gateway or operator to pm-index: replay the structural audit log.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `index_id` | `string` | required | max_len 32 |  |
| `from_ts_ns` | `int` | required | unit `epoch_nanos` |  |
| `to_ts_ns` | `int` | required | unit `epoch_nanos` |  |
| `types` | list of `string` | omitted when empty | — | Record types to include; omitted means all structural types. |
| `max_records` | `int` | defaults to `10000` | gt 0, unit `dimensionless` |  |

!!! note

    pm-index's history is structural only - index creation, corporate actions, constituent changes, rebalances.

    Level and end-of-day time-series history lives in pm-stats.

    `types` is omitted when unset rather than sent as a default.

    The hand-written builder defaulted it to four of the five structural types and silently dropped REBALANCE from every reply that took the default; the server's own default is the full set, and it cannot tell an omitted `types` from a deliberate one.

    `max_records` keeps its default because the builder's value and the server's agree.

**See also:** `index.history.{GW_ID}`, `index.error.{GW_ID}`

### `index.history.{gateway_id}`

**Published by:** `index`

**Transport:** `engine_pub`

**Since:** 1.0

pm-index to requestor: the matching audit records.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `index_id` | `string` | required | max_len 32 |  |
| `records` | list of [`HistoryRecord`](#historyrecord) | required | — |  |
| `warnings` | list of `string` | omitted when empty | — |  |

!!! note

    `warnings` reports lines the archive could not parse and record types it did not recognise.

    It is omitted when there are none, which is what the hand-written builder's `if warnings:` did.

**See also:** `index.history_request`

### `index.corp_action`

**Published by:** `admin`

**Transport:** `engine_pub`

**Since:** 1.0

Operator to pm-index: apply a corporate action.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `action` | enum: `SPLIT`, `CASH_DIVIDEND`, `SHARES_ISSUANCE` | required | — |  |
| `index_id` | `string` | required | max_len 32 |  |
| `symbol` | `string` | required | max_len 16 |  |
| `gateway_id` | `string` | required | max_len 32 |  |
| `ratio_numerator` | `int` | omitted when unset | gt 0, unit `dimensionless` | SPLIT. |
| `ratio_denominator` | `int` | omitted when unset | gt 0, unit `dimensionless` | SPLIT. |
| `dividend_per_share` | `float` | omitted when unset | gt 0, unit `money` | CASH_DIVIDEND. |
| `new_shares_outstanding` | `int` | omitted when unset | gt 0, unit `shares` | SHARES_ISSUANCE: the new absolute count. |
| `shares_delta` | `int` | omitted when unset | unit `shares` | SHARES_ISSUANCE: a signed change to pm-index's live count (negative for a buy-back), applied by pm-index so no client has to know the count. Exactly one of this and new_shares_outstanding; the handler enforces that, the IDL cannot say it (section 20.3). |
| `command_id` | `string` | omitted when empty | max_len 64 | Echoed on the ack so a caller can correlate. |

!!! note

    The five parameters are action-specific and flat: SPLIT reads the two ratio fields, CASH_DIVIDEND reads dividend_per_share, SHARES_ISSUANCE reads exactly one of new_shares_outstanding and shares_delta, each in its own branch of _handle_corp_action.

    A discriminated union would say that properly and the IDL has none - see design section 20.3 for why one was not built for a single family.

**See also:** `index.corp_action_ack.{GW_ID}`, `index.error.{GW_ID}`

### `index.constituent_change`

**Published by:** `admin`

**Transport:** `engine_pub`

**Since:** 1.0

Operator to pm-index: add or delist a constituent.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `change_type` | enum: `ADD`, `DELIST` | required | — |  |
| `index_id` | `string` | required | max_len 32 |  |
| `symbol` | `string` | required | max_len 16 |  |
| `gateway_id` | `string` | required | max_len 32 |  |
| `shares_outstanding` | `int` | omitted when unset | gt 0, unit `shares` | ADD. |
| `initial_price` | `float` | omitted when unset | gt 0, unit `display_price` | ADD. |
| `command_id` | `string` | omitted when empty | max_len 64 | Echoed on the ack so a caller can correlate. |

!!! note

    Both parameters belong to ADD and neither to DELIST, and the hand-written builder omitted each independently rather than as a pair - so unlike DaySummary they are two guards, not one, and stay flat.

**See also:** `index.constituent_change_ack.{GW_ID}`

### `index.rebalance`

**Published by:** `api_gateway`

**Transport:** `engine_pub`

**Since:** 1.0

ADMIN to pm-index: set shares outstanding for several constituents in one batch.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `index_id` | `string` | required | max_len 32 |  |
| `gateway_id` | `string` | required | max_len 32 |  |
| `updates` | list of [`RebalanceUpdate`](#rebalanceupdate) | required | min_items 1 | Never empty; the handler rejects an empty batch. |
| `command_id` | `string` | omitted when empty | max_len 64 | Echoed on the ack so a caller can correlate. |

!!! note

    The whole batch is validated before any of it is applied, so an invalid entry anywhere rejects all of it - the all-or-nothing guarantee the single-action handlers get for free by only ever doing one mutation.

**See also:** `index.rebalance_ack.{GW_ID}`

### `index.corp_action_ack.{gateway_id}`

**Published by:** `index`

**Transport:** `engine_pub`

**Since:** 1.0

pm-index to requestor: the corporate action's outcome.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `accepted` | `bool` | required | — |  |
| `reason` | `string` | defaults to `''` | max_len 512 |  |
| `ts_ns` | `int` | required | unit `epoch_nanos` |  |
| `index_id` | `string` | omitted when empty | max_len 32 |  |
| `level` | `float` | omitted when unset | unit `dimensionless` |  |
| `divisor` | `float` | omitted when unset | unit `dimensionless` |  |
| `old_divisor` | `float` | omitted when unset | unit `dimensionless` | The divisor immediately before this action was applied. Same field name and purpose as HistoryRecord.old_divisor, so a post-mortem does not need pm-index's local JSONL archive to see what changed — the wire event is self-contained. Present only alongside divisor, i.e. on acceptance. |
| `shares_outstanding` | `int` | omitted when unset | unit `shares` | The constituent's share count after the action, on acceptance only. A SHARES_ISSUANCE sent as shares_delta learns the count it resulted in from here. |
| `command_id` | `string` | omitted when empty | max_len 64 |  |

!!! note

    level and divisor are the recomputed values and are present only on acceptance; index_id is absent on the paths that reject before resolving one.

    reason is always emitted, as "" on success, because the hand-written builder put it in the base payload rather than under a guard.

### `index.constituent_change_ack.{gateway_id}`

**Published by:** `index`

**Transport:** `engine_pub`

**Since:** 1.0

pm-index to requestor: the constituent change's outcome.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `accepted` | `bool` | required | — |  |
| `reason` | `string` | defaults to `''` | max_len 512 |  |
| `ts_ns` | `int` | required | unit `epoch_nanos` |  |
| `index_id` | `string` | omitted when empty | max_len 32 |  |
| `level` | `float` | omitted when unset | unit `dimensionless` |  |
| `divisor` | `float` | omitted when unset | unit `dimensionless` |  |
| `old_divisor` | `float` | omitted when unset | unit `dimensionless` | The divisor immediately before this action was applied. Same field name and purpose as HistoryRecord.old_divisor, so a post-mortem does not need pm-index's local JSONL archive to see what changed — the wire event is self-contained. Present only alongside divisor, i.e. on acceptance. |
| `command_id` | `string` | omitted when empty | max_len 64 |  |

!!! note

    Field for field the same payload as index.corp_action_ack, on its own topic.

    Two topics rather than one because a caller waits on the specific reply to the command it sent, and commands/client.py names that topic when it registers the future.

### `index.rebalance_ack.{gateway_id}`

**Published by:** `index`

**Transport:** `engine_pub`

**Since:** 1.0

pm-index to ADMIN: the batch's outcome.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `accepted` | `bool` | required | — |  |
| `reason` | `string` | defaults to `''` | max_len 512 |  |
| `ts_ns` | `int` | required | unit `epoch_nanos` |  |
| `updated_symbols` | `int` | defaults to `0` | ge 0, unit `dimensionless` |  |
| `index_id` | `string` | omitted when empty | max_len 32 |  |
| `level` | `float` | omitted when unset | unit `dimensionless` |  |
| `divisor` | `float` | omitted when unset | unit `dimensionless` |  |
| `old_divisor` | `float` | omitted when unset | unit `dimensionless` | The divisor immediately before this action was applied. Same field name and purpose as HistoryRecord.old_divisor, so a post-mortem does not need pm-index's local JSONL archive to see what changed — the wire event is self-contained. Present only alongside divisor, i.e. on acceptance. |
| `command_id` | `string` | omitted when empty | max_len 64 |  |

!!! note

    updated_symbols is always emitted, as 0 on rejection: the builder puts it in the base payload beside accepted and reason, and a rejected batch applied nothing.

### `index.error.{gateway_id}`

**Published by:** `index`

**Transport:** `engine_pub`

**Since:** 1.0

pm-index to requestor: the request could not be routed to an index at all.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `accepted` | `bool` | required | — | Always false; present so every reply has the same first key. |
| `reason` | `string` | required | max_len 512 |  |
| `ts_ns` | `int` | required | unit `epoch_nanos` |  |

!!! note

    Distinct from a rejecting ack.

    An unknown index_id means pm-index cannot know which ack topic the caller is waiting on, so it answers on the one topic every index caller subscribes to.

    Once the index is known, a bad symbol or parameter comes back as accepted: false on the specific ack instead.

## Family `log`

### Record types

#### `LogFilter`

A row predicate, applied two ways by the server: evaluated in Python against a freshly persisted row on the live path, and compiled to a parameterised SQL WHERE clause for backfill. One definition with two evaluators is what guarantees a subscriber's backfill and its subsequent live stream contain the same kind of rows - a mismatch would show up as rows appearing or vanishing at the seam. Every field is optional; an empty filter matches everything.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `min_level` | `string` | omitted when unset | max_len 16 | Lowest level to include, e.g. WARNING. |
| `processes` | list of `string` | defaults to `[]` | — | Process names to include; empty means all. |
| `loggers` | list of `string` | defaults to `[]` | — | Logger names to include; empty means all. |
| `sessions` | list of `string` | defaults to `[]` | — | Session ids to include; empty means all. |
| `contains` | `string` | omitted when unset | max_len 256 | Substring the message must contain. |
| `exceptions_only` | `bool` | defaults to `False` | — |  |

#### `LevelCount`

How many rows of one level a NOTIFY subscription has buffered. This was a map on the wire - {"INFO": 3, "ERROR": 1} - which the IDL excludes deliberately (design section 15.4). The key was a value, and a list of records says so: the level is a field, not a key.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `level` | `string` | required | max_len 16 |  |
| `count` | `int` | required | ge 0, unit `dimensionless` |  |

#### `LogRow`

One persisted log line, exactly the columns log_events stores. Carried by both log.event (live) and log.backfill (history) so a viewer sees one row shape at the seam between them.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `seq` | `int` | required | unit `dimensionless` | Monotonic server sequence; the cursor for backfill. |
| `client_ts` | `string` | required | — | Producer wall-clock, ISO-8601 (e.g. 2026-07-29T10:00:00.000Z). |
| `server_ts` | `string` | required | — | Server receive time, ISO-8601; the log_events columns are TEXT. |
| `process` | `string` | required | max_len 64 |  |
| `instance` | `string` | required | max_len 64 | NULL when the producer sent no INSTANCE. |
| `pid` | `int` | required | unit `dimensionless` |  |
| `host` | `string` | required | max_len 128 |  |
| `session` | `string` | required | max_len 64 |  |
| `level` | `string` | required | max_len 16 |  |
| `logger` | `string` | required | max_len 128 |  |
| `module` | `string` | required | max_len 128 | NULL when the producer sent no MODULE. |
| `line` | `int` | required | unit `dimensionless` | NULL when the producer sent no LINE, or one outside int64. |
| `has_exception` | `bool` | required | — |  |
| `truncated` | `bool` | required | — |  |
| `message` | `string` | required | — |  |
| `tpl` | `string` | required | max_len 12 | Log-ledger template id of the call site; set on WARNING+ rows only. |

#### `SubscriptionStatus`

One subscription's live counters, reported by log.status. This is the record that motivated allowing a record inside a record: it carries the subscription's own LogFilter. Flattening that into filter_min_level and friends is the `a_b` flattening section 16.2 argued against, and forbidding depth was a rule broader than its reason - what the generators cannot survive is a cycle, not a level.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `sub_id` | `string` | required | max_len 64 |  |
| `mode` | enum: `STREAM`, `NOTIFY` | required | — |  |
| `filter` | [`LogFilter`](#logfilter) | required | — |  |
| `lease_sec` | `float` | required | unit `dimensionless` |  |
| `lease_remaining_sec` | `float` | required | unit `dimensionless` |  |
| `age_sec` | `float` | required | unit `dimensionless` |  |
| `pending_rows` | `int` | required | unit `dimensionless` |  |
| `pending_count` | `int` | required | unit `dimensionless` |  |
| `sent_rows` | `int` | required | unit `dimensionless` |  |
| `sent_messages` | `int` | required | unit `dimensionless` |  |
| `dropped_rows` | `int` | required | unit `dimensionless` |  |
| `renewals` | `int` | required | unit `dimensionless` |  |

### `log.subscribe`

**Published by:** `log_client`

**Transport:** `engine_pub`

**Since:** 1.0

Subscriber to pm-log-srv: open or replace a leased stream.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `sub_id` | `string` | required | max_len 64 |  |
| `mode` | enum: `STREAM`, `NOTIFY` | defaults to `'STREAM'` | — | STREAM pushes every row; NOTIFY pushes periodic counts. |
| `filter` | [`LogFilter`](#logfilter) | omitted when unset | — |  |
| `backfill_minutes` | `int` | omitted when unset | unit `dimensionless` | Replay this many minutes before the live stream starts. |
| `lease_sec` | `int` | omitted when unset | unit `dimensionless` | How long the subscription survives without a renew. |
| `notify_interval_ms` | `int` | omitted when unset | unit `dimensionless` |  |

!!! note

    Everything past sub_id and mode is omitted when unset rather than sent as a default, which is what the hand-written builder did - the server applies its own defaults and cannot tell an omitted lease_sec from one that happens to equal the default.

**See also:** `log.renew`, `log.unsubscribe`

### `log.renew`

**Published by:** `log_client`

**Transport:** `engine_pub`

**Since:** 1.0

Lease keepalive. The liveness signal: a subscriber that stops renewing is dropped, which is how the server reclaims a viewer that went away without unsubscribing.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `sub_id` | `string` | required | max_len 64 |  |
| `timestamp` | `float` | required | unit `epoch_seconds` |  |

**See also:** `log.lease_expired.{SUB_ID}`

### `log.unsubscribe`

**Published by:** `log_client`

**Transport:** `engine_pub`

**Since:** 1.0

Close a subscription immediately rather than letting it lapse.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `sub_id` | `string` | required | max_len 64 |  |
| `timestamp` | `float` | required | unit `epoch_seconds` |  |

### `log.backfill_request`

**Published by:** `log_client`

**Transport:** `engine_pub`

**Since:** 1.0

Replay the last N minutes of history for one subscription.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `sub_id` | `string` | required | max_len 64 |  |
| `minutes` | `int` | required | gt 0, unit `dimensionless` |  |
| `filter` | [`LogFilter`](#logfilter) | omitted when unset | — | Defaults to the subscription's own filter when omitted. |
| `max_rows` | `int` | omitted when unset | unit `dimensionless` |  |

**See also:** `log.backfill.{SUB_ID}`

### `log.status_request`

**Published by:** `log_client`

**Transport:** `engine_pub`

**Since:** 1.0

Ask for subscription and server diagnostics.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `sub_id` | `string` | required | max_len 64 |  |
| `timestamp` | `float` | required | unit `epoch_seconds` |  |

**See also:** `log.status.{SUB_ID}`

### `log.subscribe_ack.{sub_id}`

**Published by:** `log_server`

**Transport:** `engine_pub`

**Since:** 1.0

Confirm a subscription and echo the terms the server chose.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `accepted` | `bool` | required | — |  |
| `sub_id` | `string` | required | max_len 64 |  |
| `proto` | `string` | required | max_len 16 |  |
| `server` | `string` | required | max_len 64 |  |
| `mode` | enum: `STREAM`, `NOTIFY` | required | — |  |
| `filter` | [`LogFilter`](#logfilter) | required | — |  |
| `lease_sec` | `float` | required | unit `dimensionless` |  |
| `renew_before_sec` | `float` | required | unit `dimensionless` | Renew sooner than this; half the lease. |
| `notify_interval_ms` | `int` | required | unit `dimensionless` |  |
| `last_seq` | `int` | required | unit `dimensionless` |  |
| `backfill_request_id` | `string` | omitted when empty | max_len 64 |  |
| `timestamp` | `float` | required | unit `epoch_seconds` |  |

!!! note

    The filter comes back parsed rather than as sent, so a subscriber can see what the server actually understood - which is where a lenient filter parse would otherwise hide a typo.

### `log.renew_ack.{sub_id}`

**Published by:** `log_server`

**Transport:** `engine_pub`

**Since:** 1.0

Confirm a keepalive and say how long the lease now has.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `accepted` | `bool` | required | — |  |
| `sub_id` | `string` | required | max_len 64 |  |
| `lease_sec` | `float` | required | unit `dimensionless` |  |
| `expires_in_sec` | `float` | required | unit `dimensionless` |  |
| `last_seq` | `int` | required | unit `dimensionless` |  |
| `timestamp` | `float` | required | unit `epoch_seconds` |  |

### `log.unsubscribe_ack.{sub_id}`

**Published by:** `log_server`

**Transport:** `engine_pub`

**Since:** 1.0

Confirm a close, or say there was nothing to close.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `accepted` | `bool` | required | — |  |
| `sub_id` | `string` | required | max_len 64 |  |
| `reason` | `string` | omitted when empty | max_len 256 |  |
| `timestamp` | `float` | required | unit `epoch_seconds` |  |

### `log.status.{sub_id}`

**Published by:** `log_server`

**Transport:** `engine_pub`

**Since:** 1.0

Server and subscription diagnostics, on request.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `sub_id` | `string` | required | max_len 64 |  |
| `server` | `string` | required | max_len 64 |  |
| `proto` | `string` | required | max_len 16 |  |
| `subscribers` | `int` | required | unit `dimensionless` |  |
| `active_backfills` | `int` | required | unit `dimensionless` |  |
| `last_seq` | `int` | required | unit `dimensionless` |  |
| `inbox_dropped` | `int` | required | unit `dimensionless` |  |
| `subscription` | [`SubscriptionStatus`](#subscriptionstatus) | `null` when unset | — |  |
| `timestamp` | `float` | required | unit `epoch_seconds` |  |

!!! note

    subscription is null when the requester has no live subscription - asking for status is legal without one, and null says "you have none" where an absent key would say "the server declined to tell you".

### `log.backfill.{sub_id}`

**Published by:** `log_server`

**Transport:** `engine_pub`

**Since:** 1.0

One chunk of replayed history for a subscription.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `sub_id` | `string` | required | max_len 64 |  |
| `request_id` | `string` | required | max_len 64 |  |
| `chunk` | `int` | required | unit `dimensionless` |  |
| `rows` | list of [`LogRow`](#logrow) | required | — |  |
| `row_count` | `int` | required | unit `dimensionless` |  |
| `done` | `bool` | required | — |  |
| `total_sent` | `int` | required | unit `dimensionless` |  |
| `truncated` | `bool` | required | — |  |
| `last_seq` | `int` | required | unit `dimensionless` |  |
| `msg_no` | `int` | required | unit `dimensionless` | Per-subscription number shared with log.event, from 1; a gap is a lost message. |
| `timestamp` | `float` | required | unit `epoch_seconds` |  |

!!! note

    Chunked because a backfill can be far larger than one message: done marks the last chunk, and truncated says the server stopped at max_rows rather than at the end of history.

    The two are different answers to "why did it stop".

**See also:** `log.backfill_request`, `log.event.{SUB_ID}`

### `log.event.{sub_id}`

**Published by:** `log_server`

**Transport:** `engine_pub`

**Since:** 1.0

A batch of live rows for a STREAM subscription.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `sub_id` | `string` | required | max_len 64 |  |
| `rows` | list of [`LogRow`](#logrow) | required | min_items 1 | Never empty; the server skips a flush with nothing to send. |
| `row_count` | `int` | required | unit `dimensionless` |  |
| `seq_from` | `int` | required | unit `dimensionless` |  |
| `seq_to` | `int` | required | unit `dimensionless` |  |
| `server_last_seq` | `int` | required | unit `dimensionless` |  |
| `dropped` | `int` | required | unit `dimensionless` | Lifetime rows the server shed for this subscription, not this batch. Messages lost in transport show as msg_no gaps instead. |
| `msg_no` | `int` | required | unit `dimensionless` | Per-subscription number shared with log.backfill, from 1; a gap is a lost message. |
| `timestamp` | `float` | required | unit `epoch_seconds` |  |

**See also:** `log.notify.{SUB_ID}`

### `log.notify.{sub_id}`

**Published by:** `log_server`

**Transport:** `engine_pub`

**Since:** 1.0

Periodic counts for a NOTIFY subscription: how much happened, without the rows.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `sub_id` | `string` | required | max_len 64 |  |
| `count` | `int` | required | unit `dimensionless` |  |
| `levels` | list of [`LevelCount`](#levelcount) | required | — |  |
| `last_seq` | `int` | required | unit `dimensionless` |  |
| `server_last_seq` | `int` | required | unit `dimensionless` |  |
| `timestamp` | `float` | required | unit `epoch_seconds` |  |

!!! note

    levels was a map keyed by level name.

    It is a list of records now - the key was a value, and design section 15.4 says a spec that appears to need a map is describing a message that should have been this.

### `log.lease_expired.{sub_id}`

**Published by:** `log_server`

**Transport:** `engine_pub`

**Since:** 1.0

The subscription was reaped for want of a renew.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `sub_id` | `string` | required | max_len 64 |  |
| `reason` | `string` | required | max_len 256 |  |
| `lease_sec` | `float` | required | unit `dimensionless` |  |
| `dropped_rows` | `int` | required | unit `dimensionless` |  |
| `timestamp` | `float` | required | unit `epoch_seconds` |  |

!!! note

    Published on the off-chance the subscriber is alive but wedged: nothing about a crashed process is visible on a PUB socket, so this tells a client that is in fact listening that it must re-subscribe rather than wait for rows that will never come.

### `log.error.{sub_id}`

**Published by:** `log_server`

**Transport:** `engine_pub`

**Since:** 1.0

A control request was rejected, with a machine-readable code.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `accepted` | `bool` | required | — | Always false; present so every reply has the same first key. |
| `sub_id` | `string` | required | max_len 64 |  |
| `code` | `string` | required | max_len 32 |  |
| `reason` | `string` | required | max_len 512 |  |
| `timestamp` | `float` | required | unit `epoch_seconds` |  |

### `log.server_state`

**Published by:** `log_server`

**Transport:** `engine_pub`

**Since:** 1.0

Periodic server heartbeat and configuration, broadcast to everyone rather than addressed - it is how a viewer finds the server at all.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `server` | `string` | required | max_len 64 |  |
| `instance_id` | `string` | required | max_len 32 | Random, new at every server start. `last_seq` continues across restarts, so this is how a subscriber recognises a restarted server and re-subscribes (its subscription did not survive). |
| `state` | enum: `UP`, `DOWN` | required | — |  |
| `proto` | `string` | required | max_len 16 |  |
| `pub_addr` | `string` | required | max_len 128 |  |
| `pull_addr` | `string` | required | max_len 128 |  |
| `subscribers` | `int` | required | unit `dimensionless` |  |
| `active_backfills` | `int` | required | unit `dimensionless` |  |
| `last_seq` | `int` | required | unit `dimensionless` |  |
| `inbox_dropped` | `int` | required | unit `dimensionless` |  |
| `default_lease_sec` | `float` | required | unit `dimensionless` |  |
| `timestamp` | `float` | required | unit `epoch_seconds` |  |

## Family `news`

### `news.event`

**Published by:** `market_sim`

**Transport:** `sim_pub`

**Since:** 1.0

pm-market-sim to everyone: one headline, or a change in what an earlier one is known to be (a rumour confirmed or retracted).

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `id` | `string` | required | max_len 32 |  |
| `ts_ns` | `int` | required | unit `epoch_nanos` |  |
| `scope` | enum: `SYMBOL`, `SECTOR`, `MARKET` | required | — |  |
| `targets` | list of `string` | required | — | Symbols (SYMBOL) or sector names (SECTOR); empty for MARKET. |
| `kind` | enum: `EARNINGS`, `GUIDANCE`, `MNA`, `REGULATORY`, `PRODUCT`, `LEGAL`, `MANAGEMENT`, `MACRO`, `OPERATIONS`, `RESEARCH`, `CONTRACT`, `ESG` | required | — |  |
| `status` | enum: `RUMOUR`, `CONFIRMED`, `RETRACTED` | required | — |  |
| `headline` | `string` | required | max_len 200 |  |
| `sentiment` | `float` | required | ge -1, le 1, unit `dimensionless` | Tone of the news, -1 (bad) to 1 (good); not its size. |
| `credibility` | `float` | omitted when unset | ge 0, le 1, unit `dimensionless` | How believable a rumour is; absent on confirmed news. |
| `related_id` | `string` | defaults to `''` | max_len 32 | The rumour a CONFIRMED or RETRACTED event resolves. |

!!! note

    A rumour comes first with status RUMOUR and a credibility; when it resolves, a second event with a new id carries status CONFIRMED or RETRACTED and points back with `related_id`.

    A confirmation is when the value moves; a retraction moves nothing.

    Published on pm-market-sim's PUB socket; the API gateway relays it to every key and pm-ticker shows it.

**See also:** `sim.value`

## Family `order`

### Record types

#### `OcoLeg`

One side of an OCO pair. It has no symbol or quantity of its own: both legs trade the same instrument in the same size, and the OCO carries those. That is what makes it a different record from a combo leg, which does own a symbol and a quantity.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `side` | enum: `BUY`, `SELL` | required | — |  |
| `order_type` | enum: `MARKET`, `LIMIT`, `STOP`, `STOP_LIMIT`, `FOK`, `ICEBERG`, `IOC`, `TRAILING_STOP` | required | — |  |
| `price_ticks` | `ticks` | omitted when unset | unit `ticks` | Limit price in engine ticks. Absent for a leg with none. The scale is `order.oco.tick_decimals`: both legs trade one instrument, so one scale covers the pair. |
| `stop_price_ticks` | `ticks` | omitted when unset | unit `ticks` |  |
| `trail_offset_ticks` | `ticks` | omitted when unset | unit `ticks` |  |

#### `ComboLeg`

One leg of a combo. Unlike an OcoLeg it owns a symbol and a quantity: the legs of a combo trade different instruments, in sizes that need not match. That is why the two are separate types rather than one shared `leg` - an early draft of design section 15 assumed they could be merged and was wrong.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `symbol` | `string` | required | max_len 16 |  |
| `side` | enum: `BUY`, `SELL` | required | — |  |
| `order_type` | enum: `MARKET`, `LIMIT`, `STOP`, `STOP_LIMIT`, `FOK`, `ICEBERG`, `IOC`, `TRAILING_STOP` | required | — |  |
| `quantity` | `int` | required | gt 0, unit `shares` |  |
| `tick_decimals` | `int` | required | ge 0, le 8, unit `dimensionless` | Decimal scale for this leg's tick prices; 1 tick = 10^-tick_decimals. Per leg rather than on the combo, because a combo's legs trade different instruments and two instruments need not share a scale - which is exactly the distinction that makes ComboLeg a separate record from OcoLeg. The engine refuses a combo with a priced leg whose scale is not that leg's symbol's. |
| `price_ticks` | `ticks` | `null` when unset | unit `ticks` | Limit price in engine ticks; null for a leg with none. |
| `stop_price_ticks` | `ticks` | `null` when unset | unit `ticks` |  |
| `smp_action` | enum: `NONE`, `CANCEL_AGGRESSOR`, `CANCEL_RESTING`, `CANCEL_BOTH` | `null` when unset | — | Null means the client did not specify SMP, which is distinct from an explicit NONE. Combo-level in the ALF protocols, so every leg carries the same value. |

#### `OrderDisplay`

One resting order as the engine reports it in an `order.orders` snapshot, in display units. It is `Order.to_dict()` with price, stop_price and trail_offset converted from ticks to display money - the projection `order_to_display_dict` builds so an operator reads prices in the same money the book shows, not raw ticks. `timestamp` is carried through as `ts_ns` unconverted (AR-0.3b): unlike price, a raw nanosecond integer is exactly what a post-mortem needs to compare against `trade.executed.ts_ns` and the rest of the wire's ordering convention, and converting it to seconds here would only have to be undone by anything that wanted to compare it. `spec/messages/index.yaml`'s family made the same call for the same reason in AR-0.3; this type was out of scope for that pass (it is not part of the index family) and CP-0's own checklist item 3 is what caught it being left behind. Gateway_id is not included here; it is topic-only (part of the message topic as order.orders.{gateway_id}, not part of the record). The record contains the order state (id, symbol, side, etc.) exactly as Order.to_dict() produces, minus gateway_id; the eleven nullable ones ride as null when unset.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `id` | `string` | required | max_len 64 | Engine order id; a UUID string. |
| `symbol` | `string` | required | max_len 16 |  |
| `side` | enum: `BUY`, `SELL` | required | — |  |
| `order_type` | enum: `MARKET`, `LIMIT`, `STOP`, `STOP_LIMIT`, `FOK`, `ICEBERG`, `IOC`, `TRAILING_STOP` | required | — |  |
| `tif` | enum: `DAY`, `GTC`, `ATO`, `ATC` | required | — |  |
| `quantity` | `int` | required | gt 0, unit `shares` | Total original quantity. |
| `remaining_qty` | `int` | required | ge 0, unit `shares` | Quantity yet to be filled. |
| `trail_offset` | `float` | `null` when unset | unit `display_price` | TRAILING_STOP: trail distance, in display money. |
| `oco_group_id` | `string` | `null` when unset | max_len 64 |  |
| `ts_ns` | `int` | required | ge 0, unit `epoch_nanos` | Client-supplied submission time (Order.timestamp, unconverted). NOT the book's time priority key - see arrival_seq. AR-0.3b: previously named "timestamp" and expressed as a seconds-based float; see OrderDisplay's type doc for why that was out of step with the rest of the wire and got fixed here rather than left as the one field of that kind outside log.yaml. |
| `status` | enum: `NEW`, `PARTIAL`, `FILLED`, `CANCELLED`, `REJECTED`, `EXPIRED` | required | — |  |
| `price` | `float` | `null` when unset | unit `display_price` | Limit price in display money. Null for MARKET, which has none. |
| `stop_price` | `float` | `null` when unset | unit `display_price` | STOP / STOP_LIMIT / TRAILING_STOP trigger. |
| `visible_qty` | `int` | `null` when unset | unit `shares` | ICEBERG: fixed peak size. |
| `displayed_qty` | `int` | `null` when unset | unit `shares` | ICEBERG: current visible slice on the book. |
| `smp_action` | enum: `NONE`, `CANCEL_AGGRESSOR`, `CANCEL_RESTING`, `CANCEL_BOTH` | `null` when unset | — | Self-match prevention. Null means the client did not specify SMP at all, distinct from an explicit NONE. See SmpAction's docstring. |
| `combo_parent_id` | `string` | `null` when unset | max_len 64 |  |
| `leg_index` | `int` | `null` when unset | unit `dimensionless` | Position in the parent combo's legs, 0-based. |
| `origin` | enum: `ORDER`, `QUOTE`, `IMPLIED` | defaults to `'ORDER'` | — | Defaulted rather than nullable: to_dict always supplies ORDER. |
| `is_seed` | `bool` | defaults to `False` | — | True when this order was created by config-driven startup seeding (market_maker_quotes / market_maker_combos in the engine config) rather than a live gateway submission. Purely observational — nothing in the engine branches on it; origin still governs routing. Lets a post-mortem tell a config bootstrap apart from real participant activity without depending on id-naming conventions. Absent on records written before this field existed. |
| `quote_id` | `string` | `null` when unset | max_len 64 |  |
| `client_tag` | `string` | `null` when unset | max_len 64 | Client correlation tag, echoed on every lifecycle event. |
| `arrival_seq` | `int` | defaults to `0` | unit `dimensionless` | Engine-assigned monotonic arrival sequence; 0 = unassigned. |

#### `PriceLevelOrder`

One resting order as reported by order.price_level_orders — the same projection as OrderDisplay (order_to_display_dict, including its ts_ns field — see OrderDisplay's doc for why that one is not converted to display units the way price/stop_price/trail_offset are), with one field added: gateway_id. OrderDisplay can leave gateway_id topic-only because an order.orders reply is always about a single, already-known gateway; a price_level_orders reply spans every gateway resting at a symbol/price, so each record must say whose order it is. The generator has no type-extension mechanism, so this duplicates OrderDisplay's field list rather than referencing it — keep the two in sync by hand if OrderDisplay's fields change.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 | Owning gateway — the one piece of information OrderDisplay omits because its own topic already says it. |
| `id` | `string` | required | max_len 64 | Engine order id; a UUID string. |
| `symbol` | `string` | required | max_len 16 |  |
| `side` | enum: `BUY`, `SELL` | required | — |  |
| `order_type` | enum: `MARKET`, `LIMIT`, `STOP`, `STOP_LIMIT`, `FOK`, `ICEBERG`, `IOC`, `TRAILING_STOP` | required | — |  |
| `tif` | enum: `DAY`, `GTC`, `ATO`, `ATC` | required | — |  |
| `quantity` | `int` | required | gt 0, unit `shares` | Total original quantity. |
| `remaining_qty` | `int` | required | ge 0, unit `shares` | Quantity yet to be filled. |
| `trail_offset` | `float` | `null` when unset | unit `display_price` | TRAILING_STOP: trail distance, in display money. |
| `oco_group_id` | `string` | `null` when unset | max_len 64 |  |
| `ts_ns` | `int` | required | ge 0, unit `epoch_nanos` | Client-supplied submission time (Order.timestamp, unconverted). NOT the book's time priority key - see arrival_seq. AR-0.3b: previously named "timestamp" and expressed as a seconds-based float; see OrderDisplay's type doc for why that was out of step with the rest of the wire and got fixed here rather than left as the one field of that kind outside log.yaml. |
| `status` | enum: `NEW`, `PARTIAL`, `FILLED`, `CANCELLED`, `REJECTED`, `EXPIRED` | required | — |  |
| `price` | `float` | `null` when unset | unit `display_price` | Limit price in display money. Null for MARKET, which has none. |
| `stop_price` | `float` | `null` when unset | unit `display_price` | STOP / STOP_LIMIT / TRAILING_STOP trigger. |
| `visible_qty` | `int` | `null` when unset | unit `shares` | ICEBERG: fixed peak size. |
| `displayed_qty` | `int` | `null` when unset | unit `shares` | ICEBERG: current visible slice on the book. |
| `smp_action` | enum: `NONE`, `CANCEL_AGGRESSOR`, `CANCEL_RESTING`, `CANCEL_BOTH` | `null` when unset | — | Self-match prevention. Null means the client did not specify SMP at all, distinct from an explicit NONE. See SmpAction's docstring. |
| `combo_parent_id` | `string` | `null` when unset | max_len 64 |  |
| `leg_index` | `int` | `null` when unset | unit `dimensionless` | Position in the parent combo's legs, 0-based. |
| `origin` | enum: `ORDER`, `QUOTE`, `IMPLIED` | defaults to `'ORDER'` | — | Defaulted rather than nullable: to_dict always supplies ORDER. |
| `is_seed` | `bool` | defaults to `False` | — | True when this order was created by config-driven startup seeding (market_maker_quotes / market_maker_combos in the engine config) rather than a live gateway submission. Purely observational — nothing in the engine branches on it; origin still governs routing. Lets a post-mortem tell a config bootstrap apart from real participant activity without depending on id-naming conventions. Absent on records written before this field existed. |
| `quote_id` | `string` | `null` when unset | max_len 64 |  |
| `client_tag` | `string` | `null` when unset | max_len 64 | Client correlation tag, echoed on every lifecycle event. |
| `arrival_seq` | `int` | defaults to `0` | unit `dimensionless` | Engine-assigned monotonic arrival sequence; 0 = unassigned. |

### `execution_report` (no bus topic)

**Published by:** `gateway`

**Transport:** `balf`

**Since:** 1.0

Private per-order fill notification, sent to the gateway session that owns the order. Both sides of a match receive their own report.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `client_order_id` | `int` | required | unit `dimensionless` | Echoed from the original NEW_ORDER so a client can correlate. |
| `order_id` | `int` | required | unit `dimensionless` | Session-scoped BALF order id assigned by the gateway. A u64 on the wire, not a string - this is the field the reference example got wrong. |
| `fill_price` | `float` | required | gt 0, unit `display_price` | Execution price in display money. On the wire it is an i64 scaled by the fixed BALF PRICE_SCALE of 10^8, never by the instrument's tick_decimals. |
| `fill_qty` | `int` | required | gt 0, unit `shares` | Quantity matched in this event, not cumulatively. |
| `remaining_qty` | `int` | required | ge 0, unit `shares` | Unfilled quantity after this fill; zero means the order is done. |
| `timestamp_ns` | `int` | required | ge 0, unit `epoch_nanos` | Trade time in nanoseconds since the Unix epoch. |
| `symbol` | `string` | required | max_len 8, pattern `^[A-Z0-9._]+$` | Instrument, echoed for convenience; matches the original order. |
| `side` | enum: `BUY`, `SELL` | required | — | Side of the filled order. |
| `status` | enum: `PARTIAL`, `FILLED` | required | — | Whether this fill completed the order. Only these two values exist on BALF - there is no NEW or CANCELLED execution report. |

!!! note

    Sent for every partial or full fill, so a single order may produce several.

    remaining_qty reaching zero is what marks the order done; status FILLED says the same thing and the two must agree.

**See also:** `trade.executed`

### `stop_triggered` (no bus topic)

**Published by:** `gateway`

**Transport:** `balf`

**Since:** 1.3

A stop, stop-limit or trailing stop of this session has fired. Sent before the order's own execution reports, so a client knows why its stop traded -- the FIX analogue is ExecType=L.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `client_order_id` | `int` | required | unit `dimensionless` | Echoed from the original NEW_ORDER. |
| `order_id` | `int` | required | unit `dimensionless` | Session-scoped BALF order id assigned by the gateway. |
| `stop_price` | `float` | required | gt 0, unit `display_price` | The trigger price it fired at (a trailing stop's ratcheted one), in display money; i64 x 10^8 on the wire. |
| `trigger_price` | `float` | required | ge 0, unit `display_price` | The price of the trade that reached the trigger; 0 when the last price came from a restart. |
| `symbol` | `string` | required | max_len 8, pattern `^[A-Z0-9._]+$` |  |
| `order_type` | enum: `STOP`, `STOP_LIMIT`, `TRAILING_STOP` | required | — | The order as it was armed (NEW_ORDER's order_type codes). |
| `becomes` | enum: `MARKET`, `LIMIT` | required | — | STOP and TRAILING_STOP become MARKET; STOP_LIMIT becomes LIMIT. |

**See also:** `order.triggered.{GW_ID}`, `execution_report`

### `order.ack.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Acknowledge acceptance or rejection of a new order, addressed to the gateway that submitted it.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `order_id` | `string` | required | max_len 64 |  |
| `accepted` | `bool` | required | — |  |
| `reason` | `string` | defaults to `''` | max_len 256 | Rejection detail; empty when accepted. |
| `reject_code` | enum: `MALFORMED_MESSAGE`, `MISSING_FIELD`, `INVALID_VALUE`, `UNSUPPORTED_FIELD`, `AUTH_REQUIRED`, `AUTH_FAILED`, `ROLE_DENIED`, `NOT_OWNER`, `RATE_LIMITED`, `GATEWAY_NOT_CONFIGURED`, `UNKNOWN_SYMBOL`, `SYMBOL_NOT_READY`, `TICK_VIOLATION`, `LOT_VIOLATION`, `PRICE_OUT_OF_RANGE`, `QTY_OUT_OF_RANGE`, `COLLAR_BREACH`, `MAX_ORDER_QTY`, `MAX_ORDER_VALUE`, `POSITION_LIMIT`, `KILL_SWITCH_ACTIVE`, `MARKET_CLOSED`, `SESSION_NOT_PERMITTED`, `INSTRUMENT_HALTED`, `CIRCUIT_BREAKER_ACTIVE`, `ORDER_NOT_FOUND`, `ORDER_ALREADY_TERMINAL`, `AMEND_NOT_PERMITTED`, `DUPLICATE_ORDER`, `INSUFFICIENT_LIQUIDITY`, `SELF_MATCH_PREVENTED`, `INTERNAL_ERROR`, `UNKNOWN` | omitted when unset | — | Machine-readable rejection classification, stable across every order-entry transport (ALF, BALF, REST) and every layer (gateway-local validation and engine-side business rules). Absent when accepted; present on every rejection. The human-readable detail rides in reason; this field never carries data values. New members may be added; existing members are never removed or renamed. A client must treat an unrecognised code as UNKNOWN. |
| `ts_ns` | `int` | omitted when unset | ge 0, unit `epoch_nanos` | The engine's clock when it decided this order's fate (accepted or refused), in Unix epoch nanoseconds from the same strictly increasing source as trade.executed.ts_ns, so an ack sorts against the prints around it. Absent on a record written before the field existed. |
| `symbol` | `string` | omitted when unset | max_len 16 |  |
| `side` | `string` | omitted when unset | max_len 8 |  |
| `order_type` | `string` | omitted when unset | max_len 16 |  |
| `tif` | `string` | omitted when unset | max_len 8 |  |
| `qty` | `int` | omitted when unset | unit `shares` |  |
| `price` | `float` | omitted when unset | unit `display_price` | Absent for a MARKET order, which has no limit price. |
| `stop_price` | `float` | omitted when unset | unit `display_price` | STOP / STOP_LIMIT / TRAILING_STOP trigger. Absent for a type that carries none. |
| `visible_qty` | `int` | omitted when unset | unit `shares` | ICEBERG: fixed peak size. Absent for a type that carries none. |
| `trail_offset` | `float` | omitted when unset | unit `display_price` | TRAILING_STOP: trail distance, in display money. Absent for a type that carries none. |
| `smp_action` | enum: `NONE`, `CANCEL_AGGRESSOR`, `CANCEL_RESTING`, `CANCEL_BOTH` | omitted when unset | — | Self-match prevention. Null means the client did not specify SMP at all, distinct from an explicit NONE. See SmpAction's docstring. |
| `client_tag` | `string` | omitted when unset | max_len 64 |  |
| `request_tag` | `string` | omitted when unset | max_len 64 | Client correlation tag for this request, echoed on the resulting event or rejection. Distinct from the target order's client_tag, which identifies the order rather than the request acting on it. A client may have several requests outstanding against one order. |
| `request` | enum: `NEW`, `CANCEL`, `AMEND` | omitted when unset | — | Which request this ack answers: a new order (accepted or refused), or a cancel or amend the engine refused (an accepted cancel or amend is answered by order.cancelled or order.amended instead). A refused CANCEL or AMEND leaves the order it targets as it was, still resting; only a refused NEW order ends as REJECTED. request_tag cannot tell them apart, because a cancel or amend carries one only when the client set it. The engine sets this on every order.ack. |
| `oco_group_id` | `string` | omitted when unset | max_len 64 |  |
| `combo_parent_id` | `string` | omitted when unset | max_len 64 |  |
| `quote_id` | `string` | omitted when unset | max_len 64 |  |
| `leg_index` | `int` | omitted when unset | unit `dimensionless` |  |
| `is_seed` | `bool` | defaults to `False` | — | True when this order was created by config-driven startup seeding rather than a live gateway submission. See OrderDisplay.is_seed (above) for the full rationale; this is the ack-time echo of the same fact. A seeded order has no order.new (the engine made it, no gateway sent it), so its order.ack is the first audit-visible event for it; a live order's order.new is echoed into the trail first. |
| `tick_decimals` | `int` | omitted when unset | ge 0, le 9, unit `dimensionless` | Decimal scale of the `*_ticks` prices in this message (1 tick = 10^-tick_decimals) -- the symbol's. Every message that carries a tick price carries its scale, so a reader of one line, or of a window of the trail that begins long after the book snapshot that declared it, can turn it into money without guessing. Absent when the message carries no tick price. |
| `price_ticks` | `ticks` | omitted when unset | unit `ticks` | `price` in engine ticks. Canonical; the float beside it is for display. Scale: the symbol's tick_decimals. |
| `stop_price_ticks` | `ticks` | omitted when unset | unit `ticks` | `stop_price` in engine ticks. Canonical; the float beside it is for display. Scale: the symbol's tick_decimals. |
| `trail_offset_ticks` | `ticks` | omitted when unset | unit `ticks` | `trail_offset` in engine ticks. Canonical; the float beside it is for display. Scale: the symbol's tick_decimals. |

!!! note

    The order-detail fields are present only when the engine had the order to hand; on a rejection before lookup they are absent.

    reason is empty on an acceptance.

**See also:** `order.fill.{GW_ID}`, `order.new`

### `order.fill.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Private fill notification for one order, addressed to the gateway that owns it. The public counterpart is trade.executed.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `order_id` | `string` | required | max_len 64 |  |
| `fill_qty` | `int` | required | unit `shares` |  |
| `fill_price` | `float` | required | unit `display_price` |  |
| `remaining_qty` | `int` | required | unit `shares` |  |
| `status` | enum: `PARTIAL`, `FILLED` | required | — | Whether this fill completed the order. The same two values BALF's execution_report uses, and the same vocabulary as order.new.status - there is one name for an order state across the system. This was the only status field the spec left as an unconstrained string, and it drifted: six publish sites derived the value from OrderStatus and sent PARTIAL while the continuous-matching hot path and _publish_amend_rematch sent PARTIAL_FILL, so a fill on a quote leg reported a different status from a fill on an ordinary order. Nothing in the system ever branched on PARTIAL_FILL - every consumer passed it through - so the two outliers were corrected rather than the six. BREAKING for anything matching the string: the ALF FILL line, the REST order cache and a bot written against docs-design/EduMatcher-AI-trading-bot-v2.md all carried PARTIAL_FILL verbatim. Nothing reads the old spelling any more, pm-audit-replay included - a log containing it does not describe a wire this build speaks. |
| `symbol` | `string` | omitted when unset | max_len 16 |  |
| `side` | `string` | omitted when unset | max_len 8 |  |
| `order_type` | `string` | omitted when unset | max_len 16 |  |
| `tif` | `string` | omitted when unset | max_len 8 |  |
| `qty` | `int` | omitted when unset | unit `shares` |  |
| `price` | `float` | omitted when unset | unit `display_price` |  |
| `client_tag` | `string` | omitted when unset | max_len 64 |  |
| `oco_group_id` | `string` | omitted when unset | max_len 64 |  |
| `combo_parent_id` | `string` | omitted when unset | max_len 64 |  |
| `quote_id` | `string` | omitted when unset | max_len 64 |  |
| `leg_index` | `int` | omitted when unset | unit `dimensionless` |  |
| `is_seed` | `bool` | defaults to `False` | — | True when this order was created by config-driven startup seeding rather than a live gateway submission. See OrderDisplay.is_seed for the full rationale; carried here too so a fill reached after the originating order.ack has rotated out of the audit log still says whether the filled order was a config seed. |
| `ts_ns` | `int` | omitted when unset | ge 0, unit `epoch_nanos` | The match time of the trade behind this fill, in Unix epoch nanoseconds: identical to trade.executed.ts_ns (the last trade, when a sweep was coalesced into one fill). A fill and the print it reports carry one clock read. Absent on a record written before the field existed. |
| `trade_ids` | list of `string` | defaults to `[]` | — | The public trade.executed id(s) that composed this fill event. Usually one; more than one when an aggressor swept several resting orders and the engine coalesced them into a single VWAP fill (H5/H6). Every current call site only publishes order_fill from a real trade, so in practice this is never empty; it is typed as a list (not required) defensively, for a fill notification that might one day exist without one. Lets a reader link a private fill to the public trade tape without re-deriving the join. |
| `liquidity_flag` | enum: `MAKER`, `TAKER`, `AUCTION` | omitted when unset | — | Derived from the trade's aggressor side: the aggressor is the TAKER and the resting side the MAKER; both sides of an uncross print are AUCTION (same derivation as drop_copy.yaml::liquidity_flag). Nullable/omit_when_none for the same reason trade_ids is typed as an empty-able list: every current call site only publishes order_fill from a real trade, so this is never actually absent today, but nothing enforces that a future fill notification always has a trade behind it. |
| `fill_notional_ticks` | `int` | omitted when unset | ge 0, unit `notional_ticks` | Σ price_ticks × quantity of the trades in `trade_ids`: the fill's money exactly (`fill_price` is its VWAP, rounded for display). |
| `cum_qty` | `int` | omitted when unset | ge 0, unit `shares` | Quantity the order has filled in all, this fill included. |
| `cum_notional_ticks` | `int` | omitted when unset | ge 0, unit `notional_ticks` | Σ price_ticks × quantity of every fill of the order so far; with `cum_qty`, the exact average price. |

**See also:** `trade.executed`

### `order.cancelled.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Confirm that a resting order has been cancelled.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `order_id` | `string` | required | max_len 64 |  |
| `symbol` | `string` | omitted when unset | max_len 16 | Instrument this order belonged to. The engine has always had this at the publish site (the cancelled Order's own .symbol); it was simply never carried on the wire, which made order.cancelled invisible to a --symbol filter (AR-0.2). Nullable/omit_when_none, like old_price/old_qty on order.amended below, so archived records written before this field existed still parse. |
| `client_tag` | `string` | omitted when unset | max_len 64 |  |
| `request_tag` | `string` | omitted when unset | max_len 64 | Client correlation tag for this cancel request. Engine-initiated cancels publish with request_tag=null. |
| `cancel_reason` | enum: `SELF_MATCH_PREVENTED`, `INSUFFICIENT_LIQUIDITY`, `KILL_SWITCH`, `CIRCUIT_BREAKER_HALT`, `GATEWAY_DISCONNECT`, `ADMIN_CANCEL_SYMBOL`, `QUOTE_REPLACED`, `QUOTE_LEG_FILLED`, `COMBO_FAILED` | omitted when unset | — | Why the exchange cancelled this order, when the exchange decided it rather than the client. Null for a client-requested cancel, and for engine-initiated cancels whose cause is not yet classified - so request_tag=null together with cancel_reason=null still means "the exchange did this, cause unstated". Deliberately not the same vocabulary as order_ack.reject_code: a cancel is not a rejection, and most reject codes can never apply to one. COMBO_FAILED: this order was a leg of an all-or-none combo that failed because another leg ended without filling; the exchange cancelled the legs still resting. New members may be added; existing members are never removed or renamed. A client must ignore a value it does not recognise. |
| `oco_group_id` | `string` | omitted when unset | max_len 64 |  |
| `combo_parent_id` | `string` | omitted when unset | max_len 64 |  |
| `quote_id` | `string` | omitted when unset | max_len 64 |  |
| `leg_index` | `int` | omitted when unset | unit `dimensionless` |  |
| `command_id` | `string` | omitted when unset | max_len 64 | The admin/kill-switch command_id (see system.admin_action) that caused this cancel, when one exists — lets a post-mortem join this event back to the exact command that triggered it. Null for a client-requested cancel and for engine-initiated cancels with no originating command (e.g. self-match prevention, insufficient liquidity, a quote leg cancelled because its sibling filled). |
| `remaining_qty` | `int` | omitted when unset | ge 0, unit `shares` | Quantity left unfilled when the order was cancelled. |
| `cum_qty` | `int` | omitted when unset | ge 0, unit `shares` | Quantity the order had filled before it was cancelled. |

### `order.expired.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

An order has expired because its time-in-force window ended. The optional reason distinguishes auction-only expiry from end-of-day expiry while remaining compatible with existing consumers. A sweep publishes its orders in (gateway_id, order_id) order, per symbol book, so the sequence does not depend on how the book was built (arrival order live, price priority after a restart).

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `order_id` | `string` | required | max_len 64 |  |
| `symbol` | `string` | omitted when unset | max_len 16 | Instrument this order belonged to. Same AR-0.2 rationale as order.cancelled.symbol above - the engine already has it at the publish site, it was simply never carried. |
| `client_tag` | `string` | omitted when unset | max_len 64 |  |
| `oco_group_id` | `string` | omitted when unset | max_len 64 |  |
| `combo_parent_id` | `string` | omitted when unset | max_len 64 |  |
| `quote_id` | `string` | omitted when unset | max_len 64 |  |
| `leg_index` | `int` | omitted when unset | unit `dimensionless` |  |
| `remaining_qty` | `int` | omitted when unset | ge 0, unit `shares` | Quantity left unfilled when the order expired. |
| `cum_qty` | `int` | omitted when unset | ge 0, unit `shares` | Quantity the order had filled before it expired. |
| `reason` | `string` | omitted when unset | — | Why the order expired: "Opening auction ended", "Closing auction ended", or "Trading day ended". |

### `order.triggered.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.3

A stop, stop-limit or trailing stop has fired: the trade that reached its trigger, and what the order became. Published before the order's own fills, so a client knows why its stop traded -- the FIX analogue is ExecType=L.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `order_id` | `string` | required | max_len 64 |  |
| `symbol` | `string` | required | max_len 16 |  |
| `order_type` | enum: `STOP`, `STOP_LIMIT`, `TRAILING_STOP` | required | — | The order as it was armed. |
| `tick_decimals` | `int` | omitted when unset | ge 0, le 9, unit `dimensionless` | Decimal scale of the `*_ticks` prices in this message (1 tick = 10^-tick_decimals) -- the symbol's. Every message that carries a tick price carries its scale, so a reader of one line, or of a window of the trail that begins long after the book snapshot that declared it, can turn it into money without guessing. Absent when the message carries no tick price. |
| `stop_price_ticks` | `ticks` | required | unit `ticks` | The trigger price it fired at (a trailing stop's ratcheted one). |
| `trigger_trade_id` | `string` | omitted when unset | max_len 64 | The trade that reached the trigger; absent when the last price came from a restart. |
| `trigger_price_ticks` | `ticks` | omitted when unset | unit `ticks` | That trade's price. |
| `becomes` | enum: `MARKET`, `LIMIT` | required | — | STOP and TRAILING_STOP become MARKET; STOP_LIMIT becomes LIMIT at its limit. |
| `client_tag` | `string` | omitted when unset | max_len 64 |  |

**See also:** `order.fill.{GW_ID}`, `engine.trace.{SYMBOL}`

### `engine.trace.{symbol}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.3

What the book did that no trade or order message shows, for the audit trail (no gateway forwards it): an order resting or arming and the place in the queue it got, an iceberg refilling its slice at the back of its level, a trailing stop ratcheting its trigger. A replay can then compare its model of priority and of trailing triggers with the engine's own, instead of inferring them. Three kinds say why the engine decided (S36): UNCROSS_PRICE (which rule chose an uncross's price, among which tied prices), AON_PREFLIGHT (per leg of an all-or-none combo, what could fill, and whether the combo matches, rests or is rejected) and SMP_DECISION (the same-gateway pair self-match prevention met, and the policy applied).

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `symbol` | `string` | required | max_len 16 |  |
| `kind` | enum: `RESTED`, `ICEBERG_REFILL`, `TRAILING_RATCHET`, `UNCROSS_PRICE`, `AON_PREFLIGHT`, `SMP_DECISION` | required | — |  |
| `order_id` | `string` | omitted when unset | max_len 64 | The order the record is about; SMP_DECISION: the order whose policy applied (the aggressor; in an uncross the bid, unless only the ask has a policy). |
| `priority_seq` | `int` | omitted when unset | ge 0, unit `dimensionless` |  |
| `displayed_qty` | `int` | omitted when unset | ge 0, unit `shares` | ICEBERG_REFILL: the new visible slice. |
| `tick_decimals` | `int` | omitted when unset | ge 0, le 9, unit `dimensionless` | Decimal scale of the `*_ticks` prices in this message (1 tick = 10^-tick_decimals) -- the symbol's. Every message that carries a tick price carries its scale, so a reader of one line, or of a window of the trail that begins long after the book snapshot that declared it, can turn it into money without guessing. Absent when the message carries no tick price. |
| `stop_price_ticks` | `ticks` | omitted when unset | unit `ticks` | TRAILING_RATCHET: the new trigger. |
| `last_price_ticks` | `ticks` | omitted when unset | unit `ticks` | TRAILING_RATCHET: the trade price that moved it. |
| `auction_id` | `string` | omitted when unset | max_len 32 | UNCROSS_PRICE: the uncross, as on its `auction.result`. |
| `eq_price_ticks` | `ticks` | omitted when unset | unit `ticks` | UNCROSS_PRICE: the price the uncross runs at (it prints nothing there when `eq_qty` is 0: SMP or an OCO pair took the whole overlap). |
| `eq_qty` | `int` | omitted when unset | ge 0, unit `shares` | UNCROSS_PRICE: the executable quantity at that price. |
| `surplus` | `int` | omitted when unset | ge 0, unit `shares` | UNCROSS_PRICE: the unmatched quantity at that price. |
| `rule` | enum: `VOLUME`, `SURPLUS`, `LOWEST_PRICE`, `OVERRIDE` | omitted when unset | — | UNCROSS_PRICE: what decided -- the most volume (one price had it), then the least surplus among those, then the lowest price; OVERRIDE when the price was imposed (closing backstop, ADMIN_MANUAL). |
| `tied_prices_ticks` | list of `int` | omitted when empty | — | UNCROSS_PRICE: the prices still tied when `rule` decided, lowest first (one price for VOLUME; the most-volume prices for SURPLUS; those with the least surplus too for LOWEST_PRICE). In ticks. |
| `combo_id` | `string` | omitted when unset | max_len 64 | AON_PREFLIGHT: the client's combo id. |
| `leg_index` | `int` | omitted when unset | ge 0, unit `dimensionless` | AON_PREFLIGHT: the leg, in the combo's order. |
| `quantity` | `int` | omitted when unset | ge 0, unit `shares` | AON_PREFLIGHT: the leg's quantity. |
| `fillable_qty` | `int` | omitted when unset | ge 0, unit `shares` | AON_PREFLIGHT: what the leg could fill now, the gateway's own orders left out under its SMP policy. |
| `fillable_no_smp_qty` | `int` | omitted when unset | ge 0, unit `shares` | AON_PREFLIGHT: what the leg would trade now counting the gateway's own orders (more than 0 on a blocked combo is what rejects it). |
| `outcome` | enum: `MATCH`, `REST`, `REJECT` | omitted when unset | — | AON_PREFLIGHT: the combo's outcome, the same on every leg -- every leg fills in full and the legs match; a leg is short and the legs rest unmatched; or a leg is short and one would trade now, so the combo fails at its first leg (INSUFFICIENT_LIQUIDITY). Halted symbols and phases without matching rest. |
| `other_order_id` | `string` | omitted when unset | max_len 64 | SMP_DECISION: the same gateway's order on the other side. |
| `smp_action` | enum: `CANCEL_AGGRESSOR`, `CANCEL_RESTING`, `CANCEL_BOTH` | omitted when unset | — | SMP_DECISION: the policy applied, of `order_id`'s order: which of the two was cancelled (both for CANCEL_BOTH). An unfillable FOK meets each same-gateway order in its range: one record each. |

!!! note

    `priority_seq` is the book's arrival sequence; it orders orders at one price, nothing more.

    A trailing stop rests in a list checked in arming order, so its RESTED has no `priority_seq`.

    UNCROSS_PRICE names no order; AON_PREFLIGHT names the combo and the leg, not an order (the leg's order does not exist yet).

**See also:** `order.triggered.{GW_ID}`, `order.amended.{GW_ID}`

### `order.amended.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Confirm an accepted amendment and report the resulting order.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `order_id` | `string` | required | max_len 64 |  |
| `symbol` | `string` | omitted when unset | max_len 16 | Instrument this order belonged to. Same AR-0.2 rationale as order.cancelled.symbol above - the engine already has it at the publish site, it was simply never carried. |
| `price` | `float` | `null` when unset | unit `display_price` | New limit price, or null for an order that has none. |
| `qty` | `int` | required | unit `shares` |  |
| `remaining_qty` | `int` | required | unit `shares` |  |
| `priority_reset` | `bool` | required | — | True when the amendment lost the order its time priority. |
| `old_price` | `float` | omitted when unset | unit `display_price` | The order's limit price immediately before this amendment, or null for an order that had none. Lets a post-mortem replay the amend without re-deriving the prior state from an earlier message. Absent on records written before this field existed. |
| `old_qty` | `int` | omitted when unset | unit `shares` | The order's qty immediately before this amendment. Same replay rationale as old_price; absent on records written before this field existed. |
| `client_tag` | `string` | omitted when unset | max_len 64 | Client correlation tag for the amended order. |
| `request_tag` | `string` | omitted when unset | max_len 64 | Client correlation tag for this amend request. Engine-initiated cancels publish with request_tag=null. |
| `tick_decimals` | `int` | omitted when unset | ge 0, le 9, unit `dimensionless` | Decimal scale of the `*_ticks` prices in this message (1 tick = 10^-tick_decimals) -- the symbol's. Every message that carries a tick price carries its scale, so a reader of one line, or of a window of the trail that begins long after the book snapshot that declared it, can turn it into money without guessing. Absent when the message carries no tick price. |
| `price_ticks` | `ticks` | omitted when unset | unit `ticks` | `price` in engine ticks. Canonical; the float beside it is for display. Scale: the symbol's tick_decimals. |
| `priority_seq` | `int` | omitted when unset | ge 0, unit `dimensionless` | The order's place in its book after the amendment (the book's arrival sequence): changed when `priority_reset`. |

!!! note

    price is nullable but always present: a MARKET order has no limit price, and the field says so with null rather than by being absent.

    This is the one message in the group that emits null rather than omitting - it is what the hand-written builder did.

### `order.new`

**Published by:** `gateway`

**Transport:** `engine_pub`, `engine_push`

**Since:** 1.0

Submit a new order to the matching engine. Sent over PUSH/PULL rather than the pub bus, but it carries a topic so the audit log can classify it alongside everything else.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `id` | `string` | required | max_len 64 | Engine order id; a UUID string. |
| `symbol` | `string` | required | max_len 16 |  |
| `side` | enum: `BUY`, `SELL` | required | — |  |
| `order_type` | enum: `MARKET`, `LIMIT`, `STOP`, `STOP_LIMIT`, `FOK`, `ICEBERG`, `IOC`, `TRAILING_STOP` | required | — |  |
| `tif` | enum: `DAY`, `GTC`, `ATO`, `ATC` | required | — |  |
| `quantity` | `int` | required | gt 0, unit `shares` | Total original quantity. |
| `remaining_qty` | `int` | required | ge 0, unit `shares` | Quantity yet to be filled; equals quantity on submission. |
| `gateway_id` | `string` | required | max_len 32 |  |
| `tick_decimals` | `int` | required | ge 0, le 8, unit `dimensionless` | Decimal scale for every `_ticks` field below; 1 tick = 10^-tick_decimals. Carried so a reader can turn a tick price into money from this message alone. Without it the scale has to be recovered from a `book` or `trade.executed` for the same symbol, which a reader of a *window* of the audit trail may not have - the snapshot that declared it is usually at session start, hours outside the window being read. The engine refuses an order with a tick price whose scale is not the symbol's configured one (`INVALID_VALUE`). |
| `trail_offset_ticks` | `ticks` | `null` when unset | unit `ticks` | TRAILING_STOP: fixed distance to trail the market price. |
| `oco_group_id` | `string` | `null` when unset | max_len 64 |  |
| `ts_ns` | `int` | required | ge 0, unit `epoch_nanos` | Client-supplied submission time. NOT what the book uses for time priority - see arrival_seq. BALF has no timestamp field on NEW_ORDER, so balf_gwy stamps one at ingress. |
| `status` | enum: `NEW`, `PARTIAL`, `FILLED`, `CANCELLED`, `REJECTED`, `EXPIRED` | required | — | Always NEW on submission; the enum is the full lifecycle. |
| `price_ticks` | `ticks` | `null` when unset | unit `ticks` | Limit price in ticks. Null for MARKET, which has none. |
| `stop_price_ticks` | `ticks` | `null` when unset | unit `ticks` | STOP / STOP_LIMIT / TRAILING_STOP trigger. |
| `visible_qty` | `int` | `null` when unset | unit `shares` | ICEBERG: fixed peak size. |
| `displayed_qty` | `int` | `null` when unset | unit `shares` | ICEBERG: ignored on input; the engine sets the first slice from visible_qty. |
| `smp_action` | enum: `NONE`, `CANCEL_AGGRESSOR`, `CANCEL_RESTING`, `CANCEL_BOTH` | `null` when unset | — | Self-match prevention. Null means the client did not specify SMP at all, which is distinct from an explicit NONE: the engine resolves null to the gateway's configured default. See SmpAction's docstring. |
| `combo_parent_id` | `string` | `null` when unset | max_len 64 |  |
| `leg_index` | `int` | `null` when unset | unit `dimensionless` | Position in the parent combo's legs, 0-based. |
| `origin` | enum: `ORDER`, `QUOTE`, `IMPLIED` | defaults to `'ORDER'` | — | Defaulted rather than nullable: from_dict supplies ORDER. |
| `is_seed` | `bool` | defaults to `False` | — | True when this order was created by config-driven startup seeding rather than a live gateway submission. See OrderDisplay.is_seed for the full rationale. |
| `quote_id` | `string` | `null` when unset | max_len 64 |  |
| `client_tag` | `string` | `null` when unset | max_len 64 | Client correlation tag, echoed on every lifecycle event. |
| `arrival_seq` | `int` | defaults to `0` | unit `dimensionless` | Engine-assigned monotonic arrival sequence; time priority is keyed on this, not on timestamp, so a back-dated payload cannot jump the queue. Zero means unassigned, which is what a submission carries. |

!!! note

    The payload is exactly Order.to_dict().

    Eleven fields are nullable and are emitted as null when unset rather than omitted - a MARKET order carries "price_ticks": null.

    The engine's Order.from_dict reads absent and null alike, so a producer that omits them is still accepted.

**See also:** `order.ack.{GW_ID}`, `order.cancel`, `order.amend`

### `order.cancel`

**Published by:** `gateway`

**Transport:** `engine_pub`, `engine_push`

**Since:** 1.0

Request cancellation of one resting order by id.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `order_id` | `string` | required | max_len 64 |  |
| `gateway_id` | `string` | required | max_len 32 |  |
| `request_tag` | `string` | omitted when unset | max_len 64 | Client correlation tag for this cancel request, echoed on the resulting cancellation event or rejection. |

**See also:** `order.cancelled.{GW_ID}`

### `order.amend`

**Published by:** `gateway`

**Transport:** `engine_pub`, `engine_push`

**Since:** 1.0

Request a price and/or quantity change to a resting order.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `order_id` | `string` | required | max_len 64 |  |
| `gateway_id` | `string` | required | max_len 32 |  |
| `price` | `float` | omitted when unset | unit `display_price` | New limit price; absent means the price is unchanged. |
| `qty` | `int` | omitted when unset | unit `shares` | New quantity; absent means the quantity is unchanged. |
| `request_tag` | `string` | omitted when unset | max_len 64 | Client correlation tag for this amend request, echoed on the resulting amendment event or rejection. |

!!! note

    price and qty are omitted when not being changed, and the engine reads that absence as "leave this alone" - so unlike order.new these two DO take omit_when_none.

    tests/test_messages.py pins the omission directly.

    price here is display money, not the ticks that order.new carries.

**See also:** `order.amended.{GW_ID}`

### `order.combo_cancel`

**Published by:** `gateway`

**Transport:** `engine_pub`, `engine_push`

**Since:** 1.0

Cancel a combo order and all of its resting child legs.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `combo_id` | `string` | defaults to `''` | max_len 64 | Client-supplied combo label, not the internal UUID. |
| `gateway_id` | `string` | defaults to `''` | max_len 32 |  |
| `request_tag` | `string` | omitted when empty | max_len 64 | Echoed on combo.cancel_ack, so the caller can attribute the outcome. |

**See also:** `order.combo`, `order.cancel`

### `order.combo`

**Published by:** `gateway`

**Transport:** `engine_pub`, `engine_push`

**Since:** 1.0

Submit a combo: two or more orders on different instruments that the engine posts together and tracks as one aggregate.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `combo_id` | `string` | required | max_len 64 | Client-supplied tracking label, not the engine's internal id. |
| `gateway_id` | `string` | required | max_len 32 |  |
| `combo_type` | enum: `AON` | required | — | All-or-none: the combo completes only when every leg fills. |
| `tif` | enum: `DAY`, `GTC`, `ATO`, `ATC` | required | — |  |
| `legs` | list of [`ComboLeg`](#comboleg) | required | min_items 2, max_items 10 | The child orders. The bounds below were previously enforced only by api_gateway's pydantic schema, which left the ALF console and gateway free to submit a one-legged combo. |
| `client_tag` | `string` | omitted when unset | max_len 64 | Client correlation tag for this combo submission. |

!!! note

    This is the message the whole of design section 15 is about.

    It was unspecifiable for three separate reasons, and each turned out to be the wire being wrong rather than the IDL being short: leg prices whose unit depended on their runtime type (15.2), engine lifecycle state riding on a client submission (15.4), and finally the ordinary need for `nested` and `list[T]` (15.5).

    The payload below is `ComboOrder.

    to_submission_dict()` and carries no engine state at all.

**See also:** `combo.ack.{GW_ID}`, `order.combo_cancel`

### `order.oco`

**Published by:** `gateway`

**Transport:** `engine_pub`, `engine_push`

**Since:** 1.0

Submit a One-Cancels-Other pair: two orders on the same instrument, of which a fill on either cancels the other.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `oco_id` | `string` | defaults to `''` | max_len 64 | Client-supplied label for the pair, unique among the gateway's live pairs: a submit reusing one is refused. Free again once the pair is done. |
| `gateway_id` | `string` | defaults to `''` | max_len 32 |  |
| `symbol` | `string` | defaults to `''` | max_len 16 | Both legs trade this instrument. |
| `tick_decimals` | `int` | defaults to `0` | ge 0, le 8, unit `dimensionless` | Decimal scale for both legs' `_ticks` prices; 1 tick = 10^-tick_decimals. One value for the pair rather than one per leg, because both legs trade the instrument named above. The engine refuses a pair whose scale is not the symbol's. |
| `quantity` | `int` | defaults to `0` | unit `shares` | Size of each leg; they are equal by construction. |
| `tif` | enum: `DAY`, `GTC`, `ATO`, `ATC` | defaults to `'DAY'` | — |  |
| `leg1` | [`OcoLeg`](#ocoleg) | required | — |  |
| `leg2` | [`OcoLeg`](#ocoleg) | required | — |  |
| `client_tag` | `string` | omitted when unset | max_len 64 | Client correlation tag for this OCO submission. |

!!! note

    The first message in any spec to use a nested record.

    Both legs are `OcoLeg`, and their prices are engine ticks at `tick_decimals` - the gateway converts.

    A leg omits a price it does not have rather than sending null, which is what the three producing gateways already do.

**See also:** `oco.ack.{GW_ID}`, `order.oco_cancel`

### `order.oco_cancel`

**Published by:** `gateway`

**Transport:** `engine_pub`, `engine_push`

**Since:** 1.0

Cancel an OCO pair and both of its legs.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `oco_id` | `string` | defaults to `''` | max_len 64 | Client-supplied OCO label. Names a pair of the sending gateway only. |
| `gateway_id` | `string` | defaults to `''` | max_len 32 |  |
| `request_tag` | `string` | omitted when empty | max_len 64 | Echoed on oco.cancel_ack, so the caller can attribute the outcome. |

**See also:** `order.oco`, `order.cancel`

### `order.orders_request`

**Published by:** `admin`, `api_gateway`, `gateway`

**Transport:** `engine_push`

**Since:** 1.0

Caller to engine: the resting (unfilled, non-cancelled) orders a gateway currently has on the books, across all symbols.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 | Whose resting orders to return, and the reply's correlation key. |

**See also:** `order.orders.{GW_ID}`, `system.symbols_request`

### `order.orders.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to caller: the gateway's resting orders in display units, one OrderDisplay record each, connected or not; `status` says which. Empty when the gateway has none or no participant has the id.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 | Topic-only; dropped from the body by the default projection. |
| `orders` | list of [`OrderDisplay`](#orderdisplay) | required | — | Resting orders, as the engine iterates its books. |
| `status` | enum: `OK`, `NOT_CONNECTED`, `UNKNOWN_GATEWAY` | defaults to `'OK'` | — | `OK`: the gateway is connected. `NOT_CONNECTED`: a configured participant that is logged off; the list is still its own, as the engine holds it. `UNKNOWN_GATEWAY`: no participant has this id, so the list is empty. |

!!! note

    gateway_id names the caller in the topic and is dropped from the body by the default projection, so the body is a single `orders` list - the same shape system.symbols uses.

**See also:** `order.orders_request`, `order.new`

### `order.price_level_orders_request`

**Published by:** `admin`

**Transport:** `engine_push`

**Since:** 1.0

ADMIN to engine: every resting order for one symbol, across every gateway, optionally narrowed to a single price level. Rejected for any non-ADMIN participant (see order.price_level_orders' rejection note) since it exposes other participants' resting order detail that order.orders_request deliberately withholds.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 | The ADMIN participant asking, and the reply's correlation key — not a filter on whose orders come back. |
| `symbol` | `string` | required | max_len 16 | Instrument to inspect. |
| `price` | `float` | omitted when unset | unit `display_price` | Narrow to orders resting at exactly this price. A price off the symbol's tick grid is refused, not rounded. Omitted or null returns every resting order for the symbol, across all price levels. |

**See also:** `order.price_level_orders.{GW_ID}`, `order.orders_request`, `book.{symbol}`

### `order.price_level_orders.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to ADMIN caller: per-order detail (not just the aggregate {price, qty, count} book.* already carries) for every resting order matching the request — every gateway, ordered by price then by arrival_seq within a price level so time priority is visible. Empty, with rejected=true and a reason, when the requester is not an ADMIN participant, the symbol is unknown, or the price filter is not a number on the symbol's tick grid.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 | Topic-only; dropped from the body by the default projection. |
| `symbol` | `string` | required | max_len 16 |  |
| `price` | `float` | omitted when unset | unit `display_price` | Echoed from the request when it filtered to one level; omitted when the request asked for the whole symbol. |
| `rejected` | `bool` | required | — | True when the requester was not ADMIN or the symbol is unknown; orders is then always empty. |
| `reason` | `string` | omitted when unset | max_len 256 | Set only when rejected is true. |
| `orders` | list of [`PriceLevelOrder`](#pricelevelorder) | required | — | Matching resting orders, ordered by price then arrival_seq — empty when rejected, or when nothing rests at the requested level. |

**See also:** `order.price_level_orders_request`

## Family `quote`

### `quote.new`

**Published by:** `gateway`

**Transport:** `engine_pub`, `engine_push`

**Since:** 1.0

Market maker to engine: submit or replace a two-sided quote on one instrument. A quote is a bid and an ask posted as a pair; replacing one cancels the previous pair for that gateway and symbol.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `symbol` | `string` | required | max_len 16 |  |
| `tick_decimals` | `int` | required | ge 0, le 8, unit `dimensionless` | Decimal scale for both `_ticks` prices; 1 tick = 10^-tick_decimals. Carried so a reader can turn a tick price into money from this message alone, rather than recovering the scale from a `book` for the same symbol that may be outside the window being read. The engine refuses a quote whose scale is not the symbol's configured one, naming both values. |
| `bid_price_ticks` | `ticks` | required | gt 0, unit `ticks` |  |
| `bid_qty` | `int` | required | gt 0, unit `shares` |  |
| `ask_price_ticks` | `ticks` | required | gt 0, unit `ticks` |  |
| `ask_qty` | `int` | required | gt 0, unit `shares` |  |
| `tif` | enum: `DAY`, `GTC`, `ATO`, `ATC` | defaults to `'DAY'` | — | Applies to both legs; the engine reads it once. Same four values as models/order.py::TIF and order.combo's own tif - a quote's legs are ordinary orders once they rest. |
| `quote_id` | `string` | omitted when empty | max_len 64 |  |

!!! note

    Prices are integer ticks.

    The engine rejects a float outright rather than converting it, because a display price of 150.0 accepted as 150 ticks would post the quote at 1/100th of the intended level on a two-decimal instrument - silent, and in the wrong direction for the side that gets hit.

    `quote_id` is the client's own handle, echoed on every ack and status event.

    It is optional: a gateway that submits one quote per symbol can identify it by symbol alone, and the hand-written builders omitted the key entirely rather than sending "".

**See also:** `quote.ack.{GW_ID}`, `quote.cancel`, `quote.status.{GW_ID}`

### `quote.cancel`

**Published by:** `admin`, `api_gateway`, `gateway`

**Transport:** `engine_pub`, `engine_push`

**Since:** 1.0

Market maker to engine: pull the active quote on one symbol.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `symbol` | `string` | required | max_len 16 |  |
| `request_tag` | `string` | omitted when empty | max_len 64 | Echoed on quote.cancel_ack, so the caller can attribute the outcome. |

!!! note

    Addressed by symbol rather than by quote_id: a gateway has at most one active quote per instrument, so the pair identifies it.

    That is also why quote_id is optional on submission.

**See also:** `quote.new`

### `quote.ack.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to market maker: the quote was accepted or rejected.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `quote_id` | `string` | defaults to `''` | max_len 64 |  |
| `accepted` | `bool` | required | — |  |
| `symbol` | `string` | defaults to `''` | max_len 16 | Instrument the quote was for. `order.ack` has always carried this; `quote.ack` did not, which left every market-making client to work out for itself which symbol an ack belonged to -- the topic is per-gateway, not per-symbol. Empty only on a rejection raised before the symbol was known (a malformed payload, or a missing SYM). |
| `reason` | `string` | defaults to `''` | max_len 512 |  |
| `bid_order_id` | `string` | defaults to `''` | max_len 64 |  |
| `ask_order_id` | `string` | defaults to `''` | max_len 64 |  |

!!! note

    The two order ids are the engine's handles for the resting legs, and are what ties a subsequent order.fill to the quote that produced it.

    Both are always emitted, as "" on rejection - the hand-written builder put them in the base payload, and a rejected quote rests nothing.

### `quote.status.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to market maker: the quote left the book, and why.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `quote_id` | `string` | defaults to `''` | max_len 64 |  |
| `status` | enum: `ACTIVE`, `INACTIVE_BID_FILLED`, `INACTIVE_ASK_FILLED`, `CANCELLED` | required | — | Mirrors models/quote.py::QuoteState. |
| `reason` | `string` | defaults to `''` | max_len 512 |  |
| `command_id` | `string` | omitted when unset | max_len 64 | The admin/kill-switch command_id (see system.admin_action) that caused this quote to leave the book, when one exists — same correlation purpose as order.cancelled.command_id. Null when the quote left for a reason with no originating command (participant cancel, replacement by a new quote, a leg fill). |

!!! note

    The two INACTIVE_* states say which side was hit, which a market maker needs in order to re-quote the other one.

    They are distinct states rather than one INACTIVE plus a side field because models/quote.py::QuoteState is what the engine actually holds, and a wire that renames its own state machine is a translation nobody asked for.

**See also:** `quote.ack.{GW_ID}`

### `quote.cancel_ack.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to market maker: the outcome of a quote.cancel.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `symbol` | `string` | required | max_len 16 |  |
| `quote_id` | `string` | defaults to `''` | max_len 64 | The withdrawn quote's id; "" when there was none. |
| `accepted` | `bool` | required | — |  |
| `reason` | `string` | defaults to `''` | max_len 512 |  |
| `reject_code` | `string` | omitted when empty | max_len 32 | On a refusal, a member of order.ack's `reject_code` vocabulary (ORDER_NOT_FOUND, ORDER_ALREADY_TERMINAL, GATEWAY_NOT_CONFIGURED, AUTH_REQUIRED); absent when accepted. A string rather than that enum only because the IDL has no shared enum type: the engine is held to the vocabulary by tests/test_engine_structure_cancel_acks.py. |
| `request_tag` | `string` | omitted when empty | max_len 64 | Echoed from the cancel request, so the caller can attribute the outcome. |
| `cancelled_order_ids` | list of `string` | defaults to `[]` | — | The engine order ids the cancel removed; empty on a refusal. |

!!! note

    Every cancel gets exactly one of these, accepted or refused, so a caller (REST's `?wait=ack`) can wait for its own outcome.

    Before WP-API17 a refusal rode the submit ack and a success had no group-level reply at all, so neither could be attributed to the request that asked.

## Family `risk`

### `risk.kill_switch`

**Published by:** `admin`, `api_gateway`, `gateway`

**Transport:** `engine_pub`, `engine_push`

**Since:** 1.0

Gateway or admin to engine: cancel a gateway's open risk-bearing exposure. The gateway is NOT halted - it may submit again as soon as the ack arrives.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `symbol` | `string` | defaults to `''` | max_len 16 | Scope to one instrument; "" cancels across all of them. |
| `note` | `string` | omitted when empty | max_len 256 | Free-text reason, recorded on the admin monitor. |
| `command_id` | `string` | omitted when empty | max_len 64 | Echoed on the ack. A kill-switch ack carries no natural identifier - unlike the symbol acks, which carry `symbol` - so without this two concurrent mass cancels for one gateway are indistinguishable once both acks are in flight. |

!!! note

    `symbol` scopes the cancel to one instrument.

    It is always emitted, as "" for the whole-gateway case, because the handler reads it as `if symbol_filter:` - empty and absent mean the same thing to it, and the hand-written builder always sent the key.

    `gateway_id` names whose exposure is cancelled, not who asked.

    This message only ever acts on the caller's own gateway; use risk.kill_switch_gateway for one participant acting on another.

**See also:** `risk.kill_switch_ack.{GW_ID}`, `risk.kill_switch_gateway`

### `risk.kill_switch_ack.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to caller: what the kill switch cancelled.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `accepted` | `bool` | required | — |  |
| `reason` | `string` | defaults to `''` | max_len 512 |  |
| `cancelled_orders` | `int` | defaults to `0` | ge 0, unit `dimensionless` |  |
| `cancelled_order_ids` | list of `string` | defaults to `[]` | — | AR-0.5: the order ids counted in cancelled_orders, so a caller can tell which orders were hit rather than only how many. A list whose length disagrees with cancelled_orders is itself a detectable defect. |
| `cancelled_quotes` | `int` | defaults to `0` | ge 0, unit `dimensionless` |  |
| `cancelled_quote_order_ids` | list of `string` | defaults to `[]` | — | AR-0.5: the order ids counted in cancelled_quotes. Named "*_order_ids" rather than "*_quote_ids" on purpose: cancelled_quotes has always counted cancelled quote LEGS, each an independent Order with its own order_id, not quote objects — a quote's own quote_id is client-supplied and optional (see quote.yaml), so it cannot serve as this list's key even when present. |
| `command_id` | `string` | omitted when empty | max_len 64 |  |

!!! note

    The counters are always emitted, as 0 on rejection: the hand-written builder put them in the base payload beside `accepted`, and a rejected kill switch cancelled nothing.

    `reason` is likewise always present, as "" on success.

### `risk.kill_switch_gateway`

**Published by:** `api_gateway`

**Transport:** `engine_pub`, `engine_push`

**Since:** 1.0

ADMIN to engine: cancel every order and quote belonging to one named participant.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 | The ADMIN caller; the ack is addressed to this id. |
| `target_gateway_id` | `string` | required | max_len 32 | Whose orders and quotes are cancelled. |
| `symbol` | `string` | omitted when empty | max_len 16 | Scope the cancel to one instrument; omitted cancels across all. |
| `quotes_only` | `bool` | defaults to `False` | — | Cancel only the target's quotes, leaving its other resting orders. With `symbol`, this is an admin pulling one market maker's quote on one instrument -- through this ADMIN message rather than by sending the participant's own quote.cancel, which would put the target's name on the audit trail and fail while it is disconnected. |
| `note` | `string` | omitted when empty | max_len 256 |  |
| `command_id` | `string` | omitted when empty | max_len 64 |  |

!!! note

    The one message in this group where the caller and the affected gateway are allowed to differ.

    `gateway_id` is the ADMIN making the request - it is what the role and connection checks run against, and what addresses the ack - while `target_gateway_id` is whose exposure is cancelled.

    Two fields rather than one because they are two different participants, which is exactly what risk.kill_switch cannot express.

**See also:** `risk.kill_switch`, `risk.kill_switch_global`

### `risk.kill_switch_gateway_ack.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to ADMIN: what the gateway-targeted kill switch cancelled.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `accepted` | `bool` | required | — |  |
| `target_gateway_id` | `string` | defaults to `''` | max_len 32 |  |
| `symbol` | `string` | omitted when empty | max_len 16 | Echoed when the cancel was scoped. |
| `quotes_only` | `bool` | defaults to `False` | — | Echoed: whether only quotes were cancelled. |
| `reason` | `string` | defaults to `''` | max_len 512 |  |
| `cancelled_orders` | `int` | defaults to `0` | ge 0, unit `dimensionless` |  |
| `cancelled_order_ids` | list of `string` | defaults to `[]` | — | AR-0.5: the order ids counted in cancelled_orders, so a caller can tell which orders were hit rather than only how many. A list whose length disagrees with cancelled_orders is itself a detectable defect. |
| `cancelled_quotes` | `int` | defaults to `0` | ge 0, unit `dimensionless` |  |
| `cancelled_quote_order_ids` | list of `string` | defaults to `[]` | — | AR-0.5: the order ids counted in cancelled_quotes. Named "*_order_ids" rather than "*_quote_ids" on purpose: cancelled_quotes has always counted cancelled quote LEGS, each an independent Order with its own order_id, not quote objects — a quote's own quote_id is client-supplied and optional (see quote.yaml), so it cannot serve as this list's key even when present. |
| `command_id` | `string` | omitted when empty | max_len 64 |  |

!!! note

    `target_gateway_id` is echoed in the body, unlike `gateway_id`, which the topic already carries.

    The two are different participants here, so an ack naming only the topic's id would not say who was actually acted on.

### `risk.gateway_kick`

**Published by:** `admin`, `api_gateway`

**Transport:** `engine_pub`, `engine_push`

**Since:** 1.0

ADMIN to engine: end one named participant's session. The engine applies that participant's configured `disconnect_behaviour`, exactly as for its own logout.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 | The ADMIN caller; the ack is addressed to this id. |
| `target_gateway_id` | `string` | required | max_len 32 | Whose session is ended. Must be configured, connected, and not the caller. |
| `note` | `string` | omitted when empty | max_len 256 | Free-text reason, recorded on the admin monitor and in the bye's reason. |
| `command_id` | `string` | omitted when empty | max_len 64 |  |

!!! note

    The ADMIN counterpart of system.gateway_disconnect, which names only the gateway it ends and so cannot say who asked: sent on another participant's behalf it reached the audit trail as that participant's own logout, and an unknown id was ignored without an answer (L044).

    Here `gateway_id` is the ADMIN making the request -- role and connection are checked against it, and the ack is addressed to it -- and `target_gateway_id` is the session that is ended.

    The broadcast system.gateway_bye names the ADMIN in its `reason`.

**See also:** `system.gateway_disconnect`, `risk.kill_switch_gateway`

### `risk.gateway_kick_ack.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to ADMIN: whether the named session was ended.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `accepted` | `bool` | required | — |  |
| `target_gateway_id` | `string` | defaults to `''` | max_len 32 |  |
| `reason` | `string` | defaults to `''` | max_len 512 |  |
| `command_id` | `string` | omitted when empty | max_len 64 |  |

!!! note

    Published after the disconnect's own messages (the bye and any cancels its `disconnect_behaviour` makes), so a caller that has the ack finds the target gone from system.gateways.

    A refusal names its reason: `Gateway not configured: X`, `Gateway not connected: X`, a caller that is not an ADMIN, or the caller's own id.

### `risk.kill_switch_global`

**Published by:** `api_gateway`

**Transport:** `engine_pub`, `engine_push`

**Since:** 1.0

ADMIN to engine: cancel every resting order and quote, for every gateway. The full-market emergency stop.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 | The ADMIN caller; the ack is addressed to this id. |
| `note` | `string` | omitted when empty | max_len 256 |  |
| `command_id` | `string` | omitted when empty | max_len 64 |  |

!!! note

    Distinct from risk.circuit_breaker_halt_all, which halts trading but leaves resting orders in place.

    This one cancels them outright, and does not halt anything - a gateway may submit again immediately.

**See also:** `risk.circuit_breaker_halt_all`

### `risk.kill_switch_global_ack.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to ADMIN: what the market-wide kill switch cancelled.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `accepted` | `bool` | required | — |  |
| `reason` | `string` | defaults to `''` | max_len 512 |  |
| `cancelled_orders` | `int` | defaults to `0` | ge 0, unit `dimensionless` |  |
| `cancelled_order_ids` | list of `string` | defaults to `[]` | — | AR-0.5: the order ids counted in cancelled_orders, so a caller can tell which orders were hit rather than only how many. A list whose length disagrees with cancelled_orders is itself a detectable defect. |
| `cancelled_quotes` | `int` | defaults to `0` | ge 0, unit `dimensionless` |  |
| `cancelled_quote_order_ids` | list of `string` | defaults to `[]` | — | AR-0.5: the order ids counted in cancelled_quotes. Named "*_order_ids" rather than "*_quote_ids" on purpose: cancelled_quotes has always counted cancelled quote LEGS, each an independent Order with its own order_id, not quote objects — a quote's own quote_id is client-supplied and optional (see quote.yaml), so it cannot serve as this list's key even when present. |
| `affected_gateways` | `int` | defaults to `0` | ge 0, unit `dimensionless` |  |
| `affected_gateway_ids` | list of `string` | defaults to `[]` | — | AR-0.5: the gateway ids counted in affected_gateways — every gateway that had at least one order or quote leg cancelled by this sweep. |
| `command_id` | `string` | omitted when empty | max_len 64 |  |

!!! note

    `affected_gateways` is what distinguishes this ack from the other two: the same two counters, plus how many participants they were spread across.

### `risk.band.{symbol}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.3

A symbol's collar, as the engine will apply it: published once per collared symbol at startup (a reference reload leaves collars as they are). The static band is fixed from these; the dynamic band is `dynamic_band_pct` around each last trade price, so a reader derives it from the trades rather than from a message per trade. Circuit-breaker corridors travel on circuit_breaker.halt/extend.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `symbol` | `string` | required | max_len 16 |  |
| `kind` | enum: `COLLAR` | required | — |  |
| `tick_decimals` | `int` | omitted when unset | ge 0, le 9, unit `dimensionless` | Decimal scale of the `*_ticks` prices in this message (1 tick = 10^-tick_decimals) -- the symbol's. Every message that carries a tick price carries its scale, so a reader of one line can turn it into money without guessing. |
| `reference_price_ticks` | `ticks` | required | unit `ticks` | The static band's reference (last close or the config seed). |
| `static_low_ticks` | `ticks` | required | unit `ticks` |  |
| `static_high_ticks` | `ticks` | required | unit `ticks` |  |
| `dynamic_band_pct` | `float` | required | ge 0, unit `dimensionless` | The dynamic band's half-width as a fraction of the last trade price (0.02 = 2 %). |

**See also:** `circuit_breaker.halt.{SYMBOL}`, `system.startup`

### `risk.symbol_halt`

**Published by:** `admin`, `api_gateway`

**Transport:** `engine_pub`, `engine_push`

**Since:** 1.0

ADMIN to engine: halt trading on one instrument.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `symbol` | `string` | required | max_len 16 |  |
| `level` | `string` | omitted when empty | max_len 32 | A configured circuit-breaker level; omitted halts indefinitely. |
| `note` | `string` | omitted when empty | max_len 256 |  |
| `command_id` | `string` | omitted when empty | max_len 64 |  |

!!! note

    With `level` naming one of the symbol's configured circuit_breaker.levels, the halt runs through the same CircuitBreakerState.activate() state machine a price-triggered halt uses - so it gets a real resume_at_ns and ACE corridor, and the normal circuit-breaker tick resumes it.

    Without one the halt is indefinite, cleared only by an explicit risk.symbol_resume.

    The engine rejects a level for a symbol that has no circuit breaker configured.

**See also:** `risk.symbol_resume`, `risk.circuit_breaker_halt_all`

### `risk.symbol_halt_ack.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to ADMIN: the per-symbol halt's outcome.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `accepted` | `bool` | required | — |  |
| `symbol` | `string` | defaults to `''` | max_len 16 |  |
| `reason` | `string` | defaults to `''` | max_len 512 |  |
| `cancelled_quotes` | `int` | defaults to `0` | ge 0, unit `dimensionless` | Quotes pulled because the instrument stopped trading. |
| `cancelled_quote_order_ids` | list of `string` | defaults to `[]` | — | AR-0.5: the order ids counted in cancelled_quotes. Named "*_order_ids" rather than "*_quote_ids" on purpose: cancelled_quotes has always counted cancelled quote LEGS, each an independent Order with its own order_id, not quote objects — a quote's own quote_id is client-supplied and optional (see quote.yaml), so it cannot serve as this list's key even when present. |
| `command_id` | `string` | omitted when empty | max_len 64 |  |

!!! note

    `symbol` is echoed in the body.

    It is what tells two concurrent halt acks for one gateway apart - the reason risk.kill_switch needed a command_id and this did not.

### `risk.symbol_resume`

**Published by:** `admin`, `api_gateway`

**Transport:** `engine_pub`, `engine_push`

**Since:** 1.0

ADMIN to engine: resume trading on one halted instrument.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `symbol` | `string` | required | max_len 16 |  |
| `note` | `string` | omitted when empty | max_len 256 |  |
| `command_id` | `string` | omitted when empty | max_len 64 |  |

**See also:** `risk.symbol_halt`

### `risk.symbol_resume_ack.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to ADMIN: the per-symbol resume's outcome.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `accepted` | `bool` | required | — |  |
| `symbol` | `string` | defaults to `''` | max_len 16 |  |
| `reason` | `string` | defaults to `''` | max_len 512 |  |
| `command_id` | `string` | omitted when empty | max_len 64 |  |

!!! note

    No counters: a resume cancels nothing.

    The one ack in this family that carries only an outcome and the symbol it applies to.

### `risk.cancel_symbol`

**Published by:** `admin`, `api_gateway`

**Transport:** `engine_pub`, `engine_push`

**Since:** 1.0

ADMIN to engine: cancel every resting order for one instrument, across every gateway.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `symbol` | `string` | required | max_len 16 |  |
| `note` | `string` | omitted when empty | max_len 256 |  |
| `command_id` | `string` | omitted when empty | max_len 64 |  |

!!! note

    The instrument-scoped counterpart to risk.kill_switch's gateway-scoped sweep: that one cancels one gateway across all symbols, this one cancels one symbol across all gateways.

    Neither halts anything - trading may resume immediately.

**See also:** `risk.symbol_halt`, `risk.kill_switch`

### `risk.cancel_symbol_ack.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to ADMIN: what the symbol-wide mass cancel removed.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `accepted` | `bool` | required | — |  |
| `symbol` | `string` | defaults to `''` | max_len 16 |  |
| `reason` | `string` | defaults to `''` | max_len 512 |  |
| `cancelled_orders` | `int` | defaults to `0` | ge 0, unit `dimensionless` |  |
| `cancelled_order_ids` | list of `string` | defaults to `[]` | — | AR-0.5: the order ids counted in cancelled_orders, so a caller can tell which orders were hit rather than only how many. A list whose length disagrees with cancelled_orders is itself a detectable defect. |
| `cancelled_quotes` | `int` | defaults to `0` | ge 0, unit `dimensionless` |  |
| `cancelled_quote_order_ids` | list of `string` | defaults to `[]` | — | AR-0.5: the order ids counted in cancelled_quotes. Named "*_order_ids" rather than "*_quote_ids" on purpose: cancelled_quotes has always counted cancelled quote LEGS, each an independent Order with its own order_id, not quote objects — a quote's own quote_id is client-supplied and optional (see quote.yaml), so it cannot serve as this list's key even when present. |
| `command_id` | `string` | omitted when empty | max_len 64 |  |

### `risk.force_uncross`

**Published by:** `admin`

**Transport:** `engine_pub`, `engine_push`

**Since:** 1.0

ADMIN to engine: force one symbol to uncross now, optionally asserting the print price, and clear any halt in the same step. The operational recovery for an auction that failed to discover a price - see risk.cancel_symbol for the "abandon and re-collect" alternative.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `symbol` | `string` | required | max_len 16 |  |
| `price` | `float` | omitted when unset | gt 0, unit `display_price` | Operator print price; null opens at the computed equilibrium. |
| `dry_run` | `bool` | defaults to `False` | — | Peek the indicative print without changing any state. |
| `note` | `string` | omitted when empty | max_len 256 | Free-text reason, recorded on the admin monitor. |
| `command_id` | `string` | omitted when empty | max_len 64 |  |

!!! note

    `price` is null to open at the naturally computed equilibrium, or a value to assert an operator opening price when no natural equilibrium exists (a failed-auction recovery).

    It is nullable rather than a sentinel because "no price given" and "a price of zero" are different requests, exactly as auction.result's `eq_price` is null-not-zero.

    `dry_run` peeks the indicative print without mutating any state: no halt is cleared, no uncross runs.

    It is the on-demand replacement for the auction.indicative feed, which is push-only and skips halted symbols, so an operator would otherwise set `price` blind.

**See also:** `risk.symbol_resume`, `risk.cancel_symbol`, `auction.result.{SYMBOL}`

### `risk.force_uncross_ack.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to ADMIN: the outcome of a force-uncross. On a dry run it carries the indicative figures only; on a live run it also reports what actually printed.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `accepted` | `bool` | required | — |  |
| `symbol` | `string` | defaults to `''` | max_len 16 |  |
| `reason` | `string` | defaults to `''` | max_len 512 |  |
| `dry_run` | `bool` | defaults to `False` | — | True when this ack answers a peek rather than a live uncross. |
| `indicative_price` | `float` | `null` when unset | gt 0, unit `display_price` | Indicative equilibrium, or null if the book would not cross. |
| `indicative_qty` | `int` | defaults to `0` | ge 0, unit `shares` | Quantity that would execute at the indicative price. |
| `surplus` | `int` | defaults to `0` | ge 0, unit `shares` | Surplus on `imbalance_side`; zero when balanced. |
| `imbalance_side` | enum: `BUY`, `SELL` | omitted when unset | — | Which side would be left unfilled; absent when balanced. |
| `printed_price` | `float` | `null` when unset | gt 0, unit `display_price` | Live-run print price, or null on a dry run or rejection. |
| `traded_qty` | `int` | defaults to `0` | ge 0, unit `shares` | Quantity that actually executed on a live run. |
| `command_id` | `string` | omitted when empty | max_len 64 |  |

!!! note

    `indicative_*` mirror auction.indicative: `indicative_price` is null when the book would not cross.

    `printed_price` and `traded_qty` are the live-run outcome and stay at null/zero on a dry run or a rejection.

### `risk.circuit_breaker_halt_all`

**Published by:** `admin`

**Transport:** `engine_pub`, `engine_push`

**Since:** 1.0

ADMIN to engine: halt trading on every known symbol.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |

!!! note

    Halts, and leaves resting orders in place.

    risk.kill_switch_global is the other market-wide stop and does the opposite - it cancels everything and halts nothing.

    The pair is the reason both exist.

    Carries no note and no command_id, on either side.

    See the block comment above this group.

**See also:** `risk.circuit_breaker_resume_all`, `risk.kill_switch_global`

### `risk.circuit_breaker_halt_all_ack.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to ADMIN: how wide the market-wide halt reached.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `accepted` | `bool` | required | — |  |
| `reason` | `string` | defaults to `''` | max_len 512 |  |
| `halted_symbols` | `int` | defaults to `0` | ge 0, unit `dimensionless` |  |
| `halted_symbol_ids` | list of `string` | defaults to `[]` | — | AR-0.5: the symbols counted in halted_symbols, by name. |
| `cancelled_quotes` | `int` | defaults to `0` | ge 0, unit `dimensionless` |  |
| `cancelled_quote_order_ids` | list of `string` | defaults to `[]` | — | AR-0.5: the order ids counted in cancelled_quotes. Named "*_order_ids" rather than "*_quote_ids" on purpose: cancelled_quotes has always counted cancelled quote LEGS, each an independent Order with its own order_id, not quote objects — a quote's own quote_id is client-supplied and optional (see quote.yaml), so it cannot serve as this list's key even when present. |

### `risk.circuit_breaker_resume_all`

**Published by:** `admin`

**Transport:** `engine_pub`, `engine_push`

**Since:** 1.0

ADMIN to engine: resume every symbol halted by the market-wide halt.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |

**See also:** `risk.circuit_breaker_halt_all`

### `risk.circuit_breaker_resume_all_ack.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to ADMIN: how many symbols came back.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `accepted` | `bool` | required | — |  |
| `reason` | `string` | defaults to `''` | max_len 512 |  |
| `resumed_symbols` | `int` | defaults to `0` | ge 0, unit `dimensionless` |  |
| `resumed_symbol_ids` | list of `string` | defaults to `[]` | — | AR-0.5: the symbols counted in resumed_symbols, by name. |

!!! note

    No cancelled_quotes counterpart: resuming pulls nothing.

    The halt ack and the resume ack are deliberately different shapes because they report different things, not one shape with a field left at zero.

## Family `session`

### Record types

#### `NextTransition`

The transition after this one: what the session moves to, and when. Present only when the scheduler drove the transition, since it alone knows the day's timetable. A manual or admin-driven transition carries no next - deliberately, because the schedule says what *should* happen while the engine decides what *does*, and a countdown derived from the timetable alone would tick toward a transition nobody will perform. The two fields are one record rather than two optional keys because neither is meaningful alone: a phase without a time cannot be counted down to, and a time without a phase does not say what happens.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `state` | `string` | required | max_len 32 | The session state being moved to. |
| `at` | `string` | required | max_len 32 | UTC ISO-8601 instant of the transition. |

#### `ReplyTo`

Where to send the outcome of a command, and under what correlation id. Supplied by an *interactive* requester that wants to know what happened. pm-scheduler omits it: it drives the timetable, has nobody to report back to, and the public session.state broadcast already says what occurred. A record rather than two optional keys for the same reason as NextTransition - a command_id with no gateway to answer on is undeliverable, and a gateway with no command_id cannot be correlated.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `command_id` | `string` | required | max_len 64 |  |
| `gateway_id` | `string` | required | max_len 32 |  |

### `session.state`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Broadcast the engine's current session state to every subscriber. The most widely consumed topic in the system.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `state` | `string` | required | max_len 32 | The session state now in effect. |
| `prev_state` | `string` | omitted when empty | max_len 32 | The state departed from; absent on the first broadcast. |
| `next` | [`NextTransition`](#nexttransition) | omitted when unset | — |  |
| `ts_ns` | `int` | required | ge 0, unit `epoch_nanos` | When the state took effect, in Unix epoch nanoseconds, on the engine's clock: read after the transition's uncross and expiries, so the auction prints come before it and the first trade of the new phase after it, as `trade.executed.ts_ns` orders them. Subscribers that file the change beside trades (pm-clearing's `PHASE` rows) use this, not their own receipt time, which lags by whatever backlog the transition's own prints made (X60). |
| `command_id` | `string` | omitted when empty | max_len 64 | AR-0.6: echoes the session.transition.reply_to.command_id that caused this broadcast, when the requester supplied one. Absent for a schedule-driven transition (pm-scheduler sends no reply_to at all) and for a rejected request (no broadcast happens at all in that case). Converts the engine's own STRONG session.transition -> session.state link (adjacency in the stream) into a CERTAIN one (a shared id), the same way the risk family's acks already do for kill-switch/circuit-breaker commands. Deliberately just the command_id, not the full reply_to: gateway_id is not repeated here -- session_transition_ack (addressed to that one gateway) is still the only place accepted, reason and to_state travel, since those are meaningless broadcast to every subscriber. A bare command_id is a much smaller disclosure than the full reply-to record, and it is what the audit tooling needs to link the two topics -- not who is allowed to see the outcome. |

!!! note

    prev_state is omitted when empty rather than emitted as "", which is what the hand-written payload did.

    next is present only on a scheduler-driven transition.

**See also:** `session.transition`

### `session.transition`

**Published by:** `scheduler`

**Transport:** `engine_pub`, `engine_push`

**Since:** 1.0

Scheduler or operator to engine: request a state change.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `to_state` | `string` | required | max_len 32 |  |
| `next` | [`NextTransition`](#nexttransition) | omitted when unset | — | Describes the transition *after* this one, so the engine can publish a countdown target. A manual transition omits it, which clears any stale target the engine was holding. |
| `schedule_day` | `string` | omitted when empty | max_len 10 | The day of the schedule this transition belongs to (YYYY-MM-DD), by the scheduler's clock: the simulated date when it runs accelerated. The engine keeps the day of the last PRE_OPEN, and a PRE_OPEN of a later day expires the resting DAY orders a close it missed would have ended (X62). A session that runs past midnight keeps its day, so its DAY orders survive a restart after midnight. A manual transition omits it and expires nothing. |
| `reply_to` | [`ReplyTo`](#replyto) | omitted when unset | — |  |

**See also:** `session.transition_ack.{GW_ID}`, `session.state`

### `session.next`

**Published by:** `scheduler`

**Transport:** `engine_push`

**Since:** 1.2

Scheduler to engine: announce the next transition without performing one. A `session.transition` can only describe the transition after itself, so a scheduler that starts while the exchange is closed, or before the day's first transition, would otherwise leave the engine with no countdown target until that transition fires -- possibly many hours away.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `next` | [`NextTransition`](#nexttransition) | required | — |  |

!!! note

    Not broadcast: the engine only stores the target, and a caller reads it back from `system.session_status`.

    Re-publishing `session.state` for a session that has not changed would look like a transition to every subscriber.

    The engine ignores an announcement whose state is not a legal transition from its current one.

**See also:** `session.transition`, `system.session_status.{GW_ID}`

### `session.transition_ack.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to the requesting gateway: the outcome of a transition request.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `command_id` | `string` | required | max_len 64 |  |
| `accepted` | `bool` | required | — |  |
| `to_state` | `string` | defaults to `''` | max_len 32 |  |
| `reason` | `string` | defaults to `''` | max_len 256 | Rejection detail; empty when accepted. |

!!! note

    Addressed rather than broadcast: accepted, reason and to_state are meaningful only to the one gateway that asked, and broadcasting a rejection's reason to every subscriber would be noise at best.

    It also closes a silent failure: a request the engine discarded previously produced no reply at all, so a caller could not tell a rejection from a timeout.

    This used to be the whole story for command_id too, on the theory that broadcasting it would hand every subscriber another operator's correlation id.

    AR-0.6 revisited that: session.state now echoes just the command_id (never gateway_id, accepted, or reason) when one caused the transition, because pm-audit-replay needs a CERTAIN link from session.transition to session.state and adjacency in the stream (a STRONG link) is not enough to build one.

    A bare id is a small enough disclosure to be worth that; the rest of the reply still is not, so it stays here.

## Family `sim`

### Record types

#### `NewsRequest`

A headline the instructor wants published (NEWS_INJECT).

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `scope` | enum: `SYMBOL`, `SECTOR`, `MARKET` | required | — |  |
| `targets` | list of `string` | required | — | Symbols (SYMBOL) or sector names (SECTOR); empty for MARKET. |
| `kind` | enum: `EARNINGS`, `GUIDANCE`, `MNA`, `REGULATORY`, `PRODUCT`, `LEGAL`, `MANAGEMENT`, `MACRO`, `OPERATIONS`, `RESEARCH`, `CONTRACT`, `ESG` | required | — |  |
| `sentiment` | `float` | required | ge -1, le 1, unit `dimensionless` |  |
| `impact` | `float` | required | ge -1, le 1, unit `dimensionless` | Move of the log true value when the news is (or becomes) confirmed: 0.10 is about +10.5%. Sector and market news move each symbol by its beta to that factor. Never published. |
| `headline` | `string` | defaults to `''` | max_len 200 | Empty: pm-market-sim writes one from the kind and sentiment. |
| `rumour` | `bool` | defaults to `False` | — | Publish as a RUMOUR; the value moves only on NEWS_CONFIRM. |
| `credibility` | `float` | omitted when unset | ge 0, le 1, unit `dimensionless` |  |

#### `SymbolValue`

One symbol's true value at the step's simulated time.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `symbol` | `string` | required | max_len 16 |  |
| `value` | `float` | required | gt 0, unit `display_price` | Display money, like every price on the engine bus. |

### `sim.value`

**Published by:** `market_sim`

**Transport:** `sim_pub`

**Since:** 1.0

pm-market-sim to the bots, the market makers that anchor to it and the instructor's tools: every symbol's true value after one model step.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `seq` | `int` | required | gt 0, unit `dimensionless` | Step counter; continues across a pm-market-sim restart. |
| `ts_ns` | `int` | required | unit `epoch_nanos` | Publication time. |
| `values` | list of [`SymbolValue`](#symbolvalue) | required | min_items 1 |  |

!!! note

    Batched: one message per step carries every symbol (300 symbols are about 11 KB), so a subscriber sees one consistent cross-section rather than 300 messages from different instants.

    Published during continuous trading only: that is when the model steps.

    A trading day's variance accrues over the continuous phase as the engine reports it, so a day compressed by `pm-scheduler --speed` moves as much as a real one.

**See also:** `sim.state`

### `sim.state`

**Published by:** `market_sim`

**Transport:** `sim_pub`

**Since:** 1.0

pm-market-sim's heartbeat: whether the model is stepping and how far it has got.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `state` | enum: `RUNNING`, `PAUSED` | required | — | RUNNING during continuous trading, PAUSED otherwise. |
| `session` | `string` | required | max_len 32 | The engine session state the model follows. |
| `seq` | `int` | required | unit `dimensionless` | The last sim.value published (0 = none yet). |
| `ts_ns` | `int` | required | unit `epoch_nanos` |  |
| `step_ns` | `int` | required | gt 0, unit `duration_nanos` | Time between steps while running. |
| `symbols` | `int` | required | unit `dimensionless` |  |
| `seed` | `int` | required | unit `dimensionless` |  |

!!! note

    Published once a second whatever the session, so a subscriber can tell "the exchange is closed" (PAUSED) from "pm-market-sim is gone" (no heartbeat).

**See also:** `sim.value`

### `sim.command`

**Published by:** `admin`

**Transport:** `sim_push`

**Since:** 1.0

Instructor tooling to pm-market-sim: one command.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `command_id` | `string` | required | max_len 64 |  |
| `gateway_id` | `string` | required | max_len 32 | The sender; the reply goes to sim.command_ack.<gateway_id>. |
| `action` | enum: `STATUS`, `NEWS_INJECT`, `NEWS_CONFIRM`, `NEWS_RETRACT` | required | — |  |
| `news` | [`NewsRequest`](#newsrequest) | omitted when unset | — | The headline to publish (NEWS_INJECT). |
| `news_id` | `string` | defaults to `''` | max_len 32 | The rumour to confirm or retract. |

!!! note

    pm-market-sim binds its PULL socket to loopback and accepts a command only when `gateway_id` is an ADMIN participant of the deployed configuration.

**See also:** `sim.command_ack.{GW_ID}`

### `sim.command_ack.{gateway_id}`

**Published by:** `market_sim`

**Transport:** `sim_pub`

**Since:** 1.0

pm-market-sim to the commanding tool: the outcome of one command.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `command_id` | `string` | required | max_len 64 |  |
| `accepted` | `bool` | required | — |  |
| `reason` | `string` | defaults to `''` | max_len 256 | Refusal detail, or what was done. |
| `news_id` | `string` | defaults to `''` | max_len 32 | The news.event published, if any. |

**See also:** `sim.command`

## Family `structure`

### `combo.ack.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to gateway: a combo submission was accepted or rejected.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `combo_id` | `string` | required | max_len 64 |  |
| `accepted` | `bool` | required | — |  |
| `reason` | `string` | defaults to `''` | max_len 512 |  |

!!! note

    Three scalars.

    It carried a full ComboOrder.to_dict() state dump until the submission, event and persistence shapes were separated in 5.1c - and no consumer had ever read it: alf_console, alf_gwy, pm-stats and the api_gateway event stream all take only these three.

    Design section 15.4 records that removal.

**See also:** `order.combo`, `combo.status.{GW_ID}`

### `combo.status.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to gateway: a combo moved to a new lifecycle state.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `combo_id` | `string` | required | max_len 64 |  |
| `status` | enum: `PENDING`, `PARTIALLY_MATCHED`, `MATCHED`, `FAILED`, `CANCELLED`, `REJECTED` | required | — | Mirrors models/combo.py::ComboStatus. |
| `reason` | `string` | omitted when empty | max_len 512 | Why a terminal status was reached; absent on the happy path. |

!!! note

    PENDING is never published - it is the state a combo is created in, so the first event a client sees is always a transition out of it.

    `reason` replaced a `details` map carrying exactly one key, always "reason", which both consumers unwrapped on arrival.

    It is omitted when empty, which is what the map's `if reason else None` guard did.

**See also:** `combo.ack.{GW_ID}`

### `oco.ack.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to gateway: an OCO pair was accepted or rejected.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `oco_id` | `string` | required | max_len 64 |  |
| `accepted` | `bool` | required | — |  |
| `reason` | `string` | defaults to `''` | max_len 512 |  |
| `order_id_1` | `string` | defaults to `''` | max_len 64 | The first leg's engine order id. |
| `order_id_2` | `string` | defaults to `''` | max_len 64 | The second leg's engine order id. |

!!! note

    The two order ids are always emitted, as "" on rejection: the hand-written builder put them in the base payload rather than under a guard, and a rejected pair has no orders to name.

    They are what lets a client tie the pair to the two single-order acks that follow.

**See also:** `order.oco`, `oco.cancelled.{GW_ID}`

### `oco.cancelled.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to gateway: one leg of an OCO pair was cancelled because the other was actioned.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `oco_id` | `string` | required | max_len 64 |  |
| `cancelled_order_id` | `string` | required | max_len 64 |  |
| `reason` | `string` | defaults to `''` | max_len 512 |  |

!!! note

    Distinct from order.cancelled, which says an order is gone.

    This says *why* - the sibling filled or was cancelled - and names the pair, which an order-level event cannot.

**See also:** `oco.ack.{GW_ID}`, `order.cancelled.{GW_ID}`

### `oco.cancel_ack.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to gateway: the outcome of an order.oco_cancel.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `oco_id` | `string` | required | max_len 64 |  |
| `accepted` | `bool` | required | — |  |
| `reason` | `string` | defaults to `''` | max_len 512 |  |
| `reject_code` | `string` | omitted when empty | max_len 32 | On a refusal, a member of order.ack's `reject_code` vocabulary (ORDER_NOT_FOUND, ORDER_ALREADY_TERMINAL, GATEWAY_NOT_CONFIGURED, AUTH_REQUIRED); absent when accepted. A string rather than that enum only because the IDL has no shared enum type: the engine is held to the vocabulary by tests/test_engine_structure_cancel_acks.py. |
| `request_tag` | `string` | omitted when empty | max_len 64 | Echoed from the cancel request, so the caller can attribute the outcome. |
| `cancelled_order_ids` | list of `string` | defaults to `[]` | — | The engine order ids the cancel removed; empty on a refusal. |

!!! note

    Every cancel gets exactly one of these, accepted or refused, so a caller (REST's `?wait=ack`) can wait for its own outcome.

    Before WP-API17 a refusal rode the submit ack and a success had no group-level reply at all, so neither could be attributed to the request that asked.

### `combo.cancel_ack.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to gateway: the outcome of an order.combo_cancel.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `combo_id` | `string` | required | max_len 64 |  |
| `accepted` | `bool` | required | — |  |
| `reason` | `string` | defaults to `''` | max_len 512 |  |
| `reject_code` | `string` | omitted when empty | max_len 32 | On a refusal, a member of order.ack's `reject_code` vocabulary (ORDER_NOT_FOUND, ORDER_ALREADY_TERMINAL, GATEWAY_NOT_CONFIGURED, AUTH_REQUIRED); absent when accepted. A string rather than that enum only because the IDL has no shared enum type: the engine is held to the vocabulary by tests/test_engine_structure_cancel_acks.py. |
| `request_tag` | `string` | omitted when empty | max_len 64 | Echoed from the cancel request, so the caller can attribute the outcome. |
| `cancelled_order_ids` | list of `string` | defaults to `[]` | — | The engine order ids the cancel removed; empty on a refusal. |

!!! note

    Every cancel gets exactly one of these, accepted or refused, so a caller (REST's `?wait=ack`) can wait for its own outcome.

    Before WP-API17 a refusal rode the submit ack and a success had no group-level reply at all, so neither could be attributed to the request that asked.

## Family `system`

### Record types

#### `SymbolInfo`

One tradable instrument, as the engine sees it for a given caller. What used to be one entry of `symbols` and one entry of `symbol_meta`, which were always the same instrument written twice. The market-maker fields are resolved per caller, not per symbol: the engine layers the gateway's own policy, the global per-symbol policy and the gateway's per-symbol override before publishing. Two gateways asking at the same moment get different values for the same instrument, which is why they travel on this reply rather than in the reference bundle.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `symbol` | `string` | required | max_len 16 |  |
| `tick_decimals` | `int` | required | ge 0, le 9, unit `dimensionless` | The tick scale, as the integer exponent the engine actually holds. Same field, same name and same meaning as `book.tick_decimals` and `system.eod`'s. It replaces `tick_size`, which was this value passed through `10 ** -n` on the way out and `round(-log10(x))` on the way back in by two consumers, and read under a third spelling by a third. |
| `enforce_mm_obligation` | `bool` | omitted when unset | — | Whether this caller carries a market-making obligation on this instrument. Absent when the caller is not a configured gateway -- regime 3 rather than `false`, because "no obligation configured" and "obligation explicitly disabled" are different answers and the console renders them differently. |
| `mm_max_spread_ticks` | `int` | omitted when unset | ge 0, unit `ticks` | Widest quote that satisfies the obligation. Absent with it. |
| `mm_min_qty` | `int` | omitted when unset | ge 0, unit `shares` | Smallest quote that satisfies the obligation. Absent with it. |
| `prev_close` | `float` | omitted when unset | unit `display_price` | Previous session's closing reference price, from persisted book stats. Absent on an instrument that has never closed, which is a real state on the first day of a deployment. |
| `collar_reference_price_ticks` | `ticks` | omitted when unset | unit `ticks` | The collar's static reference now, as in `risk.band`. The engine publishes `risk.band` at its start, before a client has subscribed, and again at each close; a client that starts after the engine reads the band here (X89). It is not always `prev_close`: after a halted close whose backstop printed nothing it is that print. Absent on an instrument without a collar. |
| `collar_static_low_ticks` | `ticks` | omitted when unset | unit `ticks` | The static band's low end, as in `risk.band`. Absent with the reference. |
| `collar_static_high_ticks` | `ticks` | omitted when unset | unit `ticks` | The static band's high end, as in `risk.band`. Absent with the reference. |
| `collar_dynamic_band_pct` | `float` | omitted when unset | ge 0, unit `dimensionless` | The dynamic band's half-width as a fraction of the last trade price (0.03 = 3 %), as in `risk.band`. Absent with the reference. |
| `last_trade_price_ticks` | `ticks` | omitted when unset | unit `ticks` | The last trade the engine holds for the instrument, the centre of the dynamic band. Absent before the instrument's first trade. |

#### `Collar`

Price-band configuration. The two bands `CollarConfig` reads; a deployment writing other keys under `collar:` in its YAML had them carried onto the wire and read by nothing, and they no longer travel.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `static_band_pct` | `float` | required | ge 0, unit `percent` |  |
| `dynamic_band_pct` | `float` | required | ge 0, unit `percent` |  |

#### `OrderLimits`

Pre-trade order-size and notional caps, as configured on a symbol. Each cap is independently optional: an absent cap is not enforced, the same way an absent `collar` leaves a symbol uncollared.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `max_order_qty` | `int` | omitted when unset | gt 0, unit `shares` | Largest quantity a single order may carry. Absent when no cap is configured. |
| `max_order_value` | `float` | omitted when unset | gt 0, unit `money` | Largest notional (`quantity * price`) a single order may carry. Absent when no cap is configured, and never evaluated for an order that carries no price on the wire -- MARKET and IOC -- which the collar's price bands already skip for the same reason. |

#### `CircuitBreakerLevel`

One rung of a symbol's circuit-breaker ladder, as configured. `name` is the string `circuit_breaker.halt.level` and `admin.action.scope.level` carry onward, and is bounded here to match them.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `name` | `string` | required | max_len 32 |  |
| `price_shift_pct` | `float` | required | gt 0, unit `percent` |  |
| `halt_duration_ns` | `int` | required | ge 0, unit `duration_nanos` | How long a halt at this rung lasts; null for a rung that halts for the rest of the day. A duration, not an instant -- the distinction `epoch_nanos` could not make, and the reason the unit registry gained `duration_nanos` in this phase. See design section 28.7. |

#### `SymbolCircuitBreaker`

A symbol's configured circuit-breaker ladder and its lookback.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `reference_window_ns` | `int` | required | ge 0, unit `duration_nanos` | Lookback window for the reference price. A duration. |
| `levels` | list of [`CircuitBreakerLevel`](#circuitbreakerlevel) | required | — |  |

#### `CheckpointOrder`

One order as a book checkpoint holds it: enough to rebuild the book exactly -- its place in the queue, hidden iceberg quantity, its stop and trailing triggers, and the links to its quote, OCO pair or combo.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `order_id` | `string` | required | max_len 64 |  |
| `gateway_id` | `string` | required | max_len 32 |  |
| `side` | enum: `BUY`, `SELL` | required | — |  |
| `order_type` | enum: `MARKET`, `LIMIT`, `STOP`, `STOP_LIMIT`, `FOK`, `ICEBERG`, `IOC`, `TRAILING_STOP` | required | — |  |
| `tif` | enum: `DAY`, `GTC`, `ATO`, `ATC` | required | — |  |
| `quantity` | `int` | required | ge 0, unit `shares` |  |
| `remaining_qty` | `int` | required | ge 0, unit `shares` | Hidden iceberg quantity included. |
| `price_ticks` | `ticks` | omitted when unset | unit `ticks` |  |
| `stop_price_ticks` | `ticks` | omitted when unset | unit `ticks` | The current trigger (a trailing stop's ratcheted one). |
| `trail_offset_ticks` | `ticks` | omitted when unset | unit `ticks` |  |
| `visible_qty` | `int` | omitted when unset | unit `shares` | An iceberg's slice size. |
| `displayed_qty` | `int` | omitted when unset | unit `shares` | What an iceberg shows now. |
| `priority_seq` | `int` | omitted when unset | unit `dimensionless` | The book's arrival sequence; absent for a trailing stop (checked in list order). |
| `smp_action` | `string` | omitted when unset | — |  |
| `oco_group_id` | `string` | omitted when unset | — |  |
| `quote_id` | `string` | omitted when unset | — |  |
| `combo_parent_id` | `string` | omitted when unset | — |  |

#### `LoadedFile`

One persistence file the engine read at startup, identified by its bytes: a replay can tell which state the run started from.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `name` | `string` | required | max_len 64 | File name in the data dir, e.g. gtc_orders.json. |
| `sha256` | `string` | `null` when unset | max_len 64 | SHA-256 of the file's bytes; null when the file did not exist. |
| `entries` | `int` | required | ge 0, unit `dimensionless` | Orders, combos or symbols the file holds (0 when absent). |

#### `ReferenceSymbol`

One instrument's static configuration. Distinct from `SymbolInfo`, which is the same instrument as a *caller* sees it: this record is identical for every caller and changes only on reload, which is why the bundle can be cached and hashed and the symbols reply cannot.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `symbol` | `string` | required | max_len 16 | Was the map key. Section 19.2. |
| `tick_decimals` | `int` | required | ge 0, le 9, unit `dimensionless` | As on `SymbolInfo`; `tick_size` is gone from here too. |
| `level` | `string` | omitted when unset | max_len 32 | Which risk-control level this symbol resolves to, naming an entry of `risk.levels`. Absent on a symbol with no level configured. |
| `collar` | [`Collar`](#collar) | omitted when unset | — | Both bands or neither -- section 16.2's combination. |
| `order_limits` | [`OrderLimits`](#orderlimits) | omitted when unset | — | The symbol's order-size and notional caps. Configured per symbol and nowhere else -- there is no level or global default -- so an absent cap is one that is not enforced. |
| `circuit_breaker` | [`SymbolCircuitBreaker`](#symbolcircuitbreaker) | omitted when unset | — |  |

#### `RiskLevel`

One named risk-control level. Was a map entry keyed by `name`; section 19.2's shape, with the key as a field.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `name` | `string` | required | max_len 32 |  |
| `collar` | [`Collar`](#collar) | omitted when unset | — | The level's default bands, which a symbol may override. Absent when the level configures none -- previously an empty `collar` object, which said the same thing in more bytes. |

#### `ReferenceRisk`

The risk-control ladder as configured, and which rung is the default.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `default_level` | `string` | omitted when unset | max_len 32 | Names an entry of `levels`. Absent when none is configured. |
| `levels` | list of [`RiskLevel`](#risklevel) | required | — |  |

#### `SessionTimes`

The trading day's clock, as five wall-clock times. Carried by `system.session_schedule` and, nested inside `ReferenceSchedule`, by `system.reference` -- one shape declared once rather than two declarations that can drift apart. The values are strings because that is what the config file holds and what every consumer renders. Individually nullable at the wire level for structural uniformity, though in practice all five are always populated together: `config_loader` rejects a `schedule:` day block that defines some of the five keys but not all.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `pre_open` | `string` | `null` when unset | max_len 32 |  |
| `opening_auction_start` | `string` | `null` when unset | max_len 32 |  |
| `continuous_start` | `string` | `null` when unset | max_len 32 |  |
| `closing_auction_start` | `string` | `null` when unset | max_len 32 |  |
| `closing_auction_end` | `string` | `null` when unset | max_len 32 |  |

#### `NextTransition`

The next session transition: what the session moves to, and when. The same record as `session`'s NextTransition, declared again because a type cannot be shared across families; the wire shape is identical.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `state` | `string` | required | max_len 32 |  |
| `at` | `string` | required | max_len 32 | UTC ISO-8601 instant of the transition. |

#### `Holiday`

One bank holiday in the exchange's holiday calendar.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `date` | `string` | required | max_len 10 | ISO-8601 calendar date, in the session timezone. |
| `name` | `string` | required | max_len 64 | The holiday's name as python-holidays gives it. |

#### `WeeklySchedule`

A fully-resolved weekly session schedule: one `SessionTimes` per weekday (mon..sun, any of which may be null for CLOSED) plus a separate holidays entry, mirroring `edumatcher.engine.config_loader.ScheduleConfig`. The `weekdays`/ `weekend` shortcuts and per-day overrides in the YAML are already resolved by the time this is built -- every field here is one concrete day, never a shortcut. `today`/`today_is_holiday` are a server-computed convenience: the engine already runs the same `python-holidays` lookup for pm-scheduler, so it resolves "which entry applies right now" once and publishes the answer, rather than making every client (in particular a browser) carry its own holiday calendar just to answer that one question. `today` is still `SessionTimes \| null` -- null means CLOSED today, exactly like any other day slot. "Today" is the business date in the session timezone (`locale.session_timezone`), resolved for each reply, so a long run never reports yesterday. `upcoming_holidays` answers the next question, "when is the exchange next on its holiday schedule", the same way. It is computed when the record is built and covers a year, so a client picks the first entry on or after its own today rather than trusting the list to start there.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `mon` | [`SessionTimes`](#sessiontimes) | `null` when unset | — |  |
| `tue` | [`SessionTimes`](#sessiontimes) | `null` when unset | — |  |
| `wed` | [`SessionTimes`](#sessiontimes) | `null` when unset | — |  |
| `thu` | [`SessionTimes`](#sessiontimes) | `null` when unset | — |  |
| `fri` | [`SessionTimes`](#sessiontimes) | `null` when unset | — |  |
| `sat` | [`SessionTimes`](#sessiontimes) | `null` when unset | — |  |
| `sun` | [`SessionTimes`](#sessiontimes) | `null` when unset | — |  |
| `holidays` | [`SessionTimes`](#sessiontimes) | `null` when unset | — | Applied instead of the weekday's own entry on a bank holiday. Null means CLOSED on holidays. |
| `today` | [`SessionTimes`](#sessiontimes) | `null` when unset | — | The entry actually in effect today (holidays entry if today is a bank holiday, else today's weekday entry). Null means CLOSED today. |
| `today_is_holiday` | `bool` | required | — | True only when `today` came from the holidays entry rather than the weekday's own entry. |
| `upcoming_holidays` | list of [`Holiday`](#holiday) | required | max_items 64 | Bank holidays for the configured country from the session date the record was built on, through the following 365 days, ascending. Each one runs on the `holidays` entry. |

#### `ReferenceSchedule`

The venue's calendar configuration: whether sessions run at all, which country's holidays they observe, and the resolved weekly clock. `schedule` is nested rather than flattened beside its two siblings, which is a change to `GET /reference/schedule`. The alternative was declaring `WeeklySchedule`'s fields a second time inline, and a shape described twice is the drift section 1 is about.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `sessions_enabled` | `bool` | required | — |  |
| `country` | `string` | omitted when unset | max_len 2 | ISO 3166-1 alpha-2, for the holiday calendar. Absent when unset. |
| `schedule` | [`WeeklySchedule`](#weeklyschedule) | `null` when unset | — | Null when the deployment configures no `schedule:` block. Regime 2 rather than 3: both readers pass the bundle through verbatim to a caller, and a key that is sometimes absent is harder to consume than one that is sometimes null. |

#### `IndexDefinition`

One index as configured -- its membership and its starting level, not its current one. `GET /history/index-daily` serves the live value; see `index.rebalance`.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `id` | `string` | required | max_len 32 |  |
| `description` | `string` | defaults to `''` | max_len 128 |  |
| `base_value` | `float` | required | unit `dimensionless` | Index points. `dimensionless` to match `index.yaml`. |
| `constituents` | list of `string` | required | — |  |

#### `EodBookLevel`

One aggregated price level of a closing book. The same three fields as `book.BookLevel`, redeclared because records are family-scoped and the IDL has no cross-family reference -- see design section 28.5 on why that stays a known duplication rather than becoming a shared-types construct on the strength of one instance. `price` is required here. `BookLevelPayload`, the hand-written dataclass this replaces, made it optional; the only producer is `OrderBook.snapshot()`, which has never emitted a level without one.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `price` | `float` | required | unit `display_price` |  |
| `qty` | `int` | required | unit `shares` |  |
| `count` | `int` | required | unit `dimensionless` |  |

#### `EodBook`

One symbol's closing book. A deliberately trimmed `book.book_snapshot`: `SystemEodPayload.from_dict` has always dropped `last_qty`, `last_buy_price`, `last_sell_price` and `recent_trades` from the snapshot it is handed, and this record says so rather than leaving it to a `from_dict` a reader has to go and find.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `symbol` | `string` | required | max_len 16 |  |
| `tick_decimals` | `int` | required | ge 0, le 9, unit `dimensionless` | The scale these display prices were produced at. |
| `bids` | list of [`EodBookLevel`](#eodbooklevel) | required | — | Descending by price. |
| `asks` | list of [`EodBookLevel`](#eodbooklevel) | required | — | Ascending by price. |
| `last_price` | `float` | omitted when unset | unit `display_price` | Absent on an instrument that never traded. |

#### `HaltedSymbol`

One currently-halted instrument. The circuit-breaker detail is present only when a circuit breaker is what halted it: an ADMIN halt sets the flag without a breaker behind it, so the three fields travel together or not at all -- section 16.2's combination, expressed as three regime-3 fields rather than a record because they are three independent CALF-side values and no reader holds them as a unit (section 26.2's reasoning, second application).

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `symbol` | `string` | required | max_len 16 |  |
| `resume_at_ns` | `int` | omitted when unset | unit `epoch_nanos` | When the halt lapses. Null on an indefinite halt. |
| `level` | `string` | omitted when unset | max_len 32 | The rung that triggered it. Bounded to match the ladder. |
| `halt_source` | `string` | omitted when unset | max_len 32 |  |

#### `Position`

One instrument the gateway is not flat in. Only non-zero net positions are reported, so an empty list means flat everywhere.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `symbol` | `string` | required | max_len 16 |  |
| `net_qty` | `int` | required | unit `shares` | Positive is long, negative is short. Never zero. |
| `avg_cost` | `float` | required | ge 0, unit `display_price` | Volume-weighted entry price; 0.0 when unknown. |

#### `ActiveQuote`

One active two-sided quote, with both legs' live order state. What a market maker reads on reconnect to find out what it already has resting. A leg whose order is gone reports `MISSING` with zero quantities rather than being omitted: the quote still exists as far as the engine's index is concerned, and a bootstrap that silently dropped one side would let a bot re-quote into its own resting order.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `quote_id` | `string` | required | max_len 64 |  |
| `gateway_id` | `string` | required | max_len 32 |  |
| `symbol` | `string` | required | max_len 16 |  |
| `state` | `string` | required | max_len 32 |  |
| `bid_order_id` | `string` | required | max_len 64 |  |
| `ask_order_id` | `string` | required | max_len 64 |  |
| `bid_price` | `float` | `null` when unset | unit `display_price` |  |
| `ask_price` | `float` | `null` when unset | unit `display_price` |  |
| `bid_qty` | `int` | required | ge 0, unit `shares` |  |
| `ask_qty` | `int` | required | ge 0, unit `shares` |  |
| `bid_remaining_qty` | `int` | required | ge 0, unit `shares` |  |
| `ask_remaining_qty` | `int` | required | ge 0, unit `shares` |  |
| `bid_status` | `string` | required | max_len 32 |  |
| `ask_status` | `string` | required | max_len 32 |  |

#### `QuoteLeg`

One live leg of an active quote, with its order's current state.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `quote_id` | `string` | required | max_len 64 |  |
| `order_id` | `string` | required | max_len 64 |  |
| `symbol` | `string` | required | max_len 16 |  |
| `leg_side` | enum: `BUY`, `SELL` | required | — | Which side of the quote this leg is. Exactly two producers. |
| `price` | `float` | omitted when unset | unit `display_price` | Leg limit price in display money. A quote leg is always a priced limit order; null only if the resting order's price is somehow unavailable. |
| `qty` | `int` | required | ge 0, unit `shares` |  |
| `remaining` | `int` | required | ge 0, unit `shares` |  |
| `filled` | `int` | required | ge 0, unit `shares` |  |
| `status` | `string` | required | max_len 32 |  |
| `quote_status` | `string` | required | max_len 32 |  |

#### `QuoteLegSnapshot`

A leg as it stood when its quote left the book. No live qty/remaining here in the sense the name suggests -- these are the final values, recorded at removal, because once an order leaves the book its state is not available anywhere in the engine.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `order_id` | `string` | required | max_len 64 |  |
| `price` | `float` | omitted when unset | unit `display_price` | Leg limit price in display money, as it stood at removal. Mirrors `QuoteLeg.price` so an ACTIVE row and a RECENT row for the same leg read the same; null when the order's price was unavailable at snapshot time. |
| `qty` | `int` | required | ge 0, unit `shares` |  |
| `remaining` | `int` | required | ge 0, unit `shares` |  |
| `filled` | `int` | required | ge 0, unit `shares` |  |
| `status` | `string` | required | max_len 32 |  |

#### `RecentQuote`

One recently-removed quote, from the engine's bounded per-gateway inactivation history. A quote-level summary rather than a per-leg one. Does not survive an engine restart.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `quote_id` | `string` | required | max_len 64 |  |
| `symbol` | `string` | required | max_len 16 |  |
| `bid_order_id` | `string` | required | max_len 64 |  |
| `ask_order_id` | `string` | required | max_len 64 |  |
| `quote_status` | `string` | required | max_len 32 |  |
| `reason` | `string` | required | max_len 64 | Why it was removed. `quote_status` is derived from this. |
| `removed_at_ns` | `int` | required | unit `epoch_nanos` |  |
| `bid_leg` | [`QuoteLegSnapshot`](#quotelegsnapshot) | `null` when unset | — | Null when the quote had no bid leg to record. |
| `ask_leg` | [`QuoteLegSnapshot`](#quotelegsnapshot) | `null` when unset | — |  |

#### `LiveCircuitBreaker`

A symbol's circuit breaker as it stands right now. The live counterpart to `ReferenceSymbol.circuit_breaker`, which is the configuration.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `halted` | `bool` | required | — |  |
| `reference_price` | `float` | `null` when unset | unit `display_price` |  |
| `trigger_price` | `float` | `null` when unset | unit `display_price` |  |
| `triggered_level` | `string` | `null` when unset | max_len 32 |  |
| `expansion_index` | `int` | `null` when unset | ge 0, unit `dimensionless` |  |
| `corridor_low` | `float` | `null` when unset | unit `display_price` | Flat, and named without the `corridor.` box it used to sit in. `_corridor_payload` returns `{corridor_low, corridor_high, expansion}` and `risk_state` nested that under a key called `corridor`, so the wire read `corridor.corridor_low` -- the prefix and the box saying the same thing twice. The same helper is splatted *flat* into `circuit_breaker.halt`, so one producer was emitting two shapes of one value. Flat here matches the event. See design 29.2. |
| `corridor_high` | `float` | `null` when unset | unit `display_price` |  |
| `corridor_expansion` | `int` | `null` when unset | ge 0, unit `dimensionless` | The ACE expansion count that goes with the bounds above. Distinct from `expansion_index`, which is always a real integer; this one is null exactly when the corridor is. |
| `resume_at_ns` | `int` | `null` when unset | unit `epoch_nanos` |  |

#### `SymbolRiskState`

One symbol's live risk state. Was a map entry keyed by symbol -- section 19.2's shape for the twelfth time.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `symbol` | `string` | required | max_len 16 |  |
| `collar_reference_price` | `float` | omitted when unset | unit `display_price` | Absent on a symbol with no collar configured. |
| `circuit_breaker` | [`LiveCircuitBreaker`](#livecircuitbreaker) | omitted when unset | — | Absent on a symbol with no circuit breaker configured. |

#### `GatewayInfo`

One configured participant, and whether it is connected right now.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `id` | `string` | required | max_len 32 |  |
| `role` | `string` | required | max_len 32 |  |
| `description` | `string` | defaults to `''` | max_len 128 |  |
| `connected` | `bool` | required | — |  |
| `connected_since_ns` | `int` | omitted when unset | unit `epoch_nanos` | When the engine accepted the current connection. Absent while offline. |

#### `SymbolVolume`

One instrument's traded volume so far today. Was a map entry keyed by symbol; the key is a field now, as everywhere else in this family.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `symbol` | `string` | required | max_len 16 |  |
| `qty` | `int` | required | ge 0, unit `shares` |  |
| `value` | `float` | required | ge 0, unit `money` | Traded notional, rounded to two decimals by the producer. |
| `trades` | `int` | required | ge 0, unit `dimensionless` |  |

### `system.gateway_connect`

**Published by:** `admin`, `api_gateway`, `gateway`

**Transport:** `engine_pub`, `engine_push`

**Since:** 1.0

Gateway to engine: authenticate this participant. Sent over PUSH/PULL rather than the pub bus; it carries a topic so the audit log can classify it alongside everything else.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 | Who is connecting. The engine's PULL socket is a boundary of its own -- section 22.3 -- so this is clamped on arrival. |

**See also:** `system.gateway_auth.{GW_ID}`, `system.gateway_disconnect`

### `system.gateway_auth.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to all subscribers: a participant's connection was accepted or rejected. The PUB-side answer to `system.gateway_connect`, and the widest-read message in this half -- five consumers structurally, and it is in `PRIVATE_PREFIXES`.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `accepted` | `bool` | required | — |  |
| `reason` | `string` | defaults to `''` | max_len 512 | Why it was rejected; "" on acceptance. Regime 1, because `GatewayAuthPayload.to_dict` has always emitted the key. |
| `description` | `string` | defaults to `''` | max_len 128 | The gateway's configured display name. Regime 1, as above. |

!!! note

    `gateway_id` is in the topic AND the body, and every consumer reads it from the body -- `balf_gwy` dispatches on the topic suffix and then reads the payload's copy.

    So the field is listed in `include:` explicitly.

    Section 26.4: `include: all` means "every field except the topic parameters", and taking the default here would have dropped the key from the wire with `pm-msgen check` still passing.

**See also:** `system.gateway_connect`, `system.gateway_bye.{GW_ID}`

### `system.gateway_reject`

**Published by:** `api_gateway`, `gateway`

**Transport:** `engine_pub`, `engine_push`

**Since:** 1.0

Gateway to engine: I refused a participant's request myself, before the engine saw it. Authentication, role and rate-limit refusals are decided in the ALF, BALF and REST gateways and never reach the engine, so without this the exchange could neither show nor disprove "I sent it and you ignored it". PUSH/PULL like `gateway_connect`; the engine echoes it onto the bus like any command, which is how the audit trail comes to hold it. Malformed frames and field-validation refusals are deliberately not reported: they are counted by the gateway, and any one of them is unfalsifiable noise rather than a disputable decision.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `source` | enum: `ALF`, `BALF`, `REST` | required | — | Which gateway refused the request. |
| `gateway_id` | `string` | defaults to `''` | max_len 32 | The participant the gateway believed it was talking to; "" before authentication. Claimed, not proven. Never an API key. |
| `peer` | `string` | defaults to `''` | max_len 64 | Remote address of the connection (host:port). |
| `reject_code` | enum: `AUTH_REQUIRED`, `AUTH_FAILED`, `ROLE_DENIED`, `RATE_LIMITED` | required | — | The same codes `order.ack` uses for these refusals. |
| `reason` | `string` | defaults to `''` | max_len 256 |  |
| `count` | `int` | defaults to `1` | ge 1, unit `dimensionless` | Refusals this record stands for: itself plus those folded in since the last record for the same peer and code. |
| `ts_ns` | `int` | required | ge 0, unit `epoch_nanos` | The gateway's clock when it refused. |

!!! note

    A gateway reports at most one record per peer host and reject code per second and carries the number it folded in as `count`, so a client flooding refused commands cannot flood the engine through this message, even with a new connection (source port) per request.

**See also:** `system.gateway_connect`, `order.ack.{GW_ID}`

### `system.gateway_disconnect`

**Published by:** `admin`, `api_gateway`, `gateway`

**Transport:** `engine_pub`, `engine_push`

**Since:** 1.0

Gateway to engine: I am leaving cleanly. PUSH/PULL, like `gateway_connect`; the engine republishes it as `gateway_bye` so PUB subscribers hear about it at all.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `reason` | `string` | defaults to `''` | max_len 512 |  |

**See also:** `system.gateway_bye.{GW_ID}`, `system.gateway_connect`

### `system.gateway_heartbeat`

**Published by:** `api_gateway`, `gateway`

**Transport:** `engine_pub`, `engine_push`

**Since:** 1.0

Gateway to engine: this participant's process is still alive. A process that dies without sending `gateway_disconnect` (kill -9, a crashed host, a dropped network) would otherwise keep its ID marked connected for ever, and the engine refuses a second connect for an ID that is already connected. The engine counts the beats it expects -- one per `interval_sec` -- and disconnects the session, applying its `disconnect_behaviour`, after three consecutive misses. The clock starts at connect, at the default 60-second interval until the first beat carries the sender's own, so a session that never sends one is timed out too.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `interval_sec` | `int` | required | ge 1, le 3600, unit `dimensionless` | Seconds between this sender's beats. Carried on every beat so the engine needs no per-client setting; the bound stops a client declaring an interval so long that its ID could never be reclaimed. |

**See also:** `system.gateway_connect`, `system.gateway_disconnect`

### `system.gateway_bye.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to all subscribers: a participant has disconnected. The PUB-side counterpart to `gateway_auth`. The inbound `system.gateway_disconnect` is a PULL message and never reaches subscribers, so without this broadcast clearing could not close the matching session.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `reason` | `string` | defaults to `''` | max_len 512 |  |

!!! note

    `gateway_id` is in the topic and the body, and `clearing` -- the only structural reader -- takes it from the body.

    Enumerated for the same reason as `gateway_auth`.

**See also:** `system.gateway_disconnect`, `system.gateway_auth.{GW_ID}`

### `system.eod`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to all subscribers, once, before shutdown: the closing book of every instrument. Four consumers -- clearing, index, stats and the RALF gateway -- which is the widest fan-out in this half, and the reason the record is declared rather than left to a `from_dict`.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `books` | list of [`EodBook`](#eodbook) | required | — | One per instrument the engine had a book for, unordered. |
| `last_trade_id` | `string` | `null` when unset | max_len 32 | The id of the last trade this engine run made, null for a run without trades. Trade ids restart with every run, so without it a subscriber cannot tell trades lost just before the stop from a clean end: one that holds an older id of this run lost the rest. |

!!! note

    A broadcast with no request: nothing asks for end of day, the engine announces it.

    That is why it has no `_request` sibling and why it is in this half rather than 6.1f's request/reply pairs.

**See also:** `book.{SYMBOL}`, `session.state`

### `system.book_checkpoint.{symbol}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.3

One symbol's whole book, for the audit: every resting order in priority order with its hidden quantity, every armed stop with its current trigger, the last prices. Published for every symbol after startup (what the restore and the seeds made), after each session transition, and at shutdown. A replay can start from any of them -- an audit that begins mid-day, or continues after an engine restart -- and, where it already holds the book, compare order by order.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `symbol` | `string` | required | max_len 16 |  |
| `reason` | enum: `STARTUP`, `PHASE`, `SHUTDOWN` | required | — |  |
| `phase` | `string` | required | max_len 32 | The session state the book is in. |
| `bids` | list of [`CheckpointOrder`](#checkpointorder) | required | — |  |
| `asks` | list of [`CheckpointOrder`](#checkpointorder) | required | — |  |
| `buy_stops` | list of [`CheckpointOrder`](#checkpointorder) | required | — |  |
| `sell_stops` | list of [`CheckpointOrder`](#checkpointorder) | required | — |  |
| `trailing_stops` | list of [`CheckpointOrder`](#checkpointorder) | required | — |  |
| `last_trade_price_ticks` | `ticks` | omitted when unset | unit `ticks` |  |
| `last_buy_price_ticks` | `ticks` | omitted when unset | unit `ticks` |  |
| `last_sell_price_ticks` | `ticks` | omitted when unset | unit `ticks` |  |
| `last_trade_id` | `string` | omitted when unset | — | The trade that set the last trade price. |
| `tick_decimals` | `int` | omitted when unset | ge 0, le 9, unit `dimensionless` | Decimal scale of the `*_ticks` prices in this message (1 tick = 10^-tick_decimals) -- the symbol's. Every message that carries a tick price carries its scale, so a reader of one line, or of a window of the trail that begins long after the book snapshot that declared it, can turn it into money without guessing. Absent when the message carries no tick price. |

!!! note

    `bids` and `asks` are in matching priority (best price first, then arrival); `buy_stops` and `sell_stops` in the order they would trigger; `trailing_stops` in the order they are checked.

**See also:** `system.startup`, `engine.trace.{SYMBOL}`, `book.{SYMBOL}`

### `system.startup`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.3

Engine to all subscribers, the first message of every start, before the restore: which engine, which configuration and which persisted state this run began from. Makes an audit trail self-describing -- a replay rebuilds the engine from this message alone, years later, without the data dir's `ref_data/` (which the next deploy overwrites) or a guess at the engine version. Also the marker of an engine start: every per-topic `seq` begins again after it.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `format_version` | `int` | required | ge 1, unit `dimensionless` | Version of this message's meaning; 1 at EduMatcher 1.0. |
| `engine_version` | `string` | required | max_len 64 | The installed edumatcher package version. |
| `git_commit` | `string` | required | max_len 64 | `git describe --always --dirty` of the source the engine runs from; "unknown" for an installed wheel. The package version stays put between releases, the commit does not. |
| `python_version` | `string` | required | max_len 32 |  |
| `run_seq` | `int` | required | ge 0, unit `dimensionless` | The engine-run sequence this start took (trade id prefix). |
| `config_sha256` | `string` | `null` when unset | max_len 64 | SHA-256 of the compiled config artifact; null when none is deployed. |
| `config` | `string` | `null` when unset | — | The compiled config artifact, verbatim JSON text; null when the engine runs on a YAML config or none. |
| `loaded` | list of [`LoadedFile`](#loadedfile) | required | max_items 8 | The persistence files the restore reads: orders, combos, book statistics. |

!!! note

    `config` is the compiled artifact as `pm-config-deploy` wrote it, verbatim (about 250 KB for 300 symbols), so `config_sha256` is the artifact file's hash and `config_artifact.decode(config)` gives back exactly what the engine loaded.

**See also:** `system.startup_recovery`, `system.recovery_item`

### `system.startup_recovery`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.1

Engine to all subscribers, once, right after `_restore_gtc()` and before the config-seed step runs: how much of the previous session's resting state came back. Every one of these counts previously only reached `log.info`/`log.error` — invisible to `pm-audit`, which is a bare PUB subscriber and sees nothing that is not published (see ../../docs/books/operator-gateways-and-recovery/part-2-observe-and-recover/020-audit-trail.md). A post-mortem investigating "why does the book look different after a restart" needs this the same way it needs `order.cancelled` for a live cancel.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `restored_orders` | `int` | required | ge 0, unit `dimensionless` | GTC/same-day-DAY orders successfully restored to their book. |
| `discarded_stale_day_orders` | `int` | required | ge 0, unit `dimensionless` | TIF=DAY orders discarded because the business day rolled over. |
| `discarded_unconfigured_orders` | `int` | required | ge 0, unit `dimensionless` | Orders the deployed configuration no longer allows: their symbol or participant is not configured, or they are a seed quote whose market maker and symbol have no seed in it (a seed belongs to the configuration that declared it). |
| `failed_orders` | `int` | required | ge 0, unit `dimensionless` | Persisted orders that raised during restore and were skipped. |
| `quote_remnants_restored` | `int` | required | ge 0, unit `dimensionless` | Restored quote-origin legs whose sibling did not survive, so they rest as plain orders rather than being rejoined into QuoteIndex. |
| `rebuilt_quotes` | `int` | required | ge 0, unit `dimensionless` | Active QuoteIndex entries rebuilt from both-legs-restored quotes. |
| `restored_combos` | `int` | required | ge 0, unit `dimensionless` | GTC combos restored from the previous session. |
| `failed_book_stats` | `int` | required | ge 0, unit `dimensionless` | Symbols whose persisted book statistics (`book_stats.json`) were corrupt: the entry skipped, or only its circuit-breaker window dropped. An unreadable file counts as one. The file is kept aside as `book_stats.json.corrupt-<UTC stamp>`. |

!!! note

    A broadcast with no request, like `system.eod` — nothing asks for a recovery summary, the engine announces it once at startup.

**See also:** `book.{SYMBOL}`, `auction.result`

### `system.recovery_item`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.2

Engine to all subscribers: one restored, discarded or failed entity from `_restore_gtc()` (AR-0.5). `startup_recovery`'s order and combo counts say *how many*; this says *which ones* — "which order failed to restore?" was unanswerable from either the counts alone or the process log, since a post-mortem investigating a startup only sees what was published (see ../../docs/books/operator-gateways-and-recovery/part-2-observe-and-recover/020-audit-trail.md). Published once per entity, before the single summary `startup_recovery` broadcast, so the counts there are the cross-check: `restored_orders + discarded_stale_day_orders + discarded_unconfigured_orders + failed_orders` must equal the number of ORDER-kind recovery_item lines whose outcome is RESTORED, DISCARDED_STALE_DAY, DISCARDED_UNCONFIGURED or FAILED respectively, and `restored_combos` must equal the number of COMBO-kind lines.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `entity_id` | `string` | required | max_len 64 | The order id (ORDER) or combo id (COMBO) this line is about. |
| `kind` | enum: `ORDER`, `COMBO` | required | — | What restore_gtc() was processing. |
| `outcome` | enum: `RESTORED`, `DISCARDED_STALE_DAY`, `DISCARDED_UNCONFIGURED`, `FAILED`, `QUOTE_REMNANT` | required | — | RESTORED/DISCARDED_STALE_DAY/DISCARDED_UNCONFIGURED/FAILED come from the main GTC-order (or GTC-combo) restore pass and are mutually exclusive per entity. DISCARDED_UNCONFIGURED is an order the deployed configuration no longer allows (see `startup_recovery.discarded_unconfigured_orders`). QUOTE_REMNANT is a second, additional line for a RESTORED quote-origin order whose sibling leg did not come back — see the example_note above. COMBO-kind lines are always RESTORED today: `load_gtc_combos()` has no per-combo guard, so there is no combo failure path to report yet. |
| `symbol` | `string` | omitted when unset | max_len 16 | The instrument, for an ORDER-kind line. Null for COMBO, which may span more than one symbol across its legs and has none of its own. |
| `detail` | `string` | omitted when empty | max_len 512 | Free text, when there is something worth saying beyond kind and outcome — the exception message for a FAILED order, in particular. |

!!! note

    `QUOTE_REMNANT` is deliberately not exclusive with `RESTORED`: a quote-origin order whose sibling leg did not survive is *both* one of `restored_orders` (it rests on the book, ordinarily) *and* one of `quote_remnants_restored` (it is not quote-managed going forward) — `_restore_gtc()` has always counted it in both totals, so it gets two recovery_item lines with the same entity_id, not one that overwrites the other.

    `rebuilt_quotes` — an active QuoteIndex entry rebuilt once *both* legs of a quote survive — is deliberately not an entity here.

    It is a pairing of two already-reported order ids, not a persisted thing with an id of its own to fail or be discarded; the summary count on `startup_recovery` is the whole story for it, same as it always was.

**See also:** `system.startup_recovery`

### `system.quote_seed_skipped`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.3

Engine to all subscribers: a configured seed quote the engine did not inject at startup because `seed_once` is set and the gateway already has an active quote in that symbol, restored from the persisted orders. A seed that fires leaves its own legs' acks; one that does not left no trace but a line in the process log, so a post-mortem asking "why is MM01's quote in this book not the configured seed?" could only infer it from the seed's absence.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 | The market maker the seed is configured for. |
| `symbol` | `string` | required | max_len 16 |  |
| `quote_id` | `string` | required | max_len 64 | The seed's quote id: the one that was not injected. |
| `reason` | enum: `ACTIVE_QUOTE_RESTORED` | required | — | `seed_once` is set and an active quote was restored. |

**See also:** `system.recovery_item`, `system.quote_bootstrap.{GW_ID}`

### `system.diagnostic`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.1

Engine to all subscribers: an internal failure or anomaly that the engine absorbed and kept running past, so trading was not interrupted but the event still happened and a post-mortem needs to see it. Before this existed, a maintenance-flush exception, a handler crash, an undecodable inbound message, or a message on an unhandled topic reached only the process log — `pm-audit`'s bare PUB subscription on the engine's :5556 socket (see ../../docs/books/operator-gateways-and-recovery/part-2-observe-and-recover/020-audit-trail.md) never saw any of them, so a bug that only ever showed up as "the book snapshot stopped updating" or "an order silently never got a reply" had no trail to replay. This does not replace logging (the process log keeps the full traceback); it is the wire-visible marker that something in `component` happened, with enough detail to go find the log line.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `component` | enum: `MAINTENANCE_FLUSH`, `DISPATCH_ERROR`, `UNDECODABLE_MESSAGE`, `UNROUTED_TOPIC` | required | — | Which internal area this diagnostic came from. |
| `detail` | `string` | required | max_len 256 | What within component — the flush function name, the message topic, or empty when there is no finer-grained name (an undecodable message has no topic to report). |
| `error` | `string` | defaults to `''` | max_len 512 | The exception text, when this diagnostic came from one. |
| `count` | `int` | required | ge 0, unit `dimensionless` | This component's running occurrence count for the process lifetime — the same counter the log line already reports, carried onto the wire so a subscriber can tell a first occurrence from a recurring one without correlating timestamps against the log. |

!!! note

    Deliberately generic — a `component`/`detail`/`error` triple rather than one message type per failure mode, because the failure modes (a maintenance flush, a dispatch-handler crash, an undecodable pull message, an unrouted topic) share nothing structural beyond "engine kept running, something still needs recording.".

**See also:** `order.ack.{GW_ID}`

### `system.symbols_request`

**Published by:** `admin`, `api_gateway`, `gateway`, `stats`

**Transport:** `engine_push`

**Since:** 1.0

Caller to engine: which instruments are tradable, and on what terms for me.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 | Both the correlation key for the reply topic and the identity the market-maker fields are resolved against. |

**See also:** `system.symbols.{GW_ID}`

### `system.symbols.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to caller: the tradable instruments, with the tick scale and this caller's market-making terms for each.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 | Topic-only; dropped from the body by the default projection. |
| `symbols` | list of [`SymbolInfo`](#symbolinfo) | required | — | Sorted by symbol, as the engine iterates its books. |

!!! note

    The default projection is right here: `gateway_id` names the caller in the topic and has never been in the body.

    Verified against the producer rather than assumed -- section 26.4 is the case where assuming cost five wires a field.

    One collection, not two.

    The old payload carried `symbols` as a list of strings beside `symbol_meta` as a map from those same strings to their metadata, built in the same loop; nine readers joined them back together.

    The join is gone.

**See also:** `system.symbols_request`, `system.reference.{GW_ID}`

### `system.reference_request`

**Published by:** `api_gateway`

**Transport:** `engine_push`

**Since:** 1.0

Any caller to engine: the compiled reference-data bundle. Static configuration only -- nothing that changes during a session.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 | Correlation key only. The API gateway passes an API key here for read-only callers, since the bundle does not vary by caller and this only has to be unique. |

**See also:** `system.reference.{GW_ID}`, `system.reference_reload`

### `system.reference.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to caller: every piece of static venue configuration in one round trip -- tick scales, risk levels, circuit-breaker ladders, index definitions and the calendar -- with a hash that changes when any of it does.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 64 | Topic-only; dropped from the body by the default projection. Bounded at 64 rather than 32 because the API gateway passes an API key here for read-only callers. |
| `symbols` | list of [`ReferenceSymbol`](#referencesymbol) | required | — | Sorted by symbol. Was a map keyed by it. |
| `risk` | [`ReferenceRisk`](#referencerisk) | required | — |  |
| `indexes` | list of [`IndexDefinition`](#indexdefinition) | required | — | Already a list of records before this phase. |
| `schedule` | [`ReferenceSchedule`](#referenceschedule) | required | — |  |
| `config_version` | `string` | `null` when unset | max_len 64 | Truncated SHA-256 of the bundle, without the schedule's per-day fields (`today`, `today_is_holiday`, `upcoming_holidays`), so the same configuration has the same version every day. Null before a config is loaded, which is the only remaining difference between the two states the old two-shape reply used to distinguish. Regime 2: every consumer compares it, so the key has to be there to compare. |

!!! note

    The whole payload was a `dict[str, Any]` passed to `encode` unread.

    One producer builds it -- `_rebuild_reference_cache` -- with five fixed top-level keys, so it was a record nobody had written down.

    ONE SHAPE, ALWAYS.

    Before an engine config is loaded the reply used to be `{"config_version": null}` and nothing else: a second payload shape for the same topic, which every slicing endpoint compensated for with a `.get(key, {})` default.

    The bundle is now always complete, with empty collections and a null version, and the compensating defaults go with it.

    REST-VISIBLE.

    `api_gateway/routers/reference.py` returns slices of this bundle verbatim, so `reference.symbols` becoming a list of records and `reference.schedule` gaining a level of nesting change `GET /reference/symbols` and `GET /reference/schedule`.

    Sanctioned, and the better JSON in both cases -- a list of objects each carrying its own `symbol` is what a client can iterate without knowing the keys.

    `../../docs/books/operator-gateways-and-recovery/part-1-gateways/050-api-gateway.md` moves with it.

**See also:** `system.reference_request`, `system.reference_reload_ack.{GW_ID}`, `system.symbols.{GW_ID}`

### `system.reference_reload`

**Published by:** `api_gateway`

**Transport:** `engine_pub`, `engine_push`

**Since:** 1.0

ADMIN to engine: re-read static reference data from disk. Deliberately narrower than a startup load -- it never re-seeds quotes, creates or removes books, or touches session and halt state, so a reload that changed the symbol set is rejected rather than partially applied. The engine also rejects reloads when the active config cannot be reconstructed from the audit trail: compiled artifacts have no reloadable source file, and YAML fallback config is not recorded in system.startup. Deploy a compiled artifact and restart to apply config changes without making the audit trail ambiguous.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `command_id` | `string` | required | max_len 64 | Correlated by the ack. Read off the wire unclamped before this phase, and quoted straight into a bounded ack field -- section 22.3's silent non-answer, four reply paths. |

**See also:** `system.reference_reload_ack.{GW_ID}`, `system.reference.{GW_ID}`

### `system.reference_reload_ack.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to ADMIN: the reload verdict, and the new configuration hash when it took.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 | Topic-only; dropped from the body by the default projection. |
| `command_id` | `string` | required | max_len 64 |  |
| `accepted` | `bool` | required | — |  |
| `config_version` | `string` | omitted when unset | max_len 64 | Present on acceptance. |
| `reason` | `string` | omitted when unset | max_len 512 | Present on rejection. |

!!! note

    The default projection is right: `gateway_id` is topic-only and has never been in the body.

    `config_version` and `reason` are the two halves of the verdict and never travel together -- an accepted reload carries the version, a rejected one carries the reason.

**See also:** `system.reference_reload`

### `system.session_state_request`

**Published by:** `admin`, `api_gateway`, `gateway`, `scheduler`

**Transport:** `engine_push`

**Since:** 1.0

Caller to engine: what session are we in, without advancing it. The scheduler is the dominant producer -- it asks rather than assuming, because it is not the only thing that can move the session.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |

**See also:** `system.session_status.{GW_ID}`, `session.state`

### `system.session_status.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to caller: the current session state, on request. The polled answer to the `session.state` broadcast, for a caller that has just started and missed the last transition.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 | Topic-only; dropped from the body by the default projection. |
| `state` | `string` | required | max_len 32 | Same values as `session.state.state`. |
| `state_since` | `string` | required | max_len 32 | UTC instant the engine entered `state` -- its last accepted transition, else its start -- as `YYYY-MM-DDTHH:MM:SS.mmmZ`. Lets a caller tell a state left over from an earlier day, such as a `CONTINUOUS` whose close never came, from the same state entered today. |
| `sessions_enabled` | `bool` | required | — | False when the deployment runs continuously with no session schedule at all, which makes `state` advisory. |
| `next` | [`NextTransition`](#nexttransition) | omitted when unset | — | The countdown target the engine holds, as `session.state.next` last carried it or `session.next` announced it. Lets a caller that missed the last transition still count down to the next one. |
| `last_trade_id` | `string` | `null` when unset | max_len 32 | The id of the last trade this engine run has made so far, null before its first: what `system.eod` will name if the run ends now. |
| `time_scale` | `int` | required | ge 1, unit `dimensionless` | The engine configuration's `time_scale`: its circuit-breaker durations are divided by it, so a halt's reopening call lasts 1/`time_scale` of its configured time. 1 when not scaled. pm-ai-swarm multiplies its decision rate on a halted symbol by it, so a scaled call still collects the orders an unscaled one would. |

!!! note

    Default projection: `gateway_id` is topic-only.

    `state` is a plain bounded string rather than an enum, matching `session.state.state` -- the value set lives in the session machine, and enumerating it in two specs would be two places to update.

**See also:** `session.state`, `system.session_state_request`

### `system.session_schedule_request`

**Published by:** `admin`, `api_gateway`

**Transport:** `engine_push`

**Since:** 1.0

Operator to engine: the configured session schedule.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |

**See also:** `system.session_schedule.{GW_ID}`, `system.reference.{GW_ID}`

### `system.session_schedule.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to operator: the trading day's clock as configured. The same `SessionTimes` record `system.reference` carries, which is what forced these two topics into one phase.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 | Topic-only; dropped from the body by the default projection. |
| `sessions_enabled` | `bool` | required | — |  |
| `schedule` | [`WeeklySchedule`](#weeklyschedule) | `null` when unset | — | Null when no `schedule:` block is configured. |

!!! note

    Default projection: `gateway_id` is topic-only.

    Both readers -- `commands/client.py` and `GET /admin/schedule` -- pass the payload through to a caller without touching a key, so nothing structural constrains the presence regime here; `schedule` is regime 2 to match the copy inside `ReferenceSchedule` rather than because a reader needs it.

    It was `schedule or {}` before, so an unconfigured venue sent an empty object where it now sends null.

**See also:** `system.session_schedule_request`, `system.reference.{GW_ID}`

### `system.halt_status_request`

**Published by:** `api_gateway`

**Transport:** `engine_push`

**Since:** 1.0

Any process to engine: which instruments are halted now.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |

**See also:** `system.halt_status.{GW_ID}`, `circuit_breaker.halt.{SYMBOL}`

### `system.halt_status.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to caller: every currently-halted instrument, with the breaker state behind it where a breaker is what halted it. The polled answer to the `circuit_breaker.halt` broadcast, for a caller that has just started and missed it.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 | Topic-only; dropped by the default projection. |
| `halted` | list of [`HaltedSymbol`](#haltedsymbol) | required | — |  |

!!! note

    An empty list means nothing is halted, which is the normal reply.

    The three optional fields are present together or not at all: an ADMIN halt sets the flag with no breaker behind it.

**See also:** `system.halt_status_request`, `system.risk_state.{GW_ID}`

### `system.position_request`

**Published by:** `gateway`

**Transport:** `engine_push`

**Since:** 1.0

Gateway to engine: what am I holding.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 | Both the correlation key and the account being asked about. Any caller may ask about any gateway (`POS\|GW=`, the admin REST endpoint): the handler answers from `_gateway_positions[gateway_id]` and nothing else. |

**See also:** `system.position_snapshot.{GW_ID}`

### `system.position_snapshot.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to gateway: per-symbol net position and average cost, for the asking gateway only.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 | Topic-only; dropped by the default projection. |
| `positions` | list of [`Position`](#position) | required | — |  |
| `status` | enum: `OK`, `NOT_CONNECTED`, `UNKNOWN_GATEWAY` | defaults to `'OK'` | — | `OK`: the gateway is connected. `NOT_CONNECTED`: a configured participant that is logged off; the list is still its own, as the engine holds it. `UNKNOWN_GATEWAY`: no participant has this id, so the list is empty. |

!!! note

    Any configured participant is answered, connected or not, and `status` tells "logged off" and "no such id" apart from "flat".

    A logged-off trader keeps its position, so an empty list for it would be wrong rather than discreet; and whether an id exists is no secret (a refused logon names it).

    pm-mm-bot asks for its own gateway's snapshot at start-up and seeds each symbol's tracked position from it, so `inventory_skew` does not restart flat while the gateway holds inventory.

**See also:** `system.position_request`, `trade.executed`

### `system.quote_bootstrap_request`

**Published by:** `admin`, `api_gateway`, `gateway`

**Transport:** `engine_push`

**Since:** 1.0

Market maker to engine, on reconnect: what quotes do I already have resting. Without it a bot cannot tell a fresh start from a reconnect and will quote into its own orders.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `symbol` | `string` | defaults to `''` | max_len 16 | Narrows the reply to one instrument. "" means all. |

**See also:** `system.quote_bootstrap.{GW_ID}`, `system.quote_legs_request`

### `system.quote_bootstrap.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to market maker: the active quotes it already holds.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 | Topic-only; dropped by the default projection. |
| `quotes` | list of [`ActiveQuote`](#activequote) | required | — |  |

**See also:** `system.quote_bootstrap_request`, `quote.status.{GW_ID}`

### `system.quote_legs_request`

**Published by:** `api_gateway`, `gateway`

**Transport:** `engine_push`

**Since:** 1.0

Operator or market maker to engine: the per-leg detail behind this gateway's quotes, live and recently removed. What `QLEGS` asks for.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |
| `symbol` | `string` | defaults to `''` | max_len 16 | Narrows the reply to one instrument. "" means all. |
| `show` | enum: `ACTIVE`, `RECENT`, `ALL` | defaults to `'ALL'` | — | Which half to return. `ACTIVE` is live legs, `RECENT` is the removal history, `ALL` is both. Enumerated rather than a free string because the handler branches on exactly these three and treats anything else as `ACTIVE` -- a typo currently answers, quietly, with the wrong half. |

**See also:** `system.quote_legs.{GW_ID}`, `system.quote_bootstrap_request`

### `system.quote_legs.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to caller: live quote legs, recently-removed quotes, or both.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 | Topic-only; dropped by the default projection. |
| `legs` | list of [`QuoteLeg`](#quoteleg) | required | — | Live legs. Empty unless `show` was `ACTIVE` or `ALL`. |
| `show_requested` | enum: `ACTIVE`, `RECENT`, `ALL` | required | — | Echo of the request's `show`, so replies can be told apart. |
| `complete` | `bool` | required | — | False when the reply could not fully answer what was asked. Always true today; kept because the recent-history buffer is bounded and a truncated answer needs a way to say so. |
| `recent` | list of [`RecentQuote`](#recentquote) | required | — | Removal history. Empty unless `show` was `RECENT` or `ALL`. |

!!! note

    `legs` and `recent` are both always present, empty when the requested half does not include them.

    Regime 4 would be the IDL's default instinct -- absent and `[]` are the same value to `alf_gwy`, the only structural reader -- but `GET /quotes/legs` returns this payload verbatim, and a REST client should not have to guess whether a key exists.

    `[]` is a true statement here rather than an invented one: both halves always mean something on this message.

    `show_requested` echoes what was asked, so a caller that pipelined two requests can tell the replies apart.

**See also:** `system.quote_legs_request`

### `system.risk_state_request`

**Published by:** `api_gateway`

**Transport:** `engine_push`

**Since:** 1.0

ADMIN to engine: the live collar and circuit-breaker state of every symbol that has either configured, halted or not.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |

**See also:** `system.risk_state.{GW_ID}`, `system.reference.{GW_ID}`

### `system.risk_state.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to ADMIN: live risk state per symbol. The counterpart to `reference.risk`, which is the static definitions, and to `halt_status`, which is only the symbols currently halted.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 | Topic-only; dropped by the default projection. |
| `symbols` | list of [`SymbolRiskState`](#symbolriskstate) | required | — | Sorted by symbol. Was a map keyed by it. |

!!! note

    The fourth `symbols` field in this family and the fourth different thing: a list of `SymbolInfo` on `system.symbols`, of `ReferenceSymbol` on `reference`, of `SymbolRiskState` here and of `SymbolVolume` on `volume`.

    Same name, four types, no relationship -- which is why a find-and-replace across them would be the worst available mistake.

**See also:** `system.risk_state_request`, `system.halt_status.{GW_ID}`

### `system.gateways_request`

**Published by:** `admin`, `api_gateway`

**Transport:** `engine_push`

**Since:** 1.0

Operator to engine: which participants exist, and who is on.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |

**See also:** `system.gateways.{GW_ID}`, `system.gateway_auth.{GW_ID}`

### `system.gateways.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to operator: every configured participant with its role and current connection status. The polled counterpart to the `gateway_auth` / `gateway_bye` broadcasts.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 | Topic-only; dropped by the default projection. |
| `gateways` | list of [`GatewayInfo`](#gatewayinfo) | required | — | Sorted by id. Empty when no config is loaded. |

**See also:** `system.gateways_request`, `system.gateway_bye.{GW_ID}`

### `system.volume_request`

**Published by:** `admin`

**Transport:** `engine_push`

**Since:** 1.0

Operator to engine: how much has traded today.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 |  |

**See also:** `system.volume.{GW_ID}`, `trade.executed`

### `system.volume.{gateway_id}`

**Published by:** `engine`

**Transport:** `engine_pub`

**Since:** 1.0

Engine to operator: traded quantity, notional and trade count, per instrument and exchange-wide.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `gateway_id` | `string` | required | max_len 32 | Topic-only; dropped by the default projection. |
| `symbols` | list of [`SymbolVolume`](#symbolvolume) | required | — | Sorted by symbol. Was a map keyed by it. |
| `total_qty` | `int` | required | ge 0, unit `shares` |  |
| `total_value` | `float` | required | ge 0, unit `money` |  |
| `total_trades` | `int` | required | ge 0, unit `dimensionless` |  |

!!! note

    The totals are carried rather than left to the caller to sum.

    That is redundant on the wire and load-bearing off it: they are the engine's own running counters, not a sum of the rows, so a caller adding up `symbols` would silently disagree with the engine about any instrument whose book was removed mid-session.

**See also:** `system.volume_request`

## Family `trade`

### `trade.executed`

**Published by:** `engine`

**Transport:** `engine_pub`, `calf`

**Since:** 1.0

Public print of a completed match. The authoritative record of what traded, consumed by statistics, clearing, index and market data.

| Field | Type | Presence | Rules | Description |
|---|---|---|---|---|
| `id` | `string` | required | max_len 64, pattern `^\d{6}-\d{9}$` | Durable, sortable trade id. The prefix is the persisted engine-run sequence and the suffix is the per-run trade counter. |
| `run_seq` | `int` | required | ge 0, unit `dimensionless` | Durable engine-run sequence used as the trade id prefix. A change in run_seq marks an engine restart explicitly for consumers. |
| `symbol` | `string` | required | max_len 16, pattern `^[A-Z0-9._]+$` | Instrument the match occurred in. |
| `buy_order_id` | `string` | required | max_len 64 | Resting or aggressing order id on the buy side. |
| `sell_order_id` | `string` | required | max_len 64 | Resting or aggressing order id on the sell side. |
| `buy_gateway_id` | `string` | required | max_len 32 | Gateway that submitted the buy order. |
| `sell_gateway_id` | `string` | required | max_len 32 | Gateway that submitted the sell order. |
| `price` | `float` | required | gt 0, unit `display_price` | Execution price in display money, already converted from ticks by the publisher. Contrast trade_log.price, which is ticks - the mismatch this `unit` declaration exists to make reviewable. |
| `quantity` | `int` | required | gt 0, unit `shares` | Matched quantity. |
| `aggressor_side` | enum: `BUY`, `SELL`, `AUCTION` | required | — | Side that removed liquidity. AUCTION when both sides rested, which happens on an uncross print where there is no true aggressor. |
| `ts_ns` | `int` | required | ge 0, unit `epoch_nanos` | Match time in Unix epoch nanoseconds, exactly as the engine's clock read it -- no scaling at publish time. The whole match batch shares one clock read, so trades printed in the same batch carry an identical value; `id` (run_seq + dense counter) is what orders them. Named `ts_ns` rather than `timestamp` so the unit travels with the field, as it does for `resume_at_ns` and `halt_duration_ns`: a bare float `timestamp` was indistinguishable by type from millis or nanos, which is what forced clearing's magnitude-guessing guard (finding CL-M6) and cost ~238ns of the engine's own precision. |
| `tick_decimals` | `int` | defaults to `2` | ge 0, le 8, unit `dimensionless` | Decimal scale for `price`; 1 tick = 10^-tick_decimals. |
| `price_ticks` | `ticks` | omitted when unset | unit `ticks` | `price` in engine ticks. Canonical; the float beside it is for display. Scale: the symbol's tick_decimals. |
| `match_type` | enum: `CONTINUOUS`, `OPENING_AUCTION`, `CLOSING_AUCTION`, `REOPEN_AUCTION`, `RECOVERY_AUCTION`, `BACKSTOP`, `FORCE_UNCROSS` | omitted when unset | — | How the trade came about; the engine sets it on every trade (absent only on prints from before it existed). CONTINUOUS for every match with an aggressor (a stop an uncross triggers included; the close's uncrosses trigger none); an uncross print (aggressor_side AUCTION) names its uncross: the scheduled opening or closing auction, a halted symbol's reopening, the restore of a crossed book on an engine without sessions, the closing backstop, or an operator's forced uncross. |
| `auction_id` | `string` | omitted when unset | max_len 32 | The uncross this print belongs to: `auction.result.auction_id`. |
| `trigger_order_id` | `string` | omitted when unset | max_len 64 | The aggressor's order id when the aggressor is a stop that has triggered; absent otherwise. |

!!! note

    aggressor_side is AUCTION for uncross prints, where both sides rested and there is no true aggressor.

**See also:** `book.{SYMBOL}`, `order.fill.{GW_ID}`
