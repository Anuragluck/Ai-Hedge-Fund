"""Five-session probability study. Read-only, independent of all paper orders."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from agents.config import FEE_BPS, SLIPPAGE_BPS
from agents.market import STOCKS, UNIVERSE, CACHE, ROOT, last_session, load_sample, refresh
from agents.panel import COUNTRIES, geographic_panel

FEATURES = ["day", "week", "month", "quarter", "trend", "risk", "shock", "drawdown"]
TRAIN = STOCKS + UNIVERSE
REGULARIZATION = {"alpha": 10.} if "alpha" in LogisticRegression().get_params() else {"C": .1}


def observations(opens, closes):
    if not opens.index.equals(closes.index) or not opens.columns.equals(closes.columns):
        raise ValueError("Mismatched input bars")
    if not closes.index.is_monotonic_increasing or not closes.index.is_unique:
        raise ValueError("Invalid chronology")
    daily = closes.pct_change(fill_method=None)
    sd = daily.rolling(21).std().clip(lower=.001)
    factors = {"day": daily / sd, "week": closes.pct_change(5, fill_method=None) / sd,
               "month": closes.pct_change(21, fill_method=None) / sd,
               "quarter": closes.pct_change(63, fill_method=None) / sd,
               "trend": closes / closes.rolling(200).mean() - 1, "risk": sd,
               "shock": sd / daily.rolling(126).std().clip(lower=.001),
               "drawdown": closes / closes.rolling(252).max() - 1}
    # Disjoint holding periods on a fixed grid. A final off-grid preview is never scored.
    dates = closes.index
    grid = dates[252::5]
    samples = grid.union(dates[-1:])
    frame = pd.concat({k: x.loc[samples].stack() for k, x in factors.items()}, axis=1).dropna()
    frame.index.names = ["signal", "symbol"]
    fee, slip = FEE_BPS / 10000, SLIPPAGE_BPS / 10000
    net = closes.shift(-5) * (1 - slip) * (1 - fee) / (opens.shift(-1) * (1 + slip) * (1 + fee)) - 1
    frame["net"] = net.loc[samples].stack()
    frame = frame.reset_index()
    frame["end"] = frame.signal.map(dict(zip(dates[:-5], dates[5:])))
    frame["up"] = (frame.net > 0).astype(float).where(frame.net.notna())
    return frame


def walk(frame, start=2014):
    results = []
    for year, current in frame.groupby(frame.signal.dt.year):
        if year < start:
            continue
        cutoff = pd.Timestamp(year, 1, 1)
        split = pd.Timestamp(year - 1, 1, 1)
        past = frame[frame.symbol.isin(TRAIN) & (frame.end < cutoff)].dropna()
        train = past[past.end < split]
        calibration = past[past.signal >= split]
        if train.signal.nunique() < 100 or calibration.signal.nunique() < 30:
            raise ValueError("Insufficient history for calibration")
        model = make_pipeline(StandardScaler(), LogisticRegression(**REGULARIZATION, max_iter=300))
        model.fit(train[FEATURES], train.up)
        logits = model.decision_function(calibration[FEATURES]).reshape(-1, 1)
        scaler = LogisticRegression(**REGULARIZATION).fit(logits, calibration.up)
        result = current.copy()
        result["base"] = past.up.mean()
        result["raw"] = model.predict_proba(current[FEATURES])[:, 1]
        scores = model.decision_function(current[FEATURES]).reshape(-1, 1)
        result["calibrated"] = scaler.predict_proba(scores)[:, 1]
        result["train_end"] = train.end.max()
        result["calibration_end"] = calibration.end.max()
        results.append(result)
    return pd.concat(results, ignore_index=True)


def evaluate(predictions):
    summaries = []
    for group, names in [("Stocks", STOCKS), ("ETFs", UNIVERSE), ("Countries", COUNTRIES), ("INDA", ["INDA"])]:
        data = predictions[predictions.symbol.isin(names)].dropna(subset=["up"])
        baseline = (data.base - data.up) ** 2
        for key in ["base", "raw", "calibrated"]:
            probability = data[key]
            loss = (probability - data.up) ** 2
            diff = (loss - baseline).groupby(data.signal).mean().to_numpy()
            # Keep simultaneous observations paired and sample adjacent 13-week blocks.
            n = len(diff)
            starts = np.random.default_rng(7).integers(n, size=(2000, (n+12)//13))
            idx = ((starts[..., None] + np.arange(13)) % n).reshape(2000, -1)[:, :n]
            low, high = np.quantile(diff[idx].mean(axis=1), [.025, .975])
            summaries.append(dict(group=group, method=key, observations=len(data), periods=n,
                                  up_rate=data.up.mean(), accuracy=((probability >= .5) == data.up).mean(),
                                  brier=loss.mean(), skill=1-loss.mean()/baseline.mean(),
                                  difference=diff.mean(), low=low, high=high))
    return pd.DataFrame(summaries)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "local_runs" / "direction")
    args = parser.parse_args()
    o, c, meta = load_sample(None if (CACHE / "latest").exists() else refresh())
    if c.index[-1] != last_session():
        o, c, meta = load_sample(refresh())
    if c.index[-1] != last_session():
        raise ValueError("Stale snapshot")
    oo, cc, extra = geographic_panel(meta["as_of"])
    data = observations(o[TRAIN].join(oo), c[TRAIN].join(cc))
    with threadpool_limits(limits=1):
        result = walk(data)
    summary = evaluate(result)
    print(summary.round(5).to_string(index=False))
    args.out.mkdir(parents=True, exist_ok=True)
    summary.to_csv(args.out / "scores.csv", index=False, float_format="%.9f")
    (args.out / "samples.json").write_text(json.dumps([meta, extra], indent=2), encoding="utf8")
    columns = ["signal", "symbol", "end", "up", "base", "raw", "calibrated", "train_end", "calibration_end"]
    result.dropna(subset=["up"])[columns].to_csv(args.out / "predictions.csv", index=False, float_format="%.9f")
    # Exploratory display only. No directional proposal unless the evidence clears the baseline.
    latest = result[result.signal == c.index[-1]][["signal", "symbol", "base", "calibrated"]].copy()
    gate = summary[summary.method == "calibrated"].set_index("group").high
    latest["validated"] = [gate["Stocks" if s in STOCKS else "ETFs" if s in UNIVERSE else "Countries"] < 0
                           for s in latest.symbol]
    print("Research only. Unvalidated estimates are withheld. No orders generated.")
    if latest.validated.any():
        print(latest[latest.validated].round(4).to_string(index=False))
    else:
        print("No group beat the historical baseline with the required confidence.")


if __name__ == "__main__":
    main()
