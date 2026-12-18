import type { CompareResponse, Forecast } from "../types";
import { isError } from "../types";
import { fmtKES, methodName } from "../format";

// Ordered by performance (avg direction accuracy + MAE across all tickers):
// TabPFN strongest, then LightGBM (lowest error after it), rest by direction
// accuracy. repeat_last is omitted from the dashboard comparison (still
// precomputed in the serving cache, so it can be re-surfaced as text later).
const ORDER = ["tabpfn", "lightgbm", "elasticnet", "ridge", "ols", "srmr", "drift", "varx"];

export function ModelComparisonTable({
  compare,
  current,
  selected,
  onSelect,
}: {
  compare: CompareResponse;
  current: number | null;
  selected: string;
  onSelect: (method: string) => void;
}) {
  const keys = ORDER.filter((k) => k in compare.methods);

  return (
    <table className="cmp">
      <thead>
        <tr>
          <th>Model</th>
          <th>Forecast</th>
          <th>Range</th>
          <th>Direction</th>
          <th>Drivers</th>
        </tr>
      </thead>
      <tbody>
        {keys.map((k) => {
          const v = compare.methods[k];
          if (isError(v)) {
            return (
              <tr key={k}>
                <td>{methodName(k)}</td>
                <td className="muted" colSpan={4}>unavailable</td>
              </tr>
            );
          }
          const f = v as Forecast;
          const pt = f.point_estimate;
          const dir = pt != null && current != null ? (pt >= current ? "▲" : "▼") : "";
          const dirColor = pt != null && current != null ? (pt >= current ? "var(--good)" : "var(--bad)") : undefined;
          return (
            <tr key={k} className={k === selected ? "best" : undefined}>
              <td>
                <button className="link" onClick={() => onSelect(k)} title="Show this method's backtest">
                  {methodName(k)}
                </button>
              </td>
              <td>{fmtKES(pt)}</td>
              <td className="muted">
                {f.expected_range ? `${fmtKES(f.expected_range[0], true)}–${fmtKES(f.expected_range[1], true)}` : "—"}
              </td>
              <td style={{ color: dirColor }}>{dir}</td>
              <td className="muted">{f.drivers.length || "—"}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
