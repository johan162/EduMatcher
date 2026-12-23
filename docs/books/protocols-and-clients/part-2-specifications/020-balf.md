# BALF Protocol Reference

> **Status: Normative.** This appendix is the single source of truth for the BALF
> `1.1.0` wire contract as implemented by `pm-balf-gwy` (`balf_gwy/`). For an
> operational, tutorial-style guide see [BALF TCP Gateway](../../operator-gateways-and-recovery/part-1-gateways/020-balf-gateway.md); for
> the gateway's configuration block see
> [Engine Config Specification §6.2](../../reference-manual/part-3-configuration/030-formal-specification.md#62-balf_gateway-pm-balf-gwy).
> The key words MUST, MUST NOT, SHOULD, and MAY are used per RFC 2119.



## What BALF is

**BALF** stands for **Binary ALF**.

It is EduMatcher's fixed-width binary protocol for programmatic order entry
through `pm-balf-gwy`. BALF carries the same trading intent as ALF, but it
replaces human-readable text parsing with deterministic byte offsets.

BALF is designed for low-latency clients that want:

- fixed frame sizes
- no delimiter scanning
- no decimal string parsing on the hot path
- explicit message sequencing
- simple exact-byte reads

BALF is intentionally smaller and more predictable than text protocols:

```text
NEW_ORDER is always 60 bytes on the wire
CANCEL_ORDER is always 24 bytes on the wire
EXECUTION_REPORT is always 64 bytes on the wire
```

This appendix is the **normative reference** for BALF `1.1.0`. If another tool,
bot, or GUI wants to speak BALF, this document is the correct source to follow.

BALF `1.1.0` adds one server-to-client message, `ORDER_STATUS` (0x22), with
which a freshly started gateway hands a client back the orders its ID left on
the book. Every rule this appendix states for `1.0.0` holds in `1.1.0`; the
header's `version` byte is still `1`. A client written for `1.0.0` that meets
an `ORDER_STATUS` frame MUST skip its 64 bytes; it is only sent to a client
whose gateway ID had orders resting when `pm-balf-gwy` started. See
[Frame structure](#frame-structure) for any other unknown `msg_type`.



## Scope & conformance

BALF is the **binary client protocol accepted by `pm-balf-gwy`**. The gateway
translates BALF frames into the engine's internal ZeroMQ + JSON messages.

That distinction matters:

- **BALF** is what a client writes on the wire
- **engine messages** are what the gateway publishes internally

This appendix describes the BALF side, not the internal message bus.

### What BALF does not change

- The matching engine itself.
- The set of supported instruments and single-leg order types.
- Gateway authentication rules. The same allowlist model is used.

### Non-goals for BALF `1.0.0`

- Encryption at the protocol layer. Use TLS or a tunnel if needed.
- RDMA or kernel-bypass transport. BALF is defined over standard TCP.
- Combo and OCO wire encodings. These are future work, not part of `1.0.0`.
- Sequence recovery / resend request design. Gap detection exists, but recovery
  negotiation is not defined in `1.0.0`.
- Multicast market data. A future BDMD protocol may cover that separately.

### Compatibility within BALF version 1

A client asks for BALF version 1 with `proto_version` `1` in its `LOGON`.
Within that version:

- later gateways may add `cancel_reason` codes and reject codes. A client
  reads an unknown `cancel_reason` as "the exchange cancelled it" and an
  unknown reject code as "refused";
- the gateway sends a client only the message types of the version it
  logged on with. A frame has no length prefix (see
  [Frame structure](#frame-structure)), so a type the client does not know
  could not be skipped. A new server message type therefore comes only with
  a new BALF version, which a client asks for in `LOGON`'s `proto_version`.
  A gateway answers a version it does not support with a `LOGON_ACK`
  rejected with `0x03` (protocol version mismatch).



## Wire format

### Connection model

BALF uses one TCP connection per gateway session.

A session starts with `LOGON` and ends with `LOGOUT` or a disconnect. Each TCP
connection is logically bound to one gateway ID.

### Byte order

All multi-byte numeric fields are **little-endian**.

This is an explicit BALF `1.0.0` convention and intentionally differs from
big-endian exchange protocols such as ITCH / OUCH.

### Frame structure

Every BALF frame has:

- an 8-byte header
- a fixed-size body determined only by `msg_type`

There is no length prefix. The receiver reads the header first, looks up the
expected frame size from the message type, then reads exactly the remaining
bytes.

Because there is no length prefix, a frame whose `msg_type` is not in the
[summary table](#summary-table) cannot be skipped: the receiver treats it as a
protocol error and closes the connection. The gateway does exactly that when
a client sends an unknown `msg_type`.

### Flag semantics

In BALF `1.0.0`, all header flag bits must be zero.

The `RETRANSMIT` bit is reserved for a future recovery extension and is not
active in `1.0.0`.

Reserved fields in all message bodies must also be zero when sent. The
gateway tolerates a non-zero `flags` byte or reserved byte on receipt (it
logs a non-zero `flags` at debug level and ignores it), so a later protocol
version can use them without breaking a `1.0.0` gateway.

### Identifier rules

- `gateway_id` is a 16-byte ASCII field, zero-padded on the right. The
  gateway uppercases both `gateway_id` (at `LOGON`) and `symbol` (at
  `NEW_ORDER`) after decoding, so a lowercase value is silently normalized
  rather than rejected or matched case-sensitively.
- `client_order_id` is a client-assigned `u64`.
- `order_id` is a gateway-assigned `u64`, unique per gateway ID for the life
  of the `pm-balf-gwy` process (see [Order ID encoding](#order-id-encoding)).
- `0` is reserved and must not be used as a valid accepted `order_id`.



## Frame format

### Header layout

Every BALF message begins with the same 8-byte header:

```text
 0               1               2               3
 0 1 2 3 4 5 6 7 0 1 2 3 4 5 6 7 0 1 2 3 4 5 6 7 0 1 2 3 4 5 6 7
┌───────────────┬───────────────┬───────────────┬───────────────┐
│     magic     │    version    │   msg_type    │     flags     │
│    (0xBA)     │     (0x01)    │               │               │
├───────────────┴───────────────┴───────────────┴───────────────┤
│                           seq_no                              │
│                         (u32 LE)                              │
└───────────────────────────────────────────────────────────────┘
```

### Header fields

| Offset | Field | Type | Description |
|--------|-------|------|-------------|
| 0 | `magic` | `u8` | Always `0xBA`. Reject frames where this byte is wrong. |
| 1 | `version` | `u8` | Protocol version. BALF `1.0.0` uses `1`. |
| 2 | `msg_type` | `u8` | Message type code, see the tables below. |
| 3 | `flags` | `u8` | Must be `0` in BALF `1.0.0`. Reserved for future use. |
| 4-7 | `seq_no` | `u32 LE` | Monotonically increasing sequence number. |

### Sequence numbering rules

- Sequence numbers are tracked separately in each direction.
- `LOGON` and `LOGON_ACK` carry `seq_no = 0`.
- The first non-LOGON message in each direction starts at `1`.
- Sequence numbers increment by `1` per message.
- Sequence numbers wrap to `1` at `UINT32_MAX`.
- A gap in the inbound sequence number is a protocol error.
- BALF `1.0.0` does not define a resend request or replay recovery protocol.



## Scalar encodings

### Price encoding

All prices and price-like offsets are encoded as signed 64-bit integers scaled
by `10^8`.

```text
wire_value = round(display_price * 100_000_000)
```

Examples:

| Display value | Wire value |
|---------------|------------|
| `150.25` | `15_025_000_000` |
| `0.0001` | `10_000` |
| `-2.00` | `-200_000_000` |

A value of `0` means the field is not used for that order type.

### Symbol encoding

Symbols are stored as 8 bytes, zero-padded ASCII, left-aligned.

Example:

```text
"AAPL" -> 41 50 50 4C 00 00 00 00
```

Symbols longer than 8 ASCII characters are not supported in BALF `1.0.0`.

### Gateway ID encoding

Gateway IDs are stored as 16 bytes, zero-padded ASCII, left-aligned.

Example:

```text
"TRADER01" -> 54 52 41 44 45 52 30 31 00 00 00 00 00 00 00 00
```

### Order ID encoding

BALF uses a compact `u64` order ID on the wire.

- the gateway allocates the ID when the order is accepted
- the gateway maps that ID to the engine's internal UUID or matching-engine key
- the `order_id` is echoed in cancel, amend, and execution messages
- `0` is reserved and invalid

The map belongs to the gateway ID, not to the TCP connection. Whether an
order outlives a disconnect is the participant's `disconnect_behaviour`
(the default, `CANCEL_QUOTES_ONLY`, leaves ordinary orders on the book).
When the same gateway ID logs on again to the same `pm-balf-gwy` process,
the new session receives those orders' `EXECUTION_REPORT`, `STOP_TRIGGERED`
and `CANCEL_ACK` frames under their original `order_id`s and can cancel or
amend them; IDs keep counting up, so an old ID never names a new order.
A **restart of `pm-balf-gwy`** starts with no map. At the first logon of each
gateway ID it asks the engine for the ID's resting orders, gives each a new
`order_id`, and sends one `ORDER_STATUS` per order right after `LOGON_ACK`;
from then on their fills, cancels and amends work under the new ids. The
`client_order_id` comes back too: `pm-balf-gwy` sends it to the engine with
every `NEW_ORDER` (as the order's `client_tag`). An order the ID entered
another way (REST, ALF) is reported with `client_order_id` `0`. Events that
reach the gateway between `LOGON_ACK` and the engine's answer, for an order
not yet adopted, are not delivered.



## Message definitions

### Summary table

| Code | Name | Direction | Body bytes | Total frame bytes |
|------|------|-----------|------------|-------------------|
| `0x01` | `LOGON` | Client -> Server | 24 | 32 |
| `0x02` | `LOGON_ACK` | Server -> Client | 84 | 92 |
| `0x10` | `NEW_ORDER` | Client -> Server | 52 | 60 |
| `0x11` | `ORDER_ACK` | Server -> Client | 52 | 60 |
| `0x12` | `CANCEL_ORDER` | Client -> Server | 16 | 24 |
| `0x13` | `CANCEL_ACK` | Server -> Client | 24 | 32 |
| `0x14` | `AMEND_ORDER` | Client -> Server | 36 | 44 |
| `0x15` | `AMEND_ACK` | Server -> Client | 40 | 48 |
| `0x20` | `EXECUTION_REPORT` | Server -> Client | 56 | 64 |
| `0x21` | `STOP_TRIGGERED` | Server -> Client | 48 | 56 |
| `0x22` | `ORDER_STATUS` | Server -> Client | 56 | 64 |
| `0x30` | `HEARTBEAT` | Bidirectional | 8 | 16 |
| `0x31` | `HEARTBEAT_ACK` | Bidirectional | 8 | 16 |
| `0x40` | `LOGOUT` | Bidirectional | 0 | 8 |

All sizes include the 8-byte header.

### `LOGON` (0x01) - Client -> Server

Sent immediately after the TCP connection is established, before any orders.
`seq_no` is `0`.

**Body (24 bytes):**

```text
Offset  0  |  gateway_id     |  u8[16]  |  Zero-padded ASCII gateway ID
Offset 16  |  proto_version   |  u8      |  Must be 1
Offset 17  |  _reserved       |  u8[7]   |  Must be zero
```

### `LOGON_ACK` (0x02) - Server -> Client

Sent in response to `LOGON`. `seq_no` is `0` on this message; normal sequencing
begins from `1` on subsequent messages.

**Body (84 bytes):**

```text
Offset  0  |  gateway_id     |  u8[16]  |  Echoed gateway ID
Offset 16  |  accepted       |  u8      |  1 = accepted, 0 = rejected
Offset 17  |  reject_code    |  u8      |  See reject codes below; 0 if accepted
Offset 18  |  msg_len        |  u8      |  Byte length of the meaningful part of msg[]
Offset 19  |  _pad           |  u8      |  Reserved, zero
Offset 20  |  msg            |  u8[64]  |  Human-readable description or rejection reason
```

**Reject codes:**

| Code | Meaning |
|------|---------|
| `0x00` | Accepted |
| `0x01` | Gateway ID not configured in engine |
| `0x02` | Gateway ID already connected |
| `0x03` | Protocol version mismatch |
| `0xFF` | Other (see `msg` field) |

### `NEW_ORDER` (0x10) - Client -> Server

**Body (52 bytes):**

```text
Offset  0  |  client_order_id  |  u64 LE  |  Client-assigned reference, echoed in all responses
Offset  8  |  symbol           |  u8[8]   |  Zero-padded ASCII symbol
Offset 16  |  price            |  i64 LE  |  Limit price x 10^8; 0 for MARKET/STOP orders
Offset 24  |  stop_price       |  i64 LE  |  Stop trigger x 10^8; 0 if unused
Offset 32  |  trail_offset     |  i64 LE  |  Trailing offset x 10^8; 0 if unused
Offset 40  |  quantity         |  u32 LE  |  Order quantity
Offset 44  |  visible_qty      |  u32 LE  |  ICEBERG peak size; 0 for all other types
Offset 48  |  side             |  u8      |  1 = BUY, 2 = SELL
Offset 49  |  order_type       |  u8      |  See order type codes below
Offset 50  |  tif              |  u8      |  See TIF codes below
Offset 51  |  smp              |  u8      |  See SMP codes below
```

**Order type codes:**

| Code | ALF equivalent | Required price fields |
|------|---------------|----------------------|
| `0x01` | `MARKET` | none (price = 0) |
| `0x02` | `LIMIT` | `price` |
| `0x03` | `IOC` | `price` |
| `0x04` | `FOK` | `price` |
| `0x05` | `STOP` | `stop_price` |
| `0x06` | `STOP_LIMIT` | `stop_price` and `price` |
| `0x07` | `ICEBERG` | `price` and `visible_qty` |
| `0x08` | `TRAILING_STOP` | `trail_offset`; optionally `stop_price` |

A price field is "absent" when it is zero. Every other price field must be
zero: a non-zero field the type does not use (a `trail_offset` on a `LIMIT`,
say) is refused with `RC_INVALID_FIELD` rather than ignored. This is the same
per-type rule REST, ALF and the engine apply.

**TIF codes:**

| Code | ALF equivalent |
|------|---------------|
| `0x01` | `DAY` |
| `0x02` | `GTC` |
| `0x03` | `ATO` |
| `0x04` | `ATC` |

**SMP codes:**

| Code | ALF equivalent |
|------|---------------|
| `0x00` | `NONE` |
| `0x01` | `CANCEL_AGGRESSOR` |
| `0x02` | `CANCEL_RESTING` |
| `0x03` | `CANCEL_BOTH` |

### `ORDER_ACK` (0x11) - Server -> Client

Sent for every `NEW_ORDER`. Arrives before any `EXECUTION_REPORT` for the same
order.

**Body (52 bytes):**

```text
Offset  0  |  client_order_id  |  u64 LE  |  Echoed from NEW_ORDER
Offset  8  |  order_id         |  u64 LE  |  BALF order ID; 0 if rejected
Offset 16  |  timestamp_ns     |  u64 LE  |  The order's entry time (stamped by the gateway, carried back on the engine's ack), ns since Unix epoch
Offset 24  |  accepted         |  u8      |  1 = accepted, 0 = rejected
Offset 25  |  reject_code      |  u8      |  See reject codes below; 0 if accepted
Offset 26  |  reason_len       |  u8      |  Length of meaningful bytes in reason[]
Offset 27  |  reason           |  u8[25]  |  Rejection reason string (ASCII); zeros if accepted
```

**Reject codes:**

| Code | Constant | Meaning |
|------|----------|---------|
| `0x00` | `RC_ACCEPTED` | Accepted |
| `0x01` | `RC_GW_NOT_CONFIGURED` | Gateway ID not configured in the engine |
| `0x02` | `RC_GW_NOT_CONNECTED` | Gateway not connected |
| `0x03` | `RC_SYMBOL_NOT_CONFIGURED` | Symbol not configured |
| `0x04` | `RC_MARKET_CLOSED` | Market closed |
| `0x05` | `RC_ATO_OUTSIDE_OPENING` | ATO order outside the opening auction |
| `0x06` | `RC_ATC_OUTSIDE_CLOSING` | ATC order outside the closing auction |
| `0x07` | `RC_HALT_REJECTION` | Symbol halted, by a circuit breaker or by an administrator — BALF has one code for both |
| `0x08` | `RC_PHASE_REJECTION` | Rejected by the current session phase |
| `0x09` | `RC_TRAILING_STOP_NO_PRICE` | TRAILING_STOP with no prior trade price |
| `0x0A` | `RC_INSUFFICIENT_LIQUIDITY` | A `FOK` could not be filled in full at its price or better; nothing traded. A `MARKET` or `IOC` order that runs out of book is *accepted*, and its remainder arrives as a `CANCEL_ACK` with `cancel_reason` `2` instead |
| `0x0B` | `RC_PRICE_COLLAR` | Rejected by a price collar |
| `0x0C` | `RC_INVALID_FIELD` | Invalid field — bad quantity, a price field the order type needs and lacks (`"LIMIT requires price"`) or does not use (`"LIMIT forbids trail_offset"`), or a price that is not on the instrument's tick grid (`reason` = `"price off tick grid"`) |
| `0x0D` | `RC_RATE_LIMITED` | The session sent more than `max_messages_per_second`; `reason` = `"RATE_LIMITED"`. A rate-limited `CANCEL_ORDER` or `AMEND_ORDER` is answered with its own ack, `accepted = 0`; a rate-limited heartbeat gets no answer. `LOGOUT` is never rate-limited. |
| `0x0E` | `RC_RISK_LIMIT` | A risk control refused the order: maximum order quantity or value, position limit, or an active kill switch |
| `0xFF` | `RC_OTHER` | Other; inspect the `reason` string |

!!! warning "Prices must land on the tick grid"
    BALF carries prices as `i64` fixed point at scale 1e8, so a client can
    express values far finer than any instrument's tick size. A price that is
    not an exact multiple of the symbol's tick is rejected with
    `RC_INVALID_FIELD` rather than rounded — rounding would fill you at a price
    you never sent. `tick_decimals` per symbol comes from the reference data.

### `CANCEL_ORDER` (0x12) - Client -> Server

**Body (16 bytes):**

```text
Offset  0  |  client_order_id  |  u64 LE  |  New client ref for this cancel request
Offset  8  |  order_id         |  u64 LE  |  BALF order ID to cancel
```

### `CANCEL_ACK` (0x13) - Server -> Client

**Body (24 bytes):**

```text
Offset  0  |  client_order_id  |  u64 LE  |  Echoed from CANCEL_ORDER
Offset  8  |  order_id         |  u64 LE  |  Order being cancelled
Offset 16  |  accepted         |  u8      |  1 = cancelled, 0 = rejected
Offset 17  |  cancel_reason    |  u8      |  Why the order was cancelled; see below
Offset 18  |  _reserved        |  u8[6]   |  Must be zero
```

**`cancel_reason` codes** (`0` is the client's own request; every other code
is the exchange's decision, sent with the original order's `client_order_id`):

| Code | Meaning |
|------|---------|
| `0` | The client's `CANCEL_ORDER` was carried out |
| `1` | Self-match prevention |
| `2` | Insufficient liquidity (an IOC / MARKET remainder) |
| `3` | Kill switch |
| `4` | Circuit-breaker halt |
| `5` | Gateway disconnect (the participant's `disconnect_behaviour`) |
| `6` | An operator cancelled the symbol's orders |
| `7` | Quote replaced |
| `8` | Quote leg filled |
| `9` | Combo failed: another leg of its combo ended without filling |
| `254` | Expired: DAY at the end of the day, ATO / ATC at the end of their auction |
| `255` | The exchange cancelled it and gave no reason |

A client must treat an unknown code as "the exchange cancelled it".

### `AMEND_ORDER` (0x14) - Client -> Server

Amends price and/or quantity of a resting LIMIT or ICEBERG order. At least one
of the `amend_flags` bits must be set.

**Body (36 bytes):**

```text
Offset  0  |  client_order_id  |  u64 LE  |  New client ref for this amend request
Offset  8  |  order_id         |  u64 LE  |  BALF order ID to amend
Offset 16  |  new_price        |  i64 LE  |  New limit price x 10^8; ignored if bit 0 of amend_flags is clear
Offset 24  |  new_quantity     |  u32 LE  |  New total quantity; ignored if bit 1 of amend_flags is clear
Offset 28  |  amend_flags      |  u8      |  Bit 0 = price changed, bit 1 = quantity changed
Offset 29  |  _reserved        |  u8[7]   |  Must be zero
```

### `AMEND_ACK` (0x15) - Server -> Client

**Body (40 bytes):**

```text
Offset  0  |  client_order_id  |  u64 LE  |  Echoed from AMEND_ORDER
Offset  8  |  order_id         |  u64 LE  |  Amended order
Offset 16  |  new_price        |  i64 LE  |  Price after amendment x 10^8
Offset 24  |  new_quantity     |  u32 LE  |  Total quantity after amendment
Offset 28  |  remaining_qty    |  u32 LE  |  Unfilled quantity after amendment
Offset 32  |  accepted         |  u8      |  1 = accepted, 0 = rejected
Offset 33  |  priority_reset   |  u8      |  1 = order lost time priority; 0 = priority preserved
Offset 34  |  _reserved        |  u8[6]   |  Must be zero
```

### `EXECUTION_REPORT` (0x20) - Server -> Client

Sent for every partial or full fill. Both sides of a match (aggressor and
resting order) receive their own `EXECUTION_REPORT`.

**Body (56 bytes):**

```text
Offset  0  |  client_order_id  |  u64 LE  |  Echoed from the original NEW_ORDER
Offset  8  |  order_id         |  u64 LE  |  Filled order ID
Offset 16  |  fill_price       |  i64 LE  |  Execution price x 10^8
Offset 24  |  fill_qty         |  u32 LE  |  Quantity matched in this event
Offset 28  |  remaining_qty    |  u32 LE  |  Unfilled quantity after this fill
Offset 32  |  timestamp_ns     |  u64 LE  |  Trade timestamp - nanoseconds since Unix epoch
Offset 40  |  symbol           |  u8[8]   |  Symbol (for convenience; matches original order)
Offset 48  |  side             |  u8      |  1 = BUY, 2 = SELL
Offset 49  |  status           |  u8      |  1 = PARTIAL, 2 = FILLED
Offset 50  |  _reserved        |  u8[6]   |  Must be zero
```

### `STOP_TRIGGERED` (0x21) - Server -> Client

A stop, stop-limit or trailing stop of this session has fired. Sent before
the order's own `EXECUTION_REPORT`s.

**Body (48 bytes):**

```text
Offset  0  |  client_order_id  |  u64 LE  |  Echoed from the original NEW_ORDER
Offset  8  |  order_id         |  u64 LE  |  The stop's order ID
Offset 16  |  stop_price       |  i64 LE  |  Trigger price it fired at x 10^8 (a trailing stop's ratcheted one)
Offset 24  |  trigger_price    |  i64 LE  |  Price of the trade that reached it x 10^8; 0 after an engine restart
Offset 32  |  symbol           |  u8[8]   |  Symbol
Offset 40  |  order_type       |  u8      |  5 = STOP, 6 = STOP_LIMIT, 8 = TRAILING_STOP (NEW_ORDER's codes)
Offset 41  |  becomes          |  u8      |  1 = MARKET, 2 = LIMIT
Offset 42  |  _reserved        |  u8[6]   |  Must be zero
```

### `ORDER_STATUS` (0x22) - Server -> Client

BALF `1.1.0`. One resting order of this gateway ID that a freshly started
`pm-balf-gwy` adopted (see [Order ID encoding](#order-id-encoding)); sent after
`LOGON_ACK`, once per order. Codes are `NEW_ORDER`'s.

**Body (56 bytes):**

```text
Offset  0  |  client_order_id  |  u64 LE  |  The order's NEW_ORDER client_order_id; 0 if it was not entered over BALF
Offset  8  |  order_id         |  u64 LE  |  The order's new BALF order ID
Offset 16  |  price            |  i64 LE  |  Limit price x 10^8; 0 if none
Offset 24  |  stop_price       |  i64 LE  |  Stop trigger x 10^8; 0 if none
Offset 32  |  quantity         |  u32 LE  |  Original quantity
Offset 36  |  remaining_qty    |  u32 LE  |  Unfilled quantity
Offset 40  |  symbol           |  u8[8]   |  Symbol
Offset 48  |  side             |  u8      |  1 = BUY, 2 = SELL
Offset 49  |  order_type       |  u8      |  NEW_ORDER's order type code
Offset 50  |  tif              |  u8      |  NEW_ORDER's TIF code
Offset 51  |  _reserved        |  u8[5]   |  Must be zero
```

### `HEARTBEAT` (0x30) - Bidirectional

Either side may send a heartbeat at any time. The gateway answers a client
`HEARTBEAT` with `HEARTBEAT_ACK`, and sends its own `HEARTBEAT` when it has
sent nothing for `heartbeat_interval_sec` (default 1 second); a client
should answer it with `HEARTBEAT_ACK`. For liveness the gateway counts any
inbound frame, not only heartbeats: a session from which nothing arrives
within `heartbeat_timeout_sec` (default 5 seconds) is closed.

If the timeout is exceeded, the connection is considered stale and should be
closed.

**Body (8 bytes):**

```text
Offset  0  |  send_time_ns  |  u64 LE  |  Sender's wall-clock time in nanoseconds since Unix epoch
```

### `HEARTBEAT_ACK` (0x31) - Bidirectional

**Body (8 bytes):**

```text
Offset  0  |  orig_send_time_ns  |  u64 LE  |  Echo of the send_time_ns from the HEARTBEAT
```

### `LOGOUT` (0x40) - Bidirectional

Graceful disconnect. No body. After sending `LOGOUT`, the client must not send
any further messages and should close the TCP connection. `LOGOUT` is never
rate-limited. The gateway tells the engine at once, so the gateway ID is free
for a new `LOGON` straight away, then sends any pending outbound frames and
closes the connection; a client that does not read them within 5 seconds is
disconnected anyway.

The gateway also sends `LOGOUT`, then closes, when the engine restarts, when
engine events for the session were lost (the session is out of sync), and
when `pm-balf-gwy` is stopped.

**Body: none (total frame = 8 bytes, header only).**



## Session lifecycle


```mermaid
sequenceDiagram
    participant Client
    participant Gateway as pm-balf-gwy

    Client->>Gateway: TCP SYN
    Gateway-->>Client: TCP SYN-ACK

    Client->>Gateway: LOGON (seq=0)
    Gateway-->>Client: LOGON_ACK (seq=0)
    Note over Client: If accepted=0, client should close TCP

    Client->>Gateway: NEW_ORDER (seq=1)
    Gateway-->>Client: ORDER_ACK (seq=1)
    Gateway-->>Client: EXECUTION_REPORT (seq=2)
    Note over Gateway: if immediate fill

    Client->>Gateway: CANCEL_ORDER (seq=2)
    Gateway-->>Client: CANCEL_ACK (seq=3)

    Gateway-->>Client: HEARTBEAT (seq=N)
    Note over Gateway: server-initiated liveness check
    Client->>Gateway: HEARTBEAT_ACK (seq=M)

    Client->>Gateway: LOGOUT (seq=K)
    Note over Gateway: server closes TCP after flushing
```

### Sequence number rules

- Separate, independent sequence counters for each direction.
- Both counters start at `1` on the first non-LOGON message.
- `LOGON` and `LOGON_ACK` carry seq_no `0` by convention and are not part of
  the numbered sequence.
- Sequence numbers increment by `1` per message. They wrap to `1` (not `0`) at
  `UINT32_MAX`.
- A gap or a repeat in the inbound sequence number is a protocol error. The
  gateway logs it (`expected N, got M`) and closes the connection at once;
  after a new `LOGON` the client starts again at `1`.
- BALF `1.0.0` does not define a resend/recovery request. On detected gaps,
  receivers should treat the session as out-of-sync and reconnect.
- The `RETRANSMIT` flag is reserved for a future recovery extension and must be
  `0` in BALF `1.0.0`.



## Configuration reference

BALF settings are part of the main engine configuration file
(`engine_config.yaml`). BALF has no config block of its own for gateway
identity — it reuses `participants` (the same allowlist ALF uses, see
[ALF TCP Gateway](../../operator-gateways-and-recovery/part-1-gateways/010-alf-gateway.md#configuration-reference)) for identity,
role, and `disconnect_behaviour`, and adds only its own TCP listener/runtime
parameters under `balf_gateway`.

Path locations:

- `engine_config.yaml` -> `participants` (shared with ALF)
- `engine_config.yaml` -> `balf_gateway`

### `balf_gateway` fields

| Field | Type / allowed range | Default | Description |
|---|---|---|---|
| `balf_gateway.enabled` | Boolean | `true` | `false` makes `pm-balf-gwy` exit at start-up |
| `balf_gateway.name` | String | `balf-gwy01` | Gateway instance name, used in logs |
| `balf_gateway.bind_address` | IP/host bind string | `0.0.0.0` | Local interface address for BALF TCP listening; `EDUMATCHER_GATEWAY_BIND_HOST` overrides it |
| `balf_gateway.port` | Integer, `1..65535` | `5560` | BALF listen port |
| `balf_gateway.heartbeat_interval_sec` | Number, `> 0` | `1` | The gateway sends `HEARTBEAT` after this long without sending anything |
| `balf_gateway.heartbeat_timeout_sec` | Number, `> 0` | `5` | A session from which nothing arrives for this long is closed |
| `balf_gateway.idle_timeout_sec` | Number, `> 0` | `30` | Accepted but not used; `heartbeat_timeout_sec` closes idle sessions |
| `balf_gateway.auth_timeout_sec` | Number, `> 0` | `10` | A connection without a completed `LOGON` after this long is closed |
| `balf_gateway.max_connections` | Integer, `> 0` | `64` | Concurrent client connections |
| `balf_gateway.max_client_queue` | Integer, `> 0` | `10000` | Outbound frames queued for a slow client before it is disconnected |
| `balf_gateway.max_messages_per_second` | Integer, `> 0` | `100` | Per-session rate limit; excess orders get `RC_RATE_LIMITED` |
| `balf_gateway.max_errors_before_disconnect` | Integer, `> 0` | `10` | Protocol errors within `error_window_sec` before the session is closed |
| `balf_gateway.error_window_sec` | Number, `> 0` | `60` | Window for `max_errors_before_disconnect` |
| `balf_gateway.duplicate_session_policy` | `REJECT_NEW` or `EVICT_OLD` | `REJECT_NEW` | What a second `LOGON` for a connected gateway ID does: refused (`LOGON_ACK` code `0x02`), or it replaces the old session |

**Example:**

```yaml
balf_gateway:
  bind_address: "0.0.0.0"
  port: 5560
  heartbeat_interval_sec: 1
  heartbeat_timeout_sec: 5
```

The gateway ID allowlist is still enforced by the engine. BALF IDs do not need
to match ALF IDs, but both use the same allowlist policy.



## What to watch out for during implementation

- Read exactly 8 bytes for the header first, then read the exact remaining
  bytes for that `msg_type`; partial reads are normal on TCP.
- Reject unknown `msg_type`, bad `magic` and wrong `version` deterministically.
  Send `flags` and reserved fields as zero; do not rely on the gateway refusing
  them, since it ignores them on receipt.
- Keep separate inbound and outbound sequence counters; never mix directions.
- Treat `LOGON` and `LOGON_ACK` as `seq_no = 0` special cases and start normal
  sequencing at `1` afterward.
- Enforce little-endian decoding/encoding for all multi-byte numeric fields;
  endianness mistakes are the most common BALF parser defect.
- Respect fixed-width ASCII rules for `symbol` and `gateway_id` with zero
  padding; trim only trailing zero bytes on decode.
- Treat `order_id = 0` as invalid/reserved and do not allow it as an accepted
  live order identifier.
- On detected sequence gaps, treat the session as out-of-sync and reconnect;
  BALF `1.0.0` does not define resend negotiation.



## Practical parsing notes

If you are writing another BALF client, the most important exact behaviors are:

1. BALF is **not** ALF. It is a binary wire protocol with fixed-width frames.
2. The header is always 8 bytes.
3. All multi-byte numeric values are little-endian.
4. `flags` must be zero in BALF `1.0.0`.
5. `order_id` is a compact `u64`, kept for the gateway ID across its sessions.
6. `LOGON` and `LOGON_ACK` use `seq_no = 0`.
7. Sequence gaps are protocol errors.
8. Combo, OCO, and recovery wire features are not part of `1.0.0`.
9. Heartbeats are bidirectional and use their own fixed 8-byte body.
10. The gateway generates the final engine mapping; clients do not send UUIDs.
11. The protocol uses little-endian byte order for all multi-byte numeric fields.



## See also

**In this book:**

- [External Protocols Overview](../part-1-choosing-and-connecting/010-protocols-overview.md) — protocol comparison and selection guide

**Operator's Guide:**

- [BALF Gateway — Binary Order Entry](../../operator-gateways-and-recovery/part-1-gateways/020-balf-gateway.md) — setup, configuration, session lifecycle, Python client example, and troubleshooting
- [ALF Gateway — Order Entry](../../operator-gateways-and-recovery/part-1-gateways/010-alf-gateway.md) — text-protocol alternative when binary parsing is not required

**Reference Manual:**

- [Configuring `pm-balf-gwy`](../../reference-manual/part-3-configuration/010-schema-and-process-blocks.md#configuring-pm-balf-gwy) — `balf_gateway:` section reference
