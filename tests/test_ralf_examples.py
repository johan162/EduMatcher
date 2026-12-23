from __future__ import annotations

import importlib.util
import errno
import os
from pathlib import Path
import pty
import select
import shutil
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Generator
from types import ModuleType
from typing import Protocol, cast

import pytest
import zmq

from edumatcher.models.message import dumps
from edumatcher.ralf_gateway.config import RalfGatewayConfig
from edumatcher.ralf_gateway.gateway import RalfGateway
from tests.conftest import wait_for_listener, free_ports

EXAMPLE_DIR = Path("docs/examples/ralf")


class _LineReader(Protocol):
    def recv_line(self) -> str: ...


class _RalfMessage(Protocol):
    msg_type: str
    fields: dict[str, str]


class _ParserModule(Protocol):
    def parse_ralf_line(self, line: str) -> _RalfMessage: ...


def _load_module(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise AssertionError(f"failed to load module from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def example_subscriber_module() -> Generator[ModuleType, None, None]:
    _load_module("ralf_parser", EXAMPLE_DIR / "ralf_parser.py")
    module = _load_module("ralf_subscriber_example", EXAMPLE_DIR / "ralf_subscriber.py")
    try:
        yield module
    finally:
        sys.modules.pop("ralf_parser", None)
        sys.modules.pop("ralf_subscriber_example", None)


def _read_pty_output(
    fd: int,
    predicate: Callable[[str], bool],
    timeout: float,
    proc: subprocess.Popen[bytes] | None = None,
) -> str:
    output = ""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc is not None and proc.poll() is not None:
            break
        remaining = max(0.0, deadline - time.monotonic())
        ready, _, _ = select.select([fd], [], [], min(0.2, remaining))
        if not ready:
            continue
        try:
            raw = os.read(fd, 4096)
        except OSError as exc:
            # On Linux PTYs, reading after child exit can raise EIO instead of EOF.
            if exc.errno == errno.EIO:
                break
            raise
        if not raw:
            break
        chunk = raw.decode("utf-8", errors="replace")
        output += chunk
        if predicate(output):
            return output
    if proc is not None and proc.poll() is not None:
        raise AssertionError(
            f"subscriber exited rc={proc.returncode} before expected output; output was:\n{output}"
        )
    raise AssertionError(output)


def _recv_exec(
    reader: _LineReader,
    parser_module: _ParserModule,
    timeout: float = 2.0,
) -> _RalfMessage:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        msg = parser_module.parse_ralf_line(reader.recv_line())
        if msg.msg_type == "EXEC":
            return msg
    raise AssertionError("did not receive EXEC event")


def _send_trade_executed(pub: zmq.Socket[bytes], exec_id: str) -> None:
    pub.send_multipart(
        [
            b"trade.executed",
            dumps(
                {
                    "id": exec_id,
                    "symbol": "AAPL",
                    "buy_order_id": "B1",
                    "sell_order_id": "S1",
                    "buy_gateway_id": "GW1",
                    "sell_gateway_id": "GW2",
                    "price": 150.25,
                    "quantity": 100,
                    "aggressor_side": "BUY",
                    "ts_ns": time.time_ns(),
                }
            ),
        ]
    )


@pytest.fixture()
def running_gateway() -> Generator[tuple[zmq.Socket[bytes], int], None, None]:
    engine_port, gateway_port = free_ports(2)
    engine_addr = f"tcp://127.0.0.1:{engine_port}"

    cfg = RalfGatewayConfig(
        name="ralf-example-test",
        bind_address="127.0.0.1",
        port=gateway_port,
        engine_pub_addr=engine_addr,
        replay_retention_sec=60,
        heartbeat_interval_sec=60,
        idle_timeout_sec=30,
        max_client_queue=1000,
    )

    gateway = RalfGateway(cfg)
    thread = threading.Thread(target=gateway.run, daemon=True)
    thread.start()
    wait_for_listener("127.0.0.1", gateway_port)

    ctx: zmq.Context[zmq.Socket[bytes]] = zmq.Context.instance()
    pub = ctx.socket(zmq.PUB)
    pub.bind(engine_addr)
    time.sleep(0.15)

    try:
        yield pub, gateway_port
    finally:
        gateway.stop()
        thread.join(timeout=2)
        pub.close()
        sys.modules.pop("ralf_parser", None)
        sys.modules.pop("ralf_subscriber_example", None)


def test_ralf_example_files_exist() -> None:
    expected = {
        "ralf_parser.py",
        "ralf_subscriber.py",
        "ralf_parser.h",
        "ralf_parser.c",
        "ralf_subscriber.c",
        "Makefile",
        "README.md",
    }
    found = {p.name for p in EXAMPLE_DIR.iterdir()}
    assert expected.issubset(found)


def test_python_example_subscribes_and_parses_gateway_exec(
    running_gateway: tuple[zmq.Socket[bytes], int],
) -> None:
    pub, gateway_port = running_gateway
    parser_module = cast(
        _ParserModule, _load_module("ralf_parser", EXAMPLE_DIR / "ralf_parser.py")
    )
    subscriber_module = _load_module(
        "ralf_subscriber_example", EXAMPLE_DIR / "ralf_subscriber.py"
    )

    with socket.create_connection(("127.0.0.1", gateway_port), timeout=2) as sock:
        reader = subscriber_module.LineReader(sock)
        subscriber_module.send_line(
            sock,
            "HELLO",
            {
                "CLIENT": "py-example",
                "PROTO": "RALF1",
                "ROLE": "AUDIT",
                "LASTSEQ": "0",
            },
        )
        welcome = parser_module.parse_ralf_line(reader.recv_line())
        assert welcome.msg_type == "WELCOME"
        assert welcome.fields["ROLE"] == "AUDIT"

        subscriber_module.subscribe(
            sock,
            ["CLEARING", "DROP_COPY", "AUDIT"],
            "*",
        )
        # One SUB covering all three channels gets exactly one SNAP in reply
        # (CH accepts a comma-separated list; see gateway._handle_sub and
        # subscribe()'s own docstring) -- not one SNAP per channel.
        snap = parser_module.parse_ralf_line(reader.recv_line())
        assert snap.msg_type == "SNAP"
        assert snap.fields["CH"] == "CLEARING,DROP_COPY,AUDIT"

        # PUB/SUB startup can drop early messages until subscriptions propagate.
        # Send a short burst so at least one EXEC lands deterministically.
        for _ in range(10):
            _send_trade_executed(pub, "EX-PY-1")
            time.sleep(0.02)

        exec_msg = _recv_exec(reader, parser_module)
        assert exec_msg.fields["EXEC_ID"] == "EX-PY-1"
        assert exec_msg.fields["SYM"] == "AAPL"


def test_python_example_eod_tally_resets_per_channel(
    example_subscriber_module: ModuleType,
) -> None:
    subscriber_module = example_subscriber_module
    tracker = subscriber_module.ExecTracker()
    fields = {"EXEC_ID": "EX-1", "SYM": "AAPL", "QTY": "100"}

    tracker.observe("CLEARING", fields)
    tracker.observe("AUDIT", fields)
    clearing_eod = tracker.take_eod_tally("CLEARING", "AAPL")
    audit_eod = tracker.take_eod_tally("AUDIT", "AAPL")
    assert clearing_eod.unique_trades == audit_eod.unique_trades == 1
    assert clearing_eod.total_qty == audit_eod.total_qty == 100
    assert tracker.tally_for("AAPL").unique_trades == 1

    tracker.observe("CLEARING", {"EXEC_ID": "EX-2", "SYM": "AAPL", "QTY": "50"})
    second_eod = tracker.take_eod_tally("CLEARING", "AAPL")
    assert second_eod.unique_trades == 1
    assert second_eod.total_qty == 50
    assert tracker.take_eod_tally("CLEARING", "AAPL").unique_trades == 0


def test_python_example_combined_snapshot_does_not_consume_channel_tracker(
    example_subscriber_module: ModuleType,
) -> None:
    subscriber_module = example_subscriber_module
    seq_tracker = subscriber_module.ChannelSequenceTracker()
    exec_tracker = subscriber_module.ExecTracker()

    subscriber_module._handle_message(
        subscriber_module.RalfMessage(
            "SNAP", {"CH": "CLEARING,DROP_COPY,AUDIT", "SEQ": "9"}
        ),
        seq_tracker,
        exec_tracker,
    )
    for channel in ("CLEARING", "DROP_COPY", "AUDIT"):
        subscriber_module._handle_message(
            subscriber_module.RalfMessage(
                "EXEC",
                {
                    "CH": channel,
                    "SYM": "AAPL",
                    "SEQ": "1",
                    "EXEC_ID": f"EX-{channel}",
                    "QTY": "1",
                },
            ),
            seq_tracker,
            exec_tracker,
        )

    assert set(seq_tracker._last_seq) == {"CLEARING", "DROP_COPY", "AUDIT"}


def test_c_example_builds_and_receives_gateway_exec(
    running_gateway: tuple[zmq.Socket[bytes], int],
) -> None:
    if shutil.which("make") is None or shutil.which("cc") is None:
        pytest.skip("make and cc are required for the C RALF example test")

    pub, gateway_port = running_gateway
    subprocess.run(
        ["make", "clean"],
        cwd=EXAMPLE_DIR,
        check=True,
    )
    subprocess.run(
        ["make"],
        cwd=EXAMPLE_DIR,
        check=True,
    )

    master_fd, slave_fd = pty.openpty()
    proc = subprocess.Popen(
        ["./ralf_subscriber", "127.0.0.1", str(gateway_port), "CLEARING"],
        cwd=EXAMPLE_DIR,
        stdin=subprocess.DEVNULL,
        stdout=slave_fd,
        stderr=slave_fd,
    )
    os.close(slave_fd)

    try:
        startup_output = _read_pty_output(
            master_fd,
            lambda text: (
                "WELCOME type=WELCOME" in text
                and "as role=CLEARING" in text
                and "SNAP  CH=CLEARING" in text
            ),
            timeout=10.0,
            proc=proc,
        )
        assert "WELCOME type=WELCOME" in startup_output
        assert "as role=CLEARING" in startup_output
        assert "SNAP  CH=CLEARING" in startup_output

        # handle_message()'s real EXEC format is
        # "EXEC  %-8s %6s @ %10s %-4s ch=%s%s\n" (ralf_subscriber.c) --
        # e.g. "EXEC  AAPL       100 @     150.25 BUY  ch=CLEARING" --
        # not "MSG type=EXEC CH=...".
        _send_trade_executed(pub, "EX-C-1")
        event_output = _read_pty_output(
            master_fd,
            lambda text: "EXEC  AAPL" in text and "ch=CLEARING" in text,
            timeout=5.0,
            proc=proc,
        )
        assert "EXEC  AAPL" in event_output
        assert "ch=CLEARING" in event_output

        for exec_id in ("EX-C-1", "EX-C-2"):
            if exec_id == "EX-C-2":
                _send_trade_executed(pub, exec_id)
                _read_pty_output(
                    master_fd,
                    lambda text: "EXEC  AAPL" in text and "ch=CLEARING" in text,
                    timeout=5.0,
                    proc=proc,
                )
            pub.send_multipart([b"system.eod", dumps({"books": [{"symbol": "AAPL"}]})])
            eod_output = _read_pty_output(
                master_fd,
                lambda text: (
                    "EOD   AAPL" in text
                    and "gateway TRADE_COUNT=1" in text
                    and "client tallied 1 unique trade(s), 100 total qty" in text
                ),
                timeout=5.0,
                proc=proc,
            )
            assert "gateway TRADE_COUNT=1" in eod_output
    finally:
        proc.terminate()
        proc.wait(timeout=5)
        os.close(master_fd)


def test_python_example_single_channel_snap_rebaselines_without_a_gap(
    example_subscriber_module: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    """After a REPLAY_MISS (e.g. a gateway restart) the SNAP's SEQ can be
    lower than anything seen; it must reset the baseline, not raise a gap."""
    subscriber_module = example_subscriber_module
    seq_tracker = subscriber_module.ChannelSequenceTracker()
    exec_tracker = subscriber_module.ExecTracker()

    def feed(msg_type: str, seq: str, exec_id: str = "") -> None:
        fields = {"CH": "CLEARING", "SYM": "AAPL", "SEQ": seq, "QTY": "1"}
        if exec_id:
            fields["EXEC_ID"] = exec_id
        subscriber_module._handle_message(
            subscriber_module.RalfMessage(msg_type, fields), seq_tracker, exec_tracker
        )

    feed("EXEC", "500", "EX-1")
    feed("SNAP", "0")
    feed("EXEC", "1", "EX-2")
    assert "sequence gap" not in capsys.readouterr().err


def test_python_example_exits_when_the_handshake_is_refused(
    running_gateway: tuple[zmq.Socket[bytes], int],
) -> None:
    """A non-integer LASTSEQ gets ERR|CODE=BAD_MESSAGE in reply to HELLO and
    the session is closed; the example must not go on to subscribe."""
    _pub, gateway_port = running_gateway
    proc = subprocess.run(
        [
            sys.executable,
            "ralf_subscriber.py",
            "--port",
            str(gateway_port),
            "--lastseq",
            "abc",
        ],
        cwd=EXAMPLE_DIR,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert proc.returncode == 1
    assert "handshake refused: ERR BAD_MESSAGE" in proc.stderr
    assert "Subscribed" not in proc.stdout


def test_python_example_hello_sends_epoch_with_lastseq(
    example_subscriber_module: ModuleType,
) -> None:
    """WP-RALF01: a resume names the gateway run its LASTSEQ came from."""
    hello = example_subscriber_module.hello_fields
    assert hello("c", "CLEARING", "42", "9f3c2a71") == {
        "CLIENT": "c",
        "PROTO": "RALF1",
        "ROLE": "CLEARING",
        "LASTSEQ": "42",
        "EPOCH": "9f3c2a71",
    }
    assert "EPOCH" not in hello("c", "CLEARING", "0", "")


def test_python_example_checks_gaps_only_on_all_symbol_subscriptions(
    example_subscriber_module: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    """SEQ is per channel across every symbol: on a SYM=AAPL subscription it
    jumps whenever another symbol trades (RALF review C4)."""
    module = example_subscriber_module

    def feed(tracker: object, seqs: list[str]) -> None:
        for seq in seqs:
            module._handle_message(
                module.RalfMessage(
                    "EXEC",
                    {"CH": "DROP_COPY", "SYM": "AAPL", "SEQ": seq, "EXEC_ID": seq},
                ),
                tracker,
                module.ExecTracker(),
            )

    feed(module.ChannelSequenceTracker("AAPL"), ["202", "204", "206"])
    assert "sequence gap" not in capsys.readouterr().err
    feed(module.ChannelSequenceTracker("*"), ["202", "204"])
    assert "sequence gap on channel DROP_COPY" in capsys.readouterr().err


def test_python_example_counts_seq_on_an_unknown_type(
    example_subscriber_module: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    """WP-REL35 (Q11): a later RALF1 may add a message type on a channel; the
    example shows it and counts its SEQ, so the next EXEC is no gap."""
    module = example_subscriber_module
    seq_tracker = module.ChannelSequenceTracker("*")
    exec_tracker = module.ExecTracker()
    for msg_type, fields in (
        (
            "EXEC",
            {"CH": "CLEARING", "SYM": "AAPL", "SEQ": "1", "EXEC_ID": "E1", "QTY": "1"},
        ),
        ("ALLOC", {"CH": "CLEARING", "SYM": "AAPL", "SEQ": "2", "QTY": "1"}),
        (
            "EXEC",
            {
                "CH": "CLEARING",
                "SYM": "AAPL",
                "SEQ": "3",
                "EXEC_ID": "E2",
                "QTY": "1",
                "NEW_FIELD": "x",
            },
        ),
    ):
        module._handle_message(
            module.RalfMessage(msg_type, fields), seq_tracker, exec_tracker
        )
    captured = capsys.readouterr()
    assert "sequence gap" not in captured.err
    assert "ALLOC" in captured.out
