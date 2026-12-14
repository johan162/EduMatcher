"""Constructors for the application metrics a process puts in its beacon.

A few helpers, not a metrics framework: a process keeps its counters however
it already does (a dict, an attribute) and turns them into samples once per
beacon interval with these. The returned records are the generated
``MetricSample`` of ``spec/messages/health.yaml``; they are validated in the
reporter's sampler thread, where an invalid one is dropped and counted rather
than allowed to stop the beacon.
"""

from __future__ import annotations

import math
import time

from edumatcher.models.envelope import ulid_millis
from edumatcher.models.generated.health import MetricSample
from edumatcher.models.generated.order import PREFIX_ORDER_ACK
from edumatcher.models.message import decode_envelope


def counter(name: str, value: float, label: str = "") -> MetricSample:
    """A monotonic count since process start, e.g. ``engine.orders_in``."""
    return MetricSample(name=name, kind="COUNTER", label=label, value=float(value))


def gauge(name: str, value: float, label: str = "") -> MetricSample:
    """A level at the time of sampling, e.g. ``md.clients``."""
    return MetricSample(name=name, kind="GAUGE", label=label, value=float(value))


def gateway_stats_samples(
    stats: dict[str, int], clients_max: int
) -> list[MetricSample]:
    """ALF/BALF: every key of a gateway's ``_global_stats`` as ``gwy.<key>``.

    Exported as they are rather than re-implemented (design finding F5), so a
    key added to the dict reaches the dashboard without an edit here.
    ``connected_clients`` is a level; every other key is a running total.
    """
    out = [
        (gauge if key == "connected_clients" else counter)(f"gwy.{key}", value)
        for key, value in stats.items()
    ]
    out.append(gauge("gwy.clients_max", clients_max))
    return out


class AckLatency:
    """ALF/BALF: how long an order takes from the gateway to its ack and back.

    The gateway's pusher mints a ULID for each order it forwards, and the
    engine's ``order.ack`` names it as its cause, so the round trip is the
    ack's arrival minus the time in that ULID; no table of sent orders is
    kept (WP-MN20). It covers the engine's input queue, its handling and the
    way back, not the client's own hop to the gateway. Each sample gives the
    interval's nearest-rank p99 and max, then starts afresh (0 when no ack
    came).
    """

    def __init__(self) -> None:
        self._ms: list[float] = []

    def note(self, topic: str, frames: list[bytes]) -> None:
        """One engine event this gateway received; only order acks count."""
        if not topic.startswith(PREFIX_ORDER_ACK):
            return
        env = decode_envelope(frames)
        cause = None if env is None else env.causation_id
        sent_ms = ulid_millis(cause) if cause else None
        if sent_ms is not None:
            self._ms.append(time.time() * 1000 - sent_ms)

    def samples(self) -> list[MetricSample]:
        ms, self._ms = sorted(self._ms), []
        p99 = ms[max(1, math.ceil(len(ms) * 0.99)) - 1] if ms else 0.0
        return [
            gauge("gwy.order_ack_ms_p99", round(p99)),
            gauge("gwy.order_ack_ms_max", round(ms[-1]) if ms else 0),
        ]


def client_gateway_samples(
    prefix: str,
    *,
    clients: int,
    msgs_out: int,
    disconnects: dict[str, int],
    clients_max: int | None = None,
    slow_clients: int | None = None,
    closing_clients: int | None = None,
) -> list[MetricSample]:
    """MD, RALF, DC: one shape for the gateways that stream lines to clients.

    ``disconnects`` is keyed by the reason string the gateway's own
    ``_disconnect`` receives -- a closed set fixed in code, so a bounded label.
    """
    out = [gauge(f"{prefix}.clients", clients), counter(f"{prefix}.msgs_out", msgs_out)]
    if clients_max is not None:
        out.append(gauge(f"{prefix}.clients_max", clients_max))
    if slow_clients is not None:
        out.append(counter(f"{prefix}.slow_clients", slow_clients))
    if closing_clients is not None:
        out.append(gauge(f"{prefix}.closing_clients", closing_clients))
    out.extend(
        counter(f"{prefix}.disconnects", n, reason)
        for reason, n in sorted(disconnects.items())
    )
    return out
