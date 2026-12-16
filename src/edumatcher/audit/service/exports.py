"""Exports of a snapshot (workplan AG23, design §9.8, §8.1 redaction).

An ``export`` job writes one zip archive, published only once complete:

``bundle``
    the evidence bundle of a basket: the pinned descriptor, one file per
    item with its content and the API request that answers it again
    (``reproduce``), and a Markdown summary;
``csv``, ``parquet``
    the notebook tables of a scope (a symbol, a window): the normalised
    records, the order lifecycles, the trades and the participants'
    metrics, with a ``descriptor.json`` of their columns, units and tick
    scales, the metric definitions and the pinned descriptor. Parquet needs
    ``pyarrow`` (the optional ``audit`` extra, decision D8): without it the
    job is ``unavailable`` (``PARQUET_UNAVAILABLE``), not failed.

Every archive carries ``inventory.json``: each member's SHA-256 and size,
what was redacted (credentials, the recorded configuration text, host
paths) and what was cut (with how much was kept of how much). Exports are
bounded derivatives, never the whole archive; redaction is applied to the
copies, the evidence itself is never changed.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import shutil
import zipfile
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from edumatcher.audit.service import generations, metrics
from edumatcher.audit.service.filters import EVENTS
from edumatcher.audit.service.filters import parse as parse_filter
from edumatcher.audit.service.rerunjob import JobUnavailable
from edumatcher.audit.service.snapshot import Snapshot

BUNDLE, CSV, PARQUET = "bundle", "csv", "parquet"
FORMATS = (BUNDLE, CSV, PARQUET)
ITEM_KINDS = ("order", "episode", "finding", "gap", "gateway", "candidate")
MAX_ITEMS = 100
#: Records one bundle item keeps; past it the inventory says so.
ITEM_RECORDS = 1000
#: Rows one notebook table keeps.
TABLE_ROWS = 1_000_000
ARCHIVE = "export.zip"
EXPORTS = "exports"
REDACTED = "[REDACTED]"
PARQUET_UNAVAILABLE = "PARQUET_UNAVAILABLE"
GENERATION_EXPIRED = "GENERATION_EXPIRED"
V1 = "/api/v1/audit"

#: Field names that carry a credential, wherever they sit in a record.
_CREDENTIAL = re.compile(r"(^|_)(api_?key|key|secret|password|passwd|token|authorization|credentials?)($|_)", re.I)  # fmt: skip
#: A spreadsheet reads a cell starting with these as a formula.
_FORMULA = ("=", "+", "-", "@", "\t", "\r")


# -- redaction (shared with the debrief reports, AG24) -----------------------


def redact_record(record: dict[str, Any]) -> tuple[dict[str, Any], Counter[str]]:
    """A copy of an ``/events`` row with credentials and the recorded
    configuration text replaced; and how many of each were."""
    hits: Counter[str] = Counter()

    def walk(value: Any) -> Any:
        if isinstance(value, dict):
            out = {}
            for k, v in value.items():
                if _CREDENTIAL.search(str(k)) and v is not None:
                    hits["credential"] += 1
                    out[k] = REDACTED
                else:
                    out[k] = walk(v)
            return out
        if isinstance(value, list):
            return [walk(v) for v in value]
        return value

    copy = dict(record)
    fields = walk(dict(record.get("fields") or {}))
    config = fields.get("config")
    if isinstance(config, str) and config:
        # The deployed configuration: its hash identifies it, its text may
        # carry paths and credentials.
        fields["config"] = {"redacted": "configuration_text", "sha256": hashlib.sha256(config.encode()).hexdigest()}  # fmt: skip
        hits["configuration_text"] += 1
    copy["fields"] = fields
    return copy, hits


def redact_descriptor(raw: dict[str, Any], collection_id: str) -> tuple[dict[str, Any], Counter[str]]:  # fmt: skip
    """The pinned descriptor without host paths: the collection is named by
    its id, as the API names it."""
    hits: Counter[str] = Counter()
    root = str(raw.get("source_root") or "")

    def walk(value: Any) -> Any:
        if isinstance(value, dict):
            return {k: walk(v) for k, v in value.items()}
        if isinstance(value, list):
            return [walk(v) for v in value]
        if isinstance(value, str) and root and root in value:
            hits["host_path"] += 1
            return value.replace(root, f"<collection {collection_id}>")
        return value

    return walk(raw), hits


def safe_cell(value: Any) -> str:
    """A CSV cell a spreadsheet will not run: text that would start a
    formula gets a leading apostrophe. Numbers are written as they are."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    text = value if isinstance(value, str) else json.dumps(value, sort_keys=True)
    return "'" + text if text.startswith(_FORMULA) else text


