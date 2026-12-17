"""Independently reconcile the archived report with its daily equity series."""
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(__file__).resolve().parents[1] / "results" / "2026-12-16"


class PublishedEvidenceTests(unittest.TestCase):
    def test_equity_reconciles_across_models_and_universes(self):
        for group in ("stocks", "sectors"):
            path = OUT / group
            curve = pd.read_csv(path / "equity.csv", index_col=0, parse_dates=True)
            summary = pd.read_csv(path / "metrics.csv", index_col=0)
            self.assertTrue(curve.index.is_unique and curve.index.is_monotonic_increasing)
            self.assertEqual(str(curve.index[0].date()), "2013-01-02")
            self.assertEqual(str(curve.index[-1].date()), "2026-12-16")
            for model, values in curve.items():
                row = summary.loc[model]
                nav = np.r_[100000., values.to_numpy()]
                returns = np.diff(nav) / nav[:-1]
                self.assertAlmostEqual(nav[-1], row["Ending USD"], places=5)
                self.assertAlmostEqual(((nav[-1] / nav[0]) ** (252 / len(values)) - 1) * 100,
                                       row["CAGR %"], places=5)
                self.assertAlmostEqual(np.min(nav / np.maximum.accumulate(nav) - 1) * 100,
                                       row["Max DD %"], places=5)
                self.assertAlmostEqual(returns.mean() / returns.std(ddof=1) * np.sqrt(252),
                                       row["Sharpe"], places=5)
            costs = pd.read_csv(path / "cost_sensitivity.csv", index_col=0)
            np.testing.assert_allclose(costs["10 bps"], summary["CAGR %"])

    def test_original_study_counts_and_nvda_figure(self):
        cases = pd.read_csv(OUT / "replication.csv")
        self.assertEqual(len(cases), 24)
        self.assertEqual((cases.rule > cases.hold).sum(), 5)
        self.assertEqual((cases.rule_dd > cases.hold_dd).sum(), 13)
        series = pd.read_csv(OUT / "nvda_2022.csv", index_col=0)
        row = cases[(cases.symbol == "NVDA") & (cases.window == "2022")].iloc[0]
        for label, key in [("Technical rule", "rule"), ("NVDA buy & hold", "hold")]:
            curve = series[label]
            self.assertAlmostEqual((curve.iloc[-1] / curve.iloc[0] - 1) * 100, row[key], places=2)
            self.assertAlmostEqual((curve / curve.cummax() - 1).min() * 100, row[key + "_dd"], places=2)
