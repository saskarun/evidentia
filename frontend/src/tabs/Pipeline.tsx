import { useEffect, useMemo, useRef, useState } from "react";
import { Background, Handle, MarkerType, Position, ReactFlow, type Edge, type Node, type NodeProps } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { api } from "../api";
import { Screen, Segmented, Spinner, usePoll } from "../components/ui";
import { bus } from "../lib/bus";
import { layerDag } from "../lib/dagLayout";

type Status = { active?: boolean; done?: boolean; ms?: number };
function FlowNode({ data }: NodeProps) {
  const d = data as { label: string; st?: Status };
  return (
    <div className={"flow-node" + (d.st?.active ? " active" : d.st?.done ? " done" : "")}>
      <Handle type="target" position={Position.Left} style={{ opacity: 0 }} />
      {d.label}{d.st?.ms != null && <span className="ms">{Math.round(d.st.ms)} ms</span>}
      <Handle type="source" position={Position.Right} style={{ opacity: 0 }} />
    </div>
  );
}
const nodeTypes = { stage: FlowNode };
// Query-graph node ids are matched to emitted stage names by prefix (e.g. "synthesize_1" → synthesize).
const matchStage = (nodeId: string, stage: string) => nodeId === stage || nodeId.startsWith(stage) || stage.startsWith(nodeId);

export default function Pipeline() {
  const { data, err } = usePoll(() => api.dag(), 0);
  const [which, setWhich] = useState<"steps" | "query" | "ingestion" | "rca">("steps");
  const [status, setStatus] = useState<Record<string, Status>>({});
  const last = useRef<string | null>(null);

  useEffect(() => bus.on((e) => {
    if (e.type === "start") { setStatus({}); last.current = null; }
    else if (e.type === "stage") {
      setStatus((s) => { const n = { ...s }; if (last.current) n[last.current] = { ...n[last.current], active: false, done: true }; n[e.name] = { active: true, ms: e.ms }; last.current = e.name; return n; });
    } else if (e.type === "end" || e.type === "final") setStatus((s) => Object.fromEntries(Object.entries(s).map(([k, v]) => [k, { ...v, active: false, done: true }])));
  }), []);

  const { nodes, edges } = useMemo(() => {
    const g = which === "steps" ? null : data?.[which]; if (!g) return { nodes: [] as Node[], edges: [] as Edge[] };
    const pos = layerDag(g.nodes, g.edges), W = 156, H = 62;
    const perLayer = new Map<number, number>(); pos.forEach((p) => perLayer.set(p.layer, Math.max(perLayer.get(p.layer) ?? 0, p.row + 1)));
    const ns: Node[] = g.nodes.map((n: any) => {
      const p = pos.get(n.id)!, count = perLayer.get(p.layer)!, st = Object.entries(status).find(([k]) => which === "query" && matchStage(n.id, k))?.[1];
      return { id: n.id, type: "stage", position: { x: p.layer * W, y: (p.row - (count - 1) / 2) * H }, data: { label: n.id.replace(/^__(\w+)__$/, "$1").replace(/_/g, " "), st } };
    });
    const es: Edge[] = g.edges.map((e: any, i: number) => ({ id: `${i}`, source: e.source, target: e.target, animated: e.conditional, style: { strokeDasharray: e.conditional ? "5 4" : undefined, strokeWidth: 1.5 }, label: e.label || undefined, labelStyle: { fontSize: 10 }, type: "smoothstep", markerEnd: { type: MarkerType.ArrowClosed, width: 14, height: 14 } }));
    return { nodes: ns, edges: es };
  }, [data, which, status]);

  return (
    <Screen scroll={false} title="Pipeline" subtitle="LangGraph orchestration" header={<div><Segmented label="Graph" value={which} onChange={setWhich} options={[{ id: "steps", label: "6-step RAG" }, { id: "query", label: "Query graph" }, { id: "ingestion", label: "Ingestion graph" }, { id: "rca", label: "RCA graph" }]} /></div>}>
      <div className="flow">
        {which === "steps" ? <SixSteps /> : err ? <div className="center">{err}</div> : !data ? <Spinner /> :
          <ReactFlow key={which} nodes={nodes} edges={edges} nodeTypes={nodeTypes} fitView fitViewOptions={{ padding: 0.06 }} nodesDraggable={false} nodesConnectable={false} minZoom={0.3} proOptions={{ hideAttribution: true }}>
            <Background gap={22} />
          </ReactFlow>}
        {which !== "steps" && <div className="flow-note">{which === "query" ? "Runs left to right; dashed edges are conditional. Ask a question to watch it run live." : "Dashed edges are conditional."}</div>}
      </div>
    </Screen>
  );
}

