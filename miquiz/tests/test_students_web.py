"""The student pages: list, add, import, detail, bulk actions and delete."""

from __future__ import annotations

import re

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from miquiz import claims
from miquiz.config import Config
from miquiz.db import Connection, transaction
from miquiz.passwords import hash_password, verify_password
from miquiz.repo import users
from tests.factories import (
    make_account,
    make_attempt,
    make_bank_version,
    make_profile,
    make_user,
)
from tests.htmltree import Node, parse
from tests.people_helpers import (
    add_member,
    all_audit_text,
    audit_rows,
    count,
    groups_of,
    make_group,
)
from tests.webhelpers import Web, alerts_on


def rows_of(page: Node) -> list[list[str]]:
    table = page.find("table", class_="table")
    return [
        [c.text() for c in tr.find_all("td")]
        for tr in table.find("tbody").find_all("tr")
    ]


def student(db: Connection, email: str, name: str, status: str = "active") -> int:
    uid = make_user(db, email, status=status)
    with transaction(db):
        db.execute("UPDATE user SET name = ? WHERE id = ?", (name, uid))
    return uid


# --- access ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "path",
    [
        "/admin/students",
        "/admin/students/new",
        "/admin/students/import",
        "/admin/students/1",
        "/admin/groups",
        "/admin/admins",
        "/admin/audit",
    ],
)
def test_pages_are_for_admins_only(
    client: TestClient, db: Connection, path: str
) -> None:
    make_account(db, "anna@school.se")
    assert (
        client.get(path).status_code == 303
    )  # not signed in: sent to the sign-in page
    from tests.webhelpers import sign_in

    sign_in(client, "anna@school.se")
    assert client.get(path).status_code == 403  # a student


@pytest.mark.parametrize(
    ("path", "data"),
    [
        ("/admin/students/new", {"name": "A", "email": "a@school.se"}),
        ("/admin/students/bulk", {"action": "approve", "ids": ["1"]}),
        ("/admin/students/1/disable", {}),
        ("/admin/groups/new", {"name": "G"}),
        ("/admin/admins/new", {"name": "A", "email": "a@school.se"}),
    ],
)
def test_changes_need_the_csrf_token(
    web: Web, path: str, data: dict[str, object]
) -> None:
    assert web.client.post(path, data=data).status_code == 403


# --- the list ---------------------------------------------------------------------------------------


def test_the_list_shows_students_with_status_groups_and_counts(
    db: Connection, web: Web
) -> None:
    anna = student(db, "anna@school.se", "Anna Andersson")
    student(db, "bo@school.se", "Bo Berg", status="pending")
    add_member(db, make_group(db, "Class 1"), anna)
    page = web.page("/admin/students")
    assert page.find("h1").text() == "Students"
    rows = rows_of(page)
    assert [r[1:5] for r in rows] == [
        ["Anna Andersson", "anna@school.se", "Active", "Class 1"],
        ["Bo Berg", "bo@school.se", "Pending approval", ""],
    ]


def test_names_are_links_to_the_detail_page(db: Connection, web: Web) -> None:
    uid = student(db, "anna@school.se", "Anna Andersson")
    link = (
        web.page("/admin/students")
        .find("table")
        .find("a", href=f"/admin/students/{uid}")
    )
    assert link.text() == "Anna Andersson"


def test_a_hostile_name_is_shown_as_text(db: Connection, web: Web) -> None:
    student(db, "x@school.se", "<script>alert(1)</script>")
    response = web.get("/admin/students")
    assert "<script>alert(1)" not in response.text and "&lt;script&gt;" in response.text


def test_search_status_and_group_filters_work_through_the_url(
    db: Connection, web: Web
) -> None:
    anna = student(db, "anna@school.se", "Anna Andersson")
    student(db, "bo@school.se", "Bo Berg", status="pending")
    group = make_group(db, "Class 1")
    add_member(db, group, anna)
    assert [r[1] for r in rows_of(web.page("/admin/students?q=berg"))] == ["Bo Berg"]
    assert [r[1] for r in rows_of(web.page("/admin/students?status=pending"))] == [
        "Bo Berg"
    ]
    assert [r[1] for r in rows_of(web.page(f"/admin/students?group={group}"))] == [
        "Anna Andersson"
    ]
    assert [r[1] for r in rows_of(web.page("/admin/students?group=none"))] == [
        "Bo Berg"
    ]


