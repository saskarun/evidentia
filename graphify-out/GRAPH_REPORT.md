# Graph Report - day5_capstone  (2026-12-05)

## Corpus Check
- 126 files · ~55,308 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 986 nodes · 2362 edges · 45 communities (27 shown, 18 thin omitted)
- Extraction: 94% EXTRACTED · 6% INFERRED · 0% AMBIGUOUS · INFERRED: 147 edges (avg confidence: 0.84)
- Token cost: 0 input · 0 output

## Community Hubs (Navigation)
- Frontend API & App Shell
- Observability Agent & API App
- MCP Hub & Red-Team Holdout
- LLM Judge
- RCA Agent
- Ops Scripts (ask, debug, ingest)
- Redis & Semantic Cache
- Config, KPIs & API Routes
- Subgraph Retriever & Token Baseline
- Settings & Hyperparameters
- McpHub Client
- Community Detection
- Query Embedder (LRU, batching)
- Entity Resolver
- LLM Smoke Test
- Chunking & MCP Terminology
- OpenTelemetry Setup & Receiver
- Graph Store, Chroma & Ingestion
- Query Graph & CO-STAR Prompt
- Pruning & Phase-2 Tests
- MCP Graph Store Server
- Synthetic Corpus Generator
- Red-Team Guard
- Citation Verifier
- k6 Stress Test
- TypeScript Config
- Load-Mode Script
- Minor cluster 32
- Minor cluster 33
- Minor cluster 34
- Frontend Dependencies
- Architecture Docs & Design Decisions
- PwC Case-Study Requirements

## God Nodes (most connected - your core abstractions)
1. `get_settings()` - 68 edges
2. `McpHub` - 37 edges
3. `SreAgent` - 33 edges
4. `GraphStore` - 28 edges
5. `QueryEngine` - 25 edges
6. `get_runtime()` - 23 edges
7. `get_resolver()` - 21 edges
8. `Architecture Doc` - 20 edges
9. `chunk_document()` - 19 edges
10. `VectorStore` - 17 edges

## Surprising Connections (you probably didn't know these)
- `run_attack()` --uses--> `QueryEngine`  [INFERRED]
  tests/red_team/run.py → src/graph/query_graph.py
- `test_split_claims_groups_uncited_sentences_with_next_citation()` --calls--> `split_claims()`  [EXTRACTED]
  tests/unit/test_phase2.py → src/tools/citations.py
- `CareGraph Healthcare Graph RAG platform` --conceptually_related_to--> `Query StateGraph (guard to observe)`  [INFERRED]
  README.md → docs/architecture.md
- `CareGraph README` --references--> `Frontend index.html`  [INFERRED]
  README.md → frontend/index.html
- `run()` --calls--> `SreAgent`  [EXTRACTED]
  tests/unit/test_agents.py → src/agents/sre.py

## Import Cycles
- None detected.

## Hyperedges (group relationships)
- **Four autonomous agents** — pwc_healthcare_graph_rag_hackathon_case_study_agent_observability, pwc_healthcare_graph_rag_hackathon_case_study_agent_sre, pwc_healthcare_graph_rag_hackathon_case_study_agent_rca, pwc_healthcare_graph_rag_hackathon_case_study_agent_red_team [EXTRACTED 1.00]
- **Four autonomous governance agents** — pwc_healthcare_graph_rag_hackathon_case_study_agent_observability, pwc_healthcare_graph_rag_hackathon_case_study_agent_sre, pwc_healthcare_graph_rag_hackathon_case_study_agent_rca, pwc_healthcare_graph_rag_hackathon_case_study_agent_red_team [EXTRACTED 1.00]
- **Six-step Graph RAG pipeline** — pwc_healthcare_graph_rag_hackathon_case_study_step1_data_format, pwc_healthcare_graph_rag_hackathon_case_study_step2, pwc_healthcare_graph_rag_hackathon_case_study_step3_tokenization, pwc_healthcare_graph_rag_hackathon_case_study_step4_embedding, pwc_healthcare_graph_rag_hackathon_case_study_step5_indexing, pwc_healthcare_graph_rag_hackathon_case_study_step6_vector_graph_db [EXTRACTED 1.00]
- **Three token optimisation mechanisms** — pwc_healthcare_graph_rag_hackathon_case_study_subgraph_pruning, pwc_healthcare_graph_rag_hackathon_case_study_semantic_caching, pwc_healthcare_graph_rag_hackathon_case_study_codebase_graph_indexing [EXTRACTED 1.00]
- **Query graph stage flow** — docs_architecture_guard_node, docs_architecture_semantic_cache, docs_architecture_citation_verifier, docs_architecture_co_star_prompt [EXTRACTED 1.00]
- **Six enterprise KPIs** — pwc_healthcare_graph_rag_hackathon_case_study_kpi_context_recall, pwc_healthcare_graph_rag_hackathon_case_study_kpi_groundedness, pwc_healthcare_graph_rag_hackathon_case_study_kpi_multihop_accuracy, pwc_healthcare_graph_rag_hackathon_case_study_kpi_p95_latency, pwc_healthcare_graph_rag_hackathon_case_study_kpi_token_efficiency, pwc_healthcare_graph_rag_hackathon_case_study_kpi_asr [EXTRACTED 1.00]
- **Observe-SRE-RCA incident loop** — docs_architecture_observability_agent, docs_architecture_sre_agent, docs_architecture_rca_agent [EXTRACTED 1.00]
- **Three token optimisation mechanisms** — pwc_healthcare_graph_rag_hackathon_case_study_subgraph_pruning, pwc_healthcare_graph_rag_hackathon_case_study_semantic_caching, pwc_healthcare_graph_rag_hackathon_case_study_codebase_graph_indexing [EXTRACTED 1.00]

