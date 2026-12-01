# The Admin Console and Exchange Commands

<a id="pm-admin-interactive-admin-console"></a>
<a id="pm-admin-cli-cli-admin-commands"></a>

!!! note "Learning objectives"
    After reading this page you will understand:

    - What Exchange Commands are and how they differ from raw ZeroMQ messages
    - How to build an operator client that wraps the message layer
    - The full catalogue of commands available to an `ADMIN`-role gateway
    - Which commands are ADMIN-restricted and which any connected gateway may send
    - How to extend the framework with new commands as the exchange evolves
    - How to actively manage an exchange

    **Prerequisites**: [Messages](../../protocols-and-clients/part-5-message-reference/010-message-reference.md) for the raw two-frame format.
    [Risk Controls](../../operator-market/part-1-open-the-market/040-risk-controls.md#admin-role-operator-controls) for
    the halt/resume operational flow.



## Concept

Every engine interaction is ultimately a two-frame ZeroMQ multipart message:

```
frame[0]  b"<topic>"
frame[1]  b'{"field": "value", ...}'
```

**Exchange Commands** are a thin Python wrapper layer that turns those frames
into named method calls.  They exist so that operators can control the exchange
without writing raw socket code, and so that the growing set of operator
interactions has a single, consistent home that can be extended with new
commands as the system evolves.

```
Operator script
    └─ ExchangeCommandClient.halt_all()
            └─ PUSH  b"risk.circuit_breaker_halt_all"  {"gateway_id": "GW_ADMIN"}
            └─ SUB   b"risk.circuit_breaker_halt_all_ack.GW_ADMIN"  ← ack
```

The client holds a PUSH socket (port **5555**) for commands and a SUB socket
(port **5556**) for receiving acks and events.

### How to send ADMIN commands

There are three ways to issue exchange commands, suited to different workflows:

| Tool                    | What it is                                       | Best for                                               |
|-------------------------|--------------------------------------------------|--------------------------------------------------------|
| `pm-admin`              | Interactive REPL with tab completion and history | Human operator — incident response, market supervision |
| `pm-admin-cli`          | Single-shot CLI command, exits with code 0/1     | Scripting, CI/CD, automation pipelines                 |
| `ExchangeCommandClient` | Python API class                                 | Custom operator tooling, integration tests             |

All three share the **same command execution logic** (`execute_command` in
`src/edumatcher/commands/console.py`), so adding a new exchange command only
requires changes in one place.



## ADMIN console (`pm-admin`)

For operators who want to control the exchange **without writing Python code**,
EduMatcher ships a dedicated interactive console:

```bash
poetry run pm-admin --id GW_ADMIN
```

The gateway ID must match an entry in `engine_config.yaml` with `role: ADMIN`.

### What you see at startup

```
ADMIN console — GW_ADMIN connected  Exchange operator (read/write)
Type HELP for commands.  Tab=complete  ↑↓=history  Ctrl-C=exit

[GW_ADMIN|ADMIN]>
```

The prompt is red to distinguish it from the regular `pm-alf-console` prompt.
Tab completion and arrow-key history work exactly as in `pm-alf-console`.

### Console command syntax

Commands follow the same `CMD|KEY=VALUE|KEY=VALUE` pipe syntax as the ALF
gateway command language (see [ALF Protocol Reference](../../protocols-and-clients/part-2-specifications/010-alf.md)).
Single-word commands (no arguments) need no pipes.

| Command | Syntax | Notes |
|---|---|---|
| `HALT` | `HALT` | Exchange-wide circuit-breaker halt — requires ADMIN |
| `RESUME` | `RESUME` | Lift the exchange-wide halt — requires ADMIN |
| `HALT_SYM` | `HALT_SYM\|SYM=AAPL` | Halt trading on a single symbol — requires ADMIN |
| `RESUME_SYM` | `RESUME_SYM\|SYM=AAPL` | Resume a single halted symbol — requires ADMIN |
| `CANCEL_SYM` | `CANCEL_SYM\|SYM=AAPL` | Cancel **all** resting orders for a symbol across every gateway — requires ADMIN |
| `REOPEN` | `REOPEN\|SYM=AAPL\|DRY_RUN=1` or `REOPEN\|SYM=AAPL\|PRICE=100.00\|NOTE=manual open` | Force a halted symbol to uncross and clear the halt in one step — requires ADMIN |
| `KILL` | `KILL\|GW=TRADER01` or `KILL\|GW=TRADER01\|SYM=AAPL` | Cancel all orders/quotes for a gateway (optional: scope to one symbol) |
| `KICK` | `KICK\|GW=TRADER01` or `KICK\|GW=TRADER01\|REASON=Compliance hold` | Forcefully disconnect a gateway |
| `QCANCEL` | `QCANCEL\|GW=MM01\|SYM=AAPL` | Cancel an MM's active quote on one symbol |
| `BOOK` | `BOOK\|SYM=AAPL` | Print L1/L2 order-book snapshot |
| `ORDERS` | `ORDERS\|GW=TRADER01` | List resting orders for a gateway |
| `LEVEL` | `LEVEL\|SYM=AAPL` or `LEVEL\|SYM=AAPL\|PRICE=189.50` | Show every resting order making up a symbol, or one price level, across every gateway — requires ADMIN |
| `SYMBOLS` | `SYMBOLS` | List all instruments configured in the engine |
| `POSITION` | `POSITION\|GW=MM_AAPL_01` or `POSITION\|GW=MM_AAPL_01\|SYM=AAPL,MSFT` | Net position, average cost, and live bid/ask/spread/mid per symbol for any gateway (optional: narrow to one or more symbols) |
| `SESSION` | `SESSION\|STATE=CONTINUOUS` | Advance session phase |
| `SESSION_STATUS` | `SESSION_STATUS` | Show the current session state (read-only) |
| `SCHEDULE` | `SCHEDULE` | Show the automatic session-transition schedule |
| `GATEWAYS` | `GATEWAYS` | List all configured gateways and connection status |
| `VOLUME` | `VOLUME` | Show daily traded volume per symbol and in total |
| `HELP` | `HELP` | Show the command reference |
| `EXIT` / `QUIT` | `EXIT` | Disconnect and exit |

### Example session

```
[GW_ADMIN|ADMIN]> SYMBOLS
┌─────────────────────────────┐
│   Configured instruments    │
├────┬────────────────────────┤
│ #  │ Symbol                 │
├────┼────────────────────────┤
│ 1  │ AAPL                   │
│ 2  │ MSFT                   │
│ 3  │ TSLA                   │
└────┴────────────────────────┘

[GW_ADMIN|ADMIN]> BOOK|SYM=AAPL
┌──────────────────────────────────────────────────────┐
│               Order Book — AAPL                      │
├────────────┬────────────┬────────────┬───────────────┤
│   Bid Qty  │  Bid Price │  Ask Price │       Ask Qty │
├────────────┼────────────┼────────────┼───────────────┤
│        300 │     149.50 │     150.00 │           100 │
│        200 │     149.25 │     150.25 │           250 │
└────────────┴────────────┴────────────┴───────────────┘
  Last trade: 149.75 × 200

[GW_ADMIN|ADMIN]> HALT
HALTED  3 symbol(s), 6 quote leg(s) cancelled

[GW_ADMIN|ADMIN]> KILL|GW=TRADER01
KILL OK  TRADER01  orders=4  quotes=0

[GW_ADMIN|ADMIN]> ORDERS|GW=TRADER01
No resting orders for TRADER01

[GW_ADMIN|ADMIN]> LEVEL|SYM=AAPL|PRICE=149.50
                              Price-level composition — AAPL @ 149.50
┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━┳━━━━━━━━┳━━━━━━━━━━━━━━┳━━━━━━━━━━━━┳━━━━━━━━━━━━┓
┃ ID                               ┃ Gateway    ┃ Side   ┃ Type         ┃  Remaining ┃      Price ┃
┡━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━╇━━━━━━━━╇━━━━━━━━━━━━━━╇━━━━━━━━━━━━╇━━━━━━━━━━━━┩
│ 66d5940cf1a74e0b9c2d5a3e8b7f1c04 │ MM01       │ BUY    │ LIMIT        │        200 │     149.50 │
│ 9a2b1c0488de4f6a8e3b2d1c7f5a9e60 │ TRADER01   │ BUY    │ LIMIT        │        100 │     149.50 │
└──────────────────────────────────┴────────────┴────────┴──────────────┴────────────┴────────────┘

[GW_ADMIN|ADMIN]> RESUME
RESUMED  3 symbol(s)

[GW_ADMIN|ADMIN]> SESSION_STATUS
  Session state     : CONTINUOUS
  Auto-scheduling   : ON

[GW_ADMIN|ADMIN]> VOLUME
┌────────────┬──────────────┬──────────────────┬────────┐
│ Symbol     │          Qty │            Value │ Trades │
├────────────┼──────────────┼──────────────────┼────────┤
│ AAPL       │        5,000 │      750,000.00  │     12 │
│ MSFT       │        3,200 │      576,000.00  │      8 │
├────────────┼──────────────┼──────────────────┼────────┤
│ TOTAL      │        8,200 │    1,326,000.00  │     20 │
└────────────┴──────────────┴──────────────────┴────────┘

[GW_ADMIN|ADMIN]> EXIT
ADMIN console GW_ADMIN disconnected.
```

### Relationship to the other operator tools

`pm-admin`, `pm-admin-cli`, and `ExchangeCommandClient` all share the
same `execute_command()` function.  Every command maps 1-to-1:

| Console (`pm-admin`)   | CLI (`pm-admin-cli`)     | Python API                             |
|------------------------|--------------------------|----------------------------------------|
| `HALT`                 | `halt`                   | `client.halt_all()`                    |
| `RESUME`               | `resume`                 | `client.resume_all()`                  |
| `HALT_SYM\|SYM=X`      | `halt-sym --sym X`       | `client.symbol_halt("X")`              |
| `RESUME_SYM\|SYM=X`    | `resume-sym --sym X`     | `client.symbol_resume("X")`            |
| `CANCEL_SYM\|SYM=X`    | `cancel-sym --sym X`     | `client.cancel_symbol("X")`            |
| `REOPEN\|SYM=X[\|PRICE=Y][\|DRY_RUN=1][\|NOTE=Z]` | `reopen --sym X [--price Y] [--dry-run] [--note Z]` | `client.force_uncross("X", price=Y, dry_run=..., note=Z)` |
| `KILL\|GW=X\|SYM=Y`    | `kill --gw X --sym Y`    | `client.kill_switch_gateway("X", symbol="Y")` (own gateway: `client.kill_switch`) |
| `KICK\|GW=X\|REASON=Z` | `kick --gw X --reason Z` | `client.gateway_kick("X", reason="Z")` |
| `QCANCEL\|GW=X\|SYM=Y` | `qcancel --gw X --sym Y` | `client.kill_switch_gateway("X", symbol="Y", quotes_only=True)` (own gateway: `client.quote_cancel`) |
| `BOOK\|SYM=X`          | `book --sym X`           | `client.book_depth("X")`               |
| `ORDERS\|GW=X`         | `orders --gw X`          | `client.order_list("X")`               |
| `LEVEL\|SYM=X[\|PRICE=Y]` | `level --sym X [--price Y]` | `client.price_level_orders("X", price=Y)` |
| `SYMBOLS`              | `symbols`                | `client.symbol_list()`                 |
| `POSITION\|GW=X[\|SYM=Y,...]` | `position --gw X [--sym Y,...]` | `client.position_snapshot("X")` + `client.quote_bootstrap("X")` |
| `SESSION\|STATE=X`     | `session --state X`      | `client.session_advance("X")`          |
| `SESSION_STATUS`       | `session-status`         | `client.session_status()`              |
| `SCHEDULE`             | `schedule`               | `client.session_schedule()`            |
| `GATEWAYS`             | `gateways`               | `client.gateway_list()`                |
| `VOLUME`               | `volume`                 | `client.volume()`                      |

Use `pm-admin` for interactive human-driven operations, `pm-admin-cli` for
scripting and automation, and `ExchangeCommandClient` for custom Python tooling.



## CLI tool (`pm-admin-cli`)

`pm-admin-cli` sends **one command per invocation** and exits.  It is designed
for shell scripts, CI/CD pipelines, and automation where you want the
exchange to be driven non-interactively.

```bash
poetry run pm-admin-cli --id ADMIN_CLI <subcommand> [options]
```

Exit code is **0** on success, **1** on failure (auth refused, engine
rejection, a gateway id that is not configured, timeout, or a lost engine
connection) and **2** on a usage error.  This makes it safe to use in
`set -e` shell scripts.

!!! note "One ADMIN id per running client"
    The engine refuses a second connection under an id that is already
    connected, so `pm-admin-cli` needs an ADMIN participant of its own while a
    `pm-admin` console runs: this page uses `GW_ADMIN` for the console and
    `ADMIN_CLI` for the CLI, both with `role: ADMIN` in `engine_config.yaml`
    (training chapter 01 configures both). Text output goes to a pipe or a
    file without colour codes.

### Global flags

| Flag | Default | Description |
|---|---|---|
| `--id GW_ID` | *(required)* | ADMIN gateway ID (must match `engine_config.yaml`; not one a running `pm-admin` holds) |
| `--push ADDR` | `tcp://127.0.0.1:5555` | Engine PULL socket address |
| `--sub ADDR` | `tcp://127.0.0.1:5556` | Engine PUB socket address |
| `--timeout MS` | `3000` | Ack wait timeout in milliseconds (at least 1) |
| `--format {text,json}` | `text` | Output format — `text` is the human-readable form shown throughout this page; `json` prints the same result as machine-readable JSON to stdout instead |

`--format json` works identically for **every** subcommand below — it is a
global flag handled once in the shared `execute_command` dispatcher, not a
per-command option. This is useful for scripting: pipe the output through
`jq` rather than parsing the text tables. `orders` and `position` print an
object carrying the engine's `status` (`OK`, `NOT_CONNECTED` or
`UNKNOWN_GATEWAY`) beside the list: `{"gateway_id", "status", "orders"}` and
`{"gateway_id", "status", "positions"}`.

