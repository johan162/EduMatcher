"""The Audit GUI's typed filter grammar (workplan AG10, design §8.1).

A small, documented grammar for the filter bar and the ``q`` parameter of
the list routes, not an expression language::

    gateway:GW3 end:cancel.owner lifetime<500ms phase:continuous

A filter is clauses separated by spaces, all of which must hold. A clause is
``field`` ``op`` ``value``: ``:`` is *equals* (for ``topic``, *starts
with*), and ``<``, ``<=``, ``>``, ``>=`` compare an ordered field. After
``:`` a comma list is a set of alternatives (``gateway:GW1,GW2``). A value
in double quotes keeps its spaces and commas. A field may appear twice only
to bound a range (``lifetime>1s lifetime<5s``).

Every field is typed (:data:`KINDS`): an id or prefix is matched exactly;
an enum takes one of its listed values in any case; a duration needs a unit
(``ns``, ``us``, ``ms``, ``s``, ``m``, ``h``); a time is ISO-8601 (UTC when
it has no offset) or epoch nanoseconds, on the receipt clock. Unknown fields
and values are refused with suggestions, never ignored. Each list route has
its own fields (:func:`fields`); the registry is shared with ``/analyze``.

A parsed :class:`Filter` is canonical: its clauses sorted, its values as the
server reads them, so the same filter written two ways has one ``text`` and
one ``digest`` (a cursor names the filter by it). The routes compile it to
bound SQL parameters or test rows with :meth:`Filter.test`; no value is
ever spliced into a query.
"""

from __future__ import annotations

import difflib
import hashlib
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from edumatcher.audit.replay import episodes as replay_episodes
from edumatcher.audit.service.findings import LANES
from edumatcher.audit.service.market import (
    END_EXPIRED,
    END_FILLED,
    END_OPEN,
    END_OWNER,
    END_SYSTEM,
)
from edumatcher.models.session import SessionState

#: The list routes with a filter.
EVENTS = "events"
FINDINGS = "findings"
LIFELINES = "lifelines"
EPISODES = "episodes"

ID = "id"
PREFIX = "prefix"
ENUM = "enum"
ORDERED = "ordered"
INT = "int"
DURATION = "duration"
TIME = "time"
KINDS = (ID, PREFIX, ENUM, ORDERED, INT, DURATION, TIME)

EQ = ":"
#: The comparison operators, longest first (``<=`` before ``<``).
COMPARE = ("<=", ">=", "<", ">")

#: Bounds on one filter (design §8.1: bounded inputs).
MAX_TEXT = 500
MAX_CLAUSES = 12
MAX_VALUES = 20

_UNITS = {
    "ns": 1,
    "us": 1_000,
    "ms": 1_000_000,
    "s": 1_000_000_000,
    "m": 60_000_000_000,
    "h": 3_600_000_000_000,
}
_CLAUSE = re.compile(r"^([a-z_]+)(<=|>=|<|>|:)(.*)$", re.DOTALL)
_DURATION = re.compile(r"^(\d+(?:\.\d+)?)([a-z]+)$")
_TIME = re.compile(
    r"^(\d{4}-\d{2}-\d{2})"
    r"(?:T(\d{2}:\d{2}(?::\d{2})?)(?:\.(\d{1,9}))?)?"
    r"(Z|[+-]\d{2}:\d{2})?$"
)


@dataclass(frozen=True)
class Field:
    """One filterable field: its name, type, help text and, for an enum, its
    values in their canonical spelling (in order, for an ordered one)."""

    name: str
    kind: str
    help: str
    values: tuple[str, ...] = ()

    @property
    def ops(self) -> tuple[str, ...]:
        return (EQ,) if self.kind in (ID, PREFIX, ENUM) else (EQ, *COMPARE)


@dataclass(frozen=True)
class Clause:
    """One parsed clause; ``values`` are typed (strings, or nanoseconds)."""

    field: str
    op: str
    values: tuple[str | int, ...]
    kind: str

    @property
    def text(self) -> str:
        return f"{self.field}{self.op}{','.join(_render(self.kind, v) for v in self.values)}"  # fmt: skip


