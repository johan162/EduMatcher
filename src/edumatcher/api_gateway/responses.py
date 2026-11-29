"""Response models: the v1 contract of every REST reply.

Engine replies the gateway forwards are modelled by the msgen-generated body
models (``models/generated/rest``), so a reply and the bus payload it came from
are declared once, in ``spec/messages``. This module adds what only the gateway
knows: its own replies, the history rows it reads from pm-stats, and the
composites (bootstrap) it assembles.

Conventions (REST API review, D6):

* a collection reply is ``{"<plural>": [...], "count": n}``; a paginated one
  adds ``has_more`` and ``next_cursor`` (``null`` on the last page);
* no envelope nests inside another;
* a ``status`` field is a declared ``Literal``.

Every router serialises with ``exclude_unset`` (``routing.ContractRoute``), so a
field the engine omits stays omitted instead of becoming ``null``.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictFloat,
    StrictInt,
    create_model,
)

from edumatcher.compdb import store as compdb
from edumatcher.models.generated.rest import book as rest_book
from edumatcher.models.generated.rest import index as rest_index
from edumatcher.models.generated.rest import news as rest_news
from edumatcher.models.generated.rest import order as rest_order
from edumatcher.models.generated.rest import sim as rest_sim
from edumatcher.models.generated.rest import system as rest_system


class _Counted(BaseModel):
    count: int = Field(ge=0, description="Number of items in the list.")


class _Page(_Counted):
    has_more: bool = Field(description="Whether another page follows.")
    next_cursor: str | None = Field(
        description="Pass back as `after` for the next page; null on the last page."
    )


# ---------------------------------------------------------------------------
# Orders
# ---------------------------------------------------------------------------


class AmendAccepted(BaseModel):
    order_id: str
    request_tag: str | None = Field(description="Echo of the request's `request_tag`.")
    status: Literal["PENDING_AMEND", "ACKED", "REJECTED"]
    accepted: bool | None = Field(
        description="Engine verdict; null until acknowledged."
    )
    reject_code: str | None = Field(
        description="Why the amend was refused, when it was."
    )
    event: dict[str, Any] | None = Field(
        description="The engine's `order.amended` (or reject) event, once received."
    )
    ack_timeout: bool = Field(
        description="True when `?wait=ack` gave up waiting: the amend was sent and "
        "the outcome follows on the private WebSocket."
    )


class OrderList(rest_order.Orders, _Counted):
    """The caller's orders as the engine holds them."""


class CachedOrder(BaseModel):
    """The gateway's view of one order: as submitted, overlaid with every engine
    event since (ack, fills, amend, cancel), so further event fields may appear."""

    model_config = ConfigDict(extra="allow")

    order_id: str
    status: str | None = Field(
        default=None,
        description="Latest state, e.g. PENDING, NEW, PARTIAL, FILLED; absent until "
        "the gateway has seen one.",
    )
    client_tag: str | None = Field(description="Your label from submission, or null.")


class AdminCachedOrder(CachedOrder):
    gateway_id: str = Field(description="The gateway that owns the order.")


# ---------------------------------------------------------------------------
# Reference and account
# ---------------------------------------------------------------------------


class ConfigVersion(BaseModel):
    config_version: str = Field(description="Content hash of the reference bundle.")


class ReferenceSymbols(_Counted):
    symbols: list[rest_system.ReferenceSymbol]
    config_version: str


class ReferenceRiskView(rest_system.ReferenceRisk):
    config_version: str


class ReferenceIndexes(_Counted):
    indexes: list[rest_system.IndexDefinition]
    config_version: str


class ReferenceScheduleView(rest_system.ReferenceSchedule):
    config_version: str


class SymbolList(rest_system.Symbols, _Counted):
    """The symbols the caller can trade, resolved for its gateway."""


class NewsHeadline(rest_news.NewsEvent):
    resolution: Literal["CONFIRMED", "RETRACTED"] | None = Field(
        description=(
            "What became of a rumour: CONFIRMED or RETRACTED, null while it is "
            "open. Always null for a headline that is not a rumour."
        )
    )


class News(_Counted):
    news: list[NewsHeadline] = Field(description="Headlines, newest first.")
    total: int = Field(
        ge=0, description="Headlines matching the query, across all pages."
    )
    has_more: bool = Field(description="Whether another page follows.")
    sectors: dict[str, list[str]] = Field(description="Symbols each sector holds.")


_COMPANY_TYPES = {"TEXT": str, "INTEGER": int, "REAL": float}


def _company_field(column: compdb.Column) -> Any:
    kind = _COMPANY_TYPES[column.kind]
    annotation = kind if column.name in compdb.REQUIRED else kind | None
    return (annotation, Field(description=column.description))


#: Built from compdb's own column list, so the profile and the database cannot
#: disagree about which fields exist.
Company: type[BaseModel] = create_model(
    "Company",
    __doc__="The fictional company behind a symbol, stored and derived columns.",
    **{
        c.name: _company_field(c)
        for c in (*compdb.FIELDS, *(column for column, _ in compdb.DERIVED))
    },
)


class Session(rest_system.SessionStatus):
    session_timezone: str = Field(
        description="IANA zone of every wall-clock time and history `date` filter."
    )
    session_date: str = Field(description="Today's trading date in it, YYYY-MM-DD.")


class HaltList(rest_system.HaltStatus, _Counted):
    """Currently halted symbols."""


class QuoteList(rest_system.QuoteBootstrap, _Counted):
    """The caller's active market-maker quotes."""


class QuoteLegList(rest_system.QuoteLegs, _Counted):
    """Every leg of the caller's quotes."""


class PositionRow(BaseModel):
    symbol: str
    net_qty: int = Field(description="Signed: negative is short.")
    avg_cost: float = Field(description="Volume-weighted entry price.")
    last_price: float | None = Field(description="Last trade print; null before one.")
    market_value: float | None
    unrealized_pnl: float | None
    realized_pnl_session: float | None = Field(
        description="From the clearing ledger; null when clearing is not deployed."
    )
    realized_pnl_mtd: float | None
    realized_pnl_ytd: float | None


class Positions(_Counted):
    positions: list[PositionRow] = Field(description="Sorted by symbol.")


class Status(BaseModel):
    """Who the caller is."""

    gateway_id: str
    gateway_role: str = Field(description="TRADER, MARKET_MAKER or ADMIN.")
    gateway_count: int | None = Field(
        default=None, description="ADMIN only: connected gateways."
    )


# ---------------------------------------------------------------------------
# Market data (REST snapshots of the book.{symbol} stream)
# ---------------------------------------------------------------------------


class BookLevelView(rest_book.BookLevel):
    """One aggregated price level, with the price in ticks beside the display price."""

    price_ticks: int = Field(
        description="`price` in integer ticks: `price * 10**tick_decimals`."
    )


class TapeRow(rest_book.RecentTrade):
    """One print of the book's trade tape, with the price in ticks."""

    price_ticks: int = Field(
        description="`price` in integer ticks: `price * 10**tick_decimals`."
    )


class _BookStamp(BaseModel):
    symbol: str
    tick_decimals: int = Field(
        description="Price scale: 2 means prices move in 0.01 steps. Same value as "
        "`/reference/symbols`."
    )
    ts_ns: int = Field(
        description="When the engine produced this snapshot (epoch nanoseconds). "
        "The engine publishes a book when it changes, so a quiet book keeps an "
        "old stamp."
    )
    seq: int = Field(
        description="Market-data sequence of this snapshot on topic `book.{symbol}`: "
        "the `seq` the WebSocket `book` frame for the same snapshot carries. "
        "Ignore frames with `seq` at or below it."
    )


class BookView(_BookStamp):
    """The latest book snapshot for one symbol."""

    bids: list[BookLevelView] = Field(
        description="Best (highest) price first, at most `levels` entries."
    )
    asks: list[BookLevelView] = Field(
        description="Best (lowest) price first, at most `levels` entries."
    )
    last_price: float | None = Field(
        description="Last trade price; null until the symbol has traded."
    )
    last_price_ticks: int | None
    last_qty: int | None
    last_buy_price: float | None
    last_buy_price_ticks: int | None
    last_sell_price: float | None
    last_sell_price_ticks: int | None
    recent_trades: list[TapeRow] = Field(
        description="The last five prints, oldest first."
    )


class BookSummary(_BookStamp):
    """Best bid, best ask and last price of one symbol."""

    best_bid: BookLevelView | None = Field(description="Null on an empty bid side.")
    best_ask: BookLevelView | None = Field(description="Null on an empty ask side.")
    last_price: float | None = Field(
        description="Last trade price; null until the symbol has traded."
    )
    last_price_ticks: int | None


class BookSummaries(_Counted):
    books: list[BookSummary] = Field(description="Sorted by symbol.")


# ---------------------------------------------------------------------------
# History (pm-stats rows)
# ---------------------------------------------------------------------------


class OrderEventRow(BaseModel):
    seq: int
    ts: str = Field(description="ISO-8601 UTC.")
    event_type: str
    order_id: str
    gateway_id: str
    symbol: str
    side: str | None
    order_type: str | None
    tif: str | None
    price: float | None
    quantity: int | None
    remaining_qty: int | None
    status: str | None
    fill_price: float | None
    fill_qty: int | None
    trade_ids: str | None
    reason: str | None
    reject_code: str | None
    client_tag: str | None
    combo_parent_id: str | None
    oco_group_id: str | None
    priority_reset: int | None
    msg_id: str | None


class OrderEventPage(_Page):
    events: list[OrderEventRow]
    retained_from: str | None = Field(
        description="Where pm-stats prunes this gateway's events; null if never."
    )


class OrderTimeline(_Counted):
    events: list[OrderEventRow]
    retained_from: str | None


class TradeRow(BaseModel):
    ts: str
    trade_id: str
    symbol: str
    price: float
    quantity: int
    tick_decimals: int
    buy_gateway_id: str | None
    sell_gateway_id: str | None
    aggressor_side: str | None


class TradePage(_Page):
    trades: list[TradeRow]


class DailyRow(BaseModel):
    date: str
    symbol: str
    open_price: float | None
    high_price: float | None
    low_price: float | None
    close_price: float | None
    open_bid: float | None
    open_ask: float | None
    close_bid: float | None
    close_ask: float | None
    volume: int | None
    trade_count: int | None
    turnover: float | None
    vwap: float | None
    largest_trade_qty: int | None
    largest_trade_price: float | None
    tick_decimals: int | None


class DailyPage(_Page):
    daily: list[DailyRow]


class PriceSnapshotRow(BaseModel):
    ts: str
    symbol: str
    mid_price: float | None
    best_bid: float | None
    best_ask: float | None
    pct_change: float | None
    tick_decimals: int | None


class PriceSnapshotPage(_Page):
    snapshots: list[PriceSnapshotRow]


class IndexDailyRow(BaseModel):
    date: str
    index_id: str
    open_level: float | None
    high_level: float | None
    low_level: float | None
    close_level: float | None
    close_session_state: str | None
    open_aggregate_cap: float | None
    close_aggregate_cap: float | None
    update_count: int | None


class IndexDailyPage(_Page):
    daily: list[IndexDailyRow]


class IndexSnapshotRow(BaseModel):
    ts: str
    index_id: str
    level: float | None
    aggregate_cap: float | None
    divisor: float | None
    session_state: str | None
    day_open: float | None
    day_high: float | None
    day_low: float | None


class IndexSnapshotPage(_Page):
    snapshots: list[IndexSnapshotRow]


class IndexIds(_Counted):
    index_ids: list[str]


class IndexEvents(_Counted):
    events: list[rest_index.HistoryRecord] = Field(
        description="pm-index's structural records, oldest first."
    )
    warnings: list[str] = Field(description="Anything pm-index reported; often empty.")


# ---------------------------------------------------------------------------
# Admin
# ---------------------------------------------------------------------------


class TransitionApplied(BaseModel):
    requested_state: str
    status: Literal["APPLIED"]
    command_id: str


class ReloadApplied(BaseModel):
    status: Literal["RELOADED"]
    config_version: str | None


