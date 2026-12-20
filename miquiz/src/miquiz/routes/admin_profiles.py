"""*Admin → Profiles*: the list, the editor with its live pool check, and
archiving (design §6.1, §6.3; workplan MQ8).

The editor posts one form. While the admin edits it, htmx posts the same
form to ``/admin/profiles/check``, which answers with the pool-check
fragment: how many bank questions match, per area and per difficulty, and
what keeps the profile from being saved. Saving runs the same checks again,
so a profile the active bank cannot satisfy is never stored.

The handlers that read the form are ``async`` (the form's field names depend
on the bank's areas, so they are read from ``request.form()``); their
database work runs in the thread pool.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

from miquiz import assignments, profile_form, profile_store, selection
from miquiz.auth import AdminUser
from miquiz.clock import Clock
from miquiz.db import Connection, transaction
from miquiz.deps import get_clock, get_db
from miquiz.flash import Message
from miquiz.profiles import (
    DIFFICULTIES,
    MAX_STATEMENTS,
    MIN_STATEMENTS,
    SOURCES,
    Kind,
    Profile,
)
from miquiz.routes.common import existing_id, redirect_with_flash
from miquiz.templating import render

router = APIRouter()

Db = Annotated[Connection, Depends(get_db)]
Now = Annotated[Clock, Depends(get_clock)]


def profile_id(pid: int) -> int:
    return existing_id(pid)


ProfileId = Annotated[int, Depends(profile_id)]
KindQuery = Annotated[Literal["practice", "real"], Query()]

FEEDBACK = {
    "full": "Full review: marks, key and explanations",
    "per_question": "Points per question, no key",
    "per_area": "Score and areas",
    "pass_fail": "Pass or fail, with areas to work on",
}
FLOORS = {
    "per_question": "Per question (a question never scores below 0)",
    "exam": "Exam total only (a bad question can cost points)",
}
NUMERICAL = {"include": "Include", "exclude": "Leave out", "only": "Only numerical"}
STATEMENTS = {n: str(n) for n in range(MIN_STATEMENTS, MAX_STATEMENTS + 1)}


@router.get("/admin/profiles")
def profile_list(request: Request, user: AdminUser, conn: Db) -> Response:
    return render(
        request,
        "profiles.html",
        {"rows": profile_store.list_rows(conn), "feedback": FEEDBACK},
    )


def _editor(
    request: Request,
    conn: Connection,
    *,
    kind: Kind,
    values: dict[str, Any],
    stored: profile_store.StoredProfile | None,
    errors: list[str],
    check: Profile | None,
    status: int = 200,
) -> Response:
    """The editor page: the form, the pool check and, for a stored profile,
    where it is used and the warnings of design §6.1 and §6.3."""
    extra = tuple(values.get("areas") or ()) + tuple(
        values.get("per_area_counts") or {}
    )
    areas = profile_store.area_choices(conn, tuple(dict.fromkeys(extra)))
    warnings: list[str] = []
    if stored is not None and stored.kind == "real" and not errors:
        warnings += _real_warnings(conn, stored)
    return render(
        request,
        "profile_edit.html",
        {
            "kind": kind,
            "v": values,
            "stored": stored,
            "errors": errors,
            "areas": areas,
            "difficulties": DIFFICULTIES,
            "sources": SOURCES,
            "feedback": FEEDBACK,
            "floors": FLOORS,
            "numerical": NUMERICAL,
            "statements": STATEMENTS,
            "prerequisites": profile_store.all_profiles(
                conn, kind="practice", live_only=True
            ),
            "check": _check_context(conn, check, []),
            "uses": profile_store.uses(conn, stored.id) if stored else [],
            "warnings": warnings,
        },
        status=status,
    )


def _real_warnings(conn: Connection, stored: profile_store.StoredProfile) -> list[str]:
    out: list[str] = []
    prerequisite = stored.profile.prerequisite_practice_profile_id
    practice_id = prerequisite or profile_store.defaults(conn)["practice"]
    practice = profile_store.get(conn, practice_id) if practice_id else None
    view = profile_store.active_bank_view(conn)
    if view is not None:
        text = selection.exhaustion_warning(
            view, stored.profile, practice.profile if practice else None
        )
        if text:
            out.append(text)
    gaps = assignments.prerequisite_gaps(conn, stored.id)
    if gaps:
        out.append(
            f"{gaps} student{' does' if gaps == 1 else 's do'} not get the prerequisite "
            "practice profile, so they cannot meet the practice minimum without "
            "another assignment."
        )
    return out


def _check_context(
    conn: Connection, profile: Profile | None, form_errors: list[str]
) -> dict[str, Any]:
    """What the pool-check fragment shows."""
    if profile is None:
        return {"errors": form_errors, "pool": None, "bank": True, "areas": {}}
    pool = profile_store.pool_check(conn, profile)
    names = dict(profile_store.area_choices(conn))
    return {
        "errors": form_errors,
        "pool": pool,
        "bank": pool is not None,
        "areas": names,
        "needed": profile.effective_count,
    }


@router.get("/admin/profiles/new")
def new_profile(
    request: Request, user: AdminUser, conn: Db, kind: KindQuery
) -> Response:
    return _editor(
        request,
        conn,
        kind=kind,
        values=profile_form.defaults_for(kind),
        stored=None,
        errors=[],
        check=Profile(name="new", kind=kind),
    )


def _area_ids(conn: Connection, form: profile_form.FormLike) -> list[str]:
    offered = [a for a, _ in profile_store.area_choices(conn)]
    named = [str(v) for v in form.getlist("areas")]
    keys = [k[len("count.") :] for k in form.keys() if k.startswith("count.")]
    return list(dict.fromkeys(offered + named + keys))


@router.post("/admin/profiles/new")
async def create_profile(
    request: Request, user: AdminUser, conn: Db, clock: Now, kind: KindQuery
) -> Response:
    form = await request.form()

    def work() -> Response:
        area_ids = _area_ids(conn, form)
        profile, errors = profile_form.parse(form, kind, area_ids)
        if profile is not None:
            try:
                with transaction(conn):
                    pid = profile_store.create(
                        conn, profile, actor_id=user.id, now=clock()
                    )
            except profile_store.ProfileError as exc:
                errors = [str(exc)]
            else:
                return redirect_with_flash(
                    request,
                    f"/admin/profiles/{pid}",
                    Message("ok", f"{profile.name} was created."),
                )
        values = profile_form.raw_values(form, area_ids)
        return _editor(
            request,
            conn,
            kind=kind,
            values=values,
            stored=None,
            errors=errors,
            check=profile,
            status=400,
        )

    return await run_in_threadpool(work)


def _stored(conn: Connection, pid: int) -> profile_store.StoredProfile:
    stored = profile_store.get(conn, pid)
    if stored is None:
        raise HTTPException(status_code=404)
    return stored


@router.get("/admin/profiles/{pid:int}")
def edit_profile(
    request: Request, user: AdminUser, conn: Db, pid: ProfileId
) -> Response:
    stored = _stored(conn, pid)
    return _editor(
        request,
        conn,
        kind=stored.kind,
        values=profile_form.values_of(stored.profile),
        stored=stored,
        errors=[],
        check=stored.profile,
    )


@router.post("/admin/profiles/{pid:int}")
async def save_profile(
    request: Request, user: AdminUser, conn: Db, clock: Now, pid: ProfileId
) -> Response:
    form = await request.form()

    def work() -> Response:
        stored = _stored(conn, pid)
        area_ids = _area_ids(conn, form)
        profile, errors = profile_form.parse(form, stored.kind, area_ids)
        if profile is not None:
            try:
                with transaction(conn):
                    profile_store.update(
                        conn, pid, profile, actor_id=user.id, now=clock()
                    )
            except profile_store.ProfileError as exc:
                errors = [str(exc)]
            else:
                return redirect_with_flash(
                    request,
                    f"/admin/profiles/{pid}",
                    Message("ok", f"{profile.name} was saved."),
                )
        values = profile_form.raw_values(form, area_ids)
        return _editor(
            request,
            conn,
            kind=stored.kind,
            values=values,
            stored=stored,
            errors=errors,
            check=profile,
            status=400,
        )

    return await run_in_threadpool(work)


@router.post("/admin/profiles/check")
async def pool_check(
    request: Request, user: AdminUser, conn: Db, kind: KindQuery
) -> Response:
    """The live pool check: the editor's form in, the fragment out (htmx).

    The name does not change the pool, so a name not typed yet is not
    reported here (saving still requires one)."""
    form = await request.form()

    def work() -> Response:
        named = profile_form.with_default_name(form)
        profile, errors = profile_form.parse(named, kind, _area_ids(conn, form))
        if profile is not None:
            try:
                profile_store.check_prerequisite(conn, profile)
            except profile_store.ProfileError as exc:
                errors = [str(exc)]
        return render(
            request,
            "_pool_check.html",
            {"check": _check_context(conn, profile, errors)},
        )

    return await run_in_threadpool(work)


def _set_archived(
    request: Request,
    conn: Connection,
    user_id: int,
    now: Clock,
    pid: int,
    archive: bool,
) -> Response:
    stored = _stored(conn, pid)
    try:
        with transaction(conn):
            if archive:
                profile_store.archive(conn, pid, actor_id=user_id, now=now())
            else:
                profile_store.unarchive(conn, pid, actor_id=user_id, now=now())
    except profile_store.ProfileError as exc:
        return redirect_with_flash(
            request, f"/admin/profiles/{pid}", Message("bad", str(exc))
        )
    text = f"{stored.name} is archived." if archive else f"{stored.name} is restored."
    return redirect_with_flash(request, f"/admin/profiles/{pid}", Message("ok", text))


@router.post("/admin/profiles/{pid:int}/archive")
def archive_profile(
    request: Request, user: AdminUser, conn: Db, clock: Now, pid: ProfileId
) -> Response:
    return _set_archived(request, conn, user.id, clock, pid, True)


@router.post("/admin/profiles/{pid:int}/unarchive")
def unarchive_profile(
    request: Request, user: AdminUser, conn: Db, clock: Now, pid: ProfileId
) -> Response:
    return _set_archived(request, conn, user.id, clock, pid, False)
