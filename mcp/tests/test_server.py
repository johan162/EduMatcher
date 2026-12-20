from __future__ import annotations

import asyncio
import contextlib
import json
import subprocess
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from mcp import Client
from mcp_types import TextContent
from websockets.asyncio.server import ServerConnection, serve
from websockets.exceptions import ConnectionClosed

from edumatcher_mcp import server as srv

KEY = "secret-key"
READ_KEY = "read-only-key"
ROOT = Path(__file__).resolve().parents[1]


class FakeGateway:
    """Records REST requests and answers like the API gateway would."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        #: When set, the key is refused from then on (as after a key rotation).
        self.revoked = False
        #: When set, every request fails as if the gateway were unreachable.
        self.down = False
        #: When set, the engine refuses KEY's gateway (an operator disabled it):
        #: gateway-scoped endpoints answer 403 ENGINE_AUTH, the key stays valid.
        self.disabled = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.down:
            raise httpx.ConnectError("connection refused", request=request)
        auth = request.headers.get("Authorization")
        if auth == f"Bearer {READ_KEY}":
            # A read-only key: market data yes, anything gateway-scoped no.
            if request.url.path in ("/api/v1/session", "/api/v1/reference"):
                return httpx.Response(200, json={"path": request.url.path})
            return httpx.Response(403, json={"error": {"code": "READ_ONLY"}})
        if self.revoked or auth != f"Bearer {KEY}":
            return httpx.Response(401, json={"detail": "invalid API key"})
        if self.disabled and request.url.path != "/api/v1/session":
            return httpx.Response(403, json={"error": {"code": "ENGINE_AUTH"}})
        if request.url.path == "/api/v1/status":
            return httpx.Response(200, json={"gateway_id": "T01", "role": "trader"})
        if request.url.path == "/api/v1/orders" and request.method == "POST":
            return httpx.Response(202, json={"order_id": "O1", "status": "ACKED"})
        return httpx.Response(200, json={"path": request.url.path})


@pytest.fixture
async def gateway() -> AsyncIterator[FakeGateway]:
    fake = FakeGateway()
    srv._transport = httpx.MockTransport(fake)  # pyright: ignore[reportPrivateUsage]
    yield fake
    await srv.disconnect()
    srv._transport = None  # pyright: ignore[reportPrivateUsage]


async def call(client: Client, tool: str, **args: Any) -> tuple[bool, Any]:
    result = await client.call_tool(tool, args)
    text = ""
    if result.content:
        assert isinstance(result.content[0], TextContent)
        text = result.content[0].text
    try:
        return result.is_error, json.loads(text)
    except ValueError:
        return result.is_error, text


async def test_key_is_required_once_then_remembered(gateway: FakeGateway) -> None:
    async with Client(srv.server) as client:
        is_error, text = await call(client, "get_positions")
        assert is_error and "connect" in text

        is_error, text = await call(client, "connect", api_key="wrong", stream=False)
        assert is_error and "401" in text
        is_error, _ = await call(client, "get_positions")
        assert is_error, "a rejected key must not be remembered"

        is_error, info = await call(client, "connect", api_key=KEY, stream=False)
        assert not is_error and info["identity"]["gateway_id"] == "T01"

        is_error, _ = await call(client, "get_positions")
        assert not is_error
        assert gateway.requests[-1].headers["Authorization"] == f"Bearer {KEY}"

        await call(client, "disconnect")
        is_error, _ = await call(client, "get_positions")
        assert is_error


async def test_place_order_waits_for_ack_and_omits_unset_fields(
    gateway: FakeGateway,
) -> None:
    async with Client(srv.server) as client:
        await call(client, "connect", api_key=KEY, stream=False)
        is_error, reply = await call(
            client, "place_order", symbol="AAPL", side="BUY", quantity=100, price=187.25
        )
    assert not is_error and reply["order_id"] == "O1"
    request = gateway.requests[-1]
    assert request.url.params["wait"] == "ack"
    assert json.loads(request.content) == {
        "symbol": "AAPL",
        "side": "BUY",
        "order_type": "LIMIT",
        "quantity": 100,
        "tif": "DAY",
        "price": 187.25,
    }


async def test_call_api_only_reaches_catalogued_endpoints(gateway: FakeGateway) -> None:
    async with Client(srv.server) as client:
        await call(client, "connect", api_key=KEY, stream=False)
        sent = len(gateway.requests)
        is_error, text = await call(
            client, "call_api", method="POST", path="/api/v1/admin/market/halt"
        )
        assert is_error and "not an exposed endpoint" in text
        is_error, text = await call(
            client, "call_api", method="POST", path="/api/v1/quotes"
        )
        assert is_error
        for escape in (
            "/api/v1/clearing/participants/..",
            "/api/v1/audit/stories/../..",
            "/api/v1/clearing/participants/..%2F..%2Fadmin",
        ):
            is_error, text = await call(client, "call_api", method="GET", path=escape)
            assert is_error and "not an exposed endpoint" in text
        assert len(gateway.requests) == sent

        is_error, _ = await call(
            client,
            "call_api",
            method="GET",
            path="/api/v1/clearing/participants/T02",
            params={"date": "2026-01-02"},
        )
    assert not is_error
    assert gateway.requests[-1].url.path == "/api/v1/clearing/participants/T02"
    assert gateway.requests[-1].url.params["date"] == "2026-01-02"


ORDER = {"symbol": "AAPL", "side": "BUY", "quantity": 1, "price": 1.0}


@pytest.mark.parametrize(
    ("tool", "args", "sent"),
    [
        (
            "replace_order",
            {"order_id": "../admin/market/halt?x=", **ORDER},
            "POST /api/v1/orders/..%2Fadmin%2Fmarket%2Fhalt%3Fx%3D/replace",
        ),
        (
            "replace_order",
            {"order_id": "../admin/market/kill-switch#", **ORDER},
            "POST /api/v1/orders/..%2Fadmin%2Fmarket%2Fkill-switch%23/replace",
        ),
        (
            "cancel_oco",
            {"oco_id": "../admin/gateways/MM01/quotes/AAPL"},
            "DELETE /api/v1/oco/..%2Fadmin%2Fgateways%2FMM01%2Fquotes%2FAAPL",
        ),
        (
            "get_company",
            {"symbol": "../admin/orders"},
            "GET /api/v1/companies/..%2Fadmin%2Forders",
        ),
        (
            "get_book",
            {"symbol": "../admin/risk/state#"},
            "GET /api/v1/book/..%2Fadmin%2Frisk%2Fstate%23",
        ),
        (
            "cancel_order",
            {"order_id": "x?wait=none"},
            "DELETE /api/v1/orders/x%3Fwait%3Dnone",
        ),
        (
            "amend_order",
            {"order_id": "../../admin/orders", "price": 1.0},
            "PATCH /api/v1/orders/..%2F..%2Fadmin%2Forders",
        ),
        ("cancel_combo", {"combo_id": "pair 1"}, "DELETE /api/v1/combos/pair%201"),
    ],
)
async def test_typed_tools_cannot_leave_their_endpoint(
    gateway: FakeGateway, tool: str, args: dict[str, Any], sent: str
) -> None:
    """An id is one path segment: a slash, query or fragment in it is escaped."""
    async with Client(srv.server) as client:
        await call(client, "connect", api_key=KEY, stream=False)
        before = len(gateway.requests)
        await call(client, tool, **args)
    requests = [
        f"{r.method} {r.url.raw_path.decode().split('?')[0]}"
        for r in gateway.requests[before:]
    ]
    assert requests == [sent]


@pytest.mark.parametrize("bad", ["", ".", ".."])
@pytest.mark.parametrize(
    ("tool", "key"),
    [("get_order", "order_id"), ("cancel_combo", "combo_id"), ("get_book", "symbol")],
)
async def test_a_dot_segment_is_not_an_id(
    gateway: FakeGateway, tool: str, key: str, bad: str
) -> None:
    """httpx resolves `.` and `..`, so escaping cannot keep them in their segment."""
    async with Client(srv.server) as client:
        await call(client, "connect", api_key=KEY, stream=False)
        before = len(gateway.requests)
        is_error, text = await call(client, tool, **{key: bad})
    assert is_error and "not a valid id" in text
    assert len(gateway.requests) == before


async def test_call_api_refuses_a_fragment(gateway: FakeGateway) -> None:
    """`x#` passes the catalogue as an id, but httpx would send POST /orders/x."""
    async with Client(srv.server) as client:
        await call(client, "connect", api_key=KEY, stream=False)
        sent = len(gateway.requests)
        is_error, text = await call(
            client, "call_api", method="POST", path="/api/v1/orders/x#/replace"
        )
    assert is_error and "not an exposed endpoint" in text
    assert len(gateway.requests) == sent


@pytest.mark.parametrize(
    ("tool", "args", "method", "path"),
    [
        ("whoami", {}, "GET", "/api/v1/status"),
        ("market_overview", {}, "GET", "/api/v1/news"),
        ("list_symbols", {}, "GET", "/api/v1/reference/symbols"),
        ("list_symbols", {"tradable_only": True}, "GET", "/api/v1/symbols"),
        ("get_reference", {"kind": "risk"}, "GET", "/api/v1/reference/risk"),
        ("get_reference", {}, "GET", "/api/v1/reference"),
        ("get_company", {"symbol": "BRK.B"}, "GET", "/api/v1/companies/BRK.B"),
        ("get_book", {"symbol": "AAPL"}, "GET", "/api/v1/book/AAPL"),
        ("get_news", {}, "GET", "/api/v1/news"),
        ("get_trades", {}, "GET", "/api/v1/history/trades"),
        ("get_price_history", {}, "GET", "/api/v1/history/daily"),
        (
            "get_price_history",
            {"symbol": "AAPL", "interval": "intraday"},
            "GET",
            "/api/v1/history/price-snapshots",
        ),
        ("get_index_history", {}, "GET", "/api/v1/history/index-daily"),
        (
            "get_index_history",
            {"index_id": "EDU50", "interval": "intraday"},
            "GET",
            "/api/v1/history/index-snapshots",
        ),
        ("get_positions", {}, "GET", "/api/v1/positions"),
        ("list_orders", {}, "GET", "/api/v1/orders"),
        (
            "get_order",
            {"order_id": "O1", "timeline": True},
            "GET",
            "/api/v1/history/orders/O1",
        ),
        ("get_fills", {}, "GET", "/api/v1/history/fills"),
        ("place_order", ORDER, "POST", "/api/v1/orders"),
        ("amend_order", {"order_id": "O1", "price": 2.0}, "PATCH", "/api/v1/orders/O1"),
        (
            "replace_order",
            {"order_id": "O1", **ORDER},
            "POST",
            "/api/v1/orders/O1/replace",
        ),
        ("cancel_order", {"order_id": "O1"}, "DELETE", "/api/v1/orders/O1"),
        ("cancel_all", {}, "POST", "/api/v1/mass-cancel"),
        (
            "place_oco",
            {
                "oco_id": "AAPL-bracket-1",
                "symbol": "AAPL",
                "quantity": 1,
                "leg1": {"side": "SELL", "order_type": "LIMIT", "price": 2.0},
                "leg2": {"side": "SELL", "order_type": "STOP", "stop_price": 0.5},
            },
            "POST",
            "/api/v1/oco",
        ),
        (
            "cancel_oco",
            {"oco_id": "AAPL-bracket-1"},
            "DELETE",
            "/api/v1/oco/AAPL-bracket-1",
        ),
        ("place_combo", {"combo_id": "pair-1", "legs": []}, "POST", "/api/v1/combos"),
        ("cancel_combo", {"combo_id": "pair-1"}, "DELETE", "/api/v1/combos/pair-1"),
    ],
)
async def test_typed_tools_still_reach_their_endpoint(
    gateway: FakeGateway, tool: str, args: dict[str, Any], method: str, path: str
) -> None:
    async with Client(srv.server) as client:
        await call(client, "connect", api_key=KEY, stream=False)
        is_error, text = await call(client, tool, **args)
    assert not is_error, text
    assert any(
        r.method == method and r.url.raw_path.split(b"?")[0].decode() == path
        for r in gateway.requests
    ), [f"{r.method} {r.url.raw_path.decode()}" for r in gateway.requests]


async def test_stream_buffers_events_and_resends_subscriptions(
    gateway: FakeGateway,
) -> None:
    received: dict[str, list[dict[str, Any]]] = {"private": [], "market": []}
    market_socket: list[ServerConnection] = []

    async def handler(ws: ServerConnection) -> None:
        assert ws.request is not None
        feed = "private" if ws.request.path.endswith("/private") else "market"
        auth = json.loads(await ws.recv())
        if auth.get("api_key") != KEY:
            await ws.close(1008)
            return
        await ws.send(json.dumps({"type": "authenticated"}))
        if feed == "private":
            await ws.send(
                json.dumps({"type": "order.fill", "data": {"symbol": "AAPL", "qty": 5}})
            )
        else:
            market_socket.append(ws)
        async for raw in ws:
            received[feed].append(json.loads(raw))

    async with serve(handler, "127.0.0.1", 0) as ws_server:
        port = ws_server.sockets[0].getsockname()[1]
        async with Client(srv.server) as client:
            await call(
                client, "connect", api_key=KEY, base_url=f"http://127.0.0.1:{port}"
            )
            _, page = await call(
                client,
                "get_events",
                feed="private",
                types=["order.fill"],
                wait_seconds=5,
            )
            assert [e["data"]["qty"] for e in page["events"]] == [5]

            await call(
                client, "stream_subscribe", channels=["trades"], symbols=["msft"]
            )
            for _ in range(50):
                if received["market"]:
                    break
                await asyncio.sleep(0.05)
            assert received["market"] == [
                {
                    "action": "subscribe",
                    "items": [{"symbols": ["MSFT"], "channels": ["trades"]}],
                }
            ]

            since = page["next_cursor"]
            await market_socket[0].send(
                json.dumps(
                    {
                        "type": "trade",
                        "topic": "trade.executed",
                        "data": {"symbol": "MSFT"},
                    }
                )
            )
            _, page = await call(
                client, "get_events", since=since, symbol="MSFT", wait_seconds=5
            )
            assert [e["type"] for e in page["events"]] == ["trade"]
            assert page["next_cursor"] > since

            _, empty = await call(client, "get_events", since=page["next_cursor"])
            assert empty["events"] == []


def test_catalog_matches_gateway_openapi_spec() -> None:
    if not (ROOT.parent / "spec" / "rest" / "openapi.json").exists():
        pytest.skip("not inside the EduMatcher repository")
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "sync_catalog.py"), "--check"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


# --- get_events: resets, drops and gaps (WP-MCP02) ---------------------------


def fill(stream_seq: int) -> dict[str, Any]:
    return {"type": "order.fill", "stream_seq": stream_seq, "data": {"qty": 1}}


def snapshot(stream_seq: int) -> dict[str, Any]:
    return {"type": "orders.snapshot", "stream_seq": stream_seq, "data": {}}


class ScriptedGateway:
    """A WebSocket gateway whose private socket plays one script per connection.

    The market socket only authenticates. A connection with no script left
    stays open and silent.
    """

    def __init__(self, scripts: list[list[dict[str, Any]]]) -> None:
        self.scripts = scripts

    async def __call__(self, ws: ServerConnection) -> None:
        assert ws.request is not None
        with contextlib.suppress(ConnectionClosed):
            json.loads(await ws.recv())
            await ws.send(json.dumps({"type": "authenticated"}))
            if ws.request.path.endswith("/private") and self.scripts:
                for event in self.scripts.pop(0):
                    await ws.send(json.dumps(event))
            await ws.wait_closed()


async def drain(client: Client, since: int, want: int) -> dict[str, Any]:
    """Poll until at least *want* private events are buffered after *since*."""
    page: dict[str, Any] = {}
    for _ in range(100):
        _, got = await call(
            client, "get_events", since=since, feed="private", limit=1000
        )
        page = dict(got)
        if len(page["events"]) >= want:
            return page
        await asyncio.sleep(0.02)
    return page


async def test_a_reconnect_does_not_hide_the_new_sessions_events(
    gateway: FakeGateway,
) -> None:
    script = [snapshot(0), *(fill(i) for i in range(1, 41))]
    second = [snapshot(40), *(fill(i) for i in range(41, 66))]
    async with serve(ScriptedGateway([script, second]), "127.0.0.1", 0) as ws_server:
        url = f"http://127.0.0.1:{ws_server.sockets[0].getsockname()[1]}"
        async with Client(srv.server) as client:
            await call(client, "connect", api_key=KEY, base_url=url)
            first = await drain(client, 0, 41)
            since = first["next_cursor"]
            await call(client, "connect", api_key=KEY, base_url=url)
            page = await drain(client, since, 26)
    fills = [e for e in page["events"] if e["type"] == "order.fill"]
    assert [e["stream_seq"] for e in fills] == list(range(41, 66))
    assert not page.get("cursor_reset")


async def test_a_cursor_from_an_earlier_process_starts_again(
    gateway: FakeGateway,
) -> None:
    async with serve(
        ScriptedGateway([[snapshot(0), fill(1), fill(2)]]), "127.0.0.1", 0
    ) as ws_server:
        url = f"http://127.0.0.1:{ws_server.sockets[0].getsockname()[1]}"
        async with Client(srv.server) as client:
            await call(client, "connect", api_key=KEY, base_url=url)
            await drain(client, 0, 3)
            _, page = await call(client, "get_events", since=10_000, feed="private")
    assert page["cursor_reset"] is True
    assert [e["type"] for e in page["events"]] == [
        "authenticated",
        "orders.snapshot",
        "order.fill",
        "order.fill",
    ]


async def test_dropped_events_are_reported(gateway: FakeGateway) -> None:
    script = [snapshot(0), *(fill(i) for i in range(1, 2500))]
    async with serve(ScriptedGateway([script]), "127.0.0.1", 0) as ws_server:
        url = f"http://127.0.0.1:{ws_server.sockets[0].getsockname()[1]}"
        async with Client(srv.server) as client:
            await call(client, "connect", api_key=KEY, base_url=url)
            for _ in range(200):
                _, status = await call(client, "stream_status")
                if status["feeds"]["private"]["buffered"] == 2000:
                    break
                await asyncio.sleep(0.02)
            await asyncio.sleep(0.2)
            _, lost = await call(client, "get_events", since=0, feed="private")
            newest = lost["next_cursor"]
            _, kept = await call(client, "get_events", since=newest - 5, feed="private")
    assert lost["dropped"] == ["private"]
    assert kept["dropped"] == []


async def test_a_private_stream_seq_jump_is_recorded_as_a_gap(
    gateway: FakeGateway,
) -> None:
    script = [snapshot(5), fill(6), fill(7), fill(10), fill(11)]
    async with serve(ScriptedGateway([script]), "127.0.0.1", 0) as ws_server:
        url = f"http://127.0.0.1:{ws_server.sockets[0].getsockname()[1]}"
        async with Client(srv.server) as client:
            await call(client, "connect", api_key=KEY, base_url=url)
            page = await drain(client, 0, 7)
    kinds = [(e["type"], e.get("stream_seq"), e.get("missed")) for e in page["events"]]
    assert kinds[1:] == [
        ("orders.snapshot", 5, None),
        ("order.fill", 6, None),
        ("order.fill", 7, None),
        ("stream.gap", None, 2),
        ("order.fill", 10, None),
        ("order.fill", 11, None),
    ]


@pytest.mark.parametrize("limit", [0, -1, 1001])
async def test_get_events_refuses_a_limit_out_of_range(
    gateway: FakeGateway, limit: int
) -> None:
    async with serve(ScriptedGateway([]), "127.0.0.1", 0) as ws_server:
        url = f"http://127.0.0.1:{ws_server.sockets[0].getsockname()[1]}"
        async with Client(srv.server) as client:
            await call(client, "connect", api_key=KEY, base_url=url)
            is_error, text = await call(client, "get_events", limit=limit)
            ok, _ = await call(client, "get_events", limit=1000)
    assert is_error and "limit" in text
    assert not ok


async def test_a_lower_stream_seq_is_a_restart_not_a_gap(gateway: FakeGateway) -> None:
    script = [snapshot(5), fill(6), fill(1), fill(2)]
    async with serve(ScriptedGateway([script]), "127.0.0.1", 0) as ws_server:
        url = f"http://127.0.0.1:{ws_server.sockets[0].getsockname()[1]}"
        async with Client(srv.server) as client:
            await call(client, "connect", api_key=KEY, base_url=url)
            page = await drain(client, 0, 5)
    assert "stream.gap" not in [e["type"] for e in page["events"]]


# --- combos carry leg risk (WP-MCP03) ----------------------------------------


async def test_the_combo_tool_describes_leg_risk() -> None:
    async with Client(srv.server) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    text = tools["place_combo"].description or ""
    assert "leg risk" in text
    assert "every leg fills" not in text and "none do" not in text


def test_the_order_ops_skill_describes_leg_risk() -> None:
    text = (ROOT / "skills" / "order-ops" / "SKILL.md").read_text()
    assert "leg risk" in text
    assert "Either every leg fills or none does" not in text
    assert "atomically" not in text


# --- a feed stops only on a refused key (WP-MCP04) ---------------------------


class RefusingGateway:
    """Private socket: the first *refusals* connections are refused with 1008.

    A refusal sends the gateway's error frame first, as `pm-api-gwy` does when
    the engine refuses the logon (`routers/ws.py`). Later connections are
    accepted and stay open.
    """

    def __init__(self, refusals: int, reason: str = "engine refused") -> None:
        self.refusals = refusals
        self.reason = reason
        self.private_connections = 0

    async def __call__(self, ws: ServerConnection) -> None:
        assert ws.request is not None
        with contextlib.suppress(ConnectionClosed):
            json.loads(await ws.recv())
            if ws.request.path.endswith("/private"):
                self.private_connections += 1
                if self.private_connections <= self.refusals:
                    await ws.send(
                        json.dumps({"type": "error", "data": {"message": self.reason}})
                    )
                    await ws.close(1008)
                    return
            await ws.send(json.dumps({"type": "authenticated"}))
            await ws.wait_closed()


async def private_status(client: Client) -> dict[str, Any]:
    _, status = await call(client, "stream_status")
    return dict(status["feeds"]["private"])


async def test_an_engine_refusal_is_retried_and_reported(
    gateway: FakeGateway,
) -> None:
    fake = RefusingGateway(refusals=1)
    async with serve(fake, "127.0.0.1", 0) as ws_server:
        url = f"http://127.0.0.1:{ws_server.sockets[0].getsockname()[1]}"
        async with Client(srv.server) as client:
            await call(client, "connect", api_key=KEY, base_url=url)
            seen_reason = False
            status: dict[str, Any] = {}
            for _ in range(200):
                status = await private_status(client)
                seen_reason |= "engine refused" in str(status["error"])
                if status["connected"]:
                    break
                await asyncio.sleep(0.02)
    assert seen_reason
    assert status["connected"] and fake.private_connections == 2


async def test_a_refused_key_stops_the_feed(gateway: FakeGateway) -> None:
    fake = RefusingGateway(refusals=100, reason="unknown API key")
    gateway.revoked = True  # the REST probe now answers 401
    async with serve(fake, "127.0.0.1", 0) as ws_server:
        url = f"http://127.0.0.1:{ws_server.sockets[0].getsockname()[1]}"
        async with Client(srv.server) as client:
            gateway.revoked = False
            await call(client, "connect", api_key=KEY, base_url=url)
            gateway.revoked = True
            for _ in range(100):
                status = await private_status(client)
                if status["error"]:
                    break
                await asyncio.sleep(0.02)
            await asyncio.sleep(1.5)  # longer than the first backoff
            status = await private_status(client)
    assert "API key refused" in str(status["error"])
    assert not status["connected"] and fake.private_connections == 1


async def test_an_unreachable_probe_keeps_the_feed_retrying(
    gateway: FakeGateway,
) -> None:
    fake = RefusingGateway(refusals=1)
    async with serve(fake, "127.0.0.1", 0) as ws_server:
        url = f"http://127.0.0.1:{ws_server.sockets[0].getsockname()[1]}"
        async with Client(srv.server) as client:
            await call(client, "connect", api_key=KEY, base_url=url)
            gateway.down = True
            status: dict[str, Any] = {}
            for _ in range(200):
                status = await private_status(client)
                if status["connected"]:
                    break
                await asyncio.sleep(0.02)
            gateway.down = False
    assert status["connected"] and fake.private_connections == 2


# --- read-only keys (WP-MCP05) -----------------------------------------------


async def test_a_read_only_key_connects(gateway: FakeGateway) -> None:
    async with Client(srv.server) as client:
        is_error, info = await call(client, "connect", api_key=READ_KEY, stream=False)
        assert not is_error, info
        _, me = await call(client, "whoami")
        is_error, _ = await call(client, "get_reference")
    assert info["identity"]["read_only"] is True
    assert me["read_only"] is True
    assert not is_error


async def test_a_read_only_session_refuses_order_tools(gateway: FakeGateway) -> None:
    async with Client(srv.server) as client:
        await call(client, "connect", api_key=READ_KEY, stream=False)
        before = len(gateway.requests)
        cases: list[tuple[str, dict[str, Any]]] = [
            ("place_order", ORDER),
            ("cancel_all", {}),
            ("call_api", {"method": "POST", "path": "/api/v1/orders", "body": {}}),
        ]
        for tool, args in cases:
            is_error, text = await call(client, tool, **args)
            assert is_error and "read-only" in text, (tool, text)
    assert len(gateway.requests) == before


async def test_a_bad_key_still_cannot_connect(gateway: FakeGateway) -> None:
    async with Client(srv.server) as client:
        is_error, text = await call(client, "connect", api_key="nope", stream=False)
    assert is_error and "401" in text


async def test_a_read_only_session_opens_no_private_feed(
    gateway: FakeGateway,
) -> None:
    fake = RefusingGateway(refusals=0)
    async with serve(fake, "127.0.0.1", 0) as ws_server:
        url = f"http://127.0.0.1:{ws_server.sockets[0].getsockname()[1]}"
        async with Client(srv.server) as client:
            await call(client, "connect", api_key=READ_KEY, base_url=url)
            await asyncio.sleep(0.3)
            _, status = await call(client, "stream_status")
    assert fake.private_connections == 0
    assert "read-only" in str(status["feeds"]["private"]["error"])


async def test_a_disabled_gateway_is_retried_not_dropped(
    gateway: FakeGateway,
) -> None:
    """WP-MCP04 follow-up: 403 ENGINE_AUTH is the engine refusing, not the key."""
    fake = RefusingGateway(refusals=1, reason="Gateway T01 is disabled")
    async with serve(fake, "127.0.0.1", 0) as ws_server:
        url = f"http://127.0.0.1:{ws_server.sockets[0].getsockname()[1]}"
        async with Client(srv.server) as client:
            await call(client, "connect", api_key=KEY, base_url=url)
            gateway.disabled = True
            status: dict[str, Any] = {}
            for _ in range(200):
                status = await private_status(client)
                if status["connected"]:
                    break
                await asyncio.sleep(0.02)
            gateway.disabled = False
    assert status["connected"] and fake.private_connections == 2


# --- index history and news can be paged (WP-MCP06) --------------------------


@pytest.mark.parametrize(
    ("args", "path"),
    [
        ({}, "/api/v1/history/index-daily"),
        (
            {"index_id": "EDU50", "interval": "intraday"},
            "/api/v1/history/index-snapshots",
        ),
    ],
)
async def test_index_history_passes_after(
    gateway: FakeGateway, args: dict[str, Any], path: str
) -> None:
    async with Client(srv.server) as client:
        await call(client, "connect", api_key=KEY, stream=False)
        is_error, text = await call(client, "get_index_history", after="c-42", **args)
    assert not is_error, text
    request = gateway.requests[-1]
    assert request.url.path == path
    assert request.url.params["after"] == "c-42"


async def test_news_passes_offset(gateway: FakeGateway) -> None:
    async with Client(srv.server) as client:
        await call(client, "connect", api_key=KEY, stream=False)
        is_error, text = await call(client, "get_news", offset=50)
    assert not is_error, text
    assert gateway.requests[-1].url.params["offset"] == "50"


# --- annotations and body fields (WP-MCP08) ----------------------------------


async def test_call_api_is_marked_destructive() -> None:
    async with Client(srv.server) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    annotations = tools["call_api"].annotations
    assert annotations is not None and annotations.destructive_hint is True


async def test_list_endpoints_shows_request_body_fields() -> None:
    async with Client(srv.server) as client:
        _, found = await call(client, "list_endpoints", search="orders")
    entry = next(
        e
        for e in found["endpoints"]
        if e["method"] == "POST" and e["path"] == "/api/v1/orders"
    )
    fields = {f["name"]: f for f in entry["body"]["fields"]}
    assert entry["body"]["schema"] == "OrderRequest"
    assert fields["symbol"]["required"] is True
    assert fields["symbol"]["type"] == "string"
    assert fields["side"]["type"] == "enum(BUY,SELL)"
    assert fields["price"]["required"] is False
    assert fields["quantity"]["description"]


async def test_list_endpoints_names_nested_array_items() -> None:
    async with Client(srv.server) as client:
        _, found = await call(client, "list_endpoints", search="combo")
    entry = next(e for e in found["endpoints"] if e["method"] == "POST")
    fields = {f["name"]: f for f in entry["body"]["fields"]}
    assert fields["legs"]["type"] == "array[ComboLegRequest]"
