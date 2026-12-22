import type { NowcastBelief, NowcastLive } from "../types";
import type { Palette } from "../theme";
import { fmtKES, fmtPct } from "../format";
import { Empty } from "./ui";

// Role labels for the nowcast methods (parallel to the forecast's AI/ML/benchmark).
const ROLE_LABEL: Record<string, string> = {
  tabpfn_quantile: "AI · Tabular FM",
  lightgbm_quantile: "ML · LightGBM",
  seasonal: "Benchmark · Seasonal",
};

// Signed percent of a fraction (growth is already a fraction).
function sgnPct(frac: number | null | undefined, digits = 1): string {
  if (frac == null || Number.isNaN(frac)) return "—";
  return (frac >= 0 ? "+" : "") + (frac * 100).toFixed(digits) + "%";
}

function Dot({ color }: { color: string }) {
  return (
    <span
      style={{ width: 10, height: 10, borderRadius: 999, background: color, flex: "0 0 auto", alignSelf: "center" }}
    />
  );
}

function Arrow({ dir, palette }: { dir: "up" | "down"; palette: Palette }) {
  const c = dir === "up" ? palette.good : palette.negative;
  return <span style={{ color: c, fontWeight: 700 }}>{dir === "up" ? "▲" : "▼"}</span>;
}

export function NowcastCard({
  live,
  ticker,
  target,
  palette,
}: {
  live: NowcastLive;
  ticker: string;
  target: string;
  palette: Palette;
}) {
  const T = ticker.toUpperCase();
  const beliefOf = (methodKey: string | null): NowcastBelief | null => {
    if (!methodKey) return null;
    const blk = live.methods[methodKey]?.targets[target];
    if (!blk) return null;
    return blk.beliefs.find((b) => b.ticker === T) ?? null;
  };

  // Identity colors: AI = predicted orange, ML = blue, benchmark = violet (same
  // roles as the forecast box, so the two cards read as one system).
  const C: Record<string, string> = {
    [live.primary]: palette.series2,
    lightgbm_quantile: palette.series1,
    ...(live.benchmark ? { [live.benchmark]: palette.baseline } : {}),
  };

  // Display order; dedupe (e.g. if TabPFN fell back and primary === ML) and drop
  // methods with no belief for this ticker/target.
  const keys = [live.primary, "lightgbm_quantile", live.benchmark].filter(
    (k, i, a): k is string => !!k && a.indexOf(k) === i,
  );
  const rows = keys.map((k) => ({ key: k, belief: beliefOf(k) })).filter((r) => r.belief);

  if (!rows.length) return <Empty note="No live nowcast for this ticker / target yet." />;

  const ref = rows[0].belief!;
  const stale = live.stale_sources ?? [];

  return (
    <div className="grid" style={{ gap: 10 }}>
      <div className="caption" style={{ margin: 0 }}>
        Current half ends {ref.half_end} · {fmtPct(ref.elapsed_fraction)} elapsed · as of {live.as_of}
      </div>

      <div className="grid" style={{ gap: 8 }}>
        {rows.map(({ key, belief }) => {
          const b = belief!;
          const color = C[key] ?? palette.textSecondary;
          const roleLabel = ROLE_LABEL[key] ?? key;
          const interval = b.interval;
          return (
            <div key={key} style={{ display: "flex", alignItems: "baseline", gap: 10, flexWrap: "wrap" }}>
              <Dot color={color} />
              <span style={{ minWidth: 138, color: palette.text, fontWeight: 600, fontSize: 13 }}>{roleLabel}</span>
              <Arrow dir={b.direction} palette={palette} />
              <span
                style={{
                  fontWeight: 700,
                  fontSize: 15,
                  color: palette.text,
                  fontVariantNumeric: "tabular-nums",
                  minWidth: 90,
                }}
              >
                {fmtKES(b.point_level)}
              </span>
              <span style={{ color: palette.textSecondary, fontSize: 12 }}>
                {sgnPct(b.growth)} vs last half
                {b.p_down != null ? ` · P(down) ${fmtPct(b.p_down)}` : ""}
                {b.downside_level != null ? ` · downside ${fmtKES(b.downside_level, true)}` : ""}
              </span>
              {interval && (
                <span style={{ color: palette.textSecondary, fontSize: 11 }}>
                  [{fmtKES(interval[0], true)} – {fmtKES(interval[1], true)}]
                </span>
              )}
            </div>
          );
        })}
      </div>

      {stale.length > 0 && (
        <p className="empty-note" style={{ marginTop: 0, fontSize: 11 }}>
          Market markers not yet refreshed ({stale.join(", ")}) — this belief leans on prior results and seasonality.
        </p>
      )}
    </div>
  );
}
