"""Reader scope: live trail by default, ``--date`` for a day, archive paths (Z5)."""

from __future__ import annotations

import json
import time
from datetime import timezone
from pathlib import Path

import pytest
from compression import zstd

from edumatcher.audit.archive import archive_day
from edumatcher.audit.cli import main as cli_main
from edumatcher.audit.query import (
    discover_day_files,
    discover_log_files,
    iter_entries,
    open_log_file,
)
from edumatcher.audit.replay import index as episode_index
from edumatcher.audit.replay.cli import main as replay_main
from tests.conftest import REPLAY_FIXTURES

COMBO = REPLAY_FIXTURES / "04_quote_oco_combo.log"
DAY = "2026-09-08"  # the day the fixture was recorded on
NEXT = "2026-09-09"


def _line(day: str, n: int, topic: str = "order.new") -> str:
    return f'[{day}T10:00:{n:02d}.000+00:00] [{topic}] {{"order_id": "{day}-{n}"}}'


@pytest.fixture(autouse=True)
def _utc_session(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("edumatcher.audit.cli.session_timezone", lambda: timezone.utc)
    monkeypatch.setattr(
        "edumatcher.audit.replay.cli.session_timezone", lambda: timezone.utc
    )


def _write(path: Path, lines: list[str]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f"{x}\n" for x in lines), encoding="utf-8")
    return path


def _cli(monkeypatch: pytest.MonkeyPatch, root: Path, *argv: str) -> int:
    monkeypatch.setattr(
        "sys.argv", ["pm-audit-cli", "--log-file", str(root / "audit.log"), *argv]
    )
    try:
        cli_main()
    except SystemExit as exc:
        return int(exc.code or 0)
    return 0


@pytest.fixture()
def trail(tmp_path: Path) -> Path:
    """Yesterday as two parts, today in audit.log."""
    _write(tmp_path / "audit" / f"audit-{DAY}.1.log", [_line(DAY, 1), _line(DAY, 2)])
    _write(tmp_path / "audit" / f"audit-{DAY}.2.log", [_line(DAY, 3)])
    _write(tmp_path / "audit.log", [_line(NEXT, 1)])
    return tmp_path


def _order_ids(out: str) -> list[str]:
    return [r["order_id"] for r in json.loads(out)]


class TestDiscoverDayFiles:
    def test_parts_then_the_active_file_when_it_holds_the_day(
        self, trail: Path
    ) -> None:
        parts = [trail / "audit" / f"audit-{DAY}.{n}.log" for n in (1, 2)]
        assert discover_day_files(trail / "audit.log", DAY, timezone.utc) == parts
        assert discover_day_files(trail / "audit.log", NEXT, timezone.utc) == [
            trail / "audit.log"
        ]

    def test_the_archive_replaces_the_parts(self, trail: Path) -> None:
        archive_day(trail / "audit", DAY, today=NEXT)
        archive = trail / "audit" / f"audit-{DAY}.log.zst"
        assert discover_day_files(trail / "audit.log", DAY, timezone.utc) == [archive]

    def test_an_unknown_day_has_no_files(self, trail: Path) -> None:
        assert discover_day_files(trail / "audit.log", "2020-01-01", timezone.utc) == []


