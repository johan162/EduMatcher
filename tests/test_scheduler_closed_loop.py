"""The scheduler's closed loop with a real engine (Scheduler review 2026-11).

Every test drives the real scheduler functions against a real Engine through
``tests/scheduler_harness.py``: the engine decides what it applies and what
it broadcasts, and the assertions read the engine's state and the
transitions it applied.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta

import pytest

from edumatcher.engine import main as engine_main
from edumatcher.engine.config_loader import DaySchedule, ScheduleConfig
from edumatcher.models.session import SessionState
from edumatcher.scheduler import main as sched
from tests.scheduler_harness import EngineBridge, EngineRef, EngineSub, fast_timeouts

DAY = ("PRE_OPEN", "OPENING_AUCTION", "CONTINUOUS", "CLOSING_AUCTION", "CLOSED")
_HOURS = DaySchedule(
    pre_open="09:00",
    opening_auction_start="09:25",
    continuous_start="09:30",
    closing_auction_start="16:00",
    closing_auction_end="16:05",
)
CFG = ScheduleConfig(
    days={k: _HOURS for k in ("mon", "tue", "wed", "thu", "fri")}
    | {"sat": None, "sun": None},
    holidays=None,
)


@pytest.fixture
def ref(monkeypatch, tmp_path) -> EngineRef:
    fast_timeouts(monkeypatch)
    return EngineRef(monkeypatch, tmp_path)


def _steps(*states: str) -> list[sched._Step]:
    return [sched._Step(s, sched._no_wait) for s in states]


# --- WP-SCH01: only the engine's answer to this request confirms it --------


def test_queued_operator_broadcasts_do_not_confirm_rejected_transitions(
    ref: EngineRef, caplog: pytest.LogCaptureFixture
) -> None:
    ref.drive("PRE_OPEN", "OPENING_AUCTION", "CONTINUOUS")
    sub = EngineSub(ref)
    while sub.poll(0):  # the scheduler read the morning's confirmations
        sub.recv_multipart()
    ref.drive("CLOSING_AUCTION", "CLOSED", command_id="OPS-1")  # early close
    bridge = EngineBridge(ref)
    closes: list[int] = []

    with caplog.at_level(logging.WARNING, logger=sched.log.name):
        sched._run_transitions(
            bridge,  # type: ignore[arg-type]
            sub,  # type: ignore[arg-type]
            lambda: True,
            _steps("CLOSING_AUCTION", "CLOSED"),
            None,
            lambda: closes.append(1),
        )

    assert bridge.transitions() == []  # both rejected by the CLOSED engine
    unconfirmed = [r for r in caplog.records if "no confirmation" in r.getMessage()]
    assert len(unconfirmed) == 2
    assert closes == []


def test_a_late_state_reply_does_not_answer_the_next_query(ref: EngineRef) -> None:
    sub = EngineSub(ref)
    # The reply to an earlier query that timed out, while the engine was CLOSED.
    ref.engine._handle_session_state_request({"gateway_id": "SCHEDULER"})
    ref.drive("PRE_OPEN", "OPENING_AUCTION", "CONTINUOUS", command_id="OPS-1")

    got = sched._query_engine_state(EngineBridge(ref), sub)  # type: ignore[arg-type]

    assert got is not None and got.value == "CONTINUOUS"


def test_an_operator_broadcast_after_the_send_does_not_confirm(ref: EngineRef) -> None:
    ref.drive("PRE_OPEN", "OPENING_AUCTION", "CONTINUOUS")
    sub = EngineSub(ref)

    def lost_then_operator(to_state: str) -> bool:
        # The scheduler's message is lost; an operator makes the same move.
        ref.drive(to_state, command_id="OPS-2")
        return False

    applied = sched._dispatch_transition(
        EngineBridge(ref, lost_then_operator),  # type: ignore[arg-type]
        sub,  # type: ignore[arg-type]
        "CLOSING_AUCTION",
    )

    assert ref.state == "CLOSING_AUCTION"
    assert applied is False


def test_a_scheduled_day_is_confirmed_step_by_step(ref: EngineRef) -> None:
    bridge = EngineBridge(ref)
    closes: list[int] = []

    done = sched._run_transitions(
        bridge,  # type: ignore[arg-type]
        EngineSub(ref),  # type: ignore[arg-type]
        lambda: True,
        _steps(*DAY),
        None,
        lambda: closes.append(1),
    )

    assert done is True
    assert bridge.transitions() == list(DAY)
    assert ref.state == "CLOSED"
    assert closes == [1]


# --- WP-SCH02: an unknown engine state never replays a closed day ----------


def _at(monkeypatch: pytest.MonkeyPatch, start: str) -> None:
    """Run the schedule clock from ``start`` (session-local) at wall speed."""
    monkeypatch.setattr(
        sched, "_clock", sched._Clock(1.0, datetime.fromisoformat(start))
    )


def test_no_confirm_start_after_the_close_sends_nothing(
    ref: EngineRef, monkeypatch: pytest.MonkeyPatch
) -> None:
    ref.drive(*DAY)
    _at(monkeypatch, "2026-11-17T17:00")  # a Tuesday
    bridge = EngineBridge(ref)
    closes: list[int] = []

    sched._run_scheduled(
        bridge, CFG, confirm_sock=None, on_closed=lambda: closes.append(1)  # type: ignore[arg-type]
    )

    assert bridge.applied == []
    assert closes == []


def test_unanswered_state_query_after_the_close_sends_nothing(
    ref: EngineRef, monkeypatch: pytest.MonkeyPatch
) -> None:
    ref.drive(*DAY)
    monkeypatch.setattr(ref.engine, "_handle_session_state_request", lambda _p: None)
    _at(monkeypatch, "2026-11-17T17:00")
    bridge = EngineBridge(ref)

    sched._run_scheduled(bridge, CFG, confirm_sock=EngineSub(ref))  # type: ignore[arg-type]

    assert bridge.applied == []
    assert ref.state == "CLOSED"


def test_no_confirm_mid_day_start_still_catches_up(
    ref: EngineRef, monkeypatch: pytest.MonkeyPatch
) -> None:
    _at(monkeypatch, "2026-11-17T10:00")
    bridge = EngineBridge(ref)

    sched._run_scheduled(
        bridge,  # type: ignore[arg-type]
        CFG,
        confirm_sock=None,
        is_running=lambda: len(bridge.applied) < 3,  # stop before 16:00
    )

    assert bridge.transitions() == ["PRE_OPEN", "OPENING_AUCTION", "CONTINUOUS"]


# --- L042: a state left over from an earlier day is closed first ----------


def test_the_engine_reports_when_it_entered_its_state(
    ref: EngineRef, monkeypatch: pytest.MonkeyPatch
) -> None:
    def status() -> sched._EngineStatus | None:
        return sched._query_engine_status(EngineBridge(ref), EngineSub(ref))  # type: ignore[arg-type]

    booted = status()
    assert booted is not None and booted.state == SessionState.CLOSED
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", booted.since)

    monkeypatch.setattr(engine_main, "_utc_now_iso", lambda: "2026-11-17T08:00:00.000Z")
    ref.drive("PRE_OPEN")
    monkeypatch.setattr(engine_main, "_utc_now_iso", lambda: "2026-11-17T09:00:00.000Z")
    ref.drive("CLOSING_AUCTION")  # rejected: the engine stays where it was

    assert status() == sched._EngineStatus(
        SessionState.PRE_OPEN, "2026-11-17T08:00:00.000Z"
    )


@pytest.mark.parametrize(
    ("entered", "expected"),
    [
        # CONTINUOUS since Monday: Monday is closed, then Tuesday replayed.
        ("2026-11-16T09:30", ["CLOSED", "PRE_OPEN", "OPENING_AUCTION", "CONTINUOUS"]),
        # CONTINUOUS since 09:30 today: already where the schedule says.
        ("2026-11-17T09:30", []),
    ],
)
def test_a_continuous_left_over_from_yesterday_is_closed_first(
    ref: EngineRef,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    entered: str,
    expected: list[str],
) -> None:
    ref.drive("PRE_OPEN", "OPENING_AUCTION", "CONTINUOUS")
    _at(monkeypatch, "2026-11-17T11:00")  # a Tuesday
    # The engine stamps wall time: the instant the schedule clock maps
    # ``entered`` to.
    since = sched._to_utc_iso(datetime.fromisoformat(entered))
    ref.engine._session_state_since = since
    bridge = EngineBridge(ref)

    with caplog.at_level(logging.INFO, logger=sched.log.name):
        sched._run_scheduled(
            bridge,  # type: ignore[arg-type]
            CFG,
            confirm_sock=EngineSub(ref),  # type: ignore[arg-type]
            is_running=lambda: len(bridge.applied) < len(expected),  # before 16:00
        )

    messages = [r.getMessage() for r in caplog.records]
    assert f"Engine reports current state: CONTINUOUS (since {since})" in messages
    assert any("from an earlier day" in m for m in messages) is bool(expected)
    assert bridge.transitions() == expected
    assert ref.state == "CONTINUOUS"


@pytest.mark.parametrize("n_past", range(len(DAY) + 1))
def test_unknown_state_catches_up_as_a_closed_engine(n_past: int) -> None:
    past = [(f"{9 + i:02d}:00", s) for i, s in enumerate(DAY[:n_past])]
    assert sched._catch_up_transitions(past, None) == sched._catch_up_transitions(
        past, SessionState.CLOSED
    )


# --- WP-SCH03: an engine restart is followed by the schedule ---------------


class _SteppingClock(sched._Clock):
    def __init__(self) -> None:
        self.current = datetime(2026, 11, 17, 15, 50)
        super().__init__(2000.0, self.current)

    def now(self) -> datetime:
        return self.current


class _SteppingEngineSub(EngineSub):
    def poll(self, timeout: int = 0) -> int:
        if super().poll(0):
            return 1
        if timeout:
            clock = sched._clock
            assert isinstance(clock, _SteppingClock)
            clock.current += timedelta(seconds=min(timeout * clock.speed / 1000, 60))
        return 0


def _late_afternoon(ref: EngineRef, monkeypatch: pytest.MonkeyPatch) -> EngineBridge:
    """The engine trading as scheduled; the scheduler (re)started at 15:50.

    The SUB advances the clock during waits, independently of wall-clock speed.
    """
    ref.drive("PRE_OPEN", "OPENING_AUCTION", "CONTINUOUS")
    monkeypatch.setattr(sched, "_clock", _SteppingClock())
    return EngineBridge(ref)


def _once_after(hhmm: str, action) -> object:  # noqa: ANN001
    """An ``is_running`` that runs ``action`` once the clock passes ``hhmm``."""
    done: list[int] = []

    def is_running() -> bool:
        if not done and sched._clock.now().strftime("%H:%M") >= hhmm:
            done.append(1)
            action()
        return True

    return is_running


def test_an_announced_engine_restart_is_brought_back_at_once(
    ref: EngineRef, monkeypatch: pytest.MonkeyPatch
) -> None:
    bridge = _late_afternoon(ref, monkeypatch)
    closes: list[int] = []
    restarted: list[datetime] = []

    def restart() -> None:
        restarted.append(sched._clock.now())
        ref.restart()

    sched._run_scheduled(
        bridge,  # type: ignore[arg-type]
        CFG,
        confirm_sock=_SteppingEngineSub(ref),  # type: ignore[arg-type]
        is_running=_once_after("15:55", restart),  # type: ignore[arg-type]
        on_closed=lambda: closes.append(1),
    )

    assert restarted == [datetime(2026, 11, 17, 15, 55)]
    assert bridge.applied == [
        ("PRE_OPEN", "CLOSED", "PRE_OPEN"),
        ("OPENING_AUCTION", "PRE_OPEN", "OPENING_AUCTION"),
        ("CONTINUOUS", "OPENING_AUCTION", "CONTINUOUS"),
        ("CLOSING_AUCTION", "CONTINUOUS", "CLOSING_AUCTION"),
        ("CLOSED", "CLOSING_AUCTION", "CLOSED"),
    ]
    assert closes == [1]


def test_a_silent_engine_restart_is_caught_at_the_next_transition(
    ref: EngineRef, monkeypatch: pytest.MonkeyPatch
) -> None:
    bridge = _late_afternoon(ref, monkeypatch)
    closes: list[int] = []

    sched._run_scheduled(
        bridge,  # type: ignore[arg-type]
        CFG,
        confirm_sock=_SteppingEngineSub(ref),  # type: ignore[arg-type]
        is_running=_once_after(  # type: ignore[arg-type]
            "15:55", lambda: ref.restart(announce=False)
        ),
        on_closed=lambda: closes.append(1),
    )

    assert bridge.transitions() == [
        "PRE_OPEN",
        "OPENING_AUCTION",
        "CONTINUOUS",
        "CLOSING_AUCTION",
        "CLOSED",
    ]
    assert ref.state == "CLOSED"
    assert closes == [1]


def test_a_silent_engine_restart_is_caught_by_the_watch_before_the_close(
    ref: EngineRef, monkeypatch: pytest.MonkeyPatch
) -> None:
    """X81 (WP-MN33, D11): the engine's one-shot system.startup can be lost
    (a small book announces before the SUB has reconnected). The scheduler
    asks the engine's state while it waits, and a CLOSED it never saw
    announced is a restart: the market is back within the poll, not at the
    16:00 close."""
    monkeypatch.setattr(sched, "STATE_POLL_SEC", 0.0)
    bridge = _late_afternoon(ref, monkeypatch)
    applied_at: list[tuple[str, str]] = []

    def note(state: str) -> None:
        applied_at.append((state, sched._clock.now().strftime("%H:%M")))

    bridge.on_transition = note
    sched._run_scheduled(
        bridge,  # type: ignore[arg-type]
        CFG,
        confirm_sock=_SteppingEngineSub(ref),  # type: ignore[arg-type]
        is_running=_once_after(  # type: ignore[arg-type]
            "15:51", lambda: ref.restart(announce=False)
        ),
    )

    reopened = [at for state, at in applied_at if state == "CONTINUOUS"][-1]
    assert reopened < "15:54", applied_at
    assert ref.state == "CLOSED"  # and the day still closed at 16:05


def test_an_operator_early_close_is_left_alone_by_the_watch(
    ref: EngineRef, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The watch's CLOSED replies follow the operator's announced close: not
    a restart, and nothing is replayed."""
    monkeypatch.setattr(sched, "STATE_POLL_SEC", 0.0)
    bridge = _late_afternoon(ref, monkeypatch)

    sched._run_scheduled(
        bridge,  # type: ignore[arg-type]
        CFG,
        confirm_sock=_SteppingEngineSub(ref),  # type: ignore[arg-type]
        is_running=_once_after(  # type: ignore[arg-type]
            "15:51",
            lambda: ref.drive("CLOSING_AUCTION", "CLOSED", command_id="OPS-1"),
        ),
    )

    assert bridge.transitions() == []
    assert ref.state == "CLOSED"


