"""OpenAPI documentation for the REST API: examples, shared errors, tag text.

The route handlers return plain dicts (the engine's own replies, forwarded), so
FastAPI cannot derive a response example from a type -- left alone, Swagger
shows ``{"additionalProp1": {}}``. Every example here is a realistic payload
in the shape the engine, pm-stats or pm-index actually sends, built from the
message specs under ``spec/messages``; ``tests/test_api_gateway_openapi.py``
checks the engine-reply ones against the generated message classes so they
cannot drift from the wire format.

All examples describe one small, consistent market: symbols AAPL, MSFT and
TSLA, trading gateway TRADER01, market maker MM01, admin OPS01.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from fastapi.encoders import jsonable_encoder
from fastapi.openapi.models import Example
from fastapi.routing import APIRoute, iter_route_contexts
from starlette.routing import BaseRoute

from edumatcher.api_gateway.errors import ERROR_CODES
from edumatcher.api_gateway.schemas import ErrorResponse
from edumatcher.models.generated import index as index_msgs
from edumatcher.models.generated import news as news_msgs
from edumatcher.models.generated import order as order_msgs
from edumatcher.models.generated import risk as risk_msgs
from edumatcher.models.generated import system as system_msgs
from edumatcher.models.generated.order import (
    TOPIC_ORDER_NEW,
    topic_order_ack,
    topic_order_fill,
)
from edumatcher.models.generated.book import PREFIX_BOOK_SNAPSHOT
from edumatcher.models.generated.trade import TOPIC_TRADE_EXECUTED
from edumatcher.models.generated.order import TOPIC_ORDER_AMEND
from edumatcher.models.generated.order import TOPIC_ORDER_CANCEL
from edumatcher.models.generated.quote import TOPIC_QUOTE_NEW
from edumatcher.models.generated.risk import TOPIC_SYMBOL_HALT
from edumatcher.models.generated.risk import TOPIC_SYMBOL_RESUME
from edumatcher.models.generated.system import TOPIC_GATEWAY_CONNECT

API_DESCRIPTION = """\
REST/JSON and WebSocket gateway for EduMatcher order entry and market data.

## Authentication

Every request carries an API key as a bearer token:

    Authorization: Bearer <api_key>

Keys are configured per gateway process under `api_gateways.<name>.credentials`
in the engine config. A key maps to one of two things:

* a **trading gateway** (`gateway_id` set) -- may submit, amend and cancel
  orders and read its own orders, fills and positions. What it may do beyond
  that depends on the engine **role** of that gateway: `TRADER`,
  `MARKET_MAKER` (adds quoting) or `ADMIN` (adds the `/admin` endpoints and
  the venue-wide `/clearing` views; other roles read their own gateway's);
* a **read-only key** (`gateway_id` null) -- may read public data only:
  `/reference/*`, `/book`, `/news`, `/companies/{symbol}`, `/history/trades`,
  `/history/daily` and the other public history endpoints, `/bootstrap/trader`.
  Everything gateway-scoped answers `403 READ_ONLY`.

## Asynchronous order entry

`POST`, `PATCH` and `DELETE` on orders are **asynchronous**: the gateway hands
the request to the matching engine and, by default, answers `202` with
`status: PENDING` straight away. The engine's verdict (accepted, rejected,
filled) arrives on the private WebSocket stream. Add `?wait=ack` to hold the
response until the engine acknowledges, up to the gateway's `wait_ack_sec`
timeout; the verdict is then in `accepted`, `reject_code` and `event`.

## Errors

Every error uses one envelope, whatever the cause:

    {"error": {"code": "VALIDATION", "message": "...", "field": "price",
               "reject_code": "TICK_VIOLATION"}}

That includes an unknown path (`404 NOT_FOUND`), a wrong method
(`405 METHOD_NOT_ALLOWED`) and a gateway bug (`500 INTERNAL_ERROR`). `code` is
the HTTP-level category; `reject_code` is the same vocabulary the engine uses
on `order.ack` rejects, so REST and ALF clients see identical values for the
same mistake. `client_tag` / `request_tag` are echoed back when the request
carried one. Validation failures are always `400`.

## Status codes

`200` means the response carries the outcome; `202` means the request was
handed on and the outcome follows on a WebSocket. An order submit, cancel or
amend is `202` by default and `200` with `?wait=ack`. An admin command the
engine refuses is `409` with a command-specific code.

## Rate limiting

Write endpoints (POST/PATCH/DELETE) are limited per API key by a token bucket
(`rate_limit.writes_per_second`, `rate_limit.burst`). Over the limit the answer
is `429 RATE_LIMITED`. Reads are not limited.

## Prices and time

Prices are decimal display prices (`187.25`), always on the symbol's tick grid
(`tick_decimals` in `/reference/symbols`); an off-grid price is `400 TICK_VIOLATION`.
Timestamps named `ts_ns` / `*_ns` are epoch nanoseconds; `ts` in history rows is
ISO-8601 UTC. `date` filters are trading days in the exchange's own timezone
(`session_timezone` in `GET /session`).

## WebSocket

