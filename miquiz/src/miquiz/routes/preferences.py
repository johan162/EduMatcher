"""Display preferences: theme and text size (design §13, D35).

The Display menu posts here. htmx sends the change as soon as a radio is
picked and needs no body back; without JavaScript the menu's *Apply* button
posts the same form and gets a redirect back to the page it came from.

A display preference is personal and changes nothing for anyone else, so it
writes no audit row.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse, Response

from miquiz.auth import CurrentUser
from miquiz.db import Connection, transaction
from miquiz.deps import get_db
from miquiz.repo import users
from miquiz.routes.auth import safe_next

router = APIRouter()

MAX_VALUE = (
    16  # the longest valid value is "XXXL"/"system"; refuse anything bigger early
)


@router.post("/preferences")
def save_preferences(
    request: Request,
    user: CurrentUser,
    conn: Annotated[Connection, Depends(get_db)],
    theme: Annotated[str, Form(max_length=MAX_VALUE)] = "",
    font_size: Annotated[str, Form(max_length=MAX_VALUE)] = "",
    next: Annotated[str, Form(max_length=2048)] = "",
) -> Response:
    if not theme and not font_size:
        raise HTTPException(status_code=400, detail="Choose a theme or a text size.")
    try:
        with transaction(conn):
            users.set_preferences(
                conn, user.id, theme=theme or None, font_size=font_size or None
            )
    except ValueError:
        raise HTTPException(
            status_code=400, detail="Unknown theme or text size."
        ) from None
    if request.headers.get("hx-request") == "true":
        return Response(status_code=204)
    return RedirectResponse(safe_next(next), status_code=303)
