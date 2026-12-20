"""Authentication and authorization dependencies (design §5.4).

``require_user`` is the one gate for signed-in routes. It loads the session
from the cookie, checks the session's CSRF token on every unsafe request,
and sends a user who must change their password to the change page. Because
the CSRF check lives in the gate, no guarded route can forget it.

Routes that work without a session are listed in ``PUBLIC_ROUTES``; a test
fails for any route that is neither listed nor guarded, and for any public
route that changes state without ``require_pre_csrf``.
"""

from __future__ import annotations

import hmac
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from miquiz import sessions
from miquiz.clock import Clock
from miquiz.db import Connection
from miquiz.deps import get_clock, get_db
from miquiz.repo.users import User
from miquiz.security import SAFE_METHODS

SESSION_COOKIE = "miquiz_session"
PRE_CSRF_COOKIE = "miquiz_pre_csrf"
CSRF_HEADER = "x-csrf-token"
CSRF_FIELD = "csrf_token"

PUBLIC_ROUTES: frozenset[tuple[str, str]] = frozenset(
    {
        ("GET", "/healthz"),
        ("GET", "/login"),
        ("POST", "/login"),
        ("GET", "/register"),
        ("POST", "/register"),
        ("POST", "/claim"),
        ("GET", "/privacy"),
    }
)
# What a user who must change their password may still reach.
# Display preferences are allowed too: someone who needs large text must be
# able to set it before they can read the change-password page.
ALLOWED_DURING_FORCED_CHANGE = frozenset({"/password", "/logout", "/preferences"})
_FORM_TYPES = ("application/x-www-form-urlencoded", "multipart/form-data")


class LoginRequired(Exception):
    """No live session: GET requests are redirected to the login page."""


class PasswordChangeRequired(Exception):
    """The user must change their password before anything else."""


async def _submitted_token(request: Request) -> str | None:
    """The CSRF token of an unsafe request: the HTMX header, else the form field."""
    header = request.headers.get(CSRF_HEADER)
    if header:
        return header
    if request.headers.get("content-type", "").startswith(_FORM_TYPES):
        value = (await request.form()).get(CSRF_FIELD)
        return value if isinstance(value, str) else None
    return None


def _same(a: str | None, b: str | None) -> bool:
    return bool(a) and bool(b) and hmac.compare_digest(str(a), str(b))


async def require_user(
    request: Request,
    conn: Annotated[Connection, Depends(get_db)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> User:
    token = request.cookies.get(SESSION_COOKIE, "")
    session = await run_in_threadpool(sessions.lookup, conn, token, clock())
    if session is None:
        raise LoginRequired()
    request.state.user = session.user
    request.state.csrf = session.csrf
    request.state.session_token = token
    if request.method not in SAFE_METHODS:
        if not _same(await _submitted_token(request), session.csrf):
            raise HTTPException(
                status_code=403,
                detail="Security token missing or wrong. Reload the page and try again.",
            )
    if (
        session.user.must_change_password
        and request.url.path not in ALLOWED_DURING_FORCED_CHANGE
    ):
        raise PasswordChangeRequired()
    return session.user


def require_admin(user: Annotated[User, Depends(require_user)]) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Admins only.")
    return user


def require_student(user: Annotated[User, Depends(require_user)]) -> User:
    if user.role != "student":
        raise HTTPException(status_code=403, detail="Students only.")
    return user


async def require_pre_csrf(request: Request) -> None:
    """Double-submit check for forms used before signing in (login, register, claim)."""
    cookie = request.cookies.get(PRE_CSRF_COOKIE)
    submitted = None
    if request.headers.get("content-type", "").startswith(_FORM_TYPES):
        value = (await request.form()).get(CSRF_FIELD)
        submitted = value if isinstance(value, str) else None
    if not _same(cookie, submitted):
        raise HTTPException(status_code=403, detail="Form expired; reload the page.")


CurrentUser = Annotated[User, Depends(require_user)]
AdminUser = Annotated[User, Depends(require_admin)]
StudentUser = Annotated[User, Depends(require_student)]
