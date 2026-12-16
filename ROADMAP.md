# Abojani Insight — Roadmap & TODO Backlog

Target: **the code should match the authoritative data specification** (`data_specification.md`,
section A.4 schemas and A.5 domains). This file tracks the work remaining after the Phase 0
correctness fixes (done 2026-11-16). Items are ordered by recommended build sequence.

## ✅ Phase 0 — Correctness fixes (DONE 2026-11-16)
- [x] De-indented `/ingest/announcements`, `/ingest/announcements/csv`, `/ingest/announcements/remote`
      in `app.py` — they were nested inside `ingest_events_endpoint` (after its `return`) and never
      registered; the README advertised them but they 404'd.
- [x] Fixed inflated insert counts in `ingest/fx.py`, `equities.py`, `financials.py`, `policy_rates.py`
      (`conn.total_changes` is cumulative → used `cursor.rowcount` instead).
- [x] Made `events` ingest idempotent: `INSERT OR IGNORE` + `UNIQUE(event_type, decision_date,
      source_url, raw_text)` in `db.py`, counting via `rowcount`.
- [x] `pd.read_html(response.text)` → `pd.read_html(io.StringIO(...))` (pandas 2.x deprecation).
- [x] Replaced deprecated `datetime.utcnow()` with `datetime.now(timezone.utc)` across the codebase.

Known limitation to revisit: the `events` UNIQUE key treats NULL `raw_text`/`source_url` as
distinct (SQLite semantics), so structured events lacking those fields can still duplicate. Proper
dedup belongs with `ingest_runs` + checksums (WS0-T1 / Phase 1).

## Phase 1 — Provenance foundation (spec A.4.6, A.4.7; WS0)
- [ ] Add `ingest_runs` lineage table (id, source, dataset, started_at, finished_at, status,
      rows_in, rows_loaded, rows_rejected, checksum, raw_uri, source_version, error) to `db.py`.
- [ ] Wrap every ingest in a run record; return `run_id` in ingest responses.
- [ ] Add `company_announcements` table (ticker-keyed, A.4.7) and point the announcements pipeline
      at it instead of `events` (which has no `ticker` column). Add the `corp_*` controlled vocab.
- [x] **Derived policy-rate events** (2026-12): `ingest/derived_events.py` turns each change in the
      `KE_CBR` daily series into a `policy_rate_cbr` event (delta, hawkish/dovish tone) via the existing
      `EventRecord`/`ingest_events`. `scripts/derive_events.py` loaded **46** decisions (2008→2026).
      Continuous market series (T-bills, discount window) are NOT eventized — they stay as level
      features. This fills the `evt_*` features. (Government/foreign-CB events still to source.)
- [ ] Add `__init__.py` to `connectors/` for package consistency.
- [ ] Make `/health` exempt from the API-key `before_request` (for load-balancer probes).

## Phase 2 — Load the real historical data (`data/Financial_Modelling_Datasets/`)
The dataset drop is Excel, not CSV, and the current loaders only read CSV. See
"Data drop analysis" below.
- [x] Add `openpyxl` dependency; add an `.xlsx` reader (`utils_excel.read_xlsx_upload`) + `readers.py`
      suffix registry alongside `read_csv_upload` (additive — csv untouched).
- [x] **Date normalization to ISO `YYYY-MM-DD` on ingest** — done in `cleaning.coerce_iso_date`, which
      dispatches on an explicit `date_kind` (excel_serial / excel_mixed / ddmmyyyy / isodate / year)
      rather than sniffing. Currency columns turned out to be *mixed* serial+text → `excel_mixed`.
- [x] Entity/currency master (spec Domain 6): `entity_master` + `currency_master` DB tables seeded from
      `reference/master_data.py` (18 tickers + 4 pairs). Ticker list confirmed with owner.
- [x] FX loader: USD/EUR/GBP/JPY KES since 2016 (`EUR_KES_from_2016(1).xlsx` dup excluded). 9,592 rows.
- [x] Equities loader: 18 stocks → `equities_prices_daily` (new `adj_vwap` column; VWAP mirrored into
      `close`, `source=nse_adj_vwap`); NSE-20 + All-Share → new `index_prices_daily`. ~81k + 10.6k rows.
- [x] Policy/macro loaders: CBR, discount window, 91/182/364d T-bills → `policy_rates_daily` (source=cbk);
      monthly+annual inflation, real+nominal GDP → `policy_rates_daily` (source=knbs). 9 series, 3,952 rows.
