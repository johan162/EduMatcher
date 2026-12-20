"""Connection policy, transactions, schema and constraints (design §3, §9)."""

from __future__ import annotations

import sqlite3
import threading
import time
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from miquiz import db
from miquiz.config import Config
from miquiz.db import (
    SCHEMA_VERSION,
    Connection,
    SchemaError,
    WriteOutsideTransaction,
    check_schema,
    connect,
    from_db_time,
    is_write,
    to_db_time,
    transaction,
)
from miquiz.datadir import init_data_dir
from tests.conftest import FROZEN_AT
from tests.factories import make_attempt, make_bank_version, make_profile, make_user

EXPECTED_TABLES = {
    "meta",
    "setting",
    "user",
    "session",
    "login_failure",
    "grp",
    "grp_member",
    "bank_version",
    "profile",
    "assignment",
    "grant_",
    "attempt",
    "attempt_item",
    "audit",
}

EXPECTED_INDEXES = {
    "one_open",
    "one_active_bank",
    "attempt_user_kind_status",
    "attempt_profile_status",
    "attempt_item_question",
    "session_user",
    "login_failure_email_ip_at",
    "login_failure_email_at",
    "login_failure_ip_at",
    "audit_at",
    "grp_member_user",
    "grant_user_profile",
}


def count(conn: Connection, table: str) -> int:
    row = conn.execute(f"SELECT count(*) FROM {table}").fetchone()
    return int(row[0])


# --- connection policy ---------------------------------------------------------


def test_connection_pragmas(db: Connection) -> None:
    assert db.autocommit is True
    assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert db.execute("PRAGMA busy_timeout").fetchone()[0] == 5000


def test_rows_are_addressable_by_name(db: Connection) -> None:
    row = db.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
    assert row["value"] == str(SCHEMA_VERSION)


def test_connect_never_creates_a_database(tmp_path: Path) -> None:
    missing = tmp_path / "nope.db"
    with pytest.raises(sqlite3.OperationalError):
        connect(missing)
    assert not missing.exists()


def test_connection_can_be_used_from_another_thread(db: Connection) -> None:
    # FastAPI may open a dependency and run the route in different pool threads.
    result: list[int] = []
    thread = threading.Thread(
        target=lambda: result.append(db.execute("SELECT 1").fetchone()[0])
    )
    thread.start()
    thread.join()
    assert result == [1]


# --- write guard ---------------------------------------------------------------


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO t VALUES (1)",
        "  insert into t values (1)",
        "UPDATE t SET x = 1",
        "DELETE FROM t",
        "REPLACE INTO t VALUES (1)",
        "CREATE TABLE t (x INTEGER)",
        "DROP TABLE t",
        "ALTER TABLE t ADD COLUMN y",
        "-- comment\nINSERT INTO t VALUES (1)",
        "/* c */ DELETE FROM t",
        "WITH x AS (SELECT 1) DELETE FROM t WHERE id IN x",
    ],
)
def test_is_write_detects_writes(sql: str) -> None:
    assert is_write(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM t",
        "  select 1",
        "WITH x AS (SELECT 1) SELECT * FROM x",
        "PRAGMA foreign_keys",
        "BEGIN IMMEDIATE",
        "COMMIT",
        "ROLLBACK",
        "SELECT 'INSERT INTO t' AS text",
    ],
)
def test_is_write_ignores_reads(sql: str) -> None:
    assert not is_write(sql)


def test_write_outside_a_transaction_is_refused(db: Connection) -> None:
    with pytest.raises(WriteOutsideTransaction):
        db.execute("INSERT INTO setting (key, value) VALUES ('a', '1')")
    with pytest.raises(WriteOutsideTransaction):
        db.executemany("INSERT INTO setting (key, value) VALUES (?, ?)", [("a", "1")])
    with pytest.raises(WriteOutsideTransaction):
        db.cursor().execute("DELETE FROM setting")
    assert count(db, "setting") == 0