class TestExplicitFile:
    def test_an_archive_path_is_read_alone(self, trail: Path) -> None:
        archive_day(trail / "audit", DAY, today=NEXT)
        archive = trail / "audit" / f"audit-{DAY}.log.zst"
        assert discover_log_files(archive) == [archive]
        assert len(list(iter_entries(discover_log_files(archive)))) == 3

    def test_a_part_path_is_read_alone(self, trail: Path) -> None:
        part = trail / "audit" / f"audit-{DAY}.2.log"
        assert discover_log_files(part) == [part]

    def test_date_with_an_archive_path_is_refused(
        self,
        monkeypatch: pytest.MonkeyPatch,
        trail: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        archive_day(trail / "audit", DAY, today=NEXT)
        archive = trail / "audit" / f"audit-{DAY}.log.zst"
        monkeypatch.setattr(
            "sys.argv",
            ["pm-audit-cli", "--log-file", str(archive), "events", "--date", DAY],
        )
        with pytest.raises(SystemExit) as exc:
            cli_main()
        assert exc.value.code == 2
        assert "archive --log-file" in capsys.readouterr().err
        assert replay_main(["--log-file", str(archive), "--date", DAY, "stats"]) == 2


class TestAuditCliScope:
    def test_the_default_is_the_live_trail_only(
        self,
        monkeypatch: pytest.MonkeyPatch,
        trail: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        archive_day(trail / "audit", DAY, today=NEXT)
        assert _cli(monkeypatch, trail, "--format", "json", "events") == 0
        assert _order_ids(capsys.readouterr().out) == [f"{NEXT}-1"]

    def test_date_reads_the_parts_before_archiving(
        self,
        monkeypatch: pytest.MonkeyPatch,
        trail: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        assert (
            _cli(monkeypatch, trail, "--format", "json", "events", "--date", DAY) == 0
        )
        assert _order_ids(capsys.readouterr().out) == [f"{DAY}-{n}" for n in (1, 2, 3)]

    def test_date_reads_the_archive_after_archiving(
        self,
        monkeypatch: pytest.MonkeyPatch,
        trail: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        archive_day(trail / "audit", DAY, today=NEXT)
        assert (
            _cli(monkeypatch, trail, "--format", "json", "events", "--date", DAY) == 0
        )
        assert _order_ids(capsys.readouterr().out) == [f"{DAY}-{n}" for n in (1, 2, 3)]

    def test_date_is_the_trading_day_not_a_utc_window(
        self,
        monkeypatch: pytest.MonkeyPatch,
        trail: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """A line stamped the previous UTC evening can belong to the day's file."""
        _write(
            trail / "audit" / f"audit-{DAY}.3.log",
            [f'[{DAY}T23:30:00.000+00:00] [order.new] {{"order_id": "late"}}'],
        )
        assert (
            _cli(monkeypatch, trail, "--format", "json", "events", "--date", DAY) == 0
        )
        assert "late" in _order_ids(capsys.readouterr().out)

    def test_an_unknown_day_is_an_error(
        self,
        monkeypatch: pytest.MonkeyPatch,
        trail: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        assert _cli(monkeypatch, trail, "events", "--date", "2020-01-01") == 1
        assert "No audit data for 2020-01-01" in capsys.readouterr().err

    def test_date_and_follow_are_mutually_exclusive(
        self, monkeypatch: pytest.MonkeyPatch, trail: Path
    ) -> None:
        assert _cli(monkeypatch, trail, "events", "--date", DAY, "--follow") == 2

    def test_an_archive_path_as_log_file_reads_just_that_day(
        self,
        monkeypatch: pytest.MonkeyPatch,
        trail: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        archive_day(trail / "audit", DAY, today=NEXT)
        archive = trail / "audit" / f"audit-{DAY}.log.zst"
        monkeypatch.setattr(
            "sys.argv",
            ["pm-audit-cli", "--log-file", str(archive), "--format", "json", "events"],
        )
        cli_main()
        assert _order_ids(capsys.readouterr().out) == [f"{DAY}-{n}" for n in (1, 2, 3)]


class TestFollowAcrossRollover:
    def test_every_line_is_printed_once(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        log = _write(tmp_path / "audit.log", [_line(DAY, 1), _line(DAY, 2)])
        calls = {"n": 0}

        def sleep(_s: float) -> None:
            calls["n"] += 1
            if calls["n"] == 1:  # lines arrive, then the day closes
                with log.open("a", encoding="utf-8") as fh:
                    fh.write(_line(DAY, 3) + "\n")
                log.rename(tmp_path / "audit.log.tmp")
                (tmp_path / "audit").mkdir()
                (tmp_path / "audit.log.tmp").rename(
                    tmp_path / "audit" / f"audit-{DAY}.1.log"
                )
                _write(log, [_line(NEXT, 1)])
            elif calls["n"] == 2:  # and a line after the rollover
                with log.open("a", encoding="utf-8") as fh:
                    fh.write(_line(NEXT, 2) + "\n")
            else:
                raise KeyboardInterrupt

        monkeypatch.setattr(time, "sleep", sleep)
        assert (
            _cli(monkeypatch, tmp_path, "--format", "json", "events", "--follow") == 0
        )
        seen: list[str] = []
        decoder = json.JSONDecoder()
        text = capsys.readouterr().out.strip()
        i = 0
        while i < len(text):
            obj, i = decoder.raw_decode(text, i)
            seen += [r["order_id"] for r in obj]
            while i < len(text) and text[i].isspace():
                i += 1
        assert seen == [f"{DAY}-1", f"{DAY}-2", f"{DAY}-3", f"{NEXT}-1", f"{NEXT}-2"]


class TestHealthStats:
    def test_parts_and_archives_with_the_ratio(self, trail: Path) -> None:
        from edumatcher.audit.cli import _collect_log_stats

        before = _collect_log_stats(trail / "audit.log", None, None)
        assert (before["parts"], before["archives"]) == (2, 0)
        archive_day(trail / "audit", DAY, today=NEXT)
        after = _collect_log_stats(trail / "audit.log", None, None)
        assert (after["parts"], after["archives"]) == (0, 1)
        assert after["archives_content_bytes"] == before["parts_bytes"]
        assert after["archives_bytes"] > 0


def _compress(part: Path, *, keep: bool = False) -> Path:
    """``part`` as the compressed part ``<part>.zst``; the plain one is
    deleted unless ``keep`` (a crash between rename and delete)."""
    out = part.with_name(part.name + ".zst")
    with zstd.open(out, "wb") as fh:
        fh.write(part.read_bytes())
    if not keep:
        part.unlink()
    return out


class TestCompressedParts:
    """PC1: ``audit-D.N.log.zst`` is a closed part, read like the plain one."""

    def test_a_compressed_part_reads_like_the_plain_one(self, trail: Path) -> None:
        log = trail / "audit.log"
        plain = [e.to_dict() for e in iter_entries(discover_log_files(log))]
        first = _compress(trail / "audit" / f"audit-{DAY}.1.log")
        files = discover_log_files(log)
        assert files == [first, trail / "audit" / f"audit-{DAY}.2.log", log]
        mixed = [e.to_dict() for e in iter_entries(files)]
        for row in plain + mixed:
            row.pop("file")
        assert mixed == plain

    def test_the_parts_order_by_number_not_by_name(self, tmp_path: Path) -> None:
        for n in (2, 10):
            _write(tmp_path / "audit" / f"audit-{DAY}.{n}.log", [_line(DAY, n)])
        _compress(tmp_path / "audit" / f"audit-{DAY}.2.log")
        assert [
            e.order_id for e in iter_entries(discover_log_files(tmp_path / "audit.log"))
        ] == [f"{DAY}-2", f"{DAY}-10"]

    def test_both_forms_of_one_part_are_read_once_from_the_plain_one(
        self, trail: Path
    ) -> None:
        part = trail / "audit" / f"audit-{DAY}.1.log"
        _compress(part, keep=True)
        log = trail / "audit.log"
        assert discover_log_files(log)[0] == part
        assert discover_day_files(log, DAY, timezone.utc)[0] == part
        ids = [e.order_id for e in iter_entries(discover_log_files(log))]
        assert ids == [f"{DAY}-1", f"{DAY}-2", f"{DAY}-3", f"{NEXT}-1"]

    def test_a_day_with_an_archive_ignores_its_leftover_compressed_parts(
        self, trail: Path
    ) -> None:
        part = trail / "audit" / f"audit-{DAY}.1.log"
        content = part.read_bytes()
        archive_day(trail / "audit", DAY, today=NEXT)
        part.write_bytes(content)
        _compress(part)
        log = trail / "audit.log"
        archive = trail / "audit" / f"audit-{DAY}.log.zst"
        assert discover_log_files(log) == [log]
        assert discover_day_files(log, DAY, timezone.utc) == [archive]

    def test_discover_day_files_takes_the_compressed_parts(self, trail: Path) -> None:
        second = _compress(trail / "audit" / f"audit-{DAY}.2.log")
        assert discover_day_files(trail / "audit.log", DAY, timezone.utc) == [
            trail / "audit" / f"audit-{DAY}.1.log",
            second,
        ]

    def test_a_compressed_part_path_is_read_alone(self, trail: Path) -> None:
        part = _compress(trail / "audit" / f"audit-{DAY}.2.log")
        assert discover_log_files(part) == [part]
        assert [e.order_id for e in iter_entries([part])] == [f"{DAY}-3"]

    def test_a_part_compressed_after_discovery_is_read_from_the_zst(
        self, trail: Path
    ) -> None:
        # The archiver replaces a plain part between a reader's discovery and
        # its open: every reader, not only --follow, reads the compressed one.
        files = discover_log_files(trail / "audit.log")
        _compress(trail / "audit" / f"audit-{DAY}.1.log")
        ids = [e.order_id for e in iter_entries(files)]
        assert ids == [f"{DAY}-1", f"{DAY}-2", f"{DAY}-3", f"{NEXT}-1"]

    def test_only_a_part_falls_back_to_a_compressed_form(self, tmp_path: Path) -> None:
        _write(tmp_path / "audit.log.zst", ["not a part"])
        with pytest.raises(FileNotFoundError):
            list(open_log_file(tmp_path / "audit.log"))

    def test_rawlines_reads_archives_and_compressed_parts_once(
        self, trail: Path
    ) -> None:
        from edumatcher.audit.rawlines import audit_files

        _write(trail / "audit" / f"audit-{NEXT}.1.log", [_line(NEXT, 0)])
        archive_day(trail / "audit", DAY, today=NEXT)
        part = _compress(trail / "audit" / f"audit-{NEXT}.1.log", keep=True)
        assert audit_files(trail) == [
            trail / "audit" / f"audit-{DAY}.log.zst",
            part.with_name(f"audit-{NEXT}.1.log"),
            trail / "audit.log",
        ]
        part.with_name(f"audit-{NEXT}.1.log").unlink()
        assert audit_files(trail)[1] == part
        assert [e.order_id for e in iter_entries(audit_files(trail))] == [
            f"{DAY}-1",
            f"{DAY}-2",
            f"{DAY}-3",
            f"{NEXT}-0",
            f"{NEXT}-1",
        ]

    def test_follow_reads_a_part_compressed_between_polls(
        self,
        monkeypatch: pytest.MonkeyPatch,
        trail: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        log = trail / "audit.log"
        calls = {"n": 0}
        real_discover = discover_log_files

        def discover(*args: object, **kwargs: object) -> list[Path]:
            found = real_discover(*args, **kwargs)  # type: ignore[arg-type]
            if calls["n"] == 1:  # the archiver runs between discover and open
                _compress(trail / "audit" / f"audit-{DAY}.1.log")
            return found

        def sleep(_s: float) -> None:
            calls["n"] += 1
            if calls["n"] == 1:
                with log.open("a", encoding="utf-8") as fh:
                    fh.write(_line(NEXT, 2) + "\n")
            elif calls["n"] > 1:
                raise KeyboardInterrupt

        monkeypatch.setattr(time, "sleep", sleep)
        monkeypatch.setattr("edumatcher.audit.cli.discover_log_files", discover)
        assert _cli(monkeypatch, trail, "--format", "json", "events", "--follow") == 0
        seen: list[str] = []
        decoder = json.JSONDecoder()
        text = capsys.readouterr().out.strip()
        i = 0
        while i < len(text):
            obj, i = decoder.raw_decode(text, i)
            seen += [r["order_id"] for r in obj]
            while i < len(text) and text[i].isspace():
                i += 1
        assert seen == [f"{DAY}-1", f"{DAY}-2", f"{DAY}-3", f"{NEXT}-1", f"{NEXT}-2"]


class TestHealthStatsCompressedParts:
    def test_compressed_parts_are_counted_apart_from_archives(
        self, trail: Path
    ) -> None:
        from edumatcher.audit.cli import _collect_log_stats

        part = _compress(trail / "audit" / f"audit-{DAY}.1.log")
        stats = _collect_log_stats(trail / "audit.log", None, None)
        assert (stats["parts"], stats["compressed_parts"], stats["archives"]) == (
            1,
            1,
            0,
        )
        assert stats["compressed_parts_bytes"] == part.stat().st_size
        assert stats["total_size_bytes"] == sum(
            p.stat().st_size for p in (trail / "audit.log", *trail.glob("audit/*"))
        )


def _split_fixture(root: Path) -> Path:
    """The combo fixture as day D's two parts, plus an empty active file."""
    lines = COMBO.read_text(encoding="utf-8").splitlines()
    half = len(lines) // 2
    _write(root / "audit" / f"audit-{DAY}.1.log", lines[:half])
    _write(root / "audit" / f"audit-{DAY}.2.log", lines[half:])
    _write(root / "audit.log", [])
    return root / "audit.log"


class TestReplayScope:
    def _run(
        self, log: Path, db: Path, *extra: str, capsys: pytest.CaptureFixture[str]
    ) -> str:
        capsys.readouterr()
        argv = ["--log-file", str(log), "--db", str(db), *extra, "episodes"]
        assert replay_main(argv) == 0
        return capsys.readouterr().out

    def _index(self, log: Path, db: Path, capsys: pytest.CaptureFixture[str]) -> str:
        """The episode count ``index`` reports for the day (the index is
        what ``story`` reads; the reports read the log)."""
        capsys.readouterr()
        argv = ["--log-file", str(log), "--db", str(db), "--date", DAY, "index"]
        assert replay_main(argv) == 0
        return capsys.readouterr().out.split(": ", 1)[1]

    def test_the_default_reads_the_live_trail_not_an_archive(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        log = _split_fixture(tmp_path)
        archive_day(tmp_path / "audit", DAY, today=NEXT)
        capsys.readouterr()
        assert replay_main(["--log-file", str(log), "episodes"]) == 1
        # Nothing: the archived day is not in the live trail.
        assert "nothing to narrate" in capsys.readouterr().err

    def test_date_replays_an_archive_like_the_plain_fixture(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        log = _split_fixture(tmp_path)
        plain = self._run(COMBO, tmp_path / "plain.db", capsys=capsys)
        from_parts = self._run(log, tmp_path / "a.db", "--date", DAY, capsys=capsys)
        archive_day(tmp_path / "audit", DAY, today=NEXT)
        from_archive = self._run(log, tmp_path / "b.db", "--date", DAY, capsys=capsys)
        assert plain
        assert from_parts == plain
        assert from_archive == plain

    def test_the_index_rebuilds_after_archiving_and_finds_the_same_episodes(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        log = _split_fixture(tmp_path)
        db = tmp_path / "replay.db"
        before = self._index(log, db, capsys=capsys)
        parts = discover_day_files(log, DAY, timezone.utc)
        with episode_index.reading(db) as conn:
            assert episode_index.is_current(conn, parts)

        archive_day(tmp_path / "audit", DAY, today=NEXT)
        after = self._index(log, db, capsys=capsys)

        archive = discover_day_files(log, DAY, timezone.utc)
        assert archive != parts
        with episode_index.reading(db) as conn:
            assert not episode_index.is_current(conn, parts)
            assert episode_index.is_current(conn, archive)
        assert after == before

    def test_an_archive_path_replays_by_itself(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _split_fixture(tmp_path)
        archive_day(tmp_path / "audit", DAY, today=NEXT)
        archive = tmp_path / "audit" / f"audit-{DAY}.log.zst"
        out = self._run(archive, tmp_path / "c.db", capsys=capsys)
        assert out == self._run(COMBO, tmp_path / "d.db", capsys=capsys)


def test_the_archive_really_is_zstd(trail: Path) -> None:
    archive_day(trail / "audit", DAY, today=NEXT)
    with zstd.open(trail / "audit" / f"audit-{DAY}.log.zst", "rt") as fh:
        assert fh.read().count("\n") == 3
