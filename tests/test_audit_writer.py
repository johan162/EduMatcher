"""Day-closing audit writer: AuditFile and its use by AuditProcess (Z2)."""

from __future__ import annotations

import os
import re
import threading
import time
from typing import Any
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from edumatcher.audit.main import AuditProcess
from edumatcher.audit.query import discover_log_files
from edumatcher.audit.writer import (
    RECORDER_START_PREFIX,
    AuditFile,
    file_day,
    header_line,
)

STOCKHOLM = ZoneInfo("Europe/Stockholm")


def _lines(path: Path) -> list[str]:
    """A file's records; every non-empty file starts with the header.  A
    recorder-start marker (A6) is not a record."""
    lines = path.read_text(encoding="utf-8").splitlines()
    if lines:
        assert lines[0].startswith("# edumatcher-audit format=1 pm-audit="), lines[0]
    return [ln for ln in lines[1:] if not ln.startswith(RECORDER_START_PREFIX)]


def _parts(root: Path) -> list[str]:
    return sorted(p.name for p in (root / "audit").glob("*"))


class TestAuditFile:
    def test_a_later_day_closes_the_earlier_one(self, tmp_path: Path) -> None:
        f = AuditFile(tmp_path / "audit.log", 1 << 20, timezone.utc)
        f.write("2026-10-24", ["a", "b"])
        f.write("2026-10-25", ["c"])
        f.close()
        assert _lines(tmp_path / "audit" / "audit-2026-10-24.1.log") == ["a", "b"]
        assert _lines(tmp_path / "audit.log") == ["c"]

    def test_size_rollover_numbers_parts_and_never_renames(
        self, tmp_path: Path
    ) -> None:
        f = AuditFile(tmp_path / "audit.log", 10, timezone.utc)
        for n in range(3):
            f.write("2026-10-24", [f"line-{n}-xxxx"])
        f.close()
        assert _parts(tmp_path) == [
            "audit-2026-10-24.1.log",
            "audit-2026-10-24.2.log",
            "audit-2026-10-24.3.log",
        ]
        assert _lines(tmp_path / "audit" / "audit-2026-10-24.1.log") == ["line-0-xxxx"]
        assert _lines(tmp_path / "audit" / "audit-2026-10-24.3.log") == ["line-2-xxxx"]
        assert (tmp_path / "audit.log").read_text() == ""

    def test_the_next_number_follows_the_highest_existing_one(
        self, tmp_path: Path
    ) -> None:
        parts = tmp_path / "audit"
        parts.mkdir()
        (parts / "audit-2026-10-24.7.log").write_text("old\n")
        f = AuditFile(tmp_path / "audit.log", 1 << 20, timezone.utc)
        f.write("2026-10-24", ["a"])
        f.roll()
        f.close()
        assert (parts / "audit-2026-10-24.7.log").read_text() == "old\n"
        assert _lines(parts / "audit-2026-10-24.8.log") == ["a"]

    def test_a_compressed_part_keeps_its_number(self, tmp_path: Path) -> None:
        # Reusing number 7 would put a new plain part beside the compressed
        # one, and readers take the plain form of a number.
        parts = tmp_path / "audit"
        parts.mkdir()
        (parts / "audit-2026-10-24.6.log").write_text("old\n")
        (parts / "audit-2026-10-24.7.log.zst").write_bytes(b"")
        f = AuditFile(tmp_path / "audit.log", 1 << 20, timezone.utc)
        f.write("2026-10-24", ["a"])
        f.roll()
        f.close()
        assert _lines(parts / "audit-2026-10-24.8.log") == ["a"]

    def test_an_empty_file_is_not_rolled(self, tmp_path: Path) -> None:
        f = AuditFile(tmp_path / "audit.log", 1 << 20, timezone.utc)
        f.roll()
        f.close_days_before("2030-01-01")
        f.close()
        assert not (tmp_path / "audit").exists()

    def test_restart_after_midnight_closes_yesterdays_file(
        self, tmp_path: Path
    ) -> None:
        log = tmp_path / "audit.log"
        log.write_text("[2026-10-24T21:00:00.000+00:00] [x] {}\n")  # 23:00 Stockholm
        f = AuditFile(log, 1 << 20, STOCKHOLM)
        f.close_days_before("2026-10-25")
        f.close()
        assert _parts(tmp_path) == ["audit-2026-10-24.1.log"]
        assert log.read_text() == ""

    def test_the_day_of_a_leftover_file_is_its_session_date(
        self, tmp_path: Path
    ) -> None:
        log = tmp_path / "audit.log"
        # 01:30 on the 25th, after the header a previous pm-audit wrote.
        log.write_text(f"{header_line()}\n[2026-10-24T23:30:00.000+00:00] [x] {{}}\n")
        f = AuditFile(log, 1 << 20, STOCKHOLM)
        f.write("2026-10-25", ["next"])
        f.close()
        assert discover_log_files(log) == [log]
        assert _lines(log)[-1] == "next"

    def test_the_day_reads_past_the_recorder_start_marker_not_the_mtime(
        self, tmp_path: Path
    ) -> None:
        """A started recorder writes the header and a marker: two comment
        lines before the first record (WP-AUD01, C2)."""
        log = tmp_path / "audit.log"
        f = AuditFile(log, 1 << 20, timezone.utc, announce_start=True)
        f.write("2026-11-10", ["[2026-11-10T23:59:59.000+00:00] [x] {}"])
        f.close()
        later = datetime(2026, 11, 11, 0, 0, 5, tzinfo=timezone.utc).timestamp()
        os.utime(log, (later, later))
        assert file_day(log, timezone.utc) == "2026-11-10"

    def test_a_file_of_comment_lines_only_holds_no_day(self, tmp_path: Path) -> None:
        log = tmp_path / "audit.log"
        log.write_text(
            f"{header_line()}\n{RECORDER_START_PREFIX}pm-audit=1 started=x\n"
        )
        assert file_day(log, timezone.utc) is None

    def test_a_size_roll_reports_the_closed_part_and_a_day_roll_the_day(
        self, tmp_path: Path
    ) -> None:
        events: list[str] = []
        f = AuditFile(
            tmp_path / "audit.log",
            200,
            timezone.utc,
            on_day_closed=lambda: events.append("day"),
            on_part_closed=lambda: events.append("part"),
        )
        f.write("2026-10-24", ["z" * 250])  # past 200 bytes: a size roll
        assert events == ["part"]
        f.write("2026-10-24", ["x"])
        f.write("2026-10-25", ["y"])  # the date change: a day roll
        f.close()
        assert events == ["part", "day"]

    def test_a_failed_size_roll_reports_no_part(self, tmp_path: Path) -> None:
        (tmp_path / "audit").write_text("")  # a file, so the parts dir cannot be made
        events: list[str] = []
        f = AuditFile(
            tmp_path / "audit.log",
            10,
            timezone.utc,
            on_part_closed=lambda: events.append("part"),
        )
        f.write("2026-10-24", ["line-0-xxxx"])
        f.close()
        assert events == []

    def test_a_failing_roll_keeps_every_line_and_is_retried(
        self, tmp_path: Path
    ) -> None:
        (tmp_path / "audit").write_text("")  # a file, so the parts dir cannot be made
        called: list[int] = []
        f = AuditFile(
            tmp_path / "audit.log",
            1 << 20,
            timezone.utc,
            on_day_closed=lambda: called.append(1),
        )
        f.write("2026-10-24", ["a"])
        f.write("2026-10-25", ["b"])  # the day close fails: appended instead
        f.close_days_before("2026-10-26")  # fails again, does not raise
        assert _lines(tmp_path / "audit.log") == ["a", "b"] and called == []

        (tmp_path / "audit").unlink()
        f.write("2026-10-25", ["c"])
        f.close()
        assert called == [1]
        assert _lines(tmp_path / "audit" / "audit-2026-10-24.1.log") == ["a", "b"]
        assert _lines(tmp_path / "audit.log") == ["c"]


