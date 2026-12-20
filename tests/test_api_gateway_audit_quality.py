"""Market quality: ``/market/{symbol}/quality`` (Audit GUI AG15, design
§3.1-§3.3; §11.2 scenario 11).

Spreads are weighted by the time each recorded observation was valid, never
per event; gap, halt, one-sided and unobserved time is excluded and reported;
effective spread, price impact and realized spread use the taker's side and
the last eligible mid before the trade; auction prints are counted, never
benchmarked against the continuous market.
"""

from __future__ import annotations

from typing import Any

import pytest

from edumatcher.audit.service import quality
from edumatcher.audit.service.market import Observation, Span
from tests.audit_gui_world import World, build, make_audit_app
from tests.test_api_gateway_audit import _all_events, _get, _snapshot


def _obs(start: int, end: int, bid: int, ask: int | None, qty: int = 10) -> Observation:
    return Observation(0, start, ((bid, qty),), ((ask, qty),) if ask is not None else (), end)  # fmt: skip


# --- The time weighting ---------------------------------------------------------


def test_spreads_are_weighted_by_time_not_by_event() -> None:
    """One long quote at a 2-tick spread, then a burst of short ones at 10:
    the time-weighted spread is close to 2; an event average would be 9.2."""
    observations = [_obs(0, 1000, 100, 102)] + [_obs(1000 + i, 1001 + i, 100, 110) for i in range(9)]  # fmt: skip
    q = quality.compute(
        observations, gaps=[], halts=[], phases=[Span("CONTINUOUS", 0, 1009)], trades=[],
        start=0, end=1009, horizons=(), depth_ticks=5, last=1009,
    )  # fmt: skip
    spread = q["quoted_spread"]["ticks"]
    assert spread == pytest.approx((2 * 1000 + 10 * 9) / 1009)
    assert spread < 2.1  # the event mean would be (2 + 9 * 10) / 10 = 9.2


def test_the_window_is_partitioned_and_nothing_is_counted_twice() -> None:
    observations = [_obs(0, 100, 100, 102), _obs(150, 300, 100, None), _obs(300, 400, 100, 104)]  # fmt: skip
    q = quality.compute(
        observations,
        gaps=[Span("gap", 100, 150)],
        halts=[Span("halt", 320, 360)],
        phases=[Span("CONTINUOUS", 0, 500)],
        trades=[], start=0, end=500, horizons=(), depth_ticks=5, last=500,
    )  # fmt: skip
    c = q["coverage"]
    assert c["excluded"] == {"gap_ns": 50, "halt_ns": 40, "unobserved_ns": 100, "other_phase_ns": 0, "one_sided_ns": 150}  # fmt: skip
    assert c["eligible_ns"] == 100 + 60
    assert c["eligible_ns"] + sum(c["excluded"].values()) == c["window_ns"] == 500
    assert q["quoted_spread"]["ticks"] == pytest.approx((2 * 100 + 4 * 60) / 160)
    assert q["presence"]["two_sided_share"] == pytest.approx(160 / (160 + 150))


def test_trade_benchmarks_follow_the_formulas() -> None:
    """A taker BUY at 103 against a 100/102 book (mid 101), the mid 2 ticks
    higher 10 ns later: effective 4, impact 4, realized 0 ticks."""
    observations = [_obs(0, 50, 100, 102), _obs(50, 200, 102, 104)]
    trades = [
        quality.Trade(0, 40, 103, 5, "BUY", "t1"),
        quality.Trade(0, 45, 101, 5, "SELL", "t2"),
        quality.Trade(0, 0, 101, 5, "BUY", "t3"),  # no observation before it
        quality.Trade(0, 60, 101, 7, "AUCTION", "t4"),
    ]
    q = quality.compute(
        observations, gaps=[], halts=[], phases=[Span("CONTINUOUS", 0, 200)], trades=trades,
        start=0, end=200, horizons=(10,), depth_ticks=5, last=200,
    )  # fmt: skip
    t = q["trades"]
    assert (t["total"], t["auction_prints"], t["no_mid_before"], t["benchmarked"]) == (
        4,
        1,
        1,
        2,
    )
    eff = q["effective_spread"]
    # BUY: 2 * (103 - 101) = 4; SELL: -2 * (101 - 101) = 0.
    assert eff["trade_weighted"]["ticks"] == pytest.approx(2.0)
    assert eff["share_weighted"]["ticks"] == pytest.approx((4 * 5 + 0 * 5) / 10)
    (h,) = q["horizons"]
    # mid(t+10): t=40 -> 50 (new book 102/104, mid 103); t=45 -> 55 (mid 103).
    # impact BUY: 2 * (103 - 101) = 4; SELL: -2 * (103 - 101) = -4.
    assert h["price_impact"]["trade_weighted"]["ticks"] == pytest.approx(0.0)
    # realized BUY: 2 * (103 - 103) = 0; SELL: -2 * (101 - 103) = 4.
    assert h["realized_spread"]["trade_weighted"]["ticks"] == pytest.approx(2.0)
    assert h["n"] == 2


def test_a_horizon_beyond_the_evidence_is_not_covered() -> None:
    observations = [_obs(0, 100, 100, 102)]
    trades = [quality.Trade(0, 90, 102, 1, "BUY", "t")]
    q = quality.compute(
        observations, gaps=[], halts=[], phases=[Span("CONTINUOUS", 0, 100)], trades=trades,
        start=0, end=100, horizons=(50,), depth_ticks=5, last=100,
    )  # fmt: skip
    (h,) = q["horizons"]
    assert (h["n"], h["excluded"]["not_covered"]) == (0, 1)
    assert h["price_impact"]["trade_weighted"] is None