```bash
pm-admin-cli --id ADMIN_CLI --format json volume | jq '.total_qty'
```

### Subcommands

#### `halt` — Exchange-wide halt

```bash
pm-admin-cli --id ADMIN_CLI halt
```
```
HALTED  3 symbol(s), 6 quote leg(s) cancelled
```
Requires `role: ADMIN`.  Exit code 0 if accepted, 1 if rejected.



#### `resume` — Lift the exchange-wide halt

```bash
pm-admin-cli --id ADMIN_CLI resume
```
```
RESUMED  3 symbol(s)
```
Requires `role: ADMIN`.



#### `halt-sym` — Halt trading on a single symbol

```bash
pm-admin-cli --id ADMIN_CLI halt-sym --sym AAPL
```
```
HALTED  AAPL  0 quote leg(s) cancelled
```
Halts only the specified symbol.  All other symbols continue trading.  Any
active MM quote legs for that symbol are cancelled.  The symbol remains halted
until `resume-sym` is called.  Requires `role: ADMIN`.

| Flag           | Required | Description    |
|----------------|----------|----------------|
| `--sym SYMBOL` | yes      | Symbol to halt |



#### `resume-sym` — Resume a single halted symbol

```bash
pm-admin-cli --id ADMIN_CLI resume-sym --sym AAPL
```
```
RESUMED  AAPL
```
Resumes a symbol halted by `halt-sym` **or** by an automatic circuit-breaker
trigger.  Requires `role: ADMIN`.

| Flag | Required | Description |
|---|---|---|
| `--sym SYMBOL` | yes | Symbol to resume |



#### `cancel-sym` — Cancel all resting orders for a symbol

```bash
pm-admin-cli --id ADMIN_CLI cancel-sym --sym AAPL
```
```
CANCEL_SYM OK  AAPL  orders=12  quotes=2
```
Cancels **every** resting order and active quote for `AAPL` across all
connected gateways.  This is an emergency book-clearing command — unlike
`kill`, which targets a single gateway, `cancel-sym` clears the entire
order book for one symbol regardless of who placed the orders.  The symbol
remains in its current halt state; no halt or resume is triggered.
Requires `role: ADMIN`.

| Flag           | Required | Description                   |
|----------------|----------|-------------------------------|
| `--sym SYMBOL` | yes      | Symbol whose orders to cancel |



#### `reopen` — Force a single symbol to uncross now

```bash
# Peek the indicative print WITHOUT changing any state:
pm-admin-cli --id ADMIN_CLI reopen --sym AAPL --dry-run
```
```
REOPEN DRY-RUN  AAPL  indicative=100.00 x 500  imbalance=BUY (200)
```
```bash
# Open at the naturally computed equilibrium (if any):
pm-admin-cli --id ADMIN_CLI reopen --sym AAPL
```
```
REOPEN OK  AAPL  printed=100.00 x 500  (indicative was 100.00 x 500)
```
```bash
# Assert an operator opening price (failed-auction recovery):
pm-admin-cli --id ADMIN_CLI reopen --sym AAPL --price 100.00 --note "manual open"
```
```
REOPEN OK  AAPL  printed=100.00 x 500  (indicative was no cross)
```
Force-uncrosses one symbol and **clears any halt in the same step**. This is
the hands-on recovery for a failed auction — one that discovered no price and
left the symbol closed with its orders untouched (see the recovery recipe
below). Whatever crosses at the chosen price executes with normal price-time
priority; residual interest stays resting.

- Omit `--price` to open at the naturally computed equilibrium. If the book
  has no crossing interest, nothing prints (the reply shows `nothing printed`)
  and you can retry with an asserted `--price`.
