# syntax=docker/dockerfile:1
# One image, two services (api and ui): docker-compose.yml picks the start command.
ARG PYTHON_VERSION=3.14

# ---------- build stage: install locked dependencies into /app/.venv ----------
FROM python:${PYTHON_VERSION}-slim AS builder

# uv from its official image (pin a version here if you want fully reproducible builds)
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PYTHON_PREFERENCE=only-system

WORKDIR /app

# Dependencies first: this layer is cached until pyproject.toml or uv.lock change
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

# Then the project itself
COPY README.md ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

# ---------- runtime stage ----------
FROM python:${PYTHON_VERSION}-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app/src \
    PATH="/app/.venv/bin:$PATH" \
    ARA_DB_PATH=/app/data/ara_database.db \
    STREAMLIT_SERVER_HEADLESS=true \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false

# Run as an unprivileged user
RUN groupadd --system app && useradd --system --gid app --create-home --home-dir /home/app app

WORKDIR /app
COPY --from=builder --chown=app:app /app/.venv /app/.venv
COPY --chown=app:app src ./src
COPY --chown=app:app ui ./ui

# The SQLite file (plus its -wal/-shm files) lives here. Creating it owned by `app`
# before the VOLUME line makes Docker give a new named volume the same ownership.
RUN mkdir -p /app/data && chown app:app /app/data
VOLUME ["/app/data"]

USER app
EXPOSE 8000 8501

# Default: the API. Keep ONE worker: run state is held in memory.
CMD ["python", "-m", "research_agent.api"]