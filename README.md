# AI Hedge Fund

A local Python research system for US stocks and ETFs. It runs a multi-agent stock review, monitors timestamped market data, and tests a monthly portfolio model against fund benchmarks. All transactions are simulated. There is no broker connection.

**[Read the December 2026 results](results/2026-12-16/README.md)** · [Exploratory analysis](results/2026-12-16/eda/README.md) · [Original technical study](evaluation_results.md) · [Model](agents/allocation.py) · [Execution](agents/simulator.py)

The six-stock blend earned **16.58% annualized** against **13.79% for SPY** in a retrospective 2013–2026 simulation. The same blend earned **5.52%** on 16 ETFs. Equal weighting the six stocks earned **25.20%**. The live news analyst was excluded from these historical tests.

![Six-stock portfolio results](results/2026-12-16/stocks.png)

## Run locally

Use Python 3.12 or newer. This project was tested on Windows with Python 3.14. From a fresh checkout in PowerShell, run the following. Skip the first line if the project already has a virtual environment.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py --scan AAPL,MSFT,NVDA --quotes --no-llm
python fund.py live --quotes
```

If script activation is disabled, replace `python` with `.\.venv\Scripts\python.exe`. Run from the project root so the original account and audit paths resolve correctly.

| Command | What it does |
|---|---|
| `python -m agents.quotes NVDA MSFT SPY --watch` | Polls one-minute bars every 60 seconds. Ctrl+C stops it. Omit `--watch` for one reading. |
| `python main.py --scan AAPL,NVDA --quotes` | Runs the analysts and previews risk checks with a fresh hypothetical $100,000 account. Writes only the separate scan log. |
| `python main.py` | Opens the original paper account. Review proposed orders and type `APPLY` to book them. Portfolio resets and deposits are separate menu actions. |
| `python fund.py live --universe stocks` | Replays the monthly strategy through the latest completed close and shows simulated positions, cash, equity and drawdown. |
| `python fund.py report` | Evaluates both universes, model variants, fund benchmarks, sensitivity tests and the original 24 cases. Saves CSV, SVG and PNG files under `local_runs/<sample hash>/`. |
| `python forward.py --sessions 5` | Measures subsequent stock and SPY moves for actual logged scans. Add `--paper` to use the original paper log. |
| `python -m agents.audit` | Verifies the integrity of both local audit logs. |
| `python backtest.py` | Runs the original single-stock technical rule on custom dates. |
| `python evaluate.py` | Reruns the rolling technical study and replaces `evaluation_results.md`. |
| `python -m unittest discover -s tests -v` | Runs local regression tests with no API key or market download. |

### Free data and optional AI

The portfolio model uses NumPy and pandas locally. Yahoo Finance data is requested through yfinance. No subscription, paid data feed or hosted model is needed for portfolio research, monitoring or rules-only scans.

For news sentiment and explanations, supply `GROQ_API_KEY` through the environment using a [Groq free-plan account](https://console.groq.com/docs/rate-limits). The existing model is `openai/gpt-oss-20b`. A scan makes up to two model requests per ticker using public market observations and headlines. Provider quotas and account billing apply. The app does not check the account plan. Use `--no-llm` to prevent calls even if a key exists. No automatic upgrade or paid fallback is configured. Without a usable response, the missing vote contributes zero and the explanation uses a rule template.

### Timing and reliability

- The quote monitor displays the provider timestamp, change from the regular-session open and an approximate volume-weighted price using one-minute typical prices. The feed may be delayed or incomplete. Intraday observations never enter the daily model.
- Daily scans use the latest NYSE session that closed at least 20 minutes ago. The calendar includes holidays and short days. Missing sessions, stale prices, duplicates and invalid values stop analysis of the affected symbol. This assumes USD securities on a common US calendar with at least a year of trading history.
- The fund engine checks all 25 series, caches validated snapshots by SHA-256 under `.research-cache/fund` and refreshes on a new completed session. Add `--refresh` for a fresh download. The first run requires network access. A frozen report uses `python fund.py report --sample <sha256>` when that sample exists locally.
- The live fund view shows drift since the last monthly rebalance. It is a replay from a fixed start date, separate from the interactive paper account. The underlying price history can be revised by the provider.

## How the two engines work

### Live stock review

LangGraph starts technical, fundamental, sentiment and risk analysts in parallel once daily prices pass validation. The manager waits for all four. A stock's score is **0.50 × technical + 0.30 × fundamental + 0.20 × sentiment**. Positive and negative votes are +1 and −1. Neutral or missing votes are zero. Scores of at least +0.30 produce BUY and scores of at most −0.30 produce SELL. All other scores produce HOLD.

The technical vote compares the latest close with its 20-, 50- and 200-session averages using a ±0.5% band. The fundamental vote uses coarse trailing P/E and debt-to-equity thresholds that can be misleading across sectors. Groq classifies up to eight headlines. If the primary news request fails, the system tries ticker-matched Yahoo search results. Python owns scoring, order sizing and execution. The risk analyst reports momentum, volatility, average loss in the worst 5% of daily returns and current drawdown without changing the voting weights.

The paper account reviews stop exits at −5% from cost, blocks new buys at a 15% drawdown, caps new exposure at 10% per name and 80% overall, and reserves 5% cash. These controls run on demand. The simulated fill uses the latest completed close plus adverse slippage. A scan can include information published after that close. Use the forward evaluator for decisions that must precede their observation window.

### Monthly walk-forward portfolio

1. Form the original six-stock universe and a separate 16-ETF universe defined in [market.py](agents/market.py). Compute cross-sectional ranks of 21-, 63- and 126-session returns, 252-session momentum excluding the last 21 sessions, distance from the 200-day average, 63-day volatility and distance from the 252-day high.
2. At each month-end, fit ridge regression with penalty 10 on expanding monthly observations. The target is next-month close-to-close return minus the universe mean. Only months whose outcomes are known at the signal close enter the fit. At least 36 completed training months are required.
3. Average the model rank with the rank of a momentum composite built from the quarter, half-year and year-ex-last-month features. Keep up to four leaders above their 200-day average with a positive six-month return.
4. Size by inverse 63-day volatility with a 5% volatility floor. Cap the target at 30% per asset and 98% invested. Scale exposure down when estimated annual portfolio volatility exceeds 15%. Residual capital stays in cash. Limits apply at rebalance and can drift afterward.
5. Convert predetermined weights to whole units at the next simulated opening auction. Sell before buying. Apply five basis points each of adverse slippage and commission per side. Mark holdings daily. Compare with momentum only, ridge only, monthly equal weighting and buying SPY, QQQ or AOR once.

Historical results use adjusted prices and reconstructed units. The universe is retrospective, parameters are judgment calls, and out-of-sample performance remains uncertain. See [results and robustness checks](results/2026-12-16/README.md).

## Audit and forward evaluation

Use one writer per account. New records include a hash of the prior file and a checksum of the new record. The verifier accepts a legacy prefix. Save the reported digest separately to detect truncation or a complete rewrite. This is a local integrity check without an external trust anchor. Portfolio and log writes are separate operations. Inspect both if a write fails.

The forward evaluator takes the first logged decision per symbol and next available open. It waits for a strictly later opening timestamp, then measures gross stock and SPY moves through the close of session 1, 5, 20 or 63. Pending observations stay visible. HOLD and SELL describe the original decision. Reported moves are underlying market returns, with no synthetic short positions. Overlapping observations are dependent.

Keep API keys, `portfolio.json`, `audit_log.jsonl`, raw market data, and `local_runs/` private. Audit files can contain raw model responses and account holdings.

## Acknowledgement

Inspired by [Virat's AI Hedge Fund](https://github.com/virattt/ai-hedge-fund), especially the separation of analyst roles, paper reviews and historical evaluation. This repository implements its own scoring, risk controls and walk-forward research. For education and research only.
