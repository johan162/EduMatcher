"""Admin accounts: list, add, reset, disable, enable, with protection for
yourself and the last admin (design §5.3, §10.1)."""

from __future__ import annotations

import pytest

from miquiz import admins, sessions, throttle
from miquiz.admins import AdminError
from miquiz.db import Connection, transaction
from miquiz.passwords import verify_password
from tests.conftest import FROZEN_AT
from tests.factories import PASSWORD, make_account, make_user
from tests.people_helpers import all_audit_text, audit_rows, count

NOW = FROZEN_AT


@pytest.fixture
def me(db: Connection) -> int:
    return make_account(db, "me@school.se", role="admin")


@pytest.fixture
def other(db: Connection) -> int:
    return make_account(db, "other@school.se", role="admin")


def status_of(db: Connection, user_id: int) -> str:
    return str(
        db.execute("SELECT status FROM user WHERE id = ?", (user_id,)).fetchone()[0]
    )


# --- list -------------------------------------------------------------------------------------


def test_list_shows_admins_only_with_their_status(
    db: Connection, me: int, other: int
) -> None:
    make_user(db, "student@school.se")
    with transaction(db):
        db.execute("UPDATE user SET status = 'disabled' WHERE id = ?", (other,))
    listed = admins.list_admins(db)
    assert [(a.email, a.status, a.is_last_active) for a in listed] == [
        ("me@school.se", "active", True),
        ("other@school.se", "disabled", False),
    ]


def test_the_last_active_admin_is_flagged_only_when_there_is_one(
    db: Connection, me: int, other: int
) -> None:
    assert [a.is_last_active for a in admins.list_admins(db)] == [False, False]


# --- add ----------------------------------------------------------------------------------------


def add(db: Connection, me: int, **kw: str) -> admins.NewAdmin:
    args = {"name": "Second Teacher", "email": "second@school.se", **kw}
    with transaction(db):
        return admins.add_admin(db, actor_id=me, now=NOW, **args)


def test_a_new_admin_gets_a_temporary_password_and_must_change_it(
    db: Connection, me: int
) -> None:
    new = add(db, me)
    assert len(new.password) == 12
    row = db.execute(
        "SELECT role, status, must_change_password, password_hash, created_by FROM user WHERE id = ?",
        (new.user_id,),
    ).fetchone()
    assert (
        row["role"],
        row["status"],
        row["must_change_password"],
        row["created_by"],
    ) == ("admin", "active", 1, me)
    assert verify_password(new.password, row["password_hash"])


def test_the_admin_may_choose_the_temporary_password(db: Connection, me: int) -> None:
    new = add(db, me, password="a chosen temporary pw")
    assert new.password == "a chosen temporary pw"


@pytest.mark.parametrize(
    ("kw", "match"),
    [
        ({"name": ""}, "name"),
        ({"email": "nope"}, "e-mail"),
        ({"email": ""}, "e-mail"),
        ({"password": "short"}, "at least 10"),
        ({"password": "second@school.se"}, "e-mail"),
    ],
)
def test_bad_input_is_refused_and_writes_nothing(
    db: Connection, me: int, kw: dict[str, str], match: str
) -> None:
    before = count(db, "user")
    with pytest.raises(AdminError, match=match):
        add(db, me, **kw)
    assert count(db, "user") == before and count(db, "audit") == 0


def test_an_existing_email_is_refused_whatever_its_role(
    db: Connection, me: int
) -> None:
    make_user(db, "student@school.se")
    for email in ("STUDENT@school.se", "me@school.se"):
        with pytest.raises(AdminError, match="already"):
            add(db, me, email=email)


def test_adding_an_admin_is_audited_without_the_password(
    db: Connection, me: int
) -> None:
    new = add(db, me)
    [row] = audit_rows(db, "user.create")
    assert (row["actor_id"], row["target"], row["detail"]) == (
        me,
        f"user:{new.user_id}",
        {"role": "admin"},
    )
    assert new.password not in all_audit_text(
        db
    ) and "second@school.se" not in all_audit_text(db)


# --- reset --------------------------------------------------------------------------------------------


def test_reset_works_on_another_admin_and_ends_their_sessions(
    db: Connection, me: int, other: int
) -> None:
    with transaction(db):
        session = sessions.create(db, other, NOW)
        for _ in range(10):
            throttle.record_failure(db, "other@school.se", "10.0.0.1", NOW)
        issued = admins.reset_admin_password(db, other, actor_id=me, now=NOW)
    assert len(issued.password) == 12 and issued.email == "other@school.se"
    assert sessions.lookup(db, session.token, NOW) is None
    assert throttle.recent_failures(db, "other@school.se", NOW) == 0
    row = db.execute(
        "SELECT must_change_password, password_hash FROM user WHERE id = ?", (other,)
    ).fetchone()
    assert row[0] == 1 and verify_password(issued.password, row[1])


