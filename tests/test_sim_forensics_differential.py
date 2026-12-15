"""tools/sim_forensics checks E5-E7: the audit's commands re-run beside the
reference re-run under changes that must make no difference.

The checks read only the commands an audit holds, so each test writes a
startup line and commands: a small day on the s3-basic example (three
symbols, seeded quotes) with crossing and resting orders, an iceberg, stops,
a trailing stop, an OCO, a quote replacement, IOC, FOK and cancels. A test
then plants an engine fault of the kind each check exists to find.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest import mock

import pytest

from edumatcher.config_deploy import deploy, resolve_example
from edumatcher.engine.circuit_breaker import CircuitBreakerState
from edumatcher.engine.config_loader import EngineConfig
from edumatcher.models.order import OrderType, Side
from tests.engine_harness import order_payload
from tests.sim_forensics_world import OpenDataset, opener
from edumatcher.sim_forensics import checks  # noqa: F401,E402  (registers the checks)
from edumatcher.sim_forensics.checks import differential  # noqa: E402
from edumatcher.sim_forensics.checks.rerun import _Sink, fresh_engine  # noqa: E402
from edumatcher.sim_forensics.registry import (
    REGISTRY,
    Outcome,
    run_checks,
)  # noqa: E402

import edumatcher.engine.main as engine_main

E = ["E5", "E6", "E7"]


@pytest.fixture
def open_ds() -> Iterator[OpenDataset]:
    yield from opener()


def _day(config: EngineConfig) -> list[tuple[str, dict[str, Any]]]:
    """Each symbol's commands, interleaved round-robin."""
    per_symbol = [_symbol_day(sym, cfg) for sym, cfg in config.symbols.items()]
    cmds: list[tuple[str, dict[str, Any]]] = [
        ("system.gateway_connect", {"gateway_id": gw})
        for gw in ("TRADER01", "TRADER02", "MM01")
    ]
    for i in range(max(len(c) for c in per_symbol)):
        cmds += [c[i] for c in per_symbol if i < len(c)]
    return cmds


def _symbol_day(sym: str, cfg: Any) -> list[tuple[str, dict[str, Any]]]:
    """Crossing and resting orders, an iceberg, stops, an OCO, a quote
    replacement, IOC, FOK, a cancel and a MARKET order on *sym*."""
    cmds: list[tuple[str, dict[str, Any]]] = []
    seed = cfg.market_maker_quotes[0]
    bid, ask = seed.bid_price_ticks / 100, seed.ask_price_ticks / 100

    def new(side: Side, kind: OrderType, qty: int, gw: str, **kw: Any) -> dict[str, Any]:  # fmt: skip
        p = order_payload(side, kind, qty, gw, symbol=sym, **kw)
        cmds.append(("order.new", p))
        return p

    new(Side.SELL, OrderType.ICEBERG, 300, "TRADER02", price=ask - 0.05, visible_qty=50)  # fmt: skip
    rest = new(Side.SELL, OrderType.LIMIT, 40, "TRADER02", price=ask - 0.05)
    new(Side.BUY, OrderType.STOP, 30, "TRADER02", stop_price=ask + 0.05)
    new(Side.SELL, OrderType.TRAILING_STOP, 20, "TRADER01", stop_price=bid - 0.5, trail_offset=0.3)  # fmt: skip
    new(Side.BUY, OrderType.LIMIT, 120, "TRADER01", price=ask - 0.05)
    new(Side.BUY, OrderType.IOC, 500, "TRADER01", price=ask)
    new(Side.BUY, OrderType.FOK, 5000, "TRADER01", price=ask)
    new(Side.BUY, OrderType.LIMIT, 50, "TRADER01", price=ask + 0.10)
    cmds.append(("order.cancel", {"order_id": rest["id"], "gateway_id": "TRADER02"}))  # fmt: skip
    cmds.append(
        ("order.oco", {"oco_id": f"K-{sym}", "gateway_id": "TRADER01", "symbol": sym, "quantity": 5, "tif": "DAY", "tick_decimals": 2,  # fmt: skip
                       "leg1": {"side": "SELL", "order_type": "LIMIT", "price_ticks": seed.ask_price_ticks + 200},  # fmt: skip
                       "leg2": {"side": "SELL", "order_type": "STOP", "stop_price_ticks": seed.bid_price_ticks - 200}})  # fmt: skip
    )
    for n, shift in ((1, 0), (2, 3)):
        cmds.append(
            ("quote.new", {"gateway_id": "MM01", "symbol": sym, "tick_decimals": 2, "quote_id": f"Q{n}-{sym}", "tif": "DAY",  # fmt: skip
                           "bid_price_ticks": seed.bid_price_ticks - 30 + shift, "bid_qty": 100,  # fmt: skip
                           "ask_price_ticks": seed.ask_price_ticks + 30 + shift, "ask_qty": 100})  # fmt: skip
        )
    new(Side.SELL, OrderType.MARKET, 60, "TRADER02")
    return cmds