class SimSnapshot(BaseModel):
    available: bool = Field(description="False when pm-market-sim is not running.")
    state: rest_sim.SimState | None
    values: rest_sim.SimValue | None


class GatewayList(rest_system.Gateways, _Counted):
    """Every gateway the engine knows, with role and connection state."""


class RiskStateView(rest_system.RiskState, _Counted):
    """Live collar and circuit-breaker state per symbol."""


class AdminOrders(_Counted):
    orders: list[AdminCachedOrder]
    retention_sec: int = Field(description="How long terminal orders stay listed.")


class AuditEvent(BaseModel):
    timestamp: str
    topic: str
    gateway_id: str | None
    symbol: str | None
    order_id: str | None
    payload: str = Field(description="The original engine message, as JSON text.")


class OrderAudit(_Counted):
    order_id: str
    indexed_through: str | None = Field(
        description=(
            "Stamp of the newest line in the audit index, which is built by "
            "hand (`pm-audit-cli index`): later events are not in `events` yet. "
            "Null when the index records none."
        )
    )
    events: list[AuditEvent] = Field(description="Oldest first.")


class GatewayPositions(_Counted):
    gateway_id: str
    positions: list[rest_system.Position]


class PriceLevelView(rest_order.PriceLevelOrders, _Counted):
    """Every resting order on a symbol, optionally one price level, by arrival."""


class VolumeView(rest_system.Volume, _Counted):
    """Today's traded volume per symbol (`count` symbols) and venue totals."""


# ---------------------------------------------------------------------------
# Clearing (pm-clearing's clearing.db, pm-eod's eod.db)
#
# A money column of a clearing row comes twice: `<name>_ticks` as stored, in
# ticks of the row's `tick_decimals`, and `<name>` in display currency
# (`<name>_ticks / 10**tick_decimals`). Ticks of different symbols are
# different amounts of money, so only the display values may be added up
# across rows. Settlement amounts are a third unit: integer minor units of
# the display currency (2 decimals), named `*_minor`.
# ---------------------------------------------------------------------------


def _ticks(column: str) -> Any:
    return Field(description=f"`{column}` as stored, in ticks of `tick_decimals`.")


def _display(text: str) -> Any:
    return Field(description=f"{text}, in display currency.")


_TICK_DECIMALS = Field(
    description="Price scale of this row: its ticks are 10**-tick_decimals of the "
    "display currency."
)


class _Bounded(_Counted):
    has_more: bool = Field(
        description="More rows match than `limit` returned; narrow the filters "
        "(the date range, say) to see them."
    )


class ClearingPositionRow(BaseModel):
    gateway_id: str
    symbol: str
    net_qty: int = Field(description="Signed shares: negative is short.")
    tick_decimals: int = _TICK_DECIMALS
    avg_cost: float = _display("Volume-weighted entry price")
    avg_cost_ticks: float = _ticks("avg_cost")
    mark_price: float | None = _display(
        "Mark: the last trade price, or the end-of-day mark; null before one"
    )
    mark_price_ticks: int | None = _ticks("mark_price")
    realized_pnl: float = _display("Cumulative realized P&L")
    realized_pnl_ticks: float = _ticks("realized_pnl")
    unrealized_pnl: float = _display("Open P&L at the mark")
    unrealized_pnl_ticks: float = _ticks("unrealized_pnl")
    buy_qty: int = Field(description="Shares bought, cumulative.")
    sell_qty: int = Field(description="Shares sold, cumulative.")
    buy_notional: float = _display("Bought value, cumulative")
    buy_notional_ticks: int = _ticks("buy_notional")
    sell_notional: float = _display("Sold value, cumulative")
    sell_notional_ticks: int = _ticks("sell_notional")
    last_trade_ts_ns: int | None = Field(
        description="Exchange time of the last trade (epoch nanoseconds)."
    )
    updated_ts_ns: int = Field(
        description="When clearing last wrote the row (epoch nanoseconds)."
    )


class ClearingPositions(_Bounded):
    positions: list[ClearingPositionRow] = Field(description="By gateway, symbol.")


class ExposureRow(BaseModel):
    gateway_id: str
    symbol: str
    net_qty: int = Field(description="Signed shares: negative is short.")
    tick_decimals: int = _TICK_DECIMALS
    mark_price: float | None = _display("Mark; null before one")
    mark_price_ticks: int | None = _ticks("mark_price")
    net_notional: float | None = _display("`net_qty * mark_price`, signed")
    net_notional_ticks: int | None = _ticks("net_notional")
    gross_notional: float | None = _display("`abs(net_notional)`")
    gross_notional_ticks: int | None = _ticks("gross_notional")
    realized_pnl: float = _display("Cumulative realized P&L")
    realized_pnl_ticks: float = _ticks("realized_pnl")
    unrealized_pnl: float = _display("Open P&L at the mark")
    unrealized_pnl_ticks: float = _ticks("unrealized_pnl")
    total_pnl: float = _display("Realized plus unrealized")
    total_pnl_ticks: float = _ticks("total_pnl")


class Exposure(_Bounded):
    exposure: list[ExposureRow] = Field(
        description="Largest first by the `sort` measure, in display currency."
    )


class ClearingTradeRow(BaseModel):
    trade_id: str = Field(description="The engine's durable trade id.")
    ts_ns: int = Field(description="Exchange time of the print (epoch nanoseconds).")
    ingest_ts_ns: int = Field(
        description="When clearing wrote the trade (epoch nanoseconds); not an "
        "exchange time."
    )
    trade_date: str = Field(description="Trading day, in the session timezone.")
    symbol: str
    quantity: int
    tick_decimals: int = _TICK_DECIMALS
    price: float = _display("Trade price")
    price_ticks: int = _ticks("price")
    buy_gateway_id: str | None = Field(
        description="Null when the caller is not the buyer and not ADMIN."
    )
    sell_gateway_id: str | None = Field(
        description="Null when the caller is not the seller and not ADMIN."
    )
    buy_order_id: str | None = Field(
        description="Null with `buy_gateway_id`, or when not recorded."
    )
    sell_order_id: str | None = Field(
        description="Null with `sell_gateway_id`, or when not recorded."
    )
    aggressor_side: str | None = Field(
        description="As the engine sent it; not an aggressor signal for auctions."
    )
    match_type: str | None = Field(
        description="How the trade came about (`CONTINUOUS`, `CLOSING_AUCTION`, ...)."
    )
    msg_id: str | None = Field(
        description="The audit trail's message id of the print, when recorded."
    )


class ClearingTradePage(_Page):
    trades: list[ClearingTradeRow] = Field(description="Newest first.")
    retained_from: str | None = Field(
        description="Oldest trading day still held as raw trades (older ones are "
        "pruned; their daily rows remain); null when none are held."
    )


class ClearingDailyRow(BaseModel):
    trade_date: str
    gateway_id: str
    symbol: str
    tick_decimals: int = _TICK_DECIMALS
    traded_qty: int
    traded_notional: float = _display("Traded value")
    traded_notional_ticks: int = _ticks("traded_notional")
    buy_qty: int
    sell_qty: int
    buy_notional: float = _display("Bought value")
    buy_notional_ticks: int = _ticks("buy_notional")
    sell_notional: float = _display("Sold value")
    sell_notional_ticks: int = _ticks("sell_notional")
    net_amount: float = _display("`buy_notional - sell_notional`")
    net_amount_ticks: int = _ticks("net_amount")
    realized_pnl: float = _display("The day's realized P&L")
    realized_pnl_ticks: float = _ticks("realized_pnl")
    end_net_qty: int = Field(description="Position after the day's last trade.")
    end_avg_cost: float = _display("Average cost after the day's last trade")
    end_avg_cost_ticks: float = _ticks("end_avg_cost")
    end_unrealized_pnl: float = _display("Open P&L after the day's last trade")
    end_unrealized_pnl_ticks: float = _ticks("end_unrealized_pnl")
    last_trade_ts_ns: int | None
    updated_ts_ns: int


class ClearingDaily(_Bounded):
    daily: list[ClearingDailyRow] = Field(
        description="Newest day first, then gateway, symbol."
    )


class CloseSnapshotRow(BaseModel):
    trade_date: str = Field(description="The trading day the snapshot closed.")
    gateway_id: str
    symbol: str
    net_qty: int
    tick_decimals: int = _TICK_DECIMALS
    realized_pnl: float = _display("Cumulative realized P&L at the close")
    realized_pnl_ticks: float = _ticks("realized_pnl")
    unrealized_pnl: float = _display("Open P&L at the closing mark")
    unrealized_pnl_ticks: float = _ticks("unrealized_pnl")
    mark_price: float | None = _display("Closing mark; null before one")
    mark_price_ticks: int | None = _ticks("mark_price")


class CloseSnapshots(_Bounded):
    snapshots: list[CloseSnapshotRow] = Field(
        description="Newest close first, then gateway, symbol."
    )


class ClearingSymbolRow(BaseModel):
    symbol: str
    tick_decimals: int = Field(
        description="The symbol's finest recorded precision; every money value "
        "of the row is converted to it."
    )
    traded_qty: int = Field(
        description="Shares traded, counted once per side (a 100-share trade is 200)."
    )
    traded_notional: float = _display("Traded value, both sides")
    traded_notional_ticks: float = _ticks("traded_notional")
    realized_pnl: float = _display("Realized P&L of all gateways")
    realized_pnl_ticks: float = _ticks("realized_pnl")
    open_net_qty: int = Field(
        description="Sum of the current signed positions of all gateways; zero "
        "when every holder is a gateway. Not open interest."
    )
    open_long_qty: int = Field(
        description="Shares held long now, summed over the gateways that are "
        "long; `open_long_qty - open_short_qty = open_net_qty`."
    )
    open_short_qty: int = Field(
        description="Shares held short now (a positive count), summed over the "
        "gateways that are short."
    )
    long_holders: int = Field(description="Gateways long in the symbol now.")
    short_holders: int = Field(description="Gateways short in the symbol now.")
    open_unrealized_pnl: float = _display("Open P&L of all current positions")
    open_unrealized_pnl_ticks: float = _ticks("open_unrealized_pnl")


class ClearingSymbols(_Bounded):
    symbols: list[ClearingSymbolRow] = Field(description="By symbol.")


class NettingGatewayRow(BaseModel):
    gateway_id: str
    bought_value: float = _display("Value of the day's buys, every symbol")
    sold_value: float = _display("Value of the day's sells, every symbol")
    net_amount: float = _display(
        "Bought value minus sold value: positive is what the gateway pays for "
        "the day's trades, negative what it receives"
    )
    trade_count: int | None = Field(
        description="The day's trades the gateway was a side of; null when the "
        "day's raw trades are pruned."
    )


class ClearingNetting(BaseModel):
    trade_date: str | None = Field(
        description="The trading day, `YYYY-MM-DD`; null when the ledger has no "
        "day at all."
    )
    trades_retained: bool = Field(
        description="The day's raw trades are still kept; false once retention "
        "pruned them (the daily-row figures still answer)."
    )
    trade_count: int | None = Field(
        description="Trades that day, each once (a participant: its own); null "
        "when the raw trades are pruned."
    )
    traded_qty: int = Field(
        description="Shares traded that day, each trade once (a participant: "
        "its buys plus its sells)."
    )
    gross_value: float = _display(
        "Value of the day's trades, each once (a participant: its buys plus "
        "its sells)"
    )
    payment_count: int = Field(description="Gateways left with a non-zero net amount.")
    net_paid: float = _display("Sum of the positive net amounts")
    net_received: float = _display("Sum of the negative net amounts, as a positive")
    gateways: list[NettingGatewayRow] = Field(description="By gateway id.")


class FlowPair(BaseModel):
    buyer: str = Field(description="The buying gateway.")
    seller: str = Field(description="The selling gateway.")
    trades: int = Field(description="Trades between them that day.")
    quantity: int = Field(description="Shares the buyer bought from the seller.")
    value: float = _display("Their value, each trade converted with its precision")


class ClearingFlows(BaseModel):
    trade_date: str | None = Field(
        description="The trading day; null when the ledger has no day at all."
    )
    symbol: str | None = Field(description="The symbol filter, or null: all.")
    trades_retained: bool = Field(
        description="The day's raw trades are still kept; false once retention "
        "pruned them, and then there are no pairs."
    )
    pairs: list[FlowPair] = Field(description="Largest value first.")


