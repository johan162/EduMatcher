"""What the admin dashboard shows: counts, alerts and the latest submissions
(design §10.1).

An alert is a plain value with a ``code`` (stable, for tests), a ``kind``
(how loud), text, and an optional ``href`` to the page that fixes it. The
page links an ``href`` only when its route exists, so a renamed page can
never leave a dead link on the dashboard.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from miquiz import assignments, attempts, profile_store, settings, timefmt
from miquiz.db import Connection, from_db_time, to_db_time


@dataclass(frozen=True)
class Counts:
    active_students: int
    pending_approvals: int
    unclaimed_students: int
    in_progress: int
    attempts_today: int


@dataclass(frozen=True)
class Alert:
    code: str
    kind: str  # "info", "warn" or "bad"
    text: str
    href: str | None = None


@dataclass(frozen=True)
class Submission:
    attempt_id: int
    student: str
    profile: str
    kind: str
    submitted_at: datetime
    passed: bool | None


def _count(conn: Connection, sql: str, params: tuple[object, ...] = ()) -> int:
    return int(conn.execute(sql, params).fetchone()[0])


def counts(conn: Connection, now: datetime, zone: ZoneInfo) -> Counts:
    """The numbers at the top of the dashboard. "Today" is the local day in the
    school's time zone, and void attempts never count (design §6.6)."""
    today = to_db_time(timefmt.start_of_day(now, zone))
    return Counts(
        active_students=_count(
            conn,
            "SELECT count(*) FROM user WHERE role = 'student' AND status = 'active'",
        ),
        pending_approvals=_count(
            conn,
            "SELECT count(*) FROM user WHERE role = 'student' AND status = 'pending'",
        ),
        unclaimed_students=_count(
            conn,
            "SELECT count(*) FROM user WHERE role = 'student' AND status = 'unclaimed'",
        ),
        in_progress=_count(
            conn, "SELECT count(*) FROM attempt WHERE status = 'in_progress'"
        ),
        attempts_today=_count(
            conn,
            "SELECT count(*) FROM attempt WHERE status <> 'void' AND started_at >= ?",
            (today,),
        ),
    )


def alerts(conn: Connection, now: datetime | None = None) -> list[Alert]:
    now = now or datetime.now(UTC)
    found: list[Alert] = []
    pending = _count(
        conn, "SELECT count(*) FROM user WHERE role = 'student' AND status = 'pending'"
    )
    if pending:
        noun = "student is" if pending == 1 else "students are"
        found.append(
            Alert(
                "pending_approvals",
                "warn",
                f"{pending} {noun} waiting for approval.",
                "/admin/students?status=pending",
            )
        )
    without_code = (
        _count(
            conn,
            "SELECT count(*) FROM user WHERE role = 'student'"
            " AND status = 'unclaimed' AND claim_code_hash IS NULL",
        )
        if settings.get(conn, "require_claim_code")
        else 0
    )
    if without_code:
        noun = "student has" if without_code == 1 else "students have"
        found.append(
            Alert(
                "unclaimed_without_code",
                "warn",
                f"{without_code} unclaimed {noun} no claim code, so they cannot set up "
                "their account. Select them and choose New claim codes.",
                "/admin/students?status=unclaimed",
            )
        )
    if _count(conn, "SELECT count(*) FROM bank_version WHERE active = 1") == 0:
        found.append(
            Alert(
                "no_active_bank",
                "warn",
                "No question bank is active, so no exam can start. Upload one and activate it.",
                "/admin/bank",
            )
        )
    broken = profile_store.unsatisfiable_in_use(conn)
    if broken:
        names = ", ".join(p.name for p in broken)
        found.append(
            Alert(
                "unsatisfiable_profiles",
                "bad",
                f"The active bank cannot satisfy these profiles, so their students cannot start: {names}.",
                "/admin/profiles",
            )
        )
    reused = attempts.reused_recently(conn, now)
    if reused:
        found.append(
            Alert(
                "reused_known",
                "warn",
                f"{reused} real exam{'s' if reused != 1 else ''} in the last two weeks "
                "reused questions the student may know (the pool ran short).",
                "/admin/attempts?kind=real",
            )
        )
    conflicts = assignments.conflicted_students(conn)
    if conflicts:
        found.append(
            Alert(
                "group_conflicts",
                "warn",
                f"{conflicts} student{'s are' if conflicts != 1 else ' is'} in groups "
                "with different profiles; the newest assignment wins. Give them their own.",
                "/admin/students",
            )
        )
    untimed = attempts.long_open_untimed(conn, now)
    if untimed:
        found.append(
            Alert(
                "untimed_open",
                "info",
                f"{untimed} exam{'s' if untimed != 1 else ''} without a time limit "
                f"{'has' if untimed == 1 else 'have'} been open for more than a day.",
                "/admin/attempts?status=in_progress",
            )
        )
    if not settings.is_set(conn, "time_zone"):
        found.append(
            Alert(
                "time_zone_unset",
                "info",
                "The time zone is not set, so times are shown in UTC. Choose your school's zone in Settings.",
                "/admin/settings",
            )
        )
    else:
        try:
            timefmt.zone_from_name(str(settings.get(conn, "time_zone")))
        except ValueError:
            found.append(
                Alert(
                    "time_zone_invalid",
                    "bad",
                    "The saved time zone is not valid, so times are shown in UTC. Choose it again in Settings.",
                    "/admin/settings",
                )
            )
    return found


@dataclass(frozen=True)
class PendingStudent:
    id: int
    name: str
    email: str
    registered_at: datetime


def pending_students(conn: Connection, limit: int = 25) -> list[PendingStudent]:
    """Self-registered students waiting for approval, oldest first (§5.2)."""
    rows = conn.execute(
        "SELECT id, name, email, created_at FROM user"
        " WHERE role = 'student' AND status = 'pending'"
        " ORDER BY created_at, id LIMIT ?",
        (limit,),
    )
    return [
        PendingStudent(r["id"], r["name"], r["email"], from_db_time(r["created_at"]))
        for r in rows
    ]


def latest_submissions(conn: Connection, limit: int = 10) -> list[Submission]:
    rows = conn.execute(
        "SELECT a.id, u.name AS student, p.name AS profile, a.kind, a.submitted_at, a.passed"
        " FROM attempt a JOIN user u ON u.id = a.user_id JOIN profile p ON p.id = a.profile_id"
        " WHERE a.status = 'submitted' ORDER BY a.submitted_at DESC, a.id DESC LIMIT ?",
        (limit,),
    )
    return [
        Submission(
            r["id"],
            r["student"],
            r["profile"],
            r["kind"],
            from_db_time(r["submitted_at"]),
            None if r["passed"] is None else bool(r["passed"]),
        )
        for r in rows
    ]
