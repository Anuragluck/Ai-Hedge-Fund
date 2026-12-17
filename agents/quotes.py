"""Timestamped intraday observations. Never mixed with completed-bar model inputs."""
from concurrent.futures import ThreadPoolExecutor
import argparse
import re
import time

import numpy as np
import pandas as pd
import yfinance as yf

from agents.market import schedule


def quote(ticker):
    try:
        history = yf.Ticker(ticker).history(period="5d", interval="1m", auto_adjust=False,
                                             prepost=False, timeout=10)
        if history.empty:
            raise ValueError("No intraday bars")
        stamp = history.index[-1].tz_convert("America/New_York")
        price = float(history.Close.iloc[-1])
        if not np.isfinite(price) or price <= 0:
            raise ValueError("Invalid quote")
        now = pd.Timestamp.now(tz="America/New_York")
        session = schedule(now.date(), now.date())
        regular = (not session.empty and session.market_open.iloc[0] <= now < session.market_close.iloc[0])
        age = (now - stamp).total_seconds() / 60
        if regular:
            label = "recent" if 0 <= age <= 5 else "stale"
        else:
            label = "market closed"
        bars = history.loc[history.index.tz_convert("America/New_York").date == stamp.date()]
        volume = bars.Volume.sum()
        typical = (bars.High + bars.Low + bars.Close) / 3
        vwap = (typical * bars.Volume).sum() / volume if volume > 0 else None
        return {"symbol": ticker, "price": price, "as_of": stamp.isoformat(), "state": label,
                "vwap": vwap, "from_open": price / bars.Open.iloc[0] - 1}
    except Exception as exc:
        return {"symbol": ticker, "state": "unavailable", "error": type(exc).__name__}


def show_quotes(symbols):
    print("\nYahoo Finance 1-minute bars   |   may be delayed   |   display only")
    with ThreadPoolExecutor(max_workers=4) as pool:
        for q in pool.map(quote, symbols):
            value = q.get("error")
            if "price" in q:
                weighted = f"${q['vwap']:.2f}" if q["vwap"] else "n/a"
                value = (f"${q['price']:,.2f}   {q['from_open']:+.2%} from open   "
                         f"bar VWAP {weighted}   {q['as_of']}")
            print(f"{q['symbol']:6} {value}   {q['state']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tickers", nargs="+")
    parser.add_argument("--watch", action="store_true", help="Poll each minute until Ctrl+C")
    args = parser.parse_args()
    names = list(dict.fromkeys(t.upper() for t in args.tickers))
    if any(not re.fullmatch(r"[A-Z][A-Z0-9-]{0,9}", name) for name in names):
        parser.error("Use space-separated US tickers")
    try:
        while True:
            show_quotes(names)
            if not args.watch:
                break
            time.sleep(60)
    except KeyboardInterrupt:
        print("Monitoring stopped.")


if __name__ == "__main__":
    main()
