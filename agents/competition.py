"""Research-only long-only mandates. Signals are frozen before the opening auction."""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from agents.adaptive import AdaptiveConfig, allocate, detect_regime, trailing_exits
from agents.cohort import monthly_universe
from agents.ranking import MODELS, rank_panel
from agents.simulator import advance
from agents.strategies import target

LEGACY = dict(mix={"risk21": .5, "trend": .25, "inverse_vol": .25},
              position=.10, gross=.80, capital=100_000)
GROWTH = AdaptiveConfig(max_names=8, use_hrp=False, use_regime=False, target_vol=.30)
BALANCED = AdaptiveConfig(use_hrp=False, target_vol=.23)
DEFENSIVE = AdaptiveConfig()
MANDATES = {
    "Momentum": ("momentum", GROWTH),
    "Learned": ("learned", GROWTH),
    "Ensemble": ("ensemble", GROWTH),
    "Quarterly": ("ensemble", GROWTH),
    "Fundamental": ("fundamental", GROWTH),
    "Combined": ("combined", BALANCED),
    "Growth": ("combined", GROWTH),
    "Defensive": ("combined", DEFENSIVE),
    "Stops": ("combined", DEFENSIVE),
}


def decisions(opens, closes, volume, filings=None):
    universe = monthly_universe(closes)
    ranks = rank_panel(opens, closes, volume, universe=universe, models=MODELS)
    if set(ranks.entry) != set(universe):
        raise ValueError("Missing monthly decision")
    if filings is not None:
        eligible = ranks.groupby("entry").symbol.agg(list).to_dict()
        data = filings(sorted(universe), sorted(set(ranks.symbol)), universe=eligible)
        ranks = ranks.merge(data, how="left", on=["entry", "symbol"], validate="1:1")
        known = ranks[["quality", "value", "drift"]].notna().any(axis=1)
        if not (pd.to_datetime(ranks.loc[known, "filed"]) < ranks.loc[known, "signal"]).all():
            raise ValueError("Filing not available before signal")
    else:
        ranks[["quality", "value", "drift"]] = np.nan
    ranks["learned"] = ranks[list(MODELS)].mean(axis=1)
    # Centered cross-sectional ranks, missing observations contribute no tilt.
    ranks["fundamental"] = (.45 * ranks.quality.fillna(0) + .20 * ranks.value.fillna(0)
                            + .35 * ranks.drift.fillna(0))
    ranks["combined"] = (.35 * ranks.technical + .20 * ranks.year_ex_month
                         + .15 * ranks.learned + .25 * ranks.fundamental
                         + .05 * (2 * ranks.meta_probability.fillna(.5) - 1))
    return ranks


def portfolio(name, panel, history, prior, regime):
    if history.index[-1] != panel.signal.iloc[0]:
        raise ValueError("Mismatched decision history")
    if name == "Legacy":
        return target(history[panel.index], LEGACY)[0]
    if name == "Equal":
        return {s: 1 / 30 for s in panel.index}
    field, config = MANDATES[name]
    # When an issuer is missing, reserve its share instead of adding a survivor.
    scores = panel[field]
    if name == "Fundamental" and not scores.abs().sum():
        return {"BIL": 1.}
    weights = allocate(scores, history[panel.index], history.SPY, prior,
                       config=config, regime=regime)
    weights *= len(panel) / 30
    weights["BIL"] = max(0., 1. - weights.sum())
    return weights[weights > 0].to_dict()


@dataclass
class Replay:
    returns: pd.Series
    targets: dict
    fills: pd.DataFrame
    exposure: float
    prior: pd.Series


