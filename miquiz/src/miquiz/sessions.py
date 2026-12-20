"""Login sessions (design §5.4).

The browser holds an opaque random token; the database holds only its
SHA-256, so a leaked database or backup cannot be replayed as a session.
A plain hash is enough because the token is 256 random bits, not a
password. Each session also has its own CSRF token.

A session ends when it has been idle longer than ``session_idle_hours``,
when it is older than ``session_max_days``, at logout, or when its user is
no longer active. While the user has an attempt in progress the idle limit
does not apply (an exam can be long), but the absolute limit still does.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from miquiz import settings
from miquiz.db import Connection, from_db_time, to_db_time, transaction
from miquiz.repo.users import User, get_by_id

# Refresh last_seen_at at most once a minute: a write per request is wasted
# work, and the idle limit is counted in hours.
REFRESH_EVERY = timedelta(minutes=1)


@dataclass(frozen=True)
class NewSession:
    token: str
    csrf: str


@dataclass(frozen=True)
class Session:
    token_hash: str
    user: User
    csrf: str


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create(conn: Connection, user_id: int, now: datetime) -> NewSession:
    """Insert a new session (inside the caller's transaction)."""
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(32)
    max_age = timedelta(days=float(settings.get(conn, "session_max_days")))
    conn.execute(
        "INSERT INTO session (token_hash, user_id, csrf, created_at, last_seen_at,"
        " expires_at) VALUES (?, ?, ?, ?, ?, ?)",
        (
            token_hash(token),
            user_id,
            csrf,
            to_db_time(now),
            to_db_time(now),
            to_db_time(now + max_age),
        ),
    )
    return NewSession(token=token, csrf=csrf)


def _has_open_attempt(conn: Connection, user_id: int) -> bool:
    row = conn.execute(
        "SELECT 1 FROM attempt WHERE user_id = ? AND status = 'in_progress'", (user_id,)
    ).fetchone()
    return row is not None


def lookup(conn: Connection, token: str, now: datetime) -> Session | None:
    """The live session for ``token``, refreshed; None if there is none.

    An expired session, or one whose user is no longer active, is deleted.
    Runs its own short transactions, so call it outside one.
    """
    if not token:
        return None
    hashed = token_hash(token)
    row = conn.execute(
        "SELECT user_id, csrf, last_seen_at, expires_at FROM session"
        " WHERE token_hash = ?",
        (hashed,),
    ).fetchone()
    if row is None:
        return None
    user = get_by_id(conn, row["user_id"])
    last_seen = from_db_time(row["last_seen_at"])
    idle = timedelta(hours=float(settings.get(conn, "session_idle_hours")))
    expired = (
        now >= from_db_time(row["expires_at"])
        or user is None
        or user.status != "active"
        or (now - last_seen >= idle and not _has_open_attempt(conn, user.id))
    )
    if expired:
        with transaction(conn):
            delete_hash(conn, hashed)
        return None
    assert user is not None
    if now - last_seen >= REFRESH_EVERY:
        with transaction(conn):
            conn.execute(
                "UPDATE session SET last_seen_at = ? WHERE token_hash = ?",
                (to_db_time(now), hashed),
            )
    return Session(token_hash=hashed, user=user, csrf=row["csrf"])


def delete_hash(conn: Connection, hashed: str) -> None:
    conn.execute("DELETE FROM session WHERE token_hash = ?", (hashed,))


def delete(conn: Connection, token: str) -> None:
    delete_hash(conn, token_hash(token))


def revoke_all(conn: Connection, user_id: int, *, keep: str | None = None) -> None:
    """End every session of ``user_id``, except the one with token ``keep``."""
    if keep is None:
        conn.execute("DELETE FROM session WHERE user_id = ?", (user_id,))
    else:
        conn.execute(
            "DELETE FROM session WHERE user_id = ? AND token_hash <> ?",
            (user_id, token_hash(keep)),
        )
