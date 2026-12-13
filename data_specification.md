# Abojani Insight — Data Requirements & Collection Specification

**Document type:** Data engineering specification + execution plan
**Audience:** Data Engineering team (collection, gathering, curation)
**Status:** Ready for execution
**Owning roles:** Senior Data Engineer (lead), Data Engineers, Data Analyst/QA, Domain Reviewer (Kenya markets)

---

# PART A — SPECIFICATION

## A.1 Purpose

Abojani Insight is a JSON analysis engine for Kenya-focused macro / policy / FX / market / fundamentals data. Its **core MVP outcome** is twofold: (1) forecasting the **next half-year Profit & Loss (P&L)** of NSE-listed companies, and (2) forecasting **future stock prices / returns** for those companies — supported by FX signals, equity signals, global macro context, and structured policy, corporate, and regulatory events.

Beyond the MVP, this data layer is deliberately designed as the **foundation for a Kenya-focused financial foundation model** — a broad, reusable representation of the macro-financial system (rates, FX, prices, policy, corporate actions, fundamentals) that can be adapted to many **downstream use cases** rather than a single P&L model. The MVP (company P&L + stock prices) is the first two downstream tasks; the same curated, lineage-tracked corpus must also support future tasks without re-collection.

This document defines **what data must be collected, from where, at what quality, and how it must be curated** so that the analysis engine — and the broader foundation model — can produce trustworthy signals, forecasts, and backtests. It then breaks the work into discrete, individually verifiable tasks with **Gherkin acceptance criteria** and **effort estimates**.

This specification defines the data layer required for the models to work: the datasets, their target schemas, and the quality and lineage standards. Where a schema, table, or component is named, it is a **target definition for this system** — not a reference to pre-existing code.

### A.1.1 Foundation-model vision & downstream use cases

The curated corpus is the shared substrate for a family of models. The MVP proves two downstream tasks (P&L and stock-price forecasting); the data is collected once, to a common standard, so the following broader use cases can be built on top without re-collection:

| # | Downstream use case | What it needs from this corpus | Status |
|---|---|---|---|
| 1 | **Company P&L forecasting** (half-year net_profit) | Financials, FX, events, global macro, announcements | **MVP** |
| 2 | **Stock-price / return forecasting** (listed equities) | Equities EOD (adjusted), corporate actions, FX, macro, announcements | **MVP** |
| 3 | **Investment decision support** (screening, valuation, risk) | Fundamentals + prices + macro + events, aligned on entity master | Downstream |
| 4 | **Banking / credit risk** (sector & corporate credit, aggregate loan demand) | Rates, macro, sector regulation, fiscal events, fundamentals | Downstream |
| 5 | **Insurance** (pricing, reserving, macro-linked risk) | Macro series, inflation, yields, FX, policy events | Downstream |
| 6 | **FX & rates forecasting** (KES pairs, yield/rate paths) | FX daily, policy-rate series, global rates, CB decisions | Downstream |
| 7 | **Macro / scenario analysis** (policy shocks, oil, USD moves) | Global macro, commodities, government & CB events | Downstream |

**Design implications (foundation-model readiness):**
- **Breadth over task-specificity:** collect the *general* market picture (prices, rates, FX, macro, policy, corporate actions), not only the fields a single P&L model needs. Fields that are "optional" for the MVP (e.g. `volume`, `revenue`, `eps`, sector tags) are **retained**, because downstream tasks depend on them.
- **Entity- and time-aligned:** every fact is keyed to a canonical entity (`ticker`) and an ISO date so heterogeneous series can be joined into aligned panels/sequences for pre-training and fine-tuning.
- **Point-in-time integrity:** publication/effective dates are captured so any model can reconstruct what was known at time *t* (no look-ahead leakage) — essential for backtesting every downstream task.
- **Full lineage & provenance:** `ingest_runs`, `source_url`, and raw snapshots make the whole corpus auditable and reproducible across use cases.
- **Reusable schemas:** the generic `events` and `policy_rates_daily` tables intentionally absorb many heterogeneous series/decisions so new sources extend a vocabulary rather than requiring new pipelines.

## A.2 Scope

### In scope
- Collection, normalization, and curation of the core datasets the engine consumes:
  1. **FX rates (daily)** — `fx_rates_daily`
  2. **Policy / macro events** — `events`
  3. **Policy rate series (daily)** — `policy_rates_daily`
  4. **Equities EOD prices (daily)** — `equities_prices_daily` *(MVP target: supports stock-price / return forecasting; keep `close`, `volume`, and adjusted prices)*
  5. **Half-year company financials (P&L)** — `financials_half_year`
  6. **Global macro series (daily/periodic)** — `policy_rates_daily` *(mandatory: global policy rates, yields, CPI, commodity/oil prices, USD index)*
  7. **Company announcements (strategic & corporate events)** — `company_announcements` *(ticker-keyed table)*
  8. **Government decisions & fiscal/regulatory announcements** — `events` *(expanded controlled vocabulary)*
  9. **Foreign central-bank & global financial-regulation events** — `events` *(expanded controlled vocabulary)*
- Supporting **reference/master data**: NSE entity master (sector, fiscal calendar), currency master, market/holiday calendar.
- **Data governance artefacts**: `ingest_runs` lineage table, data dictionary, source register, quality checks.
- **Historical backfill** sufficient to train baselines and run walk-forward backtests, and broad enough to seed downstream (foundation-model) tasks.
- **Curation rules**: deduplication, schema validation, corporate-action adjustments, freshness flags, point-in-time integrity.

### Out of scope (for this effort)
- Model development, training loops, hyper-parameter tuning, and foundation-model pre-training (handled by the ML workstream; this effort delivers the data corpus they consume).
- Real-time / intraday streaming data.
- UI, dashboards, reporting, alerting.
- Paid market-data vendor procurement contracts (we flag licensing needs; procurement is a separate track).
- Customer-level / PII bank and insurance data (downstream banking/insurance use cases are future and aggregate-only until a compliant data-sharing basis exists).

## A.3 Boundaries, Assumptions & Constraints

- **Storage target:** SQLite (single file) + Parquet raw snapshots, per [technical.md](technical.md). No Postgres in MVP.
- **Cadence:** daily batch. No sub-daily SLAs.
- **Geography:** Kenya-first (KES pairs, NSE tickers, CBK/Treasury/KNBS) with **mandatory global macro context** (FRED / World Bank / ECB / IMF + global commodity/oil prices + USD index). Kenya is a small open economy, a price-taker, and a net oil importer: global policy rates, global inflation, the USD index, and oil/commodity prices are **first-order drivers** of KES FX, domestic inflation, and corporate earnings. They are therefore collected as **core, mandatory** data — not optional.
- **Licensing:** Only sources with compliant terms are used. CBK/KNBS/Treasury public pages and official statistical releases are primary. Any vendor feed requiring a paid licence is **flagged, not ingested**, until cleared.
- **Primary target variables (MVP):** for P&L, `net_profit` (with `profit_before_tax` as secondary) — all financials work must guarantee at least one is populated; for stock prices, the (adjusted) `close` in `equities_prices_daily` and derived returns. Additional fields (`revenue`, `eps`, `volume`, sector) are retained as **features for the MVP and as targets/inputs for downstream use cases**.
- **Foundation-model readiness:** the corpus must be broad, entity- and time-aligned, point-in-time correct, and fully lineage-tracked so it can serve downstream tasks (investment, banking/credit, insurance, FX/rates, scenario analysis) without re-collection (see A.1.1).
- **History depth assumption:** backtesting needs ≥ 2 half-year observations per ticker; **a credible walk-forward needs ≥ 6–8 half-years (3–4 years)** per company. This drives backfill depth.
- **Idempotency:** ingestion relies on DB `UNIQUE` constraints (`INSERT OR IGNORE`). Collection outputs must be deterministic and de-duplicated before load.
- **Identifiers:** ticker is the join key across financials and equities; it must be canonical and stable (handled by entity master).

## A.4 Canonical Data Model

The schemas below are **authoritative** and define the target data model for the system. Collection output must conform exactly (column names lower-cased; the loader normalizes headers to lower-case).

### A.4.1 `fx_rates_daily`
| Field | Type | Required | Notes |
|---|---|---|---|
| `pair` | TEXT | yes | Upper-case, e.g. `USDKES`, `EURKES`, `GBPKES` |
| `date` | TEXT (ISO `YYYY-MM-DD`) | yes | Trading/quote date |
| `rate` | REAL | yes | Daily close/mid |
| `source` | TEXT | no | e.g. `cbk`, `manual` |
| `ingested_at` | TEXT | auto | Set by loader |

**Uniqueness:** `(pair, date)`. **CSV ingest required cols:** `pair, date, rate`.

