"""Findings rows and evidence cards (Audit GUI AG13, design §9.6, §4.1).

A card states the claim in plain language, what it does not establish, the
strongest counter-explanations (with the snapshot's own gaps when there
are any), the rule that produced it, and the raw sources and link
confidence behind it.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest

from edumatcher.audit.service import claims
from edumatcher.audit.service.findings import CODE_LANES
from tests import audit_gui_world as aw
from tests.audit_gui_world import World, build, make_audit_app
from tests.test_api_gateway_audit import _get, _snapshot


@pytest.fixture(scope="module")
def gap(tmp_path_factory: pytest.TempPathFactory) -> tuple[World, Any, str]:
    world = build(tmp_path_factory.mktemp("gap"), gap=True, forensics_report=True)
    app = make_audit_app(world)
    return world, app, _snapshot(app)


def _findings(app: Any, sid: str, extra: str = "") -> dict[str, Any]:
    status, body = _get(app, f"/findings?snapshot_id={sid}&limit=1000{extra}")
    assert status == 200, body
    return body


# --- The catalogue --------------------------------------------------------------


def test_every_finding_code_has_a_card() -> None:
    for code in [*CODE_LANES, claims.SIM_FORENSICS]:
        card = claims.card(code)
        assert card.claim and card.not_established, code
        assert card.counter_explanations and all(card.counter_explanations), code
    # An unknown code (a newer replay) still gets an honest card.
    unknown = claims.card("SOMETHING_NEW")
    assert "SOMETHING_NEW" in unknown.claim and unknown.counter_explanations


def test_window_edge_codes_name_the_window_edge() -> None:
    for code in ("TERMINAL_MISSING", "ACK_MISSING", "DROP_COPY_MISSING"):
        assert any("window" in c for c in claims.card(code).counter_explanations), code


# --- Finding rows ---------------------------------------------------------------


def test_finding_rows_carry_position_scope_and_recurrence(
    gap: tuple[World, Any, str],
) -> None:
    _, app, sid = gap
    body = _findings(app, sid)
    rows = body["findings"]
    assert [r["pos"] for r in rows] == list(range(len(rows)))
    counts = Counter(r["code"] for r in rows)
    for r in rows:
        assert r["recurrence"] == counts[r["code"]]
    replay = [r for r in rows if r["origin"] == "replay"]
    assert any(r["symbol"] for r in replay) and any(r["gateway"] for r in replay)
    assert all(r["symbol"] is None for r in rows if r["origin"] == "forensics")
    rules = body["rules"]
    assert rules["detection"] and rules["rules_version"] and rules["version"]
    # A filtered page keeps each finding's own position.
    evidence = _findings(app, sid, "&q=" + quote("lane:evidence"))["findings"]
    assert evidence and all(rows[r["pos"]] == r for r in evidence)


# --- Evidence cards -------------------------------------------------------------


def _card(app: Any, sid: str, pos: int, extra: str = "") -> dict[str, Any]:
    status, body = _get(app, f"/findings/{pos}?snapshot_id={sid}{extra}")
    assert status == 200, body
    return body


def test_a_card_states_claim_limits_counters_rule_and_sources(
    gap: tuple[World, Any, str],
) -> None:
    _, app, sid = gap
    rows = _findings(app, sid)["findings"]
    row = next(r for r in rows if r["code"] == "ESEQ_GAP")
    body = _card(app, sid, row["pos"])
    assert body["finding"] == row
    card = body["card"]
    assert card["claim"] == claims.card("ESEQ_GAP").claim
    assert card["not_established"] and card["counter_explanations"]
    assert (card["rule"]["code"], card["rule"]["lane"], card["rule"]["severity"]) == ("ESEQ_GAP", "evidence", row["severity"])  # fmt: skip
    assert card["rule"]["measured"] == row["detail"]
    assert card["rule"]["detection"] and card["rule"]["rules_version"]
    episode = body["episode"]
    assert episode is not None and episode["id"] == row["episode"]
    assert body["sources"] == [row["source"]]
    assert episode["weakest_link"] is not None or episode["kind"] == "orphan"


def test_a_consistency_card_names_the_snapshots_gaps(
    gap: tuple[World, Any, str],
) -> None:
    """An absent message inside a proven gap is not an engine defect: a
    consistency finding on a snapshot with gaps says so."""
    world, app, sid = gap
    rows = _findings(app, sid)["findings"]
    row = next(
        r for r in rows if r["lane"] == "consistency" and r["origin"] == "replay"
    )
    counters = _card(app, sid, row["pos"])["card"]["counter_explanations"]
    assert world.gap_eseq is not None
    assert any("1 engine-wide sequence gap" in c for c in counters), counters


def test_a_forensics_card_carries_its_check(gap: tuple[World, Any, str]) -> None:
    _, app, sid = gap
    rows = _findings(app, sid)["findings"]
    row = next(
        r for r in rows if r["origin"] == "forensics" and r["check"]["status"] == "FAIL"
    )
    body = _card(app, sid, row["pos"])
    assert body["card"]["claim"] == claims.card(claims.SIM_FORENSICS).claim
    assert body["card"]["rule"]["check"] == row["check"]
    assert (body["episode"], body["sources"]) == (None, [])


def test_a_card_is_pinned_to_its_generation(gap: tuple[World, Any, str]) -> None:
    _, app, sid = gap
    body = _card(app, sid, 0)
    again = _card(app, sid, 0, f"&generation={body['generation']}")
    assert again["finding"] == body["finding"]
    status, err = _get(app, f"/findings/100000?snapshot_id={sid}")
    assert (status, err["error"]["code"]) == (404, "UNKNOWN_ENTITY")
    assert _get(app, f"/findings/-1?snapshot_id={sid}")[0] == 400
    assert body["reproduce"]["api"]["url"].endswith(f"generation={body['generation']}")


def test_cards_without_a_gap_do_not_invent_one(tmp_path: Path) -> None:
    world = build(tmp_path / "w")
    app = make_audit_app(world)
    sid = _snapshot(app)
    rows = _findings(app, sid)["findings"]
    for r in rows:
        counters = _card(app, sid, r["pos"])["card"]["counter_explanations"]
        assert not any("engine-wide sequence gap" in c for c in counters)
    assert {r["code"] for r in rows} >= {"TERMINAL_MISSING"}
    assert aw.LIVES["gtc_bid"].end == "open"
