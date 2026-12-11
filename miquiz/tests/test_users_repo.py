"""The ``user`` repository: display preferences (design §13)."""

from __future__ import annotations

import pytest

from miquiz.db import Connection, transaction
from miquiz.repo import users
from tests.factories import make_account


def test_a_new_user_has_made_no_choice(db: Connection) -> None:
    user = users.get_by_id(db, make_account(db, "a@x.se"))
    assert user is not None
    assert (user.theme, user.font_size) == (None, None)


def test_set_preferences_stores_both(db: Connection) -> None:
    uid = make_account(db, "a@x.se")
    with transaction(db):
        users.set_preferences(db, uid, theme="dark", font_size="XL")
    user = users.get_by_id(db, uid)
    assert user is not None and (user.theme, user.font_size) == ("dark", "XL")


def test_set_preferences_changes_only_what_is_given(db: Connection) -> None:
    uid = make_account(db, "a@x.se")
    with transaction(db):
        users.set_preferences(db, uid, theme="light", font_size="M")
    with transaction(db):
        users.set_preferences(db, uid, theme=None, font_size="XXXL")
    user = users.get_by_id(db, uid)
    assert user is not None and (user.theme, user.font_size) == ("light", "XXXL")
    with transaction(db):
        users.set_preferences(db, uid, theme="system", font_size=None)
    user = users.get_by_id(db, uid)
    assert user is not None and (user.theme, user.font_size) == ("system", "XXXL")


@pytest.mark.parametrize(
    ("theme", "size"), [("neon", None), (None, "XXXXL"), (None, "xl"), ("Dark", None)]
)
def test_set_preferences_refuses_unknown_values(
    db: Connection, theme: str | None, size: str | None
) -> None:
    uid = make_account(db, "a@x.se")
    with pytest.raises(ValueError):
        with transaction(db):
            users.set_preferences(db, uid, theme=theme, font_size=size)
    user = users.get_by_id(db, uid)
    assert user is not None and (user.theme, user.font_size) == (None, None)


def test_the_choices_match_the_design() -> None:
    assert users.THEMES == ("system", "light", "dark")
    assert users.FONT_SIZES == ("XS", "S", "M", "L", "XL", "XXL", "XXXL")


def test_get_by_email_ignores_case_beyond_ascii(db: Connection) -> None:
    # Stored addresses are lower-cased in Python; SQLite's NOCASE folds only
    # ASCII, so "Åsa" typed at the login must still find "åsa".
    uid = make_account(db, users.normalise_email("Åsa.Öberg@Skola.se"))
    found = users.get_by_email(db, "  ÅSA.öberg@skola.SE ")
    assert found is not None and found.id == uid
