"""Re-execute an audit trail's commands through a fresh engine.

The engine echoes every inbound command into the audit before it acts on it
(``Engine._echo_command``; queries and heartbeats excepted), so the audit is
also the engine's complete input. One pass rebuilds an ``Engine`` from the
run's compiled config (``system.startup`` carries it), seeds it as at startup,
feeds it each echoed command in audit order, and compares what it publishes
with what the live engine published for that command (its ``chain``):

- Hidden inputs: every state-changing message the live engine published
  belongs to a command, to startup, or to a timer the audit names. The
  timers are the engine's own, which no command carries:

  * a circuit breaker's reopen or ACE extension is one chain opening with
    ``circuit_breaker.resume/extend.<SYM>`` (``BREAKER_TIMER``);
  * a gateway that stopped sending heartbeats is one chain opening with
    ``system.gateway_bye.<GW>`` whose reason is ``heartbeat_timeout``
    (``HEARTBEAT_TIMER``).

  Both are reproduced by firing the timer and compared like a command.
  Anything else the live engine published with no command behind it came
  from an input the audit does not hold; the re-run cannot reproduce it.
- Outputs: the outputs agree, message for message. Engine-generated ids
  (quote, OCO and seed legs) and trade ids are bound live <-> re-run at first
  sight. A difference is non-determinism, a hidden input, or a behaviour
  change in the engine since the run (the result names both versions):
  re-run with the run's engine version for a determinism verdict.
- Final book: the re-run's resting book at the end is the live engine's
  persisted book (``gtc_orders.json``) -- compared only when the trail's last
  run ends with the engine's shutdown (its ``SHUTDOWN`` book checkpoints), and only
  for the orders the engine persists (``GTC`` and ``DAY``). While the engine
  runs, that file is its last periodic checkpoint, up to seconds older than
  the trail, and every order in between would be a false difference.

After a first difference a symbol's two books differ, and every later
command on it may differ too. Differences are counted per *episode*, which
ends when the re-run's book and last price equal the next live
``book.<SYM>`` snapshot (armed stops are not in a snapshot, so an episode
can end early and recur).

An engine restart in the trail is re-run as a restart: the re-run engine
persists its book, as the live one did on its way down, and the next run's
engine starts from those files on the run's own config and run sequence. Each
start's restored book is compared with the live engine's ``STARTUP``
checkpoint, so a restart that came back with another book (a kill -9 restores
the last periodic checkpoint, not the book at the stop) is a difference.

The engine is driven through the handlers its receive loop calls, minus the
sockets, with its clock and persistence files patched (``unittest.mock``).
Only a trail that reaches back to an engine start with nothing restored, and
carries each run's config, can be re-run; and only while it is provably whole:
an engine-wide sequence (``eseq``) that jumps, or pm-audit restarting while the
engine ran, ends it.  Otherwise :class:`Unavailable` says why.
"""

# The re-run drives the engine the way its receive loop does, minus the
# sockets -- through the handlers the loop itself calls.
# pyright: reportPrivateUsage=false

from __future__ import annotations

import copy
import json
import re
import tempfile
import tomllib
from collections import Counter, deque
from collections.abc import Callable, Generator, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, tzinfo
from importlib.metadata import version
from pathlib import Path
from typing import Any
from unittest import mock

from edumatcher.audit.rawlines import (
    RECORDER_START,
    body,
    STARTUP,
    Unavailable,
    audit_files,
    iso_ns,
    lines,
    run_config_text,
    startup_message,
)
import edumatcher.engine.main as engine_main
import edumatcher.models.clock as models_clock
from edumatcher.cli_version import source_commit
from edumatcher.config_artifact import decode as decode_artifact
from edumatcher.engine.config_loader import EngineConfig
from edumatcher.models.clock import reset_clock_for_tests
from edumatcher.models.generated.auction import (
    PREFIX_AUCTION_INDICATIVE,
    PREFIX_AUCTION_RESULT,
)
from edumatcher.models.generated.book import PREFIX_BOOK_SNAPSHOT, PREFIX_DEPTH
from edumatcher.models.generated.circuit_breaker import (
    PREFIX_CIRCUIT_BREAKER_EXTEND,
    PREFIX_CIRCUIT_BREAKER_RESUME,
)
from edumatcher.models.generated.order import (
    PREFIX_ORDER_ACK,
    PREFIX_ORDER_CANCELLED,
    PREFIX_ORDER_EXPIRED,
    PREFIX_ORDER_FILL,
)
from edumatcher.models.generated.quote import PREFIX_QUOTE_ACK, PREFIX_QUOTE_STATUS
from edumatcher.models.generated.session import TOPIC_SESSION_STATE
from edumatcher.models.generated.structure import PREFIX_OCO_ACK
from edumatcher.models.generated.system import (
    PREFIX_BOOK_CHECKPOINT,
    PREFIX_GATEWAY_BYE,
    TOPIC_GATEWAY_HEARTBEAT,
    TOPIC_STARTUP,
    TOPIC_STARTUP_RECOVERY,
)
from edumatcher.models.generated.trade import TOPIC_TRADE_EXECUTED
from edumatcher.models.message import decode
from edumatcher.models.order import TIF
from edumatcher.models.trade import (
    current_run_seq,
    reset_trade_ids_for_tests,
    set_run_seq,
)

