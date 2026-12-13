"""Check a *Book link* before students meet it (design §8, Q5).

The *Check link* button on *Admin → Settings* builds the link of every
chapter the active bank refers to, the same way a result page does, then
opens the pages and looks for the headings the links point at. One
published page per book and one page per chapter both work: pages are
fetched once each, and at most ``MAX_PAGES`` of them, spread over the book.

The server opens the pages, not the admin's browser, so a server without
internet access cannot check anything; the report says so and gives a sample
link to open by hand. Only an admin can ask for a check, and nothing of a
fetched page is shown: only whether it and its headings exist.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from html.parser import HTMLParser
from http.client import HTTPException, HTTPMessage
from typing import IO, Any, override
from urllib.parse import quote, unquote, urldefrag, urlsplit

from miquiz import bank, results
from miquiz.db import Connection

# Used while no bank is active, and in the explanation on the settings page.
EXAMPLE_REF = "01-foundation/04-the-participants.md"
MAX_PAGES = 5
MAX_BYTES = 20 * 1024 * 1024  # the whole book as one page is about 1.3 MB
SOCKET_TIMEOUT = 5.0  # seconds without any progress
PAGE_DEADLINE = 15.0  # seconds for one page in all


class Unreachable(Exception):
    """No HTTP answer at all: no network, no such host, a timeout."""


@dataclass(frozen=True)
class Page:
    status: int
    anchors: frozenset[str] | None  # None: not HTML, or too large to read


@dataclass(frozen=True)
class Problem:
    chapter: results.Chapter
    text: str


@dataclass(frozen=True)
class Report:
    kind: str  # "ok", "warn" or "bad", as for flash messages
    text: str
    sample: results.Chapter | None = None
    problems: tuple[Problem, ...] = ()


class _Anchors(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.found: set[str] = set()

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if value and (name == "id" or (tag == "a" and name == "name")):
                self.found.add(value)


class _HttpOnly(urllib.request.HTTPRedirectHandler):
    """Follow redirects to http(s) only (urllib also allows ftp)."""

    @override
    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> urllib.request.Request | None:
        if urlsplit(newurl).scheme not in ("http", "https"):
            raise urllib.error.URLError("it redirects to an address that is not a page")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url: str) -> Page:
    """Open one page; ``Unreachable`` if the server never answered."""
    safe = quote(url, safe="%/:?#[]@!$&'()*+,;=~")
    opener = urllib.request.build_opener(_HttpOnly)
    deadline = time.monotonic() + PAGE_DEADLINE
    try:
        request = urllib.request.Request(safe, headers={"User-Agent": "miquiz"})
        with opener.open(request, timeout=SOCKET_TIMEOUT) as response:
            is_html = response.headers.get_content_type() in (
                "text/html",
                "application/xhtml+xml",
            )
            if not is_html:
                return Page(response.status, None)
            body = bytearray()
            while chunk := response.read1(64 * 1024):
                body += chunk
                if len(body) > MAX_BYTES:
                    return Page(response.status, None)
                if time.monotonic() > deadline:
                    raise Unreachable("the page took too long to load")
            charset = response.headers.get_content_charset() or "utf-8"
            status = int(response.status)
    except urllib.error.HTTPError as exc:
        exc.close()
        return Page(exc.code, None)
    except urllib.error.URLError as exc:
        raise Unreachable(str(exc.reason)[:200]) from None
    except (OSError, HTTPException, ValueError) as exc:
        raise Unreachable(str(exc)[:200] or type(exc).__name__) from None
    try:
        text = body.decode(charset, "replace")
    except LookupError:  # a charset Python does not know
        text = body.decode("utf-8", "replace")
    parser = _Anchors()
    parser.feed(text)
    return Page(status, frozenset(parser.found))


def _bank_refs(conn: Connection) -> list[str]:
    """Every chapter the active bank refers to, in book order."""
    version = bank.active_version(conn)
    if version is None:
        return []
    questions: list[dict[str, Any]] = json.loads(version.questions_json)["questions"]
    refs: set[str] = set()
    for question in questions:
        refs.update(question.get("book_refs") or [])
    return sorted(refs)


def _spread(pages: list[str]) -> list[str]:
    """At most ``MAX_PAGES`` of the pages, evenly from first to last."""
    if len(pages) <= MAX_PAGES:
        return pages
    last = len(pages) - 1
    return [pages[i * last // (MAX_PAGES - 1)] for i in range(MAX_PAGES)]


def _problem(page: Page, fragment: str) -> str | None:
    if page.status != 200:
        return f"the page does not open (HTTP {page.status})"
    if fragment and page.anchors is not None:
        if fragment not in page.anchors and unquote(fragment) not in page.anchors:
            return "the page has no such heading, so the link opens the top of the page"
    return None


def check(
    conn: Connection, typed: str, *, fetch: Callable[[str], Page] = fetch
) -> Report:
    """What happens when a student follows the links that ``typed`` makes."""
    try:
        template = results.validate_link_template(typed)
    except ValueError as exc:
        return Report("bad", f"Not a valid book link: {exc}.")
    if not template:
        return Report("warn", "The field is empty: chapters are shown without links.")

    refs = _bank_refs(conn)
    chapters = results.chapters(refs or [EXAMPLE_REF], template)
    sample = chapters[0]
    links = [(c, *urldefrag(c.href or "")) for c in chapters]
    pages = list(dict.fromkeys(url for _, url, _ in links))
    chosen = _spread(pages)
    fetched: dict[str, Page] = {}
    for url in chosen:
        try:
            fetched[url] = fetch(url)
        except Unreachable as exc:
            return Report(
                "bad",
                f"The miquiz server could not open {url} ({exc}). If the server "
                "has no internet access, open the sample link yourself instead.",
                sample,
            )

    checked = [(c, url, fragment) for c, url, fragment in links if url in fetched]
    problems = tuple(
        Problem(c, text)
        for c, url, fragment in checked
        if (text := _problem(fetched[url], fragment)) is not None
    )
    scope = f"{len(checked)} of {len(links)} chapters checked. " * (
        len(checked) < len(links)
    )
    if not refs:
        scope = "No question bank is active, so one example chapter was checked. "
    if problems:
        good = len(checked) - len(problems)
        kind = "warn" if good else "bad"
        text = f"{good} of {len(checked)} checked links open the right place."
    elif len(links) > 1 and len({c.href for c in chapters}) == 1:
        kind = "warn"
        text = (
            "The page opens, but every chapter links to the same place. "
            "Add #{anchor} at the end to open each chapter."
        )
    else:
        kind = "ok"
        text = (
            "The link works."
            if len(checked) == 1
            else f"All {len(checked)} checked links open the right place."
        )
    return Report(kind, scope + text, sample, problems)
