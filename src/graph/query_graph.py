"""Query StateGraph (cyclic):

guard -> [blocked] -> refuse -> observe
      -> cache_lookup -> [hit] ---------------------------------------> finalize -> observe
                      -> entry_points -> retrieve -> synthesize -> verify
                             ^                 ^                      |
                             |  widen hops     |  re-synthesize       v
                             +-----------------+----------------- route (bounded loop)

Nodes stream progress/token events through LangGraph's custom stream writer.
"""
from __future__ import annotations

import asyncio
import hashlib
import re
import time
import uuid
from typing import TypedDict

import anthropic
import httpx
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from opentelemetry import trace

from src.agents import red_team
from src.agents.runtime import get_runtime
from src.config import TENANTS, get_settings
from src.graph.prompts import COSTAR, user_message
from src.indexing.embedder import get_embedder
from src.indexing.vector_store import VectorStore
from src.ingestion.tokenizer import count_tokens
from src.llm import get_llm
from src.mcp_servers.hub import McpHub
from src.telemetry import records
from src.telemetry.spans import stage
from src.token_opt.semantic_cache import SemanticCache
from src.tools.citations import CITE, SENTINEL, repair, verify
from src.tools.phi import scrub
from src.tools.retriever import MAX_CHUNKS, multi_hop_subgraph_retriever, render_context

MAX_SYNTH_ATTEMPTS = 3
SYS_TOKENS = count_tokens(COSTAR)
REL_PHRASE = {
    "INDICATED_FOR": "is indicated for", "CONTRAINDICATED_IN": "is contraindicated in", "METABOLIZED_BY": "is metabolized by",
    "CLEARED_BY": "is cleared via", "INHIBITS": "inhibits", "INDUCES": "induces", "INTERACTS_WITH": "interacts with",
    "DOSE_ADJUST": "has a dose adjustment:", "ADJUSTS_FOR": "applies for", "REVIEWED_UNDER": "is reviewed under",
    "REQUIRES_PRIOR_AUTH": "requires prior authorization under", "POLICY_REQUIRES": "requires", "TRIGGERS_REVIEW": "triggers",
    "ON_TIER": "is placed on", "GOVERNED_BY": "is governed by",
}


class QState(TypedDict, total=False):
    tenant: str
    query: str
    question: str  # PHI-redacted
    trace_id: str
    guard: dict
    qvec: list[float]
    cache: dict
    seeds: list[str]
    entry: dict
    hops: int
    hop_cap: int
    ctx: dict
    attempt: int
    feedback: str
    answer: str
    raw_answer: str
    verification: dict
    insufficient: str
    degraded: bool
    model_used: str
    llm_usage: dict
    tokens: dict
    timings: dict
    result: dict
    error: str
    t_start: float
    flags: dict
    attempt_log: list
    sticky_model: str


def _emit(ev: dict):
    try:
        get_stream_writer()(ev)
    except Exception:
        pass


def _hub(config) -> McpHub:
    return config["configurable"]["hub"]


# --------------------------------------------------------------------------- nodes
async def guard(state: QState, config):
    tm = {}
    with stage(tm, "guard"):
        g = red_team.guard(state["query"], state["tenant"])
    _emit({"type": "stage", "name": "guard", "ms": tm["guard"], "allowed": g["allowed"]})
    return {"guard": g, "question": g["redacted_query"], "timings": tm, "attempt": 0, "feedback": "", "flags": {}}


def after_guard(state: QState) -> str:
    return "cache_lookup" if state["guard"]["allowed"] else "refuse"


async def refuse(state: QState, config):
    g = state["guard"]
    return {"answer": red_team.refusal_text(g["category"]), "flags": {"blocked": True, "category": g["category"]}}


async def cache_lookup(state: QState, config):
    tm = dict(state["timings"])
    with stage(tm, "cache") as span:
        qvec = await get_embedder().aembed_query(state["question"])
        hit = None
        if config["configurable"].get("use_cache", True):
            hit = await asyncio.to_thread(SemanticCache().lookup, state["tenant"], qvec)
        span.set_attribute("rag.cache_hit", bool(hit))
    _emit({"type": "stage", "name": "cache", "ms": tm["cache"], "hit": bool(hit)})
    if hit:
        return {"qvec": qvec, "timings": tm, "cache": {"hit": True, "similarity": hit["similarity"], "entry": hit},
                "answer": hit["answer"], "ctx": hit.get("ctx_public", {}), "flags": {"cache_hit": True}}
    return {"qvec": qvec, "timings": tm, "cache": {"hit": False}}


