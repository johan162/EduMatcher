"""Taking an exam and reading the result over HTTP (design §6.4–§6.6, §8;
workplan MQ9, MQ10)."""

from __future__ import annotations

import re
import time
from datetime import timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response

from miquiz import assignments, attempts, eligibility, profile_store, settings
from miquiz import bank as bank_module
from miquiz.app import create_app
from miquiz.config import Config
from miquiz.db import Connection, transaction
from miquiz.profiles import Profile
from miquiz.render import render_inline, render_markdown
from tests.clocks import FrozenClock
from tests.conftest import FROZEN_AT, ORIGIN, SyntheticBank
from tests.factories import make_account
from tests.htmltree import parse
from tests.people_helpers import ACTOR
from tests.webhelpers import Web, sign_in

NOW = FROZEN_AT


@pytest.fixture
def active(db: Connection, bank: SyntheticBank) -> int:
    return bank_module.import_bank(
        db,
        bank.questions_path.read_bytes(),
        bank.answers_path.read_bytes(),
        now=NOW,
        uploaded_by=None,
        activate=True,
    ).version_id


def make(db: Connection, name: str, kind: str = "practice", **kw: Any) -> int:
    kw.setdefault("question_count", 4)
    with transaction(db):
        return profile_store.create(
            db, Profile(name=name, kind=kind, **kw), actor_id=ACTOR, now=NOW  # type: ignore[arg-type]
        )


def default(db: Connection, kind: str, pid: int) -> None:
    with transaction(db):
        settings.put(db, f"default_{kind}_profile_id", pid)


@pytest.fixture
def anna(db: Connection) -> int:
    return make_account(db, "anna@school.se")


@pytest.fixture
def student(client: TestClient, anna: int) -> Web:
    return Web(client, sign_in(client, "anna@school.se"))


def start(web: Web, kind: str = "practice") -> int:
    response = web.post(f"/student/start/{kind}")
    assert response.status_code == 303, response.text[:300]
    found = re.search(r"/student/attempt/(\d+)", response.headers["location"])
    assert found
    return int(found[1])


def htmx(web: Web, path: str, data: dict[str, Any]) -> Response:
    return web.post(path, data, headers={"HX-Request": "true"})


# --- the dashboard -----------------------------------------------------------------------------


def test_the_dashboard_explains_why_nothing_can_start(
    student: Web, active: int
) -> None:
    page = student.page("/student")
    text = page.find("main").text()
    assert "No exam is assigned to you yet." in text
    assert not page.find_all("form", action="/student/start/practice")


def test_the_dashboard_offers_start_and_shows_counts(
    student: Web, db: Connection, active: int
) -> None:
    default(db, "practice", make(db, "Week 1", practice_limit=3, time_limit_minutes=20))
    page = student.page("/student")
    card = page.find("section", id="card-practice").text()
    assert "Week 1" in card and "20 minutes" in card and "0 used of 3" in card
    assert page.find_all("form", action="/student/start/practice")


# --- taking the exam -----------------------------------------------------------------------------


def test_the_whole_exam_flow(student: Web, db: Connection, active: int) -> None:
    default(db, "practice", make(db, "P"))
    aid = start(student)
    first = student.get(f"/student/attempt/{aid}")
    assert first.headers["location"] == f"/student/attempt/{aid}/q/1"
    page = student.page(f"/student/attempt/{aid}/q/1")
    assert len(page.find_all("input", name="s")) == 5
    saved = htmx(
        student, f"/student/attempt/{aid}/q/1", {"s": ["A", "C"], "flag": "on"}
    )
    assert (
        saved.status_code == 200
        and "Saved" in saved.text
        and "1 of 4 answered" in saved.text
    )
    moved = student.post(f"/student/attempt/{aid}/q/1", {"s": ["A"], "go": "next"})
    assert moved.headers["location"] == f"/student/attempt/{aid}/q/2"
    item = attempts.items(db, aid)[0]
    assert (item.selected, item.flagged) == (
        0b1,
        False,
    )  # the whole selection, last one wins
    tile = student.page(f"/student/attempt/{aid}/q/2").find("button", value="1")
    assert "tile-answered" in tile.classes
    review = student.page(f"/student/attempt/{aid}/review").find("main").text()
    assert "1 of 4 questions answered" in review and "Not answered: 2" in review
    done = student.post(f"/student/attempt/{aid}/submit")
    assert done.headers["location"] == f"/student/results/{aid}"
    assert (
        student.get(f"/student/attempt/{aid}/q/1").headers["location"]
        == f"/student/results/{aid}"
    )
    assert student.page(f"/student/results/{aid}").find("p", id="verdict")