def write_day(
    data: Path,
    example: str = "s3-basic",
    start: str = "2026-10-28T07:00",
    then: Callable[[EngineConfig], list[tuple[str, dict[str, Any]]]] | None = None,
) -> Path:
    """The day's commands, one a second from *start* (UTC, to the minute),
    and *then* after them."""
    data.mkdir()
    artifact = data.parent / "deployed" / "engine_config.json"
    compiled = deploy(resolve_example(example), artifact)
    startup = {"run_seq": 1, "config": artifact.read_text(encoding="utf-8")}
    lines = [f"[{start}:00.000+00:00] [system.startup] [seq=1 msg=M0 chain=M0] {json.dumps(startup)}\n"]  # fmt: skip
    extra = then(compiled.engine) if then else []
    for i, (topic, p) in enumerate(_day(compiled.engine) + extra, 1):
        lines.append(f"[{start}:{i % 60:02d}.000+00:00] [{topic}] [seq={i} msg=M{i} chain=M{i}] {json.dumps(p)}\n")  # fmt: skip
    (data / "audit.log").write_text("".join(lines))
    return data


def outcomes(open_ds: OpenDataset, data: Path) -> dict[str, Outcome]:
    ds = open_ds(data)
    return {i: REGISTRY[i].fn(ds) for i in E}


def run_e(open_ds: OpenDataset, data: Path, every: int = 7, span: int = 5) -> dict[str, Outcome]:  # fmt: skip
    with mock.patch.multiple(differential, _E6_EVERY=every, _E6_SPAN=span):
        return outcomes(open_ds, data)


def errors(out: Outcome) -> set[object]:
    return {s.get("error") for s in out.samples}


def test_e5_and_e7_pass_on_a_day(tmp_path: Path, open_ds: OpenDataset) -> None:
    out = run_e(open_ds, write_day(tmp_path / "data"))
    assert {i: (out[i].violations, out[i].samples) for i in ("E5", "E7")} == {"E5": (0, []), "E7": (0, [])}  # fmt: skip
    assert out["E5"].note == "42 commands, 3 symbols"
    assert out["E7"].note == "42 commands; transforms: rename, price shift"


def test_e6_passes_on_a_day_and_skips_a_designed_reseed(
    tmp_path: Path, open_ds: OpenDataset
) -> None:
    """Restarts with live OCO pairs, after trades, with a refilled iceberg
    (X23-X26, fixed in S20b). Where the MM's quote is gone at a restart the
    restored engine seeds it again (seed_once, by design): not a finding."""
    out = run_e(open_ds, write_day(tmp_path / "data"), every=10)["E6"]
    assert out.samples == []
    assert out.note == "4 restarts, every 10 commands, each compared for 5; 8 books re-seeded at a restart (by design) not compared"  # fmt: skip


def _dropping(condition: Any) -> Any:
    """Engine._handle_new_order that ignores the orders *condition* picks."""
    handle = engine_main.Engine._handle_new_order

    def wrapper(self: engine_main.Engine, payload: dict[str, Any]) -> None:
        if not condition(self, payload):
            handle(self, payload)

    return mock.patch.object(engine_main.Engine, "_handle_new_order", wrapper)


