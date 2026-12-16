"""The question-bank pages, the profile editor, assignments, grants and
defaults over HTTP (design §6.1–§6.4, §10.1; workplan MQ8)."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from typing import Any

import pytest
from fastapi.testclient import TestClient

from miquiz import assignments, profile_store, settings
from miquiz import bank as bank_module
from miquiz.db import Connection, transaction
from miquiz.profiles import Profile
from tests.conftest import FROZEN_AT, SyntheticBank
from tests.factories import (
    make_account,
    make_attempt,
    make_bank_version,
    make_profile,
)
from tests.htmltree import parse
from tests.people_helpers import ACTOR, add_member, audit_rows, count, make_group
from tests.webhelpers import Web, alerts_on, sign_in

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
    kw.setdefault("question_count", 10)
    with transaction(db):
        return profile_store.create(
            db, Profile(name=name, kind=kind, **kw), actor_id=ACTOR, now=NOW  # type: ignore[arg-type]
        )


def files(
    synthetic: SyntheticBank, *, questions: bytes | None = None
) -> dict[str, Any]:
    return {
        "questions": (
            "questions.json",
            questions or synthetic.questions_path.read_bytes(),
            "application/json",
        ),
        "answers": (
            "answers.json",
            synthetic.answers_path.read_bytes(),
            "application/json",
        ),
    }


def editor_form(**changes: str | list[str]) -> dict[str, Any]:
    form: dict[str, Any] = {
        "name": "Week 1",
        "description": "",
        "quota": "none",
        "question_count": "10",
        "statements_per_question": "5",
        "difficulties": ["Easy", "Medium", "Hard"],
        "sources": ["quiz", "knowledge_check"],
        "numerical": "include",
        "time_limit_minutes": "",
        "pass_percent": "70",
        "score_floor": "per_question",
        "feedback_level": "per_area",
        "full_detail_attempts": "0",
        "practice_limit": "0",
    }
    form.update(changes)
    return form


def real_form(**changes: str | list[str]) -> dict[str, Any]:
    form = editor_form(name="Final", **changes)
    del form["practice_limit"]
    form.update(
        {
            "max_retries": "1",
            "cooldown_hours": "0",
            "prerequisite_practice_profile_id": "",
            "min_practice_attempts": "0",
            "lock_after_pass": "on",
        }
    )
    form.update(changes)
    return form


# --- the question bank ------------------------------------------------------------------------


def encrypt_answers(answers: bytes, password: str) -> bytes:
    with tempfile.TemporaryDirectory(prefix="miquiz-test-gpg-") as home:
        try:
            return subprocess.run(
                [
                    "gpg",
                    "--no-options",
                    "--homedir",
                    home,
                    "--batch",
                    "--yes",
                    "--no-symkey-cache",
                    "--pinentry-mode",
                    "loopback",
                    "--passphrase-fd",
                    "0",
                    "--symmetric",
                    "--output",
                    "-",
                ],
                input=password.encode() + b"\n" + answers,
                capture_output=True,
                check=True,
            ).stdout
        finally:
            subprocess.run(
                ["gpgconf", "--homedir", home, "--kill", "gpg-agent"],
                capture_output=True,
                check=True,
            )


def test_upload_stores_and_activates_a_bank(
    web: Web, db: Connection, bank: SyntheticBank
) -> None:
    response = web.post("/admin/bank/upload", {"activate": "on"}, files=files(bank))
    assert response.status_code == 303
    page = web.follow(response)
    assert "activated" in page.text
    assert bank_module.active_version(db) is not None
    listing = web.page("/admin/bank")
    assert "60" in listing.find("table").text()


def test_bank_upload_form_works_without_javascript(web: Web) -> None:
    page = web.page("/admin/bank")
    answer_file = page.find("input", name="answers")
    assert ".gpg" in answer_file.attr("accept")
    field = page.find("div", data_bank_passphrase=True)
    assert not field.has("hidden")
    password = field.find("input", name="answers_passphrase")
    assert password.attr("type") == "password"
    assert not password.has("required")


@pytest.mark.skipif(
    not shutil.which("gpg") or not shutil.which("gpgconf"),
    reason="GnuPG is not installed",
)
def test_encrypted_upload_is_decrypted_and_stored(
    web: Web, db: Connection, bank: SyntheticBank
) -> None:
    password = "test password"
    answers = bank.answers_path.read_bytes()
    encrypted = encrypt_answers(answers, password)
    upload = files(bank)
    upload["answers"] = ("answers.json.gpg", encrypted, "application/octet-stream")
    response = web.post(
        "/admin/bank/upload",
        {"activate": "on", "answers_passphrase": password},
        files=upload,
    )
    assert response.status_code == 303
    version = bank_module.active_version(db)
    assert version is not None
    assert version.answers_json == answers.decode()
    assert password not in response.text


@pytest.mark.skipif(
    not shutil.which("gpg") or not shutil.which("gpgconf"),
    reason="GnuPG is not installed",
)
def test_wrong_password_does_not_store_or_activate_a_bank(
    web: Web, db: Connection, bank: SyntheticBank, active: int
) -> None:
    encrypted = encrypt_answers(bank.answers_path.read_bytes(), "correct password")
    upload = files(bank)
    upload["answers"] = ("answers.json.gpg", encrypted, "application/octet-stream")
    password = "wrong password"
    response = web.post(
        "/admin/bank/upload",
        {"activate": "on", "answers_passphrase": password},
        files=upload,
    )
    assert response.status_code == 400
    assert "decrypt" in response.text.lower()
    assert password not in response.text
    version = bank_module.active_version(db)
    assert version is not None and version.id == active
    assert count(db, "bank_version") == 1


@pytest.mark.skipif(
    not shutil.which("gpg") or not shutil.which("gpgconf"),
    reason="GnuPG is not installed",
)
def test_encrypted_answers_cannot_expand_past_the_size_limit(
    web: Web, db: Connection, bank: SyntheticBank
) -> None:
    plaintext = bank.answers_path.read_bytes() + b" " * bank_module.MAX_FILE_BYTES
    encrypted = encrypt_answers(plaintext, "test password")
    upload = files(bank)
    upload["answers"] = ("answers.json.gpg", encrypted, "application/octet-stream")
    response = web.post(
        "/admin/bank/upload", {"answers_passphrase": "test password"}, files=upload
    )
    assert response.status_code == 400
    assert "5 MB" in response.text
    assert count(db, "bank_version") == 0


def test_encrypted_upload_requires_a_password(
    web: Web, db: Connection, bank: SyntheticBank
) -> None:
    upload = files(bank)
    upload["answers"] = ("answers.json.gpg", b"encrypted", "application/octet-stream")
    response = web.post("/admin/bank/upload", files=upload)
    assert response.status_code == 400
    assert "passphrase" in response.text.lower()
    assert count(db, "bank_version") == 0


@pytest.mark.skipif(
    not shutil.which("gpg") or not shutil.which("gpgconf"),
    reason="GnuPG is not installed",
)
def test_invalid_encrypted_file_does_not_expose_input_or_change_active_bank(
    web: Web,
    db: Connection,
    bank: SyntheticBank,
    active: int,
    caplog: pytest.LogCaptureFixture,
) -> None:
    password = "private passphrase"
    payload = b"private answer data, not ciphertext"
    upload = files(bank)
    upload["answers"] = ("answers.GPG", payload, "application/octet-stream")
    response = web.post(
        "/admin/bank/upload",
        {"activate": "on", "answers_passphrase": password},
        files=upload,
    )
    assert response.status_code == 400
    assert "decrypt" in response.text.lower()
    assert password not in response.text and password not in caplog.text
    assert payload.decode() not in response.text and payload.decode() not in caplog.text
    version = bank_module.active_version(db)
    assert version is not None and version.id == active
    assert count(db, "bank_version") == 1


@pytest.mark.parametrize("password", ["line\nbreak", "line\rbreak", "null\0byte"])
def test_encrypted_upload_rejects_invalid_passphrases(
    web: Web, db: Connection, bank: SyntheticBank, password: str
) -> None:
    upload = files(bank)
    upload["answers"] = ("answers.gpg", b"encrypted", "application/octet-stream")
    response = web.post(
        "/admin/bank/upload", {"answers_passphrase": password}, files=upload
    )
    assert response.status_code == 400
    assert "one line" in response.text
    assert count(db, "bank_version") == 0


def test_missing_gnupg_is_reported_without_storing_a_bank(
    web: Web, db: Connection, bank: SyntheticBank, monkeypatch: pytest.MonkeyPatch
) -> None:
    def missing(*args: Any, **kwargs: Any) -> None:
        raise FileNotFoundError("gpg unavailable")

    monkeypatch.setattr("miquiz.routes.admin_bank.subprocess.run", missing)
    upload = files(bank)
    upload["answers"] = ("answers.json.gpg", b"encrypted", "application/octet-stream")
    response = web.post(
        "/admin/bank/upload", {"answers_passphrase": "test password"}, files=upload
    )
    assert response.status_code == 400
    assert "GnuPG is not installed" in response.text
    assert count(db, "bank_version") == 0


def test_upload_lists_every_problem_with_rule_and_question(
    web: Web, db: Connection, bank: SyntheticBank
) -> None:
    doc = json.loads(bank.questions_path.read_text())
    doc["questions"][1]["id"] = doc["questions"][0]["id"]
    response = web.post(
        "/admin/bank/upload", files=files(bank, questions=json.dumps(doc).encode())
    )
    assert response.status_code == 400
    text = parse(response.text).find("main").text()
    assert "duplicate-question" in text and "QZ-01-01" in text
    assert count(db, "bank_version") == 0


def test_uploading_the_same_pair_again_creates_nothing(
    web: Web, db: Connection, bank: SyntheticBank, active: int
) -> None:
    page = web.post_follow("/admin/bank/upload", files=files(bank))
    assert "already" in page.text
    assert count(db, "bank_version") == 1


def test_activation_that_breaks_a_profile_asks_first(
    web: Web, db: Connection, bank: SyntheticBank, active: int
) -> None:
    doc = json.loads(bank.questions_path.read_text())
    doc["questions"] = [q for q in doc["questions"] if q["area"] == "order-types"]
    keep = {q["id"] for q in doc["questions"]}
    answers = json.loads(bank.answers_path.read_text())
    answers["answers"] = [a for a in answers["answers"] if a["question_id"] in keep]
    small = bank_module.import_bank(
        db,
        json.dumps(doc).encode(),
        json.dumps(answers).encode(),
        now=NOW,
        uploaded_by=None,
    ).version_id
    big = make(db, "Big", question_count=20)
    with transaction(db):
        settings.put(db, "default_practice_profile_id", big)
    ask = web.post(f"/admin/bank/{small}/activate")
    assert ask.status_code == 200
    assert "Big" in parse(ask.text).find("main").text()
    assert bank_module.active_version(db).id == active  # type: ignore[union-attr]
    done = web.post(f"/admin/bank/{small}/activate", {"confirm": "yes"})
    assert done.status_code == 303
    assert bank_module.active_version(db).id == small  # type: ignore[union-attr]
    dashboard = web.page("/admin").find("section", id="alerts").text()
    assert "Big" in dashboard


def test_an_unused_version_can_be_deleted(
    web: Web, db: Connection, active: int
) -> None:
    spare = make_bank_version(db, "a" * 64)
    listing = web.page("/admin/bank")
    assert listing.find_all("a", href=f"/admin/bank/{spare}/delete")
    assert not listing.find_all("a", href=f"/admin/bank/{active}/delete")
    web.page(f"/admin/bank/{spare}/delete").find("input", name="confirm")
    assert web.post(f"/admin/bank/{spare}/delete").status_code == 400  # not confirmed
    assert count(db, "bank_version") == 2

    page = web.post_follow(f"/admin/bank/{spare}/delete", {"confirm": "yes"})
    assert f"Version {spare} is deleted." in page.text
    assert [v.id for v in bank_module.list_versions(db)] == [active]
    [row] = audit_rows(db, "bank.delete")
    assert row["target"] == f"bank_version:{spare}"
    gone = web.post(f"/admin/bank/{spare}/delete", {"confirm": "yes"})
    assert gone.status_code == 404
    assert web.get(f"/admin/bank/{spare}/delete").status_code == 404


@pytest.mark.parametrize("status", ["in_progress", "submitted", "void"])
def test_a_version_an_exam_used_is_kept(
    web: Web, db: Connection, active: int, status: str
) -> None:
    used = make_bank_version(db, "b" * 64)
    student = make_account(db, "s@school.se")
    make_attempt(db, student, make_profile(db, "P"), used, status=status)
    assert not web.page("/admin/bank").find_all("a", href=f"/admin/bank/{used}/delete")
    page = web.page(f"/admin/bank/{used}/delete").find("main")
    assert "1 exam was drawn" in page.text() and not page.find_all("form")
    page_text = web.post_follow(f"/admin/bank/{used}/delete", {"confirm": "yes"}).text
    assert "was not deleted" in page_text
    assert count(db, "bank_version") == 2


def test_the_active_version_is_kept(web: Web, db: Connection, active: int) -> None:
    page = web.post_follow(f"/admin/bank/{active}/delete", {"confirm": "yes"})
    assert "Activate another version first" in page.text
    assert count(db, "bank_version") == 1


def test_the_bank_browser_shows_the_key_to_admins(web: Web, active: int) -> None:
    page = web.page(f"/admin/bank/{active}?area=order-types&difficulty=Easy")
    text = page.find("main").text()
    assert "QZ-01-01" in text and "Why QZ-01-01-1 is true." in text
    assert "BM-" not in text  # another area
    assert page.find_all("li", class_="statement-true")


def test_a_student_cannot_reach_the_bank_or_profiles(
    client: TestClient, db: Connection, active: int
) -> None:
    make_account(db, "s@school.se")
    sign_in(client, "s@school.se")
    for path in ("/admin/bank", f"/admin/bank/{active}", "/admin/profiles"):
        assert client.get(path).status_code == 403, path


# --- profiles -------------------------------------------------------------------------------------


def test_create_a_practice_profile(web: Web, db: Connection, active: int) -> None:
    response = web.post(
        "/admin/profiles/new?kind=practice", editor_form(areas=["order-types"])
    )
    assert response.status_code == 303
    [stored] = profile_store.all_profiles(db)
    assert stored.profile.areas == ("order-types",)
    assert "Week 1" in web.page("/admin/profiles").find("table").text()


def test_the_editor_refuses_an_unsatisfiable_profile(
    web: Web, db: Connection, active: int
) -> None:
    response = web.post(
        "/admin/profiles/new?kind=practice", editor_form(question_count="61")
    )
    assert response.status_code == 400
    assert "only 60" in response.text
    assert count(db, "profile") == 0


def test_the_editor_reports_a_bad_mix(web: Web, active: int) -> None:
    response = web.post(
        "/admin/profiles/new?kind=practice",
        editor_form(
            **{"quota": "mix", "mix.Easy": "50", "mix.Medium": "20", "mix.Hard": "0"}
        ),
    )
    assert response.status_code == 400
    assert "sum to 100" in response.text


def test_per_area_counts(web: Web, db: Connection, active: int) -> None:
    web.post(
        "/admin/profiles/new?kind=practice",
        editor_form(
            **{
                "quota": "per_area",
                "count.order-types": "3",
                "count.book-matching": "2",
            }
        ),
    )
    [stored] = profile_store.all_profiles(db)
    assert stored.profile.per_area_counts == {"book-matching": 2, "order-types": 3}
    assert stored.profile.effective_count == 5


def test_the_live_pool_check(web: Web, active: int) -> None:
    fragment = web.post(
        "/admin/profiles/check?kind=practice",
        editor_form(areas=["order-types"], difficulties=["Easy"]),
    )
    assert fragment.status_code == 200
    text = parse(fragment.text).text()
    assert "5 questions match" in text
    bad = web.post(
        "/admin/profiles/check?kind=practice", editor_form(question_count="61")
    )
    assert "only 60" in bad.text
    unnamed = web.post("/admin/profiles/check?kind=practice", editor_form(name=""))
    assert "questions match" in unnamed.text and "Name" not in unnamed.text


def test_a_real_profile_with_a_minimum_needs_a_prerequisite(
    web: Web, db: Connection, active: int
) -> None:
    response = web.post(
        "/admin/profiles/new?kind=real", real_form(min_practice_attempts="2")
    )
    assert response.status_code == 400
    assert "prerequisite" in response.text
    practice = make(db, "Practice A")
    ok = web.post(
        "/admin/profiles/new?kind=real",
        real_form(
            min_practice_attempts="2", prerequisite_practice_profile_id=str(practice)
        ),
    )
    assert ok.status_code == 303


def test_edit_shows_the_exhaustion_warning(
    web: Web, db: Connection, active: int
) -> None:
    practice = make(db, "P", areas=("order-types",))
    real = make(db, "R", "real", question_count=12, areas=("order-types",))
    with transaction(db):
        settings.put(db, "default_practice_profile_id", practice)
    page = web.page(f"/admin/profiles/{real}")
    assert "may have seen 15 of the 15" in page.find("main").text()


def test_edit_updates_and_archive_needs_no_uses(
    web: Web, db: Connection, active: int
) -> None:
    pid = make(db, "P")
    response = web.post(f"/admin/profiles/{pid}", editor_form(name="Renamed"))
    assert response.status_code == 303
    assert profile_store.get(db, pid).name == "Renamed"  # type: ignore[union-attr]
    gid = make_group(db, "3A")
    with transaction(db):
        assignments.assign(
            db,
            scope="group",
            target_ids=[gid],
            kind="practice",
            profile_id=pid,
            actor_id=ACTOR,
            now=NOW,
        )
    refused = web.post_follow(f"/admin/profiles/{pid}/archive")
    assert "3A" in refused.text
    with transaction(db):
        assignments.unassign(
            db, scope="group", target_id=gid, kind="practice", actor_id=ACTOR, now=NOW
        )
    web.post(f"/admin/profiles/{pid}/archive")
    assert profile_store.get(db, pid).archived  # type: ignore[union-attr]
    web.post(f"/admin/profiles/{pid}/unarchive")
    assert not profile_store.get(db, pid).archived  # type: ignore[union-attr]


# --- assignments, grants and defaults ------------------------------------------------------------


def test_assign_a_group_with_a_window_in_the_school_zone(
    web: Web, db: Connection, active: int
) -> None:
    with transaction(db):
        settings.put(db, "time_zone", "Europe/Stockholm")
    real = make(db, "Final", "real")
    gid = make_group(db, "3A")
    response = web.post(
        f"/admin/groups/{gid}/assign",
        {
            "kind": "real",
            "profile_id": str(real),
            "opens_at": "2026-12-14T09:00",
            "closes_at": "2026-12-14T11:00",
        },
    )
    assert response.status_code == 303
    [row] = assignments.of_target(db, "group", gid)
    assert row.opens_at is not None and row.opens_at.hour == 8  # 09:00 CET is 08:00 UTC
    page = web.page(f"/admin/groups/{gid}").find("main").text()
    assert "Final" in page and "2026-12-14 09:00" in page and "Europe/Stockholm" in page
    web.post(f"/admin/groups/{gid}/unassign", {"kind": "real"})
    assert assignments.of_target(db, "group", gid) == []


def test_a_bad_window_is_refused_with_a_message(
    web: Web, db: Connection, active: int
) -> None:
    real = make(db, "Final", "real")
    gid = make_group(db, "3A")
    page = web.post_follow(
        f"/admin/groups/{gid}/assign",
        {
            "kind": "real",
            "profile_id": str(real),
            "opens_at": "2026-12-14T11:00",
            "closes_at": "2026-12-14T09:00",
        },
    )
    assert ("alert-bad", "The window must open before it closes.") in alerts_on(
        parse(page.text)
    )


def test_student_page_shows_resolution_conflicts_and_progress(
    web: Web, db: Connection, active: int
) -> None:
    a, b = make(db, "A"), make(db, "B")
    real = make(
        db, "R", "real", min_practice_attempts=2, prerequisite_practice_profile_id=a
    )
    uid = make_account(db, "s@school.se")
    g1, g2 = make_group(db, "G1"), make_group(db, "G2")
    add_member(db, g1, uid)
    add_member(db, g2, uid)
    with transaction(db):
        assignments.assign(
            db,
            scope="group",
            target_ids=[g1],
            kind="practice",
            profile_id=a,
            actor_id=ACTOR,
            now=NOW,
        )
        assignments.assign(
            db,
            scope="group",
            target_ids=[g2],
            kind="practice",
            profile_id=b,
            actor_id=ACTOR,
            now=NOW,
        )
        settings.put(db, "default_real_profile_id", real)
    section = web.page(f"/admin/students/{uid}").find("section", id="profiles").text()
    assert "conflict" in section.lower()
    assert "default" in section.lower()
    assert "0 of 2" in section


def test_the_origin_badge_keeps_the_group_name_as_written(
    web: Web, db: Connection, active: int
) -> None:
    p = make(db, "P")
    uid = make_account(db, "s@school.se")
    gid = make_group(db, "Class 3A")
    add_member(db, gid, uid)
    with transaction(db):
        assignments.assign(
            db,
            scope="group",
            target_ids=[gid],
            kind="practice",
            profile_id=p,
            actor_id=ACTOR,
            now=NOW,
        )
    section = web.page(f"/admin/students/{uid}").find("section", id="profiles")
    badges = [b.text() for b in section.find_all("span", class_="badge")]
    assert "Group Class 3A" in badges  # Jinja's capitalize gave "Group class 3a"
    used = web.page(f"/admin/profiles/{p}").find("main").text()
    assert "Assigned to the group Class 3A (practice)" in used


def test_assign_and_grant_on_the_student_page(
    web: Web, db: Connection, active: int
) -> None:
    p = make(db, "P")
    uid = make_account(db, "s@school.se")
    web.post(
        f"/admin/students/{uid}/assign", {"kind": "practice", "profile_id": str(p)}
    )
    res = assignments.resolve(db, uid, "practice")
    assert res is not None and res.origin == "student"
    web.post(
        f"/admin/students/{uid}/grant",
        {"profile_id": str(p), "extra": "2", "reason": "ill"},
    )
    assert [g.extra for g in assignments.grants_for(db, uid)] == [2]
    assert (
        "ill"
        in web.page(f"/admin/students/{uid}").find("section", id="profiles").text()
    )


def test_bulk_assign_and_grant(web: Web, db: Connection, active: int) -> None:
    real = make(db, "R", "real")
    a, b = make_account(db, "a@school.se"), make_account(db, "b@school.se")
    ids = [str(a), str(b)]
    step = web.post("/admin/students/bulk", {"action": "assign_real", "ids": ids})
    assert step.status_code == 200 and 'name="profile_id"' in step.text
    web.post(
        "/admin/students/bulk/assign",
        {"kind": "real", "profile_id": str(real), "ids": ids},
    )
    assert all(assignments.resolve(db, u, "real") is not None for u in (a, b))
    step = web.post("/admin/students/bulk", {"action": "grant", "ids": ids})
    assert step.status_code == 200
    web.post(
        "/admin/students/bulk/grant",
        {"profile_id": str(real), "extra": "1", "ids": ids},
    )
    assert len(audit_rows(db, "grant.create")) == 2


def test_default_profiles_in_settings(web: Web, db: Connection, active: int) -> None:
    practice, real = make(db, "P"), make(db, "R", "real")
    from tests.test_register_web import settings_form

    web.post(
        "/admin/settings",
        settings_form(
            default_practice_profile_id=str(practice), default_real_profile_id=str(real)
        ),
    )
    assert settings.get(db, "default_practice_profile_id") == practice
    assert settings.get(db, "default_real_profile_id") == real
    wrong = web.post(
        "/admin/settings", settings_form(default_practice_profile_id=str(real))
    )
    assert wrong.status_code == 400 and "practice profile" in wrong.text


def test_a_bank_file_over_its_limit_is_named_not_a_bare_413(
    web: Web, db: Connection, bank: SyntheticBank
) -> None:
    big = bank.questions_path.read_bytes() + b" " * (5 * 1024 * 1024 + 100_000)
    answers = bank.answers_path.read_bytes() + b" " * 1_000_000
    response = web.post(
        "/admin/bank/upload",
        files={
            "questions": ("questions.json", big, "application/json"),
            "answers": ("answers.json", answers, "application/json"),
        },
    )
    assert response.status_code == 400
    text = parse(response.text).find("main").text()
    assert "questions.json is larger than the 5 MB limit" in text
    assert count(db, "bank_version") == 0


def test_the_editor_saves_statements_per_question(
    web: Web, db: Connection, active: int
) -> None:
    web.post_follow(
        "/admin/profiles/new?kind=practice", editor_form(statements_per_question="3")
    )
    [stored] = profile_store.all_profiles(db)
    assert stored.profile.statements_per_question == 3
    page = web.get(f"/admin/profiles/{stored.id}").text
    assert '<option value="3" selected>3</option>' in page
    # a refused form keeps the choice
    refused = web.post(
        f"/admin/profiles/{stored.id}",
        editor_form(statements_per_question="4", pass_percent="0"),
    )
    assert refused.status_code == 400
    assert '<option value="4" selected>4</option>' in refused.text
    refused = web.post(
        f"/admin/profiles/{stored.id}", editor_form(statements_per_question="2")
    )
    assert refused.status_code == 400
    assert "Statements per question" in refused.text
