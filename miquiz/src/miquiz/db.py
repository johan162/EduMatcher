"""Database access: connection policy, transactions and the schema (design §3, §9).

Every connection comes from ``connect``. It runs in autocommit mode, so
Python's ``sqlite3`` never opens a transaction behind our back, and every
write goes through ``transaction()``, which starts with ``BEGIN IMMEDIATE``.

That matters in WAL mode. A deferred transaction that reads and then writes
must upgrade its lock, and if another connection wrote in between, SQLite
fails that upgrade at once with ``SQLITE_BUSY`` instead of waiting; the busy
timeout does not cover it. Taking the write lock at ``BEGIN`` lets the busy
timeout queue writers instead.

The rule is enforced at run time: the connection's cursors refuse any
INSERT, UPDATE, DELETE, REPLACE or DDL statement unless ``transaction()``
is active (``WriteOutsideTransaction``). A static test keeps every other
module from opening connections or steering transactions by hand.

Writers in this process also queue on an in-process lock per database file
(the *write gate*) before ``BEGIN IMMEDIATE``. SQLite's busy handler polls
with growing sleeps, so with many request threads a writer could lose every
retry until its busy timeout ran out: a class signing in at once got
"database is locked". The gate hands the lock to the next waiter at once;
the busy timeout still covers writers in other processes (``miquiz-admin``).
"""

from __future__ import annotations

import re
import sqlite3
import threading
from collections.abc import Generator, Iterable
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Self, cast, override

SCHEMA_VERSION = 1
MIN_SQLITE = (3, 37, 0)  # STRICT tables
DEFAULT_BUSY_TIMEOUT_MS = 5000

# Matches the sqlite3 stubs: a sequence or a mapping of adaptable values.
_Params = Any


class WriteOutsideTransaction(RuntimeError):
    """A write statement ran outside ``transaction()``."""


class SchemaError(Exception):
    """The database is not a miquiz database of this schema version."""


class DatabaseCopyError(Exception):
    """A database copy failed its integrity check."""


# --- the write guard --------------------------------------------------------------

_COMMENT = re.compile(r"(--[^\n]*(\n|$))|(/\*.*?\*/)", re.S)
_WRITE_VERB = re.compile(r"^(INSERT|UPDATE|DELETE|REPLACE|CREATE|DROP|ALTER)\b", re.I)
_WRITE_IN_CTE = re.compile(r"\b(INSERT|UPDATE|DELETE|REPLACE)\b", re.I)
_STRING = re.compile(r"'(?:[^']|'')*'")


def is_write(sql: str) -> bool:
    """True if ``sql`` changes data or schema (leading comments ignored)."""
    text = _COMMENT.sub(" ", sql).lstrip()
    if _WRITE_VERB.match(text):
        return True
    if re.match(r"^WITH\b", text, re.I):
        return bool(_WRITE_IN_CTE.search(_STRING.sub("''", text)))
    return False


def _guard(connection: sqlite3.Connection, sql: str) -> None:
    conn = cast(Connection, connection)
    if is_write(sql) and not (conn.write_ok and conn.in_transaction):
        raise WriteOutsideTransaction(
            "write outside miquiz.db.transaction(): " + " ".join(sql.split())[:80]
        )


class _Cursor(sqlite3.Cursor):
    @override
    def execute(self, sql: str, parameters: _Params = (), /) -> Self:
        _guard(self.connection, sql)
        return super().execute(sql, parameters)

    @override
    def executemany(self, sql: str, seq_of_parameters: Iterable[_Params], /) -> Self:
        _guard(self.connection, sql)
        return super().executemany(sql, seq_of_parameters)

    @override
    def executescript(self, sql_script: str, /) -> Self:
        raise WriteOutsideTransaction(
            "executescript() is not used: it bypasses the write guard"
        )


class Connection(sqlite3.Connection):
    """A connection whose cursors enforce the transaction rule."""

    write_ok: bool = False  # set only by transaction()
    gate: threading.Lock  # shared by every connection to the file (connect)
    busy_timeout_s: float

    @override
    def cursor(self, factory: Any = _Cursor) -> Any:
        return super().cursor(factory)

    # Connection.execute* are C shortcuts that do not call cursor(); route them
    # through a guarded cursor explicitly.
    @override
    def execute(self, sql: str, parameters: _Params = (), /) -> sqlite3.Cursor:
        return cast(_Cursor, self.cursor()).execute(sql, parameters)

    @override
    def executemany(self, sql: str, parameters: Iterable[_Params], /) -> sqlite3.Cursor:
        return cast(_Cursor, self.cursor()).executemany(sql, parameters)

    @override
    def executescript(self, sql_script: str, /) -> sqlite3.Cursor:
        return cast(_Cursor, self.cursor()).executescript(sql_script)


