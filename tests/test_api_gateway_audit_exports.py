"""Exports (Audit GUI AG23, design §9.8, §8.1 redaction): the evidence
bundle from the basket, the CSV tables and the Parquet notebook export, as
an ``export`` job whose archive is downloaded from ``/exports/{job_id}``.

A bundle reproduces each item through the API it names, from the pinned
descriptor; its hash inventory verifies; it lists what was redacted or cut.
No credential and no host path leaves in an export.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path
from typing import Any

import pytest

from edumatcher.audit.service import exports
from edumatcher.audit.service.session import AuditService
from tests import audit_gui_world as aw
from tests.api_gateway_harness import call
from tests.audit_gui_world import World, build, make_audit_app, run_jobs
from tests.test_api_gateway_audit import _all_events, _get, _post, _snapshot

_V1 = "/api/v1/audit"


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> World:
    return build(tmp_path_factory.mktemp("audit-world"))


@pytest.fixture
def app(base: World, tmp_path: Path) -> Any:
    application = make_audit_app(base)
    application.state.audit = AuditService(
        application.state.audit.collections.values(), tmp_path / "store"
    )
    return application


def _export(app: Any, sid: str, **options: Any) -> dict[str, Any]:
    status, job = _post(app, "/jobs", {"kind": "export", "snapshot_id": sid, "options": options})  # fmt: skip
    assert status == 202, job
    run_jobs(app)
    return _get(app, f"/jobs/{job['job_id']}")[1]


def _download(app: Any, job_id: str, key: str = aw.ADMIN_KEY) -> tuple[int, bytes]:
    import asyncio

    status, headers, body = asyncio.run(
        call(app, "GET", f"{_V1}/exports/{job_id}", authorization=f"Bearer {key}", raw=True)  # fmt: skip
    )
    return status, body if isinstance(body, bytes) else json.dumps(body).encode()


def _archive(app: Any, job: dict[str, Any]) -> zipfile.ZipFile:
    assert job["state"] == "succeeded", job
    status, data = _download(app, job["job_id"])
    assert status == 200
    result = _get(app, f"/results/{job['job_id']}")[1]["content"]
    assert hashlib.sha256(data).hexdigest() == result["archive"]["sha256"]
    return zipfile.ZipFile(io.BytesIO(data))


def _items(app: Any, sid: str, base: World) -> list[dict[str, Any]]:
    findings = _get(app, f"/findings?snapshot_id={sid}&limit=5")[1]["findings"]
    episode = _get(app, f"/episodes?snapshot_id={sid}&q=id:{base.orders['layer_1']}")[1]["episodes"][0]  # fmt: skip
    return [
        {"kind": "order", "ref": f"{base.orders['layer_1']}:0"},
        {"kind": "episode", "ref": str(episode["id"])},
        {"kind": "finding", "ref": str(findings[0]["pos"])},
        {"kind": "gateway", "ref": aw.T2},
    ]


# --- the evidence bundle --------------------------------------------------------


def test_a_bundle_reproduces_its_items_from_the_pinned_descriptor(app: Any, base: World) -> None:  # fmt: skip
    sid = _snapshot(app)
    items = _items(app, sid, base)
    z = _archive(app, _export(app, sid, format="bundle", items=items))
    names = set(z.namelist())
    assert {"descriptor.json", "summary.md", "inventory.json"} <= names
    # The pinned descriptor: the snapshot's own files and hashes.
    descriptor = json.loads(z.read("descriptor.json"))
    snap = _get(app, f"/snapshots/{sid}")[1]
    assert [(f["name"], f["sha256"]) for f in descriptor["files"]] == [(f["name"], f["sha256"]) for f in snap["files"]]  # fmt: skip
    # Each item, asked again through the API it names, answers the same.
    stored = [json.loads(z.read(n)) for n in sorted(names) if n.startswith("items/")]
    assert len(stored) == len(items)
    for item in stored:
        status, body = _get(app, item["reproduce"]["api"].removeprefix(_V1))
        assert status == 200, (item["item"], body)
        for key in item["reproduce"]["compare"]:
            assert body[key] == item["content"][key], (item["item"], key)


def test_an_order_item_is_its_records_as_events_lists_them(app: Any, base: World) -> None:  # fmt: skip
    sid = _snapshot(app)
    order = base.orders["layer_1"]
    z = _archive(app, _export(app, sid, format="bundle", items=[{"kind": "order", "ref": f"{order}:0"}]))  # fmt: skip
    (name,) = [n for n in z.namelist() if n.startswith("items/")]
    item = json.loads(z.read(name))
    assert [r["key"] for r in item["content"]["events"]] == [e["key"] for e in _all_events(app, sid, f"&order_id={order}")]  # fmt: skip


def test_the_hash_inventory_verifies(app: Any, base: World) -> None:
    sid = _snapshot(app)
    z = _archive(app, _export(app, sid, format="bundle", items=_items(app, sid, base)))
    inventory = json.loads(z.read("inventory.json"))
    assert inventory["snapshot_id"] == sid and inventory["generation"] == 1
    listed = {m["name"]: m for m in inventory["members"]}
    assert set(listed) == set(z.namelist()) - {"inventory.json"}
    for name, m in listed.items():
        data = z.read(name)
        assert (hashlib.sha256(data).hexdigest(), len(data)) == (
            m["sha256"],
            m["bytes"],
        )
    assert "redactions" in inventory and "truncations" in inventory


def test_truncations_are_listed(app: Any, base: World, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    sid = _snapshot(app)
    monkeypatch.setattr(exports, "ITEM_RECORDS", 2)
    order = base.orders["layer_1"]
    job = _export(
        app, sid, format="bundle", items=[{"kind": "order", "ref": f"{order}:0"}]
    )
    inventory = json.loads(_archive(app, job).read("inventory.json"))
    (cut,) = inventory["truncations"]
    total = len(_all_events(app, sid, f"&order_id={order}"))
    assert (cut["kept"], cut["total"]) == (2, total) and order in cut["what"]


# --- tables: CSV and Parquet ----------------------------------------------------


def test_the_notebook_export_reloads_in_pandas_with_its_schema(app: Any) -> None:
    pd = pytest.importorskip("pandas")
    # The Parquet writer is the optional `audit` extra (CI installs only the
    # dev group); without it the export is unavailable, tested below.
    pytest.importorskip("pyarrow")
    sid = _snapshot(app)
    z = _archive(app, _export(app, sid, format="parquet", symbol="AAA"))
    descriptor = json.loads(z.read("descriptor.json"))
    assert descriptor["tick_scales"] == {"AAA": aw.TICK_DECIMALS["AAA"]}
    assert descriptor["metrics"]["executions"]["unit"] == "executions"
    for name, table in descriptor["tables"].items():
        frame = pd.read_parquet(io.BytesIO(z.read(f"{name}.parquet")))
        assert list(frame.columns) == [c["name"] for c in table["columns"]]
        assert len(frame) == table["rows"]
        for c in table["columns"]:
            assert c["unit"] is None or isinstance(c["unit"], str)
    trades = pd.read_parquet(io.BytesIO(z.read("trades.parquet")))
    assert len(trades) == sum(e.symbol == "AAA" for e in aw.EXECUTIONS)
    assert sorted(trades["qty"].tolist()) == sorted(e.qty for e in aw.EXECUTIONS if e.symbol == "AAA")  # fmt: skip
    # Nanoseconds stay exact integers, ids exact strings.
    assert (
        trades["t_ns"].dtype.kind == "i" and trades["trade_id"].map(type).eq(str).all()
    )


def test_without_pyarrow_parquet_is_unavailable_not_failed(app: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    sid = _snapshot(app)
    # A None in sys.modules makes every import of it fail, imported before or not.
    monkeypatch.setitem(sys.modules, "pyarrow", None)
    monkeypatch.setitem(sys.modules, "pyarrow.parquet", None)
    job = _export(app, sid, format="parquet", symbol="AAA")
    assert (job["state"], job["reason"]) == ("unavailable", "PARQUET_UNAVAILABLE")
    # NDJSON and CSV still work.
    assert _export(app, sid, format="csv", symbol="AAA")["state"] == "succeeded"


def test_csv_escapes_formula_leading_cells(app: Any) -> None:
    for risky in ("=1+1", "+1", "-1", "@SUM(A1)", "\t=1", "\r=1"):
        assert exports.safe_cell(risky) == "'" + risky
    assert exports.safe_cell("TRADER01") == "TRADER01" and exports.safe_cell(-5) == "-5"
    sid = _snapshot(app)
    z = _archive(app, _export(app, sid, format="csv", symbol="AAA"))
    for name in z.namelist():
        if not name.endswith(".csv"):
            continue
        for row in csv.reader(io.StringIO(z.read(name).decode())):
            for cell in row:
                assert not cell or cell[0] not in "=+@\t\r" or cell.startswith("'"), (name, cell)  # fmt: skip


# --- redaction and authorization ------------------------------------------------


def test_no_credential_or_host_path_leaves_in_an_export(app: Any, base: World) -> None:
    sid = _snapshot(app)
    jobs = [
        _export(app, sid, format="bundle", items=_items(app, sid, base)),
        _export(app, sid, format="csv"),
    ]
    for job in jobs:
        z = _archive(app, job)
        blob = b"".join(z.read(n) for n in z.namelist())
        assert aw.ADMIN_KEY.encode() not in blob
        assert str(base.data).encode() not in blob
        assert aw.ADMIN_KEY not in json.dumps(job)
    # The recorded configuration text is replaced by its hash, and listed.
    inventory = json.loads(_archive(app, jobs[1]).read("inventory.json"))
    rules = {r["rule"] for r in inventory["redactions"]}
    assert {"configuration_text", "host_path"} <= rules


def test_redaction_rules() -> None:
    record = {
        "fields": {
            "api_key": "k-1",
            "password": "p",
            "note": "ok",
            "nested": {"secret": "s"},
        }
    }
    redacted, hits = exports.redact_record(record)
    assert (
        redacted["fields"]["api_key"]
        == redacted["fields"]["password"]
        == exports.REDACTED
    )
    assert redacted["fields"]["nested"]["secret"] == exports.REDACTED
    assert redacted["fields"]["note"] == "ok" and hits["credential"] == 3


def test_a_trader_key_may_not_download(app: Any, base: World) -> None:
    sid = _snapshot(app)
    job = _export(app, sid, format="bundle", items=_items(app, sid, base))
    status, _ = _download(app, job["job_id"], key=aw.TRADER_KEY)
    assert status == 403


# --- expiry and validation ------------------------------------------------------


def test_an_expired_generation_is_unavailable(app: Any) -> None:
    sid = _snapshot(app)
    for _ in range(2):  # two rebuilds: the first generation is removed
        assert _post(app, "/jobs", {"kind": "prepare", "snapshot_id": sid, "options": {"force": True}})[0] == 202  # fmt: skip
        run_jobs(app)
    job = _export(app, sid, format="csv", generation=1)
    assert (job["state"], job["reason"]) == ("unavailable", "GENERATION_EXPIRED")


@pytest.mark.parametrize(
    "options",
    [
        {},
        {"format": "pdf"},
        {"format": "bundle"},
        {"format": "bundle", "items": [{"kind": "spaceship", "ref": "x"}]},
        {"format": "bundle", "items": [{"kind": "order", "ref": "x"}] * 101},
        {"format": "csv", "items": [{"kind": "order", "ref": "x"}]},
    ],
)
def test_an_export_request_is_validated(app: Any, options: dict[str, Any]) -> None:
    sid = _snapshot(app)
    status, _ = _post(app, "/jobs", {"kind": "export", "snapshot_id": sid, "options": options})  # fmt: skip
    assert status == 400
