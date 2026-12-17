"""Free ETF strategy experiment and optional forward-only paper forecast journal."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from agents.auction import CORE, plans, simulate
from agents.cohort import FUNDS, load
from agents.market import ROOT, schedule
from agents.relative import HORIZONS, forecast, scorecard
from agents.shadow import JOURNAL, archived, mature, record, refresh, snapshot
from agents.simulator import metrics
from agents.validation import _bootstrap


def run(opens, closes, ids, out, live=False, stocks=False):
    out.mkdir(exist_ok=True, parents=True)
    end = closes.index[-1]
    calendar = schedule(closes.index[0].date(), (end + pd.Timedelta(days=240)).date()).index
    frames = [forecast(opens, closes, calendar, h, live=live) for h in HORIZONS]
    panel = pd.concat(frames, ignore_index=True)
    monthly = frames[0].loc[frames[0].entry >= "2014-01-01"]
    strategies, states = plans(monthly, closes)
    if live:
        current = panel[panel.signal == end]
        upcoming = calendar[len(opens)]
        target = strategies["Gated"].get(upcoming)
        settled = mature(JOURNAL, opens)
        if not settled.empty:
            scorecard(settled).to_csv(out / "forward_scores.csv", index=False)
        saved = record(JOURNAL, current, ids, target)
        print("Logged" if saved else "Already logged", len(current), "paper forecasts for", upcoming.date())
        print("Gated monthly target", target if target else "No rebalance due")
        print("Mature forward predictions", len(settled))
        return

    start = monthly.entry.min()
    strategies["Static"] = {start: CORE}
    strategies.update({name: {start: {name: 1.}} for name in FUNDS})
    stock_rules = {}
    if stocks:
        from agents.competition import decisions, policies
        so, sc, volume, _ = load(ids[1])
        if not sc.index.equals(closes.index):
            raise ValueError("Stock and fund sessions differ")
        rules, _ = policies(sc, decisions(so, sc, volume))
        stock_rules = {k: rules[k] for k in ("Ensemble", "Equal", "Legacy")}
        strategies.update(stock_rules)
    curves, stats, stress, gaps, trades = {}, [], [], [], []
    for name, plan in strategies.items():
        def replay(cost):
            if name in stock_rules:
                return simulate(so, sc, plan, cost, changing=True)
            return simulate(opens, closes, plan, cost)
        daily, fills, _, _ = replay(10)
        curves[name] = daily
        trades.append(fills.assign(strategy=name))
        stats.append(dict(strategy=name, **metrics(daily), orders=int(fills.filled.ne(0).sum()),
                          reduced=int(fills.filled.ne(fills.requested).sum()), costs=fills.cost.sum(),
                          recent_CAGR=metrics(daily.loc["2023":])["CAGR %"]))
        if name not in FUNDS or name in ["SPY", "QQQ"]:
            for cost in (0, 10, 25, 50):
                series = daily if cost == 10 else replay(cost)[0]
                stress.append(dict(strategy=name, bps=cost, **metrics(series)))
    returns = pd.DataFrame(curves)
    for name in ("Rotation", "Gated", "Guarded"):
        for ref in ("Core", "Static", "SPY", "QQQ"):
            diff = np.log1p(returns[name]) - np.log1p(returns[ref])
            gaps.append(dict(strategy=name, reference=ref,
                             **_bootstrap(diff.to_numpy(), np.random.default_rng(42), 21, 2000)))
    summary = pd.DataFrame(stats)
    print(summary[["strategy", "CAGR %", "Sharpe", "Max DD %", "orders"]].round(3).to_string(index=False))
    print("Months with eligible / proposed / approved tilts:",
          *(int(states[k].gt(0).sum()) for k in ["candidates", "proposed", "approved"]))
    panel.to_csv(out / "forecasts.csv", index=False)
    pd.concat(trades).to_csv(out / "fills.csv", index=False)
    for key, frame in dict(summary=summary, reliability=scorecard(panel), decisions=states,
                           costs=pd.DataFrame(stress), intervals=pd.DataFrame(gaps)).items():
        frame.to_csv(out / (key + ".csv"), index=False)
    returns.to_csv(out / "returns.csv", index_label="date")
    info = dict(source_ids=ids, first=str(start.date()), last=str(end.date()), sessions=len(returns))
    (out / "manifest.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--refresh", action="store_true", help="download new free daily histories")
    source.add_argument("--snapshot", help="SHA256 of a previously refreshed ETF snapshot")
    source.add_argument("--record", action="store_true", help="refresh and record pre-open paper forecasts")
    source.add_argument("--stocks", action="store_true", help="also rerun stock controls on the original snapshots")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    out = args.output or ROOT / "local_runs" / ("rotation_live" if args.record else "rotation")
    if args.refresh or args.record:
        data = refresh()
    elif args.snapshot:
        data = snapshot(args.snapshot)
    else:
        data = archived()
    print("Snapshot", data[2], flush=True)
    run(*data, out, args.record, args.stocks)


if __name__ == "__main__":
    main()
