import unittest

import numpy as np
import pandas as pd

from agents.auction import CORE, allocation, execute, order, simulate
from agents.adaptive import detect_regime
from agents.relative import forecast, scorecard, REFS, SECTORS


class RelativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.days = pd.bdate_range("2010-01-01", periods=2200)
        symbols = SECTORS + REFS
        rng = np.random.default_rng(42)
        cls.prices = pd.DataFrame(100*np.exp(rng.normal(0,.01,(1900,len(symbols))).cumsum(axis=0)),
                                  index=cls.days[:1900], columns=symbols)

    def test_future_prices_cannot_affect_decision(self):
        prices = self.prices
        for h in ("month", 5, 21, 63, 126):
            full = forecast(prices, prices, self.days, h)
            when = full.entry.unique()[-8]
            i = prices.index.get_loc(when)
            live = forecast(prices.iloc[:i], prices.iloc[:i], self.days, h, live=True)
            cols = [c for c in full if not c.startswith("actual")]
            pd.testing.assert_frame_equal(full.loc[full.entry == when, cols], live.tail(9)[cols])
            self.assertTrue(live.tail(9).actual_SPY.isna().all())
            self.assertGreater(live.training_months.max(), 24)

    def test_probabilities_and_fallback(self):
        panel = forecast(self.prices, self.prices, self.days)
        self.assertFalse(panel.loc[panel.evidence_months < 24, "approved"].any())
        self.assertTrue(panel.prob_SPY.dropna().between(.01,.99).all())
        self.assertTrue(scorecard(panel).iloc[0].predictions > 0)
        picks = panel.tail(9).copy()
        regime = detect_regime(self.prices.SPY.loc[:picks.signal.iloc[0]])
        picks["approved"] = False
        self.assertEqual(allocation(picks, "Gated", regime), CORE)
        picks.loc[picks.index[:2], "approved"] = True
        self.assertEqual(allocation(picks, "Gated", regime)["SPY"], .4)
        self.assertAlmostEqual(sum(allocation(picks, "Guarded", regime).values()), 1)

    def test_price_gap_does_not_increase_order(self):
        names = pd.Index(["A", "B"])
        units = np.array([10, 0])
        delta = order(names, 0., units, np.array([10.,10.]), {"B":1.})
        self.assertEqual(delta.tolist(), [-10,9])
        for px in (5.,20.):
            cash, new = execute(0., units, delta, np.array([10.,px]), 10)
            self.assertGreaterEqual(cash,0)
            self.assertEqual(new[1], 9 if px == 5 else 4)
        with self.assertRaises(ValueError):
            order(names, 0., units, np.array([10.,10.]), {"A":1.2})

    def test_replay_costs_and_data(self):
        c = self.prices.iloc[:20].copy()
        c[:] = 100.
        r, log, cash, units = simulate(c, c, {c.index[1]: CORE, c.index[3]: CORE})
        self.assertEqual(len(log), 2)
        self.assertTrue((log.signal < log.entry).all())
        self.assertAlmostEqual((1+r).prod()*100000, 100000-log.cost.sum())
        self.assertAlmostEqual(cash + units @ c.iloc[-1].values, 99901.)
        c.iloc[-1,1] = np.nan
        with self.assertRaises(ValueError):
            simulate(c, c, {c.index[1]: CORE})
        simulate(c, c, {c.index[1]: lambda prior: CORE}, changing=True)
        c.loc[c.index[-1], "SPY"] = np.nan
        with self.assertRaisesRegex(ValueError, "held quote"):
            simulate(c, c, {c.index[1]: CORE}, changing=True)