# -- the archive -------------------------------------------------------------


class Archive:
    def __init__(self) -> None:
        self.members: dict[str, bytes] = {}
        self.redactions: Counter[str] = Counter()
        self.truncations: list[dict[str, Any]] = []

    def add(self, name: str, data: bytes | str) -> None:
        self.members[name] = data.encode() if isinstance(data, str) else data

    def json(self, name: str, value: Any) -> None:
        self.add(name, json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False))

    def cut(self, what: str, kept: int, total: int) -> None:
        if total > kept:
            self.truncations.append({"what": what, "kept": kept, "total": total})

    def write(self, path: Path, head: dict[str, Any]) -> dict[str, Any]:
        members = [
            {"name": n, "sha256": hashlib.sha256(d).hexdigest(), "bytes": len(d)}
            for n, d in sorted(self.members.items())
        ]
        redactions = [
            {"rule": r, "count": n} for r, n in sorted(self.redactions.items())
        ]
        inventory = {**head, "members": members, "redactions": redactions, "truncations": self.truncations}  # fmt: skip
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            for n, d in sorted(self.members.items()):
                z.writestr(n, d)
            z.writestr(
                "inventory.json", json.dumps(inventory, indent=2, sort_keys=True)
            )
        data = path.read_bytes()
        return {
            "archive": {"name": ARCHIVE, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()},  # fmt: skip
            "members": members,
            "redactions": redactions,
            "truncations": self.truncations,
        }


def records(view: Any, text: str, limit: int) -> tuple[list[dict[str, Any]], int]:
    """Up to *limit* records the events filter *text* matches, and how many match."""
    flt = parse_filter(EVENTS, text)
    rows: list[dict[str, Any]] = []
    start: int | None = 0
    total = 0
    while start is not None:
        page, start = view.events(flt, start, 1000)
        total += len(page)
        rows += page[: max(0, limit - len(rows))]
    return rows, total


# -- the bundle --------------------------------------------------------------


#: What a behavioural candidate does not establish, in every bundle that holds one.
CANDIDATE_LIMITS = (
    "A behavioural candidate is a detector rule's measurement of recorded "
    "events against a baseline. It does not establish intent, common "
    "ownership or misconduct, and its strength is not a probability."
)


def _candidate(scans: list[Any], ref: str) -> dict[str, Any]:
    """The candidate ``<detector>:<group id>`` of the newest succeeded scan
    that has it, with its rule, thresholds and counter-explanations."""
    detector, _, group = ref.partition(":")
    for job in scans:
        for r in (job.result or {}).get("detectors", []):
            if r["detector"]["id"] != detector:
                continue
            for g in r.get("candidates") or ():
                if g["id"] == group:
                    statement = f"{detector} candidate (detector version {r['detector']['version']}, profile {r['profile']['id']} {r['profile']['version']}): {r['detector']['rule']}"  # fmt: skip
                    content = {"statement": statement, "does_not_establish": CANDIDATE_LIMITS, "scan_job": job.job_id, "detector": r["detector"], "thresholds": r["thresholds"], "scope": r["scope"], "group": g, "counter_explanations": r["counter_explanations"]}  # fmt: skip
                    return {"content": content, "reproduce": {"api": f"{V1}/results/{job.job_id}", "compare": ["detectors"]}}  # fmt: skip
    raise JobUnavailable("UNKNOWN_ENTITY", f"no candidate {ref!r} in a succeeded scan of this snapshot")  # fmt: skip


