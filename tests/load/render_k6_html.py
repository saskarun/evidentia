"""Render tests/load/results/k6_summary.json into a self-contained HTML report (k6_report.html).
Usage: python tests/load/render_k6_html.py [summary.json] [out.html]"""
import html, json, sys
from pathlib import Path

R = Path(__file__).parent / "results"
src = Path(sys.argv[1]) if len(sys.argv) > 1 else R / "k6_summary.json"
out = Path(sys.argv[2]) if len(sys.argv) > 2 else R / "k6_report.html"
d = json.loads(src.read_text())
f = lambda v, u="": "n/a" if v is None else (f"{v:,.1f}{u}" if isinstance(v, float) else f"{v:,}{u}")
e = html.escape

cards = [("Peak VUs", f(d.get("max_vus"))), ("Requests", f(d.get("requests"))), ("Throughput", f(d.get("rps"), " req/s")),
         ("P50", f(d.get("p50_ms"), " ms")), ("P95", f(d.get("p95_ms"), " ms")), ("P99", f(d.get("p99_ms"), " ms")),
         ("Cache-hit P95", f(d.get("cache_hit_p95_ms"), " ms")), ("Cache-miss P95", f(d.get("cache_miss_p95_ms"), " ms")),
         ("Cache hit rate", f((d.get("cache_hit_rate") or 0) * 100, " %")), ("Error rate", f((d.get("error_rate") or 0) * 100, " %")),
         ("Breaker-degraded answers", f(d.get("degraded_answers") or 0))]
rows = "".join(f"<tr><td>{e(m)}</td><td>{e(t)}</td><td class='{'ok' if v == 'PASS' else 'bad'}'>{e(v)}</td></tr>"
               for m, ts in d.get("thresholds", {}).items() for t, v in ts.items())
cfg = {k: d.get(k) for k in ("run_at", "scale", "stage_seconds", "think_s", "unique_frac")}
page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>k6 stress test report</title><style>
:root{{--bg:#fff;--fg:#1b1f24;--mut:#667;--card:#f5f6f8;--ok:#127a3d;--bad:#b3261e}}
@media(prefers-color-scheme:dark){{:root{{--bg:#14161a;--fg:#e6e8eb;--mut:#9aa;--card:#1d2026;--ok:#4cc38a;--bad:#ff8a80}}}}
body{{font:15px system-ui,sans-serif;background:var(--bg);color:var(--fg);max-width:960px;margin:0 auto;padding:24px 16px}}
.g{{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:10px}}.c{{background:var(--card);border-radius:10px;padding:12px}}
.c b{{display:block;font-size:22px}}.c span{{color:var(--mut);font-size:13px}}table{{border-collapse:collapse;width:100%;margin:8px 0 20px}}
td,th{{text-align:left;padding:6px 10px;border-bottom:1px solid var(--card)}}.ok{{color:var(--ok);font-weight:600}}.bad{{color:var(--bad);font-weight:600}}
</style></head><body><h1>k6 stress test report</h1>
<p style="color:var(--mut)">Staged ramp 50 &rarr; 500 &rarr; 1000 VUs, mock LLM, warm cache. Source: <code>{e(src.name)}</code>.</p>
<div class="g">{''.join(f'<div class="c"><b>{e(v)}</b><span>{e(k)}</span></div>' for k, v in cards)}</div>
<h2>Thresholds</h2><table><tr><th>Metric</th><th>Rule</th><th>Result</th></tr>{rows}</table>
<h2>Run configuration</h2><table>{''.join(f'<tr><td>{e(k)}</td><td>{e(json.dumps(v))}</td></tr>' for k, v in cfg.items())}</table>
</body></html>"""
out.write_text(page)
print("wrote", out)
