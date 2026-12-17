# Can sector forecasts improve a simple portfolio?

**No improvement was established.** Across 3,259 sessions from January 2014 through 16 December 2026, the forecast filter approved no active trades. Its return comes entirely from its core exposure. A one-time equal split performed better than monthly rebalancing. All outcomes are retrospective simulations.

| Rule | Annualized return | Max drawdown | Orders |
|---|---:|---:|---:|
| QQQ | 17.41% | −35.02% | 1 |
| Static, initial 50/50 SPY and QQQ | 15.28% | −30.84% | 2 |
| Core, monthly 50/50 target | 14.99% | −30.49% | 57 |
| Gated sector strategy | 14.99% | −30.49% | 57 |
| Rotation without forecast filter | 14.22% | −30.71% | 239 |
| SPY | 12.58% | −33.50% | 1 |
| Prior stock ensemble | 12.51% | −33.91% | 1,178 |
| Guarded, regime ceiling with balance in BIL | 10.87% | −26.33% | 250 |

[All nine ETFs and strategies](summary.csv) · [Daily returns](returns.csv) · [Monthly decisions](decisions.csv) · [Trading costs](costs.csv) · [Paired intervals](intervals.csv) · [Forecast evaluation](reliability.csv)

## What the model did

- On each monthly review, rank nine established US sector ETFs by 12-month momentum excluding the most recent month. Each of the two leaders beating both benchmarks can receive 10%, funded equally from SPY and QQQ. Unused allocations stay in the core.
- Estimate open-to-open excess returns and probabilities of beating each ETF after a conservative 40 bp switching hurdle. Fit pooled ridge regressions on relative momentum, volatility and downside risk after 24 matured monthly observations, with a five-session gap. Correct average probability errors using only earlier out-of-sample results, with shrinkage. Fixed 5-, 21-, 63- and 126-session forecasts are diagnostic. Only the monthly model can affect allocations.
- Require positive estimated net excess and greater than 50% estimated probability against both benchmarks. Require 24 prior proposal months and positive average excess and Brier improvement against both references over up to 36 prior proposal months. The reference probability is the expanding historical hit rate. Of 156 reviews, 142 had eligible sectors, only one passed the forecast thresholds, and none passed the evidence requirement. This small sample cannot establish effectiveness of the filter.
- Across all 1,179 scored monthly predictions, Brier error was 0.2480 against SPY and 0.2484 against QQQ, worse than historical rates at 0.2456 and 0.2442. Lower is better. All four other horizons also trailed their baselines. Predictions share market dates and longer horizons overlap. Empty scores mean insufficient observations.
- Guarded applies the existing fixed regime ceiling to Gated. Stock comparisons use the [original membership and signals](../tournament/README.md) with the new auction rules. The original strategy results are preserved separately.

## Execution and limits

Every strategy starts with $100,000. Determine whole adjusted-price units at the previous close, reserve 1% for gaps, ignore target drift below one percentage point on retained positions, sell first and scale down unaffordable buys. Charge 10 bp per side. Hold unspent cash at zero yield. Annualize with 252 sessions and zero reference rate for Sharpe. No leverage or final liquidation. Simulated opening fills and revised adjusted histories remain approximations. A second Yahoo download changed Rotation from 14.219% to 14.228%. Price revisions and share rounding matter. Intervals use 2,000 paired 21-session block draws on annualized log-return differences in percentage points. They are descriptive, without multiple-testing correction. Past results informed the design.

## Reproduce and monitor

- Run `python rotation.py --refresh` for a new ETF sample, or `python rotation.py --snapshot HASH` to replay one downloaded locally. Exact reproduction with `python rotation.py --stocks` needs both private [price snapshots](manifest.json). Raw vendor prices are excluded from Git. The default without flags uses those snapshots for ETFs only. Use `--output` to separate runs.
- Run `python rotation.py --record` once per session after the US close plus 20 minutes and before the following open. Requires internet. A complete Yahoo history and NYSE calendar are mandatory. Missing, stale, invalid or late input blocks recording. No second vendor or intraday feed is assumed.
- The local SQLite journal at `local_runs/rotation.sqlite3` rejects conflicting rewrites. It records daily diagnostic forecasts plus a Gated target on monthly review dates. Subsequent runs evaluate completed windows in `local_runs/rotation_live/forward_scores.csv`. This is an on-demand forecast log, separate from paper accounts. No broker orders, automated retraining or background job. The study contains no forward results yet.
