"""Local risk forecast desk. All model fits use only completed past outcomes."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn

from agents.allocation import mandates
from agents.market import STOCKS, UNIVERSE, ROOT, CACHE, last_session, load_sample, refresh
from agents.panel import COUNTRIES, geographic_panel
from agents.simulator import compare, metrics, simulate
from agents.volatility import MODELS, TRAIN, feature_panel, predict, risk_plans, score
from agents.uncertainty import ranges, coverage

GROUPS = {"Stocks": STOCKS, "ETFs": UNIVERSE, "Countries": COUNTRIES,
          "India": ["INDA"], "ExNVDA": [s for s in STOCKS if s != "NVDA"]}
CAPITAL = 100_000


def report_group(opens, closes, forecasts, name, out):
    names = GROUPS[name]
    plans = risk_plans(closes, forecasts, names)
    if name in ("Stocks", "ETFs", "ExNVDA"):
        plans["Blend"] = mandates(closes, start="2014-01-01", universe=names)[0]["Blend"]
    curves, summary, _ = compare(opens, closes, plans, CAPITAL)
    _, high, _ = compare(opens, closes, plans, CAPITAL, fee_bps=12.5, slip_bps=12.5)
    summary["25bps CAGR %"] = high["CAGR %"]
    for model in MODELS:
        allocation = summary.at[model, "Exposure %"] / 100
        fixed = {day: dict.fromkeys(names, allocation / len(names)) for day in plans[model]}
        book, _ = simulate(opens, closes, fixed, CAPITAL)
        control = metrics(book.equity / book.equity.shift(1, fill_value=CAPITAL) - 1)
        summary.at[model, "Matched CAGR %"] = control["CAGR %"]
        summary.at[model, "Matched DD %"] = control["Max DD %"]
    curves.to_csv(out / f"{name}_equity.csv", float_format="%.6f")
    forecasts_eval = score(forecasts, names)
    print(f"\n{name}\n{forecasts_eval.round(3).to_string()}")
    print(summary.loc[["Full", "Static80", "NeuralVol", "RidgeVol", "Trailing21"],
                      ["CAGR %", "Max DD %", "Sharpe", "Exposure %", "Matched CAGR %"]].round(2).to_string())
    return forecasts_eval, summary


def latest(closes, forecasts):
    entry = forecasts.entry.max()
    recent = ranges(forecasts).loc[lambda x: x.entry == entry]
    print(f"\nPaper risk estimates | fit through {recent.fit_through.iloc[0].date()} | "
          f"signal {recent.signal.iloc[0].date()} | target from {entry.date()} | data through {closes.index[-1].date()}")
    print("Annualized risk (%) for this month. Latest 21-session reading shown separately.")
    table = recent.set_index("symbol")[MODELS + ["lower", "upper"]].copy()
    table["AsOf21"] = closes[table.index].tail(22).pct_change().std() * np.sqrt(252)
    table["ModelGap"] = (table.NeuralVol - table.RidgeVol).abs()
    print((table * 100).round(2).to_string())
    for group, names in GROUPS.items():
        plans = risk_plans(closes, recent, names)
        print(group, " | ".join(f"{model} {sum(plans[model][entry].values()):.1%} invested" for model in MODELS))
    print("Illustrative 15% volatility target. No orders sent.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["live", "report"])
    parser.add_argument("--sample", help="Replay a specific primary data hash")
    parser.add_argument("--out", type=Path, help="Output directory for a report")
    args = parser.parse_args()
    if args.mode == "live" and (args.sample or args.out):
        parser.error("Use --sample and --out only for reports")
    sample = args.sample
    if not sample and not (CACHE / "latest").exists():
        sample = refresh()
    opens, closes, meta = load_sample(sample)
    if not args.sample and closes.index[-1] != last_session():
        opens, closes, meta = load_sample(refresh())
        if closes.index[-1] != last_session():
            raise ValueError("Market session changed. Run again for the completed bar.")
    extra_open, extra_close, extra = geographic_panel(meta["as_of"])
    opens, closes = opens.join(extra_open), closes.join(extra_close)
    forecasts = predict(feature_panel(closes[TRAIN + COUNTRIES]))
    if args.mode == "live":
        return latest(closes, forecasts)
    out = args.out or ROOT / "local_runs" / meta["sha256"] / "risk"
    out.mkdir(exist_ok=True, parents=True)
    coverage(forecasts).to_csv(out / "coverage.csv", float_format="%.8f")
    metadata = {"primary": meta, "geographic": extra, "numpy": np.__version__,
                "pandas": pd.__version__, "sklearn": sklearn.__version__, "capital": CAPITAL}
    (out / "sources.json").write_text(json.dumps(metadata, indent=2), encoding="utf8")
    forecasts.drop(columns=["log5", "log21", "log63", "log252", "drawdown", "return21"]).to_csv(
        out / "forecasts.csv", index=False, float_format="%.9f")
    accuracy, portfolios = {}, {}
    for name in GROUPS:
        accuracy[name], portfolios[name] = report_group(opens, closes, forecasts, name, out)
    for key, tables in [("accuracy", accuracy), ("portfolios", portfolios)]:
        pd.concat(tables, names=["group", "model"]).to_csv(out / f"{key}.csv", float_format="%.8f")
    print(out)


if __name__ == "__main__":
    main()
