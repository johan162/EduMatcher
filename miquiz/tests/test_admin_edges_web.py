"""The refusals and "nothing changed" answers of the admin pages."""

from __future__ import annotations

from httpx2 import Response

from miquiz import sessions
from miquiz.db import Connection, transaction
from miquiz.repo import users
from tests.conftest import FROZEN_AT
from tests.factories import make_account, make_user
from tests.htmltree import parse
from tests.people_helpers import add_member, count, make_group
from tests.test_students_web import student
from tests.webhelpers import Web, alerts_on


def flashed(web: Web, response: Response) -> list[tuple[str, str]]:
    return alerts_on(parse(web.follow(response).text))


# --- one student --------------------------------------------------------------------------------


def test_a_single_student_can_be_approved(db: Connection, web: Web) -> None:
    uid = student(db, "a@school.se", "Anna", status="pending")
    page = web.page(f"/admin/students/{uid}")
    assert page.find("form", action=f"/admin/students/{uid}/approve")
    response = web.post(f"/admin/students/{uid}/approve")
    assert ("alert-ok", "Anna is approved.") in flashed(web, response)
    assert users.get_by_id(db, uid).status == "active"  # type: ignore[union-attr]
    again = web.post(f"/admin/students/{uid}/approve")
    assert flashed(web, again) == [("alert-warn", "Anna was not waiting for approval.")]


def test_repeating_disable_or_enable_says_nothing_changed(
    db: Connection, web: Web
) -> None:
    uid = student(db, "a@school.se", "Anna", status="disabled")
    assert flashed(web, web.post(f"/admin/students/{uid}/disable")) == [
        ("alert-warn", "Anna is already disabled.")
    ]
    active = student(db, "b@school.se", "Bo")
    assert flashed(web, web.post(f"/admin/students/{active}/enable")) == [
        ("alert-warn", "Bo is not disabled.")
    ]


def test_a_pending_student_has_no_password_to_reset(db: Connection, web: Web) -> None:
    uid = student(db, "a@school.se", "Anna", status="pending")
    response = web.post(f"/admin/students/{uid}/reset")
    assert response.status_code == 303
    assert "waiting for approval" in flashed(web, response)[0][1]


def test_only_an_unclaimed_student_gets_a_new_claim_code(
    db: Connection, web: Web
) -> None:
    uid = student(db, "a@school.se", "Anna")
    response = web.post(f"/admin/students/{uid}/claim-code")
    assert response.status_code == 303
    assert flashed(web, response)[0][0] == "alert-bad"


def test_a_secret_is_not_kept_in_the_flash_cookie(db: Connection, web: Web) -> None:
    uid = student(db, "a@school.se", "Anna", status="unclaimed")
    response = web.post(f"/admin/students/{uid}/claim-code")
    assert "set-cookie" not in response.headers or "miquiz_flash" not in str(
        response.headers.get("set-cookie")
    )


# --- bulk -----------------------------------------------------------------------------------------


def test_bulk_without_an_action_asks_for_one(db: Connection, web: Web) -> None:
    uid = student(db, "a@school.se", "A")
    response = web.post("/admin/students/bulk", {"ids": [str(uid)]})
    assert flashed(web, response) == [("alert-warn", "Choose an action first.")]


def test_bulk_that_changes_nobody_says_so(db: Connection, web: Web) -> None:
    uid = student(db, "a@school.se", "A")
    for action in ("approve", "enable"):
        response = web.post(
            "/admin/students/bulk", {"action": action, "ids": [str(uid)]}
        )
        assert flashed(web, response)[0][0] == "alert-warn", action


def test_bulk_disable_says_students_are_signed_out(db: Connection, web: Web) -> None:
    uid = make_account(db, "a@school.se")
    with transaction(db):
        session = sessions.create(db, uid, FROZEN_AT)
    response = web.post(
        "/admin/students/bulk", {"action": "disable", "ids": [str(uid)]}
    )
    assert flashed(web, response) == [
        ("alert-ok", "Disabled 1 student and signed them out.")
    ]
    assert sessions.lookup(db, session.token, FROZEN_AT) is None


