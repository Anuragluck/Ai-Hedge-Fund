"""Traceable figures and replication of the original 24 technical-rule tests."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter
import pandas as pd

from agents.backtester import run_backtest
from agents.market import STOCKS

INK, MUTED, TEAL, GOLD, BLUE, ROSE = "#142942", "#54657b", "#007d72", "#b97510", "#4861ac", "#c24548"


def canvas(title, sub):
    fig = plt.figure(figsize=(14, 7.875), dpi=160, facecolor="white")
    fig.text(.065, .903, title, fontsize=25, color=INK, weight="bold")
    fig.text(.065, .848, sub, fontsize=14, color=MUTED)
    return fig


def style(ax):
    ax.spines[:].set_visible(False)
    ax.grid(axis="y", color="#dbe2eb", lw=.8)
    ax.set_axisbelow(True)
    ax.tick_params(colors=MUTED, labelsize=12, length=0, pad=8)


def export(fig, folder, name, foot):
    fig.text(.065, .043, foot, fontsize=11, color=MUTED)
    for extension in ("png", "svg"):
        fig.savefig(folder / f"{name}.{extension}", dpi=180)
    plt.close(fig)


def build_figures(tables, name, out):
    label = "Six selected stocks" if name == "stocks" else "Sixteen ETFs"
    curve, scores = tables["equity"], tables["metrics"]
    dates = f"{curve.index[0]:%d %b %Y} – {curve.index[-1]:%d %b %Y}"
    fig = canvas(f"{label}  /  Return and downside risk",
                 f"{dates}    •    Monthly allocation, next-open execution    •    10 bps per side")
    for left, col, title in [(.19, "CAGR %", "Annualized return"), (.61, "Max DD %", "Maximum drawdown")]:
        ax = fig.add_axes([left, .146, .32, .57])
        series = scores[col].iloc[::-1]
        widths = series.abs()
        ax.barh(series.index, widths, height=.57, color=[
            TEAL if x == "Blend" else BLUE if x in ("Ridge", "Momentum") else "#91a4bc" for x in series.index])
        ax.set_xlim(0, widths.max() * 1.28)
        style(ax)
        ax.grid(False)
        ax.set_xticks([])
        ax.set_title(title, loc="left", color=INK, fontsize=15, weight="bold", pad=9)
        if left > .5:
            ax.set_yticklabels([])
        for i, v in enumerate(series):
            ax.text(abs(v) + widths.max() * .025, i, f"{v:.2f}%", va="center", fontsize=13, color=INK)
    export(fig, out, name, "Yahoo Finance adjusted prices. Retrospective universe selection. "
           "Drawdown bars show loss magnitude. Cash earns zero. Simulated results.")


def nvda_plot(result, out):
    fig = canvas("NVIDIA  /  2022 sell-off", "Growth of $100,000    •    Prior-close signals, next-open fills    •    10 bps per side")
    ax = fig.add_axes([.10, .17, .83, .535])
    style(ax)
    table = {}
    for key, label, color in [("equity_curve", "Technical rule", TEAL), ("hold_curve", "NVDA buy & hold", ROSE),
                              ("benchmark_curve", "SPY", BLUE)]:
        points = result[key]
        series = pd.Series(dict(points), dtype=float)
        series.index = pd.to_datetime(series.index)
        table[label] = series
        ax.plot(series.index, series / result["capital"] - 1, lw=2.4 if key=="equity_curve" else 1.7,
                color=color, label=f"{label}   {series.iloc[-1] / result['capital'] - 1:+.1%}")
    ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.set_xlim(series.index[0], series.index[-1])
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.02), ncol=3, frameon=False, fontsize=13)
    pd.DataFrame(table).to_csv(out / "nvda_2022.csv", index_label="date")
    export(fig, out, "nvda_2022", "Yahoo Finance adjusted prices. Technical rule only. "
           "No news, fundamentals or portfolio stops. Starting value shown at the prior close.")


def replicate(opens, closes, out):
    sample = {s: pd.DataFrame({"Open": opens[s], "Close": closes[s]}) for s in STOCKS + ["SPY"]}
    windows = [("2022", "2022-01-03", "2023-01-01"), ("2023", "2023-01-03", "2024-01-01"),
               ("2024-25", "2024-01-02", "2026-01-01"), ("Trailing year", "2025-10-03", "2026-10-03")]
    rows = []
    for symbol in STOCKS:
        for window, start, end in windows:
            result = run_backtest(symbol, start=start, end=end, snapshot=sample)
            strategy, hold = result["strategy"], result["buy_and_hold"]
            rows.append({"symbol": symbol, "window": window, "start": result["start"], "end": result["end"],
                         "rule": strategy["total_return_pct"], "hold": hold["total_return_pct"],
                         "SPY": result["benchmark"]["total_return_pct"], "rule_dd": strategy["max_drawdown_pct"],
                         "hold_dd": hold["max_drawdown_pct"], "orders": strategy["num_orders"]})
            if symbol == "NVDA" and window == "2022":
                nvda_plot(result, out)
    frame = pd.DataFrame(rows)
    frame.to_csv(out / "replication.csv", index=False)
    gap = frame.rule - frame.hold
    print(f"\nOriginal technical study: {(gap > 0).sum()}/24 return wins, "
          f"{(frame.rule_dd > frame.hold_dd).sum()}/24 smaller drawdowns, mean gap {gap.mean():+.2f} pp.")
