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

// Show only a couple of indicators per group; the full input set is deep
// modeling detail we don't surface on the dashboard (contact note below).
const MAX_PER_GROUP = 2;

function Group({ title, factors }: { title: string; factors: Factor[] }) {
  const shown = factors.filter((f) => f.value != null);
  const visible = shown.slice(0, MAX_PER_GROUP);
  return (
    <div>
      <h2 style={{ fontSize: 13 }}>{title}</h2>
      {visible.length ? (
        <div className="stat-row" style={{ marginTop: 8 }}>
          {visible.map((f) => (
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
  const macroShown = macro.filter((f) => f.value != null);
  const microShown = micro.filter((f) => f.value != null);
  const more =
    Math.max(0, macroShown.length - MAX_PER_GROUP) +
    Math.max(0, microShown.length - MAX_PER_GROUP);
  return (
    <div className="grid" style={{ gap: 18 }}>
      <Group title="Macro environment (Kenya + global)" factors={macro} />
      <Group title="Company-specific (micro)" factors={micro} />
      {more > 0 && (
        <p className="empty-note" style={{ marginTop: 4 }}>
          +{more} more feature{more === 1 ? "" : "s"} go into the model. For the full
          input set and modeling detail, please contact us.
        </p>
      )}
    </div>
  );
}
