"""The public register/claim/privacy pages, the settings page and the approval
queue, over HTTP (design §5.2, §11; workplan MQ7)."""

from __future__ import annotations

import re

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response

from miquiz import settings, students
from miquiz.config import Config
from miquiz.db import Connection, transaction
from tests.conftest import FROZEN_AT, ORIGIN
from tests.factories import make_account
from tests.people_helpers import add_setting, audit_rows, count, make_group
from tests.webhelpers import Web, alerts_on
from tests.htmltree import parse

GOOD = "a long enough password"
CSRF = re.compile(r'name="csrf_token" value="([^"]+)"')


def token(html: str) -> str:
    found = CSRF.search(html)
    assert found
    return found[1]


def secret_of(app: FastAPI) -> bytes:
    config: Config = app.state.config
    return config.secret_key_path.read_bytes()


def post_form(client: TestClient, path: str, data: dict[str, str]) -> Response:
    page = client.get("/register")
    return client.post(path, data={"csrf_token": token(page.text), **data})


def add_imported(db: Connection, app: FastAPI, email: str = "bo@school.se") -> str:
    with transaction(db):
        added = students.add_student(
            db,
            secret_of(app),
            name="Bo Ek",
            email=email,
            group_ids=[],
            actor_id=None,
            now=FROZEN_AT,
        )
    assert added.claim_code
    return added.claim_code


def claim_data(code: str, email: str = "bo@school.se") -> dict[str, str]:
    return {"email": email, "code": code, "password": GOOD, "repeat": GOOD}


# --- the register page ---------------------------------------------------------------------


def test_register_page_offers_the_claim_form_always(client: TestClient) -> None:
    page = parse(client.get("/register").text)
    forms = {f.attrs.get("action") for f in page.find_all("form")}
    assert "/claim" in forms
    assert "/register" not in forms  # self-registration is off by default
    assert "switched off" in page.find("main").text()


def test_register_form_appears_when_switched_on(
    client: TestClient, db: Connection
) -> None:
    add_setting(db, "registration_enabled", True)
    page = parse(client.get("/register").text)
    assert "/register" in {f.attrs.get("action") for f in page.find_all("form")}
    assert page.find_all("input", name="reg_code")


def test_the_code_field_is_hidden_when_codes_are_off(
    client: TestClient, db: Connection
) -> None:
    add_setting(db, "registration_enabled", True)
    add_setting(db, "require_reg_code", False)
    add_setting(db, "require_claim_code", False)
    page = parse(client.get("/register").text)
    assert not page.find_all("input", name="reg_code")
    assert not page.find_all("input", name="code")


def test_login_page_links_to_register(client: TestClient) -> None:
    assert 'href="/register"' in client.get("/login").text


# --- claim ---------------------------------------------------------------------------------


def test_a_claim_signs_the_student_in(
    client: TestClient, db: Connection, app: FastAPI
) -> None:
    code = add_imported(db, app)
    response = post_form(client, "/claim", claim_data(code))
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    assert client.get("/student").status_code == 200
    assert count(db, "user", "status = 'active'") == 1


def test_a_wrong_claim_code_gives_the_generic_answer(
    client: TestClient, db: Connection, app: FastAPI
) -> None:
    add_imported(db, app)
    wrong = post_form(client, "/claim", claim_data("WRONGCOD"))
    unknown = post_form(client, "/claim", claim_data("WRONGCOD", "nobody@school.se"))
    assert wrong.status_code == unknown.status_code == 400
    assert "could not be set up" in wrong.text
    assert wrong.text == unknown.text  # nothing tells the two apart
    assert "bo@school.se" not in wrong.text


def test_claims_are_throttled_like_sign_ins(
    client: TestClient, db: Connection, app: FastAPI
) -> None:
    code = add_imported(db, app)
    for _ in range(10):
        assert post_form(client, "/claim", claim_data("WRONGCOD")).status_code == 400
    blocked = post_form(client, "/claim", claim_data(code))
    assert blocked.status_code == 429
    assert count(db, "user", "status = 'unclaimed'") == 1


def test_a_claim_needs_the_pre_session_token(
    client: TestClient, db: Connection, app: FastAPI
) -> None:
    code = add_imported(db, app)
    client.get("/register")
    response = client.post("/claim", data={"csrf_token": "forged", **claim_data(code)})
    assert response.status_code == 403


