# Abojani Insight — Technical Implementation (Engine + AI Services)

## Purpose
This document describes the technical implementation for Abojani Insight as a **Python-based analysis engine** that ingests macro/policy/FX/market/fundamentals data, builds features over time windows (including half-year windows), trains models (PyTorch), and serves **JSON outputs** via a lightweight HTTP API.

The UI (dashboards/reports/workflows) is intentionally a separate client application.

## High-Level Architecture
**Single-VM MVP (daily batch):**
1. Ingest (FX + policy documents/events + optional NSE EOD + half-year financials)
2. Normalize + store (raw snapshots + curated tables)
3. Build features (daily + half-year aggregates)
4. Train/backtest models (baseline → ML)
5. Publish outputs (JSON via API)

**Modular AI services (logical separation):**
- Policy/Event Structuring Service
- FX Signals + Forecast Service
- Company Half-Year P&L Forecast Service (core)
- (Future) Loan Demand Surge Forecast Service (bank use case)

In MVP these can run in the same codebase/process; later they can be split into separate services.

## Technology Stack
### Core (MVP)
- **Language:** Python 3.11+
- **API:** Flask (minimal) or FastAPI (typed + OpenAPI). MVP can start with Flask.
- **ML/Training:** PyTorch (with optional PyTorch Lightning for cleaner training loops)
- **Data:** pandas, numpy
- **Storage:** SQLite for MVP + Parquet for raw snapshots (via pyarrow)
- **Jobs:** cron (simple) or Prefect (if you want visibility/retries)
- **Config/secrets:** environment variables + `.env` (never commit secrets)
- **Packaging:** Poetry or pip-tools (choose one standard)

### Optional / Future
- **DB:** PostgreSQL
- **Cache/queue:** Redis
- **Tracking:** MLflow (local file store → remote later)
- **Containerization:** Docker / Docker Compose
- **Orchestration:** Kubernetes
- **Cloud:** object storage (S3/GCS/Azure Blob), managed Postgres, scheduled jobs

### Client/Visualization (separate application)
- **TypeScript** for SDK + client apps
- **three.js** optional for advanced 3D/graph visualizations (e.g., investment flows); otherwise use standard chart libraries

## Data Sources and Retrieval
### Global Macro Datasets (API-friendly)
Use reliable, public, programmatic datasets for macro indicators:
- **FRED** (US): rates, yields, CPI, etc. (Python: `fredapi`)
- **World Bank**: development indicators (Python: `wbgapi`)
- **IMF / ECB / Eurostat / OECD** via SDMX endpoints (Python: `pandasdmx`)

### Kenya Policy Decisions (CBK/Treasury)
**Goal:** convert policy communications into structured events usable as features.

Pipeline:
1. Collect documents (URLs/PDFs) or manual paste
2. Extract text:
   - PDF → text: `pdfplumber`, `pypdf` (fallback: Apache Tika)
3. Event extraction (MVP rule-first):
   - Regex/templates to capture:
     - `event_type` (CBR change, guidance, liquidity operation)
     - `decision_date`, `effective_date`
     - `value`, `delta`
     - `tone` (optional categorical: dovish/neutral/hawkish)
4. Persist:
   - structured fields + `raw_text` + `source_url`

### FX Rates (KES)
- Daily ingestion from a single chosen provider (API) or CSV import
- Store daily close/mid for USDKES/EURKES/GBPKES

### NSE Prices (optional in MVP)
- Start with CSV upload of EOD prices for a small set of tickers
- Abstract via a connector interface so a paid provider can be added later

### Half-Year Company Financials (Required)
- MVP ingestion: CSV upload of half-year P&L results
- Minimal schema:
  - `ticker`, `period_start`, `period_end`, `report_date`
  - target: `net_profit` (or `profit_before_tax`)
  - optional: `revenue`, `eps`

## Storage Design
### Recommended approach
- **Raw zone:** Parquet snapshots partitioned by `source` and `date` for reproducibility
- **Curated zone:** relational tables for clean querying

### MVP tables (logical)
- `events` — structured policy events (+ raw_text metadata)
- `fx_rates_daily` — daily FX rates
- `equities_prices_daily` — EOD prices (optional)
- `financials_half_year` — half-year P&L results
- `ingest_runs` — pipeline status, timing, errors

## Data Quality, Governance, and Lineage
- **Schema validation:** enforce input schemas (Pydantic or similar) for all ingests and API responses.
- **Data quality checks:** basic checks (nulls, ranges, duplicates) and optional Great Expectations rules.
- **Idempotent ingestion:** dedupe by source + timestamp + checksum to avoid double writes.
- **Lineage metadata:** store `source`, `ingested_at`, `source_version`, `checksum`, and `raw_uri` for every record batch.
- **Schema versioning:** include `schema_version` in JSON outputs and track feature schema changes.

