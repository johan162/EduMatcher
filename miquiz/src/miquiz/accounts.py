"""Account operations that touch several tables: users, sessions, lockouts and
the audit log. Each runs inside the caller's transaction."""

from __future__ import annotations

from datetime import datetime

from miquiz import audit, sessions, throttle
from miquiz.db import Connection
from miquiz.passwords import check_policy, hash_password, temporary_password
from miquiz.repo import users


class AccountError(ValueError):
    """The operation was refused; the message says why."""


def create_admin(
    conn: Connection,
    *,
    email: str,
    name: str,
    password: str,
    actor_id: int | None,
    now: datetime,
) -> int:
    """Create an active admin. Raises AccountError, InvalidEmail or
    PasswordPolicyError (all ValueError) with a message for the user."""
    address = users.normalise_email(email)
    if not name.strip():
        raise AccountError("the name must not be empty")
    check_policy(password, address)
    if users.get_by_email(conn, address) is not None:
        raise AccountError(f"a user with e-mail {address} already exists")
    user_id = users.create(
        conn,
        email=address,
        name=name.strip(),
        role="admin",
        status="active",
        password_hash=hash_password(password),
        created_by=actor_id,
        now=now,
    )
    audit.record(
        conn,
        at=now,
        actor_id=actor_id,
        action="user.create",
        target=f"user:{user_id}",
        detail={"role": "admin"},
    )
    return user_id


def reset_password(
    conn: Connection,
    user_id: int,
    *,
    actor_id: int | None,
    now: datetime,
    password: str | None = None,
    password_hash: str | None = None,
) -> str:
    """Set a new password the user must change at the next login.

    Generates a temporary password unless ``password`` is given (the CLI's
    last resort). Revokes all of the user's sessions and clears their login
    lockouts. Returns the password that was set, to show once.

    Hashing takes about 50 ms, and the write lock is held meanwhile. A bulk
    reset therefore hashes first, with no lock held, and passes the result in
    ``password_hash`` (with its ``password``) so only the quick writes happen
    inside the transaction.
    """
    user = users.get_by_id(conn, user_id)
    if user is None:
        raise AccountError(f"no user with id {user_id}")
    new = temporary_password() if password is None else password
    if password is not None and password_hash is None:
        check_policy(new, user.email)
    users.set_password(
        conn, user.id, password_hash or hash_password(new), must_change=True
    )
    sessions.revoke_all(conn, user.id)
    throttle.clear_email(conn, user.email)
    audit.record(
        conn,
        at=now,
        actor_id=actor_id,
        action="user.reset_password",
        target=f"user:{user.id}",
        detail={},
    )
    return new


def change_password(
    conn: Connection, user: users.User, new_password: str, *, keep_token: str
) -> None:
    """The user's own change: policy, new hash, flag cleared, other sessions ended."""
    check_policy(new_password, user.email)
    users.set_password(conn, user.id, hash_password(new_password), must_change=False)
    sessions.revoke_all(conn, user.id, keep=keep_token)
