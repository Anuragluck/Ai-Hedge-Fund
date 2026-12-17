"""Only completed, aligned US sessions are eligible for the paper portfolio."""
from datetime import timedelta

from agents.market import history, last_session
from agents.state import HedgeFundState


def fetch_market_data(state: HedgeFundState):
    ticker = state["ticker"]
    until = last_session()
    start = (until - timedelta(days=365)).date().isoformat()
    data = history(ticker, start, until)
    print(f"[Prices] {ticker} | {len(data)} sessions | {until.date()} | ${data.Close.iloc[-1]:.2f}")
    return {"raw_data": data}


def fetch_latest_prices(tickers: list[str]) -> dict[str, float]:
    until = last_session()
    start = (until - timedelta(days=10)).date().isoformat()
    return {t: float(history(t, start, until).Close.iloc[-1]) for t in dict.fromkeys(tickers)}
