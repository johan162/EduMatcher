"""K5 (C3, C7): clearing starts loudly and its receive loop survives bad values.

C3: a failure while hydrating the ledger from ``gateway_symbol_positions`` was
logged and ignored, so the process ran with an empty ledger and its next flush
UPSERTed flat positions over the persisted ones.
C7: ``gateway_auth`` / ``gateway_bye`` handlers decoded their payload outside
any per-message guard, so a decodable but malformed payload killed the loop.
See docs-design/EduMatcher-Key-Component-Fixes-Workplan.md K5.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from edumatcher.clearing import main as clearing_main
from edumatcher.clearing.main import ClearingProcess
from edumatcher.clearing.store import open_writer_connection, query_trades

from tests.conftest import opened
from tests.support.badvalues import ABSENT, BAD_VALUES
from tests.support.faults import fail_always
from tests.test_clearing_main import _InprocPublisher, _make_trade, _seed_position

_TOPICS = [
    "trade.executed",
    "system.eod",
    "session.state",
    "system.gateway_auth.GW01",
    "system.gateway_bye.GW01",
]
_FIELDS = ["gateway_id", "accepted", "state", "ts_ns", "price", "quantity", "symbol"]


@pytest.fixture()
def zmq_addr(request: pytest.FixtureRequest) -> str:
    return f"inproc://k5-{request.node.name}"


def _process(db_path: Path) -> ClearingProcess:
    process = ClearingProcess(
        pub_addr="inproc://k5-unused",
        db_path=db_path,
        flush_size=1,
        flush_interval_sec=3600.0,
        print_every=0,
        retention_days=3650,
    )
    opened(process._conn)
    return process


def _frames(topic: str, payload: dict[str, Any]) -> list[bytes]:
    return [topic.encode(), json.dumps(payload).encode()]


def test_hydration_failure_is_fatal_not_an_empty_ledger(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    db = tmp_path / "c.db"
    seeded = _process(db)
    _seed_position(seeded, net_qty=500)
    seeded._conn.close()

    with fail_always(
        monkeypatch, clearing_main, "fetch_all_positions", RuntimeError("db locked")
    ):
        with pytest.raises(RuntimeError, match="db locked"):
            _process(db)


@pytest.mark.parametrize("topic", _TOPICS)
@pytest.mark.parametrize("field", _FIELDS)
@pytest.mark.parametrize("bad", BAD_VALUES)
def test_no_handler_raises_out_of_the_loop_on_a_bad_value(
    tmp_path: Path, topic: str, field: str, bad: Any
) -> None:
    process = _process(tmp_path / "c.db")
    payload: dict[str, Any] = {} if bad is ABSENT else {field: bad}

    process._handle_message(_frames(topic, payload))  # must not raise

    process._conn.close()


@pytest.mark.parametrize(
    "topic", ["system.gateway_auth.GW01", "system.gateway_bye.GW01"]
)
def test_loop_keeps_processing_trades_after_a_malformed_gateway_message(
    tmp_path: Path, zmq_addr: str, topic: str
) -> None:
    db = tmp_path / "c.db"
    pub = _InprocPublisher(zmq_addr)
    process = ClearingProcess(
        pub_addr=zmq_addr,
        db_path=db,
        flush_size=1,
        flush_interval_sec=3600.0,
        print_every=0,
        retention_days=3650,
    )
    thread = threading.Thread(target=process.run, daemon=True)
    thread.start()
    time.sleep(0.2)

    pub._pub.send_multipart(_frames(topic, {}))
    pub._pub.send_multipart(_frames(topic, {"gateway_id": None, "accepted": None}))
    pub.publish(_make_trade("1-1"))
    time.sleep(0.3)
    process.stop()
    thread.join(timeout=3.0)
    pub.close()

    assert not thread.is_alive()
    conn = open_writer_connection(db)
    assert [r["id"] for r in query_trades(conn)] == ["1-1"]
    conn.close()


def test_timer_flush_survives_a_failed_flush(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A failed timer flush keeps the buffer for a retry (K4); the timer
    thread must live to make that retry (K1-K10 review #5)."""
    import sqlite3

    from tests.support.faults import fail_once

    monkeypatch.setattr(clearing_main, "_TIMER_POLL_SEC", 0.01)
    process = ClearingProcess(
        pub_addr="inproc://k5-unused",
        db_path=tmp_path / "c.db",
        flush_size=1_000,
        flush_interval_sec=0.0,
        print_every=0,
        retention_days=3650,
    )
    with process._lock:
        process._buffer.append(_make_trade("1-1"))
    process._running = True
    error = sqlite3.OperationalError("disk I/O error")
    with fail_once(monkeypatch, clearing_main, "flush_batch", error):
        thread = threading.Thread(target=process._timer_loop, daemon=True)
        thread.start()
        deadline = time.monotonic() + 3.0
        while process._buffer and time.monotonic() < deadline:
            time.sleep(0.01)
    process._running = False
    thread.join(timeout=3.0)

    assert process._buffer == []
    assert [r["id"] for r in query_trades(process._conn)] == ["1-1"]
    process._conn.close()


# --- WP-CLR03 (clearing review C1, C9): a failing write is visible ----------


def _full_disk() -> Exception:
    import sqlite3

    return sqlite3.OperationalError("database or disk is full")


def _batching(db: Path) -> ClearingProcess:
    return ClearingProcess(
        pub_addr="inproc://k5-unused",
        db_path=db,
        flush_size=100,
        flush_interval_sec=3600.0,
        print_every=0,
        retention_days=3650,
    )


