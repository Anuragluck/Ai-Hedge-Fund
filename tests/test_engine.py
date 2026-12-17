import unittest
import numpy as np
import pandas as pd
from agents.simulator import advance, simulate
from agents.strategies import target, backtest_plan, session_order

SPEC = dict(mix={"risk21": .5, "momentum": .3, "trend": .2}, gross=.8, position=.3, capital=100000)


def bars():
    rng = np.random.default_rng(193)
    return pd.DataFrame(100 * np.exp(rng.normal(.001, .018, (335, 6)).cumsum(0)),
                        index=pd.bdate_range("2022-01-03", periods=335), columns=list("ABCDEF"))


class EngineTests(unittest.TestCase):
    def test_targets_are_capped_and_ignore_future(self):
        close = bars()
        plan = backtest_plan(close, 255, SPEC)
        self.assertGreater(len(plan), 2)
        for weights in plan.values():
            self.assertLessEqual(sum(weights.values()), .8000001)
            self.assertLessEqual(max(weights.values()), .3)
        close.iloc[255:] *= 5
        self.assertEqual(plan[close.index[255]], session_order(close, 255, SPEC, True)[0])

    def test_stepwise_replay_matches_batch(self):
        close = bars()
        opens = close * 1.01
        plan = backtest_plan(close, 255, SPEC)
        book, trades = simulate(opens, close, plan)
        cash, units = 100000., np.zeros(6, dtype=int)
        fills = []
        for i in range(255, len(close)):
            day = close.index[i]
            cash, units, equity, orders = advance(close.columns, cash, units, opens.iloc[i].values,
                close.iloc[i].values, plan.get(day), close.index[i-1], day, .0005, .0005)
            fills.extend(orders)
            self.assertEqual(book.at[day, "equity"], equity)
        self.assertEqual(trades.to_dict("records"), fills)

    def test_invalid_mandate(self):
        for mix in ({"unknown": 1}, {"equal": .9}, {"trend": -1}):
            with self.assertRaises(ValueError):
                target(bars(), dict(SPEC, mix=mix))