### A.4.2 `events` (policy / macro structured events)
| Field | Type | Required | Notes |
|---|---|---|---|
| `event_type` | TEXT | yes | Controlled vocabulary (see A.5) |
| `decision_date` | TEXT | yes | ISO date |
| `effective_date` | TEXT | no | ISO date if known |
| `value` | REAL | no | e.g. resulting rate level (%) |
| `delta` | REAL | no | Change (percentage points; bps ÷ 100) |
| `tone` | TEXT | no | `hawkish` / `neutral` / `dovish` |
| `source_url` | TEXT | no | Provenance |
| `raw_text` | TEXT | no | Original passage |

**Recognized `event_type` values:** `policy_rate_cbr`, `liquidity_crr`, `liquidity_repo`, `liquidity_discount_window`, `banking_base_lending`, `treasury_tbill`, `treasury_bond`, `macro_inflation`, `macro_gdp`, `fx_intervention`, `announcement_other`.

**Government / fiscal extension (`event_type` values — see Domain 9):** `gov_fiscal_budget`, `gov_tax_change`, `gov_trade_policy`, `gov_subsidy_pricecontrol`, `gov_sector_regulation`, `gov_debt_issuance`, `gov_infrastructure_spend`, `gov_privatization`, `gov_legislation`, `gov_public_wage`, `gov_other`. The `events` schema supports these (`event_type` + `value`/`delta`/`tone`/`raw_text`); only the controlled vocabulary expands.

**Foreign central-bank & global-regulation extension (`event_type` values — see Domain 10 and Domain 11):** `cb_policy_decision`, `cb_forward_guidance`, `cb_minutes`, `cb_qe_balance_sheet`, `cb_fx_intervention_foreign`, `fx_manipulation_report`, `trade_policy_intl`, `reg_market_rule`, `reg_fx_global_code`, `reg_benchmark_reform`, `reg_enforcement`. These reuse the `events` schema; for foreign central banks, `source_url` and the issuing body are mandatory, and `raw_text` retains the jurisdiction/body context for feature engineering. Numeric policy-rate *levels* (as opposed to decision events) are also carried as daily series in `policy_rates_daily` (Domain 7).

### A.4.3 `policy_rates_daily`
| Field | Type | Required | Notes |
|---|---|---|---|
| `source` | TEXT | yes | e.g. `ecb`, `imf`, `cbk` |
| `series` | TEXT | yes | Series key/code |
| `date` | TEXT | yes | ISO date or period id |
| `value` | REAL | yes | Rate value |
| `unit` | TEXT | no | e.g. `percent` |

**Uniqueness:** `(source, series, date)`.

### A.4.4 `equities_prices_daily`
| Field | Type | Required | Notes |
|---|---|---|---|
| `ticker` | TEXT | yes | Upper-case canonical |
| `date` | TEXT | yes | ISO date |
| `close` | REAL | yes | EOD close (adjusted policy — see A.6) |
| `volume` | REAL | no | Shares traded |
| `source` | TEXT | no | Provider tag |

**Uniqueness:** `(ticker, date)`. **CSV required cols:** `ticker, date, close`.

### A.4.5 `financials_half_year` (CORE)
| Field | Type | Required | Notes |
|---|---|---|---|
| `ticker` | TEXT | yes | Upper-case canonical |
| `period_start` | TEXT | yes | ISO date |
| `period_end` | TEXT | yes | ISO date |
| `report_date` | TEXT | no | Publication date |
| `net_profit` | REAL | conditionally | **Primary target** |
| `profit_before_tax` | REAL | conditionally | Secondary target |
| `revenue` | REAL | no | Feature |
| `eps` | REAL | no | Feature |

**Uniqueness:** `(ticker, period_start, period_end)`. **CSV required cols:** `ticker, period_start, period_end`. **Curation rule:** at least one of `net_profit` / `profit_before_tax` MUST be present per row.

### A.4.6 `ingest_runs` (lineage)
Lineage table for end-to-end provenance tracking (see Task WS0-T1).
Fields: `id`, `source`, `dataset`, `started_at`, `finished_at`, `status`, `rows_in`, `rows_loaded`, `rows_rejected`, `checksum`, `raw_uri`, `source_version`, `error`.

### A.4.7 `company_announcements` (ticker-keyed)
Company strategic/corporate events require a dedicated ticker-keyed table because `events` has no `ticker` column (see Task WS8-T1).

| Field | Type | Required | Notes |
|---|---|---|---|
| `id` | INTEGER PK | auto | |
| `ticker` | TEXT | yes | Upper-case canonical (FK to entity master) |
| `announcement_type` | TEXT | yes | Controlled vocabulary (see Domain 8) |
| `announcement_date` | TEXT (ISO) | yes | Date announced |
| `effective_date` | TEXT (ISO) | no | Date the action takes effect / closes |
| `headline` | TEXT | yes | Short title of the announcement |
| `value` | REAL | no | Deal size / capex / dividend per share, etc. |
| `currency` | TEXT | no | Currency of `value` (default KES) |
| `counterparty` | TEXT | no | Acquirer/target/partner where relevant |
| `sentiment` | TEXT | no | `positive` / `neutral` / `negative` (signalling) |
| `source_url` | TEXT | yes | Provenance (NSE / IR / press) |
| `raw_text` | TEXT | no | Original passage |
| `ingested_at` | TEXT | auto | Set by loader |

**Uniqueness:** `(ticker, announcement_type, announcement_date, headline)`.

### A.4.8 Global macro storage (reuse `policy_rates_daily`)
Global macro series **reuse the generic `policy_rates_daily` table** — no new table needed. Examples: `source=fred, series=FEDFUNDS`; `source=fred, series=DGS10`; `source=fred, series=DCOILBRENTEU` (Brent oil); `source=fred, series=DTWEXBGS` (USD index); `source=ecb`/`imf` via SDMX. Uniqueness `(source, series, date)` already isolates each series.

## A.5 Data Domains & Requirements

### Domain 1 — FX (KES pairs) `[Required]`
- **Pairs:** `USDKES`, `EURKES`, `GBPKES` (extendable: JPYKES).
- **Granularity:** daily close/mid.
- **History depth:** ≥ 4 years (to compute 30/60d vol and half-year aggregates over multiple training rows).
- **Primary source:** CBK indicative exchange rates page (`https://www.centralbank.go.ke/forex/`).
- **Fallback:** manual CSV import (provider with compliant terms).
- **Quality:** no gaps on business days beyond tolerance; rate > 0; monotonic dedupe on `(pair, date)`; flag weekend/holiday rows.

### Domain 2 — Policy & Macro Events (Kenya) `[Required]`
- **Event types (priority order):** CBR/MPC decisions (`policy_rate_cbr`), CRR (`liquidity_crr`), T-bill/T-bond auction summaries (`treasury_tbill`, `treasury_bond`), inflation prints (`macro_inflation`), GDP (`macro_gdp`), FX interventions, base lending rate guidance.
- **Granularity:** event-level (one row per decision/print), MPC meetings ~ every 2 months.
- **History depth:** ≥ 4 years of MPC decisions + monthly inflation prints.
- **Primary sources:** CBK MPC press releases & rate page, National Treasury auction results, KNBS CPI/inflation & GDP releases.
- **Method:** fetch + HTML→text extraction → rule-based extraction, **then human verification** of `value`/`delta`/`effective_date`/`tone`.
- **Quality:** every CBR event must have `value` (resulting rate) and `delta`; `decision_date` mandatory; `source_url` mandatory for traceability.

### Domain 3 — Policy Rate Series `[Required]`
- **Series:** Kenya CBR daily-carried series; optionally ECB/IMF reference rates via SDMX.
- **Granularity:** daily (carry-forward last decision between MPC meetings to build a daily step series).
- **Note:** a **Kenya CBR daily series builder** (derive a daily series from `events`) is required for local features, alongside the ECB/IMF SDMX series.

### Domain 4 — Equities EOD (NSE) `[Required — CORE (MVP stock-price target)]`
- **Rationale:** stock-price / return forecasting is a **core MVP outcome** (A.1.1 use case 2), so equities EOD is a primary dataset — not optional. It is also a key feature source for P&L and every downstream use case.
- **Coverage:** 10–20 liquid tickers (start with the companies in financials scope; expand toward broad NSE coverage for the foundation model).
- **Granularity:** daily close + volume (both retained: `volume` is required for liquidity/return features downstream).
- **History depth:** ≥ 3 years aligned to financials periods (extend toward the full available history to seed downstream pre-training).
- **Sources:** CSV upload (Option A, fastest); approved provider connector later (Option B).
- **Quality:** corporate-action adjustment policy must be decided and applied so returns are continuous (see A.6); dedupe `(ticker, date)`; every ticker resolves to the entity master.

