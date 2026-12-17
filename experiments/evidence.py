"""Audit archived forecasts and draw figures without raw quotes or a model refit."""
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

from agents.panel import COUNTRIES
from research import canvas, INK, TEAL, BLUE, MUTED, style, export

OUT = Path(__file__).resolve().parents[1] / "results" / "2026-12-16" / "risk"


def differences(table):
    subset = table.loc[table.symbol.isin(COUNTRIES)].dropna(subset=["actual"]).copy()
    losses = subset[["Trailing21", "RidgeVol", "NeuralVol"]].sub(subset.actual, axis=0).abs() * 100
    by_name = losses.groupby(subset.symbol).mean()
    by_name["reduction_pct"] = 100 * (1 - by_name.NeuralVol / by_name.Trailing21)
    gap = (losses.NeuralVol - losses.RidgeVol).groupby(subset.month).mean()
    rng = np.random.default_rng(42)
    starts = rng.integers(len(gap), size=(5000, (len(gap) + 5) // 6))
    indices = ((starts[:, :, None] + np.arange(6)) % len(gap)).reshape(5000, -1)[:, :len(gap)]
    ci = np.quantile(gap.to_numpy()[indices].mean(axis=1), [.025, .975])
    print("Neural minus ridge MAE", gap.mean(), "95% paired interval", ci)
    print(by_name.round(3))
    return by_name


def save(fig, folder, name, caption):
    export(fig, folder, name, caption)
    svg = folder / f"{name}.svg"
    lines = svg.read_text(encoding="utf8").splitlines()
    svg.write_text("\n".join(line.rstrip() for line in lines) + "\n", encoding="utf8")


def render(folder=OUT):
    forecasts = pd.read_csv(folder / "forecasts.csv")
    details = differences(forecasts)
    details.to_csv(folder / "country_errors.csv", float_format="%.8f")
    accuracy = pd.read_csv(folder / "accuracy.csv", index_col=[0, 1])
    gains = accuracy.xs("NeuralVol", level=1)
    months = forecasts[forecasts.actual.notna()].month
    fig = canvas("Can a risk model transfer to new markets?",
                 f"Six country ETFs excluded from training   /   {months.min()} to {months.max()}   /   Lower error is better")
    ax = fig.add_axes([.135, .195, .40, .485])
    data = details.loc[COUNTRIES]
    for i, (_, row) in enumerate(data.iterrows()):
        ax.plot([row.NeuralVol, row.Trailing21], [i, i], color="#b3c5cf", lw=3, zorder=1)
    for col, label, color in [("Trailing21", "Prior 21 days", BLUE), ("NeuralVol", "Neural", TEAL)]:
        ax.scatter(data[col], np.arange(len(data)), s=90, color=color, label=label, zorder=2)
    ax.set_yticks(range(6), ["India", "Japan", "UK", "Germany", "Brazil", "Taiwan"])
    ax.invert_yaxis()
    style(ax)
    ax.set_xlabel("Mean absolute error (percentage points)", color=INK, labelpad=10, fontsize=12)
    ax.legend(frameon=False, ncol=2, loc="lower left", bbox_to_anchor=(0, 1.02), fontsize=12)
    ax = fig.add_axes([.60, .195, .34, .485])
    labels = ["Stocks", "ETFs", "Countries", "India"]
    for i, label in enumerate(labels):
        r = gains.loc[label]
        ax.plot([r.low, r.high], [i, i], lw=2, color=TEAL)
        ax.scatter(r.gap_pp, i, color=TEAL, s=65)
    ax.axvline(0, color=INK, ls="--", lw=1.2)
    ax.set_yticks(range(4), ["Stocks", "16 ETFs", "Countries", "India"])
    ax.set_ylim(3.3, -.3)
    ax.set_xlim(-2.6, .25)
    ax.set_title("Neural error minus 21-day error", fontsize=14, color=INK, weight="bold", pad=19)
    style(ax)
    ax.set_xlabel("Paired difference (percentage points)", color=INK, labelpad=10, fontsize=12)
    save(fig, folder, "transfer", "Annualized monthly volatility. Lines on the right show 95% paired block-bootstrap intervals. "
         "India also appears in the six-country group.")
    curve = pd.read_csv(folder / "Stocks_equity.csv", index_col=0, parse_dates=True)
    fig = canvas("How much did each strategy lose from its peak?",
                 f"Six selected stocks    /    {curve.index[0]:%d %b %Y} – {curve.index[-1]:%d %b %Y}    /    10 bps per order")
    ax = fig.add_axes([.105, .17, .83, .52])
    for key, label, color in [("Full", "Equal weight", "#a16828"), ("NeuralVol", "Neural risk", BLUE),
                              ("Trailing21", "21-day risk", TEAL)]:
        drawdown = 100 * (curve[key] / curve[key].cummax().clip(lower=100_000) - 1)
        ax.plot(curve.index, drawdown, color=color, lw=1.55, label=f"{label}   {drawdown.min():.1f}%")
    style(ax)
    ax.set_xlim(curve.index[0], curve.index[-1])
    ax.set_ylabel("Drawdown (%)", color=MUTED, fontsize=12)
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.02), ncol=3, frameon=False, fontsize=13)
    save(fig, folder, "drawdowns", "Legend values show maximum drawdown. Monthly risk targeting changes exposure to the same stocks. "
         "Simulated portfolios, no leverage.")


if __name__ == "__main__":
    render()
