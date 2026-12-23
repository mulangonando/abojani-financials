import { useEffect, useState } from "react";
import { api } from "./api";
import { useAsync } from "./hooks";
import { useTheme, type ThemeMode } from "./theme";
import { Overview } from "./views/Overview";
import { Ticker } from "./views/Ticker";

const THEME_ICON: Record<ThemeMode, string> = { indigo: "✦", brand: "❖", light: "☀︎", dark: "☾", system: "◐" };
const THEME_NEXT: Record<ThemeMode, ThemeMode> = { indigo: "brand", brand: "light", light: "dark", dark: "system", system: "indigo" };

export default function App() {
  const { mode, setMode, palette } = useTheme();
  const [target, setTarget] = useState("net_profit");
  const [ticker, setTicker] = useState<string | null>(null);

  const catalog = useAsync(() => api.catalog(), []);
  const targets = catalog.data?.targets ?? ["net_profit", "profit_before_tax"];
  const name = catalog.data?.tickers.find((t) => t.ticker === ticker)?.name ?? ticker ?? "";

  // When opening a company, if the current target isn't one its models can fit
  // (e.g. SCOM net_profit), switch to one that is — so the deep-dive doesn't
  // open on a drift fallback. The user can still change it in the header.
  useEffect(() => {
    if (!ticker || !catalog.data?.ticker_targets) return;
    const fit = catalog.data.ticker_targets[ticker];
    if (fit && fit.length && !fit.includes(target)) setTarget(fit[0]);
  }, [ticker, catalog.data]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <>
      <header className="app-header">
        <div>
          <h1>
            {ticker ? (
              <button className="link" onClick={() => setTicker(null)}>← Abojani Insight</button>
            ) : (
              "Abojani Insight"
            )}
          </h1>
          <div className="sub">NSE half-year P&amp;L forecasts & explainability</div>
        </div>
        <div className="header-controls">
          <select value={target} onChange={(e) => setTarget(e.target.value)} aria-label="Target">
            {targets.map((t) => (
              <option key={t} value={t}>{t.replace("_", " ")}</option>
            ))}
          </select>
          <button className="toggle" onClick={() => setMode(THEME_NEXT[mode])} title={`Theme: ${mode}`}>
            {THEME_ICON[mode]}
          </button>
        </div>
      </header>

      <main className="container">
        {ticker ? (
          <Ticker ticker={ticker} target={target} name={name} palette={palette} />
        ) : (
          <Overview target={target} onOpen={setTicker} />
        )}
      </main>
    </>
  );
}
