"""The page shell over HTTP: header, Display menu, htmx setup, navigation,
static files, preferences and error pages (design §5.4, §13, workplan MQ5)."""

from __future__ import annotations

import re
from collections.abc import Iterator

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response

from miquiz import __version__, navigation
from miquiz.auth import AdminUser
from miquiz.db import Connection
from miquiz.repo import users
from miquiz.db import transaction
from tests.conftest import ORIGIN
from tests.factories import PASSWORD, make_account
from tests.htmltree import Node, parse

SIZES = ["XS", "S", "M", "L", "XL", "XXL", "XXXL"]
THEMES = ["system", "light", "dark"]
CSRF_FIELD = re.compile(r'name="csrf_token" value="([^"]+)"')


def token_of(html: str) -> str:
    match = CSRF_FIELD.search(html)
    assert match
    return match[1]


def sign_in(client: TestClient, email: str, password: str = PASSWORD) -> None:
    page = client.get("/login")
    response = client.post(
        "/login",
        data={"email": email, "password": password, "csrf_token": token_of(page.text)},
    )
    assert response.status_code == 303


@pytest.fixture
def student(db: Connection) -> int:
    return make_account(db, "anna@school.se")


@pytest.fixture
def admin(db: Connection) -> int:
    return make_account(db, "teacher@school.se", role="admin")


@pytest.fixture
def signed_in(client: TestClient, student: int) -> Iterator[TestClient]:
    sign_in(client, "anna@school.se")
    yield client


@pytest.fixture
def admin_client(client: TestClient, admin: int) -> Iterator[TestClient]:
    sign_in(client, "teacher@school.se")
    yield client


def html_of(response: Response) -> Node:
    return parse(response.text)


def set_prefs(
    db: Connection, user_id: int, theme: str | None, size: str | None
) -> None:
    with transaction(db):
        users.set_preferences(db, user_id, theme=theme, font_size=size)


# --- document skeleton -------------------------------------------------------------------


@pytest.mark.parametrize("path", ["/login"])
def test_public_page_skeleton(client: TestClient, path: str) -> None:
    page = html_of(client.get(path))
    html = page.find("html")
    assert html.get("lang") == "en"
    head = page.find("head")
    assert (
        head.find("meta", name="viewport").get("content")
        == "width=device-width, initial-scale=1"
    )
    assert head.find("title").text()
    sheets = {
        n.get("href"): n.get("media") for n in head.find_all("link", rel="stylesheet")
    }
    assert sheets == {"/static/css/theme.css": None, "/static/css/print.css": "print"}
    main = page.find("main")
    assert main.get("id") == "main"
    assert len(page.find_all("h1")) == 1


def test_skip_link_is_the_first_focusable_element(client: TestClient) -> None:
    page = html_of(client.get("/login"))
    body = page.find("body")
    first = next(
        n for n in body.walk() if n.tag in {"a", "button", "input", "summary", "select"}
    )
    assert first.tag == "a" and first.get("href") == "#main"
    assert "skip-link" in first.classes


def test_scripts_load_from_static_and_defer(client: TestClient) -> None:
    page = html_of(client.get("/login"))
    external = [n for n in page.find_all("script") if n.has("src")]
    assert [(n.get("src"), n.has("defer")) for n in external] == [
        ("/static/js/htmx.min.js", True),
        ("/static/js/app.js", True),
    ]


def test_htmx_is_configured_for_the_csp(client: TestClient) -> None:
    import json

    meta = html_of(client.get("/login")).find("meta", name="htmx-config")
    assert json.loads(meta.get("content") or "") == {
        "allowEval": False,
        "allowScriptTags": False,
        "selfRequestsOnly": True,
        "historyCacheSize": 0,
        "includeIndicatorStyles": False,
    }


