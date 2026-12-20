"""The question pool and the draw for an attempt (design §6.3, D12, D33, Q4).

Pure: the bank, the profile and the student's exposure history come in as
plain values and the randomness comes from an injected ``random.Random``, so
a draw is reproducible from its seed and history. ``new_seed`` is the one
impure helper and is kept apart from the draw.

How a draw ranks candidates. Every pooled question gets a preference key;
inside each quota bucket the lowest keys win. Real attempts:

0. never seen in a real attempt and not *known* (random order);
1. seen in a real attempt without the key, not known: least recently seen
   first;
2. *known* (seen in any practice attempt, or in a real attempt shown at
   ``full``): fewest exposures, then oldest last exposure. Picking any of
   these is a shortfall (Q4) and is flagged as ``reused_known``.

Practice attempts: questions not seen in practice first (random order), then
practice-seen questions by fewest practice exposures, then oldest. Real
exposure never removes a question from a practice draw.

Ties inside a tier fall to a random number drawn once per pooled question,
in book order, so the outcome depends only on the seed and the inputs.
"""

from __future__ import annotations

import random
import secrets
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any, cast

from miquiz.profiles import (
    DIFFICULTIES,
    MAX_STATEMENTS,
    Difficulty,
    FeedbackLevel,
    Kind,
    Profile,
    Source,
)

STATEMENTS_PER_QUESTION = MAX_STATEMENTS  # in the bank; a profile may show fewer
SEED_BITS = 63  # SQLite INTEGER is signed 64-bit (§6.3)


# --- the bank -------------------------------------------------------------------------


@dataclass(frozen=True)
class QuestionMeta:
    """The fields of a bank question that selection looks at."""

    id: str
    area: str
    difficulty: Difficulty
    numerical: bool
    source: Source


@dataclass(frozen=True)
class BankView:
    """The questions of one bank version in book order (area order, then id,
    as quizgen sorts them). The constructor sorts and checks consistency."""

    area_order: tuple[str, ...]
    questions: tuple[QuestionMeta, ...]

    def __post_init__(self) -> None:
        if len(set(self.area_order)) != len(self.area_order):
            raise ValueError("bank: duplicate area id")
        index = {a: i for i, a in enumerate(self.area_order)}
        seen: set[str] = set()
        for q in self.questions:
            if q.area not in index:
                raise ValueError(f"bank: question {q.id} has unknown area {q.area!r}")
            if q.id in seen:
                raise ValueError(f"bank: duplicate question id {q.id}")
            seen.add(q.id)
        ordered = tuple(sorted(self.questions, key=lambda q: (index[q.area], q.id)))
        object.__setattr__(self, "questions", ordered)

    @classmethod
    def from_document(cls, doc: Mapping[str, Any]) -> BankView:
        """Build the view from a ``questions.json`` document as loaded by
        ``json``. The document is assumed schema-valid (the bank module checks
        that on import); only what selection relies on is checked here."""
        areas = cast(list[Mapping[str, Any]], doc["areas"])
        questions = cast(list[Mapping[str, Any]], doc["questions"])
        return cls(
            area_order=tuple(str(a["id"]) for a in areas),
            questions=tuple(
                QuestionMeta(
                    id=str(q["id"]),
                    area=str(q["area"]),
                    difficulty=q["difficulty"],
                    numerical=bool(q["numerical"]),
                    source=q["source"],
                )
                for q in questions
            ),
        )


# --- exposure history -----------------------------------------------------------------


@dataclass(frozen=True)
class Exposure:
    """What one student has seen of one question, over every bank version and
    including void attempts (voiding does not unsee a question, D33).

    ``practice_*``: practice attempts that contained it. ``real_key_*``: real
    attempts with feedback level ``full``, which showed the key.
    ``real_nokey_last``: the latest real attempt that did not show the key.
    Times are the attempts' start times.
    """

    practice_count: int = 0
    practice_last: datetime | None = None
    real_key_count: int = 0
    real_key_last: datetime | None = None
    real_nokey_last: datetime | None = None

    def __post_init__(self) -> None:
        for count, last, what in (
            (self.practice_count, self.practice_last, "practice"),
            (self.real_key_count, self.real_key_last, "real_key"),
        ):
            if count < 0:
                raise ValueError(f"{what}_count must be >= 0")
            if (count > 0) != (last is not None):
                raise ValueError(f"{what}_count and {what}_last go together")

    @property
    def known(self) -> bool:
        """The student may know the key (D33)."""
        return self.practice_count > 0 or self.real_key_count > 0

    @property
    def exposures(self) -> int:
        """Attempts that showed the key: practice, or real at ``full`` (Q4)."""
        return self.practice_count + self.real_key_count

    @property
    def last_exposure(self) -> datetime | None:
        times = [t for t in (self.practice_last, self.real_key_last) if t is not None]
        return max(times) if times else None


