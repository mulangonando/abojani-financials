from __future__ import annotations

"""Faithful port of the user's `stock_predictor` multivariate models, run on
Safaricom from our DB.

The original (``stock_predictor/abojani_financial/src/models.py`` by Mulang'
Onando) jointly models three semi-annual targets (M-Pesa revenue, total revenue,
profit) from daily USD/KES, on the April–March fiscal calendar, with SUR, VARX(1)
and a Shared-Regime Markov Regression. We reproduce it here reading SCOM from
``financials_half_year`` + daily ``USDKES`` from ``fx_rates_daily``.

Differences from the original, by data availability:
* Targets: **TotalRev = revenue**, **SharesRev = net_profit**. The M-Pesa segment
  revenue is not in our DB, so the joint system runs on these 2 targets, not 3.
* Our FX history starts 2016, so FX-feature-complete periods are fewer than the
  original's 2008 CSV; VARX/SRMR may be unstable on the short sample (reported
  honestly, each model isolated).
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from abojani_insight.services.structural_baselines import SharedRegimeMarkovRegression

TARGETS = ("TotalRev", "SharesRev")  # ← revenue, net_profit
FX_FEATURES = (
    "Mean_E_Past_6M",
    "StdDev_E_Past_6M",
    "End_E_Minus_Start",
    "Max_E_Minus_Start",
    "End_E_Minus_Max",
)
# The full FX feature block is rank-deficient on our short FX window (USD/KES
# from 2016 → ~8 complete SCOM periods vs the original's 2008 CSV), so the
# regressions use a compact, well-conditioned subset (level + net change).
SUR_FX = ("Mean_E_Past_6M", "End_E_Minus_Start")
SRMR_FX = ("Mean_E_Past_6M", "End_E_Minus_Start")


@dataclass
class SafaricomData:
    df: pd.DataFrame            # index=period_end; TotalRev, SharesRev, FX feats, Rev_L1
    next_exog: pd.Series       # FX features for the forecast step (persistence)
    next_label: str


def load_safaricom_data(conn=None) -> SafaricomData:
    if conn is None:
        from abojani_insight.db import get_conn

        with get_conn() as c:
            return _load(c)
    return _load(conn)


def _load(conn) -> SafaricomData:
    fin = pd.DataFrame(
        conn.execute(
            "SELECT period_end, revenue, net_profit FROM financials_half_year "
            "WHERE ticker='SCOM' ORDER BY period_end"
        ).fetchall(),
        columns=["period_end", "TotalRev", "SharesRev"],
    )
    fin["period_end"] = pd.to_datetime(fin["period_end"])
    fin = fin.dropna(subset=["TotalRev", "SharesRev"]).set_index("period_end")

    fx = pd.DataFrame(
        conn.execute(
            "SELECT date, rate FROM fx_rates_daily WHERE pair='USDKES' ORDER BY date"
        ).fetchall(),
        columns=["date", "Exchange_Rate"],
    )
    fx["date"] = pd.to_datetime(fx["date"])
    fx = fx.set_index("date").sort_index()

    feats = extract_fx_features(fx, fin.index)
    df = fin.join(feats, how="left")
    df["Rev_L1"] = df["TotalRev"].shift(1)

    # FX for the forecast step: reuse the latest complete 6-month window.
    next_exog = feats.iloc[-1] if not feats.empty else pd.Series(dtype=float)
    next_label = f"{df.index[-1].year + 1} H1 (forecast)"
    return SafaricomData(df=df, next_exog=next_exog, next_label=next_label)


def extract_fx_features(fx: pd.DataFrame, end_dates) -> pd.DataFrame:
    """6-month-lookback FX aggregates per period end (port of the original)."""
    rows = []
    for end in end_dates:
        start = end - pd.DateOffset(months=6) + pd.Timedelta(days=1)
        window = fx.loc[start:end, "Exchange_Rate"].dropna()
        f = {"period_end": end}
        if len(window) >= 2:
            e_start, e_end = window.iloc[0], window.iloc[-1]
            e_max = window.max()
            f["Mean_E_Past_6M"] = window.mean()
            f["StdDev_E_Past_6M"] = window.std()
            f["End_E_Minus_Start"] = e_end - e_start
            f["Max_E_Minus_Start"] = e_max - e_start
            f["End_E_Minus_Max"] = e_end - e_max
            f["Days_End_Minus_Max"] = (end - window.idxmax()).days
        rows.append(f)
    return pd.DataFrame(rows).set_index("period_end")


def _design(df: pd.DataFrame, cols: list[str]) -> np.ndarray:
    x = df[cols].astype(float)
    x = x.fillna(x.median()).fillna(0.0)
    return np.hstack([np.ones((len(x), 1)), x.to_numpy()])


def fit_sur(df: pd.DataFrame) -> dict:
    """Recursive OLS system: revenue ← FX + Rev_L1; profit ← FX + revenue."""
    import statsmodels.api as sm

    train = df.dropna(subset=list(SUR_FX) + ["Rev_L1"])
    rev_exog = sm.add_constant(train[list(SUR_FX) + ["Rev_L1"]], has_constant="add")
    rev_res = sm.OLS(train["TotalRev"], rev_exog).fit()
    prof_exog = sm.add_constant(train[list(SUR_FX) + ["TotalRev"]], has_constant="add")
    prof_res = sm.OLS(train["SharesRev"], prof_exog).fit()
    return {"revenue": rev_res, "profit": prof_res, "train": train}


def predict_sur(fit: dict, next_exog: pd.Series, last_rev: float) -> dict:
    import statsmodels.api as sm

    base = next_exog.reindex(SUR_FX).astype(float)
    rev_x = pd.DataFrame([{**base.to_dict(), "Rev_L1": last_rev}])
    rev_x = sm.add_constant(rev_x, has_constant="add")[["const", *SUR_FX, "Rev_L1"]]
    rev_pred = float(fit["revenue"].predict(rev_x).iloc[0])
    prof_x = pd.DataFrame([{**base.to_dict(), "TotalRev": rev_pred}])
    prof_x = sm.add_constant(prof_x, has_constant="add")[["const", *SUR_FX, "TotalRev"]]
    prof_pred = float(fit["profit"].predict(prof_x).iloc[0])
    return {"TotalRev": rev_pred, "SharesRev": prof_pred}


def fit_predict_varx(df: pd.DataFrame, next_exog: pd.Series) -> dict:
    """VARMAX(1) on [revenue, net_profit] with FX exog."""
    from statsmodels.tsa.statespace.varmax import VARMAX

    cols = ["Mean_E_Past_6M", "End_E_Minus_Start"]
    train = df.dropna(subset=list(TARGETS) + cols)
    if len(train) < 6:
        raise ValueError(f"only {len(train)} FX-complete periods — too few for VARX")
    endog = train[list(TARGETS)].astype(float)
    exog = train[cols].astype(float)
    res = VARMAX(endog, exog=exog, order=(1, 0),
                 enforce_stationarity=True, enforce_invertibility=True).fit(disp=False, maxiter=500)
    nxt = next_exog.reindex(cols).astype(float).to_numpy().reshape(1, -1)
    fc = np.asarray(res.forecast(steps=1, exog=nxt)).ravel()
    out = {"TotalRev": float(fc[0]), "SharesRev": float(fc[1])}
    _check_plausible(out, train)
    return out


def _check_plausible(out: dict, train: pd.DataFrame) -> None:
    """Guard against a degenerate short-sample fit producing nonsense."""
    for t in TARGETS:
        hi = float(train[t].abs().max()) * 5.0
        if not np.isfinite(out[t]) or out[t] < 0 or out[t] > hi:
            raise ValueError("forecast implausible on short sample (unstable fit)")


def fit_predict_srmr(df: pd.DataFrame, next_exog: pd.Series, k: int = 2) -> dict:
    """Shared-regime Markov regression (d=2) with the completed EM."""
    train = df.dropna(subset=list(TARGETS) + list(SRMR_FX))
    if len(train) < max(2 * k, 6):
        raise ValueError(f"only {len(train)} FX-complete periods — too few for SRMR")
    y = train[list(TARGETS)].to_numpy(dtype=float)
    x = _design(train, list(SRMR_FX))
    srmr = SharedRegimeMarkovRegression(K=k).fit(y, x)
    nx = np.hstack([[1.0], next_exog.reindex(SRMR_FX).fillna(train[list(SRMR_FX)].median()).to_numpy(dtype=float)])
    pred = srmr.predict(nx.reshape(1, -1)).ravel()
    out = {"TotalRev": float(pred[0]), "SharesRev": float(pred[1])}
    _check_plausible(out, train)
    return out


def forecast_all() -> dict:
    """Run all three models; return {model: {TotalRev, SharesRev} or error}."""
    data = load_safaricom_data()
    df = data.df
    last_rev = float(df["TotalRev"].iloc[-1])
    out: dict = {"label": data.next_label, "n_periods": len(df)}

    try:
        out["SUR"] = predict_sur(fit_sur(df), data.next_exog, last_rev)
    except Exception as exc:
        out["SUR"] = {"error": f"{type(exc).__name__}: {exc}"}
    try:
        out["VARX"] = fit_predict_varx(df, data.next_exog)
    except Exception as exc:
        out["VARX"] = {"error": f"{type(exc).__name__}: {exc}"}
    try:
        out["SRMR"] = fit_predict_srmr(df, data.next_exog)
    except Exception as exc:
        out["SRMR"] = {"error": f"{type(exc).__name__}: {exc}"}
    return out
