# Stock selection across changing Dow constituents

From 2 January 2014 through 16 December 2026, the monthly ensemble gained **12.54% annualized after costs**. It placed third when compared with nine buy-and-hold ETFs. Its $100,000 simulated account ended at $460,994. SPY ended at $467,247 and QQQ at $806,383.

The ensemble was the highest-return research strategy identified after reviewing the results. The broader combined model and the optimizer failed to improve on it. The data do not establish persistent outperformance.

![Growth of an investment and deepest drawdowns](comparison.png)

## Matched results

Each portfolio used the same 3,259 US sessions, $100,000 starting capital and trading cost model. Annualization uses 252 sessions. Sharpe uses daily returns and a zero reference rate. The last column measures the annualized return from January 2023 through the final partial month. These periods have been examined in previous research.

| Portfolio | CAGR | Sharpe | Maximum drawdown | 2023 onward CAGR |
|---|---:|---:|---:|---:|
| QQQ | 17.52% | 0.85 | −35.12% | 25.55% |
| SPY | 12.66% | 0.78 | −33.70% | 17.82% |
| **Ensemble** | **12.54%** | **0.77** | **−34.11%** | **12.93%** |
| VTI | 12.19% | 0.74 | −34.99% | 17.53% |
| SCHD | 11.63% | 0.77 | −33.37% | 11.23% |
| Equal weight | 11.28% | 0.75 | −32.89% | 13.00% |
| DIA | 10.77% | 0.69 | −36.69% | 11.64% |
| VT | 9.43% | 0.62 | −34.23% | 15.98% |
| Legacy | 7.98% | 0.74 | −23.53% | 9.46% |
| IWM | 7.84% | 0.45 | −41.12% | 11.88% |
| Defensive | 7.65% | 0.66 | −17.54% | 6.10% |
| Combined | 7.31% | 0.60 | −19.88% | 7.47% |
| AOR | 6.71% | 0.68 | −22.95% | 11.28% |
| AOM | 5.06% | 0.68 | −19.96% | 8.82% |

[All strategies and controls](summary.csv) · [Subperiods](periods.csv) · [Calendar years](annual.csv) · [Daily simple returns](returns.csv)

## What drove the difference?

- **Exposure mattered.** The previous blend held 76.8% in stocks on average. The ensemble averaged 98.0%. Its 4.56 percentage point growth advantage over Legacy fell to 1.26 points against equal weights. The absolute drawdown also grew by 10.59 points versus Legacy. This comparison cannot attribute the full improvement to machine learning.
- **Trading costs changed the ranking.** Without costs the ensemble earned 13.52%. With 10, 25 and 50 basis points of one-way friction it earned 12.54%, 11.14% and 8.79%. After observing the first run, we tested quarterly reviews plus reviews when eligibility changed. That reduced orders from 1,727 to 715 and CAGR to 9.32%. This variant is exploratory. See [cost sensitivity](costs.csv).
- **Protection came at a price.** Growth used the same combined score as Combined with fewer risk constraints. It earned 11.83% with a 33.68% drawdown. The defensive portfolio limited drawdown to 17.54% but earned 7.65%. Adding daily close-based stops cut its growth to 3.96% and increased drawdown to 18.13%.
- **Ranking skill was weak.** In 119 completed months after model training began, the ensemble's mean monthly Spearman correlation with realized ranks was 0.009. It picked a top third where 52.82% beat their eligible cohort's mean gross return, averaging hit rates equally across months. The temporal network alone had a mean correlation of −0.015. The classifier's 1,192 candidate probabilities yielded a Brier score of 0.2496 against 0.2500 for a constant 50% forecast. None of these tests measures absolute price direction.

[Predictive evidence](rank_summary.csv) · [Monthly observations](rank_monthly.csv) · [Calibration](calibration.csv) · [Regime breakdown](regimes.csv) · [Rolling comparisons](rolling_wins.csv). The regime and rolling tables concern Combined. Rolling windows overlap. The tables use decimals for returns and probabilities unless marked as percentages.

## Research design

