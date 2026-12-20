"""Login, logout, password change, role guards and CSRF over HTTP (§5.1–§5.4)."""

from __future__ import annotations

import re
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response

from miquiz import accounts
from miquiz.config import Config
from miquiz.db import Connection, connect, transaction
from tests.clocks import FrozenClock
from tests.conftest import ORIGIN
from tests.conftest import FROZEN_AT
from tests.factories import PASSWORD, make_account

CSRF_FIELD = re.compile(r'name="csrf_token" value="([^"]+)"')


def form_token(html: str) -> str:
    match = CSRF_FIELD.search(html)
    assert match, "no csrf_token field in the page"
    return match[1]


def login(
    client: TestClient, email: str, password: str = PASSWORD, next_: str | None = None
) -> Response:
    page = client.get("/login")
    data = {"email": email, "password": password, "csrf_token": form_token(page.text)}
    if next_ is not None:
        data["next"] = next_
    return client.post("/login", data=data)


def browser(app: FastAPI, ip: str = "testclient") -> TestClient:
    return TestClient(
        app, headers={"Origin": ORIGIN}, follow_redirects=False, client=(ip, 50000)
    )


@pytest.fixture
def student(db: Connection) -> int:
    return make_account(db, "anna@school.se")


@pytest.fixture
def admin(db: Connection) -> int:
    return make_account(db, "teacher@school.se", role="admin")


@pytest.fixture
def student_client(client: TestClient, student: int) -> Iterator[TestClient]:
    response = login(client, "anna@school.se")
    assert response.status_code == 303
    yield client


def session_count(config: Config) -> int:
    conn = connect(config.db_path)
    try:
        return int(conn.execute("SELECT count(*) FROM session").fetchone()[0])
    finally:
        conn.close()


# --- login page ------------------------------------------------------------------


def test_login_page_sets_a_pre_session_csrf_cookie(client: TestClient) -> None:
    response = client.get("/login")
    assert response.status_code == 200
    cookie = response.cookies.get("miquiz_pre_csrf")
    assert cookie and form_token(response.text) == cookie
    header = response.headers["set-cookie"].lower()
    assert "httponly" in header and "samesite=strict" in header
    assert 'autocomplete="username"' in response.text
    assert 'autocomplete="current-password"' in response.text


def test_login_page_keeps_the_same_pre_csrf_token(client: TestClient) -> None:
    first = form_token(client.get("/login").text)
    assert form_token(client.get("/login").text) == first


# --- logging in --------------------------------------------------------------------


def test_successful_login_sets_a_session_cookie(
    client: TestClient, student: int
) -> None:
    response = login(client, "anna@school.se")
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    header = response.headers["set-cookie"].lower()
    assert "miquiz_session=" in header
    assert "httponly" in header and "samesite=lax" in header
    assert "secure" not in header
    assert client.get("/").headers["location"] == "/student"
    assert client.get("/student").status_code == 200


def test_login_is_case_insensitive_on_email(client: TestClient, student: int) -> None:
    assert login(client, "  ANNA@School.SE ").status_code == 303


def test_cookie_secure_when_configured(
    app: FastAPI, config: Config, student: int
) -> None:
    # Behind an HTTPS proxy: a browser sends Secure cookies only over https.
    app.state.config = Config(data_dir=config.data_dir, cookie_secure=True)
    with TestClient(
        app,
        base_url="https://testserver",
        headers={"Origin": "https://testserver"},
        follow_redirects=False,
    ) as client:
        assert "secure" in client.get("/login").headers["set-cookie"].lower()
        response = login(client, "anna@school.se")
    assert response.status_code == 303
    assert "secure" in response.headers["set-cookie"].lower()


def test_admin_lands_on_the_admin_page(client: TestClient, admin: int) -> None:
    login(client, "teacher@school.se")
    assert client.get("/").headers["location"] == "/admin"
    assert client.get("/admin").status_code == 200


def test_wrong_password_and_unknown_email_look_identical(
    client: TestClient, student: int
) -> None:
    wrong = login(client, "anna@school.se", "not the password")
    unknown = login(client, "nobody@school.se", "not the password")
    assert wrong.status_code == unknown.status_code == 400
    assert wrong.text == unknown.text
    assert "E-mail or password is incorrect" in wrong.text