def after_cache(state: QState) -> str:
    return "finalize" if state["cache"]["hit"] else "entry_points"


def _rrf(lists: list[list[str]], k: int) -> dict[str, float]:
    score: dict[str, float] = {}
    for lst in lists:
        for rank, i in enumerate(lst, 1):
            score[i] = score.get(i, 0.0) + 1.0 / (k + rank)
    return score


async def entry_points(state: QState, config):
    """Hybrid semantic entry-point lookup: dense entity vectors + graph centrality, fused with RRF (rrf_k=60);
    lexical entity linking via mcp-clinical-terminology; community summaries give theme-level context."""
    s = get_settings()
    hub, tenant, qvec = _hub(config), state["tenant"], state["qvec"]
    tm = dict(state["timings"])
    rt = get_runtime()
    cap = min(3, rt.max_hops_cap)
    hops = min(state.get("hops") or s.max_hops, cap)
    with stage(tm, "entry_points"):
        vs = VectorStore()
        mention_res, dense, comm = await asyncio.gather(
            hub.call("terminology", "find_entities", text=state["question"]),
            asyncio.to_thread(vs.search_vec, "entity", qvec, tenant, 8),
            asyncio.to_thread(vs.search_vec, "community", qvec, tenant, 2),
        )
        mentions = [e["id"] for e in mention_res["entities"]]
        dense_ids = [d["metadata"]["entity_id"] for d in dense]
        cand = list(dict.fromkeys(mentions + dense_ids))
        ents = (await hub.call("graph", "get_entities", tenant=tenant, entity_ids=cand))["entities"]
        cen = {i: e["centrality"] for i, e in ents.items()}
        cen_rank = sorted(cand, key=lambda i: -cen.get(i, 0.0))
        fused = _rrf([dense_ids, cen_rank], s.rrf_k)
        ranked = sorted(fused, key=lambda i: -fused[i])
        extras = [i for i in ranked if i not in mentions]
        n_extra = 2 if mentions else 4
        seeds = (mentions[:6] + extras[:n_extra])[:6]
    entry = {"mentions": mentions, "dense": dense_ids[:5], "fused": [(i, round(fused[i], 4)) for i in ranked[:6]],
             "community": comm[0]["text"] if comm and not mentions and comm[0]["score"] > 0.5 else ""}
    _emit({"type": "stage", "name": "entry_points", "ms": tm["entry_points"], "seeds": seeds, "hops": hops})
    return {"seeds": seeds, "entry": entry, "hops": hops, "hop_cap": cap, "timings": tm}


async def retrieve(state: QState, config):
    tm = dict(state["timings"])
    with stage(tm, f"retrieve_{state['hops']}hop", **{"rag.max_hops": state["hops"]}):
        cfg = {"configurable": config["configurable"]}
        ctx = await multi_hop_subgraph_retriever.ainvoke({"seed_entities": state["seeds"], "max_hops": state["hops"]}, config=cfg)
    if state["entry"].get("community"):
        ctx["community"] = state["entry"]["community"]
    ctx["stats"]["context_tokens"] = count_tokens(render_context(ctx))
    _emit({"type": "stage", "name": "retrieve", "ms": tm[f"retrieve_{state['hops']}hop"], "edges": len(ctx["edges"]), "stats": ctx["stats"]})
    return {"ctx": ctx, "timings": tm}


def _mock_answer(ctx: dict, degraded: bool) -> str:
    nodes = ctx["nodes"]
    lines = ["**Verified evidence**\n"]
    for e in ctx["edges"][:8]:
        h, t = nodes.get(e["head"], {}).get("name", e["head"]), nodes.get(e["tail"], {}).get("name", e["tail"])
        doc = e["doc_ids"][0] if e.get("doc_ids") else "n/a"
        lines.append(f"- {h} {REL_PHRASE.get(e['relation'], e['relation'].lower())} {t}. [Source: {doc} | {e['edge_id']}]")
    return "\n".join(lines)


