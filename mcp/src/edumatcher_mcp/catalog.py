"""The whitelist of REST endpoints the MCP server may call (see catalog.json)."""

from __future__ import annotations

import json
import re
from functools import cache
from importlib import resources
from typing import Any

AREAS = ("trading", "market", "clearing", "audit")


@cache
def endpoints() -> list[dict[str, Any]]:
    text = resources.files(__package__).joinpath("catalog.json").read_text()
    data: list[dict[str, Any]] = json.loads(text)
    return data


@cache
def _patterns() -> list[tuple[str, re.Pattern[str], dict[str, Any]]]:
    return [
        (
            e["method"],
            re.compile(
                "^" + re.sub(r"\\\{[^}]+\\\}", "[^/]+", re.escape(e["path"])) + "$"
            ),
            e,
        )
        for e in endpoints()
    ]


def match(method: str, path: str) -> dict[str, Any] | None:
    """Return the catalog entry a concrete method+path resolves to, if any."""
    # httpx resolves dot segments, so "{id}" = ".." could escape the whitelist,
    # and cuts the path at "#", so the path checked would not be the one sent.
    if "%" in path or "#" in path or any(seg in (".", "..") for seg in path.split("/")):
        return None
    method = method.upper()
    for m, pattern, entry in _patterns():
        if m == method and pattern.match(path):
            return entry
    return None


def find(method: str, template: str) -> dict[str, Any] | None:
    """Return the catalog entry with exactly this method and path template."""
    method = method.upper()
    return next(
        (e for e in endpoints() if e["method"] == method and e["path"] == template),
        None,
    )


def search(area: str | None = None, text: str | None = None) -> list[dict[str, Any]]:
    needle = (text or "").lower()
    return [
        e
        for e in endpoints()
        if (area is None or e["area"] == area)
        and (
            not needle or needle in e["path"].lower() or needle in e["summary"].lower()
        )
    ]