def _process(root: Path, tz: tzinfo, clock: list[datetime]) -> AuditProcess:
    with (
        patch("edumatcher.audit.main.make_subscriber"),
        patch("edumatcher.audit.main.make_replier"),
    ):
        proc = AuditProcess(root / "audit.log", False, buffer_size=1000, session_tz=tz)
    proc._now = lambda: clock[0]
    return proc


def _record(proc: AuditProcess, n: int) -> None:
    now = proc._now()
    day = now.astimezone(proc._session_tz).date().isoformat()
    proc._add_to_buffer(day, f"[{now.isoformat(timespec='milliseconds')}] n={n}")


class TestAuditProcessDay:
    def test_one_flush_straddling_midnight_splits_by_receive_date(
        self, tmp_path: Path
    ) -> None:
        clock = [datetime(2026, 10, 24, 21, 59, 59, 990000, tzinfo=timezone.utc)]
        proc = _process(tmp_path, STOCKHOLM, clock)
        _record(proc, 1)  # 23:59:59.990 Stockholm
        clock[0] += timedelta(milliseconds=20)  # 00:00:00.010
        _record(proc, 2)
        proc._flush_buffer()  # flushed late, carrying both days
        proc._file.close()
        old = _lines(tmp_path / "audit" / "audit-2026-10-24.1.log")
        assert len(old) == 1 and old[0].endswith("n=1")
        assert _lines(tmp_path / "audit.log")[0].endswith("n=2")

    def test_an_idle_midnight_is_closed_without_a_new_line(
        self, tmp_path: Path
    ) -> None:
        clock = [datetime(2026, 10, 24, 12, 0, tzinfo=timezone.utc)]
        proc = _process(tmp_path, STOCKHOLM, clock)
        _record(proc, 1)
        clock[0] = datetime(2026, 10, 24, 22, 5, tzinfo=timezone.utc)  # 00:05 on 25th
        proc._close_ended_day()
        proc._file.close()
        assert _parts(tmp_path) == ["audit-2026-10-24.1.log"]
        assert (tmp_path / "audit.log").read_text() == ""

    def test_the_day_check_leaves_todays_buffer_to_the_flush_settings(
        self, tmp_path: Path
    ) -> None:
        clock = [datetime(2026, 10, 24, 12, 0, tzinfo=timezone.utc)]
        proc = _process(tmp_path, STOCKHOLM, clock)
        _record(proc, 1)
        proc._close_ended_day()
        assert (tmp_path / "audit.log").read_text() == ""
        assert len(proc._buffer) == 1
        proc._flush_buffer()
        proc._file.close()

    def test_shutdown_writes_a_line_received_while_stopping(
        self, tmp_path: Path
    ) -> None:
        clock = [datetime(2026, 10, 24, 12, 0, tzinfo=timezone.utc)]
        proc = _process(tmp_path, timezone.utc, clock)

        def receive() -> None:
            while proc._running:
                time.sleep(0.01)
            time.sleep(0.2)  # still finishing the message in hand
            _record(proc, 1)

        proc._receive = receive
        threading.Timer(0.1, proc._stop).start()
        proc.run()
        assert _lines(tmp_path / "audit.log")[0].endswith("n=1")

    def test_start_up_closes_a_day_that_ended_while_down(self, tmp_path: Path) -> None:
        (tmp_path / "audit.log").write_text("[2026-10-23T10:00:00.000+00:00] [x] {}\n")
        clock = [datetime(2026, 10, 25, 8, 0, tzinfo=timezone.utc)]
        proc = _process(tmp_path, timezone.utc, clock)
        proc._file.close()
        assert _parts(tmp_path) == ["audit-2026-10-23.1.log"]

    def test_start_up_closes_a_marked_day_whose_mtime_is_past_midnight(
        self, tmp_path: Path
    ) -> None:
        """The last flush of the 23rd landed just after midnight: the stamp,
        not the mtime, says which day the file holds (WP-AUD01, C2)."""
        log = tmp_path / "audit.log"
        log.write_text(
            f"{header_line()}\n{RECORDER_START_PREFIX}pm-audit=1 started=x\n"
            "[2026-10-23T23:59:59.000+00:00] [x] {}\n"
        )
        later = datetime(2026, 10, 24, 0, 0, 5, tzinfo=timezone.utc).timestamp()
        os.utime(log, (later, later))
        clock = [datetime(2026, 10, 24, 8, 0, tzinfo=timezone.utc)]
        proc = _process(tmp_path, timezone.utc, clock)
        proc._file.close()
        assert _parts(tmp_path) == ["audit-2026-10-23.1.log"]

    def test_the_dst_change_day_is_one_day(self, tmp_path: Path) -> None:
        """Stockholm leaves DST 2026-10-25 01:00 UTC: that day has 25 hours."""
        times = [
            datetime(2026, 10, 24, 22, 0, tzinfo=timezone.utc),  # 00:00 CEST on 25th
            datetime(2026, 10, 25, 0, 30, tzinfo=timezone.utc),  # 02:30 CEST
            datetime(2026, 10, 25, 1, 30, tzinfo=timezone.utc),  # 02:30 CET again
            datetime(2026, 10, 25, 22, 59, tzinfo=timezone.utc),  # 23:59 CET
            datetime(2026, 10, 25, 23, 0, tzinfo=timezone.utc),  # 00:00 on the 26th
        ]
        clock = [times[0]]
        proc = _process(tmp_path, STOCKHOLM, clock)
        for n, t in enumerate(times):
            clock[0] = t
            _record(proc, n)
        proc._flush_buffer()
        proc._file.close()
        assert len(_lines(tmp_path / "audit" / "audit-2026-10-25.1.log")) == 4
        assert len(_lines(tmp_path / "audit.log")) == 1

    def test_no_line_lost_or_duplicated_under_concurrent_receive_and_timer(
        self, tmp_path: Path
    ) -> None:
        clock = [datetime(2026, 10, 24, 23, 59, 59, tzinfo=timezone.utc)]
        proc = _process(tmp_path, timezone.utc, clock)
        proc._file._max_bytes = 2000  # force size rollovers as well
        total = 3000
        stop = threading.Event()

        def timer() -> None:
            while not stop.is_set():
                proc._flush_buffer()
                proc._close_ended_day()

        t = threading.Thread(target=timer)
        t.start()
        for n in range(total):
            if n == total // 2:
                clock[0] += timedelta(seconds=2)  # crosses midnight
            _record(proc, n)
        stop.set()
        t.join()
        proc._flush_buffer()
        proc._file.close()

        got: list[str] = []
        for path in discover_log_files(tmp_path / "audit.log"):
            got += _lines(path)
        assert [int(x.rsplit("n=", 1)[1]) for x in got] == list(range(total))
        for path in (tmp_path / "audit").glob("audit-2026-10-24.*.log"):
            assert all("2026-10-24T" in x for x in _lines(path))


