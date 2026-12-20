"""Re-run and queue jobs of the worker (workplan AG20, design §9.4.2, §7.3).

``rerun`` re-executes the snapshot's recorded commands through a fresh
engine (:mod:`edumatcher.audit.replay.rerun`) and compares what it publishes
with what the live engine published; ``queue`` answers a queue question over
that re-run (:mod:`edumatcher.audit.replay.queue`): one order's place in its
level after every change, or one price level's orders in priority order.

Isolation: the re-run reads a private data directory in the job's scratch,
which links the snapshot's pinned files (the active file's pinned copy, the
retained files checked against their pinned hashes, the pinned engine
book), and its own temporary state is made in the scratch too. It opens no
socket (the engine's publisher and puller are the re-run's sinks) and
writes no production state; the worker removes the scratch on every ending.

Refusals: a snapshot the re-run cannot reproduce (its eligibility's
earliest missing prerequisite: no engine start, no recorded configuration,
a sequence gap, ...) makes the job ``unavailable`` with that reason before
any work; the re-run's own refusal too.

Validity (scenario 9): the re-run counts its inputs. The first difference
on a symbol (E2), or an input it cannot reproduce at all (E1: from then on
no symbol's boundary is known), invalidates every queue reading of that
symbol from that input on: those rows and the verdict are withheld, and the
result says from where. A re-run's agreement proves agreement with this
engine build and the recorded inputs, not the absence of exchange bugs.
"""

from __future__ import annotations

import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from unittest import mock

from edumatcher.audit.rawlines import Unavailable
from edumatcher.audit.replay.queue import Labels, LevelQueue, OrderQueue, queued
from edumatcher.audit.replay.rerun import Rerun, Step
from edumatcher.audit.service.capabilities import Reason
from edumatcher.audit.service.snapshot import ENGINE_BOOK, Snapshot

#: Checks the re-run makes (rerun.py): hidden inputs, outputs, final book.
CHECKS = ("E1", "E2", "E4")
#: Samples of each check kept in a result.
SAMPLES = 5
#: Inputs between progress reports (each one may stop the job).
REPORT_EVERY = 200
#: A queue question about an order the trail does not hold.
UNKNOWN_ENTITY = "UNKNOWN_ENTITY"
#: Readings a whole-book ladder keeps; past it the result says it was cut.
LADDER_ROWS = 5000


class _Ladder:
    """The whole book of one symbol in the engine's priority order, read
    from the re-run after every input that touches it (the queue ladder,
    AG22): one reading per change."""

    def __init__(self, symbol: str, anonymise: bool) -> None:
        self.symbol = symbol
        self.labels = Labels(None, anonymise)
        self.anonymise = anonymise
        self.lines: list[str] = []
        self.book: dict[str, list[dict[str, Any]]] = {"bids": [], "asks": []}
        self.cut = False

    def __call__(self, step: Step) -> None:
        if self.cut or not _touches(step, self.symbol):
            return
        book = step.engine.books.get(self.symbol)
        if book is None:
            return
        cp = book.checkpoint()
        now = {
            side: [
                {
                    "order_id": None if self.anonymise else step.ids.to_live.get(r["order_id"], r["order_id"]),  # fmt: skip
                    "gateway": self.labels(str(r["gateway_id"])),
                    "price_ticks": r["price_ticks"],
                    "qty": queued(r),
                }
                for r in cp[side]
            ]
            for side in ("bids", "asks")
        }
        if now == self.book:
            return
        self.book = now
        if len(self.lines) >= LADDER_ROWS:
            self.cut = True
            return
        self.lines.append(f"{sum(len(v) for v in now.values())} orders on the book")

    def render(self) -> str:
        return "the book at the end of the trail\n"


def _touches(step: Step, symbol: str) -> bool:
    if step.payload.get("symbol") == symbol:
        return True
    return any(t.endswith("." + symbol) or p.get("symbol") == symbol for t, p in (*step.rerun, *step.live))  # fmt: skip


class JobUnavailable(Exception):
    """This evidence cannot answer the job: its stable reason and why."""

    def __init__(self, reason: str, detail: str) -> None:
        super().__init__(detail)
        self.reason = reason
        self.detail = detail


@dataclass(frozen=True)
class Break:
    """Where the re-run stopped being the live engine: from input ``step``
    on, for ``symbols`` (None: every symbol)."""

    step: int
    ts: str
    check: str
    symbols: frozenset[str] | None
    sample: dict[str, Any]


