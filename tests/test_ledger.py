import unittest
from test_engine import SPEC, bars
from agents.ledger import connect, create, reconcile, step, stop, transaction
from agents.strategies import backtest_plan
from agents.simulator import simulate


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.c = bars()
        self.o = self.c * .99
        self.spec = dict(SPEC, symbols=self.c.columns.tolist(), since=str(self.c.index[254].date()),
                         commission_bps=5, slippage_bps=5)
        self.db = connect(":memory:")
        self.addCleanup(self.db.close)
        create(self.db, "A", self.spec)

    def test_atomic_matching_and_idempotent(self):
        book, _ = simulate(self.o, self.c, backtest_plan(self.c, 255, self.spec))
        for day, row in book.iterrows():
            preview = step(self.db, "A", self.o, self.c)
            token = preview["token"]
            result = step(self.db, "A", self.o, self.c, token)
            self.assertEqual(result["status"], "applied")
            self.assertAlmostEqual(result["record"]["equity"], row.equity)
            self.assertEqual(step(self.db, "A", self.o, self.c, token)["status"], "already applied")
        self.assertEqual(step(self.db, "A", self.o, self.c)["status"], "up to date")

    def test_halt_isolation_and_expired_approval(self):
        create(self.db, "B", self.spec)
        stop(self.db, "A", "manual")
        self.assertEqual(step(self.db, "A", self.o, self.c)["status"], "halted")
        token = step(self.db, "B", self.o, self.c)["token"]
        self.o.iloc[255] *= 2
        self.assertEqual(step(self.db, "B", self.o, self.c, token)["status"], "preview expired")
        self.assertIsNone(reconcile(self.db, "B")[1])

    def test_broker_recovery_refuses_corrupt_ledger(self):
        token = step(self.db, "A", self.o, self.c)["token"]
        step(self.db, "A", self.o, self.c, token)
        self.db.execute("UPDATE funds SET broker='{}'")
        with self.assertRaises(ValueError):
            step(self.db, "A", self.o, self.c)
        with transaction(self.db, "A"):
            reconcile(self.db, "A", repair=True)
        self.assertTrue(reconcile(self.db, "A")[3])
        self.db.execute("DELETE FROM sessions")
        with self.assertRaises(ValueError):
            reconcile(self.db, "A", repair=True)

    def test_late_failure_rolls_back(self):
        self.db.execute("CREATE TRIGGER fail BEFORE UPDATE OF broker ON funds BEGIN SELECT RAISE(ABORT,'fault'); END")
        token = step(self.db, "A", self.o, self.c)["token"]
        with self.assertRaisesRegex(Exception, "fault"):
            step(self.db, "A", self.o, self.c, token)
        self.assertIsNone(reconcile(self.db, "A")[1])
        self.assertTrue(reconcile(self.db, "A")[3])