1. Reconstruct the [historical constituents](https://en.wikipedia.org/wiki/Historical_components_of_the_Dow_Jones_Industrial_Average), including [Alphabet's June 2026 entry](https://press.spglobal.com/2026-06-23-Alphabet-Set-to-Join-and-Honeywell-International-to-Remain-in-Dow-Jones-Industrial-Average). Use membership effective by the signal close. Rebalance at the first open of the following month. Across 156 decisions there were 40 distinct symbols, 144 months with 30 eligible names and 12 months with 29 while Dow Inc. accumulated 253 sessions. The new strategies reserve the missing slot via a proportional reduction in equity targets. The equal-weight control leaves that slot in cash. Legacy applies its original rules to the eligible set. Annual refits begin in 2017. See [availability and signal dates](coverage.csv).
2. Rank momentum, peer-relative strength, volume-confirmed breakouts and short reversals. Ridge, LightGBM, XGBoost and a small causal temporal convolutional network predict next-month relative return ranks. Each yearly fit requires 24 or more completed label months and excludes labels maturing on or after 1 December of the prior year. Earlier months fall back to technical ranks. Ensemble averages technical and learned scores equally. It holds up to eight companies with a 15% target cap per name, a turnover buffer and a 30% annual volatility ceiling at rebalance.
3. Combined weights technical ranks at 35%, long momentum at 20%, the learned average at 15%, filing factors at 25% and a centered candidate probability at 5%. Filing factors use quality, a lagged earnings-to-public-float proxy and year-over-year earnings change scaled by assets. Quality averages available ranks for annualized return on assets, free cash flow over assets and low noncurrent debt over assets. Filings must predate the signal day. Missing inputs contribute no tilt. Combined uses up to ten stocks, a forward-only two-state hidden Markov filter with fixed assumptions, trend rules and a 23% volatility ceiling. Defensive adds hierarchical risk parity and an 18% ceiling. These are sizing estimates, not guarantees.
4. Fix target fractions at the prior close, then convert them to whole adjusted-price units at the simulated open. Charge 5 basis points each for commission and adverse slippage on every trade. Mark at the close. The new portfolios buy BIL with remaining target weight and pay normal trading costs. Residual cash earns zero. Legacy uses its original 80% gross cap and cash treatment. Each ETF buys once at the first open. No final forced sale, leverage, taxes or market impact beyond assumed slippage.
5. Search 24 target mixtures using seeded Optuna trials through November 2019. Maximize CAGR minus 0.30 times absolute maximum drawdown in percentage points. Compare the winner with Combined from January 2020 through November 2022. Leave a calendar month before each next stage. The proposed weights scored −3.72 against −1.28 for Combined, so Selected retained Combined for 2023 onward. Neither the search nor the gate used that later period. The exploratory quarterly variant was excluded from this search.

## Statistical checks and limitations

The [paired 21-session block intervals](intervals.csv) use 2,000 resamples. The ensemble's annualized log-growth gap versus SPY was −0.10 percentage points with a 95% interval from −5.37 to +5.46. Against Legacy the gap was +4.14 points with an interval from −0.31 to +8.38. Both include zero. These are individual comparisons without adjustment for strategy selection.

The [full diagnostic record](study.json) includes the search, input checksums, stress tests and walk-forward folds. The separate historical Sharpe selector started with 504 sessions, a 21-session purge, a five-session embargo and up to 126 sessions per test fold. Switching sleeves costs another 20 basis points. It earned 9.65% versus 14.80% for SPY over those folds. It operates on portfolio returns and approximates switching costs. Eight-block combinatorial validation put the frequency of a training winner falling below the test median at 43.6%, counting median ties halfway. This diagnostic includes the exploratory variant. Deflated Sharpe uses 11 distinct portfolio series and a zero-skill reference. It cannot account for all prior experiments. The diagnostic bootstrap uses a separate random stream from the paired tables.

The ensemble lost money in 19.85% of 2,000 resampled one-year scenarios. These are historical simulations. The data include neither a genuinely unseen future period nor an institutional point-in-time corporate-action database.

- Yahoo adjusted histories can be revised. DD and RTX stand in for predecessor chains, including DowDuPont and United Technologies. Adjusted units approximate reinvestment and can change rounding around splits. The simulator rejects missing held prices unless a recovery is explicitly supplied. No delisting payoff was assumed in this run. Walgreens exited the index before its delisting. Its archived prices came from the [March 2024 snapshot](https://huggingface.co/datasets/jwigginton/timeseries-daily-sp500).
- The [pinned SEC mirror](https://huggingface.co/datasets/eddmpython/dartlab-data/tree/1da25e8baf984a6a2e0c039c1a33021b2e91d9da/edgar/finance) covered 38 of 40 issuer identifiers. XOM and WBA lacked filings. Earlier DIS and DD predecessors are excluded from the filing model. Public float excludes affiliate holdings and can be stale. The earnings factor uses reported changes, without analyst expectations.
- This is a US large-company sample. Index choice, prior inspection, revised histories, realized opening prices for sizing and different risk exposures constrain causal interpretation. No live profit, unbiased superiority or reliable trade recommendation follows from this exercise.

See the [run instructions](../../../README.md#monthly-stock-selection-study). The command saves individual scores and fills locally. To verify the published tables offline, run `python -m unittest tests.test_tournament_archive` from the repository root.
