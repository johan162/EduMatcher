"""pm-audit starts the archiver child after a day closes and at start-up (Z4)."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from edumatcher.audit.archive import (
    ArchiveResult,
    PartResult,
    format_part_result,
    format_result,
    is_part_result,
    parse_ratio,
)
from edumatcher.audit.main import AuditProcess
from edumatcher.audit.query import discover_log_files
from edumatcher.monitor.activity import WATCHED_INCREASES

_OK = "print('2026-10-24: 1 part(s), 10.0MB -> 750.0KB (13.5:1)')"


def _process(root: Path, snippet: str = _OK) -> tuple[AuditProcess, list[int]]:
    with (
        patch("edumatcher.audit.main.make_subscriber"),
        patch("edumatcher.audit.main.make_replier"),
    ):
        proc = AuditProcess(root / "audit.log", False, keep_days=7)
    spawned: list[int] = []

    def command() -> list[str]:
        spawned.append(1)
        return [sys.executable, "-c", snippet]

    proc._archiver_command = command
    return proc, spawned


def _wait(proc: AuditProcess) -> None:
    child = proc._archiver
    assert child is not None
    child.wait(timeout=10)
    proc._service_archiver()


def _cross_midnight(proc: AuditProcess) -> None:
    clock = [datetime(2026, 10, 24, 12, 0, tzinfo=timezone.utc)]
    proc._now = lambda: clock[0]
    proc._add_to_buffer("2026-10-24", "[2026-10-24T12:00:00.000+00:00] a")
    clock[0] += timedelta(days=1)
    proc._close_ended_day()


def _sample(proc: AuditProcess, name: str) -> float:
    return next(s.value for s in proc.metric_samples() if s.name == name)


def test_no_day_closed_means_no_archiver(tmp_path: Path) -> None:
    proc, spawned = _process(tmp_path)
    proc._service_archiver()
    assert spawned == [] and proc._archiver is None
    proc._file.close()


def test_a_closed_day_starts_one_archiver_and_counts_its_result(
    tmp_path: Path,
) -> None:
    proc, spawned = _process(tmp_path)
    _cross_midnight(proc)
    proc._service_archiver()
    proc._service_archiver()  # still running or reaped: never a second one
    _wait(proc)
    assert spawned == [1]
    assert _sample(proc, "audit.archives") == 1
    assert _sample(proc, "audit.archive_ratio") == 13.5
    assert _sample(proc, "audit.archive_errors") == 0
    proc._file.close()


def test_a_day_closing_while_it_runs_is_archived_by_the_next_run(
    tmp_path: Path,
) -> None:
    proc, spawned = _process(tmp_path, "import time; time.sleep(0.3)")
    _cross_midnight(proc)
    proc._service_archiver()
    assert proc._archiver is not None
    proc._want_archive()  # another day closes meanwhile
    proc._service_archiver()
    assert spawned == [1]  # not while the first still runs
    _wait(proc)
    assert spawned == [1, 1]
    _wait(proc)
    proc._file.close()


def test_a_failing_archiver_counts_an_error_and_leaves_the_parts_readable(
    tmp_path: Path,
) -> None:
    proc, _ = _process(tmp_path, "import sys; sys.stderr.write('boom'); sys.exit(1)")
    _cross_midnight(proc)
    proc._service_archiver()
    _wait(proc)
    assert _sample(proc, "audit.archive_errors") == 1
    assert _sample(proc, "audit.archives") == 0
    assert [p.name for p in discover_log_files(tmp_path / "audit.log")][:1] == [
        "audit-2026-10-24.1.log"
    ]
    proc._file.close()


def test_the_archiver_that_cannot_start_is_an_error_not_a_crash(
    tmp_path: Path,
) -> None:
    proc, _ = _process(tmp_path)
    _cross_midnight(proc)
    with patch("edumatcher.audit.main.subprocess.Popen", side_effect=OSError("no")):
        proc._service_archiver()
    assert _sample(proc, "audit.archive_errors") == 1
    proc._file.close()


def test_start_up_asks_for_an_archive_run(tmp_path: Path) -> None:
    proc, spawned = _process(tmp_path)
    proc._running = False
    with patch.object(proc, "_receive"):
        proc.run()
    assert proc._archive_wanted is True and spawned == []


def test_the_real_command_runs_pending_with_the_retention_and_low_priority(
    tmp_path: Path,
) -> None:
    with (
        patch("edumatcher.audit.main.make_subscriber"),
        patch("edumatcher.audit.main.make_replier"),
    ):
        proc = AuditProcess(tmp_path / "audit.log", False, keep_days=7)
    cmd = proc._archiver_command()
    assert cmd[:3] == ["nice", "-n", "10"]
    assert cmd[cmd.index("--log-file") + 1] == str(tmp_path / "audit.log")
    assert cmd[-4:] == ["archive", "--pending", "--keep-days", "7"]
    proc._file.close()


def test_the_result_line_round_trips_and_other_lines_do_not_parse() -> None:
    line = format_result(ArchiveResult("2026-10-24", 3, 1350, 100), ("1.3KB", "100B"))
    assert parse_ratio(line) == 13.5
    assert parse_ratio("removed audit-2026-09-01.log.zst (older than 30 days)") is None
    assert parse_ratio("2026-10-24: no parts to archive") is None


def test_archive_errors_are_a_watched_monitor_increase() -> None:
    assert WATCHED_INCREASES["audit.archive_errors"] == "audit_archive_errors"


def test_a_real_archiver_replaces_the_closed_day_with_one_zst(
    tmp_path: Path,
) -> None:
    """End to end with the real child: day closes, parts become the archive."""
    with (
        patch("edumatcher.audit.main.make_subscriber"),
        patch("edumatcher.audit.main.make_replier"),
    ):
        proc = AuditProcess(tmp_path / "audit.log", False)
    proc._archiver_command = lambda: [
        c for c in AuditProcess._archiver_command(proc) if c not in ("nice", "-n", "10")
    ]
    _cross_midnight(proc)
    proc._service_archiver()
    _wait(proc)
    names = sorted(p.name for p in (tmp_path / "audit").iterdir())
    assert names == [".archive.lock", "audit-2026-10-24.log.zst", "manifest.jsonl"]
    assert _sample(proc, "audit.archives") == 1
    assert _sample(proc, "audit.archive_errors") == 0
    proc._file.close()


def test_a_temp_file_that_cannot_be_made_is_an_archive_error(tmp_path: Path) -> None:
    proc, spawned = _process(tmp_path)
    _cross_midnight(proc)
    with patch(
        "edumatcher.audit.main.tempfile.TemporaryFile", side_effect=OSError("no")
    ):
        proc._service_archiver()
    assert _sample(proc, "audit.archive_errors") == 1 and spawned == []
    proc._file.close()


def test_a_busy_lock_asks_for_another_run_later(tmp_path: Path) -> None:
    """A manual run held the lock: the closed day is not forgotten (C13)."""
    from edumatcher.audit.archive import ARCHIVE_BUSY_LINE

    proc, spawned = _process(tmp_path, f"print({ARCHIVE_BUSY_LINE!r})")
    _cross_midnight(proc)
    proc._service_archiver()
    _wait(proc)
    assert proc._archive_wanted is True
    proc._service_archiver()  # not at once: the manual run may still hold it
    assert len(spawned) == 1
    proc._archive_not_before = 0.0
    proc._service_archiver()
    assert len(spawned) == 2
    _wait(proc)
    proc._file.close()


def test_write_errors_are_a_watched_monitor_increase() -> None:
    assert WATCHED_INCREASES["audit.write_errors"] == "audit_write_errors"


# --- PC5: a part closing starts the archiver too --------------------------------

_PARTS = (
    "print('audit-2026-10-24.1.log: 256.0MB -> 20.0MB (12.8:1)');"
    "print('audit-2026-10-24.2.log: 256.0MB -> 19.0MB (13.5:1)')"
)


def _close_a_part(proc: AuditProcess) -> None:
    """Write past --max-file-mb, so the writer closes audit.log as a part."""
    proc._file._max_bytes = 1
    proc._add_to_buffer("2026-10-24", "[2026-10-24T12:00:00.000+00:00] a")
    with proc._buffer_lock:
        proc._flush_locked()


def test_a_size_roll_starts_the_archiver(tmp_path: Path) -> None:
    proc, spawned = _process(tmp_path)
    _close_a_part(proc)
    assert (tmp_path / "audit" / "audit-2026-10-24.1.log").exists()
    proc._service_archiver()
    _wait(proc)
    assert spawned == [1]
    proc._file.close()


def test_parts_closing_while_it_runs_start_one_more_child_not_two(
    tmp_path: Path,
) -> None:
    proc, spawned = _process(tmp_path, "import time; time.sleep(0.3)")
    _close_a_part(proc)
    proc._service_archiver()
    _close_a_part(proc)
    _close_a_part(proc)
    proc._service_archiver()
    assert spawned == [1]
    _wait(proc)
    assert spawned == [1, 1]
    _wait(proc)
    assert spawned == [1, 1]
    proc._file.close()


def test_compressed_parts_are_counted_apart_from_archives(tmp_path: Path) -> None:
    proc, _ = _process(tmp_path, _PARTS + ";" + _OK)
    _close_a_part(proc)
    proc._service_archiver()
    _wait(proc)
    assert _sample(proc, "audit.parts_compressed") == 2
    assert _sample(proc, "audit.archives") == 1
    assert _sample(proc, "audit.archive_ratio") == 13.5
    proc._file.close()


def test_the_part_line_round_trips_and_a_day_line_is_not_a_part() -> None:
    line = format_part_result(
        PartResult("audit-2026-10-24.7.log", 1280, 100), ("1.3KB", "100B")
    )
    assert is_part_result(line)
    assert parse_ratio(line) is None
    day = format_result(ArchiveResult("2026-10-24", 3, 1350, 100), ("1.3KB", "100B"))
    assert not is_part_result(day)
    assert not is_part_result("[ERROR] audit-2026-10-24.7.log: verification failed")


def test_a_real_archiver_at_start_up_compresses_parts_left_plain(
    tmp_path: Path,
) -> None:
    """pm-audit was stopped mid-day: its closed parts are still plain. A day
    after every real today, so the part is never a closed day's."""
    parts = tmp_path / "audit"
    parts.mkdir()
    (parts / "audit-2999-01-01.1.log").write_text("[2999-01-01T10:00:00.000+00:00] a\n")
    with (
        patch("edumatcher.audit.main.make_subscriber"),
        patch("edumatcher.audit.main.make_replier"),
    ):
        proc = AuditProcess(tmp_path / "audit.log", False)
    proc._archiver_command = lambda: [
        c for c in AuditProcess._archiver_command(proc) if c not in ("nice", "-n", "10")
    ]
    proc._running = False
    with patch.object(proc, "_receive"):
        proc.run()
    proc._service_archiver()
    _wait(proc)
    names = sorted(p.name for p in parts.iterdir() if p.name.startswith("audit-"))
    assert names == ["audit-2999-01-01.1.log.zst"]
    assert _sample(proc, "audit.parts_compressed") == 1
    assert _sample(proc, "audit.archive_errors") == 0
