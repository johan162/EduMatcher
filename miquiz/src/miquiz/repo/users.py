"""The ``user`` table."""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime

from miquiz.db import Connection, to_db_time

# The display choices a user can store (design §13). NULL means "never chose",
# which lets the browser's own saved choice win until they do.
THEMES = ("system", "light", "dark")
FONT_SIZES = ("XS", "S", "M", "L", "XL", "XXL", "XXXL")

# Deliberately loose: the address is a login name here, never mailed to.
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MAX_EMAIL = 254


class InvalidEmail(ValueError):
    pass


@dataclass(frozen=True)
class User:
    id: int
    email: str
    name: str
    role: str
    status: str
    password_hash: str | None
    must_change_password: bool
    theme: str | None
    font_size: str | None

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


def normalise_email(raw: str) -> str:
    """Trimmed and lower-cased; raise ``InvalidEmail`` if it is not one."""
    email = raw.strip().lower()
    if len(email) > MAX_EMAIL or not _EMAIL.match(email):
        raise InvalidEmail(f"not a valid e-mail address: {raw.strip()!r}")
    return email


_COLUMNS = (
    "id, email, name, role, status, password_hash, must_change_password,"
    " theme, font_size"
)


def _user(row: sqlite3.Row | None) -> User | None:
    if row is None:
        return None
    return User(
        id=row["id"],
        email=row["email"],
        name=row["name"],
        role=row["role"],
        status=row["status"],
        password_hash=row["password_hash"],
        must_change_password=bool(row["must_change_password"]),
        theme=row["theme"],
        font_size=row["font_size"],
    )


def get_by_id(conn: Connection, user_id: int) -> User | None:
    row = conn.execute(f"SELECT {_COLUMNS} FROM user WHERE id = ?", (user_id,))
    return _user(row.fetchone())


def get_by_email(conn: Connection, email: str) -> User | None:
    # Addresses are stored lower-cased by Python (normalise_email); the
    # column's NOCASE folds only ASCII, so fold the same way here.
    row = conn.execute(
        f"SELECT {_COLUMNS} FROM user WHERE email = ?", (email.strip().lower(),)
    )
    return _user(row.fetchone())


def create(
    conn: Connection,
    *,
    email: str,
    name: str,
    role: str,
    status: str,
    password_hash: str | None,
    created_by: int | None,
    now: datetime,
    claim_code_hash: str | None = None,
) -> int:
    cur = conn.execute(
        "INSERT INTO user (email, name, role, status, password_hash, claim_code_hash,"
        " created_at, created_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            email,
            name,
            role,
            status,
            password_hash,
            claim_code_hash,
            to_db_time(now),
            created_by,
        ),
    )
    assert cur.lastrowid is not None
    return cur.lastrowid


def set_password(
    conn: Connection, user_id: int, password_hash: str, *, must_change: bool
) -> None:
    """Store a new password hash.

    An unclaimed account that gets a password (an admin's temporary one) is
    from then on active, and its claim code is void. Both happen in this one
    statement because the table forbids an active account without a password
    and an unclaimed one with a password, so there is no valid state in between.
    """
    conn.execute(
        "UPDATE user SET password_hash = ?, must_change_password = ?,"
        " claim_code_hash = NULL,"
        " status = CASE WHEN status = 'unclaimed' THEN 'active' ELSE status END"
        " WHERE id = ?",
        (password_hash, int(must_change), user_id),
    )


def record_login(conn: Connection, user_id: int, now: datetime) -> None:
    conn.execute(
        "UPDATE user SET last_login_at = ? WHERE id = ?", (to_db_time(now), user_id)
    )


def set_preferences(
    conn: Connection,
    user_id: int,
    *,
    theme: str | None,
    font_size: str | None,
) -> None:
    """Store display choices; an argument that is None is left as it is.

    Raises ``ValueError`` for a value outside ``THEMES`` / ``FONT_SIZES``
    before anything is written (the table's CHECK is the second line of
    defence, not the first).
    """
    if theme is not None and theme not in THEMES:
        raise ValueError(f"unknown theme: {theme!r}")
    if font_size is not None and font_size not in FONT_SIZES:
        raise ValueError(f"unknown text size: {font_size!r}")
    conn.execute(
        "UPDATE user SET theme = COALESCE(?, theme),"
        " font_size = COALESCE(?, font_size) WHERE id = ?",
        (theme, font_size, user_id),
    )
