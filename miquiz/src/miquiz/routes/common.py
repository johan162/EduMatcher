"""Helpers the admin routes share."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlencode

from fastapi import HTTPException, Request
from fastapi.responses import RedirectResponse

from miquiz import flash
from miquiz.deps import get_secret
from miquiz.paging import Page


def redirect_with_flash(
    request: Request, to: str, *messages: flash.Message
) -> RedirectResponse:
    """303 to ``to``, carrying ``messages`` for the page that loads there.

    A form post must end in a redirect, or reloading the page would repeat
    the action. The result of the action travels in a short-lived signed
    cookie (see ``flash``); the page that shows it deletes it.
    """
    response = RedirectResponse(to, status_code=303)
    if messages:
        clock = request.app.state.clock
        cookie = flash.sign(get_secret(request), list(messages), clock())
        response.set_cookie(
            flash.COOKIE,
            cookie,
            max_age=int(flash.MAX_AGE.total_seconds()),
            httponly=True,
            samesite="lax",
            secure=request.app.state.config.cookie_secure,
            path="/",
        )
    return response


# --- reading what a form or a query string sent ---------------------------------------------------

MAX_ID = 2**63 - 1  # the largest integer SQLite stores


def parse_id(text: str | None) -> int | None:
    """A positive database id from text, or None for anything else."""
    if text is None:
        return None
    text = text.strip()
    if not text.isascii() or not text.isdigit() or len(text) > 19:
        return None
    value = int(text)
    return value if 0 < value <= MAX_ID else None


def parse_ids(values: list[str] | None) -> list[int]:
    """The valid ids among ``values``, without repeats; junk is ignored."""
    found = (parse_id(v) for v in values or [])
    return list(dict.fromkeys(i for i in found if i is not None))


def parse_page(text: str | None) -> int:
    """A page number; anything unreadable is page 1 (``paginate`` clamps the rest)."""
    if text is None:
        return 1
    try:
        return int(text.strip())
    except ValueError:
        return 1


def existing_id(item_id: int) -> int:
    """Path-parameter guard: an id too big for SQLite cannot exist."""
    if item_id > MAX_ID:
        raise HTTPException(status_code=404)
    return item_id


def clip(text: str | None, limit: int = 200) -> str:
    return (text or "").strip()[:limit]


def plural_word(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


# --- paging links -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class PageLinks:
    label: str  # "51–100 of 120"
    prev: str | None
    next: str | None


def page_links(path: str, params: list[tuple[str, str]], page: Page) -> PageLinks:
    """Previous and next links that keep the filters and sort order."""

    def to(number: int) -> str:
        return path + "?" + urlencode([*params, ("page", str(number))])

    label = f"{page.first_item}–{page.last_item} of {page.total}"
    return PageLinks(
        label,
        to(page.page - 1) if page.has_prev else None,
        to(page.page + 1) if page.has_next else None,
    )


def require_typed_count(actual: int, expected: str, typed: str) -> None:
    """Refuse a delete unless the admin typed the number of people it removes.
    ``actual`` is the server's own count; ``expected`` is only what the form
    showed, so adding ids by hand to the request cannot enlarge a delete."""
    want = str(actual)
    if actual == 0 or typed.strip() != want or expected.strip() != want:
        raise HTTPException(
            status_code=400,
            detail="The number typed does not match the number of students to delete. "
            "Nothing was deleted. Go back and try again.",
        )