History = Mapping[str, Exposure]
"""Exposure per question id; a missing id means never seen."""

_NEVER = Exposure()


@dataclass(frozen=True)
class SeenAttempt:
    """One past attempt of the student, as input to ``build_history``.

    Pass every attempt, void ones included. ``feedback_level`` is the stored
    level (None while it was never submitted); only ``full`` shows the key.
    """

    kind: Kind
    feedback_level: FeedbackLevel | None
    started_at: datetime
    question_ids: tuple[str, ...]


def _later(a: datetime | None, b: datetime) -> datetime:
    return b if a is None or b > a else a


def build_history(attempts: Iterable[SeenAttempt]) -> dict[str, Exposure]:
    """Fold a student's past attempts into the per-question history."""
    out: dict[str, Exposure] = {}
    for attempt in attempts:
        for qid in attempt.question_ids:
            e = out.get(qid, _NEVER)
            t = attempt.started_at
            if attempt.kind == "practice":
                e = Exposure(
                    e.practice_count + 1,
                    _later(e.practice_last, t),
                    e.real_key_count,
                    e.real_key_last,
                    e.real_nokey_last,
                )
            elif attempt.feedback_level == "full":
                e = Exposure(
                    e.practice_count,
                    e.practice_last,
                    e.real_key_count + 1,
                    _later(e.real_key_last, t),
                    e.real_nokey_last,
                )
            else:
                e = Exposure(
                    e.practice_count,
                    e.practice_last,
                    e.real_key_count,
                    e.real_key_last,
                    _later(e.real_nokey_last, t),
                )
            out[qid] = e
    return out


# --- pool and satisfiability -------------------------------------------------------------


class IssueCode(StrEnum):
    UNKNOWN_AREA = "unknown_area"
    POOL_TOO_SMALL = "pool_too_small"
    AREA_TOO_SMALL = "area_too_small"
    LEVEL_SHORT = "level_short"


@dataclass(frozen=True)
class PoolIssue:
    """One finding of ``check_satisfiable``. ``subject`` is the area or the
    difficulty concerned (None for the whole pool)."""

    code: IssueCode
    subject: str | None
    needed: int
    available: int

    @property
    def message(self) -> str:
        match self.code:
            case IssueCode.UNKNOWN_AREA:
                return f"Area {self.subject!r} is not in the active bank."
            case IssueCode.POOL_TOO_SMALL:
                return (
                    f"The profile needs {self.needed} questions, "
                    f"but only {self.available} match its filters."
                )
            case IssueCode.AREA_TOO_SMALL:
                return (
                    f"Area {self.subject!r} needs {self.needed} questions, "
                    f"but only {self.available} match the filters."
                )
            case IssueCode.LEVEL_SHORT:  # pragma: no branch - the enum is closed
                return (
                    f"The mix asks for {self.needed} {self.subject} questions, "
                    f"but only {self.available} match; the rest comes from the "
                    "other allowed levels."
                )


@dataclass(frozen=True)
class PoolCheck:
    """The live pool check of the profile editor (§6.1).

    ``per_area`` covers every bank area in book order and ``per_difficulty``
    every level, with zeros where the filters exclude everything. A profile
    with ``problems`` cannot be drawn; ``warnings`` are for information.
    """

    total: int
    per_area: Mapping[str, int]
    per_difficulty: Mapping[Difficulty, int]
    problems: tuple[PoolIssue, ...] = ()
    warnings: tuple[PoolIssue, ...] = ()

    @property
    def ok(self) -> bool:
        return not self.problems


class Unsatisfiable(ValueError):
    """The active bank cannot satisfy the profile at all."""

    def __init__(self, issues: Sequence[PoolIssue]) -> None:
        self.issues = tuple(issues)
        super().__init__("; ".join(i.message for i in self.issues))


def _matches(q: QuestionMeta, profile: Profile) -> bool:
    return (
        (not profile.areas or q.area in profile.areas)
        and q.difficulty in profile.difficulties
        and q.source in profile.sources
        and (
            profile.numerical == "include"
            or (profile.numerical == "only") == q.numerical
        )
    )


def pool(bank: BankView, profile: Profile) -> tuple[QuestionMeta, ...]:
    """The bank questions that pass the profile's filters, in book order.
    ``numerical`` works as in quizgen: include all, exclude, or only."""
    return tuple(q for q in bank.questions if _matches(q, profile))


