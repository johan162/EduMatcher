"""Review state: dispositions, cases, notes and their change log (AG31).

Design §4.3: a reviewer's dispositions (unreviewed, in review, explained,
needs follow-up, escalated) are stored with notes, reason, reviewer and
timestamps, and a superseded disposition is kept, in a separate
application store, never in the audit files or derived replay database.
Design §9.8: cases hold a title and question, an owner, notes, linked
snapshots and basket items.

Everything is in ``review.db`` in the Audit GUI's store. Nothing is ever
deleted: a new disposition supersedes the last, a removed case item is
marked removed, and every change writes its entry in the change log (actor,
action, target, the state before and after) in the same transaction.
"Explained" is a state like the others: it changes no detector threshold,
profile or result.
"""

from __future__ import annotations

import json
import secrets
import sqlite3
from collections.abc import Generator
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

FILE = "review.db"

STATES = ("unreviewed", "in_review", "explained", "needs_follow_up", "escalated")
#: What a disposition is about: a finding (replay or forensics) or a
#: behavioural candidate group.
SUBJECTS = ("finding", "candidate")
#: What a case may hold: the evidence basket's kinds, and candidates.
ITEMS = ("order", "episode", "finding", "gap", "gateway", "candidate")
CASE_STATES = ("open", "closed")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS dispositions (
    id TEXT PRIMARY KEY,
    snapshot_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    ref TEXT NOT NULL,
    state TEXT NOT NULL,
    reason TEXT NOT NULL,
    reviewer TEXT NOT NULL,
    at TEXT NOT NULL,
    seq INTEGER NOT NULL,
    superseded_by TEXT
);
CREATE INDEX IF NOT EXISTS dispositions_subject ON dispositions (snapshot_id, kind, ref);
CREATE TABLE IF NOT EXISTS cases (
    case_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    question TEXT NOT NULL,
    owner TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    seq INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS case_items (
    item_id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    ref TEXT NOT NULL,
    added_by TEXT NOT NULL,
    added_at TEXT NOT NULL,
    removed_by TEXT,
    removed_at TEXT,
    seq INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS case_notes (
    note_id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL,
    author TEXT NOT NULL,
    body TEXT NOT NULL,
    at TEXT NOT NULL,
    seq INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS review_log (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    target TEXT NOT NULL,
    case_id TEXT,
    snapshot_id TEXT,
    before TEXT,
    after TEXT
);
"""


class UnknownCase(KeyError):
    pass


class UnknownItem(KeyError):
    pass


class CaseClosed(RuntimeError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _id(prefix: str) -> str:
    return f"{prefix}-{secrets.token_hex(8)}"


class ReviewStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as conn:
            conn.executescript(_SCHEMA)

    @contextmanager
    def _tx(self) -> Generator[sqlite3.Connection]:
        """One short write transaction (``BEGIN IMMEDIATE``)."""
        with closing(sqlite3.connect(self.path, timeout=30, isolation_level=None)) as conn:  # fmt: skip
            conn.row_factory = sqlite3.Row
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            conn.execute("COMMIT")

    @contextmanager
    def _read(self) -> Generator[sqlite3.Connection]:
        with closing(sqlite3.connect(self.path, timeout=30)) as conn:
            conn.row_factory = sqlite3.Row
            yield conn

    @staticmethod
    def _seq(conn: sqlite3.Connection, table: str) -> int:
        return int(conn.execute(f"SELECT COALESCE(MAX(seq), 0) + 1 FROM {table}").fetchone()[0])  # fmt: skip

    @staticmethod
    def _log(conn: sqlite3.Connection, actor: str, action: str, target: str, *, case_id: str | None = None, snapshot_id: str | None = None, before: Any = None, after: Any = None) -> None:  # fmt: skip
        conn.execute(
            "INSERT INTO review_log (at, actor, action, target, case_id, snapshot_id, before, after) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",  # fmt: skip
            (_now(), actor, action, target, case_id, snapshot_id, None if before is None else json.dumps(before), None if after is None else json.dumps(after)),  # fmt: skip
        )

    # -- dispositions ---------------------------------------------------------

    @staticmethod
    def _disposition(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "snapshot_id": row["snapshot_id"],
            "subject": {"kind": row["kind"], "ref": row["ref"]},
            "state": row["state"],
            "reason": row["reason"],
            "reviewer": row["reviewer"],
            "at": row["at"],
            "superseded_by": row["superseded_by"],
        }

    def set_disposition(self, snapshot_id: str, kind: str, ref: str, state: str, reason: str, reviewer: str) -> dict[str, Any]:  # fmt: skip
        """A new disposition of the subject, superseding its current one."""
        with self._tx() as conn:
            current = conn.execute(
                "SELECT * FROM dispositions WHERE snapshot_id = ? AND kind = ? AND ref = ? AND superseded_by IS NULL",  # fmt: skip
                (snapshot_id, kind, ref),
            ).fetchone()
            new_id = _id("d")
            conn.execute(
                "INSERT INTO dispositions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)",
                (new_id, snapshot_id, kind, ref, state, reason, reviewer, _now(), self._seq(conn, "dispositions")),  # fmt: skip
            )
            if current is not None:
                conn.execute("UPDATE dispositions SET superseded_by = ? WHERE id = ?", (new_id, current["id"]))  # fmt: skip
            row = conn.execute("SELECT * FROM dispositions WHERE id = ?", (new_id,)).fetchone()  # fmt: skip
            after = self._disposition(row)
            self._log(conn, reviewer, "disposition.set", f"{kind}:{ref}", snapshot_id=snapshot_id, before=self._disposition(current) if current else {"state": "unreviewed"}, after=after)  # fmt: skip
            return after

    def history(self, snapshot_id: str, kind: str, ref: str) -> list[dict[str, Any]]:
        """The subject's dispositions, newest first."""
        with self._read() as conn:
            rows = conn.execute(
                "SELECT * FROM dispositions WHERE snapshot_id = ? AND kind = ? AND ref = ? ORDER BY seq DESC",  # fmt: skip
                (snapshot_id, kind, ref),
            ).fetchall()
        return [self._disposition(r) for r in rows]

    def current(
        self, snapshot_id: str, kind: str | None = None
    ) -> list[dict[str, Any]]:
        """Every subject's current disposition in the snapshot (of *kind*)."""
        with self._read() as conn:
            rows = conn.execute(
                "SELECT * FROM dispositions WHERE snapshot_id = ? AND superseded_by IS NULL AND (? IS NULL OR kind = ?) ORDER BY seq",  # fmt: skip
                (snapshot_id, kind, kind),
            ).fetchall()
        return [self._disposition(r) for r in rows]

    # -- cases ------------------------------------------------------------------

    def create_case(self, title: str, question: str, owner: str) -> str:
        with self._tx() as conn:
            case_id = _id("c")
            now = _now()
            conn.execute("INSERT INTO cases VALUES (?, ?, ?, ?, 'open', ?, ?, ?)", (case_id, title, question, owner, now, now, self._seq(conn, "cases")))  # fmt: skip
            self._log(conn, owner, "case.create", case_id, case_id=case_id, after={"title": title, "question": question, "status": "open"})  # fmt: skip
            return case_id

    def _case_row(self, conn: sqlite3.Connection, case_id: str) -> sqlite3.Row:
        row: sqlite3.Row | None = conn.execute(
            "SELECT * FROM cases WHERE case_id = ?", (case_id,)
        ).fetchone()
        if row is None:
            raise UnknownCase(case_id)
        return row

    def update_case(self, case_id: str, actor: str, **changes: str) -> None:
        with self._tx() as conn:
            row = self._case_row(conn, case_id)
            before = {k: row[k] for k in changes}
            sets = ", ".join(f"{k} = ?" for k in changes)
            conn.execute(f"UPDATE cases SET {sets}, updated_at = ? WHERE case_id = ?", (*changes.values(), _now(), case_id))  # fmt: skip
            self._log(conn, actor, "case.update", case_id, case_id=case_id, before=before, after=dict(changes))  # fmt: skip

    def _open(self, conn: sqlite3.Connection, case_id: str) -> None:
        if self._case_row(conn, case_id)["status"] != "open":
            raise CaseClosed(case_id)

    def add_item(self, case_id: str, snapshot_id: str, kind: str, ref: str, actor: str) -> str:  # fmt: skip
        with self._tx() as conn:
            self._open(conn, case_id)
            item_id = _id("i")
            conn.execute("INSERT INTO case_items VALUES (?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?)", (item_id, case_id, snapshot_id, kind, ref, actor, _now(), self._seq(conn, "case_items")))  # fmt: skip
            conn.execute("UPDATE cases SET updated_at = ? WHERE case_id = ?", (_now(), case_id))  # fmt: skip
            self._log(conn, actor, "case.item_add", item_id, case_id=case_id, snapshot_id=snapshot_id, after={"kind": kind, "ref": ref})  # fmt: skip
            return item_id

    def remove_item(self, case_id: str, item_id: str, actor: str) -> None:
        """Mark the item removed (it stays in the case's record)."""
        with self._tx() as conn:
            self._open(conn, case_id)
            row = conn.execute("SELECT * FROM case_items WHERE item_id = ? AND case_id = ? AND removed_at IS NULL", (item_id, case_id)).fetchone()  # fmt: skip
            if row is None:
                raise UnknownItem(item_id)
            now = _now()
            conn.execute("UPDATE case_items SET removed_by = ?, removed_at = ? WHERE item_id = ?", (actor, now, item_id))  # fmt: skip
            conn.execute("UPDATE cases SET updated_at = ? WHERE case_id = ?", (now, case_id))  # fmt: skip
            self._log(conn, actor, "case.item_remove", item_id, case_id=case_id, snapshot_id=row["snapshot_id"], before={"kind": row["kind"], "ref": row["ref"]})  # fmt: skip

    def add_note(self, case_id: str, body: str, author: str) -> dict[str, Any]:
        with self._tx() as conn:
            self._open(conn, case_id)
            note_id = _id("n")
            now = _now()
            conn.execute("INSERT INTO case_notes VALUES (?, ?, ?, ?, ?, ?)", (note_id, case_id, author, body, now, self._seq(conn, "case_notes")))  # fmt: skip
            conn.execute("UPDATE cases SET updated_at = ? WHERE case_id = ?", (now, case_id))  # fmt: skip
            self._log(conn, author, "case.note", note_id, case_id=case_id, after={"body": body})  # fmt: skip
            return {"note_id": note_id, "author": author, "body": body, "at": now}

    def cases(self) -> list[dict[str, Any]]:
        with self._read() as conn:
            rows = conn.execute("SELECT * FROM cases ORDER BY seq DESC").fetchall()
            counts = dict(conn.execute("SELECT case_id, COUNT(*) FROM case_items WHERE removed_at IS NULL GROUP BY case_id").fetchall())  # fmt: skip
        return [{**{k: r[k] for k in ("case_id", "title", "question", "owner", "status", "created_at", "updated_at")}, "items": int(counts.get(r["case_id"], 0))} for r in rows]  # fmt: skip

    def case(self, case_id: str) -> dict[str, Any]:
        with self._read() as conn:
            row = self._case_row(conn, case_id)
            items = conn.execute("SELECT * FROM case_items WHERE case_id = ? ORDER BY seq", (case_id,)).fetchall()  # fmt: skip
            notes = conn.execute("SELECT * FROM case_notes WHERE case_id = ? ORDER BY seq", (case_id,)).fetchall()  # fmt: skip
        out = {k: row[k] for k in ("case_id", "title", "question", "owner", "status", "created_at", "updated_at")}  # fmt: skip
        out["items"] = []
        for i in items:
            item = {k: i[k] for k in ("item_id", "snapshot_id", "kind", "ref", "added_by", "added_at", "removed_by", "removed_at")}  # fmt: skip
            item["disposition"] = None
            if i["kind"] in SUBJECTS:
                h = self.history(i["snapshot_id"], i["kind"], i["ref"])
                item["disposition"] = h[0] if h else {"state": "unreviewed"}
            out["items"].append(item)
        out["snapshots"] = sorted({i["snapshot_id"] for i in items if i["removed_at"] is None})  # fmt: skip
        out["notes"] = [{k: n[k] for k in ("note_id", "author", "body", "at")} for n in notes]  # fmt: skip
        return out

    # -- the change log ------------------------------------------------------------

    def log(self, case_id: str | None, snapshot_id: str | None, limit: int) -> list[dict[str, Any]]:  # fmt: skip
        """The change log, newest first (of a case, or a snapshot). A case's
        log also holds the dispositions set on the findings and candidates
        it holds or held (a removed item stays in its record), in their
        snapshots, whenever they were set."""
        with self._read() as conn:
            rows = conn.execute(
                "SELECT * FROM review_log WHERE (? IS NULL OR case_id = ? OR (action = 'disposition.set' AND EXISTS ("  # fmt: skip
                "SELECT 1 FROM case_items ci WHERE ci.case_id = ? AND ci.kind || ':' || ci.ref = review_log.target AND ci.snapshot_id = review_log.snapshot_id))) "  # fmt: skip
                "AND (? IS NULL OR snapshot_id = ?) ORDER BY seq DESC LIMIT ?",
                (case_id, case_id, case_id, snapshot_id, snapshot_id, limit),
            ).fetchall()
        return [
            {
                "seq": r["seq"],
                "at": r["at"],
                "actor": r["actor"],
                "action": r["action"],
                "target": r["target"],
                "case_id": r["case_id"],
                "snapshot_id": r["snapshot_id"],
                "before": None if r["before"] is None else json.loads(r["before"]),
                "after": None if r["after"] is None else json.loads(r["after"]),
            }
            for r in rows
        ]
