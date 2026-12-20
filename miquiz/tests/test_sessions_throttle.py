"""Session storage and expiry, and the three-key login throttle (design §5.4)."""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta

import pytest

from miquiz import sessions, throttle
from miquiz.db import Connection, transaction
from tests.conftest import FROZEN_AT
from tests.factories import make_account, make_attempt, make_bank_version, make_profile

NOW = FROZEN_AT


def new_session(
    db: Connection, user_id: int, at: datetime = NOW
) -> sessions.NewSession:
    with transaction(db):
        return sessions.create(db, user_id, at)


def put_setting(db: Connection, key: str, value: str) -> None:
    with transaction(db):
        db.execute(
            "INSERT OR REPLACE INTO setting (key, value) VALUES (?, ?)", (key, value)
        )


# --- sessions ------------------------------------------------------------------


def test_session_tokens_are_stored_hashed(db: Connection) -> None:
    user = make_account(db, "a@x.se")
    new = new_session(db, user)
    rows = db.execute("SELECT token_hash, csrf FROM session").fetchall()
    assert len(rows) == 1
    assert rows[0]["token_hash"] == hashlib.sha256(new.token.encode()).hexdigest()
    assert new.token not in rows[0]["token_hash"]
    assert len(new.token) >= 40 and rows[0]["csrf"] == new.csrf


def test_lookup_returns_the_user_and_csrf(db: Connection) -> None:
    user = make_account(db, "a@x.se")
    new = new_session(db, user)
    found = sessions.lookup(db, new.token, NOW + timedelta(minutes=1))
    assert found is not None
    assert (found.user.id, found.user.email, found.csrf) == (user, "a@x.se", new.csrf)


def test_unknown_or_empty_token_finds_nothing(db: Connection) -> None:
    assert sessions.lookup(db, "nope", NOW) is None
    assert sessions.lookup(db, "", NOW) is None


def test_idle_expiry_after_12_hours(db: Connection) -> None:
    user = make_account(db, "a@x.se")
    new = new_session(db, user)
    assert sessions.lookup(db, new.token, NOW + timedelta(hours=11, minutes=59))
    later = NOW + timedelta(hours=11, minutes=59) + timedelta(hours=12, minutes=1)
    assert sessions.lookup(db, new.token, later) is None
    assert db.execute("SELECT count(*) FROM session").fetchone()[0] == 0


def test_use_refreshes_the_idle_timer(db: Connection) -> None:
    user = make_account(db, "a@x.se")
    new = new_session(db, user)
    for hours in (10, 20, 30, 40):
        assert sessions.lookup(db, new.token, NOW + timedelta(hours=hours)) is not None


def test_absolute_expiry_after_7_days_even_when_used(db: Connection) -> None:
    user = make_account(db, "a@x.se")
    new = new_session(db, user)
    for step in range(1, 28):  # every 6 hours, up to 6 days 18 hours
        assert sessions.lookup(db, new.token, NOW + timedelta(hours=6 * step))
    assert sessions.lookup(db, new.token, NOW + timedelta(days=7)) is None


def test_timeouts_come_from_settings(db: Connection) -> None:
    put_setting(db, "session_idle_hours", "1")
    put_setting(db, "session_max_days", "2")
    user = make_account(db, "a@x.se")
    new = new_session(db, user)
    assert sessions.lookup(db, new.token, NOW + timedelta(minutes=61)) is None
    other = new_session(db, user)
    t = NOW
    for _ in range(47):  # used every 59 minutes for ~46 hours
        t += timedelta(minutes=59)
        assert sessions.lookup(db, other.token, t) is not None
    assert sessions.lookup(db, other.token, NOW + timedelta(days=2)) is None


def test_an_open_attempt_suspends_the_idle_timeout(db: Connection) -> None:
    user = make_account(db, "a@x.se")
    new = new_session(db, user)
    make_attempt(db, user, make_profile(db, "P"), make_bank_version(db))
    assert sessions.lookup(db, new.token, NOW + timedelta(hours=30)) is not None


def test_inactive_users_lose_their_sessions(db: Connection) -> None:
    user = make_account(db, "a@x.se")
    new = new_session(db, user)
    with transaction(db):
        db.execute("UPDATE user SET status = 'disabled' WHERE id = ?", (user,))
    assert sessions.lookup(db, new.token, NOW) is None


def test_revoke_all_can_keep_the_current_session(db: Connection) -> None:
    user = make_account(db, "a@x.se")
    other_user = make_account(db, "b@x.se")
    keep, drop = new_session(db, user), new_session(db, user)
    theirs = new_session(db, other_user)
    with transaction(db):
        sessions.revoke_all(db, user, keep=keep.token)
    assert sessions.lookup(db, keep.token, NOW) is not None
    assert sessions.lookup(db, drop.token, NOW) is None
    assert sessions.lookup(db, theirs.token, NOW) is not None
    with transaction(db):
        sessions.revoke_all(db, user)
    assert sessions.lookup(db, keep.token, NOW) is None


