"""Live research and reproducible evaluation. No broker or model API required."""
import argparse
import json

import pandas as pd

from agents.allocation import mandates
from agents.config import FEE_BPS, SLIPPAGE_BPS
from agents.market import BENCHMARKS, CACHE, ROOT, STOCKS, UNIVERSE, last_session, load_sample, refresh
from agents.simulator import compare, metrics, paired_interval, simulate

CAPITAL = 100_000
UNIVERSES = {"sectors": UNIVERSE, "stocks": STOCKS}


def evaluate(opens, closes, universe, destination):
    plans, evidence = mandates(closes, universe=universe)
    curves, summary, fills = compare(opens, closes, plans, CAPITAL)
    daily = curves / curves.shift(1, fill_value=CAPITAL) - 1
    periods = []
    for label, frame in [("2013-2019", daily.loc[:"2019"]), ("2020-2022", daily.loc["2020":"2022"]),
                         ("2023-latest", daily.loc["2023":])]:
        for model in frame:
            periods.append({"window": label, "model": model, **metrics(frame[model])})
    gaps = pd.DataFrame({key: paired_interval(daily, key) for key in daily if key != "Blend"}).T
    stress = {}
    for cost in (0, 10, 25, 50):
        _, scenario, _ = compare(opens, closes, plans, CAPITAL, fee_bps=cost / 2, slip_bps=cost / 2)
        stress[f"{cost} bps"] = scenario["CAGR %"]
    tables = {"equity": curves, "metrics": summary, "paired": gaps, "cost_sensitivity": pd.DataFrame(stress),
              "periods": pd.DataFrame(periods).set_index(["window", "model"]),
              "annual": ((1 + daily).groupby(daily.index.year).prod() - 1) * 100}
    destination.mkdir(parents=True, exist_ok=True)
    for name, table in tables.items():
        table.to_csv(destination / f"{name}.csv", float_format="%.8f")
    if universe == STOCKS:
        sensitivity = {}
        for omitted in STOCKS:
            subset = [ticker for ticker in STOCKS if ticker != omitted]
            reduced, _ = mandates(closes, universe=subset)
            _, result, _ = compare(opens, closes, reduced, CAPITAL)
            sensitivity[omitted] = result["CAGR %"]
        pd.DataFrame(sensitivity).T.rename_axis("omitted").to_csv(
            destination / "leave_one_out.csv", float_format="%.8f")
    fills.to_csv(destination / "fills.csv", index=False, float_format="%.8f")
    evidence.to_csv(destination / "signals.csv", index=False, float_format="%.8f")
    print(summary.round(2).to_string())
    print("\nBlend versus each alternative (paired 95% bootstrap intervals)")
    print(gaps.round(2).to_string())
    return tables


def current(opens, closes, universe, name, meta):
    plans, evidence = mandates(closes, universe=universe)
    date = max(plans["Blend"])
    book, orders = simulate(opens, closes, plans["Blend"])
    positions = orders.groupby("symbol").quantity.sum()
    positions = positions[positions > 0]
    latest = evidence[evidence.fill_date == date].set_index("symbol")
    held = latest.loc[positions.index, ["momentum", "ridge", "score", "weight"]].copy()
    held["units"] = positions
    held["last"] = closes.iloc[-1].loc[positions.index]
    held["current_weight"] = held.units * held["last"] / book.equity.iloc[-1]
    print(f"\n{name.upper()}   |   Blend   |   paper replay since 2013   |   USD")
    print(f"Signal {latest.signal_date.iloc[0].date()}   /   open {date.date()}   /   valued {meta['as_of']}")
    print(held.round(4).to_string() if len(held) else "All cash")
    print(f"Equity {book.equity.iloc[-1]:,.2f}   Cash {book.cash.iloc[-1]:,.2f}   "
          f"Drawdown {book.equity.iloc[-1] / max(CAPITAL, book.equity.max()) - 1:.2%}")
    print("Last monthly targets shown. Weights drift between rebalances.")
    return held.index.tolist()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["live", "report"], nargs="?", default="live")
    parser.add_argument("--universe", choices=[*UNIVERSES, "both"], default="both")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--refresh", action="store_true", help="Fetch fresh bars even when today's cache is valid")
    source.add_argument("--sample", help="Use a frozen SHA-256 sample for a report")
    parser.add_argument("--quotes", action="store_true", help="Request recent 1-minute marks for current holdings")
    args = parser.parse_args()
    if args.sample and args.mode != "report":
        parser.error("--sample is for historical reports only")
    if args.quotes and args.mode != "live":
        parser.error("--quotes is for live mode only")
    digest = args.sample
    if args.refresh or (not digest and not (CACHE / "latest").exists()):
        digest = refresh()
    opens, closes, meta = load_sample(digest)
    if not args.sample and closes.index[-1] != last_session():
        opens, closes, meta = load_sample(refresh())
        if closes.index[-1] != last_session():
            raise ValueError("Latest completed session unavailable. Run again later.")
    print(f"SIMULATION ONLY   |   {meta['source']} adjusted bars through {meta['as_of']}   |   {meta['sha256']}")
    selected = UNIVERSES if args.universe == "both" else {args.universe: UNIVERSES[args.universe]}
    if args.mode == "live":
        symbols = set()
        for name, universe in selected.items():
            symbols.update(current(opens, closes, universe, name, meta))
        if args.quotes:
            from agents.quotes import show_quotes
            show_quotes(sorted(symbols) + BENCHMARKS)
        return

    from research import build_figures, replicate
    out = ROOT / "local_runs" / meta["sha256"]
    out.mkdir(exist_ok=True, parents=True)
    metadata = {**meta, "capital": CAPITAL, "commission_bps": FEE_BPS, "slippage_bps": SLIPPAGE_BPS}
    (out / "manifest.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    for name, universe in selected.items():
        print(f"\n{name.upper()}   |   {len(universe)} assets")
        tables = evaluate(opens, closes, universe, out / name)
        build_figures(tables, name, out)
    replicate(opens, closes, out)
    print(f"\nSaved to {out}")


if __name__ == "__main__":
    main()
