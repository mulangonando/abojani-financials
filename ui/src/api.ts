import type {
  BacktestSeries,
  Catalog,
  CompareResponse,
  CurrentHalf,
  FactorsResponse,
  Forecast,
  ForecastResponse,
  HistoryResponse,
  NowcastLive,
} from "./types";

const BASE = import.meta.env.VITE_API_BASE ?? "/api";
const KEY = import.meta.env.VITE_API_KEY ?? "";

async function get<T>(path: string): Promise<T> {
  const headers: Record<string, string> = {};
  if (KEY) headers["X-API-Key"] = KEY;
  const res = await fetch(`${BASE}${path}`, { headers });
  if (!res.ok) {
    let detail = "";
    try {
      detail = (await res.json())?.error ?? "";
    } catch {
      /* non-JSON error body */
    }
    throw new Error(`${res.status} ${path}${detail ? ` — ${detail}` : ""}`);
  }
  return res.json() as Promise<T>;
}

const q = (params: Record<string, string>) =>
  "?" + new URLSearchParams(params).toString();

export const api = {
  catalog: () => get<Catalog>("/meta/catalog"),
  currentHalf: () => get<CurrentHalf>("/context/current-half"),

  forecast: (ticker: string, target: string, method = "auto") =>
    get<ForecastResponse>(
      "/forecast" + q({ scope: "financials", ticker, target, method }),
    ).then((r) => r.forecast[ticker.toUpperCase()] as Forecast),

  compare: (ticker: string, target: string) =>
    get<CompareResponse>("/forecast/compare" + q({ ticker, target })),

  backtestSeries: (ticker: string, target: string, method: string) =>
    get<BacktestSeries>("/backtest/series" + q({ ticker, target, method })),

  history: (ticker: string, target: string) =>
    get<HistoryResponse>("/history" + q({ ticker, target })),

  factors: (ticker: string, target: string) =>
    get<FactorsResponse>("/context" + q({ ticker, target })),

  // Live same-half nowcast belief (all tickers, all methods in one payload).
  nowcastLive: () => get<NowcastLive>("/nowcast/live"),
};
