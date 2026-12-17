import unittest

import numpy as np
import pandas as pd

from agents.evidence import evidence


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        dates = pd.bdate_range("2023-01-02", "2024-05-31")
        self.opens = pd.DataFrame(100., index=dates, columns=["A", "B", "C", "SPY"])
        self.returns = pd.DataFrame({"Combined": .001, "SPY": 0.}, index=dates)
        self.entries = pd.date_range("2024-01-01", periods=5, freq="BMS")
        self.opens.loc[self.entries, "A"] = [100, 90, 99, 100, 90]
        self.opens.loc[self.entries, "C"] = [100, 110, 99, 100, 110]
        self.ranks = pd.concat([
            pd.DataFrame({"symbol": list("ABC"), "entry": day, "combined": [-1., 0., 1.],
                          "trained": i != 0, "meta_candidate": [False, False, True],
                          "meta_probability": [np.nan, np.nan, .8]})
            for i, day in enumerate(self.entries)], ignore_index=True)

    def test_no_forward_month_skipping_or_partial_month(self):
        # February predictions are missing, but January must still exit in February.
        ranks = self.ranks[self.ranks.entry != self.entries[1]]
        tables = evidence(ranks, self.opens, self.returns)
        months = tables["rank_monthly"]
        self.assertEqual(months.exit.tolist(), self.entries[[1, 3, 4]].tolist())
        self.assertAlmostEqual(months.ic.iloc[0], 1.)
        self.assertAlmostEqual(months.top_minus_universe.iloc[0], .1)
        self.assertEqual(tables["rank_summary"].set_index("trained").months.to_dict(),
                         {False: 1, True: 2})

    def test_calibration_and_missing_payoff(self):
        # Exclude both affected cohorts instead of dropping only the missing stock.
        self.opens.loc[self.entries[3], "A"] = np.nan
        tables = evidence(self.ranks, self.opens, self.returns)
        self.assertEqual(tables["rank_monthly"].complete.sum(), 2)
        calibration = tables["calibration"].iloc[0]
        self.assertEqual(calibration.predictions, 1)
        self.assertAlmostEqual(calibration.brier, .64)
        self.assertAlmostEqual(calibration["brier_constant_0.5"], .25)
        trained = tables["rank_summary"].set_index("trained").loc[True]
        self.assertAlmostEqual(trained.mean_ic, -1.)
        self.assertEqual(trained.top_hit_rate, 0.)

    def test_lagged_regimes_compounding_and_overlap_counts(self):
        self.opens.iloc[-1, -1] = 200.
        tables = evidence(self.ranks, self.opens, self.returns)
        regimes = tables["regimes"].set_index("prior_spy_vs_200d")
        self.assertNotIn("above", regimes.index)
        self.assertEqual(regimes.at["unknown", "sessions"], 200)
        annual = tables["annual"].iloc[-1]
        self.assertAlmostEqual(annual.Combined, 1.001 ** annual.sessions - 1)
        wins = tables["rolling_wins"].set_index("sessions")
        self.assertEqual(wins.at[252, "windows"], len(self.returns) - 251)
        self.assertEqual(wins.at[252, "win_rate"], 1.)
        self.assertTrue(pd.isna(wins.at[756, "win_rate"]))

    def test_ties_and_unavailable_outcomes(self):
        self.ranks["combined"] = 0.
        summary = evidence(self.ranks, self.opens, self.returns)["rank_summary"]
        self.assertTrue(summary.mean_ic.isna().all())
        self.assertTrue(summary.positive_ic_rate.isna().all())
        final = self.ranks[self.ranks.entry == self.entries[-1]]
        self.assertTrue(evidence(final, self.opens, self.returns)["rank_summary"].empty)
