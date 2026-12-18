"""Daily zstd archives of the audit trail (docs-design/EduMatcher-Zstd-Audit.md §3.3).

``archive_day`` turns the closed parts of one day, plain ``audit-D.N.log`` or
compressed ``audit-D.N.log.zst``, into one verified ``audit-D.log.zst``.  Every step is crash-safe: a crash leaves the
parts (before the rename) or the archive plus the parts (between the rename
and the delete), never neither, and a re-run finishes the job.  Parts found
beside an archive that are not its tail (the day was reopened after it was
archived) are appended to it, so no archived line is ever dropped.

``compress_part`` turns one closed part into ``audit-D.N.log.zst`` as soon as
it closes (docs-design/EduMatcher-Audit-Part-Compression.md §2.2), with the
same guarantees: a crash leaves the plain part, or both forms with equal
content, or the compressed one alone, and a re-run finishes the job.
"""

from __future__ import annotations

import fcntl
import hashlib
import os
import re
import shutil
from collections.abc import Callable, Generator, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta, tzinfo
from pathlib import Path
from typing import BinaryIO, cast

from compression import zstd

from edumatcher.audit.manifest import record_day, record_retired

DEFAULT_LEVEL = 9
#: Free space required next to the parts, as a share of the plain parts' size.
#: zstd on this JSON is ~13:1 (docs-design §Insights, Z3); this leaves a wide margin.
#: Compressed input (a compressed part, an existing archive) becomes about as
#: much compressed output, so it counts at its full size on disk.
MIN_FREE_SHARE = 0.25
_CHUNK = 1 << 20
_PART_RE = re.compile(r"^audit-(\d{4}-\d{2}-\d{2})\.(\d+)\.log$")
#: A part in either form: plain, or compressed by ``compress_part``.
_ANY_PART_RE = re.compile(r"^audit-(\d{4}-\d{2}-\d{2})\.(\d+)\.log(\.zst)?$")
_ARCHIVE_RE = re.compile(r"^audit-(\d{4}-\d{2}-\d{2})\.log\.zst$")
_LOCK_NAME = ".archive.lock"


class ArchiveError(RuntimeError):
    """An archive could not be made; the day's parts are left untouched."""


class ArchiveBusy(ArchiveError):
    """Another archive run holds the lock."""


#: What ``pm-audit-cli archive`` prints when another run holds the lock;
#: pm-audit reads it from its child to ask again later.
ARCHIVE_BUSY_LINE = "[archive] another archive run holds the lock; nothing done"


@dataclass(frozen=True)
class ArchiveResult:
    day: str
    parts: int
    bytes_in: int
    bytes_out: int

    @property
    def ratio(self) -> float:
        return self.bytes_in / self.bytes_out if self.bytes_out else 0.0


_RESULT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}: .*\((\d+(?:\.\d+)?):1\)$")


def format_result(result: ArchiveResult, human: tuple[str, str]) -> str:
    """The one line ``pm-audit-cli archive`` prints per archived day.

    ``human`` is the formatted (input, output) size.  ``parse_ratio`` reads the
    line back, which is how pm-audit learns the ratio from its child process.
    """
    return (
        f"{result.day}: {result.parts} part(s), {human[0]} -> {human[1]} "
        f"({result.ratio:.1f}:1)"
    )


def format_part_result(result: PartResult, human: tuple[str, str]) -> str:
    """The one line ``pm-audit-cli archive`` prints per compressed part.

    It starts with the part's file name, not a bare date, so ``parse_ratio``
    (day archives only) does not read it.
    """
    return f"{result.name}: {human[0]} -> {human[1]} ({result.ratio:.1f}:1)"


_PART_RESULT_RE = re.compile(
    r"^audit-\d{4}-\d{2}-\d{2}\.\d+\.log: .*\(\d+(?:\.\d+)?:1\)$"
)


def is_part_result(line: str) -> bool:
    """Whether ``line`` is a ``format_part_result`` line (a compressed part);
    pm-audit counts them apart from the day archives ``parse_ratio`` reads."""
    return _PART_RESULT_RE.match(line.strip()) is not None


