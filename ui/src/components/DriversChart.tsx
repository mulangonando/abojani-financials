import {
  Bar,
  BarChart,
  Cell,
  LabelList,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { Driver, Factor } from "../types";
import type { Palette } from "../theme";
import { fmtNum, methodName } from "../format";
import { Empty } from "./ui";

// Methods that produce per-feature attribution (signed coefficients or gain
// importances). Everything else is a sequence/benchmark model or, like TabPFN,
// learns in context with no fitted weights to rank.
const ATTRIBUTION_METHODS = ["ridge", "lightgbm", "ols", "elasticnet"];

export function DriversChart({
  drivers,
  method,
  selectedMethod,
  factors,
  palette,
}: {
  drivers: Driver[];
  method: string;
  selectedMethod: string;
  factors: Factor[];
  palette: Palette;
}) {
  if (!drivers.length) {
    // TabPFN has no coefficients to rank — it learns in context. Show what it
    // conditions on instead of an "no drivers" dead end.
    if (selectedMethod === "tabpfn") {
      return <TabPFNContext factors={factors} palette={palette} />;
    }
    // A regression model with no drivers means it couldn't be fit for this
    // (ticker, target) — most often the latest reported half-year is missing a
    // value for the selected target — so it fell back to the benchmark.
    if (ATTRIBUTION_METHODS.includes(selectedMethod)) {
      return (
        <Empty
          note={`No ${methodName(selectedMethod)} drivers to show: the model couldn't be fit for this company and target — usually because the latest reported half-year has no value for the selected target — so the forecast fell back to the ${methodName(
            method,
          )} benchmark. Switching the target (top-right) often resolves it.`}
        />
      );
    }
    // Drift, Shared-regime, VARX, Repeat-last: no feature regression by design.
    return (
      <Empty
        note={`${methodName(
          selectedMethod,
        )} has no per-feature attribution, it is a sequence/benchmark model, not a feature regression. Pick Ridge, LightGBM, OLS or ElasticNet to see drivers.`}
      />
    );
  }

  const signed = drivers.some((d) => d.value < 0);
  // Largest magnitude on top.
  const data = [...drivers].sort((a, b) => Math.abs(b.value) - Math.abs(a.value));
  const color = (v: number) =>
    signed ? (v >= 0 ? palette.series1 : palette.negative) : palette.series1;

  return (
    <ResponsiveContainer width="100%" height={Math.max(160, data.length * 44)}>
      <BarChart data={data} layout="vertical" margin={{ top: 4, right: 56, bottom: 4, left: 8 }}>
        <XAxis type="number" hide />
        <YAxis
          type="category"
          dataKey="label"
          width={150}
          tick={{ fill: palette.textSecondary, fontSize: 12 }}
          stroke={palette.axis}
        />
        <Tooltip
          cursor={{ fill: "transparent" }}
          contentStyle={{ background: palette.surface, border: `1px solid ${palette.grid}`, borderRadius: 8, color: palette.text }}
          formatter={(v: number) => [fmtNum(v, 3), signed ? "Coefficient" : "Importance"]}
        />
        <Bar dataKey="value" radius={[0, 4, 4, 0]} barSize={16} isAnimationActive={false}>
          {data.map((d, i) => (
            <Cell key={i} fill={color(d.value)} />
          ))}
          <LabelList
            dataKey="value"
            position="right"
            formatter={(v: number) => fmtNum(v, 2)}
            style={{ fill: palette.textSecondary, fontSize: 11 }}
          />
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

function TabPFNContext({ factors, palette }: { factors: Factor[]; palette: Palette }) {
  const shown = factors.filter((f) => f.value != null);
  const MAX = 4;
  const visible = shown.slice(0, MAX);
  const more = shown.length - visible.length;
  return (
    <div>
      <p className="empty-note" style={{ textAlign: "left", marginBottom: 12 }}>
        This AI Tabular Foundation Model infers relationships from past data, so
        it has no per-feature weights to rank. A few of the indicators it
        considers:
      </p>
      {visible.length === 0 ? (
        <Empty note="No context features are available for this period." />
      ) : (
        <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
          {visible.map((f) => (
            <span
              key={f.key}
              style={{
                display: "inline-flex",
                alignItems: "baseline",
                gap: 6,
                padding: "4px 10px",
                borderRadius: 999,
                border: `1px solid ${palette.grid}`,
                background: palette.surface,
                fontSize: 12,
              }}
            >
              <span style={{ color: palette.textSecondary }}>{f.label}</span>
              <span style={{ color: palette.text, fontWeight: 600 }}>
                {fmtNum(f.value, 2)}
                {f.unit ? ` ${f.unit}` : ""}
              </span>
            </span>
          ))}
          {more > 0 && (
            <span style={{ color: palette.textSecondary, fontSize: 12 }}>
              +{more} more feature{more === 1 ? "" : "s"}
            </span>
          )}
        </div>
      )}
    </div>
  );
}