Live streams are WebSockets under `/api/v1/ws/` and are not part of this
OpenAPI document: `/api/v1/ws/private` (orders, fills, quotes),
`/api/v1/ws/market-data` (book, trades, depth, auction, session, halts, news),
and, for ADMIN keys, `/api/v1/ws/admin/monitor` and `/api/v1/ws/admin/sim`.
"""

TAGS_METADATA: list[dict[str, str]] = [
    {
        "name": "orders",
        "description": (
            "Order entry and management for the caller's own gateway: submit, "
            "amend, cancel, replace, OCO, combos, market-maker quotes and "
            "mass cancel. Requires a trading key. Writes are asynchronous -- "
            "see *Asynchronous order entry* above."
        ),
    },
    {
        "name": "reference",
        "description": (
            "Static venue configuration (symbols, tick sizes, collars, "
            "circuit-breaker ladders, indexes, trading schedule) and live "
            "session/halt state, plus news and company profiles. Reference "
            "endpoints are open to read-only keys; every response that "
            "derives from the reference bundle carries `config_version`, a "
            "hash that changes whenever the configuration does."
        ),
    },
    {
        "name": "market-data",
        "description": (
            "The order book as of now, over plain REST: one symbol's levels "
            "and last trades, or best bid/ask for every symbol. Open to "
            "read-only keys. Each reply carries the `seq` of the WebSocket "
            "`book` frame it corresponds to, so a client can read here, then "
            "subscribe, and drop frames it already has."
        ),
    },
    {
        "name": "history",
        "description": (
            "Read-only history from the pm-stats database: the caller's own "
            "order events and fills, public trades, daily OHLC, intraday "
            "snapshots and index series. List endpoints are keyset-paginated: "
            "pass the response's `next_cursor` back as `after` to get the next "
            "page; `has_more` says whether another page may exist. "
            "`retained_from` on order-event endpoints is the point pm-stats "
            "prunes at (null when nothing is pruned)."
        ),
    },
    {
        "name": "clearing",
        "description": (
            "Read-only post-trade data from the pm-clearing ledger and pm-eod's "
            "settlement ledger. A TRADER or MARKET_MAKER key reads its own "
            "gateway (naming another is `403 SCOPE_DENIED`); an ADMIN key reads "
            "the venue; a read-only key reads nothing. Money on a row comes as "
            "`<name>_ticks` (as stored, ticks of `tick_decimals`) and `<name>` "
            "(display currency); only display values are summed across symbols. "
            "Settlement amounts are integer minor units (`*_minor`, 2 decimals). "
            "Data lags fills by up to one clearing flush (5 s by default); raw "
            "trades are pruned after the retention window (90 days by default) "
            "while daily rows and close snapshots stay."
        ),
    },
    {
        "name": "audit",
        "description": (
            "ADMIN-only reads for the Audit GUI over operator-configured audit "
            "evidence collections, named by id, never by path. A client pins a "
            "collection as a snapshot (`POST /audit/snapshots`) and every read "
            "names that snapshot, so pages, stories and findings never drift "
            "onto later evidence. Missing or changed evidence is "
            "`503 AUDIT_SOURCE_UNAVAILABLE` and an analysis the evidence cannot "
            "support `409 CAPABILITY_UNAVAILABLE`, each with a stable `reason`; "
            "neither is ever an empty result. Nanosecond times are decimal "
            "strings."
        ),
    },
    {
        "name": "bootstrap",
        "description": (
            "One-request startup payloads (reference data, session, "
            "positions, open orders, today's fills, halts, capability flags) "
            "so a client can render after a single call. Optional sections "
            "that time out come back `null` and are named in `incomplete`; "
            "required sections turn the whole call into `503 ENGINE_TIMEOUT`."
        ),
    },
    {
        "name": "admin",
        "description": (
            "Operator endpoints. Require a key whose gateway has the engine "
            "role `ADMIN`; any other trading key gets `403 ROLE_DENIED`. "
            "Covers session control, reference reload, circuit-breaker "
            "halt/resume, kill switches, index rebalancing, and cross-gateway "
            "views of orders, positions and gateways."
        ),
    },
]

# ---------------------------------------------------------------------------
# Shared identifiers
# ---------------------------------------------------------------------------

_ORDER_1 = "9f2c4e7a1b3d4c58a6e0f1d2c3b4a596"
#: For error examples elsewhere that name an order.
ORDER_ID_EXAMPLE = _ORDER_1
_ORDER_2 = "3b7e1d9a5c2f4e86b0a1d3c5e7f90214"
_ORDER_3 = "c81a64f0d2e94b37a5f6091e8d3b72c4"
_TRADE_1 = "T-20260829-000412"
_CMD = "cmd-5d0e8a3f7c1b4926a8e4f0b3c6d92e17"
_CONFIG_VERSION = "3f9a1c7e5b2d8046"
_T0 = 1788013800000000000  # 2026-08-29T13:30:00Z


def _json(example: Any, description: str) -> dict[str, Any]:
    return {
        "description": description,
        "content": {"application/json": {"example": example}},
    }


def _json_named(
    examples: dict[str, tuple[str, Any]], description: str
) -> dict[str, Any]:
    """A response with several named examples (Swagger shows a dropdown)."""
    return {
        "description": description,
        "content": {
            "application/json": {
                "examples": {
                    name: {"summary": summary, "value": value}
                    for name, (summary, value) in examples.items()
                }
            }
        },
    }


def ok(
    example: Any, description: str = "Success", status_code: int = 200
) -> dict[int | str, dict[str, Any]]:
    """``responses=`` entry for the success status, carrying a real example."""
    return {status_code: _json(example, description)}


def ok_named(
    examples: dict[str, tuple[str, Any]],
    description: str = "Success",
    status_code: int = 200,
) -> dict[int | str, dict[str, Any]]:
    return {status_code: _json_named(examples, description)}


#: The codes a route's key check can produce. Any key: unknown (`AUTH`); a
#: trading key the engine refuses (`ENGINE_AUTH`) or cannot be reached to
#: confirm (`ENGINE_UNAVAILABLE`).
ANY_KEY = ("AUTH", "ENGINE_AUTH", "ENGINE_UNAVAILABLE")
#: A gateway-scoped endpoint additionally refuses a read-only key.
TRADING_KEY = (*ANY_KEY, "READ_ONLY")


def errors(
    *codes: str, examples: dict[str, dict[str, Any]] | None = None
) -> dict[int | str, dict[str, Any]]:
    """``responses=`` entries for exactly the error *codes* a route can return.

    One response per HTTP status, listing its codes and carrying one named
    example per code (Swagger shows a dropdown). *examples* overrides a
    code's example fields (``message``, ``field``, ``reject_code``, ...);
    otherwise the registry's example message and default ``reject_code`` are
    used. Each route's set is held to what its code can raise by
    ``tests/test_api_gateway_error_codes.py``.
    """
    by_status: dict[int, list[str]] = {}
    for code in sorted(set(codes)):
        by_status.setdefault(ERROR_CODES[code].status, []).append(code)
    out: dict[int | str, dict[str, Any]] = {}
    for status_code, group in sorted(by_status.items()):
        named = {}
        for code in group:
            entry = ERROR_CODES[code]
            fields: dict[str, Any] = {
                "message": entry.example,
                "reject_code": entry.reject_code,
                **(examples or {}).get(code, {}),
            }
            named[code] = {
                "summary": code,
                "value": {"error": {"code": code, **fields}},
            }
        out[status_code] = {
            "model": ErrorResponse,
            "description": " ".join(
                f"`{code}`: {ERROR_CODES[code].meaning}" for code in group
            ),
            "content": {"application/json": {"examples": named}},
        }
    return out


#: ``examples=`` for the order-entry writes' ``VALIDATION``.
ORDER_VALIDATION = {
    "message": "LIMIT requires price",
    "field": "__root__",
    "reject_code": "MISSING_FIELD",
    "client_tag": "strategy-7",
}
#: ``examples=`` for the history filters' ``VALIDATION``.
FILTER_VALIDATION = {
    "message": "Invalid date format: yesterday (expected YYYY-MM-DD)",
    "field": "date",
}


def ok_or_acked(
    examples: dict[str, tuple[str, Any]],
    pending_description: str,
    acked_description: str,
) -> dict[int | str, dict[str, Any]]:
    """``202`` with the ``pending`` example, ``200`` with the others.

    For the writes that answer ``202`` by default and ``200`` once
    ``?wait=ack`` has the engine's outcome in the body.
    """
    pending = {name: ex for name, ex in examples.items() if name == "pending"}
    answered = {name: ex for name, ex in examples.items() if name != "pending"}
    return {
        202: _json_named(pending, pending_description),
        200: _json_named(answered, acked_description),
    }


def merge(*parts: dict[int | str, dict[str, Any]]) -> dict[int | str, dict[str, Any]]:
    out: dict[int | str, dict[str, Any]] = {}
    for part in parts:
        out.update(part)
    return out


# ---------------------------------------------------------------------------
# Orders
# ---------------------------------------------------------------------------

ORDER_ACK_EVENT: dict[str, Any] = {
    "gateway_id": "TRADER01",
    "order_id": _ORDER_1,
    "accepted": True,
    "symbol": "AAPL",
    "side": "BUY",
    "order_type": "LIMIT",
    "tif": "DAY",
    "qty": 100,
    "price": 187.25,
    "client_tag": "strategy-7",
    "request": "NEW",
}

ORDER_REJECT_EVENT: dict[str, Any] = {
    "gateway_id": "TRADER01",
    "order_id": _ORDER_1,
    "accepted": False,
    "reason": "Price 187.255 is not a multiple of tick 0.01",
    "reject_code": "TICK_VIOLATION",
    "symbol": "AAPL",
    "side": "BUY",
    "order_type": "LIMIT",
    "tif": "DAY",
    "qty": 100,
    "client_tag": "strategy-7",
    "request": "NEW",
}

ORDER_SUBMITTED = {
    "pending": (
        "Default: returned immediately, engine verdict follows on the WebSocket",
        {
            "order_id": _ORDER_1,
            "client_tag": "strategy-7",
            "status": "PENDING",
            "accepted": None,
            "reject_code": None,
            "event": None,
            "ack_timeout": False,
        },
    ),
    "acked": (
        "With ?wait=ack: accepted by the engine",
        {
            "order_id": _ORDER_1,
            "client_tag": "strategy-7",
            "status": "ACKED",
            "accepted": True,
            "reject_code": None,
            "event": ORDER_ACK_EVENT,
            "ack_timeout": False,
        },
    ),
    "rejected": (
        "With ?wait=ack: rejected by the engine",
        {
            "order_id": _ORDER_1,
            "client_tag": "strategy-7",
            "status": "ACKED",
            "accepted": False,
            "reject_code": "TICK_VIOLATION",
            "event": ORDER_REJECT_EVENT,
            "ack_timeout": False,
        },
    ),
    "timeout": (
        "With ?wait=ack: sent, but the verdict did not arrive in time",
        {
            "order_id": _ORDER_1,
            "client_tag": "strategy-7",
            "status": "PENDING",
            "accepted": None,
            "reject_code": None,
            "event": None,
            "ack_timeout": True,
        },
    ),
}

ORDER_CANCELLED_EVENT: dict[str, Any] = {
    "gateway_id": "TRADER01",
    "order_id": _ORDER_1,
    "symbol": "AAPL",
    "client_tag": "strategy-7",
    "request_tag": "cxl-1",
    "remaining_qty": 100,
    "cum_qty": 0,
}

ORDER_CANCEL_RESULT = {
    "pending": (
        "Default: cancel sent, outcome follows on the WebSocket",
        {
            "order_id": _ORDER_1,
            "request_tag": "cxl-1",
            "status": "PENDING_CANCEL",
            "accepted": None,
            "reject_code": None,
            "event": None,
            "ack_timeout": False,
        },
    ),
    "acked": (
        "With ?wait=ack: the order was cancelled",
        {
            "order_id": _ORDER_1,
            "request_tag": "cxl-1",
            "status": "ACKED",
            "accepted": True,
            "reject_code": None,
            "event": ORDER_CANCELLED_EVENT,
            "ack_timeout": False,
        },
    ),
    "rejected": (
        "With ?wait=ack: the cancel was refused (e.g. already filled)",
        {
            "order_id": _ORDER_1,
            "request_tag": "cxl-1",
            "status": "REJECTED",
            "accepted": False,
            "reject_code": "ORDER_ALREADY_TERMINAL",
            "event": {
                "gateway_id": "TRADER01",
                "order_id": _ORDER_1,
                "accepted": False,
                "reason": "Order already filled",
                "reject_code": "ORDER_ALREADY_TERMINAL",
                "request_tag": "cxl-1",
                "request": "CANCEL",
            },
            "ack_timeout": False,
        },
    ),
}

ORDER_AMEND_RESULT = {
    "pending": (
        "Default: amend sent, outcome follows on the WebSocket",
        {
            "order_id": _ORDER_1,
            "request_tag": "amend-1",
            "status": "PENDING_AMEND",
            "accepted": None,
            "reject_code": None,
            "event": None,
            "ack_timeout": False,
        },
    ),
    "acked": (
        "With ?wait=ack: the order was amended",
        {
            "order_id": _ORDER_1,
            "request_tag": "amend-1",
            "status": "ACKED",
            "accepted": True,
            "reject_code": None,
            "event": {
                "gateway_id": "TRADER01",
                "order_id": _ORDER_1,
                "symbol": "AAPL",
                "qty": 100,
                "remaining_qty": 100,
                "price": 187.5,
                "old_price": 187.25,
                "old_qty": 100,
                "priority_reset": True,
                "client_tag": "strategy-7",
                "request_tag": "amend-1",
            },
            "ack_timeout": False,
        },
    ),
}

ORDER_REPLACED = {
    "pending": (
        "Default: original cancelled, replacement sent",
        {
            "cancelled_order_id": _ORDER_1,
            "replacement_order_id": _ORDER_2,
            "status": "PENDING",
            "accepted": None,
            "reject_code": None,
            "event": None,
            "ack_timeout": False,
        },
    ),
    "acked": (
        "With ?wait=ack: the replacement was accepted",
        {
            "cancelled_order_id": _ORDER_1,
            "replacement_order_id": _ORDER_2,
            "status": "ACKED",
            "accepted": True,
            "reject_code": None,
            "event": {**ORDER_ACK_EVENT, "order_id": _ORDER_2},
            "ack_timeout": False,
        },
    ),
}

_ORDER_DISPLAY_LIMIT: dict[str, Any] = {
    "id": _ORDER_1,
    "symbol": "AAPL",
    "side": "BUY",
    "order_type": "LIMIT",
    "tif": "DAY",
    "quantity": 100,
    "remaining_qty": 60,
    "ts_ns": _T0,
    "status": "PARTIAL",
    "price": 187.25,
    "origin": "ORDER",
    "is_seed": False,
    "client_tag": "strategy-7",
    "arrival_seq": 18422,
}

_ORDER_DISPLAY_ICEBERG: dict[str, Any] = {
    "id": _ORDER_3,
    "symbol": "MSFT",
    "side": "SELL",
    "order_type": "ICEBERG",
    "tif": "GTC",
    "quantity": 5000,
    "remaining_qty": 5000,
    "ts_ns": _T0 + 41_000_000_000,
    "status": "NEW",
    "price": 412.8,
    "visible_qty": 500,
    "displayed_qty": 500,
    "origin": "ORDER",
    "is_seed": False,
    "client_tag": None,
    "arrival_seq": 18457,
}

ORDERS_LIST: dict[str, Any] = {
    "gateway_id": "TRADER01",
    "orders": [_ORDER_DISPLAY_LIMIT, _ORDER_DISPLAY_ICEBERG],
}

#: The cached view served by ``GET /orders/{id}``: the order as submitted,
#: overlaid by every engine event since (ack, fills, amend, cancel).
ORDER_CACHED: dict[str, Any] = {
    "order_id": _ORDER_1,
    "gateway_id": "TRADER01",
    "client_tag": "strategy-7",
    "symbol": "AAPL",
    "side": "BUY",
    "order_type": "LIMIT",
    "tif": "DAY",
    "quantity": 100,
    "qty": 100,
    "price": 187.25,
    "accepted": True,
    "status": "PARTIAL",
    "fill_qty": 40,
    "fill_price": 187.25,
    "remaining_qty": 60,
    "cum_qty": 40,
    "liquidity_flag": "MAKER",
    "trade_ids": [_TRADE_1],
}

OCO_ACK_EVENT: dict[str, Any] = {
    "oco_id": "oco-2026-0042",
    "accepted": True,
    "reason": "",
    "order_id_1": "ORD-OCO-1",
    "order_id_2": "ORD-OCO-2",
}
COMBO_ACK_EVENT: dict[str, Any] = {
    "combo_id": "combo-spread-17",
    "accepted": True,
    "reason": "",
}
QUOTE_ACK_EVENT: dict[str, Any] = {
    "quote_id": "q-AAPL-0001",
    "accepted": True,
    "symbol": "AAPL",
    "reason": "",
    "bid_order_id": "ORD-QB-1",
    "ask_order_id": "ORD-QA-1",
}


def _structure_sent(ids: dict[str, Any], event: dict[str, Any]) -> dict[str, Any]:
    """The pending and acked examples of an OCO, combo or quote submit."""
    unanswered = {"accepted": None, "reason": None, "event": None}
    return {
        "pending": (
            "Default: sent, the verdict follows on the WebSocket",
            {**ids, "status": "PENDING", **unanswered, "ack_timeout": False},
        ),
        "acked": (
            "With ?wait=ack: the engine's verdict",
            {
                **ids,
                "status": "ACKED",
                "accepted": True,
                "reason": None,
                "event": event,
                "ack_timeout": False,
            },
        ),
    }


OCO_SENT = _structure_sent({"oco_id": "oco-2026-0042"}, OCO_ACK_EVENT)


def _structure_cancel(ids: dict[str, Any], topic_kind: str) -> dict[str, Any]:
    """Pending / acked / rejected examples of an OCO, combo or quote cancel."""
    blank = {"accepted": None, "reject_code": None, "event": None}
    acked_event = {
        **ids,
        "accepted": True,
        "reason": "",
        "request_tag": "cxl-1",
        "cancelled_order_ids": [_ORDER_1, _ORDER_2],
    }
    refused_event = {
        **ids,
        "accepted": False,
        "reason": f"{topic_kind} not found",
        "reject_code": "ORDER_NOT_FOUND",
        "request_tag": "cxl-1",
        "cancelled_order_ids": [],
    }
    return {
        "pending": (
            "Default: cancel sent, outcome follows on the WebSocket",
            {**ids, "request_tag": "cxl-1", "status": "PENDING_CANCEL", **blank,
             "ack_timeout": False},
        ),
        "acked": (
            "With ?wait=ack: cancelled",
            {**ids, "request_tag": "cxl-1", "status": "ACKED", "accepted": True,
             "reject_code": None, "event": acked_event, "ack_timeout": False},
        ),
        "rejected": (
            "With ?wait=ack: the cancel was refused",
            {**ids, "request_tag": "cxl-1", "status": "REJECTED", "accepted": False,
             "reject_code": "ORDER_NOT_FOUND", "event": refused_event,
             "ack_timeout": False},
        ),
    }  # fmt: skip


OCO_CANCEL = _structure_cancel({"oco_id": "oco-2026-0042"}, "OCO")
COMBO_SENT = _structure_sent({"combo_id": "combo-spread-17"}, COMBO_ACK_EVENT)
COMBO_CANCEL = _structure_cancel({"combo_id": "combo-spread-17"}, "Combo")
QUOTE_SENT = _structure_sent(
    {"symbol": "AAPL", "quote_id": "q-AAPL-0001"}, QUOTE_ACK_EVENT
)
QUOTE_CANCEL = _structure_cancel({"symbol": "AAPL"}, "Quote")

MASS_CANCEL: dict[str, Any] = {
    "gateway_id": "TRADER01",
    "accepted": True,
    "cancelled_orders": 2,
    "cancelled_order_ids": [_ORDER_1, _ORDER_3],
    "cancelled_quotes": 0,
    "cancelled_quote_order_ids": [],
    "command_id": _CMD,
}

# ---------------------------------------------------------------------------
# Reference
# ---------------------------------------------------------------------------

_COLLAR = {"static_band_pct": 10.0, "dynamic_band_pct": 5.0}
_DAY = {
    "pre_open": "08:30",
    "opening_auction_start": "08:55",
    "continuous_start": "09:00",
    "closing_auction_start": "17:25",
    "closing_auction_end": "17:30",
}
_SHORT_DAY = {
    "pre_open": "08:30",
    "opening_auction_start": "08:55",
    "continuous_start": "09:00",
    "closing_auction_start": "13:00",
    "closing_auction_end": "13:05",
}
_WEEKLY_SCHEDULE: dict[str, Any] = {
    "today_is_holiday": False,
    "upcoming_holidays": [
        {"date": "2026-12-24", "name": "Julafton"},
        {"date": "2026-12-25", "name": "Juldagen"},
    ],
    "mon": _DAY,
    "tue": _DAY,
    "wed": _DAY,
    "thu": _DAY,
    "fri": _DAY,
    "sat": None,
    "sun": None,
    "holidays": None,
    "today": _DAY,
}
_REFERENCE_SYMBOLS: list[dict[str, Any]] = [
    {
        "symbol": "AAPL",
        "tick_decimals": 2,
        "level": "standard",
        "collar": _COLLAR,
        "order_limits": {"max_order_qty": 100000, "max_order_value": 5000000.0},
        "circuit_breaker": {
            "reference_window_ns": 300000000000,
            "levels": [
                {
                    "name": "L1",
                    "price_shift_pct": 7.0,
                    "halt_duration_ns": 300000000000,
                },
                {"name": "L2", "price_shift_pct": 13.0, "halt_duration_ns": None},
            ],
        },
    },
    {"symbol": "MSFT", "tick_decimals": 2},
    {"symbol": "TSLA", "tick_decimals": 2, "level": "volatile"},
]
_REFERENCE_RISK: dict[str, Any] = {
    "levels": [
        {"name": "standard", "collar": _COLLAR},
        {
            "name": "volatile",
            "collar": {"static_band_pct": 20.0, "dynamic_band_pct": 10.0},
        },
    ],
    "default_level": "standard",
}
_INDEXES: list[dict[str, Any]] = [
    {
        "id": "EDU3",
        "base_value": 1000.0,
        "constituents": ["AAPL", "MSFT", "TSLA"],
        "description": "EduMatcher Large Cap 3",
    }
]
_REFERENCE_SCHEDULE: dict[str, Any] = {
    "sessions_enabled": True,
    "country": "SE",
    "schedule": _WEEKLY_SCHEDULE,
}

REFERENCE_BUNDLE: dict[str, Any] = {
    "gateway_id": "TRADER01",
    "symbols": _REFERENCE_SYMBOLS,
    "risk": _REFERENCE_RISK,
    "indexes": _INDEXES,
    "schedule": _REFERENCE_SCHEDULE,
    "config_version": _CONFIG_VERSION,
}
REFERENCE_CONFIG_VERSION = {"config_version": _CONFIG_VERSION}
REFERENCE_SYMBOLS = {
    "symbols": _REFERENCE_SYMBOLS,
    "config_version": _CONFIG_VERSION,
}
REFERENCE_RISK = {**_REFERENCE_RISK, "config_version": _CONFIG_VERSION}
REFERENCE_INDEXES = {"indexes": _INDEXES, "config_version": _CONFIG_VERSION}
REFERENCE_SCHEDULE = {**_REFERENCE_SCHEDULE, "config_version": _CONFIG_VERSION}

SYMBOLS: dict[str, Any] = {
    "gateway_id": "TRADER01",
    "symbols": [
        {"symbol": "AAPL", "tick_decimals": 2, "prev_close": 186.9},
        {"symbol": "MSFT", "tick_decimals": 2, "prev_close": 411.35},
        {
            "symbol": "TSLA",
            "tick_decimals": 2,
            "enforce_mm_obligation": True,
            "mm_max_spread_ticks": 20,
            "mm_min_qty": 100,
            "prev_close": 248.1,
        },
    ],
}

NEWS: dict[str, Any] = {
    "news": [
        {
            "id": "n-000128",
            "ts_ns": _T0 - 600_000_000_000,
            "scope": "SYMBOL",
            "targets": ["AAPL"],
            "kind": "EARNINGS",
            "status": "RUMOUR",
            "headline": "Apple said to beat quarterly estimates",
            "sentiment": 0.6,
            "credibility": 0.55,
        },
        {
            "id": "n-000127",
            "ts_ns": _T0 - 1_800_000_000_000,
            "scope": "SECTOR",
            "targets": ["TECH"],
            "kind": "REGULATORY",
            "status": "CONFIRMED",
            "headline": "Regulator opens review of cloud-contract practices",
            "sentiment": -0.35,
            "credibility": 0.9,
        },
    ],
    "sectors": {"TECH": ["AAPL", "MSFT"], "AUTO": ["TSLA"]},
}

COMPANY: dict[str, Any] = {
    "symbol": "AAPL",
    "name": "Apple Inc.",
    "sector": "TECH",
    "industry": "Consumer electronics",
    "headquarters": "Cupertino, USA",
    "purpose": "Designs consumer devices, software and services",
    "key_market": "North America",
    "market_position": "Premium hardware with a closed software ecosystem",
    "origin": "CO_FOUNDERS",
    "founders": "Steve Jobs, Steve Wozniak, Ronald Wayne",
    "founder_story": "Started in a garage building personal computers.",
    "founded_year": 1976,
    "ipo_year": 1980,
    "ipo_valuation_musd": 1800.0,
    "ceo_name": "Tim Cook",
    "ceo_since": 2011,
    "ceo_industry_years": 40,
    "employees": 164000,
    "fiscal_year": 2025,
    "revenue_musd": 391000.0,
    "net_income_musd": 97000.0,
    "revenue_growth_pct": 2.0,
    "operating_margin_pct": 31.5,
    "free_cash_flow_musd": 108800.0,
    "market_cap_musd": 3000000.0,
    "dividend_yield_pct": 0.5,
    "debt_to_equity": 1.5,
    "credit_rating": "AA+",
    "competitors": "MSFT",
    "key_risk": "Dependence on iPhone sales",
    "years_in_business": 50,
    "ceo_tenure_years": 15,
    "pe_ratio": 30.9,
    "ps_ratio": 7.67,
    "net_margin_pct": 24.8,
}

SESSION_STATUS: dict[str, Any] = {
    "gateway_id": "TRADER01",
    "state": "CONTINUOUS",
    "state_since": "2026-08-29T07:30:00.000Z",
    "sessions_enabled": True,
    "next": {"state": "CLOSING_AUCTION", "at": "2026-08-29T17:25:00+02:00"},
    "last_trade_id": "000003-000004217",
    "time_scale": 1,
}


HALT_STATUS: dict[str, Any] = {
    "gateway_id": "TRADER01",
    "halted": [
        {
            "symbol": "TSLA",
            "resume_at_ns": _T0 + 300_000_000_000,
            "level": "L1",
            "halt_source": "CIRCUIT_BREAKER",
        },
        {"symbol": "MSFT"},
    ],
}

QUOTE_BOOTSTRAP: dict[str, Any] = {
    "gateway_id": "MM01",
    "quotes": [
        {
            "quote_id": "q-AAPL-0001",
            "gateway_id": "MM01",
            "symbol": "AAPL",
            "state": "ACTIVE",
            "bid_order_id": _ORDER_2,
            "ask_order_id": _ORDER_3,
            "bid_qty": 500,
            "ask_qty": 500,
            "bid_remaining_qty": 500,
            "ask_remaining_qty": 300,
            "bid_status": "NEW",
            "ask_status": "PARTIAL",
            "bid_price": 187.2,
            "ask_price": 187.3,
        }
    ],
}

QUOTE_LEGS: dict[str, Any] = {
    "gateway_id": "MM01",
    "legs": [
        {
            "quote_id": "q-AAPL-0001",
            "order_id": _ORDER_2,
            "symbol": "AAPL",
            "leg_side": "BUY",
            "qty": 500,
            "remaining": 500,
            "filled": 0,
            "status": "NEW",
            "quote_status": "ACTIVE",
            "price": 187.2,
        },
        {
            "quote_id": "q-AAPL-0001",
            "order_id": _ORDER_3,
            "symbol": "AAPL",
            "leg_side": "SELL",
            "qty": 500,
            "remaining": 300,
            "filled": 200,
            "status": "PARTIAL",
            "quote_status": "ACTIVE",
            "price": 187.3,
        },
    ],
    "show_requested": "ACTIVE",
    "complete": True,
    "recent": [],
}

POSITIONS: dict[str, Any] = {
    "positions": [
        {
            "symbol": "AAPL",
            "net_qty": 40,
            "avg_cost": 187.25,
            "last_price": 187.4,
            "market_value": 7496.0,
            "unrealized_pnl": 6.0,
            "realized_pnl_session": 125.5,
            "realized_pnl_mtd": 840.0,
            "realized_pnl_ytd": 5210.75,
        },
        {
            "symbol": "TSLA",
            "net_qty": -25,
            "avg_cost": 249.6,
            "last_price": None,
            "market_value": None,
            "unrealized_pnl": None,
            "realized_pnl_session": None,
            "realized_pnl_mtd": None,
            "realized_pnl_ytd": None,
        },
    ]
}

STATUS_TRADER: dict[str, Any] = {
    "orders": 12,
    "quote_legs": 0,
    "positions": {"AAPL": 40, "TSLA": -25},
    "known_symbols": ["AAPL", "MSFT", "TSLA"],
    "gateway_role": "TRADER",
}

# ---------------------------------------------------------------------------
# History (pm-stats)
# ---------------------------------------------------------------------------

_RETAINED_FROM = "2026-08-01T00:00:00+00:00"
_EVENT_ACK: dict[str, Any] = {
    "seq": 90211,
    "ts": "2026-08-29T13:30:00.118+00:00",
    "event_type": "ACK",
    "order_id": _ORDER_1,
    "gateway_id": "TRADER01",
    "symbol": "AAPL",
    "side": "BUY",
    "order_type": "LIMIT",
    "tif": "DAY",
    "price": 187.25,
    "quantity": 100,
    "remaining_qty": 100,
    "status": "NEW",
    "fill_price": None,
    "fill_qty": None,
    "trade_ids": None,
    "reason": None,
    "reject_code": None,
    "client_tag": "strategy-7",
    "combo_parent_id": None,
    "oco_group_id": None,
    "priority_reset": None,
    "msg_id": "m-7f3a2c91",
}
_EVENT_FILL: dict[str, Any] = {
    **_EVENT_ACK,
    "seq": 90214,
    "ts": "2026-08-29T13:30:02.904+00:00",
    "event_type": "FILL",
    "remaining_qty": 60,
    "status": "PARTIAL",
    "fill_price": 187.25,
    "fill_qty": 40,
    "trade_ids": f'["{_TRADE_1}"]',
    "msg_id": "m-7f3a2d05",
}

HISTORY_ORDERS: dict[str, Any] = {
    "events": [_EVENT_ACK, _EVENT_FILL],
    "count": 2,
    "has_more": False,
    "retained_from": _RETAINED_FROM,
}
HISTORY_ORDERS_PAGED: dict[str, Any] = {
    **HISTORY_ORDERS,
    "has_more": True,
    "next_cursor": "eyJ0cyI6IjIwMjYtMDgtMjlUMTM6MzA6MDIuOTA0KzAwOjAwIiwic2VxIjo5MDIxNH0",
}
HISTORY_ORDER_LIFECYCLE: dict[str, Any] = {
    "events": [_EVENT_ACK, _EVENT_FILL],
    "count": 2,
    "retained_from": _RETAINED_FROM,
}
HISTORY_FILLS: dict[str, Any] = {
    "events": [_EVENT_FILL],
    "count": 1,
    "has_more": False,
    "retained_from": _RETAINED_FROM,
}
HISTORY_TRADES: dict[str, Any] = {
    "trades": [
        {
            "_rowid": 40118,
            "ts": "2026-08-29T13:30:02.904+00:00",
            "trade_id": _TRADE_1,
            "symbol": "AAPL",
            "price": 187.25,
            "quantity": 40,
            "tick_decimals": 2,
            "buy_gateway_id": "TRADER01",
            "sell_gateway_id": "MM01",
            "aggressor_side": "SELL",
        }
    ],
    "count": 1,
    "has_more": False,
}
HISTORY_DAILY: dict[str, Any] = {
    "daily": [
        {
            "date": "2026-08-29",
            "symbol": "AAPL",
            "open_price": 187.0,
            "high_price": 188.4,
            "low_price": 186.55,
            "close_price": 187.9,
            "open_bid": 186.95,
            "open_ask": 187.05,
            "close_bid": 187.85,
            "close_ask": 187.95,
            "volume": 1284300,
            "trade_count": 9417,
            "turnover": 240915000.0,
            "vwap": 187.58,
            "largest_trade_qty": 25000,
            "largest_trade_price": 187.3,
            "tick_decimals": 2,
        }
    ],
    "count": 1,
    "has_more": False,
}
HISTORY_PRICE_SNAPSHOTS: dict[str, Any] = {
    "snapshots": [
        {
            "_rowid": 220871,
            "ts": "2026-08-29T13:30:00+00:00",
            "symbol": "AAPL",
            "mid_price": 187.25,
            "best_bid": 187.2,
            "best_ask": 187.3,
            "pct_change": 0.19,
            "tick_decimals": 2,
        }
    ],
    "count": 1,
    "has_more": False,
}
HISTORY_INDEX_DAILY: dict[str, Any] = {
    "daily": [
        {
            "date": "2026-08-29",
            "index_id": "EDU3",
            "open_level": 1012.4,
            "high_level": 1018.9,
            "low_level": 1009.7,
            "close_level": 1016.2,
            "close_session_state": "CLOSED",
            "open_aggregate_cap": 5.62e12,
            "close_aggregate_cap": 5.66e12,
            "update_count": 4821,
        }
    ],
    "count": 1,
    "has_more": False,
}
HISTORY_INDEX_SNAPSHOTS: dict[str, Any] = {
    "snapshots": [
        {
            "_rowid": 91244,
            "ts": "2026-08-29T13:30:00+00:00",
            "index_id": "EDU3",
            "level": 1014.3,
            "aggregate_cap": 5.64e12,
            "divisor": 5.5598e9,
            "session_state": "CONTINUOUS",
            "day_open": 1012.4,
            "day_high": 1015.1,
            "day_low": 1011.9,
        }
    ],
    "count": 1,
    "has_more": False,
}
HISTORY_INDEXES = {"index_ids": ["EDU3"], "count": 1}
HISTORY_INDEX_EVENTS: dict[str, Any] = {
    "events": [
        {
            "type": "INIT",
            "ts_ns": _T0 - 86_400_000_000_000,
            "index_id": "EDU3",
            "level": 1000.0,
            "base_value": 1000.0,
            "divisor": 5.5598e9,
            "constituents": ["AAPL", "MSFT", "TSLA"],
        },
        {
            "type": "CORP_ACTION",
            "ts_ns": _T0 - 3_600_000_000_000,
            "index_id": "EDU3",
            "level": 1013.2,
            "symbol": "TSLA",
            "action": "SPLIT",
            "detail": "2-for-1",
            "old_divisor": 5.5598e9,
            "new_divisor": 5.5598e9,
        },
    ],
    "count": 2,
    "warnings": [],
}

# ---------------------------------------------------------------------------
# Bootstrap
# ---------------------------------------------------------------------------

_CAPABILITIES = {
    "sessions_enabled": True,
    "stats_db_available": True,
    "audit_db_available": True,
    "index_available": True,
}
_FILLS_TODAY = {"events": [_EVENT_FILL], "count": 1}


# ---------------------------------------------------------------------------
# Admin
# ---------------------------------------------------------------------------

ADMIN_TRANSITION = {
    "requested_state": "CLOSING_AUCTION",
    "status": "APPLIED",
    "command_id": _CMD,
}
ADMIN_RELOAD = {"status": "RELOADED", "config_version": _CONFIG_VERSION}
ADMIN_SIM: dict[str, Any] = {
    "available": True,
    "state": {
        "state": "RUNNING",
        "session": "CONTINUOUS",
        "seq": 18204,
        "ts_ns": _T0,
        "step_ns": 1_000_000_000,
        "symbols": 3,
        "seed": 55620099,
    },
    "values": {
        "seq": 18204,
        "ts_ns": _T0,
        "values": [
            {"symbol": "AAPL", "value": 187.31},
            {"symbol": "MSFT", "value": 412.02},
            {"symbol": "TSLA", "value": 247.77},
        ],
    },
}
ADMIN_GATEWAYS: dict[str, Any] = {
    "gateway_id": "OPS01",
    "gateways": [
        {
            "id": "TRADER01",
            "role": "TRADER",
            "connected": True,
            "description": "Student desk 1",
            "connected_since_ns": _T0 - 1_200_000_000_000,
        },
        {
            "id": "MM01",
            "role": "MARKET_MAKER",
            "connected": True,
            "description": "Market maker",
            "connected_since_ns": _T0 - 3_600_000_000_000,
        },
        {
            "id": "OPS01",
            "role": "ADMIN",
            "connected": True,
            "description": "Instructor console",
            "connected_since_ns": _T0 - 4_500_000_000_000,
        },
    ],
}
ADMIN_KICK: dict[str, Any] = {
    "gateway_id": "OPS01",
    "accepted": True,
    "target_gateway_id": "TRADER01",
    "reason": "",
    "command_id": _CMD,
}
ADMIN_HALT_ACK: dict[str, Any] = {
    "gateway_id": "OPS01",
    "accepted": True,
    "symbol": "TSLA",
    "cancelled_quotes": 1,
    "cancelled_quote_order_ids": [_ORDER_2],
    "command_id": _CMD,
}
ADMIN_RESUME_ACK: dict[str, Any] = {
    "gateway_id": "OPS01",
    "accepted": True,
    "symbol": "TSLA",
    "command_id": _CMD,
}
ADMIN_RISK_STATE: dict[str, Any] = {
    "gateway_id": "OPS01",
    "symbols": [
        {
            "symbol": "AAPL",
            "collar_reference_price": 187.3,
            "circuit_breaker": {
                "halted": False,
                "reference_price": 186.9,
                "trigger_price": 200.0,
                "expansion_index": 0,
            },
        },
        {
            "symbol": "TSLA",
            "collar_reference_price": 247.8,
            "circuit_breaker": {
                "halted": True,
                "reference_price": 270.0,
                "trigger_price": 250.0,
                "triggered_level": "L1",
                "expansion_index": 0,
                "resume_at_ns": _T0 + 300_000_000_000,
            },
        },
    ],
}
ADMIN_REBALANCE: dict[str, Any] = {
    "gateway_id": "OPS01",
    "accepted": True,
    "ts_ns": _T0,
    "updated_symbols": 2,
    "index_id": "EDU3",
    "level": 1014.3,
    "divisor": 5.5612e9,
    "old_divisor": 5.5598e9,
    "command_id": _CMD,
}
ADMIN_KILL_SYMBOL: dict[str, Any] = {
    "gateway_id": "OPS01",
    "accepted": True,
    "symbol": "TSLA",
    "cancelled_orders": 14,
    "cancelled_order_ids": [_ORDER_1, _ORDER_3],
    "cancelled_quotes": 1,
    "cancelled_quote_order_ids": [_ORDER_2],
    "command_id": _CMD,
}
ADMIN_KILL_GATEWAY: dict[str, Any] = {
    "gateway_id": "OPS01",
    "accepted": True,
    "target_gateway_id": "TRADER01",
    "cancelled_orders": 2,
    "cancelled_order_ids": [_ORDER_1, _ORDER_3],
    "cancelled_quotes": 0,
    "cancelled_quote_order_ids": [],
    "command_id": _CMD,
}
ADMIN_KILL_GLOBAL: dict[str, Any] = {
    "gateway_id": "OPS01",
    "accepted": True,
    "cancelled_orders": 57,
    "cancelled_order_ids": [_ORDER_1, _ORDER_3],
    "cancelled_quotes": 4,
    "cancelled_quote_order_ids": [_ORDER_2],
    "affected_gateways": 3,
    "affected_gateway_ids": ["MM01", "TRADER01", "TRADER02"],
    "command_id": _CMD,
}
ADMIN_ORDERS: dict[str, Any] = {
    "count": 1,
    "orders": [
        {
            **ORDER_CACHED,
            "gateway_id": "TRADER01",
        }
    ],
    "retention_sec": 3600,
}
ADMIN_ORDER_LIFECYCLE: dict[str, Any] = {
    "order_id": _ORDER_1,
    "indexed_through": "2026-08-29T15:10:41.207+00:00",
    "count": 2,
    "events": [
        {
            "timestamp": "2026-08-29T13:30:00.118000+00:00",
            "topic": topic_order_ack("TRADER01"),
            "gateway_id": "TRADER01",
            "symbol": "AAPL",
            "order_id": _ORDER_1,
            "payload": (
                '{"gateway_id": "TRADER01", "order_id": "' + _ORDER_1 + '", '
                '"accepted": true, "symbol": "AAPL", "side": "BUY", "qty": 100}'
            ),
        },
        {
            "timestamp": "2026-08-29T13:30:02.904000+00:00",
            "topic": topic_order_fill("TRADER01"),
            "gateway_id": "TRADER01",
            "symbol": "AAPL",
            "order_id": _ORDER_1,
            "payload": (
                '{"gateway_id": "TRADER01", "order_id": "' + _ORDER_1 + '", '
                '"fill_qty": 40, "fill_price": 187.25, "remaining_qty": 60, '
                '"status": "PARTIAL"}'
            ),
        },
    ],
}
ADMIN_POSITIONS: dict[str, Any] = {
    "gateway_id": "TRADER01",
    "count": 2,
    "positions": [
        {"symbol": "AAPL", "net_qty": 40, "avg_cost": 187.25},
        {"symbol": "TSLA", "net_qty": -25, "avg_cost": 249.6},
    ],
}

# ---------------------------------------------------------------------------
# Request examples and shared parameter text
# ---------------------------------------------------------------------------

STRUCTURE_CANCEL_ACK = (
    "`request_tag` (query) is echoed on the engine's cancel ack. Returns `202` "
    "(`PENDING_CANCEL`); with `?wait=ack`, `200` and the outcome (`ACKED`, or "
    "`REJECTED` with a `reject_code`), or `202` with `ack_timeout: true` if it "
    "did not come in time."
)

STRUCTURE_ACK = (
    "Returns `202` (`PENDING`), the verdict following on the private "
    "WebSocket; with `?wait=ack`, `200` and the verdict in the same response, "
    "or `202` with `ack_timeout: true` if it did not come in time. Send an "
    "`Idempotency-Key` to make a retry safe."
)

WAIT_ACK = (
    "Pass `ack` to hold the response until the engine acknowledges the "
    "request (up to the gateway's `wait_ack_sec`). Without it the call "
    "returns immediately with a `PENDING` status and the verdict arrives on "
    "the private WebSocket."
)

#: Named request bodies for ``POST /orders`` (Swagger shows a dropdown).
ORDER_REQUEST_EXAMPLES: dict[str, Example] = {
    "limit": {
        "summary": "Limit order",
        "description": "Buy 100 AAPL at 187.25, good for the day.",
        "value": {
            "symbol": "AAPL",
            "side": "BUY",
            "order_type": "LIMIT",
            "quantity": 100,
            "price": 187.25,
            "tif": "DAY",
            "client_tag": "strategy-7",
        },
    },
    "market": {
        "summary": "Market order",
        "description": "Takes whatever the book offers; `price` is forbidden.",
        "value": {
            "symbol": "MSFT",
            "side": "SELL",
            "order_type": "MARKET",
            "quantity": 50,
        },
    },
    "iceberg": {
        "summary": "Iceberg order",
        "description": "Shows 500 at a time out of 5000; `visible_qty` < `quantity`.",
        "value": {
            "symbol": "MSFT",
            "side": "SELL",
            "order_type": "ICEBERG",
            "quantity": 5000,
            "visible_qty": 500,
            "price": 412.8,
            "tif": "GTC",
        },
    },
    "stop_limit": {
        "summary": "Stop-limit order",
        "description": "Becomes a limit order at `price` once `stop_price` trades.",
        "value": {
            "symbol": "TSLA",
            "side": "SELL",
            "order_type": "STOP_LIMIT",
            "quantity": 25,
            "stop_price": 245.0,
            "price": 244.5,
        },
    },
    "trailing_stop": {
        "summary": "Trailing stop",
        "description": "Stop that follows the market at a fixed distance.",
        "value": {
            "symbol": "TSLA",
            "side": "SELL",
            "order_type": "TRAILING_STOP",
            "quantity": 25,
            "trail_offset": 2.5,
        },
    },
}


def drop_stock_validation_error(schema: dict[str, Any]) -> None:
    """Remove FastAPI's automatic ``422 HTTPValidationError`` from *schema*.

    This gateway answers a malformed request with ``400`` and its own error
    envelope (see ``RequestValidationError`` handling in ``main.py``), so the
    stock 422 FastAPI adds to every route documents a response that is never
    sent. Routes that really do return 422 declare it explicitly, without the
    stock schema, and are left alone.
    """
    for operations in schema.get("paths", {}).values():
        for operation in operations.values():
            response = operation.get("responses", {}).get("422")
            if response is None:
                continue
            body = response.get("content", {}).get("application/json", {})
            if body.get("schema", {}).get("$ref", "").endswith("/HTTPValidationError"):
                del operation["responses"]["422"]
    components = schema.get("components", {}).get("schemas", {})
    components.pop("HTTPValidationError", None)
    components.pop("ValidationError", None)


def restore_example_nulls(schema: dict[str, Any], routes: Sequence[BaseRoute]) -> None:
    """Put the ``null`` fields of every response example back into *schema*.

    FastAPI encodes the whole document with ``exclude_none``
    (``fastapi.openapi.utils.get_openapi``), which also strips each ``None``
    inside an example value: a nullable required field then looked optional
    to a client written from the contract (CG11, finding F11). Each example is
    copied again from the route's own ``responses=``, encoded without it.
    """
    for route in iter_route_contexts(routes):
        if not isinstance(route.original_route, APIRoute):
            continue
        if not route.include_in_schema:
            continue
        operations = schema["paths"][route.path_format]
        for method in route.methods or ():
            published = operations[method.lower()]["responses"]
            for code, documented in route.responses.items():
                media = documented.get("content", {}).get("application/json", {})
                for key in ("example", "examples"):
                    if key in media:
                        shown = published[str(code)]["content"]["application/json"]
                        shown[key] = jsonable_encoder(media[key])


# ---------------------------------------------------------------------------
# Route examples (WP-API04)
#
# What each route actually sends. The examples above are the engine's
# payloads, kept pure because they are checked against the message specs;
# a route's example is that payload as the engine serialises it (through the
# generated binding, so no always-present field is missing) plus whatever the
# gateway adds -- a D6 `count`, the session locale, an un-nested bootstrap.
# tests/test_api_gateway_openapi.py checks each against its response model.
# ---------------------------------------------------------------------------


def _wire(message: Any, example: dict[str, Any]) -> dict[str, Any]:
    payload: dict[str, Any] = message.from_dict(example).to_dict()
    return payload


def _counted(reply: dict[str, Any], key: str) -> dict[str, Any]:
    return {**reply, "count": len(reply[key])}


def _page(page: dict[str, Any], key: str) -> dict[str, Any]:
    """A history page as sent: no internal `_rowid`, `next_cursor` always set."""
    rows = [{k: v for k, v in row.items() if k != "_rowid"} for row in page[key]]
    cursor = (
        "eyJ0cyI6IjIwMjYtMDgtMjlUMTM6MzA6MDIuOTA0KzAwOjAwIn0"
        if page.get("has_more")
        else None
    )
    return {**page, key: rows, "next_cursor": cursor}


REFERENCE_REPLY = _wire(system_msgs.Reference, REFERENCE_BUNDLE)
REFERENCE_SYMBOLS_REPLY = {
    "symbols": REFERENCE_REPLY["symbols"],
    "count": len(REFERENCE_REPLY["symbols"]),
    "config_version": REFERENCE_REPLY["config_version"],
}
REFERENCE_INDEXES_REPLY = {
    "indexes": REFERENCE_REPLY["indexes"],
    "count": len(REFERENCE_REPLY["indexes"]),
    "config_version": REFERENCE_REPLY["config_version"],
}
SYMBOLS_REPLY = _counted(_wire(system_msgs.Symbols, SYMBOLS), "symbols")
SESSION: dict[str, Any] = {
    **_wire(system_msgs.SessionStatus, SESSION_STATUS),
    "session_timezone": "Europe/Stockholm",
    "session_date": "2026-08-29",
}
HALTS_REPLY = _counted(_wire(system_msgs.HaltStatus, HALT_STATUS), "halted")
QUOTES_REPLY = _counted(_wire(system_msgs.QuoteBootstrap, QUOTE_BOOTSTRAP), "quotes")
QUOTE_LEGS_REPLY = _counted(_wire(system_msgs.QuoteLegs, QUOTE_LEGS), "legs")
NEWS_REPLY: dict[str, Any] = {
    "news": [
        {**_wire(news_msgs.NewsEvent, item), "resolution": None}
        for item in NEWS["news"]
    ],
    "count": len(NEWS["news"]),
    "total": 37,
    "has_more": True,
    "sectors": NEWS["sectors"],
}
POSITIONS_REPLY = _counted(POSITIONS, "positions")
STATUS_REPLY: dict[str, Any] = {"gateway_id": "TRADER01", "gateway_role": "TRADER"}
ORDERS_LIST_REPLY = _counted(_wire(order_msgs.Orders, ORDERS_LIST), "orders")
MASS_CANCEL_REPLY = _wire(risk_msgs.KillSwitchAck, MASS_CANCEL)

#: ``book.AAPL`` as the engine publishes it (display prices only).
BOOK_SNAPSHOT: dict[str, Any] = {
    "symbol": "AAPL",
    "tick_decimals": 2,
    "ts_ns": _T0 + 250_000_000,
    "bids": [
        {"price": 186.9, "qty": 300, "count": 2},
        {"price": 186.85, "qty": 500, "count": 1},
        {"price": 186.8, "qty": 1200, "count": 5},
    ],
    "asks": [
        {"price": 186.95, "qty": 250, "count": 1},
        {"price": 187.0, "qty": 600, "count": 3},
        {"price": 187.1, "qty": 900, "count": 4},
    ],
    "last_price": 186.95,
    "last_qty": 100,
    "last_buy_price": 186.95,
    "last_sell_price": 186.9,
    "recent_trades": [
        {
            "id": "T-20260829-000411",
            "symbol": "AAPL",
            "buy_order_id": _ORDER_2,
            "sell_order_id": _ORDER_3,
            "buy_gateway_id": "TRADER01",
            "sell_gateway_id": "MM01",
            "price": 186.9,
            "quantity": 50,
            "ts_ns": _T0 + 100_000_000,
        },
        {
            "id": _TRADE_1,
            "symbol": "AAPL",
            "buy_order_id": _ORDER_1,
            "sell_order_id": _ORDER_3,
            "buy_gateway_id": "TRADER01",
            "sell_gateway_id": "MM01",
            "price": 186.95,
            "quantity": 100,
            "ts_ns": _T0 + 200_000_000,
        },
    ],
}
#: ``seq`` the examples give ``BOOK_SNAPSHOT``'s WebSocket frame.
BOOK_SEQ = 4812
BOOK_REPLY: dict[str, Any] = {
    "symbol": "AAPL",
    "tick_decimals": 2,
    "ts_ns": _T0 + 250_000_000,
    "seq": BOOK_SEQ,
    "bids": [
        {"price": 186.9, "qty": 300, "count": 2, "price_ticks": 18690},
        {"price": 186.85, "qty": 500, "count": 1, "price_ticks": 18685},
        {"price": 186.8, "qty": 1200, "count": 5, "price_ticks": 18680},
    ],
    "asks": [
        {"price": 186.95, "qty": 250, "count": 1, "price_ticks": 18695},
        {"price": 187.0, "qty": 600, "count": 3, "price_ticks": 18700},
        {"price": 187.1, "qty": 900, "count": 4, "price_ticks": 18710},
    ],
    "last_price": 186.95,
    "last_price_ticks": 18695,
    "last_qty": 100,
    "last_buy_price": 186.95,
    "last_buy_price_ticks": 18695,
    "last_sell_price": 186.9,
    "last_sell_price_ticks": 18690,
    "recent_trades": [
        {**BOOK_SNAPSHOT["recent_trades"][0], "price_ticks": 18690},
        {**BOOK_SNAPSHOT["recent_trades"][1], "price_ticks": 18695},
    ],
}
BOOK_LIST_REPLY: dict[str, Any] = {
    "books": [
        {
            "symbol": "AAPL",
            "tick_decimals": 2,
            "ts_ns": _T0 + 250_000_000,
            "seq": BOOK_SEQ,
            "best_bid": BOOK_REPLY["bids"][0],
            "best_ask": BOOK_REPLY["asks"][0],
            "last_price": 186.95,
            "last_price_ticks": 18695,
        },
        {
            "symbol": "MSFT",
            "tick_decimals": 2,
            "ts_ns": _T0 + 120_000_000,
            "seq": 2031,
            "best_bid": {"price": 411.3, "qty": 200, "count": 1, "price_ticks": 41130},
            "best_ask": {"price": 411.4, "qty": 400, "count": 2, "price_ticks": 41140},
            "last_price": 411.35,
            "last_price_ticks": 41135,
        },
        {
            "symbol": "TSLA",
            "tick_decimals": 2,
            "ts_ns": _T0 - 60_000_000_000,
            "seq": 977,
            "best_bid": None,
            "best_ask": {"price": 248.4, "qty": 100, "count": 1, "price_ticks": 24840},
            "last_price": None,
            "last_price_ticks": None,
        },
    ],
    "count": 3,
}

HISTORY_ORDERS_REPLY = _page(HISTORY_ORDERS, "events")
HISTORY_FILLS_REPLY = _page(HISTORY_FILLS, "events")
HISTORY_TRADES_REPLY = _page(HISTORY_TRADES, "trades")
HISTORY_DAILY_REPLY = _page(HISTORY_DAILY, "daily")
HISTORY_PRICE_SNAPSHOTS_REPLY = _page(HISTORY_PRICE_SNAPSHOTS, "snapshots")
HISTORY_INDEX_DAILY_REPLY = _page(HISTORY_INDEX_DAILY, "daily")
HISTORY_INDEX_SNAPSHOTS_REPLY = _page(HISTORY_INDEX_SNAPSHOTS, "snapshots")

ADMIN_GATEWAYS_REPLY = _counted(_wire(system_msgs.Gateways, ADMIN_GATEWAYS), "gateways")
ADMIN_RISK_STATE_REPLY = _counted(
    _wire(system_msgs.RiskState, ADMIN_RISK_STATE), "symbols"
)
ADMIN_HALT_ACK_REPLY = _wire(risk_msgs.SymbolHaltAck, ADMIN_HALT_ACK)
ADMIN_RESUME_ACK_REPLY = _wire(risk_msgs.SymbolResumeAck, ADMIN_RESUME_ACK)
ADMIN_KILL_SYMBOL_REPLY = _wire(risk_msgs.CancelSymbolAck, ADMIN_KILL_SYMBOL)
ADMIN_KILL_GATEWAY_REPLY = _wire(risk_msgs.KillSwitchGatewayAck, ADMIN_KILL_GATEWAY)
ADMIN_KILL_GLOBAL_REPLY = _wire(risk_msgs.KillSwitchGlobalAck, ADMIN_KILL_GLOBAL)
ADMIN_KICK_REPLY = _wire(risk_msgs.GatewayKickAck, ADMIN_KICK)
ADMIN_KILL_GATEWAY_SYMBOL_REPLY = _wire(
    risk_msgs.KillSwitchGatewayAck,
    {
        **ADMIN_KILL_GATEWAY,
        "symbol": "AAPL",
        "cancelled_order_ids": [_ORDER_1],
        "cancelled_orders": 1,
    },
)
ADMIN_QUOTE_CANCEL_REPLY = _wire(
    risk_msgs.KillSwitchGatewayAck,
    {
        **ADMIN_KILL_GATEWAY,
        "target_gateway_id": "MM01",
        "symbol": "AAPL",
        "quotes_only": True,
        "cancelled_orders": 0,
        "cancelled_order_ids": [],
        "cancelled_quotes": 2,
        "cancelled_quote_order_ids": [_ORDER_2, _ORDER_3],
    },
)
ADMIN_HALT_ALL_REPLY = _wire(
    risk_msgs.CircuitBreakerHaltAllAck,
    {
        "gateway_id": "OPS01",
        "accepted": True,
        "halted_symbols": 3,
        "halted_symbol_ids": ["AAPL", "MSFT", "TSLA"],
        "cancelled_quotes": 4,
        "cancelled_quote_order_ids": [_ORDER_2, _ORDER_3],
    },
)
ADMIN_RESUME_ALL_REPLY = _wire(
    risk_msgs.CircuitBreakerResumeAllAck,
    {
        "gateway_id": "OPS01",
        "accepted": True,
        "resumed_symbols": 3,
        "resumed_symbol_ids": ["AAPL", "MSFT", "TSLA"],
    },
)
ADMIN_REOPEN_REPLY = {
    "dry_run": (
        "dry_run: the indicative print, nothing changed",
        _wire(
            risk_msgs.ForceUncrossAck,
            {
                "gateway_id": "OPS01",
                "accepted": True,
                "symbol": "AAPL",
                "dry_run": True,
                "indicative_price": 187.25,
                "indicative_qty": 1200,
                "surplus": 300,
                "imbalance_side": "BUY",
                "printed_price": None,
                "traded_qty": 0,
                "command_id": _CMD,
            },
        ),
    ),
    "reopened": (
        "Reopened at an operator price",
        _wire(
            risk_msgs.ForceUncrossAck,
            {
                "gateway_id": "OPS01",
                "accepted": True,
                "symbol": "AAPL",
                "dry_run": False,
                "indicative_price": 187.25,
                "indicative_qty": 1200,
                "surplus": 300,
                "imbalance_side": "BUY",
                "printed_price": 187.25,
                "traded_qty": 1200,
                "command_id": _CMD,
            },
        ),
    ),
}
ADMIN_GATEWAY_ORDERS_REPLY = _counted(
    _wire(order_msgs.Orders, {**ORDERS_LIST, "gateway_id": "MM01"}), "orders"
)
ADMIN_PRICE_LEVEL_REPLY = _counted(
    _wire(
        order_msgs.PriceLevelOrders,
        {
            "gateway_id": "OPS01",
            "symbol": "AAPL",
            "price": 187.25,
            "rejected": False,
            "orders": [{**_ORDER_DISPLAY_LIMIT, "gateway_id": "TRADER01"}],
        },
    ),
    "orders",
)
ADMIN_VOLUME_REPLY = _counted(
    _wire(
        system_msgs.Volume,
        {
            "gateway_id": "OPS01",
            "symbols": [
                {"symbol": "AAPL", "qty": 18400, "value": 3445200.0, "trades": 312},
                {"symbol": "MSFT", "qty": 9100, "value": 3756480.0, "trades": 140},
            ],
            "total_qty": 27500,
            "total_value": 7201680.0,
            "total_trades": 452,
        },
    ),
    "symbols",
)
ADMIN_REBALANCE_REPLY = _wire(index_msgs.IndexRebalanceAck, ADMIN_REBALANCE)

BOOTSTRAP_TRADER: dict[str, Any] = {
    "ts": "2026-08-29T13:30:05.412+00:00",
    "incomplete": [],
    "gateway_id": "TRADER01",
    "gateway_role": "TRADER",
    "session_timezone": "Europe/Stockholm",
    "reference": REFERENCE_REPLY,
    "session": SESSION,
    "positions": POSITIONS["positions"],
    "orders": ORDERS_LIST_REPLY["orders"],
    "recent_fills": HISTORY_FILLS_REPLY["events"],
    "halts": [],
    "capabilities": _CAPABILITIES,
}
BOOTSTRAP_MM: dict[str, Any] = {
    **BOOTSTRAP_TRADER,
    "gateway_id": "MM01",
    "gateway_role": "MARKET_MAKER",
    "quotes": QUOTES_REPLY["quotes"],
    "quote_legs": QUOTE_LEGS_REPLY["legs"],
}
BOOTSTRAP_ADMIN: dict[str, Any] = {
    "ts": "2026-08-29T13:30:05.412+00:00",
    "incomplete": [],
    "gateway_id": "OPS01",
    "gateway_role": "ADMIN",
    "session_timezone": "Europe/Stockholm",
    "reference": REFERENCE_REPLY,
    "session": SESSION,
    "gateways": ADMIN_GATEWAYS_REPLY["gateways"],
    "halts": [],
    "active_order_counts": {"TRADER01": 2, "MM01": 2, "OPS01": 0},
    "monitor_last_seq": {"TRADER01": 1843, "MM01": 5120, "OPS01": 77},
    "capabilities": _CAPABILITIES,
}


# ---------------------------------------------------------------------------
# Clearing (rows as clearing.db stores them, then as the routes return them)
# ---------------------------------------------------------------------------

_CL_DAY = "2026-08-29"
_CL_PREV_DAY = "2026-08-28"
_FLUSH = _T0 + 4_200_000_000


def _clearing_money(row: dict[str, Any], *money: str) -> dict[str, Any]:
    """*row* as a clearing route returns it: ``<name>_ticks`` as stored and
    ``<name>`` in display currency, per the row's ``tick_decimals``."""
    scale = 10 ** row["tick_decimals"]
    out = dict(row)
    for name in money:
        out[f"{name}_ticks"] = row[name]
        out[name] = None if row[name] is None else row[name] / scale
    return out


