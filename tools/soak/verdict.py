"""The standard verdict of one soak, against the previous one.

    poetry run python tools/soak/verdict.py RUN_ROOT [--previous RUN_ROOT]
        [--traders N] [--no-audit]

RUN_ROOT is a directory run.sh wrote (status, <N>/, <N>-forensics/). Each
section prints this run's figures and, with --previous, the previous run's
beside them in brackets. What wp20's and wp21's analyses rebuilt by hand
(Midnight workplan §13, §15, §16 L6):

1. forensics: PASS/FAIL/INFO counts and every FAIL;
2. lags: feed lags, the order round trip, engine p99s (p50/p99/max);
3. restarts: H6's timeline per engine restart;
4. logons: AUTH_FAILED log lines, AUTH_REQUIRED refusals;
5. collar refusals as a share of the orders sent, by order type (reads the
   audit twice, about two minutes for a 7-hour run; --no-audit skips it);
6. the AI traders' stop summaries: orders sent by type, refusals by code;
7. WARNING templates new since the previous run;
8. lags as the analyses compare them: the p99 of the per-minute maxima, and
   the highest minute of each run hour (Release workplan §11.2, §14.2);
9. the opens: the engine's queue p99 around each switch to CONTINUOUS;
10. collar refusals static and dynamic, and the worst gateway-day;
11. pm-mm-bot against the bands, in audit order: its quotes outside the band
    in force, its trades outside the static band, and each closing backstop
    print that traded nothing against the next day's reference (X87, X89;
    one more audit pass, skipped with --no-audit);
12. the recorders' WAL: the frame gauge and, with --watch, the file sizes
    walwatch.sh sampled.

Sections 1-10 read counts only. Section 11 compares prices in ticks: the
bands' ``*_ticks`` and ``trade.executed.price_ticks`` from the audit
(``clearing.trade_events.price`` is ticks too, unlike stats' display prices).
"""

from __future__ import annotations

import argparse
import bisect
import csv
import json
import re
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Generator
from contextlib import closing, contextmanager
from pathlib import Path
from datetime import datetime, timezone
from typing import Any

from edumatcher.audit.rawlines import audit_files, iso_ns, lines, ulid_ns
from edumatcher.models.generated.order import PREFIX_ORDER_ACK, TOPIC_ORDER_NEW

#: Gauges of section 2, per process.
LAGS = (
    "stats.feed_lag_ms",
    "audit.feed_lag_ms",
    "clearing.feed_lag_ms",
    "swarm.feed_lag_ms",
    "gwy.order_ack_ms_p99",
    "gwy.order_ack_ms_max",
    "engine.queue_ms_p99",
    "engine.handle_us_p99",
)
_ORDER_ID = re.compile(r'"(?:id|order_id)": "([^"]+)"')
_ORDER_TYPE = re.compile(r'"order_type": "([A-Z_]+)"')
#: The refusals of a stop summary: ``rejected=N (CODE=n, <free text>=n, ...)``,
#: where an OCO's free text holds commas and brackets of its own.
_SUMMARY_REJECTS = re.compile(r"rejected=\d+ \((.*)\) live=")
_SUMMARY_PART = re.compile(r"(.*?)=(\d+)(?:, |$)")
_CODE = re.compile(r"[A-Z]+(?:_[A-Z]+)+|[A-Z]{4,}")
_SUMMARY_TYPES = re.compile(r"types=(\S+)")
#: Section 8's series: (gauge, process). The p99 of the per-minute maxima.
MINUTE_LAGS = (
    ("engine.handle_us_p99", "pm-engine"),
    ("engine.queue_ms_p99", "pm-engine"),
    ("audit.feed_lag_ms", "pm-audit"),
    ("stats.feed_lag_ms", "pm-stats"),
    ("clearing.feed_lag_ms", "pm-clearing"),
    ("gwy.order_ack_ms_p99", "pm-alf-gwy"),
)
#: ... and the highest minute of each run hour.
HOURLY = (
    ("proc.loop_lag_ms", "pm-clearing"),
    ("proc.loop_lag_ms", "pm-stats"),
    ("audit.feed_lag_ms", "pm-audit"),
    ("clearing.feed_lag_ms", "pm-clearing"),
    ("stats.feed_lag_ms", "pm-stats"),
)
#: An open's queue p99 is the highest minute from a minute before its switch
#: to CONTINUOUS to a minute after; an open this soon after an engine start
#: is the restart's, not a scheduled one.
OPEN_WINDOW_S = 60
RESTART_OPEN_S = 120
#: The market maker the soaks run.
MM_GATEWAY = "MM01"
#: Bytes of WAL per frame: a 4 KiB page and its 24-byte header.
WAL_FRAME_BYTES = 4096 + 24