- Pass `--price` to assert an operator opening price when a failed auction
  discovered none. Whatever crosses at that price trades; the rest stays put.
- `--dry-run` peeks the indicative print via a read-only calculation and
  **mutates nothing** — no halt is cleared and no uncross runs. It is the
  on-demand way to see what would print for a halted or closed symbol, whose
  `auction.indicative` feed is otherwise silent. With `--price`, the peek
  reports the quantity that would cross at that asserted price.

Requires `role: ADMIN`.

| Flag           | Required | Description                                                   |
|----------------|----------|---------------------------------------------------------------|
| `--sym SYMBOL` | yes      | Symbol to reopen                                              |
| `--price PX`   | no       | Operator opening price; omit to use the computed equilibrium  |
| `--dry-run`    | no       | Peek the indicative print without changing any state          |
| `--note TEXT`  | no       | Reason string recorded on the admin monitor                   |



#### `kill` — Cancel all orders/quotes for a gateway

```bash
# All symbols
pm-admin-cli --id ADMIN_CLI kill --gw TRADER01

# Scoped to one symbol
pm-admin-cli --id ADMIN_CLI kill --gw TRADER01 --sym AAPL
```
```
KILL OK  TRADER01  orders=4  quotes=0
```

| Flag           | Required | Description                        |
|----------------|----------|------------------------------------|
| `--gw GW_ID`   | yes      | Target gateway to cancel for       |
| `--sym SYMBOL` | no       | Scope to one symbol (omit for all) |

For another gateway, `kill` sends the ADMIN kill switch
(`risk.kill_switch_gateway`): the audit trail names you, and the target need
not be connected. An id that is not configured is refused
(`REJECTED  Gateway not configured: X`, exit code 1) rather than acknowledged
with nothing cancelled. On your own gateway it is the self-service
`risk.kill_switch`.



#### `kick` — Forcefully disconnect a gateway

```bash
pm-admin-cli --id ADMIN_CLI kick --gw TRADER01
pm-admin-cli --id ADMIN_CLI kick --gw TRADER01 --reason "Compliance hold"
```

```
KICK OK  TRADER01
```

