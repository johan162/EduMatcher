"""tools/sim_forensics checks E (re-run the audit's commands through an engine).

The "live run" here is a real Engine driven by the test, whose every
published message is written to audit.log the way pm-audit writes it, with
each command echoed first, as Engine._echo_command does. The checks must find
that recording consistent; each failure test then edits one line of it.
"""

from __future__ import annotations

import json
import time
from collections import deque
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest import mock

import pytest

import edumatcher.engine.main as engine_main
from edumatcher.config_artifact import decode as decode_artifact
from edumatcher.config_deploy import deploy, resolve_example
from edumatcher.models.message import decode
from edumatcher.models.order import OrderType, Side
from edumatcher.models.trade import reset_trade_ids_for_tests, set_run_seq
from edumatcher.models.participant import DisconnectBehaviour
from tests.engine_harness import order_payload
from tests.sim_forensics_world import OpenDataset, opener
from edumatcher.sim_forensics import checks  # noqa: F401,E402  (registers the checks)
from edumatcher.sim_forensics.audit import audit_files, run_config_text  # noqa: E402
from edumatcher.sim_forensics.checks.rerun import (  # noqa: E402
    _compare,
    _Ids,
    BREAKER_TIMER,
    _Sink,
    apply,
    fresh_engine,
    inputs,
    live_clock,
)
from edumatcher.sim_forensics.registry import REGISTRY, run_checks  # noqa: E402

E = ["E1", "E2", "E4"]


@pytest.fixture
def open_ds() -> Iterator[OpenDataset]:
    yield from opener()


class Recorder:
    """The engine's PUB socket during the recorded run: audit lines out."""

    def __init__(self) -> None:
        self.lines: list[str] = []
        self.n = 0
        self.chain: str | None = None
        self.unit_chain: str | None = None
        #: The command being handled. With :attr:`causes` on, the engine's
        #: output names it as its ``cause=``, as the real CausalPublisher's
        #: envelope does; off by default so the E checks' recordings, and the
        #: recorders deriving from this one, keep their shape.
        self.cause: str | None = None
        self.causes = False

    def _line(
        self, topic: str, msg: str, chain: str, payload: Any, cause: str | None = None
    ) -> None:
        caused = f" cause={cause}" if cause else ""
        self.lines.append(
            f"[2026-10-24T07:00:00.000+00:00] [{topic}] "
            f"[seq={self.n} msg={msg}{caused} chain={chain}] {json.dumps(payload)}\n"
        )

    def _msg(self) -> str:
        self.n += 1
        return f"{self.n:026d}"

    def send_multipart(self, frames: list[bytes]) -> None:
        topic, payload = decode(frames)
        msg = self._msg()
        if self.unit_chain == "":
            self.unit_chain = msg
        chain = self.chain or self.unit_chain or msg
        if self.causes:
            self._line(topic, msg, chain, payload, self.cause)
        else:
            self._line(topic, msg, chain, payload)

    def send_with_envelope(self, frames: list[bytes], envelope: bytes) -> None:
        pass

    def set_cause(self, envelope: object | None) -> None:
        pass

    def clear_cause(self) -> None:
        pass

    def begin_unit(self) -> None:
        """Messages until end_unit share the first one's chain, as the
        real CausalPublisher's do."""
        self.unit_chain = ""

    def end_unit(self) -> None:
        self.unit_chain = None

    def close(self) -> None:
        pass

    def command(self, engine: Any, topic: str, payload: dict[str, Any]) -> None:
        msg = self._msg()
        self._line(topic, msg, msg, payload)
        self.chain = msg
        self.cause = msg
        engine._dispatch_pull_message(topic, payload)
        self.chain = None
        self.cause = None