def test_unclaimed_account_gets_the_generic_error(
    client: TestClient, db: Connection
) -> None:
    with transaction(db):
        db.execute(
            "INSERT INTO user (email, name, role, status, created_at)"
            " VALUES ('new@school.se', 'New', 'student', 'unclaimed', 'x')"
        )
    response = login(client, "new@school.se", "")
    assert response.status_code == 400
    assert "E-mail or password is incorrect" in response.text


@pytest.mark.parametrize(
    ("status", "message"),
    [("pending", "waiting for approval"), ("disabled", "disabled")],
)
def test_inactive_accounts_get_no_session(
    client: TestClient, db: Connection, config: Config, status: str, message: str
) -> None:
    make_account(db, "p@school.se", status=status)
    response = login(client, "p@school.se")
    assert response.status_code == 403
    assert message in response.text
    assert session_count(config) == 0


def test_next_parameter_is_followed_only_when_local(
    client: TestClient, admin: int
) -> None:
    assert (
        login(client, "teacher@school.se", next_="/admin").headers["location"]
        == "/admin"
    )
    for bad in ("//evil.example", "https://evil.example", "/\\evil", "admin"):
        response = login(client, "teacher@school.se", next_=bad)
        assert response.headers["location"] == "/", bad


def test_protected_page_redirects_to_login_with_next(client: TestClient) -> None:
    response = client.get("/admin")
    assert response.status_code == 303
    assert response.headers["location"] == "/login?next=%2Fadmin"
    assert client.get("/").headers["location"] == "/login"


def test_unauthenticated_post_is_401(client: TestClient) -> None:
    assert client.post("/logout").status_code == 401


# --- CSRF and Origin -----------------------------------------------------------------


def test_login_without_or_with_a_wrong_pre_csrf_token_is_403(
    client: TestClient, student: int
) -> None:
    client.get("/login")
    data = {"email": "anna@school.se", "password": PASSWORD}
    assert client.post("/login", data=data).status_code == 403
    assert client.post("/login", data={**data, "csrf_token": "x"}).status_code == 403


def test_login_without_the_pre_csrf_cookie_is_403(app: FastAPI, student: int) -> None:
    with browser(app) as client:
        token = form_token(client.get("/login").text)
        client.cookies.clear()
        data = {"email": "anna@school.se", "password": PASSWORD, "csrf_token": token}
        assert client.post("/login", data=data).status_code == 403


def test_session_csrf_is_required_on_unsafe_requests(
    student_client: TestClient,
) -> None:
    assert student_client.post("/logout").status_code == 403
    assert (
        student_client.post("/logout", data={"csrf_token": "wrong"}).status_code == 403
    )
    page = student_client.get("/student")
    token = form_token(page.text)
    assert (
        student_client.post("/logout", headers={"X-CSRF-Token": token}).status_code
        == 303
    )


def test_session_csrf_in_a_form_field(student_client: TestClient) -> None:
    token = form_token(student_client.get("/student").text)
    assert student_client.post("/logout", data={"csrf_token": token}).status_code == 303


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": "http://evil.example"},
        {"Origin": "null"},
        {"Origin": "http://testserver.evil.example"},
    ],
)
def test_foreign_origin_is_403(app: FastAPI, headers: dict[str, str]) -> None:
    with TestClient(app, headers=headers, follow_redirects=False) as client:
        response = client.post("/login", data={})
    assert response.status_code == 403
    assert "cross-origin" in response.text.lower()


def test_referer_is_used_when_origin_is_missing(app: FastAPI, student: int) -> None:
    with TestClient(app, follow_redirects=False) as client:
        token = form_token(client.get("/login").text)
        data = {"email": "anna@school.se", "password": PASSWORD, "csrf_token": token}
        assert client.post("/login", data=data).status_code == 403  # neither header
        response = client.post(
            "/login", data=data, headers={"Referer": "http://testserver/login"}
        )
        assert response.status_code == 303


# --- roles and forced password change --------------------------------------------------


def test_student_cannot_reach_admin_pages(student_client: TestClient) -> None:
    assert student_client.get("/admin").status_code == 403


def test_admin_is_not_a_student(client: TestClient, admin: int) -> None:
    login(client, "teacher@school.se")
    assert client.get("/student").status_code == 403


