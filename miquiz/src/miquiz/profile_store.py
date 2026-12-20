"""Exam profiles in the database (design §6.1; workplan MQ8).

The pure model and its validation are in ``profiles``; this module adds the
rules that need the database or the active bank:

- names are unique (case-insensitive) and the kind is fixed at creation;
- a prerequisite practice profile must exist, be a practice profile and not
  be archived (D32);
- a profile the active bank cannot satisfy cannot be saved; without an
  active bank there is nothing to check against, and the dashboard says so;
- profiles are archived, never deleted, and only while nothing uses them:
  no assignment, not a default, not the prerequisite of a live real profile.

Each change runs in the caller's transaction and writes one audit row.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime

from miquiz import audit, bank, settings
from miquiz.db import Connection, from_db_time, to_db_time
from miquiz.profiles import Kind, Profile
from miquiz.selection import BankView, PoolCheck, check_satisfiable

DEFAULT_KEYS: dict[Kind, str] = {
    "practice": "default_practice_profile_id",
    "real": "default_real_profile_id",
}


class ProfileError(ValueError):
    """The change was refused; the message is shown to the admin."""


@dataclass(frozen=True)
class StoredProfile:
    id: int
    name: str
    kind: Kind
    archived: bool
    profile: Profile
    updated_at: datetime


@dataclass(frozen=True)
class ListRow:
    stored: StoredProfile
    students: int  # student assignments
    groups: int  # group assignments
    default: bool

    @property
    def id(self) -> int:
        return self.stored.id


def _row(r: sqlite3.Row) -> StoredProfile:
    return StoredProfile(
        id=r["id"],
        name=r["name"],
        kind=r["kind"],
        archived=bool(r["archived"]),
        profile=Profile.model_validate_json(r["settings_json"]),
        updated_at=from_db_time(r["updated_at"]),
    )


_SELECT = "SELECT id, name, kind, archived, settings_json, updated_at FROM profile"


def get(conn: Connection, profile_id: int) -> StoredProfile | None:
    row = conn.execute(_SELECT + " WHERE id = ?", (profile_id,)).fetchone()
    return None if row is None else _row(row)


def all_profiles(
    conn: Connection, *, kind: Kind | None = None, live_only: bool = False
) -> list[StoredProfile]:
    """Profiles by kind (practice first), then name."""
    where: list[str] = []
    params: list[object] = []
    if kind is not None:
        where.append("kind = ?")
        params.append(kind)
    if live_only:
        where.append("archived = 0")
    sql = _SELECT + (" WHERE " + " AND ".join(where) if where else "")
    sql += " ORDER BY kind, fold(name), id"
    return [_row(r) for r in conn.execute(sql, params)]


def defaults(conn: Connection) -> dict[Kind, int | None]:
    return {kind: settings.get(conn, key) for kind, key in DEFAULT_KEYS.items()}


def list_rows(conn: Connection) -> list[ListRow]:
    counts: dict[tuple[int, str], int] = {
        (r[0], r[1]): r[2]
        for r in conn.execute(
            "SELECT profile_id, scope, count(*) FROM assignment"
            " GROUP BY profile_id, scope"
        )
    }
    chosen = set(defaults(conn).values())
    return [
        ListRow(
            p,
            counts.get((p.id, "student"), 0),
            counts.get((p.id, "group"), 0),
            p.id in chosen,
        )
        for p in all_profiles(conn)
    ]


# --- the active bank -------------------------------------------------------------------------


def bank_view(conn: Connection, version_id: int) -> BankView | None:
    row = conn.execute(
        "SELECT questions_json FROM bank_version WHERE id = ?", (version_id,)
    ).fetchone()
    return None if row is None else BankView.from_document(json.loads(row[0]))


def active_bank_view(conn: Connection) -> BankView | None:
    """The active bank as selection sees it, or None before the first one."""
    version = bank.active_version(conn)
    if version is None:
        return None
    return BankView.from_document(json.loads(version.questions_json))


def area_choices(
    conn: Connection, extra: tuple[str, ...] = ()
) -> list[tuple[str, str]]:
    """(id, name) of the active bank's areas in book order, then any id in
    ``extra`` the bank does not have (so an editor can still untick it)."""
    version = bank.active_version(conn)
    found: list[tuple[str, str]] = []
    if version is not None:
        doc = json.loads(version.questions_json)
        found = [(str(a["id"]), str(a["name"])) for a in doc["areas"]]
    known = {a for a, _ in found}
    return found + [
        (a, f"{a} (not in the active bank)") for a in extra if a not in known
    ]


def pool_check(conn: Connection, profile: Profile) -> PoolCheck | None:
    """The editor's pool check against the active bank (None without one)."""
    view = active_bank_view(conn)
    return None if view is None else check_satisfiable(view, profile)