def test_an_admin_cannot_reset_themselves_from_the_page(
    db: Connection, me: int
) -> None:
    # They change their own password on the change-password page, with the old one.
    with pytest.raises(AdminError, match="your own"):
        with transaction(db):
            admins.reset_admin_password(db, me, actor_id=me, now=NOW)


def test_reset_refuses_students_and_unknown_ids(db: Connection, me: int) -> None:
    student = make_user(db, "s@school.se")
    for bad in (student, 999):
        with pytest.raises(AdminError, match="no such admin"):
            with transaction(db):
                admins.reset_admin_password(db, bad, actor_id=me, now=NOW)


def test_a_disabled_admin_stays_disabled_after_a_reset(
    db: Connection, me: int, other: int
) -> None:
    with transaction(db):
        admins.set_admin_enabled(db, other, enabled=False, actor_id=me, now=NOW)
        admins.reset_admin_password(db, other, actor_id=me, now=NOW)
    assert status_of(db, other) == "disabled"


# --- disable and enable ---------------------------------------------------------------------------------


def test_disable_another_admin(db: Connection, me: int, other: int) -> None:
    with transaction(db):
        session = sessions.create(db, other, NOW)
        admins.set_admin_enabled(db, other, enabled=False, actor_id=me, now=NOW)
    assert (
        status_of(db, other) == "disabled"
        and sessions.lookup(db, session.token, NOW) is None
    )
    assert audit_rows(db, "user.disable")[0]["target"] == f"user:{other}"


def test_enable_brings_them_back(db: Connection, me: int, other: int) -> None:
    with transaction(db):
        admins.set_admin_enabled(db, other, enabled=False, actor_id=me, now=NOW)
        admins.set_admin_enabled(db, other, enabled=True, actor_id=me, now=NOW)
    assert status_of(db, other) == "active" and len(audit_rows(db, "user.enable")) == 1


def test_you_cannot_disable_yourself(db: Connection, me: int, other: int) -> None:
    with pytest.raises(AdminError, match="yourself"):
        with transaction(db):
            admins.set_admin_enabled(db, me, enabled=False, actor_id=me, now=NOW)
    assert status_of(db, me) == "active"


def test_you_cannot_disable_the_last_active_admin(
    db: Connection, me: int, other: int
) -> None:
    with transaction(db):
        admins.set_admin_enabled(db, other, enabled=False, actor_id=me, now=NOW)
    # `me` is now the only active admin. Another admin id as actor must still be refused.
    ghost = make_account(db, "ghost@school.se", role="admin")
    with transaction(db):
        db.execute("UPDATE user SET status = 'disabled' WHERE id = ?", (ghost,))
    with pytest.raises(AdminError, match="last"):
        with transaction(db):
            admins.set_admin_enabled(db, me, enabled=False, actor_id=ghost, now=NOW)
    assert status_of(db, me) == "active"


def test_disabling_a_disabled_or_enabling_an_enabled_admin_is_a_no_op(
    db: Connection, me: int, other: int
) -> None:
    with transaction(db):
        admins.set_admin_enabled(db, other, enabled=True, actor_id=me, now=NOW)
        admins.set_admin_enabled(db, other, enabled=False, actor_id=me, now=NOW)
        admins.set_admin_enabled(db, other, enabled=False, actor_id=me, now=NOW)
    assert (
        len(audit_rows(db, "user.disable")) == 1 and audit_rows(db, "user.enable") == []
    )


def test_set_enabled_refuses_students_and_unknown_ids(db: Connection, me: int) -> None:
    student = make_user(db, "s@school.se")
    for bad in (student, 999):
        with pytest.raises(AdminError, match="no such admin"):
            with transaction(db):
                admins.set_admin_enabled(db, bad, enabled=False, actor_id=me, now=NOW)


def test_the_last_admin_rule_counts_only_active_admins(
    db: Connection, me: int, other: int
) -> None:
    third = make_account(db, "third@school.se", role="admin")
    with transaction(db):
        admins.set_admin_enabled(
            db, third, enabled=False, actor_id=me, now=NOW
        )  # two active remain
        admins.set_admin_enabled(
            db, other, enabled=False, actor_id=me, now=NOW
        )  # one active remains: me
    with pytest.raises(AdminError):
        with transaction(db):
            admins.set_admin_enabled(db, me, enabled=False, actor_id=other, now=NOW)


def test_the_new_admin_can_sign_in_with_the_temporary_password(
    db: Connection, me: int
) -> None:
    new = add(db, me)
    user = db.execute(
        "SELECT password_hash FROM user WHERE id = ?", (new.user_id,)
    ).fetchone()
    assert verify_password(new.password, user[0]) and not verify_password(
        PASSWORD, user[0]
    )
