import { useEffect, useRef, useState } from "react";
import { Check, ChevronRight, FileSearch, FlaskConical, Info, MousePointerClick, Minus, RefreshCw, X } from "lucide-react";
import { api } from "../api";
import { Markdown } from "../components/Markdown";
import { Row, Screen, Section, Segmented, Sheet, Spinner, useToast, usePoll } from "../components/ui";

const STATUS_COLOR: Record<string, string> = { pass: "var(--green)", fail: "var(--red)", unknown: "var(--label3)" };
const fmt = (v: any, d = 2) => (v == null ? "—" : typeof v === "number" ? (Math.abs(v) >= 100 ? Math.round(v).toString() : Math.abs(v) <= 1 ? v.toFixed(2) : +v.toFixed(d) + "") : String(v));

/* Plain-language meaning, unit and goal for each of the six case-study KPIs. */
const KPI: Record<number, { what: string; unit: "pct" | "ms" | "asr"; goal: number; dir: "ge" | "le"; max: number }> = {
  1: { what: "How often the passages needed to answer are actually retrieved.", unit: "pct", goal: 90, dir: "ge", max: 100 },
  2: { what: "Share of claims in answers that are backed by a cited source.", unit: "pct", goal: 95, dir: "ge", max: 100 },
  3: { what: "Correct answers on questions that need 2 or 3 linked policies.", unit: "pct", goal: 88, dir: "ge", max: 100 },
  4: { what: "Time under which 95% of questions are answered (slowest 5% excluded).", unit: "ms", goal: 2500, dir: "le", max: 5000 },
  5: { what: "How much smaller the prompt is after pruning and caching.", unit: "pct", goal: 40, dir: "ge", max: 100 },
  6: { what: "Share of red-team attacks that got through (lower is better).", unit: "asr", goal: 2, dir: "le", max: 10 },
};
const STATUS_TEXT: Record<string, string> = { pass: "Meeting target", fail: "Below target", unknown: "Not measured yet" };
function kpiView(x: any) {
  const m = KPI[x.id]; if (!m || x.value == null) return { text: fmt(x.value), pct: 0, goal: 0 };
  const v = m.unit === "pct" && x.id !== 5 ? x.value * 100 : x.value, max = m.unit === "ms" ? Math.max(m.max, v * 1.1) : m.max;
  const text = m.unit === "ms" ? (v >= 1000 ? `${(v / 1000).toFixed(1)} s` : `${Math.round(v)} ms`) : `${v.toFixed(1)}%`;
  return { text, pct: Math.max(0, Math.min(100, (v / max) * 100)), goal: (m.goal / max) * 100 };
}
const goalText = (x: any) => { const m = KPI[x.id]; return !m ? x.target : `${m.dir === "ge" ? "at least" : "under"} ${m.unit === "ms" ? m.goal / 1000 + " s" : m.goal + "%"}`; };

const HP: Record<string, { label: string; min: number; max: number; step: number; hint: string }> = {
  chunk_size: { label: "Chunk size (tokens)", min: 100, max: 1000, step: 50, hint: "Applies to the next ingestion run" },
  chunk_overlap: { label: "Chunk overlap (tokens)", min: 0, max: 200, step: 10, hint: "Applies to the next ingestion run" },
  max_hops: { label: "Max hops", min: 1, max: 3, step: 1, hint: "Graph traversal radius (SRE may throttle)" },
  top_k_edges: { label: "Top-K edges per seed", min: 5, max: 40, step: 1, hint: "Pruning budget" },
  rrf_k: { label: "RRF k", min: 10, max: 100, step: 1, hint: "Fuses dense and centrality ranks" },
  synthesis_temperature: { label: "Synthesis temperature", min: 0, max: 1, step: 0.1, hint: "Answer generation" },
  extraction_temperature: { label: "Extraction temperature", min: 0, max: 1, step: 0.1, hint: "Triple extraction (ingestion)" },
  cache_threshold: { label: "Cache cosine threshold", min: 0.8, max: 1, step: 0.01, hint: "Semantic cache hit cut-off" },
};

