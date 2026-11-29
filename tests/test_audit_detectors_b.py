"""Detectors B (Audit GUI AG29, design §4.2-§4.3, decision D3).

Price run and reversal, momentum ignition, stop-trigger hunting, iceberg
pinging, breaker gaming, auction indicative steering and close/open window
influence, with the example profile over AG27's scenario sessions, the real
path as in AG28 (pinned, prepared by the worker, scanned).

As AG28 for each: it fires on its labelled scenario, not on the four benign
look-alikes, and its evidence has the declared inputs and the result the
counter-explanations. Additionally the stop and iceberg detectors use only
the recorded trigger and refill links and mark those inputs privileged: on a
trail without the links they are unsupported, never inferred.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from edumatcher.audit.service.detectors import registry, scan
from edumatcher.audit.service.jobs import JobStore
from edumatcher.audit.service.snapshot import AuditCollection, create_snapshot, open_snapshot  # fmt: skip
from edumatcher.audit.service.worker import run_pending
from edumatcher.sim_scenarios import corpus, labels
from tests.test_audit_detectors_a import LOOKALIKES, PROFILE, _covers

MINUTES = 3.0

DETECTORS = {
    "price_run_reversal": "price_run_reversal",
    "momentum_ignition": "momentum_ignition",
    "stop_hunting": "stop_hunting",
    "iceberg_pinging": "iceberg_pinging",
    "breaker_gaming": "breaker_gaming",
    "auction_steering": "auction_steering",
    "close_window": "close_window",
}


def _prepare_and_scan(root: Path, coll: Path, name: str) -> dict[str, Any]:
    store = root / "store"
    d = create_snapshot(AuditCollection(name, coll), store)
    JobStore(store / "jobs.db").submit("prepare", d.snapshot_id, {})
    assert run_pending(store) == 1
    result = scan.run_scan(store, open_snapshot(store, d.snapshot_id), {"profile": PROFILE}, lambda _: None)  # fmt: skip
    return {r["detector"]["id"]: r for r in result["detectors"]}


@pytest.fixture(scope="module")
def scanned(tmp_path_factory: pytest.TempPathFactory) -> Callable[[str], tuple[dict[str, Any], labels.Manifest]]:  # fmt: skip
    cache: dict[str, tuple[dict[str, Any], labels.Manifest]] = {}

    def get(name: str) -> tuple[dict[str, Any], labels.Manifest]:
        if name not in cache:
            root = tmp_path_factory.mktemp(name)
            coll = corpus.record(name, root / "session", minutes=MINUTES)
            cache[name] = (_prepare_and_scan(root, coll, name), labels.read(coll / labels.FILE))  # fmt: skip
        return cache[name]

    return get


def test_the_release_registers_detectors_b() -> None:
    assert set(DETECTORS.values()) <= set(registry.REGISTRY)
    assert set(DETECTORS.values()) <= set(PROFILE["detectors"])


@pytest.mark.parametrize("scenario", sorted(DETECTORS))
def test_it_fires_on_its_labelled_scenario(scenario: str, scanned: Any) -> None:
    by_id, manifest = scanned(scenario)
    r = by_id[DETECTORS[scenario]]
    assert r["state"] == "completed", (r["state"], r["reason"], r["detail"])
    for lb in manifest.labels:
        assert any(_covers(g, lb) for g in r["candidates"]), (lb, [(g["key"], g["from_ns"]) for g in r["candidates"]])  # fmt: skip


@pytest.mark.parametrize("lookalike", LOOKALIKES)
@pytest.mark.parametrize("detector", sorted(DETECTORS.values()))
def test_it_does_not_fire_on_a_benign_look_alike(detector: str, lookalike: str, scanned: Any) -> None:  # fmt: skip
    by_id, _ = scanned(lookalike)
    r = by_id[detector]
    assert r["state"] == "completed", (r["state"], r["reason"], r["detail"])
    assert r["candidates"] == [] and r["no_candidates"] is True, [(g["key"], g["components"][0]["inputs"]) for g in r["candidates"]]  # fmt: skip


@pytest.mark.parametrize("scenario", sorted(DETECTORS))
def test_its_evidence_has_the_declared_inputs_and_counter_explanations(scenario: str, scanned: Any) -> None:  # fmt: skip
    by_id, _ = scanned(scenario)
    r = by_id[DETECTORS[scenario]]
    declared = r["detector"]
    assert declared["inputs"] and declared["alternatives"]
    assert r["counter_explanations"][: len(declared["alternatives"])] == declared["alternatives"]  # fmt: skip
    assert set(declared["privileged"]) <= set(declared["inputs"])
    for group in r["candidates"]:
        for c in group["components"]:
            assert set(declared["inputs"]) <= set(c["inputs"]), (declared["inputs"], c["inputs"])  # fmt: skip
            assert c["evidence"]


@pytest.mark.parametrize(
    ("detector", "privileged", "link"),
    [
        ("stop_hunting", {"triggered_stops", "stop_owners"}, "order.triggered."),
        ("iceberg_pinging", {"refills"}, "engine.trace."),
    ],
)
def test_privileged_inputs_are_marked_and_only_recorded_links_used(
    detector: str, privileged: set[str], link: str, scanned: Any, tmp_path: Path
) -> None:
    """The stop detector reads the recorded trigger links (`order.triggered`),
    the iceberg detector the recorded refills (`engine.trace`); both are
    operator-only, so marked privileged. Without those records the detector
    is unsupported: nothing is inferred from prices or quantities."""
    by_id, _ = scanned(detector)
    r = by_id[detector]
    assert set(r["detector"]["privileged"]) == privileged
    assert link in r["detector"]["requires"]
    # The same session with the links taken out of the trail.
    coll = corpus.record(detector, tmp_path / "session", minutes=MINUTES)
    log = coll / "audit.log"
    log.write_text("".join(ln for ln in log.read_text(encoding="utf-8").splitlines(keepends=True) if f"] [{link}" not in ln), encoding="utf-8")  # fmt: skip
    stripped = _prepare_and_scan(tmp_path, coll, detector)[detector]
    assert (stripped["state"], stripped["reason"]) == ("unsupported", "MISSING_EVENTS")
    assert stripped["candidates"] is None


def test_steering_and_close_window_are_told_apart(scanned: Any) -> None:
    """Steering cancels before the uncross; close-window influence stays to it."""
    steering, _ = scanned("auction_steering")
    assert steering["close_window"]["candidates"] == []
    closing, _ = scanned("close_window")
    assert closing["auction_steering"]["candidates"] == []