class _Tracked(Rerun):
    """A re-run that numbers its inputs and records each break."""

    def __init__(self, data_dir: Path, report: Callable[[], None]) -> None:
        super().__init__(data_dir)
        self.step_no = 0
        self.breaks: list[Break] = []
        self._report = report
        # First: the queue observers read the number of the input they see.
        self.observers.append(self._count)

    def _count(self, _step: Step | None) -> None:
        self.step_no += 1
        if self.step_no == 1 or self.step_no % REPORT_EVERY == 0:
            self._report()

    def flag(self, cid: str, **sample: object) -> None:
        super().flag(cid, **sample)
        if cid == "E2":
            # Observers ran first: this input is the step just counted.
            raw = sample.get("symbols")
            symbols = frozenset(str(s) for s in raw) if isinstance(raw, (list, tuple, set, frozenset)) else frozenset()  # fmt: skip
            self.breaks.append(Break(self.step_no, self.ts, cid, symbols, dict(sample)))
        elif cid in ("E1", "E4"):
            # A hidden input (or the book at the end): no boundary is known
            # from the next input on.
            self.breaks.append(
                Break(self.step_no + 1, self.ts, cid, None, dict(sample))
            )

    def first_break(self, symbol: str | None) -> Break | None:
        hits = [
            b
            for b in self.breaks
            if b.symbols is None or symbol is None or symbol in b.symbols
        ]
        return min(hits, key=lambda b: b.step) if hits else None


def _data_dir(snapshot: Snapshot, into: Path) -> Path:
    """The snapshot's pinned files at their places in a private data dir."""
    snapshot.check_sources(set())
    for f, path in zip(snapshot.descriptor.files, snapshot.paths(), strict=True):
        target = into / f.name
        if path.suffix == ".zst" and target.suffix != ".zst":
            # A part compressed since the pin: readers pick zstd by suffix.
            target = target.with_name(target.name + ".zst")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.symlink_to(path.resolve())
    book = snapshot.directory / ENGINE_BOOK
    if book.is_file():
        (into / ENGINE_BOOK).symlink_to(book.resolve())
    return into


def _eligible(snapshot: Snapshot) -> None:
    """Refuse what the re-run cannot reproduce, with the earliest missing
    prerequisite's reason (a queue's is its re-run's)."""
    eligibility = (snapshot.descriptor.eligibility or {}).get("rerun")
    blocker = eligibility.blocker() if eligibility is not None else None
    if blocker is not None:
        reason, detail = blocker
        raise JobUnavailable(reason.value, detail)


def _run(snapshot: Snapshot, scratch: Path, report: Callable[[], None], observers: list[Callable[[Step], None]], holder: list[_Tracked] | None = None) -> _Tracked:  # fmt: skip
    data = _data_dir(snapshot, scratch / "data")
    tmp = scratch / "tmp"
    tmp.mkdir()
    r = _Tracked(data, report)
    if holder is not None:
        holder.append(r)
    r.observers.extend(observers)
    try:
        with mock.patch.object(tempfile, "tempdir", str(tmp)):
            r.run()
    except Unavailable as exc:
        raise JobUnavailable(Reason.RERUN_UNAVAILABLE.value, str(exc)) from exc
    return r


def _summary(r: _Tracked) -> dict[str, Any]:
    run_version, rerun_version = r.versions
    first = r.first_break(None)
    return {
        "verdict": "agree" if not any(r.counts[c] for c in CHECKS) else "differ",
        "checks": {c: {"count": r.counts[c], "samples": r.samples[c][:SAMPLES]} for c in CHECKS},  # fmt: skip
        "commands": sum(r.commands.values()),
        "first_divergence": None if first is None else _break(first),
        "diverged_at_end": sorted(r.diverged),
        "book": {"checked": r.book_checked, "reason": r.book_unchecked or None},
        "versions": {"run": run_version, "rerun": rerun_version},
        "restarts": r.restarts,
        "note": r.note(),
    }


def _break(b: Break) -> dict[str, Any]:
    return {
        "step": b.step,
        "ts": b.ts,
        "check": b.check,
        "symbols": None if b.symbols is None else sorted(b.symbols),
        "sample": b.sample,
    }


def rerun_job(snapshot: Snapshot, scratch: Path, report: Callable[[], None]) -> dict[str, Any]:  # fmt: skip
    """The ``rerun`` job's result."""
    _eligible(snapshot)
    return _summary(_run(snapshot, scratch, report, []))