def record(
    data: Path,
    silent: str | None = None,
    run_seq: int = 1,
    restart: bool = False,
    cancels: bool = False,
    shutdown: bool = True,
) -> Path:
    """A short run on the s1-basic example: seeds, connects, a crossing buy
    against the seed ask, a resting sell, a cancel, an MM quote, an OCO.

    With *cancels*, the engine's output carries ``cause=`` and the run goes
    on to cancel the OCO (``order.oco_cancel``) and the quote
    (``quote.cancel``) by request, then asks to cancel the buy it has already
    filled, which the engine refuses with ``ORDER_NOT_FOUND``.

    The run ends with the engine's shutdown, which persists the book and
    publishes the ``EOD`` checkpoints; with *shutdown* off it is still running
    when the trail ends, and ``gtc_orders.json`` holds its resting book.

    With *restart*, the engine then shuts down (persisting its book), a new
    one starts from those files as the next run, the gateways reconnect and
    the crossing buy is sent again.

    The config is deployed outside *data*: the checks take it from the
    audit's system.startup, as a run's own ref_data/ may be gone."""
    data.mkdir(parents=True)
    artifact = data.parent / "deployed" / "engine_config.json"
    compiled = deploy(resolve_example("s1-basic"), artifact)
    seed = compiled.engine.symbols["AAPL"].market_maker_quotes[0]
    ask = seed.ask_price_ticks / 100
    rec = Recorder()
    rec.causes = cancels

    def files() -> Any:
        return mock.patch.multiple(
            engine_main,
            GTC_ORDERS_FILE=data / "gtc_orders.json",
            GTC_COMBOS_FILE=data / "gtc_combos.json",
            BOOK_STATS_FILE=data / "book_stats.json",
            SCHEDULE_DAY_FILE=data / "schedule_day.json",
        )

    def start(run: int) -> engine_main.Engine:
        reset_trade_ids_for_tests()
        set_run_seq(run)
        with (
            mock.patch.object(
                engine_main,
                "_deployed_config",
                lambda: (compiled.engine, artifact.read_text(encoding="utf-8")),
            ),
            mock.patch.object(engine_main, "make_puller", lambda _: Recorder()),
            mock.patch.object(engine_main, "make_publisher", lambda _: rec),
            files(),
        ):
            engine = engine_main.Engine(config_path=None)
            engine._startup(run)
        for gw in ("TRADER01", "TRADER02", "MM01"):
            rec.command(engine, "system.gateway_connect", {"gateway_id": gw})
        return engine

    engine = start(run_seq)
    buy = order_payload(Side.BUY, OrderType.LIMIT, 10, "TRADER01", price=ask)
    rec.command(engine, "order.new", buy)
    rest = order_payload(Side.SELL, OrderType.LIMIT, 5, "TRADER02", price=ask + 5)
    rec.command(engine, "order.new", rest)
    rec.command(
        engine, "order.cancel", {"order_id": rest["id"], "gateway_id": "TRADER02"}
    )
    rec.command(
        engine,
        "quote.new",
        {
            "gateway_id": "MM01",
            "symbol": "AAPL",
            "tick_decimals": 2,
            "bid_price_ticks": seed.bid_price_ticks - 10,
            "bid_qty": 100,
            "ask_price_ticks": seed.ask_price_ticks + 10,
            "ask_qty": 100,
            "tif": "DAY",
            "quote_id": "Q1",
        },
    )
    rec.command(
        engine,
        "order.oco",
        {
            "oco_id": "K1",
            "gateway_id": "TRADER01",
            "symbol": "AAPL",
            "quantity": 5,
            "tif": "DAY",
            "tick_decimals": 2,
            "leg1": {
                "side": "SELL",
                "order_type": "LIMIT",
                "price_ticks": seed.ask_price_ticks + 500,
            },
            "leg2": {
                "side": "SELL",
                "order_type": "STOP",
                "stop_price_ticks": seed.bid_price_ticks - 500,
            },
        },
    )
    if cancels:
        rec.command(
            engine, "order.oco_cancel", {"oco_id": "K1", "gateway_id": "TRADER01"}
        )
        rec.command(engine, "quote.cancel", {"gateway_id": "MM01", "symbol": "AAPL"})
        rec.command(
            engine, "order.cancel", {"order_id": buy["id"], "gateway_id": "TRADER01"}
        )
    if silent is not None:
        # The gateway stopped sending heartbeats: the engine disconnects it by
        # its own timer, with no command behind it.
        session = engine._sessions[silent]
        session.disconnect_behaviour = DisconnectBehaviour.CANCEL_ALL
        session.heartbeat_interval_sec = 1
        session.last_heartbeat = time.monotonic() - 100
        engine._next_silence_check = 0.0
        engine._expire_silent_gateways()
    if restart:
        with files():
            engine._shutdown()
        engine = start(run_seq + 1)
        buy = order_payload(Side.BUY, OrderType.LIMIT, 10, "TRADER01", price=ask)
        rec.command(engine, "order.new", buy)
    if shutdown:
        with files():
            engine._shutdown()
    else:
        resting = [
            o.to_dict() for b in engine.books.values() for o in b.resting_orders()
        ]
        (data / "gtc_orders.json").write_text(json.dumps(resting))
    (data / "audit.log").write_text("".join(rec.lines))
    return data


