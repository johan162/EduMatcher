"""Build one read-model generation of a snapshot (workplan AG9).

The only place the Audit GUI reconstructs a session, and it runs in the
worker process, never in the API (design §7.3). It reads the snapshot's
pinned records through the replay library (``normalise``, ``ordered``, the
reconstruction, detectors and episode assembler: no business rule here) and
writes, into a directory that is published only when complete:

``events.db``
    the canonical event rows of ``/events`` (zlib-compressed JSON: book
    records carry their recent trades, and rows are only read by position)
    with the columns and id tables its filters use (:mod:`filters`);
``replay.db``
    pm-audit-replay's episode index (stories, findings);
``market.db``
    the market model (heatmap, lifelines);
``explorer.db``
    one row per episode of the index, in opening order, with what the
    Explorer lists and filters (workplan AG12): the replay's summary, its
    findings (count, worst, codes), its weakest link, what in it the replay
    could not name, and for an order its lifeline's attributes;
``aggregates.json``
    the descriptive counts ``/summary``, ``/participants`` and ``/symbols``
    read (:mod:`aggregates`; workplan AG14);
``meta.json``
    what was built, from how many records, by which version and settings.
"""

from __future__ import annotations

import json
import sqlite3
import zlib
from collections import defaultdict
from collections.abc import Callable
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from edumatcher.audit.replay import index as episode_index
from edumatcher.audit.replay import reader, views
from edumatcher.audit.replay.detect import (
    DEFAULT_CLOCK_SKEW_WARN,
    Detector,
    detected,
    observed,
)
from edumatcher.audit.replay.episodes import KIND_ORDER, assemble
from edumatcher.audit.replay.facts import Fact, normalise
from edumatcher.audit.replay.ordering import ordered, pack_sort_key
from edumatcher.audit.replay.pipeline import Reconstruction
from edumatcher.audit.replay.render_text import Options, Renderer
from edumatcher.audit.service.filters import CONFIDENCES, SEVERITIES
from edumatcher.audit.service import aggregates
from edumatcher.audit.service.aggregates import AGGREGATES
from edumatcher.audit.service.market import MarketModel, epoch_ns
from edumatcher.audit.service.rows import event_row, flags
from edumatcher.audit.service.snapshot import Snapshot
from edumatcher.cli_version import package_version
from edumatcher.models.generated.order import TOPIC_ORDER_NEW

#: The detection settings the index is built with: pm-audit-replay's
#: defaults, spelled as its ``detection_key`` spells them.
DETECTION = f"strict=0 clock_skew={DEFAULT_CLOCK_SKEW_WARN:g}"
EVENTS = "events.db"
INDEX = "replay.db"
MARKET = "market.db"
EXPLORER = "explorer.db"
META = "meta.json"

#: Records between two progress reports (each may stop the build).
_STEP = 2000

#: ``report(stage, done, total)``: progress, and the build's chance to stop
#: (it raises to cancel or time out).
Report = Callable[[str, int | None, int | None], None]


def build_generation(snapshot: Snapshot, out: Path, report: Report) -> dict[str, Any]:
    """Build every read model of `snapshot` into the new directory `out`."""
    out.mkdir(parents=True)
    total = snapshot.descriptor.entries
    facts: list[Fact] = []
    report("reading", 0, total)
    for fact in ordered(normalise(snapshot.entries())):
        facts.append(fact)
        if len(facts) % _STEP == 0:
            report("reading", len(facts), total)
    report("reading", len(facts), total)

    _write_events(out / EVENTS, facts, report)

    report("indexing", None, None)
    run = Reconstruction()
    detector = Detector(run.state)
    episodes = detected(
        assemble(observed(run.run(facts), detector), run.state, run.links),
        detector,
    )
    episode_index.build(out / INDEX, episodes, run.state, snapshot.paths(), detection=DETECTION)  # fmt: skip

    report("market", None, None)
    model = MarketModel(facts)
    model.dump(out / MARKET)

    report("explorer", None, None)
    orders = model.orders()
    _write_explorer(out / EXPLORER, out / INDEX, facts, orders)

    report("aggregates", None, None)
    (out / AGGREGATES).write_text(json.dumps(aggregates.compute(facts, orders, model.rejects())), encoding="utf-8")  # fmt: skip

    meta = {
        "built_at": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "records": len(facts),
        "detection": DETECTION,
        "version": package_version(),
    }
    (out / META).write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def _write_events(path: Path, facts: list[Fact], report: Report) -> None:
    """The canonical rows, with what the ``/events`` filters query: topic,
    symbol, receipt time (ns) and run; the orders a record names; and its
    gateways (its actor, ``gateway_id``, and a trade's buyer and seller)."""
    with closing(sqlite3.connect(path)) as conn:
        conn.executescript("""
            CREATE TABLE events (
                pos INTEGER PRIMARY KEY, key TEXT NOT NULL, topic TEXT NOT NULL,
                symbol TEXT, ts INTEGER NOT NULL, run INTEGER NOT NULL,
                row BLOB NOT NULL);
            CREATE TABLE event_orders (order_id TEXT NOT NULL, pos INTEGER NOT NULL);
            CREATE TABLE event_gateways (gateway TEXT NOT NULL, pos INTEGER NOT NULL);
            """)
        for pos, f in enumerate(facts):
            p = f.payload
            conn.execute(
                "INSERT INTO events VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    pos,
                    pack_sort_key(f),
                    f.topic,
                    f.symbol,
                    epoch_ns(f.receipt_ts),
                    f.publisher_run,
                    zlib.compress(json.dumps(event_row(f)).encode(), 1),
                ),
            )
            ids = {p.get("order_id"), p.get("buy_order_id"), p.get("sell_order_id")}
            if f.kind == TOPIC_ORDER_NEW:
                ids.add(p.get("id"))
            conn.executemany(
                "INSERT INTO event_orders VALUES (?, ?)",
                [(i, pos) for i in ids if isinstance(i, str)],
            )
            gateways = {
                f.actor,
                p.get("gateway_id"),
                p.get("buy_gateway_id"),
                p.get("sell_gateway_id"),
            }
            conn.executemany(
                "INSERT INTO event_gateways VALUES (?, ?)",
                [(g, pos) for g in gateways if isinstance(g, str)],
            )
            if (pos + 1) % _STEP == 0:
                report("events", pos + 1, len(facts))
        conn.executescript("""
            CREATE INDEX events_symbol ON events (symbol, pos);
            CREATE INDEX events_ts ON events (ts);
            CREATE INDEX events_key ON events (key);
            CREATE INDEX event_orders_id ON event_orders (order_id, pos);
            CREATE INDEX event_gateways_id ON event_gateways (gateway, pos);
            """)
        conn.commit()
    report("events", len(facts), len(facts))


