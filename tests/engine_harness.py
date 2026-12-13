"""
Shared test harness for engine-level tests.

Consolidates the _FakeSock / make_engine / payload / message-decoding
helpers that were previously copy-pasted into every engine test module.
New engine tests should import from here instead of redefining them.

Not a test module (no test_ prefix) — pytest will not collect it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from edumatcher.engine.config_loader import (
    EngineConfig,
    ParticipantConfig,
    SymbolConfig,
)
from edumatcher.engine.main import Engine
from edumatcher.engine.order_book import OrderBook
from edumatcher.models.message import decode
from edumatcher.models.order import Order, OrderType, Side, SmpAction, TIF
from edumatcher.models.participant import ParticipantRole
from edumatcher.models.price import to_ticks
from edumatcher.models.trade import reset_trade_ids_for_tests, set_run_seq

SYMBOL = "AAPL"  # 2 tick decimals by default → 100.00 == 10000 ticks


@dataclass
class FakeSock:
    """In-memory stand-in for a ZMQ socket; records every published frame."""

    sent: list[list[bytes]] = field(default_factory=list)
    closed: bool = False

    def send_multipart(self, frames: list[bytes]) -> None:
        self.sent.append(frames)

    def close(self) -> None:
        self.closed = True

    # --- causal-publisher contract (messaging.bus.CausalPublisher) ----------
    # This double replaces the whole publisher, not just the socket under it,
    # so it has to answer the two calls the engine's receive loop makes around
    # every dispatch. They are no-ops here: tests that care about causation
    # assert on the envelope frame directly (tests/test_envelope_causation.py).
    # Without these, any test that drives `Engine.run()` with this double dies
    # on AttributeError rather than on whatever it was actually testing.

    def set_cause(self, envelope: object | None) -> None:
        pass

    def clear_cause(self) -> None:
        pass

    def begin_unit(self) -> None:
        pass

    def end_unit(self) -> None:
        pass

    def send_with_envelope(self, frames: list[bytes], envelope_frame: bytes) -> None:
        """Record a re-published message the way the real wrapper sends it.

        No sequence frame is inserted, matching this double's ``send_multipart``
        above: what a test asserts on here is the topic, the payload and the
        envelope that was preserved, not the sequence the real
        ``SequencedPublisher`` would stamp under them.
        """
        self.sent.append([*frames, envelope_frame])


@dataclass
class FakeDropCopy:
    """Records every drop-copy publication for assertion."""

    events: list[tuple[str, str, dict[str, Any]]] = field(default_factory=list)

    def publish_fill(
        self,
        gateway_id: str,
        *,
        order_id: str,
        trade_ids: list[str],
        symbol: str,
        fill_qty: int,
        fill_price: float,
        liquidity_flag: str,
    ) -> None:
        """Mirrors DropCopyPublisher.publish_fill's signature exactly.

        Kept recording ``(gateway_id, event_type, payload)`` so the assertions
        that read ``events[i][2]["liquidity_flag"]`` still hold — the double
        is a spy on the wire shape, and that shape did not change.
        """
        self.events.append(
            (
                gateway_id,
                "order.fill",
                {
                    "order_id": order_id,
                    "trade_ids": trade_ids,
                    "symbol": symbol,
                    "fill_qty": fill_qty,
                    "fill_price": fill_price,
                    "liquidity_flag": liquidity_flag,
                },
            )
        )

    def close(self) -> None:  # pragma: no cover - interface parity
        pass


def make_engine(
    monkeypatch,
    tmp_path,
    symbols: tuple[str, ...] = (SYMBOL,),
    gateways: tuple[str, ...] = ("GW01", "GW02", "GW03"),
    mm_gateways: tuple[str, ...] = (),
    admin_gateways: tuple[str, ...] = (),
    sessions_enabled: bool = False,
    symbol_configs: dict[str, SymbolConfig] | None = None,
    gtc_orders: list[Order] | None = None,
    book_stats: dict[str, Any] | None = None,
    run_seq: int = 1,
) -> tuple[Engine, FakeSock]:
    """Build an Engine wired to fake sockets and a synthetic config."""
    reset_trade_ids_for_tests()
    set_run_seq(run_seq)
    pull_sock = FakeSock()
    pub_sock = FakeSock()

    def _role(gw: str) -> ParticipantRole:
        if gw in admin_gateways:
            return ParticipantRole.ADMIN
        if gw in mm_gateways:
            return ParticipantRole.MARKET_MAKER
        return ParticipantRole.TRADER

    cfg = EngineConfig(
        symbols=(
            symbol_configs
            if symbol_configs is not None
            else {sym: SymbolConfig(name=sym) for sym in symbols}
        ),
        participants={
            gw: ParticipantConfig(id=gw, description=gw, role=_role(gw))
            for gw in gateways
        },
        sessions_enabled=sessions_enabled,
    )

    monkeypatch.setattr("edumatcher.engine.main.make_puller", lambda _: pull_sock)
    monkeypatch.setattr("edumatcher.engine.main.make_publisher", lambda _: pub_sock)
    monkeypatch.setattr("edumatcher.engine.main.load_engine_config", lambda _: cfg)
    monkeypatch.setattr(
        "edumatcher.engine.main.load_gtc_orders", lambda _: list(gtc_orders or [])
    )
    monkeypatch.setattr(
        "edumatcher.engine.main.load_book_stats",
        lambda _: (dict(book_stats or {}), 0),
    )
    # The test's own: a schedule day left in the suite's data dir by one
    # test would expire another's DAY orders (X62).
    monkeypatch.setattr(
        "edumatcher.engine.main.SCHEDULE_DAY_FILE", tmp_path / "schedule_day.json"
    )
    # Neutralize the engine's PUB-bind settle sleep WITHOUT touching the
    # global time module: patching "edumatcher.engine.main.time.sleep" would
    # no-op time.sleep process-wide (the module attribute IS the shared time
    # module), silently breaking any test that spins threads with real
    # sleeps (e.g. the clearing harness).  A scoped shim keeps the no-op
    # local to the engine module.
    import time as _time
    import types as _types

    _engine_time = _types.SimpleNamespace(
        sleep=lambda *_: None,
        monotonic=_time.monotonic,
        time=_time.time,
        time_ns=_time.time_ns,
        # The health metrics time dispatch and persistence (engine/metrics.py).
        perf_counter=_time.perf_counter,
        perf_counter_ns=_time.perf_counter_ns,
        # The run loop's CPU clock for a sampled dispatch (WP-HPL01 A1).
        thread_time_ns=_time.thread_time_ns,
    )
    monkeypatch.setattr("edumatcher.engine.main.time", _engine_time)

    cfg_path = tmp_path / "engine_config.yaml"
    cfg_path.write_text("dummy: true\n")

    engine = Engine(config_path=str(cfg_path))
    return engine, pub_sock


def connect(engine: Engine, *gws: str) -> None:
    for gw in gws or ("GW01", "GW02", "GW03"):
        engine._handle_gateway_connect({"gateway_id": gw})


def order_payload(
    side: Side,
    order_type: OrderType,
    qty: int,
    gateway_id: str,
    price: float | None = None,
    symbol: str = SYMBOL,
    tif: TIF = TIF.DAY,
    stop_price: float | None = None,
    visible_qty: int | None = None,
    smp_action: SmpAction = SmpAction.NONE,
    trail_offset: float | None = None,
) -> dict[str, Any]:
    # Boundary conversion (mirrors api_gateway/translate.py::build_order):
    # callers pass display prices; Order.create wants ticks (int).
    o = Order.create(
        symbol=symbol,
        side=side,
        order_type=order_type,
        quantity=qty,
        gateway_id=gateway_id,
        tif=tif,
        price_ticks=to_ticks(price, symbol) if price is not None else None,
        stop_price_ticks=(
            to_ticks(stop_price, symbol) if stop_price is not None else None
        ),
        visible_qty=visible_qty,
        smp_action=smp_action,
        trail_offset_ticks=(
            to_ticks(trail_offset, symbol) if trail_offset is not None else None
        ),
    )
    return o.to_dict()


def msgs(pub_sock: FakeSock, topic: str) -> list[dict[str, Any]]:
    """Decode all published messages exactly matching *topic*."""
    out: list[dict[str, Any]] = []
    for frames in pub_sock.sent:
        t, payload = decode(frames)
        if t == topic:
            out.append(payload)
    return out


def last_ack(sent: list[list[bytes]]) -> tuple[str, dict[str, Any]]:
    """The last order or OCO ack among published frames: since S24 a
    resting order's ack is followed by its engine.trace RESTED."""
    for frames in reversed(sent):
        topic, payload = decode(frames)
        if topic.startswith(("order.ack.", "oco.ack.")):
            return topic, payload
    raise AssertionError("no ack published")