def test_the_filter_form_keeps_what_was_typed(db: Connection, web: Web) -> None:
    group = make_group(db, "Class 1")
    page = web.page(f"/admin/students?q=berg&status=pending&group={group}")
    form = page.find("form", class_="filters")
    assert form.get("method") == "get"
    assert form.find("input", name="q").get("value") == "berg"
    assert [
        o.get("value")
        for o in form.find("select", name="status").find_all("option")
        if o.has("selected")
    ] == ["pending"]
    assert [
        o.get("value")
        for o in form.find("select", name="group").find_all("option")
        if o.has("selected")
    ] == [str(group)]


def test_sorting_by_a_column_header_link(db: Connection, web: Web) -> None:
    student(db, "a@school.se", "Alpha")
    student(db, "z@school.se", "Zulu")
    assert [r[1] for r in rows_of(web.page("/admin/students?sort=name&dir=desc"))] == [
        "Zulu",
        "Alpha",
    ]
    header = web.page("/admin/students").find("thead")
    assert header.find("a", href="/admin/students?sort=email").text() == "E-mail"


def test_a_hostile_sort_or_page_does_not_break_the_page(
    db: Connection, web: Web
) -> None:
    student(db, "a@school.se", "Alpha")
    for query in (
        "sort=x;drop table user",
        "dir=sideways",
        "page=abc",
        "page=-4",
        "page=999999",
        "group=abc",
    ):
        assert web.get(f"/admin/students?{query}").status_code == 200, query


def test_paging_shows_fifty_at_a_time(db: Connection, web: Web) -> None:
    for i in range(120):
        make_user(db, f"s{i:03}@school.se")
    page = web.page("/admin/students?page=2")
    assert len(rows_of(page)) == 50
    nav = page.find("nav", class_="pager")
    assert "51–100 of 120" in nav.text() and nav.find("a", rel="next").attr(
        "href"
    ).endswith("page=3")
    assert nav.find("a", rel="prev").attr("href").endswith("page=1")


def test_paging_links_keep_the_filters(db: Connection, web: Web) -> None:
    for i in range(60):
        make_user(db, f"s{i:03}@school.se")
    href = (
        web.page("/admin/students?q=s0&sort=email")
        .find("nav", class_="pager")
        .find("a", rel="next")
        .attr("href")
    )
    assert "q=s0" in href and "sort=email" in href and "page=2" in href


def test_an_empty_list_says_so_and_offers_the_next_step(web: Web) -> None:
    page = web.page("/admin/students")
    empty = page.find("div", class_="empty-state")
    assert "No students" in empty.text() and empty.find(
        "a", href="/admin/students/import"
    )


def test_a_search_with_no_match_is_not_the_empty_start_state(
    db: Connection, web: Web
) -> None:
    student(db, "a@school.se", "Alpha")
    assert "No student matches" in web.page("/admin/students?q=zzz").find("main").text()


def test_each_row_has_a_labelled_checkbox(db: Connection, web: Web) -> None:
    uid = student(db, "anna@school.se", "Anna Andersson")
    box = web.page("/admin/students").find("input", type="checkbox", name="ids")
    assert box.get("value") == str(uid) and "Anna Andersson" in (
        box.get("aria-label") or ""
    )


def test_the_bulk_form_has_every_action_and_the_token(db: Connection, web: Web) -> None:
    student(db, "a@school.se", "Alpha")
    form = web.page("/admin/students").find("form", id="bulk")
    assert form.attr("action") == "/admin/students/bulk" and form.find(
        "input", name="csrf_token"
    ).get("value")
    values = [
        o.get("value")
        for o in form.find("select", name="action").find_all("option")
        if o.get("value")
    ]
    assert values == [
        "approve",
        "reject",
        "disable",
        "enable",
        "reset",
        "claim_codes",
        "add_group",
        "remove_group",
        "assign_practice",
        "assign_real",
        "grant",
        "delete",
    ]


# --- add one student -------------------------------------------------------------------------------


def test_the_add_form(web: Web, db: Connection) -> None:
    make_group(db, "Class 1")
    form = web.page("/admin/students/new").find("main").find("form", method="post")
    assert {
        i.get("name") for i in form.find_all("input") if i.get("type") != "hidden"
    } >= {"name", "email", "groups"}
    assert form.find("label", for_="name") is not None


def test_adding_shows_the_claim_code_once(db: Connection, web: Web) -> None:
    group = make_group(db, "Class 1")
    response = web.post(
        "/admin/students/new",
        {"name": "Anna Andersson", "email": "Anna@School.se", "groups": [str(group)]},
    )
    assert (
        response.status_code == 200
    )  # the page that shows the code is the result, not a redirect
    page = parse(response.text)
    code = page.find("code", class_="claim-code").text()
    assert re.fullmatch(r"[A-HJ-NP-Z2-9]{8}", code)
    user = users.get_by_email(db, "anna@school.se")
    assert user is not None and groups_of(db, user.id) == {"Class 1"}
    stored = db.execute(
        "SELECT claim_code_hash FROM user WHERE id = ?", (user.id,)
    ).fetchone()[0]
    assert claims.verify(SECRET_OF(db, web), "anna@school.se", code, stored)
    assert "no-store" in response.headers["cache-control"]