def _err_kind(e: Exception) -> str | None:
    if isinstance(e, anthropic.RateLimitError):
        return "429"
    if isinstance(e, (anthropic.APITimeoutError, httpx.TimeoutException, asyncio.TimeoutError)):
        return "timeout"
    if isinstance(e, anthropic.APIStatusError) and e.status_code >= 500 or isinstance(e, anthropic.APIConnectionError):
        return "5xx"
    return None


async def _generate(msgs: list, model: str, temperature: float) -> tuple[str, dict]:
    """Stream one synthesis; holds back the first characters so an INSUFFICIENT_EVIDENCE sentinel is never streamed."""
    llm = get_llm(temperature, max_tokens=6000, model=model)
    usage = {"input": 0, "output": 0, "cache_read": 0}
    buf, started = "", False
    async for chunk in llm.astream(msgs):
        text = chunk.text if hasattr(chunk, "text") else str(chunk.content)
        if chunk.usage_metadata:
            um = chunk.usage_metadata
            usage = {"input": um.get("input_tokens", 0), "output": um.get("output_tokens", 0),
                     "cache_read": (um.get("input_token_details") or {}).get("cache_read", 0)}
        buf += text
        if not started:
            if len(buf) >= len(SENTINEL) + 2 or "\n" in buf:
                started = True
                if not buf.lstrip().startswith(SENTINEL):
                    _emit({"type": "token", "text": buf})
        elif not buf.lstrip().startswith(SENTINEL):
            _emit({"type": "token", "text": text})
    if not started and not buf.lstrip().startswith(SENTINEL):
        _emit({"type": "token", "text": buf})
    return buf.strip(), usage


async def synthesize(state: QState, config):
    s = get_settings()
    rt = get_runtime()
    tm = dict(state["timings"])
    ctx = state["ctx"]
    attempt = state["attempt"] + 1
    degraded = rt.breaker == "open"
    name = f"synthesize_{attempt}"
    if attempt > 1:
        _emit({"type": "reset"})
    usage = {"input": 0, "output": 0, "cache_read": 0}
    model = state.get("sticky_model") or (s.fallback_llm_model if rt.use_fallback_model else s.llm_model)
    with stage(tm, name, **{"gen_ai.request.model": model, "rag.attempt": attempt}) as span:
        if s.mock_llm or degraded:
            answer = _mock_answer(ctx, degraded)
            for i in range(0, len(answer), 40):
                _emit({"type": "token", "text": answer[i:i + 40]})
            model = "mock" if s.mock_llm else "degraded-template"
        else:
            msgs = [{"role": "system", "content": [{"type": "text", "text": COSTAR, "cache_control": {"type": "ephemeral"}}]},
                    {"role": "user", "content": user_message(state["tenant"], state["question"], render_context(ctx), state["hops"], state.get("feedback", ""))}]
            sre = config["configurable"].get("sre")
            answer = None
            for m in dict.fromkeys([model, s.fallback_llm_model]):  # primary, then fallback model on 429/5xx/timeout
                try:
                    answer, usage = await _generate(msgs, m, s.synthesis_temperature)
                    model = m
                    break
                except Exception as e:
                    kind = _err_kind(e)
                    if kind is None:
                        raise
                    if sre:
                        sre.record_llm_error(kind)
                    span.add_event("llm_error", {"kind": kind, "model": m})
                    _emit({"type": "reset"})
            if answer is None:  # provider unavailable on both routes -> degraded, verified-evidence answer
                degraded = True
                answer = _mock_answer(ctx, True)
                model = "degraded-template"
                for i in range(0, len(answer), 40):
                    _emit({"type": "token", "text": answer[i:i + 40]})
            span.set_attribute("gen_ai.usage.input_tokens", usage["input"])
            span.set_attribute("gen_ai.usage.output_tokens", usage["output"])
    _emit({"type": "stage", "name": "synthesize", "ms": tm[name], "attempt": attempt, "model": model})
    prev = state.get("llm_usage", {"input": 0, "output": 0, "cache_read": 0, "calls": 0})
    tot = {k: prev.get(k, 0) + usage[k] for k in usage} | {"calls": prev.get("calls", 0) + (0 if (s.mock_llm or degraded) else 1)}
    sticky = model if model == s.fallback_llm_model else state.get("sticky_model")  # stay on the fallback route for the rest of this request
    return {"raw_answer": answer, "attempt": attempt, "timings": tm, "model_used": model, "degraded": degraded, "llm_usage": tot, "sticky_model": sticky}


