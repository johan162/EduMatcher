"""Groups: create, rename, registration codes, members and delete (design §5.5)."""

from __future__ import annotations

import re

import pytest

from miquiz import groups
from miquiz.db import Connection, transaction
from miquiz.groups import GroupError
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
    add_member,
    add_setting,
    audit_rows,
    count,
    groups_of,
    members_of,
)

NOW = FROZEN_AT


def create(db: Connection, name: str = "Class 1", description: str = "") -> int:
    with transaction(db):
        return groups.create(
            db, name=name, description=description, actor_id=ACTOR, now=NOW
        )


# --- create and rename -------------------------------------------------------------------


def test_create_stores_the_group_and_audits_it(db: Connection) -> None:
    gid = create(db, "  Class 1  ", "Autumn term")
    g = groups.get(db, gid)
    assert g is not None and (g.name, g.description, g.reg_code, g.students) == (
        "Class 1",
        "Autumn term",
        None,
        0,
    )
    [row] = audit_rows(db, "group.create")
    assert (row["actor_id"], row["target"]) == (ACTOR, f"group:{gid}")


@pytest.mark.parametrize("name", ["", "   ", "x" * 61, "a\x07b", "tab\tname"])
def test_create_refuses_bad_names(db: Connection, name: str) -> None:
    with pytest.raises(GroupError):
        create(db, name)
    assert count(db, "grp") == 0 and count(db, "audit") == 0


def test_group_names_are_unique_ignoring_case(db: Connection) -> None:
    create(db, "Class 1")
    with pytest.raises(GroupError, match="already"):
        create(db, "class 1")
    assert count(db, "grp") == 1


def test_description_is_limited(db: Connection) -> None:
    with pytest.raises(GroupError, match="500"):
        create(db, "G", "d" * 501)


def test_rename_and_describe(db: Connection) -> None:
    gid = create(db, "Old")
    with transaction(db):
        groups.update(db, gid, name="New", description="Text", actor_id=ACTOR, now=NOW)
    g = groups.get(db, gid)
    assert g is not None and (g.name, g.description) == ("New", "Text")
    assert audit_rows(db, "group.update")[0]["target"] == f"group:{gid}"


def test_rename_to_its_own_name_in_another_case_is_allowed(db: Connection) -> None:
    gid = create(db, "class 1")
    with transaction(db):
        groups.update(db, gid, name="Class 1", description="", actor_id=ACTOR, now=NOW)
    g = groups.get(db, gid)
    assert g is not None and g.name == "Class 1"


def test_rename_cannot_take_another_groups_name(db: Connection) -> None:
    create(db, "A")
    b = create(db, "B")
    with pytest.raises(GroupError, match="already"):
        with transaction(db):
            groups.update(db, b, name="a", description="", actor_id=ACTOR, now=NOW)


def test_updating_a_missing_group_says_so(db: Connection) -> None:
    with pytest.raises(GroupError, match="no such group"):
        with transaction(db):
            groups.update(db, 99, name="x", description="", actor_id=ACTOR, now=NOW)


# --- registration codes ------------------------------------------------------------------------


def test_a_new_group_has_no_code_and_one_can_be_set(db: Connection) -> None:
    gid = create(db)
    with transaction(db):
        assert (
            groups.set_reg_code(db, gid, " Autumn-26 ", actor_id=ACTOR, now=NOW)
            == "Autumn-26"
        )
    g = groups.get(db, gid)
    assert g is not None and g.reg_code == "Autumn-26"


@pytest.mark.parametrize(
    "code",
    [
        "abc",
        "Q7ZK",
        "abcdefg",
        "x" * 33,
        "has space",
        "åäö12345",
        "semi;colon",
        "<b>1234</b>",
    ],
)
def test_codes_are_eight_to_32_plain_characters(db: Connection, code: str) -> None:
    gid = create(db)
    with pytest.raises(GroupError, match="code"):
        with transaction(db):
            groups.set_reg_code(db, gid, code, actor_id=ACTOR, now=NOW)


