"""Profile validation and resolution (design §6.1, §6.2)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from pydantic import ValidationError

from miquiz.profiles import (
    DIFFICULTIES,
    SOURCES,
    Assignment,
    Profile,
    Resolution,
    resolve,
)

T0 = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def practice(**kw: Any) -> Profile:
    return Profile.model_validate({"name": "P", "kind": "practice", **kw})


def real(**kw: Any) -> Profile:
    return Profile.model_validate({"name": "R", "kind": "real", **kw})


# --- defaults and storage -------------------------------------------------------


def test_defaults() -> None:
    p = practice()
    assert p.description == ""
    assert p.question_count == 20
    assert p.areas == ()
    assert p.per_area_counts is None
    assert p.difficulties == DIFFICULTIES
    assert p.difficulty_mix is None
    assert p.numerical == "include"
    assert p.sources == SOURCES
    assert p.time_limit_minutes is None
    assert p.pass_percent == 70
    assert p.score_floor == "per_question"
    assert p.feedback_level == "per_area"
    assert p.full_detail_attempts == 0
    assert p.practice_limit == 0
    assert p.max_retries == 0
    assert p.cooldown_hours == 0
    assert p.prerequisite_practice_profile_id is None
    assert p.min_practice_attempts == 0
    assert p.require_practice_pass is False
    assert p.lock_after_pass is True


def test_json_round_trip() -> None:
    p = real(
        description="Final exam",
        areas=["order-types", "book-matching"],
        per_area_counts={"order-types": 3, "book-matching": 2},
        difficulties=["Hard", "Easy"],
        numerical="exclude",
        sources=["quiz"],
        time_limit_minutes=45,
        pass_percent=75,
        score_floor="exam",
        feedback_level="pass_fail",
        full_detail_attempts=1,
        max_retries=2,
        cooldown_hours=24,
        prerequisite_practice_profile_id=7,
        min_practice_attempts=2,
        require_practice_pass=True,
        lock_after_pass=False,
    )
    assert Profile.model_validate_json(p.model_dump_json()) == p


def test_sets_are_stored_in_a_canonical_order() -> None:
    p = practice(
        areas=["b", "a"],
        difficulties=["Hard", "Easy", "Medium"],
        sources=["quiz", "knowledge_check"],
        per_area_counts={"b": 1, "a": 2},
    )
    assert p.areas == ("a", "b")
    assert p.difficulties == ("Easy", "Medium", "Hard")
    assert p.sources == ("quiz", "knowledge_check")
    assert list(p.per_area_counts or {}) == ["a", "b"]
    # the stored JSON does not depend on the input order
    q = practice(
        areas=["a", "b"],
        difficulties=["Easy", "Medium", "Hard"],
        per_area_counts={"a": 2, "b": 1},
    )
    assert p.model_dump_json() == q.model_dump_json()


def test_profile_is_frozen() -> None:
    p = practice()
    with pytest.raises(ValidationError):
        p.pass_percent = 50


@pytest.mark.parametrize(
    ("kw", "expected"),
    [
        ({}, 20),
        ({"question_count": 7}, 7),
        ({"question_count": 7, "per_area_counts": {"a": 2, "b": 3}}, 5),
    ],
)
def test_effective_count(kw: dict[str, Any], expected: int) -> None:
    assert practice(**kw).effective_count == expected


# --- validation, one case per rule ----------------------------------------------

INVALID: list[tuple[str, dict[str, Any]]] = [
    ("unknown field", {"kind": "practice", "colour": "red"}),
    ("empty name", {"kind": "practice", "name": "  "}),
    ("bad kind", {"kind": "mock"}),
    ("question_count 0", {"kind": "practice", "question_count": 0}),
    ("question_count bool", {"kind": "practice", "question_count": True}),
    ("question_count float", {"kind": "practice", "question_count": 20.0}),
    ("duplicate area", {"kind": "practice", "areas": ["a", "a"]}),
    ("empty area id", {"kind": "practice", "areas": [""]}),
    ("per-area count 0", {"kind": "practice", "per_area_counts": {"a": 0}}),
    ("per-area empty", {"kind": "practice", "per_area_counts": {}}),
    (
        "per-area key outside areas",
        {"kind": "practice", "areas": ["a"], "per_area_counts": {"b": 1}},
    ),
    (
        "per-area and mix",
        {
            "kind": "practice",
            "per_area_counts": {"a": 1},
            "difficulty_mix": {"Easy": 100},
        },
    ),
    ("no difficulties", {"kind": "practice", "difficulties": []}),
    ("unknown difficulty", {"kind": "practice", "difficulties": ["Trivial"]}),
    ("duplicate difficulty", {"kind": "practice", "difficulties": ["Easy", "Easy"]}),
    ("no sources", {"kind": "practice", "sources": []}),
    ("unknown source", {"kind": "practice", "sources": ["exam"]}),
    ("mix sum 90", {"kind": "practice", "difficulty_mix": {"Easy": 40, "Hard": 50}}),
    ("mix sum 110", {"kind": "practice", "difficulty_mix": {"Easy": 60, "Hard": 50}}),
    ("mix percent 0", {"kind": "practice", "difficulty_mix": {"Easy": 100, "Hard": 0}}),
    ("mix float", {"kind": "practice", "difficulty_mix": {"Easy": 50.0, "Hard": 50}}),
    (
        "mix key outside difficulties",
        {
            "kind": "practice",
            "difficulties": ["Easy"],
            "difficulty_mix": {"Easy": 50, "Hard": 50},
        },
    ),
    ("mix empty", {"kind": "practice", "difficulty_mix": {}}),
    ("bad numerical", {"kind": "practice", "numerical": "some"}),
    ("time limit 0", {"kind": "practice", "time_limit_minutes": 0}),
    ("pass 0", {"kind": "practice", "pass_percent": 0}),
    ("pass 101", {"kind": "practice", "pass_percent": 101}),
    ("pass float", {"kind": "practice", "pass_percent": 70.5}),
    ("pass string", {"kind": "practice", "pass_percent": "70"}),
    ("bad floor", {"kind": "practice", "score_floor": "none"}),
    ("bad feedback", {"kind": "practice", "feedback_level": "everything"}),
    ("negative full detail", {"kind": "practice", "full_detail_attempts": -1}),
    ("negative practice limit", {"kind": "practice", "practice_limit": -1}),
    ("negative retries", {"kind": "real", "max_retries": -1}),
    ("negative cooldown", {"kind": "real", "cooldown_hours": -0.5}),
    ("infinite cooldown", {"kind": "real", "cooldown_hours": float("inf")}),
    ("bool cooldown", {"kind": "real", "cooldown_hours": True}),
    ("prerequisite id 0", {"kind": "real", "prerequisite_practice_profile_id": 0}),
    ("minimum without prerequisite", {"kind": "real", "min_practice_attempts": 1}),
    (
        "pass required without prerequisite",
        {"kind": "real", "require_practice_pass": True},
    ),
    ("bool as int", {"kind": "real", "require_practice_pass": 1}),
    # real-only settings on a practice profile
    ("practice with retries", {"kind": "practice", "max_retries": 1}),
    ("practice with cooldown", {"kind": "practice", "cooldown_hours": 1}),
    (
        "practice with prerequisite",
        {"kind": "practice", "prerequisite_practice_profile_id": 3},
    ),
    (
        "practice with minimum",
        {
            "kind": "practice",
            "prerequisite_practice_profile_id": 3,
            "min_practice_attempts": 1,
        },
    ),
    ("practice without lock", {"kind": "practice", "lock_after_pass": False}),
    # practice-only settings on a real profile
    ("real with practice limit", {"kind": "real", "practice_limit": 3}),
]


@pytest.mark.parametrize(("label", "data"), INVALID, ids=[x[0] for x in INVALID])
def test_invalid_profiles_are_rejected(label: str, data: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        Profile.model_validate({"name": "X", **data})


VALID: list[tuple[str, dict[str, Any]]] = [
    ("per-area without areas", {"kind": "practice", "per_area_counts": {"a": 2}}),
    (
        "per-area inside areas",
        {"kind": "practice", "areas": ["a", "b"], "per_area_counts": {"a": 2}},
    ),
    ("mix of one level", {"kind": "practice", "difficulty_mix": {"Hard": 100}}),
    (
        "mix of a subset of levels",
        {"kind": "practice", "difficulty_mix": {"Easy": 30, "Medium": 70}},
    ),
    ("pass 1", {"kind": "practice", "pass_percent": 1}),
    ("pass 100", {"kind": "practice", "pass_percent": 100}),
    ("fractional cooldown", {"kind": "real", "cooldown_hours": 0.5}),
    (
        "prerequisite without minimum",
        {"kind": "real", "prerequisite_practice_profile_id": 4},
    ),
    (
        "minimum with prerequisite",
        {
            "kind": "real",
            "prerequisite_practice_profile_id": 4,
            "min_practice_attempts": 2,
            "require_practice_pass": True,
        },
    ),
    ("practice with limit", {"kind": "practice", "practice_limit": 5}),
    ("practice full detail", {"kind": "practice", "full_detail_attempts": 2}),
    ("real unlocked", {"kind": "real", "lock_after_pass": False}),
]


@pytest.mark.parametrize(("label", "data"), VALID, ids=[x[0] for x in VALID])
def test_valid_profiles_are_accepted(label: str, data: dict[str, Any]) -> None:
    p = Profile.model_validate({"name": "X", **data})
    assert Profile.model_validate_json(p.model_dump_json()) == p


def test_name_is_trimmed() -> None:
    assert practice(name="  Weekly drill ").name == "Weekly drill"


# --- resolution -----------------------------------------------------------------


def assignment(
    id: int,
    scope: str,
    target: int,
    profile: int,
    *,
    kind: str = "real",
    created: int = 0,
    opens_at: datetime | None = None,
) -> Assignment:
    return Assignment(
        id=id,
        scope=scope,  # type: ignore[arg-type]
        target_id=target,
        kind=kind,  # type: ignore[arg-type]
        profile_id=profile,
        created_at=T0 + timedelta(hours=created),
        opens_at=opens_at,
    )


STUDENT = 10
GROUPS = (1, 2)


def test_student_assignment_wins() -> None:
    mine = assignment(1, "student", STUDENT, 100, opens_at=T0)
    group = assignment(2, "group", 1, 200, created=5)
    r = resolve("real", STUDENT, GROUPS, [group, mine], default_profile_id=300)
    assert r == Resolution(profile_id=100, origin="student", assignment=mine)


def test_group_assignment_when_no_student_assignment() -> None:
    group = assignment(2, "group", 2, 200)
    r = resolve("real", STUDENT, GROUPS, [group], default_profile_id=300)
    assert r == Resolution(profile_id=200, origin="group", assignment=group)


def test_default_when_nothing_assigned() -> None:
    r = resolve("practice", STUDENT, GROUPS, [], default_profile_id=300)
    assert r == Resolution(profile_id=300, origin="default")


def test_none_when_nothing_resolves() -> None:
    assert resolve("practice", STUDENT, GROUPS, [], default_profile_id=None) is None


def test_other_kinds_students_and_groups_are_ignored() -> None:
    noise = [
        assignment(1, "student", STUDENT, 100, kind="practice"),
        assignment(2, "student", 99, 101),
        assignment(3, "group", 3, 102),
        # a group id equal to the student id must not match a student scope
        assignment(4, "group", STUDENT, 103),
        assignment(5, "student", 1, 104),
    ]
    r = resolve("real", STUDENT, GROUPS, noise, default_profile_id=300)
    assert r == Resolution(profile_id=300, origin="default")


def test_group_conflict_most_recent_wins_and_is_reported() -> None:
    old = assignment(1, "group", 1, 200, created=1)
    new = assignment(2, "group", 2, 201, created=2)
    r = resolve("real", STUDENT, GROUPS, [new, old], default_profile_id=None)
    assert r is not None
    assert (r.profile_id, r.origin, r.assignment) == (201, "group", new)
    assert r.conflicts == (new, old)


def test_group_conflict_tie_on_time_goes_to_higher_id() -> None:
    a = assignment(7, "group", 1, 200, created=1)
    b = assignment(8, "group", 2, 201, created=1)
    r = resolve("real", STUDENT, GROUPS, [b, a], default_profile_id=None)
    assert r is not None and r.assignment == b
    assert r.conflicts == (b, a)


def test_no_conflict_reported_when_student_assignment_settles_it() -> None:
    mine = assignment(1, "student", STUDENT, 100)
    groups = [assignment(2, "group", 1, 200), assignment(3, "group", 2, 201)]
    r = resolve("real", STUDENT, GROUPS, [*groups, mine], default_profile_id=None)
    assert r is not None and r.origin == "student" and r.conflicts == ()


@pytest.mark.parametrize("n", [3, 4, 5])
def test_statements_per_question_round_trips(n: int) -> None:
    p = Profile(name="P", kind="practice", statements_per_question=n)
    assert Profile.model_validate_json(p.model_dump_json()) == p


@pytest.mark.parametrize("n", [2, 6, 3.0, True, None])
def test_statements_per_question_is_three_to_five(n: object) -> None:
    with pytest.raises(ValidationError):
        Profile.model_validate(
            {"name": "P", "kind": "practice", "statements_per_question": n}
        )


def test_a_profile_stored_before_the_setting_shows_five() -> None:
    old = Profile.model_validate_json('{"name": "P", "kind": "real"}')
    assert old.statements_per_question == 5
