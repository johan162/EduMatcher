"""EduMatcher MCP server: trade and research an EduMatcher exchange from an AI agent.

Runs over stdio, one process per client session. The agent calls ``connect``
once with an API key; the key is held in memory for the rest of the session and
is never written to disk.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import quote

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations

from edumatcher_mcp import catalog
from edumatcher_mcp.client import ApiError, RestClient
from edumatcher_mcp.stream import EventStream

DEFAULT_BASE_URL = os.environ.get("EDUMATCHER_API_URL", "http://127.0.0.1:8080")

Side = Literal["BUY", "SELL"]
OrderType = Literal[
    "MARKET", "LIMIT", "STOP", "STOP_LIMIT", "FOK", "ICEBERG", "IOC", "TRAILING_STOP"
]
Tif = Literal["DAY", "GTC", "ATO", "ATC"]
SmpAction = Literal["NONE", "CANCEL_AGGRESSOR", "CANCEL_RESTING", "CANCEL_BOTH"]
Channel = Literal["book", "trades", "depth", "auction"]

INSTRUCTIONS = """\
Tools for an EduMatcher exchange (an educational equities matching engine).
Start every session with `connect(api_key=...)`; the key is remembered until
`disconnect`. Then:
- orientation: `market_overview`, `list_symbols`, `get_reference`, `get_company`
- prices: `get_book`, `get_trades`, `get_price_history`, `get_index_history`, `get_news`
- own account: `whoami`, `get_positions`, `list_orders`, `get_order`, `get_fills`
- trading: `place_order`, `amend_order`, `replace_order`, `cancel_order`,
  `cancel_all`, `place_oco`, `cancel_oco`, `place_combo`, `cancel_combo`
