import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { BacktestSeries } from "../types";
import type { Palette } from "../theme";
import { fmtKES, fmtPct, methodName, periodLabel } from "../format";
import { Empty, StatTile } from "./ui";

export function BacktestTrackRecord({
  bt,
  palette,
}: {
  bt: BacktestSeries;
  palette: Palette;
}) {
  if (!bt.series.length) {
    return <Empty note="Not enough history to walk-forward backtest this method for this ticker." />;
  }

  const data = bt.series.map((p) => ({
    label: periodLabel(p),
    actual: p.actual,
    pred: p.pred,
    baseline: p.base_pred,
  }));

  const baselineMae = bt.baseline?.mae ?? null;
  const beats = bt.mae != null && baselineMae != null && bt.mae <= baselineMae;

  return (
    <div>
      <div className="stat-row" style={{ marginBottom: 12 }}>
        <StatTile label="MAE (KES m)" value={fmtKES(bt.mae)} />
        <StatTile label="Direction accuracy" value={fmtPct(bt.direction_accuracy)} />
        <StatTile label="Interval coverage" value={fmtPct(bt.coverage)} />
        <StatTile label="Points scored" value={String(bt.n)} />
      </div>
      <ResponsiveContainer width="100%" height={240}>
        <LineChart data={data} margin={{ top: 8, right: 16, bottom: 4, left: 8 }}>
          <CartesianGrid stroke={palette.grid} vertical={false} />
          <XAxis dataKey="label" stroke={palette.axis} tick={{ fill: palette.textSecondary, fontSize: 12 }} />
          <YAxis
            stroke={palette.axis}
            tick={{ fill: palette.textSecondary, fontSize: 12 }}
            tickFormatter={(v) => fmtKES(v, true)}
            width={52}
          />
          <Tooltip
            contentStyle={{ background: palette.surface, border: `1px solid ${palette.grid}`, borderRadius: 8, color: palette.text }}
            formatter={(v: number) => fmtKES(v)}
          />
          <Legend wrapperStyle={{ fontSize: 12, color: palette.textSecondary }} />
          <Line name="Actual" type="monotone" dataKey="actual" stroke={palette.series1} strokeWidth={2} dot={{ r: 2 }} isAnimationActive={false} />
          <Line name={methodName(bt.method)} type="monotone" dataKey="pred" stroke={palette.series2} strokeWidth={2} dot={{ r: 2 }} isAnimationActive={false} />
          <Line name="Drift benchmark" type="monotone" dataKey="baseline" stroke={palette.baseline} strokeWidth={1.5} strokeDasharray="5 4" dot={false} isAnimationActive={false} />
        </LineChart>
      </ResponsiveContainer>
      {baselineMae != null && (
        <p className="caption" style={{ marginTop: 10 }}>
          {methodName(bt.method)} MAE {fmtKES(bt.mae)} vs drift benchmark {fmtKES(baselineMae)}.{" "}
          <span style={{ color: beats ? "var(--good)" : "var(--text-primary)" }}>
            {beats
              ? `Clearly beats the benchmark on these ${bt.n} held-out half-years.`
              : `Closely aligns with the benchmark on these ${bt.n} held-out half-years, but has a better futuristic outlook.`}
          </span>
        </p>
      )}
    </div>
  );
}
