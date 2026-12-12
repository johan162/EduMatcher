"""Request-level protections as ASGI middleware (design §5.4).

- ``SecurityHeaders``: CSP, ``nosniff``, ``Referrer-Policy`` and
  ``Cache-Control: no-store`` on every response except static assets, which
  get ``no-cache`` (always revalidate through the ETag: cheap, and an
  upgrade is never hidden by a stale copy). The design asks for no-store on
  pages of logged-in users and on exam and result pages; applying it to
  every dynamic response is simpler and safe, since nothing dynamic is worth
  caching on a shared lab computer.
- ``ServerErrorPage``: an unexpected error becomes the 500 page, not a bare
  text response. It sits just inside ``SecurityHeaders`` so that page still
  carries the headers (Starlette's own 500 handler runs outside every
  middleware).
- ``OriginCheck``: every unsafe request must come from this site, judged by
  ``Origin`` or, failing that, ``Referer``. A request with neither is
  refused. This sits on top of the CSRF tokens, not instead of them.
- ``BodyLimit``: 64 KB per request body by default; the bank upload (both
  files at their 5 MB limit), the student CSV import and the bulk actions
  get more (``body_limit``). Enforced on ``Content-Length`` and on the
  bytes actually received (a chunked body has no length).
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from urllib.parse import urlsplit

from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from miquiz.bank import MAX_FILE_BYTES
from miquiz.templating import render_error_html

log = logging.getLogger("miquiz")

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
DEFAULT_BODY_LIMIT = 64 * 1024
# The bank upload form posts both JSON files (design §4.1, workplan MQ8), each
# up to its own limit; the validation report, not this cap, names a big file.
LARGE_BODY_LIMIT = 2 * MAX_FILE_BYTES + 64 * 1024
LARGE_BODY_PATHS = frozenset({"/admin/bank/upload"})
# The student CSV is at most 1 MB (csvio.MAX_BYTES); a multipart form adds a little.
CSV_UPLOAD_PATHS = frozenset({"/admin/students/import"})
CSV_UPLOAD_LIMIT = 1_500_000
# Bulk actions post every selected id: 5,000 students is about 45 KB of
# "ids=1234&", so the default 64 KB would be hit by a whole-course selection.
BULK_BODY_LIMIT = 512 * 1024
_BULK_PATHS = frozenset(
    {
        "/admin/students/bulk",
        "/admin/students/bulk/delete",
        "/admin/students/bulk/assign",
        "/admin/students/bulk/grant",
    }
)
_BULK_GROUP_DELETE = re.compile(r"^/admin/groups/\d+/delete-students$")
STATIC_PREFIX = "/static/"


def content_security_policy(script_hashes: Iterable[str]) -> str:
    scripts = " ".join(["'self'", *(f"'sha256-{h}'" for h in script_hashes)])
    return "; ".join(
        [
            "default-src 'self'",
            f"script-src {scripts}",
            "style-src 'self'",
            "img-src 'self' data:",
            "frame-ancestors 'none'",
            "form-action 'self'",
            "base-uri 'none'",
        ]
    )


def _header(scope: Scope, name: bytes) -> str | None:
    for key, value in scope.get("headers", []):
        if key == name:
            return bytes(value).decode("latin-1")
    return None


async def _page(send: Send, status: int, detail: str | None = None) -> None:
    """Send the HTML error page. For refusals made before any route runs, so
    there is no session or request object to render the signed-in header."""
    body = render_error_html(status, detail).encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"text/html; charset=utf-8"),
                (b"content-length", str(len(body)).encode()),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


class SecurityHeaders:
    def __init__(self, app: ASGIApp, *, csp: str) -> None:
        self.app = app
        self.headers = [
            (b"content-security-policy", csp.encode("latin-1")),
            (b"x-content-type-options", b"nosniff"),
            (b"referrer-policy", b"same-origin"),
        ]

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        is_static = str(scope.get("path", "")).startswith(STATIC_PREFIX)
        cache = b"no-cache" if is_static else b"no-store"

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                ours = {h for h, _ in self.headers} | {b"cache-control"}
                headers = [
                    (k, v)
                    for k, v in message.get("headers", [])
                    if k.lower() not in ours
                ]
                headers.extend(self.headers)
                headers.append((b"cache-control", cache))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_headers)


def _site(url: str) -> str | None:
    """``host[:port]`` of an http(s) URL, lower-cased; None for anything else."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return None
    return parts.netloc.rsplit("@", 1)[-1].lower()


class ServerErrorPage:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = False

        async def tracking_send(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, tracking_send)
        except Exception:
            log.exception(
                "unhandled error in %s %s", scope.get("method"), scope.get("path")
            )
            if started:  # too late to replace the response
                raise
            await _page(send, 500)


class OriginCheck:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] not in SAFE_METHODS:
            host = (_header(scope, b"host") or "").lower()
            origin = _header(scope, b"origin")
            referer = _header(scope, b"referer")
            if origin is not None:
                ok = origin != "null" and _site(origin) == host
            elif referer is not None:
                ok = _site(referer) == host
            else:
                ok = False
            if not ok or not host:
                await _page(send, 403, "Cross-origin request refused.")
                return
        await self.app(scope, receive, send)


class BodyTooLarge(HTTPException):
    def __init__(self) -> None:
        super().__init__(status_code=413, detail="Request body too large.")


def body_limit(path: str) -> int:
    """The largest request body accepted at ``path``. Only the few pages that
    take uploads or whole-course selections get more than the default."""
    if path in LARGE_BODY_PATHS:
        return LARGE_BODY_LIMIT
    if path in CSV_UPLOAD_PATHS:
        return CSV_UPLOAD_LIMIT
    if path in _BULK_PATHS or _BULK_GROUP_DELETE.match(path):
        return BULK_BODY_LIMIT
    return DEFAULT_BODY_LIMIT


class BodyLimit:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = str(scope.get("path", ""))
        limit = body_limit(path)
        declared = _header(scope, b"content-length")
        if declared is not None and (not declared.isdigit() or int(declared) > limit):
            await _page(send, 413, "Request body too large.")
            return
        received = 0

        async def counting_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    # An HTTPException, so FastAPI's body parsing re-raises it
                    # as a 413 instead of wrapping it in a 400.
                    raise BodyTooLarge()
            return message

        await self.app(scope, counting_receive, send)
