# Data gaps & acquisition wishlist (Phase 5)

> Written for whoever sources/extends the dataset. Audited from `financials_half_year`
> (282 rows, 12 tickers) on 2026-12-16. Companion to `directional_results.md` (what the
> models achieve) and `directional_modeling.md` (why direction is hard). Goal of the
> wishlist: raise TabPFN's turn-skill (down-accuracy / reversal-recall) toward ~90%.

## 1. Per-ticker missing half-year data

Fiscal conventions: `jun` banks/BAT (H1 Jun, H2 Dec), `dec` EABL (H1 Dec, H2 Jun),
`sep` SCOM (H1 Sep, H2 Mar).

| ticker | conv | halves | range | missing |
|---|---|---|---|---|
| ABSA | jun | 19 | 2014-H1 → 2026-H1 | **6 H2 (Dec) halves 2014–2019** — H1-only until 2020, full H1+H2 from 2020 |
| KCB | jun | 24 | 2014 → 2026 | **2014-12-31** (one H2) |
| EABL | dec | 18 | 2017 → 2026 | **net_profit & PBT null at 2020-06-30** (dropped as implausible in H2 derivation); starts 2017 |
| SCOM | sep | 39 | 2007 → 2026 | **PBT missing 27/39 halves** (2007-09 … 2026-03; only the 12 recent H1-template halves have it); net_profit null ×2, revenue null ×3 (earliest) |
| NCBA | jun | 13 | 2020 → 2026 | short — formed in the 2019 NIC+CBA merger; pre-2020 does not exist |
| IMH | jun | 19 | 2017 → 2026 | history starts 2017 |
| BAT | jun | 25 | 2014 → 2026 | complete |
| COOP | jun | 25 | 2014 → 2026 | complete |
| DTK | jun | 25 | 2014 → 2026 | complete |
| EQTY | jun | 25 | 2014 → 2026 | complete |
| SBIC | jun | 25 | 2014 → 2026 | complete |
| SCBK | jun | 25 | 2014 → 2026 | complete |

**Across all tickers:**
- **EPS: null in all 282 rows** (absent in source statements).
- **report_date: null in all 282 rows** (announcement date not captured — matters for precise
  as-of/leakage discipline: when the result actually became public).
- **3 entities excluded** (FY-only, no H1 to derive halves): **BK Group, Family Bank, HFCB**.

**Recoverable financial gaps (highest-value, cheapest):** SCOM PBT ×27 (blocks a SCOM PBT nowcast),
ABSA 2014–2019 H2 ×6, KCB 2014-H2 ×1, EABL 2020-H1 bottom line.

## 2. Data acquisition wishlist to push turn-skill toward 90%

Ranked by expected impact on **direction / reversal** accuracy (not MAE). Caveat: part of an earnings
surprise is irreducibly unpredictable, so a ceiling exists — but the panel today is one bottom-line
number per half, which is the biggest fixable limiter.

**Tier 1 — segment / driver-level fundamentals (biggest lever).** Reversals live in the components the
aggregate hides:
- Banks: net interest income vs non-interest income, **loan-loss provisions/impairments**, **NPL ratio**,
  net interest margin, cost-to-income, loan & deposit growth.
- SCOM: **M-Pesa vs voice vs data** revenue; **Ethiopia subscribers/losses**.
- EABL/BAT: volume vs price, **excise-tax changes**, input costs.

**Tier 2 — within-half operational markers (the nowcast needs higher frequency).** Markers peaked
mid-half; these would accumulate and sharpen the belief:
- Quarterly / Q1–Q3 trading updates where issuers publish them.
- Monthly sector series: **private-sector credit growth**, **M-Pesa / mobile-money volumes** (CBK),
  diaspora remittances, PMI, tourism arrivals.

**Tier 3 — forward-looking anchors:** analyst **consensus** PBT/EPS per half, and company
**guidance/outlook** statements — a market prior the model has no analogue for today.

**Tier 4 — fill numeric / coverage gaps:**
- The recoverable financial gaps in §1 (esp. SCOM PBT ×27, ABSA H2 ×6) → more clean training rows.
- **EPS** and **report_date** populated.
- **Live NSE equity + index feed** — equity markers freeze ~2026-07, indices end 2026-06, no live
  connector, so the live nowcast's equity return/vol features don't update.
- More EM-stress macro: forex reserves / import cover, Eurobond yields, government borrowing — the
  USD-index / rates stress Step 2 flagged as turn drivers.

**Tier 5 — more panel:** add **BK Group, Family Bank, HFCB** (+ other NSE names) — more cross-sectional
rows strengthen the pooled fit and the sector-relative features.

**Tier 6 — dated catalyst events:** profit warnings, guidance cuts, M&A, dividend/regulatory changes with
**real announcement dates** — the fine, name-specific class the harvester scaffold (`event_harvester.md`)
is built to ingest; now justified, since broad regimes gave no lift (`directional_results.md` §Step 3a).
