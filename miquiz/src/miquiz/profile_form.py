"""Reading the profile editor's form into a ``Profile`` (design §6.1).

The form sends plain strings. This module turns them into the dict the
pydantic model validates, and turns the model's errors into sentences an
admin can act on. It also turns a stored profile back into form values, so
the editor shows exactly what is stored.

Field names: ``quota`` chooses between a plain count (``none``), counts per
area (``per_area``, fields ``count.<area id>``) and a difficulty mix
(``mix``, fields ``mix.Easy`` …). The settings of the other kind are not in
the form at all, so they keep their defaults.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any, Protocol

from pydantic import ValidationError

from miquiz.profiles import DIFFICULTIES, SOURCES, Kind, Profile

LABELS = {
    "name": "Name",
    "description": "Description",
    "question_count": "Number of questions",
    "statements_per_question": "Statements per question",
    "areas": "Areas",
    "per_area_counts": "Questions per area",
    "difficulties": "Difficulties",
    "difficulty_mix": "Difficulty mix",
    "numerical": "Numerical questions",
    "sources": "Sources",
    "time_limit_minutes": "Time limit",
    "pass_percent": "Pass mark",
    "score_floor": "Score floor",
    "feedback_level": "Feedback",
    "full_detail_attempts": "Attempts with full detail",
    "practice_limit": "Practice attempts",
    "max_retries": "Retries",
    "cooldown_hours": "Cooldown",
    "prerequisite_practice_profile_id": "Prerequisite practice profile",
    "min_practice_attempts": "Practice exams needed",
    "require_practice_pass": "Practice pass needed",
    "lock_after_pass": "No retake after a pass",
}
MAX_NAME = 80
MAX_DESCRIPTION = 1000


class FormLike(Protocol):
    """Starlette's FormData, or a dict of lists in tests."""

    def getlist(self, key: str) -> Sequence[Any]: ...

    def keys(self) -> Iterable[str]: ...


def _one(form: FormLike, key: str) -> str:
    values = form.getlist(key)
    return str(values[-1]).strip() if values else ""


def _many(form: FormLike, key: str) -> list[str]:
    return [str(v) for v in form.getlist(key) if isinstance(v, str) and v.strip()]


class _Problems:
    def __init__(self) -> None:
        self.messages: list[str] = []

    def number(self, form: FormLike, key: str, *, decimal: bool = False) -> Any:
        text = _one(form, key)
        if not text:
            return None
        try:
            return float(text) if decimal else int(text)
        except ValueError:
            kind = "a number" if decimal else "a whole number"
            self.messages.append(f"{LABELS.get(key, key)} must be {kind}.")
            return None


def _counts(
    form: FormLike, prefix: str, keys: Sequence[str], p: _Problems
) -> dict[str, int]:
    out: dict[str, int] = {}
    for key in keys:
        value = p.number(form, f"{prefix}{key}")
        if value:  # empty or 0: not part of the quota
            out[key] = value
    return out