def test_e5_finds_state_shared_between_symbols(
    tmp_path: Path, open_ds: OpenDataset
) -> None:
    """Every third order the engine takes in, whatever its symbol, is lost."""

    def third(self: Any, payload: dict[str, Any]) -> bool:
        self._planted = getattr(self, "_planted", 0) + 1
        return bool(self._planted % 3 == 0)

    data = write_day(tmp_path / "data")
    with _dropping(third):
        out = run_e(open_ds, data)["E5"]
    assert out.violations == 3  # one per symbol
    assert {s["symbol"] for s in out.samples} == {"AAPL", "MSFT", "TSLA"}


def test_e6_finds_a_field_the_checkpoint_drops(
    tmp_path: Path, open_ds: OpenDataset
) -> None:
    resting = engine_main.Engine._resting_gtc_orders

    def no_trailing(self: engine_main.Engine) -> list[Any]:
        return [o for o in resting(self) if o.order_type != OrderType.TRAILING_STOP]

    data = write_day(tmp_path / "data")
    with mock.patch.object(engine_main.Engine, "_resting_gtc_orders", no_trailing):
        out = run_e(open_ds, data)["E6"]
    assert "restored trailing stops differ" in errors(out)


@pytest.mark.parametrize(
    "transform, condition",
    [
        ("rename", lambda self, p: p["id"][0] < "8"),
        ("price shift", lambda self, p: (p.get("price_ticks") or 1) % 2 == 0),
    ],
)
def test_e7_finds_a_dependence_on_ids_or_price_level(
    tmp_path: Path, open_ds: OpenDataset, transform: str, condition: Any
) -> None:
    data = write_day(tmp_path / "data")
    with _dropping(condition):
        out = run_e(open_ds, data)["E7"]
    assert out.violations
    assert {s["transform"] for s in out.samples} == {transform}


def test_e5_to_e7_are_slow(tmp_path: Path, open_ds: OpenDataset) -> None:
    data = write_day(tmp_path / "data")
    results = run_checks(open_ds(data), [REGISTRY[i] for i in E], 10)
    assert {r.status for r in results} == {"SKIPPED"}
    assert results[0].note.startswith("slow:")


def test_e6_finds_a_breaker_window_the_checkpoint_drops(
    tmp_path: Path, open_ds: OpenDataset
) -> None:
    """A restarted breaker seeded afresh averages other trades than the
    uninterrupted one's window (2026-11-07 run: EA, NET); s3-complex has
    breakers."""
    data = write_day(tmp_path / "data", "s3-complex")
    assert run_e(open_ds, data, every=10)["E6"].samples == []
    with mock.patch.object(CircuitBreakerState, "restore_window", lambda self, trades, ref: None):  # fmt: skip
        out = run_e(open_ds, data, every=10)["E6"]
    assert "restored breaker window differ" in errors(out)


def test_e6_restores_the_breaker_window_between_the_two_midnights(
    tmp_path: Path, open_ds: OpenDataset
) -> None:
    """A restart at 23:30 UTC is 00:30 the next day in Stockholm. The engine
    keeps a window saved on its business date, in the session timezone; the
    restart's date must be that one, not the UTC date (wp10 soak, X49: 524
    E6 at the two restarts between 00:00 and 01:00 local)."""
    data = write_day(tmp_path / "data", "s3-complex", start="2026-10-28T23:30")
    assert run_e(open_ds, data, every=10)["E6"].samples == []


def test_each_re_run_engine_has_its_own_collars(tmp_path: Path) -> None:
    """An engine writes its start's last price into its collar's reference.
    Engines started from one config must not share that collar: a later one
    (an E6 restart, an E5 lane) would re-centre the reference's static
    collar (wp10 soak, X50: an amend only the reference accepted)."""
    config = deploy(resolve_example("s3-complex"), tmp_path / "e.json").engine
    empty = tmp_path / "empty"
    empty.mkdir()
    first = fresh_engine(config, _Sink(), empty)
    reference = first._collars["AAPL"].reference_price
    moved = replace(config.symbols["AAPL"], last_buy_price=300.0)  # same collar
    later = replace(config, symbols={**config.symbols, "AAPL": moved})
    assert fresh_engine(later, _Sink(), empty)._collars["AAPL"].reference_price == 30000  # fmt: skip
    assert first._collars["AAPL"].reference_price == reference == 21608


