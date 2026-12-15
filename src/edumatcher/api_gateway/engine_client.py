"""Async-friendly wrapper around the engine ZMQ PUSH/PUB sockets."""

from __future__ import annotations

import asyncio
import errno
import logging
import secrets
import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Callable

import zmq
from fastapi import HTTPException, status

from edumatcher.api_gateway.caches import TERMINAL_ORDER_STATUSES, SessionCaches
from edumatcher.api_gateway.market_cache import MarketDataCache, channel_for_topic
from edumatcher.api_gateway.events import (
    ADMIN_ACTION_PREFIX,
    COMMAND_TOPICS,
    ORDER_FILL_PREFIX,
    REPLY_PREFIXES,
    envelope,
    gateway_from_topic,
)
from edumatcher.models.ids import new_command_id
from edumatcher.messaging.bus import make_pusher, make_subscriber
from edumatcher.models.message import (
    decode,
    make_book_snapshot_request_msg,
    make_cancel_symbol_msg,
    make_circuit_breaker_halt_all_msg,
    make_circuit_breaker_resume_all_msg,
    make_combo_cancel_msg,
    make_combo_order_msg,
    make_force_uncross_msg,
    make_gateway_connect_msg,
    make_gateway_disconnect_msg,
    make_gateway_heartbeat_msg,
    make_gateway_kick_msg,
    make_gateways_request_msg,
    make_halt_status_request_msg,
    make_kill_switch_gateway_msg,
    make_kill_switch_global_msg,
    make_kill_switch_msg,
    make_oco_cancel_msg,
    make_oco_order_msg,
    make_order_amend_msg,
    make_order_cancel_msg,
    make_order_new_msg,
    make_orders_request_msg,
    make_position_request_msg,
    make_price_level_orders_request_msg,
    make_quote_bootstrap_request_msg,
    make_quote_cancel_msg,
    make_quote_legs_request_msg,
    make_quote_new_msg,
    make_reference_reload_msg,
    make_reference_request_msg,
    make_risk_state_request_msg,
    make_session_schedule_request_msg,
    make_session_state_request_msg,
    make_session_transition_msg,
    make_symbol_halt_msg,
    make_symbol_resume_msg,
    make_symbols_request_msg,
    make_volume_request_msg,
)
from edumatcher.models.generated.order import (
    PREFIX_ENGINE_TRACE,
    OrderAckRequest,
    topic_order_ack,
    topic_orders,
)
from edumatcher.models.order import Order
from edumatcher.models.price import register_tick_decimals
from edumatcher.models.generated.risk import topic_kill_switch_ack
from edumatcher.models.generated.session import (
    topic_session_transition_ack,
)
from edumatcher.models.generated.trade import TOPIC_TRADE_EXECUTED
from edumatcher.models.generated.system import (
    TOPIC_STARTUP_RECOVERY,
    match_gateway_bye,
    topic_gateway_auth,
    topic_gateways,
    topic_position_snapshot,
    topic_reference_reload_ack,
    topic_symbols,
)

log = logging.getLogger(__name__)
_DEBUG_SUMMARY_INTERVAL_SEC = 5.0
#: Most engine messages handed to the event loop in one callback.
_RECV_BATCH_MAX = 256


@dataclass
class _PendingWait:
    """A future waiting for a specific topic, optionally filtered by payload."""

    future: asyncio.Future[dict[str, Any]]
    match: dict[str, str] | None = field(default=None)
    #: Called as the waiter resolves, inside the event's own handling, so it
    #: sees the private streams exactly as of that event.
    on_resolve: Callable[[], None] | None = field(default=None)