- [x] `scripts/load_historical.py` — declarative descriptor engine (`ingest/historical.py`) with per-file
      error isolation + summary table. Loaded 105,356 rows, 0 file errors; idempotent on re-run.
- [x] **CORE target loaded: half-year P&L** (2026-12). 13 statement workbooks → `financials_half_year`
      via a new transposed-statement parser (`ingest/statements.py` + `scripts/load_financials.py`),
      reusing `parse_financials_csv`/`ingest_financials`. 12 companies, 141 half-year rows (banks/BAT
      2014→2026; EABL, I&M, NCBA, Safaricom per their calendars). Stored in KES millions; net_profit =
      group Profit After Tax; EPS absent → null. 4 new tickers added (COOP, IMH, NCBA, SBIC).
      Safaricom combined across 3 template sheets **+ the V2 time-series file** for full history back
      to FY2008 (SCOM now 2007→2026, 20 half-years; `sep` fiscal convention verified against overlaps).
      Also purged the 3 legacy sample rows that were shadowing real values under INSERT OR IGNORE.
- [x] **SCOM true semiannual** (2026-12-12). The source Half-Year-Results files are H1-only, so every
      ticker held just its interim (H1) half → charts showed one point per fiscal year. `half_year_period`
      now takes a `half` arg (H1/H2) and `parse_safaricom_v2` ingests **both H1 and H2** rows from the V2
      sheet → SCOM is true semiannual (20→39 rows, Sep/Mar back to FY2008). **Banks/EABL remain H1-only**
      until full-year statements are sourced to derive H2 = Full-Year − H1 (highest-value remaining data
      gap for the panel). Follow-up: pooled models now mix SCOM's 6-month cadence with the banks' 12-month
      cadence — consider a per-cadence/seasonal handling for the pooled growth target.
- [ ] Later: also structure CBR/T-bill decisions as `events` (policy_rate_cbr / treasury_tbill) for the
      event-recency features — this load covers the numeric series only (Domain 3), not the event rows.

## Phase 3 — Modeling beyond repeat-last (spec A.5 / technical.md)
> Full model architecture, foundation-model vs narrow-AI assignment, and the modeling backlog
> live in `modeling_specification.md`.

- [x] **Half-year feature builder** (2026-12): `features/windows.py` (pure window aggregators) +
      `features/half_year.py` (`build_feature_matrix` pure assembler + `load_feature_matrix` DB
      wrapper). One (ticker, half-year) row = FX/policy/equity/index window aggregates + lagged
      fundamentals; target = next-half P&L. No leakage (features known by `period_end`; latest period
      is the inference row). Event/announcement/global-macro columns are stubbed NaN until Phase 1/4.
      Inspect via `scripts/build_features.py` (150 rows, 138 train / 12 inference, 53 features).
- [x] **FX shape/timing features + matrix cache** (2026-12-12). Ported the user's original Safaricom FX
      engineering (`windows.shape_timing_features`: level std, peak/trough displacement from the open,
      pullback from extremes at period-end, days-to-peak/trough) into the half-year builder, scoped to
      **USD/KES** (`FX_SHAPE_PAIRS`) to protect the small panel and kept out of `COMPACT_FEATURES`. Our
      existing `fx_*_mean`/`_ret` already covered their Mean/End−Start; `fx_*_vol` is returns-vol (not
      level std, which the new `std_level` adds). `load_feature_matrix` is now **cached per process**,
      keyed on a cheap source-table fingerprint (row count + max date), with explicit-`conn` bypass and a
      defensive copy — cold ~5s → warm ~8ms. New `services/periods.py::half_year_label` gives fiscal
      labels ("FY22 H1") on `/history` and `/backtest/series`; UI `periodLabel()` prefers them.
- [x] **Baseline C: Ridge/ElasticNet** (2026-12): `services/models.py` — pooled scale-free
      **growth** model (`(next−cur)/|cur|`), median-impute → standardize → RidgeCV. Wired into
      `services/forecast.py` (`method="auto|ridge|repeat_last"`) and `services/backtest.py`
      (`method="ridge"`, pooled walk-forward by half-year, repeat-last scored on identical points).
      `scikit-learn` added. **Repeat-last stays the registered benchmark and the ship gate**: `auto`
      uses ridge only where it beats repeat-last on walk-forward. On the current panel ridge beats
      repeat-last on 1/12 tickers (KCB) — earnings are highly persistent and the strongest feature
      sources (global macro, events, announcements) are not loaded yet, so `auto` correctly falls
      back for most tickers. Run `scripts/backtest_model.py` for the comparison table.
