#!/usr/bin/env bash
# Starts Redis (local build), then the API (which also serves the built frontend and the OTLP receiver).
# Usage: scripts/start_local.sh            # real LLM
#        MOCK_LLM=true MCP_MODE=inproc WORKERS=4 scripts/start_local.sh   # load-test mode
set -euo pipefail
cd "$(dirname "$0")/.."
PORT="${PORT:-8000}"
if ! .local/bin/redis-cli -p 6399 ping >/dev/null 2>&1; then
  .local/bin/redis-server --port 6399 --save "" --appendonly no --daemonize yes --logfile data/redis.log >/dev/null
  echo "redis started on :6399"
fi
mkdir -p data/telemetry
export PORT
exec .venv/bin/uvicorn src.api.app:app --host 127.0.0.1 --port "$PORT" --workers "${WORKERS:-1}" --log-level warning
