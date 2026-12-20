"""Deterministic episode grouping (design §4.3, AG26).

One burst must not become many alerts: a key's qualifying windows that
touch, or lie within ``gap_ns`` of each other, are one group. The result
depends only on the candidates, never on their order: candidates are
sorted by key and time first, groups are ordered by start then key, and a
group's id is a hash of the detector, its key and its first window. Every
component candidate is kept, with its evidence.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Candidate:
    key: str
    start: int
    end: int
    value: float
    strength: float | None
    inputs: Mapping[str, Any] = field(default_factory=dict)
    evidence: tuple[str, ...] = ()
    explanation: str = ""


def _component(c: Candidate) -> dict[str, Any]:
    return {
        "from_ns": str(c.start),
        "to_ns": str(c.end),
        "value": c.value,
        "strength": c.strength,
        "inputs": dict(c.inputs),
        "evidence": list(c.evidence),
        "explanation": c.explanation,
    }


def group(detector: str, version: str, candidates: Iterable[Candidate], gap_ns: int) -> list[dict[str, Any]]:  # fmt: skip
    runs: list[list[Candidate]] = []
    for c in sorted(candidates, key=lambda c: (c.key, c.start, c.end)):
        last = runs[-1][-1] if runs else None
        if last is not None and last.key == c.key and c.start - last.end <= gap_ns:
            runs[-1].append(c)
        else:
            runs.append([c])
    runs.sort(key=lambda r: (r[0].start, r[0].key))
    return [
        {
            "id": hashlib.sha256(f"{detector}|{version}|{r[0].key}|{r[0].start}".encode()).hexdigest()[:16],  # fmt: skip
            "key": r[0].key,
            "from_ns": str(r[0].start),
            "to_ns": str(r[-1].end),
            "strength": max((c.strength for c in r if c.strength is not None), default=None),  # fmt: skip
            "components": [_component(c) for c in r],
        }
        for r in runs
    ]
