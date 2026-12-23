# Drop Copy

!!! note "Learning objectives"
    After reading this page you will understand:

    - What drop copy is and why it exists in real exchange ecosystems
    - How EduMatcher's drop copy publisher works
    - The message format published on the drop copy channel
    - What replay support exists today and what its limits are
    - How to configure and monitor the drop copy stream
    - Three ways to consume it: connecting directly to port 5557, relaying
      it through your own ALF session with `DC|STATE=ON`, or via the
      standalone `pm-dc-gwy` TCP gateway for non-ZeroMQ clients
    - How this compares to how real exchanges deliver drop copy

    **Prerequisite**: [Processes, Environment and Ports](../../reference-manual/part-1-command-line/010-processes-environment-and-ports.md) gives an overview of the
    ZeroMQ topology that drop copy sits within.



## What is drop copy?

**Drop copy** is the name for a secondary stream of trade and fill event
notifications sent to risk management systems, compliance monitors, and
back-office infrastructure in parallel with the primary trade confirmation
path.

In real exchange connectivity the "drop" in drop copy refers to the idea that
a copy of every execution report is *dropped* to a side channel as it is
processed, without the recipient needing to be part of the order flow itself.
This separation is important:

- A risk system must receive fills even when the originating gateway has
  disconnected or failed.
- A compliance monitor should see every fill across all gateways in a single
  stream, not one per gateway connection.
- Back-office systems need guaranteed delivery with sequence numbers so they
  can detect gaps and request replays.



## Architecture

EduMatcher's drop copy publisher runs inside the matching engine in
`src/edumatcher/engine/drop_copy.py`. It binds a
dedicated ZeroMQ PUB socket on port **5557** and publishes events as the
engine processes fills.

```mermaid
flowchart LR
    GW["Gateways\n(PUSH :5555)"]
    ENG["Engine\n(PULL :5555 / PUB :5556)"]
    DC["drop_copy.publish()\n(PUB :5557)"]
    SUB56["Subscribers\nbook, trade, session\n:5556"]
    SUB57["Drop-copy subscribers\nrisk systems, compliance\nback-office\n:5557"]

    GW -- "orders" --> ENG
    ENG -- "fill detected" --> DC
    ENG -- "book / trade / session events" --> SUB56
    DC -- "per-fill drop-copy messages" --> SUB57
```

The drop copy socket is **lazily initialised** in `Engine.run()`.  It is not
created during `__init__`, which means tests that instantiate `Engine` without
calling `run()` do not bind a ZMQ socket.

### Socket addresses

| Socket        | Address                | Purpose                                        |
|---------------|------------------------|------------------------------------------------|
| Engine PULL   | `tcp://127.0.0.1:5555` | Engine receives orders from gateways           |
| Engine PUB    | `tcp://127.0.0.1:5556` | Engine broadcasts book snapshots, trades, etc. |
| Drop copy PUB | `tcp://127.0.0.1:5557` | Engine broadcasts fill events to risk systems  |

The engine actually **binds** this socket to `DROP_COPY_PUB_BIND_ADDR` in
`src/edumatcher/config.py` (driven by `EDUMATCHER_ENGINE_BIND_HOST`).
`DROP_COPY_PUB_ADDR` is a separate, connect-side constant (driven by
`EDUMATCHER_ENGINE_HOST`) that consumers such as `pm-dc-gwy` and `pm-dc-spy`
use to *reach* the engine — editing it does not change where the engine
listens.

!!! warning "No authentication or entitlement checks"
    The drop copy PUB socket performs no authentication, and there is no
    per-gateway entitlement check on who may subscribe. Any process that can
    reach `tcp://127.0.0.1:5557` can subscribe to fills for **every**
    gateway, regardless of the topic prefix it filters on. This differs from
    the RALF gateway's `DROP_COPY` channel (see
    [RALF DROP_COPY channel vs. this feed](#ralf-drop_copy-channel-vs-this-feed)
    below), which does enforce per-connection role entitlement.

## Message format

Every drop copy message is a two-frame ZeroMQ multipart message:

```
Frame 0 (topic):    b"drop_copy.event.<gateway_id>"
Frame 1 (payload):  orjson-encoded JSON object
```

