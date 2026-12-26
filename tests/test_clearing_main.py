"""
Tests for the pm-clearing v2 main process.

ZMQ strategy: real in-process sockets (inproc://) for integration tests.
The tests create an XPUB socket, bind it to an inproc address, start the
clearing process in a thread with a matching SUB socket, then publish trade
messages and assert the DB is updated correctly.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Generator
from pathlib import Path
from typing import Any, cast

import pytest
import zmq

from edumatcher.clearing.main import (
    ClearingProcess,
    _to_trade_event_row,
    _trade_from_payload,
)
from edumatcher.clearing.store import (
    open_writer_connection,
    query_close_snapshots,
    query_positions,
    query_session_events,
    query_sessions,
    query_trades,
)
from edumatcher.models.clock import now_ns
from edumatcher.models.trade import Trade, reset_trade_ids_for_tests, set_run_seq
from edumatcher.models.message import make_trade_msg, decode

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_trade(
    trade_id: str,
    symbol: str = "AAPL",
    price: int = 1000,
    qty: int = 10,
    buy_gw: str = "GW_BUY",
    sell_gw: str = "GW_SELL",
) -> Trade:
    """Create a Trade with a fixed id (bypassing the counter)."""
    reset_trade_ids_for_tests()
    set_run_seq(1)
    t = Trade.create(
        symbol=symbol,
        buy_order_id="O_BUY",
        sell_order_id="O_SELL",
        buy_gateway_id=buy_gw,
        sell_gateway_id=sell_gw,
        price=price,
        quantity=qty,
        aggressor_side="BUY",
        tick_decimals=2,
    )
    # Override the auto-generated id so tests can be deterministic.
    object.__setattr__(t, "id", trade_id)
    return t


def _encode_trade(trade: Trade) -> list[bytes]:
    """Encode a trade as a two-frame ZMQ message."""
    topic = b"trade.executed"
    payload = json.dumps(trade.to_wire()).encode()
    return [topic, payload]


def _seed_position(process: ClearingProcess, net_qty: int) -> None:
    process._conn.execute(
        "INSERT INTO gateway_symbol_positions (gateway_id, symbol, net_qty,"
        " avg_cost, realized_pnl, unrealized_pnl, mark_price, tick_decimals,"
        " buy_qty, sell_qty, buy_notional, sell_notional, updated_ts_ns)"
        " VALUES ('GW_A', 'AAPL', ?, 1000.0, 0.0, 0.0, 1000, 2, 0, 0, 0, 0, 1)",
        (net_qty,),
    )
    process._conn.commit()


class _InprocPublisher:
    """
    Thin wrapper that manages an inproc XPUB socket for one test.

    Uses a unique address per test to avoid cross-test interference.
    """

    def __init__(self, addr: str) -> None:
        self._ctx: zmq.Context[zmq.Socket[bytes]] = zmq.Context.instance()
        self._pub: zmq.Socket = self._ctx.socket(zmq.XPUB)
        self._pub.setsockopt(zmq.XPUB_VERBOSE, 1)
        self._pub.bind(addr)

    def wait_for_subscription(self, topic: bytes, timeout: float = 5.0) -> None:
        """Wait until a subscriber confirms its topic filter is installed."""
        expected = b"\x01" + topic
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not self._pub.poll(int(remaining * 1000)):
                raise AssertionError(
                    f"no subscriber registered for topic {topic!r} within {timeout}s"
                )
            event = self._pub.recv()
            if event == expected:
                return

    def publish(self, trade: Trade) -> None:
        self._pub.send_multipart(_encode_trade(trade))

    def close(self) -> None:
        self._pub.close(linger=0)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "clearing_test.db"


@pytest.fixture()
def zmq_addr(request: pytest.FixtureRequest) -> str:
    """Unique inproc address per test to avoid socket reuse."""
    safe = request.node.nodeid.replace("/", "_").replace(":", "_").replace("::", "_")
    return f"inproc://test-{safe}"


# ---------------------------------------------------------------------------
# Unit tests: _to_trade_event_row
# ---------------------------------------------------------------------------


class TestToTradeEventRow:
    def test_fields_populated(self) -> None:
        trade = _make_trade("T1", symbol="AAPL", price=500, qty=20)
        row = _to_trade_event_row(trade, ingest_ts_ns=42)

        assert row.id == "T1"
        assert row.symbol == "AAPL"
        assert row.price == 500
        assert row.quantity == 20
        assert row.ingest_ts_ns == 42
        assert row.buy_gateway_id == "GW_BUY"
        assert row.sell_gateway_id == "GW_SELL"
        assert row.trade_date != ""  # should be a YYYY-MM-DD string

    def test_trade_date_format(self) -> None:
        trade = _make_trade("T2")
        row = _to_trade_event_row(trade, ingest_ts_ns=1)
        import re

        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", row.trade_date)

    def test_empty_order_ids_become_none(self) -> None:
        reset_trade_ids_for_tests()
        set_run_seq(1)
        t = Trade.create(
            symbol="MSFT",
            buy_order_id="",
            sell_order_id="",
            buy_gateway_id="GW_A",
            sell_gateway_id="GW_B",
            price=100,
            quantity=5,
            aggressor_side="SELL",
            tick_decimals=2,
        )
        row = _to_trade_event_row(t, ingest_ts_ns=1)
        assert row.buy_order_id is None
        assert row.sell_order_id is None


# ---------------------------------------------------------------------------
# Integration tests: ClearingProcess with real inproc ZMQ
# ---------------------------------------------------------------------------


class TestClearingProcessIntegration:
    """
    Integration tests using real inproc:// ZMQ sockets.

    Pattern for each test:
    1. Bind an XPUB socket to an inproc address.
    2. Create ClearingProcess (not yet running).
    3. Start process.run() in a daemon thread so the SUB connects.
    4. Wait for the SUB socket to install its topic subscription when needed.
    5. Publish trade messages.
    6. Wait for receive + flush when the test needs persistence confirmation.
    7. Stop process and join thread.
    8. Assert DB state.
    """

    @staticmethod
    def _start(process: ClearingProcess) -> threading.Thread:
        t = threading.Thread(target=process.run, daemon=True)
        t.start()
        return t

    @staticmethod
    def _stop(process: ClearingProcess, thread: threading.Thread) -> None:
        process.stop()
        thread.join(timeout=3.0)

    def test_running_process_answers_health_ping_with_utc_timestamp(
        self, db_path: Path, zmq_addr: str
    ) -> None:
        """The ping is answered from the receive loop itself, so a reply
        proves that loop is pumping, and the socket is released on stop."""
        from datetime import datetime

        from edumatcher.clearing import main as clearing_main
        from edumatcher.messaging.bus import get_context

        # conftest swaps in a per-test inproc address on the module itself, so
        # it has to be read from there at run time, not imported from config.
        health_addr: str = getattr(clearing_main, "CLEARING_HEALTH_BIND_ADDR")

        pub = _InprocPublisher(zmq_addr)
        process = ClearingProcess(
            pub_addr=zmq_addr,
            db_path=db_path,
            print_every=0,
            retention_days=3650,
        )
        t = self._start(process)
        # inproc needs the shared context and an already-bound endpoint.
        req = get_context().socket(zmq.REQ)
        req.setsockopt(zmq.LINGER, 0)
        req.setsockopt(zmq.RCVTIMEO, 3000)
        try:
            deadline = time.monotonic() + 3.0
            while True:
                try:
                    req.connect(health_addr)
                    break
                except zmq.ZMQError:
                    if time.monotonic() > deadline:
                        raise
                    time.sleep(0.02)
            req.send(b"ping")
            reply = req.recv()
        finally:
            req.close(0)
            self._stop(process, t)
            pub.close()

        assert datetime.fromisoformat(reply.decode()).tzinfo is not None
        assert not t.is_alive()

    def test_single_trade_appears_in_db(self, db_path: Path, zmq_addr: str) -> None:
        pub = _InprocPublisher(zmq_addr)
        process = ClearingProcess(
            pub_addr=zmq_addr,
            db_path=db_path,
            flush_size=1,
            flush_interval_sec=10.0,
            print_every=0,
            retention_days=3650,
        )
        t = self._start(process)
        try:
            pub.wait_for_subscription(b"trade.executed")

            pub.publish(_make_trade("T-SINGLE"))
            deadline = time.monotonic() + 5.0
            while process._trades_settled == 0 and time.monotonic() < deadline:
                time.sleep(0.01)
            assert (
                process._trades_settled == 1
            ), "clearing did not flush the published trade"
        finally:
            self._stop(process, t)
            pub.close()

        conn = open_writer_connection(db_path)
        ids = [r["id"] for r in query_trades(conn)]
        conn.close()
        assert "T-SINGLE" in ids

    def test_trades_already_published_when_stopped_are_kept(
        self, db_path: Path, zmq_addr: str
    ) -> None:
        pub = _InprocPublisher(zmq_addr)
        process = ClearingProcess(
            pub_addr=zmq_addr,
            db_path=db_path,
            flush_size=1000,
            flush_interval_sec=10.0,
            print_every=0,
            retention_days=3650,
        )
        t = self._start(process)
        time.sleep(0.2)

        for i in range(200):
            pub.publish(_make_trade(f"T-{i}"))
        self._stop(process, t)  # no pause: most are still queued in the socket
        pub.close()

        conn = open_writer_connection(db_path)
        count = conn.execute("SELECT COUNT(*) FROM trade_events").fetchone()[0]
        conn.close()
        assert count == 200

    def test_multiple_trades_flush_on_size(self, db_path: Path, zmq_addr: str) -> None:
        pub = _InprocPublisher(zmq_addr)
        process = ClearingProcess(
            pub_addr=zmq_addr,
            db_path=db_path,
            flush_size=3,
            flush_interval_sec=10.0,
            print_every=0,
            retention_days=3650,
        )
        t = self._start(process)
        time.sleep(0.2)

        for i in range(3):
            pub.publish(_make_trade(f"T-{i}"))
        time.sleep(0.3)

        self._stop(process, t)
        pub.close()

        conn = open_writer_connection(db_path)
        count = conn.execute("SELECT COUNT(*) FROM trade_events").fetchone()[0]
        conn.close()
        assert count == 3

    def test_positions_updated_after_flush(self, db_path: Path, zmq_addr: str) -> None:
        pub = _InprocPublisher(zmq_addr)
        process = ClearingProcess(
            pub_addr=zmq_addr,
            db_path=db_path,
            flush_size=1,
            flush_interval_sec=10.0,
            print_every=0,
            retention_days=3650,
        )
        t = self._start(process)
        time.sleep(0.2)

        pub.publish(_make_trade("T-POS", price=100, qty=50))
        time.sleep(0.3)

        self._stop(process, t)
        pub.close()

        conn = open_writer_connection(db_path)
        rows = query_positions(conn, gateway="GW_BUY")
        conn.close()
        assert len(rows) == 1
        assert rows[0]["net_qty"] == 50

    def test_flush_now_writes_buffer(self, db_path: Path, zmq_addr: str) -> None:
        pub = _InprocPublisher(zmq_addr)
        process = ClearingProcess(
            pub_addr=zmq_addr,
            db_path=db_path,
            flush_size=100,
            flush_interval_sec=60.0,
            print_every=0,
            retention_days=3650,
        )
        t = self._start(process)
        time.sleep(0.2)

        pub.publish(_make_trade("T-MANUAL"))
        time.sleep(0.1)

        # flush_now is thread-safe; the trade may already be in the buffer.
        process.flush_now()

        self._stop(process, t)
        pub.close()

        conn = open_writer_connection(db_path)
        count = conn.execute("SELECT COUNT(*) FROM trade_events").fetchone()[0]
        conn.close()
        assert count >= 1

    def test_malformed_message_does_not_crash(
        self, db_path: Path, zmq_addr: str
    ) -> None:
        """Garbage bytes should be logged and skipped, not crash the process."""
        ctx: zmq.Context[zmq.Socket[bytes]] = zmq.Context.instance()
        pub: zmq.Socket = ctx.socket(zmq.PUB)
        pub.bind(zmq_addr)

        process = ClearingProcess(
            pub_addr=zmq_addr,
            db_path=db_path,
            flush_size=1,
            flush_interval_sec=10.0,
            print_every=0,
            retention_days=3650,
        )
        t = self._start(process)
        time.sleep(0.2)

        pub.send_multipart([b"trade.executed", b"NOT_JSON_{{{"])
        time.sleep(0.2)

        self._stop(process, t)
        pub.close(linger=0)

        assert db_path.exists()

    def test_duplicate_trade_not_inserted_twice(
        self, db_path: Path, zmq_addr: str
    ) -> None:
        pub = _InprocPublisher(zmq_addr)
        process = ClearingProcess(
            pub_addr=zmq_addr,
            db_path=db_path,
            flush_size=1,
            flush_interval_sec=10.0,
            print_every=0,
            retention_days=3650,
        )
        t = self._start(process)
        time.sleep(0.2)

        trade = _make_trade("T-DUPE")
        pub.publish(trade)
        time.sleep(0.15)
        pub.publish(trade)
        time.sleep(0.2)

        self._stop(process, t)
        pub.close()

        conn = open_writer_connection(db_path)
        count = conn.execute(
            "SELECT COUNT(*) FROM trade_events WHERE id = 'T-DUPE'"
        ).fetchone()[0]
        conn.close()
        assert count == 1

    def test_db_survives_restart(self, db_path: Path, zmq_addr: str) -> None:
        """Data written in first run should still be present on re-open."""
        pub = _InprocPublisher(zmq_addr)
        process = ClearingProcess(
            pub_addr=zmq_addr,
            db_path=db_path,
            flush_size=1,
            flush_interval_sec=10.0,
            print_every=0,
            retention_days=3650,
        )
        t = self._start(process)
        time.sleep(0.2)

        pub.publish(_make_trade("T-PERSIST", price=200, qty=30))
        time.sleep(0.3)

        self._stop(process, t)
        pub.close()

        conn = open_writer_connection(db_path)
        rows = query_trades(conn)
        conn.close()
        assert any(r["id"] == "T-PERSIST" for r in rows)


class TestClearingMainCli:
    def test_flush_size_validation(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        from edumatcher.clearing.main import main

        monkeypatch.setattr(
            "sys.argv",
            ["pm-clearing", "--flush-size", "0"],
        )
        with pytest.raises(SystemExit) as exc_info:
            main()
        assert exc_info.value.code == 2

    def test_flush_interval_validation(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        from edumatcher.clearing.main import main

        monkeypatch.setattr(
            "sys.argv",
            ["pm-clearing", "--flush-interval", "0.0"],
        )
        with pytest.raises(SystemExit) as exc_info:
            main()
        assert exc_info.value.code == 2

    def test_version_flag(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from edumatcher.clearing.main import main

        monkeypatch.setattr("sys.argv", ["pm-clearing", "--version"])
        with pytest.raises(SystemExit) as exc_info:
            main()
        assert exc_info.value.code == 0


def test_open_writer_connection_sql_trace_logs_statements(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    db_path = tmp_path / "clearing_sql_trace.db"
    caplog.set_level(logging.DEBUG, logger="edumatcher.clearing.sql")

    conn = open_writer_connection(db_path, sql_trace=True)
    try:
        conn.execute("SELECT 1").fetchone()
    finally:
        conn.close()

    assert any("SELECT 1" in rec.message for rec in caplog.records)


class TestPrintEvery:
    def test_the_printed_table_includes_the_trade_that_triggered_it(
        self, db_path: Path, zmq_addr: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """--print-every 1 prints after each trade; trades are batched, so the
        table used to show the positions *before* that trade (and nothing at
        all after the first one)."""
        p = ClearingProcess(
            pub_addr=zmq_addr,
            db_path=db_path,
            flush_size=100,
            flush_interval_sec=60.0,
            print_every=1,
            retention_days=3650,
        )
        printed: list[dict[str, int]] = []

        def capture() -> None:
            printed.append(
                {pos.gateway_id: pos.net_qty for pos in p._ledger.all_positions()}
            )

        monkeypatch.setattr(p, "_print_pnl_table", capture)
        try:
            p._handle_message(_encode_trade(_make_trade("T-1", qty=10)))
            p._handle_message(_encode_trade(_make_trade("T-2", qty=5)))
        finally:
            p._conn.close()

        assert printed == [
            {"GW_BUY": 10, "GW_SELL": -10},
            {"GW_BUY": 15, "GW_SELL": -15},
        ]


class TestHandleEod:
    """Unit tests for ClearingProcess._handle_eod."""

    @pytest.fixture()
    def process(
        self, db_path: Path, zmq_addr: str
    ) -> Generator[ClearingProcess, None, None]:
        p = ClearingProcess(
            pub_addr=zmq_addr,
            db_path=db_path,
            flush_size=100,
            flush_interval_sec=60.0,
            print_every=0,
            retention_days=3650,
        )
        try:
            yield p
        finally:
            p._conn.close()

    def test_eod_writes_session_event(
        self, process: ClearingProcess, db_path: Path
    ) -> None:
        """EOD handler with a book.snapshot() last_price writes an EOD row."""
        payload = {
            "books": [
                {
                    "symbol": "AAPL",
                    "tick_decimals": 2,
                    "last_price": 150.0,
                    "bids": [{"price": 149.0, "qty": 10, "count": 1}],
                    "asks": [{"price": 151.0, "qty": 10, "count": 1}],
                }
            ]
        }
        process._handle_eod(payload)
        conn = open_writer_connection(db_path)
        rows = query_session_events(conn, event_type="EOD")
        conn.close()
        assert len(rows) == 1
        assert rows[0]["event_type"] == "EOD"

    def test_eod_snapshots_positions_when_the_day_has_no_close_snapshot(
        self, process: ClearingProcess, db_path: Path
    ) -> None:
        """Without a scheduler there is no CLOSED; the shutdown is the close."""
        process._conn.execute(
            "INSERT INTO gateway_symbol_positions (gateway_id, symbol, net_qty,"
            " avg_cost, realized_pnl, unrealized_pnl, mark_price, tick_decimals,"
            " buy_qty, sell_qty, buy_notional, sell_notional, updated_ts_ns)"
            " VALUES ('GW_A', 'AAPL', 10, 1000.0, 0.0, 0.0, 1000, 2, 0, 0, 0, 0, 1)"
        )
        process._conn.commit()
        process._handle_eod({"books": []})
        rows = query_close_snapshots(process._conn)
        assert [(r["gateway_id"], r["net_qty"]) for r in rows] == [("GW_A", 10)]

    def test_eod_keeps_an_existing_close_snapshot(
        self, process: ClearingProcess, db_path: Path
    ) -> None:
        """A real CLOSED snapshot is not overwritten by the later shutdown."""
        process._conn.execute(
            "INSERT INTO gateway_symbol_positions (gateway_id, symbol, net_qty,"
            " avg_cost, realized_pnl, unrealized_pnl, mark_price, tick_decimals,"
            " buy_qty, sell_qty, buy_notional, sell_notional, updated_ts_ns)"
            " VALUES ('GW_A', 'AAPL', 10, 1000.0, 0.0, 0.0, 1000, 2, 0, 0, 0, 0, 1)"
        )
        process._conn.commit()
        process._handle_session_state(
            {"state": "CONTINUOUS", "prev_state": "X", "ts_ns": now_ns()}
        )
        process._handle_session_state(
            {"state": "CLOSED", "prev_state": "X", "ts_ns": now_ns()}
        )
        process._conn.execute("UPDATE gateway_symbol_positions SET net_qty = 99")
        process._conn.commit()
        process._handle_eod({"books": []})
        rows = query_close_snapshots(process._conn)
        assert [(r["gateway_id"], r["net_qty"]) for r in rows] == [("GW_A", 10)]

    def test_without_a_close_the_last_shutdown_of_the_day_wins(
        self, process: ClearingProcess
    ) -> None:
        """No scheduler, engine stopped twice in a day: the afternoon counts."""
        _seed_position(process, 10)
        process._handle_eod({"books": []})
        process._conn.execute("UPDATE gateway_symbol_positions SET net_qty = 99")
        process._conn.commit()
        process._handle_eod({"books": []})
        rows = query_close_snapshots(process._conn)
        assert [r["net_qty"] for r in rows] == [99]

    def test_eod_after_trading_resumed_replaces_a_provisional_snapshot(
        self, process: ClearingProcess
    ) -> None:
        """The boot-time CLOSED snapshot is not final once trading went on."""
        _seed_position(process, 10)
        process._handle_session_state(
            {"state": "CLOSED", "prev_state": "X", "ts_ns": now_ns()}
        )
        process._handle_session_state(
            {"state": "CONTINUOUS", "prev_state": "X", "ts_ns": now_ns()}
        )
        process._conn.execute("UPDATE gateway_symbol_positions SET net_qty = 99")
        process._conn.commit()
        process._handle_eod({"books": []})
        rows = query_close_snapshots(process._conn)
        assert [r["net_qty"] for r in rows] == [99]

    def test_eod_uses_bid_ask_mid_when_no_last_trade(
        self, process: ClearingProcess, db_path: Path
    ) -> None:
        """When last_price is absent, mid = (best_bid+best_ask)//2 in ticks."""
        import json

        # book.snapshot() carries display-float prices in bids[0]/asks[0]; the
        # handler converts each to ticks (MSFT default 2 decimals) and averages.
        payload = {
            "books": [
                {
                    "symbol": "MSFT",
                    "tick_decimals": 2,
                    "bids": [{"price": 40.0, "qty": 5, "count": 1}],
                    "asks": [{"price": 41.0, "qty": 5, "count": 1}],
                }
            ]
        }
        process._handle_eod(payload)
        conn = open_writer_connection(db_path)
        rows = query_session_events(conn, event_type="EOD")
        conn.close()
        assert len(rows) == 1
        data = json.loads(rows[0]["payload_json"])
        # mid = (4000+4100)//2 = 4050 ticks
        assert data["eod_marks"].get("MSFT") == 4050

    def test_eod_empty_books_still_writes_sentinel(
        self, process: ClearingProcess, db_path: Path
    ) -> None:
        """EOD with no books still writes the sentinel row."""
        process._handle_eod({"books": []})
        conn = open_writer_connection(db_path)
        rows = query_session_events(conn, event_type="EOD")
        conn.close()
        assert len(rows) == 1

    def test_eod_applies_mark_to_existing_position(
        self, process: ClearingProcess, db_path: Path
    ) -> None:
        """EOD should update mark_price in the ledger for open positions."""
        # Manually create a position in the ledger.
        process._ledger.apply_trade(
            symbol="AAPL",
            buy_gateway_id="GW_BUY",
            sell_gateway_id="GW_SELL",
            price=10000,
            tick_decimals=2,
            quantity=10,
            ts_ns=1_000_000,
            ingest_ts_ns=1_000_001,
        )
        # book.snapshot() last_price is a display float; 120.0 → 12000 ticks.
        process._handle_eod(
            {
                "books": [
                    {
                        "symbol": "AAPL",
                        "tick_decimals": 2,
                        "bids": [],
                        "asks": [],
                        "last_price": 120.0,
                    }
                ]
            }
        )
        pos = process._ledger.position("GW_BUY", "AAPL")
        assert pos is not None
        assert pos.mark_price == 12000
        # CL-M4: mark and avg_cost are both in ticks, so unrealized_pnl is in
        # ticks — net_qty 10 * (12000 - 10000) = 20000 (no 100x unit error).
        assert pos.unrealized_pnl == pytest.approx(10 * (12000 - 10000))

    def test_eod_does_not_raise_on_bad_payload(self, process: ClearingProcess) -> None:
        """Malformed payload should be silently absorbed, not crash."""
        process._handle_eod(cast(dict[str, Any], None))

    def test_eod_triggers_retention_prune(self, db_path: Path, zmq_addr: str) -> None:
        """CL-L7: long-running clearing should prune old raw rows on EOD."""
        p = ClearingProcess(
            pub_addr=zmq_addr,
            db_path=db_path,
            flush_size=100,
            flush_interval_sec=60.0,
            print_every=0,
            retention_days=1,
        )
        try:
            # Insert one stale and one recent raw trade row directly.
            p._conn.execute(
                "INSERT INTO trade_events "
                "(id, ts_ns, trade_date, symbol, quantity, price, tick_decimals,"
                " buy_order_id, sell_order_id, buy_gateway_id, sell_gateway_id,"
                " aggressor_side, ingest_ts_ns)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    "OLD",
                    1,
                    "2000-01-01",
                    "AAPL",
                    1,
                    100,
                    2,
                    None,
                    None,
                    "GW1",
                    "GW2",
                    None,
                    1,
                ),
            )
            p._conn.execute(
                "INSERT INTO trade_events "
                "(id, ts_ns, trade_date, symbol, quantity, price, tick_decimals,"
                " buy_order_id, sell_order_id, buy_gateway_id, sell_gateway_id,"
                " aggressor_side, ingest_ts_ns)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    "RECENT",
                    2,
                    "2999-01-01",
                    "AAPL",
                    1,
                    100,
                    2,
                    None,
                    None,
                    "GW1",
                    "GW2",
                    None,
                    2,
                ),
            )
            p._conn.commit()

            p._handle_eod({"books": []})
            ids = [r[0] for r in p._conn.execute("SELECT id FROM trade_events")]
        finally:
            p._conn.close()

        assert "OLD" not in ids
        assert "RECENT" in ids