Sample = dict[str, object]

#: No generated constant names a whole family, only its topics; these are
#: derived from one of its topics rather than spelled as literals.
_SYSTEM_FAMILY = TOPIC_STARTUP.partition(".")[0] + "."
_OCO_FAMILY = PREFIX_OCO_ACK.partition(".")[0] + "."

#: Output topics left out of the comparison: market data and replies.
_SKIP = (
    PREFIX_BOOK_SNAPSHOT,
    PREFIX_DEPTH,
    PREFIX_AUCTION_INDICATIVE,
    _SYSTEM_FAMILY,
)
#: Messages that change or report order state; outside a command they mean
#: a hidden input (E1).
_STATE = (
    PREFIX_ORDER_ACK,
    PREFIX_ORDER_FILL,
    PREFIX_ORDER_CANCELLED,
    PREFIX_ORDER_EXPIRED,
    TOPIC_TRADE_EXECUTED,
    PREFIX_QUOTE_ACK,
    PREFIX_QUOTE_STATUS,
    _OCO_FAMILY,
    PREFIX_AUCTION_RESULT,
    TOPIC_SESSION_STATE,
)
#: Clock readings, never equal between runs.
_TIME_KEYS = frozenset({"ts_ns", "ts", "removed_at_ns", "resume_at_ns"})
#: Id lists in the order a mass cancel took the orders, which follows a
#: book's per-gateway list, not matching (a restored book lists them in its
#: checkpoint's order, X84): compared as sets.
_UNORDERED_IDS = frozenset({"cancelled_order_ids", "cancelled_quote_order_ids"})
#: The pseudo-command for a circuit breaker's timer firing on one symbol.
BREAKER_TIMER = "circuit_breaker.timer"
_TIMER_STARTS = (PREFIX_CIRCUIT_BREAKER_RESUME, PREFIX_CIRCUIT_BREAKER_EXTEND)
#: The pseudo-command for the engine disconnecting a gateway that stopped
#: sending heartbeats (``Engine._expire_silent_gateways``).
HEARTBEAT_TIMER = "gateway.heartbeat_timeout"
_HEARTBEAT_REASON = "heartbeat_timeout"
#: The input for an engine start after the first: its payload is that
#: start's ``system.startup``.
RESTART = "engine.restart"
#: The book checkpoint reason of the engine's shutdown (``Engine._shutdown``
#: publishes them after persisting ``gtc_orders.json``).
_SHUTDOWN_CHECKPOINT = "SHUTDOWN"
#: The orders ``Engine._resting_gtc_orders`` persists.
_PERSISTED_TIFS = (TIF.GTC, TIF.DAY)
#: A checkpoint's order lists, and what of each order a restart must keep
#: (not ``priority_seq``: a restored book numbers its queue afresh).
_BOOK_LISTS = ("bids", "asks", "buy_stops", "sell_stops", "trailing_stops")
_KEPT = ("order_id", "remaining_qty", "price_ticks", "stop_price_ticks")
_ORDER_ID = re.compile(r"^[0-9a-f]{32}$")
_TRADE_ID = re.compile(r"^\d{6}-\d{9}$")
#: An order id's 8-character prefix, as messages quote it in reason text.
_ID_PREFIX = re.compile(r"\b[0-9a-f]{8}\b")
_KEEP = 50


class _Sink:
    """Stands in for the engine's PUB socket (and PULL: never read)."""

    def __init__(self) -> None:
        self.sent: list[list[bytes]] = []

    def send_multipart(self, frames: list[bytes]) -> None:
        self.sent.append(frames)

    def send_with_envelope(self, frames: list[bytes], envelope: bytes) -> None:
        pass

    def set_cause(self, envelope: object | None) -> None:
        pass

    def clear_cause(self) -> None:
        pass

    def begin_unit(self) -> None:
        pass

    def end_unit(self) -> None:
        pass

    def close(self) -> None:
        pass

    def take(self) -> list[tuple[str, dict[str, Any]]]:
        out = []
        for frames in self.sent:
            topic, payload = decode(frames)
            if not topic.startswith(_SKIP):
                out.append((topic, payload))
        self.sent.clear()
        return out


#: Messages that carry the engine's clock reading for the input in ``ts_ns``.
_STAMPED = (PREFIX_ORDER_ACK, PREFIX_ORDER_FILL, TOPIC_TRADE_EXECUTED)


