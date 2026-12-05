import { useEffect, useMemo, useState } from "react";
import { RefreshCw } from "lucide-react";
import { api, TENANT_LABELS } from "../api";
import { HBars, Histogram, Panel, Pt, SERIES, Series, Stat, TimeChart } from "../components/charts";
import { Screen, Segmented, Spinner, usePoll } from "../components/ui";

const RANGES = [{ id: "5m", label: "5 min", ms: 5 * 60e3 }, { id: "15m", label: "15 min", ms: 15 * 60e3 }, { id: "1h", label: "1 hour", ms: 36e5 }, { id: "6h", label: "6 hours", ms: 6 * 36e5 }, { id: "24h", label: "24 hours", ms: 24 * 36e5 }, { id: "all", label: "All", ms: Infinity }];
const stageName = (s: string) => s.replace(/_\d+$/, "").replace(/_\dhop$/, "").replace(/^retrieve.*/, "retrieve");
const pct = (xs: number[], p: number) => { if (!xs.length) return 0; const s = [...xs].sort((a, b) => a - b); return s[Math.min(s.length - 1, Math.floor((p / 100) * s.length))]; };
const sum = (xs: number[]) => xs.reduce((a, b) => a + b, 0);
const ms = (v: number) => (v >= 1000 ? (v / 1000).toFixed(v >= 10000 ? 0 : 1) + " s" : Math.round(v) + " ms");
const N_BUCKETS = 24;