- [x] **Drift baseline + benchmark** (2026-12): `services/baselines.py` — per-company median
      half-over-half growth (pooled-median fallback), scale-free, with a configurable seasonal-YoY
      blend (weight 0 by default; seasonal degraded MAE on this panel). This is now the **default
      forecaster and the registered benchmark the model must beat** (flat repeat-last kept available
      but demoted — it had 0% direction accuracy while ~74% of halves grow). Walk-forward drift MAE
      ≈1800 vs repeat-last ≈2030. `method="drift"` in forecast + backtest; `scripts/backtest_model.py`
      compares ridge vs the drift benchmark.
- [x] Prediction intervals + driver attribution in forecast output: ridge returns a residual-scaled
      interval and top-5 standardized coefficients (`FinancialsForecast.drivers`); drift returns a
      growth-dispersion interval. `auto` upgrades to ridge only where it beats drift (currently 0/12 —
      drift is strong; ridge should improve once the `gm_*` FRED features are loaded).
- [ ] (Later) PyTorch MLP for tabular features, per `technical.md`.
- [x] **Challenger registry: OLS / LightGBM / TabPFN** (2026-12): `services/models.py` generalized to a
      model registry (`ridge`, `elasticnet`, `ols`, `lightgbm`, `tabpfn`) behind the one growth
      interface (`fit_change_model` → `predict_growth` / `top_drivers`), so each is independently
      callable and drops into the `method=` dispatch unchanged. Drivers by kind: signed coefficients
      (linear), gain importances (LightGBM), permutation/none (TabPFN). OLS/SRMR use a parsimonious
      9-feature set (`COMPACT_FEATURES`) — unregularized linear fits explode on the full ~57 collinear
      columns. TabPFN wrapped behind a sklearn-1.10 compat shim; it degrades gracefully (returns
      None → caller falls back to drift) when its weights/`TABPFN_TOKEN` are unavailable. `lightgbm`,
      `tabpfn`+`torch`, `statsmodels`, `tabulate` added.
