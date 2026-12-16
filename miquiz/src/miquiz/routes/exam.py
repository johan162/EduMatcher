"""The student side: dashboard, starting, taking and submitting an exam, the
result pages and *My results* (design §6.4–§6.6, §8; workplan MQ9, MQ10).

The exam works without JavaScript: every button on the question page is a
submit button of one form, so moving on always saves first. With JavaScript,
htmx also saves each change at once (``hx-trigger="change"``) and answers
with the save state; ``exam.js`` runs the timer and the keyboard shortcuts.

Leak control (§6.5): exam pages show only titles, scenarios, conventions
and statement texts. No correct flag, explanation, note or question id is
ever put into an exam page.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from markupsafe import Markup

from miquiz import attempts, eligibility, results, settings, timefmt
from miquiz.attempts import Attempt, Item
from miquiz.auth import StudentUser
from miquiz.clock import Clock
from miquiz.db import Connection
from miquiz.deps import get_clock, get_db
from miquiz.flash import Message
from miquiz.profiles import Kind
from miquiz.render import render_inline, render_markdown
from miquiz.routes.common import existing_id, redirect_with_flash
from miquiz.templating import render

router = APIRouter()

Db = Annotated[Connection, Depends(get_db)]
Now = Annotated[Clock, Depends(get_clock)]

FEEDBACK_NAMES = {
    "full": "Full review",
    "per_question": "Points per question",
    "per_area": "Score and areas",
    "pass_fail": "Pass or fail",
}


def attempt_id(aid: int) -> int:
    return existing_id(aid)


AttemptId = Annotated[int, Depends(attempt_id)]


def _kind(text: str) -> Kind:
    if text in ("practice", "real"):
        return text  # type: ignore[return-value]
    raise HTTPException(status_code=404)


def minutes_text(seconds: int) -> str:
    minutes = max(0, seconds) // 60
    return f"{minutes} minute{'s' if minutes != 1 else ''}"


def reason_text(
    block: eligibility.Block, a: attempts.Assessment, zone: ZoneInfo
) -> str:
    """One sentence per blocked row of §6.4, as the dashboard shows it."""
    r = eligibility.Reason
    match block.reason:
        case r.ACCOUNT_INACTIVE:
            return "Your account is not active."
        case r.PASSWORD_CHANGE_PENDING:
            return "Change your password first."
        case r.NO_PROFILE:
            return "No exam is assigned to you yet."
        case r.BANK_UNSATISFIED:
            return "This exam cannot be drawn from the current question bank. Tell your teacher."
        case r.OPEN_ATTEMPT:
            what = "practice exam" if block.attempt_kind == "practice" else "real exam"
            return f"You have a {what} in progress; finish it first."
        case r.LIMIT_REACHED:
            return f"{block.count} of {block.limit} attempts used."
        case r.ALREADY_PASSED:
            return "You have passed this exam."
        case r.COOLDOWN:
            return f"Next attempt possible from {timefmt.fmt(block.until, zone)}."
        case r.WINDOW_NOT_OPEN:
            return f"The exam opens {timefmt.fmt(block.until, zone)}."
        case r.WINDOW_CLOSED:
            return "The exam window has closed."
        case r.PRACTICE_MINIMUM:
            name = a.progress.profile_name if a.progress else "the practice exam"
            n = block.remaining or 0
            return f"Complete {n} more practice exam{'s' if n != 1 else ''} first ({name})."
        case r.PRACTICE_PASS_REQUIRED:
            return "Pass a practice exam first."
    return "You cannot start this exam now."  # pragma: no cover - the enum is closed


def _card(a: attempts.Assessment, zone: ZoneInfo, now: datetime) -> dict[str, Any]:
    reasons: list[str] = []
    if isinstance(a.decision, eligibility.Blocked):
        reasons = [reason_text(b, a, zone) for b in a.decision.blocks]
    window = None
    if a.window is not None:
        window = f"{timefmt.fmt(a.window.opens_at, zone)} to {timefmt.fmt(a.window.closes_at, zone)}"
    mine = a.open_attempt if a.open_attempt and a.open_attempt.kind == a.kind else None
    return {
        "a": a,
        "p": a.stored.profile if a.stored else None,
        "reasons": reasons,
        "window": window,
        "resume": mine,
        "offer_switch": isinstance(a.decision, eligibility.Blocked)
        and a.decision.submit_practice_and_start,
    }


@router.get("/student")
def dashboard(request: Request, user: StudentUser, conn: Db, clock: Now) -> Response:
    now = clock()
    current = attempts.open_attempt(conn, user.id)
    if current is not None:
        attempts.expire_if_due(conn, current.id, now)
    zone = timefmt.get_zone(conn)
    kinds: tuple[Kind, ...] = ("practice", "real")
    cards = [_card(attempts.assess(conn, user.id, k, now), zone, now) for k in kinds]
    recent = attempts.of_student(conn, user.id)[:5]
    return render(
        request,
        "student_home.html",
        {"cards": cards, "recent": [_history_row(a, zone) for a in recent]},
    )


# --- start ------------------------------------------------------------------------------------------


def _first_question(aid: int) -> RedirectResponse:
    return RedirectResponse(f"/student/attempt/{aid}", status_code=303)


@router.get("/student/start/{kind}")
def confirm_start(
    request: Request, user: StudentUser, conn: Db, clock: Now, kind: str
) -> Response:
    """The confirmation page before an exam (§6.4). For a real exam it says
    that the attempt counts, and how long it will really have (D29)."""
    k = _kind(kind)
    now = clock()
    a = attempts.assess(conn, user.id, k, now)
    zone = timefmt.get_zone(conn)
    shortened = None
    p = a.stored.profile if a.stored else None
    if (
        p is not None
        and a.deadline_if_started is not None
        and a.window is not None
        and a.window.closes_at == a.deadline_if_started
        and (
            p.time_limit_minutes is None
            or a.deadline_if_started < now + timedelta(minutes=p.time_limit_minutes)
        )
    ):
        left = int((a.deadline_if_started - now).total_seconds())
        full = f", not {p.time_limit_minutes} minutes" if p.time_limit_minutes else ""
        shortened = (
            f"The window closes at {timefmt.fmt(a.window.closes_at, zone)}: "
            f"you will have {minutes_text(left)}{full}."
        )
    return render(
        request,
        "exam_start.html",
        {"card": _card(a, zone, now), "kind": k, "shortened": shortened},
    )


@router.post("/student/start/{kind}")
def start(
    request: Request, user: StudentUser, conn: Db, clock: Now, kind: str
) -> Response:
    k = _kind(kind)
    try:
        aid = attempts.start(conn, user.id, k, clock())
    except attempts.NotEligible:
        return redirect_with_flash(
            request,
            "/student",
            Message("warn", "The exam could not be started; see why below."),
        )
    return _first_question(aid)


@router.post("/student/start/real/after-practice")
def submit_practice_and_start(
    request: Request, user: StudentUser, conn: Db, clock: Now
) -> Response:
    try:
        aid = attempts.submit_practice_and_start(conn, user.id, clock())
    except attempts.NotEligible:
        return redirect_with_flash(
            request,
            "/student",
            Message(
                "warn",
                "The real exam could not be started; your practice exam is still open.",
            ),
        )
    return _first_question(aid)


# --- taking --------------------------------------------------------------------------------------------


def _open(
    conn: Connection, aid: int, user_id: int, now: datetime
) -> Attempt | Response:
    """The attempt if it is still open; otherwise a redirect to its result."""
    try:
        attempts.get_for_student(conn, aid, user_id)
    except attempts.NotFound:
        raise HTTPException(status_code=404) from None
    attempts.expire_if_due(conn, aid, now)
    attempt = attempts.get_for_student(conn, aid, user_id)
    if attempt.status != "in_progress":
        return RedirectResponse(f"/student/results/{aid}", status_code=303)
    return attempt


@router.get("/student/attempt/{aid:int}")
def resume(
    request: Request, user: StudentUser, conn: Db, clock: Now, aid: AttemptId
) -> Response:
    """Resume at the first unanswered question (§6.5)."""
    found = _open(conn, aid, user.id, clock())
    if isinstance(found, Response):
        return found
    found_items = attempts.items(conn, aid)
    first = next((i.pos for i in found_items if not i.answered), found_items[0].pos)
    return RedirectResponse(f"/student/attempt/{aid}/q/{first}", status_code=303)


def _exam_context(attempt: Attempt, found: list[Item], now: datetime) -> dict[str, Any]:
    return {
        "attempt": attempt,
        "items": found,
        "remaining": attempt.remaining_seconds(now),
        "answered": sum(1 for i in found if i.answered),
    }


@router.get("/student/attempt/{aid:int}/q/{pos:int}")
def question(
    request: Request, user: StudentUser, conn: Db, clock: Now, aid: AttemptId, pos: int
) -> Response:
    now = clock()
    found = _open(conn, aid, user.id, now)
    if isinstance(found, Response):
        return found
    all_items = attempts.items(conn, aid)
    item = next((i for i in all_items if i.pos == pos), None)
    if item is None:
        raise HTTPException(status_code=404)
    view = {
        "item": item,
        "title": render_inline(item.title),
        "scenario": render_markdown(item.scenario) if item.scenario else None,
        "conventions": render_markdown(item.conventions) if item.conventions else None,
        "statements": [
            (s.letter, render_inline(s.text), item.marked(k))
            for k, s in enumerate(item.statements)
        ],
    }
    return render(
        request, "exam_question.html", {**_exam_context(found, all_items, now), **view}
    )


def _mask(letters: list[str]) -> int:
    mask = 0
    for letter in letters:
        if len(letter) == 1 and letter in attempts.LETTERS:
            mask |= 1 << attempts.LETTERS.index(letter)
    return mask


@router.post("/student/attempt/{aid:int}/q/{pos:int}")
def save(
    request: Request,
    user: StudentUser,
    conn: Db,
    clock: Now,
    aid: AttemptId,
    pos: int,
    s: Annotated[list[str] | None, Form()] = None,
    flag: Annotated[str, Form(max_length=8)] = "",
    go: Annotated[str, Form(max_length=12)] = "",
) -> Response:
    """Autosave (htmx: answers with the save state) or save-and-move (form)."""
    htmx = request.headers.get("hx-request") == "true"
    now = clock()
    try:
        saved = attempts.save_answer(
            conn,
            aid,
            user.id,
            pos,
            selected=_mask(s or []),
            flagged=flag == "on",
            now=now,
        )
    except attempts.NotFound:
        raise HTTPException(status_code=404) from None
    except attempts.Closed as exc:
        target = f"/student/results/{aid}"
        if htmx:
            return Response(status_code=204, headers={"HX-Redirect": target})
        return redirect_with_flash(request, target, Message("info", str(exc)))
    except attempts.AttemptError:
        raise HTTPException(status_code=400) from None
    if htmx:
        return render(
            request,
            "_save_state.html",
            {"saved": saved, "remaining": saved.remaining_seconds},
        )
    total = saved.total
    if go == "review":
        target = f"/student/attempt/{aid}/review"
    elif go == "prev":
        target = f"/student/attempt/{aid}/q/{max(1, pos - 1)}"
    elif go == "next":
        target = f"/student/attempt/{aid}/q/{min(total, pos + 1)}"
    elif go.isdigit() and 1 <= int(go) <= total:
        target = f"/student/attempt/{aid}/q/{int(go)}"
    else:
        target = f"/student/attempt/{aid}/q/{pos}"
    return RedirectResponse(target, status_code=303)


@router.get("/student/attempt/{aid:int}/review")
def review(
    request: Request, user: StudentUser, conn: Db, clock: Now, aid: AttemptId
) -> Response:
    now = clock()
    found = _open(conn, aid, user.id, now)
    if isinstance(found, Response):
        return found
    all_items = attempts.items(conn, aid)
    return render(
        request,
        "exam_review.html",
        {
            **_exam_context(found, all_items, now),
            "unanswered": [i.pos for i in all_items if not i.answered],
            "flagged": [i.pos for i in all_items if i.flagged],
        },
    )


@router.post("/student/attempt/{aid:int}/submit")
def submit(
    request: Request, user: StudentUser, conn: Db, clock: Now, aid: AttemptId
) -> Response:
    try:
        attempts.submit(conn, aid, user.id, clock())
    except attempts.NotFound:
        raise HTTPException(status_code=404) from None
    return RedirectResponse(f"/student/results/{aid}", status_code=303)


# --- results (MQ10) ------------------------------------------------------------------------------------


def _history_row(a: Attempt, zone: ZoneInfo) -> dict[str, Any]:
    shows_score = a.status == "submitted" and a.feedback_level not in (
        None,
        "pass_fail",
    )
    return {
        "a": a,
        "when": timefmt.fmt(a.started_at, zone),
        "percent": results.percent_text(a) if shows_score else None,
        "used": minutes_text(a.used_seconds) if a.used_seconds is not None else "–",
    }


@router.get("/student/results")
def my_results(request: Request, user: StudentUser, conn: Db, clock: Now) -> Response:
    zone = timefmt.get_zone(conn)
    current = attempts.open_attempt(conn, user.id)
    if current is not None:
        attempts.expire_if_due(conn, current.id, clock())
    rows = [_history_row(a, zone) for a in attempts.of_student(conn, user.id)]
    return render(request, "my_results.html", {"rows": rows, "zone": str(zone)})


@router.get("/student/results/{aid:int}")
def result(
    request: Request, user: StudentUser, conn: Db, clock: Now, aid: AttemptId
) -> Response:
    now = clock()
    try:
        attempts.get_for_student(conn, aid, user.id)
    except attempts.NotFound:
        raise HTTPException(status_code=404) from None
    attempts.expire_if_due(conn, aid, now)
    attempt = attempts.get_for_student(conn, aid, user.id)
    if attempt.status == "in_progress":
        return RedirectResponse(f"/student/attempt/{aid}", status_code=303)
    context = result_context(conn, attempt, admin=False)
    return render(request, "result.html", context)


def result_context(
    conn: Connection, attempt: Attempt, *, admin: bool
) -> dict[str, Any]:
    """Everything the result page shows, cut to the stored level (§8). The
    admin review passes ``admin=True`` and sees everything."""
    level = "full" if admin else (attempt.feedback_level or "pass_fail")
    template = str(settings.get(conn, "book_link_template"))
    zone = timefmt.get_zone(conn)
    shown: list[dict[str, Any]] = []
    if level in ("full", "per_question"):
        for item in attempts.items(conn, attempt.id):
            # A statement this attempt left out has no letter: quote its text.
            letters = item.letters | {
                sid: Markup("“{}”").format(render_inline(text))
                for sid, text in item.omitted
            }
            shown.append(
                {
                    "item": item,
                    "title": render_inline(item.title),
                    "scenario": (
                        render_markdown(item.scenario, letters)
                        if item.scenario
                        else None
                    ),
                    "conventions": (
                        render_markdown(item.conventions) if item.conventions else None
                    ),
                    "statements": (
                        [
                            (
                                s.letter,
                                render_inline(s.text, letters),
                                item.marked(k),
                                s.correct,
                                (
                                    render_markdown(s.explanation, letters)
                                    if s.explanation
                                    else None
                                ),
                            )
                            for k, s in enumerate(item.statements)
                        ]
                        if level == "full"
                        else []
                    ),
                    "note": (
                        render_markdown(item.note, letters)
                        if level == "full" and item.note
                        else None
                    ),
                    "chapters": (
                        results.chapters(list(item.book_refs), template)
                        if level == "full"
                        else []
                    ),
                }
            )
    areas = attempt.areas
    weak = [
        {
            "name": x["name"],
            "chapters": results.chapters(list(x.get("chapters", [])), template),
        }
        for x in areas
        if x.get("weak")
    ]
    area_rows = [
        {
            "name": x["name"],
            "percent": results.display_percent_or_dash(int(x["earned"]), int(x["max"])),
            "weak": bool(x.get("weak")),
        }
        for x in areas
    ]
    try:
        pass_percent: int | None = attempt.profile.pass_percent
    except ValueError:  # a damaged copy must not hide the result itself
        pass_percent = None
    return {
        "attempt": attempt,
        "pass_percent": pass_percent,
        "level": level,
        "level_name": FEEDBACK_NAMES.get(level, level),
        "admin": admin,
        "percent": results.percent_text(attempt),
        "areas": area_rows if level != "pass_fail" else [],
        "weak": weak if (level != "pass_fail" or attempt.passed is False) else [],
        "questions": shown,
        "comparison": None if admin else results.comparison(conn, attempt),
        "submitted": timefmt.fmt(attempt.submitted_at, zone),
        "used": (
            minutes_text(attempt.used_seconds)
            if attempt.used_seconds is not None
            else "–"
        ),
        "certificate": attempt.kind == "real"
        and attempt.status == "submitted"
        and bool(attempt.passed),
    }
