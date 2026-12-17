# Exploratory data analysis | Original six-stock study

## Do the stocks carry similar risk?

The sample contains **1,192 distinct trading sessions** from 3 January 2022 to 2 October 2026 for each stock and SPY. Daily percentage returns use adjusted close divided by the prior close minus one. The prior close for the first observation is from 2021. Daily observations enter once even when the original evaluation windows overlap. All series passed the common US calendar, missing-value and positive-price checks.

| Symbol | Daily SD | Annualized volatility | Mean return on worst 5% of days | Correlation with SPY |
|---|---:|---:|---:|---:|
| AAPL | 1.78% | 28.24% | −4.01% | 0.72 |
| MSFT | 1.79% | 28.45% | −3.85% | 0.69 |
| NVDA | 3.26% | 51.68% | −6.71% | 0.71 |
| JPM | 1.55% | 24.58% | −3.64% | 0.62 |
| XOM | 1.68% | 26.66% | −3.82% | 0.24 |
| JNJ | 1.12% | 17.75% | −2.34% | 0.15 |
| SPY | 1.09% | 17.32% | −2.49% | 1.00 |

NVDA exhibited nearly three times JNJ's annualized volatility. The worst 5% of days averaged a 6.71% loss for NVDA. Equal dollar positions therefore carried very different downside risk. The 63-session volatility series also shows that the risk of holding one stock changed over time. This motivates testing volatility forecasts and variable exposure.

![Return correlations and volatility](market.png)

MSFT and NVDA had a daily return correlation of 0.56. The NVDA–JNJ correlation was −0.12. Neither the stock cases nor the overlapping windows provide independent repetitions. The sample includes successful companies selected retrospectively. Extreme moves are retained. All seven series show positive excess kurtosis.

## Did exits protect capital consistently?

![Total return gap and maximum drawdown by stock and window](windows.png)

In 2022 the technical rule reduced peak-to-trough losses in all six stocks and beat holding in four. **Outside 2022 it reduced drawdown in only 7 of 18 cases and beat holding in just 1 of 18.** In 2024–25 it trailed holding for all six stocks. NVDA alone lagged by 186.37 percentage points during that two-year window. Across all windows the median return gap was −13.64 points and the median drawdown improvement was just 0.38 points.

## Did trading costs explain the gap?

We replayed every case twice with the same signals, entry dates, opening prices and whole-unit sizing. The first comparison charged each strategy 5 bps commission plus 5 bps slippage per order. The second set both costs to zero on both sides. The average gap to holding narrowed from **−21.52 to −19.56 percentage points**. The difference, 1.97 points using unrounded means, includes the effects of compounding and share rounding. Removing costs leaves most of the gap unexplained.

The account held shares on 62.88% of sessions on average across cases. This describes exposure. It does not isolate the causal contribution of delayed exits or missed recoveries. The four windows differ in length. These are unweighted case averages of cumulative percentage-point differences, not annualized returns. Only the trend vote was simulated. Portfolio limits and LLM signals did not produce these outcomes.

[Distributions and tails](distribution.csv) · [Correlations](correlation.csv) · [Rolling volatility](volatility.csv) · [Paired cost and drawdown calculations](case_diagnostics.csv) · [Original cases](../replication.csv)

Run `python explore.py` with the [archived snapshot](../manifest.json) cached locally. Volatility is sample standard deviation multiplied by the square root of 252. Tail means use observations at or below the empirical fifth percentile. The sample is descriptive and was not used to choose neural hyperparameters.
