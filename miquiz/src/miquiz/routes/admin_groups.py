"""The group pages (design §5.5).

A group is a named set of students. Deleting a group never deletes the
students in it; deleting *the students of* a group is a separate, typed-count
confirmation, like the bulk delete on the student list.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import Response

from miquiz import groups, students
from miquiz.auth import AdminUser
from miquiz.clock import Clock
from miquiz.db import Connection, transaction
from miquiz.deps import get_clock, get_db, get_secret
from miquiz.flash import Message
from miquiz.routes import assign_panel
from miquiz.routes.common import (
    existing_id,
    parse_ids,
    plural_word,
    redirect_with_flash,
    require_typed_count,
)
from miquiz.templating import render

router = APIRouter()

Db = Annotated[Connection, Depends(get_db)]
Now = Annotated[Clock, Depends(get_clock)]

PICKER_LIMIT = 1000  # students offered in the "add members" list


def group_id(gid: int) -> int:
    return existing_id(gid)


GroupId = Annotated[int, Depends(group_id)]


def _group(conn: Connection, gid: int) -> groups.Group:
    found = groups.get(conn, gid)
    if found is None:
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
        "groups.html",
        {"groups": groups.list_groups(conn), "values": values or {}, "error": error},
        status,
    )


@router.get("/admin/groups")
def group_list(request: Request, user: AdminUser, conn: Db) -> Response:
    return _list_page(request, conn)


@router.post("/admin/groups/new")
def create_group(
    request: Request,
    user: AdminUser,
    conn: Db,
    clock: Now,
    name: Annotated[str, Form()] = "",
    description: Annotated[str, Form()] = "",
) -> Response:
    try:
        with transaction(conn):
            new_id = groups.create(
                conn, name=name, description=description, actor_id=user.id, now=clock()
            )
    except groups.GroupError as exc:
        return _list_page(
            request,
            conn,
            values={"name": name, "description": description},
            error=str(exc),
            status=400,
        )
    created = _group(conn, new_id)
    return redirect_with_flash(
        request,
        f"/admin/groups/{new_id}",
        Message("ok", f"Created the group {created.name}."),
    )


@router.get("/admin/groups/{gid:int}")
def group_page(request: Request, user: AdminUser, conn: Db, gid: GroupId) -> Response:
    group = _group(conn, gid)
    return render(
        request,
        "group.html",
        {
            "group": group,
            "members": groups.members(conn, gid),
            "candidates": groups.candidates(conn, gid, PICKER_LIMIT),
            "picker_limit": PICKER_LIMIT,
            **assign_panel.panels(conn, "group", gid),
        },
    )


@router.post("/admin/groups/{gid:int}/rename")
def rename_group(
    request: Request,
    user: AdminUser,
    conn: Db,
    clock: Now,
    gid: GroupId,
    name: Annotated[str, Form()] = "",
    description: Annotated[str, Form()] = "",
) -> Response:
    _group(conn, gid)
    try:
        with transaction(conn):
            groups.update(
                conn,
                gid,
                name=name,
                description=description,
                actor_id=user.id,
                now=clock(),
            )
    except groups.GroupError as exc:
        return redirect_with_flash(
            request, f"/admin/groups/{gid}", Message("bad", str(exc))
        )
    return redirect_with_flash(
        request, f"/admin/groups/{gid}", Message("ok", "Saved the group.")
    )


@router.post("/admin/groups/{gid:int}/code")
def change_code(
    request: Request,
    user: AdminUser,
    conn: Db,
    clock: Now,
    gid: GroupId,
    mode: Annotated[str, Form()] = "",
    code: Annotated[str, Form()] = "",
) -> Response:
    _group(conn, gid)
    if mode not in ("set", "regenerate", "clear"):
        raise HTTPException(status_code=400, detail="Choose what to do with the code.")
    try:
        with transaction(conn):
            if mode == "set":
                groups.set_reg_code(conn, gid, code, actor_id=user.id, now=clock())
            elif mode == "regenerate":
                groups.regenerate_reg_code(conn, gid, actor_id=user.id, now=clock())
            else:
                groups.set_reg_code(conn, gid, None, actor_id=user.id, now=clock())
    except groups.GroupError as exc:
        return redirect_with_flash(
            request, f"/admin/groups/{gid}", Message("bad", str(exc))
        )
    text = (
        "Removed the registration code."
        if mode == "clear"
        else "Saved the registration code."
    )
    return redirect_with_flash(request, f"/admin/groups/{gid}", Message("ok", text))


@router.post("/admin/groups/{gid:int}/members")
def change_members(
    request: Request,
    user: AdminUser,
    conn: Db,
    clock: Now,
    gid: GroupId,
    action: Annotated[str, Form()] = "",
    ids: Annotated[list[str] | None, Form()] = None,
) -> Response:
    _group(conn, gid)
    if action not in ("add", "remove"):
        raise HTTPException(status_code=400, detail="Choose add or remove.")
    chosen = parse_ids(ids)
    here = f"/admin/groups/{gid}"
    if not chosen:
        return redirect_with_flash(
            request, here, Message("warn", "Select at least one student first.")
        )
    with transaction(conn):
        if action == "add":
            n = groups.add_members(conn, gid, chosen, actor_id=user.id, now=clock())
        else:
            n = groups.remove_members(conn, gid, chosen, actor_id=user.id, now=clock())
    if not n:
        return redirect_with_flash(
            request, here, Message("warn", "No student was changed.")
        )
    verb = "Added" if action == "add" else "Removed"
    where = "to" if action == "add" else "from"
    return redirect_with_flash(
        request,
        here,
        Message(
            "ok", f"{verb} {plural_word(n, 'student', 'students')} {where} the group."
        ),
    )


# --- delete the group ------------------------------------------------------------------------------------------


@router.get("/admin/groups/{gid:int}/delete")
def delete_page(request: Request, user: AdminUser, conn: Db, gid: GroupId) -> Response:
    return render(
        request,
        "group_delete.html",
        {"group": _group(conn, gid), "impact": groups.delete_impact(conn, gid)},
    )


@router.post("/admin/groups/{gid:int}/delete")
def delete_group(
    request: Request,
    user: AdminUser,
    conn: Db,
    clock: Now,
    gid: GroupId,
    confirm: Annotated[str, Form()] = "",
) -> Response:
    group = _group(conn, gid)
    if confirm != "yes":
        raise HTTPException(status_code=400, detail="Confirm the deletion first.")
    try:
        with transaction(conn):
            groups.delete(conn, gid, actor_id=user.id, now=clock())
    except groups.GroupError as exc:
        return redirect_with_flash(
            request, f"/admin/groups/{gid}", Message("bad", str(exc))
        )
    return redirect_with_flash(
        request, "/admin/groups", Message("ok", f"Deleted the group {group.name}.")
    )


# --- delete every student in the group -----------------------------------------------------------------------------


def _students_of(conn: Connection, gid: int) -> list[int]:
    """The group's students. An admin who is somehow a member is never included."""
    return students.only_students(conn, [m.id for m in groups.members(conn, gid)])


@router.get("/admin/groups/{gid:int}/delete-students")
def delete_students_page(
    request: Request, user: AdminUser, conn: Db, gid: GroupId
) -> Response:
    group = _group(conn, gid)
    return render(
        request,
        "group_delete_students.html",
        {
            "group": group,
            "impact": students.delete_impact(conn, _students_of(conn, gid)),
        },
    )


@router.post("/admin/groups/{gid:int}/delete-students")
def delete_students(
    request: Request,
    user: AdminUser,
    conn: Db,
    clock: Now,
    gid: GroupId,
    expected: Annotated[str, Form()] = "",
    typed: Annotated[str, Form()] = "",
) -> Response:
    _group(conn, gid)
    chosen = _students_of(conn, gid)
    require_typed_count(len(chosen), expected, typed)
    with transaction(conn):
        result = students.delete(
            conn, get_secret(request), chosen, actor_id=user.id, now=clock(), bulk=True
        )
    return redirect_with_flash(
        request,
        f"/admin/groups/{gid}",
        Message(
            "ok",
            f"Deleted {plural_word(result.deleted, 'student', 'students')} "
            f"and {plural_word(result.attempts, 'attempt', 'attempts')}.",
        ),
    )