class ReplayStart(BaseModel):
    net_qty: int = Field(
        description="The position before the day's first fill: the previous "
        "daily row's end, or 0."
    )
    tick_decimals: int = _TICK_DECIMALS
    avg_cost: float = _display("Its average cost")
    avg_cost_ticks: float = _ticks("avg_cost")


class ReplayStep(BaseModel):
    trade_id: str
    ts_ns: int = Field(description="Exchange time of the trade.")
    side: Literal["BUY", "SELL"] = Field(description="The gateway's side.")
    quantity: int
    kind: Literal["open", "add", "reduce", "close", "flip"] = Field(
        description="What the fill did: `open` from flat, `add` to the same "
        "side, `reduce` part of it, `close` to flat, `flip` through flat to the "
        "other side."
    )
    net_qty: int = Field(description="The position after the fill.")
    tick_decimals: int = _TICK_DECIMALS
    price: float = _display("The fill price")
    price_ticks: float = _ticks("price")
    avg_cost: float = _display("Average cost after the fill")
    avg_cost_ticks: float = _ticks("avg_cost")
    realized_delta: float = _display("P&L this fill realized")
    realized_delta_ticks: float = _ticks("realized_delta")
    realized_day: float = _display("P&L realized so far that day")
    realized_day_ticks: float = _ticks("realized_day")
    unrealized: float = _display("Unrealized P&L after the fill, at its price")
    unrealized_ticks: float = _ticks("unrealized")


class ReplayDailyRow(BaseModel):
    end_net_qty: int
    tick_decimals: int = _TICK_DECIMALS
    end_avg_cost: float = _display("Stored end-of-day average cost")
    end_avg_cost_ticks: float = _ticks("end_avg_cost")
    realized_pnl: float = _display("Stored realized P&L of the day")
    realized_pnl_ticks: float = _ticks("realized_pnl")


class PositionReplay(BaseModel):
    gateway_id: str
    symbol: str
    trade_date: str | None = Field(
        description="The day replayed; null when the pair never traded."
    )
    trades_retained: bool = Field(
        description="The day's raw trades are still kept; false once retention "
        "pruned them, and then there are no steps."
    )
    has_more: bool = Field(
        description="The day has more fills than the reply carries (5 000); "
        "the replay is then not checked."
    )
    start: ReplayStart
    steps: list[ReplayStep] = Field(description="The gateway's fills, in ledger order.")
    matches_daily_row: bool | None = Field(
        description="The replay ends on the day's stored daily row (net "
        "quantity, average cost, realized P&L); null when there is nothing to "
        "compare."
    )
    matches_position: bool | None = Field(
        description="On the pair's latest day: it ends on the stored position "
        "(net quantity, average cost); null otherwise."
    )
    daily_row: ReplayDailyRow | None = Field(
        description="The stored daily row, to show beside a mismatch."
    )


class ParticipantRow(BaseModel):
    gateway_id: str
    realized_pnl: float = _display(
        "Realized P&L over all symbols, each converted before the sum"
    )
    unrealized_pnl: float = _display("Open P&L over all symbols, likewise")
    total_pnl: float = _display("Realized plus unrealized")
    position_count: int = Field(description="Symbols the gateway has a row for.")
    open_position_count: int = Field(description="Of those, with `net_qty != 0`.")
    last_update_ts_ns: int | None = Field(
        description="Latest clearing write of any of its positions; null when "
        "it has none."
    )


class Participants(_Bounded):
    participants: list[ParticipantRow] = Field(description="By gateway id.")


class ParticipantLinks(BaseModel):
    """The scoped routes for the gateway's other views."""

    positions: str
    exposure: str
    trades: str
    daily: str
    close_snapshots: str
    gateway_sessions: str
    settlements: str
    balances: str


class ParticipantDetail(ParticipantRow):
    positions: list[ClearingPositionRow] = Field(description="By symbol.")
    latest_close_date: str | None = Field(
        description="Latest trading day with a close snapshot of the gateway."
    )
    links: ParticipantLinks


class GapPayload(BaseModel):
    """A jump clearing saw in the trade ids of its feed: trades it never got."""

    run_seq: int | None = Field(description="Engine run the ids belong to.")
    last_seq: int | None = Field(description="Last id sequence before the gap.")
    next_seq: int | None = Field(description="First id sequence after the gap.")
    missing_trades: int | None = Field(description="Ids skipped: trades not seen.")


class FeedGap(GapPayload):
    trade_date: str
    ts_ns: int = Field(description="Exchange time of the trade after the gap.")


class EodRunStep(BaseModel):
    step: str
    status: str
    message: str


class EodRun(BaseModel):
    trade_date: str
    status: Literal["ok", "failed", "report-failed"] = Field(
        description="`ok`: settled and reported. `failed`: not settled. "
        "`report-failed`: settled, statements not written."
    )
    started_at: str = Field(description="ISO-8601 UTC.")
    finished_at: str = Field(description="ISO-8601 UTC.")
    steps: list[EodRunStep] | None = Field(
        default=None,
        description="ADMIN only: each step's outcome and message. Omitted for a "
        "participant.",
    )


class ClearingSummary(BaseModel):
    participant_count: int = Field(description="Gateways with a position row.")
    open_position_count: int = Field(description="Position rows with `net_qty != 0`.")
    realized_pnl: float = _display(
        "Realized P&L of all gateways, each row converted before the sum"
    )
    unrealized_pnl: float = _display("Open P&L of all gateways, likewise")
    last_trade_ts_ns: int | None = Field(
        description="Exchange time of the newest trade any position records."
    )
    last_flush_ts_ns: int | None = Field(
        description="Latest clearing write of a position row: fills reach the "
        "ledger in batches, up to the flush interval (5 s by default) after the "
        "trade."
    )
    session_date: str | None = Field(
        description="Latest trading day clearing recorded a session event for."
    )
    gap_count: int = Field(description="Feed gaps clearing saw on `session_date`.")
    latest_gap: FeedGap | None = Field(description="The newest feed gap, any day.")
    eod_db_status: Literal["ok", "not_run", "unreadable"] = Field(
        description="The `pm-eod` ledger: `ok`; `not_run`, no ledger yet "
        "because pm-eod has not run here (expected on a new exchange); or "
        "`unreadable`, a fault."
    )
    last_eod_run: EodRun | None = Field(
        description="pm-eod's newest run; null when none, or the ledger is "
        "unavailable."
    )


# ---------------------------------------------------------------------------
# Bootstrap
# ---------------------------------------------------------------------------


class Capabilities(BaseModel):
    sessions_enabled: bool
    stats_db_available: bool
    audit_db_available: bool
    index_available: bool


class _Bootstrap(BaseModel):
    ts: str
    incomplete: list[str] = Field(
        description="Optional fields that came back null because their query failed."
    )
    session_timezone: str
    reference: rest_system.Reference
    session: Session | None
    halts: list[rest_system.HaltedSymbol] | None
    capabilities: Capabilities


class BootstrapTrader(_Bootstrap):
    gateway_id: str | None
    gateway_role: str = Field(description="TRADER, MARKET_MAKER, ADMIN or READ_ONLY.")
    positions: list[PositionRow]
    orders: list[rest_order.OrderDisplay]
    recent_fills: list[OrderEventRow] | None


class BootstrapMM(BootstrapTrader):
    quotes: list[rest_system.ActiveQuote] | None
    quote_legs: list[rest_system.QuoteLeg] | None


class BootstrapAdmin(_Bootstrap):
    gateway_id: str
    gateway_role: Literal["ADMIN"]
    gateways: list[rest_system.GatewayInfo] | None
    active_order_counts: dict[str, int]
    monitor_last_seq: dict[str, int]


class PhasePayload(BaseModel):
    state: str = Field(description="The session state entered, e.g. `CLOSED`.")
    prev_state: str | None = Field(description="The state left; null if unknown.")


class EodPayload(BaseModel):
    symbols_count: int = Field(description="Symbols the engine's EOD marked.")
    marked_symbols: list[str] = Field(description="Those symbols, sorted.")


class SessionEventRow(BaseModel):
    """One event clearing recorded; exactly one of `phase`, `gap`, `eod` is set,
    the one named by `event_type`."""

    id: int
    event_type: Literal["EOD", "PHASE", "GAP"]
    ts_ns: int = Field(
        description="When clearing observed the event (epoch nanoseconds); for a "
        "`GAP`, the exchange time of the trade after it."
    )
    trade_date: str = Field(description="Trading day, in the session timezone.")
    phase: PhasePayload | None = Field(default=None, description="`PHASE` only.")
    gap: GapPayload | None = Field(default=None, description="`GAP` only.")
    eod: EodPayload | None = Field(default=None, description="`EOD` only.")


class SessionEvents(_Bounded):
    events: list[SessionEventRow] = Field(description="Newest first.")


class GatewaySessionRow(BaseModel):
    gateway_id: str
    connected_at_ns: int = Field(
        description="When clearing saw the gateway connect (epoch nanoseconds)."
    )
    disconnected_at_ns: int | None = Field(
        description="When clearing saw it disconnect; null while connected, or "
        "when no disconnect was seen."
    )
    disconnect_reason: str | None


class GatewaySessions(_Bounded):
    sessions: list[GatewaySessionRow] = Field(description="Newest connect first.")


class ReconciliationRow(BaseModel):
    """A day, side, gateway and symbol where the raw trades and the daily row
    disagree."""

    side: Literal["BUY", "SELL"]
    trade_date: str
    gateway_id: str
    symbol: str
    raw_qty: int = Field(description="Shares counted from the raw trades.")
    summary_qty: int = Field(description="Shares on the daily row.")
    qty_diff: int = Field(description="`raw_qty - summary_qty`.")
    tick_decimals: int = _TICK_DECIMALS
    raw_notional: float = _display("Value counted from the raw trades")
    raw_notional_ticks: int = _ticks("raw_notional")
    summary_notional: float = _display("Value on the daily row")
    summary_notional_ticks: int = _ticks("summary_notional")
    notional_diff: float = _display("`raw_notional - summary_notional`")
    notional_diff_ticks: int = _ticks("notional_diff")


class Reconciliation(_Bounded):
    discrepancies: list[ReconciliationRow] = Field(
        description="Empty: no discrepancy in the compared, retained data -- not "
        "proof of a complete venue history."
    )
    retained_from: str | None = Field(
        description="Oldest trading day still held as raw trades."
    )
    compared_from: str | None = Field(
        description="First day actually compared: `from`, or `retained_from` if "
        "later. Null when no day of the range has raw trades left."
    )
    compared_to: str | None = Field(description="Last day compared; null likewise.")


class DatabaseHealth(BaseModel):
    available: bool = Field(description="Whether `clearing.db` could be read.")
    detail: str = Field(description="`readable`, or why it could not be read.")
    wal_mode: str | None = Field(description="The journal mode; `wal` expected.")
    trade_events_rows: int | None
    gateway_symbol_positions_rows: int | None
    gateway_daily_summary_rows: int | None
    last_trade_ts_ns: int | None = Field(
        description="Exchange time of the newest retained trade."
    )
    last_flush_ts_ns: int | None = Field(
        description="Latest clearing write of a daily row."
    )


class ProcessHealth(BaseModel):
    alive: bool = Field(
        description="Whether pm-clearing's receive loop answered a ping in time. "
        "A readable database alone does not prove it."
    )
    detail: str


class ClearingHealth(BaseModel):
    database: DatabaseHealth
    process: ProcessHealth


_MINOR = "integer minor units of the display currency (2 decimals: 1234 is 12.34)"


