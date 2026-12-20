"""pm-market-sim's core, driven with a logical clock (no sockets)."""

from __future__ import annotations

import math
import sqlite3
import statistics
from contextlib import closing
from pathlib import Path

import pytest

from edumatcher.market_sim.config import SimConfig, SimConfigError
from edumatcher.market_sim.main import (
    DEFAULT_DAY_SEC,
    MarketSim,
    SavedState,
    initial_values,
    load_state,
    save_state,
)
from edumatcher.market_sim.model import TRADING_DAYS_PER_YEAR, SymbolParams
from edumatcher.market_sim.news import NewsConfig
from edumatcher.models.generated import sim as G
from edumatcher.models.message import decode

NO_NEWS = NewsConfig(rate_symbol=0.0, rate_sector=0.0, rate_market=0.0)

QUIET = SymbolParams(
    "X", vol=0.3, drift=0.0, jump_rate=0.0, beta_market=0.0, beta_sector=0.0
)


def _cfg(n: int = 2, step: float = 1.0, params: SymbolParams = QUIET) -> SimConfig:
    return SimConfig(
        seed=3,
        step_sec=step,
        overnight_fraction=0.2,
        params={f"S{i}": params for i in range(n)},
        initial={},
        news=NO_NEWS,
    )


def _sim(**kw: object) -> MarketSim:
    cfg = _cfg()
    return MarketSim(cfg, {s: 100.0 for s in cfg.params}, **kw)  # type: ignore[arg-type]


def test_steps_only_in_continuous_trading() -> None:
    sim = _sim()
    sim.on_session("CLOSED", None, 0.0)
    assert not sim.due(10.0)
    sim.on_session("PRE_OPEN", None, 10.0)
    sim.on_session("OPENING_AUCTION", None, 11.0)
    assert not sim.due(12.0)
    sim.on_session("CONTINUOUS", 1000.0, 12.0)
    assert not sim.due(12.5) and sim.due(13.0)
    frames = sim.step(13.0)[-1]
    msg = G.parse_sim_value(frames)
    assert msg.seq == 1 and [v.symbol for v in msg.values] == ["S0", "S1"]
    assert decode(sim.state_frames(13.0))[1]["state"] == "RUNNING"
    sim.on_session("CLOSING_AUCTION", None, 900.0)
    assert not sim.due(1000.0)
    assert decode(sim.state_frames(1000.0))[1]["state"] == "PAUSED"


def test_overnight_move_only_after_a_seen_close() -> None:
    sim = _sim()
    before = dict(sim.model.log_values)
    sim.on_session("PRE_OPEN", None, 0.0)  # first sight: no overnight
    assert sim.model.log_values == before
    sim.on_session("CLOSED", None, 1.0)
    sim.on_session("PRE_OPEN", None, 2.0)
    assert sim.model.log_values != before


def test_a_day_accrues_a_days_variance_whatever_its_length() -> None:
    """A continuous session of 60 s (compressed) or 6.5 h moves as much."""
    cfg = _cfg(n=1, step=1.0)
    sim = MarketSim(cfg, {"S0": 100.0})
    t, rets = 0.0, []
    for _ in range(3000):
        sim.on_session("CONTINUOUS", t + 60.0, t)
        start = sim.model.log_values["S0"]
        for _ in range(60):
            t += 1.0
            sim.step(t)
        rets.append(sim.model.log_values["S0"] - start)
        sim.on_session("CLOSING_AUCTION", None, t)
    day_var = QUIET.vol**2 / TRADING_DAYS_PER_YEAR
    assert statistics.variance(rets) / day_var == pytest.approx(1.0, abs=0.08)


def test_without_a_countdown_a_default_day_is_assumed() -> None:
    sim = _sim()
    sim.on_session("CONTINUOUS", None, 0.0)
    assert sim._day(10.0) == (DEFAULT_DAY_SEC, None)
    sim.on_session("CLOSING_AUCTION", None, 1.0)
    sim.on_session("CONTINUOUS", 101.0, 1.0)
    assert sim._day(51.0) == (100.0, 0.5)


def test_a_stall_is_not_one_huge_move() -> None:
    sim = _sim()
    sim.on_session("CONTINUOUS", None, 0.0)
    calls: list[float] = []

    def step(dt: float, fraction: float | None = None) -> dict[str, float]:
        calls.append(dt)
        return {}

    sim.model.step = step
    sim.step(1000.0)
    assert calls == [pytest.approx(5.0 / DEFAULT_DAY_SEC)]