def _bounded(key: str, items: list[dict[str, Any]]) -> dict[str, Any]:
    return {key: items, "count": len(items), "has_more": False}


_POSITION_STORED: list[dict[str, Any]] = [
    {
        "gateway_id": "TRADER01",
        "symbol": "AAPL",
        "net_qty": 110,
        "tick_decimals": 2,
        "avg_cost": 18733.333333333332,
        "mark_price": 18800,
        "realized_pnl": 2666.666666666715,
        "unrealized_pnl": 7333.333333333467,
        "buy_qty": 150,
        "sell_qty": 40,
        "buy_notional": 2810000,
        "sell_notional": 752000,
        "last_trade_ts_ns": _T0,
        "updated_ts_ns": _FLUSH,
    },
    {
        "gateway_id": "TRADER01",
        "symbol": "MSFT",
        "net_qty": -20,
        "tick_decimals": 2,
        "avg_cost": 41210.0,
        "mark_price": 41150,
        "realized_pnl": 0.0,
        "unrealized_pnl": 1200.0,
        "buy_qty": 0,
        "sell_qty": 20,
        "buy_notional": 0,
        "sell_notional": 824200,
        "last_trade_ts_ns": _T0 - 3_600_000_000_000,
        "updated_ts_ns": _FLUSH,
    },
]
_POSITION_MONEY = (
    "avg_cost",
    "mark_price",
    "realized_pnl",
    "unrealized_pnl",
    "buy_notional",
    "sell_notional",
)
CLEARING_POSITIONS = [_clearing_money(r, *_POSITION_MONEY) for r in _POSITION_STORED]
CLEARING_POSITIONS_REPLY = _bounded("positions", CLEARING_POSITIONS)

