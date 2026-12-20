"""Static backstop for the transaction rule (design §3).

The runtime guard in ``db`` refuses a write outside ``transaction()`` on any
connection from ``db.connect``. This test makes sure there is no other way to
get a connection or to steer transactions by hand anywhere in ``src/``.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "miquiz"
DB_MODULE = SRC / "db.py"
# Upper case only: SQL here is written in upper case, and prose such as
# "End every session" in a docstring must not count.
TX_CONTROL = re.compile(r"^\s*(BEGIN|COMMIT|ROLLBACK|END|SAVEPOINT|RELEASE)\b")


def sources() -> list[Path]:
    files = sorted(SRC.rglob("*.py"))
    assert DB_MODULE in files
    return files


def test_only_db_opens_sqlite_connections() -> None:
    offenders = []
    for path in sources():
        if path == DB_MODULE:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Attribute)
                and node.attr == "connect"
                and isinstance(node.value, ast.Name)
                and node.value.id == "sqlite3"
            ):
                offenders.append(f"{path.name}:{node.lineno}")
    assert offenders == [], "use miquiz.db.connect()"


def test_transaction_control_only_in_db() -> None:
    offenders = []
    for path in sources():
        if path == DB_MODULE:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if TX_CONTROL.match(node.value):
                    offenders.append(f"{path.name}:{node.lineno}: {node.value!r}")
            if isinstance(node, ast.Attribute) and node.attr in {
                "commit",
                "rollback",
                "isolation_level",
                "executescript",
            }:
                offenders.append(f"{path.name}:{node.lineno}: .{node.attr}")
    assert offenders == [], "use miquiz.db.transaction()"