def test_progress_line_is_the_htmx_indicator(signed_in: TestClient) -> None:
    page = html_of(signed_in.get("/student"))
    progress = page.find("div", id="progress")
    assert {"progress", "htmx-indicator"} <= progress.classes
    assert progress.get("aria-hidden") == "true"
    assert page.find("body").get("hx-indicator") == "#progress"


# --- CSRF header for htmx ------------------------------------------------------------------


def test_signed_in_pages_send_the_csrf_token_with_htmx(signed_in: TestClient) -> None:
    import json

    html = signed_in.get("/student")
    body = html_of(html).find("body")
    headers = json.loads(body.get("hx-headers") or "")
    assert list(headers) == ["X-CSRF-Token"]
    assert headers["X-CSRF-Token"] == token_of(html.text)


def test_the_login_page_has_no_htmx_headers(client: TestClient) -> None:
    assert not html_of(client.get("/login")).find("body").has("hx-headers")


def test_the_csrf_token_in_hx_headers_is_html_safe(signed_in: TestClient) -> None:
    raw = signed_in.get("/student").text
    attr = re.search(r"hx-headers='([^']*)'", raw)
    assert attr is not None and "<" not in attr[1] and "'" not in attr[1]


# --- header, user menu, navigation ------------------------------------------------------------


def test_anonymous_header_has_no_account_menu_and_no_nav(client: TestClient) -> None:
    header = html_of(client.get("/login")).find("header")
    assert header.find("a", class_="wordmark").get("href") == "/"
    assert header.find("span", class_="app-version").text() == f"v{__version__}"
    assert header.find_all("nav") == []
    assert header.find_all("form", action="/logout") == []


def test_signed_in_header_has_the_account_menu(signed_in: TestClient) -> None:
    header = html_of(signed_in.get("/student")).find("header")
    user_menu = header.find("details", class_="user-menu")
    assert "Anna" in user_menu.find("summary").text()
    assert user_menu.find("a", href="/password").text() == "Change password"
    logout = user_menu.find("form", action="/logout")
    assert logout.get("method") == "post"
    assert logout.find("input", name="csrf_token").get("value")
    assert logout.find("button").text() == "Sign out"


def test_admin_nav_lists_only_pages_that_exist(admin_client: TestClient) -> None:
    nav = html_of(admin_client.get("/admin")).find("nav")
    assert nav.get("aria-label") == "Main"
    links = [(a.text(), a.get("href")) for a in nav.find_all("a")]
    # the pages that exist so far; the other entries appear when their work package adds them
    assert links == FULL_ADMIN_NAV
    assert nav.find("a", href="/admin").get("aria-current") == "page"


FULL_ADMIN_NAV = [
    ("Dashboard", "/admin"),
    ("Students", "/admin/students"),
    ("Groups", "/admin/groups"),
    ("Profiles", "/admin/profiles"),
    ("Attempts", "/admin/attempts"),
    ("Statistics", "/admin/statistics"),
    ("Reports", "/admin/reports"),
    ("Question bank", "/admin/bank"),
    ("Settings", "/admin/settings"),
    ("Admins", "/admin/admins"),
    ("Audit log", "/admin/audit"),
]


