"""The baseline store (design §4.3, AG26).

A baseline is drawn only from **earlier** eligible windows: this scan's own
windows before the one tested, and windows that completed scans of other
snapshots recorded here, ending no later than the tested window starts.
A sample from the future is never used (:func:`require_earlier`).

Samples are keyed by detector id and version and profile id and version
(they define the windows and the measure) and by the detector's key, so
one key's baseline is never pooled with another's. The store is
derivative state (``baselines.db`` in the audit-GUI store), never evidence.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from edumatcher.audit.service.detectors.contract import Baseline

FILE = "baselines.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS samples (
    detector TEXT NOT NULL,
    detector_version TEXT NOT NULL,
    profile TEXT NOT NULL,
    profile_version TEXT NOT NULL,
    key TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    start_ns INTEGER NOT NULL,
    end_ns INTEGER NOT NULL,
    value REAL NOT NULL,
    PRIMARY KEY (detector, detector_version, profile, profile_version, key, snapshot_id, start_ns)
);
CREATE INDEX IF NOT EXISTS samples_by_end ON samples
    (detector, detector_version, profile, profile_version, key, end_ns);
"""


class FutureBaseline(ValueError):
    """A baseline sample ends after the window it would be compared with."""


@dataclass(frozen=True)
class Ident:
    detector: str
    detector_version: str
    profile: str
    profile_version: str


def require_earlier(baseline: Baseline, start: int) -> None:
    """Refuse *baseline* for a window starting at *start* if any of its
    samples ends after it."""
    late = [e for e in baseline.ends if e > start]
    if late:
        raise FutureBaseline(f"{len(late)} baseline sample(s) end after the window starts ({start})")  # fmt: skip


class BaselineStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        with closing(sqlite3.connect(path)) as conn:
            conn.executescript(_SCHEMA)

    def earlier(self, ident: Ident, key: str, before: int, exclude: str) -> list[tuple[int, float, str]]:  # fmt: skip
        """(end, value, snapshot) of *key*'s samples ending by *before*,
        from snapshots other than *exclude*, oldest first."""
        with closing(sqlite3.connect(self.path)) as conn:
            rows = conn.execute(
                "SELECT end_ns, value, snapshot_id FROM samples WHERE detector = ? AND detector_version = ? "  # fmt: skip
                "AND profile = ? AND profile_version = ? AND key = ? AND end_ns <= ? AND snapshot_id != ? "  # fmt: skip
                "ORDER BY end_ns, snapshot_id",
                (ident.detector, ident.detector_version, ident.profile, ident.profile_version, key, before, exclude),  # fmt: skip
            ).fetchall()
        return [(int(e), float(v), str(s)) for e, v, s in rows]

    def add(self, ident: Ident, snapshot_id: str, samples: Iterable[tuple[str, int, int, float]]) -> None:  # fmt: skip
        """Record a completed scan's measured windows ``(key, start, end,
        value)`` for *snapshot_id*, replacing an earlier scan's."""
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.executemany(
                "INSERT OR REPLACE INTO samples VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [(ident.detector, ident.detector_version, ident.profile, ident.profile_version, k, snapshot_id, s, e, v) for k, s, e, v in samples],  # fmt: skip
            )
