from __future__ import annotations

import asyncio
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

from edumatcher_mcp import server as srv

KEY = "secret-key"
ROOT = Path(__file__).resolve().parents[1]


class FakeGateway:
    """Records REST requests and answers like the API gateway would."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.headers.get("Authorization") != f"Bearer {KEY}":
            return httpx.Response(401, json={"detail": "invalid API key"})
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