def test_each_file_starts_with_a_header_its_day_reads_past(tmp_path: Path) -> None:
    """The header names the format; file_day still takes the first record's
    stamp, and query.parse_line skips the header."""
    from edumatcher.audit.query import parse_line

    path = tmp_path / "audit.log"
    f = AuditFile(path, max_bytes=10_000, tz=STOCKHOLM)
    rec = '[2026-03-29T22:30:00.000+00:00] [order.new] [seq=1] {"id": "o1"}'
    f.write("2026-03-30", [rec])
    f.close()
    header, first = path.read_text(encoding="utf-8").splitlines()
    assert re.fullmatch(r"# edumatcher-audit format=1 pm-audit=\S+ started=\S+", header)
    assert file_day(path, STOCKHOLM) == "2026-03-30"  # 00:30 local, not the header's
    assert parse_line(header) is None
    assert parse_line(first) is not None


class TestDurability:
    """How much of what was received survives a crash, and what the trail says
    about the recorder itself (A6)."""

    def test_fsync_runs_on_the_first_flush_then_at_most_once_per_interval(
        self, tmp_path: Path
    ) -> None:
        clock = [100.0]
        f = AuditFile(
            tmp_path / "audit.log",
            1 << 20,
            timezone.utc,
            fsync_interval=1.0,
            clock=lambda: clock[0],
        )
        with patch("edumatcher.audit.writer.os.fsync") as fsync:
            f.write("2026-10-24", ["a"])
            f.write("2026-10-24", ["b"])
            assert fsync.call_count == 1
            clock[0] += 1.5
            f.write("2026-10-24", ["c"])
            assert fsync.call_count == 2

    def test_a_quiet_tail_is_synced_once_due_without_another_write(
        self, tmp_path: Path
    ) -> None:
        """Synced only on a write, the last lines before a quiet spell (the
        close of the day before an idle night) stayed in the page cache until
        the next write, however long that took (review 2026-11-05)."""
        clock = [100.0]
        f = AuditFile(
            tmp_path / "audit.log",
            1 << 20,
            timezone.utc,
            fsync_interval=1.0,
            clock=lambda: clock[0],
        )
        with patch("edumatcher.audit.writer.os.fsync") as fsync:
            f.write("2026-10-24", ["a"])  # synced: the first
            clock[0] += 0.5
            f.write("2026-10-24", ["b"])  # not yet due
            assert not f.sync_due()
            clock[0] += 0.6
            assert f.sync_due()
            f.sync_if_due()
            assert fsync.call_count == 2
            clock[0] += 10
            assert not f.sync_due()  # nothing written since
            f.sync_if_due()
            assert fsync.call_count == 2

    def test_a_zero_interval_syncs_every_flush(self, tmp_path: Path) -> None:
        f = AuditFile(tmp_path / "audit.log", 1 << 20, timezone.utc, fsync_interval=0)
        with patch("edumatcher.audit.writer.os.fsync") as fsync:
            for line in ("a", "b", "c"):
                f.write("2026-10-24", [line])
            assert fsync.call_count == 3

    def test_a_started_recorder_marks_where_it_began_once(self, tmp_path: Path) -> None:
        f = AuditFile(
            tmp_path / "audit.log", 1 << 20, timezone.utc, announce_start=True
        )
        f.write("2026-10-24", ["a"])
        f.write("2026-10-24", ["b"])
        f.close()
        lines = (tmp_path / "audit.log").read_text().splitlines()
        assert lines[0].startswith("# edumatcher-audit format=1")
        assert lines[1].startswith("# edumatcher-audit recorder-start ")
        assert lines[2:] == ["a", "b"]

    def test_a_restart_into_a_non_empty_file_is_marked_too(
        self, tmp_path: Path
    ) -> None:
        first = AuditFile(tmp_path / "audit.log", 1 << 20, timezone.utc)
        first.write("2026-10-24", ["a"])
        first.close()
        second = AuditFile(
            tmp_path / "audit.log", 1 << 20, timezone.utc, announce_start=True
        )
        second.write("2026-10-24", ["b"])
        second.close()
        lines = (tmp_path / "audit.log").read_text().splitlines()
        assert lines[-2].startswith("# edumatcher-audit recorder-start ")
        assert lines[-1] == "b"

    def test_a_plain_file_writes_no_marker(self, tmp_path: Path) -> None:
        f = AuditFile(tmp_path / "audit.log", 1 << 20, timezone.utc)
        f.write("2026-10-24", ["a"])
        f.close()
        assert _lines(tmp_path / "audit.log") == ["a"]