CLEARING_EXPOSURE_REPLY = _bounded(
    "exposure",
    [
        _clearing_money(
            {
                "gateway_id": r["gateway_id"],
                "symbol": r["symbol"],
                "net_qty": r["net_qty"],
                "tick_decimals": r["tick_decimals"],
                "mark_price": r["mark_price"],
                "net_notional": r["net_qty"] * r["mark_price"],
                "gross_notional": abs(r["net_qty"] * r["mark_price"]),
                "realized_pnl": r["realized_pnl"],
                "unrealized_pnl": r["unrealized_pnl"],
                "total_pnl": r["realized_pnl"] + r["unrealized_pnl"],
            },
            "mark_price",
            "net_notional",
            "gross_notional",
            "realized_pnl",
            "unrealized_pnl",
            "total_pnl",
        )
        for r in _POSITION_STORED
    ],
)

_CLEARING_TRADE = _clearing_money(
    {
        "trade_id": "000007-000000412",
        "ts_ns": _T0,
        "ingest_ts_ns": _T0 + 1_250_000_000,
        "trade_date": _CL_DAY,
        "symbol": "AAPL",
        "quantity": 40,
        "tick_decimals": 2,
        "price": 18800,
        "buy_gateway_id": None,
        "sell_gateway_id": "TRADER01",
        "buy_order_id": None,
        "sell_order_id": _ORDER_1,
        "aggressor_side": "SELL",
        "match_type": "CONTINUOUS",
        "msg_id": "01K3QH4Z7T6R2W9X8V5N3M1B0C",
    },
    "price",
)
CLEARING_TRADES_REPLY: dict[str, Any] = {
    "trades": [_CLEARING_TRADE],
    "count": 1,
    "has_more": True,
    "next_cursor": "MTc4ODAxMzgwMDAwMDAwMDAwMDoxNzg4MDEzODAxMjUwMDAwMDAwOjAwMDAwNy0wMDAwMDA0MTI",
    "retained_from": "2026-06-01",
}

CLEARING_DAILY_REPLY = _bounded(
    "daily",
    [
        _clearing_money(
            {
                "trade_date": _CL_DAY,
                "gateway_id": "TRADER01",
                "symbol": "AAPL",
                "tick_decimals": 2,
                "traded_qty": 40,
                "traded_notional": 752000,
                "buy_qty": 0,
                "sell_qty": 40,
                "buy_notional": 0,
                "sell_notional": 752000,
                "net_amount": -752000,
                "realized_pnl": 2666.666666666715,
                "end_net_qty": 110,
                "end_avg_cost": 18733.333333333332,
                "end_unrealized_pnl": 7333.333333333467,
                "last_trade_ts_ns": _T0,
                "updated_ts_ns": _FLUSH,
            },
            "traded_notional",
            "buy_notional",
            "sell_notional",
            "net_amount",
            "realized_pnl",
            "end_avg_cost",
            "end_unrealized_pnl",
        )
    ],
)

CLEARING_CLOSE_SNAPSHOTS_REPLY = _bounded(
    "snapshots",
    [
        _clearing_money(
            {
                "trade_date": day,
                "gateway_id": "TRADER01",
                "symbol": "AAPL",
                "net_qty": qty,
                "tick_decimals": 2,
                "realized_pnl": realized,
                "unrealized_pnl": unrealized,
                "mark_price": mark,
            },
            "realized_pnl",
            "unrealized_pnl",
            "mark_price",
        )
        for day, qty, realized, unrealized, mark in (
            (_CL_DAY, 110, 2666.666666666715, 7333.333333333467, 18800),
            (_CL_PREV_DAY, 150, 0.0, 2500.0000000002, 18750),
        )
    ],
)

CLEARING_SYMBOLS_REPLY = _bounded(
    "symbols",
    [
        _clearing_money(
            {
                "symbol": "AAPL",
                "tick_decimals": 2,
                "traded_qty": 380,
                "traded_notional": 7124000.0,
                "realized_pnl": 0.0,
                "open_net_qty": 0,
                "open_long_qty": 110,
                "open_short_qty": 110,
                "long_holders": 1,
                "short_holders": 1,
                "open_unrealized_pnl": 0.0,
            },
            "traded_notional",
            "realized_pnl",
            "open_unrealized_pnl",
        )
    ],
)

CLEARING_POSITION_REPLAY_REPLY = {
    "gateway_id": "TRADER01",
    "symbol": "AAPL",
    "trade_date": "2026-08-29",
    "trades_retained": True,
    "has_more": False,
    "start": {
        "net_qty": 150,
        "tick_decimals": 2,
        "avg_cost": 187.33333333333334,
        "avg_cost_ticks": 18733.333333333332,
    },
    "steps": [
        {
            "trade_id": "000007-000000006",
            "ts_ns": 1788013800000000000,
            "side": "SELL",
            "quantity": 40,
            "kind": "reduce",
            "net_qty": 110,
            "tick_decimals": 2,
            "price": 188.0,
            "price_ticks": 18800.0,
            "avg_cost": 187.33333333333334,
            "avg_cost_ticks": 18733.333333333332,
            "realized_delta": 26.66666666666715,
            "realized_delta_ticks": 2666.666666666715,
            "realized_day": 26.66666666666715,
            "realized_day_ticks": 2666.666666666715,
            "unrealized": 73.33333333333466,
            "unrealized_ticks": 7333.333333333467,
        }
    ],
    "matches_daily_row": True,
    "matches_position": True,
    "daily_row": {
        "end_net_qty": 110,
        "tick_decimals": 2,
        "end_avg_cost": 187.33333333333334,
        "end_avg_cost_ticks": 18733.333333333332,
        "realized_pnl": 26.66666666666715,
        "realized_pnl_ticks": 2666.666666666715,
    },
}

CLEARING_FLOWS_REPLY = {
    "trade_date": "2026-08-28",
    "symbol": None,
    "trades_retained": True,
    "pairs": [
        {
            "buyer": "TRADER01",
            "seller": "MM01",
            "trades": 2,
            "quantity": 150,
            "value": 28100.0,
        },
        {
            "buyer": "MM01",
            "seller": "TRADER01",
            "trades": 1,
            "quantity": 1000,
            "value": 1085.0,
        },
    ],
}

CLEARING_NETTING_REPLY = {
    "trade_date": "2026-08-28",
    "trades_retained": True,
    "trade_count": 3,
    "traded_qty": 1150,
    "gross_value": 29185.0,
    "payment_count": 2,
    "net_paid": 27015.0,
    "net_received": 27015.0,
    "gateways": [
        {
            "gateway_id": "MM01",
            "bought_value": 1085.0,
            "sold_value": 28100.0,
            "net_amount": -27015.0,
            "trade_count": 3,
        },
        {
            "gateway_id": "TRADER01",
            "bought_value": 28100.0,
            "sold_value": 1085.0,
            "net_amount": 27015.0,
            "trade_count": 3,
        },
    ],
}

_PARTICIPANT = {
    "gateway_id": "TRADER01",
    "realized_pnl": 26.666666666667,
    "unrealized_pnl": 85.333333333335,
    "total_pnl": 112.000000000002,
    "position_count": 2,
    "open_position_count": 2,
    "last_update_ts_ns": _FLUSH,
}
CLEARING_PARTICIPANTS_REPLY = _bounded(
    "participants",
    [
        _PARTICIPANT,
        {
            **_PARTICIPANT,
            "gateway_id": "MM01",
            "realized_pnl": -26.666666666667,
            "unrealized_pnl": -85.333333333335,
            "total_pnl": -112.000000000002,
        },
    ],
)


def _participant_links(gateway_id: str) -> dict[str, str]:
    base = "/api/v1/clearing"
    names = {
        "positions": "positions",
        "exposure": "exposure",
        "trades": "trades",
        "daily": "daily",
        "close_snapshots": "close-snapshots",
        "gateway_sessions": "gateway-sessions",
        "settlements": "settlements",
        "balances": "balances",
    }
    return {key: f"{base}/{path}?gateway={gateway_id}" for key, path in names.items()}


CLEARING_PARTICIPANT: dict[str, Any] = {
    **_PARTICIPANT,
    "positions": CLEARING_POSITIONS,
    "latest_close_date": _CL_PREV_DAY,
    "links": _participant_links("TRADER01"),
}

CLEARING_GAP: dict[str, Any] = {
    "trade_date": _CL_DAY,
    "ts_ns": _T0 - 600_000_000_000,
    "run_seq": 7,
    "last_seq": 398,
    "next_seq": 401,
    "missing_trades": 2,
}
EOD_RUN: dict[str, Any] = {
    "trade_date": _CL_PREV_DAY,
    "status": "ok",
    "started_at": "2026-08-28T15:35:00+00:00",
    "finished_at": "2026-08-28T15:35:02+00:00",
    "steps": [
        {"step": "settle", "status": "ok", "message": "3 accounts"},
        {"step": "report", "status": "ok", "message": "3 statements"},
    ],
}
CLEARING_SUMMARY: dict[str, Any] = {
    "participant_count": 2,
    "open_position_count": 4,
    "realized_pnl": 0.0,
    "unrealized_pnl": 0.0,
    "last_trade_ts_ns": _T0,
    "last_flush_ts_ns": _FLUSH,
    "session_date": _CL_DAY,
    "gap_count": 1,
    "latest_gap": CLEARING_GAP,
    "eod_db_status": "ok",
    "last_eod_run": EOD_RUN,
}

CLEARING_SESSION_EVENTS_REPLY = _bounded(
    "events",
    [
        {
            "id": 42,
            "event_type": "PHASE",
            "ts_ns": _T0 + 9_000_000_000_000,
            "trade_date": _CL_DAY,
            "phase": {"state": "CLOSED", "prev_state": "CLOSING_AUCTION"},
        },
        {
            "id": 41,
            "event_type": "GAP",
            "ts_ns": CLEARING_GAP["ts_ns"],
            "trade_date": _CL_DAY,
            "gap": {
                key: CLEARING_GAP[key]
                for key in ("run_seq", "last_seq", "next_seq", "missing_trades")
            },
        },
        {
            "id": 37,
            "event_type": "EOD",
            "ts_ns": _T0 - 77_000_000_000_000,
            "trade_date": _CL_PREV_DAY,
            "eod": {"symbols_count": 3, "marked_symbols": ["AAPL", "MSFT", "TSLA"]},
        },
    ],
)

CLEARING_GATEWAY_SESSIONS_REPLY = _bounded(
    "sessions",
    [
        {
            "gateway_id": "TRADER01",
            "connected_at_ns": _T0 - 14_400_000_000_000,
            "disconnected_at_ns": None,
            "disconnect_reason": None,
        },
        {
            "gateway_id": "TRADER01",
            "connected_at_ns": _T0 - 100_800_000_000_000,
            "disconnected_at_ns": _T0 - 72_000_000_000_000,
            "disconnect_reason": "logout",
        },
    ],
)

CLEARING_RECONCILIATION_REPLY: dict[str, Any] = {
    **_bounded(
        "discrepancies",
        [
            _clearing_money(
                {
                    "side": "BUY",
                    "trade_date": _CL_PREV_DAY,
                    "gateway_id": "TRADER01",
                    "symbol": "AAPL",
                    "raw_qty": 150,
                    "summary_qty": 140,
                    "qty_diff": 10,
                    "tick_decimals": 2,
                    "raw_notional": 2810000,
                    "summary_notional": 2622500,
                    "notional_diff": 187500,
                },
                "raw_notional",
                "summary_notional",
                "notional_diff",
            )
        ],
    ),
    "retained_from": "2026-06-01",
    "compared_from": _CL_PREV_DAY,
    "compared_to": _CL_DAY,
}

CLEARING_HEALTH: dict[str, Any] = {
    "database": {
        "available": True,
        "detail": "readable",
        "wal_mode": "wal",
        "trade_events_rows": 18452,
        "gateway_symbol_positions_rows": 9,
        "gateway_daily_summary_rows": 512,
        "last_trade_ts_ns": _T0,
        "last_flush_ts_ns": _FLUSH,
    },
    "process": {"alive": True, "detail": "replied at 2026-08-29T13:30:05.118+00:00"},
}

CLEARING_SETTLEMENTS_REPLY: dict[str, Any] = {
    "settlements": [
        {
            "trade_date": _CL_PREV_DAY,
            "account": "TRADER01",
            "amount_minor": 2500,
            "amount": "25.00",
            "detail": {"AAPL": "25.0000000000002", "MSFT": "0"},
            "run_status": "ok",
        },
        {
            "trade_date": _CL_PREV_DAY,
            "account": "MM01",
            "amount_minor": -2500,
            "amount": "-25.00",
            "detail": {"AAPL": "-25.0000000000002", "MSFT": "0"},
            "run_status": "ok",
        },
    ],
    "count": 2,
    "has_more": False,
    "runs": [EOD_RUN],
    "eod_db_available": True,
}

CLEARING_BALANCES_REPLY: dict[str, Any] = {
    "balances": [
        {
            "account": "TRADER01",
            "opening_balance_minor": 1000000,
            "opening_balance": "10000.00",
            "settlement_total_minor": 2500,
            "settlement_total": "25.00",
            "balance_minor": 1002500,
            "balance": "10025.00",
        }
    ],
    "count": 1,
    "as_of": _CL_PREV_DAY,
    "last_settled_date": _CL_PREV_DAY,
    "eod_db_available": True,
}


# ---------------------------------------------------------------------------
# Audit (ADMIN)
# ---------------------------------------------------------------------------

AUDIT_COLLECTIONS: dict[str, Any] = {
    "collections": [{"id": "default", "available": True, "reason": None, "files": 3}],
    "count": 1,
}

AUDIT_JOB: dict[str, Any] = {
    "job_id": "j-5a1f0c9e3b7d2846",
    "kind": "prepare",
    "snapshot_id": "s-3f1c9a07be52d4e6a810",
    "options": {},
    "state": "running",
    "stage": "reading",
    "progress": {"done": 96000, "total": 184213},
    "heartbeat_at": "2026-06-15T15:40:09.512+00:00",
    "created_at": "2026-06-15T15:40:02.240+00:00",
    "started_at": "2026-06-15T15:40:02.731+00:00",
    "finished_at": None,
    "reason": None,
    "detail": None,
    "result_id": None,
}

AUDIT_RESULT: dict[str, Any] = {
    "job_id": "j-5a1f0c9e3b7d2846",
    "kind": "prepare",
    "snapshot_id": "s-3f1c9a07be52d4e6a810",
    "finished_at": "2026-06-15T15:40:31.006+00:00",
    "content": {
        "generation": 1,
        "reused": False,
        "built_at": "2026-06-15T15:40:30.988+00:00",
        "records": 184213,
        "detection": "strict=0 clock_skew=5",
        "version": "0.86.0",
    },
}

AUDIT_SNAPSHOT: dict[str, Any] = {
    "snapshot_id": "s-3f1c9a07be52d4e6a810",
    "generation": 1,
    "prepare": {
        **AUDIT_JOB,
        "state": "succeeded",
        "stage": "publishing",
        "progress": None,
        "finished_at": "2026-06-15T15:40:31.006+00:00",
        "result_id": "j-5a1f0c9e3b7d2846",
    },
    "collection_id": "default",
    "created_at": "2026-06-15T15:40:02.118+00:00",
    "entries": 184213,
    "first_ts": "2026-06-15T07:00:00.001+00:00",
    "last_ts": "2026-06-15T15:30:12.874+00:00",
    "files": [
        {
            "name": "audit/audit-2026-06-14.log.zst",
            "kind": "archive",
            "size": 4120992,
            "cutoff": 4120992,
            "torn_bytes": 0,
            "sha256": "2c4e6a8b0d1f3e5a7c9b1d3f5e7a9c0b2d4f6e8a1c3b5d7f9e0a2c4b6d8f1e3a",
            "day": "2026-06-14",
        },
        {
            "name": "audit.log",
            "kind": "active",
            "size": 52114006,
            "cutoff": 52113870,
            "torn_bytes": 136,
            "sha256": "9b1e0c4f6a2d8e7b5c3a1f0e9d8c7b6a5f4e3d2c1b0a9f8e7d6c5b4a39281706",
            "day": None,
        },
    ],
    "runs": [
        {
            "run": 0,
            "run_seq": 7,
            "started_ts": "2026-06-15T07:00:00.001+00:00",
            "config_sha256": "4d2a1e9c0b7f6a5e3d8c2b1a0f9e8d7c6b5a4f3e2d1c0b9a8f7e6d5c4b3a2918",
            "first_ts": "2026-06-15T07:00:00.001+00:00",
            "last_ts": "2026-06-15T15:30:12.874+00:00",
            "records": 184213,
            "with_envelope": 184213,
            "ordering": "eseq",
        }
    ],
    "days": [
        {
            "day": "2026-06-13",
            "state": "retired",
            "files": [],
            "content_ok": None,
        },
        {
            "day": "2026-06-14",
            "state": "retained",
            "files": ["audit/audit-2026-06-14.log.zst"],
            "content_ok": True,
        },
    ],
    "capabilities": {
        "stories": {"available": True, "reason": None, "detail": ""},
        "causality": {"available": True, "reason": None, "detail": ""},
        "prices": {"available": True, "reason": None, "detail": ""},
        "book": {"available": True, "reason": None, "detail": ""},
        "rerun": {"available": True, "reason": None, "detail": ""},
        "queue": {"available": True, "reason": None, "detail": ""},
        "sim_context": {
            "available": False,
            "reason": "NOT_ATTACHED",
            "detail": "no simulator context database is attached",
        },
        "forensics": {"available": True, "reason": None, "detail": ""},
    },
    "symbols": [
        {"symbol": "AAA", "tick_decimals": 2},
        {"symbol": "BBB", "tick_decimals": 4},
    ],
    "manifest": {
        "state": "verified",
        "entries": 1,
        "head_sha256": "5b0c4e7f1a2d3c9e8b7a6f5e4d3c2b1a0f9e8d7c6b5a4f3e2d1c0b9a8f7e6d5c",
        "anchored": False,
        "problems": [],
        "chain_ok": True,
        "content_ok": True,
        "anchor": None,
        "checked_at": "2026-06-15T15:40:02.240+00:00",
    },
    "forensics": {
        "sha256": "9c1e0b7a6f5d4c3b2a1908f7e6d5c4b3a29180f7e6d5c4b3a2918f7e6d5c4b3a",
        "size": 2391,
        "tool_version": "0.86.0",
        "cut_trade_id": "000001-000000017",
        "statuses": {"PASS": 1, "FAIL": 1, "SKIPPED": 1, "ERROR": 1},
        "inputs": [
            {
                "name": "audit.log",
                "kind": "audit",
                "size": 412096,
                "sha256": "e3b7c1a09f8d6e5c4b3a29180f7e6d5c4b3a2918f7e6d5c4b3a2918f7e6d5c4b",
            },
            {
                "name": "stats.db",
                "kind": "store",
                "size": 98304,
                "sha256": "1f0e9d8c7b6a5f4e3d2c1b0a9f8e7d6c5b4a3f2e1d0c9b8a7f6e5d4c3b2a1f0e",
            },
        ],
        "inputs_match": True,
        "differing": [],
    },
    "gaps": [
        {
            "kind": "gap",
            "run": 0,
            "after_eseq": 165,
            "next_eseq": 168,
            "missing": 2,
            "before_ts": "2026-06-15T07:00:29.001+00:00",
            "after_ts": "2026-06-15T07:00:30.001+00:00",
            "file": "audit.log",
            "line": 167,
            "topics": {
                order_msgs.TOPIC_ORDER_CANCEL: 1,
                order_msgs.PREFIX_ORDER_CANCELLED + "TRADER03": 1,
            },
            "affects": ["causality", "forensics", "queue", "rerun", "stories"],
        }
    ],
    "eligibility": {
        "rerun": {
            "eligible": False,
            "earliest_missing": "whole_sequence",
            "prerequisites": [
                {
                    "id": "sequenced",
                    "label": "Every record carries the engine's "
                    "sequence section (the re-run reads no "
                    "other)",
                    "state": "met",
                    "detail": "",
                    "at": None,
                    "file": None,
                    "line": None,
                },
                {
                    "id": "engine_start",
                    "label": "The trail begins at an engine start",
                    "state": "met",
                    "detail": "",
                    "at": None,
                    "file": None,
                    "line": None,
                },
                {
                    "id": "run_config",
                    "label": "Every run's system.startup carries its " "configuration",
                    "state": "met",
                    "detail": "",
                    "at": None,
                    "file": None,
                    "line": None,
                },
                {
                    "id": "whole_sequence",
                    "label": "The engine-wide sequence never jumps " "within a run",
                    "state": "missing",
                    "detail": "the engine-wide sequence jumps from "
                    "165 to 168 before book.AAA at "
                    "2026-06-15T07:00:30.001+00:00: the "
                    "trail is not the engine's whole "
                    "output",
                    "at": "2026-06-15T07:00:30.001+00:00",
                    "file": "audit.log",
                    "line": 167,
                },
                {
                    "id": "recorder_continuous",
                    "label": "pm-audit never restarted while the " "engine published",
                    "state": "met",
                    "detail": "",
                    "at": None,
                    "file": None,
                    "line": None,
                },
            ],
        },
        "queue": {
            "eligible": False,
            "earliest_missing": "rerun",
            "prerequisites": [
                {
                    "id": "rerun",
                    "label": "A re-run of the trail",
                    "state": "missing",
                    "detail": "the engine-wide sequence jumps from "
                    "165 to 168 before book.AAA at "
                    "2026-06-15T07:00:30.001+00:00: the "
                    "trail is not the engine's whole "
                    "output",
                    "at": "2026-06-15T07:00:30.001+00:00",
                    "file": "audit.log",
                    "line": 167,
                }
            ],
        },
    },
    "sim_context": {
        "source": "market_sim_news.db",
        "sha256": "b63fdb03bed2da1432aa80e55da46a0b27e4f5a98314efff5e12aee9820c2707",
        "news_events": 4,
        "value_jumps": 1,
        "first_ns": "1781506817250000000",
        "last_ns": "1781506855250000000",
        "offset": {
            "measured": False,
            "offset_ns": None,
            "uncertainty_ns": None,
            "reason": "NO_CO_OBSERVED_EVENTS",
            "detail": "no record is observed on both the simulator's and the "
            "engine's clock (pm-market-sim publishes on its own "
            "socket, which pm-audit does not record)",
        },
        "clock": "simulator",
        "evidence": False,
    },
}