def test_a_new_route_shows_up_in_the_nav_by_itself(
    app: FastAPI, admin_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Every page of the design exists now (MQ13); a made-up entry shows that a
    # link still appears only once its route does.
    monkeypatch.setattr(
        navigation, "ADMIN_NAV", (*navigation.ADMIN_NAV, ("Later", "/admin/later"))
    )
    monkeypatch.setitem(navigation.NAV_BY_ROLE, "admin", navigation.ADMIN_NAV)

    def links() -> list[tuple[str, str | None]]:
        nav = html_of(admin_client.get("/admin")).find("nav")
        return [(a.text(), a.get("href")) for a in nav.find_all("a")]

    assert links() == FULL_ADMIN_NAV

    @app.get("/admin/later")
    def later(
        user: AdminUser,
    ) -> dict[str, str]:  # pyright: ignore[reportUnusedFunction]
        return {}

    assert links() == [*FULL_ADMIN_NAV, ("Later", "/admin/later")]


def test_current_page_is_marked_for_nested_paths(
    app: FastAPI, admin_client: TestClient
) -> None:
    from miquiz.templating import render
    from fastapi import Request
    from fastapi.responses import Response as FResponse

    @app.get("/admin/profiles")
    def profiles(
        request: Request, user: AdminUser
    ) -> FResponse:  # pyright: ignore[reportUnusedFunction]
        return render(request, "admin_home.html")

    @app.get("/admin/profiles/{sid}")
    def one(
        request: Request, sid: int, user: AdminUser
    ) -> FResponse:  # pyright: ignore[reportUnusedFunction]
        return render(request, "admin_home.html")

    nav = html_of(admin_client.get("/admin/profiles/7")).find("nav")
    current = [
        a.get("href") for a in nav.find_all("a") if a.get("aria-current") == "page"
    ]
    assert current == ["/admin/profiles"]  # the dashboard link does not match by prefix


def test_students_never_see_admin_navigation(
    app: FastAPI, signed_in: TestClient
) -> None:
    @app.get("/admin/students")
    def students(
        user: AdminUser,
    ) -> dict[str, str]:  # pyright: ignore[reportUnusedFunction]
        return {}

    nav = html_of(signed_in.get("/student")).find("nav")
    hrefs = [a.get("href") for a in nav.find_all("a")]
    assert hrefs == ["/student", "/student/results"]  # no admin page


# --- the Display menu -------------------------------------------------------------------------------


def radios(menu: Node, name: str) -> list[Node]:
    return menu.find_all("input", type="radio", name=name)


def checked(menu: Node, name: str) -> list[str | None]:
    return [r.get("value") for r in radios(menu, name) if r.has("checked")]


def test_display_menu_is_a_labelled_disclosure_with_two_fieldsets(
    client: TestClient,
) -> None:
    menu = html_of(client.get("/login")).find("details", class_="display-menu")
    assert menu.find("summary").text() == "Display"
    legends = [n.text() for n in menu.find_all("legend")]
    assert legends == ["Theme", "Text size"]
    assert len(menu.find_all("fieldset")) == 2


def test_display_menu_offers_every_theme_and_size(client: TestClient) -> None:
    menu = html_of(client.get("/login")).find("details", class_="display-menu")
    assert [r.get("value") for r in radios(menu, "theme")] == THEMES
    assert [r.get("value") for r in radios(menu, "font_size")] == SIZES


def test_every_radio_has_a_visible_label(client: TestClient) -> None:
    menu = html_of(client.get("/login")).find("details", class_="display-menu")
    for radio in radios(menu, "theme") + radios(menu, "font_size"):
        label = next(a for a in radio.ancestors() if a.tag == "label")
        assert label.text(), radio.attrs
    labels = [
        next(a for a in r.ancestors() if a.tag == "label").text()
        for r in radios(menu, "font_size")
    ]
    assert labels == SIZES
    theme_labels = [
        next(a for a in r.ancestors() if a.tag == "label").text()
        for r in radios(menu, "theme")
    ]
    assert theme_labels == ["System", "Light", "Dark"]


def test_anonymous_menu_needs_javascript_and_has_no_form_action(
    client: TestClient,
) -> None:
    # Nothing to save without an account: without JavaScript the menu is hidden.
    menu = html_of(client.get("/login")).find("details", class_="display-menu")
    assert "js-only" in menu.classes
    form = menu.find("form")
    assert not form.has("action") and not form.has("hx-post")
    assert menu.find_all("button") == []


def test_signed_in_menu_saves_through_htmx_and_without_javascript(
    signed_in: TestClient,
) -> None:
    html = signed_in.get("/student")
    menu = html_of(html).find("details", class_="display-menu")
    assert "js-only" not in menu.classes
    form = menu.find("form")
    assert form.get("method") == "post" and form.get("action") == "/preferences"
    assert form.get("hx-post") == "/preferences"
    assert form.get("hx-trigger") == "change"
    assert form.get("hx-swap") == "none"
    assert form.find("input", name="csrf_token").get("value") == token_of(html.text)
    assert form.find("input", name="next").get("value") == "/student"
    apply = form.find("button", type="submit")
    assert "no-js-only" in apply.classes and apply.text() == "Apply"


def test_menu_marks_the_saved_choices_as_checked(
    db: Connection, signed_in: TestClient, student: int
) -> None:
    set_prefs(db, student, "dark", "XL")
    menu = html_of(signed_in.get("/student")).find("details", class_="display-menu")
    assert checked(menu, "theme") == ["dark"] and checked(menu, "font_size") == ["XL"]


def test_menu_defaults_to_system_and_xs(signed_in: TestClient) -> None:
    menu = html_of(signed_in.get("/student")).find("details", class_="display-menu")
    assert checked(menu, "theme") == ["system"] and checked(menu, "font_size") == ["XS"]


# --- the user's saved choice is on <html> --------------------------------------------------------------


def test_a_user_who_never_chose_gets_no_attributes(signed_in: TestClient) -> None:
    html = html_of(signed_in.get("/student")).find("html")
    assert not html.has("data-theme") and not html.has("data-font-size")


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("size", SIZES)
def test_saved_choices_are_written_onto_html(
    db: Connection, signed_in: TestClient, student: int, theme: str, size: str
) -> None:
    set_prefs(db, student, theme, size)
    html = html_of(signed_in.get("/student")).find("html")
    assert (html.get("data-theme"), html.get("data-font-size")) == (theme, size)


def test_only_one_choice_saved_writes_only_that_attribute(
    db: Connection, signed_in: TestClient, student: int
) -> None:
    set_prefs(db, student, None, "XXL")
    html = html_of(signed_in.get("/student")).find("html")
    assert html.get("data-font-size") == "XXL" and not html.has("data-theme")


def test_error_pages_for_signed_in_users_carry_their_choices(
    db: Connection, signed_in: TestClient, student: int
) -> None:
    set_prefs(db, student, "light", "XXXL")
    html = html_of(signed_in.get("/admin")).find("html")  # 403
    assert (html.get("data-theme"), html.get("data-font-size")) == ("light", "XXXL")


# --- POST /preferences ----------------------------------------------------------------------------------


def post_prefs(client: TestClient, html_page: str, **fields: str) -> Response:
    data = {"csrf_token": token_of(client.get(html_page).text), **fields}
    return client.post("/preferences", data=data)


def stored(db: Connection, user_id: int) -> tuple[str | None, str | None]:
    user = users.get_by_id(db, user_id)
    assert user is not None
    return user.theme, user.font_size


def test_preferences_are_stored(
    db: Connection, signed_in: TestClient, student: int
) -> None:
    response = post_prefs(signed_in, "/student", theme="dark", font_size="XXL")
    assert response.status_code == 303
    assert stored(db, student) == ("dark", "XXL")


def test_preferences_work_with_one_field(
    db: Connection, signed_in: TestClient, student: int
) -> None:
    post_prefs(signed_in, "/student", theme="light", font_size="M")
    post_prefs(signed_in, "/student", font_size="XXXL")
    assert stored(db, student) == ("light", "XXXL")
    post_prefs(signed_in, "/student", theme="system")
    assert stored(db, student) == ("system", "XXXL")


def test_htmx_gets_204_and_a_form_gets_a_redirect(signed_in: TestClient) -> None:
    token = token_of(signed_in.get("/student").text)
    htmx = signed_in.post(
        "/preferences",
        data={"theme": "dark"},
        headers={"HX-Request": "true", "X-CSRF-Token": token},
    )
    assert htmx.status_code == 204 and htmx.content == b""
    plain = signed_in.post(
        "/preferences", data={"theme": "dark", "csrf_token": token, "next": "/student"}
    )
    assert plain.status_code == 303 and plain.headers["location"] == "/student"


@pytest.mark.parametrize(
    "target", ["//evil.example/x", "https://evil.example", "/\\evil", "student", ""]
)
def test_redirect_target_is_always_local(signed_in: TestClient, target: str) -> None:
    response = post_prefs(signed_in, "/student", theme="dark", next=target)
    assert response.headers["location"] == "/"


@pytest.mark.parametrize(
    "fields",
    [
        {"theme": "neon"},
        {"theme": "Dark"},
        {"font_size": "XXXXL"},
        {"font_size": "xl"},
        {"theme": "dark", "font_size": "huge"},
        {},
        {"theme": "", "font_size": ""},
    ],
)
def test_unknown_or_missing_values_are_a_400_and_change_nothing(
    db: Connection, signed_in: TestClient, student: int, fields: dict[str, str]
) -> None:
    response = post_prefs(signed_in, "/student", **fields)
    assert response.status_code == 400
    assert "text/html" in response.headers["content-type"]
    assert stored(db, student) == (None, None)


def test_overlong_values_are_refused(
    db: Connection, signed_in: TestClient, student: int
) -> None:
    response = post_prefs(signed_in, "/student", theme="x" * 5000)
    assert response.status_code == 400 and stored(db, student) == (None, None)


def test_preferences_need_the_csrf_token(
    db: Connection, signed_in: TestClient, student: int
) -> None:
    assert signed_in.post("/preferences", data={"theme": "dark"}).status_code == 403
    wrong = signed_in.post("/preferences", data={"theme": "dark", "csrf_token": "x"})
    assert wrong.status_code == 403
    assert stored(db, student) == (None, None)


def test_preferences_need_a_session(client: TestClient) -> None:
    assert client.post("/preferences", data={"theme": "dark"}).status_code == 401


def test_admins_can_save_preferences_too(
    db: Connection, admin_client: TestClient, admin: int
) -> None:
    assert post_prefs(admin_client, "/admin", font_size="L").status_code == 303
    assert stored(db, admin) == (None, "L")


def test_preferences_are_allowed_during_a_forced_password_change(
    app: FastAPI, db: Connection
) -> None:
    from fastapi.testclient import TestClient as TC

    uid = make_account(db, "forced@school.se", must_change_password=True)
    with TC(app, headers={"Origin": ORIGIN}, follow_redirects=False) as client:
        sign_in(client, "forced@school.se")
        page = client.get("/password")
        assert page.status_code == 200
        assert html_of(page).find("details", class_="display-menu")
        response = client.post(
            "/preferences",
            data={
                "font_size": "XXXL",
                "csrf_token": token_of(page.text),
                "next": "/password",
            },
        )
        assert (
            response.status_code == 303 and response.headers["location"] == "/password"
        )
    assert stored(db, uid) == (None, "XXXL")


def test_preferences_are_not_audited(db: Connection, signed_in: TestClient) -> None:
    post_prefs(signed_in, "/student", theme="dark")
    assert db.execute("SELECT count(*) FROM audit").fetchone()[0] == 0


# --- static files ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("path", "mime"),
    [
        ("/static/css/theme.css", "text/css"),
        ("/static/css/print.css", "text/css"),
        ("/static/js/app.js", "javascript"),
        ("/static/js/htmx.min.js", "javascript"),
    ],
)
def test_static_files_are_served_without_a_session(
    client: TestClient, path: str, mime: str
) -> None:
    response = client.get(path)
    assert response.status_code == 200 and mime in response.headers["content-type"]
    assert response.content


