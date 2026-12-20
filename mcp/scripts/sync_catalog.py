"""Regenerate src/edumatcher_mcp/catalog.json from the gateway's OpenAPI spec.

    .venv/bin/python scripts/sync_catalog.py [--check]

Only endpoints in the areas the MCP server exposes are kept; admin, market-maker
quoting and non-trader bootstrap endpoints are dropped.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SPEC = HERE.parents[1] / "spec" / "rest" / "openapi.json"
OUT = HERE.parent / "src" / "edumatcher_mcp" / "catalog.json"

# First matching prefix wins; None means "not exposed".
AREAS: list[tuple[str, str | None]] = [
    ("/api/v1/admin", None),
    ("/api/v1/quotes", None),
    ("/api/v1/bootstrap/trader", "trading"),
    ("/api/v1/bootstrap", None),
    ("/api/v1/clearing", "clearing"),
    ("/api/v1/audit", "audit"),
    ("/api/v1/history/orders", "trading"),
    ("/api/v1/history/fills", "trading"),
    ("/api/v1/history", "market"),
    ("/api/v1/reference", "market"),
    ("/api/v1/book", "market"),
    ("/api/v1/news", "market"),
    ("/api/v1/companies", "market"),
    ("/api/v1/session", "market"),
    ("/api/v1/halts", "market"),
    ("/api/v1/", "trading"),
]


def area_of(path: str) -> str | None:
    for prefix, area in AREAS:
        if path.startswith(prefix):
            return area
    return None


def _schema_type(schema: dict[str, Any], spec: dict[str, Any]) -> str:
    """A short type: `string`, `integer|null`, `enum(BUY,SELL)`,
    `array[ComboLegRequest]`. A reference to an enum is resolved to its values;
    a reference to an object keeps its name."""
    if "anyOf" in schema:
        return "|".join(_schema_type(s, spec) for s in schema["anyOf"])
    if "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[-1]
        target = spec["components"]["schemas"].get(name, {})
        return _schema_type(target, spec) if "enum" in target else name
    if "enum" in schema:
        return "enum(" + ",".join(map(str, schema["enum"])) + ")"
    if schema.get("type") == "array" and "items" in schema:
        return f"array[{_schema_type(schema['items'], spec)}]"
    return str(schema.get("type", ""))


def _first_line(text: str | None) -> str:
    return (text or "").split("\n")[0]


def _body(schema: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    """The request body: its schema name and its fields, one level deep."""
    name = schema.get("$ref", "").rsplit("/", 1)[-1]
    target = spec["components"]["schemas"].get(name, schema)
    required = set(target.get("required", []))
    return {
        "schema": name,
        "fields": [
            {
                "name": field,
                "type": _schema_type(prop, spec),
                "required": field in required,
                "description": _first_line(prop.get("description")),
            }
            for field, prop in target.get("properties", {}).items()
        ],
    }


def build(spec: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for path, ops in spec["paths"].items():
        area = area_of(path)
        if area is None:
            continue
        for method, op in ops.items():
            params = [
                {
                    "name": p["name"],
                    "in": p["in"],
                    "required": p.get("required", False),
                    "type": _schema_type(p.get("schema", {}), spec),
                    "description": _first_line(p.get("description")),
                }
                for p in op.get("parameters", [])
                if p["in"] in ("path", "query")
            ]
            entry: dict[str, Any] = {
                "area": area,
                "method": method.upper(),
                "path": path,
                "summary": op.get("summary", ""),
                "params": params,
            }
            body = op.get("requestBody", {}).get("content", {}).get("application/json")
            if body:
                entry["body"] = _body(body["schema"], spec)
            out.append(entry)
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="fail if out of date")
    args = parser.parse_args()
    text = json.dumps(build(json.loads(SPEC.read_text())), indent=1) + "\n"
    if args.check:
        if not OUT.exists() or OUT.read_text() != text:
            print(f"{OUT} is out of date; run scripts/sync_catalog.py", file=sys.stderr)
            return 1
        return 0
    OUT.write_text(text)
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
