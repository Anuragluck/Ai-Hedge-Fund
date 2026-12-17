"""Forecast one calendar month of volatility from data available at the preceding close."""
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.neural_network import MLPRegressor
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from agents.market import STOCKS, UNIVERSE

TRAIN = STOCKS + UNIVERSE
FEATURES = ["log5", "log21", "log63", "log252", "return21", "drawdown"]
MODELS = ["Trailing21", "Trailing63", "RidgeVol", "NeuralVol"]
SEEDS = (7, 29, 101)


def feature_panel(prices):
    returns = prices.pct_change(fill_method=None)
    dates = prices.index
    shifts = np.flatnonzero(dates[:-1].month != dates[1:].month)
    signals = dates[shifts]
    variables = {}
    for n in (5, 21, 63, 252):
        vol = returns.rolling(n).std() * np.sqrt(252)
        variables[f"log{n}"] = np.log(vol.loc[signals].clip(lower=.001))
    variables["return21"] = prices.pct_change(21, fill_method=None).loc[signals]
    variables["drawdown"] = (prices / prices.rolling(252).max() - 1).loc[signals]
    panel = pd.concat({key: frame.stack() for key, frame in variables.items()}, axis=1)
    panel.index.names = ["signal", "symbol"]
    panel = panel.dropna().reset_index()
    panel["entry"] = panel.signal.map(dict(zip(signals, dates[shifts + 1])))
    # Require the next month boundary before declaring an outcome complete.
    panel["outcome_at"] = panel.signal.map(dict(zip(signals[:-1], signals[1:])))
    observed = returns.groupby(dates.to_period("M")).std() * np.sqrt(252)
    observed.index.name, observed.columns.name = "month", "symbol"
    panel["month"] = panel.entry.dt.to_period("M")
    panel = panel.join(observed.stack().rename("actual"), on=["month", "symbol"])
    panel.loc[panel.outcome_at.isna(), "actual"] = np.nan
    return panel


def estimate(train, test):
    scale = StandardScaler().fit(train[FEATURES])
    x, query = scale.transform(train[FEATURES]), scale.transform(test[FEATURES])
    y = np.log(train.actual.clip(lower=.001).to_numpy())
    ridge = Ridge(alpha=10).fit(x, y)
    predictions = []
    for seed in SEEDS:
        model = MLPRegressor(hidden_layer_sizes=(16, 8), activation="tanh", alpha=1.0,
                             solver="adam", learning_rate_init=.005, batch_size=min(128, len(train)),
                             max_iter=300, random_state=seed, tol=.0001, n_iter_no_change=15)
        model.fit(x, y - y.mean())
        predictions.append(model.predict(query) + y.mean())
    return np.exp(ridge.predict(query)), np.exp(np.mean(predictions, axis=0))


def predict(panel, start=2014):
    rows = []
    for year, current in panel.groupby(panel.entry.dt.year):
        if year < start:
            continue
        # Fit once per year, using only labels available by that year's first signal.
        past = panel[panel.symbol.isin(TRAIN) & (panel.outcome_at <= current.signal.min())].dropna()
        if past.month.nunique() < 36:
            raise ValueError("At least 36 completed training months are required")
        current = current.copy()
        current["fit_through"] = past.outcome_at.max()
        current["training_rows"] = len(past)
        current["Trailing21"] = np.exp(current.log21)
        current["Trailing63"] = np.exp(current.log63)
        with threadpool_limits(limits=1):
            current["RidgeVol"], current["NeuralVol"] = estimate(past, current)
        rows.append(current)
    if not rows:
        raise ValueError("No eligible months")
    data = pd.concat(rows, ignore_index=True)
    if not np.isfinite(data[MODELS]).all().all() or (data[MODELS] <= 0).any().any():
        raise ValueError("Invalid volatility estimates")
    return data


def risk_plans(prices, forecasts, names, target=.15):
    plans = {m: {} for m in MODELS + ["Full", "Static80"]}
    returns = prices[names].pct_change(fill_method=None)
    for entry, cross_section in forecasts.groupby("entry"):
        section = cross_section.set_index("symbol").loc[names]
        signal = section.signal.iloc[0]
        if signal >= entry or section.signal.nunique() != 1:
            raise ValueError("Expected one strictly prior signal")
        corr = returns.loc[:signal].tail(63).corr().to_numpy()
        if not np.isfinite(corr).all():
            raise ValueError("Invalid correlations")
        for model in MODELS:
            vector = section[model].to_numpy() / len(names)
            portfolio_risk = np.sqrt(max(0., vector @ corr @ vector))
            exposure = min(1., target / max(portfolio_risk, 1e-9))
            plans[model][entry] = dict.fromkeys(names, exposure / len(names))
        plans["Full"][entry] = dict.fromkeys(names, 1 / len(names))
        plans["Static80"][entry] = dict.fromkeys(names, .80 / len(names))
    return plans


def score(forecasts, names):
    data = forecasts[forecasts.symbol.isin(names) & forecasts.actual.notna()]
    errors = data[MODELS].sub(data.actual, axis=0) * 100
    losses = errors.abs().groupby(data.month).mean()
    if len(losses) < 6 or not (data.groupby("month").size() == len(names)).all():
        raise ValueError("Expected a balanced panel of complete forecast months")
    n = len(losses)
    rng = np.random.default_rng(42)
    starts = rng.integers(n, size=(5000, (n + 5) // 6))
    idx = ((starts[:, :, None] + np.arange(6)) % n).reshape(5000, -1)[:, :n]
    rows = []
    for model in MODELS:
        gap = losses[model] - losses.Trailing21
        lo, hi = np.quantile(gap.to_numpy()[idx].mean(axis=1), [.025, .975])
        rows.append(dict(model=model, months=n, observations=len(data), mae_pp=losses[model].mean(),
                         rmse_pp=np.sqrt((errors[model] ** 2).mean()), bias_pp=errors[model].mean(),
                         gap_pp=gap.mean(), low=lo, high=hi))
    return pd.DataFrame(rows).set_index("model")