AUDIT_BOOK_AT: dict[str, Any] = {
    "snapshot_id": "s-3f1c9a07be52d4e6a810",
    "symbol": "AAA",
    "generation": 1,
    "clock": "receipt",
    "source": "recorded",
    "tick_decimals": 2,
    "at_ns": "1781506818000000000",
    "state": "observed",
    "observation": {
        "observed_ns": "1781506816001000000",
        "valid_until_ns": "1781506818001000000",
        "age_ns": "1999000000",
        "run": 0,
        "bids": [{"price_ticks": 9990, "price": "99.90", "qty": 200}],
        "asks": [{"price_ticks": 10010, "price": "100.10", "qty": 200}],
    },
    "ended": None,
    "phase": "CONTINUOUS",
    "masks": [],
    "reproduce": {
        "api": {
            "method": "GET",
            "url": "/api/v1/audit/market/AAA/book?snapshot_id=s-3f1c9a07be52d4e6a810&at=1781506818000000000",
        },
        "cli": None,
        "cli_reason": "No command line computes this view",
    },
}

AUDIT_ACTIVITY: dict[str, Any] = {
    "snapshot_id": "s-3f1c9a07be52d4e6a810",
    "generation": 1,
    "symbol": "AAA",
    "clock": "receipt",
    "from_ns": "1781506800001000000",
    "to_ns": "1781506898001000001",
    "bin_ns": "9800000001",
    "bins": [
        {
            "from_ns": "1781506800001000000",
            "to_ns": "1781506809801000001",
            "orders": 3,
            "executions": 0,
            "owner_cancels": 0,
            "system_cancels": 0,
            "rejects": 0,
        },
        {
            "from_ns": "1781506809801000001",
            "to_ns": "1781506819601000002",
            "orders": 10,
            "executions": 2,
            "owner_cancels": 0,
            "system_cancels": 6,
            "rejects": 0,
        },
    ],
    "phases": [
        {
            "phase": "CLOSED",
            "from_ns": "1781506800001000000",
            "to_ns": "1781506805001000000",
        },
        {
            "phase": "PRE_OPEN",
            "from_ns": "1781506805001000000",
            "to_ns": "1781506806001000000",
        },
        {
            "phase": "OPENING_AUCTION",
            "from_ns": "1781506806001000000",
            "to_ns": "1781506812001000000",
        },
        {
            "phase": "CONTINUOUS",
            "from_ns": "1781506812001000000",
            "to_ns": "1781506893001000000",
        },
        {
            "phase": "CLOSING_AUCTION",
            "from_ns": "1781506893001000000",
            "to_ns": "1781506896001000000",
        },
        {
            "phase": "CLOSED",
            "from_ns": "1781506896001000000",
            "to_ns": "1781506898001000000",
        },
    ],
    "masks": [
        {
            "kind": "halt",
            "from_ns": "1781506860001000000",
            "to_ns": "1781506891001000000",
            "detail": "ADMIN_SYMBOL",
        }
    ],
    "news": {"available": False, "reason": "NOT_ATTACHED"},
    "metrics_version": 1,
    "metrics": {
        "activity": {
            "label": "Activity",
            "unit": "events per bin",
            "definition": "Per time bin on the receipt clock: orders and "
            "quote legs admitted (at admission), "
            "executions (once per trade), owner and system "
            "cancellations (at the order's end) and order "
            "entries the engine refused.",
            "formula": "count per bin and layer",
            "denominator": None,
            "policy": None,
        }
    },
    "reproduce": {
        "api": {
            "method": "GET",
            "url": "/api/v1/audit/activity?snapshot_id=s-3f1c9a07be52d4e6a810&symbol=AAA&bins=10",
        },
        "cli": None,
        "cli_reason": "No command line computes this view",
    },
}

AUDIT_FLOWS: dict[str, Any] = {
    "snapshot_id": "s-3f1c9a07be52d4e6a810",
    "generation": 1,
    "symbol": "BBB",
    "bucket": "1m",
    "from_ns": "1781506800001000000",
    "to_ns": "1781506898001000001",
    "pairs": [
        {
            "seller": "TRADER01",
            "buyer": "TRADER02",
            "symbol": "BBB",
            "trades": 1,
            "volume": 500,
            "value": {"ticks": 12600000, "money": "1260.0000", "reason": None},
            "seller_share": 0.7142857142857143,
            "buyer_share": 0.14285714285714285,
        },
        {
            "seller": "TRADER01",
            "buyer": "TRADER03",
            "symbol": "BBB",
            "trades": 1,
            "volume": 200,
            "value": {"ticks": 5060000, "money": "506.0000", "reason": None},
            "seller_share": 0.2857142857142857,
            "buyer_share": 0.2857142857142857,
        },
    ],
    "gateways": [
        {
            "gateway": "TRADER01",
            "symbol": "BBB",
            "bought": 1700,
            "sold": 700,
            "maker": 700,
            "taker": 700,
            "auction": 1000,
            "volume_share": 0.2033898305084746,
        },
        {
            "gateway": "TRADER02",
            "symbol": "BBB",
            "bought": 3500,
            "sold": 500,
            "maker": 500,
            "taker": 3500,
            "auction": 0,
            "volume_share": 0.3389830508474576,
        },
    ],
    "buckets": [
        {
            "symbol": "BBB",
            "from_ns": "1781506800001000000",
            "to_ns": "1781506860001000000",
            "pairs": [
                {"seller": "TRADER01", "buyer": "TRADER02", "trades": 1, "volume": 500},
                {"seller": "TRADER01", "buyer": "TRADER03", "trades": 1, "volume": 200},
                {"seller": "TRADER02", "buyer": "TRADER03", "trades": 1, "volume": 500},
                {
                    "seller": "TRADER03",
                    "buyer": "TRADER01",
                    "trades": 3,
                    "volume": 1700,
                },
                {
                    "seller": "TRADER03",
                    "buyer": "TRADER02",
                    "trades": 3,
                    "volume": 3000,
                },
            ],
        }
    ],
    "metrics_version": 1,
    "metrics": {
        "flow_volume": {
            "label": "Flow",
            "unit": "shares of the symbol",
            "definition": "Shares the seller sold to the buyer in the "
            "symbol, once per execution (a self-trade "
            "once, from a gateway to itself).",
            "formula": "sum(quantity) per (seller, buyer, symbol)",
            "denominator": None,
            "policy": None,
        },
        "flow_share": {
            "label": "Pair share",
            "unit": "share",
            "definition": "A pair's volume over all its seller sold "
            "(seller_share), and over all its buyer "
            "bought (buyer_share), in the symbol and "
            "window.",
            "formula": "pair volume / side's volume",
            "denominator": "the seller's or the buyer's volume in the " "symbol",
            "policy": None,
        },
        "roles": {
            "label": "Role",
            "unit": "shares of the symbol",
            "definition": "A gateway's executed shares in the symbol as "
            "maker (its resting order was hit), taker (it was "
            "the aggressor) or in an auction uncross (no "
            "aggressor); volume_share is its bought plus sold "
            "over twice the symbol's volume (each share has "
            "two sides).",
            "formula": "sum(quantity) per side and role",
            "denominator": "twice the symbol's volume",
            "policy": None,
        },
    },
    "reproduce": {
        "api": {
            "method": "GET",
            "url": "/api/v1/audit/flows?snapshot_id=s-3f1c9a07be52d4e6a810&symbol=BBB&bucket=1m",
        },
        "cli": None,
        "cli_reason": "No command line computes this view",
    },
}
AUDIT_FRAMES: dict[str, Any] = {
    "snapshot_id": "s-3f1c9a07be52d4e6a810",
    "generation": 1,
    "kind": "flow_ring",
    "symbol": "AAA",
    "source": "recorded",
    "from_ns": "1781506800001000000",
    "to_ns": "1781506897001000001",
    "budget": 2000,
    "bucketed": False,
    "frames": [
        {
            "seq": 0,
            "event": "trade",
            "key": "000000000000|0|00000000000000000060|2026-06-15T07:00:12.001000+00:00|000000000059",
            "t_ns": "1781506812001000000",
            "seller": "TRADER02",
            "buyer": "TRADER01",
            "qty": 60,
            "price": {"ticks": 10000, "money": "100.00"},
            "net": {"TRADER01": 60, "TRADER02": -60},
            "pairs": [
                {"seller": "TRADER02", "buyer": "TRADER01", "trades": 1, "volume": 60}
            ],
        },
        {
            "seq": 3,
            "event": "gap",
            "from_ns": "1781506829001000000",
            "to_ns": "1781506830001000000",
            "freeze": True,
            "detail": "engine eseq 165->168 - 2 message(s) missing",
        },
    ],
    "skipped": [
        {
            "from_ns": "1781506812001000000",
            "to_ns": "1781506821001000000",
            "duration_ns": "9000000000",
        }
    ],
    "skipped_ns": "84000000000",
    "context": {},
    "reproduce": {
        "api": {
            "method": "GET",
            "url": "/api/v1/audit/frames?snapshot_id=s-3f1c9a07be52d4e6a810&kind=flow_ring&symbol=AAA",
        },
        "cli": None,
        "cli_reason": "No command line computes this view",
    },
}

AUDIT_CONTEXT: dict[str, Any] = {
    "snapshot_id": "s-3f1c9a07be52d4e6a810",
    "generation": 1,
    "kind": "news",
    "provenance": {
        "source": "market_sim_news.db",
        "sha256": "b63fdb03bed2da1432aa80e55da46a0b27e4f5a98314efff5e12aee9820c2707",
        "clock": "simulator",
        "evidence": False,
        "offset": {
            "measured": False,
            "offset_ns": None,
            "uncertainty_ns": None,
            "reason": "NO_CO_OBSERVED_EVENTS",
            "detail": "no record is observed on both the simulator's "
            "and the engine's clock (pm-market-sim publishes "
            "on its own socket, which pm-audit does not "
            "record)",
        },
    },
    "window": "5s",
    "news": [
        {
            "id": "N-AAA-1",
            "ts_ns": "1781506817250000000",
            "engine_ts_ns": None,
            "scope": "SYMBOL",
            "targets": ["AAA"],
            "kind": "MNA",
            "status": "RUMOUR",
            "headline": "AAA in bid talks",
            "sentiment": 0.6,
            "credibility": 0.5,
            "related_id": "",
            "resolution": "CONFIRMED",
            "pre_publication": {"available": False, "reason": "CLOCK_OFFSET_UNKNOWN"},
        },
        {
            "id": "N-AAA-2",
            "ts_ns": "1781506834250000000",
            "engine_ts_ns": None,
            "scope": "SYMBOL",
            "targets": ["AAA"],
            "kind": "MNA",
            "status": "CONFIRMED",
            "headline": "AAA bid confirmed",
            "sentiment": 0.8,
            "related_id": "N-AAA-1",
            "resolution": None,
            "pre_publication": {"available": False, "reason": "CLOCK_OFFSET_UNKNOWN"},
        },
    ],
    "value_jumps": [],
    "reproduce": {
        "api": {
            "method": "GET",
            "url": "/api/v1/audit/context?snapshot_id=s-3f1c9a07be52d4e6a810&kind=news&symbol=AAA&window=5s",
        },
        "cli": None,
        "cli_reason": "No command line computes this view",
    },
}

AUDIT_QUALITY: dict[str, Any] = {
    "snapshot_id": "s-3f1c9a07be52d4e6a810",
    "symbol": "AAA",
    "generation": 1,
    "clock": "receipt",
    "tick_decimals": 2,
    "from_ns": "1781506800001000000",
    "to_ns": "1781506897001000001",
    "coverage": {
        "window_ns": "97000000001",
        "eligible_ns": "47000000000",
        "excluded": {
            "gap_ns": "1000000000",
            "halt_ns": "31000000000",
            "unobserved_ns": "9000000001",
            "other_phase_ns": "8000000000",
            "one_sided_ns": "1000000000",
        },
    },
    "quoted_spread": {
        "ticks": 22.4468085106383,
        "money": "0.22446809",
        "weighting": "time",
        "reason": None,
    },
    "depth": {
        "within_ticks": 5,
        "bid": 126.59574468085107,
        "ask": 157.4468085106383,
        "weighting": "time",
    },
    "presence": {
        "two_sided_ns": "47000000000",
        "one_sided_ns": "1000000000",
        "two_sided_share": 0.9791666666666666,
    },
    "phases": [
        {
            "phase": "CLOSED",
            "observed_ns": "1000000000",
            "two_sided_ns": "0",
            "quoted_spread": None,
        },
        {
            "phase": "CLOSING_AUCTION",
            "observed_ns": "2000000000",
            "two_sided_ns": "2000000000",
            "quoted_spread": {"ticks": 0.0, "money": "0"},
        },
        {
            "phase": "CONTINUOUS",
            "observed_ns": "48000000000",
            "two_sided_ns": "47000000000",
            "quoted_spread": {"ticks": 22.4468085106383, "money": "0.22446809"},
        },
        {
            "phase": "OPENING_AUCTION",
            "observed_ns": "5000000000",
            "two_sided_ns": "4000000000",
            "quoted_spread": {"ticks": 0.0, "money": "0"},
        },
    ],
    "trades": {
        "total": 8,
        "auction_prints": 4,
        "outside_continuous": 0,
        "no_mid_before": 0,
        "benchmarked": 4,
    },
    "effective_spread": {
        "share_weighted": {"ticks": 21.666666666666668, "money": "0.21666667"},
        "trade_weighted": {"ticks": 25.0, "money": "0.25"},
        "n": 4,
    },
    "horizons": [
        {
            "horizon": "1s",
            "horizon_ns": "1000000000",
            "n": 4,
            "price_impact": {
                "share_weighted": {"ticks": 4.166666666666667, "money": "0.04166667"},
                "trade_weighted": {"ticks": 3.75, "money": "0.0375"},
            },
            "realized_spread": {
                "share_weighted": {"ticks": 17.5, "money": "0.175"},
                "trade_weighted": {"ticks": 21.25, "money": "0.2125"},
            },
            "excluded": {"no_mid_after": 0, "not_covered": 0},
        },
        {
            "horizon": "5s",
            "horizon_ns": "5000000000",
            "n": 4,
            "price_impact": {
                "share_weighted": {"ticks": 4.166666666666667, "money": "0.04166667"},
                "trade_weighted": {"ticks": 3.75, "money": "0.0375"},
            },
            "realized_spread": {
                "share_weighted": {"ticks": 17.5, "money": "0.175"},
                "trade_weighted": {"ticks": 21.25, "money": "0.2125"},
            },
            "excluded": {"no_mid_after": 0, "not_covered": 0},
        },
    ],
    "metrics_version": 1,
    "metrics": {
        "quoted_spread": {
            "label": "Quoted spread",
            "unit": "the symbol's price unit",
            "definition": "Best ask minus best bid, weighted by the "
            "time each recorded book observation was "
            "valid, over eligible time: continuous "
            "trading, two-sided, outside gaps and "
            "halts. Never averaged per event.",
            "formula": "sum((ask - bid) * valid time) / eligible " "time",
            "denominator": "eligible time",
            "policy": None,
        },
        "depth": {
            "label": "Depth",
            "unit": "shares",
            "definition": "Displayed shares within N ticks of the best "
            "price on each side, weighted by time over "
            "eligible time.",
            "formula": "sum(shares within N ticks * valid time) / eligible " "time",
            "denominator": "eligible time",
            "policy": None,
        },
        "presence": {
            "label": "Two-sided presence",
            "unit": "share",
            "definition": "The two-sided share of the observed "
            "continuous time outside gaps and halts.",
            "formula": "two-sided time / (two-sided + one-sided time)",
            "denominator": "observed continuous time",
            "policy": None,
        },
        "effective_spread": {
            "label": "Effective spread",
            "unit": "the symbol's price unit",
            "definition": "Per share, from the taker's side: 2 * "
            "side_sign * (price - mid(t-)), "
            "mid(t-) the last eligible observation "
            "that began strictly before the trade. "
            "Auction prints and trades with no "
            "eligible mid are excluded and "
            "counted.",
            "formula": "2 * side_sign * (price - mid(t-))",
            "denominator": "benchmarked continuous trades "
            "(share- and trade-weighted)",
            "policy": None,
        },
        "price_impact": {
            "label": "Price impact",
            "unit": "the symbol's price unit",
            "definition": "Per share, from the taker's side, at a "
            "declared horizon: 2 * side_sign * (mid(t "
            "+ horizon) - mid(t-)).",
            "formula": "2 * side_sign * (mid(t + h) - mid(t-))",
            "denominator": "trades with an eligible mid at both ends",
            "policy": None,
        },
        "realized_spread": {
            "label": "Realized spread",
            "unit": "the symbol's price unit",
            "definition": "Effective spread less price impact: 2 "
            "* side_sign * (price - mid(t + "
            "horizon)).",
            "formula": "2 * side_sign * (price - mid(t + h))",
            "denominator": "trades with an eligible mid at both " "ends",
            "policy": None,
        },
    },
    "reproduce": {
        "api": {
            "method": "GET",
            "url": "/api/v1/audit/market/AAA/quality?snapshot_id=s-3f1c9a07be52d4e6a810&horizons=1s%2C5s&depth=5",
        },
        "cli": None,
        "cli_reason": "No command line computes this view",
    },
}

