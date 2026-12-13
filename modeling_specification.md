# Abojani Insight — Modeling & AI Strategy Specification

**Document type:** Technical specification & modeling backlog
**Status:** Draft for execution
**Version:** 1.0
**Date:** 2026-11-16
**Relationship to other docs:** This document defines *how we model* the data described in
`data_requirements.md` and `data_specification.md`, and how modeling work is sequenced against
`ROADMAP.md`. Where this document and the data specification disagree on a data need, the data
specification governs the need; this document governs the modeling approach.

---

## 1. Purpose & Guiding Position

This specification sets out our model architecture across two paradigms — **foundation models** and
**narrow AI** — and assigns each analytical use case to the paradigm that the data actually supports.

The guiding engineering position is that **our data is not one regime but two**, and the two demand
different treatment. Conflating them is the main modeling risk we are controlling against.

| Regime | Datasets | Approximate volume | Paradigm we apply |
|---|---|---|---|
| **Deep daily series** | FX (USD/EUR/GBP/JPY–KES, 2016→), equities (18 tickers + NSE-20 + All-Share, 2006→, Adjusted VWAP + volume), T-bill auctions (91/182/364d, 1997→) | Equities ≈ 60–75k daily observations across series; FX ≈ 9k; T-bills ≈ 1k+ | **Time-series foundation models** (domain fine-tuned) |
| **Shallow panel** | Half-year P&L (the core forecast target), CBR decisions (~50–80 since 2008), inflation (monthly, ~190), GDP (annual) | Half-year P&L is realistically ~100–200 rows at full coverage (≈18 companies × ≈12 half-years) | **Small-sample tabular in-context learning + gradient boosting** |

**Primary use case.** The primary analytical outcome remains **next half-year P&L forecasting**, and
we treat it as a small-sample tabular regression problem — *not* a foundation-model problem. The
foundation-model opportunity is real but sits in the daily time-series layer, which we use both as a
standalone forecasting product and as the feature substrate for the earnings model.

**Decisions we are committing to in this document:**
1. We do **not** attempt to pre-train a tabular foundation model from scratch; our panel is three to
   four orders of magnitude too small.
2. We **do** domain-adapt (continue-train / fine-tune) one time-series foundation model on our pooled
   daily corpus.
3. We adopt an **in-context tabular model (TabPFN v2)** for the earnings core, benchmarked against
   classical narrow baselines on every run.
4. We connect the two regimes with a **feature bridge** so the deep daily data lifts the shallow
   earnings task.

---

## 2. Model Inventory (Adoption List)

### 2.1 Tabular models — earnings core and tabular classification
| Model | Role | Why |
|---|---|---|
| **TabPFN v2** (Prior Labs) | Primary half-year P&L regressor; small-table classifiers | In-context learner built for small data (≤~10k rows, ≤~500 features); supports regression and calibrated uncertainty intervals, which our output contract requires. No training step. |
| **LightGBM / XGBoost / CatBoost** | Mandatory challenger baseline on every tabular target | Competitive-to-superior on medium tabular; SHAP driver attribution satisfies our explainability requirement. |
| **TabICL** | Scale-out path when the panel grows (broad NSE coverage) | In-context learning at larger row counts. |
| **CARTE** | Later — cross-table fusion of financials + announcements | Handles string columns and schema variation across tables. |

### 2.2 Time-series models — FX, equities, rates
| Model | Role | Why |
|---|---|---|
| **Chronos / Chronos-Bolt** (Amazon) | Default FX/equity forecaster; zero-shot first, then fine-tuned | Easiest to operate, probabilistic outputs map to our prediction-interval contract. |
| **Moirai / Moirai-MoE** (Salesforce) | Multivariate forecasting with macro covariates | Conditions FX/equity forecasts on rates/oil/USD index — our macro-driver story. |
| **TimesFM 2.0** (Google) | Zero-shot benchmark | Strong daily zero-shot baseline. |
| **MOMENT** | Regime / anomaly / shock detection | General TS model that also does classification and anomaly detection. |
| **TTM / Lag-Llama** | Cheap fine-tuning on single-VM GPU | Small footprint, aligns with MVP single-VM deployment. |

All adopted models except commercial APIs (e.g. TimeGPT) are open-weight and run on one modest GPU,
consistent with the single-VM MVP in `technical.md`.

### 2.3 Text models — events and announcements
| Model | Role |
|---|---|
| Existing rule/regex extractor (`ingest/announcements.py`) | First-pass structuring, retained as a deterministic floor. |
| LLM (already in stack) / small fine-tuned transformer | Scale-out extraction + announcement type and sentiment classification. |

---

## 3. Fine-tune vs. Pre-train Strategy (per regime)

We sequence model ambition from zero-cost to domain-adapted. Each step must beat the previous one on
walk-forward backtest before we advance.

1. **Zero-shot / in-context (ship first).** TabPFN v2 for P&L; Chronos for FX/equities. No training.
   This is our strong baseline and fastest route to a working forecast.
2. **Domain-adapt the time-series FM (the real adoption move).** Pool all NSE tickers + FX + rate
   series into one fine-tuning corpus (~60k+ daily equity observations) and continue-train
   Chronos/Moirai/TTM to specialise it to Kenyan-market dynamics (thin liquidity, step-like rate
   regimes, KES depreciation trend). This is continued pre-training on domain data, not from-scratch
   training.
3. **Do not per-task fine-tune TabPFN.** Improve it by growing context (more companies, more
   half-years, richer features), not by training.
4. **Feature bridge (makes the FM investment pay off on the core task).** Run the domain-adapted
   time-series FM over each company's reporting window to produce forecasts, volatility, and
   embeddings; feed these as features into the TabPFN/LightGBM P&L model. This stacked
   `TS-FM-features → tabular-model` pipeline is how the deep daily data improves the shallow
   earnings target.