# --- saving ------------------------------------------------------------------------------------


def _check_name(conn: Connection, name: str, except_id: int | None) -> None:
    taken = conn.execute(
        "SELECT 1 FROM profile WHERE name = ? AND id IS NOT ?", (name, except_id)
    ).fetchone()
    if taken is not None:
        raise ProfileError(f"A profile called {name!r} already exists.")


def check_prerequisite(conn: Connection, profile: Profile) -> None:
    """The prerequisite must be a live practice profile (D32)."""
    pid = profile.prerequisite_practice_profile_id
    if pid is None:
        return
    other = get(conn, pid)
    if other is None:
        raise ProfileError("The prerequisite names no profile that exists.")
    if other.kind != "practice":
        raise ProfileError("The prerequisite must be a practice profile.")
    if other.archived:
        raise ProfileError(f"The prerequisite {other.name!r} is archived.")


def _check_bank(conn: Connection, profile: Profile) -> None:
    check = pool_check(conn, profile)
    if check is not None and not check.ok:
        raise ProfileError(
            "The active bank cannot satisfy this profile: "
            + " ".join(i.message for i in check.problems)
        )


def check_savable(
    conn: Connection, profile: Profile, *, except_id: int | None = None
) -> None:
    """Every database rule for saving ``profile``; raises ProfileError."""
    _check_name(conn, profile.name, except_id)
    check_prerequisite(conn, profile)
    _check_bank(conn, profile)


def create(
    conn: Connection, profile: Profile, *, actor_id: int | None, now: datetime
) -> int:
    check_savable(conn, profile)
    cur = conn.execute(
        "INSERT INTO profile (name, kind, settings_json, archived, created_at,"
        " updated_at) VALUES (?, ?, ?, 0, ?, ?)",
        (
            profile.name,
            profile.kind,
            profile.model_dump_json(),
            to_db_time(now),
            to_db_time(now),
        ),
    )
    assert cur.lastrowid is not None
    audit.record(
        conn,
        at=now,
        actor_id=actor_id,
        action="profile.create",
        target=f"profile:{cur.lastrowid}",
        detail={"kind": profile.kind},
    )
    return cur.lastrowid


def _require(conn: Connection, profile_id: int) -> StoredProfile:
    stored = get(conn, profile_id)
    if stored is None:
        raise ProfileError("There is no such profile.")
    return stored


def update(
    conn: Connection,
    profile_id: int,
    profile: Profile,
    *,
    actor_id: int | None,
    now: datetime,
) -> None:
    """Replace the settings. Attempts keep the copy they started with (§6.1)."""
    stored = _require(conn, profile_id)
    if stored.archived:
        raise ProfileError("An archived profile cannot be edited; restore it first.")
    if profile.kind != stored.kind:
        raise ProfileError("A profile's kind is fixed when it is created.")
    check_savable(conn, profile, except_id=profile_id)
    conn.execute(
        "UPDATE profile SET name = ?, settings_json = ?, updated_at = ? WHERE id = ?",
        (profile.name, profile.model_dump_json(), to_db_time(now), profile_id),
    )
    audit.record(
        conn,
        at=now,
        actor_id=actor_id,
        action="profile.update",
        target=f"profile:{profile_id}",
        detail={},
    )