class TestBackgroundSync:
    """WP-REL17: pm-audit's fsync ran on its receive thread, and on the soak
    host it waited up to 307 ms behind other processes' SQLite checkpoints
    (Release workplan §9.2). The file is now synced from another thread,
    and a write never waits for that sync."""

    def test_without_sync_on_write_a_write_never_syncs(self, tmp_path: Path) -> None:
        f = AuditFile(
            tmp_path / "audit.log", 1 << 20, timezone.utc, sync_on_write=False
        )
        with patch("edumatcher.audit.writer.os.fsync") as fsync:
            f.write("2026-10-24", ["a"])
            f.write("2026-10-24", ["b"])
            assert fsync.call_count == 0
        f.close()

    def test_sync_pending_syncs_what_was_written_once(self, tmp_path: Path) -> None:
        f = AuditFile(
            tmp_path / "audit.log", 1 << 20, timezone.utc, sync_on_write=False
        )
        with patch("edumatcher.audit.writer.os.fsync") as fsync:
            f.sync_pending()  # nothing written yet
            assert fsync.call_count == 0
            f.write("2026-10-24", ["a"])
            f.sync_pending()
            assert fsync.call_count == 1
            f.sync_pending()  # nothing new
            assert fsync.call_count == 1
        f.close()

    def test_a_failed_pending_sync_is_counted_and_retried(self, tmp_path: Path) -> None:
        f = AuditFile(
            tmp_path / "audit.log", 1 << 20, timezone.utc, sync_on_write=False
        )
        f.write("2026-10-24", ["a"])
        with patch("edumatcher.audit.writer.os.fsync", side_effect=OSError(5, "EIO")):
            f.sync_pending()
        assert f.sync_errors == 1
        with patch("edumatcher.audit.writer.os.fsync") as fsync:
            f.sync_pending()
            assert fsync.call_count == 1
        f.close()

    def test_a_part_rolled_before_its_sync_is_still_synced(
        self, tmp_path: Path
    ) -> None:
        """The roll does not sync (that would be the receive thread waiting);
        the next pending sync, or the close, syncs the closed part too."""
        for finish in ("sync_pending", "close"):
            root = tmp_path / finish
            f = AuditFile(
                root / "audit.log", 1 << 20, timezone.utc, sync_on_write=False
            )
            synced: list[int] = []
            with patch(
                "edumatcher.audit.writer.os.fsync",
                side_effect=lambda fd: synced.append(os.fstat(fd).st_ino),
            ):
                f.write("2026-10-24", ["a"])
                f.roll()
                assert synced == []
                getattr(f, finish)()
            part = root / "audit" / "audit-2026-10-24.1.log"
            assert part.stat().st_ino in synced, finish
            if finish == "sync_pending":
                f.close()

    def test_a_write_and_a_roll_do_not_wait_for_a_sync_in_progress(
        self, tmp_path: Path
    ) -> None:
        f = AuditFile(
            tmp_path / "audit.log", 1 << 20, timezone.utc, sync_on_write=False
        )
        f.write("2026-10-24", ["a"])
        in_sync, release = threading.Event(), threading.Event()
        real_fsync = os.fsync

        def slow_fsync(fd: int) -> None:
            if threading.current_thread().name == "syncer":
                in_sync.set()
                release.wait(10)
            real_fsync(fd)

        with patch("edumatcher.audit.writer.os.fsync", side_effect=slow_fsync):
            syncer = threading.Thread(target=f.sync_pending, name="syncer")
            syncer.start()
            try:
                assert in_sync.wait(5)
                started = time.monotonic()
                f.write("2026-10-24", ["b"])
                f.roll()
                f.write("2026-10-24", ["c"])
                assert time.monotonic() - started < 1.0
            finally:
                release.set()
                syncer.join(5)
        f.close()
        assert _lines(tmp_path / "audit" / "audit-2026-10-24.1.log") == ["a", "b"]
        assert _lines(tmp_path / "audit.log") == ["c"]