def _item(view: Any, snapshot_id: str, kind: str, ref: str, archive: Archive, scans: list[Any]) -> dict[str, Any]:  # fmt: skip
    g = view.generation
    q = f"snapshot_id={snapshot_id}"
    if kind == "candidate":
        return _candidate(scans, ref)
    if kind == "order":
        order, _, run = ref.partition(":")
        text = f"order:{order}" + (f" run:{run}" if run.isdigit() else "")
        rows, total = records(view, text, ITEM_RECORDS)
        archive.cut(f"records of order {order}", len(rows), total)
        events = []
        for r in rows:
            clean, hits = redact_record(r)
            archive.redactions.update(hits)
            events.append(clean)
        run_q = f"&q=run:{run}" if run.isdigit() else ""
        return {
            "content": {"order_id": order, "run": int(run) if run.isdigit() else None, "events": events},  # fmt: skip
            "reproduce": {"api": f"{V1}/events?{q}&order_id={order}&limit={ITEM_RECORDS}{run_q}", "compare": ["events"]},  # fmt: skip
        }
    if kind == "episode":
        content = view.episode(int(ref))
        return {"content": content, "reproduce": {"api": f"{V1}/episodes/{int(ref)}?{q}", "compare": sorted(content)}}  # fmt: skip
    if kind == "finding":
        content = view.finding_card(int(ref))
        return {"content": content, "reproduce": {"api": f"{V1}/findings/{int(ref)}?{q}&generation={g}", "compare": sorted(content)}}  # fmt: skip
    if kind == "gap":
        run, _, after = ref.partition(":")
        gaps = [gap for gap in view.descriptor.gaps if str(gap.run) == run and str(gap.after_eseq) == after]  # fmt: skip
        content = {"gaps": [asdict(gap) for gap in gaps]}
        return {"content": content, "reproduce": {"api": f"{V1}/snapshots/{snapshot_id}/coverage?generation={g}", "compare": []}}  # fmt: skip
    agg = view.aggregates()
    if ref not in agg["gateways"]:
        raise JobUnavailable("UNKNOWN_ENTITY", f"no activity of gateway {ref!r} in this snapshot")  # fmt: skip
    g_row = agg["gateways"][ref]
    content = {
        "participant": metrics.participant(ref, g_row),
        "symbols": metrics.participant_symbols(g_row, agg["scales"]),
    }
    return {"content": content, "reproduce": {"api": f"{V1}/participants/{ref}?{q}", "compare": ["participant", "symbols"]}}  # fmt: skip


def _bundle(view: Any, snapshot_id: str, items: Iterable[dict[str, Any]], question: str | None, archive: Archive, scans: list[Any]) -> None:  # fmt: skip
    lines = [f"# Evidence bundle, snapshot {snapshot_id}", ""]
    if question:
        lines += [f"Question: {question}", ""]
    lines += [f"Read-model generation {view.generation}. Each item names the API request that answers it again.", ""]  # fmt: skip
    for item in items:
        kind, ref = str(item["kind"]), str(item["ref"])
        body = _item(view, snapshot_id, kind, ref, archive, scans)
        safe = re.sub(r"[^A-Za-z0-9_.:-]", "_", ref).replace(":", "-")
        archive.json(
            f"items/{kind}-{safe}.json", {"item": {"kind": kind, "ref": ref}, **body}
        )
        if kind == "candidate":
            lines.append(f"- candidate `{ref}`: {body['content']['statement']} Not a finding of misconduct: {CANDIDATE_LIMITS} `{body['reproduce']['api']}`")  # fmt: skip
        else:
            lines.append(f"- {kind} `{ref}`: `{body['reproduce']['api']}`")
    elig = view.descriptor.eligibility or {}
    lines += ["", "## Re-run eligibility", ""]
    for name, e in sorted(elig.items()):
        lines.append(f"- {name}: {'eligible' if e.eligible else 'not eligible (' + str(e.earliest_missing) + ')'}")  # fmt: skip
    lines += ["", "Redactions and truncations are listed in `inventory.json`."]
    archive.add("summary.md", "\n".join(lines) + "\n")


