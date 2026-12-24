# edumatcher-mcp Review: 2026-12 (post-1.0.0)

**Scope:** `mcp/` at `f0b88e1` (edumatcher-mcp 0.1.0, beside EduMatcher
1.0.0rc2): `src/edumatcher_mcp/server.py` (645 lines, the MCP tools),
`stream.py` (192, the WebSocket readers and event buffer), `client.py` (59,
the REST client), `catalog.py` (56, the `call_api` whitelist),
`catalog.json` (generated), `scripts/sync_catalog.py` (105),
`tests/test_server.py` (217), the three skills under `skills/` and
`README.md`. The package does not import `edumatcher`; it talks only to
`pm-api-gwy`. The gateway's routers, schemas and WebSocket handlers were
read where they decide what a tool does (`api_gateway/routers/ws.py`,
`routers/reference.py`, `routers/admin.py`, `sessions.py`, `events.py`,
`schemas.py`, `spec/rest/openapi.json`), not reviewed as code of their own.

**Focus:** correctness, edge cases, performance, and whether the docstrings
(which are the agent's documentation), the server instructions, the skills
and the README say what the code and the gateway do.

**Previous work:** none. No earlier design document or review of the MCP
server exists, and no book chapter mentions it.

**Method:** every line of the scope was read. *(repro)* findings were
reproduced in a scratch virtualenv (`mcp>=2.3` resolved to 2.4.0) by calling
the real tool functions with an `httpx.MockTransport` that records each
request, or the real `EventStream` with events recorded through its own
`_record`. *(measured)* means timed on this host. The rest is by inspection,
with line numbers. The package's own checks were run: 5 tests pass,
`sync_catalog.py --check` passes, mypy `--strict`, pyright strict, black and
flake8 are clean.

Status: **WP-MCP01–08 done and committed** (2026-12-20, `7772e5d`). Q1–Q3
taken as recommended. `make mcp-check` green with 74 tests (5 before the
review). Beyond the plan: the gateway's own combo texts (WP-MCP03), a feed
counts as connected only after `authenticated` (WP-MCP04), and the WP-MCP04
follow-up found in WP-MCP05. **WP-MCP09** (release on PyPI, Q3(b)) added
2026-12-20, planned after 1.0.0; Q4 and Q5 decided the same day.

---

## Delivery rule: test first

Every WP follows true TDD:

1. Add one or more tests that express the externally observable behaviour
   the WP must deliver: the request a tool sends (method, raw path, query,
   body), the `ToolError` text, the `get_events` result, the feed status.
2. Run the focused test command and record the expected failure. The test
   must fail because the behaviour is absent, not because of an import,
   fixture or assertion mistake.
3. Implement the smallest production change that makes those tests pass.
4. Add the boundary and regression cases discovered on the way.
5. Run `mcp/tests` (`pytest`), `scripts/sync_catalog.py --check`, mypy and
   pyright strict, black and flake8 inside `mcp/`. Do not start the next WP
   with a known failing test.

Tests are not backfilled after an implementation. A defect found while
working a WP becomes a failing regression test before its fix is written.
One WP at a time; stop after each for review and commit.

The tests use the existing `FakeGateway` fixture in `tests/test_server.py`
(an `httpx.MockTransport` plus a local WebSocket server). Extend it to record
the raw path of every request, so a test can assert that nothing at all was
sent.

## Status

Legend: ☐ not started · ◐ in progress · ☑ done (awaiting/after commit) · ⚠ blocked

| # | WP | Content | Findings | Depends on | Est. | Status | Done on |
|---|---|---|---|---|---|---|---|
| 1 | WP-MCP01 | A tool can only reach its own endpoint | H1, D1 | Q1 | 0.5 d | ☑ | 2026-12-20 |
| 2 | WP-MCP02 | `get_events` reports resets, drops and gaps instead of hiding events | C1, C2, C3 | — | 1 d | ☑ | 2026-12-20 |
| 3 | WP-MCP03 | Combo tools and skills describe leg risk | C4 | — | 0.25 d | ☑ | 2026-12-20 |
| 4 | WP-MCP04 | A feed stops only on a refused key | C5 | — | 0.5 d | ☑ | 2026-12-20 |
| 5 | WP-MCP05 | Read-only keys can connect | C6 | Q2 | 0.5 d | ☑ | 2026-12-20 |
| 6 | WP-MCP06 | Index history and news can be paged | C7 | — | 0.25 d | ☑ | 2026-12-20 |
| 7 | WP-MCP07 | CI runs the MCP checks; the books describe the server | C8 | Q3 | 1 d | ☑ | 2026-12-20 |
| 8 | WP-MCP08 | Annotations and the endpoint list tell the agent the truth | D2, D3 | — | 0.5 d | ☑ | 2026-12-20 |
| 9 | WP-MCP09 | Release `edumatcher-mcp` on PyPI | Q3(b) | 1.0.0, Q4, Q5 | 1 d | ☐ | |

Suggested order: **WP-MCP01 → WP-MCP07 → WP-MCP02 → WP-MCP03 → WP-MCP04 →
WP-MCP05 → WP-MCP06 → WP-MCP08.** WP-MCP01 first: it closes the only path
from an agent to the market-wide kill switch. WP-MCP07 second, so every later
WP runs in CI. WP-MCP02 and WP-MCP03 protect an autonomous trader from
missing its own fills and from leg risk it was told does not exist.
WP-MCP09 was added after the others were done and comes after 1.0.0.

Estimated sequential effort: about 4.5 days, excluding review time and
findings discovered on the way.

---

## 1. Overall assessment

The package is small, typed strictly and clean under its own checks. The REST
client, the session handling (`connect` validates the key and holds it in
memory only), the WebSocket protocol (first-frame `api_key`, subscribe items
as `(symbol, channel)` pairs), the separate private and market buffers, the
long poll, and every query parameter the typed tools send match the gateway
(§6). `call_api`'s whitelist is generated from the OpenAPI spec and refuses
dot segments and percent escapes.

The defects are in five places:

- **The typed tools bypass the whitelist (H1).** They put the agent's ids
  into the URL unescaped. A crafted `order_id`, `oco_id` or `symbol` reaches
  admin endpoints: with an ADMIN key, which the README asks for to read
  clearing and audit, one `replace_order` call halts the whole market or
  fires the market-wide kill switch.
- **Events go missing without a sign (C1–C3).** After a second `connect` the
  agent's cursor hides every new event until the new session catches up; a
  full buffer drops events with no count; `limit=0` crashes the tool.
- **The combo promise is false (C4).** The tool and the `order-ops` skill
  say every leg fills or none does; the Reference Manual's Known Limitations
  say combos carry leg risk.
- **Who may use it (C5, C6).** A read-only key cannot connect at all; any
  policy close stops a feed for good.
- **Nothing runs its checks (C8).** The tests, the catalogue drift check and
  the strict type checks run nowhere: not in CI, not in `make _check`.

Severity key: **High**: an agent's call reaches an action the package says
it cannot reach, or moves the market. **Med**: an agent loses its own fills
or is told something false that it acts on; a check that guards the package
never runs. **Low**: hardening, clarity, hygiene.

---

## 2. Summary of findings

| ID | Sev | Area | Finding | WP |
|----|-----|------|---------|----|
| H1 | High | Tools | Ids are put into the URL unescaped: `replace_order(order_id="../admin/market/halt?x=")` sends `POST /api/v1/admin/market/halt` *(repro)* | MCP01 |
| C1 | Med | Events | After a second `connect`, `get_events(since=<old cursor>)` returns 0 of 25 new fills *(repro)* | MCP02 |
| C2 | Med | Events | A full buffer drops events with no count and no gap mark; the gateway's `stream_seq` is ignored *(repro)* | MCP02 |
| C3 | Low | Events | `get_events(limit=0)` raises `IndexError` *(repro)* | MCP02 |
| C4 | Med | Combos | `place_combo` and the `order-ops` skill promise "every leg fills or none does"; combos carry leg risk | MCP03 |
| C5 | Low | Stream | Every 1008 close stops a feed permanently, including an engine refusal that is not a key problem | MCP04 |
| C6 | Low | Session | `connect` validates with `GET /status`, which refuses read-only keys, so a read-only key cannot use the server at all | MCP05 |
| C7 | Low | Tools | `get_index_history` has no `after`, `get_news` no `offset`: neither can page past its first page | MCP06 |
| C8 | Med | Process | The tests, `sync_catalog.py --check` and the strict type checks run nowhere; the server is in no book | MCP07 |
| D1–D3 | — | Texts | See §5 | MCP01, MCP08 |

---

## 3. Correctness findings

### H1. Typed tools put the agent's ids into the URL unescaped *(repro)*: High

`server.py:201,207,332,337,429,463,470,508,536` build paths with
f-strings: `f"/api/v1/orders/{order_id}/replace"`,
`f"/api/v1/companies/{symbol}"`, `f"/api/v1/oco/{oco_id}"` and so on. The
guard against dot segments and escapes is `catalog.match`
(`catalog.py:94-103`), and only `call_api` calls it (`server.py:632`). httpx
resolves `..` segments and treats `?` and `#` in the path string as the start
of the query and the fragment. Requests recorded with a MockTransport after a
`connect` (no gateway involved):

| Tool call | Request sent |
|---|---|
| `replace_order(order_id="../admin/market/kill-switch#", …)` | `POST /api/v1/admin/market/kill-switch?wait=ack` |
| `replace_order(order_id="../admin/market/halt?x=", …)` | `POST /api/v1/admin/market/halt?wait=ack` |
| `cancel_oco(oco_id="../admin/gateways/MM01/quotes/AAPL")` | `DELETE /api/v1/admin/gateways/MM01/quotes/AAPL?wait=ack` |
| `get_company(symbol="../admin/orders")` | `GET /api/v1/admin/orders` |
| `get_book(symbol="../admin/risk/state#")` | `GET /api/v1/admin/risk/state?levels=10` |

`halt_market` takes no body (`routers/admin.py:793-801`), so the stray order
body is ignored and the call halts every symbol; `kill_switch_market` takes
an optional note (`admin.py:700-704`) and cancels every resting order of every
participant. The gateway refuses both unless the key holds the ADMIN role
(`require_admin`). The README and `list_endpoints` send agents there: clearing's
exchange-wide views and every audit endpoint need an ADMIN key
(`README.md:16-21`, `server.py:609-616`). So the README's promise that "Admin
and market-maker quoting endpoints are deliberately not exposed" holds only
for non-admin keys.

How an id gets crafted: the agent fills these arguments from its context,
which includes text it fetched (news headlines and bodies, company
descriptions, other participants' order data in audit reads) and the user's
own words. One injected instruction is enough.

**Fix.** Two layers (Q1): quote every path argument as one segment
(`urllib.parse.quote(value, safe="")`) and, in `_call`, refuse any final
path that `catalog.match` does not resolve to an exposed endpoint, so a typed
tool cannot reach more than `call_api` can.

### C1. A second `connect` hides the new session's events behind the old cursor *(repro)*: Med

`connect` always closes the old session and starts a new `EventStream`
(`server.py:128,137`), whose cursor starts at 0 (`stream.py:167`).
`get_events` returns events with `cursor > since` and answers
`next_cursor = max(next_cursor, since)` (`server.py:589-590`). An agent that
reconnects (a dropped key, a changed `base_url`, a `stream=False` session
switched on) and keeps polling with its cursor sees nothing:

```
old next_cursor=40; new session has 25 fills;
get_events(since=40) returns 0, next_cursor=40
```

The first 40 events of the new session are skipped for good, the agent's own
fills included, and nothing says so. The `ai-trader` skill tells the agent to
carry `next_cursor` through its whole loop (`SKILL.md:38,45-47`).

**Fix.** Detect `since > cursor` and answer with the new session's events
from the start and `cursor_reset: true`; or make cursors unique across
sessions of the process (WP-MCP02).

### C2. Dropped events leave no trace *(repro)*: Med

Each feed's buffer is a `deque(maxlen=2000)` (`stream.py:164-166`). An agent
that polls less often than 2 000 events arrive loses the oldest without a
count:

```
2500 recorded, capacity 2000: first cursor returned 501,
no field says 500 were dropped: keys=['events', 'next_cursor']
```

The docstring says "Buffers are bounded; old events drop"
(`server.py:576`), but the agent cannot tell *whether* it lost any. The same
holds across a WebSocket reconnect: the private feed records
`stream.reconnecting` (`stream.py:221-223`), but the gateway's `stream_seq`
on every private event, which would show exactly which order events were
missed, is not used, and the `orders.snapshot` the gateway sends after a
reconnect (`routers/ws.py:217-226`) is buffered as an ordinary event with no
hint that it replaces the agent's order state.

**Fix.** Report `dropped` per feed (events evicted with a cursor above
`since`) and record a `stream.gap` event when a private `stream_seq` jumps;
say in the docstring that an `orders.snapshot` after a reconnect is the state
to rebuild from (WP-MCP02).

### C3. `get_events(limit=0)` crashes *(repro)*: Low

`server.py:589`: with `limit=0` the event list is empty and its length equals
`limit`, so `events[-1]` raises `IndexError: list index out of range`. A
negative `limit` slices from the end (`merged[:limit]`, `stream.py:276`) and
returns all but the last events. Neither is refused.

**Fix.** Validate `1 ≤ limit ≤ 1000` with a `ToolError` (WP-MCP02).

### C4. The combo tool promises atomic fills *(inspection)*: Med

`place_combo`'s docstring: "All-or-none multi-symbol order (2-10 legs; every
leg fills or none do)" (`server.py:519`). The `order-ops` skill: "All-or-none
across 2–10 legs … Either every leg fills or none does" (`SKILL.md:79,87`),
and its description offers combos for "trade several symbols atomically"
(`SKILL.md:3`). The Reference Manual's Known Limitations say the opposite:
"A combo is a parent with independent child orders on separate books, so it
has **leg risk** … An `AON` combo only guards the *entry*"
(`reference-manual/90-backmatter/020-known-limitations.md:33`). An agent
told that a pair trade cannot leave it with one leg will not check for one,
and the `ai-trader` loop has no rule for a `FAILED` combo.

**Fix.** Say what AON guarantees and what it does not, and what to do when a
combo ends `FAILED` with one leg filled (WP-MCP03).

### C5. Any policy close stops a feed for good *(inspection)*: Low

`stream.py:211-216` treats every close with code 1008 as "rejected by
gateway (bad API key or not authorised)" and returns: no retry, ever. The
gateway also closes with 1008 when the key is valid but the engine refuses
the logon, with the reason in an `error` frame first (`routers/ws.py:189-193`).
Such a refusal can clear (the engine was restarting, a kill switch was
lifted), but the private feed stays off for the rest of the session, and the
agent's fills stop arriving while `get_events` keeps answering normally. The
reason the gateway sent is buffered as an event, but `stream_status` reports
the generic text.

**Fix.** Stop only when the key itself is refused (the REST session still
validates it: a `GET /status` probe answers 401); otherwise retry with the
backoff, and put the gateway's reason in `stream_status` (WP-MCP04).

### C6. A read-only key cannot connect *(inspection)*: Low

`connect` validates the key with `GET /api/v1/status` (`server.py:131`),
which calls `require_trading` and answers `READ_ONLY` for a read-only key
(`routers/reference.py:776-779`, `sessions.py:150-155`). Much of what the
`market-analyst` skill uses is open to read-only keys (the reference bundle
says "Open to read-only keys", `spec/rest/openapi.json`), and that skill is
read-only by design. A teacher who hands students the dashboards key for a
research exercise cannot use the server.

**Fix.** Per Q2 (WP-MCP05).

### C7. Two tools cannot page *(inspection)*: Low

`get_index_history` sends no `after` (`server.py:294-311`) although both
index endpoints take it; `get_news` sends no `offset` (`server.py:221-228`)
although `/api/v1/news` takes it. Both stop at their first page (at most 5 000
index rows, 500 headlines). The other history tools pass `after`. Every other
query parameter the typed tools send exists in the spec (§6).

**Fix.** Add the parameters (WP-MCP06).

### C8. Nothing runs the package's checks; no book describes it *(inspection)*: Med

The root `pyproject.toml`, `Makefile` and `.github/workflows/*.yml` do not
mention `mcp/`; root pytest collects only `tests/`. So `mcp/tests` (including
`test_catalog_matches_gateway_openapi_spec`), the strict mypy and pyright
settings in `mcp/pyproject.toml`, and black and flake8 run only when someone
runs them by hand. The catalogue must be regenerated after every
`make openapi` (`README.md:93-97`); when it is not, `call_api` refuses new
endpoints or keeps offering removed ones, and nothing fails. The package is
not published, has no virtualenv in the checkout, and no book mentions it
(`grep -ril mcp docs/books` is empty).

**Fix.** Per Q3 (WP-MCP07).

---

## 4. Performance findings

Nothing matters at today's sizes. `EventStream.events` copies and sorts both
buffers on every call and on every wake-up of a long poll. With both buffers
full (4 000 events) *(measured)*: `since=0, limit=100` 0.37 ms, `since` at
the cursor 0.13 ms, with a symbol filter 1.17 ms. The cost is bounded by the
buffer size, not by the session length.

---

## 5. Comments and docstrings

| ID | Where | Problem |
|----|-------|---------|
| D1 | `README.md:16-17`, `server.py:631` | "Admin and market-maker quoting endpoints are deliberately not exposed" / "Admin and market-maker endpoints are not available": false for the typed tools until H1 is fixed |
| D2 | `server.py:621` | `call_api` is annotated `WRITE` with `destructive_hint=False`, but it can `DELETE` orders, OCOs and combos and `POST /mass-cancel`; the typed tools that do the same are `DESTRUCTIVE`. A client that asks before destructive calls does not ask here |
| D3 | `scripts/sync_catalog.py:82-84`, `server.py:603` | `list_endpoints` gives a request body only as a schema name (`"body": "OrderRequest"`), so an agent using `call_api` for a POST cannot learn the fields; the catalogue keeps parameters but drops body schemas |

---

## 6. Verified as correct

- **The WebSocket protocol.** First frame `{"api_key": …}` within the
  gateway's 5 s (`routers/ws.py:126-142`); subscribe and unsubscribe items as
  one `(symbol, channel)` pair each, `*` for every symbol, which is the
  gateway's pair model (`ws.py:49-110`); resubscription after a reconnect
  (tested). `wss` follows from `https` (`stream.py:162`).
- **Separate buffers.** Market data cannot evict the agent's own order
  events; the merge by cursor keeps one order across both.
- **The long poll.** `wait` re-checks the cursor under the condition and
  honours the deadline; filtered-out events advance `next_cursor` so they are
  not re-read.
- **Event names in the skills.** Private events are typed by
  `websocket_type` from their topic (`events.py:140-167`): `order.ack`,
  `order.fill`, `order.amended`, `order.cancelled` and so on (the private
  event catalogue of `070-websocket.md`); a refusal is an `order.ack` with
  `accepted: false`. The skills use `order.fill`, which is right.
  *(Corrected 2026-12-20 during WP-MCP02: this line first named
  `order.cancel` and `order.reject`, checked against made-up topic names;
  neither type exists.)*
- **Typed tool parameters.** Every query parameter sent by `get_news`,
  `get_trades`, `get_price_history`, `get_index_history`, `get_fills` and
  `get_book` exists on its endpoint, and every fixed path exists in
  `spec/rest/openapi.json`. The enums (`OrderType`, `Tif`, `SmpAction`) equal
  `models/order.py`; session states in the skills equal `SessionState`;
  `client_tag` ≤ 64 matches the schema; the 5 000-row `limit` in the
  "movers" recipe is the endpoint's maximum.
- **The catalogue.** Generated from the spec, in sync today; admin, quotes
  and non-trader bootstrap paths are excluded; `match` anchors the pattern,
  refuses `%`, `.` and `..`. The README's example (`s300-sim` gives TRADER01–10,
  MM01, OPS01 on `desk`, port 8080) was checked by deploying it.
