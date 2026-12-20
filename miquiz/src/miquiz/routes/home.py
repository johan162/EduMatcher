"""Landing pages. ``/`` sends each role to its home. The admin dashboard is
here; the student dashboard is in ``routes/exam.py``."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse, Response

from miquiz import dashboard, settings, timefmt
from miquiz.auth import AdminUser, CurrentUser
from miquiz.clock import Clock
from miquiz.db import Connection
from miquiz.deps import get_clock, get_db
from miquiz.navigation import has_get_route
from miquiz.templating import render

router = APIRouter()


@router.get("/")
def home(user: CurrentUser) -> Response:
    return RedirectResponse("/admin" if user.is_admin else "/student", status_code=303)


@router.get("/admin")
def admin_home(
    request: Request,
    user: AdminUser,
    conn: Annotated[Connection, Depends(get_db)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> Response:
    zone = timefmt.get_zone(conn)
    figures = dashboard.counts(conn, clock(), zone)
    routes = list(request.app.routes)
    alerts = [
        # A link is offered only to a page that exists (never a dead link).
        (
            a,
            (
                a.href
                if a.href and has_get_route(routes, a.href.split("?", 1)[0])
                else None
            ),
        )
        for a in dashboard.alerts(conn, clock())
    ]
    latest = [
        (timefmt.fmt(s.submitted_at, zone), s)
        for s in dashboard.latest_submissions(conn)
    ]
    pending = [
        (timefmt.fmt(p.registered_at, zone), p)
        for p in dashboard.pending_students(conn)
    ]
    return render(
        request,
        "admin_home.html",
        {
            "figures": [
                ("Active students", figures.active_students),
                ("Waiting for approval", figures.pending_approvals),
                ("Exams in progress", figures.in_progress),
                ("Attempts today", figures.attempts_today),
            ],
            "nixie": settings.get(conn, "figure_style") == "nixie",
            "alerts": alerts,
            "latest": latest,
            "pending": pending,
            "zone": str(zone),
        },
    )
