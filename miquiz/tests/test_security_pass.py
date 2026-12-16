"""The MQ14 security pass, as tests: every route, every admin text field.

- Every GET route, requested by the role it is for, answers with the
  security headers and ``Cache-Control: no-store``.
- Every state-changing route refuses a request without the CSRF token, and
  one from a foreign origin, and changes nothing.
- An XSS payload typed into every admin-entered text field (student, group
  and admin names, group and profile descriptions, profile names, the
  institution name, the privacy notice, void reasons) never reaches any
  page unescaped, for admins or students.

The route list comes from the app itself, so a new route is covered as soon
as it exists; ``fill`` must know its path parameters, or the test says so.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from miquiz.db import Connection, transaction
from tests.route_world import World, fill, get_pages, is_public, role_of, routes
from tests.webhelpers import Web

PAYLOAD = "<script>alert(1)</script>\"'><img src=x onerror=alert(2)>"
RAW = ("<script>alert(1)", "<img src=x")
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


# --- headers on every page -------------------------------------------------------------------


def test_every_get_route_sends_the_security_headers(
    app: FastAPI, world: World, browsers: dict[str, Web]
) -> None:
    seen = 0
    for path, url, response in get_pages(app, world, browsers):
        assert response.status_code < 500, (url, response.status_code)
        headers = response.headers
        csp = headers.get("content-security-policy", "")
        assert csp.startswith("default-src 'self'"), url
        assert "unsafe-inline" not in csp, url
        assert headers.get("x-content-type-options") == "nosniff", url
        assert headers.get("referrer-policy"), url
        assert "no-store" in headers.get("cache-control", ""), url
        if not is_public("GET", path):
            assert response.status_code in (200, 303), (url, response.status_code)
        seen += 1
    assert seen > 40


# --- CSRF and Origin on every unsafe route -----------------------------------------------------


def _counts(db: Connection) -> dict[str, int]:
    tables = [
        r[0]
        for r in db.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
            " AND name NOT IN ('session', 'login_failure', 'sqlite_sequence')"
        )
    ]
    return {t: db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables}


def test_every_unsafe_route_needs_the_csrf_token_and_same_origin(
    app: FastAPI, world: World, browsers: dict[str, Web], db: Connection
) -> None:
    before = _counts(db)
    checked = 0
    for method, path in routes(app):
        if method not in UNSAFE:
            continue
        url = fill(path, world)
        client = browsers[role_of(path)].client
        no_token = client.request(method, url, data={"name": "x"})
        assert no_token.status_code == 403, (url, no_token.status_code)
        token = browsers[role_of(path)].token
        foreign = client.request(
            method,
            url,
            data={"csrf_token": token, "name": "x"},
            headers={"Origin": "http://evil.example"},
        )
        assert foreign.status_code == 403, (url, foreign.status_code)
        checked += 1
    assert checked > 40
    assert _counts(db) == before


# --- XSS through every admin-entered text field ---------------------------------------------------


def test_admin_text_fields_are_escaped_everywhere(
    app: FastAPI, world: World, browsers: dict[str, Web], db: Connection
) -> None:
    admin = browsers["admin"]

    def post(path: str, data: dict[str, Any]) -> None:
        response = admin.post(path, data)
        assert response.status_code in (200, 303), (path, response.status_code)

    post("/admin/groups/new", {"name": PAYLOAD, "description": PAYLOAD})
    post(f"/admin/groups/{world.group}/rename", {"name": "3A " + PAYLOAD})
    post("/admin/students/new", {"name": PAYLOAD, "email": "x1@school.se"})
    post("/admin/admins/new", {"name": PAYLOAD, "email": "x2@school.se"})
    with transaction(db):  # Anna's own name, shown on her pages too
        db.execute("UPDATE user SET name = ? WHERE id = ?", (PAYLOAD, world.student))
    form = {
        "name": PAYLOAD,
        "description": PAYLOAD,
        "quota": "none",
        "question_count": "4",
        "difficulties": ["Easy", "Medium", "Hard"],
        "sources": ["quiz", "knowledge_check"],
        "numerical": "include",
        "time_limit_minutes": "",
        "pass_percent": "70",
        "score_floor": "per_question",
        "feedback_level": "per_area",
        "full_detail_attempts": "0",
        "practice_limit": "0",
    }
    post(f"/admin/profiles/{world.practice}", form)
    post(
        "/admin/settings",
        {
            "time_zone": "UTC",
            "session_idle_hours": "12",
            "session_max_days": "7",
            "csv_delimiter": ",",
            "institution_name": PAYLOAD,
            "certificate_frame_style": "old_fashioned",
            "privacy_notice": PAYLOAD,
            "comparison": "none",
            "require_reg_code": "on",
            "require_claim_code": "on",
        },
    )
    post(f"/admin/attempts/{world.passed}/void", {"reason": "Void " + PAYLOAD})
    stored = db.execute("SELECT void_reason FROM attempt WHERE id = ?", (world.passed,))
    assert PAYLOAD in stored.fetchone()[0]  # stored as typed, escaped on output

    pages = 0
    for _, url, response in get_pages(app, world, browsers):
        if not response.headers.get("content-type", "").startswith("text/html"):
            continue  # CSV: plain text by design, with the formula guard (csvio)
        for raw in RAW:
            assert raw not in response.text, (url, raw)
        pages += 1
    for url in ("/login", "/register", "/privacy"):
        text = TestClient(app).get(url).text
        for raw in RAW:
            assert raw not in text, (url, raw)
    escaped = browsers["admin"].get(f"/admin/attempts/{world.passed}").text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in escaped
    assert pages > 30
