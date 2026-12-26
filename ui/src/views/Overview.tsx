import { api } from "../api";
import { useAsync } from "../hooks";
import { fmtKES, methodName } from "../format";
import { Card, ErrorState, Loading } from "../components/ui";
import { CurrentHalfCard } from "../components/CurrentHalfCard";
import { liveFullYear } from "../components/NowcastCard";
import { composeFullYear } from "../fullyear";
import type { CatalogTicker, HistoryPoint, NowcastBelief } from "../types";

interface Period {
  point: number | null;
  ref: number | null; // the prior actual the delta is measured against
}
interface NowInfo {
  belief: NowcastBelief;
  fy: { fyLabel: string; value: number } | null; // live full-year (H2: H1-actual + H2-nowcast; H1: H1-nowcast + seasonal-H2)
}
interface OverviewRow extends CatalogTicker {
  half: Period;
  full: Period;
  now: NowInfo | null;
}

async function loadOverview(target: string): Promise<OverviewRow[]> {
  const cat = await api.catalog();
  // One nowcast payload covers every ticker; fetch it once (best-effort).
  const now = await api.nowcastLive().catch(() => null);
  const aiBlk = now ? now.methods[now.primary]?.targets[target] : undefined;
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
      const belief = aiBlk?.beliefs.find((b) => b.ticker === t.ticker.toUpperCase()) ?? null;
      return {
        ...t,
        half: { point: fc?.point_estimate ?? null, ref: last },
        full: { point: fy.forecast?.aifm?.point ?? null, ref: fy.lastFy?.value ?? null },
        now: belief ? { belief, fy: liveFullYear(belief) } : null,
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

// The live nowcast, summarised as the in-progress full-year estimate (AI model,
// updates daily). Leads with the composed full-year (H1 actual + H2 nowcast, or
// H1 nowcast + seasonal H2) and its change vs the last completed full year — the
// half-year detail lives in the deep-dive card.
function NowRow({ now }: { now: NowInfo }) {
  const b = now.belief;
  const fyVal = b.fy_estimate ?? now.fy?.value ?? null;
  const fyPrior = b.fy_prior ?? null;
  const fyLabel = now.fy?.fyLabel ?? (b.label ? b.label.replace(/\s*H[12]\s*$/, "") : "FY");
  const pct =
    fyVal != null && fyPrior != null && fyPrior !== 0
      ? Math.round((fyVal / fyPrior - 1) * 100)
      : null;
  const up = pct != null ? pct >= 0 : b.direction === "up";
  return (
    <div className="ov-period">
      <span className="ov-label">Live {fyLabel} est</span>
      <div className="ov-figure">
        <span className="ov-value">{fmtKES(fyVal)}</span>
        {pct != null && fyPrior != null && (
          <span className={`badge ${up ? "up" : "down"}`}>
            {up ? "▲" : "▼"} {pct >= 0 ? "+" : ""}
            {pct}% vs {fmtKES(fyPrior, true)}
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
        caption={`Next half-year and full-year ${target.replace("_", " ")} per company (${methodName("tabpfn")})`}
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
                {r.now && <NowRow now={r.now} />}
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
