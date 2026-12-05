import { useEffect, useRef, useState } from "react";
import { ArrowUp, Eye, Pencil, ShieldCheck, Trash2, Sparkles, TriangleAlert, Zap, Square } from "lucide-react";
import { api, getTenant, streamChat, TENANT_LABELS } from "../api";
import { Markdown } from "../components/Markdown";
import { Row, Screen, Section, Sheet, Spinner, Switch } from "../components/ui";
import { Cite } from "../lib/citations";
import { bus } from "../lib/bus";
import { withSpan } from "../otel";

interface Msg { id: number; role: "user" | "assistant"; text: string; stages: string[]; result?: any; streaming?: boolean; error?: boolean }

const SUGGESTIONS = [
  "Which formulary tier is Mounjaro on, and what prior authorization applies?",
  "What is the dose-reduction rule for abemaciclib with strong CYP3A4 inhibitors?",
  "Explain how the minimum necessary standard governs PHI redaction policies.",
];
const STAGE_LABEL: Record<string, string> = { guard: "Guard", cache: "Cache", entry_points: "Entry points", retrieve: "Retrieve", synthesize: "Synthesize", verify: "Verify", widen: "Widen hops" };

export default function Chat({ tenant }: { tenant: string }) {
  const [msgs, setMsgs] = useState<Msg[]>([]), [draft, setDraft] = useState(""), [preview, setPreview] = useState(false), [busy, setBusy] = useState(false);
  const [useCache, setUseCache] = useState(true), [cite, setCite] = useState<Cite | null>(null);
  const bottom = useRef<HTMLDivElement>(null), ta = useRef<HTMLTextAreaElement>(null), idRef = useRef(1), abort = useRef<AbortController | null>(null);

  useEffect(() => { bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [msgs]);
  useEffect(() => { const el = ta.current; if (el) { el.style.height = "auto"; el.style.height = Math.min(el.scrollHeight, 160) + "px"; } }, [draft, preview]);

  // A different hospital is a different tenant: drop the conversation so answers never mix.
  const firstTenant = useRef(true);
  useEffect(() => { if (firstTenant.current) { firstTenant.current = false; return; } abort.current?.abort(); setMsgs([]); setCite(null); }, [tenant]);

  const patch = (id: number, f: (m: Msg) => Msg) => setMsgs((ms) => ms.map((m) => (m.id === id ? f(m) : m)));

  async function send(text: string) {
    text = text.trim();
    if (!text || busy) return;
    const uid = idRef.current++, aid = idRef.current++;
    setMsgs((m) => [...m, { id: uid, role: "user", text, stages: [] }, { id: aid, role: "assistant", text: "", stages: [], streaming: true }]);
    setDraft(""); setPreview(false); setBusy(true); abort.current = new AbortController();
    bus.emit({ type: "start" });
    try {
      await withSpan("chat.send", { "chat.tenant": getTenant(), "chat.message_chars": text.length, "chat.use_cache": useCache }, () =>
        streamChat(text, useCache, (e) => {
          bus.emit(e);
          if (e.type === "stage") patch(aid, (m) => ({ ...m, stages: [...m.stages, e.name] }));
          else if (e.type === "token") patch(aid, (m) => ({ ...m, text: m.text + e.text }));
          else if (e.type === "reset") patch(aid, (m) => ({ ...m, text: "" }));
          else if (e.type === "final") patch(aid, (m) => ({ ...m, text: e.result.answer, result: e.result, streaming: false }));
          else if (e.type === "error") patch(aid, (m) => ({ ...m, text: e.message, error: true, streaming: false }));
        }, abort.current!.signal));
    } catch (err: any) {
      if (err?.name !== "AbortError") patch(aid, (m) => ({ ...m, text: `Request failed: ${err.message}`, error: true, streaming: false }));
    } finally { patch(aid, (m) => ({ ...m, streaming: false })); setBusy(false); bus.emit({ type: "end" }); }
  }

  return (
    <Screen scroll={false} title="Ask" subtitle={TENANT_LABELS[tenant]}
      actions={<>
        <span className="hint"><Switch label="Use semantic cache" checked={useCache} onChange={setUseCache} />Semantic cache</span>
        <button className="btn ghost" aria-label="Clear conversation" onClick={() => { abort.current?.abort(); setMsgs([]); }} disabled={!msgs.length}><Trash2 size={15} />New chat</button>
      </>}>
      <div className="chat-body">
        <div className="scroll"><div className="column">
          {msgs.length === 0 ? (
            <div className="hero">
              <div className="hero-mark"><Sparkles size={22} /></div>
              <h2>Ask about policy, coverage or drug safety</h2>
              <p>Audit-ready, multi-hop answers from {TENANT_LABELS[tenant]}’s policies. Every claim carries a citation you can open.</p>
              <div className="suggest">{SUGGESTIONS.map((s) => <button key={s} onClick={() => send(s)}><span>{s}</span></button>)}</div>
              <div className="banner" role="note"><TriangleAlert size={14} style={{ flex: "none" }} /><span>Synthetic data · Not medical advice. Answers come only from cited policy and reference evidence.</span></div>
            </div>
          ) : (
            <div className="messages">
              {msgs.map((m) => (
                <div key={m.id} className={"msg " + m.role}>
                  {m.role === "assistant" && m.stages.length > 0 && m.streaming && (<div className="stages">{m.stages.map((s, i) => <span key={i} className="pill blue">{STAGE_LABEL[s] ?? s}</span>)}</div>)}
                  {m.role === "assistant" && m.streaming && !m.text && (<div className="bubble"><span className="typing"><i /><i /><i /></span></div>)}
                  {(m.text || m.role === "user") && <div className={"bubble" + (m.error ? " error" : "")}><Markdown text={m.text} onCite={setCite} /></div>}
                  {m.result && <Meta r={m.result} />}
                </div>
              ))}
              <div ref={bottom} />
            </div>
          )}
        </div></div>
        <div className="composer"><div className="column">
          <div className="composer-box">
            {preview ? <div className="preview"><Markdown text={draft || "*Nothing to preview*"} /></div> :
              <textarea ref={ta} rows={1} autoFocus value={draft} placeholder={`Ask ${TENANT_LABELS[tenant]}'s knowledge graph…`} aria-label="Message" onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(draft); } }} />}
            <div className="composer-row">
              <button className="btn ghost sm" aria-label={preview ? "Edit" : "Preview markdown"} aria-pressed={preview} onClick={() => setPreview(!preview)}>
                {preview ? <><Pencil size={14} /> Edit</> : <><Eye size={14} /> Preview</>}</button>
              <span className="keys"><kbd>Enter</kbd> send · <kbd>Shift</kbd>+<kbd>Enter</kbd> new line</span>
              {busy ? <button className="send stop" aria-label="Stop" onClick={() => abort.current?.abort()}><Square size={13} fill="currentColor" /></button>
                : <button className="send" aria-label="Send" disabled={!draft.trim()} onClick={() => send(draft)}><ArrowUp size={17} strokeWidth={2.6} /></button>}
            </div>
          </div>
        </div></div>
      </div>
      <CitationSheet cite={cite} onClose={() => setCite(null)} />
    </Screen>
  );
}

