"""Scenario labels: what each episode of a scenario session is (AG27).

The manifest (``scenario_labels.json``) is written beside the collection's
``audit.log``, never into it, and pinned with the snapshot. Each label
names a pattern of design §4.2 (or a benign look-alike), its gateways,
symbol and episode window on the receipt clock (the trail's, as every read
model's), epoch nanoseconds as strings.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

FILE = "scenario_labels.json"
FORMAT = 1


@dataclass(frozen=True)
class Label:
    pattern: str
    benign: bool
    gateways: tuple[str, ...]
    symbol: str
    from_ns: int
    to_ns: int
    #: For lead/lag: the symbol that follows.
    related_symbol: str | None = None
    #: For a look-alike: the patterns it resembles.
    resembles: tuple[str, ...] = ()
    note: str = ""


@dataclass(frozen=True)
class Manifest:
    scenario: str
    seed: int
    minutes: float
    labels: tuple[Label, ...] = field(default_factory=tuple)


def write(path: Path, manifest: Manifest) -> None:
    body = {
        "format": FORMAT,
        "kind": "scenario_labels",
        "scenario": manifest.scenario,
        "seed": manifest.seed,
        "minutes": manifest.minutes,
        "clock": "receipt",
        "labels": [
            {
                "pattern": lb.pattern,
                "benign": lb.benign,
                "gateways": list(lb.gateways),
                "symbol": lb.symbol,
                "related_symbol": lb.related_symbol,
                "from_ns": str(lb.from_ns),
                "to_ns": str(lb.to_ns),
                "resembles": list(lb.resembles),
                "note": lb.note,
            }
            for lb in manifest.labels
        ],
    }
    path.write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")


def read(path: Path) -> Manifest:
    raw: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    if raw.get("kind") != "scenario_labels" or raw.get("format") != FORMAT:
        raise ValueError(f"{path} is not a scenario label manifest (format {FORMAT})")
    return Manifest(
        scenario=str(raw["scenario"]),
        seed=int(raw["seed"]),
        minutes=float(raw["minutes"]),
        labels=tuple(
            Label(
                pattern=str(x["pattern"]),
                benign=bool(x["benign"]),
                gateways=tuple(x["gateways"]),
                symbol=str(x["symbol"]),
                from_ns=int(x["from_ns"]),
                to_ns=int(x["to_ns"]),
                related_symbol=x.get("related_symbol"),
                resembles=tuple(x.get("resembles", ())),
                note=str(x.get("note", "")),
            )
            for x in raw["labels"]
        ),
    )
