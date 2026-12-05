# ==========================================================================================================
# UNTESTED DELIVERABLE.  The case study lists a container image / cloud deployment.  We do not have an Azure
# account available to execute or deploy the project, and Docker is not installed on the development machine,
# so this file has NEVER been built or run.  The supported, tested way to run the system is
# `scripts/start_local.sh` (see README.md).  The file is kept so the project can be containerised later.
#
# Expected usage (untested):
#   docker build -t evidentia .
#   docker run -p 8000:8000 --env-file .env -e REDIS_URL=redis://host.docker.internal:6379/0 \
#          -v "$PWD/data:/app/data" evidentia
# The ./data volume must contain the ingested stores (run `python -m scripts.run_ingest` first); Redis is external
# (falls back to an in-process fakeredis when unreachable, which is fine for a single container).
# ==========================================================================================================

# ---- stage 1: build the frontend
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---- stage 2: API + built frontend
FROM python:3.14-slim AS app
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install -r requirements.txt
COPY src ./src
COPY scripts ./scripts
COPY --from=web /web/dist ./frontend/dist
ENV PORT=8000 MCP_MODE=stdio
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request,sys; urllib.request.urlopen('http://127.0.0.1:8000/api/healthz', timeout=4)" || exit 1
CMD ["sh", "-c", "uvicorn src.api.app:app --host 0.0.0.0 --port ${PORT}"]
