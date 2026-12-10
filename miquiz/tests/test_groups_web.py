"""The group pages (design §5.5, §6.2)."""

from __future__ import annotations

import pytest

from miquiz import groups
from miquiz.db import Connection, transaction
from tests.factories import (
    make_account,
    make_attempt,
    make_bank_version,
    make_profile,
    make_user,
)
from tests.htmltree import parse
from tests.people_helpers import (
    add_member,
    add_setting,
    audit_rows,
    count,
    make_group,
    members_of,
)
from tests.webhelpers import Web, alerts_on


def group_named(db: Connection, name: str) -> groups.Group:
    found = [g for g in groups.list_groups(db) if g.name == name]
    assert found, name
    return found[0]


# --- list and create --------------------------------------------------------------------------------


def test_the_list_shows_each_group_with_its_size_and_code_state(
    db: Connection, web: Web
) -> None:
    a = make_group(db, "Class 1", reg_code="Autumn-26")
    make_group(db, "Class 2")
    add_member(db, a, make_user(db, "a@school.se"))
    rows = [
        [c.text() for c in tr.find_all("td")]
        for tr in web.page("/admin/groups").find("tbody").find_all("tr")
    ]
    assert [(r[0], r[1], r[2]) for r in rows] == [
        ("Class 1", "1", "Yes"),
        ("Class 2", "0", "No"),
    ]
    assert (
        "Autumn-26" not in web.get("/admin/groups").text
    )  # the code itself is on the group's own page


def test_an_empty_list_invites_creating_one(web: Web) -> None:
    assert (
        "No groups yet"
        in web.page("/admin/groups").find("div", class_="empty-state").text()
    )


def test_creating_a_group(db: Connection, web: Web) -> None:
    response = web.post(
        "/admin/groups/new", {"name": " Class 1 ", "description": "Autumn"}
    )
    assert response.status_code == 303
    g = group_named(db, "Class 1")
    assert response.headers["location"] == f"/admin/groups/{g.id}"
    assert ("alert-ok", "Created the group Class 1.") in alerts_on(
        parse(web.follow(response).text)
    )


@pytest.mark.parametrize(
    ("name", "text"),
    [("", "needs a name"), ("x" * 61, "60 characters"), ("A\x07", "control character")],
)
def test_bad_group_names_are_explained(
    db: Connection, web: Web, name: str, text: str
) -> None:
    response = web.post("/admin/groups/new", {"name": name})
    assert (
        response.status_code == 400 and text in response.text and count(db, "grp") == 0
    )


def test_a_duplicate_name_is_refused(db: Connection, web: Web) -> None:
    make_group(db, "Class 1")
    response = web.post("/admin/groups/new", {"name": "class 1"})
    assert response.status_code == 400 and "already exists" in response.text


# --- the group page -----------------------------------------------------------------------------------------


def test_the_group_page_lists_members_and_the_code(db: Connection, web: Web) -> None:
    gid = make_group(db, "Class 1", reg_code="Autumn-26", description="Autumn term")
    uid = make_user(db, "anna@school.se")
    add_member(db, gid, uid)
    page = web.page(f"/admin/groups/{gid}")
    assert page.find("h1").text() == "Class 1"
    assert page.find("code", class_="reg-code").text() == "Autumn-26"
    assert page.find("table").find("a", href=f"/admin/students/{uid}").text() == "anna"
    assert "Autumn term" in page.find("main").text()


def test_a_missing_group_is_a_404(web: Web) -> None:
    assert web.get("/admin/groups/999").status_code == 404
    assert web.post("/admin/groups/999/rename", {"name": "x"}).status_code == 404


def test_renaming(db: Connection, web: Web) -> None:
    gid = make_group(db, "Old")
    response = web.post_follow(
        f"/admin/groups/{gid}/rename", {"name": "New", "description": "Text"}
    )
    assert ("alert-ok", "Saved the group.") in alerts_on(parse(response.text))
    assert group_named(db, "New").description == "Text"


