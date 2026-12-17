"""Geographic transfer panel for a strict out-of-universe comparison."""
from hashlib import sha256
from io import BytesIO
import json

import pandas as pd

from agents.market import CACHE, checked_bars, history

COUNTRIES = ["INDA", "EWJ", "EWU", "EWG", "EWZ", "EWT"]
START = "2012-07-01"


def geographic_panel(as_of, refresh=False):
    end = pd.Timestamp(as_of)
    pointer = CACHE / f"countries-{end.date()}.json"
    if refresh or not pointer.exists():
        frames = {s: history(s, START, end) for s in COUNTRIES}
        raw = pd.concat(frames, axis=1).to_csv().encode()
        digest = sha256(raw).hexdigest()
        meta = {"sha256": digest, "as_of": str(end.date()), "symbols": COUNTRIES,
                "retrieved_utc": pd.Timestamp.now(tz="UTC").isoformat()}
        CACHE.mkdir(parents=True, exist_ok=True)
        (CACHE / f"{digest}.csv").write_bytes(raw)
        pointer.write_text(json.dumps(meta, indent=2), encoding="utf8")
    meta = json.loads(pointer.read_text(encoding="utf8"))
    raw = (CACHE / (meta["sha256"] + ".csv")).read_bytes()
    if sha256(raw).hexdigest() != meta["sha256"]:
        raise ValueError("Geographic panel checksum mismatch")
    data = pd.read_csv(BytesIO(raw), header=[0, 1], index_col=0, parse_dates=True,
                       float_precision="round_trip")
    for symbol in COUNTRIES:
        checked_bars(data[symbol], symbol, end, START)
    return data.xs("Open", axis=1, level=1), data.xs("Close", axis=1, level=1), meta
