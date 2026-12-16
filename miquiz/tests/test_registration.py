"""Self-registration, claiming an account, the settings behind them, and
reading admin-entered local times (design §5.2, §11; workplan MQ7)."""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from miquiz import claims, registration, settings, students, throttle, timefmt
from miquiz.db import Connection, transaction
from miquiz.passwords import verify_password
from miquiz.registration import FormProblem, Refused
from tests.conftest import FROZEN_AT
from tests.factories import make_account, make_user
from tests.people_helpers import (
    ACTOR,
    SECRET,
    add_member,
    audit_rows,
    count,
    groups_of,
    make_group,
)

NOW = FROZEN_AT
GOOD = "a long enough password"


def put(conn: Connection, **values: object) -> None:
    with transaction(conn):
        for key, value in values.items():
            settings.put(conn, key, value)


def user_row(conn: Connection, uid: int) -> dict[str, object]:
    row = conn.execute("SELECT * FROM user WHERE id = ?", (uid,)).fetchone()
    return dict(row)


def register(conn: Connection, **kw: object) -> registration.Registered:
    args: dict[str, object] = {
        "name": "Anna Berg",
        "email": "anna@school.se",
        "password": GOOD,
        "repeat": GOOD,
        "code": "",
        "ip": "10.0.0.9",
        "now": NOW,
    }
    args.update(kw)
    return registration.register(conn, **args)  # type: ignore[arg-type]


# --- settings ------------------------------------------------------------------------------


def test_registration_settings_have_the_design_defaults(db: Connection) -> None:
    assert settings.get(db, "registration_enabled") is False
    assert settings.get(db, "require_reg_code") is True
    assert settings.get(db, "email_allow_list") == []
    assert settings.get(db, "require_approval") is False
    assert settings.get(db, "require_claim_code") is True
    assert settings.get(db, "institution_name") == ""
    assert settings.get(db, "certificate_signer_name") == ""
    assert settings.get(db, "privacy_notice") == ""


def test_save_writes_every_value_and_audits_only_the_changes(db: Connection) -> None:
    with transaction(db):
        changed = settings.save(
            db,
            {"time_zone": "UTC", "registration_enabled": True, "csv_delimiter": ","},
            actor_id=ACTOR,
            now=NOW,
        )
    assert changed == ["registration_enabled"]
    # Saving the default zone still records that an admin chose it (§11).
    assert settings.is_set(db, "time_zone")
    [row] = audit_rows(db, "settings.update")
    assert row["detail"] == {"changed": ["registration_enabled"]}


def test_save_with_no_change_writes_no_audit_row(db: Connection) -> None:
    with transaction(db):
        assert settings.save(db, {"csv_delimiter": ","}, actor_id=ACTOR, now=NOW) == []
    assert audit_rows(db, "settings.update") == []


def test_save_refuses_an_unknown_key(db: Connection) -> None:
    with pytest.raises(KeyError):
        with transaction(db):
            settings.save(db, {"nope": 1}, actor_id=ACTOR, now=NOW)


# --- the allow-list --------------------------------------------------------------------------


def test_parse_allow_list_accepts_domains_and_wildcards() -> None:
    text = " School.SE\n*.uni.example, school.se \n\n"
    assert registration.parse_allow_list(text) == ["school.se", "*.uni.example"]


@pytest.mark.parametrize("bad", ["school", "*school.se", "a@school.se", "sch ool.se"])
def test_parse_allow_list_names_a_bad_entry(bad: str) -> None:
    with pytest.raises(ValueError, match="not a domain"):
        registration.parse_allow_list(bad)


@pytest.mark.parametrize(
    ("email", "allowed"),
    [
        ("a@school.se", True),
        ("a@SCHOOL.se", True),
        ("a@mail.school.se", False),  # exact entry: no subdomains
        ("a@x.uni.example", True),
        ("a@a.b.uni.example", True),
        ("a@uni.example", False),  # "*.uni.example" means subdomains only
        ("a@evilschool.se", False),
        ("a@other.se", False),
    ],
)
def test_domain_allowed(email: str, allowed: bool) -> None:
    entries = ["school.se", "*.uni.example"]
    assert registration.domain_allowed(email, entries) is allowed