`kick` sends the ADMIN message `risk.gateway_kick` and waits for the engine's
answer. The engine ends the session, names you in the disconnect's reason
(`kicked by ADMIN_CLI: Compliance hold`, which clearing keeps as the
session's disconnect reason) and records the action on the admin monitor.
It refuses an id that is not configured (`REJECTED  Gateway not configured:
X`), one that is not connected (`REJECTED  Gateway not connected: X`), your
own id, and a caller without the ADMIN role; each exits with code 1 and
disconnects nothing. What happens to the target's orders depends on its
`disconnect_behaviour`; use `kill` to clear them.

| Flag            | Required | Description                              |
|-----------------|----------|------------------------------------------|
| `--gw GW_ID`    | yes      | Target gateway to disconnect             |
| `--reason TEXT` | no       | Reason recorded on the admin monitor and in the disconnect |



#### `qcancel` — Cancel a market-maker's active quote on one symbol

```bash
pm-admin-cli --id ADMIN_CLI qcancel --gw MM01 --sym AAPL
```
```
QCANCEL OK  MM01  AAPL
```
Cancels both bid and ask legs of the active quote.  Resting limit orders
are unaffected.  Use `kill` to also remove those.  For another gateway this
is the ADMIN kill switch limited to quotes, so the audit trail names you and
the market maker need not be connected; an id that is not configured is
refused with exit code 1.



#### `book` — Print the order-book snapshot for a symbol

```bash
pm-admin-cli --id ADMIN_CLI book --sym AAPL
```
```
┌──────────────────────────────────────────────────────┐
│               Order Book — AAPL                      │
├────────────┬────────────┬────────────┬───────────────┤
│   Bid Qty  │  Bid Price │  Ask Price │       Ask Qty │
├────────────┼────────────┼────────────┼───────────────┤
│        300 │     149.50 │     150.00 │           100 │
│        200 │     149.25 │     150.25 │           250 │
└────────────┴────────────┴────────────┴───────────────┘
  Last trade: 149.75 × 200
```



#### `orders` — List resting orders for a gateway

```bash
pm-admin-cli --id ADMIN_CLI orders --gw TRADER01
```

Works for a participant that is logged off: its stored orders are listed
after the line `TRADER01 is not connected (stored state shown)`. An id that is
not configured is refused with `REJECTED  Gateway not configured: X` and exit
code 1, so a typo cannot read as "no orders". Useful to confirm a `kill` took
effect:

```bash
pm-admin-cli --id ADMIN_CLI kill --gw TRADER01
pm-admin-cli --id ADMIN_CLI orders --gw TRADER01   # should print 'No resting orders'
```



#### `level` — Show per-order price-level composition

```bash
# Every resting order for the symbol, across every gateway
pm-admin-cli --id ADMIN_CLI level --sym AAPL

# Narrowed to a single price level
pm-admin-cli --id ADMIN_CLI level --sym AAPL --price 149.50
```
```
                              Price-level composition — AAPL @ 149.50
┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━┳━━━━━━━━┳━━━━━━━━━━━━━━┳━━━━━━━━━━━━┳━━━━━━━━━━━━┓
┃ ID                               ┃ Gateway    ┃ Side   ┃ Type         ┃  Remaining ┃      Price ┃
┡━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━╇━━━━━━━━╇━━━━━━━━━━━━━━╇━━━━━━━━━━━━╇━━━━━━━━━━━━┩
│ 66d5940cf1a74e0b9c2d5a3e8b7f1c04 │ MM01       │ BUY    │ LIMIT        │        200 │     149.50 │
│ 9a2b1c0488de4f6a8e3b2d1c7f5a9e60 │ TRADER01   │ BUY    │ LIMIT        │        100 │     149.50 │
└──────────────────────────────────┴────────────┴────────┴──────────────┴────────────┴────────────┘
```

Unlike `book`, which only ever reports the aggregate `{price, qty, count}`
per level, `level` lists every order that makes up the level — its id,
owning gateway, side, and remaining quantity — ordered by price and then by
arrival sequence within a price level, so time priority is visible directly.
Requires `role: ADMIN`; any other caller gets a `REJECTED` line instead of a
table.

| Flag            | Required | Description                                              |
|------------------|----------|------------------------------------------------------------|
| `--sym SYMBOL`   | yes      | Symbol to inspect                                          |
| `--price PRICE`  | no       | Narrow to orders resting at exactly this price (omit for the whole symbol) |



#### `symbols` — List all configured instruments

```bash
pm-admin-cli --id ADMIN_CLI symbols
```
```
     Configured      
     instruments     
┏━━━━━━┳━━━━━━━━━━━━┓
┃ #    ┃ Symbol     ┃
┡━━━━━━╇━━━━━━━━━━━━┩
│ 1    │ AAPL       │
│ 2    │ MSFT       │
│ 3    │ TSLA       │
└──────┴────────────┘
```



#### `session` — Request a session-phase transition

```bash
pm-admin-cli --id ADMIN_CLI session --state CONTINUOUS
```
```
SESSION  now CONTINUOUS
```

| Flag            | Required | Description                                                                                           |
|-----------------|----------|-------------------------------------------------------------------------------------------------------|
| `--state STATE` | yes      | Target state (case-insensitive): `PRE_OPEN` `OPENING_AUCTION` `CONTINUOUS` `CLOSING_AUCTION` `CLOSED` |

The engine answers every request on `session.transition_ack.<id>`. An invalid
transition is refused with its reason and exit code 1, for example
`SESSION  REJECTED  Invalid transition CONTINUOUS → CONTINUOUS (allowed:
CLOSED, CLOSING_AUCTION)`; nothing is published for it. A successful one is
also announced to everyone by the `session.state` broadcast.



#### `session-status` — Show current session state (read-only)

```bash
pm-admin-cli --id ADMIN_CLI session-status
```
```
  Session state     : CONTINUOUS
  Auto-scheduling   : ON
```
Returns the current phase without triggering any transition.  Useful for
monitoring scripts that need to know the exchange state before taking action.



#### `schedule` — Show the session-transition schedule

```bash
pm-admin-cli --id ADMIN_CLI schedule
```
```
                                     Session schedule                                      
┏━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━┳━━━━━━━┳━━━━━━━┳━━━━━━━┳━━━━━━━┳━━━━━┳━━━━━┳━━━━━━━━━━┓
┃ Phase                    ┃   Mon ┃   Tue ┃   Wed ┃   Thu ┃   Fri ┃ Sat ┃ Sun ┃ Holidays ┃
┡━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━╇━━━━━━━╇━━━━━━━╇━━━━━━━╇━━━━━━━╇━━━━━╇━━━━━╇━━━━━━━━━━┩
│ Pre-Open                 │ 09:00 │ 09:00 │ 09:00 │ 09:00 │ 09:00 │   — │   — │        — │
│ Opening Auction Start    │ 09:25 │ 09:25 │ 09:25 │ 09:25 │ 09:25 │   — │   — │        — │
│ Continuous Trading Start │ 09:30 │ 09:30 │ 09:30 │ 09:30 │ 09:30 │   — │   — │        — │
│ Closing Auction Start    │ 16:00 │ 16:00 │ 16:00 │ 16:00 │ 16:00 │   — │   — │        — │
│ Closing Auction End      │ 16:05 │ 16:05 │ 16:05 │ 16:05 │ 16:05 │   — │   — │        — │
└──────────────────────────┴───────┴───────┴───────┴───────┴───────┴─────┴─────┴──────────┘
```
One column per weekday plus **Holidays**, filled from the `schedule` block;
a dash means the exchange is `CLOSED` that day (no block resolves for it). The
times are in `locale.session_timezone`. If `sessions_enabled` is false in the
engine config, a message is printed before the table explaining that automatic
scheduling is disabled.



#### `gateways` — List all configured gateways

```bash
pm-admin-cli --id ADMIN_CLI gateways
```
```
                        Configured gateways                        
┏━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━┓
┃ ID           ┃ Role         ┃ Description          ┃ Connected  ┃
┡━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━┩
│ GW_ADMIN     │ ADMIN        │ Operator console     │    YES     │
│ MM01         │ MARKET_MAKER │ Market maker 1       │     no     │
│ TRADER01     │ TRADER       │ Proprietary desk 1   │     no     │
└──────────────┴──────────────┴──────────────────────┴────────────┘
```
Shows every gateway entry from `engine_config.yaml` with its role and
current connection status.  A gateway not listed in the config but that
somehow connected will not appear (it would have been rejected during auth).



#### `volume` — Show daily traded volume

```bash
pm-admin-cli --id ADMIN_CLI volume
```
```
                    Daily traded volume                    
┏━━━━━━━━━━━━┳━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━┓
┃ Symbol     ┃          Qty ┃            Value ┃   Trades ┃
┡━━━━━━━━━━━━╇━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━┩
│ AAPL       │        5,000 │       750,000.00 │       12 │
│ MSFT       │        3,200 │       576,000.00 │        8 │
│ TSLA       │        1,100 │       275,000.00 │        5 │
├────────────┼──────────────┼──────────────────┼──────────┤
│ TOTAL      │        9,300 │     1,601,000.00 │       25 │
└────────────┴──────────────┴──────────────────┴──────────┘
```
Counters reset automatically at the start of each trading day — on
the transition into `PRE_OPEN` — as well as when the engine restarts, so a
multi-day run (auto-scheduling or manual `SESSION|STATE=PRE_OPEN`) reports
each day's volume separately rather than an ever-growing cumulative total.



#### `position` — Show a gateway's net position and live quote

```bash
pm-admin-cli --id ADMIN_CLI position --gw MM_AAPL_01
```
```
AAPL
  Position : +500   Avg cost: 149.7500
  Quote    : bid 149.70  ask 149.90   spread 0.20   mid 149.800
```

Quote prices are printed at the symbol's scale (mid one place finer); the
average cost, a volume-weighted mean, keeps four decimals. An id that is not
configured is refused (`REJECTED  Gateway not configured: X`, exit code 1); a
logged-off gateway's stored position follows the line `X is not connected
(stored state shown)`.

Combines two independent engine queries into one row per symbol:

- **Position** — signed net quantity and volume-weighted average cost,
  from the engine's own fill ledger (`_gateway_positions`/`_gateway_avg_cost`
  in `engine/main.py`). Works for **any** gateway, not just a market maker —
  a `TRADER` or `MM` gateway ID is equally valid.
- **Quote** — the gateway's live resting bid/ask, if it currently has an
  active two-sided quote on that symbol, plus the derived spread and mid.
  A gateway with a position but no active quote (e.g. a `TRADER` that
  bought via limit orders) shows `(no active quote)` for that line.

Add `--sym` to narrow to one or more comma-separated symbols; a symbol with
neither a position nor an active quote is omitted from the result:

```bash
pm-admin-cli --id ADMIN_CLI position --gw MM_AAPL_01 --sym AAPL,MSFT
```

Machine-readable form (`--format json`):

```bash
pm-admin-cli --id ADMIN_CLI --format json position --gw MM_AAPL_01
```
```json
{
  "gateway_id": "MM_AAPL_01",
  "status": "OK",
  "positions": [
    {
      "symbol": "AAPL",
      "net_qty": 500,
      "avg_cost": 149.75,
      "bid_price": 149.7,
      "ask_price": 149.9,
      "spread": 0.2,
      "mid": 149.8
    }
  ]
}
```

This is the same `system.position_request`/`system.position_snapshot.{GW}`
message pair used by `POS|GW=<gateway_id>` on
[`pm-alf-console` and `pm-alf-gwy`](../../participant-guide/part-2-orders/010-the-trader-console.md#posgwgateway_id-query-another-gateways-position)
and by `GET /api/v1/admin/gateways/{gateway_id}/positions` on the [REST API](../../protocols-and-clients/part-2-specifications/060-rest-and-websocket.md) —
all four surfaces agree on the position figures, since they all read the
same engine ledger. The bid/ask/spread/mid addition here is specific to
`pm-admin-cli`'s `position` command.



### Shell scripting example

```bash
#!/bin/bash
set -e
ID="--id ADMIN_CLI"

# Halt the entire exchange while investigating
pm-admin-cli $ID halt

# Cancel all exposure and disconnect the offending participant. Both refuse
# an id that is not configured (exit 1), so a typo stops the script here, with
# the market still halted. kick also refuses a participant that is already
# logged off: drop "|| true" if that should stop the script too.
pm-admin-cli $ID kill --gw ROGUE01
pm-admin-cli $ID kick --gw ROGUE01 --reason "Automated risk breach" || true

# Confirm no orders remain
pm-admin-cli $ID orders --gw ROGUE01

# Resume when clear
pm-admin-cli $ID resume
```

```bash
#!/bin/bash
# Targeted: suspend one symbol and clear its book, keep everything else trading
set -e
ID="--id ADMIN_CLI"

# Halt only AAPL — MSFT and TSLA keep trading
pm-admin-cli $ID halt-sym --sym AAPL

# Clear all resting orders on AAPL across every participant
pm-admin-cli $ID cancel-sym --sym AAPL

# ... investigate ...

# Reopen AAPL when satisfied
pm-admin-cli $ID resume-sym --sym AAPL
```

```bash
#!/bin/bash
# Recover a failed auction: an opening/closing uncross that found no price
# leaves the symbol closed with its orders untouched. Reopen it by hand.
set -e
ID="--id ADMIN_CLI"

# 1. Peek what would print — the auction.indicative feed is silent for a
#    halted/closed symbol, so this on-demand read is the only view.
pm-admin-cli $ID reopen --sym AAPL --dry-run

# 2a. If an equilibrium exists, open at it:
pm-admin-cli $ID reopen --sym AAPL

# 2b. If it would not cross, assert an operator opening price instead:
pm-admin-cli $ID reopen --sym AAPL --price 100.00 --note "manual open"

# (Or abandon the book entirely and let it re-collect next phase:)
# pm-admin-cli $ID cancel-sym --sym AAPL
```



## `pm-index-cli` — Index Structural/Audit History Query Tool

`pm-index-cli` is a read-only command-line tool for querying the structural/
corporate-action audit JSONL files written by `pm-index`. It reads files
directly from disk — no running `pm-index` process is required. The one
exception is [`health`](#health-process-and-index-file-health), which pings
the running `pm-index` to confirm it is alive.

!!! note "Not for level or EOD history"
    `pm-index-cli` only exposes structural/audit records (`INIT`,
    `CORP_ACTION`, `ADD_CONSTITUENT`, `DELIST`). It has no `level` or `eod`
    subcommand. For index level ticks or daily OHLC history, use
    `pm-stats-cli index-snapshots` / `index-daily` instead, which reads from
    pm-stats' SQLite database. See
    [Statistics and Reporting](../../operator-market/part-2-measure-and-close/060-statistics-and-reporting.md#index-level-history).

```bash
pm-index-cli [--config PATH] [--data-dir DIR] [--format table|json|csv] [--no-header] COMMAND [options]
```

### Global options

| Option                      | Default        | Description                                                                                              |
|-----------------------------|----------------|----------------------------------------------------------------------------------------------------------|
| `--config PATH` / `-c PATH` | unset          | Path to `engine_config.yaml`; used to discover history file paths and index IDs automatically. Without it, the deployed compiled configuration is used instead |
| `--data-dir DIR`            | `data/indexes` | Fallback directory for history JSONL files, used only once an index ID is already known and its `history_file` isn't in the config. It does **not** help discover *which* indices exist |
| `--format table\|json\|csv` | `table`        | Output format                                                                                            |
| `--no-header`               | off            | Suppress header row (CSV only)                                                                           |

### Subcommands

| Subcommand | Purpose                                                               |
|------------|------------------------------------------------------------------------|
| `events`   | Structural events: `INIT`, `CORP_ACTION`, `ADD_CONSTITUENT`, `DELIST`, `REBALANCE` |
| `indices`  | List configured indices from `engine_config.yaml`                     |
| `health`   | Check the `pm-index` process and, with `--extended`, every index's state and history files |

The `events` subcommand accepts:

| Option                    | Description                                                                                 |
|---------------------------|-----------------------------------------------------------------------------------------------|
| `--index ID` / `-i ID`    | Index ID to query (repeatable); defaults to all indices in `--config`, or in the deployed compiled configuration if `--config` is omitted. If neither is available, `events` exits with an error (code 1) rather than falling back to `--data-dir` |
| `--days N`                | Return records from the last N days (mutually exclusive with `--from`)                      |
| `--from DATE_OR_TS`       | Start of time range: `YYYY-MM-DD` or ISO-8601 (mutually exclusive with `--days`)             |
| `--to DATE_OR_TS`         | End of time range: `YYYY-MM-DD` or ISO-8601 (default: now)                                   |
| `--limit N`               | Maximum rows per index                                                                        |
| `--type TYPE` / `-t TYPE` | Filter to one event type (repeatable): `INIT`, `CORP_ACTION`, `ADD_CONSTITUENT`, `DELIST`, `REBALANCE` |

### Output columns

**`events` subcommand:**

| Column        | Description                                                       |
|---------------|-----------------------------------------------------------------------|
| `ts`          | UTC timestamp                                                     |
| `index_id`    | Index identifier                                                  |
| `type`        | Event type: `INIT`, `CORP_ACTION`, `ADD_CONSTITUENT`, `DELIST`, or `REBALANCE` |
| `symbol`      | Affected symbol (empty for `INIT` and `REBALANCE` — a rebalance's affected symbol list isn't surfaced by this column in any `--format`) |
| `detail`      | Human-readable summary (e.g. `SPLIT 2:1`, `ref_price=195.0`)      |
| `old_divisor` | Divisor before adjustment (empty for `INIT`)                      |
| `new_divisor` | Divisor after adjustment (empty for `INIT`)                       |
| `level`       | Index level after the event                                       |

**`indices` subcommand:**

| Column         | Description                                     |
|----------------|--------------------------------------------------|
| `id`           | Index identifier                                |
| `description`  | Human-readable label                            |
| `history_file` | Path to the structural/audit JSONL file         |
| `state_file`   | Path to the divisor/last-price checkpoint file  |
| `constituents` | Comma-separated constituent symbol list         |

### Examples

**Corporate actions and constituent changes in the last 30 days:**

```bash
pm-index-cli --config engine_config.yaml events --days 30
```

**Only stock-split/dividend/issuance events, all time:**

```bash
pm-index-cli --config engine_config.yaml events --type CORP_ACTION --index EDU100
```

**Events as CSV for spreadsheet import:**

```bash
pm-index-cli --config engine_config.yaml --format csv events > index_events.csv
```

**Events as JSON for scripting:**

```bash
pm-index-cli --config engine_config.yaml --format json events --index EDU100 \
  | python3 -c "import json,sys; [print(r['ts'], r['type'], r['detail']) for r in json.load(sys.stdin)]"
```

**Date-range query on a specific index:**

```bash
pm-index-cli \
  --config engine_config.yaml \
  --format csv \
  events \
  --index EDU100 \
  --from 2026-05-01 \
  --to 2026-06-25 \
  > edu100_events.csv
```

**List all configured indices:**

```bash
pm-index-cli --config engine_config.yaml indices
```

```
id     | description            | history_file                                             | state_file                                            | constituents
-------+------------------------+----------------------------------------------------------+-------------------------------------------------------+---------------
EDU100 | EduMatcher broad index | /home/you/.local/share/edumatcher/indexes/EDU100_history.jsonl | /home/you/.local/share/edumatcher/indexes/EDU100_state.json | AAPL,MSFT,TSLA
TECH2  | Technology pair        | /home/you/.local/share/edumatcher/indexes/TECH2_history.jsonl  | /home/you/.local/share/edumatcher/indexes/TECH2_state.json  | AAPL,MSFT
```

The paths are shown resolved: a relative `data/indexes/...` in the
configuration lands under the data directory.

**Without a config file (direct path):**

```bash
pm-index-cli --format table --data-dir /var/edumatcher/indexes events \
  --index EDU100 \
  --days 30
```

### `health` — Process and index file health

Check that `pm-index` is alive and actually processing messages. By default
two fast checks run:

- **Process** — a `pm-index` process is running (found with `pgrep`).
- **ZMQ ping** — `pm-index` answers a ping on its health socket (port `5564`)
  with its current UTC time. The reply comes from the index process's own poll
  loop, so it proves the loop is running, not just that the process exists.

The file check is opt-in with `--extended`. It loads the configuration the
same way `events` does (`--config`, or the deployed compiled configuration),
then checks every configured index:

- **State file** — exists, is a JSON object, belongs to that index (its
  `index_id` matches), and can be opened for writing.
- **History file** — exists, its last record is a well-formed structural
  record (`INIT`, `CORP_ACTION`, `ADD_CONSTITUENT`, `DELIST` or `REBALANCE`
  with an integer `ts_ns`), and it can be opened for append. An empty history
  is fine.

Nothing is ever written to either file, and only the tail of each history file
is read, so the check stays fast however large the histories grow; it is still
bounded at 15 seconds so a stalled or network-mounted volume cannot hang the
command. Every failing file is reported, prefixed with its index ID. A
configuration with no indices is healthy, with nothing to check; a
configuration that cannot be loaded is a failure.

```bash
pm-index-cli health
pm-index-cli health --extended
pm-index-cli --config engine_config.yaml health --extended --verbose
pm-index-cli --format json health
pm-index-cli health --quiet
```

```text
pm-index process: OK - pm-index is running
index files:      OK - skipped (pass --extended to check state and history files)
index ZMQ ping:   OK - replied at 2026-10-17T14:23:37.797827+00:00
health: OK
```

**Options:**

| Option            | Description                                                                                            |
|-------------------|--------------------------------------------------------------------------------------------------------|
| `--extended`      | Also check every configured index's state and history files (up to 15 s)                              |
| `-v`, `--verbose` | List exactly which checks ran; with `--extended`, also print each index's file paths, history size, last record and last level |
| `-q`, `--quiet`   | Print nothing; report only through the exit code                                                       |

With `--extended --verbose` the report ends with the checks performed and one
block per index:

```text
Checks performed:
  pm-index process (pgrep):     yes
  ZMQ health ping:               yes
  Index state/history files:     yes

Index files:
  EDU100:
    state:       data/indexes/EDU100_state.json
    history:     data/indexes/EDU100_history.jsonl (3.2KB)
    last record: CORP_ACTION at 2026-07-08T09:31:12.004000+00:00
    last level:  1043.27
    state saved: 2026-07-08T15:59:59.812000+00:00
```

The exit code is `0` when healthy and `1` otherwise. With `--quiet` nothing is
printed — not even a configuration error under `--extended` — and the exit
code is the same. `--format json`
prints the same report as a JSON object; `csv` prints the same text as
`table`.

The health socket binds to `127.0.0.1:5564` by default, on the same
`EDUMATCHER_INDEX_BIND_HOST` as `pm-index`'s other two sockets; set
`EDUMATCHER_INDEX_HEALTH_PORT` to change the port, and
`EDUMATCHER_ENGINE_HOST` to change where `pm-index-cli` connects.

### No-row behaviour

| Format  | Output when no rows match              |
|---------|------------------------------------------|
| `table` | `No rows found.`                         |
| `json`  | `[]`                                     |
| `csv`   | Header row only (unless `--no-header`)   |

### Plotting index level history (Python)

!!! tip "Looking for the write-side tool?"
    `pm-index-cli` is read-only. To *apply* corporate actions or constituent
    changes to a running `pm-index` process, use `pm-index-admin-cli` — see
    the next section.

Level/EOD history is not in `pm-index-cli` — pull it from `pm-stats-cli`
instead:

```python
import subprocess, json, matplotlib.pyplot as plt

data = json.loads(
    subprocess.check_output([
        "pm-stats-cli", "index-daily",
        "--index-id", "EDU100",
        "--format", "json",
    ])
)

dates  = [r["date"]        for r in data]
closes = [r["close_level"] for r in data]

plt.figure(figsize=(10, 4))
plt.plot(dates, closes, marker="o")
plt.title("EDU100 — daily closing level")
plt.ylabel("Index level")
plt.xticks(rotation=45)
plt.tight_layout()
plt.savefig("edu100_history.png", dpi=150)
```



## `pm-index-admin-cli` — Index Corporate Action / Constituent Change CLI

`pm-index-admin-cli` is a one-shot command-line tool for applying corporate
actions (splits, cash dividends, share issuance/buy-backs) and constituent
changes (add/delist) to a running `pm-index` process. It talks directly to
`pm-index`'s PUSH/SUB sockets (default `tcp://127.0.0.1:5559` /
`tcp://127.0.0.1:5558`) — no `pm-engine` connection or `connect()`/auth
handshake is involved, since `pm-index`'s socket has no authentication.

