"""The admin audit log (design §5.4, §9).

Every admin action that changes state writes one ``audit`` row in the same
transaction as the change, so the log can never claim a change that was
rolled back, or miss one that was committed. ``record`` therefore opens no
transaction of its own; the write guard in ``db`` refuses it outside one.

**What goes in a row.** ``target`` is ``user:<id>``, ``group:<id>`` and so on,
and the detail is JSON with sorted keys naming what changed (ids, hashes,
counts). Rows identify people by id, never by e-mail or name, and never hold
answer-key content, passwords or codes. The pages look the live name up from
the id, so the log needs no personal data to be readable. Ids are never
reused (the tables use AUTOINCREMENT), so an old row can never point at a
newer person.

**Deleting a student** removes the person's rows from every other table, and
``scrub`` then removes anything in the log that still names them, as a
second line of defence for rows written by older code or by a mistake.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from miquiz.db import Connection, from_db_time, to_db_time
from miquiz.paging import Page, paginate


def record(
    conn: Connection,
    *,
    at: datetime,
    actor_id: int | None,
    action: str,
    target: str | None,
    detail: Mapping[str, object],
) -> int:
    """Insert one audit row inside the caller's transaction; return its id."""
    cur = conn.execute(
        "INSERT INTO audit (at, actor_id, action, target, detail_json)"
        " VALUES (?, ?, ?, ?, ?)",
        (to_db_time(at), actor_id, action, target, _dump(detail)),
    )
    assert cur.lastrowid is not None
    return cur.lastrowid


def _dump(value: object) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


# --- scrubbing ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Person:
    """The identifying text of someone being deleted."""

    email: str
    name: str


def redaction_token(secret: bytes, email: str) -> str:
    """A stable stand-in for a deleted person: the same person always gets the
    same token (so an investigation can still see that two rows were about one
    person), but the token cannot be turned back into the e-mail, and without
    ``secret.key`` it cannot even be recomputed from a guessed address."""
    key = email.strip().casefold().encode()
    mac = hmac.new(secret, b"miquiz-audit-redact-v1|" + key, hashlib.sha256)
    return "deleted:" + mac.hexdigest()[:12]


_WORD = re.compile(r"\w+")


@dataclass(frozen=True)
class _Rule:
    plain: str  # what to look for, case-folded: the cheap pre-check
    pattern: re.Pattern[str]  # the strict match that is actually replaced
    token: str


def _rules(person: Person, token: str) -> tuple[_Rule | None, _Rule | None, str | None]:
    """(e-mail rule, name rule, first word of the name) for one person.

    An e-mail must not be part of a longer address ("joann@x.se" does not
    contain "ann@x.se"), and a name must not be part of a longer word
    ("Annual" does not contain "Ann"). Case is ignored; spaces in a name match
    any run of white space.
    """
    email_rule = name_rule = first_word = None
    email = person.email.strip()
    if email:
        strict = re.compile(
            r"(?<![\w.+\-])" + re.escape(email) + r"(?![\w\-]|\.\w)", re.IGNORECASE
        )
        email_rule = _Rule(email.casefold(), strict, token)
    words = person.name.split()
    if words:
        body = r"\s+".join(re.escape(w) for w in words)
        pattern = re.compile(r"(?<!\w)" + body + r"(?!\w)", re.IGNORECASE)
        name_rule = _Rule(" ".join(words).casefold(), pattern, token)
        first = _WORD.search(person.name)
        first_word = first.group().casefold() if first else None
    return email_rule, name_rule, first_word


def _walk(value: Any, fn: Any) -> Any:
    """Apply ``fn`` to every string (and dict key) in a JSON value."""
    if isinstance(value, str):
        return fn(value)
    if isinstance(value, list):
        items: list[Any] = value  # pyright: ignore[reportUnknownVariableType]
        return [_walk(v, fn) for v in items]
    if isinstance(value, dict):
        mapping: dict[Any, Any] = value  # pyright: ignore[reportUnknownVariableType]
        return {
            fn(k) if isinstance(k, str) else k: _walk(v, fn) for k, v in mapping.items()
        }
    return value


def _strings(value: Any) -> list[str]:
    out: list[str] = []

    def collect(text: str) -> str:
        out.append(text)
        return text

    _walk(value, collect)
    return out