def parse_ratio(line: str) -> float | None:
    """The ratio on a ``format_result`` line, or None for any other line."""
    m = _RESULT_RE.match(line.strip())
    return float(m.group(1)) if m else None


def session_timezone() -> tzinfo:
    """The engine config's ``locale.session_timezone`` (as pm-stats reads it)."""
    from edumatcher.config_artifact import load_compiled_config
    from edumatcher.engine.config_loader import DEFAULT_SESSION_TIMEZONE
    from edumatcher.stats.trading_day import resolve_timezone

    compiled = load_compiled_config()
    name = (
        DEFAULT_SESSION_TIMEZONE
        if compiled is None
        else compiled.engine.locale.session_timezone
    )
    tz = resolve_timezone(name)
    if tz is None:
        raise ValueError(
            f"engine config locale.session_timezone: unknown timezone {name!r}"
        )
    return tz


def today_in(tz: tzinfo) -> str:
    return datetime.now(tz).date().isoformat()


@dataclass(frozen=True)
class PartResult:
    """One part compressed by ``compress_part``."""

    #: The plain part's name (``audit-D.N.log``).
    name: str
    bytes_in: int
    bytes_out: int

    @property
    def ratio(self) -> float:
        return self.bytes_in / self.bytes_out if self.bytes_out else 0.0


def _parts_of(audit_dir: Path, day: str) -> list[Path]:
    """``day``'s parts in number order, one per number: the plain form when
    both exist (the compressed one may be a crash's leftover)."""
    found: dict[int, Path] = {}
    for p in audit_dir.glob(f"audit-{day}.*.log*"):
        if m := _ANY_PART_RE.match(p.name):
            n = int(m.group(2))
            if n not in found or not m.group(3):
                found[n] = p
    return [found[n] for n in sorted(found)]


def _open_source(path: Path) -> BinaryIO:
    """A part, or an existing archive's decompressed content."""
    if path.suffix == ".zst":
        return cast(BinaryIO, zstd.ZstdFile(path, "rb"))
    return path.open("rb")


def _chunks(sources: list[Path], skip: int = 0) -> Iterator[bytes]:
    """The sources read as one stream, without its first ``skip`` bytes.

    A compressed source that does not decompress (truncated, damaged) raises
    :class:`ArchiveError` naming it; nothing is deleted on that path.
    """
    for source in sources:
        try:
            with _open_source(source) as fh:
                while chunk := fh.read(_CHUNK):
                    if skip >= len(chunk):
                        skip -= len(chunk)
                        continue
                    yield chunk[skip:]
                    skip = 0
        except (zstd.ZstdError, EOFError) as exc:
            raise ArchiveError(
                f"{source.name} is unreadable ({exc}); it is left for an operator"
            ) from exc


def _digest(sources: list[Path], skip: int = 0) -> tuple[str, int, int]:
    """SHA-256, line count and byte count of the sources read as one stream."""
    sha = hashlib.sha256()
    lines = size = 0
    for chunk in _chunks(sources, skip):
        sha.update(chunk)
        lines += chunk.count(b"\n")
        size += len(chunk)
    return sha.hexdigest(), lines, size


def _digest_archive(archive: Path) -> tuple[str, int]:
    """SHA-256 and line count of a zstd file's content (any file name)."""
    sha = hashlib.sha256()
    lines = 0
    with zstd.ZstdFile(archive, "rb") as fh:
        while chunk := fh.read(_CHUNK):
            sha.update(chunk)
            lines += chunk.count(b"\n")
    return sha.hexdigest(), lines


def _archive_ends_with(archive: Path, parts_size: int, parts_sha: str) -> bool:
    """True when the archive's content ends with the parts' bytes.

    That is a crash during the parts' deletion: the archive was verified
    against every part before any was deleted, so what is left is its tail.
    """
    total = _digest([archive])[2]
    if total < parts_size:
        return False
    return _digest([archive], skip=total - parts_size)[0] == parts_sha


def archive_content_size(archive: Path) -> int | None:
    """Uncompressed size from the frame header, or None if it does not say."""
    with archive.open("rb") as fh:
        head = fh.read(18)
    try:
        return zstd.get_frame_info(head).decompressed_size
    except zstd.ZstdError:
        return None


