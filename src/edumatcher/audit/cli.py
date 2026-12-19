"""pm-audit-cli — read-only query tool for EduMatcher audit logs.

Reads the audit files written by ``pm-audit`` directly from disk.
No ZeroMQ connection is made; the tool works even when ``pm-audit`` is not
running as long as the log files exist. The one exception is ``health``,
which pings pm-audit's health REP socket to confirm it is alive.

Usage::

    pm-audit-cli [global-options] COMMAND [command-options]

Global options
--------------
  --log-file PATH     Primary audit log file (default: data/audit.log)
  --log-dir  PATH     Directory holding audit/ (default: log file parent)
  --format   FORMAT   Output format: table (default), json, or csv
  --no-header         Suppress the header row of table and csv output
  --use-index PATH    Answer ``events`` from this SQLite index (never used unasked)

Commands
--------
  events      Search log entries by topic, gateway, symbol, time range
  orders      Find order lifecycle events for specific order IDs
  trades      Find trade executions with filters
  topics      List topics present in logs with event counts
  gateways    List gateways and summarise their activity
  timeline    Show raw chronological event stream
  stats       Show summary statistics about log files
  index       Build or update the optional SQLite index
  health      Check the pm-audit process (and, with --extended, its log file)
  archive     Compress closed parts (one .zst each) and closed days (one .zst per day)
  verify      Check the archived days against the evidence manifest

``events`` and ``timeline`` accept ``-f``/``--follow``: like ``tail -f``, they
print the newest ``--limit`` matching entries, then each new one as it is
appended, polling every ``--interval`` seconds (default 1.0) until
interrupted with Ctrl-C.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from compression import zstd
from datetime import datetime
from pathlib import Path
from typing import Any, TypedDict

from edumatcher.cli_pipe import pipe_safe
from edumatcher.audit.archive import (
    ARCHIVE_BUSY_LINE,
    DEFAULT_LEVEL,
    ArchiveBusy,
    ArchiveError,
    apply_retention,
    archive_content_size,
    archive_day,
    archive_lock,
    compress_part,
    format_part_result,
    format_result,
    open_parts,
    pending_days,
    session_timezone,
    today_in,
)
from edumatcher.audit.manifest import head_hash, read_entries, verify
from edumatcher.audit.formatters import render, render_stats
from edumatcher.audit.writer import file_day
from edumatcher.audit.indexer import (
    build_index,
    indexed_through,
    open_readonly_index,
    query_index_events,
)
from edumatcher.audit.query import (
    AuditEntry,
    event_row,
    parse_line,
    discover_day_files,
    discover_log_files,
    is_explicit_file,
    parse_ts,
    query_events,
    query_gateways,
    query_orders,
    query_stats,
    query_timeline,
    query_topics,
    query_trades,
    validate_date,
    validate_iso_ts,
)
from edumatcher.config import AUDIT_HEALTH_ADDR, AUDIT_LOG_FILE
from edumatcher.healthcheck import (
    PING_TIMEOUT_MS,
    find_process_pids,
    format_bytes,
    ping_health_endpoint,
    read_last_line,
    run_with_timeout,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_FORMATS = ("table", "json", "csv")
_DEFAULT_INDEX_NAME = "audit_index.db"
#: Most rows one --follow poll prints; the rest come with the next poll.
_FOLLOW_BATCH = 10_000

# The log-file check reads the tail of audit.log and opens it for append; both
# are normally instant, but on a stalled or network-mounted volume either can
# block -- opt-in via --extended rather than in every health call, and bounded
# so a check that never returns cannot hang the CLI indefinitely.
_EXTENDED_HEALTH_TIMEOUT_SEC = 15.0


class _HealthProcessReport(TypedDict):
    healthy: bool
    pids: list[int]
    detail: str


class _HealthLogFileStats(TypedDict):
    size_bytes: int
    #: Plain closed parts not yet archived.
    parts: int
    parts_bytes: int
    #: Closed parts compressed one by one (``audit-D.N.log.zst``).
    compressed_parts: int
    compressed_parts_bytes: int
    archives: int
    archives_bytes: int
    #: Uncompressed size of the archives, None when one does not record it.
    archives_content_bytes: int | None
    total_size_bytes: int
    last_entry_ts: str | None


class _HealthLogFileReport(TypedDict):
    healthy: bool
    path: str
    detail: str
    checked: bool
    stats: _HealthLogFileStats | None


class _HealthZmqReport(TypedDict):
    healthy: bool
    detail: str


class _HealthReport(TypedDict):
    healthy: bool
    process: _HealthProcessReport
    log_file: _HealthLogFileReport
    zmq: _HealthZmqReport


# ---------------------------------------------------------------------------
# Column definitions
# ---------------------------------------------------------------------------

_EVENTS_COLS = ["timestamp", "topic", "gateway", "symbol", "order_id", "summary"]
_ORDERS_COLS = [
    "timestamp",
    "order_id",
    "event",
    "gateway",
    "symbol",
    "side",
    "qty",
    "price",
    "status",
    "reason",
]
_TRADES_COLS = [
    "timestamp",
    "trade_id",
    "symbol",
    "price",
    "quantity",
    "buy_gateway",
    "sell_gateway",
    "aggressor",
]
_TOPICS_COLS = ["topic", "count", "first_seen", "last_seen"]
_GATEWAYS_COLS = [
    "gateway_id",
    "events",
    "orders",
    "fills",
    "trades",
    "first_seen",
    "last_seen",
]
_TIMELINE_COLS = ["timestamp", "topic", "gateway", "symbol", "payload"]

# ---------------------------------------------------------------------------
# Argument parser
# ---------------------------------------------------------------------------


#: The commands whose ``--date`` selects a trading day's files.
_DATE_COMMANDS = frozenset({"events", "orders", "trades", "topics", "gateways"})
DATE_HELP = (
    "Read this trading day (session timezone): its archive, or its parts "
    "before it is archived"
)


FROM_HELP = (
    "Start of the time range, inclusive: ISO-8601, or a bare date "
    "(its midnight). Times without an offset, and bare dates, are UTC"
)
TO_HELP = (
    "End of the time range, inclusive: ISO-8601, or a bare date "
    "(the end of that day). Times without an offset, and bare dates, are UTC"
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pm-audit-cli",
        description=(
            "Query EduMatcher audit logs without shell pipelines.\n"
            "Reads the files written by pm-audit directly from disk."
        ),
        formatter_class=argparse.RawTextHelpFormatter,
    )

    from edumatcher.cli_version import add_version_argument

    add_version_argument(parser, "pm-audit-cli")

    parser.add_argument(
        "--log-file",
        default=str(AUDIT_LOG_FILE),
        metavar="PATH",
        help=(
            f"Primary audit log file (default: {AUDIT_LOG_FILE}).\n"
            "Reads the live trail: unarchived day parts, then this file.\n"
            "An archive or day part named here is read alone."
        ),
    )
    parser.add_argument(
        "--log-dir",
        default=None,
        metavar="PATH",
        help=(
            "Directory holding the audit/ day parts and archives.\n"
            "Defaults to the directory containing --log-file."
        ),
    )
    parser.add_argument(
        "--format",
        default="table",
        choices=_FORMATS,
        help="Output format: table (default), json, or csv",
    )
    parser.add_argument(
        "--no-header",
        action="store_true",
        help="Suppress the header row of table and csv output",
    )
    parser.add_argument(
        "--use-index",
        default=None,
        metavar="PATH",
        help=(
            "Answer `events` from this SQLite index (see `index`).\n"
            "Never used unless given: the index is a snapshot as of its\n"
            "last build, and stderr says how far it reaches.\n"
            "Ignored by other commands, --follow and --date."
        ),
    )

    sub = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    # ------------------------------------------------------------------ events
    ev = sub.add_parser(
        "events",
        help="Search log entries by topic, gateway, symbol, and time range",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    ev.add_argument(
        "--topic", metavar="PREFIX", help="Topic prefix filter (e.g. order.fill)"
    )
    ev.add_argument("--gateway", metavar="GW_ID", help="Filter by gateway ID")
    ev.add_argument("--symbol", metavar="SYMBOL", help="Filter by symbol")
    ev.add_argument("--date", metavar="YYYY-MM-DD", help=DATE_HELP)
    ev.add_argument("--from", dest="from_ts", metavar="ISO_TS", help=FROM_HELP)
    ev.add_argument("--to", dest="to_ts", metavar="ISO_TS", help=TO_HELP)
    ev.add_argument(
        "--limit",
        type=int,
        default=100,
        metavar="N",
        help="Maximum rows (default: 100)",
    )
    ev.add_argument("--reverse", action="store_true", help="Show newest first")
    ev.add_argument(
        "-f",
        "--follow",
        action="store_true",
        help="Watch for new events instead of exiting (Ctrl-C to stop)",
    )
    ev.add_argument(
        "--interval",
        type=float,
        default=1.0,
        metavar="SEC",
        help="Polling interval in seconds for --follow (default: 1.0)",
    )

    # ------------------------------------------------------------------ orders
    od = sub.add_parser(
        "orders",
        help="Find order lifecycle events for specific order IDs or filters",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    od.add_argument(
        "--id",
        dest="order_ids",
        action="append",
        metavar="ORDER_ID",
        help="Order ID to search for (repeatable)",
    )
    od.add_argument("--gateway", metavar="GW_ID", help="Filter by gateway ID")
    od.add_argument("--symbol", metavar="SYMBOL", help="Filter by symbol")
    od.add_argument("--date", metavar="YYYY-MM-DD", help=DATE_HELP)
    od.add_argument("--from", dest="from_ts", metavar="ISO_TS", help=FROM_HELP)
    od.add_argument("--to", dest="to_ts", metavar="ISO_TS", help=TO_HELP)
    od.add_argument(
        "--limit",
        type=int,
        default=100,
        metavar="N",
        help="Maximum rows (default: 100)",
    )

    # ------------------------------------------------------------------ trades
    tr = sub.add_parser(
        "trades",
        help="Find trade executions with filters",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    tr.add_argument("--symbol", metavar="SYMBOL", help="Filter by symbol")
    tr.add_argument(
        "--gateway", metavar="GW_ID", help="Filter by buyer or seller gateway"
    )
    tr.add_argument("--buy-gateway", metavar="GW_ID", help="Filter by buyer gateway")
    tr.add_argument("--sell-gateway", metavar="GW_ID", help="Filter by seller gateway")
    tr.add_argument(
        "--min-price", type=float, metavar="PRICE", help="Minimum trade price"
    )
    tr.add_argument(
        "--max-price", type=float, metavar="PRICE", help="Maximum trade price"
    )
    tr.add_argument("--min-qty", type=int, metavar="QTY", help="Minimum trade quantity")
    tr.add_argument("--date", metavar="YYYY-MM-DD", help=DATE_HELP)
    tr.add_argument("--from", dest="from_ts", metavar="ISO_TS", help=FROM_HELP)
    tr.add_argument("--to", dest="to_ts", metavar="ISO_TS", help=TO_HELP)
    tr.add_argument(
        "--limit",
        type=int,
        default=100,
        metavar="N",
        help="Maximum rows (default: 100)",
    )
    tr.add_argument("--reverse", action="store_true", help="Show newest first")

    # ------------------------------------------------------------------ topics
    tp = sub.add_parser(
        "topics",
        help="List topics present in logs with event counts",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    tp.add_argument("--date", metavar="YYYY-MM-DD", help=DATE_HELP)
    tp.add_argument("--from", dest="from_ts", metavar="ISO_TS", help=FROM_HELP)
    tp.add_argument("--to", dest="to_ts", metavar="ISO_TS", help=TO_HELP)
    tp.add_argument(
        "--prefix", metavar="PREFIX", help="Filter topics by prefix (e.g. order.)"
    )
    tp.add_argument(
        "--sort",
        default="count",
        choices=("count", "alpha"),
        help="Sort by event count (default) or alphabetically",
    )

    # ---------------------------------------------------------------- gateways
    gw = sub.add_parser(
        "gateways",
        help="List gateways and summarise their audit trail activity",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    gw.add_argument("--date", metavar="YYYY-MM-DD", help=DATE_HELP)
    gw.add_argument("--from", dest="from_ts", metavar="ISO_TS", help=FROM_HELP)
    gw.add_argument("--to", dest="to_ts", metavar="ISO_TS", help=TO_HELP)
    gw.add_argument(
        "--min-events",
        type=int,
        metavar="N",
        help="Minimum events to include a gateway",
    )

    # ---------------------------------------------------------------- timeline
    tl = sub.add_parser(
        "timeline",
        help="Show raw chronological event stream for session replay",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    tl.add_argument("--from", dest="from_ts", metavar="ISO_TS", help=FROM_HELP)
    tl.add_argument("--to", dest="to_ts", metavar="ISO_TS", help=TO_HELP)
    tl.add_argument("--topic", metavar="PREFIX", help="Filter by topic prefix")
    tl.add_argument("--gateway", metavar="GW_ID", help="Filter by gateway")
    tl.add_argument("--symbol", metavar="SYMBOL", help="Filter by symbol")
    tl.add_argument(
        "--limit",
        type=int,
        default=500,
        metavar="N",
        help="Maximum events (default: 500)",
    )
    tl.add_argument(
        "-f",
        "--follow",
        action="store_true",
        help="Watch for new events instead of exiting (Ctrl-C to stop)",
    )
    tl.add_argument(
        "--interval",
        type=float,
        default=1.0,
        metavar="SEC",
        help="Polling interval in seconds for --follow (default: 1.0)",
    )

    # ------------------------------------------------------------------- stats
    st = sub.add_parser(
        "stats",
        help="Show summary statistics about audit log files",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    st.add_argument("--verbose", action="store_true", help="Show per-file breakdown")

    # ------------------------------------------------------------------- index
    ix = sub.add_parser(
        "index",
        help="Build or update the optional SQLite index for faster queries",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    ix.add_argument(
        "--output",
        default=None,
        metavar="PATH",
        help=(
            f"SQLite database path (default: {_DEFAULT_INDEX_NAME} beside "
            "--log-file)"
        ),
    )
    ix.add_argument(
        "--days", type=int, default=None, metavar="N", help="Index last N days only"
    )
    ix.add_argument("--from", dest="from_ts", metavar="ISO_TS", help=FROM_HELP)
    ix.add_argument("--to", dest="to_ts", metavar="ISO_TS", help=TO_HELP)
    ix.add_argument(
        "--incremental",
        action="store_true",
        help=(
            "Add only the entries after the last indexed one.\n"
            "Without it the index is built again from scratch."
        ),
    )

    # ----------------------------------------------------------------- archive
    ar = sub.add_parser(
        "archive",
        help=(
            "Compress closed parts (one verified .zst each) and closed days "
            "(one verified .zst archive per day)"
        ),
        formatter_class=argparse.RawTextHelpFormatter,
    )
    which = ar.add_mutually_exclusive_group(required=True)
    which.add_argument(
        "--date", metavar="YYYY-MM-DD", help="Archive this day (must be before today)"
    )
    which.add_argument(
        "--pending",
        action="store_true",
        help=(
            "Compress the open day's closed parts, then archive every closed day\n"
            "(oldest first). A part becomes audit-D.N.log.zst, a day audit-D.log.zst"
        ),
    )
    ar.add_argument(
        "--level",
        type=int,
        default=DEFAULT_LEVEL,
        metavar="N",
        help=f"zstd compression level (default: {DEFAULT_LEVEL})",
    )
    ar.add_argument(
        "--keep-days",
        type=int,
        default=0,
        metavar="N",
        help="Afterwards delete archives older than N days (default: 0 = keep all)",
    )

    # ------------------------------------------------------------------ verify
    vf = sub.add_parser(
        "verify",
        help="Check the archived days against the evidence manifest's hash chain",
    )
    vf.add_argument(
        "--date",
        metavar="YYYY-MM-DD",
        help="Check only this day's archive (the chain is always checked whole)",
    )

    # ------------------------------------------------------------------ health
    health = sub.add_parser(
        "health",
        help="Check the pm-audit process and audit log file health",
    )
    health.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="Print nothing; exit 0 when healthy, 1 otherwise",
    )
    health.add_argument(
        "--extended",
        action="store_true",
        help=(
            "Also check the audit log file is readable, writable and ends in a "
            f"well-formed entry; allowed up to {_EXTENDED_HEALTH_TIMEOUT_SEC:.0f}s"
        ),
    )
    health.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help=(
            "Describe exactly what was checked, plus log file size, day parts, "
            "archives and last entry time when combined with --extended"
        ),
    )

    return parser


# ---------------------------------------------------------------------------
# Argument validation
# ---------------------------------------------------------------------------


def _validate_args(args: argparse.Namespace) -> None:
    """Validate common flags; raises ``ValueError`` on bad input."""
    if hasattr(args, "limit") and args.limit is not None and args.limit <= 0:
        raise ValueError("--limit must be > 0")

    if getattr(args, "date", None) is not None:
        validate_date(str(args.date))

    for attr in ("from_ts", "to_ts"):
        val = getattr(args, attr, None)
        if val is not None:
            validate_iso_ts(str(val))

    if getattr(args, "follow", False):
        interval = getattr(args, "interval", None)
        if interval is not None and interval <= 0:
            raise ValueError("--interval must be > 0")
        if getattr(args, "reverse", False):
            raise ValueError("--follow and --reverse are mutually exclusive")

    if args.command in _DATE_COMMANDS and getattr(args, "date", None):
        if is_explicit_file(Path(args.log_file)):
            raise ValueError("--date cannot be combined with an archive --log-file")
        if getattr(args, "follow", False):
            raise ValueError("--date and --follow are mutually exclusive")

    if args.command == "archive":
        if args.keep_days < 0:
            raise ValueError("--keep-days must be >= 0")
        low, high = zstd.CompressionParameter.compression_level.bounds()
        if not low <= args.level <= high:
            raise ValueError(f"--level must be between {low} and {high}")

    if args.command == "index":
        days = getattr(args, "days", None)
        if days is not None and days <= 0:
            raise ValueError("--days must be > 0")


# ---------------------------------------------------------------------------
# Time range resolution
# ---------------------------------------------------------------------------


def _resolve_time_range(
    args: argparse.Namespace,
) -> tuple[datetime | None, datetime | None]:
    from_dt: datetime | None = None
    to_dt: datetime | None = None

    from_ts = getattr(args, "from_ts", None)
    to_ts = getattr(args, "to_ts", None)

    if from_ts is not None:
        from_dt = parse_ts(str(from_ts))
    if to_ts is not None:
        to_dt = parse_ts(str(to_ts), end_of_day=True)
    return from_dt, to_dt


# ---------------------------------------------------------------------------
# Index path resolution
# ---------------------------------------------------------------------------


def _resolve_index_path(args: argparse.Namespace) -> Path | None:
    """The index ``--use-index`` names, or None: never used unasked."""
    if args.use_index is None:
        return None
    from edumatcher.config import resolve_data_path

    return resolve_data_path(args.use_index)


class IndexUnusable(Exception):
    """``--use-index`` names a file that cannot be read as an index."""


# ---------------------------------------------------------------------------
# Command handlers
# ---------------------------------------------------------------------------


def _handle_events(
    args: argparse.Namespace,
    log_files: list[Path],
    index_path: Path | None,
) -> tuple[list[str], list[dict[str, Any]]]:
    from_dt, to_dt = _resolve_time_range(args)

    # The index only when asked for: it is a snapshot as of its last build
    # (Q1), so the reader is told how far it reaches. --follow and --date
    # read the trail (main() clears index_path for them).
    if index_path is not None:
        try:
            conn = open_readonly_index(index_path)
            try:
                rows = query_index_events(
                    conn,
                    topic_prefix=args.topic,
                    gateway=args.gateway.upper() if args.gateway else None,
                    symbol=args.symbol.upper() if args.symbol else None,
                    from_dt=from_dt,
                    to_dt=to_dt,
                    limit=args.limit,
                    reverse=getattr(args, "reverse", False),
                )
                through = indexed_through(conn)
            finally:
                conn.close()
        except (sqlite3.Error, FileNotFoundError) as exc:
            raise IndexUnusable(f"cannot read the index {index_path}: {exc}") from exc
        print(
            f"[INDEX] {index_path} reaches up to {through or '(nothing indexed)'}",
            file=sys.stderr,
        )
        return _EVENTS_COLS, [
            event_row(AuditEntry(r["timestamp"], r["topic"], json.loads(r["payload"])))
            for r in rows
        ]

    rows = query_events(
        log_files,
        topic=args.topic,
        gateway=args.gateway.upper() if args.gateway else None,
        symbol=args.symbol.upper() if args.symbol else None,
        from_dt=from_dt,
        to_dt=to_dt,
        date_str=args.date,
        limit=args.limit,
        reverse=getattr(args, "reverse", False),
        # --follow starts like tail -f: with the newest rows (Q2).
        tail=args.follow,
    )
    return _EVENTS_COLS, rows


def _handle_orders(
    args: argparse.Namespace,
    log_files: list[Path],
) -> tuple[list[str], list[dict[str, Any]]]:
    from_dt, to_dt = _resolve_time_range(args)
    rows = query_orders(
        log_files,
        order_ids=args.order_ids,
        gateway=args.gateway.upper() if args.gateway else None,
        symbol=args.symbol.upper() if args.symbol else None,
        from_dt=from_dt,
        to_dt=to_dt,
        date_str=args.date,
        limit=args.limit,
    )
    return _ORDERS_COLS, rows


def _handle_trades(
    args: argparse.Namespace,
    log_files: list[Path],
) -> tuple[list[str], list[dict[str, Any]]]:
    from_dt, to_dt = _resolve_time_range(args)
    rows = query_trades(
        log_files,
        symbol=args.symbol.upper() if args.symbol else None,
        gateway=args.gateway.upper() if args.gateway else None,
        buy_gateway=args.buy_gateway.upper() if args.buy_gateway else None,
        sell_gateway=args.sell_gateway.upper() if args.sell_gateway else None,
        min_price=args.min_price,
        max_price=args.max_price,
        min_qty=args.min_qty,
        from_dt=from_dt,
        to_dt=to_dt,
        date_str=args.date,
        limit=args.limit,
        reverse=getattr(args, "reverse", False),
    )
    return _TRADES_COLS, rows


def _handle_topics(
    args: argparse.Namespace,
    log_files: list[Path],
) -> tuple[list[str], list[dict[str, Any]]]:
    from_dt, to_dt = _resolve_time_range(args)
    rows = query_topics(
        log_files,
        prefix=args.prefix,
        from_dt=from_dt,
        to_dt=to_dt,
        date_str=args.date,
        sort_by=args.sort,
    )
    return _TOPICS_COLS, rows


def _handle_gateways(
    args: argparse.Namespace,
    log_files: list[Path],
) -> tuple[list[str], list[dict[str, Any]]]:
    from_dt, to_dt = _resolve_time_range(args)
    rows = query_gateways(
        log_files,
        from_dt=from_dt,
        to_dt=to_dt,
        date_str=args.date,
        min_events=args.min_events,
    )
    return _GATEWAYS_COLS, rows


def _handle_timeline(
    args: argparse.Namespace,
    log_files: list[Path],
) -> tuple[list[str], list[dict[str, Any]]]:
    from_dt, to_dt = _resolve_time_range(args)
    rows = query_timeline(
        log_files,
        topic_prefix=args.topic,
        gateway=args.gateway.upper() if args.gateway else None,
        symbol=args.symbol.upper() if args.symbol else None,
        from_dt=from_dt,
        to_dt=to_dt,
        limit=args.limit,
        tail=args.follow,
    )
    return _TIMELINE_COLS, rows


def _follow_fetch(
    args: argparse.Namespace,
    log_files: list[Path],
    after_ts: str | None,
    after_skip: int,
) -> list[dict[str, Any]]:
    """Fetch the rows after (after_ts, after_skip) from ``log_files``.

    The caller re-discovers ``log_files`` on every poll, so a day close
    between polls (a new day part, the active file replaced) is picked up.
    A poll normally returns a small batch; one that returns the full
    ``_FOLLOW_BATCH`` leaves the rest to the next poll.
    """
    from_dt, to_dt = _resolve_time_range(args)
    if args.command == "events":
        return query_events(
            log_files,
            topic=args.topic,
            gateway=args.gateway.upper() if args.gateway else None,
            symbol=args.symbol.upper() if args.symbol else None,
            from_dt=from_dt,
            to_dt=to_dt,
            limit=_FOLLOW_BATCH,
            after_ts=after_ts,
            after_skip=after_skip,
        )
    return query_timeline(
        log_files,
        topic_prefix=args.topic,
        gateway=args.gateway.upper() if args.gateway else None,
        symbol=args.symbol.upper() if args.symbol else None,
        from_dt=from_dt,
        to_dt=to_dt,
        limit=_FOLLOW_BATCH,
        after_ts=after_ts,
        after_skip=after_skip,
    )


def _trail_end(log_files: list[Path]) -> str | None:
    """Stamp of the newest record in ``log_files``, read from the tail only."""
    for path in reversed(log_files):
        if path.suffix == ".zst" or not path.exists():
            continue
        last = read_last_line(path)
        parsed = parse_line(last) if last is not None else None
        if parsed is not None:
            return parsed[0]
    return None


def _advance(
    after_ts: str | None, after_skip: int, rows: list[dict[str, Any]], end: str | None
) -> tuple[str | None, int]:
    """The resume point after printing ``rows``.

    It moves to the newest of the old point, the last printed row and
    ``end`` (the trail's newest stamp, read before the fetch, so every line
    up to it was scanned), and counts every row printed at that stamp,
    earlier polls included.
    """
    stamps = [str(r["timestamp"]) for r in rows]
    new_ts = max(
        (ts for ts in (after_ts, stamps[-1] if stamps else None, end) if ts),
        default=None,
    )
    if new_ts is None:
        return None, 0
    earlier = after_skip if new_ts == after_ts else 0
    return new_ts, earlier + stamps.count(new_ts)


def _run_follow(
    args: argparse.Namespace,
    log_file: Path,
    log_dir: Path | None,
    columns: list[str],
    initial_rows: list[dict[str, Any]],
    end: str | None,
) -> None:
    """Print *initial_rows*, then poll for and print new rows until Ctrl-C.

    Position is tracked as (timestamp string, count of already-emitted
    matching rows sharing that timestamp) rather than a byte offset, since a
    poll always re-discovers the log file set from scratch to stay correct
    across rotation.  It starts at ``end``, the trail's newest stamp read
    before *initial_rows* were queried, even when nothing matched, so a poll
    scans only what is new.
    """
    render(initial_rows, columns, args.format, no_header=args.no_header)
    after_ts, after_skip = _advance(None, 0, initial_rows, end)

    try:
        while True:
            time.sleep(args.interval)
            log_files = discover_log_files(log_file, log_dir)
            end = _trail_end(log_files)
            new_rows = _follow_fetch(args, log_files, after_ts, after_skip)
            if new_rows:
                render(new_rows, columns, args.format, no_header=True)
            after_ts, after_skip = _advance(after_ts, after_skip, new_rows, end)
    except KeyboardInterrupt:
        pass


def _handle_stats(
    args: argparse.Namespace,
    log_files: list[Path],
) -> None:
    stats = query_stats(log_files, verbose=args.verbose)
    render_stats(stats, verbose=args.verbose)


def _handle_index(
    args: argparse.Namespace,
    log_file: Path,
    log_dir: Path | None,
) -> None:
    output_path = (
        Path(args.output).expanduser()
        if args.output
        else log_file.parent / _DEFAULT_INDEX_NAME
    )

    from_dt, to_dt = _resolve_time_range(args)

    print(f"[INDEX] Building audit index at {output_path} …")
    inserted = build_index(
        output_path,
        log_file,
        log_dir,
        from_dt=from_dt,
        to_dt=to_dt,
        days=args.days,
        incremental=args.incremental,
    )
    print(f"[INDEX] Done — {inserted:,} rows inserted.")


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------


def _find_audit_pids() -> list[int]:
    """Find pm-audit processes without matching this pm-audit-cli process."""
    return find_process_pids("pm-audit")


def _collect_log_stats(
    log_file: Path, log_dir: Path | None, last_entry_ts: str | None
) -> _HealthLogFileStats:
    """Active file, day parts and archives, for --extended --verbose."""
    closed = [p for p in discover_log_files(log_file, log_dir) if p != log_file]
    parts = [p for p in closed if p.suffix != ".zst"]
    compressed = [p for p in closed if p.suffix == ".zst"]
    search_dir = log_dir if log_dir is not None else log_file.parent
    archives = sorted((search_dir / "audit").glob("audit-????-??-??.log.zst"))
    sizes = [archive_content_size(a) for a in archives]
    size = log_file.stat().st_size
    parts_bytes = sum(p.stat().st_size for p in parts)
    compressed_bytes = sum(p.stat().st_size for p in compressed)
    archives_bytes = sum(a.stat().st_size for a in archives)
    return {
        "size_bytes": size,
        "parts": len(parts),
        "parts_bytes": parts_bytes,
        "compressed_parts": len(compressed),
        "compressed_parts_bytes": compressed_bytes,
        "archives": len(archives),
        "archives_bytes": archives_bytes,
        "archives_content_bytes": (
            None if any(s is None for s in sizes) else sum(s or 0 for s in sizes)
        ),
        "total_size_bytes": size + parts_bytes + compressed_bytes + archives_bytes,
        "last_entry_ts": last_entry_ts,
    }


def _check_log_file_health(
    log_file: Path, log_dir: Path | None = None, *, collect_stats: bool = False
) -> tuple[bool, str, _HealthLogFileStats | None]:
    """Check the audit log is readable, writable, and ends in a valid entry."""
    if not log_file.exists():
        return False, f"audit log not found: {log_file}", None
    if not log_file.is_file():
        return False, f"audit log is not a regular file: {log_file}", None
    try:
        last_line = read_last_line(log_file)
        last_ts: str | None = None
        if last_line is not None:
            parsed = parse_line(last_line)
            if parsed is None:
                return False, "last audit log entry is malformed", None
            last_ts = parsed[0]
        # Opening for append and writing nothing proves pm-audit could still
        # write here without touching the trail itself.
        with log_file.open("ab"):
            pass
        stats = (
            _collect_log_stats(log_file, log_dir, last_ts) if collect_stats else None
        )
    except OSError as exc:
        return False, f"audit log read/write check failed: {exc}", None
    return True, "read/write and last-entry checks passed", stats


def _run_extended_log_file_check(
    log_file: Path,
    log_dir: Path | None = None,
    *,
    collect_stats: bool = False,
    timeout_sec: float = _EXTENDED_HEALTH_TIMEOUT_SEC,
) -> tuple[bool, str, _HealthLogFileStats | None]:
    """Run `_check_log_file_health`, bounded by `timeout_sec`."""
    try:
        return run_with_timeout(
            lambda: _check_log_file_health(
                log_file, log_dir, collect_stats=collect_stats
            ),
            timeout_sec,
        )
    except TimeoutError as exc:
        return False, f"log file check {exc}", None


def _check_zmq_health(timeout_ms: int = PING_TIMEOUT_MS) -> tuple[bool, str]:
    """Ping pm-audit's health REP socket and confirm it replies."""
    return ping_health_endpoint(AUDIT_HEALTH_ADDR, timeout_ms)


