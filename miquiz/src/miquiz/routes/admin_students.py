"""The student pages: list, add, CSV import, detail, bulk actions, delete
(design §5.2, §5.3, §10.1).

Every page is admin-only and every change is a POST with the CSRF token
(both come from the ``AdminUser`` guard). A change that has nothing secret to
show ends in a redirect and a one-time message; a change that makes a
password or a claim code answers with the page that shows it, once, and the
bulk lists come as a one-time download.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, TypedDict
from urllib.parse import urlencode

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
)
from fastapi.responses import HTMLResponse, Response

from miquiz import csvio, groups, profile_store, settings, students, timefmt
from miquiz.auth import AdminUser
from miquiz.clock import Clock
from miquiz.db import Connection, transaction
from miquiz.deps import get_clock, get_db, get_secret
from miquiz.flash import Message
from miquiz.oneshot import OneShotStore
from miquiz.profiles import Kind
from miquiz.repo import users
from miquiz.routes import assign_panel
from miquiz.routes.common import (
    clip,
    existing_id,
    page_links,
    parse_id,
    parse_ids,
    parse_page,
    plural_word,
    redirect_with_flash,
    require_typed_count,
)
from miquiz.templating import render

router = APIRouter()

Db = Annotated[Connection, Depends(get_db)]
Now = Annotated[Clock, Depends(get_clock)]

STATUSES = ("active", "pending", "unclaimed", "disabled")
BULK_ACTIONS = (
    "approve",
    "reject",
    "disable",
    "enable",
    "reset",
    "claim_codes",
    "add_group",
    "remove_group",
    "assign_practice",
    "assign_real",
    "grant",
    "delete",
)
BULK_LABELS = {
    "approve": "Approve",
    "reject": "Reject (deletes the account)",
    "disable": "Disable",
    "enable": "Enable",
    "reset": "Reset password",
    "claim_codes": "New claim codes",
    "add_group": "Add to group",
    "remove_group": "Remove from group",
    "assign_practice": "Assign a practice profile…",
    "assign_real": "Assign a real profile…",
    "grant": "Grant extra attempts…",
    "delete": "Delete…",
}
# Starlette stops reading a form after 1,000 fields. A bulk request names one
# field per student, so the limit is raised to what the 512 KB body cap allows.


class BulkFormLimits(TypedDict, total=False):
    """The shape of FastAPI's ``form_limits`` (only the key used here)."""

    max_fields: int
    max_files: int
    max_part_size: int


BULK_FORM_LIMITS = BulkFormLimits(max_fields=40_000)
PREVIEW_ROWS = 500  # rows of a CSV preview that are listed; the counts cover all
DELIMITER_NAMES = {",": "Comma", ";": "Semicolon", "\t": "Tab"}
_SAFE_BACK = re.compile(r"^\?[A-Za-z0-9_=&%.+~-]{0,500}$")


def student_id(sid: int) -> int:
    return existing_id(sid)


StudentId = Annotated[int, Depends(student_id)]


def _student(conn: Connection, sid: int) -> users.User:
    """The student with this id; an admin's id or a missing one is a 404."""
    found = users.get_by_id(conn, sid)
    if found is None or found.role != "student":
        raise HTTPException(status_code=404)
    return found


def _group_filter(text: str) -> int | None:
    return 0 if text == "none" else parse_id(text)


def _filters(q: str, status: str, group: str) -> students.Filters:
    return students.Filters(
        q=clip(q),
        status=status if status in STATUSES else "",
        group_id=_group_filter(group.strip()),
    )


def _filter_params(filters: students.Filters) -> list[tuple[str, str]]:
    params: list[tuple[str, str]] = []
    if filters.q:
        params.append(("q", filters.q))
    if filters.status:
        params.append(("status", filters.status))
    if filters.group_id is not None:
        params.append(
            ("group", "none" if filters.group_id == 0 else str(filters.group_id))
        )
    return params


def _no_store(response: HTMLResponse) -> HTMLResponse:
    response.headers["Cache-Control"] = "no-store"
    return response


# --- the list ---------------------------------------------------------------------------------------


