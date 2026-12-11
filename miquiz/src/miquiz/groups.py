"""Groups: a named set of students, with an optional registration code
(design §5.5). Every function that changes anything runs inside the caller's
transaction and writes one audit row per change, so the log and the data can
never disagree.
"""

from __future__ import annotations

import re
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime

from miquiz import audit, claims, settings
from miquiz.db import Connection

MAX_NAME = 60
MAX_DESCRIPTION = 500
_CODE = re.compile(r"^[A-Za-z0-9_-]{4,32}$")


class GroupError(ValueError):
    """The change was refused; the message is shown to the admin."""


@dataclass(frozen=True)
class Group:
    id: int
    name: str
    description: str
    reg_code: str | None
    students: int


@dataclass(frozen=True)
class Member:
    id: int
    name: str
    email: str
    status: str


@dataclass(frozen=True)
class DeleteImpact:
    members: int
    assignments: int


def _clean_name(raw: str) -> str:
    name = raw.strip()
    if not name:
        raise GroupError("The group needs a name.")
    if len(name) > MAX_NAME:
        raise GroupError(f"The group name is longer than {MAX_NAME} characters.")
    if any(ord(c) < 32 or ord(c) == 127 for c in name):
        raise GroupError("The group name contains a control character.")
    return name


def _clean_description(raw: str) -> str:
    text = raw.strip()
    if len(text) > MAX_DESCRIPTION:
        raise GroupError(
            f"The description is longer than {MAX_DESCRIPTION} characters."
        )
    return text


_SELECT = (
    "SELECT g.id, g.name, g.description, g.reg_code,"
    " (SELECT count(*) FROM grp_member m WHERE m.grp_id = g.id) AS students FROM grp g"
)


def _group(row: sqlite3.Row | None) -> Group | None:
    if row is None:
        return None
    return Group(
        row["id"], row["name"], row["description"], row["reg_code"], row["students"]
    )


def get(conn: Connection, group_id: int) -> Group | None:
    return _group(conn.execute(_SELECT + " WHERE g.id = ?", (group_id,)).fetchone())


def list_groups(conn: Connection) -> list[Group]:
    rows = conn.execute(_SELECT + " ORDER BY fold(g.name), g.id").fetchall()
    return [g for g in map(_group, rows) if g is not None]


def members(conn: Connection, group_id: int) -> list[Member]:
    rows = conn.execute(
        "SELECT u.id, u.name, u.email, u.status FROM grp_member m JOIN user u ON u.id = m.user_id"
        " WHERE m.grp_id = ? ORDER BY fold(u.name), u.email",
        (group_id,),
    )
    return [Member(r["id"], r["name"], r["email"], r["status"]) for r in rows]


def _require(conn: Connection, group_id: int) -> Group:
    group = get(conn, group_id)
    if group is None:
        raise GroupError("There is no such group.")
    return group


def _name_taken(conn: Connection, name: str, *, except_id: int | None = None) -> bool:
    row = conn.execute(
        "SELECT 1 FROM grp WHERE name = ? AND id IS NOT ?", (name, except_id)
    ).fetchone()  # the column is COLLATE NOCASE
    return row is not None


def create(
    conn: Connection,
    *,
    name: str,
    description: str,
    actor_id: int | None,
    now: datetime,
) -> int:
    clean, text = _clean_name(name), _clean_description(description)
    if _name_taken(conn, clean):
        raise GroupError(f"A group called {clean!r} already exists.")
    cur = conn.execute(
        "INSERT INTO grp (name, description) VALUES (?, ?)", (clean, text)
    )
    assert cur.lastrowid is not None
    audit.record(
        conn,
        at=now,
        actor_id=actor_id,
        action="group.create",
        target=f"group:{cur.lastrowid}",
        detail={"name": clean},
    )
    return cur.lastrowid


def update(
    conn: Connection,
    group_id: int,
    *,
    name: str,
    description: str,
    actor_id: int | None,
    now: datetime,
) -> None:
    _require(conn, group_id)
    clean, text = _clean_name(name), _clean_description(description)
    if _name_taken(conn, clean, except_id=group_id):
        raise GroupError(f"A group called {clean!r} already exists.")
    conn.execute(
        "UPDATE grp SET name = ?, description = ? WHERE id = ?", (clean, text, group_id)
    )
    audit.record(
        conn,
        at=now,
        actor_id=actor_id,
        action="group.update",
        target=f"group:{group_id}",
        detail={"name": clean},
    )


# --- registration codes ------------------------------------------------------------------------


def set_reg_code(
    conn: Connection,
    group_id: int,
    code: str | None,
    *,
    actor_id: int | None,
    now: datetime,
) -> str | None:
    """Set the code (or clear it with None). The audit row never holds the code."""
    return _store_code(
        conn, group_id, code, "clear" if code is None else "set", actor_id, now
    )


