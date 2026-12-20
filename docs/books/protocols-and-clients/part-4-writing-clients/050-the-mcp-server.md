# The MCP Server: AI Agents as Clients

!!! note "Learning objectives"
    After reading this chapter you will understand:

    - what the EduMatcher MCP server is and which gateway it talks to
    - how to install it and register it with an MCP client
    - which API key an agent needs for which tools
    - how an agent reads live events without losing its place
    - what the server prevents an agent from doing, and what it does not


## What it is

The [Model Context Protocol](https://modelcontextprotocol.io) (MCP) lets an AI
agent call *tools* that a separate program provides. The package in `mcp/`
is such a program for EduMatcher: an MCP server whose tools research the
market and trade on it. It is a client of `pm-api-gwy` like any other. It
uses only the gateway's public REST and WebSocket API (see
[REST and WebSocket](../part-2-specifications/060-rest-and-websocket.md)),
and it does not import the `edumatcher` package.

The MCP client (an editor or a desktop assistant) starts one server process
per session and talks to it over stdio. The agent logs on once with
`connect(api_key=...)`. The server checks the key with the gateway, keeps it
in memory for the session and never writes it to disk; `disconnect` forgets
it.

The package is not published to PyPI. It lives in the repository beside the
exchange and is installed from a checkout.


## Install

The server needs Python 3.14. From the repository root:

```bash
make mcp-check
```

That creates `mcp/.venv`, installs the package with its development tools,
and runs its tests and checks. The command an MCP client starts is then
`mcp/.venv/bin/edumatcher-mcp`. Without `make`:

```bash
cd mcp
python3.14 -m venv .venv
.venv/bin/pip install -e . --group pyproject.toml:dev
```


## Register it with an MCP client

VS Code reads `.vscode/mcp.json`:

```json
{
  "servers": {
    "edumatcher": {
      "type": "stdio",
      "command": "/absolute/path/to/EduMatcher/mcp/.venv/bin/edumatcher-mcp",
      "env": { "EDUMATCHER_API_URL": "http://127.0.0.1:8080" }
    }
  }
}
```

Other clients take the same command and environment under `"mcpServers"`.
`EDUMATCHER_API_URL` only sets the default gateway address for `connect`. The
API key is not configured here: the agent asks the user for it when a session
starts.


## Which key

API keys and gateway ports come from `api_gateways.<name>.credentials` in the
deployed configuration. `pm-config-deploy --example s300-sim`, for example,
puts `TRADER01` to `TRADER10`, `MM01` and `OPS01` on the `desk` gateway at
port 8080.

| Key | What the agent can do |
|---|---|
| Trader | Market data, its own orders, fills and positions, its own clearing data |
| ADMIN (`OPS01`) | All of the above, plus exchange-wide clearing views and every audit endpoint |
| Read-only (`dashboards`) | Market data, reference data, news and history; no orders, no account tools and no private event feed. `connect` reports `read_only: true`, and order tools refuse at once without calling the gateway |