## Feature Engineering
### Daily features (examples)
- FX returns, rolling volatility (7d/30d), trend indicators
- Policy event recency: days since last event, last delta

### Half-year window aggregation (critical)
For each company and half-year period:
- Aggregate macro/policy/FX signals over the window:
  - FX: mean level, cumulative return, volatility
  - Events: counts by type, last event delta, time since last decision
  - Equities (if available): cumulative return, volatility
- Add lagged fundamentals:
  - last 1–4 half-year `net_profit`/`pbt`

Each **company-half-year** is one training row; the target is the **next half-year** P&L.

## Modeling & Training (PyTorch)
### MVP baseline progression
1. **Baseline A:** repeat last half-year
2. **Baseline B:** same half-year last year (if enough history)
3. **Baseline C:** regularized regression (Ridge/ElasticNet) — strong, interpretable
4. **PyTorch model (when ready):** small MLP for tabular features

### Output format
- Always return:
  - point estimate
  - prediction interval (or quantiles)
  - top drivers (if model supports it; for linear models use coefficients)

### Backtesting
- Walk-forward / expanding window evaluation by half-year
- Metrics:
  - MAE/RMSE
  - interval coverage (if intervals are produced)
- Always compare against Baseline A

## Reproducibility and Versioning
- **Data snapshots:** each training run references a specific snapshot ID and time range.
- **Model artifacts:** store `model.pt` + `metadata.json` (feature list, target, params, train window, git commit).
- **Dependency pinning:** lock Python versions and packages (Poetry lock or requirements.txt).

## Model Lifecycle and Monitoring
- **Registry:** track model versions (MLflow local store is enough at MVP).
- **Promotion policy:** baseline → candidate → production with clear metrics gates.
- **Drift checks:** monitor feature distributions and prediction error over time.
- **Rollback plan:** keep the last known-good model ready to redeploy.

## Testing and CI
### Test coverage (minimum)
- **Unit tests:** feature aggregation logic, event parsing, and FX calculations.
- **Integration tests:** ingestion → storage → feature build → prediction output.
- **Data-contract tests:** validate CSV/JSON schemas and required fields.
- **Model tests:** backtest reproducibility, baseline comparisons, and metric thresholds.

### CI pipeline (simple)
- Run `pytest` on every push/PR.
- Lint/format/type checks (recommended tools):
  - `ruff` (linting)
  - `black` (formatting)
  - `isort` (import ordering)
  - `mypy` (type checking)
  - `bandit` (security linting)
  - `pytest-cov` (coverage reporting)
- Fail builds if data-contract or baseline metric tests regress.

## Service API (JSON Engine)
Minimal endpoints (examples):
- `GET /health`
- `POST /ingest/fx`
- `POST /ingest/events`
- `POST /ingest/equities` (optional)
- `POST /ingest/financials/half-year`
- `GET /signals?...`
- `GET /forecast?scope=financials&horizon=half-year&ticker=SCOM&target=net_profit`

**Response contract principles:**
- include `as_of` timestamp
- include `source` metadata and last-updated times
- keep payloads stable and versionable (`schema_version`)

## Scheduling & Operations
### MVP (single VM)
- Daily cron job:
  - run ingestion → feature build → train/backtest → publish artifacts
- Manual trigger supported via API endpoint (optional)

### Logging & observability
- Structured logs (JSON) and clear error reporting in `ingest_runs`

### Reliability Practices
- **Retries + timeouts:** for all external data calls.
- **Graceful degradation:** if a source is missing, still publish partial outputs with `data_freshness` flags.
- **Backups:** daily DB + raw snapshot backups; test restore procedure quarterly.

## Security (MVP)
- HTTPS when deployed
- API key (single shared key) or basic auth
- Secrets in environment variables

## Privacy and Compliance (MVP)
- Avoid PII; use aggregated bank metrics only if needed.
- Document data-sharing agreements and retention periods.
- Keep an audit trail of ingest and prediction runs for traceability.

## Deployment Paths
### MVP
- Single VM + systemd + cron
- SQLite + local Parquet directory

### Future scaling
- Docker Compose (Postgres + Redis + API)
- Kubernetes + managed databases + object storage
- Split services by domain (ingest, features, training, serving)

## TypeScript Integration (Client SDK)
Even without a UI, create a small TS client library later:
- typed request/response interfaces for forecast endpoints
- retry/backoff for network errors

## Optional three.js Usage
If you build a visualization client later, three.js can render:
- country→sector→company investment flow graphs
- macro/policy “shock propagation” networks

Not required for the engine; keep the engine outputs generic JSON so any visualization stack can plug in.