class TestHandleGatewayConnect:
    @pytest.fixture()
    def process(
        self, db_path: Path, zmq_addr: str
    ) -> Generator[ClearingProcess, None, None]:
        p = ClearingProcess(
            pub_addr=zmq_addr,
            db_path=db_path,
            flush_size=100,
            flush_interval_sec=60.0,
            print_every=0,
            retention_days=3650,
        )
        try:
            yield p
        finally:
            p._conn.close()

    def test_connect_records_row(self, process: ClearingProcess, db_path: Path) -> None:
        process._handle_gateway_connect({"gateway_id": "TRD01"})
        conn = open_writer_connection(db_path)
        rows = query_sessions(conn, gateway="TRD01")
        conn.close()
        assert len(rows) == 1
        assert rows[0]["disconnected_at_ns"] is None

    def test_connect_stores_ts_in_gw_connect_dict(
        self, process: ClearingProcess
    ) -> None:
        process._handle_gateway_connect({"gateway_id": "TRD02"})
        assert "TRD02" in process._gw_connect_ts

    def test_empty_gateway_id_is_ignored(
        self, process: ClearingProcess, db_path: Path
    ) -> None:
        process._handle_gateway_connect({"gateway_id": ""})
        conn = open_writer_connection(db_path)
        count = conn.execute("SELECT COUNT(*) FROM gateway_sessions").fetchone()[0]
        conn.close()
        assert count == 0

    def test_uppercase_normalisation(self, process: ClearingProcess) -> None:
        process._handle_gateway_connect({"gateway_id": "trader01"})  # lowercase
        assert "TRADER01" in process._gw_connect_ts


