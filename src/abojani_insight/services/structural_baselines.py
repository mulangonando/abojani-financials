from __future__ import annotations

"""Structural baselines ported from the user's `stock_predictor` models,
adapted to our one-target-per-company growth panel.

* VARX(1): per-company AR(1) + FX exogenous (statsmodels SARIMAX), one-step
  forecast of the target level. Reduces the user's 3-target VARMAX to our single
  target; exog follows their persistence convention (reuse the current period's
  FX-window features as the next period's exog).
* SharedRegimeMarkovRegression: the user's shared-latent-regime regression with
  the **EM completed** (the original ships with the M-step/backward pass stubbed
  "for brevity"). Here with target dimension d=1 (growth), features X.
"""

import numpy as np
import pandas as pd

from dataclasses import dataclass

from abojani_insight.features.half_year import TARGET_PREFIX

# --- VARX(1) -----------------------------------------------------------------

VARX_EXOG = ("fx_USDKES_mean", "fx_USDKES_ret")


def varx_next_level(
    levels: list[float], exog: np.ndarray, next_exog: np.ndarray
) -> float | None:
    """One-step AR(1)+exog forecast of the next level; None if the fit fails.

    ``levels`` and ``exog`` are aligned per past period; ``next_exog`` is the FX
    exog row to condition the forecast on.
    """
    if len(levels) < 5 or exog.shape[0] != len(levels):
        return None
    try:
        from statsmodels.tsa.statespace.sarimax import SARIMAX

        model = SARIMAX(
            np.asarray(levels, dtype=float),
            exog=np.asarray(exog, dtype=float),
            order=(1, 0, 0),
            trend="c",
            enforce_stationarity=False,
            enforce_invertibility=False,
        )
        res = model.fit(disp=False, maxiter=200)
        fc = res.forecast(steps=1, exog=np.asarray(next_exog, dtype=float).reshape(1, -1))
        value = float(np.asarray(fc).ravel()[0])
        return value if np.isfinite(value) else None
    except Exception:
        return None


# --- Shared-Regime Markov Regression (EM completed) --------------------------


class SharedRegimeMarkovRegression:
    """K-regime linear regression with a shared latent Markov chain.

    Y (T×d) regressed on X (T×p) with regime-specific coefficients and
    covariance; a K-state Markov chain governs the active regime over the
    sequence. Fitted by EM (Baum-Welch): forward-backward E-step, weighted
    least-squares M-step. Prediction mixes regimes by the chain's stationary
    distribution (the user's convention).
    """

    def __init__(self, K: int = 2, max_iter: int = 100, tol: float = 1e-5,
                 random_state: int = 0, l2: float = 1e-2):
        self.K = K
        self.max_iter = max_iter
        self.tol = tol
        self.random_state = random_state
        self.l2 = l2
        self.transition_matrix_: np.ndarray | None = None
        self.reg_params_: list[np.ndarray] | None = None
        self.Sigmas_: list[np.ndarray] | None = None
        self.pi0_: np.ndarray | None = None
        self.loglik_history_: list[float] = []

    def _initialize(self, Y: np.ndarray, X: np.ndarray) -> None:
        from sklearn.cluster import KMeans

        T, d = Y.shape
        K = self.K
        labels = KMeans(n_clusters=K, random_state=self.random_state, n_init=10).fit(Y).labels_
        P = np.full((K, K), 0.1 / max(K - 1, 1))
        np.fill_diagonal(P, 0.9)
        reg, Sig = [], []
        for k in range(K):
            idx = np.where(labels == k)[0]
            if len(idx) < X.shape[1]:
                idx = np.arange(T)
            betas = np.linalg.lstsq(X[idx], Y[idx], rcond=None)[0]
            resid = Y[idx] - X[idx] @ betas
            cov = np.cov(resid.T) if resid.shape[0] > 1 else np.eye(d) * 1e-6
            reg.append(betas)
            Sig.append(np.atleast_2d(cov) + np.eye(d) * 1e-6)
        self.transition_matrix_ = P
        self.reg_params_ = reg
        self.Sigmas_ = Sig
        self.pi0_ = np.full(K, 1.0 / K)

    def _emission_logpdf(self, Y: np.ndarray, X: np.ndarray) -> np.ndarray:
        from scipy.stats import multivariate_normal

        T, d = Y.shape
        logpdf = np.zeros((T, self.K))
        for k in range(self.K):
            mu = X @ self.reg_params_[k]
            mvn = multivariate_normal(mean=np.zeros(d), cov=self.Sigmas_[k], allow_singular=True)
            logpdf[:, k] = mvn.logpdf(Y - mu)
        return logpdf

    def _forward_backward(self, logpdf: np.ndarray):
        T, K = logpdf.shape
        logA = np.log(self.transition_matrix_ + 1e-12)
        log_alpha = np.zeros((T, K))
        log_alpha[0] = np.log(self.pi0_ + 1e-12) + logpdf[0]
        for t in range(1, T):
            tmp = log_alpha[t - 1][:, None] + logA
            log_alpha[t] = logpdf[t] + _logsumexp(tmp, axis=0)
        log_beta = np.zeros((T, K))
        for t in range(T - 2, -1, -1):
            tmp = logA + (logpdf[t + 1] + log_beta[t + 1])[None, :]
            log_beta[t] = _logsumexp(tmp, axis=1)
        loglik = float(_logsumexp(log_alpha[-1], axis=0))

        log_gamma = log_alpha + log_beta
        log_gamma -= _logsumexp(log_gamma, axis=1, keepdims=True)
        gamma = np.exp(log_gamma)

        xi = np.zeros((T - 1, K, K))
        for t in range(T - 1):
            m = (log_alpha[t][:, None] + logA
                 + (logpdf[t + 1] + log_beta[t + 1])[None, :] - loglik)
            xi[t] = np.exp(m)
            s = xi[t].sum()
            if s > 0:
                xi[t] /= s
        return gamma, xi, loglik

    def fit(self, Y: np.ndarray, X: np.ndarray) -> "SharedRegimeMarkovRegression":
        Y = np.atleast_2d(Y)
        if Y.shape[0] == 1 and Y.shape[1] != X.shape[0]:
            Y = Y.T
        T, d = Y.shape
        self._initialize(Y, X)
        prev_ll = -np.inf
        p = X.shape[1]
        # Ridge scale from the FULL design (not the per-regime weighted Gram),
        # so the penalty never vanishes when a regime's responsibility collapses
        # to ~0 — that collapse is exactly when an unregularized WLS blows up.
        ridge_scale = self.l2 * (np.trace(X.T @ X) / max(p, 1) + 1e-12)
        for _ in range(self.max_iter):
            logpdf = self._emission_logpdf(Y, X)
            gamma, xi, ll = self._forward_backward(logpdf)
            self.loglik_history_.append(ll)

            # M-step: transition matrix, initial dist, per-regime WLS + covariance.
            self.pi0_ = gamma[0] / gamma[0].sum()
            denom = gamma[:-1].sum(axis=0)[:, None]
            self.transition_matrix_ = xi.sum(axis=0) / np.where(denom > 0, denom, 1e-12)
            self.transition_matrix_ /= self.transition_matrix_.sum(axis=1, keepdims=True)
            for k in range(self.K):
                w = gamma[:, k]
                XtW = X.T * w
                gram = XtW @ X
                beta = np.linalg.solve(gram + ridge_scale * np.eye(p), XtW @ Y)
                resid = Y - X @ beta
                cov = (resid * w[:, None]).T @ resid / max(w.sum(), 1e-12)
                self.reg_params_[k] = beta
                self.Sigmas_[k] = np.atleast_2d(cov) + np.eye(d) * 1e-6

            if abs(ll - prev_ll) < self.tol:
                break
            prev_ll = ll
        return self

    def stationary_distribution(self) -> np.ndarray:
        evals, evecs = np.linalg.eig(self.transition_matrix_.T)
        vec = np.real(evecs[:, np.argmin(np.abs(evals - 1.0))])
        vec = np.abs(vec)
        return vec / vec.sum()

    def predict(self, X: np.ndarray) -> np.ndarray:
        """Stationary-mixture prediction for each row of X (T×d output)."""
        pi = self.stationary_distribution()
        preds = sum(pi[k] * (X @ self.reg_params_[k]) for k in range(self.K))
        return np.asarray(preds)


