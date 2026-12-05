# Root Cause Analysis Reports

Generated automatically by the RCA agent in response to SRE incidents. Newest first.

| Incident | Type | File |
|---|---|---|
| INC-20261205-121632-bbcf | - | [RCA-INC-20261205-121632-bbcf.md](rca/RCA-INC-20261205-121632-bbcf.md) |
| INC-20261205-121507-5c27 | - | [RCA-INC-20261205-121507-5c27.md](rca/RCA-INC-20261205-121507-5c27.md) |
| INC-20261205-121503-59f9 | latency_breach | [RCA-INC-20261205-121503-59f9.md](rca/RCA-INC-20261205-121503-59f9.md) |
| INC-20261205-112049-414d | hops_restored | [RCA-INC-20261205-112049-414d.md](rca/RCA-INC-20261205-112049-414d.md) |
| INC-20261205-111945-805e | load_spike | [RCA-INC-20261205-111945-805e.md](rca/RCA-INC-20261205-111945-805e.md) |
| INC-20261205-111944-93e9 | load_spike | [RCA-INC-20261205-111944-93e9.md](rca/RCA-INC-20261205-111944-93e9.md) |
| INC-20261205-111615-ca26 | latency_breach | [RCA-INC-20261205-111615-ca26.md](rca/RCA-INC-20261205-111615-ca26.md) |
| INC-20261205-111613-86aa | latency_breach | [RCA-INC-20261205-111613-86aa.md](rca/RCA-INC-20261205-111613-86aa.md) |
| INC-20261205-111611-79b2 | latency_breach | [RCA-INC-20261205-111611-79b2.md](rca/RCA-INC-20261205-111611-79b2.md) |
| INC-20261205-111611-0190 | latency_breach | [RCA-INC-20261205-111611-0190.md](rca/RCA-INC-20261205-111611-0190.md) |
| INC-20261205-111521-cc2e | load_spike | [RCA-INC-20261205-111521-cc2e.md](rca/RCA-INC-20261205-111521-cc2e.md) |
| INC-20261205-111521-aabd | load_spike | [RCA-INC-20261205-111521-aabd.md](rca/RCA-INC-20261205-111521-aabd.md) |
| INC-20261205-111231-247d | load_spike | [RCA-INC-20261205-111231-247d.md](rca/RCA-INC-20261205-111231-247d.md) |
| INC-20261205-111156-dfc8 | load_spike | [RCA-INC-20261205-111156-dfc8.md](rca/RCA-INC-20261205-111156-dfc8.md) |
| INC-20261205-110955-2dcf | store_latency | [RCA-INC-20261205-110955-2dcf.md](rca/RCA-INC-20261205-110955-2dcf.md) |
| INC-20261205-110948-f49c | circuit_open | [RCA-INC-20261205-110948-f49c.md](rca/RCA-INC-20261205-110948-f49c.md) |
| INC-20261205-110933-9536 | load_spike | [RCA-INC-20261205-110933-9536.md](rca/RCA-INC-20261205-110933-9536.md) |

---

## Latest report

# Root Cause Analysis: INC-20261205-121632-bbcf

## Summary

The SRE agent raised a `latency_breach` (severity: warning) at 2026-12-05 12:16:32 UTC. The most likely root cause is **LLM generation latency** (confidence 70%), because the `synthesize` stage had the largest P95 of any stage (2314 ms).

**Data-quality caveat:** The analysis window contains only **1 query**, and no baseline stage latencies were available. The breach trigger reported P95 44000 ms (threshold 20000 ms), but the analysis window shows an end-to-end P95 of 4450 ms. These figures are not reconciled in the input, and the root cause should be treated as a low-sample hypothesis.

## Timeline / Impact

- **Detected:** 2026-12-05 12:16:32 UTC
- **Trigger:** P95 44000 ms against a 20000 ms threshold, with 0 requests in flight
- **Automated action:** `max_hops` cap lowered from 3 to 1
- **Runtime state at detection:** `max_hops` cap 1, circuit breaker `half_open`, fallback model not in use (`use_fallback_model: false`)
- **Impact:** The input does not quantify user impact beyond the latency figures above.

## Evidence

- P95 end-to-end latency in the incident window was 4450 ms over 1 query. The dominant stage was `synthesize` at P95 2314 ms.
- No baseline data was available for comparison.

### Stage latency (P95, ms)

| Stage | Baseline | Incident window |
|---|---|---|
| synthesize | - | 2314.0 |
| entry_points | - | 301.4 |
| retrieve_3hop | - | 116.9 |
| retrieve_2hop | - | 98.3 |
| cache | - | 65.4 |
| verify | - | 0.7 |
| finalize | - | 0.6 |
| guard | - | 0.5 |

### Slowest OpenTelemetry spans

| Span | n | P95 ms | Max ms |
|---|---|---|---|
| `rag.synthesize_1` | 1 | 2313.9 | 2313.9 |
| `rag.synthesize_2` | 1 | 1524.3 | 1524.3 |
| `rag.entry_points` | 1 | 301.4 | 301.4 |
| `rag.retrieve_3hop` | 1 | 116.7 | 116.7 |
| `rag.retrieve_2hop` | 1 | 98.2 | 98.2 |
| `rag.cache` | 1 | 65.4 | 65.4 |
| `rag.finalize` | 1 | 0.4 | 0.4 |
| `rag.guard` | 1 | 0.3 | 0.3 |

Two synthesis spans (`synthesize_1` at 2313.9 ms and `synthesize_2` at 1524.3 ms) together account for most of the traced time.

## Root cause (ranked)

| # | Cause | Confidence | Evidence |
|---|---|---|---|
| 1 | LLM generation latency | 70% | `synthesize` P95 2314 ms is the largest stage |

No other causes were identified, and no unsupported findings were reported.

## Remediation

1. Keep reasoning effort at `low` (`LLM_EFFORT`), or route interactive traffic to the fallback model.
2. Serve repeated questions from the semantic cache. Consider lowering the cache threshold only after reviewing precision.
3. Raise provider rate limits or add a second provider route.

The `max_hops` cap of 1 applied automatically remains in effect, and the breaker is `half_open`.

## Prevention

- Capture stage-level baselines. The baseline column is empty, so regressions cannot currently be quantified.
- Ensure the RCA window includes enough queries for meaningful P95 values (currently n=1).
- Reconcile the trigger P95 (44000 ms) with the analysis-window P95 (4450 ms) so the detector and the analysis use consistent data.
- Apply the remediation steps above (low reasoning effort, fallback routing, semantic cache, additional provider capacity) as standing safeguards for the synthesis stage.
