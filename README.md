# AI Hedge Fund

**Autonomous Multi-Agent AI Hedge Fund: Market Intelligence Orchestration with Risk-Constrained Execution and Portfolio Management.**

A local Python research system for US-listed stocks and ETFs. LangGraph coordinates a stock review, a news sensitivity check and deterministic order controls. A separate walk-forward engine evaluates risk forecasts and portfolio decisions. All transactions are simulated. There is no broker connection.

[Exploratory analysis](results/2026-12-16/eda/README.md) · [Risk forecasts and backtests](results/2026-12-16/risk/README.md) · [Decision audit](results/decision_audit.md) · [Earlier portfolio experiment](results/2026-12-16/README.md)

## Reliability study and paper forecasts

The [prior-close execution study](results/2026-12-16/rotation/README.md) evaluates the stock ensemble and a sector strategy against nine ETF controls. The forecast filter approved zero sector tilts. Its 14.99% annualized return came from the rebalanced SPY/QQQ portfolio. A passive 50/50 start earned 15.28%.

After [local setup](#run-locally), run `python rotation.py --refresh` for a free end-of-day ETF study. Use `python rotation.py --record` after the US close plus 20 minutes and before the next open to record paper predictions and score past predictions as they mature. It never submits orders. See the study for snapshot requirements, abstentions and limitations.

## Monthly stock selection study

The [changing Dow cohort report](results/2026-12-16/tournament/README.md) follows 40 distinct companies over 156 monthly decisions from January 2014 through December 2026. The best observed strategy, a technical and machine learning ensemble, earned **12.54% annualized after costs** versus 7.98% for the previous rules on the same universe, 12.66% for SPY and 17.52% for QQQ. Its worst drawdown was 34.11%. The combined risk-managed model earned 7.31% with a 19.88% drawdown. Historical selection and wide confidence intervals limit what these comparisons establish.

![Simulated portfolio values and monthly drawdowns](results/2026-12-16/tournament/comparison.png)

After the [local setup](#run-locally), use these commands from the project root. Public price and filing downloads require internet access. The study uses CPU models and requires no API key or paid service.

```powershell
python -m agents.filings
python tournament.py --refresh
python -m agents.study_chart local_runs/tournament
python tournament.py --review --strategy Ensemble
```

Use `python tournament.py` to rerun from the local cache. Use `--refresh --review` to refresh prices before a paper review. The review shows replayed holdings through the last completed US close, or the next open's proposed weights when a rebalance is due. It refuses stale prices. The SEC archive is pinned for research and will age. Missing or expired filing signals contribute zero. Use `--prices-only` for an explicit price-only experiment and `--output` to keep runs separate. A price-only run changes the combined strategy.

This research path is separate from the LangGraph account and named paper funds. It never submits orders or changes their balances. The [published daily results](results/2026-12-16/tournament/returns.csv) allow offline verification. New downloads can revise history.

## Reliability and operating controls

- [Direction study](results/2026-12-16/direction/README.md) covers 18,228 non-overlapping five-session outcomes across 28 symbols with common market dates. No calibrated group beat the historical baseline. The research CLI withholds unsupported calls and never submits orders.
- [Volatility ranges](results/2026-12-16/risk/coverage.csv) covered 81.72% of 3,332 scored outcomes after a 36-month warmup. Each range uses the 30th smallest absolute log error from the last 36 completed forecasts of that instrument. It multiplies and divides the neural estimate by the exponential of that error. Average width was 16.63 annualized volatility points. Per-symbol coverage ranged from 75.63% to 85.71%. These are empirical ranges, without a guarantee of future coverage.
- The [named paper engine](paper.py) uses the same session function for replay and paper accounts. SQLite keeps each fund's approved sessions, simulated balances and halt history in a local database. The original interactive stock-review account remains separate.

### Run a named paper fund

```powershell
python paper.py create study --universe etfs --mix risk21=0.5,trend=0.25,inverse_vol=0.25
python paper.py backtest study --start 2014-01-01
python paper.py preview study
python paper.py status study
```

Funds start at the latest completed US close. Preview becomes available after the next completed session. Review the proposed fills, then use `python paper.py apply study --approve TOKEN` with the exact token printed by preview. The token covers the account, preceding hash, prices, weights and fills. Reusing it is a no-op. Repeat for each missed session. An expired preview requires another review. This is a historical opening-fill simulation with human approval after the session. No real orders are sent.

Choose `stocks` or `etfs`. Available strategies are `equal`, `risk21`, `trend`, `inverse_vol` and `momentum`. Their positive budget shares must sum to one. They combine before whole-unit sizing, with default target caps of 10% per name and 80% overall. Six stocks therefore permit at most 60% invested at rebalance. Unallocated capital remains cash. The first available session and subsequent month changes trigger rebalancing. The caps can drift between dates. Register additional strategies in [strategies.py](agents/strategies.py). The published uncapped research experiments use their own mandates.

Use `python paper.py list` to view funds and `python paper.py history study` for session records. The commands `halt` and `resume` stop and restart a fund. A failed transaction rolls back and halts that fund. Before resuming, inspect `status` and `history`. The `repair` command can rebuild a divergent simulated balance from verified fills. It refuses a broken ledger chain. Keep backups of `local_runs/paper.sqlite3` while the application is closed. A local hash chain cannot prevent a complete rewrite. No background scheduler is installed.

## Where does machine learning help?

Across 155 completed months, a neural network reduced volatility forecast error by **18.5%** relative to a trailing 21-day estimate on six country ETFs excluded from training. Ridge regression came within 0.023 percentage points of the neural model's mean absolute error. In the six-stock portfolio, the simpler 21-day method produced a smaller drawdown.

![Forecast performance on six country ETFs and paired uncertainty intervals](results/2026-12-16/risk/transfer.png)

| Research question | Experiment | Result |
|---|---|---|
| Did the original technical vote reduce drawdown? | [24 matched cases](results/2026-12-16/eda/README.md) | It did in all six cases in 2022 and seven of eighteen cases outside 2022. |
| Did the risk models generalize? | [4,340 monthly forecasts per method](results/2026-12-16/risk/accuracy.csv) | The neural model improved on 21-day estimates for each held-out ETF, including a 16.9% error reduction on INDA. |
| Did better forecasts imply better portfolios? | [January 2014 to December 2026 simulation](results/2026-12-16/risk/README.md) | The six-stock neural allocation returned 21.13% annualized with a 26.29% drawdown. The 21-day model returned 21.15% with a 22.36% drawdown. Equal weighting earned 25.06% with a 34.34% drawdown. |
| Can the language model reverse an order? | [640 synthetic reviews](results/decision_audit.md) | Changing only the news label can move a decision to or from HOLD. It cannot switch directly between BUY and SELL at the configured weights. |

Selections are retrospective and test outcomes are correlated. The news analyst is excluded from historical returns. Use the forward evaluator for actual recorded proposals.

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
| `python direction.py` | Scores walk-forward probabilities after costs and applies the historical evidence check. |
| `python risk_lab.py live` | Trains local ridge and neural risk models. Shows the current month's forecasts, latest realized volatility and model disagreement across 28 securities. |
| `python risk_lab.py report` | Replays forecasts, held-out assets, monthly allocation decisions, cost stress and exposure controls. Writes results under `local_runs/<sample hash>/risk/`. |
| `python main.py --scan NVDA --stable-buys --no-llm` | Tests whether a BUY survives every possible sentiment label, with no hosted model calls. |
| `python -m experiments.decision_audit` | Recreates 640 synthetic reviews and checks inventory, cash and stop behavior. |
| `python -m experiments.evidence` | Regenerates the archived risk figures and paired model diagnostic directly from the committed forecasts. |
| `python explore.py` | Recreates the original EDA from the pinned local data cache. On another machine, use `--current` for an updated source snapshot over the same dates. |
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

For optional local inference, set `$env:HEDGE_FUND_LOCAL_MODEL` to the name of an already installed local Ollama model. The client uses structured JSON on 127.0.0.1 port 11434. This setting takes priority over Groq. Failure uses the rule fallback. No model weights are automatically downloaded. The `--no-llm` flag disables both providers.

For news sentiment and explanations, supply `GROQ_API_KEY` through the environment using a [Groq free-plan account](https://console.groq.com/docs/rate-limits). The existing model is `openai/gpt-oss-20b`. A scan makes up to two model requests per ticker using public market observations and headlines. Provider quotas and account billing apply. The app does not check the account plan. Use `--no-llm` to prevent calls even if a key exists. No automatic upgrade or paid fallback is configured. Without a usable response, the missing vote contributes zero and the explanation uses a rule template.

### Timing and reliability

- The quote monitor displays the provider timestamp, change from the regular-session open and an approximate volume-weighted price using one-minute typical prices. The feed may be delayed or incomplete. Intraday observations never enter the daily model.
- Daily scans use the latest NYSE session that closed at least 20 minutes ago. The calendar includes holidays and short days. Missing sessions, stale prices, duplicates and invalid values stop analysis of the affected symbol. This assumes USD securities on a common US calendar with at least a year of trading history.
- The fund engine checks all 25 series, caches validated snapshots by SHA-256 under `.research-cache/fund` and refreshes on a new completed session. Add `--refresh` for a fresh download. The first run requires network access. A frozen report uses `python fund.py report --sample <sha256>` when that sample exists locally.
- The live fund view shows drift since the last monthly rebalance. It is a replay from a fixed start date, separate from the interactive paper account. The underlying price history can be revised by the provider.

## How the engines work

### Live stock review

LangGraph starts technical, fundamental, sentiment and risk analysts in parallel once daily prices pass validation. The manager waits for all four. A stock's score is **0.50 × technical + 0.30 × fundamental + 0.20 × sentiment**. Positive and negative votes are +1 and −1. Neutral or missing votes are zero. Scores of at least +0.30 produce BUY and scores of at most −0.30 produce SELL. All other scores produce HOLD.

The technical vote compares the latest close with its 20-, 50- and 200-session averages using a ±0.5% band. The fundamental vote uses coarse trailing P/E and debt-to-equity thresholds that can be misleading across sectors. Groq classifies up to eight headlines. If the primary news request fails, the system tries ticker-matched Yahoo search results. Python owns scoring, order sizing and execution. The risk analyst reports momentum, volatility, average loss in the worst 5% of daily returns and current drawdown without changing the voting weights.

The challenge analyst repeats the decision with bearish, neutral, bullish and missing sentiment. It records the full score range and flags proposals that depend on news. The optional `--stable-buys` rule blocks new entries when any of those scenarios would change the BUY proposal. Existing exit and stop rules remain active.

The paper account reviews stop exits at −5% from cost, blocks new buys at a 15% drawdown, caps new exposure at 10% per name and 80% overall, and reserves 5% cash. These controls run on demand. The simulated fill uses the latest completed close plus adverse slippage. A scan can include information published after that close. Use the forward evaluator for decisions that must precede their observation window.

### Volatility forecasts and exposure

The [risk experiment](experiments/protocol.md) trains on expanding histories of 22 securities and keeps six additional ETFs outside all model fits. It predicts monthly volatility from six lagged features. The [risk analysts](agents/volatility.py) compare trailing estimates, ridge regression and three small neural networks trained locally. The allocation uses a 15% annual volatility target and caps total exposure at 100%. See the [method, sensitivity checks and full results](results/2026-12-16/risk/README.md).

### Original monthly walk-forward portfolio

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

## Research scope

This project is for education and research. All reported portfolio returns come from simulations. No real orders are placed.
