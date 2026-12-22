"""
GTC order persistence — save/load resting GTC and DAY orders across restarts.
Book stats persistence — save/load per-symbol last buy/sell prices and prev_close.

File format: JSON array of Order.to_dict() entries (GTC and DAY orders),
             each with the order's ``cum_notional_ticks`` beside them.
             JSON object keyed by symbol (book stats).
Orders with TIF=GTC or TIF=DAY and status NEW/PARTIAL are persisted. A
process restart is not itself a day boundary (see
docs-design/EduMatcher-Revised-Quote-Persistence.md §12-§13): DAY orders are
saved here the same as GTC ones, and are only discarded at restore time if
their business day has already passed (Engine._restore_gtc). True
end-of-day expiry remains driven by the scheduler's transition to CLOSED.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Iterator
from typing import Any

import json
import math
import os
import shutil
import tempfile
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

from edumatcher.engine.circuit_breaker import CircuitBreakerState
from edumatcher.models.clock import now_ns
from edumatcher.models.combo import ComboOrder, ComboStatus
from edumatcher.models.order import Order, OrderStatus, TIF
from edumatcher.models.price import from_ticks

log = logging.getLogger(__name__)


def atomic_write_text(path: Path, text: str | Iterable[str]) -> None:
    """Write *text* (a string, or its pieces in order) to *path* so a crash
    can never leave it truncated.

    ``Path.write_text`` truncates the target before writing, so an interrupted
    write leaves a partial file — and ``load_gtc_orders`` treats an unparseable
    file as an empty book, which silently discards every resting order. Writing
    to a temporary file in the same directory and renaming makes the
    replacement atomic: a reader sees either the whole previous file or the
    whole new one.

    This matters more now that the engine checkpoints periodically rather than
    only at shutdown: more writes means more windows in which to be killed.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp"
    )
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w") as handle:
            if isinstance(text, str):
                handle.write(text)
            else:
                handle.writelines(text)
            handle.flush()
            # fsync before the rename, or the rename can land while the data
            # is still only in the page cache.
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def load_and_bump_run_seq(path: Path) -> int:
    """Return the next durable engine-run sequence, persisting it first.

    Corruption is fatal. Continuing after a lost or malformed run-sequence
    file would reissue trade ids that downstream stores treat as durable.
    """
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            current = int(data["run_seq"])
        except Exception as exc:
            raise RuntimeError(f"Corrupt run-sequence file {path}: {exc}") from exc
    else:
        current = 0
    next_seq = current + 1
    if next_seq > 999_999:
        raise RuntimeError(f"Engine run sequence exhausted at {next_seq}")
    atomic_write_text(path, json.dumps({"run_seq": next_seq}, indent=2))
    return next_seq


def load_schedule_day(path: Path) -> str | None:
    """The schedule day (``YYYY-MM-DD``) ``schedule_day.json`` holds: the day
    of the engine's last scheduler-driven PRE_OPEN, so the session its
    resting DAY orders belong to (X62).

    ``None`` without a file, or for one that cannot be read (logged at
    CRITICAL, the file kept aside): the next dated PRE_OPEN then expires
    nothing, and the close ends the DAY orders as always.
    """
    if not path.exists():
        return None
    try:
        day = json.loads(path.read_text(encoding="utf-8"))["schedule_day"]
        datetime.strptime(day, "%Y-%m-%d")
    except Exception as exc:
        log.critical(
            "Cannot read the schedule day file %s: %s — a missed close will "
            "not expire the restored DAY orders; the file is kept as %s",
            path,
            exc,
            keep_corrupt_copy(path),
        )
        return None
    return str(day)


def save_gtc_orders(orders: list[Order], path: Path) -> None:
    """Serialize resting GTC and DAY orders to *path*.

    TIF=DAY orders are included alongside TIF=GTC: a process restart is not
    a day boundary, so a resting DAY order must survive it the same as a GTC
    order does. The distinction between a same-day and a stale DAY order is
    applied at restore time (Engine._restore_gtc), not here.
    """
    write_json(path, gtc_orders_payload(orders))


