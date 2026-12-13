"""Statistics, CSV exports, printable reports and certificates over HTTP
(design §10.2–§10.4; workplan MQ12, MQ13)."""

from __future__ import annotations

import csv
import io
from typing import Any

import pytest
from fastapi.testclient import TestClient

from miquiz import attempts, profile_store, settings
from miquiz import bank as bank_module
from miquiz.db import Connection, transaction
from miquiz.profiles import Profile
from tests.conftest import FROZEN_AT, SyntheticBank
from tests.factories import make_account
from tests.people_helpers import ACTOR, add_member, make_group
from tests.test_register_web import settings_form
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


def make(db: Connection, kind: str, **kw: Any) -> int:
    kw.setdefault("question_count", 4)
    with transaction(db):
        pid = profile_store.create(db, Profile(name=f"{kind} exam", kind=kind, **kw), actor_id=ACTOR, now=NOW)  # type: ignore[arg-type]
        settings.put(db, f"default_{kind}_profile_id", pid)
    return pid


def sit(db: Connection, uid: int, kind: str, *, right: bool) -> int:
    aid = attempts.start(db, uid, kind, NOW)  # type: ignore[arg-type]
    for it in attempts.items(db, aid):
        mask = sum(1 << k for k, s in enumerate(it.statements) if s.correct == right)
        attempts.save_answer(
            db, aid, uid, it.pos, selected=mask, flagged=False, now=NOW
        )
    attempts.submit(db, aid, uid, NOW)
    return aid


@pytest.fixture
def cohort(db: Connection, active: int) -> dict[str, int]:
    make(db, "practice")
    make(db, "real")
    gid = make_group(db, "3A")
    ids: dict[str, int] = {"group": gid}
    for n, (email, right) in enumerate(
        (("ann@school.se", True), ("=cmd@school.se", False), ("cy@school.se", False))
    ):
        uid = make_account(db, email)
        ids[email] = uid
        add_member(db, gid, uid)
        ids[f"real{n}"] = sit(db, uid, "real", right=right)
    sit(db, ids["ann@school.se"], "practice", right=True)
    with transaction(db):
        db.execute(
            "UPDATE user SET name = '=HYPERLINK(1)' WHERE email = '=cmd@school.se'"
        )
    return ids


def rows_of(body: bytes, delimiter: str = ",") -> list[list[str]]:
    assert body.startswith(b"\xef\xbb\xbf")
    return list(csv.reader(io.StringIO(body[3:].decode("utf-8")), delimiter=delimiter))


def test_the_statistics_page(web: Web, cohort: dict[str, int]) -> None:
    page = web.page("/admin/statistics")
    figures = page.find("ul", class_="figures").text()
    assert "3 Attempts" in figures and "33.3 % Pass rate" in figures
    assert page.find_all("svg", class_="chart")
    assert (
        len(page.find("table", class_="item-table").find("tbody").find_all("tr")) >= 4
    )
    practice = (
        web.page("/admin/statistics?kind=practice").find("ul", class_="figures").text()
    )
    assert "1 Attempts" in practice
    grouped = web.page(f"/admin/statistics?group={cohort['group']}")
    assert "Progress of 3A" in grouped.find("main").text()


def test_statistics_survive_odd_filters(web: Web, cohort: dict[str, int]) -> None:
    page = web.get("/admin/statistics?profile=abc&kind=weird&group=-1&since=nope")
    assert page.status_code == 200 and "not a date" in page.text


def test_attempts_csv(web: Web, cohort: dict[str, int]) -> None:
    response = web.get("/admin/reports/attempts.csv")
    assert response.headers["content-type"].startswith("text/csv")
    assert 'filename="attempts.csv"' in response.headers["content-disposition"]
    rows = rows_of(response.content)
    assert rows[0][:4] == ["attempt_id", "student", "email", "profile"]
    assert any(h.startswith("area: ") for h in rows[0])
    assert len(rows) == 4  # three real attempts
    names = {r[1] for r in rows[1:]}
    assert "'=HYPERLINK(1)" in names  # formula guard
    assert "'=cmd@school.se" in {r[2] for r in rows[1:]}


