"""The behavioural detector contract (design §4.3, AG26).

A detector is a keyed, windowed measurement tested against a baseline: for
each key (say a gateway) and each eligible window of the scan's scope, it
measures a value with its inputs and evidence, and tests it against the
same key's earlier eligible windows. The framework (:mod:`.scan`) makes the
windows, excludes those a recording gap touches, builds the baselines,
counts the comparisons and groups the qualifying windows; a detector only
declares itself, names its keys, measures and tests.

Nothing here is a verdict about intent: a qualifying window is a candidate
that merits examination.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from typing import Any, ClassVar, Literal

#: Result states (design §4.3). "No candidates" is valid only for
#: ``completed``; every other state has no candidate list at all.
NOT_RUN = "not_run"
RUNNING = "running"
COMPLETED = "completed"
INSUFFICIENT_DATA = "insufficient_data"
UNSUPPORTED = "unsupported"
FAILED = "failed"
STATES = (NOT_RUN, RUNNING, COMPLETED, INSUFFICIENT_DATA, UNSUPPORTED, FAILED)

#: The read models' clock: receipt time (the engine clock is not indexed).
CLOCKS = ("receipt",)
#: A window that a recording gap touches is left out, and listed.
GAP_POLICIES = ("exclude_window",)

Unit = Literal["ns", "count", "ratio"]


@dataclass(frozen=True)
class Parameter:
    """A number a profile must give. ``ns`` values travel as decimal
    strings (epoch-sized nanoseconds exceed a JavaScript number); ``count``
    is an integer; ``ratio`` any number."""

    name: str
    unit: Unit
    description: str
    minimum: float | None = None
    maximum: float | None = None


#: Every detector's framework parameters, before its own thresholds.
STANDARD = (
    Parameter("window_ns", "ns", "The length of each window", minimum=1_000_000),
    Parameter("min_samples", "count", "The fewest observations a window needs to be measured", minimum=1),  # fmt: skip
    Parameter("min_baseline", "count", "The fewest earlier windows a baseline needs", minimum=1),  # fmt: skip
    Parameter("group_gap_ns", "ns", "Qualifying windows of a key this close are one episode", minimum=0),  # fmt: skip
    Parameter("escalate_after", "count", "A key's groups in one scan before its groups are escalated (recurrence, design §4.3)", minimum=1),  # fmt: skip
)


@dataclass(frozen=True)
class Spec:
    """What a detector declares (design §4.3), all of it in every result."""

    id: str
    version: str
    #: The rule in plain language.
    rule: str
    #: Topics or topic prefixes it needs: without a record of each, the
    #: detector is ``unsupported`` on the snapshot.
    requires: tuple[str, ...]
    #: Session phases and order types it considers (empty: all).
    phases: tuple[str, ...]
    order_types: tuple[str, ...]
    #: Its exact formulas, as text.
    formulas: tuple[str, ...]
    #: Its own thresholds (the framework's STANDARD come first).
    parameters: tuple[Parameter, ...]
    #: What its baseline is drawn from.
    baseline: str
    clock: str = "receipt"
    gap_policy: str = "exclude_window"
    #: The measured inputs every candidate's evidence carries, by name.
    inputs: tuple[str, ...] = ()
    #: Counter-explanations to rule out before reading a candidate as the
    #: pattern (design §4.2's caveats), in every result.
    alternatives: tuple[str, ...] = ()
    #: Inputs drawn from operator-only records (stop prices and trigger
    #: links, iceberg refills): a participant-facing view must not show them.
    privileged: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for name in ("id", "version", "rule", "baseline"):
            if not getattr(self, name):
                raise ValueError(f"a detector declares its {name}")
        if not self.formulas:
            raise ValueError("a detector declares its formulas")
        if self.clock not in CLOCKS:
            raise ValueError(f"clock {self.clock!r}: the read models have {CLOCKS}")
        if self.gap_policy not in GAP_POLICIES:
            raise ValueError(f"gap_policy {self.gap_policy!r}: supported {GAP_POLICIES}")  # fmt: skip
        if not set(self.privileged) <= set(self.inputs):
            raise ValueError("a privileged input must be one of the declared inputs")
        taken = {p.name for p in STANDARD}
        for p in self.parameters:
            if p.name in taken:
                raise ValueError(f"parameter {p.name!r} is declared twice")
            taken.add(p.name)

    @property
    def all_parameters(self) -> tuple[Parameter, ...]:
        return STANDARD + self.parameters

    def declaration(self) -> dict[str, Any]:
        out = asdict(self)
        out["parameters"] = [asdict(p) for p in self.all_parameters]
        for name in (
            "requires",
            "phases",
            "order_types",
            "formulas",
            "inputs",
            "alternatives",
            "privileged",
        ):
            out[name] = list(out[name])
        return out


@dataclass(frozen=True)
class Measurement:
    """One key in one window: the value, how many observations it is over,
    its measured inputs and denominators, and the evidence (ids)."""

    value: float
    n: int
    inputs: Mapping[str, Any] = field(default_factory=dict)
    evidence: tuple[str, ...] = ()


@dataclass(frozen=True)
class Baseline:
    """A key's earlier eligible windows: their values, end times and the
    snapshots they come from (all strictly before the window tested)."""

    values: tuple[float, ...]
    ends: tuple[int, ...]
    sources: tuple[str, ...]


@dataclass(frozen=True)
class Verdict:
    qualifies: bool
    #: How far past the threshold (the detector's own measure), if any.
    strength: float | None
    explanation: str


@dataclass(frozen=True)
class ScanContext:
    """What a detector may read: the generation's view and the scope."""

    view: Any
    descriptor: Any
    symbol: str | None
    scope_start: int
    scope_end: int


class Detector(ABC):
    """A behavioural detector; see the module docstring."""

    spec: ClassVar[Spec]

    def unsupported(self, ctx: ScanContext, params: dict[str, Any]) -> tuple[str, str] | None:  # fmt: skip
        """(reason, detail) when the scan cannot run this detector for a
        reason other than missing records (an unmeasured clock offset)."""
        return None

    def missing(self, ctx: ScanContext, absent: list[str]) -> list[str]:
        """The required records the scan lacks (*absent*: the declared ones
        with no record in the scope). A detector whose required record only
        exists when its subject happened (a stop's trigger link) narrows it."""
        return absent

    @abstractmethod
    def keys(self, ctx: ScanContext, params: dict[str, Any]) -> list[str]:
        """The keys measured, in a stable order (a detector that finds its
        episodes over the whole scope does it here, with *params*)."""

    @abstractmethod
    def measure(self, ctx: ScanContext, key: str, start: int, end: int) -> Measurement:
        """*key* in the window [*start*, *end*) (receipt ns)."""

    @abstractmethod
    def test(self, m: Measurement, baseline: Baseline, params: dict[str, Any]) -> Verdict:  # fmt: skip
        """Whether *m* qualifies against *baseline* under *params*."""