def gtc_orders_payload(orders: list[Order]) -> list[dict[str, Any]]:
    """What ``save_gtc_orders`` writes, as plain data that shares nothing
    with the live orders (a :class:`CheckpointWriter` serialises it on its
    own thread)."""
    return [
        {**o.to_dict(), "cum_notional_ticks": o.cum_notional_ticks}
        for o in orders
        if o.tif in (TIF.GTC, TIF.DAY)
        and o.status in (OrderStatus.NEW, OrderStatus.PARTIAL)
    ]


#: WP-HPL04: top-level entries the checkpoint writer serialises at a time,
#: and its pause between slices. One ``json.dumps`` holds the GIL for the
#: whole call (the C encoder, with ``indent`` too), so the engine loop's
#: dispatches waited behind a whole checkpoint, up to ~110 ms (wp17 soak).
#: A slice of 100 orders takes ~0.3 ms; a real sleep, not ``sleep(0)``,
#: lets the loop in, since the writer would otherwise take the GIL straight
#: back. 9,000 orders then take ~0.5 s of writer time, well inside the
#: checkpoint interval.
SLICE_ENTRIES = 100
SLICE_PAUSE_SEC = 0.001


def write_json(
    path: Path, payload: Any, pause: Callable[[], None] | None = None
) -> None:
    """*payload* as indented JSON, atomically; with *pause*, serialised in
    slices with ``pause()`` between them (:func:`json_slices`)."""
    if pause is None:
        atomic_write_text(path, json.dumps(payload, indent=2))
    else:
        atomic_write_text(path, json_slices(payload, pause))


def json_slices(payload: Any, pause: Callable[[], None]) -> Iterator[str]:
    """The text of ``json.dumps(payload, indent=2)`` in pieces, built from
    slices of :data:`SLICE_ENTRIES` top-level entries of a list or dict, with
    ``pause()`` between slices.

    A slice dumped with ``indent=2`` is already indented as one level inside
    the whole, so its text between the opening and closing bracket lines is
    the whole's text for those entries. The pieces go to the file as they
    come: joining ~6 MB first, and writing it in one call, held the GIL for
    ~20 ms more.
    """
    items: list[Any] = []
    brackets = "[]"
    if isinstance(payload, dict):
        items, brackets = list(payload.items()), "{}"
    elif isinstance(payload, list):
        items = payload
    if not items:
        yield json.dumps(payload, indent=2)
        return
    yield f"{brackets[0]}\n"
    for start in range(0, len(items), SLICE_ENTRIES):
        if start:
            pause()
            yield ",\n"
        part = items[start : start + SLICE_ENTRIES]
        text = json.dumps(dict(part) if brackets == "{}" else part, indent=2)
        yield text[2:-2]  # without "[\n" and "\n]"
    yield f"\n{brackets[1]}"


class CheckpointWriter:
    """Writes the engine's periodic checkpoint off its loop (WP-HPL02).

    The loop takes the snapshot -- plain data from the ``*_payload``
    functions, nothing shared with the live book -- and hands it to
    :meth:`submit`; one thread serialises, writes and fsyncs it. On a busy disk that took the
    loop up to 632 ms every 5 s (wp15 soak). It serialises in slices with a
    pause between them (WP-HPL04), so it never holds the GIL for long.

    Only the newest version of each file waits: one submitted while another
    is being written replaces any older one still pending, so the files never
    go backwards and nothing queues up behind a slow disk. A submit of some
    files leaves the others pending (WP-HPL05: a halt change sends
    ``book_stats.json`` alone, and must not drop pending orders). A failed write is
    logged and counted, and the previous files stay intact (the writes are
    atomic), as before.
    """

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._pending: dict[Path, Any] | None = None
        self._busy = False
        self._closed = False
        #: How long the last successful write took, in ms.
        self.write_ms = 0.0
        #: Failed writes since start; the loop reports the increase.
        self.errors = 0
        self._pause = lambda: time.sleep(SLICE_PAUSE_SEC)
        self._thread = threading.Thread(
            target=self._run, name="engine-checkpoint", daemon=True
        )
        self._thread.start()

    def submit(self, files: list[tuple[Path, Any]]) -> None:
        """Write each (path, payload) in order, as soon as the thread is free."""
        with self._cond:
            if self._closed:
                raise RuntimeError("checkpoint writer is closed")
            self._pending = {**(self._pending or {}), **dict(files)}
            self._cond.notify_all()

    def drain(self) -> None:
        """Wait until everything submitted so far is on disk (or failed)."""
        with self._cond:
            while self._pending is not None or self._busy:
                self._cond.wait()

    def close(self) -> None:
        """Write what is pending, then stop the thread."""
        with self._cond:
            self._closed = True
            self._cond.notify_all()
        self._thread.join()

    def _run(self) -> None:
        while True:
            with self._cond:
                while self._pending is None and not self._closed:
                    self._cond.wait()
                if self._pending is None:
                    return  # closed, nothing left to write
                files, self._pending = list(self._pending.items()), None
                self._busy = True
            started = time.perf_counter()
            try:
                for path, payload in files:
                    write_json(path, payload, pause=self._pause)
            except Exception as exc:
                self.errors += 1
                log.error("Checkpoint failed: %s", exc)
            else:
                self.write_ms = (time.perf_counter() - started) * 1000.0
            finally:
                with self._cond:
                    self._busy = False
                    self._cond.notify_all()