def test_students_csv_with_the_semicolon_setting(
    web: Web, db: Connection, cohort: dict[str, int]
) -> None:
    with transaction(db):
        settings.put(db, "csv_delimiter", ";")
    rows = rows_of(web.get("/admin/reports/students.csv").content, ";")
    assert rows[0] == [
        "name",
        "email",
        "status",
        "groups",
        "practice_attempts",
        "best_practice_percent",
        "real_attempts",
        "real_result",
    ]
    by_email = {r[1]: r for r in rows[1:]}
    assert by_email["ann@school.se"][4:] == ["1", "100.0", "1", "passed"]
    assert by_email["cy@school.se"][7] == "failed"


def test_items_csv(web: Web, cohort: dict[str, int]) -> None:
    rows = rows_of(web.get("/admin/reports/items.csv").content)
    assert rows[0][:5] == ["question_id", "area", "n", "facility", "discrimination"]
    assert len(rows) > 1 and len(rows[1]) == len(rows[0])


def test_void_attempts_are_left_out_of_reports(
    web: Web, db: Connection, cohort: dict[str, int]
) -> None:
    attempts.void(db, cohort["real0"], "x", actor_id=ACTOR, now=NOW)
    assert len(rows_of(web.get("/admin/reports/attempts.csv").content)) == 3


def test_printable_group_and_student_reports(web: Web, cohort: dict[str, int]) -> None:
    report = (
        web.page(f"/admin/reports/print?group={cohort['group']}").find("main").text()
    )
    assert "3A" in report and "Results" in report and "Not passed" in report
    student = (
        web.page(f"/admin/students/{cohort['cy@school.se']}/report").find("main").text()
    )
    assert "Every attempt" in student and "chapters to re-read" in student
    assert web.get("/admin/students/999/report").status_code == 404


def test_the_reports_page_links_keep_the_selection(
    web: Web, cohort: dict[str, int]
) -> None:
    page = web.page(f"/admin/reports?kind=both&group={cohort['group']}")
    hrefs = [a.get("href") or "" for a in page.find("main").find_all("a")]
    assert any(
        h.startswith("/admin/reports/attempts.csv?") and "kind=both" in h for h in hrefs
    )


def test_certificates_for_passed_real_exams_only(
    client: TestClient, db: Connection, cohort: dict[str, int]
) -> None:
    with transaction(db):
        settings.put(db, "institution_name", "Lake School")
        settings.put(db, "certificate_signer_name", "Dr. Ada Example")
    ann = Web(client, sign_in(client, "ann@school.se"))
    certificate_page = ann.page(f"/student/results/{cohort['real0']}/certificate")
    page = certificate_page.find("main")
    text = page.text()
    assert "This certifies that" in text and "Ann" in text
    assert "Dr. Ada Example" in text and "Lake School" in text
    qr = page.find("img", class_="certificate-qr")
    qr_src = qr.get("src")
    assert qr_src is not None
    assert qr_src.startswith("data:image/svg+xml;base64,")
    ornament = page.find("img", class_="certificate-ornament")
    assert ornament.get("alt") == ""
    ornament_src = ornament.get("src")
    assert ornament_src is not None
    frame = client.get(ornament_src)
    assert frame.status_code == 200
    assert frame.headers["content-type"].startswith("image/svg+xml")
    assert "Save as PDF" in text
    assert (
        ann.get(f"/student/results/{cohort['real1']}/certificate").status_code == 404
    )  # not hers
    result = ann.page(f"/student/results/{cohort['real0']}")
    assert result.find_all("a", href=f"/student/results/{cohort['real0']}/certificate")
    attempts.void(db, cohort["real0"], "x", actor_id=ACTOR, now=NOW)
    assert ann.get(f"/student/results/{cohort['real0']}/certificate").status_code == 404