function Meta({ r }: { r: any }) {
  const t = r.tokens || {}, v = r.verification || {}, f = r.flags || {};
  const total = r.timings?.total ?? Object.values<number>(r.timings || {}).reduce((a, b) => a + b, 0);
  return (
    <div className="msg-meta">
      {f.blocked && <span className="pill red"><ShieldCheck size={12} />Blocked by guard</span>}
      {r.cache?.hit && <span className="pill green"><Zap size={12} />Cache hit</span>}
      {v.support_rate != null && <span className={"pill " + (v.support_rate >= 0.95 ? "green" : "orange")}><ShieldCheck size={12} />Verified {Math.round(v.support_rate * 100)}%</span>}
      {t.pruning_saved_pct != null && !r.cache?.hit && <span className="pill">−{Math.round(t.pruning_saved_pct)}% tokens</span>}
      {r.hops != null && !f.blocked && <span className="pill">{r.hops} hop{r.hops === 1 ? "" : "s"}</span>}
      {total > 0 && <span className="pill">{Math.round(total)} ms</span>}
    </div>
  );
}

function CitationSheet({ cite, onClose }: { cite: Cite | null; onClose: () => void }) {
  const [data, setData] = useState<any>(null), [err, setErr] = useState<string | null>(null), last = useRef<Cite | null>(null);
  if (cite) last.current = cite;
  useEffect(() => { setData(null); setErr(null); if (cite) api.citation(cite.ref).then(setData).catch((e) => setErr(e.message)); }, [cite]);
  const c = cite ?? last.current;
  return (
    <Sheet open={!!cite} onClose={onClose} title="Source">
      {err ? <div className="center">Reference not found in this hospital's graph.</div> : !data ? <Spinner /> : (
        <>
          <Section header="Document"><Row title={c?.doc} sub={`Reference ${c?.ref}`} /></Section>
          {data.kind === "edge" && (<>
            <Section header="Relationship"><Row title={<>{data.head.name} <span style={{ color: "var(--blue)" }}>→ {data.relation} →</span> {data.tail.name}</>} sub={`weight ${data.weight?.toFixed?.(2)} · support ${data.support}`} /></Section>
            {data.chunks?.map((ch: any) => <Section key={ch.chunk_id} header={`Evidence · ${ch.section ?? ch.chunk_id}`}><div className="row prose"><Markdown text={ch.text} /></div></Section>)}
          </>)}
          {data.kind === "chunk" && <Section header={data.section ?? "Passage"}><div className="row prose"><Markdown text={data.text} /></div></Section>}
          {data.kind === "node" && <Section header={data.type}><Row title={data.name} sub={data.description} /></Section>}
        </>
      )}
    </Sheet>
  );
}
