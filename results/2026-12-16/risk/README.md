# Can better risk forecasts improve a portfolio?

**A neural network reduced next-month volatility forecast error by 18.5% on six ETFs excluded from training. A simpler 21-day rule produced the smallest drawdown on the original six-stock portfolio.** Those findings answer different questions. The first measures predictive accuracy. The second measures how a particular allocation policy performed.

## The prediction test

January 2014 through November 2026 gives 155 complete months, 28 securities, and **4,340 individual forecasts per method**. Each forecast estimates next month's annualized standard deviation of daily returns. Mean absolute error (MAE) is in annualized percentage points. Lower values are better. December 2026 was incomplete and excluded from scoring.

| Evaluation set | Observations | 21 days | 63 days | Ridge | Neural | Neural error reduction vs 21 days |
|---|---:|---:|---:|---:|---:|---:|
| Six stocks | 930 | 9.04 | 8.67 | 7.58 | 7.56 | 16.4% |
| Sixteen ETFs | 2,480 | 5.11 | 5.06 | 4.30 | 4.30 | 15.9% |
| Six country ETFs excluded from fitting | 930 | 6.58 | 6.35 | 5.38 | 5.36 | 18.5% |
| India ETF alone, included above | 155 | 5.69 | 5.85 | 4.76 | 4.73 | 16.9% |

![Country ETF forecast performance and uncertainty](transfer.png)

The neural estimate improved over the 21-day estimator in **all six** country ETFs. The difference in mean absolute error across these ETFs was −1.22 points (95% paired block-bootstrap interval −1.93 to −0.73). For [INDA](https://www.ishares.com/us/products/239659/ishares-msci-india-etf-inda), the difference was −0.96 points (−1.95 to −0.28). This measures a US-listed India equity ETF in dollars. It does not test domestic Indian execution or a rupee-denominated index.

The neural model's advantage over ridge was only 0.023 points on the country panel. A secondary paired comparison gave an interval of −0.144 to +0.069 points for neural minus ridge. The evidence supports using more than one volatility horizon. It does not establish that neural networks are essential. On the original stocks, the neural model underestimated realized volatility by 3.03 points on average. Forecast errors during shocks still matter.

## The allocation test

All rows start with $100,000 on 2 January 2014 and end on 16 December 2026. The new study uses a common start for the international panel. The [earlier study](../README.md) starts in 2013. Compare strategies within the same period.

| Portfolio | Annualized return | Volatility | Sharpe | Maximum drawdown |
|---|---:|---:|---:|---:|
| Six stocks equally weighted | 25.06% | 19.93% | 1.22 | −34.34% |
| Same stocks, 80% invested | 19.95% | 15.84% | 1.23 | −28.08% |
| 21-day risk estimate | 21.15% | 15.03% | 1.35 | −22.36% |
| 63-day risk estimate | 19.56% | 15.58% | 1.22 | −27.74% |
| Ridge risk estimate | 21.16% | 16.27% | 1.26 | −26.75% |
| Neural risk estimate | 21.13% | 16.28% | 1.26 | −26.29% |
| Previous momentum and ridge blend | 16.30% | 15.12% | 1.07 | −24.32% |
| SPY | 12.66% | 17.20% | 0.78 | −33.70% |
| QQQ | 17.52% | 21.64% | 0.85 | −35.12% |
| AOR | 6.71% | 10.32% | 0.74 | −22.95% |

![Portfolio drawdowns through the full period](drawdowns.png)

**The 21-day rule gave up 3.91 percentage points of annualized growth relative to full investment while reducing peak-to-trough loss by 11.98 points.** It averaged 85.92% exposure. A constant target equal to that observed average earned 21.46% with a 29.96% maximum drawdown. This hindsight comparison suggests a timing benefit for drawdown in this sample. It is unavailable in advance and cannot serve as a live benchmark.

### Where the result weakens

- Excluding NVDA from the portfolio lowered the 21-day result to 15.13% and the neural result to 15.12%, both below QQQ. This is a composition check. The pooled forecasting models still trained on prior NVDA observations.
- At 25 bps one-way costs, the six-stock 21-day strategy earned 20.86% and the neural portfolio earned 20.90%. At 10 bps, the former led by only 0.02 points.
- Using the six country funds, neural targeting returned 4.96% versus 7.16% for monthly equal weighting. On INDA alone it earned 4.03% versus 7.24%. More accurate volatility forecasts did not generate a reliable return advantage.
- The stocks and funds were selected retrospectively and share market exposures. The 4,340 outcomes are correlated. Intervals summarize sampling variation conditional on this design, with no correction for multiple comparisons. No portfolio result measures the contribution of Groq, news or accounting fundamentals.

## Reproducible design

[Study protocol](../../../experiments/protocol.md) · [Analyst code](../../../agents/volatility.py) · [Data hashes and versions](sources.json)

1. Fit only on historical observations from the original six stocks and sixteen ETFs. Exclude INDA, EWJ, EWU, EWG, EWZ and EWT from training and scaling. All instruments trade on a common US calendar. A transfer test across securities does not eliminate exposure to shared market events.
2. Each January, refit using data available by the previous December close. Inputs are log volatility over 5, 21, 63 and 252 sessions, a 21-session return and distance below the 252-session high. The target is log annualized volatility over the following calendar month. The latest month is unscored until the next month begins.
3. Standardize using training observations only. Ridge uses penalty 10. The neural model averages log predictions from three networks with 16 and 8 hidden units, tanh activation, Adam, L2 penalty 1 and seeds 7, 29 and 101. Exponentiation returns the estimate to volatility units. Both models run locally.
4. For inference, pair each model with the trailing 21-session estimator on the same observations. Average errors across symbols each month and resample circular six-month blocks 5,000 times, seed 42. Use the 2.5th and 97.5th percentiles.
5. Combine each forecast with trailing 63-session correlations. Scale an equal-weight basket by the smaller of 1 and 15% divided by estimated basket volatility. Monthly targets use the preceding close. Whole units are determined at the simulated next open. Each order costs 5 bps commission plus 5 bps slippage. Cash earns zero. Risk estimates can miss jumps and the target may be exceeded. These experimental portfolios are separate from the paper account's position limits.

Run `python risk_lab.py live` for the current month and `python risk_lab.py report` to refit and evaluate on the latest available sample. Run `python -m experiments.evidence` to regenerate the archived figures and the neural-versus-ridge diagnostic from the stored forecasts without any network requests. Run `python -m unittest discover -s tests` to check chronology, forecast accuracy and portfolio accounting.

[Monthly forecasts](forecasts.csv) · [Forecast scores](accuracy.csv) · [Country details](country_errors.csv) · [Portfolio and stress results](portfolios.csv)

Daily simulated equity for [stocks](Stocks_equity.csv), [ETFs](ETFs_equity.csv), [country funds](Countries_equity.csv), [INDA](India_equity.csv) and [stocks excluding NVDA](ExNVDA_equity.csv).
