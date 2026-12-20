"""The admin dashboard: counts, alerts and latest submissions (design §10.1)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from miquiz import dashboard
from miquiz.db import Connection, to_db_time, transaction
from miquiz.timefmt import zone_from_name
from tests.conftest import FROZEN_AT
from tests.factories import (
    make_account,
    make_attempt,
    make_bank_version,
    make_profile,
    make_user,
)
from tests.people_helpers import add_setting

NOW = FROZEN_AT  # 2026-12-10 09:00 UTC
UTC_ZONE = zone_from_name("UTC")


def started(db: Connection, attempt_id: int, at: datetime) -> None:
    with transaction(db):
        db.execute(
            "UPDATE attempt SET started_at = ? WHERE id = ?",
            (to_db_time(at), attempt_id),
        )


def test_an_empty_system_has_zero_counts(db: Connection) -> None:
    c = dashboard.counts(db, NOW, UTC_ZONE)
    assert (
        c.active_students,
        c.pending_approvals,
        c.in_progress,
        c.attempts_today,
    ) == (0, 0, 0, 0)


def test_counts_students_by_status_and_ignores_admins(db: Connection) -> None:
    make_user(db, "a@school.se")
    make_user(db, "b@school.se")
    make_user(db, "c@school.se", status="pending")
    make_user(db, "d@school.se", status="disabled")
    make_user(db, "e@school.se", status="unclaimed")
    make_account(db, "t@school.se", role="admin")
    c = dashboard.counts(db, NOW, UTC_ZONE)
    assert (c.active_students, c.pending_approvals, c.unclaimed_students) == (2, 1, 1)


def test_attempts_in_progress_and_today(db: Connection) -> None:
    profile, bank = make_profile(db, "P"), make_bank_version(db)
    open_one = make_attempt(db, make_user(db, "a@school.se"), profile, bank)
    done = make_attempt(
        db, make_user(db, "b@school.se"), profile, bank, status="submitted"
    )
    void = make_attempt(db, make_user(db, "c@school.se"), profile, bank, status="void")
    old = make_attempt(
        db, make_user(db, "d@school.se"), profile, bank, status="submitted"
    )
    started(db, open_one, NOW - timedelta(hours=1))
    started(db, done, NOW - timedelta(hours=8))
    started(db, void, NOW - timedelta(hours=2))
    started(db, old, NOW - timedelta(days=2))
    c = dashboard.counts(db, NOW, UTC_ZONE)
    assert c.in_progress == 1
    assert (
        c.attempts_today == 2
    )  # void attempts do not count; yesterday's does not either


def test_today_means_the_local_day_in_the_schools_zone(db: Connection) -> None:
    stockholm = zone_from_name("Europe/Stockholm")
    attempt = make_attempt(
        db,
        make_user(db, "a@school.se"),
        make_profile(db, "P"),
        make_bank_version(db),
        status="submitted",
    )
    late = datetime(2026, 12, 10, 22, 30, tzinfo=UTC)  # 23:30 in Stockholm on the 10th
    started(db, attempt, late)
    just_after_midnight_local = datetime(
        2026, 12, 10, 23, 5, tzinfo=UTC
    )  # 00:05 on the 11th
    assert (
        dashboard.counts(db, late + timedelta(minutes=10), stockholm).attempts_today
        == 1
    )
    assert (
        dashboard.counts(db, just_after_midnight_local, stockholm).attempts_today == 0
    )
    assert dashboard.counts(db, just_after_midnight_local, UTC_ZONE).attempts_today == 1


# --- alerts ---------------------------------------------------------------------------------------


def kinds(db: Connection) -> list[str]:
    return [a.code for a in dashboard.alerts(db)]


def test_a_fresh_install_asks_for_a_bank_and_a_time_zone(db: Connection) -> None:
    assert kinds(db) == ["no_active_bank", "time_zone_unset"]


def test_pending_approvals_come_first_with_a_filtered_link(db: Connection) -> None:
    make_user(db, "p@school.se", status="pending")
    make_user(db, "q@school.se", status="pending")
    first = dashboard.alerts(db)[0]
    assert (
        first.code == "pending_approvals"
        and first.href == "/admin/students?status=pending"
    )
    assert "2 students" in first.text and first.kind == "warn"


def test_one_pending_student_reads_naturally(db: Connection) -> None:
    make_user(db, "p@school.se", status="pending")
    assert "1 student " in dashboard.alerts(db)[0].text


def test_an_active_bank_removes_that_alert(db: Connection) -> None:
    make_bank_version(db, active=1)
    assert "no_active_bank" not in kinds(db)


def test_a_saved_time_zone_removes_that_alert(db: Connection) -> None:
    add_setting(db, "time_zone", "Europe/Stockholm")
    assert "time_zone_unset" not in kinds(db)


def test_a_saved_but_broken_time_zone_is_flagged(db: Connection) -> None:
    add_setting(db, "time_zone", "Mars/Olympus")
    alert = next(a for a in dashboard.alerts(db) if a.code == "time_zone_invalid")
    assert alert.kind == "bad"


def test_everything_in_order_has_no_alerts(db: Connection) -> None:
    make_bank_version(db, active=1)
    add_setting(db, "time_zone", "Europe/Stockholm")
    assert dashboard.alerts(db) == []


# --- latest submissions -------------------------------------------------------------------------------


def test_latest_submissions_newest_first_with_names(db: Connection) -> None:
    profile, bank = make_profile(db, "Midterm"), make_bank_version(db)
    ids = []
    for n, name in enumerate(["Anna", "Bo", "Cy"]):
        uid = make_user(db, f"{name.lower()}@school.se")
        with transaction(db):
            db.execute("UPDATE user SET name = ? WHERE id = ?", (name, uid))
        attempt = make_attempt(db, uid, profile, bank, kind="real", status="submitted")
        with transaction(db):
            db.execute(
                "UPDATE attempt SET submitted_at = ?, score = 30, max_score = 43, passed = ? WHERE id = ?",
                (to_db_time(NOW + timedelta(minutes=n)), n % 2, attempt),
            )
        ids.append(attempt)
    rows = dashboard.latest_submissions(db, limit=2)
    assert [(r.student, r.profile, r.kind) for r in rows] == [
        ("Cy", "Midterm", "real"),
        ("Bo", "Midterm", "real"),
    ]
    assert rows[0].passed is False and rows[1].passed is True
    assert [r.attempt_id for r in rows] == [ids[2], ids[1]]


def test_latest_submissions_skips_open_and_void_attempts(db: Connection) -> None:
    profile, bank = make_profile(db, "P"), make_bank_version(db)
    make_attempt(db, make_user(db, "a@school.se"), profile, bank)
    make_attempt(db, make_user(db, "b@school.se"), profile, bank, status="void")
    assert dashboard.latest_submissions(db) == []


def test_unclaimed_students_without_a_code_are_flagged_while_codes_are_required(
    db: Connection,
) -> None:
    make_user(db, "u@school.se", status="unclaimed")  # no claim_code_hash
    make_user(db, "v@school.se", status="unclaimed")
    alert = next(a for a in dashboard.alerts(db) if a.code == "unclaimed_without_code")
    assert "2 unclaimed students" in alert.text
    assert alert.href == "/admin/students?status=unclaimed"
    add_setting(db, "require_claim_code", False)
    assert "unclaimed_without_code" not in kinds(db)


def test_unclaimed_students_with_codes_raise_no_alert(db: Connection) -> None:
    uid = make_user(db, "u@school.se", status="unclaimed")
    with transaction(db):
        db.execute("UPDATE user SET claim_code_hash = 'x' WHERE id = ?", (uid,))
    assert "unclaimed_without_code" not in kinds(db)
