# Directional / turning-point modeling — analysis & plan

> Status: **brainstorm, pre-code** (2026-12-15). Captures why the current models
> track the trend and miss reversals, what the data says drives the turns, and a
> sequenced plan to improve *direction-of-change* accuracy. Companion to
> `modeling_specification.md`; tracked as Phase 5 in `ROADMAP.md`.

## Goal
The priority is **getting the direction of the next half-year move right at
turning points** — i.e. when a company that has been rising announces a drop (or
vice-versa), the forecast should turn with it. Exact magnitude is secondary;
calling the **sign of the change**, especially the downs, is what matters.

Observed problem: every method (drift, ridge, elasticnet, ols, lightgbm, varx,
srmr) essentially **follows the current trend**, so at a reversal the
actual-vs-predicted curves diverge in opposite directions.

## Why everything is momentum (diagnosis)
1. **The objective is MAE/RMSE.** Minimizing error on a persistent earnings
   series rewards hugging the last level / recent growth. Calling a rare turn
   barely helps MAE and risks a large miss, so the optimizer learns to never
   turn. We are optimizing for the wrong thing relative to the stated goal.
2. **Base rate.** In the semiannual panel it is **58% up / 42% down**, so a mild
   up-bias scores well on accuracy without any skill. The 42% downs are the game.
3. **Features are smooth levels of the *current* half.** They describe the state,
   not that it is about to change.
4. **No seasonal / half-of-year feature** despite strong half-to-half
   seasonality (see below). `period_index` is only a counter.

## Framing: **nowcast the current half**, not forecast the next
The task is to **predict the current half's result from the markers observed
*during that same half*** (FX, rates, inflation, equity, indices, global macro,
events), with the belief **updating as the half progresses** toward close — not
to forecast the *next* half from the previous one. Because cause and result sit
in the same period, a within-half reversal (FX crash, rate spike, selloff, a
policy/event shock) is visible in that half's markers, so the nowcast turns with
it. This is what makes direction catchable.

Setup:
- **Target** = this half T's own result (net_profit / PBT / revenue, or its
  growth vs the prior half).
- **Features** = half T's market/macro **markers observed so far** + prior halves'
  financials (lag1, lag2…, already announced). Half T's *own* financials are the
  target, never a feature (no leakage).
- Re-pair the existing matrix: `features(half T) → target(half T)` (same half),
  and drop `cur_*` from the feature side. The daily-window machinery is unchanged;
  only the target pairing moves (today it pairs features(T) → target(T+1)).

### Not either/or: history is the prior, current markers strongly update it
Nowcasting the current half does **NOT** discard history. Historical patterns,
**momentum from the previous half-year, and the immediate last half's results are
all retained and do contribute** — they are the **starting belief (prior)** for
the half. The current-half markers are then **weighted strongly** and update that
belief as the half progresses. Concretely the feature set has two groups:

- **Prior / anchor (known before the half starts):** immediate last half's result
  and earlier lags (`lag1, lag2, …`), momentum (signed prior change / direction),
  the company's **seasonal pattern** (what this half typically does), and
  mean-reversion (deviation of the recent level from its trend). These set the
  belief at month 0.
- **Current-half evidence (accumulating, weighted strongly):** this half's FX,
  rates, inflation, equity, indices, global macro and events observed *so far*,
  plus elapsed-fraction and run-rate.

The weighting is **learned, not hard-coded**: with multi-snapshot training (below)
and an elapsed-fraction feature, the model leans on the prior when little of the
half is observed and shifts weight to the current-half markers as the half fills —
Bayesian in spirit (prior → evidence → posterior). So momentum and last-half
results remain first-class inputs; current-half markers are simply the dominant,
most up-to-date signal as close approaches.

Feature/period alignment of the windows themselves is already correct (windows =
`period_start…period_end` of the half, lags from prior halves; no off-by-one) —
see `features/half_year.py::build_feature_matrix`. The only change is **what the
window is paired with** (same half vs next half).

## How to build the real-time nowcast
1. **Re-target** the matrix to the same half (above); historic halves give a full
   window aligned to that half's result immediately.
2. **As-of partial windows:** for an in-progress half, aggregate each marker over
   `[half start … today]` (partial), plus an **elapsed-fraction** feature (0→1)
   and **run-rate** extrapolations, so partial data is usable and the nowcast
   updates daily.
