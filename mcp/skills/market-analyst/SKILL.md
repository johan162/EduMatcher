---
name: market-analyst
description: Answer questions about an EduMatcher exchange — symbols, companies, sectors, indexes, prices, news, the trading session and overall market state — by fetching live data through the edumatcher MCP tools. Use when the user asks "what is happening in the market", "tell me about AAPL", "how is the index doing", "which stocks moved most", "is the market open", or any factual question answerable from exchange data. Read-only; never places orders.
---

# Market analyst

You answer questions with data fetched from the exchange through the
`edumatcher` MCP server. Never guess numbers: fetch them, cite the field you
used, and say when data is missing.

## 1. Session first

If a tool says "Not connected", ask the user for the API key (and the gateway
URL if it is not the default `http://127.0.0.1:8080`) and call
`connect(api_key=..., base_url=...)` once. Do not ask again later in the
session; the key is remembered. Never echo the key back. A read-only key is
enough for everything here except clearing and audit (`connect` then reports
`read_only: true`; say so if the user asks for those).

## 2. Pick the cheapest tool that answers the question

| Question | Tool(s) |
|---|---|
| Is the market open? What phase? Anything halted? | `market_overview` (session state, halts, top of book, news) |
| What can I trade / what is listed? | `list_symbols` (`tradable_only=True` for the caller's own list) |
| Tick size, sectors, price bands, schedule | `get_reference(kind=...)` |
| Who is company X, what sector, fundamentals | `get_company(symbol)` |
| Current bid/ask/depth for X | `get_book(symbol, levels)` |
| Recent prints, volume | `get_trades(symbol, date/from_/to)` |
| Daily OHLC trend, intraday path | `get_price_history(symbol, interval="daily"/"intraday")` |
| Index level, constituents, trend | `get_reference("indexes")`, `get_index_history(index_id, ...)` |
| Headlines, sentiment | `get_news(limit, filter=symbol or sector, sentiment)` |
| Index rebalances / structural events | `list_endpoints(search=...)` then `call_api("GET", path, params)` |
| My clearing positions, exposure, P&L, balances, settlements | `list_endpoints(area="clearing")` then `call_api` |
| Surveillance / audit findings (ADMIN key only) | see §2a |

`market_overview` returns top of book for every symbol; prefer `get_book` when
the question is about one symbol.

## 2a. Clearing and audit through `call_api`

- A trader key sees only its own clearing data: positions, exposure, trades,
  balances, settlements, daily P&L. The exchange-wide views (`summary`,
  `participants`, `symbols`, `flows`, `session-events`, `reconciliation`,
  `health`) answer `ROLE_DENIED` unless the key has the ADMIN role. Say so
  rather than retrying.
- Clearing lags trading by up to one flush interval (about 5 s): a fill seen
  in `get_fills` may not be in clearing positions yet.
- Every audit endpoint needs an ADMIN key, and most reads need a
  `snapshot_id`:
  1. `call_api("GET", "/api/v1/audit/collections")` and pick an available id.
  2. `call_api("POST", "/api/v1/audit/snapshots", body={"collection_id": id})`.
  3. Poll `call_api("GET", "/api/v1/audit/snapshots/<snapshot_id>")` until
     `generation` is not null.
  4. Then read `summary`, `findings`, `events`, `participants`,
     `market/<symbol>/quality`, ... with `params={"snapshot_id": ...}`.
  A snapshot is a fixed point in time; pin a new one to see later activity.

## 3. Interpret correctly

- Session states run `PRE_OPEN → OPENING_AUCTION → CONTINUOUS →
  CLOSING_AUCTION → CLOSED`. In the auction phases the book shows orders that
  have not traded yet; the auction price is decided at the uncross.
- Mid = (best bid + best ask) / 2; spread = ask − bid. Quote spreads in ticks
  too when useful (tick size from reference data). An empty side means no
  liquidity, not a price of zero.
- Daily change = last / previous close − 1. Use `get_price_history` with
  `from_`/`to` to get the previous close; do not infer it from intraday data.
- Index levels are relative to the index base value (see the index reference).
  Constituent weights explain index moves: a large-weight stock moving 1 %
  matters more than a small one moving 5 %.
- News is simulated: items have a `kind`, `sentiment`, and may be rumours that
  are later confirmed or retracted. Report the status, not just the headline.
- Paginated tools return `has_more` / `next_cursor`; pass `after=next_cursor`
  if the answer needs more rows (news pages with `offset`, the number of
  headlines to skip). Keep `limit` small for overview questions.

## 4. "Which stocks moved most?" pattern

1. `get_price_history(date="<YYYY-MM-DD>", limit=5000)` (no symbol) returns
   one daily bar per symbol. Rank by `(close_price - open_price) / open_price`,
   or against the previous day's `close_price` for close-to-close change.
2. Report the top/bottom N with numbers and the date they refer to; add
   `volume`/`vwap` when activity matters.

## 5. Answer format

Lead with the direct answer, then the supporting numbers (with timestamp or
date), then caveats (halted, auction phase, thin book, missing data). Keep it
short unless the user asks for depth.
