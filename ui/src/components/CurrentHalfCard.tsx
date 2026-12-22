import { api } from "../api";
import { useAsync } from "../hooks";
import { fmtNum, fmtPct } from "../format";
import { Card, Empty, ErrorState, Loading } from "./ui";

export function CurrentHalfCard() {
  const { data, error, loading } = useAsync(() => api.currentHalf(), []);
  const asOf = data?.latest_cbr?.decision_date ?? null;

  return (
    <Card
      title="Macro backdrop"
      caption={asOf ? `Latest FX and policy on record (as of ${asOf})` : "Latest FX and policy on record"}
    >
      {loading && <Loading what="context" />}
      {error && <ErrorState error={error} />}
      {data && (
        <div className="grid" style={{ gap: 14 }}>
          <div>
            <div className="sector-tag">USD / KES (latest)</div>
            {data.fx_usdkes ? (
              <div style={{ display: "flex", alignItems: "baseline", gap: 10 }}>
                <span style={{ fontSize: 22, fontWeight: 600 }}>{fmtNum(data.fx_usdkes.level, 2)}</span>
                <span className={`badge ${data.fx_usdkes.trend}`}>
                  {data.fx_usdkes.trend === "up" ? "▲ strengthening USD" : "▼ softening USD"}
                </span>
                <span className="caption" style={{ margin: 0 }}>30-day vol {fmtPct(data.fx_usdkes.vol_30d, 1)}</span>
              </div>
            ) : (
              <Empty note="No FX data." />
            )}
          </div>

          <div>
            <div className="sector-tag">Central Bank Rate (CBR), latest</div>
            {data.latest_cbr ? (
              <div style={{ display: "flex", alignItems: "baseline", gap: 10 }}>
                <span style={{ fontSize: 22, fontWeight: 600 }}>
                  {data.latest_cbr.value != null ? `${fmtNum(data.latest_cbr.value, 2)}%` : "—"}
                </span>
                {data.latest_cbr.delta != null && (
                  <span className={`badge ${data.latest_cbr.delta >= 0 ? "up" : "down"}`}>
                    {data.latest_cbr.delta >= 0 ? "▲" : "▼"} {fmtNum(Math.abs(data.latest_cbr.delta), 2)} pp
                  </span>
                )}
                <span className="caption" style={{ margin: 0 }}>set {data.latest_cbr.decision_date}</span>
              </div>
            ) : (
              <Empty note="No policy decisions on record." />
            )}
          </div>

          {data.recent_cbr_decisions.length > 1 && (
            <div>
              <div className="sector-tag">Recent CBR decisions (newest first)</div>
              <ul className="evt-list">
                <li style={{ opacity: 0.6, fontSize: 11, textTransform: "uppercase", letterSpacing: 0.3 }}>
                  <span>Rate (change)</span>
                  <span className="date">Effective date</span>
                </li>
                {data.recent_cbr_decisions.map((d, i) => (
                  <li key={i}>
                    <span>{d.value != null ? `${fmtNum(d.value, 2)}%` : "—"}
                      {d.delta != null && (
                        <span className="caption" style={{ margin: "0 0 0 6px" }}>
                          ({d.delta >= 0 ? "+" : ""}{fmtNum(d.delta, 2)} pp)
                        </span>
                      )}
                    </span>
                    <span className="date">{d.decision_date}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </Card>
  );
}
