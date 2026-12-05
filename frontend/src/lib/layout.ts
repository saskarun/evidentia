import { forceSimulation, forceLink, forceManyBody, forceCenter, forceX, forceY, forceZ } from "d3-force-3d";

export interface GNode { id: string; name: string; type: string; description?: string; centrality?: number; community?: string | null; x: number; y: number; z: number; [k: string]: any }
export interface GEdge { id: string; source: string; target: string; relation: string; weight?: number; docs?: string[] }

/** Runs a 3D force layout to convergence synchronously (graphs here are small) and returns positioned nodes. */
export function layout3d(nodes: Omit<GNode, "x" | "y" | "z">[], edges: GEdge[], ticks = 260): GNode[] {
  const ns: GNode[] = nodes.map((n, i) => {
    // deterministic spherical seed so layouts are stable across reloads
    const a = i * 2.399963, y = 1 - (i / Math.max(1, nodes.length - 1)) * 2, r = Math.sqrt(1 - y * y);
    return { ...(n as any), x: Math.cos(a) * r * 120, y: y * 120, z: Math.sin(a) * r * 120 } as GNode;
  });
  const ids = new Set(ns.map((n) => n.id));
  const links = edges.filter((e) => ids.has(e.source) && ids.has(e.target)).map((e) => ({ source: e.source, target: e.target }));
  const sim = forceSimulation(ns, 3).force("link", forceLink(links).id((d: any) => d.id).distance(55).strength(0.7))
    .force("charge", forceManyBody().strength(-95)).force("center", forceCenter(0, 0, 0))
    .force("gx", forceX(0).strength(0.05)).force("gy", forceY(0).strength(0.05)).force("gz", forceZ(0).strength(0.05)).stop();
  for (let i = 0; i < ticks; i++) sim.tick();
  return ns;
}

export function nodeRadius(n: { centrality?: number }): number { return 5 + Math.sqrt(Math.max(0, n.centrality ?? 0)) * 22; }