def mix_quotas(count: int, mix: Mapping[Difficulty, int]) -> dict[Difficulty, int]:
    """Split ``count`` over the mix with largest remainders (§6.1), in integers.

    Ties on the remainder go to the earlier level (Easy, Medium, Hard), so the
    split is deterministic. Every level of the mix is in the result.
    """
    levels: list[Difficulty] = [d for d in DIFFICULTIES if d in mix]
    quotas: dict[Difficulty, int] = {d: count * mix[d] // 100 for d in levels}
    spare = count - sum(quotas.values())
    by_remainder = sorted(levels, key=lambda d: -(count * mix[d] % 100))
    for d in by_remainder[:spare]:
        quotas[d] += 1
    return quotas


def check_satisfiable(bank: BankView, profile: Profile) -> PoolCheck:
    """Count the pool and list what keeps the profile from being drawn.

    Problems: a ``per_area_counts`` area that the bank does not have; an area
    whose pool is smaller than its count; a pool smaller than the effective
    count. Warnings: an ``areas`` entry the bank does not have (it simply
    matches nothing), and a ``difficulty_mix`` level whose pool is below its
    quota (it is filled from the other allowed levels).
    """
    matched = pool(bank, profile)
    per_area = {a: 0 for a in bank.area_order}
    per_level: dict[Difficulty, int] = {d: 0 for d in DIFFICULTIES}
    for q in matched:
        per_area[q.area] += 1
        per_level[q.difficulty] += 1
    problems: list[PoolIssue] = []
    warnings: list[PoolIssue] = []
    known_areas = set(bank.area_order)
    for area in profile.areas:
        if area not in known_areas:
            warnings.append(PoolIssue(IssueCode.UNKNOWN_AREA, area, 0, 0))
    if profile.per_area_counts is not None:
        for area, count in profile.per_area_counts.items():
            if area not in known_areas:
                problems.append(PoolIssue(IssueCode.UNKNOWN_AREA, area, count, 0))
            elif per_area[area] < count:
                problems.append(
                    PoolIssue(IssueCode.AREA_TOO_SMALL, area, count, per_area[area])
                )
    if len(matched) < profile.effective_count:
        problems.append(
            PoolIssue(
                IssueCode.POOL_TOO_SMALL, None, profile.effective_count, len(matched)
            )
        )
    if profile.difficulty_mix is not None:
        quotas = mix_quotas(profile.effective_count, profile.difficulty_mix)
        for level, quota in quotas.items():
            if per_level[level] < quota:
                warnings.append(
                    PoolIssue(IssueCode.LEVEL_SHORT, level, quota, per_level[level])
                )
    return PoolCheck(
        total=len(matched),
        per_area=per_area,
        per_difficulty=per_level,
        problems=tuple(problems),
        warnings=tuple(warnings),
    )


# --- the draw ------------------------------------------------------------------------------


@dataclass(frozen=True)
class DrawnItem:
    """One question of the attempt. ``statement_order[k]`` is the bank index
    (0-based) of the statement shown at letter k."""

    question_id: str
    reused_known: bool
    statement_order: tuple[int, ...]


@dataclass(frozen=True)
class Draw:
    """The questions of a new attempt, in book order."""

    items: tuple[DrawnItem, ...]

    @property
    def question_ids(self) -> tuple[str, ...]:
        return tuple(i.question_id for i in self.items)

    @property
    def reused_known_questions(self) -> int:
        """How many known questions filled a shortfall (Q4); 0 for practice."""
        return sum(i.reused_known for i in self.items)


_Key = tuple[int, int, float, float]


def _ts(t: datetime | None) -> float:
    return t.timestamp() if t is not None else float("-inf")


def _real_key(e: Exposure, tie: float) -> _Key:
    if e.known:
        return (2, e.exposures, _ts(e.last_exposure), tie)
    if e.real_nokey_last is not None:
        return (1, 0, _ts(e.real_nokey_last), tie)
    return (0, 0, 0.0, tie)


def _practice_key(e: Exposure, tie: float) -> _Key:
    if e.practice_count:
        return (1, e.practice_count, _ts(e.practice_last), tie)
    return (0, 0, 0.0, tie)


def _take(
    bucket: Iterable[QuestionMeta], n: int, key: Callable[[QuestionMeta], _Key]
) -> list[QuestionMeta]:
    return sorted(bucket, key=key)[:n]


def draw(
    bank: BankView, profile: Profile, history: History, rng: random.Random
) -> Draw:
    """Draw the questions for a new attempt of ``profile.kind`` (§6.3).

    Quotas: with ``per_area_counts`` each area is a bucket; with
    ``difficulty_mix`` each level is a bucket of its quota, and a level whose
    pool is short leaves the rest to a final fill from every allowed level;
    otherwise the whole pool is one bucket. The shortfall fill with known
    questions happens inside each bucket, as the ranking puts them last.

    A real draw flags each known question it used as ``reused_known``. Each
    item's statement order is a random permutation, drawn in output order
    after the questions. Raises ``Unsatisfiable`` when the pool cannot
    satisfy the profile.
    """
    check = check_satisfiable(bank, profile)
    if not check.ok:
        raise Unsatisfiable(check.problems)
    candidates = pool(bank, profile)
    ties = {q.id: rng.random() for q in candidates}
    rank = _real_key if profile.kind == "real" else _practice_key

    def key(q: QuestionMeta) -> _Key:
        return rank(history.get(q.id, _NEVER), ties[q.id])

    chosen: list[QuestionMeta] = []
    if profile.per_area_counts is not None:
        for area, count in profile.per_area_counts.items():
            chosen += _take((q for q in candidates if q.area == area), count, key)
    elif profile.difficulty_mix is not None:
        quotas = mix_quotas(profile.effective_count, profile.difficulty_mix)
        for level, quota in quotas.items():
            chosen += _take(
                (q for q in candidates if q.difficulty == level), quota, key
            )
        taken = {q.id for q in chosen}
        rest = (q for q in candidates if q.id not in taken)
        chosen += _take(rest, profile.effective_count - len(chosen), key)
    else:
        chosen = _take(candidates, profile.effective_count, key)

    index = {a: i for i, a in enumerate(bank.area_order)}
    chosen.sort(key=lambda q: (index[q.area], q.id))
    items: list[DrawnItem] = []
    for q in chosen:
        order = list(range(STATEMENTS_PER_QUESTION))
        rng.shuffle(order)
        reused = profile.kind == "real" and history.get(q.id, _NEVER).known
        items.append(DrawnItem(q.id, reused, tuple(order)))
    return Draw(tuple(items))


def shown_statements(
    order: Sequence[int], correct: Sequence[bool], count: int, rng: random.Random
) -> tuple[int, ...]:
    """The first ``count`` statements of ``order``, with at least one true.

    ``correct`` holds the true/false flags in bank order. A choice without a
    true statement could earn no points, so it is reshuffled until it has
    one: every allowed choice, in every order, stays equally likely, and no
    letter is more likely to be true than another. Showing every statement
    returns ``order`` itself and uses no randomness.
    """
    if not any(correct):
        raise ValueError("a question needs at least one true statement")
    if not 1 <= count <= len(order):
        raise ValueError(f"cannot show {count} of {len(order)} statements")
    found = list(order)
    while not any(correct[k] for k in found[:count]):
        rng.shuffle(found)
    return tuple(found[:count])


def new_seed() -> int:
    """A fresh 63-bit seed for ``random.Random`` (stored on the attempt)."""
    return secrets.randbits(SEED_BITS)


# --- the editor's exhaustion warning ----------------------------------------------------------


def exhaustion_warning(
    bank: BankView, real: Profile, practice: Profile | None
) -> str | None:
    """Warn when practice may use up a real profile's pool (design §6.3).

    ``practice`` is the real profile's prerequisite practice profile, or the
    default practice profile when it names none. A student who does every
    allowed practice exam may know ``practice_limit × practice size``
    questions of the overlap (all of it when practice is unlimited). When the
    real profile shows the key to real attempts (``full`` feedback, or a
    first-attempts allowance) and allows retries, those retries' questions are
    known too. The warning says how many questions would be left; the draw
    then reuses known ones (Q4), so this is advice, not a refusal.
    """
    if practice is None:
        return None
    real_pool = {q.id for q in pool(bank, real)}
    overlap = len(real_pool & {q.id for q in pool(bank, practice)})
    size = real.effective_count
    if practice.practice_limit == 0:
        known = overlap
    else:
        known = min(overlap, practice.practice_limit * practice.effective_count)
    shows_key = real.feedback_level == "full" or real.full_detail_attempts > 0
    retries = real.max_retries * size if shows_key else 0
    known = min(len(real_pool), known + retries)
    if known == 0 or len(real_pool) - known >= size:
        return None
    practice_text = (
        "unlimited practice"
        if practice.practice_limit == 0
        else f"{practice.practice_limit} practice exam(s)"
    )
    extra = " and the retries that show the key" if retries else ""
    return (
        f"After {practice_text}{extra}, a student may have seen {known} of the "
        f"{len(real_pool)} questions this real exam draws from, which leaves "
        f"{len(real_pool) - known} for an exam of {size}. The rest would be "
        "reused questions the student may know (they are flagged on the attempt)."
    )