def edit(data: Path, find: str, change: Any) -> None:
    """Rewrite the first audit line containing *find* with *change*."""
    path = data / "audit.log"
    lines = path.read_text().splitlines(keepends=True)
    i = next(k for k, ln in enumerate(lines) if find in ln)
    lines[i : i + 1] = change(lines[i])
    path.write_text("".join(lines))


def statuses(open_ds: OpenDataset, data: Path) -> dict[str, tuple[str, int]]:
    results = run_checks(open_ds(data), [REGISTRY[i] for i in E], 10)
    return {r.check.id: (r.status, r.violations) for r in results}


def test_every_e_check_passes_on_a_recorded_run(
    tmp_path: Path, open_ds: OpenDataset
) -> None:
    # The slow E5-E7: tests/test_sim_forensics_differential.py.
    assert sorted(i for i in REGISTRY if i[0] == "E" and not REGISTRY[i].slow) == E
    data = record(tmp_path / "data")
    assert not (data / "ref_data").exists()  # the config comes from the audit
    assert statuses(open_ds, data) == {i: ("PASS", 0) for i in E}
    note = REGISTRY["E1"].fn(open_ds(data)).note
    assert note.startswith("8 commands (")


def test_a_silent_gateway_expiry_is_reproduced_not_hidden(
    tmp_path: Path, open_ds: OpenDataset
) -> None:
    from edumatcher.sim_forensics.checks.rerun import HEARTBEAT_TIMER, _rerun

    data = record(tmp_path / "data", silent="TRADER02")
    ds = open_ds(data)
    assert statuses(open_ds, data) == {i: ("PASS", 0) for i in E}
    assert _rerun(ds).commands[HEARTBEAT_TIMER] == 1


def test_e2_finds_a_cancel_the_timeout_would_not_publish(
    tmp_path: Path, open_ds: OpenDataset
) -> None:
    data = record(tmp_path / "data", silent="TRADER01")
    edit(data, "[order.cancelled.TRADER01]", lambda ln: [])
    results = {r.check.id: r for r in run_checks(open_ds(data), [REGISTRY["E2"]], 10)}
    assert results["E2"].violations >= 1


def test_e2_finds_an_output_the_engine_would_not_publish(
    tmp_path: Path, open_ds: OpenDataset
) -> None:
    data = record(tmp_path / "data")
    edit(
        data,
        "[trade.executed]",
        lambda ln: [ln.replace('"quantity": 10', '"quantity": 9')],
    )
    out = REGISTRY["E2"].fn(open_ds(data))
    assert out.violations == 1
    assert out.samples[0]["diffs"] == ["trade.executed.quantity: 10 != 9"]


def test_e1_finds_a_state_change_no_command_caused(
    tmp_path: Path, open_ds: OpenDataset
) -> None:
    """A cancel published outside any command's chain: a hidden input."""
    data = record(tmp_path / "data")
    edit(
        data,
        "[order.oco]",
        lambda ln: [
            "[2026-10-24T07:00:00.000+00:00] [order.cancelled.TRADER02] "
            '[seq=1 msg=X chain=X] {"order_id": "x", "symbol": "AAPL"}\n',
            ln,
        ],
    )
    assert statuses(open_ds, data) == {
        "E1": ("FAIL", 1),
        "E2": ("PASS", 0),
        "E4": ("PASS", 0),
    }