### Domain 5 — Half-Year Financials (P&L) `[Required — CORE]`
- **Coverage:** 5–20 NSE companies (start small, expand). Must include at least one well-documented name (e.g. SCOM).
- **Granularity:** one row per company per half-year period.
- **History depth:** ≥ 6–8 half-years per company (3–4 years) to enable walk-forward backtest.
- **Sources:** company half-year results announcements (investor relations / NSE announcements / press releases), transcribed to CSV.
- **Quality:** consistent period boundaries (H1 = Jan–Jun, H2 = Jul–Dec, or fiscal-year-aware per company — **must be documented per ticker**); currency consistency; units consistency (thousands vs millions KES — **must be normalized**); `net_profit` present.

### Domain 6 — Reference / Master Data `[Required]`
- **Entity master:** canonical `ticker`, legal name, sector, fiscal-year-end, listing status, ticker-change history. Needed to keep `ticker` joins stable across financials & equities.
- **Currency master:** pair definitions, decimals, base/quote.
- **Calendar:** NSE trading days + Kenya public holidays for gap detection and freshness flags.

### Domain 7 — Global Macro `[Required — MANDATORY]`
- **Rationale:** Kenya is a price-taker, net oil importer, and external-debt issuer. Global rates and prices propagate directly into KES FX, domestic inflation, import costs, and listed-company earnings. This data is **core**, collected with the same rigour as local data.
- **Mandatory series (minimum set):**
  - **Global policy rates:** US Fed funds (`FEDFUNDS`), ECB main refinancing, BoE Bank Rate, BoJ policy-rate balance / short-term policy rate.
  - **Global yields:** US 10Y (`DGS10`), US 2Y — proxies for global risk/capital-flow pressure on KES; UK 10Y gilt and Japan 10Y JGB where available.
  - **Global inflation / prices:** US CPI, UK CPI, Japan CPI, global inflation proxy.
  - **Commodities / oil:** Brent crude (`DCOILBRENTEU`) — primary import-cost & inflation driver; optionally food/fertilizer indices.
  - **USD strength:** trade-weighted USD index (`DTWEXBGS` / DXY proxy) — direct FX pressure; JPY and GBP crosses inform carry-flow context.
  - **Development indicators (periodic):** World Bank GDP growth, current-account, external-debt indicators.
- **Monetary-policy authorities (rate levels feed this domain; decision *events* feed Domain 10):**
  | Jurisdiction | Authority | Decision body | Key outputs consumed |
  |---|---|---|---|
  | USA | Federal Reserve | Federal Open Market Committee (FOMC) | Fed funds target range, dot plot, statement, minutes |
  | UK | Bank of England (BoE) | Monetary Policy Committee (MPC) | Bank Rate, MPR, minutes, gilt operations |
  | Japan | Bank of Japan (BoJ) | Policy Board | Short-term policy rate, YCC/JGB purchases, Outlook Report |
  | Euro area | European Central Bank (ECB) | Governing Council | Main refinancing / deposit rate, APP/PEPP |
- **Granularity:** daily where available (rates, yields, oil, USD index); monthly/quarterly for CPI/GDP. Carry-forward to daily for window aggregation.
- **History depth:** ≥ 4 years, aligned to the financials backfill window.
- **Primary sources:** FRED (`fredapi`), World Bank (`wbgapi`), ECB/IMF/Eurostat/OECD via SDMX (`pandasdmx`); BoE Statistical Interactive Database (UK Bank Rate/gilts); Bank of Japan Time-Series Data Search and Japan e-Stat / MoF (JPY rates, JGB yields, Japan CPI) — all free, API-friendly, compliant. An ECB/IMF SDMX connector and a FRED connector are provided; BoE and BoJ series are ingested via their statistical endpoints or curated CSV.
- **Storage:** `policy_rates_daily` (see A.4.8).
- **Quality:** each series dated and de-duped on `(source, series, date)`; carry-forward gaps flagged; unit recorded (`percent`, `index`, `usd_per_barrel`).

### Domain 8 — Company Announcements (Strategic & Corporate Events) `[Required — CORE]`
Material corporate disclosures are **leading indicators of future earnings** and are central to predicting the next half-year P&L. They map directly to corporate-strategy and financial-economics theory (Ansoff growth matrix, M&A/restructuring, capital-structure & signalling theory, real-options/expansion).
- **Storage:** NEW `company_announcements` table (A.4.7), keyed by `ticker`.
- **Controlled vocabulary (`announcement_type`) — derived from business-strategy & economics literature:**
  | Type | Covers | Strategy/econ basis |
  |---|---|---|
  | `corp_mna` | Mergers, acquisitions, takeovers | M&A / corporate restructuring |
  | `corp_market_expansion` | New geographic markets / country entry | Ansoff: market development |
  | `corp_product_launch` | New product / service lines | Ansoff: product development |
  | `corp_diversification` | Entry into new sector/business | Ansoff: diversification |
  | `corp_partnership_jv` | Joint ventures, strategic alliances | Cooperative strategy |
  | `corp_capex_investment` | Major capex, new plant/branch network | Real-options / capacity expansion |
  | `corp_divestiture` | Disposals, spin-offs, exits, closures | Restructuring / refocusing |
  | `corp_capital_raise` | Rights issues, bonds, share buybacks | Capital-structure & signalling |
  | `corp_dividend` | Dividend declaration / policy change | Dividend signalling theory |
  | `corp_profit_warning` | Profit warnings *(NSE-mandatory)* | Earnings signalling |
  | `corp_guidance` | Earnings/outlook guidance updates | Forward guidance |
  | `corp_leadership_change` | CEO/CFO/Board changes | Agency / governance |
  | `corp_restructuring` | Reorg, layoffs, cost-reduction programs | Operational efficiency |
  | `corp_contract_win` | Major contracts / customer/tender wins | Revenue pipeline |
  | `corp_regulatory_approval` | Licence granted/revoked, regulatory clearance | Regulatory risk |
  | `corp_litigation` | Material legal/regulatory disputes | Contingent liabilities |
  | `corp_rating_change` | Credit-rating upgrades/downgrades | Cost of capital |
  | `corp_esg` | Sustainability / ESG commitments | Long-run value / risk |
  | `corp_share_suspension` | Trading suspension / listing status change | Market microstructure |
  | `corp_other` | Anything material not above | Catch-all |
- **Coverage:** all in-scope financials tickers; ≥ 4 years history aligned to the financials window.
- **Sources:** NSE company announcements board, company investor-relations pages, regulatory filings, credible business press (BusinessDaily, etc., licence-permitting).
- **Method:** fetch + HTML→text extraction → classify `announcement_type` → **human verification** of type, `effective_date`, `value`, `counterparty`, `sentiment`.
- **Quality:** `ticker`, `announcement_type`, `announcement_date`, `headline`, `source_url` mandatory; dedupe on the unique key; `sentiment` set for signalling features.

### Domain 9 — Government Decisions & Fiscal/Regulatory Announcements `[Required — CORE]`
Government fiscal, trade, and regulatory actions move whole sectors and the macro backdrop, and are core features for both FX and earnings forecasts. These **reuse the `events` table** with the expanded vocabulary in A.4.2.
- **Event types (`event_type`) and what they cover:**
  | Type | Covers |
  |---|---|
  | `gov_fiscal_budget` | National budget statement, expenditure framework |
  | `gov_tax_change` | VAT, corporate/income tax, excise, levies (Finance Act) |
  | `gov_trade_policy` | Tariffs, import/export bans, trade agreements, EPZ rules |
  | `gov_subsidy_pricecontrol` | Fuel/food/fertilizer subsidies, price caps |
  | `gov_sector_regulation` | Telecom/banking/energy/insurance sector rules |
  | `gov_debt_issuance` | Sovereign borrowing programmes, Eurobond, IMF facilities |
  | `gov_infrastructure_spend` | Major public projects / capital programmes |
  | `gov_privatization` | State divestiture / privatization of parastatals |
  | `gov_legislation` | Bills, Acts, gazette notices, executive directives |
  | `gov_public_wage` | Public-sector wage / pension decisions |
  | `gov_other` | Material government action not above |
- **Coverage:** ≥ 4 years; annual budget + Finance Act + material directives + sector regulations.
- **Sources:** National Treasury, Kenya Law / Gazette, sector regulators (CA, EPRA, IRA, CBK prudential guidelines), KRA, credible press.
- **Method:** fetch + extract → classify `event_type` → **human verification** of `value`/`delta` (e.g. new tax rate), `effective_date`, `tone`.
- **Quality:** `event_type`, `decision_date`, `source_url` mandatory; `effective_date` captured wherever the measure has a start date; dedupe to one event per decision.

