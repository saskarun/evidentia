import { ReactNode, useEffect, useRef, useState } from "react";

/* Chart palette: categorical hues in fixed order (validated for CVD separation), tokens switch with the theme. */
export const SERIES = ["var(--c1)", "var(--c2)", "var(--c3)", "var(--c4)"];
export interface Pt { t: number; v: number }
export interface Series { name: string; color: string; pts: Pt[] }

function useWidth() {
  const ref = useRef<HTMLDivElement>(null), [w, setW] = useState(600);
  useEffect(() => { const el = ref.current; if (!el) return; const ro = new ResizeObserver(() => setW(Math.max(200, el.clientWidth))); ro.observe(el); setW(Math.max(200, el.clientWidth)); return () => ro.disconnect(); }, []);
  return [ref, w] as const;
}
const nice = (max: number) => { if (max <= 0) return 1; const e = 10 ** Math.floor(Math.log10(max)), f = max / e; return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * e; };
export const fmtTime = (t: number, span: number) => { const d = new Date(t); return span > 36e5 * 20 ? d.toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }) : d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: span < 36e5 ? "2-digit" : undefined }); };

/** Grafana-style panel frame: title, optional unit/subtitle, legend, body. */
export function Panel({ title, sub, legend, children, wide, empty }: { title: string; sub?: string; legend?: { name: string; color: string }[]; children: ReactNode; wide?: boolean; empty?: boolean }) {
  return (
    <section className={"panel" + (wide ? " wide" : "")}>
      <header><h3>{title}</h3>{sub && <span>{sub}</span>}
        {legend && legend.length > 1 && <div className="plegend">{legend.map((l) => <span key={l.name}><i style={{ background: l.color }} />{l.name}</span>)}</div>}</header>
      {empty ? <div className="panel-empty">No data in this time range</div> : children}
    </section>
  );
}

/** Time series on a real time axis (optionally a sliding [from,to] window, so it keeps moving while live). Lines or stacked bars; one y-axis; hover crosshair + tooltip. */
export function TimeChart({ series, kind = "line", height = 200, yFmt = (v: number) => String(Math.round(v)), minMax = 0, threshold, thresholdLabel, step, domain, bucketMs, live }: { series: Series[]; kind?: "line" | "bar"; height?: number; yFmt?: (v: number) => string; threshold?: number; thresholdLabel?: string; step?: boolean; minMax?: number; domain?: [number, number]; bucketMs?: number; live?: boolean }) {
  const [ref, W] = useWidth(), [hovT, setHovT] = useState<number | null>(null);
  const L = 44, R = 12, T = 10, B = 22, w = W - L - R, h = height - T - B;
  const all = series.flatMap((s) => s.pts.map((p) => p.t)), has = all.length > 0;
  const t0 = domain?.[0] ?? (has ? Math.min(...all) : 0), t1 = Math.max(domain?.[1] ?? (has ? Math.max(...all) : 1), t0 + 1);
  const x = (t: number) => L + ((t - t0) / (t1 - t0)) * w, span = t1 - t0;
  const ts = [...new Set(all)].sort((a, b) => a - b);
  const vis = (s: Series) => s.pts.filter((p) => p.t >= t0 && p.t <= t1);
  const stackedMax = kind === "bar" ? Math.max(0, ...ts.map((t) => series.reduce((a, s) => a + (s.pts.find((p) => p.t === t)?.v ?? 0), 0))) : Math.max(0, ...series.flatMap((s) => vis(s).map((p) => p.v)));
  const ymax = nice(Math.max(stackedMax, minMax, threshold ? threshold * 1.05 : 0) * 1.08), y = (v: number) => T + h - (v / ymax) * h;
  const bw = Math.max(3, Math.min(30, ((bucketMs ?? span / Math.max(1, ts.length)) / span) * w * 0.7));
  const ticks = [0, 1, 2, 3, 4].map((k) => (ymax / 4) * k), xt = [0, 0.25, 0.5, 0.75, 1].map((f) => t0 + f * span);
  const move = (e: React.MouseEvent) => { const r = (e.currentTarget as SVGElement).getBoundingClientRect(), px = e.clientX - r.left - L; setHovT(t0 + Math.max(0, Math.min(1, px / w)) * span); };
  const nearest = (s: Series) => vis(s).reduce<Pt | null>((best, p) => (!best || Math.abs(p.t - hovT!) < Math.abs(best.t - hovT!) ? p : best), null);
  const path = (pts: Pt[]) => pts.map((p, i) => (i ? (step ? `H${x(p.t)}V${y(p.v)}` : `L${x(p.t)} ${y(p.v)}`) : `M${x(p.t)} ${y(p.v)}`)).join("");
  const hv = hovT == null ? [] : series.map((s) => ({ s, p: nearest(s) })).filter((r) => r.p);
  const hx = hv.length ? x(hv[0].p!.t) : null;
  return (
    <div ref={ref} className="chart" style={{ height }}>
      <svg width={W} height={height} onMouseMove={move} onMouseLeave={() => setHovT(null)} role="img" aria-label={series.map((s) => s.name).join(", ") + " over time"}>
        {ticks.map((v) => <g key={v}><line x1={L} x2={W - R} y1={y(v)} y2={y(v)} className="grid" /><text x={L - 8} y={y(v) + 4} textAnchor="end" className="axis">{yFmt(v)}</text></g>)}
        {xt.map((t, i) => <text key={i} x={x(t)} y={height - 5} textAnchor={i === 0 ? "start" : i === xt.length - 1 ? "end" : "middle"} className="axis">{live && i === xt.length - 1 ? "now" : fmtTime(t, span)}</text>)}
        {threshold != null && <g><line x1={L} x2={W - R} y1={y(threshold)} y2={y(threshold)} className="thresh" /><text x={W - R - 2} y={y(threshold) - 5} textAnchor="end" className="thresh-label">{thresholdLabel}</text></g>}
        {kind === "line" ? series.map((s) => { const pts = vis(s); return pts.length ? <g key={s.name}>
          {series.length === 1 && <path d={path(pts) + `L${x(pts[pts.length - 1].t)} ${y(0)}L${x(pts[0].t)} ${y(0)}Z`} fill={s.color} opacity={0.1} />}
          <path d={path(pts)} fill="none" stroke={s.color} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
          {pts.length < 30 && pts.map((p, i) => <circle key={i} cx={x(p.t)} cy={y(p.v)} r={2.5} fill={s.color} stroke="var(--surface2)" strokeWidth={2} />)}
        </g> : null; }) : ts.map((t) => { let acc = 0; return <g key={t}>{series.map((s) => { const v = s.pts.find((p) => p.t === t)?.v ?? 0, y0 = y(acc), y1 = y(acc + v); acc += v; return v > 0 ? <rect key={s.name} x={x(t) - bw / 2} width={bw} y={y1} height={Math.max(0, y0 - y1 - 1.5)} rx={3} fill={s.color} opacity={hv.length && Math.abs((hv[0].p!.t) - t) > 1 ? 0.55 : 1} /> : null; })}</g>; })}
        {hx != null && <line x1={hx} x2={hx} y1={T} y2={T + h} className="cross" />}
        {kind === "line" && hv.map(({ s, p }) => <circle key={s.name} cx={x(p!.t)} cy={y(p!.v)} r={4.5} fill={s.color} stroke="var(--surface2)" strokeWidth={2} />)}
        {live && <circle cx={W - R} cy={T + h} r={0} />}
      </svg>
      {!has && <div className="chart-empty">Waiting for data…</div>}
      {hx != null && <div className="tip" style={{ left: Math.min(W - 170, Math.max(4, hx + 12)), top: 6 }}>
        <b>{fmtTime(hv[0].p!.t, span)}</b>{hv.map(({ s, p }) => <div key={s.name}><i style={{ background: s.color }} />{s.name}<em>{yFmt(p!.v)}</em></div>)}</div>}
    </div>
  );
}