def test_resume_goes_to_the_first_unanswered(
    student: Web, db: Connection, active: int
) -> None:
    default(db, "practice", make(db, "P"))
    aid = start(student)
    student.post(f"/student/attempt/{aid}/q/1", {"s": ["B"]})
    student.post(f"/student/attempt/{aid}/q/2", {"s": ["B"]})
    assert student.get(f"/student/attempt/{aid}").headers["location"].endswith("/q/3")
    page = student.page(f"/student/attempt/{aid}/q/1")
    marked = [
        i.get("value") for i in page.find_all("input", name="s") if i.has("checked")
    ]
    assert marked == ["B"]


def test_exam_pages_never_leak_the_key(
    student: Web, db: Connection, active: int
) -> None:
    default(db, "practice", make(db, "P", question_count=10))
    aid = start(student)
    items = attempts.items(db, aid)
    pages = [student.get(f"/student/attempt/{aid}/q/{i.pos}").text for i in items]
    pages.append(student.get(f"/student/attempt/{aid}/review").text)
    for html in pages:
        # The synthetic texts name their question ("Statement 2 of KC-01-08");
        # what must not appear is any id outside the texts a student reads.
        for item in items:
            shown = [str(render_inline(item.title))] + [
                str(render_inline(s.text)) for s in item.statements
            ]
            if item.scenario:
                shown.append(str(render_markdown(item.scenario)))
            for text in shown:
                html = html.replace(text, "")
        for item in items:
            assert item.question_id not in html
            for s in item.statements:
                assert s.statement_id not in html
                if s.explanation:
                    assert s.explanation not in html
            if item.note:
                assert "Compare" not in html
        assert "correct" not in html.lower()


def test_exam_pages_are_not_cached(student: Web, db: Connection, active: int) -> None:
    default(db, "practice", make(db, "P"))
    aid = start(student)
    assert (
        student.get(f"/student/attempt/{aid}/q/1").headers["cache-control"]
        == "no-store"
    )


def test_another_student_cannot_touch_the_attempt(
    client: TestClient, db: Connection, active: int, anna: int, app: FastAPI
) -> None:
    default(db, "practice", make(db, "P"))
    aid = attempts.start(db, anna, "practice", NOW)
    make_account(db, "bo@school.se")
    bo = Web(client, sign_in(client, "bo@school.se"))
    for path in (
        f"/student/attempt/{aid}",
        f"/student/attempt/{aid}/q/1",
        f"/student/attempt/{aid}/review",
        f"/student/results/{aid}",
    ):
        assert bo.get(path).status_code == 404, path
    assert bo.post(f"/student/attempt/{aid}/q/1", {"s": ["A"]}).status_code == 404
    assert bo.post(f"/student/attempt/{aid}/submit").status_code == 404
    a = attempts.get(db, aid)
    assert a is not None and a.status == "in_progress"


def test_a_timeout_ends_the_exam(
    student: Web, db: Connection, active: int, frozen_clock: FrozenClock
) -> None:
    default(db, "practice", make(db, "P", time_limit_minutes=10))
    aid = start(student)
    page = student.page(f"/student/attempt/{aid}/q/1")
    assert page.find("span", id="timer").get("data-remaining") == "600"
    frozen_clock.advance(minutes=10, seconds=3)
    within = htmx(student, f"/student/attempt/{aid}/q/1", {"s": ["A"]})
    assert within.status_code == 200
    frozen_clock.advance(seconds=5)
    late = htmx(student, f"/student/attempt/{aid}/q/2", {"s": ["A"]})
    assert late.headers["HX-Redirect"] == f"/student/results/{aid}"
    a = attempts.get(db, aid)
    assert a is not None and a.submit_reason == "timeout"
    assert (
        attempts.items(db, aid)[0].selected == 1
        and attempts.items(db, aid)[1].selected == 0
    )


def test_the_real_exam_confirmation_names_a_shortened_time(
    student: Web, db: Connection, active: int, anna: int
) -> None:
    real = make(db, "Final", "real", time_limit_minutes=45)
    with transaction(db):
        assignments.assign(
            db,
            scope="student",
            target_ids=[anna],
            kind="real",
            profile_id=real,
            actor_id=ACTOR,
            now=NOW,
            closes_at=NOW + timedelta(minutes=23),
        )
    page = student.page("/student/start/real").find("main").text()
    assert "This attempt counts" in page
    assert "you will have 23 minutes, not 45 minutes" in page


