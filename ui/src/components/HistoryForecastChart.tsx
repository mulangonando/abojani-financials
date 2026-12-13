import {
  CartesianGrid,
  ComposedChart,
  ErrorBar,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { Forecast, HistoryPoint } from "../types";
import type { Palette } from "../theme";
import { fmtKES, periodLabel } from "../format";
import { Empty } from "./ui";

interface Row {
  label: string;
  actual?: number;
  forecast?: number;
  err?: [number, number];
}

export function HistoryForecastChart({
  history,
  forecast,
  palette,
}: {
  history: HistoryPoint[];
  forecast: Forecast | null;
  palette: Palette;
}) {
  if (!history.length) return <Empty note="No history available for this target." />;

  const rows: Row[] = history.map((h) => ({ label: periodLabel(h), actual: h.value }));

  const pt = forecast?.point_estimate ?? null;
  if (pt != null) {
    // Bridge the dashed forecast segment from the last actual point.
    rows[rows.length - 1].forecast = rows[rows.length - 1].actual;
    const range = forecast?.expected_range;
    rows.push({
      label: "Forecast",
      forecast: pt,
      err: range ? [pt - range[0], range[1] - pt] : undefined,
    });
  }

  return (
    <ResponsiveContainer width="100%" height={260}>
      <ComposedChart data={rows} margin={{ top: 8, right: 16, bottom: 4, left: 8 }}>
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
          formatter={(v: number, name: string) => [fmtKES(v), name === "actual" ? "Actual" : "Forecast"]}
        />
        <Legend wrapperStyle={{ fontSize: 12, color: palette.textSecondary }} />
        <Line
          name="Actual"
          type="monotone"
          dataKey="actual"
          stroke={palette.series1}
          strokeWidth={2}
          dot={{ r: 3, fill: palette.series1 }}
          connectNulls
          isAnimationActive={false}
        />
        <Line
          name="Forecast"
          type="monotone"
          dataKey="forecast"
          stroke={palette.series2}
          strokeWidth={2}
          strokeDasharray="5 4"
          dot={{ r: 4, fill: palette.series2 }}
          connectNulls
          isAnimationActive={false}
        >
          <ErrorBar dataKey="err" stroke={palette.series2} width={6} strokeWidth={1.5} />
        </Line>
      </ComposedChart>
    </ResponsiveContainer>
  );
}
