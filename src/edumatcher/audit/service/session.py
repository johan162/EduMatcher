"""The Audit GUI's read service: collections, snapshots, jobs, and reads of a
snapshot's prepared read models, as the ``/api/v1/audit`` routes need them.

The API process never reconstructs (workplan AG9, design §7.3): a snapshot is
read only through a *generation* the worker built (:mod:`build`) and
published (:mod:`generations`). Pinning a snapshot queues its ``prepare``
job; until a generation exists every read is :class:`NotPrepared`, naming
that job. A reader resolves one generation and stays on it, so a page, a
cursor or a story never moves onto a rebuild; a cursor into a generation
that has since been removed is :class:`GenerationExpired`.

The one worker process is started and watched from here
(:class:`WorkerLauncher`). A job whose worker died is failed with
``WORKER_LOST`` on the next job read; queued jobs are failed if their worker
exited before claiming them, and running jobs have their scratch removed.

Nothing here knows HTTP. Failures are typed exceptions the router maps to
statuses: :class:`SnapshotUnavailable`, :class:`UnknownCollection`,
:class:`UnknownEntity`, :class:`AmbiguousRun`, :class:`AmbiguousId`,
:class:`CapabilityUnavailable`, :class:`EmptyWindow`, :class:`NotPrepared`,
:class:`GenerationExpired`, :class:`UnknownJob`.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import zlib
from collections import Counter, OrderedDict
from collections.abc import Iterable, Mapping
from contextlib import closing
from pathlib import Path
from typing import Any

from edumatcher.audit.rawlines import audit_files
from edumatcher.audit.replay import episodes as replay_episodes
from edumatcher.audit.replay import index as episode_index
from edumatcher.audit.replay import reader, render_json
from edumatcher.audit.replay import anomalies as codes
from edumatcher.audit.replay.anomalies import SEVERITY_INFO
from edumatcher.audit.replay.render_text import Options
from edumatcher.audit.replay.views import at_least
from edumatcher.audit.service import forensics, generations
from edumatcher.audit.service.capabilities import Capability, Reason
from edumatcher.audit.service.errors import (
    CapabilityUnavailable,
    EmptyWindow,
    UnknownEntity,
)
from edumatcher.audit.service.filters import (
    CONFIDENCES as LINK_ORDER,
    EVENTS,
    SEVERITIES,
    Filter,
)
from edumatcher.audit.service.filters import parse as parse_filter
from edumatcher.audit.service import claims, simcontext
from edumatcher.audit.service import flows as flows_model
from edumatcher.audit.service import illustrations
from edumatcher.audit.rawlines import iso_ns
from edumatcher.config_artifact import decode as decode_artifact
from edumatcher.models.generated.auction import (
    PREFIX_AUCTION_INDICATIVE,
    PREFIX_AUCTION_RESULT,
)
from edumatcher.models.generated.circuit_breaker import (
    PREFIX_CIRCUIT_BREAKER_HALT,
    PREFIX_CIRCUIT_BREAKER_RESUME,
)
from edumatcher.models.generated.order import (
    PREFIX_ORDER_CANCELLED,
    PREFIX_ORDER_TRIGGERED,
    TOPIC_ORDER_NEW,
)
from edumatcher.models.generated.system import TOPIC_STARTUP
from edumatcher.models.generated.trade import TOPIC_TRADE_EXECUTED
from edumatcher.audit.service.findings import BEHAVIOUR, CONSISTENCY, LANES, lane_of
from edumatcher.audit.service.build import DETECTION
from edumatcher.audit.service.jobs import (
    PREPARE,
    SCAN,
    SUCCEEDED,
    VERIFY,
    Job,
    JobStore,
)
from edumatcher.audit.service.review import FILE as REVIEW_DB
from edumatcher.audit.service.review import ReviewStore
from edumatcher.cli_version import package_version
from edumatcher.audit.service.market import MarketModel
from edumatcher.audit.service.rows import ns_as_strings
from edumatcher.audit.service.snapshot import (
    AuditCollection,
    Snapshot,
    SnapshotDescriptor,
    SnapshotUnavailable,
    create_snapshot,
    open_snapshot,
)

#: Story entity kinds the routes accept -> the replay's episode kinds.
ENTITY_KINDS: Mapping[str, str] = {
    "order": replay_episodes.KIND_ORDER,
    "trade": replay_episodes.KIND_TRADE,
    "quote": replay_episodes.KIND_QUOTE,
    "oco": replay_episodes.KIND_OCO,
    "combo": replay_episodes.KIND_COMBO,
    "command": replay_episodes.KIND_COMMAND,
}

#: Seconds without a heartbeat after which a running job's worker is presumed
#: dead (the worker beats every second).
STALE_AFTER = 10.0
#: Generation views kept open: the current one and one a cursor still pages.
_VIEWS = 4
#: ``/events`` counts its matches exactly up to here, and says "at least"
#: beyond (design §8.1: never one page's length as the total).
COUNT_CAP = 10_000
#: Ids an ambiguous prefix lists.
MAX_MATCHES = 20
#: The causal graph's bounds (design §8.1: depth 1 by default, at most 3
#: levels and 200 nodes).
GRAPH_DEPTH = 1
GRAPH_MAX_DEPTH = 3
GRAPH_NODE_CAP = 200
#: Records an illustration reads at most (one window's); past it, the
#: request is refused rather than cut silently.
ILLUSTRATION_RECORDS = 50_000


class TooManyRecords(ValueError):
    """An illustration's window holds more records than it reads."""


#: Frames per ``/frames`` response before they are bucketed (design §8.1).
FRAME_BUDGET = 2000
#: A pause between two frames longer than this is skipped by a player and
#: listed (design §9.11.1 rule 4).
FRAME_IDLE_NS = 5_000_000_000
#: Episode filter fields -> their column in explorer.db (build.py).
_EPISODE_COLUMNS = {
    "kind": "kind",
    "outcome": "outcome",
    "gateway": "actor",
    "symbol": "symbol",
    "id": "anchor",
    "chain": "correlation_id",
    "run": "run",
    "side": "side",
    "type": "type",
    "end": "end_kind",
    "lifetime": "lifetime_ns",
    "phase": "phase",
}
#: Ordered episode fields -> (rank column, values weakest first).
_EPISODE_RANKS = {
    "severity": ("worst_rank", SEVERITIES),
    "confidence": ("weakest_rank", LINK_ORDER),
}
#: Episode filter fields that mean the same on raw events (the Raw toggle).
_RAW_FIELDS = ("gateway", "symbol", "run")
#: The replay's findings about the evidence itself, counted on Integrity &
#: Coverage (design §9.7): lost or reordered records, recorder and engine
#: restarts, missing configuration and envelopes, what the tool could not
#: read or name.
EVIDENCE_CODES = (
    codes.ESEQ_GAP,
    codes.ESEQ_DISCONTINUITY,
    codes.SEQ_GAP,
    codes.RECORDER_RESTART,
    codes.RUN_SEQ_CHANGE,
    codes.CONFIG_NOT_RECORDED,
    codes.ENVELOPE_MISSING,
    codes.LATE_ARRIVAL,
    codes.PARSE_FAILURE,
    codes.UNKNOWN_TOPIC,
    codes.UNKNOWN_ENUM,
    codes.TICK_SCALE_UNKNOWN,
)
#: Engine, client and receipt clocks that disagree.
CLOCK_CODES = (codes.CLOCK_SKEW, codes.CLIENT_CLOCK_ABSURD)
#: Link confidences, strongest first (the replay's labels).
CONFIDENCES = ("RECORDED", "CERTAIN", "STRONG", "HEURISTIC", "NONE")
_JOBS_DB = "jobs.db"
_SCRATCH = "scratch"


class UnknownCollection(LookupError):
    """No configured collection has this id."""


class UnknownJob(LookupError):
    """No job has this id."""


