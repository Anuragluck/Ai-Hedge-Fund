"""Independent paper forecast journal. Never record a prediction after its entry."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sqlite3

import numpy as np
import pandas as pd

from agents import cohort, market
from agents.relative import HORIZONS, HURDLE, REFS, SECTORS

SYMBOLS = SECTORS + cohort.FUNDS + ["BIL"]
START = "2012-11-01"
CACHE = market.ROOT / ".research-cache" / "rotation"
JOURNAL = market.ROOT / "local_runs" / "rotation.sqlite3"
VERSION = "sector-v1"


def checked(opens, closes, end):
    days = market.schedule(START, end.date()).index
    for table in (opens, closes):
        if (list(table.columns) != SYMBOLS or not table.index.equals(days)
                or not np.isfinite(table.values).all() or (table.values <= 0).any()):
            raise ValueError("Incomplete, stale or invalid ETF snapshot")
    return opens, closes


def archived():
    """Combine independently verified local histories, requiring matching sessions."""
    a, b, meta = market.load_sample("067ec04699c847ad38a9ea2d6dc0a34c38cb21892ba5c463d0c6ed411e43fd93")
    o, c, _, digest = cohort.load("ede3de854343ea277c31fbf7543b7ff8fddfe53f7741eab5e2b6fc4cda76e94f")
    def combine(fund, dow):
        fund = fund.loc[START:]
        if not fund.index.equals(dow.index):
            raise ValueError("Mismatched snapshot dates")
        if not np.allclose(fund[REFS], dow[REFS], rtol=.001):
            raise ValueError("Conflicting benchmark histories")
        return pd.concat([fund[SECTORS], dow[cohort.FUNDS + ["BIL"]]], axis=1)
    return (*checked(combine(a, o), combine(b, c), c.index[-1]), [meta["sha256"], digest])


def refresh():
    end = market.last_session()
    with ThreadPoolExecutor(max_workers=4) as pool:
        frames = list(pool.map(lambda s: market.history(s, START, end), SYMBOLS))
    frame = pd.concat(dict(zip(SYMBOLS, frames)), axis=1)
    o, c = checked(frame.xs("Open", axis=1, level=1), frame.xs("Close", axis=1, level=1), end)
    raw = frame.to_csv().encode()
    digest = sha256(raw).hexdigest()
    CACHE.mkdir(exist_ok=True, parents=True)
    (CACHE / (digest + ".csv")).write_bytes(raw)
    return o, c, [digest]


def snapshot(digest):
    if len(digest) != 64 or set(digest) - set("0123456789abcdef"):
        raise ValueError("Invalid snapshot ID")
    data = (CACHE / (digest + ".csv")).read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError("Damaged price snapshot")
    frame = pd.read_csv(BytesIO(data), header=[0,1], index_col=0, parse_dates=True,
                        float_precision="round_trip")
    return (*checked(frame.xs("Open", axis=1, level=1), frame.xs("Close", axis=1, level=1),
                     frame.index[-1]), [digest])


def record(path, panel, prices_id, targets, now=None):
    now = pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now)
    day = market.last_session(now)
    upcoming = market.schedule(day.date(), (day + pd.Timedelta(days=10)).date())
    if (panel.empty or not panel.signal.eq(day).all() or not panel.entry.eq(upcoming.index[1]).all()
            or now >= upcoming.market_open.iloc[1]):
        raise ValueError("No valid pre-open window. Refresh after the latest session closes plus 20 minutes.")
    if panel.filter(like="actual_").notna().any().any():
        raise ValueError("Future outcome present")
    rows = panel.drop(columns=panel.filter(like="actual_").columns)
    required = {str(h) for h in HORIZONS if h != "month" or day.month != upcoming.index[1].month}
    if (set(rows.horizon) != required
            or any(set(group.symbol) != set(SECTORS) for _, group in rows.groupby("horizon"))
            or rows.filter(regex="^(prob|edge|base)_").isna().any().any()
            or rows.duplicated(["horizon", "symbol"]).any()):
        raise ValueError("Incomplete or duplicated predictions")
    payload = json.dumps(dict(version=VERSION, prices=prices_id, targets=targets,
                              forecasts=json.loads(rows.to_json(orient="records", date_format="iso"))),
                         sort_keys=True, allow_nan=False)
    key = str(day.date())
    Path(path).parent.mkdir(exist_ok=True, parents=True)
    db = sqlite3.connect(path)
    try:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS signals(day TEXT PRIMARY KEY, stamp TEXT, payload TEXT)")
            saved = db.execute("INSERT OR IGNORE INTO signals VALUES(?,?,?)",
                               (key, now.isoformat(), payload)).rowcount
            if db.execute("SELECT payload FROM signals WHERE day=?", (key,)).fetchone()[0] != payload:
                raise ValueError("Conflicting replay blocked. Original forecast retained.")
        return bool(saved)
    finally:
        db.close()


def mature(path, opens):
    """Score only committed predictions whose full open-to-open window has elapsed."""
    if not Path(path).exists():
        return pd.DataFrame()
    db = sqlite3.connect(path)
    rows = []
    try:
        for day, stamp, payload in db.execute("SELECT * FROM signals ORDER BY day"):
            info = json.loads(payload)
            if info["version"] != VERSION:
                raise ValueError("Unknown journal version")
            session = market.schedule(day, str((pd.Timestamp(day) + pd.Timedelta(days=10)).date()))
            if pd.Timestamp(stamp) >= session.market_open.iloc[1]:
                raise ValueError("Late forecast")
            for row in info["forecasts"]:
                start, end = pd.Timestamp(row["entry"]), pd.Timestamp(row["exit"])
                if end > opens.index[-1]:
                    continue
                if not session.index[1] == start < end:
                    raise ValueError("Invalid journal chronology")
                ratios = opens.loc[end] / opens.loc[start]
                for ref in REFS:
                    row["actual_" + ref] = ratios[row["symbol"]] - ratios[ref] - HURDLE
                rows.append(row)
    finally:
        db.close()
    return pd.DataFrame(rows)
