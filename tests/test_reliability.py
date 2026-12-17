import os
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from agents.analysts import SentimentSignal
from agents.llm_utils import call_structured
from agents.uncertainty import ranges, coverage


class ReliabilityTests(unittest.TestCase):
    def test_bands_do_not_peek(self):
        dates = pd.date_range("2014-01-01", periods=51, freq="MS")
        df = pd.DataFrame(dict(symbol="A", signal=dates[:-1], outcome_at=dates[1:],
                               actual=np.linspace(.1,.3,50), NeuralVol=.2))
        a = ranges(df)
        self.assertTrue(a.lower.iloc[:36].isna().all())
        self.assertEqual(coverage(df).at["A","months"],14)
        df.loc[36:, "actual"] = 8
        b = ranges(df)
        self.assertEqual(a.upper.iloc[36], b.upper.iloc[36])
        self.assertGreater(b.upper.iloc[-1], a.upper.iloc[-1])
        df.loc[35, "outcome_at"] = dates[42]
        with self.assertRaises(ValueError):
            ranges(df)

    @patch.dict(os.environ, {"HEDGE_FUND_LOCAL_MODEL":"stub", "GROQ_API_KEY":"private"}, clear=True)
    @patch("agents.llm_utils.HTTPConnection")
    def test_optional_local_provider(self, mock):
        reply = mock.return_value.getresponse.return_value
        reply.status = 200
        import json
        reply.read.return_value = json.dumps({"response": json.dumps({"sentiment":"NEUTRAL", "summary":"mix"})})
        result, info = call_structured(SentimentSignal, "headlines")
        self.assertEqual(result.sentiment, "NEUTRAL")
        self.assertTrue(info["ok"])
        self.assertNotIn("private", str(mock.mock_calls))
        reply.read.return_value = b"broken"
        result, info = call_structured(SentimentSignal, "headlines")
        self.assertIsNone(result)
        self.assertFalse(info["ok"])
