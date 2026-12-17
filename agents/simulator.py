"""Daily account valuation, target-weight orders and benchmark attribution."""
import math

import numpy as np
import pandas as pd

from agents.config import FEE_BPS, SLIPPAGE_BPS
from agents.market import BENCHMARKS


def advance(names, cash, units, px, mark, targets, signal, day, fee, slip):
    """One paper session. Target fractions are fixed before the opening auction."""
    if signal >= day or not math.isfinite(cash) or cash < -1e-7 or not (0 <= fee < 1 and 0 <= slip < 1):
        raise ValueError("Invalid execution state")
    if not names.is_unique or any(a.shape != (len(names),) for a in (px, mark, units)):
        raise ValueError("Inconsistent asset dimensions")
    if not np.issubdtype(units.dtype, np.integer) or (units < 0).any():
        raise ValueError("Positions must be nonnegative whole units")
    for values in (px, mark):
        if not np.isfinite(values).all() or (values <= 0).any():
            raise ValueError("Bad opening or closing mark")
    units = units.copy()
    fills = []
    if targets is not None:
        if set(targets) - set(names):
            raise ValueError("Unknown asset")
        weights = np.array([targets.get(name, 0) for name in names], dtype=float)
        if not np.isfinite(weights).all() or weights.min() < 0 or weights.sum() > 1 + 1e-10:
            raise ValueError("Long-only target weight violation")
        # Weights are fixed at the prior close. Convert at the simulated opening auction.
        nav = cash + units @ px
        desired = np.floor(nav * weights / (px * (1 + slip) * (1 + fee))).astype(int)
        delta = desired - units
        for k in np.argsort(delta, kind="stable"):
            qty = int(delta[k])
            if not qty:
                continue
            fill = px[k] * (1 + math.copysign(slip, qty))
            if qty > 0:
                qty = min(qty, int(cash / (fill * (1 + fee))))
            if not qty:
                continue
            cost = abs(qty) * fill * fee
            cash -= qty * fill + cost
            units[k] += qty
            fills.append({"signal": signal, "date": day,
                          "symbol": names[k], "quantity": qty, "fill": fill,
                          "commission": cost, "slippage": abs(qty) * px[k] * slip,
                          "cash_after": cash})
    held = units @ mark
    return float(cash), units, float(cash + held), fills


def simulate(opens, closes, plan, capital=100_000, fee_bps=FEE_BPS, slip_bps=SLIPPAGE_BPS):
    if not np.isfinite(capital) or capital <= 0 or not all(0 <= n < 10000 for n in (fee_bps, slip_bps)):
        raise ValueError("Invalid capital or costs")
    if not plan or not opens.index.equals(closes.index) or not opens.columns.equals(closes.columns):
        raise ValueError("Expected matching prices and a non-empty plan")
    if not opens.index.is_unique or not opens.index.is_monotonic_increasing:
        raise ValueError("Expected unique chronological sessions")
    if not set(plan).issubset(opens.index):
        raise ValueError("Missing execution session")
    first = opens.index.get_loc(min(plan))
    if first < 1:
        raise ValueError("Missing prior signal date")
    marks = closes.to_numpy()[first:]
    quotes = opens.to_numpy()[first:]
    for array in (marks, quotes):
        if not np.isfinite(array).all() or np.any(array <= 0):
            raise ValueError("Invalid execution or valuation data")
    fee, slip = fee_bps / 10000, slip_bps / 10000
    cash = float(capital)
    names = closes.columns
    units = np.zeros(len(names), dtype=int)
    fills, daily = [], []
    for j, day in enumerate(closes.index[first:]):
        cash, units, equity, trades = advance(
            names, cash, units, quotes[j], marks[j], plan.get(day),
            closes.index[first + j - 1], day, fee, slip)
        fills.extend(trades)
        daily.append((day, equity, cash, (equity - cash) / equity))
    book = pd.DataFrame(daily, columns=["date", "equity", "cash", "exposure"]).set_index("date")
    trades = pd.DataFrame(fills, columns=["signal", "date", "symbol", "quantity", "fill",
                                         "commission", "slippage", "cash_after"])
    return book, trades


def metrics(daily):
    nav = (1 + daily).cumprod()
    std = daily.std()
    years = len(daily) / 252
    downside = np.sqrt(np.mean(np.minimum(daily, 0) ** 2))
    return {"Return %": (nav.iloc[-1] - 1) * 100, "CAGR %": (nav.iloc[-1] ** (1 / years) - 1) * 100,
            "Vol %": std * np.sqrt(252) * 100, "Sharpe": daily.mean() / std * np.sqrt(252) if std else 0,
            "Sortino": daily.mean() / downside * np.sqrt(252) if downside else 0,
            "Max DD %": (nav / nav.cummax().clip(lower=1) - 1).min() * 100,
            "Worst day %": daily.min() * 100}


def compare(opens, closes, plans, capital=100_000, **costs):
    if not plans or not all(plans.values()):
        raise ValueError("At least one execution date is required in every plan")
    entry = min(next(iter(plans.values())))
    passive = {symbol: {entry: {symbol: 1.0}} for symbol in BENCHMARKS}
    curves, summaries, blotter = {}, {}, []
    for name, plan in {**plans, **passive}.items():
        if min(plan) != entry:
            raise ValueError("Strategies must have identical test dates")
        book, trades = simulate(opens, closes, plan, capital, **costs)
        curves[name] = book.equity
        daily = book.equity / book.equity.shift(1, fill_value=capital) - 1
        summaries[name] = {**metrics(daily), "Exposure %": 100 * book.exposure.mean(),
                           "Orders": len(trades), "Costs USD": (trades.commission + trades.slippage).sum(),
                           "Ending USD": book.equity.iloc[-1]}
        blotter.append(trades.assign(model=name))
    return pd.DataFrame(curves), pd.DataFrame(summaries).T, pd.concat(blotter, ignore_index=True)


def paired_interval(daily, reference, block=21, draws=2000):
    """Paired circular moving-block bootstrap of the annualized log growth gap."""
    diff = np.log1p(daily.Blend.to_numpy()) - np.log1p(daily[reference].to_numpy())
    n = len(diff)
    rng = np.random.default_rng(42)
    starts = rng.integers(n, size=(draws, math.ceil(n / block)))
    totals = np.zeros(draws)
    for offset in range(block):
        count = len(range(offset, n, block))
        totals += diff[(starts[:, :count] + offset) % n].sum(axis=1)
    lo, hi = np.quantile(totals * (25200 / n), [0.025, 0.975])
    rolling = pd.Series(diff).rolling(252).sum().dropna()
    return {"Annual log gap (pp)": diff.mean() * 25200, "Low": lo, "High": hi,
            "Rolling 1y wins %": (rolling > 0).mean() * 100}