def test_a_failed_rename_goes_back_with_the_reason(db: Connection, web: Web) -> None:
    make_group(db, "Taken")
    gid = make_group(db, "Mine")
    response = web.post_follow(f"/admin/groups/{gid}/rename", {"name": "taken"})
    assert any(
        kind == "alert-bad" and "already exists" in text
        for kind, text in alerts_on(parse(response.text))
    )
    assert group_named(db, "Mine").id == gid


def test_setting_regenerating_and_clearing_the_code(db: Connection, web: Web) -> None:
    gid = make_group(db, "Class 1")
    web.post(f"/admin/groups/{gid}/code", {"mode": "set", "code": "Autumn-26"})
    assert group_named(db, "Class 1").reg_code == "Autumn-26"
    web.post(f"/admin/groups/{gid}/code", {"mode": "regenerate"})
    new = group_named(db, "Class 1").reg_code
    assert new and new != "Autumn-26" and len(new) == 8
    web.post(f"/admin/groups/{gid}/code", {"mode": "clear"})
    assert group_named(db, "Class 1").reg_code is None


def test_a_bad_code_or_mode_is_refused(db: Connection, web: Web) -> None:
    gid = make_group(db, "Class 1")
    followed = web.post_follow(
        f"/admin/groups/{gid}/code", {"mode": "set", "code": "ab"}
    )
    assert any(kind == "alert-bad" for kind, _ in alerts_on(parse(followed.text)))
    assert web.post(f"/admin/groups/{gid}/code", {"mode": "explode"}).status_code == 400


def test_adding_members_picks_from_students_not_in_the_group(
    db: Connection, web: Web
) -> None:
    gid = make_group(db, "Class 1")
    member, outsider = make_user(db, "in@school.se"), make_user(db, "out@school.se")
    add_member(db, gid, member)
    options = [
        o.get("value")
        for o in web.page(f"/admin/groups/{gid}")
        .find("select", name="ids")
        .find_all("option")
        if o.get("value")
    ]
    assert options == [str(outsider)]


def test_add_and_remove_members(db: Connection, web: Web) -> None:
    gid = make_group(db, "Class 1")
    a, b = make_user(db, "a@school.se"), make_user(db, "b@school.se")
    web.post(f"/admin/groups/{gid}/members", {"action": "add", "ids": [str(a), str(b)]})
    assert members_of(db, gid) == {a, b}
    response = web.post_follow(
        f"/admin/groups/{gid}/members", {"action": "remove", "ids": [str(a)]}
    )
    assert members_of(db, gid) == {b} and (
        "alert-ok",
        "Removed 1 student from the group.",
    ) in alerts_on(parse(response.text))


def test_adding_nobody_says_so(db: Connection, web: Web) -> None:
    gid = make_group(db, "Class 1")
    response = web.post_follow(f"/admin/groups/{gid}/members", {"action": "add"})
    assert ("alert-warn", "Select at least one student first.") in alerts_on(
        parse(response.text)
    )


# --- delete the group ------------------------------------------------------------------------------------------


def test_deleting_a_group_shows_its_impact_first(db: Connection, web: Web) -> None:
    gid = make_group(db, "Class 1")
    add_member(db, gid, make_user(db, "a@school.se"))
    page = web.page(f"/admin/groups/{gid}/delete")
    assert (
        "1 student" in page.find("main").text()
        and "keeps their accounts" in page.find("main").text()
    )
    assert count(db, "grp", "id = ?", (gid,)) == 1


def test_confirming_deletes_the_group_and_keeps_the_students(
    db: Connection, web: Web
) -> None:
    gid = make_group(db, "Class 1")
    uid = make_user(db, "a@school.se")
    add_member(db, gid, uid)
    response = web.post_follow(f"/admin/groups/{gid}/delete", {"confirm": "yes"})
    assert response.url.path == "/admin/groups" and (
        "alert-ok",
        "Deleted the group Class 1.",
    ) in alerts_on(parse(response.text))
    assert count(db, "grp") == 0 and count(db, "user", "id = ?", (uid,)) == 1


