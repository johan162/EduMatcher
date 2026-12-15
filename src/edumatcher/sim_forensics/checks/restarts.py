"""H6 — each engine restart in the run, as a timeline.

wp20 and wp21 each rebuilt this by hand from the audit and the logs (Midnight
workplan §13, §15; WP-MN22). For every engine start after the first, one row:

* ``down_s``: from the last line of the audit before the start (the engine's
  last message, or near it) to the start;
* the rest from the start: ``recovery_s`` to ``system.startup_recovery``
  (with its figures), ``caught_up_s`` to the first ``session.state`` back in
  the phase the engine stopped in (none when it stopped CLOSED),
  ``first_order_s`` to the first ``order.new``, ``all_back_s`` until every
  gateway that had an ``order.ack`` in the minute before the stop is logged
  on again (``missing`` names the ones never back), and ``first_trade_s`` to
  the first trade. A gateway is back at an accepted logon
  (``system.gateway_auth``), and missing again at a refused one: in wp20 the
  restarted engine accepted logons queued before the gateway closed their
  sessions, then refused those participants' real logons for three more
  minutes (X69). Logons of gateways already back do not move it: a
  gateway restart later in the run logs every session on again (X75).
  A first accepted order would mix in how slowly a
  participant trades (wp21: 43 s for a logon back in about one);
* ``auth_required``: orders refused AUTH_REQUIRED after the start, sent
  before their session had logged on again.

Times are pm-audit's write times (millisecond precision), so they carry its
feed lag: milliseconds, up to about a second at a burst. Statistical: no
verdict.
"""

from __future__ import annotations

from typing import Any

from edumatcher.audit.rawlines import Line, body, iso_ns
from edumatcher.models.generated.order import PREFIX_ORDER_ACK, TOPIC_ORDER_NEW
from edumatcher.models.generated.session import TOPIC_SESSION_STATE
from edumatcher.models.generated.system import (
    PREFIX_GATEWAY_AUTH,
    TOPIC_STARTUP_RECOVERY,
)
from edumatcher.models.generated.trade import TOPIC_TRADE_EXECUTED
from edumatcher.sim_forensics.audit import STARTUP, audit_files, lines, origin_ns
from edumatcher.sim_forensics.dataset import Dataset
from edumatcher.sim_forensics.registry import Outcome, Sample, Skipped, check

#: A gateway with an ack this close before the stop was trading then.
_ACTIVE_NS = 60 * 1_000_000_000
#: Gateways named in ``missing``; the rest are only counted.
_NAMED = 10


def _since(start: int, t: int | None) -> float | None:
    return None if t is None else round((t - start) / 1e9, 3)


class _Restart:
    def __init__(
        self,
        run: Any,
        stopped: tuple[str, int],
        start: int,
        phase: str | None,
        active: set[str],
    ) -> None:
        self.run = run
        self.stopped_at, self.stopped_ns = stopped
        self.start = start
        self.phase = phase
        self.active = active
        self.missing = set(active)
        #: When ``missing`` last became empty; a refused logon reopens it,
        #: and a gateway already back logging on again (say after a gateway
        #: restart) does not move it (X75).
        self.all_back: int | None = None if active else start
        self.recovery: tuple[int, dict[str, Any]] | None = None
        self.caught_up: int | None = None
        self.first_order: int | None = None
        self.first_trade: int | None = None
        self.auth_required = 0

    def line(self, ln: Line, t: int) -> None:
        topic = ln.topic
        if topic == TOPIC_STARTUP_RECOVERY:
            self.recovery = (t, body(ln))
        elif topic == TOPIC_SESSION_STATE:
            if (
                self.caught_up is None
                and self.phase not in (None, "CLOSED")
                and body(ln).get("state") == self.phase
            ):
                self.caught_up = t
        elif topic == TOPIC_ORDER_NEW:
            if self.first_order is None:
                self.first_order = t
        elif topic == TOPIC_TRADE_EXECUTED:
            if self.first_trade is None:
                self.first_trade = t
        elif topic.startswith(PREFIX_GATEWAY_AUTH):
            gw = topic[len(PREFIX_GATEWAY_AUTH) :]
            if gw in self.active:
                if body(ln).get("accepted"):
                    if gw in self.missing:
                        self.missing.discard(gw)
                        if not self.missing:
                            self.all_back = t
                else:
                    self.missing.add(gw)
                    self.all_back = None
        elif topic.startswith(PREFIX_ORDER_ACK) and '"AUTH_REQUIRED"' in ln.body:
            if body(ln).get("reject_code") == "AUTH_REQUIRED":
                self.auth_required += 1

    def row(self) -> Sample:
        rec_t, rec = self.recovery or (None, {})
        return {
            "run": self.run,
            "stopped_at": self.stopped_at,
            "down_s": _since(self.stopped_ns, self.start),
            "recovery_s": _since(self.start, rec_t),
            "restored_orders": rec.get("restored_orders"),
            "discarded_orders": (
                None
                if not rec
                else rec.get("discarded_stale_day_orders", 0)
                + rec.get("discarded_unconfigured_orders", 0)
            ),
            "failed_orders": rec.get("failed_orders"),
            "phase_before": self.phase,
            "caught_up_s": _since(self.start, self.caught_up),
            "first_order_s": _since(self.start, self.first_order),
            "gateways_active": len(self.active),
            "gateways_back": len(self.active) - len(self.missing),
            "all_back_s": _since(self.start, self.all_back),
            "missing": sorted(self.missing)[:_NAMED],
            "auth_required": self.auth_required,
            "first_trade_s": _since(self.start, self.first_trade),
        }


@check(
    "H6",
    "statistical",
    "Each engine restart: down time, recovery, catch-up, sessions back, first trade",
    needs=(),
)
def restart_timeline(ds: Dataset) -> Outcome:
    files = audit_files(ds.data_dir)
    if not files:
        raise Skipped("no audit.log in the data dir")
    rows: list[Sample] = []
    current: _Restart | None = None
    starts = 0
    phase: str | None = None
    acks: dict[str, int] = {}  # gateway → its latest order.ack in this run
    last: tuple[str, int] | None = None
    for ln in lines(files):
        # When the engine published it, not when pm-audit wrote it (X82). An
        # inbound command's id is its gateway's, minted before the engine
        # took it (up to ~1 s before a start, §19.4): its write time is the
        # closer one.
        t = iso_ns(ln.ts) if ln.topic == TOPIC_ORDER_NEW else origin_ns(ln)
        if ln.topic == STARTUP:
            starts += 1
            if current is not None:
                rows.append(current.row())
                current = None
            if starts > 1 and last is not None:
                active = {gw for gw, at in acks.items() if last[1] - at <= _ACTIVE_NS}
                current = _Restart(body(ln).get("run_seq"), last, t, phase, active)
            acks = {}
        elif current is not None:
            current.line(ln, t)
        if ln.topic == TOPIC_SESSION_STATE:
            phase = body(ln).get("state")
        elif ln.topic.startswith(PREFIX_ORDER_ACK):
            acks[ln.topic[len(PREFIX_ORDER_ACK) :]] = t
        last = (ln.ts, t)
    if current is not None:
        rows.append(current.row())
    note = (
        f"{len(rows)} engine restart(s) in the audit"
        if rows
        else "no engine restart in the audit"
    )
    return Outcome(0, rows, note)
