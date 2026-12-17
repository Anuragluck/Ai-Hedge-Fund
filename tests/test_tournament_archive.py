"""Offline reconciliation, including all losing strategies and ETF controls."""
import json
import unittest

import numpy as np
import pandas as pd

from agents.cohort import FUNDS
from agents.market import ROOT
from agents.simulator import metrics


OUT = ROOT / "results" / "2026-12-16" / "tournament"


class TournamentArchiveTests(unittest.TestCase):
    def test_reconcile(self):
        returns = pd.read_csv(OUT / "returns.csv", index_col=0, parse_dates=True)
        manifest = json.loads((OUT / "study.json").read_text())
        summary = pd.read_csv(OUT / "summary.csv", index_col=0)
        self.assertTrue(returns.index.is_unique and returns.index.is_monotonic_increasing)
        self.assertEqual(len(returns), manifest["sessions"])
        self.assertTrue(set(FUNDS).issubset(summary.index))
        self.assertEqual(set(returns), set(summary.index))
        self.assertTrue(np.isfinite(returns.to_numpy()).all())
        for name in returns:
            daily = returns[name]
            for key, value in metrics(daily).items():
                self.assertAlmostEqual(value, summary.loc[name, key], places=7)
            self.assertAlmostEqual((1 + daily).prod() * 100000,
                                   summary.loc[name, "Ending USD"], places=5)
        np.testing.assert_allclose(returns.loc[:"2022", "Selected"], returns.loc[:"2022", "Combined"])

    def test_coverage_and_training_cutoffs(self):
        frame = pd.read_csv(OUT / "coverage.csv", parse_dates=["entry", "signal", "train_end"])
        self.assertTrue((frame.signal < frame.entry).all())
        trained = frame[frame.trained]
        cutoff = pd.to_datetime((trained.entry.dt.year - 1).astype(str) + "-12-01")
        self.assertTrue((trained.train_end < cutoff).all())
        self.assertEqual(frame.eligible.value_counts().to_dict(), {30: 144, 29: 12})
        self.assertTrue((frame[["quality", "value", "drift"]].max(axis=1) <= frame.eligible).all())
        ranks = pd.read_csv(OUT / "rank_monthly.csv", parse_dates=["entry", "exit"])
        self.assertTrue((ranks.entry < ranks.exit).all())
        self.assertEqual(ranks.entry.nunique(), len(frame) - 1)
        self.assertTrue(ranks.complete.all())