AUDIT_SUMMARY: dict[str, Any] = {
    "snapshot_id": "s-3f1c9a07be52d4e6a810",
    "generation": 1,
    "scope": {
        "records": 387,
        "runs": 1,
        "first_ts": "2026-06-15T07:00:00.001+00:00",
        "last_ts": "2026-06-15T07:01:37.001+00:00",
        "gateways": ["MM01", "OPS01", "TRADER01", "TRADER02", "TRADER03"],
        "symbols": ["AAA", "BBB"],
    },
    "activity": {
        "executions": 17,
        "duplicate_trades": 0,
        "orders_admitted": 36,
        "quote_legs": 10,
        "owner_cancels": 8,
        "system_cancels": {
            "CIRCUIT_BREAKER_HALT": 1,
            "INSUFFICIENT_LIQUIDITY": 1,
            "QUOTE_REPLACED": 6,
            "SELF_MATCH_PREVENTED": 1,
        },
        "commands": {
            TOPIC_ORDER_AMEND: 2,
            TOPIC_ORDER_CANCEL: 8,
            TOPIC_ORDER_NEW: 36,
            TOPIC_QUOTE_NEW: 5,
            TOPIC_SYMBOL_HALT: 1,
            TOPIC_SYMBOL_RESUME: 1,
            TOPIC_GATEWAY_CONNECT: 5,
        },
    },
    "findings": {
        "evidence": {"available": True, "reason": None, "count": 0},
        "consistency": {"available": True, "reason": None, "count": 1},
        "operations": {"available": True, "reason": None, "count": 0},
        "behaviour": {
            "available": False,
            "reason": "NO_SCAN",
            "count": None,
            "detail": "no `scan` job has succeeded for this snapshot",
        },
    },
    "evidence": {
        "gaps": 0,
        "manifest": "absent",
        "unavailable": {"sim_context": "NOT_ATTACHED", "forensics": "NOT_ATTACHED"},
    },
    "metrics_version": 1,
    "metrics": {
        "executions": {
            "label": "Executions",
            "unit": "executions",
            "definition": "Venue executions: one per trade.executed "
            "identity within its run, whatever fills and "
            "drop copies say; a repeated identity is a "
            "duplicate, not counted. For a gateway, "
            "those it was buyer or seller in (a "
            "self-trade once).",
            "formula": "count(distinct (run, trade id))",
            "denominator": None,
            "policy": None,
        },
        "orders_admitted": {
            "label": "Admitted orders",
            "unit": "orders",
            "definition": "Orders the engine admitted to the book "
            "(their lifelines); quote legs counted "
            "apart.",
            "formula": "count(admitted orders)",
            "denominator": None,
            "policy": None,
        },
        "quote_legs": {
            "label": "Quote legs",
            "unit": "legs",
            "definition": "Legs of two-sided quotes the engine "
            "admitted; a quote update is not an order.",
            "formula": "count(admitted quote legs)",
            "denominator": None,
            "policy": None,
        },
        "owner_cancels": {
            "label": "Owner cancellations",
            "unit": "orders",
            "definition": "Admitted orders and legs that ended by "
            "their own gateway's cancel (an order, "
            "quote or OCO cancel). Not cancel "
            "requests.",
            "formula": "count(end = cancel.owner)",
            "denominator": None,
            "policy": None,
        },
        "system_cancels": {
            "label": "System cancellations",
            "unit": "orders",
            "definition": "Admitted orders and legs the engine "
            "cancelled, per its reason (a quote "
            "replacement, a halt, self-match "
            "prevention, insufficient liquidity, "
            "...).",
            "formula": "count(end = cancel.system) per " "cancel_reason",
            "denominator": None,
            "policy": None,
        },
        "commands": {
            "label": "Commands",
            "unit": "commands",
            "definition": "Commands the gateway submitted, per family "
            "(the engine's command topics), accepted or "
            "not.",
            "formula": "count per command family",
            "denominator": None,
            "policy": None,
        },
    },
    "reproduce": {
        "api": {
            "method": "GET",
            "url": "/api/v1/audit/summary?snapshot_id=s-3f1c9a07be52d4e6a810",
        },
        "cli": None,
        "cli_reason": "pm-audit-cli stats and gateways summarise the trail by "
        "other counting rules; no command line gives these "
        "metrics",
    },
}
AUDIT_PARTICIPANTS: dict[str, Any] = {
    "count": 2,
    "snapshot_id": "s-3f1c9a07be52d4e6a810",
    "generation": 1,
    "participants": [
        {
            "gateway": "OPS01",
            "commands": {
                TOPIC_SYMBOL_HALT: 1,
                TOPIC_SYMBOL_RESUME: 1,
                TOPIC_GATEWAY_CONNECT: 1,
            },
            "executions": 0,
            "orders_admitted": 0,
            "quote_legs": 0,
            "owner_cancels": 0,
            "system_cancels": {},
            "open": 0,
            "cancelled_order_rate": {
                "value": None,
                "numerator": 0,
                "denominator": 0,
                "reason": "no admitted order",
                "censored": 0,
            },
            "message_to_trade": {
                "value": None,
                "numerator": 0,
                "denominator": 0,
                "reason": "no execution involving the gateway",
            },
            "lifetime": {"median_ns": None, "n": 0, "censored": 0},
            "symbols": [],
            "outcomes": {
                "submitted": 0,
                "rejected": 0,
                "reject_reasons": {},
                "admitted": 0,
                "ends": [
                    {
                        "end": "filled",
                        "reason": None,
                        "orders": 0,
                        "partially_filled": 0,
                    },
                    {
                        "end": "cancel.owner",
                        "reason": None,
                        "orders": 0,
                        "partially_filled": 0,
                    },
                    {
                        "end": "expired",
                        "reason": None,
                        "orders": 0,
                        "partially_filled": 0,
                    },
                    {"end": "open", "reason": None, "orders": 0, "partially_filled": 0},
                ],
            },
        },
        {
            "gateway": "TRADER02",
            "commands": {
                TOPIC_ORDER_CANCEL: 3,
                TOPIC_ORDER_NEW: 13,
                TOPIC_GATEWAY_CONNECT: 1,
            },
            "executions": 10,
            "orders_admitted": 13,
            "quote_legs": 0,
            "owner_cancels": 3,
            "system_cancels": {"INSUFFICIENT_LIQUIDITY": 1},
            "open": 0,
            "cancelled_order_rate": {
                "value": 0.23076923076923078,
                "numerator": 3,
                "denominator": 13,
                "reason": None,
                "censored": 0,
            },
            "message_to_trade": {
                "value": 1.6,
                "numerator": 16,
                "denominator": 10,
                "reason": None,
            },
            "lifetime": {"median_ns": "1000000000", "n": 13, "censored": 0},
            "symbols": ["AAA", "BBB"],
            "outcomes": {
                "submitted": 13,
                "rejected": 0,
                "reject_reasons": {},
                "admitted": 13,
                "ends": [
                    {
                        "end": "filled",
                        "reason": None,
                        "orders": 9,
                        "partially_filled": 0,
                    },
                    {
                        "end": "cancel.owner",
                        "reason": None,
                        "orders": 3,
                        "partially_filled": 0,
                    },
                    {
                        "end": "cancel.system",
                        "reason": "INSUFFICIENT_LIQUIDITY",
                        "orders": 1,
                        "partially_filled": 1,
                    },
                    {
                        "end": "expired",
                        "reason": None,
                        "orders": 0,
                        "partially_filled": 0,
                    },
                    {"end": "open", "reason": None, "orders": 0, "partially_filled": 0},
                ],
            },
        },
    ],
    "metrics_version": 1,
    "metrics": {
        "commands": {
            "label": "Commands",
            "unit": "commands",
            "definition": "Commands the gateway submitted, per family "
            "(the engine's command topics), accepted or "
            "not.",
            "formula": "count per command family",
            "denominator": None,
            "policy": None,
        },
        "executions": {
            "label": "Executions",
            "unit": "executions",
            "definition": "Venue executions: one per trade.executed "
            "identity within its run, whatever fills and "
            "drop copies say; a repeated identity is a "
            "duplicate, not counted. For a gateway, "
            "those it was buyer or seller in (a "
            "self-trade once).",
            "formula": "count(distinct (run, trade id))",
            "denominator": None,
            "policy": None,
        },
        "orders_admitted": {
            "label": "Admitted orders",
            "unit": "orders",
            "definition": "Orders the engine admitted to the book "
            "(their lifelines); quote legs counted "
            "apart.",
            "formula": "count(admitted orders)",
            "denominator": None,
            "policy": None,
        },
        "quote_legs": {
            "label": "Quote legs",
            "unit": "legs",
            "definition": "Legs of two-sided quotes the engine "
            "admitted; a quote update is not an order.",
            "formula": "count(admitted quote legs)",
            "denominator": None,
            "policy": None,
        },
        "owner_cancels": {
            "label": "Owner cancellations",
            "unit": "orders",
            "definition": "Admitted orders and legs that ended by "
            "their own gateway's cancel (an order, "
            "quote or OCO cancel). Not cancel "
            "requests.",
            "formula": "count(end = cancel.owner)",
            "denominator": None,
            "policy": None,
        },
        "system_cancels": {
            "label": "System cancellations",
            "unit": "orders",
            "definition": "Admitted orders and legs the engine "
            "cancelled, per its reason (a quote "
            "replacement, a halt, self-match "
            "prevention, insufficient liquidity, "
            "...).",
            "formula": "count(end = cancel.system) per " "cancel_reason",
            "denominator": None,
            "policy": None,
        },
        "cancelled_order_rate": {
            "label": "Cancelled-order rate",
            "unit": "share",
            "definition": "Owner cancellations over the "
            "entry cohort: every order and leg "
            "admitted in the snapshot. Orders "
            "still open at its end are "
            "censored, shown, and stay in the "
            "cohort.",
            "formula": "owner_cancels / (orders_admitted + " "quote_legs)",
            "denominator": "orders and legs admitted in the " "snapshot",
            "policy": None,
        },
        "message_to_trade": {
            "label": "Message-to-trade ratio",
            "unit": "messages per execution",
            "definition": "Counted commands (order entry, "
            "amendment, cancel, OCO, combo, quote, "
            "quote cancel) over the executions the "
            "gateway took part in. With no "
            "execution the ratio is undefined: "
            "null, with its numerator.",
            "formula": "counted commands / executions",
            "denominator": "executions involving the gateway",
            "policy": None,
        },
        "lifetime": {
            "label": "Order lifetime",
            "unit": "ns",
            "definition": "Admission to the order's end on the receipt "
            "clock. Orders still open are right-censored: "
            "counted, and left out of the median.",
            "formula": "median(end - admission) over ended orders",
            "denominator": "ended orders (n); censored apart",
            "policy": None,
        },
    },
    "reproduce": {
        "api": {
            "method": "GET",
            "url": "/api/v1/audit/participants?snapshot_id=s-3f1c9a07be52d4e6a810",
        },
        "cli": None,
        "cli_reason": "pm-audit-cli stats and gateways summarise the trail by "
        "other counting rules; no command line gives these "
        "metrics",
    },
}
AUDIT_PARTICIPANT: dict[str, Any] = {
    "snapshot_id": "s-3f1c9a07be52d4e6a810",
    "generation": 1,
    "participant": {
        "gateway": "TRADER01",
        "commands": {
            TOPIC_ORDER_AMEND: 2,
            TOPIC_ORDER_CANCEL: 1,
            TOPIC_ORDER_NEW: 10,
            TOPIC_GATEWAY_CONNECT: 1,
        },
        "executions": 9,
        "orders_admitted": 10,
        "quote_legs": 0,
        "owner_cancels": 1,
        "system_cancels": {"SELF_MATCH_PREVENTED": 1},
        "open": 1,
        "cancelled_order_rate": {
            "value": 0.1,
            "numerator": 1,
            "denominator": 10,
            "reason": None,
            "censored": 1,
        },
        "message_to_trade": {
            "value": 1.4444444444444444,
            "numerator": 13,
            "denominator": 9,
            "reason": None,
        },
        "lifetime": {"median_ns": "1000000000", "n": 9, "censored": 1},
        "symbols": ["AAA", "BBB"],
        "outcomes": {
            "submitted": 13,
            "rejected": 0,
            "reject_reasons": {},
            "admitted": 13,
            "ends": [
                {"end": "filled", "reason": None, "orders": 9, "partially_filled": 0},
                {
                    "end": "cancel.owner",
                    "reason": None,
                    "orders": 3,
                    "partially_filled": 0,
                },
                {
                    "end": "cancel.system",
                    "reason": "INSUFFICIENT_LIQUIDITY",
                    "orders": 1,
                    "partially_filled": 1,
                },
                {"end": "expired", "reason": None, "orders": 0, "partially_filled": 0},
                {"end": "open", "reason": None, "orders": 0, "partially_filled": 0},
            ],
        },
    },
    "symbols": [
        {
            "symbol": "BBB",
            "tick_decimals": 4,
            "orders": 6,
            "bought_qty": 1700,
            "sold_qty": 700,
            "bought_value": {"ticks": 42660000, "money": "4266.0000", "reason": None},
            "sold_value": {"ticks": 17660000, "money": "1766.0000", "reason": None},
            "admitted_qty": 2500,
            "executed_qty": 2400,
            "fill_ratio": {
                "value": 0.96,
                "numerator": 2400,
                "denominator": 2500,
                "reason": None,
                "policy": "max_quantity@1",
            },
        }
    ],
    "metrics_version": 1,
    "metrics": {
        "commands": {
            "label": "Commands",
            "unit": "commands",
            "definition": "Commands the gateway submitted, per family "
            "(the engine's command topics), accepted or "
            "not.",
            "formula": "count per command family",
            "denominator": None,
            "policy": None,
        },
        "executions": {
            "label": "Executions",
            "unit": "executions",
            "definition": "Venue executions: one per trade.executed "
            "identity within its run, whatever fills and "
            "drop copies say; a repeated identity is a "
            "duplicate, not counted. For a gateway, "
            "those it was buyer or seller in (a "
            "self-trade once).",
            "formula": "count(distinct (run, trade id))",
            "denominator": None,
            "policy": None,
        },
        "orders_admitted": {
            "label": "Admitted orders",
            "unit": "orders",
            "definition": "Orders the engine admitted to the book "
            "(their lifelines); quote legs counted "
            "apart.",
            "formula": "count(admitted orders)",
            "denominator": None,
            "policy": None,
        },
        "quote_legs": {
            "label": "Quote legs",
            "unit": "legs",
            "definition": "Legs of two-sided quotes the engine "
            "admitted; a quote update is not an order.",
            "formula": "count(admitted quote legs)",
            "denominator": None,
            "policy": None,
        },
        "owner_cancels": {
            "label": "Owner cancellations",
            "unit": "orders",
            "definition": "Admitted orders and legs that ended by "
            "their own gateway's cancel (an order, "
            "quote or OCO cancel). Not cancel "
            "requests.",
            "formula": "count(end = cancel.owner)",
            "denominator": None,
            "policy": None,
        },
        "system_cancels": {
            "label": "System cancellations",
            "unit": "orders",
            "definition": "Admitted orders and legs the engine "
            "cancelled, per its reason (a quote "
            "replacement, a halt, self-match "
            "prevention, insufficient liquidity, "
            "...).",
            "formula": "count(end = cancel.system) per " "cancel_reason",
            "denominator": None,
            "policy": None,
        },
        "cancelled_order_rate": {
            "label": "Cancelled-order rate",
            "unit": "share",
            "definition": "Owner cancellations over the "
            "entry cohort: every order and leg "
            "admitted in the snapshot. Orders "
            "still open at its end are "
            "censored, shown, and stay in the "
            "cohort.",
            "formula": "owner_cancels / (orders_admitted + " "quote_legs)",
            "denominator": "orders and legs admitted in the " "snapshot",
            "policy": None,
        },
        "message_to_trade": {
            "label": "Message-to-trade ratio",
            "unit": "messages per execution",
            "definition": "Counted commands (order entry, "
            "amendment, cancel, OCO, combo, quote, "
            "quote cancel) over the executions the "
            "gateway took part in. With no "
            "execution the ratio is undefined: "
            "null, with its numerator.",
            "formula": "counted commands / executions",
            "denominator": "executions involving the gateway",
            "policy": None,
        },
        "lifetime": {
            "label": "Order lifetime",
            "unit": "ns",
            "definition": "Admission to the order's end on the receipt "
            "clock. Orders still open are right-censored: "
            "counted, and left out of the median.",
            "formula": "median(end - admission) over ended orders",
            "denominator": "ended orders (n); censored apart",
            "policy": None,
        },
        "volume": {
            "label": "Volume",
            "unit": "shares of the symbol",
            "definition": "Shares executed in the symbol, once per "
            "execution. Never summed across symbols.",
            "formula": "sum(quantity)",
            "denominator": None,
            "policy": None,
        },
        "value": {
            "label": "Traded value",
            "unit": "the symbol's price unit",
            "definition": "Price times quantity per execution, in integer "
            "ticks, and in money only at the symbol's "
            "recorded tick scale (null, NO_TICK_SCALE, "
            "without one).",
            "formula": "sum(price_ticks * quantity) / 10^tick_decimals",
            "denominator": None,
            "policy": None,
        },
        "fill_ratio": {
            "label": "Fill ratio",
            "unit": "share",
            "definition": "Shares executed over shares admitted, per "
            "symbol, under the amendment policy: an "
            "order's admitted shares are the largest "
            "quantity it carried.",
            "formula": "executed shares / admitted shares",
            "denominator": "admitted shares (max_quantity@1)",
            "policy": "max_quantity@1",
        },
    },
    "reproduce": {
        "api": {
            "method": "GET",
            "url": "/api/v1/audit/participants/TRADER01?snapshot_id=s-3f1c9a07be52d4e6a810",
        },
        "cli": None,
        "cli_reason": "pm-audit-cli stats and gateways summarise the trail by "
        "other counting rules; no command line gives these "
        "metrics",
    },
}
AUDIT_SYMBOLS: dict[str, Any] = {
    "count": 2,
    "snapshot_id": "s-3f1c9a07be52d4e6a810",
    "generation": 1,
    "symbols": [
        {
            "symbol": "AAA",
            "tick_decimals": 2,
            "executions": 8,
            "volume": 430,
            "value": {"ticks": 4298050, "money": "42980.50", "reason": None},
            "low": {"ticks": 9985, "money": "99.85"},
            "high": {"ticks": 10010, "money": "100.10"},
            "first": {"ticks": 10000, "money": "100.00"},
            "last": {"ticks": 10010, "money": "100.10"},
            "orders_admitted": 19,
            "quote_legs": 10,
            "owner_cancels": 7,
            "system_cancels": {
                "CIRCUIT_BREAKER_HALT": 1,
                "QUOTE_REPLACED": 6,
                "SELF_MATCH_PREVENTED": 1,
            },
            "gateways": ["MM01", "TRADER01", "TRADER02", "TRADER03"],
        },
        {
            "symbol": "BBB",
            "tick_decimals": 4,
            "executions": 9,
            "volume": 5900,
            "value": {"ticks": 148220000, "money": "14822.0000", "reason": None},
            "low": {"ticks": 25000, "money": "2.5000"},
            "high": {"ticks": 25300, "money": "2.5300"},
            "first": {"ticks": 25000, "money": "2.5000"},
            "last": {"ticks": 25300, "money": "2.5300"},
            "orders_admitted": 17,
            "quote_legs": 0,
            "owner_cancels": 1,
            "system_cancels": {"INSUFFICIENT_LIQUIDITY": 1},
            "gateways": ["TRADER01", "TRADER02", "TRADER03"],
        },
    ],
    "metrics_version": 1,
    "metrics": {
        "executions": {
            "label": "Executions",
            "unit": "executions",
            "definition": "Venue executions: one per trade.executed "
            "identity within its run, whatever fills and "
            "drop copies say; a repeated identity is a "
            "duplicate, not counted. For a gateway, "
            "those it was buyer or seller in (a "
            "self-trade once).",
            "formula": "count(distinct (run, trade id))",
            "denominator": None,
            "policy": None,
        },
        "volume": {
            "label": "Volume",
            "unit": "shares of the symbol",
            "definition": "Shares executed in the symbol, once per "
            "execution. Never summed across symbols.",
            "formula": "sum(quantity)",
            "denominator": None,
            "policy": None,
        },
        "value": {
            "label": "Traded value",
            "unit": "the symbol's price unit",
            "definition": "Price times quantity per execution, in integer "
            "ticks, and in money only at the symbol's "
            "recorded tick scale (null, NO_TICK_SCALE, "
            "without one).",
            "formula": "sum(price_ticks * quantity) / 10^tick_decimals",
            "denominator": None,
            "policy": None,
        },
        "price_range": {
            "label": "Price range",
            "unit": "the symbol's price unit",
            "definition": "The lowest, highest, first and last "
            "execution price, in ticks and at the "
            "recorded scale.",
            "formula": "min, max, first, last of price_ticks",
            "denominator": None,
            "policy": None,
        },
        "orders_admitted": {
            "label": "Admitted orders",
            "unit": "orders",
            "definition": "Orders the engine admitted to the book "
            "(their lifelines); quote legs counted "
            "apart.",
            "formula": "count(admitted orders)",
            "denominator": None,
            "policy": None,
        },
        "quote_legs": {
            "label": "Quote legs",
            "unit": "legs",
            "definition": "Legs of two-sided quotes the engine "
            "admitted; a quote update is not an order.",
            "formula": "count(admitted quote legs)",
            "denominator": None,
            "policy": None,
        },
        "owner_cancels": {
            "label": "Owner cancellations",
            "unit": "orders",
            "definition": "Admitted orders and legs that ended by "
            "their own gateway's cancel (an order, "
            "quote or OCO cancel). Not cancel "
            "requests.",
            "formula": "count(end = cancel.owner)",
            "denominator": None,
            "policy": None,
        },
        "system_cancels": {
            "label": "System cancellations",
            "unit": "orders",
            "definition": "Admitted orders and legs the engine "
            "cancelled, per its reason (a quote "
            "replacement, a halt, self-match "
            "prevention, insufficient liquidity, "
            "...).",
            "formula": "count(end = cancel.system) per " "cancel_reason",
            "denominator": None,
            "policy": None,
        },
    },
    "reproduce": {
        "api": {
            "method": "GET",
            "url": "/api/v1/audit/symbols?snapshot_id=s-3f1c9a07be52d4e6a810",
        },
        "cli": None,
        "cli_reason": "pm-audit-cli stats and gateways summarise the trail by "
        "other counting rules; no command line gives these "
        "metrics",
    },
}