def test_static_files_revalidate_instead_of_no_store(client: TestClient) -> None:
    headers = client.get("/static/css/theme.css").headers
    assert headers["cache-control"] == "no-cache"
    assert "etag" in headers
    again = client.get(
        "/static/css/theme.css", headers={"If-None-Match": headers["etag"]}
    )
    assert again.status_code == 304
    assert "frame-ancestors 'none'" in headers["content-security-policy"]


def test_static_cannot_escape_its_directory(client: TestClient) -> None:
    for path in (
        "/static/../templates/base.html",
        "/static/%2e%2e/templates/base.html",
        "/static/..%2ftemplates%2fbase.html",
        "/static/css/../../__init__.py",
    ):
        assert client.get(path).status_code in (400, 404), path


def test_static_mount_is_the_only_unguarded_non_api_route(app: FastAPI) -> None:
    from fastapi.routing import APIRoute

    others = [
        r
        for r in app.routes
        if not isinstance(r, APIRoute) and not hasattr(r, "original_router")
    ]
    assert [getattr(r, "name", None) for r in others] == ["static"]


# --- error pages ---------------------------------------------------------------------------------------------------


def error_page(response: Response) -> Node:
    assert "text/html" in response.headers["content-type"], response.text[:80]
    return html_of(response)


def test_404_is_an_html_page(client: TestClient) -> None:
    response = client.get("/nowhere")
    assert response.status_code == 404
    page = error_page(response)
    assert page.find("h1").text() == "Page not found"
    assert page.find("main").find("a", href="/").text() == "Go to the start page"
    assert page.find("p", class_="status").text() == "404"


