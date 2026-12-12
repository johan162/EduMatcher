"""Profiles in the database, assignments, resolution, defaults and grants
(design §6.1–§6.4; workplan MQ8)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest

from miquiz import assignments, eligibility, profile_store, selection, settings
from miquiz import bank as bank_module
from miquiz.db import Connection, transaction
from miquiz.profile_store import ProfileError
from miquiz.profiles import Profile
from tests.conftest import FROZEN_AT, SyntheticBank
from tests.factories import make_account, make_user
from tests.people_helpers import ACTOR, add_member, audit_rows, count, make_group

NOW = FROZEN_AT


@pytest.fixture
def active_bank(db: Connection, bank: SyntheticBank) -> int:
    result = bank_import(db, bank, activate=True)
    return result.version_id


def bank_import(
    db: Connection, synthetic: SyntheticBank, *, activate: bool
) -> bank_module.ImportResult:
    return bank_module.import_bank(
        db,
        synthetic.questions_path.read_bytes(),
        synthetic.answers_path.read_bytes(),
        now=NOW,
        uploaded_by=None,
        activate=activate,
    )


def prof(name: str = "P", kind: str = "practice", **kw: Any) -> Profile:
    kw.setdefault("question_count", 10)
    return Profile(name=name, kind=kind, **kw)  # type: ignore[arg-type]


def create(db: Connection, profile: Profile) -> int:
    with transaction(db):
        return profile_store.create(db, profile, actor_id=ACTOR, now=NOW)


def assign(
    db: Connection, scope: str, target: int, kind: str, pid: int, **kw: Any
) -> None:
    with transaction(db):
        assignments.assign(
            db,
            scope=scope,  # type: ignore[arg-type]
            target_ids=[target],
            kind=kind,  # type: ignore[arg-type]
            profile_id=pid,
            actor_id=ACTOR,
            now=kw.pop("now", NOW),
            **kw,
        )


# --- create, update -----------------------------------------------------------------------------


def test_create_stores_the_profile_and_audits(db: Connection, active_bank: int) -> None:
    pid = create(db, prof("Week 1"))
    stored = profile_store.get(db, pid)
    assert stored is not None
    assert (stored.name, stored.kind, stored.archived) == ("Week 1", "practice", False)
    assert stored.profile == prof("Week 1")
    [row] = audit_rows(db, "profile.create")
    assert row["target"] == f"profile:{pid}"


def test_names_are_unique_ignoring_case(db: Connection, active_bank: int) -> None:
    create(db, prof("Week 1"))
    with pytest.raises(ProfileError, match="already"):
        create(db, prof("WEEK 1"))


def test_an_unsatisfiable_profile_cannot_be_saved(
    db: Connection, active_bank: int
) -> None:
    with pytest.raises(ProfileError, match="only 60"):
        create(db, Profile(name="Huge", kind="practice", question_count=61))
    with pytest.raises(ProfileError, match="not in the active bank"):
        create(db, prof(per_area_counts={"nope": 2}))
    assert count(db, "profile") == 0


def test_without_an_active_bank_a_profile_can_still_be_saved(db: Connection) -> None:
    assert create(db, prof()) > 0


def test_a_practice_minimum_needs_a_live_practice_prerequisite(
    db: Connection, active_bank: int
) -> None:
    real = create(db, prof("R0", "real"))
    practice = create(db, prof("P0"))
    with pytest.raises(ProfileError, match="practice profile"):
        create(
            db,
            prof(
                "R1",
                "real",
                min_practice_attempts=1,
                prerequisite_practice_profile_id=real,
            ),
        )
    with pytest.raises(ProfileError, match="no profile"):
        create(
            db,
            prof(
                "R2",
                "real",
                min_practice_attempts=1,
                prerequisite_practice_profile_id=999,
            ),
        )
    with transaction(db):
        profile_store.archive(db, practice, actor_id=ACTOR, now=NOW)
    with pytest.raises(ProfileError, match="archived"):
        create(
            db,
            prof(
                "R3",
                "real",
                min_practice_attempts=1,
                prerequisite_practice_profile_id=practice,
            ),
        )


def test_update_keeps_the_kind_and_renames(db: Connection, active_bank: int) -> None:
    pid = create(db, prof("Old"))
    with transaction(db):
        profile_store.update(
            db, pid, prof("New", question_count=12), actor_id=ACTOR, now=NOW
        )
    stored = profile_store.get(db, pid)
    assert stored is not None and stored.name == "New"
    assert stored.profile.question_count == 12
    with pytest.raises(ProfileError, match="kind"):
        with transaction(db):
            profile_store.update(db, pid, prof("New", "real"), actor_id=ACTOR, now=NOW)
    assert len(audit_rows(db, "profile.update")) == 1


# --- archive ------------------------------------------------------------------------------------


def test_an_assigned_profile_cannot_be_archived(
    db: Connection, active_bank: int
) -> None:
    pid = create(db, prof())
    gid = make_group(db, "3A")
    assign(db, "group", gid, "practice", pid)
    with pytest.raises(ProfileError, match="3A"):
        with transaction(db):
            profile_store.archive(db, pid, actor_id=ACTOR, now=NOW)


def test_a_default_profile_cannot_be_archived(db: Connection, active_bank: int) -> None:
    pid = create(db, prof())
    with transaction(db):
        settings.put(db, "default_practice_profile_id", pid)
    with pytest.raises(ProfileError, match="default"):
        with transaction(db):
            profile_store.archive(db, pid, actor_id=ACTOR, now=NOW)


def test_a_prerequisite_of_a_live_real_profile_cannot_be_archived(
    db: Connection, active_bank: int
) -> None:
    practice = create(db, prof("P"))
    real = create(
        db,
        prof(
            "R",
            "real",
            min_practice_attempts=1,
            prerequisite_practice_profile_id=practice,
        ),
    )
    with pytest.raises(ProfileError, match="R"):
        with transaction(db):
            profile_store.archive(db, practice, actor_id=ACTOR, now=NOW)
    with transaction(db):
        profile_store.archive(db, real, actor_id=ACTOR, now=NOW)
        profile_store.archive(db, practice, actor_id=ACTOR, now=NOW)
    stored = profile_store.get(db, practice)
    assert stored is not None and stored.archived
    assert len(audit_rows(db, "profile.archive")) == 2


def test_an_archived_profile_cannot_be_assigned_or_edited(
    db: Connection, active_bank: int
) -> None:
    pid = create(db, prof())
    with transaction(db):
        profile_store.archive(db, pid, actor_id=ACTOR, now=NOW)
    uid = make_account(db, "a@school.se")
    with pytest.raises(assignments.AssignmentError, match="archived"):
        assign(db, "student", uid, "practice", pid)
    with pytest.raises(ProfileError, match="archived"):
        with transaction(db):
            profile_store.update(db, pid, prof("Q"), actor_id=ACTOR, now=NOW)
    with transaction(db):
        profile_store.unarchive(db, pid, actor_id=ACTOR, now=NOW)
    assign(db, "student", uid, "practice", pid)


# --- assignments and resolution ----------------------------------------------------------------


def test_resolution_order_student_group_default(
    db: Connection, active_bank: int
) -> None:
    default, by_group, own = (create(db, prof(n)) for n in ("D", "G", "S"))
    uid = make_account(db, "a@school.se")
    gid = make_group(db, "3A")
    add_member(db, gid, uid)
    assert assignments.resolve(db, uid, "practice") is None
    with transaction(db):
        settings.put(db, "default_practice_profile_id", default)
    res = assignments.resolve(db, uid, "practice")
    assert res is not None and (res.profile_id, res.origin) == (default, "default")
    assign(db, "group", gid, "practice", by_group)
    res = assignments.resolve(db, uid, "practice")
    assert res is not None and (res.profile_id, res.origin) == (by_group, "group")
    assign(db, "student", uid, "practice", own)
    res = assignments.resolve(db, uid, "practice")
    assert res is not None and (res.profile_id, res.origin) == (own, "student")


def test_a_group_conflict_is_reported_newest_first(
    db: Connection, active_bank: int
) -> None:
    a, b = create(db, prof("A")), create(db, prof("B"))
    uid = make_account(db, "s@school.se")
    g1, g2 = make_group(db, "G1"), make_group(db, "G2")
    add_member(db, g1, uid)
    add_member(db, g2, uid)
    assign(db, "group", g1, "practice", a, now=NOW)
    assign(db, "group", g2, "practice", b, now=NOW + timedelta(minutes=5))
    res = assignments.resolve(db, uid, "practice")
    assert res is not None and res.profile_id == b
    assert [c.target_id for c in res.conflicts] == [g2, g1]


def test_reassigning_replaces_and_counts_as_newest(
    db: Connection, active_bank: int
) -> None:
    a, b = create(db, prof("A")), create(db, prof("B"))
    gid = make_group(db, "3A")
    assign(db, "group", gid, "practice", a)
    assign(db, "group", gid, "practice", b, now=NOW + timedelta(hours=1))
    assert count(db, "assignment") == 1
    [row] = assignments.of_target(db, "group", gid)
    assert row.profile_name == "B"
    assert len(audit_rows(db, "assignment.set")) == 2


def test_assignment_checks_kind_window_and_targets(
    db: Connection, active_bank: int
) -> None:
    practice, real = create(db, prof("P")), create(db, prof("R", "real"))
    uid = make_account(db, "a@school.se")
    admin = make_account(db, "t@school.se", role="admin")
    with pytest.raises(assignments.AssignmentError, match="practice profile"):
        assign(db, "student", uid, "real", practice)
    with pytest.raises(assignments.AssignmentError, match="window"):
        assign(db, "student", uid, "practice", practice, opens_at=NOW)
    with pytest.raises(assignments.AssignmentError, match="before"):
        assign(db, "student", uid, "real", real, opens_at=NOW, closes_at=NOW)
    with transaction(db):
        n = assignments.assign(
            db,
            scope="student",
            target_ids=[uid, admin],
            kind="real",
            profile_id=real,
            actor_id=ACTOR,
            now=NOW,
            opens_at=NOW,
            closes_at=NOW + timedelta(days=1),
        )
    assert n == 1  # the admin is skipped
    res = assignments.resolve(db, uid, "real")
    assert res is not None and res.assignment is not None
    assert res.assignment.closes_at == NOW + timedelta(days=1)


def test_unassign(db: Connection, active_bank: int) -> None:
    pid = create(db, prof())
    uid = make_account(db, "a@school.se")
    assign(db, "student", uid, "practice", pid)
    with transaction(db):
        assert assignments.unassign(
            db, scope="student", target_id=uid, kind="practice", actor_id=ACTOR, now=NOW
        )
        assert not assignments.unassign(
            db, scope="student", target_id=uid, kind="practice", actor_id=ACTOR, now=NOW
        )
    assert assignments.resolve(db, uid, "practice") is None
    assert len(audit_rows(db, "assignment.remove")) == 1


# --- grants -----------------------------------------------------------------------------------------


def test_grants_count_only_on_their_own_profile(
    db: Connection, active_bank: int
) -> None:
    r1 = create(db, prof("R1", "real"))
    r2 = create(db, prof("R2", "real"))
    uid = make_account(db, "a@school.se")
    with transaction(db):
        assert (
            assignments.grant(
                db, [uid], profile_id=r1, extra=2, reason="ill", actor_id=ACTOR, now=NOW
            )
            == 1
        )
    granted = assignments.grants_for(db, uid)
    assert [(g.profile_name, g.extra, g.reason) for g in granted] == [("R1", 2, "ill")]
    used = [
        eligibility.AttemptRecord(i, "real", r, "submitted", NOW, NOW, False)
        for i, r in ((1, r1), (2, r2))
    ]

    def check(pid: int) -> eligibility.Allowed | eligibility.Blocked:
        stored = profile_store.get(db, pid)
        assert stored is not None
        return eligibility.check(
            "real",
            NOW,
            account=eligibility.Account("active"),
            profile=eligibility.ProfileRef(pid, stored.profile),
            bank_satisfies=True,
            attempts=used,
            grants=assignments.eligibility_grants(db, uid),
        )

    assert isinstance(check(r1), eligibility.Allowed)
    assert isinstance(check(r2), eligibility.Blocked)
    [row] = audit_rows(db, "grant.create")
    assert row["detail"]["extra"] == 2


def test_a_grant_needs_a_live_profile_and_a_sane_count(
    db: Connection, active_bank: int
) -> None:
    pid = create(db, prof())
    uid = make_account(db, "a@school.se")
    for extra in (0, 101):
        with pytest.raises(assignments.AssignmentError, match="1 to 100"):
            with transaction(db):
                assignments.grant(
                    db,
                    [uid],
                    profile_id=pid,
                    extra=extra,
                    reason="",
                    actor_id=ACTOR,
                    now=NOW,
                )
    with pytest.raises(assignments.AssignmentError, match="no profile"):
        with transaction(db):
            assignments.grant(
                db, [uid], profile_id=999, extra=1, reason="", actor_id=ACTOR, now=NOW
            )


# --- bank checks ----------------------------------------------------------------------------------


def test_activation_check_lists_the_profiles_a_new_bank_breaks(
    db: Connection, active_bank: int, bank: SyntheticBank
) -> None:
    import json

    small_q = json.loads(bank.questions_path.read_text())
    small_q["questions"] = [
        q for q in small_q["questions"] if q["area"] == "order-types"
    ]
    keep = {q["id"] for q in small_q["questions"]}
    small_a = json.loads(bank.answers_path.read_text())
    small_a["answers"] = [a for a in small_a["answers"] if a["question_id"] in keep]
    small = bank_module.import_bank(
        db,
        json.dumps(small_q).encode(),
        json.dumps(small_a).encode(),
        now=NOW,
        uploaded_by=None,
    )
    fits = create(db, prof("Fits"))  # 10 of 15
    breaks = create(db, prof("Breaks", question_count=20))
    unused = create(db, prof("Unused", question_count=20))
    uid = make_account(db, "a@school.se")
    assign(db, "student", uid, "practice", breaks)
    with transaction(db):
        settings.put(db, "default_practice_profile_id", fits)
    broken = profile_store.broken_by(db, small.version_id)
    assert [p.name for p in broken] == ["Breaks"]
    assert unused  # not in use, so not reported
    bank_module.activate(db, small.version_id, now=NOW, actor_id=ACTOR)
    assert [p.name for p in profile_store.unsatisfiable_in_use(db)] == ["Breaks"]


def test_exhaustion_warning(db: Connection, active_bank: int) -> None:
    view = profile_store.active_bank_view(db)
    assert view is not None
    real = Profile(
        name="R", kind="real", question_count=20, areas=("order-types", "book-matching")
    )
    limited = Profile(
        name="P",
        kind="practice",
        question_count=10,
        practice_limit=1,
        areas=("order-types",),
    )
    unlimited = Profile(
        name="P", kind="practice", question_count=10, areas=("order-types",)
    )
    elsewhere = Profile(
        name="P", kind="practice", question_count=10, areas=("implied-orders",)
    )
    assert selection.exhaustion_warning(view, real, limited) is None  # 30 - 10 >= 20
    assert selection.exhaustion_warning(view, real, None) is None
    assert selection.exhaustion_warning(view, real, elsewhere) is None
    warning = selection.exhaustion_warning(view, real, unlimited)
    assert warning is not None and "15 of the 30" in warning
    full = Profile(
        name="R",
        kind="real",
        question_count=20,
        areas=("order-types", "book-matching"),
        max_retries=1,
        feedback_level="full",
    )
    retry_warning = selection.exhaustion_warning(view, full, limited)
    assert retry_warning is not None and "retries" in retry_warning


def test_students_missing_the_prerequisite_are_counted(
    db: Connection, active_bank: int
) -> None:
    practice = create(db, prof("P"))
    other = create(db, prof("Other"))
    real = create(
        db,
        prof(
            "R",
            "real",
            min_practice_attempts=1,
            prerequisite_practice_profile_id=practice,
        ),
    )
    gid = make_group(db, "3A")
    a, b = make_account(db, "a@school.se"), make_account(db, "b@school.se")
    make_user(db, "c@school.se")  # not in the group: not assigned the real profile
    for uid in (a, b):
        add_member(db, gid, uid)
    assign(db, "group", gid, "real", real)
    assign(db, "group", gid, "practice", practice)
    assert assignments.prerequisite_gaps(db, real) == 0
    assign(db, "student", b, "practice", other)
    assert assignments.prerequisite_gaps(db, real) == 1


def test_practice_progress_counts_on_the_prerequisite(
    db: Connection, active_bank: int
) -> None:
    from tests.factories import make_attempt

    practice = create(db, prof("P"))
    other = create(db, prof("Other"))
    real_profile = prof(
        "R", "real", min_practice_attempts=2, prerequisite_practice_profile_id=practice
    )
    uid = make_account(db, "a@school.se")
    make_attempt(db, uid, practice, active_bank, status="submitted")
    make_attempt(db, uid, other, active_bank, status="submitted")
    make_attempt(db, uid, practice, active_bank, status="void")
    progress = assignments.practice_progress(db, uid, real_profile)
    assert progress is not None
    assert (progress.done, progress.needed, progress.passed) == (1, 2, False)


def test_a_real_profile_with_an_archived_prerequisite_cannot_be_restored(
    db: Connection, active_bank: int
) -> None:
    practice = create(db, prof("Drill"))
    real = create(
        db,
        prof(
            "Final",
            "real",
            min_practice_attempts=1,
            prerequisite_practice_profile_id=practice,
        ),
    )
    with transaction(db):
        profile_store.archive(db, real, actor_id=ACTOR, now=NOW)
        profile_store.archive(db, practice, actor_id=ACTOR, now=NOW)
    with pytest.raises(ProfileError, match="Drill"):
        with transaction(db):
            profile_store.unarchive(db, real, actor_id=ACTOR, now=NOW)
    stored = profile_store.get(db, real)
    assert stored is not None and stored.archived
