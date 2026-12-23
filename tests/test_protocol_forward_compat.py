"""WP-REL35 (corporate-actions design Q11): EduMatcher's own protocol
clients follow the forward-compatibility rule of each line protocol.

Within a protocol's version a gateway may add message types, fields and
values of enumerated fields; a client ignores what it does not recognise,
counts a SEQ it carries, and keeps working. These pin that for the clients
shipped in the package: the ALF connection and the AI traders' transport,
the CALF client and its market state, and the three spies. The example
clients in docs/examples are pinned in their own test files.
"""

from __future__ import annotations

import socket
import threading

from edumatcher.ai_trader.transport import AckEvent, DoneEvent, _Session, AlfTransport
from edumatcher.alf_client import protocol as alf
from edumatcher.alf_client.connection import AlfConnection, State
from edumatcher.calf_client import MarketState
from edumatcher.calf_spy.formatters import format_human as calf_format
from edumatcher.dc_spy.formatters import format_human as dc_format
from edumatcher.md_gateway.protocol import parse_line as parse_calf
from edumatcher.ralf_gateway.protocol import parse_line as parse_ralf
from edumatcher.ralf_spy.formatters import format_human as ralf_format
from tests.test_calf_client import StubGateway, _client, _wait_for

UNKNOWN_ALF = "CORP_NOTICE|SYM=AAPL|KIND=SPLIT|RATIO=2:1"


# -- ALF ---------------------------------------------------------------------


def test_the_alf_connection_hands_on_an_unknown_line_and_stays_open() -> None:
    conn = AlfConnection("127.0.0.1", 1, "AI001")
    ours, theirs = socket.socketpair()
    ours.setblocking(False)
    conn._sock = ours  # the socket open() would have made
    conn.state = State.HELLO_SENT
    try:
        theirs.sendall(
            b"WELCOME|PROTO=ALF1|GW=gw|ID=AI001|HBINT=5|IDLE=30\n"
            + UNKNOWN_ALF.encode()
            + b"\nHB|NEW_FIELD=1\n"
        )
        got = conn.read()
        assert [m.msg_type for m in got] == ["WELCOME", "CORP_NOTICE", "HB"]
        assert got[1].get("RATIO") == "2:1"
        assert conn.state is State.READY and conn.is_open
    finally:
        conn.close(say_bye=False)
        theirs.close()


def test_the_ai_traders_ignore_an_unknown_message_and_value() -> None:
    session = _Session(conn=AlfConnection("127.0.0.1", 1, "AI001"))
    to_event = AlfTransport._to_event

    assert to_event(session, alf.parse_response(UNKNOWN_ALF)) is None  # type: ignore[arg-type]
    done = to_event(
        session,
        alf.parse_response(  # type: ignore[arg-type]
            "CANCELLED|ORDER_ID=O1|TAG=T1|CANCEL_REASON=CORPORATE_ACTION|NEW_FIELD=x"
        ),
    )
    assert done == DoneEvent("O1", "T1")
    ack = to_event(
        session,
        alf.parse_response(  # type: ignore[arg-type]
            "ACK|ORDER_ID=O2|ACCEPTED=FALSE|TAG=T2|REJECT_CODE=SOME_NEW_CODE|REASON=x"
        ),
    )
    assert isinstance(ack, AckEvent)
    assert (ack.accepted, ack.code) == (False, "SOME_NEW_CODE")


# -- CALF --------------------------------------------------------------------


def test_the_calf_market_state_ignores_an_unknown_channel_and_type() -> None:
    state = MarketState()
    state.apply(parse_calf("MD|CH=TOP|SYM=AAPL|SEQ=1|BID=100.00|ASK=100.10"))
    state.apply(parse_calf("CA|CH=CORP|SYM=AAPL|SEQ=1|KIND=SPLIT"))
    state.apply(parse_calf("NOTICE|CH=TOP|SYM=AAPL|SEQ=2|TEXT=new type"))
    state.apply(parse_calf("MD|CH=TOP|SYM=AAPL|SEQ=3|BID=100.01|NEW_FIELD=x"))
    top = state.top("AAPL")
    assert top is not None and (top.bid, top.ask) == ("100.01", "100.10")


