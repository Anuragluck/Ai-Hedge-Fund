"""US session and market data checks shared by paper analysis and fund research."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import time

import numpy as np
import pandas as pd
import pandas_market_calendars as calendars
import yfinance as yf

UNIVERSE = "XLB XLE XLF XLI XLK XLP XLU XLV XLY EFA EEM VNQ GLD DBC IEF TLT".split()
BENCHMARKS = ["SPY", "QQQ", "AOR"]
STOCKS = "AAPL MSFT NVDA JPM XOM JNJ".split()
ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".research-cache" / "fund"
HISTORY_START = "2007-01-01"


@lru_cache(maxsize=16)
def schedule(start, end):
    return calendars.get_calendar("NYSE").schedule(start, end)


def last_session(now=None):
    now = pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now)
    day = now.tz_convert("America/New_York").date()
    dates = schedule(day - timedelta(days=14), day)
    # Leave a publication buffer, including on early-close days.
    return dates.index[dates.market_close + pd.Timedelta(minutes=20) <= now][-1]


def checked_bars(frame, symbol, until, start=None):
    if frame.empty:
        raise ValueError(f"{symbol} returned no prices")
    frame = frame[["Open", "Close"]].copy()
    frame.index = frame.index.tz_localize(None).normalize()
    frame = frame.loc[frame.index <= until]
    if frame.empty or frame.index[-1] != until:
        raise ValueError(f"{symbol} is stale. Expected a completed bar for {until.date()}")
    expected = schedule(start or frame.index[0].date(), until.date()).index
    if not frame.index.equals(expected):
        gaps = expected.difference(frame.index)
        raise ValueError(f"{symbol} calendar mismatch. Missing sessions {list(gaps[:3])}")
    if not np.isfinite(frame.values).all() or (frame.values <= 0).any():
        raise ValueError(f"{symbol} has invalid open or close prices")
    return frame


def history(symbol, start, until):
    end = (until + pd.Timedelta(days=1)).date().isoformat()
    for attempt in range(3):
        try:
            frame = yf.Ticker(symbol).history(start=start, end=end, timeout=15, auto_adjust=True)
            return checked_bars(frame, symbol, until, start)
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)


def refresh():
    until = last_session()
    symbols = UNIVERSE + STOCKS + BENCHMARKS
    # AOR began trading after the training sample started.
    def fetch(symbol):
        start = "2012-01-01" if symbol in BENCHMARKS else HISTORY_START
        result = history(symbol, start, until)
        print(f"{symbol:5} {len(result)} complete sessions through {until.date()}", flush=True)
        return result

    with ThreadPoolExecutor(max_workers=4) as pool:
        bars = dict(zip(symbols, pool.map(fetch, symbols)))
    data = pd.concat(bars, axis=1).to_csv().encode()
    digest = sha256(data).hexdigest()
    meta = {"sha256": digest, "as_of": str(until.date()), "source": "Yahoo Finance",
            "yfinance": yf.__version__, "adjusted": True, "symbols": symbols,
            "retrieved_utc": pd.Timestamp.now(tz="UTC").isoformat()}
    CACHE.mkdir(exist_ok=True, parents=True)
    (CACHE / f"{digest}.csv").write_bytes(data)
    (CACHE / f"{digest}.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    (CACHE / "latest").write_text(digest, encoding="ascii")
    return digest


def load_sample(digest=None):
    digest = digest or (CACHE / "latest").read_text(encoding="ascii").strip()
    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise ValueError("Invalid sample ID")
    meta = json.loads((CACHE / f"{digest}.json").read_text(encoding="utf-8"))
    raw = (CACHE / f"{digest}.csv").read_bytes()
    if sha256(raw).hexdigest() != digest or meta["sha256"] != digest:
        raise ValueError("Sample checksum mismatch")
    data = pd.read_csv(BytesIO(raw), header=[0, 1], index_col=0, parse_dates=True,
                       float_precision="round_trip")
    for symbol in UNIVERSE + STOCKS + BENCHMARKS:
        start = "2012-01-01" if symbol in BENCHMARKS else HISTORY_START
        checked_bars(data[symbol].loc[start:], symbol, pd.Timestamp(meta["as_of"]), start)
    if data.index[-1] != pd.Timestamp(meta["as_of"]):
        raise ValueError("Sample dates do not match the manifest")
    return data.xs("Open", axis=1, level=1), data.xs("Close", axis=1, level=1), meta


if __name__ == "__main__":
    print(refresh())