def test_405_is_an_html_page(client: TestClient) -> None:
    response = client.post("/healthz")
    assert response.status_code == 405
    assert error_page(response).find("h1").text() == "Method not allowed"


def test_403_for_the_wrong_role_keeps_the_signed_in_header(
    signed_in: TestClient,
) -> None:
    response = signed_in.get("/admin")
    assert response.status_code == 403
    page = error_page(response)
    assert page.find("h1").text() == "Not allowed"
    assert page.find("details", class_="user-menu")


def test_401_after_signing_out_is_a_page_with_a_sign_in_link(
    client: TestClient,
) -> None:
    response = client.post("/logout")
    assert response.status_code == 401
    page = error_page(response)
    assert page.find("h1").text() == "Sign in required"
    assert page.find("main").find("a", href="/login")


def test_403_for_a_bad_csrf_token_says_to_reload(signed_in: TestClient) -> None:
    response = signed_in.post("/logout")
    assert response.status_code == 403
    assert "reload" in error_page(response).find("main").text().lower()


def test_cross_origin_refusal_is_a_page(app: FastAPI) -> None:
    with TestClient(app, headers={"Origin": "http://evil.example"}) as client:
        response = client.post("/login", data={})
    assert response.status_code == 403
    page = error_page(response)
    assert "cross-origin" in page.find("main").text().lower()