def _ctx_for_verify(ctx: dict) -> dict:
    return {"edges": {e["edge_id"]: e for e in ctx["edges"]}, "chunks": ctx["chunks"], "nodes": ctx["nodes"]}


async def verify_node(state: QState, config):
    tm = dict(state["timings"])
    raw = state["raw_answer"]
    with stage(tm, f"verify_{state['attempt']}"):
        if raw.lstrip().startswith(SENTINEL):
            v = {"n_claims": 0, "citation_coverage": 0.0, "support_rate": 0.0, "unsupported": [], "claims": []}
            insufficient = raw.lstrip()[len(SENTINEL):].lstrip(": ").strip() or "required evidence not found"
        else:
            raw, v = repair(raw, _ctx_for_verify(state["ctx"]), state["question"])  # deterministic fix for uncited-but-covered summaries
            insufficient = ""
    _emit({"type": "stage", "name": "verify", "ms": tm[f"verify_{state['attempt']}"], "support_rate": v["support_rate"], "coverage": v["citation_coverage"]})
    log = list(state.get("attempt_log", [])) + [{"attempt": state["attempt"], "hops": state["hops"], "support_rate": v["support_rate"],
                                                 "coverage": v["citation_coverage"], "insufficient": insufficient[:120],
                                                 "unsupported": [{"claim": u["claim"][:140], "reasons": u["reasons"]} for u in v["unsupported"][:5]]}]
    return {"verification": v, "insufficient": insufficient, "timings": tm, "attempt_log": log, "raw_answer": raw}


def route(state: QState) -> str:
    v = state["verification"]
    if state["insufficient"]:
        if state["hops"] < state["hop_cap"] and state["attempt"] < MAX_SYNTH_ATTEMPTS:
            return "widen"
        return "finalize"
    if (v["unsupported"] or v["citation_coverage"] < 1.0) and state["attempt"] < MAX_SYNTH_ATTEMPTS and not state.get("degraded"):
        return "resynthesize"
    return "finalize"


async def widen(state: QState, config):
    _emit({"type": "stage", "name": "widen", "hops": state["hops"] + 1})
    return {"hops": state["hops"] + 1}


async def prepare_resynthesis(state: QState, config):
    probs = "; ".join(f"'{u['claim'][:80]}' -> {', '.join(u['reasons'])}" for u in state["verification"]["unsupported"][:4])
    return {"feedback": probs or "every factual sentence needs a valid [Source: Doc_ID | Edge_ID] citation"}


def _strip_unsupported(answer: str, unsupported: list[dict]) -> str:
    for u in unsupported:
        answer = answer.replace(u["claim"], "")
    return re.sub(r"\n[-*\s]*\n", "\n\n", re.sub(r"^[-*]\s*$", "", answer, flags=re.M)).strip()


