"""What each finding claims, and what it does not (workplan AG13, design
§9.6 evidence card, §4.1 lanes).

A card is the same for a code wherever it is shown, and reused by R2's
detector candidates. For every replay finding code (and an imported
``pm-sim-forensics`` check) it gives:

* ``claim``: what the finding states, in plain language;
* ``not_established``: what it does not show, so a reader does not take it
  for more;
* ``counter_explanations``: the strongest other explanations to rule out
  first, especially window edges, lost records, clocks and system-driven
  cancellations.

The wording follows the replay's own definitions
(:mod:`edumatcher.audit.replay.anomalies`). Every code with a lane has a
card; the tests fail when one is added without it.
"""

from __future__ import annotations

from dataclasses import dataclass

from edumatcher.audit.replay import anomalies as a
from edumatcher.audit.service.findings import (
    CONSISTENCY,
    EVIDENCE,
    OPERATIONS,
    lane_of,
)

#: The code an imported pm-sim-forensics check is listed under (AG4).
SIM_FORENSICS = "SIM_FORENSICS"


@dataclass(frozen=True)
class Card:
    claim: str
    not_established: str
    counter_explanations: tuple[str, ...]


_WINDOW_EDGE = (
    "The snapshot or window ends (or begins) mid-lifecycle: what would have "
    "completed it is outside the recorded window, not missing from the engine"
)
_LOSS = (
    "A record was lost by the recorder: check the gap map on Integrity & "
    "Coverage before reading this as the engine's behaviour"
)
_SYSTEM_CANCEL = (
    "A system-driven cancellation (a halt, a quote replacement, self-match "
    "prevention, expiry at the close) rather than the participant's own"
)
_CLOCKS = (
    "The engine, client and receipt clocks are not one clock: a stamp "
    "differing between them is not by itself a delay or a misordering"
)

#: Per lane: what a finding of that lane never establishes, and the first
#: explanations to rule out.
_LANE_DEFAULTS: dict[str, tuple[str, tuple[str, ...]]] = {
    EVIDENCE: (
        "That the exchange misbehaved: it says the trail is incomplete or "
        "unreadable here, so conclusions drawn across this point may be "
        "unsupported.",
        (
            "The recorder (pm-audit) was down or restarted, or retention removed records",
            "The trail predates a format feature (envelopes, sequences, scales)",
        ),
    ),
    CONSISTENCY: (
        "That the engine has a defect, or that a participant acted wrongly: "
        "recorded facts disagree with a checked invariant, subject to what "
        "the snapshot covers and the check's assumptions.",
        (
            _LOSS,
            _WINDOW_EDGE,
            "A rule of the check that the engine's documented behaviour "
            "deliberately departs from (read the check's definition)",
        ),
    ),
    OPERATIONS: (
        "Intent, fault or harm: it says a participant, the configuration or "
        "the infrastructure did something worth knowing.",
        (
            "A scheduled or instructed action (an operator halt, a session "
            "transition, a deliberate restart)",
            _CLOCKS,
        ),
    ),
}

