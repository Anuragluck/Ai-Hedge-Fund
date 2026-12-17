"""EDA for the original technical study, kept separate from model fitting."""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
import numpy as np
import pandas as pd

from agents.backtester import run_backtest
from agents.market import ROOT, STOCKS, load_sample, refresh
from research import INK, MUTED, TEAL, BLUE, ROSE, canvas, style, export

FIRST, LAST = "2022-01-03", "2026-10-02"
ARCHIVE = ROOT / "results" / "2026-12-16"


def describe(closes):
    # Include the prior session in the first return, never twice in overlapping windows.
    prices = closes[STOCKS + ["SPY"]]
    daily = prices.pct_change(fill_method=None).loc[FIRST:LAST]
    if daily.empty or not np.isfinite(daily).all().all() or daily.index.has_duplicates:
        raise ValueError("Incomplete or duplicated daily sample")
    days = daily * 100
    tail = days.quantile(.05)
    summary = pd.DataFrame({
        "observations": days.count(), "mean_pct": days.mean(), "median_pct": days.median(),
        "daily_sd_pct": days.std(), "annual_vol_pct": days.std() * np.sqrt(252),
        "p05_pct": tail, "p95_pct": days.quantile(.95), "worst_pct": days.min(),
        "best_pct": days.max(), "skew": days.skew(), "excess_kurtosis": days.kurt(),
        "tail_mean_pct": days.where(days <= tail).mean(), "positive_days_pct": days.gt(0).mean() * 100,
        "absolute_return_lag1": days.abs().apply(lambda v: v.autocorr(lag=1)),
        "spy_correlation": days.corr()["SPY"],
    })
    rolling = prices.pct_change(fill_method=None).rolling(63).std().loc[FIRST:LAST] * np.sqrt(252) * 100
    return summary, daily.corr(), rolling


def diagnose(opens, closes, cases, strict=True):
    # Remove costs in both routes, preserving the original signals, dates and share rounding.
    frames = {s: pd.DataFrame({"Open": opens[s], "Close": closes[s]}) for s in STOCKS}
    out = []
    for row in cases.itertuples():
        end = (pd.Timestamp(row.end) + pd.Timedelta(days=1)).date().isoformat()
        params = dict(start=row.start, end=end, benchmark=None, snapshot=frames)
        base = run_backtest(row.symbol, **params)
        free = run_backtest(row.symbol, commission_bps=0, slippage_bps=0, **params)
        s, h = base["strategy"], base["buy_and_hold"]
        if strict and (s["total_return_pct"], h["total_return_pct"]) != (row.rule, row.hold):
            raise ValueError(f"Archived returns changed for {row.symbol} {row.window}")
        gap = s["total_return_pct"] - h["total_return_pct"]
        no_cost = free["strategy"]["total_return_pct"] - free["buy_and_hold"]["total_return_pct"]
        out.append({"symbol": row.symbol, "window": row.window, "invested_pct": s["pct_days_invested"],
                    "orders": s["num_orders"], "return_gap_pp": gap,
                    "drawdown_relief_pp": s["max_drawdown_pct"] - h["max_drawdown_pct"],
                    "gross_gap_pp": no_cost, "cost_effect_pp": gap - no_cost})
    return pd.DataFrame(out)


def heat(ax, grid, fmt, limit, signed=True):
    cmap = LinearSegmentedColormap.from_list("study", [ROSE, "#f6f7fa", TEAL] if signed else ["#edf3fa", BLUE])
    ax.imshow(grid, cmap=cmap, aspect="auto", vmin=-limit if signed else 0, vmax=limit)
    ax.set_xticks(range(len(grid.columns)), grid.columns, fontsize=11)
    ax.set_yticks(range(len(grid)), grid.index, fontsize=11)
    ax.tick_params(length=0, pad=8, colors=INK)
    ax.spines[:].set_visible(False)
    for i, row in enumerate(grid.to_numpy()):
        for j, value in enumerate(row):
            ax.text(j, i, format(value, fmt), ha="center", va="center", fontsize=12,
                    color="white" if abs(value) > .58 * limit else INK)


def figures(summary, corr, rolling, cases, out):
    fig = canvas("Daily returns moved together unevenly",
                 f"{int(summary.observations.iloc[0]):,} distinct US sessions per series   /   January 2022 – October 2026")
    ax = fig.add_axes([.10, .17, .38, .55])
    heat(ax, corr, ".2f", 1)
    ax.set_title("Daily return correlations", color=INK, loc="left", fontsize=15, weight="bold", pad=12)
    ax = fig.add_axes([.58, .17, .36, .55])
    for symbol, color in [("NVDA", TEAL), ("MSFT", BLUE), ("SPY", "#ac5e21")]:
        ax.plot(rolling.index, rolling[symbol], label=symbol, color=color, lw=1.7)
    style(ax)
    ax.set_ylim(bottom=0)
    ax.set_title("63-session annualized volatility (%)", color=INK, loc="left", fontsize=15, weight="bold", pad=12)
    ax.legend(frameon=False, loc="upper left", ncol=3, fontsize=10)
    export(fig, out, "market", "Adjusted close-to-close returns. Pearson correlations use each session once. "
           "Volatility uses 252 trading days per year.")
    fig = canvas("When did the trend rule help?",
                 "Difference from holding the same stock, in percentage points    /    Positive values favor the rule")
    for left, key, label, cap in [(.12, "return_gap_pp", "Total return difference", 40),
                                  (.58, "drawdown_relief_pp", "Reduction in maximum drawdown", 25)]:
        grid = cases.pivot(index="symbol", columns="window", values=key).loc[
            STOCKS, ["2022", "2023", "2024-25", "Trailing year"]]
        grid.columns = ["2022", "2023", "2024–25", "Last 12m"]
        ax = fig.add_axes([left, .176, .355, .546])
        heat(ax, grid, "+.1f", cap)
        ax.set_title(label, loc="left", fontsize=15, weight="bold", color=INK, pad=12)
    export(fig, out, "windows", "Last 12m ends 2 October 2026 and overlaps 2024–25. Color saturates at ±40 and ±25 points, respectively. "
           "Each case includes trading costs.")


def main():
    import json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--current", action="store_true", help="Download a new sample for the same dates")
    parser.add_argument("--out", type=Path, default=ROOT / "local_runs" / "eda")
    args = parser.parse_args()
    meta = json.loads((ARCHIVE / "manifest.json").read_text(encoding="utf8"))
    opens, closes, source = load_sample(refresh() if args.current else meta["sha256"])
    summary, corr, rolling = describe(closes)
    cases = diagnose(opens, closes, pd.read_csv(ARCHIVE / "replication.csv"), strict=not args.current)
    args.out.mkdir(exist_ok=True, parents=True)
    (args.out / "source.json").write_text(json.dumps(source, indent=2), encoding="utf8")
    for key, data in [("distribution", summary), ("correlation", corr), ("volatility", rolling),
                      ("case_diagnostics", cases.set_index(["symbol", "window"]))]:
        data.to_csv(args.out / f"{key}.csv", float_format="%.6f")
    figures(summary, corr, rolling, cases, args.out)
    print(summary.round(2).to_string())
    print(corr.round(2).to_string())
    print(cases.groupby("window").mean(numeric_only=True).round(2))
    print(cases.describe().round(2).to_string())


if __name__ == "__main__":
    main()