def test_an_empty_allow_list_allows_every_domain() -> None:
    assert registration.domain_allowed("a@anything.example", [])


# --- self-registration ------------------------------------------------------------------------


def test_registration_is_refused_while_switched_off(db: Connection) -> None:
    with pytest.raises(FormProblem, match="switched off"):
        register(db)
    assert count(db, "user") == 0


def test_a_registration_code_puts_the_student_in_its_group(db: Connection) -> None:
    gid = make_group(db, "Class 3A", reg_code="SPRING26")
    put(db, registration_enabled=True)
    result = register(db, code=" spring26 ")
    row = user_row(db, result.user_id)
    assert (row["status"], row["role"], row["email"]) == (
        "active",
        "student",
        "anna@school.se",
    )
    assert result.status == "active"
    assert verify_password(GOOD, str(row["password_hash"]))
    assert groups_of(db, result.user_id) == {"Class 3A"}
    [audit] = audit_rows(db, "user.register")
    assert audit["actor_id"] == result.user_id
    assert audit["detail"] == {"status": "active", "group": gid}


@pytest.mark.parametrize("code", ["", "WRONG"])
def test_a_missing_or_unknown_code_is_refused(db: Connection, code: str) -> None:
    make_group(db, "Class 3A", reg_code="SPRING26")
    put(db, registration_enabled=True)
    with pytest.raises(Refused):
        register(db, code=code)
    assert count(db, "user") == 0


def test_without_codes_the_default_group_is_used(db: Connection) -> None:
    gid = make_group(db, "Everyone")
    put(db, registration_enabled=True, require_reg_code=False, default_group_id=gid)
    uid = register(db, code="ignored").user_id
    assert groups_of(db, uid) == {"Everyone"}


def test_without_codes_and_without_a_default_group_no_group(db: Connection) -> None:
    put(db, registration_enabled=True, require_reg_code=False)
    uid = register(db).user_id
    assert groups_of(db, uid) == set()


def test_approval_makes_the_account_pending(db: Connection) -> None:
    put(db, registration_enabled=True, require_reg_code=False, require_approval=True)
    result = register(db)
    assert result.status == "pending"
    assert user_row(db, result.user_id)["status"] == "pending"


@pytest.mark.parametrize(
    ("email", "ok"), [("anna@school.se", True), ("anna@gmail.example", False)]
)
def test_the_allow_list_is_applied(db: Connection, email: str, ok: bool) -> None:
    put(
        db,
        registration_enabled=True,
        require_reg_code=False,
        email_allow_list=["school.se"],
    )
    if ok:
        register(db, email=email)
    else:
        with pytest.raises(Refused):
            register(db, email=email)


def test_an_existing_email_is_refused_and_its_password_kept(db: Connection) -> None:
    uid = make_account(db, "anna@school.se", password="the original pw")
    put(db, registration_enabled=True, require_reg_code=False)
    with pytest.raises(Refused):
        register(db, email="ANNA@school.se")
    assert verify_password("the original pw", str(user_row(db, uid)["password_hash"]))
    assert count(db, "user") == 1


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"name": "  "}, "name"),
        ({"email": "not-an-address"}, "e-mail"),
        ({"repeat": "something else entirely"}, "do not match"),
        ({"password": "short", "repeat": "short"}, "at least 10"),
    ],
)
def test_form_problems_are_specific(
    db: Connection, changes: dict[str, object], message: str
) -> None:
    put(db, registration_enabled=True, require_reg_code=False)
    with pytest.raises(FormProblem, match=message):
        register(db, **changes)


# --- claiming --------------------------------------------------------------------------------


def add_imported(db: Connection, email: str = "bo@school.se") -> tuple[int, str]:
    with transaction(db):
        added = students.add_student(
            db,
            SECRET,
            name="Bo Ek",
            email=email,
            group_ids=[],
            actor_id=ACTOR,
            now=NOW,
        )
    assert added.claim_code is not None
    return added.user_id, added.claim_code


