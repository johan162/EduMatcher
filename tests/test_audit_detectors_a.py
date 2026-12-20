"""Detectors A (Audit GUI AG28, design §4.2-§4.3, decision D3).

Layering/spoofing-like episodes, high-rate churn, repeated paired round
trips, a circular trading ring (bounded cycle search) and same-gateway
self-trade / SMP clusters, each run with the calibrated example profile
(`docs/examples/detector-profiles/classroom-r2.json`, D3: never a default)
over AG27's labelled scenario sessions through the real path: pinned,
prepared by the worker, scanned.

Per detector:
- it fires on its labelled scenario: every labelled episode is covered by a
  candidate group on the episode's gateways and symbol;
- it does not fire on the four benign look-alikes;
- its evidence (each component) carries the declared inputs, and the result
  the declared counter-explanations;
- the ring detector finds the labelled three-gateway ring, escalates it
  (it recurs), and escalates nothing in a market-maker-dominated session.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from edumatcher.audit.service.detectors import registry, scan
from edumatcher.audit.service.jobs import JobStore
from edumatcher.audit.service.snapshot import AuditCollection, create_snapshot, open_snapshot  # fmt: skip
from edumatcher.audit.service.worker import run_pending
from edumatcher.sim_scenarios import corpus, labels

REPO = Path(__file__).resolve().parents[1]
PROFILE = json.loads((REPO / "docs/examples/detector-profiles/classroom-r2.json").read_text())  # fmt: skip
MINUTES = 3.0
SEC = 1_000_000_000

DETECTORS = {
    "layering": "layering",
    "churn": "churn",
    "paired_round_trips": "paired_round_trips",
    "circular_ring": "circular_ring",
    "self_trade_smp": "self_trade_smp",
}
LOOKALIKES = ("mm_repricing", "halt_cancels", "news_reaction", "ioc_sweep")


@pytest.fixture(scope="module")
def scanned(tmp_path_factory: pytest.TempPathFactory) -> Callable[[str], tuple[dict[str, Any], labels.Manifest]]:  # fmt: skip
    """Scenario name -> (scan result by detector id, its labels)."""
    cache: dict[str, tuple[dict[str, Any], labels.Manifest]] = {}

    def get(name: str) -> tuple[dict[str, Any], labels.Manifest]:
        if name not in cache:
            root = tmp_path_factory.mktemp(name)
            coll = corpus.record(name, root / "session", minutes=MINUTES)
            store = root / "store"
            d = create_snapshot(AuditCollection(name, coll), store)
            JobStore(store / "jobs.db").submit("prepare", d.snapshot_id, {})
            assert run_pending(store) == 1
            result = scan.run_scan(store, open_snapshot(store, d.snapshot_id), {"profile": PROFILE}, lambda _: None)  # fmt: skip
            by_id = {r["detector"]["id"]: r for r in result["detectors"]}
            cache[name] = (by_id, labels.read(coll / labels.FILE))
        return cache[name]

    return get


def _members(key: str) -> tuple[set[str], str | None]:
    """A candidate key's gateways and symbol (``G|S``, ``A,B|S``, ``G``)."""
    gateways, _, symbol = key.partition("|")
    return set(gateways.split(",")), symbol or None


def _covers(group: dict[str, Any], lb: labels.Label) -> bool:
    gws, symbol = _members(group["key"])
    overlap = int(group["from_ns"]) <= lb.to_ns + SEC and int(group["to_ns"]) >= lb.from_ns - SEC  # fmt: skip
    return (
        overlap
        and set(lb.gateways) <= gws
        and (symbol or "").split(">")[0] in ("", lb.symbol)
    )


def test_the_release_registers_detectors_a() -> None:
    assert set(DETECTORS.values()) <= set(registry.REGISTRY)
    assert set(DETECTORS.values()) <= set(PROFILE["detectors"])


@pytest.mark.parametrize("scenario", sorted(DETECTORS))
def test_it_fires_on_its_labelled_scenario(scenario: str, scanned: Any) -> None:
    by_id, manifest = scanned(scenario)
    r = by_id[DETECTORS[scenario]]
    assert r["state"] == "completed", (r["state"], r["reason"], r["detail"])
    for lb in manifest.labels:
        assert any(_covers(g, lb) for g in r["candidates"]), (lb, [g["key"] for g in r["candidates"]])  # fmt: skip


@pytest.mark.parametrize("lookalike", LOOKALIKES)
@pytest.mark.parametrize("detector", sorted(DETECTORS.values()))
def test_it_does_not_fire_on_a_benign_look_alike(detector: str, lookalike: str, scanned: Any) -> None:  # fmt: skip
    by_id, _ = scanned(lookalike)
    r = by_id[detector]
    assert r["state"] == "completed", (r["state"], r["reason"], r["detail"])
    if detector == "circular_ring":
        # Rings occur by chance with a dominant market maker: what must not
        # happen is escalation (design §4.2: compare against recurrence).
        assert not [g for g in r["candidates"] if g["escalated"]], r["candidates"]
    else:
        assert r["candidates"] == [] and r["no_candidates"] is True, [g["key"] for g in r["candidates"]]  # fmt: skip


@pytest.mark.parametrize("scenario", sorted(DETECTORS))
def test_its_evidence_has_the_declared_inputs_and_counter_explanations(scenario: str, scanned: Any) -> None:  # fmt: skip
    by_id, _ = scanned(scenario)
    r = by_id[DETECTORS[scenario]]
    declared = r["detector"]
    assert declared["inputs"] and declared["alternatives"]
    assert r["counter_explanations"][: len(declared["alternatives"])] == declared["alternatives"]  # fmt: skip
    for group in r["candidates"]:
        for c in group["components"]:
            assert set(declared["inputs"]) <= set(c["inputs"]), (declared["inputs"], c["inputs"])  # fmt: skip
            assert c["evidence"], "a candidate names its records"


def test_the_labelled_ring_is_found_and_escalated(scanned: Any) -> None:
    by_id, manifest = scanned("circular_ring")
    r = by_id["circular_ring"]
    ring = [
        g for g in r["candidates"] if _members(g["key"])[0] == {"S01", "S02", "S03"}
    ]
    assert len(ring) == len(manifest.labels) >= 2
    assert all(g["escalated"] for g in ring)  # it recurs
    # The cycle's legs are the evidence: three trades, one per member.
    for g in ring:
        assert len(g["components"][0]["evidence"]) >= 3
        # Its path, in order, for the flow ring's overlay: back to its start,
        # one hop per leg, through every member.
        inputs = g["components"][0]["inputs"]
        path = inputs["path"]
        assert path[0] == path[-1] and len(path) == inputs["legs"] + 1
        assert set(path) == set(inputs["members"])


def test_a_market_maker_dominated_session_does_not_escalate_a_ring(scanned: Any) -> None:  # fmt: skip
    """mm_repricing: every trade has a market maker on one side."""
    by_id, _ = scanned("mm_repricing")
    assert not [g for g in by_id["circular_ring"]["candidates"] if g["escalated"]]


def test_the_scan_reports_its_comparisons(scanned: Any) -> None:
    by_id, _ = scanned("layering")
    for r in by_id.values():
        assert r["comparisons"] > 0
        assert r["windows"]["eligible"] > 0
