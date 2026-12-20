# EduMatcher MCP server

An [MCP](https://modelcontextprotocol.io) server that lets an AI agent research
and trade on an EduMatcher exchange through the `pm-api-gwy` REST and
WebSocket API. It is a standalone package. It talks only to the gateway's
public HTTP interface, so it does not import `edumatcher`.

- **Session login:** the agent calls `connect(api_key=...)` once. The key is
  validated, kept in process memory for the MCP session, and never written to
  disk. `disconnect` clears it.
- **Transport:** stdio. The MCP client starts one server process per session.
- **Scope:** trading (orders, OCO, combos, positions, fills), market data
  (book, trades, OHLC, index levels, news, companies, reference data), clearing
  and audit. Admin and market-maker quoting endpoints are deliberately not
  exposed: every request, from a typed tool or `call_api`, must be an endpoint
  of the catalogue below, and an id is sent as one escaped path segment, so an
  id such as `../admin/market/halt` cannot reach another endpoint. A trader key sees its own clearing data; exchange-wide clearing
  views and all audit endpoints need an `ADMIN`-role key (otherwise
  `ROLE_DENIED`). Most audit reads need a `snapshot_id` from
  `POST /api/v1/audit/snapshots`; the `market-analyst` skill describes the
  workflow.
- **Live events:** with `connect(stream=True)` (the default), background
  readers on `/ws/private` and `/ws/market-data` buffer events. The agent
  polls them with `get_events(since=cursor, wait_seconds=...)`. Cursors
  continue across reconnects, and lost events are reported (`dropped`,
  `stream.gap`, `cursor_reset`) rather than hidden.

## Install

```bash
cd mcp
python3.14 -m venv .venv
.venv/bin/pip install -e . --group dev
.venv/bin/pytest
```

## Configure an MCP client

VS Code (`.vscode/mcp.json`):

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

Claude Desktop / Claude Code use the same command under `"mcpServers"`.
`EDUMATCHER_API_URL` only sets the default `base_url` for `connect`. The API
key is never configured here; the agent asks the user for it at the start of a
session.

API keys and gateway ports come from `api_gateways.<name>.credentials` in the
deployed `engine_config.json` (for example, `pm-config-deploy --example
s300-sim` creates `TRADER01`–`TRADER10`, `MM01` and `OPS01`).

## Tools

| Group | Tools |
|---|---|
| Session | `connect`, `disconnect`, `whoami` |
| Market | `market_overview`, `list_symbols`, `get_reference`, `get_company`, `get_book`, `get_news`, `get_trades`, `get_price_history`, `get_index_history` |
| Account | `get_positions`, `list_orders`, `get_order`, `get_fills` |
| Trading | `place_order`, `amend_order`, `replace_order`, `cancel_order`, `cancel_all`, `place_oco`, `cancel_oco`, `place_combo`, `cancel_combo` |
| Events | `stream_subscribe`, `get_events`, `stream_status` |
| Everything else | `list_endpoints`, `call_api` (whitelisted to the catalogue) |

Order tools wait for the engine's reply (`?wait=ack`). Success is
`accepted: true`; a reply can carry `status: "ACKED"` with `accepted: false`
and a `reject_code`.

## Skills

`skills/` holds agent skills that teach an agent how to use the tools:

- `market-analyst`: answers questions about symbols, companies, indexes, news
  and market state. It never places orders, so a read-only key is enough
  (`connect` reports `read_only: true`); the clearing and audit questions
  need a trader or ADMIN key.
- `order-ops`: covers order mechanics, including all order types,
  amend/replace/cancel, OCO brackets, combos and reading rejects. Needs a
  trader key.
- `ai-trader`: runs a disciplined observe → decide → act → verify loop with a
  mandate and risk rules. Needs a trader key.

Install them by copying or symlinking each directory where your agent looks
for skills, e.g. `~/.copilot/skills/` (GitHub Copilot), `~/.claude/skills/`
(Claude Code) or a repository's `.github/skills/`.

## Endpoint catalogue

`src/edumatcher_mcp/catalog.json` lists the endpoints any tool may reach, with
their parameters and request-body fields. It
is generated from the gateway's spec and must be regenerated when the REST
contract changes (after `make openapi` in the repository root):

```bash
.venv/bin/python scripts/sync_catalog.py          # rewrite
.venv/bin/python scripts/sync_catalog.py --check  # used by the tests
```
