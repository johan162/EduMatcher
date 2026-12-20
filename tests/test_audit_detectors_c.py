"""Detectors C (Audit GUI AG30, design §4.2-§4.3, decision D3).

Liquidity withdrawal before stress, preferential counterparty concentration,
repeated adverse-selection asymmetry, pre-publication positioning and
cross-symbol lead/lag, with the example profile over AG27's scenario
sessions through the real path (pinned, prepared, scanned), as AG28/AG29.

Additionally:
- pre-publication reads the simulator's news on the engine's clock through
  the measured offset (AGF70, AG30) and is unsupported without one;
  index and corporate-action events from the trail count as well;
- lead/lag is exploratory and multiple-comparison guarded: a candidate's
  binomial tail probability beats alpha divided by the triples tested,
  and the result says how many were tested.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from edumatcher.audit.service.detectors import registry
from edumatcher.audit.service.detectors.catalogue_c import binomial_tail
from edumatcher.sim_scenarios import corpus, labels
from tests.test_audit_detectors_a import LOOKALIKES, PROFILE, _covers
from tests.test_audit_detectors_b import _prepare_and_scan

MINUTES = 3.0

DETECTORS = {
    "liquidity_withdrawal": "liquidity_withdrawal",
    "counterparty_concentration": "counterparty_concentration",
    "adverse_selection": "adverse_selection",
    "pre_publication": "pre_publication",
    "lead_lag": "lead_lag",
}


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


def test_the_release_registers_detectors_c() -> None:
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
    for group in r["candidates"]:
        for c in group["components"]:
            assert set(declared["inputs"]) <= set(c["inputs"]), (declared["inputs"], c["inputs"])  # fmt: skip
            assert c["evidence"]


def test_pre_publication_reads_news_on_the_engine_clock(scanned: Any) -> None:
    by_id, manifest = scanned("pre_publication")
    for g in by_id["pre_publication"]["candidates"]:
        inputs = g["components"][0]["inputs"]
        assert inputs["source"] == "simulator_news"
        # Published after the positioning it follows, on the engine's clock.
        assert int(inputs["published_ns"]) >= int(g["to_ns"]) - 30 * 1_000_000_000
        assert int(inputs["offset_ns"]) == 250_000_000


def test_pre_publication_is_unsupported_without_a_measured_offset(
    tmp_path: Path,
) -> None:
    """Design §11.2 scenario 12: an unknown offset exceeds any window."""
    coll = corpus.record("pre_publication", tmp_path / "session", minutes=MINUTES)
    with closing(sqlite3.connect(coll / "market_sim_news.db")) as conn, conn:
        conn.execute("DELETE FROM engine_observations")
    r = _prepare_and_scan(tmp_path, coll, "pre_publication")["pre_publication"]
    assert (r["state"], r["reason"]) == ("unsupported", "CLOCK_OFFSET_UNKNOWN")
    assert r["candidates"] is None


def test_lead_lag_is_multiple_comparison_guarded(scanned: Any) -> None:
    by_id, _ = scanned("lead_lag")
    r = by_id["lead_lag"]
    for g in r["candidates"]:
        inputs = g["components"][0]["inputs"]
        assert inputs["tested"] >= 1
        assert inputs["p_value"] <= PROFILE["detectors"]["lead_lag"]["alpha"] / inputs["tested"]  # fmt: skip
        assert inputs["hits"] <= inputs["occurrences"]
        assert inputs["untested"] >= 0
    # No lead/lag in a session whose pattern is another.
    other, _ = scanned("layering")
    assert other["lead_lag"]["candidates"] == []


def test_the_binomial_tail() -> None:
    assert binomial_tail(0, 10, 0.3) == pytest.approx(1.0)
    assert binomial_tail(10, 10, 0.5) == pytest.approx(0.5**10)
    assert binomial_tail(3, 4, 0.5) == pytest.approx(5 / 16)
    assert binomial_tail(1, 5, 0.0) == 0.0