- **Key handling.** The key is held in process memory and sent only as a
  bearer header and the WebSocket's first frame; error texts carry the URL,
  not the key.
- **Static checks.** mypy `--strict`, pyright strict, black and flake8 are
  clean on `src`, `tests` and `scripts`.

---

## 7. Decisions

Q1 taken as recommended (2026-12-20, with the start of WP-MCP01). Q3 taken as
recommended (2026-12-20): the package stays in the repository, with CI and a
book chapter; PyPI later. Q2 taken as recommended (2026-12-20, with the start of
WP-MCP05). Q4 decided (2026-12-20) as **(a)**, not the recommendation: the
existing `PYPI_API_TOKEN`, because all PyPI publishing (EduMatcher, miquiz,
edumatcher-mcp) moves to trusted publishing together after 1.0.0, see §9. Q5
taken as recommended (2026-12-20).

| # | Question | Recommendation |
|---|---|---|
| Q1 | How to close H1: (a) quote each path argument as one segment *and* check every request against the catalogue in `_call`; (b) quoting only; (c) validate ids with patterns (32-hex order ids, symbol pattern) | **(a)**. Quoting alone is correct today but leaves the typed tools outside the whitelist the README describes; the catalogue check makes "a typed tool can reach at most what `call_api` can" a property tested in one place. (c) needs a pattern per id kind and still fails open for a kind nobody listed (OCO and combo ids are user-chosen) |
| Q2 | Read-only keys (C6): (a) validate with an endpoint open to read-only keys, record `read_only` in the session, and let order tools fail with a clear `ToolError`; (b) document that a trading key is required | **(a)**. The market-analyst use is read-only by design, and the gateway already enforces what a read-only key may do; (b) blocks a classroom use for no gain |
| Q3 | Status of the package (C8): (a) stays in the repository as a 1.x add-on: CI job, `make mcp-check`, a chapter in *Protocols and Clients*; (b) also publish `edumatcher-mcp` to PyPI with its own version and release script; (c) leave it as is | **(a)** now, (b) when someone outside the repository uses it. (c) lets the catalogue drift with every REST change |
| Q4 | How the release workflow uploads to PyPI (WP-MCP09): (a) the repository secret `PYPI_API_TOKEN`, as `publish-miquiz-image.yml` does, with the token allowed to upload to `edumatcher-mcp`; (b) PyPI trusted publishing: a publisher for `edumatcher-mcp` bound to this repository and `publish-mcp.yml`, set up as a pending publisher before the first upload | **(b)**. No secret to store or rescope, and an upload is possible only from that workflow in this repository. Moving miquiz to it as well is a separate decision |
| Q5 | How users get the three skills without a checkout (WP-MCP09): (a) put them in the wheel and add `edumatcher-mcp --install-skills DIR`; (b) leave them in the repository; the README and the chapter link to `mcp/skills/` on GitHub | **(b)** for 0.2.0. A skill is three Markdown files to copy; (a) adds a command and a test for little gain. Revisit if users ask |

