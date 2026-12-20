"""tools/sim_forensics check D12 (S32): each circuit-breaker halt,
extension and reopen follows from the trades and the config.

A real engine (s3-complex: TSLA's L1 at 7 %, 10 minutes; a corridor of
10 %, widened by 10 % then 20 %) on a clock the test moves, its audit lines
stamped by that clock: a print 8 % off the reference halts TSLA, crossing
interest 25 % off keeps it from reopening until the corridor has widened
twice, then it reopens there. The audit must pass D12; a planted edit must
be found.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest import mock

import pytest

import edumatcher.models.clock as models_clock
import tests.sim_forensics_features as features
from edumatcher.models.clock import reset_clock_for_tests
from edumatcher.models.order import OrderType, Side
from tests.sim_forensics_world import OpenDataset, opener
from tests.test_sim_forensics_rerun import Recorder
from edumatcher.sim_forensics import checks  # noqa: F401,E402  (registers the checks)
from edumatcher.sim_forensics.registry import REGISTRY  # noqa: E402

T0 = int(datetime(2026, 10, 24, 7, tzinfo=timezone.utc).timestamp()) * 10**9


@pytest.fixture
def open_ds() -> Iterator[OpenDataset]:
    yield from opener()


class Clock:
    """The engine's ``time`` (``models.clock``) and the audit lines' stamp."""

    def __init__(self) -> None:
        self.ns = T0

    def time_ns(self) -> int:
        return self.ns


class StampedRecorder(Recorder):
    """The test recorder, its lines stamped with the clock's time."""

    clock = Clock()

    def _line(
        self, topic: str, msg: str, chain: str, payload: Any, cause: str | None = None
    ) -> None:
        stamp = datetime.fromtimestamp(self.clock.ns / 1e9, timezone.utc).isoformat(timespec="milliseconds")  # fmt: skip
        caused = f" cause={cause}" if cause else ""
        self.lines.append(f"[{stamp}] [{topic}] [seq={self.n} msg={msg}{caused} chain={chain}] {json.dumps(payload)}\n")  # fmt: skip


def halted_and_reopened(data: Path, time_scale: int | None = None) -> Path:
    clock = StampedRecorder.clock = Clock()
    reset_clock_for_tests()
    with mock.patch.object(models_clock, "time", clock), mock.patch.object(features, "Recorder", StampedRecorder):  # fmt: skip
        r = features.Run(data, time_scale)
        r.engine._enforce_collars = (
            False  # the prices below are a collar's business, not D12's
        )
        for mm in ("MM01", "MM02"):
            r.cmd("risk.kill_switch_gateway", {"gateway_id": "OPS01", "target_gateway_id": mm, "symbol": "TSLA", "quotes_only": True})  # fmt: skip
        seed, _ = r.seed["TSLA"]
        cb = r.engine._circuit_breakers["TSLA"]
        ref = cb.reference_price
        assert ref is not None
        clock.ns += 10**9
        jump = int(ref * 1.08)
        r.order(Side.SELL, 10, jump, "TRADER01", sym="TSLA")
        r.order(Side.BUY, 10, jump, "TRADER02", sym="TSLA")  # trips L1
        assert cb.halted
        far = int(ref * 1.25)
        r.order(Side.SELL, 10, far, "TRADER01", sym="TSLA")
        r.order(
            Side.BUY, 10, far, "TRADER02", sym="TSLA"
        )  # rests: the call collects it
        for _ in range(3):  # extend, extend, reopen
            assert cb.resume_at_ns is not None
            clock.ns = cb.resume_at_ns + 1
            r.engine._flush_circuit_breakers()
        assert not cb.halted
        return r.finish()


