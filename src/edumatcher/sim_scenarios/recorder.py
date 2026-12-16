"""Record a scripted session through a real, in-process engine (AG27).

The engine runs as ``Engine.run`` would drive it, command by command, with
its own publisher stack (``CausalPublisher`` over ``SequencedPublisher``),
and everything it publishes becomes an audit line the way pm-audit writes
one (``_meta_section``, ``AuditFile``), stamped on receipt one millisecond
later. Its clock is the script's (``models.clock``), its PULL socket is
never opened and its persistence files live in the recording's own data
directory: nothing here opens a socket, so a scenario cannot reach any
gateway, engine or recorder of a deployment.

The pattern is the audit re-run's (``audit.replay.rerun``): the engine's
module globals and clock are patched for the duration of the recording,
and it is driven through the same private entry points ``Engine.run`` uses.
"""

# pyright: reportPrivateUsage=false

from __future__ import annotations

import hashlib
import json
from collections.abc import Generator
from contextlib import ExitStack, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

import edumatcher.engine.main as engine_main
import edumatcher.models.clock as models_clock
from edumatcher.audit.main import _meta_section
from edumatcher.audit.writer import AuditFile
from edumatcher.config_deploy import deploy
from edumatcher.market_sim.main import observe_engine
from edumatcher.market_sim.news_history import NEWS_HISTORY_DB
from edumatcher.messaging.bus import CausalPublisher, SequencedPublisher
from edumatcher.models.envelope import envelope_frame, new_ulid
from edumatcher.models.generated.order import (
    OrderNew,
    make_order_amend,
    make_order_cancel,
    make_order_new,
)
from edumatcher.models.generated.quote import make_quote_new
from edumatcher.models.generated.risk import make_symbol_halt, make_symbol_resume
from edumatcher.models.generated.session import make_session_transition
from edumatcher.models.generated.system import make_gateway_connect
from edumatcher.models.message import decode, decode_push_envelope
from edumatcher.models.order import TIF, Order, OrderType, Side
from edumatcher.models.trade import reset_trade_ids_for_tests, set_run_seq

SEC = 1_000_000_000
MS = 1_000_000
#: pm-audit stamps a message this long after the engine sent it.
RECEIPT_LATENCY_NS = MS
#: Engine time between two commands of a burst.
STEP_NS = 10 * MS
#: The simulator's clock against the engine's (pm-market-sim's clock runs
#: this far ahead): news is stamped on it, and so are the simulator's
#: observations of the engine's ``session.state``, which is how the Audit GUI
#: measures it back.
SIM_CLOCK_OFFSET_NS = 250 * MS


class _Clock:
    """``time`` for :mod:`edumatcher.models.clock`: the script's clock."""

    def __init__(self, start_ns: int) -> None:
        self.ns = start_ns

    def time_ns(self) -> int:
        return self.ns


class _Recorder:
    """pm-audit at the far end of the engine's PUB socket."""

    def __init__(self, path: Path, clock: _Clock, tz: ZoneInfo) -> None:
        self.clock = clock
        self.tz = tz
        self.file = AuditFile(path, 512 * 1024 * 1024, tz)
        self.news_db = path.parent / NEWS_HISTORY_DB.name

    def send_multipart(self, frames: list[bytes]) -> None:
        # As pm-audit's AuditProcess._receive_one_message.
        topic, payload = decode(frames)
        ns = self.clock.ns + RECEIPT_LATENCY_NS
        now = datetime.fromtimestamp(ns // SEC, timezone.utc) + timedelta(
            microseconds=ns % SEC // 1000
        )
        line = f"[{now.isoformat(timespec='milliseconds')}] [{topic}] [{_meta_section(frames)}] {json.dumps(payload)}"  # fmt: skip
        self.file.write(now.astimezone(self.tz).date().isoformat(), [line])
        # pm-market-sim hears the same message, on its own clock.
        observe_engine(self.news_db, frames, ns + SIM_CLOCK_OFFSET_NS)

    def close(self, linger: int | None = None) -> None:
        """The engine closing its PUB socket at shutdown; pm-audit runs on."""

    def finish(self) -> None:
        self.file.close()


class _NoSocket:
    def close(self, linger: int | None = None) -> None:
        pass


