"""Record scenario sessions, and the labelled corpus (AG27).

``record`` writes one scenario's session as an audit collection: ``OUT/
collection/`` holds ``audit.log``, the engine's persistence files, the
label manifest (``scenario_labels.json``) and, for the news scenarios, the
simulator's ``market_sim_news.db``. ``OUT/engine_config.yaml`` is the
configuration it ran with. ``corpus`` records every scenario (or some) under
one directory, pins each as an Audit GUI snapshot when given a store, and
writes ``corpus.json``.

The configuration must say ``simulation: true`` (:mod:`.marker`), checked
before anything is written.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from edumatcher.sim_scenarios import labels, scenarios
from edumatcher.sim_scenarios.config import CONFIG_YAML
from edumatcher.sim_scenarios.marker import require_simulation
from edumatcher.sim_scenarios.recorder import SEC, Session

#: Every session starts here (a Monday, 09:00 in Stockholm), so recordings
#: of the same scenario and seed are the same session.
START_NS = int(datetime(2026, 3, 2, 8, 0, tzinfo=timezone.utc).timestamp()) * SEC
COLLECTION = "collection"


def _config_text(config: Path | None) -> str:
    text = CONFIG_YAML if config is None else config.read_text(encoding="utf-8")
    raw = yaml.safe_load(text)
    require_simulation(raw if isinstance(raw, dict) else {}, str(config or "the scenario configuration"))  # fmt: skip
    return text


def record(name: str, out: Path, *, minutes: float = 10.0, seed: int = 0, config: Path | None = None) -> Path:  # fmt: skip
    """Record scenario *name* under *out*; the collection's directory."""
    sc = scenarios.CATALOGUE.get(name)
    if sc is None:
        raise KeyError(f"no scenario {name!r} (see `pm-sim-scenarios list`)")
    text = _config_text(config)
    collection = out / COLLECTION
    collection.mkdir(parents=True)
    session = Session(collection, text, START_NS, scenarios.seed_of(name, seed))
    with session.running() as s:
        found = scenarios.play(sc, s, collection, minutes, seed)
    labels.write(collection / labels.FILE, labels.Manifest(name, seed, minutes, tuple(found)))  # fmt: skip
    return collection


def corpus(out: Path, *, minutes: float = 10.0, seed: int = 0, only: list[str] | None = None, store: Path | None = None, config: Path | None = None) -> dict[str, Any]:  # fmt: skip
    """Record *only* (default every scenario) under *out*; pin each into
    *store* when given. The corpus index."""
    _config_text(config)
    names = only or list(scenarios.CATALOGUE)
    rows = []
    for name in names:
        collection = record(name, out / name, minutes=minutes, seed=seed, config=config)
        row: dict[str, Any] = {
            "scenario": name,
            "benign": scenarios.CATALOGUE[name].benign,
            "collection": str(collection.relative_to(out)),
            "labels": len(labels.read(collection / labels.FILE).labels),
            "snapshot_id": None,
        }
        if store is not None:
            from edumatcher.audit.service.snapshot import (
                AuditCollection,
                create_snapshot,
            )

            row["snapshot_id"] = create_snapshot(AuditCollection(f"scenario-{name}", collection), store).snapshot_id  # fmt: skip
        rows.append(row)
    index = {"format": 1, "seed": seed, "minutes": minutes, "scenarios": rows}
    (out / "corpus.json").write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")  # fmt: skip
    return index
