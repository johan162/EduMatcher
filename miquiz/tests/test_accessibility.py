"""The MQ14 accessibility pass, as far as it can be checked on the HTML.

Every page any role can reach is checked for a language, one ``main`` and
one ``h1``, unique ids, and an accessible name on every form control,
button, image and chart. The exam page is checked for what keyboard and
screen-reader users rely on there. Keyboard-only completion of an exam in a
real browser is recorded in the workplan (MQ14, as built).
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from fastapi import FastAPI

from miquiz.db import Connection, transaction

from tests.htmltree import Node, parse
from tests.route_world import World, get_pages
from tests.webhelpers import Web

THEME_CSS = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "miquiz"
    / "static"
    / "css"
    / "theme.css"
)
NO_NAME_NEEDED = {"hidden", "submit", "button", "reset"}


def named(control: Node, page: Node, labelled_for: set[str]) -> bool:
    if control.get("aria-label") or control.get("aria-labelledby"):
        return True
    if control.get("id") in labelled_for:
        return True
    return any(a.tag == "label" for a in control.ancestors())


def problems_on(page: Node) -> list[str]:
    out: list[str] = []
    html = page.find("html")
    if not html.get("lang"):
        out.append("no lang on <html>")
    if len(page.find_all("main")) != 1:
        out.append(f"{len(page.find_all('main'))} <main> elements")
    if len(page.find_all("h1")) != 1:
        out.append(f"{len(page.find_all('h1'))} <h1> elements")
    ids = Counter(n.get("id") for n in page.walk() if n.get("id"))
    out += [f"duplicate id {i!r}" for i, c in ids.items() if c > 1]
    labelled_for = {lab.get("for") or "" for lab in page.find_all("label")}
    for tag in ("input", "select", "textarea"):
        for control in page.find_all(tag):
            if (control.get("type") or "text") in NO_NAME_NEEDED:
                continue
            if not named(control, page, labelled_for):
                out.append(f"unnamed <{tag} name={control.get('name')!r}>")
    for button in page.find_all("button"):
        if not (button.text().strip() or button.get("aria-label")):
            out.append(f"button without a name: {button.attrs}")
    for img in page.find_all("img"):
        if img.get("alt") is None:
            out.append(f"img without alt: {img.get('src')}")
    for svg in page.find_all("svg"):
        if svg.get("aria-hidden") == "true":
            continue
        if svg.get("role") != "img" or not (
            svg.get("aria-labelledby") or svg.get("aria-label")
        ):
            out.append("svg without role=img and a name")
    return out


def test_every_page_is_structured_and_named(
    app: FastAPI, world: World, browsers: dict[str, Web]
) -> None:
    found: dict[str, list[str]] = {}
    pages = 0
    for _, url, response in get_pages(app, world, browsers):
        if response.status_code != 200 or not response.headers.get(
            "content-type", ""
        ).startswith("text/html"):
            continue
        pages += 1
        issues = problems_on(parse(response.text))
        if issues:
            found[url] = issues
    assert found == {}
    assert pages > 30


def test_the_exam_page_serves_keyboard_and_screen_reader_users(
    world: World, browsers: dict[str, Web]
) -> None:
    page = browsers["student"].page(f"/student/attempt/{world.open}/q/1")
    question = page.find("section", id="question")
    assert question.get("tabindex") == "-1"  # focused on load: keys work at once
    assert question.get("aria-labelledby") == "q-title"
    legend = page.find("fieldset", class_="answers").find("legend")
    assert legend.text().strip()
    # Each statement's letter is read with it, not only shown.
    for label in page.find_all("label", class_="answer"):
        assert re.match(
            r"^[A-E]:$", label.find("span", class_="visually-hidden").text()
        )
    switch = page.find("input", id="shortcuts")
    assert any(a.tag == "label" for a in switch.ancestors())
    announce = page.find("p", id="timer-announce")
    assert announce.get("aria-live") == "polite"
    assert page.find("span", id="save-state").get("role") == "status"
    # Every question can be reached without the shortcuts: the tile buttons.
    tiles = page.find_all("button", class_="tile")
    assert tiles and all(
        (t.get("aria-label") or "").startswith("Question") for t in tiles
    )


def test_the_timer_is_a_timer(
    world: World, browsers: dict[str, Web], db: Connection
) -> None:
    with transaction(db):
        db.execute(
            "UPDATE attempt SET deadline_at = '2026-12-10T10:00:00.000000Z'"
            " WHERE id = ?",
            (world.open,),
        )
    page = browsers["student"].page(f"/student/attempt/{world.open}/q/1")
    timer = page.find("span", id="timer")
    # role=timer: named, and its implicit aria-live is off, so the ticking is
    # not read out; the two warnings go through #timer-announce instead.
    assert timer.get("role") == "timer" and timer.get("aria-label") == "Time left"


def test_reduced_motion_switches_off_animation() -> None:
    css = THEME_CSS.read_text(encoding="utf-8")
    block = css.split("@media (prefers-reduced-motion: reduce)", 1)[1].split("}\n}", 1)[
        0
    ]
    for rule in ("animation: none", "transition: none", "scroll-behavior: auto"):
        assert rule in block