def _sync_process(root: Path) -> AuditProcess:
    with (
        patch("edumatcher.audit.main.make_subscriber"),
        patch("edumatcher.audit.main.make_replier"),
    ):
        return AuditProcess(
            root / "audit.log", False, buffer_size=1000, fsync_interval=0.02
        )


def test_pm_audit_syncs_on_a_thread_of_its_own(tmp_path: Path) -> None:
    """The quiet tail included: with no line arriving, what an earlier flush
    wrote is synced within the interval, and never on the receive thread."""
    proc = _sync_process(tmp_path)
    synced_on: list[str] = []
    done = threading.Event()

    def record(fd: int) -> None:
        synced_on.append(threading.current_thread().name)
        done.set()

    def receive() -> None:
        proc._add_to_buffer("2026-10-24", "[2026-10-24T12:00:00.000+00:00] n=1")
        proc._flush_buffer()
        done.wait(5)
        proc._stop()

    with (
        patch("edumatcher.audit.writer.os.fsync", side_effect=record),
        patch("edumatcher.audit.main.signal.signal"),
        patch.object(proc, "_receive", side_effect=receive),
    ):
        assert proc.run() == 0
    assert synced_on and synced_on[0] == "pm-audit-sync"
    assert not any(t.name == "pm-audit-sync" for t in threading.enumerate())


