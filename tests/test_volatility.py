import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from agents.panel import COUNTRIES
from agents.volatility import FEATURES, MODELS, TRAIN, feature_panel, predict, risk_plans, score


class VolatilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        days = pd.bdate_range("2008-01-01", "2014-07-15")
        cls.prices = pd.DataFrame(np.exp(np.random.default_rng(7).normal(0, .01, (len(days), 3)).cumsum(0)),
                                  index=days, columns=["AAPL", "XOM", "INDA"])
        cls.panel = feature_panel(cls.prices)

    def test_outcome_alignment_and_no_partial_month(self):
        row = self.panel.query("symbol == 'AAPL'").iloc[-2]
        realized = self.prices.AAPL.pct_change().loc[row.entry:row.outcome_at].std() * np.sqrt(252)
        self.assertAlmostEqual(row.actual, realized)
        self.assertEqual(row.signal, self.prices.index[self.prices.index.get_loc(row.entry)-1])
        self.assertTrue(self.panel.tail(3).actual.isna().all())

    def test_geographic_assets_and_future_outcomes_never_enter_fit(self):
        self.assertTrue(set(TRAIN).isdisjoint(COUNTRIES))
        def inspect(train, test):
            self.assertEqual(set(train.symbol), {"XOM", "AAPL"})
            self.assertLessEqual(train.outcome_at.max(), test.signal.min())
            return .2, .25
        with patch("agents.volatility.estimate", side_effect=inspect):
            result = predict(self.panel)
        self.assertEqual(set(result.symbol), {"XOM", "AAPL", "INDA"})

    def test_future_shock_does_not_change_first_signal_or_weight(self):
        first = predict(self.panel)
        day = first.entry.min()
        shock = self.prices.copy()
        shock.loc[day:] *= 1.5
        second = predict(feature_panel(shock))
        cols = FEATURES + MODELS
        np.testing.assert_allclose(first.loc[first.entry == day, cols], second.loc[second.entry == day, cols])
        for prices, data in [(self.prices, first), (shock, second)]:
            plans = risk_plans(prices, data, ["AAPL", "INDA"])
            for plan in plans.values():
                self.assertLessEqual(sum(plan[day].values()), 1 + 1e-9)
                self.assertGreaterEqual(min(plan[day].values()), 0)
        self.assertEqual(risk_plans(self.prices, first, ["INDA"])["NeuralVol"][day],
                         risk_plans(shock, second, ["INDA"])["NeuralVol"][day])

    def test_scoring_excludes_incomplete_label_and_preserves_pairs(self):
        frame = self.panel[self.panel.month.dt.year == 2014].copy()
        for model in MODELS:
            frame[model] = frame.actual + .01
        stats = score(frame, ["AAPL", "INDA"])
        self.assertTrue((stats.months == 6).all())
        np.testing.assert_allclose(stats.mae_pp, 1)
        np.testing.assert_allclose(stats.high, 0)
