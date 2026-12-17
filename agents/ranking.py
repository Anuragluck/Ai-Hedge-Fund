"""Cross-sectional analysts for first-session, next-open monthly rebalances.

All features stop at the preceding close. Targets are within-cohort ranks of
open-to-open returns, insulating fitting from extreme price moves. Only the
first complete months available in the membership history can enter a fit.
"""
from math import ceil

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from sklearn.linear_model import LogisticRegression, Ridge
from threadpoolctl import threadpool_limits

DEFAULT_MODELS = ("ridge", "lightgbm", "xgboost")
MODELS = (*DEFAULT_MODELS, "tcn")
WEEKS = tuple(f"week_{i}" for i in reversed(range(16)))
FEATURES = ("week", "month", "quarter", "half", "year_ex_month", "strength",
            "distance_high", "breakout_volume", "trend", "risk", "downside")
MIN_MONTHS = 24


def _rank(values):
    """Center average-tie ranks on zero, with the strongest name at +1."""
    return (2 * values.rank() - len(values) - 1) / (len(values) - 1)


def analysts(history, volume=None):
    """Rank a single eligible cross-section with 253 consecutive prior closes."""
    prices = history.tail(253)
    if len(prices) < 253 or prices.shape[1] < 2 or not prices.columns.is_unique:
        raise ValueError("Need 253 sessions and at least two distinct constituents")
    if not np.isfinite(prices.to_numpy()).all() or (prices <= 0).any().any():
        raise ValueError("Invalid historical closes")
    last = prices.iloc[-1]
    returns = prices.pct_change(fill_method=None).iloc[-63:]
    risk = returns.std().clip(lower=.001)
    # Relative strength is the 63-session information ratio against peers.
    active = returns.sub(returns.mean(axis=1), axis=0)
    strength = active.mean() / active.std().clip(lower=.001)
    high = last / prices.iloc[-64:-1].max() - 1
    confirmation = pd.Series(0., index=last.index)
    if volume is not None:
        v = volume.reindex(index=prices.index[-21:], columns=last.index)
        v = v.where(np.isfinite(v) & (v > 0))
        ratio = v.iloc[-1] / v.iloc[:-1].median()
        # Missing or incomplete volume stays neutral. Only breakouts get a bonus.
        confirmation = np.log(ratio.where(v.count() == 21)).clip(0, 2).fillna(0) * (high > 0)
    raw = pd.DataFrame({
        "week": last / prices.iloc[-6] - 1,
        "month": last / prices.iloc[-22] - 1,
        "quarter": last / prices.iloc[-64] - 1,
        "half": last / prices.iloc[-127] - 1,
        "year_ex_month": prices.iloc[-22] / prices.iloc[-253] - 1,
        "strength": strength, "distance_high": high, "breakout_volume": confirmation,
        "trend": last / prices.tail(200).mean() - 1, "risk": risk,
        "downside": returns.clip(upper=0).pow(2).mean().pow(.5),
    })
    panel = _rank(raw)
    panel["momentum"] = _rank(panel[["quarter", "half", "year_ex_month"]].mean(axis=1))
    panel["relative_strength"] = panel.strength
    panel["breakout"] = _rank(panel.distance_high + .25 * confirmation)
    panel["contrarian"] = -panel.week
    panel["technical"] = _rank(.4 * panel.momentum + .25 * panel.relative_strength
                               + .2 * panel.breakout + .15 * panel.contrarian)
    # Include tied names at the cutoff rather than breaking ties by ticker order.
    panel["meta_candidate"] = panel.technical.rank(ascending=False, method="min") <= ceil(len(panel) / 3)
    return panel


class TemporalRanker:
    """Experimental 64-parameter causal temporal convolution, evaluated at the last step.

    Eight shared width-four filters with tanh activation feed a width-four
    linear convolution at dilation four. For the final output only, the
    first layer is needed at t-12, t-8, t-4 and t. These receptive fields
    partition 16 trailing weeks, so a reshape suffices without padding.
    """

    @staticmethod
    def _forward(weights, weeks):
        filters = weights[:32].reshape(4, 8)
        hidden = np.tanh(weeks.reshape(-1, 4) @ filters).reshape(-1, 32)
        return hidden @ weights[32:], hidden

    @classmethod
    def _loss(cls, weights, weeks, target):
        prediction, hidden = cls._forward(weights, weeks)
        error = prediction - target
        delta = error[:, None] * weights[None, 32:] * (1 - hidden ** 2)
        filters_grad = weeks.reshape(-1, 4).T @ delta.reshape(-1, 8)
        grad = np.concatenate((filters_grad.ravel(), hidden.T @ error)) / len(error)
        decay = .001
        loss = .5 * (np.mean(error ** 2) + decay * (weights @ weights))
        return loss, grad + decay * weights

    def fit(self, x, y):
        initial = np.random.default_rng(42).normal(0, .15, size=64)
        result = minimize(self._loss, initial, args=(np.asarray(x), np.asarray(y)),
                          jac=True, method="L-BFGS-B", options={"maxiter": 32})
        # A fixed iteration budget is deliberate. Reject numerical failures.
        if result.status not in (0, 1) or not np.isfinite(result.fun):
            raise RuntimeError(f"Temporal fit failed: {result.message}")
        self.weights = result.x
        return self

    def predict(self, x):
        return self._forward(self.weights, np.asarray(x))[0]


