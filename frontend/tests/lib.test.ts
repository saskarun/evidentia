import { describe, expect, it } from "vitest";
import { citationsToLinks, extractCitations, parseCiteHref } from "../src/lib/citations";
import { depthOrder, hitTest, project, rotate } from "../src/lib/project3d";
import { layout3d, nodeRadius } from "../src/lib/layout";
import { SseParser } from "../src/lib/sse";
import { layerDag } from "../src/lib/dagLayout";

describe("citations", () => {
  const md = "Tirzepatide is Tier 2 [Source: FORM-01 | e_abc123]. Also see [Source: PA-ENDO-01 | c_1, c_2].";
  it("converts markers to cite links, splitting multi-refs", () => {
    const out = citationsToLinks(md);
    expect(out).not.toContain("[Source:");
    expect(out.match(/\(cite:/g)).toHaveLength(3);
  });
  it("round-trips href", () => { expect(parseCiteHref("cite:FORM-01/e_abc123")).toEqual({ doc: "FORM-01", ref: "e_abc123" }); });
  it("rejects non-cite hrefs", () => { expect(parseCiteHref("https://x.org")).toBeNull(); });
  it("extracts all refs", () => { expect(extractCitations(md).map((c) => c.ref)).toEqual(["e_abc123", "c_1", "c_2"]); });
  it("numbers consecutive chips for the same document", () => {
    const out = citationsToLinks("x [Source: HA-F | e1] [Source: HA-F | c1] y [Source: HA-F | c2]");
    expect(out).toContain("[HA-F](cite:HA-F/e1) [HA-F ·2](cite:HA-F/c1)"); expect(out).toContain("y [HA-F](cite:HA-F/c2)");
  });
  it("leaves text without markers unchanged", () => { expect(citationsToLinks("plain *text*")).toBe("plain *text*"); });
});

describe("pseudo-3D projection", () => {
  it("yaw of 90° maps +x to depth", () => {
    const r = rotate({ x: 100, y: 0, z: 0 }, Math.PI / 2, 0);
    expect(r.x).toBeCloseTo(0, 5); expect(r.z).toBeCloseTo(-100, 5);
  });
  it("nearer points are scaled larger (perspective)", () => {
    const near = project({ x: 50, y: 0, z: -200 }, 0, 0, 1, 0, 0), far = project({ x: 50, y: 0, z: 200 }, 0, 0, 1, 0, 0);
    expect(near.scale).toBeGreaterThan(far.scale); expect(near.sx).toBeGreaterThan(far.sx);
  });
  it("flat mode ignores depth", () => {
    const a = project({ x: 10, y: 5, z: 300 }, 1, 1, 2, 100, 100, true), b = project({ x: 10, y: 5, z: -300 }, 1, 1, 2, 100, 100, true);
    expect(a).toEqual(b); expect(a.sx).toBe(120);
  });
  it("depth order is far to near and hit test prefers the nearest", () => {
    const ps = [project({ x: 0, y: 0, z: 100 }, 0, 0, 1, 0, 0), project({ x: 0, y: 0, z: -100 }, 0, 0, 1, 0, 0)];
    expect(depthOrder(ps)).toEqual([0, 1]);
    expect(hitTest(ps, [10, 10], 0, 0, 1)).toBe(1);
    expect(hitTest(ps, [10, 10], 300, 300, 1)).toBe(-1);
  });
});

describe("force layout", () => {
  const nodes = Array.from({ length: 12 }, (_, i) => ({ id: `n${i}`, name: `N${i}`, type: "Drug", centrality: i / 12 }));
  const edges = nodes.slice(1).map((n, i) => ({ id: `e${i}`, source: "n0", target: n.id, relation: "R" }));
  it("positions every node finitely in 3D and is deterministic", () => {
    const a = layout3d(nodes, edges, 80), b = layout3d(nodes, edges, 80);
    expect(a).toHaveLength(12);
    for (const n of a) expect([n.x, n.y, n.z].every(Number.isFinite)).toBe(true);
    expect(a.map((n) => n.x)).toEqual(b.map((n) => n.x));
    expect(new Set(a.map((n) => Math.round(n.z))).size).toBeGreaterThan(1);
  });
  it("radius grows with centrality", () => { expect(nodeRadius({ centrality: 0.5 })).toBeGreaterThan(nodeRadius({ centrality: 0 })); });
});

describe("SSE parser", () => {
  it("handles events split across chunks and CRLF", () => {
    const p = new SseParser();
    expect(p.push('event: token\ndata: {"type":"tok')).toEqual([]);
    const ev = p.push('en","text":"hi"}\r\n\r\nevent: final\ndata: {"type":"final"}\n\n');
    expect(ev.map((e) => e.event)).toEqual(["token", "final"]); expect(ev[0].data.text).toBe("hi");
  });
  it("ignores malformed json", () => { expect(new SseParser().push("event: x\ndata: {bad\n\n")).toEqual([]); });
});

describe("dag layering", () => {
  it("layers a cyclic graph without looping and keeps order", () => {
    const nodes = ["__start__", "a", "b", "c", "__end__"].map((id) => ({ id, name: id }));
    const edges = [["__start__", "a"], ["a", "b"], ["b", "c"], ["c", "a"], ["c", "__end__"]].map(([source, target]) => ({ source, target, conditional: false }));
    const l = layerDag(nodes, edges);
    expect(l.get("__start__")!.layer).toBe(0); expect(l.get("a")!.layer).toBe(1); expect(l.get("b")!.layer).toBe(2); expect(l.get("__end__")!.layer).toBe(4);
  });
});