def test_codes_are_unique_ignoring_case(db: Connection) -> None:
    a, b = create(db, "A"), create(db, "B")
    with transaction(db):
        groups.set_reg_code(db, a, "ClassCode", actor_id=ACTOR, now=NOW)
    with pytest.raises(GroupError, match="already"):
        with transaction(db):
            groups.set_reg_code(db, b, "classcode", actor_id=ACTOR, now=NOW)


def test_regenerate_makes_a_random_unambiguous_code(db: Connection) -> None:
    gid = create(db)
    with transaction(db):
        first = groups.regenerate_reg_code(db, gid, actor_id=ACTOR, now=NOW)
        second = groups.regenerate_reg_code(db, gid, actor_id=ACTOR, now=NOW)
    assert first != second and re.fullmatch(r"[A-HJ-NP-Z2-9]{8}", second)
    g = groups.get(db, gid)
    assert g is not None and g.reg_code == second


def test_clear_removes_the_code(db: Connection) -> None:
    gid = create(db)
    with transaction(db):
        groups.set_reg_code(db, gid, "Autumn-26", actor_id=ACTOR, now=NOW)
        groups.set_reg_code(db, gid, None, actor_id=ACTOR, now=NOW)
    g = groups.get(db, gid)
    assert g is not None and g.reg_code is None


def test_the_audit_row_says_a_code_changed_but_never_what_it_is(db: Connection) -> None:
    gid = create(db)
    with transaction(db):
        groups.set_reg_code(db, gid, "Secret-Code-1", actor_id=ACTOR, now=NOW)
        groups.regenerate_reg_code(db, gid, actor_id=ACTOR, now=NOW)
        groups.set_reg_code(db, gid, None, actor_id=ACTOR, now=NOW)
    rows = audit_rows(db, "group.code")
    assert [r["detail"] for r in rows] == [
        {"change": "set"},
        {"change": "regenerate"},
        {"change": "clear"},
    ]


# --- members ----------------------------------------------------------------------------------------


def test_add_members_adds_students_once(db: Connection) -> None:
    gid = create(db)
    a, b = make_user(db, "a@x.se"), make_user(db, "b@x.se")
    with transaction(db):
        assert groups.add_members(db, gid, [a, b], actor_id=ACTOR, now=NOW) == 2
        assert (
            groups.add_members(db, gid, [a], actor_id=ACTOR, now=NOW) == 0
        )  # already there
    assert members_of(db, gid) == {a, b}
    assert (
        len(audit_rows(db, "group.add_member")) == 2
    )  # one row per student actually added


def test_admins_are_never_added(db: Connection) -> None:
    gid = create(db)
    admin = make_account(db, "t@x.se", role="admin")
    with transaction(db):
        assert groups.add_members(db, gid, [admin], actor_id=ACTOR, now=NOW) == 0
    assert members_of(db, gid) == set()


def test_unknown_user_ids_are_ignored(db: Connection) -> None:
    gid = create(db)
    with transaction(db):
        assert groups.add_members(db, gid, [12345], actor_id=ACTOR, now=NOW) == 0


def test_add_to_a_missing_group_says_so(db: Connection) -> None:
    a = make_user(db, "a@x.se")
    with pytest.raises(GroupError, match="no such group"):
        with transaction(db):
            groups.add_members(db, 99, [a], actor_id=ACTOR, now=NOW)


def test_remove_members(db: Connection) -> None:
    gid = create(db)
    a, b = make_user(db, "a@x.se"), make_user(db, "b@x.se")
    add_member(db, gid, a)
    add_member(db, gid, b)
    with transaction(db):
        assert groups.remove_members(db, gid, [a, 777], actor_id=ACTOR, now=NOW) == 1
    assert members_of(db, gid) == {b}
    assert len(audit_rows(db, "group.remove_member")) == 1


