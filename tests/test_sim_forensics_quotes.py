"""tools/sim_forensics checks C8 (a quote's lifecycle) and C10 (one quote per
gateway and symbol), from the audit.

Each test writes a small audit tape: one chain per dispatch, the messages
in the order the engine publishes them.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.sim_forensics_world import OpenDataset, opener
from edumatcher.sim_forensics import checks  # noqa: F401,E402  (registers the checks)
from edumatcher.sim_forensics.registry import REGISTRY, Outcome  # noqa: E402

GW = "MM01"


@pytest.fixture
def open_ds() -> Iterator[OpenDataset]:
    yield from opener()


def ack(qid: str, bid: str = "B1", ask: str = "A1") -> tuple[str, dict[str, Any]]:
    return (f"quote.ack.{GW}", {"quote_id": qid, "accepted": True, "bid_order_id": bid, "ask_order_id": ask})  # fmt: skip


def status(qid: str, st: str) -> tuple[str, dict[str, Any]]:
    return (f"quote.status.{GW}", {"quote_id": qid, "status": st})


def trade(tid: str, buy: str, sell: str = "X") -> tuple[str, dict[str, Any]]:
    return ("trade.executed", {"id": tid, "buy_order_id": buy, "sell_order_id": sell})


def fill(oid: str, remaining: int) -> tuple[str, dict[str, Any]]:
    return (f"order.fill.{GW}", {"order_id": oid, "remaining_qty": remaining})


def cancelled(oid: str) -> tuple[str, dict[str, Any]]:
    return (f"order.cancelled.{GW}", {"order_id": oid, "cancel_reason": "QUOTE_LEG_FILLED"})  # fmt: skip


def run(open_ds: OpenDataset, tmp_path: Path, *chains: list[tuple[str, dict[str, Any]]], check: str = "C8") -> Outcome:  # fmt: skip
    data = tmp_path / "data"
    data.mkdir()
    out, n = [], 0
    for c, chain in enumerate(chains):
        for topic, p in chain:
            n += 1
            out.append(
                f"[2026-10-24T07:30:00.000+00:00] [{topic}] "
                f"[seq={n} msg=M{n} chain=C{c}] {json.dumps(p)}\n"
            )
    (data / "audit.log").write_text("".join(out))
    return REGISTRY[check].fn(open_ds(data))


def errors(out: Outcome) -> list[object]:
    return [s["error"] for s in out.samples]


def test_c8_passes_a_quote_whose_bid_fill_ends_it_and_its_ask(
    open_ds: OpenDataset, tmp_path: Path
) -> None:
    """The engine after X8a's fix: ack, ACTIVE, then (in a later dispatch, or
    on entry) the bid's fill inactivates the quote and cancels the ask."""
    out = run(
        open_ds,
        tmp_path,
        [ack("Q1"), status("Q1", "ACTIVE")],
        [status("Q1", "INACTIVE_BID_FILLED"), cancelled("A1"), trade("T1", "B1"), fill("B1", 0)],  # fmt: skip
        [ack("Q2", "B2", "A2"), status("Q2", "ACTIVE"), status("Q2", "INACTIVE_BID_FILLED"), trade("T2", "B2"), fill("B2", 40), cancelled("A2")],  # fmt: skip
    )
    assert out.violations == 0, out.samples
    assert out.note.startswith("2 quotes, 2 inactivated by a fill")


def test_c8_finds_the_x8a_shape(open_ds: OpenDataset, tmp_path: Path) -> None:
    """The engine before the fix: the bid fills on entry before the quote is
    acked, then ACTIVE, the ask rests, and a later order trades with it."""
    out = run(
        open_ds,
        tmp_path,
        [status("Q1", "INACTIVE_BID_FILLED"), trade("T1", "B1"), fill("B1", 0), ack("Q1"), status("Q1", "ACTIVE")],  # fmt: skip
        [trade("T2", "Y", "A1")],
    )
    assert errors(out) == [
        "quote.status before the quote's ack",
        "ACTIVE after the quote ended",
        "sibling not cancelled in the dispatch that inactivated its quote",
        "sibling leg traded after its quote went inactive",
    ]


