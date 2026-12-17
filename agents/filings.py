"""As-filed US-GAAP factor research using a pinned public SEC XBRL mirror.

Run python -m agents.filings once to populate the local research cache.
https://huggingface.co/datasets/eddmpython/dartlab-data/tree/1da25e8baf984a6a2e0c039c1a33021b2e91d9da/edgar/finance
https://www.sec.gov/search-filings/edgar-application-programming-interfaces
"""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

import numpy as np
import pandas as pd

from agents.market import ROOT, schedule

REVISION = "1da25e8baf984a6a2e0c039c1a33021b2e91d9da"
BASE = f"https://huggingface.co/datasets/eddmpython/dartlab-data/resolve/{REVISION}/edgar/finance"
CACHE = ROOT / ".research-cache" / "filings" / REVISION

# Historical DIS and DuPont issuers use distinct CIKs. RTX previously filed as UTX.
CIK = {
    "MMM": 66740, "AXP": 4962, "T": 732717, "BA": 12927, "CAT": 18230,
    "CVX": 93410, "CSCO": 858877, "KO": 21344, "DD": 1666700, "XOM": 34088,
    "GE": 40545, "GS": 886982, "HD": 354950, "INTC": 50863, "IBM": 51143,
    "JNJ": 200406, "JPM": 19617, "MCD": 63908, "MRK": 310158, "MSFT": 789019,
    "NKE": 320187, "PFE": 78003, "PG": 80424, "TRV": 86312, "UNH": 731766,
    "RTX": 101829, "VZ": 732712, "V": 1403161, "WMT": 104169, "DIS": 1744489,
    "AAPL": 320193, "WBA": 1618921, "DOW": 1751788, "HON": 773840,
    "CRM": 1108524, "AMGN": 318154, "AMZN": 1018724, "NVDA": 1045810,
    "SHW": 89800, "GOOGL": 1652044,
}
START = {"DIS": "2019-03-20", "DD": "2017-09-01"}


def _path(cik):
    return CACHE / f"{cik:010d}.parquet"


def _fetch(cik):
    path = _path(cik)
    if not path.is_file():
        for attempt in range(3):
            try:
                with urlopen(f"{BASE}/{path.name}", timeout=40) as response:
                    raw = response.read()
                data = pd.read_parquet(BytesIO(raw), columns=["cik", "entityName", "filed"])
                if set(data.cik.astype(int)) != {cik}:
                    raise ValueError("Unexpected filing issuer")
                print(cik, data.entityName.iloc[-1], data.filed.max(), flush=True)
                path.write_bytes(raw)
                break
            except (URLError, TimeoutError) as exc:
                if isinstance(exc, HTTPError) and exc.code == 404:
                    print(cik, "absent from mirror", flush=True)
                    return None
                if attempt == 2:
                    raise
                sleep(2 ** attempt)
    return sha256(path.read_bytes()).hexdigest()


def collection_digest():
    """Content ID includes missing issuers, CIK mappings and source revision."""
    h = sha256(REVISION.encode())
    for symbol, cik in sorted(CIK.items()):
        path = _path(cik)
        h.update(f"{symbol}:{cik}:".encode())
        h.update(sha256(path.read_bytes()).digest() if path.exists() else b"missing")
    return h.hexdigest()


def refresh():
    from agents.cohort import TICKERS
    ciks = sorted({CIK[t] for t in TICKERS})
    CACHE.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        digests = list(pool.map(_fetch, ciks))
    print(f"Cached {sum(d is not None for d in digests)} of {len(ciks)} issuers")
    print("Collection SHA256", collection_digest())

