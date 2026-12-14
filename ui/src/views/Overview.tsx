import { api } from "../api";
import { useAsync } from "../hooks";
import { fmtKES, methodName } from "../format";
import { Card, ErrorState, Loading } from "../components/ui";
import { CurrentHalfCard } from "../components/CurrentHalfCard";
import type { CatalogTicker } from "../types";

interface OverviewRow extends CatalogTicker {
  point: number | null;
  method: string;
  last: number | null;
}

async function loadOverview(target: string): Promise<OverviewRow[]> {
  const cat = await api.catalog();
  return Promise.all(
    cat.tickers.map(async (t) => {
      const [fc, hist] = await Promise.all([
        // Drift is the instant benchmark (no model fitting / walk-forward), so
        // the overview grid stays cheap even on a small free-tier instance.
        // Open a company to run the heavier per-model forecasts + backtests.
        api.forecast(t.ticker, target, "drift").catch(() => null),
        api.history(t.ticker, target).catch(() => ({ history: [] as { value: number }[] })),
      ]);
      const h = hist.history;
      return {
        ...t,
        point: fc?.point_estimate ?? null,
        method: fc?.method ?? "",
        last: h.length ? h[h.length - 1].value : null,
      };
    }),
  );
}

export function Overview({
  target,
  onOpen,
}: {
  target: string;
  onOpen: (ticker: string) => void;
}) {
  const { data, error, loading } = useAsync(() => loadOverview(target), [target]);

  return (
    <div className="grid overview-layout">
      <Card title="Forecast overview" caption={`Next half-year ${target.replace("_", " ")} per company (drift benchmark)`}>
        {loading && <Loading what="forecasts" />}
        {error && <ErrorState error={error} />}
        {data && (
          <div className="grid ticker-grid">
            {data.map((r) => {
              const up = r.point != null && r.last != null && r.point >= r.last;
              return (
                <button key={r.ticker} className="card ticker-card" onClick={() => onOpen(r.ticker)}>
                  <div className="tkr">{r.ticker}</div>
                  <div className="name">{r.name}</div>
                  <div className="point">{fmtKES(r.point)}</div>
                  {r.point != null && r.last != null && (
                    <span className={`badge ${up ? "up" : "down"}`}>
                      {up ? "▲" : "▼"} vs {fmtKES(r.last, true)}
                    </span>
                  )}
                  {r.method && <div className="sector-tag">{methodName(r.method)}</div>}
                </button>
              );
            })}
          </div>
        )}
      </Card>
      <CurrentHalfCard />
    </div>
  );
}