def a_cascade_at_the_close_and_a_halt_next_day(data: Path) -> Path:
    """The closing print releases a buy stop whose trade is 8 % up: past
    L1, but the close trips no breaker. The next day a print 8 % off the
    reference halts TSLA (2026-12-06 soak, ILMN)."""
    clock = StampedRecorder.clock = Clock()
    reset_clock_for_tests()
    with mock.patch.object(models_clock, "time", clock), mock.patch.object(features, "Recorder", StampedRecorder):  # fmt: skip
        r = features.Run(data)
        r.engine._enforce_collars = False
        for mm in ("MM01", "MM02"):
            r.cmd("risk.kill_switch_gateway", {"gateway_id": "OPS01", "target_gateway_id": mm, "symbol": "TSLA", "quotes_only": True})  # fmt: skip
        cb = r.engine._circuit_breakers["TSLA"]
        ref = cb.reference_price
        assert ref is not None
        clock.ns += 10**9
        r.cmd("session.transition", {"to_state": "CLOSING_AUCTION"})
        r.order(Side.BUY, 10, ref, "TRADER02", sym="TSLA")
        r.order(Side.SELL, 10, ref, "TRADER01", sym="TSLA")
        r.order(Side.SELL, 10, int(ref * 1.08), "TRADER01", sym="TSLA")
        r.order(Side.BUY, 10, 0, "TRADER03", sym="TSLA", kind=OrderType.STOP, stop_price=ref / 100)  # fmt: skip
        r.cmd("session.transition", {"to_state": "CLOSED"})
        assert not cb.halted
        clock.ns += 3600 * 10**9  # overnight: the window empties
        for state in ("PRE_OPEN", "OPENING_AUCTION", "CONTINUOUS"):
            r.cmd("session.transition", {"to_state": state})
        for mm in ("MM01", "MM02"):  # the open seeded them again (WP-MN05)
            r.cmd("risk.kill_switch_gateway", {"gateway_id": "OPS01", "target_gateway_id": mm, "symbol": "TSLA", "quotes_only": True})  # fmt: skip
        for price in (ref, int(ref * 1.08)):
            clock.ns += 10**9
            r.order(Side.SELL, 10, price, "TRADER01", sym="TSLA")
            r.order(Side.BUY, 10, price, "TRADER02", sym="TSLA")
        assert cb.halted
        return r.finish()


def test_the_close_trips_no_breaker_and_the_next_halt_has_its_breach(
    tmp_path: Path, open_ds: OpenDataset
) -> None:
    """X46: D12 holds the close to the engine's rule, so the closing
    cascade's trade past L1 expects no halt. Expecting one, D12 also held
    TSLA halted overnight and found the next day's halt without a breach."""
    data = a_cascade_at_the_close_and_a_halt_next_day(tmp_path / "rec" / "data")
    out = d12(open_ds, tmp_path, (data / "audit.log").read_text())
    assert (out.violations, out.samples) == (0, [])
    assert "breaker halts 1" in out.note


@pytest.fixture(scope="module")
def recorded(tmp_path_factory: pytest.TempPathFactory) -> str:
    return (halted_and_reopened(tmp_path_factory.mktemp("rec") / "data") / "audit.log").read_text()  # fmt: skip


def d12(open_ds: OpenDataset, tmp_path: Path, audit: str) -> Any:
    data = tmp_path / "data"
    data.mkdir()
    (data / "audit.log").write_text(audit)
    return REGISTRY["D12"].fn(open_ds(data))


def test_a_halt_two_extensions_and_a_reopen_pass(
    recorded: str, tmp_path: Path, open_ds: OpenDataset
) -> None:
    out = d12(open_ds, tmp_path, recorded)
    assert (out.violations, out.samples) == (0, [])
    for seen in ("breaker halts 1", "extensions 2", "reopens 1"):
        assert seen in out.note


def _edit(topic: str, **change: Any) -> Callable[[list[str]], list[str]]:
    def edit(lines: list[str]) -> list[str]:
        i = next(k for k, ln in enumerate(lines) if f"[{topic}" in ln)
        head, body = lines[i].split("] {", 1)
        p = json.loads("{" + body)
        for key, f in change.items():
            p[key] = f(p[key])
        lines[i] = f"{head}] {json.dumps(p)}\n"
        return lines

    return edit


