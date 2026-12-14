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
const SELECTABLE = ["ridge", "lightgbm", "tabpfn", "ols", "elasticnet", "drift", "srmr", "varx", "repeat_last"];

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
  const [method, setMethod] = useState("ridge");

  // Static per (ticker, target): history, model comparison, factors, catalog.
  const base = useAsync(
    () => Promise.all([
      api.history(ticker, target),
      api.compare(ticker, target),
      api.factors(ticker, target),
      api.catalog(),
    ]),
    [ticker, target],
  );

  // Offer only installed methods; fall back the selection if it's unavailable.
  const installed = base.data?.[3].methods;
  const options = installed ? SELECTABLE.filter((m) => installed.includes(m)) : SELECTABLE;
  useEffect(() => {
    if (installed && !installed.includes(method)) {
      setMethod(options[0] ?? "drift");
    }
  }, [installed]); // eslint-disable-line react-hooks/exhaustive-deps

  // Per method: the headline forecast and its backtest track record.
  const per = useAsync(
    () => Promise.all([
      api.forecast(ticker, target, method).catch(() => null),
      api.backtestSeries(ticker, target, method),
    ]),
    [ticker, target, method],
  );

  const hist = base.data?.[0].history ?? [];
  const last = hist.length ? hist[hist.length - 1].value : null;

  return (
    <div className="grid" style={{ gap: 16 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        <h2 style={{ margin: 0 }}>{ticker}</h2>
        <span className="caption" style={{ margin: 0 }}>{name} · {target.replace("_", " ")}</span>
        <div style={{ marginLeft: "auto", display: "flex", alignItems: "center", gap: 8 }}>
          <span className="caption" style={{ margin: 0 }}>Model</span>
          <select value={method} onChange={(e) => setMethod(e.target.value)}>
            {options.map((m) => (
              <option key={m} value={m}>{methodName(m)}</option>
            ))}
          </select>
        </div>
      </div>

      <div className="grid detail-layout">
        <Card title="History & forecast" caption={`Past half-year ${target.replace("_", " ")} with the ${methodName(method)} forecast and its interval`}>
          {base.loading || per.loading ? <Loading what="forecast" /> :
            base.error ? <ErrorState error={base.error} /> :
            <HistoryForecastChart history={base.data![0].history} forecast={per.data?.[0] ?? null} palette={palette} />}
        </Card>

        <Card title="Top Drivers" caption={`What moves the ${methodName(method)} forecast`}>
          {per.loading ? <Loading what="drivers" /> :
            per.error ? <ErrorState error={per.error} /> :
            <DriversChart
              drivers={per.data?.[0]?.drivers ?? []}
              method={per.data?.[0]?.method ?? method}
              selectedMethod={method}
              factors={[...(base.data?.[2].macro ?? []), ...(base.data?.[2].micro ?? [])]}
              palette={palette} />}
        </Card>
      </div>

      <Card title="Track record" caption={`How ${methodName(method)} would have predicted past half-years vs the drift benchmark`}>
        {per.loading ? <Loading what="backtest" /> :
          per.error ? <ErrorState error={per.error} /> :
          <BacktestTrackRecord bt={per.data![1]} palette={palette} />}
      </Card>

      <div className="grid detail-layout">
        <Card title="Model comparison" caption="Every method's next-half forecast — click a model to see its backtest">
          {base.loading ? <Loading what="models" /> :
            base.error ? <ErrorState error={base.error} /> :
            <ModelComparisonTable compare={base.data![1]} current={last} selected={method} onSelect={setMethod} />}
        </Card>

        <Card title="Relevant economic factors" caption="The macro & company inputs behind the next-period forecast">
          {base.loading ? <Loading what="factors" /> :
            base.error ? <ErrorState error={base.error} /> :
            <FactorsPanel macro={base.data![2].macro} micro={base.data![2].micro} />}
        </Card>
      </div>
    </div>
  );
}