@dataclass(frozen=True)
class Filter:
    """A canonical filter: its clauses sorted, all of which must hold."""

    target: str
    clauses: tuple[Clause, ...]

    @property
    def text(self) -> str:
        return " ".join(c.text for c in self.clauses)

    def digest(self) -> str:
        """Names the filter in a cursor (a cursor is valid for one filter)."""
        return hashlib.sha256(f"{self.target}|{self.text}".encode()).hexdigest()[:12]

    def test(self, attrs: Mapping[str, Any]) -> bool:
        """Whether a row with these typed attributes passes; an attribute that
        is unknown (``None``) never does."""
        return all(_holds(c, attrs.get(c.field)) for c in self.clauses)

    def body(self) -> dict[str, Any]:
        """The parsed form a response returns, so the UI can show chips.
        Times are epoch nanoseconds, past a JavaScript number: strings."""
        return {
            "text": self.text,
            "clauses": [
                {
                    "field": c.field,
                    "op": c.op,
                    "values": [str(v) if c.kind == TIME else v for v in c.values],
                    "text": c.text,
                }
                for c in self.clauses
            ],
        }


class FilterError(ValueError):
    """A filter that does not parse: which clause, why, and what was meant:
    ``suggestions`` for ``term``, the field name or value in ``clause`` they
    would replace."""

    def __init__(
        self,
        message: str,
        clause: str | None = None,
        suggestions: Iterable[str] = (),
        term: str | None = None,
    ) -> None:
        super().__init__(message)
        self.clause = clause
        self.suggestions = list(suggestions)
        self.term = term


#: The replay's episode kinds (design §9.3: the Explorer uses them as they are).
EPISODE_KINDS = (
    replay_episodes.KIND_ORDER,
    replay_episodes.KIND_TRADE,
    replay_episodes.KIND_QUOTE,
    replay_episodes.KIND_OCO,
    replay_episodes.KIND_COMBO,
    replay_episodes.KIND_COMMAND,
    replay_episodes.KIND_MARKET_PHASE,
    replay_episodes.KIND_SESSION,
    replay_episodes.KIND_GATEWAY,
    replay_episodes.KIND_INDEX,
    replay_episodes.KIND_RECOVERY,
    replay_episodes.KIND_ORPHAN,
)
#: Severities and link confidences, weakest first (ordered fields).
SEVERITIES = ("info", "warn", "error")
CONFIDENCES = ("NONE", "HEURISTIC", "STRONG", "CERTAIN", "RECORDED")
_END_KINDS = (END_FILLED, END_OWNER, END_SYSTEM, END_EXPIRED, END_OPEN)
_PHASES = tuple(s.value for s in SessionState)

_REGISTRY: dict[str, dict[str, Field]] = {
    EVENTS: {
        f.name: f
        for f in (
            Field("topic", PREFIX, "Records whose topic starts with this, e.g. `order.` or `trade.executed`"),  # fmt: skip
            Field("symbol", ID, "Records of this symbol"),
            Field(
                "gateway",
                ID,
                "Records of this gateway: its actor, gateway id, or a trade's buyer or seller",  # fmt: skip
            ),
            Field("order", ID, "Records naming this order (its id in full)"),
            Field("time", TIME, "Receipt time, ISO-8601 (UTC without an offset) or epoch ns"),  # fmt: skip
            Field("run", INT, "The engine run, as `run` of a record"),
        )
    },
    FINDINGS: {
        f.name: f
        for f in (
            Field("lane", ENUM, "The finding's lane", tuple(LANES)),
            Field(
                "severity",
                ORDERED,
                "Severity; `severity>=warn` is warn and error",
                SEVERITIES,
            ),
            Field("code", ID, "The finding code, e.g. `ESEQ_GAP`"),
            Field(
                "origin",
                ENUM,
                "Where it was found: the replay, or a pm-sim-forensics report",
                ("replay", "forensics"),
            ),
            Field(
                "kind",
                ENUM,
                "The kind of episode it is on",
                EPISODE_KINDS,
            ),
            Field("symbol", ID, "The symbol of the episode it is on"),
            Field("gateway", ID, "The gateway of the episode it is on"),
        )
    },
    LIFELINES: {
        f.name: f
        for f in (
            Field("gateway", ID, "The order's gateway"),
            Field("side", ENUM, "The order's side", ("BUY", "SELL")),
            Field("type", ID, "The order type, as recorded, e.g. `LIMIT`"),
            Field(
                "end",
                ENUM,
                "How the order ended (`open`: still resting when its run's records end)",
                _END_KINDS,
            ),
            Field(
                "lifetime",
                DURATION,
                "From admission to its end; an order that never ended has none",
            ),
            Field(
                "phase",
                ENUM,
                "The market phase when it was admitted",
                _PHASES,
            ),
            Field("run", INT, "The engine run"),
        )
    },
    EPISODES: {
        f.name: f
        for f in (
            Field("kind", ENUM, "The episode kind (the replay's own)", EPISODE_KINDS),
            Field("outcome", ID, "Its outcome as the replay states it, e.g. `FILLED`"),
            Field("gateway", ID, "The gateway it belongs to (its actor)"),
            Field("symbol", ID, "Its symbol"),
            Field("id", ID, "Its anchor: an order, trade, quote, OCO, combo or command id, in full"),  # fmt: skip
            Field("chain", ID, "Its causal chain (`correlation_id`)"),
            Field("code", ID, "It carries this finding code, e.g. `TERMINAL_MISSING`"),
            Field("severity", ORDERED, "Its worst finding; `severity>=warn` is warn and error", SEVERITIES),  # fmt: skip
            Field(
                "confidence",
                ORDERED,
                "Its weakest link; `confidence<=HEURISTIC` has a heuristic or no link",
                CONFIDENCES,
            ),
            Field("run", INT, "The engine run"),
            Field("side", ENUM, "An order's side", ("BUY", "SELL")),
            Field("type", ID, "An order's type, as recorded, e.g. `LIMIT`"),
            Field("end", ENUM, "How an order ended", _END_KINDS),
            Field("lifetime", DURATION, "An order's admission to its end"),
            Field("phase", ENUM, "The market phase an order was admitted in", _PHASES),
        )
    },
}


