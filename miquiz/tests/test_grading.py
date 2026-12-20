"""Grading, the pass threshold and the displayed percent (design §7)."""

from __future__ import annotations

import math
from fractions import Fraction
from typing import Any

import pytest

from miquiz.grading import (
    AreaResult,
    GradeItem,
    WeakArea,
    display_percent,
    grade,
    pass_threshold,
)
from miquiz.profiles import Profile

T, F = True, False
ORDER = ("a1", "a2", "a3")


def profile(**kw: Any) -> Profile:
    return Profile.model_validate({"name": "P", "kind": "real", **kw})


def mask(letters: str) -> int:
    return sum(1 << "ABCDE".index(ch) for ch in letters)


def item(
    correct: str,
    marked: str = "",
    *,
    qid: str = "Q",
    area: str = "a1",
    refs: tuple[str, ...] = (),
) -> GradeItem:
    """``correct``/``marked``: the letters that are true / that the student
    ticked, in displayed order."""
    flags = tuple(ch in correct for ch in "ABCDE")
    return GradeItem(qid, area, len(correct), flags, mask(marked), refs)


# --- per item ---------------------------------------------------------------------------

ITEM_CASES = [
    # correct, marked, c, w, raw
    ("ABC", "", 0, 0, 0),  # unmarked statements score 0, true or false
    ("ABC", "ABC", 3, 0, 3),
    ("ABC", "AB", 2, 0, 2),
    ("ABC", "ABD", 2, 1, 0),
    ("ABC", "AD", 1, 1, -1),
    ("A", "BCDE", 0, 4, -8),
    ("ABCDE", "ABCDE", 5, 0, 5),
    ("E", "E", 1, 0, 1),
]


@pytest.mark.parametrize(("correct", "marked", "c", "w", "raw"), ITEM_CASES)
@pytest.mark.parametrize("floor", ["per_question", "exam"])
def test_item_counts_and_points(
    correct: str, marked: str, c: int, w: int, raw: int, floor: str
) -> None:
    r = grade([item(correct, marked)], profile(score_floor=floor), ORDER)
    (got,) = r.items
    assert (got.correct_marked, got.wrong_marked, got.raw) == (c, w, raw)
    assert got.max_points == len(correct)
    assert got.points == (raw if floor == "exam" else max(0, raw))


# --- floors -----------------------------------------------------------------------------

MIXED = [
    item("ABC", "ABC", qid="Q1"),
    item("AB", "CDE", qid="Q2"),
    item("A", "A", qid="Q3"),
]
# raws: 3, -6, 1 → per-question 4, exam max(0, -2) = 0


def test_per_question_floor() -> None:
    r = grade(MIXED, profile(score_floor="per_question"), ORDER)
    assert r.score == 4
    assert [i.points for i in r.items] == [3, 0, 1]
    assert r.max_score == 6


def test_exam_floor() -> None:
    r = grade(MIXED, profile(score_floor="exam"), ORDER)
    assert r.score == 0
    assert [i.points for i in r.items] == [3, -6, 1]


def test_exam_floor_points_add_up_to_the_total_before_the_floor() -> None:
    items = [item("ABC", "ABC", qid="Q1"), item("AB", "C", qid="Q2"), item("A")]
    r = grade(items, profile(score_floor="exam"), ORDER)
    assert [i.points for i in r.items] == [3, -2, 0]
    assert sum(i.points for i in r.items) == sum(i.raw for i in r.items) == 1
    assert r.score == 1


def test_percent_keeps_full_precision() -> None:
    items = [item("AB", "A", qid="Q1"), item("A", "", qid="Q2")]
    r = grade(items, profile(), ORDER)
    assert (r.score, r.max_score) == (1, 3)
    assert r.percent == 100 / 3


# --- threshold and pass ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("pct", "total", "threshold"),
    [(70, 43, 31), (70, 10, 7), (70, 90, 63), (70, 203, 143), (100, 7, 7), (1, 1, 1)],
)
def test_pass_threshold_examples(pct: int, total: int, threshold: int) -> None:
    assert pass_threshold(pct, total) == threshold


def test_pass_threshold_is_the_exact_ceiling_everywhere() -> None:
    for pct in range(1, 101):
        for total in range(1, 1001):
            assert pass_threshold(pct, total) == math.ceil(Fraction(pct * total, 100))


def test_passed_at_and_below_the_threshold() -> None:
    # 10 one-point questions, 70 %: 7 passes, 6 fails.
    def run(right: int) -> bool:
        items = [item("A", "A" if k < right else "", qid=f"Q{k}") for k in range(10)]
        r = grade(items, profile(pass_percent=70), ORDER)
        assert r.threshold == 7
        return r.passed

    assert run(7) and run(10)
    assert not run(6)


# --- displayed percent ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("score", "total", "shown"),
    [
        (142, 203, "69.9"),
        (143, 203, "70.4"),
        (0, 5, "0.0"),
        (5, 5, "100.0"),
        (1, 3, "33.3"),
        (2, 3, "66.6"),
        (7, 10, "70.0"),
    ],
)
def test_display_percent_rounds_down(score: int, total: int, shown: str) -> None:
    assert display_percent(score, total) == shown


@pytest.mark.parametrize(("score", "total"), [(-1, 5), (1, 0), (6, 5)])
def test_display_percent_rejects_impossible_values(score: int, total: int) -> None:
    with pytest.raises(ValueError):
        display_percent(score, total)