def test_submit_practice_and_start_over_http(
    student: Web, db: Connection, active: int
) -> None:
    default(db, "practice", make(db, "P"))
    default(db, "real", make(db, "R", "real"))
    pid = start(student)
    page = student.page("/student/start/real")
    assert page.find_all("form", action="/student/start/real/after-practice")
    response = student.post("/student/start/real/after-practice")
    assert response.status_code == 303
    practice = attempts.get(db, pid)
    assert practice is not None and practice.status == "submitted"


def test_a_refused_start_explains(student: Web, db: Connection, active: int) -> None:
    response = student.post_follow("/student/start/practice")
    assert "could not be started" in response.text


def test_the_background_sweeper_grades_an_expired_attempt(
    config: Config, db: Connection, active: int, anna: int
) -> None:
    default(db, "practice", make(db, "P", time_limit_minutes=1))
    aid = attempts.start(db, anna, "practice", NOW)
    clock = FrozenClock(NOW + timedelta(minutes=2))
    app = create_app(config, clock=clock, sweep_every=0.02)
    with TestClient(app, headers={"Origin": ORIGIN}):
        for _ in range(200):
            a = attempts.get(db, aid)
            if a is not None and a.status == "submitted":
                break
            time.sleep(0.02)
    a = attempts.get(db, aid)
    assert a is not None and (a.status, a.submit_reason) == ("submitted", "timeout")


# --- results (MQ10) -------------------------------------------------------------------------------


def finish(student: Web, db: Connection, aid: int, *, right: bool) -> None:
    for item in attempts.items(db, aid):
        letters = [s.letter for s in item.statements if s.correct == right]
        student.post(f"/student/attempt/{aid}/q/{item.pos}", {"s": letters})
    student.post(f"/student/attempt/{aid}/submit")


def test_pass_fail_shows_no_score_but_the_chapters(
    student: Web, db: Connection, active: int
) -> None:
    default(db, "practice", make(db, "P", feedback_level="pass_fail"))
    aid = start(student)
    finish(student, db, aid, right=False)
    page = student.page(f"/student/results/{aid}")
    main = page.find("main").text()
    assert "Not passed" in main
    assert not page.find_all("p", class_="score")
    assert "points" not in main
    assert not page.find_all("h2", id="areas-h")  # no area table at pass_fail
    weak = page.find_all("div", class_="weak-area")
    assert weak and "Part " in weak[0].text()


def test_per_question_shows_points_but_not_the_key(
    student: Web, db: Connection, active: int
) -> None:
    default(db, "practice", make(db, "P", feedback_level="per_question"))
    aid = start(student)
    finish(student, db, aid, right=True)
    page = student.page(f"/student/results/{aid}")
    assert "100.0 %" in page.find("p", class_="score").text()
    assert len(page.find_all("article", class_="question-card")) == 4
    html = student.get(f"/student/results/{aid}").text
    assert "statement-true" not in html and "Why " not in html and "Compare" not in html


def test_per_area_shows_the_area_table_only(
    student: Web, db: Connection, active: int
) -> None:
    default(db, "practice", make(db, "P", feedback_level="per_area"))
    aid = start(student)
    finish(student, db, aid, right=True)
    page = student.page(f"/student/results/{aid}")
    assert page.find_all("h2", id="areas-h")
    assert not page.find_all("article", class_="question-card")
    assert "By area" in page.find("main").text()


def test_full_shows_the_key_and_letters_in_notes(
    student: Web, db: Connection, active: int
) -> None:
    default(
        db,
        "practice",
        make(db, "P", feedback_level="full", areas=("order-types",), question_count=15),
    )
    aid = start(student)
    finish(student, db, aid, right=True)
    page = student.page(f"/student/results/{aid}")
    assert page.find_all("li", class_="statement-true")
    for item in attempts.items(db, aid):
        if item.note and "{" in item.note:
            ids = re.findall(r"\{([A-Z0-9-]+)\}", item.note)
            want = "Compare " + " with ".join(item.letters[i] for i in ids) + "."
            assert want in page.find("main").text()
            break
    else:  # pragma: no cover - the synthetic bank has such notes
        pytest.fail("no note with placeholders drawn")