class TestHandleSessionState:
    def _proc(self, db_path: Path, zmq_addr: str) -> ClearingProcess:
        return ClearingProcess(
            pub_addr=zmq_addr,
            db_path=db_path,
            flush_size=100,
            flush_interval_sec=60.0,
            print_every=0,
            retention_days=3650,
        )

    def test_records_phase_row(self, db_path: Path, zmq_addr: str) -> None:
        """CL-M7: session.state is recorded as a PHASE row in session_events."""
        p = self._proc(db_path, zmq_addr)
        try:
            p._handle_session_state(
                {
                    "state": "continuous",
                    "prev_state": "opening_auction",
                    "ts_ns": now_ns(),
                }
            )
            rows = query_session_events(p._conn, event_type="PHASE")
        finally:
            p._conn.close()
        assert len(rows) == 1
        data = json.loads(rows[0]["payload_json"])
        assert data["state"] == "CONTINUOUS"
        assert data["prev_state"] == "opening_auction"

    def test_the_phase_row_carries_the_engine_time(
        self, db_path: Path, zmq_addr: str
    ) -> None:
        """X60: the row is stamped with the broadcast's ts_ns, the engine clock
        trades carry, not when clearing got to it. A receipt stamp lagged the
        open by 0.6 s and put UNP's first continuous trades in the auction."""
        engine_ts = now_ns() - 600_000_000
        p = self._proc(db_path, zmq_addr)
        try:
            p._handle_session_state(
                {"state": "CONTINUOUS", "prev_state": "X", "ts_ns": engine_ts}
            )
            rows = query_session_events(p._conn, event_type="PHASE")
        finally:
            p._conn.close()
        assert [r["ts_ns"] for r in rows] == [engine_ts]

    def test_empty_state_ignored(self, db_path: Path, zmq_addr: str) -> None:
        p = self._proc(db_path, zmq_addr)
        try:
            p._handle_session_state({})
            rows = query_session_events(p._conn, event_type="PHASE")
        finally:
            p._conn.close()
        assert rows == []

    @pytest.mark.parametrize(
        ("state", "retention_days", "left"),
        [
            ("CLOSED", 7, ["T-new"]),
            ("CONTINUOUS", 7, ["T-new", "T-old"]),
            ("CLOSED", 0, ["T-new", "T-old"]),
        ],
    )
    def test_the_close_prunes_old_trades(
        self,
        db_path: Path,
        zmq_addr: str,
        state: str,
        retention_days: int,
        left: list[str],
    ) -> None:
        # A process that runs for weeks never restarts and the engine never
        # shuts down, so the close is the only daily point to prune at.
        p = self._proc(db_path, zmq_addr)
        p._retention_days = retention_days
        try:
            for trade_id, day in (("T-old", "2000-01-03"), ("T-new", "2999-01-03")):
                p._conn.execute(
                    "INSERT INTO trade_events (id, ts_ns, trade_date, symbol,"
                    " quantity, price, buy_gateway_id, sell_gateway_id,"
                    " ingest_ts_ns) VALUES (?, 0, ?, 'AAPL', 1, 100, 'A', 'B', 0)",
                    (trade_id, day),
                )
            p._conn.commit()
            p._handle_session_state(
                {"state": state, "prev_state": "X", "ts_ns": now_ns()}
            )
            ids = [r[0] for r in p._conn.execute("SELECT id FROM trade_events")]
        finally:
            p._conn.close()
        assert sorted(ids) == left

    def test_the_close_snapshots_positions_after_flushing_the_buffer(
        self, db_path: Path, zmq_addr: str
    ) -> None:
        # The closing auction's trades may still be buffered when CLOSED
        # arrives; the snapshot must include them.
        p = self._proc(db_path, zmq_addr)
        try:
            p._buffer.append(
                Trade(
                    id="T-1",
                    symbol="AAPL",
                    buy_order_id="O1",
                    sell_order_id="O2",
                    buy_gateway_id="GW_A",
                    sell_gateway_id="GW_B",
                    price=15000,
                    quantity=10,
                    aggressor_side="BUY",
                    tick_decimals=2,
                    ts_ns=1_000_000_000,
                )
            )
            p._handle_session_state(
                {"state": "CLOSED", "prev_state": "X", "ts_ns": now_ns()}
            )
            rows = query_close_snapshots(p._conn)
        finally:
            p._conn.close()
        assert {(r["gateway_id"], r["net_qty"]) for r in rows} == {
            ("GW_A", 10),
            ("GW_B", -10),
        }
        assert {r["trade_date"] for r in rows} == {rows[0]["trade_date"]}

    def test_a_close_after_a_close_keeps_the_snapshot(
        self, db_path: Path, zmq_addr: str
    ) -> None:
        # An engine restart after the close re-announces CLOSED; the shutdown
        # before it may have re-marked positions.  The day's close is final.
        p = self._proc(db_path, zmq_addr)
        try:
            _seed_position(p, 10)
            p._handle_session_state(
                {"state": "CONTINUOUS", "prev_state": "X", "ts_ns": now_ns()}
            )
            p._handle_session_state(
                {"state": "CLOSED", "prev_state": "X", "ts_ns": now_ns()}
            )
            p._conn.execute("UPDATE gateway_symbol_positions SET net_qty = 99")
            p._conn.commit()
            p._handle_session_state(
                {"state": "CLOSED", "prev_state": "X", "ts_ns": now_ns()}
            )
            rows = query_close_snapshots(p._conn)
        finally:
            p._conn.close()
        assert [r["net_qty"] for r in rows] == [10]

    def test_a_second_boot_before_the_open_replaces_the_snapshot(
        self, db_path: Path, zmq_addr: str
    ) -> None:
        # A boot-time CLOSED is not a close, so nothing about it is final.
        p = self._proc(db_path, zmq_addr)
        try:
            _seed_position(p, 10)
            p._handle_session_state(
                {"state": "CLOSED", "prev_state": "X", "ts_ns": now_ns()}
            )
            p._conn.execute("UPDATE gateway_symbol_positions SET net_qty = 99")
            p._conn.commit()
            p._handle_session_state(
                {"state": "CLOSED", "prev_state": "X", "ts_ns": now_ns()}
            )
            rows = query_close_snapshots(p._conn)
        finally:
            p._conn.close()
        assert [r["net_qty"] for r in rows] == [99]

    def test_a_close_after_trading_resumed_replaces_the_snapshot(
        self, db_path: Path, zmq_addr: str
    ) -> None:
        # The morning boot's CLOSED is provisional; the real close replaces it.
        p = self._proc(db_path, zmq_addr)
        try:
            _seed_position(p, 10)
            p._handle_session_state(
                {"state": "CLOSED", "prev_state": "X", "ts_ns": now_ns()}
            )
            p._handle_session_state(
                {"state": "CONTINUOUS", "prev_state": "X", "ts_ns": now_ns()}
            )
            p._conn.execute("UPDATE gateway_symbol_positions SET net_qty = 99")
            p._conn.commit()
            p._handle_session_state(
                {"state": "CLOSED", "prev_state": "X", "ts_ns": now_ns()}
            )
            rows = query_close_snapshots(p._conn)
        finally:
            p._conn.close()
        assert [r["net_qty"] for r in rows] == [99]

    def test_other_states_take_no_snapshot(self, db_path: Path, zmq_addr: str) -> None:
        p = self._proc(db_path, zmq_addr)
        try:
            p._handle_session_state(
                {"state": "CONTINUOUS", "prev_state": "X", "ts_ns": now_ns()}
            )
            rows = query_close_snapshots(p._conn)
        finally:
            p._conn.close()
        assert rows == []


