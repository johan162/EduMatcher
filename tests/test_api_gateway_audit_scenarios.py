"""Design §11.2 scenarios 7 and 13 as R1 has them (Audit GUI AG25).

Scenario 7: unsupported, insufficient, not-run or failed scans never render
"no suspicious activity". R1 runs no behavioural scan: the behaviour lane is
unavailable with its reason everywhere, never an empty success or a zero.

Scenario 13: a labelled scenario session shows its chip on every view,
frame and export, and a synthetic Explain-mode illustration never appears in
an evidence export. R1 has no labelled sessions (their context is not in
this release) and no illustrative frames: every frame is recorded or
reproduced, and no export holds an illustrative one.
"""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from typing import Any

import pytest

from edumatcher.audit.service import illustrations
from edumatcher.audit.service.session import AuditService
from tests import audit_gui_world as aw
from tests.audit_gui_world import World, build, make_audit_app, run_jobs
from tests.test_api_gateway_audit import _get, _post, _snapshot
from tests.test_api_gateway_audit_exports import _download


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> World:
    return build(tmp_path_factory.mktemp("audit-world"))


@pytest.fixture
def app(base: World, tmp_path: Path) -> Any:
    application = make_audit_app(base)
    application.state.audit = AuditService(application.state.audit.collections.values(), tmp_path / "store")  # fmt: skip
    return application


UNSCANNED = {
    "available": False,
    "reason": "NO_SCAN",
    "count": None,
    "detail": "no `scan` job has succeeded for this snapshot",
}


def test_scenario_7_the_behaviour_lane_is_never_an_empty_success(app: Any) -> None:
    sid = _snapshot(app)
    assert (
        _get(app, f"/summary?snapshot_id={sid}")[1]["findings"]["behaviour"]
        == UNSCANNED
    )
    assert (
        _get(app, f"/findings?snapshot_id={sid}")[1]["lanes"]["behaviour"] == UNSCANNED
    )
    status, err = _get(app, f"/findings?snapshot_id={sid}&lane=behaviour")
    assert (status, err["error"]["code"], err["error"]["field"]) == (400, "VALIDATION", "lane")  # fmt: skip
    lane = _get(app, f"/behaviour?snapshot_id={sid}")[1]
    assert (lane["result"], lane["detectors"]) == (
        None,
        [],
    )  # nothing ran: not "none found"
    # Nor does any report claim it: the debrief names the lanes it has.
    status, job = _post(
        app, "/jobs", {"kind": "debrief", "snapshot_id": sid, "options": {}}
    )
    run_jobs(app)
    data = _download(app, job["job_id"])[1]
    text = "".join(zipfile.ZipFile(io.BytesIO(data)).read(n).decode() for n in ("report.md", "report.html"))  # fmt: skip
    assert "suspicious" not in text.lower()


def test_scenario_13_no_labelled_session_and_no_illustrative_frame(app: Any, base: World) -> None:  # fmt: skip
    sid = _snapshot(app)
    status, err = _get(app, f"/context?snapshot_id={sid}&kind=scenario_label")
    assert status == 409  # no labels, so no chip to show
    for kind in sorted(illustrations.KINDS | {"flow_ring", "sankey"}):
        query = {
            "layering": f"symbol=AAA&gateway={aw.T2}",
            "momentum": f"symbol=AAA&gateway={aw.T2}",
            "swimlane": f"order={base.orders['layer_1']}",
        }.get(kind, "symbol=AAA")
        status, body = _get(app, f"/frames?snapshot_id={sid}&kind={kind}&{query}")
        assert status == 200, (kind, body)
        assert body["source"] in ("recorded", "reproduced"), kind
    status, job = _post(app, "/jobs", {"kind": "export", "snapshot_id": sid, "options": {"format": "bundle", "items": [{"kind": "gateway", "ref": aw.T2}]}})  # fmt: skip
    run_jobs(app)
    z = zipfile.ZipFile(io.BytesIO(_download(app, job["job_id"])[1]))
    blob = "".join(z.read(n).decode() for n in z.namelist())
    assert "illustrative" not in blob.lower()
    assert json.loads(z.read("inventory.json"))["snapshot_id"] == sid