def test_a_password_mistake_in_a_claim_is_specific(
    client: TestClient, db: Connection, app: FastAPI
) -> None:
    code = add_imported(db, app)
    data = {**claim_data(code), "repeat": "something different"}
    response = post_form(client, "/claim", data)
    assert response.status_code == 400
    assert "do not match" in response.text


# --- register ------------------------------------------------------------------------------


def test_registering_signs_in_an_active_student(
    client: TestClient, db: Connection
) -> None:
    make_group(db, "3A", reg_code="SPRING26")
    add_setting(db, "registration_enabled", True)
    response = post_form(
        client,
        "/register",
        {
            "name": "Anna Berg",
            "email": "anna@school.se",
            "reg_code": "SPRING26",
            "password": GOOD,
            "repeat": GOOD,
        },
    )
    assert response.status_code == 303
    assert client.get("/student").status_code == 200


def test_a_pending_registration_is_told_to_wait(
    client: TestClient, db: Connection
) -> None:
    add_setting(db, "registration_enabled", True)
    add_setting(db, "require_reg_code", False)
    add_setting(db, "require_approval", True)
    response = post_form(
        client,
        "/register",
        {"name": "Anna", "email": "anna@school.se", "password": GOOD, "repeat": GOOD},
    )
    assert response.status_code == 200
    assert "waiting for approval" in response.text
    assert client.get("/student").status_code == 303  # not signed in


def test_registering_an_existing_email_is_generic(
    client: TestClient, db: Connection
) -> None:
    make_account(db, "anna@school.se")
    add_setting(db, "registration_enabled", True)
    add_setting(db, "require_reg_code", False)
    response = post_form(
        client,
        "/register",
        {"name": "Anna", "email": "anna@school.se", "password": GOOD, "repeat": GOOD},
    )
    assert response.status_code == 400
    assert "could not be created" in response.text
    assert count(db, "user") == 1


def test_registering_while_switched_off_is_refused(
    client: TestClient, db: Connection
) -> None:
    response = post_form(
        client,
        "/register",
        {"name": "Anna", "email": "anna@school.se", "password": GOOD, "repeat": GOOD},
    )
    assert response.status_code == 400
    assert count(db, "user") == 0


# --- privacy -------------------------------------------------------------------------------


def test_no_privacy_notice_means_no_page_and_no_link(client: TestClient) -> None:
    assert client.get("/privacy").status_code == 404
    assert 'href="/privacy"' not in client.get("/login").text


def test_the_privacy_notice_shows_on_both_forms_and_its_page(
    client: TestClient, db: Connection
) -> None:
    add_setting(db, "registration_enabled", True)
    add_setting(db, "privacy_notice", "We keep **results** <script>x()</script>")
    page = client.get("/register").text
    assert page.count("<strong>results</strong>") == 2  # claim and register
    assert "<script>x()" not in page and "&lt;script&gt;" in page
    full = client.get("/privacy")
    assert full.status_code == 200 and "<strong>results</strong>" in full.text
    assert 'href="/privacy"' in client.get("/login").text


# --- the approval queue and reject -------------------------------------------------------------


def test_the_dashboard_lists_students_waiting_for_approval(
    web: Web, db: Connection
) -> None:
    make_account(db, "pia@school.se", status="pending")
    page = web.page("/admin")
    assert "pia@school.se" in page.find("section", id="approvals").text()


def test_approve_and_reject_from_the_queue_return_to_the_dashboard(
    web: Web, db: Connection
) -> None:
    pia = make_account(db, "pia@school.se", status="pending")
    ola = make_account(db, "ola@school.se", status="pending")
    approved = web.post(f"/admin/students/{pia}/approve", {"back": "/admin"})
    assert approved.headers["location"] == "/admin"
    rejected = web.post(f"/admin/students/{ola}/reject", {"back": "/admin"})
    assert rejected.headers["location"] == "/admin"
    assert count(db, "user", "id = ?", (ola,)) == 0
    assert len(audit_rows(db, "user.reject")) == 1


def test_reject_leaves_an_active_student_alone(web: Web, db: Connection) -> None:
    uid = make_account(db, "a@school.se")
    response = web.post_follow(f"/admin/students/{uid}/reject")
    assert count(db, "user", "id = ?", (uid,)) == 1
    assert ("alert-warn", "A was not waiting for approval.") in alerts_on(
        parse(response.text)
    )


def test_bulk_reject(web: Web, db: Connection) -> None:
    a = make_account(db, "a@school.se", status="pending")
    b = make_account(db, "b@school.se", status="pending")
    web.post("/admin/students/bulk", {"action": "reject", "ids": [str(a), str(b)]})
    assert count(db, "user", "status = 'pending'") == 0


