"""Coverage and re-run eligibility, found while a snapshot is pinned
(workplan AG11, design §9.7).

One pass over the pinned records (:class:`CoverageTally`, fed by the
snapshot's describing pass) gives:

* the **gap map**: each jump of the engine-wide sequence (``eseq``) within
  a run, with the records either side, and its **scope**: the topics it
  lost, when every lost message is accounted for by a later message on its
  topic whose per-topic ``seq`` jumped across that gap and no other. When
  any lost message is unaccounted for (a topic never spoke again) the
  scope is unknown (``topics: None``) and the gap affects every conclusion
  that depends on completeness (:data:`DEPENDENT`); a known scope never
  spares a re-run or an exact queue;
* **re-run eligibility**: :data:`PREREQUISITES`, each ``met``, ``missing``
  or ``unknown``, judged by ``pm-audit-replay rerun``'s own rules
  (:mod:`edumatcher.audit.replay.rerun`), and the earliest missing one in
  the trail. An exact queue needs the re-run.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from edumatcher.audit.query import AuditEntry
from edumatcher.audit.rawlines import STARTUP
from edumatcher.audit.service.capabilities import Capability, Reason
from edumatcher.audit.writer import RECORDER_START_PREFIX
from edumatcher.models.generated.book import PREFIX_BOOK_SNAPSHOT, PREFIX_DEPTH

#: What a lost message may undermine: everything that needs the whole trail.
DEPENDENT: tuple[Capability, ...] = (
    Capability.STORIES,
    Capability.CAUSALITY,
    Capability.BOOK,
    Capability.RERUN,
    Capability.QUEUE,
    Capability.FORENSICS,
)

#: The re-run's prerequisites, in the order it checks them, with the reason
#: its capability gives when one is missing.
PREREQUISITES: tuple[tuple[str, str, Reason], ...] = (
    ("sequenced", "Every record carries the engine's sequence section (the re-run reads no other)", Reason.NO_SEQUENCE),  # fmt: skip
    ("engine_start", "The trail begins at an engine start", Reason.NO_ENGINE_START),
    ("run_config", "Every run's system.startup carries its configuration", Reason.NO_RECORDED_CONFIG),  # fmt: skip
    ("whole_sequence", "The engine-wide sequence never jumps within a run", Reason.SEQUENCE_GAP),  # fmt: skip
    ("recorder_continuous", "pm-audit never restarted while the engine published", Reason.RECORDER_RESTART),  # fmt: skip
)
MET, MISSING, UNKNOWN = "met", "missing", "unknown"


@dataclass(frozen=True)
class GapInfo:
    """One break of the engine-wide sequence within a run."""

    #: ``gap`` (values skipped) or ``discontinuity`` (repeated or decreasing).
    kind: str
    run: int
    after_eseq: int
    next_eseq: int
    #: Messages lost (0 for a discontinuity).
    missing: int
    #: Receipt time of the records either side.
    before_ts: str
    after_ts: str
    #: Where the record after the break was read.
    file: str
    line: int
    #: Lost messages per topic; None when the scope is unknown.
    topics: dict[str, int] | None
    #: The capabilities whose conclusions it may undermine.
    affects: tuple[str, ...]


@dataclass(frozen=True)
class Prerequisite:
    id: str
    label: str
    #: ``met``, ``missing`` or ``unknown`` (the records cannot show it).
    state: str
    detail: str = ""
    #: Where it first fails (receipt time, file, line).
    at: str | None = None
    file: str | None = None
    line: int | None = None


@dataclass(frozen=True)
class Eligibility:
    eligible: bool
    #: The prerequisite not met that fails first in the trail (a missing one
    #: before one the records cannot show).
    earliest_missing: str | None
    prerequisites: tuple[Prerequisite, ...]

    def blocker(self) -> tuple[Reason, str] | None:
        """The reason and detail a capability gives for the earliest missing
        prerequisite (the queue's is the re-run's)."""
        if self.earliest_missing is None:
            return None
        p = next(p for p in self.prerequisites if p.id == self.earliest_missing)
        if p.state == UNKNOWN:
            return Reason.NO_SEQUENCE, p.detail
        reasons = {pid: reason for pid, _, reason in PREREQUISITES}
        return reasons.get(p.id, Reason.RERUN_UNAVAILABLE), p.detail


@dataclass
class _Gap:
    info: dict[str, object]
    lost: dict[str, int] = field(default_factory=dict)
    ambiguous: bool = False


def _where(e: AuditEntry) -> tuple[str, str | None, int]:
    return e.timestamp, e.file, e.line_no


class CoverageTally:
    """Fed every pinned record in order (with its run), then asked for the
    gap map and the eligibilities."""

    def __init__(self) -> None:
        self.records = 0
        self.unsequenced = 0
        self._first: AuditEntry | None = None
        self._first_unsequenced: tuple[str, str | None, int] | None = None
        self._eseq: int | None = None
        self._last_ts = ""
        self._previous: str | None = None
        self._topic_seq: dict[str, tuple[int, int]] = {}
        self._gaps: list[_Gap] = []
        self._sequence: tuple[str, tuple[str, str | None, int]] | None = None
        self._recorder: tuple[str, tuple[str, str | None, int]] | None = None
        self._config: tuple[str, tuple[str, str | None, int]] | None = None
        self._eseq_seen = False

    def add(self, e: AuditEntry, run: int) -> None:
        self.records += 1
        if self._first is None:
            self._first = e
        if e.seq is None and e.eseq is None and e.msg_id is None:
            self.unsequenced += 1
            if self._first_unsequenced is None:
                self._first_unsequenced = _where(e)
        restarted = any(m.startswith(RECORDER_START_PREFIX) for m in e.marks)
        # rerun.inputs: a recorder start is harmless before the first line,
        # before an engine start, or where the sequence simply continues.
        if (
            restarted
            and self._recorder is None
            and self._previous is not None
            and e.topic != STARTUP
            and not (self._eseq is not None and e.eseq == self._eseq + 1)
        ):
            self._recorder = (
                f"pm-audit restarted while the engine ran (before {e.topic} at "
                f"{e.timestamp}): what the engine published meanwhile is not in "
                "the trail",
                _where(e),
            )
        if e.topic == STARTUP:
            self._eseq = None
            self._topic_seq.clear()
            if not e.payload.get("config") and self._config is None:
                seq = e.payload.get("run_seq")
                self._config = (
                    f"the system.startup of run {seq if seq is not None else '?'} "
                    f"(at {e.timestamp}) carries no config: the engine ran on a "
                    "YAML file",
                    _where(e),
                )
        if e.eseq is not None:
            self._eseq_seen = True
            if self._eseq is not None and e.eseq != self._eseq + 1:
                self._break(e, run)
            self._eseq = e.eseq
            if e.seq is not None:
                self._topic(e)
        self._previous = e.topic
        self._last_ts = e.timestamp

    def _break(self, e: AuditEntry, run: int) -> None:
        assert self._eseq is not None and e.eseq is not None
        jumped = e.eseq > self._eseq + 1
        self._gaps.append(
            _Gap(
                {
                    "kind": "gap" if jumped else "discontinuity",
                    "run": run,
                    "after_eseq": self._eseq,
                    "next_eseq": e.eseq,
                    "missing": e.eseq - self._eseq - 1 if jumped else 0,
                    "before_ts": self._last_ts,
                    "after_ts": e.timestamp,
                    "file": e.file or "",
                    "line": e.line_no,
                }
            )
        )
        if self._sequence is None:
            what = "jumps" if jumped else "goes back"
            self._sequence = (
                f"the engine-wide sequence {what} from {self._eseq} to {e.eseq} "
                f"before {e.topic} at {e.timestamp}: the trail is not the "
                "engine's whole output",
                _where(e),
            )

    def _topic(self, e: AuditEntry) -> None:
        """Account a per-topic ``seq`` jump to the one gap it spans."""
        assert e.seq is not None and e.eseq is not None
        before = self._topic_seq.get(e.topic)
        self._topic_seq[e.topic] = (e.seq, e.eseq)
        if before is None or e.seq <= before[0] + 1:
            return
        lost = e.seq - before[0] - 1
        spanned = [
            g
            for g in self._gaps
            if g.info["kind"] == "gap"
            and before[1] <= int(str(g.info["after_eseq"]))
            and int(str(g.info["next_eseq"])) <= e.eseq
        ]
        if len(spanned) == 1:
            spanned[0].lost[e.topic] = spanned[0].lost.get(e.topic, 0) + lost
        for g in spanned if len(spanned) > 1 else ():
            g.ambiguous = True

    # -- results --------------------------------------------------------

    def gaps(self) -> tuple[GapInfo, ...]:
        out = []
        for g in self._gaps:
            info = g.info
            known = (
                info["kind"] == "gap"
                and not g.ambiguous
                and sum(g.lost.values()) == info["missing"]
            )
            topics = dict(sorted(g.lost.items())) if known else None
            if topics is None:
                affects = DEPENDENT
            else:
                book = any(t.startswith((PREFIX_BOOK_SNAPSHOT, PREFIX_DEPTH)) for t in topics)  # fmt: skip
                affects = tuple(
                    c for c in DEPENDENT if c is not Capability.BOOK or book
                )
            out.append(
                GapInfo(
                    kind=str(info["kind"]),
                    run=int(str(info["run"])),
                    after_eseq=int(str(info["after_eseq"])),
                    next_eseq=int(str(info["next_eseq"])),
                    missing=int(str(info["missing"])),
                    before_ts=str(info["before_ts"]),
                    after_ts=str(info["after_ts"]),
                    file=str(info["file"]),
                    line=int(str(info["line"])),
                    topics=topics,
                    affects=tuple(sorted(c.value for c in affects)),
                )
            )
        return tuple(out)

    def rerun(self) -> Eligibility:
        first = self._first
        states: dict[str, Prerequisite] = {}

        def put(pid: str, state: str, detail: str = "", where: tuple[str, str | None, int] | None = None) -> None:  # fmt: skip
            label = next(label for i, label, _ in PREREQUISITES if i == pid)
            at, file, line = where if where else (None, None, None)
            states[pid] = Prerequisite(pid, label, state, detail, at, file, line)

        if first is None:
            for pid, _, _ in PREREQUISITES:
                put(pid, MISSING, "the snapshot holds no audit record")
        else:
            if self.unsequenced:
                put("sequenced", MISSING, f"{self.unsequenced} of {self.records} records carry no sequence section: the re-run reads none of them", self._first_unsequenced)  # fmt: skip
            else:
                put("sequenced", MET)
            if first.topic != STARTUP:
                put("engine_start", MISSING, f"the trail begins with {first.topic}, not the engine's {STARTUP}: its input is incomplete", _where(first))  # fmt: skip
            else:
                put("engine_start", MET)
            if self._config is not None:
                put("run_config", MISSING, *self._config)
            else:
                put("run_config", MET)
            if not self._eseq_seen:
                put("whole_sequence", UNKNOWN, "no record carries an engine-wide sequence: a jump cannot be seen")  # fmt: skip
                put("recorder_continuous", UNKNOWN, "no record carries an engine-wide sequence: a recorder restart's loss cannot be seen")  # fmt: skip
            else:
                if self._sequence is not None:
                    put("whole_sequence", MISSING, *self._sequence)
                else:
                    put("whole_sequence", MET)
                if self._recorder is not None:
                    put("recorder_continuous", MISSING, *self._recorder)
                else:
                    put("recorder_continuous", MET)
        prerequisites = tuple(states[pid] for pid, _, _ in PREREQUISITES)
        missing = [p for p in prerequisites if p.state == MISSING]
        unknown = [p for p in prerequisites if p.state == UNKNOWN]
        # The first to fail in the trail (min is stable: ties, one line, go in
        # checking order); only then one the records cannot show.
        earliest = min(missing, key=lambda p: p.at or "") if missing else None
        if earliest is None and unknown:
            earliest = unknown[0]
        return Eligibility(
            eligible=earliest is None,
            earliest_missing=earliest.id if earliest else None,
            prerequisites=prerequisites,
        )


def queue_of(rerun: Eligibility) -> Eligibility:
    """An exact queue is computed by a re-run: it needs one."""
    if rerun.eligible:
        p = Prerequisite("rerun", "A re-run of the trail", MET)
    else:
        why = next(q for q in rerun.prerequisites if q.id == rerun.earliest_missing)
        p = Prerequisite("rerun", "A re-run of the trail", MISSING, why.detail, why.at, why.file, why.line)  # fmt: skip
    return Eligibility(rerun.eligible, None if rerun.eligible else "rerun", (p,))


__all__ = [
    "DEPENDENT",
    "MET",
    "MISSING",
    "PREREQUISITES",
    "UNKNOWN",
    "CoverageTally",
    "Eligibility",
    "GapInfo",
    "Prerequisite",
    "queue_of",
]
