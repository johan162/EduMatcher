"""Assigning profiles to groups and students, and granting extra attempts
(design §6.2, §6.4; workplan MQ8).

The forms sit on the group page, the student page and, for a selection of
students, a second step after the bulk-action menu. Exam windows are typed
as local times in the school's zone and stored as UTC (design §11).
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import Response

from miquiz import assignments, groups, profile_store, timefmt
from miquiz.auth import AdminUser
from miquiz.clock import Clock
from miquiz.db import Connection, transaction
from miquiz.deps import get_clock, get_db
from miquiz.flash import Message
from miquiz.profiles import Kind, Scope
from miquiz.repo import users
from miquiz.routes.admin_students import BULK_FORM_LIMITS, back_path
from miquiz.routes.common import (
    existing_id,
    parse_id,
    parse_ids,
    plural_word,
    redirect_with_flash,
)

router = APIRouter()

Db = Annotated[Connection, Depends(get_db)]
Now = Annotated[Clock, Depends(get_clock)]


def group_id(gid: int) -> int:
    return existing_id(gid)


def student_id(sid: int) -> int:
    return existing_id(sid)


GroupId = Annotated[int, Depends(group_id)]
StudentId = Annotated[int, Depends(student_id)]
Short = Annotated[str, Form(max_length=40)]


class _Refused(ValueError):
    pass


def _kind(text: str) -> Kind:
    if text == "practice":
        return "practice"
    if text == "real":
        return "real"
    raise HTTPException(status_code=400, detail="Choose practice or real.")


def _window(
    conn: Connection, opens: str, closes: str
) -> tuple[datetime | None, datetime | None]:
    zone = timefmt.get_zone(conn)
    try:
        return (
            timefmt.parse_local_datetime(opens, zone) if opens.strip() else None,
            timefmt.parse_local_datetime(closes, zone) if closes.strip() else None,
        )
    except ValueError:
        raise _Refused("A window time is not a date and time.") from None


def _assign(
    conn: Connection,
    scope: Scope,
    targets: list[int],
    form: tuple[str, str, str, str],
    actor: int,
    now: datetime,
) -> tuple[int, str]:
    """Run one assignment from form values; returns (count, profile name)."""
    kind_text, profile_text, opens, closes = form
    kind = _kind(kind_text)
    profile_id = parse_id(profile_text)
    if profile_id is None:
        raise _Refused("Choose a profile.")
    opens_at, closes_at = _window(conn, opens, closes)
    try:
        with transaction(conn):
            n = assignments.assign(
                conn,
                scope=scope,
                target_ids=targets,
                kind=kind,
                profile_id=profile_id,
                actor_id=actor,
                now=now,
                opens_at=opens_at,
                closes_at=closes_at,
            )
    except assignments.AssignmentError as exc:
        raise _Refused(str(exc)) from None
    stored = profile_store.get(conn, profile_id)
    return n, stored.name if stored else ""


# --- groups -----------------------------------------------------------------------------------------


@router.post("/admin/groups/{gid:int}/assign")
def assign_group(
    request: Request,
    user: AdminUser,
    conn: Db,
    clock: Now,
    gid: GroupId,
    kind: Short = "",
    profile_id: Short = "",
    opens_at: Short = "",
    closes_at: Short = "",
) -> Response:
    group = groups.get(conn, gid)
    if group is None:
        raise HTTPException(status_code=404)
    here = f"/admin/groups/{gid}"
    try:
        _, name = _assign(
            conn,
            "group",
            [gid],
            (kind, profile_id, opens_at, closes_at),
            user.id,
            clock(),
        )
    except _Refused as exc:
        return redirect_with_flash(request, here, Message("bad", str(exc)))
    return redirect_with_flash(
        request, here, Message("ok", f"{group.name} gets {name} for {kind} exams.")
    )


@router.post("/admin/groups/{gid:int}/unassign")
def unassign_group(
    request: Request,
    user: AdminUser,
    conn: Db,
    clock: Now,
    gid: GroupId,
    kind: Short = "",
) -> Response:
    if groups.get(conn, gid) is None:
        raise HTTPException(status_code=404)
    with transaction(conn):
        done = assignments.unassign(
            conn,
            scope="group",
            target_id=gid,
            kind=_kind(kind),
            actor_id=user.id,
            now=clock(),
        )
    text = (
        f"The {kind} assignment was removed."
        if done
        else "There was nothing to remove."
    )
    return redirect_with_flash(
        request, f"/admin/groups/{gid}", Message("ok" if done else "warn", text)
    )


# --- one student ----------------------------------------------------------------------------------------


def _student(conn: Connection, sid: int) -> users.User:
    found = users.get_by_id(conn, sid)
    if found is None or found.role != "student":
        raise HTTPException(status_code=404)
    return found


@router.post("/admin/students/{sid:int}/assign")
def assign_student(
    request: Request,
    user: AdminUser,
    conn: Db,
    clock: Now,
    sid: StudentId,
    kind: Short = "",
    profile_id: Short = "",
    opens_at: Short = "",
    closes_at: Short = "",
) -> Response:
    student = _student(conn, sid)
    here = f"/admin/students/{sid}"
    try:
        _, name = _assign(
            conn,
            "student",
            [sid],
            (kind, profile_id, opens_at, closes_at),
            user.id,
            clock(),
        )
    except _Refused as exc:
        return redirect_with_flash(request, here, Message("bad", str(exc)))
    return redirect_with_flash(
        request, here, Message("ok", f"{student.name} gets {name} for {kind} exams.")
    )


@router.post("/admin/students/{sid:int}/unassign")
def unassign_student(
    request: Request,
    user: AdminUser,
    conn: Db,
    clock: Now,
    sid: StudentId,
    kind: Short = "",
) -> Response:
    _student(conn, sid)
    with transaction(conn):
        done = assignments.unassign(
            conn,
            scope="student",
            target_id=sid,
            kind=_kind(kind),
            actor_id=user.id,
            now=clock(),
        )
    text = (
        f"The student's own {kind} assignment was removed."
        if done
        else "There was nothing to remove."
    )
    return redirect_with_flash(
        request, f"/admin/students/{sid}", Message("ok" if done else "warn", text)
    )


def _grant(
    conn: Connection,
    ids: list[int],
    profile_text: str,
    extra_text: str,
    reason: str,
    actor: int,
    now: datetime,
) -> int:
    profile_id = parse_id(profile_text)
    if profile_id is None:
        raise _Refused("Choose a profile.")
    try:
        extra = int(extra_text.strip())
    except ValueError:
        raise _Refused("Extra attempts is a whole number.") from None
    try:
        with transaction(conn):
            return assignments.grant(
                conn,
                ids,
                profile_id=profile_id,
                extra=extra,
                reason=reason,
                actor_id=actor,
                now=now,
            )
    except assignments.AssignmentError as exc:
        raise _Refused(str(exc)) from None


@router.post("/admin/students/{sid:int}/grant")
def grant_student(
    request: Request,
    user: AdminUser,
    conn: Db,
    clock: Now,
    sid: StudentId,
    profile_id: Short = "",
    extra: Short = "",
    reason: Annotated[str, Form(max_length=assignments.MAX_REASON)] = "",
) -> Response:
    student = _student(conn, sid)
    here = f"/admin/students/{sid}"
    try:
        _grant(conn, [sid], profile_id, extra, reason, user.id, clock())
    except _Refused as exc:
        return redirect_with_flash(request, here, Message("bad", str(exc)))
    return redirect_with_flash(
        request, here, Message("ok", f"{student.name} got {extra} extra attempt(s).")
    )


# --- a selection of students -----------------------------------------------------------------------------


@router.post("/admin/students/bulk/assign", form_limits=BULK_FORM_LIMITS)
def bulk_assign(
    request: Request,
    user: AdminUser,
    conn: Db,
    clock: Now,
    ids: Annotated[list[str] | None, Form()] = None,
    kind: Short = "",
    profile_id: Short = "",
    opens_at: Short = "",
    closes_at: Short = "",
    back: Annotated[str, Form(max_length=600)] = "",
) -> Response:
    here = back_path(back)
    try:
        n, name = _assign(
            conn,
            "student",
            parse_ids(ids),
            (kind, profile_id, opens_at, closes_at),
            user.id,
            clock(),
        )
    except _Refused as exc:
        return redirect_with_flash(request, here, Message("bad", str(exc)))
    return redirect_with_flash(
        request,
        here,
        Message("ok", f"Assigned {name} to {plural_word(n, 'student', 'students')}."),
    )


@router.post("/admin/students/bulk/grant", form_limits=BULK_FORM_LIMITS)
def bulk_grant(
    request: Request,
    user: AdminUser,
    conn: Db,
    clock: Now,
    ids: Annotated[list[str] | None, Form()] = None,
    profile_id: Short = "",
    extra: Short = "",
    reason: Annotated[str, Form(max_length=assignments.MAX_REASON)] = "",
    back: Annotated[str, Form(max_length=600)] = "",
) -> Response:
    here = back_path(back)
    try:
        n = _grant(conn, parse_ids(ids), profile_id, extra, reason, user.id, clock())
    except _Refused as exc:
        return redirect_with_flash(request, here, Message("bad", str(exc)))
    return redirect_with_flash(
        request,
        here,
        Message(
            "ok",
            f"Granted {extra} extra attempt(s) to {plural_word(n, 'student', 'students')}.",
        ),
    )
