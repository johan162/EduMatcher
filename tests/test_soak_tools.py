"""tools/soak (WP-MN23): the verdict script on a small run directory, and the
orchestrator's argument handling (it needs podman for anything more)."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
import subprocess
from pathlib import Path
from types import ModuleType

import pytest

from edumatcher.log_srv.schema import initialize_schema
from tests.sim_forensics_world import build

TOOLS = Path(__file__).resolve().parent.parent / "tools" / "soak"


def _verdict() -> ModuleType:
    spec = importlib.util.spec_from_file_location("soak_verdict", TOOLS / "verdict.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SUMMARY = (
    "[AI001] stopped preset=noise-retail decisions=10 submitted=9 acked=9 "
    "cancels=1 fills=4 killed=0 raced=0 amends=0 combos=0 rejected=3 "
    "(COLLAR_BREACH=2, OCO: Leg 1: DYNAMIC_COLLAR_BREACH: price 5507 ticks is "
    "outside [5733, 6088] ticks (±3% from last trade 5911)=1) live=0 "
    "gross_pos=10 types=LIMIT/DAY:5,STOP_LIMIT/DAY:3,TRAILING_STOP/DAY:1"
)


def _log(path: Path, rows: list[tuple[str, str, str, str | None]]) -> None:
    conn = sqlite3.connect(path)
    initialize_schema(conn)
    conn.executemany(
        "INSERT INTO log_events (client_ts, server_ts, process, pid, host, "
        "session, level, logger, message, tpl) "
        "VALUES ('t', 't', ?, 1, 'h', 's', ?, 'x', ?, ?)",
        rows,
    )
    conn.commit()
    conn.close()


def _run(root: Path, extra_warning: bool) -> Path:
    data = build(root / "300")
    rows: list[tuple[str, str, str, str | None]] = [
        ("pm-ai-swarm", "INFO", SUMMARY, None),
        ("pm-ai-swarm", "WARNING", "ALF error: AUTH_FAILED Gateway already connected: AI055", "t1"),  # fmt: skip
    ]
    if extra_warning:
        rows.append(("pm-engine", "WARNING", "engine start (run 2): restored 5", "t2"))
    _log(data / "log.db", rows)
    ts = "2026-12-14T10:00:00.000+00:00"
    (data / "audit.log").write_text(
        f'[{ts}] [order.new] [seq=1 msg=M chain=C] {{"id": "O1", "order_type": "STOP_LIMIT"}}\n'  # fmt: skip
        f'[{ts}] [order.new] [seq=2 msg=M chain=C] {{"id": "O2", "order_type": "STOP_LIMIT"}}\n'  # fmt: skip
        f'[{ts}] [order.ack.AI001] [seq=1 msg=M chain=C] {{"order_id": "O1", "accepted": false, "reason": "DYNAMIC_COLLAR_BREACH: price 1 ticks"}}\n'  # fmt: skip
    )
    restart = {
        "run": 2, "stopped_at": "2026-06-15T08:59:50.000+00:00",
        "down_s": 6.0, "recovery_s": 0.4, "caught_up_s": 1.0,
        "all_back_s": 1.3, "first_trade_s": 1.0, "restored_orders": 8119,
        "discarded_orders": 0, "failed_orders": 0, "missing": [], "auth_required": 196,
    }  # fmt: skip
    findings = {
        "checks": [
            {"id": "A1", "status": "PASS", "violations": 0, "note": "", "samples": []},
            {"id": "C6", "status": "FAIL", "violations": 19, "note": "rejects", "samples": []},  # fmt: skip
            {"id": "H6", "status": "INFO", "violations": 0, "note": "", "samples": [restart]},  # fmt: skip
        ]
    }
    (root / "300-forensics").mkdir()
    (root / "300-forensics" / "findings.json").write_text(json.dumps(findings))
    return root


def test_the_verdict_prints_every_section(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    this = _run(tmp_path / "this", extra_warning=True)
    previous = _run(tmp_path / "previous", extra_warning=False)
    assert _verdict().main([str(this), "--previous", str(previous)]) == 0
    out = capsys.readouterr().out
    for n in range(1, 13):
        assert f"== {n}. " in out
    assert "FAIL C6: 19  rejects   [19  rejects]" in out
    assert "run 2: down_s 6.0, recovery_s 0.4, caught_up_s 1.0, all_back_s 1.3" in out
    assert "AUTH_FAILED log lines: 1   [1]" in out
    assert "collar STOP_LIMIT: 1 of 2 (50.00 %)" in out
    # TRAILING_STOP is not a STOP; an OCO's free text folds into its code.
    assert "sent STOP_LIMIT/DAY: 3" in out and "sent TRAILING_STOP/DAY: 1" in out
    assert "refused OCO DYNAMIC_COLLAR_BREACH: 1" in out
    assert "pm-engine: engine start (run 2): restored 5" in out.split("== 7.")[1]


def test_the_verdict_reads_a_labelled_lag_from_the_minute_table(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """X78 (wp22, WP-MN30): pm-monitor keeps a labelled series (one per
    swarm worker) only in samples_1m, never in samples_raw."""
    this = _run(tmp_path / "this", extra_warning=False)
    conn = sqlite3.connect(this / "300" / "metrics.db")
    conn.execute(
        "INSERT INTO series (id, source, name, label) "
        "VALUES (9, 'pm-ai-swarm@h', 'swarm.feed_lag_ms', 'w1-AI001-AI100')"
    )
    conn.executemany(
        "INSERT INTO samples_1m (series, ts, v_min, v_avg, v_max, v_last, n, delta) "
        "VALUES (9, ?, 0, 2, ?, 0, 30, NULL)",
        [(f"2026-12-14T10:0{i}:00Z", v) for i, v in enumerate((10, 11, 50))],
    )
    conn.commit()
    conn.close()
    assert _verdict().main([str(this), "--no-audit"]) == 0
    out = capsys.readouterr().out
    assert (
        "swarm.feed_lag_ms pm-ai-swarm w1-AI001-AI100 (minute maxima): "
        "p50 11 p99 50 max 50" in out
    )


def test_the_verdict_alone_and_without_the_audit(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    this = _run(tmp_path / "this", extra_warning=False)
    assert _verdict().main([str(this), "--no-audit"]) == 0
    out = capsys.readouterr().out
    assert "== 5." not in out and "(no previous run)" in out


def test_run_sh_parses_and_explains_itself() -> None:
    script = TOOLS / "run.sh"
    subprocess.run(["bash", "-n", str(script)], check=True)
    for tool in ("build-image.sh",):
        subprocess.run(["bash", "-n", str(TOOLS / tool)], check=True)
    help_ = subprocess.run([str(script), "--help"], capture_output=True, text=True)
    assert help_.returncode == 0 and "--kill" in help_.stdout
    assert "'long'" in help_.stdout and "set -Eeuo" not in help_.stdout
    bad = subprocess.run([str(script), "--root", "x"], capture_output=True, text=True)
    assert bad.returncode == 2  # no --image
    # A kill's fourth word is its mode: 'long' (held ~60 s) or nothing.
    mode = [str(script), "--root", "x", "--image", "y", "--kill", "2026-12-15 12:00 bin/pm-engine engine sometimes"]  # fmt: skip
    assert subprocess.run(mode, capture_output=True, text=True).returncode == 2


def _halt_line(ts: str, topic: str, payload: dict[str, str]) -> str:
    return f"[{ts}] [{topic}] [seq=1 eseq=1 msg=X] {json.dumps(payload)}\n"


def test_halts_reads_an_archived_zst_day_and_the_plain_parts(tmp_path: Path) -> None:
    """WP-SK01: a soak that crosses a trading-day boundary keeps the first day
    as ``audit-<date>.log.zst``; halts.py must count it with the later parts."""
    from compression import zstd

    audit = tmp_path / "audit"
    audit.mkdir()
    first = _halt_line("2026-12-17T22:56:00.000+00:00", "circuit_breaker.halt.AAL", {"halt_source": "CB", "level": "L1"})  # fmt: skip
    first += _halt_line("2026-12-17T22:56:08.000+00:00", "circuit_breaker.resume.AAL", {})  # fmt: skip
    with zstd.open(audit / "audit-2026-12-17.log.zst", "wt") as day:
        day.write(first)
    later = _halt_line("2026-12-18T00:10:00.000+00:00", "circuit_breaker.halt.MSFT", {"halt_source": "CB", "level": "L2"})  # fmt: skip
    (audit / "audit-2026-12-18.1.log").write_text(later)
    (audit / "manifest.jsonl").write_text("{}\n")
    out = subprocess.run(
        ["python3", str(TOOLS / "halts.py"), str(tmp_path)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "halts 2 " in out and "'L1': 1" in out and "'L2': 1" in out


def test_the_verdict_checks_the_market_maker_and_the_wal(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """WP-REL29, sections 11 and 12: in audit order, an MM01 quote outside
    the dynamic band around the last trade, an MM01 trade outside the static
    band, a backstop print that traded nothing and became the next band's
    reference, and one that did not; the WAL files from --watch."""
    this = _run(tmp_path / "this", extra_warning=False)
    ts = "2026-12-14T10:00:00.000+00:00"

    def line(topic: str, body: dict[str, object]) -> str:
        return f"[{ts}] [{topic}] [seq=1 msg=M chain=C] {json.dumps(body)}\n"

    def band(sym: str, ref: int) -> str:
        return line(f"risk.band.{sym}", {"symbol": sym, "kind": "COLLAR", "reference_price_ticks": ref, "static_low_ticks": ref * 8 // 10, "static_high_ticks": ref * 12 // 10, "dynamic_band_pct": 0.03})  # fmt: skip

    def trade(sym: str, px: int, buyer: str = "AI001") -> str:
        return line("trade.executed", {"symbol": sym, "price_ticks": px, "buy_gateway_id": buyer, "sell_gateway_id": "AI002"})  # fmt: skip

    def quote(bid: int, ask: int) -> str:
        return line("quote.new", {"gateway_id": "MM01", "symbol": "AAA", "bid_price_ticks": bid, "ask_price_ticks": ask})  # fmt: skip

    def backstop(sym: str, price: float, qty: int) -> str:
        return line(f"circuit_breaker.resume.{sym}", {"symbol": sym, "reason": "CLOSING_BACKSTOP", "print_price": price, "tick_decimals": 2}) + line(f"auction.result.{sym}", {"symbol": sym, "reason": "BACKSTOP", "eq_qty": qty})  # fmt: skip

    (this / "300" / "audit.log").write_text(
        band("AAA", 10000)
        + band("BBB", 10000)
        + quote(9990, 10010)  # inside the static band, no trade yet
        + trade("AAA", 10000)
        + quote(10400, 10420)  # outside 9700-10300
        + trade("AAA", 12500, buyer="MM01")  # outside 8000-12000
        + backstop("AAA", 101.5, 0)
        + band("AAA", 10150)
        + backstop("BBB", 99.0, 0)
        + band("BBB", 10000)
    )
    watch = tmp_path / "watch"
    watch.mkdir()
    (watch / "this-wal.csv").write_text(
        "utc,stats_wal,clearing_wal\nT1,,\nT2,1000000,5\nT3,3000000,5\nT4,3000000,7\n"
    )
    assert _verdict().main([str(this), "--watch", str(watch)]) == 0
    out = capsys.readouterr().out.split("== 11.")[1]
    assert "MM01 quotes outside the band: 1 of 2" in out
    assert "MM01 trades outside the static band: 1 of 1" in out
    assert "backstop prints that traded nothing: 2" in out
    assert "AAA print 10150 reference 10150" in out
    assert "BBB print 9900 reference 10000 MISMATCH" in out
    assert "stats_wal file max: 3.0 MB, first at T3" in out