def _reports(raw):
    """Use original statements only and align every comparison by accession."""
    cfo = "NetCashProvidedByUsedInOperatingActivities"
    capex = "PaymentsToAcquirePropertyPlantAndEquipment"
    debt = "LongTermDebtNoncurrent"
    data = raw.loc[raw.form.isin(["10-K", "10-Q"]) & (raw.unit == "USD") &
                   raw.tag.isin(["NetIncomeLoss", "ProfitLoss", "Assets", "EntityPublicFloat",
                                 cfo, capex, debt])].copy()
    for date in ("start", "end", "filed"):
        data[date] = pd.to_datetime(data[date])
    age = (data.filed - data.end).dt.days
    span = (data.end - data.start).dt.days
    annual = data.form == "10-K"
    # Fall back to consolidated profit (including minority interests) only
    # when that entire filing lacks net income attributable to the parent.
    preferred = data.loc[data.tag == "NetIncomeLoss", "accn"]
    fallback = (data.tag == "ProfitLoss") & ~data.accn.isin(preferred)
    income = data.loc[((data.tag == "NetIncomeLoss") | fallback) &
                      ((annual & span.between(345, 380)) |
                       (~annual & span.between(75, 105)))]
    current = income.loc[age.loc[income.index].between(0, 110)].copy()
    prior = income[["accn", "end", "val"]].rename(columns={"end": "last", "val": "prior"})
    pairs = current.merge(prior, on="accn")
    prior = pairs.loc[(pairs.end - pairs["last"]).dt.days.between(350, 380), ["accn", "prior"]]
    assets = data.loc[(data.tag == "Assets") & (data.val > 0), ["accn", "end", "val"]]
    public = data.loc[(data.tag == "EntityPublicFloat") & age.between(0, 330) &
                      (data.val > 0), ["accn", "val"]]
    result = current.merge(assets.rename(columns={"val": "assets"}), on=["accn", "end"])
    result = result.merge(prior, how="left", on="accn")
    result = result.merge(public.rename(columns={"val": "public"}), how="left", on="accn")
    result = result.drop_duplicates("accn", keep=False).sort_values("filed")
    for tag in (cfo, capex, debt):
        mask = annual & (data.tag == tag)
        if tag != debt:
            mask &= span.between(345, 380)
        rows = data.loc[mask, ["accn", "end", "val"]].drop_duplicates(["accn", "end"], keep=False)
        result = result.merge(rows.rename(columns={"val": tag}), how="left", on=["accn", "end"])
    result["cash"] = (result[cfo] - result[capex].abs()) / result.assets
    result["low_debt"] = -result[debt] / result.assets
    scale = np.where(result.form == "10-K", 1., 4.)
    result["quality"] = result.val * scale / result.assets
    result["drift"] = (result.val - result.prior) * scale / result.assets
    result["value"] = result.val / result.public
    return result


def _asof(symbol, dates):
    path = _path(CIK[symbol]) if symbol in CIK else None
    if path is None or not path.exists():
        return dates.assign(symbol=symbol, quality=np.nan, value=np.nan, drift=np.nan,
                            cash=np.nan, low_debt=np.nan, filed=pd.NaT)
    data = pd.read_parquet(path, columns=["tag", "unit", "form", "filed", "start", "end", "accn", "val"])
    reports = _reports(data)
    reports["filed"] = reports.filed.astype(dates.signal.dtype)
    if symbol in START:
        reports = reports.loc[reports.filed >= pd.Timestamp(START[symbol])]
    # Backward joins exclude filings on the signal day even if filed premarket.
    def align(rows, columns, expiry):
        return pd.merge_asof(dates, rows[["filed", *columns]], left_on="signal", right_on="filed",
                             allow_exact_matches=False, tolerance=pd.Timedelta(days=expiry))

    info = align(reports, ["quality", "drift"], 155)
    annual_factors = ["value", "cash", "low_debt"]
    annual = align(reports.loc[reports.form == "10-K"], annual_factors, 430)
    info[annual_factors] = annual[annual_factors]
    info["filed"] = info.filed.fillna(annual.filed)
    return info.assign(symbol=symbol)


def filing_scores(entries, symbols, universe=None):
    """Eligible-only ranks for quality, earnings/float and YoY drift.

    Quality averages annualized ROA, annual free cash flow/assets and
    negative noncurrent long-term debt/assets ranks where available.
    Float is the lagged SEC-reported market value of non-affiliate shares,
    not total capitalization. Drift compares like periods in one filing and
    measures earnings change scaled by assets, not consensus surprise.
    """
    if not any(_path(cik).exists() for cik in CIK.values()):
        raise FileNotFoundError("Empty SEC cache. Run python -m agents.filings")
    dates = pd.DatetimeIndex(entries).sort_values()
    if dates.empty or not dates.is_unique:
        raise ValueError("Supply distinct entry sessions")
    sessions = schedule((dates.min() - pd.Timedelta(days=15)).date(), dates.max().date()).index
    loc = sessions.get_indexer(dates)
    if (loc < 1).any():
        raise ValueError("Entry must be an NYSE session")
    keys = pd.DataFrame({"entry": dates, "signal": sessions[loc - 1]})
    panel = pd.concat([_asof(symbol, keys) for symbol in symbols], ignore_index=True)
    if universe is not None:
        allowed = {day: set(universe[day]) for day in dates}
        panel = panel.loc[[s in allowed[d] for d, s in zip(panel.entry, panel.symbol)]].copy()
    factors = ["quality", "value", "drift"]
    ranks = factors + ["cash", "low_debt"]
    groups = panel.groupby("entry")[ranks]
    panel[ranks] = 2 * (groups.rank() - 1) / (groups.transform("count") - 1).replace(0, np.nan) - 1
    panel["quality"] = panel[["quality", "cash", "low_debt"]].mean(axis=1)
    return panel[["entry", "symbol", *factors, "filed"]].reset_index(drop=True)


if __name__ == "__main__":
    refresh()
