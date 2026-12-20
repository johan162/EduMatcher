"""A reopen publishes its resume before its uncross (WP-5 soak §3.3).

The engine lifts a halt and then uncrosses; the reopening print can release
stops whose trades trip a new halt. The resume used to be published after
the whole uncross, so a subscriber saw the new halt and then the old resume,
and took the symbol for trading while the engine refused orders.

Contract: every reopen path publishes ``circuit_breaker.resume`` first, then
the auction's prints and its stop cascade, then any new halt. A dispatch is
atomic: trades it already matched are published even after a halt one of
them tripped, and that halt binds from the next command on.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

import pytest

import edumatcher.engine.main as engine_main
from edumatcher.engine.circuit_breaker import CircuitBreakerConfig, CircuitBreakerLevel
from edumatcher.engine.config_loader import SymbolConfig
from edumatcher.engine.main import Engine
from edumatcher.models.clock import now_ns
from edumatcher.models.order import OrderType, Side
from tests.engine_harness import (
    SYMBOL,
    FakeSock,
    all_msgs,
    connect,
    make_engine,
    msgs,
    order_payload,
)

ADMIN = "ADM01"
SELLER = "GW01"
BUYER = "GW02"
MIN = 60_000_000_000


def _engine(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> tuple[Engine, FakeSock]:
    monkeypatch.setattr(engine_main, "DATA_DIR", tmp_path)
    cb = CircuitBreakerConfig(
        symbol=SYMBOL, levels=[CircuitBreakerLevel("L1", 0.05, 5 * MIN)]
    )
    engine, pub = make_engine(
        monkeypatch,
        tmp_path,
        gateways=(SELLER, BUYER, ADMIN),
        admin_gateways=(ADMIN,),
        symbol_configs={
            SYMBOL: SymbolConfig(name=SYMBOL, last_buy_price=100.0, circuit_breaker=cb)
        },
        sessions_enabled=True,
    )
    engine._load_config()
    connect(engine, SELLER, BUYER, ADMIN)
    for state in ("PRE_OPEN", "OPENING_AUCTION", "CONTINUOUS"):
        engine._handle_session_transition({"to_state": state})
    # A 6 % move from the seeded 100.00 trips L1.
    engine._check_circuit_breaker(SYMBOL, 10600, now_ns())
    assert engine._halted_symbols[SYMBOL]
    return engine, pub


def _limit(engine: Engine, gw: str, side: Side, price: float, qty: int = 10) -> None:
    engine._handle_new_order(order_payload(side, OrderType.LIMIT, qty, gw, price=price))


def _timed(engine: Engine) -> None:
    engine._circuit_breakers[SYMBOL].resume_at_ns = 0
    engine._flush_circuit_breakers()


def _operator(engine: Engine) -> None:
    engine._handle_symbol_resume({"gateway_id": ADMIN, "symbol": SYMBOL})


def _backstop(engine: Engine) -> None:
    engine._run_closing_backstop()


REOPENS = [_timed, _operator, _backstop]


def _wire(pub: FakeSock) -> list[tuple[str, dict[str, Any]]]:
    """The symbol's halts, resumes, prints and auction results, in order."""
    keep = (
        f"circuit_breaker.halt.{SYMBOL}",
        f"circuit_breaker.resume.{SYMBOL}",
        f"auction.result.{SYMBOL}",
    )
    return [
        (t, p)
        for t, p in all_msgs(pub)
        if t in keep or (t.startswith("trade.executed") and p.get("symbol") == SYMBOL)
    ]


def _kinds(wire: list[tuple[str, dict[str, Any]]]) -> list[str]:
    out = []
    for t, p in wire:
        if t.startswith("trade.executed"):
            out.append(f"trade@{p['price']:g}")
        else:
            out.append(t.split(".")[-2])
    return out


def _ioc_ack(engine: Engine, pub: FakeSock) -> dict[str, Any]:
    pub.sent.clear()
    engine._handle_new_order(
        order_payload(Side.BUY, OrderType.IOC, 1, BUYER, price=200.0)
    )
    (ack,) = msgs(pub, f"order.ack.{BUYER}")
    return ack


@pytest.mark.parametrize("reopen", [_timed, _operator])
def test_a_halt_the_reopen_cascade_trips_is_published_after_the_resume(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, reopen: Callable[[Engine], None]
) -> None:
    """The LVS chain: the print releases a buy stop, its trade at 112.00
    moves the price 9.8 % from the reference and halts the symbol again.
    (The closing backstop's cascade trips nothing:
    test_engine_close_breaker.py.)"""
    engine, pub = _engine(monkeypatch, tmp_path)
    _limit(engine, BUYER, Side.BUY, 100.0)
    _limit(engine, SELLER, Side.SELL, 100.0)
    _limit(engine, SELLER, Side.SELL, 112.0)
    engine._handle_new_order(
        order_payload(Side.BUY, OrderType.STOP, 10, BUYER, stop_price=100.0)
    )
    pub.sent.clear()

    reopen(engine)

    # auction.result closes the uncross, after its stop cascade.
    assert _kinds(_wire(pub)) == [
        "resume",
        "trade@100",
        "trade@112",
        "halt",
        "result",
    ]
    assert engine._halted_symbols[SYMBOL] is True
    ack = _ioc_ack(engine, pub)
    assert (ack["accepted"], ack["reject_code"]) == (False, "CIRCUIT_BREAKER_ACTIVE")


@pytest.mark.parametrize("reopen", REOPENS)
def test_a_normal_reopen_resumes_before_its_print(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, reopen: Callable[[Engine], None]
) -> None:
    engine, pub = _engine(monkeypatch, tmp_path)
    _limit(engine, BUYER, Side.BUY, 100.0)
    _limit(engine, SELLER, Side.SELL, 100.0)
    pub.sent.clear()

    reopen(engine)

    assert _kinds(_wire(pub)) == ["resume", "trade@100", "result"]
    assert engine._halted_symbols[SYMBOL] is False
    assert _ioc_ack(engine, pub)["accepted"] is True


@pytest.mark.parametrize("reopen", [_timed, _operator])
def test_a_no_trade_reopen_resumes_before_its_result(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, reopen: Callable[[Engine], None]
) -> None:
    """Nothing crosses: the auction result reports no print. (The closing
    backstop runs no auction for a book that does not cross.)"""
    engine, pub = _engine(monkeypatch, tmp_path)
    _limit(engine, BUYER, Side.BUY, 99.0)
    pub.sent.clear()

    reopen(engine)

    assert _kinds(_wire(pub)) == ["resume", "result"]
    assert engine._halted_symbols[SYMBOL] is False
    assert _ioc_ack(engine, pub)["accepted"] is True
