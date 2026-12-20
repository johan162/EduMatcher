"""The audit trail, read as the engine published it, line by line and fast.

pm-audit has one SUB socket on the engine's PUB socket, so the files, oldest
first, hold every engine message in publish order -- including the inbound
commands, which the engine republishes before acting on them. A line is::

    [ts] [topic] [seq=N eseq=N msg=ULID cause=ULID chain=ULID] {json}

Lines are split by hand, not by ``edumatcher.audit.query.parse_line``: a run
holds ~15 M lines, most of them book snapshots a reader may skip unparsed.
Shared by the re-run (``edumatcher.audit.replay.rerun``) and the simulation
forensics checks.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any, NamedTuple

from edumatcher.audit.query import discover_log_files, open_log_file
from edumatcher.audit.writer import RECORDER_START_PREFIX
from edumatcher.models.generated.system import TOPIC_STARTUP


class Unavailable(Exception):
    """The audit cannot answer what was asked of it (it is empty, does not
    begin at an engine start, or the engine ran on a YAML file)."""


def iso_ns(ts: str) -> int:
    """Nanoseconds since the epoch of an ISO timestamp ("Z" or an offset)."""
    moment = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    return int(moment.timestamp()) * 1_000_000_000 + moment.microsecond * 1000


_CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
#: Crockford's base-32 digits as int()'s, so a ULID's time decodes in C: a
#: forensics pass decodes one per audit line (~22 M in a soak).
_TO_INT32 = str.maketrans(_CROCKFORD, "0123456789abcdefghijklmnopqrstuv")
_ULID = re.compile(f"[{_CROCKFORD}]{{26}}")


def ulid_ns(ulid: str) -> int:
    """Creation time of a ULID (its first 10 characters: milliseconds)."""
    return int(ulid[:10].translate(_TO_INT32), 32) * 1_000_000


#: The engine's first message on every start (it carries the run's config).
STARTUP = TOPIC_STARTUP
#: The topic ``lines(..., marks=True)`` gives a recorder-start marker (no
#: engine message has it: topics never begin with "#").
RECORDER_START = "#recorder-start"


class Line(NamedTuple):
    topic: str
    chain: str
    #: The JSON payload, not yet parsed.
    body: str
    #: When pm-audit wrote the line (ISO, millisecond precision).
    ts: str
    #: The engine's per-topic sequence (None on a line without one).
    seq: int | None = None
    #: The engine's socket-wide sequence (None on a line without one).
    eseq: int | None = None
    #: The envelope's message id, a ULID minted by its publisher ("" on a
    #: line without one). For a command the engine republished, the minting
    #: gateway's (when it forwarded it), not the engine's.
    msg: str = ""


#: How far a message id's time may lie from its line's write time and still
#: be taken as when it was published: pm-audit writes ~1 s later at worst
#: (wp22), a command can be minted ~1 s before the engine starts (§19.4).
#: Further off, the id is not a publisher's clock (a hand-made id in a test,
#: or a gateway host's skewed clock) and the write time stands.
_ORIGIN_SLACK_NS = 60 * 1_000_000_000


def origin_ns(ln: Line) -> int:
    """When *ln*'s message was published: its ULID's time, else the line's
    write time. pm-audit writes up to ~1 s later (X82)."""
    written = iso_ns(ln.ts)
    if _ULID.fullmatch(ln.msg) is None:
        return written
    minted = ulid_ns(ln.msg)
    return minted if abs(written - minted) <= _ORIGIN_SLACK_NS else written


def audit_files(data_dir: Path) -> list[Path]:
    """The run's audit files, oldest first (empty when there is none): the
    daily archives, then the live trail. ``discover_log_files`` leaves the
    archives out, but a run that crossed midnight starts in one."""
    archives = sorted((data_dir / "audit").glob("audit-????-??-??.log.zst"))
    return archives + discover_log_files(data_dir / "audit.log")


def lines(
    files: list[Path], topics: tuple[str, ...] | None = None, *, marks: bool = False
) -> Iterator[Line]:
    """The audit's lines; with *topics*, only those whose topic starts with
    one of them (skipped lines are not split further). Not for a reader that
    tells where a message chain ends by the next line, whatever its topic.
    With *marks*, a recorder-start marker comes as a line whose topic is
    ``RECORDER_START`` and whose body is the marker.

    The last line of the last file is not read when it has no newline yet:
    pm-audit is still writing it, and half a line is not a message. A meta
    section whose sequence does not parse raises :class:`Unavailable` naming
    the line, as :func:`body` does for a payload."""
    last = len(files) - 1
    for index, path in enumerate(files):
        for raw in open_log_file(path):
            if index == last and not raw.endswith("\n"):
                return
            if not raw.startswith("["):
                if marks and raw.startswith(RECORDER_START_PREFIX):
                    yield Line(RECORDER_START, "", raw.rstrip("\n"), "")
                continue
            a = raw.find("] [", 1)
            b = raw.find("] [", a + 3)
            c = raw.find("] ", b + 3)
            if a < 0 or b < 0 or c < 0:
                continue
            if topics is not None and not raw.startswith(topics, a + 3):
                continue
            meta = raw[b + 3 : c]
            at = meta.rfind("chain=")
            chain = meta[at + 6 :] if at >= 0 else ""
            m = meta.find("msg=")
            msg = ""
            if m >= 0:
                end = meta.find(" ", m)
                msg = meta[m + 4 : end if end > 0 else None]
            seq = eseq = None
            if meta.startswith("seq="):
                end = meta.find(" ")
                try:
                    seq = int(meta[4 : end if end > 0 else None])
                    if meta.startswith("eseq=", end + 1):
                        stop = meta.find(" ", end + 1)
                        eseq = int(meta[end + 6 : stop if stop > 0 else None])
                except ValueError:
                    raise Unavailable(
                        f"the line at {raw[1:a]} ({raw[a + 3 : b]}) has a "
                        f"sequence that does not parse: [{meta}]"
                    ) from None
            yield Line(raw[a + 3 : b], chain, raw[c + 2 :], raw[1:a], seq, eseq, msg)


def body(ln: Line) -> dict[str, Any]:
    """*ln*'s JSON payload; :class:`Unavailable`, naming the line, when it
    does not parse (a truncated or corrupted line inside the trail)."""
    try:
        payload: dict[str, Any] = json.loads(ln.body)
    except json.JSONDecodeError as exc:
        raise Unavailable(
            f"the line at {ln.ts} ({ln.topic}) does not parse: {exc}"
        ) from None
    return payload


def startup_message(files: list[Path]) -> dict[str, object]:
    """The payload of the engine's first message, ``system.startup``: the
    audit describes its own run (config, engine version, run sequence)."""
    for ln in lines(files):
        if ln.topic != STARTUP:
            raise Unavailable(
                f"the audit does not begin with the engine's start ({STARTUP}); "
                f"first line: {ln.topic}"
            )
        return body(ln)
    raise Unavailable("the audit is empty")


def run_config_text(files: list[Path]) -> str:
    """The compiled config artifact the run's engine announced in
    ``system.startup``."""
    text = startup_message(files).get("config")
    if not text:
        raise Unavailable(
            f"{STARTUP} carries no config (the engine ran on a YAML file)"
        )
    return str(text)