### Domain 10 — Global Central-Bank Policy & FX-Oversight Events `[Required]`
Foreign monetary-policy decisions and official FX oversight are **first-order drivers of KES FX and capital flows** into a small open economy. Where Domain 7 stores the *rate levels* as daily series, this domain captures the discrete *decisions and communications* (with `tone`, `delta`, guidance) that move markets on the day. These **reuse the `events` table** with the foreign-CB vocabulary in A.4.2.
- **Event types (`event_type`) and what they cover:**
  | Type | Covers |
  |---|---|
  | `cb_policy_decision` | Rate decisions (FOMC / BoE MPC / BoJ Policy Board / ECB Governing Council) |
  | `cb_forward_guidance` | Statements, dot plots, guidance on the future rate path |
  | `cb_minutes` | Meeting minutes / summaries of opinions |
  | `cb_qe_balance_sheet` | Asset purchase / QE-QT, YCC, balance-sheet policy |
  | `cb_fx_intervention_foreign` | Official FX intervention (e.g. Japan MoF/BoJ yen intervention) |
  | `fx_manipulation_report` | US Treasury semi-annual currency / macroeconomic report on trading partners |
  | `trade_policy_intl` | External trade actions affecting Kenya's terms of trade |
- **Bodies by jurisdiction:**
  | Jurisdiction | Bodies / publications |
  |---|---|
  | USA | Federal Reserve & FOMC (statements, minutes, dot plot); U.S. Treasury (semi-annual currency-manipulation / FX report); Office of the U.S. Trade Representative (USTR) trade actions & AGOA reviews |
  | UK | Bank of England & MPC (Bank Rate decisions, Monetary Policy Report, minutes) |
  | Japan | Bank of Japan Policy Board (policy-rate/YCC decisions, Outlook Report, Summary of Opinions); Ministry of Finance (MoF) FX-intervention notices; Ministry of Economy, Trade and Industry (METI) trade measures |
  | Euro area | European Central Bank Governing Council (rate decisions, press conferences, accounts) |
- **Coverage:** ≥ 4 years of scheduled meetings for Fed/BoE/BoJ/ECB + material FX-oversight publications (US Treasury FX reports twice-yearly; MoF intervention notices as they occur).
- **Method:** fetch official statement/minutes → extract resulting rate level (`value`), change (`delta`), and stance (`tone` = `hawkish`/`neutral`/`dovish`) → **human verification**. `raw_text` retains the issuing body and jurisdiction.
- **Quality:** `event_type`, `decision_date`, `source_url` mandatory; for `cb_policy_decision`, `value` and `delta` required; for `fx_manipulation_report`, capture the monitoring-list / designation status in `raw_text`; dedupe to one event per body per meeting date.

### Domain 11 — Global Financial-Regulation, FX-Conduct & Benchmark Reform `[Required]`
Rules governing global markets, FX conduct, and interest-rate benchmarks affect how Kenyan external debt is priced, how KES is traded by international banks, and the cost/availability of offshore capital. These **reuse the `events` table** with the global-regulation vocabulary in A.4.2.
- **Event types (`event_type`) and what they cover:**
  | Type | Covers |
  |---|---|
  | `reg_market_rule` | Market-structure / conduct rules (MiFIR, SEC & CFTC rulemakings, FCA/FSA rules) |
  | `reg_fx_global_code` | Global FX Committee (GFXC) FX Global Code updates & adherence guidance |
  | `reg_benchmark_reform` | LIBOR transition, SOFR/SONIA/TONA/€STR adoption, TIBOR/JBA reform |
  | `reg_enforcement` | Material enforcement actions / fines shaping market conduct |
- **Bodies by jurisdiction:**
  | Jurisdiction | Bodies / frameworks |
  |---|---|
  | UK | Financial Conduct Authority (FCA); UK MiFIR / Markets in Financial Instruments Regulation; Bank of England Working Group on Sterling Risk-Free Reference Rates (SONIA) |
  | USA | Securities and Exchange Commission (SEC); Commodity Futures Trading Commission (CFTC); National Futures Association (NFA, self-regulatory); Alternative Reference Rates Committee (ARRC / SOFR) |
  | Japan | Financial Services Agency (FSA); Japan Securities Dealers Association (JSDA, self-regulatory); Cross-Industry Committee on Japanese Yen Interest Rate Benchmarks (TONA / TORF, JBA TIBOR reform) |
  | Global / EU | Global Foreign Exchange Committee (GFXC) & FX Global Code; European MiFID II / MiFIR; IOSCO benchmark principles |
- **Benchmark-reform focus:** track the deprecation of IBORs and adoption of risk-free rates — **USD → SOFR** (ARRC/CFTC/Fed), **GBP → SONIA** (BoE/FCA), **JPY → TONA/TORF** (BoJ/JBA), **EUR → €STR** (ECB) — because Kenya's Eurobonds, syndicated loans, and bank funding reference these benchmarks.
- **Coverage:** ≥ 4 years of material rule changes, FX Global Code revisions, and benchmark-transition milestones.
- **Method:** fetch regulator/committee publication → classify `event_type` → record `effective_date` (rule commencement / benchmark cessation date) and `tone` where a tightening/easing bias applies → **human verification**. `raw_text` retains body, jurisdiction, and affected benchmark/instrument.
- **Quality:** `event_type`, `decision_date`, `source_url` mandatory; `effective_date` captured wherever the rule or benchmark milestone has a commencement/cessation date; dedupe to one event per publication.

## A.6 Curation & Quality Standards (apply to every dataset)

1. **Schema validation** — enforce required columns and types before load; reject rows failing `value`/target presence rules.
2. **Idempotent dedupe** — collapse to the table's unique key; last-writer-wins only with explicit version note.
3. **Units & currency normalization** — financials in **KES thousands** (matching sample data scale, e.g. SCOM `net_profit=32000`); document any source in millions and convert.
4. **Corporate-action policy (equities)** — decide and document: store **adjusted close** (preferred for returns) or raw close + a separate adjustment factor. Capture dividends/splits/rights as notes for reproducibility.
5. **Date hygiene** — all dates ISO `YYYY-MM-DD`; reconcile CBK's `dd/mm/yyyy` format (the CBK FX parser handles this).
6. **Lineage** — every batch records `source`, `ingested_at`, `source_version`, `checksum`, `raw_uri` in `ingest_runs`; raw payloads saved as Parquet/HTML snapshots.
7. **Freshness flags** — mark stale series; partial publishes allowed with `data_freshness` indicators (per [technical.md](technical.md) graceful degradation).
8. **Gap detection** — using the calendar, detect and report missing business-day rows.
9. **Provenance for events** — `source_url` mandatory; `raw_text` retained.

## A.7 Deliverables (master list)

- Curated, loadable CSV/Parquet datasets for all core tables (FX, events incl. government decisions, **foreign central-bank decisions, and global financial-regulation/benchmark-reform events**, policy_rates incl. **global macro**, equities, financials, **company_announcements**) + reference data.
- `company_announcements` table created and populated.
- `ingest_runs` lineage table + populated run records.
- **Data dictionary** (`docs/data_dictionary.md`) and **source register** (`docs/source_register.md`) — the source register enumerates the global authorities (Fed/FOMC, BoE, BoJ, ECB, US Treasury, USTR, FCA, SEC, CFTC, NFA, FSA, JSDA, GFXC) with URL, licence/terms, cadence, and fallback.
- **Data quality report** per dataset (coverage, gaps, dedupe stats, validation pass rate).
- Backfilled SQLite DB validated by `GET /signals`, `/forecast`, `/backtest`.
- Repeatable collection scripts under `scripts/` with documented run instructions.

## A.8 Effort Summary (see Part B for detail)

| Workstream | Tasks | Est. effort (person-days) |
|---|---|---|
| WS0 Foundations & governance | 3 | 4.5 |
| WS1 Reference / master data | 3 | 4.0 |
| WS2 FX collection & backfill | 2 | 3.0 |
| WS3 Policy & macro events | 3 | 7.0 |
| WS4 Policy rate series | 1 | 2.0 |
| WS5 Equities EOD + corp actions | 2 | 4.5 |
| WS6 Half-year financials (CORE) | 3 | 9.0 |
| WS7 Global macro (mandatory) | 2 | 4.0 |
| WS8 Company announcements (CORE) | 2 | 5.5 |
| WS9 Government decisions & fiscal/regulatory | 2 | 4.0 |
| WS10 QA / validation harness | 2 | 4.0 |
| WS11 Packaging & handover | 1 | 2.0 |
| WS12 Global central-bank & FX-oversight events | 2 | 4.0 |
| WS13 Global financial-regulation & benchmark reform | 2 | 4.0 |
| **Total** | **30** | **61.5 (~13 working weeks for 1 engineer; ~4.5 weeks for a 3-person team)** |