def test_forced_password_change_redirects_everything_else(
    client: TestClient, db: Connection
) -> None:
    make_account(db, "f@school.se", must_change_password=True)
    response = login(client, "f@school.se")
    assert response.headers["location"] == "/password"
    assert client.get("/student").headers["location"] == "/password"
    assert client.get("/").headers["location"] == "/password"
    page = client.get("/password")
    assert page.status_code == 200
    assert (
        client.post("/logout", data={"csrf_token": form_token(page.text)}).status_code
        == 303
    )


# --- changing the password ----------------------------------------------------------------


def change(
    client: TestClient, current: str, new: str, repeat: str | None = None
) -> Response:
    token = form_token(client.get("/password").text)
    return client.post(
        "/password",
        data={
            "current_password": current,
            "new_password": new,
            "repeat_password": new if repeat is None else repeat,
            "csrf_token": token,
        },
    )


@pytest.mark.parametrize(
    ("current", "new", "repeat", "message"),
    [
        ("wrong password!", "a brand new password", None, "Current password is wrong"),
        (PASSWORD, "short", None, "at least 10"),
        (PASSWORD, "anna@school.se", None, "e-mail"),
        (PASSWORD, "a brand new password", "a different one!!", "do not match"),
    ],
)
def test_password_change_rejections(
    student_client: TestClient, current: str, new: str, repeat: str | None, message: str
) -> None:
    response = change(student_client, current, new, repeat)
    assert response.status_code == 400
    assert message in response.text


def test_password_change_revokes_other_sessions_and_clears_the_flag(
    app: FastAPI, db: Connection, config: Config
) -> None:
    user = make_account(db, "f@school.se", must_change_password=True)
    with browser(app) as other:
        login(other, "f@school.se")
        with browser(app) as me:
            login(me, "f@school.se")
            response = change(me, PASSWORD, "a brand new password")
            assert response.status_code == 303
            assert response.headers["location"] == "/"
            assert me.get("/student").status_code == 200
        assert other.get("/student").headers["location"].startswith("/login")
    row = db.execute(
        "SELECT must_change_password FROM user WHERE id = ?", (user,)
    ).fetchone()
    assert row[0] == 0
    with browser(app) as fresh:
        assert login(fresh, "f@school.se", "a brand new password").status_code == 303


# --- logout, reset and disable ----------------------------------------------------------------


def test_logout_deletes_the_session(student_client: TestClient, config: Config) -> None:
    token = form_token(student_client.get("/student").text)
    cookie = student_client.cookies.get("miquiz_session")
    response = student_client.post("/logout", data={"csrf_token": token})
    assert response.headers["location"] == "/login"
    assert session_count(config) == 0
    student_client.cookies.set("miquiz_session", cookie or "")
    assert student_client.get("/student").status_code == 303


def test_reset_revokes_sessions_and_forces_a_change(
    student_client: TestClient, db: Connection, student: int, frozen_clock: FrozenClock
) -> None:
    with transaction(db):
        temporary = accounts.reset_password(
            db, student, actor_id=None, now=frozen_clock()
        )
    assert student_client.get("/student").headers["location"].startswith("/login")
    response = login(student_client, "anna@school.se", temporary)
    assert response.headers["location"] == "/password"


def test_disabling_ends_the_session(
    student_client: TestClient, db: Connection, student: int
) -> None:
    with transaction(db):
        db.execute("UPDATE user SET status = 'disabled' WHERE id = ?", (student,))
    assert student_client.get("/student").headers["location"].startswith("/login")


# --- throttling over HTTP ------------------------------------------------------------------------


def test_pair_lockout_blocks_even_the_right_password(
    client: TestClient, student: int, sleeps: list[float]
) -> None:
    for _ in range(10):
        login(client, "anna@school.se", "wrong password!")
    assert sleeps and max(sleeps) == 5.0
    response = login(client, "anna@school.se")
    assert response.status_code == 429
    assert "Too many failed sign-ins" in response.text


def test_lockout_does_not_reach_another_computer(app: FastAPI, student: int) -> None:
    with browser(app, ip="10.0.0.1") as attacker:
        for _ in range(10):
            login(attacker, "anna@school.se", "wrong password!")
        assert login(attacker, "anna@school.se").status_code == 429
    with browser(app, ip="10.0.0.2") as anna:
        assert login(anna, "anna@school.se").status_code == 303


