# How much can a news model change?

The live manager uses score = 0.5 × trend + 0.3 × fundamentals + 0.2 × sentiment. Each input contributes a sign of −1, 0 or +1. Missing data contributes zero with an explicit flag. BUY begins at +0.30 and SELL at −0.30.

The challenge analyst keeps the first two inputs fixed and recalculates the proposal under every permitted news label, including a missing response. It compares the selected scenario with the original manager's proposal. A mismatch stops that symbol's review. No additional model request is needed.

| Trend | Fundamentals | Bearish news | Neutral or missing | Bullish news |
|---|---|---|---|---|
| Bearish | Overvalued | SELL | SELL | SELL |
| Bearish | Fair | SELL | SELL | SELL |
| Bearish | Undervalued | SELL | HOLD | HOLD |
| Neutral | Overvalued | SELL | SELL | HOLD |
| Neutral | Fair | HOLD | HOLD | HOLD |
| Neutral | Undervalued | HOLD | BUY | BUY |
| Bullish | Overvalued | HOLD | HOLD | BUY |
| Bullish | Fair | BUY | BUY | BUY |
| Bullish | Undervalued | BUY | BUY | BUY |

**News can change the proposal in four of nine complete trend–fundamental pairs.** A change from the most negative to most positive news changes the score by at most 0.40. The two action thresholds are 0.60 apart. As a result, news alone cannot directly reverse a BUY to SELL or vice versa when the other votes stay fixed. It can move a proposal to or from HOLD.

## Synthetic execution checks

We enumerated four states for each input including missing, five account conditions and two policies. The resulting **640 deterministic reviews** tested all-cash, drawdown stop, position cap, stop-loss and a small holding. Each proposed order went through the actual paper risk and accounting functions. The tests check cash reconciliation, inventory, no re-entry on a stop, the drawdown restriction and the optional stability rule.

| Policy | Reviews | Approved buys | Executed sells | Failed checks of the simulator's invariants |
|---|---:|---:|---:|---:|
| Standard scoring | 320 | 38 | 102 | 0 |
| Require BUY under all news labels | 320 | 24 | 102 | 0 |

The additional filter removed 14 news-sensitive entries while retaining every exit in the paired scenarios. It can also forgo good entries. This is a property of the chosen inputs and rules. It provides no evidence of higher returns, lower real-world error rates or immunity to misinformation. The test enumerates label outcomes, without sending prompts to an LLM.

The default remains unchanged. Use `python main.py --scan AAPL,MSFT,NVDA --stable-buys` to preview the extra check. The forward log stores the original proposal separately from the risk review. Run `python -m experiments.decision_audit` to recreate the [scenario results](decision_audit.csv).
