"""Exam profiles and their resolution (design §6.1, §6.2).

A profile is a named set of exam settings of kind ``practice`` or ``real``.
It is stored as JSON (``model_dump_json``) and read back with
``Profile.model_validate_json``; every attempt keeps a copy, so the model must
round-trip exactly and reject anything it would not have written.

This module is pure: no I/O, no clock and no database. Rules that need the
database (the prerequisite names a non-archived practice profile, MQ8) or the
bank (area ids exist, the pool is large enough: ``selection.check_satisfiable``)
are checked elsewhere.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StringConstraints,
    field_validator,
    model_validator,
)

Kind = Literal["practice", "real"]
Difficulty = Literal["Easy", "Medium", "Hard"]
Source = Literal["quiz", "knowledge_check"]
Numerical = Literal["include", "exclude", "only"]
ScoreFloor = Literal["per_question", "exam"]
FeedbackLevel = Literal["full", "per_question", "per_area", "pass_fail"]
Scope = Literal["student", "group"]
Origin = Literal["student", "group", "default"]

DIFFICULTIES: tuple[Difficulty, ...] = ("Easy", "Medium", "Hard")
SOURCES: tuple[Source, ...] = ("quiz", "knowledge_check")

# A bank question has five statements; a profile may show fewer of them.
MIN_STATEMENTS = 3
MAX_STATEMENTS = 5

# Strict ints: JSON `true` or `20.0` must not quietly become 1 or 20.
_Count = Annotated[StrictInt, Field(ge=0)]
_Positive = Annotated[StrictInt, Field(ge=1)]
_AreaId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]

# Settings that only one kind uses. On the other kind they must keep their
# defaults, so a stored profile never carries a setting that silently does
# nothing (and an admin who changes the kind's meaning cannot smuggle one in).
REAL_ONLY = (
    "max_retries",
    "cooldown_hours",
    "prerequisite_practice_profile_id",
    "min_practice_attempts",
    "require_practice_pass",
    "lock_after_pass",
)
PRACTICE_ONLY = ("practice_limit",)


def _canonical[T](
    values: tuple[T, ...], order: tuple[T, ...], what: str
) -> tuple[T, ...]:
    if len(set(values)) != len(values):
        raise ValueError(f"{what} contains duplicates")
    if not values:
        raise ValueError(f"{what} must not be empty")
    return tuple(v for v in order if v in values)


class Profile(BaseModel):
    """Every setting of design §6.1.

    Defaults: 20 questions from every area, difficulty and source, with all
    five statements each, numerical questions included, no time limit, a 70 % pass mark with the per-question
    floor, ``per_area`` feedback, unlimited practice, one real attempt with no
    cooldown and no practice prerequisite, and ``lock_after_pass`` on.

    Validation, besides the field types and ranges:

    - ``per_area_counts`` and ``difficulty_mix`` are mutually exclusive;
    - ``per_area_counts`` is non-empty, each count is ≥ 1, and its keys are a
      subset of ``areas`` when ``areas`` is non-empty;
    - ``difficulty_mix`` is non-empty, its keys are a subset of
      ``difficulties`` and its integer percents are ≥ 1 and sum to 100;
    - ``difficulties`` and ``sources`` are non-empty, without duplicates;
    - ``prerequisite_practice_profile_id`` is required when
      ``min_practice_attempts > 0`` or ``require_practice_pass``;
    - the settings in ``REAL_ONLY`` keep their defaults on a practice profile,
      and those in ``PRACTICE_ONLY`` on a real profile.

    Set-valued settings are stored in a canonical order (areas sorted,
    difficulties and sources in their fixed order, mapping keys likewise), so
    equal profiles serialise to identical JSON.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    description: str = ""
    kind: Kind
    question_count: _Positive = 20
    statements_per_question: Annotated[
        StrictInt, Field(ge=MIN_STATEMENTS, le=MAX_STATEMENTS)
    ] = MAX_STATEMENTS
    areas: tuple[_AreaId, ...] = ()
    per_area_counts: dict[_AreaId, _Positive] | None = None
    difficulties: tuple[Difficulty, ...] = DIFFICULTIES
    difficulty_mix: dict[Difficulty, _Positive] | None = None
    numerical: Numerical = "include"
    sources: tuple[Source, ...] = SOURCES
    time_limit_minutes: _Positive | None = None
    pass_percent: Annotated[StrictInt, Field(ge=1, le=100)] = 70
    score_floor: ScoreFloor = "per_question"
    feedback_level: FeedbackLevel = "per_area"
    full_detail_attempts: _Count = 0
    practice_limit: _Count = 0
    max_retries: _Count = 0
    cooldown_hours: Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)] = (
        0.0
    )
    prerequisite_practice_profile_id: _Positive | None = None
    min_practice_attempts: _Count = 0
    require_practice_pass: StrictBool = False
    lock_after_pass: StrictBool = True

    @field_validator("areas")
    @classmethod
    def _areas(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if len(set(value)) != len(value):
            raise ValueError("areas contains duplicates")
        return tuple(sorted(value))

    @field_validator("difficulties")
    @classmethod
    def _difficulties(cls, value: tuple[Difficulty, ...]) -> tuple[Difficulty, ...]:
        return _canonical(value, DIFFICULTIES, "difficulties")

    @field_validator("sources")
    @classmethod
    def _sources(cls, value: tuple[Source, ...]) -> tuple[Source, ...]:
        return _canonical(value, SOURCES, "sources")

    @field_validator("per_area_counts")
    @classmethod
    def _per_area(cls, value: dict[str, int] | None) -> dict[str, int] | None:
        if value is None:
            return None
        if not value:
            raise ValueError("per_area_counts must name at least one area")
        return {key: value[key] for key in sorted(value)}

    @field_validator("difficulty_mix")
    @classmethod
    def _mix(cls, value: dict[Difficulty, int] | None) -> dict[Difficulty, int] | None:
        if value is None:
            return None
        if sum(value.values()) != 100:
            raise ValueError(
                f"difficulty_mix percents must sum to 100, got {sum(value.values())}"
            )
        return {level: value[level] for level in DIFFICULTIES if level in value}

    @model_validator(mode="after")
    def _cross_field(self) -> Self:
        if self.per_area_counts is not None and self.difficulty_mix is not None:
            raise ValueError("per_area_counts and difficulty_mix cannot be combined")
        if self.per_area_counts is not None and self.areas:
            outside = sorted(set(self.per_area_counts) - set(self.areas))
            if outside:
                raise ValueError(
                    f"per_area_counts names areas outside areas: {', '.join(outside)}"
                )
        if self.difficulty_mix is not None:
            outside = [d for d in self.difficulty_mix if d not in self.difficulties]
            if outside:
                raise ValueError(
                    "difficulty_mix names levels outside difficulties: "
                    + ", ".join(outside)
                )
        if (
            self.min_practice_attempts > 0 or self.require_practice_pass
        ) and self.prerequisite_practice_profile_id is None:
            raise ValueError(
                "a practice minimum needs prerequisite_practice_profile_id"
            )
        other = REAL_ONLY if self.kind == "practice" else PRACTICE_ONLY
        fields = type(self).model_fields
        changed = [n for n in other if getattr(self, n) != fields[n].default]
        if changed:
            raise ValueError(f"not used by a {self.kind} profile: {', '.join(changed)}")
        return self

    @property
    def effective_count(self) -> int:
        """The number of questions an attempt gets (§6.1: the per-area counts
        override ``question_count``)."""
        if self.per_area_counts is not None:
            return sum(self.per_area_counts.values())
        return self.question_count


# --- resolution (§6.2) ------------------------------------------------------------


@dataclass(frozen=True)
class Assignment:
    """One row of the ``assignment`` table: a profile for one kind, given to a
    student or a group, with an optional exam window."""

    id: int
    scope: Scope
    target_id: int
    kind: Kind
    profile_id: int
    created_at: datetime
    opens_at: datetime | None = None
    closes_at: datetime | None = None


@dataclass(frozen=True)
class Resolution:
    """The profile a student gets for one kind and where it came from.

    ``assignment`` is the assignment used (None for the default); its window
    feeds eligibility. ``conflicts`` lists every group assignment of the
    student's groups for this kind, newest first (the winner first), when
    there is more than one and no student assignment overrides them; the admin
    pages flag it (decided, Q3).
    """

    profile_id: int
    origin: Origin
    assignment: Assignment | None = None
    conflicts: tuple[Assignment, ...] = ()


def _newest_first(a: Assignment) -> tuple[float, int]:
    return (-a.created_at.timestamp(), -a.id)


def resolve(
    kind: Kind,
    student_id: int,
    group_ids: Iterable[int],
    assignments: Iterable[Assignment],
    default_profile_id: int | None,
) -> Resolution | None:
    """Apply the order of §6.2: student assignment, then the most recently
    created group assignment (created_at, then id), then the default.

    ``assignments`` may hold rows for other students, groups and kinds; they
    are ignored. Returns None when nothing resolves (no default is set).
    """
    groups = set(group_ids)
    mine: list[Assignment] = []
    by_group: list[Assignment] = []
    for a in assignments:
        if a.kind != kind:
            continue
        if a.scope == "student" and a.target_id == student_id:
            mine.append(a)
        elif a.scope == "group" and a.target_id in groups:
            by_group.append(a)
    if mine:
        # The table allows one per (scope, target, kind); be deterministic anyway.
        chosen = min(mine, key=_newest_first)
        return Resolution(chosen.profile_id, "student", chosen)
    if by_group:
        ordered = sorted(by_group, key=_newest_first)
        winner = ordered[0]
        conflicts = tuple(ordered) if len(ordered) > 1 else ()
        return Resolution(winner.profile_id, "group", winner, conflicts)
    if default_profile_id is not None:
        return Resolution(default_profile_id, "default")
    return None
