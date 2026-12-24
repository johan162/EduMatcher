# DC1 Drop-Copy Gateway (`pm-dc-gwy`)

<a id="config-file-location"></a>
<a id="pm-dc-gwy-drop-copy-tcp-gateway"></a>

!!! note "Learning objectives"
    After reading this page you will understand:

    - what `pm-dc-gwy` does and why it exists alongside direct port-5557 access
    - how to configure and start it
    - the session lifecycle: HELLO → WELCOME → unsolicited `DC_FILL` → EXIT
    - the DC1 wire protocol: every message type and field
    - how `pm-dc-gwy` compares to `pm-dc-spy` and the `DC` relay in `pm-alf-gwy`/`pm-alf-console`
    - what it deliberately does not do (no auth, no replay-by-sequence)


## What this process is

`pm-dc-gwy` is a small TCP gateway that exposes the engine's drop-copy feed
(`DropCopyPublisher`, ZMQ PUB `:5557`: see [Drop Copy](../../protocols-and-clients/part-3-session-behaviour/060-drop-copy.md)) to
plain TCP clients that cannot or should not speak ZeroMQ: a risk system, a
clearing broker's ingestion pipeline, a compliance monitor, or any process on
another host that only has a sockets library.

It is the TCP counterpart to [`pm-dc-spy`](../../protocols-and-clients/part-4-writing-clients/040-the-spy-tools.md): both connect a
`zmq.SUB` socket to port 5557 and read `drop_copy.event.<gateway_id>`
messages. `pm-dc-spy` prints them to a terminal for a human. `pm-dc-gwy`
relays them as DC1 text lines to any number of concurrently connected TCP
clients, each scoped to whichever gateway ID it asked for at connect time.

```mermaid
flowchart LR
    ENG["pm-engine\nDropCopyPublisher\n(PUB :5557)"]

    subgraph GWY["pm-dc-gwy  (TCP :5590)"]
        direction TB
        SUB["Internal SUB\n(refcounted per gateway_id)"]
        ACC["TCP accept loop"]
        SES["Session manager\n(HELLO/WELCOME · heartbeat · idle)"]
        RELAY["DC_FILL relay"]
        ACC --> SES
        SUB --> RELAY --> SES
    end

    subgraph External["External DC1 clients"]
        R1["Risk system\n(watching TRADER01)"]
        R2["Compliance monitor\n(watching TRADER01)"]
        R3["Clearing pipeline\n(watching TRADER02)"]
    end

    ENG -- "PUB :5557" --> SUB
    SES -->|TCP| R1
    SES -->|TCP| R2
    SES -->|TCP| R3
```

### What this is not

`pm-dc-gwy` is deliberately minimal compared to `pm-alf-gwy` or `pm-ralf-gwy`:

| Not supported | Why |
|---|---|
| Authentication / entitlement checks | Same scope decision as the raw port-5557 socket: see [Drop Copy → Architecture](../../protocols-and-clients/part-3-session-behaviour/060-drop-copy.md#architecture). Any client may request any gateway ID. |
| Replay-by-sequence over the wire | `DropCopyPublisher.replay()` is in-process only with no external trigger: see [Drop Copy → Replay](../../protocols-and-clients/part-3-session-behaviour/060-drop-copy.md#replay). `pm-dc-gwy` does not attempt to expose it. |
| Order entry, quoting, or any command that mutates state | This is a read-only relay. Use `pm-alf-gwy`/`pm-alf-console` for trading. |
| Role/channel model (`CLEARING`/`AUDIT`/etc.) | That is RALF's `DROP_COPY` channel, a different mechanism: see [RALF DROP_COPY channel vs. this feed](../../protocols-and-clients/part-3-session-behaviour/060-drop-copy.md#ralf-drop_copy-channel-vs-this-feed). |

A client simply says which gateway ID it wants in `HELLO` and receives that
gateway's live fills for as long as it stays connected. More than one client
may request the same gateway ID simultaneously: unlike `pm-alf-gwy` sessions,
a `pm-dc-gwy` connection does not "occupy" a trading identity.


## Prerequisites

- `pm-engine` running with its drop-copy publisher bound on `:5557` (the
  default; see [Drop Copy → Startup and shutdown](../../protocols-and-clients/part-3-session-behaviour/060-drop-copy.md#startup-and-shutdown)).
- Optional: add a `dc_gateway:` section to `engine_config.yaml` to customise
  port and limits.


## Configuration

`pm-dc-gwy` reads a `dc_gateway:` section from the **compiled** engine
configuration: like every other process, it never reads `engine_config.yaml`
directly (see [Config file location](#config-file-location) below). Author the
section with `pm-config-gen --dc-gateway` (all fields are optional and default
to the values shown below) or hand-edit the YAML, then install it with
`pm-config-deploy` before `pm-dc-gwy` will see it:

```yaml
dc_gateway:
  name: "dc-gwy01"
  bind_address: "0.0.0.0"
  port: 5590
  heartbeat_interval_sec: 2
  idle_timeout_sec: 20
  max_connections: 64
  max_client_queue: 10000
```

| Field | Default | Description |
|-------|---------|-------------|
| `name` | `dc-gwy01` | Process name echoed in `WELCOME` as `GW`. Must not be empty or contain `\|` or a line break |
| `bind_address` | `0.0.0.0` | Network interface to listen on (`127.0.0.1` for local-only) |
| `port` | `5590` | TCP listen port |
| `heartbeat_interval_sec` | `2` | Seconds between `HB` lines, sent whether or not fills were sent in between |
| `idle_timeout_sec` | `20` | Disconnect after this many seconds with no traffic in either direction. Heartbeats count, so a client that keeps reading is never idle |
| `max_connections` | `64` | Simultaneous TCP connections; a connection beyond this is accepted and closed at once, without a line |
| `max_client_queue` | `10000` | Per-client outbound line buffer capacity before the client is treated as slow and dropped |

The drop-copy source address (`tcp://127.0.0.1:5557` by default) is **not**
configurable via YAML: it always comes from the same `DROP_COPY_PUB_ADDR`
constant the rest of the system uses. Override it per-run with `--engine-dc-pub`
(see below) if you need to point at a non-default engine address.

!!! note "TLS"
    `pm-dc-gwy` does not terminate TLS. For remote deployments, put it behind
    a reverse proxy (nginx, stunnel, or similar).


## Start the gateway

Installed mode:

```bash
pm-engine --verbose
pm-dc-gwy
```

Developer mode:

```bash
poetry run pm-engine --verbose
poetry run pm-dc-gwy
```

CLI override options:

| Option | Default | Description |
|--------|---------|-------------|
| `--bind ADDR` | from config / `0.0.0.0` | Override TCP bind address |
| `--port PORT` | from config / `5590` | Override TCP listen port |
| `--engine-dc-pub ADDR` | `tcp://$EDUMATCHER_ENGINE_HOST:5557` (`127.0.0.1` when unset) | Override the engine drop-copy PUB address this gateway subscribes to; there is no config key for it |
| `--log-level` | `WARNING` | Explicit level: `CRITICAL`, `ERROR`, `WARNING`, `INFO`, `DEBUG` |
| `-v` / `--verbose` | off | Increase verbosity (`-v` → `INFO`, `-vv` → `DEBUG`) |
| `-q` / `--quiet` | off | Explicit `WARNING` level (the default) |
| `--log-target` | `server` | Where this process's own operational log records go: `server` (auto-detected `pm-log-srv`), `stdout`, or `file` |
| `--log-file PATH` | — | Operational log file path: required when `--log-target file` |
| `--log-failover-timeout SECONDS` | `30` | Grace window before falling back to a local log file once `pm-log-srv` becomes unreachable |

**Config file location**

The engine configuration is read from
`<EDUMATCHER_DATA_DIR>/ref_data/engine_config.json`. There is no `--config`
flag: every process reads that one file, so none of them can be started
against a configuration the others have not seen. Install one with
`pm-config-deploy`.


## Quick connect test

Use `nc` or `telnet` to validate the session lifecycle before writing any code:

```bash
nc 127.0.0.1 5590
```

Type the following line, pressing Enter:

```text
HELLO|CLIENT=test|PROTO=DC1|ID=TRADER01
```

Expected response:

```text
WELCOME|PROTO=DC1|GW=dc-gwy01|ID=TRADER01|HBINT=2|IDLE=20
```

Any fill published for `TRADER01` on port 5557 now arrives as an unsolicited
`DC_FILL` line. Type `EXIT` to close cleanly.

!!! warning "TCP is a byte stream"
    Never assume one `recv()` equals one line. Always buffer and split on `\n`.


## Session lifecycle

```mermaid
sequenceDiagram
    participant C as DC1 Client
    participant G as pm-dc-gwy
    participant D as DropCopyPublisher (:5557)

    C->>G: TCP connect :5590
    C->>G: HELLO|CLIENT=risksys|PROTO=DC1|ID=TRADER01
    G->>G: subscribe drop_copy.event.TRADER01 (refcounted)
    G-->>C: WELCOME|PROTO=DC1|GW=dc-gwy01|ID=TRADER01|HBINT=2|IDLE=20
    Note over C,G: Session active — no further commands needed
    D-->>G: drop_copy.event.TRADER01 {fill payload}
    G-->>C: DC_FILL|SEQ=..|ORDER_ID=..|SYMBOL=..|FILL_QTY=..|FILL_PRICE=..|LIQUIDITY=..|TS=..|TRADE_ID=..
    C->>G: PING
    G-->>C: PONG|TS=...
    C->>G: EXIT
    Note over G: TCP closed, subscription refcount decremented
```

### Step 1: Send `HELLO`

The **first line** must be a `HELLO`:

```text
HELLO|CLIENT=risksys|PROTO=DC1|ID=TRADER01
```

| Field | Required | Notes |
|-------|----------|-------|
| `CLIENT` | Yes | Free-text label for logging |
| `PROTO` | Yes | Must be exactly `DC1` |
| `ID` | Yes | Gateway ID to receive fills for. Not validated against any allowlist: see the auth warning below. |

On any other first line, or a `HELLO` missing `CLIENT`/`PROTO`/`ID`, the
gateway sends `ERR|CODE=AUTH_REQUIRED|...` and closes the connection.

A connection that sends no `HELLO` within 5 seconds receives
`EXIT|REASON=auth_timeout` and is closed: the same deadline in all three
line gateways (`pm-md-gwy`, `pm-ralf-gwy`, `pm-dc-gwy`). Lines a client sends after the one that
ended its session (a `HELLO` pipelined behind a refused first line, for
example) are ignored.

!!! warning "No authentication"
    Unlike `pm-alf-gwy`, the `ID` in `HELLO` is not checked against
    `participants` or any other allowlist. Any client may request fills for
    any gateway ID: this mirrors the lack of authentication on the raw
    port-5557 socket itself. See
    [Drop Copy → Architecture](../../protocols-and-clients/part-3-session-behaviour/060-drop-copy.md#architecture).

### Step 2: Receive `WELCOME`

```text
WELCOME|PROTO=DC1|GW=dc-gwy01|ID=TRADER01|HBINT=2|IDLE=20
```

The gateway subscribes this session to `drop_copy.event.TRADER01` on its
internal SUB socket (refcounted: sharing the ZMQ subscription across every
connected session watching the same gateway ID) before sending `WELCOME`.
The SUB subscribes to watched IDs only, so other participants' fills do not
reach the gateway (ZeroMQ matches by prefix, so `TRADER1` also brings in
`TRADER10`'s fills; the gateway drops those, since only an exact `ID` match
is relayed).

### Step 3: Receive fills

No further command is needed. Every fill published on `drop_copy.event.<ID>`
for the requested `ID` arrives as an unsolicited `DC_FILL` line for as long
as the session stays connected.

### Step 4: Disconnect

Send `EXIT` for a graceful close, or simply close the TCP connection. The
gateway decrements the internal subscription refcount and, if no other
session still wants that gateway ID, unsubscribes from the topic.

Closing only the client's sending side (a half-close, as
`printf 'HELLO|…\n' | nc host 5590` does when `printf` ends) also ends the
session: the gateway reads end-of-file and disconnects with reason
`peer_closed`, before any fill. A client that wants fills keeps its sending
side open.

When `pm-dc-gwy` is stopped (`SIGINT`/`SIGTERM`), every session receives
`EXIT|REASON=shutdown|TS=…` after the lines already queued for it, and is
then closed. A client that is not reading gets at most one second to take
them before its connection is closed regardless.


## Protocol reference

All messages follow the same line format as ALF/RALF/CALF:
`MSGTYPE|FIELD=VALUE|FIELD=VALUE\n`. DC1 is intentionally the simplest of
EduMatcher's TCP protocols: there is exactly one thing a client can ask for
(fills for a given gateway ID), so there is no subscription grammar, no role
model, and no replay-by-sequence.

### Client → Gateway

| Message | Fields | Notes |
|---|---|---|
| `HELLO` | `CLIENT`, `PROTO`, `ID` | Must be the first line. See [Step 1](#step-1-send-hello). |
| `PING` | — | Gateway replies `PONG` |
| `EXIT` | — | Graceful disconnect |

### Gateway → Client

| Message | Fields | Trigger |
|---|---|---|
| `WELCOME` | `PROTO`, `GW`, `ID`, `HBINT`, `IDLE` | Reply to a valid `HELLO` |
| `DC_FILL` | `SEQ`, `ORDER_ID`, `SYMBOL`, `FILL_QTY`, `FILL_PRICE`, `LIQUIDITY`, `TS`, `TRADE_ID` | Unsolicited, one per fill for the session's gateway ID |
| `PONG` | `TS` | Reply to `PING` |
| `HB` | `TS` | Heartbeat every `HBINT` seconds |
| `EXIT` | `REASON`, `TS` | The gateway is closing the session: `auth_timeout`, `idle_timeout` or `shutdown`. The connection closes after it |
| `ERR` | `CODE`, `DETAIL` | See [Error codes](#error-codes) |

Each `DC_FILL` field is one field of the drop-copy payload: see
[Drop Copy → order.fill event](../../protocols-and-clients/part-3-session-behaviour/060-drop-copy.md#orderfill-event) for the
full source payload and field semantics:

| `DC_FILL` field | Payload field | Notes |
|---|---|---|
| `SEQ` | `seq` | The engine's own counter for this gateway ID, passed through: a jump means fills were lost on the way, a drop to 1 an engine restart. See [Sequence numbers](../../protocols-and-clients/part-3-session-behaviour/060-drop-copy.md#sequence-numbers) |
| `ORDER_ID` | `order_id` | |
| `SYMBOL` | `symbol` | |
| `FILL_QTY` | `fill_qty` | |
| `FILL_PRICE` | `fill_price` | Display price |
| `LIQUIDITY` | `liquidity_flag` | `MAKER`, `TAKER`, or `AUCTION` (both sides of an uncross) |
| `TS` | `timestamp` | When the engine published the fill, ISO-8601 UTC with milliseconds |
| `TRADE_ID` | `trade_ids` | The public trade id (`trade.executed` `id`, RALF `EXEC_ID`); several are comma-joined. Its prefix is the engine run, so it also shows a restart |

The payload's `gateway_id` is the session's own `ID` and its `event_type` is
always `order.fill`, so neither is repeated. `DC_FILL` carries no side and no
order state such as `REMAINING`/`STATUS`.

**Compatibility within DC1.** Later gateways may add message types (one per
new drop-copy event type), fields and values; they never remove or rename
one, and never change what one means. A client MUST ignore a message type
and a field it does not recognise, and MUST still count the `SEQ` of a
message it ignores: `SEQ` is one counter per gateway ID across every message
that carries it, so skipping it would look like lost fills. The examples in
`docs/examples/dc/` do this.

```text
> HELLO|CLIENT=risksys|PROTO=DC1|ID=TRADER01
WELCOME|PROTO=DC1|GW=dc-gwy01|ID=TRADER01|HBINT=2|IDLE=20
DC_FILL|SEQ=42|ORDER_ID=ORD-001|SYMBOL=AAPL|FILL_QTY=100|FILL_PRICE=150.05|LIQUIDITY=TAKER|TS=2026-11-15T09:31:02.417Z|TRADE_ID=000003-000000017
```


## Error codes

Every error arrives as `ERR|CODE=<CODE>|DETAIL=<message>`.

| Code | When it occurs | Connection kept? |
|------|---------------|-----------------|
| `AUTH_REQUIRED` | First line was not `HELLO`, or `HELLO` was missing `CLIENT`/`PROTO`/`ID` | No: closed immediately |
| `BAD_MESSAGE` | Empty line, unparseable line, or unsupported message type; or a line over 4096 bytes including the newline (`DETAIL=line exceeds 4096 bytes`) | Yes, except for an oversized line, which closes it |
| `SLOW_CLIENT` | Outbound queue exceeded `max_client_queue` | No |

`SLOW_CLIENT` and the idle timeout end the connection even for a client that
has stopped reading: the gateway tries to deliver the final line, then closes
the connection after at most 5 seconds. On idle timeout the final line is
`EXIT|REASON=idle_timeout`; when the gateway is stopped it is
`EXIT|REASON=shutdown`.


## Minimal zero-dependency client (Python)

```python
import socket

def dc_connect(host: str, port: int, gateway_id: str, client_name: str = "risksys"):
    sock = socket.create_connection((host, port), timeout=5)
    buf = bytearray()

    def send(line: str) -> None:
        sock.sendall((line + "\n").encode("utf-8"))

    def recv_line() -> str:
        while True:
            nl = buf.find(b"\n")
            if nl >= 0:
                line = bytes(buf[:nl]).decode("utf-8", errors="replace")
                del buf[:nl + 1]
                return line
            chunk = sock.recv(4096)
            if not chunk:
                raise RuntimeError("gateway closed connection")
            buf.extend(chunk)

    send(f"HELLO|CLIENT={client_name}|PROTO=DC1|ID={gateway_id}")
    line = recv_line()
    if not line.startswith("WELCOME"):
        raise RuntimeError(f"handshake failed: {line}")

    return sock, send, recv_line


sock, send, recv_line = dc_connect("127.0.0.1", 5590, "TRADER01")
while True:
    line = recv_line()
    if line.startswith("DC_FILL"):
        print(line)
```

!!! warning "TCP is a byte stream"
    Never assume one `recv()` equals one line. Always buffer and split on `\n`.

For full working Python and C subscribers (per-symbol volume/VWAP tally,
`SEQ` gap and restart check, clean Ctrl-C shutdown) see `docs/examples/dc/` and
[Protocol Support Library Examples](../../protocols-and-clients/part-4-writing-clients/030-example-libraries.md#dc-support-library-and-examples).


## When to use `pm-dc-gwy` vs. the alternatives

| Scenario | Best choice |
|----------|------------|
| Ad-hoc inspection from a terminal, human-readable or JSON | [`pm-dc-spy`](../../protocols-and-clients/part-4-writing-clients/040-the-spy-tools.md) |
| External process, any language, no ZeroMQ dependency allowed | `pm-dc-gwy` |
| Process already has ZeroMQ / pyzmq available | Connect directly to port 5557: see [Drop Copy](../../protocols-and-clients/part-3-session-behaviour/060-drop-copy.md) |
| You already have an ALF trading session open and only want your own fills | `DC\|STATE=ON` on that session: see [ALF TCP Gateway → DC](010-alf-gateway.md#dc-toggle-drop-copy-relay) |
| Role-gated (`CLEARING`/`AUDIT`) trade feed with replay-by-sequence | `pm-ralf-gwy`: see [Post-trade](040-ralf-gateway.md) |


## Troubleshooting

A connection that closes before sending a single byte, such as a TCP
liveness probe, is not a client: `pm-md-gwy`, `pm-ralf-gwy` and `pm-dc-gwy`
log its accept and its `peer_closed` disconnect at `DEBUG` only, and do not
count it in `gwy.disconnects`. A client is logged (`client connected`) at
`INFO` when its first bytes arrive.

### Check whether the port is in use

**macOS:**

```bash
sudo lsof -iTCP:5590 -sTCP:LISTEN
netstat -an | grep LISTEN | grep 5590
```

**Linux:**

```bash
ss -tlnp 'sport = :5590'
sudo lsof -iTCP:5590 -sTCP:LISTEN
netstat -tlnp | grep 5590
```

### Test the TCP connection from the command line

```bash
printf 'HELLO|CLIENT=test|PROTO=DC1|ID=TRADER01\nEXIT\n' | nc 127.0.0.1 5590
```

Expected output: `WELCOME|...` followed by a clean connection close. Without
the `EXIT` the session still ends straight after `WELCOME`: when `printf`
finishes, `nc` half-closes the connection, and a half-close ends a DC1
session (see [Step 4](#step-4-disconnect)). To watch fills from the command
line, use the interactive `nc 127.0.0.1 5590` of the
[Quick connect test](#quick-connect-test).

### Common problems

| Symptom | Likely cause | Fix |
|---|---|---|
| `Connection refused` | Gateway not started or wrong port | Confirm `pm-dc-gwy` is running; check `dc_gateway.port` in config |
| `ERR\|CODE=AUTH_REQUIRED` immediately | First line was not `HELLO`, or a required field was missing | Ensure the first line is `HELLO\|CLIENT=..\|PROTO=DC1\|ID=..` |
| `WELCOME` arrives but no `DC_FILL` ever does | The `ID` in `HELLO` is not a participant's gateway ID (any `ID` is welcomed: there is no check), no fills have occurred for that ID yet, or `pm-engine`'s drop-copy publisher failed to bind | Compare the `ID` echoed in `WELCOME` with the participant list (`pm-config-show`); check `pm-engine` logs for drop-copy bind warnings; confirm trades are occurring for that gateway ID |
| `DC_FILL` `SEQ` jumps (for example 41, then 45) | Fills were lost between `pm-engine` and `pm-dc-gwy`, or the client missed lines | If `pm-dc-gwy` logged `drop-copy feed lost …` (and `gwy.feed_gaps` rose, a `dc_feed_gaps` breach on the dashboard), the loss was before the gateway; reconcile those fills as in [Drop Copy → Sequence numbers](../../protocols-and-clients/part-3-session-behaviour/060-drop-copy.md#sequence-numbers). `SEQ` back to 1 is an engine restart, not a loss |
| `EXIT\|REASON=shutdown` | `pm-dc-gwy` was stopped | Reconnect when it is back; fills from the outage are not replayed |
| `EXIT\|REASON=idle_timeout` | Writes to the client stopped succeeding for `idle_timeout_sec`: it is not reading its socket | Read continuously; heartbeats alone keep a reading client connected |
| `EXIT\|REASON=auth_timeout` | No `HELLO` within 5 seconds of connecting | Send `HELLO` as the first line, straight after connecting |
| Gateway not reachable from another host | `bind_address: 127.0.0.1` | Change `bind_address` to `0.0.0.0` (or the specific interface IP) |


## See also

**In this book:**

- [ALF TCP Gateway → DC](010-alf-gateway.md#dc-toggle-drop-copy-relay): relay your own fills through an existing ALF session instead

**Reference Manual:**

- [Processes](../../reference-manual/part-1-command-line/010-processes-environment-and-ports.md#pm-dc-gwy-drop-copy-tcp-gateway): process topology and ZMQ message tables

**Protocols and Clients:**

- [Drop Copy](../../protocols-and-clients/part-3-session-behaviour/060-drop-copy.md): the engine's drop-copy feed (`:5557`) this gateway relays
- [Drop-Copy Spy (pm-dc-spy)](../../protocols-and-clients/part-4-writing-clients/040-the-spy-tools.md): read-only CLI for the same feed
- [External Protocols Overview](../../protocols-and-clients/part-1-choosing-and-connecting/010-protocols-overview.md): protocol comparison and selection guide