def _fold(text: str | None) -> str | None:
    return None if text is None else text.casefold()


_GATES: dict[str, threading.Lock] = {}
_GATES_LOCK = threading.Lock()


def _gate_for(path: Path) -> threading.Lock:
    key = str(path.resolve())
    with _GATES_LOCK:
        return _GATES.setdefault(key, threading.Lock())


def connect(
    path: Path, *, busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS
) -> Connection:
    """Open an existing database with the miquiz connection policy.

    The file must exist: ``mode=rw`` stops a typo or a deleted file from
    silently creating an empty database. ``check_same_thread`` is off because
    FastAPI may run a dependency and its route in different pool threads; a
    connection is still used by one request at a time.
    """
    conn = sqlite3.connect(
        path.absolute().as_uri() + "?mode=rw",
        uri=True,
        autocommit=True,
        check_same_thread=False,
        timeout=busy_timeout_ms / 1000,
        factory=Connection,
    )
    try:
        conn.row_factory = sqlite3.Row
        conn.gate = _gate_for(path)
        conn.busy_timeout_s = busy_timeout_ms / 1000
        # SQLite's lower() only folds ASCII, so "åsa" would not find "Åsa".
        conn.create_function("fold", 1, _fold, deterministic=True)
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute(f"PRAGMA busy_timeout = {int(busy_timeout_ms)}")
    except BaseException:
        conn.close()
        raise
    return conn


@contextmanager
def transaction(conn: Connection) -> Generator[Connection]:
    """Run the block in one ``BEGIN IMMEDIATE`` transaction.

    Commits when the block ends normally and rolls back on any exception,
    including a failing COMMIT (for example a deferred foreign key). The
    connection is in autocommit mode, so COMMIT and ROLLBACK are issued as
    SQL: ``Connection.commit()`` would do nothing.
    """
    if conn.in_transaction:
        raise RuntimeError("already in a transaction; transactions do not nest")
    if not conn.gate.acquire(timeout=conn.busy_timeout_s):
        raise sqlite3.OperationalError("database is locked (write gate timeout)")
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.write_ok = True
        try:
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.write_ok = False
    finally:
        conn.gate.release()


# --- schema -----------------------------------------------------------------------

_BOOL = "INTEGER NOT NULL DEFAULT 0 CHECK ({0} IN (0, 1))"
_KIND = "TEXT NOT NULL CHECK (kind IN ('practice', 'real'))"