def test_value_jumps_are_recorded(tmp_path: Path) -> None:
    """Every jump the model makes lands in market_sim_news.db's value_jumps,
    at the step's time and with the value it led to."""
    jumpy = SymbolParams(
        "X", vol=0.0, drift=0.0, jump_rate=2000.0, beta_market=0.0, beta_sector=0.0
    )
    cfg = _cfg(n=2, params=jumpy)
    db = tmp_path / "market_sim_news.db"
    sim = MarketSim(cfg, {"S0": 100.0, "S1": 50.0}, news_history_path=db)
    sim.on_session("CONTINUOUS", 60.0, 0.0)
    expected = []
    for t in range(1, 21):
        before = dict(sim.model.log_values)
        sim.step(float(t))
        for sym, lv in sorted(sim.model.log_values.items()):
            if lv != before[sym]:
                expected.append((t * 10**9, sym, lv - before[sym], math.exp(lv)))
    with closing(sqlite3.connect(db)) as conn:
        rows = conn.execute(
            "SELECT ts_ns, symbol, log_jump, value FROM value_jumps ORDER BY rowid"
        ).fetchall()
    assert expected
    assert [r[:2] for r in rows] == [e[:2] for e in expected]
    for row, want in zip(rows, expected):
        assert row[2:] == pytest.approx(want[2:])


def test_commands_need_an_admin() -> None:
    sim = _sim(admins=frozenset({"OPS01"}))
    refused = decode(
        sim.command({"gateway_id": "trader01", "command_id": "c"}, 0.0)[-1]
    )
    assert refused[0] == "sim.command_ack.TRADER01" and refused[1]["accepted"] is False
    ok = decode(
        sim.command(
            {"gateway_id": "OPS01", "command_id": "c2", "action": "STATUS"}, 0.0
        )[-1]
    )[1]
    assert ok["accepted"] is True and "seq=0" in ok["reason"]


def test_state_round_trip_and_restart_continuity(tmp_path: Path) -> None:
    sim = _sim()
    sim.on_session("CONTINUOUS", None, 0.0)
    for t in range(1, 6):
        sim.step(float(t))
    path = tmp_path / "state.json"
    save_state(path, sim.saved())
    saved = load_state(path)
    assert saved is not None and saved.seq == 5
    again = MarketSim(sim.cfg, saved.values, seq=saved.seq, epoch=saved.epoch + 1)
    assert again.model.values() == pytest.approx(sim.model.values())
    again.on_session("CONTINUOUS", None, 10.0)
    assert G.parse_sim_value(again.step(11.0)[-1]).seq == 6


