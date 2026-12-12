"""Result-page helpers: chapter labels and links, the comparison, and the
shown points in exam floor mode (design §7, §8, §8.1; workplan MQ10)."""

from __future__ import annotations

from typing import Any

import pytest

from miquiz import attempts, profile_store, results, settings
from miquiz import bank as bank_module
from miquiz.db import Connection, transaction
from miquiz.profiles import Profile
from tests.conftest import FROZEN_AT, SyntheticBank
from tests.factories import make_account
from tests.people_helpers import ACTOR

NOW = FROZEN_AT


@pytest.mark.parametrize(
    ("ref", "label"),
    [
        (
            "01-foundation/01-before-the-exchange-how-companies-raise-capital.md",
            "Part 1 · Ch. 01: Before the exchange how companies raise capital",
        ),
        ("12-advanced/07-implied-orders.md", "Part 12 · Ch. 07: Implied orders"),
        ("no-pattern.md", "no-pattern.md"),
        ("a/b/c.md", "a/b/c.md"),
        ("foundation/01-x.md", "foundation/01-x.md"),
    ],
)
def test_chapter_labels(ref: str, label: str) -> None:
    assert results.chapter_label(ref) == label


@pytest.mark.parametrize(
    ("template", "href"),
    [
        ("https://x.org/{path}", "https://x.org/01-a/02-b.md"),
        ("https://x.org/{dir}/{stem}", "https://x.org/01-a/02-b"),
        ("http://x.org/book/{html}", "http://x.org/book/01-a/02-b.html"),
        ("https://x.org/#{anchor}", "https://x.org/#b"),
        ("", None),
    ],
)
def test_chapter_links(template: str, href: str | None) -> None:
    assert results.chapter_link("01-a/02-b.md", template) == href


@pytest.mark.parametrize(
    ("ref", "anchor"),
    [
        ("01-foundation/04-the-participants.md", "the-participants"),
        ("02-o/04-the-exchange-s-memory.md", "the-exchanges-memory"),
        ("02-o/15-traders-s.md", "traderss"),
        ("02-o/08-a-sell-side.md", "a-sell-side"),
        ("no-number.md", "no-number"),
        (
            "02-orders-and-matching/15-indexes.md",
            "indexes-the-markets-single-number",
        ),
    ],
)
def test_the_anchor_is_the_headings_id(ref: str, anchor: str) -> None:
    assert results.link_values(ref)["anchor"] == anchor


@pytest.mark.parametrize(
    ("template", "problem"),
    [
        ("ftp://x.org/{path}", "http"),
        ("javascript:alert(1)//{path}", "http"),
        ("https://x.org/{nope}", "{nope}"),
        ("https://x.org/{path", "unmatched"),
        ("https://x.org/" + "a" * 600, "longer"),
    ],
)
def test_bad_link_templates_are_refused(template: str, problem: str) -> None:
    with pytest.raises(ValueError, match=problem):
        results.validate_link_template(template)


def test_a_good_template_is_kept() -> None:
    assert (
        results.validate_link_template("  https://x.org/{html} ")
        == "https://x.org/{html}"
    )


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


def make(db: Connection, **kw: Any) -> int:
    kw.setdefault("question_count", 4)
    with transaction(db):
        pid = profile_store.create(
            db, Profile(name="P", kind="practice", **kw), actor_id=ACTOR, now=NOW
        )
        settings.put(db, "default_practice_profile_id", pid)
    return pid


def sit(db: Connection, uid: int, *, right: int) -> int:
    """An attempt where the first ``right`` items get every true statement."""
    aid = attempts.start(db, uid, "practice", NOW)
    for item in attempts.items(db, aid)[:right]:
        mask = sum(1 << k for k, s in enumerate(item.statements) if s.correct)
        attempts.save_answer(
            db, aid, uid, item.pos, selected=mask, flagged=False, now=NOW
        )
    attempts.submit(db, aid, uid, NOW)
    return aid


def test_percentile_counts_only_the_latest_non_void_attempt_of_others(
    db: Connection, active: int
) -> None:
    make(db)
    with transaction(db):
        settings.put(db, "comparison", "percentile")
    me = make_account(db, "me@school.se")
    others = [make_account(db, f"o{n}@school.se") for n in range(6)]
    for uid in others[:3]:
        sit(db, uid, right=4)  # older full marks...
        sit(db, uid, right=0)  # ...replaced by a later zero
    for uid in others[3:5]:
        sit(db, uid, right=4)
    voided = sit(db, others[5], right=0)
    attempts.void(db, voided, "x", actor_id=ACTOR, now=NOW)
    mine = sit(db, me, right=2)
    a = attempts.get(db, mine)
    assert a is not None
    # Five others count (the voided attempt does not): 3 of them scored 0.
    found = results.comparison(db, a)
    assert (
        found is not None and found.text == "You scored better than 60 % of the others"
    )
    sit(db, others[5], right=0)
    found = results.comparison(db, a)
    assert (
        found is not None and found.text == "You scored better than 66 % of the others"
    )


def test_no_comparison_at_pass_fail(db: Connection, active: int) -> None:
    make(db, feedback_level="pass_fail")
    with transaction(db):
        settings.put(db, "comparison", "group_average")
    uid = make_account(db, "me@school.se")
    a = attempts.get(db, sit(db, uid, right=1))
    assert a is not None and results.comparison(db, a) is None


def test_exam_floor_points_add_up_to_the_total_before_the_floor(
    db: Connection, active: int
) -> None:
    make(db, score_floor="exam", question_count=6)
    uid = make_account(db, "me@school.se")
    aid = attempts.start(db, uid, "practice", NOW)
    found = attempts.items(db, aid)
    for n, item in enumerate(found):
        right = n % 2 == 0
        mask = sum(1 << k for k, s in enumerate(item.statements) if s.correct == right)
        attempts.save_answer(
            db, aid, uid, item.pos, selected=mask, flagged=False, now=NOW
        )
    attempts.submit(db, aid, uid, NOW)
    graded = attempts.items(db, aid)
    a = attempts.get(db, aid)
    assert a is not None
    assert any((i.score or 0) < 0 for i in graded)  # raw shown in exam mode
    assert sum(i.score or 0 for i in graded) == sum(i.raw or 0 for i in graded)
    assert a.score == max(0, sum(i.raw or 0 for i in graded))