class SettlementRow(BaseModel):
    """One account's settlement for one trading day: the change in its
    close-to-close P&L, transferred. Not margin, collateral or a payment."""

    trade_date: str
    account: str = Field(
        description="A gateway id, or `EXCHANGE` (the rounding residual; ADMIN "
        "only)."
    )
    amount_minor: int = Field(
        description=f"The settlement, {_MINOR}. Positive: the exchange owes the "
        "gateway; negative: the gateway owes the exchange."
    )
    amount: str = Field(description="`amount_minor` as a signed decimal string.")
    detail: dict[str, str] = Field(
        description="Per symbol, the unrounded day P&L in display currency as a "
        "decimal string, same sign as `amount_minor`; their sum rounds to it."
    )
    run_status: Literal["ok", "failed", "report-failed"] | None = Field(
        description="pm-eod's run of `trade_date`; null if none is recorded."
    )


class Settlements(_Bounded):
    settlements: list[SettlementRow] = Field(
        description="Newest day first, then account."
    )
    runs: list[EodRun] = Field(
        description="pm-eod's runs in the date range, newest first, including "
        "days it ran but did not settle (`failed`)."
    )
    eod_db_available: bool = Field(
        description="False when pm-eod has not run here yet (no ledger): the "
        "lists are then empty because nothing is settled, not because of a fault."
    )


class BalanceRow(BaseModel):
    """A derived balance: the roster's opening balance plus the settlement
    amounts up to `as_of`. pm-eod stores no balance; this is the sum."""

    account: str
    opening_balance_minor: int = Field(
        description=f"From pm-eod's roster, {_MINOR}; 0 when not on it."
    )
    opening_balance: str = Field(description="As a signed decimal string.")
    settlement_total_minor: int = Field(
        description=f"Sum of the account's settlements up to `as_of`, {_MINOR}."
    )
    settlement_total: str = Field(description="As a signed decimal string.")
    balance_minor: int = Field(
        description="`opening_balance_minor + settlement_total_minor`."
    )
    balance: str = Field(description="As a signed decimal string.")


class Balances(_Counted):
    balances: list[BalanceRow] = Field(description="By account.")
    as_of: str | None = Field(
        description="The date the sums stop at, as requested; null for all."
    )
    last_settled_date: str | None = Field(
        description="The latest settled day the sums include; null when none."
    )
    eod_db_available: bool = Field(
        description="False when pm-eod has not run here yet (no ledger): the "
        "lists are then empty because nothing is settled, not because of a fault."
    )


# ---------------------------------------------------------------------------
# Audit (ADMIN): evidence collections, snapshots and the replay's read model
# ---------------------------------------------------------------------------


class AuditCollectionRow(BaseModel):
    id: str = Field(description="The collection id; requests name it, never a path.")
    available: bool = Field(description="Whether its directory can be read now.")
    reason: str | None = Field(
        description="Why not, as a stable code (`SOURCE_MISSING`); null when available."
    )
    files: int = Field(ge=0, description="Audit files (active, parts, archives) found.")


class AuditCollections(_Counted):
    collections: list[AuditCollectionRow]


class AuditSnapshotRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    collection_id: str = Field(
        min_length=1, max_length=32, description="The collection to pin, by id."
    )


class AuditSourceFile(BaseModel):
    name: str = Field(description="Relative to the collection, e.g. `audit.log`.")
    kind: Literal["active", "part", "archive"]
    size: int = Field(ge=0, description="Bytes in the file when pinned.")
    cutoff: int = Field(ge=0, description="Bytes the snapshot reads.")
    torn_bytes: int = Field(
        ge=0, description="A partial last line of the active file, left out."
    )
    sha256: str = Field(description="Hash of the bytes the snapshot reads.")
    day: str | None = Field(
        description="The trading day of a part or archive; null for the active file."
    )


class AuditRun(BaseModel):
    run: int = Field(
        description="Engine restart epoch within the snapshot, as `run` on "
        "`/events`: 0, then +1 at each later `system.startup`."
    )
    run_seq: int | None = Field(description="The engine's run (`system.startup`).")
    started_ts: str | None = Field(
        description="Receipt time of its `system.startup`; null when its records "
        "begin without one (the trail starts mid-run)."
    )
    config_sha256: str | None = Field(
        description="Hash of the configuration it announced; null when none."
    )
    first_ts: str = Field(description="Receipt time of its first record.")
    last_ts: str = Field(description="Receipt time of its last record.")
    records: int = Field(ge=0)
    with_envelope: int = Field(ge=0, description="Records with a causal envelope.")
    ordering: Literal["eseq", "legacy", "mixed"] = Field(
        description="`eseq`: every record carries the engine's sequence; "
        "`legacy`: none does (ordered by envelope time, receipt, position)."
    )


class AuditDay(BaseModel):
    day: str
    state: Literal["retained", "unmanifested", "unsealed", "retired", "missing"] = (
        Field(
            description="`retained`: archived and entered in the manifest; "
            "`unmanifested`: archived, no entry; `unsealed`: open day parts; "
            "`retired`: removed by retention (tombstone); `missing`: entered, but "
            "its archive is gone."
        )
    )
    files: list[str] = Field(description="The snapshot's files for the day.")
    content_ok: bool | None = Field(
        description="Its archive matches its manifest entry; null without an archive."
    )


class AuditCapability(BaseModel):
    available: bool
    reason: str | None = Field(description="Stable code; null when available.")
    detail: str = Field(
        description="The evidence behind the reason; when available, what it rests on, or empty."
    )


class AuditForensicsInput(BaseModel):
    name: str = Field(description="Relative to the data dir, e.g. `audit.log`, `stats.db`.")  # fmt: skip
    kind: Literal["audit", "store"]
    size: int = Field(ge=0)
    sha256: str


class AuditForensicsReport(BaseModel):
    sha256: str = Field(description="Hash of the report as pinned.")
    size: int = Field(ge=0)
    tool_version: str | None
    cut_trade_id: str | None = Field(
        description="The highest trade id present in every trade store the checks compared."
    )
    statuses: dict[str, int] = Field(description="Checks per status, PASS included.")
    inputs: list[AuditForensicsInput] = Field(description="Every file the checks read.")
    inputs_match: bool = Field(
        description="Whether its audit inputs are exactly the snapshot's audit files."
    )
    differing: list[str] = Field(description="Audit files the two disagree on.")


class AuditManifestProblem(BaseModel):
    day: str | None = Field(description="The day concerned; null for the chain itself.")
    message: str
    kind: Literal["chain", "content"]


class AuditManifest(BaseModel):
    state: Literal["absent", "verified", "failed"] = Field(
        description="`absent`: no `audit/manifest.jsonl`; `verified`: chain and "
        "archives check; `failed`: see `problems`."
    )
    entries: int = Field(ge=0)
    head_sha256: str | None = Field(
        description="Hash of the newest entry, to compare with a copy kept elsewhere."
    )
    anchored: bool = Field(
        description="Whether the head was checked against an independently kept "
        "copy. Always false in this release: a verified chain shows edits, not a "
        "rewritten chain."
    )
    problems: list[AuditManifestProblem]
    chain_ok: bool | None = Field(description="The hash chain links; null without a manifest.")  # fmt: skip
    content_ok: bool | None = Field(
        description="Every current day matches its archive; null without a manifest."
    )
    anchor: str | None = Field(
        description="The independently kept head it was checked against; null "
        "(no anchor is configured in this release)."
    )
    checked_at: str | None = Field(description="When it was verified (UTC).")


class AuditSymbol(BaseModel):
    symbol: str
    tick_decimals: int | None = Field(
        description="The scale its records state; null when none does (prices "
        "cannot be shown in money)."
    )


class AuditJobProgress(BaseModel):
    done: int = Field(ge=0)
    total: int = Field(ge=0)


AuditJobKind = Literal[
    "prepare",
    "verify",
    "forensics_import",
    "rerun",
    "queue",
    "export",
    "debrief",
    "scan",
    "threshold_sweep",
]


class AuditJob(BaseModel):
    job_id: str
    kind: AuditJobKind
    snapshot_id: str
    options: dict[str, Any]
    state: Literal[
        "queued", "running", "succeeded", "failed", "cancelled", "unavailable"
    ]
    stage: str | None = Field(description="What the worker is doing now.")
    progress: AuditJobProgress | None = Field(
        description="Measured progress, once the total is known; null before."
    )
    heartbeat_at: str | None = Field(description="The worker's last beat (UTC).")
    created_at: str
    started_at: str | None
    finished_at: str | None
    reason: str | None = Field(
        description="Why it ended other than by succeeding (`WORKER_LOST`, "
        "`TIMEOUT`, `CANCELLED`, `JOB_ERROR`, `DISK_LOW`, `NOT_ATTACHED`, or a "
        "source reason)."
    )
    detail: str | None
    result_id: str | None = Field(description="`GET /results/{id}` once it succeeded.")


class AuditExportItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["order", "episode", "finding", "gap", "gateway", "candidate"]
    ref: str = Field(min_length=1, max_length=80, description="As the basket names it: `<order id>:<run>`, an episode id, a finding's position, `<run>:<eseq>`, a gateway, or a behavioural candidate's `<detector>:<group id>` (from a succeeded scan).")  # fmt: skip