class Run:
    def __init__(self, root: Path, traders: int, watch: Path | None = None) -> None:
        self.root = root
        self.data = root / str(traders)
        self.findings = root / f"{traders}-forensics" / "findings.json"
        self.watch = watch

    @contextmanager
    def db(self, name: str) -> Generator[sqlite3.Connection | None]:
        path = self.data / name
        if not path.exists():
            yield None
            return
        with closing(sqlite3.connect(f"file:{path}?immutable=1", uri=True)) as conn:
            yield conn

    def checks(self) -> list[dict[str, Any]]:
        if not self.findings.exists():
            return []
        checks: list[dict[str, Any]] = json.loads(self.findings.read_text())["checks"]
        return checks


def _pct(values: list[float], p: float) -> float:
    values = sorted(values)
    return values[min(len(values) - 1, int(p / 100 * len(values)))]


# --- sections: each returns {row label: value} -------------------------------


def forensics(run: Run) -> dict[str, Any]:
    checks = run.checks()
    out: dict[str, Any] = dict(Counter(c["status"] for c in checks))
    for c in checks:
        if c["status"] == "FAIL":
            out[f"FAIL {c['id']}"] = f"{c['violations']}  {str(c['note'])[:90]}"
    return out


def lags(run: Run) -> dict[str, Any]:
    out: dict[str, Any] = {}
    with run.db("metrics.db") as db:
        if db is None:
            return out
        for name in LAGS:
            by: dict[str, list[float]] = defaultdict(list)
            for source, value in db.execute(
                "SELECT source, value FROM v_samples_raw WHERE name = ?", (name,)
            ):
                by[source.split("@")[0]].append(value)
            # pm-monitor keeps a labelled series (one per swarm worker) only
            # per minute, in samples_1m (monitor/store.py): its maxima (X78).
            for source, label, value in db.execute(
                "SELECT source, label, v_max FROM v_samples_1m "
                "WHERE name = ? AND label != ''",
                (name,),
            ):
                by[f"{source.split('@')[0]} {label} (minute maxima)"].append(value)
            for process, values in sorted(by.items()):
                out[f"{name} {process}"] = (
                    f"p50 {_pct(values, 50):.0f} p99 {_pct(values, 99):.0f} "
                    f"max {max(values):.0f}"
                )
    return out


def restarts(run: Run) -> dict[str, Any]:
    h6 = next((c for c in run.checks() if c["id"] == "H6"), None)
    if h6 is None:
        return {}
    out: dict[str, Any] = {"restarts": len(h6["samples"])}
    for row in h6["samples"]:
        keys = ("down_s", "recovery_s", "caught_up_s", "all_back_s", "first_trade_s")
        out[f"run {row['run']}"] = ", ".join(f"{k} {row[k]}" for k in keys)
        out[f"run {row['run']} figures"] = (
            f"restored {row['restored_orders']}, discarded {row['discarded_orders']}, "
            f"failed {row['failed_orders']}, missing {row['missing']}, "
            f"AUTH_REQUIRED {row['auth_required']}"
        )
    return out


