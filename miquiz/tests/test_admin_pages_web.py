"""The dashboard, admins and audit log pages (design §10.1)."""

from __future__ import annotations

import pytest

from datetime import timedelta

from fastapi import FastAPI
from fastapi.testclient import TestClient

from miquiz import sessions
from miquiz import dashboard
from miquiz.auth import AdminUser
from miquiz.db import Connection, transaction
from miquiz.passwords import verify_password
from tests.conftest import FROZEN_AT, ORIGIN
from tests.factories import (
    make_account,
    make_attempt,
    make_bank_version,
    make_profile,
    make_user,
)
from tests.htmltree import parse
from tests.people_helpers import add_setting, audit_rows, count, put_audit
from tests.webhelpers import Web, alerts_on, sign_in

# --- dashboard ---------------------------------------------------------------------------------------


def test_the_dashboard_shows_counts_as_a_list_of_figures(
    db: Connection, web: Web
) -> None:
    make_user(db, "a@school.se")
    make_user(db, "b@school.se", status="pending")
    page = web.page("/admin")
    figures = {
        li.find("span", class_="figure-label")
        .text(): li.find("span", class_="figure-value")
        .text()
        for li in page.find("ul", class_="figures").find_all("li")
    }
    assert figures == {
        "Active students": "1",
        "Waiting for approval": "1",
        "Exams in progress": "0",
        "Attempts today": "0",
    }