def _drop(topic: str) -> Callable[[list[str]], list[str]]:
    return lambda lines: [ln for ln in lines if f"[{topic}" not in ln]


@pytest.mark.parametrize(
    "plant, error",
    [
        (_edit("circuit_breaker.halt.TSLA", reference_price=lambda v: v + 1), "the halt's numbers are not the breach's"),  # fmt: skip
        (_edit("circuit_breaker.halt.TSLA", resume_at_ns=lambda v: v + 10**12), "the halt's call end is not the level's duration"),  # fmt: skip
        (_drop("circuit_breaker.halt.TSLA"), "a print breached a level, but no halt followed"),  # fmt: skip
        (_edit("circuit_breaker.extend.TSLA", corridor_high=lambda v: v + 1), "the extended corridor is not the ladder's"),  # fmt: skip
        (_edit("circuit_breaker.extend.TSLA", resume_at_ns=lambda v: v - 10**11), "the extension's call is shorter than its rung"),  # fmt: skip
    ],
)
def test_d12_names_a_planted_fault(
    recorded: str,
    tmp_path: Path,
    open_ds: OpenDataset,
    plant: Callable[[list[str]], list[str]],
    error: str,
) -> None:
    out = d12(open_ds, tmp_path, "".join(plant(recorded.splitlines(keepends=True))))
    assert error in [s["error"] for s in out.samples]


def test_d12_finds_a_reopen_before_the_calls_end(
    recorded: str, tmp_path: Path, open_ds: OpenDataset
) -> None:
    """The last call's end pushed past the reopen."""
    lines = recorded.splitlines(keepends=True)
    i = max(k for k, ln in enumerate(lines) if "[circuit_breaker.extend.TSLA" in ln)
    lines = _edit("circuit_breaker.extend.TSLA", resume_at_ns=lambda v: v + 10**11)(lines[i:])  # fmt: skip
    out = d12(open_ds, tmp_path, "".join(recorded.splitlines(keepends=True)[:i] + lines))  # fmt: skip
    assert "reopened before the call's end" in [s["error"] for s in out.samples]


def test_a_scaled_day_passes_d12_and_the_re_runs(
    tmp_path: Path, open_ds: OpenDataset
) -> None:
    """WP-TS01: with time_scale 24 the artifact holds TSLA's L1 halt of
    10 minutes as 25 s, and the engine halts for that. D12 and the re-runs
    read the durations from the artifact system.startup records, so they
    agree without knowing about the scale."""
    data = halted_and_reopened(tmp_path / "rec" / "data", time_scale=24)
    audit = (data / "audit.log").read_text()
    assert r"\"time_scale\": 24" in audit  # system.startup's artifact
    halt = next(json.loads(line.split("] ", 3)[3]) for line in audit.splitlines() if "[circuit_breaker.halt.TSLA]" in line)  # fmt: skip
    call_ns = halt["resume_at_ns"] - T0 - 10**9  # halted one second in
    assert 25 * 10**9 <= call_ns <= 25 * 10**9 + 30 * 10**9 // 24
    out = d12(open_ds, tmp_path, audit)
    assert (out.violations, out.samples) == (0, [])
    assert "breaker halts 1" in out.note and "reopens 1" in out.note
    # halted_and_reopened turns the live engine's collars off, which no
    # re-run can know; the features day has a breaker reopen and no such
    # edit.
    ds = open_ds(features.consistent(tmp_path / "day" / "data", time_scale=24))
    for cid in ("E1", "E2", "E4"):
        assert REGISTRY[cid].fn(ds).violations == 0, cid