#: Per code: its claim, and where it differs from its lane, what it does not
#: establish and its counter-explanations.
_CARDS: dict[str, tuple[str, str | None, tuple[str, ...] | None]] = {
    # -- Evidence ------------------------------------------------------------
    a.UNKNOWN_TOPIC: ("A record's topic is not in the message registry this tool knows.", None, ("The engine is newer than this tool: the topic exists, the vocabulary has not caught up",)),  # fmt: skip
    a.TICK_SCALE_UNKNOWN: ("A price has no tick scale for its symbol anywhere in the window, so it is shown in raw ticks, not money.", None, ("The records that state the scale are outside the window",)),  # fmt: skip
    a.UNKNOWN_ENUM: ("A field holds a value this tool's vocabulary has no gloss for; it is shown verbatim.", None, ("The engine is newer than this tool",)),  # fmt: skip
    a.SEQ_GAP: ("A topic's own sequence skips: messages of that topic are missing from the trail.", None, None),  # fmt: skip
    a.ESEQ_GAP: ("The engine's socket-wide sequence skips: messages are missing across the whole stream, of topics that may be unknown.", "Which conclusions are wrong, or that anything else is: only that something the engine published was not recorded here.", ("pm-audit was down or slow while the engine published", "The engine restarted without a startup the trail shows")),  # fmt: skip
    a.ESEQ_DISCONTINUITY: ("The engine-wide sequence repeats or goes back without an engine start.", None, ("Two trails were concatenated, or records were replayed into the audit",)),  # fmt: skip
    a.LATE_ARRIVAL: ("A record arrived after its reorder window closed and was placed after records it preceded.", "That it happened later: only that it was received later than the window allows.", (_CLOCKS, "The recorder was briefly slow")),  # fmt: skip
    a.RECORDER_RESTART: ("pm-audit was started (or restarted) before this line; nothing was recorded while it was down.", "That anything was lost: a sequence gap beside it says how much, if the engine kept publishing.", ("A planned recorder restart while the engine was idle",)),  # fmt: skip
    a.CONFIG_NOT_RECORDED: ("An engine start carries no compiled configuration: the trail does not hold what the run was configured with.", "Any misconfiguration: only that the configuration cannot be read from the trail (so the run cannot be re-run from it).", ("The engine ran from a YAML file rather than a deployed artifact",)),  # fmt: skip
    a.ENVELOPE_MISSING: ("An engine message carries no causal envelope, so its causes are inferred, not recorded.", None, ("An archived line from before envelopes existed",)),  # fmt: skip
    a.CAUSE_NOT_FOUND: ("A message names a cause that is nowhere in the window.", None, (_WINDOW_EDGE, _LOSS)),  # fmt: skip
    a.ORPHAN_EVENT: ("A record the reconstruction could not attach to any entity.", "That it is wrong: only that the tool could not explain it.", ("A message kind the replay does not model", _WINDOW_EDGE)),  # fmt: skip
    a.PARSE_FAILURE: ("Lines between two records did not match the audit format and were not read.", None, ("A torn write or a line from another writer",)),  # fmt: skip
    a.DROP_COPY_SEQ_GAP: ("The drop-copy feed's own counter skips or repeats.", None, (_LOSS, _WINDOW_EDGE)),  # fmt: skip
    a.ARRIVAL_SEQ_GAP: ("The engine's arrival sequence skips within a run.", "Any loss: a gap is expected whenever the window omits another gateway's orders.", (_WINDOW_EDGE,)),  # fmt: skip
    a.TRADE_COUNTER_GAP: ("The per-run trade counter skips: trades are missing from the trade stream.", None, None),  # fmt: skip
    a.RESUME_WITHOUT_HALT: ("A resume names a symbol with no halt on record.", None, (_WINDOW_EDGE, _LOSS)),  # fmt: skip
    # -- Consistency ---------------------------------------------------------
    a.ILLEGAL_STATUS_TRANSITION: ("An order's status changed outside its permitted lifecycle.", None, None),  # fmt: skip
    a.FILL_AFTER_TERMINAL: ("A fill arrived for an order the trail had already ended.", None, None),  # fmt: skip
    a.ACK_DUPLICATE: ("One order id was acknowledged twice.", None, ("An order id reused across an engine restart (read the runs)",)),  # fmt: skip
    a.QTY_MISMATCH: ("The order's fills do not add up to its quantity less its remaining quantity.", None, None),  # fmt: skip
    a.REMAINING_NOT_MONOTONIC: ("An order's remaining quantity rose across its fills.", None, ("An amendment that increased the quantity between fills",)),  # fmt: skip
    a.CHAIN_BROKEN: ("An effect's chain id differs from its cause's: the causal chain was built by hand somewhere.", "That the effect is wrong: only that its recorded chain is.", None),  # fmt: skip
    a.MSG_ID_DUPLICATE: ("Two messages carry the same message id.", None, ("Records replayed into the audit",)),  # fmt: skip
    a.EFFECT_COUNT_MISMATCH: ("An acknowledgement's list of affected entities differs from what was observed.", None, None),  # fmt: skip
    a.ACK_WITHOUT_COMMAND: ("An acknowledgement names a command that is nowhere in the window.", None, None),  # fmt: skip
    a.ACK_MISSING: ("An order was submitted, and its episode ended without an acknowledgement.", "That the engine ignored it: the acknowledgement may be outside the window.", (_WINDOW_EDGE, _LOSS)),  # fmt: skip
    a.FILL_BEFORE_ACK: ("A fill is ordered before its order's acknowledgement.", None, (_CLOCKS,)),  # fmt: skip
    a.TERMINAL_MISSING: ("An order is still open when the window ends.", "Any fault: an order resting at the end of the records is normal (a GTC order, or the window ending first).", (_WINDOW_EDGE, "A good-till-cancelled order that legitimately outlives the session")),  # fmt: skip
    a.CANCEL_UNSOLICITED: ("An order was cancelled with no cancel command from its owner.", "That the cancellation was improper: the engine cancels orders itself for documented reasons.", (_SYSTEM_CANCEL, _WINDOW_EDGE)),  # fmt: skip
    a.CANCEL_UNMATCHED: ("A cancel command matched no order the trail knows.", None, (_WINDOW_EDGE,)),  # fmt: skip
    a.TRADE_LEG_MISSING: ("A trade has fewer fill legs than its two sides.", None, None),  # fmt: skip
    a.FILL_WITHOUT_TRADE: ("A fill names a trade that is nowhere in the window.", None, None),  # fmt: skip
    a.LEG_QTY_DISAGREE: ("A trade's two fill legs report different quantities.", None, None),  # fmt: skip
    a.LEG_PRICE_DISAGREE: ("A trade's two fill legs report different prices.", None, None),  # fmt: skip
    a.PRICE_THROUGH_LIMIT: ("A fill price is worse than the order's limit.", None, ("An amended limit the window cut before the fill",)),  # fmt: skip
    a.PRICE_OUTSIDE_CORRIDOR: ("A trade printed outside the symbol's price corridor.", None, ("A corridor reset (a new session, a re-open) the window does not show",)),  # fmt: skip
    a.PRINT_QTY_DISAGREE: ("A fill leg's quantity differs from the trade print it names.", None, None),  # fmt: skip
    a.PRINT_PRICE_DISAGREE: ("A fill leg's price differs from the trade print it names.", None, None),  # fmt: skip
    a.TRADE_LEG_UNKNOWN: ("A fill names a trade whose buy and sell orders are other orders.", None, None),  # fmt: skip
    a.FILL_STATUS_DISAGREE: ("A fill's status and remaining quantity contradict each other.", None, None),  # fmt: skip
    a.LIQUIDITY_FLAG_DISAGREE: ("A fill's maker/taker flag contradicts its trade's aggressor side.", None, ("An auction print, where both sides are AUCTION",)),  # fmt: skip
    a.DROP_COPY_DISAGREE: ("A drop copy differs from the fill it shadows (quantity, price or symbol): a reconciliation break.", None, None),  # fmt: skip
    a.DROP_COPY_MISSING: ("A trade did not produce its two drop copies.", "A reconciliation failure: a drop copy may be outside the window.", (_WINDOW_EDGE, _LOSS)),  # fmt: skip
    a.ARRIVAL_SEQ_REUSED: ("Two orders claim one arrival position in the same run.", None, ("An engine restart the trail does not show as one",)),  # fmt: skip
    # -- Operations ----------------------------------------------------------
    a.RUN_SEQ_CHANGE: ("The engine restarted mid-window: sequences and trade counters start again.", "Any loss or fault: only that nothing may be compared across the boundary.", ("A deliberate restart",)),  # fmt: skip
    a.CLOCK_SKEW: ("The engine and receipt clocks disagree by more than the warning threshold.", "That anything was delayed: anything timed across the two clocks is untrustworthy.", (_CLOCKS,)),  # fmt: skip
    a.CLIENT_CLOCK_ABSURD: ("A client's stated submission time is more than an hour from receipt.", "Any effect on priority: the engine orders by arrival, never by the client's clock.", (_CLOCKS,)),  # fmt: skip
    a.COMMAND_UNACKED: ("A risk or admin command's episode ended with no acknowledgement.", None, (_WINDOW_EDGE, _LOSS)),  # fmt: skip
    a.HALT_UNRESUMED: ("A halt is still in force when its episode ended.", None, (_WINDOW_EDGE, "A halt that lasted to the close by design")),  # fmt: skip
    # -- Imported --------------------------------------------------------------
    SIM_FORENSICS: ("A pm-sim-forensics check did not pass on this snapshot's audit files: it failed, broke, or had no data.", "What caused it: a check states an invariant across stores; a SKIPPED or ERROR check says nothing about the invariant.", ("The check's inputs (stores, trade cut) differ from what the reviewer assumes; read its scope", "The check itself broke (ERROR) or its data was absent (SKIPPED)")),  # fmt: skip
}


def card(code: str) -> Card:
    """The card of finding *code*; an unknown code (a newer replay) gets the
    evidence lane's, saying the tool cannot interpret it."""
    lane = CONSISTENCY if code == SIM_FORENSICS else lane_of(code)
    not_established, counters = _LANE_DEFAULTS[lane]
    entry = _CARDS.get(code)
    if entry is None:
        return Card(
            f"{code}: a finding this version cannot describe (a newer replay).",
            not_established,
            (
                "This version of the GUI does not know the code; read its detail and source",
            ),
        )
    claim, own_limit, own_counters = entry
    return Card(claim, own_limit or not_established, own_counters or counters)


def gap_counter(gaps: int) -> str:
    """The counter-explanation a snapshot with engine-wide gaps adds to a
    consistency finding: an absent message in a proven gap is not a defect."""
    return (
        f"The snapshot has {gaps} engine-wide sequence gap{'s' if gaps != 1 else ''}: "
        "a message this finding misses may be inside one (Integrity & Coverage)"
    )


__all__ = ["SIM_FORENSICS", "Card", "card", "gap_counter"]
