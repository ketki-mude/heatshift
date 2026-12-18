# syntax=docker/dockerfile:1
# HeatShift API: read-only JSON over the committed results/ (no data pipeline, no API keys).
# Build from the repository root:  docker build -f docker/api.Dockerfile -t heatshift-api .
# Base images are pinned by digest; update the tag and digest together.

FROM ghcr.io/astral-sh/uv:0.13.14@sha256:c27ad011934a5ce853963fef628d402706dac38f6621bf9ccdae416e8fb225e8 AS uv

FROM python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS build
COPY --from=uv /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
# Dependencies first (cached layer), then the package itself, non-editable.
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-install-project
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-editable

FROM python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
RUN useradd --system --uid 10001 --no-create-home heatshift
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY config ./config
COPY results ./results
ENV PATH="/app/.venv/bin:$PATH" \
    HEATSHIFT_RESULTS_DIR=/app/results \
    HEATSHIFT_CONFIG_DIR=/app/config \
    HEATSHIFT_UI_DIR=/app/ui-dist \
    HOST=0.0.0.0 \
    PORT=8000 \
    PYTHONUNBUFFERED=1
USER heatshift
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/api/health', timeout=2)"
CMD ["python", "-m", "heatshift.api"]
