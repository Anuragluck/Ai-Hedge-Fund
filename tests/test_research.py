import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd

from agents.allocation import GROSS_CAP, VOL_TARGET, WEIGHT_CAP, mandates, risk_weights
from agents.analysts import sentiment_analyst
from agents.audit import append_audit_record, verify
from agents.market import STOCKS, checked_bars, last_session
from agents.portfolio_state import apply_orders, new_portfolio
from agents.risk_manager import review_trades
from agents.simulator import metrics, paired_interval, simulate
from forward import evaluate_events


class ResearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        idx = pd.bdate_range("2007-01-02", "2014-01-15")
        noise = np.random.default_rng(16).normal(.0004, .015, (len(idx), len(STOCKS)))
        cls.prices = pd.DataFrame(100 * np.exp(noise.cumsum(axis=0)), columns=STOCKS, index=idx)
        cls.plans, cls.evidence = mandates(cls.prices, universe=STOCKS)

    def test_fit_and_targets_ignore_execution_close_and_all_future_prices(self):
        date = pd.Timestamp("2013-09-02")
        self.assertIn(date, self.plans["Blend"])
        shock = self.prices.copy()
        shock.loc[date:, "NVDA"] *= 6
        plans, _ = mandates(shock, universe=STOCKS)
        for model, targets in self.plans.items():
            for day, weights in targets.items():
                if day <= date:
                    self.assertEqual(plans[model][day], weights)

    def test_signals_use_only_prior_month_end(self):
        df = self.evidence
        self.assertTrue((df.signal_date < df.fill_date).all())
        self.assertTrue((df.signal_date.dt.month != df.fill_date.dt.month).all())
        self.assertTrue((df.training_months >= 36).all())
        for day, group in df.groupby("fill_date"):
            self.assertEqual(group.signal_date.iloc[0], self.prices.index[self.prices.index.get_loc(day) - 1])
            self.assertLessEqual(group.weight.sum(), GROSS_CAP + 1e-12)
            self.assertLessEqual(group.weight.max(), WEIGHT_CAP)
            self.assertLessEqual((group.weight > 0).sum(), 4)
            self.assertFalse(((group.weight > 0) & ((group.trend <= 0) | (group.half <= 0))).any())

    def test_covariance_scaling_and_no_leaders(self):
        prices = self.prices ** 4
        w = risk_weights(prices, STOCKS[:4])
        risk = (prices[w.index].tail(64).pct_change().dropna() @ w).std() * np.sqrt(252)
        self.assertLessEqual(risk, VOL_TARGET + 1e-10)
        self.assertTrue(risk_weights(prices, []).empty)

    def test_whole_shares_and_sells_before_purchases(self):
        dates = pd.bdate_range("2022-01-03", periods=3)
        prices = pd.DataFrame({"A": [99, 100, 110], "B": [84, 80, 100]}, index=dates)
        book, trades = simulate(prices, prices, {dates[1]: {"A": 1}, dates[2]: {"B": 1}},
                                1000, fee_bps=0, slip_bps=0)
        self.assertEqual(trades.quantity.tolist(), [10, -10, 11])
        self.assertEqual(book.equity.tolist(), [1000, 1100])
        self.assertEqual(trades.signal.iloc[0], dates[0])
        self.assertTrue((trades.cash_after >= 0).all())

    def test_opening_fill_fee_slippage_and_first_day_drawdown(self):
        idx = pd.bdate_range("2022-01-03", periods=2)
        prices = pd.DataFrame({"A": [10, 10]}, index=idx)
        book, orders = simulate(prices, prices, {idx[1]: {"A": 1}}, 100, 10, 20)
        self.assertEqual(orders.quantity.iloc[0], 9)
        self.assertAlmostEqual(book.equity.iloc[0], 100 - 90 * .002 - 90 * 1.002 * .001)
        self.assertAlmostEqual(metrics(pd.Series([-.2, .1]))["Max DD %"], -20)

    def test_invalid_inputs_fail_closed(self):
        idx = self.prices.index
        for value in [-.1, 1.5, np.nan, np.inf]:
            with self.assertRaises(ValueError):
                simulate(self.prices, self.prices, {idx[1]: {"AAPL": value}})
        with self.assertRaises(ValueError):
            simulate(self.prices, self.prices, {idx[0]: {"AAPL": 1}})

    def test_no_data_no_trade(self):
        day = self.prices.index[1]
        book, orders = simulate(self.prices, self.prices, {day: {}})
        self.assertTrue(orders.empty)
        self.assertTrue((book.equity == 100000).all())

    def test_paired_identical_returns_have_zero_gap(self):
        returns = np.random.default_rng(42).normal(size=500) / 100
        result = paired_interval(pd.DataFrame({"Blend": returns, "SPY": returns}), "SPY")
        self.assertEqual((result["Low"], result["High"]), (0, 0))