def fields(target: str) -> Mapping[str, Field]:
    """The fields of one list route."""
    return _REGISTRY[target]


def parse(
    target: str, text: str | None, extra: Iterable[tuple[str, str, str]] = ()
) -> Filter:
    """*text* (and a route's own parameters, as ``(field, op, value)``) as one
    canonical filter; :class:`FilterError` when it does not parse."""
    text = text or ""
    if len(text) > MAX_TEXT:
        raise FilterError(f"A filter has at most {MAX_TEXT} characters")
    known = _REGISTRY[target]
    clauses = [_clause(known, token) for token in _tokens(text)]
    clauses += [_typed(known, field, op, [value], f"{field}{op}{value}") for field, op, value in extra]  # fmt: skip
    if len(clauses) > MAX_CLAUSES:
        raise FilterError(f"A filter has at most {MAX_CLAUSES} clauses")
    seen: set[str] = set()
    for c in clauses:
        if c.op == EQ:
            if c.field in seen:
                raise FilterError(
                    f"`{c.field}` is given twice: write one list, `{c.field}:a,b`",
                    c.text,
                )
            seen.add(c.field)
    return Filter(target, tuple(sorted(clauses, key=lambda c: (c.field, c.op, c.text))))


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


def _tokens(text: str) -> list[str]:
    """Split on spaces outside double quotes."""
    out: list[str] = []
    current: list[str] = []
    quoted = False
    for ch in text:
        if ch == '"':
            quoted = not quoted
        if ch.isspace() and not quoted:
            if current:
                out.append("".join(current))
                current = []
            continue
        current.append(ch)
    if quoted:
        raise FilterError("A quoted value is not closed", "".join(current))
    if current:
        out.append("".join(current))
    return out


def _clause(known: Mapping[str, Field], token: str) -> Clause:
    m = _CLAUSE.match(token)
    if m is None:
        name = re.split(r"[:<>=]", token, maxsplit=1)[0]
        if name and name.lower() != name:
            raise FilterError(f"Field names are lower case: `{name.lower()}`", token)
        raise FilterError(
            f"`{token}` is not a clause: write field:value, e.g. "
            f"`{next(iter(known))}:...`",
            token,
            sorted(known),
        )
    field, op, raw = m.groups()
    if not raw:
        raise FilterError(f"`{token}` has no value", token)
    if raw.startswith('"'):
        if len(raw) < 2 or not raw.endswith('"') or '"' in raw[1:-1]:
            raise FilterError("A quoted value is not closed", token)
        values = [raw[1:-1]]
    else:
        values = raw.split(",")
    return _typed(known, field, op, values, token)


def _typed(
    known: Mapping[str, Field], name: str, op: str, values: list[str], token: str
) -> Clause:
    field = known.get(name)
    if field is None:
        close = difflib.get_close_matches(name, list(known), n=3, cutoff=0.6)
        raise FilterError(
            f"No field `{name}` here; the fields are {', '.join(sorted(known))}",
            token,
            close or sorted(known),
            name,
        )
    if op not in field.ops:
        raise FilterError(f"`{name}` takes only `:`", token)
    if len(values) > MAX_VALUES:
        raise FilterError(f"A list has at most {MAX_VALUES} values", token)
    if op != EQ and len(values) > 1:
        raise FilterError(f"`{op}` compares with one value", token)
    if any(v == "" for v in values):
        raise FilterError(f"`{token}` has an empty value", token)
    return Clause(name, op, tuple(_value(field, v, token) for v in values), field.kind)