/* The case study's Graph RAG pipeline (Steps 1-6) mapped to what this build actually runs. */
const STEPS = [
  { n: 1, name: "Data format", spec: "PDF / DOCX / FHIR JSON from Blob; extract {head, relation, tail, provenance} triples", impl: "Synthetic FHIR + policy docs loaded from disk; LLM triple extraction (temp 0.1) with validation", nodes: "load · extract · validate", ok: "done" },
  { n: 2, name: "Chunking", spec: "500-token semantic chunks, 50 overlap, section headers kept, chunk↔entity pointers", impl: "Entity-aware chunker, 500 / 50 (tunable in Ops), bidirectional chunk↔entity links", nodes: "chunk", ok: "done" },
  { n: 3, name: "Tokenization", spec: "tiktoken / bge sub-word + canonical entity normalisation (brand, generic, ICD-10)", impl: "tiktoken budgeting, bge tokenizer, terminology map resolves brands, generics and codes to one node", nodes: "extract · validate", ok: "done" },
  { n: 4, name: "Embedding", spec: "bge-base-en-v1.5 over entities, community summaries and parent chunks", impl: "BAAI/bge-base-en-v1.5 (ONNX, CPU) at all three granularities", nodes: "embed_index", ok: "done" },
  { n: 5, name: "Indexing", spec: "Property graph + HNSW vector index; 1–3 hop traversal", impl: "Kùzu property graph + Chroma HNSW; hybrid RRF entry points, 1–3 hop retrieval", nodes: "build_graph · embed_index", ok: "done" },
  { n: 6, name: "Vector & graph DB", spec: "Azure Blob + Cosmos DB partitioned by hospital_tenant_id", impl: "Local Kùzu + Chroma + disk snapshots, partitioned per hospital tenant (Azure intentionally out of scope)", nodes: "persist", ok: "local" },
];
function SixSteps() {
  return (
    <div className="steps-wrap">
      <div className="steps-intro"><b>Graph RAG build pipeline</b><span>The six steps from the case study, and what runs in each. “LangGraph nodes” are the real ingestion-graph nodes that implement the step; open the Ingestion graph tab to see them wired.</span></div>
      <div className="steps">{STEPS.map((s, i) => (
        <div className="step" key={s.n}>
          <div className="step-head"><span className="step-n">{s.n}</span><h4>{s.name}</h4></div>
          {s.ok === "local" ? <span className="pill orange">local substitute</span> : <span className="pill green">implemented</span>}
          <div className="step-k">Case study asks</div><p>{s.spec}</p>
          <div className="step-k">This build</div><p>{s.impl}</p>
          <div className="step-k">LangGraph nodes</div><code>{s.nodes}</code>
          {i < STEPS.length - 1 && <span className="step-arrow" aria-hidden>→</span>}
        </div>))}</div>
      <div className="steps-intro q"><b>Then, per question</b><span>Query graph: guard → cache lookup → entry points → retrieve (1–3 hops) → synthesize → verify (widen or re-synthesize if unsupported) → finalize → observe.</span></div>
    </div>
  );
}