def test_delete_one_session(db: Connection) -> None:
    user = make_account(db, "a@x.se")
    new = new_session(db, user)
    with transaction(db):
        sessions.delete(db, new.token)
    assert sessions.lookup(db, new.token, NOW) is None


# --- throttle ------------------------------------------------------------------


def fail(db: Connection, email: str, ip: str, n: int, at: datetime = NOW) -> None:
    with transaction(db):
        for _ in range(n):
            throttle.record_failure(db, email, ip, at)


def test_no_failures_no_delay(db: Connection) -> None:
    assert throttle.assess(db, "a@x.se", "10.0.0.1", NOW) == throttle.Decision(
        0.0, None
    )


@pytest.mark.parametrize(
    ("failures", "delay"), [(4, 0.0), (5, 1.0), (6, 2.0), (9, 5.0)]
)
def test_pair_delay_grows_to_5_seconds(
    db: Connection, failures: int, delay: float
) -> None:
    fail(db, "a@x.se", "10.0.0.1", failures)
    decision = throttle.assess(db, "a@x.se", "10.0.0.1", NOW)
    assert decision == throttle.Decision(delay, None)


def test_pair_blocks_after_10_and_the_block_slides(db: Connection) -> None:
    fail(db, "a@x.se", "10.0.0.1", 9, at=NOW)
    fail(db, "a@x.se", "10.0.0.1", 1, at=NOW + timedelta(minutes=5))
    decision = throttle.assess(db, "a@x.se", "10.0.0.1", NOW + timedelta(minutes=5))
    assert decision.blocked_until == NOW + timedelta(minutes=15)
    later = throttle.assess(db, "a@x.se", "10.0.0.1", NOW + timedelta(minutes=15))
    assert later.blocked_until is None  # the first 9 left the window


def test_email_case_does_not_split_the_count(db: Connection) -> None:
    fail(db, "Anna@X.se", "10.0.0.1", 5)
    fail(db, "anna@x.SE", "10.0.0.1", 5)
    assert throttle.assess(db, "ANNA@x.se", "10.0.0.1", NOW).blocked_until is not None


def test_another_ip_is_not_blocked(db: Connection) -> None:
    fail(db, "a@x.se", "10.0.0.1", 10)
    assert throttle.assess(db, "a@x.se", "10.0.0.2", NOW).blocked_until is None


def test_email_across_ips_only_slows(db: Connection) -> None:
    for i in range(25):
        fail(db, "a@x.se", f"10.0.1.{i}", 1)
    decision = throttle.assess(db, "a@x.se", "10.0.2.1", NOW)
    assert decision.blocked_until is None and decision.delay > 0


def test_ip_across_emails_only_slows(db: Connection) -> None:
    for i in range(60):
        fail(db, f"s{i}@x.se", "10.0.0.1", 1)
    decision = throttle.assess(db, "teacher@x.se", "10.0.0.1", NOW)
    assert decision.blocked_until is None and decision.delay > 0
    assert throttle.assess(db, "teacher@x.se", "10.0.0.2", NOW).delay == 0


def test_failures_expire_after_15_minutes(db: Connection) -> None:
    fail(db, "a@x.se", "10.0.0.1", 10)
    assert throttle.assess(db, "a@x.se", "10.0.0.1", NOW + timedelta(minutes=15)) == (
        throttle.Decision(0.0, None)
    )


def test_success_clears_the_pair_only(db: Connection) -> None:
    fail(db, "a@x.se", "10.0.0.1", 10)
    fail(db, "a@x.se", "10.0.0.2", 10)
    with transaction(db):
        throttle.clear_pair(db, "A@x.se", "10.0.0.1")
    assert throttle.assess(db, "a@x.se", "10.0.0.1", NOW).blocked_until is None
    assert throttle.assess(db, "a@x.se", "10.0.0.2", NOW).blocked_until is not None


def test_clear_email_lifts_every_lockout_of_an_account(db: Connection) -> None:
    fail(db, "a@x.se", "10.0.0.1", 10)
    fail(db, "a@x.se", "10.0.0.2", 10)
    fail(db, "b@x.se", "10.0.0.1", 10)
    with transaction(db):
        throttle.clear_email(db, "a@x.se")
    assert throttle.assess(db, "a@x.se", "10.0.0.1", NOW).blocked_until is None
    assert throttle.assess(db, "b@x.se", "10.0.0.1", NOW).blocked_until is not None