Payloads are serialized with `orjson` when it is installed (the normal case);
`edumatcher.models.message` falls back to the stdlib `json` module if
`orjson` is unavailable, so the wire format is identical either way.

### Payload fields

| Field                | Type   | Description                                                          |
|----------------------|--------|----------------------------------------------------------------------|
| `seq`                | int    | Monotonically increasing per-gateway sequence (starts at 1; resets when the engine restarts) |
| `timestamp`          | int    | Nanosecond timestamp from `now_ns()`                                 |
| `gateway_id`         | str    | ID of the gateway that submitted the order                           |
| `event_type`         | str    | Type of event (currently `"order.fill"`)                             |
| `order_id`           | str    | The order this execution belongs to                                  |
| `trade_ids`          | list[str] | Public `trade.executed` ID(s) for this execution — one today, kept as a list for parity with coalesced `order.fill` messages |
| `symbol`             | str    | Instrument ticker                                                    |
| `fill_qty`           | int    | Executed quantity                                                    |
| `fill_price`         | float  | Display money, not ticks                                             |
| `liquidity_flag`     | str    | `"TAKER"` for the aggressor, `"MAKER"` for the resting side, `"AUCTION"` for both sides of an auction uncross |

Every field above is declared in the message spec. Within 1.x the spec may
add event types and fields; it never removes or renames one, and never
changes what one means. A subscriber MUST ignore an `event_type` and a field
it does not recognise, and MUST still count the `seq` of such an event: `seq`
is one counter per gateway across every event type, so skipping an unknown
event's `seq` would look like a gap. From EduMatcher 1.1.0 a position can
also change without a fill (a corporate action); take the clearing records,
not the sum of the fills, as the position when the two differ.

### `order.fill` event

Published whenever a trade occurs. This is the only live drop-copy event
type currently emitted by the engine. Every trade produces **two** drop-copy
events — one per counterparty — so the example below represents one side of
a matched MAKER/TAKER pair, not the whole trade.

```json
{
  "seq": 42,
  "timestamp": 1700000000000000000,
  "gateway_id": "TRADER01",
  "event_type": "order.fill",
  "order_id": "ord-001",
  "trade_ids": ["000042-000000123"],
  "symbol": "MSFT",
  "fill_qty": 100,
  "fill_price": 420.0,
  "liquidity_flag": "MAKER"
}
```

!!! note "Price units and fields"
    `fill_price` is published as a display-price float, not as raw integer
    ticks. `liquidity_flag` is derived from the trade's aggressor side
    (`"TAKER"` for the aggressor, `"MAKER"` for the resting side, `"AUCTION"`
    for both sides of an uncross, which has no aggressor). The
    payload does not include `remaining_qty`, `side`, or `leaves_qty`.

### Trade correlation

`trade_ids` connects a private fill to the public `trade.executed` tape.
Drop-copy events are emitted once per execution, so the list currently has one
durable trade ID. An aggressive order that sweeps several price levels instead
receives one coalesced private `order.fill` with all of those IDs in execution
order; concatenating its corresponding drop-copy `trade_ids` produces the same
list. Consumers should treat this as a list, not a scalar.

This is fed from the engine's single trade-publication path (`engine/main.py`,
`_publish_trade`), so it covers every fill-producing flow — new orders,
quotes, combo legs, OCO legs, auction uncrosses, stop cascades, and
amend-rematches — not just plain new-order fills.



## Sequence numbers

The `seq` field is an independent counter for each `gateway_id`. It starts at
1 for each gateway and increments by 1 for every event in that gateway's
`drop_copy.event.<gateway_id>` stream. Each gateway's counter restarts at 1
when the engine restarts. A subscriber to one gateway can therefore detect
gaps and duplicates directly; a subscriber to multiple gateways must track a
separate last-seen sequence for each gateway.

!!! warning "Subscriptions match by prefix"
    Subscribing to `drop_copy.event.TRADER1` also delivers the events of
    `TRADER10`, `TRADER11`, … — each with its own `seq` stream. A consumer
    that checks sequences must compare the topic (or the payload's
    `gateway_id`) exactly, or it will report false gaps.

Sequence numbers allow downstream consumers to:

1. **Detect gaps** — if the consumer receives `seq=5` after `seq=3`, it knows
   `seq=4` was missed. No replay can be requested over ZeroMQ, DC1 or any
   other external protocol (see [Replay](#replay)), so the consumer
   reconciles the missing fill from another record: the participant's own
   [`GET /api/v1/history/fills`](../part-2-specifications/060-rest-and-websocket.md#get-apiv1historyfills),
   or `pm-clearing-cli trades --gateway <ID>` on the exchange host.
2. **De-duplicate** — if a message is received twice (an in-process
   [replay](#replay) re-sends buffered events), the consumer can discard the
   duplicate by checking whether the `seq` has already been processed.



## In-memory buffer

The drop copy publisher maintains one **circular in-memory buffer** of the
last 10,000 events, shared by all gateways. This buffer supports replay of a
gateway's events after a gap.

The buffer is implemented as a `collections.deque` with `maxlen=10_000`. When
the buffer is full, the oldest event is discarded automatically, whichever
gateway it belongs to — so a busy gateway shortens a quiet gateway's history.

At a sustained rate of ~10 fills/second, 10,000 buffered messages covers
roughly 16 minutes of history before the oldest events start being dropped.



## Replay

A downstream system that loses its connection and reconnects can request a
replay of events it missed.

!!! warning "In-process only — no external replay protocol"
    Replay is implemented as a publisher method
    (`DropCopyPublisher.replay(recipient_id, from_seq, gateway_id=...)`). There is currently
    **no** ZMQ message handler that accepts replay requests from external
    consumers.  It is useful for tests and embedded consumers but not yet a
    full reconnect protocol.

### Replay request (programmatic)

Call `DropCopyPublisher.replay(recipient_id, from_seq, gateway_id=...)` from
within the engine. This publishes buffered events for that gateway with
`seq >= from_seq` on a dedicated replay topic. `gateway_id` is required:
`from_seq` only means something within one gateway's stream.

```
Frame 0 (topic):    b"drop_copy.replay.<recipient_id>"
Frame 1 (payload):  same format as live events
```

The call returns the number of messages replayed.

### Replay topic design

Replay messages use a different topic prefix (`drop_copy.replay.*`) from live
messages (`drop_copy.event.*`).  A consumer subscribes to its own replay topic
so that replay messages from one reconnecting client do not pollute the live
stream received by other consumers.

### Replay limitations

The buffer holds only the last 10,000 events across all gateways. If a
consumer has been disconnected long enough that its `from_seq` predates the
oldest buffered message for that gateway, it will receive only the available
subset. In
production systems this gap would typically be filled from a persistent audit log (see
[Persistence](../../operator-gateways-and-recovery/part-2-observe-and-recover/010-persistence.md)).



## Topic subscription patterns

ZeroMQ PUB/SUB uses prefix-based topic filtering.  Common subscription patterns
for the drop copy stream:

| Pattern                           | Receives                                 |
|-----------------------------------|------------------------------------------|
| `b"drop_copy.event."`             | All live fill events from all gateways   |
| `b"drop_copy.event.TRADER01"`     | Live fills from TRADER01 — and from any ID it prefixes, such as TRADER010 |
| `b"drop_copy.replay.MY_RISK_SYS"` | Replay messages addressed to MY_RISK_SYS |



## Startup and shutdown

The drop copy publisher is created in `Engine.run()` before the main event
loop starts.  If the ZMQ bind fails (e.g., port 5557 is already in use), the
engine logs a warning and continues without a drop copy publisher.  This is a
deliberate design choice: a port conflict should not prevent the matching engine
from operating.

On shutdown the publisher is explicitly closed via `DropCopyPublisher.close()`,
which releases the ZMQ socket cleanly.



## Configuration reference

```yaml
# engine_config.yaml — no explicit drop copy section needed
# The engine's bind address is controlled in src/edumatcher/config.py:
#   DROP_COPY_PUB_BIND_ADDR = "tcp://0.0.0.0:5557"  (via EDUMATCHER_ENGINE_BIND_HOST)
# Consumers connect via the separate DROP_COPY_PUB_ADDR constant
# (via EDUMATCHER_ENGINE_HOST), which must resolve to the same port.
```

To change the drop copy port, edit `DROP_COPY_PUB_BIND_ADDR` (and keep
`DROP_COPY_PUB_ADDR` in sync for consumers) in `config.py`.



## Subscribing to the drop copy feed

!!! tip "Quick observability: pm-dc-spy"
    For ad-hoc inspection you don't need to write a subscriber at all —
    [`pm-dc-spy`](../part-4-writing-clients/040-the-spy-tools.md) is a read-only CLI that connects to
    port 5557 and prints every fill event, human-readable or as JSON:

    ```bash
    pm-dc-spy --gateway TRADER01
    ```

    Use the example subscriber below when you're building your own
    risk/clearing integration; use `pm-dc-spy` when you just want to look
    at the wire.

A minimal Python subscriber that prints every fill event:

```python
import json
import zmq

ctx = zmq.Context()
sock = ctx.socket(zmq.SUB)
sock.connect("tcp://127.0.0.1:5557")

# Subscribe to all drop copy events (or filter by gateway ID)
sock.subscribe(b"drop_copy.event.")

print("Listening for drop-copy events on :5557 ...")
while True:
    frames = sock.recv_multipart()
    topic = frames[0].decode()
    payload = json.loads(frames[1])
    print(f"[{topic}] seq={payload['seq']}  {payload['symbol']}  "
          f"{payload['fill_qty']}@{payload['fill_price']}  "
          f"gateway={payload['gateway_id']}")
```

Example output:

```
Listening for drop-copy events on :5557 ...
[drop_copy.event.TRADER01] seq=1  AAPL  100@150.05  gateway=TRADER01
[drop_copy.event.TRADER02] seq=1  AAPL  100@150.05  gateway=TRADER02
[drop_copy.event.TRADER01] seq=2  MSFT  50@415.20   gateway=TRADER01
```

!!! tip
    For production use, subscribe to a specific gateway prefix
    (e.g., `b"drop_copy.event.TRADER01"`) to limit traffic to only
    fills relevant to your risk system, and drop any message whose topic is
    not exactly `drop_copy.event.TRADER01`.



## Alternative: relayed through your own ALF session

Connecting directly to port 5557 (above) is the most general option and the
right choice for an external, independent recipient — a risk system,
clearing broker, or compliance monitor that is not itself an ALF trading
client. But if you already have an ALF session open (`pm-alf-console` or a
`pm-alf-gwy` TCP client) and only want to see **your own** fills without
managing a second connection, both ALF entry points can relay the feed for
you:

```bash
# pm-alf-console: enable from the start
pm-alf-console --id TRADER01 --drop-copy

# or toggle at runtime from either pm-alf-console or an external
# pm-alf-gwy client
DC|STATE=ON
```

Once enabled, every fill for that gateway arrives asynchronously as a
`DC_FILL` line — see
[ALF Console → DC](../../participant-guide/part-2-orders/010-the-trader-console.md#dc-toggle-drop-copy-relay) and
[ALF TCP Gateway → DC](../../operator-gateways-and-recovery/part-1-gateways/010-alf-gateway.md#dc-toggle-drop-copy-relay) for the
full command reference. Internally this is exactly the same ZMQ SUB
connection to `drop_copy.event.{gateway_id}` described above — `pm-alf-gwy`
and `pm-alf-console` just do the subscribing for you and re-deliver it down
the connection you already have, scoped to your own gateway ID only. This
mirrors how a real exchange's drop copy is typically wired: relayed to a
participant's own session infrastructure rather than requiring a wholly
separate connection — see
[How real exchanges publish drop copy](#how-real-exchanges-publish-drop-copy)
below for the comparison.

Both paths read the same feed and can be used simultaneously; enabling `DC`
on your ALF session does not stop you from also connecting a separate
`pm-dc-spy`/direct subscriber to port 5557.


## Alternative: `pm-dc-gwy` for non-ZeroMQ external clients

Both options above assume the recipient either has `pyzmq` available (direct
port-5557 subscriber) or is already an ALF trading client (`DC` relay). If
neither is true — an external risk system, clearing broker, or compliance
monitor written in a language or environment where installing ZeroMQ isn't
practical — [`pm-dc-gwy`](../../operator-gateways-and-recovery/part-1-gateways/060-drop-copy-gateway.md) exposes the same feed over a
plain TCP text protocol (DC1). A client sends `HELLO|...|ID=<gateway_id>` and
receives that gateway's fills as unsolicited `DC_FILL` lines, with no ZeroMQ
dependency at all. See [Drop-Copy TCP Gateway](../../operator-gateways-and-recovery/part-1-gateways/060-drop-copy-gateway.md) for the
full protocol reference and setup instructions.


## How real exchanges publish drop copy

Real venues typically deliver drop copy over a **dedicated FIX session per
recipient**, separate from the trading session — often a second
`SenderCompID`/`TargetCompID` pair, sometimes hosted by the exchange,
sometimes by a clearing broker relaying fills downstream. The payload is an
Execution Report (`MsgType=8`), the same message type used for live
order acks/fills, delivered again on the drop-copy session. Sequence
numbers are session-scoped FIX `MsgSeqNum`, with gap recovery via FIX's
native `ResendRequest`/`SequenceReset` rather than a bespoke replay
protocol. Entitlement is structural — the FIX session itself is provisioned
per participant — rather than a filter applied after connecting.

EduMatcher's drop-copy relay through `pm-alf-gwy`/`pm-alf-console` (`DC`,
above) is the closer simulation of this pattern: a per-participant,
per-connection relay scoped to that participant's own `gateway_id`, layered
on top of an existing session rather than requiring a wholly separate
connection. The direct port-5557 connection is architecturally closer to
tapping the wire between the exchange and its drop-copy relay — useful for
building your own relay or observability tooling, but not how a real
end-participant would typically receive their drop copy.

!!! warning "Still no authentication or entitlement checks"
    Unlike a real FIX drop-copy session (provisioned per participant at the
    connection level), neither the raw port-5557 socket nor the `DC`
    command in `pm-alf-gwy`/`pm-alf-console` enforce that a gateway can only
    see its own fills through some external check — `DC` scopes what a
    session *asks for* via `gateway_id`, but the underlying feed itself
    still has no authentication (see
    [Architecture](#architecture) above). This is a deliberate scope
    decision for EduMatcher, not an oversight.


## RALF DROP_COPY channel vs. this feed

The RALF gateway (`pm-ralf-gwy`) has its own concept called the `DROP_COPY`
**channel** — see the
[RALF protocol reference](../part-2-specifications/040-ralf.md#7-roles-entitlements).
Despite the shared name, it is a different mechanism from the feed described
on this page:

- The engine's drop copy feed (this page) is published by `DropCopyPublisher`
  on its own ZMQ PUB socket, port **5557**, with sequence numbers and a
  replay buffer scoped to fills only.
- RALF's `DROP_COPY` channel is one of three role-based subscription
  channels (`CLEARING`, `DROP_COPY`, `AUDIT`) on the RALF text protocol. Each
  trade is emitted **once per channel** as an `EXEC` message, sourced from
  the same `trade.executed` broadcast on port 5556 that feeds `CLEARING` and
  `AUDIT` — it is not sourced from port 5557, and the three channels carry
  identical trade content, differing only in which entitlement role may
  subscribe to them.

If you need a per-participant, sequenced, replayable fill feed for
programmatic consumption, use the engine's drop copy feed on port 5557. If
you need RALF's text-protocol trade feed with role-based entitlement
checks, see [RALF protocol reference](../part-2-specifications/040-ralf.md) and
[Post-trade](../../operator-gateways-and-recovery/part-1-gateways/040-ralf-gateway.md).



## See also

**In this book:**

- [Drop-Copy Spy (pm-dc-spy)](../part-4-writing-clients/040-the-spy-tools.md) — read-only CLI for inspecting this feed without writing a subscriber
- [Messages](../part-5-message-reference/010-message-reference.md) — all message types used in EduMatcher
- [RALF protocol reference](../part-2-specifications/040-ralf.md) — RALF `DROP_COPY` channel wire format

**Participant Guide:**

- ALF Console → DC — relay this feed through your own `pm-alf-console` session

**Operator's Guide:**

- Drop-Copy TCP Gateway (pm-dc-gwy) — plain-TCP relay of this feed for non-ZeroMQ external clients
- ALF TCP Gateway → DC — relay this feed through your own `pm-alf-gwy` session
- Risk Controls — halt, collar, and circuit breaker events
- Persistence — durable audit trail as a complement to drop copy
- Post-trade — RALF post-trade feed and channels

**Reference Manual:**

- Processes — full ZeroMQ topology
