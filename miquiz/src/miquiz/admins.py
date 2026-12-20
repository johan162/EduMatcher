"""Admin accounts (design §5.3, §10.1).

All admins are equal (D9). Two rules keep the school from locking itself out:
nobody can disable themselves, and the last active admin can never be
disabled. A lost admin password is reset by another admin; if there is none,
``miquiz-admin reset-password`` is the last resort.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from miquiz import accounts, audit, sessions
from miquiz.db import Connection
from miquiz.passwords import (
    PasswordPolicyError,
    check_policy,
    hash_password,
    temporary_password,
)
from miquiz.repo import users
from miquiz.repo.users import InvalidEmail, normalise_email


class AdminError(ValueError):
    """The change was refused; the message is shown to the admin."""


@dataclass(frozen=True)
class AdminRow:
    id: int
    name: str
    email: str
    status: str
    is_last_active: bool  # the only active admin: cannot be disabled


@dataclass(frozen=True)
class NewAdmin:
    user_id: int
    password: str  # temporary, shown once


@dataclass(frozen=True)
class IssuedAdmin:
    user_id: int
    email: str
    password: str


def _active_admins(conn: Connection) -> int:
    return int(
        conn.execute(
            "SELECT count(*) FROM user WHERE role = 'admin' AND status = 'active'"
        ).fetchone()[0]
    )


def list_admins(conn: Connection) -> list[AdminRow]:
    only_one = _active_admins(conn) == 1
    rows = conn.execute(
        "SELECT id, name, email, status FROM user WHERE role = 'admin' ORDER BY fold(name), id"
    )
    return [
        AdminRow(
            r["id"],
            r["name"],
            r["email"],
            r["status"],
            only_one and r["status"] == "active",
        )
        for r in rows
    ]


def _admin(conn: Connection, user_id: int) -> users.User:
    user = users.get_by_id(conn, user_id)
    if user is None or user.role != "admin":
        raise AdminError("There is no such admin.")
    return user


def add_admin(
    conn: Connection,
    *,
    name: str,
    email: str,
    password: str | None = None,
    actor_id: int,
    now: datetime,
) -> NewAdmin:
    """Add an admin with a temporary password they must change at first sign-in."""
    clean_name = name.strip()
    if not clean_name:
        raise AdminError("The admin needs a name.")
    try:
        address = normalise_email(email)
    except InvalidEmail:
        raise AdminError("That is not a valid e-mail address.") from None
    if users.get_by_email(conn, address) is not None:
        raise AdminError("A user with that e-mail address already exists.")
    temporary = temporary_password() if password is None else password
    if password is not None:
        try:
            check_policy(temporary, address)
        except PasswordPolicyError as exc:
            raise AdminError(str(exc)) from None
    user_id = users.create(
        conn,
        email=address,
        name=clean_name,
        role="admin",
        status="active",
        password_hash=hash_password(temporary),
        created_by=actor_id,
        now=now,
    )
    conn.execute("UPDATE user SET must_change_password = 1 WHERE id = ?", (user_id,))
    audit.record(
        conn,
        at=now,
        actor_id=actor_id,
        action="user.create",
        target=f"user:{user_id}",
        detail={"role": "admin"},
    )
    return NewAdmin(user_id=user_id, password=temporary)


def reset_admin_password(
    conn: Connection, user_id: int, *, actor_id: int, now: datetime
) -> IssuedAdmin:
    user = _admin(conn, user_id)
    if user_id == actor_id:
        raise AdminError(
            "You cannot reset your own password here. Use Change password in your account menu."
        )
    password = accounts.reset_password(conn, user_id, actor_id=actor_id, now=now)
    return IssuedAdmin(user_id=user_id, email=user.email, password=password)


def set_admin_enabled(
    conn: Connection, user_id: int, *, enabled: bool, actor_id: int, now: datetime
) -> None:
    user = _admin(conn, user_id)
    if not enabled and user_id == actor_id:
        raise AdminError("You cannot disable yourself.")
    if enabled and user.status == "active":
        return
    if not enabled and user.status == "disabled":
        return
    if not enabled and user.status == "active" and _active_admins(conn) <= 1:
        raise AdminError(
            "This is the last active admin; the school would be locked out."
        )
    new = "active" if enabled else "disabled"
    conn.execute("UPDATE user SET status = ? WHERE id = ?", (new, user_id))
    if not enabled:
        sessions.revoke_all(conn, user_id)
    audit.record(
        conn,
        at=now,
        actor_id=actor_id,
        action="user.enable" if enabled else "user.disable",
        target=f"user:{user_id}",
        detail={"role": "admin", "from": user.status, "to": new},
    )
