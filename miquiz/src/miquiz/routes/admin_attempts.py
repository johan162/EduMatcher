"""*Admin → Attempts*: the list, the full review and the three actions
(design §6.6, §8, §10.1; workplan MQ11), and the certificate check (§10.4,
MQ13).

The review shows every attempt at ``full`` detail, whatever the student
was shown, with reused known questions marked. *Force submit*, *Void* (a
reason is required) and *Raise feedback level* each write one audit row.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import Response

from miquiz import attempts, certificates, groups, profile_store, results, timefmt
from miquiz.auth import AdminUser
from miquiz.clock import Clock
from miquiz.db import Connection
from miquiz.deps import get_clock, get_db, get_secret
from miquiz.flash import Message
from miquiz.paging import paginate
from miquiz.repo import users
from miquiz.routes.common import (
    clip,
    existing_id,
    page_links,
    parse_id,
    parse_page,
    redirect_with_flash,
)
from miquiz.routes.exam import FEEDBACK_NAMES, minutes_text, result_context
from miquiz.templating import render

router = APIRouter()

Db = Annotated[Connection, Depends(get_db)]
Now = Annotated[Clock, Depends(get_clock)]
Q = Annotated[str, Query(max_length=200)]


def attempt_id(aid: int) -> int:
    return existing_id(aid)


AttemptId = Annotated[int, Depends(attempt_id)]


@router.get("/admin/attempts")
def attempt_list(
    request: Request,
    user: AdminUser,
    conn: Db,
    q: Q = "",
    group: Q = "",
    profile: Q = "",
    kind: Q = "",
    status: Q = "",
    since: Q = "",
    until: Q = "",
    page: Q = "1",
) -> Response:
    zone = timefmt.get_zone(conn)
    problems: list[str] = []

    def day(text: str, *, end: bool) -> datetime | None:
        if not text.strip():
            return None
        try:
            return timefmt.parse_local(text, zone, end_of_day=end)
        except ValueError:
            problems.append(f"{text!r} is not a date (YYYY-MM-DD); it was ignored.")
            return None

    f = attempts.Filters(
        q=clip(q),
        group_id=parse_id(group),
        profile_id=parse_id(profile),
        kind=kind if kind in ("practice", "real") else "",
        status=status if status in ("in_progress", "submitted", "void") else "",
        since=day(since, end=False),
        before=day(until, end=True),
    )
    total, _ = attempts.search(conn, f, limit=1, offset=0)
    paging = paginate(total, parse_page(page))
    _, rows = attempts.search(conn, f, limit=paging.limit, offset=paging.offset)
    params = [
        (k, v)
        for k, v in (
            ("q", f.q),
            ("group", str(f.group_id or "")),
            ("profile", str(f.profile_id or "")),
            ("kind", f.kind),
            ("status", f.status),
            ("since", since.strip()),
            ("until", until.strip()),
        )
        if v
    ]
    return render(
        request,
        "attempts.html",
        {
            "rows": [
                (
                    timefmt.fmt(r.attempt.started_at, zone),
                    r,
                    results.percent_text(r.attempt),
                )
                for r in rows
            ],
            "f": f,
            "since": since.strip(),
            "until": until.strip(),
            "groups": groups.list_groups(conn),
            "profiles": profile_store.all_profiles(conn),
            "paging": paging,
            "links": page_links("/admin/attempts", params, paging),
            "zone": str(zone),
            "problems": problems,
        },
    )


def _attempt(conn: Connection, aid: int) -> attempts.Attempt:
    found = attempts.get(conn, aid)
    if found is None:
        raise HTTPException(status_code=404)
    return found


@router.get("/admin/attempts/{aid:int}")
def review(
    request: Request, user: AdminUser, conn: Db, clock: Now, aid: AttemptId
) -> Response:
    attempts.expire_if_due(conn, aid, clock())
    attempt = _attempt(conn, aid)
    student = users.get_by_id(conn, attempt.user_id)
    zone = timefmt.get_zone(conn)
    context = result_context(conn, attempt, admin=True)
    if attempt.status == "in_progress":
        context["questions"] = []  # not graded yet: nothing to mark against
    level = attempt.feedback_level
    higher = (
        [
            x
            for x in attempts.LEVELS
            if attempts.LEVELS.index(x) > attempts.LEVELS.index(level)
        ]
        if level and attempt.status == "submitted"
        else []
    )
    return render(
        request,
        "attempt_review.html",
        {
            **context,
            "student": student,
            "started": timefmt.fmt(attempt.started_at, zone),
            "deadline": timefmt.fmt(attempt.deadline_at, zone),
            "voided": timefmt.fmt(attempt.voided_at, zone),
            "higher": [(x, FEEDBACK_NAMES[x]) for x in higher],
            "level_names": FEEDBACK_NAMES,
            "remaining": (
                minutes_text(attempt.remaining_seconds(clock()) or 0)
                if attempt.deadline_at
                else None
            ),
            "certificate_id": (
                certificates.certificate_id(get_secret(request), attempt.id)
                if context["certificate"]
                else None
            ),
        },
    )


def _done(request: Request, aid: int, text: str) -> Response:
    return redirect_with_flash(request, f"/admin/attempts/{aid}", Message("ok", text))


def _refused(request: Request, aid: int, exc: Exception) -> Response:
    return redirect_with_flash(
        request, f"/admin/attempts/{aid}", Message("bad", str(exc))
    )


@router.post("/admin/attempts/{aid:int}/force-submit")
def force_submit(
    request: Request, user: AdminUser, conn: Db, clock: Now, aid: AttemptId
) -> Response:
    _attempt(conn, aid)
    try:
        attempts.force_submit(conn, aid, actor_id=user.id, now=clock())
    except attempts.AttemptError as exc:
        return _refused(request, aid, exc)
    return _done(request, aid, "The attempt was submitted and graded.")


@router.post("/admin/attempts/{aid:int}/void")
def void(
    request: Request,
    user: AdminUser,
    conn: Db,
    clock: Now,
    aid: AttemptId,
    reason: Annotated[str, Form(max_length=attempts.MAX_VOID_REASON + 100)] = "",
) -> Response:
    _attempt(conn, aid)
    try:
        attempts.void(conn, aid, reason, actor_id=user.id, now=clock())
    except attempts.AttemptError as exc:
        return _refused(request, aid, exc)
    return _done(request, aid, "The attempt is void; it no longer counts.")


@router.post("/admin/attempts/{aid:int}/raise")
def raise_level(
    request: Request,
    user: AdminUser,
    conn: Db,
    clock: Now,
    aid: AttemptId,
    level: Annotated[str, Form(max_length=20)] = "",
) -> Response:
    _attempt(conn, aid)
    try:
        attempts.raise_level(conn, aid, level, actor_id=user.id, now=clock())
    except attempts.AttemptError as exc:
        return _refused(request, aid, exc)
    return _done(
        request, aid, f"The student now sees: {FEEDBACK_NAMES.get(level, level)}."
    )


# --- certificates (MQ13) ------------------------------------------------------------------------------


@router.get("/admin/attempts/verify")
def verify(request: Request, user: AdminUser, conn: Db, id: Q = "") -> Response:
    """Check a printed certificate id (§10.4) and show its attempt."""
    text = id.strip()
    outcome = None
    attempt = None
    student = None
    if text:
        found = certificates.verify(get_secret(request), text)
        attempt = attempts.get(conn, found) if found is not None else None
        valid = attempt is not None and certificates.issuable(attempt)
        outcome = "valid" if valid else "invalid"
        if attempt is not None and valid:
            student = users.get_by_id(conn, attempt.user_id)
        else:
            attempt = None
    zone = timefmt.get_zone(conn)
    return render(
        request,
        "certificate_verify.html",
        {
            "id": text,
            "outcome": outcome,
            "attempt": attempt,
            "student": student,
            "percent": results.percent_text(attempt) if attempt else "",
            "submitted": timefmt.fmt(attempt.submitted_at, zone) if attempt else "",
        },
    )
