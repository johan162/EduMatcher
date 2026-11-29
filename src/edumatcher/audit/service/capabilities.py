"""What a snapshot's evidence can support, and why not when it cannot.

The Audit GUI asks this per snapshot, not per software release: one old
archive may support stories but not recorded causality or re-run (design
§6). A capability that is unavailable carries a stable :class:`Reason` code
and a sentence naming the evidence behind it, so a view can say exactly why
it is empty instead of showing an empty success (design §8.1).

Reason codes (stable; new codes may be added, none is renamed):

``NO_EVENTS``
    The snapshot holds no audit record.
``NO_ENVELOPES``
    No record carries a causal envelope (``msg=``): a trail recorded before
    envelopes existed. Stories are told from timing alone.
``NO_TICK_SCALE``
    A symbol's records carry no ``tick_decimals``, or no record names a
    priced symbol: prices cannot be shown in money.
``NO_BOOK_OBSERVATIONS``
    No ``book.*`` or ``depth.*`` record: no depth heatmap or quoted spread.
``NO_ENGINE_START``
    The trail does not begin with ``system.startup``, so the engine's
    starting state and configuration are unknown.
``NO_RECORDED_CONFIG``
    A run's ``system.startup`` carries no configuration (the engine ran on a
    YAML file).
``NO_SEQUENCE``
    Records carry no engine sequence section (``seq=``/``eseq=``): the
    re-run reads none of them, and a lost message cannot be seen.
``SEQUENCE_GAP``
    The engine-wide sequence (``eseq``) jumps or goes back within a run:
    the trail is not the engine's whole output.
``RECORDER_RESTART``
    ``pm-audit`` restarted while the engine published: what it published
    meanwhile is not in the trail.
``RERUN_UNAVAILABLE``
    Needs an engine re-run, which is itself unavailable.
``NOT_ATTACHED``
    An optional source (simulator context, ``pm-sim-forensics`` report) is
    not attached to this snapshot.
``REPORT_UNREADABLE``
    The attached ``pm-sim-forensics`` ``findings.json`` is not a report this
    version can read (not JSON, or without its checks and inputs).
``DIFFERENT_INPUTS``
    The attached ``pm-sim-forensics`` report read other audit files (or
    other bytes of them) than the snapshot pins: it is about another trail.
``CLOCK_OFFSET_UNKNOWN``
    The analysis places simulator context on the engine's clock, and the
    offset between the two clocks is not measured.
``NO_PRESET_MAPPING``
    No gateway -> ai_trader preset mapping is recorded for the session, so no
    preset label is shown (decision D5).
``NOT_IN_RELEASE``
    The analysis belongs to a later release.
``NO_SCAN``
    No ``scan`` job has succeeded for this snapshot, so there are no
    behavioural candidates to show: never "none found".
``NO_COMPLETED_DETECTOR``
    The latest scan ran, but none of its detectors completed (each was
    unsupported, had insufficient data or failed): nothing was tested, so
    there is no count, never zero.
``UNKNOWN_SNAPSHOT``
    No snapshot has this id (or the id is malformed).
``SOURCE_MISSING``
    A file the snapshot pinned, or the collection directory, is gone.
``SOURCE_CHANGED``
    A retained file no longer has the size and hash the snapshot pinned.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Capability(str, Enum):
    """An analysis the GUI may offer for a snapshot."""

    STORIES = "stories"
    CAUSALITY = "causality"
    PRICES = "prices"
    BOOK = "book"
    RERUN = "rerun"
    QUEUE = "queue"
    SIM_CONTEXT = "sim_context"
    FORENSICS = "forensics"


class Reason(str, Enum):
    """Why a capability or a snapshot is unavailable (see the module doc)."""

    NO_EVENTS = "NO_EVENTS"
    NO_ENVELOPES = "NO_ENVELOPES"
    NO_TICK_SCALE = "NO_TICK_SCALE"
    NO_BOOK_OBSERVATIONS = "NO_BOOK_OBSERVATIONS"
    NO_ENGINE_START = "NO_ENGINE_START"
    NO_RECORDED_CONFIG = "NO_RECORDED_CONFIG"
    NO_SEQUENCE = "NO_SEQUENCE"
    SEQUENCE_GAP = "SEQUENCE_GAP"
    RECORDER_RESTART = "RECORDER_RESTART"
    RERUN_UNAVAILABLE = "RERUN_UNAVAILABLE"
    NOT_ATTACHED = "NOT_ATTACHED"
    REPORT_UNREADABLE = "REPORT_UNREADABLE"
    DIFFERENT_INPUTS = "DIFFERENT_INPUTS"
    CLOCK_OFFSET_UNKNOWN = "CLOCK_OFFSET_UNKNOWN"
    NO_PRESET_MAPPING = "NO_PRESET_MAPPING"
    NOT_IN_RELEASE = "NOT_IN_RELEASE"
    NO_SCAN = "NO_SCAN"
    NO_COMPLETED_DETECTOR = "NO_COMPLETED_DETECTOR"
    UNKNOWN_SNAPSHOT = "UNKNOWN_SNAPSHOT"
    SOURCE_MISSING = "SOURCE_MISSING"
    SOURCE_CHANGED = "SOURCE_CHANGED"


@dataclass(frozen=True)
class CapabilityState:
    """``reason`` is None exactly when the capability is available."""

    available: bool
    reason: Reason | None = None
    detail: str = ""


AVAILABLE = CapabilityState(True)


def unavailable(reason: Reason, detail: str) -> CapabilityState:
    return CapabilityState(False, reason, detail)


@dataclass(frozen=True)
class Evidence:
    """What one pass over a snapshot's records found, as capabilities need it."""

    entries: int
    with_envelope: int
    book_observations: int
    #: Symbols named by priced records, and those that never said their scale.
    priced_symbols: frozenset[str]
    unscaled_symbols: frozenset[str]
    #: Why the trail cannot be re-run (the earliest missing prerequisite,
    #: :mod:`edumatcher.audit.service.coverage`); None when it can.
    rerun_blocker: tuple[Reason, str] | None
    #: The attached pm-sim-forensics report's state; None when none is.
    forensics: CapabilityState | None = None
    #: Whether the simulator's history was pinned beside the trail (AG16).
    sim_context: bool = False


