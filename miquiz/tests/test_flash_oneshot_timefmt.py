"""Signed flash messages, one-time downloads and display time zones."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from miquiz import flash, timefmt
from miquiz.db import Connection, transaction
from miquiz.oneshot import OneShotStore
from tests.conftest import FROZEN_AT

SECRET = b"s" * 32
NOW = FROZEN_AT


# --- flash --------------------------------------------------------------------------------


def test_a_flash_round_trips() -> None:
    cookie = flash.sign(SECRET, [flash.Message("ok", "Saved")], NOW)
    assert flash.read(SECRET, cookie, NOW) == [flash.Message("ok", "Saved")]


def test_several_messages_keep_their_order() -> None:
    msgs = [
        flash.Message("ok", "One"),
        flash.Message("warn", "Two"),
        flash.Message("bad", "Three"),
    ]
    assert flash.read(SECRET, flash.sign(SECRET, msgs, NOW), NOW) == msgs


def test_unicode_and_markup_survive_as_plain_text() -> None:
    msg = flash.Message("info", 'Åsa <b>&</b> "q"')
    assert flash.read(SECRET, flash.sign(SECRET, [msg], NOW), NOW) == [msg]


def test_a_tampered_cookie_is_ignored() -> None:
    cookie = flash.sign(SECRET, [flash.Message("ok", "Saved")], NOW)
    body, mac = cookie.rsplit(".", 1)
    forged = flash.sign(SECRET, [flash.Message("bad", "Evil")], NOW).rsplit(".", 1)[0]
    for bad in (
        body + "." + "0" * len(mac),
        forged + "." + mac,
        body,
        "." + mac,
        "",
        "x.y",
        "....",
        cookie + "x",
    ):
        assert flash.read(SECRET, bad, NOW) == [], bad


def test_another_secret_cannot_read_it() -> None:
    cookie = flash.sign(SECRET, [flash.Message("ok", "Saved")], NOW)
    assert flash.read(b"t" * 32, cookie, NOW) == []


def test_a_flash_expires_after_five_minutes() -> None:
    cookie = flash.sign(SECRET, [flash.Message("ok", "Saved")], NOW)
    assert flash.read(SECRET, cookie, NOW + timedelta(minutes=4, seconds=59)) != []
    assert flash.read(SECRET, cookie, NOW + timedelta(minutes=5, seconds=1)) == []


def test_unknown_kinds_become_plain_info_and_long_text_is_cut() -> None:
    cookie = flash.sign(SECRET, [flash.Message("neon", "x" * 1000)], NOW)
    [msg] = flash.read(SECRET, cookie, NOW)
    assert msg.kind == "info" and len(msg.text) <= flash.MAX_TEXT


def test_only_the_first_few_messages_are_kept() -> None:
    cookie = flash.sign(SECRET, [flash.Message("ok", str(i)) for i in range(10)], NOW)
    assert len(flash.read(SECRET, cookie, NOW)) == flash.MAX_MESSAGES


def test_the_cookie_stays_small_enough_for_a_browser() -> None:
    cookie = flash.sign(
        SECRET, [flash.Message("ok", "é" * flash.MAX_TEXT)] * flash.MAX_MESSAGES, NOW
    )
    assert len(cookie.encode()) < 3500


# --- one-time downloads --------------------------------------------------------------------


def test_a_download_can_be_taken_once() -> None:
    store = OneShotStore()
    token = store.put(7, "passwords.csv", "text/csv", b"secret", NOW)
    item = store.take(token, 7, NOW)
    assert item is not None and (item.filename, item.content_type, item.data) == (
        "passwords.csv",
        "text/csv",
        b"secret",
    )
    assert store.take(token, 7, NOW) is None


def test_only_the_admin_who_made_it_can_take_it_and_a_wrong_try_keeps_it() -> None:
    store = OneShotStore()
    token = store.put(7, "p.csv", "text/csv", b"x", NOW)
    assert store.take(token, 8, NOW) is None
    assert store.take(token, 7, NOW) is not None


def test_a_download_expires() -> None:
    store = OneShotStore(ttl=timedelta(minutes=10))
    token = store.put(7, "p.csv", "text/csv", b"x", NOW)
    assert store.take(token, 7, NOW + timedelta(minutes=10, seconds=1)) is None
    assert len(store) == 0


def test_tokens_are_unguessable_and_unique() -> None:
    store = OneShotStore()
    tokens = {store.put(1, "a", "text/csv", b"", NOW) for _ in range(5)}
    assert len(tokens) == 5 and all(len(t) >= 32 for t in tokens)


def test_the_store_is_bounded_and_drops_the_oldest() -> None:
    store = OneShotStore(max_items=3)
    tokens = [
        store.put(1, f"{i}.csv", "text/csv", b"", NOW + timedelta(seconds=i))
        for i in range(5)
    ]
    assert len(store) == 3
    assert store.take(tokens[0], 1, NOW + timedelta(seconds=6)) is None
    assert store.take(tokens[4], 1, NOW + timedelta(seconds=6)) is not None


def test_unknown_tokens_find_nothing() -> None:
    assert OneShotStore().take("nope", 1, NOW) is None
    assert OneShotStore().take("", 1, NOW) is None


# --- time zones -----------------------------------------------------------------------------


def put_zone(db: Connection, name: str) -> None:
    with transaction(db):
        db.execute(
            "INSERT OR REPLACE INTO setting (key, value) VALUES ('time_zone', ?)",
            (f'"{name}"',),
        )


def test_the_default_zone_is_utc(db: Connection) -> None:
    assert timefmt.get_zone(db).key == "UTC"


def test_the_zone_comes_from_the_setting(db: Connection) -> None:
    put_zone(db, "Europe/Stockholm")
    assert timefmt.get_zone(db).key == "Europe/Stockholm"


def test_a_broken_zone_setting_falls_back_to_utc(db: Connection) -> None:
    put_zone(db, "Mars/Olympus")
    assert timefmt.get_zone(db).key == "UTC"


def test_formatting_converts_from_utc() -> None:
    zone = timefmt.zone_from_name("Europe/Stockholm")
    assert (
        timefmt.fmt(datetime(2026, 12, 10, 23, 30, tzinfo=UTC), zone)
        == "2026-12-11 00:30"
    )
    assert (
        timefmt.fmt(datetime(2026, 7, 1, 12, 0, tzinfo=UTC), zone) == "2026-07-01 14:00"
    )  # summer time


def test_formatting_none_is_a_dash() -> None:
    assert timefmt.fmt(None, timefmt.zone_from_name("UTC")) == "–"


def test_fmt_accepts_stored_text() -> None:
    assert (
        timefmt.fmt("2026-12-10T09:00:00.000000Z", timefmt.zone_from_name("UTC"))
        == "2026-12-10 09:00"
    )


def test_start_of_the_local_day_in_utc() -> None:
    zone = timefmt.zone_from_name("Europe/Stockholm")
    assert timefmt.start_of_day(
        datetime(2026, 12, 10, 23, 30, tzinfo=UTC), zone
    ) == datetime(2026, 12, 10, 23, 0, tzinfo=UTC)
    assert timefmt.start_of_day(
        datetime(2026, 12, 10, 9, 0, tzinfo=UTC), zone
    ) == datetime(2026, 12, 9, 23, 0, tzinfo=UTC)


def test_the_day_of_a_summer_time_change_starts_at_the_right_instant() -> None:
    zone = timefmt.zone_from_name("Europe/Stockholm")
    # 2027-03-28 is the spring change: midnight is still UTC+1, the day has 23 hours.
    assert timefmt.start_of_day(
        datetime(2027, 3, 28, 12, 0, tzinfo=UTC), zone
    ) == datetime(2027, 3, 27, 23, 0, tzinfo=UTC)
    assert timefmt.start_of_day(
        datetime(2027, 3, 29, 12, 0, tzinfo=UTC), zone
    ) == datetime(2027, 3, 28, 22, 0, tzinfo=UTC)


def test_local_input_is_read_in_the_zone_and_stored_as_utc() -> None:
    zone = timefmt.zone_from_name("Europe/Stockholm")
    assert timefmt.parse_local("2026-12-10", zone) == datetime(
        2026, 12, 9, 23, 0, tzinfo=UTC
    )
    assert timefmt.parse_local("2026-12-10", zone, end_of_day=True) == datetime(
        2026, 12, 10, 23, 0, tzinfo=UTC
    )
    with pytest.raises(ValueError):
        timefmt.parse_local("10/12/2026", zone)
