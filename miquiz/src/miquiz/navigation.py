"""The header navigation (design §10, workplan MQ5).

Each role has a fixed list of destinations. A link is shown only when the app
really has a GET route at that path, so the header never offers a dead link,
and a later work package gets its entry just by adding the page at the path
listed here: nothing else needs editing.

Paths are a contract between this table and the work packages that build the
pages. Change one here and in the page together.
"""

from __future__ import annotations

from dataclasses import dataclass

from starlette.routing import Match
from starlette.types import Scope

# (label, path) in display order. The first entry of each role is its home.
ADMIN_NAV: tuple[tuple[str, str], ...] = (
    ("Dashboard", "/admin"),
    ("Students", "/admin/students"),
    ("Groups", "/admin/groups"),
    ("Profiles", "/admin/profiles"),
    ("Attempts", "/admin/attempts"),
    ("Statistics", "/admin/statistics"),
    ("Reports", "/admin/reports"),
    ("Question bank", "/admin/bank"),
    ("Settings", "/admin/settings"),
    ("Admins", "/admin/admins"),
    ("Audit log", "/admin/audit"),
)
STUDENT_NAV: tuple[tuple[str, str], ...] = (
    ("Dashboard", "/student"),
    ("My results", "/student/results"),
)
NAV_BY_ROLE = {"admin": ADMIN_NAV, "student": STUDENT_NAV}


@dataclass(frozen=True)
class NavLink:
    label: str
    href: str
    current: bool


def has_get_route(routes: list[object], path: str) -> bool:
    """True if some route answers GET ``path`` (included routers too)."""
    scope: Scope = {
        "type": "http",
        "path": path,
        "method": "GET",
        "root_path": "",
        "headers": [],
        "query_string": b"",
    }
    for route in routes:
        matches = getattr(route, "matches", None)
        if matches is not None and matches(scope)[0] == Match.FULL:
            return True
    return False


def _is_current(href: str, home: str, path: str) -> bool:
    if href == home:
        return path == href  # the dashboard is not "current" on its subpages
    return path == href or path.startswith(href + "/")


def links_for(routes: list[object], role: str | None, path: str) -> list[NavLink]:
    """The links to show a user of ``role`` who is on ``path``."""
    items = NAV_BY_ROLE.get(role or "", ())
    if not items:
        return []
    home = items[0][1]
    return [
        NavLink(label, href, _is_current(href, home, path))
        for label, href in items
        if has_get_route(routes, href)
    ]
