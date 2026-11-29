"""``reproduce`` blocks (workplan AG10, design §8.1).

Every snapshot read carries one: ``api``, the request that returns the same
page again (its filter in canonical form, its cursor, its limits), and
``cli``, the ``pm-audit-replay`` command line that selects the same
entities, or ``None`` with ``cli_reason`` saying why there is none.

A command line never names a host path (the browser never sees one, AG1):
it reads the collection through ``$AUDIT_COLLECTION``, which the operator
sets to the directory ``audit_collections`` gives that collection id. It
reads the files as they are now, so it agrees with the snapshot while
nothing has been written since the pin.
"""

from __future__ import annotations

import shlex
from collections.abc import Iterable
from typing import Any
from urllib.parse import quote, urlencode

from edumatcher.audit.service.filters import Filter

COLLECTION_ENV = "AUDIT_COLLECTION"
#: What a command line reads, said once in every block that has one.
READS = (
    f"${COLLECTION_ENV} is the collection's directory (audit_collections). "
    "The command reads its files as they are now: the same as the snapshot "
    "while nothing has been written since the pin."
)
NO_EVENTS_CLI = (
    "pm-audit-cli events lists records in receipt order and matches gateways "
    "by gateway id only; no command line selects this page"
)
NO_MARKET_CLI = "No command line computes this view"
NO_AGGREGATE_CLI = (
    "pm-audit-cli stats and gateways summarise the trail by other counting rules; "
    "no command line gives these metrics"
)
NO_EXPLORER_CLI = (
    "pm-audit-replay episodes and story narrate these, but select by other rules; "
    "no command line gives this page"
)
NO_COVERAGE_CLI = (
    "pm-audit-cli verify checks the manifest; no command line computes this view"
)
_LOG = f'"${COLLECTION_ENV}/audit.log"'


def block(
    path: str,
    params: Iterable[tuple[str, str | int | None]],
    cli: dict[str, Any] | None = None,
    reason: str | None = None,
) -> dict[str, Any]:
    """The block for a ``GET`` of *path* with *params* (``None`` left out)."""
    query = urlencode(
        [(k, str(v)) for k, v in params if v is not None and v != ""],
        quote_via=quote,
    )
    return {
        "api": {"method": "GET", "url": f"{path}?{query}" if query else path},
        "cli": cli,
        "cli_reason": None if cli is not None else reason,
    }


def _command(collection_id: str, args: list[str]) -> dict[str, Any]:
    return {
        "command": " ".join(["pm-audit-replay", "--log-file", _LOG, *args]),
        "collection_id": collection_id,
        "env": COLLECTION_ENV,
        "note": READS,
    }


def story_cli(
    collection_id: str,
    snapshot_id: str,
    entity_kind: str,
    entity_id: str,
    depth: int,
    run_id: int | None,
) -> tuple[dict[str, Any] | None, str | None]:
    """``pm-audit-replay story`` for the same entity and depth, into an index
    of its own (never the operator's default one)."""
    if run_id is not None:
        return None, "pm-audit-replay story has no engine-run selector"
    db = f'"${{TMPDIR:-/tmp}}/audit-replay-{snapshot_id}.db"'
    args = ["--db", db, "story", "--rebuild", f"--{entity_kind}", shlex.quote(entity_id)]  # fmt: skip
    return _command(collection_id, [*args, "--depth", str(depth), "--format", "json"]), None  # fmt: skip


def findings_cli(
    collection_id: str, flt: Filter, forensics_attached: bool
) -> tuple[dict[str, Any] | None, str | None]:
    """``pm-audit-replay anomalies`` when it can select the same findings: a
    severity floor and episode kinds, over the replay's findings only."""
    args = ["anomalies"]
    replay_only = False
    for c in flt.clauses:
        if c.field == "severity" and c.op == ">=":
            args += ["--severity", str(c.values[0])]
        elif c.field == "kind":
            for value in c.values:
                args += ["--kind", str(value)]
        elif c.field == "origin" and c.values == ("replay",):
            replay_only = True
        else:
            return None, f"pm-audit-replay anomalies cannot select `{c.text}`"
    if forensics_attached and not replay_only:
        return None, (
            "The findings include pm-sim-forensics checks, which "
            "pm-audit-replay does not list; add origin:replay"
        )
    return _command(collection_id, [*args, "--format", "json"]), None


__all__ = [
    "COLLECTION_ENV",
    "NO_EVENTS_CLI",
    "NO_AGGREGATE_CLI",
    "NO_COVERAGE_CLI",
    "NO_EXPLORER_CLI",
    "NO_MARKET_CLI",
    "READS",
    "block",
    "findings_cli",
    "story_cli",
]
