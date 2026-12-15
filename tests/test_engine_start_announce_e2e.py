"""End to end (WP-MN32, X81): a subscriber connected to a running pm-engine
hears the next engine's ``system.startup`` and ``system.startup_recovery``.

A restarted engine announces itself once. With a small book the restore takes
milliseconds, and the announcements went out before the subscribers' 100 ms
reconnect timer had brought them back: in the MN24 repro a subscriber missed
both in 6 of 10 restarts. Real pm-engine processes on the fixed engine ports;
run with ``-m e2e``.
"""

from __future__ import annotations

import os
import signal
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
import zmq

from edumatcher.config import ENGINE_PUB_BIND_ADDR

pytestmark = pytest.mark.e2e

_RESTARTS = 8
_TOPICS = (b"system.startup", b"system.startup_recovery")


@pytest.fixture()
def subscriber() -> Iterator[zmq.Socket[bytes]]:
    ctx = zmq.Context()
    sub = ctx.socket(zmq.SUB)
    sub.connect(ENGINE_PUB_BIND_ADDR.replace("0.0.0.0", "127.0.0.1"))
    for topic in _TOPICS:
        sub.setsockopt(zmq.SUBSCRIBE, topic)
    yield sub
    sub.close(linger=0)
    ctx.term()


def _start(data: Path) -> subprocess.Popen[bytes]:
    env = {**os.environ, "EDUMATCHER_DATA_DIR": str(data)}
    return subprocess.Popen(
        ["pm-engine", "--log-target", "stdout", "-q"],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _heard(sub: zmq.Socket[bytes], seconds: float) -> set[bytes]:
    heard: set[bytes] = set()
    end = time.monotonic() + seconds
    while time.monotonic() < end and heard != set(_TOPICS):
        if sub.poll(100):
            heard.add(sub.recv_multipart()[0])
    return heard


def test_a_subscriber_hears_every_restarted_engine_announce_itself(
    tmp_path: Path, subscriber: zmq.Socket[bytes]
) -> None:
    engine = _start(tmp_path)
    try:
        _heard(subscriber, 6.0)  # the first start: the subscriber may be late
        missed = []
        for i in range(_RESTARTS):
            engine.send_signal(signal.SIGTERM)
            engine.wait(20)
            # The engine stays down for a while, as a dead process does
            # under EM_RESTART_DEAD; varied so the reconnect timer's phase
            # differs from one restart to the next.
            time.sleep(1.0 + i * 0.037)
            engine = _start(tmp_path)
            heard = _heard(subscriber, 8.0)
            if heard != set(_TOPICS):
                missed.append((i, sorted(t.decode() for t in heard)))
        assert missed == []
    finally:
        engine.send_signal(signal.SIGTERM)
        engine.wait(20)
