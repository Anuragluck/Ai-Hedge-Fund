import json
import unittest

import numpy as np
import pandas as pd

from agents.validation import purged_walk_forward, validate


class ValidationTests(unittest.TestCase):
    def setUp(self):
        dates = pd.bdate_range("2018-01-01", periods=804)
        daily = np.random.default_rng(1).normal(.0008, .012, size=len(dates))
        self.panel = pd.DataFrame({"alpha": daily, "beta": daily - .002}, index=dates)

    def test_paired_intervals_cscv_and_reproducibility(self):
        result = validate(self.panel, self.panel.alpha, draws=80)
        json.dumps(result, allow_nan=False)
        self.assertEqual(result, validate(self.panel, self.panel.alpha, draws=80))
        self.assertEqual(result["cscv"], {"pbo": 0., "combinations": 70, "omitted_days": 4})
        a, b = result["strategies"].values()
        self.assertEqual(set(a["bootstrap"].values()), {0.})
        self.assertLess(b["bootstrap"]["high_pct"], 0.)
        self.assertGreater(a["deflated_sharpe"], b["deflated_sharpe"])
        self.assertGreater(result["settings"]["annual_sharpe_threshold"], 0.)
        self.assertEqual(result["walk_forward"]["metrics"], result["walk_forward"]["baseline_metrics"])

    def test_rank_reversal_and_flat_paths(self):
        panel = self.panel.copy()
        panel.iloc[402:, 1] += .004
        result = validate(panel, panel.alpha, draws=20, n_splits=2)
        self.assertEqual(result["cscv"]["pbo"], 1.)
        result = validate(panel * 0, panel.alpha, draws=20)
        self.assertEqual(result["cscv"]["pbo"], .5)
        self.assertIsNone(result["strategies"]["beta"]["deflated_sharpe"])
        json.dumps(result, allow_nan=False)

    def test_scenarios_include_first_day_drawdown(self):
        panel = self.panel.copy()
        panel["beta"] = -.01
        stress = validate(panel, panel.alpha, draws=25)["strategies"]["beta"]["monte_carlo"]
        self.assertAlmostEqual(stress["terminal_p05_pct"], 100 * (.99 ** 252 - 1))
        self.assertAlmostEqual(stress["drawdown_p05_pct"], stress["terminal_p05_pct"])
        self.assertEqual(stress["p_loss"], 1.)
        self.assertEqual(stress["p_dd20"], 1.)

    def test_no_future_or_gap_data_in_selection(self):
        original, log = purged_walk_forward(self.panel)
        self.assertEqual(log[0]["train_end"], str(self.panel.index[503]))
        pd.testing.assert_index_equal(original.index, self.panel.index[530:])
        changed = self.panel.copy()
        changed.iloc[504:, 1] += .08
        selected, altered = purged_walk_forward(changed)
        self.assertEqual(log[0], altered[0])
        pd.testing.assert_series_equal(original.iloc[:126], selected.iloc[:126])
        self.assertTrue(altered[1]["switched"])
        self.assertAlmostEqual(selected.iloc[126], (1 + changed.beta.iloc[656]) * .998 - 1)
        self.assertAlmostEqual(selected.iloc[127], changed.beta.iloc[657])

    def test_reject_invalid_panels(self):
        panel = self.panel
        for data in [panel.iloc[:530], panel.iloc[::-1], panel[["alpha", "alpha"]],
                     panel.assign(beta=np.nan), panel.assign(beta=-1), panel[["alpha"]]]:
            with self.subTest(size=data.shape), self.assertRaises(ValueError):
                validate(data, data.iloc[:, 0], draws=10)
        with self.assertRaises(ValueError):
            validate(panel, panel.alpha.shift(1))
        with self.assertRaises(ValueError):
            validate(panel, panel.alpha.iloc[1:])
        with self.assertRaises(ValueError):
            validate(panel, panel.alpha, n_splits=5)