def _health_report(
    log_file: Path,
    log_dir: Path | None = None,
    *,
    extended: bool = False,
    collect_stats: bool = False,
) -> tuple[bool, _HealthReport]:
    pids = _find_audit_pids()
    zmq_ok, zmq_detail = _check_zmq_health()
    if extended:
        file_ok, file_detail, file_stats = _run_extended_log_file_check(
            log_file, log_dir, collect_stats=collect_stats
        )
        file_checked = True
    else:
        file_ok, file_detail, file_stats = (
            True,
            "skipped (pass --extended to check read/write access)",
            None,
        )
        file_checked = False
    report: _HealthReport = {
        "healthy": bool(pids) and file_ok and zmq_ok,
        "process": {
            "healthy": bool(pids),
            "pids": pids,
            "detail": "pm-audit is running" if pids else "pm-audit process not found",
        },
        "log_file": {
            "healthy": file_ok,
            "path": str(log_file),
            "detail": file_detail,
            "checked": file_checked,
            "stats": file_stats,
        },
        "zmq": {"healthy": zmq_ok, "detail": zmq_detail},
    }
    return bool(report["healthy"]), report


def _handle_health(
    args: argparse.Namespace, log_file: Path, log_dir: Path | None
) -> None:
    try:
        healthy, report = _health_report(
            log_file,
            log_dir,
            extended=args.extended,
            collect_stats=args.extended and args.verbose,
        )
    except (OSError, ValueError) as exc:
        healthy = False
        report = _HealthReport(
            healthy=False,
            process={"healthy": False, "pids": [], "detail": str(exc)},
            log_file={
                "healthy": False,
                "path": str(log_file),
                "detail": "health check could not run",
                "checked": False,
                "stats": None,
            },
            zmq={"healthy": False, "detail": "health check could not run"},
        )
    if args.quiet:
        raise SystemExit(0 if healthy else 1)
    if args.format == "json":
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        process = report["process"]
        file_report = report["log_file"]
        zmq_report = report["zmq"]
        print(
            f"pm-audit process: {'OK' if process['healthy'] else 'FAIL'} - {process['detail']}"
        )
        print(
            f"audit log file:   {'OK' if file_report['healthy'] else 'FAIL'} - {file_report['detail']}"
        )
        print(
            f"audit ZMQ ping:   {'OK' if zmq_report['healthy'] else 'FAIL'} - {zmq_report['detail']}"
        )
        print(f"health: {'OK' if healthy else 'FAIL'}")
        if args.verbose:
            print()
            print("Checks performed:")
            print("  pm-audit process (pgrep):     yes")
            print("  ZMQ health ping:               yes")
            print(
                "  Log file read/write/entry:     "
                + ("yes" if file_report["checked"] else "no (pass --extended)")
            )
            stats = file_report["stats"]
            if stats is not None:
                print()
                print("Log file stats:")
                print(f"  path: {file_report['path']}")
                print(f"  size: {format_bytes(stats['size_bytes'])}")
                print(
                    f"  day parts: {stats['parts']} "
                    f"({format_bytes(stats['parts_bytes'])})"
                )
                print(
                    f"  compressed parts: {stats['compressed_parts']} "
                    f"({format_bytes(stats['compressed_parts_bytes'])})"
                )
                content = stats["archives_content_bytes"]
                ratio = (
                    f", {content / stats['archives_bytes']:.1f}:1"
                    if content and stats["archives_bytes"]
                    else ""
                )
                print(
                    f"  archives: {stats['archives']} "
                    f"({format_bytes(stats['archives_bytes'])}{ratio})"
                )
                print(f"  total size: {format_bytes(stats['total_size_bytes'])}")
                print(f"  last entry: {stats['last_entry_ts'] or '(empty log)'}")
    raise SystemExit(0 if healthy else 1)