def scrub(conn: Connection, people: list[Person], secret: bytes) -> int:
    """Replace the e-mail and name of each person in every audit row with their
    token. Returns how many rows changed. Runs inside the caller's transaction.

    Checking every person against every row is quadratic, so each row is
    first narrowed down: every address contains "@", so a row without one
    skips the e-mail checks, and a name is only tried when its first word
    appears in the row. The strict patterns then run on the few rules left.
    Rows hold ids rather than addresses, so most rows cost one JSON parse.
    """
    if not people:
        return 0
    email_rules: list[_Rule] = []
    by_first_word: dict[str, list[_Rule]] = {}
    loose_names: list[_Rule] = []  # names without a word character, e.g. "***"
    for person in people:
        email_rule, name_rule, first_word = _rules(
            person, redaction_token(secret, person.email)
        )
        if email_rule:
            email_rules.append(email_rule)
        if name_rule and first_word:
            by_first_word.setdefault(first_word, []).append(name_rule)
        elif name_rule:
            loose_names.append(name_rule)

    changed = 0
    rows = conn.execute("SELECT id, target, detail_json FROM audit").fetchall()
    for row in rows:
        target: str | None = row["target"]
        text: str = row["detail_json"]
        try:
            parsed: Any = json.loads(text)
            as_json = True
        except ValueError:
            parsed, as_json = text, False
        haystack = "\n".join([target or "", *_strings(parsed)]).casefold()
        found: dict[int, _Rule] = {}
        if "@" in haystack:
            for rule in email_rules:
                if rule.plain in haystack:
                    found[id(rule)] = rule
        for word in set(_WORD.findall(haystack)):
            for rule in by_first_word.get(word, ()):
                if rule.plain in haystack:
                    found[id(rule)] = rule
        for rule in loose_names:
            if rule.plain in haystack:
                found[id(rule)] = rule
        if not found:
            continue
        rules = list(found.values())

        def clean(s: str, rules: list[_Rule] = rules) -> str:
            for rule in rules:
                s = rule.pattern.sub(rule.token, s)
            return s

        new_target = None if target is None else clean(target)
        new_value = _walk(parsed, clean)
        # Compare the content, not the text: writing a row back re-formats its
        # JSON, and a row that names nobody must be left exactly as it was
        # (the cheap pre-check also passes for "Annual" when scrubbing "Ann").
        if new_target == target and new_value == parsed:
            continue
        conn.execute(
            "UPDATE audit SET target = ?, detail_json = ? WHERE id = ?",
            (new_target, _dump(new_value) if as_json else str(new_value), row["id"]),
        )
        changed += 1
    return changed


# --- reading ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Entry:
    id: int
    at: datetime
    actor_id: int | None
    actor_label: str
    action: str
    target: str | None
    target_label: str
    detail: Any  # parsed JSON; the raw text if it was not JSON


SYSTEM = "system / command line"
_TARGET = re.compile(r"^(user|group):(\d+)$")


def _where(
    actor_id: int | None,
    action: str | None,
    since: datetime | None,
    until: datetime | None,
) -> tuple[str, list[object]]:
    clauses: list[str] = []
    params: list[object] = []
    if actor_id is not None:
        if actor_id == 0:
            clauses.append("actor_id IS NULL")
        else:
            clauses.append("actor_id = ?")
            params.append(actor_id)
    if action:
        if action.endswith("."):  # a family of actions: "user."
            clauses.append("substr(action, 1, ?) = ?")
            params += [len(action), action]
        else:
            clauses.append("action = ?")
            params.append(action)
    if since is not None:
        clauses.append("at >= ?")
        params.append(to_db_time(since))
    if until is not None:
        clauses.append("at < ?")
        params.append(to_db_time(until))
    return (" WHERE " + " AND ".join(clauses)) if clauses else "", params


def list_entries(
    conn: Connection,
    *,
    actor_id: int | None = None,
    action: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    page: int = 1,
) -> tuple[list[Entry], Page]:
    """One page of the log, newest first, with names looked up from the ids.

    ``actor_id=0`` means "no actor" (the command line); ``None`` means any.
    ``since`` is inclusive and ``until`` exclusive.
    """
    where, params = _where(actor_id, action, since, until)
    total = int(
        conn.execute("SELECT count(*) FROM audit" + where, params).fetchone()[0]
    )
    paging = paginate(total, page)
    rows = conn.execute(
        "SELECT id, at, actor_id, action, target, detail_json FROM audit"
        + where
        + " ORDER BY at DESC, id DESC LIMIT ? OFFSET ?",
        [*params, paging.limit, paging.offset],
    ).fetchall()

    user_ids = {r["actor_id"] for r in rows if r["actor_id"] is not None}
    group_ids: set[int] = set()
    for r in rows:
        m = _TARGET.match(r["target"] or "")
        if m:
            (user_ids if m[1] == "user" else group_ids).add(int(m[2]))
    users = _lookup(conn, "SELECT id, name, email FROM user WHERE id IN ", user_ids)
    group_names = _lookup(conn, "SELECT id, name FROM grp WHERE id IN ", group_ids)

    def person(uid: int) -> str:
        found = users.get(uid)
        return f"{found[0]} ({found[1]})" if found else f"deleted user #{uid}"

    entries: list[Entry] = []
    for r in rows:
        m = _TARGET.match(r["target"] or "")
        if m and m[1] == "user":
            target_label = person(int(m[2]))
        elif m:
            gone = f"deleted group #{m[2]}"
            target_label = (
                group_names[int(m[2])][0] if int(m[2]) in group_names else gone
            )
        else:
            target_label = r["target"] or ""
        try:
            detail: Any = json.loads(r["detail_json"])
        except ValueError:
            detail = r["detail_json"]
        entries.append(
            Entry(
                id=r["id"],
                at=from_db_time(r["at"]),
                actor_id=r["actor_id"],
                actor_label=SYSTEM if r["actor_id"] is None else person(r["actor_id"]),
                action=r["action"],
                target=r["target"],
                target_label=target_label,
                detail=detail,
            )
        )
    return entries, paging


def _lookup(conn: Connection, sql: str, ids: set[int]) -> dict[int, tuple[str, ...]]:
    if not ids:
        return {}
    marks = ",".join("?" for _ in ids)
    rows = conn.execute(sql + f"({marks})", sorted(ids)).fetchall()
    return {r[0]: tuple(r[1:]) for r in rows}


def actions_present(conn: Connection) -> list[str]:
    """Every action name in the log, for the filter menu."""
    return [
        r[0] for r in conn.execute("SELECT DISTINCT action FROM audit ORDER BY action")
    ]