# -- the notebook tables -----------------------------------------------------

Column = tuple[str, str, str | None, str]  # name, type, unit, description

TABLES: dict[str, list[Column]] = {
    "events": [
        ("key", "string", None, "Canonical key, as /events names the record"),
        ("run", "int", None, "Engine run"),
        ("eseq", "int", None, "Engine-wide sequence"),
        ("receipt_ns", "int", "ns", "Recorder receipt time, epoch ns"),
        ("topic", "string", None, "Recorded topic"),
        ("kind", "string", None, "Topic with its wildcard resolved"),
        ("symbol", "string", None, "Symbol"),
        ("actor", "string", None, "Gateway or symbol of the topic"),
        ("msg_id", "string", None, "Message id"),
        ("causation_id", "string", None, "Causing message id"),
        ("fields", "string", None, "The payload as JSON (redacted)"),
    ],
    "orders": [
        ("order_id", "string", None, "Order id"),
        ("run", "int", None, "Engine run"),
        ("symbol", "string", None, "Symbol"),
        ("gateway", "string", None, "Owning gateway"),
        ("side", "string", None, "BUY or SELL"),
        ("type", "string", None, "Order type"),
        ("quote", "bool", None, "A quote leg"),
        ("quantity", "int", "shares", "Largest quantity carried (fill policy)"),
        ("filled", "int", "shares", "Shares filled"),
        ("end", "string", None, "How it ended (filled, cancel.owner, ...)"),
        ("end_reason", "string", None, "System cancel reason"),
        ("lifetime_ns", "int", "ns", "Admission to end; null while open"),
        ("phase", "string", None, "Phase at admission"),
    ],
    "trades": [
        ("key", "string", None, "Canonical key of the trade.executed record"),
        ("run", "int", None, "Engine run"),
        ("t_ns", "int", "ns", "Receipt time, epoch ns"),
        ("symbol", "string", None, "Symbol"),
        ("trade_id", "string", None, "Trade id"),
        ("price_ticks", "int", "ticks", "Price in the symbol's ticks (tick_scales)"),
        ("qty", "int", "shares", "Quantity"),
        ("aggressor", "string", None, "Taker side; null in an auction"),
        ("buyer", "string", None, "Buying gateway"),
        ("seller", "string", None, "Selling gateway"),
    ],
    "participants": [
        ("gateway", "string", None, "Gateway"),
        ("executions", "int", "executions", "metrics: executions"),
        ("orders_admitted", "int", "orders", "metrics: orders_admitted"),
        ("quote_legs", "int", "legs", "metrics: quote_legs"),
        ("owner_cancels", "int", "orders", "metrics: owner_cancels"),
        ("cancelled_order_rate", "float", "share", "metrics: cancelled_order_rate"),
        (
            "message_to_trade",
            "float",
            "messages per execution",
            "metrics: message_to_trade",
        ),
        ("lifetime_median_ns", "int", "ns", "metrics: lifetime"),
        ("rejected", "int", "orders", "metrics: outcomes"),
    ],
}