def keep_corrupt_copy(path: Path) -> Path:
    """Copy an unreadable persistence file aside before the engine overwrites it.

    The engine's first checkpoint rewrites ``path`` seconds after startup, so
    whatever could not be restored would otherwise be lost for good. The copy
    is ``<name>.corrupt-<UTC timestamp>`` beside it. A failed copy raises: the
    engine then does not start, rather than start and destroy the evidence.
    """
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    copy = path.with_name(f"{path.name}.corrupt-{stamp}")
    shutil.copy2(path, copy)
    return copy


_MAX_TS_NS = 2**63 - 1  # datetime.fromtimestamp overflows far above this


def _is_tick(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _check(ok: bool, field: str, value: Any) -> None:
    if not ok:
        raise ValueError(f"bad {field}: {value!r}")


def _checked_order(o: Order) -> Order:
    """Refuse an order whose fields the restore uses before (or without) the
    book's guard: ``from_dict`` copies values as they are, unchecked."""
    for name in ("id", "symbol", "gateway_id"):
        _check(isinstance(getattr(o, name), str), name, getattr(o, name))
    for name in ("oco_group_id", "quote_id"):
        value = getattr(o, name)
        _check(value is None or isinstance(value, str), name, value)
    for name in ("price_ticks", "stop_price_ticks"):
        value = getattr(o, name)
        _check(value is None or _is_tick(value), name, value)
    _check(_is_tick(o.quantity) and o.quantity > 0, "quantity", o.quantity)
    _check(
        _is_tick(o.remaining_qty) and 0 < o.remaining_qty <= o.quantity,
        "remaining_qty",
        o.remaining_qty,
    )
    _check(_is_tick(o.ts_ns) and 0 <= o.ts_ns <= _MAX_TS_NS, "ts_ns", o.ts_ns)
    _check(_is_tick(o.arrival_seq), "arrival_seq", o.arrival_seq)
    return o


def _checked_combo(c: ComboOrder) -> ComboOrder:
    """As :func:`_checked_order`, for the fields the restore reads off a combo."""
    _check(
        _is_tick(c.timestamp) and 0 <= c.timestamp <= _MAX_TS_NS,
        "timestamp",
        c.timestamp,
    )
    ids: Any = c.child_order_ids  # as the file had it, whatever the annotation
    _check(
        isinstance(ids, list) and all(isinstance(i, str) for i in ids),
        "child_order_ids",
        ids,
    )
    return c


def load_gtc_orders(path: Path) -> list[Order]:
    """
    Load previously persisted GTC and DAY orders.

    - Returns an empty list if the file does not exist.
    - Returns an empty list if the file cannot be parsed as a JSON array
      (truncated, binary garbage, wrong root type).
    - Individual corrupt entries (unparseable, or a field of the wrong type
      or range, see :func:`_checked_order`) are logged at CRITICAL level and
      skipped; the remaining valid orders are still returned so the engine
      can start.
    - Either way the file is first copied aside by :func:`keep_corrupt_copy`,
      since the engine's first checkpoint overwrites it.
    """
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text())
    except Exception as exc:
        log.critical(
            "Cannot parse GTC orders file %s: %s — none restored; the file is kept as %s",
            path,
            exc,
            keep_corrupt_copy(path),
        )
        return []
    if not isinstance(data, list):
        log.critical(
            "GTC orders file %s has unexpected root type %s — expected list; "
            "none restored; the file is kept as %s",
            path,
            type(data).__name__,
            keep_corrupt_copy(path),
        )
        return []
    orders: list[Order] = []
    kept: Path | None = None
    for idx, d in enumerate(data):
        try:
            orders.append(_checked_order(Order.from_dict(d)))
        except Exception as exc:
            order_id = (
                d.get("id", "<unknown>") if isinstance(d, dict) else "<not a dict>"
            )
            if kept is None:
                kept = keep_corrupt_copy(path)
            log.critical(
                "Skipping corrupt GTC order at index %d (id=%r): %s — "
                "the original file is kept as %s",
                idx,
                order_id,
                exc,
                kept,
            )
    return orders


