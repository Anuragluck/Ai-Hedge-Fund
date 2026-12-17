"""Tests of cross-sectional features, delayed labels, and live scoring parity."""
import unittest

import numpy as np
import pandas as pd

from agents.ranking import MODELS, TemporalRanker, analysts, rank_panel


class RankingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rng = np.random.default_rng(100)
        dates = pd.bdate_range("2010-01-04", "2014-07-15")
        prices = 100 * np.exp(rng.normal(.0001, .01, (len(dates), 8)).cumsum(axis=0))
        cls.close = pd.DataFrame(prices, index=dates, columns=list("ABCDEFGH"))
        cls.opens = cls.close.shift(1) * np.exp(rng.normal(0, .004, prices.shape))
        cls.volume = pd.DataFrame(rng.integers(1, 500, prices.shape), index=dates, columns=cls.close.columns)

    def test_live_snapshot_matches_batch_with_changed_future(self):
        # At the first 2014 decision the entry open and all later bars are unknown.
        day = pd.Timestamp("2014-01-01")
        opening = self.opens.loc[:day].copy()
        opening.loc[day] = np.nan
        closing = self.close.loc[:day].copy()
        closing.loc[day] = np.nan
        snapshot = rank_panel(opening, closing, self.volume.loc[:day], models=MODELS)
        batch = rank_panel(self.opens, self.close, self.volume, models=MODELS)
        pd.testing.assert_frame_equal(snapshot, batch[batch.entry == day])
        self.assertTrue(snapshot.trained.all())
        self.assertTrue((snapshot.signal == pd.Timestamp("2013-12-31")).all())
        self.assertTrue((snapshot.train_end == pd.Timestamp("2013-11-01")).all())
        self.assertTrue((snapshot.training_months == 34).all())
        self.assertFalse({"outcome_at", "target", "outperform"}.intersection(batch))
        for name in (*MODELS, "technical", "ensemble"):
            self.assertTrue(batch[name].between(-1, 1).all())
        self.assertTrue(batch.loc[batch.meta_candidate, "meta_probability"].between(0, 1).all())
        self.assertTrue(batch.loc[~batch.meta_candidate, "meta_probability"].isna().all())

    def test_known_membership_and_listing_warmup(self):
        closing = self.close.copy()
        closing.loc[:"2013-01-25", "C"] = np.nan
        membership = {"2014-01-01": "ABC", "2014-02-03": "BCD"}
        ranks = rank_panel(self.opens, closing, universe=membership, models=("ridge",))
        self.assertEqual(ranks.symbol.tolist(), list("ABBCD"))
        self.assertFalse(ranks.trained.any())
        self.assertTrue(ranks.meta_probability.isna().all())
        self.assertTrue((ranks.ridge == ranks.technical).all())
        self.assertTrue((ranks.ensemble == ranks.technical).all())

    def test_missing_payoff_never_filters_predictions(self):
        opening = self.opens.copy()
        opening.loc["2013-11-01", "B"] = np.nan
        ranks = rank_panel(opening, self.close, start="2013-10-01", models=("ridge",))
        self.assertEqual(len(ranks[ranks.entry == "2013-10-01"]), 8)
        self.assertEqual(len(ranks[ranks.entry == "2013-11-01"]), 8)
        self.assertEqual(ranks.iloc[-1].training_months, 33)
        self.assertEqual(ranks.iloc[-1].train_end, pd.Timestamp("2013-10-01"))

    def test_ties_and_volume_confirmation(self):
        prices = self.close.tail(253).copy() * 0 + 100
        self.assertTrue((analysts(prices).technical == 0).all())
        prices.iloc[-1] = 101.
        volume = prices * 0 + 100
        volume.iloc[-1, :2] = 1000
        volume.iloc[-2, 1] = np.nan
        features = analysts(prices, volume)
        self.assertEqual(features.at["A", "breakout"], 1)
        self.assertEqual(features.at["B", "breakout"], features.at["C", "breakout"])

    def test_invalid_inputs(self):
        with self.assertRaisesRegex(ValueError, "calendar"):
            rank_panel(self.opens.iloc[::-1], self.close)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            rank_panel(self.opens, self.close, models=("ridge", "ridge"))
        with self.assertRaisesRegex(ValueError, "constituent"):
            rank_panel(self.opens, self.close, universe={"2014-01-01": "AZ"})

    def test_temporal_convolution_gradient_and_training(self):
        rng = np.random.default_rng(42)
        weeks = rng.uniform(-1., 1., (200, 16))
        target = .5 * (weeks[:, -1] - weeks[:, 0])
        weights = rng.normal(0., .15, size=64)
        direction = rng.normal(size=64)
        model = TemporalRanker()
        _, gradient = model._loss(weights, weeks, target)
        plus, _ = model._loss(weights + 1.e-6 * direction, weeks, target)
        minus, _ = model._loss(weights - 1.e-6 * direction, weeks, target)
        self.assertAlmostEqual(gradient @ direction, (plus - minus) / 2.e-6, places=7)
        model.fit(weeks[:150], target[:150])
        predicted = model.predict(weeks[150:])
        self.assertLess(np.mean((predicted - target[150:]) ** 2), .01)


if __name__ == "__main__":
    unittest.main()
