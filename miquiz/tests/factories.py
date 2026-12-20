"""Minimal row builders for database tests.

They insert only the columns a test needs and fill the rest with valid
values, inside their own transaction. Later WPs replace most uses with the
real repository functions.
"""

from __future__ import annotations

from datetime import datetime

from miquiz.db import Connection, to_db_time, transaction
from miquiz.passwords import hash_password
from tests.conftest import FROZEN_AT


def make_user(
    conn: Connection,
    email: str,
    *,
    role: str = "student",
    status: str = "active",
    created_by: int | None = None,
    at: datetime = FROZEN_AT,
) -> int:
    password_hash = None if status == "unclaimed" else "scrypt$test"
    with transaction(conn):
        cur = conn.execute(
            "INSERT INTO user (email, name, role, status, password_hash,"
            " created_at, created_by) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                email,
                email.split("@")[0],
                role,
                status,
                password_hash,
                to_db_time(at),
                created_by,
            ),
        )
    assert cur.lastrowid is not None
    return cur.lastrowid


def make_profile(conn: Connection, name: str, *, kind: str = "practice") -> int:
    with transaction(conn):
        cur = conn.execute(
            "INSERT INTO profile (name, kind, settings_json, created_at, updated_at)"
            " VALUES (?, ?, '{}', ?, ?)",
            (name, kind, to_db_time(FROZEN_AT), to_db_time(FROZEN_AT)),
        )
    assert cur.lastrowid is not None
    return cur.lastrowid


def make_bank_version(
    conn: Connection, sha256: str = "0" * 64, *, active: int = 0
) -> int:
    with transaction(conn):
        cur = conn.execute(
            "INSERT INTO bank_version (sha256, book_version, questions_json,"
            " answers_json, n_questions, active, uploaded_at)"
            " VALUES (?, '1.0.0', '{}', '{}', 0, ?, ?)",
            (sha256, active, to_db_time(FROZEN_AT)),
        )
    assert cur.lastrowid is not None
    return cur.lastrowid


def make_attempt(
    conn: Connection,
    user_id: int,
    profile_id: int,
    bank_version_id: int,
    *,
    kind: str = "practice",
    status: str = "in_progress",
) -> int:
    submitted_at = to_db_time(FROZEN_AT) if status == "submitted" else None
    voided_at = to_db_time(FROZEN_AT) if status == "void" else None
    with transaction(conn):
        cur = conn.execute(
            "INSERT INTO attempt (user_id, kind, profile_id, profile_json,"
            " bank_version_id, seed, status, started_at, submitted_at,"
            " submit_reason, voided_at)"
            " VALUES (?, ?, ?, '{}', ?, 42, ?, ?, ?, ?, ?)",
            (
                user_id,
                kind,
                profile_id,
                bank_version_id,
                status,
                to_db_time(FROZEN_AT),
                submitted_at,
                "student" if submitted_at else None,
                voided_at,
            ),
        )
        assert cur.lastrowid is not None
        conn.execute(
            "INSERT INTO attempt_item (attempt_id, pos, question_id, snapshot_json,"
            " max_points) VALUES (?, 1, 'KC-01-01', '{}', 2)",
            (cur.lastrowid,),
        )
    return cur.lastrowid


PASSWORD = "correct horse battery"


def make_account(
    conn: Connection,
    email: str,
    *,
    password: str = PASSWORD,
    role: str = "student",
    status: str = "active",
    must_change_password: bool = False,
) -> int:
    """A user who can log in with ``password`` (real hash, test scrypt cost)."""
    with transaction(conn):
        cur = conn.execute(
            "INSERT INTO user (email, name, role, status, password_hash,"
            " must_change_password, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                email,
                email.split("@")[0].title(),
                role,
                status,
                hash_password(password),
                int(must_change_password),
                to_db_time(FROZEN_AT),
            ),
        )
    assert cur.lastrowid is not None
    return cur.lastrowid
