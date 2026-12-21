import { api } from "../api";
import { useAsync } from "../hooks";
import { fmtKES, methodName } from "../format";
import { Card, ErrorState, Loading } from "../components/ui";
import { CurrentHalfCard } from "../components/CurrentHalfCard";
import { composeFullYear } from "../fullyear";
import type { CatalogTicker, HistoryPoint } from "../types";

interface Period {
  point: number | null;
  ref: number | null; // the prior actual the delta is measured against
}
interface OverviewRow extends CatalogTicker {
  half: Period;
  full: Period;
}

async function loadOverview(target: string): Promise<OverviewRow[]> {
  const cat = await api.catalog();
  return Promise.all(
    cat.tickers.map(async (t) => {
      // AI-FM (tabpfn) is the best performer across tickers; it's served from
      // the precomputed cache on the deploy, so the grid stays cheap even on a
      // small free instance. Open a company for the full model comparison.
      const [fc, hist] = await Promise.all([
        api.forecast(t.ticker, target, "tabpfn").catch(() => null),
        api.history(t.ticker, target).catch(() => ({ history: [] as HistoryPoint[] })),
      ]);
      const h = hist.history;
      const last = h.length ? h[h.length - 1].value : null;
      const fy = composeFullYear(h, undefined, fc ?? undefined);
      return {
        ...t,
        half: { point: fc?.point_estimate ?? null, ref: last },
        full: { point: fy.forecast?.aifm?.point ?? null, ref: fy.lastFy?.value ?? null },
      };
    }),
  );
}

function PeriodRow({ label, p }: { label: string; p: Period }) {
  const up = p.point != null && p.ref != null && p.point >= p.ref;
  return (
    <div className="ov-period">
      <span className="ov-label">{label}</span>
      <div className="ov-figure">
        <span className="ov-value">{fmtKES(p.point)}</span>
        {p.point != null && p.ref != null && (
          <span className={`badge ${up ? "up" : "down"}`}>
            {up ? "▲" : "▼"} vs {fmtKES(p.ref, true)}
          </span>
        )}
      </div>
    </div>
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
      <Card
        title="Forecast overview"
        caption={`Next half-year & full-year ${target.replace("_", " ")} per company — ${methodName("tabpfn")}`}
      >
        {loading && <Loading what="forecasts" />}
        {error && <ErrorState error={error} />}
        {data && (
          <div className="grid ticker-grid">
            {data.map((r) => (
              <button key={r.ticker} className="card ticker-card" onClick={() => onOpen(r.ticker)}>
                <div className="tkr">{r.ticker}</div>
                <div className="name">{r.name}</div>
                <PeriodRow label="Half-year" p={r.half} />
                <PeriodRow label="Full-year" p={r.full} />
                <div className="sector-tag">{methodName("tabpfn")}</div>
              </button>
            ))}
          </div>
        )}
      </Card>
      <CurrentHalfCard />
    </div>
  );
}
