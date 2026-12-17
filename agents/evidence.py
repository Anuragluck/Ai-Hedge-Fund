"""Retrospective diagnostics. Never feed these realized outcomes into a strategy."""
import numpy as np
import pandas as pd


SCORES = ("momentum", "relative_strength", "breakout", "contrarian", "technical",
          "ridge", "lightgbm", "xgboost", "tcn", "ensemble", "quality", "value",
          "drift", "combined")


def _monthly(ranks, opens):
    # Use the opening calendar even when an entire ranking month was skipped.
    calendar = opens.index.to_period("M")
    first = dict(zip(calendar[~calendar.duplicated()], opens.index[~calendar.duplicated()]))
    scores = [name for name in SCORES if name in ranks]
    records, candidates = [], []
    for entry, row in ranks.groupby("entry"):
        month = entry.to_period("M")
        exit_at = first.get(month + 1)
        if first.get(month) != entry or row.symbol.duplicated().any() or row.trained.nunique() != 1:
            raise ValueError("Expected unique constituents and one fit state at each monthly open")
        if exit_at is None:
            continue
        frame = row.set_index("symbol")
        prices = opens.loc[[entry, exit_at]].reindex(columns=frame.index)
        complete = np.isfinite(prices.to_numpy()).all() and (prices > 0).all().all()
        valid = frame[scores].where(np.isfinite(frame[scores]))
        details = pd.DataFrame({"model": scores, "entry": entry, "exit": exit_at,
                                "trained": bool(row.trained.iloc[0]), "universe": len(row),
                                "scored": valid.count().values, "complete": complete})
        # A missing payoff disqualifies the entire month, including calibration.
        if complete:
            realized = prices.iloc[1] / prices.iloc[0] - 1
            excess = realized - realized.mean()
            # Average-tie Spearman correlation, restricted to scored names.
            outcomes = valid.mul(0).add(realized, axis=0)
            ranked = valid.rank()
            x, y = ranked - ranked.mean(), outcomes.rank()
            y = y - y.mean()
            scale = np.sqrt(x.pow(2).sum() * y.pow(2).sum())
            details["ic"] = ((x * y).sum() / scale.where(scale > 0)).values
            leaders = valid.rank(ascending=False, method="min") <= np.ceil(valid.count() / 3)
            details["top_hit_rate"] = (leaders.mul(excess > 0, axis=0).sum() / leaders.sum()).values
            details["top_minus_universe"] = (leaders.mul(excess, axis=0).sum() / leaders.sum()).values
            if row.trained.iloc[0]:
                p = frame.loc[frame.meta_candidate, "meta_probability"].dropna()
                if not p.between(0, 1).all():
                    raise ValueError("Invalid meta probability")
                candidates.extend(zip(p, (excess.loc[p.index] > 0).astype(float)))
        records.append(details)
    columns = ["model", "entry", "exit", "trained", "universe", "scored", "complete",
               "ic", "top_hit_rate", "top_minus_universe"]
    monthly = pd.concat(records, ignore_index=True) if records else pd.DataFrame()
    monthly = monthly.reindex(columns=columns)
    monthly["coverage"] = monthly.scored / monthly.universe
    monthly["positive"] = (monthly.ic > 0).where(monthly.ic.notna()).astype(float)
    summary = monthly.groupby(["model", "trained"], as_index=False).agg(
        months=("entry", "size"), complete_months=("complete", "sum"), coverage=("coverage", "mean"),
        ic_months=("ic", "count"), mean_ic=("ic", "mean"), positive_ic_rate=("positive", "mean"),
        top_hit_rate=("top_hit_rate", "mean"), top_minus_universe=("top_minus_universe", "mean"))
    return monthly.drop(columns="positive"), summary, _calibration(candidates)


def _calibration(candidates):
    panel = pd.DataFrame(candidates, columns=["p", "hit"], dtype=float)
    buckets = pd.cut(panel.p, np.linspace(0, 1, 6), include_lowest=True)
    rows = []
    for label, sample in [("all", panel), *panel.groupby(buckets, observed=True)]:
        rows.append({"bin": str(label), "predictions": len(sample),
                     "mean_probability": sample.p.mean(), "hit_rate": sample.hit.mean(),
                     "brier": ((sample.p - sample.hit) ** 2).mean(),
                     "brier_constant_0.5": ((.5 - sample.hit) ** 2).mean()})
    return pd.DataFrame(rows)


def _regimes(opens, returns, strategy):
    prior = opens.SPY.shift(1)
    mean = prior.rolling(200).mean()
    regime = pd.Series(np.where(prior > mean, "above", "at_or_below"), index=prior.index)
    regime = regime.where(mean.notna(), "unknown").reindex(returns.index)
    rows = []
    for label, group in returns.groupby(regime):
        daily = group[strategy]
        rows.append({"prior_spy_vs_200d": label, "sessions": len(group),
                     "mean_daily": daily.mean(), "spy_mean_daily": group.SPY.mean(),
                     "annualized_vol": daily.std() * np.sqrt(252),
                     "win_rate_vs_spy": (daily > group.SPY).mean()})
    return pd.DataFrame(rows)


def evidence(ranks, opens, returns, strategy="Combined"):
    """CSV-ready tables in decimal units. Report trained and fallback periods separately.

    Predictive diagnostics use gross monthly open-to-open stock returns. Hits
    count stocks strictly beating their whole entry cohort's arithmetic mean.
    Monthly statistics are equally weighted. Rolling windows overlap.
    """
    for table in (opens, returns):
        if not isinstance(table.index, pd.DatetimeIndex) or not table.index.is_monotonic_increasing \
                or not table.index.is_unique or not table.columns.is_unique or table.empty:
            raise ValueError("Expected unique chronological dates and instruments")
    if not returns.index.isin(opens.index).all() or not np.isfinite(returns.to_numpy()).all() \
            or (returns <= -1).any().any():
        raise ValueError("Invalid or misaligned daily returns")
    monthly, summary, calibration = _monthly(ranks, opens)
    yearly = returns.groupby(returns.index.year)
    annual = (returns + 1).groupby(returns.index.year).prod() - 1
    annual.insert(0, "sessions", yearly.size())
    annual.insert(0, "end", yearly.apply(lambda group: group.index[-1]))
    annual.insert(0, "start", yearly.apply(lambda group: group.index[0]))
    rolling = []
    for sessions in (63, 252, 756):
        compounded = np.expm1(np.log1p(returns).rolling(sessions).sum().dropna())
        gaps = compounded.drop(columns=strategy).rsub(compounded[strategy], axis=0)
        rolling.append(pd.DataFrame({"benchmark": gaps.columns, "sessions": sessions,
                                     "windows": len(gaps), "win_rate": (gaps > 0).mean().values,
                                     "median_return_gap": gaps.median().values}))
    return {"rank_monthly": monthly, "rank_summary": summary, "calibration": calibration,
            "regimes": _regimes(opens, returns, strategy),
            "annual": annual.rename_axis("year").reset_index(),
            "rolling_wins": pd.concat(rolling, ignore_index=True)}