def _logsumexp(a: np.ndarray, axis: int, keepdims: bool = False) -> np.ndarray:
    m = np.max(a, axis=axis, keepdims=True)
    out = m + np.log(np.sum(np.exp(a - m), axis=axis, keepdims=True) + 1e-300)
    return out if keepdims else np.squeeze(out, axis=axis)


# --- panel wrapper: fit/predict growth on the feature matrix -----------------


@dataclass(frozen=True)
class PanelSRMR:
    cols: list[str]
    medians: pd.Series
    mean: pd.Series
    std: pd.Series
    srmr: SharedRegimeMarkovRegression
    residual_std: float
    n_train: int


def _design(rows: pd.DataFrame, cols, medians, mean, std) -> np.ndarray:
    xf = rows[cols].fillna(medians).fillna(0.0)
    # Clip standardized inputs: a near-constant training feature has a tiny std,
    # so a held-out company's value can land hundreds of std-units out and make
    # the linear prediction explode. Clipping bounds that out-of-sample
    # extrapolation without affecting in-range rows.
    xs = ((xf - mean) / std).clip(-8.0, 8.0)
    return np.hstack([np.ones((len(xs), 1)), xs.to_numpy(dtype=float)])


def fit_panel_srmr(matrix: pd.DataFrame, target: str, k: int = 2) -> PanelSRMR:
    """Fit the shared-regime model on the pooled growth matrix (sequence by date)."""
    from abojani_insight.services.models import model_features

    # Compact feature set (regime-wise OLS is ill-conditioned on all ~57 cols).
    cols = [c for c in model_features(matrix, "ols") if c in matrix.columns]
    cur = matrix[f"cur_{target}"].abs()
    growth = matrix[f"{TARGET_PREFIX}{target}_chg"] / cur
    mask = growth.notna() & (cur > 0)
    sub = matrix.loc[mask].sort_values("period_end")
    if len(sub) < max(2 * k, 6):
        raise ValueError(f"not enough rows for SRMR: {len(sub)}")

    y = (sub[f"{TARGET_PREFIX}{target}_chg"] / sub[f"cur_{target}"].abs()).to_numpy(dtype=float)
    raw = sub[cols]
    medians = raw.median()
    xf = raw.fillna(medians).fillna(0.0)
    mean = xf.mean()
    std = xf.std(ddof=0)
    std = std.where(std > 1e-6, 1.0)  # near-constant cols: don't amplify
    design = _design(sub, cols, medians, mean, std)

    srmr = SharedRegimeMarkovRegression(K=k).fit(y.reshape(-1, 1), design)
    resid = y - srmr.predict(design).ravel()
    return PanelSRMR(
        cols=list(cols),
        medians=medians,
        mean=mean,
        std=std,
        srmr=srmr,
        residual_std=float(np.std(resid, ddof=0)),
        n_train=len(sub),
    )


def predict_panel_srmr(fitted: PanelSRMR, rows: pd.DataFrame) -> np.ndarray:
    design = _design(rows, fitted.cols, fitted.medians, fitted.mean, fitted.std)
    return fitted.srmr.predict(design).ravel()

