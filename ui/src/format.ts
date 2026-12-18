// KES-million figures throughout. Compact for axes/tiles, full for tooltips.

export function fmtKES(v: number | null | undefined, compact = false): string {
  if (v == null || Number.isNaN(v)) return "—";
  if (compact) {
    const abs = Math.abs(v);
    if (abs >= 1_000_000) return `${(v / 1_000_000).toFixed(1)}T`;
    if (abs >= 1_000) return `${(v / 1_000).toFixed(1)}B`;
    return v.toFixed(0) + "M";
  }
  return v.toLocaleString(undefined, { maximumFractionDigits: 0 }) + " M";
}

export function fmtNum(v: number | null | undefined, digits = 2): string {
  if (v == null || Number.isNaN(v)) return "—";
  return v.toLocaleString(undefined, { maximumFractionDigits: digits });
}

export function fmtPct(v: number | null | undefined, digits = 0): string {
  if (v == null || Number.isNaN(v)) return "—";
  return (v * 100).toFixed(digits) + "%";
}

export function shortLabel(periodEnd: string): string {
  // Fallback tick when the backend sends no fiscal `label`. The backend's
  // half_year_label is convention-aware (it knows each issuer's fiscal
  // calendar); this only guesses from the month, so prefer `label` when present.
  const [y, m] = periodEnd.split("-");
  const month = Number(m);
  // Sep/Jun are first halves; Mar/Dec are back halves on the issuers we carry.
  const half = month === 9 || month === 6 ? "H1" : "H2";
  return `${half} '${y.slice(2)}`;
}

// Prefer the backend's fiscal label; fall back to a month-based guess.
export function periodLabel(p: { label?: string; period_end: string }): string {
  return p.label ?? shortLabel(p.period_end);
}

// Human method label: "ridge_window_growth (136 train rows)" -> "Ridge",
// and bare selector values ("tabpfn") -> "TabPFN".
export function methodName(label: string): string {
  const base = label.split(" ")[0].replace("baseline_", "");
  const map: Record<string, string> = {
    drift: "Drift (benchmark)",
    repeat_last: "Repeat-last",
    repeat: "Repeat-last",
    ridge: "Ridge Regression",
    ridge_window_growth: "Ridge Regression",
    elasticnet: "Elastic Net",
    elasticnet_window_growth: "Elastic Net",
    ols: "Linear Regression (OLS)",
    ols_window_growth: "Linear Regression (OLS)",
    lightgbm: "ML: LightGBM",
    lightgbm_window_growth: "ML: LightGBM",
    tabpfn: "AI: Tabular Foundation Model",
    tabpfn_window_growth: "AI: Tabular Foundation Model",
    srmr: "Shared-Regime Regression",
    srmr_shared_regime: "Shared-Regime Regression",
    varx: "Vector Autoregression",
    varx_ar1_fx: "Vector Autoregression",
  };
  return map[base] ?? base;
}
