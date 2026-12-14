# syntax=docker/dockerfile:1

# ---------------------------------------------------------------------------
# Stage 1 — build the React/Vite SPA. The API base and (optional) key are
# baked in at build time. VITE_API_BASE="" makes the client call the API on
# the same origin (the combined service), so no CORS and no dev proxy needed.
# ---------------------------------------------------------------------------
FROM node:20-slim AS ui
WORKDIR /ui
COPY ui/package.json ui/package-lock.json ./
RUN npm ci
COPY ui/ ./
ARG VITE_API_BASE=""
ARG VITE_API_KEY=""
ENV VITE_API_BASE=$VITE_API_BASE \
    VITE_API_KEY=$VITE_API_KEY
RUN npm run build

# ---------------------------------------------------------------------------
# Stage 2 — Python API. Installs deps (incl. torch for TabPFN) into the system
# interpreter, copies the app + the prebuilt DB, and the SPA bundle from above.
# ---------------------------------------------------------------------------
FROM python:3.11-slim AS app

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    POETRY_VERSION=1.8.5 \
    POETRY_VIRTUALENVS_CREATE=false \
    POETRY_NO_INTERACTION=1

WORKDIR /app

# libgomp1 is needed by LightGBM's native extension at runtime.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && pip install "poetry==$POETRY_VERSION"

# Dependency layer (cached until pyproject/lock change).
COPY pyproject.toml poetry.lock README.md ./
COPY src/ ./src/
RUN poetry install --only main

# The prebuilt read-only SQLite database and the compiled SPA.
COPY data/abojani.db ./data/abojani.db
COPY --from=ui /ui/dist ./ui/dist

EXPOSE 8000

# One worker keeps memory bounded for the free 512 MB instance; threads cover
# concurrent requests, and the timeout covers the walk-forward backtests.
# (TabPFN is excluded from this image — see pyproject `heavy` group — so there's
# no torch/weights to load; the engine simply omits it and uses the rest.)
CMD exec gunicorn --bind "0.0.0.0:${PORT:-8000}" --workers 1 --threads 4 --timeout 180 "abojani_insight.app:create_app()"
