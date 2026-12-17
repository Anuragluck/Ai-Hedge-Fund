"""Long-only portfolio construction using only bars through the signal close.

The caller supplies an eligible universe and executes targets or stops no
earlier than the next session. Unallocated capital stays in cash.
"""
from dataclasses import dataclass
import math

import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import leaves_list, linkage
from scipy.spatial.distance import squareform


@dataclass(frozen=True)
class AdaptiveConfig:
    max_names: int = 10
    max_weight: float = .15
    target_vol: float = .18
    cost_bps: float = 10.
    use_regime: bool = True
    use_hrp: bool = True
    use_buffer: bool = True

    def __post_init__(self):
        if not isinstance(self.max_names, int) or self.max_names < 1:
            raise ValueError("max_names must be a positive integer")
        if not 0 < self.max_weight <= 1 or not 0 < self.target_vol < math.inf:
            raise ValueError("Invalid long-only weight cap or annual volatility target")
        if not 0 <= self.cost_bps < 10000:
            raise ValueError("Expected a one-way cost in basis points")


@dataclass(frozen=True)
class Regime:
    label: str
    exposure: float
    stress_probability: float
    volatility: float
    drawdown: float
    as_of: object


def _check_dates(history, minimum):
    if len(history) < minimum or not history.index.is_monotonic_increasing or not history.index.is_unique:
        raise ValueError(f"Expected at least {minimum} unique chronological observations")


def _stress_filter(log_returns):
    """Forward-only two-state Gaussian HMM with fixed, illustrative priors.

    Daily log returns have mean +5/-5 bp and sigma 85/230 bp in calm/stress.
    Transition probabilities are 2% into stress and 8% out per day. Initialize
    at stationarity. No parameter fitting or backward smoothing is performed.
    """
    stress = .2
    for r in log_returns:
        prior = .02 * (1 - stress) + .92 * stress
        log_odds = (math.log(prior / (1 - prior)) + math.log(.0085 / .023)
                    + .5 * (((r - .0005) / .0085)**2 - ((r + .0005) / .023)**2))
        stress = 1 / (1 + math.exp(-max(-50., min(50., log_odds))))
    return stress


def detect_regime(benchmark):
    """Estimate a market exposure ceiling from up to one year of benchmark prices."""
    _check_dates(benchmark, 200)
    prices = benchmark.iloc[-253:].to_numpy(dtype=float)
    if prices.ndim != 1 or not (np.isfinite(prices) & (prices > 0)).all():
        raise ValueError("Benchmark must be a Series of finite positive closes")
    returns = np.diff(np.log(prices))
    stress = _stress_filter(returns)
    vol = float(returns[-21:].std(ddof=1) * math.sqrt(252))
    dd = float(prices[-1] / prices.max() - 1)
    last, fast, slow = prices[-1], prices[-50:].mean(), prices[-200:].mean()
    if last < fast and (dd <= -.25 or (dd <= -.10 and stress >= .8) or vol >= .40):
        label, exposure = "crisis", .20
    elif last < slow and last < fast:
        label, exposure = "bear", .45
    elif last > fast > slow and stress < .4:
        label, exposure = "strong_bull", 1.
    elif last > slow and stress < .75:
        label, exposure = "bull", .90
    else:
        label, exposure = "sideways", .70
    return Regime(label, exposure, stress, vol, dd, benchmark.index[-1])


def _hrp(cov):
    """Cluster by correlation distance and recursively split inverse to cluster variance."""
    if len(cov) == 1:
        return np.ones(1)
    sd = np.sqrt(np.diag(cov))
    corr = np.clip(cov / np.outer(sd, sd), -1., 1.)
    dist = np.sqrt((1 - corr) / 2)
    order = leaves_list(linkage(squareform(dist, checks=False), method="average"))
    weights = np.ones(len(cov))

    def variance(indices):
        block = cov[np.ix_(indices, indices)]
        iv = 1 / np.diag(block)
        w = iv / iv.sum()
        return w @ block @ w

    def split(indices):
        if len(indices) <= 1:
            return
        mid = len(indices) // 2
        left, right = indices[:mid], indices[mid:]
        vl, vr = variance(left), variance(right)
        weights[left] *= vr / (vl + vr)
        weights[right] *= vl / (vl + vr)
        split(left)
        split(right)

    split(order)
    return weights