class AmbiguousRun(Exception):
    """The entity appears in more than one engine run; name one (``runs``
    are publisher runs, as ``/events`` reports them)."""

    def __init__(self, runs: list[int]) -> None:
        super().__init__(
            f"the id appears in runs {', '.join(map(str, runs))}: pass run_id"
        )
        self.runs = runs


class NotPrepared(Exception):
    """The snapshot has no read models yet; `job` builds them."""

    def __init__(self, job: Job) -> None:
        super().__init__(
            f"snapshot {job.snapshot_id} is being prepared (job {job.job_id}, "
            f"{job.state}); read it once the job has succeeded"
        )
        self.job = job


class GenerationExpired(Exception):
    """A cursor's generation has been replaced and removed."""

    def __init__(self, snapshot_id: str, generation: int, current: int | None) -> None:
        super().__init__(
            f"generation {generation} of {snapshot_id} was replaced (now "
            f"{current}) and removed; start the listing again"
        )
        self.generation = generation
        self.current = current


class AmbiguousId(Exception):
    """An id prefix matches several entities: ``matches`` lists them (at most
    :data:`MAX_MATCHES`, ``more`` when there are others), never the first."""

    def __init__(self, matches: list[str], more: bool) -> None:
        super().__init__(
            f"the prefix matches {len(matches)}{'+' if more else ''} ids: "
            "pass more of it"
        )
        self.matches = matches
        self.more = more


def _event_where(flt: Filter, start: int) -> tuple[str, list[Any]]:
    """*flt* over ``events`` (build.py's columns) from position *start*: every
    value a bound parameter, never part of the SQL text."""
    clauses: list[str] = ["pos >= ?"]
    args: list[Any] = [start]
    for c in flt.clauses:
        marks = ", ".join("?" * len(c.values))
        values = list(c.values)
        if c.field == "topic":
            clauses.append("(" + " OR ".join(["substr(topic, 1, ?) = ?"] * len(values)) + ")")  # fmt: skip
            for v in values:
                args += [len(str(v)), v]
            continue
        if c.field == "symbol":
            clauses.append(f"symbol IN ({marks})")
        elif c.field == "gateway":
            clauses.append(f"pos IN (SELECT pos FROM event_gateways WHERE gateway IN ({marks}))")  # fmt: skip
        elif c.field == "order":
            clauses.append(f"pos IN (SELECT pos FROM event_orders WHERE order_id IN ({marks}))")  # fmt: skip
        else:  # time, run: ordered columns
            column = "ts" if c.field == "time" else "run"
            op = "IN" if c.op == ":" else c.op
            clauses.append(f"{column} {op} ({marks})" if op == "IN" else f"{column} {op} ?")  # fmt: skip
        args += values
    return " AND ".join(clauses), args


def _episode_where(
    flt: Filter, start: int, window: tuple[int | None, int | None]
) -> tuple[str, list[Any]]:
    """*flt* over explorer.db's ``episodes`` from position *start*, within the
    window (an episode overlapping it): every value a bound parameter."""
    clauses: list[str] = ["pos >= ?"]
    args: list[Any] = [start]
    lo, hi = window
    if hi is not None:
        clauses.append("opened_ns < ?")
        args.append(hi)
    if lo is not None:
        clauses.append("(closed_ns IS NULL OR closed_ns >= ?)")
        args.append(lo)
    for c in flt.clauses:
        values = list(c.values)
        marks = ", ".join("?" * len(values))
        if c.field == "code":
            clauses.append(f"episode_id IN (SELECT episode_id FROM episode_codes WHERE code IN ({marks}))")  # fmt: skip
        elif c.field in _EPISODE_RANKS:
            column, order = _EPISODE_RANKS[c.field]
            values = [order.index(str(v)) for v in values]
            clauses.append(f"{column} IN ({marks})" if c.op == ":" else f"{column} {c.op} ?")  # fmt: skip
        else:
            column = _EPISODE_COLUMNS[c.field]
            clauses.append(f"{column} IN ({marks})" if c.op == ":" else f"{column} {c.op} ?")  # fmt: skip
        args += values
    return " AND ".join(clauses), args


def _episode_row(
    r: sqlite3.Row, window: tuple[int | None, int | None]
) -> dict[str, Any]:
    lo, hi = window
    closed = r["closed_ns"]
    return dict(
        ns_as_strings(
            {
                "id": r["episode_id"],
                "kind": r["kind"],
                "anchor": r["anchor"],
                "actor": r["actor"],
                "symbol": r["symbol"],
                "run": r["run"],
                "opened": r["opened"],
                "closed": r["closed"],
                "opened_ns": r["opened_ns"],
                "closed_ns": closed,
                "outcome": r["outcome"],
                "summary": r["summary"],
                "correlation_id": r["correlation_id"],
                "findings": r["findings"],
                "worst": r["worst"],
                "weakest_link": r["weakest_link"],
                "unknown": json.loads(r["unknown"]),
                "side": r["side"],
                "type": r["type"],
                "end": r["end_kind"],
                "lifetime_ns": r["lifetime_ns"],
                "phase": r["phase"],
                # Cut by the window, or still open when the records end: its
                # lifecycle is the recorded one, never a violation (§11.2 #3).
                "start_censored": lo is not None and r["opened_ns"] < lo,
                "end_censored": closed is None or (hi is not None and closed >= hi),
            }
        )
    )


def raw_scope(flt: Filter, window: tuple[int | None, int | None]) -> dict[str, Any]:
    """The ``/events`` filter that keeps an episode filter's scope: the
    clauses raw records share (gateway, symbol, run) and the window as
    receipt-time bounds; the rest, which no raw record has, are named."""
    kept = " ".join(c.text for c in flt.clauses if c.field in _RAW_FIELDS)
    dropped = [c.text for c in flt.clauses if c.field not in _RAW_FIELDS]
    lo, hi = window
    extra = [("time", ">=", str(lo))] if lo is not None else []
    if hi is not None:
        extra.append(("time", "<", str(hi)))
    return {"q": parse_filter(EVENTS, kept, extra).text, "dropped": dropped}


