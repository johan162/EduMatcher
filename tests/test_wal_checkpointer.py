"""WP-REL17: the recorders checkpoint their WAL off the receive thread.

SQLite's auto-checkpoint runs inside the writer's COMMIT, on the thread that
receives the feed. A checkpoint copies the WAL into the database and syncs
both, and it got slower as the tables grew: in the rel14 soak it held
pm-stats' and pm-clearing's receive loops for up to a second at the opens
(Release workplan §9). WalCheckpointer does it from a second connection on
a thread of its own, and catches up until the writer can reset the WAL.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from edumatcher.stats.main import StatsProcess
from edumatcher.wal_checkpointer import WalCheckpointer


def _writer(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), isolation_level=None, check_same_thread=False)
    conn.executescript(
        "PRAGMA journal_mode = WAL; PRAGMA synchronous = NORMAL;"
        "CREATE TABLE IF NOT EXISTS t (x BLOB)"
    )
    return conn


def _write(conn: sqlite3.Connection, rows: int = 200) -> None:
    conn.execute("BEGIN")
    conn.executemany("INSERT INTO t VALUES (?)", [(os.urandom(400),)] * rows)
    conn.execute("COMMIT")


def _wait_until(cond: Callable[[], bool], what: str, deadline: float = 10.0) -> None:
    end = time.monotonic() + deadline
    while time.monotonic() < end:
        if cond():
            return
        time.sleep(0.01)
    raise AssertionError(f"timed out waiting for {what}")


@pytest.fixture
def db(tmp_path: Path) -> Iterator[tuple[Path, sqlite3.Connection]]:
    path = tmp_path / "w.db"
    conn = _writer(path)
    yield path, conn
    conn.close()


def test_starting_turns_the_writers_own_checkpoints_off(
    db: tuple[Path, sqlite3.Connection],
) -> None:
    path, writer = db
    cp = WalCheckpointer(path, name="test", interval_sec=60)
    cp.start(writer)
    try:
        assert writer.execute("PRAGMA wal_autocheckpoint").fetchone()[0] == 0
    finally:
        cp.stop()


def test_a_pass_backfills_the_wal_and_the_writer_then_restarts_it(
    db: tuple[Path, sqlite3.Connection],
) -> None:
    """A PASSIVE pass copies every committed frame; the writer's next
    transaction then starts the WAL over instead of growing it."""
    path, writer = db
    cp = WalCheckpointer(path, name="test", interval_sec=60)
    cp.start(writer)
    try:
        for _ in range(5):
            _write(writer)
        frames = cp.run_once()
        assert frames > 100
        _write(writer, rows=1)
        assert cp.run_once() < 10
    finally:
        cp.stop()


def test_a_wal_past_the_restart_limit_is_restarted(
    db: tuple[Path, sqlite3.Connection],
) -> None:
    path, writer = db
    cp = WalCheckpointer(path, name="test", interval_sec=60, restart_frames=5)
    cp.start(writer)
    try:
        _write(writer)
        cp.run_once()
        assert cp.restarts == 1
        _write(writer, rows=1)
        assert cp.run_once() < 10
        assert cp.restarts == 1
    finally:
        cp.stop()


def test_the_thread_keeps_the_wal_bounded_under_a_steady_writer(
    db: tuple[Path, sqlite3.Connection],
) -> None:
    """A writer that commits all the time is almost always inside a
    transaction when a pass ends, so a pass a second never lets it reset
    the WAL (measured: 2.3 GB of WAL for 200 000 rows). The thread goes
    again at once while frames remain."""
    path, writer = db
    writer.execute("PRAGMA journal_size_limit = 65536")
    cp = WalCheckpointer(path, name="test", interval_sec=0.05, catch_up_frames=20)
    cp.start(writer)
    written = 0
    try:
        end = time.monotonic() + 2.0
        while time.monotonic() < end:
            _write(writer, rows=20)
            written += 20 * 400
            time.sleep(0.005)
    finally:
        cp.stop()
    assert os.path.getsize(f"{path}-wal") < written / 2


def test_the_frame_gauge_holds_the_largest_pass_since_it_was_read(
    db: tuple[Path, sqlite3.Connection],
) -> None:
    """WP-REL25 (R-D20): the `-wal` file's size is a high-water mark, so a
    soak saw 257 MB without knowing what the WAL held at the peak. The gauge
    is the most frames one pass found since the previous sample."""
    path, writer = db
    cp = WalCheckpointer(path, name="test", interval_sec=60)
    cp.start(writer)
    try:
        for _ in range(5):
            _write(writer)
        burst = cp.run_once()
        _write(writer, rows=1)
        small = cp.run_once()
        assert small < burst
        assert cp.take_frames_max() == burst
        assert cp.take_frames_max() == 0
    finally:
        cp.stop()


def test_the_wal_file_shrinks_to_the_limit_when_the_wal_starts_over(
    db: tuple[Path, sqlite3.Connection],
) -> None:
    """WP-REL25 (R-D20): without `journal_size_limit` the `-wal` file keeps
    the size of its largest burst until the recorder closes the database."""
    path, writer = db
    limit = 64 * 1024
    cp = WalCheckpointer(path, name="test", interval_sec=60, journal_size_limit=limit)
    cp.start(writer)
    try:
        for _ in range(5):
            _write(writer)
        wal = Path(f"{path}-wal")
        assert wal.stat().st_size > 4 * limit
        cp.run_once()
        _write(writer, rows=1)
        assert wal.stat().st_size <= limit
    finally:
        cp.stop()


def test_an_idle_checkpointer_looks_often_enough_to_catch_a_burst(
    db: tuple[Path, sqlite3.Connection],
) -> None:
    """WP-REL22: an opening burst writes ~14 000 frames a second. Waiting
    1 s between idle passes let a burst's first second pile up in the WAL
    (bench: 180 MB peak; at 0.2 s, 58 MB). With the defaults, an idle
    checkpointer passes at least every 0.5 s."""
    path, writer = db
    cp = WalCheckpointer(path, name="test")
    calls: list[float] = []
    real = cp.run_once

    def timed() -> int:
        calls.append(time.monotonic())
        return real()

    with patch.object(cp, "run_once", side_effect=timed):
        cp.start(writer)
        try:
            _wait_until(lambda: len(calls) >= 4, "four idle passes", deadline=5.0)
        finally:
            cp.stop()
    gaps = [b - a for a, b in zip(calls, calls[1:])]
    assert max(gaps) <= 0.5, gaps


def test_a_failed_pass_is_counted_logged_once_and_retried(
    db: tuple[Path, sqlite3.Connection], caplog: pytest.LogCaptureFixture
) -> None:
    path, writer = db
    cp = WalCheckpointer(path, name="test", interval_sec=0.01)
    calls = [0]

    def flaky() -> int:
        calls[0] += 1
        if calls[0] <= 2:
            raise sqlite3.OperationalError("disk I/O error")
        return 0

    with (
        patch.object(cp, "run_once", side_effect=flaky),
        caplog.at_level(logging.INFO, logger="edumatcher.wal_checkpointer"),
    ):
        cp.start(writer)
        try:
            _wait_until(lambda: calls[0] >= 4, "the passes after the failures")
        finally:
            cp.stop()
    assert cp.failures == 2
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1, [r.getMessage() for r in errors]
    assert "disk I/O error" in errors[0].getMessage()
    assert any("again" in r.getMessage() for r in caplog.records)


def test_stop_ends_the_thread_and_closes_its_connection(tmp_path: Path) -> None:
    """With the checkpointer's connection closed, the writer is the last
    one: closing it checkpoints the WAL and removes the file."""
    path = tmp_path / "w.db"
    writer = _writer(path)
    cp = WalCheckpointer(path, name="test", interval_sec=60)
    cp.start(writer)
    _write(writer)
    cp.stop()
    assert not any(t.name == "test-checkpoint" for t in threading.enumerate())
    writer.close()
    assert not Path(f"{path}-wal").exists()


# --- the recorders -------------------------------------------------------------


@pytest.fixture
def sp(tmp_path: Path) -> Iterator[StatsProcess]:
    with (
        patch(
            "edumatcher.stats.main.make_subscriber",
            side_effect=[MagicMock(name="sub"), MagicMock(name="index_sub")],
        ),
        patch("edumatcher.stats.main.make_pusher", return_value=MagicMock()),
        patch("edumatcher.stats.main.make_replier", return_value=MagicMock()),
    ):
        proc = StatsProcess(tmp_path / "stats.db")
    yield proc
    proc._running = False
    proc.close()


def test_pm_stats_checkpoints_on_a_thread_of_its_own(sp: StatsProcess) -> None:
    seen: dict[str, object] = {}

    def receive_loop() -> None:
        seen["autocheckpoint"] = sp._conn.execute(
            "PRAGMA wal_autocheckpoint"
        ).fetchone()[0]
        seen["thread"] = any(
            t.name == "pm-stats-checkpoint" for t in threading.enumerate()
        )
        sp._stop()

    with (
        patch.object(sp, "_receive_loop", side_effect=receive_loop),
        patch.object(sp, "_request_startup_symbols", return_value=True),
        patch("edumatcher.stats.main.time.sleep"),
    ):
        assert sp.run() == 0
    assert seen == {"autocheckpoint": 0, "thread": True}
    assert not any(t.name == "pm-stats-checkpoint" for t in threading.enumerate())
    samples = {m.name: m.value for m in sp.metric_samples()}
    assert samples["stats.checkpoint_failures"] == 0
    assert samples["stats.wal_frames_max"] >= 0


def test_pm_clearing_checkpoints_on_a_thread_of_its_own(tmp_path: Path) -> None:
    from tests.clearing_harness import start_clearing

    cut = start_clearing(tmp_path / "clearing.db")
    try:
        assert cut.process._conn.execute("PRAGMA wal_autocheckpoint").fetchone()[0] == 0
        assert any(t.name == "pm-clearing-checkpoint" for t in threading.enumerate())
        samples = {m.name: m.value for m in cut.process.metric_samples()}
        assert samples["clearing.checkpoint_failures"] == 0
        assert samples["clearing.wal_frames_max"] >= 0
    finally:
        cut.stop()
    assert not any(t.name == "pm-clearing-checkpoint" for t in threading.enumerate())
