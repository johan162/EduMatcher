"""Reading the audit log and scrubbing it when a student is deleted
(design §5.4, §9)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest

from miquiz import audit
from miquiz.audit import Person
from miquiz.db import Connection, transaction
from tests.conftest import FROZEN_AT
from tests.factories import make_account, make_user
from tests.people_helpers import SECRET, all_audit_text, make_group, put_audit

NOW = FROZEN_AT


def raw(conn: Connection, audit_id: int) -> tuple[str | None, str]:
    row = conn.execute(
        "SELECT target, detail_json FROM audit WHERE id = ?", (audit_id,)
    ).fetchone()
    return row["target"], row["detail_json"]


# --- the token ----------------------------------------------------------------------------


def test_the_token_is_stable_per_person_and_not_the_email() -> None:
    a = audit.redaction_token(SECRET, "anna@school.se")
    assert a == audit.redaction_token(
        SECRET, "ANNA@School.se "
    )  # same person, however typed
    assert a != audit.redaction_token(SECRET, "bo@school.se")
    assert a != audit.redaction_token(
        b"z" * 32, "anna@school.se"
    )  # keyed: not a plain hash
    assert (
        a.startswith("deleted:") and "anna" not in a and len(a) == len("deleted:") + 12
    )


# --- the scrub -------------------------------------------------------------------------------


ANNA = Person(email="anna@school.se", name="Anna Andersson")


def test_email_and_name_are_replaced_in_any_letter_case(db: Connection) -> None:
    token = audit.redaction_token(SECRET, ANNA.email)
    a = put_audit(
        db,
        target="user:5",
        detail={"email": "anna@school.se", "name": "Anna Andersson"},
    )
    b = put_audit(
        db,
        detail={"note": "Reset for ANNA@SCHOOL.SE by Teacher; anna andersson called"},
    )
    with transaction(db):
        changed = audit.scrub(db, [ANNA], SECRET)
    assert changed == 2
    assert json.loads(raw(db, a)[1]) == {"email": token, "name": token}
    assert json.loads(raw(db, b)[1]) == {
        "note": f"Reset for {token} by Teacher; {token} called"
    }
    assert (
        raw(db, a)[0] == "user:5"
    )  # the id stays: with no user left behind it names nobody


def test_nested_values_and_escaped_unicode_are_found(db: Connection) -> None:
    asa = Person(email="asa@skola.se", name="Åsa Öberg")
    token = audit.redaction_token(SECRET, asa.email)
    rid = put_audit(
        db,
        detail='{"who": {"names": ["\\u00c5sa \\u00d6berg", "x"], "n": 3}, "mail": ["ASA@skola.se"]}',
    )
    with transaction(db):
        audit.scrub(db, [asa], SECRET)
    assert json.loads(raw(db, rid)[1]) == {
        "who": {"names": [token, "x"], "n": 3},
        "mail": [token],
    }


def test_text_that_is_not_json_is_scrubbed_too(db: Connection) -> None:
    rid = put_audit(db, detail="old format: anna@school.se was imported")
    with transaction(db):
        audit.scrub(db, [ANNA], SECRET)
    assert "anna" not in raw(db, rid)[1].lower()


def test_the_target_is_scrubbed_if_it_holds_an_address(db: Connection) -> None:
    rid = put_audit(db, target="user:anna@school.se")
    with transaction(db):
        audit.scrub(db, [ANNA], SECRET)
    assert "anna" not in (raw(db, rid)[0] or "").lower()


def test_other_people_and_longer_words_are_left_alone(db: Connection) -> None:
    ann = Person(email="ann@school.se", name="Ann")
    keep = [
        put_audit(db, detail={"email": "bo@school.se", "name": "Bo Berg"}),
        put_audit(db, detail={"note": "Annual report; annabelle@school.se; Joanna"}),
        put_audit(
            db, action="group.create", target="group:1", detail={"name": "Class 1"}
        ),
    ]
    before = [raw(db, i) for i in keep]
    with transaction(db):
        assert audit.scrub(db, [ann], SECRET) == 0
    assert [raw(db, i) for i in keep] == before


def test_every_deleted_person_gets_their_own_token(db: Connection) -> None:
    bo = Person(email="bo@school.se", name="Bo Berg")
    rid = put_audit(
        db, detail={"a": "anna@school.se", "b": "bo@school.se", "c": "Bo Berg"}
    )
    with transaction(db):
        audit.scrub(db, [ANNA, bo], SECRET)
    detail = json.loads(raw(db, rid)[1])
    assert detail["a"] == audit.redaction_token(SECRET, ANNA.email)
    assert detail["b"] == detail["c"] == audit.redaction_token(SECRET, bo.email)


def test_only_the_text_changes_not_who_did_what_when(db: Connection) -> None:
    rid = put_audit(
        db, actor_id=3, action="user.reset_password", detail={"email": "anna@school.se"}
    )
    before = dict(
        db.execute(
            "SELECT at, actor_id, action FROM audit WHERE id = ?", (rid,)
        ).fetchone()
    )
    with transaction(db):
        audit.scrub(db, [ANNA], SECRET)
    assert (
        dict(
            db.execute(
                "SELECT at, actor_id, action FROM audit WHERE id = ?", (rid,)
            ).fetchone()
        )
        == before
    )


def test_regex_characters_in_a_name_are_taken_literally(db: Connection) -> None:
    odd = Person(email="x@school.se", name="A.* (B)+")
    rid = put_audit(db, detail={"note": "A.* (B)+ and Aaaa Bbb"})
    with transaction(db):
        audit.scrub(db, [odd], SECRET)
    assert json.loads(raw(db, rid)[1])["note"].endswith("and Aaaa Bbb")
    assert "A.*" not in raw(db, rid)[1]


def test_scrubbing_nobody_is_a_no_op(db: Connection) -> None:
    put_audit(db, detail={"email": "anna@school.se"})
    with transaction(db):
        assert audit.scrub(db, [], SECRET) == 0
    assert "anna@school.se" in all_audit_text(db)


def test_a_large_log_is_scrubbed_in_one_pass(db: Connection) -> None:
    with transaction(db):
        for i in range(2000):
            db.execute(
                "INSERT INTO audit (at, actor_id, action, target, detail_json) VALUES ('x', 1, 'a', ?, ?)",
                (f"user:{i}", json.dumps({"email": f"s{i}@school.se"})),
            )
    people = [
        Person(email=f"s{i}@school.se", name=f"Student Number{i}")
        for i in range(0, 2000, 4)
    ]
    with transaction(db):
        assert audit.scrub(db, people, SECRET) == 500
    assert "s0@school.se" not in all_audit_text(
        db
    ) and "s1@school.se" in all_audit_text(db)


# --- reading the log ------------------------------------------------------------------------------------


def seed(db: Connection) -> dict[str, int]:
    admin = make_account(db, "teacher@school.se", role="admin")
    other = make_account(db, "second@school.se", role="admin")
    student = make_user(db, "anna@school.se")
    group = make_group(db, "Class 1")
    ids = {
        "a": put_audit(
            db,
            actor_id=admin,
            action="user.create",
            target=f"user:{student}",
            at=NOW - timedelta(days=2),
        ),
        "b": put_audit(
            db,
            actor_id=other,
            action="group.create",
            target=f"group:{group}",
            at=NOW - timedelta(hours=5),
        ),
        "c": put_audit(
            db,
            actor_id=None,
            action="bank.upload",
            target="bank_version:1",
            at=NOW - timedelta(hours=1),
        ),
        "d": put_audit(
            db,
            actor_id=admin,
            action="user.reset_password",
            target=f"user:{student}",
            at=NOW,
        ),
    }
    ids.update(admin=admin, other=other, student=student, group=group)
    return ids


def test_newest_first_with_readable_labels(db: Connection) -> None:
    ids = seed(db)
    entries, page = audit.list_entries(db)
    assert [e.id for e in entries] == [ids["d"], ids["c"], ids["b"], ids["a"]]
    assert page.total == 4
    d, c = entries[0], entries[1]
    assert (
        d.actor_label == "Teacher (teacher@school.se)"
        and d.target_label == "anna (anna@school.se)"
    )
    assert (
        c.actor_label == "system / command line" and c.target_label == "bank_version:1"
    )
    assert entries[2].target_label == "Class 1"


def test_a_deleted_actor_or_target_is_labelled_not_guessed(db: Connection) -> None:
    ids = seed(db)
    with transaction(db):
        db.execute("DELETE FROM user WHERE id = ?", (ids["student"],))
        db.execute("DELETE FROM user WHERE id = ?", (ids["other"],))
        db.execute("DELETE FROM grp WHERE id = ?", (ids["group"],))
    by_id = {e.id: e for e in audit.list_entries(db)[0]}
    assert by_id[ids["d"]].target_label == f"deleted user #{ids['student']}"
    assert by_id[ids["b"]].actor_label == f"deleted user #{ids['other']}"
    assert by_id[ids["b"]].target_label == f"deleted group #{ids['group']}"


def test_filter_by_actor_action_and_dates(db: Connection) -> None:
    ids = seed(db)
    only_admin = audit.list_entries(db, actor_id=ids["admin"])[0]
    assert {e.id for e in only_admin} == {ids["a"], ids["d"]}
    users_only = audit.list_entries(db, action="user.create")[0]
    assert [e.id for e in users_only] == [ids["a"]]
    system = audit.list_entries(db, actor_id=0)[0]  # 0 means "no actor"
    assert [e.id for e in system] == [ids["c"]]
    window = audit.list_entries(db, since=NOW - timedelta(hours=6), until=NOW)[0]
    assert {e.id for e in window} == {ids["b"], ids["c"]}  # until is exclusive


def test_action_prefix_filter_groups_related_actions(db: Connection) -> None:
    ids = seed(db)
    entries = audit.list_entries(db, action="user.")[0]
    assert {e.id for e in entries} == {ids["a"], ids["d"]}


def test_actions_present_lists_each_once_sorted(db: Connection) -> None:
    seed(db)
    assert audit.actions_present(db) == [
        "bank.upload",
        "group.create",
        "user.create",
        "user.reset_password",
    ]


def test_paging(db: Connection) -> None:
    with transaction(db):
        for i in range(120):
            db.execute(
                "INSERT INTO audit (at, actor_id, action, target, detail_json) VALUES (?, NULL, 'x', NULL, '{}')",
                ((NOW + timedelta(seconds=i)).strftime("%Y-%m-%dT%H:%M:%S.000000Z"),),
            )
    first, p1 = audit.list_entries(db, page=1)
    third, p3 = audit.list_entries(db, page=3)
    assert (len(first), len(third), p1.pages, p3.page) == (50, 20, 3, 3)
    assert audit.list_entries(db, page=99)[1].page == 3  # clamped


def test_detail_is_parsed_and_bad_json_is_kept_as_text(db: Connection) -> None:
    ok = put_audit(db, detail={"n": 1})
    bad = put_audit(db, detail="not json")
    by_id = {e.id: e for e in audit.list_entries(db)[0]}
    assert by_id[ok].detail == {"n": 1} and by_id[bad].detail == "not json"
    assert by_id[ok].at == datetime.fromisoformat(
        "2026-12-10T09:00:00+00:00"
    ).astimezone(UTC)


def test_filters_use_parameters_not_string_building(db: Connection) -> None:
    seed(db)
    assert audit.list_entries(db, action="x' OR '1'='1")[0] == []
    assert audit.list_entries(db, action="%")[0] == []  # LIKE wildcards are literal


@pytest.mark.parametrize("page", [0, -5])
def test_odd_page_numbers_show_the_first_page(db: Connection, page: int) -> None:
    seed(db)
    assert audit.list_entries(db, page=page)[1].page == 1


def test_scrubbing_thousands_of_people_over_a_big_log_stays_fast(
    db: Connection,
) -> None:
    # A bulk delete at the end of a course: 3,000 students and 30,000 log rows,
    # of which 3,000 (one in ten) still hold an address, as foreign rows might.
    import time

    with transaction(db):
        for i in range(30000):
            detail = (
                {"email": f"s{i // 10}@school.se", "n": i} if i % 10 == 0 else {"n": i}
            )
            db.execute(
                "INSERT INTO audit (at, actor_id, action, target, detail_json) VALUES ('x', 1, 'a', ?, ?)",
                (f"user:{i}", json.dumps(detail)),
            )
    people = [
        Person(email=f"s{i}@school.se", name=f"Student{i} Family{i}")
        for i in range(3000)
    ]
    started = time.perf_counter()
    with transaction(db):
        changed = audit.scrub(db, people, SECRET)
    elapsed = time.perf_counter() - started
    assert changed == 3000
    assert elapsed < 5, f"scrub took {elapsed:.1f}s"
    assert "@school.se" not in all_audit_text(db)


def test_the_worst_case_every_row_with_an_address_is_still_bounded(
    db: Connection,
) -> None:
    import time

    with transaction(db):
        for i in range(6000):
            db.execute(
                "INSERT INTO audit (at, actor_id, action, target, detail_json) VALUES ('x', 1, 'a', NULL, ?)",
                (json.dumps({"email": f"s{i % 1000}@school.se"}),),
            )
    people = [Person(email=f"s{i}@school.se", name=f"N{i} F{i}") for i in range(1000)]
    started = time.perf_counter()
    with transaction(db):
        assert audit.scrub(db, people, SECRET) == 6000
    assert time.perf_counter() - started < 5


def test_a_name_with_no_word_characters_is_still_scrubbed(db: Connection) -> None:
    odd = Person(email="x@school.se", name="***")
    rid = put_audit(db, detail={"note": "called *** yesterday"})
    with transaction(db):
        audit.scrub(db, [odd], SECRET)
    assert "***" not in raw(db, rid)[1]
