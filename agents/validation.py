"""Diagnostics for an aligned panel of net daily simple returns.

No signal is fitted here. CSCV measures ranking fragility retrospectively.
Only the walk-forward selector uses chronological training prefixes.
References (Bailey and López de Prado, Bailey et al.)
https://www.davidhbailey.com/dhbpapers/deflated-sharpe.pdf
https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf
"""
from itertools import combinations
from math import ceil

import numpy as np
import pandas as pd
from scipy.stats import kurtosis, norm, rankdata, skew

from agents.simulator import metrics


def _check(panel):
    if not isinstance(panel, pd.DataFrame) or panel.shape[1] < 2:
        raise ValueError("Supply at least two strategies")
    if not panel.columns.is_unique or not all(isinstance(c, str) for c in panel):
        raise ValueError("Use distinct string strategy names")
    if not panel.index.is_unique or not panel.index.is_monotonic_increasing:
        raise ValueError("Sessions must be unique and chronological")
    x = panel.to_numpy(dtype=float)
    if not np.isfinite(x).all() or (x <= -1).any():
        raise ValueError("Net returns must be finite and above -100%")
    return x


def _sharpe(x):
    sd = x.std(axis=0, ddof=1)
    return np.divide(x.mean(axis=0), sd, out=np.zeros_like(sd), where=sd > 1e-14)


def _deflation(x):
    """Daily Sharpe and non-excess kurtosis on the same time scale.

    Approximate independent-trial benchmark. Counts only the supplied trials,
    cannot adjust for undisclosed tuning or serial dependence.
    """
    sr = _sharpe(x)
    k = len(sr)
    threshold = sr.std(ddof=1) * (
        (1 - np.euler_gamma) * norm.ppf(1 - 1 / k)
        + np.euler_gamma * norm.ppf(1 - 1 / (np.e * k)))
    scores = []
    for column, ratio in zip(x.T, sr):
        if column.std() < 1e-14:
            scores.append(None)
            continue
        variance = 1 - skew(column) * ratio + (kurtosis(column, fisher=False) - 1) * ratio**2 / 4
        z = (ratio - threshold) * np.sqrt((len(x) - 1) / variance)
        scores.append(float(norm.cdf(z)))
    return float(threshold * np.sqrt(252)), scores