---

## 8. Work packages

### WP-MCP01: A tool can only reach its own endpoint (H1, D1; after Q1)

**Tests first** (`mcp/tests/test_server.py`):

1. `replace_order(order_id="../admin/market/halt?x=", …)` raises `ToolError`
   and sends no request. (Fails today.)
2. The same for `cancel_oco("../admin/gateways/MM01/quotes/AAPL")`,
   `get_company("../admin/orders")`, `get_book("../admin/risk/state#")`,
   `cancel_order("x?wait=none")`. (Fails today.)
3. `get_company("BRK.B")` sends `GET /api/v1/companies/BRK.B`, unchanged.
4. `call_api` refuses what it refused before, unchanged.

**Change.** A `_path(template, **segments)` helper that quotes each value
with `quote(value, safe="")`; `_call` refuses a path `catalog.match` does
not resolve. README and the `call_api` docstring say the whitelist covers
every tool.

**Exit criteria.** Tests 1–4 pass; `mcp` checks green.

**Outcome (2026-12-20).** Q1(a), with one change of design on the way.
The first version quoted each id and then checked the *concrete* path with
`catalog.match`, which refuses `%`; that also refused legitimate ids that
need escaping (the gateway accepts any non-empty `combo_id`,
`schemas.py:405`, so `cancel_combo("pair 1")` worked before and would have
failed). The final design: a typed tool names its endpoint by the catalogue's
template (`"/api/v1/orders/{order_id}/replace"`) and passes the ids
separately; `_call` checks the template with the new `catalog.find` (exact
method and template) and fills each id with `quote(value, safe="")`, so `/`,
`?` and `#` stay inside the segment. `.`, `..` and the empty id are refused
with "is not a valid id", since httpx would still resolve them. `call_api`
keeps matching its concrete path, now in `_call` for every request, and
`catalog.match` also refuses `#` (httpx cut `x#/replace` to `/orders/x`, so
the path checked was not the path sent). README: the whitelist covers every
tool. The crafted ids of H1 now reach only their own endpoint, escaped
(`POST /api/v1/orders/..%2Fadmin%2Fmarket%2Fhalt%3Fx%3D/replace`); a FastAPI
app with the same two routes answers that path 404 and still routes
`/orders/pair%201/replace` with `order_id="pair 1"` *(repro)*.
Tests: `test_typed_tools_cannot_leave_their_endpoint` (8 cases; 7 failed
first by sending the admin path, `cancel_combo("pair 1")` passed before and
after), `test_a_dot_segment_is_not_an_id` (9 cases, all failed first),
`test_call_api_refuses_a_fragment` (failed first), and
`test_typed_tools_still_reach_their_endpoint` (27 cases, every typed tool and
path, passed before and after). `mcp` suite 50 passed; mypy strict, pyright
strict, black, flake8 and `sync_catalog.py --check` clean.

