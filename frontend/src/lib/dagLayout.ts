export interface DagNode { id: string; name: string }
export interface DagEdge { source: string; target: string; conditional: boolean; label?: string | null }

/** Layering for graphs that may contain cycles: DFS from the entry node marks back-edges (target is on the current
 *  DFS stack); longest-path layering then runs over the remaining acyclic edges. Back-edges are still drawn. */
export function layerDag(nodes: DagNode[], edges: DagEdge[]): Map<string, { layer: number; row: number }> {
  const start = nodes.find((n) => n.id === "__start__")?.id ?? nodes[0]?.id;
  if (!start) return new Map();
  const out = new Map<string, string[]>(); edges.forEach((e) => (out.get(e.source) ?? out.set(e.source, []).get(e.source)!).push(e.target));
  const state = new Map<string, 1 | 2>(), back = new Set<string>();
  const dfs = (u: string) => {
    state.set(u, 1);
    for (const v of out.get(u) ?? []) { if (state.get(v) === 1) back.add(`${u}>${v}`); else if (!state.has(v)) dfs(v); }
    state.set(u, 2);
  };
  dfs(start);
  nodes.forEach((n) => { if (!state.has(n.id)) dfs(n.id); });
  const fwd = edges.filter((e) => !back.has(`${e.source}>${e.target}`));
  const layer = new Map<string, number>(nodes.map((n) => [n.id, 0]));
  for (let pass = 0; pass < nodes.length; pass++) {
    let changed = false;
    for (const e of fwd) { const c = layer.get(e.source)! + 1; if (c > layer.get(e.target)!) { layer.set(e.target, c); changed = true; } }
    if (!changed) break;
  }
  const rows = new Map<number, number>(), res = new Map<string, { layer: number; row: number }>();
  for (const n of nodes) { const l = layer.get(n.id)!, r = rows.get(l) ?? 0; rows.set(l, r + 1); res.set(n.id, { layer: l, row: r }); }
  return res;
}