class Session:
    """One engine run, commands sent as gateways send them.

    Each command advances the clock by :data:`STEP_NS`; :meth:`wait` moves
    it on further. Times are engine ns; :meth:`receipt` gives the receipt
    time the audit trail (and so every read model) shows for "now".
    """

    def __init__(self, data: Path, config_yaml: str, start_ns: int, seed: str) -> None:  # fmt: skip
        self.data = data
        self.seed = seed
        self.clock = _Clock(start_ns)
        self._count = 0
        source = data.parent / "engine_config.yaml"
        source.write_text(config_yaml, encoding="utf-8")
        artifact = data.parent / "deployed" / "engine_config.json"
        compiled = deploy(source, artifact)
        self.config = compiled.engine
        self._text = artifact.read_text(encoding="utf-8")
        self.tick_decimals = {s: c.tick_decimals for s, c in compiled.engine.symbols.items()}  # fmt: skip
        self.tz = ZoneInfo(compiled.engine.locale.session_timezone or "UTC")

    @contextmanager
    def running(self) -> Generator[Session]:
        """The engine started, run 1; shut down (and the file closed) after."""
        self.data.mkdir(parents=True, exist_ok=True)
        recorder = _Recorder(self.data / "audit.log", self.clock, self.tz)
        models_clock.reset_clock_for_tests()
        with ExitStack() as stack:
            stack.enter_context(mock.patch.object(models_clock, "time", self.clock))
            stack.enter_context(mock.patch.object(engine_main, "make_puller", lambda _: _NoSocket()))  # fmt: skip
            self.pub = CausalPublisher(SequencedPublisher(recorder))
            stack.enter_context(mock.patch.object(engine_main, "make_publisher", lambda _: self.pub))  # fmt: skip
            stack.enter_context(mock.patch.object(engine_main, "_deployed_config", lambda: (self.config, self._text)))  # fmt: skip
            stack.enter_context(
                mock.patch.multiple(
                    engine_main,
                    DATA_DIR=self.data,
                    GTC_ORDERS_FILE=self.data / "gtc_orders.json",
                    GTC_COMBOS_FILE=self.data / "gtc_combos.json",
                    BOOK_STATS_FILE=self.data / "book_stats.json",
                    SCHEDULE_DAY_FILE=self.data / "schedule_day.json",
                )
            )
            reset_trade_ids_for_tests()
            set_run_seq(1)
            try:
                self.engine = engine_main.Engine(config_path=None)
                # Every maintenance pass publishes what is due (the snapshot
                # throttle reads the real clock, which a script outruns).
                self.engine.snapshot_interval_sec = 0.0
                self.engine.auction_indicative_interval_sec = 0.0
                self.engine._startup(1)
                yield self
                self.engine._shutdown()
            finally:
                recorder.finish()
                models_clock.reset_clock_for_tests()

    # -- time -------------------------------------------------------------

    @property
    def now(self) -> int:
        return self.clock.ns

    def receipt(self, ns: int | None = None) -> int:
        """Receipt time (as the trail stamps it, to the millisecond)."""
        t = (self.clock.ns if ns is None else ns) + RECEIPT_LATENCY_NS
        return t - t % MS

    def wait(self, ns: int) -> None:
        self.clock.ns += ns

    # -- commands ---------------------------------------------------------

    def send(self, message: list[bytes]) -> None:
        """A gateway's command (a builder's frames): a root envelope, echoed
        into the trail, dispatched with its cause set, then a maintenance
        pass."""
        topic, payload = decode(message)
        msg = new_ulid()
        frames = [*message, envelope_frame(msg, "", msg)]
        recorded = self.engine._echo_command(topic, frames)
        self.pub.set_cause(decode_push_envelope(frames) if recorded else None)
        try:
            self.engine._dispatch_pull_message(topic, payload)
        finally:
            self.pub.clear_cause()
        self.engine._run_maintenance()
        self.clock.ns += STEP_NS

    def order_id(self) -> str:
        """A fresh order id, the same on every recording of this seed."""
        self._count += 1
        return hashlib.sha256(f"{self.seed}:{self._count}".encode()).hexdigest()[:32]

    def connect(self, *gateways: str) -> None:
        for gw in gateways:
            self.send(make_gateway_connect(gateway_id=gw))

    def phase(self, state: str) -> None:
        self.send(make_session_transition(to_state=state))

    def order(
        self,
        gateway: str,
        symbol: str,
        side: Side,
        qty: int,
        price: int | None,
        *,
        order_type: OrderType = OrderType.LIMIT,
        tif: TIF = TIF.DAY,
        stop: int | None = None,
        visible: int | None = None,
    ) -> str:
        """Send a new order; its id."""
        order = Order.create(
            symbol=symbol,
            side=side,
            order_type=order_type,
            quantity=qty,
            gateway_id=gateway,
            tif=tif,
            price_ticks=price,
            stop_price_ticks=stop,
            visible_qty=visible,
            tick_decimals=self.tick_decimals[symbol],
        )
        order.id = self.order_id()
        self.send(make_order_new(**OrderNew.from_dict(order.to_dict()).to_dict()))
        return order.id

    def cancel(self, order_id: str, gateway: str) -> None:
        self.send(make_order_cancel(order_id=order_id, gateway_id=gateway))

    def amend(self, order_id: str, gateway: str, *, price_ticks: int | None = None, qty: int | None = None) -> None:  # fmt: skip
        symbol = self._symbol_of(order_id)
        price = None if price_ticks is None else price_ticks / 10 ** self.tick_decimals[symbol]  # fmt: skip
        self.send(make_order_amend(order_id=order_id, gateway_id=gateway, price=price, qty=qty))  # fmt: skip

    def quote(self, gateway: str, symbol: str, bid: int, ask: int, qty: int, quote_id: str) -> None:  # fmt: skip
        self.send(
            make_quote_new(
                gateway_id=gateway,
                symbol=symbol,
                tick_decimals=self.tick_decimals[symbol],
                bid_price_ticks=bid,
                bid_qty=qty,
                ask_price_ticks=ask,
                ask_qty=qty,
                tif="DAY",
                quote_id=quote_id,
            )
        )

    def halt(self, gateway: str, symbol: str, note: str) -> None:
        self.send(make_symbol_halt(gateway_id=gateway, symbol=symbol, note=note))

    def resume(self, gateway: str, symbol: str, note: str) -> None:
        self.send(make_symbol_resume(gateway_id=gateway, symbol=symbol, note=note))

    # -- the book -----------------------------------------------------------

    def _symbol_of(self, order_id: str) -> str:
        symbol = self.symbol_of(order_id)
        if symbol is None:
            raise KeyError(f"order {order_id} is not resting")
        return symbol

    def symbol_of(self, order_id: str) -> str | None:
        """The symbol whose book holds *order_id*, if it rests."""
        for symbol, book in self.engine.books.items():
            if book.get_order(order_id) is not None:
                return symbol
        return None

    def resting(self, order_id: str) -> bool:
        """Whether *order_id* still rests (open, with quantity left)."""
        for book in self.engine.books.values():
            order = book.get_order(order_id)
            if order is not None:
                return order.remaining_qty > 0 and order.status.name in ("NEW", "PARTIAL")  # fmt: skip
        return False

    def best(self, symbol: str) -> tuple[int | None, int | None]:
        """The best bid and ask (ticks) now, as the engine holds them."""
        book = self.engine.books[symbol]
        return book.best_bid_ticks(), book.best_ask_ticks()

    def last(self, symbol: str) -> int:
        """The last trade price (ticks), or the configured reference."""
        book = self.engine.books[symbol]
        return int(book.last_trade_price if book.last_trade_price is not None else book.last_buy_price or 0)  # fmt: skip

    def levels(self, symbol: str, side: Side) -> list[tuple[int, int]]:
        """The displayed (price ticks, qty) levels of one side, best first."""
        rows = self.engine.books[symbol].snapshot()["bids" if side == Side.BUY else "asks"]  # fmt: skip
        scale = 10 ** self.tick_decimals[symbol]
        return [(round(r["price"] * scale), int(r["qty"])) for r in rows]

    def halted(self, symbol: str) -> bool:
        """Whether *symbol* is halted now (a breaker or an instructor halt)."""
        return bool(self.engine._halted_symbols.get(symbol))

    def side_of(self, order_id: str) -> Side | None:
        for book in self.engine.books.values():
            order = book.get_order(order_id)
            if order is not None:
                return Side(order.side)
        return None

    def orders_of(self, gateway: str, symbol: str) -> list[str]:
        """Every order of *gateway* resting in *symbol* now."""
        book = self.engine.books[symbol]
        return sorted(i for i, o in book._order_index.items() if o.gateway_id == gateway and self.resting(i))  # fmt: skip
