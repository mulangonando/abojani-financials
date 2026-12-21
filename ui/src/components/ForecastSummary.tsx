import { useState } from "react";
import {
  CartesianGrid,
  ComposedChart,
  ErrorBar,
  Legend,
  Line,
  ResponsiveContainer,
  XAxis,
  YAxis,
} from "recharts";
import type { CompareResponse, HistoryPoint } from "../types";
import { isError } from "../types";
import type { Palette } from "../theme";
import { fmtKES } from "../format";
import { Empty } from "./ui";
import { composeFullYear } from "../fullyear";

type Mode = "half" | "full";

interface Marker {
  point: number;
  range: [number, number] | null;
}
interface Row {
  label: string;
  actual?: number;
  drift?: number;
  aifm?: number;
  driftErr?: [number, number];
  aifmErr?: [number, number];
}

// Signed % delta of a against b, or null when b is 0/missing.
function delta(a: number | null, b: number | null): string | null {
  if (a == null || b == null || b === 0) return null;
  const f = (a - b) / Math.abs(b);
  return (f >= 0 ? "+" : "") + (f * 100).toFixed(1) + "%";
}

function errOf(m: Marker | null): [number, number] | undefined {
  if (!m || !m.range) return undefined;
  return [m.point - m.range[0], m.range[1] - m.point];
}

function buildRows(
  actuals: { label: string; value: number }[],
  forecastLabel: string | null,
  drift: Marker | null,
  aifm: Marker | null,
): Row[] {
  const rows: Row[] = actuals.map((a) => ({ label: a.label, actual: a.value }));
  if (forecastLabel && (drift || aifm)) {
    // Bridge the dashed forecast segments from the last actual point.
    if (rows.length) {
      const lastRow = rows[rows.length - 1];
      if (drift) lastRow.drift = lastRow.actual;
      if (aifm) lastRow.aifm = lastRow.actual;
    }
    rows.push({
      label: forecastLabel,
      drift: drift?.point,
      aifm: aifm?.point,
      driftErr: errOf(drift),
      aifmErr: errOf(aifm),
    });
  }
  return rows;
}

function Dot({ color }: { color: string }) {
  return (
    <span
      style={{ width: 10, height: 10, borderRadius: 999, background: color, flex: "0 0 auto", alignSelf: "center" }}
    />
  );
}

function StatLine({
  color,
  name,
  sub,
  value,
  note,
  palette,
}: {
  color: string;
  name: string;
  sub: string;
  value: string;
  note?: string | null;
  palette: Palette;
}) {
  return (
    <div style={{ display: "flex", alignItems: "baseline", gap: 10 }}>
      <Dot color={color} />
      <span style={{ minWidth: 78, color: palette.text, fontWeight: 600, fontSize: 13 }}>{name}</span>
      <span style={{ color: palette.textSecondary, fontSize: 12, minWidth: 92 }}>{sub}</span>
      <span style={{ fontWeight: 700, fontSize: 15, color: palette.text, fontVariantNumeric: "tabular-nums" }}>
        {value}
      </span>
      {note && <span style={{ color: palette.textSecondary, fontSize: 12 }}>{note}</span>}
    </div>
  );
}