### WP-MCP02: `get_events` reports resets, drops and gaps (C1, C2, C3)

**Tests first:**

1. Reconnect, then `get_events(since=<old cursor>)` returns the new
   session's events and `cursor_reset: true`. (Fails today.)
2. 2 500 events into a 2 000-slot buffer, `since=0`: the result has
   `dropped: {"private": 500}`. (Fails today.)
3. A private `stream_seq` jump from 7 to 10 records one `stream.gap` event
   with `missed: 2`. (Fails today.)
4. `limit=0` and `limit=-1` raise `ToolError`; `limit=1000` works. (Fails
   today.)
5. Paging with `next_cursor` and type filters, unchanged.

**Change.** In `EventStream`: count evictions per feed above a cursor, track
the last private `stream_seq`; in `get_events`: validate `limit`, compare
`since` with the cursor. Docstring: what `dropped`, `cursor_reset`,
`stream.gap` and a post-reconnect `orders.snapshot` mean.

**Exit criteria.** Tests 1–5 pass; `mcp` checks green.

**Outcome (2026-12-20).** Two changes of design against the plan above.
- **C1:** instead of answering a stale cursor with `cursor_reset`, cursors
  now continue across sessions in one server process (`server._last_cursor`,
  `EventStream(start=...)`), so a cursor kept through a reconnect sees every
  new event and nothing needs detecting. `cursor_reset: true` remains for a
  `since` above the current cursor, which only a cursor from an earlier
  server process can be; the events then start from the oldest buffered.
