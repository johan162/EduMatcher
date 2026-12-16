"""Gateway msg id -> engine order.ack latency over a run: python3 acklat.py < (grep order.ack lines)"""
import sys,re
from collections import defaultdict
from datetime import datetime,UTC
A={c:i for i,c in enumerate("0123456789ABCDEFGHJKMNPQRSTVWXYZ")}
def u(s):
    n=0
    for ch in s[:10]: n=n*32+A[ch]
    return n
R=re.compile(r"msg=([0-9A-Z]{26}) cause=([0-9A-Z]{26})")
lat=[]; byhour=defaultdict(list); bymin=defaultdict(list)
for line in sys.stdin:
    m=R.search(line)
    if not m: continue
    c=u(m.group(2)); l=u(m.group(1))-c; lat.append(l)
    t=datetime.fromtimestamp(c/1000,UTC); bymin[(t.hour,t.minute)].append(l)
lat.sort(); n=len(lat)
q=lambda v,f: v[min(len(v)-1,int(f*len(v)))]
print(f"acks {n}: p50 {q(lat,.5)} ms p90 {q(lat,.9)} p99 {q(lat,.99)} p99.9 {q(lat,.999)} max {lat[-1]} ms; >=100 ms {sum(x>=100 for x in lat)/n:.2%}, >=1 s {sum(x>=1000 for x in lat)/n:.2%}")
# minute-of-hour profile (sim day = 1 wall hour)
prof=defaultdict(list)
for (h,mi),v in bymin.items(): prof[mi].extend(v)
print("minute-of-hour: acks, p50, p99, max, share >=1 s")
for mi in sorted(prof):
    v=sorted(prof[mi])
    if q(v,.99)>=200 or mi in (0,10,20): print(f"  :{mi:02d}  {len(v):7d} {q(v,.5):5d} {q(v,.99):6d} {v[-1]:6d} {sum(x>=1000 for x in v)/len(v):6.1%}")
