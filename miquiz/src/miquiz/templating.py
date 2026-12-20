"""Jinja2 templates, page rendering and error pages.

The CSP allows inline scripts only by hash (design §5.4). The hashes are
computed from the same template source that pages include, at app start, so
the policy cannot drift from the scripts.
"""

from __future__ import annotations

import base64
import hashlib
from http import HTTPStatus
from importlib import resources
from pathlib import Path
from typing import Any, cast

from fastapi import Request
from fastapi.responses import HTMLResponse
from starlette.templating import Jinja2Templates

from miquiz import __version__, flash, nixie, settings
from miquiz.db import connect
from miquiz.deps import get_config, get_secret
from miquiz.navigation import links_for
from miquiz.repo.users import FONT_SIZES

TEMPLATES_DIR = Path(str(resources.files("miquiz") / "templates"))
STATIC_DIR = Path(str(resources.files("miquiz") / "static"))
# Templates included verbatim inside <script>...</script> by base.html.
INLINE_SCRIPTS = ("_theme.js",)

THEME_CHOICES = (("system", "System"), ("light", "Light"), ("dark", "Dark"))

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

STATUS_LABELS = {
    "active": "Active",
    "pending": "Pending approval",
    "unclaimed": "Unclaimed",
    "disabled": "Disabled",
}
STATUS_BADGES = {
    "active": "badge-ok",
    "pending": "badge-warn",
    "unclaimed": "badge-info",
    "disabled": "badge-bad",
}


def plural(count: int, one: str, many: str) -> str:
    """``1 student``, ``3 students``: the number and the right noun."""
    return f"{count} {one if count == 1 else many}"


def detail_text(detail: object) -> str:
    """An audit row's details as ``key: value, key: value``."""
    if isinstance(detail, dict):
        pairs = cast("dict[str, object]", detail)
        return ", ".join(f"{key}: {value}" for key, value in pairs.items())
    return "" if detail is None else str(detail)


def status_label(value: object) -> str:
    return STATUS_LABELS.get(str(value), str(value))


def status_badge(value: object) -> str:
    return STATUS_BADGES.get(str(value), "")


_filters: dict[str, Any] = templates.env.filters  # Jinja's own typing is too narrow
_filters.update(
    plural=plural,
    status_label=status_label,
    status_badge=status_badge,
    detail_text=detail_text,
)
_globals: dict[str, Any] = templates.env.globals
_globals.update(nixie_display=nixie.display, nixie_sprite=nixie.sprite)


def inline_script_hashes() -> tuple[str, ...]:
    """Base64 SHA-256 of each inline script exactly as it is rendered."""
    out: list[str] = []
    for name in INLINE_SCRIPTS:
        body = templates.env.get_template(name).render()
        out.append(base64.b64encode(hashlib.sha256(body.encode()).digest()).decode())
    return tuple(out)


def privacy_link(request: Request) -> bool:
    """Whether the footer links to /privacy: a privacy notice is set (D34).

    Read once and kept on the app, so a page does not open a second database
    connection for its footer; the settings page clears it when it saves.
    """
    state = request.app.state
    cached = getattr(state, "privacy_notice_set", None)
    if cached is None:
        try:
            conn = connect(get_config(request).db_path)
            try:
                cached = bool(str(settings.get(conn, "privacy_notice")).strip())
            finally:
                conn.close()
        except Exception:  # an error page must still render
            return False
        state.privacy_notice_set = cached
    return bool(cached)


def _shell_context(request: Request | None) -> dict[str, Any]:
    """What base.html needs on every page: who is signed in, the header
    navigation, and the Display menu's choices."""
    user = getattr(request.state, "user", None) if request else None
    csrf = getattr(request.state, "csrf", None) if request else None
    path = request.url.path if request else "/"
    nav = (
        links_for(list(request.app.routes), user.role, path)
        if request is not None and user is not None
        else []
    )
    return {
        "app_version": __version__,
        "user": user,
        "csrf_token": csrf,
        "nav": nav,
        "current_path": path,
        "theme_choices": THEME_CHOICES,
        "font_sizes": FONT_SIZES,
        "messages": [],
        "privacy_link": privacy_link(request) if request is not None else False,
    }


def render(
    request: Request,
    name: str,
    context: dict[str, Any] | None = None,
    status: int = 200,
) -> HTMLResponse:
    """Render ``name`` inside the page shell for the signed-in user, if any."""
    ctx = _shell_context(request)
    messages = _pending_flash(request)
    ctx["messages"] = [{"kind": m.kind, "text": m.text} for m in messages]
    ctx.update(context or {})
    response = templates.TemplateResponse(request, name, ctx, status_code=status)
    if flash.COOKIE in request.cookies:
        # Shown now, or forged and useless: either way it is not kept.
        response.delete_cookie(flash.COOKIE, path="/")
    return response


def _pending_flash(request: Request) -> list[flash.Message]:
    cookie = request.cookies.get(flash.COOKIE)
    if not cookie:
        return []
    return flash.read(get_secret(request), cookie, request.app.state.clock())


# --- error pages -----------------------------------------------------------------------

ERROR_TEXT: dict[int, tuple[str, str]] = {
    400: (
        "Request not valid",
        "The form could not be processed. Go back, check what you entered and try again.",
    ),
    401: ("Sign in required", "You are not signed in, or your session has ended."),
    403: ("Not allowed", "You do not have access to this page."),
    404: ("Page not found", "There is nothing at this address."),
    405: ("Method not allowed", "This address does not accept that kind of request."),
    413: ("Request too large", "The request was larger than this server accepts."),
    429: ("Too many requests", "Wait a little and try again."),
    500: (
        "Something went wrong",
        "The server hit an unexpected problem. Nothing you did caused it. "
        "Try again, and tell your teacher if it keeps happening.",
    ),
}
# Our own code writes the detail of these; for every other status (404 and 405
# come from the framework, 500 from an unexpected error) only the fixed text
# above is shown, so nothing internal and nothing from the request is echoed.
TRUSTED_DETAIL = frozenset({400, 401, 403, 413})


def render_error_html(
    status: int, detail: str | None = None, *, request: Request | None = None
) -> str:
    """The error page as HTML, with the signed-in header when ``request`` has a
    user. ``detail`` replaces the standard message for 400, 401, 403 and 413."""
    title, message = ERROR_TEXT.get(status) or (
        HTTPStatus(status).phrase if status in HTTPStatus else "Error",
        "The request could not be completed.",
    )
    if detail and status in TRUSTED_DETAIL:
        message = detail
    ctx = _shell_context(request)
    ctx.update(
        {"status": status, "title": title, "message": message, "sign_in": status == 401}
    )
    return templates.env.get_template("error.html").render(ctx)