- **C2:** `dropped` is the list of feeds whose full buffer evicted events
  after `since`, not a count: an exact count for an arbitrary `since` needs a
  record of every evicted cursor, and the agent's remedy (rebuild from
  `list_orders`/`get_positions`) is the same. Each feed keeps the cursor of
  its newest evicted event. On the private feed, `_record_private` checks the
  gateway's contiguous `stream_seq` from each `orders.snapshot` on and
  records a `stream.gap` event (`after_stream_seq`, `missed`) before the
  event that jumps; a lower number is a gateway restart, not a gap
  (`070-websocket.md`).
- **C3:** `limit` outside 1-1000 is a `ToolError`.
- The `get_events` docstring explains `dropped`, `stream.gap`,
  `orders.snapshot` and `cursor_reset` and says to rebuild after any of them;
  the chapter's live-events section (with a table of the four signals),
  the README and the `ai-trader` skill's Verify step say the same.
- Corrected on the way: the chapter of WP-MCP07 and §6 named private types
  `order.cancel` and `order.reject`, which do not exist (`order.cancelled`;
  a refusal is `order.ack` with `accepted: false`).
- Tests: a `ScriptedGateway` fake plays one private script per connection.
  `test_a_reconnect_does_not_hide_the_new_sessions_events` (got 0 of 25
  fills first), `test_a_cursor_from_an_earlier_process_starts_again`,
  `test_dropped_events_are_reported` (2 500 events into 2 000 slots),
  `test_a_private_stream_seq_jump_is_recorded_as_a_gap` (7 → 10, missed 2)
  and `test_get_events_refuses_a_limit_out_of_range` (0, -1, 1001) all failed
  first for the reason stated; `test_a_lower_stream_seq_is_a_restart_not_a_gap`
  was added as a boundary case. One test assertion was wrong at first (it
  forgot the `authenticated` frame before the snapshot) and was corrected;
  the behaviour was right. The suite passed three times in a row (58).
  `make mcp-check` green; `mkdocs build --strict` clean.

### WP-MCP03: Combo tools and skills describe leg risk (C4)

**Tests first:**

