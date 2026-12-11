"""Assignments, profile resolution and grants (design §6.2, §6.4; workplan MQ8).

An assignment gives a student or a group one profile per kind, with an
optional exam window for real exams. There is at most one per (scope,
target, kind): assigning again replaces it and counts as the newest, which
is what decides a conflict between two of a student's groups (Q3).

``resolve`` gathers a student's own and group assignments and the defaults
and hands them to the pure ``profiles.resolve``. Grants give one student
extra attempts on one profile. Every change runs in the caller's transaction
and writes one audit row per target.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from miquiz import audit, eligibility, groups, profile_store
from miquiz.db import Connection, from_db_time, to_db_time
from miquiz.profiles import (
    Assignment,
    Kind,
    Profile,
    Resolution,
    Scope,
    resolve as pure_resolve,
)
from miquiz.students import only_students

MAX_EXTRA = 100
MAX_REASON = 200


class AssignmentError(ValueError):
    """The change was refused; the message is shown to the admin."""


def _time(text: str | None) -> datetime | None:
    return None if text is None else from_db_time(text)


def _assignment(row: sqlite3.Row) -> Assignment:
    return Assignment(
        id=row["id"],
        scope=row["scope"],
        target_id=row["target_id"],
        kind=row["kind"],
        profile_id=row["profile_id"],
        created_at=from_db_time(row["created_at"]),
        opens_at=_time(row["opens_at"]),
        closes_at=_time(row["closes_at"]),
    )


_COLUMNS = "id, scope, target_id, kind, profile_id, opens_at, closes_at, created_at"


# --- changing ------------------------------------------------------------------------------------


def _live_profile(
    conn: Connection, profile_id: int, kind: Kind
) -> profile_store.StoredProfile:
    stored = profile_store.get(conn, profile_id)
    if stored is None:
        raise AssignmentError("There is no profile with that id.")
    if stored.archived:
        raise AssignmentError(f"{stored.name} is archived and cannot be assigned.")
    if stored.kind != kind:
        raise AssignmentError(
            f"{stored.name} is a {stored.kind} profile, not a {kind} profile."
        )
    return stored


def assign(
    conn: Connection,
    *,
    scope: Scope,
    target_ids: list[int],
    kind: Kind,
    profile_id: int,
    actor_id: int | None,
    now: datetime,
    opens_at: datetime | None = None,
    closes_at: datetime | None = None,
) -> int:
    """Give each target ``profile_id`` for ``kind``, replacing what it had.

    Student targets that are not students (an admin's id) are skipped. A
    window is for real exams only and must open before it closes. Returns how
    many targets were assigned.
    """
    _live_profile(conn, profile_id, kind)
    if kind == "practice" and (opens_at or closes_at):
        raise AssignmentError("An exam window is for real exams only.")
    if opens_at and closes_at and opens_at >= closes_at:
        raise AssignmentError("The window must open before it closes.")
    if scope == "student":
        targets = only_students(conn, target_ids)
    else:
        targets = [g for g in dict.fromkeys(target_ids) if groups.get(conn, g)]
    for target in targets:
        conn.execute(
            "INSERT INTO assignment (scope, target_id, kind, profile_id, opens_at,"
            " closes_at, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (scope, target_id, kind) DO UPDATE SET"
            " profile_id = excluded.profile_id, opens_at = excluded.opens_at,"
            " closes_at = excluded.closes_at, created_by = excluded.created_by,"
            " created_at = excluded.created_at",
            (
                scope,
                target,
                kind,
                profile_id,
                None if opens_at is None else to_db_time(opens_at),
                None if closes_at is None else to_db_time(closes_at),
                actor_id,
                to_db_time(now),
            ),
        )
        audit.record(
            conn,
            at=now,
            actor_id=actor_id,
            action="assignment.set",
            target=f"{'user' if scope == 'student' else 'group'}:{target}",
            detail={
                "kind": kind,
                "profile": profile_id,
                "opens_at": None if opens_at is None else to_db_time(opens_at),
                "closes_at": None if closes_at is None else to_db_time(closes_at),
            },
        )
    return len(targets)


def unassign(
    conn: Connection,
    *,
    scope: Scope,
    target_id: int,
    kind: Kind,
    actor_id: int | None,
    now: datetime,
) -> bool:
    cur = conn.execute(
        "DELETE FROM assignment WHERE scope = ? AND target_id = ? AND kind = ?",
        (scope, target_id, kind),
    )
    if cur.rowcount:
        audit.record(
            conn,
            at=now,
            actor_id=actor_id,
            action="assignment.remove",
            target=f"{'user' if scope == 'student' else 'group'}:{target_id}",
            detail={"kind": kind},
        )
    return bool(cur.rowcount)


# --- reading ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class TargetAssignment:
    """One assignment of a student or group, for its page."""

    kind: Kind
    profile_id: int
    profile_name: str
    opens_at: datetime | None
    closes_at: datetime | None


def of_target(conn: Connection, scope: Scope, target_id: int) -> list[TargetAssignment]:
    rows = conn.execute(
        "SELECT a.kind, a.profile_id, p.name, a.opens_at, a.closes_at"
        " FROM assignment a JOIN profile p ON p.id = a.profile_id"
        " WHERE a.scope = ? AND a.target_id = ? ORDER BY a.kind",
        (scope, target_id),
    )
    return [TargetAssignment(r[0], r[1], r[2], _time(r[3]), _time(r[4])) for r in rows]


def _group_ids(conn: Connection, student_id: int) -> list[int]:
    return [
        r[0]
        for r in conn.execute(
            "SELECT grp_id FROM grp_member WHERE user_id = ?", (student_id,)
        )
    ]


def _relevant(
    conn: Connection, student_id: int, group_ids: list[int]
) -> list[Assignment]:
    marks = ",".join("?" for _ in group_ids)
    sql = (
        f"SELECT {_COLUMNS} FROM assignment WHERE (scope = 'student' AND target_id = ?)"
    )
    if group_ids:
        sql += f" OR (scope = 'group' AND target_id IN ({marks}))"
    return [_assignment(r) for r in conn.execute(sql, [student_id, *group_ids])]


def resolve(conn: Connection, student_id: int, kind: Kind) -> Resolution | None:
    """The profile this student gets for ``kind`` and where it came from."""
    group_ids = _group_ids(conn, student_id)
    return pure_resolve(
        kind,
        student_id,
        group_ids,
        _relevant(conn, student_id, group_ids),
        profile_store.defaults(conn)[kind],
    )


def resolve_all(conn: Connection, kind: Kind) -> dict[int, Resolution | None]:
    """``resolve`` for every student at once (one query per table)."""
    memberships: dict[int, list[int]] = {}
    for gid, uid in conn.execute("SELECT grp_id, user_id FROM grp_member"):
        memberships.setdefault(uid, []).append(gid)
    every = [
        _assignment(r)
        for r in conn.execute(
            f"SELECT {_COLUMNS} FROM assignment WHERE kind = ?", (kind,)
        )
    ]
    default = profile_store.defaults(conn)[kind]
    return {
        uid: pure_resolve(kind, uid, memberships.get(uid, []), every, default)
        for (uid,) in conn.execute("SELECT id FROM user WHERE role = 'student'")
    }


def prerequisite_gaps(conn: Connection, real_profile_id: int) -> int:
    """Students who get this real profile but not its prerequisite practice
    profile: they cannot meet its practice minimum without another
    assignment (design §6.1, the editor's warning)."""
    stored = profile_store.get(conn, real_profile_id)
    if stored is None:
        return 0
    prerequisite = stored.profile.prerequisite_practice_profile_id
    if prerequisite is None:
        return 0
    real = resolve_all(conn, "real")
    practice = resolve_all(conn, "practice")
    gaps = 0
    for uid, res in real.items():
        if res is None or res.profile_id != real_profile_id:
            continue
        got = practice.get(uid)
        if got is None or got.profile_id != prerequisite:
            gaps += 1
    return gaps


def conflicted_students(conn: Connection) -> int:
    """Students whose groups disagree for some kind with no own assignment
    to settle it (Q3), for the dashboard (MQ11)."""
    kinds: tuple[Kind, ...] = ("practice", "real")
    return len(
        {
            uid
            for kind in kinds
            for uid, res in resolve_all(conn, kind).items()
            if res is not None and res.conflicts
        }
    )


@dataclass(frozen=True)
class Progress:
    """The practice minimum of a real profile, counted on its prerequisite."""

    profile_id: int
    profile_name: str
    done: int
    needed: int
    passed: bool
    pass_required: bool


def practice_progress(
    conn: Connection, student_id: int, real: Profile
) -> Progress | None:
    """Submitted, non-void attempts on the prerequisite (D32); None if the
    real profile has no prerequisite."""
    pid = real.prerequisite_practice_profile_id
    if pid is None:
        return None
    stored = profile_store.get(conn, pid)
    row = conn.execute(
        "SELECT count(*), coalesce(max(passed), 0) FROM attempt"
        " WHERE user_id = ? AND profile_id = ? AND kind = 'practice'"
        " AND status = 'submitted'",
        (student_id, pid),
    ).fetchone()
    return Progress(
        pid,
        stored.name if stored else f"#{pid}",
        int(row[0]),
        real.min_practice_attempts,
        bool(row[1]),
        real.require_practice_pass,
    )


# --- grants ------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class GrantView:
    id: int
    profile_id: int
    profile_name: str
    kind: Kind
    extra: int
    reason: str
    granted_at: datetime


def grant(
    conn: Connection,
    user_ids: Iterable[int],
    *,
    profile_id: int,
    extra: int,
    reason: str,
    actor_id: int | None,
    now: datetime,
) -> int:
    """Give each student ``extra`` more attempts on one profile (§6.4)."""
    if not 1 <= extra <= MAX_EXTRA:
        raise AssignmentError(f"Extra attempts are 1 to {MAX_EXTRA}.")
    stored = profile_store.get(conn, profile_id)
    if stored is None:
        raise AssignmentError("There is no profile with that id.")
    if stored.archived:
        raise AssignmentError(f"{stored.name} is archived.")
    note = reason.strip()[:MAX_REASON]
    targets = only_students(conn, list(user_ids))
    for uid in targets:
        conn.execute(
            "INSERT INTO grant_ (user_id, kind, profile_id, extra, reason, granted_by,"
            " granted_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (uid, stored.kind, profile_id, extra, note, actor_id, to_db_time(now)),
        )
        audit.record(
            conn,
            at=now,
            actor_id=actor_id,
            action="grant.create",
            target=f"user:{uid}",
            detail={"profile": profile_id, "kind": stored.kind, "extra": extra},
        )
    return len(targets)


def grants_for(conn: Connection, user_id: int) -> list[GrantView]:
    rows = conn.execute(
        "SELECT g.id, g.profile_id, p.name, g.kind, g.extra, g.reason, g.granted_at"
        " FROM grant_ g JOIN profile p ON p.id = g.profile_id"
        " WHERE g.user_id = ? ORDER BY g.granted_at, g.id",
        (user_id,),
    )
    return [
        GrantView(r[0], r[1], r[2], r[3], r[4], r[5], from_db_time(r[6])) for r in rows
    ]


def eligibility_grants(conn: Connection, user_id: int) -> list[eligibility.Grant]:
    return [
        eligibility.Grant(g.profile_id, g.kind, g.extra)
        for g in grants_for(conn, user_id)
    ]
