"""What the "Exam profiles" section of the group and student pages shows
(design §6.2, §10.1). Kept apart from the route modules, which both use it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from miquiz import assignments, attempts, profile_store, results, timefmt
from miquiz.db import Connection
from miquiz.profiles import Kind, Scope

KINDS: tuple[Kind, ...] = ("practice", "real")


@dataclass(frozen=True)
class KindPanel:
    kind: Kind
    current: assignments.TargetAssignment | None
    profiles: list[profile_store.StoredProfile]
    window: str  # the current window as text in the school zone, or ""
    values: dict[str, str]  # datetime-local values to pre-fill


def panels(conn: Connection, scope: Scope, target_id: int) -> dict[str, Any]:
    zone = timefmt.get_zone(conn)
    mine = {a.kind: a for a in assignments.of_target(conn, scope, target_id)}
    out: list[KindPanel] = []
    for kind in KINDS:
        current = mine.get(kind)
        window = ""
        values = {"opens": "", "closes": ""}
        if current is not None and (current.opens_at or current.closes_at):
            window = (
                f"{timefmt.fmt(current.opens_at, zone)} to "
                f"{timefmt.fmt(current.closes_at, zone)}"
            )
            if current.opens_at:
                values["opens"] = timefmt.local_input_value(current.opens_at, zone)
            if current.closes_at:
                values["closes"] = timefmt.local_input_value(current.closes_at, zone)
        out.append(
            KindPanel(
                kind,
                current,
                profile_store.all_profiles(conn, kind=kind, live_only=True),
                window,
                values,
            )
        )
    return {"panels": out, "zone": str(zone)}


@dataclass(frozen=True)
class Resolved:
    """How one kind resolves for a student, ready to show."""

    kind: Kind
    profile_id: int | None
    profile_name: str
    origin: str  # "Own assignment", "Group 3A", "Default", or "" (shown as is)
    conflicts: list[str]  # "G1: Practice A" for each disagreeing group, newest first


def _group_name(conn: Connection, gid: int) -> str:
    row = conn.execute("SELECT name FROM grp WHERE id = ?", (gid,)).fetchone()
    return str(row[0]) if row else f"#{gid}"


def _profile_name(conn: Connection, pid: int) -> str:
    stored = profile_store.get(conn, pid)
    return stored.name if stored else f"#{pid}"


def student_view(conn: Connection, student_id: int) -> dict[str, Any]:
    resolved: list[Resolved] = []
    progress = None
    zone = timefmt.get_zone(conn)
    for kind in KINDS:
        res = assignments.resolve(conn, student_id, kind)
        if res is None:
            resolved.append(Resolved(kind, None, "", "", []))
            continue
        origin = {"student": "Own assignment", "default": "Default"}.get(res.origin, "")
        if res.origin == "group" and res.assignment is not None:
            origin = f"Group {_group_name(conn, res.assignment.target_id)}"
        conflicts = [
            f"{_group_name(conn, c.target_id)}: {_profile_name(conn, c.profile_id)}"
            for c in res.conflicts
        ]
        resolved.append(
            Resolved(
                kind,
                res.profile_id,
                _profile_name(conn, res.profile_id),
                origin,
                conflicts,
            )
        )
        if kind == "real":
            stored = profile_store.get(conn, res.profile_id)
            if stored is not None:
                progress = assignments.practice_progress(
                    conn, student_id, stored.profile
                )
    return {
        **panels(conn, "student", student_id),
        "resolved": resolved,
        "progress": progress,
        "grants": assignments.grants_for(conn, student_id),
        "grantable": profile_store.all_profiles(conn, live_only=True),
        "attempt_rows": [
            (timefmt.fmt(a.started_at, zone), a, results.percent_text(a))
            for a in attempts.of_student(conn, student_id)
        ],
    }