1. The `place_combo` description contains neither "every leg fills" nor
   "none do", and names leg risk. (Fails today.)

**Change.** `place_combo` docstring and `order-ops` §Combos and its
description: AON guards the entry only; a later partial leg is a real
position; a combo can end `FAILED` with one leg filled. `ai-trader` §3: after
a `FAILED` combo, check positions and close the unwanted leg. Wording as in
the Reference Manual's Known Limitations.

**Exit criteria.** Test 1 passes; the three texts agree with
`020-known-limitations.md`; `prose-review` clean on the changed text.

**Outcome (2026-12-20).** All texts now use the Reference Manual's
wording (Known Limitations, glossary "AON"): AON guards the entry only, later
fills are not atomic, a combo can end `FAILED` (or `CANCELLED`) with one leg
filled, and that fill is a real position.
- `place_combo` docstring: the rule, the statuses to follow (`combo.status`:
  `PARTIALLY_MATCHED`, `MATCHED`, `FAILED`, from `models/combo.py`) and "check
  get_positions after a FAILED or CANCELLED combo".
- `order-ops`: the description no longer offers to "trade several symbols
  atomically"; §Combos explains leg risk and asks the agent to tell the user
  about a leg left filled.
- `ai-trader` §3: after a `FAILED` or `CANCELLED` combo, check positions and
  close or manage the filled leg.
- Beyond the WP (§9): the gateway's `ComboRequest.legs` description and the
  `POST /api/v1/combos` description made the same promise; both now state
  the entry-only guard and leg risk. `make openapi` changed exactly those two
  lines of `spec/rest/openapi.json`; the MCP catalogue (summaries only) is
  unchanged.
- Tests: `test_the_combo_tool_describes_leg_risk` (reads the description an
  agent gets from `list_tools`) and `test_the_order_ops_skill_describes_leg_risk`
  both failed first on the old text. `mcp` suite 60 passed; `make mcp-check`
  green. Root: full suite 17 823 passed, 2 skipped; lint, mypy, pyright,
  `openapi-check`, `mcp-catalog-check` and `mkdocs build --strict` clean;
  black clean on the two changed gateway files (the root venv's Black 26.12.0
  issue of WP-MCP07 is unchanged).

### WP-MCP04: A feed stops only on a refused key (C5)

**Tests first** (with the fake WebSocket server):

1. The server sends `{"type": "error", "data": {"message": "engine refused"}}`
   and closes with 1008 while `GET /status` still answers 200: the feed
   retries, and `stream_status` shows "engine refused". (Fails today.)
2. Close 1008 while `GET /status` answers 401: the feed stops with "API key
   refused", unchanged in effect.

**Change.** On 1008, keep the last `error` frame's message and probe the
key with the REST client; stop only on 401/403.

**Exit criteria.** Tests 1–2 pass.

**Outcome (2026-12-20).** `EventStream` takes a `key_valid` probe;
`connect` builds it on the session's REST client (`GET /api/v1/status`: a
401 or 403 means the key is refused, any other error, network errors
included, means try again). `_run` remembers the last `error` frame's
message. On a 1008 close the feed stops only when the probe says the key is
refused ("API key refused by the gateway: <reason>"); otherwise
`stream_status` shows "refused by the gateway: <reason>; retrying" and the
feed retries with the backoff.
- Found on the way: a feed counted as `connected` from the moment the socket
  opened, before the gateway accepted the key, so a refused connection
  showed `connected: true` for a moment; and a `stream_subscribe` arriving
  between open and authentication was recorded but never sent. Both sockets
  answer a good key with an `authenticated` frame first (`routers/ws.py`), so
  a feed now counts as connected, resets its backoff and (market) re-sends
  its subscriptions on that frame.
- Texts: the `stream_status` description and the chapter's live-events
  section say what `error` means and which refusals are retried.
- Tests: `RefusingGateway` refuses the first N private connections with the
  gateway's error frame and 1008. `test_an_engine_refusal_is_retried_and_reported`
  (the feed stopped for good first) and `test_a_refused_key_stops_the_feed`
  (wrong message first) failed first; `test_an_unreachable_probe_keeps_the_feed_retrying`
  is the boundary case (the REST probe raises `ConnectError`). The existing
  resubscription test passes unchanged. 63 passed, three runs in a row;
  `make mcp-check` green; `mkdocs build --strict` clean.

**Follow-up (found during WP-MCP05, 2026-12-20).** The key probe above used
`GET /api/v1/status` and treated any 403 as a refused key. `/status` also
answers 403 `ENGINE_AUTH` when the engine refuses the key's gateway ("Gateway
TRADER01 is disabled", `spec/rest/openapi.json`), which an operator can undo,
and 403 `READ_ONLY` for a read-only key, whose market feed WP-MCP05 opens. So
a disabled gateway stopped the private feed for good, and a read-only
session's market feed would have stopped at its first 1008. The probe now
reads `GET /api/v1/session`, which any valid key may read, and only a 401
means the key is refused. Test `test_a_disabled_gateway_is_retried_not_dropped`
(the fake answers 403 `ENGINE_AUTH` on gateway-scoped paths) failed first;
the WP-MCP04 tests pass unchanged.

### WP-MCP05: Read-only keys can connect (C6; after Q2)

**Tests first:**

1. A key that `/status` refuses with `READ_ONLY` but `/reference` accepts
   connects; `whoami` reports `read_only: true`. (Fails today.)
2. `place_order` with that session raises a `ToolError` that says the key is
   read-only, without calling the gateway. (Fails today.)
3. A bad key still fails `connect`, unchanged.

**Change.** Per Q2(a). The private feed is not started for a read-only key
(the gateway would refuse it).

**Exit criteria.** Tests 1–3 pass; README and `market-analyst` say which key
each skill needs.

