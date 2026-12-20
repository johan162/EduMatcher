"""Every route is either public by design or guarded (workplan cross-cutting rule).

A new route fails this test until it depends on ``require_user``,
``require_admin`` or ``require_student``, or is added to ``PUBLIC_ROUTES``
on purpose. Public routes that change state must check the pre-session CSRF
token; guarded ones check the session token through the guard itself.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from typing import Any

from fastapi import FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute
from starlette.routing import BaseRoute

from miquiz import auth

GUARDS: set[Callable[..., Any]] = {
    auth.require_user,
    auth.require_admin,
    auth.require_student,
}
SAFE = {"GET", "HEAD", "OPTIONS"}

EXPECTED_PUBLIC = {
    ("GET", "/healthz"),
    ("GET", "/login"),
    ("POST", "/login"),
    ("GET", "/register"),
    ("POST", "/register"),
    ("POST", "/claim"),
    ("GET", "/privacy"),
}


def calls(dependant: Dependant) -> Iterator[Callable[..., Any]]:
    for sub in dependant.dependencies:
        if sub.call is not None:
            yield sub.call
        yield from calls(sub)


def api_routes(routes: Iterable[BaseRoute]) -> Iterator[APIRoute]:
    """Every APIRoute, also inside included routers (FastAPI includes them
    lazily, so ``app.routes`` holds wrappers with an ``original_router``).
    No router here uses a prefix or router-level dependencies."""
    for route in routes:
        if isinstance(route, APIRoute):
            yield route
        elif (inner := getattr(route, "original_router", None)) is not None:
            yield from api_routes(inner.routes)


def endpoints(app: FastAPI) -> Iterator[tuple[str, str, set[Callable[..., Any]]]]:
    for route in api_routes(app.routes):
        deps = set(calls(route.dependant))
        for method in route.methods or ():
            yield method, route.path, deps


def test_the_walk_sees_the_included_routers(app: FastAPI) -> None:
    paths = {path for _, path, _ in endpoints(app)}
    assert {"/healthz", "/login", "/logout", "/password", "/", "/admin"} <= paths


def test_public_routes_are_exactly_the_expected_ones(app: FastAPI) -> None:
    assert auth.PUBLIC_ROUTES == EXPECTED_PUBLIC


def test_every_route_is_public_or_guarded(app: FastAPI) -> None:
    unguarded = [
        f"{method} {path}"
        for method, path, deps in endpoints(app)
        if (method, path) not in auth.PUBLIC_ROUTES and not deps & GUARDS
    ]
    assert unguarded == []


def test_public_unsafe_routes_check_the_pre_session_token(app: FastAPI) -> None:
    missing = [
        f"{method} {path}"
        for method, path, deps in endpoints(app)
        if (method, path) in auth.PUBLIC_ROUTES
        and method not in SAFE
        and auth.require_pre_csrf not in deps
    ]
    assert missing == []


def test_every_public_route_exists(app: FastAPI) -> None:
    present = {(m, p) for m, p, _ in endpoints(app)}
    assert auth.PUBLIC_ROUTES <= present
