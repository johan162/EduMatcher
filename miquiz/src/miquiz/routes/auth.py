"""Sign in, sign out and change password (design §5.1, §5.4).

The login handler is ``async`` so that a throttle delay is an
``await sleep``: a blocking sleep would hold one of the server's worker
threads for up to five seconds per attempt, and a brute-force run could tie
them all up. Its database work, scrypt included, still runs in the thread
pool.
"""

from __future__ import annotations

import math
import secrets
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from miquiz import accounts, sessions, throttle
from miquiz.auth import (
    PRE_CSRF_COOKIE,
    SESSION_COOKIE,
    CurrentUser,
    require_pre_csrf,
)
from miquiz.clock import Clock
from miquiz.config import Config
from miquiz.db import Connection, transaction
from miquiz.deps import Sleep, get_clock, get_config, get_db, get_sleep
from miquiz.passwords import PasswordPolicyError, verify_password
from miquiz.repo import users
from miquiz.templating import render

router = APIRouter()

GENERIC_ERROR = "E-mail or password is incorrect."
PENDING = "Your account is waiting for approval by a teacher."
DISABLED = "This account is disabled. Ask your teacher."


def safe_next(target: str | None) -> str:
    """A local path to go to after signing in; anything else becomes ``/``."""
    if (
        not target
        or not target.startswith("/")
        or target.startswith("//")
        or "\\" in target
    ):
        return "/"
    return target


def render_pre_session(
    request: Request,
    config: Config,
    name: str,
    context: dict[str, Any],
    *,
    status: int = 200,
) -> Response:
    """Render a page whose forms are used before signing in (login, register,
    claim), with the double-submit token in the page and in its cookie."""
    token = request.cookies.get(PRE_CSRF_COOKIE) or secrets.token_urlsafe(32)
    response = render(request, name, {**context, "csrf_token": token}, status=status)
    response.set_cookie(
        PRE_CSRF_COOKIE,
        token,
        httponly=True,
        samesite="strict",
        secure=config.cookie_secure,
        path="/",
    )
    return response


def signed_in_redirect(
    session: sessions.NewSession, config: Config, target: str = "/"
) -> Response:
    """Go to ``target`` with the new session's cookie; the pre-session token
    has done its job and is dropped."""
    response = RedirectResponse(target, status_code=303)
    response.set_cookie(
        SESSION_COOKIE,
        session.token,
        httponly=True,
        samesite="lax",
        secure=config.cookie_secure,
        path="/",
    )
    response.delete_cookie(PRE_CSRF_COOKIE, path="/")
    return response


def _login_page(
    request: Request,
    config: Config,
    *,
    status: int = 200,
    error: str | None = None,
    next_: str | None = None,
) -> Response:
    context = {"error": error, "next": next_ or ""}
    return render_pre_session(request, config, "login.html", context, status=status)


@router.get("/login")
def login_form(
    request: Request,
    config: Annotated[Config, Depends(get_config)],
    next: str | None = None,
) -> Response:
    return _login_page(request, config, next_=next)


def blocked_message(until: datetime, now: datetime) -> str:
    minutes = max(1, math.ceil((until - now).total_seconds() / 60))
    return (
        "Too many failed sign-ins for this account from this computer. "
        f"Try again in {minutes} minute{'s' if minutes != 1 else ''}."
    )


@dataclass(frozen=True)
class _Outcome:
    kind: str  # "bad", "pending", "disabled" or "ok"
    session: sessions.NewSession | None = None
    must_change: bool = False


def _check_login(
    conn: Connection, email: str, password: str, ip: str, now: datetime
) -> _Outcome:
    user = users.get_by_email(conn, email)
    if not verify_password(password, user.password_hash if user else None):
        with transaction(conn):
            throttle.record_failure(conn, email, ip, now)
        return _Outcome("bad")
    assert user is not None
    if user.status in ("pending", "disabled"):
        return _Outcome(user.status)
    with transaction(conn):
        throttle.clear_pair(conn, email, ip)
        users.record_login(conn, user.id, now)
        new = sessions.create(conn, user.id, now)
    return _Outcome("ok", new, user.must_change_password)


@router.post("/login", dependencies=[Depends(require_pre_csrf)])
async def login(
    request: Request,
    conn: Annotated[Connection, Depends(get_db)],
    clock: Annotated[Clock, Depends(get_clock)],
    sleep: Annotated[Sleep, Depends(get_sleep)],
    config: Annotated[Config, Depends(get_config)],
    email: Annotated[str, Form(max_length=320)] = "",
    password: Annotated[str, Form(max_length=1024)] = "",
    next: Annotated[str, Form(max_length=2048)] = "",
) -> Response:
    ip = request.client.host if request.client else "unknown"
    email = email.strip()
    now = clock()
    decision = await run_in_threadpool(throttle.assess, conn, email, ip, now)
    if decision.blocked_until is not None:
        error = blocked_message(decision.blocked_until, now)
        return _login_page(request, config, status=429, error=error, next_=next)
    if decision.delay:
        await sleep(decision.delay)

    outcome = await run_in_threadpool(_check_login, conn, email, password, ip, now)
    if outcome.kind == "bad":
        return _login_page(request, config, status=400, error=GENERIC_ERROR, next_=next)
    if outcome.kind != "ok" or outcome.session is None:
        message = PENDING if outcome.kind == "pending" else DISABLED
        return _login_page(request, config, status=403, error=message, next_=next)

    target = "/password" if outcome.must_change else safe_next(next)
    return signed_in_redirect(outcome.session, config, target)


@router.post("/logout")
def logout(
    request: Request, user: CurrentUser, conn: Annotated[Connection, Depends(get_db)]
) -> Response:
    with transaction(conn):
        sessions.delete(conn, request.state.session_token)
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return response


@router.get("/password")
def password_form(request: Request, user: CurrentUser) -> Response:
    return render(request, "password.html", {"forced": user.must_change_password})


@router.post("/password")
def change_password(
    request: Request,
    user: CurrentUser,
    conn: Annotated[Connection, Depends(get_db)],
    current_password: Annotated[str, Form(max_length=1024)] = "",
    new_password: Annotated[str, Form(max_length=1024)] = "",
    repeat_password: Annotated[str, Form(max_length=1024)] = "",
) -> Response:
    def refuse(message: str) -> Response:
        context = {"forced": user.must_change_password, "error": message}
        return render(request, "password.html", context, status=400)

    if not verify_password(current_password, user.password_hash):
        return refuse("Current password is wrong.")
    if new_password != repeat_password:
        return refuse("The new passwords do not match.")
    try:
        with transaction(conn):
            accounts.change_password(
                conn, user, new_password, keep_token=request.state.session_token
            )
    except PasswordPolicyError as exc:
        return refuse(str(exc))
    return RedirectResponse("/", status_code=303)
