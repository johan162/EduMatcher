"""Halt / reopen figures from a soak's audit logs: python3 halts.py <data_dir>."""
import json, re, sys
from collections import Counter
from compression import zstd
from datetime import datetime
from pathlib import Path

LINE = re.compile(r"^\[([^\]]+)\] \[([a-z_.]+)\.([A-Za-z0-9_.-]+)\] \[[^\]]*\] (\{.*\})$")
WANT = ("circuit_breaker.halt", "circuit_breaker.resume", "auction.result", "session.transition")

# A part, plain (audit-<date>.<n>.log) or compressed (.log.zst), or an
# archived day (audit-<date>.log.zst). One file per part (the plain form when
# both exist); a day with an archive is read from the archive only.
NAME = re.compile(r"audit-(\d{4}-\d{2}-\d{2})\.(?:(\d+)\.log(\.zst)?|log\.zst)$")

def files(d):
    found = {}
    for p in (Path(d) / "audit").iterdir():
        if m := NAME.match(p.name):
            key = (m.group(1), int(m.group(2) or -1))
            if key not in found or not m.group(3):
                found[key] = p
    archived = {day for day, n in found if n == -1}
    return [found[k] for k in sorted(found) if k[1] == -1 or k[0] not in archived]

def opened(f):
    if f.suffix == ".zst":
        return zstd.open(f, "rt", errors="replace")
    return open(f, errors="replace")

events = []
for f in files(sys.argv[1]):
    with opened(f) as fh:
        for line in fh:
            if "circuit_breaker." not in line and "auction.result" not in line and "session.transition" not in line:
                continue
            m = LINE.match(line.rstrip("\n"))
            if not m or m.group(2) not in WANT:
                continue
            ts = datetime.fromisoformat(m.group(1)).timestamp()
            events.append((ts, m.group(2), m.group(3), json.loads(m.group(4))))

halts, open_halt, dur = Counter(), {}, {"L1": [], "L2": []}
conc = maxconc = 0
reopen = noncross = 0
transitions = Counter()
for ts, topic, sym, p in events:
    if topic == "circuit_breaker.halt" and p.get("halt_source") == "CB":
        halts[p.get("level")] += 1
        if sym not in open_halt:
            conc += 1; maxconc = max(maxconc, conc)
        open_halt[sym] = (ts, p.get("level"))
    elif topic == "circuit_breaker.resume" and sym in open_halt:
        t0, lvl = open_halt.pop(sym); conc -= 1
        if lvl in dur:
            dur[lvl].append(ts - t0)
    elif topic == "auction.result" and p.get("reason") == "REOPEN":
        reopen += 1
        noncross += (p.get("eq_qty") or 0) == 0
    elif topic == "session.transition":
        transitions[p.get("to_state") or p.get("state") or str(p)[:40]] += 1

def med(xs):
    xs = sorted(xs); return xs[len(xs) // 2] if xs else float("nan")
tot = sum(halts.values())
print(f"halts {tot} {dict(halts)}")
print(f"median wall L1 {med(dur['L1']):.1f}s  L2 {med(dur['L2']):.1f}s  longest L1 {max(dur['L1'], default=0):.1f}s")
print(f"max concurrent {maxconc}")
print(f"reopen auctions {reopen}, no cross {noncross} ({100*noncross/max(reopen,1):.1f} %)")
print(f"session transitions {dict(transitions)}")
