"""WP-5 follow-up: pm-stats commits a drained batch once, not per message.

One SQLite transaction per message capped the recorder at about 5 000
messages a second (71 % of its time in COMMIT), below the 7 300/s the
300-trader opening burst delivers, so ZeroMQ dropped the overflow. These
tests pin the batch contract: one commit per drained batch, a failing message
still drops only itself, a failed commit is counted and does not leave the
in-memory rollup ahead of the database, and the feed lag is observable.
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast
from unittest.mock import MagicMock, patch

import pytest

from edumatcher.models.message import encode
from edumatcher.stats.main import StatsProcess

_B32 = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def _ulid_at(ms: int) -> str:
    return "".join(_B32[(ms >> (5 * (9 - i))) & 31] for i in range(10)) + "0" * 16


def _trade(n: int) -> dict[str, Any]:
    return {
        "id": f"000001-{n:09d}",
        "symbol": "AAPL",
        "price": 1.0 + n / 100,
        "quantity": 10,
        "ts_ns": 1_790_000_000_000_000_000 + n,
        "tick_decimals": 2,
    }


def _frames(
    seq: int, payload: dict[str, Any], sent_ms: int | None = None
) -> list[bytes]:
    ulid = _ulid_at(int(time.time() * 1000) if sent_ms is None else sent_ms)
    return encode("trade.executed", payload) + [
        f"{seq}|{seq}|{ulid}|{ulid}|{ulid}".encode()
    ]


@pytest.fixture
def sp(tmp_path: Path) -> Iterator[StatsProcess]:
    with (
        patch("edumatcher.stats.main.make_subscriber", return_value=MagicMock()),
        patch("edumatcher.stats.main.make_pusher", return_value=MagicMock()),
        patch("edumatcher.stats.main.make_replier", return_value=MagicMock()),
    ):
        proc = StatsProcess(tmp_path / "stats.db")
    yield proc
    proc._running = False
    proc.close()


def _feed(sp: StatsProcess, frames: list[list[bytes]]) -> None:
    """Queue *frames* on the SUB and run one receive wake over them."""
    sub: Any = sp.sub
    sub.recv_multipart.side_effect = frames
    pending = [True] * (len(frames) - 1) + [False]
    sub.poll.side_effect = lambda *_a, **_k: pending.pop(0) if pending else False
    sp._receive_engine_batch()


def _metrics(sp: StatsProcess) -> dict[str, float]:
    return {s.name: s.value for s in sp.metric_samples()}


def _db(sp: StatsProcess) -> sqlite3.Connection:
    return sqlite3.connect(sp._db_path)


def test_a_drained_batch_is_committed_once(sp: StatsProcess) -> None:
    statements: list[str] = []
    sp._conn.set_trace_callback(statements.append)
    _feed(sp, [_frames(n, _trade(n)) for n in range(1, 51)])
    sp._conn.set_trace_callback(None)
    assert sum(s.strip().upper() == "COMMIT" for s in statements) == 1
    conn = _db(sp)
    try:
        assert conn.execute("SELECT COUNT(*) FROM trade_log").fetchone()[0] == 50
    finally:
        conn.close()
    assert _metrics(sp)["stats.events_recorded"] == 50


def test_a_failing_message_drops_only_itself(sp: StatsProcess) -> None:
    real = sp._write_daily
    calls = 0

    def fail_second(acc: Any) -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise sqlite3.OperationalError("simulated write failure")
        real(acc)

    with patch.object(sp, "_write_daily", side_effect=fail_second):
        _feed(sp, [_frames(n, _trade(n)) for n in (1, 2, 3)])
    conn = _db(sp)
    try:
        ids = [r[0] for r in conn.execute("SELECT trade_id FROM trade_log ORDER BY 1")]
        (volume,) = conn.execute("SELECT volume FROM daily_stats").fetchone()
    finally:
        conn.close()
    assert ids == ["000001-000000001", "000001-000000003"]
    assert volume == 20
    m = _metrics(sp)
    assert (m["stats.events_recorded"], m["stats.records_dropped"]) == (2, 1)


class _CommitFails:
    """The writer connection, except that the next ``commit`` fails."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._real = conn
        self.armed = True

    def __getattr__(self, name: str) -> Any:
        return getattr(self._real, name)

    def __enter__(self) -> sqlite3.Connection:
        return self._real.__enter__()

    def __exit__(self, *exc: Any) -> Any:
        return self._real.__exit__(*exc)

    def commit(self) -> None:
        if self.armed:
            self.armed = False
            raise sqlite3.OperationalError("disk I/O error")
        self._real.commit()


def test_a_failed_batch_commit_is_counted_and_does_not_skew_the_rollup(
    sp: StatsProcess,
) -> None:
    _feed(sp, [_frames(1, _trade(1))])
    real = sp._conn
    sp._conn = cast(sqlite3.Connection, _CommitFails(real))
    try:
        _feed(sp, [_frames(n, _trade(n)) for n in (2, 3, 4)])
        _feed(sp, [_frames(5, _trade(5))])
    finally:
        sp._conn = real
    conn = _db(sp)
    try:
        ids = [r[0] for r in conn.execute("SELECT trade_id FROM trade_log ORDER BY 1")]
        volume, count = conn.execute(
            "SELECT volume, trade_count FROM daily_stats"
        ).fetchone()
    finally:
        conn.close()
    assert ids == ["000001-000000001", "000001-000000005"]
    # The rolled-back trades must not linger in the in-memory rollup.
    assert (volume, count) == (20, 2)
    m = _metrics(sp)
    assert (m["stats.events_recorded"], m["stats.records_dropped"]) == (2, 3)


def test_a_batch_sqlite_rolled_back_mid_way_is_counted(sp: StatsProcess) -> None:
    real = sp._write_daily
    calls = 0

    def abort_second(acc: Any) -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            # What SQLite does itself on SQLITE_FULL or an I/O error.
            sp._conn.rollback()
            raise sqlite3.OperationalError("database or disk is full")
        real(acc)

    with patch.object(sp, "_write_daily", side_effect=abort_second):
        _feed(sp, [_frames(n, _trade(n)) for n in (1, 2, 3)])
    conn = _db(sp)
    try:
        ids = [r[0] for r in conn.execute("SELECT trade_id FROM trade_log")]
        volume, count = conn.execute(
            "SELECT volume, trade_count FROM daily_stats"
        ).fetchone()
    finally:
        conn.close()
    assert ids == ["000001-000000003"]
    assert (volume, count) == (10, 1)
    m = _metrics(sp)
    assert (m["stats.events_recorded"], m["stats.records_dropped"]) == (1, 2)


def test_feed_lag_reports_the_oldest_message_of_the_interval(
    sp: StatsProcess,
) -> None:
    assert _metrics(sp)["stats.feed_lag_ms"] == 0
    now = int(time.time() * 1000)
    _feed(sp, [_frames(1, _trade(1), now - 5_000), _frames(2, _trade(2), now - 1_000)])
    assert 5_000 <= _metrics(sp)["stats.feed_lag_ms"] < 6_000
    # Reset on sampling: an idle interval reports no lag.
    assert _metrics(sp)["stats.feed_lag_ms"] == 0