class _Rows:
    """Records a queue observer's readings, one row per change it narrates."""

    def __init__(self, tracked: Callable[[], _Tracked], view: OrderQueue | LevelQueue | _Ladder, read: Callable[[Step], dict[str, Any]]) -> None:  # fmt: skip
        self.tracked = tracked
        self.view = view
        self.read = read
        self.rows: list[dict[str, Any]] = []

    def __call__(self, step: Step) -> None:
        seen = len(self.view.lines)
        self.view(step)
        for line in self.view.lines[seen:]:
            self.rows.append({"step": self.tracked().step_no, "ts": step.ts, "text": line, **self.read(step)})  # fmt: skip


def queue_job(snapshot: Snapshot, scratch: Path, report: Callable[[], None], options: dict[str, Any]) -> dict[str, Any]:  # fmt: skip
    """The ``queue`` job's result: an order's (``options.order``) or a
    level's (``options.symbol``, ``price_ticks``, ``side``) readings."""
    _eligible(snapshot)
    anonymise = bool(options.get("anonymise"))
    holder: list[_Tracked] = []

    def tracked() -> _Tracked:
        return holder[0]

    if options.get("order"):
        oq = OrderQueue(str(options["order"]), anonymise=anonymise)
        view: OrderQueue | LevelQueue | _Ladder = oq
        labels: list[Labels] = []

        def read(step: Step) -> dict[str, Any]:
            if not labels:
                labels.append(Labels(oq.gateway, anonymise))
            place = oq.place
            return {
                "position": place[0] if place else None,
                "of": place[1] if place else None,
                "ahead_qty": place[2] if place else None,
                "ahead": [
                    {
                        "order_id": (
                            None if anonymise else step.ids.to_live.get(rid, rid)
                        ),
                        "gateway": labels[0](gw),
                        "qty": qty,
                        "better_price": better,
                    }
                    for rid, gw, qty, better in oq.ahead
                ],
            }

    elif options.get("price_ticks") is None:
        lad = _Ladder(str(options["symbol"]), anonymise)
        view = lad

        def read(step: Step) -> dict[str, Any]:
            return {"book": lad.book}

    else:
        symbol = str(options["symbol"])
        decimals = next((s.tick_decimals for s in snapshot.descriptor.symbols if s.symbol == symbol), None)  # fmt: skip
        price = int(options["price_ticks"]) / 10 ** (decimals or 0)
        lq = LevelQueue(symbol, price, side=options.get("side"), anonymise=anonymise)
        view = lq
        level_labels = Labels(None, anonymise)

        def read(step: Step) -> dict[str, Any]:
            return {
                "orders": [
                    {
                        "order_id": (
                            None if anonymise else step.ids.to_live.get(rid, rid)
                        ),
                        "gateway": level_labels(gw),
                        "side": side,
                        "qty": qty,
                    }
                    for rid, gw, side, qty in lq.orders
                ]
            }

    rows = _Rows(tracked, view, read)
    run = _run(snapshot, scratch, report, [rows], holder)
    if isinstance(view, OrderQueue):
        if view.rid is None:
            raise JobUnavailable(UNKNOWN_ENTITY, f"order {view.target} is not in the trail")  # fmt: skip
        target: dict[str, Any] = {
            "order_id": view.live_id,
            "symbol": view.symbol,
            "side": view.side,
            "quantity": view.quantity,
            "price_ticks": view.price_ticks,
            "gateway": view.gateway,
        }
    elif isinstance(view, _Ladder):
        target = {"symbol": view.symbol, "ladder": True, "cut": view.cut}
    else:
        target = {"symbol": view.symbol, "price_ticks": int(options["price_ticks"]), "side": view.side}  # fmt: skip
    first = run.first_break(str(target["symbol"]))
    kept = [row for row in rows.rows if first is None or row["step"] < first.step]
    verdict = (
        None
        if isinstance(view, _Ladder)
        else view.render().rstrip("\n").splitlines()[-1]
    )
    return {
        "target": target,
        "rows": kept,
        "verdict": verdict if first is None else None,
        "validity": {
            "state": "exact" if first is None else "invalidated",
            "invalid_from": None if first is None else _break(first),
            "withheld": len(rows.rows) - len(kept),
        },
        "rerun": _summary(run),
    }


__all__ = [
    "CHECKS",
    "UNKNOWN_ENTITY",
    "Break",
    "JobUnavailable",
    "queue_job",
    "rerun_job",
]
