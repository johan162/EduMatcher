"""The episode index, read back (design section 6.1).

The build side is :mod:`~edumatcher.audit.replay.index`; this is the half that
makes it worth having. Without it every ``story`` would reconstruct the whole
log to answer a question about one order -- 87 seconds on a 200 MB trail
against section 16's 100 ms target, which is not a slow tool but a different
one.

**An Episode read back is the same object the assembler produced.** The
payload is stored verbatim, so a Fact is rebuilt by handing that payload back
to :func:`~edumatcher.audit.replay.facts.to_fact` -- the same normalisation
pass 1 ran, not a second implementation of it. Prices are re-resolved rather
than stored resolved, for the same reason: two code paths that both decide
what a price means is one more than can be kept in agreement.

The stream ordinal is recovered from the packed sort key rather than stored
again beside it. It is already in there, and a column that restates part of
another column is a column that can disagree with it.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from datetime import datetime
from typing import Any, Iterable, Iterator, Mapping, Sequence, TypeVar

from edumatcher.audit.query import AuditEntry
from edumatcher.audit.replay.anomalies import Anomaly
from edumatcher.audit.replay.episodes import Episode, EpisodeEvent
from edumatcher.audit.replay.facts import to_fact
from edumatcher.audit.replay.links import Confidence, Link, Resolution
from edumatcher.audit.replay.ordering import sort_key
from edumatcher.audit.replay.pipeline import Step
from edumatcher.audit.replay.state import StateModel

#: The separator :func:`~edumatcher.audit.replay.ordering.pack_sort_key` joins
#: the key's five fields with.
_PACK_SEP = "\x1f"

_T = TypeVar("_T")


def episodes_in_window(
    conn: sqlite3.Connection,
    *,
    from_ts: str | None = None,
    to_ts: str | None = None,
    symbols: Sequence[str] | None = None,
    gateways: Sequence[str] | None = None,
    kinds: Sequence[str] | None = None,
    limit: int | None = None,
) -> list[Episode]:
    """Every episode that opened inside the window, in canonical order.

    Filtering is on the episode rather than the fact: an order whose fills are
    in the window but whose submission is not is still that order's story, and
    dropping its opening line would make the narration start mid-sentence.
    """
    clauses: list[str] = []
    params: list[Any] = []
    if from_ts:
        clauses.append("opened_ts >= ?")
        params.append(from_ts)
    if to_ts:
        clauses.append("opened_ts <= ?")
        params.append(to_ts)
    _in(clauses, params, "symbol", symbols)
    _in(clauses, params, "actor", gateways)
    _in(clauses, params, "kind", kinds)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"SELECT * FROM episodes {where} ORDER BY opened_sort_key"
    if limit is not None:
        sql += " LIMIT ?"
        params.append(limit)
    return _hydrate(conn, conn.execute(sql, params).fetchall())


def episodes_by_anchor(
    conn: sqlite3.Connection, kind: str, anchor: str
) -> list[Episode]:
    """Every episode of ``(kind, anchor)``, accepting an unambiguous prefix.

    Every one, not the first: an anchor can have more than one episode (a
    late fact beyond the reorder window opens another), and a story of the
    first alone tells part of it. A prefix is ambiguous only between two
    *anchors*, never between two episodes of one. An exact match is tried
    first, because a full id that happens to prefix a longer one must resolve
    to itself rather than to an ambiguity error. Empty when nothing matches
    or the prefix is ambiguous.

    The prefix is a range on ``idx_ep_kind_key`` rather than a ``LIKE``,
    which SQLite cannot serve from that index (it is case-insensitive) and
    which would read ``_`` and ``%`` in the prefix as wildcards.
    """
    found = conn.execute(
        "SELECT anchor_key FROM episodes WHERE kind = ? AND anchor_key = ? LIMIT 1",
        (kind, anchor),
    ).fetchall()
    if not found:
        found = conn.execute(
            "SELECT DISTINCT anchor_key FROM episodes "
            "WHERE kind = ? AND anchor_key >= ? AND anchor_key < ? LIMIT 2",
            (kind, anchor, anchor + "\U0010ffff"),
        ).fetchall()
    if len(found) != 1:
        return []
    return _hydrate(
        conn,
        conn.execute(
            "SELECT * FROM episodes WHERE kind = ? AND anchor_key = ? "
            "ORDER BY opened_sort_key",
            (kind, str(found[0]["anchor_key"])),
        ).fetchall(),
    )


def anchors_with_prefix(
    conn: sqlite3.Connection, kind: str, prefix: str, limit: int
) -> list[str]:
    """The distinct anchors of *kind* that start with *prefix*, in order, at
    most *limit* of them: what an ambiguous prefix could mean. A full id
    sorts before every longer id it prefixes, so it is always among them.
    A range on ``idx_ep_kind_key``, not a ``LIKE`` (see
    :func:`episodes_by_anchor`)."""
    rows = conn.execute(
        "SELECT DISTINCT anchor_key FROM episodes "
        "WHERE kind = ? AND anchor_key >= ? AND anchor_key < ? "
        "ORDER BY anchor_key LIMIT ?",
        (kind, prefix, prefix + "\U0010ffff", limit),
    ).fetchall()
    return [str(r["anchor_key"]) for r in rows]


def episodes_in_chain(conn: sqlite3.Connection, chain: str) -> list[Episode]:
    """The whole causal descent, as one indexed read (section 9.3)."""
    return _hydrate(
        conn,
        conn.execute(
            "SELECT * FROM episodes WHERE correlation_id = ? ORDER BY opened_sort_key",
            (chain,),
        ).fetchall(),
    )


def episode_containing(conn: sqlite3.Connection, ref: str) -> Episode | None:
    """The episode one message landed in, by ``msg_id`` or stream ref."""
    row = conn.execute(
        "SELECT episode_id FROM episode_events WHERE ref = ? OR msg_id = ? LIMIT 1",
        (ref, ref),
    ).fetchone()
    return None if row is None else _by_id(conn, int(row["episode_id"]))


def episode_by_client_tag(conn: sqlite3.Connection, tag: str) -> Episode | None:
    """The episode carrying a client's own tag.

    A payload scan, because ``client_tag`` is the trader's string and not
    something the index promotes to a column. It is bounded by the window and
    is the only query here that is not keyed.
    """
    needle = f'%"client_tag": "{tag}"%'
    row = conn.execute(
        "SELECT episode_id FROM episode_events WHERE payload LIKE ? LIMIT 1",
        (needle,),
    ).fetchone()
    return None if row is None else _by_id(conn, int(row["episode_id"]))


def neighbours(
    conn: sqlite3.Connection, episode_ids: Iterable[int], *, recorded_only: bool
) -> dict[int, list[tuple[int, Link]]]:
    """Episodes one link away, in both directions.

    Both directions on purpose: an order's story includes the trade it caused
    *and* the command that cancelled it, and a reader asking "what happened to
    this order" does not care which way the arrow points.

    ``recorded_only`` is ``--strict-causality``: follow only what the exchange
    stated, so a conclusion drawn from an inferred link cannot be mistaken for
    one the engine recorded.
    """
    ids = list(episode_ids)
    if not ids:
        return {}
    confidence = " AND confidence = 'RECORDED'" if recorded_only else ""
    # Each id is bound twice, and a link whose ends fall in two batches is
    # read twice: kept once, by its primary key.
    rows: dict[tuple[int, int, str], sqlite3.Row] = {}
    for batch in _batches(conn, ids, per_id=2):
        marks = ",".join("?" * len(batch))
        for row in conn.execute(
            f"SELECT * FROM links WHERE (from_episode IN ({marks}) "
            f"OR to_episode IN ({marks})){confidence}",
            batch + batch,
        ):
            key = (int(row["from_episode"]), int(row["to_episode"]), str(row["relation"]))  # fmt: skip
            rows.setdefault(key, row)
    found: dict[int, list[tuple[int, Link]]] = {}
    for row in rows.values():
        link = Link(
            source=str(row["from_episode"]),
            target=str(row["to_episode"]),
            relation=str(row["relation"]),
            confidence=Confidence(str(row["confidence"])),
            evidence=str(row["evidence"]),
        )
        for near, far in (
            (int(row["from_episode"]), int(row["to_episode"])),
            (int(row["to_episode"]), int(row["from_episode"])),
        ):
            found.setdefault(near, []).append((far, link))
    return found


def walk(
    conn: sqlite3.Connection,
    seeds: Sequence[Episode],
    *,
    depth: int,
    recorded_only: bool = False,
) -> list[Episode]:
    """*seeds* and everything within *depth* links of them, in canonical order.

    Breadth-first, so a depth of 2 means two hops and not two episodes. The
    seeds are always included even at depth 0, because "show me this order"
    is a question that has an answer without following anything.
    """
    seen = {seed.episode_id: seed for seed in seeds}
    frontier = list(seen)
    for _hop in range(max(depth, 0)):
        edges = neighbours(conn, frontier, recorded_only=recorded_only)
        frontier = [
            far
            for near in frontier
            for far, _link in edges.get(near, [])
            if far not in seen
        ]
        if not frontier:
            break
        for episode in _by_ids(conn, frontier):
            seen[episode.episode_id] = episode
    return sorted(seen.values(), key=lambda e: e.opened_sort_key)


# ---------------------------------------------------------------------------
# Rows back into objects
# ---------------------------------------------------------------------------


def _hydrate(conn: sqlite3.Connection, rows: Sequence[sqlite3.Row]) -> list[Episode]:
    if not rows:
        return []
    ids = [int(row["episode_id"]) for row in rows]
    events = _events_for(conn, ids)
    anomalies = _anomalies_for(conn, ids)
    links = _stated_links(
        conn, [str(event["ref"]) for found in events.values() for event in found]
    )
    return [_episode(row, events, anomalies, links) for row in rows]


def _episode(
    row: sqlite3.Row,
    events: Mapping[int, list[sqlite3.Row]],
    anomalies: Mapping[int, list[Anomaly]],
    links: Mapping[str, list[Link]],
) -> Episode:
    episode_id = int(row["episode_id"])
    found = anomalies.get(episode_id, [])
    return Episode(
        episode_id=episode_id,
        kind=str(row["kind"]),
        anchor_key=str(row["anchor_key"]),
        events=[
            _event(event_row, links, found if index == 0 else [])
            for index, event_row in enumerate(events.get(episode_id, []))
        ],
        outcome=str(row["outcome"] or ""),
        closed=row["closed_ts"] is not None,
        closed_ts=_ts(row["closed_ts"]),
        closed_sort_key=None,
    )


def _ts(value: Any) -> datetime | None:
    """``episodes.closed_ts`` back as the datetime that was written.

    Dropping it left an episode read from the index looking as if it had never
    ended, which the section 11 object reports as ``"closed": null`` and
    ``derive`` reports by omitting ``time_to_completion`` -- so the log and
    the index said different things about the same episode.
    """
    return datetime.fromisoformat(str(value)) if value else None


def _event(
    row: sqlite3.Row, links: Mapping[str, list[Link]], anomalies: Sequence[Anomaly]
) -> EpisodeEvent:
    ref = str(row["ref"])
    entry = AuditEntry(
        str(row["receipt_ts"]),
        str(row["topic"]),
        json.loads(str(row["payload"])),
        _meta(row),
        file=str(row["file"]) or None,
        line_no=int(row["line_no"]),
    )
    fact = replace(
        to_fact(entry, _ordinal(str(row["sort_key"]))),
        publisher_run=int(row["publisher_run"]),
    )
    resolution = Resolution(
        ref=ref,
        origin=fact.msg_id is not None and fact.causation_id is None,
        enveloped=fact.msg_id is not None,
        links=tuple(links.get(ref, ())),
        anomalies=tuple(anomalies),
    )
    return EpisodeEvent(
        step=Step(fact=fact, resolution=resolution, anomalies=tuple(anomalies)),
        seq_in_ep=int(row["seq_in_ep"]),
        role=str(row["role"]),
    )


def _meta(row: sqlite3.Row) -> dict[str, str]:
    """The envelope frame, as ``pm-audit`` wrote it and ``to_fact`` reads it."""
    meta: dict[str, str] = {}
    for key, column in (
        ("msg", "msg_id"),
        ("cause", "causation_id"),
        ("chain", "correlation_id"),
    ):
        value = row[column]
        if value:
            meta[key] = str(value)
    if row["topic_seq"] is not None:
        meta["seq"] = str(row["topic_seq"])
    if row["eseq"] is not None:
        meta["eseq"] = str(row["eseq"])
    return meta


def _ordinal(sort_key: str) -> int:
    """The stream position, back out of the packed key."""
    parts = sort_key.split(_PACK_SEP)
    try:
        return int(parts[-1])
    except IndexError, ValueError:
        return 0


def _events_for(
    conn: sqlite3.Connection, ids: Sequence[int]
) -> dict[int, list[sqlite3.Row]]:
    found: dict[int, list[sqlite3.Row]] = {}
    for batch in _batches(conn, ids):
        marks = ",".join("?" * len(batch))
        for row in conn.execute(
            f"SELECT * FROM episode_events WHERE episode_id IN ({marks}) "
            f"ORDER BY episode_id, seq_in_ep",
            batch,
        ):
            found.setdefault(int(row["episode_id"]), []).append(row)
    return found


def _anomalies_for(
    conn: sqlite3.Connection, ids: Sequence[int]
) -> dict[int, list[Anomaly]]:
    rows = [
        row
        for batch in _batches(conn, ids)
        for row in conn.execute(
            f"SELECT * FROM anomalies WHERE episode_id IN ({','.join('?' * len(batch))})",  # fmt: skip
            batch,
        )
    ]
    found: dict[int, list[Anomaly]] = {}
    for row in rows:
        found.setdefault(int(row["episode_id"]), []).append(
            Anomaly(
                code=str(row["code"]),
                severity=str(row["severity"]),
                detail=str(row["detail"]),
                receipt_ts=str(row["receipt_ts"]),
                file=str(row["file"]) if row["file"] else None,
                line_no=int(row["line_no"]),
            )
        )
    return found


def _stated_links(
    conn: sqlite3.Connection, refs: Sequence[str]
) -> dict[str, list[Link]]:
    """The links pointing *at* *refs*, by ref, which is what ``--explain`` shows.

    Keyed reads over ``idx_sl_to``, in batches. Reading the whole table was
    one scan per hop -- 1.6 s and 72 MB for a single part's index, and a
    day's index is seventy times that -- to show a handful of episodes.
    """
    found: dict[str, list[Link]] = {}
    for batch in _batches(conn, refs):
        marks = ",".join("?" * len(batch))
        for row in conn.execute(
            f"SELECT * FROM stated_links WHERE to_ref IN ({marks})", batch
        ):
            found.setdefault(str(row["to_ref"]), []).append(
                Link(
                    source=str(row["from_ref"]),
                    target=str(row["to_ref"]),
                    relation=str(row["relation"]),
                    confidence=Confidence(str(row["confidence"])),
                    evidence=str(row["evidence"]),
                )
            )
    return found


def _by_id(conn: sqlite3.Connection, episode_id: int) -> Episode | None:
    found = _by_ids(conn, [episode_id])
    return found[0] if found else None


def _by_ids(conn: sqlite3.Connection, ids: Sequence[int]) -> list[Episode]:
    if not ids:
        return []
    rows = [
        row
        for batch in _batches(conn, ids)
        for row in conn.execute(
            f"SELECT * FROM episodes WHERE episode_id IN ({','.join('?' * len(batch))})",  # fmt: skip
            batch,
        )
    ]
    return _hydrate(conn, rows)


def _batches(
    conn: sqlite3.Connection, ids: Sequence[_T], *, per_id: int = 1
) -> Iterator[list[_T]]:
    """*ids* in slices small enough to bind, *per_id* times each, into one
    statement. A sim run's audit file holds ~390 k episodes, far beyond
    SQLite's variable limit (32 766 by default), which one ``IN (...)`` of
    them all exceeded (X10)."""
    size = max(1, conn.getlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER) // per_id)
    for start in range(0, len(ids), size):
        yield list(ids[start : start + size])


def _in(
    clauses: list[str], params: list[Any], column: str, values: Sequence[str] | None
) -> None:
    if not values:
        return
    clauses.append(f"{column} IN ({','.join('?' * len(values))})")
    params.extend(values)


def actors(conn: sqlite3.Connection) -> StateModel:
    """A state model carrying just the gateway descriptions.

    The narrator reads exactly one thing from the state model -- a gateway's
    human name, for ``--actor-style=descriptive`` -- and the index has it in
    ``actors``. Without this the switch would silently do nothing whenever the
    story came from the index rather than from the log, which is the worst
    kind of broken flag.
    """
    state = StateModel()
    for row in conn.execute("SELECT gateway_id, description FROM actors"):
        gateway = state.gateway(str(row["gateway_id"]))
        gateway.description = str(row["description"]) if row["description"] else None
    return state


def facts_of(episodes: Iterable[Episode]) -> Iterator[EpisodeEvent]:
    """Every event of every episode, in canonical order across all of them."""
    yield from sorted(
        (event for episode in episodes for event in episode.events),
        key=lambda event: sort_key(event.fact),
    )