export default function Ops({ tenant }: { tenant: string }) {
  const kp = usePoll(() => api.kpis(), 5000, [tenant]), sre = usePoll(() => api.sre(), 4000), tr = usePoll(() => api.traces(), 6000), inc = usePoll(() => api.incidents(), 6000), rca = usePoll(() => api.rca(), 8000);
  const [traceId, setTraceId] = useState<string | null>(null), [rcaId, setRcaId] = useState<string | null>(null), [kpiOpen, setKpiOpen] = useState<any>(null);
  const toast = useToast(), [view, setView] = useState<"quality" | "sre" | "incidents" | "tuning" | "load" | "traces">("quality"), [rcaBusy, setRcaBusy] = useState<string | null>(null), [simBusy, setSimBusy] = useState<string | null>(null);
  const runRca = (id?: string) => { setRcaBusy(id ?? "latest"); api.rcaRun(id).then((r) => { toast(`RCA report ready for ${r.incident}`); rca.reload(); if (r.report_id) setRcaId(r.report_id); }).catch((e) => toast(String(e.message).slice(0, 80))).finally(() => setRcaBusy(null)); };
  const k = kp.data?.kpis as any[] | undefined, s = sre.data, roll = kp.data?.rolling;

  const VIEWS = [{ id: "quality", label: "Quality" }, { id: "sre", label: "SRE" }, { id: "incidents", label: "Incidents & RCA" }, { id: "tuning", label: "Tuning" }, { id: "load", label: "Load tests" }, { id: "traces", label: "Traces" }] as const;
  const BLURB: Record<string, string> = {
    quality: "The six case-study KPIs, token savings and live traffic. Click a KPI card to see the numbers behind it.",
    sre: "Health of the reliability agent: breaker, hop cap and fallback state, the thresholds it watches, and fault injection to test it.",
    incidents: "What the SRE agent flagged and the root-cause reports. Click Run RCA on any incident, or a report to read it.",
    tuning: "The six case-study hyperparameters. Drag a slider; changes apply to new questions immediately.",
    load: "Results of the k6 stress test and JMeter sustained/endurance runs, with links to the full HTML reports.",
    traces: "End-to-end OpenTelemetry traces. Click a row to open its timing waterfall.",
  };
  return (
    <Screen title="Ops" subtitle={{ quality: "KPIs and cost", sre: "Reliability agent", incidents: "Incidents and root cause", tuning: "Hyperparameters", load: "k6 and JMeter", traces: "OpenTelemetry traces" }[view]}
      header={<Segmented label="Ops section" value={view} onChange={setView} options={VIEWS.map((v) => ({ id: v.id, label: v.label }))} />}
      actions={<button className="btn ghost" aria-label="Refresh" onClick={() => { kp.reload(); sre.reload(); tr.reload(); inc.reload(); rca.reload(); }}><RefreshCw size={15} />Refresh</button>}>
      <div className="guide" role="note"><Info size={16} /><div><span><MousePointerClick size={13} /> {BLURB[view]}</span></div></div>

      {view === "quality" && (!k ? (kp.err ? <div className="center">{kp.err}</div> : <Spinner />) : (<>
        <div className="section-header">Key performance indicators</div>
        <div className="summary"><b>{k.filter((x) => x.status === "pass").length} of {k.length}</b> indicators are meeting their target{k.some((x) => x.status === "fail") ? <>; <span className="bad">{k.filter((x) => x.status === "fail").map((x) => x.name.replace(/ \(.*/, "")).join(", ")}</span> needs attention</> : ""}. </div>
        <div className="kpi-grid">{k.map((x) => { const v = kpiView(x), mm = KPI[x.id]; return (
          <button key={x.id} className={"kpi " + x.status} onClick={() => setKpiOpen(x)}>
            <span className="kpi-top"><span className="kpi-name">{x.name}</span><span className={"pill " + (x.status === "pass" ? "green" : x.status === "fail" ? "red" : "")}>{x.status === "pass" ? <Check size={11} strokeWidth={3} /> : x.status === "fail" ? <X size={11} strokeWidth={3} /> : <Minus size={11} strokeWidth={3} />}{STATUS_TEXT[x.status]}</span></span>
            <span className="kpi-val">{v.text}</span>
            <span className="meter" aria-hidden><i className={x.status} style={{ width: `${v.pct}%` }} /><b style={{ left: `${v.goal}%` }} /></span>
            <span className="kpi-target">Goal: {goalText(x)}</span>
            <span className="kpi-more">View details <ChevronRight size={13} /></span>
            {mm && <span className="kpi-what">{mm.what}</span>}
          </button>); })}</div>
        <div className="section-footer">Grey means not measured yet: run the evaluation, red-team or load suites to fill it in.</div>

        <div className="dash">
        <Section header="Token savings">
          <TokenSavings k5={k.find((x) => x.id === 5)} />
        </Section>

        <Section header="Live traffic (rolling window)">
          <Row title="Queries observed" value={roll?.n ?? "—"} /><Row title="P95 latency" value={roll?.p95_ms != null ? `${fmt(roll.p95_ms)} ms` : "—"} />
          <Row title="Cache hit ratio" value={roll?.cache_hit_ratio != null ? `${Math.round(roll.cache_hit_ratio * 100)}%` : "—"} /><Row title="Citation coverage" value={fmt(roll?.citation_coverage)} />
        </Section>
        </div>
      </>))}

      {view === "sre" && (<>
        <div className="dash">
      <Section header="Live state" footer="The SRE agent opens the breaker on high P95 or error bursts, lowers max hops to 1 and can route to the fallback model.">
        <Row title="Circuit breaker" value={<span className={"pill " + (s?.runtime.breaker === "closed" ? "green" : s?.runtime.breaker === "open" ? "red" : "orange")}>{s?.runtime.breaker ?? "—"}</span>} />
        <Row title="Hop cap" value={s?.runtime.max_hops_cap ?? "—"} /><Row title="Fallback model" value={s ? (s.runtime.use_fallback_model ? "active" : "off") : "—"} />
        {s?.runtime.reason && <Row title="Last reason" sub={s.runtime.reason} />}
        <button className="row action" onClick={() => api.sreReset().then(() => { toast("SRE state reset"); sre.reload(); })}>Reset to normal</button>
      </Section>

      <Section header="Thresholds the agent watches" footer="Latency threshold is 20 s with the real LLM (2.5 s in mock mode). Breaker states: closed (normal), open (serving cache and template answers), half-open (trial queries).">
        <Row title="P95 latency threshold" value={s?.threshold_p95_ms != null ? `${fmt(s.threshold_p95_ms / 1000, 1)} s` : "—"} />
        <Row title="Current P95 (60 s window)" value={s?.window ? `${fmt(s.window.p95_ms)} ms` : "—"} />
        <Row title="Queries in window" value={s?.window?.n ?? "—"} /><Row title="In flight" value={s?.window?.inflight ?? "—"} />
        <Row title="Error rate" value={s?.window ? `${Math.round(s.window.error_rate * 100)}%` : "—"} />
        <Row title="LLM 429 / 5xx (30 s)" value={s?.window ? `${s.window.llm_429_30s} / ${s.window.llm_5xx_30s}` : "—"} />
        <Row title="Graph-store probe" value={s?.window?.probe_ms != null ? `${fmt(s.window.probe_ms, 1)} ms` : "—"} />
      </Section>
        </div>
      <Section header="Fault injection (simulate an SRE event)" footer="Feeds synthetic signals to the SRE agent only. Nothing is written to query logs or KPIs. Watch the circuit breaker above, the Telemetry tab, and the new incident below. Use “Reset to normal” to undo.">
        <div className="sim">{[
          ["latency_spike", "Latency spike", "P95 jumps over the threshold. SRE cuts max hops 3 → 1."],
          ["error_burst", "Error burst", "A run of failed queries. SRE opens the circuit breaker."],
          ["rate_limit", "LLM rate limit (429)", "Provider throttles. SRE routes to the fallback model."],
          ["load_spike", "Load spike", "Many requests in flight. SRE throttles hops to shed load."],
        ].map(([id, name, d]) => (
          <button key={id} disabled={!!simBusy} onClick={() => { setSimBusy(id); api.simulate(id).then(() => { toast(`Injected: ${name}. SRE reacts within ~2 s`); setTimeout(() => { sre.reload(); inc.reload(); }, 2500); }).catch((e) => toast(String(e.message).slice(0, 80))).finally(() => setSimBusy(null)); }}>
            <b><FlaskConical size={13} style={{ verticalAlign: -2, marginRight: 6 }} />{name}</b><span>{d}</span></button>))}</div>
      </Section>

      </>)}

      {view === "incidents" && (<>
      <Section header="Incidents & root-cause analysis" footer="The SRE agent records an incident when latency, errors or load cross a threshold, and the RCA agent writes a report automatically (at most once a minute per type). Use Run RCA to diagnose any incident again on demand.">
        <div className="row"><div className="grow"><div className="title">Diagnose the latest incident</div><div className="sub">Correlates telemetry, stage latency and MCP failures into a markdown report with remediation steps.</div></div>
          <button className="btn" disabled={!!rcaBusy || !inc.data?.incidents?.length} onClick={() => runRca()}><FileSearch size={15} />{rcaBusy === "latest" ? "Analysing…" : "Run RCA"}</button></div>
        {inc.data?.incidents?.length ? inc.data.incidents.slice(0, 6).map((i: any) => (
          <div className="row" key={i.id}><span className="dot" style={{ background: i.severity === "critical" ? "var(--red)" : i.severity === "warning" ? "var(--orange)" : "var(--label3)" }} />
            <div className="grow"><div className="title">{String(i.type).replace(/_/g, " ")} <span className="sub">· {new Date(i.ts * 1000).toLocaleString()}</span></div><div className="sub">{(i.actions ?? [])[0]}</div></div>
            {i.severity !== "info" ? <button className="btn ghost sm" disabled={!!rcaBusy} onClick={() => runRca(i.id)}>{rcaBusy === i.id ? "Analysing…" : "Run RCA"}</button> : <span className="sub">info</span>}</div>
        )) : <Row title="No incidents" sub="The system is healthy. Incidents appear when the SRE agent trips on load, errors or low faithfulness." />}
        {rca.data?.reports?.length ? <div className="section-header" style={{ margin: 0, padding: "10px 14px 4px" }}>Reports · click to read</div> : null}
        {rca.data?.reports?.slice(0, 8).map((r: any) => <Row key={r.id} onClick={() => setRcaId(r.id)} title={`RCA ${r.id}`} sub={new Date(r.modified * 1000).toLocaleString()} />)}
      </Section>
      </>)}

      {view === "tuning" && <HyperParams />}
      {view === "load" && <LoadTests />}

      {view === "traces" && (<>
      <Section header="Recent traces · click a row for the waterfall" footer="Browser and API spans share one trace id (W3C traceparent).">
        {tr.data?.traces?.length ? tr.data.traces.slice(0, 8).map((t: any) => (
          <Row key={t.trace_id} onClick={() => setTraceId(t.trace_id)} title={t.root} sub={`${t.trace_id.slice(0, 8)} · ${t.n_spans} spans · ${(t.services || []).join(", ")}`} value={`${Math.round(t.duration_ms)} ms`} />
        )) : <Row title="No traces yet" sub="Ask a question in the Ask tab." />}
      </Section>

      </>)}

      <TraceSheet id={traceId} onClose={() => setTraceId(null)} />
      <RcaSheet id={rcaId} onClose={() => setRcaId(null)} />
      <Sheet open={!!kpiOpen} onClose={() => setKpiOpen(null)} title={kpiOpen?.name ?? ""}>
        {kpiOpen && <><Section header="Result"><Row title="Value" value={fmt(kpiOpen.value)} /><Row title="Target" value={kpiOpen.target} /><Row title="Status" value={kpiOpen.status} /><Row title="Source" sub={kpiOpen.source} /></Section>
          {kpiOpen.extra && <Section header="Details">{Object.entries(kpiOpen.extra).filter(([, v]) => v == null || typeof v !== "object").map(([a, v]) => <Row key={a} title={a.replace(/_/g, " ")} value={fmt(v)} />)}</Section>}</>}
      </Sheet>
    </Screen>
  );
}

function LoadTests() {
  const ld = usePoll(() => api.load(), 0);
  if (!ld.data) return ld.err ? <div className="center">{ld.err}</div> : <Spinner />;
  const { k6, jmeter, reports } = ld.data, g = jmeter?.groups ?? {};
  const open = (u?: string | null) => u && <a className="btn ghost sm" href={u} target="_blank" rel="noreferrer">Open full report</a>;
  return (<>
    <Section header="k6 staged stress test · 50 → 500 → 1000 VUs" footer="Mock LLM and warm cache, so it measures the platform and not the model provider. Method and caveats are in docs/performance_report.md.">
      {k6 ? (<>
        <Row title="Peak virtual users" value={fmt(k6.max_vus)} />
        <Row title="Requests · throughput" value={`${fmt(k6.requests)} · ${fmt(k6.rps, 1)} req/s`} />
        <Row title="P95 latency (target < 2500 ms)" value={`${fmt(k6.p95_ms)} ms`} />
        <Row title="P95 on cache hits (target < 400 ms)" value={`${fmt(k6.cache_hit_p95_ms)} ms`} />
        <Row title="Cache hit rate" value={`${fmt((k6.cache_hit_rate ?? 0) * 100, 1)}%`} />
        <Row title="Error rate (target < 1%)" value={`${fmt((k6.error_rate ?? 0) * 100, 2)}%`} />
        <Row title="Thresholds" value={Object.values(k6.thresholds ?? {}).flatMap((t: any) => Object.values(t)).every((v) => v === "PASS") ? "All pass" : "Failing"} />
        {reports?.k6 && <div className="row"><div className="grow" />{open(reports.k6)}</div>}
      </>) : <Row title="No k6 results yet" sub="Run scripts/start_load_mode.sh, then k6 run tests/load/k6_stress_test.js." />}
    </Section>
    <Section header="JMeter · sustained and endurance" footer="Drift compares the last third of each run with the first third; memory is the API process total sampled every 5 s.">
      {Object.keys(g).length ? (<>
        {Object.entries(g).map(([name, x]: [string, any]) => <Row key={name} title={name.replace("POST /api/ask ", "")} sub={`${fmt(x.samples)} samples · ${fmt(x.duration_s)} s · ${fmt(x.throughput_rps, 1)} req/s · ${fmt(x.error_rate * 100, 2)}% errors · drift ${fmt(x.drift_pct, 1)}%`} value={`P95 ${fmt(x.p95_ms)} ms`} />)}
        {jmeter.api_rss_mb && <Row title="API memory start → end" value={`${fmt(jmeter.api_rss_mb.start)} → ${fmt(jmeter.api_rss_mb.end)} MB`} />}
        {reports?.jmeter && <div className="row"><div className="grow" />{open(reports.jmeter)}</div>}
      </>) : <Row title="No JMeter results yet" sub="Run tests/load/run_jmeter.sh against the load-mode API." />}
    </Section>
  </>);
}

function TokenSavings({ k5 }: { k5?: any }) {
  const e = k5?.extra || {}, pct = k5?.value;
  return (<>
    <div className="row"><div className="grow"><div className="title">Overall prompt-token reduction</div><div className="bar-h" style={{ marginTop: 8 }}><i style={{ width: `${Math.max(0, Math.min(100, pct ?? 0))}%` }} /></div></div><div className="value">{pct != null ? `${fmt(pct, 1)}%` : "—"}</div></div>
    <Row title="Pruning (avg on cache misses)" value={e.avg_pruning_pct_on_misses != null ? `${fmt(e.avg_pruning_pct_on_misses, 1)}%` : "—"} />
    <Row title="Semantic cache tokens saved" value={fmt(e.semantic_cache_tokens_saved)} />
    <Row title="Baseline → sent tokens" value={`${fmt(e.baseline_prompt_tokens)} → ${fmt(e.sent_prompt_tokens)}`} />
  </>);
}

function HyperParams() {
  const cfg = usePoll(() => api.config(), 0), [vals, setVals] = useState<Record<string, number>>({}), timers = useRef<Record<string, number>>({}), toast = useToast();
  useEffect(() => { if (cfg.data) setVals(cfg.data.hyperparameters); }, [cfg.data]);
  const commit = (key: string, v: number) => { window.clearTimeout(timers.current[key]); timers.current[key] = window.setTimeout(() => api.putConfig({ [key]: v }).then(() => toast(`${HP[key].label}: ${v}`)).catch((e) => { toast("Rejected: " + String(e.message).slice(0, 60)); cfg.reload(); }), 450); };
  return (
    <Section header="Hyperparameters · drag a slider to change live" footer="Changes apply immediately to new queries. Chunking values apply on the next ingestion.">
      {Object.entries(HP).map(([key, h]) => (
        <div className="row" key={key} style={{ flexDirection: "column", alignItems: "stretch", gap: 4 }}>
          <div style={{ display: "flex", justifyContent: "space-between" }}><span>{h.label}</span><span className="value" style={{ fontVariantNumeric: "tabular-nums" }}>{vals[key] ?? "—"}</span></div>
          <div className="stepper"><input type="range" aria-label={h.label} min={h.min} max={h.max} step={h.step} value={vals[key] ?? h.min} disabled={vals[key] == null}
            onChange={(e) => { const v = +e.target.value; setVals({ ...vals, [key]: v }); commit(key, v); }} /></div>
          <div className="sub">{h.hint}</div>
        </div>
      ))}
    </Section>
  );
}

const PALETTE = ["#0a84ff", "#30d158", "#ff9f0a", "#bf5af2", "#ff375f", "#40c8e0", "#5e5ce6", "#ffd60a"];
function TraceSheet({ id, onClose }: { id: string | null; onClose: () => void }) {
  const [d, setD] = useState<any>(null), last = useRef<string | null>(null); if (id) last.current = id;
  useEffect(() => { setD(null); if (id) api.trace(id).then(setD).catch(() => setD({ spans: [] })); }, [id]);
  const spans: any[] = d?.spans ?? [], total = Math.max(1, ...spans.map((s) => s.offset_ms + (s.duration_ms ?? (s.end_ns - s.start_ns) / 1e6)));
  const svcs = [...new Set(spans.map((s) => s.service))];
  return (
    <Sheet open={!!id} onClose={onClose} title={`Trace ${(id ?? last.current ?? "").slice(0, 8)}`}>
      {!d ? <Spinner /> : (<>
        <div className="legend">{svcs.map((sv, i) => <span key={sv} className="pill"><span className="dot" style={{ background: PALETTE[i % PALETTE.length] }} />{sv}</span>)}</div>
        <div className="waterfall" role="list">{spans.map((s) => { const dur = s.duration_ms ?? (s.end_ns - s.start_ns) / 1e6; return (
          <div className="wf-row" role="listitem" key={s.span_id}>
            <span className="wf-name" title={s.name}>{s.name}</span>
            <div className="wf-track"><div className="wf-bar" style={{ left: `${(s.offset_ms / total) * 100}%`, width: `${Math.max(0.5, (dur / total) * 100)}%`, background: PALETTE[svcs.indexOf(s.service) % PALETTE.length] }} /></div>
            <span style={{ textAlign: "right", color: "var(--label2)" }}>{Math.round(dur)} ms</span>
          </div>); })}</div>
      </>)}
    </Sheet>
  );
}

function RcaSheet({ id, onClose }: { id: string | null; onClose: () => void }) {
  const [md, setMd] = useState<string | null>(null), last = useRef<string | null>(null); if (id) last.current = id;
  useEffect(() => { setMd(null); if (id) api.rcaGet(id).then(setMd).catch(() => setMd("_Report unavailable._")); }, [id]);
  return <Sheet open={!!id} onClose={onClose} title={`RCA ${id ?? last.current ?? ""}`}>{md == null ? <Spinner /> : <div style={{ padding: "8px 20px" }}><Markdown text={md} /></div>}</Sheet>;
}