Give an agent the least key that answers the question. An ADMIN key lets it
read every participant's orders and positions, even though the server offers
no admin *action* (see [What the server prevents](#what-the-server-prevents)).


## The tools

| Group | Tools |
|---|---|
| Session | `connect`, `disconnect`, `whoami` |
| Market | `market_overview`, `list_symbols`, `get_reference`, `get_company`, `get_book`, `get_news`, `get_trades`, `get_price_history`, `get_index_history` |
| Account | `get_positions`, `list_orders`, `get_order`, `get_fills` |
| Trading | `place_order`, `amend_order`, `replace_order`, `cancel_order`, `cancel_all`, `place_oco`, `cancel_oco`, `place_combo`, `cancel_combo` |
| Events | `stream_subscribe`, `get_events`, `stream_status` |
| Everything else | `list_endpoints`, `call_api` |

Each tool's description is the agent's documentation, so it says which
fields an order type needs and what a reply means. Two rules matter most:

- **Order tools wait for the engine's reply** (`?wait=ack`). Success is
  `accepted: true`. A reply can carry `status: "ACKED"` with
  `accepted: false` and a `reject_code`, and an accepted order is not a
  filled one.
- **A combo carries leg risk.** `place_combo` sends an all-or-none combo, but
  AON only guards the entry: one leg can fill later while another does not.
  See [Known Limitations](../../reference-manual/90-backmatter/020-known-limitations.md).

`call_api` reaches the endpoints that `list_endpoints` lists, each with its
parameters and request-body fields: clearing,
audit, history and the rest of the trading and market API. Most audit reads
need a `snapshot_id` from `POST /api/v1/audit/snapshots`; the tool
description gives the steps.


## Live events

With `connect(stream=True)`, the default, the server opens two WebSockets:
`/api/v1/ws/private` for the agent's own order events (`order.ack`,
`order.fill`, `order.amended`, `order.cancelled` and the OCO and combo acks;
a refused order is an `order.ack` with `accepted: false`) and
`/api/v1/ws/market-data`
for the session, circuit-breaker and news channels plus whatever
`stream_subscribe` adds (`book`, `trades`, `depth`, `auction`, per symbol or
for all). Each event gets a local `cursor`, and the agent polls:

```text
get_events(since=0, wait_seconds=10)        -> events, next_cursor = 41
get_events(since=41, wait_seconds=10)       -> only what arrived since
```

`wait_seconds` (at most 60) waits until something arrives, and `limit` is
1 to 1 000. Cursors continue across `disconnect` and `connect`, so an agent
can keep its cursor through a reconnect.

The private and market buffers are separate, so a burst of market data
cannot push out the agent's own fills, but each holds 2 000 events and drops
the oldest when it is full. Lost events are reported, not hidden:

| In the reply | Meaning |
|---|---|
| `dropped: ["private"]` | That feed's full buffer evicted events after `since` |
| a `stream.gap` event with `missed: N` | The gateway dropped N private events for a slow socket (its `stream_seq` jumped) |
| an `orders.snapshot` event | The private socket reconnected: the agent's orders and positions as the engine holds them |
| `cursor_reset: true` | `since` came from an earlier server process; the events start again from the oldest kept |

After any of these the agent rebuilds its view with `list_orders` and
`get_positions`.

`stream_status` shows each feed's state. A feed whose API key the gateway
refuses stays down. When the gateway refuses the socket for another reason,
for example because the engine refused the logon, `error` quotes that reason
and the server keeps retrying, with a backoff of up to 10 s, as it does after
a network error.


## What the server prevents

- **No admin or quoting endpoint.** Every request, from a typed tool or from
  `call_api`, must be an endpoint of the server's catalogue, which leaves out
  `/api/v1/admin/*`, the market-maker `/api/v1/quotes` endpoints and the
  non-trader bootstrap endpoints. An id is sent as one escaped path segment,
  so an `order_id` such as `../admin/market/halt` stays an (unknown) order
  id and the gateway answers 404.
- **No key on disk.** The key lives in the server process for one session.

What it does not prevent: anything the key itself allows on the endpoints it
does expose. An agent with a trader key can place, amend and cancel that
trader's orders and `cancel_all` of them. Decide in the agent's instructions
(the `ai-trader` skill below asks for a mandate) whether it may act alone or
must confirm each order.


## Skills

`mcp/skills/` holds three agent skills that teach an agent to use the tools:

- `market-analyst`: answers questions about symbols, companies, indexes,
  news and the market state, and never places orders.
- `order-ops`: order mechanics, including every order type, amend, replace
  and cancel, OCO brackets, combos and reading rejects.
- `ai-trader`: a trading loop (observe, decide, act, verify) under a mandate
  and risk rules agreed with the user.

Copy or link each directory to where your agent looks for skills, for
example `~/.claude/skills/` for Claude Code, `~/.copilot/skills/` for GitHub
Copilot, or a repository's `.github/skills/`.


## Keeping it in step with the gateway

The catalogue in `mcp/src/edumatcher_mcp/catalog.json` is generated from the
committed REST contract `spec/rest/openapi.json`. `make openapi` regenerates
both. `make _check` and CI fail when the catalogue no longer matches the
contract, and CI runs the server's own tests and type checks (`make
mcp-check` locally).