def _tables(view: Any, symbol: str | None, start: int | None, end: int | None, archive: Archive) -> dict[str, list[dict[str, Any]]]:  # fmt: skip
    model = view.market_model()
    names = [symbol] if symbol else model.symbol_names()
    clauses = [f"symbol:{symbol}" if symbol else "", f"time>={start}" if start is not None else "", f"time<{end}" if end is not None else ""]  # fmt: skip
    rows, total = records(view, " ".join(c for c in clauses if c), TABLE_ROWS)
    archive.cut("records of the scope", len(rows), total)
    events = []
    for r in rows:
        clean, hits = redact_record(r)
        archive.redactions.update(hits)
        events.append(
            {
                **{k: clean.get(k) for k in ("key", "run", "eseq", "topic", "kind", "symbol", "actor", "msg_id", "causation_id")},  # fmt: skip
                "receipt_ns": int(clean["receipt_ns"]),
                "fields": json.dumps(clean["fields"], sort_keys=True),
            }
        )
    lo = start if start is not None else model.first
    hi = end if end is not None else model.last + 1
    orders = [
        {
            "order_id": oid,
            "run": a["run"],
            "symbol": a["symbol"],
            "gateway": a["gateway"],
            "side": a["side"],
            "type": a["type"],
            "quote": a["quote"],
            "quantity": a["quantity"],
            "filled": a["filled"],
            "end": a["end"],
            "end_reason": a["reason"],
            "lifetime_ns": a["lifetime"],
            "phase": a["phase"],
        }
        for (oid, _run), a in sorted(model.orders().items())
        if a["symbol"] in names
    ]
    trades = []
    for name in names:
        found, _, _ = model.symbol_trades(name, lo, hi)
        trades += [
            {"key": t.key, "run": t.run, "t_ns": t.t, "symbol": name, "trade_id": t.trade_id, "price_ticks": t.price_ticks, "qty": t.qty, "aggressor": t.aggressor, "buyer": t.buyer, "seller": t.seller}  # fmt: skip
            for t in found
        ]
    agg = view.aggregates()
    participants = []
    for gw, g in sorted(agg["gateways"].items()):
        p = metrics.participant(gw, g)
        median = p["lifetime"]["median_ns"]
        participants.append(
            {
                "gateway": gw,
                "executions": p["executions"],
                "orders_admitted": p["orders_admitted"],
                "quote_legs": p["quote_legs"],
                "owner_cancels": p["owner_cancels"],
                "cancelled_order_rate": p["cancelled_order_rate"]["value"],
                "message_to_trade": p["message_to_trade"]["value"],
                "lifetime_median_ns": None if median is None else int(median),
                "rejected": p["outcomes"]["rejected"],
            }
        )
    return {
        "events": events,
        "orders": orders,
        "trades": trades,
        "participants": participants,
    }


def _csv(rows: list[dict[str, Any]], columns: list[Column]) -> str:
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow([c[0] for c in columns])
    for r in rows:
        w.writerow([safe_cell(r.get(c[0])) for c in columns])
    return out.getvalue()


def _parquet(rows: list[dict[str, Any]], columns: list[Column]) -> bytes:
    import pyarrow as pa  # pyright: ignore[reportMissingImports]
    import pyarrow.parquet as pq  # pyright: ignore[reportMissingImports]

    types = {"string": pa.string(), "int": pa.int64(), "float": pa.float64(), "bool": pa.bool_()}  # fmt: skip
    schema = pa.schema(
        [pa.field(name, types[t], metadata={"unit": unit or "", "description": desc}) for name, t, unit, desc in columns],  # fmt: skip
        metadata={"units": json.dumps({c[0]: c[2] for c in columns})},
    )
    table = pa.table(
        {c[0]: [r.get(c[0]) for r in rows] for c in columns}, schema=schema
    )
    sink = io.BytesIO()
    pq.write_table(table, sink)
    return sink.getvalue()


def parquet_available() -> bool:
    import importlib

    try:
        importlib.import_module("pyarrow.parquet")
    except ImportError:
        return False
    return True


# -- the job -----------------------------------------------------------------