def _fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


@contextmanager
def archive_lock(audit_dir: Path) -> Generator[None, None, None]:
    """Exclusive lock so the automatic and a manual run never overlap."""
    audit_dir.mkdir(parents=True, exist_ok=True)
    with (audit_dir / _LOCK_NAME).open("a") as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ArchiveBusy("another archive run holds the lock") from exc
        yield


def archive_day(
    audit_dir: Path,
    day: str,
    *,
    today: str,
    level: int = DEFAULT_LEVEL,
    on_step: Callable[[str], None] = lambda _step: None,
) -> ArchiveResult | None:
    """Archive ``day``'s parts; None when there is nothing left to do.

    ``today`` is the first day not yet closed: days before it are archivable.
    ``on_step`` is called after each step ("compressed", "verified",
    "renamed", "recorded", "deleted"); tests raise from it to simulate a
    crash there.
    The caller holds ``archive_lock``.
    """
    if day >= today:
        raise ArchiveError(f"{day} is not closed yet: only days before {today} are")
    parts = _parts_of(audit_dir, day)
    archive = audit_dir / f"audit-{day}.log.zst"
    tmp = archive.with_name(archive.name + ".part")
    tmp.unlink(missing_ok=True)
    if not parts:
        return None

    # An archive is never deleted here: once renamed into place it holds
    # verified lines that may exist nowhere else.
    sources = parts
    if archive.exists():
        parts_sha, _, parts_size = _digest(parts)
        if _archive_ends_with(archive, parts_size, parts_sha):
            # A crash while deleting the parts: finish the deletion, and the
            # manifest entry if the crash came before it.
            record_day(audit_dir, day, *_digest([archive]))
            _delete(parts)
            on_step("deleted")
            return ArchiveResult(day, len(parts), parts_size, archive.stat().st_size)
        # Parts written after the day was archived: the new archive is the
        # old one's content followed by them.
        sources = [archive, *parts]

    sha, lines, size = _digest(sources)

    need = int(
        sum(
            p.stat().st_size * (1 if p.suffix == ".zst" else MIN_FREE_SHARE)
            for p in sources
        )
    )
    free = shutil.disk_usage(audit_dir).free
    if free < need:
        raise ArchiveError(
            f"not enough free space for {day}: {free} bytes free, {need} needed"
        )

    # The pledged size puts the uncompressed size in the frame header, so
    # `archive_content_size` can report the ratio without decompressing.
    compressor = zstd.ZstdCompressor(level=level)
    compressor.set_pledged_input_size(size)
    try:
        with tmp.open("wb") as raw:
            for chunk in _chunks(sources):
                raw.write(compressor.compress(chunk))
            raw.write(compressor.flush(zstd.ZstdCompressor.FLUSH_FRAME))
            raw.flush()
            os.fsync(raw.fileno())
        on_step("compressed")
        if _digest_archive(tmp) != (sha, lines):
            raise ArchiveError(f"verification of the archive for {day} failed")
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    on_step("verified")

    out = tmp.stat().st_size
    os.replace(tmp, archive)
    _fsync_dir(audit_dir)
    on_step("renamed")

    record_day(audit_dir, day, sha, lines, size)
    on_step("recorded")

    _delete(parts)
    on_step("deleted")
    return ArchiveResult(day, len(parts), size, out)


