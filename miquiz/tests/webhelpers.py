"""A signed-in admin's browser for the page tests.

``web`` posts forms with the CSRF token filled in, follows a redirect on
request, and reads what the page shows. Registered as a pytest plugin from
conftest, so any test can ask for ``web``, ``admin_id`` or ``anon``.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from miquiz.db import Connection
from tests.factories import PASSWORD, make_account
from tests.htmltree import Node, parse

CSRF = re.compile(r'name="csrf_token" value="([^"]+)"')


class Web:
    """A TestClient that remembers one signed-in user's CSRF token."""

    def __init__(self, client: TestClient, token: str) -> None:
        self.client = client
        self.token = token

    def get(self, path: str, **kw: Any) -> Response:
        return self.client.get(path, **kw)

    def post(
        self,
        path: str,
        data: dict[str, Any] | None = None,
        files: dict[str, Any] | None = None,
        **kw: Any,
    ) -> Response:
        fields = {"csrf_token": self.token, **(data or {})}
        return self.client.post(path, data=fields, files=files, **kw)

    def follow(self, response: Response) -> Response:
        assert response.status_code in (302, 303), response.status_code
        return self.client.get(response.headers["location"])

    def page(self, path: str) -> Node:
        response = self.get(path)
        assert response.status_code == 200, (path, response.status_code)
        return parse(response.text)

    def post_follow(
        self, path: str, data: dict[str, Any] | None = None, **kw: Any
    ) -> Response:
        """POST, expect a redirect, and GET where it leads (flash shows there)."""
        return self.follow(self.post(path, data, **kw))


def sign_in(client: TestClient, email: str, password: str = PASSWORD) -> str:
    """Sign in through the form and return the session's CSRF token."""
    page = client.get("/login")
    token = CSRF.search(page.text)
    assert token
    response = client.post(
        "/login", data={"email": email, "password": password, "csrf_token": token[1]}
    )
    assert response.status_code == 303, response.text[:200]
    landing = client.get(response.headers["location"])
    for _ in range(3):  # "/" sends each role on to its own home
        if landing.status_code not in (302, 303):
            break
        landing = client.get(landing.headers["location"])
    found = CSRF.search(landing.text)
    assert found, "no CSRF token on the landing page"
    return found[1]


@pytest.fixture
def admin_id(db: Connection) -> int:
    return make_account(db, "teacher@school.se", role="admin")


@pytest.fixture
def web(client: TestClient, admin_id: int) -> Iterator[Web]:
    yield Web(client, sign_in(client, "teacher@school.se"))


def alerts_on(page: Node) -> list[tuple[str, str]]:
    """(kind class, text) of every alert inside <main>."""
    out: list[tuple[str, str]] = []
    for div in page.find("main").find_all("div"):
        if "alert" in div.classes:
            kinds = sorted(c for c in div.classes if c.startswith("alert-"))
            out.append((kinds[0] if kinds else "alert", div.text()))
    return out