def test_the_calf_market_state_applies_only_the_types_it_knows() -> None:
    """An unknown message type on a known channel is ignored, even when its
    fields look like that channel's: a later CALF1 may send one with a
    different meaning. (Fails today: the state applied by channel alone.)"""
    state = MarketState()
    state.apply(parse_calf("SNAP|CH=TOP|SYM=AAPL|SEQ=1|BID=100.00|ASK=100.10"))
    state.apply(parse_calf("SNAP|CH=STATE|SYM=*|SEQ=1|SESSION=CONTINUOUS"))
    state.apply(parse_calf("SNAP|CH=DEPTH|SYM=AAPL|SEQ=1|BIDS=100.00:5:1|ASKS="))
    state.apply(parse_calf("SNAP|CH=CB|SYM=AAPL|SEQ=1|STATUS=ACTIVE"))
    for line in (
        "ADJUST|CH=TOP|SYM=AAPL|SEQ=2|BID=50.00|ASK=50.05",
        "PLAN|CH=STATE|SYM=*|SEQ=2|SESSION=CLOSED",
        "ADJUST|CH=DEPTH|SYM=AAPL|SEQ=2|BIDS=50.00:5:1|ASKS=",
        "PLAN|CH=CB|SYM=AAPL|SEQ=2|STATUS=HALTED",
    ):
        state.apply(parse_calf(line))
    top = state.top("AAPL")
    assert top is not None and (top.bid, top.ask) == ("100.00", "100.10")
    assert state.session == "CONTINUOUS"
    depth = state.depth("AAPL")
    assert depth is not None and depth.bids[0].price == "100.00"
    halt = state.halt("AAPL")
    assert halt is not None and halt.status == "ACTIVE"


def test_the_calf_client_counts_seq_on_an_unknown_type_and_asks_no_replay() -> None:
    """A new message type on a subscribed channel carries that channel's
    SEQ: the client hands it on and counts it, so the next known message is
    not a gap and no RESUME goes out."""
    gateway = StubGateway()
    client = _client(gateway)
    frames: list[str] = []
    thread = threading.Thread(
        target=lambda: client.run(on_frame=lambda f: frames.append(f.msg_type)),
        daemon=True,
    )
    thread.start()
    try:
        gateway.wait_ready()
        _wait_for(lambda: gateway.sent_matching("SUB"), label="the SUB")
        gateway.send(
            "SNAP|CH=TOP|SYM=AAPL|SEQ=1|BID=100.00|ASK=100.10",
            "NOTICE|CH=TOP|SYM=AAPL|SEQ=2|TEXT=new in a later CALF1",
            "GREETING|TEXT=no channel at all",
            "MD|CH=TOP|SYM=AAPL|SEQ=3|BID=100.01|NEW_FIELD=x",
        )
        _wait_for(lambda: "MD" in frames, label="the MD after the unknown lines")
        assert frames[-4:] == ["SNAP", "NOTICE", "GREETING", "MD"]
        assert gateway.sent_matching("RESUME") == []
    finally:
        client.stop()
        gateway.close()
        thread.join(timeout=2)


# -- the spies -----------------------------------------------------------------


def test_the_calf_and_ralf_spies_print_an_unknown_type() -> None:
    line = calf_format(parse_calf("NOTICE|CH=CORP|SYM=AAPL|SEQ=4|KIND=SPLIT"))
    assert "NOTICE" in line and "KIND=SPLIT" in line
    line = ralf_format(parse_ralf("ALLOC|CH=CLEARING|SYM=AAPL|SEQ=9|QTY=5"))
    assert "ALLOC" in line and "QTY=5" in line


def test_the_dc_spy_labels_an_unknown_event_type() -> None:
    line = dc_format(
        "drop_copy.event.TRADER01",
        {
            "seq": 7,
            "gateway_id": "TRADER01",
            "event_type": "position.adjusted",
            "symbol": "AAPL",
            "net_qty": 200,
        },
    )
    assert "TYPE=position.adjusted" in line and "net_qty=200" in line
