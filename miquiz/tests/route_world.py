"""A populated world and a walk over every route, shared by the security and
accessibility passes (workplan MQ14). Registered as a pytest plugin from
conftest, so tests can ask for ``world`` and ``browsers``.

``fill`` turns a route path into a URL from the world's ids; a route with a
path parameter it does not know fails the walk with a clear message.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from miquiz import attempts, profile_store, settings
from miquiz import bank as bank_module
from miquiz.db import Connection, transaction
from miquiz.profiles import Profile
from tests.conftest import FROZEN_AT, ORIGIN, SyntheticBank
from tests.factories import make_account
from tests.people_helpers import ACTOR, add_member, make_group
from tests.test_route_guards import EXPECTED_PUBLIC, api_routes
from tests.webhelpers import Web, sign_in

NOW = FROZEN_AT
# Routes that answer with something other than a page on a plain GET.
NOT_A_PAGE = {"/healthz"}


@dataclass(frozen=True)
class World:
    admin: int
    student: int
    group: int
    practice: int
    real: int
    version: int
    passed: int  # Anna's passed real attempt (results, certificate)
    open: int  # Anna's open practice attempt (exam pages)


@pytest.fixture
def world(db: Connection, bank: SyntheticBank, admin_id: int) -> World:
    version = bank_module.import_bank(
        db,
        bank.questions_path.read_bytes(),
        bank.answers_path.read_bytes(),
        now=NOW,
        uploaded_by=None,
        activate=True,
    ).version_id
    with transaction(db):
        practice = profile_store.create(
            db,
            Profile(name="P", kind="practice", question_count=4),
            actor_id=ACTOR,
            now=NOW,
        )
        real = profile_store.create(
            db,
            Profile(name="R", kind="real", question_count=4),
            actor_id=ACTOR,
            now=NOW,
        )
        settings.put(db, "default_practice_profile_id", practice)
        settings.put(db, "default_real_profile_id", real)
    anna = make_account(db, "anna@school.se")
    gid = make_group(db, "3A")
    add_member(db, gid, anna)
    passed = attempts.start(db, anna, "real", NOW)
    for item in attempts.items(db, passed):
        mask = sum(1 << k for k, s in enumerate(item.statements) if s.correct)
        attempts.save_answer(
            db, passed, anna, item.pos, selected=mask, flagged=False, now=NOW
        )
    attempts.submit(db, passed, anna, NOW)
    open_ = attempts.start(db, anna, "practice", NOW)
    return World(admin_id, anna, gid, practice, real, version, passed, open_)


def fill(path: str, w: World) -> str:
    """A concrete URL for a route path, from the world's ids."""
    if path.startswith("/student/attempt/"):
        attempt = w.open
    elif path.startswith("/admin/admins/"):
        attempt = w.admin  # {aid} is an admin id there
    else:
        attempt = w.passed
    values = {
        "aid": attempt,
        "gid": w.group,
        "pid": w.practice,
        "sid": w.student,
        "vid": w.version,
        "pos": 1,
        "kind": "practice",
        "token": "0" * 32,
    }

    def one(match: re.Match[str]) -> str:
        name = match[1]
        assert name in values, f"security pass: teach fill() about {{{name}}}"
        return str(values[name])

    url = re.sub(r"\{(\w+)(?::\w+)?\}", one, path)
    if path in ("/admin/profiles/new", "/admin/profiles/check"):
        url += "?kind=practice"
    return url


def routes(app: FastAPI) -> Iterator[tuple[str, str]]:
    for route in api_routes(app.routes):
        for method in sorted(route.methods or ()):
            yield method, route.path


def is_public(method: str, path: str) -> bool:
    return (method, path) in EXPECTED_PUBLIC


def role_of(path: str) -> str:
    return "student" if path.startswith("/student") else "admin"


@pytest.fixture
def browsers(app: FastAPI, world: World) -> Iterator[dict[str, Web]]:
    with (
        TestClient(app, headers={"Origin": ORIGIN}, follow_redirects=False) as a,
        TestClient(app, headers={"Origin": ORIGIN}, follow_redirects=False) as s,
    ):
        yield {
            "admin": Web(a, sign_in(a, "teacher@school.se")),
            "student": Web(s, sign_in(s, "anna@school.se")),
        }


def get_pages(app: FastAPI, world: World, browsers: dict[str, Web]) -> Iterator[Any]:
    for method, path in routes(app):
        if method != "GET" or path in NOT_A_PAGE:
            continue
        url = fill(path, world)
        response = browsers[role_of(path)].get(url)
        yield path, url, response
