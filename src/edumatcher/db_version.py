"""The format version of a SQLite file, in ``PRAGMA user_version``.

``clearing.db``, ``eod.db`` and ``metrics.db`` use it. Release 1.0.0 wrote
them without a version, so a file that has tables and no version is version 1.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path


def claim_version(
    conn: sqlite3.Connection, version: int, error: type[Exception]
) -> None:
    """Give the file its version, or raise *error* if it has another one.

    Call it before anything else is written, so a refused file stays as it was.
    When a format changes, the step that brings the previous minor release's
    file up to date goes before this check.
    """
    found = int(conn.execute("PRAGMA user_version").fetchone()[0])
    if found == version:
        return
    has_tables = conn.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()
    if found == 0 and (version == 1 or has_tables is None):
        conn.execute(f"PRAGMA user_version = {version}")
        return
    path = Path(conn.execute("PRAGMA database_list").fetchone()[2])
    raise error(
        f"{path} has format version {found or 1}, but this build needs {version}. "
        "A later release may have written it: use that release, or restore a backup"
    )