# ---------------------------------------------------------------------------
# Book statistics
# ---------------------------------------------------------------------------


def save_book_stats(
    books: dict[str, Any],  # dict[symbol, OrderBook]
    breakers: dict[str, CircuitBreakerState],
    path: Path,
    halts: dict[str, dict[str, str]] | None = None,
    *,
    collars: dict[str, Any] | None = None,  # dict[symbol, CollarConfig]
    close_prints: dict[str, int] | None = None,
) -> None:
    """Persist per-symbol last_buy_price / last_sell_price / prev_close, and
    each circuit breaker's reference window (``cb_window``: when it was
    saved, its trades in ticks, its reference), so a restart the same day
    goes on with the reference the market had. Each of *collars* gives its
    static band's reference (``collar``: when it was saved, the reference in
    ticks) for the same reason (X58), and, for a symbol whose closing
    backstop printed nothing, that print (``close_print``, ticks; X87).

    *halts* maps each halted symbol to its ``level`` and ``source``
    (``halt``), so a restart can tell an operator's halt, which it keeps,
    from a breaker's, which it ends (L021). A halted symbol without a book
    gets an entry of its own."""
    write_json(
        path,
        book_stats_payload(
            books, breakers, halts, collars=collars, close_prints=close_prints
        ),
    )


def book_stats_payload(
    books: dict[str, Any],  # dict[symbol, OrderBook]
    breakers: dict[str, CircuitBreakerState],
    halts: dict[str, dict[str, str]] | None = None,
    *,
    collars: dict[str, Any] | None = None,  # dict[symbol, CollarConfig]
    close_prints: dict[str, int] | None = None,
) -> dict[str, dict[str, Any]]:
    """What ``save_book_stats`` writes, as plain data (see
    :func:`gtc_orders_payload`)."""
    saved_ns = now_ns()
    stats: dict[str, dict[str, Any]] = {}
    for symbol, book in books.items():
        prev_close = (
            from_ticks(book.last_trade_price, symbol)
            if book.last_trade_price is not None
            else None
        )
        # Persist last buy/sell as *display* floats (not raw ticks) so the
        # load path — which does to_ticks(float(...)) — round-trips exactly.
        # Writing raw ticks here caused #2: to_ticks re-multiplied by
        # 10^tick_decimals, inflating references 10^N× on restart.
        stats[symbol] = {
            "last_buy_price": (
                from_ticks(book.last_buy_price, symbol)
                if book.last_buy_price is not None
                else None
            ),
            "last_sell_price": (
                from_ticks(book.last_sell_price, symbol)
                if book.last_sell_price is not None
                else None
            ),
            "prev_close": prev_close,
            # The trade that made prev_close: a stop already breached on
            # entry after a restart names it (X56).
            "last_trade_id": book.last_trade_id,
        }
        cb = breakers.get(symbol)
        if cb is not None:
            stats[symbol]["cb_window"] = {
                "saved_ns": saved_ns,
                "trades": [[ts, price] for ts, price in cb.trade_history],
                "reference_price": cb.reference_price,
            }
        collar = (collars or {}).get(symbol)
        if collar is not None:
            stats[symbol]["collar"] = {
                "saved_ns": saved_ns,
                "reference_price": collar.reference_price,
            }
            close_print = (close_prints or {}).get(symbol)
            if close_print is not None:
                stats[symbol]["collar"]["close_print"] = close_print
    for symbol, halt in (halts or {}).items():
        entry = stats.setdefault(symbol, {k: None for k in _PRICE_KEYS})
        entry["halt"] = dict(halt)
    return stats


_PRICE_KEYS = ("last_buy_price", "last_sell_price", "prev_close")


