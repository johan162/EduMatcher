"""*Admin → Statistics* and *Admin → Reports* (design §10.2–§10.4; workplan
MQ12, MQ13).

Both pages read the same filters: profile, kind (real by default, §10.2),
group and a date range typed in the school's zone. The reports page offers
the CSV exports and the printable reports for that selection; the printable
student report and the certificate live next to the student and the result.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Any
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response

from miquiz import (
    attempts,
    charts,
    csvio,
    groups,
    profile_store,
    results,
    settings,
    stats,
    students,
    timefmt,
)
from miquiz.auth import AdminUser, StudentUser
from miquiz.certificates import certificate_id, issuable, qr_data_uri
from miquiz.db import Connection
from miquiz.deps import get_db, get_secret
from miquiz.repo import users
from miquiz.routes.common import existing_id, parse_id
from miquiz.routes.exam import result_context
from miquiz.templating import render

router = APIRouter()

Db = Annotated[Connection, Depends(get_db)]
Q = Annotated[str, Query(max_length=40)]


@dataclass(frozen=True)
class Selection:
    filters: stats.Filters
    raw: dict[str, str]  # what was asked, for the form and the links
    problems: list[str]
    profile: profile_store.StoredProfile | None
    group: groups.Group | None

    @property
    def query(self) -> str:
        return urlencode({k: v for k, v in self.raw.items() if v})


def selection(
    conn: Connection, profile: str, kind: str, group: str, since: str, until: str
) -> Selection:
    zone = timefmt.get_zone(conn)
    problems: list[str] = []

    def day(text: str, end: bool) -> Any:
        if not text.strip():
            return None
        try:
            return timefmt.parse_local(text, zone, end_of_day=end)
        except ValueError:
            problems.append(f"{text!r} is not a date (YYYY-MM-DD); it was ignored.")
            return None

    pid, gid = parse_id(profile), parse_id(group)
    stored = profile_store.get(conn, pid) if pid else None
    chosen_group = groups.get(conn, gid) if gid else None
    kind = kind if kind in ("real", "practice", "both") else "real"
    f = stats.Filters(
        profile_id=stored.id if stored else None,
        kind=kind,
        group_id=chosen_group.id if chosen_group else None,
        since=day(since, False),
        before=day(until, True),
    )
    raw = {
        "profile": str(f.profile_id or ""),
        "kind": kind,
        "group": str(f.group_id or ""),
        "since": since.strip() if f.since else "",
        "until": until.strip() if f.before else "",
    }
    return Selection(f, raw, problems, stored, chosen_group)


def _form_context(conn: Connection, sel: Selection) -> dict[str, Any]:
    return {
        "sel": sel,
        "profiles": profile_store.all_profiles(conn),
        "groups": groups.list_groups(conn),
        "zone": str(timefmt.get_zone(conn)),
    }


def _pct(value: float | None) -> str:
    return "–" if value is None else stats.floor_tenth(value)


def figures(conn: Connection, sel: Selection) -> dict[str, Any]:
    """Everything the statistics page and the printable report show."""
    records = stats.load(conn, sel.filters)
    s = stats.summary(records)
    areas = stats.per_area(records)
    pass_mark = sel.profile.profile.pass_percent if sel.profile else None
    selected = "the selection"
    return {
        "records": records,
        "summary": s,
        "pass_rate": (
            "–" if s.pass_rate is None else stats.floor_tenth(100 * s.pass_rate)
        ),
        "mean": _pct(s.mean_percent),
        "median": _pct(s.median_percent),
        "mean_time": (
            "–" if s.mean_seconds is None else f"{int(s.mean_seconds // 60)} min"
        ),
        "histogram": charts.histogram(
            stats.histogram(records),
            pass_percent=pass_mark,
            title=f"Scores of {selected}, in 5 % bins",
        ),
        "bins": stats.histogram(records),
        "areas": areas,
        "area_chart": charts.bars(
            [(a.name, a.mean_percent) for a in areas],
            marker=pass_mark,
            title="Mean score per area",
        ),
        "items": stats.item_analysis(records),
        "pct": _pct,
    }


@router.get("/admin/statistics")
def statistics(
    request: Request,
    user: AdminUser,
    conn: Db,
    profile: Q = "",
    kind: Q = "real",
    group: Q = "",
    since: Q = "",
    until: Q = "",
) -> Response:
    sel = selection(conn, profile, kind, group, since, until)
    context = {**_form_context(conn, sel), **figures(conn, sel)}
    if sel.group is not None:
        context["progress"] = stats.group_progress(conn, sel.group.id)
    context["nixie"] = settings.get(conn, "figure_style") == "nixie"
    return render(request, "statistics.html", context)


# --- reports (MQ13) ----------------------------------------------------------------------------------


@router.get("/admin/reports")
def reports(
    request: Request,
    user: AdminUser,
    conn: Db,
    profile: Q = "",
    kind: Q = "real",
    group: Q = "",
    since: Q = "",
    until: Q = "",
) -> Response:
    sel = selection(conn, profile, kind, group, since, until)
    return render(request, "reports.html", _form_context(conn, sel))


def _csv(
    conn: Connection, name: str, header: list[str], rows: list[list[str]]
) -> Response:
    body = csvio.write_csv(
        header, rows, delimiter=str(settings.get(conn, "csv_delimiter"))
    )
    return Response(
        body,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


def _names(conn: Connection) -> dict[int, tuple[str, str]]:
    return {
        r[0]: (r[1], r[2]) for r in conn.execute("SELECT id, name, email FROM user")
    }


@router.get("/admin/reports/attempts.csv")
def attempts_csv(
    request: Request,
    user: AdminUser,
    conn: Db,
    profile: Q = "",
    kind: Q = "real",
    group: Q = "",
    since: Q = "",
    until: Q = "",
) -> Response:
    """One row per attempt, with each area's percent as a column (§10.4)."""
    sel = selection(conn, profile, kind, group, since, until)
    records = stats.load(conn, sel.filters)
    zone = timefmt.get_zone(conn)
    area_names: dict[str, str] = {}
    for r in records:
        for a in r.areas:
            area_names.setdefault(
                str(a.get("area")), str(a.get("name") or a.get("area"))
            )
    names = _names(conn)
    profiles = {p.id: p.name for p in profile_store.all_profiles(conn)}
    header = [
        "attempt_id",
        "student",
        "email",
        "profile",
        "kind",
        "started",
        "submitted",
        "minutes_used",
        "score",
        "max_score",
        "percent",
        "passed",
    ] + [f"area: {n}" for n in area_names.values()]
    rows: list[list[str]] = []
    for r in records:
        name, email = names.get(r.user_id, ("", ""))
        per = {
            str(a.get("area")): results.display_percent_or_dash(
                stats.as_int(a.get("earned")), stats.as_int(a.get("max"))
            )
            for a in r.areas
        }
        rows.append(
            [
                str(r.id),
                name,
                email,
                profiles.get(r.profile_id, ""),
                r.kind,
                timefmt.fmt(r.started_at, zone),
                timefmt.fmt(r.submitted_at, zone),
                str(int(r.used_seconds // 60)),
                str(r.score),
                str(r.max_score),
                results.display_percent_or_dash(r.score, r.max_score),
                "yes" if r.passed else "no",
            ]
            + [per.get(area, "") for area in area_names]
        )
    return _csv(conn, "attempts.csv", header, rows)


@router.get("/admin/reports/students.csv")
def students_csv(
    request: Request, user: AdminUser, conn: Db, group: Q = ""
) -> Response:
    """One row per student: status, groups, attempt counts, best practice
    and real result (§10.4). Void attempts never count."""
    gid = parse_id(group)
    where = "u.role = 'student'"
    params: list[object] = []
    if gid:
        where += " AND EXISTS (SELECT 1 FROM grp_member m WHERE m.user_id = u.id AND m.grp_id = ?)"
        params.append(gid)
    rows: list[list[str]] = []
    for u in conn.execute(
        f"SELECT u.id, u.name, u.email, u.status FROM user u WHERE {where}"
        " ORDER BY fold(u.name), u.id",
        params,
    ).fetchall():
        member_of = [
            r[0]
            for r in conn.execute(
                "SELECT g.name FROM grp g JOIN grp_member m ON m.grp_id = g.id"
                " WHERE m.user_id = ? ORDER BY fold(g.name)",
                (u["id"],),
            )
        ]
        practice = [
            a
            for a in attempts.of_student(conn, u["id"])
            if a.status == "submitted" and a.kind == "practice"
        ]
        best = max(
            (
                100 * a.score / a.max_score
                for a in practice
                if a.score is not None and a.max_score
            ),
            default=None,
        )
        real = students.real_results(conn, [u["id"]]).get(u["id"])
        rows.append(
            [
                u["name"],
                u["email"],
                u["status"],
                "; ".join(member_of),
                str(len(practice)),
                "" if best is None else stats.floor_tenth(best),
                str(real.attempts if real else 0),
                real.result if real and real.result else "",
            ]
        )
    header = [
        "name",
        "email",
        "status",
        "groups",
        "practice_attempts",
        "best_practice_percent",
        "real_attempts",
        "real_result",
    ]
    return _csv(conn, "students.csv", header, rows)


@router.get("/admin/reports/items.csv")
def items_csv(
    request: Request,
    user: AdminUser,
    conn: Db,
    profile: Q = "",
    kind: Q = "real",
    group: Q = "",
    since: Q = "",
    until: Q = "",
) -> Response:
    sel = selection(conn, profile, kind, group, since, until)
    header = [
        "question_id",
        "area",
        "n",
        "facility",
        "discrimination",
        "flags",
        "bank_versions",
    ] + [f"statement_{k}_{part}" for k in range(1, 6) for part in ("correct", "marked")]
    rows: list[list[str]] = []
    for q in stats.item_analysis(stats.load(conn, sel.filters)):
        cells = [
            q.question_id,
            q.area_name,
            str(q.n),
            f"{q.facility:.3f}",
            "" if q.discrimination is None else f"{q.discrimination:.3f}",
            "; ".join(q.flags),
            " ".join(str(v) for v in q.versions),
        ]
        # By number, not position: a profile that shows fewer statements can
        # leave some of them without any data.
        numbered = {s.number: s for s in q.statements}
        for k in range(1, 6):
            s = numbered.get(k)
            cells += (
                ["", ""]
                if s is None
                else ["true" if s.correct else "false", f"{s.mark_rate:.3f}"]
            )
        rows.append(cells)
    return _csv(conn, "items.csv", header, rows)


@router.get("/admin/reports/print")
def group_report(
    request: Request,
    user: AdminUser,
    conn: Db,
    profile: Q = "",
    kind: Q = "real",
    group: Q = "",
    since: Q = "",
    until: Q = "",
) -> Response:
    """The printable group/profile report: summary, distribution, areas and
    the student results (§10.4)."""
    sel = selection(conn, profile, kind, group, since, until)
    context = {**_form_context(conn, sel), **figures(conn, sel)}
    names = _names(conn)
    zone = timefmt.get_zone(conn)
    context["rows"] = [
        (
            names.get(r.user_id, ("deleted student", ""))[0],
            timefmt.fmt(r.submitted_at, zone),
            r,
        )
        for r in sorted(
            context["records"],
            key=lambda r: names.get(r.user_id, ("", ""))[0].casefold(),
        )
    ]
    context["institution"] = settings.get(conn, "institution_name")
    return render(request, "report_group.html", context)


def student_id(sid: int) -> int:
    return existing_id(sid)


@router.get("/admin/students/{sid:int}/report")
def student_report(
    request: Request,
    user: AdminUser,
    conn: Db,
    sid: Annotated[int, Depends(student_id)],
) -> Response:
    """The printable student report: details, every attempt, and the latest
    real attempt's areas with weak areas and chapters (§10.4)."""
    student = users.get_by_id(conn, sid)
    if student is None or student.role != "student":
        raise HTTPException(status_code=404)
    zone = timefmt.get_zone(conn)
    every = attempts.of_student(conn, sid)
    latest_real = next(
        (a for a in every if a.kind == "real" and a.status == "submitted"), None
    )
    return render(
        request,
        "report_student.html",
        {
            "student": student,
            "rows": [
                (timefmt.fmt(a.started_at, zone), a, results.percent_text(a))
                for a in every
            ],
            "latest": (
                result_context(conn, latest_real, admin=True) if latest_real else None
            ),
            "institution": settings.get(conn, "institution_name"),
        },
    )


# --- the certificate --------------------------------------------------------------------------------------


def attempt_id(aid: int) -> int:
    return existing_id(aid)


@router.get("/student/results/{aid:int}/certificate")
def certificate(
    request: Request,
    user: StudentUser,
    conn: Db,
    aid: Annotated[int, Depends(attempt_id)],
) -> Response:
    """The student's printable certificate for a passed real exam (§10.4)."""
    try:
        attempt = attempts.get_for_student(conn, aid, user.id)
    except attempts.NotFound:
        raise HTTPException(status_code=404) from None
    if not issuable(attempt):
        raise HTTPException(status_code=404)
    zone = timefmt.get_zone(conn)
    signer = str(settings.get(conn, "certificate_signer_name")).strip()
    institution = str(settings.get(conn, "institution_name")).strip()
    if not signer:
        signer = institution or "miquiz Administration"
    cid = certificate_id(get_secret(request), attempt.id)
    return render(
        request,
        "certificate.html",
        {
            "attempt": attempt,
            "student": user,
            "percent": results.percent_text(attempt),
            "date": timefmt.fmt(attempt.submitted_at, zone)[:10],
            "certificate_id": cid,
            "certificate_qr": qr_data_uri(cid),
            "signer": signer,
            "institution": institution,
            "frame_style": settings.get(conn, "certificate_frame_style"),
        },
    )
