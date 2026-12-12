"""Flash over redirects, per-path body limits and the app's shared state."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.testclient import TestClient

from miquiz import flash, security
from miquiz.auth import AdminUser
from miquiz.config import Config
from miquiz.db import Connection
from miquiz.routes.common import redirect_with_flash
from miquiz.templating import render
from tests.conftest import FROZEN_AT
from tests.htmltree import parse
from tests.webhelpers import Web, alerts_on


def add_probe_routes(app: FastAPI) -> None:
    @app.get("/admin/_flash")
    def set_flash(
        request: Request, user: AdminUser
    ) -> Response:  # pyright: ignore[reportUnusedFunction]
        return redirect_with_flash(
            request,
            "/admin/_shown",
            flash.Message("ok", "Saved <b>it</b>"),
            flash.Message("warn", "Careful"),
        )

    @app.get("/admin/_shown")
    def shown(
        request: Request, user: AdminUser
    ) -> Response:  # pyright: ignore[reportUnusedFunction]
        return render(request, "admin_home.html")


def test_a_flash_is_shown_once_after_the_redirect(app: FastAPI, web: Web) -> None:
    add_probe_routes(app)
    response = web.get("/admin/_flash")
    assert (
        response.status_code == 303 and response.headers["location"] == "/admin/_shown"
    )
    first = web.follow(response)
    assert alerts_on(parse(first.text)) == [
        ("alert-ok", "Saved <b>it</b>"),
        ("alert-warn", "Careful"),
    ]
    assert "<b>it</b>" not in first.text  # shown as text, never as markup
    assert "miquiz_flash" not in web.client.cookies  # the page cleared it
    assert alerts_on(parse(web.get("/admin/_shown").text)) == []


def test_the_flash_cookie_is_http_only_and_same_site(app: FastAPI, web: Web) -> None:
    add_probe_routes(app)
    header = web.get("/admin/_flash").headers["set-cookie"].lower()
    assert "httponly" in header and "samesite=lax" in header and "max-age=300" in header


def test_a_forged_flash_cookie_shows_nothing(app: FastAPI, web: Web) -> None:
    add_probe_routes(app)
    web.client.cookies.set("miquiz_flash", "e30.AAAA")
    assert alerts_on(parse(web.get("/admin/_shown").text)) == []


def test_the_secret_is_loaded_once_and_lazily(app: FastAPI, config: Config) -> None:
    from miquiz.deps import get_secret

    class FakeRequest:
        def __init__(self, app: FastAPI) -> None:
            self.app = app

    assert not hasattr(app.state, "secret")
    first = get_secret(FakeRequest(app))  # type: ignore[arg-type]
    assert first == config.secret_key_path.read_bytes() and get_secret(FakeRequest(app)) is first  # type: ignore[arg-type]


def test_the_app_has_a_one_shot_store(app: FastAPI) -> None:
    from miquiz.oneshot import OneShotStore

    assert isinstance(app.state.oneshot, OneShotStore)
    assert app.state.oneshot is not None and app.state.oneshot.put(
        1, "a", "text/csv", b"", FROZEN_AT
    )


# --- body limits ------------------------------------------------------------------------------------------


def test_each_big_path_has_its_own_limit() -> None:
    assert security.body_limit("/login") == security.DEFAULT_BODY_LIMIT == 64 * 1024
    # Both bank files at their 5 MB limit, plus room for the multipart framing.
    assert security.body_limit("/admin/bank/upload") == 10 * 1024 * 1024 + 64 * 1024
    assert security.body_limit("/admin/students/import") == 1_500_000
    assert (
        security.body_limit("/admin/students/bulk")
        == security.body_limit("/admin/students/bulk/delete")
        == 512 * 1024
    )
    assert security.body_limit("/admin/groups/7/delete-students") == 512 * 1024


def test_a_csv_upload_just_over_the_limit_is_refused_and_under_it_is_read(
    web: Web,
) -> None:
    ok = web.post(
        "/admin/students/import",
        files={
            "file": ("s.csv", b"name,email\n" + b"A,a@school.se\n" * 100, "text/csv")
        },
    )
    assert ok.status_code == 200
    too_big = web.client.post(
        "/admin/students/import",
        content=b"x" * 1_600_000,
        headers={"Content-Type": "multipart/form-data; boundary=x"},
    )
    assert too_big.status_code == 413


def test_other_pages_keep_the_small_limit(web: Web) -> None:
    response = web.client.post(
        "/admin/students/new",
        content=b"x" * (64 * 1024 + 1),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert response.status_code == 413


def test_a_bulk_post_of_thousands_of_ids_fits(web: Web, db: Connection) -> None:
    ids = [
        str(i) for i in range(1, 6001)
    ]  # 6,000 ids is about 50 KB; the limit allows far more
    response = web.post("/admin/students/bulk", {"action": "approve", "ids": ids})
    assert response.status_code in (302, 303)


def test_redirect_helper_builds_a_plain_redirect_without_messages(
    app: FastAPI, web: Web
) -> None:
    @app.get("/admin/_plain")
    def plain(
        request: Request, user: AdminUser
    ) -> Response:  # pyright: ignore[reportUnusedFunction]
        return redirect_with_flash(request, "/admin")

    response = web.get("/admin/_plain")
    assert response.status_code == 303 and "set-cookie" not in response.headers
    assert isinstance(RedirectResponse("/"), Response) and TestClient is not None
