"""Admin accounts and the audit log (design §5.3, §10.1).

The log is read-only here: there is no route that changes or deletes a row,
and a student's deletion scrubs it in the same transaction as the delete
(see ``audit.scrub``).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, Response

from miquiz import admins, audit, timefmt
from miquiz.auth import AdminUser
from miquiz.clock import Clock
from miquiz.db import Connection, transaction
from miquiz.deps import get_clock, get_db
from miquiz.flash import Message
from miquiz.repo import users
from miquiz.routes.common import (
    clip,
    existing_id,
    page_links,
    parse_id,
    parse_page,
    redirect_with_flash,
)
from miquiz.templating import render

router = APIRouter()

Db = Annotated[Connection, Depends(get_db)]
Now = Annotated[Clock, Depends(get_clock)]


def admin_id(aid: int) -> int:
    return existing_id(aid)


AdminId = Annotated[int, Depends(admin_id)]


def _admin(conn: Connection, aid: int) -> users.User:
    found = users.get_by_id(conn, aid)
    if found is None or found.role != "admin":
        raise HTTPException(status_code=404)
    return found


def _list_page(
    request: Request,
    conn: Connection,
    *,
    values: dict[str, str] | None = None,
    error: str | None = None,
    status: int = 200,
) -> Response:
    return render(
        request,
        "admins.html",
        {"rows": admins.list_admins(conn), "values": values or {}, "error": error},
        status,
    )


@router.get("/admin/admins")
def admin_list(request: Request, user: AdminUser, conn: Db) -> Response:
    return _list_page(request, conn)


def _secret_page(
    request: Request, *, name: str, email: str, password: str, heading: str
) -> Response:
    response: HTMLResponse = render(
        request,
        "secret.html",
        {
            "heading": heading,
            "who_name": name,
            "who_email": email,
            "kind": "password",
            "secret": password,
            "back_href": "/admin/admins",
            "back_label": "Back to the admins",
        },
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@router.post("/admin/admins/new")
def add_admin(
    request: Request,
    user: AdminUser,
    conn: Db,
    clock: Now,
    name: Annotated[str, Form()] = "",
    email: Annotated[str, Form()] = "",
) -> Response:
    try:
        with transaction(conn):
            created = admins.add_admin(
                conn, name=name, email=email, actor_id=user.id, now=clock()
            )
    except admins.AdminError as exc:
        return _list_page(
            request,
            conn,
            values={"name": name, "email": email},
            error=str(exc),
            status=400,
        )
    return _secret_page(
        request,
        name=name.strip(),
        email=email.strip().lower(),
        password=created.password,
        heading="Admin added",
    )


@router.post("/admin/admins/{aid:int}/reset")
def reset_admin(
    request: Request, user: AdminUser, conn: Db, clock: Now, aid: AdminId
) -> Response:
    target = _admin(conn, aid)
    try:
        with transaction(conn):
            issued = admins.reset_admin_password(
                conn, aid, actor_id=user.id, now=clock()
            )
    except admins.AdminError as exc:
        return redirect_with_flash(request, "/admin/admins", Message("bad", str(exc)))
    return _secret_page(
        request,
        name=target.name,
        email=target.email,
        password=issued.password,
        heading="Password reset",
    )


@router.post("/admin/admins/{aid:int}/disable")
def disable_admin(
    request: Request, user: AdminUser, conn: Db, clock: Now, aid: AdminId
) -> Response:
    target = _admin(conn, aid)
    try:
        with transaction(conn):
            admins.set_admin_enabled(
                conn, aid, enabled=False, actor_id=user.id, now=clock()
            )
    except admins.AdminError as exc:
        return redirect_with_flash(request, "/admin/admins", Message("bad", str(exc)))
    return redirect_with_flash(
        request,
        "/admin/admins",
        Message("ok", f"{target.name} is disabled and signed out."),
    )


@router.post("/admin/admins/{aid:int}/enable")
def enable_admin(
    request: Request, user: AdminUser, conn: Db, clock: Now, aid: AdminId
) -> Response:
    target = _admin(conn, aid)
    with transaction(conn):  # enabling cannot be refused: only disabling has rules
        admins.set_admin_enabled(conn, aid, enabled=True, actor_id=user.id, now=clock())
    return redirect_with_flash(
        request, "/admin/admins", Message("ok", f"{target.name} is enabled.")
    )


# --- the audit log --------------------------------------------------------------------------------------------


@router.get("/admin/audit")
def audit_log(
    request: Request,
    user: AdminUser,
    conn: Db,
    actor: str = "",
    action: str = "",
    since: str = "",
    until: str = "",
    page: str = "1",
) -> Response:
    zone = timefmt.get_zone(conn)
    notes: list[str] = []
    actor_text = actor.strip()
    actor_id = 0 if actor_text == "system" else parse_id(actor_text)
    action_text = clip(action, 100)
    since_at = until_at = None
    since_text, until_text = since.strip(), until.strip()
    try:
        since_at = timefmt.parse_local(since_text, zone) if since_text else None
    except ValueError:
        notes.append("“From” is not a date. Write it as YYYY-MM-DD.")
        since_text = ""
    try:
        until_at = (
            timefmt.parse_local(until_text, zone, end_of_day=True)
            if until_text
            else None
        )
    except ValueError:
        notes.append("“To” is not a date. Write it as YYYY-MM-DD.")
        until_text = ""
    entries, paging = audit.list_entries(
        conn,
        actor_id=actor_id,
        action=action_text or None,
        since=since_at,
        until=until_at,
        page=parse_page(page),
    )
    params: list[tuple[str, str]] = []
    if actor_id is not None:
        params.append(("actor", "system" if actor_id == 0 else str(actor_id)))
    if action_text:
        params.append(("action", action_text))
    if since_text:
        params.append(("since", since_text))
    if until_text:
        params.append(("until", until_text))
    present = audit.actions_present(conn)
    families = sorted({a.split(".", 1)[0] + "." for a in present if "." in a})
    return render(
        request,
        "audit.html",
        {
            "rows": [(timefmt.fmt(e.at, zone), e) for e in entries],
            "paging": paging,
            "links": page_links(request.url.path, params, paging),
            "zone": str(zone),
            "notes": notes,
            "admin_choices": admins.list_admins(conn),
            "actor": "system" if actor_id == 0 else (actor_id or ""),
            "action": action_text,
            "since": since_text,
            "until": until_text,
            "families": families,
            "actions": present,
        },
    )
