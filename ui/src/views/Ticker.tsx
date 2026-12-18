import { useEffect, useState } from "react";
import { api } from "../api";
import { useAsync } from "../hooks";
import type { Palette } from "../theme";
import { methodName } from "../format";
import { Card, ErrorState, Loading } from "../components/ui";
import { HistoryForecastChart } from "../components/HistoryForecastChart";
import { DriversChart } from "../components/DriversChart";
import { BacktestTrackRecord } from "../components/BacktestTrackRecord";
import { ModelComparisonTable } from "../components/ModelComparisonTable";
import { FactorsPanel } from "../components/FactorsPanel";

// Preferred display order; the dropdown only shows the ones the backend reports
// as installed (a slim deploy omits lightgbm/tabpfn/srmr/varx).
// Ordered by performance (avg direction accuracy + MAE across all tickers, from
// the serving cache): TabPFN is the strongest and the default; LightGBM has the
// lowest error after it; the rest follow by direction accuracy. repeat_last
// omitted from the dashboard (kept in the cache; see ModelComparisonTable).
const SELECTABLE = ["tabpfn", "lightgbm", "elasticnet", "ridge", "ols", "srmr", "drift", "varx"];

export function Ticker({
  ticker,
  target,
  name,
  palette,
}: {
  ticker: string;
  target: string;
  name: string;
  palette: Palette;
}) {
  const [method, setMethod] = useState("tabpfn");

  // Independent fetches so one failing request can't blank the whole page
  // (e.g. a slow /backtest shouldn't hide history, drivers, or factors).
  const histA = useAsync(() => api.history(ticker, target), [ticker, target]);
  const compareA = useAsync(() => api.compare(ticker, target), [ticker, target]);
  const factorsA = useAsync(() => api.factors(ticker, target), [ticker, target]);
  const catalogA = useAsync(() => api.catalog(), []); // ticker-independent
  const forecastA = useAsync(
    () => api.forecast(ticker, target, method).catch(() => null),
    [ticker, target, method],
  );
  const backtestA = useAsync(() => api.backtestSeries(ticker, target, method), [ticker, target, method]);

  // Offer only installed methods; fall back the selection if it's unavailable.
  const installed = catalogA.data?.methods;
  const options = installed ? SELECTABLE.filter((m) => installed.includes(m)) : SELECTABLE;
  useEffect(() => {
    if (installed && !installed.includes(method)) {
      setMethod(options[0] ?? "drift");
    }
  }, [installed]); // eslint-disable-line react-hooks/exhaustive-deps

  const hist = histA.data?.history ?? [];
  const last = hist.length ? hist[hist.length - 1].value : null;
  const factors = [...(factorsA.data?.macro ?? []), ...(factorsA.data?.micro ?? [])];

  return (
    <div className="grid" style={{ gap: 16 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        <h2 style={{ margin: 0 }}>{ticker}</h2>
        <span className="caption" style={{ margin: 0 }}>{name} · {target.replace("_", " ")}</span>
        <div style={{ marginLeft: "auto", display: "flex", alignItems: "center", gap: 8 }}>
          <span className="caption" style={{ margin: 0 }}>Model</span>
          <select className="model-select" value={method} onChange={(e) => setMethod(e.target.value)}>
            {options.map((m) => (
              <option key={m} value={m}>{methodName(m)}</option>
            ))}
          </select>
        </div>
      </div>

      <div className="grid detail-layout">
        <Card title="History & forecast" caption={`Past half-year ${target.replace("_", " ")} with the ${methodName(method)} forecast and its interval`}>
          {histA.loading || forecastA.loading ? <Loading what="forecast" /> :
            histA.error ? <ErrorState error={histA.error} /> :
            <HistoryForecastChart history={histA.data!.history} forecast={forecastA.data ?? null} palette={palette} />}
        </Card>

        <Card title="Top Drivers" caption={`What moves the ${methodName(method)} forecast`}>
          {forecastA.loading ? <Loading what="drivers" /> :
            forecastA.error ? <ErrorState error={forecastA.error} /> :
            <DriversChart
              drivers={forecastA.data?.drivers ?? []}
              method={forecastA.data?.method ?? method}
              selectedMethod={method}
              factors={factors}
              palette={palette} />}
        </Card>
      </div>

      <Card title="Track record" caption={`How ${methodName(method)} would have predicted past half-years vs the drift benchmark`}>
        {backtestA.loading ? <Loading what="backtest" /> :
          backtestA.error ? <ErrorState error={backtestA.error} /> :
          <BacktestTrackRecord bt={backtestA.data!} palette={palette} />}
      </Card>

      <div className="grid detail-layout">
        <Card title="Model comparison" caption="Every method's next-half forecast — click a model to see its backtest">
          {compareA.loading ? <Loading what="models" /> :
            compareA.error ? <ErrorState error={compareA.error} /> :
            <ModelComparisonTable compare={compareA.data!} current={last} selected={method} onSelect={setMethod} />}
        </Card>

        <Card title="Relevant economic factors" caption="The macro & company inputs behind the next-period forecast">
          {factorsA.loading ? <Loading what="factors" /> :
            factorsA.error ? <ErrorState error={factorsA.error} /> :
            <FactorsPanel macro={factorsA.data!.macro} micro={factorsA.data!.micro} />}
        </Card>
      </div>
    </div>
  );
}