def SECRET_OF(db: Connection, web: Web) -> bytes:  # noqa: N802 - the app's real key
    return web.client.app.state.secret  # type: ignore[attr-defined, no-any-return]


def test_the_code_is_not_shown_again_on_reload(db: Connection, web: Web) -> None:
    web.post("/admin/students/new", {"name": "Anna", "email": "anna@school.se"})
    page = web.page("/admin/students")
    assert page.find_all("code", class_="claim-code") == []


@pytest.mark.parametrize(
    ("fields", "text"),
    [
        ({"name": "", "email": "a@school.se"}, "needs a name"),
        ({"name": "A", "email": "not-an-email"}, "valid e-mail"),
        ({"name": "A", "email": ""}, "needs an e-mail"),
    ],
)
def test_a_bad_form_is_shown_again_with_the_reason_and_what_was_typed(
    db: Connection, web: Web, fields: dict[str, str], text: str
) -> None:
    response = web.post("/admin/students/new", fields)
    assert response.status_code == 400 and text in response.text
    page = parse(response.text)
    assert page.find("input", name="name").get("value") == fields["name"]
    assert count(db, "user", "role = 'student'") == 0


def test_a_duplicate_email_is_refused_without_naming_who_has_it(
    db: Connection, web: Web
) -> None:
    student(db, "anna@school.se", "Existing Person")
    response = web.post(
        "/admin/students/new", {"name": "New", "email": "ANNA@school.se"}
    )
    assert (
        response.status_code == 400
        and "already exists" in response.text
        and "Existing Person" not in response.text
    )


def test_adding_without_claim_codes_just_confirms(db: Connection, web: Web) -> None:
    from tests.people_helpers import add_setting

    add_setting(db, "require_claim_code", False)
    response = web.post(
        "/admin/students/new", {"name": "Anna", "email": "anna@school.se"}
    )
    assert response.status_code == 303
    assert ("alert-ok", "Added Anna.") in alerts_on(parse(web.follow(response).text))


# --- the CSV import -------------------------------------------------------------------------------------------


CSV = "name,email,groups\nAnna Andersson,anna@school.se,A1;B2\nBo Berg,bo@school.se,A1\n,broken,\n"


def upload(web: Web, text: str = CSV, name: str = "students.csv"):
    return web.post(
        "/admin/students/import",
        files={"file": (name, text.encode("utf-8"), "text/csv")},
    )


def test_the_upload_form(web: Web) -> None:
    form = web.page("/admin/students/import").find("main").find("form", method="post")
    assert form.get("enctype") == "multipart/form-data" and form.find(
        "input", type="file", name="file"
    )
    assert (
        "name,email" in web.get("/admin/students/import").text
    )  # the expected format is explained


def test_the_preview_classifies_every_row_and_writes_nothing(
    db: Connection, web: Web
) -> None:
    student(db, "bo@school.se", "Bo Existing")
    response = upload(web)
    assert response.status_code == 200
    page = parse(response.text)
    kinds = [
        tr.find("td", class_="kind").text()
        for tr in page.find("table", class_="table").find("tbody").find_all("tr")
    ]
    assert kinds == ["New", "Already exists", "Invalid"]
    assert "name is missing" in response.text
    assert (
        "A1" in page.find("p", class_="new-groups").text()
        and "B2" in page.find("p", class_="new-groups").text()
    )
    assert count(db, "user", "role = 'student'") == 1 and count(db, "grp") == 0


def test_confirming_creates_students_and_shows_the_claim_codes_once(
    db: Connection, web: Web
) -> None:
    preview = parse(upload(web).text)
    token = (
        preview.find("form", action="/admin/students/import/confirm")
        .find("input", name="token")
        .get("value")
    )
    response = web.post("/admin/students/import/confirm", {"token": token})
    assert response.status_code == 200
    page = parse(response.text)
    assert (
        "Created 2 students" in page.find("main").text()
        and "1 invalid row was skipped" in page.find("main").text()
    )
    assert (
        page.find("form", class_="download")
        .attr("action")
        .startswith("/admin/download/")
    )
    assert count(db, "user", "role = 'student'") == 2 and count(db, "grp") == 2
    assert groups_of(db, users.get_by_email(db, "anna@school.se").id) == {"A1", "B2"}  # type: ignore[union-attr]