def test_413_is_a_page(client: TestClient) -> None:
    response = client.post(
        "/login",
        content=b"x" * (64 * 1024 + 1),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert response.status_code == 413
    assert error_page(response).find("h1").text() == "Request too large"


def test_form_validation_errors_are_a_400_page_without_echoing_input(
    client: TestClient,
) -> None:
    page = client.get("/login")
    response = client.post(
        "/login",
        data={
            "email": "<script>alert(1)</script>" * 20,
            "password": "x",
            "csrf_token": token_of(page.text),
        },
    )
    assert response.status_code == 400
    assert "alert(1)" not in response.text
    assert error_page(response).find("h1").text() == "Request not valid"


def test_unknown_paths_are_not_echoed(client: TestClient) -> None:
    response = client.get("/<script>alert(1)</script>")
    assert response.status_code == 404
    assert "alert(1)" not in response.text


def test_unexpected_errors_are_a_500_page_without_details(app: FastAPI) -> None:
    @app.get("/boom")
    def boom() -> None:  # pyright: ignore[reportUnusedFunction]
        raise RuntimeError("secret internal detail /etc/passwd")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/boom")
    assert response.status_code == 500
    assert (
        "secret internal detail" not in response.text
        and "/etc/passwd" not in response.text
    )
    assert error_page(response).find("h1").text() == "Something went wrong"
    assert "content-security-policy" in response.headers


def test_error_pages_have_the_security_headers(client: TestClient) -> None:
    headers = client.get("/nowhere").headers
    assert "default-src 'self'" in headers["content-security-policy"]
    assert headers["cache-control"] == "no-store"


def test_dependency_errors_in_probes_are_html_too(
    app: FastAPI, client: TestClient
) -> None:
    def deny() -> None:
        from fastapi import HTTPException

        raise HTTPException(status_code=403, detail="Admins only.")

    @app.get("/_deny", dependencies=[Depends(deny)])
    def route() -> None:  # pyright: ignore[reportUnusedFunction]
        return None

    response = client.get("/_deny")
    assert response.status_code == 403
    assert "Admins only." in error_page(response).find("main").text()


# --- messages slot ------------------------------------------------------------------------


def test_messages_render_as_alerts_with_the_right_role() -> None:
    from miquiz.templating import templates

    html = templates.env.get_template("error.html").render(
        status=404,
        title="T",
        message="M",
        sign_in=False,
        nav=[],
        user=None,
        csrf_token=None,
        current_path="/",
        theme_choices=(),
        font_sizes=(),
        messages=[
            {"kind": "ok", "text": "Saved"},
            {"kind": "bad", "text": "Broke <b>x</b>"},
            {"kind": "weird", "text": "Odd"},
        ],
    )
    alerts = parse(html).find("main").find_all("div")
    assert [(sorted(a.classes), a.get("role")) for a in alerts[:3]] == [
        (["alert", "alert-ok"], "status"),
        (["alert", "alert-bad"], "alert"),
        (["alert"], "status"),
    ]
    assert alerts[1].text() == "Broke <b>x</b>"  # escaped, shown as text
    assert "<b>x</b>" not in html


# --- favicon ----------------------------------------------------------------------------------


def test_the_page_names_its_icon_so_browsers_do_not_ask_for_favicon_ico(
    client: TestClient,
) -> None:
    head = html_of(client.get("/login")).find("head")
    icon = head.find("link", rel="icon")
    assert (icon.get("href"), icon.get("type")) == (
        "/static/favicon.svg",
        "image/svg+xml",
    )
    response = client.get("/static/favicon.svg")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/svg+xml")
    assert b"<script" not in response.content and b"onload" not in response.content


# --- edge paths ---------------------------------------------------------------------------------


def test_an_unknown_role_gets_no_navigation(app: FastAPI) -> None:
    from miquiz.navigation import links_for

    assert links_for(list(app.routes), "teacher", "/admin") == []
    assert links_for(list(app.routes), None, "/") == []


def test_an_error_after_the_response_started_is_not_replaced(
    app: FastAPI, caplog: pytest.LogCaptureFixture
) -> None:
    from collections.abc import Iterator as It

    from fastapi.responses import StreamingResponse

    def chunks() -> It[bytes]:
        yield b"first part"
        raise RuntimeError("fails mid-stream")

    @app.get("/_stream")
    def stream() -> StreamingResponse:  # pyright: ignore[reportUnusedFunction]
        return StreamingResponse(chunks())

    # The default client re-raises what the server could not turn into a page.
    with TestClient(app) as client:
        with pytest.raises(RuntimeError, match="mid-stream"):
            client.get("/_stream")
    assert "unhandled error in GET /_stream" in caplog.text


def test_an_unexpected_error_is_logged_with_its_traceback(
    app: FastAPI, caplog: pytest.LogCaptureFixture
) -> None:
    @app.get("/_boom2")
    def boom() -> None:  # pyright: ignore[reportUnusedFunction]
        raise RuntimeError("the real cause")

    with TestClient(app) as client:
        assert client.get("/_boom2").status_code == 500
    assert "unhandled error in GET /_boom2" in caplog.text
    assert "the real cause" in caplog.text