class EngineClient:
    """Owns engine sockets, event fan-out, futures, and session caches."""

    def __init__(
        self,
        pull_addr: str,
        pub_addr: str,
        loop: asyncio.AbstractEventLoop,
        market_cache_sec: int = 60,
    ) -> None:
        self._loop = loop
        self._pull_addr = pull_addr
        self._pub_addr = pub_addr
        self._push = make_pusher(pull_addr)
        # Subscribing to all engine events keeps the gateway implementation easy
        # to reason about; filtering happens before events reach clients.
        self._sub = make_subscriber(pub_addr, "")
        self._running = False
        self._thread: threading.Thread | None = None
        #: Called on the event loop when the receive thread dies while it was
        #: meant to run; the app stops the server so the process exits
        #: non-zero rather than serving timeouts (C5).
        self.on_listener_failure: Callable[[], None] | None = None
        self._authenticated: set[str] = set()
        #: When each id was authenticated: a session probe judges only the
        #: ids held before it was sent (X81).
        self._authenticated_at: dict[str, float] = {}
        #: The session probes: unanswered ids and when they were sent. The
        #: prefix is this process's own, as pm-api-gwy runs one per listener.
        self._probe_prefix = f"API-PROBE-{secrets.token_hex(3)}-"
        self._probe_seq = 0
        self._probes: dict[str, float] = {}
        # Per-gateway locks prevent duplicate gateway_connect messages when
        # concurrent requests authenticate the same gateway simultaneously.
        self._auth_locks: dict[str, asyncio.Lock] = {}
        # A gateway_connect whose reply did not arrive in time, per gateway:
        # the engine may still accept it, and that accept is adopted (H3).
        self._late_auth: dict[str, asyncio.Future[dict[str, Any]]] = {}
        # There is deliberately no kill-switch lock here any more. One existed
        # because risk.kill_switch_ack carried no per-call identifier, so two
        # concurrent mass cancels for one gateway could consume each other's
        # ack; serialising them was the only safe option. The ack now echoes
        # command_id, so `match=` disambiguates them the way it always did for
        # the symbol-scoped acks, and the serialisation is unnecessary.
        # One shared last-price map behind every gateway's cache: a public
        # trade is market-wide, so folding it into each of N session caches
        # wrote the same number N times and made a broadcast cost O(sessions).
        self._market_prices: dict[str, float] = {}
        self._caches: dict[str, SessionCaches] = defaultdict(
            lambda: SessionCaches(last_prices=self._market_prices)
        )
        self._market_view = SessionCaches(last_prices=self._market_prices)
        self._sinks: dict[str, set[asyncio.Queue[dict[str, Any]]]] = defaultdict(set)
        self._market_data_sinks: set[asyncio.Queue[dict[str, Any]]] = set()
        # Optional per-sink admission test, applied before the event is queued
        # so a narrow subscriber's queue is not spent on traffic it will discard.
        self._market_data_filters: dict[
            asyncio.Queue[dict[str, Any]], Callable[[dict[str, Any]], bool]
        ] = {}
        # Latest-snapshot-per-topic plus a bounded trades tail, feeding the
        # snapshot/resume verbs on WS /api/v1/ws/market-data.
        self._market_cache = MarketDataCache(market_cache_sec)
        # ADMIN monitor sinks: every event across all gateways except public
        # market data, engine.trace and replies addressed to one gateway
        # (see _handle_event).
        self._admin_sinks: set[asyncio.Queue[dict[str, Any]]] = set()
        # Cache of resolved gateway roles (keyed by upper-cased gateway id).
        self._role_cache: dict[str, str] = {}
        self._pending: dict[str, list[_PendingWait]] = defaultdict(list)
        # Per-topic outbound sequence numbers — see _next_seq for why per topic.
        self._topic_seq: defaultdict[str, int] = defaultdict(int)
        # Per-gateway private-stream sequence — see _next_stream_seq.
        self._gateway_stream_seq: defaultdict[str, int] = defaultdict(int)
        # Plain counters, not _dbg_count: these must be readable in a normal
        # run, because they are the only server-side evidence of dropped events.
        self._dropped_events: defaultdict[str, int] = defaultdict(int)
        # Replies the engine did not send in time (health beacon, §8.5).
        self._engine_timeouts = 0
        self._debug_counts: defaultdict[str, int] = defaultdict(int)
        self._debug_last_summary = 0.0

    def _dbg_count(self, key: str, amount: int = 1) -> None:
        if not log.isEnabledFor(logging.DEBUG):
            return
        self._debug_counts[key] += amount
        self._flush_debug_summary()

    def _flush_debug_summary(self, force: bool = False) -> None:
        if not log.isEnabledFor(logging.DEBUG):
            return
        now = self._loop.time()
        if not force and now - self._debug_last_summary < _DEBUG_SUMMARY_INTERVAL_SEC:
            return
        if not self._debug_counts:
            self._debug_last_summary = now
            return
        summary = ", ".join(
            f"{key}={value}" for key, value in sorted(self._debug_counts.items())
        )
        log.debug("api_gateway engine flow summary: %s", summary)
        self._debug_counts.clear()
        self._debug_last_summary = now

    def start_listener(self) -> None:
        """Start the daemon thread that receives engine PUB events."""
        if self._running:
            return
        self._running = True
        self._debug_last_summary = self._loop.time()
        self._thread = threading.Thread(target=self._receive_loop, daemon=True)
        self._thread.start()
        log.info(
            "engine listener started (pull=%s pub=%s)",
            self._pull_addr,
            self._pub_addr,
        )

    def stop_listener(self) -> None:
        """Stop the receiver thread and close sockets."""
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=1.0)
        self._flush_debug_summary(force=True)
        self._push.close(linger=0)
        self._sub.close(linger=0)
        log.info("engine listener stopped")

    def active_gateways(self) -> set[str]:
        return set(self._authenticated)

    def probe_sessions(self) -> None:
        """Ask the engine which gateway ids it holds; the reply drops the ones
        it has lost (X81: a restart whose one-shot system.startup_recovery
        this process missed). Nothing to ask while no id is held."""
        now = time.monotonic()
        # A probe the engine never answered (it was down) is forgotten.
        self._probes = {pid: at for pid, at in self._probes.items() if now - at < 60.0}
        if not self._authenticated:
            return
        self._probe_seq += 1
        probe_id = f"{self._probe_prefix}{self._probe_seq}"
        self._probes[probe_id] = now
        self._send(make_gateways_request_msg(probe_id), require_engine=False)

    def _handle_session_probe(self, probe_id: str, payload: dict[str, Any]) -> None:
        sent_at = self._probes.pop(probe_id, None)
        if sent_at is None:
            return
        held = {
            str(g.get("id", "")).upper()
            for g in payload.get("gateways", [])
            if isinstance(g, dict) and g.get("connected")
        }
        lost = {
            gw
            for gw in self._authenticated
            if self._authenticated_at.get(gw, 0.0) < sent_at and gw not in held
        }
        if lost:
            log.warning(
                "the engine no longer holds %s; de-authenticating them",
                ", ".join(sorted(lost)),
            )
        self._authenticated -= lost

    def is_running(self) -> bool:
        """Return True if the SUB reader thread is active."""
        return self._running

    def _send(self, frames: list[bytes], *, require_engine: bool = True) -> None:
        """Forward *frames* to the engine, turning backpressure into a 503.

        ``make_pusher`` sets ``SNDTIMEO=0`` and ``IMMEDIATE=1``, so
        ``send_multipart`` raises ``zmq.Again`` when the engine is down, not
        yet connected, or slower than we are. Left unguarded that surfaced as
        a bare 500, which tells a client nothing: "the engine is busy, retry"
        and "the gateway has a bug" call for opposite responses. 503 with
        ``ENGINE_UNAVAILABLE`` mirrors what ALF already returns for the same
        condition.

        ``require_engine=False`` is for best-effort notifications — currently
        shutdown disconnects — where no engine to receive the message is the
        expected case, not an error.
        """
        if self._push.closed:
            return
        try:
            self._push.send_multipart(frames)
        except zmq.Again:
            pass
        except zmq.ZMQError as exc:
            # zmq.Again is a ZMQError subclass, but not every EAGAIN arrives
            # as one; ALF guards both and so must this.
            if exc.errno != errno.EAGAIN:
                raise
        else:
            return
        if not require_engine:
            return
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "error": {
                    "code": "ENGINE_UNAVAILABLE",
                    "message": "Engine unavailable: command not forwarded; retry shortly",
                }
            },
        )

    def report(self, frames: list[bytes]) -> None:
        """Forward a refusal record to the engine.

        Raises ``zmq.Again`` when the engine cannot take it, unlike
        ``_send``: ``RejectReporter`` then keeps the count for its next try.
        """
        if self._push.closed:
            return
        self._push.send_multipart(frames)

    def send_heartbeat(self, gateway_id: str) -> None:
        log.debug("engine heartbeat sent gateway_id=%s", gateway_id)
        self._send(make_gateway_heartbeat_msg(gateway_id), require_engine=False)

    def send_disconnect(
        self, gateway_id: str, reason: str, *, require_engine: bool = True
    ) -> None:
        self._send(
            make_gateway_disconnect_msg(gateway_id, reason),
            require_engine=require_engine,
        )

    async def authenticate(
        self, gateway_id: str, timeout: float = 3.0
    ) -> tuple[bool, str]:
        """Perform the engine gateway_connect handshake once per gateway id.

        Uses a per-gateway asyncio.Lock so that concurrent requests for the
        same unauthenticated gateway send exactly one gateway_connect message.
        Subsequent callers queue on the lock and short-circuit when they see
        the gateway already authenticated.
        """
        if gateway_id in self._authenticated:
            return True, ""
        if gateway_id not in self._auth_locks:
            self._auth_locks[gateway_id] = asyncio.Lock()
        async with self._auth_locks[gateway_id]:
            # Re-check after acquiring the lock; a concurrent caller may have
            # already completed authentication while we were waiting.
            if gateway_id in self._authenticated:
                return True, ""
            log.info(
                "auth handshake started gateway_id=%s timeout=%.2fs",
                gateway_id,
                timeout,
            )
            auth_key = topic_gateway_auth(gateway_id)
            stale = self._late_auth.pop(gateway_id, None)
            if stale is not None:
                # This attempt's waiter takes over: replies come FIFO, so the
                # earlier connect's late answer now resolves this one.
                self._drop_pending(auth_key, stale)
                stale.cancel()
            future = self._register_future(auth_key)
            try:
                self._send(make_gateway_connect_msg(gateway_id))
            except HTTPException:
                # The waiter is registered before the send because the SUB
                # reader runs in its own thread and could otherwise resolve
                # the reply before we were listening. Nothing will resolve
                # this one now, so drop it — otherwise clients retrying
                # against a down engine accumulate waiters indefinitely.
                self._drop_pending(auth_key, future)
                raise
            self._dbg_count("gateway_connect_sent")
            try:
                # Shielded: the waiter must outlive the timeout, because the
                # engine may have taken the connect and answer it later.
                payload = await asyncio.wait_for(asyncio.shield(future), timeout)
            except TimeoutError:
                self._engine_timeouts += 1
                log.warning("auth handshake timed out gateway_id=%s", gateway_id)
                self._await_late_accept(gateway_id, future)
                return False, "Engine authentication timed out"
            except asyncio.CancelledError:
                self._await_late_accept(gateway_id, future)
                raise
            accepted = bool(payload.get("accepted", False))
            reason = str(payload.get("reason", ""))
            log.info(
                "auth handshake completed gateway_id=%s accepted=%s reason=%s",
                gateway_id,
                accepted,
                reason or "-",
            )
            if accepted:
                self._authenticated.add(gateway_id)
                self._authenticated_at[gateway_id] = time.monotonic()
                # First beat now, so the engine starts counting from the moment
                # this ID is held rather than up to one interval later.
                self.send_heartbeat(gateway_id)
                await self._seed_symbols(gateway_id, timeout)
            return accepted, reason

    def _await_late_accept(
        self, gateway_id: str, future: asyncio.Future[dict[str, Any]]
    ) -> None:
        """Adopt an accept that arrives after its caller gave up (H3).

        The engine marks the session connected when it accepts. Ignoring a
        late accept left the id connected there but unknown here: never
        heartbeated, so never expired, and every later gateway_connect was
        refused as "already connected". Adopting it makes the next request
        succeed.
        """
        self._late_auth[gateway_id] = future

        def _on_reply(done: asyncio.Future[dict[str, Any]]) -> None:
            if self._late_auth.get(gateway_id) is done:
                del self._late_auth[gateway_id]
            if done.cancelled() or not done.result().get("accepted", False):
                return
            log.warning("late engine accept adopted gateway_id=%s", gateway_id)
            self._authenticated.add(gateway_id)
            self._authenticated_at[gateway_id] = time.monotonic()
            self.send_heartbeat(gateway_id)
            self._send(make_symbols_request_msg(gateway_id), require_engine=False)

        future.add_done_callback(_on_reply)

    async def _seed_symbols(self, gateway_id: str, timeout: float) -> None:
        """Request the symbols snapshot and wait for it, briefly.

        The request that triggered authentication goes on to the readiness
        gate (SYMBOLS_NOT_READY), so without the wait a cold gateway refused
        its first order. Best-effort: the engine accepted the handshake, so
        the gateway *is* authenticated, and a slow or lost reply must not
        fail it.
        """
        topic = topic_symbols(gateway_id)
        future = self._register_future(topic)
        self._send(make_symbols_request_msg(gateway_id), require_engine=False)
        self._dbg_count("symbols_request_sent")
        try:
            await asyncio.wait_for(future, timeout=timeout)
        except TimeoutError:
            self._drop_pending(topic, future)
            log.warning("symbols snapshot not received gateway_id=%s", gateway_id)

    def _register_future(
        self,
        key: str,
        match: dict[str, str] | None = None,
        on_resolve: Callable[[], None] | None = None,
    ) -> asyncio.Future[dict[str, Any]]:
        future: asyncio.Future[dict[str, Any]] = self._loop.create_future()
        self._pending[key].append(
            _PendingWait(future=future, match=match, on_resolve=on_resolve)
        )
        self._dbg_count("futures_registered")
        return future

    def _drop_pending(self, key: str, future: asyncio.Future[dict[str, Any]]) -> None:
        """Remove a waiter that will never be resolved."""
        pending = self._pending.get(key)
        if pending is None:
            return
        self._pending[key] = [w for w in pending if w.future is not future]
        if not self._pending[key]:
            del self._pending[key]

    async def await_topic(self, key: str, timeout: float) -> dict[str, Any]:
        """Wait for the next event on *key* (any payload)."""
        return await self.await_event(key, match=None, timeout=timeout)

    async def await_event(
        self, key: str, match: dict[str, str] | None, timeout: float
    ) -> dict[str, Any]:
        """Wait for an event on *key* whose payload matches *match* fields."""
        future = self._register_future(key, match=match)
        try:
            return await asyncio.wait_for(future, timeout=timeout)
        except TimeoutError as exc:
            # asyncio.wait_for cancels the inner future on timeout.  Remove it
            # from _pending so cancelled futures do not accumulate if the engine
            # never sends the matching topic.
            self._drop_pending(key, future)
            self._engine_timeouts += 1
            raise TimeoutError(f"Timed out waiting for {key}") from exc

    def _resolve_pending(self, topic: str, payload: dict[str, Any]) -> None:
        """Resolve waiters on *topic* with *payload*.

        Waiters with an explicit ``match`` only ever consume events whose
        payload satisfies that filter, so distinct match values (e.g.
        different ``order_id``s) are already correctly disambiguated and can
        all resolve off the same incoming event.

        Waiters with ``match=None`` accept *any* payload on the topic. A
        single event must not resolve more than one such waiter — two
        concurrent callers awaiting the same unfiltered topic (e.g. two
        admin calls whose ack carries no per-call identifier) are logically
        separate requests, and handing both of them the same reply would
        silently answer the second caller with the first caller's result.
        Instead, at most the oldest still-pending match=None waiter consumes
        this event (FIFO); any others keep waiting for a subsequent event on
        the same topic.
        """
        waiters = self._pending.get(topic)
        if not waiters:
            return
        remaining: list[_PendingWait] = []
        resolved_unmatched = False
        for waiter in waiters:
            if waiter.future.done():
                continue
            if waiter.match is not None:
                if all(str(payload.get(k, "")) == v for k, v in waiter.match.items()):
                    self._resolve(waiter, payload)
                else:
                    remaining.append(waiter)
            elif not resolved_unmatched:
                self._resolve(waiter, payload)
                resolved_unmatched = True
            else:
                remaining.append(waiter)
        if remaining:
            self._pending[topic] = remaining
        else:
            del self._pending[topic]

    @staticmethod
    def _resolve(waiter: _PendingWait, payload: dict[str, Any]) -> None:
        waiter.future.set_result(payload)
        if waiter.on_resolve is not None:
            waiter.on_resolve()

    async def private_snapshot(
        self,
        gateway_id: str,
        queue: asyncio.Queue[dict[str, Any]],
        timeout: float,
    ) -> tuple[int, dict[str, Any]]:
        """The ``orders.snapshot`` of *gateway_id*, from the engine (H1).

        Returns ``(stream_seq, data)``: the caller's orders, positions and
        quote legs as of private-stream position ``stream_seq``. Raises
        ``TimeoutError`` when the engine does not answer.

        This process's cache only knows what it has seen since it started:
        after a gateway restart it reported no orders and no positions while
        the engine still held both. So the engine is asked. *queue* is the
        caller's private sink, registered before this call; every event in it
        up to the cut is consumed here, and the rest stays for the live
        stream.

        The cut is the ``order.orders`` reply: it is a private event with a
        ``stream_seq``, so every live event numbered above it is newer than
        the snapshot. Positions are asked for first, because the engine
        answers one sender's requests in order, and the fills between the
        position snapshot and the cut are added to it. The position waiter
        observes rather than consumes (``match={}``), so a concurrent
        ``GET /positions`` cannot move it past the cut. Cached terminal
        orders are kept: the engine lists resting orders only.
        """
        orders_topic = topic_orders(gateway_id)
        positions_topic = topic_position_snapshot(gateway_id)
        positions_at: list[int] = []
        positions_future = self._register_future(
            positions_topic,
            match={},
            on_resolve=lambda: positions_at.append(
                self._gateway_stream_seq[gateway_id]
            ),
        )
        try:
            self.request_position(gateway_id)
            self.request_orders(gateway_id)
        except HTTPException:
            self._drop_pending(positions_topic, positions_future)
            raise
        deadline = self._loop.time() + timeout
        passed: list[dict[str, Any]] = []
        try:
            while True:
                event = await asyncio.wait_for(
                    queue.get(), deadline - self._loop.time()
                )
                if (
                    event.get("topic") == orders_topic
                    and positions_at
                    and event["stream_seq"] > positions_at[0]
                ):
                    break
                passed.append(event)
            positions_reply = positions_future.result()
        except TimeoutError as exc:
            self._drop_pending(positions_topic, positions_future)
            self._engine_timeouts += 1
            raise TimeoutError(f"Timed out waiting for {orders_topic}") from exc
        stream_seq = int(event["stream_seq"])
        positions: dict[str, int] = {}
        for entry in positions_reply.get("positions", []):
            positions[str(entry["symbol"])] = int(entry["net_qty"])
        for fill in passed:
            if fill["stream_seq"] <= positions_at[0] or not str(
                fill.get("topic", "")
            ).startswith(ORDER_FILL_PREFIX):
                continue
            data = fill["data"]
            sign = {"BUY": 1, "SELL": -1}.get(str(data.get("side", "")), 0)
            symbol = str(data.get("symbol", ""))
            positions[symbol] = positions.get(symbol, 0) + sign * int(
                data.get("fill_qty", 0) or 0
            )
        resting = [
            {**row, "order_id": row["id"], "client_tag": row.get("client_tag")}
            for row in event["data"].get("orders", [])
        ]
        resting_ids = {row["order_id"] for row in resting}
        cache = self._caches[gateway_id]
        finished = [
            order
            for order_id, order in cache.orders.items()
            if order_id not in resting_ids
            and order.get("status") in TERMINAL_ORDER_STATUSES
        ]
        return stream_seq, {
            "orders": resting + finished,
            "positions": {sym: qty for sym, qty in positions.items() if qty},
            "quote_legs": list(cache.quote_legs.values()),
        }

    def _receive_loop(self) -> None:
        poller = zmq.Poller()
        poller.register(self._sub, zmq.POLLIN)
        try:
            while self._running:
                try:
                    ready = dict(poller.poll(timeout=200))
                    self._dbg_count("poll_cycles")
                except zmq.ZMQError as exc:
                    if exc.errno != errno.EINTR:
                        raise
                    continue
                if self._sub not in ready:
                    continue
                # Drain what is already queued and hand it over in one call.
                # call_soon_threadsafe per message wrote to the loop's wakeup
                # pipe and took the GIL hand-off once per event, which at the
                # open burst (~6k msgs/s) was a cost of its own on a loop
                # already short of CPU. The cap keeps one batch from holding
                # the loop for long.
                batch: list[tuple[str, dict[str, Any]]] = []
                while len(batch) < _RECV_BATCH_MAX:
                    try:
                        frames = self._sub.recv_multipart(zmq.NOBLOCK)
                    except zmq.Again:
                        break
                    try:
                        batch.append(decode(frames))
                    except Exception as exc:
                        self._dbg_count("decode_errors")
                        log.warning("Dropping malformed engine PUB message: %s", exc)
                if batch:
                    self._dbg_count("pub_messages", len(batch))
                    self._loop.call_soon_threadsafe(self._handle_events, batch)
        except Exception:
            # Still meant to run, so not a stop_listener() closing the
            # sockets under it: the process can no longer reach the engine.
            if self._running:
                log.exception("engine listener died; stopping pm-api-gwy")
                # Before the callback, not only in ``finally``: whoever it
                # wakes must already see is_running() False.
                self._running = False
                if self.on_listener_failure is not None:
                    self._loop.call_soon_threadsafe(self.on_listener_failure)
        finally:
            self._flush_debug_summary(force=True)
            # Ensure is_running()/`/healthz` reflect reality even if this thread
            # exits on an unrecoverable error instead of a clean stop.
            self._running = False

    def _next_seq(self, topic: str) -> int:
        """Monotonic sequence number for *topic*, starting at 1.

        Per **topic**, not per connection or per stream, and that choice is
        forced by how clients subscribe. A market-data client filters down to
        the symbols and channels it cares about, so a connection-wide counter
        would arrive with holes wherever an event was filtered out — every
        subscriber would see permanent phantom gaps and no subscriber could
        distinguish those from real loss. Per-topic numbering is contiguous
        for anyone receiving that topic at all, which is the only property
        that makes gap detection usable. (Same reasoning as the per-topic
        sequence on the engine's own PUB socket.)
        """
        seq = self._topic_seq[topic] + 1
        self._topic_seq[topic] = seq
        return seq

    def _next_stream_seq(self, gateway_id: str) -> int:
        """Monotonic sequence across *all* of one gateway's private events.

        Market data cannot have this: subscribers filter, so a stream-wide
        counter would show phantom gaps. ``/api/v1/ws/private`` applies no
        filtering at all — a client receives every topic for its gateway — so
        a single counter is contiguous there, and one counter is markedly
        easier to check than one per topic.

        Both numbers are emitted. ``seq`` stays per-topic so the two sockets
        share one meaning for that field; ``stream_seq`` is the private
        stream's own.
        """
        seq = self._gateway_stream_seq[gateway_id] + 1
        self._gateway_stream_seq[gateway_id] = seq
        return seq

    def stream_seq(self, gateway_id: str) -> int:
        """The last private-stream sequence issued for *gateway_id*."""
        return self._gateway_stream_seq[gateway_id]

    def _record_drop(self, sink: str, event: dict[str, Any]) -> None:
        """Account for an event that could not be queued.

        The sink queues are bounded and written with ``put_nowait``, so a
        consumer slower than the feed loses events. That is the correct
        trade-off — one slow browser must not stall the gateway — but it was
        previously counted only through ``_dbg_count``, which is gated on
        DEBUG being enabled. In a normal run the loss was therefore invisible
        from both ends: the client had no sequence to check and the operator
        had no counter to read. Both halves of that are now fixed.
        """
        self._dropped_events[sink] += 1
        total = self._dropped_events[sink]
        # Log the first drop per sink immediately, then back off geometrically:
        # a saturated consumer would otherwise produce one line per event.
        if total == 1 or total % 100 == 0:
            log.warning(
                "%s sink full — dropped event (topic=%s, %d dropped on this sink). "
                "A client is slower than the feed; it can detect this from the "
                "per-topic seq gap.",
                sink,
                event.get("topic", "?"),
                total,
            )

    def _handle_events(self, batch: list[tuple[str, dict[str, Any]]]) -> None:
        """Apply one receive-thread batch, in order.

        Each event is isolated as it was when every event was its own loop
        callback: one that raises is logged and the rest of the batch still
        runs.
        """
        for topic, payload in batch:
            try:
                self._handle_event(topic, payload)
            except Exception:
                log.exception("engine event %s failed in the gateway", topic)

    def _handle_event(self, topic: str, payload: dict[str, Any]) -> None:
        self._dbg_count("events_handled")
        self._resolve_pending(topic, payload)
        if topic == TOPIC_STARTUP_RECOVERY:
            # The engine restarted and rebuilt its session table from its
            # journal, which does not include live gateway connections. Every
            # id we believe is connected is stale: forget them all, so the
            # next request re-runs gateway_connect instead of being refused
            # as "not connected" for the rest of this process's life (P4).
            # Same contract as the ALF and BALF gateways (K11).
            if self._authenticated:
                log.warning(
                    "engine restart: de-authenticating %s",
                    ", ".join(sorted(self._authenticated)),
                )
            self._authenticated.clear()
            # Roles change only through the engine config and a restart.
            self._role_cache.clear()
        if topic.startswith(topic_gateways(self._probe_prefix)):
            self._handle_session_probe(topic.rsplit(".", 1)[-1], payload)
            return
        bye_gateway = match_gateway_bye(topic)
        if bye_gateway is not None:
            # The engine closed this session (an admin disconnect, or a missed
            # heartbeat). Forget it, so the next request re-authenticates
            # rather than being refused as "not connected" indefinitely.
            self._authenticated.discard(bye_gateway)
        if topic.startswith(REPLY_PREFIXES):
            # The answer to one gateway's request (or its admin command's
            # ack), already handed to the waiter above. It is nobody's
            # private event and no market data: fanning it out tested it
            # against every market-data filter and queued it on every admin
            # monitor, where nothing renders it (P3).
            self._dbg_count("reply_handled")
            return
        if topic in COMMAND_TOPICS:
            # A client's own request, re-published by the engine for the audit
            # trail. It is nobody's market data and it is not addressed to the
            # gateway that sent it, so it goes no further here. Dropped before
            # _resolve_pending's siblings below rather than after, because the
            # market-data branch at the bottom is a *fallthrough*: any topic
            # with no gateway suffix lands there, and order.new has none.
            self._dbg_count("command_echo_dropped")
            return
        if topic.startswith(ADMIN_ACTION_PREFIX):
            # Admin-monitor-only: must reach neither the initiating gateway's
            # own private stream nor market data, so it bypasses both branches
            # below rather than relying on gateway_from_topic() returning None
            # (which would otherwise fall into the market-data branch and leak
            # to every subscriber).
            event = envelope(topic, payload, seq=self._next_seq(topic))
            for queue in list(self._admin_sinks):
                if self._try_put(queue, event):
                    self._dbg_count("admin_sink_events")
                else:
                    self._dbg_count("admin_sink_drops")
                    self._record_drop("admin", event)
            return
        gateway_id = gateway_from_topic(topic)
        # Sequenced once per event, so every sink that receives it agrees on
        # the number. Assigned before fan-out and regardless of whether any
        # sink accepts it — a dropped event still consumes its sequence
        # number, which is precisely what makes the gap detectable.
        seq = self._next_seq(topic)
        if gateway_id is not None:
            self._dbg_count("gateway_scoped_events")
            cache = self._caches[gateway_id]
            cache.apply(topic, payload)
            self._register_tick_metadata(payload)
            event = envelope(
                topic, payload, seq=seq, stream_seq=self._next_stream_seq(gateway_id)
            )
            for queue in list(self._sinks.get(gateway_id, set())):
                if self._try_put(queue, event):
                    self._dbg_count("gateway_sink_events")
                else:
                    self._dbg_count("gateway_sink_drops")
                    self._record_drop("private", event)
        else:
            self._dbg_count("market_data_events")
            if topic == TOPIC_TRADE_EXECUTED:
                # Lands in the shared last-price map; one apply covers every
                # session, present and future. It is the only public topic
                # SessionCaches.apply acts on, so nothing else is folded into
                # the per-gateway caches: the loop over every cache that used
                # to sit here was a no-op for book/depth/trace and cost
                # O(gateways) per event.
                self._market_view.apply(topic, payload)
            event = envelope(topic, payload, seq=seq)
            # Retain latest snapshot / recent trade tail so a (re)subscribing
            # or gap-detecting client can be served without waiting for the
            # next live tick.
            self._market_cache.record(event)
            # engine.trace is audit-only: no market-data client can subscribe to
            # it, so queueing it only crowds out events that can be delivered.
            sinks = (
                ()
                if topic.startswith(PREFIX_ENGINE_TRACE)
                else list(self._market_data_sinks)
            )
            for queue in sinks:
                accepts = self._market_data_filters.get(queue)
                if accepts is not None and not accepts(event):
                    continue
                if self._try_put(queue, event):
                    self._dbg_count("market_data_sink_events")
                else:
                    self._dbg_count("market_data_sink_drops")
                    self._record_drop("market_data", event)
        # The ADMIN monitor feed sees every event regardless of routing branch,
        # except public market data (an ADMIN has /ws/market-data for that)
        # and the audit-only engine.trace. Together they were about half the
        # feed and no monitor renders them; under a burst they were what
        # overflowed the queue. Whole topics are skipped, so the per-topic
        # seq a monitor checks stays contiguous.
        if channel_for_topic(topic) is not None or topic.startswith(
            PREFIX_ENGINE_TRACE
        ):
            return
        for queue in list(self._admin_sinks):
            if self._try_put(queue, event):
                self._dbg_count("admin_sink_events")
            else:
                self._dbg_count("admin_sink_drops")
                self._record_drop("admin", event)

    @staticmethod
    def _try_put(queue: asyncio.Queue[dict[str, Any]], event: dict[str, Any]) -> bool:
        try:
            queue.put_nowait(event)
            return True
        except asyncio.QueueFull:
            return False

    @staticmethod
    def _register_tick_metadata(payload: dict[str, Any]) -> None:
        # This read `symbol_meta[sym]["tick_decimals"]`, and no producer has
        # ever sent that key — the engine sent `tick_size` under a separate
        # `symbol_meta` map, so the registration below has never fired. The
        # field exists now and this is the first time it does anything.
        entries = payload.get("symbols")
        if not isinstance(entries, list):
            return
        for entry in entries:
            if isinstance(entry, dict) and "tick_decimals" in entry:
                register_tick_decimals(
                    str(entry.get("symbol", "")), int(entry["tick_decimals"])
                )

    def add_sink(self, gateway_id: str, queue: asyncio.Queue[dict[str, Any]]) -> None:
        self._sinks[gateway_id].add(queue)

    def remove_sink(
        self, gateway_id: str, queue: asyncio.Queue[dict[str, Any]]
    ) -> None:
        self._sinks[gateway_id].discard(queue)

    def add_market_data_sink(
        self,
        queue: asyncio.Queue[dict[str, Any]],
        accepts: Callable[[dict[str, Any]], bool] | None = None,
    ) -> None:
        self._market_data_sinks.add(queue)
        if accepts is not None:
            self._market_data_filters[queue] = accepts

    def remove_market_data_sink(self, queue: asyncio.Queue[dict[str, Any]]) -> None:
        self._market_data_sinks.discard(queue)
        self._market_data_filters.pop(queue, None)

    @property
    def market_cache(self) -> MarketDataCache:
        """The market-data snapshot/resume cache (see ``market_cache.py``)."""
        return self._market_cache

    def add_admin_sink(self, queue: asyncio.Queue[dict[str, Any]]) -> None:
        self._admin_sinks.add(queue)

    def remove_admin_sink(self, queue: asyncio.Queue[dict[str, Any]]) -> None:
        self._admin_sinks.discard(queue)

    @property
    def dropped_events(self) -> dict[str, int]:
        """Events discarded per sink because a consumer could not keep up."""
        return dict(self._dropped_events)

    @property
    def engine_timeouts(self) -> int:
        """Engine replies awaited in vain since start."""
        return self._engine_timeouts

    def get_caches(self, gateway_id: str) -> SessionCaches:
        return self._caches[gateway_id]

    def evict_terminal_orders(self, retention_sec: int) -> int:
        """Sweep every gateway's cache. Returns the number of orders dropped."""
        return sum(
            cache.evict_terminal_orders(retention_sec)
            for cache in list(self._caches.values())
        )

    def all_orders(
        self,
        *,
        symbol: str | None = None,
        gateway_id: str | None = None,
        status: str | None = None,
        working: bool = False,
    ) -> list[dict[str, Any]]:
        """Every cached order across every gateway, tagged with its owner.

        `_caches` accumulates an entry for each gateway whose events pass
        through, so the cross-gateway view an admin needs is already here —
        it just was not reachable. `gateway_id` is added on the way out
        because the order payloads themselves do not carry it; it is the
        dictionary key.

        The optional filters compare case-insensitively and are applied
        *before* the copy. The cache holds every terminal order for
        `order_retention_sec` — about 200k at the open burst — and the admin
        monitor's gap resync asks for the few thousand working ones every
        10 s while the gateway is overloaded, so copying everything and
        filtering afterwards was the expensive half of the call.

        ``working=True``, or a status that is not terminal, reads only the
        working orders through each cache's ``live`` index: the cost is the
        live orders, not the terminal ones retained beside them (P1, P2).
        """
        wanted_symbol = symbol.upper() if symbol else None
        wanted_gateway = gateway_id.upper() if gateway_id else None
        wanted_status = status.upper() if status else None
        live_only = working or (
            wanted_status is not None and wanted_status not in TERMINAL_ORDER_STATUSES
        )
        out: list[dict[str, Any]] = []
        for gid, cache in self._caches.items():
            if wanted_gateway is not None and gid.upper() != wanted_gateway:
                continue
            orders = (
                [cache.orders[order_id] for order_id in cache.live]
                if live_only
                else cache.orders.values()
            )
            for order in orders:
                if (
                    wanted_symbol is not None
                    and str(order.get("symbol", "")).upper() != wanted_symbol
                ):
                    continue
                if (
                    wanted_status is not None
                    and str(order.get("status", "")).upper() != wanted_status
                ):
                    continue
                out.append({**order, "gateway_id": gid})
        return out

    def send_new_order(self, order: Order) -> None:
        self._send(make_order_new_msg(order.to_dict()))

    def send_cancel(
        self, order_id: str, gateway_id: str, request_tag: str | None = None
    ) -> None:
        self._send(make_order_cancel_msg(order_id, gateway_id, request_tag=request_tag))

    def send_amend(
        self,
        order_id: str,
        gateway_id: str,
        price: float | None,
        qty: int | None,
        request_tag: str | None = None,
    ) -> None:
        self._send(
            make_order_amend_msg(
                order_id,
                gateway_id,
                price=price,
                qty=qty,
                request_tag=request_tag,
            )
        )

    async def await_cancel_or_amend_outcome(
        self,
        *,
        success_topic: str,
        gateway_id: str,
        order_id: str,
        request: OrderAckRequest,
        request_tag: str | None,
        timeout: float,
    ) -> dict[str, Any]:
        """Wait for a cancel or amend to resolve, racing success against reject.

        `order.cancelled`/`order.amended` is the success outcome. A rejected
        cancel or amend instead publishes `order.ack accepted=false` — the
        same topic a rejected *new* order uses, told apart by its `request`
        (*request* is ``"CANCEL"`` or ``"AMEND"``). A caller that only
        awaited *success_topic* would time out on every rejected cancel or
        amend instead of reporting it. Matched on `request_tag` too when the
        client set one, so two tagged requests against one order each get
        their own outcome. Mirrors IndexClient.request_history's two-topic
        race.
        """
        reject_topic = topic_order_ack(gateway_id)
        success_match = {"order_id": order_id}
        reject_match = {"order_id": order_id, "accepted": "False", "request": request}
        if request_tag is not None:
            success_match["request_tag"] = reject_match["request_tag"] = request_tag
        success_future = self._register_future(success_topic, match=success_match)
        reject_future = self._register_future(reject_topic, match=reject_match)
        try:
            done, pending = await asyncio.wait(
                {success_future, reject_future},
                timeout=timeout,
                return_when=asyncio.FIRST_COMPLETED,
            )
        finally:
            # Always drop both waiters once one resolves (or on timeout) so a
            # slow/duplicate reply never resolves a future we've already
            # abandoned or lands in _pending indefinitely.
            self._drop_pending(success_topic, success_future)
            self._drop_pending(reject_topic, reject_future)
        for future in pending:
            future.cancel()
        if not done:
            raise TimeoutError(f"Timed out waiting for {success_topic}")
        return done.pop().result()

    def send_combo(self, payload: dict[str, Any]) -> None:
        self._send(make_combo_order_msg(payload))

    def send_combo_cancel(
        self, combo_id: str, gateway_id: str, request_tag: str = ""
    ) -> None:
        self._send(make_combo_cancel_msg(combo_id, gateway_id, request_tag=request_tag))

    def send_oco(self, payload: dict[str, Any]) -> None:
        self._send(make_oco_order_msg(payload))

    def send_oco_cancel(
        self, oco_id: str, gateway_id: str, request_tag: str = ""
    ) -> None:
        self._send(make_oco_cancel_msg(oco_id, gateway_id, request_tag=request_tag))

    def send_quote(self, payload: dict[str, Any]) -> None:
        self._send(make_quote_new_msg(payload))

    def send_quote_cancel(
        self, gateway_id: str, symbol: str, request_tag: str = ""
    ) -> None:
        self._send(make_quote_cancel_msg(gateway_id, symbol, request_tag=request_tag))

    def send_mass_cancel(
        self, gateway_id: str, symbol: str = "", command_id: str = ""
    ) -> None:
        self._send(make_kill_switch_msg(gateway_id, symbol, command_id=command_id))

    async def send_and_await_kill_switch(
        self, gateway_id: str, symbol: str, timeout: float
    ) -> dict[str, Any]:
        """Send a mass-cancel/kill-switch request and await its own ack.

        The ack now echoes ``command_id``, so concurrent mass cancels for one
        gateway are told apart by ``match=`` exactly as the symbol-scoped
        halt/resume/cancel acks already were. That replaced a per-gateway
        ``asyncio.Lock`` whose only purpose was to stop two in-flight requests
        consuming each other's ack — a correctness fix that also removes the
        serialisation it imposed.
        """
        command_id = new_command_id()
        self.send_mass_cancel(gateway_id, symbol, command_id=command_id)
        return await self.await_event(
            topic_kill_switch_ack(gateway_id),
            match={"command_id": command_id},
            timeout=timeout,
        )

    async def send_and_await_session_transition(
        self, gateway_id: str, to_state: str, timeout: float
    ) -> dict[str, Any]:
        """Request a session transition and await the engine's verdict.

        Without this the endpoint was fire-and-forget: the engine discards a
        request outright when sessions are disabled or the state is unknown,
        and the caller saw nothing at all.
        """
        command_id = new_command_id()
        topic = topic_session_transition_ack(gateway_id)
        future = self._register_future(topic, match={"command_id": command_id})
        try:
            self._send(
                make_session_transition_msg(
                    to_state, command_id=command_id, gateway_id=gateway_id
                )
            )
        except HTTPException:
            self._drop_pending(topic, future)
            raise
        try:
            return await asyncio.wait_for(future, timeout=timeout)
        except TimeoutError as exc:
            self._drop_pending(topic, future)
            raise TimeoutError(f"Timed out waiting for {topic}") from exc

    async def send_and_await_reference_reload(
        self, gateway_id: str, timeout: float
    ) -> dict[str, Any]:
        """Request a reference-data reload and await the engine's verdict.

        Mirrors send_and_await_session_transition: fire-and-forget would
        leave a rejected reload (e.g. the symbol set changed) indistinguishable
        from a slow one.
        """
        command_id = new_command_id()
        topic = topic_reference_reload_ack(gateway_id)
        future = self._register_future(topic, match={"command_id": command_id})
        try:
            self._send(make_reference_reload_msg(gateway_id, command_id))
        except HTTPException:
            self._drop_pending(topic, future)
            raise
        try:
            return await asyncio.wait_for(future, timeout=timeout)
        except TimeoutError as exc:
            self._drop_pending(topic, future)
            raise TimeoutError(f"Timed out waiting for {topic}") from exc

    def request_orders(self, gateway_id: str) -> None:
        self._send(make_orders_request_msg(gateway_id))

    def request_symbols(self, gateway_id: str) -> None:
        self._send(make_symbols_request_msg(gateway_id))

    def request_reference(self, gateway_id: str) -> None:
        self._send(make_reference_request_msg(gateway_id))

    def request_book_snapshot(self, symbol: str) -> None:
        """Ask the engine to republish ``book.<symbol>`` now.

        The engine publishes a book only when it changes, so a symbol that has
        been quiet since before this gateway subscribed has nothing in the
        market-data cache. Best effort: the answer arrives as an ordinary
        ``book`` event, and an unreachable engine simply leaves the cache cold.
        """
        self._send(make_book_snapshot_request_msg(symbol), require_engine=False)

    def request_session(self, gateway_id: str) -> None:
        self._send(make_session_state_request_msg(gateway_id))

    def request_quote_bootstrap(self, gateway_id: str, symbol: str = "") -> None:
        self._send(make_quote_bootstrap_request_msg(gateway_id, symbol))

    def request_quote_legs(
        self, gateway_id: str, symbol: str = "", show: str = "ALL"
    ) -> None:
        self._send(make_quote_legs_request_msg(gateway_id, symbol, show))

    def request_position(self, gateway_id: str) -> None:
        """Ask the engine what *gateway_id* (any gateway, not just the
        caller's own) is holding -- the same system.position_request /
        system.position_snapshot.<gateway_id> pair pm-alf-console's
        POS|GW= and pm-alf-gwy's POS|GW= already use."""
        self._send(make_position_request_msg(gateway_id))

    # ------------------------------------------------------------------
    # ADMIN-persona commands (all map to existing engine topics)
    # ------------------------------------------------------------------

    def send_session_transition(self, to_state: str) -> None:
        self._send(make_session_transition_msg(to_state))

    def send_symbol_halt(
        self,
        gateway_id: str,
        symbol: str,
        level: str | None = None,
        note: str = "",
        command_id: str = "",
    ) -> None:
        self._send(
            make_symbol_halt_msg(
                gateway_id, symbol, level=level, note=note, command_id=command_id
            )
        )

    def send_symbol_resume(
        self, gateway_id: str, symbol: str, note: str = "", command_id: str = ""
    ) -> None:
        self._send(
            make_symbol_resume_msg(gateway_id, symbol, note=note, command_id=command_id)
        )

    def send_cancel_symbol(
        self, gateway_id: str, symbol: str, note: str = "", command_id: str = ""
    ) -> None:
        self._send(
            make_cancel_symbol_msg(gateway_id, symbol, note=note, command_id=command_id)
        )

    def send_kill_switch_gateway(
        self,
        gateway_id: str,
        target_gateway_id: str,
        note: str = "",
        command_id: str = "",
        *,
        symbol: str = "",
        quotes_only: bool = False,
    ) -> None:
        self._send(
            make_kill_switch_gateway_msg(
                gateway_id,
                target_gateway_id,
                note=note,
                command_id=command_id,
                symbol=symbol,
                quotes_only=quotes_only,
            )
        )

    def send_halt_all(self, gateway_id: str) -> None:
        self._send(make_circuit_breaker_halt_all_msg(gateway_id))

    def send_resume_all(self, gateway_id: str) -> None:
        self._send(make_circuit_breaker_resume_all_msg(gateway_id))

    def send_force_uncross(
        self,
        gateway_id: str,
        symbol: str,
        *,
        price: float | None,
        dry_run: bool,
        note: str,
        command_id: str,
    ) -> None:
        self._send(
            make_force_uncross_msg(
                gateway_id,
                symbol,
                price=price,
                dry_run=dry_run,
                note=note,
                command_id=command_id,
            )
        )

    def request_price_level_orders(
        self, gateway_id: str, symbol: str, price: float | None
    ) -> None:
        self._send(make_price_level_orders_request_msg(gateway_id, symbol, price))

    def request_volume(self, gateway_id: str) -> None:
        self._send(make_volume_request_msg(gateway_id))

    def send_kill_switch_global(
        self, gateway_id: str, note: str = "", command_id: str = ""
    ) -> None:
        self._send(
            make_kill_switch_global_msg(gateway_id, note=note, command_id=command_id)
        )

    def send_gateway_kick(
        self,
        gateway_id: str,
        target_gateway_id: str,
        note: str = "",
        command_id: str = "",
    ) -> None:
        self._send(
            make_gateway_kick_msg(
                gateway_id, target_gateway_id, note=note, command_id=command_id
            )
        )

    def send_gateway_disconnect(self, gateway_id: str, reason: str = "") -> None:
        self.send_disconnect(gateway_id, reason)

    def request_gateways(self, gateway_id: str) -> None:
        self._send(make_gateways_request_msg(gateway_id))

    def request_session_schedule(self, gateway_id: str) -> None:
        self._send(make_session_schedule_request_msg(gateway_id))

    def request_halt_status(self, gateway_id: str) -> None:
        self._send(make_halt_status_request_msg(gateway_id))

    def request_risk_state(self, gateway_id: str) -> None:
        self._send(make_risk_state_request_msg(gateway_id))

    async def resolve_role(self, gateway_id: str, timeout: float) -> str:
        """Resolve a gateway's ParticipantRole from the engine gateways reply.

        The API credential store does not carry role, so it is resolved from
        the engine and cached until the engine restarts. An unanswered lookup
        raises ``503 ENGINE_UNAVAILABLE`` and is not cached: it grants nothing,
        so admin gating still fails closed, but it is not a verdict. It is
        ENGINE_UNAVAILABLE, not ENGINE_TIMEOUT, because the lookup comes
        before the caller's own command, so nothing was sent; clients read
        ENGINE_TIMEOUT on a write as "sent, outcome unknown". Answering
        ``"TRADER"`` instead told an ADMIN it was not one, put a false
        ``ROLE_DENIED`` in the audit trail and narrowed its clearing reads to
        its own gateway in a ``200`` (C2).
        """
        gid = gateway_id.upper()
        cached = self._role_cache.get(gid)
        if cached is not None:
            return cached
        self.request_gateways(gid)
        try:
            reply = await self.await_topic(topic_gateways(gid), timeout)
        except TimeoutError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail={
                    "error": {
                        "code": "ENGINE_UNAVAILABLE",
                        "message": f"Engine did not confirm the role of {gid} "
                        "in time; nothing was sent. Retry shortly",
                    }
                },
            ) from exc
        role = "TRADER"
        gateways = reply.get("gateways", [])
        if isinstance(gateways, list):
            for entry in gateways:
                if isinstance(entry, dict) and str(entry.get("id", "")).upper() == gid:
                    role = str(entry.get("role", "TRADER"))
                    break
        self._role_cache[gid] = role
        return role
