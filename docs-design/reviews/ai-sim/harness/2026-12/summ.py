"""Summarise rec/<name>/watch.jsonl like the original harness's summ.py, plus
the opening auction, news, CPU, memory and disk growth."""

import json, os, statistics as st, sys

HERE = os.path.dirname(os.path.abspath(__file__))


def summ(name):
    rows = [json.loads(l) for l in open(f"{HERE}/rec/{name}/watch.jsonl")]
    extra = json.load(open(f"{HERE}/rec/{name}/extra.json"))
    cont = [r for r in rows if r["phase"] == "CONTINUOUS"]
    c = cont[4:]
    if not c:
        return {"name": name, "error": "no steady rows"}

    def m(k):
        v = [r[k] for r in c if r.get(k) is not None]
        return round(st.mean(v), 3) if v else None

    s5 = [r["symbols_5min"] for r in c if r.get("symbols_5min")]
    disk = [r["disk_mb"] for r in c]
    return {
        "name": name,
        "steady_min": len(c),
        "rms_gap_pct": m("rms"),
        "median_gap_pct": m("median"),
        "far2": m("far2"),
        "far2_max": max(r["far2"] for r in c),
        "ret1m_pct": m("ret1m_rms"),
        "spread_med_pct": m("spread_med"),
        "trades_per_min": m("trades"),
        "symbols_per_min": m("symbols_traded"),
        "symbols_5min": s5,
        "news_total": sum(r["news"] for r in rows),
        "cpu_pct_of_core": m("cpu_total"),
        "rss_mb": m("rss_total"),
        "disk_mb_per_min": round((disk[-1] - disk[0]) / max(len(disk) - 1, 1), 1),
        "opening_auction_symbols_volume_trades": extra["opening_auction"],
        "disk_mb_end": extra["disk_mb"],
        "rms_range": [min(r["rms"] for r in c if r["rms"]), max(r["rms"] for r in c if r["rms"])],
    }


names = sys.argv[1:] or sorted(os.listdir(f"{HERE}/rec"))
for n in names:
    try:
        print(json.dumps(summ(n)))
    except (OSError, ValueError) as e:
        print(json.dumps({"name": n, "error": str(e)}))
