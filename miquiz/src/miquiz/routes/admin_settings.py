"""*Admin → Settings* (design §11; workplan MQ7).

One form for every setting an admin may change. Every value is checked
first, and nothing is stored unless all of them are valid; a refused form
comes back with every problem listed and what was typed kept. Saving writes
every key, so saving once also confirms the time zone (the dashboard alert
goes away), and writes one audit row naming the keys that changed.
"""

from __future__ import annotations

import zoneinfo
from functools import cache
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import Response

from miquiz import (
    groups,
    linkcheck,
    profile_store,
    registration,
    results,
    settings,
    timefmt,
)
from miquiz.auth import AdminUser
from miquiz.clock import Clock
from miquiz.db import Connection, transaction
from miquiz.deps import get_clock, get_db
from miquiz.flash import Message
from miquiz.routes.common import redirect_with_flash
from miquiz.templating import render

router = APIRouter()

Db = Annotated[Connection, Depends(get_db)]
Now = Annotated[Clock, Depends(get_clock)]

MAX_IDLE_HOURS = 168
MAX_SESSION_DAYS = 90
MAX_INSTITUTION = 200
MAX_SIGNER = 200
MAX_PRIVACY = 10_000
DELIMITERS = {",": "Comma ( , )", ";": "Semicolon ( ; )"}
FIGURE_STYLES = {"standard": "Standard", "nixie": "Nixie tubes"}
CERTIFICATE_FRAME_STYLES = {
    "modern": "Modern straight frame",
    "old_fashioned": "Old fashioned curly frame",
}
SWITCHES = (
    "registration_enabled",
    "require_reg_code",
    "require_approval",
    "require_claim_code",
)


@cache
def time_zones() -> tuple[str, ...]:
    """Every IANA zone name tzdata knows, sorted, for the field's suggestions."""
    return tuple(sorted(zoneinfo.available_timezones()))


def _current(conn: Connection) -> dict[str, Any]:
    values = {key: settings.get(conn, key) for key in settings.DEFAULTS}
    values["email_allow_list"] = "\n".join(values["email_allow_list"])
    return values


def _page(
    request: Request,
    conn: Connection,
    values: dict[str, Any],
    errors: list[str],
    status: int = 200,
) -> Response:
    return render(
        request,
        "settings.html",
        {
            "v": values,
            "errors": errors,
            "groups": groups.list_groups(conn),
            "practice_profiles": profile_store.all_profiles(
                conn, kind="practice", live_only=True
            ),
            "real_profiles": profile_store.all_profiles(
                conn, kind="real", live_only=True
            ),
            "zones": time_zones(),
            "delimiters": DELIMITERS,
            "figure_styles": FIGURE_STYLES,
            "certificate_frame_styles": CERTIFICATE_FRAME_STYLES,
            "book_link_default": settings.DEFAULTS["book_link_template"],
            "book_link_paged": "https://example.org/book/{dir}/{stem}/",
            "book_link_ref": linkcheck.EXAMPLE_REF,
            "book_link_values": results.link_values(linkcheck.EXAMPLE_REF),
            "zone_confirmed": settings.is_set(conn, "time_zone"),
        },
        status=status,
    )


@router.get("/admin/settings")
def settings_page(request: Request, user: AdminUser, conn: Db) -> Response:
    return _page(request, conn, _current(conn), [])


def _int_in(text: str, low: int, high: int) -> int | None:
    try:
        value = int(text.strip())
    except ValueError:
        return None
    return value if low <= value <= high else None