def test_book_links_follow_the_template(
    student: Web, db: Connection, active: int
) -> None:
    with transaction(db):
        settings.put(db, "book_link_template", "https://example.org/book/{html}")
    default(db, "practice", make(db, "P", feedback_level="pass_fail"))
    aid = start(student)
    finish(student, db, aid, right=False)
    links = (
        parse(student.get(f"/student/results/{aid}").text)
        .find("main")
        .find_all("a", target="_blank")
    )
    assert links and links[0].attr("href").startswith("https://example.org/book/")
    assert links[0].attr("href").endswith(".html")
    assert links[0].get("rel") == "noopener noreferrer"


def test_my_results_lists_every_attempt_and_marks_void(
    student: Web, db: Connection, active: int
) -> None:
    default(db, "practice", make(db, "P"))
    first = start(student)
    finish(student, db, first, right=True)
    attempts.void(db, first, "test", actor_id=ACTOR, now=NOW)
    second = start(student)
    page = student.page("/student/results")
    rows = page.find("tbody").find_all("tr")
    assert len(rows) == 2
    assert "void" in rows[1].classes and "Void" in rows[1].text()
    assert "In progress" in rows[0].text()
    assert second


def test_the_comparison_needs_five_others(
    student: Web, db: Connection, active: int, anna: int
) -> None:
    with transaction(db):
        settings.put(db, "comparison", "group_average")
    pid = make(db, "P", feedback_level="per_area")
    default(db, "practice", pid)
    others = [make_account(db, f"s{n}@school.se") for n in range(5)]
    for uid in others[:4]:
        aid = attempts.start(db, uid, "practice", NOW)
        attempts.submit(db, aid, uid, NOW)  # everyone else scores 0
    mine = start(student)
    finish(student, db, mine, right=True)
    text = (
        student.page(f"/student/results/{mine}").find("p", class_="comparison").text()
    )
    assert "Not enough results" in text
    aid = attempts.start(db, others[4], "practice", NOW)
    attempts.submit(db, aid, others[4], NOW)
    text = (
        student.page(f"/student/results/{mine}").find("p", class_="comparison").text()
    )
    assert "Average of the others: 0.0 %" in text


@pytest.mark.parametrize("reason", list(eligibility.Reason))
def test_every_reason_has_a_sentence(reason: eligibility.Reason) -> None:
    from zoneinfo import ZoneInfo

    from miquiz.routes.exam import reason_text

    block = eligibility.Block(
        reason, until=NOW, count=1, limit=3, attempt_id=1, attempt_kind="practice"
    )
    found = attempts.Assessment(
        kind="real", stored=None, window=None, decision=eligibility.Allowed()
    )
    text = reason_text(block, found, ZoneInfo("Europe/Stockholm"))
    assert text.endswith(".") and text != "You cannot start this exam now."
    if reason in (eligibility.Reason.COOLDOWN, eligibility.Reason.WINDOW_NOT_OPEN):
        assert "2026-12-10 10:00" in text  # in the school zone


def test_an_exam_with_three_statements_per_question(
    student: Web, db: Connection, active: int
) -> None:
    pid = make(
        db,
        "Short",
        question_count=60,
        statements_per_question=3,
        feedback_level="full",
    )
    default(db, "practice", pid)
    facts = student.page("/student").find("section", id="card-practice").text()
    assert "3 per question" in facts
    aid = start(student)
    found = attempts.items(db, aid)
    for item in found:
        response = student.get(f"/student/attempt/{aid}/q/{item.pos}")
        page = parse(response.text)
        assert len(page.find_all("input", name="s")) == 3
        assert "Keys 1–3" in response.text
        # Nothing on the exam page tells that there are other statements.
        for _, text in item.omitted:
            assert str(render_inline(text)) not in response.text
    bad = htmx(student, f"/student/attempt/{aid}/q/1", {"s": ["E"]})
    assert bad.status_code == 400
    student.post(f"/student/attempt/{aid}/submit")
    result = student.get(f"/student/results/{aid}")
    assert result.status_code == 200
    # A note quotes a statement that was left out, and no raw id is shown.
    assert not re.search(r"\{(KC|QZ)-", result.text)
    quoted = [
        text
        for i in found
        for sid, text in i.omitted
        if i.note and f"{{{sid}}}" in i.note
    ]
    assert quoted
    assert all(f"“{render_inline(text)}”" in result.text for text in quoted)
