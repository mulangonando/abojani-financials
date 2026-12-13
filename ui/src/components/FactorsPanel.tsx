import type { Factor } from "../types";
import { fmtNum } from "../format";
import { StatTile } from "./ui";

function tileValue(f: Factor): string {
  if (f.value == null) return "—";
  if (f.unit === "ratio") return (f.value * 100).toFixed(2) + "%";
  if (f.unit === "KES m") return fmtNum(f.value, 0);
  return fmtNum(f.value, 2);
}

function unitSuffix(f: Factor): string | undefined {
  if (f.value == null) return undefined;
  return { "%": "%", KES: "KES", "USD/bbl": "$/bbl", pp: "pp", index: "", count: "", ratio: "", "KES m": "m" }[f.unit];
}

function Group({ title, factors }: { title: string; factors: Factor[] }) {
  const shown = factors.filter((f) => f.value != null);
  return (
    <div>
      <h2 style={{ fontSize: 13 }}>{title}</h2>
      {shown.length ? (
        <div className="stat-row" style={{ marginTop: 8 }}>
          {shown.map((f) => (
            <StatTile key={f.key} label={f.label} value={tileValue(f)} unit={unitSuffix(f)} />
          ))}
        </div>
      ) : (
        <p className="empty-note">No values loaded for this period.</p>
      )}
    </div>
  );
}

export function FactorsPanel({ macro, micro }: { macro: Factor[]; micro: Factor[] }) {
  return (
    <div className="grid" style={{ gap: 18 }}>
      <Group title="Macro environment (Kenya + global)" factors={macro} />
      <Group title="Company-specific (micro)" factors={micro} />
    </div>
  );
}