# ---------------------------------------------------------------------------
# Main entry-point
# ---------------------------------------------------------------------------


def _handle_archive(args: argparse.Namespace, log_file: Path, audit_dir: Path) -> int:
    """Run ``archive``; the exit code is 0 unless an archive failed."""
    failed = 0
    try:
        tz = session_timezone()
        today = today_in(tz)
        # A day audit.log still holds is not closed yet (pm-audit was down at
        # midnight and closes it at its next start): archiving it now would
        # leave that part outside the archive.
        open_day = file_day(log_file, tz)
        closed_before = min(today, open_day) if open_day is not None else today
        with archive_lock(audit_dir):
            # Parts of the days not merged now are compressed one by one, so
            # the day's footprint stays small until its archive is made.
            for part in open_parts(audit_dir, closed_before) if args.pending else []:
                try:
                    done = compress_part(audit_dir, part, level=args.level)
                except (ArchiveError, OSError, zstd.ZstdError) as exc:
                    # The part stays plain in the live trail; the next run retries.
                    print(f"[ERROR] {part.name}: {exc}", file=sys.stderr)
                    failed += 1
                    continue
                if done is not None:
                    print(
                        format_part_result(
                            done,
                            (format_bytes(done.bytes_in), format_bytes(done.bytes_out)),
                        )
                    )
            days = (
                pending_days(audit_dir, closed_before) if args.pending else [args.date]
            )
            for day in days:
                try:
                    result = archive_day(
                        audit_dir, day, today=closed_before, level=args.level
                    )
                except (ArchiveError, OSError, zstd.ZstdError) as exc:
                    # Parts stay in the live trail; carry on with the next day.
                    print(f"[ERROR] {day}: {exc}", file=sys.stderr)
                    failed += 1
                    continue
                if result is None:
                    print(f"{day}: no parts to archive")
                else:
                    print(
                        format_result(
                            result,
                            (
                                format_bytes(result.bytes_in),
                                format_bytes(result.bytes_out),
                            ),
                        )
                    )
            if args.keep_days > 0:
                for path in apply_retention(audit_dir, args.keep_days, today):
                    print(f"removed {path.name} (older than {args.keep_days} days)")
    except ArchiveBusy:
        print(ARCHIVE_BUSY_LINE)
        return 0
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1
    return 1 if failed else 0


