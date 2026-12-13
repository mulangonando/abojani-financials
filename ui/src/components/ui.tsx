import type { ReactNode } from "react";

export function Card({ title, caption, children }: {
  title?: string; caption?: string; children: ReactNode;
}) {
  return (
    <div className="card">
      {title && <h2>{title}</h2>}
      {caption && <p className="caption">{caption}</p>}
      {children}
    </div>
  );
}

export function StatTile({ label, value, unit }: {
  label: string; value: string; unit?: string;
}) {
  return (
    <div className="stat-tile">
      <div className="label">{label}</div>
      <div className="value">
        {value}
        {unit && <span className="unit">{unit}</span>}
      </div>
    </div>
  );
}

export function Loading({ what }: { what: string }) {
  return <div className="state">Loading {what}…</div>;
}

export function ErrorState({ error }: { error: Error }) {
  return <div className="state error">Couldn’t load: {error.message}</div>;
}

export function Empty({ note }: { note: string }) {
  return <p className="empty-note">{note}</p>;
}
