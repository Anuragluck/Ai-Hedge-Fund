"""Freeze whole-unit orders at the prior close and simulate the following auction."""
import numpy as np
import pandas as pd

from agents.adaptive import detect_regime
from agents.relative import SECTORS, REFS

CORE = {"SPY": .5, "QQQ": .5}
MODES = ("Core", "Rotation", "Gated", "Guarded")


def allocation(panel, mode, regime):
    if mode not in MODES or len(panel) != len(SECTORS) or set(panel.symbol) != set(SECTORS):
        raise ValueError("Unknown mode or incomplete universe")
    if not panel.signal.eq(regime.as_of).all() or not panel.horizon.eq("month").all():
        raise ValueError("Mismatched monthly signal")
    picks = []
    if mode != "Core":
        field = "candidate" if mode == "Rotation" else "approved"
        picks = panel.loc[panel[field], "symbol"].tolist()
    if len(picks) > 2:
        raise ValueError("Excess sector concentration")
    gross = regime.exposure if mode == "Guarded" else 1.
    weights = {name: gross * (.5 - .05 * len(picks)) for name in REFS}
    weights.update({s: .10 * gross for s in picks})
    if gross < 1.:
        weights["BIL"] = 1 - gross
    return weights


def order(names, cash, units, prior, weights):
    if set(weights) - set(names) or not names.is_unique:
        raise ValueError("Unknown or duplicate symbol")
    w = np.array([weights.get(name, 0.) for name in names])
    if (not np.isfinite(w).all() or (w < 0).any() or w.sum() > 1 + 1e-10 or
            not np.isfinite(cash) or cash < 0 or not np.issubdtype(units.dtype, np.integer)
            or (units < 0).any() or not (np.isfinite(prior) & (prior > 0)).all()):
        raise ValueError("Unsafe order state")
    nav = cash + units @ prior
    # Leave 1% for gaps. Ignore small drift, but always close removed positions.
    goal = np.floor(.99 * nav * w / prior).astype(int)
    hold = (w > 0) & (units > 0) & (np.abs(units * prior / nav - .99 * w) < .01)
    return np.where(hold, 0, goal - units)


def execute(cash, units, delta, opening, bps):
    if (not 0 <= bps < 10000 or not (np.isfinite(opening) & (opening > 0)).all()
            or (units + delta < 0).any() or not np.issubdtype(delta.dtype, np.integer)):
        raise ValueError("Invalid order or quote")
    # Prorate unaffordable buys down, never increase the prior-close order.
    rate = bps / 10000
    sold = np.minimum(delta, 0)
    bought = np.maximum(delta, 0)
    cash -= (sold @ opening) * (1 - rate)
    need = (bought @ opening) * (1 + rate)
    if need > cash:
        bought = np.floor(bought * (cash / need)).astype(int)
    cash -= (bought @ opening) * (1 + rate)
    if cash < -1e-7:
        raise ValueError("Overdraft")
    return max(0., cash), units + sold + bought


def plans(panel, closes):
    result = {mode: {} for mode in MODES}
    states = []
    for day, picks in panel.groupby("entry"):
        signal = picks.signal.iloc[0]
        if signal >= day:
            raise ValueError("Decision must precede entry")
        state = detect_regime(closes.SPY.loc[:signal])
        for mode in MODES:
            result[mode][day] = allocation(picks, mode, state)
        states.append(dict(entry=day, signal=signal, regime=state.label, exposure=state.exposure,
                           candidates=int(picks.candidate.sum()), proposed=int(picks.proposed.sum()),
                           approved=int(picks.approved.sum()), evidence=int(picks.evidence_months.iloc[0])))
    return result, pd.DataFrame(states)


def simulate(opens, closes, plan, bps=10, *, changing=False):
    names, dates = closes.columns, closes.index
    if (not plan or not set(plan).issubset(dates) or not dates.is_unique
            or not dates.is_monotonic_increasing or not dates.equals(opens.index)
            or not names.equals(opens.columns) or not names.is_unique):
        raise ValueError("Invalid auction calendar")
    first = dates.get_loc(min(plan))
    o, c = opens.to_numpy(), closes.to_numpy()
    if first < 1 or (not changing and any(not (np.isfinite(a) & (a > 0)).all() for a in (o, c))):
        raise ValueError("Missing prior close or invalid prices")
    cash = nav = 100000.
    units = np.zeros(len(names), dtype=int)
    daily, fills = [], []
    for j in range(first, len(dates)):
        day = dates[j]
        if day in plan:
            weights = plan[day]
            if callable(weights):
                held = np.where(units > 0, units * c[j-1], 0.)
                weights = weights(pd.Series(held / (cash + held.sum()), index=names))
            # Only unlisted, unheld and untargeted names may lack a price.
            active = (units > 0) | names.isin(list(weights))
            prior = np.where(active, c[j-1], 1.)
            delta = order(names, cash, units, prior, weights)
            cash, new = execute(cash, units, delta, np.where(active, o[j], 1.), bps)
            for k in np.flatnonzero(delta):
                qty = int(new[k] - units[k])
                fills.append(dict(signal=dates[j-1], entry=day, symbol=names[k],
                                  requested=int(delta[k]), filled=qty, cost=abs(qty)*o[j,k]*bps/10000))
            units = new
        marks = np.where(units > 0, c[j], 1.)
        if changing and not (np.isfinite(marks) & (marks > 0)).all():
            raise ValueError("Missing held quote")
        value = cash + units @ marks
        daily.append(value / nav - 1)
        nav = value
    return pd.Series(daily, index=dates[first:]), pd.DataFrame(fills), cash, units
