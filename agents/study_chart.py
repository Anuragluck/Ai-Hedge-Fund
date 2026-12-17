"""Draw the wealth and drawdown comparison from a completed local study."""
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter, PercentFormatter
import pandas as pd


def chart(folder):
    daily = pd.read_csv(folder / "returns.csv", index_col=0, parse_dates=True)
    colors = {"Ensemble": "#007c77", "Quarterly": "#ac5c18", "Combined": "#7659a7",
              "Legacy": "#8596a2", "SPY": "#183453", "QQQ": "#468cd4"}
    nav = (1 + daily[list(colors)]).cumprod()
    dd = nav / nav.cummax().clip(lower=1) - 1
    fig, (wealth, risk) = plt.subplots(2, 1, figsize=(11, 7.6), sharex=True,
                                      gridspec_kw={"height_ratios": [1.7, 1]})
    fig.subplots_adjust(left=.085, right=.965, top=.77, bottom=.12, hspace=.26)
    fig.text(.085, .926, "Growth and drawdown across market cycles",
             fontsize=21, weight="bold", color="#142f46")
    fig.text(.085, .88, f"{daily.index[0]:%d %b %Y}  –  {daily.index[-1]:%d %b %Y}     /     "
             "Simulated total returns after trading costs", color="#466277", fontsize=11)
    for ax, table in ((wealth, nav), (risk, dd)):
        for name, color in reversed(colors.items()):
            monthly = table[name].resample("ME").min() if ax == risk else table[name]
            ax.plot(monthly, label=name, color=color, linewidth=1.8 if name == "Ensemble" else 1.2)
        ax.grid(axis="y", color="#dfebef", linewidth=.8)
        ax.spines[:].set_visible(False)
        ax.margins(x=.005)
        ax.tick_params(length=0, pad=7, colors="#40586c")
    handles, labels = wealth.get_legend_handles_labels()
    fig.legend(handles[::-1], labels[::-1], loc="upper left", bbox_to_anchor=(.075, .858),
               ncol=6, frameon=False, columnspacing=1.6, fontsize=10)
    wealth.set_title("Value of $100 invested at the first open", loc="left", fontsize=11)
    wealth.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"${100*v:,.0f}"))
    risk.set_title("Deepest drawdown in each month", loc="left", fontsize=11)
    risk.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    fig.text(.085, .035, "Quarterly was tested after reviewing the original results. "
             "All strategies use historical data. The last month is partial.", fontsize=9, color="#466277")
    fig.savefig(folder / "comparison.png", dpi=165)
    plt.close(fig)


if __name__ == "__main__":
    chart(Path(sys.argv[1]))
