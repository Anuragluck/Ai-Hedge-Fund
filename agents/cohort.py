"""Reconstructed Dow membership, with Yahoo successor series for DD and UTX."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import time

import numpy as np
import pandas as pd
import requests
import yfinance as yf

from agents.market import ROOT, checked_bars, last_session

BASE = "MMM AXP T BA CAT CVX CSCO KO DD XOM GE GS HD INTC IBM JNJ JPM MCD MRK MSFT NKE PFE PG TRV UNH RTX VZ V WMT DIS".split()
CHANGES = [
    ("2015-03-19", "T", "AAPL"),
    ("2018-06-26", "GE", "WBA"),
    ("2019-04-02", "DD", "DOW"),
    ("2020-08-31", "RTX XOM PFE", "HON CRM AMGN"),
    ("2024-02-26", "WBA", "AMZN"),
    ("2024-11-08", "INTC DOW", "NVDA SHW"),
    ("2026-06-29", "VZ", "GOOGL"),
]
TICKERS = sorted(set(BASE).union(*(add.split() for _, _, add in CHANGES)))
FUNDS = "SPY QQQ VTI VT DIA IWM SCHD AOR AOM".split()
CACHE = ROOT / ".research-cache" / "dow"
START = "2012-11-01"
WBA_HASH = "a4930c9d6c3bebff3e3d7f4f9ef85556b24150db92611e7babfdd656c75be76a"


def members(day):
    if pd.Timestamp(day) < pd.Timestamp("2013-09-23"):
        raise ValueError("Membership prior to September 2013 not covered")
    names = set(BASE)
    for date, remove, add in CHANGES:
        if pd.Timestamp(day) >= pd.Timestamp(date):
            names.difference_update(remove.split())
            names.update(add.split())
    return sorted(names)


def fetch(ticker, end):
    start = "2019-04-02" if ticker == "DOW" else START
    for attempt in range(3):
        try:
            data = yf.Ticker(ticker).history(start=start, end=str((end + pd.Timedelta(days=1)).date()),
                                              auto_adjust=True, timeout=25)
            clean = checked_bars(data, ticker, end, start)
            clean["Volume"] = data.Volume.to_numpy()
            print(ticker, len(clean), flush=True)
            return clean
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)


def _bars(data, symbol, end):
    start = "2019-04-02" if symbol == "DOW" else START
    if symbol == "WBA":
        start, end = "2017-06-01", pd.Timestamp("2024-03-01")
    frame = data.loc[start:end, ["Open", "Close", "Volume"]]
    checked_bars(frame, symbol, end, start)
    if not np.isfinite(frame.Volume).all() or (frame.Volume < 0).any():
        raise ValueError(f"{symbol} has invalid volume")
    return frame


def archive_wba():
    """Recover the delisted member from the March 2024 S&P 500 archive."""
    path = CACHE.parent / "wba.csv"
    if path.exists() and sha256(path.read_bytes()).hexdigest() == WBA_HASH:
        return
    def page(offset):
        params = dict(dataset="jwigginton/timeseries-daily-sp500", config="default",
                      split="train", where="\"symbol\" = 'WBA'", length=100, offset=offset)
        for attempt in range(3):
            try:
                res = requests.get("https://datasets-server.huggingface.co/filter",
                                   params=params, timeout=35)
                res.raise_for_status()
                return [item["row"] for item in res.json()["rows"]]
            except requests.RequestException:
                if attempt == 2:
                    raise
                time.sleep(2 ** attempt)
    with ThreadPoolExecutor(max_workers=3) as pool:
        data = pd.DataFrame(row for page_rows in pool.map(page, range(8189, 11089, 100))
                            for row in page_rows)
    data.index = pd.to_datetime(data.date)
    data = data.sort_index().loc[START:"2024-03-01"]
    frame = pd.DataFrame({"Open": data.open * (data.adj_close / data.close),
                          "Close": data.adj_close, "Volume": data.volume})
    raw = frame.to_csv(index_label="Date", lineterminator="\n").encode()
    if sha256(raw).hexdigest() != WBA_HASH:
        raise ValueError("Unexpected WBA archive revision")
    path.write_bytes(raw)


def snapshot(end):
    """Publish a single verified local snapshot only after every download succeeds."""
    frames = {}
    for symbol in TICKERS + FUNDS + ["BIL"]:
        path = CACHE / f"{symbol}.csv"
        if symbol == "WBA":
            path = CACHE.parent / "wba.csv"
            if sha256(path.read_bytes()).hexdigest() != WBA_HASH:
                raise ValueError("WBA archive checksum mismatch")
        data = pd.read_csv(path, index_col=0, parse_dates=True, float_precision="round_trip")
        frames[symbol] = _bars(data, symbol, end)
    raw = pd.concat(frames, axis=1).sort_index().to_csv().encode()
    digest = sha256(raw).hexdigest()
    (CACHE / f"{digest}.csv").write_bytes(raw)
    (CACHE / "latest").write_text(digest, encoding="ascii")
    return digest


def load(digest=None):
    digest = digest or (CACHE / "latest").read_text(encoding="ascii").strip()
    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise ValueError("Invalid Dow sample ID")
    raw = (CACHE / f"{digest}.csv").read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError("Dow sample checksum mismatch")
    frame = pd.read_csv(BytesIO(raw), header=[0, 1], index_col=0, parse_dates=True,
                        float_precision="round_trip")
    for symbol in TICKERS + FUNDS + ["BIL"]:
        _bars(frame[symbol], symbol, frame.index[-1])
    return (*(frame.xs(c, axis=1, level=1) for c in ("Open", "Close", "Volume")), digest)


def monthly_universe(prices):
    days = prices.index
    return {days[i]: [s for s in members(days[i-1]) if s in prices]
            for i in range(1, len(days))
            if days[i].year >= 2014 and days[i].month != days[i-1].month}


def refresh():
    end = last_session()
    names = [s for s in TICKERS if s != "WBA"] + FUNDS + ["BIL"]
    CACHE.mkdir(exist_ok=True, parents=True)
    archive_wba()
    def download(name):
        result = fetch(name, end)
        result.to_csv(CACHE / f"{name}.csv")
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(download, names))
    return snapshot(end)


if __name__ == "__main__":
    print(refresh())
