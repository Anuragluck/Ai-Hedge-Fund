import unittest
import numpy as np
import pandas as pd
from direction import observations, walk


class DirectionTests(unittest.TestCase):
    def test_purged_fits_and_separate_countries(self):
        dates = pd.bdate_range("2008-01-02", "2014-11-14")
        data = np.exp(np.random.default_rng(12).normal(0, .01, (len(dates), 3)).cumsum(0))
        prices = pd.DataFrame(data, index=dates, columns=["AAPL", "MSFT", "INDA"])
        frame = observations(prices, prices)
        result = walk(frame)
        self.assertTrue((result.train_end < pd.Timestamp("2013-01-01")).all())
        self.assertTrue((result.calibration_end < result.signal).all())
        self.assertTrue(result.calibrated.between(0, 1).all())
        self.assertTrue(result[result.signal == dates[-1]].up.isna().all())
        frame.loc[frame.symbol == "INDA", "up"] = 1.
        frame.loc[frame.signal >= "2014-01-01", "up"] = 0.
        np.testing.assert_allclose(result.calibrated, walk(frame).calibrated)
        altered = prices.copy()
        altered.loc[altered.index > result.signal.min()] *= 2
        early = walk(observations(altered, altered))
        np.testing.assert_allclose(result.calibrated.iloc[:3], early.calibrated.iloc[:3])

    def test_next_open_and_fifth_close_net_of_costs(self):
        dates = pd.bdate_range("2022-01-03", periods=265)
        o = pd.DataFrame({"AAPL": 100.}, index=dates)
        c = o.copy()
        o.iloc[253] = 110.
        c.iloc[257] = 112.
        row = observations(o,c).iloc[0]
        self.assertEqual(row.end, dates[257])
        self.assertAlmostEqual(row.net, 112 * .9995**2 / (110 * 1.0005**2) - 1)