def test_a_failing_score_always_displays_below_the_pass_percent() -> None:
    for pct in range(1, 101):
        for total in range(1, 1001):
            best_fail = pass_threshold(pct, total) - 1
            if best_fail < 0:
                continue
            shown = display_percent(best_fail, total)
            whole, tenth = shown.split(".")
            assert int(whole) * 10 + int(tenth) < pct * 10, (pct, total, shown)


def test_the_example_attempt_fails_and_shows_69_9() -> None:
    # 203 points, 70 %: 142 points fails at 69.95 %, shown as 69.9 (§7).
    items = [item("ABCDE", "ABCDE", qid=f"Q{k}") for k in range(28)]  # 140 / 140
    items.append(item("ABC", "AB", qid="R1"))  # 2 / 3
    items += [item("ABCDE", "", qid=f"R{k}") for k in range(2, 14)]  # 0 / 60
    r = grade(items, profile(pass_percent=70), ORDER)
    assert (r.score, r.max_score, r.threshold) == (142, 203, 143)
    assert not r.passed and display_percent(r.score, r.max_score) == "69.9"


# --- areas, weak areas and chapters ----------------------------------------------------------


def test_area_results_use_the_per_question_floor_in_both_modes() -> None:
    items = [
        item("AB", "AB", qid="Q1", area="a1"),
        item("AB", "CDE", qid="Q2", area="a1"),  # raw -6 counts as 0
        item("A", "A", qid="Q3", area="a2"),
    ]
    for floor in ("per_question", "exam"):
        r = grade(items, profile(score_floor=floor, pass_percent=50), ORDER)
        assert r.areas == (
            AreaResult("a1", 2, 4, weak=False),
            AreaResult("a2", 1, 1, weak=False),
        )


@pytest.mark.parametrize(
    ("earned", "pct", "weak"),
    [(7, 70, False), (6, 70, True), (10, 100, False), (9, 100, True), (0, 1, True)],
)
def test_weak_is_strictly_below_the_pass_percent(
    earned: int, pct: int, weak: bool
) -> None:
    items = [item("A", "A" if k < earned else "", qid=f"Q{k}") for k in range(10)]
    r = grade(items, profile(pass_percent=pct), ORDER)
    (area,) = r.areas
    assert (area.earned, area.max_points, area.weak) == (earned, 10, weak)
    assert area.percent == earned * 10


def test_weak_areas_list_the_missed_chapters_in_book_order() -> None:
    items = [
        # a2 first in the list, but a1 comes first in the book
        item("A", "", qid="Q5", area="a2", refs=("02-x/03-c.md",)),
        item("A", "A", qid="Q4", area="a2", refs=("02-x/01-a.md",)),
        item("A", "A", qid="Q1", area="a1", refs=("01-x/09-z.md",)),  # full marks
        item("AB", "A", qid="Q2", area="a1", refs=("01-x/02-b.md", "01-x/01-a.md")),
        item("A", "", qid="Q3", area="a1", refs=("01-x/02-b.md",)),  # duplicate ref
        item("A", "A", qid="Q6", area="a3", refs=("03-x/01-a.md",)),  # not weak
    ]
    r = grade(items, profile(pass_percent=70), ORDER)
    assert [a.area for a in r.areas] == ["a1", "a2", "a3"]
    assert r.weak_areas == (
        WeakArea("a1", ("01-x/01-a.md", "01-x/02-b.md")),
        WeakArea("a2", ("02-x/03-c.md",)),
    )


def test_areas_missing_from_the_order_come_last_sorted() -> None:
    items = [
        item("A", "A", qid="Q1", area="zz"),
        item("A", "A", qid="Q2", area="old"),
        item("A", "A", qid="Q3", area="a2"),
    ]
    r = grade(items, profile(), ORDER)
    assert [a.area for a in r.areas] == ["a2", "old", "zz"]


def test_grading_is_idempotent_and_keeps_item_order() -> None:
    r1 = grade(MIXED, profile(), ORDER)
    assert grade(MIXED, profile(), ORDER) == r1
    assert [i.question_id for i in r1.items] == ["Q1", "Q2", "Q3"]


# --- input checks --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "kw",
    [
        {"correct": (T, F)},  # two statements
        {"correct": (T, F, F, F, F, F)},  # six statements
        {"correct": (T, F, F), "selected": 8},  # marks a fourth of three
        {"selected": 32},
        {"selected": -1},
        {"max_points": 2},  # one true statement
        {"correct": (F, F, F, F, F), "max_points": 0},
    ],
)
def test_grade_item_rejects_inconsistent_input(kw: dict[str, Any]) -> None:
    base: dict[str, Any] = {
        "question_id": "Q",
        "area": "a1",
        "max_points": 1,
        "correct": (T, F, F, F, F),
        "selected": 0,
    }
    with pytest.raises(ValueError):
        GradeItem(**{**base, **kw})


def test_grade_needs_at_least_one_item() -> None:
    with pytest.raises(ValueError):
        grade([], profile(), ORDER)


def test_fewer_statements_grade_like_five() -> None:
    three = GradeItem("Q", "a1", 2, (T, F, T), 0b101)
    four = GradeItem("R", "a1", 1, (F, F, T, F), 0b1100)
    r = grade([three, four], profile(), ORDER)
    assert [(i.raw, i.points) for i in r.items] == [(2, 2), (-1, 0)]
    assert (r.score, r.max_score) == (2, 3)