def logons(run: Run) -> dict[str, Any]:
    out: dict[str, Any] = {}
    with run.db("log.db") as db:
        if db is not None:
            ((failed,),) = db.execute(
                "SELECT count(*) FROM log_events WHERE message LIKE '%AUTH_FAILED%'"
            )
            out["AUTH_FAILED log lines"] = failed
    with run.db("stats.db") as db:
        if db is not None:
            ((required,),) = db.execute(
                "SELECT count(*) FROM order_events WHERE reject_code = 'AUTH_REQUIRED'"
            )
            out["AUTH_REQUIRED refusals"] = required
    return out


def collars(run: Run) -> dict[str, Any]:
    """Two audit passes: the collar refusals' order ids from the acks, then
    every order.new counted by type, and those ids' types."""
    files = audit_files(run.data)
    if not files:
        return {}
    refused: set[str] = set()
    for ln in lines(files, (PREFIX_ORDER_ACK,)):
        if "COLLAR_BREACH" in ln.body and '"accepted": false' in ln.body:
            m = _ORDER_ID.search(ln.body)
            if m:
                refused.add(m.group(1))
    sent: Counter[str] = Counter()
    hit: Counter[str] = Counter()
    for ln in lines(files, (TOPIC_ORDER_NEW,)):
        if ln.topic != TOPIC_ORDER_NEW:
            continue
        t = _ORDER_TYPE.search(ln.body)
        kind = t.group(1) if t else "?"
        sent[kind] += 1
        m = _ORDER_ID.search(ln.body)
        if m and m.group(1) in refused:
            hit[kind] += 1
    return {
        f"collar {kind}": f"{hit[kind]} of {sent[kind]} ({100 * hit[kind] / sent[kind]:.2f} %)"
        for kind in sorted(sent)
        if hit[kind]
    }


def summaries(run: Run) -> dict[str, Any]:
    rejects: Counter[str] = Counter()
    types: Counter[str] = Counter()
    with run.db("log.db") as db:
        if db is None:
            return {}
        for (message,) in db.execute(
            "SELECT message FROM log_events WHERE process = 'pm-ai-swarm' "
            "AND message LIKE '[AI%] stopped preset=%'"
        ):
            m = _SUMMARY_REJECTS.search(message)
            for text, count in _SUMMARY_PART.findall(m.group(1) if m else ""):
                code = _CODE.search(text)
                if code is None:
                    rejects[text] += int(count)
                else:  # an OCO's refusal keeps saying it was one
                    oco = "OCO " if text.startswith("OCO:") else ""
                    rejects[oco + code.group(0)] += int(count)
            m = _SUMMARY_TYPES.search(message)
            for part in (m.group(1).split(",") if m else []):
                kind, _, count = part.rpartition(":")
                types[kind] += int(count)
    out: dict[str, Any] = {f"sent {k}": v for k, v in types.most_common()}
    out.update({f"refused {k}": v for k, v in rejects.most_common()})
    return out


def templates(run: Run) -> dict[tuple[str, str], tuple[int, str]]:
    """(process, template id) → (count, one message). The id is pm-log-srv's
    template hash, so the same warning matches across runs whatever its
    arguments; a message without one stands for itself."""
    with run.db("log.db") as db:
        if db is None:
            return {}
        return {
            (process, key): (count, message)
            for process, key, message, count in db.execute(
                "SELECT process, coalesce(tpl, message), min(message), count(*) "
                "FROM log_events WHERE level IN ('WARNING', 'ERROR', 'CRITICAL') "
                "GROUP BY 1, 2 ORDER BY 4 DESC"
            )
        }


def _minute(ts: str) -> float:
    """A UTC minute as metrics.db writes it, "2026-12-22T03:51"."""
    return datetime.fromisoformat(ts[:16]).replace(tzinfo=timezone.utc).timestamp()


def _minute_maxima(db: sqlite3.Connection, name: str, process: str) -> list[tuple[float, float]]:  # fmt: skip
    """(minute start, highest value) of one gauge of one process, every host."""
    return [
        (_minute(ts), value)
        for ts, value in db.execute(
            "SELECT substr(ts, 1, 16), max(v_max) FROM v_samples_1m "
            "WHERE name = ? AND source LIKE ? GROUP BY 1 ORDER BY 1",
            (name, process + "@%"),
        )
    ]