AUDIT_FINDING_CARD: dict[str, Any] = {
    # dict(...): a "code" key in a literal reads as an API error code.
    "finding": dict(
        origin="replay",
        code="TERMINAL_MISSING",
        severity="info",
        lane="consistency",
        episode=94,
        receipt_ts="2026-06-15T07:00:26.001+00:00",
        detail="order 2ccfbbcca681dad1a61672df6b95ba1e is still open at the end of this window",
        source={"file": "audit.log", "line": 149},
        episode_kind="order",
        anchor="2ccfbbcca681dad1a61672df6b95ba1e",
        pos=3,
        symbol="AAA",
        gateway="TRADER03",
        recurrence=2,
    ),
    "snapshot_id": "s-3f1c9a07be52d4e6a810",
    "generation": 1,
    "card": {
        "claim": "An order is still open when the window ends.",
        "not_established": "Any fault: an order resting at the end of the records is "
        "normal (a GTC order, or the window ending first).",
        "counter_explanations": [
            "The snapshot has 1 engine-wide sequence gap: a "
            "message this finding misses may be inside one "
            "(Integrity & Coverage)",
            "The snapshot or window ends (or begins) "
            "mid-lifecycle: what would have completed it is "
            "outside the recorded window, not missing from the "
            "engine",
            "A good-till-cancelled order that legitimately " "outlives the session",
        ],
        "rule": dict(
            detection="strict=0 clock_skew=0.1",
            rules_version=5,
            version="0.84.2",
            code="TERMINAL_MISSING",
            lane="consistency",
            severity="info",
            measured="order 2ccfbbcca681dad1a61672df6b95ba1e is still open at the end of this window",
            check=None,
        ),
    },
    "episode": {
        "id": 94,
        "kind": "order",
        "anchor": "2ccfbbcca681dad1a61672df6b95ba1e",
        "actor": "TRADER03",
        "symbol": "AAA",
        "run": 0,
        "opened": "2026-06-15T07:00:26.001000+00:00",
        "closed": None,
        "opened_ns": "1781506826001000000",
        "closed_ns": None,
        "outcome": "OPEN",
        "summary": "order 2ccfbbcca681dad1a61672df6b… was still open at the end "
        "of the window",
        "correlation_id": "01M8GNEG2KZAR00E38D0SAKWYB",
        "findings": 1,
        "worst": "info",
        "weakest_link": "RECORDED",
        "unknown": ["UNKNOWN_ENUM"],
        "side": "BUY",
        "type": "LIMIT",
        "end": "open",
        "lifetime_ns": None,
        "phase": "CONTINUOUS",
        "start_censored": False,
        "end_censored": True,
    },
    "sources": [{"file": "audit.log", "line": 149}],
    "reproduce": {
        "api": {
            "method": "GET",
            "url": "/api/v1/audit/findings/3?snapshot_id=s-3f1c9a07be52d4e6a810&generation=1",
        },
        "cli": None,
        "cli_reason": "pm-audit-replay episodes and story narrate these, but "
        "select by other rules; no command line gives this page",
    },
}

AUDIT_EPISODES: dict[str, Any] = {
    "count": 1,
    "has_more": True,
    "next_cursor": "WyJzLWYyYzAyYmQzMzdlZDM2NTYwNDk0IiwgImJkOGRlOTE5OWU1NnxOb25lfE5vbmUiLCAyNiwgMV0",
    "snapshot_id": "s-3f1c9a07be52d4e6a810",
    "generation": 1,
    "filter": {
        "text": "gateway:TRADER01 kind:order",
        "clauses": [
            {
                "field": "gateway",
                "op": ":",
                "values": ["TRADER01"],
                "text": "gateway:TRADER01",
            },
            {"field": "kind", "op": ":", "values": ["order"], "text": "kind:order"},
        ],
    },
    "total": {"value": 10, "qualifier": "exact"},
    "window": {"from_ns": None, "to_ns": None},
    "raw": {"q": "gateway:TRADER01", "dropped": ["kind:order"]},
    "episodes": [
        {
            "id": 18,
            "kind": "order",
            "anchor": "5e7e51cc806c3d91879545bb52629087",
            "actor": "TRADER01",
            "symbol": "AAA",
            "run": 0,
            "opened": "2026-06-15T07:00:07.001000+00:00",
            "closed": "2026-06-15T07:00:12.001000+00:00",
            "opened_ns": "1781506807001000000",
            "closed_ns": "1781506812001000000",
            "outcome": "FILLED",
            "summary": "order 5e7e51cc806c3d91879545bb52… filled — 100 of 100 "
            "filled",
            "correlation_id": "01M8GJNA06XDRNFJENBWH1ABP3",
            "findings": 0,
            "worst": None,
            "weakest_link": "CERTAIN",
            "unknown": ["UNKNOWN_ENUM"],
            "side": "BUY",
            "type": "LIMIT",
            "end": "filled",
            "lifetime_ns": "5000000000",
            "phase": "OPENING_AUCTION",
            "start_censored": False,
            "end_censored": False,
        }
    ],
    "reproduce": {
        "api": {
            "method": "GET",
            "url": "/api/v1/audit/episodes?snapshot_id=s-3f1c9a07be52d4e6a810&q=gateway%3ATRADER01%20kind%3Aorder&limit=1",
        },
        "cli": None,
        "cli_reason": "pm-audit-replay episodes and story narrate these, but "
        "select by other rules; no command line gives this page",
    },
}
AUDIT_EPISODE: dict[str, Any] = {
    "snapshot_id": "s-3f1c9a07be52d4e6a810",
    "generation": 1,
    "episode": {
        "id": 114,
        "kind": "order",
        "anchor": "500b2b7a836f4f0073fee06bd1c30d56",
        "actor": "TRADER01",
        "symbol": "AAA",
        "run": 0,
        "opened": "2026-06-15T07:00:33.001000+00:00",
        "closed": None,
        "opened_ns": "1781506833001000000",
        "closed_ns": None,
        "outcome": "OPEN",
        "summary": "order 500b2b7a836f4f0073fee06bd1… was still open at the end "
        "of the window",
        "correlation_id": "01M8GJNA0WMT6AGHYDNEJJ39ED",
        "findings": 1,
        "worst": "info",
        "weakest_link": "RECORDED",
        "unknown": ["UNKNOWN_ENUM"],
        "side": "BUY",
        "type": "LIMIT",
        "end": "open",
        "lifetime_ns": None,
        "phase": "CONTINUOUS",
        "start_censored": False,
        "end_censored": True,
    },
    # dict(...): a "code" key in a literal reads as an API error code to
    # tests/test_api_gateway_error_codes.py; this is a replay finding code.
    "findings": [
        dict(
            code="TERMINAL_MISSING",
            severity="info",
            lane="consistency",
            receipt_ts="2026-06-15T07:00:33.001+00:00",
            detail="order 500b2b7a836f4f0073fee06bd1c30d56 is still open at the "
            "end of this window",
            source={"file": "audit.log", "line": 180},
        )
    ],
    "events": [
        {
            "key": "000000000000|0|00000000000000000178|2026-06-15T07:00:33.001000+00:00|000000000177",
            "run": 0,
            "eseq": 178,
            "topic_seq": 14,
            "receipt_ts": "2026-06-15T07:00:33.001+00:00",
            "receipt_ns": "1781506833001000000",
            "topic": TOPIC_ORDER_NEW,
            "kind": TOPIC_ORDER_NEW,
            "symbol": "AAA",
            "actor": None,
            "msg_id": "01M8GJNA0WMT6AGHYDNEJJ39ED",
            "causation_id": None,
            "correlation_id": "01M8GJNA0WMT6AGHYDNEJJ39ED",
            "late": False,
            "fields": {
                "id": "500b2b7a836f4f0073fee06bd1c30d56",
                "symbol": "AAA",
                "side": "BUY",
                "order_type": "LIMIT",
                "tif": "GTC",
                "quantity": 10,
                "remaining_qty": 10,
                "gateway_id": "TRADER01",
                "tick_decimals": 2,
                "trail_offset_ticks": None,
                "oco_group_id": None,
                "ts_ns": "1781506833000000000",
                "status": "NEW",
                "price_ticks": 9900,
                "stop_price_ticks": None,
                "visible_qty": None,
                "displayed_qty": None,
                "smp_action": None,
                "combo_parent_id": None,
                "leg_index": None,
                "origin": "ORDER",
                "is_seed": False,
                "quote_id": None,
                "client_tag": None,
                "arrival_seq": 0,
            },
            "prices": [
                {
                    "name": "price_ticks",
                    "raw": 9900.0,
                    "display": 99.0,
                    "tick_decimals": 2,
                }
            ],
            "source": {"file": "audit.log", "line": 179},
            "flags": [],
            "role": "open",
        }
    ],
    "reproduce": {
        "api": {
            "method": "GET",
            "url": "/api/v1/audit/episodes/114?snapshot_id=s-3f1c9a07be52d4e6a810",
        },
        "cli": None,
        "cli_reason": "pm-audit-replay episodes and story narrate these, but "
        "select by other rules; no command line gives this page",
    },
}
AUDIT_GRAPH: dict[str, Any] = {
    "snapshot_id": "s-3f1c9a07be52d4e6a810",
    "generation": 1,
    "root": 35,
    "depth": 1,
    "recorded_only": False,
    "node_cap": 200,
    "truncated": False,
    "omitted": 13,
    "nodes": [
        {
            "id": 18,
            "kind": "order",
            "anchor": "5e7e51cc806c3d91879545bb52629087",
            "actor": "TRADER01",
            "symbol": "AAA",
            "run": 0,
            "opened": "2026-06-15T07:00:07.001000+00:00",
            "closed": "2026-06-15T07:00:12.001000+00:00",
            "opened_ns": "1781506807001000000",
            "closed_ns": "1781506812001000000",
            "outcome": "FILLED",
            "summary": "order 5e7e51cc806c3d91879545bb52… filled — 100 of 100 filled",
            "correlation_id": "01M8GJNA06XDRNFJENBWH1ABP3",
            "findings": 0,
            "worst": None,
            "weakest_link": "CERTAIN",
            "unknown": ["UNKNOWN_ENUM"],
            "side": "BUY",
            "type": "LIMIT",
            "end": "filled",
            "lifetime_ns": "5000000000",
            "phase": "OPENING_AUCTION",
            "start_censored": False,
            "end_censored": False,
            "level": 1,
            "more": 2,
        },
        {
            "id": 21,
            "kind": "order",
            "anchor": "e4c8380e0aba276bf81f7fc324e6dd1d",
            "actor": "TRADER02",
            "symbol": "AAA",
            "run": 0,
            "opened": "2026-06-15T07:00:08.001000+00:00",
            "closed": "2026-06-15T07:00:12.001000+00:00",
            "opened_ns": "1781506808001000000",
            "closed_ns": "1781506812001000000",
            "outcome": "FILLED",
            "summary": "order e4c8380e0aba276bf81f7fc324… filled — 60 of 60 filled",
            "correlation_id": "01M8GJNA082ATH22V9869X7S6P",
            "findings": 0,
            "worst": None,
            "weakest_link": "CERTAIN",
            "unknown": ["UNKNOWN_ENUM"],
            "side": "SELL",
            "type": "LIMIT",
            "end": "filled",
            "lifetime_ns": "4000000000",
            "phase": "OPENING_AUCTION",
            "start_censored": False,
            "end_censored": False,
            "level": 1,
            "more": 1,
        },
    ],
    "edges": [],
    "reproduce": {
        "api": {
            "method": "GET",
            "url": "/api/v1/audit/graph?snapshot_id=s-3f1c9a07be52d4e6a810&root=35&depth=1&recorded_only=false",
        },
        "cli": None,
        "cli_reason": "pm-audit-replay episodes and story narrate these, but "
        "select by other rules; no command line gives this page",
    },
}
AUDIT_ANALYSIS: dict[str, Any] = {
    "snapshot_id": "s-3f1c9a07be52d4e6a810",
    "generation": 1,
    "measure": {
        "id": "owner_cancel_rate",
        "label": "Owner-cancel rate",
        "unit": "share",
        "definition": "Orders cancelled by their own gateway (cancel.owner: its "
        "cancel, a quote cancel or an OCO cancel) over admitted "
        "orders",
        "population": "Admitted orders and quote legs (order episodes that "
        "reached the book), in the snapshot or window, that pass "
        "the filter",
    },
    "dimensions": [
        {"id": "gateway", "label": "Gateway"},
        {"id": "phase", "label": "Phase at admission"},
    ],
    "filter": {"text": "", "clauses": []},
    "total": {"value": 46, "qualifier": "exact"},
    "cells": [
        {
            "keys": {"gateway": "MM01", "phase": "CONTINUOUS"},
            "value": 0.0,
            "numerator": 0,
            "denominator": 10,
            "n": 10,
            "drill": {
                "q": "gateway:MM01 kind:order phase:CONTINUOUS",
                "from_ns": None,
                "to_ns": None,
            },
        },
        {
            "keys": {"gateway": "TRADER01", "phase": "CONTINUOUS"},
            "value": 0.125,
            "numerator": 1,
            "denominator": 8,
            "n": 8,
            "drill": {
                "q": "gateway:TRADER01 kind:order phase:CONTINUOUS",
                "from_ns": None,
                "to_ns": None,
            },
        },
    ],
    "reproduce": {
        "api": {
            "method": "POST",
            "url": "/api/v1/audit/analyze",
            "body": {
                "snapshot_id": "s-3f1c9a07be52d4e6a810",
                "measure": "owner_cancel_rate",
                "dimensions": ["gateway", "phase"],
                "q": None,
                "from_ns": None,
                "to_ns": None,
            },
        },
        "cli": None,
        "cli_reason": "pm-audit-replay episodes and story narrate these, but "
        "select by other rules; no command line gives this page",
    },
}

AUDIT_COVERAGE: dict[str, Any] = {
    "snapshot_id": "s-3f1c9a07be52d4e6a810",
    "generation": 1,
    "current_generation": 1,
    "integrity": {
        "state": "absent",
        "manifest": {
            "state": "absent",
            "entries": 0,
            "head_sha256": None,
            "anchored": False,
            "problems": [],
            "chain_ok": None,
            "content_ok": None,
            "anchor": None,
            "checked_at": "2026-11-28T07:26:32.515+00:00",
        },
        "files": [
            {
                "name": "audit.log",
                "kind": "active",
                "size": 221123,
                "cutoff": 221123,
                "torn_bytes": 0,
                "sha256": "6c8840ea5edd38215501a6015b297383b2a5d5f52c469abfe8004bba09f38ad8",
                "day": None,
            }
        ],
        "days": [],
        "sources": {"state": "ok", "reason": None, "detail": ""},
        "verify": None,
    },
    "coverage": {
        "entries": 385,
        "first_ts": "2026-06-15T07:00:00.001+00:00",
        "last_ts": "2026-06-15T07:01:37.001+00:00",
        "runs": [
            {
                "run": 0,
                "run_seq": 1,
                "started_ts": "2026-06-15T07:00:00.001+00:00",
                "config_sha256": "8cd559a25e120e0e47be9b7d414ffdc82cf5537e0010ad212c74671be57fe784",
                "first_ts": "2026-06-15T07:00:00.001+00:00",
                "last_ts": "2026-06-15T07:01:37.001+00:00",
                "records": 385,
                "with_envelope": 385,
                "ordering": "eseq",
            }
        ],
        "gaps": [
            {
                "kind": "gap",
                "run": 0,
                "after_eseq": 165,
                "next_eseq": 168,
                "missing": 2,
                "before_ts": "2026-06-15T07:00:29.001+00:00",
                "after_ts": "2026-06-15T07:00:30.001+00:00",
                "file": "audit.log",
                "line": 167,
                "topics": {
                    order_msgs.TOPIC_ORDER_CANCEL: 1,
                    order_msgs.PREFIX_ORDER_CANCELLED + "TRADER03": 1,
                },
                "affects": ["causality", "forensics", "queue", "rerun", "stories"],
            }
        ],
        "torn_bytes": 0,
        "evidence": {
            "ESEQ_GAP": {
                "count": 1,
                "first": {
                    "receipt_ts": "2026-06-15T07:00:30.001+00:00",
                    "severity": "error",
                    "detail": "engine eseq 165->168 - 2 " "message(s) missing",
                    "source": {"file": "audit.log", "line": 167},
                },
            },
            "ESEQ_DISCONTINUITY": {"count": 0, "first": None},
            "SEQ_GAP": {
                "count": 2,
                "first": {
                    "receipt_ts": "2026-06-15T07:00:31.001+00:00",
                    "severity": "error",
                    "detail": "order.cancel seq 4->6 - 1 " "message(s) missing",
                    "source": {"file": "audit.log", "line": 169},
                },
            },
            "RECORDER_RESTART": {"count": 0, "first": None},
            "RUN_SEQ_CHANGE": {"count": 0, "first": None},
            "CONFIG_NOT_RECORDED": {"count": 0, "first": None},
            "ENVELOPE_MISSING": {"count": 0, "first": None},
            "LATE_ARRIVAL": {"count": 0, "first": None},
            "PARSE_FAILURE": {"count": 0, "first": None},
            "UNKNOWN_TOPIC": {"count": 0, "first": None},
            "UNKNOWN_ENUM": {"count": 0, "first": None},
            "TICK_SCALE_UNKNOWN": {"count": 0, "first": None},
        },
    },
    "links": {
        "total": 234,
        "by_confidence": {
            "RECORDED": 195,
            "CERTAIN": 39,
            "STRONG": 0,
            "HEURISTIC": 0,
            "NONE": 0,
        },
        "records": 385,
        "with_envelope": 385,
    },
    "behaviour": {
        "available": False,
        "reason": "NO_SCAN",
        "detail": "no `scan` job has succeeded for this snapshot",
    },
    "clocks": {
        "CLOCK_SKEW": {"count": 0, "first": None},
        "CLIENT_CLOCK_ABSURD": {"count": 0, "first": None},
    },
    "eligibility": {
        "rerun": {
            "eligible": False,
            "earliest_missing": "whole_sequence",
            "prerequisites": [
                {
                    "id": "sequenced",
                    "label": "Every record carries the "
                    "engine's sequence section (the "
                    "re-run reads no other)",
                    "state": "met",
                    "detail": "",
                    "at": None,
                    "file": None,
                    "line": None,
                },
                {
                    "id": "engine_start",
                    "label": "The trail begins at an engine " "start",
                    "state": "met",
                    "detail": "",
                    "at": None,
                    "file": None,
                    "line": None,
                },
                {
                    "id": "run_config",
                    "label": "Every run's system.startup " "carries its configuration",
                    "state": "met",
                    "detail": "",
                    "at": None,
                    "file": None,
                    "line": None,
                },
                {
                    "id": "whole_sequence",
                    "label": "The engine-wide sequence never " "jumps within a run",
                    "state": "missing",
                    "detail": "the engine-wide sequence "
                    "jumps from 165 to 168 before "
                    f"{PREFIX_BOOK_SNAPSHOT}AAA at "
                    "2026-06-15T07:00:30.001+00:00: "
                    "the trail is not the engine's "
                    "whole output",
                    "at": "2026-06-15T07:00:30.001+00:00",
                    "file": "audit.log",
                    "line": 167,
                },
                {
                    "id": "recorder_continuous",
                    "label": "pm-audit never restarted while " "the engine published",
                    "state": "met",
                    "detail": "",
                    "at": None,
                    "file": None,
                    "line": None,
                },
            ],
        },
        "queue": {
            "eligible": False,
            "earliest_missing": "rerun",
            "prerequisites": [
                {
                    "id": "rerun",
                    "label": "A re-run of the trail",
                    "state": "missing",
                    "detail": "the engine-wide sequence "
                    "jumps from 165 to 168 before "
                    f"{PREFIX_BOOK_SNAPSHOT}AAA at "
                    "2026-06-15T07:00:30.001+00:00: "
                    "the trail is not the engine's "
                    "whole output",
                    "at": "2026-06-15T07:00:30.001+00:00",
                    "file": "audit.log",
                    "line": 167,
                }
            ],
        },
    },
    "index": {
        "generation": 1,
        "built_at": "2026-11-28T07:26:32.605+00:00",
        "records": 385,
        "detection": "strict=0 clock_skew=0.1",
        "version": "0.84.2",
        "rules_version": 5,
        "current_version": "0.84.2",
        "current_rules_version": 5,
        "current_detection": "strict=0 clock_skew=0.1",
        "stale": False,
        "stale_reason": None,
        "prepare": {
            "job_id": "j-31bd4a425f565731",
            "kind": "prepare",
            "snapshot_id": "s-3f1c9a07be52d4e6a810",
            "options": {},
            "state": "succeeded",
            "stage": "publishing",
            "progress": None,
            "heartbeat_at": "2026-11-28T07:26:32.606+00:00",
            "created_at": "2026-11-28T07:26:32.520+00:00",
            "started_at": "2026-11-28T07:26:32.525+00:00",
            "finished_at": "2026-11-28T07:26:32.606+00:00",
            "reason": None,
            "detail": None,
            "result_id": "j-31bd4a425f565731",
        },
    },
    "reproduce": {
        "api": {
            "method": "GET",
            "url": "/api/v1/audit/snapshots/s-3f1c9a07be52d4e6a810/coverage?generation=1",
        },
        "cli": None,
        "cli_reason": "pm-audit-cli verify checks the manifest; no command line "
        "computes this view",
    },
}

AUDIT_EVENTS: dict[str, Any] = {
    "snapshot_id": "s-3f1c9a07be52d4e6a810",
    "generation": 1,
    "filter": {
        "text": "symbol:AAA topic:order.",
        "clauses": [
            {"field": "symbol", "op": ":", "values": ["AAA"], "text": "symbol:AAA"},
            {"field": "topic", "op": ":", "values": ["order."], "text": "topic:order."},
        ],
    },
    "total": {"value": 182, "qualifier": "exact"},
    "events": [
        {
            "key": "00000001|0|0000000000000000412|2026-06-15T07:01:12.001000+00:00|000000000412",
            "run": 1,
            "eseq": 412,
            "topic_seq": 17,
            "receipt_ts": "2026-06-15T07:01:12.001+00:00",
            "receipt_ns": "1781506872001000000",
            "topic": TOPIC_TRADE_EXECUTED,
            "kind": TOPIC_TRADE_EXECUTED,
            "symbol": "AAPL",
            "actor": None,
            "msg_id": "01J0Z8Q3M4N5P6R7S8T9V0W1X2",
            "causation_id": "01J0Z8Q3M4N5P6R7S8T9V0W1X0",
            "correlation_id": "01J0Z8Q3M4N5P6R7S8T9V0W1X0",
            "late": False,
            "fields": {
                "id": "000001-000000004",
                "symbol": "AAPL",
                "price": 99.9,
                "quantity": 200,
                "buy_gateway_id": "MM01",
                "sell_gateway_id": "TRADER02",
                "aggressor_side": "SELL",
                "ts_ns": "1781506872000000004",
                "tick_decimals": 2,
            },
            "prices": [
                {"name": "price", "raw": 99.9, "display": 99.9, "tick_decimals": 2}
            ],
            "source": {"file": "audit.log", "line": 413},
            "flags": [],
        }
    ],
    "count": 1,
    "has_more": True,
    "next_cursor": "WyJzLTNmMWM5YTA3YmU1MmQ0ZTZhODEwIiwgImUzYjBjNDQyOThmYyIsIDQxM10",
    "reproduce": {
        "api": {
            "method": "GET",
            "url": "/api/v1/audit/events?snapshot_id=s-3f1c9a07be52d4e6a810&q=symbol%3AAAA%20topic%3Aorder.&limit=1",
        },
        "cli": None,
        "cli_reason": "pm-audit-cli events lists records in receipt order and matches gateways by gateway id only; no command line selects this page",
    },
}

