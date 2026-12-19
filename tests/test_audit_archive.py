"""Daily zstd archives: ``archive_day`` and ``pm-audit-cli archive`` (Z3)."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, NamedTuple

import pytest
from compression import zstd

from edumatcher.audit.archive import (
    ARCHIVE_BUSY_LINE,
    ArchiveBusy,
    ArchiveError,
    ArchiveResult,
    apply_retention,
    archive_day,
    archive_lock,
    compress_part,
    pending_days,
)
from edumatcher.audit.cli import main as cli_main
from edumatcher.audit.query import discover_log_files, iter_entries
from edumatcher.audit.writer import RECORDER_START_PREFIX, header_line


class _Usage(NamedTuple):
    total: int
    used: int
    free: int


DAY = "2026-10-24"
TODAY = "2026-10-25"
STEPS = ["compressed", "verified", "renamed", "recorded", "deleted"]
PART_STEPS = ["compressed", "verified", "renamed", "deleted"]


def _line(n: int, day: str = DAY) -> str:
    return f'[{day}T10:00:{n % 60:02d}.000+00:00] [order.new] {{"id": "{n}"}}\n'


def _make_parts(audit_dir: Path, day: str = DAY, parts: int = 3) -> bytes:
    """Write ``parts`` closed parts; return their concatenation."""
    audit_dir.mkdir(parents=True, exist_ok=True)
    whole = b""
    n = 0
    for i in range(1, parts + 1):
        text = "".join(_line(n + k, day) for k in range(50))
        n += 50
        (audit_dir / f"audit-{day}.{i}.log").write_text(text)
        whole += text.encode()
    return whole


def _archive_bytes(audit_dir: Path, day: str = DAY) -> bytes:
    with zstd.open(audit_dir / f"audit-{day}.log.zst", "rb") as fh:
        return fh.read()


def _names(audit_dir: Path) -> list[str]:
    return sorted(
        p.name
        for p in audit_dir.iterdir()
        if p.name not in (".archive.lock", "manifest.jsonl")
    )


class TestArchiveDay:
    def test_round_trips_byte_for_byte_and_removes_the_parts(
        self, tmp_path: Path
    ) -> None:
        whole = _make_parts(tmp_path)
        result = archive_day(tmp_path, DAY, today=TODAY)
        assert result is not None and result.parts == 3
        assert result.bytes_in == len(whole)
        assert _archive_bytes(tmp_path) == whole
        assert _names(tmp_path) == [f"audit-{DAY}.log.zst"]

    def test_refuses_today_and_the_future(self, tmp_path: Path) -> None:
        _make_parts(tmp_path, TODAY)
        with pytest.raises(ArchiveError, match="not closed yet"):
            archive_day(tmp_path, TODAY, today=TODAY)
        assert len(_names(tmp_path)) == 3

    def test_a_day_without_parts_is_a_no_op(self, tmp_path: Path) -> None:
        assert archive_day(tmp_path, DAY, today=TODAY) is None

    def test_parts_are_concatenated_in_number_order(self, tmp_path: Path) -> None:
        tmp_path.mkdir(exist_ok=True)
        for n in (10, 2, 1):  # 10 sorts before 2 as text
            (tmp_path / f"audit-{DAY}.{n}.log").write_text(f"part {n}\n")
        archive_day(tmp_path, DAY, today=TODAY)
        assert _archive_bytes(tmp_path) == b"part 1\npart 2\npart 10\n"

    @pytest.mark.parametrize("crash_after", STEPS)
    def test_a_crash_after_any_step_recovers_on_rerun(
        self, tmp_path: Path, crash_after: str
    ) -> None:
        whole = _make_parts(tmp_path)

        def crash(step: str) -> None:
            if step == crash_after:
                raise KeyboardInterrupt(step)

        with pytest.raises(KeyboardInterrupt):
            archive_day(tmp_path, DAY, today=TODAY, on_step=crash)
        # Never neither: either the parts or the archive survive the crash.
        names = _names(tmp_path)
        assert any(n.endswith(".zst") or n.endswith(".log") for n in names)

        archive_day(tmp_path, DAY, today=TODAY)

        assert _names(tmp_path) == [f"audit-{DAY}.log.zst"]
        assert _archive_bytes(tmp_path) == whole

    def test_a_corrupt_leftover_part_file_is_redone(self, tmp_path: Path) -> None:
        whole = _make_parts(tmp_path)
        (tmp_path / f"audit-{DAY}.log.zst.part").write_bytes(b"garbage")
        archive_day(tmp_path, DAY, today=TODAY)
        assert _archive_bytes(tmp_path) == whole
        assert _names(tmp_path) == [f"audit-{DAY}.log.zst"]

    def test_a_crash_midway_through_deleting_the_parts_loses_nothing(
        self, tmp_path: Path
    ) -> None:
        whole = _make_parts(tmp_path)

        def crash(step: str) -> None:
            if step == "renamed":
                raise KeyboardInterrupt

        with pytest.raises(KeyboardInterrupt):
            archive_day(tmp_path, DAY, today=TODAY, on_step=crash)
        (tmp_path / f"audit-{DAY}.1.log").unlink()  # the first part was deleted

        result = archive_day(tmp_path, DAY, today=TODAY)

        assert result is not None and result.parts == 2
        assert _names(tmp_path) == [f"audit-{DAY}.log.zst"]
        assert _archive_bytes(tmp_path) == whole

    def test_parts_written_after_the_archive_are_appended_to_it(
        self, tmp_path: Path
    ) -> None:
        whole = _make_parts(tmp_path)
        archive_day(tmp_path, DAY, today=TODAY)
        late = _line(7).encode()
        (tmp_path / f"audit-{DAY}.1.log").write_bytes(late)  # the day reopened

        archive_day(tmp_path, DAY, today=TODAY)

        assert _names(tmp_path) == [f"audit-{DAY}.log.zst"]
        assert _archive_bytes(tmp_path) == whole + late

    def test_an_archive_that_does_not_hold_the_parts_is_kept_not_remade(
        self, tmp_path: Path
    ) -> None:
        whole = _make_parts(tmp_path)
        (tmp_path / f"audit-{DAY}.log.zst").write_bytes(zstd.compress(b"earlier\n"))
        archive_day(tmp_path, DAY, today=TODAY)
        assert _archive_bytes(tmp_path) == b"earlier\n" + whole

    def test_an_unreadable_archive_next_to_parts_is_refused_and_both_are_kept(
        self, tmp_path: Path
    ) -> None:
        whole = _make_parts(tmp_path)
        broken = zstd.compress(whole)[:20]
        (tmp_path / f"audit-{DAY}.log.zst").write_bytes(broken)
        with pytest.raises(ArchiveError, match="unreadable"):
            archive_day(tmp_path, DAY, today=TODAY)
        assert (tmp_path / f"audit-{DAY}.log.zst").read_bytes() == broken
        assert len(_names(tmp_path)) == 4

    def test_a_write_error_while_compressing_drops_the_temp_file(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _make_parts(tmp_path)

        def no_space(_fd: int) -> None:
            raise OSError(28, "No space left on device")

        monkeypatch.setattr("edumatcher.audit.archive.os.fsync", no_space)
        with pytest.raises(OSError):
            archive_day(tmp_path, DAY, today=TODAY)
        assert _names(tmp_path) == [f"audit-{DAY}.{n}.log" for n in (1, 2, 3)]

    def test_low_free_space_refuses_and_keeps_the_parts(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _make_parts(tmp_path)
        monkeypatch.setattr(shutil, "disk_usage", lambda _p: _Usage(100, 100, 1))
        with pytest.raises(ArchiveError, match="free space"):
            archive_day(tmp_path, DAY, today=TODAY)
        assert len(_names(tmp_path)) == 3

    def test_failed_verification_keeps_parts_and_drops_the_temp_file(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _make_parts(tmp_path)
        import edumatcher.audit.archive as mod

        monkeypatch.setattr(mod, "_digest_archive", lambda _p: ("bad", 0))
        with pytest.raises(ArchiveError, match="verification"):
            archive_day(tmp_path, DAY, today=TODAY)
        assert _names(tmp_path) == [f"audit-{DAY}.{n}.log" for n in (1, 2, 3)]

    def test_the_live_trail_never_repeats_a_line_across_the_crash_window(
        self, tmp_path: Path
    ) -> None:
        """Archive renamed but parts not yet deleted: still one copy to read."""
        _make_parts(tmp_path / "audit")
        log = tmp_path / "audit.log"
        log.write_text(_line(999, TODAY))

        def crash(step: str) -> None:
            if step == "renamed":
                raise KeyboardInterrupt

        with pytest.raises(KeyboardInterrupt):
            archive_day(tmp_path / "audit", DAY, today=TODAY, on_step=crash)
        assert discover_log_files(log) == [log]
        assert len(list(iter_entries(discover_log_files(log)))) == 1


def _zst_bytes(path: Path) -> bytes:
    with zstd.open(path, "rb") as fh:
        return fh.read()


class TestCompressPart:
    """PC2: one closed part to one verified ``audit-D.N.log.zst``."""

    def _part(self, audit_dir: Path, n: int = 2) -> tuple[Path, bytes]:
        _make_parts(audit_dir, parts=n)
        part = audit_dir / f"audit-{DAY}.{n}.log"
        return part, part.read_bytes()

    def test_round_trips_byte_for_byte_and_removes_the_plain_part(
        self, tmp_path: Path
    ) -> None:
        part, data = self._part(tmp_path)
        steps: list[str] = []
        result = compress_part(tmp_path, part, on_step=steps.append)
        compressed = tmp_path / f"audit-{DAY}.2.log.zst"
        assert steps == PART_STEPS
        assert _zst_bytes(compressed) == data
        assert _names(tmp_path) == [f"audit-{DAY}.1.log", compressed.name]
        assert result is not None
        assert (result.name, result.bytes_in, result.bytes_out) == (
            part.name,
            len(data),
            compressed.stat().st_size,
        )
        assert result.ratio == len(data) / compressed.stat().st_size

    def test_the_frame_header_carries_the_content_size(self, tmp_path: Path) -> None:
        from edumatcher.audit.archive import archive_content_size

        part, data = self._part(tmp_path)
        compress_part(tmp_path, part)
        assert archive_content_size(tmp_path / f"audit-{DAY}.2.log.zst") == len(data)

    def test_the_level_is_used(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        levels: list[int] = []
        real = zstd.ZstdCompressor

        class Spy:
            FLUSH_FRAME = real.FLUSH_FRAME

            def __new__(cls, level: int) -> Any:
                levels.append(level)
                return real(level=level)

        monkeypatch.setattr(zstd, "ZstdCompressor", Spy)
        part, _ = self._part(tmp_path)
        compress_part(tmp_path, part, level=3)
        assert levels == [3]

    def test_a_part_already_compressed_is_a_no_op(self, tmp_path: Path) -> None:
        part, _ = self._part(tmp_path)
        compress_part(tmp_path, part)
        assert compress_part(tmp_path, part) is None

    def test_only_a_plain_part_is_compressed(self, tmp_path: Path) -> None:
        tmp_path.mkdir(exist_ok=True)
        for name in ("audit.log", f"audit-{DAY}.log.zst", f"audit-{DAY}.1.log.zst"):
            with pytest.raises(ArchiveError, match="not a plain part"):
                compress_part(tmp_path, tmp_path / name)

    @pytest.mark.parametrize("crash_after", PART_STEPS)
    def test_a_crash_after_any_step_recovers_on_rerun(
        self, tmp_path: Path, crash_after: str
    ) -> None:
        part, data = self._part(tmp_path)

        def crash(step: str) -> None:
            if step == crash_after:
                raise KeyboardInterrupt(step)

        with pytest.raises(KeyboardInterrupt):
            compress_part(tmp_path, part, on_step=crash)
        # Never neither: the plain part, or the verified compressed one.
        names = _names(tmp_path)
        assert part.name in names or f"{part.name}.zst" in names

        compress_part(tmp_path, part)

        assert _names(tmp_path) == [f"audit-{DAY}.1.log", f"{part.name}.zst"]
        assert _zst_bytes(tmp_path / f"{part.name}.zst") == data

    def test_both_forms_equal_deletes_the_plain_one(self, tmp_path: Path) -> None:
        part, data = self._part(tmp_path)
        compressed = tmp_path / f"{part.name}.zst"
        compressed.write_bytes(zstd.compress(data))
        steps: list[str] = []
        result = compress_part(tmp_path, part, on_step=steps.append)
        assert steps == ["deleted"]
        assert result is not None and result.bytes_in == len(data)
        assert not part.exists()
        assert _zst_bytes(compressed) == data

    def test_both_forms_different_is_refused_and_both_are_kept(
        self, tmp_path: Path
    ) -> None:
        # The .zst name appears only after verification, so a differing pair
        # is a numbering collision: either file may be the only copy.
        part, data = self._part(tmp_path)
        compressed = tmp_path / f"{part.name}.zst"
        other = zstd.compress(b"another part\n")
        compressed.write_bytes(other)
        with pytest.raises(ArchiveError, match="differ"):
            compress_part(tmp_path, part)
        assert part.read_bytes() == data
        assert compressed.read_bytes() == other

    def test_an_unreadable_compressed_form_is_refused_and_both_are_kept(
        self, tmp_path: Path
    ) -> None:
        part, data = self._part(tmp_path)
        compressed = tmp_path / f"{part.name}.zst"
        broken = zstd.compress(data)[:20]
        compressed.write_bytes(broken)
        with pytest.raises(ArchiveError, match="unreadable"):
            compress_part(tmp_path, part)
        assert part.read_bytes() == data
        assert compressed.read_bytes() == broken

    def test_a_torn_temp_file_is_redone(self, tmp_path: Path) -> None:
        part, data = self._part(tmp_path)
        (tmp_path / f"{part.name}.zst.part").write_bytes(b"garbage")
        compress_part(tmp_path, part)
        assert _names(tmp_path) == [f"audit-{DAY}.1.log", f"{part.name}.zst"]
        assert _zst_bytes(tmp_path / f"{part.name}.zst") == data

    def test_failed_verification_keeps_the_part_and_drops_the_temp_file(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import edumatcher.audit.archive as mod

        part, data = self._part(tmp_path)
        monkeypatch.setattr(mod, "_digest_archive", lambda _p: ("bad", 0))
        with pytest.raises(ArchiveError, match="verification"):
            compress_part(tmp_path, part)
        assert _names(tmp_path) == [f"audit-{DAY}.{n}.log" for n in (1, 2)]
        assert part.read_bytes() == data

    def test_a_write_error_keeps_the_part_and_drops_the_temp_file(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        part, _ = self._part(tmp_path)

        def no_space(_fd: int) -> None:
            raise OSError(28, "No space left on device")

        monkeypatch.setattr("edumatcher.audit.archive.os.fsync", no_space)
        with pytest.raises(OSError):
            compress_part(tmp_path, part)
        assert _names(tmp_path) == [f"audit-{DAY}.{n}.log" for n in (1, 2)]

    def test_low_free_space_refuses_and_keeps_the_part(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        part, _ = self._part(tmp_path)
        monkeypatch.setattr(shutil, "disk_usage", lambda _p: _Usage(100, 100, 1))
        with pytest.raises(ArchiveError, match="free space"):
            compress_part(tmp_path, part)
        assert _names(tmp_path) == [f"audit-{DAY}.{n}.log" for n in (1, 2)]

    def test_the_live_trail_reads_the_same_lines_after(self, tmp_path: Path) -> None:
        _make_parts(tmp_path / "audit")
        log = tmp_path / "audit.log"
        log.write_text(_line(999, TODAY))
        before = [e.to_dict() for e in iter_entries(discover_log_files(log))]
        for n in (1, 3):
            compress_part(
                tmp_path / "audit", tmp_path / "audit" / f"audit-{DAY}.{n}.log"
            )
        after = [e.to_dict() for e in iter_entries(discover_log_files(log))]
        for row in before + after:
            row.pop("file")
        assert after == before


def _compress_all(audit_dir: Path, numbers: tuple[int, ...], day: str = DAY) -> None:
    for n in numbers:
        compress_part(audit_dir, audit_dir / f"audit-{day}.{n}.log")


def _entry(audit_dir: Path, day: str = DAY) -> dict[str, Any]:
    from edumatcher.audit.manifest import read_entries

    return [e for e in read_entries(audit_dir) if e.get("day") == day][-1]


class TestArchiveDayFromCompressedParts:
    """PC3: the day archive is built from plain and compressed parts alike."""

    def _four(self, audit_dir: Path) -> bytes:
        return _make_parts(audit_dir, parts=4)

    def test_the_archive_and_manifest_entry_equal_the_all_plain_days(
        self, tmp_path: Path
    ) -> None:
        plain, mixed = tmp_path / "plain", tmp_path / "mixed"
        whole = self._four(plain)
        assert self._four(mixed) == whole
        _compress_all(mixed, (1, 2, 4))
        a = archive_day(plain, DAY, today=TODAY)
        b = archive_day(mixed, DAY, today=TODAY)
        assert a is not None and b is not None
        assert (b.parts, b.bytes_in) == (a.parts, a.bytes_in) == (4, len(whole))
        assert _archive_bytes(mixed) == _archive_bytes(plain) == whole
        assert _entry(mixed) == _entry(plain)
        assert _names(mixed) == [f"audit-{DAY}.log.zst"]

    def test_a_day_of_compressed_parts_only_is_pending_and_archived(
        self, tmp_path: Path
    ) -> None:
        # §5 G3: skipping it would hide its lines behind no archive at all.
        whole = _make_parts(tmp_path)
        _compress_all(tmp_path, (1, 2, 3))
        assert pending_days(tmp_path, TODAY) == [DAY]
        archive_day(tmp_path, DAY, today=TODAY)
        assert _names(tmp_path) == [f"audit-{DAY}.log.zst"]
        assert _archive_bytes(tmp_path) == whole
        assert pending_days(tmp_path, TODAY) == []

    def test_both_forms_of_one_part_are_archived_once_and_both_deleted(
        self, tmp_path: Path
    ) -> None:
        whole = _make_parts(tmp_path)
        part = tmp_path / f"audit-{DAY}.2.log"
        (tmp_path / f"{part.name}.zst").write_bytes(zstd.compress(part.read_bytes()))
        result = archive_day(tmp_path, DAY, today=TODAY)
        assert result is not None and result.parts == 3
        assert _archive_bytes(tmp_path) == whole
        assert _names(tmp_path) == [f"audit-{DAY}.log.zst"]

    def test_a_temp_file_left_by_a_crashed_compress_goes_with_its_part(
        self, tmp_path: Path
    ) -> None:
        whole = _make_parts(tmp_path)
        (tmp_path / f"audit-{DAY}.2.log.zst.part").write_bytes(b"torn")
        archive_day(tmp_path, DAY, today=TODAY)
        assert _archive_bytes(tmp_path) == whole
        assert _names(tmp_path) == [f"audit-{DAY}.log.zst"]

    @pytest.mark.parametrize("crash_after", STEPS)
    def test_a_crash_after_any_step_recovers_on_rerun(
        self, tmp_path: Path, crash_after: str
    ) -> None:
        whole = _make_parts(tmp_path)
        _compress_all(tmp_path, (1, 3))

        def crash(step: str) -> None:
            if step == crash_after:
                raise KeyboardInterrupt(step)

        with pytest.raises(KeyboardInterrupt):
            archive_day(tmp_path, DAY, today=TODAY, on_step=crash)
        archive_day(tmp_path, DAY, today=TODAY)
        assert _names(tmp_path) == [f"audit-{DAY}.log.zst"]
        assert _archive_bytes(tmp_path) == whole

    def test_a_crash_midway_through_deleting_compressed_parts_loses_nothing(
        self, tmp_path: Path
    ) -> None:
        whole = _make_parts(tmp_path)
        _compress_all(tmp_path, (1, 2, 3))

        def crash(step: str) -> None:
            if step == "recorded":
                raise KeyboardInterrupt

        with pytest.raises(KeyboardInterrupt):
            archive_day(tmp_path, DAY, today=TODAY, on_step=crash)
        (tmp_path / f"audit-{DAY}.1.log.zst").unlink()  # the first one went

        result = archive_day(tmp_path, DAY, today=TODAY)
        assert result is not None and result.parts == 2
        assert _names(tmp_path) == [f"audit-{DAY}.log.zst"]
        assert _archive_bytes(tmp_path) == whole

    def test_compressed_parts_after_the_archive_are_appended_to_it(
        self, tmp_path: Path
    ) -> None:
        whole = _make_parts(tmp_path)
        archive_day(tmp_path, DAY, today=TODAY)
        late = _line(7).encode()
        (tmp_path / f"audit-{DAY}.1.log").write_bytes(late)  # the day reopened
        _compress_all(tmp_path, (1,))

        archive_day(tmp_path, DAY, today=TODAY)

        assert _names(tmp_path) == [f"audit-{DAY}.log.zst"]
        assert _archive_bytes(tmp_path) == whole + late

    def test_free_space_counts_compressed_parts_at_their_size_on_disk(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Compressed input becomes about the same compressed output: the
        # need is its size on disk, plus a quarter of the plain parts.
        _make_parts(tmp_path)
        _compress_all(tmp_path, (1, 2))
        plain = (tmp_path / f"audit-{DAY}.3.log").stat().st_size
        packed = sum(
            (tmp_path / f"audit-{DAY}.{n}.log.zst").stat().st_size for n in (1, 2)
        )
        need = int(plain * 0.25) + packed
        monkeypatch.setattr(shutil, "disk_usage", lambda _p: _Usage(10**9, 0, need - 1))
        with pytest.raises(ArchiveError, match=f"{need} needed"):
            archive_day(tmp_path, DAY, today=TODAY)
        assert len(_names(tmp_path)) == 3
        monkeypatch.setattr(shutil, "disk_usage", lambda _p: _Usage(10**9, 0, need))
        assert archive_day(tmp_path, DAY, today=TODAY) is not None

    @pytest.mark.parametrize("damage", ["truncated", "garbage"])
    def test_an_unreadable_compressed_part_is_refused_and_every_part_kept(
        self, tmp_path: Path, damage: str
    ) -> None:
        _make_parts(tmp_path)
        _compress_all(tmp_path, (2,))
        bad = tmp_path / f"audit-{DAY}.2.log.zst"
        data = bad.read_bytes()
        bad.write_bytes(data[:20] if damage == "truncated" else b"x" * len(data))
        with pytest.raises(ArchiveError, match=f"{bad.name}.*unreadable"):
            archive_day(tmp_path, DAY, today=TODAY)
        assert len(_names(tmp_path)) == 3

    def test_retention_never_takes_a_compressed_part_for_an_archive(
        self, tmp_path: Path
    ) -> None:
        _make_parts(tmp_path)
        _compress_all(tmp_path, (1, 2, 3))
        assert apply_retention(tmp_path, keep_days=0, today="2030-01-01") == []
        assert len(_names(tmp_path)) == 3


class TestLockAndSelection:
    def test_a_held_lock_is_reported_as_busy(self, tmp_path: Path) -> None:
        with archive_lock(tmp_path):
            with pytest.raises(ArchiveBusy):
                with archive_lock(tmp_path):
                    pass
        with archive_lock(tmp_path):  # released again
            pass

    def test_pending_days_are_closed_days_with_parts_oldest_first(
        self, tmp_path: Path
    ) -> None:
        _make_parts(tmp_path, "2026-10-23", 1)
        _make_parts(tmp_path, "2026-10-22", 2)
        _make_parts(tmp_path, TODAY, 1)
        (tmp_path / "audit-2026-10-21.log.zst").write_bytes(b"")
        assert pending_days(tmp_path, TODAY) == ["2026-10-22", "2026-10-23"]

    def test_retention_removes_old_archives_only(self, tmp_path: Path) -> None:
        for d in ("2026-10-01", "2026-10-20", "2026-10-24"):
            (tmp_path / f"audit-{d}.log.zst").write_bytes(b"")
        (tmp_path / "audit-2026-10-01.1.log").write_text("part\n")
        removed = apply_retention(tmp_path, 7, TODAY)
        assert [p.name for p in removed] == ["audit-2026-10-01.log.zst"]
        assert _names(tmp_path) == [
            "audit-2026-10-01.1.log",
            "audit-2026-10-20.log.zst",
            "audit-2026-10-24.log.zst",
        ]


class TestCli:
    def _run(self, monkeypatch: pytest.MonkeyPatch, root: Path, *argv: str) -> int:
        monkeypatch.setattr(
            "sys.argv", ["pm-audit-cli", "--log-file", str(root / "audit.log"), *argv]
        )
        monkeypatch.setattr("edumatcher.audit.cli.today_in", lambda _tz: TODAY)
        with pytest.raises(SystemExit) as exc:
            cli_main()
        return int(exc.value.code or 0)

    def test_archive_date_replaces_the_parts_with_one_verified_zst(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        whole = _make_parts(tmp_path / "audit")
        assert self._run(monkeypatch, tmp_path, "archive", "--date", DAY) == 0
        assert _archive_bytes(tmp_path / "audit") == whole
        assert _names(tmp_path / "audit") == [f"audit-{DAY}.log.zst"]
        assert f"{DAY}: 3 part(s)" in capsys.readouterr().out

    def test_pending_archives_every_closed_day_and_applies_retention(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        audit = tmp_path / "audit"
        _make_parts(audit, "2026-10-22", 1)
        _make_parts(audit, TODAY, 1)
        (audit / "audit-2026-09-01.log.zst").write_bytes(b"")
        code = self._run(
            monkeypatch, tmp_path, "archive", "--pending", "--keep-days", "30"
        )
        assert code == 0
        assert _names(audit) == [
            "audit-2026-10-22.log.zst",
            f"audit-{TODAY}.1.log.zst",
        ]

    def test_today_is_refused_with_a_non_zero_exit(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        _make_parts(tmp_path / "audit", TODAY, 1)
        assert self._run(monkeypatch, tmp_path, "archive", "--date", TODAY) == 1
        assert "not closed yet" in capsys.readouterr().err
        # --date only merges a day; it does not compress parts on the side.
        assert _names(tmp_path / "audit") == [f"audit-{TODAY}.1.log"]

    def test_a_day_the_active_log_still_holds_is_not_archived(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """pm-audit was down at midnight: audit.log is still DAY's last part."""
        _make_parts(tmp_path / "audit")
        (tmp_path / "audit.log").write_text(_line(999))
        assert self._run(monkeypatch, tmp_path, "archive", "--pending") == 0
        assert self._run(monkeypatch, tmp_path, "archive", "--date", DAY) == 1
        assert "not closed yet" in capsys.readouterr().err
        # Not merged, but its closed parts are compressed one by one.
        assert _names(tmp_path / "audit") == [
            f"audit-{DAY}.{n}.log.zst" for n in (1, 2, 3)
        ]

    def test_a_marked_active_log_is_dated_by_its_stamp_not_its_mtime(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """audit.log begun by a started recorder (header + marker) still holds
        DAY although its mtime is TODAY (WP-AUD01, C2)."""
        _make_parts(tmp_path / "audit")
        log = tmp_path / "audit.log"
        log.write_text(
            f"{header_line()}\n{RECORDER_START_PREFIX}pm-audit=1 started=x\n"
            + _line(999)
        )
        assert self._run(monkeypatch, tmp_path, "archive", "--date", DAY) == 1
        assert "not closed yet" in capsys.readouterr().err

    def test_an_os_error_on_one_day_does_not_stop_the_next(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        audit = tmp_path / "audit"
        _make_parts(audit, "2026-10-22", 1)
        _make_parts(audit, "2026-10-23", 1)
        real = archive_day

        def flaky(audit_dir: Path, day: str, **kw: Any) -> ArchiveResult | None:
            if day == "2026-10-22":
                raise PermissionError(13, "Permission denied")
            return real(audit_dir, day, **kw)

        monkeypatch.setattr("edumatcher.audit.cli.archive_day", flaky)
        assert self._run(monkeypatch, tmp_path, "archive", "--pending") == 1
        assert _names(audit) == ["audit-2026-10-22.1.log", "audit-2026-10-23.log.zst"]

    def test_a_second_run_while_locked_exits_cleanly(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        _make_parts(tmp_path / "audit")
        _make_parts(tmp_path / "audit", TODAY, 1)
        with archive_lock(tmp_path / "audit"):
            code = self._run(monkeypatch, tmp_path, "archive", "--pending")
        assert code == 0
        assert ARCHIVE_BUSY_LINE in capsys.readouterr().out
        # Nothing done: today's part is not compressed either.
        assert len(_names(tmp_path / "audit")) == 4
        assert (tmp_path / "audit" / f"audit-{TODAY}.1.log").exists()

    def test_pending_compresses_open_day_parts_and_merges_closed_days_directly(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        audit = tmp_path / "audit"
        closed = _make_parts(audit, DAY, 2)
        today = _make_parts(audit, TODAY, 2)
        compressed: list[str] = []
        real = compress_part

        def spy(audit_dir: Path, part: Path, **kw: Any) -> Any:
            compressed.append(part.name)
            return real(audit_dir, part, **kw)

        monkeypatch.setattr("edumatcher.audit.cli.compress_part", spy)
        assert self._run(monkeypatch, tmp_path, "archive", "--pending") == 0
        # A closed day's plain parts go straight into its archive: compressing
        # them first would compress the same bytes twice.
        assert compressed == [f"audit-{TODAY}.1.log", f"audit-{TODAY}.2.log"]
        assert _names(audit) == [
            f"audit-{DAY}.log.zst",
            f"audit-{TODAY}.1.log.zst",
            f"audit-{TODAY}.2.log.zst",
        ]
        assert _archive_bytes(audit) == closed
        assert (
            b"".join(_zst_bytes(audit / f"audit-{TODAY}.{n}.log.zst") for n in (1, 2))
            == today
        )
        out = capsys.readouterr().out.splitlines()
        assert out[0].startswith(f"audit-{TODAY}.1.log: ")
        assert out[0].endswith(":1)")
        assert out[2].startswith(f"{DAY}: 2 part(s)")

    def test_a_part_line_is_not_read_as_a_day_archive(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        # pm-audit counts the lines parse_ratio accepts as day archives
        # (audit.archives, audit.archive_ratio); a part is not one.
        from edumatcher.audit.archive import parse_ratio

        _make_parts(tmp_path / "audit", TODAY, 1)
        assert self._run(monkeypatch, tmp_path, "archive", "--pending") == 0
        (line,) = capsys.readouterr().out.splitlines()
        assert parse_ratio(line) is None

    def test_a_failing_part_is_an_error_and_the_others_go_on(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        audit = tmp_path / "audit"
        _make_parts(audit, DAY, 1)
        _make_parts(audit, TODAY, 3)
        real = compress_part

        def flaky(audit_dir: Path, part: Path, **kw: Any) -> Any:
            if part.name == f"audit-{TODAY}.2.log":
                raise ArchiveError("verification of it failed")
            return real(audit_dir, part, **kw)

        monkeypatch.setattr("edumatcher.audit.cli.compress_part", flaky)
        assert self._run(monkeypatch, tmp_path, "archive", "--pending") == 1
        assert f"[ERROR] audit-{TODAY}.2.log: verification" in capsys.readouterr().err
        assert _names(audit) == [
            f"audit-{DAY}.log.zst",
            f"audit-{TODAY}.1.log.zst",
            f"audit-{TODAY}.2.log",
            f"audit-{TODAY}.3.log.zst",
        ]

    def test_the_level_applies_to_parts_too(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _make_parts(tmp_path / "audit", TODAY, 1)
        levels: list[int] = []
        real = compress_part

        def spy(audit_dir: Path, part: Path, *, level: int) -> Any:
            levels.append(level)
            return real(audit_dir, part, level=level)

        monkeypatch.setattr("edumatcher.audit.cli.compress_part", spy)
        args = ("archive", "--pending", "--level", "3")
        assert self._run(monkeypatch, tmp_path, *args) == 0
        assert levels == [3]

    def test_needs_date_or_pending(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        assert self._run(monkeypatch, tmp_path, "archive") == 2

    def test_a_bad_level_is_refused(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        assert (
            self._run(monkeypatch, tmp_path, "archive", "--pending", "--level", "99")
            == 2
        )
