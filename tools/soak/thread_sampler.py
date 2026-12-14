"""Per-thread CPU sampler for a running soak container.

Every INTERVAL seconds writes cumulative utime+stime ticks for every thread of
every container process (host PIDs from `podman top`) to a CSV.
"""
import csv, os, subprocess, sys, time
from datetime import datetime, timezone

container, out, interval = sys.argv[1], sys.argv[2], float(sys.argv[3])
refresh_every = 6

def procs():
    res = subprocess.run(["podman", "top", container, "hpid", "args"],
                         capture_output=True, text=True, check=True)
    found = {}
    for line in res.stdout.splitlines()[1:]:
        parts = line.split(None, 1)
        if len(parts) == 2 and parts[0].isdigit():
            found[int(parts[0])] = parts[1][:80]
    return found

with open(out, "a", newline="") as fh:
    w = csv.writer(fh)
    if fh.tell() == 0:
        w.writerow(["utc", "mono", "hpid", "args", "tid", "comm", "ticks"])
    table, n = {}, 0
    while True:
        if n % refresh_every == 0:
            try:
                table = procs()
            except subprocess.CalledProcessError:
                break
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
        mono = f"{time.monotonic():.2f}"
        for hpid, args in table.items():
            try:
                tids = os.listdir(f"/proc/{hpid}/task")
            except OSError:
                continue
            for tid in tids:
                try:
                    with open(f"/proc/{hpid}/task/{tid}/stat") as s:
                        raw = s.read()
                except OSError:
                    continue
                comm = raw[raw.index("(") + 1: raw.rindex(")")]
                f = raw[raw.rindex(")") + 2:].split()
                w.writerow([now, mono, hpid, args, tid, comm, int(f[11]) + int(f[12])])
        fh.flush()
        n += 1
        time.sleep(interval)