# --- The route ------------------------------------------------------------------


@pytest.fixture(scope="module")
def gap(tmp_path_factory: pytest.TempPathFactory) -> tuple[World, Any, str]:
    world = build(tmp_path_factory.mktemp("gap"), gap=True)
    app = make_audit_app(world)
    return world, app, _snapshot(app)


def _quality(app: Any, sid: str, extra: str = "") -> dict[str, Any]:
    status, body = _get(app, f"/market/AAA/quality?snapshot_id={sid}{extra}")
    assert status == 200, body
    return body


def test_a_gap_and_a_halt_are_excluded_and_their_time_reported(
    gap: tuple[World, Any, str],
) -> None:
    """Scenario 11: the heatmap hatches both; the time-weighted spread
    excludes them and says how long they were."""
    _, app, sid = gap
    heat = _get(app, f"/market/AAA/heatmap?snapshot_id={sid}")[1]
    masks = {m["kind"]: int(m["to_ns"]) - int(m["from_ns"]) for m in heat["masks"]}
    assert set(masks) == {"gap", "halt"}
    q = _quality(app, sid)
    c = q["coverage"]
    excluded = {k: int(v) for k, v in c["excluded"].items()}
    assert excluded["gap_ns"] == masks["gap"]
    assert excluded["halt_ns"] == masks["halt"]
    assert int(c["eligible_ns"]) + sum(excluded.values()) == int(c["window_ns"])
    assert int(c["window_ns"]) == int(q["to_ns"]) - int(q["from_ns"])
    assert q["quoted_spread"]["ticks"] > 0 and q["quoted_spread"]["weighting"] == "time"


def test_auction_prints_are_counted_never_benchmarked(
    gap: tuple[World, Any, str],
) -> None:
    _, app, sid = gap
    trades = _all_events(app, sid, "&topic=trade.executed&symbol=AAA")
    auction = sum(e["fields"]["aggressor_side"] == "AUCTION" for e in trades)
    t = _quality(app, sid)["trades"]
    assert (t["total"], t["auction_prints"]) == (len(trades), auction)
    assert auction > 0
    assert t["benchmarked"] + t["no_mid_before"] + t["outside_continuous"] == t["total"] - t["auction_prints"]  # fmt: skip


def test_the_effective_spread_uses_the_last_book_before_each_trade(
    gap: tuple[World, Any, str],
) -> None:
    """Recomputed from the raw records: the last two-sided book.AAA strictly
    before each continuous trade, valid until a phase change, an uncross, a
    halt or lost records (an eseq jump)."""
    _, app, sid = gap
    q = _quality(app, sid)
    book: tuple[int, int] | None = None
    eseq: int | None = None
    values: list[tuple[int, int]] = []
    for e in _all_events(app, sid):
        if e["eseq"] is not None and eseq is not None and e["eseq"] != eseq + 1:
            book = None
        eseq = e["eseq"] if e["eseq"] is not None else eseq
        topic = e["topic"]
        if (
            topic.startswith(("auction.result", "circuit_breaker.halt"))
            or topic == "session.state"
        ):
            book = None
        elif topic == "book.AAA":
            bids, asks = e["fields"].get("bids") or [], e["fields"].get("asks") or []
            book = (round(bids[0]["price"] * 100), round(asks[0]["price"] * 100)) if bids and asks else None  # fmt: skip
        elif topic == "trade.executed" and e["symbol"] == "AAA" and book is not None:
            side = e["fields"]["aggressor_side"]
            if side in ("BUY", "SELL"):
                sign = 1 if side == "BUY" else -1
                values.append((sign * (2 * e["fields"]["price_ticks"] - book[0] - book[1]), e["fields"]["quantity"]))  # fmt: skip
    eff = q["effective_spread"]
    assert q["trades"]["benchmarked"] == len(values) > 0
    assert eff["trade_weighted"]["ticks"] == pytest.approx(
        sum(v for v, _ in values) / len(values)
    )
    assert eff["share_weighted"]["ticks"] == pytest.approx(sum(v * n for v, n in values) / sum(n for _, n in values))  # fmt: skip


def test_horizons_are_enumerated_and_units_stated(gap: tuple[World, Any, str]) -> None:
    _, app, sid = gap
    q = _quality(app, sid, "&horizons=1s,5s&depth=3")
    assert [h["horizon"] for h in q["horizons"]] == ["1s", "5s"]
    assert q["depth"]["within_ticks"] == 3
    assert q["quoted_spread"]["money"] is not None and q["tick_decimals"] == 2
    for key in ("quoted_spread", "effective_spread", "price_impact", "realized_spread", "depth", "presence"):  # fmt: skip
        assert q["metrics"][key]["definition"], key
    assert _get(app, f"/market/AAA/quality?snapshot_id={sid}&horizons=7s")[0] == 400
    assert _get(app, f"/market/AAA/quality?snapshot_id={sid}&depth=0")[0] == 400
    assert (
        _get(app, f"/market/ZZZ/quality?snapshot_id={sid}")[1]["error"]["code"]
        == "UNKNOWN_ENTITY"
    )


def test_a_window_clips_the_measures(gap: tuple[World, Any, str]) -> None:
    _, app, sid = gap
    whole = _quality(app, sid)
    lo, hi = int(whole["from_ns"]), int(whole["to_ns"])
    mid = (lo + hi) // 2
    half = _quality(app, sid, f"&from={lo}&to={mid}")
    assert int(half["coverage"]["window_ns"]) == mid - lo
    assert half["trades"]["total"] <= whole["trades"]["total"]