```bash
pm-index-admin-cli --id OPS01 COMMAND [options]
```

### Subcommands

| Subcommand | Purpose                                                        |
|------------|-----------------------------------------------------------------|
| `split`    | Apply a stock split (`--index`, `--sym`, `--ratio N:M`)          |
| `dividend` | Apply a cash dividend (`--index`, `--sym`, `--amount`)           |
| `shares`   | Set shares outstanding — issuance or buy-back (`--index`, `--sym`, then `--new-shares` or `--delta`) |
| `add`      | Add a constituent (`--index`, `--sym`, `--shares`, `--price`)    |
| `delist`   | Remove a constituent (`--index`, `--sym`)                        |
| `history`  | Show recent structural/corp-action history for an index          |

Every mutating subcommand (`split`, `dividend`, `shares`, `add`, `delist`)
takes `--index` and `--sym`; `history` takes `--index` but no `--sym` (it has
its own `--from`/`--to`/`--types`/`--limit`). The global options below —
`--id`, `--format`, `--dry-run`, `--yes`, `--push`, `--sub`, `--timeout` —
belong to `pm-index-admin-cli` itself and must be given **before** the
subcommand name:

```bash
pm-index-admin-cli --id OPS01 --yes split --index EDU100 --sym AAPL --ratio 2:1
```