> Estimates assume one mid/senior data engineer per task unless noted. Effort = hands-on work; add ~20% buffer for review cycles and source access delays. T-shirt size: S ≤ 1d, M = 1–2d, L = 3–4d.

---

# PART B — TASK-BY-TASK SPECIFICATION (Gherkin)

> Conventions: each task has an **ID**, **objective**, **owner**, **dependencies**, **effort**, **deliverables**, and **Gherkin** acceptance criteria. "Loadable" means the file passes the relevant `parse_*_csv` contract and inserts via the corresponding ingest function without error. All `Given/When/Then` are the contractual definition of done.

## Workstream 0 — Foundations & Governance

### WS0-T1 — Add `ingest_runs` lineage table & wrapper
- **Objective:** Create the `ingest_runs` lineage table and record one row per collection batch.
- **Owner:** Senior Data Engineer · **Depends on:** none · **Effort:** M (1.5d) · **Size:** M
- **Deliverables:** schema statement added to the database schema; a helper that opens/closes a run; populated rows for every ingest.

```gherkin
Feature: Ingestion lineage tracking
  As a data engineer
  I want every ingestion batch recorded with provenance
  So that any number in the system is auditable end to end

  Scenario: Lineage table is created on init
    Given a fresh database
    When init_db() runs
    Then a table "ingest_runs" exists
    And it has columns source, dataset, started_at, finished_at, status, rows_in, rows_loaded, rows_rejected, checksum, raw_uri, source_version, error

  Scenario: A successful batch records a run
    Given an FX CSV with 100 valid rows
    When the batch is ingested
    Then exactly one ingest_runs row is written
    And status = "success"
    And rows_loaded equals the number of newly inserted rows
    And checksum and raw_uri are non-null

  Scenario: A failed batch records the failure
    Given an FX CSV that fails schema validation
    When the batch is ingested
    Then one ingest_runs row is written with status = "failed"
    And the error column contains the validation message
    And no rows are written to fx_rates_daily
```

### WS0-T2 — Data dictionary & source register
- **Objective:** Author `docs/data_dictionary.md` (every table/field/type/rule) and `docs/source_register.md` (source, URL, licence/terms, cadence, owner, fallback).
- **Owner:** Data Engineer + Domain Reviewer · **Depends on:** none · **Effort:** M (1.5d) · **Size:** M
- **Deliverables:** two markdown docs reviewed and signed off.

```gherkin
Feature: Data documentation
  Scenario: Data dictionary covers all canonical tables
    Given the canonical schema defined in this specification
    When the data dictionary is reviewed
    Then every table (events, fx_rates_daily, policy_rates_daily, equities_prices_daily, financials_half_year, ingest_runs) is documented
    And every field has type, required-flag, and a quality rule

  Scenario: Source register records licensing
    Given each external source used for collection
    Then the source register lists its URL, licence/terms status, cadence, and fallback
    And any source requiring a paid licence is flagged "BLOCKED pending clearance"
```

### WS0-T3 — Raw snapshot zone (Parquet/HTML)
- **Objective:** Establish `data/raw/<source>/<date>/` snapshotting so every fetch is reproducible.
- **Owner:** Data Engineer · **Depends on:** WS0-T1 · **Effort:** S (1.0d) · **Size:** S

```gherkin
Feature: Reproducible raw snapshots
  Scenario: Each remote fetch is snapshotted
    Given a remote fetch from any source
    When the fetch completes
    Then the raw payload is saved under data/raw/<source>/<YYYY-MM-DD>/
    And the ingest_runs.raw_uri points to that file
    And re-running curation from the snapshot yields byte-identical curated output
```

## Workstream 1 — Reference / Master Data

### WS1-T1 — NSE entity master
- **Objective:** Build canonical entity master: `ticker`, legal_name, sector, fiscal_year_end, listing_status, ticker_change_history.
- **Owner:** Data Analyst + Domain Reviewer · **Depends on:** none · **Effort:** M (2.0d) · **Size:** M
- **Deliverables:** `data/reference/nse_entities.csv` + doc of fiscal calendars per ticker.

```gherkin
Feature: NSE entity master
  Scenario: Canonical tickers for in-scope companies
    Given the list of in-scope companies for the financials workstream
    Then each company has exactly one canonical upper-case ticker
    And legal_name, sector, and fiscal_year_end are populated

  Scenario: Ticker join integrity
    Given any ticker present in financials_half_year or equities_prices_daily
    Then that ticker exists in the entity master
    And no orphan tickers exist
```

### WS1-T2 — Currency master
- **Objective:** Define supported pairs and metadata.
- **Owner:** Data Engineer · **Depends on:** none · **Effort:** S (0.5d) · **Size:** S

```gherkin
Feature: Currency master
  Scenario: Supported pairs are defined
    Then USDKES, EURKES, GBPKES exist with base, quote, and decimals
    And every pair used in fx_rates_daily exists in the currency master
```

### WS1-T3 — NSE trading calendar & Kenya holidays
- **Objective:** Provide a business-day calendar for gap detection and freshness.
- **Owner:** Data Engineer · **Depends on:** none · **Effort:** M (1.5d) · **Size:** M
- **Deliverables:** `data/reference/nse_calendar.csv` (≥ 4 years).

```gherkin
Feature: Trading calendar
  Scenario: Calendar spans the backfill window
    Given the required backfill window of at least 4 years
    Then the calendar lists every trading day and flags public holidays

  Scenario: Calendar drives gap detection
    Given a daily FX series and the calendar
    When gap detection runs
    Then every missing trading day is reported as a gap
    And weekends/holidays are not reported as gaps
```

## Workstream 2 — FX Collection & Backfill

### WS2-T1 — FX daily backfill (USDKES, EURKES, GBPKES)
- **Objective:** Collect ≥ 4 years daily rates, curate to `fx_rates_daily` contract.
- **Owner:** Data Engineer · **Depends on:** WS1-T2, WS1-T3 · **Effort:** M (2.0d) · **Size:** M
- **Deliverables:** `data/curated/fx_rates_daily.csv` loadable via the FX ingest contract.

```gherkin
Feature: FX historical backfill
  Background:
    Given the currency master and trading calendar are available

  Scenario: Backfill meets coverage and contract
    Given collected FX data for USDKES, EURKES, GBPKES
    When the curated CSV is produced
    Then it contains columns pair, date, rate, source
    And every date is ISO formatted
    And every rate is greater than zero
    And it covers at least 4 years per pair

  Scenario: Deduplicated on (pair, date)
    Given the curated FX CSV
    When loaded into fx_rates_daily
    Then no UNIQUE(pair, date) constraint is violated
    And re-loading the same file inserts zero new rows

  Scenario: Gaps are within tolerance
    When gap detection runs against the calendar
    Then missing-trading-day gaps are below the agreed tolerance
    And each remaining gap is documented in the quality report
```

### WS2-T2 — FX daily incremental connector validation
- **Objective:** Verify the CBK FX connector yields contract-valid rows for daily top-ups.
- **Owner:** Data Engineer · **Depends on:** WS2-T1 · **Effort:** S (1.0d) · **Size:** S

```gherkin
Feature: FX incremental ingestion
  Scenario: Remote fetch returns valid records
    When the CBK FX fetch runs against a saved CBK snapshot
    Then every record maps to USDKES, EURKES or GBPKES
    And each has an ISO date and a positive rate
    And source = "cbk"

  Scenario: Daily top-up is idempotent
    Given today's FX already ingested
    When the remote ingest runs again
    Then inserted = 0
```

## Workstream 3 — Policy & Macro Events

### WS3-T1 — CBK MPC / CBR decision history
- **Objective:** Curate ≥ 4 years of CBR decisions into `events` with verified `value`, `delta`, `effective_date`, `tone`.
- **Owner:** Data Analyst + Domain Reviewer · **Depends on:** WS0-T2 · **Effort:** L (3.0d) · **Size:** L
- **Deliverables:** `data/curated/events_cbr.csv` loadable via announcements/events ingest.

```gherkin
Feature: CBR decision events
  Scenario: Each MPC decision is captured and verified
    Given CBK MPC press releases for the backfill window
    When events are extracted and human-verified
    Then each event has event_type = "policy_rate_cbr"
    And value equals the resulting CBR level in percent
    And delta equals the change in percentage points (bps divided by 100)
    And decision_date and source_url are non-null

  Scenario: Tone classification
    Given a decision that raised the rate
    Then tone = "hawkish"
    Given a decision that cut the rate
    Then tone = "dovish"
    Given a decision that held the rate
    Then tone = "neutral"

  Scenario: No duplicate decisions
    Given the curated CBR events
    Then there is at most one policy_rate_cbr event per decision_date
```

