from collections import defaultdict
import unittest

from agents.challenge import challenge_analyst
from experiments.decision_audit import audit


class ChallengeTests(unittest.TestCase):
    def test_conditional_effect_of_news(self):
        pairs = defaultdict(set)
        rows = list(audit())
        self.assertEqual(len(rows), 640)
        for row in rows:
            if "N/A" not in (row["technical"], row["fundamental"], row["sentiment"]):
                pairs[row["technical"], row["fundamental"]].add(row["proposal"])
        self.assertEqual(len(pairs), 9)
        self.assertEqual(sum(len(actions) > 1 for actions in pairs.values()), 4)
        self.assertFalse(any({"BUY", "SELL"} <= actions for actions in pairs.values()))

    def test_stable_policy_preserves_all_exits_and_rejects_sensitive_buys(self):
        rows = list(audit())
        for default, stable in zip(rows[::2], rows[1::2]):
            self.assertEqual(default["sold"], stable["sold"])
            self.assertEqual(stable["bought"], 0 if default["sensitive"] else default["bought"])

    def test_inconsistent_score_stops_review(self):
        with self.assertRaises(ValueError):
            challenge_analyst({"portfolio_decision": {"action": "BUY", "score": 1}})