def test_e4_finds_a_persisted_book_the_rerun_does_not_end_with(
    tmp_path: Path, open_ds: OpenDataset
) -> None:
    data = record(tmp_path / "data")
    path = data / "gtc_orders.json"
    orders = json.loads(path.read_text())
    orders[0]["remaining_qty"] += 1
    path.write_text(json.dumps(orders))
    out = REGISTRY["E4"].fn(open_ds(data))
    assert [(s["persisted"], s["rerun"]) for s in out.samples] == [
        (orders[0]["remaining_qty"], orders[0]["remaining_qty"] - 1)
    ]


def test_the_rerun_engine_trades_on_the_live_clock(tmp_path: Path) -> None:
    """The breaker's reference window counts trades by their ts_ns: a re-run
    on its own clock (hours in minutes) halted where the live run did not
    (2026-10-29 run: 24 halts)."""
    data = record(tmp_path / "data")
    files = audit_files(data)
    config = decode_artifact(run_config_text(files)).engine
    live_ts: list[int] = []
    rerun_ts: list[int] = []
    reset_trade_ids_for_tests()
    set_run_seq(1)
    sink = _Sink()
    with live_clock(files) as clock:
        engine = fresh_engine(config, sink, tmp_path / "empty")
        sink.take()
        for topic, _chain, payload, live, _ts in inputs(files):
            if topic is None or topic == "startup" or topic.startswith("book."):
                continue
            clock.follow(live)
            apply(engine, topic, payload)
            live_ts += [p["ts_ns"] for t, p in live if t == "trade.executed"]
            rerun_ts += [p["ts_ns"] for t, p in sink.take() if t == "trade.executed"]
    assert live_ts and rerun_ts == live_ts


def test_each_print_of_an_input_keeps_its_own_live_stamp(tmp_path: Path) -> None:
    """A session transition uncrosses every book in 0.6 s, each print stamped
    when it was made; the 300 s breaker window is cut by those stamps, so a
    print 0.4 s after the input's first falls out of the window 0.4 s later
    (2026-11-08 IR: reference 207.7 for 207.69)."""
    data = record(tmp_path / "data")
    files = audit_files(data)
    config = decode_artifact(run_config_text(files)).engine
    seed = config.symbols["AAPL"].market_maker_quotes[0]
    ask = seed.ask_price_ticks / 100
    reset_trade_ids_for_tests()
    set_run_seq(1)
    sink = _Sink()
    with live_clock(files) as clock:
        engine = fresh_engine(config, sink, tmp_path / "empty")
        apply(engine, "system.gateway_connect", {"gateway_id": "TRADER01"})
        apply(engine, "system.gateway_connect", {"gateway_id": "TRADER02"})
        for i in range(3):
            sell = order_payload(Side.SELL, OrderType.LIMIT, 5, "TRADER02", price=ask)
            apply(engine, "order.new", sell)
        sink.take()
        stamps = [clock.ns + 1_000_000 * (i + 1) for i in range(20)]
        clock.trade_stamps = {"AAPL": deque(stamps)}
        # The seed ask first, then the three resting sells.
        qty = seed.ask_qty + 15
        buy = order_payload(Side.BUY, OrderType.LIMIT, qty, "TRADER01", price=ask + 5)
        apply(engine, "order.new", buy)
        prints = [p["ts_ns"] for t, p in sink.take() if t == "trade.executed"]
    assert len(prints) > 1 and prints == stamps[: len(prints)]