@router.get("/admin/students")
def student_list(
    request: Request,
    user: AdminUser,
    conn: Db,
    q: str = "",
    status: str = "",
    group: str = "",
    sort: str = "name",
    direction: Annotated[str, Query(alias="dir")] = "",
    page: str = "1",
) -> Response:
    filters = _filters(q, status, group)
    key = sort if sort in students.SORT_KEYS else "name"
    descending = direction == "desc"
    rows, paging = students.list_students(
        conn, filters, sort=key, descending=descending, page=parse_page(page)
    )
    base = _filter_params(filters)
    order = [("sort", key)] + ([("dir", "desc")] if descending else [])
    links = page_links(request.url.path, base + order, paging)

    def sort_href(column: str) -> str:
        flip = column == key and not descending
        params = [*base, ("sort", column), *([("dir", "desc")] if flip else [])]
        return "/admin/students?" + urlencode(params)

    headers = [
        ("name", "Name"),
        ("email", "E-mail"),
        ("status", "Status"),
    ]
    sorts = [
        {
            "label": label,
            "href": sort_href(column),
            "aria": (
                ("descending" if descending else "ascending") if column == key else None
            ),
        }
        for column, label in headers
    ]
    back = "?" + urlencode(
        base + order + ([("page", str(paging.page))] if paging.page > 1 else [])
    )
    return render(
        request,
        "students.html",
        {
            "rows": rows,
            "paging": paging,
            "links": links,
            "sorts": sorts,
            "q": filters.q,
            "status": filters.status,
            "group": "none" if filters.group_id == 0 else (filters.group_id or ""),
            "sort": key,
            "descending": descending,
            "statuses": STATUSES,
            "group_choices": groups.list_groups(conn),
            "filtered": bool(base),
            "bulk_actions": [(a, BULK_LABELS[a]) for a in BULK_ACTIONS],
            "back": back if back != "?" else "",
        },
    )


# --- add one student -----------------------------------------------------------------------------------


def _new_form(
    request: Request,
    conn: Connection,
    *,
    values: dict[str, str] | None = None,
    chosen: set[int] | None = None,
    error: str | None = None,
    status: int = 200,
) -> Response:
    return render(
        request,
        "student_new.html",
        {
            "values": values or {},
            "chosen": chosen or set(),
            "error": error,
            "group_choices": groups.list_groups(conn),
        },
        status,
    )


@router.get("/admin/students/new")
def new_student_form(request: Request, user: AdminUser, conn: Db) -> Response:
    return _new_form(request, conn)


@router.post("/admin/students/new")
def add_student(
    request: Request,
    user: AdminUser,
    conn: Db,
    clock: Now,
    name: Annotated[str, Form()] = "",
    email: Annotated[str, Form()] = "",
    groups_: Annotated[list[str] | None, Form(alias="groups")] = None,
) -> Response:
    wanted = parse_ids(groups_)
    try:
        with transaction(conn):
            result = students.add_student(
                conn,
                get_secret(request),
                name=name,
                email=email,
                group_ids=wanted,
                actor_id=user.id,
                now=clock(),
            )
    except students.StudentError as exc:
        return _new_form(
            request,
            conn,
            values={"name": name, "email": email},
            chosen=set(wanted),
            error=str(exc),
            status=400,
        )
    if result.claim_code is None:
        return redirect_with_flash(
            request,
            f"/admin/students/{result.user_id}",
            Message("ok", f"Added {name.strip()}."),
        )
    return _no_store(
        render(
            request,
            "secret.html",
            {
                "heading": "Student added",
                "who_name": name.strip(),
                "who_email": email.strip().lower(),
                "kind": "claim",
                "secret": result.claim_code,
                "back_href": f"/admin/students/{result.user_id}",
                "back_label": "Go to the student",
            },
        )
    )


# --- the CSV import ---------------------------------------------------------------------------------------


def _upload_page(
    request: Request, error: str | None = None, status: int = 200
) -> Response:
    return render(request, "students_import.html", {"error": error}, status)


@router.get("/admin/students/import")
def import_form(request: Request, user: AdminUser) -> Response:
    return _upload_page(request)