def regenerate_reg_code(
    conn: Connection, group_id: int, *, actor_id: int | None, now: datetime
) -> str:
    for _ in range(10):
        code = "".join(secrets.choice(claims.ALPHABET) for _ in range(claims.LENGTH))
        try:
            stored = _store_code(conn, group_id, code, "regenerate", actor_id, now)
        except GroupError as exc:
            if "already" in str(exc):
                continue  # a 1-in-10^12 collision with another group's code
            raise
        assert stored is not None
        return stored
    raise GroupError("Could not make a free code; try again.")  # pragma: no cover


def _store_code(
    conn: Connection,
    group_id: int,
    code: str | None,
    change: str,
    actor_id: int | None,
    now: datetime,
) -> str | None:
    _require(conn, group_id)
    clean = None if code is None else code.strip()
    if clean is not None and not _CODE.match(clean):
        raise GroupError(
            "A registration code is 4 to 32 characters: letters, digits, '-' and '_'."
        )
    try:
        conn.execute("UPDATE grp SET reg_code = ? WHERE id = ?", (clean, group_id))
    except sqlite3.IntegrityError:
        raise GroupError(
            "That registration code is already used by another group."
        ) from None
    audit.record(
        conn,
        at=now,
        actor_id=actor_id,
        action="group.code",
        target=f"group:{group_id}",
        detail={"change": change},
    )
    return clean


# --- members ---------------------------------------------------------------------------------------


def add_members(
    conn: Connection,
    group_id: int,
    user_ids: list[int],
    *,
    actor_id: int | None,
    now: datetime,
) -> int:
    """Add students (never admins) who are not in the group yet; return how many."""
    _require(conn, group_id)
    added = 0
    for user_id in dict.fromkeys(user_ids):
        row = conn.execute("SELECT role FROM user WHERE id = ?", (user_id,)).fetchone()
        if row is None or row["role"] != "student":
            continue
        cur = conn.execute(
            "INSERT OR IGNORE INTO grp_member (grp_id, user_id) VALUES (?, ?)",
            (group_id, user_id),
        )
        if cur.rowcount:
            added += 1
            audit.record(
                conn,
                at=now,
                actor_id=actor_id,
                action="group.add_member",
                target=f"user:{user_id}",
                detail={"group_id": group_id},
            )
    return added


def remove_members(
    conn: Connection,
    group_id: int,
    user_ids: list[int],
    *,
    actor_id: int | None,
    now: datetime,
) -> int:
    _require(conn, group_id)
    removed = 0
    for user_id in dict.fromkeys(user_ids):
        cur = conn.execute(
            "DELETE FROM grp_member WHERE grp_id = ? AND user_id = ?",
            (group_id, user_id),
        )
        if cur.rowcount:
            removed += 1
            audit.record(
                conn,
                at=now,
                actor_id=actor_id,
                action="group.remove_member",
                target=f"user:{user_id}",
                detail={"group_id": group_id},
            )
    return removed


# --- delete ---------------------------------------------------------------------------------------------


def delete_impact(conn: Connection, group_id: int) -> DeleteImpact:
    """What deleting would remove, for the confirmation page."""
    members_ = conn.execute(
        "SELECT count(*) FROM grp_member WHERE grp_id = ?", (group_id,)
    ).fetchone()[0]
    assignments = conn.execute(
        "SELECT count(*) FROM assignment WHERE scope = 'group' AND target_id = ?",
        (group_id,),
    ).fetchone()[0]
    return DeleteImpact(members=int(members_), assignments=int(assignments))


def delete(
    conn: Connection, group_id: int, *, actor_id: int | None, now: datetime
) -> DeleteImpact:
    """Delete the group, its memberships and its assignments. Students, their
    own assignments and their attempts are untouched (design §5.5)."""
    group = _require(conn, group_id)
    if settings.get(conn, "default_group_id") == group_id:
        raise GroupError(
            "This is the default group for self-registration. Choose another "
            "default in Settings first."
        )
    impact = delete_impact(conn, group_id)
    # assignment.target_id is a user id or a group id, so it has no foreign
    # key and is cleaned up here. Memberships go with the group (ON DELETE CASCADE).
    conn.execute(
        "DELETE FROM assignment WHERE scope = 'group' AND target_id = ?", (group_id,)
    )
    conn.execute("DELETE FROM grp WHERE id = ?", (group_id,))
    audit.record(
        conn,
        at=now,
        actor_id=actor_id,
        action="group.delete",
        target=f"group:{group_id}",
        detail={
            "name": group.name,
            "members": impact.members,
            "assignments": impact.assignments,
        },
    )
    return impact


def candidates(conn: Connection, group_id: int, limit: int) -> list[Member]:
    """Students who are not in the group yet, for the "add members" picker."""
    rows = conn.execute(
        "SELECT u.id, u.name, u.email, u.status FROM user u WHERE u.role = 'student'"
        " AND NOT EXISTS (SELECT 1 FROM grp_member m WHERE m.grp_id = ? AND m.user_id = u.id)"
        " ORDER BY fold(u.name), u.email LIMIT ?",
        (group_id, limit),
    )
    return [Member(r["id"], r["name"], r["email"], r["status"]) for r in rows]