def _handle_verify(args: argparse.Namespace, audit_dir: Path) -> int:
    """Run ``verify``; the exit code is 1 when anything fails the check."""
    problems = verify(audit_dir, args.date)
    for p in problems:
        print(f"[FAIL] {p.day or 'manifest'}: {p.message}")
    entries = read_entries(audit_dir)
    days = {e["day"] for e in entries if e.get("kind") == "day"}
    print(
        f"{'FAILED' if problems else 'OK'}: {len(days)} day(s) in the manifest, "
        f"{len(problems)} problem(s); head {head_hash(audit_dir)}"
    )
    return 1 if problems else 0


@pipe_safe
def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    try:
        _validate_args(args)
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        raise SystemExit(2) from exc

    log_file = Path(args.log_file).expanduser()
    log_dir = Path(args.log_dir).expanduser() if args.log_dir else None

    if args.command == "archive":
        search_dir = log_dir if log_dir is not None else log_file.parent
        raise SystemExit(_handle_archive(args, log_file, search_dir / "audit"))

    if args.command == "verify":
        search_dir = log_dir if log_dir is not None else log_file.parent
        raise SystemExit(_handle_verify(args, search_dir / "audit"))

    # health reports a missing log file itself (under --extended) rather than
    # refusing to run, and needs none of the log discovery below.
    if args.command == "health":
        _handle_health(args, log_file, log_dir)

    # stats and index do not need the log files to exist beforehand
    if args.command not in ("stats", "index") and not log_file.exists():
        if log_dir is None or not log_dir.is_dir():
            print(
                f"[ERROR] Audit log not found: {log_file}",
                file=sys.stderr,
            )
            raise SystemExit(1)

    log_files = discover_log_files(log_file, log_dir)
    index_path = None if getattr(args, "follow", False) else _resolve_index_path(args)
    if getattr(args, "date", None) and args.command in _DATE_COMMANDS:
        # The day is its files (session timezone), not a UTC time window, and
        # the index covers only the live trail.
        log_files = discover_day_files(log_file, args.date, session_timezone(), log_dir)
        if not log_files:
            print(f"[ERROR] No audit data for {args.date}", file=sys.stderr)
            raise SystemExit(1)
        args.date = None
        index_path = None

    # --- stats (custom renderer) ---
    if args.command == "stats":
        _handle_stats(args, log_files)
        return

    # --- index (build, no table output) ---
    if args.command == "index":
        _handle_index(args, log_file, log_dir)
        return

    # --- tabular commands ---
    # Read before the first query: every line up to it is in that query.
    follow_end = _trail_end(log_files) if getattr(args, "follow", False) else None
    try:
        if args.command == "events":
            columns, rows = _handle_events(args, log_files, index_path)
        elif args.command == "orders":
            columns, rows = _handle_orders(args, log_files)
        elif args.command == "trades":
            columns, rows = _handle_trades(args, log_files)
        elif args.command == "topics":
            columns, rows = _handle_topics(args, log_files)
        elif args.command == "gateways":
            columns, rows = _handle_gateways(args, log_files)
        elif args.command == "timeline":
            columns, rows = _handle_timeline(args, log_files)
        else:
            print(f"[ERROR] Unknown command: {args.command}", file=sys.stderr)
            raise SystemExit(2)
    except IndexUnusable as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    except Exception as exc:
        print(f"[ERROR] Query failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc

    if getattr(args, "follow", False):
        _run_follow(args, log_file, log_dir, columns, rows, follow_end)
        return

    render(rows, columns, args.format, no_header=args.no_header)


if __name__ == "__main__":
    main()