def _regressor(name):
    if name == "ridge":
        return Ridge(alpha=10.)
    if name == "tcn":
        return TemporalRanker()
    # Fixed capacity and seeds across all windows. Both tree libraries run on CPU.
    common = dict(n_estimators=64, learning_rate=.035, max_depth=3,
                  reg_lambda=10., random_state=42, n_jobs=1, verbosity=0)
    if name == "lightgbm":
        from lightgbm import LGBMRegressor
        return LGBMRegressor(**{**common, "verbosity": -1}, num_leaves=7,
                             min_child_samples=20, deterministic=True, force_col_wise=True)
    if name == "xgboost":
        from xgboost import XGBRegressor
        return XGBRegressor(**common, min_child_weight=20, tree_method="hist")
    raise ValueError(f"Unknown ranker {name}")


def _panel(opens, closes, volume, universe, temporal):
    if (not isinstance(closes.index, pd.DatetimeIndex) or not closes.index.is_unique
            or not closes.index.is_monotonic_increasing or not closes.columns.is_unique
            or not opens.index.equals(closes.index) or not opens.columns.equals(closes.columns)):
        raise ValueError("Expected aligned unique bars on a chronological calendar")
    dates = closes.index
    boundaries = np.flatnonzero(dates[1:].month != dates[:-1].month) + 1
    membership = None if universe is None else {pd.Timestamp(k): list(v) for k, v in universe.items()}
    rows = []
    for j, i in enumerate(boundaries):
        entry = dates[i]
        if i < 253 or (membership is not None and entry not in membership):
            continue
        names = closes.columns if membership is None else pd.Index(membership[entry])
        if not names.is_unique or not names.isin(closes.columns).all():
            raise ValueError(f"Invalid constituent set for {entry.date()}")
        past = closes.iloc[i - 253:i].loc[:, names]
        # A newly listed name becomes eligible only after a full trailing year.
        past = past.dropna(axis=1)
        if past.shape[1] < 2:
            continue
        features = analysts(past, None if volume is None else volume.iloc[i - 21:i])
        if temporal:
            weekly = past.iloc[-81::5].pct_change(fill_method=None).iloc[1:].T
            weekly.columns = WEEKS
            features = features.join(_rank(weekly))
        features["signal"] = dates[i - 1]
        features["entry"] = entry
        features["outcome_at"] = pd.NaT
        features["target"] = np.nan
        features["outperform"] = np.nan
        if j + 1 < len(boundaries):
            exit_i = boundaries[j + 1]
            pair = opens.iloc[[i, exit_i]].loc[:, past.columns]
            # Keep the cohort intact. A missing delisting payoff invalidates the
            # entire label month, but cannot remove a security from predictions.
            if np.isfinite(pair.to_numpy()).all() and (pair > 0).all().all():
                realized = pair.iloc[1] / pair.iloc[0] - 1
                features["outcome_at"] = dates[exit_i]
                features["target"] = _rank(realized)
                features["outperform"] = (realized > realized.mean()).astype(float)
        rows.append(features.rename_axis("symbol").reset_index())
    if not rows:
        raise ValueError("No eligible months with two fully warmed-up symbols")
    return pd.concat(rows, ignore_index=True)


def rank_panel(opens, closes, volume=None, *, start="2014-01-01", universe=None, models=DEFAULT_MODELS):
    """Return decision-time evidence only. Inputs use sessions as rows and symbols as columns.

    Supply an entry-date -> known constituents mapping to prevent backfilling
    membership before its effective date. Absent months are skipped. Annual
    refits use only labels which matured before the prior calendar month.
    With fewer than 24 label months, each requested ranker uses the technical
    baseline and trained=False. Meta probabilities apply only to technical
    candidates and express the chance of beating their cohort before costs.
    """
    models = tuple(models)
    if set(models) - set(MODELS) or len(models) != len(set(models)):
        raise ValueError("Unknown or duplicate ranking model")
    if volume is not None and not volume.index.equals(closes.index):
        raise ValueError("Volume must share the closing calendar")
    panel = _panel(opens, closes, volume, universe, "tcn" in models)
    out = []
    for year, sample in panel.groupby(panel.entry.dt.year):
        current = sample[sample.entry >= pd.Timestamp(start)].copy()
        if current.empty:
            continue
        train = panel[panel.outcome_at < pd.Timestamp(year - 1, 12, 1)]
        months = train.entry.nunique()
        current["training_months"] = months
        current["trained"] = months >= MIN_MONTHS
        current["train_end"] = train.outcome_at.max() if months >= MIN_MONTHS else pd.NaT
        current["meta_probability"] = np.nan
        if months >= MIN_MONTHS:
            with threadpool_limits(limits=1):
                for name in models:
                    model = _regressor(name)
                    inputs = list(WEEKS if name == "tcn" else FEATURES)
                    model.fit(train[inputs], train.target)
                    current[name] = model.predict(current[inputs])
                    current[name] = current.groupby("entry")[name].transform(_rank)
                candidates = train[train.meta_candidate]
                if candidates.outperform.nunique() == 2:
                    classifier = LogisticRegression(max_iter=300)
                    classifier.fit(candidates[list(FEATURES)], candidates.outperform)
                    query = current.loc[current.meta_candidate, list(FEATURES)]
                    current.loc[query.index, "meta_probability"] = classifier.predict_proba(query)[:, 1]
        else:
            for name in models:
                current[name] = current.technical
        current["ensemble"] = current.technical
        if models and months >= MIN_MONTHS:
            current["ensemble"] = .5 * (current.technical + current[list(models)].mean(axis=1))
        out.append(current.drop(columns=["outcome_at", "target", "outperform", *WEEKS], errors="ignore"))
    if not out:
        raise ValueError("No eligible execution months after requested start")
    return pd.concat(out, ignore_index=True)