class TestHandleGatewayDisconnect:
    @pytest.fixture()
    def process(
        self, db_path: Path, zmq_addr: str
    ) -> Generator[ClearingProcess, None, None]:
        p = ClearingProcess(
            pub_addr=zmq_addr,
            db_path=db_path,
            flush_size=100,
            flush_interval_sec=60.0,
            print_every=0,
            retention_days=3650,
        )
        try:
            yield p
        finally:
            p._conn.close()

    def test_disconnect_updates_row(
        self, process: ClearingProcess, db_path: Path
    ) -> None:
        process._handle_gateway_connect({"gateway_id": "GW_D"})
        process._handle_gateway_disconnect({"gateway_id": "GW_D", "reason": "Timeout"})
        conn = open_writer_connection(db_path)
        rows = query_sessions(conn, gateway="GW_D")
        conn.close()
        assert len(rows) == 1
        assert rows[0]["disconnected_at_ns"] is not None
        assert rows[0]["disconnect_reason"] == "Timeout"

    def test_disconnect_removes_from_connect_dict(
        self, process: ClearingProcess
    ) -> None:
        process._handle_gateway_connect({"gateway_id": "GW_E"})
        process._handle_gateway_disconnect({"gateway_id": "GW_E"})
        assert "GW_E" not in process._gw_connect_ts

    def test_disconnect_without_prior_connect_is_ignored(
        self, process: ClearingProcess
    ) -> None:
        """Disconnect with no matching connect_ts should not raise."""
        process._handle_gateway_disconnect({"gateway_id": "UNKNOWN"})

    def test_disconnect_closes_session_after_restart(
        self, db_path: Path, zmq_addr: str
    ) -> None:
        """CL-M5: a disconnect after a clearing restart (empty in-memory
        connect map) must still close the session opened before the restart,
        matched from durable SQL state alone."""
        p1 = ClearingProcess(
            pub_addr=zmq_addr,
            db_path=db_path,
            flush_size=100,
            flush_interval_sec=60.0,
            print_every=0,
            retention_days=3650,
        )
        try:
            p1._handle_gateway_connect({"gateway_id": "GW_R"})
        finally:
            p1._conn.close()

        # Restart: a fresh process has an empty _gw_connect_ts.
        p2 = ClearingProcess(
            pub_addr=zmq_addr,
            db_path=db_path,
            flush_size=100,
            flush_interval_sec=60.0,
            print_every=0,
            retention_days=3650,
        )
        try:
            assert "GW_R" not in p2._gw_connect_ts
            p2._handle_gateway_disconnect({"gateway_id": "GW_R", "reason": "restart"})
            rows = query_sessions(p2._conn, gateway="GW_R")
        finally:
            p2._conn.close()

        assert len(rows) == 1
        assert rows[0]["disconnected_at_ns"] is not None
        assert rows[0]["disconnect_reason"] == "restart"

    def test_retention_days_prunes_old_rows(self, db_path: Path, zmq_addr: str) -> None:
        """retention_days=1 should prune a row from year 2000."""
        conn = open_writer_connection(db_path)
        conn.execute(
            "INSERT INTO trade_events VALUES ('OLD',1,'2000-01-01','AAPL',1,100,2,null,null,'GW1','GW2',null,2,null,null)"
        )
        conn.commit()
        conn.close()

        p = ClearingProcess(
            pub_addr=zmq_addr,
            db_path=db_path,
            flush_size=100,
            flush_interval_sec=60.0,
            print_every=0,
            retention_days=1,
        )
        from edumatcher.clearing.store import prune_old_events

        deleted = prune_old_events(p._conn, retention_days=1)
        p._conn.close()
        assert deleted == 1