def run_export(store: Path, snapshot: Snapshot, job_id: str, options: dict[str, Any], scratch: Path, report: Callable[[str], None]) -> dict[str, Any]:  # fmt: skip
    """Write the export's archive and publish it under ``exports/<job_id>``."""
    from edumatcher.audit.service.session import GenerationView

    fmt = str(options["format"])
    if fmt == PARQUET and not parquet_available():
        raise JobUnavailable(PARQUET_UNAVAILABLE, "pyarrow is not installed: install the `audit` extra, or export NDJSON and CSV")  # fmt: skip
    snapshot.check_sources(set())
    current = generations.current(snapshot.directory)
    wanted = options.get("generation") or current
    if wanted is None or not generations.exists(snapshot.directory, int(wanted)):
        raise JobUnavailable(GENERATION_EXPIRED, f"generation {wanted} of {snapshot.descriptor.snapshot_id} is no longer kept (current {current})")  # fmt: skip
    view = GenerationView(snapshot.descriptor, snapshot.directory, int(wanted))
    sid = snapshot.descriptor.snapshot_id
    archive = Archive()
    raw = json.loads(
        (snapshot.directory / "descriptor.json").read_text(encoding="utf-8")
    )
    descriptor, hits = redact_descriptor(raw, snapshot.descriptor.collection_id)
    archive.redactions.update(hits)
    report("collecting")
    if fmt == BUNDLE:
        archive.json("descriptor.json", descriptor)
        from edumatcher.audit.service.jobs import SCAN, JobStore

        scans = JobStore(store / "jobs.db").succeeded(SCAN, sid)
        _bundle(view, sid, options["items"], options.get("question"), archive, scans)
    else:
        start = int(options["from_ns"]) if options.get("from_ns") else None
        end = int(options["to_ns"]) if options.get("to_ns") else None
        symbol = options.get("symbol")
        tables = _tables(view, symbol, start, end, archive)
        scales = view.aggregates()["scales"]
        archive.json(
            "descriptor.json",
            {
                "snapshot": descriptor,
                "generation": view.generation,
                "scope": {"symbol": symbol, "from_ns": start, "to_ns": end},
                "tables": {
                    name: {
                        "file": f"{name}.{fmt}",
                        "rows": len(tables[name]),
                        "columns": [{"name": n, "type": t, "unit": u, "description": d} for n, t, u, d in cols],  # fmt: skip
                    }
                    for name, cols in TABLES.items()
                },
                "tick_scales": {s: d for s, d in sorted(scales.items()) if symbol is None or s == symbol},  # fmt: skip
                "metrics": metrics.definitions(*metrics.METRICS),
                "metrics_version": metrics.VERSION,
                "fill_policy": metrics.FILL_POLICY,
            },
        )
        report("writing")
        for name, cols in TABLES.items():
            if fmt == CSV:
                archive.add(f"{name}.csv", _csv(tables[name], cols))
            else:
                archive.add(f"{name}.parquet", _parquet(tables[name], cols))
    report("archiving")
    built = scratch / ARCHIVE
    head = {
        "snapshot_id": sid,
        "generation": view.generation,
        "format": fmt,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
    }
    result = archive.write(built, head)
    final = store / EXPORTS / job_id
    final.mkdir(parents=True, exist_ok=True)
    shutil.move(str(built), final / ARCHIVE)
    return {**head, **result}


def archive_path(store: Path, job_id: str) -> Path:
    return store / EXPORTS / job_id / ARCHIVE


__all__ = [
    "ARCHIVE",
    "Archive",
    "BUNDLE",
    "CSV",
    "FORMATS",
    "ITEM_KINDS",
    "MAX_ITEMS",
    "PARQUET",
    "PARQUET_UNAVAILABLE",
    "REDACTED",
    "TABLES",
    "archive_path",
    "parquet_available",
    "redact_descriptor",
    "records",
    "redact_record",
    "run_export",
    "safe_cell",
]
