import { SseParser } from "./lib/sse";

export const TENANT_LABELS: Record<string, string> = { hospital_a: "St. Meridian", hospital_b: "Lakeside" };
let tenant = localStorage.getItem("tenant") || "hospital_a";
export const getTenant = () => tenant;
export const setTenant = (t: string) => { tenant = t; localStorage.setItem("tenant", t); };

async function j<T = any>(path: string, init: RequestInit = {}): Promise<T> {
  const r = await fetch(path, { ...init, headers: { "X-Tenant-Id": tenant, "Content-Type": "application/json", ...(init.headers || {}) } });
  if (!r.ok) throw new Error(`${r.status} ${(await r.text()).slice(0, 160)}`);
  const ct = r.headers.get("content-type") || "";
  return (ct.includes("json") ? r.json() : r.text()) as Promise<T>;
}

export const api = {
  health: () => j("/api/healthz"),
  graph: () => j("/api/graph"),
  citation: (ref: string) => j(`/api/citation?ref=${encodeURIComponent(ref)}`),
  dag: () => j("/api/dag"),
  kpis: () => j("/api/kpis"),
  load: () => j("/api/load"),
  sre: () => j("/api/sre"),
  sreReset: () => j("/api/sre/reset", { method: "POST" }),
  incidents: () => j("/api/incidents"),
  rca: () => j("/api/rca"),
  rcaRun: (incident_id?: string) => j<{ incident: string; report_id: string | null }>("/api/rca/run", { method: "POST", body: JSON.stringify({ incident_id }) }),
  metricPoints: (name: string, limit = 400) => j(`/api/telemetry/metrics?name=${encodeURIComponent(name)}&limit=${limit}`),
  simulate: (scenario: string) => j<{ scenario: string; description: string }>("/api/sre/simulate", { method: "POST", body: JSON.stringify({ scenario }) }),
  rcaGet: (id: string) => j<string>(`/api/rca/${id}`),
  config: () => j("/api/config"),
  putConfig: (c: Record<string, number>) => j("/api/config", { method: "PUT", body: JSON.stringify(c) }),
  clearCache: () => j("/api/cache/clear", { method: "POST" }),
  queries: (limit = 50) => j(`/api/queries?limit=${limit}`),
  traces: () => j("/api/traces"),
  trace: (id: string) => j(`/api/traces/${id}`),
};

export type ChatEvent =
  | { type: "stage"; name: string; ms?: number; [k: string]: any }
  | { type: "token"; text: string }
  | { type: "reset" }
  | { type: "final"; result: any }
  | { type: "error"; message: string };

/** POST /api/chat and stream SSE events. */
export async function streamChat(message: string, useCache: boolean, onEvent: (e: ChatEvent) => void, signal?: AbortSignal) {
  const r = await fetch("/api/chat", { method: "POST", signal, headers: { "X-Tenant-Id": tenant, "Content-Type": "application/json" }, body: JSON.stringify({ message, use_cache: useCache }) });
  if (!r.ok || !r.body) throw new Error(`${r.status} ${(await r.text()).slice(0, 160)}`);
  const reader = r.body.getReader(), dec = new TextDecoder(), p = new SseParser();
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    for (const ev of p.push(dec.decode(value, { stream: true }))) onEvent(ev.data as ChatEvent);
  }
}