# ---------------------------------------------------------------------------
# CL-M6 — parse trade.executed to its declared units, not by guessing
# ---------------------------------------------------------------------------


def _trade_payload(price: Any, ts_ns: Any, tick_decimals: int = 2) -> dict[str, Any]:
    return {
        "id": "000001-000000001",
        "run_seq": 1,
        "symbol": "AAPL",
        "buy_order_id": "O1",
        "sell_order_id": "O2",
        "buy_gateway_id": "GW1",
        "sell_gateway_id": "GW2",
        "price": price,
        "quantity": 10,
        "aggressor_side": "BUY",
        "ts_ns": ts_ns,
        "tick_decimals": tick_decimals,
    }


class TestPayloadParsing:
    def test_ts_ns_is_carried_through_unscaled(self) -> None:
        # No conversion left to test: the wire field is already the engine's
        # nanosecond reading, so it must arrive byte-identical.
        t = _trade_from_payload(
            _trade_payload(price=150.75, ts_ns=1_700_000_000_123_456_789)
        )
        assert t.ts_ns == 1_700_000_000_123_456_789

    def test_price_float_display_to_ticks(self) -> None:
        t = _trade_from_payload(_trade_payload(price=150.75, ts_ns=1_000_000_000))
        assert t.price == 15075
        assert t.ts_ns == 1_000_000_000

    def test_price_integer_display_to_ticks(self) -> None:
        # CL-M6: an integer display price is a display value, not raw ticks.
        t = _trade_from_payload(_trade_payload(price=150, ts_ns=1_000_000_000))
        assert t.price == 15000

    def test_trade_builder_payload_parses_with_declared_units(self) -> None:
        frames = make_trade_msg(
            {
                "id": "000000-000000007",
                "run_seq": 0,
                "symbol": "AAPL",
                "buy_order_id": "B1",
                "sell_order_id": "S1",
                "buy_gateway_id": "GW1",
                "sell_gateway_id": "GW2",
                "price": 150.75,
                "tick_decimals": 2,
                "quantity": 3,
                "aggressor_side": "BUY",
                "ts_ns": 1_700_000_000_000_000_000,
            }
        )
        topic, payload = decode(frames)
        trade = _trade_from_payload(payload)

        assert topic == "trade.executed"
        assert trade.price == 15075
        assert trade.ts_ns == 1_700_000_000_000_000_000


