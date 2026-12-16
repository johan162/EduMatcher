"""WP-MN32 (X81): the engine announces its start no sooner than a grace after
binding its PUB socket, so subscribers of the engine before it have
reconnected (they rejoin up to ~170 ms after the bind; ZMQ retries every
100 ms). The end-to-end check is ``test_engine_start_announce_e2e.py``."""

from __future__ import annotations

import time
import types
from typing import Any

import pytest

import edumatcher.engine.main as engine_main
from tests.engine_harness import make_engine


class _Clock:
    def __init__(self, now: float) -> None:
        self.now = now
        self.events: list[tuple[str, float]] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.events.append(("sleep", seconds))
        self.now += seconds


def _announce(monkeypatch: pytest.MonkeyPatch, tmp_path: Any, since_bind: float) -> list[tuple[str, float]]:  # fmt: skip
    engine, pub = make_engine(monkeypatch, tmp_path)
    clock = _Clock(engine._pub_bound_at + since_bind)
    # The engine module's own clock only, as make_engine does: the time
    # module itself is shared by the whole process.
    monkeypatch.setattr(
        "edumatcher.engine.main.time",
        types.SimpleNamespace(**{**vars(time), "monotonic": clock.monotonic, "sleep": clock.sleep}),  # fmt: skip
    )
    sent_before = len(pub.sent)
    engine._announce_startup(2)
    assert len(pub.sent) == sent_before + 1
    return clock.events


def test_an_announcement_right_after_binding_waits_out_the_grace(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    ((what, seconds),) = _announce(monkeypatch, tmp_path, since_bind=0.05)
    assert what == "sleep"
    assert seconds == pytest.approx(engine_main.START_ANNOUNCE_GRACE_SEC - 0.05)
    assert engine_main.START_ANNOUNCE_GRACE_SEC >= 0.3


def test_an_announcement_after_the_grace_does_not_wait(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    """A large configuration takes longer than the grace to load (wp22:
    the engine was bound at least 0.9 s before it announced itself)."""
    assert _announce(monkeypatch, tmp_path, since_bind=0.9) == []
