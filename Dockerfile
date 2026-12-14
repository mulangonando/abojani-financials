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

# The prebuilt read-only SQLite database, the prebuilt feature matrix (so the
# app never rebuilds it from ~120k daily rows at request time), and the SPA.
COPY data/abojani.db ./data/abojani.db
COPY data/feature_matrix.pkl ./data/feature_matrix.pkl
COPY --from=ui /ui/dist ./ui/dist

EXPOSE 8000

# One worker + 2 threads keeps peak memory bounded on the free 512 MB instance
# (each in-flight request can build the ~150 MB feature matrix). Timeout covers
# the walk-forward backtests. TabPFN/statsmodels/lightgbm are excluded from this
# image (pyproject `heavy` group) so the engine omits them and uses the rest.
CMD exec gunicorn --bind "0.0.0.0:${PORT:-8000}" --workers 1 --threads 2 --timeout 180 "abojani_insight.app:create_app()"
