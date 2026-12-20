"""WP-TS01: ``time_scale`` divides the circuit-breaker durations.

With ``EM_SPEED=24`` the scheduler runs the trading day 24 times faster than
the wall clock, but the breaker timers are wall-clock nanoseconds: a 3-minute
halt lasted 72 sim minutes (wp12/wp13 soaks). ``time_scale`` scales them back
to sim time. See docs-design/EduMatcher-Sim-Time-Scale-Workplan.md.
"""

from __future__ import annotations

import copy
import textwrap
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from edumatcher.engine.config_loader import engine_config_from_raw, load_engine_config
from tests.engine_harness import make_engine, msgs

S = 1_000_000_000


def _raw(**top: Any) -> dict[str, Any]:
    raw: dict[str, Any] = {
        "simulation": True,
        "symbols": {
            "AAPL": {"last_buy_price": 150.0, "last_sell_price": 151.0},
            "MSFT": {
                "last_buy_price": 300.0,
                "last_sell_price": 301.0,
                "circuit_breaker": {
                    "reference_window_ns": 600 * S,
                    "levels": {"L1": {"halt_duration_ns": 240 * S}},
                    "reopening": {"random_end_max_ns": 48 * S},
                },
            },
        },
        "participants": [{"id": "T1"}],
        "circuit_breaker_defaults": {
            "reference_window_ns": 300 * S,
            "levels": {
                "L1": {"price_shift_pct": 0.04, "halt_duration_ns": 180 * S},
                "L2": {"price_shift_pct": 0.08, "halt_duration_ns": 600 * S},
                "L3": {"price_shift_pct": 0.15, "halt_duration_ns": None},
            },
            "reopening": {
                "random_end_max_ns": 30 * S,
                "expansions": [
                    {"widen_pct": 0.10, "min_duration_ns": 120 * S},
                    {"widen_pct": 0.20, "min_duration_ns": 300 * S},
                ],
            },
        },
    }
    raw.update(top)
    return raw


def _durations(raw: dict[str, Any], sym: str) -> dict[str, Any]:
    cb = engine_config_from_raw(raw).symbols[sym].circuit_breaker
    assert cb is not None
    return {
        "window": cb.reference_window_ns,
        "halts": [lv.halt_duration_ns for lv in cb.levels],
        "tail": cb.reopening.random_end_max_ns,
        "expansions": [e.min_duration_ns for e in cb.reopening.expansions],
    }


class TestScaling:
    def test_the_defaults_are_divided_and_null_stays_null(self) -> None:
        assert _durations(_raw(time_scale=24), "AAPL") == {
            "window": 12_500_000_000,
            "halts": [7_500_000_000, 25_000_000_000, None],
            "tail": 1_250_000_000,
            "expansions": [5 * S, 12_500_000_000],
        }

    def test_a_symbol_override_is_divided_too(self) -> None:
        d = _durations(_raw(time_scale=24), "MSFT")
        assert d["window"] == 25 * S
        assert d["halts"][0] == 10 * S
        assert d["tail"] == 2 * S

    def test_integer_division(self) -> None:
        d = _durations(_raw(time_scale=7), "AAPL")
        assert d["halts"][0] == 180 * S // 7

    def test_one_and_absent_change_nothing(self) -> None:
        unscaled = _durations(_raw(), "AAPL")
        assert _durations(_raw(time_scale=1), "AAPL") == unscaled
        assert unscaled["halts"][0] == 180 * S

    def test_the_scale_is_kept_on_the_config(self) -> None:
        assert engine_config_from_raw(_raw(time_scale=24)).time_scale == 24
        assert engine_config_from_raw(_raw()).time_scale == 1

    def test_the_shared_default_ladder_is_scaled_once_per_symbol(self) -> None:
        """Without a configured ladder every symbol starts from the module's
        default ExpansionLevel objects: scaling them in place would divide
        them once per symbol."""
        raw = _raw(time_scale=24)
        del raw["circuit_breaker_defaults"]["reopening"]["expansions"]
        cfg = engine_config_from_raw(raw)
        for sym in ("AAPL", "MSFT"):
            cb = cfg.symbols[sym].circuit_breaker
            assert cb is not None
            assert [e.min_duration_ns for e in cb.reopening.expansions] == [
                5 * S,
                12_500_000_000,
            ]
        unscaled = engine_config_from_raw(_raw()).symbols["AAPL"].circuit_breaker
        assert unscaled is not None
        assert unscaled.reopening.expansions[0].min_duration_ns == 120 * S

    def test_a_tiny_duration_stays_positive(self) -> None:
        raw = _raw(time_scale=1_000_000_000_000)
        d = _durations(raw, "AAPL")
        assert d["halts"][:2] == [1, 1] and d["expansions"] == [1, 1]
        assert d["window"] == 1 and d["tail"] == 0


