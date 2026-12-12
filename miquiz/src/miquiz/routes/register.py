"""The public */register* page: claim an imported account or register a new
one, and the */privacy* page (design §5.2, D6, D7, D30, D34).

Both forms are used before signing in, so they carry the double-submit
token of the login form (``require_pre_csrf``). A successful claim, and a
registration that needs no approval, sign the student straight in. Claims
share the login throttle: a blocked (e-mail, computer) pair is refused before
anything is checked. A wrong registration code counts as a failed sign-in of
the computer's address, so many of them slow registration down from that
address. Both handlers are ``async`` for the same reason as the login
handler (a delay is an ``await``, not a blocked thread).
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

from miquiz import registration, sessions, settings, throttle
from miquiz.auth import require_pre_csrf
from miquiz.clock import Clock
from miquiz.config import Config
from miquiz.db import Connection, transaction
from miquiz.deps import Sleep, get_clock, get_config, get_db, get_secret, get_sleep
from miquiz.render import render_markdown
from miquiz.repo import users
from miquiz.routes.auth import blocked_message, render_pre_session, signed_in_redirect
from miquiz.templating import render

router = APIRouter()

Db = Annotated[Connection, Depends(get_db)]
Cfg = Annotated[Config, Depends(get_config)]
Now = Annotated[Clock, Depends(get_clock)]
Text = Annotated[str, Form(max_length=320)]
Secret = Annotated[str, Form(max_length=1024)]


def _page_context(conn: Connection) -> dict[str, Any]:
    notice = str(settings.get(conn, "privacy_notice")).strip()
    return {
        "registration_enabled": bool(settings.get(conn, "registration_enabled")),
        "require_reg_code": bool(settings.get(conn, "require_reg_code")),
        "require_claim_code": bool(settings.get(conn, "require_claim_code")),
        "privacy": render_markdown(notice) if notice else None,
    }


def _register_page(
    request: Request,
    conn: Connection,
    config: Config,
    *,
    status: int = 200,
    claim_error: str | None = None,
    register_error: str | None = None,
) -> Response:
    context = _page_context(conn)
    context.update(claim_error=claim_error, register_error=register_error)
    return render_pre_session(request, config, "register.html", context, status=status)


@router.get("/register")
def register_form(request: Request, conn: Db, config: Cfg) -> Response:
    return _register_page(request, conn, config)


def _start_session(
    conn: Connection, user_id: int, now: datetime
) -> sessions.NewSession:
    with transaction(conn):
        users.record_login(conn, user_id, now)
        return sessions.create(conn, user_id, now)


@router.post("/register", dependencies=[Depends(require_pre_csrf)])
async def register(
    request: Request,
    conn: Db,
    config: Cfg,
    clock: Now,
    sleep: Annotated[Sleep, Depends(get_sleep)],
    name: Text = "",
    email: Text = "",
    reg_code: Annotated[str, Form(max_length=64)] = "",
    password: Secret = "",
    repeat: Secret = "",
) -> Response:
    ip = request.client.host if request.client else "unknown"
    now = clock()
    # Wrong codes count for this address (REGISTER_KEY); only the per-address
    # delay applies, so a class behind one address is never shut out.
    decision = await run_in_threadpool(throttle.assess, conn, email, ip, now)
    if decision.delay:
        await sleep(decision.delay)

    def attempt() -> Response:
        try:
            result = registration.register(
                conn,
                name=name,
                email=email,
                password=password,
                repeat=repeat,
                code=reg_code,
                ip=ip,
                now=now,
            )
        except (registration.FormProblem, registration.Refused) as exc:
            return _register_page(
                request, conn, config, status=400, register_error=str(exc)
            )
        if result.status == "pending":
            return render(request, "registered.html")
        return signed_in_redirect(_start_session(conn, result.user_id, now), config)

    return await run_in_threadpool(attempt)


@router.post("/claim", dependencies=[Depends(require_pre_csrf)])
async def claim(
    request: Request,
    conn: Db,
    config: Cfg,
    clock: Now,
    sleep: Annotated[Sleep, Depends(get_sleep)],
    email: Text = "",
    code: Annotated[str, Form(max_length=64)] = "",
    password: Secret = "",
    repeat: Secret = "",
) -> Response:
    ip = request.client.host if request.client else "unknown"
    now = clock()
    decision = await run_in_threadpool(throttle.assess, conn, email, ip, now)
    if decision.blocked_until is not None:
        return await run_in_threadpool(
            lambda: _register_page(
                request,
                conn,
                config,
                status=429,
                claim_error=blocked_message(decision.blocked_until or now, now),
            )
        )
    if decision.delay:
        await sleep(decision.delay)

    def attempt() -> Response:
        try:
            user_id = registration.claim(
                conn,
                get_secret(request),
                email=email,
                code=code,
                password=password,
                repeat=repeat,
                ip=ip,
                now=now,
            )
        except (registration.FormProblem, registration.Refused) as exc:
            return _register_page(
                request, conn, config, status=400, claim_error=str(exc)
            )
        return signed_in_redirect(_start_session(conn, user_id, now), config)

    return await run_in_threadpool(attempt)


@router.get("/privacy")
def privacy(request: Request, conn: Db) -> Response:
    notice = str(settings.get(conn, "privacy_notice")).strip()
    if not notice:
        raise HTTPException(status_code=404)
    return render(request, "privacy.html", {"privacy": render_markdown(notice)})