# --- the settings page ---------------------------------------------------------------------------


def settings_form(**changes: str) -> dict[str, str]:
    form = {
        "time_zone": "Europe/Stockholm",
        "session_idle_hours": "12",
        "session_max_days": "7",
        "csv_delimiter": ",",
        "institution_name": "Lake School",
        "certificate_signer_name": "Dr. Ada Example",
        "certificate_frame_style": "old_fashioned",
        "require_reg_code": "on",
        "require_claim_code": "on",
        "email_allow_list": "",
        "default_group_id": "",
        "privacy_notice": "",
    }
    form.update(changes)
    return {k: v for k, v in form.items() if v != "off"}


def test_the_settings_page_shows_the_current_values(web: Web) -> None:
    page = web.page("/admin/settings")
    assert page.find("input", name="time_zone").get("value") == "UTC"


def test_saving_settings_stores_them_and_clears_the_zone_alert(
    web: Web, db: Connection
) -> None:
    assert "time zone is not set" in web.get("/admin").text
    response = web.post_follow(
        "/admin/settings",
        settings_form(
            registration_enabled="on", email_allow_list="school.se\n*.uni.se"
        ),
    )
    assert response.status_code == 200
    assert settings.get(db, "time_zone") == "Europe/Stockholm"
    assert settings.get(db, "registration_enabled") is True
    assert settings.get(db, "email_allow_list") == ["school.se", "*.uni.se"]
    assert settings.get(db, "certificate_signer_name") == "Dr. Ada Example"
    assert settings.get(db, "require_approval") is False  # unticked box
    assert "time zone is not set" not in web.get("/admin").text
    [row] = audit_rows(db, "settings.update")
    assert "time_zone" in row["detail"]["changed"]


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("time_zone", "Mars/Olympus", "time zone"),
        ("email_allow_list", "not a domain", "not a domain"),
        ("session_idle_hours", "0", "idle"),
        ("session_max_days", "1000", "longest"),
        ("csv_delimiter", "|", "delimiter"),
        ("default_group_id", "999", "group"),
        ("institution_name", "x" * 201, "institution"),
        ("certificate_signer_name", "x" * 201, "signer"),
        ("certificate_frame_style", "unknown", "certificate frame"),
        ("certificate_frame_style", "", "certificate frame"),
    ],
)
def test_bad_settings_are_refused_with_a_reason(
    web: Web, db: Connection, field: str, value: str, message: str
) -> None:
    response = web.post("/admin/settings", settings_form(**{field: value}))
    assert response.status_code == 400
    assert message in response.text.lower()
    assert not settings.is_set(db, "time_zone")  # nothing saved


def test_saving_a_privacy_notice_adds_the_footer_link(web: Web) -> None:
    assert 'href="/privacy"' not in web.get("/admin").text
    web.post("/admin/settings", settings_form(privacy_notice="We keep results."))
    assert 'href="/privacy"' in web.get("/admin").text


def test_the_time_zone_list_is_offered(web: Web) -> None:
    assert '<option value="Europe/Stockholm">' in web.get("/admin/settings").text


def test_a_student_cannot_reach_settings(client: TestClient, db: Connection) -> None:
    make_account(db, "s@school.se")
    from tests.webhelpers import sign_in

    sign_in(client, "s@school.se")
    assert client.get("/admin/settings").status_code == 403


def test_anonymous_settings_post_is_refused(app: FastAPI) -> None:
    with TestClient(app, headers={"Origin": ORIGIN}, follow_redirects=False) as c:
        assert c.post("/admin/settings", data={}).status_code == 401


# --- wrong registration codes are throttled (review 2026-12, WP-MQZ03) -----------------------


def test_many_wrong_codes_from_one_address_slow_registration_down(
    client: TestClient, db: Connection, sleeps: list[float]
) -> None:
    make_group(db, "3A", reg_code="SPRING26")
    add_setting(db, "registration_enabled", True)
    data = {
        "name": "X",
        "email": "x@evil.example",
        "reg_code": "WRONG123",
        "password": GOOD,
        "repeat": GOOD,
    }
    for _ in range(50):
        assert post_form(client, "/register", data).status_code == 400
    assert sleeps == []
    assert count(db, "login_failure") == 50
    post_form(client, "/register", data)
    assert sleeps and sleeps[-1] > 0