def evaluate(ev: Evidence) -> dict[Capability, CapabilityState]:
    """Every capability's state for evidence *ev*."""
    if ev.entries == 0:
        none = unavailable(Reason.NO_EVENTS, "the snapshot holds no audit record")
        states = dict.fromkeys(Capability, none)
    else:
        states = {
            Capability.STORIES: AVAILABLE,
            Capability.CAUSALITY: _causality(ev),
            Capability.PRICES: _prices(ev),
            Capability.BOOK: _book(ev),
            Capability.RERUN: _rerun(ev),
        }
        states[Capability.QUEUE] = (
            AVAILABLE
            if states[Capability.RERUN].available
            else unavailable(
                Reason.RERUN_UNAVAILABLE,
                "an exact queue needs an engine re-run: "
                + states[Capability.RERUN].detail,
            )
        )
    states[Capability.SIM_CONTEXT] = (
        AVAILABLE
        if ev.sim_context
        else unavailable(
            Reason.NOT_ATTACHED, "no simulator context database (market_sim_news.db) beside the trail"  # fmt: skip
        )
    )
    states[Capability.FORENSICS] = ev.forensics or unavailable(
        Reason.NOT_ATTACHED, "no pm-sim-forensics report is attached"
    )
    return states


def _causality(ev: Evidence) -> CapabilityState:
    if ev.with_envelope:
        return AVAILABLE
    return unavailable(
        Reason.NO_ENVELOPES,
        f"none of the {ev.entries} records carries a causal envelope",
    )


def _prices(ev: Evidence) -> CapabilityState:
    if not ev.priced_symbols:
        return unavailable(Reason.NO_TICK_SCALE, "no record names a priced symbol")
    if ev.unscaled_symbols:
        names = ", ".join(sorted(ev.unscaled_symbols))
        return unavailable(Reason.NO_TICK_SCALE, f"no tick_decimals recorded for {names}")  # fmt: skip
    return AVAILABLE


def _book(ev: Evidence) -> CapabilityState:
    if ev.book_observations:
        return AVAILABLE
    return unavailable(
        Reason.NO_BOOK_OBSERVATIONS, "no book.* or depth.* record was retained"
    )


def _rerun(ev: Evidence) -> CapabilityState:
    if ev.rerun_blocker is None:
        return AVAILABLE
    return unavailable(*ev.rerun_blocker)
