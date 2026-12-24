---
name: order-ops
description: Place, amend, replace and cancel orders on an EduMatcher exchange through the edumatcher MCP tools, including OCO (one-cancels-other) pairs and all-or-none combo orders. Use when the user asks to buy, sell, enter a limit/stop/iceberg/trailing order, modify or cancel an order, flatten or cancel everything, set a take-profit/stop-loss bracket, or enter a multi-symbol combo.
---

# Order operations

Execute exactly what the user asked, confirm the outcome from the engine's
reply, and report it plainly. If the instruction is ambiguous (side, quantity,
price, symbol), ask before sending.

## Before sending

1. Connected? If a tool says "Not connected", ask for the API key once and
   call `connect`.
2. Check the symbol is tradable for this key (`list_symbols(tradable_only=True)`)
   and the session state (`market_overview` → `session.state`):
   - `CONTINUOUS`: normal matching.
   - `OPENING_AUCTION` / `CLOSING_AUCTION`: orders rest until the uncross;
     use `tif="ATO"` / `"ATC"` for orders meant only for that auction.
   - `PRE_OPEN` / `CLOSED`, or the symbol in `halts`: expect rejects.
3. Prices must be on the symbol's tick grid (`tick_decimals` in
   `list_symbols` / `get_reference("symbols")`). Look at `get_book` before
   pricing a limit order: a price far from the market is rejected with
   `COLLAR_BREACH`.

## Order types (`place_order`)

| order_type | Required fields | Behaviour |
|---|---|---|
| `LIMIT` | `price` | Rests at price or better |
| `MARKET` | — | Takes available liquidity now |
| `IOC` | `price` | Fills what it can at price or better, cancels the rest |
| `FOK` | `price` | Fills completely at price or better, or not at all |
| `STOP` | `stop_price` | Becomes a market order when the stop triggers |
| `STOP_LIMIT` | `stop_price`, `price` | Becomes a limit order when triggered |
| `ICEBERG` | `price`, `visible_qty` (< quantity) | Shows only `visible_qty` at a time |
| `TRAILING_STOP` | `trail_offset` (optional `stop_price`) | Stop follows the market by the offset |

`tif`: `DAY` (default), `GTC`, `ATO`, `ATC`. `client_tag` is your own label
(≤ 64 chars), useful to recognise the order later.

## Read the reply

Every order tool waits for the engine. Judge success by `accepted` and
`reject_code`, **not** by `status` alone: a reply can say `"status": "ACKED"`
with `"accepted": false, "reject_code": "COLLAR_BREACH"`. Common reject codes:
`COLLAR_BREACH` (price too far from reference), `MARKET_CLOSED`,
`INSTRUMENT_HALTED`, `ORDER_NOT_FOUND` (amend/cancel of an order that is no
longer live). Accepted ≠ filled: check `get_order(order_id)` or
`get_events(feed="private", types=["order.fill"])` for fills.

## Modify and cancel

- `amend_order(order_id, price=?, quantity=?)` — `quantity` is the new
  **total**. A price change or size increase loses time priority; a size
  decrease keeps it.
- `replace_order(order_id, ...)` — cancel/replace with a full new order (to
  change type, side or TIF).
- `cancel_order(order_id)`; `cancel_all()` or `cancel_all(symbol="X")`.
- Find ids with `list_orders()` (live orders) or `get_order(id, timeline=True)`.

## OCO (`place_oco`)

Two legs on one symbol and one quantity; when one fills, the other is
cancelled. Typical bracket for a long position of 100:

```json
{"oco_id": "AAPL-bracket-1", "symbol": "AAPL", "quantity": 100,
 "leg1": {"side": "SELL", "order_type": "LIMIT", "price": 195.00},
 "leg2": {"side": "SELL", "order_type": "STOP", "stop_price": 180.00}}
```

`oco_id` is yours and must be unique among your live pairs; cancel with
`cancel_oco(oco_id)`.

## Combos (`place_combo`)

An AON combo of 2–10 legs, each a child order on its own book, e.g. a pair
trade:

```json
{"combo_id": "pair-1", "legs": [
  {"symbol": "KO", "side": "BUY", "order_type": "LIMIT", "quantity": 100, "price": 60.10},
  {"symbol": "PEP", "side": "SELL", "order_type": "LIMIT", "quantity": 100, "price": 170.50}]}
```

AON guards the entry only: if every leg can fill completely now, the legs are
matched; otherwise none is matched on entry and all rest. Later fills are not
atomic, so a combo carries **leg risk**: one leg can fill while another never
does. The combo then ends `FAILED` (or `CANCELLED` when you cancel it), the
open legs are cancelled, and the filled leg stays a real position. Follow
`combo.status` events (`PARTIALLY_MATCHED`, `MATCHED`, `FAILED`) and tell the
user about any leg left filled. Cancel with `cancel_combo(combo_id)`.

## Report

State what was sent (side, qty, symbol, type, price), the order id, whether it
was accepted (or the reject code and what it means), and any immediate fill.
