"""Cross-sectional analysts and long-only allocation. All inputs end at the signal close."""
import numpy as np
import pandas as pd

from agents.market import UNIVERSE

FEATURES = ["month", "quarter", "half", "year_ex_month", "trend", "volatility", "drawdown"]
RIDGE = 10.0
SELECTION_SIZE = 4
WEIGHT_CAP = 0.30
GROSS_CAP = 0.98
VOL_TARGET = 0.15
MIN_MONTHS = 36


def indicators(closes):
    if len(closes) < 253:
        raise ValueError("Need 253 prior sessions")
    last = closes.iloc[-1]
    return pd.DataFrame({
        "month": last / closes.iloc[-22] - 1,
        "quarter": last / closes.iloc[-64] - 1,
        "half": last / closes.iloc[-127] - 1,
        "year_ex_month": closes.iloc[-22] / closes.iloc[-253] - 1,
        "trend": last / closes.tail(200).mean() - 1,
        "volatility": closes.tail(64).pct_change().iloc[1:].std() * np.sqrt(252),
        "drawdown": last / closes.tail(252).max() - 1,
    })


def ranks(values):
    return (values.rank(axis=0) - (len(values) + 1) / 2) * 2 / (len(values) - 1)


def risk_weights(prices, leaders):
    # Budget unused weight to cash. No leverage or redistribution above the name cap.
    if not leaders:
        return pd.Series(dtype=float)
    returns = prices[leaders].tail(64).pct_change().iloc[1:]
    volatility = returns.std() * np.sqrt(252)
    inverse = 1 / volatility.clip(lower=0.05)
    weights = (GROSS_CAP * inverse / inverse.sum()).clip(upper=WEIGHT_CAP)
    risk = (returns @ weights).std() * np.sqrt(252)
    return weights * min(1, VOL_TARGET / max(risk, 1e-9))


def allocation(price_history, factors, beta, model):
    scorecard = factors.copy()
    ranked = ranks(factors)
    scorecard["momentum"] = ranks(ranked[["quarter", "half", "year_ex_month"]].mean(axis=1))
    scorecard["ridge"] = ranks(ranked @ beta)
    if model == "Blend":
        scorecard["score"] = (scorecard.momentum + scorecard.ridge) / 2
    elif model in ("Momentum", "Ridge"):
        scorecard["score"] = scorecard[model.lower()]
    else:
        raise ValueError("Unknown model")
    eligible = scorecard[(scorecard.trend > 0) & (scorecard.half > 0)]
    leaders = eligible.nlargest(SELECTION_SIZE, "score").index.tolist()
    scorecard["weight"] = risk_weights(price_history, leaders).reindex(scorecard.index, fill_value=0)
    return scorecard.sort_values("score", ascending=False, kind="stable")


def month_ends(index):
    # A close becomes actionable only when the next session is in a new month.
    return np.flatnonzero(index[:-1].month != index[1:].month)


def walk_forward(closes, universe=UNIVERSE):
    """Expand a ridge fit with each newly observable, completed month of outcomes."""
    prices = closes[universe]
    gram = np.eye(len(FEATURES)) * RIDGE
    xy = np.zeros(len(FEATURES))
    previous = None
    months = 0
    for i in month_ends(prices.index):
        if i < 252:
            continue
        history = prices.iloc[:i + 1]
        if previous is not None:
            x, prior_close = previous
            returns = prices.iloc[i] / prior_close - 1
            y = (returns - returns.mean()).to_numpy()
            gram += x.T @ x
            xy += x.T @ y
            months += 1
        factors = indicators(history)
        previous = ranks(factors).to_numpy(), prices.iloc[i]
        if months >= MIN_MONTHS:
            beta = pd.Series(np.linalg.solve(gram, xy), index=FEATURES)
            yield i, months, beta, factors


def mandates(closes, start="2013-01-01", universe=UNIVERSE):
    plans = {key: {} for key in ("Blend", "Momentum", "Ridge", "Equal weight")}
    evidence = []
    for i, months, beta, factors in walk_forward(closes, universe):
        date = closes.index[i + 1]
        if date < pd.Timestamp(start):
            continue
        for model in ("Blend", "Momentum", "Ridge"):
            table = allocation(closes.iloc[:i + 1], factors, beta, model)
            plans[model][date] = table.weight.to_dict()
            if model == "Blend":
                evidence.append(table.assign(signal_date=closes.index[i], fill_date=date,
                                             training_months=months).rename_axis("symbol").reset_index())
        plans["Equal weight"][date] = dict.fromkeys(universe, 1 / len(universe))
    if not evidence:
        raise ValueError("Insufficient training history for this window")
    return plans, pd.concat(evidence, ignore_index=True)
