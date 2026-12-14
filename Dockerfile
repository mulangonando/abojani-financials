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

# TabPFN weights (tracked via Git LFS on the archive branch). On the `main`
# archive branch these are the real ~836 MB files; on the slimmed `deploy`
# branch only a .gitkeep remains, so this copies an (almost) empty dir. Either
# way the entrypoint below seeds/loads from the persistent disk.
COPY pretrained_weights/ ./pretrained_weights/

EXPOSE 8000

# Entrypoint: if a weights path is configured and the disk copy is missing, seed
# it once from any baked-in weights (first deploy on a branch that still carries
# them). On later/slim deploys the disk file already exists, so nothing copies
# and no weights need to be in the image. Then start the server.
# One worker keeps the (torch-heavy) memory bounded; long timeout covers TabPFN.
CMD if [ -n "$ABOJANI_TABPFN_WEIGHTS" ] && [ ! -f "$ABOJANI_TABPFN_WEIGHTS" ]; then \
      mkdir -p "$(dirname "$ABOJANI_TABPFN_WEIGHTS")"; \
      for f in pretrained_weights/TabPFN/*.safetensors; do \
        [ -f "$f" ] && cp "$f" "$ABOJANI_TABPFN_WEIGHTS" && echo "seeded TabPFN weights -> $ABOJANI_TABPFN_WEIGHTS"; \
      done; \
    fi; \
    exec gunicorn --bind "0.0.0.0:${PORT:-8000}" --workers 1 --threads 4 --timeout 180 "abojani_insight.app:create_app()"
