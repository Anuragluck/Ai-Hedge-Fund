# AI Hedge Fund | Research results

**2 January 2013 through 16 December 2026 · USD 100,000 initial capital · simulated daily equity**

The six-stock blend earned 16.58% annualized, compared with 13.79% for SPY. It also experienced a smaller peak-to-trough decline. **The evidence does not establish a durable advantage.** Equal weighting the same six stocks earned more, removing NVIDIA reversed the SPY comparison, and the strategy lagged SPY on a second universe of 16 ETFs.

## What was tested

The portfolio experiment blends a locally trained ridge regression with price momentum. It uses historical adjusted prices only. The live LangGraph system also processes company fundamentals and news. Historical versions of those inputs were unavailable. No return in this report measures Groq's contribution.

| Portfolio or fund | Annualized return | Annual volatility | Sharpe | Max drawdown | Ending value |
|---|---:|---:|---:|---:|---:|
| **Six-stock blend** | **16.58%** | **14.84%** | **1.11** | **−24.32%** | **$847,500** |
| Six-stock momentum | 16.34% | 14.83% | 1.09 | −22.95% | $823,255 |
| Six-stock ridge | 16.65% | 14.63% | 1.13 | −22.27% | $855,275 |
| Six stocks equally weighted | 25.20% | 19.45% | 1.25 | −34.35% | $2,290,090 |
| 16-ETF blend | 5.52% | 12.39% | 0.50 | −21.94% | $211,458 |
| 16 ETFs equally weighted | 8.95% | 12.09% | 0.77 | −28.38% | $329,908 |
| [SPY](https://www.ssga.com/us/en/individual/etfs/state-street-spdr-sp-500-etf-trust-spy) | 13.79% | 16.84% | 0.85 | −33.72% | $604,960 |
| [QQQ](https://www.invesco.com/us/financial-products/etfs/invesco-qqq-trust-series-1.html) | 18.55% | 21.09% | 0.91 | −35.12% | $1,070,273 |
| [AOR](https://www.ishares.com/us/products/239756/ishares-core-60/40-balanced-allocation-etf-aor) | 7.22% | 10.14% | 0.74 | −22.95% | $264,213 |

These are simulations of buying the three ETFs at the first open and holding through the final close. Their mandates and risk exposures differ. They are public reference funds, not a representative sample of hedge funds.

![Six-stock strategies and reference funds](stocks.png)

## What changes the conclusion?

- **Choice of stocks.** The six names came from the original project. They were selected with hindsight. [Dropping one name at a time](stocks/leave_one_out.csv) puts the blend between 11.63% without NVDA and 17.75% without XOM. Five of six variants beat SPY. All six lagged equal weighting of their remaining stocks.
- **Market period.** The blend earned 15.66% annualized during 2020–22 against 7.62% for SPY. From 2023 through the final observation it earned 14.06% against 17.82%. In partial 2026 the blend lost 8.21% while SPY gained 2.88%. See [periods](stocks/periods.csv) and [yearly returns](stocks/annual.csv).
- **Model contribution.** Adding the ridge ranking to momentum raised the six-stock annualized return by 0.24 percentage points and worsened drawdown by 1.37 points. On the [ETF universe](sectors/metrics.csv), momentum alone returned 6.66%, ahead of the blend at 5.52%.
- **Costs.** With [one-way trading costs](stocks/cost_sensitivity.csv) of 0, 10, 25 and 50 basis points, the six-stock blend earned 17.16%, 16.58%, 15.72% and 14.31% annualized. Each scenario splits costs equally between commission and slippage and resizes positions.
- **Uncertainty.** The blend beat SPY in 61.50% of overlapping 252-session periods. The estimated annualized mean log-return gap was +2.42 percentage points with a [95% bootstrap interval](stocks/paired.csv) from −3.05 to +8.12. The interval includes zero. This log-return statistic differs from the 2.79-point difference in compounded annual returns. Neither estimate accounts for retrospective universe selection.

![Sixteen ETF strategies and reference funds](sectors.png)

## Earlier technical study replicated

The original single-stock rule beat buy-and-hold in **5 of 24 cases**, had smaller drawdowns in **13**, and trailed on return by **21.52 percentage points on average**. These cases overlap. The trailing year is fixed to 3 October 2025 through 2 October 2026. Updated adjusted prices can move individual figures slightly relative to the October export.

In 2022 the NVDA technical rule lost 13.02%, while holding NVDA lost 50.98%. In 2024–25 the technical rule gained 92.08% while holding NVDA gained 278.45%. Both examples use the original 20/50/200-day vote, with full entry or exit at the next open. Neither example uses portfolio risk stops, fundamentals or news.

![Reconstructed daily equity from historical NVDA and SPY quotes](nvda_2022.png)

[Underlying daily series](nvda_2022.csv) · [All 24 cases](replication.csv) · [Original October export](../../evaluation_results.md)

## Reproduction notes

- [Manifest](manifest.json) records the Yahoo Finance sample, download time, costs and hash. The full raw cache stays local. Run `python fund.py report --sample 067ec04699c847ad38a9ea2d6dc0a34c38cb21892ba5c463d0c6ed411e43fd93` on the original machine. A fresh download can differ after vendor adjustments or new sessions.
- [Stock equity curves](stocks/equity.csv) and [ETF equity curves](sectors/equity.csv) begin at the first trading close. Include the first day's change from $100,000 when calculating returns and drawdown. Positions are marked at the last close without forced liquidation. Cash earns zero. Taxes, borrowing, liquidity impact and financing are excluded. Adjusted historical units can differ from contemporaneous share counts.
- Annualization uses 252 trading days. Sharpe uses a zero risk-free rate. The paired circular block bootstrap resamples 21-session blocks of the log-return difference, 2,000 times with seed 42. The intervals are descriptive and sensitive to block length. They do not turn this retrospective study into a prospective trial.
- The blend averaged 78.74% exposure in the six-stock study. Less exposure can reduce drawdown. These comparisons do not isolate alpha at matched market risk. See the [engine specification](../../README.md) and [stock metrics](stocks/metrics.csv).