def _value(field: Field, raw: str, token: str) -> str | int:
    kind = field.kind
    if kind in (ID, PREFIX):
        return raw
    if kind in (ENUM, ORDERED):
        for v in field.values:
            if v.lower() == raw.lower():
                return v
        close = difflib.get_close_matches(raw, list(field.values), n=3, cutoff=0.6)
        raise FilterError(
            f"`{field.name}` is one of {', '.join(field.values)}",
            token,
            close or list(field.values),
            raw,
        )
    if kind == INT:
        if not raw.isdigit():
            raise FilterError(f"`{field.name}` is a whole number", token)
        return int(raw)
    if kind == DURATION:
        m = _DURATION.match(raw)
        if m is None or m.group(2) not in _UNITS:
            raise FilterError(
                f"`{field.name}` is a duration with a unit: "
                f"{', '.join(_UNITS)} (e.g. 500ms)",
                token,
            )
        number, unit = m.groups()
        whole, _, frac = number.partition(".")
        scale = _UNITS[unit]
        return int(whole) * scale + (int(frac) * scale // 10 ** len(frac) if frac else 0)  # fmt: skip
    return _time(field, raw, token)


def _time(field: Field, raw: str, token: str) -> int:
    if raw.isdigit():
        return int(raw)
    m = _TIME.match(raw)
    if m is None:
        raise FilterError(
            f"`{field.name}` is ISO-8601 (e.g. 2026-06-15T07:00:00Z) or epoch ns",
            token,
        )
    day, clock, frac, offset = m.groups()
    stamp = f"{day}T{clock or '00:00'}"
    try:
        moment = datetime.fromisoformat(stamp + (offset or "+00:00").replace("Z", "+00:00"))  # fmt: skip
    except ValueError as exc:
        raise FilterError(f"`{raw}` is not a time: {exc}", token) from None
    whole = int(moment.astimezone(timezone.utc).timestamp())
    return whole * 1_000_000_000 + (int(frac.ljust(9, "0")) if frac else 0)


# ---------------------------------------------------------------------------
# Rendering and testing
# ---------------------------------------------------------------------------


def _render(kind: str, value: str | int) -> str:
    if kind == DURATION:
        assert isinstance(value, int)
        for unit in ("h", "m", "s", "ms", "us"):
            if value and value % _UNITS[unit] == 0:
                return f"{value // _UNITS[unit]}{unit}"
        return f"{value}ns"
    if kind == TIME:
        assert isinstance(value, int)
        seconds, ns = divmod(value, 1_000_000_000)
        stamp = datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")  # fmt: skip
        frac = f".{ns:09d}".rstrip("0") if ns else ""
        return f"{stamp}{frac}Z"
    text = str(value)
    return f'"{text}"' if re.search(r"[\s,]", text) else text


def _holds(clause: Clause, value: Any) -> bool:
    if value is None:
        return False
    if clause.op == EQ:
        if clause.kind == PREFIX:
            return any(str(value).startswith(str(v)) for v in clause.values)
        return value in clause.values
    bound = clause.values[0]
    if clause.kind == ORDERED:
        order = _REGISTRY_ORDER[clause.field]
        if value not in order:
            return False
        value, bound = order.index(value), order.index(str(bound))
    return bool(
        {
            "<": value < bound,
            "<=": value <= bound,
            ">": value > bound,
            ">=": value >= bound,
        }[clause.op]
    )


#: The order of each ordered field's values, lowest first.
_REGISTRY_ORDER: dict[str, tuple[str, ...]] = {
    f.name: f.values
    for target in _REGISTRY.values()
    for f in target.values()
    if f.kind == ORDERED
}


__all__ = [
    "COMPARE",
    "DURATION",
    "ENUM",
    "EQ",
    "CONFIDENCES",
    "EPISODES",
    "EPISODE_KINDS",
    "EVENTS",
    "FINDINGS",
    "ID",
    "INT",
    "KINDS",
    "LIFELINES",
    "MAX_CLAUSES",
    "MAX_TEXT",
    "MAX_VALUES",
    "ORDERED",
    "PREFIX",
    "SEVERITIES",
    "TIME",
    "Clause",
    "Field",
    "Filter",
    "FilterError",
    "fields",
    "parse",
]
