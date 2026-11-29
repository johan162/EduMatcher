"""Simulator context of a snapshot (workplan AG16, design §6).

The simulator's history, ``market_sim_news.db`` beside the trail (its news
events and its true-value jumps), is context, not audit evidence: pm-audit
never recorded it, and its times are on the simulator's clock. When a
snapshot is pinned it is copied (SQLite's backup, from a read-only
connection: the live file is never written) and hashed by its rows, and
every read goes to the copy.

Clock offset (decision D5): the simulator and the engine stamp on their own
clocks, and the offset between them can only be measured from records both
observed. pm-market-sim stores its own receipt time of every engine
``session.state`` it hears, by message id (``engine_observations``, AG30);
the trail holds the same messages on pm-audit's receipt clock. The offset is
the median of the pairs' differences, its uncertainty half their spread
plus the trail's millisecond stamp (:func:`measure_offset`). Without a
matched pair (an older database, or one from another run) the offset is not
measured, and every analysis that needs the two clocks aligned
(pre-publication flow) is disabled: an unknown offset exceeds any window.
No engine-clock time is claimed for a news event then.

The reads reuse the news history's own queries
(:mod:`edumatcher.market_sim.news_history`).
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from edumatcher.market_sim.news_history import (
    NEWS_HISTORY_DB,
    engine_observations,
    open_news_readonly,
    query_news,
    read_value_jumps,
)

#: The database's name beside the trail (pm-market-sim's own default).
SOURCE = NEWS_HISTORY_DB.name
#: The pinned copy, in the snapshot's directory.
PINNED = "sim_context.db"
#: Every headline: query_news pages, and a snapshot's are bounded by its day.
_ALL = 1_000_000
NO_CO_OBSERVED_EVENTS = "NO_CO_OBSERVED_EVENTS"
CLOCK_OFFSET_UNKNOWN = "CLOCK_OFFSET_UNKNOWN"


@dataclass(frozen=True)
class ClockOffset:
    """The simulator clock minus the engine's, when it can be measured."""

    measured: bool
    offset_ns: int | None
    uncertainty_ns: int | None
    reason: str | None
    detail: str


UNMEASURED = ClockOffset(
    measured=False,
    offset_ns=None,
    uncertainty_ns=None,
    reason=NO_CO_OBSERVED_EVENTS,
    detail="no record is observed on both the simulator's and the engine's clock "
    "(the simulator's database holds no observation of a message in this trail)",
)

#: The trail's receipt stamps are to the millisecond.
_STAMP_NS = 1_000_000


def measure_offset(pairs: list[tuple[int, int]]) -> ClockOffset:
    """The offset from (simulator receipt, trail receipt) pairs of the same
    engine messages: their median difference, and half their spread plus the
    trail's stamp resolution as the uncertainty."""
    if not pairs:
        return UNMEASURED
    diffs = sorted(sim - trail for sim, trail in pairs)
    mid = len(diffs) // 2
    median = diffs[mid] if len(diffs) % 2 else (diffs[mid - 1] + diffs[mid]) // 2
    uncertainty = (diffs[-1] - diffs[0]) // 2 + _STAMP_NS
    detail = f"from {len(pairs)} session.state message(s) both pm-market-sim and pm-audit received"  # fmt: skip
    return ClockOffset(True, median, uncertainty, None, detail)


def observations(work: Path) -> dict[str, int]:
    """msg_id -> simulator receipt of the pinned copy's observations."""
    copy = work / PINNED
    if not copy.is_file():
        return {}
    with closing(open_news_readonly(copy)) as conn:
        return {m: ts for m, _, ts in engine_observations(conn)}


@dataclass(frozen=True)
class SimContextPin:
    source: str
    sha256: str
    news_events: int
    value_jumps: int
    #: The simulator-clock extent of what it holds; None when it is empty.
    first_ns: int | None
    last_ns: int | None
    offset: ClockOffset
    clock: str = "simulator"
    #: Context, never audit evidence.
    evidence: bool = False


def _read(
    conn: sqlite3.Connection,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    news, _ = query_news(conn, limit=_ALL)
    return news, read_value_jumps(conn)


def attach(root: Path, work: Path) -> SimContextPin | None:
    """Pin ``root/market_sim_news.db`` into *work*; None when there is none."""
    source = root / SOURCE
    if not source.is_file():
        return None
    copy = work / PINNED
    with closing(open_news_readonly(source)) as src, closing(sqlite3.connect(copy)) as dst:  # fmt: skip
        src.backup(dst)
    with closing(open_news_readonly(copy)) as conn:
        news, jumps = _read(conn)
    content = json.dumps(
        [sorted(news, key=lambda e: (e["ts_ns"], e["id"])), jumps], sort_keys=True
    )
    times = [e["ts_ns"] for e in news] + [j["ts_ns"] for j in jumps]
    return SimContextPin(
        source=SOURCE,
        sha256=hashlib.sha256(content.encode()).hexdigest(),
        news_events=len(news),
        value_jumps=len(jumps),
        first_ns=min(times) if times else None,
        last_ns=max(times) if times else None,
        offset=UNMEASURED,
    )


def pre_publication(pin: SimContextPin, window_ns: int) -> dict[str, Any]:
    """Whether flow before a publication can be told from flow after it: only
    when the offset is measured and, with its uncertainty, inside *window_ns*."""
    o = pin.offset
    if not o.measured or o.offset_ns is None or o.uncertainty_ns is None:
        return {"available": False, "reason": CLOCK_OFFSET_UNKNOWN}
    if abs(o.offset_ns) + o.uncertainty_ns > window_ns:
        return {"available": False, "reason": "CLOCK_OFFSET_EXCEEDS_WINDOW"}
    return {"available": True, "reason": None}


def engine_time(pin: SimContextPin, ts_ns: int) -> int | None:
    """*ts_ns* on the engine's clock; None while the offset is unmeasured."""
    o = pin.offset
    return ts_ns - o.offset_ns if o.measured and o.offset_ns is not None else None


def news(
    directory: Path, symbol: str | None, start: int | None, end: int | None
) -> list[dict[str, Any]]:
    """The pinned headlines, oldest first: those naming *symbol* (and the
    market-wide ones), in [*start*, *end*) on the simulator's clock."""
    with closing(open_news_readonly(directory / PINNED)) as conn:
        rows, _ = query_news(
            conn,
            limit=_ALL,
            from_ns=start,
            to_ns=None if end is None else end - 1,
            targets=frozenset({symbol}) if symbol else None,
        )
    return sorted(rows, key=lambda e: (e["ts_ns"], e["id"]))


def value_jumps(
    directory: Path, symbol: str | None, start: int | None, end: int | None
) -> list[dict[str, Any]]:
    """The pinned true-value jumps of *symbol* (or all) in [*start*, *end*)."""
    with closing(open_news_readonly(directory / PINNED)) as conn:
        jumps = read_value_jumps(conn)
    return [
        j
        for j in jumps
        if (symbol is None or j["symbol"] == symbol)
        and (start is None or j["ts_ns"] >= start)
        and (end is None or j["ts_ns"] < end)
    ]


__all__ = [
    "CLOCK_OFFSET_UNKNOWN",
    "NO_CO_OBSERVED_EVENTS",
    "PINNED",
    "SOURCE",
    "UNMEASURED",
    "ClockOffset",
    "SimContextPin",
    "attach",
    "engine_time",
    "news",
    "pre_publication",
    "value_jumps",
]