export default function Telemetry({ tenant }: { tenant: string }) {
  const [range, setRange] = useState("15m"), [live, setLive] = useState(true), [now, setNow] = useState(Date.now());
  const every = live ? 2000 : 0;
  const q = usePoll(() => api.queries(2000), every, [tenant]);
  const inflight = usePoll(() => api.metricPoints("rag.sre.inflight", 600), every);
  const hops = usePoll(() => api.metricPoints("rag.sre.max_hops_cap", 600), every);
  const breaker = usePoll(() => api.metricPoints("rag.sre.breaker_state", 600), every);
  const p95sre = usePoll(() => api.metricPoints("rag.sre.p95_ms", 600), every);
  useEffect(() => { if (!live) return; const id = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(id); }, [live]);

  const d = useMemo(() => {
    const all: any[] = (q.data?.queries ?? []).filter((r: any) => r.tenant === tenant).reverse();
    const r = RANGES.find((x) => x.id === range)!, rows = all.filter((x) => x.ts * 1000 >= now - r.ms);
    const live = rows.filter((x) => !x.blocked), t0 = r.ms === Infinity ? (rows.length ? rows[0].ts * 1000 : now - 6e4) : now - r.ms, t1 = r.ms === Infinity ? Math.max(now, rows.length ? rows[rows.length - 1].ts * 1000 : now) : now, bw = Math.max(1000, (t1 - t0) / N_BUCKETS);
    const buckets = Array.from({ length: N_BUCKETS }, (_, i) => ({ t: t0 + i * bw + bw / 2, rows: [] as any[] }));
    rows.forEach((x) => buckets[Math.max(0, Math.min(N_BUCKETS - 1, Math.floor((x.ts * 1000 - t0) / bw)))].rows.push(x));
    const by = (f: (b: any[]) => number): Pt[] => buckets.map((b) => ({ t: b.t, v: b.rows.length ? f(b.rows) : 0 }));
    const byNE = (f: (b: any[]) => number): Pt[] => buckets.filter((b) => b.rows.length).map((b) => ({ t: b.t, v: f(b.rows) }));
    const lat = (b: any[]) => b.filter((x) => !x.blocked).map((x) => x.total_ms as number);
    const stages = new Map<string, number[]>();
    live.filter((x) => !x.cache_hit).forEach((x) => { const acc = new Map<string, number>(); Object.entries<number>(x.timings || {}).forEach(([k, v]) => acc.set(stageName(k), (acc.get(stageName(k)) ?? 0) + v)); acc.forEach((v, k) => (stages.get(k) ?? stages.set(k, []).get(k)!).push(v)); });
    const edges = [0, 10, 50, 100, 250, 500, 1000, 2500, 5000, Infinity], names = ["<10", "10–50", "50–100", "100–250", "250–500", "0.5–1 s", "1–2.5 s", "2.5–5 s", ">5 s"];
    const hist = names.map((label, i) => ({ label, n: live.filter((x) => x.total_ms >= edges[i] && x.total_ms < edges[i + 1]).length }));
    const hits = live.filter((x) => x.cache_hit).length, misses = live.length - hits;
    return {
      t0, t1, bw, n: rows.length, live, hist, hits, misses, blocked: rows.length - live.length,
      p50: pct(live.map((x) => x.total_ms), 50), p95: pct(live.map((x) => x.total_ms), 95), missP95: pct(live.filter((x) => !x.cache_hit).map((x) => x.total_ms), 95),
      baseline: sum(live.map((x) => x.tokens?.baseline_prompt ?? 0)), sent: sum(live.map((x) => x.tokens?.sent_prompt ?? 0)),
      errors: rows.filter((x) => x.error).length, avgHops: live.filter((x) => !x.cache_hit).length ? sum(live.filter((x) => !x.cache_hit).map((x) => x.hops ?? 0)) / live.filter((x) => !x.cache_hit).length : 0,
      lat50: byNE((b) => pct(lat(b), 50)), lat95: byNE((b) => pct(lat(b), 95)), count: by((b) => b.length), hitSeries: by((b) => b.filter((x) => x.cache_hit).length), missSeries: by((b) => b.filter((x) => !x.cache_hit && !x.blocked).length),
      tokBase: by((b) => sum(b.map((x) => x.tokens?.baseline_prompt ?? 0))), tokSent: by((b) => sum(b.map((x) => x.tokens?.sent_prompt ?? 0))),
      hitRatio: byNE((b) => (b.length ? (b.filter((x) => x.cache_hit).length / b.length) * 100 : 0)),
      stages: [...stages.entries()].map(([name, v]) => ({ name, v: sum(v) / v.length, sub: `${v.length} queries · P95 ${ms(pct(v, 95))}` })).sort((a, b) => b.v - a.v),
      recent: [...live].slice(-10).reverse(),
    };
  }, [q.data, range, tenant, now]);

  const series = (rows: any, name: string): Series["pts"] => ((rows.data?.points ?? []) as any[]).map((p) => ({ t: p.ts * 1000, v: p.value }));
  const sp = series(p95sre, "p95"), infl = series(inflight, "inflight"), cap = series(hops, "cap"), brk = series(breaker, "breaker");
  const save = d.baseline ? ((1 - d.sent / d.baseline) * 100) : 0, hitPct = d.live.length ? (d.hits / d.live.length) * 100 : 0;
  const empty = false, dom: [number, number] = [d.t0, d.t1], tc = { domain: dom, bucketMs: d.bw, live: live && range !== "all" };

  return (
    <Screen title="Telemetry" subtitle={`${TENANT_LABELS[tenant]} · OpenTelemetry metrics & spans`}
      header={<Segmented label="Time range" value={range} onChange={setRange} options={RANGES.map((r) => ({ id: r.id, label: r.label }))} />}
      actions={<>
        <button className={"live-tag" + (live ? " on" : "")} aria-pressed={live} onClick={() => setLive(!live)} title={live ? "Click to pause updates" : "Click to resume live updates"}><i />{live ? "Live · 2 s" : "Paused"}</button>
        <button className="btn ghost" onClick={() => { setNow(Date.now()); q.reload(); inflight.reload(); hops.reload(); breaker.reload(); }}><RefreshCw size={15} />Refresh</button></>}>
      {!q.data ? (q.err ? <div className="center">{q.err}</div> : <Spinner />) : (<>
        <div className="stat-row">
          <Stat label="Queries" value={String(d.n)} spark={d.count.map((p) => p.v)} note={d.blocked ? `${d.blocked} blocked` : "0 blocked"} />
          <Stat label="P95 latency" value={d.live.length ? ms(d.p95).split(" ")[0] : "—"} unit={d.live.length ? " " + ms(d.p95).split(" ")[1] : ""} tone={d.live.length ? (d.p95 < 2500 ? "good" : "bad") : undefined} spark={d.lat95.map((p) => p.v)} note="target < 2.5 s" />
          <Stat label="Median latency" value={d.live.length ? ms(d.p50).split(" ")[0] : "—"} unit={d.live.length ? " " + ms(d.p50).split(" ")[1] : ""} spark={d.lat50.map((p) => p.v)} note={d.misses ? `miss P95 ${ms(d.missP95)}` : undefined} />
          <Stat label="Cache hit ratio" value={d.live.length ? hitPct.toFixed(0) : "—"} unit="%" spark={d.hitRatio.map((p) => p.v)} note={`${d.hits} hit · ${d.misses} miss`} />
          <Stat label="Token reduction" value={d.baseline ? save.toFixed(0) : "—"} unit="%" tone={d.baseline ? (save >= 40 ? "good" : "bad") : undefined} spark={d.tokSent.map((p) => p.v)} note="target ≥ 40%" />
          <Stat label="Errors" value={String(d.errors)} tone={d.errors ? "bad" : "good"} note={d.errors ? "see Ops" : "none failed"} />
        </div>

        <div className="panels">
          <Panel title="Query latency" sub="P50 and P95 per interval" legend={[{ name: "P50", color: SERIES[0] }, { name: "P95", color: SERIES[1] }]} wide empty={empty}>
            <TimeChart {...tc} height={230} yFmt={ms} threshold={2500} thresholdLabel="SLO 2.5 s" series={[{ name: "P50", color: SERIES[0], pts: d.lat50 }, { name: "P95", color: SERIES[1], pts: d.lat95 }]} />
          </Panel>
          <Panel title="Throughput" sub="queries per interval" legend={[{ name: "Cache miss (full pipeline)", color: SERIES[0] }, { name: "Cache hit", color: SERIES[2] }]} empty={empty}>
            <TimeChart {...tc} kind="bar" minMax={4} series={[{ name: "Cache miss (full pipeline)", color: SERIES[0], pts: d.missSeries }, { name: "Cache hit", color: SERIES[2], pts: d.hitSeries }]} />
          </Panel>
          <Panel title="Where time goes" sub="avg ms per stage, cache misses" empty={!d.stages.length}>
            <HBars rows={d.stages} fmt={ms} />
          </Panel>
          <Panel title="Prompt tokens" sub="without vs with optimisation" legend={[{ name: "Baseline (unpruned)", color: SERIES[1] }, { name: "Sent to LLM", color: SERIES[0] }]} empty={empty}>
            <TimeChart {...tc} series={[{ name: "Baseline (unpruned)", color: SERIES[1], pts: d.tokBase }, { name: "Sent to LLM", color: SERIES[0], pts: d.tokSent }]} yFmt={(v) => (v >= 1000 ? (v / 1000).toFixed(v >= 10000 ? 0 : 1) + "k" : String(Math.round(v)))} />
          </Panel>
          <Panel title="Latency distribution" sub="number of queries by response time" empty={!d.live.length}>
            <Histogram bins={d.hist} />
          </Panel>
          <Panel title="SRE rolling P95" sub="what the SRE agent watches (60 s window)" wide={false}>
            <TimeChart {...tc} yFmt={ms} threshold={2500} thresholdLabel="threshold" series={[{ name: "P95", color: SERIES[1], pts: sp }]} />
          </Panel>
          <Panel title="In-flight requests" sub="SRE agent sample" >
            <TimeChart {...tc} series={[{ name: "In flight", color: SERIES[0], pts: infl }]} />
          </Panel>
          <Panel title="Hop cap & breaker" sub="1 = throttled, breaker 0 = closed" legend={[{ name: "max_hops cap", color: SERIES[0] }, { name: "Breaker (0 closed · 1 half · 2 open)", color: SERIES[3] }]} >
            <TimeChart {...tc} step series={[{ name: "max_hops cap", color: SERIES[0], pts: cap }, { name: "Breaker (0 closed · 1 half · 2 open)", color: SERIES[3], pts: brk }]} />
          </Panel>
        </div>

        <div className="section-header">Recent queries</div>
        <div className="group tbl">
          <div className="tr th"><span>Question</span><span>Latency</span><span>Path</span><span>Hops</span><span>Tokens sent</span></div>
          {d.recent.length ? d.recent.map((r: any) => (
            <div className="tr" key={r.trace_id}><span className="q" title={r.question}>{r.question}</span><span>{ms(r.total_ms)}</span>
              <span><b className={"pill " + (r.cache_hit ? "green" : "blue")}>{r.cache_hit ? "cache hit" : "full pipeline"}</b></span><span>{r.hops ?? 0}</span><span>{(r.tokens?.sent_prompt ?? 0).toLocaleString()}</span></div>
          )) : <div className="row"><div className="sub">No queries yet. Ask a question in the Ask tab.</div></div>}
        </div>
        <div className="section-footer">Source: spans and metrics exported by the browser and API OpenTelemetry SDKs and stored under data/telemetry. Updates every 2 s while Live is on. Open a single trace's waterfall from Ops → Recent traces.</div>
      </>)}
    </Screen>
  );
}