def test_c8_accepts_a_seeded_quote_and_a_cancel_ack(
    open_ds: OpenDataset, tmp_path: Path
) -> None:
    """A seeded quote has no quote.ack: its legs come from their order.acks.
    A quote cancel's ack carries no legs and creates no quote."""
    seed = [
        (f"order.ack.{GW}", {"order_id": "S1", "accepted": True, "is_seed": True, "side": "BUY", "quote_id": "SEED-1"}),  # fmt: skip
        (f"order.ack.{GW}", {"order_id": "S2", "accepted": True, "is_seed": True, "side": "SELL", "quote_id": "SEED-1"}),  # fmt: skip
        status("SEED-1", "ACTIVE"),
    ]
    out = run(
        open_ds,
        tmp_path,
        seed,
        [status("SEED-1", "INACTIVE_ASK_FILLED"), cancelled("S1"), trade("T1", "Y", "S2"), fill("S2", 0)],  # fmt: skip
        [(f"quote.ack.{GW}", {"quote_id": "SEED-1", "accepted": True, "bid_order_id": "", "ask_order_id": ""})],  # fmt: skip
    )
    assert out.violations == 0, out.samples


def test_c8_finds_a_seed_quotes_sibling_left_resting(
    open_ds: OpenDataset, tmp_path: Path
) -> None:
    seed = [
        (f"order.ack.{GW}", {"order_id": "S1", "accepted": True, "is_seed": True, "side": "BUY", "quote_id": "SEED-1"}),  # fmt: skip
        (f"order.ack.{GW}", {"order_id": "S2", "accepted": True, "is_seed": True, "side": "SELL", "quote_id": "SEED-1"}),  # fmt: skip
        status("SEED-1", "ACTIVE"),
    ]
    out = run(open_ds, tmp_path, seed, [status("SEED-1", "INACTIVE_ASK_FILLED"), trade("T1", "Y", "S2")])  # fmt: skip
    assert errors(out) == [
        "sibling not cancelled in the dispatch that inactivated its quote"
    ]


# --- C10 ------------------------------------------------------------------------


def acked(qid: str, bid: str, ask: str, symbol: str = "AAPL") -> tuple[str, dict[str, Any]]:  # fmt: skip
    return (f"quote.ack.{GW}", {"quote_id": qid, "accepted": True, "symbol": symbol, "bid_order_id": bid, "ask_order_id": ask})  # fmt: skip


def replaced(oid: str) -> tuple[str, dict[str, Any]]:
    return (f"order.cancelled.{GW}", {"order_id": oid, "cancel_reason": "QUOTE_REPLACED"})  # fmt: skip


def test_c10_passes_replacements_that_end_every_earlier_leg(
    open_ds: OpenDataset, tmp_path: Path
) -> None:
    """Q2 replaces Q1 (both legs live); Q3 replaces Q2 after its bid filled
    in part and the policy pulled the ask: the bid's remainder goes too.
    Another symbol's quote is not a replacement."""
    out = run(
        open_ds,
        tmp_path,
        [acked("Q1", "B1", "A1"), status("Q1", "ACTIVE")],
        [replaced("B1"), replaced("A1"), acked("Q2", "B2", "A2"), status("Q2", "ACTIVE")],  # fmt: skip
        [status("Q2", "INACTIVE_BID_FILLED"), cancelled("A2"), trade("T1", "B2"), fill("B2", 40)],  # fmt: skip
        [replaced("B2"), acked("Q3", "B3", "A3")],
        [acked("M1", "MB", "MA", symbol="MSFT")],
        check="C10",
    )
    assert out.violations == 0, out.samples
    assert out.note == "3 legs cancelled QUOTE_REPLACED"


def test_c10_finds_an_earlier_leg_left_live_and_a_replaced_leg_trading(
    open_ds: OpenDataset, tmp_path: Path
) -> None:
    out = run(
        open_ds,
        tmp_path,
        [acked("Q1", "B1", "A1"), status("Q1", "ACTIVE")],
        [replaced("B1"), acked("Q2", "B2", "A2")],  # A1 still rests
        [trade("T1", "B1")],
        check="C10",
    )
    assert [(s["error"], s["order_id"]) for s in out.samples] == [
        ("an earlier leg still live when a new quote was accepted", "A1"),
        ("a replaced leg traded", "B1"),
    ]


def test_c8_accepts_the_same_seed_quote_after_an_engine_restart(
    open_ds: OpenDataset, tmp_path: Path
) -> None:
    """A restart seeds its quotes again under the same ids (2026-11-02)."""
    out = run(
        open_ds,
        tmp_path,
        [ack("SEED-1"), status("SEED-1", "ACTIVE")],
        [status("SEED-1", "CANCELLED")],
        [("system.startup", {"run_seq": 2})],
        [status("SEED-1", "ACTIVE")],
    )
    assert out.violations == 0, out.samples