@router.post("/admin/students/import")
def import_preview(
    request: Request,
    user: AdminUser,
    conn: Db,
    clock: Now,
    file: Annotated[UploadFile | None, File()] = None,
) -> Response:
    if file is None or not file.filename:
        return _upload_page(request, "Choose a CSV file first.", 400)
    data = file.file.read(csvio.MAX_BYTES + 1)
    try:
        parsed = csvio.parse_students(data)
    except csvio.CsvError as exc:
        return _upload_page(request, str(exc), 400)
    plan = students.plan_import(conn, parsed)
    previews: OneShotStore = request.app.state.previews
    token = previews.put(user.id, "students.csv", "text/csv", data, clock())
    shown = plan.rows[:PREVIEW_ROWS]
    return render(
        request,
        "import_preview.html",
        {
            "plan": plan,
            "shown": shown,
            "hidden_rows": len(plan.rows) - len(shown),
            "token": token,
            "delimiter": DELIMITER_NAMES.get(parsed.delimiter, parsed.delimiter),
            "importable": plan.new_count + plan.existing_count > 0,
            "kind_labels": {
                "new": "New",
                "existing": "Already exists",
                "invalid": "Invalid",
            },
        },
    )


@router.post("/admin/students/import/confirm")
def import_confirm(
    request: Request,
    user: AdminUser,
    conn: Db,
    clock: Now,
    token: Annotated[str, Form()] = "",
) -> Response:
    previews: OneShotStore = request.app.state.previews
    item = previews.take(clip(token, 200), user.id, clock())
    if item is None:
        return _upload_page(
            request,
            "That preview has expired or was already used. Choose the file again.",
            400,
        )
    try:
        parsed = csvio.parse_students(item.data)
    except csvio.CsvError as exc:  # pragma: no cover - it parsed once already
        return _upload_page(request, str(exc), 400)
    now = clock()
    with transaction(conn):
        result = students.apply_import(
            conn, get_secret(request), parsed, actor_id=user.id, now=now
        )
    download = None
    if result.claim_codes:
        delimiter = str(settings.get(conn, "csv_delimiter"))
        body = csvio.write_csv(
            ["name", "email", "claim_code"],
            [[c.name, c.email, c.code] for c in result.claim_codes],
            delimiter=delimiter,
        )
        download = _offer(request, user.id, "claim-codes.csv", body, now)
    return _no_store(
        render(request, "import_done.html", {"result": result, "download": download})
    )


def _offer(
    request: Request, owner_id: int, filename: str, body: bytes, now: datetime
) -> dict[str, str]:
    store: OneShotStore = request.app.state.oneshot
    token = store.put(owner_id, filename, "text/csv; charset=utf-8", body, now)
    return {"action": f"/admin/download/{token}", "filename": filename}


@router.post("/admin/download/{token}")
def download(request: Request, user: AdminUser, clock: Now, token: str) -> Response:
    """Hand over a one-time file. It is a POST because taking it uses it up: a
    link prefetcher or a reload must never consume it."""
    item = request.app.state.oneshot.take(token[:200], user.id, clock())
    if item is None:
        raise HTTPException(status_code=404)
    return Response(
        item.data,
        media_type=item.content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{item.filename}"',
            "Cache-Control": "no-store",
        },
    )


# --- one student ------------------------------------------------------------------------------------------------


@router.get("/admin/students/{sid:int}")
def student_detail(
    request: Request, user: AdminUser, conn: Db, clock: Now, sid: StudentId
) -> Response:
    detail = students.get_detail(conn, sid, clock())
    if detail is None:
        raise HTTPException(status_code=404)
    return render(
        request,
        "student_detail.html",
        {"d": detail, **assign_panel.student_view(conn, sid)},
    )


@router.post("/admin/students/{sid:int}/disable")
def disable_one(
    request: Request, user: AdminUser, conn: Db, clock: Now, sid: StudentId
) -> Response:
    target = _student(conn, sid)
    with transaction(conn):
        changed = students.disable(conn, [sid], actor_id=user.id, now=clock())
    message = (
        Message("ok", f"{target.name} is disabled and signed out.")
        if changed
        else Message("warn", f"{target.name} is already disabled.")
    )
    return redirect_with_flash(request, f"/admin/students/{sid}", message)


