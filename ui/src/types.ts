// API response shapes (mirror the Flask endpoints in src/abojani_insight/app.py).

export interface CatalogTicker {
  ticker: string;
  name: string;
  sector: string | null;
}
export interface Catalog {
  tickers: CatalogTicker[];
  targets: string[];
  methods: string[];
  // Per ticker, the targets a regression model can fit (e.g. SCOM lacks recent
  // net_profit, so only profit_before_tax). Used to open the deep-dive on a
  // target that isn't a drift fallback.
  ticker_targets?: Record<string, string[]>;
}

export interface Driver {
  feature: string;
  value: number;
  label: string;
}
export interface Forecast {
  horizon: string;
  target: string;
  point_estimate: number | null;
  expected_range: [number, number] | null;
  method: string;
  drivers: Driver[];
}
export interface ForecastResponse {
  scope: string;
  forecast: Record<string, Forecast>;
}
export interface CompareResponse {
  ticker: string;
  target: string;
  methods: Record<string, Forecast | { error: string }>;
}

export interface Metrics {
  method: string;
  n: number;
  mae: number | null;
  rmse: number | null;
  direction_accuracy: number | null;
  coverage: number | null;
  baseline?: Metrics;
}
export interface SeriesPoint {
  period_end: string;
  label?: string;
  actual: number;
  pred: number;
  base_pred: number;
  lower: number;
  upper: number;
}
export interface BacktestSeries extends Metrics {
  ticker: string;
  target: string;
  series: SeriesPoint[];
}

export interface HistoryPoint {
  period_end: string;
  label?: string;
  value: number;
}
export interface HistoryResponse {
  ticker: string;
  target: string;
  history: HistoryPoint[];
}

export interface Factor {
  key: string;
  label: string;
  unit: string;
  value: number | null;
}
export interface FactorsResponse {
  ticker: string;
  target: string;
  period_end: string | null;
  macro: Factor[];
  micro: Factor[];
}

export interface FxSignal {
  as_of: string;
  level: number;
  vol_30d: number;
  trend: "up" | "down";
  window_days: number;
}
export interface CbrDecision {
  event_type: string;
  decision_date: string;
  value: number | null;
  delta: number | null;
  source_url: string | null;
}
export interface CurrentHalf {
  fx_usdkes: FxSignal | null;
  latest_cbr: CbrDecision | null;
  recent_cbr_decisions: CbrDecision[];
}

// ---- Live nowcast (/nowcast/live): the same-half, in-progress belief. ----
export interface NowcastBelief {
  ticker: string;
  half_start: string;
  half_end: string;
  label?: string; // fiscal label, e.g. "FY27 H2"
  half?: 1 | 2 | null; // which half; live full-year composes only when half === 2
  elapsed_fraction: number; // 0..1 — how far into the current half we are
  prior_level: number | null; // last reported half's level (the anchor)
  growth: number; // same-half growth vs prior (fraction)
  direction: "up" | "down";
  point_level: number | null;
  p_down?: number; // quantile methods only
  downside_level?: number;
  interval?: [number, number]; // [q10, q90] levels
  // H1-current case: full-year estimate (H1 nowcast + seasonal H2)
  fy_estimate?: number | null;
  fy_prior?: number | null; // last completed full-year total (anchor for context)
}
export interface NowcastTargetBlock {
  as_of: string;
  data_as_of?: string;
  target: string;
  method: string;
  stale_sources: string[];
  beliefs: NowcastBelief[];
}
export interface NowcastMethodBlock {
  pdown_threshold: number | null;
  targets: Record<string, NowcastTargetBlock>;
}
export interface NowcastLive {
  built_at: string;
  as_of: string;
  stale_sources: string[];
  primary: string; // method key, e.g. "tabpfn_quantile"
  benchmark: string | null; // e.g. "seasonal"
  methods: Record<string, NowcastMethodBlock>;
}

export function isError(x: unknown): x is { error: string } {
  return !!x && typeof x === "object" && "error" in (x as Record<string, unknown>);
}