def minute_lags(run: Run) -> dict[str, Any]:
    out: dict[str, Any] = {}
    with run.db("metrics.db") as db:
        if db is None:
            return out
        for name, process in MINUTE_LAGS:
            rows = _minute_maxima(db, name, process)
            if rows:
                values = [v for _, v in rows]
                out[f"{name} {process}"] = f"p99 {_pct(values, 99):.0f} max {max(values):.0f}"  # fmt: skip
        ((msgs,),) = db.execute(
            "SELECT coalesce(sum(delta), 0) FROM v_samples_1m WHERE name = 'engine.msgs_in'"
        )
        out["engine.msgs_in"] = f"{msgs / 1e6:.2f} M"
        for name, process in HOURLY:
            rows = _minute_maxima(db, name, process)
            if not rows:
                continue
            start = rows[0][0]
            hours: dict[int, float] = {}
            for t, v in rows:
                h = int((t - start) // 3600) + 1
                hours[h] = max(hours.get(h, 0.0), v)
            out[f"hourly {name} {process}"] = " ".join(
                f"h{h} {hours[h]:.0f}" for h in sorted(hours)
            )
    return out


def _engine_starts(run: Run) -> list[float]:
    """Wall seconds at which a restarted engine was back (H6)."""
    h6 = next((c for c in run.checks() if c["id"] == "H6"), None)
    return [
        iso_ns(row["stopped_at"]) / 1e9 + float(row["down_s"])
        for row in (h6["samples"] if h6 else [])
    ]


def opens(run: Run) -> dict[str, Any]:
    out: dict[str, Any] = {}
    with run.db("clearing.db") as cl, run.db("metrics.db") as db:
        if cl is None or db is None:
            return out
        switches = [
            ts_ns / 1e9
            for ts_ns, payload in cl.execute(
                "SELECT ts_ns, payload_json FROM session_events "
                "WHERE event_type = 'PHASE' ORDER BY ts_ns, id"
            )
            if json.loads(payload).get("state") == "CONTINUOUS"
        ]
        rows = _minute_maxima(db, "engine.queue_ms_p99", "pm-engine")
        starts = _engine_starts(run)
        scheduled: list[float] = []
        for t in switches:
            window = [v for m, v in rows if t - OPEN_WINDOW_S <= m < t + OPEN_WINDOW_S]
            if not window:
                continue
            label = datetime.fromtimestamp(t, timezone.utc).strftime("%H:%MZ")
            if any(0 <= t - s < RESTART_OPEN_S for s in starts):
                out[f"queue p99 at {label} (after the restart)"] = f"{max(window):.0f}"
            else:
                scheduled.append(max(window))
        if scheduled:
            out["queue p99 at the opens"] = " ".join(f"{v:.0f}" for v in scheduled)
            out["queue p99 at the opens, mean"] = (
                f"{sum(scheduled) / len(scheduled):.0f}"
            )
    return out


def collar_days(run: Run) -> dict[str, Any]:
    """Collar refusals from stats.db by kind (the reason's first word), and
    the worst gateway-day of each; a day starts at each PRE_OPEN."""
    out: dict[str, Any] = {}
    with run.db("clearing.db") as cl, run.db("stats.db") as st:
        if cl is None or st is None:
            return out
        days = [
            ts_ns
            for ts_ns, payload in cl.execute(
                "SELECT ts_ns, payload_json FROM session_events "
                "WHERE event_type = 'PHASE' ORDER BY ts_ns, id"
            )
            if json.loads(payload).get("state") == "PRE_OPEN"
        ]
        per: dict[str, Counter[tuple[str, int]]] = defaultdict(Counter)
        for msg_id, gw, reason in st.execute(
            "SELECT msg_id, gateway_id, reason FROM order_events "
            "WHERE reject_code = 'COLLAR_BREACH'"
        ):
            kind = str(reason or "").split(":", 1)[0] or "?"
            per[kind][(gw, bisect.bisect_right(days, ulid_ns(msg_id)))] += 1
        for kind in sorted({"STATIC_COLLAR_BREACH", "DYNAMIC_COLLAR_BREACH", *per}):
            c = per.get(kind, Counter())
            out[f"{kind} refusals"] = sum(c.values())
            if c:
                (gw, day), n = c.most_common(1)[0]
                out[f"{kind} worst gateway-day"] = f"{gw} day {day}: {n}"
    return out


def _band(b: dict[str, Any]) -> tuple[int, int, float]:
    return int(b["static_low_ticks"]), int(b["static_high_ticks"]), float(b["dynamic_band_pct"])  # fmt: skip


def market_maker(run: Run) -> dict[str, Any]:
    """One audit pass in publish order. A quote is outside when a leg lies
    outside the static band in force or the dynamic band around the
    symbol's last trade; a trade when its price lies outside the static
    band. A closing backstop print that traded nothing must be the next
    band's reference for its symbol (X87)."""
    files = audit_files(run.data)
    if not files:
        return {}
    band: dict[str, tuple[int, int, float]] = {}
    last: dict[str, int] = {}
    quotes = outside = trades = trades_out = no_band = 0
    examples: list[str] = []
    backstop: dict[str, int] = {}  # symbol -> clamped print awaiting its band
    printed: dict[str, int] = {}  # symbol -> print_price ticks of the resume
    checked: list[str] = []
    topics = ("risk.band.", "trade.executed", "quote.new", "circuit_breaker.resume.", "auction.result.")  # fmt: skip
    for ln in lines(files, topics):
        t = ln.topic
        if t == "quote.new":
            b = json.loads(ln.body)
            if b.get("gateway_id") != MM_GATEWAY:
                continue
            quotes += 1
            sym = b["symbol"]
            if sym not in band:
                no_band += 1
                continue
            lo, hi, pct = band[sym]
            if sym in last:
                lo, hi = max(lo, int(last[sym] * (1 - pct))), min(hi, int(last[sym] * (1 + pct)))  # fmt: skip
            bid, ask = b.get("bid_price_ticks"), b.get("ask_price_ticks")
            legs = [p for p in (bid, ask) if p is not None]
            if any(p < lo or p > hi for p in legs):
                outside += 1
                if len(examples) < 3:
                    examples.append(f"{ln.ts[11:23]} {sym} {bid}/{ask} band {lo}-{hi}")
        elif t == "trade.executed":
            b = json.loads(ln.body)
            sym, px = b["symbol"], b.get("price_ticks")
            if px is None:
                continue
            last[sym] = int(px)
            if MM_GATEWAY in (b.get("buy_gateway_id"), b.get("sell_gateway_id")):
                trades += 1
                if sym in band and not band[sym][0] <= px <= band[sym][1]:
                    trades_out += 1
        elif t.startswith("risk.band."):
            b = json.loads(ln.body)
            if b.get("kind") != "COLLAR":
                continue
            sym = b["symbol"]
            band[sym] = _band(b)
            if sym in backstop:
                want = backstop.pop(sym)
                got = int(b["reference_price_ticks"])
                checked.append(f"{sym} print {want} reference {got}" + ("" if got == want else " MISMATCH"))  # fmt: skip
        elif t.startswith("circuit_breaker.resume."):
            b = json.loads(ln.body)
            if (
                b.get("reason") == "CLOSING_BACKSTOP"
                and b.get("print_price") is not None
            ):
                td = int(b.get("tick_decimals", 2))
                printed[b["symbol"]] = round(float(b["print_price"]) * 10**td)
        elif t.startswith("auction.result."):
            b = json.loads(ln.body)
            sym = b["symbol"]
            if b.get("reason") == "BACKSTOP" and sym in printed:
                at = printed.pop(sym)
                if not b.get("eq_qty"):
                    backstop[sym] = at
    out: dict[str, Any] = {
        f"{MM_GATEWAY} quotes outside the band": f"{outside} of {quotes - no_band}",
        f"{MM_GATEWAY} quotes before any band in the audit": no_band,
        f"{MM_GATEWAY} trades outside the static band": f"{trades_out} of {trades}",
    }
    for i, e in enumerate(examples, 1):
        out[f"outside quote {i}"] = e
    out["backstop prints that traded nothing"] = len(checked) + len(backstop)
    for i, c in enumerate(checked, 1):
        out[f"backstop {i}"] = c
    for sym, want in backstop.items():
        out[f"backstop {sym}"] = f"print {want}, no band after it"
    return out


def wal(run: Run) -> dict[str, Any]:
    out: dict[str, Any] = {}
    with run.db("metrics.db") as db:
        if db is not None:
            for name in ("stats.wal_frames_max", "clearing.wal_frames_max"):
                ((top,),) = db.execute(
                    "SELECT max(value) FROM v_samples_raw WHERE name = ?", (name,)
                )
                if top is not None:
                    out[name] = (
                        f"{top:.0f} frames ({top * WAL_FRAME_BYTES / 1e6:.1f} MB)"
                    )
    for path in sorted(run.watch.glob("*-wal.csv")) if run.watch else []:
        with path.open() as f:
            rows = list(csv.DictReader(f))
        for col in (rows[0].keys() if rows else []):
            if col == "utc":
                continue
            sizes = [(int(r[col]), r["utc"]) for r in rows if r[col]]
            if sizes:
                size = max(n for n, _ in sizes)
                at = next(u for n, u in sizes if n == size)  # first reached
                out[f"{col} file max"] = f"{size / 1e6:.1f} MB, first at {at}"
    return out


SECTIONS = (
    ("1. Forensics", forensics),
    ("2. Lags (ms; engine.handle in us)", lags),
    ("3. Restarts (H6)", restarts),
    ("4. Logons", logons),
    ("5. Collar refusals by order type", collars),
    ("6. AI stop summaries", summaries),
)
#: Printed after section 7 (they came later; the numbers stay stable).
MORE_SECTIONS = (
    ("8. Lags: p99 of the per-minute maxima; highest minute per run hour", minute_lags),
    ("9. The opens (engine queue p99, ms)", opens),
    ("10. Collar refusals by kind", collar_days),
    ("11. pm-mm-bot and the bands (audit order)", market_maker),
    ("12. The recorders' WAL", wal),
)
AUDIT_SECTIONS = (collars, market_maker)


def _show(title: str, this: dict[str, Any], prev: dict[str, Any] | None) -> None:
    print(f"== {title}")
    if not this and not prev:
        print("   (nothing)")
    for key in list(this) + [k for k in (prev or {}) if k not in this]:
        line = f"   {key}: {this.get(key, '-')}"
        if prev is not None:
            line += f"   [{prev.get(key, '-')}]"
        print(line)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("root", type=Path)
    ap.add_argument("--previous", type=Path)
    ap.add_argument("--traders", type=int, default=300)
    ap.add_argument("--no-audit", action="store_true")
    ap.add_argument(
        "--watch",
        type=Path,
        help="this run's watcher directory (walwatch.sh's *-wal.csv)",
    )
    ap.add_argument("--previous-watch", type=Path)
    args = ap.parse_args(argv)
    run = Run(args.root, args.traders, args.watch)
    prev = (
        Run(args.previous, args.traders, args.previous_watch) if args.previous else None
    )
    print(f"verdict: {args.root}" + (f"   [previous: {args.previous}]" if prev else ""))
    for title, section in SECTIONS:
        if section in AUDIT_SECTIONS and args.no_audit:
            continue
        _show(title, section(run), section(prev) if prev else None)
    this_t = templates(run)
    print("== 7. WARNING templates new since the previous run")
    if prev is None:
        print("   (no previous run)")
    else:
        seen = templates(prev)
        new = {k: v for k, v in this_t.items() if k not in seen}
        for (process, _key), (count, message) in new.items():
            print(f"   {count:6}  {process}: {message[:100]}")
        if not new:
            print("   (none)")
    for title, section in MORE_SECTIONS:
        if section in AUDIT_SECTIONS and args.no_audit:
            continue
        _show(title, section(run), section(prev) if prev else None)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