def test_certificate_frame_setting_changes_existing_certificate(
    web: Web, client: TestClient, db: Connection, cohort: dict[str, int]
) -> None:
    page = web.page("/admin/settings")
    assert "selected" in page.find("option", value="old_fashioned").attrs
    for style in ("modern", "old_fashioned"):
        web.post_follow("/admin/settings", settings_form(certificate_frame_style=style))
        assert settings.get(db, "certificate_frame_style") == style
        assert (
            "selected" in web.page("/admin/settings").find("option", value=style).attrs
        )
        student = Web(client, sign_in(client, "ann@school.se"))
        certificate = student.page(f"/student/results/{cohort['real0']}/certificate")
        article = certificate.find("article", class_="certificate")
        assert ("certificate-modern" in article.classes) == (style == "modern")
        assert bool(article.find_all("img", class_="certificate-ornament")) == (
            style == "old_fashioned"
        )
        assert (
            article.find("img", class_="certificate-qr")
            .attr("src")
            .startswith("data:image/svg+xml;base64,")
        )
        web = Web(client, sign_in(client, "teacher@school.se"))


def test_no_certificate_for_a_failed_exam(
    client: TestClient, cohort: dict[str, int]
) -> None:
    cy = Web(client, sign_in(client, "cy@school.se"))
    assert cy.get(f"/student/results/{cohort['real2']}/certificate").status_code == 404


def test_students_cannot_reach_statistics_or_reports(
    client: TestClient, cohort: dict[str, int]
) -> None:
    sign_in(client, "cy@school.se")
    for path in (
        "/admin/statistics",
        "/admin/reports",
        "/admin/reports/attempts.csv",
        "/admin/reports/print",
    ):
        assert client.get(path).status_code == 403, path


# --- one meaning of "real result" (review 2026-12, WP-MQZ02) ---------------------------------


def test_a_pass_then_a_failed_retake_reads_passed_everywhere(
    web: Web, db: Connection, active: int
) -> None:
    from miquiz import stats, students

    make(db, "real", max_retries=2, lock_after_pass=False)
    uid = make_account(db, "ann@school.se")
    gid = make_group(db, "3A")
    add_member(db, gid, uid)
    sit(db, uid, "real", right=True)
    sit(db, uid, "real", right=False)
    csv_row = rows_of(web.get("/admin/reports/students.csv").content)[1]
    listed = students.list_students(db, students.Filters(q="ann"))[0][0]
    progress = stats.group_progress(db, gid)[0]
    assert (csv_row[6], csv_row[7]) == ("2", "passed")
    assert (listed.real_result, progress.real_result, progress.real_count) == (
        "passed",
        "passed",
        2,
    )


def test_an_open_real_attempt_reads_in_progress_and_is_not_counted(
    web: Web, db: Connection, active: int
) -> None:
    from miquiz import stats, students

    make(db, "real")
    uid = make_account(db, "ann@school.se")
    gid = make_group(db, "3A")
    add_member(db, gid, uid)
    attempts.start(db, uid, "real", NOW)
    csv_row = rows_of(web.get("/admin/reports/students.csv").content)[1]
    listed = students.list_students(db, students.Filters(q="ann"))[0][0]
    progress = stats.group_progress(db, gid)[0]
    assert (csv_row[6], csv_row[7]) == ("0", "in progress")
    assert (listed.real_result, progress.real_result, progress.real_count) == (
        "in progress",
        "in progress",
        0,
    )


def test_items_csv_keeps_statement_columns_when_some_were_not_shown(
    web: Web, db: Connection, active: int
) -> None:
    make(db, "real", statements_per_question=3)
    aid = sit(db, make_account(db, "dan@school.se"), "real", right=True)
    header, *rows = rows_of(web.get("/admin/reports/items.csv").content)
    by_id = {r[0]: dict(zip(header, r, strict=True)) for r in rows}
    for it in attempts.items(db, aid):
        row = by_id[it.question_id]
        correct = {s.statement_id[-1]: s.correct for s in it.statements}
        for k in "12345":
            expected = {None: "", True: "true", False: "false"}[correct.get(k)]
            assert row[f"statement_{k}_correct"] == expected
    assert web.get("/admin/statistics").status_code == 200