def test_the_claim_code_csv_downloads_once_and_is_guarded(
    db: Connection, web: Web, admin_id: int
) -> None:
    token = parse(upload(web).text).find("input", name="token").get("value")
    page = parse(web.post("/admin/students/import/confirm", {"token": token}).text)
    href = page.find("form", class_="download").attr("action")
    first = web.post(href)
    assert first.status_code == 200 and first.headers["content-type"].startswith(
        "text/csv"
    )
    assert (
        'filename="claim-codes.csv"' in first.headers["content-disposition"]
        and "no-store" in first.headers["cache-control"]
    )
    text = first.content.decode("utf-8-sig")
    assert (
        text.splitlines()[0] == "name,email,claim_code"
        and "anna@school.se" in text
        and "bo@school.se" in text
    )
    assert web.post(href).status_code == 404  # gone after one download
    assert web.get(href).status_code == 405  # and a plain GET never consumes anything


def test_another_admin_cannot_take_my_download(
    db: Connection, web: Web, app: FastAPI
) -> None:
    from fastapi.testclient import TestClient

    from tests.conftest import ORIGIN
    from tests.webhelpers import sign_in

    token = parse(upload(web).text).find("input", name="token").get("value")
    href = (
        parse(web.post("/admin/students/import/confirm", {"token": token}).text)
        .find("form", class_="download")
        .attr("action")
    )
    make_account(db, "second@school.se", role="admin")
    with TestClient(app, headers={"Origin": ORIGIN}, follow_redirects=False) as other:
        csrf = sign_in(other, "second@school.se")
        assert other.post(href, data={"csrf_token": csrf}).status_code == 404
    assert web.post(href).status_code == 200  # a wrong try does not use it up


def test_confirming_twice_does_not_import_twice(db: Connection, web: Web) -> None:
    token = parse(upload(web).text).find("input", name="token").get("value")
    web.post("/admin/students/import/confirm", {"token": token})
    again = web.post("/admin/students/import/confirm", {"token": token})
    assert (
        again.status_code == 400
        and "expired" in again.text
        and "Choose a CSV file" in again.text
    )
    assert count(db, "user", "role = 'student'") == 2


def test_a_forged_or_missing_token_is_refused(web: Web) -> None:
    for token in ("", "nope", "x" * 43):
        assert (
            web.post("/admin/students/import/confirm", {"token": token}).status_code
            == 400
        )


def test_another_admin_cannot_confirm_my_preview(
    db: Connection, web: Web, app: FastAPI
) -> None:
    from fastapi.testclient import TestClient

    from tests.conftest import ORIGIN
    from tests.webhelpers import sign_in

    token = parse(upload(web).text).find("input", name="token").get("value")
    make_account(db, "second@school.se", role="admin")
    with TestClient(app, headers={"Origin": ORIGIN}, follow_redirects=False) as other:
        csrf = sign_in(other, "second@school.se")
        assert (
            other.post(
                "/admin/students/import/confirm",
                data={"token": token, "csrf_token": csrf},
            ).status_code
            == 400
        )
    assert count(db, "user", "role = 'student'") == 0


@pytest.mark.parametrize(
    ("data", "text"),
    [
        (b"", "empty"),
        (b"name\nAnna\n", "name and email"),
        ("name,email\nÅ,a@b.se\n".encode("latin-1"), "UTF-8"),
        (b"name,email\n", "no student rows"),
    ],
)
def test_a_bad_file_is_explained_on_the_upload_page(
    web: Web, data: bytes, text: str
) -> None:
    response = web.post(
        "/admin/students/import", files={"file": ("s.csv", data, "text/csv")}
    )
    assert response.status_code == 400 and text in response.text


def test_no_file_is_a_clear_error(web: Web) -> None:
    response = web.post("/admin/students/import")
    assert response.status_code == 400 and "Choose a CSV file" in response.text


def test_a_semicolon_file_with_a_bom_works(db: Connection, web: Web) -> None:
    text = "\ufeffname;email;groups\nÅsa Öberg;asa@skola.se;Klass 1\n"
    response = upload(web, text)
    assert (
        response.status_code == 200
        and "Semicolon" in response.text
        and "Åsa Öberg" in response.text
    )


def test_the_preview_escapes_what_the_file_contains(web: Web) -> None:
    response = upload(
        web, "name,email,groups\n<img src=x onerror=alert(1)>,a@school.se,<b>g</b>\n"
    )
    assert "<img src=x" not in response.text and "<b>g</b>" not in response.text


def test_a_preview_with_nothing_importable_has_no_confirm_button(web: Web) -> None:
    response = upload(web, "name,email\n,bad\n")
    assert (
        response.status_code == 200
        and "/admin/students/import/confirm" not in response.text
    )


