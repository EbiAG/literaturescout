# LiteratureScout in a container.
#
# Build from the repository root:
#   docker build -f docker/Dockerfile -t literaturescout .
#   docker build -f docker/Dockerfile --build-arg EXTRAS=local-embeddings -t literaturescout:local-embeddings .
#
# The language model and the embeddings are reached over the network (Ollama
# on the host, a sidecar, or a provider), so the image needs no GPU. CLI mode
# (claude / codex / gemini with a login) is not available in a container.

# ---- 1. frontend --------------------------------------------------------------
FROM node:22-alpine AS frontend
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
COPY docs/ /src/docs/
RUN npm run build

# ---- 2. backend ---------------------------------------------------------------
FROM python:3.12-slim AS app
ARG EXTRAS=""
ENV PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    HF_HUB_DISABLE_TELEMETRY=1 \
    LITERATURESCOUT_APP_CONFIG=/config/config.toml

# git for the optional autocommit job; curl for the health check
RUN apt-get update && apt-get install -y --no-install-recommends git curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

RUN useradd --create-home --uid 1000 scout
WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock backend/README.md* /app/backend/
WORKDIR /app/backend
# dependencies first (cached), then the project itself
RUN uv sync --frozen --no-dev --no-install-project $( [ -n "$EXTRAS" ] && echo "--extra $EXTRAS" )
COPY backend/ /app/backend/
RUN uv sync --frozen --no-dev $( [ -n "$EXTRAS" ] && echo "--extra $EXTRAS" )
COPY --from=frontend /src/frontend/dist /app/frontend/dist
COPY docker/config.docker.toml /app/docker/config.docker.toml
COPY docker/entrypoint.sh /app/docker/entrypoint.sh
RUN chmod +x /app/docker/entrypoint.sh && mkdir -p /config /data && chown -R scout:scout /app /config /data

USER scout
VOLUME ["/config", "/data"]
EXPOSE 14242
HEALTHCHECK --interval=60s --timeout=5s --start-period=20s CMD curl -fsS http://127.0.0.1:14242/api/health || exit 1
ENTRYPOINT ["/app/docker/entrypoint.sh"]
