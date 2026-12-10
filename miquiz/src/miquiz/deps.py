"""Request dependencies shared by every router: config, clock, sleep, database.

They live here, not in ``app``, so routers can import them without an
import cycle (``app`` imports the routers).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterator
from typing import cast

from fastapi import Request

from miquiz.clock import Clock
from miquiz.config import Config
from miquiz.datadir import read_secret
from miquiz.db import Connection, connect

Sleep = Callable[[float], Awaitable[None]]


def get_config(request: Request) -> Config:
    return cast(Config, request.app.state.config)


def get_clock(request: Request) -> Clock:
    return cast(Clock, request.app.state.clock)


def get_sleep(request: Request) -> Sleep:
    """``asyncio.sleep`` in production; tests record the delays instead."""
    return cast(Sleep, request.app.state.sleep)


def get_secret(request: Request) -> bytes:
    """The key for signed cookies and claim codes, read from ``secret.key`` on
    first use and kept for the life of the process."""
    state = request.app.state
    if not hasattr(state, "secret"):
        state.secret = read_secret(get_config(request))
    return cast(bytes, state.secret)


def get_db(request: Request) -> Iterator[Connection]:
    """One connection per request, closed when the response is done (§3)."""
    conn = connect(get_config(request).db_path)
    try:
        yield conn
    finally:
        conn.close()