def test_an_operator_early_close_is_left_alone(
    ref: EngineRef, monkeypatch: pytest.MonkeyPatch
) -> None:
    bridge = _late_afternoon(ref, monkeypatch)

    sched._run_scheduled(
        bridge,  # type: ignore[arg-type]
        CFG,
        confirm_sock=_SteppingEngineSub(ref),  # type: ignore[arg-type]
        is_running=_once_after(  # type: ignore[arg-type]
            "15:55",
            lambda: ref.drive("CLOSING_AUCTION", "CLOSED", command_id="OPS-1"),
        ),
    )

    assert bridge.transitions() == []
    assert ref.state == "CLOSED"


def test_an_engine_restart_after_the_close_sends_nothing(
    ref: EngineRef, monkeypatch: pytest.MonkeyPatch
) -> None:
    ref.drive(*DAY)
    ref.restart()  # its system.startup is queued for the scheduler
    _at(monkeypatch, "2026-11-17T17:00")
    bridge = EngineBridge(ref)

    sched._run_scheduled(bridge, CFG, confirm_sock=EngineSub(ref))  # type: ignore[arg-type]

    assert bridge.applied == []
    assert ref.state == "CLOSED"


# --- WP-SCH04: --now starts from CLOSED and reports what was applied ------


def test_now_closes_an_open_engine_first_and_runs_the_whole_day(
    ref: EngineRef, caplog: pytest.LogCaptureFixture
) -> None:
    ref.drive("PRE_OPEN", "OPENING_AUCTION", "CONTINUOUS")
    bridge = EngineBridge(ref)

    with caplog.at_level(logging.INFO, logger=sched.log.name):
        sched._run_now(bridge, 0.0, confirm_sock=EngineSub(ref))  # type: ignore[arg-type]

    assert bridge.transitions() == ["CLOSED", *DAY]
    assert ref.state == "CLOSED"
    messages = [r.getMessage() for r in caplog.records]
    assert any("closing it first" in m for m in messages)
    assert messages[-1] == "Done."