def claim(db: Connection, **kw: object) -> int:
    args: dict[str, object] = {
        "email": "bo@school.se",
        "code": "",
        "password": GOOD,
        "repeat": GOOD,
        "ip": "10.0.0.5",
        "now": NOW,
    }
    args.update(kw)
    return registration.claim(db, SECRET, **args)  # type: ignore[arg-type]


def test_a_claim_with_the_code_activates_the_account(db: Connection) -> None:
    uid, code = add_imported(db)
    assert claim(db, code=code.lower()) == uid
    row = user_row(db, uid)
    assert row["status"] == "active"
    assert row["claim_code_hash"] is None
    assert row["must_change_password"] == 0
    assert verify_password(GOOD, str(row["password_hash"]))
    [audit] = audit_rows(db, "user.claim")
    assert audit["actor_id"] == uid and audit["target"] == f"user:{uid}"


@pytest.mark.parametrize("code", ["", "WRONGCOD"])
def test_a_missing_or_wrong_claim_code_is_refused_and_counted(
    db: Connection, code: str
) -> None:
    uid, _ = add_imported(db)
    with pytest.raises(Refused):
        claim(db, code=code)
    assert user_row(db, uid)["status"] == "unclaimed"
    assert throttle.recent_failures(db, "bo@school.se", NOW) == 1


def test_a_claim_ignores_the_allow_list_and_approval(db: Connection) -> None:
    uid, code = add_imported(db, "bo@elsewhere.example")
    put(db, email_allow_list=["school.se"], require_approval=True)
    claim(db, email="bo@elsewhere.example", code=code)
    assert user_row(db, uid)["status"] == "active"


def test_without_claim_codes_the_email_is_enough(db: Connection) -> None:
    put(db, require_claim_code=False)
    uid = make_user(db, "bo@school.se", status="unclaimed")
    assert claim(db) == uid


@pytest.mark.parametrize("status", ["active", "pending", "disabled"])
def test_only_an_unclaimed_account_can_be_claimed(db: Connection, status: str) -> None:
    put(db, require_claim_code=False)
    make_user(db, "bo@school.se", status=status)
    with pytest.raises(Refused):
        claim(db)


def test_an_unknown_email_is_refused_like_a_wrong_code(db: Connection) -> None:
    with pytest.raises(Refused) as unknown:
        claim(db, email="nobody@school.se", code="ABCDEFGH")
    uid, _ = add_imported(db)
    with pytest.raises(Refused) as wrong:
        claim(db, code="ABCDEFGH")
    assert str(unknown.value) == str(wrong.value)
    assert user_row(db, uid)["status"] == "unclaimed"


def test_an_admin_account_cannot_be_claimed(db: Connection) -> None:
    put(db, require_claim_code=False)
    make_user(db, "bo@school.se", role="admin", status="unclaimed")
    with pytest.raises(Refused):
        claim(db)


def test_a_claim_checks_the_password_before_anything_else(db: Connection) -> None:
    add_imported(db)
    with pytest.raises(FormProblem, match="at least 10"):
        claim(db, password="short", repeat="short", code="whatever")
    assert throttle.recent_failures(db, "bo@school.se", NOW) == 0


def test_a_code_made_for_another_student_does_not_work(db: Connection) -> None:
    add_imported(db, "bo@school.se")
    _, other_code = add_imported(db, "cy@school.se")
    with pytest.raises(Refused):
        claim(db, code=other_code)
    assert claims.verify(SECRET, "cy@school.se", other_code, None) is False


# --- reject --------------------------------------------------------------------------------------


