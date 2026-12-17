"""Empirical volatility ranges using only prior completed same-symbol errors."""
import numpy as np
import pandas as pd


def ranges(forecasts):
    df = forecasts.sort_values(["symbol", "signal"]).copy()
    if df.duplicated(["symbol", "signal"]).any():
        raise ValueError("Duplicate forecast")
    previous = df.groupby("symbol").outcome_at.shift()
    if (previous > df.signal).any():
        raise ValueError("Overlapping label window")
    center = df.NeuralVol
    if (center <= 0).any():
        raise ValueError("Expected positive volatility forecasts")
    errors = np.log(df.actual.clip(lower=.001) / center).abs()
    # 30th smallest error of 36 gives an empirical band targeting about 80%.
    radius = errors.groupby(df.symbol).transform(
        lambda values: values.shift().rolling(36).quantile(29 / 35, interpolation="nearest"))
    df["lower"] = center * np.exp(-radius)
    df["upper"] = center * np.exp(radius)
    df["covered"] = df.actual.between(df.lower, df.upper).where(radius.notna() & df.actual.notna())
    return df


def coverage(forecasts):
    data = ranges(forecasts).dropna(subset=["covered"]).copy()
    data["width_pp"] = 100 * (data.upper - data.lower)
    data["covered"] = data.covered.astype(float)
    data["above"] = data.actual > data.upper
    return data.groupby("symbol").agg(months=("covered", "size"), coverage=("covered", "mean"),
                                      above=("above", "mean"), mean_width_pp=("width_pp", "mean"))


if __name__ == "__main__":
    from agents.market import ROOT
    root = ROOT / "results" / "2026-12-16" / "risk"
    summary = coverage(pd.read_csv(root / "forecasts.csv", parse_dates=["signal", "outcome_at"]))
    summary.to_csv(root / "coverage.csv", float_format="%.8f")
    print(summary.mean(), summary.coverage.min(), summary.coverage.max())
