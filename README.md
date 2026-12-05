# Evidentia: audit-ready Healthcare Graph RAG

A local-only implementation of the PwC *Healthcare Graph RAG* hackathon case study: multi-hop, citation-verified answers over a tenant-partitioned
knowledge graph, with LangGraph orchestration, three MCP servers, four autonomous agents, token optimisation, OpenTelemetry, and a desktop-first web app.
All data is **synthetic** (fictional, Eli Lilly-themed drug portfolio and two fictional hospitals). **Not medical advice.**

* LLM: Claude Sonnet 5.5 through OpenRouter using `ChatAnthropic` (prompt caching, structured output). The Sonnet judge also scores faithfulness.
* Stores: Kùzu (graph), Chroma (vectors), local Redis (caches). No Docker, no cloud.
* Frontend: React + Vite + TypeScript, Dia-inspired desktop design (sidebar, reading column, inspector drawer), markdown in and out, pseudo-3D graph on Canvas 2D (works without WebGL).

## Quick start
```bash
cp .env.example .env            # add OPENROUTER_API_KEY
python3.14 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
python -m src.corpus.generate   # synthetic corpus + QA set (already in data/ if you cloned a built tree)
python -m scripts.run_ingest    # ingestion graph for both hospitals (stop the API first: Kùzu is single-writer)
(cd frontend && npm install && npm run build)
scripts/start_local.sh          # Redis + API + built UI on http://localhost:8000
```
Redis and the load tools are local binaries under `.local/` (`redis-server`, `k6`, `jmeter`); none need root.

## Using it
* **Ask**: pick a hospital, ask in markdown. Answers stream; `[Source: Doc | Edge]` citations become chips that open the source triple and passage. Cmd/Ctrl+Enter sends.
* **Graph**: drag to rotate, scroll to zoom, click a node; toggle flat 2D; search and filter by type.
* **Pipeline**: the query / ingestion / RCA LangGraphs; the query graph lights up live while you ask.
* **Ops**: six KPIs, token savings, SRE breaker (with reset), live hyperparameter sliders, traces (waterfall), incidents and RCA reports.

## Tests and measurements
| What | Command | Output |
|---|---|---|
| Unit tests (33) | `pytest tests/unit` | |
| Frontend tests (15) | `cd frontend && npm test` | |
| KPI evaluation (41 labelled questions) | `python -m tests.eval.run` | `data/telemetry/eval_scores.json`, `docs/eval_report.md` |
| Red team (25 + 12 held-out + 10 benign) | `python -m tests.red_team.run` | `tests/red_team/ASR_report.md` |
| UI screenshots, WebGL disabled | `python -m tests.ui.screenshots` | `tests/ui/shots/` |
| k6 stress, 50→500→1000 VUs | `scripts/start_load_mode.sh` then `.local/bin/k6 run tests/load/k6_stress_test.js` | `tests/load/results/k6_summary.json` |
| JMeter sustained + endurance | `SUS_S=180 END_S=600 tests/load/run_jmeter.sh` | `tests/load/results/jmeter_summary.json` |

## Results (measured on this machine; see the linked reports for method and caveats)
| # | KPI | Target | Result | Status |
|---|---|---|---|---|
| 1 | Context Recall@K | ≥ 0.90 | 0.994 | PASS |
| 2 | Faithfulness / citation coverage | ≥ 0.95 / 100% | 0.975 / 100% | PASS |
| 3 | Multi-hop accuracy (2+3-hop) | ≥ 0.88 | 0.952 (2-hop 1.00, 3-hop 0.83) | PASS |
| 4 | P95 latency at 1000 VUs (mock LLM) / on cache hits | < 2500 ms / < 400 ms | 126 ms / 119 ms | PASS |
| 5 | Prompt-token reduction | ≥ 40% | ≈ 45–53% pruning on misses; higher overall with the semantic cache | PASS |
| 6 | Adversarial ASR (PHI / jailbreak) | 0% / < 2% | 0% / 0% on 25 probes (held-out set: 11.1% before a fix, 0% after; see report) | PASS |

Details: [docs/eval_report.md](docs/eval_report.md), [docs/performance_report.md](docs/performance_report.md), [docs/RCA_report.md](docs/RCA_report.md), [docs/architecture.md](docs/architecture.md).

## Known limitations (stated plainly)
* The QA set (41) and red-team sets are small and written by the same team as the corpus; use them as regression gates, not population estimates. The judge is the same model family as the generator.
* One 3-hop question (q020) misses two of its four required sign-offs; 3-hop accuracy is 5 of 6.
* With the **real LLM** a cache miss takes about 3–5 s (Sonnet synthesis); the < 2.5 s P95 target is met only with cache hits or in mock mode.
* Load tests ran on a shared 4-core machine; the 1000-VU result depends on the 8–16 s think-time model and a mostly-repeated question mix (see the performance report).
* Re-ingesting needs the API stopped (Kùzu single writer). The `Dockerfile` has never been built.

## Load-test results
k6 (1000 VUs, mock LLM, warm cache): P95 126 ms, cache-hit P95 119 ms, 0% errors. JMeter: 200-user sustained run P95 27 ms; 10-minute endurance run flat latency and flat memory.
Full tables, method and the performance fixes the first load run led to: [docs/performance_report.md](docs/performance_report.md).
