#!/usr/bin/env bash
# API in load-test mode: no LLM calls (MOCK_LLM), in-process MCP, mock answers allowed into the semantic cache,
# multiple workers sharing local Redis. Usage: WORKERS=2 EMBED_THREADS=2 scripts/start_load_mode.sh
set -euo pipefail
cd "$(dirname "$0")/.."
.local/bin/redis-cli -p 6399 ping >/dev/null 2>&1 || .local/bin/redis-server --port 6399 --save "" --appendonly no --daemonize yes --logfile data/redis.log >/dev/null
.local/bin/redis-cli -p 6399 flushall >/dev/null   # never mix mock answers with real cached answers
export MOCK_LLM=true MCP_MODE=inproc CACHE_MOCK_ANSWERS=true WORKERS="${WORKERS:-2}" EMBED_THREADS="${EMBED_THREADS:-2}"
exec scripts/start_local.sh