class LiveClock:
    """Stands in for ``time`` in :mod:`edumatcher.models.clock`, the source
    of the engine's timestamps (``now_ns``), so a re-run engine reads the
    live engine's clock. The circuit breaker's reference window holds the
    last minutes' trades by these readings; on the re-run's own clock the
    run's hours pass in minutes, the window holds other trades, and halts
    differ (2026-10-29 run: 24 halts).

    It reads the engine's start, then each input's first engine time stamp
    (``follow``): the clock the live engine read for that input, as its
    ``order.ack``, ``order.fill`` or ``trade.executed`` carries it (S37). An
    input that publishes none (a cancel) keeps the time before it; audit line
    times are the audit's receive times and may pass the engine's next
    stamp. A breaker reopens by its timer input (BREAKER_TIMER).

    One input can span much engine time: a session transition uncrosses 300
    books in 0.6 s, and each print carries its own stamp. The breaker's window
    is cut by the prints' stamps, so ``trade_stamps`` holds each symbol's
    ``trade.executed`` stamps of the input, and :func:`live_clock` gives them
    to the re-run's trades in turn (a print 0.4 s after the first, 5 minutes
    on, is inside or outside the window with it: one tick on the reference,
    2026-11-08 IR)."""

    def __init__(self, ns: int) -> None:
        self.ns = ns
        self.trade_stamps: dict[str, deque[int]] = {}
        self._stamps: dict[str, list[int]] = {}

    def time_ns(self) -> int:
        return self.ns

    def follow(self, live: Live) -> None:
        """Move to the time the live engine stamped first for the input that
        published *live*, if it stamped one; never back."""
        self._stamps = {}
        for topic, p in live:
            if topic == TOPIC_TRADE_EXECUTED and isinstance(p.get("ts_ns"), int):
                self._stamps.setdefault(p["symbol"], []).append(p["ts_ns"])
        self.rewind()
        for topic, p in live:
            if topic.startswith(_STAMPED) and isinstance(p.get("ts_ns"), int):
                self.ns = max(self.ns, int(p["ts_ns"]))
                return

    def rewind(self) -> None:
        """The input's trade stamps again, for the next engine fed the same
        input: each trade takes its stamp, so one engine uses them up (the
        differential checks run several, X54)."""
        self.trade_stamps = {s: deque(v) for s, v in self._stamps.items()}


@contextmanager
def live_clock(files: list[Path]) -> Generator[LiveClock]:
    """Within it every engine reads a LiveClock, set to the engine's start
    (the audit's first line)."""
    first = next(lines(files), None)
    clock = LiveClock(iso_ns(first.ts) if first is not None else 0)
    reset_clock_for_tests()
    publish_trade = engine_main.Engine._publish_trade

    def stamped(engine: engine_main.Engine, trade: Any) -> None:
        stamps = clock.trade_stamps.get(trade.symbol)
        if stamps:
            trade.ts_ns = stamps.popleft()
        publish_trade(engine, trade)

    with (
        mock.patch.object(models_clock, "time", clock),
        mock.patch.object(engine_main.Engine, "_publish_trade", stamped),
    ):
        yield clock


