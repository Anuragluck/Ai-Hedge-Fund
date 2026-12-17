import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from agents import filings


def facts(profit, filed, accession):
    data = [
        ("NetIncomeLoss", profit, "2023-01-01", "2023-12-31"),
        ("NetIncomeLoss", 10, "2022-01-01", "2022-12-31"),
        ("Assets", 100, None, "2023-12-31"),
        ("EntityPublicFloat", 200, None, "2023-06-30"),
        ("NetCashProvidedByUsedInOperatingActivities", 24, "2023-01-01", "2023-12-31"),
        ("PaymentsToAcquirePropertyPlantAndEquipment", 6, "2023-01-01", "2023-12-31"),
        ("LongTermDebtNoncurrent", 31, None, "2023-12-31"),
    ]
    return pd.DataFrame(data, columns=["tag", "val", "start", "end"]).assign(
        unit="USD", form="10-K", filed=filed, accn=accession)


class FilingTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patcher = patch.object(filings, "CACHE", Path(folder.name))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_same_filing_comparison_and_factors(self):
        data = facts(20, "2024-02-01", "a")
        amended = facts(90, "2024-02-05", "b").assign(form="10-K/A")
        summary = filings._reports(pd.concat([data, amended], ignore_index=True))
        self.assertEqual(len(summary), 1)
        row = summary.iloc[0]
        self.assertEqual(row.quality, .2)
        self.assertEqual(row.value, .1)
        self.assertEqual(row.drift, .1)
        self.assertEqual(row.low_debt, -.31)
        self.assertEqual(row.cash, .18)

    def test_asof_strictly_before_signal_and_eligible_only(self):
        days = pd.to_datetime(["2024-02-05", "2024-02-06", "2025-12-01"])
        symbols = ["AAPL", "MMM", "MSFT", "WBA"]
        for symbol, profit in zip(symbols, [10, 20, 100]):
            facts(profit, "2024-02-02", symbol).to_parquet(filings._path(filings.CIK[symbol]))
        eligible = {day: ["AAPL", "MMM", "WBA"] for day in days}
        results = filings.filing_scores(days, symbols, universe=eligible)
        self.assertNotIn("MSFT", set(results.symbol))
        first = results.loc[results.entry == days[0]]
        # Friday filing is excluded from Monday's trade, whose signal was Friday.
        self.assertTrue(first.filed.isna().all())
        second = results.loc[results.entry == days[1]].set_index("symbol")
        self.assertEqual(second.at["AAPL", "drift"], -1)
        self.assertEqual(second.at["MMM", "value"], 1)
        self.assertTrue(pd.isna(second.at["WBA", "quality"]))
        self.assertTrue(results.loc[results.entry == days[-1], "filed"].isna().all())

    def test_cache_guard_and_digest(self):
        before = filings.collection_digest()
        with self.assertRaises(FileNotFoundError):
            filings.filing_scores(["2019-10-01"], ["AAPL"])
        facts(20, "2024-02-01", "a").to_parquet(filings._path(filings.CIK["AAPL"]))
        self.assertNotEqual(before, filings.collection_digest())
        with self.assertRaises(ValueError):
            filings.filing_scores(["2024-02-03"], ["AAPL"])