def test_bulk_reset_of_only_pending_students_resets_nobody(
    db: Connection, web: Web
) -> None:
    uid = student(db, "a@school.se", "A", status="pending")
    response = web.post("/admin/students/bulk", {"action": "reset", "ids": [str(uid)]})
    assert response.status_code == 303 and flashed(web, response)[0][0] == "alert-warn"


def test_bulk_group_actions_need_an_existing_group(db: Connection, web: Web) -> None:
    uid = student(db, "a@school.se", "A")
    missing = web.post(
        "/admin/students/bulk",
        {"action": "add_group", "group": "999", "ids": [str(uid)]},
    )
    assert flashed(web, missing) == [("alert-bad", "That group does not exist.")]
    group = make_group(db, "Class 1")
    again = web.post(
        "/admin/students/bulk",
        {"action": "remove_group", "group": str(group), "ids": [str(uid)]},
    )
    assert flashed(web, again) == [("alert-warn", "No student was changed.")]
    added = web.post(
        "/admin/students/bulk",
        {"action": "add_group", "group": str(group), "ids": [str(uid)]},
    )
    assert flashed(web, added) == [("alert-ok", "Added 1 student to Class 1.")]


def test_bulk_returns_to_the_filtered_page_it_came_from(
    db: Connection, web: Web
) -> None:
    uid = student(db, "a@school.se", "A", status="pending")
    response = web.post(
        "/admin/students/bulk",
        {"action": "approve", "ids": [str(uid)], "back": "?status=pending&sort=email"},
    )
    assert response.headers["location"] == "/admin/students?status=pending&sort=email"
    hostile = web.post(
        "/admin/students/bulk",
        {"action": "approve", "ids": [str(uid)], "back": "//evil.example/x"},
    )
    assert hostile.headers["location"] == "/admin/students"


def test_deleting_a_selection_of_only_admins_has_nothing_to_delete(
    web: Web, admin_id: int
) -> None:
    asked = web.post(
        "/admin/students/bulk", {"action": "delete", "ids": [str(admin_id)]}
    )
    assert "no student left to delete" in asked.text.lower()
    refused = web.post(
        "/admin/students/bulk/delete",
        {"ids": [str(admin_id)], "expected": "0", "typed": "0"},
    )
    assert refused.status_code == 400


def test_the_download_of_a_vanished_file_is_a_404(web: Web) -> None:
    assert web.post("/admin/download/not-a-token").status_code == 404


def test_a_huge_id_in_the_path_is_a_404_not_a_crash(web: Web) -> None:
    big = "9" * 30
    assert web.get(f"/admin/students/{big}").status_code == 404
    assert web.get(f"/admin/groups/{big}").status_code == 404
    assert web.post(f"/admin/admins/{big}/reset").status_code == 404


# --- groups -----------------------------------------------------------------------------------------


def test_group_members_need_a_known_action_and_a_change(
    db: Connection, web: Web
) -> None:
    gid = make_group(db, "Class 1")
    assert (
        web.post(f"/admin/groups/{gid}/members", {"action": "sideways"}).status_code
        == 400
    )
    uid = make_user(db, "a@school.se")
    add_member(db, gid, uid)
    response = web.post(
        f"/admin/groups/{gid}/members", {"action": "add", "ids": [str(uid)]}
    )
    assert flashed(web, response) == [("alert-warn", "No student was changed.")]


def test_a_group_name_clash_on_rename_keeps_both_groups(
    db: Connection, web: Web
) -> None:
    make_group(db, "A")
    gid = make_group(db, "B")
    web.post(f"/admin/groups/{gid}/rename", {"name": "a"})
    assert count(db, "grp") == 2


def test_deleting_a_missing_group_is_a_404(web: Web) -> None:
    assert web.get("/admin/groups/999/delete").status_code == 404
    assert web.post("/admin/groups/999/delete", {"confirm": "yes"}).status_code == 404
    assert web.get("/admin/groups/999/delete-students").status_code == 404


# --- admins -------------------------------------------------------------------------------------------


def test_enabling_an_admin_who_is_active_is_quietly_fine(
    db: Connection, web: Web
) -> None:
    other = make_account(db, "other@school.se", role="admin")
    response = web.post(f"/admin/admins/{other}/enable")
    assert flashed(web, response)[0][0] == "alert-ok"