class _Ids:
    """Live ↔ re-run identities, bound where both runs first name one."""

    def __init__(self) -> None:
        self.to_live: dict[str, str] = {}
        self.to_rerun: dict[str, str] = {}
        #: Each re-run id prefix and the live prefixes of the ids it begins:
        #: 8 hex digits repeat among a run's ~10^6 ids (wp11 soak: 9 by
        #: mid-run), so one prefix can stand for several (X55).
        self.prefix: dict[str, set[str]] = {}

    def same(self, rerun: str, live: str) -> bool:
        if rerun == live and rerun not in self.to_live:
            return True
        bound = self.to_live.get(rerun)
        if bound is not None:
            return bound == live
        if live in self.to_rerun:
            return False
        self.to_live[rerun], self.to_rerun[live] = live, rerun
        self.prefix.setdefault(rerun[:8], set()).add(live[:8])
        return True

    def same_text(self, rerun: str, live: str) -> bool:
        """Whether *rerun* says what *live* does, an id prefix it quotes
        standing for the live prefix of an id bound to one it begins."""
        if _ID_PREFIX.split(rerun) != _ID_PREFIX.split(live):
            return False
        return all(
            theirs in self.prefix[mine] if mine in self.prefix else theirs == mine
            for mine, theirs in zip(_ID_PREFIX.findall(rerun), _ID_PREFIX.findall(live))
        )

    def inbound(self, obj: Any) -> Any:
        """A live command, in the re-run's ids."""
        if isinstance(obj, dict):
            return {k: self.inbound(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [self.inbound(v) for v in obj]
        if isinstance(obj, str):
            return self.to_rerun.get(obj, obj)
        return obj


def _diff(ids: _Ids, rerun: Any, live: Any, path: str) -> list[str]:
    if isinstance(rerun, dict) and isinstance(live, dict):
        out: list[str] = []
        for key in sorted(set(rerun) | set(live)):
            if key in _TIME_KEYS:
                continue
            if key not in live or key not in rerun:
                only = "re-run" if key not in live else "live"
                out.append(f"{path}.{key} only in the {only}")
                continue
            out += _diff(ids, rerun[key], live[key], f"{path}.{key}")
        return out
    if isinstance(rerun, list) and isinstance(live, list):
        if len(rerun) != len(live):
            return [f"{path}: {len(rerun)} items, live {len(live)}"]
        if path.rsplit(".", 1)[-1] in _UNORDERED_IDS:
            return _diff_id_sets(ids, rerun, live, path)
        return [
            d
            for i, (a, b) in enumerate(zip(rerun, live))
            for d in _diff(ids, a, b, f"{path}[{i}]")
        ]
    if isinstance(rerun, str) and isinstance(live, str):
        if (_ORDER_ID.match(rerun) and _ORDER_ID.match(live)) or (
            _TRADE_ID.match(rerun) and _TRADE_ID.match(live)
        ):
            return [] if ids.same(rerun, live) else [f"{path}: {rerun} is not {live}"]
        return [] if ids.same_text(rerun, live) else [f"{path}: {rerun!r} != {live!r}"]
    if rerun != live:
        return [f"{path}: {rerun!r} != {live!r}"]
    return []


def _diff_id_sets(ids: _Ids, rerun: list[Any], live: list[Any], path: str) -> list[str]:
    """Two id lists of one length as sets: each re-run id meets the live id
    it is bound to, or the same id (an order both runs hold, such as one
    restored from a checkpoint); the ids left over on both sides are bound
    pairwise in their order, as ``_align`` places unbound ids."""
    left = list(map(str, live))
    unmatched: list[str] = []
    for r in map(str, rerun):
        mine = ids.to_live.get(r, r if r not in ids.to_rerun else None)
        if mine is not None and mine in left:
            left.remove(mine)
        else:
            unmatched.append(r)
    return [
        f"{path}: {r} is not {theirs}"
        for r, theirs in zip(unmatched, left)
        if not ids.same(r, theirs)
    ]


def _compare(
    ids: _Ids,
    rerun: list[tuple[str, dict[str, Any]]],
    live: list[tuple[str, dict[str, Any]]],
) -> tuple[list[str], bool]:
    """Differences between the two output lists, and whether a batch of
    cancels came in another order (X11: not a difference)."""
    if [t for t, _ in rerun] != [t for t, _ in live]:
        return [
            f"topics: re-run {[t for t, _ in rerun]}, live {[t for t, _ in live]}"
        ], False
    reordered = False
    # A run of order.cancelled for one gateway follows set iteration order.
    i = 0
    while i < len(rerun):
        j = i
        while j < len(rerun) and rerun[j][0] == rerun[i][0]:
            j += 1
        if rerun[i][0].startswith(PREFIX_ORDER_CANCELLED) and j - i > 1:
            aligned = _align(ids, rerun[i:j], live[i:j])
            if aligned is not None:
                reordered |= aligned != rerun[i:j]
                rerun[i:j] = aligned
        i = j
    out = [d for (t, a), (_, b) in zip(rerun, live) for d in _diff(ids, a, b, t)]
    return out, reordered


def _align(
    ids: _Ids,
    rerun: list[tuple[str, dict[str, Any]]],
    live: list[tuple[str, dict[str, Any]]],
) -> list[tuple[str, dict[str, Any]]] | None:
    """*rerun* in *live*'s order: each already-bound order id, and each id
    both name alike and neither has bound elsewhere, at the place live has
    it; the unbound ones in the remaining places as they came. None when a
    bound id is not in *live* (a real difference)."""
    where = {str(p.get("order_id")): k for k, (_, p) in enumerate(live)}
    out: list[tuple[str, dict[str, Any]] | None] = [None] * len(live)
    unbound = []
    for msg in rerun:
        oid = str(msg[1].get("order_id"))
        if oid in ids.to_live:
            k = where.get(ids.to_live[oid])
        elif oid in where and oid not in ids.to_rerun:
            # An order both runs hold under the same id, never bound: one
            # restored from a checkpoint (X84).
            k = where[oid]
        else:
            unbound.append(msg)
            continue
        if k is None or out[k] is not None:
            return None
        out[k] = msg
    free = iter(unbound)
    return [m if m is not None else next(free) for m in out]


def _kind(diff: str) -> str:
    """A difference without its values, gateway or list positions."""
    if diff.startswith("topics:"):
        return "different messages"
    kind = re.sub(r"\[\d+\]", "[]", diff.split(":", 1)[0])
    return re.sub(r"^([a-z_.]+?)\.[A-Z][A-Z0-9-]*\.", r"\1.*.", kind)


def _symbols(*outputs: list[tuple[str, dict[str, Any]]]) -> set[str]:
    return {str(p["symbol"]) for out in outputs for _, p in out if p.get("symbol")}


def _kept(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A checkpoint's order list, in its order, as a restart must keep it."""
    return [{k: r.get(k) for k in _KEPT} for r in records]


def _state_files(state: Path) -> Any:
    """The engine's persistence files, pointed into *state*."""
    return mock.patch.multiple(
        engine_main,
        GTC_ORDERS_FILE=state / "gtc_orders.json",
        GTC_COMBOS_FILE=state / "gtc_combos.json",
        BOOK_STATS_FILE=state / "book_stats.json",
        SCHEDULE_DAY_FILE=state / "schedule_day.json",
    )


@contextmanager
def scratch_data(tmp: Path) -> Generator[None]:
    """Within it every engine writes into *tmp*: its persistence files and
    its end-of-day archive (``DATA_DIR/eod``). The data dir under test may be
    the engine's own ``DATA_DIR`` (the soak container's ``/data``): a re-run
    close rewrote the run's archive there (2026-12-07 soak, X51)."""
    with mock.patch.object(engine_main, "DATA_DIR", tmp), _state_files(tmp):
        yield


@dataclass(frozen=True)
class Step:
    """One input the re-run has just fed the engine, for an observer.

    ``rerun`` is what the fresh engine published for it, ``live`` what the live
    engine did; ``engine`` is the fresh engine *after* the input, so an observer
    reads the book the live engine had at that moment.  ``ids`` binds the
    re-run's engine-made ids to the live ones, ``diverged`` says whether the two
    engines are known to disagree on a symbol (an observer's reading of that
    symbol is then the re-run's, not necessarily the live engine's).
    """

    ts: str
    topic: str
    payload: dict[str, Any]
    rerun: list[tuple[str, dict[str, Any]]]
    live: list[tuple[str, dict[str, Any]]]
    engine: engine_main.Engine
    ids: _Ids
    diverged: frozenset[str]


class Rerun:
    """One pass of the audit's commands through a fresh engine."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.counts: Counter[str] = Counter()
        self.samples: dict[str, list[Sample]] = {"E1": [], "E2": [], "E4": []}
        self.commands: Counter[str] = Counter()
        self.diverged: dict[str, int] = {}  # symbol → commands in the episode
        self.consequences = 0
        self.reordered = 0
        self.kinds: Counter[str] = Counter()  # episodes by first difference
        self.ids = _Ids()
        #: Called after every input with a :class:`Step` (the queue view).
        self.observers: list[Callable[[Step], None]] = []
        #: The audit time of the input being handled.
        self.ts = ""
        #: Whether the persisted book was compared, and if not, why not.
        self.book_checked = False
        self.book_unchecked = ""
        #: Whether the trail's last run ends with the engine's shutdown.
        self.shut_down = False
        #: Engine starts after the first, re-run as restarts.
        self.restarts = 0

    def note(self) -> str:
        """The versions and episode tallies that qualify an outputs verdict."""
        run_version, rerun_version = self.versions
        note = (
            f"run made with {run_version}, re-run with {rerun_version}; "
            f"{self.consequences} later commands on a diverged symbol not counted; "
            f"{len(self.diverged)} symbols still diverged at the end; "
            f"{self.reordered} cancel batches in another order (X11)"
        )
        if self.restarts:
            note += (
                f"; {self.restarts} engine restart"
                f"{'s' if self.restarts > 1 else ''} re-run"
            )
        if self.kinds:
            note += "; episodes by first difference: " + ", ".join(
                f"{k} {n}" for k, n in self.kinds.most_common(5)
            )
        return note

    def flag(self, cid: str, **sample: object) -> None:
        self.counts[cid] += 1
        if len(self.samples[cid]) < _KEEP:
            self.samples[cid].append(sample)

    def run(self) -> None:
        files = audit_files(self.data_dir)
        if not files:
            raise Unavailable("no audit trail in the data dir")
        compiled = decode_artifact(run_config_text(files))
        self.versions = (compiled.meta.compiler_version, _engine_version())
        reset_trade_ids_for_tests()
        # The engine's run sequence persists across starts and prefixes every
        # trade id: the run being re-run began at the number it announced.
        set_run_seq(int(str(startup_message(files).get("run_seq", 1))))
        sink = _Sink()
        with (
            live_clock(files) as clock,
            tempfile.TemporaryDirectory() as tmp,
            scratch_data(Path(tmp)),
        ):
            self._state = Path(tmp)
            empty = self._state / "empty"
            empty.mkdir()
            self.engine = fresh_engine(compiled.engine, sink, empty)
            for topic, chain, payload, live, ts in inputs(files, eod=self._shut_down):
                self.ts = ts
                if topic == RESTART:
                    self.shut_down = False
                    self.restart(payload, ts, clock, sink)
                    continue
                if topic == "startup":
                    self.started(payload)
                    self.step("startup", "", {}, sink.take(), live)
                    # After the step: its acks bind the seeds' ids.
                    self.restored(payload["checkpoints"])
                    continue
                if topic is None:
                    for t, published in live:
                        if t.startswith(_STATE):
                            self.flag("E1", topic=t, chain=chain, body=json.dumps(published)[:200])  # fmt: skip
                    continue
                if topic.startswith(PREFIX_BOOK_SNAPSHOT):
                    self.snapshot(payload)
                    continue
                clock.follow(live)
                self.dispatch(sink, topic, chain, payload, live)
        self.final_book()

    def restart(
        self, startup: dict[str, Any], ts: str, clock: LiveClock, sink: _Sink
    ) -> None:
        """Stop the re-run engine as the live one stopped, and start the next
        run's from what it persisted."""
        run_seq = int(str(startup.get("run_seq", 0)))
        text = startup.get("config")
        if not text:
            raise Unavailable(
                f"run {run_seq} carries no config in its {STARTUP} "
                "(the engine restarted on a YAML file)"
            )
        self.restarts += 1
        state = self._state / f"run-{self.restarts}"
        state.mkdir()
        with _state_files(state):
            self.engine._flush_persistence(force=True)
        clock.ns = iso_ns(ts)
        # The restore drops TIF=DAY orders of an earlier business day.
        today = datetime.fromtimestamp(clock.ns / 1e9, self.engine._session_tz()).date()
        reset_trade_ids_for_tests()
        set_run_seq(run_seq)
        self.engine = fresh_engine(
            decode_artifact(str(text)).engine, sink, state, today
        )

    def started(self, told: dict[str, Any]) -> None:
        """The first run must begin as the re-run does: with an empty book."""
        recovery = told["recovery"] or {}
        restored = int(recovery.get("restored_orders") or 0)
        combos = int(recovery.get("restored_combos") or 0)
        if self.restarts == 0 and (restored or combos):
            raise Unavailable(
                f"the trail's first engine start began from persisted state "
                f"({restored} orders restored, {combos} combos) that is not in "
                "the trail; the re-run starts from an empty book"
            )

    def restored(self, live: dict[str, dict[str, Any]]) -> None:
        """Each book as the start left it, against the live ``STARTUP``
        checkpoint: a restart that came back with another book differs here."""
        for symbol, cp in sorted(live.items()):
            book = self.engine.books.get(symbol)
            mine = book.checkpoint() if book is not None else {}
            diffs = [
                d
                for key in _BOOK_LISTS
                for d in _diff(
                    self.ids,
                    _kept(mine.get(key, [])),
                    _kept(cp.get(key, [])),
                    f"{PREFIX_BOOK_CHECKPOINT}{symbol}.{key}",
                )
            ]
            if not diffs or symbol in self.diverged:
                continue
            self.diverged[symbol] = 1
            self.kinds["restored book"] += 1
            self.flag("E2", command="startup", chain="", symbols=[symbol], diffs=diffs[:4])  # fmt: skip

    def dispatch(
        self,
        sink: _Sink,
        topic: str,
        chain: str,
        payload: dict[str, Any],
        live: list[tuple[str, dict[str, Any]]],
    ) -> None:
        self.commands[topic] += 1
        apply(self.engine, topic, self.ids.inbound(payload))
        self.step(topic, chain, payload, sink.take(), live)

    def step(
        self,
        topic: str,
        chain: str,
        payload: dict[str, Any],
        rerun: list[tuple[str, dict[str, Any]]],
        live: list[tuple[str, dict[str, Any]]],
    ) -> None:
        diffs, reordered = _compare(self.ids, rerun, live)
        self.reordered += reordered
        if self.observers:
            seen = Step(
                self.ts,
                topic,
                payload,
                rerun,
                live,
                self.engine,
                self.ids,
                frozenset(self.diverged),
            )
            for observer in self.observers:
                observer(seen)
        if not diffs:
            return
        symbols = _symbols(rerun, live) or {str(payload.get("symbol", ""))}
        new = sorted(s for s in symbols if s not in self.diverged)
        for s in symbols:
            self.diverged[s] = self.diverged.get(s, 0) + 1
        if not new:
            self.consequences += 1
            return
        self.kinds[_kind(diffs[0])] += 1
        self.flag("E2", command=topic, chain=chain, symbols=new, diffs=diffs[:4])

    def snapshot(self, p: dict[str, Any]) -> None:
        sym = p["symbol"]
        if sym not in self.diverged:
            return
        book = self.engine.books.get(sym)
        if book is None:
            return
        # Armed stops are not in a snapshot: an episode can end while one
        # still differs, and then recur as a new episode.
        mine = book.snapshot()
        if all(mine[k] == p.get(k) for k in ("bids", "asks", "last_price")):
            del self.diverged[sym]

    def _shut_down(self) -> None:
        self.shut_down = True

    def final_book(self) -> None:
        """The re-run's resting book against ``gtc_orders.json`` (E4)."""
        path = self.data_dir / "gtc_orders.json"
        if not self.shut_down:
            self.book_unchecked = "the engine had not shut down when the trail ends"
            return
        if not path.is_file():
            self.book_unchecked = "no gtc_orders.json beside the trail"
            return
        self.book_checked = True
        persisted = {
            str(o["id"]): int(o.get("remaining_qty", 0))
            for o in json.loads(path.read_text())
        }
        resting = {
            self.ids.to_live.get(o.id, o.id): o.remaining_qty
            for book in self.engine.books.values()
            for o in book.resting_orders()
            if o.tif in _PERSISTED_TIFS
        }
        for oid in sorted(persisted.keys() | resting.keys()):
            if persisted.get(oid) != resting.get(oid):
                self.flag(
                    "E4",
                    order_id=oid,
                    persisted=persisted.get(oid),
                    rerun=resting.get(oid),
                )


Live = list[tuple[str, dict[str, Any]]]


Input = tuple[str | None, str, dict[str, Any], Live, str]


def inputs(
    files: list[Path], *, eod: Callable[[], None] | None = None
) -> Iterator[Input]:
    """The engine's inputs in the audit, in order, each with what the live
    engine published for it: (topic, chain, payload, outputs, audit time) per echoed
    command or breaker timer (BREAKER_TIMER, payload {"symbol"}); first
    ("startup", "", told, what startup published); a ``book.<SYM>`` snapshot
    as (topic, "", snapshot, []); and messages no input explains as
    (None, chain, {}, those messages). *told* is what the start said that the
    comparison leaves out: ``{"checkpoints": {symbol: system.book_checkpoint},
    "recovery": system.startup_recovery or None}``.

    A later engine start is (RESTART, "", its system.startup, []), followed by
    its own "startup" input.

    Raises :class:`Unavailable` where the trail is provably not the engine's
    whole output: it does not begin at an engine start, the engine-wide
    sequence (``eseq``) jumps, or pm-audit restarted while the engine ran: a
    recorder-start marker anywhere but before the first line, before an
    engine start (the recorder was up before the new engine's first line,
    whatever ended the old one), or before a line whose ``eseq`` continues
    the one before (nothing was published meanwhile).

    *eod* is called for each book checkpoint of the engine's shutdown
    (reason ``SHUTDOWN``), so a caller can tell whether the trail's last run
    ended with one; a line whose payload does not parse is
    :class:`Unavailable`, naming it (``rawlines.body``)."""
    commands = command_topics()
    first = True
    startup: Live | None = []
    told: dict[str, Any] = {"checkpoints": {}, "recovery": None}
    command: tuple[str, str, dict[str, Any], str] | None = None
    live: Live = []
    #: Book snapshots the current command published (X67: a new day's PRE_OPEN
    #: seeds the market makers and publishes their books before
    #: ``session.state``): compared once the command is complete.
    books: list[Input] = []
    unit: tuple[str, Live, str, dict[str, Any] | None] | None = None
    eseq: int | None = None
    previous: str | None = None  # the last engine line's topic
    marker: str | None = None  # a recorder-start marker before this line

    def unit_input(unit: tuple[str, Live, str, dict[str, Any] | None]) -> Input:
        chain, msgs, ts, silent = unit
        if silent is not None:
            return HEARTBEAT_TIMER, chain, silent, msgs, ts
        start = msgs[0][0]
        if start.startswith(_TIMER_STARTS):
            return BREAKER_TIMER, chain, {"symbol": start.rsplit(".", 1)[1]}, msgs, ts
        return None, chain, {}, msgs, ts

    for ln in lines(files, marks=True):
        if ln.topic == RECORDER_START:
            marker = ln.body
            continue
        if (
            marker is not None
            and previous is not None
            and ln.topic != STARTUP
            and not (eseq is not None and ln.eseq == eseq + 1)
        ):
            raise Unavailable(
                f"pm-audit restarted while the engine ran ({marker[2:]}, before "
                f"{ln.topic} at {ln.ts}): what the engine published meanwhile "
                "is not in the trail"
            )
        marker = None
        if ln.topic == STARTUP:
            eseq = None
        if ln.eseq is not None:
            if eseq is not None and ln.eseq != eseq + 1:
                raise Unavailable(
                    f"the engine-wide sequence jumps from {eseq} to {ln.eseq} "
                    f"before {ln.topic} at {ln.ts}: the trail is not the "
                    "engine's whole output"
                )
            eseq = ln.eseq
        previous = ln.topic
        if first:
            first = False
            if ln.topic != STARTUP:
                raise Unavailable(
                    "the audit does not reach back to the engine's start "
                    f"(first line: {ln.topic}); its input is incomplete"
                )
            continue
        if ln.topic == STARTUP:
            # The engine restarted: what the stopped one published is complete.
            if startup is not None:
                yield "startup", "", told, startup, ln.ts
            if command is not None:
                yield command[0], command[1], command[2], live, command[3]
                yield from books
                books.clear()
                command = None
            if unit is not None:
                yield unit_input(unit)
                unit = None
            yield RESTART, "", body(ln), [], ln.ts
            startup, told = [], {"checkpoints": {}, "recovery": None}
            continue
        if ln.topic in commands and startup is not None:
            yield "startup", "", told, startup, ln.ts
            startup = None
        if (
            ln.topic.startswith(PREFIX_BOOK_SNAPSHOT)
            and command is not None
            and ln.chain == command[1]
        ):
            books.append((ln.topic, "", body(ln), [], ln.ts))
            continue
        if ln.topic in commands or ln.topic.startswith(PREFIX_BOOK_SNAPSHOT):
            if command is not None:
                yield command[0], command[1], command[2], live, command[3]
                yield from books
                books.clear()
                command = None
            if unit is not None:
                yield unit_input(unit)
                unit = None
            if ln.topic in commands:
                command, live = (ln.topic, ln.chain, body(ln), ln.ts), []
            else:
                yield ln.topic, "", body(ln), [], ln.ts
            continue
        if (
            ln.topic.startswith(PREFIX_GATEWAY_BYE)
            and startup is None
            and (command is None or ln.chain != command[1])
        ):
            bye = body(ln)
            if bye.get("reason") == _HEARTBEAT_REASON:
                # The engine disconnecting a silent gateway: its bye and the
                # cancels that follow are one unit, with no command behind it.
                if command is not None:
                    yield command[0], command[1], command[2], live, command[3]
                    yield from books
                    books.clear()
                    command = None
                if unit is not None:
                    yield unit_input(unit)
                unit = (
                    ln.chain,
                    [],
                    ln.ts,
                    {"gateway_id": bye["gateway_id"], "reason": _HEARTBEAT_REASON},
                )
                continue
        if ln.topic.startswith(PREFIX_BOOK_CHECKPOINT):
            checkpoint = body(ln)
            if checkpoint.get("reason") == _SHUTDOWN_CHECKPOINT:
                if eod is not None:
                    eod()
            elif startup is not None:
                told["checkpoints"][checkpoint["symbol"]] = checkpoint
            continue
        if startup is not None and ln.topic == TOPIC_STARTUP_RECOVERY:
            told["recovery"] = body(ln)
            continue
        if ln.topic.startswith(_SKIP):
            continue
        if startup is not None:
            startup.append((ln.topic, body(ln)))
            continue
        if command is not None and ln.chain == command[1]:
            live.append((ln.topic, body(ln)))
            continue
        # Outside the current command: what it published is complete (the
        # engine finishes one input before the next), and a new unit begins.
        if command is not None:
            yield command[0], command[1], command[2], live, command[3]
            yield from books
            books.clear()
            command = None
        if unit is not None and unit[0] != ln.chain:
            yield unit_input(unit)
            unit = None
        if unit is None:
            unit = (ln.chain, [], ln.ts, None)
        unit[1].append((ln.topic, body(ln)))
    if startup is not None:
        yield "startup", "", told, startup, ""
    if command is not None:
        yield command[0], command[1], command[2], live, command[3]
        yield from books
        books.clear()
    if unit is not None:
        yield unit_input(unit)


def apply(engine: engine_main.Engine, topic: str, payload: dict[str, Any]) -> None:
    """Feed *engine* one input: a command, or a breaker timer firing."""
    if topic == HEARTBEAT_TIMER:
        engine._handle_gateway_disconnect(payload)
        return
    if topic != BREAKER_TIMER:
        engine._dispatch_pull_message(topic, payload)
        return
    cb = engine._circuit_breakers.get(payload["symbol"])
    if cb is not None and cb.halted:
        # Due now, and only this one: on the live clock another breaker may
        # be due as well, and the live engine fired each as its own input.
        others = [(b, b.resume_at_ns) for b in engine._circuit_breakers.values() if b is not cb]  # fmt: skip
        for b, _ in others:
            b.resume_at_ns = None
        cb.resume_at_ns = 0  # the engine decides: reopen or extend
        engine._flush_circuit_breakers()
        for b, at in others:
            b.resume_at_ns = at


def fresh_engine(
    config: EngineConfig, sink: _Sink, state_dir: Path, today: date | None = None
) -> engine_main.Engine:
    """An engine started as ``Engine.run`` starts one (``Engine._startup``)
    on *config*, publishing into *sink*, restoring from the persistence files
    in *state_dir* (none there: an empty book). *today* stands in for the
    wall-clock date the restore judges DAY orders by. The engine gets its
    own copy of *config*: it writes its start's last price into the collar
    it is given, and engines sharing one would move each other's static
    collar (2026-12-07 soak, X50)."""
    config = copy.deepcopy(config)

    class _Clock(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> "_Clock":
            moment = datetime.now(tz)
            return cls.combine(today or moment.date(), moment.timetz())

    with (
        mock.patch.object(engine_main, "_deployed_config", lambda: (config, "")),
        mock.patch.object(engine_main, "make_puller", lambda _: _Sink()),
        mock.patch.object(engine_main, "make_publisher", lambda _: sink),
        mock.patch.object(engine_main, "GTC_ORDERS_FILE", state_dir / "gtc_orders.json"),  # fmt: skip
        mock.patch.object(engine_main, "GTC_COMBOS_FILE", state_dir / "gtc_combos.json"),  # fmt: skip
        mock.patch.object(engine_main, "BOOK_STATS_FILE", state_dir / "book_stats.json"),  # fmt: skip
        mock.patch.object(engine_main, "SCHEDULE_DAY_FILE", state_dir / "schedule_day.json"),  # fmt: skip
        mock.patch.object(engine_main, "datetime", _Clock),
    ):
        engine = engine_main.Engine(config_path=None)
        engine._startup(current_run_seq() or 0)
    return engine


def _engine_version() -> str:
    """The re-running engine's version, and its source commit if it runs
    from a git checkout. The checkout's ``pyproject.toml`` is the version
    there: the installed metadata keeps the version of the last
    ``poetry install``, however many releases the checkout has moved on."""
    commit = source_commit()
    if commit == "unknown":
        return version("edumatcher")
    pyproject = Path(__file__).resolve().parents[4] / "pyproject.toml"
    declared = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    return f"{declared['tool']['poetry']['version']} ({commit})"


def command_topics() -> frozenset[str]:
    """What ``Engine._dispatch_pull_message`` routes and ``_echo_command``
    records: every TOPIC_* but queries and heartbeats."""
    return frozenset(
        v
        for k, v in vars(engine_main).items()
        if k.startswith("TOPIC_")
        and isinstance(v, str)
        and not v.endswith(engine_main.Engine._QUERY_SUFFIX)
        and v != TOPIC_GATEWAY_HEARTBEAT
    )


def rerun(data_dir: Path) -> Rerun:
    """Re-run the audit trail in *data_dir* (``audit.log`` and ``audit/``)."""
    r = Rerun(data_dir)
    r.run()
    return r