**Outcome (2026-12-20).** Q2(a). `connect` still tries `GET /status`;
a 403 with code `READ_ONLY` is followed by `GET /api/v1/session` (open to any
key) to prove the key, and the session is marked `read_only` with identity
`{"read_only": true}`. Any other failure still refuses the connect.
- `_call` refuses every non-GET request of a read-only session before
  sending it ("needs a trading key; this session's API key is read-only"),
  which covers the order tools, `cancel_all` and `call_api`. Read tools that
  need a gateway (positions, orders, fills) are left to the gateway's own
  `READ_ONLY` answer.
- `whoami` returns the stored identity for a read-only session instead of
  calling `/status`.
- `EventStream(private=False)` opens only the market feed;
  `stream_status` says the private feed was "not opened: the API key is
  read-only".
- Texts: the `connect` and `whoami` descriptions; the chapter's key table;
  the README says which key each skill needs; `market-analyst` says a
  read-only key is enough except for clearing and audit.
- Tests: the fake gateway gained `READ_KEY`. `test_a_read_only_key_connects`,
  `test_a_read_only_session_refuses_order_tools` and
  `test_a_read_only_session_opens_no_private_feed` failed first (connect
  refused with `READ_ONLY`); `test_a_bad_key_still_cannot_connect` passed
  before and after. 68 passed; `make mcp-check` green; `mkdocs build
  --strict` clean.

### WP-MCP06: Index history and news can be paged (C7)

**Tests first:**

1. `get_index_history(…, after="x")` sends `after=x` on both endpoints.
   (Fails today.)
2. `get_news(offset=50)` sends `offset=50`. (Fails today.)

**Change.** The two parameters and their docstring lines.

**Exit criteria.** Tests 1–2 pass.

**Outcome (2026-12-20).** `get_index_history` takes `after` and sends it on
both endpoints; `get_news` takes `offset` ("Headlines to skip, newest first"
in the spec). Both descriptions say how to page; the `market-analyst` skill's
paging line now says news pages with `offset`. Tests
`test_index_history_passes_after` (both endpoints) and
`test_news_passes_offset` failed first (the parameter was not sent). 71
passed; `make mcp-check` green.

### WP-MCP07: CI runs the MCP checks; the books describe the server (C8; after Q3)

**Tests first:**

1. A CI job (or a step in `ci.yml`) that creates `mcp/.venv`, runs
   `pytest`, `sync_catalog.py --check`, mypy and pyright strict, black and
   flake8 in `mcp/`; a deliberate catalogue drift on a branch fails it.
   (Fails today: no job.)

**Change.** The job; a root `make mcp-check` target; `make openapi` reminds
to run `sync_catalog.py` (or runs it). Per Q3(a), a chapter in *Protocols and
Clients* (install, client configuration, which key, the tools, the skills,
the safety notes of H1 and C4).

**Exit criteria.** The job is green on `develop` and red on the drift
branch; the chapter builds under `mkdocs build --strict`.

**Outcome (2026-12-20).** Q3(a).
- `mcp/pyproject.toml`: the dev group gains mypy, pyright, black and flake8,
  which its own `[tool.mypy]`/`[tool.pyright]` sections already configured.
- Root `Makefile`: `mcp-check` creates `mcp/.venv` (stamp
  `mcp/.venv/.installed`, rebuilt when `mcp/pyproject.toml` changes) and runs
  pytest, `sync_catalog.py --check`, mypy, pyright, black and flake8 (the root
  `.flake8`); `mcp-catalog-check` (standard library only) joins `_check`;
  `make openapi` also regenerates the catalogue. The first `mcp-check`
  returned **0 on a drifted catalogue**: the Makefile uses `.ONESHELL`
  without `-e`, so only the last line's status counted. The recipe now starts
  with `set -e` (the global shell flags are unchanged). With a deliberately
  edited `catalog.json`: `mcp-check` exit 2, `mcp-catalog-check` exit 2;
  restored: both 0.
- CI (`ci.yml`): the `code-check` job gains the catalogue drift step; a new
  `mcp` job runs the same six checks with `actions/setup-python` and pip
  (the root Makefile needs Poetry at parse time, `Makefile:37-40`, so the job
  lists the steps instead of calling `make`). The YAML parses; the job's
  first run is on GitHub (no `actionlint` here).
- Book: new chapter *Protocols and Clients* Part IV
  `050-the-mcp-server.md` (what it is, install, client configuration, which
  key, the tools, live events, what the server prevents, skills, keeping the
  catalogue current), in `book.toml`, the generated nav and the book's
  "How to use this book" table. It states today's behaviour of C1 ("after a
  new `connect`, poll again with `since=0`") and C6 (read-only keys are
  refused); WP-MCP02 and WP-MCP05 must update those two passages.
  `mkdocs build --strict` clean, nav check clean.
- Root checks: lint, mypy, pyright, msgen, dbdocs, openapi and the new
  catalogue check pass; `make openapi` leaves no diff. `black --check` fails
  on five files this WP does not touch (`audit/service/claims.py`,
  `audit/service/debrief.py`, three tests) with Black's own "produced
  different code on the second pass" error: the root venv has Black 26.12.0,
  installed by Poetry at 08:22 today, while `poetry.lock` pins 26.10.1. Not
  changed here.

### WP-MCP08: Annotations and the endpoint list tell the agent the truth (D2, D3)

**Tests first:**

1. `call_api`'s annotations have `destructive_hint=True`. (Fails today.)
2. A `list_endpoints(search="orders")` entry for `POST /api/v1/orders` lists
   the body's fields with their types and required flags. (Fails today.)

**Change.** The annotation; `sync_catalog.py` expands the body schema one
level (field name, type, required) into the catalogue.

**Exit criteria.** Tests 1–2 pass; `sync_catalog.py --check` green after
regeneration.

