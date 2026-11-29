"""The book at the Replay cursor: ``/market/{symbol}/book`` (Audit GUI AG21,
design §9.4.2 Recorded mode).

Seeking shows the last recorded observation and its age; an observation is
valid until the next one, a phase change, an uncross, lost records or the
end of its run, and is never carried past that. Expectations come from the
recorded ``book.<SYM>`` records and the world's marks.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests import audit_gui_world as aw
from tests.audit_gui_world import World, build, make_audit_app
from tests.test_api_gateway_audit import _all_events, _get, _snapshot

MS = 1_000_000


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> World:
    return build(tmp_path_factory.mktemp("audit-world"))


@pytest.fixture(scope="module")
def app(base: World) -> Any:
    return make_audit_app(base)


@pytest.fixture(scope="module")
def sid(app: Any) -> str:
    return _snapshot(app)


def _book(app: Any, sid: str, at: int, symbol: str = "AAA") -> dict[str, Any]:
    status, body = _get(app, f"/market/{symbol}/book?snapshot_id={sid}&at={at}")
    assert status == 200, body
    return body


def _levels(side: list[dict[str, Any]], decimals: int) -> list[tuple[int, int]]:
    return [(round(lv["price"] * 10**decimals), int(lv["qty"])) for lv in side]


def test_the_last_observation_and_its_age(app: Any, sid: str, base: World) -> None:
    at = base.marks["layering"]
    books = _all_events(app, sid, "&topic=book.AAA")
    last = [e for e in books if int(e["receipt_ns"]) <= at][-1]
    body = _book(app, sid, at)
    assert (body["state"], body["source"], body["clock"]) == ("observed", "recorded", "receipt")  # fmt: skip
    obs = body["observation"]
    assert obs["observed_ns"] == last["receipt_ns"]
    assert int(obs["age_ns"]) == at - int(last["receipt_ns"])
    d = aw.TICK_DECIMALS["AAA"]
    assert [(lv["price_ticks"], lv["qty"]) for lv in obs["bids"]] == _levels(last["fields"]["bids"], d)  # fmt: skip
    assert [(lv["price_ticks"], lv["qty"]) for lv in obs["asks"]] == _levels(last["fields"]["asks"], d)  # fmt: skip
    # The ladder reads best first: bids high to low, asks low to high.
    assert [lv["price_ticks"] for lv in obs["bids"]] == sorted((lv["price_ticks"] for lv in obs["bids"]), reverse=True)  # fmt: skip
    assert obs["bids"][0]["price"] == f"{obs['bids'][0]['price_ticks'] / 100:.2f}"
    assert body["phase"] == "CONTINUOUS" and body["masks"] == []


def test_an_observation_is_not_carried_past_a_phase_change(app: Any, sid: str, base: World) -> None:  # fmt: skip
    """The opening uncross: the call's book is not the continuous book, and
    the engine publishes none after an uncross (AGF7)."""
    at = base.marks["phase_CONTINUOUS"] + MS
    body = _book(app, sid, at)
    assert body["state"] == "ended" and body["observation"] is None
    ended = body["ended"]
    assert ended["by"] == "phase_change"
    assert int(ended["at_ns"]) <= at and ended["last_observed_ns"] is not None


def test_a_halt_keeps_the_observed_book_and_says_so(app: Any, sid: str, base: World) -> None:  # fmt: skip
    body = _book(app, sid, base.marks["halt"] + 5 * aw.SEC)
    assert body["state"] == "observed"
    assert [m["kind"] for m in body["masks"]] == ["halt"]


def test_lost_records_end_the_observation(tmp_path: Any) -> None:
    world = build(tmp_path / "w", gap=True)
    app = make_audit_app(world)
    sid = _snapshot(app)
    heat = _get(app, f"/market/AAA/heatmap?snapshot_id={sid}")[1]
    (gap,) = [m for m in heat["masks"] if m["kind"] == "gap"]
    body = _book(app, sid, (int(gap["from_ns"]) + int(gap["to_ns"])) // 2)
    assert body["state"] == "ended" and body["ended"]["by"] == "gap"
    assert [m["kind"] for m in body["masks"]] == ["gap"]


def test_before_any_observation_there_is_none(app: Any, sid: str) -> None:
    books = _all_events(app, sid, "&topic=book.AAA")
    body = _book(app, sid, int(books[0]["receipt_ns"]) - 1)
    assert (body["state"], body["observation"], body["ended"]) == ("none", None, None)


def test_the_book_validates(app: Any, sid: str) -> None:
    assert _get(app, f"/market/AAA/book?snapshot_id={sid}")[0] == 400
    assert _get(app, f"/market/AAA/book?snapshot_id={sid}&at=-1")[0] == 400
    assert _get(app, f"/market/ZZZ/book?snapshot_id={sid}&at=1")[1]["error"]["code"] == "UNKNOWN_ENTITY"  # fmt: skip
