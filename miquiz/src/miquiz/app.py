"""The FastAPI app factory (design §3).

``create_app`` takes the resolved config, a clock and a sleep function, so
tests build an app on a temporary data directory with a frozen clock and no
real delays. Routes get them through the dependencies in ``deps``, never
through globals.

Middleware, outermost first: security headers (so even a refusal below
carries them), the 500 page, the request-body limit, the Origin check.
Every error, from a route, a dependency or a middleware, is the HTML error
page; a client never gets the framework's bare JSON or text.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from urllib.parse import urlencode

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from miquiz import __version__, attempts
from miquiz.auth import SESSION_COOKIE, LoginRequired, PasswordChangeRequired
from miquiz.clock import Clock, system_clock
from miquiz.config import Config
from miquiz.db import connect
from miquiz.deps import Sleep, get_clock, get_config, get_db, get_sleep
from miquiz.oneshot import OneShotStore
from miquiz.routes import auth as auth_routes
from miquiz.routes import (
    admin_admins,
    admin_assign,
    admin_attempts,
    admin_bank,
    admin_groups,
    admin_profiles,
    admin_settings,
    admin_stats,
    admin_students,
    exam,
    home,
    preferences,
    register,
)
from miquiz.security import (
    SAFE_METHODS,
    BodyLimit,
    OriginCheck,
    SecurityHeaders,
    ServerErrorPage,
    content_security_policy,
)
from miquiz.templating import STATIC_DIR, inline_script_hashes, render_error_html

__all__ = ["create_app", "get_clock", "get_config", "get_db", "get_sleep"]


def _login_required(request: Request, exc: Exception) -> Response:
    if request.method not in SAFE_METHODS:
        html = render_error_html(401, request=request)
        response: Response = HTMLResponse(html, status_code=401)
    else:
        path = request.url.path
        if request.url.query:
            path += "?" + request.url.query
        target = "/login" if path == "/" else "/login?" + urlencode({"next": path})
        response = RedirectResponse(target, status_code=303)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return response


def _password_change_required(request: Request, exc: Exception) -> Response:
    return RedirectResponse("/password", status_code=303)


def _text_or_none(value: object) -> str | None:
    """FastAPI lets code raise any JSON value as detail; only a string is ours."""
    return value if isinstance(value, str) else None


def _http_error(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, StarletteHTTPException)
    detail = _text_or_none(exc.detail)
    html = render_error_html(exc.status_code, detail, request=request)
    return HTMLResponse(html, status_code=exc.status_code, headers=exc.headers)


def _invalid_request(request: Request, exc: Exception) -> Response:
    # Never echo what was submitted: FastAPI's default body quotes the input.
    return HTMLResponse(render_error_html(400, request=request), status_code=400)


log = logging.getLogger("miquiz")


def checkpoint_wal(config: Config) -> None:
    """Fold the WAL into miquiz.db, so a stopped data directory is just the
    database file (design §12.3: "the WAL is checkpointed on exit")."""
    if not config.db_path.exists():
        return
    conn = connect(config.db_path)
    try:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        conn.close()


SWEEP_EVERY = 30.0  # seconds (design §6.6)


def run_sweep(config: Config, clock: Clock) -> None:
    """One sweeper pass on its own connection (it runs in a worker thread)."""
    conn = connect(config.db_path)
    try:
        attempts.sweep(conn, clock())
    finally:
        conn.close()


async def _sweeper(app: FastAPI, every: float) -> None:
    """Grade expired attempts and prune sessions forever; a failed pass is
    logged and the next one tries again."""
    while True:
        await asyncio.sleep(every)
        try:
            await asyncio.to_thread(run_sweep, app.state.config, app.state.clock)
        except Exception:
            log.exception("sweeper pass failed")


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncGenerator[None]:
    every = app.state.sweep_every
    task = asyncio.create_task(_sweeper(app, every)) if every else None
    yield
    if task is not None:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
    try:
        await asyncio.to_thread(checkpoint_wal, app.state.config)
    except Exception:  # a failed checkpoint must not turn a clean stop into a crash
        log.exception("WAL checkpoint at shutdown failed")


def create_app(
    config: Config,
    *,
    clock: Clock = system_clock,
    sleep: Sleep = asyncio.sleep,
    sweep_every: float | None = SWEEP_EVERY,
) -> FastAPI:
    # No interactive API docs or schema: this is an HTML app, and the routes
    # are not a public API to advertise on a classroom LAN.
    app = FastAPI(
        title="miquiz",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=_lifespan,
    )
    app.state.config = config
    app.state.clock = clock
    app.state.sleep = sleep
    app.state.sweep_every = sweep_every  # None: no background sweeper (tests)
    app.state.oneshot = (
        OneShotStore()
    )  # temporary passwords and claim codes, shown once
    app.state.previews = OneShotStore()  # uploaded student files awaiting confirmation

    @app.get("/healthz", include_in_schema=False)
    def healthz() -> dict[str, str]:  # pyright: ignore[reportUnusedFunction]
        """Liveness for the container health check: no auth, no database."""
        return {"status": "ok"}

    app.include_router(auth_routes.router)
    app.include_router(preferences.router)
    app.include_router(register.router)
    app.include_router(admin_settings.router)
    app.include_router(admin_bank.router)
    app.include_router(admin_profiles.router)
    app.include_router(admin_assign.router)
    app.include_router(exam.router)
    app.include_router(admin_attempts.router)
    app.include_router(admin_stats.router)
    app.include_router(admin_students.router)
    app.include_router(admin_groups.router)
    app.include_router(admin_admins.router)
    app.include_router(home.router)
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    app.add_exception_handler(LoginRequired, _login_required)
    app.add_exception_handler(PasswordChangeRequired, _password_change_required)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(RequestValidationError, _invalid_request)

    # add_middleware wraps: the last one added is the outermost.
    app.add_middleware(OriginCheck)
    app.add_middleware(BodyLimit)
    app.add_middleware(ServerErrorPage)
    app.add_middleware(
        SecurityHeaders, csp=content_security_policy(inline_script_hashes())
    )
    return app