3. **Multi-snapshot training:** train on snapshots of each historic half at ~1/2/
   3/4/5/6 months elapsed, so the model learns *partial-markers(fraction f) →
   final result* and sharpens as f→1 (the "cumulative belief," learned not coded).
4. **Daily ingestion loop:** scheduled fetch of the latest daily series (CBK FX,
   equities, policy rates, FRED global macro, CBR/Fed/BoE events) → recompute the
   current-half partial features → re-nowcast. Connectors already exist.
5. **Uncertainty shrinks with elapsed time:** interval wide early, narrowing as
   markers accumulate. (Advanced/optional: a state-space / Kalman filter that
   updates the belief per daily observation — start with the multi-snapshot
   regressor, ~90% of the benefit, far less machinery.)

Honest notes: month 1–2 nowcasts are weak (little signal) and lean on the
seasonal/prior-half prior, strengthening by month 4–5; enforce strict as-of
leakage discipline (only daily data up to the snapshot date); the live current
half requires the daily fetch (history alone can't cover an in-progress period).

## What the data says drives the shifts
Grouping every half into up vs down and comparing conditions:

| Signal (over/into half T) | Mean on DOWN halves | Mean on UP halves |
|---|---|---|
| Prior half's change (`net_profit_chg_lag1`) | **+1284** (prior was a big up) | −156 |
| Inflation rising (`KE_INFLATION_MONTHLY_chg`) | +0.097 | −0.033 |
| CBR rising (`KE_CBR_chg`) | +0.080 | +0.013 |
| USD index strengthening (`gm_usd_index_chg`) | +0.87 | +0.37 |

Two mechanisms:
- **Mean-reversion / seasonality (strongest).** A blow-out half is systematically
  followed by a give-back. The biggest drops are seasonal — **SCOM's worst halves
  are all March (fiscal H2)**, **EABL's are December**. Momentum does the opposite
  of what's needed here. (We previously set the seasonal blend to 0 because it hurt
  **MAE** — but it likely helps **direction**: wrong metric.)
- **Macro tightening/stress.** Rising inflation + rising policy rate + strengthening
  USD skew toward drops (EM margin/credit squeeze).

Biggest realized down-moves in the panel (target = next-half Δ net_profit, KES M):
SCOM 2024-03 (−18,780), EQTY 2024-06 (−10,413), EQTY 2023-06 (−8,920),
EABL 2018-12 (−5,708), SCOM 2020-03 (−5,392, COVID), KCB 2022-12 (−5,134),
EABL 2022-12 (−5,083), KCB 2019-12 (−4,864), SCOM 2021-09 (−4,456), EABL 2024-12/
2025-12 (−4,016 / −4,096), SCBK 2025-06 (−3,737).

Known macro backdrop to overlay (hypotheses, not yet matched per name; knowledge
to early 2026, data ends ~Feb 2026 — exact dates can be web-verified):
- **2016 Kenya interest-rate cap** (Banking Amendment Act) — structural break for
  bank earnings; the panel is bank-heavy; a legislative regime shift our features
  don't flag.
- **2020 COVID** — SCOM 2020-03 and broad earnings hit.
- **Global rate cycle** — Fed hikes 2022–23, cuts into 2025 (CBR down to 8.75% by 2026).
- **KES depreciation 2023–24** then recovery — hits importers (EABL, BAT).
- **Kenya elections 2013 / 2017 / 2022** — uncertainty/activity years.
- **Safaricom Ethiopia entry (~2022–23)** — start-up losses dragging group profit.

## Ideas — feature engineering
1. **Seasonality:** explicit fiscal-half indicator (H1/H2), period-end month, and a
   **per-company seasonal mean growth** (what this half typically does). Directly
   encodes SCOM-March / EABL-December.
2. **Mean-reversion:** deviation of the current level from its trailing mean,
   z-score vs the company's own history, the signed prior change as a first-class
   driver, and the second difference (acceleration).
3. **Macro *change*/stress, multi-horizon:** 3/6/12-month slopes of CBR, inflation,
   USDKES, US-10Y, USD-index, plus a composite **financial-conditions index**
   (rates↑ + USD↑ + inflation↑ = tightening → downside).
4. **Event/regime enrichment:** today `evt_*` is CBR-only and `ann_count` is a stub.
   Add Fed/BoE policy-change events, a Kenya election-year flag, the 2016 rate-cap
   regime dummy, and company events (Ethiopia entry, M&A).
5. **Cross-sectional:** this company's growth vs the sector median this half
   (relative strength; "all banks down" = macro).

