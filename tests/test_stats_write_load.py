"""pm-stats write load: only the indexes a reader uses, and a larger page cache.

Every ``order_events`` row is written into each of the table's indexes, and
that table takes most of the engine feed. Replaying a real 300-trader opening
burst on a 3.25 GB stats.db, dropping the two indexes no reader uses
(symbol, ts) and (event_type, ts), together with a 64 MB page cache, raised
the drain from 7.6k to 11.7k messages a second and cut CPU by 36 % and bytes
written by 24 %. These tests pin that schema and those pragmas, and check
that every order_events reader still runs from an index.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from edumatcher.stats.main import IncompatibleDatabaseError, _open_db
from edumatcher.stats.query import query_order_events, query_order_lifecycle


def test_order_events_has_only_the_indexes_readers_use(tmp_path: Path) -> None:
    conn = _open_db(tmp_path / "stats.db")
    try:
        names = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index' "
                "AND tbl_name = 'order_events' AND sql IS NOT NULL"
            )
        }
    finally:
        conn.close()
    assert names == {"idx_oe_order_id", "idx_oe_gateway_ts"}


def test_a_version_12_file_with_the_old_indexes_is_refused(tmp_path: Path) -> None:
    """Dropping indexes is a schema change: version 13 refuses a v12 file."""
    path = tmp_path / "stats.db"
    _open_db(path).close()
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA user_version = 12")
    conn.close()
    with pytest.raises(IncompatibleDatabaseError, match="schema version 12"):
        _open_db(path)


def test_writer_connection_uses_a_64mb_page_cache_and_memory_temp(
    tmp_path: Path,
) -> None:
    conn = _open_db(tmp_path / "stats.db")
    try:
        assert conn.execute("PRAGMA cache_size").fetchone()[0] == -65536
        assert conn.execute("PRAGMA temp_store").fetchone()[0] == 2  # MEMORY
    finally:
        conn.close()


def test_order_events_readers_never_scan_the_table(tmp_path: Path) -> None:
    """Each order_events query a reader sends is answered from an index."""
    conn = _open_db(tmp_path / "stats.db")
    conn.row_factory = sqlite3.Row
    sent: list[str] = []
    conn.set_trace_callback(sent.append)
    try:
        query_order_events(
            conn,
            gateway_id="GW1",
            symbol="AAPL",
            event_type="FILL",
            date_value="2026-12-05",
            from_ts=None,
            to_ts=None,
            limit=10,
            tz=ZoneInfo("UTC"),
            after=None,
        )
        query_order_events(
            conn,
            gateway_id="GW1",
            symbol=None,
            event_type=None,
            date_value=None,
            from_ts="2026-12-05T00:00:00",
            to_ts="2026-12-06T00:00:00",
            limit=10,
            tz=ZoneInfo("UTC"),
            after=None,
        )
        query_order_lifecycle(conn, gateway_id="GW1", order_id="abc")
        conn.set_trace_callback(None)
        selects = [s for s in sent if "FROM order_events" in s]
        assert len(selects) == 3
        for sql in selects:
            plan = " | ".join(r[3] for r in conn.execute("EXPLAIN QUERY PLAN " + sql))
            assert "USING INDEX" in plan, (sql, plan)
            assert "SCAN order_events" not in plan, (sql, plan)
    finally:
        conn.close()