def test_a_big_import_is_one_quick_transaction(db: Connection, web: Web) -> None:
    body = "name,email\n" + "".join(f"S{i},s{i}@school.se\n" for i in range(2000))
    token = parse(upload(web, body).text).find("input", name="token").get("value")
    assert (
        web.post("/admin/students/import/confirm", {"token": token}).status_code == 200
    )
    assert count(db, "user", "role = 'student'") == 2000


# --- detail ----------------------------------------------------------------------------------------------------


def test_the_detail_page_shows_the_account(db: Connection, web: Web) -> None:
    uid = student(db, "anna@school.se", "Anna Andersson")
    add_member(db, make_group(db, "Class 1"), uid)
    page = web.page(f"/admin/students/{uid}")
    assert page.find("h1").text() == "Anna Andersson"
    facts = page.find("dl").text()
    assert "anna@school.se" in facts and "Active" in facts and "Class 1" in facts


def test_a_missing_or_admin_id_is_a_404(
    db: Connection, web: Web, admin_id: int
) -> None:
    assert web.get("/admin/students/999").status_code == 404
    assert web.get(f"/admin/students/{admin_id}").status_code == 404
    assert web.get("/admin/students/abc").status_code == 404


def test_the_detail_page_offers_only_the_actions_that_fit(
    db: Connection, web: Web
) -> None:
    active = student(db, "a@school.se", "Active One")
    unclaimed = student(db, "u@school.se", "Unclaimed One", status="unclaimed")
    disabled = student(db, "d@school.se", "Disabled One", status="disabled")

    def actions(uid: int) -> set[str]:
        page = web.page(f"/admin/students/{uid}")
        prefix = f"/admin/students/{uid}/"
        return {
            f.attr("action")[len(prefix) :]
            for f in page.find_all("form", method="post")
            if f.attr("action").startswith(prefix)
        } - {
            "assign",
            "grant",
        }  # the exam-profile forms (MQ8), on every student

    assert actions(active) == {"disable", "reset"}
    assert actions(unclaimed) == {"disable", "reset", "claim-code"}
    assert actions(disabled) == {"enable", "reset"}
    for uid in (
        active,
        unclaimed,
        disabled,
    ):  # delete is a link to a confirmation page, not a button
        assert web.page(f"/admin/students/{uid}").find(
            "a", href=f"/admin/students/{uid}/delete"
        )


def test_the_detail_page_shows_recent_failed_sign_ins_and_a_clear_button(
    db: Connection, web: Web
) -> None:
    from miquiz import throttle
    from tests.conftest import FROZEN_AT

    uid = student(db, "anna@school.se", "Anna")
    with transaction(db):
        for _ in range(4):
            throttle.record_failure(db, "anna@school.se", "10.0.0.1", FROZEN_AT)
    page = web.page(f"/admin/students/{uid}")
    assert "4 failed sign-ins" in page.find("main").text()
    web.post(f"/admin/students/{uid}/clear-lockout")
    assert throttle.recent_failures(db, "anna@school.se", FROZEN_AT) == 0


# --- single-student actions ---------------------------------------------------------------------------------------


def test_disable_and_enable(db: Connection, web: Web) -> None:
    uid = student(db, "anna@school.se", "Anna")
    response = web.post_follow(f"/admin/students/{uid}/disable")
    assert ("alert-ok", "Anna is disabled and signed out.") in alerts_on(
        parse(response.text)
    )
    assert users.get_by_id(db, uid).status == "disabled"  # type: ignore[union-attr]
    web.post(f"/admin/students/{uid}/enable")
    assert users.get_by_id(db, uid).status == "active"  # type: ignore[union-attr]


def test_reset_shows_the_temporary_password_once(db: Connection, web: Web) -> None:
    uid = make_account(db, "anna@school.se")
    response = web.post(f"/admin/students/{uid}/reset")
    assert response.status_code == 200
    page = parse(response.text)
    password = page.find("code", class_="temp-password").text()
    assert len(password) == 12 and "no-store" in response.headers["cache-control"]
    row = db.execute(
        "SELECT password_hash, must_change_password FROM user WHERE id = ?", (uid,)
    ).fetchone()
    assert verify_password(password, row[0]) and row[1] == 1
    assert password not in web.get(f"/admin/students/{uid}").text


def test_regenerating_a_claim_code(db: Connection, web: Web) -> None:
    uid = student(db, "anna@school.se", "Anna", status="unclaimed")
    response = web.post(f"/admin/students/{uid}/claim-code")
    assert response.status_code == 200 and re.fullmatch(
        r"[A-HJ-NP-Z2-9]{8}",
        parse(response.text).find("code", class_="claim-code").text(),
    )


