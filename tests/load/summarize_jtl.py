"""Summarise a JMeter .jtl (CSV) per thread group and per time window; flags endurance drift.
Usage: python tests/load/summarize_jtl.py tests/load/results/jmeter.jtl [rss.csv]  -> results/jmeter_summary.json"""
import csv
import json
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

jtl = Path(sys.argv[1])
rows = list(csv.DictReader(jtl.open()))
p = lambda xs, q: sorted(xs)[min(len(xs) - 1, int(q * len(xs)))] if xs else None
groups = defaultdict(list)
for r in rows:
    groups[r["label"]].append(r)
out = {"tool": "jmeter", "file": jtl.name, "groups": {}}
for label, rs in groups.items():
    t0 = min(int(r["timeStamp"]) for r in rs)
    t1 = max(int(r["timeStamp"]) for r in rs)
    el = [int(r["elapsed"]) for r in rs]
    errs = sum(r["success"] != "true" for r in rs)
    third = (t1 - t0) / 3 or 1
    win = lambda a, b: [int(r["elapsed"]) for r in rs if a <= int(r["timeStamp"]) - t0 < b]
    first, last = win(0, third), win(2 * third, 3 * third + 1)
    out["groups"][label] = {"samples": len(rs), "duration_s": round((t1 - t0) / 1000), "throughput_rps": round(len(rs) / max((t1 - t0) / 1000, 1), 2), "error_rate": round(errs / len(rs), 5),
                            "avg_ms": round(st.mean(el), 1), "p50_ms": p(el, .5), "p95_ms": p(el, .95), "p99_ms": p(el, .99), "max_ms": max(el),
                            "first_third_p95_ms": p(first, .95), "last_third_p95_ms": p(last, .95),
                            "drift_pct": round(100 * (p(last, .95) - p(first, .95)) / max(1, p(first, .95)), 1) if first and last else None}
if len(sys.argv) > 2:
    rss = [float(l.split(",")[1]) for l in Path(sys.argv[2]).read_text().splitlines()[1:] if "," in l]
    if rss:
        out["api_rss_mb"] = {"start": rss[0], "end": rss[-1], "max": max(rss), "growth_pct": round(100 * (rss[-1] - rss[0]) / rss[0], 1)}
Path(jtl.parent / "jmeter_summary.json").write_text(json.dumps(out, indent=2))
print(json.dumps(out, indent=2))