DDL: tuple[str, ...] = (
    """CREATE TABLE meta (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    ) STRICT""",
    """CREATE TABLE setting (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    ) STRICT""",
    f"""CREATE TABLE user (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        email TEXT NOT NULL UNIQUE COLLATE NOCASE,
        name TEXT NOT NULL,
        role TEXT NOT NULL CHECK (role IN ('admin', 'student')),
        status TEXT NOT NULL
            CHECK (status IN ('unclaimed', 'pending', 'active', 'disabled')),
        password_hash TEXT,
        must_change_password {_BOOL.format("must_change_password")},
        claim_code_hash TEXT,
        theme TEXT CHECK (theme IN ('system', 'light', 'dark')),
        font_size TEXT
            CHECK (font_size IN ('XS', 'S', 'M', 'L', 'XL', 'XXL', 'XXXL')),
        created_at TEXT NOT NULL,
        created_by INTEGER REFERENCES user(id) ON DELETE SET NULL,
        last_login_at TEXT,
        CHECK (status NOT IN ('active', 'pending') OR password_hash IS NOT NULL),
        CHECK (status <> 'unclaimed' OR password_hash IS NULL)
    ) STRICT""",
    """CREATE TABLE session (
        token_hash TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES user(id) ON DELETE CASCADE,
        csrf TEXT NOT NULL,
        created_at TEXT NOT NULL,
        last_seen_at TEXT NOT NULL,
        expires_at TEXT NOT NULL
    ) STRICT""",
    """CREATE TABLE login_failure (
        id INTEGER PRIMARY KEY,
        email TEXT NOT NULL COLLATE NOCASE,
        ip TEXT NOT NULL,
        at TEXT NOT NULL
    ) STRICT""",
    """CREATE TABLE grp (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE COLLATE NOCASE,
        description TEXT NOT NULL DEFAULT '',
        reg_code TEXT UNIQUE COLLATE NOCASE
    ) STRICT""",
    """CREATE TABLE grp_member (
        grp_id INTEGER NOT NULL REFERENCES grp(id) ON DELETE CASCADE,
        user_id INTEGER NOT NULL REFERENCES user(id) ON DELETE CASCADE,
        PRIMARY KEY (grp_id, user_id)
    ) STRICT""",
    f"""CREATE TABLE bank_version (
        id INTEGER PRIMARY KEY,
        sha256 TEXT NOT NULL UNIQUE,
        book_version TEXT NOT NULL,
        questions_json TEXT NOT NULL,
        answers_json TEXT NOT NULL,
        n_questions INTEGER NOT NULL,
        active {_BOOL.format("active")},
        uploaded_by INTEGER REFERENCES user(id) ON DELETE SET NULL,
        uploaded_at TEXT NOT NULL
    ) STRICT""",
    f"""CREATE TABLE profile (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL UNIQUE COLLATE NOCASE,
        kind {_KIND},
        settings_json TEXT NOT NULL,
        archived {_BOOL.format("archived")},
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    ) STRICT""",
    # target_id is a user.id or a grp.id depending on scope, so it has no
    # foreign key; deleting a user or group deletes its assignments explicitly.
    f"""CREATE TABLE assignment (
        id INTEGER PRIMARY KEY,
        scope TEXT NOT NULL CHECK (scope IN ('student', 'group')),
        target_id INTEGER NOT NULL,
        kind {_KIND},
        profile_id INTEGER NOT NULL REFERENCES profile(id),
        opens_at TEXT,
        closes_at TEXT,
        created_by INTEGER,
        created_at TEXT NOT NULL,
        UNIQUE (scope, target_id, kind),
        CHECK (opens_at IS NULL OR closes_at IS NULL OR opens_at < closes_at)
    ) STRICT""",
    f"""CREATE TABLE grant_ (
        id INTEGER PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES user(id) ON DELETE CASCADE,
        kind {_KIND},
        profile_id INTEGER NOT NULL REFERENCES profile(id),
        extra INTEGER NOT NULL CHECK (extra >= 1),
        reason TEXT NOT NULL DEFAULT '',
        granted_by INTEGER,
        granted_at TEXT NOT NULL
    ) STRICT""",
    f"""CREATE TABLE attempt (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES user(id) ON DELETE CASCADE,
        kind {_KIND},
        profile_id INTEGER NOT NULL REFERENCES profile(id),
        profile_json TEXT NOT NULL,
        bank_version_id INTEGER NOT NULL REFERENCES bank_version(id),
        seed INTEGER NOT NULL CHECK (seed >= 0),
        status TEXT NOT NULL CHECK (status IN ('in_progress', 'submitted', 'void')),
        started_at TEXT NOT NULL,
        deadline_at TEXT,
        submitted_at TEXT,
        submit_reason TEXT CHECK (submit_reason IN ('student', 'timeout', 'admin')),
        score INTEGER,
        max_score INTEGER,
        percent REAL,
        passed INTEGER CHECK (passed IN (0, 1)),
        area_json TEXT,
        feedback_level TEXT
            CHECK (feedback_level IN ('full', 'per_question', 'per_area', 'pass_fail')),
        reused_known_questions INTEGER NOT NULL DEFAULT 0,
        voided_by INTEGER,
        voided_at TEXT,
        void_reason TEXT,
        CHECK (status <> 'submitted' OR submitted_at IS NOT NULL),
        CHECK (status <> 'void' OR voided_at IS NOT NULL)
    ) STRICT""",
    f"""CREATE TABLE attempt_item (
        attempt_id INTEGER NOT NULL REFERENCES attempt(id) ON DELETE CASCADE,
        pos INTEGER NOT NULL CHECK (pos >= 1),
        question_id TEXT NOT NULL,
        snapshot_json TEXT NOT NULL,
        selected INTEGER NOT NULL DEFAULT 0 CHECK (selected BETWEEN 0 AND 31),
        flagged {_BOOL.format("flagged")},
        raw INTEGER,
        score INTEGER,
        max_points INTEGER NOT NULL CHECK (max_points BETWEEN 1 AND 5),
        reused_known {_BOOL.format("reused_known")},
        PRIMARY KEY (attempt_id, pos)
    ) STRICT""",
    """CREATE TABLE audit (
        id INTEGER PRIMARY KEY,
        at TEXT NOT NULL,
        actor_id INTEGER,
        action TEXT NOT NULL,
        target TEXT,
        detail_json TEXT NOT NULL DEFAULT '{}'
    ) STRICT""",
    # One open attempt per student, of any kind (D28).
    "CREATE UNIQUE INDEX one_open ON attempt(user_id) WHERE status = 'in_progress'",
    "CREATE UNIQUE INDEX one_active_bank ON bank_version(active) WHERE active = 1",
    "CREATE INDEX attempt_user_kind_status ON attempt(user_id, kind, status)",
    "CREATE INDEX attempt_profile_status ON attempt(profile_id, status)",
    "CREATE INDEX attempt_item_question ON attempt_item(question_id)",
    "CREATE INDEX session_user ON session(user_id)",
    "CREATE INDEX login_failure_email_ip_at ON login_failure(email, ip, at)",
    "CREATE INDEX login_failure_email_at ON login_failure(email, at)",
    "CREATE INDEX login_failure_ip_at ON login_failure(ip, at)",
    "CREATE INDEX audit_at ON audit(at)",
    "CREATE INDEX grp_member_user ON grp_member(user_id)",
    "CREATE INDEX grant_user_profile ON grant_(user_id, profile_id)",
)