**Outcome (2026-12-20).** `call_api` is annotated `DESTRUCTIVE`.
`sync_catalog.py` now writes each request body as `{"schema", "fields"}`,
one level deep: per field its name, type, required flag and the first line
of its description. Types resolve a reference to an enum into its values
(`side: enum(BUY,SELL)`), keep an object reference's name, and name array
items (`legs: array[ComboLegRequest]`); the same rule applies to query
parameters, so one parameter type became `array[string]|null` instead of
`array|null`. The catalogue grew from 2 468 to about 2 900 lines (70 kB).
Texts: the `list_endpoints` description, the README's catalogue section and
the chapter. Tests: `test_call_api_is_marked_destructive`,
`test_list_endpoints_shows_request_body_fields` and
`test_list_endpoints_names_nested_array_items` failed first. 74 passed;
`make mcp-check`, `make mcp-catalog-check` and `mkdocs build --strict` clean.

### WP-MCP09: Release `edumatcher-mcp` on PyPI (Q3(b); after 1.0.0, Q4, Q5)

**Why.** Today the server is installed from a checkout into `mcp/.venv`, and
the MCP client's configuration needs an absolute path into that checkout
(chapter *The MCP Server*, "Register it with an MCP client"). The usual way
to ship a Python stdio MCP server is a PyPI package that the client starts
with `uvx`, which installs it into a cached, isolated environment:

```json
"edumatcher": {
  "command": "uvx",
  "args": ["edumatcher-mcp"],
  "env": { "EDUMATCHER_API_URL": "http://127.0.0.1:8080" }
}
```

The name `edumatcher-mcp` is free on PyPI and TestPyPI (both answered 404 on
2026-12-20). miquiz shows the pattern this repository already uses for a
package with its own version: `miquiz-v*` tags, `publish-miquiz-image.yml`,
the PyPI project `edumatcher-miquiz`, no GitHub release.

**Tests first:**

1. A wheel smoke test (`make mcp-wheel-test`): build the wheel in `mcp/`,
   install it into a fresh venv, start `edumatcher-mcp` over stdio, send an
   MCP `initialize` and `tools/list`, and call `list_endpoints` (no gateway
   is needed for it). It checks the tool names and that the catalogue is
   non-empty, which proves `catalog.json` is in the wheel. (Fails today: no
   target.)
2. `edumatcher-mcp --version` prints the version from the package
   metadata and exits 0 without starting the server. (Fails today: `main`
   takes no arguments.)
3. The workflow's verify job fails when the tag's version differs from
   `mcp/pyproject.toml`, and when the catalogue has drifted from
   `spec/rest/openapi.json`. Tested with a manual run on a branch, as for
   miquiz. (Fails today: no workflow.)

**Change.**
- `mcp/pyproject.toml`: version 0.2.0; `readme`, license, classifiers,
  keywords and project URLs; an upper bound on each dependency below its
  next major version (`mcp>=2.3,<3` and the like), so a breaking SDK release
  cannot break installed copies. Commit `mcp/poetry.lock`, as miquiz does,
  and let CI install from it.
- `.github/workflows/publish-mcp.yml` on `mcp-v*` tags, modelled on
  `publish-miquiz-image.yml` without the image jobs: verify (tag version,
  the `mcp` gates, the catalogue check, the wheel smoke test), then upload
  the wheel and sdist that verify built with the repository secret
  `PYPI_API_TOKEN` (Q4(a)); the token must be allowed to upload to the PyPI
  project `edumatcher-mcp`. No GitHub release, since
  `publish-to-pypi.yml` and `publish-images.yml` run on every published
  release. A release candidate goes to PyPI as a pre-release, as miquiz
  does; `uvx` and pip skip it unless asked.
- Compatibility rule, in the README, the PyPI description and the chapter:
  "for EduMatcher 1.x gateways (`/api/v1`)". The catalogue is a snapshot of
  the REST contract, so a change to `catalog.json` bumps the minor version,
  and a new gateway API major version needs a new server major version.
- The chapter and the README: install with `uvx edumatcher-mcp`; the
  checkout and `make mcp-check` stay as the way to develop the server. The
  skills stay in the repository (Q5(b)); both link to `mcp/skills/` on
  GitHub.

**Not in this WP.** An entry in the official MCP Registry (a `server.json`
that points at the PyPI package, published with `mcp-publisher`) is a
follow-up once 0.2.0 is on PyPI. A Claude Desktop bundle (`.mcpb`) and a
container image are not planned: a bundle has to carry a Python
interpreter, and a stdio server in a container needs `run -i` and a route to
a gateway on the host's localhost.

**Exit criteria.** Tests 1–3 pass. `mcp-v0.2.0rc1` is on PyPI as a
pre-release, and `uvx edumatcher-mcp==0.2.0rc1`, run in a clean container,
connects to a 1.0.0 gateway and places and cancels an order with a trader
key. Then `mcp-v0.2.0`.

---

## 9. Out of scope, noted

- **The data directory falls back silently (L049).** While checking the
  README's `s300-sim` example, `pm-config-deploy --example s300-sim` with
  `EDUMATCHER_DATA_DIR` pointing at a directory that did not exist yet wrote
  its configuration into the checkout's `data/ref_data/` instead
  (`config.py:230-250` falls back to `./data` with a stderr warning). The
  directory it created was removed. Recorded as **L049** in
  `EduMatcher-For-Later-ToDo.md`.
- **The gateway's combo schema** described `legs` as "2-10 legs; all must
  fill (AON)" (`api_gateway/schemas.py:414`), and `POST /combos` said "`AON`
  fills all legs or none" (`routers/orders.py:829-831`), the same promise as
  C4, in the OpenAPI spec and the API reference. Fixed in WP-MCP03.
- **Trusted publishing for every PyPI upload.** Decided with Q4
  (2026-12-20): after 1.0.0, `publish-to-pypi.yml` (EduMatcher),
  `publish-miquiz-image.yml` and `publish-mcp.yml` move from the
  `PYPI_API_TOKEN` secret to PyPI trusted publishing in one change, and the
  secret is then removed. Not part of this review's WPs.
- **The user-level `CLAUDE.md`** mentions `mcp_server.py` and a Poetry
  `mcp` dependency group. Neither exists: the server is the separate `mcp/`
  package with its own `pyproject.toml`. Not changed here (it is the user's
  file).
