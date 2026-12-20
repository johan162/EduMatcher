"""Descriptive aggregates: ``/summary``, ``/participants``, ``/symbols``
(Audit GUI AG14, design §3.1-§3.2; §11.2 scenarios 1, 2 and 6).

Expectations come from the world's tables (``EXECUTIONS``, ``LIVES``,
``OWNER_CANCELS``, ``SYSTEM_CANCELS``, ``TICK_DECIMALS``), never from what
the routes print.
"""

from __future__ import annotations

import re
import statistics
from collections import Counter
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from tests import audit_gui_world as aw
from tests.audit_gui_world import World, build, make_audit_app
from tests.test_api_gateway_audit import _get, _snapshot


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> World:
    return build(tmp_path_factory.mktemp("audit-world"))


@pytest.fixture(scope="module")
def app(base: World) -> Any:
    return make_audit_app(base)


@pytest.fixture(scope="module")
def sid(app: Any) -> str:
    return _snapshot(app)


def _read(app: Any, path: str) -> dict[str, Any]:
    status, body = _get(app, path)
    assert status == 200, body
    return body


def _participants(app: Any, sid: str) -> dict[str, dict[str, Any]]:
    return {
        r["gateway"]: r
        for r in _read(app, f"/participants?snapshot_id={sid}")["participants"]
    }


def _value(v: dict[str, Any]) -> Any:
    return v["value"]


# --- Scenario 1: executions counted once ------------------------------------------


def test_one_venue_execution_per_trade(app: Any, sid: str) -> None:
    summary = _read(app, f"/summary?snapshot_id={sid}")
    assert summary["activity"]["executions"] == len(aw.EXECUTIONS)
    assert summary["activity"]["duplicate_trades"] == 0
    rows = _participants(app, sid)
    for gw in aw.TRADING_GATEWAYS:
        expected = sum(gw in (e.buyer, e.seller) for e in aw.EXECUTIONS)
        assert rows[gw]["executions"] == expected, gw


def test_each_gateway_gets_its_own_side(app: Any, sid: str) -> None:
    for gw in aw.TRADING_GATEWAYS:
        detail = _read(app, f"/participants/{gw}?snapshot_id={sid}")
        by = {s["symbol"]: s for s in detail["symbols"]}
        for symbol in aw.TICK_DECIMALS:
            bought = sum(
                e.qty for e in aw.EXECUTIONS if e.buyer == gw and e.symbol == symbol
            )
            sold = sum(
                e.qty for e in aw.EXECUTIONS if e.seller == gw and e.symbol == symbol
            )
            got = by.get(symbol, {"bought_qty": 0, "sold_qty": 0})
            assert (got["bought_qty"], got["sold_qty"]) == (bought, sold), (gw, symbol)


def test_a_replayed_trade_record_is_reported_not_counted_twice(tmp_path: Path) -> None:
    world = build(tmp_path / "w")
    lines = world.audit_log.read_text().splitlines(keepends=True)
    i = next(k for k, ln in enumerate(lines) if "] [trade.executed] " in ln)
    lines.insert(i + 1, lines[i])
    world.audit_log.write_text("".join(lines))
    app = make_audit_app(world)
    sid = _snapshot(app)
    activity = _read(app, f"/summary?snapshot_id={sid}")["activity"]
    assert (activity["executions"], activity["duplicate_trades"]) == (
        len(aw.EXECUTIONS),
        1,
    )


# --- Scenario 6: cancellations kept apart -----------------------------------------