def test_the_rerun_engine_accepts_on_the_live_clock(tmp_path: Path) -> None:
    """S37: an input that trades nothing runs on the time the live engine
    stamped it with (its ack), not on the last trade's -- a DAY order's
    business day and a breaker's window are read off that clock."""
    data = record(tmp_path / "data")
    files = audit_files(data)
    config = decode_artifact(run_config_text(files)).engine
    live_ts: list[int] = []
    rerun_ts: list[int] = []
    quiet = 0  # acks of inputs that traded nothing
    reset_trade_ids_for_tests()
    set_run_seq(1)
    sink = _Sink()
    with live_clock(files) as clock:
        engine = fresh_engine(config, sink, tmp_path / "empty")
        sink.take()
        for topic, _chain, payload, live, _ts in inputs(files):
            if topic is None or topic == "startup" or topic.startswith("book."):
                continue
            clock.follow(live)
            apply(engine, topic, payload)
            acks = [p["ts_ns"] for t, p in live if t.startswith("order.ack.") and "ts_ns" in p]  # fmt: skip
            live_ts += acks[:1]
            rerun_ts += [p["ts_ns"] for t, p in sink.take() if t.startswith("order.ack.") and "ts_ns" in p][:1]  # fmt: skip
            quiet += bool(acks) and not any(t == "trade.executed" for t, _ in live)
    # now_ns keeps readings strictly rising (+1 ns on a tie), so a re-run
    # stamp may sit a few ns after the live one -- never before, never far.
    assert quiet and len(rerun_ts) == len(live_ts)
    assert all(0 <= r - t < 1_000 for r, t in zip(rerun_ts, live_ts))


def test_a_breaker_timer_fires_only_its_own_symbol() -> None:
    """On the live clock another halted symbol may be due too (2026-10-29
    run: 6); the live engine reopened each by its own timer input."""
    from edumatcher.engine.circuit_breaker import (
        CircuitBreakerConfig,
        CircuitBreakerState,
    )

    class _Engine:
        def __init__(self) -> None:
            self._circuit_breakers = {
                s: CircuitBreakerState(s, CircuitBreakerConfig(s), halted=True, resume_at_ns=5)  # fmt: skip
                for s in ("AAPL", "MSFT")
            }
            self.fired: list[str] = []

        def _flush_circuit_breakers(self) -> None:
            self.fired = [s for s, cb in self._circuit_breakers.items() if cb.should_resume(10)]  # fmt: skip

    engine = _Engine()
    apply(engine, BREAKER_TIMER, {"symbol": "AAPL"})  # type: ignore[arg-type]
    assert engine.fired == ["AAPL"]
    assert engine._circuit_breakers["MSFT"].resume_at_ns == 5


def test_the_e_checks_skip_without_the_engine_start(
    tmp_path: Path, open_ds: OpenDataset
) -> None:
    data = record(tmp_path / "data")
    edit(data, "[system.startup]", lambda ln: [])
    results = run_checks(open_ds(data), [REGISTRY[i] for i in E], 10)
    assert {r.status for r in results} == {"SKIPPED"}


def test_a_quoted_prefix_two_rerun_ids_share_still_names_each() -> None:
    """Two re-run ids begin with the same 8 hex digits (wp11 soak: 9 such
    pairs by mid-run). The second binding replaced the first's prefix, and an
    OCO reason quoting the first then named the wrong order (X55: E2 on HAL,
    'OCO sibling 639eda63 reached FILLED')."""
    ids = _Ids()
    assert ids.same("639eda63" + "a" * 24, "13a8d630" + "b" * 24)
    assert ids.same("639eda63" + "c" * 24, "77f0e2a1" + "d" * 24)
    for live in ("13a8d630", "77f0e2a1"):
        assert ids.same_text("OCO sibling 639eda63 reached FILLED", f"OCO sibling {live} reached FILLED")  # fmt: skip
    assert not ids.same_text("OCO sibling 639eda63 reached FILLED", "OCO sibling 0badf00d reached FILLED")  # fmt: skip
    assert not ids.same_text("OCO sibling 639eda63 reached CANCELLED", "OCO sibling 13a8d630 reached FILLED")  # fmt: skip
    assert ids.same_text("OCO sibling 12345678 reached FILLED", "OCO sibling 12345678 reached FILLED")  # fmt: skip


def _oid(n: int) -> str:
    return f"{n:032x}"


def _cancel(gw: str, n: int, qty: int) -> tuple[str, dict[str, Any]]:
    return (f"order.cancelled.{gw}", {"order_id": _oid(n), "symbol": "PSX", "client_tag": f"T{n}", "cancel_reason": "KILL_SWITCH", "remaining_qty": qty})  # fmt: skip


