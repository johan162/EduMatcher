"""The app factory: health check, injected clock, no public API docs."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from miquiz.app import create_app, get_clock, get_config, get_db
from miquiz.clock import Clock, system_clock
from miquiz.config import Config
from miquiz.db import Connection
from tests.clocks import FrozenClock
from tests.conftest import FROZEN_AT


def test_healthz_returns_200(client: TestClient) -> None:
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_healthz_writes_nothing_to_the_data_dir(
    client: TestClient, data_dir: Path
) -> None:
    before = {p: p.stat().st_mtime_ns for p in data_dir.iterdir()}
    client.get("/healthz")
    assert {p: p.stat().st_mtime_ns for p in data_dir.iterdir()} == before


def test_get_db_gives_each_request_its_own_closed_after_use_connection(
    app: FastAPI,
) -> None:
    seen: list[Connection] = []

    @app.get("/_db")
    def probe(  # pyright: ignore[reportUnusedFunction]
        conn: Annotated[Connection, Depends(get_db)],
    ) -> dict[str, int]:
        seen.append(conn)
        fk = conn.execute("PRAGMA foreign_keys").fetchone()[0]
        return {"foreign_keys": int(fk)}

    with TestClient(app) as client:
        assert client.get("/_db").json() == {"foreign_keys": 1}
        assert client.get("/_db").json() == {"foreign_keys": 1}
    assert len(seen) == 2 and seen[0] is not seen[1]
    for conn in seen:
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            conn.execute("SELECT 1")


def test_routes_see_the_injected_clock_and_config(
    app: FastAPI, frozen_clock: FrozenClock, config: Config
) -> None:
    @app.get("/_probe")
    def probe(  # pyright: ignore[reportUnusedFunction]
        clock: Annotated[Clock, Depends(get_clock)],
        cfg: Annotated[Config, Depends(get_config)],
    ) -> dict[str, str]:
        return {"now": clock().isoformat(), "data_dir": str(cfg.data_dir)}

    with TestClient(app) as client:
        assert client.get("/_probe").json() == {
            "now": FROZEN_AT.isoformat(),
            "data_dir": str(config.data_dir),
        }
        frozen_clock.advance(minutes=5)
        assert (
            client.get("/_probe").json()["now"]
            == (FROZEN_AT + timedelta(minutes=5)).isoformat()
        )


def test_default_clock_is_aware_utc(config: Config) -> None:
    app = create_app(config)
    assert app.state.clock is system_clock
    now = system_clock()
    assert now.tzinfo is UTC
    assert abs(now - datetime.now(UTC)) < timedelta(seconds=5)


def test_no_public_api_docs(client: TestClient) -> None:
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404, path


def test_unknown_route_is_404(client: TestClient) -> None:
    assert client.get("/nowhere").status_code == 404
