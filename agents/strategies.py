"""Local, long-only strategies. Plugins receive only bars through the decision close."""
import math
import numpy as np
import pandas as pd

STRATEGIES = {}


def register(name):
    def install(fn):
        if name in STRATEGIES:
            raise ValueError(f"Duplicate strategy {name}")
        STRATEGIES[name] = fn
        return fn
    return install


@register("equal")
def equal(history):
    return pd.Series(1 / len(history.columns), index=history.columns)


@register("trend")
def trend(history):
    return equal(history) * (history.iloc[-1] > history.tail(200).mean())


@register("momentum")
def momentum(history):
    change = history.iloc[-22] / history.iloc[-253] - 1
    top = change[change > 0].nlargest(4)
    return pd.Series(.25, index=top.index).reindex(history.columns, fill_value=0.)


@register("inverse_vol")
def inverse_vol(history):
    risk = history.tail(64).pct_change().std().clip(lower=.001)
    return (1 / risk) / (1 / risk).sum()


@register("risk21")
def risk21(history):
    returns = history.tail(64).pct_change().iloc[1:]
    v = (returns.tail(21).std() * np.sqrt(252) / len(history.columns)).to_numpy()
    corr = returns.corr().fillna(0).to_numpy()
    return equal(history) * min(1., .15 / math.sqrt(max(1e-12, v @ corr @ v)))


def validate(spec):
    mix = spec["mix"]
    if (not mix or set(mix) - STRATEGIES.keys() or not all(0 < w <= 1 for w in mix.values())
            or not math.isclose(sum(mix.values()), 1, rel_tol=0, abs_tol=1e-10)):
        raise ValueError("Strategy fractions must be positive and sum to one")
    if not 0 < spec["position"] <= spec["gross"] <= 1:
        raise ValueError("Invalid per-name or gross cap")
    if not math.isfinite(spec["capital"]) or spec["capital"] <= 0:
        raise ValueError("Invalid starting capital")


def target(history, spec):
    validate(spec)
    if len(history) < 253 or not history.columns.is_unique:
        raise ValueError("Require 253 completed sessions and distinct symbols")
    combined = pd.Series(0., index=history.columns)
    sleeves = {}
    for name, fraction in sorted(spec["mix"].items()):
        weights = STRATEGIES[name](history.copy())
        if (not weights.index.equals(history.columns) or not np.isfinite(weights).all()
                or weights.min() < 0 or weights.sum() > 1 + 1e-10):
            raise ValueError(f"Invalid {name} weights")
        sleeves[name] = weights.to_dict()
        combined += weights * fraction
    combined = combined.clip(upper=spec["position"])
    if combined.sum() > spec["gross"]:
        combined *= spec["gross"] / combined.sum()
    return combined.to_dict(), sleeves


def session_order(closes, index, spec, initial=False):
    if index < 253 or index >= len(closes):
        raise ValueError("Missing signal history or execution session")
    if initial or closes.index[index - 1].month != closes.index[index].month:
        return target(closes.iloc[index-253:index], spec)
    return None, {}


def backtest_plan(closes, first, spec):
    plan = {}
    for i in range(first, len(closes)):
        weights, _ = session_order(closes, i, spec, initial=i == first)
        if weights is not None:
            plan[closes.index[i]] = weights
    return plan
