// Compose a full-year (FY) view from the half-year actuals + the next-half
// forecast. Flow metrics (net_profit / profit_before_tax) are additive across
// the two halves, so FY = H1 + H2. The common, useful case is "H1 reported,
// H2 pending": FY = H1(actual) + H2(forecast) — you only predict the unknown
// half, so the FY band is just that half's band shifted by the known actual.
//
// (Interval note: because exactly one half is ever a forecast here, there is
// nothing to combine — the FY interval equals the forecast half's interval.
// Quadrature would only apply if two halves were both forecasts, which this
// composition never produces: when no half of the current FY is yet reported
// we mark the FY forecast unavailable rather than chain two model steps.)

import type { Forecast, HistoryPoint } from "./types";
import { isError } from "./types";

export interface FyActual {
  label: string;
  value: number;
}
export interface FyForecast {
  point: number;
  range: [number, number] | null;
}
export interface FullYearComposition {
  fyActuals: FyActual[];
  lastFy: FyActual | null;
  forecast: {
    available: boolean;
    label: string;
    knownHalf: { label: string; value: number } | null;
    drift: FyForecast | null;
    aifm: FyForecast | null;
    reason?: string;
  } | null;
}

// "FY26 H1" -> { fy: 2026, half: 1 }. All data is 20xx, so a 2-digit year maps
// to 2000 + yy. Returns null for the raw-period-end fallback label.
export function parseFyLabel(label?: string): { fy: number; half: 1 | 2 } | null {
  if (!label) return null;
  const m = /FY(\d{2})\s*H([12])/i.exec(label);
  if (!m) return null;
  return { fy: 2000 + Number(m[1]), half: Number(m[2]) === 1 ? 1 : 2 };
}

function toFyForecast(f: Forecast | { error: string } | undefined): FyForecast | null {
  if (!f || isError(f) || f.point_estimate == null) return null;
  return { point: f.point_estimate, range: f.expected_range };
}

export function composeFullYear(
  history: HistoryPoint[],
  drift?: Forecast | { error: string },
  aifm?: Forecast | { error: string },
): FullYearComposition {
  // Group the half actuals by fiscal year.
  const halves = new Map<number, { 1?: number; 2?: number }>();
  for (const h of history) {
    const p = parseFyLabel(h.label);
    if (!p) continue;
    const slot = halves.get(p.fy) ?? {};
    slot[p.half] = h.value;
    halves.set(p.fy, slot);
  }
  const fyActuals: FyActual[] = [];
  for (const fy of [...halves.keys()].sort((a, b) => a - b)) {
    const s = halves.get(fy)!;
    if (s[1] != null && s[2] != null) fyActuals.push({ label: `FY${fy}`, value: s[1] + s[2] });
  }
  const lastFy = fyActuals.length ? fyActuals[fyActuals.length - 1] : null;

  // Regime from the most recent reported half.
  const lastPoint = history.length ? history[history.length - 1] : null;
  const lastParsed = lastPoint ? parseFyLabel(lastPoint.label) : null;
  let forecast: FullYearComposition["forecast"] = null;

  if (lastParsed && lastPoint) {
    if (lastParsed.half === 1 && fyActuals.length > 0) {
      // H1 reported, H2 pending, AND the issuer has reported complete years
      // before (so the series really is semiannual): compose the in-progress FY.
      const known = { label: lastPoint.label ?? "", value: lastPoint.value };
      const lift = (hf: FyForecast | null): FyForecast | null =>
        hf == null
          ? null
          : {
              point: known.value + hf.point,
              range: hf.range ? [known.value + hf.range[0], known.value + hf.range[1]] : null,
            };
      const dh = lift(toFyForecast(drift));
      const ah = lift(toFyForecast(aifm));
      forecast = {
        available: dh != null || ah != null,
        label: `FY${lastParsed.fy}`,
        knownHalf: known,
        drift: dh,
        aifm: ah,
      };
    } else if (lastParsed.half === 1) {
      // Only ever reported one half per year (e.g. a missing-H2 gap): the "next
      // half" forecast is really next year's H1, so summing it onto this H1
      // would double-count. Don't compose a full year.
      forecast = {
        available: false,
        label: `FY${lastParsed.fy}`,
        knownHalf: null,
        drift: null,
        aifm: null,
        reason:
          "Full-year view needs a complete reporting history (both halves); not available for this issuer yet.",
      };
    } else {
      // A full year just completed; the next forecast is next year's H1 only,
      // so a full FY would need two model steps — not composed here.
      forecast = {
        available: false,
        label: `FY${lastParsed.fy + 1}`,
        knownHalf: null,
        drift: null,
        aifm: null,
        reason: "Full-year forecast will be available once this year's first half is reported.",
      };
    }
  }

  return { fyActuals, lastFy, forecast };
}
