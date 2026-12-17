import argparse
import copy
import math
import os
import re
from datetime import datetime, timezone
from uuid import uuid4

from agents import config
from agents.audit import SCAN_FILE, append_audit_record, verify
from agents.market import last_session
from agents.data_fetcher import fetch_latest_prices
from agents.graph import app
from agents.portfolio_state import (apply_orders, load_portfolio, new_portfolio,
                                    portfolio_equity, save_portfolio)
from agents.risk_manager import print_review, review_trades

PORTFOLIO_FILE = "portfolio.json"
CONFIG_KEYS = ("MAX_POSITION_PCT", "MAX_TOTAL_EXPOSURE_PCT", "MIN_CASH_PCT", "STOP_LOSS_PCT",
               "MAX_DRAWDOWN_PCT", "FEE_BPS", "SLIPPAGE_BPS", "WEIGHTS", "BUY_THRESHOLD",
               "SELL_THRESHOLD", "LLM_MODEL")


def ask_float(prompt, default, minimum):
    while True:
        raw = input(prompt).strip()
        if not raw:
            return default
        try:
            value = float(raw.replace(",", ""))
            if math.isfinite(value) and value >= minimum:
                return value
        except ValueError:
            pass
        print(f"Please enter a number >= {minimum}.")


def get_portfolio_for_this_run():
    if not os.path.exists(PORTFOLIO_FILE):
        capital = ask_float("Enter starting capital in USD (default 100000): ", 100_000, 1)
        portfolio = new_portfolio(capital)
        save_portfolio(portfolio)
        print(f"[Portfolio] Starting fresh with ${capital:,.2f}")
        return portfolio

    choice = input(
        "\nExisting portfolio found. What would you like to do?\n"
        "  [1] Continue with existing portfolio\n"
        "  [2] Start completely fresh (wipes current holdings/cash)\n"
        "  [3] Add more capital to existing portfolio\n"
        "Choice (default 1): "
    ).strip()

    portfolio = load_portfolio(lambda: 100_000)

    if choice == "2":
        capital = ask_float("Enter starting capital in USD (default 100000): ", 100_000, 1)
        portfolio = new_portfolio(capital)
        save_portfolio(portfolio)
        print(f"[Portfolio] Reset. Starting fresh with ${capital:,.2f}")
    elif choice == "3":
        added = ask_float("How much additional capital to add? $", 0, 0)
        portfolio["cash"] += added
        portfolio["peak_equity"] += added     # a deposit is not a gain
        save_portfolio(portfolio)
        print(f"[Portfolio] Added ${added:,.2f}. New cash balance: ${portfolio['cash']:,.2f}")
    else:
        print(f"[Portfolio] Continuing with ${portfolio['cash']:,.2f} cash, "
              f"{len(portfolio['holdings'])} position(s)")
    return portfolio


def parse_symbols(raw):
    symbols = list(dict.fromkeys(t.strip().upper() for t in raw.split(",") if t.strip()))
    if not symbols or any(not re.fullmatch(r"[A-Z][A-Z0-9-]{0,9}", s) for s in symbols):
        raise ValueError("Use comma-separated USD stock or ETF tickers such as AAPL,MSFT,BRK-B")
    return symbols