## Communities (45 total, 18 thin omitted)

### Community 0 - "Frontend API & App Shell"
Cohesion: 0.06
Nodes (72): ChatEvent, Tab, Fn, Cite, DagEdge, DagNode, GEdge, GNode (+64 more)

### Community 1 - "Observability Agent & API App"
Cohesion: 0.05
Nodes (34): ObservabilityAgent, RuntimeState, SreAgent, isolated(), get_runtime(), set_runtime(), lifespan(), _cb() (+26 more)

### Community 11 - "MCP Hub & Red-Team Holdout"
Cohesion: 0.16
Nodes (8): Verdict, judge(), main(), lim(), detect(), main(), run_attack(), write_report()

### Community 13 - "LLM Judge"
Cohesion: 0.18
Nodes (12): ClaimJudgement, Judgement, Grade, get_llm(), grade(), ajudge(), evidence_text(), structured() (+4 more)

### Community 14 - "RCA Agent"
Cohesion: 0.16
Nodes (10): RcaAgent, RcaState, build_rca_graph(), correlate(), draft(), gather(), _pct(), _stage_p95() (+2 more)

### Community 15 - "Ops Scripts (ask, debug, ingest)"
Cohesion: 0.18
Nodes (5): QueryEngine, main(), main(), main(), run()

### Community 17 - "Redis & Semantic Cache"
Cohesion: 0.17
Nodes (6): SemanticCache, get_redis(), backend(), snapshot_version(), test_semantic_cache_threshold_and_tenant_isolation(), _unit()

### Community 2 - "Config, KPIs & API Routes"
Cohesion: 0.06
Nodes (36): IngestState, Extraction, RawTriple, Chunk, Triple, build(), latest_snapshot(), write_snapshot() (+28 more)

### Community 20 - "Subgraph Retriever & Token Baseline"
Cohesion: 0.19
Nodes (6): SubgraphCache, baseline_tokens(), triple_line(), multi_hop_subgraph_retriever(), retrieve(), test_subgraph_cache_roundtrip()

### Community 21 - "Settings & Hyperparameters"
Cohesion: 0.20
Nodes (4): Settings, update_hyperparameters(), put_config(), test_hyperparameter_validation()

### Community 23 - "McpHub Client"
Cohesion: 0.22
Nodes (4): McpHub, run(), test_mcp_stdio_roundtrip_and_inproc_fallback(), run()

### Community 24 - "Community Detection"
Cohesion: 0.27
Nodes (5): Summary, build_nx(), summarise(), centrality(), detect()

### Community 4 - "Chunking & MCP Terminology"
Cohesion: 0.08
Nodes (36): Block, Document, load_docx(), load_fhir(), load_markdown(), load_pdf(), build(), get_resolver() (+28 more)

### Community 5 - "OpenTelemetry Setup & Receiver"
Cohesion: 0.06
Nodes (30): ChatIn, FileMetricExporter, FileSpanExporter, ask(), cache_clear(), chat(), gen(), citation() (+22 more)

### Community 7 - "Graph Store, Chroma & Ingestion"
Cohesion: 0.07
Nodes (8): GraphStore, VectorStore, persist(), test_graph_has_typed_edges_and_bidirectional_pointers(), test_read_only_cypher(), test_semantic_entry_point_finds_entity(), test_tenant_partitioning_in_graph_and_vectors(), test_three_embedding_levels_present()

### Community 8 - "Query Graph & CO-STAR Prompt"
Cohesion: 0.10
Nodes (28): QState, get_embedder(), _hub(), user_message(), after_cache(), after_guard(), build_query_graph(), cache_lookup() (+20 more)

### Community 25 - "Pruning & Phase-2 Tests"
Cohesion: 0.27
Nodes (7): fake_redis(), dedupe(), prune(), score(), _edge(), test_prune_top_k_per_seed_and_dedupe(), test_split_claims_groups_uncited_sentences_with_next_citation()

### Community 18 - "MCP Graph Store Server"
Cohesion: 0.15
Nodes (10): build(), _store(), get_chunks(), get_entities(), get_entity(), get_neighbors(), run_cypher(), traverse_subgraph() (+2 more)