class AuditScanProfile(BaseModel):
    """A detector profile (design §4.3; decision D3: no default)."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64, pattern="^[A-Za-z0-9._-]+$")
    version: str = Field(min_length=1, max_length=80, description="A threshold sweep's versions are `<version>+<parameter>=<value>`.")  # fmt: skip
    detectors: dict[str, dict[str, Any]] = Field(
        max_length=50,
        description="Per detector id, every one of its parameters: `*_ns` as decimal strings, counts as integers, ratios as numbers.",  # fmt: skip
    )


class AuditJobOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    force: bool = Field(
        default=False, description="`prepare` only: rebuild a prepared snapshot."
    )
    order: str | None = Field(
        default=None,
        pattern="^[0-9a-f]{32}$",
        description="`queue`: the order (its full id) whose place in its level to follow.",
    )
    symbol: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        description="`queue`: the level's symbol.",
    )
    price_ticks: int | None = Field(
        default=None,
        ge=0,
        description="`queue`: the level's price, in the symbol's ticks.",
    )
    side: Literal["BUY", "SELL"] | None = Field(
        default=None, description="`queue`: one side of the level (default both)."
    )
    anonymise: bool = Field(
        default=False,
        description="`queue`: other gateways as `gateway A`, `B`, ..., and no order ids but the asked one.",
    )
    format: Literal["bundle", "csv", "parquet"] | None = Field(
        default=None, description="`export`: the evidence bundle of `items`, or the scope's tables as CSV or Parquet."  # fmt: skip
    )
    items: list[AuditExportItem] | None = Field(
        default=None, max_length=100, description="`export` `bundle`: the basket's items (at most 100)."  # fmt: skip
    )
    from_ns: str | None = Field(default=None, pattern="^[0-9]{1,20}$", description="`export` tables: window start, epoch ns.")  # fmt: skip
    to_ns: str | None = Field(default=None, pattern="^[0-9]{1,20}$", description="`export` tables: window end, epoch ns.")  # fmt: skip
    generation: int | None = Field(default=None, ge=1, description="`export`: the read-model generation the items were seen in (default the current).")  # fmt: skip
    question: str | None = Field(default=None, max_length=500, description="`export` `bundle`: the investigation question, for the summary.")  # fmt: skip
    gateway: str | None = Field(default=None, min_length=1, max_length=64, description="`debrief`: one gateway's own page only, every other gateway under an alias.")  # fmt: skip
    true_value: StrictBool = Field(default=False, description="`debrief`: include the simulator's true value (a finished session with simulator context only).")  # fmt: skip
    clips: StrictBool = Field(default=False, description="`debrief`: add teaching clips (SVG frame strips) of the notable episodes.")  # fmt: skip
    profile: AuditScanProfile | None = Field(default=None, description="`scan`: the detector profile to run (required; there is no default). `threshold_sweep`: the base profile.")  # fmt: skip
    detector: str | None = Field(default=None, min_length=1, max_length=64, description="`threshold_sweep`: the profile's detector to re-run.")  # fmt: skip
    parameter: str | None = Field(default=None, min_length=1, max_length=64, description="`threshold_sweep`: the detector's parameter to vary.")  # fmt: skip
    values: list[StrictInt | StrictFloat | str] | None = Field(default=None, min_length=2, max_length=12, description="`threshold_sweep`: the parameter's values to try (2-12, distinct; `*_ns` as decimal strings).")  # fmt: skip
    snapshots: list[str] | None = Field(default=None, max_length=8, description="`threshold_sweep`: other pinned snapshots to run it over too (at most 8), such as labelled scenario sessions.")  # fmt: skip


class AuditJobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: AuditJobKind
    snapshot_id: str = Field(min_length=1, max_length=64)
    options: AuditJobOptions = Field(default_factory=AuditJobOptions)


class AuditResult(BaseModel):
    job_id: str
    kind: AuditJobKind
    snapshot_id: str
    finished_at: str | None
    content: dict[str, Any] = Field(description="The kind's typed result.")


class AuditGap(BaseModel):
    kind: Literal["gap", "discontinuity"] = Field(
        description="`gap`: values skipped; `discontinuity`: repeated or decreasing."
    )
    run: int
    after_eseq: int
    next_eseq: int
    missing: int = Field(description="Messages lost (0 for a discontinuity).")
    before_ts: str = Field(description="Receipt time of the record before.")
    after_ts: str = Field(description="Receipt time of the record after.")
    file: str = Field(description="Where the record after was read.")
    line: int
    topics: dict[str, int] | None = Field(
        description="Lost messages per topic; null when the scope is unknown (a "
        "lost message's topic never spoke again)."
    )
    affects: list[str] = Field(
        description="The capabilities whose conclusions it may undermine: all that "
        "depend on completeness when the scope is unknown."
    )


class AuditPrerequisite(BaseModel):
    id: str
    label: str
    state: Literal["met", "missing", "unknown"] = Field(
        description="`unknown`: the records cannot show it."
    )
    detail: str
    at: str | None = Field(description="Receipt time where it first fails.")
    file: str | None
    line: int | None


class AuditEligibility(BaseModel):
    eligible: bool
    earliest_missing: str | None = Field(
        description="The prerequisite not met that fails first in the trail."
    )
    prerequisites: list[AuditPrerequisite] = Field(description="In checking order.")


class AuditClockOffset(BaseModel):
    measured: bool = Field(description="Measured from events both clocks observed.")
    offset_ns: str | None = Field(description="Simulator clock minus the engine's.")
    uncertainty_ns: str | None
    reason: str | None = Field(
        description="`NO_CO_OBSERVED_EVENTS` when not measured (no engine message the simulator recorded receiving is in the trail)."
    )
    detail: str


class AuditSimContext(BaseModel):
    source: str = Field(description="`market_sim_news.db` beside the trail.")
    sha256: str = Field(description="Of its rows; part of the snapshot id.")
    news_events: int
    value_jumps: int
    first_ns: str | None = Field(description="Its extent, on the simulator's clock.")
    last_ns: str | None
    offset: AuditClockOffset
    clock: Literal["simulator"]
    evidence: bool = Field(description="Always false: context, not audit evidence.")


class AuditSnapshot(BaseModel):
    snapshot_id: str
    generation: int | None = Field(
        description="The published read-model generation; null until its "
        "`prepare` job has succeeded (reads answer `409 NOT_PREPARED` before)."
    )
    prepare: AuditJob | None = Field(
        description="The latest `prepare` job of the snapshot; null when none was needed."
    )
    collection_id: str
    created_at: str = Field(description="When it was first pinned (UTC).")
    entries: int = Field(ge=0, description="Audit records it holds.")
    first_ts: str | None = Field(description="Receipt time of its first record.")
    last_ts: str | None = Field(description="Receipt time of its last record.")
    files: list[AuditSourceFile]
    runs: list[AuditRun]
    capabilities: dict[str, AuditCapability] = Field(
        description="Each analysis, and why it is unavailable when it is."
    )
    manifest: AuditManifest = Field(description="The evidence manifest when pinned.")
    days: list[AuditDay] = Field(
        description="Every day the files or the manifest know of, oldest first."
    )
    symbols: list[AuditSymbol] = Field(
        description="Every symbol a priced record names, by name."
    )
    forensics: AuditForensicsReport | None = Field(
        description="The attached `pm-sim-forensics` report (`forensics/` beside "
        "the collection); null when none is attached or it cannot be read."
    )
    gaps: list[AuditGap] = Field(
        description="Every break of the engine-wide sequence within a run."
    )
    eligibility: dict[str, AuditEligibility] = Field(
        description="`rerun` and `queue`: each prerequisite, and the earliest missing."
    )
    sim_context: AuditSimContext | None = Field(
        description="The simulator's history pinned as context; null when there is none."
    )


class AuditSource(BaseModel):
    file: str | None = Field(description="Audit file, relative to the collection.")
    line: int = Field(description="1-based line in that file.")


class AuditPrice(BaseModel):
    name: str
    raw: float = Field(description="As recorded (ticks for a `*_ticks` field).")
    display: float | None = Field(
        description="In money, with the recorded scale; null when no scale is known."
    )
    tick_decimals: int | None


class AuditRecord(BaseModel):
    key: str = Field(description="Canonical order key: run, sequence, receipt, read position.")  # fmt: skip
    run: int = Field(
        description="Engine restart epoch within the snapshot: 0 for the first "
        "run, +1 at each later `system.startup`."
    )
    eseq: int | None = Field(description="Engine socket-wide sequence.")
    topic_seq: int | None = Field(description="Per-topic sequence.")
    receipt_ts: str = Field(description="pm-audit's receipt stamp, as recorded.")
    receipt_ns: str = Field(description="The same, in epoch nanoseconds, as a string.")
    topic: str
    kind: str = Field(description="The topic with its gateway/symbol part removed.")
    symbol: str | None
    actor: str | None
    msg_id: str | None
    causation_id: str | None
    correlation_id: str | None
    late: bool = Field(description="Arrived after its reorder window closed.")
    fields: dict[str, Any] = Field(
        description="The recorded payload; every `*_ns` integer as a string."
    )
    prices: list[AuditPrice]
    source: AuditSource
    flags: list[str] = Field(
        description="What the replay could not name: `UNKNOWN_TOPIC`, `UNKNOWN_ENUM` "
        "(highlighted, never dropped)."
    )


class AuditFilterClause(BaseModel):
    field: str
    op: Literal[":", "<", "<=", ">", ">="]
    values: list[str | int] = Field(
        description="Typed: strings, or nanoseconds (durations as numbers; times, "
        "epoch ns, as decimal strings); after `:`, the alternatives."
    )
    text: str = Field(description="The clause as the server reads it.")


class AuditFilter(BaseModel):
    text: str = Field(
        description="The canonical filter: clauses sorted, values as read. Pass it "
        "back as `q`."
    )
    clauses: list[AuditFilterClause]


class AuditTotal(BaseModel):
    value: int
    qualifier: Literal["exact", "lower_bound"] = Field(
        description="`lower_bound`: at least this many (counting stopped)."
    )


class AuditReproduceApi(BaseModel):
    method: Literal["GET"]
    url: str = Field(description="The request that returns this response again.")


class AuditReproduceCli(BaseModel):
    command: str = Field(
        description="A `pm-audit-replay` command line selecting the same entities."
    )
    collection_id: str
    env: str = Field(
        description="The variable to set to the collection's directory "
        "(`audit_collections`); no path is ever sent."
    )
    note: str


class AuditReproduce(BaseModel):
    api: AuditReproduceApi
    cli: AuditReproduceCli | None
    cli_reason: str | None = Field(description="Why there is no command line.")


class AuditEventPage(_Page):
    snapshot_id: str
    generation: int = Field(description="The read-model generation this page is from.")
    filter: AuditFilter
    total: AuditTotal = Field(description="Every match of the filter, not this page.")
    events: list[AuditRecord] = Field(description="In canonical order.")
    reproduce: AuditReproduce


class AuditStoryEpisode(BaseModel):
    id: int = Field(description="Episode id, local to the snapshot's index.")
    kind: str
    anchor: str
    actor: str | None
    correlation_id: str | None
    root_msg_id: str | None
    symbol: str | None
    run: int = Field(description="Engine restart epoch, as `run` on `/events`.")
    run_seq: int | None = Field(description="`run_seq` as a payload stated it, if any.")
    opened: str
    closed: str | None
    outcome: str
    summary: str
    derived: dict[str, Any] = Field(
        description="pm-audit-replay's derived facts (receipt-clock seconds)."
    )


class AuditStoryBeat(BaseModel):
    episode: int
    seq: int
    sort_key: str
    msg_id: str | None
    causation_id: str | None
    correlation_id: str | None
    topic_seq: int | None
    eseq: int | None
    publisher_run: int
    receipt_ts: str
    topic: str
    kind: str
    role: str | None
    late: bool
    text: str = Field(description="The deterministic narration of this fact.")
    source: AuditSource
    fields: dict[str, Any]
    prices: dict[str, float]


class AuditStoryLink(BaseModel):
    from_: int = Field(alias="from")
    to: int
    relation: str
    confidence: Literal["RECORDED", "CERTAIN", "STRONG", "HEURISTIC", "NONE"]
    evidence: str

    model_config = ConfigDict(populate_by_name=True)


class AuditForensicsScope(BaseModel):
    stores: list[str] = Field(description="The stores the check reads.")
    cut_trade_id: str | None = Field(description="Trades compared up to this id.")


class AuditForensicsCheck(BaseModel):
    id: str = Field(description="The pm-sim-forensics check id, e.g. `E2`.")
    oracle: str | None
    title: str | None
    status: Literal["FAIL", "ERROR", "SKIPPED"]
    violations: int | None
    note: str
    samples: list[Any] = Field(description="Sample rows, as the report holds them.")
    scope: AuditForensicsScope


class AuditFinding(BaseModel):
    origin: Literal["replay", "forensics"] = Field(
        default="replay",
        description="pm-audit-replay, or an imported pm-sim-forensics check.",
    )
    code: str = Field(
        description="The replay's finding code, or `SIM_FORENSICS` for a check."
    )
    severity: Literal["info", "warn", "error"]
    lane: Literal["evidence", "consistency", "operations", "behaviour"]
    episode: int | None = Field(description="Null for a forensics check.")
    receipt_ts: str | None = Field(description="Null for a forensics check.")
    detail: str
    source: AuditSource | None = Field(description="Null for a forensics check.")
    episode_kind: str | None = None
    anchor: str | None = None
    check: AuditForensicsCheck | None = Field(
        default=None, description="The imported check, for `origin: forensics`."
    )
    pos: int | None = Field(
        default=None,
        description="Its place in the snapshot's ordered findings (`/findings/{pos}`); "
        "on `/findings` only.",
    )
    symbol: str | None = Field(default=None, description="Its episode's symbol.")
    gateway: str | None = Field(default=None, description="Its episode's gateway.")
    recurrence: int | None = Field(
        default=None, description="Findings of this code in the snapshot."
    )
    ref: str | None = Field(
        default=None,
        description="Its reference, stable across generations (`origin:code:file:line`, or `forensics:<check>`): what a disposition names.",  # fmt: skip
    )


class AuditStory(BaseModel):
    snapshot_id: str
    entity_kind: str
    entity_id: str = Field(description="The id in full (a prefix was accepted).")
    run_id: int | None
    depth: int
    episodes: list[AuditStoryEpisode]
    beats: list[AuditStoryBeat] = Field(description="In canonical order.")
    links: list[AuditStoryLink]
    anomalies: list[AuditFinding]
    reproduce: AuditReproduce


class AuditLane(BaseModel):
    available: bool
    reason: str | None = None
    count: int | None = Field(
        description="Findings in the lane (all of them, not this page); null when "
        "the lane is unavailable."
    )
    detail: str | None = Field(default=None, description="`behaviour`: which scan it counts, how many of its rules completed, or why there is nothing to count.")  # fmt: skip


class AuditForensicsSummary(BaseModel):
    available: bool = Field(description="Whether a matching report is merged.")
    reason: str | None = Field(
        description="`NOT_ATTACHED`, `REPORT_UNREADABLE` or `DIFFERENT_INPUTS`."
    )
    detail: str
    statuses: dict[str, int] | None = Field(
        description="The report's checks per status; null when none is readable."
    )


class AuditRules(BaseModel):
    detection: str | None = Field(description="The replay's detection settings.")
    rules_version: int | None = Field(description="The episode index's rules version.")
    version: str | None = Field(description="The version that built the read model.")


class AuditFindingPage(_Page):
    snapshot_id: str
    generation: int = Field(description="The read-model generation this page is from.")
    filter: AuditFilter
    total: AuditTotal = Field(description="Every match of the filter, not this page.")
    rules: AuditRules = Field(description="What produced the findings.")
    lanes: dict[str, AuditLane] = Field(description="Every finding, whatever the filter.")  # fmt: skip
    forensics: AuditForensicsSummary
    findings: list[AuditFinding] = Field(description="Worst first, then by time.")
    reproduce: AuditReproduce


class AuditCadence(BaseModel):
    observations: int = Field(ge=0, description="Book observations of the symbol in the snapshot.")  # fmt: skip
    median_interval_ns: str | None = Field(
        description="Median time between consecutive observations in one engine "
        "run; bins are never finer. Null with fewer than two."
    )
    min_interval_ns: str | None
    max_interval_ns: str | None


class AuditPriceLevel(BaseModel):
    price_ticks: int
    price: str | None = Field(
        description="At the recorded `tick_decimals`; null when none is recorded."
    )


class AuditMask(BaseModel):
    kind: Literal["gap", "halt"] = Field(
        description="`gap`: records were lost (no cells); `halt`: the symbol was "
        "halted (the observed book keeps its cells)."
    )
    from_ns: str
    to_ns: str
    detail: str


class AuditPhase(BaseModel):
    phase: str | None = Field(description="Session phase; null when unknown.")
    from_ns: str
    to_ns: str


class AuditHeatmapColumn(BaseModel):
    start_ns: str
    end_ns: str
    covered_ns: str = Field(description="Time in the bin some observation was valid.")
    observations: int = Field(ge=0, description="Observations valid in the bin.")
    age_ns: str | None = Field(
        description="Age of the newest observation at the end of its time in the "
        "bin; null when none."
    )
    masks: list[Literal["gap", "halt"]]
    bids: list[tuple[int, float]] = Field(
        description="`[price_ticks, displayed qty]`, the quantity weighted by the "
        "time each observation covered."
    )
    asks: list[tuple[int, float]]


class AuditHeatmap(BaseModel):
    snapshot_id: str
    symbol: str
    clock: Literal["receipt"] = Field(description="The clock every time is on.")
    tick_decimals: int | None
    from_ns: str
    to_ns: str
    bin_ns: str
    bins: int
    requested_bins: int
    cadence: AuditCadence
    levels: list[AuditPriceLevel] = Field(description="Every level with a cell, low to high.")  # fmt: skip
    columns: list[AuditHeatmapColumn]
    masks: list[AuditMask]
    phases: list[AuditPhase]
    reproduce: AuditReproduce


class AuditLifelineSegment(BaseModel):
    start_ns: str
    end_ns: str
    price_ticks: int | None = Field(
        description="Limit price; the stop price while `stop`; null while `market`."
    )
    displayed_qty: int = Field(ge=0, description="Shown on the book; 0 unless `book`.")
    state: Literal["book", "stop", "market"]
    cause: Literal["admission", "fill", "refill", "amend", "trigger"] = Field(
        description="What started this segment."
    )


class AuditLifeline(BaseModel):
    order_id: str
    run: int = Field(description="Engine restart epoch, as `run` on `/events`.")
    gateway: str | None
    side: str | None
    order_type: str | None = Field(description="Null for a quote leg.")
    quote_id: str | None
    start_ns: str = Field(
        description="Admission: the accepted `order.ack`/`quote.ack`."
    )
    start_censored: bool = Field(description="Admitted before the window.")
    end: Literal[
        "filled", "cancel.owner", "cancel.system", "expired", "open", "censored"
    ] = Field(
        description="`open`: still resting when its run's records end; "
        "`censored`: the window ends first."
    )
    end_ns: str | None
    end_reason: str | None = Field(description="The engine's reason for `cancel.system`.")  # fmt: skip
    filled_qty: int = Field(ge=0)
    segments: list[AuditLifelineSegment] = Field(
        description="Clipped to the window; a new one at each amendment, fill, "
        "iceberg refill or trigger."
    )


class AuditLifelineLevel(BaseModel):
    side: str | None
    state: Literal["book", "stop", "market"]
    price_ticks: int | None
    orders: int
    segments: int
    max_displayed_qty: int
    from_ns: str
    to_ns: str
    ends: dict[str, int] = Field(
        description="How the lifelines whose last segment is here ended."
    )


class AuditLifelines(BaseModel):
    snapshot_id: str
    symbol: str
    clock: Literal["receipt"]
    tick_decimals: int | None
    from_ns: str
    to_ns: str
    filter: AuditFilter
    total: AuditTotal = Field(description="The orders the filter passes.")
    aggregated: bool = Field(
        description="True when `segments` exceeds `segment_cap`: `lifelines` is "
        "empty and `levels` holds per-level aggregates."
    )
    segment_cap: int
    segments: int = Field(description="Segments in the window (all of them).")
    without_admission: int = Field(
        description="Orders of the symbol with events but no admission in their "
        "run (e.g. restored by a restart): no lifeline."
    )
    lifelines: list[AuditLifeline]
    levels: list[AuditLifelineLevel]
    reproduce: AuditReproduce


class AuditSources(BaseModel):
    state: Literal["ok", "failed"] = Field(
        description="The retained files now, by size and modification time."
    )
    reason: str | None = Field(description="`SOURCE_MISSING` or `SOURCE_CHANGED`.")
    detail: str


class AuditVerifySummary(BaseModel):
    job_id: str
    state: str
    reason: str | None
    finished_at: str | None
    checked_at: str | None
    changed: list[str] = Field(description="Pinned files whose bytes differ now.")
    missing: list[str]


class AuditIntegrity(BaseModel):
    state: Literal["absent", "checked_unanchored", "checked_anchored", "failed"] = (
        Field(
            description="`failed` when the manifest, a pinned file or the latest verify "
            "failed; `checked_unanchored` when they pass but no copy of the head is "
            'kept off this host; `absent`: no manifest. Never "verified".'
        )
    )
    manifest: AuditManifest
    files: list[AuditSourceFile]
    days: list[AuditDay]
    sources: AuditSources
    verify: AuditVerifySummary | None = Field(
        description="The latest `verify` job; null when none ran."
    )


class AuditEvidenceFirst(BaseModel):
    receipt_ts: str
    severity: str
    detail: str
    source: AuditSource


class AuditEvidenceCount(BaseModel):
    count: int = Field(description="Zero is a measured zero.")
    first: AuditEvidenceFirst | None


class AuditCoverageBlock(BaseModel):
    entries: int
    first_ts: str | None
    last_ts: str | None
    runs: list[AuditRun]
    gaps: list[AuditGap]
    torn_bytes: int = Field(description="A partial last line left out of the snapshot.")
    evidence: dict[str, AuditEvidenceCount] = Field(
        description="The replay's evidence findings, per code."
    )


class AuditLinks(BaseModel):
    total: int
    by_confidence: dict[str, int] = Field(
        description="`RECORDED`, `CERTAIN`, `STRONG`, `HEURISTIC`, `NONE`."
    )
    records: int
    with_envelope: int = Field(description="Records carrying a causal envelope.")


class AuditIndex(BaseModel):
    generation: int
    built_at: str | None
    records: int | None
    detection: str | None
    version: str | None = Field(description="The version that built it.")
    rules_version: int | None
    current_version: str
    current_rules_version: int
    current_detection: str
    stale: bool = Field(
        description="Built by another version, rules or detection than this "
        "gateway's: rebuild with `prepare` and `force`."
    )
    stale_reason: str | None
    prepare: AuditJob | None = Field(description="The latest `prepare` job.")


class AuditCoverage(BaseModel):
    snapshot_id: str
    generation: int = Field(description="The read-model generation this answer is from.")  # fmt: skip
    current_generation: int | None = Field(
        description="The newest; a view keeps its own until it chooses to move."
    )
    integrity: AuditIntegrity
    coverage: AuditCoverageBlock
    links: AuditLinks = Field(description="Link confidence, as the replay states it.")
    behaviour: AuditCapability = Field(description="Behavioural strength (R2).")
    clocks: dict[str, AuditEvidenceCount] = Field(
        description="Engine, client and receipt clock warnings, per code."
    )
    eligibility: dict[str, AuditEligibility]
    index: AuditIndex
    reproduce: AuditReproduce


class AuditEpisode(BaseModel):
    id: int = Field(description="The episode, local to the snapshot's index.")
    kind: str = Field(description="The replay's episode kind.")
    anchor: str = Field(description="Its order, trade, quote, OCO, combo or command id.")  # fmt: skip
    actor: str | None
    symbol: str | None
    run: int
    opened: str
    closed: str | None
    opened_ns: str
    closed_ns: str | None
    outcome: str
    summary: str = Field(description="pm-audit-replay's one-line narration.")
    correlation_id: str | None
    findings: int
    worst: Literal["info", "warn", "error"] | None
    weakest_link: str | None = Field(description="Its weakest link's confidence.")
    unknown: list[str] = Field(description="`UNKNOWN_TOPIC`, `UNKNOWN_ENUM` in its records.")  # fmt: skip
    side: str | None = Field(description="An order's; null for other kinds.")
    type: str | None
    end: str | None
    lifetime_ns: str | None
    phase: str | None = Field(description="The phase an order was admitted in.")
    start_censored: bool = Field(description="It began before the window.")
    end_censored: bool = Field(
        description="It continues after the window, or is still open when the records end."
    )


class AuditEpisodeWindow(BaseModel):
    from_ns: str | None
    to_ns: str | None


class AuditRawScope(BaseModel):
    q: str = Field(description="The `/audit/events` filter with the same scope.")
    dropped: list[str] = Field(description="Clauses no raw record has.")


class AuditEpisodePage(_Page):
    snapshot_id: str
    generation: int
    filter: AuditFilter
    total: AuditTotal
    window: AuditEpisodeWindow
    raw: AuditRawScope
    episodes: list[AuditEpisode] = Field(description="In opening order.")
    reproduce: AuditReproduce


class AuditEpisodeFinding(BaseModel):
    code: str
    severity: Literal["info", "warn", "error"]
    lane: Literal["evidence", "consistency", "operations", "behaviour"]
    receipt_ts: str
    detail: str
    source: AuditSource


class AuditEpisodeRecord(AuditRecord):
    role: str = Field(description="Its role in the episode.")


class AuditEpisodeDetail(BaseModel):
    snapshot_id: str
    generation: int
    episode: AuditEpisode
    findings: list[AuditEpisodeFinding]
    events: list[AuditEpisodeRecord] = Field(description="In episode order.")
    reproduce: AuditReproduce


class AuditGraphNode(AuditEpisode):
    level: int = Field(description="Links from the root.")
    more: int = Field(description="Neighbours left out (beyond the depth or the cap).")


class AuditGraphEdge(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    from_: int = Field(alias="from")
    to: int
    relation: str
    confidence: str
    evidence: str
    recorded: bool = Field(description="Stated by the records, not inferred by the replay.")  # fmt: skip


class AuditGraph(BaseModel):
    snapshot_id: str
    generation: int
    root: int
    depth: int
    recorded_only: bool
    node_cap: int
    truncated: bool = Field(description="The node cap left nodes out.")
    omitted: int = Field(description="Neighbours of the shown nodes left out.")
    nodes: list[AuditGraphNode]
    edges: list[AuditGraphEdge]
    reproduce: AuditReproduce


class AuditAnalyzeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    snapshot_id: str = Field(min_length=1, max_length=64)
    measure: str = Field(description="`orders`, `owner_cancel_rate` or `median_lifetime`.")  # fmt: skip
    dimensions: list[str] = Field(
        default_factory=list,
        description="Up to two of `gateway`, `symbol`, `phase`, `type`, `side`, `end`, `run`.",  # fmt: skip
    )
    q: str | None = Field(default=None, max_length=500, description="An episodes filter.")  # fmt: skip
    from_ns: str | None = Field(default=None, pattern="^[0-9]{1,20}$", description="Window start, epoch ns.")  # fmt: skip
    to_ns: str | None = Field(default=None, pattern="^[0-9]{1,20}$", description="Window end, epoch ns.")  # fmt: skip


class AuditMeasure(BaseModel):
    id: str
    label: str
    unit: str
    definition: str
    population: str


class AuditDimension(BaseModel):
    id: str
    label: str


class AuditDrill(BaseModel):
    q: str = Field(description="The `/audit/episodes` filter of the cell's rows.")
    from_ns: str | None
    to_ns: str | None


class AuditCell(BaseModel):
    keys: dict[str, str | int | None]
    value: float | int | None = Field(description="Null when there is nothing to measure.")  # fmt: skip
    numerator: int | None
    denominator: int | None
    n: int = Field(description="The rows the value is over.")
    drill: AuditDrill | None


class AuditPostReproduce(BaseModel):
    method: Literal["POST"]
    url: str
    body: dict[str, Any]


class AuditAnalysisReproduce(BaseModel):
    api: AuditPostReproduce
    cli: AuditReproduceCli | None
    cli_reason: str | None


class AuditAnalysis(BaseModel):
    snapshot_id: str
    generation: int
    measure: AuditMeasure
    dimensions: list[AuditDimension]
    filter: AuditFilter
    total: AuditTotal = Field(description="The population.")
    cells: list[AuditCell]
    reproduce: AuditAnalysisReproduce


class AuditCardRule(AuditRules):
    code: str
    lane: str
    severity: str
    measured: str = Field(description="What the finding measured (its detail).")
    check: AuditForensicsCheck | None = Field(description="An imported check's own record.")  # fmt: skip


class AuditCard(BaseModel):
    claim: str = Field(description="What the finding states, in plain language.")
    not_established: str = Field(description="What it does not show.")
    counter_explanations: list[str] = Field(
        description="The strongest other explanations to rule out, first first."
    )
    rule: AuditCardRule


class AuditFindingCard(BaseModel):
    snapshot_id: str
    generation: int
    finding: AuditFinding
    card: AuditCard
    episode: AuditEpisode | None = Field(description="The episode it is on; null for a check.")  # fmt: skip
    sources: list[AuditSource] = Field(description="The source lines behind it.")
    reproduce: AuditReproduce


class AuditMetric(BaseModel):
    label: str
    unit: str
    definition: str
    formula: str
    denominator: str | None
    policy: str | None


class AuditRatio(BaseModel):
    value: float | None = Field(description="Null when the denominator is zero.")
    numerator: int
    denominator: int
    reason: str | None = Field(description="Why it is null.")


class AuditCohortRatio(AuditRatio):
    censored: int = Field(description="Orders still open at the end (in the cohort).")


class AuditPolicyRatio(AuditRatio):
    policy: str = Field(description="The amendment policy of the denominator.")


class AuditLifetime(BaseModel):
    median_ns: str | None = Field(
        description="Over ended orders; null when none ended."
    )
    n: int = Field(description="Ended orders.")
    censored: int = Field(description="Orders still open: left out of the median.")


class AuditTicks(BaseModel):
    ticks: int | None
    money: str | None = Field(description="At the recorded tick scale; null without one.")  # fmt: skip


class AuditValue(BaseModel):
    ticks: int = Field(description="Sum of price ticks times quantity.")
    money: str | None = Field(description="At the recorded tick scale, exactly.")
    reason: str | None = Field(description="`NO_TICK_SCALE` when money is null.")


class AuditOutcomeEnd(BaseModel):
    end: str = Field(description="filled, cancel.owner, cancel.system, expired or open.")  # fmt: skip
    reason: str | None = Field(description="A system cancellation's reason.")
    orders: int
    partially_filled: int = Field(description="Of these, orders with some but not all shares filled.")  # fmt: skip


class AuditOutcomes(BaseModel):
    """The order outcome funnel: entries, quote legs apart."""

    submitted: int = Field(description="rejected + admitted.")
    rejected: int
    reject_reasons: dict[str, int] = Field(description="Per the engine's reject code.")
    admitted: int = Field(description="The sum of `ends`.")
    ends: list[AuditOutcomeEnd]


class AuditParticipant(BaseModel):
    gateway: str
    commands: dict[str, int] = Field(description="Submitted commands per family.")
    executions: int
    orders_admitted: int
    quote_legs: int
    owner_cancels: int
    system_cancels: dict[str, int] = Field(
        description="Per the engine's cancel reason."
    )
    open: int = Field(description="Admitted orders and legs still open at the end.")
    cancelled_order_rate: AuditCohortRatio
    message_to_trade: AuditRatio
    lifetime: AuditLifetime
    symbols: list[str] = Field(description="Symbols it traded or had orders in.")
    outcomes: AuditOutcomes


class AuditParticipantSymbol(BaseModel):
    symbol: str
    tick_decimals: int | None
    orders: int
    bought_qty: int
    sold_qty: int
    bought_value: AuditValue
    sold_value: AuditValue
    admitted_qty: int = Field(description="Under the amendment policy.")
    executed_qty: int
    fill_ratio: AuditPolicyRatio


class AuditSymbolRow(BaseModel):
    symbol: str
    tick_decimals: int | None
    executions: int
    volume: int = Field(description="Shares of this symbol.")
    value: AuditValue
    low: AuditTicks
    high: AuditTicks
    first: AuditTicks
    last: AuditTicks
    orders_admitted: int
    quote_legs: int
    owner_cancels: int
    system_cancels: dict[str, int]
    gateways: list[str]


class AuditScope(BaseModel):
    records: int
    runs: int
    first_ts: str | None
    last_ts: str | None
    gateways: list[str]
    symbols: list[str]


class AuditActivity(BaseModel):
    executions: int
    duplicate_trades: int = Field(description="Repeated trade identities, not counted.")
    orders_admitted: int
    quote_legs: int
    owner_cancels: int
    system_cancels: dict[str, int]
    commands: dict[str, int]


class AuditEvidenceHealth(BaseModel):
    gaps: int = Field(description="Engine-wide sequence gaps.")
    manifest: str
    unavailable: dict[str, str] = Field(description="Capability -> reason.")


class AuditSummary(BaseModel):
    snapshot_id: str
    generation: int
    scope: AuditScope
    activity: AuditActivity
    findings: dict[str, AuditLane]
    evidence: AuditEvidenceHealth
    metrics_version: int
    metrics: dict[str, AuditMetric]
    reproduce: AuditReproduce


class AuditParticipants(_Counted):
    snapshot_id: str
    generation: int
    participants: list[AuditParticipant]
    metrics_version: int
    metrics: dict[str, AuditMetric]
    reproduce: AuditReproduce


class AuditParticipantDetail(BaseModel):
    snapshot_id: str
    generation: int
    participant: AuditParticipant
    symbols: list[AuditParticipantSymbol]
    metrics_version: int
    metrics: dict[str, AuditMetric]
    reproduce: AuditReproduce


class AuditSymbols(_Counted):
    snapshot_id: str
    generation: int
    symbols: list[AuditSymbolRow]
    metrics_version: int
    metrics: dict[str, AuditMetric]
    reproduce: AuditReproduce


class AuditQualityPrice(BaseModel):
    ticks: float
    money: str | None


class AuditQualitySpread(BaseModel):
    ticks: float | None
    money: str | None
    weighting: Literal["time"]
    reason: str | None


class AuditQualityAverages(BaseModel):
    share_weighted: AuditQualityPrice | None
    trade_weighted: AuditQualityPrice | None


class AuditQualityEffective(AuditQualityAverages):
    n: int


class AuditQualityExcluded(BaseModel):
    gap_ns: str
    halt_ns: str
    unobserved_ns: str
    other_phase_ns: str
    one_sided_ns: str


class AuditQualityCoverage(BaseModel):
    window_ns: str
    eligible_ns: str
    excluded: AuditQualityExcluded = Field(description="With eligible_ns, adds up to the window.")  # fmt: skip


class AuditQualityDepth(BaseModel):
    within_ticks: int
    bid: float | None = Field(description="Time-weighted displayed shares.")
    ask: float | None
    weighting: Literal["time"]


class AuditQualityPresence(BaseModel):
    two_sided_ns: str
    one_sided_ns: str
    two_sided_share: float | None


class AuditQualityPhase(BaseModel):
    phase: str
    observed_ns: str
    two_sided_ns: str
    quoted_spread: AuditQualityPrice | None


class AuditQualityTrades(BaseModel):
    total: int
    auction_prints: int = Field(description="Counted, never benchmarked.")
    outside_continuous: int
    no_mid_before: int = Field(description="Excluded: no eligible mid(t-).")
    benchmarked: int


class AuditQualityHorizonExcluded(BaseModel):
    no_mid_after: int
    not_covered: int = Field(description="The horizon runs past the evidence.")


class AuditQualityHorizon(BaseModel):
    horizon: str
    horizon_ns: str
    n: int
    price_impact: AuditQualityAverages
    realized_spread: AuditQualityAverages
    excluded: AuditQualityHorizonExcluded


class AuditQuality(BaseModel):
    snapshot_id: str
    symbol: str
    generation: int
    clock: Literal["receipt"]
    tick_decimals: int | None
    from_ns: str
    to_ns: str
    coverage: AuditQualityCoverage
    quoted_spread: AuditQualitySpread
    depth: AuditQualityDepth
    presence: AuditQualityPresence
    phases: list[AuditQualityPhase]
    trades: AuditQualityTrades
    effective_spread: AuditQualityEffective
    horizons: list[AuditQualityHorizon]
    metrics_version: int
    metrics: dict[str, AuditMetric]
    reproduce: AuditReproduce


class AuditContextProvenance(BaseModel):
    source: str
    sha256: str
    clock: Literal["simulator"]
    evidence: bool
    offset: AuditClockOffset


class AuditPrePublication(BaseModel):
    available: bool
    reason: str | None = Field(
        description="`CLOCK_OFFSET_UNKNOWN`, or `CLOCK_OFFSET_EXCEEDS_WINDOW`."
    )


class AuditNewsEvent(BaseModel):
    id: str
    ts_ns: str = Field(description="On the simulator's clock.")
    engine_ts_ns: str | None = Field(description="Null while the offset is unmeasured.")
    scope: str
    targets: list[str]
    kind: str
    status: str
    headline: str
    sentiment: float
    credibility: float | None = Field(
        default=None, description="A rumour's; absent otherwise."
    )
    related_id: str
    resolution: str | None = Field(description="What became of a rumour.")
    pre_publication: AuditPrePublication


class AuditValueJump(BaseModel):
    ts_ns: str = Field(description="On the simulator's clock.")
    symbol: str
    log_jump: float
    value: float = Field(description="The true value after the jump (ground truth).")


class AuditContext(BaseModel):
    snapshot_id: str
    generation: int
    kind: str
    provenance: AuditContextProvenance
    window: str
    news: list[AuditNewsEvent]
    value_jumps: list[AuditValueJump]
    reproduce: AuditReproduce


class AuditFlowPair(BaseModel):
    seller: str
    buyer: str
    symbol: str
    trades: int
    volume: int = Field(description="Shares of the symbol.")
    value: AuditValue
    seller_share: float = Field(description="Of all the seller sold in the symbol.")
    buyer_share: float = Field(description="Of all the buyer bought in the symbol.")


class AuditBucketPair(BaseModel):
    seller: str
    buyer: str
    trades: int
    volume: int


class AuditFlowBucket(BaseModel):
    symbol: str
    from_ns: str
    to_ns: str
    pairs: list[AuditBucketPair]


class AuditFlowRole(BaseModel):
    gateway: str
    symbol: str
    bought: int
    sold: int
    maker: int = Field(description="Shares its resting orders traded.")
    taker: int = Field(description="Shares it traded as aggressor.")
    auction: int = Field(description="Shares it traded in an uncross.")
    volume_share: float = Field(description="(bought + sold) / (2 * the symbol's volume).")  # fmt: skip


class AuditFlows(BaseModel):
    snapshot_id: str
    generation: int
    symbol: str | None
    bucket: str | None
    from_ns: str
    to_ns: str
    pairs: list[AuditFlowPair]
    gateways: list[AuditFlowRole] = Field(description="Each gateway's role per symbol.")  # fmt: skip
    buckets: list[AuditFlowBucket] = Field(
        description="Non-empty buckets, with `bucket`."
    )
    metrics_version: int
    metrics: dict[str, AuditMetric]
    reproduce: AuditReproduce


class AuditSkippedSpan(BaseModel):
    from_ns: str
    to_ns: str
    duration_ns: str


class AuditFrame(BaseModel):
    """One frame: a recorded execution (`trade`), a freeze (`gap`, `halt`),
    or, over the budget, a `bucket` of executions."""

    seq: int
    event: Literal["trade", "gap", "halt", "bucket", "book", "order", "trigger", "halted", "resumed", "indicative", "uncross", "resting", "incoming", "smp", "message", "missing"] = Field(description="What the frame shows: `gap` and `halt` freeze; the replay illustrations' own events carry `state`.")  # fmt: skip
    key: str | None = Field(default=None, description="A trade's `/events` key.")
    t_ns: str | None = None
    seller: str | None = None
    buyer: str | None = None
    qty: int | None = None
    price: AuditTicks | None = None
    from_ns: str | None = Field(
        default=None, description="A freeze's or a bucket's span."
    )
    to_ns: str | None = None
    freeze: bool | None = Field(
        default=None, description="No data: never tweened across."
    )
    detail: str | None = None
    trades: int | None = Field(default=None, description="A bucket's executions.")
    volume: int | None = None
    first_key: str | None = None
    last_key: str | None = None
    masks: list[str] | None = None
    net: dict[str, int] | None = Field(default=None, description="flow_ring: net traded in window.")  # fmt: skip
    pairs: list[AuditBucketPair] | None = Field(default=None, description="Cumulative pair flows since the window start.")  # fmt: skip
    state: dict[str, Any] | None = Field(default=None, description="A replay illustration's state after this frame (per kind).")  # fmt: skip


class AuditFrames(BaseModel):
    snapshot_id: str
    generation: int
    kind: str
    symbol: str
    source: Literal["recorded", "reproduced"]
    from_ns: str
    to_ns: str
    budget: int
    bucketed: bool
    frames: list[AuditFrame]
    skipped: list[AuditSkippedSpan] = Field(description="Idle spans a player skips.")
    skipped_ns: str
    context: dict[str, Any] = Field(description="The kind's facts: thresholds, policies, lanes, whether blocks are per order, ...")  # fmt: skip
    reproduce: AuditReproduce


class AuditActivityBin(BaseModel):
    from_ns: str
    to_ns: str
    orders: int = Field(description="Orders and quote legs admitted.")
    executions: int
    owner_cancels: int
    system_cancels: int
    rejects: int = Field(description="Order entries the engine refused.")


class AuditActivityPhase(BaseModel):
    phase: str
    from_ns: str
    to_ns: str


class AuditActivityMask(BaseModel):
    kind: str = Field(description="`gap` or `halt`.")
    from_ns: str
    to_ns: str
    detail: str


class AuditActivityNews(BaseModel):
    available: bool
    reason: str | None


class AuditActivityStrip(BaseModel):
    snapshot_id: str
    generation: int
    symbol: str | None
    clock: str
    from_ns: str
    to_ns: str
    bin_ns: str
    bins: list[AuditActivityBin]
    phases: list[AuditActivityPhase]
    masks: list[AuditActivityMask]
    news: AuditActivityNews
    metrics_version: int
    metrics: dict[str, AuditMetric]
    reproduce: AuditReproduce


class AuditBookLevel(BaseModel):
    price_ticks: int
    price: str | None = Field(description="At the recorded scale; null without one.")
    qty: int = Field(description="Displayed shares at the level.")


class AuditBookObservation(BaseModel):
    observed_ns: str
    valid_until_ns: str | None = Field(description="Null: valid to the trail's end.")
    age_ns: str = Field(description="The cursor less `observed_ns`.")
    run: int
    bids: list[AuditBookLevel] = Field(description="Best (highest) first.")
    asks: list[AuditBookLevel] = Field(description="Best (lowest) first.")


class AuditBookEnded(BaseModel):
    at_ns: str
    by: Literal["gap", "phase_change", "run_end", "uncross"]
    last_observed_ns: str


class AuditBookAt(BaseModel):
    snapshot_id: str
    symbol: str
    generation: int
    clock: Literal["receipt"]
    source: Literal["recorded"]
    tick_decimals: int | None
    at_ns: str
    state: Literal["observed", "ended", "none"]
    observation: AuditBookObservation | None
    ended: AuditBookEnded | None
    phase: str | None
    masks: list[AuditActivityMask]
    reproduce: AuditReproduce


# ---------------------------------------------------------------------------
# Audit review state (AG31): dispositions, cases, notes, the change log
# ---------------------------------------------------------------------------

AuditDispositionState = Literal["unreviewed", "in_review", "explained", "needs_follow_up", "escalated"]  # fmt: skip
AuditReviewKind = Literal["finding", "candidate"]
AuditCaseItemKind = Literal[
    "order", "episode", "finding", "gap", "gateway", "candidate"
]


class AuditReviewSubject(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: AuditReviewKind = Field(description="A finding, or a behavioural candidate group.")  # fmt: skip
    ref: str = Field(min_length=1, max_length=160, description="A finding's `ref` (`/findings`), or a candidate's `<detector>:<group id>`.")  # fmt: skip


class AuditDispositionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    snapshot_id: str = Field(min_length=1, max_length=64)
    subject: AuditReviewSubject
    state: AuditDispositionState
    reason: str = Field(min_length=1, max_length=2000, description="Why: every disposition says it.")  # fmt: skip


class AuditDisposition(BaseModel):
    id: str
    snapshot_id: str
    subject: AuditReviewSubject
    state: AuditDispositionState
    reason: str
    reviewer: str = Field(description="The ADMIN gateway that set it.")
    at: str = Field(description="When (UTC).")
    superseded_by: str | None = Field(description="The disposition that replaced it; null for the current one.")  # fmt: skip


class AuditDispositionHistory(BaseModel):
    snapshot_id: str
    subject: AuditReviewSubject
    state: AuditDispositionState = Field(description="The current state; `unreviewed` without a disposition.")  # fmt: skip
    history: list[AuditDisposition] = Field(description="Every disposition, newest first.")  # fmt: skip


class AuditDispositions(BaseModel):
    snapshot_id: str
    subjects: list[AuditDisposition] = Field(description="Each reviewed subject's current disposition.")  # fmt: skip


class AuditCaseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    question: str = Field(min_length=1, max_length=2000, description="The investigation question.")  # fmt: skip


class AuditCaseUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)
    question: str | None = Field(default=None, min_length=1, max_length=2000)
    status: Literal["open", "closed"] | None = None


class AuditCaseItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    snapshot_id: str = Field(min_length=1, max_length=64)
    kind: AuditCaseItemKind
    ref: str = Field(min_length=1, max_length=160, description="As the evidence basket names it, or a candidate's `<detector>:<group id>`.")  # fmt: skip


class AuditCaseNoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: str = Field(min_length=1, max_length=10000)


class AuditCaseDisposition(BaseModel):
    state: AuditDispositionState
    reason: str | None = None
    reviewer: str | None = None
    at: str | None = None


class AuditCaseItem(BaseModel):
    item_id: str
    snapshot_id: str
    kind: AuditCaseItemKind
    ref: str
    added_by: str
    added_at: str
    removed_by: str | None = Field(description="Set when removed: a removed item stays in the record.")  # fmt: skip
    removed_at: str | None
    disposition: AuditCaseDisposition | None = Field(description="A finding's or candidate's current disposition; null for other kinds.")  # fmt: skip


class AuditCaseNote(BaseModel):
    note_id: str
    author: str
    body: str
    at: str


class AuditCaseSummary(BaseModel):
    case_id: str
    title: str
    question: str
    owner: str
    status: Literal["open", "closed"]
    created_at: str
    updated_at: str
    items: int = Field(description="Items not removed.")


class AuditCases(BaseModel):
    cases: list[AuditCaseSummary] = Field(description="Newest first.")


class AuditCase(BaseModel):
    case_id: str
    title: str
    question: str
    owner: str
    status: Literal["open", "closed"]
    created_at: str
    updated_at: str
    items: list[AuditCaseItem]
    snapshots: list[str] = Field(description="The snapshots its items come from.")
    notes: list[AuditCaseNote]


class AuditReviewLogEntry(BaseModel):
    seq: int
    at: str
    actor: str
    action: Literal["disposition.set", "case.create", "case.update", "case.item_add", "case.item_remove", "case.note"]  # fmt: skip
    target: str
    case_id: str | None
    snapshot_id: str | None
    before: dict[str, Any] | None = Field(description="The state before the change.")  # fmt: skip
    after: dict[str, Any] | None = Field(description="The state after it.")


class AuditReviewLog(BaseModel):
    entries: list[AuditReviewLogEntry] = Field(description="Newest first.")


# -- the behavioural lane (AG32) ------------------------------------------------


class AuditBehaviourScan(BaseModel):
    job_id: str
    state: Literal["queued", "running", "succeeded", "failed", "cancelled", "unavailable"]  # fmt: skip
    stage: str | None
    created_at: str
    finished_at: str | None
    reason: str | None
    detail: str | None


class AuditBehaviourResult(BaseModel):
    job_id: str = Field(description="The `scan` job; its full result is `GET /results/{job_id}`.")  # fmt: skip
    finished_at: str | None
    generation: int = Field(description="The read-model generation it scanned.")
    profile: dict[str, str] = Field(description="The profile's `id` and `version`.")


class AuditBehaviourCandidate(BaseModel):
    id: str = Field(description="The group's id: a hash of the detector, its key and first window.")  # fmt: skip
    ref: str = Field(description="`<detector>:<id>`: what a disposition or case names.")  # fmt: skip
    key: str = Field(description="The detector's key: `<gateways>|<symbol>`; `*` for any.")  # fmt: skip
    gateways: list[str]
    symbols: list[str] = Field(description="The key's symbols (lead/lag names two).")
    from_ns: str
    to_ns: str
    strength: float | None = Field(description="The rule's strength (its strongest component), never a severity.")  # fmt: skip
    escalated: bool = Field(description="The key recurs at least `escalate_after` times: review first.")  # fmt: skip
    components: list[dict[str, Any]] = Field(description="Its first 20 qualifying windows, each with its value, strength, inputs, evidence and explanation.")  # fmt: skip
    components_total: int
    disposition: str | None = Field(description="Its current review state; null when unreviewed.")  # fmt: skip


class AuditBehaviourDetector(BaseModel):
    detector: dict[str, Any] = Field(description="The detector's declaration: id, version, rule, formulas, parameters, baseline, eligibility.")  # fmt: skip
    profile: dict[str, str]
    thresholds: dict[str, Any] = Field(description="Every parameter, as the profile gave it.")  # fmt: skip
    scope: dict[str, Any]
    state: Literal["completed", "insufficient_data", "unsupported", "failed"]
    reason: str | None
    detail: str
    windows: dict[str, Any] = Field(description="Size, total, eligible, evaluated, insufficient, and the excluded windows.")  # fmt: skip
    comparisons: int = Field(description="How many window-to-baseline comparisons it made.")  # fmt: skip
    baseline: dict[str, Any]
    truncated: bool
    counter_explanations: list[str]
    groups: int = Field(description="Its candidate groups in the asked scope (all of them; `candidates` lists the first 200 by time).")  # fmt: skip
    escalated: int
    no_candidates: bool = Field(description="True only for a completed detector with no group in the scope.")  # fmt: skip
    candidates: list[AuditBehaviourCandidate]


class AuditBehaviour(BaseModel):
    snapshot_id: str
    symbol: str | None
    scan: AuditBehaviourScan | None = Field(description="The latest `scan` job, in any state; null when none was queued.")  # fmt: skip
    result: AuditBehaviourResult | None = Field(description="The latest succeeded scan, which `detectors` show; null without one (`NO_SCAN`).")  # fmt: skip
    detectors: list[AuditBehaviourDetector]
