# Abojani Insight — Data Requirements Specification (Implementation-Independent)

**Document type:** Business & analytical data requirements
**Status:** Draft
**Version:** 1.0
**Date:** 2026-07-01
**Relationship to other docs:** This document defines *what data is required and why*, independent of any specific database, schema, API, or codebase. The separate implementation specification (`data_specification.md`) maps these requirements onto the current engine. If the two ever disagree, **this document describes the need; the implementation doc describes the current build.**

---

## 1. Purpose & Reading Guide

This specification states the **data the product needs to exist and behave correctly**, expressed in domain terms (entities, measures, grain, history, quality). It deliberately avoids naming tables, columns, file formats, endpoints, or libraries so that it remains valid regardless of how the system is built or re-built.

- **Audience:** data collection/curation teams, analysts, domain reviewers, ML engineers, and any future implementation team.
- **What this is:** a durable statement of data need, sourcing, and quality.
- **What this is not:** a schema, an ingestion design, or an API contract. Those live in the implementation specification.

## 2. Business Context (Why the Data Exists)

Abojani Insight produces forward-looking financial intelligence for the Kenyan market. The primary analytical outcome is **forecasting the next half-year Profit & Loss (P&L) of listed companies**, supported by FX signals, equity signals, and a structured record of policy, government, and corporate events.

Data requirements are therefore driven by three questions:
1. **What do we predict?** Company half-year earnings (and, secondarily, FX and equity behaviour).
2. **What explains it?** The macro, monetary, fiscal, market, and company-specific conditions observed over the relevant period.
3. **What must we trust?** Every value must be sourced, dated, unit-consistent, and reproducible.

## 3. Scope of Data

### 3.1 In Scope (data the product must have)

| # | Data domain | Why it is needed |
|---|---|---|
| 1 | Currency exchange rates (KES pairs) | Direct driver of import costs, inflation, and earnings; core FX signal. |
| 2 | Domestic monetary policy decisions | Interest-rate environment shaping credit, yields, and demand. |
| 3 | Domestic macro indicators (inflation, growth) | Baseline economic conditions affecting all companies. |
| 4 | Government fiscal & regulatory decisions | Tax, trade, subsidy, and sector actions that move earnings and sectors. |
| 5 | Global macro & commodity conditions | Kenya is a price-taker and net oil importer; external rates/prices drive local outcomes. |
| 6 | Company financial results (half-year P&L) | The forecast target and its own history. |
| 7 | Company market prices (equities) | Market view of company prospects; return/volatility signals. |
| 8 | Company strategic announcements | Leading indicators of future earnings (expansion, M&A, capital actions, warnings). |
| 9 | Reference / master data | Stable identities, currency definitions, and market calendar to join everything reliably. |
| 10 | Provenance & quality records | Evidence of where each value came from and whether it can be trusted. |

### 3.2 Out of Scope (for this data effort)

| Item | Reason |
|---|---|
| Intraday / real-time market feeds | Forecast horizon is half-year; daily granularity is sufficient. |
| Customer-level or personally identifiable data | Not required; future bank use cases remain aggregate-only. |
| Presentation, dashboards, and reports | Consumption concern, not a data-requirement concern. |
| Model design and training data engineering | Downstream of data readiness. |

## 4. Cross-Cutting Data Requirements (apply to every domain)

These are **properties the data must have**, not how to enforce them.