def test_a_hand_made_deferred_transaction_is_not_enough(db: Connection) -> None:
    db.execute("BEGIN")
    try:
        with pytest.raises(WriteOutsideTransaction):
            db.execute("INSERT INTO setting (key, value) VALUES ('a', '1')")
    finally:
        db.execute("ROLLBACK")


def test_executescript_is_refused(db: Connection) -> None:
    with pytest.raises(WriteOutsideTransaction):
        db.executescript("SELECT 1;")


# --- transaction() -------------------------------------------------------------


def test_transaction_commits(db: Connection, config: Config) -> None:
    with transaction(db):
        db.execute("INSERT INTO setting (key, value) VALUES ('a', '1')")
    assert not db.in_transaction
    other = connect(config.db_path)
    try:
        assert count(other, "setting") == 1
    finally:
        other.close()


def test_transaction_rolls_back_on_error(db: Connection) -> None:
    with pytest.raises(ValueError):
        with transaction(db):
            db.execute("INSERT INTO setting (key, value) VALUES ('a', '1')")
            raise ValueError("boom")
    assert not db.in_transaction
    assert count(db, "setting") == 0


def test_transaction_rolls_back_on_constraint_error(db: Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        with transaction(db):
            db.execute("INSERT INTO setting (key, value) VALUES ('a', '1')")
            db.execute("INSERT INTO setting (key, value) VALUES ('a', '2')")
    assert count(db, "setting") == 0


def test_nested_transactions_are_refused(db: Connection) -> None:
    with transaction(db):
        with pytest.raises(RuntimeError, match="already"):
            with transaction(db):
                pass  # pragma: no cover
    assert not db.in_transaction


def test_guard_is_off_again_after_the_transaction(db: Connection) -> None:
    with transaction(db):
        pass
    with pytest.raises(WriteOutsideTransaction):
        db.execute("INSERT INTO setting (key, value) VALUES ('a', '1')")


def test_transaction_takes_the_write_lock_at_begin(
    db: Connection, config: Config
) -> None:
    # BEGIN IMMEDIATE, not DEFERRED: a second writer waits at BEGIN, before
    # it has read anything, so no lock upgrade can fail later (design §3).
    other = connect(config.db_path, busy_timeout_ms=50)
    try:
        with transaction(db):
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                with transaction(other):
                    pass  # pragma: no cover
        with transaction(other):
            other.execute("INSERT INTO setting (key, value) VALUES ('b', '1')")
    finally:
        other.close()
    assert count(db, "setting") == 1


def test_connections_to_one_file_share_one_write_gate(
    db: Connection, config: Config, tmp_path: Path
) -> None:
    other = connect(config.db_path)
    elsewhere_cfg = Config(data_dir=tmp_path / "elsewhere")
    elsewhere_cfg.data_dir.mkdir()
    init_data_dir(elsewhere_cfg, FROZEN_AT)
    elsewhere = connect(elsewhere_cfg.db_path)
    try:
        assert other.gate is db.gate
        assert elsewhere.gate is not db.gate
    finally:
        other.close()
        elsewhere.close()


def test_a_crowd_of_writers_in_one_process_all_get_through(config: Config) -> None:
    # SQLite's busy handler polls with growing sleeps, so with many threads
    # in one process a writer could lose every retry until its timeout ran
    # out ("database is locked" at a class's sign-in). The in-process gate
    # queues them instead and hands the lock on at once.
    errors: list[BaseException] = []

    def writer(n: int) -> None:
        conn = connect(config.db_path, busy_timeout_ms=2000)
        try:
            for k in range(10):
                with transaction(conn):
                    conn.execute(
                        "INSERT INTO setting (key, value) VALUES (?, '1')",
                        (f"w{n}-{k}",),
                    )
                    time.sleep(0.001)
        except BaseException as exc:  # pragma: no cover - reported below
            errors.append(exc)
        finally:
            conn.close()

    threads = [threading.Thread(target=writer, args=(n,)) for n in range(100)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    check = connect(config.db_path)
    try:
        assert count(check, "setting") == 1000
    finally:
        check.close()


def test_the_gate_is_released_when_begin_fails(db: Connection, config: Config) -> None:
    other = connect(config.db_path, busy_timeout_ms=50)
    try:
        other.execute("BEGIN IMMEDIATE")  # holds SQLite's lock, not the gate
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            with transaction(db):
                pass  # pragma: no cover
        other.execute("ROLLBACK")
    finally:
        other.close()
    assert db.gate.acquire(blocking=False)
    db.gate.release()


def test_readers_are_not_blocked_by_a_writer(db: Connection, config: Config) -> None:
    reader = connect(config.db_path, busy_timeout_ms=50)
    try:
        with transaction(db):
            db.execute("INSERT INTO setting (key, value) VALUES ('a', '1')")
            assert count(reader, "setting") == 0  # WAL: old snapshot, no wait
        assert count(reader, "setting") == 1
    finally:
        reader.close()


def test_failed_commit_rolls_back(db: Connection, config: Config) -> None:
    # A deferred foreign key is only checked at COMMIT, so COMMIT itself fails.
    with pytest.raises(sqlite3.IntegrityError):
        with transaction(db):
            db.execute("PRAGMA defer_foreign_keys = ON")
            db.execute(
                "INSERT INTO session (token_hash, user_id, csrf, created_at,"
                " last_seen_at, expires_at) VALUES ('t', 999, 'c', 'a', 'b', 'c')"
            )
    assert not db.in_transaction
    assert count(db, "session") == 0


# --- schema --------------------------------------------------------------------


def test_schema_has_the_expected_tables_and_indexes(db: Connection) -> None:
    rows = db.execute("SELECT type, name FROM sqlite_schema").fetchall()
    # sqlite_sequence is SQLite's own bookkeeping for AUTOINCREMENT.
    tables = {
        r["name"]
        for r in rows
        if r["type"] == "table" and not r["name"].startswith("sqlite_")
    }
    indexes = {
        r["name"]
        for r in rows
        if r["type"] == "index" and not r["name"].startswith("sqlite_")
    }
    assert tables == EXPECTED_TABLES
    assert indexes == EXPECTED_INDEXES


def test_every_table_is_strict(db: Connection) -> None:
    rows = db.execute("SELECT name, strict FROM pragma_table_list").fetchall()
    ours = {r["name"]: r["strict"] for r in rows if r["name"] in EXPECTED_TABLES}
    assert ours == {name: 1 for name in EXPECTED_TABLES}


def test_meta_records_version_and_creation_time(db: Connection) -> None:
    meta = dict(db.execute("SELECT key, value FROM meta").fetchall())
    assert meta["schema_version"] == str(SCHEMA_VERSION)
    assert from_db_time(meta["created_at"]) == datetime(2026, 12, 10, 9, 0, tzinfo=UTC)


def test_check_schema_accepts_its_own_schema(db: Connection) -> None:
    check_schema(db)


def test_check_schema_rejects_another_version(db: Connection) -> None:
    with transaction(db):
        db.execute("UPDATE meta SET value = '99' WHERE key = 'schema_version'")
    with pytest.raises(SchemaError, match="99.*1"):
        check_schema(db)


def test_check_schema_rejects_a_foreign_database(tmp_path: Path) -> None:
    path = tmp_path / "other.db"
    plain = sqlite3.connect(path)
    plain.execute("CREATE TABLE x (y)")
    plain.close()
    conn = connect(path)
    try:
        with pytest.raises(SchemaError, match="not a miquiz database"):
            check_schema(conn)
    finally:
        conn.close()


# --- constraints ---------------------------------------------------------------


def test_one_open_attempt_of_any_kind(db: Connection) -> None:
    user = make_user(db, "a@x.se")
    practice = make_profile(db, "P")
    real = make_profile(db, "R", kind="real")
    bank = make_bank_version(db)
    make_attempt(db, user, practice, bank)
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        make_attempt(db, user, practice, bank)
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        make_attempt(db, user, real, bank, kind="real")
    # Closed attempts do not count, and other students are independent.
    make_attempt(db, user, real, bank, kind="real", status="submitted")
    make_attempt(db, make_user(db, "b@x.se"), real, bank, kind="real")


def test_only_one_active_bank_version(db: Connection) -> None:
    make_bank_version(db, "a" * 64, active=1)
    make_bank_version(db, "b" * 64, active=0)
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        make_bank_version(db, "c" * 64, active=1)


def test_deleting_a_user_cascades(db: Connection) -> None:
    admin = make_user(db, "admin@x.se", role="admin")
    user = make_user(db, "a@x.se", created_by=admin)
    profile = make_profile(db, "P")
    attempt = make_attempt(db, user, profile, make_bank_version(db))
    with transaction(db):
        db.execute(
            "INSERT INTO session (token_hash, user_id, csrf, created_at,"
            " last_seen_at, expires_at) VALUES ('t', ?, 'c', 'a', 'b', 'c')",
            (user,),
        )
        db.execute("INSERT INTO grp (name) VALUES ('G')")
        db.execute("INSERT INTO grp_member (grp_id, user_id) VALUES (1, ?)", (user,))
        db.execute(
            "INSERT INTO grant_ (user_id, kind, profile_id, extra, granted_at)"
            " VALUES (?, 'practice', ?, 1, 'x')",
            (user, profile),
        )
    with transaction(db):
        db.execute("DELETE FROM user WHERE id = ?", (user,))
    for table in ("session", "grp_member", "grant_", "attempt", "attempt_item"):
        assert count(db, table) == 0, table
    assert (
        db.execute("SELECT 1 FROM attempt WHERE id = ?", (attempt,)).fetchone() is None
    )
    assert count(db, "grp") == 1  # the group itself stays


def test_deleting_an_admin_keeps_what_they_created(db: Connection) -> None:
    admin = make_user(db, "admin@x.se", role="admin")
    user = make_user(db, "a@x.se", created_by=admin)
    with transaction(db):
        db.execute("DELETE FROM user WHERE id = ?", (admin,))
    row = db.execute("SELECT created_by FROM user WHERE id = ?", (user,)).fetchone()
    assert row["created_by"] is None


def test_a_profile_with_attempts_cannot_be_deleted(db: Connection) -> None:
    profile = make_profile(db, "P")
    make_attempt(db, make_user(db, "a@x.se"), profile, make_bank_version(db))
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        with transaction(db):
            db.execute("DELETE FROM profile WHERE id = ?", (profile,))


@pytest.mark.parametrize(
    "sql",
    [
        # role and status are closed sets
        "INSERT INTO user (email, name, role, status, created_at)"
        " VALUES ('a@x', 'A', 'teacher', 'unclaimed', 'x')",
        "INSERT INTO user (email, name, role, status, created_at)"
        " VALUES ('a@x', 'A', 'student', 'gone', 'x')",
        # an active account has a password; an unclaimed one has none
        "INSERT INTO user (email, name, role, status, created_at)"
        " VALUES ('a@x', 'A', 'student', 'active', 'x')",
        "INSERT INTO user (email, name, role, status, password_hash, created_at)"
        " VALUES ('a@x', 'A', 'student', 'unclaimed', 'h', 'x')",
        # STRICT: no text in an integer column
        "INSERT INTO user (email, name, role, status, must_change_password,"
        " created_at) VALUES ('a@x', 'A', 'student', 'unclaimed', 'yes', 'x')",
        "INSERT INTO profile (name, kind, settings_json, created_at, updated_at)"
        " VALUES ('P', 'exam', '{}', 'x', 'x')",
        # display preferences are closed sets (design §13)
        "INSERT INTO user (email, name, role, status, created_at, theme)"
        " VALUES ('a@x', 'A', 'student', 'unclaimed', 'x', 'neon')",
        "INSERT INTO user (email, name, role, status, created_at, font_size)"
        " VALUES ('a@x', 'A', 'student', 'unclaimed', 'x', 'XXXXL')",
        "INSERT INTO user (email, name, role, status, created_at, font_size)"
        " VALUES ('a@x', 'A', 'student', 'unclaimed', 'x', 'xl')",
    ],
)
def test_check_constraints(db: Connection, sql: str) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        with transaction(db):
            db.execute(sql)


def test_emails_and_names_are_case_insensitive(db: Connection) -> None:
    make_user(db, "Anna@School.se")
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        make_user(db, "anna@school.se")
    row = db.execute("SELECT id FROM user WHERE email = 'ANNA@SCHOOL.SE'").fetchone()
    assert row is not None


def test_window_must_open_before_it_closes(db: Connection) -> None:
    profile = make_profile(db, "R", kind="real")
    sql = (
        "INSERT INTO assignment (scope, target_id, kind, profile_id, opens_at,"
        " closes_at, created_at) VALUES ('group', 1, 'real', ?, ?, ?, 'x')"
    )
    with pytest.raises(sqlite3.IntegrityError):
        with transaction(db):
            db.execute(
                sql,
                (profile, "2026-12-10T10:00:00.000000Z", "2026-12-10T09:00:00.000000Z"),
            )


# --- time helpers --------------------------------------------------------------


def test_db_time_round_trip_and_sorts_lexically() -> None:
    a = datetime(2026, 12, 10, 9, 0, 0, 5, tzinfo=UTC)
    b = a + timedelta(microseconds=1)
    assert from_db_time(to_db_time(a)) == a
    assert to_db_time(a) == "2026-12-10T09:00:00.000005Z"
    assert to_db_time(a) < to_db_time(b)


def test_db_time_converts_other_zones_to_utc() -> None:
    stockholm_winter = timezone(timedelta(hours=1))
    local = datetime(2026, 12, 10, 10, 0, tzinfo=stockholm_winter)
    assert to_db_time(local) == "2026-12-10T09:00:00.000000Z"


def test_db_time_refuses_naive_datetimes() -> None:
    with pytest.raises(ValueError, match="aware"):
        to_db_time(datetime(2026, 12, 10, 9, 0))


def test_schema_version_constant() -> None:
    assert db.SCHEMA_VERSION == 1


@pytest.mark.parametrize("theme", [None, "system", "light", "dark"])
@pytest.mark.parametrize("size", [None, "XS", "S", "M", "L", "XL", "XXL", "XXXL"])
def test_display_preferences_accept_every_valid_value(
    db: Connection, theme: str | None, size: str | None
) -> None:
    with transaction(db):
        db.execute(
            "INSERT INTO user (email, name, role, status, created_at, theme, font_size)"
            " VALUES ('a@x', 'A', 'student', 'unclaimed', 'x', ?, ?)",
            (theme, size),
        )


# --- ids are never reused (audit rows point at them) ---------------------------------------


def test_deleted_user_ids_are_not_reused(db: Connection) -> None:
    first = make_user(db, "a@x.se")
    with transaction(db):
        db.execute("DELETE FROM user WHERE id = ?", (first,))
    assert (
        make_user(db, "b@x.se") > first
    )  # audit rows saying user:<first> stay unambiguous


def test_deleted_group_ids_are_not_reused(db: Connection) -> None:
    with transaction(db):
        first = db.execute("INSERT INTO grp (name) VALUES ('G1')").lastrowid
        db.execute("DELETE FROM grp WHERE id = ?", (first,))
        second = db.execute("INSERT INTO grp (name) VALUES ('G2')").lastrowid
    assert first is not None and second is not None and second > first


def test_deleted_attempt_ids_are_not_reused(db: Connection) -> None:
    user = make_user(db, "a@x.se")
    profile = make_profile(db, "P")
    bank = make_bank_version(db)
    first = make_attempt(db, user, profile, bank, status="submitted")
    with transaction(db):
        db.execute("DELETE FROM attempt WHERE id = ?", (first,))
    assert make_attempt(db, user, profile, bank, status="submitted") > first