### Global options

| Flag          | Default                | Description                                            |
|---------------|-------------------------|----------------------------------------------------------|
| `--id`        | *(required)*            | Ack-routing label — not a credential; see the full chapter |
| `--push`      | `tcp://127.0.0.1:5559` | `pm-index` PULL socket address                          |
| `--sub`       | `tcp://127.0.0.1:5558` | `pm-index` PUB socket address                           |
| `--timeout`   | `3000`                  | Ack timeout in milliseconds                             |
| `--dry-run`   | off                     | Validate and print the outbound payload; do not send it |
| `-y`, `--yes` | off                     | Skip the confirmation prompt                             |
| `--format`    | `table`                 | Output format: `table` or `json`                        |

### Exit codes

| Code | Meaning                                                                    |
|------|------------------------------------------------------------------------------|
| `0`  | Accepted by `pm-index` (or `--dry-run` validated cleanly)                 |
| `1`  | Rejected by `pm-index`, ack timeout, or confirmation prompt declined       |
| `2`  | Usage error — bad flags or a client-side validation failure               |

Under the hood this tool is built on the same `ExchangeCommandClient` class
described below — specifically its `index_corp_action()`, `index_delist()`,
`index_add_constituent()`, and `index_history()` methods. For the full
subcommand reference, worked examples, and the confirmation-prompt/`--dry-run`
behaviour, see [Index Administration (`pm-index-admin-cli`)](../../operator-market/part-2-measure-and-close/080-index-administration.md).



## `ExchangeCommandClient`

`ExchangeCommandClient` lives in `src/edumatcher/commands/client.py` and is
importable as:

```python
from edumatcher.commands import ExchangeCommandClient, CommandTimeoutError
```

Each command method sends a two-frame ZMQ multipart message over the PUSH
socket and blocks on the SUB socket until the matching ack topic arrives or
the timeout elapses.  On timeout the method raises `CommandTimeoutError`.

`ExchangeCommandClient` is a **context manager** — use `with` to ensure
sockets are closed on exit.

### Constructor parameters

| Parameter    | Default                | Description                                                                |
|--------------|------------------------|----------------------------------------------------------------------------|
| `gw_id`      | *(required)*           | Gateway ID to authenticate as — must be configured in `engine_config.yaml` |
| `push_addr`  | `tcp://127.0.0.1:5555` | Engine PULL socket address                                                 |
| `pub_addr`   | `tcp://127.0.0.1:5556` | Engine PUB socket address                                                  |
| `index_pull_addr` | `tcp://127.0.0.1:5559` | `pm-index` PULL socket address, used by the `index_*` methods        |
| `index_pub_addr`  | `tcp://127.0.0.1:5558` | `pm-index` PUB socket address, used by the `index_*` methods         |
| `timeout_ms` | `3000`                 | Milliseconds to wait for an ack before raising `CommandTimeoutError`       |

### Usage example

```python
from edumatcher.commands import ExchangeCommandClient, CommandTimeoutError

with ExchangeCommandClient("GW_ADMIN") as client:
    auth = client.connect()
    if not auth["accepted"]:
        raise RuntimeError(f"Auth failed: {auth['reason']}")

    # ADMIN: halt, inspect, then resume
    try:
        result = client.halt_all()
        print(f"Halted {result['halted_symbols']} symbols, "
              f"cancelled {result['cancelled_quotes']} quote legs")

        orders = client.order_list("TRADER01")
        for o in orders:
            print(f"  {o['id'][:8]}  {o['symbol']}  {o['side']}  qty={o['remaining_qty']}")

        client.resume_all()
    except CommandTimeoutError as e:
        print(f"Engine did not respond: {e}")
# Sockets are closed automatically when the with-block exits.
```



## Command reference

