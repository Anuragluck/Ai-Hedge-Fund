import unittest
from dataclasses import replace

import numpy as np
import pandas as pd

from agents.adaptive import AdaptiveConfig, allocate, detect_regime, trailing_exits


class AdaptiveTests(unittest.TestCase):
    def setUp(self):
        self.days = pd.bdate_range("2020-01-01", periods=260)
        self.spy = pd.Series(np.linspace(100., 160., len(self.days)), index=self.days)
        self.names = list("ABCDEFGHIJKL")
        self.prices = pd.DataFrame({name: self.spy for name in self.names})
        self.scores = pd.Series(np.arange(len(self.names), dtype=float), index=self.names)
        self.cfg = AdaptiveConfig(max_weight=1., use_hrp=False, use_buffer=False)

    def test_regime_on_trend_and_shock(self):
        calm = detect_regime(self.spy)
        self.assertEqual(calm.label, "strong_bull")
        self.assertLess(calm.stress_probability, .05)
        self.spy.iloc[-1] *= .86
        shock = detect_regime(self.spy)
        self.assertGreater(shock.stress_probability, .99)
        self.assertEqual(shock.label, "crisis")
        self.assertLess(shock.exposure, calm.exposure)
        self.assertAlmostEqual(shock.drawdown, self.spy.iloc[-1] / self.spy.iloc[-2] - 1)
        self.assertAlmostEqual(allocate(self.scores, self.prices, self.spy).sum(), shock.exposure)

    def test_reject_future_or_invalid_regime(self):
        regime = detect_regime(self.spy)
        with self.assertRaises(ValueError):
            allocate(self.scores, self.prices.iloc[:-1], self.spy, regime=regime)
        with self.assertRaises(ValueError):
            detect_regime(self.spy.iloc[::-1])
        self.spy.iloc[-1] = np.nan
        with self.assertRaises(ValueError):
            detect_regime(self.spy)

    def test_caps_and_exclusions(self):
        self.prices.iloc[-10, -1] = np.nan
        self.scores["K"] = np.inf
        cfg = replace(self.cfg, max_names=3, max_weight=.20)
        w = allocate(self.scores, self.prices, self.spy, {"K": .1}, config=cfg)
        self.assertEqual(list(w[w > 0].index), list("HIJ"))
        self.assertAlmostEqual(w.sum(), .6)
        self.assertLessEqual(w.max(), .20)
        self.assertEqual(allocate({}, self.prices, self.spy).sum(), 0.)
        with self.assertRaises(ValueError):
            AdaptiveConfig(max_names=0)

    def test_hrp_diversifies_duplicate_assets_even_with_tied_scores(self):
        # A and B are identical. C has equal risk and near-zero correlation.
        t = np.arange(len(self.days)) * 2 * np.pi / 7
        series = np.column_stack((np.sin(t), np.sin(t), np.cos(t)))
        prices = pd.DataFrame(100 * np.exp(.01 * series.cumsum(0)), index=self.days, columns=list("ABC"))
        scores = pd.Series(1., index=prices.columns)
        cfg = replace(self.cfg, use_hrp=True)
        w = allocate(scores, prices, self.spy, config=cfg)
        self.assertAlmostEqual(w["A"], w["B"])
        self.assertGreater(w["C"], w["A"] * 1.7)
        reversed_w = allocate(scores, prices.iloc[:, ::-1], self.spy, config=cfg)
        pd.testing.assert_series_equal(w, reversed_w.sort_index())

    def test_volatility_target_overrides_current_position(self):
        self.prices["A"] = 100 * (1 + .04 * (np.arange(len(self.days)) % 2))
        cfg = replace(self.cfg, use_buffer=True, target_vol=.1, use_regime=False, use_hrp=True)
        w = allocate({"A": 1}, self.prices, None, {"A": 1}, config=cfg)
        observed = self.prices["A"].pct_change().tail(63).std() * np.sqrt(252)
        self.assertAlmostEqual(w["A"] * observed, .10)

    def test_cost_buffer_preserves_incumbent_without_overriding_exclusions(self):
        cfg = replace(self.cfg, max_names=1, use_buffer=True)
        old = {"K": .997}
        w = allocate(self.scores, self.prices, self.spy, old, config=cfg)
        self.assertAlmostEqual(w["K"], .997)
        free = allocate(self.scores, self.prices, self.spy, old, config=replace(cfg, cost_bps=0.))
        self.assertEqual(free["L"], 1.)
        blocked = allocate(self.scores.drop("K"), self.prices, self.spy, old, config=cfg)
        self.assertEqual(blocked["K"], 0.)

    def test_trailing_exit_uses_since_entry_peak_and_pre_shock_vol(self):
        prices = self.prices[["A", "B"]].copy()
        prices.loc[:, :] = 100.
        prices.iloc[-30] = 200.
        prices.iloc[-22:-1:2, 1] = 96.
        entries = {"A": self.days[-25], "B": self.days[-25]}
        self.assertEqual(trailing_exits(prices, entries), [])
        prices.iloc[-1] = 90.
        self.assertEqual(trailing_exits(prices, entries), ["A"])
        prices.iloc[-1] = 70.
        self.assertEqual(trailing_exits(prices, entries), ["A", "B"])
        self.assertEqual(trailing_exits(prices, {"A": self.days[-1]}), [])
        with self.assertRaises(ValueError):
            trailing_exits(prices.iloc[-24:], entries)
