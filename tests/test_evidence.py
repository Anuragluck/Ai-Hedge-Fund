"""Independent reconciliation of the archived tables. No online sources needed."""
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from agents.panel import COUNTRIES

OUT = Path(__file__).resolve().parents[1] / "results" / "2026-12-16"


class EvidenceTests(unittest.TestCase):
    def test_cost_effects_reconcile(self):
        cases = pd.read_csv(OUT / "eda/case_diagnostics.csv")
        self.assertEqual(len(cases), 24)
        np.testing.assert_allclose(cases.return_gap_pp, cases.gross_gap_pp + cases.cost_effect_pp)
        self.assertAlmostEqual(cases.gross_gap_pp.mean(), -19.56, places=2)
        self.assertEqual(sum(cases.loc[cases.window != "2022", "drawdown_relief_pp"] > 0), 7)

    def test_forecast_calendar_and_error_totals(self):
        panel = pd.read_csv(OUT / "risk/forecasts.csv")
        self.assertTrue((panel.fit_through <= panel.signal).all())
        self.assertTrue((panel.signal < panel.entry).all())
        self.assertFalse(panel.duplicated(["month", "symbol"]).any())
        self.assertEqual(panel.actual.notna().sum(), 4340)
        self.assertTrue(panel.loc[panel.month == "2026-12", "actual"].isna().all())
        control = panel[panel.symbol.isin(COUNTRIES)].dropna()
        self.assertEqual(len(control), 930)
        published = pd.read_csv(OUT / "risk/accuracy.csv").query("group == 'Countries'")
        for row in published.itertuples():
            error = (control[row.model] - control.actual).abs().mean() * 100
            self.assertAlmostEqual(error, row.mae_pp, places=6)

    def test_new_drawdowns_and_annualized_returns(self):
        summary = pd.read_csv(OUT / "risk/portfolios.csv")
        for group, scores in summary.groupby("group"):
            equity = pd.read_csv(OUT / f"risk/{group}_equity.csv", index_col=0)
            for _, row in scores.iterrows():
                curve = np.r_[100000., equity[row.model].values]
                dd = (curve / np.maximum.accumulate(curve) - 1).min() * 100
                cagr = ((curve[-1] / curve[0]) ** (252 / (len(curve)-1)) - 1) * 100
                self.assertAlmostEqual(dd, row["Max DD %"], places=5)
                self.assertAlmostEqual(cagr, row["CAGR %"], places=5)
