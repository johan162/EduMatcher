from __future__ import annotations

import logging
import socket
import time
from collections import deque

import pytest
import zmq

from edumatcher.alf_gwy.config import AlfGatewayConfig
from edumatcher.alf_gwy.gateway import AlfGateway, ClientSession
from edumatcher.alf_gwy.protocol import parse_alf_line
from edumatcher.messaging import bus as bus_mod
from edumatcher.models.message import decode, encode
from tests.conftest import opened


class _FakePush:
    def __init__(self) -> None:
        self.sent: list[list[bytes]] = []
        self.closed = False

    def send_multipart(self, frames: list[bytes]) -> None:
        self.sent.append(frames)

    def close(self) -> None:
        self.closed = True


class _ClosedFakePush(_FakePush):
    def __init__(self) -> None:
        super().__init__()
        self.closed = True

    def send_multipart(self, frames: list[bytes]) -> None:
        _ = frames
        raise zmq.ZMQError()


class _EagainFakePush(_FakePush):
    def send_multipart(self, frames: list[bytes]) -> None:
        _ = frames
        raise zmq.Again()


class _FakeSub:
    def __init__(self) -> None:
        self.closed = False
        self._queue: deque[list[bytes]] = deque()
        self.ops: list[tuple[int, bytes]] = []

    def setsockopt(self, op: int, value: bytes) -> None:
        self.ops.append((op, value))

    def poll(self, timeout: int = 0) -> int:
        _ = timeout
        return 1 if self._queue else 0

    def recv_multipart(self) -> list[bytes]:
        return self._queue.popleft()

    def close(self) -> None:
        self.closed = True


class _ErrorSub:
    def __init__(self, err_no: int) -> None:
        self._err_no = err_no
        self.closed = False

    def poll(self, timeout: int = 0) -> int:
        _ = timeout
        return 1

    def recv_multipart(self) -> list[bytes]:
        raise zmq.ZMQError(self._err_no)

    def close(self) -> None:
        self.closed = True


@pytest.fixture()
def gateway(monkeypatch: pytest.MonkeyPatch) -> AlfGateway:
    fake_push = _FakePush()
    fake_sub = _FakeSub()

    monkeypatch.setattr(
        "edumatcher.alf_gwy.gateway.make_pusher", lambda _addr: fake_push
    )
    monkeypatch.setattr(
        "edumatcher.alf_gwy.gateway.make_subscriber",
        lambda _addr, *_topics, **_kw: fake_sub,
    )

    cfg = AlfGatewayConfig(
        bind_address="127.0.0.1",
        port=5565,
        max_commands_per_second=1,
        gateway_roles=(("TRADER01", "TRADER"), ("MM01", "MARKET_MAKER")),
    )
    gw = AlfGateway(cfg)
    gw._push = fake_push
    gw._sub = fake_sub
    return gw


def _make_session() -> tuple[ClientSession, socket.socket]:
    left, right = map(opened, socket.socketpair())
    left.setblocking(False)
    right.setblocking(False)
    session = ClientSession(sock=left, addr=("local", 0))
    session.rate_tokens = 100.0
    session.rate_updated = time.monotonic()
    return session, right


def test_requires_hello_first(gateway: AlfGateway) -> None:
    session, peer = _make_session()
    gateway._handle_client_line(session, "SYMBOLS")

    assert session.closing is True
    assert session.out_queue
    frame = parse_alf_line(session.out_queue[0].decode("utf-8"))
    assert frame.command == "ERR"
    assert frame.fields["CODE"] == "AUTH_REQUIRED"
    peer.close()


def test_ping_requires_hello_first(gateway: AlfGateway) -> None:
    session, peer = _make_session()
    gateway._handle_client_line(session, "PING")

    assert session.closing is True
    assert session.out_queue
    frame = parse_alf_line(session.out_queue[0].decode("utf-8"))
    assert frame.command == "ERR"
    assert frame.fields["CODE"] == "AUTH_REQUIRED"
    peer.close()


def test_duplicate_gateway_id_is_rejected(gateway: AlfGateway) -> None:
    session, peer = _make_session()
    gateway._active_gateway_sessions["TRADER01"] = 99

    gateway._handle_client_line(session, "HELLO|CLIENT=BOT|PROTO=ALF1|ID=TRADER01")

    assert session.closing is True
    frame = parse_alf_line(session.out_queue[0].decode("utf-8"))
    assert frame.fields["CODE"] == "GATEWAY_ALREADY_CONNECTED"
    peer.close()


def test_hello_then_auth_success_sends_welcome(gateway: AlfGateway) -> None:
    session, peer = _make_session()
    gateway._clients[session.sock.fileno()] = session

    gateway._handle_client_line(session, "HELLO|CLIENT=BOT|PROTO=ALF1|ID=TRADER01")
    assert session.auth_pending is True

    gateway._handle_gateway_auth("TRADER01", {"accepted": True})
    assert session.authenticated is True
    assert session.role == "TRADER"

    frame = parse_alf_line(session.out_queue[0].decode("utf-8"))
    assert frame.command == "WELCOME"
    assert frame.fields["ID"] == "TRADER01"
    peer.close()


def test_lowercase_hello_id_still_authenticates_as_uppercase(
    gateway: AlfGateway,
) -> None:
    session, peer = _make_session()
    gateway._clients[session.sock.fileno()] = session

    gateway._handle_client_line(session, "HELLO|CLIENT=BOT|PROTO=ALF1|ID=trader01")
    gateway._handle_gateway_auth("TRADER01", {"accepted": True})

    assert session.authenticated is True
    assert session.gateway_id == "TRADER01"
    peer.close()