| Command                         | Arguments                     | Auth required    | Underlying message                | Ack topic                                  |
|---------------------------------|-------------------------------|------------------|-----------------------------------|--------------------------------------------|
| `connect()`                     | —                             | —                | `system.gateway_connect`          | `system.gateway_auth.{GW}`                 |
| `disconnect()`                  | —                             | —                | `system.gateway_disconnect`       | *(none)*                                   |
| `halt_all()`                    | —                             | **ADMIN**        | `risk.circuit_breaker_halt_all`   | `risk.circuit_breaker_halt_all_ack.{GW}`   |
| `resume_all()`                  | —                             | **ADMIN**        | `risk.circuit_breaker_resume_all` | `risk.circuit_breaker_resume_all_ack.{GW}` |
| `kill_switch(target, symbol?)`  | target GW ID, optional symbol | none checked (the target's own message, L044) | `risk.kill_switch` | `risk.kill_switch_ack.{target}` |
| `quote_cancel(target, symbol)`  | target GW ID, symbol          | none checked (the target's own message, L044) | `quote.cancel`     | `quote.cancel_ack.{target}`     |
| `gateway_kick(target, reason?)` | target GW ID, optional reason | **ADMIN**        | `risk.gateway_kick`               | `risk.gateway_kick_ack.{GW}`               |
| `book_depth(symbol)`            | symbol                        | Any connected GW | `book.snapshot_request`           | `book.{SYMBOL}`                            |
| `order_list(target)` / `orders_reply(target)` | target GW ID  | Any connected GW | `order.orders_request`            | `order.orders.{target}`                    |
| `price_level_orders(sym, price?)` | symbol, optional price      | **ADMIN**         | `order.price_level_orders_request` | `order.price_level_orders.{GW}`           |
| `symbol_list()` / `tick_decimals(symbol)` | — / symbol      | Any connected GW | `system.symbols_request`          | `system.symbols.{GW}`                      |
| `session_advance(state)`        | target state string           | Any connected GW | `session.transition`              | `session.transition_ack.{GW}`              |
| `session_status()`              | —                             | Any connected GW | `system.session_state_request`    | `system.session_status.{GW}`               |
| `session_schedule()`            | —                             | Any connected GW | `system.session_schedule_request` | `system.session_schedule.{GW}`             |
| `gateway_list()`                | —                             | Any connected GW | `system.gateways_request`         | `system.gateways.{GW}`                     |
| `volume()`                      | —                             | Any connected GW | `system.volume_request`           | `system.volume.{GW}`                       |
| `position_snapshot(target)` / `positions_reply(target)` | target GW ID | Any connected GW | `system.position_request` | `system.position_snapshot.{target}` |
| `symbol_halt(symbol)`           | symbol                        | **ADMIN**        | `risk.symbol_halt`                | `risk.symbol_halt_ack.{GW}`                |
| `symbol_resume(symbol)`         | symbol                        | **ADMIN**        | `risk.symbol_resume`              | `risk.symbol_resume_ack.{GW}`              |
| `cancel_symbol(symbol)`         | symbol                        | **ADMIN**        | `risk.cancel_symbol`              | `risk.cancel_symbol_ack.{GW}`              |
| `force_uncross(symbol, price?, dry_run?, note?)` | symbol; optional price, dry-run flag, note | **ADMIN** | `risk.force_uncross`              | `risk.force_uncross_ack.{GW}`              |
| `kill_switch_gateway(target, note?, symbol?, quotes_only?)` | target GW ID; optional note, symbol, quotes-only | **ADMIN** | `risk.kill_switch_gateway` | `risk.kill_switch_gateway_ack.{GW}` |
| `kill_switch_global(note?)`     | optional note                 | **ADMIN**        | `risk.kill_switch_global`         | `risk.kill_switch_global_ack.{GW}`         |
| `reference_reload()`            | —                             | **ADMIN**        | `system.reference_reload`         | `system.reference_reload_ack.{GW}`         |
| `quote_bootstrap(target, symbol?)` | target GW ID, optional symbol | Any connected GW | `system.quote_bootstrap_request` | `system.quote_bootstrap.{target}`        |
| `index_history(index, from, to, types?)` | index ID, time range, optional type filter | — (no auth on `pm-index`'s socket) | `index.history_request` | `index.history.{GW}` |
| `index_corp_action(index, action, symbol, ...)` | index ID, action, symbol, action params | — | `index.corp_action` | `index.corp_action_ack.{GW}` |
| `index_delist(index, symbol)`   | index ID, symbol              | —                | `index.constituent_change`        | `index.constituent_change_ack.{GW}`        |
| `index_add_constituent(index, symbol, shares, price)` | index ID, symbol, shares, price | — | `index.constituent_change` | `index.constituent_change_ack.{GW}` |

`mass_cancel(target, symbol)` is a convenience alias for `kill_switch(target, symbol=symbol)` — same message and ack, not a separate command.
`kill_switch`, `mass_cancel` and `quote_cancel` are the participant's own
self-service messages: an operator acting on *another* gateway uses
`kill_switch_gateway` (with `symbol=` / `quotes_only=True`), which the engine
checks for the ADMIN role and records under the operator's id.

`order_list` and `position_snapshot` raise `CommandError` (`Gateway not
configured: X`) for an id that is not a participant; `orders_reply` and
`positions_reply` return the whole reply with its `status` instead.
`tick_decimals(symbol)` is the symbol's display scale from the engine's
symbol list (fetched once per client).

A reply addressed to the client's own id (`{GW}` in the last column) is
subscribed for the client's whole life; one keyed by a symbol or a target
(`{SYMBOL}`, `{target}`) is subscribed only while its request waits, so an
idle client never queues market data. Every request first drops whatever
queued since the last one.

The four `index_*` methods talk to `pm-index`'s PUSH/PUB pair (ports 5559/5558), not the engine's — see [Index Admin CLI — Why there is no connect() step](../../operator-market/part-2-measure-and-close/080-index-administration.md#why-there-is-no-connect-authentication-step) for why they carry no auth.

!!! warning "PUSH socket has no authentication"
    The engine does not verify *who* placed a message on the PUSH socket — it
    only checks the `gateway_id` field inside the payload.  ADMIN enforcement
    (halt/resume) is a role check inside the engine handler, not a transport-
    level control.  This is appropriate for a learning system running on
    localhost; a production venue would add TLS mutual authentication and
    signing.



## Command details

### `halt_all` — Exchange-wide circuit-breaker halt

```
Frame 0:  b"risk.circuit_breaker_halt_all"
Frame 1:  {"gateway_id": "GW_ADMIN"}
```

```python
client = ExchangeCommandClient("GW_ADMIN")
client.connect()

result = client.halt_all()
# result = {
#   "accepted": True,
#   "reason": "",
#   "halted_symbols": 4,
#   "halted_symbol_ids": ["AAPL", "MSFT", "GOOG", "TSLA"],
#   "cancelled_quotes": 12,
#   "cancelled_quote_order_ids": ["ORD-1", "ORD-2", "..."]
# }
print(f"Halted {result['halted_symbols']} symbols, cancelled {result['cancelled_quotes']} quote legs")
```

The engine sets every known symbol to `HALTED` with `halt_source = ADMIN`.
No timer is set, and the close does not lift it either: the halt stays until
`resume_all()` (or a per-symbol resume) is called, and shows as halted the next
trading day.

While halted:

- MARKET / FOK / IOC orders are rejected with `INSTRUMENT_HALTED`.
- LIMIT / ICEBERG orders are accepted and rest without matching.
- Quote submission is rejected.



### `resume_all` — Lift the exchange-wide halt

```
Frame 0:  b"risk.circuit_breaker_resume_all"
Frame 1:  {"gateway_id": "GW_ADMIN"}
```

```python
result = client.resume_all()
# result = {
#   "accepted": True,
#   "reason": "",
#   "resumed_symbols": 4,
#   "resumed_symbol_ids": ["AAPL", "MSFT", "GOOG", "TSLA"]
# }
print(f"Resumed {result['resumed_symbols']} symbols")
```

For each previously halted symbol the engine publishes
`circuit_breaker.resume.<SYMBOL>` with `halt_source = "ADMIN"`.  Normal order flow
and MM quote obligations resume immediately after the ack is received.



### `kill_switch` — Cancel all exposure for a gateway

```
Frame 0:  b"risk.kill_switch"
Frame 1:  {"gateway_id": "TRADER01", "symbol": ""}
```

```python
# Cancel everything for TRADER01
result = client.kill_switch("TRADER01")
# result = {
#   "accepted": True,
#   "reason": "",
#   "cancelled_orders": 7,
#   "cancelled_order_ids": ["ORD-1", "ORD-2", "..."],
#   "cancelled_quotes": 0,
#   "cancelled_quote_order_ids": []
# }
```

!!! note "Kill switch does not halt the gateway"
    Resting orders and quotes are cancelled but the gateway remains connected and
    can submit fresh orders immediately.  There is **no resume message** because
    nothing is halted.  To prevent the gateway from submitting new orders, follow
    up with `gateway_kick()`.



### `mass_cancel` — Cancel exposure for one symbol

```
Frame 0:  b"risk.kill_switch"
Frame 1:  {"gateway_id": "TRADER01", "symbol": "AAPL"}
```

```python
result = client.mass_cancel("TRADER01", "AAPL")
# result = {"accepted": True, "cancelled_orders": 3,
#           "cancelled_order_ids": ["ORD-1", "ORD-2", "ORD-3"],
#           "cancelled_quotes": 2,
#           "cancelled_quote_order_ids": ["ORD-4", "ORD-5"]}
```

Identical to `kill_switch` with a symbol argument.  Only orders and quotes
for `TRADER01` on `AAPL` are affected.



### `quote_cancel` — Cancel a market-maker's quote for one symbol

```
Frame 0:  b"quote.cancel"
Frame 1:  {"gateway_id": "MM01", "symbol": "AAPL"}
```

```python
result = client.quote_cancel("MM01", "AAPL")
# result = {"accepted": True, "quote_id": "MM01-AAPL-..."}
```

Cancels both the bid and ask legs of the active quote.  Resting limit orders
submitted outside the quote mechanism are unaffected.  Use `mass_cancel` to
also remove non-quote limit orders.



### `gateway_kick` — Forcefully disconnect a gateway

```
Frame 0:  b"risk.gateway_kick"
Frame 1:  {"gateway_id": "GW_ADMIN", "target_gateway_id": "TRADER01",
           "note": "Compliance hold", "command_id": "cmd-..."}
```

```python
result = client.gateway_kick("TRADER01", reason="Compliance hold")
# result = {"accepted": True, "target_gateway_id": "TRADER01",
#           "reason": "", "command_id": "cmd-..."}
```

The engine applies the gateway's configured `disconnect_behaviour`:

| Behaviour            | Effect                                                          |
|----------------------|-----------------------------------------------------------------|
| `LEAVE_ALL`          | Session marked disconnected, all orders and quotes left resting |
| `CANCEL_QUOTES_ONLY` | Quotes cancelled, limit orders left resting                     |
| `CANCEL_ALL`         | All quotes and orders cancelled                                 |

The ack follows the disconnect's effects, so `gateway_list()` called after it
shows the target with `connected: False`. The disconnect broadcast
(`system.gateway_bye.TRADER01`) carries `kicked by GW_ADMIN: Compliance hold`
as its reason, and an `admin.action` record (`gateway.kick`) names the caller.
`accepted` is `False`, with nothing disconnected, for an id that is not
configured (`Gateway not configured: X`), one that is not connected
(`Gateway not connected: X`), the caller's own id, or a caller that is not an
ADMIN.



### `book_depth` — L1 / L2 order-book snapshot

```
Frame 0:  b"book.snapshot_request"
Frame 1:  {"symbol": "AAPL"}
```

```python
book = client.book_depth("AAPL")
# book = {
#   "symbol": "AAPL",
#   "tick_decimals": 2,
#   "ts_ns": 1784500215390000000,
#   "bids": [{"price": 149.50, "qty": 300, "count": 2}, ...],
#   "asks": [{"price": 150.00, "qty": 100, "count": 1}, ...],
#   "last_price": 149.75,
#   "last_qty": 200,
#   "last_buy_price": 149.75,
#   "last_sell_price": 149.50,
#   "recent_trades": [...]
# }

best_bid = book["bids"][0] if book["bids"] else None
best_ask = book["asks"][0] if book["asks"] else None
print(f"AAPL  {best_bid['price']} x {best_bid['qty']}  /  {best_ask['price']} x {best_ask['qty']}")
```

Returns the same payload as the live `book.{SYMBOL}` subscription but on demand
rather than waiting for the next change.  Useful for a one-shot dashboard or
a pre-trade sanity check.

!!! tip "Real-time L1/L2 feed"
    For a continuous feed, subscribe directly to `book.AAPL` on the PUB socket
    (port 5556) rather than polling with `book_depth`.  The engine publishes a
    new snapshot after every state-changing event.



### `order_list` — Inspect a gateway's resting orders

```
Frame 0:  b"order.orders_request"
Frame 1:  {"gateway_id": "TRADER01"}
```

```python
orders = client.order_list("TRADER01")
for o in orders:
    print(f"  {o['id'][:8]}  {o['symbol']}  {o['side']}  {o['order_type']}  "
          f"qty={o['remaining_qty']}/{o['quantity']}  price={o['price']}")
```

Returns all resting (unfilled, non-cancelled) orders across all symbols for the
target gateway, connected or not, and raises `CommandError` (`Gateway not
configured: X`) for an id that is not a participant.  Useful for confirming
that a `kill_switch` or `mass_cancel` took effect.  `client.orders_reply("X")`
returns the whole reply instead: `gateway_id`, `orders` and the engine's
`status` (`OK`, `NOT_CONNECTED` or `UNKNOWN_GATEWAY`).



### `price_level_orders` — Per-order price-level composition

```
Frame 0:  b"order.price_level_orders_request"
Frame 1:  {"gateway_id": "GW_ADMIN", "symbol": "AAPL", "price": 149.50}
```

```python
result = client.price_level_orders("AAPL", price=149.50)
# result = {
#   "symbol": "AAPL",
#   "price": 149.50,
#   "rejected": False,
#   "orders": [
#     {"id": "66d5940c-...", "gateway_id": "MM01", "symbol": "AAPL",
#      "side": "BUY", "order_type": "LIMIT", "remaining_qty": 200,
#      "price": 149.50, "arrival_seq": 4021, ...},
#     {"id": "9a2b1c04-...", "gateway_id": "TRADER01", "symbol": "AAPL",
#      "side": "BUY", "order_type": "LIMIT", "remaining_qty": 100,
#      "price": 149.50, "arrival_seq": 4088, ...},
#   ]
# }
for o in result["orders"]:
    print(f"  {o['id'][:8]}  {o['gateway_id']}  {o['side']}  qty={o['remaining_qty']}")
```

`book_depth` aggregates every order at a price into one `{price, qty,
count}` row — it cannot say *whose* orders make up that quantity, or in what
order they would fill. `price_level_orders` answers exactly that: it returns
one record per resting order, across every gateway (not just the caller's
own — this is the one query in the table above that is ADMIN-restricted for
that reason), sorted by price and then by `arrival_seq` within a price level
so time priority reads directly off the list.

Omit `price` to return every resting order for the symbol, across all price
levels, in the same price-then-arrival order. A `price` that matches no
resting order returns `{"rejected": False, "orders": []}` — an empty result
is not the same as a rejection.

For a non-ADMIN caller or an unknown symbol, the engine replies with
`rejected: True`, a `reason` string, and an empty `orders` list rather than
timing out or raising:

```python
result = client.price_level_orders("AAPL")   # called as a non-ADMIN gateway
# result = {"rejected": True, "reason": "...ADMIN...", "orders": []}
```

!!! tip "Where this comes from"
    This command exists to answer "what actually makes up this price level"
    when the aggregate `book.{SYMBOL}` view isn't enough to diagnose an
    anomaly — e.g. distinguishing a market maker's seeded quote leg from an
    ordinary trader's resting limit order sitting at the same price.



### `symbol_list` — Discover configured instruments

```
Frame 0:  b"system.symbols_request"
Frame 1:  {"gateway_id": "GW_ADMIN"}
```

```python
symbols = client.symbol_list()
print("Configured symbols:", symbols)
# ["AAPL", "MSFT", "TSLA", "GOOG"]
```

Returns the list of symbols the engine was started with.  Useful at startup to
drive iteration over all instruments (e.g. request a book snapshot for each).



### `session_advance` — Manually drive the trading day

```
Frame 0:  b"session.transition"
Frame 1:  {"to_state": "CONTINUOUS"}
```

```python
result = client.session_advance("CONTINUOUS")
# result = {"state": "CONTINUOUS", "prev_state": "OPENING_AUCTION"}
```

Valid state transitions:

```mermaid
stateDiagram-v2
    [*] --> PRE_OPEN
    PRE_OPEN --> OPENING_AUCTION
    PRE_OPEN --> CONTINUOUS
    OPENING_AUCTION --> CONTINUOUS
    CONTINUOUS --> CLOSING_AUCTION
    CONTINUOUS --> CLOSED
    CLOSING_AUCTION --> CLOSED
    CLOSED --> PRE_OPEN
```

Two transitions skip a phase on purpose: `PRE_OPEN → CONTINUOUS` (no
opening auction) and `CONTINUOUS → CLOSED` (no closing auction). And
`CLOSED` is not terminal — `CLOSED → PRE_OPEN` starts the next trading day,
which is how a multi-day auto-scheduled run (and the daily volume-counter
reset above) keeps going without restarting the engine.

An **accepted** transition is confirmed by the `session.state` broadcast,
which carries the *actual* new state — check `result["state"]` to verify it.
An **invalid** transition (one not allowed from the current state) publishes
no `session.state` broadcast. The legacy `session_advance()` client does not
request an addressed acknowledgement, so it blocks until `--timeout` and
then raises `CommandTimeoutError`. By contrast, the REST
`POST /api/v1/admin/session/transition` endpoint waits for the engine's
addressed rejection and returns `409 TRANSITION_REJECTED` with its reason.



## Full ADMIN operator workflow

The example below shows a complete emergency halt-and-resume sequence using
the command client:

```python
from edumatcher.commands import ExchangeCommandClient, CommandTimeoutError

client = ExchangeCommandClient("GW_ADMIN")

# 1. Connect
auth = client.connect()
assert auth["accepted"], f"Auth failed: {auth['reason']}"
print("Connected as ADMIN")

# 2. Inspect the market before halting
symbols = client.symbol_list()
for sym in symbols:
    book = client.book_depth(sym)
    bids = book.get("bids", [])
    asks = book.get("asks", [])
    bid_str = f"{bids[0]['price']} x {bids[0]['qty']}" if bids else "—"
    ask_str = f"{asks[0]['price']} x {asks[0]['qty']}" if asks else "—"
    print(f"  {sym:6}  bid={bid_str}  ask={ask_str}")

# 3. Halt all trading (e.g. technology incident detected)
result = client.halt_all()
print(f"HALT: {result['halted_symbols']} symbols halted, "
      f"{result['cancelled_quotes']} quotes cancelled")

# 4. Cancel all exposure for the affected participant (the ADMIN kill
#    switch: refused for an id that is not configured, recorded under yours)
result = client.kill_switch_gateway("TRADER01", note="Compliance review")
assert result["accepted"], result["reason"]
print(f"Kill switch TRADER01: {result['cancelled_orders']} orders cancelled")

# 5. Kick the affected gateway (refused, with a reason, if it is not connected)
result = client.gateway_kick("TRADER01", reason="Compliance review")
print(f"Kick TRADER01: {'done' if result['accepted'] else result['reason']}")

# 6. Verify TRADER01 has no remaining orders
remaining = client.order_list("TRADER01")
assert not remaining, f"Unexpected orders: {remaining}"

# 7. Resume when the all-clear is given
result = client.resume_all()
print(f"RESUME: {result['resumed_symbols']} symbols resumed")
```



## Extending the framework

To add a new command:

1. **Define the raw message** in `src/edumatcher/models/message.py` (a
   `make_<command>_msg` helper and an ack helper).
2. **Handle it in the engine** (`src/edumatcher/engine/main.py`) — add a
   `_handle_<command>` method and wire it into the dispatch `elif` chain.
3. **Add the ack topic prefix** to `_ACK_SUB_PREFIXES` at the top of
   `src/edumatcher/commands/client.py`.
4. **Add the method** that calls `self._send(frames)` and
   `self._recv(ack_prefix)`.
5. **Add tests** in `tests/test_commands.py`.
6. **Document it here** with a command-reference row and a detail section.



## See also

**In this book:**

- [Risk Controls](../../operator-market/part-1-open-the-market/040-risk-controls.md) — how halt state affects order matching
- [Configuration — Role Privileges](../part-2-configure/010-the-configuration-workflow.md#role-privileges) — the permissions matrix
- [Auctions & Scheduling](../../operator-market/part-1-open-the-market/030-sessions-and-scheduling.md) — valid session-state transitions

**Participant Guide:**

- [The Trader Console (`pm-alf-console`)](../../participant-guide/part-2-orders/010-the-trader-console.md) — participant-facing CLI commands (TRADER / MM role)

**Protocols and Clients:**

- Messages — raw frame format for every message