class TestRefused:
    def test_not_without_simulation(self) -> None:
        with pytest.raises(ValueError, match="time_scale.*simulation: true"):
            engine_config_from_raw(_raw(time_scale=24, simulation=False))

    def test_one_is_fine_without_simulation(self) -> None:
        assert engine_config_from_raw(_raw(time_scale=1, simulation=False))

    @pytest.mark.parametrize("bad", [0, -24, 1.5, "24", True, None])
    def test_not_a_positive_integer(self, bad: object) -> None:
        with pytest.raises(ValueError, match="'time_scale' must be an integer >= 1"):
            engine_config_from_raw(_raw(time_scale=bad))


class TestVerifier:
    """pm-cverifier (S136) refuses what the loader refuses."""

    def _codes(self, raw: dict[str, Any]) -> list[str]:
        from edumatcher.cverifier import layer2_schema

        return [
            r.code
            for r in layer2_schema.check(raw, Path("x.yaml"))
            if r.path == "time_scale"
        ]

    def test_a_simulation_may_scale(self) -> None:
        assert self._codes(_raw(time_scale=24)) == []

    @pytest.mark.parametrize("bad", [0, -24, 1.5, "24", True, None])
    def test_not_a_positive_integer(self, bad: object) -> None:
        assert self._codes(_raw(time_scale=bad)) == ["S136"]

    def test_not_without_simulation(self) -> None:
        assert self._codes(_raw(time_scale=24, simulation=False)) == ["S136"]
        assert self._codes(_raw(time_scale=1, simulation=False)) == []


class TestLoadOverride:
    def test_the_argument_wins_over_the_file(self, tmp_path: Path) -> None:
        import yaml

        raw = _raw(time_scale=2)
        p = tmp_path / "engine_config.yaml"
        p.write_text(yaml.safe_dump(raw))
        cb = load_engine_config(p, time_scale=24).symbols["AAPL"].circuit_breaker
        assert cb is not None and cb.levels[0].halt_duration_ns == 7_500_000_000
        cb = load_engine_config(p).symbols["AAPL"].circuit_breaker
        assert cb is not None and cb.levels[0].halt_duration_ns == 90 * S

    def test_the_raw_mapping_is_not_changed(self) -> None:
        raw = _raw(time_scale=24)
        before = copy.deepcopy(raw)
        engine_config_from_raw(raw)
        assert raw == before


def test_the_compiled_artifact_holds_the_scaled_values(tmp_path: Path) -> None:
    """Replay and forensics read the artifact system.startup records, so a
    re-run gets the scaled durations without knowing about the scale."""
    from edumatcher.config_artifact import decode, encode
    from edumatcher.config_deploy import compile_config

    src = tmp_path / "engine_config.yaml"
    src.write_text(textwrap.dedent("""\
            simulation: true
            time_scale: 24
            symbols:
              AAPL:
                last_buy_price: 150.0
                last_sell_price: 151.0
            participants:
              - id: T1
            circuit_breaker_defaults:
              levels:
                L1: {price_shift_pct: 0.04, halt_duration_ns: 180000000000}
            """))
    engine = decode(encode(compile_config(src))).engine
    assert engine.time_scale == 24
    cb = engine.symbols["AAPL"].circuit_breaker
    assert cb is not None and cb.levels[0].halt_duration_ns == 7_500_000_000


def test_the_session_status_reply_carries_the_time_scale(monkeypatch, tmp_path) -> None:
    """pm-ai-swarm scales its decisions on a halted symbol by it."""
    engine, pub = make_engine(monkeypatch, tmp_path)
    assert engine._engine_config is not None
    engine._engine_config = replace(engine._engine_config, time_scale=24)
    engine._handle_session_state_request({"gateway_id": "GW01"})
    assert msgs(pub, "system.session_status.GW01")[-1]["time_scale"] == 24
