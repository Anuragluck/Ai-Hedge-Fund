"""Run the free, retrospective monthly stock selection experiment."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path

import pandas as pd

from agents.cohort import FUNDS, load, refresh
from agents.competition import decisions, policies, replay
from agents.evidence import evidence
from agents.market import ROOT, last_session, schedule
from agents.selection import select
from agents.simulator import metrics, paired_interval
from agents.validation import validate


def statistics(books, returns):
    rows = []
    for name, book in books.items():
        fills = book.fills
        rows.append(dict(strategy=name, **metrics(book.returns),
                         **{"Exposure %": 100 * book.exposure, "Orders": len(fills),
                            "Costs USD": (fills.commission + fills.slippage).sum(),
                            "Ending USD": 100000 * (1 + book.returns).prod()}))
    summary = pd.DataFrame(rows).set_index("strategy")
    periods = {}
    for label, start, end in [("development", "2014", "2019-11"),
                              ("validation", "2020", "2022-11"), ("recent", "2023", None)]:
        part = returns.loc[start:end]
        periods[label] = pd.DataFrame({name: metrics(part[name]) for name in part}).T
    return summary, pd.concat(periods, names=["period", "strategy"])


def intervals(returns):
    rows = []
    for label, frame in [("full", returns), ("recent", returns.loc["2023":])]:
        for name in [s for s in frame if s not in [*FUNDS, "Legacy", "Equal"]]:
            for benchmark in [*FUNDS, "Legacy", "Equal"]:
                pair = frame[[name, benchmark]].rename(columns={name: "Blend"})
                rows.append(dict(period=label, strategy=name, benchmark=benchmark,
                                 **paired_interval(pair, benchmark)))
    return pd.DataFrame(rows)


def review(opens, closes, volume, filings, out, strategy="Combined"):
    """Print replay weights and, at month end, the next open target with no future prices."""
    as_of = closes.index[-1]
    if as_of != last_session():
        raise ValueError("Stale prices. Run with --refresh")
    next_day = schedule(as_of.date(), (as_of + pd.Timedelta(days=14)).date()).index[1]
    days = closes.index.append(pd.DatetimeIndex([next_day]))
    ranks = decisions(opens.reindex(days), closes.reindex(days), volume.reindex(days), filings)
    rules, regimes = policies(closes, ranks)
    plan = rules[strategy]
    next_rule = plan.pop(next_day, None)
    book = replay(opens, closes, plan)
    weights = book.prior if next_rule is None else pd.Series(next_rule(book.prior))
    message = "Current simulated holdings" if next_rule is None else "Next open paper target"
    print(strategy, message, "as of", as_of.date(), "| Next session", next_day.date())
    print((weights[weights > 0].sort_values(ascending=False) * 100).round(2).to_string())
    print("Last rebalance", max(plan).date(), "| Latest ranking signal",
          ranks.signal.max().date(), "| No orders transmitted")
    ranks[ranks.entry == ranks.entry.max()].to_csv(out / "latest_scores.csv", index=False)
    weights.rename("weight").to_csv(out / "review.csv")


def study(opens, closes, volume, digest, filings, out):
    print("Scoring historical cohorts", flush=True)
    ranks = decisions(opens, closes, volume, filings)
    rules, regimes = policies(closes, ranks)
    ranks.to_csv(out / "ranks.csv", index=False)
    books = {}
    for name, plan in rules.items():
        print("Simulating", name, flush=True)
        books[name] = replay(opens, closes, plan, stops=name == "Stops")
    print("Searching development mixtures", flush=True)
    plan, tuning = select(opens, closes, books)
    books["Selected"] = replay(opens, closes, plan)
    candidates = list(books)
    start = ranks.entry.min()
    for fund in FUNDS:
        books[fund] = replay(opens, closes, {start: {fund: 1.}})
    returns = pd.DataFrame({key: book.returns for key, book in books.items()})
    returns.to_csv(out / "returns.csv")
    pd.concat([b.fills.assign(strategy=k) for k, b in books.items()]).to_csv(out / "fills.csv", index=False)
    summary, periods = statistics(books, returns)
    print(summary.sort_values("CAGR %", ascending=False).round(3).to_string(), flush=True)
    summary.to_csv(out / "summary.csv")
    periods.to_csv(out / "periods.csv")
    intervals(returns).to_csv(out / "intervals.csv", index=False)
    for name, table in evidence(ranks, opens, returns).items():
        table.to_csv(out / f"{name}.csv", index=False)
    coverage = ranks.groupby("entry").agg(eligible=("symbol", "size"), signal=("signal", "first"),
                                          trained=("trained", "first"), train_end=("train_end", "first"),
                                          quality=("quality", "count"), value=("value", "count"),
                                          drift=("drift", "count"))
    state = pd.DataFrame.from_dict({d: asdict(r) for d, r in regimes.items()}, orient="index")
    coverage.join(state).to_csv(out / "coverage.csv")
    print("Validating net returns and trading costs", flush=True)
    # Do not count a gated duplicate as another independent strategy.
    tested = returns[candidates].T.drop_duplicates().T
    diagnostics = validate(tested, returns.SPY)
    stress = []
    for name in ("Combined", "Ensemble", "Quarterly", "Growth", "SPY"):
        for cost in (0, 10, 25, 50):
            rule = rules[name] if name in rules else books[name].targets
            result = replay(opens, closes, rule, bps=cost)
            stress.append(dict(strategy=name, one_way_bps=cost, **metrics(result.returns)))
    pd.DataFrame(stress).to_csv(out / "costs.csv", index=False)
    facts_digest = None
    if filings is not None:
        from agents.filings import collection_digest
        facts_digest = collection_digest()
    manifest = dict(prices_sha256=digest, filings_sha256=facts_digest,
                    start=str(start.date()), end=str(closes.index[-1].date()),
                    sessions=len(returns), months=len(coverage), securities=int(ranks.symbol.nunique()),
                    filings=filings is not None, selection=tuning, diagnostics=diagnostics)
    (out / "study.json").write_text(json.dumps(manifest, indent=2, allow_nan=False) + "\n",
                                    encoding="utf-8")
    print("Results saved to", out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--refresh", action="store_true", help="download free adjusted histories")
    source.add_argument("--snapshot", help="local price snapshot digest")
    parser.add_argument("--review", action="store_true", help="latest completed-session paper weights")
    parser.add_argument("--strategy", choices=["Combined", "Ensemble", "Quarterly", "Growth", "Defensive"],
                        default="Combined", help="strategy for --review")
    parser.add_argument("--prices-only", action="store_true", help="explicitly omit SEC signals")
    parser.add_argument("--output", type=Path, default=ROOT / "local_runs" / "tournament")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    prices = load(refresh() if args.refresh else args.snapshot)
    filings = None
    if not args.prices_only:
        from agents.filings import filing_scores
        filings = filing_scores
    if args.review:
        review(*prices[:3], filings, args.output, args.strategy)
    else:
        study(*prices, filings, args.output)


if __name__ == "__main__":
    main()