def test_a_restored_orders_cancels_in_another_order_are_no_difference() -> None:
    """Orders restored from a checkpoint carry the same ids in both engines
    and were never bound; a restored book lists a gateway's orders in its
    checkpoint's order, so a KILL cancels them in another order (wp23 soak,
    X84: 13 of E6's 14 violations)."""
    rerun = [_cancel("AI148", 1, 35), _cancel("AI148", 2, 31), _cancel("AI148", 3, 7)]  # fmt: skip
    live = [_cancel("AI148", 2, 31), _cancel("AI148", 3, 7), _cancel("AI148", 1, 35)]  # fmt: skip
    diffs, reordered = _compare(_Ids(), rerun, live)
    assert diffs == []
    assert reordered


def test_a_cancels_order_still_differs_when_an_id_is_not_in_both() -> None:
    rerun = [_cancel("AI148", 1, 35), _cancel("AI148", 2, 31)]
    live = [_cancel("AI148", 2, 31), _cancel("AI148", 4, 35)]
    diffs, _ = _compare(_Ids(), rerun, live)
    assert diffs


def _ack(ids: list[str]) -> tuple[str, dict[str, Any]]:
    return ("risk.kill_switch_ack.AI119", {"accepted": True, "cancelled_orders": len(ids), "cancelled_order_ids": ids})  # fmt: skip


def test_a_kill_acks_ids_in_another_order_are_no_difference() -> None:
    """A KILL's ack lists the ids in the order it cancelled them, which is
    not the matching (X84); compared item by item it also bound wrong pairs
    of ids, and the next cancels were aligned on them (PSX in wp23)."""
    ids = _Ids()
    diffs, _ = _compare(ids, [_ack([_oid(1), _oid(2), _oid(3)])], [_ack([_oid(3), _oid(1), _oid(2)])])  # fmt: skip
    assert diffs == []
    assert ids.to_live == {}
    diffs, _ = _compare(ids, [_cancel("AI119", 1, 5), _cancel("AI119", 2, 6)], [_cancel("AI119", 2, 6), _cancel("AI119", 1, 5)])  # fmt: skip
    assert diffs == []


def test_a_kill_acks_ids_still_bind_ids_only_the_rerun_knows() -> None:
    """An id each engine generated itself is bound across the list, and a
    different set of orders is still a difference."""
    ids = _Ids()
    ids.same(_oid(10), _oid(20))
    diffs, _ = _compare(ids, [_ack([_oid(10), _oid(1)])], [_ack([_oid(1), _oid(20)])])
    assert diffs == []
    diffs, _ = _compare(ids, [_ack([_oid(10), _oid(1)])], [_ack([_oid(1), _oid(30)])])
    assert diffs


def test_a_new_days_seeding_keeps_its_books_inside_the_transition(
    tmp_path: Path, open_ds: OpenDataset
) -> None:
    """X67 (wp20): a new day's PRE_OPEN seeds the market makers again
    (WP-MN05) and publishes their books before `session.state`, in the
    transition's chain. The reader ended the command at its first book, so
    the rest became an output no command caused (E1) and the live side
    lacked `session.state` (E2)."""
    import tests.sim_forensics_features as features

    r = features.Run(tmp_path / "data", schedule_day="2026-10-24")
    for mm in ("MM01", "MM02"):
        r.cmd("risk.kill_switch_gateway", {"gateway_id": "OPS01", "target_gateway_id": mm, "quotes_only": True})  # fmt: skip
    for state in ("CLOSING_AUCTION", "CLOSED"):
        r.cmd("session.transition", {"to_state": state})
    r.cmd("session.transition", {"to_state": "PRE_OPEN", "schedule_day": "2026-10-25"})  # fmt: skip
    data = r.finish()
    lines = (data / "audit.log").read_text().splitlines()
    i = max(k for k, ln in enumerate(lines) if "[session.transition]" in ln)
    chain = lines[i].split("chain=")[1].split("]")[0]
    topics = [ln.split("] [")[1] for ln in lines[i:] if f"chain={chain}]" in ln]
    first_book = next(k for k, t in enumerate(topics) if t.startswith("book."))
    assert "session.state" in topics[first_book:]  # the shape that broke E1/E2
    got = statuses(open_ds, data)
    assert (got["E1"], got["E2"]) == (("PASS", 0), ("PASS", 0))