def all_msgs(pub_sock: FakeSock) -> list[tuple[str, dict[str, Any]]]:
    """Decode every published message as (topic, payload)."""
    return [decode(frames) for frames in pub_sock.sent]


def resting_ids(book: OrderBook) -> set[str]:
    return {o.id for o in book.resting_orders()}


def submit_quote(
    engine: Engine,
    gateway_id: str,
    bid_price: float,
    ask_price: float,
    bid_qty: int = 100,
    ask_qty: int = 100,
    quote_id: str = "Q1",
    symbol: str = SYMBOL,
    tif: str = "DAY",
) -> None:
    engine._handle_quote_new(
        {
            "gateway_id": gateway_id,
            "symbol": symbol,
            "quote_id": quote_id,
            # Callers pass display money, as a market maker's own pricer
            # produces; the wire carries ticks, and converting is the
            # submitting side's job (design section 15.2, quotes in 6.1b).
            "tick_decimals": 2,
            "bid_price_ticks": to_ticks(bid_price, symbol),
            "ask_price_ticks": to_ticks(ask_price, symbol),
            "bid_qty": bid_qty,
            "ask_qty": ask_qty,
            "tif": tif,
        }
    )


def assert_engine_links(engine: Engine) -> None:
    """The engine's structure links name live orders only (WP-ENG01).

    After any operation, every order id in ``_oco_groups``, ``_order_to_oco``
    and ``_order_to_combo`` must be an order that is still resting in a
    book or waiting its turn in a book's ``_triggered`` room, and every
    ``_oco_groups`` value must be the pair ``_order_to_oco`` points back to.
    A stale link is what let a finished OCO block its own id for the rest
    of the run (review 2026-11, C1) and left a combo PENDING after a kill
    switch (C2).
    """
    live: set[str] = set()
    for book in engine.books.values():
        live.update(o.id for o in book.resting_orders())
        live.update(book._triggered)
    for key, legs in engine._oco_groups.items():
        for leg in legs:
            assert leg in live, f"_oco_groups {key} names finished order {leg}"
            assert engine._order_to_oco.get(leg) == key, f"_order_to_oco lacks {leg}"
    for oid, key in engine._order_to_oco.items():
        assert oid in live, f"_order_to_oco names finished order {oid} ({key})"
        assert oid in engine._oco_groups.get(key, ()), f"{oid} not in group {key}"
    for oid, combo_id in engine._order_to_combo.items():
        assert oid in live, f"_order_to_combo names finished order {oid} ({combo_id})"


def terminal_notifications_for(
    pub_sock: FakeSock, gateway_id: str, order_id: str
) -> list[tuple[str, dict[str, Any]]]:
    """
    Every published message that tells *gateway_id* its order reached a
    terminal or actionable state: reject ack, cancelled, expired, or a fill.
    """
    interesting = {
        f"order.ack.{gateway_id}": lambda p: p.get("accepted") is False,
        f"order.cancelled.{gateway_id}": lambda p: True,
        f"order.expired.{gateway_id}": lambda p: True,
        f"order.fill.{gateway_id}": lambda p: True,
    }
    out: list[tuple[str, dict[str, Any]]] = []
    for topic, payload in all_msgs(pub_sock):
        pred = interesting.get(topic)
        if pred and payload.get("order_id") == order_id and pred(payload):
            out.append((topic, payload))
    return out