def test_reject_deletes_only_pending_students(db: Connection) -> None:
    pending = make_account(db, "p@school.se", status="pending")
    active = make_account(db, "a@school.se")
    gid = make_group(db, "G")
    add_member(db, gid, pending)
    with transaction(db):
        assert (
            students.reject(db, SECRET, [pending, active], actor_id=ACTOR, now=NOW) == 1
        )
    assert count(db, "user", "id = ?", (pending,)) == 0
    assert count(db, "user", "id = ?", (active,)) == 1
    [row] = audit_rows(db, "user.reject")
    assert row["target"] == f"user:{pending}"
    assert audit_rows(db, "user.delete") == []


# --- local times ----------------------------------------------------------------------------------


STOCKHOLM = ZoneInfo("Europe/Stockholm")


@pytest.mark.parametrize(
    ("text", "utc"),
    [
        # Winter time (UTC+1) the day before the change of 2026-03-29.
        ("2026-03-28T09:00", datetime(2026, 3, 28, 8, 0, tzinfo=UTC)),
        # Summer time (UTC+2) the day after.
        ("2026-03-30T09:00", datetime(2026, 3, 30, 7, 0, tzinfo=UTC)),
        # And back to winter time after 2026-10-25.
        ("2026-10-24T14:30", datetime(2026, 10, 24, 12, 30, tzinfo=UTC)),
        ("2026-10-26T14:30", datetime(2026, 10, 26, 13, 30, tzinfo=UTC)),
    ],
)
def test_a_local_time_is_stored_as_the_right_instant(text: str, utc: datetime) -> None:
    assert timefmt.parse_local_datetime(text, STOCKHOLM) == utc
    assert timefmt.local_input_value(utc, STOCKHOLM) == text


@pytest.mark.parametrize("bad", ["", "2026-13-01T09:00", "tomorrow", "2026-03-28"])
def test_parse_local_datetime_refuses_other_text(bad: str) -> None:
    with pytest.raises(ValueError):
        timefmt.parse_local_datetime(bad, STOCKHOLM)


# --- the switch matrix of workplan MQ7 ----------------------------------------------------------


@pytest.mark.parametrize("enabled", [True, False])
@pytest.mark.parametrize("code_case", ["off", "valid", "invalid"])
@pytest.mark.parametrize("allow", ["empty", "match", "miss"])
@pytest.mark.parametrize("approval", [True, False])
def test_registration_switch_matrix(
    db: Connection, enabled: bool, code_case: str, allow: str, approval: bool
) -> None:
    make_group(db, "G", reg_code="GOODCODE")
    put(
        db,
        registration_enabled=enabled,
        require_reg_code=code_case != "off",
        email_allow_list={"empty": [], "match": ["school.se"], "miss": ["uni.se"]}[
            allow
        ],
        require_approval=approval,
    )
    code = "BADCODE1" if code_case == "invalid" else "GOODCODE"
    if not enabled:
        expected: str | type[Exception] = FormProblem
    elif code_case == "invalid" or allow == "miss":
        expected = Refused
    else:
        expected = "pending" if approval else "active"
    if isinstance(expected, str):
        assert register(db, code=code).status == expected
    else:
        with pytest.raises(expected):
            register(db, code=code)
        assert count(db, "user") == 0


# --- wrong codes are counted (review 2026-12, WP-MQZ03) --------------------------------------


def test_a_wrong_code_is_recorded_as_a_failure_of_the_address(db: Connection) -> None:
    make_group(db, "Class 3A", reg_code="SPRING26")
    put(db, registration_enabled=True)
    with pytest.raises(Refused):
        register(db, code="WRONG123", ip="10.0.0.7")
    rows = db.execute("SELECT email, ip FROM login_failure").fetchall()
    assert [tuple(r) for r in rows] == [(registration.REGISTER_KEY, "10.0.0.7")]


def test_form_mistakes_and_other_refusals_record_nothing(db: Connection) -> None:
    make_group(db, "Class 3A", reg_code="SPRING26")
    put(db, registration_enabled=True)
    with pytest.raises(registration.FormProblem):
        register(db, code="WRONG123", repeat="something else entirely")
    make_account(db, "taken@school.se")
    with pytest.raises(Refused):
        register(db, code="SPRING26", email="taken@school.se")
    assert count(db, "login_failure") == 0