def test_alerts_link_to_the_fixing_page_only_when_it_exists(
    db: Connection, web: Web, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_user(db, "p@school.se", status="pending")
    alerts = web.page("/admin").find("section", id="alerts")
    texts = [a.text() for a in alerts.find_all("div", class_="alert")]
    assert any("waiting for approval" in t for t in texts) and any(
        "No question bank is active" in t for t in texts
    )
    assert alerts.find("a", href="/admin/students?status=pending")  # this page exists
    assert alerts.find("a", href="/admin/bank")  # and so does this one (MQ8)

    # An alert for a page a later WP builds is shown without a link.
    later = dashboard.Alert("later", "info", "Coming later.", "/admin/not-built-yet")

    def only_later(conn: Connection, now: object = None) -> list[dashboard.Alert]:
        return [later]

    monkeypatch.setattr(dashboard, "alerts", only_later)
    section = web.page("/admin").find("section", id="alerts")
    assert "Coming later." in section.text()
    assert section.find_all("a", href="/admin/not-built-yet") == []

    @app.get("/admin/not-built-yet")
    def later_page(
        user: AdminUser,
    ) -> dict[str, str]:  # pyright: ignore[reportUnusedFunction]
        return {}

    section = web.page("/admin").find("section", id="alerts")
    assert section.find("a", href="/admin/not-built-yet")


def test_no_alerts_says_all_clear(db: Connection, web: Web) -> None:
    make_bank_version(db, active=1)
    add_setting(db, "time_zone", "Europe/Stockholm")
    assert (
        "Nothing needs your attention"
        in web.page("/admin").find("section", id="alerts").text()
    )


def test_latest_submissions_are_listed_in_the_schools_zone(
    db: Connection, web: Web
) -> None:
    add_setting(db, "time_zone", "Europe/Stockholm")
    uid = make_user(db, "anna@school.se")
    with transaction(db):
        db.execute("UPDATE user SET name = 'Anna Andersson' WHERE id = ?", (uid,))
    attempt = make_attempt(
        db,
        uid,
        make_profile(db, "Midterm"),
        make_bank_version(db),
        kind="real",
        status="submitted",
    )
    with transaction(db):
        db.execute(
            "UPDATE attempt SET submitted_at = '2026-12-10T08:30:00.000000Z', passed = 1 WHERE id = ?",
            (attempt,),
        )
    row = (
        web.page("/admin").find("section", id="latest").find("tbody").find_all("tr")[0]
    )
    assert [c.text() for c in row.find_all("td")][:4] == [
        "2026-12-10 09:30",
        "Anna Andersson",
        "Midterm",
        "Real",
    ]
    assert "Passed" in row.text()


def test_the_dashboard_with_nothing_yet_is_calm_not_broken(web: Web) -> None:
    page = web.page("/admin")
    assert (
        page.find("h1").text() == "Dashboard"
        and "No exams have been submitted yet"
        in page.find("section", id="latest").text()
    )


# --- admins ---------------------------------------------------------------------------------------------------


def test_the_admin_list_marks_you_and_the_last_active_admin(
    db: Connection, web: Web
) -> None:
    rows = web.page("/admin/admins").find("tbody").find_all("tr")
    assert (
        len(rows) == 1
        and "(you)" in rows[0].text()
        and "last active admin" in rows[0].text().lower()
    )
    assert rows[0].find_all("form") == []  # no buttons that would be refused


def test_with_two_admins_the_other_can_be_reset_and_disabled(
    db: Connection, web: Web
) -> None:
    other = make_account(db, "other@school.se", role="admin")
    page = web.page("/admin/admins")
    row = next(
        tr for tr in page.find("tbody").find_all("tr") if "other@school.se" in tr.text()
    )
    assert {f.attr("action") for f in row.find_all("form")} == {
        f"/admin/admins/{other}/reset",
        f"/admin/admins/{other}/disable",
    }
    me_row = next(
        tr
        for tr in page.find("tbody").find_all("tr")
        if "teacher@school.se" in tr.text()
    )
    assert me_row.find_all("form") == []  # nothing to do to yourself here


def test_adding_an_admin_shows_the_temporary_password_once(
    db: Connection, web: Web
) -> None:
    response = web.post(
        "/admin/admins/new", {"name": "Second Teacher", "email": "second@school.se"}
    )
    assert (
        response.status_code == 200 and "no-store" in response.headers["cache-control"]
    )
    password = parse(response.text).find("code", class_="temp-password").text()
    row = db.execute(
        "SELECT role, must_change_password, password_hash FROM user WHERE email = 'second@school.se'"
    ).fetchone()
    assert (row[0], row[1]) == ("admin", 1) and verify_password(password, row[2])
    assert password not in web.get("/admin/admins").text


def test_the_new_admin_can_sign_in_and_is_made_to_change_the_password(
    db: Connection, web: Web, app: FastAPI
) -> None:
    password = (
        parse(
            web.post(
                "/admin/admins/new", {"name": "Second", "email": "second@school.se"}
            ).text
        )
        .find("code", class_="temp-password")
        .text()
    )
    with TestClient(app, headers={"Origin": ORIGIN}, follow_redirects=False) as fresh:
        page = fresh.get("/login")
        import re

        token = re.search(r'name="csrf_token" value="([^"]+)"', page.text)[1]  # type: ignore[index]
        response = fresh.post(
            "/login",
            data={
                "email": "second@school.se",
                "password": password,
                "csrf_token": token,
            },
        )
        assert (
            response.status_code == 303 and response.headers["location"] == "/password"
        )


def test_adding_an_admin_with_bad_input_shows_the_form_again(
    db: Connection, web: Web
) -> None:
    response = web.post("/admin/admins/new", {"name": "", "email": "second@school.se"})
    assert response.status_code == 400 and "needs a name" in response.text
    assert (
        parse(response.text).find("input", name="email").get("value")
        == "second@school.se"
    )
    assert count(db, "user", "role = 'admin'") == 1


def test_resetting_another_admin(db: Connection, web: Web) -> None:
    other = make_account(db, "other@school.se", role="admin")
    response = web.post(f"/admin/admins/{other}/reset")
    password = parse(response.text).find("code", class_="temp-password").text()
    assert verify_password(
        password,
        db.execute("SELECT password_hash FROM user WHERE id = ?", (other,)).fetchone()[
            0
        ],
    )


def test_the_page_refuses_to_reset_or_disable_yourself(
    db: Connection, web: Web, admin_id: int
) -> None:
    for action in ("reset", "disable"):
        response = web.post_follow(f"/admin/admins/{admin_id}/{action}")
        assert any(
            kind == "alert-bad" for kind, _ in alerts_on(parse(response.text))
        ), action
    assert (
        db.execute("SELECT status FROM user WHERE id = ?", (admin_id,)).fetchone()[0]
        == "active"
    )


def test_disable_and_enable_another_admin(db: Connection, web: Web) -> None:
    other = make_account(db, "other@school.se", role="admin")
    with transaction(db):
        session = sessions.create(db, other, FROZEN_AT)
    web.post(f"/admin/admins/{other}/disable")
    assert (
        db.execute("SELECT status FROM user WHERE id = ?", (other,)).fetchone()[0]
        == "disabled"
    )
    assert sessions.lookup(db, session.token, FROZEN_AT) is None
    web.post(f"/admin/admins/{other}/enable")
    assert (
        db.execute("SELECT status FROM user WHERE id = ?", (other,)).fetchone()[0]
        == "active"
    )


def test_a_student_id_on_an_admin_route_is_a_404(db: Connection, web: Web) -> None:
    student = make_user(db, "s@school.se")
    for action in ("reset", "disable", "enable"):
        assert web.post(f"/admin/admins/{student}/{action}").status_code == 404


def test_a_disabled_admin_is_signed_out_at_once(
    db: Connection, app: FastAPI, web: Web
) -> None:
    b = make_account(db, "b@school.se", role="admin")
    with TestClient(app, headers={"Origin": ORIGIN}, follow_redirects=False) as other:
        sign_in(other, "b@school.se")
        assert other.get("/admin").status_code == 200
        web.post(f"/admin/admins/{b}/disable")
        assert (
            other.get("/admin").status_code == 303
        )  # their session ended with the disable
    assert (
        db.execute(
            "SELECT count(*) FROM user WHERE role = 'admin' AND status = 'active'"
        ).fetchone()[0]
        == 1
    )


# --- audit log ---------------------------------------------------------------------------------------------------


def test_the_log_shows_what_was_done_with_names_and_times(
    db: Connection, web: Web, admin_id: int
) -> None:
    add_setting(db, "time_zone", "Europe/Stockholm")
    uid = make_user(db, "anna@school.se")
    put_audit(db, actor_id=admin_id, action="user.reset_password", target=f"user:{uid}")
    row = web.page("/admin/audit").find("tbody").find_all("tr")[0]
    cells = [c.text() for c in row.find_all("td")]
    assert cells[0] == "2026-12-10 10:00" and "teacher@school.se" in cells[1]
    assert cells[2] == "user.reset_password" and "anna@school.se" in cells[3]


def test_the_log_page_works_after_an_admin_acted(db: Connection, web: Web) -> None:
    web.post("/admin/groups/new", {"name": "Class 1"})
    page = web.page("/admin/audit")
    assert (
        "group.create" in page.find("tbody").text()
        and "Class 1" in page.find("tbody").text()
    )


def test_filters_by_actor_action_and_date(
    db: Connection, web: Web, admin_id: int
) -> None:
    other = make_account(db, "other@school.se", role="admin")
    put_audit(db, actor_id=admin_id, action="group.create", at=FROZEN_AT)
    put_audit(
        db, actor_id=other, action="user.disable", at=FROZEN_AT - timedelta(days=3)
    )

    def actions(query: str) -> list[str]:
        page = web.page(f"/admin/audit?{query}")
        return (
            [
                tr.find_all("td")[2].text()
                for tr in page.find_all("tbody")[0].find_all("tr")
            ]
            if page.find_all("tbody")
            else []
        )

    assert actions(f"actor={other}") == ["user.disable"]
    assert actions("action=group.create") == ["group.create"]
    assert actions("action=user.") == ["user.disable"]
    assert actions("since=2026-12-09") == ["group.create"]
    assert actions("until=2026-12-08") == ["user.disable"]
    assert actions("actor=system") == []


def test_the_filter_form_lists_admins_and_the_actions_in_the_log(
    db: Connection, web: Web, admin_id: int
) -> None:
    put_audit(db, actor_id=admin_id, action="group.create")
    form = web.page("/admin/audit").find("form", class_="filters")
    assert "teacher@school.se" in form.find("select", name="actor").text()
    assert "group.create" in [
        o.get("value") for o in form.find("select", name="action").find_all("option")
    ]


def test_bad_dates_and_ids_in_the_filter_do_not_break_the_page(web: Web) -> None:
    for query in (
        "since=yesterday",
        "until=2026-13-45",
        "actor=abc",
        "page=abc",
        "action=" + "x" * 500,
    ):
        assert web.get(f"/admin/audit?{query}").status_code == 200, query


def test_the_log_is_paged(db: Connection, web: Web) -> None:
    with transaction(db):
        for i in range(120):
            db.execute(
                "INSERT INTO audit (at, actor_id, action, target, detail_json) VALUES (?, NULL, 'x', NULL, '{}')",
                (f"2026-12-10T09:{i // 60:02}:{i % 60:02}.000000Z",),
            )
    page = web.page("/admin/audit?page=3")
    assert (
        len(page.find("tbody").find_all("tr")) == 20
        and "101–120 of 120" in page.find("nav", class_="pager").text()
    )


def test_details_are_shown_readably_and_escaped(db: Connection, web: Web) -> None:
    put_audit(db, action="x", detail={"note": "<script>alert(1)</script>", "n": 3})
    response = web.get("/admin/audit")
    assert (
        "<script>alert(1)" not in response.text
        and "&lt;script&gt;" in response.text
        and "note" in response.text
    )


def test_there_is_no_way_to_change_or_delete_the_log(db: Connection, web: Web) -> None:
    put_audit(db)
    for method in ("post", "put", "delete", "patch"):
        assert getattr(web.client, method)("/admin/audit").status_code in (403, 405)
    assert count(db, "audit") == 1


def test_every_admin_action_in_this_file_left_exactly_one_row_per_change(
    db: Connection, web: Web
) -> None:
    web.post("/admin/groups/new", {"name": "G"})
    web.post("/admin/students/new", {"name": "A", "email": "a@school.se"})
    assert [r["action"] for r in audit_rows(db)] == ["group.create", "user.create"]