- live events: `stream_subscribe`, then poll `get_events(since=<next_cursor>)`
- anything else (clearing, audit, history): `list_endpoints` then `call_api`.
Prices are display prices on each symbol's tick grid (see `get_reference`).
Order tools return the engine's reply: check `accepted` and `reject_code`
(`status` may read ACKED even for a rejected order). Accepted is not filled.
"""

READ = ToolAnnotations(read_only_hint=True, open_world_hint=True)
WRITE = ToolAnnotations(
    read_only_hint=False, destructive_hint=False, open_world_hint=True
)
DESTRUCTIVE = ToolAnnotations(
    read_only_hint=False, destructive_hint=True, open_world_hint=True
)

server = MCPServer("edumatcher", instructions=INSTRUCTIONS)


@dataclass
class Session:
    rest: RestClient
    identity: Any
    stream: EventStream | None
    #: A read-only key: market data and reference reads only, no gateway.
    read_only: bool = False


def _error_code(exc: ApiError) -> str | None:
    detail = exc.detail
    return str(detail.get("code")) if isinstance(detail, dict) else None


_session: Session | None = None
#: The last event cursor of an earlier session in this process: a new session's
#: cursors continue from it, so a cursor kept across a reconnect hides nothing.
_last_cursor = 0
#: Test hook: an httpx transport used instead of the network.
_transport: httpx.AsyncBaseTransport | None = None


def _require() -> Session:
    if _session is None:
        raise ToolError("Not connected. Call connect(api_key=...) first.")
    return _session


def _require_stream() -> EventStream:
    stream = _require().stream
    if stream is None:
        raise ToolError(
            "Streaming is off for this session. Reconnect with stream=True."
        )
    return stream


def _path(template: str, ids: dict[str, str]) -> str:
    """Fill *template*'s ``{name}`` fields, each id escaped as one path segment.

    Escaping keeps ``/``, ``?`` and ``#`` inside the segment; ``.`` and ``..``
    would still be resolved by httpx, so they are refused, as is an empty id.
    """
    for name, value in ids.items():
        if value in ("", ".", ".."):
            raise ToolError(f"{name}={value!r} is not a valid id")
    return template.format_map({k: quote(v, safe="") for k, v in ids.items()})


async def _call(
    method: str,
    path: str,
    *,
    ids: dict[str, str] | None = None,
    params: dict[str, Any] | None = None,
    body: Any = None,
) -> Any:
    """Send one request, which must be a catalogued endpoint.

    Typed tools name their endpoint by its catalogue template and pass the ids
    separately; call_api passes a concrete path, matched as given. Either way
    no tool reaches an admin or market-maker quoting endpoint.
    """
    if ids is None:
        exposed = catalog.match(method, path.split("?", 1)[0])
    else:
        exposed = catalog.find(method, path)
        path = _path(path, ids)
    if exposed is None:
        raise ToolError(
            f"{method} {path} is not an exposed endpoint; see list_endpoints"
        )
    if _require().read_only and method.upper() != "GET":
        raise ToolError(
            f"{method} {path} needs a trading key; this session's API key is"
            " read-only (market data and reference reads only)"
        )
    try:
        return await _require().rest.request(method, path, params=params, json=body)
    except ApiError as exc:
        raise ToolError(str(exc)) from exc
    except httpx.HTTPError as exc:
        raise ToolError(f"{method} {path} failed: {type(exc).__name__}: {exc}") from exc


def _get(path: str, ids: dict[str, str] | None = None, /, **params: Any) -> Any:
    return _call("GET", path, ids=ids, params=params)


def _body(**fields: Any) -> dict[str, Any]:
    return {k: v for k, v in fields.items() if v is not None}


ACK = {"wait": "ack"}


# --- session -----------------------------------------------------------------


@server.tool(annotations=WRITE)
async def connect(
    api_key: str, base_url: str = DEFAULT_BASE_URL, stream: bool = True
) -> Any:
    """Log on to the exchange's REST gateway with an API key.

    The key is validated against GET /api/v1/status and then remembered for the
    rest of this MCP session; later tools do not take it again. A read-only key
    (the gateway answers READ_ONLY there) is accepted for reading: market data,
    reference data and news work, order and account tools do not, and there is
    no private event feed. With stream=True, background WebSocket readers start
    buffering your private order events and the always-on session/halt/news
    channels (see get_events). Returns who you are (gateway id, role, or
    read_only: true).
    """
    global _session
    await disconnect()
    rest = RestClient(base_url, api_key, transport=_transport)
    read_only = False
    try:
        try:
            identity = await rest.get("/api/v1/status")
        except ApiError as exc:
            if exc.status != 403 or _error_code(exc) != "READ_ONLY":
                raise
            await rest.get("/api/v1/session")  # any valid key may read this
            identity, read_only = {"read_only": True}, True
    except (ApiError, httpx.HTTPError) as exc:
        await rest.aclose()
        raise ToolError(f"Could not log on to {base_url}: {exc}") from exc
    events = None
    if stream:

        async def key_valid() -> bool:
            # The WebSocket closes with 1008 for an unknown key and for an
            # engine refusal alike. GET /session takes any valid key, so only
            # a 401 there means the key itself is refused (a disabled
            # gateway's 403 ENGINE_AUTH on /status can clear).
            try:
                await rest.get("/api/v1/session")
            except ApiError as exc:
                return exc.status != 401
            except httpx.HTTPError:
                return True
            return True

        events = EventStream(
            base_url,
            api_key,
            start=_last_cursor,
            key_valid=key_valid,
            private=not read_only,
        )
        events.start()
    _session = Session(rest, identity, events, read_only)
    return {"base_url": rest.base_url, "identity": identity, "streaming": stream}


@server.tool(annotations=WRITE)
async def disconnect() -> str:
    """Forget the API key and stop streaming."""
    global _session, _last_cursor
    session, _session = _session, None
    if session is None:
        return "not connected"
    if session.stream is not None:
        await session.stream.close()
        _last_cursor = session.stream.cursor
    await session.rest.aclose()
    return "disconnected"


@server.tool(annotations=READ)
async def whoami() -> Any:
    """Your gateway identity, role and session status (GET /api/v1/status),
    or {"read_only": true} for a read-only key."""
    if _require().read_only:
        return _require().identity
    return await _get("/api/v1/status")


# --- market ------------------------------------------------------------------


@server.tool(annotations=READ)
async def market_overview(news_limit: int = 5) -> Any:
    """One-call snapshot of the market: trading session state, halted symbols,
    top of book for every symbol and the latest news headlines."""
    session, halts, book, news = await asyncio.gather(
        _get("/api/v1/session"),
        _get("/api/v1/halts"),
        _get("/api/v1/book"),
        _get("/api/v1/news", limit=news_limit),
    )
    return {"session": session, "halts": halts, "top_of_book": book, "news": news}


@server.tool(annotations=READ)
async def list_symbols(tradable_only: bool = False) -> Any:
    """Listed instruments. tradable_only=True returns just the symbols your key
    may trade; otherwise the full reference list (tick size, lot, sector...)."""
    return await _get(
        "/api/v1/symbols" if tradable_only else "/api/v1/reference/symbols"
    )


@server.tool(annotations=READ)
async def get_reference(
    kind: Literal["all", "symbols", "indexes", "risk", "schedule"] = "all",
) -> Any:
    """Reference data: symbols, indexes (constituents/weights), risk levels
    (price bands, limits) and the trading schedule. 'all' returns the bundle."""
    return await _get(
        "/api/v1/reference" if kind == "all" else f"/api/v1/reference/{kind}"
    )


@server.tool(annotations=READ)
async def get_company(symbol: str) -> Any:
    """Company profile for a symbol: name, sector, description, fundamentals."""
    return await _get("/api/v1/companies/{symbol}", {"symbol": symbol})


@server.tool(annotations=READ)
async def get_book(symbol: str, levels: int = 10) -> Any:
    """Order book snapshot (aggregated price levels per side) for one symbol."""
    return await _get("/api/v1/book/{symbol}", {"symbol": symbol}, levels=levels)


@server.tool(annotations=READ)
async def get_news(
    limit: int = 20,
    filter: str | None = None,
    sentiment: str | None = None,
    status: str | None = None,
    from_: str | None = None,
    to: str | None = None,
    offset: int | None = None,
) -> Any:
    """Latest market news, newest first. `filter` narrows by symbol/sector/text;
    `from_`/`to` are ISO timestamps or YYYY-MM-DD. Page with `offset`: the
    number of headlines to skip (limit is 1-500 per page)."""
    return await _get(
        "/api/v1/news",
        limit=limit,
        offset=offset,
        filter=filter,
        sentiment=sentiment,
        status=status,
        **{"from": from_, "to": to},
    )


@server.tool(annotations=READ)
async def get_trades(
    symbol: str | None = None,
    date: str | None = None,
    from_: str | None = None,
    to: str | None = None,
    limit: int = 100,
    after: str | None = None,
) -> Any:
    """Executed trades (public prints). Paginate with `after` = previous next_cursor."""
    return await _get(
        "/api/v1/history/trades",
        symbol=symbol,
        date=date,
        limit=limit,
        after=after,
        **{"from": from_, "to": to},
    )


@server.tool(annotations=READ)
async def get_price_history(
    symbol: str | None = None,
    interval: Literal["daily", "intraday"] = "daily",
    date: str | None = None,
    from_: str | None = None,
    to: str | None = None,
    limit: int = 500,
    after: str | None = None,
) -> Any:
    """Price history: daily OHLC bars (open_price, close_price, volume, vwap...),
    or intraday price snapshots for a day/range. Omit symbol with
    interval="daily" to get every symbol's bar, e.g. to rank the day's movers."""
    if interval == "intraday" and symbol is None:
        raise ToolError("symbol is required for intraday price history")
    path = (
        "/api/v1/history/daily"
        if interval == "daily"
        else "/api/v1/history/price-snapshots"
    )
    return await _get(
        path,
        symbol=symbol,
        date=date,
        limit=limit,
        after=after,
        **{"from": from_, "to": to},
    )


@server.tool(annotations=READ)
async def get_index_history(
    index_id: str | None = None,
    interval: Literal["daily", "intraday"] = "daily",
    bucket: Literal["1m", "5m", "15m", "1h"] | None = None,
    date: str | None = None,
    from_: str | None = None,
    to: str | None = None,
    limit: int = 500,
    after: str | None = None,
) -> Any:
    """Index levels: daily OHLC per index, or intraday levels for one index
    (index_id required; `bucket` downsamples). Index ids are in get_reference('indexes').
    Paginate with `after` = previous next_cursor, keeping the same filters.
    """
    if interval == "daily":
        return await _get(
            "/api/v1/history/index-daily",
            index_id=index_id,
            date=date,
            limit=limit,
            after=after,
            **{"from": from_, "to": to},
        )
    if index_id is None:
        raise ToolError("index_id is required for intraday index history")
    return await _get(
        "/api/v1/history/index-snapshots",
        index_id=index_id,
        interval=bucket,
        date=date,
        limit=limit,
        after=after,
        **{"from": from_, "to": to},
    )


# --- own account -------------------------------------------------------------


@server.tool(annotations=READ)
async def get_positions() -> Any:
    """Your current positions per symbol."""
    return await _get("/api/v1/positions")


@server.tool(annotations=READ)
async def list_orders() -> Any:
    """Your live (working) orders."""
    return await _get("/api/v1/orders")


@server.tool(annotations=READ)
async def get_order(order_id: str, timeline: bool = False) -> Any:
    """One of your orders; timeline=True adds its full event history."""
    order = await _get("/api/v1/orders/{order_id}", {"order_id": order_id})
    if not timeline:
        return order
    return {
        "order": order,
        "timeline": await _get(
            "/api/v1/history/orders/{order_id}", {"order_id": order_id}
        ),
    }


@server.tool(annotations=READ)
async def get_fills(
    symbol: str | None = None,
    date: str | None = None,
    limit: int = 100,
    after: str | None = None,
) -> Any:
    """Your executions (fills), newest first."""
    return await _get(
        "/api/v1/history/fills", symbol=symbol, date=date, limit=limit, after=after
    )


# --- trading -----------------------------------------------------------------


def _order(
    symbol: str,
    side: Side,
    order_type: OrderType,
    quantity: int,
    price: float | None,
    stop_price: float | None,
    tif: Tif,
    visible_qty: int | None,
    trail_offset: float | None,
    smp_action: SmpAction | None,
    client_tag: str | None,
) -> dict[str, Any]:
    return _body(
        symbol=symbol,
        side=side,
        order_type=order_type,
        quantity=quantity,
        tif=tif,
        price=price,
        stop_price=stop_price,
        visible_qty=visible_qty,
        trail_offset=trail_offset,
        smp_action=smp_action,
        client_tag=client_tag,
    )


@server.tool(annotations=WRITE)
async def place_order(
    symbol: str,
    side: Side,
    quantity: int,
    order_type: OrderType = "LIMIT",
    price: float | None = None,
    stop_price: float | None = None,
    tif: Tif = "DAY",
    visible_qty: int | None = None,
    trail_offset: float | None = None,
    smp_action: SmpAction | None = None,
    client_tag: str | None = None,
) -> Any:
    """Submit an order and wait for the engine's ACK/REJECT.

    price is required for LIMIT, FOK, IOC, STOP_LIMIT and ICEBERG; stop_price for
    STOP and STOP_LIMIT; visible_qty for ICEBERG; trail_offset for TRAILING_STOP.
    MARKET takes no price. tif: DAY, GTC, ATO (opening auction), ATC (closing
    auction). Returns the order_id; fills arrive later (get_events / get_fills).
    """
    body = _order(
        symbol,
        side,
        order_type,
        quantity,
        price,
        stop_price,
        tif,
        visible_qty,
        trail_offset,
        smp_action,
        client_tag,
    )
    return await _call("POST", "/api/v1/orders", params=ACK, body=body)


@server.tool(annotations=WRITE)
async def amend_order(
    order_id: str, price: float | None = None, quantity: int | None = None
) -> Any:
    """Change price and/or total quantity of a working order (quantity is the new
    total, not an increment). Price changes and size increases lose time priority."""
    body = _body(price=price, quantity=quantity)
    return await _call(
        "PATCH",
        "/api/v1/orders/{order_id}",
        ids={"order_id": order_id},
        params=ACK,
        body=body,
    )


@server.tool(annotations=WRITE)
async def replace_order(
    order_id: str,
    symbol: str,
    side: Side,
    quantity: int,
    order_type: OrderType = "LIMIT",
    price: float | None = None,
    stop_price: float | None = None,
    tif: Tif = "DAY",
    visible_qty: int | None = None,
    trail_offset: float | None = None,
    smp_action: SmpAction | None = None,
    client_tag: str | None = None,
) -> Any:
    """Cancel order_id and submit a new order in its place (cancel/replace),
    e.g. to change order type or side, which amend cannot do."""
    body = _order(
        symbol,
        side,
        order_type,
        quantity,
        price,
        stop_price,
        tif,
        visible_qty,
        trail_offset,
        smp_action,
        client_tag,
    )
    return await _call(
        "POST",
        "/api/v1/orders/{order_id}/replace",
        ids={"order_id": order_id},
        params=ACK,
        body=body,
    )


@server.tool(annotations=DESTRUCTIVE)
async def cancel_order(order_id: str) -> Any:
    """Cancel one working order."""
    return await _call(
        "DELETE", "/api/v1/orders/{order_id}", ids={"order_id": order_id}, params=ACK
    )


@server.tool(annotations=DESTRUCTIVE)
async def cancel_all(symbol: str | None = None) -> Any:
    """Cancel all your working orders, or only those on `symbol`."""
    return await _call("POST", "/api/v1/mass-cancel", body=_body(symbol=symbol))


@server.tool(annotations=WRITE)
async def place_oco(
    oco_id: str,
    symbol: str,
    quantity: int,
    leg1: dict[str, Any],
    leg2: dict[str, Any],
    tif: Tif = "DAY",
    client_tag: str | None = None,
) -> Any:
    """One-cancels-other pair on one symbol: when one leg fills, the other is
    cancelled. Each leg is {side, order_type, price?, stop_price?, trail_offset?},
    e.g. a take-profit LIMIT SELL above market plus a protective STOP SELL below.
    oco_id is your own id, unique among your live pairs."""
    body = _body(
        oco_id=oco_id,
        symbol=symbol,
        quantity=quantity,
        tif=tif,
        client_tag=client_tag,
        leg1=leg1,
        leg2=leg2,
    )
    return await _call("POST", "/api/v1/oco", params=ACK, body=body)


@server.tool(annotations=DESTRUCTIVE)
async def cancel_oco(oco_id: str) -> Any:
    """Cancel both legs of an OCO pair."""
    return await _call(
        "DELETE", "/api/v1/oco/{oco_id}", ids={"oco_id": oco_id}, params=ACK
    )


@server.tool(annotations=WRITE)
async def place_combo(
    combo_id: str,
    legs: list[dict[str, Any]],
    tif: Tif = "DAY",
    smp_action: SmpAction | None = None,
    client_tag: str | None = None,
) -> Any:
    """Multi-symbol AON combo of 2-10 legs, each a child order on its own book.
    Each leg is {symbol, side, order_type, quantity, price?, stop_price?}.
    combo_id is your own id, used to cancel it.

    AON guards the entry only: if every leg can fill completely now, the legs
    are matched; otherwise none is matched on entry and all rest. Later fills
    are not atomic, so a combo carries leg risk: one leg can fill while another
    never does. The combo then ends FAILED (or CANCELLED if you cancel it), the
    open legs are cancelled, and the filled leg stays a real position. Watch
    combo.status events (PARTIALLY_MATCHED, MATCHED, FAILED) and check
    get_positions after a FAILED or CANCELLED combo."""
    body = _body(
        combo_id=combo_id,
        combo_type="AON",
        legs=legs,
        tif=tif,
        smp_action=smp_action,
        client_tag=client_tag,
    )
    return await _call("POST", "/api/v1/combos", params=ACK, body=body)


@server.tool(annotations=DESTRUCTIVE)
async def cancel_combo(combo_id: str) -> Any:
    """Cancel a working combo order."""
    return await _call(
        "DELETE", "/api/v1/combos/{combo_id}", ids={"combo_id": combo_id}, params=ACK
    )


# --- live events -------------------------------------------------------------


@server.tool(annotations=WRITE)
async def stream_subscribe(
    channels: list[Channel],
    symbols: list[str] | None = None,
    unsubscribe: bool = False,
) -> Any:
    """Add (or remove) public market-data channels to the event buffer.

    channels: book (top-of-book snapshots), trades (prints), depth (full
    ladder), auction (indicative and result). symbols: list, or omit for all.
    Session, circuit-breaker and news events, and your own order events, are
    always buffered. Keep subscriptions narrow: book/depth for all symbols is a
    lot of data.
    """
    stream = _require_stream()
    await stream.subscribe(symbols or ["*"], list(channels), remove=unsubscribe)
    return stream.status()


@server.tool(annotations=READ)
async def get_events(
    since: int = 0,
    feed: Literal["private", "market"] | None = None,
    types: list[str] | None = None,
    symbol: str | None = None,
    limit: int = 100,
    wait_seconds: float = 0,
) -> Any:
    """Buffered WebSocket events with cursor > since, oldest first.

    Pass the returned next_cursor as `since` on the next call to see only new
    events; cursors continue across connect/disconnect. limit is 1-1000.
    wait_seconds (max 60) long-polls until something arrives. feed 'private' =
    your own events (order.ack, order.fill, order.amended, order.cancelled,
    combo/oco acks...); 'market' = subscribed market data plus
    session/circuit_breaker/news. `types` filters on the event type, e.g.
    ["trade", "news", "session"].

    Lost events are reported, never hidden:
    - `dropped` names each feed whose bounded buffer (2000 events) evicted
      events after `since`;
    - a `stream.gap` event (`missed`: count) marks private events the gateway
      dropped for a slow socket;
    - after a WebSocket reconnect the private feed starts with an
      `orders.snapshot`: your orders and positions as the engine holds them;
    - `cursor_reset: true` means `since` came from an earlier server process,
      so the events start again from the oldest buffered.
    After a drop, a gap or a reset, rebuild your view with list_orders and
    get_positions.
    """
    if not 1 <= limit <= 1000:
        raise ToolError(f"limit must be between 1 and 1000, not {limit}")
    stream = _require_stream()
    cursor_reset = since > stream.cursor
    if cursor_reset:
        since = 0
    deadline = time.monotonic() + min(wait_seconds, 60.0)
    while True:
        seen = stream.cursor
        events = stream.events(
            since, feed=feed, types=types, symbol=symbol, limit=limit
        )
        remaining = deadline - time.monotonic()
        if events or remaining <= 0:
            break
        await stream.wait(seen, remaining)
    next_cursor = events[-1]["cursor"] if len(events) == limit else seen
    return {
        "events": events,
        "next_cursor": max(next_cursor, since),
        "dropped": stream.dropped(since, feed),
        "cursor_reset": cursor_reset,
    }


@server.tool(annotations=READ)
async def stream_status() -> Any:
    """WebSocket connection state, buffer sizes and active subscriptions.

    A feed is `connected` once the gateway accepted the key. `error` says why
    it is not: a feed whose API key the gateway refuses stays down; any other
    refusal (the gateway's reason is quoted) or network error is retried with
    a backoff of up to 10 s."""
    return _require_stream().status()


# --- generic access ----------------------------------------------------------


@server.tool(annotations=READ)
async def list_endpoints(
    area: Literal["trading", "market", "clearing", "audit"] | None = None,
    search: str | None = None,
) -> Any:
    """Discover REST endpoints callable through call_api, with their parameters
    and request-body fields (name, type, required; a nested object is named by
    its schema, e.g. legs: array[ComboLegRequest]).
    Areas: trading, market (reference, history, news), clearing and audit.
    Clearing: a trader key sees its own positions, exposure, trades, balances,
    settlements and daily P&L; summary, participants, symbols, flows,
    session-events, reconciliation and health need an ADMIN-role key.
    Audit needs an ADMIN-role key throughout. Most audit reads take a
    snapshot_id: pin one with POST /api/v1/audit/snapshots (body
    {"collection_id": "default"}; ids from GET /api/v1/audit/collections),
    then poll GET /api/v1/audit/snapshots/{snapshot_id} until `generation`
    is not null."""
    found = catalog.search(area, search)
    return {"count": len(found), "endpoints": found}


@server.tool(annotations=DESTRUCTIVE)  # it can DELETE orders and mass-cancel
async def call_api(
    method: Literal["GET", "POST", "PATCH", "DELETE"],
    path: str,
    params: dict[str, Any] | None = None,
    body: dict[str, Any] | None = None,
) -> Any:
    """Call any endpoint listed by list_endpoints, e.g.
    call_api("GET", "/api/v1/clearing/exposure"). Fill path parameters in
    `path`; query parameters go in `params`, JSON bodies in `body`.
    Admin and market-maker endpoints are not available."""
    return await _call(method, path, params=params, body=body)


def main() -> None:
    logging.getLogger("httpx").setLevel(logging.WARNING)
    server.run("stdio")


if __name__ == "__main__":
    main()
