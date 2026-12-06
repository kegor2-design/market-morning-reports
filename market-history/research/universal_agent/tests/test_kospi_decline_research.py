import copy
import math
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from universal_agent.kospi_decline_research import calculate
from universal_agent.kospi_decline_verifier import verify


class KospiDeclineResearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rows = []
        day = date(2010, 1, 4)
        close = 1000.0
        session = 0
        while day <= date(2025, 12, 31):
            if day.weekday() < 5:
                shock = -0.05 if session and session % 63 == 0 else 0.00025
                cycle = 0.002 * math.sin(session / 13)
                close *= 1 + shock + cycle
                rows.append({"date": day.isoformat(), "close": close})
                session += 1
            day += timedelta(days=1)
        spec = {
            "horizon_sessions": 5, "decline_threshold": -0.03,
            "feature_windows": [5, 20, 60], "signal_quantile": 0.8,
            "validation_years": [2013, 2014, 2015, 2016, 2017, 2018],
            "inner_min_train_years": 2, "alert_budget_quantile": 0.9,
            "bootstrap_block_sessions": 20, "bootstrap_replicates": 100,
            "bootstrap_seed": 20261206,
            "feature_names": ["volatility_20", "return_5", "return_20",
                              "drawdown_60", "downside_rms_20"],
        }
        cls.rows = rows
        cls.contract = {"experiment": spec}
        cls.result = calculate(cls.contract, rows)

    def test_purged_walk_forward_result_is_independently_recomputed(self):
        evidence = verify(self.contract, self.rows, self.result)
        self.assertTrue(evidence["ok"], evidence["errors"])
        self.assertEqual(evidence["prediction_rows"], self.result["n"])
        self.assertEqual(evidence["events"], self.result["events"])
        self.assertTrue(all(fold["train_last_label_endpoint"] < fold["validation_start"]
                            for fold in self.result["folds"]))

    def test_prediction_tampering_fails_independent_verification(self):
        changed = copy.deepcopy(self.result)
        changed["prediction_records"][0]["label"] ^= 1
        evidence = verify(self.contract, self.rows, changed)
        self.assertFalse(evidence["ok"])
        self.assertTrue(evidence["errors"])

    def test_legacy_diagnostic_reproduces_zero_alert_mechanism(self):
        diagnosis = self.result["legacy_2019_2025_diagnosis"]
        self.assertLess(diagnosis["probability_distribution"]["max"], 0.5)
        self.assertEqual(diagnosis["at_0_5"]["alerts"], 0)
        self.assertGreater(diagnosis["high_volatility_regime_count"], 0)
        self.assertNotEqual(diagnosis["high_volatility_regime_count"],
                            diagnosis["at_0_5"]["alerts"])


if __name__ == "__main__":
    unittest.main()