| Requirement | Statement of need |
|---|---|
| **Identity** | Every company, currency pair, and series must have a stable, canonical identifier that does not change meaning over time. |
| **Time stamping** | Every observation must carry the date it refers to; every event must carry both the decision date and, where relevant, the effective date. |
| **Provenance** | Every value must be traceable to a named source and the original document/record it came from. |
| **Reproducibility** | It must be possible to reconstruct any curated value from retained source evidence. |
| **Unit & currency consistency** | Monetary values must be expressed in a single, documented unit and currency; mixed units are not acceptable. |
| **No look-ahead** | A value may only be attributed to a point in time if it was actually knowable at that time (publication/effective date governs). |
| **Deduplication** | Each real-world observation or decision must appear once; repeated loads must not multiply it. |
| **Completeness signalling** | Missing or stale data must be visible (flagged), not silently absent. |
| **Human verification for interpreted data** | Any value derived by interpreting text (policy tone, event magnitude, announcement type) must be reviewed by a qualified person. |
| **History depth** | Each domain must hold enough history to support multi-period backtesting (see per-domain requirements). |

## 5. Data Domains — Detailed Requirements

Each domain below is described as a **logical dataset**: the business entity, its grain (what one record represents), the measures/attributes required, history depth, sourcing intent, quality rules, and how it feeds the analytical outcome. No physical structures are implied.

### 5.1 Currency Exchange Rates

| Aspect | Requirement |
|---|---|
| Entity | Daily value of a KES currency pair. |
| Grain | One record per currency pair per date. |
| Mandatory coverage | USD/KES, EUR/KES, GBP/KES (extensible to others such as JPY/KES). |
| Required attributes | Pair identity, date, rate (close or representative mid), source. |
| History depth | At least 4 years, to support volatility and half-year aggregation across multiple periods. |
| Sourcing intent | Official central-bank published rates as the primary reference; a compliant commercial or manual source as fallback. |
| Quality rules | Positive rates; valid calendar dates; one value per pair/date; business-day gaps identified against a market calendar. |
| Analytical use | FX level, returns, rolling volatility, cumulative movement over a company's reporting window. |

### 5.2 Domestic Monetary Policy Decisions

| Aspect | Requirement |
|---|---|
| Entity | A discrete monetary-policy decision or communication. |
| Grain | One record per decision/communication. |
| Mandatory coverage | Policy/benchmark rate decisions; reserve/liquidity measures; official guidance. |
| Required attributes | Decision type, decision date, effective date (if applicable), resulting level and change (where numeric), stance/tone, source reference. |
| History depth | At least 4 years of decisions. |
| Sourcing intent | Central-bank policy communications and official rate publications. |
| Quality rules | Decision date and source mandatory; numeric decisions carry both level and change; tone verified; one record per decision. |
| Analytical use | Interest-rate environment, recency of last decision, magnitude/direction of change, stance indicators. |

### 5.3 Domestic Macro Indicators

| Aspect | Requirement |
|---|---|
| Entity | A published domestic macroeconomic indicator value (e.g. inflation, growth). |
| Grain | One record per indicator per published period. |
| Mandatory coverage | Consumer inflation (monthly); economic growth (periodic). |
| Required attributes | Indicator identity, reference period, published value, publication date, source. |
| History depth | At least 4 years. |
| Sourcing intent | National statistics authority and official releases. |
| Quality rules | Reference period distinct from publication date; values within plausible ranges; no look-ahead. |
| Analytical use | Cost-of-living and demand backdrop; inflation pressure features. |

### 5.4 Government Fiscal & Regulatory Decisions

| Aspect | Requirement |
|---|---|
| Entity | A government fiscal, tax, trade, subsidy, sector-regulatory, debt, or legislative decision. |
| Grain | One record per decision/announcement. |
| Mandatory coverage | National budget & expenditure decisions; tax changes; trade-policy actions; subsidies/price controls; sector regulations; sovereign debt actions; major legislation and directives. |
| Required attributes | Decision category, decision date, effective date (if any), affected sector(s) where relevant, magnitude where numeric (e.g. a new tax rate and its change), source reference, original wording retained. |
| History depth | At least 4 years. |
| Sourcing intent | Treasury/finance ministry, official gazette/legal publications, tax authority, and sector regulators. |
| Quality rules | Category, date, and source mandatory; effective date captured where stated; interpreted magnitude/impact human-verified; one record per decision. |
| Analytical use | Sector and macro shocks; changes to corporate cost base; regulatory pressure; fiscal stance. |