def replay(opens, closes, policy, *, stops=False, bps=10, recoveries=None):
    """policy[date] is a target dict or a function of prior marked weights.

    A confirmed delisting pays its documented amount per adjusted unit at the
    open. The issuer cannot be purchased again. Never infer recovery from NaN.
    """
    if (not opens.columns.equals(closes.columns) or not opens.index.equals(closes.index)
            or not opens.columns.is_unique or not opens.index.is_unique
            or not opens.index.is_monotonic_increasing or not 0 <= bps < 10000
            or not policy or not set(policy).issubset(opens.index)):
        raise ValueError("Invalid replay inputs")
    dates, names = closes.index, closes.columns
    first = dates.get_loc(min(policy))
    if first < 1:
        raise ValueError("Missing prior close")
    o, c = opens.to_numpy(), closes.to_numpy()
    units = np.zeros(len(names), dtype=int)
    cash = nav = 100_000.
    daily, exposure, fills, targets = [], [], [], {}
    since, removed = {}, set()
    stock = names != "BIL"
    cost = bps / 20000
    prior = pd.Series(0., index=names)
    for i in range(first, len(dates)):
        day, signal = dates[i], dates[i-1]
        weights = policy.get(day)
        if callable(weights):
            weights = weights(prior.copy())
        exits = trailing_exits(closes.iloc[:i], since) if stops else []
        if weights is not None:
            weights = dict(weights)
            for ticker in exits:
                weights.pop(ticker, None)
            targets[day] = weights
        for ticker, recovery in (recoveries or {}).get(day, {}).items():
            if ticker in removed or not np.isfinite(recovery) or recovery < 0:
                raise ValueError("Invalid delisting payoff")
            j = names.get_loc(ticker)
            removed.add(ticker)
            if units[j]:
                cash += units[j] * recovery
                fills.append(dict(date=day, signal=signal, symbol=ticker, quantity=-units[j],
                                  fill=recovery, commission=0., slippage=0., cash_after=cash))
                units[j] = 0
        if removed.intersection(weights or {}):
            raise ValueError("Target after delisting")
        # A stop between monthly reviews liquidates only that position.
        if weights is None and exits:
            idx = names.get_indexer(exits)
            cash, units[idx], _, trades = advance(names[idx], cash, units[idx], o[i,idx],
                                                   c[i,idx], {}, signal, day, cost, cost)
            fills.extend(trades)
        # Prices can be absent outside a listing period only for inactive symbols.
        active = (units > 0) | names.isin(list(weights or {}))
        px, mark = np.where(active, o[i], 1.), np.where(active, c[i], 1.)
        cash, units, new_nav, trades = advance(names, cash, units, px, mark, weights,
                                               signal, day, cost, cost)
        fills.extend(trades)
        if new_nav <= 0:
            raise ValueError("Insolvent portfolio")
        daily.append(new_nav / nav - 1)
        nav = new_nav
        prior = pd.Series(units * mark / nav, index=names)
        exposure.append(float(prior.to_numpy()[stock].sum()))
        if stops:
            since = {s: since.get(s, day) for s in names[(units > 0) & stock]}
    return Replay(pd.Series(daily, index=dates[first:]), targets, pd.DataFrame(fills),
                  float(np.mean(exposure)), prior)


def policies(closes, ranks):
    panels = {d: p.set_index("symbol") for d, p in ranks.groupby("entry")}
    histories = {d: closes.loc[:p.signal.iloc[0]].tail(253) for d, p in panels.items()}
    regimes = {d: detect_regime(h.SPY) for d, h in histories.items()}
    def rule(name, date):
        return lambda prior: portfolio(name, panels[date], histories[date], prior, regimes[date])
    names = ["Legacy", "Equal", *MANDATES]
    if not ranks.fundamental.abs().sum():
        names.remove("Fundamental")
    # Exploratory cost control. Review quarterly and when eligibility changes.
    quarterly = set()
    previous = set()
    for day, panel in panels.items():
        current = set(panel.index)
        if day.month in (1, 4, 7, 10) or current != previous:
            quarterly.add(day)
        previous = current
    return {name: {d: rule(name, d) for d in panels
                   if name != "Quarterly" or d in quarterly}
            for name in names}, regimes
