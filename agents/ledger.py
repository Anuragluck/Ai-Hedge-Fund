"""Transactional simulated funds with independently reconciled holdings."""
import hashlib
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pandas as pd

from agents.simulator import advance
from agents.strategies import session_order, validate


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def connect(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, isolation_level=None, timeout=10)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS funds(
        name TEXT PRIMARY KEY, mandate TEXT NOT NULL, broker TEXT NOT NULL,
        head TEXT NOT NULL, stopped TEXT NOT NULL DEFAULT '');
    CREATE TABLE IF NOT EXISTS sessions(
        name TEXT NOT NULL, day TEXT NOT NULL, body TEXT NOT NULL, hash TEXT NOT NULL,
        PRIMARY KEY(name,day), UNIQUE(name,hash));
    CREATE TABLE IF NOT EXISTS events(
        name TEXT NOT NULL, stamp TEXT DEFAULT CURRENT_TIMESTAMP, message TEXT NOT NULL);
    """)
    return db


def create(db, name, spec):
    validate(spec)
    spec = dict(spec, name=name, capital=float(spec["capital"]))
    names = spec["symbols"]
    if not names or len(set(names)) != len(names):
        raise ValueError("Invalid symbols")
    initial = {"cash": spec["capital"], "units": [0] * len(names)}
    db.execute("INSERT INTO funds(name,mandate,broker,head) VALUES(?,?,?,?)",
               (name, encode(spec), encode(initial), digest(spec)))


def stop(db, name, reason):
    if not db.execute("UPDATE funds SET stopped=? WHERE name=?", (reason, name)).rowcount:
        raise ValueError("Unknown fund")
    db.execute("INSERT INTO events(name,message) VALUES(?,?)", (name, reason or "resumed"))


def reconcile(db, name, repair=False):
    row = db.execute("SELECT mandate,broker,head,stopped FROM funds WHERE name=?", (name,)).fetchone()
    if not row:
        raise ValueError("Unknown fund")
    raw, broker, head, stopped = row
    spec = json.loads(raw)
    link = digest(spec)
    cash, units = spec["capital"], [0] * len(spec["symbols"])
    last = None
    for day, body, checksum in db.execute("SELECT day,body,hash FROM sessions WHERE name=? ORDER BY day", (name,)):
        record = json.loads(body)
        if record["previous"] != link or digest(record) != checksum or record["day"] != day:
            raise ValueError(f"Ledger corruption at {day}")
        if last and record["signal"] != last["day"]:
            raise ValueError("Broken session sequence")
        for fill in record["fills"]:
            k = spec["symbols"].index(fill["symbol"])
            units[k] += fill["quantity"]
            cash -= fill["quantity"] * fill["fill"] + fill["commission"]
            if units[k] < 0 or cash < -1e-6 or abs(cash - fill["cash_after"]) > 1e-6:
                raise ValueError("Invalid fill balance")
        if units != record["units"] or abs(cash - record["cash"]) > 1e-6:
            raise ValueError("Ledger balance mismatch")
        if abs(cash + np.dot(units, record["marks"]) - record["equity"]) > 1e-5:
            raise ValueError("Invalid equity")
        link, last = checksum, record
    if head != link:
        raise ValueError("Head mismatch. Restore an intact backup.")
    expected = encode({"cash": cash, "units": units})
    if expected != broker:
        if not repair:
            raise ValueError("Simulated broker disagrees with ledger")
        db.execute("UPDATE funds SET broker=? WHERE name=?", (expected, name))
        stop(db, name, "Rebuilt from verified fills. Review before resuming.")
    return spec, last, link, stopped


@contextmanager
def transaction(db, name):
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.commit()
    except Exception as exc:
        db.rollback()
        if db.execute("SELECT 1 FROM funds WHERE name=?", (name,)).fetchone():
            stop(db, name, f"{type(exc).__name__}: {exc}")
        raise


def next_record(spec, last, head, opens, closes):
    names = pd.Index(spec["symbols"])
    if not opens.index.equals(closes.index) or not closes.index.is_unique or not closes.index.is_monotonic_increasing:
        raise ValueError("Inconsistent calendar")
    i = closes.index.get_loc(pd.Timestamp(last["day"] if last else spec["since"])) + 1
    if i == len(closes):
        return None
    prices = closes.loc[:, names]
    day, prior = closes.index[i], closes.index[i - 1]
    cash = last["cash"] if last else spec["capital"]
    units = np.array(last["units"] if last else [0] * len(names), dtype=int)
    targets, sleeves = session_order(prices, i, spec, initial=not last)
    # Preserve the prior synthetic unit basis if the vendor revises adjusted prices.
    factor = np.array(last["marks"]) / prices.iloc[i-1].values if last else np.ones(len(names))
    px = opens.loc[day, names].values * factor
    marks = prices.iloc[i].values * factor
    cash, units, equity, fills = advance(names, cash, units, px, marks, targets, prior, day,
                                         spec["commission_bps"]/10000, spec["slippage_bps"]/10000)
    for fill in fills:
        fill["signal"], fill["date"] = str(prior.date()), str(day.date())
    return dict(previous=head, signal=str(prior.date()), day=str(day.date()), targets=targets,
                sleeves=sleeves, opens=px.tolist(), marks=marks.tolist(), fills=fills,
                cash=cash, units=units.tolist(), equity=equity)


def step(db, name, opens, closes, approval=None):
    with transaction(db, name):
        spec, last, head, stopped = reconcile(db, name)
        if stopped:
            return {"status": "halted", "reason": stopped}
        if approval and db.execute("SELECT 1 FROM sessions WHERE name=? AND hash=?", (name, approval)).fetchone():
            return {"status": "already applied"}
        record = next_record(spec, last, head, opens, closes)
        if record is None:
            return {"status": "up to date"}
        token = digest(record)
        if approval is None:
            return {"status": "preview", "token": token, "record": record}
        if approval != token:
            return {"status": "preview expired"}
        broker = encode({"cash": record["cash"], "units": record["units"]})
        db.execute("INSERT INTO sessions VALUES(?,?,?,?)", (name, record["day"], encode(record), token))
        db.execute("UPDATE funds SET broker=?, head=? WHERE name=?", (broker, token, name))
        reconcile(db, name)
        return {"status": "applied", "record": record}