def _is_price(value: Any) -> bool:
    """A display price as ``save_book_stats`` writes it: a positive finite
    number (``bool`` is an ``int`` to Python, not a price)."""
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value > 0
    )


def _is_trade_id(value: Any) -> bool:
    """``last_trade_id`` as ``save_book_stats`` writes it: null or a trade id
    (``<run_seq>-<counter>``)."""
    return value is None or (isinstance(value, str) and 0 < len(value) <= 64)


def _is_cb_window(window: Any) -> bool:
    """``cb_window`` as ``save_book_stats`` writes it: ``saved_ns``, the
    ``trades`` as ``[ts_ns, price_ticks]`` pairs, ``reference_price`` in
    ticks or null."""
    if not isinstance(window, dict):
        return False
    trades = window.get("trades")
    reference = window.get("reference_price")
    return (
        _is_tick(window.get("saved_ns"))
        and isinstance(trades, list)
        and all(
            isinstance(t, list) and len(t) == 2 and all(_is_tick(v) for v in t)
            for t in trades
        )
        and (reference is None or _is_tick(reference))
    )


def _is_collar(collar: Any) -> bool:
    """``collar`` as ``save_book_stats`` writes it: ``saved_ns``, the static
    band's ``reference_price`` in ticks, and an optional ``close_print`` in
    ticks."""
    close_print = collar.get("close_print") if isinstance(collar, dict) else None
    return (
        isinstance(collar, dict)
        and _is_tick(collar.get("saved_ns"))
        and _is_tick(collar.get("reference_price"))
        and collar["reference_price"] > 0
        and (close_print is None or (_is_tick(close_print) and close_print > 0))
    )


def _is_halt(halt: Any) -> bool:
    """``halt`` as ``save_book_stats`` writes it: a ``level`` name and the
    ``source`` that put the symbol into the halt."""
    return (
        isinstance(halt, dict)
        and isinstance(halt.get("level"), str)
        and 0 < len(halt["level"]) <= 32
        and halt.get("source") in ("CB", "ADMIN")
    )


def load_book_stats(path: Path) -> tuple[dict[str, dict[str, Any]], int]:
    """
    Load persisted book statistics: ``(stats, failed)``.

    ``stats`` maps symbol to the entry ``save_book_stats`` wrote:

    - ``last_buy_price``, ``last_sell_price``, ``prev_close``: display price
      (positive finite number) or null; a missing key is null.
    - ``last_trade_id``: the id of the trade that made ``prev_close``, or
      null; a missing key is null.
    - ``cb_window`` (only for a symbol with a breaker): ``saved_ns`` (int),
      ``trades`` (list of ``[ts_ns, price_ticks]`` int pairs),
      ``reference_price`` (ticks or null).
    - ``collar`` (only for a collared symbol): ``saved_ns`` (int), the
      static band's ``reference_price`` (ticks) and, for a symbol whose
      closing backstop printed nothing, ``close_print`` (ticks; X87).
    - ``halt`` (only for a halted symbol): ``level`` (string) and ``source``
      (``CB`` or ``ADMIN``).

    Per-entry policy, so that file *content* can never stop the engine:

    - No file: ``({}, 0)``.
    - Unparseable, or a root that is not an object: ``({}, 1)``.
    - An entry that is not an object, or has a bad price or trade id: the
      symbol is skipped (its book starts from the config seed).
    - A bad ``cb_window``: only the window is dropped; the breaker is then
      seeded from the last price, as on a new day.
    - A bad ``halt``: only the halt is dropped; the symbol starts tradable.
    - A bad ``collar``: only the collar is dropped; its reference is then
      resolved from the last price, as on a new day.

    Each failure is logged at CRITICAL and counted in ``failed`` (one per
    symbol), which ``system.startup_recovery`` reports as
    ``failed_book_stats``. Either way the file is first copied aside by
    :func:`keep_corrupt_copy`, since the engine's first checkpoint
    overwrites it.
    """
    if not path.exists():
        return {}, 0
    try:
        data = json.loads(path.read_text())
    except Exception as exc:
        log.critical(
            "Cannot parse book statistics file %s: %s — none restored; "
            "the file is kept as %s",
            path,
            exc,
            keep_corrupt_copy(path),
        )
        return {}, 1
    if not isinstance(data, dict):
        log.critical(
            "Book statistics file %s has unexpected root type %s — expected "
            "object; none restored; the file is kept as %s",
            path,
            type(data).__name__,
            keep_corrupt_copy(path),
        )
        return {}, 1
    stats: dict[str, dict[str, Any]] = {}
    failed = 0
    kept: Path | None = None
    for symbol, entry in data.items():
        prices_ok = (
            isinstance(entry, dict)
            and all(
                entry.get(k) is None or _is_price(entry.get(k)) for k in _PRICE_KEYS
            )
            and _is_trade_id(entry.get("last_trade_id"))
        )
        if prices_ok and "halt" in entry and not _is_halt(entry["halt"]):
            failed += 1
            if kept is None:
                kept = keep_corrupt_copy(path)
            entry = {k: v for k, v in entry.items() if k != "halt"}
            log.critical(
                "Dropping corrupt halt state for %s — the symbol starts "
                "tradable; the original file is kept as %s",
                symbol,
                kept,
            )
        if prices_ok and "collar" in entry and not _is_collar(entry["collar"]):
            failed += 1
            if kept is None:
                kept = keep_corrupt_copy(path)
            entry = {k: v for k, v in entry.items() if k != "collar"}
            log.critical(
                "Dropping corrupt collar reference for %s — it is resolved from "
                "the last price; the original file is kept as %s",
                symbol,
                kept,
            )
        window_ok = prices_ok and (
            "cb_window" not in entry or _is_cb_window(entry["cb_window"])
        )
        if window_ok:
            stats[symbol] = entry
            continue
        failed += 1
        if kept is None:
            kept = keep_corrupt_copy(path)
        if not prices_ok:
            log.critical(
                "Skipping corrupt book statistics for %s — the original file is kept as %s",
                symbol,
                kept,
            )
        else:
            stats[symbol] = {k: v for k, v in entry.items() if k != "cb_window"}
            log.critical(
                "Dropping corrupt circuit-breaker window for %s — the breaker "
                "starts from the last price; the original file is kept as %s",
                symbol,
                kept,
            )
    return stats, failed


