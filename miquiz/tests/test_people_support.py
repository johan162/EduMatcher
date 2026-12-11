"""Small supporting pieces for the people pages: fold(), claim codes, paging,
one-shot peek, failure counts and settings helpers."""

from __future__ import annotations

import re
from datetime import timedelta

import pytest

from miquiz import claims, settings, throttle
from miquiz.config import Config
from miquiz.datadir import read_secret
from miquiz.db import Connection, transaction
from miquiz.oneshot import OneShotStore
from miquiz.paging import Page, paginate
from tests.conftest import FROZEN_AT
from tests.people_helpers import add_setting

NOW = FROZEN_AT
SECRET = b"k" * 32


# --- fold() in SQL ----------------------------------------------------------------------


def test_fold_is_unicode_case_insensitive(db: Connection) -> None:
    assert db.execute("SELECT fold('ÅSA Öberg')").fetchone()[0] == "åsa öberg"
    assert db.execute("SELECT fold('Straße')").fetchone()[0] == "strasse"
    assert db.execute("SELECT fold(NULL)").fetchone()[0] is None


def test_substring_search_with_fold_finds_swedish_names(db: Connection) -> None:
    with transaction(db):
        db.execute("INSERT INTO grp (name) VALUES ('Åsa Öberg')")
    hit = db.execute(
        "SELECT count(*) FROM grp WHERE instr(fold(name), ?) > 0", ("åsa",)
    ).fetchone()[0]
    assert hit == 1


# --- claim codes ------------------------------------------------------------------------------


def test_new_codes_are_eight_unambiguous_characters() -> None:
    codes = {claims.new_code() for _ in range(200)}
    assert len(codes) == 200
    assert all(re.fullmatch(r"[A-HJ-NP-Z2-9]{8}", c) for c in codes)


def test_a_code_verifies_for_its_own_email_only() -> None:
    stored = claims.digest(SECRET, "anna@school.se", "ABCD2345")
    assert claims.verify(SECRET, "anna@school.se", "ABCD2345", stored)
    assert not claims.verify(SECRET, "bo@school.se", "ABCD2345", stored)
    assert not claims.verify(SECRET, "anna@school.se", "ABCD2346", stored)
    assert not claims.verify(b"z" * 32, "anna@school.se", "ABCD2345", stored)


def test_typing_a_code_loosely_still_works() -> None:
    stored = claims.digest(SECRET, "anna@school.se", "ABCD2345")
    for typed in ("abcd2345", " ABCD 2345 ", "abcd-2345", "AbCd2345\n"):
        assert claims.verify(SECRET, "ANNA@school.se", typed, stored), typed


def test_verify_with_nothing_stored_is_false() -> None:
    assert not claims.verify(SECRET, "anna@school.se", "ABCD2345", None)
    assert not claims.verify(
        SECRET,
        "anna@school.se",
        "",
        claims.digest(SECRET, "anna@school.se", "ABCD2345"),
    )


def test_the_digest_does_not_contain_the_code() -> None:
    assert "ABCD2345" not in claims.digest(SECRET, "anna@school.se", "ABCD2345")


# --- the secret key ------------------------------------------------------------------------------


def test_read_secret_returns_the_key_bytes(config: Config) -> None:
    secret = read_secret(config)
    assert secret == config.secret_key_path.read_bytes() and len(secret) == 32


# --- paging -------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("total", "page", "expected_page", "pages"),
    [
        (0, 1, 1, 1),
        (50, 1, 1, 1),
        (51, 2, 2, 2),
        (51, 9, 2, 2),
        (51, 0, 1, 2),
        (51, -3, 1, 2),
        (120, 3, 3, 3),
    ],
)
def test_paginate_clamps_the_page(
    total: int, page: int, expected_page: int, pages: int
) -> None:
    p = paginate(total, page, 50)
    assert (p.page, p.pages, p.total) == (expected_page, pages, total)


def test_paginate_offsets_and_neighbours() -> None:
    p = paginate(120, 2, 50)
    assert (p.offset, p.limit, p.has_prev, p.has_next) == (50, 50, True, True)
    first, last = paginate(120, 1, 50), paginate(120, 3, 50)
    assert (first.has_prev, first.has_next, last.has_prev, last.has_next) == (
        False,
        True,
        True,
        False,
    )


def test_paginate_describes_the_visible_range() -> None:
    assert (
        paginate(120, 3, 50).first_item == 101 and paginate(120, 3, 50).last_item == 120
    )
    assert paginate(0, 1, 50).first_item == 0 and paginate(0, 1, 50).last_item == 0


def test_page_is_a_plain_value() -> None:
    assert isinstance(paginate(1, 1, 50), Page)


# --- one-shot peek ---------------------------------------------------------------------------------------


def test_peek_looks_without_taking() -> None:
    store = OneShotStore()
    token = store.put(7, "p.csv", "text/csv", b"data", NOW)
    assert (
        store.peek(token, 7, NOW) is not None and store.peek(token, 7, NOW) is not None
    )
    assert store.peek(token, 8, NOW) is None
    taken = store.take(token, 7, NOW)
    assert taken is not None and taken.data == b"data"
    assert store.peek(token, 7, NOW) is None


def test_peek_forgets_expired_items() -> None:
    store = OneShotStore(ttl=timedelta(minutes=1))
    token = store.put(7, "p.csv", "text/csv", b"x", NOW)
    assert store.peek(token, 7, NOW + timedelta(minutes=2)) is None


# --- failure counts ------------------------------------------------------------------------------------------


def test_recent_failures_counts_the_window_for_an_email(db: Connection) -> None:
    with transaction(db):
        for minutes_ago in (1, 5, 14, 16, 60):
            throttle.record_failure(
                db, "Anna@school.se", "10.0.0.1", NOW - timedelta(minutes=minutes_ago)
            )
        throttle.record_failure(db, "bo@school.se", "10.0.0.1", NOW)
    assert throttle.recent_failures(db, "anna@SCHOOL.se", NOW) == 3
    assert throttle.recent_failures(db, "nobody@school.se", NOW) == 0


# --- settings ----------------------------------------------------------------------------------------------------


def test_new_defaults(db: Connection) -> None:
    assert settings.get(db, "require_claim_code") is True
    assert settings.get(db, "default_group_id") is None


def test_is_set_tells_stored_from_default(db: Connection) -> None:
    assert not settings.is_set(db, "time_zone")
    add_setting(db, "time_zone", "Europe/Stockholm")
    assert (
        settings.is_set(db, "time_zone")
        and settings.get(db, "time_zone") == "Europe/Stockholm"
    )


def test_unknown_setting_keys_are_an_error(db: Connection) -> None:
    with pytest.raises(KeyError):
        settings.get(db, "no_such_setting")