def _unsafe(value: Any, path: str = "") -> list[str]:
    """Paths of integers a JavaScript number cannot hold exactly."""
    if isinstance(value, bool):
        return []
    if isinstance(value, int):
        return [path] if abs(value) > 2**53 else []
    if isinstance(value, dict):
        return [p for k, v in value.items() for p in _unsafe(v, f"{path}.{k}")]
    if isinstance(value, list):
        return [p for v in value for p in _unsafe(v, f"{path}[]")]
    return []


def test_no_audit_response_carries_an_unsafe_integer(app: Any, base: World) -> None:
    """Every epoch-ns value goes over JSON as a string (AGF127, AGF129): a
    browser either rounds a larger integer or, through the GUI's schemas,
    refuses the whole response. Real responses, with time filters and
    windows, not the hand-written examples."""
    sid = _snapshot(app)
    events = _get(app, f"/events?snapshot_id={sid}&limit=1000")[1]["events"]
    lo, hi = events[3]["receipt_ns"], events[-3]["receipt_ns"]
    order = base.orders["layer_1"]
    window = f"from={lo}&to={hi}"
    reads = [
        f"/summary?snapshot_id={sid}",
        f"/activity?snapshot_id={sid}",
        f"/symbols?snapshot_id={sid}",
        f"/participants?snapshot_id={sid}",
        f"/participants/{aw.T2}?snapshot_id={sid}",
        f"/flows?snapshot_id={sid}&symbol=AAA",
        f"/findings?snapshot_id={sid}",
        f"/events?snapshot_id={sid}&limit=1000",
        f"/events?snapshot_id={sid}&q=time%3E%3D{lo}%20time%3C{hi}&limit=1000",
        f"/episodes?snapshot_id={sid}&{window}",
        f"/market/AAA/heatmap?snapshot_id={sid}",
        f"/market/AAA/lifelines?snapshot_id={sid}&{window}",
        f"/market/AAA/quality?snapshot_id={sid}",
        f"/market/AAA/book?snapshot_id={sid}&at={hi}",
        f"/frames?snapshot_id={sid}&kind=flow_ring&symbol=AAA",
        f"/frames?snapshot_id={sid}&kind=swimlane&order={order}",
        f"/snapshots/{sid}",
        f"/snapshots/{sid}/coverage",
    ]
    for path in reads:
        status, body = _get(app, path)
        assert status == 200, (path, body)
        assert _unsafe(body) == [], path
    status, body = _post(app, "/analyze", {"snapshot_id": sid, "measure": "orders", "dimensions": ["gateway"], "from_ns": lo, "to_ns": hi})  # fmt: skip
    assert status == 200, body
    assert _unsafe(body) == []
    # The behavioural lane (AG33): a real scan with the example profile, its
    # lane, its result, and a threshold sweep's.
    profile = json.loads((Path(__file__).resolve().parents[1] / "docs/examples/detector-profiles/classroom-r2.json").read_text(encoding="utf-8"))  # fmt: skip
    status, scan = _post(app, "/jobs", {"kind": "scan", "snapshot_id": sid, "options": {"profile": profile}})  # fmt: skip
    assert status == 202, scan
    status, sweep = _post(app, "/jobs", {"kind": "threshold_sweep", "snapshot_id": sid, "options": {"profile": profile, "detector": "layering", "parameter": "window_ns", "values": ["30000000000", "60000000000"]}})  # fmt: skip
    assert status == 202, sweep
    run_jobs(app)
    for path in (f"/behaviour?snapshot_id={sid}", f"/results/{scan['job_id']}", f"/results/{sweep['job_id']}"):  # fmt: skip
        status, body = _get(app, path)
        assert status == 200, (path, body)
        assert _unsafe(body) == [], path