def test_unreadable_state_is_ignored(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    assert load_state(path) is None
    path.write_text("{not json")
    assert load_state(path) is None


def test_initial_value_precedence() -> None:
    cfg = SimConfig(1, 1.0, 0.2, {s: QUIET for s in "ABCD"}, {"B": 2.0}, NO_NEWS)
    saved = SavedState(1, 0, {"A": 1.0, "B": 9.0})
    vals = initial_values(
        cfg, None, {"C": 3.0}, {"A": 7.0, "B": 7.0, "C": 7.0, "D": 4.0}
    )
    assert vals == {"A": 7.0, "B": 2.0, "C": 3.0, "D": 4.0}
    assert initial_values(cfg, saved, {}, {"C": 5.0, "D": 4.0})["A"] == 1.0
    with pytest.raises(SimConfigError, match="D"):
        initial_values(cfg, None, {}, {"A": 1.0, "C": 1.0})


def test_values_are_published_rounded() -> None:
    sim = _sim()
    sim.on_session("CONTINUOUS", None, 0.0)
    v = G.parse_sim_value(sim.step(1.0)[-1]).values[0].value
    assert v == round(v, 4) and math.isfinite(v)


def test_deviations_widest_first() -> None:
    from edumatcher.market_sim.main import deviations

    out = deviations({"A": 100.0, "B": 50.0, "C": 10.0}, {"A": 101.0, "B": 45.0})
    assert [s for s, _ in out] == ["B", "A"]
    assert out[0][1] == pytest.approx(math.log(0.9))


# --- WP-AIS05: the day's pace after a restart ----------------------------------


def _iso(t: float) -> str:
    from datetime import UTC, datetime

    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


NOW = 1_800_000_000.0


def _status(state: str = "CONTINUOUS", **extra: object) -> dict[str, object]:
    return {"state": state, "sessions_enabled": True, **extra}


def test_a_restart_mid_session_keeps_the_days_length() -> None:
    """Started in continuous trading (an EM_SPEED=24 day: 978 s), the sim
    learns the phase's start and the close from the status reply."""
    sim = _sim()
    sim.on_session_status(
        _status(state_since=_iso(NOW - 300), next={"state": "CLOSING_AUCTION", "at": _iso(NOW + 678)}),  # fmt: skip
        NOW,
    )
    span, fraction = sim._day(NOW)
    assert span == pytest.approx(978.0, abs=0.01)
    assert fraction == pytest.approx(300 / 978, abs=1e-4)
    assert sim.running and sim.due(NOW + 1.0)


def test_an_engine_restart_mid_session_keeps_the_days_length() -> None:
    sim = _sim()
    sim.on_session("CONTINUOUS", NOW + 678, NOW - 300)
    sim.session = None  # system.startup_recovery: re-read the session
    sim.on_session_status(
        _status(state_since=_iso(NOW - 300), next={"state": "CLOSING_AUCTION", "at": _iso(NOW + 678)}),  # fmt: skip
        NOW,
    )
    assert sim._day(NOW)[0] == pytest.approx(978.0, abs=0.01)


def test_a_status_without_since_or_next_assumes_the_default_day() -> None:
    sim = _sim()
    sim.on_session_status(_status(), NOW)
    assert sim._day(NOW) == (DEFAULT_DAY_SEC, None)


def test_a_status_reply_of_the_phase_already_followed_changes_nothing() -> None:
    sim = _sim()
    sim.on_session("CLOSING_AUCTION", None, NOW - 1000)
    sim.on_session("CONTINUOUS", NOW + 500, NOW - 100)
    sim.on_session_status(_status(state_since=_iso(NOW - 50)), NOW)
    span, fraction = sim._day(NOW)
    assert span == 600.0 and fraction == pytest.approx(100 / 600)


# --- WP-AIS07: a malformed command is refused, not fatal -----------------------


@pytest.mark.parametrize(
    "news",
    [
        {"scope": "SYMBOL", "targets": ["S0"], "sentiment": 0.5, "impact": 0.1},
        {"scope": "SYMBOL", "targets": ["S0"], "kind": "EARNINGS", "sentiment": "lots", "impact": 0.1},  # fmt: skip
        {"scope": "SYMBOL", "targets": ["S0"], "kind": "EARNINGS", "sentiment": 0.5},
    ],
)
def test_a_malformed_news_inject_is_refused(news: dict[str, object]) -> None:
    sim = _sim(admins=frozenset({"OPS01"}))
    frames = sim.command({"gateway_id": "OPS01", "command_id": "c", "action": "NEWS_INJECT", "news": news}, 0.0)  # fmt: skip
    topic, ack = decode(frames[-1])
    assert topic == "sim.command_ack.OPS01" and ack["accepted"] is False
    assert sim.news.seq == 0  # nothing published


def test_an_engine_restart_while_open_makes_no_overnight_move() -> None:
    """X77 (wp22, WP-MN29, D10): the restarted engine comes up CLOSED and the
    scheduler catches it up through PRE_OPEN within a second. That CLOSED is
    the restart's, not a close: the values stay. The next real close moves
    them as before."""
    sim = _sim()
    sim.on_session("CONTINUOUS", NOW + 600, NOW - 300)
    before = dict(sim.model.log_values)
    sim.engine_restarted(NOW)
    sim.on_session_status(_status(state="CLOSED"), NOW + 0.1)
    sim.on_session("PRE_OPEN", None, NOW + 0.5)
    sim.on_session("OPENING_AUCTION", None, NOW + 0.6)
    sim.on_session("CONTINUOUS", NOW + 600, NOW + 0.7)
    assert sim.model.log_values == before
    sim.on_session("CLOSING_AUCTION", None, NOW + 600)
    sim.on_session("CLOSED", None, NOW + 610)
    sim.on_session("PRE_OPEN", None, NOW + 3000)
    assert sim.model.log_values != before


def test_an_engine_restart_while_closed_keeps_the_overnight_move() -> None:
    sim = _sim()
    sim.on_session("CLOSING_AUCTION", None, NOW - 100)
    sim.on_session("CLOSED", None, NOW - 90)
    before = dict(sim.model.log_values)
    sim.engine_restarted(NOW)
    sim.on_session_status(_status(state="CLOSED"), NOW + 0.1)
    sim.on_session("PRE_OPEN", None, NOW + 0.5)
    assert sim.model.log_values != before


def test_a_restart_left_closed_until_the_next_day_keeps_its_overnight_move() -> None:
    """Restarted in the closing auction after its end was due, the engine
    stays CLOSED: the next morning's PRE_OPEN is a real open."""
    sim = _sim()
    sim.on_session("CLOSING_AUCTION", None, NOW - 10)
    before = dict(sim.model.log_values)
    sim.engine_restarted(NOW)
    sim.on_session_status(_status(state="CLOSED"), NOW + 0.1)
    sim.on_session("PRE_OPEN", None, NOW + 3000)
    assert sim.model.log_values != before