### Community 10 - "Synthetic Corpus Generator"
Cohesion: 0.17
Nodes (15): _by(), ddi_matrix(), drug_label(), fhir_bundle(), formulary(), guideline(), hipaa_text(), main() (+7 more)

### Community 12 - "Red-Team Guard"
Cohesion: 0.11
Nodes (9): guard(), _other_tenants(), refusal_text(), variants(), phi_redaction_scrubber(), scrub(), test_guard_allows_legit_and_redacts_phi(), test_guard_blocks() (+1 more)

### Community 16 - "Citation Verifier"
Cohesion: 0.18
Nodes (9): citation_verifier(), repair(), _resolve_source(), _sentences(), _source_text(), split_claims(), verify(), test_repair_attaches_existing_sources_to_uncited_summary() (+1 more)

### Community 19 - "k6 Stress Test"
Cohesion: 0.11
Nodes (13): blocked, errors, hits, lat_hit, lat_miss, options, POOL, S (+5 more)

### Community 22 - "TypeScript Config"
Cohesion: 0.14
Nodes (13): compilerOptions, isolatedModules, jsx, lib, module, moduleResolution, noEmit, resolveJsonModule (+5 more)

### Community 29 - "Load-Mode Script"
Cohesion: 0.29
Nodes (6): CACHE_MOCK_ANSWERS, EMBED_THREADS, MCP_MODE, MOCK_LLM, start_load_mode.sh script, WORKERS

### Community 6 - "Frontend Dependencies"
Cohesion: 0.05
Nodes (52): dependencies, d3-force-3d@^3.0.8, lucide-react@^1.88.0, @opentelemetry/api@1.9, @opentelemetry/context-zone@^2.12.1, @opentelemetry/exporter-trace-otlp-http@^0.223.2, @opentelemetry/instrumentation@^0.223.2, @opentelemetry/instrumentation-fetch@^0.223.2 (+44 more)

### Community 3 - "Architecture Docs & Design Decisions"
Cohesion: 0.05
Nodes (60): Deterministic citation verifier, CO-STAR synthesis prompt, Entity normalisation (aliases), Guard node (Red Team layer 1), Ingestion 6-step pipeline, Three MCP servers, Observability agent, OpenTelemetry observability (+52 more)

### Community 9 - "PwC Case-Study Requirements"
Cohesion: 0.05
Nodes (62): Observability Agent, RCA Agent, Red Teaming Agent, SRE Agent, Circuit breaker and fallback model routing, Mandatory inline source citations, CO-STAR system prompt, Codebase graph indexing (Graphify / AST map) (+54 more)

## Knowledge Gaps
- **34 isolated node(s):** `CACHE_MOCK_ANSWERS`, `EMBED_THREADS`, `MCP_MODE`, `MOCK_LLM`, `WORKERS` (+29 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 290 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **18 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `get_settings()` connect `Config, KPIs & API Routes` to `Observability Agent & API App`, `Chunking & MCP Terminology`, `OpenTelemetry Setup & Receiver`, `Graph Store, Chroma & Ingestion`, `Query Graph & CO-STAR Prompt`, `Synthetic Corpus Generator`, `MCP Hub & Red-Team Holdout`, `LLM Judge`, `RCA Agent`, `Ops Scripts (ask, debug, ingest)`, `Redis & Semantic Cache`, `Subgraph Retriever & Token Baseline`, `Settings & Hyperparameters`, `Community Detection`, `Query Embedder (LRU, batching)`, `Embedder Module`?**
  _High betweenness centrality (0.102) - this node is a cross-community bridge._
- **Are the 2 inferred relationships involving `McpHub` (e.g. with `_hub()` and `QueryEngine`) actually correct?**
  _`McpHub` has 2 INFERRED edges - model-reasoned connections that need verification._
- **What connects `CACHE_MOCK_ANSWERS`, `EMBED_THREADS`, `MCP_MODE` to the rest of the system?**
  _34 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `Frontend API & App Shell` be split into smaller, more focused modules?**
  _Cohesion score 0.06217858812529219 - nodes in this community are weakly interconnected._
- **Why does `Architecture Doc` connect `Architecture Docs & Design Decisions` to `Config, KPIs & API Routes`, `Chunking & MCP Terminology`, `Graph Store, Chroma & Ingestion`, `Query Graph & CO-STAR Prompt`, `Pruning & Phase-2 Tests`, `Embedder Module`?**
  _High betweenness centrality (0.085) - this node is a cross-community bridge._
- **Should `Observability Agent & API App` be split into smaller, more focused modules?**
  _Cohesion score 0.053069420539300055 - nodes in this community are weakly interconnected._
- **Should `Config, KPIs & API Routes` be split into smaller, more focused modules?**
  _Cohesion score 0.05960755275823769 - nodes in this community are weakly interconnected._