"""Students: add, import, list, status changes, resets, claim codes and the
GDPR delete (design §5.2, §5.3, §6.2, §9)."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from miquiz import audit, claims, sessions, students, throttle
from miquiz.csvio import parse_students
from miquiz.db import Connection, transaction
from miquiz.passwords import verify_password
from miquiz.repo import users
from miquiz.students import Filters, StudentError
from tests.conftest import FROZEN_AT
from tests.factories import (
    make_account,
    make_attempt,
    make_bank_version,
    make_profile,
    make_user,
)
from tests.people_helpers import (
    ACTOR,
    SECRET,
    add_member,
    add_setting,
    all_audit_text,
    audit_rows,
    count,
    groups_of,
    make_group,
    put_audit,
)

NOW = FROZEN_AT


def add(
    db: Connection,
    name: str = "Anna Andersson",
    email: str = "anna@school.se",
    groups: list[int] | None = None,
) -> students.AddResult:
    with transaction(db):
        return students.add_student(
            db,
            SECRET,
            name=name,
            email=email,
            group_ids=groups or [],
            actor_id=ACTOR,
            now=NOW,
        )


def user_row(db: Connection, user_id: int) -> dict[str, object]:
    return dict(db.execute("SELECT * FROM user WHERE id = ?", (user_id,)).fetchone())


# --- add one student -------------------------------------------------------------------------


def test_a_new_student_is_unclaimed_with_a_claim_code(db: Connection) -> None:
    result = add(db)
    row = user_row(db, result.user_id)
    assert (row["role"], row["status"], row["password_hash"], row["created_by"]) == (
        "student",
        "unclaimed",
        None,
        ACTOR,
    )
    assert result.claim_code is not None and len(result.claim_code) == 8
    assert claims.verify(
        SECRET, "anna@school.se", result.claim_code, str(row["claim_code_hash"])
    )
    assert result.claim_code not in json.dumps(
        row, default=str
    )  # only the digest is stored


def test_no_claim_code_when_the_setting_is_off(db: Connection) -> None:
    add_setting(db, "require_claim_code", False)
    result = add(db)
    assert (
        result.claim_code is None
        and user_row(db, result.user_id)["claim_code_hash"] is None
    )


def test_the_student_joins_the_chosen_groups(db: Connection) -> None:
    a, b = make_group(db, "A"), make_group(db, "B")
    result = add(db, groups=[a, b])
    assert groups_of(db, result.user_id) == {"A", "B"}


def test_the_email_is_normalised_and_the_name_trimmed(db: Connection) -> None:
    result = add(db, name="  Åsa Öberg ", email="  ASA@Skola.SE ")
    user = users.get_by_id(db, result.user_id)
    assert user is not None and (user.name, user.email) == ("Åsa Öberg", "asa@skola.se")


@pytest.mark.parametrize(
    ("name", "email", "match"),
    [
        ("", "a@school.se", "name"),
        ("x" * 101, "a@school.se", "100"),
        ("Anna", "", "e-mail"),
        ("Anna", "not-an-email", "e-mail"),
        ("A\x07nna", "a@school.se", "control"),
    ],
)
def test_bad_input_is_refused_and_nothing_is_written(
    db: Connection, name: str, email: str, match: str
) -> None:
    with pytest.raises(StudentError, match=match):
        add(db, name=name, email=email)
    assert count(db, "user") == 0 and count(db, "audit") == 0


def test_an_existing_email_is_refused_in_any_case(db: Connection) -> None:
    add(db)
    with pytest.raises(StudentError, match="already"):
        add(db, name="Other", email="ANNA@school.se")
    assert count(db, "user") == 1


def test_an_admins_email_is_refused_too(db: Connection) -> None:
    make_account(db, "t@school.se", role="admin")
    with pytest.raises(StudentError, match="already"):
        add(db, email="t@school.se")


def test_unknown_group_ids_are_refused_before_anything_is_written(
    db: Connection,
) -> None:
    with pytest.raises(StudentError, match="group"):
        add(db, groups=[999])
    assert count(db, "user") == 0


def test_adding_is_audited_without_personal_data(db: Connection) -> None:
    g = make_group(db, "A")
    result = add(db, groups=[g])
    [row] = audit_rows(db, "user.create")
    assert (row["actor_id"], row["target"]) == (ACTOR, f"user:{result.user_id}")
    assert row["detail"] == {"role": "student", "source": "manual", "groups": [g]}
    text = all_audit_text(db)
    assert (
        "anna" not in text
        and "andersson" not in text
        and result.claim_code
        and result.claim_code.lower() not in text
    )


# --- the CSV import ----------------------------------------------------------------------------------


def parsed(text: str):
    return parse_students(text.encode("utf-8"))


def test_the_plan_classifies_every_row(db: Connection) -> None:
    make_user(db, "old@school.se")
    make_account(db, "t@school.se", role="admin")
    csv = (
        "name,email,groups\n"
        "New One,new@school.se,A1;B2\n"
        "Changed Name,OLD@school.se,A1\n"
        "Teacher,t@school.se,\n"
        ",broken,\n"
    )
    plan = students.plan_import(db, parsed(csv))
    assert [r.kind for r in plan.rows] == ["new", "existing", "invalid", "invalid"]
    assert "admin" in (plan.rows[2].reason or "")
    assert plan.new_groups == ["A1", "B2"]
    assert (plan.new_count, plan.existing_count, plan.invalid_count) == (1, 1, 2)


def test_existing_groups_are_not_listed_as_new_and_matching_ignores_case(
    db: Connection,
) -> None:
    make_group(db, "class 1")
    plan = students.plan_import(
        db, parsed("name,email,groups\nA,a@school.se,Class 1;Class 2\n")
    )
    assert plan.new_groups == ["Class 2"]


def test_groups_of_invalid_rows_are_not_created(db: Connection) -> None:
    plan = students.plan_import(
        db, parsed("name,email,groups\n,bad,Ghost\nA,a@school.se,Real\n")
    )
    assert plan.new_groups == ["Real"]


def test_an_existing_student_shows_which_groups_would_be_added(db: Connection) -> None:
    uid = make_user(db, "old@school.se")
    g = make_group(db, "A1")
    add_member(db, g, uid)
    [row] = students.plan_import(
        db, parsed("name,email,groups\nOld,old@school.se,A1;B2\n")
    ).rows
    assert row.kind == "existing" and row.adds == ("B2",)


def test_applying_creates_students_groups_and_memberships(db: Connection) -> None:
    csv = "name,email,groups\nAnna,anna@school.se,A1;B2\nBo,bo@school.se,A1\nCy,cy@school.se,\n"
    with transaction(db):
        result = students.apply_import(db, SECRET, parsed(csv), actor_id=ACTOR, now=NOW)
    assert (result.created, result.existing, result.invalid) == (3, 0, 0)
    assert result.groups_created == ["A1", "B2"]
    anna = users.get_by_email(db, "anna@school.se")
    assert anna is not None and anna.status == "unclaimed" and anna.role == "student"
    assert groups_of(db, anna.id) == {"A1", "B2"}
    assert count(db, "grp_member") == 3


def test_every_imported_student_gets_a_working_claim_code(db: Connection) -> None:
    with transaction(db):
        result = students.apply_import(
            db,
            SECRET,
            parsed("name,email\nAnna,anna@school.se\nBo,bo@school.se\n"),
            actor_id=ACTOR,
            now=NOW,
        )
    assert [(c.email) for c in result.claim_codes] == ["anna@school.se", "bo@school.se"]
    assert len({c.code for c in result.claim_codes}) == 2
    for c in result.claim_codes:
        stored = db.execute(
            "SELECT claim_code_hash FROM user WHERE email = ?", (c.email,)
        ).fetchone()[0]
        assert claims.verify(SECRET, c.email, c.code, stored)


def test_no_claim_codes_when_the_setting_is_off(db: Connection) -> None:
    add_setting(db, "require_claim_code", False)
    with transaction(db):
        result = students.apply_import(
            db,
            SECRET,
            parsed("name,email\nAnna,anna@school.se\n"),
            actor_id=ACTOR,
            now=NOW,
        )
    assert result.claim_codes == [] and result.created == 1


def test_existing_students_keep_their_name_and_gain_groups(db: Connection) -> None:
    uid = make_user(db, "old@school.se")
    with transaction(db):
        result = students.apply_import(
            db,
            SECRET,
            parsed("name,email,groups\nTotally New Name,old@school.se,A1\n"),
            actor_id=ACTOR,
            now=NOW,
        )
    assert (result.created, result.existing, result.memberships_added) == (0, 1, 1)
    user = users.get_by_id(db, uid)
    assert user is not None and user.name == "old" and groups_of(db, uid) == {"A1"}
    assert result.claim_codes == []  # an existing account keeps whatever it has


def test_an_invalid_row_never_aborts_the_good_ones(db: Connection) -> None:
    csv = "name,email\nAnna,anna@school.se\n,bad\nBo,bo@school.se\n"
    with transaction(db):
        result = students.apply_import(db, SECRET, parsed(csv), actor_id=ACTOR, now=NOW)
    assert (result.created, result.invalid) == (2, 1)


def test_the_import_rechecks_against_the_database_at_apply_time(db: Connection) -> None:
    plan_csv = parsed("name,email\nAnna,anna@school.se\n")
    assert students.plan_import(db, plan_csv).new_count == 1
    add(db)  # someone else adds Anna between the preview and the confirm
    with transaction(db):
        result = students.apply_import(db, SECRET, plan_csv, actor_id=ACTOR, now=NOW)
    assert (result.created, result.existing) == (0, 1) and count(db, "user") == 1


def test_the_whole_import_is_atomic(
    db: Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    csv = parsed(
        "name,email,groups\nAnna,anna@school.se,G\nBo,bo@school.se,G\nCy,cy@school.se,G\n"
    )
    calls = {"n": 0}
    real = students._create_unclaimed

    def explode(*args: object, **kwargs: object) -> object:
        calls["n"] += 1
        if calls["n"] == 3:
            raise RuntimeError("disk full")
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(students, "_create_unclaimed", explode)
    with pytest.raises(RuntimeError):
        with transaction(db):
            students.apply_import(db, SECRET, csv, actor_id=ACTOR, now=NOW)
    assert count(db, "user") == 0 and count(db, "grp") == 0 and count(db, "audit") == 0


def test_the_import_is_audited_per_student_and_in_total(db: Connection) -> None:
    csv = "name,email,groups\nAnna,anna@school.se,A1\nBo,bo@school.se,A1\n,bad,\n"
    with transaction(db):
        students.apply_import(db, SECRET, parsed(csv), actor_id=ACTOR, now=NOW)
    created = audit_rows(db, "user.create")
    assert len(created) == 2 and all(r["detail"]["source"] == "import" for r in created)
    [summary] = audit_rows(db, "student.import")
    assert summary["detail"] == {
        "created": 2,
        "existing": 0,
        "invalid": 1,
        "groups_created": 1,
        "memberships_added": 2,
    }
    assert len(audit_rows(db, "group.create")) == 1
    assert "anna" not in all_audit_text(db) and "school.se" not in all_audit_text(db)


def test_formula_like_names_are_stored_verbatim(db: Connection) -> None:
    with transaction(db):
        students.apply_import(
            db,
            SECRET,
            parsed("name,email\n=SUM(A1),anna@school.se\n"),
            actor_id=ACTOR,
            now=NOW,
        )
    user = users.get_by_email(db, "anna@school.se")
    assert user is not None and user.name == "=SUM(A1)"


# --- the student list ---------------------------------------------------------------------------------------


def seed_list(db: Connection) -> dict[str, int]:
    ids = {
        "anna": make_user(db, "anna@school.se", status="active"),
        "asa": make_user(db, "asa@skola.se", status="unclaimed"),
        "bo": make_user(db, "bo@school.se", status="pending"),
        "cy": make_user(db, "cy@school.se", status="disabled"),
    }
    with transaction(db):
        db.execute(
            "UPDATE user SET name = 'Anna Andersson' WHERE id = ?", (ids["anna"],)
        )
        db.execute("UPDATE user SET name = 'Åsa Öberg' WHERE id = ?", (ids["asa"],))
        db.execute("UPDATE user SET name = 'Bo Berg' WHERE id = ?", (ids["bo"],))
        db.execute("UPDATE user SET name = 'Cy Carlsson' WHERE id = ?", (ids["cy"],))
    ids["admin"] = make_account(db, "teacher@school.se", role="admin")
    return ids


def names(db: Connection, **kw: object) -> list[str]:
    f = kw.pop("filters", Filters())
    rows, _ = students.list_students(db, f, **kw)  # type: ignore[arg-type]
    return [r.name for r in rows]


def test_lists_students_only_by_name_ignoring_case_and_accents_of_sorting(
    db: Connection,
) -> None:
    seed_list(db)
    assert names(db) == [
        "Anna Andersson",
        "Bo Berg",
        "Cy Carlsson",
        "Åsa Öberg",
    ]  # admins excluded


def test_sort_by_each_column_and_direction(db: Connection) -> None:
    seed_list(db)
    assert names(db, sort="name", descending=True)[0] == "Åsa Öberg"
    assert names(db, sort="email")[0] == "Anna Andersson"
    assert names(db, sort="status") == [
        "Anna Andersson",
        "Bo Berg",
        "Åsa Öberg",
        "Cy Carlsson",
    ]
    assert len(names(db, sort="created")) == 4


def test_unknown_sort_keys_fall_back_to_name(db: Connection) -> None:
    seed_list(db)
    assert names(db, sort="name; DROP TABLE user") == names(db)


def test_search_matches_name_or_email_ignoring_case_and_accents_of_case(
    db: Connection,
) -> None:
    seed_list(db)
    assert names(db, filters=Filters(q="åsa")) == ["Åsa Öberg"]
    assert names(db, filters=Filters(q="ÖBERG")) == ["Åsa Öberg"]
    assert names(db, filters=Filters(q="@skola")) == ["Åsa Öberg"]
    assert names(db, filters=Filters(q="  CARLSSON ")) == ["Cy Carlsson"]
    assert names(db, filters=Filters(q="berg")) == [
        "Bo Berg",
        "Åsa Öberg",
    ]  # a substring, not a word
    assert names(db, filters=Filters(q="%")) == []  # LIKE wildcards are literal
    assert names(db, filters=Filters(q="x' OR '1'='1")) == []


def test_filter_by_status(db: Connection) -> None:
    seed_list(db)
    assert names(db, filters=Filters(status="pending")) == ["Bo Berg"]
    assert names(db, filters=Filters(status="disabled")) == ["Cy Carlsson"]
    assert names(db, filters=Filters(status="no-such-status")) == []


def test_filter_by_group_and_by_no_group(db: Connection) -> None:
    ids = seed_list(db)
    g = make_group(db, "A1")
    add_member(db, g, ids["anna"])
    add_member(db, g, ids["bo"])
    assert names(db, filters=Filters(group_id=g)) == ["Anna Andersson", "Bo Berg"]
    assert names(db, filters=Filters(group_id=0)) == [
        "Cy Carlsson",
        "Åsa Öberg",
    ]  # 0 = in no group


def test_filters_combine(db: Connection) -> None:
    ids = seed_list(db)
    g = make_group(db, "A1")
    for k in ("anna", "bo"):
        add_member(db, g, ids[k])
    assert names(db, filters=Filters(group_id=g, status="pending", q="berg")) == [
        "Bo Berg"
    ]


def test_rows_carry_their_groups_and_counts(db: Connection) -> None:
    ids = seed_list(db)
    for n in ("B", "A"):
        add_member(db, make_group(db, n), ids["anna"])
    profile, bank = make_profile(db, "P"), make_bank_version(db)
    make_attempt(db, ids["anna"], profile, bank, status="submitted")
    make_attempt(
        db, ids["anna"], profile, bank, status="void"
    )  # void attempts do not count
    row = students.list_students(db, Filters(q="anna"))[0][0]
    assert row.groups == ("A", "B") and row.attempts == 1 and row.real_result is None


def test_real_result_is_the_latest_counted_real_attempt(db: Connection) -> None:
    ids = seed_list(db)
    real, bank = make_profile(db, "R", kind="real"), make_bank_version(db)
    first = make_attempt(db, ids["anna"], real, bank, kind="real", status="submitted")
    with transaction(db):
        db.execute(
            "UPDATE attempt SET passed = 0, submitted_at = '2026-12-01T00:00:00.000000Z' WHERE id = ?",
            (first,),
        )
    second = make_attempt(db, ids["anna"], real, bank, kind="real", status="submitted")
    with transaction(db):
        db.execute(
            "UPDATE attempt SET passed = 1, submitted_at = '2026-12-02T00:00:00.000000Z' WHERE id = ?",
            (second,),
        )
    assert students.list_students(db, Filters(q="anna"))[0][0].real_result == "passed"


def test_paging_and_matching_ids(db: Connection) -> None:
    for i in range(120):
        make_user(db, f"s{i:03}@school.se")
    page2, p = students.list_students(db, Filters(), page=2)
    assert (len(page2), p.total, p.pages, p.first_item, p.last_item) == (
        50,
        120,
        3,
        51,
        100,
    )
    assert len(students.matching_ids(db, Filters())) == 120
    assert len(students.matching_ids(db, Filters(q="s01"))) == 10


def test_a_page_beyond_the_end_shows_the_last(db: Connection) -> None:
    make_user(db, "a@school.se")
    assert students.list_students(db, Filters(), page=40)[1].page == 1


# --- status changes -------------------------------------------------------------------------------------------


def test_disable_ends_sessions_and_is_audited(db: Connection) -> None:
    uid = make_account(db, "anna@school.se")
    with transaction(db):
        new = sessions.create(db, uid, NOW)
        assert students.disable(db, [uid], actor_id=ACTOR, now=NOW) == 1
    assert user_row(db, uid)["status"] == "disabled"
    assert sessions.lookup(db, new.token, NOW) is None
    [row] = audit_rows(db, "user.disable")
    assert row["target"] == f"user:{uid}"


def test_disabling_twice_changes_nothing_the_second_time(db: Connection) -> None:
    uid = make_account(db, "anna@school.se")
    with transaction(db):
        students.disable(db, [uid], actor_id=ACTOR, now=NOW)
        assert students.disable(db, [uid], actor_id=ACTOR, now=NOW) == 0
    assert len(audit_rows(db, "user.disable")) == 1


def test_admins_are_never_changed_by_student_actions(db: Connection) -> None:
    admin = make_account(db, "t@school.se", role="admin")
    with transaction(db):
        assert students.disable(db, [admin], actor_id=ACTOR, now=NOW) == 0
        assert students.reset_passwords(db, [admin], actor_id=ACTOR, now=NOW) == []
    assert user_row(db, admin)["status"] == "active"


def test_enable_restores_the_right_state(db: Connection) -> None:
    claimed = make_account(db, "a@school.se")
    unclaimed = make_user(db, "b@school.se", status="unclaimed")
    with transaction(db):
        students.disable(db, [claimed, unclaimed], actor_id=ACTOR, now=NOW)
        assert students.enable(db, [claimed, unclaimed], actor_id=ACTOR, now=NOW) == 2
    assert user_row(db, claimed)["status"] == "active"
    assert user_row(db, unclaimed)["status"] == "unclaimed"  # never had a password


def test_a_pending_student_cannot_be_disabled_and_so_skip_approval(
    db: Connection,
) -> None:
    # Disable, then enable, would otherwise turn a pending account active
    # without anyone approving it. Pending accounts are approved or rejected.
    pending = make_account(db, "p@school.se", status="pending")
    with transaction(db):
        assert students.disable(db, [pending], actor_id=ACTOR, now=NOW) == 0
        assert students.enable(db, [pending], actor_id=ACTOR, now=NOW) == 0
    assert user_row(db, pending)["status"] == "pending"


def test_enable_ignores_accounts_that_are_not_disabled(db: Connection) -> None:
    uid = make_account(db, "a@school.se")
    with transaction(db):
        assert students.enable(db, [uid], actor_id=ACTOR, now=NOW) == 0


def test_approve_activates_only_pending_accounts(db: Connection) -> None:
    pending = make_account(db, "p@school.se", status="pending")
    active = make_account(db, "a@school.se")
    disabled = make_account(db, "d@school.se", status="disabled")
    with transaction(db):
        assert (
            students.approve(db, [pending, active, disabled], actor_id=ACTOR, now=NOW)
            == 1
        )
    assert user_row(db, pending)["status"] == "active"
    assert user_row(db, disabled)["status"] == "disabled"
    assert [r["target"] for r in audit_rows(db, "user.approve")] == [f"user:{pending}"]


def test_unknown_ids_are_ignored(db: Connection) -> None:
    with transaction(db):
        assert students.disable(db, [4242], actor_id=ACTOR, now=NOW) == 0


# --- passwords ---------------------------------------------------------------------------------------------------------


def test_reset_gives_a_temporary_password_and_forces_a_change(db: Connection) -> None:
    uid = make_account(db, "anna@school.se")
    with transaction(db):
        new = sessions.create(db, uid, NOW)
        [issued] = students.reset_passwords(db, [uid], actor_id=ACTOR, now=NOW)
    assert (issued.email, len(issued.password)) == ("anna@school.se", 12)
    row = user_row(db, uid)
    assert row["must_change_password"] == 1 and verify_password(
        issued.password, str(row["password_hash"])
    )
    assert sessions.lookup(db, new.token, NOW) is None
    assert issued.password not in all_audit_text(db)


def test_reset_clears_the_lockout(db: Connection) -> None:
    uid = make_account(db, "anna@school.se")
    with transaction(db):
        for _ in range(10):
            throttle.record_failure(db, "anna@school.se", "10.0.0.1", NOW)
        students.reset_passwords(db, [uid], actor_id=ACTOR, now=NOW)
    assert throttle.recent_failures(db, "anna@school.se", NOW) == 0


def test_resetting_an_unclaimed_student_activates_them_with_the_temporary_password(
    db: Connection,
) -> None:
    uid = add(db).user_id
    with transaction(db):
        [issued] = students.reset_passwords(db, [uid], actor_id=ACTOR, now=NOW)
    row = user_row(db, uid)
    assert (
        row["status"] == "active"
        and row["claim_code_hash"] is None
        and row["must_change_password"] == 1
    )
    assert verify_password(issued.password, str(row["password_hash"]))


def test_pending_students_are_skipped_by_reset(db: Connection) -> None:
    pending = make_account(db, "p@school.se", status="pending")
    with transaction(db):
        assert students.reset_passwords(db, [pending], actor_id=ACTOR, now=NOW) == []
    assert count(db, "audit") == 0


def test_a_disabled_student_stays_disabled_after_a_reset(db: Connection) -> None:
    uid = make_account(db, "d@school.se", status="disabled")
    with transaction(db):
        students.reset_passwords(db, [uid], actor_id=ACTOR, now=NOW)
    assert user_row(db, uid)["status"] == "disabled"


def test_every_password_in_a_bulk_reset_is_different(db: Connection) -> None:
    ids = [make_account(db, f"s{i}@school.se") for i in range(5)]
    with transaction(db):
        issued = students.reset_passwords(db, ids, actor_id=ACTOR, now=NOW)
    assert len({i.password for i in issued}) == 5 and [i.user_id for i in issued] == ids


def test_regenerating_a_claim_code_replaces_the_old_one(db: Connection) -> None:
    first = add(db)
    with transaction(db):
        new = students.regenerate_claim_code(
            db, SECRET, first.user_id, actor_id=ACTOR, now=NOW
        )
    stored = str(user_row(db, first.user_id)["claim_code_hash"])
    assert new != first.claim_code
    assert claims.verify(SECRET, "anna@school.se", new, stored)
    assert not claims.verify(SECRET, "anna@school.se", str(first.claim_code), stored)
    assert audit_rows(db, "user.claim_code")[0]["detail"] == {"change": "regenerate"}


def test_claim_codes_exist_only_for_unclaimed_students(db: Connection) -> None:
    active = make_account(db, "a@school.se")
    with pytest.raises(StudentError, match="already claimed"):
        with transaction(db):
            students.regenerate_claim_code(db, SECRET, active, actor_id=ACTOR, now=NOW)
    with pytest.raises(StudentError, match="no such student"):
        with transaction(db):
            students.regenerate_claim_code(db, SECRET, 999, actor_id=ACTOR, now=NOW)


def test_clear_lockout(db: Connection) -> None:
    uid = make_account(db, "anna@school.se")
    with transaction(db):
        for ip in ("10.0.0.1", "10.0.0.2"):
            for _ in range(10):
                throttle.record_failure(db, "anna@school.se", ip, NOW)
        students.clear_lockout(db, uid, actor_id=ACTOR, now=NOW)
    assert throttle.assess(db, "anna@school.se", "10.0.0.1", NOW).blocked_until is None
    assert audit_rows(db, "user.clear_lockout")[0]["target"] == f"user:{uid}"


# --- detail ---------------------------------------------------------------------------------------------------------


def test_detail_collects_what_the_page_shows(db: Connection) -> None:
    uid = add(db).user_id
    add_member(db, make_group(db, "A1"), uid)
    with transaction(db):
        for _ in range(3):
            throttle.record_failure(db, "anna@school.se", "10.0.0.1", NOW)
    d = students.get_detail(db, uid, NOW)
    assert d is not None
    assert (d.user.email, d.user.status, [g.name for g in d.groups]) == (
        "anna@school.se",
        "unclaimed",
        ["A1"],
    )
    assert d.has_claim_code and d.recent_failures == 3 and d.attempts == 0


def test_detail_of_an_admin_or_missing_id_is_none(db: Connection) -> None:
    admin = make_account(db, "t@school.se", role="admin")
    assert (
        students.get_detail(db, admin, NOW) is None
        and students.get_detail(db, 999, NOW) is None
    )


# --- delete (GDPR) ----------------------------------------------------------------------------------------------------


def full_student(
    db: Connection, email: str = "anna@school.se", name: str = "Anna Andersson"
) -> dict[str, int]:
    """A student with something in every table that mentions a student."""
    uid = make_account(db, email)
    with transaction(db):
        db.execute("UPDATE user SET name = ? WHERE id = ?", (name, uid))
    group = make_group(db, f"G-{email}")
    add_member(db, group, uid)
    profile, bank = make_profile(db, f"P-{email}"), make_bank_version(
        db, sha256=f"{abs(hash(email)):064d}"[:64]
    )
    attempt = make_attempt(db, uid, profile, bank, status="submitted")
    with transaction(db):
        sessions.create(db, uid, NOW)
        throttle.record_failure(db, email, "10.0.0.1", NOW)
        db.execute(
            "INSERT INTO assignment (scope, target_id, kind, profile_id, created_at) VALUES ('student', ?, 'practice', ?, 'x')",
            (uid, profile),
        )
        db.execute(
            "INSERT INTO grant_ (user_id, kind, profile_id, extra, granted_at) VALUES (?, 'practice', ?, 1, 'x')",
            (uid, profile),
        )
    return {"user": uid, "group": group, "attempt": attempt, "profile": profile}


def delete(
    db: Connection, ids: list[int], *, bulk: bool = False
) -> students.DeleteResult:
    with transaction(db):
        return students.delete(db, SECRET, ids, actor_id=ACTOR, now=NOW, bulk=bulk)


def test_deleting_removes_the_person_from_every_table(db: Connection) -> None:
    ids = full_student(db)
    result = delete(db, [ids["user"]])
    assert (result.deleted, result.attempts, result.skipped) == (1, 1, 0)
    assert count(db, "user", "id = ?", (ids["user"],)) == 0
    for table in ("session", "grp_member", "grant_", "attempt", "attempt_item"):
        assert count(db, table) == 0, table
    assert count(db, "assignment", "scope = 'student'") == 0
    assert count(db, "login_failure") == 0
    assert count(db, "grp", "id = ?", (ids["group"],)) == 1  # the group stays
    assert count(db, "profile", "id = ?", (ids["profile"],)) == 1


def test_no_audit_row_still_names_the_student(db: Connection) -> None:
    ids = full_student(db)
    # rows as older code, or a mistake, might have written them
    put_audit(
        db,
        action="user.import",
        target=f"user:{ids['user']}",
        detail={"email": "anna@school.se", "name": "Anna Andersson"},
    )
    put_audit(
        db, action="note", detail="Reset for ANNA@school.se (Anna Andersson) at 09:00"
    )
    put_audit(
        db,
        action="user.create",
        target=f"user:{ids['user']}",
        detail={"role": "student"},
        actor_id=ACTOR,
    )
    delete(db, [ids["user"]])
    text = all_audit_text(db)
    assert "anna" not in text and "andersson" not in text and "school.se" not in text


def test_the_deletion_itself_is_audited_with_a_token_not_the_email(
    db: Connection,
) -> None:
    ids = full_student(db)
    delete(db, [ids["user"]])
    [row] = audit_rows(db, "user.delete")
    assert (row["actor_id"], row["target"]) == (ACTOR, f"user:{ids['user']}")
    assert row["detail"] == {
        "status": "active",
        "attempts": 1,
        "person": audit.redaction_token(SECRET, "anna@school.se"),
    }


def test_older_rows_about_the_student_keep_their_ids_but_lose_the_person(
    db: Connection,
) -> None:
    ids = full_student(db)
    old = put_audit(
        db,
        action="user.reset_password",
        target=f"user:{ids['user']}",
        detail={},
        actor_id=ACTOR,
    )
    delete(db, [ids["user"]])
    row = db.execute("SELECT target, action FROM audit WHERE id = ?", (old,)).fetchone()
    assert (row["target"], row["action"]) == (
        f"user:{ids['user']}",
        "user.reset_password",
    )
    assert audit.list_entries(db)[0][-1].target_label == f"deleted user #{ids['user']}"


def test_other_students_are_untouched(db: Connection) -> None:
    keep = full_student(db, "bo@school.se", "Bo Berg")
    gone = full_student(db, "anna@school.se", "Anna Andersson")
    put_audit(db, target=f"user:{keep['user']}", detail={"email": "bo@school.se"})
    delete(db, [gone["user"]])
    assert count(db, "user", "id = ?", (keep["user"],)) == 1
    assert count(db, "attempt", "id = ?", (keep["attempt"],)) == 1
    assert count(db, "session", "user_id = ?", (keep["user"],)) == 1
    assert "bo@school.se" in all_audit_text(db)


def test_admins_are_never_deleted_here(db: Connection) -> None:
    admin = make_account(db, "t@school.se", role="admin")
    anna = full_student(db)["user"]
    result = delete(db, [admin, anna])
    assert (result.deleted, result.skipped) == (1, 1)
    assert count(db, "user", "id = ?", (admin,)) == 1


def test_unknown_ids_delete_nothing_and_write_nothing(db: Connection) -> None:
    result = delete(db, [999])
    assert (result.deleted, result.skipped) == (0, 0) and count(db, "audit") == 0


def test_a_bulk_delete_writes_one_row_per_student_and_one_summary(
    db: Connection,
) -> None:
    a = full_student(db, "a@school.se", "Alice A")["user"]
    b = full_student(db, "b@school.se", "Bob B")["user"]
    delete(db, [a, b], bulk=True)
    assert len(audit_rows(db, "user.delete")) == 2
    [summary] = audit_rows(db, "bulk.delete")
    assert summary["detail"] == {"students": 2, "attempts": 2, "skipped_admins": 0}


def test_a_single_delete_has_no_summary_row(db: Connection) -> None:
    delete(db, [full_student(db)["user"]])
    assert audit_rows(db, "bulk.delete") == []


def test_the_whole_delete_is_atomic(
    db: Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = full_student(db)

    def broken(*args: object, **kwargs: object) -> int:
        raise RuntimeError("disk full")

    monkeypatch.setattr(audit, "scrub", broken)
    with pytest.raises(RuntimeError):
        delete(db, [ids["user"]])
    assert (
        count(db, "user", "id = ?", (ids["user"],)) == 1 and count(db, "attempt") == 1
    )


def test_a_deleted_students_id_is_never_given_to_someone_else(db: Connection) -> None:
    admin = make_account(
        db, "t@school.se", role="admin"
    )  # a real actor: created_by is a foreign key
    ids = full_student(db)
    delete(db, [ids["user"]])
    with transaction(db):
        fresh = students.add_student(
            db,
            SECRET,
            name="New",
            email="new@school.se",
            group_ids=[],
            actor_id=admin,
            now=NOW,
        )
    assert fresh.user_id > ids["user"]


def test_delete_impact_counts_what_will_go(db: Connection) -> None:
    a = full_student(db, "a@school.se", "Alice A")
    full_student(db, "b@school.se", "Bob B")
    admin = make_account(db, "t@school.se", role="admin")
    open_attempt = make_attempt(
        db,
        a["user"],
        make_profile(db, "Q"),
        make_bank_version(db, sha256="1" * 64),
        status="in_progress",
    )
    impact = students.delete_impact(db, [a["user"], admin])
    assert open_attempt and impact == students.DeleteImpact(
        students=1, attempts=2, in_progress=1, admins_skipped=1
    )


def test_deleting_thousands_in_one_go(db: Connection) -> None:
    with transaction(db):
        for i in range(1500):
            db.execute(
                "INSERT INTO user (email, name, role, status, password_hash, created_at) VALUES (?, ?, 'student', 'active', 'x', 'x')",
                (f"s{i}@school.se", f"Student {i}"),
            )
    ids = [r[0] for r in db.execute("SELECT id FROM user")]
    with transaction(db):
        for i in ids[:1500]:
            db.execute(
                "INSERT INTO audit (at, actor_id, action, target, detail_json) VALUES ('x', 1, 'a', ?, '{}')",
                (f"user:{i}",),
            )
    assert delete(db, ids, bulk=True).deleted == 1500 and count(db, "user") == 0


def test_a_whole_day_of_failures_does_not_survive_a_delete(db: Connection) -> None:
    ids = full_student(db)
    with transaction(db):
        throttle.record_failure(
            db, "ANNA@school.se", "10.0.0.9", NOW - timedelta(hours=20)
        )
    delete(db, [ids["user"]])
    assert count(db, "login_failure") == 0


# --- claim codes in bulk (review 2026-12, WP-MQZ01) ------------------------------------------


def test_students_imported_without_codes_get_them_in_bulk_and_can_claim(
    db: Connection,
) -> None:
    from miquiz import registration

    add_setting(db, "require_claim_code", False)
    parsed = parse_students(b"name,email\nAsa,asa@school.se\nBo,bo@school.se\n")
    with transaction(db):
        imported = students.apply_import(db, SECRET, parsed, actor_id=ACTOR, now=NOW)
    assert imported.claim_codes == []
    add_setting(db, "require_claim_code", True)
    ids = [
        u
        for u in (users.get_by_email(db, e) for e in ("asa@school.se", "bo@school.se"))
        if u
    ]
    with transaction(db):
        items = students.regenerate_claim_codes(
            db, SECRET, [u.id for u in ids], actor_id=ACTOR, now=NOW
        )
    assert [i.email for i in items] == ["asa@school.se", "bo@school.se"]
    uid = registration.claim(
        db,
        SECRET,
        email="asa@school.se",
        code=items[0].code,
        password="longpassword1",
        repeat="longpassword1",
        ip="10.0.0.5",
        now=NOW,
    )
    assert uid == ids[0].id
    assert len(audit_rows(db, "user.claim_code")) == 2


def test_bulk_claim_codes_skip_students_who_cannot_claim(db: Connection) -> None:
    unclaimed = make_user(db, "u@school.se", status="unclaimed")
    active = make_account(db, "a@school.se")
    pending = make_user(db, "p@school.se", status="pending")
    admin = make_account(db, "t@school.se", role="admin")
    with transaction(db):
        items = students.regenerate_claim_codes(
            db,
            SECRET,
            [active, pending, admin, unclaimed, 999],
            actor_id=ACTOR,
            now=NOW,
        )
    assert [i.email for i in items] == ["u@school.se"]
    assert user_row(db, active)["claim_code_hash"] is None