def _capped(weights, gross, cap):
    """Redistribute excess to names with headroom until gross or all caps bind."""
    weights = weights / weights.sum() * min(gross, cap * len(weights))
    for _ in range(len(weights)):
        above = weights > cap
        if not above.any():
            break
        excess = (weights[above] - cap).sum()
        weights[above] = cap
        below = weights < cap
        if not below.any():
            break
        weights[below] *= 1 + excess / weights[below].sum()
    return np.minimum(weights, cap)


def allocate(scores, closes, benchmark, previous=None, *, config=AdaptiveConfig(), regime=None):
    """Convert higher-is-better ranks to capped targets, with explicit cash residual.

    Scores absent or non-finite and assets missing any of 64 recent closes
    are excluded even if previously held. Previous weights are marked at the
    signal close. Pass a cached regime only for the same decision date.
    """
    _check_dates(closes, 64)
    if not closes.columns.is_unique:
        raise ValueError("Duplicate ticker")
    exposure = 1.
    if config.use_regime:
        if regime is None:
            regime = detect_regime(benchmark)
        if regime.as_of != closes.index[-1] or not 0 <= regime.exposure <= 1:
            raise ValueError("Invalid regime or mismatched decision date")
        exposure = regime.exposure
    out = pd.Series(0., index=closes.columns)
    scores = pd.Series(scores, dtype=float).reindex(out.index)
    previous = out if previous is None else pd.Series(previous, dtype=float).reindex(out.index, fill_value=0.)
    if not np.isfinite(previous).all() or (previous < 0).any():
        raise ValueError("Expected finite long-only prior weights")
    prices = closes.iloc[-64:].to_numpy(dtype=float)
    good = (np.isfinite(prices) & (prices > 0)).all(axis=0)
    eligible = scores[good & np.isfinite(scores)].sort_index()
    if eligible.empty or not exposure:
        return out

    # A round trip must justify the assumed 2% return gap across the entire
    # rank range. This is a turnover heuristic, not a calibrated return forecast.
    cost = config.cost_bps / 10000 if config.use_buffer else 0.
    ranks = eligible.rank(pct=True)
    priority = ranks + min(.2, 2 * cost / .02) * (previous.loc[ranks.index] > 0)
    names = priority.nlargest(config.max_names).index
    selected = prices[:, closes.columns.get_indexer(names)]
    returns = selected[1:] / selected[:-1] - 1
    cov = np.atleast_2d(np.cov(returns, rowvar=False)) * 252
    # Shrink off-diagonal covariance, applying a 5% annual risk floor to
    # prevent an almost constant price history dominating the risk allocation.
    regularized = .9 * cov + .1 * np.diag(np.diag(cov))
    np.fill_diagonal(regularized, np.maximum(np.diag(regularized), .05**2))
    weights = _hrp(regularized) if config.use_hrp else np.ones(len(names))
    weights *= .5 + ranks.loc[names].to_numpy()
    weights = _capped(weights, exposure, config.max_weight)

    old = previous.loc[names].to_numpy()
    hold = (old > 0) & (old <= config.max_weight) & (np.abs(old - weights) <= min(.02, 5 * cost))
    weights[hold] = old[hold]
    # Hard limits override the buffer. Use unshrunk realized covariance here.
    vol = math.sqrt(max(0., weights @ cov @ weights))
    weights *= min(1., exposure / weights.sum(), config.target_vol / max(vol, 1e-12))
    out.loc[names] = weights
    return out


def trailing_exits(closes, held_since):
    """Flag close-based stops for the next open using each position's peak.

    Supply the entire holding period including the entry day. Stop distance
    is six daily sigmas clipped to 8–25%. Exclude the signal day's move
    from the volatility estimate so a shock cannot widen its own threshold.
    """
    if not held_since:
        return []
    _check_dates(closes, 23)
    names = list(held_since)
    entries = closes.index.get_indexer([held_since[name] for name in names])
    if (entries < 0).any():
        raise ValueError("Entry dates must be present in the close history")
    prices = closes.loc[:, names].to_numpy(dtype=float)
    sample = prices[-23:-1]
    if not (np.isfinite(sample) & (sample > 0)).all():
        raise ValueError("Missing or invalid stop volatility history")
    vol = (sample[1:] / sample[:-1] - 1).std(axis=0, ddof=1)
    distances = np.clip(6 * vol, .08, .25)
    exits = []
    for i, name in enumerate(names):
        held = prices[entries[i]:, i]
        if not (np.isfinite(held) & (held > 0)).all():
            raise ValueError(f"Invalid close while holding {name}")
        if held[-1] <= held.max() * (1 - distances[i]):
            exits.append(name)
    return exits