@router.post("/admin/students/{sid:int}/enable")
def enable_one(
    request: Request, user: AdminUser, conn: Db, clock: Now, sid: StudentId
) -> Response:
    target = _student(conn, sid)
    with transaction(conn):
        changed = students.enable(conn, [sid], actor_id=user.id, now=clock())
    message = (
        Message("ok", f"{target.name} is enabled.")
        if changed
        else Message("warn", f"{target.name} is not disabled.")
    )
    return redirect_with_flash(request, f"/admin/students/{sid}", message)


def _after_queue(back: str, sid: int) -> str:
    """The dashboard's approval queue sends ``back=/admin``; anything else
    goes to the student's page."""
    return "/admin" if back == "/admin" else f"/admin/students/{sid}"


@router.post("/admin/students/{sid:int}/approve")
def approve_one(
    request: Request,
    user: AdminUser,
    conn: Db,
    clock: Now,
    sid: StudentId,
    back: Annotated[str, Form(max_length=16)] = "",
) -> Response:
    target = _student(conn, sid)
    with transaction(conn):
        changed = students.approve(conn, [sid], actor_id=user.id, now=clock())
    message = (
        Message("ok", f"{target.name} is approved.")
        if changed
        else Message("warn", f"{target.name} was not waiting for approval.")
    )
    return redirect_with_flash(request, _after_queue(back, sid), message)


@router.post("/admin/students/{sid:int}/reject")
def reject_one(
    request: Request,
    user: AdminUser,
    conn: Db,
    clock: Now,
    sid: StudentId,
    back: Annotated[str, Form(max_length=16)] = "",
) -> Response:
    """Reject a pending registration: the account is deleted (design §5.2)."""
    target = _student(conn, sid)
    with transaction(conn):
        changed = students.reject(
            conn, get_secret(request), [sid], actor_id=user.id, now=clock()
        )
    if not changed:
        message = Message("warn", f"{target.name} was not waiting for approval.")
        return redirect_with_flash(request, _after_queue(back, sid), message)
    message = Message("ok", f"Rejected {target.name}; the account was deleted.")
    return redirect_with_flash(
        request, "/admin" if back == "/admin" else "/admin/students", message
    )


@router.post("/admin/students/{sid:int}/clear-lockout")
def clear_lockout(
    request: Request, user: AdminUser, conn: Db, clock: Now, sid: StudentId
) -> Response:
    target = _student(conn, sid)
    with transaction(conn):
        students.clear_lockout(conn, sid, actor_id=user.id, now=clock())
    return redirect_with_flash(
        request,
        f"/admin/students/{sid}",
        Message("ok", f"Cleared the failed sign-ins for {target.name}."),
    )


@router.post("/admin/students/{sid:int}/reset")
def reset_one(
    request: Request, user: AdminUser, conn: Db, clock: Now, sid: StudentId
) -> Response:
    target = _student(conn, sid)
    prepared = students.prepare_resets(
        conn, [sid]
    )  # slow hashing, outside the write lock
    with transaction(conn):
        done = students.apply_resets(conn, prepared, actor_id=user.id, now=clock())
    if not done:
        return redirect_with_flash(
            request,
            f"/admin/students/{sid}",
            Message(
                "warn",
                f"{target.name} is waiting for approval and has no password to reset.",
            ),
        )
    return _no_store(
        render(
            request,
            "secret.html",
            {
                "heading": "Password reset",
                "who_name": target.name,
                "who_email": target.email,
                "kind": "password",
                "secret": done[0].password,
                "back_href": f"/admin/students/{sid}",
                "back_label": "Back to the student",
            },
        )
    )


@router.post("/admin/students/{sid:int}/claim-code")
def new_claim_code(
    request: Request, user: AdminUser, conn: Db, clock: Now, sid: StudentId
) -> Response:
    target = _student(conn, sid)
    try:
        with transaction(conn):
            code = students.regenerate_claim_code(
                conn, get_secret(request), sid, actor_id=user.id, now=clock()
            )
    except students.StudentError as exc:
        return redirect_with_flash(
            request, f"/admin/students/{sid}", Message("bad", str(exc))
        )
    return _no_store(
        render(
            request,
            "secret.html",
            {
                "heading": "New claim code",
                "who_name": target.name,
                "who_email": target.email,
                "kind": "claim",
                "secret": code,
                "back_href": f"/admin/students/{sid}",
                "back_label": "Back to the student",
            },
        )
    )