def _parse(conn: Connection, form: dict[str, str]) -> tuple[dict[str, Any], list[str]]:
    """The values to store, and every problem found (empty when all is well)."""
    errors: list[str] = []
    values: dict[str, Any] = {key: form.get(key) == "on" for key in SWITCHES}

    zone = form.get("time_zone", "").strip()
    try:
        timefmt.zone_from_name(zone)
    except ValueError:
        errors.append(f"Unknown time zone {zone!r}: pick one from the list.")
    values["time_zone"] = zone

    idle = _int_in(form.get("session_idle_hours", ""), 1, MAX_IDLE_HOURS)
    days = _int_in(form.get("session_max_days", ""), 1, MAX_SESSION_DAYS)
    if idle is None:
        errors.append(
            f"The idle timeout is a whole number of hours, 1 to {MAX_IDLE_HOURS}."
        )
    if days is None:
        errors.append(
            f"The longest session is a whole number of days, 1 to {MAX_SESSION_DAYS}."
        )
    if idle is not None and days is not None and idle > days * 24:
        errors.append("The idle timeout cannot be longer than the longest session.")
    values["session_idle_hours"] = idle
    values["session_max_days"] = days

    delimiter = form.get("csv_delimiter", "")
    if delimiter not in DELIMITERS:
        errors.append("The CSV delimiter is a comma or a semicolon.")
    values["csv_delimiter"] = delimiter

    institution = form.get("institution_name", "").strip()
    if len(institution) > MAX_INSTITUTION or any(
        ord(c) < 32 or ord(c) == 127 for c in institution
    ):
        errors.append(
            f"The institution name is one line of at most {MAX_INSTITUTION} characters."
        )
    values["institution_name"] = institution

    signer = form.get("certificate_signer_name", "").strip()
    if len(signer) > MAX_SIGNER or any(ord(c) < 32 or ord(c) == 127 for c in signer):
        errors.append(
            f"The certificate signer name is one line of at most {MAX_SIGNER} characters."
        )
    values["certificate_signer_name"] = signer

    frame_style = form.get("certificate_frame_style", "")
    if frame_style not in CERTIFICATE_FRAME_STYLES:
        errors.append("The certificate frame must be modern or old fashioned.")
    values["certificate_frame_style"] = frame_style

    try:
        values["email_allow_list"] = registration.parse_allow_list(
            form.get("email_allow_list", "")
        )
    except ValueError as exc:
        errors.append(f"E-mail domains: {exc}.")

    group_text = form.get("default_group_id", "").strip()
    values["default_group_id"] = None
    if group_text:
        group_id = _int_in(group_text, 1, 2**62)
        if group_id is None or groups.get(conn, group_id) is None:
            errors.append("The default group does not exist (any more).")
        else:
            values["default_group_id"] = group_id

    for kind, key in profile_store.DEFAULT_KEYS.items():
        text = form.get(key, "").strip()
        values[key] = None
        if not text:
            continue
        pid = _int_in(text, 1, 2**62)
        stored = profile_store.get(conn, pid) if pid is not None else None
        if stored is None or stored.archived:
            errors.append(f"The default {kind} profile does not exist or is archived.")
        elif stored.kind != kind:
            errors.append(f"The default {kind} profile must be a {kind} profile.")
        else:
            values[key] = stored.id

    try:
        values["book_link_template"] = results.validate_link_template(
            form.get("book_link_template", "")
        )
    except ValueError as exc:
        errors.append(f"Book link: {exc}.")
    comparison = form.get("comparison", "none") or "none"
    if comparison not in results.COMPARISONS:
        errors.append("The comparison is none, the group average or the percentile.")
    values["comparison"] = comparison

    style = form.get("figure_style", "") or "standard"
    if style not in FIGURE_STYLES:
        errors.append("The dashboard numbers are standard or nixie tubes.")
    values["figure_style"] = style

    privacy = form.get("privacy_notice", "").replace("\r\n", "\n").strip()
    if len(privacy) > MAX_PRIVACY:
        errors.append(f"The privacy notice is longer than {MAX_PRIVACY:,} characters.")
    values["privacy_notice"] = privacy
    return values, errors


Field = Annotated[str, Form(max_length=MAX_PRIVACY + 1000)]


@router.post("/admin/settings/check-book-link")
def check_book_link(
    request: Request, user: AdminUser, conn: Db, book_link_template: Field = ""
) -> Response:
    """Try the book link as typed, without saving anything (htmx)."""
    report = linkcheck.check(conn, book_link_template)
    return render(request, "_book_link_check.html", {"report": report})


@router.post("/admin/settings")
def save_settings(
    request: Request,
    user: AdminUser,
    conn: Db,
    clock: Now,
    time_zone: Field = "",
    session_idle_hours: Field = "",
    session_max_days: Field = "",
    csv_delimiter: Field = "",
    institution_name: Field = "",
    certificate_signer_name: Field = "",
    certificate_frame_style: Field = "",
    email_allow_list: Field = "",
    default_group_id: Field = "",
    privacy_notice: Field = "",
    book_link_template: Field = "",
    comparison: Field = "",
    figure_style: Field = "",
    default_practice_profile_id: Field = "",
    default_real_profile_id: Field = "",
    registration_enabled: Field = "",
    require_reg_code: Field = "",
    require_approval: Field = "",
    require_claim_code: Field = "",
) -> Response:
    form = {
        "time_zone": time_zone,
        "session_idle_hours": session_idle_hours,
        "session_max_days": session_max_days,
        "csv_delimiter": csv_delimiter,
        "institution_name": institution_name,
        "certificate_signer_name": certificate_signer_name,
        "certificate_frame_style": certificate_frame_style,
        "email_allow_list": email_allow_list,
        "default_group_id": default_group_id,
        "privacy_notice": privacy_notice,
        "book_link_template": book_link_template,
        "comparison": comparison,
        "figure_style": figure_style,
        "default_practice_profile_id": default_practice_profile_id,
        "default_real_profile_id": default_real_profile_id,
        "registration_enabled": registration_enabled,
        "require_reg_code": require_reg_code,
        "require_approval": require_approval,
        "require_claim_code": require_claim_code,
    }
    values, errors = _parse(conn, form)
    if errors:
        typed: dict[str, Any] = {**_current(conn), **form}
        for key in SWITCHES:
            typed[key] = form[key] == "on"
        return _page(request, conn, typed, errors, status=400)
    with transaction(conn):
        changed = settings.save(conn, values, actor_id=user.id, now=clock())
    request.app.state.privacy_notice_set = None  # the footer reads it again
    text = "Settings saved." if changed else "Settings saved; nothing had changed."
    return redirect_with_flash(request, "/admin/settings", Message("ok", text))
