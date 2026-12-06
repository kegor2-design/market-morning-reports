import copy
import hashlib
import json
import math
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from universal_agent.engine import canonical
from universal_agent.kospi_alert_utility import calculate
from universal_agent.kospi_alert_utility_verifier import verify
from universal_agent.kospi_decline_research import calculate as calculate_parent


class KospiAlertUtilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        rows, current, session = [], 1000.0, 0
        day = date(2010, 1, 4)
        while day <= date(2025, 12, 31):
            if day.weekday() < 5:
                shock = -0.05 if session and session % 63 == 0 else 0.00025
                current *= 1 + shock + 0.002 * math.sin(session / 13)
                rows.append({"date": day.isoformat(), "close": current})
                session += 1
            day += timedelta(days=1)
        parent_spec = {
            "horizon_sessions": 5, "decline_threshold": -0.03,
            "feature_windows": [5, 20, 60], "signal_quantile": 0.8,
            "validation_years": [2013, 2014, 2015, 2016, 2017, 2018],
            "inner_min_train_years": 2, "alert_budget_quantile": 0.9,
            "bootstrap_block_sessions": 20, "bootstrap_replicates": 50,
            "bootstrap_seed": 20261206,
            "feature_names": ["volatility_20", "return_5", "return_20",
                              "drawdown_60", "downside_rms_20"],
        }
        parent_result = calculate_parent({"experiment": parent_spec}, rows)
        parent_contract_sha = "a" * 64
        input_sha = "b" * 64
        parent = {"job_id": "parent", "contract_sha256": parent_contract_sha,
                  "input": {"sha256": input_sha}, "result": parent_result}
        cls.parent_path = Path(cls.temp.name) / "parent.json"
        cls.parent_path.write_text(json.dumps(parent, sort_keys=True))
        parent_sha = hashlib.sha256(cls.parent_path.read_bytes()).hexdigest()
        utility_spec = {**parent_spec, "kind": "kospi_decline_alert_utility_v1",
                        "parent_report_path": str(cls.parent_path),
                        "parent_report_sha256": parent_sha,
                        "parent_contract_sha256": parent_contract_sha,
                        "primary_score": "logistic_unweighted",
                        "utility_quantiles": [0.05, 0.1],
                        "cooldown_sessions": 5, "duplicate_fraction_trigger": 0.0}
        cls.rows = rows
        cls.contract = {"experiment": utility_spec,
                        "input_data": {"sha256": input_sha},
                        "permissions": {"read_paths": [str(cls.parent_path.resolve())]},
                        "budgets": {"max_model_calls": 0}}
        cls.result = calculate(cls.contract, rows)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_top_tail_overlap_and_cooldown_are_independently_recomputed(self):
        evidence = verify(self.contract, self.rows, self.result)
        self.assertTrue(evidence["ok"], evidence["errors"])
        self.assertEqual(self.result["top_score_utility"]["0.05"]["alerts"],
                         math.ceil(self.result["n"] * 0.05))
        self.assertEqual(self.result["top_score_utility"]["0.1"]["alerts"],
                         math.ceil(self.result["n"] * 0.1))
        self.assertTrue(self.result["autonomous_followup"]["experiment"]["selected"])
        self.assertEqual(self.result["ai_collaboration"]["actual_model_calls"], 0)

    def test_utility_result_tampering_fails_verification(self):
        changed = copy.deepcopy(self.result)
        changed["top_score_utility"]["0.1"]["true_positive_labels"] += 1
        evidence = verify(self.contract, self.rows, changed)
        self.assertFalse(evidence["ok"])
        self.assertTrue(evidence["errors"])

    def test_parent_hash_change_fails_closed(self):
        changed = copy.deepcopy(self.contract)
        changed["experiment"]["parent_report_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "Parent report SHA-256"):
            calculate(changed, self.rows)

    def test_result_calculation_hash_is_self_consistent(self):
        unhashed = dict(self.result)
        stored = unhashed.pop("calculation_sha256")
        self.assertEqual(stored, hashlib.sha256(canonical(unhashed)).hexdigest())


if __name__ == "__main__":
    unittest.main()