def test_actions_on_a_missing_student_are_a_404_not_a_crash(web: Web) -> None:
    for action in (
        "disable",
        "enable",
        "reset",
        "claim-code",
        "clear-lockout",
        "delete",
    ):
        assert web.post(f"/admin/students/999/{action}").status_code == 404, action


# --- bulk actions ----------------------------------------------------------------------------------------------------------


def test_bulk_approve_disable_and_enable(db: Connection, web: Web) -> None:
    a = student(db, "a@school.se", "A", status="pending")
    b = student(db, "b@school.se", "B", status="pending")
    response = web.post_follow(
        "/admin/students/bulk", {"action": "approve", "ids": [str(a), str(b)]}
    )
    assert ("alert-ok", "Approved 2 students.") in alerts_on(parse(response.text))
    web.post("/admin/students/bulk", {"action": "disable", "ids": [str(a)]})
    assert users.get_by_id(db, a).status == "disabled"  # type: ignore[union-attr]
    web.post("/admin/students/bulk", {"action": "enable", "ids": [str(a)]})
    assert users.get_by_id(db, a).status == "active"  # type: ignore[union-attr]


def test_bulk_add_and_remove_group(db: Connection, web: Web) -> None:
    a, b = student(db, "a@school.se", "A"), student(db, "b@school.se", "B")
    g = make_group(db, "Class 1")
    web.post(
        "/admin/students/bulk",
        {"action": "add_group", "group": str(g), "ids": [str(a), str(b)]},
    )
    assert groups_of(db, a) == groups_of(db, b) == {"Class 1"}
    web.post(
        "/admin/students/bulk",
        {"action": "remove_group", "group": str(g), "ids": [str(a)]},
    )
    assert groups_of(db, a) == set() and groups_of(db, b) == {"Class 1"}


def test_a_group_action_without_a_group_is_refused(db: Connection, web: Web) -> None:
    a = student(db, "a@school.se", "A")
    response = web.post_follow(
        "/admin/students/bulk", {"action": "add_group", "ids": [str(a)]}
    )
    assert any(kind == "alert-bad" for kind, _ in alerts_on(parse(response.text)))


def test_bulk_with_nothing_selected_says_so(web: Web) -> None:
    response = web.post_follow("/admin/students/bulk", {"action": "approve"})
    assert ("alert-warn", "Select at least one student first.") in alerts_on(
        parse(response.text)
    )


def test_an_unknown_bulk_action_is_refused(db: Connection, web: Web) -> None:
    a = student(db, "a@school.se", "A")
    assert (
        web.post(
            "/admin/students/bulk", {"action": "launch", "ids": [str(a)]}
        ).status_code
        == 400
    )


def test_junk_ids_are_ignored(db: Connection, web: Web) -> None:
    a = student(db, "a@school.se", "A", status="pending")
    web.post(
        "/admin/students/bulk",
        {"action": "approve", "ids": [str(a), "abc", "-1", "", "9" * 30]},
    )
    assert users.get_by_id(db, a).status == "active"  # type: ignore[union-attr]


def test_bulk_never_touches_admins(db: Connection, web: Web, admin_id: int) -> None:
    web.post("/admin/students/bulk", {"action": "disable", "ids": [str(admin_id)]})
    assert users.get_by_id(db, admin_id).status == "active"  # type: ignore[union-attr]


def test_select_all_matching_uses_the_filters_not_the_visible_page(
    db: Connection, web: Web
) -> None:
    for i in range(70):
        make_user(db, f"s{i:02}@school.se", status="pending")
    make_user(db, "other@school.se")
    web.post(
        "/admin/students/bulk",
        {"action": "approve", "select": "all-matching", "fstatus": "pending"},
    )
    assert count(db, "user", "role = 'student' AND status = 'pending'") == 0


def test_bulk_reset_gives_a_csv_of_temporary_passwords(
    db: Connection, web: Web
) -> None:
    ids = [make_account(db, f"s{i}@school.se") for i in range(3)]
    response = web.post(
        "/admin/students/bulk", {"action": "reset", "ids": [str(i) for i in ids]}
    )
    assert response.status_code == 200
    href = parse(response.text).find("form", class_="download").attr("action")
    csv_text = web.post(href).content.decode("utf-8-sig")
    lines = csv_text.splitlines()
    assert lines[0] == "name,email,temporary_password" and len(lines) == 4
    for line in lines[1:]:
        email, password = line.split(",")[1], line.split(",")[2]
        row = db.execute(
            "SELECT password_hash FROM user WHERE email = ?", (email,)
        ).fetchone()
        assert verify_password(password, row[0])
    assert web.post(href).status_code == 404
    assert not any(
        pw in all_audit_text(db)
        for pw in (line.split(",")[2].lower() for line in lines[1:])
    )