# --- delete one ------------------------------------------------------------------------------------------------------


@router.get("/admin/students/{sid:int}/delete")
def delete_page(
    request: Request, user: AdminUser, conn: Db, sid: StudentId
) -> Response:
    target = _student(conn, sid)
    return render(
        request,
        "student_delete.html",
        {"target": target, "impact": students.delete_impact(conn, [sid])},
    )


@router.post("/admin/students/{sid:int}/delete")
def delete_one(
    request: Request,
    user: AdminUser,
    conn: Db,
    clock: Now,
    sid: StudentId,
    confirm: Annotated[str, Form()] = "",
) -> Response:
    _student(conn, sid)
    if confirm != "yes":
        raise HTTPException(status_code=400, detail="Confirm the deletion first.")
    with transaction(conn):
        students.delete(conn, get_secret(request), [sid], actor_id=user.id, now=clock())
    return redirect_with_flash(
        request, "/admin/students", Message("ok", "The student was deleted.")
    )


# --- bulk actions ------------------------------------------------------------------------------------------------------------


def back_path(back: str) -> str:
    """The student list with the filters it was left with; anything odd is dropped."""
    return "/admin/students" + (back if _SAFE_BACK.match(back) else "")


@router.post("/admin/students/bulk", form_limits=BULK_FORM_LIMITS)
def bulk(
    request: Request,
    user: AdminUser,
    conn: Db,
    clock: Now,
    action: Annotated[str, Form()] = "",
    ids: Annotated[list[str] | None, Form()] = None,
    group: Annotated[str, Form()] = "",
    select: Annotated[str, Form()] = "",
    fq: Annotated[str, Form()] = "",
    fstatus: Annotated[str, Form()] = "",
    fgroup: Annotated[str, Form()] = "",
    back: Annotated[str, Form()] = "",
) -> Response:
    here = back_path(back)
    if not action:
        return redirect_with_flash(
            request, here, Message("warn", "Choose an action first.")
        )
    if action not in BULK_ACTIONS:
        raise HTTPException(status_code=400, detail="That action is not known.")
    if select == "all-matching":
        chosen = students.matching_ids(conn, _filters(fq, fstatus, fgroup))
    else:
        chosen = parse_ids(ids)
    if not chosen:
        return redirect_with_flash(
            request, here, Message("warn", "Select at least one student first.")
        )
    now = clock()
    actor = user.id

    if action == "delete":
        return render(
            request,
            "students_delete.html",
            {
                "impact": students.delete_impact(conn, chosen),
                "ids": chosen,
                "back": back,
            },
        )

    if action in ("assign_practice", "assign_real", "grant"):
        kind: Kind | None = (
            "practice"
            if action == "assign_practice"
            else "real" if action == "assign_real" else None
        )
        return render(
            request,
            "students_assign.html",
            {
                "action": action,
                "kind": kind,
                "ids": students.only_students(conn, chosen),
                "back": back,
                "profiles": profile_store.all_profiles(conn, kind=kind, live_only=True),
                "zone": str(timefmt.get_zone(conn)),
            },
        )

    if action == "reset":
        prepared = students.prepare_resets(
            conn, chosen
        )  # hashing outside the write lock
        with transaction(conn):
            done = students.apply_resets(conn, prepared, actor_id=actor, now=now)
        if not done:
            return redirect_with_flash(
                request,
                here,
                Message(
                    "warn",
                    "No password was reset: students waiting for approval have none.",
                ),
            )
        body = csvio.write_csv(
            ["name", "email", "temporary_password"],
            [[i.name, i.email, i.password] for i in done],
            delimiter=str(settings.get(conn, "csv_delimiter")),
        )
        offer = _offer(request, actor, "temporary-passwords.csv", body, now)
        return _no_store(
            render(
                request, "students_reset.html", {"count": len(done), "download": offer}
            )
        )

    if action == "claim_codes":
        with transaction(conn):
            issued = students.regenerate_claim_codes(
                conn, get_secret(request), chosen, actor_id=actor, now=now
            )
        if not issued:
            return redirect_with_flash(
                request,
                here,
                Message(
                    "warn",
                    "No claim code was made: only unclaimed students need one.",
                ),
            )
        body = csvio.write_csv(
            ["name", "email", "claim_code"],
            [[i.name, i.email, i.code] for i in issued],
            delimiter=str(settings.get(conn, "csv_delimiter")),
        )
        offer = _offer(request, actor, "claim-codes.csv", body, now)
        return _no_store(
            render(
                request,
                "students_claim_codes.html",
                {"count": len(issued), "download": offer},
            )
        )

    if action == "reject":
        with transaction(conn):
            n = students.reject(
                conn, get_secret(request), chosen, actor_id=actor, now=now
            )
        if not n:
            return redirect_with_flash(
                request,
                here,
                Message(
                    "warn", "None of the selected students was waiting for approval."
                ),
            )
        return redirect_with_flash(
            request,
            here,
            Message(
                "ok",
                f"Rejected {plural_word(n, 'student', 'students')}; their accounts were deleted.",
            ),
        )

    if action in ("add_group", "remove_group"):
        return _bulk_group(request, conn, action, chosen, group, here, actor, now)

    with transaction(conn):
        if action == "approve":
            changed = students.approve(conn, chosen, actor_id=actor, now=now)
            done_text, none_text = (
                "Approved",
                "None of the selected students was waiting for approval.",
            )
        elif action == "disable":
            changed = students.disable(conn, chosen, actor_id=actor, now=now)
            done_text, none_text = (
                "Disabled",
                "None of the selected students could be disabled.",
            )
        else:
            changed = students.enable(conn, chosen, actor_id=actor, now=now)
            done_text, none_text = (
                "Enabled",
                "None of the selected students was disabled.",
            )
    if not changed:
        return redirect_with_flash(request, here, Message("warn", none_text))
    suffix = " and signed them out" if action == "disable" else ""
    return redirect_with_flash(
        request,
        here,
        Message(
            "ok", f"{done_text} {plural_word(changed, 'student', 'students')}{suffix}."
        ),
    )


