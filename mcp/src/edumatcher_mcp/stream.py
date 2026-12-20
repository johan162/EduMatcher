"""Background WebSocket readers that buffer events for polling by the agent.

Two sockets per session: ``/ws/private`` (own order lifecycle: acks, fills,
cancels) and ``/ws/market-data`` (subscribed public channels plus the
always-on session, circuit-breaker and news channels). Each event gets a local,
monotonically increasing ``cursor`` so an agent can ask "what happened since I
last looked". A new session continues from the previous session's cursor, so a
cursor an agent kept across a reconnect still sees every new event. Private and
market events are kept in separate bounded buffers so a burst of market data
cannot evict the agent's own fills; what a full buffer evicts is reported by
``dropped``. On the private feed a jump in the gateway's contiguous
``stream_seq`` is recorded as a ``stream.gap`` event.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from collections import deque
from collections.abc import Awaitable, Callable
from typing import Any

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed

log = logging.getLogger(__name__)

FEEDS = {"private": "/api/v1/ws/private", "market": "/api/v1/ws/market-data"}
CHANNELS = ("book", "trades", "depth", "auction")
_SYMBOL_IN_TOPIC = ("book", "depth", "auction", "auction.indicative")


def event_symbol(event: dict[str, Any]) -> str | None:
    data = event.get("data")
    if isinstance(data, dict) and data.get("symbol"):
        return str(data["symbol"]).upper()
    topic = event.get("topic")
    if (
        event.get("type") in _SYMBOL_IN_TOPIC
        and isinstance(topic, str)
        and "." in topic
    ):
        return topic.rsplit(".", 1)[1].upper()
    return None


class EventStream:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        capacity: int = 2000,
        start: int = 0,
        key_valid: Callable[[], Awaitable[bool]] | None = None,
        private: bool = True,
    ) -> None:
        """*key_valid* answers whether the gateway still accepts the API key.

        The gateway closes a socket with 1008 both for an unknown key and when
        the engine refuses a valid key's logon, which can clear; the probe
        tells them apart. Without one, every 1008 stops the feed. With
        *private* false (a read-only key, which the gateway refuses there) only
        the market feed runs.
        """
        self._ws_base = "ws" + base_url.rstrip("/").removeprefix("http")
        self._key_valid = key_valid
        self._private = private
        self._api_key = api_key
        self._buffers: dict[str, deque[dict[str, Any]]] = {
            feed: deque(maxlen=capacity) for feed in FEEDS
        }
        self._cursor = start
        #: Per feed, the cursor of the newest event its full buffer evicted.
        self._evicted: dict[str, int] = dict.fromkeys(FEEDS, start)
        self._changed = asyncio.Condition()
        self._sockets: dict[str, ClientConnection | None] = dict.fromkeys(FEEDS)
        self._errors: dict[str, str | None] = dict.fromkeys(FEEDS)
        self._subscriptions: set[tuple[str, str]] = set()
        self._tasks: list[asyncio.Task[None]] = []

    def start(self) -> None:
        feeds = [feed for feed in FEEDS if self._private or feed != "private"]
        if not self._private:
            self._errors["private"] = "not opened: the API key is read-only"
        self._tasks = [asyncio.create_task(self._run(feed)) for feed in feeds]

    async def close(self) -> None:
        for task in self._tasks:
            task.cancel()
        for task in self._tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        self._tasks = []

    async def _record(self, feed: str, event: dict[str, Any]) -> None:
        async with self._changed:
            buffer = self._buffers[feed]
            if len(buffer) == buffer.maxlen:
                self._evicted[feed] = buffer[0]["cursor"]
            self._cursor += 1
            buffer.append({"cursor": self._cursor, "feed": feed, **event})
            self._changed.notify_all()

    async def _record_private(
        self, event: dict[str, Any], last: int | None
    ) -> int | None:
        """Record a private event; return the stream position it leaves.

        ``stream_seq`` is contiguous on one connection, from the snapshot on: a
        jump means the gateway dropped events for this socket. A lower number
        is a gateway restart, not a gap.
        """
        seq = event.get("stream_seq")
        if not isinstance(seq, int) or event.get("type") == "authenticated":
            await self._record("private", event)
            return last
        if (
            event.get("type") != "orders.snapshot"
            and last is not None
            and seq > last + 1
        ):
            await self._record(
                "private",
                {
                    "type": "stream.gap",
                    "after_stream_seq": last,
                    "missed": seq - last - 1,
                },
            )
        await self._record("private", event)
        return seq

    async def _run(self, feed: str) -> None:
        delay = 1.0
        while True:
            refusal: str | None = None
            try:
                async with connect(self._ws_base + FEEDS[feed]) as ws:
                    await ws.send(json.dumps({"api_key": self._api_key}))
                    last_seq: int | None = None
                    async for raw in ws:
                        event = json.loads(raw)
                        if not isinstance(event, dict):
                            continue
                        if event.get("type") == "error":
                            data = event.get("data")
                            if isinstance(data, dict) and data.get("message"):
                                refusal = str(data["message"])
                        elif event.get("type") == "authenticated":
                            # Connected only once the gateway accepted the key;
                            # subscriptions made meanwhile are in the set.
                            delay = 1.0
                            self._errors[feed] = None
                            self._sockets[feed] = ws
                            if feed == "market" and self._subscriptions:
                                await ws.send(
                                    json.dumps(
                                        self._control("subscribe", self._subscriptions)
                                    )
                                )
                        if feed == "private":
                            last_seq = await self._record_private(event, last_seq)
                        else:
                            await self._record(feed, event)
            except asyncio.CancelledError:
                raise
            except ConnectionClosed as exc:
                if exc.rcvd is not None and exc.rcvd.code == 1008:
                    reason = refusal or "closed with 1008 (policy violation)"
                    self._sockets[feed] = None
                    if self._key_valid is None or not await self._key_valid():
                        self._errors[feed] = f"API key refused by the gateway: {reason}"
                        return
                    self._errors[feed] = f"refused by the gateway: {reason}; retrying"
                else:
                    self._errors[feed] = f"connection closed: {exc}"
            except Exception as exc:  # network errors: keep retrying
                self._errors[feed] = f"{type(exc).__name__}: {exc}"
            self._sockets[feed] = None
            await self._record(
                feed, {"type": "stream.reconnecting", "error": self._errors[feed]}
            )
            await asyncio.sleep(delay)
            delay = min(delay * 2, 10.0)

    @staticmethod
    def _control(action: str, pairs: set[tuple[str, str]]) -> dict[str, Any]:
        items = [
            {"symbols": [symbol], "channels": [channel]}
            for symbol, channel in sorted(pairs)
        ]
        return {"action": action, "items": items}

    async def subscribe(
        self, symbols: list[str], channels: list[str], *, remove: bool = False
    ) -> None:
        pairs = {
            (s.upper() if s != "*" else "*", c)
            for s in symbols or ["*"]
            for c in channels
        }
        if remove:
            self._subscriptions -= pairs
        else:
            self._subscriptions |= pairs
        ws = self._sockets["market"]
        if ws is not None:
            await ws.send(
                json.dumps(
                    self._control("unsubscribe" if remove else "subscribe", pairs)
                )
            )

    def events(
        self,
        since: int = 0,
        *,
        feed: str | None = None,
        types: list[str] | None = None,
        symbol: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        merged = [
            e
            for name, buffer in self._buffers.items()
            if feed is None or name == feed
            for e in buffer
            if e["cursor"] > since
        ]
        merged.sort(key=lambda e: e["cursor"])
        if types:
            merged = [e for e in merged if e.get("type") in types]
        if symbol:
            merged = [e for e in merged if event_symbol(e) == symbol.upper()]
        return merged[:limit]

    async def wait(self, since: int, timeout: float) -> None:
        deadline = time.monotonic() + timeout
        async with self._changed:
            while self._cursor <= since:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self._changed.wait(), remaining)

    def dropped(self, since: int, feed: str | None = None) -> list[str]:
        """The feeds whose full buffer evicted events with a cursor above *since*."""
        return [
            name
            for name in FEEDS
            if (feed is None or name == feed) and self._evicted[name] > since
        ]

    @property
    def cursor(self) -> int:
        return self._cursor

    def status(self) -> dict[str, Any]:
        return {
            "cursor": self._cursor,
            "feeds": {
                feed: {
                    "connected": self._sockets[feed] is not None,
                    "buffered": len(self._buffers[feed]),
                    "error": self._errors[feed],
                }
                for feed in FEEDS
            },
            "subscriptions": [
                {"symbol": s, "channel": c} for s, c in sorted(self._subscriptions)
            ],
            "always_on": ["session", "circuit_breaker", "news"],
        }
