"""WP-MN20: the order round trip as a gateway sees it.

From the moment the gateway forwards an order (its pusher mints the ULID the
engine's ack names as its cause) to the ack's arrival back at the gateway.
``engine.queue_ms_p99`` covers only the engine's own queue; wp21 showed
orders waiting a median 39 ms, p90 287 ms behind earlier commands at bursts,
and lessons-learned T6 found no gateway→ack metric at all.
"""

from __future__ import annotations

import time
from typing import Any

from edumatcher.health.samples import AckLatency
from edumatcher.models.envelope import envelope_frame
from edumatcher.models.message import encode
from tests.sim_forensics_world import ulid


def ack(gateway_id: str, ms_ago: float, topic: str = "") -> list[bytes]:
    """An ack the engine published for an order the gateway sent *ms_ago*."""
    cause = ulid(int((time.time() * 1000 - ms_ago) * 1_000_000))
    own = ulid(time.time_ns())
    return encode(
        topic or f"order.ack.{gateway_id}",
        {"order_id": "O1", "accepted": True, "request": "NEW"},
    ) + [b"1|1|" + envelope_frame(own, cause, cause)]


def gauges(samples: Any) -> dict[str, float]:
    return {s.name: s.value for s in samples if s.name.startswith("gwy.order_ack")}


def test_p99_and_max_of_the_interval_then_zero() -> None:
    clock = AckLatency()
    for ms in [10.0] * 98 + [300.0, 900.0]:
        clock.note("order.ack.GW01", ack("GW01", ms))
    got = gauges(clock.samples())
    assert 300 <= got["gwy.order_ack_ms_p99"] < 400
    assert 900 <= got["gwy.order_ack_ms_max"] < 1_000
    assert gauges(clock.samples()) == {
        "gwy.order_ack_ms_p99": 0.0,
        "gwy.order_ack_ms_max": 0.0,
    }


def test_only_order_acks_with_a_cause_count() -> None:
    clock = AckLatency()
    clock.note("order.fill.GW01", ack("GW01", 500, topic="order.fill.GW01"))
    clock.note("order.ack.GW01", encode("order.ack.GW01", {"accepted": True}))
    assert gauges(clock.samples())["gwy.order_ack_ms_max"] == 0.0