def _bulk_group(
    request: Request,
    conn: Connection,
    action: str,
    chosen: list[int],
    group_text: str,
    here: str,
    actor: int,
    now: datetime,
) -> Response:
    group_id = parse_id(group_text)
    if group_id is None:
        return redirect_with_flash(
            request, here, Message("bad", "Choose a group first.")
        )
    target = groups.get(conn, group_id)
    if target is None:
        return redirect_with_flash(
            request, here, Message("bad", "That group does not exist.")
        )
    only = students.only_students(conn, chosen)
    with transaction(conn):
        if action == "add_group":
            n = groups.add_members(conn, group_id, only, actor_id=actor, now=now)
            text = f"Added {plural_word(n, 'student', 'students')} to {target.name}."
        else:
            n = groups.remove_members(conn, group_id, only, actor_id=actor, now=now)
            text = (
                f"Removed {plural_word(n, 'student', 'students')} from {target.name}."
            )
    if not n:
        return redirect_with_flash(
            request, here, Message("warn", "No student was changed.")
        )
    return redirect_with_flash(request, here, Message("ok", text))


@router.post("/admin/students/bulk/delete", form_limits=BULK_FORM_LIMITS)
def bulk_delete(
    request: Request,
    user: AdminUser,
    conn: Db,
    clock: Now,
    ids: Annotated[list[str] | None, Form()] = None,
    expected: Annotated[str, Form()] = "",
    typed: Annotated[str, Form()] = "",
    back: Annotated[str, Form()] = "",
) -> Response:
    chosen = parse_ids(ids)
    require_typed_count(students.delete_impact(conn, chosen).students, expected, typed)
    with transaction(conn):
        result = students.delete(
            conn, get_secret(request), chosen, actor_id=user.id, now=clock(), bulk=True
        )
    return redirect_with_flash(
        request,
        back_path(back),
        Message(
            "ok",
            f"Deleted {plural_word(result.deleted, 'student', 'students')} "
            f"and {plural_word(result.attempts, 'attempt', 'attempts')}.",
        ),
    )
