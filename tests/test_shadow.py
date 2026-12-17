import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from agents.market import schedule
from agents.relative import HORIZONS, REFS, SECTORS
from agents.shadow import checked, mature, record, SYMBOLS


class JournalTests(unittest.TestCase):
    def setUp(self):
        days = schedule("2025-01-30", "2025-12-31").index
        self.prices = pd.DataFrame(100., index=days, columns=SECTORS + REFS)
        self.prices.loc[days[6], "XLE"] = 105.
        self.query = pd.DataFrame([
            dict(symbol=s, horizon=str(h), signal=days[0], entry=days[1], exit=days[1+h],
                 prob_SPY=.51, prob_QQQ=.52, actual_SPY=np.nan, actual_QQQ=np.nan)
            for s in SECTORS for h in HORIZONS if h != "month"])
        self.now = pd.Timestamp("2025-01-31 14:00:00Z")  # Before winter opening auction.

    def test_no_backdating_no_overwrite_no_early_outcomes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "paper.db"
            self.assertTrue(record(path, self.query, ["price"], None, self.now))
            self.assertFalse(record(path, self.query, ["price"], None, self.now))
            with self.assertRaisesRegex(ValueError, "Conflicting"):
                record(path, self.query, ["revised"], None, self.now)
            with self.assertRaisesRegex(ValueError, "pre-open"):
                record(path, self.query, ["price"], None, self.now + pd.Timedelta(minutes=30))
            self.assertTrue(mature(path, self.prices.iloc[:6]).empty)
            result = mature(path, self.prices.iloc[:7])
            self.assertEqual(len(result), 9)
            self.assertAlmostEqual(result.set_index("symbol").loc["XLE", "actual_SPY"], .046)

    def test_incomplete_or_contaminated(self):
        for panel in (self.query.iloc[1:], self.query.assign(actual_SPY=.1),
                      self.query.assign(signal=pd.Timestamp("2025-01-29"))):
            with self.assertRaises(ValueError):
                record(":memory:", panel, [], None, self.now)

    def test_bad_prices_fail(self):
        days = schedule("2012-11-01", "2012-11-09").index
        q = pd.DataFrame(1., index=days, columns=SYMBOLS)
        checked(q, q, days[-1])
        for quotes in [q.iloc[:-1], q.drop(columns="SPY"), q.assign(XLY=np.inf), q.assign(QQQ=0.)]:
            with self.assertRaises(ValueError):
                checked(q, quotes, days[-1])
