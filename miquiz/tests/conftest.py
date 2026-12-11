"""Shared fixtures: data directories (empty and initialised), a database
connection, an app on a frozen clock, a client, and the synthetic bank loaded
from ``tests/fixtures/bank/``."""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from miquiz import passwords
from miquiz.app import create_app
from miquiz.config import Config
from miquiz.datadir import init_data_dir
from miquiz.db import Connection, connect
from tests.clocks import FrozenClock

# Fixtures for the page tests: ``web``, ``admin_id``; ``world``, ``browsers``.
pytest_plugins = ["tests.webhelpers", "tests.route_world"]

BANK_DIR = Path(__file__).resolve().parent / "fixtures" / "bank"
FROZEN_AT = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)


@dataclass(frozen=True)
class SyntheticBank:
    questions_path: Path
    answers_path: Path
    questions: dict[str, Any]
    answers: dict[str, Any]


@pytest.fixture(autouse=True)
def _fast_scrypt(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Hash with a tiny scrypt cost: the production cost takes ~50 ms per call.

    Stored hashes carry their parameters, so verification still exercises
    the real code path. Mark a test ``real_scrypt`` to keep the real cost.
    """
    if request.node.get_closest_marker("real_scrypt") is None:
        monkeypatch.setattr(passwords, "SCRYPT_N", 2**4)


@pytest.fixture(autouse=True)
def _isolated_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the developer's own MIQUIZ_* variables out of every test."""
    for key in list(os.environ):
        if key.startswith("MIQUIZ_"):
            monkeypatch.delenv(key)


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    """An empty, existing data directory (not initialised)."""
    path = tmp_path / "data"
    path.mkdir()
    return path


@pytest.fixture
def config(data_dir: Path) -> Config:
    """A config on an initialised data directory (``miquiz-admin init``)."""
    cfg = Config(data_dir=data_dir)
    init_data_dir(cfg, FROZEN_AT)
    return cfg


@pytest.fixture
def db(config: Config) -> Iterator[Connection]:
    conn = connect(config.db_path)
    try:
        yield conn
    finally:
        conn.close()


@pytest.fixture
def frozen_clock() -> FrozenClock:
    return FrozenClock(FROZEN_AT)


@pytest.fixture
def sleeps() -> list[float]:
    """Delays the app asked for (login throttling); nothing really sleeps."""
    return []


@pytest.fixture
def app(config: Config, frozen_clock: FrozenClock, sleeps: list[float]) -> FastAPI:
    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    # No background sweeper: tests call attempts.sweep() when they mean to.
    return create_app(config, clock=frozen_clock, sleep=fake_sleep, sweep_every=None)


ORIGIN = "http://testserver"


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    """A browser-like client: same-origin ``Origin`` header, no redirects."""
    with TestClient(
        app, headers={"Origin": ORIGIN}, follow_redirects=False
    ) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def bank() -> SyntheticBank:
    questions_path = BANK_DIR / "questions.json"
    answers_path = BANK_DIR / "answers.json"
    return SyntheticBank(
        questions_path=questions_path,
        answers_path=answers_path,
        questions=json.loads(questions_path.read_text(encoding="utf-8")),
        answers=json.loads(answers_path.read_text(encoding="utf-8")),
    )
