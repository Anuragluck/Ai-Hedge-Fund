import unittest

import numpy as np
import pandas as pd

from agents.cohort import members, monthly_universe
from agents.competition import policies, replay
from agents.selection import select
from agents.simulator import simulate


class CompetitionTests(unittest.TestCase):
    def setUp(self):
        self.days = pd.bdate_range("2021-01-01", periods=50)
        self.prices = pd.DataFrame(10., index=self.days, columns=["A", "B"])

    def test_membership(self):
        for date in pd.date_range("2014-01-01", "2026-12-01", freq="MS"):
            self.assertEqual(len(members(date)), 30)
        self.assertIn("WBA", members("2024-02-23"))
        self.assertNotIn("WBA", members("2024-02-26"))
        self.assertNotIn("GOOGL", members("2026-06-26"))
        self.assertIn("GOOGL", members("2026-06-29"))
        days = pd.to_datetime(["2020-07-31", "2020-08-03", "2020-08-31", "2020-09-01"])
        prices = pd.DataFrame(10., index=days, columns=["XOM", "CRM"])
        self.assertEqual(monthly_universe(prices), {days[1]: ["XOM"], days[3]: ["CRM"]})

    def test_matches_standard_ledger(self):
        quotes = self.prices.copy()
        quotes["B"] *= np.linspace(1., 2., 50)
        plan = {self.days[1]: {"B": .9}, self.days[20]: {"A": .5, "B": .5}}
        account = replay(quotes, quotes, plan)
        book, fills = simulate(quotes, quotes, plan)
        np.testing.assert_allclose((1 + account.returns).cumprod() * 100000, book.equity)
        pd.testing.assert_frame_equal(account.fills, fills)

    def test_quarterly_checks_membership_each_month(self):
        dates = pd.bdate_range("2020-01-01", "2021-04-05")
        prices = pd.DataFrame(10., index=dates, columns=["SPY", "A", "B"])
        entries = dates[dates.year == 2021]
        entries = entries[~entries.to_period("M").duplicated()]
        panel = pd.DataFrame({"entry": entries, "symbol": ["A", "A", "B", "B"],
                              "signal": dates[dates.get_indexer(entries) - 1], "fundamental": 0.})
        rules, _ = policies(prices, panel)
        self.assertEqual(list(rules["Quarterly"]), list(entries[[0, 2, 3]]))
        self.assertEqual(list(rules["Ensemble"]), list(entries))

    def test_missing_held_price_fails_unless_recovery_known(self):
        prices = self.prices.copy()
        prices.loc[self.days[12]:, "A"] = np.nan
        plan = {self.days[1]: {"A": .5}}
        with self.assertRaises(ValueError):
            replay(prices, prices, plan)
        account = replay(prices, prices, plan, bps=0, recoveries={self.days[12]: {"A": 0}})
        self.assertAlmostEqual(account.returns.loc[self.days[12]], -.5)
        with self.assertRaises(ValueError):
            replay(prices, prices, {**plan, self.days[20]: {"A": .4}},
                   recoveries={self.days[12]: {"A": 0}})

    def test_stop_sells_next_open_only(self):
        prices = self.prices.copy()
        prices.loc[self.days[28]:, "A"] = 8.
        prices.loc[self.days[29]:, "A"] = 7.
        book = replay(prices, prices, {self.days[25]: {"A": .4, "B": .5}}, stops=True)
        self.assertEqual(len(book.fills), 3)
        self.assertEqual(book.fills.iloc[-1].symbol, "A")
        self.assertEqual(book.fills.iloc[-1].date, self.days[29])
        self.assertLess(book.fills.iloc[-1].fill, 7.)

    def test_selection_blind_to_final_prices(self):
        days = pd.date_range("2013-12-01", "2023-12-01", freq="MS")
        prices = pd.DataFrame({"A": np.linspace(10, 20, len(days)), "B": 10.}, index=days)
        books = {name: replay(prices, prices, {d: {s: .8} for d in days[1:]})
                 for name, s in (("Combined", "B"), ("Momentum", "A"))}
        plan, info = select(prices, prices, books, trials=2)
        prices.loc["2023":, "A"] = .01
        self.assertEqual((plan, info), select(prices, prices, books, trials=2))
        self.assertEqual(plan[days[1]], {"B": .8})
        self.assertGreater(plan[days[-1]]["A"], 0)