def test_startup_subscribes_every_gateway_scoped_reply_by_prefix(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A per-session SUBSCRIBE sent just before the request it answers races
    # the engine's reply; every reply family must be covered from startup.
    topics: list[str] = []

    def _capture(_addr: str, *subscribed: str, **_kw: object) -> _FakeSub:
        topics.extend(subscribed)
        return _FakeSub()

    monkeypatch.setattr(
        "edumatcher.alf_gwy.gateway.make_pusher", lambda _a: _FakePush()
    )
    monkeypatch.setattr("edumatcher.alf_gwy.gateway.make_subscriber", _capture)
    AlfGateway(AlfGatewayConfig(bind_address="127.0.0.1", port=5565))

    for prefix in (
        "system.gateway_auth.",
        "system.symbols.",
        "system.quote_legs.",
        "system.quote_bootstrap.",
        "system.session_status.",
        "system.position_snapshot.",
        "order.ack.",
        "order.fill.",
        "order.cancelled.",
        "order.expired.",
        "order.amended.",
        "order.orders.",
        "oco.ack.",
        "oco.cancelled.",
    ):
        assert prefix in topics, prefix


def test_auth_makes_no_per_session_subscription(gateway: AlfGateway) -> None:
    session, peer = _make_session()
    gateway._clients[session.sock.fileno()] = session

    gateway._handle_client_line(session, "HELLO|CLIENT=BOT|PROTO=ALF1|ID=MM01")
    gateway._handle_gateway_auth("MM01", {"accepted": True})

    fake_sub = gateway._sub
    assert isinstance(fake_sub, _FakeSub)
    assert session.authenticated is True
    assert fake_sub.ops == []
    peer.close()


def test_engine_refused_auth_does_not_emit_gateway_disconnect(
    gateway: AlfGateway,
) -> None:
    session, peer = _make_session()
    gateway._clients[session.sock.fileno()] = session

    gateway._handle_client_line(session, "HELLO|CLIENT=BOT|PROTO=ALF1|ID=TRADER01")
    assert session.connect_emitted is True

    gateway._handle_gateway_auth(
        "TRADER01", {"accepted": False, "reason": "already connected"}
    )
    fake_push = gateway._push
    assert isinstance(fake_push, _FakePush)
    fake_push.sent.clear()

    gateway._disconnect(session, reason="peer_closed")

    assert not fake_push.sent
    peer.close()


def test_engine_heartbeat_sent_once_per_interval(gateway: AlfGateway) -> None:
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    gateway._clients[session.sock.fileno()] = session
    fake_push = gateway._push
    assert isinstance(fake_push, _FakePush)
    fake_push.sent.clear()

    gateway._send_engine_heartbeats_if_due()
    gateway._send_engine_heartbeats_if_due()

    assert [f[0].decode("utf-8") for f in fake_push.sent] == [
        "system.gateway_heartbeat"
    ]
    # The engine frees a dead gateway's IDs after three missed beats.
    assert decode(fake_push.sent[0])[1]["interval_sec"] == 5
    peer.close()


def test_quote_rejected_for_non_market_maker(gateway: AlfGateway) -> None:
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    session.role = "TRADER"
    session.rate_tokens = 10.0

    gateway._handle_client_line(
        session,
        "QUOTE|SYM=AAPL|BID=1|ASK=2|BID_QTY=1|ASK_QTY=1",
    )

    assert session.out_queue
    frame = parse_alf_line(session.out_queue[0].decode("utf-8"))
    assert frame.fields["CODE"] == "ROLE_DENIED"
    peer.close()


def test_rate_limited_after_first_command(gateway: AlfGateway) -> None:
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    session.role = "TRADER"
    session.rate_tokens = 1.0

    gateway._handle_client_line(session, "SYMBOLS")
    gateway._handle_client_line(session, "ORDERS")

    assert len(session.out_queue) == 1
    frame = parse_alf_line(session.out_queue[0].decode("utf-8"))
    assert frame.command == "ERR"
    assert frame.fields["CODE"] == "RATE_LIMITED"
    peer.close()


def test_invalid_combo_type_is_invalid_value(gateway: AlfGateway) -> None:
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    session.role = "TRADER"
    session.rate_tokens = 10.0

    gateway._handle_client_line(
        session,
        "NEW|TYPE=COMBO|COMBO_ID=spread|COMBO_TYPE=BAD|LEG_COUNT=2|"
        "LEG0.SYM=AAPL|LEG0.SIDE=BUY|LEG0.QTY=1|LEG0.PRICE=1|"
        "LEG1.SYM=MSFT|LEG1.SIDE=SELL|LEG1.QTY=1|LEG1.PRICE=2",
    )

    assert session.out_queue
    frame = parse_alf_line(session.out_queue[0].decode("utf-8"))
    assert frame.command == "ERR"
    assert frame.fields["CODE"] == "INVALID_VALUE"
    assert "COMBO_TYPE" in frame.fields["DETAIL"]
    peer.close()


def test_amend_and_cancel_forward_request_tag(gateway: AlfGateway) -> None:
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    session.role = "TRADER"
    session.rate_tokens = 10.0

    gateway._handle_client_line(session, "AMEND|ID=ORD1|QTY=2|RTAG=RT-AMD-001")
    session.rate_tokens = 10.0
    gateway._handle_client_line(session, "CANCEL|ID=ORD1|RTAG=RT-CXL-001")

    fake_push = gateway._push
    assert isinstance(fake_push, _FakePush)
    amend_topic, amend_payload = decode(fake_push.sent[-2])
    cancel_topic, cancel_payload = decode(fake_push.sent[-1])
    assert amend_topic == "order.amend"
    assert amend_payload["request_tag"] == "RT-AMD-001"
    assert cancel_topic == "order.cancel"
    assert cancel_payload["request_tag"] == "RT-CXL-001"
    peer.close()


def test_amend_and_cancel_forward_the_order_id_unchanged(
    gateway: AlfGateway,
) -> None:
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    session.role = "TRADER"
    session.rate_tokens = 10.0
    order_id = "28e03c65479ad4e0dbdb05b7d9b9b498"

    gateway._handle_client_line(session, f"AMEND|ID={order_id}|PRICE=11.00")
    session.rate_tokens = 10.0
    gateway._handle_client_line(session, f"CANCEL|ID={order_id}")

    fake_push = gateway._push
    assert isinstance(fake_push, _FakePush)
    _, amend_payload = decode(fake_push.sent[-2])
    _, cancel_payload = decode(fake_push.sent[-1])
    assert amend_payload["order_id"] == order_id
    assert cancel_payload["order_id"] == order_id
    peer.close()


def test_new_forwards_client_tag(gateway: AlfGateway) -> None:
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    session.role = "TRADER"
    session.rate_tokens = 10.0
    gateway._symbols_snapshot_loaded = True
    gateway._known_symbols = {"AAPL"}

    gateway._handle_client_line(
        session,
        "NEW|SYM=AAPL|SIDE=BUY|TYPE=LIMIT|QTY=2|PRICE=100|TAG=T1-LM001-001",
    )

    fake_push = gateway._push
    assert isinstance(fake_push, _FakePush)
    topic, payload = decode(fake_push.sent[-1])
    assert topic == "order.new"
    assert payload["client_tag"] == "T1-LM001-001"
    peer.close()


def test_new_oco_and_combo_forward_client_tag(gateway: AlfGateway) -> None:
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    session.role = "TRADER"
    session.rate_tokens = 10.0
    gateway._symbols_snapshot_loaded = True
    gateway._known_symbols = {"AAPL", "MSFT"}

    gateway._handle_client_line(
        session,
        "NEW|TYPE=OCO|OCO_ID=O1|SYM=AAPL|QTY=2|TAG=OCO-TAG|"
        "LEG1_SIDE=SELL|LEG1_TYPE=LIMIT|LEG1_PRICE=101|"
        "LEG2_SIDE=SELL|LEG2_TYPE=STOP|LEG2_STOP=99",
    )
    session.rate_tokens = 10.0
    gateway._handle_client_line(
        session,
        "NEW|TYPE=COMBO|COMBO_ID=C1|COMBO_TYPE=AON|LEG_COUNT=2|TAG=COMBO-TAG|"
        "LEG0.SYM=AAPL|LEG0.SIDE=BUY|LEG0.QTY=1|LEG0.PRICE=100|"
        "LEG1.SYM=MSFT|LEG1.SIDE=SELL|LEG1.QTY=1|LEG1.PRICE=200",
    )

    fake_push = gateway._push
    assert isinstance(fake_push, _FakePush)
    oco_topic, oco_payload = decode(fake_push.sent[-2])
    combo_topic, combo_payload = decode(fake_push.sent[-1])
    assert oco_topic == "order.oco"
    assert oco_payload["client_tag"] == "OCO-TAG"
    assert combo_topic == "order.combo"
    assert combo_payload["client_tag"] == "COMBO-TAG"


def test_combo_legs_carry_their_own_symbols_tick_scale(gateway: AlfGateway) -> None:
    """WP-API16: every ALF combo leg was stamped tick_decimals=2, so a leg on a
    4-decimal instrument told readers of the wire record the wrong scale for
    its ticks. REST already sent the symbol's own."""
    from edumatcher.models.price import clear_tick_registry, register_tick_decimals

    clear_tick_registry()
    register_tick_decimals("AAPL", 2)
    register_tick_decimals("EURUSD", 4)
    try:
        session, peer = _make_session()
        session.authenticated = True
        session.gateway_id = "TRADER01"
        session.role = "TRADER"
        session.rate_tokens = 10.0
        gateway._symbols_snapshot_loaded = True
        gateway._known_symbols = {"AAPL", "EURUSD"}
        gateway._handle_client_line(
            session,
            "NEW|TYPE=COMBO|COMBO_ID=C4|LEG_COUNT=2|"
            "LEG0.SYM=AAPL|LEG0.SIDE=BUY|LEG0.QTY=1|LEG0.PRICE=100|"
            "LEG1.SYM=EURUSD|LEG1.SIDE=SELL|LEG1.QTY=1|LEG1.PRICE=1.0850",
        )
        fake_push = gateway._push
        assert isinstance(fake_push, _FakePush)
        _, payload = decode(fake_push.sent[-1])
        legs = {leg["symbol"]: leg for leg in payload["legs"]}
        assert legs["AAPL"]["tick_decimals"] == 2
        assert (legs["EURUSD"]["tick_decimals"], legs["EURUSD"]["price_ticks"]) == (
            4,
            10850,
        )
        peer.close()
    finally:
        clear_tick_registry()


def test_new_oco_leg_prices_are_ticks_on_the_wire(gateway: AlfGateway) -> None:
    """LEG1_PRICE/LEG1_STOP/LEG2_STOP must reach the engine as *_ticks.

    The gateway converts each leg field with ``self._ticks`` but used to store
    the result under the display-value key (``price``, ``stop_price``,
    ``trail_offset``) instead of the engine's expected ``*_ticks`` key. The
    engine's OCO handler only reads the ``*_ticks`` keys, so every leg price,
    stop, or trail was silently dropped and the leg was then rejected as
    missing its required price/stop.
    """
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    session.role = "TRADER"
    session.rate_tokens = 10.0
    gateway._symbols_snapshot_loaded = True
    gateway._known_symbols = {"AAPL"}

    gateway._handle_client_line(
        session,
        "NEW|TYPE=OCO|OCO_ID=O2|SYM=AAPL|QTY=2|"
        "LEG1_SIDE=SELL|LEG1_TYPE=STOP_LIMIT|LEG1_PRICE=101.50|LEG1_STOP=100.00|"
        "LEG2_SIDE=SELL|LEG2_TYPE=TRAILING_STOP|LEG2_TRAIL=2.00",
    )

    fake_push = gateway._push
    assert isinstance(fake_push, _FakePush)
    _topic, payload = decode(fake_push.sent[-1])

    # X27: the scale of those ticks travels with them, as on order.new.
    assert payload["tick_decimals"] == 2
    leg1, leg2 = payload["leg1"], payload["leg2"]
    assert leg1["price_ticks"] == 10150
    assert leg1["stop_price_ticks"] == 10000
    assert leg2["trail_offset_ticks"] == 200
    for leg in (leg1, leg2):
        assert "price" not in leg
        assert "stop_price" not in leg
        assert "trail_offset" not in leg
    peer.close()
    peer.close()


def test_invalid_new_tag_rejected_with_correlating_error(gateway: AlfGateway) -> None:
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    session.role = "TRADER"
    session.rate_tokens = 10.0
    gateway._symbols_snapshot_loaded = True
    gateway._known_symbols = {"AAPL"}

    gateway._handle_client_line(
        session,
        "NEW|SYM=AAPL|SIDE=BUY|TYPE=LIMIT|QTY=2|PRICE=100|TAG=BAD!TAG",
    )

    frame = parse_alf_line(session.out_queue[0].decode("utf-8"))
    assert frame.command == "ERR"
    assert frame.fields["CODE"] == "INVALID_VALUE"
    assert frame.fields["REJECT_CODE"] == "INVALID_VALUE"
    assert frame.fields["TAG"] == "BAD!TAG"
    peer.close()


def test_tag_is_not_allowed_on_amend_or_cancel(gateway: AlfGateway) -> None:
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    session.role = "TRADER"
    session.rate_tokens = 10.0

    gateway._handle_client_line(session, "AMEND|ID=ORD1|QTY=2|TAG=ORDER-TAG")
    session.rate_tokens = 10.0
    gateway._handle_client_line(session, "CANCEL|ID=ORD1|TAG=ORDER-TAG")

    first = parse_alf_line(session.out_queue[0].decode("utf-8"))
    second = parse_alf_line(session.out_queue[1].decode("utf-8"))
    assert first.fields["CODE"] == "UNSUPPORTED_FIELD"
    assert first.fields["REJECT_CODE"] == "UNSUPPORTED_FIELD"
    assert second.fields["CODE"] == "UNSUPPORTED_FIELD"
    assert second.fields["REJECT_CODE"] == "UNSUPPORTED_FIELD"
    peer.close()


def test_engine_event_routing_to_gateway_session(gateway: AlfGateway) -> None:
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    gateway._clients[session.sock.fileno()] = session
    gateway._active_gateway_sessions["TRADER01"] = session.sock.fileno()

    fake_sub = gateway._sub
    assert isinstance(fake_sub, _FakeSub)
    fake_sub._queue.append(
        encode(
            "order.ack.TRADER01",
            {"order_id": "abc", "accepted": True, "reason": ""},
        )
    )

    gateway._poll_engine_events()

    assert session.out_queue
    frame = parse_alf_line(session.out_queue[0].decode("utf-8"))
    assert frame.command == "ACK"
    assert frame.fields["ORDER_ID"] == "ABC"
    peer.close()


def test_order_events_echo_client_tag(gateway: AlfGateway) -> None:
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    gateway._clients[session.sock.fileno()] = session
    gateway._active_gateway_sessions["TRADER01"] = session.sock.fileno()

    fake_sub = gateway._sub
    assert isinstance(fake_sub, _FakeSub)
    fake_sub._queue.append(
        encode(
            "order.ack.TRADER01",
            {
                "order_id": "ORD1",
                "accepted": True,
                "reason": "",
                "client_tag": "TAG-001",
            },
        )
    )
    fake_sub._queue.append(
        encode(
            "order.fill.TRADER01",
            {
                "order_id": "ORD1",
                "fill_qty": 1,
                "fill_price": 100.0,
                "remaining_qty": 1,
                "tick_decimals": 2,
                "status": "PARTIAL",
                "client_tag": "TAG-001",
                "trade_ids": ["000001-000000001", "000001-000000002"],
            },
        )
    )
    fake_sub._queue.append(
        encode(
            "order.expired.TRADER01",
            {"order_id": "ORD1", "client_tag": "TAG-001"},
        )
    )

    gateway._poll_engine_events()

    frames = [parse_alf_line(line.decode("utf-8")) for line in session.out_queue]
    assert [frame.command for frame in frames] == ["ACK", "FILL", "EXPIRED"]
    assert all(frame.fields["TAG"] == "TAG-001" for frame in frames)
    assert frames[1].fields["TRADE_IDS"] == "000001-000000001,000001-000000002"
    peer.close()


def test_fill_carries_the_liquidity_flag(gateway: AlfGateway) -> None:
    """G9: maker/taker attribution on the private ALF FILL line."""
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    gateway._clients[session.sock.fileno()] = session
    gateway._active_gateway_sessions["TRADER01"] = session.sock.fileno()

    fake_sub = gateway._sub
    assert isinstance(fake_sub, _FakeSub)
    fake_sub._queue.append(
        encode(
            "order.fill.TRADER01",
            {
                "order_id": "ORD1",
                "fill_qty": 1,
                "fill_price": 100.0,
                "remaining_qty": 0,
                "tick_decimals": 2,
                "status": "FILLED",
                "trade_ids": ["000001-000000001"],
                "liquidity_flag": "TAKER",
            },
        )
    )

    gateway._poll_engine_events()

    frame = parse_alf_line(session.out_queue[0].decode("utf-8"))
    assert frame.command == "FILL"
    assert frame.fields["LIQUIDITY"] == "TAKER"
    peer.close()


def test_fill_omits_liquidity_when_the_engine_did_not_send_one(
    gateway: AlfGateway,
) -> None:
    """No default, no guess -- absent upstream means absent on the wire."""
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    gateway._clients[session.sock.fileno()] = session
    gateway._active_gateway_sessions["TRADER01"] = session.sock.fileno()

    fake_sub = gateway._sub
    assert isinstance(fake_sub, _FakeSub)
    fake_sub._queue.append(
        encode(
            "order.fill.TRADER01",
            {
                "order_id": "ORD1",
                "fill_qty": 1,
                "fill_price": 100.0,
                "remaining_qty": 0,
                "tick_decimals": 2,
                "status": "FILLED",
            },
        )
    )

    gateway._poll_engine_events()

    frame = parse_alf_line(session.out_queue[0].decode("utf-8"))
    assert frame.command == "FILL"
    assert "LIQUIDITY" not in frame.fields
    peer.close()


def test_rejected_order_ack_echoes_reject_code(gateway: AlfGateway) -> None:
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    gateway._clients[session.sock.fileno()] = session
    gateway._active_gateway_sessions["TRADER01"] = session.sock.fileno()

    fake_sub = gateway._sub
    assert isinstance(fake_sub, _FakeSub)
    fake_sub._queue.append(
        encode(
            "order.ack.TRADER01",
            {
                "order_id": "ORD1",
                "accepted": False,
                "reason": "Order not found",
                "reject_code": "ORDER_NOT_FOUND",
                "client_tag": "TAG-001",
                "request_tag": "RT-CXL-001",
            },
        )
    )

    gateway._poll_engine_events()

    frame = parse_alf_line(session.out_queue[0].decode("utf-8"))
    assert frame.command == "ACK"
    assert frame.fields["ACCEPTED"] == "FALSE"
    assert frame.fields["REJECT_CODE"] == "ORDER_NOT_FOUND"
    assert frame.fields["TAG"] == "TAG-001"
    assert frame.fields["RTAG"] == "RT-CXL-001"
    peer.close()


def test_amended_and_cancelled_events_echo_request_tag(gateway: AlfGateway) -> None:
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    gateway._clients[session.sock.fileno()] = session
    gateway._active_gateway_sessions["TRADER01"] = session.sock.fileno()

    fake_sub = gateway._sub
    assert isinstance(fake_sub, _FakeSub)
    fake_sub._queue.append(
        encode(
            "order.amended.TRADER01",
            {
                "order_id": "ORD1",
                "price": 101.0,
                "qty": 2,
                "remaining_qty": 2,
                "priority_reset": False,
                "client_tag": "TAG-001",
                "request_tag": "RT-AMD-001",
            },
        )
    )
    fake_sub._queue.append(
        encode(
            "order.cancelled.TRADER01",
            {
                "order_id": "ORD1",
                "client_tag": "TAG-001",
                "request_tag": "RT-CXL-001",
            },
        )
    )

    gateway._poll_engine_events()

    assert len(session.out_queue) == 2
    amended = parse_alf_line(session.out_queue[0].decode("utf-8"))
    cancelled = parse_alf_line(session.out_queue[1].decode("utf-8"))
    assert amended.command == "AMENDED"
    assert amended.fields["TAG"] == "TAG-001"
    assert amended.fields["RTAG"] == "RT-AMD-001"
    assert cancelled.command == "CANCELLED"
    assert cancelled.fields["TAG"] == "TAG-001"
    assert cancelled.fields["RTAG"] == "RT-CXL-001"
    peer.close()


@pytest.mark.parametrize(
    ("topic", "payload", "expected"),
    [
        # A refused OCO cancel: the OCO_ACK refusal frame ALF always sent.
        (
            "oco.cancel_ack.TRADER01",
            {"oco_id": "O1", "accepted": False, "reason": "OCO not found",
             "reject_code": "ORDER_NOT_FOUND", "cancelled_order_ids": []},
            ("OCO_ACK", {"OCO_ID": "O1", "ACCEPTED": "FALSE", "LEG1_ID": "",
                         "LEG2_ID": "", "REASON": "OCO NOT FOUND"}),
        ),
        (
            "combo.cancel_ack.TRADER01",
            {"combo_id": "C1", "accepted": False, "reason": "Combo already MATCHED",
             "reject_code": "ORDER_ALREADY_TERMINAL", "cancelled_order_ids": []},
            ("COMBO_ACK", {"COMBO_ID": "C1", "ACCEPTED": "FALSE",
                           "REASON": "COMBO ALREADY MATCHED"}),
        ),
        # A quote cancel, either way: the QUOTE_ACK ALF always sent for it.
        (
            "quote.cancel_ack.TRADER01",
            {"symbol": "AAPL", "quote_id": "Q1", "accepted": True, "reason": "",
             "cancelled_order_ids": ["b", "a"]},
            ("QUOTE_ACK", {"QUOTE_ID": "Q1", "SYM": "AAPL", "ACCEPTED": "TRUE",
                           "REASON": "", "BID_ID": "", "ASK_ID": ""}),
        ),
        # An accepted OCO or combo cancel had no ack frame; the leg cancels
        # (and COMBO_STATUS) tell the client, as before.
        ("oco.cancel_ack.TRADER01",
         {"oco_id": "O1", "accepted": True, "reason": "", "cancelled_order_ids": ["x"]},
         None),
        ("combo.cancel_ack.TRADER01",
         {"combo_id": "C1", "accepted": True, "reason": "", "cancelled_order_ids": ["x"]},
         None),
    ],
)  # fmt: skip
def test_structure_cancel_acks_keep_the_alf_frames(
    gateway: AlfGateway,
    topic: str,
    payload: dict[str, object],
    expected: tuple[str, dict[str, str]] | None,
) -> None:
    """WP-API17 moved cancel outcomes onto *.cancel_ack; ALF is frozen at 1.0,
    so an ALF client must see exactly the frames it saw before. (The test
    parser upper-cases values, as ALF's does.)"""
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    gateway._clients[session.sock.fileno()] = session
    gateway._active_gateway_sessions["TRADER01"] = session.sock.fileno()
    gateway._route_gateway_scoped_event(topic, payload)
    frames = [parse_alf_line(x.decode("utf-8")) for x in session.out_queue]
    if expected is None:
        assert frames == []
    else:
        (frame,) = frames
        assert (frame.command, frame.fields) == expected
    peer.close()


def test_a_fired_stop_reaches_its_session_as_triggered(gateway: AlfGateway) -> None:
    from edumatcher.models.price import register_tick_decimals

    register_tick_decimals("AAPL", 2)
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    gateway._clients[session.sock.fileno()] = session
    gateway._active_gateway_sessions["TRADER01"] = session.sock.fileno()
    fake_sub = gateway._sub
    assert isinstance(fake_sub, _FakeSub)
    base = {"gateway_id": "TRADER01", "order_id": "ORD1", "symbol": "AAPL", "order_type": "STOP_LIMIT", "stop_price_ticks": 14800, "becomes": "LIMIT"}  # fmt: skip
    fake_sub._queue.append(encode("order.triggered.TRADER01", {**base, "trigger_trade_id": "T9", "trigger_price_ticks": 14795, "client_tag": "TAG-1"}))  # fmt: skip
    fake_sub._queue.append(encode("order.triggered.TRADER01", base))  # after a restart

    gateway._poll_engine_events()

    first, second = (parse_alf_line(x.decode("utf-8")) for x in session.out_queue)
    assert first.command == "TRIGGERED"
    assert first.fields == {"ORDER_ID": "ORD1", "SYMBOL": "AAPL", "TYPE": "STOP_LIMIT", "STOP": "148.00", "BECOMES": "LIMIT", "TRADE_ID": "T9", "TRADE_PRICE": "147.95", "TAG": "TAG-1"}  # fmt: skip
    assert "TRADE_ID" not in second.fields and "TRADE_PRICE" not in second.fields
    peer.close()


def test_disconnect_sends_gateway_disconnect(gateway: AlfGateway) -> None:
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    session.connect_emitted = True
    gateway._clients[session.sock.fileno()] = session
    gateway._active_gateway_sessions["TRADER01"] = session.sock.fileno()

    gateway._disconnect(session, reason="peer_closed")

    fake_push = gateway._push
    assert isinstance(fake_push, _FakePush)
    assert fake_push.sent
    topic = fake_push.sent[-1][0].decode("utf-8")
    assert topic == "system.gateway_disconnect"
    peer.close()


def test_closed_push_during_shutdown_does_not_raise(gateway: AlfGateway) -> None:
    gateway._push = _ClosedFakePush()

    gateway._send_to_engine([b"topic", b"{}"])


def test_send_to_engine_eagain_rejects_command(gateway: AlfGateway) -> None:
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    session.rate_tokens = 10.0
    gateway._push = _EagainFakePush()

    gateway._handle_client_line(session, "SYMBOLS")

    assert session.out_queue
    frame = parse_alf_line(session.out_queue[0].decode("utf-8"))
    assert frame.command == "ERR"
    assert frame.fields["CODE"] == "ENGINE_UNAVAILABLE"
    peer.close()


def test_hello_eagain_returns_engine_unavailable_without_disconnect(
    gateway: AlfGateway,
) -> None:
    session, peer = _make_session()
    gateway._clients[session.sock.fileno()] = session
    gateway._push = _EagainFakePush()

    gateway._handle_client_line(session, "HELLO|CLIENT=BOT|PROTO=ALF1|ID=TRADER01")

    assert session.out_queue
    frame = parse_alf_line(session.out_queue[0].decode("utf-8"))
    assert frame.command == "ERR"
    assert frame.fields["CODE"] == "ENGINE_UNAVAILABLE"
    assert session.closing is False
    assert session.auth_pending is False
    assert session.gateway_id is None
    peer.close()


def test_duplicate_hello_while_pending_is_rejected_without_disconnect(
    gateway: AlfGateway,
) -> None:
    session, peer = _make_session()
    gateway._clients[session.sock.fileno()] = session

    gateway._handle_client_line(session, "HELLO|CLIENT=BOT|PROTO=ALF1|ID=TRADER01")
    gateway._handle_client_line(session, "HELLO|CLIENT=BOT|PROTO=ALF1|ID=TRADER01")

    assert session.auth_pending is True
    assert session.closing is False
    assert session.out_queue
    frame = parse_alf_line(session.out_queue[0].decode("utf-8"))
    assert frame.command == "ERR"
    assert frame.fields["CODE"] == "HELLO_ALREADY_PENDING"
    peer.close()


def test_lines_sent_behind_hello_are_handled_after_welcome(
    gateway: AlfGateway,
) -> None:
    """printf 'HELLO...\nPING\n' | nc: the client does not wait for WELCOME."""
    session, peer = _make_session()
    gateway._clients[session.sock.fileno()] = session

    gateway._handle_client_line(session, "HELLO|CLIENT=BOT|PROTO=ALF1|ID=TRADER01")
    gateway._handle_client_line(session, "PING")
    assert not session.out_queue  # held, not refused
    assert session.closing is False

    gateway._handle_gateway_auth("TRADER01", {"accepted": True})

    commands = [
        parse_alf_line(line.decode("utf-8")).command for line in session.out_queue
    ]
    assert commands[0] == "WELCOME"
    assert commands[-1] == "PONG"
    assert session.held_lines == []
    peer.close()


def test_pre_auth_lines_are_rate_limited(gateway: AlfGateway) -> None:
    session, peer = _make_session()
    gateway._clients[session.sock.fileno()] = session
    session.rate_tokens = 0.0

    gateway._handle_client_line(session, "HELLO|CLIENT=BOT|PROTO=ALF1|ID=TRADER01")

    assert session.out_queue
    frame = parse_alf_line(session.out_queue[0].decode("utf-8"))
    assert frame.command == "ERR"
    assert frame.fields["CODE"] == "RATE_LIMITED"
    assert session.auth_pending is False
    peer.close()


def test_disconnect_sends_gateway_disconnect_for_auth_pending_session(
    gateway: AlfGateway,
) -> None:
    session, peer = _make_session()
    gateway._clients[session.sock.fileno()] = session

    gateway._handle_client_line(session, "HELLO|CLIENT=BOT|PROTO=ALF1|ID=TRADER01")
    assert session.auth_pending is True

    gateway._disconnect(session, reason="peer_closed")

    fake_push = gateway._push
    assert isinstance(fake_push, _FakePush)
    assert fake_push.sent
    topic = fake_push.sent[-1][0].decode("utf-8")
    assert topic == "system.gateway_disconnect"
    peer.close()


def test_handshake_timeout_disconnects_unauthenticated_client(
    gateway: AlfGateway,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = [1_000.0]
    monkeypatch.setattr("edumatcher.alf_gwy.gateway.time.monotonic", lambda: now[0])

    session, peer = _make_session()
    gateway._clients[session.sock.fileno()] = session
    session.connected_at = 990.0
    gateway.config = AlfGatewayConfig(
        bind_address=gateway.config.bind_address,
        port=gateway.config.port,
        engine_pull_addr=gateway.config.engine_pull_addr,
        engine_pub_addr=gateway.config.engine_pub_addr,
        heartbeat_interval_sec=gateway.config.heartbeat_interval_sec,
        handshake_timeout_sec=5,
        idle_timeout_sec=gateway.config.idle_timeout_sec,
        max_connections=gateway.config.max_connections,
        max_client_queue=gateway.config.max_client_queue,
        max_commands_per_second=gateway.config.max_commands_per_second,
        max_errors_before_disconnect=gateway.config.max_errors_before_disconnect,
        error_window_sec=gateway.config.error_window_sec,
        gateway_roles=gateway.config.gateway_roles,
    )

    gateway._drop_idle_clients()

    assert session.closing is True
    assert session.out_queue
    frame = parse_alf_line(session.out_queue[0].decode("utf-8"))
    assert frame.command == "ERR"
    assert frame.fields["CODE"] == "AUTH_TIMEOUT"
    peer.close()


class _FakePushSocket:
    def __init__(self) -> None:
        self.opts: list[tuple[int, int]] = []
        self.connected: str | None = None

    def setsockopt(self, opt: int, value: int) -> None:
        self.opts.append((opt, value))

    def connect(self, addr: str) -> None:
        self.connected = addr


class _FakeContext:
    def __init__(self, sock: _FakePushSocket) -> None:
        self._sock = sock

    def socket(self, _sock_type: int, **_kwargs: object) -> _FakePushSocket:
        return self._sock


def test_make_pusher_sets_send_timeout_and_hwm(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_sock = _FakePushSocket()
    monkeypatch.setattr(bus_mod, "get_context", lambda: _FakeContext(fake_sock))

    bus_mod.make_pusher("tcp://127.0.0.1:5555")

    assert (zmq.SNDTIMEO, 0) in fake_sock.opts
    assert (zmq.SNDHWM, 1000) in fake_sock.opts
    assert (zmq.IMMEDIATE, 1) in fake_sock.opts
    assert fake_sock.connected == "tcp://127.0.0.1:5555"


def test_line_exceeds_max_bytes_adds_bad_message(gateway: AlfGateway) -> None:
    session, peer = _make_session()
    gateway._register_error(
        session, "BAD_MESSAGE", "Line exceeds 4096 bytes", close_connection=False
    )

    frame = parse_alf_line(session.out_queue[0].decode("utf-8"))
    assert frame.fields["CODE"] == "BAD_MESSAGE"
    peer.close()


def test_symbol_commands_require_symbols_snapshot_loaded(gateway: AlfGateway) -> None:
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    session.role = "TRADER"
    session.rate_tokens = 10.0

    gateway._symbols_snapshot_loaded = False
    gateway._known_symbols.clear()

    gateway._handle_client_line(
        session,
        "NEW|SYM=AAPL|SIDE=BUY|TYPE=LIMIT|QTY=1|PRICE=100",
    )

    assert session.out_queue
    frame = parse_alf_line(session.out_queue[0].decode("utf-8"))
    assert frame.command == "ERR"
    assert frame.fields["CODE"] == "SYMBOLS_NOT_READY"
    assert frame.fields["REJECT_CODE"] == "SYMBOL_NOT_READY"
    peer.close()


def test_unknown_symbol_rejected_after_symbols_snapshot(gateway: AlfGateway) -> None:
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    session.role = "TRADER"
    session.rate_tokens = 10.0

    gateway._symbols_snapshot_loaded = True
    gateway._known_symbols = {"AAPL"}

    gateway._handle_client_line(
        session,
        "NEW|SYM=MSFT|SIDE=BUY|TYPE=LIMIT|QTY=1|PRICE=100",
    )

    assert session.out_queue
    frame = parse_alf_line(session.out_queue[0].decode("utf-8"))
    assert frame.command == "ERR"
    assert frame.fields["CODE"] == "SYMBOL_NOT_CONFIGURED"
    assert frame.fields["REJECT_CODE"] == "UNKNOWN_SYMBOL"
    peer.close()


def test_poll_engine_events_non_eintr_does_not_raise(gateway: AlfGateway) -> None:
    gateway._sub = _ErrorSub(zmq.EFAULT)
    gateway._poll_engine_events()


def test_poll_engine_events_respects_budget(
    gateway: AlfGateway,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_sub = gateway._sub
    assert isinstance(fake_sub, _FakeSub)
    fake_sub._queue.append(encode("session.state", {"state": "CONTINUOUS"}))
    fake_sub._queue.append(encode("session.state", {"state": "CLOSED"}))

    monkeypatch.setattr("edumatcher.alf_gwy.gateway._MAX_ENGINE_EVENTS_PER_LOOP", 1)

    gateway._poll_engine_events()

    assert len(fake_sub._queue) == 1


def test_session_query_sends_session_state_request(gateway: AlfGateway) -> None:
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    session.role = "TRADER"
    session.rate_tokens = 10.0

    gateway._handle_client_line(session, "SESSION")

    fake_push = gateway._push
    assert isinstance(fake_push, _FakePush)
    assert fake_push.sent
    topic = fake_push.sent[-1][0].decode("utf-8")
    assert topic == "system.session_state_request"
    peer.close()


def test_session_status_response_routed_to_querying_client(
    gateway: AlfGateway,
) -> None:
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    gateway._clients[session.sock.fileno()] = session
    gateway._active_gateway_sessions["TRADER01"] = session.sock.fileno()

    fake_sub = gateway._sub
    assert isinstance(fake_sub, _FakeSub)
    fake_sub._queue.append(
        encode(
            "system.session_status.TRADER01",
            {"state": "CONTINUOUS", "sessions_enabled": True},
        )
    )

    gateway._poll_engine_events()

    assert session.out_queue
    frame = parse_alf_line(session.out_queue[0].decode("utf-8"))
    assert frame.command == "SESSION"
    assert frame.fields["STATE"] == "CONTINUOUS"
    assert frame.fields["PREV_STATE"] == ""
    assert frame.fields["SESSIONS_ENABLED"] == "TRUE"
    peer.close()


def test_session_status_response_dropped_when_client_disconnected(
    gateway: AlfGateway,
) -> None:
    # No session registered for TRADER01 -- response must be silently dropped,
    # matching the QLEGS/QBOOT/symbols response pattern.
    fake_sub = gateway._sub
    assert isinstance(fake_sub, _FakeSub)
    fake_sub._queue.append(
        encode(
            "system.session_status.TRADER01",
            {"state": "CLOSED", "sessions_enabled": True},
        )
    )

    gateway._poll_engine_events()  # should not raise


def test_pos_without_gw_is_rejected_as_missing_field(gateway: AlfGateway) -> None:
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "MM01"
    session.role = "MARKET_MAKER"
    session.rate_tokens = 10.0

    gateway._handle_client_line(session, "POS")

    assert session.out_queue
    frame = parse_alf_line(session.out_queue[-1].decode("utf-8"))
    assert frame.command == "ERR"
    assert frame.fields["CODE"] == "MISSING_FIELD"
    peer.close()


def test_pos_gw_sends_position_request(gateway: AlfGateway) -> None:
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    session.role = "TRADER"
    session.rate_tokens = 10.0

    gateway._handle_client_line(session, "POS|GW=MM_AAPL_01")

    fake_push = gateway._push
    assert isinstance(fake_push, _FakePush)
    assert fake_push.sent
    topic = fake_push.sent[-1][0].decode("utf-8")
    assert topic == "system.position_request"
    assert session.pending_position_queries == {"MM_AAPL_01"}
    peer.close()


def test_pos_gw_lowercase_is_uppercased(gateway: AlfGateway) -> None:
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    session.role = "TRADER"
    session.rate_tokens = 10.0

    gateway._handle_client_line(session, "POS|GW=mm_aapl_01")

    assert session.pending_position_queries == {"MM_AAPL_01"}
    peer.close()


def test_second_pos_gw_query_keeps_the_first_pending(gateway: AlfGateway) -> None:
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    session.role = "TRADER"
    session.rate_tokens = 10.0

    gateway._handle_client_line(session, "POS|GW=MM_AAPL_01")
    session.rate_tokens = 10.0
    gateway._handle_client_line(session, "POS|GW=MM_MSFT_01")

    assert session.pending_position_queries == {"MM_AAPL_01", "MM_MSFT_01"}
    peer.close()


def test_position_snapshot_reply_routed_to_querying_client(
    gateway: AlfGateway,
) -> None:
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    gateway._clients[session.sock.fileno()] = session
    gateway._active_gateway_sessions["TRADER01"] = session.sock.fileno()

    gateway._handle_client_line(session, "POS|GW=MM_AAPL_01")
    session.out_queue.clear()

    fake_sub = gateway._sub
    assert isinstance(fake_sub, _FakeSub)
    fake_sub._queue.append(
        encode(
            "system.position_snapshot.MM_AAPL_01",
            {"positions": [{"symbol": "AAPL", "net_qty": -300, "avg_cost": 150.05}]},
        )
    )

    gateway._poll_engine_events()

    assert len(session.out_queue) == 3
    header = parse_alf_line(session.out_queue[0].decode("utf-8"))
    assert header.command == "POSITION"
    assert header.fields["GW"] == "MM_AAPL_01"
    assert header.fields["COUNT"] == "1"
    entry = parse_alf_line(session.out_queue[1].decode("utf-8"))
    assert entry.command == "POS_ENTRY"
    assert entry.fields["SYM"] == "AAPL"
    assert entry.fields["NET_QTY"] == "-300"
    assert entry.fields["AVG_COST"] == "150.05"
    end = parse_alf_line(session.out_queue[2].decode("utf-8"))
    assert end.command == "END"
    assert end.fields["TYPE"] == "POSITION"
    assert session.pending_position_queries == set()
    peer.close()


def test_position_snapshot_reply_with_no_positions_ends_with_zero_count(
    gateway: AlfGateway,
) -> None:
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    gateway._clients[session.sock.fileno()] = session
    gateway._active_gateway_sessions["TRADER01"] = session.sock.fileno()

    gateway._handle_client_line(session, "POS|GW=MM_AAPL_01")
    session.out_queue.clear()

    fake_sub = gateway._sub
    assert isinstance(fake_sub, _FakeSub)
    fake_sub._queue.append(
        encode("system.position_snapshot.MM_AAPL_01", {"positions": []})
    )

    gateway._poll_engine_events()

    assert len(session.out_queue) == 2
    header = parse_alf_line(session.out_queue[0].decode("utf-8"))
    assert header.fields["COUNT"] == "0"
    end = parse_alf_line(session.out_queue[1].decode("utf-8"))
    assert end.command == "END"
    peer.close()


def test_position_snapshot_reply_dropped_when_no_outstanding_query(
    gateway: AlfGateway,
) -> None:
    # No session ever asked about MM_AAPL_01 -- response must be silently
    # dropped, matching the QLEGS/QBOOT/SESSION response pattern.
    fake_sub = gateway._sub
    assert isinstance(fake_sub, _FakeSub)
    fake_sub._queue.append(
        encode(
            "system.position_snapshot.MM_AAPL_01",
            {"positions": [{"symbol": "AAPL", "net_qty": 0, "avg_cost": 0.0}]},
        )
    )

    gateway._poll_engine_events()  # should not raise


def test_position_snapshot_reply_for_different_gateway_is_ignored(
    gateway: AlfGateway,
) -> None:
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    gateway._clients[session.sock.fileno()] = session
    gateway._active_gateway_sessions["TRADER01"] = session.sock.fileno()

    gateway._handle_client_line(session, "POS|GW=MM_AAPL_01")
    session.out_queue.clear()

    fake_sub = gateway._sub
    assert isinstance(fake_sub, _FakeSub)
    fake_sub._queue.append(
        encode(
            "system.position_snapshot.MM_MSFT_01",
            {"positions": [{"symbol": "MSFT", "net_qty": 100, "avg_cost": 300.0}]},
        )
    )

    gateway._poll_engine_events()

    assert not session.out_queue
    assert session.pending_position_queries == {"MM_AAPL_01"}
    peer.close()


def test_two_sessions_querying_the_same_gateway_are_both_answered(
    gateway: AlfGateway,
) -> None:
    session_a, peer_a = _make_session()
    session_a.authenticated = True
    session_a.gateway_id = "TRADER01"
    gateway._clients[session_a.sock.fileno()] = session_a
    gateway._active_gateway_sessions["TRADER01"] = session_a.sock.fileno()

    session_b, peer_b = _make_session()
    session_b.authenticated = True
    session_b.gateway_id = "MM01"
    gateway._clients[session_b.sock.fileno()] = session_b
    gateway._active_gateway_sessions["MM01"] = session_b.sock.fileno()

    gateway._handle_client_line(session_a, "POS|GW=MM_AAPL_01")
    gateway._handle_client_line(session_b, "POS|GW=MM_AAPL_01")
    session_a.out_queue.clear()
    session_b.out_queue.clear()

    fake_sub = gateway._sub
    assert isinstance(fake_sub, _FakeSub)
    fake_sub._queue.append(
        encode(
            "system.position_snapshot.MM_AAPL_01",
            {"positions": [{"symbol": "AAPL", "net_qty": 50, "avg_cost": 149.5}]},
        )
    )

    gateway._poll_engine_events()

    assert session_a.out_queue
    assert session_b.out_queue
    assert session_a.pending_position_queries == set()
    assert session_b.pending_position_queries == set()
    peer_a.close()
    peer_b.close()


def test_cancelled_event_echoes_cancel_reason(gateway: AlfGateway) -> None:
    """An exchange-initiated cancel reaches an ALF client with its cause.

    The engine now says why it cancelled; dropping that at the gateway edge
    would leave an ALF client exactly where it was — unable to tell a
    self-match prevention from a kill switch.
    """
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    gateway._clients[session.sock.fileno()] = session
    gateway._active_gateway_sessions["TRADER01"] = session.sock.fileno()

    fake_sub = gateway._sub
    assert isinstance(fake_sub, _FakeSub)
    fake_sub._queue.append(
        encode(
            "order.cancelled.TRADER01",
            {"order_id": "ORD1", "cancel_reason": "SELF_MATCH_PREVENTED"},
        )
    )
    # A client-requested cancel carries no cause, and the field is omitted
    # rather than sent empty — an empty CANCEL_REASON= would read as a value.
    fake_sub._queue.append(encode("order.cancelled.TRADER01", {"order_id": "ORD2"}))

    gateway._poll_engine_events()

    smp = parse_alf_line(session.out_queue[0].decode("utf-8"))
    client = parse_alf_line(session.out_queue[1].decode("utf-8"))
    assert smp.fields["CANCEL_REASON"] == "SELF_MATCH_PREVENTED"
    assert "CANCEL_REASON" not in client.fields
    peer.close()


# ---------------------------------------------------------------------------
# QLEGS leg lines carry PRICE
# ---------------------------------------------------------------------------
#
# `QuoteLeg.price` has always been on the bus, but `_handle_qlegs_response`
# dropped it when flattening to ALF, so no external client could show a quote
# leg's price — while `pm-alf-console`, which renders from its own local cache
# of observed events, could. These pin the field to the wire.


def _qlegs_lines(
    gateway: AlfGateway, session: ClientSession, payload: dict[str, object]
) -> dict[str, list[dict[str, str]]]:
    """Run a `system.quote_legs` payload through the real response handler and
    return the emitted lines grouped by message type."""
    gateway._handle_qlegs_response("TRADER01", payload)
    grouped: dict[str, list[dict[str, str]]] = {}
    for raw in session.out_queue:
        frame = parse_alf_line(raw.decode("utf-8"))
        grouped.setdefault(frame.command, []).append(frame.fields)
    return grouped


def _authenticated(gateway: AlfGateway) -> tuple[ClientSession, socket.socket]:
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    gateway._clients[session.sock.fileno()] = session
    gateway._active_gateway_sessions["TRADER01"] = session.sock.fileno()
    return session, peer


def test_active_leg_line_carries_the_leg_price(gateway: AlfGateway) -> None:
    session, peer = _authenticated(gateway)

    lines = _qlegs_lines(
        gateway,
        session,
        {
            "legs": [
                {
                    "quote_id": "Q1",
                    "order_id": "bid1",
                    "symbol": "AAPL",
                    "leg_side": "BUY",
                    "price": 150.0,
                    "qty": 500,
                    "remaining": 400,
                    "filled": 100,
                    "status": "PARTIAL",
                    "quote_status": "ACTIVE",
                },
                {
                    "quote_id": "Q1",
                    "order_id": "ask1",
                    "symbol": "AAPL",
                    "leg_side": "SELL",
                    "price": 150.1,
                    "qty": 500,
                    "remaining": 500,
                    "filled": 0,
                    "status": "RESTING",
                    "quote_status": "ACTIVE",
                },
            ],
            "recent": [],
            "show_requested": "ACTIVE",
        },
    )

    bid, ask = lines["LEG"]
    assert bid["PRICE"] == "150.0"
    assert ask["PRICE"] == "150.1"
    peer.close()


def test_a_leg_with_no_price_sends_an_empty_field_not_none(
    gateway: AlfGateway,
) -> None:
    """`str(None)` would put the literal text `None` on the wire, which a
    client would render as a price. Empty is the protocol's way of saying
    "not available" — the same shape `ORDER`/`AMENDED` already use."""
    session, peer = _authenticated(gateway)

    lines = _qlegs_lines(
        gateway,
        session,
        {
            "legs": [
                {
                    "quote_id": "Q1",
                    "order_id": "bid1",
                    "symbol": "AAPL",
                    "leg_side": "BUY",
                    "price": None,
                    "qty": 500,
                    "remaining": 500,
                    "filled": 0,
                    "status": "RESTING",
                    "quote_status": "ACTIVE",
                }
            ],
            "recent": [],
            "show_requested": "ACTIVE",
        },
    )

    assert lines["LEG"][0]["PRICE"] == ""
    peer.close()


def test_recent_leg_snapshots_carry_their_removal_price(
    gateway: AlfGateway,
) -> None:
    session, peer = _authenticated(gateway)

    lines = _qlegs_lines(
        gateway,
        session,
        {
            "legs": [],
            "recent": [
                {
                    "quote_id": "Q100",
                    "symbol": "AAPL",
                    "quote_status": "CANCELLED",
                    "reason": "Cancelled by participant",
                    "removed_at_ns": 1784468999030221878,
                    "bid_leg": {
                        "order_id": "bid1",
                        "price": 149.9,
                        "qty": 500,
                        "remaining": 500,
                        "filled": 0,
                        "status": "CANCELLED",
                    },
                    "ask_leg": {
                        "order_id": "ask1",
                        "price": 150.2,
                        "qty": 500,
                        "remaining": 200,
                        "filled": 300,
                        "status": "CANCELLED",
                    },
                }
            ],
            "show_requested": "RECENT",
        },
    )

    assert lines["RECENT_BID_LEG"][0]["PRICE"] == "149.9"
    assert lines["RECENT_ASK_LEG"][0]["PRICE"] == "150.2"
    # The quote-level summary line is deliberately unchanged: a quote has two
    # prices, so there is no single price to put on it.
    assert "PRICE" not in lines["RECENT_LEG"][0]
    peer.close()


def _authed(gateway: AlfGateway, gw_id: str) -> tuple[ClientSession, socket.socket]:
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = gw_id
    session.connect_emitted = True
    gateway._clients[session.sock.fileno()] = session
    gateway._active_gateway_sessions[gw_id] = session.sock.fileno()
    return session, peer


def test_engine_restart_closes_every_session(gateway: AlfGateway) -> None:
    a, peer_a = _authed(gateway, "TRADER01")
    b, peer_b = _authed(gateway, "MM01")
    gateway._symbols_reply = [b"SYMBOLS|COUNT=0\n"]
    fake_sub = gateway._sub
    assert isinstance(fake_sub, _FakeSub)
    fake_sub._queue.append(encode("system.startup_recovery", {"restored_orders": 0}))

    gateway._poll_engine_events()

    for session in (a, b):
        frame = parse_alf_line(session.out_queue[-1].decode("utf-8"))
        assert frame.command == "ERR" and frame.fields["CODE"] == "SESSION_LOST"
        assert session.closing and not session.connect_emitted
    assert gateway._symbols_reply is None
    peer_a.close()
    peer_b.close()


def test_session_probe_drops_sessions_the_engine_lost(gateway: AlfGateway) -> None:
    held, peer_a = _authed(gateway, "TRADER01")
    lost, peer_b = _authed(gateway, "MM01")
    fake_push = gateway._push
    assert isinstance(fake_push, _FakePush)
    fake_push.sent.clear()
    gateway._probe_engine_sessions_if_due(100.0)
    gateway._probe_engine_sessions_if_due(101.0)  # not due again yet
    assert [decode(f) for f in fake_push.sent] == [
        ("system.gateways_request", {"gateway_id": "ALF-PROBE-1"})
    ]
    late, peer_c = _authed(gateway, "TRADER02")
    late.authenticated_at = 100.5  # logged on after the probe left

    fake_sub = gateway._sub
    assert isinstance(fake_sub, _FakeSub)
    fake_sub._queue.append(
        encode(
            "system.gateways.ALF-PROBE-1",
            {
                "gateways": [
                    {"id": "TRADER01", "connected": True},
                    {"id": "MM01", "connected": False},
                    {"id": "TRADER02", "connected": False},
                ]
            },
        )
    )
    held.authenticated_at = lost.authenticated_at = 50.0
    gateway._poll_engine_events()

    assert not held.closing and not late.closing
    frame = parse_alf_line(lost.out_queue[-1].decode("utf-8"))
    assert frame.fields["CODE"] == "SESSION_LOST" and lost.closing
    # an unknown or repeated probe id is ignored
    fake_sub._queue.append(encode("system.gateways.ALF-PROBE-1", {"gateways": []}))
    gateway._poll_engine_events()
    assert not held.closing
    for peer in (peer_a, peer_b, peer_c):
        peer.close()


def test_no_probe_without_sessions(gateway: AlfGateway) -> None:
    fake_push = gateway._push
    assert isinstance(fake_push, _FakePush)
    fake_push.sent.clear()
    gateway._probe_engine_sessions_if_due(100.0)
    assert fake_push.sent == []


def test_the_ai_swarms_amend_combo_and_smp_lines_reach_the_engine(
    gateway: AlfGateway,
) -> None:
    """The lines alf_client.protocol builds for S27's actions parse."""
    from edumatcher.alf_client import protocol as alf

    session, peer = _make_session()
    session.authenticated, session.gateway_id, session.role = True, "TRADER01", "TRADER"
    gateway._symbols_snapshot_loaded = True
    gateway._known_symbols = {"AAPL", "MSFT"}
    for line in (
        alf.new_order(tag="T1", symbol="AAPL", side="BUY", order_type="LIMIT", tif="DAY", qty=5, tick_decimals=2, price_ticks=10000, smp="CANCEL_RESTING"),  # fmt: skip
        alf.amend("OID1", rtag="AMD-T1", price_ticks=10005, tick_decimals=2),
        alf.new_combo(combo_id="C1", tif="DAY", legs=(
            {"symbol": "AAPL", "side": "BUY", "qty": 2, "price_ticks": 10010, "tick_decimals": 2},
            {"symbol": "MSFT", "side": "SELL", "qty": 2, "price_ticks": 20000, "tick_decimals": 2},
        )),  # fmt: skip
    ):
        session.rate_tokens = 10.0
        gateway._handle_client_line(session, line.decode().strip())
    fake_push = gateway._push
    assert isinstance(fake_push, _FakePush)
    (t1, new), (t2, amend), (t3, combo) = [decode(f) for f in fake_push.sent[-3:]]
    assert (t1, new["smp_action"]) == ("order.new", "CANCEL_RESTING")
    assert (t2, amend["order_id"], amend["price"], amend["request_tag"]) == ("order.amend", "OID1", 100.05, "AMD-T1")  # fmt: skip
    assert t3 == "order.combo" and [leg["symbol"] for leg in combo["legs"]] == ["AAPL", "MSFT"]  # fmt: skip
    peer.close()


def _gateway_rejects(gateway: AlfGateway) -> list[dict[str, object]]:
    push = gateway._push
    assert isinstance(push, _FakePush)
    out = []
    for frames in push.sent:
        topic, payload = decode(frames)
        if topic == "system.gateway_reject":
            out.append(payload)
    return out


def test_a_refusal_before_hello_is_reported_to_the_engine(gateway: AlfGateway) -> None:
    session, peer = _make_session()
    session.addr = ("10.0.0.5", 4411)
    gateway._handle_client_line(session, "SYMBOLS")

    (sent,) = _gateway_rejects(gateway)
    assert sent["source"] == "ALF"
    assert sent["reject_code"] == "AUTH_REQUIRED"
    assert sent["peer"] == "10.0.0.5:4411"
    peer.close()


def test_a_field_validation_refusal_is_not_reported(gateway: AlfGateway) -> None:
    """Only the disputable classes go to the engine; the rest is counted here."""
    session, peer = _make_session()
    gateway._handle_client_line(session, "NOT A VALID LINE")
    assert _gateway_rejects(gateway) == []
    peer.close()


@pytest.mark.parametrize("status", ["NOT_CONNECTED", "UNKNOWN_GATEWAY"])
def test_position_reply_says_whether_the_gateway_is_logged_off_or_unknown(
    gateway: AlfGateway, status: str
) -> None:
    """WP-FL06 (L030): flat, logged off and no-such-id were one answer."""
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    gateway._clients[session.sock.fileno()] = session
    gateway._active_gateway_sessions["TRADER01"] = session.sock.fileno()
    gateway._handle_client_line(session, "POS|GW=MM_AAPL_01")
    session.out_queue.clear()

    fake_sub = gateway._sub
    assert isinstance(fake_sub, _FakeSub)
    fake_sub._queue.append(
        encode("system.position_snapshot.MM_AAPL_01", {"positions": [], "status": status})  # fmt: skip
    )
    gateway._poll_engine_events()

    header = parse_alf_line(session.out_queue[0].decode("utf-8"))
    assert header.fields["STATUS"] == status
    peer.close()


def test_position_reply_of_a_connected_gateway_says_ok(gateway: AlfGateway) -> None:
    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "TRADER01"
    gateway._clients[session.sock.fileno()] = session
    gateway._active_gateway_sessions["TRADER01"] = session.sock.fileno()
    gateway._handle_client_line(session, "POS|GW=MM_AAPL_01")
    session.out_queue.clear()
    fake_sub = gateway._sub
    assert isinstance(fake_sub, _FakeSub)
    fake_sub._queue.append(
        encode("system.position_snapshot.MM_AAPL_01", {"positions": [], "status": "OK"})  # fmt: skip
    )
    gateway._poll_engine_events()
    assert parse_alf_line(session.out_queue[0].decode("utf-8")).fields["STATUS"] == "OK"
    peer.close()


def test_qboot_lists_an_active_quote_with_its_state(gateway: AlfGateway) -> None:
    """For-Later L015 (WP-FL17): the engine's ActiveQuote carries ``state``;
    the gateway read ``status`` and printed an empty ``STATUS=``."""
    from edumatcher.models.message import make_quote_bootstrap_msg

    session, peer = _make_session()
    session.authenticated = True
    session.gateway_id = "MM01"
    gateway._clients[session.sock.fileno()] = session
    gateway._active_gateway_sessions["MM01"] = session.sock.fileno()
    fake_sub = gateway._sub
    assert isinstance(fake_sub, _FakeSub)
    fake_sub._queue.append(
        make_quote_bootstrap_msg(
            "MM01",
            [
                {
                    "quote_id": "Q1",
                    "gateway_id": "MM01",
                    "symbol": "AAPL",
                    "state": "ACTIVE",
                    "bid_order_id": "B1",
                    "ask_order_id": "A1",
                    "bid_price": 149.5,
                    "ask_price": 150.5,
                    "bid_qty": 500,
                    "ask_qty": 500,
                    "bid_status": "NEW",
                    "ask_status": "NEW",
                    "bid_remaining_qty": 500,
                    "ask_remaining_qty": 500,
                }
            ],
        )
    )

    gateway._poll_engine_events()

    frames = [parse_alf_line(b.decode("utf-8")) for b in session.out_queue]
    (quote,) = [f for f in frames if f.command == "QUOTE"]
    assert quote.fields["STATUS"] == "ACTIVE"
    peer.close()


def test_an_engine_restart_releases_a_logon_still_on_its_way(
    gateway: AlfGateway,
) -> None:
    """WP-MN11 (X69): a logon sent while the engine was down waits in the
    socket and reaches the restarted engine, which accepts it. The gateway
    closes that session at the restart, so unless its close sends a
    disconnect behind the logon, the engine holds the ID as connected until
    its heartbeat timeout (wp20: 14 AI traders refused for 3 minutes). A
    session the old engine had accepted is gone with it: no disconnect."""
    push = gateway._push
    assert isinstance(push, _FakePush)
    pending, p1 = _make_session()
    pending.gateway_id, pending.auth_pending, pending.connect_emitted = "AI055", True, True  # fmt: skip
    authed, p2 = _make_session()
    authed.gateway_id, authed.authenticated, authed.connect_emitted = "AI001", True, True  # fmt: skip
    for s in (pending, authed):
        gateway._clients[s.sock.fileno()] = s
    gateway._active_gateway_sessions["AI001"] = authed.sock.fileno()

    gateway._handle_engine_restart()
    push.sent.clear()
    for s in (pending, authed):
        gateway._disconnect(s, reason="session_closed")

    sent = [decode(f) for f in push.sent]
    assert [(t, p["gateway_id"]) for t, p in sent] == [("system.gateway_disconnect", "AI055")]  # fmt: skip
    p1.close()
    p2.close()


def test_the_gateway_says_when_the_sessions_closed_at_a_restart_are_back(
    gateway: AlfGateway, caplog: pytest.LogCaptureFixture
) -> None:
    """WP-MN18: the closed IDs are watched until each has logged on again."""
    old = [_authed(gateway, gw) for gw in ("AI001", "AI002")]
    with caplog.at_level(logging.INFO, logger="edumatcher.gateway_restart"):
        gateway._handle_engine_restart()
        for s, _peer in old:
            gateway._disconnect(s, reason="session_closed")
        new = []
        for gw in ("AI001", "AI002"):
            s, peer = _make_session()
            s.gateway_id, s.auth_pending = gw, True
            gateway._clients[s.sock.fileno()] = s
            new.append((s, peer))
            gateway._handle_gateway_auth(gw, {"accepted": True})
    back = [r.getMessage() for r in caplog.records if r.name == "edumatcher.gateway_restart"]  # fmt: skip
    assert len(back) == 1 and back[0].startswith(
        "ALF: all 2 session(s) closed at the engine restart are back in"
    )
    for _s, peer in old + new:
        peer.close()


def test_the_order_round_trip_is_published(gateway: AlfGateway) -> None:
    """WP-MN20: an ack for an order this gateway forwarded 150 ms ago."""
    from tests.test_gateway_ack_latency import ack, gauges

    _session, peer = _authenticated(gateway)
    sub = gateway._sub
    assert isinstance(sub, _FakeSub)
    sub._queue.append(ack("TRADER01", 150))
    gateway._poll_engine_events()
    assert 150 <= gauges(gateway.metric_samples())["gwy.order_ack_ms_max"] < 1_000
    peer.close()
