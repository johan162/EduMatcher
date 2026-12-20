"""The simulator-to-engine clock offset, from co-observed records (AG30, AGF70).

pm-market-sim stores its own receipt time of every engine `session.state` it
hears, by message id, in `market_sim_news.db` (`engine_observations`). The
trail records the same messages, by the same id, on pm-audit's receipt
clock. Pinning a snapshot measures the offset from the matched pairs: the
median of (simulator receipt - trail receipt), with half their spread plus
the trail's millisecond stamp as the uncertainty. A database without
observations (or whose ids match nothing in the trail) stays unmeasured,
and every pre-publication analysis stays disabled.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from edumatcher.audit.service.simcontext import NO_CO_OBSERVED_EVENTS, pre_publication
from edumatcher.audit.service.snapshot import AuditCollection, create_snapshot
from edumatcher.market_sim import main as market_sim_main
from edumatcher.market_sim.news_history import append_engine_observation, read_engine_observations  # fmt: skip
from edumatcher.models.envelope import envelope_frame, new_ulid
from edumatcher.models.generated.session import TOPIC_SESSION_STATE
from edumatcher.models.message import encode
from edumatcher.sim_scenarios import corpus
from edumatcher.sim_scenarios.recorder import SIM_CLOCK_OFFSET_NS
from tests.audit_gui_world import build

MS = 1_000_000


def test_observations_round_trip(tmp_path: Path) -> None:
    db = tmp_path / "market_sim_news.db"
    append_engine_observation(db, "01J0Z8Q3M4N5P6R7S8T9V0W1X2", TOPIC_SESSION_STATE, 1_000)  # fmt: skip
    append_engine_observation(db, "01J0Z8Q3M4N5P6R7S8T9V0W1X3", TOPIC_SESSION_STATE, 2_000)  # fmt: skip
    assert read_engine_observations(db) == [
        ("01J0Z8Q3M4N5P6R7S8T9V0W1X2", TOPIC_SESSION_STATE, 1_000),
        ("01J0Z8Q3M4N5P6R7S8T9V0W1X3", TOPIC_SESSION_STATE, 2_000),
    ]
    # The same message heard twice is one observation, the first.
    append_engine_observation(db, "01J0Z8Q3M4N5P6R7S8T9V0W1X2", TOPIC_SESSION_STATE, 9_999)  # fmt: skip
    assert len(read_engine_observations(db)) == 2


def test_pm_market_sim_records_the_engine_messages_it_hears(tmp_path: Path) -> None:
    """The subscriber's frames carry the publisher's trailer
    (`seq|eseq|envelope`): the message id is the envelope's."""
    db = tmp_path / "market_sim_news.db"
    msg = new_ulid()
    trailer = b"7|42|" + envelope_frame(msg, "", msg)
    frames = [*encode(TOPIC_SESSION_STATE, {"state": "CONTINUOUS", "prev_state": "OPENING_AUCTION"}), trailer]  # fmt: skip
    market_sim_main.observe_engine(db, frames, 123_456_789)
    assert read_engine_observations(db) == [(msg, TOPIC_SESSION_STATE, 123_456_789)]
    # Without an envelope there is nothing to match: nothing is stored.
    market_sim_main.observe_engine(db, encode(TOPIC_SESSION_STATE, {"state": "CLOSED"}), 5)  # fmt: skip
    assert len(read_engine_observations(db)) == 1


def test_a_scenario_session_measures_its_offset(tmp_path: Path) -> None:
    """The scenario recorder writes observations on a simulator clock 250 ms
    ahead of the engine's: the pin measures it, within its uncertainty."""
    coll = corpus.record("pre_publication", tmp_path / "s", minutes=1.0)
    d = create_snapshot(AuditCollection("scn", coll), tmp_path / "store")
    assert d.sim_context is not None
    o = d.sim_context.offset
    assert o.measured and o.reason is None, o
    assert o.offset_ns is not None and o.uncertainty_ns is not None
    assert abs(o.offset_ns - SIM_CLOCK_OFFSET_NS) <= o.uncertainty_ns <= 2 * MS
    assert "session.state" in o.detail
    assert pre_publication(d.sim_context, 10 * 1_000_000_000) == {"available": True, "reason": None}  # fmt: skip


def test_without_observations_the_offset_stays_unmeasured(tmp_path: Path) -> None:
    world = build(tmp_path / "w", sim_context=True)  # its database has none
    d = create_snapshot(AuditCollection("world", world.data), tmp_path / "store")
    assert d.sim_context is not None and not d.sim_context.offset.measured
    assert d.sim_context.offset.reason == NO_CO_OBSERVED_EVENTS
    assert pre_publication(d.sim_context, 10**12)["available"] is False


def test_observations_of_other_messages_do_not_measure(tmp_path: Path) -> None:
    coll = corpus.record("pre_publication", tmp_path / "s", minutes=1.0)
    with closing(sqlite3.connect(coll / "market_sim_news.db")) as conn, conn:
        conn.execute("UPDATE engine_observations SET msg_id = 'X' || msg_id")
    d = create_snapshot(AuditCollection("scn", coll), tmp_path / "store")
    assert d.sim_context is not None
    assert (d.sim_context.offset.measured, d.sim_context.offset.reason) == (False, NO_CO_OBSERVED_EVENTS)  # fmt: skip


@pytest.mark.parametrize("spread_ms", [0, 3])
def test_the_uncertainty_is_half_the_spread_and_the_stamp(spread_ms: int) -> None:
    from edumatcher.audit.service.simcontext import measure_offset

    pairs = [(1_000 * MS + 250 * MS, 1_000 * MS), (2_000 * MS + 250 * MS + spread_ms * MS, 2_000 * MS)]  # fmt: skip
    o = measure_offset(pairs)
    assert o.measured and o.offset_ns == 250 * MS + spread_ms * MS // 2
    assert o.uncertainty_ns == spread_ms * MS // 2 + MS


def test_with_a_measured_offset_news_absorption_says_it_is_not_built(tmp_path: Path) -> None:  # fmt: skip
    """The offset no longer blocks it; the frames are simply not in this
    release, and it says that rather than blaming the clock."""
    from edumatcher.audit.service import generations
    from edumatcher.audit.service.capabilities import Reason
    from edumatcher.audit.service.errors import CapabilityUnavailable
    from edumatcher.audit.service.jobs import JobStore
    from edumatcher.audit.service.session import GenerationView
    from edumatcher.audit.service.snapshot import open_snapshot
    from edumatcher.audit.service.worker import run_pending

    coll = corpus.record("news_reaction", tmp_path / "s", minutes=1.0)
    store = tmp_path / "store"
    d = create_snapshot(AuditCollection("scn", coll), store)
    JobStore(store / "jobs.db").submit("prepare", d.snapshot_id, {})
    run_pending(store)
    snap = open_snapshot(store, d.snapshot_id)
    view = GenerationView(snap.descriptor, snap.directory, generations.current(snap.directory) or 0)  # fmt: skip
    with pytest.raises(CapabilityUnavailable) as caught:
        view.frames("news_absorption", "CCC", None, None)
    assert caught.value.reason is Reason.NOT_IN_RELEASE
    # The activity strip says the same, not that the offset is unmeasured.
    assert view.activity(None, None, None, 10)["news"] == {"available": False, "reason": Reason.NOT_IN_RELEASE}  # fmt: skip