def seed_acks(qid: str, bid: str, ask: str) -> list[tuple[str, dict[str, Any]]]:
    return [
        (f"order.ack.{GW}", {"order_id": o, "accepted": True, "is_seed": True, "side": s, "symbol": "AAPL", "quote_id": qid})  # fmt: skip
        for o, s in ((bid, "BUY"), (ask, "SELL"))
    ]


def hit_ask_then_restart() -> list[list[tuple[str, dict[str, Any]]]]:
    """Q1's ask is hit in part (the policy pulls the bid), the engine restarts
    and takes the ask's remainder back."""
    return [
        [acked("Q1", "B1", "A1"), status("Q1", "ACTIVE")],
        [status("Q1", "INACTIVE_ASK_FILLED"), cancelled("B1"), trade("T1", "Y", "A1"), fill("A1", 80)],  # fmt: skip
        [("system.startup", {"run_seq": 2})],
        [("system.recovery_item", {"entity_id": "A1", "kind": "ORDER", "outcome": "RESTORED", "symbol": "AAPL"})],  # fmt: skip
    ]


def test_c10_finds_a_restored_remainder_left_live_by_a_seed(
    open_ds: OpenDataset, tmp_path: Path
) -> None:
    out = run(
        open_ds,
        tmp_path,
        *hit_ask_then_restart(),
        [*seed_acks("SEED-1", "S1", "S2"), status("SEED-1", "ACTIVE")],
        check="C10",
    )
    assert [(s["error"], s["order_id"]) for s in out.samples] == [
        ("an earlier leg still live when a new quote was accepted", "A1")
    ]


def test_c10_passes_a_seed_that_clears_a_restored_remainder(
    open_ds: OpenDataset, tmp_path: Path
) -> None:
    out = run(
        open_ds,
        tmp_path,
        *hit_ask_then_restart(),
        [replaced("A1"), *seed_acks("SEED-1", "S1", "S2"), status("SEED-1", "ACTIVE")],
        check="C10",
    )
    assert out.violations == 0, out.samples


def cancel_ack(accepted: bool) -> tuple[str, dict[str, Any]]:
    return (f"quote.cancel_ack.{GW}", {"symbol": "AAPL", "quote_id": "Q1", "accepted": accepted})  # fmt: skip


def test_c10_finds_a_quote_cancel_refused_while_a_remainder_is_live(
    open_ds: OpenDataset, tmp_path: Path
) -> None:
    out = run(
        open_ds,
        tmp_path,
        *hit_ask_then_restart()[:2],
        [cancel_ack(False)],
        check="C10",
    )
    assert [(s["error"], s["order_id"]) for s in out.samples] == [
        ("a quote cancel was refused with a leg still live", "A1")
    ]


def test_c10_passes_a_quote_cancel_that_clears_the_remainder(
    open_ds: OpenDataset, tmp_path: Path
) -> None:
    out = run(
        open_ds,
        tmp_path,
        *hit_ask_then_restart()[:2],
        [("order.cancelled." + GW, {"order_id": "A1"}), cancel_ack(True)],
        [cancel_ack(False)],  # nothing left: a refusal is right
        check="C10",
    )
    assert out.violations == 0, out.samples


def seeded_again_next_day() -> list[list[tuple[str, dict[str, Any]]]]:
    """X66 (wp20): every PRE_OPEN seeds again under the configured id
    (WP-MN05); day 1's seed ended (its legs cancelled) the day before."""
    return [
        [*seed_acks("SEED-1", "S1", "S2"), status("SEED-1", "ACTIVE")],
        [status("SEED-1", "CANCELLED"), cancelled("S1"), cancelled("S2")],
        [("session.transition", {"to_state": "PRE_OPEN"}), *seed_acks("SEED-1", "S3", "S4"), status("SEED-1", "ACTIVE")],  # fmt: skip
    ]


@pytest.mark.parametrize("check", ["C8", "C10"])
def test_a_seed_under_the_same_id_on_a_later_day_is_a_new_quote(
    open_ds: OpenDataset, tmp_path: Path, check: str
) -> None:
    out = run(open_ds, tmp_path, *seeded_again_next_day(), check=check)
    assert out.violations == 0, out.samples


def test_c8_still_finds_an_ended_seed_turning_active_without_a_seeding(
    open_ds: OpenDataset, tmp_path: Path
) -> None:
    out = run(
        open_ds,
        tmp_path,
        *seeded_again_next_day()[:2],
        [status("SEED-1", "ACTIVE")],
    )
    assert errors(out) == ["ACTIVE after the quote ended"]