def parse(
    form: FormLike, kind: Kind, area_ids: Sequence[str]
) -> tuple[Profile | None, list[str]]:
    """The profile the form describes, or None and every problem found.

    ``area_ids`` are the areas the editor offered (the active bank's, plus
    any the profile already names), so per-area count fields can be found.
    """
    p = _Problems()
    name = _one(form, "name")
    description = _one(form, "description")
    if len(name) > MAX_NAME:
        p.messages.append(f"The name is longer than {MAX_NAME} characters.")
    if len(description) > MAX_DESCRIPTION:
        p.messages.append(
            f"The description is longer than {MAX_DESCRIPTION} characters."
        )
    data: dict[str, Any] = {
        "name": name,
        "description": description,
        "kind": kind,
        "areas": _many(form, "areas"),
        "difficulties": [d for d in DIFFICULTIES if d in _many(form, "difficulties")],
        "sources": [s for s in SOURCES if s in _many(form, "sources")],
        "numerical": _one(form, "numerical") or "include",
        "score_floor": _one(form, "score_floor") or "per_question",
        "feedback_level": _one(form, "feedback_level") or "per_area",
    }
    quota = _one(form, "quota") or "none"
    if quota == "per_area":
        data["per_area_counts"] = _counts(form, "count.", area_ids, p)
    elif quota == "mix":
        data["difficulty_mix"] = _counts(form, "mix.", DIFFICULTIES, p)
    for key in (
        "question_count",
        "statements_per_question",
        "pass_percent",
        "full_detail_attempts",
        "time_limit_minutes",
    ):
        value = p.number(form, key)
        if value is not None or key == "time_limit_minutes":
            data[key] = value
    if kind == "practice":
        value = p.number(form, "practice_limit")
        if value is not None:
            data["practice_limit"] = value
    else:
        for key in (
            "max_retries",
            "min_practice_attempts",
            "prerequisite_practice_profile_id",
        ):
            value = p.number(form, key)
            if value is not None:
                data[key] = value
        cooldown = p.number(form, "cooldown_hours", decimal=True)
        if cooldown is not None:
            data["cooldown_hours"] = cooldown
        data["require_practice_pass"] = _one(form, "require_practice_pass") == "on"
        data["lock_after_pass"] = _one(form, "lock_after_pass") == "on"
    if p.messages:
        return None, p.messages
    try:
        return Profile.model_validate(data), []
    except ValidationError as exc:
        return None, [_sentence(e) for e in exc.errors()]


def _sentence(error: Mapping[str, Any]) -> str:
    loc = [str(part) for part in error.get("loc", ())]
    message = str(error.get("msg", "is not valid"))
    message = message.removeprefix("Value error, ")
    if not loc:
        return message[0].upper() + message[1:] + "."
    label = LABELS.get(loc[0], loc[0])
    detail = f" ({' '.join(loc[1:])})" if len(loc) > 1 else ""
    return f"{label}{detail}: {message}."


def values_of(profile: Profile) -> dict[str, Any]:
    """Form values that show ``profile`` in the editor."""
    data = profile.model_dump()
    if profile.per_area_counts is not None:
        data["quota"] = "per_area"
    elif profile.difficulty_mix is not None:
        data["quota"] = "mix"
    else:
        data["quota"] = "none"
    data["per_area_counts"] = profile.per_area_counts or {}
    data["difficulty_mix"] = profile.difficulty_mix or {}
    return data


def defaults_for(kind: Kind) -> dict[str, Any]:
    """The editor's starting values for a new profile (the model's defaults)."""
    return values_of(Profile(name="New profile", kind=kind)) | {"name": ""}


def raw_values(form: FormLike, area_ids: Sequence[str]) -> dict[str, Any]:
    """What was typed, shaped like ``values_of``, to re-fill a refused form."""
    data: dict[str, Any] = {
        key: _one(form, key)
        for key in LABELS
        if key
        not in ("areas", "difficulties", "sources", "per_area_counts", "difficulty_mix")
    }
    data["areas"] = _many(form, "areas")
    data["difficulties"] = _many(form, "difficulties")
    data["sources"] = _many(form, "sources")
    data["quota"] = _one(form, "quota") or "none"
    data["per_area_counts"] = {a: _one(form, f"count.{a}") for a in area_ids}
    data["difficulty_mix"] = {d: _one(form, f"mix.{d}") for d in DIFFICULTIES}
    data["require_practice_pass"] = _one(form, "require_practice_pass") == "on"
    data["lock_after_pass"] = _one(form, "lock_after_pass") == "on"
    return data


class _Named:
    """A form seen with a placeholder name when its own is empty."""

    def __init__(self, form: FormLike) -> None:
        self._form = form

    def getlist(self, key: str) -> Sequence[Any]:
        values = self._form.getlist(key)
        if key == "name" and not _one(self._form, "name"):
            return ["(unnamed)"]
        return values

    def keys(self) -> Iterable[str]:
        return self._form.keys()


def with_default_name(form: FormLike) -> FormLike:
    """``form`` with a placeholder name if none was typed (for the pool check)."""
    return _Named(form)