class ReliabilityTests(unittest.TestCase):
    def test_forward_scoring_waits_for_open_and_deduplicates(self):
        dates = pd.bdate_range("2026-10-01", periods=4)
        sessions = pd.DataFrame({"market_open": dates.tz_localize("UTC") + pd.Timedelta(hours=13)}, index=dates)
        events = [(pd.Timestamp(when), "A", action, 0, "N/A") for when, action in
                  [("2026-10-01 13:00Z", "BUY"), ("2026-10-01 15:30Z", "HOLD"), ("2026-10-05 17:00Z", "SELL")]]
        price = pd.DataFrame({"Open": 10., "Close": [11., 12., 13.]}, index=dates[:3])
        result = evaluate_events(events, sessions, {"A": price, "SPY": price}, 2)
        self.assertEqual(result.action.tolist(), ["BUY", "SELL"])
        self.assertEqual(result.status.tolist(), ["observed", "pending"])
        self.assertEqual(result.entry.iloc[0], dates[1].date())
        self.assertAlmostEqual(result.stock_pct.iloc[0], 30)

    def test_session_quote_separates_previous_day(self):
        from agents.quotes import quote
        idx = pd.DatetimeIndex(["2026-10-01 15:59", "2026-10-02 09:30", "2026-10-02 09:31"],
                               tz="America/New_York")
        bars = pd.DataFrame({k: [1000., 10., 20.] for k in ["Open", "High", "Low", "Close"]}, index=idx)
        bars["Volume"] = [10, 3, 1]
        with patch("agents.quotes.yf.Ticker") as ticker:
            ticker.return_value.history.return_value = bars
            output = quote("A")
        self.assertEqual(output["vwap"], 12.5)
        self.assertEqual(output["from_open"], 1.)

    def test_holiday_and_early_close_publication_buffer(self):
        self.assertEqual(last_session("2024-11-29 18:05Z"), pd.Timestamp("2024-11-27"))
        self.assertEqual(last_session("2024-11-29 18:21Z"), pd.Timestamp("2024-11-29"))

    def test_stale_gapped_or_invalid_bars_rejected(self):
        dates = pd.bdate_range("2024-11-25", periods=3)
        prices = pd.DataFrame({"Open": 10., "Close": 11.}, index=dates)
        for df in [prices.iloc[:-1], prices.drop(dates[1]), prices * np.nan, prices * 0]:
            with self.assertRaises(ValueError):
                checked_bars(df, "X", dates[-1])

    def test_invalid_quote_or_mismatch_stops_order(self):
        for value in [np.inf, np.nan, 0, 2]:
            with self.assertRaises(ValueError):
                review_trades(new_portfolio(1000), {"A": {"action": "BUY", "current_price": 1}}, {"A": value})

    def test_failed_batch_is_not_partially_applied(self):
        p = new_portfolio(100)
        o = dict(ticker="A", side="BUY", approved=True, quantity=1, signal_price=10,
                 fill_price=10, fee=0, reason="test")
        with self.assertRaises(ValueError):
            apply_orders(p, [o, dict(o, side="BAD")], {"A": 10})
        self.assertEqual(p, new_portfolio(100))

    def test_audit_verifies_legacy_prefix_and_latest_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "log"
            path.write_bytes(b'{"old":1}\n')
            append_audit_record({"run_id": "new"}, path)
            original = path.read_bytes()
            self.assertEqual(verify(path)["legacy"], 1)
            for before, after in [(b"old", b"bad"), (b"new", b"bad")]:
                path.write_bytes(original.replace(before, after))
                with self.assertRaises(ValueError):
                    verify(path)

    def test_news_outage_uses_ticker_matched_fallback(self):
        other = {"title": "unrelated", "relatedTickers": ["Y"]}
        matched = {"title": "relevant", "relatedTickers": ["X"]}
        with patch("agents.analysts.yf.Ticker", side_effect=TimeoutError), \
             patch("agents.analysts.yf.Search", return_value=Mock(news=[other, matched])), \
             patch("agents.analysts.call_structured", return_value=(None, {"error": "quota"})):
            result = sentiment_analyst({"ticker": "X"})
        self.assertEqual(result["sentiment_signal"], "N/A")
        self.assertEqual([h["title"] for h in result["sentiment_headlines"]], ["relevant"])