### WS3-T2 — Treasury auctions (T-bill / T-bond)
- **Objective:** Capture auction result summaries as `treasury_tbill` / `treasury_bond` events.
- **Owner:** Data Analyst · **Depends on:** WS0-T2 · **Effort:** M (2.0d) · **Size:** M

```gherkin
Feature: Treasury auction events
  Scenario: Auction summaries are structured
    Given National Treasury / CBK auction result pages
    When events are extracted
    Then each event_type is "treasury_tbill" or "treasury_bond"
    And value captures the weighted average rate where available
    And decision_date and source_url are non-null
```

### WS3-T3 — KNBS inflation & GDP prints
- **Objective:** Capture monthly CPI/inflation and quarterly GDP as `macro_inflation` / `macro_gdp` events.
- **Owner:** Data Analyst · **Depends on:** WS0-T2 · **Effort:** M (2.0d) · **Size:** M

```gherkin
Feature: KNBS macro prints
  Scenario: Inflation prints captured monthly
    Given KNBS CPI/inflation releases for the backfill window
    Then there is one macro_inflation event per published month
    And value equals the headline inflation rate in percent

  Scenario: GDP prints captured
    Given KNBS GDP releases
    Then each macro_gdp event has value and decision_date populated
```

## Workstream 4 — Policy Rate Series

### WS4-T1 — Kenya CBR daily step series builder
- **Objective:** Derive a daily `policy_rates_daily` series (`source=cbk`, `series=CBR`) by carrying forward CBR decisions between MPC meetings.
- **Owner:** Data Engineer · **Depends on:** WS3-T1 · **Effort:** M (2.0d) · **Size:** M
- **Note:** the ECB/IMF SDMX series are handled separately; this task adds the local Kenya daily series.

```gherkin
Feature: CBR daily series
  Scenario: Decisions become a daily step series
    Given verified policy_rate_cbr events over the backfill window
    When the daily series is built
    Then every calendar date has exactly one CBR value
    And the value equals the most recent decision on or before that date
    And rows load into policy_rates_daily without violating UNIQUE(source, series, date)

  Scenario: No look-ahead leakage
    Given a decision effective on a future date
    Then dates before the effective_date use the prior CBR level
```

## Workstream 5 — Equities EOD + Corporate Actions

### WS5-T1 — Equities EOD backfill
- **Objective:** Collect ≥ 3 years EOD close+volume for in-scope tickers, curate to `equities_prices_daily`.
- **Owner:** Data Engineer · **Depends on:** WS1-T1, WS1-T3 · **Effort:** L (3.0d) · **Size:** L
- **Deliverables:** `data/curated/equities_prices_daily.csv` loadable via the equities ingest contract.

```gherkin
Feature: Equities EOD backfill
  Scenario: Coverage and contract
    Given EOD data for the in-scope tickers
    Then the curated CSV has columns ticker, date, close, volume, source
    And every ticker exists in the entity master
    And each ticker covers at least 3 years aligned to its financial periods

  Scenario: Dedupe and dates
    When loaded into equities_prices_daily
    Then no UNIQUE(ticker, date) violation occurs
    And every date is ISO formatted and a trading day on the calendar
```

### WS5-T2 — Corporate-action adjustment policy
- **Objective:** Decide & apply adjustment policy (dividends, splits, bonus, rights); document and store adjustment factors.
- **Owner:** Senior Data Engineer + Domain Reviewer · **Depends on:** WS5-T1 · **Effort:** M (1.5d) · **Size:** M

```gherkin
Feature: Corporate-action handling
  Scenario: Adjustment policy is applied consistently
    Given documented corporate actions for in-scope tickers
    When the adjustment policy is applied
    Then stored close prices follow the documented policy (adjusted close or raw + factor)
    And the policy choice is recorded in the data dictionary

  Scenario: Returns continuity across a split
    Given a stock split event for a ticker
    When daily returns are computed from the curated series
    Then no artificial jump appears on the split date
```

## Workstream 6 — Half-Year Financials (CORE)

### WS6-T1 — Half-year P&L collection & transcription
- **Objective:** Transcribe ≥ 6–8 half-years of P&L per in-scope company from official results into the `financials_half_year` contract.
- **Owner:** Data Analyst (×2) + Domain Reviewer · **Depends on:** WS1-T1 · **Effort:** L (4.0d) · **Size:** L
- **Deliverables:** `data/curated/financials_half_year.csv` loadable via the financials ingest contract.

```gherkin
Feature: Half-year P&L collection
  Background:
    Given the NSE entity master with fiscal calendars

  Scenario: Contract and target presence
    Given transcribed half-year results
    Then the CSV has columns ticker, period_start, period_end, report_date, net_profit, profit_before_tax, revenue, eps
    And every row has net_profit OR profit_before_tax populated
    And net_profit (primary target) is populated wherever the source reports it

  Scenario: Period integrity
    Given a company with a Jan-Dec fiscal year
    Then H1 periods are period_start within January and period_end within June
    And H2 periods are period_start within July and period_end within December
    And period boundaries follow that company's documented fiscal calendar

  Scenario: Uniqueness
    When loaded into financials_half_year
    Then no UNIQUE(ticker, period_start, period_end) violation occurs

  Scenario: Backtestable depth
    Given the curated financials
    Then each in-scope ticker has at least 6 half-year observations
    And at least one ticker (e.g. SCOM) has a complete unbroken history
```

### WS6-T2 — Units, currency & sign normalization
- **Objective:** Normalize all monetary fields to **KES thousands** (matching sample scale) and correct signs (losses negative).
- **Owner:** Data Engineer · **Depends on:** WS6-T1 · **Effort:** M (2.0d) · **Size:** M

```gherkin
Feature: Financials normalization
  Scenario: Consistent monetary units
    Given source results reported in KES millions
    When normalization runs
    Then values are converted to KES thousands
    And the scale is consistent across all tickers and periods

  Scenario: Loss representation
    Given a period where the company made a loss
    Then net_profit is stored as a negative number

  Scenario: Spot-check against source
    Given 10 randomly sampled rows
    When compared to the original published statements
    Then each value matches within rounding tolerance
```

### WS6-T3 — Half-year feature readiness check
- **Objective:** Verify the curated data lets the engine compute the half-year window features (FX aggregates, event counts/last-delta/days-since, equity aggregates, lags, **global macro, company announcements, government decisions, foreign central-bank decisions, global regulation/benchmark reform**) defined in this specification.
- **Owner:** Data Engineer · **Depends on:** WS2-T1, WS3-T1, WS5-T1, WS6-T2, WS7-T1, WS8-T2, WS9-T1, WS12-T1, WS13-T1 · **Effort:** L (3.0d) · **Size:** L

```gherkin
Feature: Half-year feature readiness
  Scenario: Window aggregation produces no empty features
    Given a company-half-year training row
    When features are aggregated over its half-year window
    Then FX mean/return/volatility are computable from fx_rates_daily
    And event counts, last delta, and days-since-last-decision are computable from events
    And global macro features (US policy rate, US 10Y, Brent oil, USD index) are computable from policy_rates_daily
    And company announcement counts by type over the window are computable from company_announcements
    And government fiscal/regulatory event features are computable from events
    And foreign central-bank decision features (last FOMC/BoE/BoJ/ECB delta and tone, days-since) are computable from events
    And global regulation/benchmark-reform event counts over the window are computable from events
    And lagged net_profit from prior half-years is available

  Scenario: Forecast endpoint returns a value (P&L target)
    Given the backfilled database
    When GET /forecast?scope=financials&ticker=SCOM&target=net_profit is called
    Then a point_estimate is returned
    And an expected_range is returned

  Scenario: Forecast endpoint returns a value (stock-price target)
    Given the backfilled database with equities EOD for SCOM
    When GET /forecast?scope=equities&ticker=SCOM&target=close is called
    Then a point_estimate is returned
    And an expected_range is returned

  Scenario: Backtest has enough history
    When GET /backtest?scope=financials&ticker=SCOM&target=net_profit is called
    Then n is at least 5
    And mae, rmse, direction_accuracy and coverage are non-null
```

## Workstream 7 — Global Macro (Mandatory)

### WS7-T1 — Global rates, yields & inflation backfill
- **Objective:** Collect ≥ 4 years of mandatory global macro series (US Fed funds, US 10Y/2Y yields, US CPI, ECB/BoE policy rates, World Bank GDP/external indicators) into `policy_rates_daily` via FRED/SDMX.
- **Owner:** Data Engineer · **Depends on:** WS0-T1 · **Effort:** M (2.0d) · **Size:** M
- **Deliverables:** FRED connector added; `data/curated/global_macro_rates.csv` loadable via the policy-rates ingest contract.

