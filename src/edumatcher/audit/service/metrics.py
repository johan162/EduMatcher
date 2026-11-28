"""The metric registry (workplan AG12 stubs, completed in AG14; design
§3.2: the backend owns metric definitions, and every view uses the same).

``/analyze`` (the Explorer's Pivot) computes one :data:`MEASURES` entry over
the admitted orders that match a filter, grouped by up to two
:data:`DIMENSIONS`. Both are enumerated: no expression, column name or
code comes from a request. A dimension is also a field of the episodes
filter grammar under the same name, so a cell's rows are one
``/episodes`` filter away.
"""

from __future__ import annotations

import statistics
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from edumatcher.audit.service.market import END_OWNER

#: The population every measure here is over.
POPULATION = (
    "Admitted orders and quote legs (order episodes that reached the book), "
    "in the snapshot or window, that pass the filter"
)


@dataclass(frozen=True)
class Cell:
    value: float | int | None
    numerator: int | None
    denominator: int | None
    #: The rows the value is computed over.
    n: int


@dataclass(frozen=True)
class Measure:
    id: str
    label: str
    unit: str
    definition: str
    compute: Callable[[Sequence[dict[str, Any]]], Cell]


@dataclass(frozen=True)
class Dimension:
    id: str
    label: str
    #: The column of the episodes table (build.py) it groups by.
    column: str


def _orders(rows: Sequence[dict[str, Any]]) -> Cell:
    return Cell(len(rows), None, None, len(rows))


def _owner_cancel_rate(rows: Sequence[dict[str, Any]]) -> Cell:
    cancelled = sum(r["end_kind"] == END_OWNER for r in rows)
    return Cell(
        cancelled / len(rows) if rows else None, cancelled, len(rows), len(rows)
    )


def _median_lifetime(rows: Sequence[dict[str, Any]]) -> Cell:
    ended = [r["lifetime_ns"] for r in rows if r["lifetime_ns"] is not None]
    value = int(statistics.median(ended)) if ended else None
    return Cell(value, None, None, len(ended))


MEASURES: dict[str, Measure] = {
    m.id: m
    for m in (
        Measure("orders", "Orders", "orders", "How many admitted orders", _orders),
        Measure(
            "owner_cancel_rate",
            "Owner-cancel rate",
            "share",
            "Orders cancelled by their own gateway (cancel.owner: its cancel, "
            "a quote cancel or an OCO cancel) over admitted orders",
            _owner_cancel_rate,
        ),
        Measure(
            "median_lifetime",
            "Median lifetime",
            "ns",
            "The median time from admission to the order's end, over orders "
            "that ended (one still resting has no lifetime); receipt clock",
            _median_lifetime,
        ),
    )
}

DIMENSIONS: dict[str, Dimension] = {
    d.id: d
    for d in (
        Dimension("gateway", "Gateway", "actor"),
        Dimension("symbol", "Symbol", "symbol"),
        Dimension("phase", "Phase at admission", "phase"),
        Dimension("type", "Order type", "type"),
        Dimension("side", "Side", "side"),
        Dimension("end", "End", "end_kind"),
        Dimension("run", "Engine run", "run"),
    )
}

#: At most this many dimensions per pivot (design §8: up to two).
MAX_DIMENSIONS = 2

__all__ = [
    "DIMENSIONS",
    "MAX_DIMENSIONS",
    "MEASURES",
    "POPULATION",
    "Cell",
    "Dimension",
    "Measure",
]
