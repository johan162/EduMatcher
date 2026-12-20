"""Shared helpers for the tests of groups, students, admins and the audit log."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from miquiz.db import Connection, to_db_time, transaction
from tests.conftest import FROZEN_AT

SECRET = b"k" * 32
ACTOR = 1  # an admin id used where only "who did it" matters


def wal_is_empty(db_path: Path) -> bool:
    """Whether everything is in the database file itself. Once the last
    connection closes, most SQLite builds delete the -wal file, but Apple's
    keeps an empty one."""
    wal = db_path.with_name(db_path.name + "-wal")
    return not wal.exists() or wal.stat().st_size == 0


def count(
    conn: Connection, table: str, where: str = "1", params: tuple[object, ...] = ()
) -> int:
    return int(
        conn.execute(f"SELECT count(*) FROM {table} WHERE {where}", params).fetchone()[
            0
        ]
    )


def make_group(
    conn: Connection, name: str, *, reg_code: str | None = None, description: str = ""
) -> int:
    with transaction(conn):
        cur = conn.execute(
            "INSERT INTO grp (name, description, reg_code) VALUES (?, ?, ?)",
            (name, description, reg_code),
        )
    assert cur.lastrowid is not None
    return cur.lastrowid


def add_member(conn: Connection, group_id: int, user_id: int) -> None:
    with transaction(conn):
        conn.execute(
            "INSERT INTO grp_member (grp_id, user_id) VALUES (?, ?)",
            (group_id, user_id),
        )


def members_of(conn: Connection, group_id: int) -> set[int]:
    return {
        r[0]
        for r in conn.execute(
            "SELECT user_id FROM grp_member WHERE grp_id = ?", (group_id,)
        )
    }


def groups_of(conn: Connection, user_id: int) -> set[str]:
    rows = conn.execute(
        "SELECT g.name FROM grp g JOIN grp_member m ON m.grp_id = g.id WHERE m.user_id = ?",
        (user_id,),
    )
    return {r[0] for r in rows}


def put_audit(
    conn: Connection,
    *,
    action: str = "x",
    target: str | None = None,
    detail: dict[str, object] | str | None = None,
    actor_id: int | None = None,
    at: datetime = FROZEN_AT,
) -> int:
    """A raw audit row, as an older or foreign code path might have written it."""
    text = (
        detail
        if isinstance(detail, str)
        else json.dumps(detail or {}, ensure_ascii=False)
    )
    with transaction(conn):
        cur = conn.execute(
            "INSERT INTO audit (at, actor_id, action, target, detail_json) VALUES (?, ?, ?, ?, ?)",
            (to_db_time(at), actor_id, action, target, text),
        )
    assert cur.lastrowid is not None
    return cur.lastrowid


def audit_rows(conn: Connection, action: str | None = None) -> list[dict[str, Any]]:
    sql = "SELECT id, at, actor_id, action, target, detail_json FROM audit"
    params: tuple[object, ...] = ()
    if action is not None:
        sql += " WHERE action = ?"
        params = (action,)
    return [
        {**dict(r), "detail": json.loads(r["detail_json"])}
        for r in conn.execute(sql + " ORDER BY id", params)
    ]


def all_audit_text(conn: Connection) -> str:
    """Everything in the audit table as one lower-cased string, for PII scans."""
    rows = conn.execute("SELECT action, target, detail_json FROM audit").fetchall()
    return "\n".join(" ".join(str(c) for c in row) for row in rows).lower()


def add_setting(conn: Connection, key: str, value: object) -> None:
    with transaction(conn):
        conn.execute(
            "INSERT OR REPLACE INTO setting (key, value) VALUES (?, ?)",
            (key, json.dumps(value)),
        )