- [x] **Structural baselines: VARX(1) + Shared-Regime Markov** (2026-12): `services/structural_baselines.py`
      ports the user's `stock_predictor` models as comparable panel baselines. `varx` = per-company
      SARIMAX AR(1)+FX-exog one-step level forecast. `srmr` = the user's `SharedRegimeMarkovRegression`
      with the **EM completed** (forward-backward E-step, WLS M-step the original left stubbed), fit on
      pooled growth. Both wired into forecast/backtest. SRMR made robust (scale-aware ridge on the
      M-step + clipped standardized inputs) so it can't blow up out-of-sample. `scripts/backtest_model.py`
      is now a multi-model MAE table; `scripts/forecast_all.py` shows every method side by side for a
      ticker. **Current panel (net_profit, vs drift): tabpfn 3/12, varx 3/12, lightgbm 2/12, ridge 1/12,
      ols 0/12, srmr 0/12** — drift stays the strong benchmark on N≈11–12; TabPFN and per-company varx
      tie as the best challengers, and TabPFN is the most *consistently* close (never explodes like
      OLS/SRMR, ~2nd-best where it doesn't win). TabPFN runs as a **local** model: a free `TABPFN_TOKEN`
      (ux.priorlabs.ai) + one-time license acceptance downloads the weights to `~/.cache/tabpfn/`, after
      which it needs no token or network.
- [x] **Faithful Safaricom multivariate module** (2026-12): `services/safaricom_multivariate.py` +
      `scripts/safaricom_models.py` — a near-verbatim SUR / VARX(1) / SRMR joint forecast of SCOM
      revenue (TotalRev) + net_profit (SharesRev) from our DB, reusing the user's 6-month FX-window
      aggregation and April–March fiscal mapping. M-Pesa segment target isn't in our DB → 2 targets,
      not 3. Our USD/KES starts 2016 (~8 FX-complete SCOM halves vs the original's 2008 CSV), so fits
      are data-starved: SUR+SRMR agree (~207K rev / ~10–17K profit), VARX is honestly flagged as
      unstable on the short sample rather than printing a nonsense number.
- [ ] TabPFN native quantile intervals; LightGBM SHAP; the TS-FM feature bridge.
- [x] **Client dashboard (React/Vite SPA) + explainability API** (2026-12): a separate `ui/` SPA
      (`npm run dev` → `:5173`, dev-proxies `/api` → Flask `:8000`) over additive JSON endpoints. Landing
      is a **portfolio overview** grid beside a **"This half-year"** macro card (USD/KES trend + recent CBR
      decisions/dates); per-ticker deep dive has **history+forecast** chart, **drivers** bar chart
      (signed coefficients / gain importances, humanized), **backtest track record** (actual-vs-predicted +
      MAE/direction/coverage vs the drift benchmark), **model comparison** table, and a **macro+micro
      economic factors** panel. New backend: `services/catalog.py`, `services/history.py`,
      `services/context.py`, `backtest.py::backtest_series` (per-anchor series), and endpoints
      `/meta/catalog`, `/forecast/compare`, `/backtest/series`, `/history`, `/context`,
      `/context/current-half`; `/forecast` now serializes `drivers`; CORS via `flask-cors`. TabPFN weights
      bundled under `pretrained_weights/TabPFN` (loads offline via `model_path`). Company
      decisions/announcements panel deferred (the `ann_count` feature is still a stub).
- [ ] Implement advertised-but-missing endpoints: `/forecast?scope=equities`, `/equity`,
      `signals?scope=macro` (referenced in `mvp.txt`).

## Phase 4 — Global macro + hardening (spec Domain 7 "MANDATORY"; WS7, WS10, CI)
- [x] **FRED connector + live load** (2026-12): `connectors/fred.py` (`fetch_fred_series` +
      `_parse_fred_json`, skips the `"."` missing marker) → `US_FEDFUNDS`, `US_DGS10`, `BRENT_OIL`,
      `USD_INDEX` into `policy_rates_daily` (`source="fred"`) via the existing `ingest_policy_rates`.
      `scripts/fetch_fred.py` + `POST /ingest/policy-rates/fred`; key from `ABOJANI_FRED_API_KEY`.
      **Loaded 16,001 rows** across the 4 series → `gm_*` features now populated. Adding them cut ridge
      MAE across the board and let ridge beat the drift benchmark on SCBK (1/12); drift still wins
      overall on this small panel.
- [ ] World Bank / BoE / BoJ series per Domain 7.
- [ ] Tests for services (signals, forecast, backtest), the event regex extractor, and Flask routes.
      Current suite is 3 CSV-parse contract tests only.
- [ ] CI + tooling from `technical.md`: `ruff`, `black`, `isort`, `mypy`, `bandit`, `pytest-cov`.
- [ ] Remove unused `pydantic` dep or actually use it for schema validation (technical.md asks for it).

## Phase 5 — Directional / turning-point modeling (see `directional_modeling.md`)
> Goal: get the **sign of the move right at reversals** (magnitude is secondary).
> Reframed (2026-12-15): **nowcast the *current* half from the markers observed
> during that same half** (updating as the half closes), NOT forecast the next
> half from the previous one — so within-half shocks are visible and direction is
> catchable. **Not either/or:** history, momentum, and the immediate last half's
> results are retained as the *prior*; current-half markers are weighted *strongly*
> and update that belief as the half closes (learned weighting via elapsed-fraction
> + multi-snapshot training). Analysis shows the MAE objective is the root cause of the momentum
> bias, the base rate is 58% up / 42% down, and turns are driven by seasonality +
> mean-reversion (SCOM drops every March, EABL every December) and macro tightening
> (rising inflation/CBR/USD skew to drops). Alignment verified (no leakage). Full
> write-up + evidence in `directional_modeling.md`.
>
> **Steps 1–2 BUILT & measured (2026-12-16)** — all measured results are logged in
> `directional_results.md` (running results log); design in `directional_modeling.md`.
> Same-half nowcast lightgbm_quantile (tuned P(down)≈0.30–0.35) reaches dir 66.1 / **down 67.6** /
> **rev 86.8**, beating the step-1 next-half baselines (lightgbm down 60.2, TabPFN down 55.1/rev 86.2).
> **Step 2b (TabPFN nowcast):** TabPFN-quantile @ P(down)≈0.40 tops it on **down 84.8 / balanced 68.0**
> (native distribution, worker-only); LightGBM-quantile @ 0.30 keeps best reversal-recall (86.8).
- [x] **Re-target the feature matrix to the same half** (`features(half T) → target(half T)`,
      drop `cur_*` from features; keep prior-half lags). → `features/nowcast.py`.
- [x] **As-of partial windows + elapsed-fraction + run-rate**, so an in-progress half
      can be nowcast and updated daily as markers accumulate. → `features/nowcast.py`.
- [x] **Multi-snapshot training** (each historic half at ~1/2/3/4/5/6 months elapsed)
      so the model learns partial→final and sharpens as the half closes. → 6 snapshots/half.
- [x] **Daily ingestion loop** — `scripts/refresh_daily.py` (FX+FRED, isolated, `ingest_runs`-logged,
      clears cache) → `services/nowcast_live.py` synthesizes each ticker's in-progress half and emits a live
      belief (direction/P(down)/downside/interval); `scripts/live_nowcast.py` CLI. **Gap:** NSE equities/
      indices have no live connector (markers stale until an NSE feed is wired); stale sources are flagged.
- [x] **Directional-accuracy metric split by up vs down** in `backtest.py`; first-class
      ship gate alongside MAE (the goal cares about this, not MAE). → `services/direction.py`.
- [x] **Seasonal features**: fiscal-half (H1/H2) indicator, period-end month, per-company
      seasonal mean (encodes SCOM-March / EABL-December). → nowcast anchor features.
- [x] **Mean-reversion features**: deviation from trailing mean, z-score vs own history,
      signed prior change. → nowcast anchor features (`*_revert_z`, `*_prior_growth`).
- [ ] **Macro change/stress features**: multi-horizon (3/6/12m) slopes of CBR, inflation,
      USDKES, US-10Y, USD-index + a composite financial-conditions index.
- [~] Re-score **SRMR/regime** and a **seasonal/mean-reversion baseline** on the new
      directional metric. → seasonal baseline done (strong: dir 64.2); SRMR on the nowcast
      matrix deferred (its fit expects the forecast matrix columns).
- [~] **Event enrichment via an automated web-search harvester** (see `event_harvester.md`).
      **Step 3a done & measured:** schema (`company_announcements`, `ingest_runs`, extended `events`),
      curated true-dated catalysts (`reference/curated_events.py`: elections, 2016 rate-cap, Ethiopia),
      as-of **persistence** features (`features/persistence.py`: stock+flow, carried forward, leakage-safe)
      → **no material direction lift** (all deltas <1pt; broad regimes redundant with the daily series).
      `include_events` default OFF; machinery kept for finer catalysts. **Step 3b (live harvester + daily
      loop + Postgres/worker) GATED** — only worth it for fine name-specific catalysts; needs search+LLM
      keys + a persistent Postgres (user-provided). See `directional_results.md` §Step 3a.
- [ ] (opt) **Gated ensemble** / state-space belief filter once the nowcast models exist.

## Open question from the data team (`data/Financial_Modelling_Datasets/TASKS.docx`)
> "Can we include the API / webpages for the data collections? Press releases?"

Decision needed on whether to add live API/scrape connectors + press-release ingestion now, or keep
the curated-Excel-first approach and add connectors in Phase 4. Licensing/terms must be cleared per
`data_requirements.md` §8 before any automated collection.

---

## Data drop analysis — `data/Financial_Modelling_Datasets/` (added 2026-11-16)

| Folder | Files | Maps to spec domain | Shape |
|---|---|---|---|
| `Currencies/` | USD/EUR/GBP/JPY–KES since 2016 | Domain 1 (FX) `[Required]` | `Date` (DD/MM/YYYY), `<CCY>/KES`. Daily. |
| `NSE_Listed_stocks_Data/` | 18 companies + NSE-20 + NSE All-Share (2006–2018 start) | Domain 4 (Equities EOD) `[CORE]` | `Date`, `<Name> Adjusted VWAP`, `Volume`. Adjusted. |
| `Policy & Macro Events (Kenya)/` | CBR, 91/182/364d T-bills, inflation (annual+monthly), real & nominal GDP, discount window | Domains 2 & 3 (policy/macro) `[Required]` | Mixed date formats; rate/level columns. |

**What it unlocks:** real multi-year history for FX, equities, and the Kenyan policy/macro feature
set — enough to make signals, the FX forecast, and (eventually) the half-year feature windows
genuinely meaningful instead of running on 3 sample rows.

**What it does NOT include (still to source):**
- Half-year P&L financials — the **core forecast target**. Highest-priority gap.
- Company announcements (Domain 8 CORE) and government/fiscal decisions (Domain 9).
- Global macro (Domain 7 mandatory) — FRED/World Bank/foreign central banks.

**Blocking format issues before load:** Excel (not CSV) → needs `openpyxl` + xlsx reader; mixed
date formats → must normalize to ISO on ingest; company-name files → need entity master for tickers;
Adjusted VWAP vs `close` column → schema decision.