export function ForecastSummary({
  history,
  compare,
  palette,
}: {
  history: HistoryPoint[];
  compare: CompareResponse | null;
  palette: Palette;
}) {
  const [mode, setMode] = useState<Mode>("half");

  if (!history.length) return <Empty note="No history available for this target." />;

  const C = { actual: palette.series1, drift: palette.baseline, aifm: palette.series2 };

  const driftRaw = compare?.methods?.drift;
  const aifmRaw = compare?.methods?.tabpfn;
  const toMarker = (f: typeof driftRaw): Marker | null =>
    !f || isError(f) || f.point_estimate == null ? null : { point: f.point_estimate, range: f.expected_range };

  // ---- assemble per mode ----
  let actuals: { label: string; value: number }[];
  let forecastLabel: string | null;
  let drift: Marker | null;
  let aifm: Marker | null;
  let lastLabel: string;
  let lastValue: number | null;
  let unavailableNote: string | null = null;

  if (mode === "half") {
    actuals = history.map((h) => ({ label: h.label ?? h.period_end, value: h.value }));
    drift = toMarker(driftRaw);
    aifm = toMarker(aifmRaw);
    forecastLabel = "Next half";
    const lastPt = history[history.length - 1];
    lastLabel = lastPt.label ?? lastPt.period_end;
    lastValue = lastPt.value;
  } else {
    const fy = composeFullYear(history, driftRaw, aifmRaw);
    actuals = fy.fyActuals;
    drift = fy.forecast?.drift ?? null;
    aifm = fy.forecast?.aifm ?? null;
    forecastLabel = fy.forecast?.available ? fy.forecast.label : null;
    lastLabel = fy.lastFy?.label ?? "—";
    lastValue = fy.lastFy?.value ?? null;
    if (fy.forecast && !fy.forecast.available) unavailableNote = fy.forecast.reason ?? null;
  }

  const rows = buildRows(actuals, forecastLabel, drift, aifm);
  const forecastNoun = mode === "half" ? "next half-year" : "full-year";

  return (
    <div className="grid" style={{ gap: 12 }}>
      {/* Half-year / Full-year toggle */}
      <div style={{ display: "flex", gap: 6 }}>
        {(["half", "full"] as Mode[]).map((m) => (
          <button
            key={m}
            className="toggle"
            onClick={() => setMode(m)}
            style={
              mode === m
                ? { borderColor: palette.series1, color: palette.text, fontWeight: 600 }
                : { color: palette.textSecondary }
            }
          >
            {m === "half" ? "Half-year" : "Full-year"}
          </button>
        ))}
      </div>

      {/* The three numbers */}
      <div className="grid" style={{ gap: 6 }}>
        <StatLine
          color={C.actual}
          name="Last"
          sub={lastLabel}
          value={fmtKES(lastValue)}
          note="released result"
          palette={palette}
        />
        <StatLine
          color={C.drift}
          name="Benchmark"
          sub={`Drift · ${forecastNoun}`}
          value={fmtKES(drift?.point ?? null)}
          note={delta(drift?.point ?? null, lastValue) ? `${delta(drift?.point ?? null, lastValue)} vs last` : null}
          palette={palette}
        />
        <StatLine
          color={C.aifm}
          name="AI-FM"
          sub={`AI model · ${forecastNoun}`}
          value={fmtKES(aifm?.point ?? null)}
          note={
            aifm
              ? [
                  delta(aifm.point, lastValue) ? `${delta(aifm.point, lastValue)} vs last` : null,
                  delta(aifm.point, drift?.point ?? null) ? `${delta(aifm.point, drift?.point ?? null)} vs benchmark` : null,
                ]
                  .filter(Boolean)
                  .join(" · ") || null
              : null
          }
          palette={palette}
        />
      </div>

      {unavailableNote && <p className="empty-note" style={{ marginTop: 0 }}>{unavailableNote}</p>}

      {/* Chart: actual line + both forecast markers with intervals */}
      {rows.length === 0 ? (
        <Empty note="No full-year actuals or forecast available for this target yet." />
      ) : (
        <ResponsiveContainer width="100%" height={240}>
          <ComposedChart data={rows} margin={{ top: 8, right: 16, bottom: 4, left: 8 }}>
            <CartesianGrid stroke={palette.grid} vertical={false} />
            <XAxis dataKey="label" stroke={palette.axis} tick={{ fill: palette.textSecondary, fontSize: 12 }} />
            <YAxis
              stroke={palette.axis}
              tick={{ fill: palette.textSecondary, fontSize: 12 }}
              tickFormatter={(v) => fmtKES(v, true)}
              width={52}
            />
            <Legend wrapperStyle={{ fontSize: 12, color: palette.textSecondary }} />
            <Line
              name="Last / Actual"
              type="monotone"
              dataKey="actual"
              stroke={C.actual}
              strokeWidth={2}
              dot={{ r: 3, fill: C.actual }}
              connectNulls
              isAnimationActive={false}
            />
            <Line
              name="Benchmark (Drift)"
              type="monotone"
              dataKey="drift"
              stroke={C.drift}
              strokeWidth={2}
              strokeDasharray="5 4"
              dot={{ r: 4, fill: C.drift }}
              connectNulls
              isAnimationActive={false}
            >
              <ErrorBar dataKey="driftErr" stroke={C.drift} width={6} strokeWidth={1.5} />
            </Line>
            <Line
              name="AI-FM"
              type="monotone"
              dataKey="aifm"
              stroke={C.aifm}
              strokeWidth={2}
              strokeDasharray="5 4"
              dot={{ r: 4, fill: C.aifm }}
              connectNulls
              isAnimationActive={false}
            >
              <ErrorBar dataKey="aifmErr" stroke={C.aifm} width={6} strokeWidth={1.5} />
            </Line>
          </ComposedChart>
        </ResponsiveContainer>
      )}
    </div>
  );
}