### 5.5 Global Macro & Commodity Conditions

| Aspect | Requirement |
|---|---|
| Entity | A global macroeconomic or commodity series value. |
| Grain | One record per series per date (or per published period, carried forward for alignment). |
| Mandatory coverage | Major global policy rates; benchmark government-bond yields; global inflation; crude oil price; a broad measure of USD strength; key global development indicators. |
| Required attributes | Series identity, source, date/period, value, unit of measure. |
| History depth | At least 4 years, aligned to the company financials window. |
| Sourcing intent | Reputable, openly available international statistical and market-data providers. |
| Quality rules | Unit recorded explicitly; values within plausible ranges; periodic series carried forward without look-ahead; one value per series/date. |
| Analytical use | External rate and capital-flow pressure on KES; imported-inflation and oil-cost effects; global risk backdrop. |
| Rationale | This domain is **mandatory, not optional**: Kenya is a small open economy and net oil importer, so global rates and prices are first-order drivers of local FX, inflation, and earnings. |

### 5.6 Company Financial Results (Half-Year P&L) — Core

| Aspect | Requirement |
|---|---|
| Entity | A company's reported financial result for a half-year period. |
| Grain | One record per company per half-year reporting period. |
| Mandatory coverage | A starting set of listed companies (initially a small, well-documented group), expanding over time. |
| Required attributes | Company identity, period start, period end, report/publication date, and the earnings outcome — primarily net profit (with profit-before-tax as an accepted alternative); revenue and per-share earnings where available. |
| Primary target | Net profit is the primary forecast target; at least one earnings measure must be present for every record. |
| History depth | Enough consecutive half-years per company to support walk-forward backtesting — a minimum of about six half-years, with more strongly preferred. |
| Sourcing intent | Official company results and issuer disclosures. |
| Quality rules | Period boundaries consistent with each company's documented reporting calendar; monetary values in one consistent unit and currency; losses represented correctly; values reconciled against the published statements; one record per company/period. |
| Analytical use | The forecast target itself, plus its own lagged history and trend/seasonality baselines. |

### 5.7 Company Market Prices (Equities)

| Aspect | Requirement |
|---|---|
| Entity | A company's end-of-day market price. |
| Grain | One record per company per trading date. |
| Mandatory coverage | At least the companies in the financials set. |
| Required attributes | Company identity, date, closing price, and traded volume where available. |
| History depth | At least 3 years (4 preferred), aligned to the financials periods. |
| Sourcing intent | The exchange or an approved market-data source. |
| Quality rules | Prices adjusted (or adjustable) for corporate actions so that returns are continuous; valid trading dates; one record per company/date. |
| Analytical use | Return, volatility, and momentum signals; market context for earnings. |

### 5.8 Company Strategic Announcements — Core

| Aspect | Requirement |
|---|---|
| Entity | A material company announcement of strategic or corporate significance. |
| Grain | One record per announcement, attributed to the company it concerns. |
| Mandatory coverage | All companies in the financials set. |
| Required attributes | Company identity, announcement category, announcement date, effective date (where relevant), a headline/description, magnitude where numeric (deal size, capital amount, dividend), counterparty where relevant, signalling direction (positive/negative/neutral), and a source reference. |
| Announcement categories (business-strategy grounded) | Mergers/acquisitions; entry into new markets; new products/services; diversification; partnerships/joint ventures; major capital investment; disposals/exits; capital raising or buybacks; dividend actions; profit warnings; earnings guidance; leadership/board changes; restructuring; major contract wins; regulatory approvals/revocations; material litigation; credit-rating changes; ESG/sustainability commitments; trading-status changes; and an "other material" catch-all. |
| History depth | At least 4 years, aligned to the financials window. |
| Sourcing intent | Exchange announcement channels, company investor-relations disclosures, regulatory filings, and reputable business media (subject to usage terms). |
| Quality rules | Company, category, date, headline, and source mandatory; category assignment human-verified; signalling direction set where determinable; one record per announcement. |
| Analytical use | Counts and recency of announcements by category; sentiment; magnitude of strategic actions — all as leading indicators of future earnings. |
| Rationale | Material corporate disclosures are **core, not optional**: they are among the strongest leading indicators of a company's next-period performance. |

