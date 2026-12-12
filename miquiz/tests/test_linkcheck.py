"""*Check link* for the book link on the settings page."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from miquiz import bank as bank_module
from miquiz import linkcheck, results, settings
from miquiz.db import Connection
from miquiz.linkcheck import Page
from tests.conftest import FROZEN_AT, SyntheticBank
from tests.htmltree import parse
from tests.webhelpers import Web

DEFAULT = str(settings.DEFAULTS["book_link_template"])


@pytest.fixture
def active(db: Connection, bank: SyntheticBank) -> int:
    return bank_module.import_bank(
        db,
        bank.questions_path.read_bytes(),
        bank.answers_path.read_bytes(),
        now=FROZEN_AT,
        uploaded_by=None,
        activate=True,
    ).version_id


def every_anchor(conn: Connection) -> frozenset[str]:
    refs = linkcheck._bank_refs(conn)  # pyright: ignore[reportPrivateUsage]
    return frozenset(results.link_values(r)["anchor"] for r in refs)


def never(url: str) -> Page:
    raise AssertionError(f"fetched {url}")


# --- the report ---------------------------------------------------------------------


def test_one_page_book_is_fetched_once(db: Connection, active: int) -> None:
    asked: list[str] = []

    def fetch(url: str) -> Page:
        asked.append(url)
        return Page(200, every_anchor(db))

    report = linkcheck.check(db, DEFAULT, fetch=fetch)
    assert report.kind == "ok" and not report.problems
    assert asked == [DEFAULT.removesuffix("#{anchor}")]


def test_missing_headings_are_listed(db: Connection, active: int) -> None:
    anchors = sorted(every_anchor(db))
    assert len(anchors) > 1

    report = linkcheck.check(
        db, DEFAULT, fetch=lambda _: Page(200, frozenset(anchors[1:]))
    )
    assert report.kind == "warn"
    [problem] = report.problems
    assert (problem.chapter.href or "").endswith("#" + anchors[0])
    assert "no such heading" in problem.text
    report = linkcheck.check(db, DEFAULT, fetch=lambda _: Page(200, frozenset()))
    assert report.kind == "bad" and len(report.problems) == len(anchors)


def test_a_link_without_a_placeholder_is_a_warning(db: Connection, active: int) -> None:
    report = linkcheck.check(
        db, "https://x.org/book/", fetch=lambda _: Page(200, frozenset())
    )
    assert report.kind == "warn" and "{anchor}" in report.text


def test_a_page_per_chapter_is_sampled(
    db: Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    refs = [f"01-part/{i:02}-chapter-{i}.md" for i in range(1, 21)]

    def bank_refs(conn: Connection) -> list[str]:
        return refs

    monkeypatch.setattr(linkcheck, "_bank_refs", bank_refs)
    asked: list[str] = []

    def fetch(url: str) -> Page:
        asked.append(url)
        return Page(404 if len(asked) == 1 else 200, None)

    report = linkcheck.check(db, "https://x.org/{dir}/{stem}/", fetch=fetch)
    assert len(asked) == linkcheck.MAX_PAGES == len(set(asked))
    assert "/01-chapter-1/" in asked[0] and "/20-chapter-20/" in asked[-1]
    assert report.kind == "warn" and "5 of 20 chapters checked" in report.text
    assert "HTTP 404" in report.problems[0].text


def test_without_a_bank_the_example_chapter_is_checked(db: Connection) -> None:
    page = Page(200, frozenset({"the-participants"}))
    report = linkcheck.check(db, DEFAULT, fetch=lambda _: page)
    assert report.kind == "ok" and "No question bank is active" in report.text


def test_a_server_without_internet_says_so(db: Connection, active: int) -> None:
    def offline(url: str) -> Page:
        raise linkcheck.Unreachable("no route to host")

    report = linkcheck.check(db, DEFAULT, fetch=offline)
    assert report.kind == "bad" and "no route to host" in report.text
    assert report.sample is not None and report.sample.href


@pytest.mark.parametrize(
    ("typed", "kind"), [("", "warn"), ("ftp://x.org", "bad"), ("https://{x}", "bad")]
)
def test_nothing_is_fetched_for_an_unusable_value(
    db: Connection, typed: str, kind: str
) -> None:
    assert linkcheck.check(db, typed, fetch=never).kind == kind


# --- fetching -----------------------------------------------------------------------


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/away":
            self.send_response(302)
            self.send_header("Location", "ftp://127.0.0.1/book")
            self.end_headers()
            return
        self.send_response(200 if self.path in ("/book", "/text", "/odd") else 404)
        kind = {"/text": "text/plain", "/odd": "text/html; charset=nope"}
        self.send_header(
            "Content-Type", kind.get(self.path, "text/html; charset=utf-8")
        )
        self.end_headers()
        self.wfile.write(b'<h2 id="one">1</h2><a name="two"></a><p id=three>')

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def site(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    httpd = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()
    httpd.server_close()


def test_fetch_reads_the_anchors(site: str) -> None:
    found = Page(200, frozenset({"one", "two", "three"}))
    assert linkcheck.fetch(f"{site}/book") == found
    assert linkcheck.fetch(f"{site}/odd") == found
    assert linkcheck.fetch(f"{site}/text") == Page(200, None)
    assert linkcheck.fetch(f"{site}/nöpe") == Page(404, None)


def test_fetch_gives_up_on_a_huge_page(
    site: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(linkcheck, "MAX_BYTES", 10)
    assert linkcheck.fetch(f"{site}/book") == Page(200, None)


def test_fetch_gives_up_on_a_slow_page(
    site: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(linkcheck, "PAGE_DEADLINE", -1.0)
    with pytest.raises(linkcheck.Unreachable, match="too long"):
        linkcheck.fetch(f"{site}/book")


@pytest.mark.parametrize("url", ["{site}/away", "http://127.0.0.1:1/", "http://[x/"])
def test_fetch_reports_an_unreachable_address(site: str, url: str) -> None:
    with pytest.raises(linkcheck.Unreachable):
        linkcheck.fetch(url.replace("{site}", site))


# --- the settings page --------------------------------------------------------------


def test_the_settings_page_starts_with_the_default_link(web: Web) -> None:
    page = web.page("/admin/settings")
    field = page.find("input", id="book_link_template")
    assert field.get("value") == DEFAULT
    button = page.find("button", **{"hx-post": "/admin/settings/check-book-link"})
    assert button.get("type") == "button"  # Enter in a field must save, not check


def test_check_link_reports_without_saving(web: Web, db: Connection) -> None:
    response = web.post(
        "/admin/settings/check-book-link", {"book_link_template": "ftp://x"}
    )
    assert response.status_code == 200
    page = parse(response.text)
    assert "http://" in page.find("div", class_="alert-bad").text()
    assert not settings.is_set(db, "book_link_template")