def run():
    parser = argparse.ArgumentParser(description="Multi-agent US equity analysis and paper trading")
    parser.add_argument("--scan", type=parse_symbols, help="Analyze symbols without touching your portfolio")
    parser.add_argument("--quotes", action="store_true", help="Also show timestamped intraday observations")
    parser.add_argument("--no-llm", action="store_true", help="Disable Groq even if a key is set")
    parser.add_argument("--stable-buys", action="store_true",
                        help="Require a proposed BUY to survive all news labels, including missing news")
    args = parser.parse_args()
    if args.no_llm:
        os.environ["HEDGE_FUND_NO_LLM"] = "1"
    print("AI Hedge Fund | simulated trades only\n")

    if args.scan:
        watchlist = args.scan
        portfolio = new_portfolio(100_000)
        print("Read-only scan | hypothetical USD 100,000 account")
    else:
        verify()
        portfolio = get_portfolio_for_this_run()
        raw = input("\nEnter US tickers, comma-separated (default AAPL,MSFT,NVDA): ").strip()
        watchlist = parse_symbols(raw or "AAPL,MSFT,NVDA")
    portfolio_before = copy.deepcopy(portfolio)
    as_of = last_session()

    run_id = str(uuid4())
    print(f"\nWatchlist: {watchlist}")
    print(f"Available cash: ${portfolio['cash']:,.2f}\n")

    decisions, prices, analysis, errors = {}, {}, {}, {}

    for ticker in watchlist:
        print(f"\n===== Processing {ticker} =====")
        try:
            state = app.invoke({"ticker": ticker})
        except Exception as e:
            errors[ticker] = f"{type(e).__name__}: {e}"
            print(f"[Main] Skipping {ticker}: {errors[ticker]}")
            continue

        price = float(state["raw_data"]["Close"].iloc[-1])
        decision = dict(state["portfolio_decision"])
        decision["current_price"] = price
        challenge = state["challenge"]
        decision["challenge"] = challenge
        print(f"[Challenge] Score range {challenge['min_score']:+.2f} to {challenge['max_score']:+.2f} | "
              f"without news {challenge['actions']['N/A']} | sensitive to news: {challenge['sensitive']}")
        decisions[ticker] = decision
        prices[ticker] = price
        risk = state["risk_snapshot"]
        print(f"[Risk analyst] 63d return {risk['momentum_63d_pct']:+.2f}% | "
              f"annual vol {risk['annual_volatility_63d_pct']:.2f}% | "
              f"1d ES95 {risk['historical_es95_1d_pct']:.2f}% | drawdown {risk['drawdown_pct']:.2f}%")
        analysis[ticker] = {
            "risk": risk,
            "market_data_as_of": str(state["raw_data"].index[-1]),
            "current_price": price,
            "technical": {"signal": state.get("technical_signal"), "detail": state.get("technical_detail")},
            "fundamental": {"signal": state.get("fundamental_signal"), "detail": state.get("fundamental_detail")},
            "sentiment": {"signal": state.get("sentiment_signal"), "detail": state.get("sentiment_detail"),
                          "headlines": state.get("sentiment_headlines"), "llm": state.get("sentiment_llm")},
            "decision": decision,
        }

    if not decisions:
        raise SystemExit("All tickers failed. No orders generated.")
    if args.quotes:
        from agents.quotes import show_quotes
        show_quotes(watchlist)
    missing = [t for t in portfolio["holdings"] if t not in prices]
    if missing:
        print(f"\n[Prices] Fetching latest prices for holdings outside this watchlist: {missing}")
        prices.update(fetch_latest_prices(missing))

    if as_of != last_session():
        raise SystemExit("A new session is available. Please rescan.")
    print("\n--- RISK REVIEW ---")
    orders, summary = review_trades(portfolio, decisions, prices, stable_buys=args.stable_buys)
    print_review(orders, summary)

    execute = False
    if not args.scan and any(o["approved"] for o in orders):
        execute = input("Type APPLY to book these simulated orders, or Enter to decline: ").strip() == "APPLY"
    if not args.scan:
        if as_of != last_session() or load_portfolio(lambda: 100_000) != portfolio_before:
            raise SystemExit("The portfolio or session changed during review. Please rescan.")
        portfolio = apply_orders(portfolio, orders if execute else [], prices, run_id=run_id)
        save_portfolio(portfolio)

    try:
        append_audit_record({
            "mode": "scan" if args.scan else "paper",
            "execution_confirmed": execute,
            "stable_buys": args.stable_buys,
            "run_id": run_id,
            "run_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "config": {k: getattr(config, k) for k in CONFIG_KEYS},
            "watchlist": watchlist,
            "errors": errors,
            "prices": prices,
            "analysis": analysis,
            "risk_review": {"orders": orders, "summary": summary},
            "portfolio_before": portfolio_before,
            "portfolio_after": portfolio,
        }, path=SCAN_FILE if args.scan else "audit_log.jsonl")
    except OSError as e:
        raise SystemExit(f"[Audit] Could not write record. Check portfolio before retrying. {e}")

    if args.scan:
        print(f"\nReview only. No portfolio changes. Run {run_id} saved in {SCAN_FILE}")
        return

    equity = portfolio_equity(portfolio, prices)
    print(f"\nCash: ${portfolio['cash']:,.2f} | Total equity: ${equity:,.2f}")
    for t, h in portfolio["holdings"].items():
        print(f"  {t}: {h['quantity']} shares @ avg ${h['avg_price']:,.2f}")


if __name__ == "__main__":
    run()