### 5.9 Reference / Master Data

| Reference set | Requirement |
|---|---|
| Company master | A canonical identity per company, with legal name, sector, reporting-calendar/fiscal year end, listing status, and a record of any identifier changes over time. This underpins reliable joins across financials, prices, and announcements. |
| Currency master | Definitions of each supported pair (base, quote, precision). |
| Market calendar | Trading days and public holidays, covering at least the full history window, to detect gaps and judge data freshness. |

### 5.10 Provenance & Data-Quality Records

| Aspect | Requirement |
|---|---|
| Need | Every batch of collected data must leave an auditable trail: what source it came from, when it was collected, how much was accepted or rejected, and where the original evidence is retained. |
| Data-quality outputs | For each domain, a periodic quality summary covering coverage, history depth, gaps, duplicates removed, and completeness of mandatory attributes, with any exceptions explained. |
| Analytical use | Enables "where did this number come from?" answers, freshness judgements, and trustworthy backtests. |

## 6. History & Freshness Requirements (Summary)

| Domain | Minimum history | Update cadence expectation |
|---|---|---|
| Currency exchange rates | 4 years | Daily |
| Monetary policy decisions | 4 years | Per decision (roughly bi-monthly) |
| Domestic macro indicators | 4 years | Monthly / periodic |
| Government fiscal & regulatory | 4 years | Per decision / event-driven |
| Global macro & commodities | 4 years | Daily where available; periodic otherwise |
| Company half-year financials | ~6+ half-years per company | Per reporting period |
| Company market prices | 3–4 years | Daily (trading days) |
| Company announcements | 4 years | Event-driven |
| Reference / master data | Full history window | On change |

## 7. Data-Readiness Criteria (Definition of "Enough Data")

The data foundation is considered ready when all of the following hold, independent of implementation:

| Criterion | Statement |
|---|---|
| Coverage | Every mandatory domain is populated for the in-scope companies and the full history window. |
| Depth | Each in-scope company has enough consecutive half-year results to backtest, and macro/FX/event history spans at least four years. |
| Consistency | Monetary values share one documented unit and currency; identifiers are canonical across domains. |
| Integrity | No duplicated observations or decisions; no look-ahead attribution. |
| Verification | Interpreted events and announcements have been human-reviewed. |
| Traceability | Every value can be traced to a source and reconstructed from retained evidence. |
| Transparency | Gaps, staleness, and known exceptions are documented rather than hidden. |

## 8. Assumptions & Constraints

| Item | Statement |
|---|---|
| Licensing | Only sources whose terms permit the intended collection and use are used; anything requiring paid or restricted licensing is flagged and withheld until cleared. |
| Geography | Kenya-first, with mandatory global context (not Kenya-only). |
| Granularity | Daily is the finest granularity required; sub-daily data is out of scope. |
| Target choice | Net profit is the primary earnings target, with profit-before-tax as an accepted alternative. |
| Independence | These requirements are independent of storage technology, data formats, and interfaces. |

## 9. Glossary

| Term | Meaning |
|---|---|
| Grain | What a single record represents (e.g. one company per half-year). |
| Look-ahead | Incorrectly using information that was not yet knowable at the point in time being modelled. |
| Provenance | The documented origin and lineage of a data value. |
| Half-year window | The reporting period over which company earnings are measured and over which explanatory features are aggregated. |
| Canonical identifier | A single, stable identity for an entity that does not change meaning over time. |
