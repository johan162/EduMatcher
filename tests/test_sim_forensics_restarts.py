"""H6 — each engine restart in the run, as a timeline (WP-MN22).

wp20 and wp21 each rebuilt this by hand from the audit and the logs: how long
the engine was away (53 s, 6.8 s), what it restored, when the scheduler had
the market back in its phase, when the participants trading before the stop
had logged on again (wp20: after ~3 minutes, X69; wp21: under a second) and
when trading resumed.
"""

from __future__ import annotations

import json
from datetime import datetime
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.sim_forensics_world import OpenDataset, opener
from edumatcher.sim_forensics import checks  # noqa: F401,E402  (registers the checks)
from edumatcher.sim_forensics.registry import REGISTRY, Outcome  # noqa: E402


@pytest.fixture
def open_ds() -> Iterator[OpenDataset]:
    yield from opener()


def at(hms: str, topic: str, payload: dict[str, Any] | None = None) -> str:
    """One audit line, written at 2026-12-14T<hms>Z."""
    ts = f"2026-12-14T{hms}+00:00"
    return f"[{ts}] [{topic}] [seq=1 msg=M chain=C] {json.dumps(payload or {})}\n"


FIRST_RUN = [
    at("10:04:50.000", "system.startup", {"run_seq": 1}),
    at("10:04:51.000", "session.state", {"state": "CONTINUOUS"}),
    at("10:03:59.000", "order.ack.AI009", {"accepted": True}),  # > 60 s before the stop
    at("10:05:10.000", "order.ack.AI001", {"accepted": True}),
    at("10:05:12.000", "order.ack.AI002", {"accepted": True}),
    at("10:05:19.000", "trade.executed", {"symbol": "AAPL"}),
]
RESTART = [
    at("10:05:26.000", "system.startup", {"run_seq": 2}),
    at(
        "10:05:26.500",
        "system.startup_recovery",
        {"restored_orders": 5, "discarded_stale_day_orders": 1, "failed_orders": 0},
    ),
    at("10:05:27.000", "order.ack.AI001", {"accepted": False, "reject_code": "AUTH_REQUIRED"}),  # fmt: skip
    at("10:05:27.200", "session.state", {"state": "PRE_OPEN"}),
    at("10:05:27.300", "session.state", {"state": "OPENING_AUCTION"}),
    at("10:05:27.500", "session.state", {"state": "CONTINUOUS"}),
    at("10:05:27.550", "system.gateway_auth.AI001", {"accepted": True}),
    # X69's phantom: the restarted engine accepts a logon queued before the
    # gateway closed the session, then refuses the participant's real one.
    at("10:05:27.600", "system.gateway_auth.AI002", {"accepted": True}),
    at("10:05:27.700", "order.new", {"gateway_id": "AI001"}),
    at("10:05:27.800", "system.gateway_auth.AI002", {"accepted": False, "reason": "Gateway already connected: AI002"}),  # fmt: skip
    at("10:05:28.000", "system.gateway_auth.AI002", {"accepted": True}),
    at("10:05:29.000", "trade.executed", {"symbol": "AAPL"}),
]


def h6(open_ds: OpenDataset, tmp_path: Path, audit: list[str]) -> Outcome:
    data = tmp_path / "data"
    data.mkdir()
    (data / "audit.log").write_text("".join(audit))
    return REGISTRY["H6"].fn(open_ds(data))


def test_a_restart_is_one_row_of_durations_from_the_engines_start(
    open_ds: OpenDataset, tmp_path: Path
) -> None:
    out = h6(open_ds, tmp_path, FIRST_RUN + RESTART)
    assert out.violations == 0
    assert out.samples == [
        {
            "run": 2,
            "stopped_at": "2026-12-14T10:05:19.000+00:00",
            "down_s": 7.0,
            "recovery_s": 0.5,
            "restored_orders": 5,
            "discarded_orders": 1,
            "failed_orders": 0,
            "phase_before": "CONTINUOUS",
            "caught_up_s": 1.5,
            "first_order_s": 1.7,
            "gateways_active": 2,
            "gateways_back": 2,
            "all_back_s": 2.0,
            "missing": [],
            "auth_required": 1,
            "first_trade_s": 3.0,
        }
    ]
    assert out.note == "1 engine restart(s) in the audit"


def test_a_logon_refused_later_is_not_back(
    open_ds: OpenDataset, tmp_path: Path
) -> None:
    """wp20: 14 participants had an accepted logon 9 s after the restart and
    were refused for 3 more minutes (X69). Waiting for an accepted order
    instead mixes in how slowly a participant trades (wp21: 43 s)."""
    restart = [ln for ln in RESTART if ln != RESTART[-2]]  # no final accept
    (row,) = h6(open_ds, tmp_path, FIRST_RUN + restart).samples
    assert (row["gateways_back"], row["missing"]) == (1, ["AI002"])


def test_a_participant_never_back_is_named(
    open_ds: OpenDataset, tmp_path: Path
) -> None:
    restart = [ln for ln in RESTART if "gateway_auth.AI002" not in ln]
    (row,) = h6(open_ds, tmp_path, FIRST_RUN + restart).samples
    assert (row["gateways_back"], row["all_back_s"], row["missing"]) == (1, None, ["AI002"])  # fmt: skip


def test_a_run_without_a_restart_has_no_rows(
    open_ds: OpenDataset, tmp_path: Path
) -> None:
    out = h6(open_ds, tmp_path, FIRST_RUN)
    assert out.samples == [] and out.note == "no engine restart in the audit"


def test_logons_after_every_gateway_is_back_leave_all_back_s(
    open_ds: OpenDataset, tmp_path: Path
) -> None:
    """X75 (WP-MN27): a gateway restart an hour later logs every session on
    again; the participants had been back since 10:05:28."""
    later = [
        at("11:05:00.000", "system.gateway_auth.AI001", {"accepted": True}),
        at("11:05:01.000", "system.gateway_auth.AI002", {"accepted": True}),
    ]
    (row,) = h6(open_ds, tmp_path, FIRST_RUN + RESTART + later).samples
    assert (row["gateways_back"], row["all_back_s"]) == (2, 2.0)


def test_a_restart_is_timed_by_when_the_engine_published(
    open_ds: OpenDataset, tmp_path: Path
) -> None:
    """X82 (WP-MN34): pm-audit wrote the new engine's system.startup a
    second after the engine published it, at 10:05:25: the engine was down
    6 s, not 7."""
    from tests.sim_forensics_world import ulid

    published = int(datetime.fromisoformat("2026-12-14T10:05:25+00:00").timestamp()) * 10**9  # fmt: skip
    msg = ulid(published)
    late_start = f'[2026-12-14T10:05:26.000+00:00] [system.startup] [seq=1 msg={msg} chain={msg}] {{"run_seq": 2}}\n'  # fmt: skip
    (row,) = h6(open_ds, tmp_path, FIRST_RUN + [late_start] + RESTART[1:]).samples
    assert row["down_s"] == 6.0
