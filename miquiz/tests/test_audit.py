"""The audit log: one row per state change, written in the caller's transaction."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from miquiz import audit
from miquiz.db import Connection, WriteOutsideTransaction, to_db_time, transaction
from tests.conftest import FROZEN_AT
from tests.factories import make_user


def rows(db: Connection) -> list[tuple[object, ...]]:
    return [
        tuple(r)
        for r in db.execute(
            "SELECT id, at, actor_id, action, target, detail_json FROM audit"
            " ORDER BY id"
        )
    ]


def test_record_writes_one_row(db: Connection) -> None:
    admin = make_user(db, "admin@example.org", role="admin")
    at = FROZEN_AT + timedelta(minutes=5)
    with transaction(db):
        row_id = audit.record(
            db,
            at=at,
            actor_id=admin,
            action="bank.upload",
            target="bank_version:3",
            detail={"sha256": "ab", "n_questions": 60, "book_version": "1.0.0"},
        )
    assert rows(db) == [
        (
            row_id,
            to_db_time(at),
            admin,
            "bank.upload",
            "bank_version:3",
            '{"book_version":"1.0.0","n_questions":60,"sha256":"ab"}',
        )
    ]


def test_detail_is_sorted_json_and_keeps_non_ascii(db: Connection) -> None:
    with transaction(db):
        audit.record(
            db,
            at=FROZEN_AT,
            actor_id=None,
            action="user.create",
            target=None,
            detail={"z": 1, "a": "Åsa", "m": [1, None]},
        )
    [(_, _, actor, _, target, detail)] = rows(db)
    assert (actor, target) == (None, None)
    assert detail == '{"a":"Åsa","m":[1,null],"z":1}'
    assert json.loads(str(detail)) == {"z": 1, "a": "Åsa", "m": [1, None]}


def test_record_outside_a_transaction_is_refused(db: Connection) -> None:
    with pytest.raises(WriteOutsideTransaction):
        audit.record(
            db, at=FROZEN_AT, actor_id=None, action="x", target=None, detail={}
        )
    assert rows(db) == []


def test_a_rolled_back_change_leaves_no_audit_row(db: Connection) -> None:
    with pytest.raises(RuntimeError), transaction(db):
        audit.record(
            db, at=FROZEN_AT, actor_id=None, action="x", target=None, detail={}
        )
        raise RuntimeError("the change itself failed")
    assert rows(db) == []
