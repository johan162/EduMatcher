"""Checkpoint a recorder's WAL database from a thread of its own (WP-REL17).

SQLite's auto-checkpoint runs inside the writer's COMMIT. For pm-stats and
pm-clearing that is the thread that receives the engine's feed, and a
checkpoint copies the WAL into the database and syncs both files. It grows
with the tables (random order ids put each insert on a page of its own) and
with a copy-on-write filesystem: in the rel14 soak it held the receive loops
for up to a second at the opens, and every message queued behind it aged
(Release workplan §9).

``start`` turns the writer's auto-checkpoint off and runs PASSIVE checkpoints
from a second connection, which never block the writer. The WAL starts over
only when the writer begins a transaction while every frame is already
copied, and a writer that commits all the time is nearly always inside one
when a pass ends: one pass a second let the WAL of a 200 000-row burst grow
to 2.3 GB. So while frames remain, the next pass follows at once; its tail is
small, it ends between two commits, and the writer resets the WAL. Measured
on a 7.5 M-row stats.db at 3 500 rows a second, against the auto-checkpoint:
commit p99 19 ms, max 36 ms (310 and 993 ms); the WAL at most 72 MB.

An idle checkpointer passes every ``IDLE_INTERVAL_SEC``. An opening burst
writes about 14 000 frames a second, and with 1 s between idle passes its
first second piled up before the first pass: the WAL peaked at 180 MB on a
copy of the rel17 stats.db, 58 MB at 0.2 s, at the same commit latency
(Release workplan §12.1). An idle pass costs nothing measurable.

``journal_size_limit`` cuts the `-wal` file back when the WAL starts over;
without it the file kept its largest burst's size until the database closed.
That size is all a soak saw of the WAL, so ``take_frames_max`` gives the most
frames a pass found, for the recorders' ``*.wal_frames_max`` gauge (WP-REL25).

A WAL past ``restart_frames`` (a writer that never pauses) gets a RESTART
checkpoint, which waits for the writer like the auto-checkpoint did.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
from pathlib import Path

log = logging.getLogger(__name__)

#: Seconds between passes while the WAL holds fewer than ``CATCH_UP_FRAMES``.
IDLE_INTERVAL_SEC = 0.2
#: Frames left in the WAL after a pass at which the next pass follows at
#: once rather than after the interval: 4 000 frames are about 16 MB.
CATCH_UP_FRAMES = 4000
#: Frames at which a pass is followed by a RESTART checkpoint: about 800 MB,
#: five times what pm-stats' auto-checkpoint let the WAL reach.
RESTART_FRAMES = 200_000
#: Bytes the `-wal` file is cut back to when the WAL starts over. Without a
#: limit the file keeps the size of its largest burst until the database
#: closes (257 MB for pm-stats in the rel21 soak, Release workplan §14).
#: 16 000 frames: above what a pass leaves at the opens, so a busy day does
#: not grow the file again after every reset.
JOURNAL_SIZE_LIMIT = 64 * 1024 * 1024
#: Pause between catch-up passes, so a thread that cannot catch up does not
#: spin.
_CATCH_UP_PAUSE_SEC = 0.005
#: How long ``stop`` waits for a pass in progress; a RESTART can wait for the
#: writer for its busy timeout.
_BUSY_TIMEOUT_MS = 5000
_STOP_TIMEOUT_SEC = 10.0


class WalCheckpointer:
    """PASSIVE checkpoints of one database, on a thread named
    ``<name>-checkpoint``. ``failures`` and ``restarts`` count since start;
    ``take_frames_max`` gives the most frames a pass found since it was last
    called."""

    def __init__(
        self,
        db_path: Path,
        *,
        name: str,
        interval_sec: float = IDLE_INTERVAL_SEC,
        catch_up_frames: int = CATCH_UP_FRAMES,
        restart_frames: int = RESTART_FRAMES,
        journal_size_limit: int = JOURNAL_SIZE_LIMIT,
    ) -> None:
        self._db_path = db_path
        self._name = name
        self._interval = interval_sec
        self._catch_up_frames = catch_up_frames
        self._restart_frames = restart_frames
        self._journal_size_limit = journal_size_limit
        self._frames_max = 0
        self._stop = threading.Event()
        self._conn: sqlite3.Connection | None = None
        self._thread: threading.Thread | None = None
        self.failures = 0
        self.restarts = 0

    def start(self, writer: sqlite3.Connection) -> None:
        """Take the checkpoints over from ``writer`` and start the thread."""
        writer.execute("PRAGMA wal_autocheckpoint = 0")
        # The writer is the connection that starts the WAL over, and cuts
        # the file back then.
        writer.execute(f"PRAGMA journal_size_limit = {self._journal_size_limit}")
        conn = sqlite3.connect(
            str(self._db_path), isolation_level=None, check_same_thread=False
        )
        conn.execute(f"PRAGMA busy_timeout = {_BUSY_TIMEOUT_MS}")
        self._conn = conn
        self._thread = threading.Thread(
            target=self._run, name=f"{self._name}-checkpoint", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        """End the thread and close its connection, before the writer closes:
        the last connection to close checkpoints what is left."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(_STOP_TIMEOUT_SEC)
            self._thread = None
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def run_once(self) -> int:
        """One pass; returns the frames the WAL held. ``fetchall`` ends the
        statement: one left open holds a read lock, and the WAL never
        starts over."""
        assert self._conn is not None
        _busy, frames, _done = self._conn.execute(
            "PRAGMA wal_checkpoint(PASSIVE)"
        ).fetchall()[0]
        if frames > self._frames_max:
            self._frames_max = frames
        if frames >= self._restart_frames:
            self._conn.execute("PRAGMA wal_checkpoint(RESTART)").fetchall()
            self.restarts += 1
        return int(frames)

    def take_frames_max(self) -> int:
        """The most frames one pass found since the previous call, then 0:
        what the WAL held at its peak, which the file's size does not show."""
        peak, self._frames_max = self._frames_max, 0
        return int(peak)

    def _run(self) -> None:
        wait = self._interval
        failing = False
        while not self._stop.wait(wait):
            try:
                frames = self.run_once()
            except sqlite3.Error as exc:
                self.failures += 1
                if not failing:
                    log.error(
                        "WAL checkpoint of %s failed, retrying: %s",
                        self._db_path,
                        exc,
                    )
                failing = True
                wait = self._interval
                continue
            if failing:
                log.info("WAL checkpoint of %s works again", self._db_path)
                failing = False
            wait = (
                self._interval
                if frames < self._catch_up_frames
                else _CATCH_UP_PAUSE_SEC
            )