```gherkin
Feature: Global macro rates backfill
  Scenario: Mandatory series are collected
    Given access to FRED and SDMX endpoints
    When the global macro backfill runs
    Then policy_rates_daily contains FEDFUNDS, DGS10, US CPI, and ECB main refinancing series
    And each series covers at least 4 years
    And every row has source, series, date, value and unit populated

  Scenario: Carry-forward to daily for monthly series
    Given a monthly CPI series
    When it is expanded to daily for window aggregation
    Then each calendar date carries the most recent published value
    And no look-ahead value is used before its publication date

  Scenario: Idempotent load
    When the curated global macro CSV is loaded twice
    Then no UNIQUE(source, series, date) violation occurs
    And the second load inserts zero new rows
```

### WS7-T2 — Global commodities, oil & USD index
- **Objective:** Collect ≥ 4 years of Brent crude oil, USD index (trade-weighted/DXY proxy), and optional food/fertilizer indices into `policy_rates_daily`.
- **Owner:** Data Engineer · **Depends on:** WS7-T1 · **Effort:** M (2.0d) · **Size:** M

```gherkin
Feature: Commodities and USD index
  Scenario: Oil and USD index collected
    Given access to FRED commodity and FX-index series
    When the backfill runs
    Then policy_rates_daily contains Brent oil (unit usd_per_barrel) and a USD index (unit index)
    And each series covers at least 4 years

  Scenario: Values are sane
    Given the curated commodities CSV
    Then every Brent oil value is greater than zero
    And every USD index value is greater than zero
    And dates are ISO formatted
```

## Workstream 8 — Company Announcements (CORE)

### WS8-T1 — `company_announcements` table, taxonomy & ingest contract
- **Objective:** Create the ticker-keyed `company_announcements` table (A.4.7), the `announcement_type` controlled vocabulary (Domain 8), and a `parse_company_announcements_csv` ingest contract mirroring the other ingest modules.
- **Owner:** Senior Data Engineer · **Depends on:** WS0-T1, WS1-T1 · **Effort:** M (1.5d) · **Size:** M
- **Deliverables:** schema statement added to the database schema; a dedicated ingest module; contract tests.

```gherkin
Feature: Company announcements schema and contract
  Scenario: Table is created on init
    Given a fresh database
    When init_db() runs
    Then a table "company_announcements" exists
    And it has columns ticker, announcement_type, announcement_date, effective_date, headline, value, currency, counterparty, sentiment, source_url, raw_text, ingested_at
    And it enforces UNIQUE(ticker, announcement_type, announcement_date, headline)

  Scenario: Controlled vocabulary is enforced
    Given a row whose announcement_type is not in the Domain 8 vocabulary
    When the ingest contract validates it
    Then the row is rejected with a clear message

  Scenario: Required fields enforced
    Given a row missing ticker, announcement_date, headline or source_url
    When parsed
    Then a ValueError is raised naming the missing field
```

### WS8-T2 — Company announcement collection & curation
- **Objective:** Collect ≥ 4 years of material announcements for in-scope tickers (M&A, market expansion, product launches, capital raises, dividends, profit warnings, leadership changes, etc.), classify and human-verify, curate to the contract.
- **Owner:** Data Analyst (×2) + Domain Reviewer · **Depends on:** WS8-T1 · **Effort:** L (4.0d) · **Size:** L
- **Deliverables:** `data/curated/company_announcements.csv` loadable; classification guide documenting each `announcement_type`.

```gherkin
Feature: Company announcement collection
  Background:
    Given the company_announcements contract and the NSE entity master

  Scenario: Coverage and contract
    Given collected announcements for the in-scope tickers
    Then every ticker exists in the entity master
    And every row has a valid announcement_type from the Domain 8 vocabulary
    And announcement_date, headline and source_url are non-null
    And each in-scope ticker has at least 4 years of announcement history

  Scenario: Mandatory profit warnings are captured
    Given a company that issued a profit warning in the window
    Then a row with announcement_type = "corp_profit_warning" exists for that ticker and date
    And sentiment = "negative"

  Scenario: M&A and expansion are structured
    Given a merger, acquisition or new-market-entry announcement
    Then announcement_type is corp_mna or corp_market_expansion
    And counterparty is populated for M&A
    And value (deal/capex size) is captured where disclosed

  Scenario: Deduplication
    When the curated file is loaded
    Then no UNIQUE(ticker, announcement_type, announcement_date, headline) violation occurs
```

## Workstream 9 — Government Decisions & Fiscal/Regulatory

### WS9-T1 — Fiscal & tax decisions (budget, Finance Act, tax changes)
- **Objective:** Curate ≥ 4 years of national budget statements, Finance Acts and tax changes into `events` using the `gov_*` vocabulary, with verified `value`/`delta`/`effective_date`.
- **Owner:** Data Analyst + Domain Reviewer · **Depends on:** WS0-T2, WS3-T1 · **Effort:** M (2.0d) · **Size:** M
- **Deliverables:** `data/curated/events_government_fiscal.csv` loadable via events/announcements ingest.

```gherkin
Feature: Fiscal and tax decisions
  Scenario: Budget and tax events are structured
    Given National Treasury budget statements and Finance Acts for the window
    When events are extracted and human-verified
    Then each event_type is one of gov_fiscal_budget or gov_tax_change
    And decision_date and source_url are non-null
    And effective_date is captured where the measure has a start date

  Scenario: Tax rate changes carry magnitude
    Given a VAT or corporate-tax rate change
    Then value equals the new rate in percent
    And delta equals the change in percentage points
```

### WS9-T2 — Trade, subsidy/price-control & sector-regulation decisions
- **Objective:** Curate ≥ 4 years of trade-policy, subsidy/price-control, sector-regulation, debt-issuance and privatization announcements into `events`.
- **Owner:** Data Analyst · **Depends on:** WS0-T2 · **Effort:** M (2.0d) · **Size:** M

```gherkin
Feature: Trade, subsidy and regulatory decisions
  Scenario: Decisions classified to the gov vocabulary
    Given Gazette notices, regulator releases and Treasury debt programmes
    When events are extracted
    Then each event_type is one of gov_trade_policy, gov_subsidy_pricecontrol, gov_sector_regulation, gov_debt_issuance, gov_infrastructure_spend, gov_privatization, gov_legislation or gov_public_wage
    And decision_date and source_url are non-null

  Scenario: Sector tagging for downstream features
    Given a sector-specific regulation (e.g. telecom or banking)
    Then raw_text retains the sector context for feature engineering
    And effective_date is captured where stated

  Scenario: No duplicate decisions
    Given the curated government events
    Then there is at most one event per decision_date and event_type and source_url
```

## Workstream 12 — Global Central-Bank & FX-Oversight Events

### WS12-T1 — Foreign central-bank decision history (Fed/FOMC, BoE, BoJ, ECB)
- **Objective:** Curate ≥ 4 years of foreign monetary-policy decisions into `events` using the `cb_*` vocabulary, with verified resulting rate `value`, `delta`, and `tone`.
- **Owner:** Data Analyst + Domain Reviewer · **Depends on:** WS0-T2, WS7-T1 · **Effort:** M (2.0d) · **Size:** M
- **Deliverables:** `data/curated/events_global_centralbanks.csv` loadable via the events ingest contract.

```gherkin
Feature: Foreign central-bank decisions
  Scenario: Each scheduled meeting is captured and verified
    Given FOMC, BoE MPC, BoJ Policy Board and ECB Governing Council statements for the window
    When events are extracted and human-verified
    Then each event_type is one of cb_policy_decision, cb_forward_guidance, cb_minutes or cb_qe_balance_sheet
    And for cb_policy_decision, value equals the resulting policy rate in percent
    And delta equals the change in percentage points
    And decision_date and source_url are non-null
    And raw_text records the issuing body and jurisdiction

  Scenario: Tone classification
    Given a decision that raised the rate
    Then tone = "hawkish"
    Given a decision that cut the rate
    Then tone = "dovish"
    Given a decision that held the rate
    Then tone = "neutral"

  Scenario: No duplicate decisions
    Given the curated central-bank events
    Then there is at most one cb_policy_decision per body per decision_date
```

### WS12-T2 — Official FX-oversight publications (US Treasury FX report, MoF intervention, USTR)
- **Objective:** Capture ≥ 4 years of official FX-oversight and external-trade actions as `fx_manipulation_report`, `cb_fx_intervention_foreign` and `trade_policy_intl` events.
- **Owner:** Data Analyst · **Depends on:** WS0-T2 · **Effort:** M (2.0d) · **Size:** M

