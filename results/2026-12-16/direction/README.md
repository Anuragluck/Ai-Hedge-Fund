# Five-session direction check

The question is whether the next opening purchase would have a positive return by the fifth close after 5 bps per side each of slippage and commission. This study uses adjusted prices and ignores taxes. It evaluates probabilities independently of any trade sizing or LLM.

From 2014 through 16 December 2026 there are 651 non-overlapping holding periods for 28 instruments, or 18,228 scored outcomes. Stocks, ETFs and country funds share market shocks. INDA is a subset of the country group. The off-grid current preview is excluded. Observations are generated from the same cached series used by the risk study.

| Group | Historical positive rate | Raw accuracy | Calibrated accuracy | Baseline Brier | Calibrated Brier |
|---|---:|---:|---:|---:|---:|
| Six stocks | 52.82% | 51.05% | 49.05% | 0.24983 | 0.25275 |
| Sixteen ETFs | 50.06% | 50.59% | 49.19% | 0.25017 | 0.25212 |
| Six country funds | 49.41% | 51.36% | 48.59% | 0.25035 | 0.25290 |

The Brier score is mean squared probability error. Lower is better. The calibrated model failed to improve on the historical training prevalence in any group. The system withholds these directional calls. A good volatility forecast alone gives no reliable sign for the next price move.

Each calendar year, standardized logistic regression fits earlier observations of the 22 original securities. The previous year is reserved for fitting a sigmoid to held-out model scores. Training and calibration outcomes must have ended before the next partition. The six country ETFs are excluded from both fits. The baseline uses all completed pre-year training-universe labels. Accuracy uses a 0.5 threshold. The evidence check requires the upper bound of a paired 95% interval on the calibrated Brier difference to be negative. The bootstrap resamples 13 consecutive five-session periods in circular blocks 2,000 times, pairing assets on each date. This exploratory check cannot guarantee future skill.

Run `python direction.py` to produce an updated local report. [Scores](scores.csv) · [Probabilities and outcomes](predictions.csv) · [Source hashes](samples.json)
