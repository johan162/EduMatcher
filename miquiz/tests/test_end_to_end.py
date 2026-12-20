"""One course from start to finish, entirely over HTTP (workplan MQ14).

The admin imports the bank, opens self-registration, creates a group with a
registration code, a practice and a real profile, and assigns both to the
group. A student registers with the code, practises, fails the real exam,
is held back by the cooldown, waits it out, passes and opens the
certificate. The admin then verifies the certificate and exports the
reports. Only the answer key is read from the database, to play the student.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from miquiz import attempts, certificates
from miquiz.config import Config
from miquiz.db import Connection
from tests.clocks import FrozenClock
from tests.conftest import ORIGIN, SyntheticBank
from tests.webhelpers import Web, sign_in

PASSWORD = "a long enough password"


def located(response: Any, pattern: str) -> int:
    assert response.status_code == 303, (response.status_code, response.text[:300])
    found = re.search(pattern, response.headers["location"])
    assert found, response.headers["location"]
    return int(found[1])


def profile_form(name: str, kind: str, **extra: str) -> dict[str, Any]:
    form: dict[str, Any] = {
        "name": name,
        "description": "",
        "quota": "none",
        "question_count": "6",
        "difficulties": ["Easy", "Medium", "Hard"],
        "sources": ["quiz", "knowledge_check"],
        "numerical": "include",
        "time_limit_minutes": "30",
        "pass_percent": "70",
        "score_floor": "per_question",
        "feedback_level": "per_area",
        "full_detail_attempts": "0",
    }
    form.update(extra)
    return form


def answer_all(student: Web, db: Connection, aid: int, *, right: bool) -> None:
    """Answer every question through the form, as the key says (or the opposite)."""
    for item in attempts.items(db, aid):
        letters = [
            attempts.LETTERS[k]
            for k, s in enumerate(item.statements)
            if s.correct == right
        ]
        response = student.post(
            f"/student/attempt/{aid}/q/{item.pos}", {"s": letters, "go": "next"}
        )
        assert response.status_code == 303


def sit(student: Web, db: Connection, kind: str, *, right: bool) -> int:
    aid = located(student.post(f"/student/start/{kind}"), r"/student/attempt/(\d+)")
    answer_all(student, db, aid, right=right)
    review = student.page(f"/student/attempt/{aid}/review").find("main").text()
    # A wrong answer is the complement of the key, which is empty for a
    # question whose statements are all true: that one stays unanswered.
    assert ("6 of 6 questions answered" in review) or not right
    done = student.post(f"/student/attempt/{aid}/submit")
    assert done.headers["location"] == f"/student/results/{aid}"
    return aid


@pytest.fixture
def second_client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app, headers={"Origin": ORIGIN}, follow_redirects=False) as c:
        yield c


def test_a_whole_course(
    web: Web,
    second_client: TestClient,
    db: Connection,
    bank: SyntheticBank,
    frozen_clock: FrozenClock,
    config: Config,
) -> None:
    # --- the admin prepares the course -------------------------------------------------
    upload = web.post(
        "/admin/bank/upload",
        {"activate": "on"},
        files={
            "questions": ("questions.json", bank.questions_path.read_bytes()),
            "answers": ("answers.json", bank.answers_path.read_bytes()),
        },
    )
    assert upload.status_code == 303
    saved = web.post(
        "/admin/settings",
        {
            "time_zone": "Europe/Stockholm",
            "session_idle_hours": "12",
            "session_max_days": "7",
            "csv_delimiter": ",",
            "institution_name": "Lake School",
            "certificate_frame_style": "old_fashioned",
            "registration_enabled": "on",
            "require_reg_code": "on",
            "require_claim_code": "on",
            "comparison": "none",
        },
    )
    assert saved.status_code == 303, saved.text[:500]
    gid = located(web.post("/admin/groups/new", {"name": "3A"}), r"/admin/groups/(\d+)")
    web.post(f"/admin/groups/{gid}/code", {"mode": "set", "code": "Autumn-26"})
    practice = located(
        web.post(
            "/admin/profiles/new?kind=practice",
            profile_form("Week 1", "practice", practice_limit="0"),
        ),
        r"/admin/profiles/(\d+)",
    )
    real = located(
        web.post(
            "/admin/profiles/new?kind=real",
            profile_form(
                "Final",
                "real",
                max_retries="2",
                cooldown_hours="24",
                prerequisite_practice_profile_id=str(practice),
                min_practice_attempts="1",
                lock_after_pass="on",
            ),
        ),
        r"/admin/profiles/(\d+)",
    )
    for kind, pid in (("practice", practice), ("real", real)):
        assigned = web.post(
            f"/admin/groups/{gid}/assign", {"kind": kind, "profile_id": str(pid)}
        )
        assert assigned.status_code == 303

    # --- a student registers with the group's code ---------------------------------------
    page = second_client.get("/register")
    token = re.search(r'name="csrf_token" value="([^"]+)"', page.text)
    assert token
    registered = second_client.post(
        "/register",
        data={
            "csrf_token": token[1],
            "name": "Rut Berg",
            "email": "rut@school.se",
            "reg_code": "autumn-26",
            "password": PASSWORD,
            "repeat": PASSWORD,
        },
    )
    assert registered.status_code == 303, registered.text[:500]
    student = Web(second_client, sign_in(second_client, "rut@school.se", PASSWORD))
    members = web.page(f"/admin/groups/{gid}").find("main").text()
    assert "Rut Berg" in members

    # The real exam needs one practice attempt first.
    home = student.page("/student").find("section", id="card-real").text()
    assert "practice" in home.lower()
    assert not student.page("/student").find_all("form", action="/student/start/real")

    # --- practice, then a failed real exam -----------------------------------------------------
    sit(student, db, "practice", right=True)
    failed = sit(student, db, "real", right=False)
    verdict = student.page(f"/student/results/{failed}").find("p", id="verdict")
    assert "not passed" in verdict.text().lower()
    assert student.get(f"/student/results/{failed}/certificate").status_code == 404
    card = student.page("/student").find("section", id="card-real").text()
    assert "Final" in card
    assert not student.page("/student").find_all("form", action="/student/start/real")

    # --- the cooldown passes; both sign in again --------------------------------------------
    frozen_clock.advance(hours=25)
    student = Web(second_client, sign_in(second_client, "rut@school.se", PASSWORD))
    passed = sit(student, db, "real", right=True)
    result = student.page(f"/student/results/{passed}")
    assert "passed" in result.find("p", id="verdict").text().lower()
    certificate = student.page(f"/student/results/{passed}/certificate")
    text = certificate.find("main").text()
    assert "This certifies that" in text and "Rut Berg" in text and "Final" in text
    cid = certificates.certificate_id(config.secret_key_path.read_bytes(), passed)
    assert cid in text
    # Passed and locked: no third real attempt.
    assert not student.page("/student").find_all("form", action="/student/start/real")

    # --- the admin checks and exports ---------------------------------------------------------
    admin = Web(web.client, sign_in(web.client, "teacher@school.se"))
    assert "Genuine" in admin.page(f"/admin/attempts/verify?id={cid}").text()
    listed = admin.page(f"/admin/attempts?group={gid}").find("tbody").find_all("tr")
    assert len(listed) == 3
    export = admin.get(f"/admin/reports/attempts.csv?group={gid}")
    rows = list(csv.reader(io.StringIO(export.content[3:].decode("utf-8"))))
    assert len(rows) == 3  # header + the two real attempts (practice is filtered out)
    students_csv = admin.get("/admin/reports/students.csv")
    by_email = {
        r[1]: r
        for r in csv.reader(io.StringIO(students_csv.content[3:].decode("utf-8")))
    }
    assert by_email["rut@school.se"][4:] == ["1", "100.0", "2", "passed"]
    report = admin.page(f"/admin/reports/print?group={gid}").find("main").text()
    assert "3A" in report and "Rut Berg" in report
    stats = admin.page("/admin/statistics").find("ul", class_="figures").text()
    assert "2 Attempts" in stats and "50.0 % Pass rate" in stats