def test_owner_system_and_quote_replacement_cancels_are_separate(
    app: Any, sid: str
) -> None:
    rows = _participants(app, sid)
    for gw, n in aw.OWNER_CANCELS.items():
        assert rows[gw]["owner_cancels"] == n, gw
    system: Counter[str] = Counter()
    for r in rows.values():
        system.update(r["system_cancels"])
    assert dict(system) == aw.SYSTEM_CANCELS
    mm = rows[aw.MM]
    assert mm["owner_cancels"] == 0
    assert (mm["system_cancels"]["QUOTE_REPLACED"], mm["system_cancels"]["CIRCUIT_BREAKER_HALT"]) == (6, 1)  # fmt: skip
    # Requests are not cancellations: TRADER03 asked four times, and got four.
    assert rows[aw.T3]["commands"]["order.cancel"] == 4
    activity = _read(app, f"/summary?snapshot_id={sid}")["activity"]
    assert activity["owner_cancels"] == sum(aw.OWNER_CANCELS.values())
    assert activity["system_cancels"] == aw.SYSTEM_CANCELS


# --- Ratios ---------------------------------------------------------------------


def test_the_cancelled_order_rate_uses_the_entry_cohort_and_shows_the_censored(
    app: Any, sid: str
) -> None:
    rows = _participants(app, sid)
    for gw in (aw.T1, aw.T2, aw.T3):
        cohort = [f for f in aw.LIVES.values() if f.gateway == gw]
        rate = rows[gw]["cancelled_order_rate"]
        assert (rate["numerator"], rate["denominator"]) == (aw.OWNER_CANCELS[gw], len(cohort))  # fmt: skip
        assert rate["value"] == pytest.approx(aw.OWNER_CANCELS[gw] / len(cohort))
        assert rate["censored"] == sum(f.end == "open" for f in cohort), gw
    assert rows[aw.T1]["cancelled_order_rate"]["censored"] == 1  # the GTC bid


def test_message_to_trade_is_null_without_executions(app: Any, sid: str) -> None:
    rows = _participants(app, sid)
    t2 = rows[aw.T2]["message_to_trade"]
    named = [f for f in aw.LIVES.values() if f.gateway == aw.T2]
    assert t2["numerator"] == len(named) + aw.OWNER_CANCELS[aw.T2]
    assert t2["denominator"] == rows[aw.T2]["executions"] > 0
    assert t2["value"] == pytest.approx(t2["numerator"] / t2["denominator"])
    # The instructor halts and resumes; no order command, no execution.
    ops = rows[aw.OPS]["message_to_trade"]
    assert (ops["value"], ops["numerator"], ops["denominator"]) == (None, 0, 0)
    assert ops["reason"]


def test_the_fill_ratio_follows_the_amendment_policy(app: Any, sid: str) -> None:
    """amend_bid was admitted at 100 and amended down to 60: the policy
    counts the largest quantity it carried, not its final one."""
    detail = _read(app, f"/participants/{aw.T1}?snapshot_id={sid}")
    bbb = next(s for s in detail["symbols"] if s["symbol"] == "BBB")
    lives = [f for f in aw.LIVES.values() if f.gateway == aw.T1 and f.symbol == "BBB"]
    ratio = bbb["fill_ratio"]
    assert ratio["numerator"] == sum(f.filled for f in lives)
    assert ratio["denominator"] == sum(f.qty for f in lives)
    assert (
        ratio["policy"] == detail["metrics"]["fill_ratio"]["policy"] == "max_quantity@1"
    )


def test_lifetimes_are_right_censored(app: Any, sid: str) -> None:
    rows = _participants(app, sid)
    status, body = _get(app, f"/episodes?snapshot_id={sid}&limit=1000&q=kind:order")
    for gw in aw.TRADING_GATEWAYS:
        own = [r for r in body["episodes"] if r["actor"] == gw]
        ended = [int(r["lifetime_ns"]) for r in own if r["lifetime_ns"] is not None]
        life = rows[gw]["lifetime"]
        assert (life["n"], life["censored"]) == (len(ended), len(own) - len(ended)), gw
        assert life["median_ns"] == (
            str(int(statistics.median(ended))) if ended else None
        )


def test_no_quantity_is_summed_across_symbols(app: Any, sid: str) -> None:
    for row in _participants(app, sid).values():
        assert not [k for k in row if re.search(r"qty|shares|volume|value", k)], row
    for row in _read(app, f"/symbols?snapshot_id={sid}")["symbols"]:
        assert row["volume"] >= 0  # per symbol, in its own shares