def a_restart_after_midnight_in_the_session(
    data: Path, next_day: str = "2026-11-10"
) -> Path:
    """X65 (wp20): the engine keeps the breaker windows through a restart
    and starts them afresh only at a new schedule day's PRE_OPEN (WP-MN02).
    A restart after midnight, the session still open: a print 6.3 %
    off the kept window's reference halts nothing; off a window seeded
    afresh from the last buy price it would be 8.6 %, past L1 (7 %): what
    the engine does when the catch-up's PRE_OPEN names a new *next_day*."""
    clock = StampedRecorder.clock = Clock()
    clock.ns = int(datetime(2026, 11, 10, 23, 58, tzinfo=timezone.utc).timestamp()) * 10**9  # fmt: skip
    reset_clock_for_tests()
    with mock.patch.object(models_clock, "time", clock), mock.patch.object(features, "Recorder", StampedRecorder):  # fmt: skip
        r = features.Run(data, schedule_day="2026-11-10")

        def quiet() -> None:
            r.engine._enforce_collars = False
            for mm in ("MM01", "MM02"):
                r.cmd("risk.kill_switch_gateway", {"gateway_id": "OPS01", "target_gateway_id": mm, "symbol": "TSLA", "quotes_only": True})  # fmt: skip

        quiet()
        cb = r.engine._circuit_breakers["TSLA"]
        ref = cb.reference_price
        assert ref is not None
        clock.ns += 10**9
        r.order(Side.SELL, 10, int(ref * 1.05), "TRADER01", sym="TSLA")
        r.order(Side.BUY, 10, int(ref * 1.05), "TRADER02", sym="TSLA")
        before = datetime.fromtimestamp(clock.ns / 1e9, timezone.utc).date()
        clock.ns += 120 * 10**9  # past local midnight, inside the window
        r.restart()
        # A new date where the audit is read (no store names a zone: UTC).
        assert datetime.fromtimestamp(clock.ns / 1e9, timezone.utc).date() > before
        for state in ("PRE_OPEN", "OPENING_AUCTION", "CONTINUOUS"):  # catch-up
            r.cmd("session.transition", {"to_state": state, "schedule_day": next_day})  # fmt: skip
        quiet()
        cb = r.engine._circuit_breakers["TSLA"]
        clock.ns += 10**9
        r.order(Side.SELL, 10, int(ref * 0.96), "TRADER01", sym="TSLA")
        r.order(Side.BUY, 10, int(ref * 0.96), "TRADER02", sym="TSLA")
        assert cb.halted == (next_day != "2026-11-10")
        return r.finish()


@pytest.mark.parametrize("next_day", ["2026-11-10", "2026-11-11"])
def test_d12_keeps_or_renews_the_windows_at_a_restart_as_the_engine_does(
    tmp_path: Path, open_ds: OpenDataset, next_day: str
) -> None:
    """The same schedule day keeps the windows (X65); a new one starts them
    afresh at its PRE_OPEN."""
    out = REGISTRY["D12"].fn(open_ds(a_restart_after_midnight_in_the_session(tmp_path / "data", next_day)))  # fmt: skip
    assert out.violations == 0, out.samples


def test_d12_times_a_reopen_by_its_message_id_not_its_write_time(
    recorded: str, tmp_path: Path, open_ds: OpenDataset
) -> None:
    """X82 (WP-MN34): the engine reopened 100 ms before the call's end;
    pm-audit wrote the line 200 ms after it. By the write time it looked on
    time."""
    from tests.sim_forensics_world import ulid

    lines = recorded.splitlines(keepends=True)
    last_extend = max(k for k, ln in enumerate(lines) if "[circuit_breaker.extend.TSLA" in ln)  # fmt: skip
    resume_at = json.loads(lines[last_extend].split("] ", 3)[3])["resume_at_ns"]
    i = next(k for k, ln in enumerate(lines) if "[circuit_breaker.resume.TSLA" in ln)
    written = datetime.fromtimestamp((resume_at + 200_000_000) / 1e9, timezone.utc).isoformat(timespec="milliseconds")  # fmt: skip
    head, rest = lines[i].split("] ", 1)
    meta_at = rest.index("msg=") + 4
    old = rest[meta_at : rest.index(" ", meta_at)]
    lines[i] = f"[{written}] " + rest.replace(f"msg={old}", f"msg={ulid(resume_at - 100_000_000)}", 1)  # fmt: skip

    out = d12(open_ds, tmp_path, "".join(lines))

    assert "reopened before the call's end" in [s["error"] for s in out.samples]