AUDIT_STORY: dict[str, Any] = {
    "snapshot_id": "s-3f1c9a07be52d4e6a810",
    "entity_kind": "order",
    "entity_id": "4f2c9a1e6d8b47c3a5f09e21b7d4c6a8",
    "run_id": None,
    "depth": 2,
    "episodes": [
        {
            "id": 12,
            "kind": "order",
            "anchor": "4f2c9a1e6d8b47c3a5f09e21b7d4c6a8",
            "actor": "TRADER02",
            "correlation_id": "01J0Z8Q3M4N5P6R7S8T9V0W1X0",
            "root_msg_id": "01J0Z8Q3M4N5P6R7S8T9V0W1X0",
            "symbol": "AAPL",
            "run": 1,
            "run_seq": None,
            "opened": "2026-06-15T07:01:10.001000+00:00",
            "closed": "2026-06-15T07:01:12.001000+00:00",
            "outcome": "FILLED",
            "summary": "TRADER02 sell stop 30 AAPL @ 99.85: filled 30",
            "derived": {"time_to_ack": 0.0},
        }
    ],
    "beats": [
        {
            "episode": 12,
            "seq": 0,
            "sort_key": "00000001\u001f0\u001f0000000000000000398",
            "msg_id": "01J0Z8Q3M4N5P6R7S8T9V0W1X0",
            "causation_id": None,
            "correlation_id": "01J0Z8Q3M4N5P6R7S8T9V0W1X0",
            "topic_seq": 9,
            "eseq": 398,
            "publisher_run": 1,
            "receipt_ts": "2026-06-15T07:01:10.001+00:00",
            "topic": TOPIC_ORDER_NEW,
            "kind": TOPIC_ORDER_NEW,
            "role": "submission",
            "late": False,
            "text": "TRADER02 submits a sell stop for 30 AAPL, stop 99.85",
            "source": {"file": "audit.log", "line": 399},
            "fields": {"id": "4f2c9a1e6d8b47c3a5f09e21b7d4c6a8", "ts_ns": "1781506870000000000"},  # fmt: skip
            "prices": {"stop_price_ticks": 99.85},
        }
    ],
    "links": [
        {
            "from": 11,
            "to": 12,
            "relation": "triggered",
            "confidence": "RECORDED",
            "evidence": "order.triggered in the trade's chain",
        }
    ],
    "anomalies": [],
    "reproduce": {
        "api": {
            "method": "GET",
            "url": "/api/v1/audit/stories/order/4f2c9a1e6d8b47c3a5f09e21b7d4c6a8?snapshot_id=s-3f1c9a07be52d4e6a810&depth=2",
        },
        "cli": {
            "command": 'pm-audit-replay --log-file "$AUDIT_COLLECTION/audit.log" --db "${TMPDIR:-/tmp}/audit-replay-s-3f1c9a07be52d4e6a810.db" story --rebuild --order 4f2c9a1e6d8b47c3a5f09e21b7d4c6a8 --depth 2 --format json',
            "collection_id": "default",
            "env": "AUDIT_COLLECTION",
            "note": "$AUDIT_COLLECTION is the collection's directory (audit_collections). The command reads its files as they are now: the same as the snapshot while nothing has been written since the pin.",
        },
        "cli_reason": None,
    },
}

AUDIT_FINDINGS: dict[str, Any] = {
    "snapshot_id": "s-3f1c9a07be52d4e6a810",
    "generation": 1,
    "filter": {"text": "", "clauses": []},
    "total": {"value": 3, "qualifier": "exact"},
    "rules": {
        "detection": "strict=0 clock_skew=0.1",
        "rules_version": 5,
        "version": "0.84.2",
    },
    "lanes": {
        "evidence": {"available": True, "reason": None, "count": 1},
        "consistency": {"available": True, "reason": None, "count": 2},
        "operations": {"available": True, "reason": None, "count": 0},
        "behaviour": {
            "available": False,
            "reason": "NO_SCAN",
            "count": None,
            "detail": "no `scan` job has succeeded for this snapshot",
        },
    },
    "forensics": {
        "available": True,
        "reason": None,
        "detail": "",
        "statuses": {"PASS": 1, "FAIL": 1, "SKIPPED": 1, "ERROR": 1},
    },
    # dict(...), not {...}: a "code" key in a literal reads as an API error
    # code to tests/test_api_gateway_error_codes.py, and these are replay
    # finding codes.
    "findings": [
        dict(
            pos=0,
            symbol="AAA",
            gateway="TRADER03",
            recurrence=1,
            origin="replay",
            code="ESEQ_GAP",
            severity="error",
            lane="evidence",
            episode=40,
            receipt_ts="2026-06-15T07:01:20.001+00:00",
            detail="eseq jumped from 151 to 154: 2 messages missing",
            source={"file": "audit.log", "line": 152},
            episode_kind="order",
            anchor="9ab1c47f2e5d48a1b3c6f9078e2d15b4",
        ),
        dict(
            pos=1,
            symbol=None,
            gateway=None,
            recurrence=1,
            origin="forensics",
            code="SIM_FORENSICS",
            severity="error",
            lane="consistency",
            episode=None,
            receipt_ts=None,
            detail="E2 FAIL: A fresh engine fed the audit's commands publishes what the live engine did",
            source=None,
            check={
                "id": "E2",
                "oracle": "replay",
                "title": "A fresh engine fed the audit's commands publishes what the live engine did",
                "status": "FAIL",
                "violations": 1,
                "note": "1 output differs",
                "samples": [
                    {
                        "trade_id": "000001-000000004",
                        "diffs": ["trade.executed.quantity: 200 != 199"],
                    }
                ],
                "scope": {"stores": [], "cut_trade_id": "000001-000000017"},
            },
        ),
        dict(
            pos=2,
            symbol="AAA",
            gateway="TRADER01",
            recurrence=1,
            origin="replay",
            code="TERMINAL_MISSING",
            severity="info",
            lane="consistency",
            episode=31,
            receipt_ts="2026-06-15T07:00:31.001+00:00",
            detail="order still open when the window ended",
            source={"file": "audit.log", "line": 120},
            episode_kind="order",
            anchor="1c0b9a8f7e6d5c4b3a2918f7e6d5c4b3",
        ),
    ],
    "count": 3,
    "has_more": False,
    "next_cursor": None,
    "reproduce": {
        "api": {
            "method": "GET",
            "url": "/api/v1/audit/findings?snapshot_id=s-3f1c9a07be52d4e6a810&limit=100",
        },
        "cli": None,
        "cli_reason": "The findings include pm-sim-forensics checks, which pm-audit-replay does not list; add origin:replay",
    },
}

AUDIT_HEATMAP: dict[str, Any] = {
    "snapshot_id": "s-3f1c9a07be52d4e6a810",
    "symbol": "AAA",
    "clock": "receipt",
    "tick_decimals": 2,
    "from_ns": "1781506855001000000",
    "to_ns": "1781506857001000000",
    "bin_ns": "1000000000",
    "bins": 2,
    "requested_bins": 300,
    "cadence": {
        "observations": 34,
        "median_interval_ns": "1000000000",
        "min_interval_ns": "1000000000",
        "max_interval_ns": "31000000000",
    },
    "levels": [
        {"price_ticks": 9900, "price": "99.00"},
        {"price_ticks": 9985, "price": "99.85"},
        {"price_ticks": 10010, "price": "100.10"},
    ],
    "columns": [
        {
            "start_ns": "1781506855001000000",
            "end_ns": "1781506856001000000",
            "covered_ns": "1000000000",
            "observations": 1,
            "age_ns": "16000000000",
            "masks": [],
            "bids": [[9900, 10.0], [9985, 50.0]],
            "asks": [[10010, 150.0]],
        },
        {
            "start_ns": "1781506856001000000",
            "end_ns": "1781506857001000000",
            "covered_ns": "1000000000",
            "observations": 1,
            "age_ns": "1000000000",
            "masks": ["halt"],
            "bids": [[9900, 10.0], [9985, 50.0]],
            "asks": [],
        },
    ],
    "masks": [
        {
            "kind": "halt",
            "from_ns": "1781506856001000000",
            "to_ns": "1781506857001000000",
            "detail": "ADMIN_SYMBOL",
        }
    ],
    "phases": [
        {
            "phase": "CONTINUOUS",
            "from_ns": "1781506855001000000",
            "to_ns": "1781506857001000000",
        }
    ],
    "reproduce": {
        "api": {
            "method": "GET",
            "url": "/api/v1/audit/market/AAA/heatmap?snapshot_id=s-3f1c9a07be52d4e6a810&bins=300",
        },
        "cli": None,
        "cli_reason": "No command line computes this view",
    },
}

AUDIT_LIFELINES: dict[str, Any] = {
    "snapshot_id": "s-3f1c9a07be52d4e6a810",
    "symbol": "BBB",
    "clock": "receipt",
    "tick_decimals": 4,
    "from_ns": "1781506800001000000",
    "to_ns": "1781506893001000001",
    "filter": {
        "text": "gateway:TRADER01",
        "clauses": [
            {
                "field": "gateway",
                "op": ":",
                "values": ["TRADER01"],
                "text": "gateway:TRADER01",
            }
        ],
    },
    "total": {"value": 1, "qualifier": "exact"},
    "aggregated": False,
    "segment_cap": 5000,
    "segments": 3,
    "without_admission": 0,
    "lifelines": [
        {
            "order_id": "2aeb1046782a47229b618d7fd9cd42e6",
            "run": 0,
            "gateway": "TRADER01",
            "side": "BUY",
            "order_type": "LIMIT",
            "quote_id": None,
            "start_ns": "1781506851001000000",
            "start_censored": False,
            "end": "cancel.owner",
            "end_ns": "1781506854001000000",
            "end_reason": None,
            "filled_qty": 0,
            "segments": [
                {
                    "start_ns": "1781506851001000000",
                    "end_ns": "1781506852001000000",
                    "price_ticks": 24000,
                    "displayed_qty": 100,
                    "state": "book",
                    "cause": "admission",
                },
                {
                    "start_ns": "1781506852001000000",
                    "end_ns": "1781506853001000000",
                    "price_ticks": 24500,
                    "displayed_qty": 100,
                    "state": "book",
                    "cause": "amend",
                },
                {
                    "start_ns": "1781506853001000000",
                    "end_ns": "1781506854001000000",
                    "price_ticks": 24500,
                    "displayed_qty": 60,
                    "state": "book",
                    "cause": "amend",
                },
            ],
        }
    ],
    "levels": [],
    "reproduce": {
        "api": {
            "method": "GET",
            "url": "/api/v1/audit/market/BBB/lifelines?snapshot_id=s-3f1c9a07be52d4e6a810&q=gateway%3ATRADER01",
        },
        "cli": None,
        "cli_reason": "No command line computes this view",
    },
}


# --- review state (AG31) ------------------------------------------------------

_SID = "s-3f1c9a07be52d4e6a810"
_FINDING_REF = "replay:ESEQ_GAP:audit.log:152"
AUDIT_DISPOSITION: dict[str, Any] = {
    "id": "d-4c1e9a27b03f8d56",
    "snapshot_id": _SID,
    "subject": {"kind": "finding", "ref": _FINDING_REF},
    "state": "explained",
    "reason": "The recorder restarted at 07:01; the drop copy has both messages.",
    "reviewer": "OPS01",
    "at": "2026-06-15T09:14:02.511+00:00",
    "superseded_by": None,
}
AUDIT_DISPOSITION_HISTORY: dict[str, Any] = {
    "snapshot_id": _SID,
    "subject": {"kind": "finding", "ref": _FINDING_REF},
    "state": "explained",
    "history": [
        AUDIT_DISPOSITION,
        {**AUDIT_DISPOSITION, "id": "d-9b02f4e1c87a3d60", "state": "in_review", "reason": "Checking the recorder's log.", "at": "2026-06-15T09:02:40.118+00:00", "superseded_by": "d-4c1e9a27b03f8d56"},  # fmt: skip
    ],
}
AUDIT_DISPOSITIONS: dict[str, Any] = {
    "snapshot_id": _SID,
    "subjects": [
        AUDIT_DISPOSITION,
        {**AUDIT_DISPOSITION, "id": "d-07c3be5a9f2d1e48", "subject": {"kind": "candidate", "ref": "layering:5a9d2c41e0b7f386"}, "state": "escalated", "reason": "Recurs on three days."},  # fmt: skip
    ],
}
AUDIT_CASE_ITEM: dict[str, Any] = {
    "item_id": "i-1f6d0b83a9e4c257",
    "snapshot_id": _SID,
    "kind": "finding",
    "ref": _FINDING_REF,
    "added_by": "OPS01",
    "added_at": "2026-06-15T09:10:11.902+00:00",
    "removed_by": None,
    "removed_at": None,
    "disposition": {"state": "explained", "reason": AUDIT_DISPOSITION["reason"], "reviewer": "OPS01", "at": AUDIT_DISPOSITION["at"]},  # fmt: skip
}
AUDIT_CASE_NOTE: dict[str, Any] = {
    "note_id": "n-8e2a5c71d09b4f36",
    "author": "OPS01",
    "body": "The halt explains two of the cancels; the third is TRADER02's own.",
    "at": "2026-06-15T09:16:45.004+00:00",
}
AUDIT_CASE: dict[str, Any] = {
    "case_id": "c-6b3f1d9e2a7c0485",
    "title": "Layering on AAA?",
    "question": "Did TRADER02's large offers on AAA lean on the market before its buy?",  # fmt: skip
    "owner": "OPS01",
    "status": "open",
    "created_at": "2026-06-15T09:08:00.250+00:00",
    "updated_at": "2026-06-15T09:16:45.004+00:00",
    "items": [
        AUDIT_CASE_ITEM,
        {**AUDIT_CASE_ITEM, "item_id": "i-c4e8a1f07d3b9562", "kind": "gateway", "ref": "TRADER02", "disposition": None},  # fmt: skip
    ],
    "snapshots": [_SID],
    "notes": [AUDIT_CASE_NOTE],
}
AUDIT_CASES: dict[str, Any] = {
    "cases": [
        {k: AUDIT_CASE[k] for k in ("case_id", "title", "question", "owner", "status", "created_at", "updated_at")} | {"items": 2},  # fmt: skip
    ],
}
AUDIT_REVIEW_LOG: dict[str, Any] = {
    "entries": [
        {"seq": 7, "at": AUDIT_DISPOSITION["at"], "actor": "OPS01", "action": "disposition.set", "target": f"finding:{_FINDING_REF}", "case_id": None, "snapshot_id": _SID, "before": {"state": "in_review"}, "after": {"state": "explained", "reason": AUDIT_DISPOSITION["reason"]}},  # fmt: skip
        {"seq": 6, "at": AUDIT_CASE_ITEM["added_at"], "actor": "OPS01", "action": "case.item_add", "target": AUDIT_CASE_ITEM["item_id"], "case_id": AUDIT_CASE["case_id"], "snapshot_id": _SID, "before": None, "after": {"kind": "finding", "ref": _FINDING_REF}},  # fmt: skip
    ],
}

_LAYERING_GIVEN: dict[str, Any] = {"window_ns": "30000000000", "min_samples": 1, "min_baseline": 1, "group_gap_ns": "0", "escalate_after": 2, "min_levels": 3, "min_order_qty": 300, "cancel_within_ns": "10000000000", "min_cancel_share": 0.8, "baseline_ratio": 2.0}  # fmt: skip
_RING_GIVEN: dict[str, Any] = {"window_ns": "30000000000", "min_samples": 1, "min_baseline": 1, "group_gap_ns": "0", "escalate_after": 2, "span_ns": "60000000000", "max_length": 4, "min_qty": 100, "qty_tolerance": 0.2, "max_net_share": 0.2, "baseline_ratio": 1.0}  # fmt: skip
_PROFILE = {"id": "classroom-r2", "version": "1"}


def _lane_detector(detector: dict[str, Any], given: dict[str, Any], candidates: list[dict[str, Any]], alternatives: list[str]) -> dict[str, Any]:  # fmt: skip
    return {
        "detector": detector,
        "profile": _PROFILE,
        "thresholds": given,
        "scope": {
            "symbol": None,
            "from_ns": "1781506800000000000",
            "to_ns": "1781510400000000000",
        },
        "state": "completed",
        "reason": None,
        "detail": "",
        "windows": {
            "size_ns": "30000000000",
            "total": 120,
            "eligible": 119,
            "evaluated": 240,
            "insufficient": 16,
            "excluded": [
                {
                    "from_ns": "1781510370000000000",
                    "to_ns": "1781510400000000000",
                    "reason": "gap",
                    "detail": "gap in run 1: engine eseq 812->815, 2 message(s) missing",
                }
            ],
        },
        "comparisons": 238,
        "baseline": {"sources": [_SID], "samples_min": 1, "samples_max": 118},
        "truncated": False,
        "counter_explanations": alternatives,
        "groups": len(candidates),
        "escalated": sum(1 for c in candidates if c["escalated"]),
        "no_candidates": not candidates,
        "candidates": candidates,
    }


AUDIT_BEHAVIOUR: dict[str, Any] = {
    "snapshot_id": _SID,
    "symbol": None,
    "scan": {
        "job_id": "j-4c1e9a7f0b3d2865",
        "state": "succeeded",
        "stage": None,
        "created_at": "2026-11-29T10:02:11Z",
        "finished_at": "2026-11-29T10:02:49Z",
        "reason": None,
        "detail": None,
    },
    "result": {
        "job_id": "j-4c1e9a7f0b3d2865",
        "finished_at": "2026-11-29T10:02:49Z",
        "generation": 1,
        "profile": _PROFILE,
    },
    "detectors": [
        _lane_detector(
            {
                "id": "layering",
                "version": "1",
                "rule": "A gateway enters large orders at several nearby levels of one side, executes on the other side, and cancels most of that size shortly after.",
            },
            _LAYERING_GIVEN,
            [
                {
                    "id": "5a9d2c41e0b7f386",
                    "ref": "layering:5a9d2c41e0b7f386",
                    "key": "TRADER02|AAA",
                    "gateways": ["TRADER02"],
                    "symbols": ["AAA"],
                    "from_ns": "1781506830000000000",
                    "to_ns": "1781506860000000000",
                    "strength": 4.5,
                    "escalated": True,
                    "components": [
                        {
                            "from_ns": "1781506830000000000",
                            "to_ns": "1781506860000000000",
                            "value": 0.94,
                            "strength": 4.5,
                            "inputs": {
                                "levels": 4,
                                "layered_qty": 2400,
                                "cancelled_qty": 2250,
                                "cancelled_share": 0.94,
                                "opposite_fills": 2,
                                "longest_life_ns": "3100000000",
                            },
                            "evidence": ["7f3a1c09e4b2d8a6c5e1f0b9a7d3c2e1:1"],
                            "explanation": "4 levels, 94% of 2400 shares cancelled within 3.1 s after 2 opposite fills",
                        }
                    ],
                    "components_total": 1,
                    "disposition": "escalated",
                },
                {
                    "id": "c07e3b5a9f2d1e48",
                    "ref": "layering:c07e3b5a9f2d1e48",
                    "key": "TRADER02|AAA",
                    "gateways": ["TRADER02"],
                    "symbols": ["AAA"],
                    "from_ns": "1781507430000000000",
                    "to_ns": "1781507460000000000",
                    "strength": 3.1,
                    "escalated": True,
                    "components": [],
                    "components_total": 0,
                    "disposition": None,
                },
            ],
            [
                "A market maker repricing after a price move",
                "A halt-driven mass cancellation",
            ],
        ),
        _lane_detector(
            {
                "id": "circular_ring",
                "version": "1",
                "rule": "Three or more gateways trade a symbol around a directed cycle (A sells to B, B to C, ... back to A) in similar quantities within a window, each member's net near zero.",
            },
            _RING_GIVEN,
            [
                {
                    "id": "9e2b7d4f1a0c3568",
                    "ref": "circular_ring:9e2b7d4f1a0c3568",
                    "key": "MM01,TRADER01,TRADER02|AAA",
                    "gateways": ["MM01", "TRADER01", "TRADER02"],
                    "symbols": ["AAA"],
                    "from_ns": "1781506920000000000",
                    "to_ns": "1781506934000000000",
                    "strength": 3.0,
                    "escalated": False,
                    "components": [
                        {
                            "from_ns": "1781506920000000000",
                            "to_ns": "1781506934000000000",
                            "value": 3.0,
                            "strength": 3.0,
                            "inputs": {
                                "legs": 3,
                                "members": ["MM01", "TRADER01", "TRADER02"],
                                "path": ["TRADER01", "TRADER02", "MM01", "TRADER01"],
                                "qty": [200, 200, 190],
                                "span_ns": "14000000000",
                                "max_net_share": 0.0256,
                            },
                            "evidence": ["AAA-T000041", "AAA-T000042", "AAA-T000043"],
                            "explanation": "3 legs back to TRADER01 in 14 s",
                        }
                    ],
                    "components_total": 1,
                    "disposition": None,
                },
            ],
            [
                "Market makers trade with everyone: a cycle through one may be chance",
                "A shared gateway is not proof of beneficial ownership (design §4.2)",
            ],
        ),
    ],
}