# --- Scenario 2: two scales, and none -------------------------------------------


def test_each_symbol_keeps_its_own_scale(app: Any, sid: str) -> None:
    rows = {
        r["symbol"]: r for r in _read(app, f"/symbols?snapshot_id={sid}")["symbols"]
    }
    for symbol, decimals in aw.TICK_DECIMALS.items():
        trades = [e for e in aw.EXECUTIONS if e.symbol == symbol]
        r = rows[symbol]
        assert (r["tick_decimals"], r["executions"], r["volume"]) == (decimals, len(trades), sum(e.qty for e in trades))  # fmt: skip
        ticks = sum(e.qty * e.price_ticks for e in trades)
        assert r["value"]["ticks"] == ticks
        assert Decimal(r["value"]["money"]) == Decimal(ticks).scaleb(-decimals)
        assert (r["low"]["ticks"], r["high"]["ticks"]) == (min(e.price_ticks for e in trades), max(e.price_ticks for e in trades))  # fmt: skip
        assert Decimal(r["high"]["money"]) == Decimal(r["high"]["ticks"]).scaleb(
            -decimals
        )


def test_a_symbol_without_a_recorded_scale_has_no_money(tmp_path: Path) -> None:
    world = build(tmp_path / "w")
    text = world.audit_log.read_text()
    world.audit_log.write_text(
        "\n".join(
            re.sub(r', "tick_decimals": 4', "", ln) if '"symbol": "BBB"' in ln else ln
            for ln in text.split("\n")
        )
    )
    app = make_audit_app(world)
    sid = _snapshot(app)
    rows = {
        r["symbol"]: r for r in _read(app, f"/symbols?snapshot_id={sid}")["symbols"]
    }
    bbb = rows["BBB"]
    assert bbb["tick_decimals"] is None
    assert bbb["value"]["ticks"] > 0 and bbb["value"]["money"] is None
    assert bbb["value"]["reason"] == "NO_TICK_SCALE"
    assert bbb["high"]["money"] is None
    assert rows["AAA"]["value"]["money"] is not None


# --- Metadata -------------------------------------------------------------------


def test_every_metric_has_its_definition(app: Any, sid: str) -> None:
    for path in (
        f"/summary?snapshot_id={sid}",
        f"/participants?snapshot_id={sid}",
        f"/participants/{aw.T1}?snapshot_id={sid}",
        f"/symbols?snapshot_id={sid}",
    ):
        body = _read(app, path)
        metrics = body["metrics"]
        assert metrics and body["metrics_version"] >= 1
        for m in metrics.values():
            assert m["label"] and m["unit"] and m["definition"] and m["formula"]
    assert _get(app, f"/participants/NOBODY?snapshot_id={sid}")[1]["error"]["code"] == "UNKNOWN_ENTITY"  # fmt: skip


def test_the_summary_states_scope_evidence_and_findings(app: Any, sid: str) -> None:
    summary = _read(app, f"/summary?snapshot_id={sid}")
    assert summary["scope"]["records"] > 0 and summary["scope"]["runs"] == 1
    assert set(summary["scope"]["gateways"]) >= set(aw.TRADING_GATEWAYS)
    assert summary["scope"]["symbols"] == sorted(aw.TICK_DECIMALS)
    assert summary["findings"]["behaviour"] == {"available": False, "reason": "NO_SCAN", "count": None, "detail": "no `scan` job has succeeded for this snapshot"}  # fmt: skip
    assert summary["findings"]["consistency"]["count"] >= 1
    assert (
        summary["evidence"]["gaps"] == 0 and summary["evidence"]["manifest"] == "absent"
    )
    activity = summary["activity"]
    assert activity["orders_admitted"] == len(aw.LIVES)
    # Each two-sided quote admits two legs; a quote is not an order.
    assert activity["quote_legs"] == 2 * activity["commands"]["quote.new"] > 0