def _write_explorer(
    path: Path,
    index: Path,
    facts: list[Fact],
    orders: dict[tuple[str, int], dict[str, Any]],
) -> None:
    """The episodes table, from the built index (what stories read), so the
    Explorer lists exactly the episodes a story can open."""
    marked = {pack_sort_key(f): codes for f in facts if (codes := flags(f))}
    with closing(episode_index.open_readonly(index)) as conn:
        episodes = sorted(
            reader.episodes_in_window(conn), key=lambda e: e.opened_sort_key
        )
        renderer = Renderer(episodes, reader.actors(conn), Options())
        weakest: dict[int, int] = {}
        for a, b, confidence in conn.execute(
            "SELECT from_episode, to_episode, confidence FROM links"
        ):
            rank = CONFIDENCES.index(confidence) if confidence in CONFIDENCES else 0
            for e in (a, b):
                weakest[e] = min(weakest.get(e, rank), rank)
        unknown: dict[int, set[str]] = defaultdict(set)
        for episode_id, key in conn.execute("SELECT episode_id, sort_key FROM episode_events"):  # fmt: skip
            unknown[episode_id].update(marked.get(key, ()))
    with closing(sqlite3.connect(path)) as out:
        out.executescript("""
            CREATE TABLE episodes (
                pos INTEGER PRIMARY KEY, episode_id INTEGER NOT NULL UNIQUE,
                kind TEXT NOT NULL, anchor TEXT NOT NULL, actor TEXT, symbol TEXT,
                run INTEGER NOT NULL, opened_ns INTEGER NOT NULL, closed_ns INTEGER,
                opened TEXT NOT NULL, closed TEXT, outcome TEXT NOT NULL,
                summary TEXT NOT NULL, correlation_id TEXT,
                findings INTEGER NOT NULL, worst TEXT, worst_rank INTEGER,
                weakest_link TEXT, weakest_rank INTEGER, unknown TEXT NOT NULL,
                side TEXT, type TEXT, end_kind TEXT, lifetime_ns INTEGER, phase TEXT);
            CREATE TABLE episode_codes (episode_id INTEGER NOT NULL, code TEXT NOT NULL);
            """)
        for pos, e in enumerate(episodes):
            found = views.findings(e)
            worst = max((SEVERITIES.index(a.severity) for a in found if a.severity in SEVERITIES), default=None)  # fmt: skip
            run = e.events[0].fact.publisher_run if e.events else 0
            order = orders.get((e.anchor_key, run), {}) if e.kind == KIND_ORDER else {}
            link_rank = weakest.get(e.episode_id)
            out.execute(
                "INSERT INTO episodes VALUES "
                "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    pos,
                    e.episode_id,
                    e.kind,
                    e.anchor_key,
                    e.actor,
                    e.symbol,
                    run,
                    epoch_ns(e.opened_ts),
                    epoch_ns(e.closed_ts) if e.closed_ts else None,
                    e.opened_ts.isoformat(),
                    e.closed_ts.isoformat() if e.closed_ts else None,
                    e.outcome,
                    renderer.summary(e),
                    e.correlation_id,
                    len(found),
                    SEVERITIES[worst] if worst is not None else None,
                    worst,
                    CONFIDENCES[link_rank] if link_rank is not None else None,
                    link_rank,
                    json.dumps(sorted(unknown.get(e.episode_id, ()))),
                    order.get("side"),
                    order.get("type"),
                    order.get("end"),
                    order.get("lifetime"),
                    order.get("phase"),
                ),
            )
            out.executemany(
                "INSERT INTO episode_codes VALUES (?, ?)",
                [(e.episode_id, code) for code in sorted({a.code for a in found})],
            )
        out.executescript("""
            CREATE INDEX episodes_kind ON episodes (kind, pos);
            CREATE INDEX episodes_actor ON episodes (actor, pos);
            CREATE INDEX episodes_symbol ON episodes (symbol, pos);
            CREATE INDEX episodes_anchor ON episodes (anchor);
            CREATE INDEX episodes_chain ON episodes (correlation_id);
            CREATE INDEX episode_codes_code ON episode_codes (code, episode_id);
            """)
        out.commit()


__all__ = [
    "DETECTION",
    "EVENTS",
    "EXPLORER",
    "INDEX",
    "MARKET",
    "META",
    "Report",
    "build_generation",
]