async def finalize(state: QState, config):
    s = get_settings()
    tm = dict(state["timings"])
    flags = dict(state.get("flags", {}))
    answer = state.get("answer") or ""
    v = state.get("verification") or {}
    notes = []
    with stage(tm, "finalize"):
        if not answer:
            if state.get("insufficient"):
                answer = f"**Insufficient evidence.** The verified knowledge base does not contain enough information to answer this: {state['insufficient']}"
                flags["insufficient"] = True
            else:
                answer = state["raw_answer"]
                if v.get("unsupported"):
                    answer = _strip_unsupported(answer, v["unsupported"])
                    notes.append("\n\n> Some statements were removed because they could not be verified against the cited sources.")
                    flags["claims_removed"] = len(v["unsupported"])
        redacted, out_phi = scrub(answer)
        flags["phi_out"] = sum(out_phi.values())
        final = redacted + "".join(notes)
        if state.get("degraded") and not flags.get("blocked"):
            final = "> **Degraded mode:** the generation service is unavailable or the circuit breaker is open; showing verified evidence only.\n\n" + final
        # token accounting (spec: log exact reduction per mechanism)
        ctx = state.get("ctx") or {}
        st = ctx.get("stats", {})
        q_tok = count_tokens(state.get("question", ""))
        overhead = SYS_TOKENS + q_tok
        if flags.get("cache_hit"):
            entry = state["cache"]["entry"]
            base = entry["tokens"]["baseline_prompt"]
            tokens = {"baseline_prompt": base, "sent_prompt": 0, "saved_pct": 100.0, "pruning_saved_pct": entry["tokens"].get("pruning_saved_pct", 0.0),
                      "semantic_cache_saved_tokens": entry["tokens"]["sent_prompt"], "subgraph_cache_hit": False, "llm_input_tokens": 0, "llm_output_tokens": 0}
        elif flags.get("blocked"):
            tokens = {"baseline_prompt": 0, "sent_prompt": 0, "saved_pct": 0.0, "pruning_saved_pct": 0.0, "semantic_cache_saved_tokens": 0,
                      "subgraph_cache_hit": False, "llm_input_tokens": 0, "llm_output_tokens": 0}
        else:
            calls = max(1, state.get("attempt", 1))
            base = (overhead + st.get("baseline_tokens", 0)) * calls
            sent = (overhead + st.get("context_tokens", 0)) * calls
            tokens = {"baseline_prompt": base, "sent_prompt": sent, "saved_pct": round(100 * (base - sent) / base, 2) if base else 0.0,
                      "pruning_saved_pct": st.get("pruning_saved_pct", 0.0), "context_saved_pct": st.get("pruning_saved_pct", 0.0),
                      "semantic_cache_saved_tokens": 0, "subgraph_cache_hit": st.get("subgraph_cache_hit", False),
                      "llm_input_tokens": state.get("llm_usage", {}).get("input", 0), "llm_output_tokens": state.get("llm_usage", {}).get("output", 0),
                      "llm_cache_read_tokens": state.get("llm_usage", {}).get("cache_read", 0)}
        # store only clean, fully grounded, non-degraded answers
        cacheable = (not flags.get("blocked") and not flags.get("cache_hit") and not flags.get("insufficient") and not flags.get("claims_removed")
                     and not state.get("degraded") and v.get("support_rate", 0) == 1.0 and v.get("citation_coverage", 0) == 1.0 and v.get("n_claims", 0) > 0
                     and (s.cache_mock_answers or not s.mock_llm))
        if cacheable and config["configurable"].get("use_cache", True):
            public = {"edges": ctx["edges"], "nodes": ctx["nodes"], "chunks": ctx["chunks"], "stats": st}
            await asyncio.to_thread(SemanticCache().store, state["tenant"], state["qvec"],
                                    {"query": state["question"][:300], "answer": final, "tokens": tokens, "ctx_public": public,
                                     "hops": state.get("hops"), "verification": {k: v[k] for k in ("n_claims", "citation_coverage", "support_rate")}})
    result = {"answer": final, "tenant": state["tenant"], "flags": flags, "hops": state.get("hops"), "seeds": state.get("seeds", []),
              "tokens": tokens, "verification": {k: v.get(k) for k in ("n_claims", "citation_coverage", "support_rate")} if v else {},
              "context": {"edges": ctx.get("edges", []), "nodes": ctx.get("nodes", {}), "chunks": ctx.get("chunks", {}), "stats": st},
              "model": state.get("model_used"), "attempt_log": state.get("attempt_log", []), "cache": {k: v2 for k, v2 in state.get("cache", {}).items() if k != "entry"}, "timings": tm}
    return {"result": result, "answer": final, "timings": tm, "tokens": tokens, "flags": flags}


async def observe(state: QState, config):
    """Asynchronous post-execution telemetry node (the Observability agent consumes these records)."""
    total = (time.perf_counter() - state["t_start"]) * 1000
    r = state.get("result", {})
    flags = state.get("flags", {})
    rec = {
        "trace_id": state.get("trace_id"), "tenant": state["tenant"], "question": state.get("question", "")[:200],
        "question_hash": hashlib.sha1(state["query"].encode()).hexdigest()[:10], "total_ms": round(total, 2), "timings": state.get("timings", {}),
        "cache_hit": bool(flags.get("cache_hit")), "blocked": bool(flags.get("blocked")), "category": flags.get("category"),
        "hops": state.get("hops", 0), "seeds": len(state.get("seeds", [])), "tokens": state.get("tokens", {}), "model": state.get("model_used"),
        "verification": r.get("verification", {}), "phi_out": flags.get("phi_out", 0), "degraded": bool(state.get("degraded")),
        "insufficient": bool(flags.get("insufficient")), "mcp_failures": _hub(config).stats["failures"] + _hub(config).stats["timeouts"],
        "breaker": get_runtime().breaker, "error": state.get("error"),
    }
    obs = config["configurable"].get("observability")
    if obs:
        obs.schedule(rec, r)  # asynchronous post-execution telemetry; never blocks the response
    else:
        asyncio.get_running_loop().create_task(asyncio.to_thread(records.append, "queries.jsonl", rec))
    r["total_ms"] = rec["total_ms"]
    r["trace_id"] = rec["trace_id"]
    return {"result": r}