def compress_part(
    audit_dir: Path,
    part: Path,
    *,
    level: int = DEFAULT_LEVEL,
    on_step: Callable[[str], None] = lambda _step: None,
) -> PartResult | None:
    """Compress the closed plain part ``part`` to ``<part>.zst``; None when
    there is nothing left to do (the plain part is gone).

    The plain part is deleted only once its compressed form is renamed into
    place and its content matches, never on trust. ``on_step`` is called after
    each step ("compressed", "verified", "renamed", "deleted"); tests raise
    from it to simulate a crash there. The caller holds ``archive_lock``.
    """
    if not _PART_RE.match(part.name):
        raise ArchiveError(f"{part.name} is not a plain part")
    compressed = part.with_name(part.name + ".zst")
    tmp = compressed.with_name(compressed.name + ".part")
    tmp.unlink(missing_ok=True)
    if not part.exists():
        return None

    if compressed.exists():
        # A crash between the rename and the delete leaves equal content.
        # The .zst name appears only after verification, so anything else is
        # a numbering collision, and either file may be the only copy.
        sha, lines, size = _digest([part])
        try:
            same = _digest_archive(compressed) == (sha, lines)
        except (zstd.ZstdError, EOFError) as exc:
            raise ArchiveError(
                f"{compressed.name} is unreadable ({exc}); it and {part.name} "
                "are left for an operator"
            ) from exc
        if not same:
            raise ArchiveError(
                f"{compressed.name} and {part.name} differ; both are left for "
                "an operator"
            )
        out = compressed.stat().st_size
        part.unlink()
        on_step("deleted")
        return PartResult(part.name, size, out)

    size = part.stat().st_size
    free = shutil.disk_usage(audit_dir).free
    if free < size * MIN_FREE_SHARE:
        raise ArchiveError(
            f"not enough free space for {part.name}: {free} bytes free, "
            f"{int(size * MIN_FREE_SHARE)} needed"
        )

    # One read: hashed while compressed. A closed part never grows, so its
    # size is the pledged size (the frame header's content size).
    sha_in = hashlib.sha256()
    lines = 0
    compressor = zstd.ZstdCompressor(level=level)
    compressor.set_pledged_input_size(size)
    try:
        with tmp.open("wb") as raw:
            for chunk in _chunks([part]):
                sha_in.update(chunk)
                lines += chunk.count(b"\n")
                raw.write(compressor.compress(chunk))
            raw.write(compressor.flush(zstd.ZstdCompressor.FLUSH_FRAME))
            raw.flush()
            os.fsync(raw.fileno())
        on_step("compressed")
        if _digest_archive(tmp) != (sha_in.hexdigest(), lines):
            raise ArchiveError(f"verification of {compressed.name} failed")
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    on_step("verified")

    out = tmp.stat().st_size
    os.replace(tmp, compressed)
    _fsync_dir(audit_dir)
    on_step("renamed")

    part.unlink()
    on_step("deleted")
    return PartResult(part.name, size, out)


def _delete(parts: list[Path]) -> None:
    """Delete every form of each part, the plain one last: a crash midway
    leaves a part whole or gone, and the plain form is what readers take."""
    for part in parts:
        plain = part.with_suffix("") if part.suffix == ".zst" else part
        compressed = plain.with_name(plain.name + ".zst")
        for path in (
            compressed.with_name(compressed.name + ".part"),
            compressed,
            plain,
        ):
            path.unlink(missing_ok=True)


def pending_days(audit_dir: Path, today: str) -> list[str]:
    """Days before ``today`` that still have parts (plain or compressed),
    oldest first."""
    days = {
        m.group(1)
        for p in audit_dir.glob("audit-*.log*")
        if (m := _ANY_PART_RE.match(p.name))
    }
    return sorted(d for d in days if d < today)


def open_parts(audit_dir: Path, closed_before: str) -> list[Path]:
    """Plain parts of the days from ``closed_before`` on, by day and number:
    the parts ``archive --pending`` compresses one by one. A closed day's
    plain parts are left to ``archive_day``, which reads them directly."""
    found = sorted(
        (m.group(1), int(m.group(2)), p)
        for p in audit_dir.glob("audit-*.log")
        if (m := _PART_RE.match(p.name)) and m.group(1) >= closed_before
    )
    return [p for _, _, p in found]


def apply_retention(audit_dir: Path, keep_days: int, today: str) -> list[Path]:
    """Delete archives older than ``keep_days`` days; never touches parts."""
    cutoff = (date.fromisoformat(today) - timedelta(days=keep_days)).isoformat()
    removed: list[Path] = []
    for p in sorted(audit_dir.glob("audit-*.log.zst")):
        if (m := _ARCHIVE_RE.match(p.name)) and m.group(1) < cutoff:
            record_retired(audit_dir, m.group(1))
            p.unlink()
            removed.append(p)
    return removed