def create_schema(conn: Connection, now: datetime) -> None:
    """Create every table and index in an empty database, in one transaction."""
    with transaction(conn):
        for statement in DDL:
            conn.execute(statement)
        conn.executemany(
            "INSERT INTO meta (key, value) VALUES (?, ?)",
            [("schema_version", str(SCHEMA_VERSION)), ("created_at", to_db_time(now))],
        )


def check_schema(conn: Connection) -> None:
    """Raise ``SchemaError`` unless the database has this schema version."""
    try:
        row = conn.execute(
            "SELECT value FROM meta WHERE key = 'schema_version'"
        ).fetchone()
    except sqlite3.OperationalError:
        row = None
    if row is None:
        raise SchemaError("not a miquiz database (no schema version recorded)")
    found = str(row[0])
    if found != str(SCHEMA_VERSION):
        raise SchemaError(
            f"database has schema version {found}, but this miquiz needs "
            f"{SCHEMA_VERSION}; run it with the miquiz version that created it "
            "(there are no migrations)"
        )


def copy_database(src: Path, dst: Path) -> None:
    """Copy a live database to ``dst`` (which must exist, empty) and verify it.

    Uses SQLite's online backup API, so writers on ``src`` keep working and
    the copy is a consistent snapshot of committed data. The copy is switched
    to rollback-journal mode, so it is one self-contained file. Apple's SQLite
    leaves an unused ``-shm`` beside it even then, which is removed.
    """
    source = connect(src)
    target = sqlite3.connect(dst, autocommit=True)
    try:
        source.backup(target)
        target.execute("PRAGMA journal_mode = DELETE")
        result = [str(r[0]) for r in target.execute("PRAGMA integrity_check")]
    finally:
        target.close()
        source.close()
    if result != ["ok"]:
        raise DatabaseCopyError("integrity check failed: " + "; ".join(result[:5]))
    dst.with_name(dst.name + "-shm").unlink(missing_ok=True)


# --- times ------------------------------------------------------------------------

_DB_TIME = "%Y-%m-%dT%H:%M:%S.%fZ"


def to_db_time(dt: datetime) -> str:
    """Format as fixed-width ISO-8601 UTC, so stored times sort as text."""
    if dt.tzinfo is None:
        raise ValueError("database times need an aware datetime")
    return dt.astimezone(UTC).strftime(_DB_TIME)


def from_db_time(text: str) -> datetime:
    return datetime.strptime(text, _DB_TIME).replace(tzinfo=UTC)