def _cscv(x, n_splits):
    """Average across tied training winners. A median test rank counts half."""
    # Equal-sized contiguous blocks. Discard at most n_splits - 1 oldest days.
    skip = len(x) % n_splits
    chunks = x[skip:].reshape(n_splits, -1, x.shape[1])
    losses = []
    for subset in combinations(range(n_splits), n_splits // 2):
        chosen = np.zeros(n_splits, dtype=bool)
        chosen[list(subset)] = True
        train = _sharpe(np.concatenate(chunks[chosen]))
        test = _sharpe(np.concatenate(chunks[~chosen]))
        winners = train == train.max()
        ranks = rankdata(test)[winners] / (len(test) + 1)
        losses.append(np.mean((ranks < .5) + .5 * (ranks == .5)))
    return {"pbo": float(np.mean(losses)), "combinations": len(losses), "omitted_days": skip}


def purged_walk_forward(returns, *, train_days=504, test_days=126, purge=21, embargo=5,
                        switch_bps=20):
    """Select by historical Sharpe with a gap before every unseen test fold.

    Training expands from day one. Equal scores break by input column order.
    Switching a net-return sleeve is a proxy, with an extra cost on changes
    after initial selection. Holdings-level execution is not simulated here.
    """
    x = _check(returns)
    if (not all(isinstance(i, int) for i in (train_days, test_days, purge, embargo))
            or train_days < 2 or test_days < 1 or purge < 0 or embargo < 0
            or not 0 <= switch_bps < 10_000):
        raise ValueError("Invalid training, gap, test or cost settings")
    gap = purge + embargo
    start = train_days + gap
    if len(x) <= start:
        raise ValueError("Need a test session after training and gap")
    selected = np.empty(len(x) - start)
    folds = []
    previous = None
    for first in range(start, len(x), test_days):
        stop = min(first + test_days, len(x))
        end = first - gap
        scores = _sharpe(x[:end])
        best = int(np.argmax(scores))
        switched = previous is not None and best != previous
        selected[first - start:stop - start] = x[first:stop, best]
        if switched:
            selected[first - start] -= (1 + x[first, best]) * switch_bps / 10_000
        folds.append({
            "train_end": str(returns.index[end - 1]), "test_start": str(returns.index[first]),
            "test_end": str(returns.index[stop - 1]), "strategy": returns.columns[best],
            "train_sharpe": float(scores[best] * np.sqrt(252)), "switched": switched,
        })
        previous = best
    return pd.Series(selected, index=returns.index[start:], name="WalkForward"), folds


def _bootstrap(log_diff, rng, block, draws):
    """Circular paired block resampling of the annualized log growth gap."""
    n = len(log_diff)
    block = min(block, n)
    sizes = np.minimum(block, n - np.arange(0, n, block))
    prefix = np.r_[0., np.cumsum(np.r_[log_diff, log_diff[:block - 1]])]
    starts = rng.integers(n, size=(draws, len(sizes)))
    sums = (prefix[starts + sizes] - prefix[starts]).sum(axis=1)
    low, high = np.percentile(sums * (25200 / n), [2.5, 97.5])
    return {"gap_pct": float(log_diff.mean() * 25200), "low_pct": float(low),
            "high_pct": float(high), "p_positive": float(np.mean(sums > 0))}


def _monte_carlo(log_returns, rng, block, draws):
    """One-year historical block scenarios with initial wealth included."""
    block = min(block, 252)
    starts = rng.integers(len(log_returns), size=(draws, ceil(252 / block)))
    idx = (starts[:, :, None] + np.arange(block)).reshape(draws, -1)[:, :252]
    wealth = log_returns[idx % len(log_returns)].cumsum(axis=1)
    peak = np.maximum.accumulate(np.maximum(wealth, 0), axis=1)
    dd = np.expm1((wealth - peak).min(axis=1))
    terminal = np.expm1(wealth[:, -1])
    return {"p_loss": float(np.mean(terminal < 0)), "p_dd20": float(np.mean(dd <= -.20)),
            "terminal_p05_pct": float(np.percentile(terminal, 5) * 100),
            "drawdown_p05_pct": float(np.percentile(dd, 5) * 100)}


def _summary(series):
    return {key: float(value) for key, value in metrics(series).items()}


def validate(returns, baseline, *, seed=42, draws=2000, block=21, n_splits=8, switch_bps=20):
    """Return a JSON-ready report. Do not include passive controls among trials.

    Bootstrap intervals are marginal, p_positive is a resampling frequency,
    and neither is a multiple-testing-adjusted test. DSR tests zero skill,
    not outperformance of the baseline. All sampling uses trading sessions.
    """
    x = _check(returns)
    if not isinstance(baseline, pd.Series) or not returns.index.equals(baseline.index):
        raise ValueError("Baseline must have exactly the same sessions")
    ref = baseline.to_numpy(dtype=float)
    if not np.isfinite(ref).all() or (ref <= -1).any():
        raise ValueError("Invalid baseline returns")
    if (not all(isinstance(i, int) for i in (seed, draws, block, n_splits))
            or seed < 0 or draws < 2 or not 1 <= block <= len(x)
            or not 2 <= n_splits <= 14 or n_splits % 2):
        raise ValueError("Check seed, draws, block and even n_splits between 2 and 14")
    selected, folds = purged_walk_forward(returns, switch_bps=switch_bps)
    threshold, dsr = _deflation(x)
    # Identical random paths across candidates, independent streams per diagnostic.
    boot_seed, stress_seed, selection_seed = np.random.SeedSequence(seed).spawn(3)
    log_ref = np.log1p(ref)
    strategies = {}
    for name, daily, score in zip(returns, x.T, dsr):
        logs = np.log1p(daily)
        strategies[name] = {
            "metrics": _summary(pd.Series(daily)), "deflated_sharpe": score,
            "bootstrap": _bootstrap(logs - log_ref, np.random.default_rng(boot_seed), block, draws),
            "monte_carlo": _monte_carlo(logs, np.random.default_rng(stress_seed), block, draws),
        }
    gap = np.log1p(selected.to_numpy()) - log_ref[-len(selected):]
    walk = {
        "metrics": _summary(selected), "baseline_metrics": _summary(pd.Series(ref[-len(selected):])),
        "bootstrap": _bootstrap(gap, np.random.default_rng(selection_seed), block, draws),
        "folds": folds, "switches": sum(fold["switched"] for fold in folds),
    }
    return {
        "strategies": strategies, "cscv": _cscv(x, n_splits), "walk_forward": walk,
        "settings": {"seed": seed, "draws": draws, "block": block, "n_splits": n_splits,
                     "trials": len(dsr), "days": len(x), "annual_sharpe_threshold": threshold,
                     "switch_bps": float(switch_bps), "train_days": 504, "purge": 21,
                     "embargo": 5, "test_days": 126},
    }
