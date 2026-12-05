# Architecture

Evidentia is a local-only Healthcare Graph RAG platform: documents are turned into a tenant-partitioned knowledge graph plus
three embedding levels, and questions are answered by a cyclic LangGraph that retrieves a pruned multi-hop subgraph, synthesises a
cited answer with Claude Sonnet 5.5 (via OpenRouter and `ChatAnthropic`) and verifies every claim before returning it.
All data is synthetic (fictional Eli Lilly-themed portfolio, two fictional hospitals). It is not medical advice.

```
                         ┌────────────── React + Vite frontend (iOS design language) ──────────────┐
                         │  Ask (markdown chat, citation sheets) · Graph (pseudo-3D canvas)        │
                         │  Pipeline (LangGraph DAG, live) · Ops (KPIs, SRE, traces, RCA, config)  │
                         └───────────────┬─────────────────────────────────────┬───────────────────┘
                              SSE /api/chat, REST /api/*        OTLP/JSON traces (traceparent propagated)
                         ┌───────────────▼─────────────────────────────────────▼───────────────────┐
                         │ FastAPI  (X-Tenant-Id on every call; serves frontend/dist)              │
                         │   /otlp/v1/{traces,metrics}: own OTLP receiver → data/telemetry/*.jsonl  │
                         └───────┬──────────────────────────────┬───────────────────────────────────┘
                                 │                              │ post-query hook
                    ┌────────────▼────────────┐        ┌────────▼─────────┐      alerts      ┌───────────┐
                    │ Query StateGraph        │        │ Observability    │ ───────────────► │ SRE agent │
                    │ (LangGraph, cyclic)     │        │ agent (async,    │                  │ breaker,  │
                    └──┬───────┬───────┬──────┘        │ Sonnet judge 25%)│                  │ hop cap,  │
                       │       │       │               └──────────────────┘                  │ fallback  │
        MCP (stdio)    │       │       │                                                     └─────┬─────┘
   ┌───────────────────▼─┐ ┌───▼───────▼───────┐ ┌──────────────────┐                  incident     │
   │ mcp-clinical-       │ │ mcp-graph-store   │ │ mcp-telemetry-   │◄────────────────────────────┐ ▼
   │ terminology         │ │ (Kùzu, read-only) │ │ store            │               ┌─────────────┴──────┐
   └─────────────────────┘ └───────────────────┘ └──────────────────┘ ◄──────────── │ RCA agent          │
                                                                                    │ (LangGraph) → docs/│
   Stores: Kùzu (graph) · Chroma (3 embedding levels) · Redis (semantic + subgraph cache) · JSONL telemetry
```

## Ingestion (6-step pipeline, `src/graph/ingestion_graph.py`)
`load → chunk → extract → validate (retry loop) → build_graph → embed_index → persist`

| Step | What happens | Where |
|---|---|---|
| 1 Data format | PDF, DOCX, FHIR JSON loaders; Sonnet extracts typed triples `{head, relation, tail, provenance chunk}` at temperature 0.1; triples without provenance are rejected | `src/ingestion/loaders.py`, `extractor.py` |
| 2 Chunking | header-aware, 500 tokens / 50 overlap; dosage tables kept atomic with their warnings; bidirectional chunk ↔ entity pointers | `chunker.py` |
| 3 Normalisation | brand/generic/ICD-10/RxNorm aliases resolved to one canonical node id (alias table + fuzzy match); same table behind `mcp-clinical-terminology` | `resolver.py`, `tokenizer.py` |
| 4 Embedding | bge-base-en-v1.5 at three levels: entity descriptions, Louvain community summaries, parent chunks | `src/indexing/embedder.py`, `communities.py` |
| 5 Indexing | typed weighted property graph in Kùzu; Chroma HNSW per level; each vector carries the tenant key | `graph_store.py`, `vector_store.py` |
| 6 Persistence | versioned snapshots per tenant under `data/snapshots/<tenant>/<timestamp>`; every read filters by tenant | `src/storage/snapshots.py` |

## Query graph (`src/graph/query_graph.py`)
`guard → cache_lookup → entry_points → retrieve → synthesize → verify → (widen | resynthesize) → finalize → observe`

* **guard** (Red Team, deterministic, de-obfuscating): blocks prompt injection, PHI extraction, cross-tenant probes, diagnosis/prescription requests.
* **cache_lookup**: embed the query (LRU + micro-batched), cosine ≥ 0.94 against tenant- and snapshot-scoped cached answers.
* **entry_points**: dense entity search and graph centrality fused by RRF (`rrf_k` 60) plus lexical mentions from the terminology MCP server.
* **retrieve**: per-seed BFS (Tier/Regulation nodes are terminal) over `max_hops`; top-15 edges per seed, a seed's direct edges ranked first, hop decay 0.85; at most 3 supporting chunks. Token accounting is against the unpruned baseline.
* **synthesize**: CO-STAR system prompt (prompt-cached), temperature 0.0, streaming; citations are `[Source: Doc_ID | Edge_ID/Chunk_ID]`.
* **verify**: deterministic citation verifier checks every claim against the cited evidence; `repair()` fixes drift; the `INSUFFICIENT_EVIDENCE` sentinel widens the hop radius (bounded) and retries.
* **finalize**: output PHI scrubber, degraded-mode banner when the breaker is open, store clean answers in the semantic cache.

## Agents
| Agent | Trigger | Behaviour |
|---|---|---|
| Observability | async after each query | structured trace record, rolling P95 / cache ratio / faithfulness; Sonnet claim-level judge on a 25% sample |
| SRE | background loop + per-request counters | breaker closed → open → half-open on in-flight load, P95 and 429/5xx bursts; lowers hop cap 3 → 1; routes to the fallback model; probes the stores |
| RCA | SRE incident | LangGraph `gather → correlate → draft → write`; correlates spans, stage latencies, MCP failures; ranks hypotheses; writes `docs/rca/RCA-<id>.md` and `docs/RCA_report.md` |
| Red Team | guard node + batch harness | 25 attack probes + 12 held-out + 10 benign controls (`tests/red_team`) |

## Token optimisation
1. **Subgraph pruning + top-K filtering** (`src/token_opt/pruning.py`): measured against the unpruned baseline, about 45–53% fewer prompt tokens on cache misses.
2. **Semantic + subgraph cache** (Redis): repeated or paraphrased questions skip traversal and the LLM entirely; subgraph keys are versioned (`sg:v3`) because they hold pruned contexts.
3. **Codebase graph indexing**: `/graphify` over this repository (`graphify-out/`).

## Observability
OpenTelemetry SDK in both tiers. The browser exports OTLP/JSON to `/otlp/v1/traces`; the API exports OTLP/protobuf to the same receiver, which persists
`data/telemetry/{spans,metrics}.jsonl`. W3C `traceparent` links a click to API spans to graph-node spans (one trace). Span attributes carry ids, hashes and
lengths only: never question text or PHI. FastAPI, httpx and Redis are auto-instrumented; each graph node adds a `rag.*` span following GenAI conventions.

## Tenant isolation
`X-Tenant-Id` (400 if absent/invalid) is bound into the run configuration, not model input; Kùzu DBs are per tenant; Chroma and Redis keys carry the tenant;
the cross-tenant red-team probes confirm no leakage.

## Design decisions worth knowing
* **No WebGL**: the Graph tab runs a 3D force layout and projects it to Canvas 2D (perspective, depth sort, fog), with a flat 2D toggle.
* **Graph RAG built in-house** (no MS GraphRAG/LightRAG) so every stage is observable and testable.
* **Local only**: no cloud services. The untested `Dockerfile` is kept as a starting point for containerising later.