# --- WP-CLR04 (clearing review P1, C10) --------------------------------------


def test_the_console_table_is_off_by_default(tmp_path: Path) -> None:
    from edumatcher.clearing.main import build_parser

    assert build_parser().parse_args([]).print_every == 0
    process = ClearingProcess(pub_addr="inproc://unused", db_path=tmp_path / "c.db")
    try:
        assert process._print_every == 0
    finally:
        process._conn.close()


def test_the_trade_subscriber_has_a_deep_receive_buffer(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import threading

    import edumatcher.clearing.main as clearing_main

    seen: dict[str, Any] = {}

    class _Stop(Exception):
        pass

    def make_subscriber(*_topics: Any, **kwargs: Any) -> Any:
        seen.update(kwargs)
        raise _Stop

    monkeypatch.setattr(clearing_main, "make_subscriber", make_subscriber)
    process = ClearingProcess(
        pub_addr="inproc://unused", db_path=tmp_path / "c.db", print_every=0
    )
    errors: list[BaseException] = []

    def run() -> None:
        try:
            process.run()
        except _Stop as exc:
            errors.append(exc)

    thread = threading.Thread(target=run)  # not the main thread: no signal setup
    thread.start()
    thread.join(5)
    process.stop()
    process._shutdown()  # run() failed before its own: ends the checkpoint thread

    assert errors
    assert seen.get("rcvhwm", 0) >= 100_000