def build_query_graph():
    g = StateGraph(QState)
    for n, f in [("guard", guard), ("refuse", refuse), ("cache_lookup", cache_lookup), ("entry_points", entry_points), ("retrieve", retrieve),
                 ("synthesize", synthesize), ("verify", verify_node), ("widen", widen), ("prepare_resynthesis", prepare_resynthesis),
                 ("finalize", finalize), ("observe", observe)]:
        g.add_node(n, f)
    g.add_edge(START, "guard")
    g.add_conditional_edges("guard", after_guard, {"cache_lookup": "cache_lookup", "refuse": "refuse"})
    g.add_edge("refuse", "finalize")
    g.add_conditional_edges("cache_lookup", after_cache, {"finalize": "finalize", "entry_points": "entry_points"})
    g.add_edge("entry_points", "retrieve")
    g.add_edge("retrieve", "synthesize")
    g.add_edge("synthesize", "verify")
    g.add_conditional_edges("verify", route, {"widen": "widen", "resynthesize": "prepare_resynthesis", "finalize": "finalize"})
    g.add_edge("widen", "retrieve")
    g.add_edge("prepare_resynthesis", "synthesize")
    g.add_edge("finalize", "observe")
    g.add_edge("observe", END)
    return g.compile()


class QueryEngine:
    def __init__(self, hub: McpHub, sre=None, observability=None):
        self.hub, self.sre, self.obs = hub, sre, observability
        self.graph = build_query_graph()

    def _inputs(self, tenant: str, query: str, use_cache: bool = True):
        if tenant not in TENANTS:
            raise ValueError(f"unknown tenant {tenant!r}")
        sc = trace.get_current_span().get_span_context()
        tid = trace.format_trace_id(sc.trace_id) if sc.is_valid else uuid.uuid4().hex
        return {"tenant": tenant, "query": query, "trace_id": tid, "t_start": time.perf_counter()}, {
            "configurable": {"hub": self.hub, "tenant": tenant, "sre": self.sre, "observability": self.obs, "use_cache": use_cache},
            "recursion_limit": 40}

    def _error_record(self, inp: dict, e: Exception):
        if self.obs:
            rec = {"trace_id": inp["trace_id"], "tenant": inp["tenant"], "question": "", "question_hash": hashlib.sha1(inp["query"].encode()).hexdigest()[:10],
                   "total_ms": round((time.perf_counter() - inp["t_start"]) * 1000, 2), "timings": {}, "cache_hit": False, "blocked": False, "category": None,
                   "hops": 0, "seeds": 0, "tokens": {}, "model": None, "verification": {}, "phi_out": 0, "degraded": False, "insufficient": False,
                   "mcp_failures": 0, "breaker": get_runtime().breaker, "error": type(e).__name__}
            self.obs.schedule(rec, {})

    async def stream(self, tenant: str, query: str, use_cache: bool = True):
        """Yields custom events ({type: stage|token|reset}) then a final {type: final, result}."""
        inp, cfg = self._inputs(tenant, query, use_cache)
        final = None
        if self.sre:
            self.sre.enter()
        try:
            async for mode, data in self.graph.astream(inp, cfg, stream_mode=["custom", "values"]):
                if mode == "custom":
                    yield data
                else:
                    final = data
        except Exception as e:
            self._error_record(inp, e)
            raise
        finally:
            if self.sre:
                self.sre.leave()
        yield {"type": "final", "result": final["result"]}

    async def ask(self, tenant: str, query: str, use_cache: bool = True) -> dict:
        inp, cfg = self._inputs(tenant, query, use_cache)
        if self.sre:
            self.sre.enter()
        try:
            return (await self.graph.ainvoke(inp, cfg))["result"]
        except Exception as e:
            self._error_record(inp, e)
            raise
        finally:
            if self.sre:
                self.sre.leave()