## Ideas — modeling / objective
1. **Make direction a first-class objective.** Add a **directional-accuracy metric
   split by up vs down** and select/tune on it, not MAE. Consider a **two-part
   model**: a direction classifier + a magnitude regressor.
2. **Re-weight the rare downs** (class imbalance) or train on the sign so the model
   is allowed to call turns.
3. **Lean into regime detection:** SRMR (Shared-Regime Markov) is built to detect
   switches; it lost on MAE but may be best on direction — re-score it (and a
   seasonal/mean-reversion baseline) on the new metric.
4. **Gated ensemble:** momentum model for continuations + mean-reversion/seasonal
   model for turns, switched by whether stress/seasonal signals fire.

## Precise nowcast modeling spec (TODO #4)
Unit of prediction: **(ticker, half T, as-of date `d`)** where `d` ranges over the
half (for the live half, `d = today`; for training/backtest, snapshots at ~1/2/3/
4/5/6 months elapsed).

**Targets** (`result_T` = half T's reported figure; `result_{T-1}` = prior half, known):
- Magnitude: scale-free growth `g_T = (result_T − result_{T-1}) / |result_{T-1}|`.
- Direction: `sign(g_T)` (up/down vs the prior half) — the first-class output.

**Feature taxonomy (all computed as-of `d`; nothing dated after `d`):**
- **A. Prior / anchor (known before T starts):** `lag1..lag4` of each P&L line;
  signed prior change `g_{T-1}`; **per-company seasonal mean growth** for this fiscal
  half (H1/H2); **mean-reversion** = deviation of `result_{T-1}` from its trailing
  mean + z-score vs own history; fiscal-half indicator (H1/H2); period-end month.
- **B. Current-half markers (as-of, accumulating over `[start … d]`):** FX
  mean/return/vol (+ USDKES shape/timing); equity return/vol/volume; index
  returns/vols; policy levels+changes; global-macro levels+changes; **`elapsed_fraction`**
  (0→1); **run-rate** extrapolations of cumulative moves.
- **C. Event / persistence (as-of; harvester + curated — see `event_harvester.md`):**
  *prevailing state (stock)* — rate levels (daily series) + regime/election/
  market-entry `*_active_frac` / `*_days_since_onset` (step-function, carried forward
  from prior halves); *within-half change (flow)* — `*_change_count`, `Σ delta`,
  latest `tone`, `days_since_last_change`, transition flag; composite event-stress index.
- **D. Cross-sectional:** this company's growth vs the sector median this half;
  sector-wide shock flag (all banks moving together = macro).

**Training protocol:** multi-snapshot — expand each historic half into rows at the
~1..6-month as-of points, each with its partial windows + `elapsed_fraction`, so the
model learns *partial-markers → final result* and the belief sharpens as `d→close`.
Prior/anchor features are constant across a half's snapshots; B/C/D grow with `d`.

**Objective & models — DECIDED: distributional (quantile) nowcast + direction-aware
weighting (dual objective RMSE⊕direction):**
- **Primary model = quantile regression** on next-half growth (τ = 0.1/0.25/0.5/
  0.75/0.9) trained with **pinball loss** — a proper, magnitude-aware loss whose
  tails encode direction, so we avoid a fragile `α·RMSE + β·direction` hybrid. From
  one model: **point = median** (coincides with the RMSE point in easy continuation
  regimes, so magnitude accuracy is kept there); **direction = P(growth<0)** (a
  probability, read from where 0 falls in the quantiles — not a brittle flip);
  **reversal magnitude = the downside quantiles (τ=0.1/0.25)** when P(down) is high;
  **interval = quantile spread**, narrowing as `elapsed_fraction→1`.
- **Reinforcement vs reversal (the operating rule):** with `d_prev = sign(g_{T-1})`
  and a continuation baseline (seasonal+momentum), *reinforcement* (predicted same
  sign, low P(opposite)) → report the median (trust magnitude/RMSE); *reversal*
  (features push P(opposite) past a learned threshold) → surface the downside
  estimate **with magnitude** + widened-then-narrowing interval (a quantified turn,
  not a coin flip).
- **Up-weight reversals/downs in the loss** (sample weights on observations where
  direction ≠ `d_prev`, and on the downside tail) so the model is rewarded for
  catching the rare, valuable turns rather than hugging the mean.
- **Implementations:** LightGBM quantile objective (native pinball; captures
  interaction rules like "rising inflation + prior spike ⇒ down"); **SRMR/regime** as
  the continuation-vs-reversal **gate**; seasonal/mean-reversion baseline for
  continuations. *Interpretable alternative:* two-stage = class-weighted direction
  classifier → a separate magnitude regressor per predicted direction (literal
  reinforcement/reversal split); quantile model preferred (gives the interval, no
  hard stage boundary).
- **Interval** narrows as `elapsed_fraction→1`.

**Model-specific notes:**
- **TabPFN (likely primary):** small-N sweet spot (our panel), and its regressor emits
  a **native predictive distribution** → median / quantiles / `P(growth<0)` / downside
  (reversal) magnitude for free (no pinball loss to engineer). In-context learning ⇒
  "multi-snapshot training" = snapshot rows (with `elapsed_fraction`) placed in the
  context; daily belief update = a forward pass on the refreshed row. Can't change its
  loss/class-weight (frozen net) ⇒ do the reversal/down emphasis via **context
  sampling + a cost-sensitive threshold on its `P(down)`**, reading reversal size from
  its downside quantiles. Needs torch ⇒ runs in the **worker**, writes nowcasts to
  Postgres, the slim web tier only displays. As-of discipline applies to **context
  selection** (context rows' target period ≤ the anchor/as-of). Features (A–D) still do
  the work; TabPFN turns them into a calibrated distribution.
- **LightGBM-quantile:** native pinball objective + loss sample-weighting for
  reversals/downs; the tunable workhorse.
- **SRMR/regime:** the continuation↔reversal gate.

**Metrics (ship gate):** **reversal-recall** (of actual turns, how many were called),
directional accuracy **overall and conditional on down-moves** (the hard, valuable
case), balanced accuracy, and **how early in the half the correct direction is
called** (lead-time); magnitude via **pinball/RMSE conditional on correct direction**
(secondary/diagnostic).

**As-of / leakage rules:** at snapshot `d` in half T, features use only data ≤ `d`;
`result_T` is unknown (the target); prior-half financials are known; events use
`event_date ≤ d` with persistence carried forward. Backtest = walk-forward over
`(ticker, half, snapshot)`.

## Sequenced plan
1. **Directional-accuracy metric (up/down split + lead-time)** in the backtest — so
   turn-skill is measurable and becomes the ship gate the goal actually cares about.
2. **Re-target to same-half nowcast + as-of partial windows + multi-snapshot training**
   with the A/B anchor+marker features; re-score SRMR and a seasonal/mean-reversion
   baseline on the direction metric. (Highest payoff, lowest effort.)
3. **Event/persistence enrichment** via the web harvester (`event_harvester.md`):
   Fed/BoE/CBK stance (prevailing + change), elections, 2016 rate-cap, announcements.
4. (opt) **Gated ensemble / state-space belief filter** once the turn-models exist.

---

## Step 2 — REALIZED results (2026-12-16): same-half nowcast is built and beats the baseline

> **All measured numbers now live in `directional_results.md` (the running results log).**
> This section keeps the narrative/analysis; see that file for the authoritative tables and
> every result appended after each run.

Steps 1 and 2 of the sequenced plan are now implemented and measured (step 3, the
harvester, is still spec-only).

**What shipped (code, additive — the forecast pipeline is untouched):**
- `features/nowcast.py` — `build_nowcast_matrix` / `load_nowcast_matrix`. Re-targets
  to **same-half growth** `g_T = (result_T − result_{T-1})/|result_{T-1}|`; expands
  each historic half into **6 snapshots** (f ≈ 1/6…1 of the half elapsed); **A. anchor**
  features (lags 1–4, prior growth, per-company **seasonal mean growth**, mean-reversion
  z-score, fiscal-half H1/H2, period-end month) + **B. markers** aggregated over the
  **partial** window `[start … as-of]` + `elapsed_fraction` + run-rate. The half's own
  result is the target, never a feature. 282 halves × 6 = **1 692 rows, 70 features**.
- `services/nowcast.py` — pooled **walk-forward** (train only on halves fully ended
  before the test half's start → no leakage), one fit per cutoff predicts every
  snapshot. Methods: `seasonal`, `ridge`, `lightgbm`, `lightgbm_quantile` (dual
  objective), `tabpfn`. Scored per snapshot with `direction.directional_metrics_from_growth`.
- `scripts/nowcast_report.py`, `tests/test_nowcast.py` (leakage + target + scoring, all green).

**Lead-time table (target=net_profit, pooled, 257 scored halves):**

| method | f | dir% | up% | down% | bal% | rev% |
|---|---|---|---|---|---|---|
| seasonal (anchor only) | any | 64.2 | 74.3 | 49.5 | 61.9 | 69.1 |
| lightgbm | 0.17 | 64.6 | 67.1 | 61.0 | 64.0 | 78.9 |
| lightgbm | **0.50** | **66.9** | 68.4 | **64.8** | **66.6** | **82.9** |
| lightgbm | 1.00 | 65.0 | 67.8 | 61.0 | 64.4 | 79.6 |
| lightgbm_quantile (P(down)≥0.5) | 0.50 | 66.5 | 77.6 | 50.5 | 64.1 | 80.3 |

**Headline findings:**
1. **Nowcasting works for the hard case.** Nowcast `lightgbm` lifts **down-accuracy to
   64.8%** and **reversal-recall to 82.9%** — vs the step-1 *next-half* baselines of
   lightgbm (down 60.2 / rev 77.2) and even TabPFN (down **55.1** / rev 86.2). Calling
   the downs — the stated goal — improves materially; reversal-recall is near TabPFN's.
2. **The seasonal/mean-reversion anchor alone is strong** (dir 64.2 / down 49.5 / rev
   69.1), far above step-1 drift (dir 53.1 / down 27.6 / rev 41.4). This confirms the
   diagnosis: the seasonal blend we had zeroed *for MAE* is a top **direction** signal.
3. **Within-half markers add real signal, peaking mid-half.** lightgbm climbs from
   f=0.17 (dir 64.6 / down 61.0) to **f=0.50 (dir 66.9 / down 64.8)** then eases — the
   Bayesian "prior → evidence" update is visible and strongest around month 3.
4. **The quantile dual-objective, with a tuned threshold, is the best model.** At
   P(down)≥0.5 the median is up-biased so downs rarely fire (down 50.5). Sweeping the
   cost-sensitive `pdown_threshold` at f=0.50 (257 halves):

   | P(down) thr | dir% | up% | down% | bal% | rev% |
   |---|---|---|---|---|---|
   | 0.25 | 63.4 | 57.9 | **71.4** | 64.7 | 84.2 |
   | **0.30** | 66.1 | 65.1 | 67.6 | **66.4** | **86.8** |
   | 0.35 (default) | 66.9 | 69.7 | 62.9 | 66.3 | 85.5 |
   | 0.50 | 66.5 | 77.6 | 50.5 | 64.1 | 80.3 |

   At **thr≈0.30** `lightgbm_quantile` reaches **down 67.6 / rev-recall 86.8** — beating
   plain lightgbm (64.8 / 82.9) *and* exceeding the step-1 TabPFN reversal-recall (86.2) at
   equal overall accuracy. This is the user's operating rule realized: a confident P(down)
   overrides a mild-positive median to *quantify* the turn (via the τ=0.25 downside quantile),
   rather than flip. Default set to **0.35** (keeps overall/up accuracy highest while still
   lifting downs/reversals far above the 0.5 setting); drop to 0.30 to maximize turn-catching.
   NB these are tuned in-sample on a 257-point panel — treat ~0.30–0.35 as the operating band,
   not a precise optimum. TabPFN's native distribution would give a calibrated P(down) without
   this hand-tuning.

**Current best nowcast model (2026-12-16): TabPFN-quantile @ P(down)≈0.40** — its native
calibrated distribution gives the best down-accuracy (84.8) and balanced accuracy (68.0); it
needs torch so it runs in the Step-3 worker. **LightGBM-quantile @ 0.30** is the reversal-recall
specialist (86.8) and the only quantile option on the slim/free tier. Point TabPFN and point
LightGBM are up-biased simpler fallbacks. **TabPFN's P(down) runs on a higher scale than
LightGBM's (band ~0.40–0.50 vs ~0.30–0.35) — thresholds are NOT shared across models.** Full
head-to-head in `directional_results.md` §Step 2b.

**Honest limits:** the DB has **no in-progress half** (data ends ~Feb 2026, every latest
half is reported) so `is_inference` rows = 0 — the *live* daily-updating nowcast still
needs the step-3 ingestion loop. SRMR re-score on the nowcast matrix is deferred (its fit
expects the forecast matrix's columns); the seasonal baseline covers the
continuation/mean-reversion reference for now.