def test_the_default_group_cannot_be_deleted(db: Connection, web: Web) -> None:
    gid = make_group(db, "Default")
    add_setting(db, "default_group_id", gid)
    response = web.post_follow(f"/admin/groups/{gid}/delete", {"confirm": "yes"})
    assert any(
        kind == "alert-bad" and "default group" in text
        for kind, text in alerts_on(parse(response.text))
    )
    assert count(db, "grp") == 1


def test_deleting_without_confirming_does_nothing(db: Connection, web: Web) -> None:
    gid = make_group(db, "Class 1")
    assert (
        web.post(f"/admin/groups/{gid}/delete").status_code == 400
        and count(db, "grp") == 1
    )


# --- delete all students in a group ---------------------------------------------------------------------------------


def test_delete_students_asks_for_the_count_and_keeps_the_group(
    db: Connection, web: Web
) -> None:
    gid = make_group(db, "Class 1")
    ids = [make_user(db, f"s{i}@school.se") for i in range(3)]
    for i in ids:
        add_member(db, gid, i)
    page = web.page(f"/admin/groups/{gid}/delete-students")
    assert (
        "3 students" in page.find("main").text()
        and "group itself is kept" in page.find("main").text()
    )
    form = page.find("main").find("form", method="post")
    assert form.find("input", name="expected").get("value") == "3"
    assert (
        web.post(
            f"/admin/groups/{gid}/delete-students", {"expected": "3", "typed": "2"}
        ).status_code
        == 400
    )
    assert count(db, "user", "role = 'student'") == 3
    response = web.post_follow(
        f"/admin/groups/{gid}/delete-students", {"expected": "3", "typed": "3"}
    )
    assert ("alert-ok", "Deleted 3 students and 0 attempts.") in alerts_on(
        parse(response.text)
    )
    assert (
        count(db, "user", "role = 'student'") == 0
        and count(db, "grp", "id = ?", (gid,)) == 1
    )


def test_delete_students_leaves_students_of_other_groups_and_skips_admins(
    db: Connection, web: Web, admin_id: int
) -> None:
    gid, other = make_group(db, "Class 1"), make_group(db, "Class 2")
    mine, theirs, both = (
        make_user(db, "a@school.se"),
        make_user(db, "b@school.se"),
        make_user(db, "c@school.se"),
    )
    add_member(db, gid, mine)
    add_member(db, other, theirs)
    for g in (gid, other):
        add_member(db, g, both)
    with transaction(db):  # an admin who is a member of the group
        db.execute(
            "INSERT INTO grp_member (grp_id, user_id) VALUES (?, ?)", (gid, admin_id)
        )
    web.post(f"/admin/groups/{gid}/delete-students", {"expected": "2", "typed": "2"})
    remaining = {r[0] for r in db.execute("SELECT email FROM user")}
    assert remaining == {
        "b@school.se",
        "teacher@school.se",
    }  # `both` was in the group too, so is deleted
    assert (
        audit_rows(db, "bulk.delete")[0]["detail"]["skipped_admins"] == 0
    )  # admins are filtered before the count


def test_a_group_with_no_students_has_nothing_to_delete(
    db: Connection, web: Web
) -> None:
    gid = make_group(db, "Empty")
    assert (
        "no students"
        in web.page(f"/admin/groups/{gid}/delete-students").find("main").text().lower()
    )


def test_in_progress_exams_are_warned_about(db: Connection, web: Web) -> None:
    gid = make_group(db, "Class 1")
    uid = make_account(db, "a@school.se")
    add_member(db, gid, uid)
    make_attempt(db, uid, make_profile(db, "P"), make_bank_version(db))
    assert (
        "1 exam in progress"
        in web.page(f"/admin/groups/{gid}/delete-students").find("main").text()
    )