def test_a_classroom_behind_one_ip_is_slowed_not_blocked(
    app: FastAPI, student: int, sleeps: list[float]
) -> None:
    with browser(app, ip="10.0.0.1") as room:
        for i in range(50):
            login(room, f"pupil{i}@school.se", "wrong password!")
        sleeps.clear()
        assert login(room, "anna@school.se").status_code == 303
    assert sleeps and sleeps[0] > 0


def test_lockout_expires_after_15_minutes(
    client: TestClient, student: int, frozen_clock: FrozenClock
) -> None:
    for _ in range(10):
        login(client, "anna@school.se", "wrong password!")
    frozen_clock.advance(minutes=15)
    assert login(client, "anna@school.se").status_code == 303


# --- security headers and limits ---------------------------------------------------------------------


@pytest.mark.parametrize("path", ["/login", "/healthz"])
def test_security_headers_on_public_responses(client: TestClient, path: str) -> None:
    headers = client.get(path).headers
    csp = headers["content-security-policy"]
    for part in (
        "default-src 'self'",
        "style-src 'self'",
        "img-src 'self' data:",
        "frame-ancestors 'none'",
        "form-action 'self'",
        "base-uri 'none'",
    ):
        assert part in csp
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["referrer-policy"] == "same-origin"
    assert headers["cache-control"] == "no-store"


def test_security_headers_on_an_authenticated_page(student_client: TestClient) -> None:
    headers = student_client.get("/student").headers
    assert "frame-ancestors 'none'" in headers["content-security-policy"]
    assert headers["cache-control"] == "no-store"


def test_csp_hash_matches_every_inline_script(client: TestClient) -> None:
    import base64
    import hashlib

    response = client.get("/login")
    scripts = re.findall(r"<script>(.*?)</script>", response.text, re.S)
    assert scripts, "the theme script must be inline (no flash before CSS)"
    csp = response.headers["content-security-policy"]
    for body in scripts:
        digest = base64.b64encode(hashlib.sha256(body.encode()).digest()).decode()
        assert f"'sha256-{digest}'" in csp
    assert "unsafe-inline" not in csp and "unsafe-eval" not in csp


def test_bodies_over_64_kb_are_refused(client: TestClient) -> None:
    response = client.post(
        "/login",
        content=b"x" * (64 * 1024 + 1),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert response.status_code == 413


def test_chunked_bodies_over_the_limit_are_refused(client: TestClient) -> None:
    def chunks() -> Iterator[bytes]:
        for _ in range(70):
            yield b"x" * 1024

    response = client.post(
        "/login",
        content=chunks(),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert response.status_code == 413


def test_session_refresh_keeps_an_active_user_logged_in(
    student_client: TestClient, frozen_clock: FrozenClock
) -> None:
    for _ in range(5):
        frozen_clock.advance(hours=10)
        assert student_client.get("/student").status_code == 200
    frozen_clock.advance(hours=13)
    assert student_client.get("/student").status_code == 303


def test_next_keeps_the_query_string(client: TestClient) -> None:
    response = client.get("/admin?tab=all")
    assert response.headers["location"] == "/login?next=%2Fadmin%3Ftab%3Dall"


def test_referer_that_is_not_a_url_is_refused(app: FastAPI) -> None:
    with TestClient(app, headers={"Referer": "about:blank"}) as client:
        assert client.post("/login", data={}).status_code == 403


def test_account_operations_refuse_bad_input(db: Connection) -> None:
    from miquiz.accounts import AccountError, create_admin

    with pytest.raises(AccountError, match="name"):
        with transaction(db):
            create_admin(
                db,
                email="t@school.se",
                name="  ",
                password="a long admin password",
                actor_id=None,
                now=FROZEN_AT,
            )
    with pytest.raises(AccountError, match="no user"):
        with transaction(db):
            accounts.reset_password(db, 999, actor_id=None, now=FROZEN_AT)


def test_reset_writes_an_audit_row_without_the_password(
    db: Connection, student: int
) -> None:
    with transaction(db):
        temporary = accounts.reset_password(db, student, actor_id=None, now=FROZEN_AT)
    rows = db.execute("SELECT action, target, detail_json FROM audit").fetchall()
    assert [(r["action"], r["target"]) for r in rows] == [
        ("user.reset_password", f"user:{student}")
    ]
    assert temporary not in rows[0]["detail_json"]