def _trades(process: ClearingProcess, first: int, last: int) -> None:
    from edumatcher.models.message import make_trade_msg

    for i in range(first, last + 1):
        process._handle_message(
            make_trade_msg(
                {
                    "id": f"000001-{i:09d}",
                    "run_seq": 1,
                    "symbol": "AAPL",
                    "buy_order_id": "b",
                    "sell_order_id": "s",
                    "buy_gateway_id": "GW01",
                    "sell_gateway_id": "GW02",
                    "price": 100.0,
                    "quantity": 1,
                    "aggressor_side": "BUY",
                    "ts_ns": time.time_ns(),
                    "tick_decimals": 2,
                    "price_ticks": 10000,
                    "match_type": "CONTINUOUS",
                }
            )
        )


def _metric(process: ClearingProcess, name: str) -> float:
    (sample,) = [s for s in process.metric_samples() if s.name == name]
    return float(sample.value)


def test_a_failing_write_is_one_error_and_a_metric(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    process = _batching(tmp_path / "c.db")
    with fail_always(monkeypatch, clearing_main, "flush_batch", _full_disk()):
        with caplog.at_level("WARNING", logger="edumatcher.clearing"):
            _trades(process, 1, 500)

    problems = [r for r in caplog.records if r.levelno >= 30]
    assert len(problems) == 1
    assert problems[0].levelname == "ERROR"
    assert "disk is full" in problems[0].getMessage()
    assert _metric(process, "clearing.flush_failures") >= 1
    assert len(process._buffer) == 500
    process._conn.close()


def test_a_write_that_recovers_writes_the_buffer_once(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    process = _batching(tmp_path / "c.db")
    with fail_always(monkeypatch, clearing_main, "flush_batch", _full_disk()):
        _trades(process, 1, 150)
    failures = _metric(process, "clearing.flush_failures")

    with caplog.at_level("INFO", logger="edumatcher.clearing.main"):
        process.flush_now()

    assert "recovered" in caplog.text
    assert process._buffer == []
    assert len(query_trades(process._conn, limit=1000)) == 150
    assert _metric(process, "clearing.flush_failures") == failures
    process._conn.close()


def test_shutdown_with_unwritten_trades_is_critical_and_exits_non_zero(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    process = _batching(tmp_path / "c.db")
    with fail_always(monkeypatch, clearing_main, "flush_batch", _full_disk()):
        _trades(process, 1, 30)
        with caplog.at_level("CRITICAL", logger="edumatcher.clearing.main"):
            process._shutdown()

    (record,) = [r for r in caplog.records if r.levelname == "CRITICAL"]
    message = record.getMessage()
    assert "30 trade(s)" in message
    assert "000001-000000001" in message and "000001-000000030" in message
    assert process.unwritten_trades == 30
    with pytest.raises(Exception):
        process._conn.execute("SELECT 1")  # closed


def test_main_exits_non_zero_when_trades_were_not_written(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def run(self: ClearingProcess) -> None:
        self.unwritten_trades = 3
        self._conn.close()

    monkeypatch.setattr(ClearingProcess, "run", run)
    from edumatcher.health import HealthReporter

    monkeypatch.setattr(HealthReporter, "start_from_compiled_config", lambda _n: None)
    monkeypatch.setattr(
        "sys.argv", ["pm-clearing", "--datapath", str(tmp_path / "c.db")]
    )
    with pytest.raises(SystemExit) as exc:
        clearing_main.main()
    assert exc.value.code == 1


def test_eintr_from_poll_does_not_end_the_loop(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import errno

    import zmq

    process = _process(tmp_path / "c.db")
    polls = {"n": 0}

    class _EintrThenStop:
        def register(self, _sock: Any, _mask: int) -> None:
            return None

        def poll(self, timeout: int) -> list[tuple[Any, int]]:
            polls["n"] += 1
            if polls["n"] == 1:
                raise zmq.ZMQError(errno.EINTR)
            process.stop()
            return []

    monkeypatch.setattr(zmq, "Poller", _EintrThenStop)
    process._running = True
    process._receive_loop(sub=object())  # type: ignore[arg-type]

    assert polls["n"] >= 2
    process._conn.close()


_B32 = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def _minted(ms_ago: int) -> list[bytes]:
    """A session.state message as the engine publishes it, minted *ms_ago*."""
    ms = int(time.time() * 1000) - ms_ago
    ulid = "".join(_B32[(ms >> (5 * (9 - i))) & 31] for i in range(10)) + "0" * 16
    return _frames(
        "session.state", {"state": "CONTINUOUS", "ts_ns": time.time_ns()}
    ) + [f"1|1|{ulid}|{ulid}|{ulid}".encode()]


def test_feed_lag_is_the_oldest_message_received_since_the_last_sample(
    tmp_path: Path,
) -> None:
    """WP-MN21: pm-clearing published no lag, unlike pm-stats and pm-audit;
    wp21's recorders ran further behind than wp20's with no view of it."""
    process = _process(tmp_path / "c.db")
    assert _metric(process, "clearing.feed_lag_ms") == 0
    process.receive(_minted(200))
    process.receive(_minted(800))
    process.receive(_minted(100))
    assert 800 <= _metric(process, "clearing.feed_lag_ms") < 1_500
    assert _metric(process, "clearing.feed_lag_ms") == 0  # quiet since


def test_an_audit_replay_is_no_feed_lag(tmp_path: Path) -> None:
    """pm-clearing-cli rebuild replays days-old messages: not a lag."""
    process = _process(tmp_path / "c.db")
    process.replay(_minted(86_400_000))
    assert _metric(process, "clearing.feed_lag_ms") == 0