# ---------------------------------------------------------------------------
# Combo-order persistence
# ---------------------------------------------------------------------------


def save_gtc_combos(combos: list[ComboOrder], path: Path) -> None:
    """Persist resting combos (GTC or DAY) that are still PENDING or
    PARTIALLY_MATCHED; their DAY legs persist as orders, so the parent must."""
    write_json(path, gtc_combos_payload(combos))


def gtc_combos_payload(combos: list[ComboOrder]) -> list[dict[str, Any]]:
    """What ``save_gtc_combos`` writes, as plain data (see
    :func:`gtc_orders_payload`)."""
    return [
        c.to_dict()
        for c in combos
        if c.status
        in (
            ComboStatus.PENDING,
            ComboStatus.PARTIALLY_MATCHED,
        )
    ]


def load_gtc_combos(path: Path) -> list[ComboOrder]:
    """
    Load previously persisted GTC combos.

    - Returns an empty list if the file does not exist or is unparseable.
    - Individual corrupt entries (see :func:`_checked_combo`) are logged at
      CRITICAL level and skipped.
    - Either way the file is first copied aside by :func:`keep_corrupt_copy`.
    """
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text())
    except Exception as exc:
        log.critical(
            "Cannot parse GTC combos file %s: %s — none restored; the file is kept as %s",
            path,
            exc,
            keep_corrupt_copy(path),
        )
        return []
    if not isinstance(data, list):
        log.critical(
            "GTC combos file %s has unexpected root type %s — expected list; "
            "none restored; the file is kept as %s",
            path,
            type(data).__name__,
            keep_corrupt_copy(path),
        )
        return []
    combos: list[ComboOrder] = []
    kept: Path | None = None
    for idx, d in enumerate(data):
        try:
            combos.append(_checked_combo(ComboOrder.from_dict(d)))
        except Exception as exc:
            combo_id = (
                d.get("id", "<unknown>") if isinstance(d, dict) else "<not a dict>"
            )
            if kept is None:
                kept = keep_corrupt_copy(path)
            log.critical(
                "Skipping corrupt GTC combo at index %d (id=%r): %s — "
                "the original file is kept as %s",
                idx,
                combo_id,
                exc,
                kept,
            )
    return combos