/** Horizontal bar list (one measure, many categories) with value labels. */
export function HBars({ rows, fmt = (v: number) => String(Math.round(v)), color = SERIES[0] }: { rows: { name: string; v: number; sub?: string }[]; fmt?: (v: number) => string; color?: string }) {
  const max = Math.max(1, ...rows.map((r) => r.v));
  return <div className="hbars">{rows.map((r) => (
    <div key={r.name} className="hb" title={r.sub}><span className="hb-name">{r.name}</span>
      <div className="hb-track"><div style={{ width: `${(r.v / max) * 100}%`, background: color }} /></div><span className="hb-val">{fmt(r.v)}</span></div>))}</div>;
}

/** Column histogram with hover titles. */
export function Histogram({ bins, color = SERIES[0], height = 160 }: { bins: { label: string; n: number }[]; color?: string; height?: number }) {
  const max = Math.max(1, ...bins.map((b) => b.n));
  return <div className="hist" style={{ height }}>{bins.map((b) => (
    <div key={b.label} className="hist-col" title={`${b.label}: ${b.n} queries`}><span className="hist-n">{b.n || ""}</span><div style={{ height: `${(b.n / max) * 100}%`, background: color }} /><span className="hist-l">{b.label}</span></div>))}</div>;
}

export function Spark({ pts, color }: { pts: number[]; color: string }) {
  const w = 72, h = 28, max = Math.max(1e-9, ...pts), min = Math.min(0, ...pts);
  if (pts.length < 2) return <svg width={w} height={h} />;
  const d = pts.map((v, i) => `${i ? "L" : "M"}${(i / (pts.length - 1)) * w} ${h - 3 - ((v - min) / (max - min || 1)) * (h - 6)}`).join("");
  return <svg width={w} height={h} aria-hidden><path d={d} fill="none" stroke={color} strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" /></svg>;
}

export function Stat({ label, value, unit, tone, spark, note }: { label: string; value: string; unit?: string; tone?: "good" | "bad" | "warn"; spark?: number[]; note?: string }) {
  return (
    <div className={"stat" + (tone ? " " + tone : "")}>
      <div className="stat-k">{label}</div>
      <div className="stat-v">{value}<small>{unit}</small></div>
      <div className="stat-foot">{note && <span>{note}</span>}{spark && <Spark pts={spark} color={tone === "bad" ? "var(--red)" : tone === "good" ? "var(--green)" : "var(--c1)"} />}</div>
    </div>
  );
}