def test_member_listing_and_counts(db: Connection) -> None:
    gid = create(db, "Class 1")
    other = create(db, "Class 2")
    a = make_user(db, "anna@x.se")
    b = make_user(db, "bo@x.se", status="unclaimed")
    for u in (a, b):
        add_member(db, gid, u)
    add_member(db, other, a)
    [row] = [g for g in groups.list_groups(db) if g.id == gid]
    assert row.students == 2
    assert [(m.email, m.status) for m in groups.members(db, gid)] == [
        ("anna@x.se", "active"),
        ("bo@x.se", "unclaimed"),
    ]
    assert groups_of(db, a) == {"Class 1", "Class 2"}


def test_list_groups_is_sorted_by_name_ignoring_case(db: Connection) -> None:
    for name in ("beta", "Alpha", "gamma"):
        create(db, name)
    assert [g.name for g in groups.list_groups(db)] == ["Alpha", "beta", "gamma"]


# --- delete -----------------------------------------------------------------------------------------------


def seed_assignments(db: Connection, gid: int, student: int) -> None:
    profile = make_profile(db, "P")
    with transaction(db):
        db.execute(
            "INSERT INTO assignment (scope, target_id, kind, profile_id, created_at) VALUES ('group', ?, 'practice', ?, 'x')",
            (gid, profile),
        )
        db.execute(
            "INSERT INTO assignment (scope, target_id, kind, profile_id, created_at) VALUES ('student', ?, 'practice', ?, 'x')",
            (student, profile),
        )


def test_delete_removes_memberships_and_group_assignments_only(db: Connection) -> None:
    gid = create(db, "Doomed")
    keep = create(db, "Keeper")
    student = make_user(db, "a@x.se")
    add_member(db, gid, student)
    add_member(db, keep, student)
    attempt = make_attempt(
        db, student, make_profile(db, "Q"), make_bank_version(db), status="submitted"
    )
    seed_assignments(db, gid, student)

    with transaction(db):
        result = groups.delete(db, gid, actor_id=ACTOR, now=NOW)

    assert (result.members, result.assignments) == (1, 1)
    assert groups.get(db, gid) is None
    assert count(db, "assignment", "scope = 'group'") == 0
    assert count(db, "assignment", "scope = 'student'") == 1  # the student's own stays
    assert members_of(db, keep) == {student}
    assert count(db, "user", "id = ?", (student,)) == 1
    assert count(db, "attempt", "id = ?", (attempt,)) == 1
    [row] = audit_rows(db, "group.delete")
    assert row["detail"] == {"name": "Doomed", "members": 1, "assignments": 1}


def test_delete_does_not_touch_another_groups_assignment_with_the_same_id_as_a_user(
    db: Connection,
) -> None:
    # assignment.target_id is a user id or a group id depending on scope.
    gid = create(db)
    student = make_user(db, "a@x.se")
    seed_assignments(db, gid, student)
    assert gid == student  # the ids collide on purpose in this fixture
    with transaction(db):
        groups.delete(db, gid, actor_id=ACTOR, now=NOW)
    assert (
        count(db, "assignment", "scope = 'student' AND target_id = ?", (student,)) == 1
    )


def test_the_default_group_cannot_be_deleted(db: Connection) -> None:
    gid = create(db)
    add_setting(db, "default_group_id", gid)
    with pytest.raises(GroupError, match="default group"):
        with transaction(db):
            groups.delete(db, gid, actor_id=ACTOR, now=NOW)
    assert groups.get(db, gid) is not None


def test_deleting_a_missing_group_says_so(db: Connection) -> None:
    with pytest.raises(GroupError, match="no such group"):
        with transaction(db):
            groups.delete(db, 99, actor_id=ACTOR, now=NOW)


def test_delete_impact_matches_what_delete_does(db: Connection) -> None:
    gid = create(db)
    student = make_user(db, "a@x.se")
    add_member(db, gid, student)
    seed_assignments(db, gid, student)
    assert groups.delete_impact(db, gid) == groups.DeleteImpact(
        members=1, assignments=1
    )


def test_an_eight_character_code_is_accepted(db: Connection) -> None:
    gid = create(db)
    with transaction(db):
        assert (
            groups.set_reg_code(db, gid, "abcdefgh", actor_id=ACTOR, now=NOW)
            == "abcdefgh"
        )