def test_now_reports_a_transition_the_engine_did_not_apply(
    ref: EngineRef, caplog: pytest.LogCaptureFixture
) -> None:
    # OPENING_AUCTION is lost on the way; PRE_OPEN -> CONTINUOUS is legal.
    bridge = EngineBridge(ref, lambda s: s != "OPENING_AUCTION")

    with caplog.at_level(logging.INFO, logger=sched.log.name):
        sched._run_now(bridge, 0.0, confirm_sock=EngineSub(ref))  # type: ignore[arg-type]

    messages = [r.getMessage() for r in caplog.records]
    assert any(
        r.levelno == logging.WARNING and "OPENING_AUCTION" in r.getMessage()
        for r in caplog.records
    )
    assert "Done." not in messages


def test_now_without_confirmation_sends_the_day_blind(
    ref: EngineRef, caplog: pytest.LogCaptureFixture
) -> None:
    bridge = EngineBridge(ref)

    with caplog.at_level(logging.INFO, logger=sched.log.name):
        sched._run_now(bridge, 0.0)  # type: ignore[arg-type]

    assert bridge.transitions() == list(DAY)
    assert caplog.records[-1].getMessage() == "Done."


# --- X62 (WP-MN01): every transition names its schedule day -----------------


def test_a_restarted_engine_learns_the_schedule_day_from_the_catch_up(
    ref: EngineRef, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The day is the scheduler's own: here the accelerated clock's date,
    not the wall date. The restarted engine hears it on the replayed
    PRE_OPEN, so it can tell the same session from a later one."""
    bridge = _late_afternoon(ref, monkeypatch)
    days: list[object] = []
    handle = engine_main.Engine._handle_session_transition

    def spy(self: engine_main.Engine, payload: dict[str, object]) -> None:
        days.append(payload.get("schedule_day"))
        handle(self, payload)

    monkeypatch.setattr(engine_main.Engine, "_handle_session_transition", spy)

    sched._run_scheduled(
        bridge,  # type: ignore[arg-type]
        CFG,
        confirm_sock=_SteppingEngineSub(ref),  # type: ignore[arg-type]
        is_running=_once_after("15:55", ref.restart),  # type: ignore[arg-type]
    )

    assert bridge.applied[0][0] == "PRE_OPEN"  # the restart's catch-up
    assert days and set(days) == {"2026-11-17"}
    assert ref.engine._schedule_day == "2026-11-17"


def test_now_names_the_schedule_day(
    ref: EngineRef, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        sched, "_clock", sched._Clock(1.0, datetime(2026, 11, 18, 8, 0))
    )
    sched._run_now(EngineBridge(ref), 0.0)  # type: ignore[arg-type]
    assert ref.engine._schedule_day == "2026-11-18"
