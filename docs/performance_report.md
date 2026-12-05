# Performance and load-test report

Machine: 4 CPU cores shared by the API workers, Redis, k6/JMeter and the ONNX embedder. Load tests run with `MOCK_LLM=true`
(`scripts/start_load_mode.sh`), so they measure the platform (guard, embedding, cache, graph retrieval, verification, telemetry) and not the
OpenRouter provider. With the real LLM, a cache *miss* adds 3–5 s of Sonnet synthesis; cache hits are unaffected.

## What the first load run showed (and the RCA agent said)
First capacity run, 1 worker, 200 VUs: **≈ 9 requests/s, median 9.5 s, P95 19 s**. The SRE agent opened the breaker (`in-flight 105 ≥ 96`) and the RCA agent
([RCA-INC-20261205-110948-f49c](rca/RCA-INC-20261205-110948-f49c.md)) ranked *capacity saturation* first and *embedding CPU contention* second, recommending an
embedding cache, an explicit embedder thread budget and more workers. Profiling confirmed it and found a larger cause the report could not see:

| Finding | Cost | Fix |
|---|---|---|
| A Chroma `PersistentClient` and collection wrappers were rebuilt on **every request** | ≈ 190 ms CPU per request | process-wide shared client/collections (`src/indexing/vector_store.py`) |
| Query embedding serialised behind one lock, no reuse | 85 ms per call, queueing under load | async LRU (4096) + in-flight de-duplication + micro-batching (`aembed_query`) |
| Each semantic-cache lookup downloaded and re-stacked all cached vectors; snapshot version = directory scan per key | O(cache size) per request | in-process matrix keyed by a Redis version counter; 5 s memoised snapshot id |
| ONNX thread oversubscription with several workers | contention | `EMBED_THREADS` per worker |

Sequential cost of a unique (cache-miss) query went from **323 ms to 138 ms**, of which ≈ 85 ms is the bge ONNX forward pass itself. A repeated question costs ≈ 9 ms.
That embedding forward pass is the hard floor for never-seen questions on this CPU: raw capacity measured about 26 requests/s with 30% never-seen questions regardless of worker count.

## k6 staged stress test (`tests/load/k6_stress_test.js`, results in `tests/load/results/k6_summary.json`)
Stages 50 → 500 → 1000 VUs (30 s each, hold at each level), 8–16 s user think time (≈ 80 requests/s offered at peak), a warmed deployment, 10% never-seen questions drawn from a pool of 140.

| Metric | Result | Target | Status |
|---|---|---|---|
| Peak VUs reached | 1000 | 1000 | reached |
| P95 end-to-end latency | 126 ms | < 2500 ms | PASS |
| P95 on semantic-cache hits (98.3% of requests) | 119 ms | < 400 ms | PASS |
| P95 on cache misses (137 requests) | 219 ms | n/a | informational |
| Error rate | 0% | < 1% | PASS |

Honest limits: the think-time model matters. 1000 VUs at 12 s think time is ≈ 80 rps, which this machine serves comfortably because most traffic hits the cache; a
workload of mostly never-seen questions at the same VU count would exceed the ≈ 8–10 unique queries/s the 4-core embedder can sustain, and the SRE breaker would shed load (as
it did in the first run). The first full-ramp attempt of this script, where my "unique" questions were only numeric suffixes that still scored ≥ 0.94 cosine, therefore overstated
misses as hits; the pool of genuinely different questions fixed that.

## JMeter sustained + endurance (`tests/load/jmeter_plan.jmx`, results in `tests/load/results/jmeter_summary.json`)
Same server and mock-LLM mode, warm cache, 140 + 40 question pool drawn at random.

| Group | Users | Duration | Samples | Throughput | P50 / P95 / P99 | Errors | Drift (last third vs first third P95) |
|---|---|---|---|---|---|---|---|
| Sustained | 200 | 174 s | 4,607 | 26.4 req/s | 12 / 27 / 49 ms | 0% | −3.6% |
| Endurance (soak) | 60 | 596 s | 6,975 | 11.7 req/s | 12 / 18 / 28 ms | 0% | −5.3% |

API memory (sum of both workers) was flat: 2,061 MB at start, 2,060 MB at end, 2,068 MB peak. No latency drift and no leak was observed.

Limits: the "endurance" run here is 10 minutes, scaled down so it could run during development; the plan accepts `END_S=7200` (or more) for a real soak. Latencies are low because
about 98% of requests are served by the semantic cache, as in the k6 run. The roughly 2 GB resident figure is two worker processes each holding the ONNX embedder, Chroma and the graph snapshots.
