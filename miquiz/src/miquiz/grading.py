"""Grading of a submitted attempt (design §7).

For each question, with c the true statements marked and w the false ones
marked, ``raw = c − 2·w`` and ``max = number of true statements``. The score
floors either each question at 0 (``per_question``) or only the total
(``exam``). The pass mark rounds up and is computed with integers only, so
"70 %" means at least 70 % and no float can push the threshold up by one.

Pure and idempotent: the result depends only on the item snapshots, the
stored profile and the bank's area order.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from miquiz.profiles import MAX_STATEMENTS, MIN_STATEMENTS, Profile


@dataclass(frozen=True)
class GradeItem:
    """One attempt item as grading needs it.

    ``correct`` holds the true/false flags in *displayed* order (letter A
    first), i.e. after the attempt's statement shuffle, for the 3 to 5
    statements the attempt showed; ``selected`` is the stored bitmask with
    bit 0 = A. ``max_points`` must equal the number of true statements shown.
    """

    question_id: str
    area: str
    max_points: int
    correct: tuple[bool, ...]
    selected: int
    book_refs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        shown = len(self.correct)
        if not MIN_STATEMENTS <= shown <= MAX_STATEMENTS:
            raise ValueError(
                f"{self.question_id}: needs {MIN_STATEMENTS} to "
                f"{MAX_STATEMENTS} statements"
            )
        if not 0 <= self.selected < 1 << shown:
            raise ValueError(f"{self.question_id}: selection out of range")
        if self.max_points < 1 or self.max_points != sum(self.correct):
            raise ValueError(
                f"{self.question_id}: max_points {self.max_points} does not match "
                f"{sum(self.correct)} true statements"
            )


@dataclass(frozen=True)
class ItemResult:
    """``points`` is what every page shows for the question: ``raw`` in
    ``exam`` floor mode and ``max(0, raw)`` in ``per_question`` mode, so the
    shown points add up to the total before the exam floor. It is the value
    stored in ``attempt_item.score``."""

    question_id: str
    area: str
    correct_marked: int
    wrong_marked: int
    raw: int
    points: int
    max_points: int


@dataclass(frozen=True)
class AreaResult:
    """Σ max(0, raw) over Σ max for one area, whatever the floor mode, so one
    disastrous question does not hide strength elsewhere in the area."""

    area: str
    earned: int
    max_points: int
    weak: bool

    @property
    def percent(self) -> float:
        return 100 * self.earned / self.max_points


@dataclass(frozen=True)
class WeakArea:
    """A weak area with the chapters to re-read: the ``book_refs`` of its
    questions that did not get full marks, de-duplicated, in book (path)
    order (§8, D15)."""

    area: str
    chapters: tuple[str, ...]


@dataclass(frozen=True)
class GradeResult:
    items: tuple[ItemResult, ...]
    score: int
    max_score: int
    percent: float
    threshold: int
    passed: bool
    areas: tuple[AreaResult, ...]
    weak_areas: tuple[WeakArea, ...]


def pass_threshold(pass_percent: int, max_score: int) -> int:
    """⌈pass_percent × max_score / 100⌉ in integers (§7: 70 % of 43 is 31)."""
    return (pass_percent * max_score + 99) // 100


def display_percent(score: int, max_score: int) -> str:
    """The percent as shown everywhere: rounded *down* to one decimal, with
    integers, so a failing score never shows as the pass mark (§7: 142 of 203
    shows 69.9, not 70.0)."""
    if max_score <= 0 or not 0 <= score <= max_score:
        raise ValueError(f"cannot show {score} of {max_score} as a percent")
    tenths = 1000 * score // max_score
    return f"{tenths // 10}.{tenths % 10}"


def _grade_item(item: GradeItem, exam_floor: bool) -> ItemResult:
    c = w = 0
    for k, true in enumerate(item.correct):
        if item.selected >> k & 1:
            if true:
                c += 1
            else:
                w += 1
    raw = c - 2 * w
    points = raw if exam_floor else max(0, raw)
    return ItemResult(item.question_id, item.area, c, w, raw, points, item.max_points)


def grade(
    items: Sequence[GradeItem], profile: Profile, area_order: Sequence[str]
) -> GradeResult:
    """Grade an attempt with the stored profile's ``score_floor`` and
    ``pass_percent``.

    ``area_order`` is the book order of the attempt's bank version. Areas
    missing from it (a snapshot from another version) come last, sorted by
    id, rather than failing a grade that the sweeper must be able to finish.
    """
    if not items:
        raise ValueError("an attempt has at least one item")
    exam_floor = profile.score_floor == "exam"
    results = tuple(_grade_item(i, exam_floor) for i in items)
    raw_total = sum(r.raw for r in results)
    if exam_floor:
        score = max(0, raw_total)
    else:
        score = sum(r.points for r in results)
    max_score = sum(r.max_points for r in results)
    threshold = pass_threshold(profile.pass_percent, max_score)

    rank = {a: i for i, a in enumerate(area_order)}
    areas = sorted(
        {i.area for i in items}, key=lambda a: (a not in rank, rank.get(a, 0), a)
    )
    area_results: list[AreaResult] = []
    weak_areas: list[WeakArea] = []
    for area in areas:
        pairs = [(i, r) for i, r in zip(items, results) if i.area == area]
        earned = sum(max(0, r.raw) for _, r in pairs)
        possible = sum(r.max_points for _, r in pairs)
        weak = earned * 100 < profile.pass_percent * possible
        area_results.append(AreaResult(area, earned, possible, weak))
        if weak:
            refs = {
                ref
                for i, r in pairs
                if max(0, r.raw) < r.max_points
                for ref in i.book_refs
            }
            weak_areas.append(WeakArea(area, tuple(sorted(refs))))

    return GradeResult(
        items=results,
        score=score,
        max_score=max_score,
        percent=100 * score / max_score,
        threshold=threshold,
        passed=score >= threshold,
        areas=tuple(area_results),
        weak_areas=tuple(weak_areas),
    )