**Net target state:** not one monolithic model, but **one domain-adapted time-series FM** serving
FX/equity/rate forecasting and regime detection, plus **TabPFN-as-a-service** for every small
tabular target (P&L, loan demand, announcement impact).

---

## 4. Narrow-AI Baselines (shippable on current data)

These are production-candidate baselines, not throwaways. For the earnings core, a narrow model may
well be the production answer: small N rewards strong priors and interpretability over capacity.

| Target | Narrow method | Data readiness |
|---|---|---|
| FX next 7/30d direction + range | Logistic reg / LightGBM on returns, vol, MA-cross, rate-diff, oil | Ready (FX + rates) |
| FX / equity volatility | GARCH / EWMA | Ready |
| Equity momentum / trend regime | Rules + HMM or GBM classifier | Ready |
| Half-year P&L point + interval | Ridge/ElasticNet on window features + lags; LightGBM; repeat-last benchmark | Blocked on P&L target |
| Policy event structuring (cut/hold/hike, magnitude, tone) | Regex (built) + small classifier; later DistilBERT | Ready |
| Announcement type + sentiment | TF-IDF / embeddings → logistic reg / small transformer | Blocked on announcement text |
| Loan-demand surge (bank) | Poisson / Negative-Binomial GBM on rates + inflation + FX + seasonality | Blocked on bank aggregates |

---

## 5. Use-Case Assignment (Foundation Model vs. Narrow AI)

| Use case | Foundation-model approach | Narrow-AI approach | Decision |
|---|---|---|---|
| **Half-year P&L (CORE)** | TabPFN v2 in-context + TS-FM window features | ElasticNet / LightGBM vs repeat-last | **Narrow-led**, TabPFN as calibrated challenger |
| **FX forecasting** | Chronos/Moirai zero-shot → fine-tuned | GARCH + GBM direction | **FM-led**, GARCH as benchmark |
| **Equity price / return / vol** | Fine-tuned multivariate TS-FM | Momentum/vol factors + GBM | **FM-led** once fine-tuned |
| **Regime / shock detection** | MOMENT anomaly/classification; TS-FM embeddings + clustering | HMM / changepoint | **Hybrid** — start HMM |
| **Policy event structuring** | LLM extraction | Regex + rules (built) + classifier | **Narrow now, LLM to scale** |
| **Announcement classification + signalling** | Fine-tuned transformer / LLM zero-shot | TF-IDF + logistic reg | **FM-led** (text) |
| **Loan-demand surge (bank)** | TabPFN / TS-FM on aggregates | Poisson-GBM | **Narrow-led** (counts, seasonality, interpretability) |
| **Cross-task "one model"** | Shared domain-adapted TS-FM + TabPFN service | N separate narrow models | **Hybrid** — shared embeddings, task-specific heads |

---

## 6. Modeling Backlog (TODO)

Ordered by dependency. Gated behind the data tasks in `ROADMAP.md` Phase 2–3.

### M0 — Baselines & evaluation harness
- [ ] Walk-forward backtest harness reused across every target (extends `services/backtest.py`),
      always reporting MAE/RMSE, direction accuracy, and interval coverage against a named baseline.
- [ ] Repeat-last and seasonal-naive baselines registered as the reference every model must beat.

### M1 — Time-series track (deep daily regime)
- [ ] Chronos-Bolt zero-shot forecasting on FX pairs; wire into `/forecast?scope=fx`.
- [ ] Zero-shot equity forecasting on Adjusted VWAP series; implement `/forecast?scope=equities`.
- [ ] Build the pooled daily corpus (all tickers + FX + rates) for domain adaptation.
- [ ] Domain-adapt one TS-FM (Chronos/Moirai/TTM) on the pooled corpus; benchmark vs zero-shot + GARCH.
- [ ] Regime/anomaly detection (MOMENT or HMM) for rate-cycle and KES-stress flags.

### M2 — Earnings core (shallow panel regime)
- [ ] Half-year window feature builder (FX/policy/equity aggregates + fundamental lags); one
      company-half-year per row.
- [ ] TabPFN v2 regressor for net_profit with calibrated intervals.
- [ ] ElasticNet / LightGBM challenger + SHAP driver attribution.
- [ ] **Feature bridge:** inject TS-FM window features into the P&L model; measure lift over
      fundamentals-only.

### M3 — Text track
- [ ] Policy-event classifier (cut/hold/hike + magnitude + tone) on top of the regex extractor.
- [ ] Announcement type + sentiment classifier (gated on Domain 8 data).

### M4 — Model lifecycle (per `technical.md`)
- [ ] Model registry + metadata.json (features, target, train window, data snapshot id).
- [ ] Promotion gates (baseline → candidate → production) on backtest metrics.
- [ ] Drift monitoring on feature distributions and prediction error.

---

## 7. Hard Constraints & Non-Goals

- **No from-scratch tabular pre-training.** Insufficient data; not attempted.
- **No single monolithic model.** Target state is a domain-adapted TS-FM plus a TabPFN service with
  task-specific heads.
- **Every model is challenged.** No forecast ships without beating its named baseline on
  walk-forward backtest; no leakage across the half-year boundary.
- **Uncertainty is mandatory.** Point estimates ship only with intervals and, where the model allows,
  driver attribution.
- **Single-VM feasibility.** All adopted open-weight models must fine-tune and serve on one modest
  GPU during MVP.

### Open dependency
The earnings core (M2) and announcement classifier (M3) are **blocked** until the half-year P&L
target and company-announcement text are sourced (`ROADMAP.md` Phase 2). No modeling choice removes
this dependency.
