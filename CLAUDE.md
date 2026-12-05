# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is
Evidentia: a local-only implementation of the PwC "Healthcare Graph RAG" hackathon case study (spec: `docs/PwC Healthcare Graph RAG Hackathon Case Study.pdf`). Multi-hop, citation-verified answers over a tenant-partitioned knowledge graph (two fictional hospitals, `hospital_a` / `hospital_b`, all data synthetic). Azure/Cosmos/Blob are intentionally out of scope; Kùzu + Chroma + local Redis stand in. `README.md` and `docs/architecture.md` hold the KPI results and the full architecture diagram.

## Commands
```bash
# setup (Python 3.14 venv in .venv; Redis/k6/JMeter are local binaries under .local/)
cp .env.example .env                       # needs OPENROUTER_API_KEY (or MOCK_LLM=true)
pip install -r requirements.txt
python -m src.corpus.generate              # synthetic corpus + data/qa_set.json
python -m scripts.run_ingest               # build graph+vectors; API must be STOPPED (Kùzu is single-writer)
scripts/start_local.sh                     # Redis (:6399) + API + built UI on :8000
scripts/start_load_mode.sh                 # MOCK_LLM, in-process MCP, multiple workers (for k6/JMeter)

python scripts/ask.py hospital_a "question" [--no-cache] [--mode inproc]   # query graph from the CLI

pytest tests/unit                          # 33 unit tests (pytest.ini sets pythonpath=. and testpaths)
pytest tests/unit/test_x.py::test_name     # single test
python -m tests.eval.run                   # 41-question KPI eval -> data/telemetry/eval_scores.json, docs/eval_report.md
python -m tests.red_team.run               # 25-probe ASR suite -> tests/red_team/ASR_report.md
python -m tests.ui.screenshots [--quick]   # Playwright UI pass; needs the API running on :8000

cd frontend && npm install
npm run dev                                # Vite on :5173, proxies /api and /otlp to :8000
npm run build                              # tsc --noEmit + vite build -> frontend/dist (served by FastAPI)
npm test                                   # vitest (tests/lib.test.ts); single: npx vitest run -t "name"
```
After changing frontend code, run `npm run build`: the API serves `frontend/dist`, not the dev server. After changing backend code, restart the API (`uvicorn src.api.app:app`, no auto-reload in `start_local.sh`).

## Architecture (needs several files to see)
- **Two LangGraph StateGraphs**: ingestion (`src/graph/ingestion_graph.py`: load → chunk → extract → validate → build_graph → embed_index → persist) and a cyclic query graph (`src/graph/query_graph.py`: guard → cache_lookup → entry_points → retrieve → synthesize → verify → widen/resynthesize → finalize → observe). A third small graph is the RCA agent (`src/agents/rca.py`). `GET /api/dag` introspects all three, and the Pipeline tab renders them.
- **Tenant isolation is a hard rule**: every API call carries `X-Tenant-Id`; Kùzu, Chroma, Redis cache keys and snapshots are all filtered/partitioned by tenant. The frontend sends it from `api.ts`.
- **Three MCP servers** (`src/mcp_servers/`: terminology, graph, telemetry) are spawned over stdio via `hub.py`; `MCP_MODE=inproc` calls them directly (load tests). The graph server is read-only; ingestion writes Kùzu directly.
- **Agents** (`src/agents/`): `red_team` is the pre-retrieval guard; `observability` runs async after each query (and a Sonnet judge on a 25% sample); `sre` runs a background loop (every 2 s) over a 60 s window and mutates the shared runtime state in `runtime.py` (breaker, `max_hops_cap`, fallback model); every non-info SRE incident triggers `rca`, which writes `docs/rca/RCA-<incident>.md` and regenerates `docs/RCA_report.md`. `SreAgent.simulate()` injects synthetic signals for drills (`POST /api/sre/simulate`); `POST /api/rca/run` forces an RCA past its 60 s cooldown.
- **Hyperparameters** (the spec's six) live in `src/config.py` with spec defaults and are editable at runtime via `PUT /api/config` (Ops → Tuning). Changing chunk size/overlap only affects the next ingestion.
- **Telemetry** is self-hosted OpenTelemetry: the browser (`frontend/src/otel.ts`) and API export OTLP/JSON to the API's own `/otlp/v1/*` receiver (`src/telemetry/receiver.py`), stored as JSONL under `data/telemetry/` (`queries.jsonl`, `spans.jsonl`, `metrics.jsonl`, `incidents.jsonl`, `rca.jsonl`). `/api/kpis` (`telemetry/kpis.py`) merges live data with eval/red-team/load result files; KPIs without a measurement show "unknown". The SRE P95 threshold is 20 s with the real LLM and 2.5 s with `MOCK_LLM` (override: `SRE_P95_MS`).
- **Answers cite** `[Source: Doc_ID | Edge_ID/Chunk_ID]`; the frontend turns these into clickable chips (`lib/citations.ts`) that open `/api/citation`. A deterministic verifier (`src/tools/citations.py`) checks every claim before an answer is returned or cached.
- **LLM**: Claude Sonnet 5.5 through OpenRouter via `ChatAnthropic` (`src/llm.py`); reasoning is mandatory on this model, so real cache misses take ~3–5 s.

## Frontend (`frontend/`, React 18 + Vite + TS, no router)
- Desktop-first, Dia-style shell: `App.tsx` holds the sidebar, tenant switcher, theme and Ctrl/Cmd+1–5 tab shortcuts; the Chat tab stays mounted (hidden) to keep history, other tabs mount on demand. The inspector drawer is the `Sheet` component in `components/ui.tsx`.
- Tabs: Ask (SSE via `streamChat` in `api.ts`), Graph (pseudo-3D Canvas 2D, no WebGL), Pipeline (React Flow, left-to-right; first sub-view is a static "6-step RAG" mapping of the spec), Telemetry (hand-written SVG charts in `components/charts.tsx`, polls every 2 s on a sliding time window), Ops (sub-sections: Quality, SRE, Incidents & RCA, Tuning, Traces).
- Charts use `--c1..--c4` CSS tokens (validated categorical palette); all colours come from CSS variables in `styles.css` with light/dark variants.
- `tests/ui/screenshots.py` locates elements by aria-label/role/class names (`.msg-meta`, `a.chip`, `.sheet`, "Send", "Done", tab names); keep those stable when editing UI.

## Gotchas
- Kùzu allows one writer: stop the API before `run_ingest`.
- `.env` holds the API key and must never be committed; the directory is not a git repo yet. `graphify-out/` is a generated code knowledge graph (use `/graphify`), not source.
- The `Dockerfile` has never been built. Reports in `docs/` and `tests/*/results*` are generated; regenerate via the commands above rather than hand-editing.