```gherkin
Feature: Global FX oversight and trade actions
  Scenario: US Treasury currency report captured
    Given the U.S. Treasury semi-annual FX / macroeconomic report releases
    When events are extracted
    Then each event_type is fx_manipulation_report
    And raw_text records the monitoring-list / designation status of relevant trading partners
    And decision_date and source_url are non-null

  Scenario: Japan MoF intervention captured
    Given a Ministry of Finance / Bank of Japan yen-intervention notice
    Then an event with event_type = cb_fx_intervention_foreign exists
    And value captures the intervention amount where disclosed

  Scenario: External trade actions captured
    Given a USTR or METI trade measure affecting Kenya's terms of trade
    Then an event with event_type = trade_policy_intl exists
    And effective_date is captured where the measure has a start date
```

## Workstream 13 — Global Financial-Regulation & Benchmark Reform

### WS13-T1 — Market-regulation & FX-conduct events (SEC, CFTC, NFA, FCA, FSA, MiFIR, GFXC)
- **Objective:** Curate ≥ 4 years of material market-structure/conduct rules and FX Global Code updates into `events` using the `reg_market_rule` and `reg_fx_global_code` vocabulary.
- **Owner:** Data Analyst + Domain Reviewer · **Depends on:** WS0-T2 · **Effort:** M (2.0d) · **Size:** M
- **Deliverables:** `data/curated/events_global_regulation.csv` loadable via the events ingest contract.

```gherkin
Feature: Global market regulation and FX conduct
  Scenario: Rulemakings classified to the reg vocabulary
    Given SEC, CFTC, NFA, FCA and FSA publications and MiFIR measures for the window
    When events are extracted and human-verified
    Then each event_type is one of reg_market_rule, reg_fx_global_code or reg_enforcement
    And decision_date and source_url are non-null
    And effective_date is captured where the rule has a commencement date
    And raw_text records the issuing body and jurisdiction

  Scenario: FX Global Code updates captured
    Given a Global Foreign Exchange Committee (GFXC) FX Global Code revision
    Then an event with event_type = reg_fx_global_code exists
    And effective_date reflects the revision / adherence date

  Scenario: No duplicate rules
    Given the curated regulation events
    Then there is at most one event per publication and source_url
```

### WS13-T2 — Interest-rate benchmark-reform milestones (SOFR, SONIA, TONA, €STR)
- **Objective:** Capture ≥ 4 years of IBOR-transition and risk-free-rate adoption milestones (LIBOR cessation, SOFR/SONIA/TONA/€STR, TIBOR/JBA reform) as `reg_benchmark_reform` events.
- **Owner:** Data Analyst · **Depends on:** WS13-T1 · **Effort:** M (2.0d) · **Size:** M

```gherkin
Feature: Benchmark reform milestones
  Scenario: Transition milestones captured per benchmark
    Given ARRC/Fed (SOFR), BoE/FCA (SONIA), BoJ/JBA (TONA/TORF) and ECB (€STR) publications
    When events are extracted
    Then each event_type is reg_benchmark_reform
    And raw_text records the affected benchmark and jurisdiction
    And effective_date reflects the cessation / commencement date

  Scenario: LIBOR cessation captured
    Given the panel-LIBOR cessation announcements
    Then a reg_benchmark_reform event records the cessation date per currency setting
    And source_url is non-null
```

## Workstream 10 — QA / Validation Harness

### WS10-T1 — Automated data-contract & quality tests
- **Objective:** Provide contract tests for every curated dataset + quality assertions (nulls, ranges, dupes, target presence).
- **Owner:** Data Engineer · **Depends on:** WS2–WS9, WS12, WS13 · **Effort:** M (2.0d) · **Size:** M

```gherkin
Feature: Automated data quality gate
  Scenario: All curated files pass contract tests
    Given the curated CSVs for fx, events, policy_rates, equities, financials, company_announcements
    When pytest runs
    Then every parse_*_csv contract passes
    And quality assertions (no nulls in required cols, ranges valid, no duplicate keys) pass

  Scenario: Quality regression fails the build
    Given a curated file with a duplicate primary key
    When the quality gate runs
    Then the build fails with a clear message identifying the file and key
```

### WS10-T2 — Per-dataset data quality report
- **Objective:** Produce `docs/data_quality_report.md` with coverage, gaps, dedupe stats, validation pass rates per dataset.
- **Owner:** Data Analyst · **Depends on:** WS10-T1 · **Effort:** M (2.0d) · **Size:** M

```gherkin
Feature: Data quality reporting
  Scenario: Report covers every dataset
    Then the report lists, per dataset: row count, date coverage, gap count, dedupe count, % required-fields populated
    And any dataset below the agreed coverage threshold is flagged with a remediation note
```

## Workstream 11 — Packaging & Handover

### WS11-T1 — Loaders, run-book & end-to-end load
- **Objective:** Provide repeatable scripts (extend `scripts/`) and a run-book; perform a full backfill load and smoke-test the API.
- **Owner:** Senior Data Engineer · **Depends on:** all · **Effort:** M (2.0d) · **Size:** M

```gherkin
Feature: Reproducible backfill and handover
  Scenario: One-command backfill
    Given a clean checkout and an empty database
    When the documented backfill command runs
    Then all core tables (fx, events, policy_rates, equities, financials, company_announcements) plus reference tables are populated
    And ingest_runs records one successful run per dataset

  Scenario: API smoke test passes after load
    When GET /health is called
    Then status = "ok"
    And GET /latest returns FX and latest event summaries
    And GET /signals?scope=fx&pair=USDKES returns a non-null level, vol_30d and trend
    And GET /forecast?scope=financials&ticker=SCOM&target=net_profit returns a point_estimate
    And GET /forecast?scope=equities&ticker=SCOM&target=close returns a point_estimate
```

---

## Appendix — Dependency & Sequencing Overview

```mermaid
graph TD
    WS0T1[WS0-T1 ingest_runs] --> WS0T3[WS0-T3 raw snapshots]
    WS0T2[WS0-T2 dictionary/register] --> WS3T1 & WS9T1
    WS1T1[WS1-T1 entity master] --> WS5T1 & WS6T1 & WS8T1
    WS1T2[WS1-T2 currency master] --> WS2T1
    WS1T3[WS1-T3 calendar] --> WS2T1 & WS5T1
    WS2T1[WS2-T1 FX backfill] --> WS2T2[WS2-T2 FX incremental] & WS6T3
    WS3T1[WS3-T1 CBR events] --> WS4T1[WS4-T1 CBR daily series] & WS6T3 & WS9T1
    WS3T2[WS3-T2 Treasury]
    WS3T3[WS3-T3 KNBS macro]
    WS5T1[WS5-T1 equities EOD] --> WS5T2[WS5-T2 corp actions] & WS6T3
    WS6T1[WS6-T1 financials] --> WS6T2[WS6-T2 normalize] --> WS6T3[WS6-T3 feature readiness]
    WS7T1[WS7-T1 global rates] --> WS7T2[WS7-T2 commodities/USD] & WS6T3
    WS8T1[WS8-T1 announcements schema] --> WS8T2[WS8-T2 announcements collection] --> WS6T3
    WS9T1[WS9-T1 fiscal/tax] --> WS6T3
    WS9T2[WS9-T2 trade/regulatory]
    WS7T1 --> WS12T1[WS12-T1 foreign CB decisions]
    WS12T1 --> WS6T3 & WS10T1
    WS12T2[WS12-T2 FX oversight] --> WS10T1
    WS13T1[WS13-T1 market regulation] --> WS13T2[WS13-T2 benchmark reform]
    WS13T1 & WS13T2 --> WS10T1
    WS6T3 --> WS10T1[WS10-T1 QA tests] --> WS10T2[WS10-T2 QA report] --> WS11T1[WS11-T1 handover]
```

**Critical path:** WS1-T1 → WS6-T1 → WS6-T2 → WS6-T3 → WS10 → WS11 (the half-year financials core). FX (WS2), Kenya events (WS3), **global macro (WS7)**, **company announcements (WS8)**, **government decisions (WS9)**, **foreign central-bank & FX-oversight events (WS12)** and **global financial-regulation & benchmark reform (WS13)** all feed feature readiness / QA and should be run in parallel by separate engineers/analysts to protect the timeline. Because WS8 (company announcements) and WS7 (global macro) are mandatory inputs to feature readiness, staff them early alongside the financials core rather than treating them as trailing work. WS12/WS13 (global central-bank and regulation/benchmark events) can be staffed in parallel by a macro/regulatory analyst since they depend only on foundations and global rates.
