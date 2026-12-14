"""Admin attempts: list, review, force submit, void, raise level, dashboard
alerts and certificate checks over HTTP (design §6.6, §8, §10; MQ11, MQ13)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from miquiz import attempts, certificates, profile_store, settings
from miquiz import bank as bank_module
from miquiz.config import Config
from miquiz.db import Connection, transaction
from miquiz.profiles import Profile
from tests.conftest import FROZEN_AT, SyntheticBank
from tests.factories import make_account
from tests.people_helpers import ACTOR, add_member, audit_rows, make_group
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
        pid = profile_store.create(db, Profile(name=name, kind=kind, **kw), actor_id=ACTOR, now=NOW)  # type: ignore[arg-type]
        settings.put(db, f"default_{kind}_profile_id", pid)
    return pid


def passed_real(db: Connection, uid: int) -> int:
    aid = attempts.start(db, uid, "real", NOW)
    for item in attempts.items(db, aid):
        mask = sum(1 << k for k, s in enumerate(item.statements) if s.correct)
        attempts.save_answer(
            db, aid, uid, item.pos, selected=mask, flagged=False, now=NOW
        )
    attempts.submit(db, aid, uid, NOW)
    return aid


@pytest.fixture
def anna(db: Connection) -> int:
    return make_account(db, "anna@school.se")


def test_the_list_filters_and_links_to_the_review(
    web: Web, db: Connection, active: int, anna: int
) -> None:
    make(db, "P")
    make(db, "R", "real")
    p = attempts.start(db, anna, "practice", NOW)
    attempts.submit(db, p, anna, NOW)
    bo = make_account(db, "bo@school.se")
    attempts.start(db, bo, "real", NOW)
    rows = web.page("/admin/attempts").find("tbody").find_all("tr")
    assert len(rows) == 2
    only_real = web.page("/admin/attempts?kind=real").find("tbody").find_all("tr")
    assert len(only_real) == 1 and "Bo" in only_real[0].text()
    by_name = web.page("/admin/attempts?q=anna").find("tbody").find_all("tr")
    assert len(by_name) == 1
    gid = make_group(db, "3A")
    add_member(db, gid, bo)
    in_group = web.page(f"/admin/attempts?group={gid}").find("tbody").find_all("tr")
    assert len(in_group) == 1
    assert "not a date" in web.get("/admin/attempts?since=yesterday").text
    assert web.page(f"/admin/attempts/{p}").find("h1")


def test_the_review_shows_the_key_whatever_the_level(
    web: Web, db: Connection, active: int, anna: int
) -> None:
    make(db, "P", feedback_level="pass_fail")
    aid = attempts.start(db, anna, "practice", NOW)
    attempts.submit(db, aid, anna, NOW)
    page = web.page(f"/admin/attempts/{aid}")
    assert page.find_all("li", class_="statement-true")
    assert len(page.find_all("article", class_="question-card")) == 4


def test_force_submit_void_and_raise(
    web: Web, db: Connection, active: int, anna: int
) -> None:
    make(db, "P", feedback_level="pass_fail")
    aid = attempts.start(db, anna, "practice", NOW)
    web.post(f"/admin/attempts/{aid}/force-submit")
    a = attempts.get(db, aid)
    assert a is not None and a.submit_reason == "admin"
    web.post(f"/admin/attempts/{aid}/raise", {"level": "full"})
    a = attempts.get(db, aid)
    assert a is not None and a.feedback_level == "full"
    refused = web.post_follow(f"/admin/attempts/{aid}/void", {"reason": ""})
    assert "Give a reason" in refused.text
    web.post(f"/admin/attempts/{aid}/void", {"reason": "Fire alarm"})
    a = attempts.get(db, aid)
    assert a is not None and a.status == "void" and a.void_reason == "Fire alarm"
    for action in ("attempt.force_submit", "attempt.raise_level", "attempt.void"):
        assert len(audit_rows(db, action)) == 1


def test_the_student_page_lists_attempts(
    web: Web, db: Connection, active: int, anna: int
) -> None:
    make(db, "P")
    attempts.start(db, anna, "practice", NOW)
    section = web.page(f"/admin/students/{anna}").find("section", id="attempts")
    assert "In progress" in section.text()


def test_dashboard_alerts_for_attempts(
    web: Web, db: Connection, active: int, anna: int
) -> None:
    make(db, "P", areas=("order-types",))
    make(db, "R", "real", question_count=15, areas=("order-types",))
    p = attempts.start(db, anna, "practice", NOW - timedelta(days=2))
    attempts.submit(db, p, anna, NOW - timedelta(days=2))
    # Untimed, open for 25 hours, and reusing the 4 known practice questions.
    attempts.start(db, anna, "real", NOW - timedelta(hours=25))
    a, b = make_profile_pair(db)
    g1, g2 = make_group(db, "G1"), make_group(db, "G2")
    for g, pid in ((g1, a), (g2, b)):
        add_member(db, g, anna)
        with transaction(db):
            from miquiz import assignments

            assignments.assign(
                db,
                scope="group",
                target_ids=[g],
                kind="practice",
                profile_id=pid,
                actor_id=ACTOR,
                now=NOW,
            )
    alerts = web.page("/admin").find("section", id="alerts").text()
    assert "reused questions" in alerts
    assert "groups with different profiles" in alerts
    assert "open for more than a day" in alerts


def make_profile_pair(db: Connection) -> tuple[int, int]:
    out: list[int] = []
    for name in ("GA", "GB"):
        with transaction(db):
            out.append(
                profile_store.create(
                    db,
                    Profile(name=name, kind="practice", question_count=2),
                    actor_id=ACTOR,
                    now=NOW,
                )
            )
    return out[0], out[1]


def test_students_cannot_reach_admin_attempts(
    client: TestClient, db: Connection, active: int, anna: int
) -> None:
    make(db, "P")
    aid = attempts.start(db, anna, "practice", NOW)
    sign_in(client, "anna@school.se")
    assert client.get("/admin/attempts").status_code == 403
    assert client.get(f"/admin/attempts/{aid}").status_code == 403


# --- certificates (MQ13) ----------------------------------------------------------------------------


def test_certificate_ids_verify_and_tampering_fails() -> None:
    key = b"k" * 32
    cid = certificates.certificate_id(key, 42)
    assert certificates.verify(key, cid) == 42
    assert certificates.verify(key, " " + cid.lower() + " ") == 42
    number, code = cid.split("-")
    assert certificates.verify(key, f"43-{code}") is None
    assert certificates.verify(key, f"{number}-{'A' * 10}") is None
    assert certificates.verify(b"x" * 32, cid) is None
    assert certificates.verify(key, "nonsense") is None


def test_qr_text_is_an_inline_svg() -> None:
    uri = certificates.qr_data_uri("42-K7Q2M4ZP9A")
    assert uri.startswith("data:image/svg+xml;base64,")


def test_verify_page(
    web: Web, db: Connection, active: int, anna: int, app: FastAPI, config: Config
) -> None:
    make(db, "R", "real")
    aid = passed_real(db, anna)
    cid = certificates.certificate_id(config.secret_key_path.read_bytes(), aid)
    page = web.page(f"/admin/attempts/verify?id={cid}").find("main").text()
    assert "Genuine" in page and "Anna" in page
    assert (
        "Not valid"
        in web.page(f"/admin/attempts/verify?id={aid}-AAAAAAAAAA").find("main").text()
    )
    attempts.void(db, aid, "x", actor_id=ACTOR, now=NOW)
    assert (
        "Not valid" in web.page(f"/admin/attempts/verify?id={cid}").find("main").text()
    )


def test_a_certificate_survives_backup_and_restore(
    config: Config, db: Connection, active: int, anna: int, tmp_path: Any
) -> None:
    from miquiz.config import Config as Cfg
    from miquiz.datadir import backup

    make(db, "R", "real")
    aid = passed_real(db, anna)
    cid = certificates.certificate_id(config.secret_key_path.read_bytes(), aid)
    target = backup(config, NOW).path
    restored = Cfg(data_dir=tmp_path / "restored")
    restored.data_dir.mkdir()
    for name in ("miquiz.db", "secret.key", "miquiz.toml"):
        (restored.data_dir / name).write_bytes((target / name).read_bytes())
    from miquiz.db import connect

    conn = connect(restored.db_path)
    try:
        found = certificates.verify(restored.secret_key_path.read_bytes(), cid)
        a = attempts.get(conn, found) if found else None
        assert a is not None and certificates.issuable(a)
    finally:
        conn.close()


# --- a void attempt reads as void (review 2026-12, WP-MQZ04) ----------------------------------


def _student_client(app: FastAPI, email: str) -> TestClient:
    from tests.conftest import ORIGIN

    student = TestClient(app, headers={"Origin": ORIGIN}, follow_redirects=False)
    sign_in(student, email)
    return student


def test_a_voided_pass_reads_void_to_the_student(
    web: Web, db: Connection, active: int, anna: int, app: FastAPI
) -> None:
    make(db, "R", "real")
    aid = passed_real(db, anna)
    attempts.void(db, aid, "fire alarm", actor_id=ACTOR, now=NOW)
    with _student_client(app, "anna@school.se") as student:
        from tests.htmltree import parse

        page = parse(student.get(f"/student/results/{aid}").text)
    verdict = page.find("p", class_="verdict").text()
    assert "Void" in verdict and "Passed" not in verdict
    assert "fire alarm" in page.find("main").text()
    assert page.find_all("a", href=f"/student/results/{aid}/certificate") == []


def test_the_void_form_says_the_student_sees_the_reason(
    web: Web, db: Connection, active: int, anna: int
) -> None:
    make(db, "R", "real")
    aid = passed_real(db, anna)
    form = web.page(f"/admin/attempts/{aid}").find(
        "form", action=f"/admin/attempts/{aid}/void"
    )
    assert "student" in form.text() and "reason" in form.text()


def test_a_void_attempt_offers_no_raise_of_the_feedback_level(
    web: Web, db: Connection, active: int, anna: int
) -> None:
    make(db, "R", "real", feedback_level="pass_fail")
    aid = passed_real(db, anna)
    raise_form = {"action": f"/admin/attempts/{aid}/raise"}
    assert web.page(f"/admin/attempts/{aid}").find_all("form", **raise_form)
    attempts.void(db, aid, "fire alarm", actor_id=ACTOR, now=NOW)
    assert web.page(f"/admin/attempts/{aid}").find_all("form", **raise_form) == []