class GenerationView:
    """Reads of one published generation of one snapshot."""

    def __init__(
        self, descriptor: SnapshotDescriptor, snapshot_dir: Path, generation: int
    ) -> None:
        self.descriptor = descriptor
        self.generation = generation
        self._snapshot_dir = snapshot_dir
        self._dir = generations.path(snapshot_dir, generation)
        self._findings: list[dict[str, Any]] | None = None
        self._market: MarketModel | None = None
        self._links: dict[int, list[tuple[int, dict[str, Any]]]] | None = None
        self._aggregates: dict[str, Any] | None = None
        self._lock = threading.Lock()

    # -- events ---------------------------------------------------------

    def events(
        self, flt: Filter, start: int, limit: int
    ) -> tuple[list[dict[str, Any]], int | None]:
        """Up to *limit* matching rows from position *start*, and the
        position to continue from (None when none follow)."""
        where, args = _event_where(flt, start)
        with closing(_readonly(self._dir / "events.db")) as conn:
            rows = conn.execute(
                f"SELECT pos, row FROM events WHERE {where} ORDER BY pos LIMIT ?",
                [*args, limit + 1],
            ).fetchall()
        resume = rows[limit][0] if len(rows) > limit else None
        return [json.loads(zlib.decompress(r)) for _, r in rows[:limit]], resume

    def count(self, flt: Filter) -> dict[str, Any]:
        """How many records *flt* matches in all: exact up to
        :data:`COUNT_CAP`, a lower bound beyond."""
        where, args = _event_where(flt, 0)
        with closing(_readonly(self._dir / "events.db")) as conn:
            (n,) = conn.execute(
                f"SELECT count(*) FROM (SELECT 1 FROM events WHERE {where} LIMIT ?)",
                [*args, COUNT_CAP + 1],
            ).fetchone()
        if n > COUNT_CAP:
            return {"value": COUNT_CAP, "qualifier": "lower_bound"}
        return {"value": int(n), "qualifier": "exact"}

    # -- stories --------------------------------------------------------

    def story(
        self, entity_kind: str, entity_id: str, run_id: int | None, depth: int
    ) -> tuple[str, dict[str, list[dict[str, Any]]]]:
        """The id *entity_id* (a prefix will do) resolves to, and its episodes
        and everything within *depth* links, as the replay's JSON objects,
        never crossing into another engine run. A prefix of several ids is
        :class:`AmbiguousId`."""
        self._require(Capability.STORIES)
        kind = ENTITY_KINDS[entity_kind]
        with closing(episode_index.open_readonly(self._dir / "replay.db")) as conn:
            matches = reader.anchors_with_prefix(conn, kind, entity_id, MAX_MATCHES + 1)
            if len(matches) > 1 and matches[0] != entity_id:
                raise AmbiguousId(matches[:MAX_MATCHES], len(matches) > MAX_MATCHES)
            if not matches:
                raise UnknownEntity(f"no {entity_kind} {entity_id!r} in this snapshot")
            anchor = matches[0]
            seeds = reader.episodes_by_anchor(conn, kind, anchor)
            runs = sorted({_run_of(e) for e in seeds})
            if run_id is not None:
                seeds = [e for e in seeds if _run_of(e) == run_id]
            elif len(runs) > 1:
                raise AmbiguousRun(runs)
            if not seeds:
                raise UnknownEntity(f"no {entity_kind} {entity_id!r} in this snapshot")
            run = _run_of(seeds[0])
            walked = [
                e for e in reader.walk(conn, seeds, depth=depth) if _run_of(e) == run
            ]
            objects = render_json.objects(walked, reader.actors(conn), Options())
        out: dict[str, list[dict[str, Any]]] = {
            "episodes": [],
            "beats": [],
            "links": [],
            "anomalies": [],
        }
        for obj in objects:
            kind = obj.pop("type")
            if kind == render_json.TYPE_BEAT:
                obj["fields"] = ns_as_strings(obj["fields"])
            out[f"{kind}s" if kind != "anomaly" else "anomalies"].append(obj)
        runs_by_id = {e.episode_id: _run_of(e) for e in walked}
        for episode in out["episodes"]:
            episode["run"] = runs_by_id[episode["id"]]
        for anomaly in out["anomalies"]:
            anomaly["lane"] = lane_of(anomaly["code"])
        return anchor, out

    # -- findings -------------------------------------------------------

    def findings(self) -> list[dict[str, Any]]:
        """Every replay finding (worst first, then by time) and, when a
        matching pm-sim-forensics report is attached, its failed, broken and
        skipped checks after the replay's of the same severity; each row in
        its lane."""
        self._require(Capability.STORIES)
        with self._lock:
            if self._findings is None:
                with closing(
                    episode_index.open_readonly(self._dir / "replay.db")
                ) as conn:
                    episodes = reader.episodes_in_window(conn)
                rows = []
                for obj in render_json.anomalies(episodes, severity=SEVERITY_INFO):
                    obj.pop("type", None)
                    obj.pop("story", None)
                    obj["lane"] = lane_of(obj["code"])
                    obj["origin"] = "replay"
                    rows.append(obj)
                if self.descriptor.capabilities[Capability.FORENSICS].available:
                    rows += forensics.findings(self._snapshot_dir)
                rows.sort(key=lambda row: at_least(row["severity"]))
                self._findings = self._placed(rows)
            return self._findings

    def _placed(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Each finding with its position in the snapshot's ordered list (a
        card's address, stable within a generation), its episode's symbol
        and gateway, and how often its code recurs."""
        recurrence = Counter(r["code"] for r in rows)
        ids = sorted({r["episode"] for r in rows if r.get("episode") is not None})
        scope: dict[int, tuple[str | None, str | None]] = {}
        if ids:
            with closing(_readonly(self._dir / "explorer.db")) as conn:
                marks = ", ".join("?" * len(ids))
                for episode_id, symbol, actor in conn.execute(
                    f"SELECT episode_id, symbol, actor FROM episodes WHERE episode_id IN ({marks})",  # fmt: skip
                    ids,
                ):
                    scope[episode_id] = (symbol, actor)
        seen: Counter[str] = Counter()
        for pos, r in enumerate(rows):
            symbol, gateway = scope.get(r.get("episode") or -1, (None, None))
            ref = finding_ref(r)
            seen[ref] += 1
            if seen[ref] > 1:
                ref = f"{ref}#{seen[ref]}"
            r.update(pos=pos, symbol=symbol, gateway=gateway, recurrence=recurrence[r["code"]], ref=ref)  # fmt: skip
        return rows

    def rules(self) -> dict[str, Any]:
        """What produced the findings: detection settings, index rules, version."""
        meta = json.loads((self._dir / "meta.json").read_text(encoding="utf-8"))
        with closing(episode_index.open_readonly(self._dir / "replay.db")) as conn:
            rules = episode_index.read_meta(conn, episode_index.META_RULES_VERSION)
        return {
            "detection": meta.get("detection"),
            "rules_version": int(rules) if rules is not None else None,
            "version": meta.get("version"),
        }

    def finding_card(self, pos: int) -> dict[str, Any]:
        """Finding *pos* and its evidence card (design §9.6): the claim, what
        it does not establish, counter-explanations (the snapshot's gaps
        first, for a consistency finding), the rule and what it measured,
        and the episode and source lines behind it."""
        rows = self.findings()
        if pos >= len(rows):
            raise UnknownEntity(
                f"no finding {pos} in this snapshot ({len(rows)} findings)"
            )
        row = rows[pos]
        base = claims.card(row["code"])
        counters = list(base.counter_explanations)
        gaps = sum(g.kind == "gap" for g in self.descriptor.gaps)
        if row["lane"] == CONSISTENCY and gaps:
            counters.insert(0, claims.gap_counter(gaps))
        episode = None
        if row.get("episode") is not None:
            with closing(_readonly(self._dir / "explorer.db")) as conn:
                conn.row_factory = sqlite3.Row
                found = conn.execute(
                    "SELECT * FROM episodes WHERE episode_id = ?", (row["episode"],)
                ).fetchone()
            episode = _episode_row(found, (None, None)) if found is not None else None
        return {
            "finding": row,
            "card": {
                "claim": base.claim,
                "not_established": base.not_established,
                "counter_explanations": counters,
                "rule": {
                    "code": row["code"],
                    "lane": row["lane"],
                    "severity": row["severity"],
                    "measured": row["detail"],
                    "check": row.get("check"),
                    **self.rules(),
                },
            },
            "episode": episode,
            "sources": [row["source"]] if row.get("source") else [],
        }

    # -- explorer -------------------------------------------------------

    def episodes(
        self,
        flt: Filter,
        start: int,
        limit: int,
        window: tuple[int | None, int | None],
    ) -> tuple[list[dict[str, Any]], int | None, dict[str, Any]]:
        """Up to *limit* matching episodes from position *start* in opening
        order, the position to continue from, and their total."""
        where, args = _episode_where(flt, start, window)
        count_where, count_args = _episode_where(flt, 0, window)
        with closing(_readonly(self._dir / "explorer.db")) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                f"SELECT * FROM episodes WHERE {where} ORDER BY pos LIMIT ?",
                [*args, limit + 1],
            ).fetchall()
            (n,) = conn.execute(
                f"SELECT count(*) FROM (SELECT 1 FROM episodes WHERE {count_where} LIMIT ?)",  # fmt: skip
                [*count_args, COUNT_CAP + 1],
            ).fetchone()
        total = (
            {"value": COUNT_CAP, "qualifier": "lower_bound"}
            if n > COUNT_CAP
            else {"value": int(n), "qualifier": "exact"}
        )
        resume = rows[limit]["pos"] if len(rows) > limit else None
        return [_episode_row(r, window) for r in rows[:limit]], resume, total

    def episode(self, episode_id: int) -> dict[str, Any]:
        """One episode: its row, its own findings, and its records in full."""
        with closing(_readonly(self._dir / "explorer.db")) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT * FROM episodes WHERE episode_id = ?", (episode_id,)
            ).fetchone()
        if row is None:
            raise UnknownEntity(f"no episode {episode_id} in this snapshot")
        with closing(episode_index.open_readonly(self._dir / "replay.db")) as conn:
            findings = [
                {
                    "code": a["code"],
                    "severity": a["severity"],
                    "lane": lane_of(a["code"]),
                    "receipt_ts": a["receipt_ts"],
                    "detail": a["detail"],
                    "source": {"file": a["file"], "line": a["line_no"]},
                }
                for a in conn.execute(
                    "SELECT * FROM anomalies WHERE episode_id = ? ORDER BY sort_key",
                    (episode_id,),
                )
            ]
            members = conn.execute(
                "SELECT sort_key, role FROM episode_events WHERE episode_id = ? "
                "ORDER BY seq_in_ep",
                (episode_id,),
            ).fetchall()
        keys = [m["sort_key"] for m in members]
        with closing(_readonly(self._dir / "events.db")) as conn:
            marks = ", ".join("?" * len(keys))
            by_key = (
                {
                    k: json.loads(zlib.decompress(r))
                    for k, r in conn.execute(
                        f"SELECT key, row FROM events WHERE key IN ({marks})", keys
                    )
                }
                if keys
                else {}
            )
        events = [
            {**by_key[m["sort_key"]], "role": m["role"]}
            for m in members
            if m["sort_key"] in by_key
        ]
        return {
            "episode": _episode_row(row, (None, None)),
            "findings": findings,
            "events": events,
        }

    def graph(self, root: int, depth: int, recorded_only: bool) -> dict[str, Any]:
        """The episodes within *depth* links of *root* (breadth first, at most
        :data:`GRAPH_NODE_CAP`), the links among them, and per node how many
        neighbours were left out (beyond the depth or the cap)."""
        adjacency = self._adjacency()
        keep = (lambda c: c == "RECORDED") if recorded_only else (lambda c: True)
        levels: dict[int, int] = {}
        with closing(_readonly(self._dir / "explorer.db")) as conn:
            if conn.execute("SELECT 1 FROM episodes WHERE episode_id = ?", (root,)).fetchone() is None:  # fmt: skip
                raise UnknownEntity(f"no episode {root} in this snapshot")
        levels[root] = 0
        frontier = [root]
        truncated = False
        for level in range(1, depth + 1):
            reached: list[int] = []
            for node in frontier:
                for other, link in adjacency.get(node, ()):
                    if other in levels or not keep(link["confidence"]):
                        continue
                    if len(levels) >= GRAPH_NODE_CAP:
                        truncated = True
                        continue
                    levels[other] = level
                    reached.append(other)
            frontier = reached
        edges: dict[tuple[int, int, str], dict[str, Any]] = {}
        more: dict[int, int] = {}
        for node in levels:
            left_out = set()
            for other, link in adjacency.get(node, ()):
                if not keep(link["confidence"]):
                    continue
                if other in levels:
                    edges[(link["from"], link["to"], link["relation"])] = link
                else:
                    left_out.add(other)
            more[node] = len(left_out)
        with closing(_readonly(self._dir / "explorer.db")) as conn:
            conn.row_factory = sqlite3.Row
            ids = list(levels)
            marks = ", ".join("?" * len(ids))
            rows = conn.execute(f"SELECT * FROM episodes WHERE episode_id IN ({marks}) ORDER BY pos", ids).fetchall()  # fmt: skip
        nodes = [
            {**_episode_row(r, (None, None)), "level": levels[r["episode_id"]], "more": more[r["episode_id"]]}  # fmt: skip
            for r in rows
        ]
        return {
            "root": root,
            "depth": depth,
            "recorded_only": recorded_only,
            "node_cap": GRAPH_NODE_CAP,
            "truncated": truncated,
            "omitted": len({o for n in levels for o, link in adjacency.get(n, ()) if keep(link["confidence"]) and o not in levels}),  # fmt: skip
            "nodes": nodes,
            "edges": [{**e, "recorded": e["confidence"] == "RECORDED"} for _, e in sorted(edges.items())],  # fmt: skip
        }

    def orders(
        self, flt: Filter, window: tuple[int | None, int | None]
    ) -> list[dict[str, Any]]:
        """The admitted orders (order episodes with a lifeline) *flt* passes:
        the Pivot's population, as explorer.db's rows."""
        where, args = _episode_where(flt, 0, window)
        with closing(_readonly(self._dir / "explorer.db")) as conn:
            conn.row_factory = sqlite3.Row
            return [
                dict(r)
                for r in conn.execute(
                    f"SELECT * FROM episodes WHERE {where} AND kind = ? AND phase IS NOT NULL "  # fmt: skip
                    "ORDER BY pos",
                    [*args, replay_episodes.KIND_ORDER],
                )
            ]

    def _adjacency(self) -> dict[int, list[tuple[int, dict[str, Any]]]]:
        with self._lock:
            if self._links is None:
                links: dict[int, list[tuple[int, dict[str, Any]]]] = {}
                with closing(episode_index.open_readonly(self._dir / "replay.db")) as conn:  # fmt: skip
                    for a, b, relation, confidence, evidence in conn.execute(
                        "SELECT from_episode, to_episode, relation, confidence, evidence FROM links"  # fmt: skip
                    ):
                        link = {"from": a, "to": b, "relation": relation, "confidence": confidence, "evidence": evidence}  # fmt: skip
                        links.setdefault(a, []).append((b, link))
                        links.setdefault(b, []).append((a, link))
                self._links = links
            return self._links

    # -- aggregates -----------------------------------------------------

    def aggregates(self) -> dict[str, Any]:
        """The generation's descriptive counts (aggregates.json, AG14)."""
        with self._lock:
            loaded = self._aggregates
            if loaded is None:
                loaded = json.loads((self._dir / "aggregates.json").read_text(encoding="utf-8"))  # fmt: skip
                self._aggregates = loaded
            return loaded

    def lanes(self) -> dict[str, dict[str, Any]]:
        """Findings per lane but the behavioural one, which is a scan's
        (:meth:`AuditService.behaviour_lane`), not the replay's."""
        counts = Counter(r["lane"] for r in self.findings())
        return {
            lane: {"available": True, "reason": None, "count": counts.get(lane, 0)}
            for lane in LANES
            if lane != BEHAVIOUR
        }

    # -- integrity & coverage -------------------------------------------

    def index_counts(self) -> dict[str, Any]:
        """From the episode index, never the records: per evidence and clock
        code its count and first occurrence (zero is a measured zero), links
        per confidence, the rules version; and the build's metadata."""
        wanted = (*EVIDENCE_CODES, *CLOCK_CODES)
        found: dict[str, dict[str, Any]] = {
            c: {"count": 0, "first": None} for c in wanted
        }
        with closing(episode_index.open_readonly(self._dir / "replay.db")) as conn:
            marks = ", ".join("?" * len(wanted))
            for code, n in conn.execute(
                f"SELECT code, count(*) FROM anomalies WHERE code IN ({marks}) GROUP BY code",  # fmt: skip
                wanted,
            ):
                row = conn.execute(
                    "SELECT receipt_ts, detail, file, line_no, severity FROM anomalies "
                    "WHERE code = ? ORDER BY sort_key LIMIT 1",
                    (code,),
                ).fetchone()
                found[code] = {
                    "count": int(n),
                    "first": {
                        "receipt_ts": row["receipt_ts"],
                        "severity": row["severity"],
                        "detail": row["detail"],
                        "source": {"file": row["file"], "line": row["line_no"]},
                    },
                }
            links: dict[str, int] = dict.fromkeys(CONFIDENCES, 0)
            for confidence, n in conn.execute(
                "SELECT confidence, count(*) FROM stated_links GROUP BY confidence"
            ):
                links[str(confidence)] = int(n)
            rules = episode_index.read_meta(conn, episode_index.META_RULES_VERSION)
        meta = json.loads((self._dir / "meta.json").read_text(encoding="utf-8"))
        return {
            "evidence": {c: found[c] for c in EVIDENCE_CODES},
            "clocks": {c: found[c] for c in CLOCK_CODES},
            "links": links,
            "rules_version": int(rules) if rules is not None else None,
            "meta": meta,
        }

    # -- market ---------------------------------------------------------

    def heatmap(
        self, symbol: str, start: int | None, end: int | None, bins: int
    ) -> dict[str, Any]:
        """*symbol*'s depth heatmap (:meth:`MarketModel.heatmap`)."""
        self._require(Capability.BOOK)
        return dict(
            ns_as_strings(self._market_model().heatmap(symbol, start, end, bins))
        )

    def book(self, symbol: str, at: int) -> dict[str, Any]:
        """*symbol*'s recorded book at the cursor (:meth:`MarketModel.book_at`)."""
        self._require(Capability.BOOK)
        return dict(ns_as_strings(self._market_model().book_at(symbol, at)))

    def lifelines(
        self, symbol: str, start: int | None, end: int | None, flt: Filter
    ) -> dict[str, Any]:
        """*symbol*'s order lifelines (:meth:`MarketModel.lifelines`) of the
        orders *flt* passes."""
        model = self._market_model()
        return dict(ns_as_strings(model.lifelines(symbol, start, end, flt.test)))

    def quality(
        self,
        symbol: str,
        start: int | None,
        end: int | None,
        horizons: tuple[int, ...],
        depth_ticks: int,
    ) -> dict[str, Any]:
        """*symbol*'s market quality (:meth:`MarketModel.quality`)."""
        self._require(Capability.BOOK)
        model = self._market_model()
        return dict(ns_as_strings(model.quality(symbol, start, end, horizons, depth_ticks)))  # fmt: skip

    # -- flows and frames (AG17) ----------------------------------------

    def flows(
        self, symbol: str | None, start: int | None, end: int | None, bucket_ns: int | None  # fmt: skip
    ) -> dict[str, Any]:
        """Seller -> buyer flows per symbol (all symbols, or *symbol*), and per
        bucket of *bucket_ns* for one symbol's window."""
        model = self._market_model()
        names = [symbol] if symbol else model.symbol_names()
        rows: list[dict[str, Any]] = []
        roles: list[dict[str, Any]] = []
        windows = []
        per_bucket: list[dict[str, Any]] = []
        for name in names:
            trades, lo, hi = model.symbol_trades(name, start, end)
            windows.append((lo, hi))
            rows += flows_model.pairs(trades, name, model.scale(name))
            roles += flows_model.roles(trades, name)
            if bucket_ns is not None:
                per_bucket += [{**b, "symbol": name} for b in flows_model.buckets(trades, lo, hi, bucket_ns)]  # fmt: skip
        lo = min((w[0] for w in windows), default=0)
        hi = max((w[1] for w in windows), default=0)
        return {"from_ns": lo, "to_ns": hi, "pairs": rows, "gateways": roles, "buckets": per_bucket}  # fmt: skip

    def activity(
        self, symbol: str | None, start: int | None, end: int | None, bins: int
    ) -> dict[str, Any]:
        """The activity strip (:meth:`MarketModel.activity`), and whether news
        markers can be placed on it."""
        body = self._market_model().activity(symbol, start, end, bins)
        state = self.descriptor.capabilities[Capability.SIM_CONTEXT]
        # News carries the simulator's clock: a marker on the engine's strip
        # needs the measured offset (AG30), and even then the markers are not
        # drawn in this release. Each reason says which.
        pin = self.descriptor.sim_context
        if not state.available:
            reason = state.reason
        elif pin is None or not pin.offset.measured:
            reason = Reason.CLOCK_OFFSET_UNKNOWN
        else:
            reason = Reason.NOT_IN_RELEASE
        return dict(ns_as_strings({**body, "news": {"available": False, "reason": reason}}))  # fmt: skip

    def frames(
        self,
        kind: str,
        symbol: str | None,
        start: int | None,
        end: int | None,
        *,
        gateway: str | None = None,
        order: str | None = None,
        ladder: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """The illustration frames of *kind* for *symbol*'s window (or
        *order*'s life, for the swimlane); *ladder*, a ``queue`` job's
        whole-book result, makes the queue ladder's blocks."""
        if kind in illustrations.KINDS:
            return self._illustration(kind, symbol, start, end, gateway, order, ladder)
        if kind == flows_model.NEWS_ABSORPTION:
            self._require(Capability.SIM_CONTEXT)
            # News must be placed on the engine's timeline, which needs the
            # measured clock offset (AG30); the frames themselves are not built.
            pin = self.descriptor.sim_context
            if pin is None or not pin.offset.measured:
                raise CapabilityUnavailable(
                    Reason.CLOCK_OFFSET_UNKNOWN,
                    "news absorption places news on the engine's clock: the simulator's "
                    "clock offset is not measured",
                )
            raise CapabilityUnavailable(
                Reason.NOT_IN_RELEASE,
                "news absorption frames are not built in this release",
            )
        assert symbol is not None
        model = self._market_model()
        trades, lo, hi = model.symbol_trades(symbol, start, end)
        body = flows_model.frames(
            kind,
            trades,
            model.masks(symbol, lo, hi),
            lo,
            hi,
            model.scale(symbol),
            budget=FRAME_BUDGET,
            idle_ns=FRAME_IDLE_NS,
        )
        return dict(ns_as_strings({"from_ns": lo, "to_ns": hi, **body, "context": {}}))

    def _records(self, text: str) -> list[dict[str, Any]]:
        """Every record the events filter *text* matches, in canonical order."""
        flt = parse_filter(EVENTS, text)
        out: list[dict[str, Any]] = []
        start: int | None = 0
        while start is not None:
            rows, start = self.events(flt, start, 1000)
            out += rows
            if len(out) > ILLUSTRATION_RECORDS:
                raise TooManyRecords(f"more than {ILLUSTRATION_RECORDS:,} records: narrow the window")  # fmt: skip
        return out

    def _recorded_engine(self, before: int) -> Any:
        """The run's recorded engine configuration (``system.startup``)."""
        starts = [r for r in self._records(f"topic:{TOPIC_STARTUP}") if r["topic"] == TOPIC_STARTUP]  # fmt: skip
        chosen = [r for r in starts if int(r["receipt_ns"]) <= before] or starts
        if not chosen or not chosen[-1]["fields"].get("config"):
            return None
        return decode_artifact(str(chosen[-1]["fields"]["config"])).engine

    def _illustration(
        self,
        kind: str,
        symbol: str | None,
        start: int | None,
        end: int | None,
        gateway: str | None,
        order: str | None,
        ladder: Mapping[str, Any] | None,
    ) -> dict[str, Any]:
        ill = illustrations
        model = self._market_model()
        context: dict[str, Any] = {}
        source = "recorded"
        if kind == ill.SWIMLANE:
            rows = self._records(f"order:{order}")
            if not rows:
                raise UnknownEntity(f"no record names order {order!r}")
            new = next((r for r in rows if r["kind"] == TOPIC_ORDER_NEW), rows[0])
            symbol = str(new["fields"].get("symbol") or new.get("symbol") or "")
            found = [
                {
                    "code": f["code"],
                    "detail": f["detail"],
                    "t_ns": iso_ns(f["receipt_ts"]),
                }
                for f in self.findings()
                if f.get("anchor") == order and f.get("receipt_ts")
            ]
            times = [int(r["receipt_ns"]) for r in rows] + [f["t_ns"] for f in found]
            lo, hi = min(times), max(times) + 1
            frames = ill.swimlane(rows, found, new["fields"].get("gateway_id"))
            context = {"lanes": list(ill.LANES), "order": order, "symbol": symbol}
        else:
            assert symbol is not None
            _, lo, hi = model.symbol_trades(symbol, start, end)
            window = f"symbol:{symbol} time>={lo} time<{hi}"
            if kind == ill.QUEUE_LADDER:
                if ladder is not None:
                    source = "reproduced"
                    frames = ill.ladder_reproduced([r for r in ladder["rows"] if lo <= iso_ns(r["ts"]) < hi], iso_ns)  # fmt: skip
                    validity = ladder["validity"]
                    context = {"blocks": True, "reason": None, "validity": validity}
                else:
                    frames = ill.ladder_recorded(model.observations(symbol, lo, hi))
                    state = self.descriptor.capabilities[Capability.QUEUE]
                    detail = (
                        state.detail
                        or "a queue job's re-run of the book gives each order's place"
                    )
                    context = {"blocks": False, "reason": ill.NOT_DETERMINABLE, "detail": f"{state.reason.value + ': ' if state.reason else ''}{detail}"}  # fmt: skip
            elif kind in ill.BY_GATEWAY:
                lives = model.lifelines(symbol, lo, hi, lambda a: a.get("gateway") == gateway)  # fmt: skip
                trades = self._records(f"topic:{TOPIC_TRADE_EXECUTED} {window}")
                context = {"gateway": gateway, "aggregated": lives["aggregated"]}
                if kind == ill.LAYERING:

                    def book_at(t: int) -> dict[str, Any] | None:
                        obs = model.book_at(symbol, t)["observation"]
                        return None if obs is None else {"bids": obs["bids"], "asks": obs["asks"]}  # fmt: skip

                    frames = ill.layering(
                        trades, lives["lifelines"], str(gateway), book_at
                    )
                else:
                    frames = ill.momentum(trades, lives["lifelines"], str(gateway))
            elif kind == ill.DOMINO:
                rows = sorted(
                    self._records(f"topic:{TOPIC_TRADE_EXECUTED} {window}") + self._records(f"topic:{PREFIX_ORDER_TRIGGERED} {window}"),  # fmt: skip
                    key=lambda r: r["key"],
                )
                frames = ill.domino(rows)
            elif kind == ill.CORRIDOR:
                rows = sorted(
                    self._records(f"topic:{TOPIC_TRADE_EXECUTED} {window}")
                    + self._records(f"topic:{PREFIX_CIRCUIT_BREAKER_HALT} {window}")
                    + self._records(f"topic:{PREFIX_CIRCUIT_BREAKER_RESUME} {window}"),
                    key=lambda r: r["key"],
                )
                frames = ill.corridor(rows, model.scale(symbol))
                engine = self._recorded_engine(lo)
                context = {"config": ill.corridor_config(engine, symbol) if engine else {"source": "none recorded"}}  # fmt: skip
            elif kind == ill.AUCTION:
                rows = sorted(
                    self._records(f"topic:{PREFIX_AUCTION_INDICATIVE} {window}") + self._records(f"topic:{PREFIX_AUCTION_RESULT} {window}"),  # fmt: skip
                    key=lambda r: r["key"],
                )
                calls = [o for o in model.observations(symbol, lo, hi) if model.phase_at(o[0]) in ill.CALL_PHASES]  # fmt: skip
                frames, context = ill.auction(rows, calls)
            else:  # SMP
                cancels = [
                    r
                    for r in self._records(f"topic:{PREFIX_ORDER_CANCELLED} {window}")
                    if ill.SMP_REASON in (r["fields"].get("reason"), r["fields"].get("cancel_reason"))  # fmt: skip
                ]
                news = {}
                for r in cancels:
                    oid = str(r["fields"].get("order_id"))
                    first = self._records(f"topic:{TOPIC_ORDER_NEW} order:{oid}")
                    if first:
                        news[oid] = first[0]
                gateways = {str(n["fields"].get("gateway_id")) for n in news.values()}
                lives = model.lifelines(
                    symbol, lo, hi, lambda a: a.get("gateway") in gateways
                )
                frames = ill.smp(cancels, news, lives["lifelines"])
                engine = self._recorded_engine(lo)
                context = {"policies": ill.smp_policies(engine) if engine else {}}
        masks = model.masks(symbol, lo, hi) if symbol else []
        frames, cut = ill.bucketed(
            ill.with_freezes(frames, masks), lo, hi, FRAME_BUDGET
        )
        times = [int(f["t_ns"]) for f in frames if f.get("t_ns") is not None and not f.get("freeze")]  # fmt: skip
        skipped = [
            {"from_ns": a, "to_ns": b, "duration_ns": b - a}
            for a, b in zip(times, times[1:], strict=False)
            if b - a > FRAME_IDLE_NS
        ]
        return dict(
            ns_as_strings(
                {
                    "from_ns": lo,
                    "to_ns": hi,
                    "source": source,
                    "budget": FRAME_BUDGET,
                    "bucketed": cut,
                    "frames": ill.numbered(frames),
                    "skipped": skipped,
                    "skipped_ns": sum(s["duration_ns"] for s in skipped),
                    "context": context,
                }
            )
        )

    # -- simulator context ----------------------------------------------

    def context(
        self, kind: str, symbol: str | None, start: int | None, end: int | None
    ) -> list[dict[str, Any]]:
        """The pinned simulator context (:mod:`simcontext`): ``news`` or
        ``value`` jumps; a preset mapping and scenario labels are not
        available (:class:`CapabilityUnavailable` with their reasons)."""
        self._require(Capability.SIM_CONTEXT)
        if kind == "preset":
            raise CapabilityUnavailable(Reason.NO_PRESET_MAPPING, "no gateway -> preset mapping is recorded for this session")  # fmt: skip
        if kind == "scenario_label":
            raise CapabilityUnavailable(Reason.NOT_IN_RELEASE, "labelled scenarios are R2's")  # fmt: skip
        if kind == "news":
            return simcontext.news(self._snapshot_dir, symbol, start, end)
        return simcontext.value_jumps(self._snapshot_dir, symbol, start, end)

    # -- internals ------------------------------------------------------

    def market_model(self) -> MarketModel:
        """The generation's market model (exports read its tables)."""
        return self._market_model()

    def _market_model(self) -> MarketModel:
        with self._lock:
            if self._market is None:
                self._market = MarketModel.load(self._dir / "market.db")
            return self._market

    def _require(self, capability: Capability) -> None:
        state = self.descriptor.capabilities[capability]
        if not state.available and state.reason is not None:
            raise CapabilityUnavailable(state.reason, state.detail)


class WorkerLauncher:
    """Starts the one worker process (``python -m
    edumatcher.audit.service.worker STORE``) and tells whether it lives."""

    def __init__(self, store: Path, args: Iterable[str] = ()) -> None:
        self.store = store
        self.args = list(args)
        self._proc: subprocess.Popen[bytes] | None = None
        self._lock = threading.Lock()

    @property
    def pid(self) -> int | None:
        return self._proc.pid if self._proc is not None else None

    @property
    def exit_code(self) -> int | None:
        return self._proc.poll() if self._proc is not None else None

    def ensure(self) -> None:
        """Start the worker unless it runs."""
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                return
            self._proc = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "edumatcher.audit.service.worker",
                    str(self.store),
                    *self.args,
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
            )

    def alive(self, pid: int) -> bool:
        if self._proc is not None and pid == self._proc.pid:
            return self._proc.poll() is None  # also reaps a killed child
        return _pid_alive(pid)

    def stop(self) -> None:
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                self._proc.terminate()
                try:
                    self._proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    self._proc.kill()
                    self._proc.wait(timeout=10)
            self._proc = None


class AuditService:
    """The configured collections, the derivative store, the job store, and
    open views of prepared generations."""

    def __init__(
        self,
        collections: Iterable[AuditCollection],
        store: Path,
        launcher: WorkerLauncher | None = None,
    ) -> None:
        self.collections = {c.id: c for c in collections}
        self.store = store
        self.jobs = JobStore(store / _JOBS_DB)
        self.review = ReviewStore(store / REVIEW_DB)
        self.launcher = launcher
        self._lock = threading.Lock()
        self._views: OrderedDict[tuple[str, int], GenerationView] = OrderedDict()
        #: Retained files hashed since they last changed: (path, size, mtime_ns).
        self._verified: set[tuple[str, int, int]] = set()

    def collection(self, collection_id: str) -> AuditCollection:
        try:
            return self.collections[collection_id]
        except KeyError:
            raise UnknownCollection(f"no collection {collection_id!r}") from None

    @staticmethod
    def availability(collection: AuditCollection) -> tuple[bool, Reason | None, int]:
        """Whether *collection* can be read now, why not, and its file count."""
        if not collection.path.is_dir():
            return False, Reason.SOURCE_MISSING, 0
        return True, None, len(audit_files(collection.path))

    # -- snapshots ------------------------------------------------------

    def create(self, collection_id: str) -> tuple[SnapshotDescriptor, Job | None]:
        """Pin the collection; queue its ``prepare`` unless one is published."""
        descriptor = create_snapshot(self.collection(collection_id), self.store)
        return descriptor, self.prepare_job(descriptor.snapshot_id)

    def descriptor(self, snapshot_id: str) -> SnapshotDescriptor:
        return open_snapshot(self.store, snapshot_id).descriptor

    def generation(self, snapshot_id: str) -> int | None:
        """The snapshot's published generation, or None."""
        return generations.current(open_snapshot(self.store, snapshot_id).directory)

    def prepare_job(self, snapshot_id: str) -> Job | None:
        """None when a generation is published; else the active (or a new)
        ``prepare`` job."""
        if self.generation(snapshot_id) is not None:
            return None
        job, _ = self.submit(PREPARE, snapshot_id, {})
        return job

    def view(self, snapshot_id: str, generation: int | None = None) -> GenerationView:
        """A read view: of `generation`, or of the current one."""
        snapshot = open_snapshot(self.store, snapshot_id)
        # The read models are derived from the pinned evidence: a retained
        # file removed or changed since makes the snapshot unavailable, never
        # silently different (design §7.2).
        with self._lock:
            snapshot.check_sources(self._verified)
        return self._view(snapshot, snapshot_id, generation)

    def coverage(
        self, snapshot_id: str, generation: int | None = None
    ) -> dict[str, Any]:
        """Integrity & Coverage of a snapshot (design §9.7, §2.2): the four
        kinds of confidence as separate blocks, eligibility and the read
        model, from the descriptor and one generation. A retained file that
        changed is reported here (``integrity.sources``), not raised: this
        is the view that has to say so."""
        snapshot = open_snapshot(self.store, snapshot_id)
        sources: dict[str, Any] = {"state": "ok", "reason": None, "detail": ""}
        try:
            with self._lock:
                snapshot.check_sources(self._verified)
        except SnapshotUnavailable as exc:
            sources = {"state": "failed", "reason": exc.reason.value, "detail": str(exc)}  # fmt: skip
        view = self._view(snapshot, snapshot_id, generation)
        counts = view.index_counts()
        d = snapshot.descriptor
        verify = self._last_verify(snapshot_id)
        manifest = d.manifest
        failed = (
            sources["state"] == "failed"
            or manifest.state == "failed"
            or bool(verify and (verify["changed"] or verify["missing"]))
        )
        if failed:
            state = "failed"
        elif manifest.state == "absent":
            state = "absent"
        else:
            state = "checked_anchored" if manifest.anchored else "checked_unanchored"
        meta = counts["meta"]
        stale: list[str] = []
        if meta.get("version") != package_version():
            stale.append(f"built by {meta.get('version')}, this gateway is {package_version()}")  # fmt: skip
        if counts["rules_version"] != episode_index.RULES_VERSION:
            stale.append(f"index rules {counts['rules_version']}, now {episode_index.RULES_VERSION}")  # fmt: skip
        if meta.get("detection") != DETECTION:
            stale.append(f"detection {meta.get('detection')!r}, now {DETECTION!r}")
        prepare = self.jobs.latest(PREPARE, snapshot_id)
        return {
            "generation": view.generation,
            "current_generation": generations.current(snapshot.directory),
            "integrity": {
                "state": state,
                "manifest": manifest,
                "files": d.files,
                "days": d.days,
                "sources": sources,
                "verify": verify,
            },
            "coverage": {
                "entries": d.entries,
                "first_ts": d.first_ts,
                "last_ts": d.last_ts,
                "runs": d.runs,
                "gaps": d.gaps,
                "torn_bytes": sum(f.torn_bytes for f in d.files),
                "evidence": counts["evidence"],
            },
            "links": {
                "total": sum(counts["links"].values()),
                "by_confidence": counts["links"],
                "records": d.entries,
                "with_envelope": sum(r.with_envelope for r in d.runs),
            },
            "behaviour": {k: v for k, v in self._behaviour_strength(snapshot_id).items() if k != "result"},  # fmt: skip
            "clocks": counts["clocks"],
            "eligibility": d.eligibility or {},
            "index": {
                "generation": view.generation,
                "built_at": meta.get("built_at"),
                "records": meta.get("records"),
                "detection": meta.get("detection"),
                "version": meta.get("version"),
                "rules_version": counts["rules_version"],
                "current_version": package_version(),
                "current_rules_version": episode_index.RULES_VERSION,
                "current_detection": DETECTION,
                "stale": bool(stale),
                "stale_reason": "; ".join(stale) or None,
                "prepare": prepare,
            },
        }

    def _last_verify(self, snapshot_id: str) -> dict[str, Any] | None:
        job = self.jobs.latest(VERIFY, snapshot_id)
        if job is None:
            return None
        content = job.result if job.state == SUCCEEDED and job.result else {}
        files = content.get("files", [])
        return {
            "job_id": job.job_id,
            "state": job.state,
            "reason": job.reason,
            "finished_at": job.finished_at,
            "checked_at": content.get("checked_at"),
            "changed": [f["name"] for f in files if f["state"] == "changed"],
            "missing": [f["name"] for f in files if f["state"] == "missing"],
        }

    def _view(
        self, snapshot: Snapshot, snapshot_id: str, generation: int | None
    ) -> GenerationView:
        current = generations.current(snapshot.directory)
        if current is None:
            job = self.prepare_job(snapshot_id)
            if job is not None:
                raise NotPrepared(job)
            # The worker published the first generation between the two
            # looks: read it.
            current = generations.current(snapshot.directory)
            assert current is not None
        wanted = current if generation is None else generation
        if not generations.exists(snapshot.directory, wanted):
            raise GenerationExpired(snapshot_id, wanted, current)
        key = (snapshot_id, wanted)
        with self._lock:
            view = self._views.get(key)
            if view is None:
                view = GenerationView(snapshot.descriptor, snapshot.directory, wanted)
                self._views[key] = view
                while len(self._views) > _VIEWS:
                    self._views.popitem(last=False)
            self._views.move_to_end(key)
            return view

    # -- jobs -----------------------------------------------------------

    def submit(
        self, kind: str, snapshot_id: str, options: dict[str, Any]
    ) -> tuple[Job, bool]:
        """Queue a job (the active identical one if any). A ``prepare`` that
        is not forced and finds a published generation is answered by the
        job that published it."""
        open_snapshot(self.store, snapshot_id)  # SnapshotUnavailable if unknown
        if kind == PREPARE and not options.get("force") and self.generation(snapshot_id) is not None:  # fmt: skip
            done = self.jobs.latest(PREPARE, snapshot_id, SUCCEEDED)
            if done is not None:
                return done, False
        job, created = self.jobs.submit(kind, snapshot_id, options)
        if self.launcher is not None:
            self.launcher.ensure()
        return job, created

    # -- the behavioural lane (AG32) ---------------------------------------

    def behaviour(self, snapshot_id: str, symbol: str | None = None) -> dict[str, Any]:  # fmt: skip
        """The behavioural lane: the latest `scan` job (in any state) and
        the latest succeeded one's detectors, each with its state, rule and
        profile versions, thresholds and comparisons, and its candidate
        groups (of *symbol* only, when given) with their per-rule strength,
        escalation and current disposition. Severity is the replay's: a
        candidate has none."""
        open_snapshot(self.store, snapshot_id)
        self.reconcile()
        latest = self.jobs.latest(SCAN, snapshot_id)
        done = self.jobs.latest(SCAN, snapshot_id, SUCCEEDED)
        reviewed = {d["subject"]["ref"]: d["state"] for d in self.review.current(snapshot_id, "candidate")}  # fmt: skip
        detectors = []
        for r in (done.result or {}).get("detectors", []) if done else []:
            groups = [_candidate(r["detector"]["id"], g, reviewed) for g in r.get("candidates") or ()]  # fmt: skip
            if symbol is not None:
                groups = [g for g in groups if symbol in g["symbols"]]
            detectors.append({
                **{k: r[k] for k in ("detector", "profile", "thresholds", "scope", "state", "reason", "detail", "windows", "comparisons", "baseline", "truncated", "counter_explanations")},  # fmt: skip
                "groups": len(groups),
                "escalated": sum(1 for g in groups if g["escalated"]),
                "no_candidates": r["state"] == "completed" and not groups and not r["truncated"],  # fmt: skip
                "candidates": sorted(groups, key=lambda g: (int(g["from_ns"]), g["key"]))[:LANE_CANDIDATES],  # fmt: skip
            })  # fmt: skip
        return {
            "snapshot_id": snapshot_id,
            "symbol": symbol,
            "scan": _scan_job(latest),
            "result": None if done is None else {"job_id": done.job_id, "finished_at": done.finished_at, "generation": (done.result or {})["generation"], "profile": (done.result or {})["profile"]},  # fmt: skip
            "detectors": detectors,
        }

    def behaviour_lane(self, snapshot_id: str) -> dict[str, Any]:
        """The behavioural lane's count: the candidate groups of the latest
        succeeded scan's completed detectors, and which scan and how many
        of its rules that is (design §11.2 scenario 7). Without a scan
        (``NO_SCAN``), or when none of its detectors completed
        (``NO_COMPLETED_DETECTOR``), there is no count: never a zero."""
        state = self._behaviour_strength(snapshot_id)
        if not state["available"]:
            return {**state, "count": None}
        result = state.pop("result")
        count = sum(len(r.get("candidates") or ()) for r in result["detectors"] if r["state"] == "completed")  # fmt: skip
        return {**state, "count": count}

    def _behaviour_strength(self, snapshot_id: str) -> dict[str, Any]:
        """Which scan the behavioural lane rests on (with its ``result``),
        or why it rests on none."""
        done = self.jobs.latest(SCAN, snapshot_id, SUCCEEDED)
        if done is None:
            return {"available": False, "reason": Reason.NO_SCAN.value, "detail": "no `scan` job has succeeded for this snapshot"}  # fmt: skip
        result = done.result or {}
        ran = result.get("detectors", [])
        completed = sum(1 for r in ran if r["state"] == "completed")
        p = result["profile"]
        states = ", ".join(f"{n} {s}" for s, n in sorted(Counter(r["state"] for r in ran).items()))  # fmt: skip
        detail = f"scan {done.job_id}: profile {p['id']} {p['version']}, {completed} of {len(ran)} detector(s) completed ({states})"  # fmt: skip
        if completed == 0:
            return {"available": False, "reason": Reason.NO_COMPLETED_DETECTOR.value, "detail": detail}  # fmt: skip
        return {"available": True, "reason": None, "detail": detail, "result": result}

    def subject_exists(self, snapshot_id: str, kind: str, ref: str) -> bool:
        """Whether a finding (by its ``ref``) or a behavioural candidate
        (``detector:group``, in a succeeded scan) exists in the snapshot."""
        if kind == "finding":
            return any(r["ref"] == ref for r in self.view(snapshot_id).findings())
        detector, _, group = ref.partition(":")
        for job in self.jobs.succeeded(SCAN, snapshot_id):
            for r in (job.result or {}).get("detectors", []):
                if r["detector"]["id"] == detector and any(g["id"] == group for g in r.get("candidates") or ()):  # fmt: skip
                    return True
        return False

    def job(self, job_id: str) -> Job:
        self.reconcile()
        job = self.jobs.get(job_id)
        if job is None:
            raise UnknownJob(f"no job {job_id!r}")
        return job

    def cancel(self, job_id: str) -> Job:
        job = self.jobs.cancel(job_id)
        if job is None:
            raise UnknownJob(f"no job {job_id!r}")
        return job

    def reconcile(self) -> list[Job]:
        """Fail jobs whose worker died; remove their scratch; restart the
        worker if jobs are waiting."""
        alive = self.launcher.alive if self.launcher is not None else _pid_alive
        lost = self.jobs.reconcile(alive, STALE_AFTER)
        for job in lost:
            shutil.rmtree(self.store / _SCRATCH / job.job_id, ignore_errors=True)
        failed_queued: list[Job] = []
        exit_code = self.launcher.exit_code if self.launcher is not None else None
        if exit_code is not None:
            failed_queued = self.jobs.fail_queued(
                "the worker process exited before claiming queued jobs "
                f"(exit code {exit_code})"
            )
            lost.extend(failed_queued)
        if lost and self.launcher is not None and not failed_queued:
            self.launcher.ensure()
        return lost


#: Components of a candidate group, and candidates of a detector, in the
#: lane; ``groups`` counts them all, and `/results` has them all.
LANE_COMPONENTS = 20
LANE_CANDIDATES = 200


def _candidate(detector: str, g: dict[str, Any], reviewed: dict[str, str]) -> dict[str, Any]:  # fmt: skip
    """A scan's candidate group as the lane shows it: its review ``ref``,
    the gateways and symbols its key names, and its first components."""
    gateways, _, symbols = str(g["key"]).partition("|")
    ref = f"{detector}:{g['id']}"
    return {
        "id": g["id"],
        "ref": ref,
        "key": g["key"],
        "gateways": [x for x in gateways.split(",") if x and x != "*"],
        "symbols": [x for x in symbols.split(">") if x and x != "*"],
        "from_ns": g["from_ns"],
        "to_ns": g["to_ns"],
        "strength": g["strength"],
        "escalated": g["escalated"],
        "components": g["components"][:LANE_COMPONENTS],
        "components_total": len(g["components"]),
        "disposition": reviewed.get(ref),
    }


def _scan_job(job: Job | None) -> dict[str, Any] | None:
    if job is None:
        return None
    return {k: getattr(job, k) for k in ("job_id", "state", "stage", "created_at", "finished_at", "reason", "detail")}  # fmt: skip


def finding_ref(row: dict[str, Any]) -> str:
    """A finding's reference, stable across generations of a snapshot (its
    source line is the pinned evidence's): what a disposition names."""
    if row.get("origin") == "forensics":
        return f"forensics:{(row.get('check') or {}).get('id')}"
    source = row.get("source") or {}
    if source:
        return f"replay:{row['code']}:{source.get('file')}:{source.get('line')}"
    return f"replay:{row['code']}:episode:{row.get('episode')}"


def _readonly(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _run_of(episode: replay_episodes.Episode) -> int:
    """The engine run an episode happened in: its first fact's publisher run
    (the restart epoch ``/events`` reports as ``run``). ``Episode.run_seq``
    is read off payloads and is unset for most orders."""
    return episode.events[0].fact.publisher_run if episode.events else 0


__all__ = [
    "AmbiguousId",
    "AmbiguousRun",
    "AuditService",
    "COUNT_CAP",
    "CapabilityUnavailable",
    "ENTITY_KINDS",
    "EmptyWindow",
    "MAX_MATCHES",
    "GenerationExpired",
    "GenerationView",
    "NotPrepared",
    "SnapshotUnavailable",
    "UnknownCollection",
    "UnknownEntity",
    "UnknownJob",
    "WorkerLauncher",
]
