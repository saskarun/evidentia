import { useEffect, useMemo, useRef, useState } from "react";
import { Box, Pause, Play, Search, Square } from "lucide-react";
import { api, getTenant } from "../api";
import { Markdown } from "../components/Markdown";
import { Row, Screen, Section, Sheet, Spinner } from "../components/ui";
import { GEdge, GNode, layout3d, nodeRadius } from "../lib/layout";
import { depthOrder, hitTest, project, Proj } from "../lib/project3d";

export const TYPE_COLOR: Record<string, string> = {
  Drug: "#0a84ff", Condition: "#ff453a", Requirement: "#ff9f0a", Policy: "#bf5af2", Outcome: "#30d158",
  Tier: "#ffd60a", Rule: "#5e5ce6", Regulation: "#ff375f", Enzyme: "#40c8e0",
};
const color = (t: string) => TYPE_COLOR[t] ?? "#8e8e93";

export default function GraphTab({ tenant }: { tenant: string }) {
  const [raw, setRaw] = useState<{ nodes: any[]; edges: GEdge[]; communities: any[] } | null>(null), [err, setErr] = useState<string | null>(null);
  const [flat, setFlat] = useState(false), [auto, setAuto] = useState(true), [q, setQ] = useState(""), [hidden, setHidden] = useState<Set<string>>(new Set());
  const [sel, setSel] = useState<string | null>(null);
  const canvas = useRef<HTMLCanvasElement>(null), wrap = useRef<HTMLDivElement>(null);
  const view = useRef({ yaw: 0.6, pitch: -0.35, zoom: 1.5, w: 600, h: 400 });
  const stateRef = useRef<any>({});

  useEffect(() => { setRaw(null); setErr(null); setSel(null); api.graph().then(setRaw).catch((e) => setErr(e.message)); }, [tenant]);
  const nodes: GNode[] = useMemo(() => (raw ? layout3d(raw.nodes, raw.edges) : []), [raw]);
  const byId = useMemo(() => new Map(nodes.map((n) => [n.id, n])), [nodes]);
  const types = useMemo(() => [...new Set(nodes.map((n) => n.type))].sort(), [nodes]);
  const match = useMemo(() => { const s = q.trim().toLowerCase(); return s ? new Set(nodes.filter((n) => n.name.toLowerCase().includes(s)).map((n) => n.id)) : null; }, [q, nodes]);
  const neighbors = useMemo(() => { const m = new Map<string, Set<string>>(); raw?.edges.forEach((e) => { (m.get(e.source) ?? m.set(e.source, new Set()).get(e.source)!).add(e.target); (m.get(e.target) ?? m.set(e.target, new Set()).get(e.target)!).add(e.source); }); return m; }, [raw]);

  stateRef.current = { nodes, edges: raw?.edges ?? [], byId, flat, auto, hidden, match, sel, neighbors };

  useEffect(() => {
    const cv = canvas.current, wr = wrap.current; if (!cv || !wr || !nodes.length) return;
    const ctx = cv.getContext("2d")!; let raf = 0, last = performance.now(); const dpr = Math.min(2, window.devicePixelRatio || 1);
    const resize = () => { const r = wr.getBoundingClientRect(); view.current.w = r.width; view.current.h = r.height; cv.width = r.width * dpr; cv.height = r.height * dpr; };
    resize(); const ro = new ResizeObserver(resize); ro.observe(wr);
    const radii = nodes.map((n) => Math.hypot(n.x, n.y, n.z)).sort((a, b) => a - b), maxR = Math.max(1, radii[Math.floor(radii.length * 0.9)] ?? 1);
    view.current.zoom = Math.max(0.5, Math.min(view.current.w, view.current.h) / (2 * maxR * 1.1));
    const labelCut = [...nodes].map((n) => n.centrality ?? 0).sort((a, b) => b - a)[Math.min(nodes.length - 1, 7)] ?? 0;
    const css = getComputedStyle(document.documentElement);

    const frame = (now: number) => {
      const dt = Math.min(50, now - last); last = now; const S = stateRef.current, V = view.current;
      if (S.auto && !S.flat && !drag.current) V.yaw += dt * 0.00022;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, V.w, V.h);
      const label = css.getPropertyValue("--label").trim() || "#000", sep = css.getPropertyValue("--sep").trim() || "#8884";
      const projs: Proj[] = S.nodes.map((n: GNode) => project(n, V.yaw, V.pitch, V.zoom, V.w / 2, V.h / 2, S.flat));
      projCache.current = projs;
      const depths = projs.map((p) => p.depth), dmin = Math.min(...depths), dmax = Math.max(...depths), span = Math.max(1, dmax - dmin);
      const fog = (p: Proj) => (S.flat ? 1 : 1 - 0.55 * ((p.depth - dmin) / span));
      const idx = new Map<string, number>(S.nodes.map((n: GNode, i: number) => [n.id, i]));
      const focus: Set<string> | null = S.sel ? new Set([S.sel, ...(S.neighbors.get(S.sel) ?? [])]) : null;
      const visible = (n: GNode) => !S.hidden.has(n.type);

      // edges (sorted by mean depth, far first)
      const es = S.edges.map((e: GEdge) => ({ e, a: idx.get(e.source), b: idx.get(e.target) })).filter((x: any) => x.a !== undefined && x.b !== undefined && visible(S.nodes[x.a]) && visible(S.nodes[x.b]))
        .sort((x: any, y: any) => (projs[y.a].depth + projs[y.b].depth) - (projs[x.a].depth + projs[x.b].depth));
      for (const { e, a, b } of es) {
        const pa = projs[a], pb = projs[b], hl = focus && focus.has(e.source) && focus.has(e.target) && (e.source === S.sel || e.target === S.sel);
        ctx.globalAlpha = (focus ? (hl ? 0.9 : 0.06) : 0.45) * ((fog(pa) + fog(pb)) / 2);
        ctx.strokeStyle = hl ? color(S.nodes[a].type) : sep; ctx.lineWidth = hl ? 1.8 : 0.9;
        ctx.beginPath(); ctx.moveTo(pa.sx, pa.sy); ctx.lineTo(pb.sx, pb.sy); ctx.stroke();
      }
      // nodes far→near
      for (const i of depthOrder(projs)) {
        const n: GNode = S.nodes[i]; if (!visible(n)) continue; const p = projs[i];
        const dim = (focus && !focus.has(n.id)) || (S.match && !S.match.has(n.id));
        const r = nodeRadius(n) * p.scale * V.zoom * (S.flat ? 0.8 : 1) * 0.55 + 3;
        ctx.globalAlpha = (dim ? 0.12 : 1) * fog(p);
        ctx.fillStyle = color(n.type); ctx.beginPath(); ctx.arc(p.sx, p.sy, r, 0, 6.2832); ctx.fill();
        if (n.id === S.sel || (S.match && S.match.has(n.id))) { ctx.lineWidth = 2.5; ctx.strokeStyle = label; ctx.stroke(); }
        if (!dim && ((n.centrality ?? 0) >= labelCut || n.id === S.sel || (S.match && S.match.has(n.id)) || (focus && focus.has(n.id)))) {
          ctx.globalAlpha = Math.min(1, fog(p) + 0.2); ctx.fillStyle = label; ctx.font = `600 ${Math.max(10, Math.min(12, 10 * p.scale))}px -apple-system, system-ui, sans-serif`;
          ctx.textAlign = "center"; ctx.fillText(n.name.length > 22 ? n.name.slice(0, 21) + "…" : n.name, p.sx, p.sy + r + 12);
        }
      }
      ctx.globalAlpha = 1; raf = requestAnimationFrame(frame);
    };
    raf = requestAnimationFrame(frame);

    // --- pointer gestures: drag = rotate, two-finger pinch / wheel = zoom, tap = select
    const pts = new Map<number, { x: number; y: number }>(); let moved = 0, pinch = 0;
    const rel = (e: PointerEvent) => { const r = cv.getBoundingClientRect(); return { x: e.clientX - r.left, y: e.clientY - r.top }; };
    const down = (e: PointerEvent) => { cv.setPointerCapture(e.pointerId); pts.set(e.pointerId, rel(e)); drag.current = true; moved = 0; if (pts.size === 2) { const [a, b] = [...pts.values()]; pinch = Math.hypot(a.x - b.x, a.y - b.y); } };
    const move = (e: PointerEvent) => {
      if (!pts.has(e.pointerId)) return; const prev = pts.get(e.pointerId)!, cur = rel(e); pts.set(e.pointerId, cur); const V = view.current;
      if (pts.size === 2) { const [a, b] = [...pts.values()], d = Math.hypot(a.x - b.x, a.y - b.y); if (pinch) V.zoom = Math.max(0.4, Math.min(6, V.zoom * (d / pinch))); pinch = d; moved += 10; }
      else { const dx = cur.x - prev.x, dy = cur.y - prev.y; moved += Math.abs(dx) + Math.abs(dy); if (stateRef.current.flat) { /* flat: pan not needed */ } else { V.yaw += dx * 0.008; V.pitch = Math.max(-1.4, Math.min(1.4, V.pitch + dy * 0.008)); } }
    };
    const up = (e: PointerEvent) => {
      const was = pts.size; pts.delete(e.pointerId); if (pts.size === 0) { drag.current = false; pinch = 0; }
      if (was === 1 && moved < 6) {
        const { x, y } = rel(e), S = stateRef.current, ok = S.nodes.map((n: GNode) => !S.hidden.has(n.type));
        const i = hitTest(projCache.current.map((p, k) => (ok[k] ? p : { ...p, sx: -1e5 })), S.nodes.map(nodeRadius).map((r: number) => r * 0.55 + 3), x, y, view.current.zoom);
        setSel(i >= 0 ? S.nodes[i].id : null);
      }
    };
    const wheel = (e: WheelEvent) => { e.preventDefault(); view.current.zoom = Math.max(0.4, Math.min(6, view.current.zoom * Math.exp(-e.deltaY * 0.0012))); };
    cv.addEventListener("pointerdown", down); cv.addEventListener("pointermove", move); cv.addEventListener("pointerup", up); cv.addEventListener("pointercancel", up); cv.addEventListener("wheel", wheel, { passive: false });
    return () => { cancelAnimationFrame(raf); ro.disconnect(); cv.removeEventListener("pointerdown", down); cv.removeEventListener("pointermove", move); cv.removeEventListener("pointerup", up); cv.removeEventListener("pointercancel", up); cv.removeEventListener("wheel", wheel); };
  }, [nodes]); // eslint-disable-line
  const drag = useRef(false), projCache = useRef<Proj[]>([]);

  const selNode = sel ? byId.get(sel) : null;
  const rels = useMemo(() => (selNode && raw ? raw.edges.filter((e) => e.source === selNode.id || e.target === selNode.id) : []), [selNode, raw]);
  const toggle = (t: string) => setHidden((h) => { const n = new Set(h); n.has(t) ? n.delete(t) : n.add(t); return n; });

  return (
    <Screen scroll={false} title="Graph" subtitle="Knowledge graph"
      actions={<>
        <button className="icon-btn" aria-label={auto ? "Pause rotation" : "Auto-rotate"} aria-pressed={auto} onClick={() => setAuto(!auto)} disabled={flat}>{auto ? <Pause size={20} /> : <Play size={20} />}</button>
        <button className="icon-btn" aria-label={flat ? "Switch to 3D view" : "Switch to flat 2D view"} aria-pressed={flat} onClick={() => setFlat(!flat)}>{flat ? <Square size={20} /> : <Box size={20} />}</button>
      </>}
      header={<div><label className="search"><Search size={16} /><input placeholder="Search entities…" aria-label="Search entities" value={q} onChange={(e) => setQ(e.target.value)} /></label></div>}>
      <div className="canvas-wrap" ref={wrap}>
        <div className="legend" role="group" aria-label="Filter by type">{types.map((t) => <button key={t} aria-pressed={!hidden.has(t)} onClick={() => toggle(t)}><span className="dot" style={{ background: color(t) }} />{t}</button>)}</div>
        {err ? <div className="center">{err}</div> : !raw ? <Spinner /> : <canvas ref={canvas} aria-label="Knowledge graph, pseudo-3D view. Drag to rotate, scroll to zoom, click a node for details." role="img" />}
        {raw && <div className="canvas-hud"><span className="pill">{nodes.length} entities</span><span className="pill">{raw.edges.length} relations</span><span className="pill blue">{flat ? "2D" : "3D · drag to rotate, scroll to zoom"}</span></div>}
      </div>
      <Sheet open={!!selNode} onClose={() => setSel(null)} title={selNode?.type ?? ""}>
        {selNode && (<>
          <Section header="Entity"><Row icon={<span className="dot" style={{ background: color(selNode.type) }} />} title={selNode.name} sub={selNode.id} /></Section>
          {selNode.description && <Section header="Description"><div className="row prose"><Markdown text={selNode.description} /></div></Section>}
          <Section header={`Relations (${rels.length})`}>
            {rels.map((e) => { const out = e.source === selNode.id, o = byId.get(out ? e.target : e.source); return (
              <Row key={e.id} onClick={() => o && setSel(o.id)} title={<>{out ? "" : "← "}<b>{e.relation.replace(/_/g, " ").toLowerCase()}</b>{out ? " →" : ""} {o?.name}</>} sub={e.docs?.join(", ")} />); })}
          </Section>
        </>)}
      </Sheet>
    </Screen>
  );
}