def test_the_re_runs_write_nothing_into_the_data_dir(
    tmp_path: Path, open_ds: OpenDataset, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In the soak's container ``DATA_DIR`` is the data under test. A
    re-run engine's close must archive into scratch, not rewrite the run's
    ``eod/<date>/`` (wp10 soak, X51: G3 read a re-run lane's archive)."""
    data = write_day(tmp_path / "data", "s3-complex")  # sessions enabled
    log = data / "audit.log"
    day = ("PRE_OPEN", "OPENING_AUCTION", "CONTINUOUS", "CLOSING_AUCTION", "CLOSED")
    log.write_text(log.read_text() + "".join(f"[2026-10-28T07:01:0{i}.000+00:00] [session.transition] [seq={90 + i} msg=S{i} chain=S{i}] {json.dumps({'to_state': s})}\n" for i, s in enumerate(day)))  # fmt: skip
    monkeypatch.setattr(engine_main, "DATA_DIR", data)
    before = sorted(data.rglob("*"))
    ds = open_ds(data)
    for cid in ("E2", *E):
        REGISTRY[cid].fn(ds)
    assert sorted(data.rglob("*")) == before


def test_every_engine_stamps_its_trades_as_the_live_engine_did(
    tmp_path: Path, open_ds: OpenDataset
) -> None:
    """Each command's chain carries the live trades' stamps, a millisecond
    apart (one for each trade the command makes). The reference re-run took them all and the lanes fed the same
    command after it got none: a lane's breaker window then held other
    times, and a print at its edge moved the reference a tick (wp11 soak,
    X54: INCY, E7 under both transforms)."""
    data = write_day(tmp_path / "data", "s3-complex")
    log = data / "audit.log"
    out = []
    day = ("PRE_OPEN", "OPENING_AUCTION", "CONTINUOUS")
    for n, line in enumerate(log.read_text().splitlines(keepends=True)):
        out.append(line)
        if n == 0:  # open the session after the startup
            out += [f"[2026-10-28T07:00:00.000+00:00] [session.transition] [seq={900 + i} msg=S{i} chain=S{i}] {json.dumps({'to_state': st})}\n" for i, st in enumerate(day)]  # fmt: skip
        if "[order.new]" not in line:
            continue
        p = json.loads(line.split("] ", 3)[3])
        chain = line.split("chain=", 1)[1].split("]", 1)[0]
        ts = line[1:30]
        for k in range(20):  # more than the command trades
            stamp = 1_800_000_000_000_000_000 + n * 1_000_000_000 + k * 1_000_000
            body = {"symbol": p["symbol"], "ts_ns": stamp}
            out.append(f"[{ts}] [trade.executed] [seq={1000 + 20 * n + k} msg=T{n}-{k} chain={chain}] {json.dumps(body)}\n")  # fmt: skip
    log.write_text("".join(out))
    r = differential._Run(open_ds(data))
    r.run()

    def stamps(e: engine_main.Engine) -> dict[str, list[int]]:
        return {s: [t for t, _ in cb.trade_history] for s, cb in e._circuit_breakers.items()}  # fmt: skip

    reference = stamps(r.ref.engine)
    assert any(reference.values())
    for t, lane in r.e7.lanes:
        assert stamps(lane.engine) == reference, t.name


def test_e6_leaves_out_a_book_whose_breaker_halt_the_restart_ended(
    tmp_path: Path, open_ds: OpenDataset
) -> None:
    """A restart ends every breaker halt (L021): its timer died with the
    process. From there the restored engine trades a book the reference
    still holds halted, by design (wp11 soak, X57: ABNB at restarts 35 and
    36, halted in the reference only, met the live traders' orders)."""
    data = write_day(tmp_path / "data", "s3-complex")
    restart = differential._Recovery.restart

    def halted_first(self: Any) -> None:
        if self.restarts == 0:
            ref = self.run.ref.engine
            for sym in ref.books:
                cb = ref._circuit_breakers[sym]
                cb.halted, cb.triggered_level, cb.halt_source = True, "L1", "CB"
                ref._halted_symbols[sym] = True
        restart(self)

    with mock.patch.object(differential._Recovery, "restart", halted_first):
        out = run_e(open_ds, data, every=10, span=30)["E6"]
    assert out.samples == []
    # The reference stays halted, so both restarts end all three books' halts.
    assert "books whose breaker halt the restart ended (by design) not compared: 6" in out.note  # fmt: skip


def test_e6_leaves_out_a_combo_on_a_reseeded_book(
    tmp_path: Path, open_ds: OpenDataset
) -> None:
    """An all-or-none combo decides on all its legs at once: one leg on a
    book re-seeded at the restart makes every leg's book differ (the
    2026-11-07 run's E6 findings)."""
    data = write_day(tmp_path / "data")
    combo = {"combo_id": "CB1", "gateway_id": "TRADER01", "combo_type": "AON", "tif": "DAY",  # fmt: skip
             "legs": [{"symbol": s, "side": "BUY", "order_type": "LIMIT", "quantity": 10, "tick_decimals": 2, "price_ticks": 100}  # fmt: skip
                      for s in ("AAPL", "MSFT", "TSLA")]}  # fmt: skip
    log = data / "audit.log"
    log.write_text(log.read_text() + f"[2026-10-28T07:01:00.000+00:00] [order.combo] [seq=99 msg=M99 chain=M99] {json.dumps(combo)}\n")  # fmt: skip
    out = run_e(open_ds, data, every=40)["E6"]
    assert out.samples == []
    assert "combos with a leg on a differing book not compared: 1" in out.note


def test_e7_rename_maps_each_quoted_prefix_back_to_its_own_id() -> None:
    """Two ids whose first renames share 8 characters, and an engine-made id
    sharing a renamed id's 8 characters, each map back to themselves."""
    r = differential._Rename(mock.Mock(participants={}))
    a, b = "b63a9cb5d9cd025826d518de83521e51", "5376df1d80677712ca839e0a8d6f360f"
    ra, rb = r._id(a), r._id(b)
    assert ra[:8] != rb[:8] and r._id(b) == rb
    assert r.output("t", {"reason": f"{ra[:8]} {rb[:8]}"})[1] == {"reason": f"{a[:8]} {b[:8]}"}  # fmt: skip
    made = ra[:8] + "0" * 24  # an OCO leg the renamed engine numbered
    r.output("oco.ack.X", {"order_id_1": made})
    assert r.output("t", {"reason": f"OCO sibling {made[:8]}"})[1] == {"reason": f"OCO sibling {made[:8]}"}  # fmt: skip


def test_snapped_equates_floats_a_decimal_apart_only() -> None:
    """E7: a VWAP on a 9-decimal rounding boundary rounds either way."""
    ref = {"fill_price": 79.380351563, "price": 1.0, "qty": 5}
    near = {"fill_price": 79.380351562, "price": 1.0, "qty": 5}
    far = {"fill_price": 79.38035156, "price": 1.0, "qty": 5}
    assert differential._snapped(near, ref) == ref
    assert differential._snapped(far, ref) == far


def test_e7_the_close_centres_the_shifted_collars_in_the_original_prices(
    tmp_path: Path, open_ds: OpenDataset
) -> None:
    """The close centres each static collar on the last trade and publishes
    the bands (X58). The shifted engine keeps its collars in the original
    prices; given its shifted last trade it published every band
    ``_E7_SHIFT`` ticks high and would collar the next day there (wp12
    soak, X59: E7 300 symbols at the first close)."""
    data = write_day(tmp_path / "data", "s3-complex")
    log = data / "audit.log"
    day = ("PRE_OPEN", "OPENING_AUCTION", "CONTINUOUS", "CLOSING_AUCTION", "CLOSED")
    lines = log.read_text().splitlines(keepends=True)
    opening = [f"[2026-10-28T07:00:00.000+00:00] [session.transition] [seq={900 + i} msg=S{i} chain=S{i}] {json.dumps({'to_state': s})}\n" for i, s in enumerate(day[:3])]  # fmt: skip
    closing = [f"[2026-10-28T07:01:0{i}.000+00:00] [session.transition] [seq={990 + i} msg=C{i} chain=C{i}] {json.dumps({'to_state': s})}\n" for i, s in enumerate(day[3:])]  # fmt: skip
    log.write_text("".join(lines[:1] + opening + lines[1:] + closing))
    r = differential._Run(open_ds(data))
    r.run()
    reference = {s: c.reference_price for s, c in r.ref.engine._collars.items()}
    assert reference and reference != {s: c.reference_price for s, c in fresh_engine(r.config, _Sink(), tmp_path / "e")._collars.items()}  # fmt: skip
    for t, lane in r.e7.lanes:
        assert {s: c.reference_price for s, c in lane.engine._collars.items()} == reference, t.name  # fmt: skip
    assert run_e(open_ds, data)["E7"].samples == []


def test_e6_leaves_out_books_a_new_day_starts_afresh(
    tmp_path: Path, open_ds: OpenDataset
) -> None:
    """A restart while CLOSED, over a day change: the next PRE_OPEN starts
    collars and breakers afresh (WP-MN02), where the uninterrupted engine
    keeps them. By design, so those books are left out, not reported."""
    from tests.sim_forensics_features import Run

    r = Run(tmp_path / "data", schedule_day="2026-12-12")
    bid, ask = r.seed["AAPL"]
    r.order(Side.BUY, 5, ask, "TRADER01")
    day = {"schedule_day": "2026-12-12"}
    for state in ("CLOSING_AUCTION", "CLOSED"):
        r.cmd("session.transition", {"to_state": state, **day})
    for _ in range(4):  # refused while CLOSED: a restart lands here
        r.order(Side.BUY, 5, bid, "TRADER01")
    for state in ("PRE_OPEN", "OPENING_AUCTION", "CONTINUOUS"):
        r.cmd("session.transition", {"to_state": state, "schedule_day": "2026-12-13"})  # fmt: skip
    r.order(Side.SELL, 5, bid, "TRADER02")
    data = r.finish()
    out = run_e(open_ds, data, every=1, span=3)["E6"]
    assert "started afresh at a new day after the restart (by design) not compared" in out.note  # fmt: skip
    assert out.samples == []


# --- X63 (WP-MN04): a market maker's combo seeded again at a restart ----------


def _day_over_a_close(data: Path) -> Path:
    """s3-complex seeds a DAY combo (SEED-PAIR-AAPL-MSFT): the close ends it,
    and a restart before the next open seeds it again."""
    from tests.sim_forensics_features import Run

    r = Run(data)
    bid, ask = r.seed["AAPL"]
    r.order(Side.BUY, 5, ask, "TRADER01")
    for state in ("CLOSING_AUCTION", "CLOSED"):
        r.cmd("session.transition", {"to_state": state})
    for _ in range(4):  # refused while CLOSED: a restart lands here
        r.order(Side.BUY, 5, bid, "TRADER01")
    for state in ("PRE_OPEN", "OPENING_AUCTION", "CONTINUOUS"):
        r.cmd("session.transition", {"to_state": state})
    r.order(Side.SELL, 5, bid, "TRADER02")
    return r.finish()


def test_e6_leaves_out_a_combo_a_restart_seeds_again(
    tmp_path: Path, open_ds: OpenDataset
) -> None:
    out = run_e(open_ds, _day_over_a_close(tmp_path / "data"), every=1, span=3)["E6"]  # fmt: skip
    assert out.samples == []
    assert "combos re-seeded at a restart (by design) not compared" in out.note


def test_e6_names_an_extra_link_on_a_restored_combo(
    tmp_path: Path, open_ds: OpenDataset
) -> None:
    """A restored engine (not the reference, the first start) links an
    order to a live combo that the checkpoint never named."""
    restore = engine_main.Engine._restore_gtc
    starts: list[int] = []

    def planted(self: engine_main.Engine) -> bool:
        restored = restore(self)
        starts.append(1)
        live = [c for c in self._combos.values() if c.gateway_id == "MM"]
        if len(starts) > 1 and live:
            self._order_to_combo["PLANTED"] = live[0].id
        return restored

    data = _day_over_a_close(tmp_path / "data")
    with mock.patch.object(engine_main.Engine, "_restore_gtc", planted):
        out = run_e(open_ds, data, every=1, span=3)["E6"]
    found = [s for s in out.samples if s.get("error") == "restored combo links differ"]
    assert (
        found and found[0]["extra"] == 1 and "PLANTED" in str(found[0]["example_extra"])
    )


_KILLS = [("risk.kill_switch", {"gateway_id": gw, "symbol": ""}) for gw in ("TRADER01", "TRADER02")]  # fmt: skip


def _resting_then_kills(config: EngineConfig) -> list[tuple[str, dict[str, Any]]]:
    """Two resting bids per gateway and symbol, the first amended to another
    price (a fresh arrival_seq, but the same place in the gateway's list),
    a live market maker quote (so the restart seeds none again), then each
    gateway's KILL."""
    out: list[tuple[str, dict[str, Any]]] = []
    for sym, cfg in config.symbols.items():
        seed = cfg.market_maker_quotes[0]
        bid = seed.bid_price_ticks / 100
        out.append(
            ("quote.new", {"gateway_id": "MM01", "symbol": sym, "tick_decimals": 2, "quote_id": f"Q3-{sym}", "tif": "DAY",  # fmt: skip
                           "bid_price_ticks": seed.bid_price_ticks, "bid_qty": 100,  # fmt: skip
                           "ask_price_ticks": seed.ask_price_ticks, "ask_qty": 100})  # fmt: skip
        )
        for gw in ("TRADER01", "TRADER02"):
            first = order_payload(Side.BUY, OrderType.LIMIT, 10, gw, symbol=sym, price=bid - 0.40)  # fmt: skip
            out += [
                ("order.new", first),
                ("order.new", order_payload(Side.BUY, OrderType.LIMIT, 20, gw, symbol=sym, price=bid - 0.30)),  # fmt: skip
                ("order.amend", {"order_id": first["id"], "gateway_id": gw, "price": bid - 0.35}),  # fmt: skip
            ]
    return out + _KILLS


def test_e6_takes_a_kill_after_its_restart_in_another_order(
    tmp_path: Path, open_ds: OpenDataset
) -> None:
    """Each gateway's KILL right after a restart: the restored books list
    its orders in the checkpoint's order, and the cancels and the ack come
    out in that order (wp23 soak, X84: every E6 violation was a KILL just
    after restart 14)."""
    data = write_day(tmp_path / "data", "s1-basic", then=_resting_then_kills)
    # Every line but the start and the KILLs is a command: restart just before the KILLs.
    n = len((data / "audit.log").read_text().splitlines()) - 1 - len(_KILLS)
    out = run_e(open_ds, data, every=n, span=10)["E6"]
    assert out.samples == []
    assert "1 restarts" in out.note


def test_e6_leaves_a_kills_orders_on_a_set_aside_book_out_of_its_ack() -> None:
    """A KILL's ack names no symbol, so it was compared whole, orders on
    books E6 leaves out by design included (wp23 soak, X84: AI119's ack, 20
    against 19, the extra one on EL, whose breaker halt the restart had
    ended)."""
    on_el, on_de = "a" * 32, "b" * 32
    where = differential._Where()
    where.learn({"symbol": "EL", "order_id": on_el})
    where.learn({"symbol": "DE", "order_id": on_de})
    ids = {"cancelled_orders": 2, "cancelled_order_ids": [on_el, on_de], "cancelled_quotes": 1, "cancelled_quote_order_ids": [on_el]}  # fmt: skip
    kept = {"cancelled_orders": 1, "cancelled_order_ids": [on_de], "cancelled_quotes": 0, "cancelled_quote_order_ids": []}  # fmt: skip
    ack = ("risk.kill_switch_ack.AI119", {"accepted": True, **ids})
    action = ("admin.action.AI119", {"action": "kill_switch.self", "scope": {"symbol": None, **ids}})  # fmt: skip
    cancelled = ("order.cancelled.AI119", {"order_id": on_el, "symbol": "EL"})
    out = differential._left_out(where, [ack, action, cancelled], {"EL"})
    assert out == [
        ("risk.kill_switch_ack.AI119", {"accepted": True, **kept}),
        ("admin.action.AI119", {"action": "kill_switch.self", "scope": {"symbol": None, **kept}}),  # fmt: skip
        cancelled,
    ]
    assert differential._left_out(where, [ack], set()) == [ack]