def test_a_bulk_reset_does_not_hold_the_write_lock_while_hashing(
    db: Connection, web: Web, config: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Hashing is slow. If the request held the database's write lock meanwhile, every
    # student's autosave would wait. So, while each password is being hashed, try to
    # write from a second connection: it must succeed at once.
    import sqlite3

    from miquiz.db import connect

    ids = [make_account(db, f"s{i}@school.se") for i in range(3)]
    could_write: list[bool] = []
    real = hash_password

    def watching(password: str) -> str:
        other = connect(config.db_path, busy_timeout_ms=30)
        try:
            with transaction(other):
                other.execute(
                    "INSERT OR REPLACE INTO setting (key, value) VALUES ('probe', '1')"
                )
            could_write.append(True)
        except sqlite3.OperationalError:
            could_write.append(False)
        finally:
            other.close()
        return real(password)

    monkeypatch.setattr("miquiz.students.hash_password", watching)
    web.post("/admin/students/bulk", {"action": "reset", "ids": [str(i) for i in ids]})
    assert could_write == [True, True, True]


# --- delete (single and bulk) ------------------------------------------------------------------------------------------------------------


def test_deleting_one_student_asks_first_and_names_the_impact(
    db: Connection, web: Web
) -> None:
    uid = make_account(db, "anna@school.se")
    make_attempt(
        db, uid, make_profile(db, "P"), make_bank_version(db), status="submitted"
    )
    page = web.page(f"/admin/students/{uid}/delete")
    assert "1 attempt" in page.find("main").text() and page.find(
        "form", method="post", action=f"/admin/students/{uid}/delete"
    )
    assert count(db, "user", "id = ?", (uid,)) == 1  # only asking so far


def test_confirming_one_delete_removes_the_student_and_the_trace(
    db: Connection, web: Web
) -> None:
    uid = student(db, "anna@school.se", "Anna Andersson")
    web.post("/admin/students/new", {"name": "Dora", "email": "dora@school.se"})
    response = web.post_follow(f"/admin/students/{uid}/delete", {"confirm": "yes"})
    assert ("alert-ok", "The student was deleted.") in alerts_on(parse(response.text))
    assert count(db, "user", "id = ?", (uid,)) == 0
    assert "anna@school.se" not in all_audit_text(
        db
    ) and "dora@school.se" not in all_audit_text(db)


def test_a_delete_without_the_confirm_field_does_nothing(
    db: Connection, web: Web
) -> None:
    uid = student(db, "anna@school.se", "Anna")
    assert web.post(f"/admin/students/{uid}/delete").status_code == 400
    assert count(db, "user", "id = ?", (uid,)) == 1


def test_bulk_delete_asks_for_the_count(db: Connection, web: Web) -> None:
    ids = [student(db, f"s{i}@school.se", f"S{i}") for i in range(3)]
    asked = web.post(
        "/admin/students/bulk", {"action": "delete", "ids": [str(i) for i in ids]}
    )
    assert asked.status_code == 200
    page = parse(asked.text)
    assert "3 students" in page.find("main").text()
    confirm = page.find("form", action="/admin/students/bulk/delete")
    assert confirm.find("input", name="expected").get("value") == "3"
    assert sorted(
        i.get("value") or "" for i in confirm.find_all("input", name="ids")
    ) == sorted(str(i) for i in ids)
    assert count(db, "user", "role = 'student'") == 3


def test_a_wrong_count_deletes_nothing(db: Connection, web: Web) -> None:
    ids = [str(student(db, f"s{i}@school.se", f"S{i}")) for i in range(3)]
    for typed in ("", "2", "four", "03", "3.0"):
        response = web.post(
            "/admin/students/bulk/delete", {"ids": ids, "expected": "3", "typed": typed}
        )
        assert response.status_code == 400, typed
    assert count(db, "user", "role = 'student'") == 3


def test_spaces_around_the_count_do_not_matter(db: Connection, web: Web) -> None:
    ids = [str(student(db, f"s{i}@school.se", f"S{i}")) for i in range(2)]
    assert (
        web.post(
            "/admin/students/bulk/delete", {"ids": ids, "expected": "2", "typed": " 2 "}
        ).status_code
        == 303
    )


def test_the_right_count_deletes_them_all_and_writes_the_summary(
    db: Connection, web: Web
) -> None:
    ids = [str(student(db, f"s{i}@school.se", f"S{i}")) for i in range(3)]
    response = web.post_follow(
        "/admin/students/bulk/delete", {"ids": ids, "expected": "3", "typed": "3"}
    )
    assert ("alert-ok", "Deleted 3 students and 0 attempts.") in alerts_on(
        parse(response.text)
    )
    assert count(db, "user", "role = 'student'") == 0
    assert (
        len(audit_rows(db, "user.delete")) == 3
        and len(audit_rows(db, "bulk.delete")) == 1
    )


def test_the_expected_count_in_the_form_cannot_be_forged_to_delete_more(
    db: Connection, web: Web
) -> None:
    ids = [str(student(db, f"s{i}@school.se", f"S{i}")) for i in range(3)]
    # the admin typed 1 and the form said 1, but three ids were smuggled in: the server recounts
    response = web.post(
        "/admin/students/bulk/delete", {"ids": ids, "expected": "1", "typed": "1"}
    )
    assert response.status_code == 400 and count(db, "user", "role = 'student'") == 3


def test_bulk_delete_skips_admins_and_says_so(
    db: Connection, web: Web, admin_id: int
) -> None:
    a = student(db, "a@school.se", "A")
    asked = web.post(
        "/admin/students/bulk", {"action": "delete", "ids": [str(a), str(admin_id)]}
    )
    assert "1 student" in asked.text and "admin account was left out" in asked.text
    ids = [str(a), str(admin_id)]
    web.post("/admin/students/bulk/delete", {"ids": ids, "expected": "1", "typed": "1"})
    assert (
        count(db, "user", "id = ?", (admin_id,)) == 1
        and count(db, "user", "id = ?", (a,)) == 0
    )


def test_deleting_all_matching_a_filter(db: Connection, web: Web) -> None:
    for i in range(60):
        make_user(db, f"p{i:02}@school.se", status="pending")
    make_user(db, "keep@school.se")
    asked = web.post(
        "/admin/students/bulk",
        {"action": "delete", "select": "all-matching", "fstatus": "pending"},
    )
    assert "60 students" in asked.text
    ids = [
        i.get("value") or ""
        for i in parse(asked.text)
        .find("form", action="/admin/students/bulk/delete")
        .find_all("input", name="ids")
    ]
    web.post(
        "/admin/students/bulk/delete", {"ids": ids, "expected": "60", "typed": "60"}
    )
    assert count(db, "user", "role = 'student'") == 1


def test_in_progress_attempts_are_called_out_before_deleting(
    db: Connection, web: Web
) -> None:
    uid = make_account(db, "anna@school.se")
    make_attempt(db, uid, make_profile(db, "P"), make_bank_version(db))
    asked = web.post("/admin/students/bulk", {"action": "delete", "ids": [str(uid)]})
    assert "1 exam in progress" in asked.text


def test_the_secret_in_the_app_matches_the_file(web: Web, config: Config) -> None:
    web.post(
        "/admin/groups/new", {"name": "G"}
    )  # any action that ends in a flash message reads the key
    assert web.client.app.state.secret == config.secret_key_path.read_bytes()  # type: ignore[attr-defined]


def test_bulk_new_claim_codes_give_a_one_time_csv_for_unclaimed_students(
    db: Connection, web: Web
) -> None:
    unclaimed = student(db, "u@school.se", "Una", status="unclaimed")
    active = student(db, "a@school.se", "Alpha")
    pending = student(db, "p@school.se", "Pia", status="pending")
    response = web.post(
        "/admin/students/bulk",
        {
            "action": "claim_codes",
            "ids": [str(i) for i in (unclaimed, active, pending)],
        },
    )
    assert response.status_code == 200
    assert "no-store" in response.headers["cache-control"]
    href = parse(response.text).find("form", class_="download").attr("action")
    lines = web.post(href).content.decode("utf-8-sig").splitlines()
    assert lines[0] == "name,email,claim_code" and len(lines) == 2
    name, email, code = lines[1].split(",")
    assert (name, email) == ("Una", "u@school.se")
    stored = db.execute(
        "SELECT claim_code_hash FROM user WHERE id = ?", (unclaimed,)
    ).fetchone()[0]
    assert claims.verify(SECRET_OF(db, web), email, code, stored)
    assert web.post(href).status_code == 404


def test_bulk_new_claim_codes_without_unclaimed_students_says_so(
    db: Connection, web: Web
) -> None:
    active = student(db, "a@school.se", "Alpha")
    page = web.follow(
        web.post(
            "/admin/students/bulk", {"action": "claim_codes", "ids": [str(active)]}
        )
    )
    assert any("claim" in text for _, text in alerts_on(parse(page.text)))
