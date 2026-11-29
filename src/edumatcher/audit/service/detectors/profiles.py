"""Detector profiles (design §4.3, decision D3; AG26).

A profile names the detectors a scan runs and gives every one of their
parameters: there is no shipped default, so a missing parameter is an
error, never a silent default. ``ns`` parameters are decimal strings,
``count`` integers and ``ratio`` numbers, within each parameter's bounds.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from edumatcher.audit.service.detectors.contract import Detector, Parameter

_DIGITS = re.compile(r"[0-9]{1,20}")


class ProfileError(ValueError):
    """A profile the scan cannot run; ``field`` names the offending part."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field = field


@dataclass(frozen=True)
class Profile:
    id: str
    version: str
    #: Per detector id: its parameters as numbers (ns as int).
    params: dict[str, dict[str, Any]]
    #: Per detector id: its parameters as given (a result states these).
    given: dict[str, dict[str, Any]]


def load(raw: Mapping[str, Any], registry: Mapping[str, type[Detector]], field: str = "profile") -> Profile:  # fmt: skip
    """*raw* checked against *registry*'s declarations."""
    detectors = raw.get("detectors")
    if not isinstance(detectors, Mapping) or not detectors:
        raise ProfileError(f"{field}.detectors", "A profile names at least one detector")  # fmt: skip
    params: dict[str, dict[str, Any]] = {}
    given: dict[str, dict[str, Any]] = {}
    for detector_id in sorted(detectors):
        where = f"{field}.detectors.{detector_id}"
        cls = registry.get(detector_id)
        if cls is None:
            known = ", ".join(sorted(registry)) or "none in this release"
            raise ProfileError(where, f"No detector {detector_id!r} (known: {known})")
        values = detectors[detector_id]
        if not isinstance(values, Mapping):
            raise ProfileError(where, "A detector's entry is an object of its parameters")  # fmt: skip
        declared = {p.name: p for p in cls.spec.all_parameters}
        for name in sorted(set(values) - set(declared)):
            raise ProfileError(f"{where}.{name}", f"{detector_id} has no parameter {name!r} (it has {', '.join(declared)})")  # fmt: skip
        params[detector_id] = {}
        for name, p in declared.items():
            if name not in values:
                raise ProfileError(f"{where}.{name}", f"{detector_id} needs `{name}` ({p.description}): profiles have no defaults")  # fmt: skip
            params[detector_id][name] = _value(p, values[name], f"{where}.{name}")
        given[detector_id] = {name: values[name] for name in declared}
    return Profile(str(raw["id"]), str(raw["version"]), params, given)


def _value(p: Parameter, value: Any, where: str) -> int | float:
    number: int | float
    if p.unit == "ns":
        if not isinstance(value, str) or not _DIGITS.fullmatch(value):
            raise ProfileError(where, f"`{p.name}` is nanoseconds as a decimal string")
        number = int(value)
    elif p.unit == "count":
        if isinstance(value, bool) or not isinstance(value, int):
            raise ProfileError(where, f"`{p.name}` is a whole number")
        number = value
    else:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ProfileError(where, f"`{p.name}` is a number")
        number = value
    if p.minimum is not None and number < p.minimum:
        raise ProfileError(where, f"`{p.name}` is at least {p.minimum:g}")
    if p.maximum is not None and number > p.maximum:
        raise ProfileError(where, f"`{p.name}` is at most {p.maximum:g}")
    return number