# --- archive -------------------------------------------------------------------------------------


def uses(conn: Connection, profile_id: int) -> list[str]:
    """Everything that keeps the profile from being archived, as sentences."""
    found: list[str] = []
    for scope, target, kind in conn.execute(
        "SELECT a.scope, coalesce(g.name, u.name, '#' || a.target_id), a.kind"
        " FROM assignment a"
        " LEFT JOIN grp g ON a.scope = 'group' AND g.id = a.target_id"
        " LEFT JOIN user u ON a.scope = 'student' AND u.id = a.target_id"
        " WHERE a.profile_id = ? ORDER BY a.scope, 2",
        (profile_id,),
    ):
        who = "group" if scope == "group" else "student"
        found.append(f"assigned to the {who} {target} ({kind})")
    for kind, key in DEFAULT_KEYS.items():
        if settings.get(conn, key) == profile_id:
            found.append(f"the default {kind} profile")
    for other in all_profiles(conn, kind="real", live_only=True):
        if other.profile.prerequisite_practice_profile_id == profile_id:
            found.append(f"the practice prerequisite of {other.name}")
    return found


def archive(
    conn: Connection, profile_id: int, *, actor_id: int | None, now: datetime
) -> None:
    stored = _require(conn, profile_id)
    if stored.archived:
        return
    in_use = uses(conn, profile_id)
    if in_use:
        raise ProfileError(f"{stored.name} is still in use: " + "; ".join(in_use) + ".")
    _set_archived(conn, stored, True, actor_id, now)


def unarchive(
    conn: Connection, profile_id: int, *, actor_id: int | None, now: datetime
) -> None:
    stored = _require(conn, profile_id)
    if stored.archived:
        check_prerequisite(conn, stored.profile)
        _set_archived(conn, stored, False, actor_id, now)


def _set_archived(
    conn: Connection,
    stored: StoredProfile,
    archived: bool,
    actor_id: int | None,
    now: datetime,
) -> None:
    conn.execute(
        "UPDATE profile SET archived = ?, updated_at = ? WHERE id = ?",
        (int(archived), to_db_time(now), stored.id),
    )
    audit.record(
        conn,
        at=now,
        actor_id=actor_id,
        action="profile.archive" if archived else "profile.unarchive",
        target=f"profile:{stored.id}",
        detail={},
    )


# --- profiles a bank cannot satisfy ------------------------------------------------------------


def in_use(conn: Connection) -> list[StoredProfile]:
    """Live profiles that some student can get: assigned, or a default."""
    ids = {r[0] for r in conn.execute("SELECT DISTINCT profile_id FROM assignment")}
    ids |= {i for i in defaults(conn).values() if i is not None}
    found = (get(conn, i) for i in sorted(ids))
    return sorted(
        (p for p in found if p is not None and not p.archived),
        key=lambda p: (p.kind, p.name.casefold(), p.id),
    )


def _broken(view: BankView, profiles: list[StoredProfile]) -> list[StoredProfile]:
    return [p for p in profiles if not check_satisfiable(view, p.profile).ok]


def broken_by(conn: Connection, version_id: int) -> list[StoredProfile]:
    """Profiles in use that bank version ``version_id`` could not satisfy:
    what activating it would break (design §6.1)."""
    view = bank_view(conn, version_id)
    return [] if view is None else _broken(view, in_use(conn))


def unsatisfiable_in_use(conn: Connection) -> list[StoredProfile]:
    """Profiles in use that the active bank cannot satisfy (dashboard alert)."""
    used = in_use(conn)
    if not used:
        return []  # nothing to check, and no need to parse the bank
    view = active_bank_view(conn)
    return [] if view is None else _broken(view, used)
