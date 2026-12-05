// k6 staged stress test: 50 -> 500 -> 1000 VUs against POST /api/ask (run the API with MOCK_LLM=true so the pipeline,
// not the LLM provider, is measured).  Usage: .local/bin/k6 run tests/load/k6_stress_test.js
// Env: BASE_URL, SCALE (multiplies VU targets, default 1), STAGE_S (seconds per stage, default 30),
//      THINK_MIN/THINK_MAX (user think time between questions, default 8-16 s: people read an answer before asking again;
//      use e.g. 0.1/0.3 for a raw-capacity run), UNIQUE_FRAC (share of never-seen phrasings = semantic-cache misses, default 0.1).  1000 VUs at ~12 s think time is ~80 requests/s offered.
import http from "k6/http";
import { check, sleep } from "k6";
import { Trend, Rate, Counter } from "k6/metrics";

const BASE = __ENV.BASE_URL || "http://127.0.0.1:8000";
const SCALE = parseFloat(__ENV.SCALE || "1");
const S = parseInt(__ENV.STAGE_S || "30");
const TMIN = parseFloat(__ENV.THINK_MIN || "8"), TMAX = parseFloat(__ENV.THINK_MAX || "16");
const UNIQ = parseFloat(__ENV.UNIQUE_FRAC || "0.1");
const POOL = JSON.parse(open("./questions.json"));
const UNIQUE = JSON.parse(open("./unique_questions.json"));  // 140 different questions: semantic-cache misses until first asked

const lat_hit = new Trend("latency_cache_hit", true), lat_miss = new Trend("latency_cache_miss", true);
const errors = new Rate("error_rate"), hits = new Rate("cache_hit_rate"), blocked = new Counter("breaker_degraded_answers");
const v = (n) => Math.max(1, Math.round(n * SCALE));

export const options = {
  scenarios: {
    ramp: {
      executor: "ramping-vus", startVUs: 0, gracefulRampDown: "10s",
      stages: [
        { duration: `${S}s`, target: v(50) }, { duration: `${S}s`, target: v(50) },       // baseline
        { duration: `${S}s`, target: v(500) }, { duration: `${S}s`, target: v(500) },     // ramp + hold
        { duration: `${S}s`, target: v(1000) }, { duration: `${S}s`, target: v(1000) },   // peak (spike)
        { duration: `${S}s`, target: 0 },
      ],
    },
  },
  thresholds: {
    http_req_duration: ["p(95)<2500"],        // KPI 4
    latency_cache_hit: ["p(95)<400"],         // KPI 4 (cache hits)
    error_rate: ["rate<0.01"],                // < 1% errors
  },
  summaryTrendStats: ["avg", "med", "p(90)", "p(95)", "p(99)", "max", "count"],
};

// warm-up: ask each known question once so the run measures a warmed deployment (cold-start is excluded)
export function setup() {
  for (const it of POOL) http.post(`${BASE}/api/ask`, JSON.stringify({ message: it.q }), { headers: { "Content-Type": "application/json", "X-Tenant-Id": it.t }, timeout: "60s" });
}

export default function () {
  const fresh = Math.random() < UNIQ;
  const item = fresh ? UNIQUE[Math.floor(Math.random() * UNIQUE.length)] : POOL[Math.floor(Math.random() * POOL.length)];
  // most traffic repeats known questions (semantic-cache hits once warm); UNIQ share is a never-seen phrasing (miss -> embedding + full retrieval)
  const q = fresh && Math.random() < 0.5 ? `${item.q} Please be brief.` : item.q;  // half of the fresh ones get a distinct phrasing too
  const r = http.post(`${BASE}/api/ask`, JSON.stringify({ message: q }), { headers: { "Content-Type": "application/json", "X-Tenant-Id": item.t }, timeout: "30s" });
  const ok = check(r, { "status 200": (x) => x.status === 200 });
  errors.add(!ok);
  if (ok) {
    let j = null; try { j = r.json(); } catch (e) { /* ignore */ }
    const hit = !!(j && j.cache && j.cache.hit);
    hits.add(hit); (hit ? lat_hit : lat_miss).add(r.timings.duration);
    if (j && j.model === "degraded-template") blocked.add(1);
  }
  sleep(TMIN + Math.random() * (TMAX - TMIN));
}

export function handleSummary(data) {
  const m = data.metrics, g = (k, s) => (m[k] && m[k].values ? m[k].values[s] : null);
  const out = {
    tool: "k6", run_at: new Date().toISOString(), max_vus: g("vus_max", "max"), requests: g("http_reqs", "count"), rps: g("http_reqs", "rate"),
    p50_ms: g("http_req_duration", "med"), p95_ms: g("http_req_duration", "p(95)"), p99_ms: g("http_req_duration", "p(99)"), avg_ms: g("http_req_duration", "avg"),
    cache_hit_p95_ms: g("latency_cache_hit", "p(95)"), cache_miss_p95_ms: g("latency_cache_miss", "p(95)"), cache_hits: g("latency_cache_hit", "count"), cache_misses: g("latency_cache_miss", "count"),
    cache_hit_rate: (g("latency_cache_hit", "count") || 0) / Math.max(1, (g("latency_cache_hit", "count") || 0) + (g("latency_cache_miss", "count") || 0)),
    error_rate: g("error_rate", "rate"), degraded_answers: g("breaker_degraded_answers", "count"),
    thresholds: Object.fromEntries(Object.entries(m).filter(([, v]) => v.thresholds).map(([k, v]) => [k, Object.fromEntries(Object.entries(v.thresholds).map(([t, r]) => [t, !r.ok ? "FAIL" : "PASS"]))])),
    scale: SCALE, stage_seconds: S, think_s: [TMIN, TMAX], unique_frac: UNIQ,
  };
  return { "tests/load/results/k6_summary.json": JSON.stringify(out, null, 2), stdout: JSON.stringify(out, null, 2) + "\n" };
}