def test_a_failed_background_sync_is_a_write_error(tmp_path: Path) -> None:
    proc = _sync_process(tmp_path)
    failed = threading.Event()

    def eio(fd: int) -> None:
        if threading.current_thread().name == "pm-audit-sync":
            failed.set()
            raise OSError(5, "EIO")

    def receive() -> None:
        proc._add_to_buffer("2026-10-24", "[2026-10-24T12:00:00.000+00:00] n=1")
        proc._flush_buffer()
        failed.wait(5)
        proc._stop()

    with (
        patch("edumatcher.audit.writer.os.fsync", side_effect=eio),
        patch("edumatcher.audit.main.signal.signal"),
        patch.object(proc, "_receive", side_effect=receive),
    ):
        assert proc.run() == 0
    samples = {m.name: m.value for m in proc.metric_samples()}
    assert samples["audit.write_errors"] >= 1


class _TornWrites:
    """A file object whose next write lands only partly, then fails."""

    def __init__(self, fh: Any) -> None:
        self._fh = fh

    def write(self, data: bytes) -> int:
        self._fh.write(data[:7])
        self._fh.flush()
        raise OSError(28, "No space left on device")

    def __getattr__(self, name: str) -> Any:
        return getattr(self._fh, name)


def test_a_torn_write_is_undone_so_the_retry_writes_each_line_once(
    tmp_path: Path,
) -> None:
    """WP-AUD04 (C7): a write that fails part-way leaves the file as it was,
    and the retry writes the header, the marker and the lines once."""
    import pytest

    log = tmp_path / "audit.log"
    f = AuditFile(log, 1 << 20, timezone.utc, announce_start=True)
    f._fh = _TornWrites(f._fh)
    with pytest.raises(OSError):
        f.write("2026-10-24", ["a", "b"])
    assert log.read_bytes() == b""
    f.write("2026-10-24", ["a", "b"])
    f.close()
    lines = log.read_text().splitlines()
    assert lines[0].startswith("# edumatcher-audit format=1")
    assert lines[1].startswith(RECORDER_START_PREFIX)
    assert lines[2:] == ["a", "b"]


def test_a_failed_sync_after_a_whole_write_does_not_repeat_the_lines(
    tmp_path: Path,
) -> None:
    """The lines are in the file; only their fsync failed.  write() keeps
    them written, and the sync stays due for the loop to retry and count."""
    log = tmp_path / "audit.log"
    f = AuditFile(log, 1 << 20, timezone.utc, fsync_interval=0)
    with patch("edumatcher.audit.writer.os.fsync", side_effect=OSError(5, "EIO")):
        f.write("2026-10-24", ["a"])
    assert f.sync_due()
    f.write("2026-10-24", ["b"])
    f.close()
    assert _lines(log) == ["a", "b"]
