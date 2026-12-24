"""Summarise a soak run directory: python3 analyze.py <run_root> <N>."""
import csv, json, sqlite3, sys
from collections import defaultdict
from contextlib import closing
from pathlib import Path

root, n = Path(sys.argv[1]), sys.argv[2]
data = root / n

def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p / 100 * len(xs)))] if xs else None

def ro(path):
    return closing(sqlite3.connect(f"file:{path}?immutable=1", uri=True))

print(f"== {data}")
with ro(data / "metrics.db") as db:
    print("-- gauges (raw samples): n, p50, p99, max, samples>=90")
    for name in ("engine.busy_pct", "proc.cpu_pct", "stats.feed_lag_ms",
                 "audit.feed_lag_ms", "clearing.feed_lag_ms", "swarm.feed_lag_ms",
                 "gwy.order_ack_ms_p99", "gwy.order_ack_ms_max", "engine.queue_ms_p99",
                 "engine.handle_us_p99", "engine.gc_time_pct",
                 "stats.wal_frames_max", "clearing.wal_frames_max"):
        by = defaultdict(list)
        # swarm.feed_lag_ms is labelled per worker: all workers together.
        for src, v in db.execute(
                "SELECT source, value FROM v_samples_raw WHERE name=?", (name,)):
            by[src.split("@")[0]].append(v)
        for src, vs in sorted(by.items(), key=lambda kv: -max(kv[1])):
            if name == "proc.cpu_pct" and max(vs) < 40:
                continue
            print(f"  {name:22} {src:28} n={len(vs):5} p50={pct(vs,50):9.1f} "
                  f"p99={pct(vs,99):9.1f} max={max(vs):9.1f} >=90={sum(v>=90 for v in vs)}")
    print("-- counters: total (sum of 1m deltas)")
    for src, name, tot in db.execute(
            "SELECT source, name, SUM(delta) FROM v_samples_1m WHERE label='' AND name IN "
            "('stats.events_recorded','stats.records_dropped','stats.feed_gaps',"
            "'audit.records','audit.missed_messages','audit.sequence_discontinuities',"
            "'audit.write_errors','audit.decode_errors','engine.msgs_in') GROUP BY source, name"):
        print(f"  {name:32} {src.split('@')[0]:14} {tot}")
    rates = [v for (v,) in db.execute(
        "SELECT delta/60.0 FROM v_samples_1m WHERE name='engine.msgs_in' AND label=''")]
    print(f"  engine.msgs_in per s (1m buckets): p50={pct(rates,50):.0f} p99={pct(rates,99):.0f} max={max(rates):.0f}")
    print("-- monitor events (kind, severity): count")
    for r in db.execute("SELECT kind, severity, COUNT(*) FROM events GROUP BY 1,2 ORDER BY 3 DESC LIMIT 25"):
        print("  ", r)

with ro(data / "stats.db") as db:
    print("-- stats feed_gaps:", db.execute(
        "SELECT source, COUNT(*), SUM(missing_count) FROM feed_gaps GROUP BY source").fetchall())

with ro(data / "log.db") as db:
    print("-- log.db WARNING+ by process/template (top 40)")
    for r in db.execute(
            "SELECT level, process, COUNT(*), substr(MIN(message),1,110) FROM log_events "
            "WHERE level IN ('WARNING','ERROR','CRITICAL') GROUP BY level, process, tpl ORDER BY 3 DESC LIMIT 40"):
        print("  ", r)
    print("  totals by level:", db.execute(
        "SELECT level, COUNT(*) FROM log_events GROUP BY level").fetchall())

threads = root / f"{n}-threads.csv"
if threads.exists():
    print("-- per-thread CPU % over 10 s windows (CLK_TCK=100)")
    prev, series = {}, defaultdict(list)
    with threads.open() as fh:
        for r in csv.DictReader(fh):
            key = (r["hpid"], r["tid"])
            proc = r["args"].split("/bin/")[-1].split()[0] if "/bin/" in r["args"] else r["args"][:20]
            label = (proc, r["comm"])
            mono, ticks = float(r["mono"]), int(r["ticks"])
            if key in prev:
                pm, pt = prev[key]
                if mono > pm:
                    series[(label, key)].append((ticks - pt) / (mono - pm))
            prev[key] = (mono, ticks)
    agg = defaultdict(list)
    for (label, _), vs in series.items():
        agg[label].extend(vs)
    rows = sorted(agg.items(), key=lambda kv: -pct(kv[1], 99))
    for (proc, comm), vs in rows[:25]:
        mean = sum(vs) / len(vs)
        print(f"  {proc[:22]:22} {comm[:16]:16} mean={mean:6.1f} p50={pct(vs,50):6.1f} "
              f"p99={pct(vs,99):6.1f} max={max(vs):6.1f} >=90%={sum(v>=90 for v in vs)}/{len(vs)}")

fj = root / f"{n}-forensics" / "findings.json"
if fj.exists():
    checks = json.loads(fj.read_text())["checks"]
    counts = defaultdict(int)
    for c in checks:
        counts[c["status"]] += 1
    print("-- forensics:", dict(counts))
    for c in checks:
        if c["status"] not in ("pass", "PASS", "ok"):
            print("  ", c["status"], c["id"], c["title"][:70], "violations=", c["violations"], str(c["note"])[:100])
