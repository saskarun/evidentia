"""FastAPI application: chat (SSE), graph/DAG explorer data, KPIs, SRE/RCA, traces, config, OTLP receiver."""
from __future__ import annotations
from pathlib import Path

import asyncio
import json
import os
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from src.agents.observability import ObservabilityAgent
from src.agents.rca import RCA_DIR, RcaAgent
from src.agents.runtime import get_runtime, set_runtime
from src.agents.sre import SreAgent
from src.config import ROOT, TENANTS, get_settings, hyperparameters, update_hyperparameters
from src.graph.ingestion_graph import build_ingestion_graph
from src.graph.query_graph import QueryEngine
from src.indexing.embedder import get_embedder
from src.mcp_servers.hub import McpHub
from src.storage.snapshots import load_snapshot_file
from src.telemetry import kpis, receiver, records
from src.telemetry.setup import init_telemetry, instrument_app
from src.token_opt import redis_client
from src.token_opt.pruning import edge_id
from src.token_opt.semantic_cache import SemanticCache

DIST = ROOT / "frontend" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    port = os.getenv("PORT", "8000")
    init_telemetry(endpoint=os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT") or f"http://127.0.0.1:{port}/otlp")
    hub = await McpHub(s.mcp_mode).start()
    rca = RcaAgent(hub)
    sre = SreAgent(hub, on_incident=rca.handle)
    obs = ObservabilityAgent(sre)
    app.state.hub, app.state.rca, app.state.sre, app.state.obs = hub, rca, sre, obs
    app.state.engine = QueryEngine(hub, sre, obs)
    app.state.snap_cache = {}
    await asyncio.to_thread(get_embedder().embed_query, "warm up")
    sre.start()
    yield
    await sre.stop()
    await hub.stop()


app = FastAPI(title="Healthcare Graph RAG", version="0.1.0", lifespan=lifespan)
app.include_router(receiver.router)
instrument_app(app)


def _tenant(x_tenant_id: str | None) -> str:
    if x_tenant_id not in TENANTS:
        raise HTTPException(400, f"X-Tenant-Id header must be one of {list(TENANTS)}")
    return x_tenant_id


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    use_cache: bool = True


def _sse(ev: dict) -> bytes:
    return f"event: {ev['type']}\ndata: {json.dumps(ev, default=str)}\n\n".encode()


@app.post("/api/chat")
async def chat(body: ChatIn, x_tenant_id: str | None = Header(None)):
    """Server-sent events: stage / token / reset / final (markdown answer with inline citations)."""
    tenant = _tenant(x_tenant_id)

    async def gen():
        try:
            async for ev in app.state.engine.stream(tenant, body.message, body.use_cache):
                yield _sse(ev)
        except Exception as e:
            yield _sse({"type": "error", "message": f"{type(e).__name__}: service error; the incident has been recorded"})

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/ask")
async def ask(body: ChatIn, x_tenant_id: str | None = Header(None)):
    """Non-streaming variant (used by load tests and evaluation)."""
    tenant = _tenant(x_tenant_id)
    try:
        r = await app.state.engine.ask(tenant, body.message, body.use_cache)
    except Exception as e:
        raise HTTPException(503, f"{type(e).__name__}")
    r.pop("context", None)
    return r


@app.get("/api/healthz")
async def healthz():
    s = get_settings()
    return {"status": "ok", "redis": redis_client.backend(), "mcp_mode": s.mcp_mode, "mcp": app.state.hub.stats, "mock_llm": s.mock_llm,
            "model": s.llm_model, "runtime": get_runtime().snapshot(), "tenants": TENANTS}


@app.get("/api/tenants")
async def tenants():
    return TENANTS


# ------------------------------------------------------------------ load-test reports (k6 / JMeter)
LOAD_DIR = ROOT / "tests" / "load" / "results"


@app.get("/api/load")
async def load_results():
    def rd(n):
        f = LOAD_DIR / n
        return json.loads(f.read_text()) if f.is_file() else None
    return {"k6": rd("k6_summary.json"), "jmeter": rd("jmeter_summary.json"),
            "reports": {"k6": "/load-reports/k6_report.html" if (LOAD_DIR / "k6_report.html").is_file() else None,
                        "jmeter": "/load-reports/jmeter_html/index.html" if (LOAD_DIR / "jmeter_html" / "index.html").is_file() else None}}


if LOAD_DIR.is_dir():
    app.mount("/load-reports", StaticFiles(directory=LOAD_DIR, html=True), name="load-reports")


# ------------------------------------------------------------------ graph explorer / DAG / citations
def _snap(tenant: str):
    c = app.state.snap_cache
    if tenant not in c:
        ents = load_snapshot_file(tenant, "entities.json") or []
        edges = load_snapshot_file(tenant, "triples.jsonl") or []
        chunks = {x["chunk_id"]: x for x in (load_snapshot_file(tenant, "chunks.jsonl") or [])}
        comms = load_snapshot_file(tenant, "communities.json") or []
        for e in edges:
            e["edge_id"] = edge_id(tenant, e["head"], e["relation"], e["tail"])
        c[tenant] = {"entities": {e["id"]: e for e in ents}, "edges": {e["edge_id"]: e for e in edges}, "chunks": chunks, "communities": comms}
    return c[tenant]


@app.get("/api/graph")
async def graph(x_tenant_id: str | None = Header(None)):
    t = _tenant(x_tenant_id)
    sn = _snap(t)
    comm_of = {}
    for c in sn["communities"]:
        if c["level"] == 0:
            for m in c["members"]:
                comm_of[m] = c["id"]
    return {"nodes": [{"id": e["id"], "name": e["name"], "type": e["type"], "description": e["description"], "centrality": e["centrality"],
                       "community": comm_of.get(e["id"])} for e in sn["entities"].values()],
            "edges": [{"id": e["edge_id"], "source": e["head"], "target": e["tail"], "relation": e["relation"], "weight": e["weight"],
                       "docs": e["doc_ids"]} for e in sn["edges"].values()],
            "communities": [{"id": c["id"], "level": c["level"], "title": c["title"], "summary": c["summary"], "members": c["members"]} for c in sn["communities"]]}


@app.get("/api/citation")
async def citation(ref: str, x_tenant_id: str | None = Header(None)):
    """Resolve a citation reference (edge id, chunk id or node id) to its source for the chat citation sheet."""
    t = _tenant(x_tenant_id)
    sn = _snap(t)
    if ref in sn["edges"]:
        e = sn["edges"][ref]
        ents = sn["entities"]
        return {"kind": "edge", "id": ref, "relation": e["relation"], "head": ents[e["head"]], "tail": ents[e["tail"]], "weight": e["weight"],
                "support": e["support"], "docs": e["doc_ids"], "chunks": [sn["chunks"][c] for c in e["provenance"] if c in sn["chunks"]][:3]}
    if ref in sn["chunks"]:
        return {"kind": "chunk", **sn["chunks"][ref]}
    if ref in sn["entities"]:
        return {"kind": "node", **sn["entities"][ref]}
    raise HTTPException(404, "unknown reference")


@app.get("/api/dag")
async def dag():
    out = {}
    for name, g in (("query", app.state.engine.graph), ("ingestion", build_ingestion_graph()), ("rca", app.state.rca.graph)):
        d = g.get_graph()
        out[name] = {"nodes": [{"id": k, "name": getattr(v, "name", k)} for k, v in d.nodes.items()],
                     "edges": [{"source": e.source, "target": e.target, "conditional": bool(e.conditional), "label": e.data if isinstance(e.data, str) else None} for e in d.edges]}
    return out


# ------------------------------------------------------------------ ops
@app.get("/api/kpis")
async def get_kpis():
    return kpis.compute(app.state.obs, app.state.sre)


@app.get("/api/sre")
async def sre_state():
    return app.state.sre.snapshot()


@app.post("/api/sre/reset")
async def sre_reset():
    set_runtime(breaker="closed", max_hops_cap=3, use_fallback_model=False, reason="manual reset")
    return get_runtime().snapshot()


@app.get("/api/sre/scenarios")
async def sre_scenarios():
    return {"scenarios": [{"id": k, "description": v} for k, v in app.state.sre.SCENARIOS.items()]}


@app.post("/api/sre/simulate")
async def sre_simulate(body: dict):
    """Fault injection for demos and drills: feeds synthetic signals to the SRE agent (it reacts within ~2 s and the RCA agent follows)."""
    try:
        return app.state.sre.simulate(str(body.get("scenario", "")))
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.get("/api/incidents")
async def incidents(limit: int = 30):
    return {"incidents": records.read("incidents.jsonl", limit)[::-1]}


@app.get("/api/rca")
async def rca_list():
    files = sorted(RCA_DIR.glob("RCA-*.md"), reverse=True) if RCA_DIR.exists() else []
    return {"reports": [{"id": f.stem[4:], "file": f.name, "modified": f.stat().st_mtime} for f in files[:30]]}


@app.post("/api/rca/run")
async def rca_run(body: dict | None = None):
    """Operator-triggered RCA: diagnose a chosen incident (or the latest one) on demand, bypassing the 60 s auto-trigger cooldown."""
    body = body or {}
    rows = records.read("incidents.jsonl", 200)
    inc = next((r for r in reversed(rows) if r.get("id") == body.get("incident_id")), None) if body.get("incident_id") else (rows[-1] if rows else None)
    if not inc:
        raise HTTPException(404, "no incident to diagnose; the SRE agent has not recorded one yet")
    path = await app.state.rca.handle(inc, force=True)
    return {"incident": inc["id"], "report_id": Path(path).stem[4:] if path else None}


@app.get("/api/rca/{report_id}", response_class=PlainTextResponse)
async def rca_get(report_id: str):
    p = RCA_DIR / f"RCA-{report_id}.md"
    if not p.resolve().is_relative_to(RCA_DIR.resolve()) or not p.exists():
        raise HTTPException(404)
    return p.read_text()


@app.get("/api/config")
async def get_config():
    s = get_settings()
    return {"hyperparameters": hyperparameters(), "runtime": get_runtime().snapshot(), "mock_llm": s.mock_llm, "model": s.llm_model, "effort": s.llm_effort}


@app.put("/api/config")
async def put_config(changes: dict):
    try:
        update_hyperparameters(**changes)
    except (ValidationError, ValueError) as e:
        raise HTTPException(422, str(e)[:300])
    return {"hyperparameters": hyperparameters()}


@app.post("/api/cache/clear")
async def cache_clear(x_tenant_id: str | None = Header(None)):
    SemanticCache().clear(_tenant(x_tenant_id))
    return {"cleared": True}


@app.get("/api/queries")
async def recent_queries(limit: int = 50):
    return {"queries": records.read("queries.jsonl", limit)[::-1]}


@app.get("/api/traces")
async def traces(limit: int = 30):
    spans = records.read("spans.jsonl", 4000)
    by: dict[str, list] = {}
    for sp in spans:
        by.setdefault(sp["trace_id"], []).append(sp)
    out = []
    for tid, sps in by.items():
        if not any(s["name"].startswith("rag.") for s in sps):
            continue
        root = min(sps, key=lambda s: s["start_ns"])
        out.append({"trace_id": tid, "root": root["name"], "start_ns": root["start_ns"], "duration_ms": round((max(s["end_ns"] for s in sps) - root["start_ns"]) / 1e6, 2),
                    "n_spans": len(sps), "services": sorted({s.get("service") for s in sps if s.get("service")})})
    return {"traces": sorted(out, key=lambda t: -t["start_ns"])[:limit]}


@app.get("/api/traces/{trace_id}")
async def trace_detail(trace_id: str):
    sps = [s for s in records.read("spans.jsonl", 6000) if s["trace_id"] == trace_id]
    if not sps:
        raise HTTPException(404)
    t0 = min(s["start_ns"] for s in sps)
    return {"trace_id": trace_id, "spans": sorted(({**s, "offset_ms": round((s["start_ns"] - t0) / 1e6, 2)} for s in sps), key=lambda s: s["start_ns"])}


@app.get("/api/telemetry/metrics")
async def metric_points(name: str | None = None, limit: int = 200):
    rows = records.read("metrics.jsonl", 30000)
    if name:
        rows = [r for r in rows if r["name"] == name]
    return {"points": rows[-limit:]}


# ------------------------------------------------------------------ static frontend (built by Vite)
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    async def spa(path: str):
        f = (DIST / path)
        return FileResponse(f if f.is_file() and f.resolve().is_relative_to(DIST.resolve()) else DIST / "index.html")
