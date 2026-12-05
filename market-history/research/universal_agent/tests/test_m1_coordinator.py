import csv
import json
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from universal_agent import m1_coordinator as m1


class M1CoordinatorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.data = self.root / "prices.csv"
        day = date(2010, 1, 4)
        with self.data.open("w", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(("date", "close"))
            value = 1000.0
            for i in range(3200):
                while day.weekday() >= 5:
                    day += timedelta(days=1)
                # Deterministic calm/noisy blocks, with periodic forward declines.
                shock = -0.04 if i % 211 == 0 and i else (0.006 if i % 17 == 0 else 0.0002)
                value *= 1 + shock
                writer.writerow((day.isoformat(), f"{value:.8f}"))
                day += timedelta(days=1)
        self.contract_path = self.root / "contract.json"
        self.state = self.root / "state"

    def tearDown(self):
        self.temp.cleanup()

    def contract(self, pit="VERIFIED"):
        return {
            "schema_version": 1, "job_id": "m1_test_job",
            "objective": "Test a fixed prior volatility indicator on chronological prices.",
            "hypothesis": "Lagged volatility predicts a five-session decline without future leakage.",
            "input_data": {"path": str(self.data.resolve()), "source": "unit fixture",
                           "sha256": m1.sha256(self.data), "minimum_rows": 1000},
            "pit": {"status": pit, "evidence": "Unit fixture availability is declared at creation",
                    "feature_uses_through": "PRIOR_CLOSE", "decision_lag_sessions": 1,
                    "required_action": "Provide reviewed availability evidence"},
            "research_period": {"start": "2010-01-04", "end": "2022-12-31"},
            "criteria": {"success": "Brier improves", "failure": "Brier does not improve",
                         "uncertainty": "Evidence is incomplete"},
            "budgets": {"max_seconds": 120, "max_model_calls": 0, "max_retries": 1},
            "permissions": {"read_paths": [str(self.data.resolve())], "network": False,
                            "production_access": False},
            "outputs": ["state.json", "final_report.json", "blocked_report.json"],
            "planner_mode": "deterministic",
            "experiment": {"lookback_sessions": 20, "horizon_sessions": 5,
                "decline_threshold": -0.03, "signal_quantile": 0.8,
                "classification_cutoff": 0.5, "train_end": "2017-12-31",
                "validation_start": "2018-01-01", "validation_end": "2022-12-31",
                "minimum_brier_improvement": 0.0}}

    def enable_repair(self, contract):
        contract["repair_policy"] = {
            "enabled": True, "max_model_calls": 2,
            "allowed_files": [
                "market-history/research/universal_agent/autonomous_loop_fixture.py"]}
        return contract

    @staticmethod
    def verified_repair(_state_dir, *, job_id, max_calls, parent_context):
        target = m1.REPO_ROOT / parent_context["allowed_files"][0]
        return {"job_id": job_id, "status": "COMPLETE",
                "final_outcome": "AUTONOMOUS_LOOP_VERIFIED",
                "parent_context": parent_context, "model_calls_reserved": max_calls,
                "actual_codex_calls": 0, "final_test": {"passed": True},
                "final_target_sha256": m1.sha256(target), "report": None,
                "report_sha256": None}

    def save(self, value):
        self.contract_path.write_text(json.dumps(value))

    def test_complete_negative_or_verified_and_resume_without_duplicate(self):
        self.save(self.contract())
        partial = m1.run(self.contract_path, self.state, max_steps=2)
        self.assertEqual(partial["status"], "DATA_CHECK")
        result = m1.run(self.contract_path, self.state)
        self.assertEqual(result["status"], "COMPLETED")
        self.assertIn(result["final_outcome"], {"COMPLETED_VERIFIED", "COMPLETED_NEGATIVE"})
        self.assertEqual([event["to"] for event in result["events"]],
                         ["PLANNING", "DATA_CHECK", "RESEARCH", "VALIDATION", "REPORT",
                          "COMPLETED"])
        attempts = dict(result["stage_attempts"])
        report_hash = result["report_sha256"]
        repeated = m1.run(self.contract_path, self.state)
        self.assertEqual(repeated["stage_attempts"], attempts)
        self.assertEqual(repeated["report_sha256"], report_hash)
        report = json.loads(Path(result["report"]).read_text())
        self.assertEqual(report["validation"]["result_sha256"],
                         report["validation"]["recomputed_sha256"])
        self.assertIn("false_alarm_rate", report["result"]["validation"])
        self.assertIn("miss_rate", report["result"]["validation"])

    def test_realistic_unverified_pit_blocks_before_research(self):
        self.save(self.contract("PIT_UNVERIFIED"))
        result = m1.run(self.contract_path, self.state)
        self.assertEqual(result["status"], "BLOCKED_DATA")
        self.assertEqual(result["final_outcome"], "BLOCKED_ACTION_REQUIRED")
        self.assertNotIn("research_result", result)
        self.assertEqual(result["evidence"]["input"]["sha256"], m1.sha256(self.data))
        self.assertEqual(json.loads(Path(result["report"]).read_text())["outcome"],
                         "BLOCKED_ACTION_REQUIRED")
        before = (self.state / "state.json").read_bytes()
        self.assertEqual(m1.run(self.contract_path, self.state)["stage_attempts"],
                         result["stage_attempts"])
        self.assertEqual((self.state / "state.json").read_bytes(), before)

    def test_codex_revise_blocks_before_data_or_research(self):
        contract = self.contract("PIT_UNVERIFIED")
        contract["research_class"] = "EXPLORATORY_NON_PIT"
        contract["planner_mode"] = "codex"
        contract["budgets"]["max_model_calls"] = 1
        self.save(contract)
        review = {"status": "REAL_CODEX_REVIEW_VERIFIED", "codex_calls": 1,
                  "response_sha256": "c" * 64, "decision": "revise",
                  "findings": ["Fix the contract"], "next_task": "DATA_CHECK"}
        with mock.patch.object(m1, "_codex_review", return_value=review):
            result = m1.run(self.contract_path, self.state)
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(result["last_error"]["category"], "CODE_ERROR")
        self.assertNotIn("research_result", result)

    def test_missing_and_changed_inputs_fail_closed(self):
        contract = self.contract()
        self.save(contract)
        self.data.unlink()
        missing = m1.run(self.contract_path, self.state)
        self.assertEqual(missing["status"], "BLOCKED_DATA")
        self.assertEqual(missing["last_error"]["category"], "DATA_MISSING")

    def test_input_hash_mismatch_is_data_not_code(self):
        contract = self.contract()
        contract["input_data"]["sha256"] = "0" * 64
        self.save(contract)
        result = m1.run(self.contract_path, self.state)
        self.assertEqual(result["status"], "BLOCKED_DATA")
        self.assertEqual(result["last_error"]["category"], "DATA_MISSING")

    def test_contract_and_input_hash_are_sealed(self):
        contract = self.contract()
        self.save(contract)
        m1.run(self.contract_path, self.state, max_steps=1)
        contract["hypothesis"] += " changed"
        self.save(contract)
        with self.assertRaisesRegex(ValueError, "Contract changed"):
            m1.run(self.contract_path, self.state)

    def test_codex_review_cannot_approve_pit_or_completion(self):
        contract = self.contract("PIT_UNVERIFIED")
        contract["planner_mode"] = "codex"
        contract["budgets"]["max_model_calls"] = 1
        self.save(contract)
        with mock.patch.object(m1, "_codex_review", return_value={
                "status": "REAL_CODEX_REVIEW_VERIFIED", "codex_calls": 1,
                "response_sha256": "a" * 64, "decision": "accept_for_exploration",
                "findings": ["PIT remains unverified"], "next_task": "DATA_CHECK"}):
            result = m1.run(self.contract_path, self.state)
        self.assertEqual(result["model_calls"], 1)
        self.assertEqual(result["status"], "BLOCKED_DATA")
        self.assertNotIn("research_result", result)

    def test_exploratory_non_pit_completes_without_pit_promotion(self):
        contract = self.contract("PIT_UNVERIFIED")
        contract["research_class"] = "EXPLORATORY_NON_PIT"
        contract["planner_mode"] = "codex"
        contract["budgets"]["max_model_calls"] = 1
        self.save(contract)
        review = {"status": "REAL_CODEX_REVIEW_VERIFIED", "codex_calls": 1,
                  "response_sha256": "b" * 64, "decision": "accept_for_exploration",
                  "findings": ["Preserve non-PIT label"],
                  "next_task": "DATA_CHECK_WITH_CODEX_FINDINGS"}
        with mock.patch.object(m1, "_codex_review", return_value=review):
            result = m1.run(self.contract_path, self.state)
        self.assertEqual(result["status"], "COMPLETED")
        self.assertEqual(result["final_outcome"], "COMPLETED_EXPLORATORY_NON_PIT")
        report = json.loads(Path(result["report"]).read_text())
        self.assertFalse(report["pit"]["pit_verified"])
        self.assertEqual(report["pit"]["status"], "EXPLORATORY_NON_PIT")
        self.assertFalse(report["result"]["uncertainty"]["strategy_performance_claim"])
        self.assertEqual(report["codex_review"]["response_sha256"], "b" * 64)

    def test_error_policy_is_bounded(self):
        self.assertEqual(set(m1.ERROR_POLICY), {"DATA_MISSING", "CODE_ERROR", "TEST_ERROR",
                                                "TIMEOUT", "ENVIRONMENT_ERROR"})
        self.assertTrue(all(item["max_attempts"] <= 2 for item in m1.ERROR_POLICY.values()))
        self.assertFalse(m1.ERROR_POLICY["DATA_MISSING"]["retryable"])

    def test_code_error_creates_child_and_resumes_parent_once(self):
        self.save(self.enable_repair(self.contract()))
        original = m1.calculate
        invocations = 0

        def fail_once(contract, rows):
            nonlocal invocations
            invocations += 1
            if invocations == 1:
                raise ValueError("reviewed repair fixture failure")
            return original(contract, rows)

        with mock.patch.object(m1, "calculate", side_effect=fail_once):
            result = m1.run(self.contract_path, self.state,
                            repair_runner=self.verified_repair)
        self.assertEqual(result["status"], "COMPLETED")
        self.assertEqual(len(result["repair_jobs"]), 1)
        repair = next(iter(result["repair_jobs"].values()))
        self.assertEqual(repair["parent_research_job_id"], "m1_test_job")
        self.assertEqual(repair["snapshot"]["stage"], "RESEARCH")
        self.assertEqual(repair["snapshot"]["contract_sha256"],
                         result["contract_sha256"])
        self.assertEqual(repair["snapshot"]["data_fingerprint"], m1.sha256(self.data))
        self.assertTrue(repair["resume_verified"])
        self.assertEqual(result["repair_model_calls_reserved"], 2)
        self.assertEqual(sum(event["to"] == "REPAIR_PENDING"
                             for event in result["events"]), 1)
        before = (self.state / "state.json").read_bytes()
        again = m1.run(self.contract_path, self.state,
                       repair_runner=lambda *_args, **_kwargs: self.fail("duplicate repair"))
        self.assertEqual(again["status"], "COMPLETED")
        self.assertEqual((self.state / "state.json").read_bytes(), before)

    def test_identical_failure_is_not_repaired_twice(self):
        self.save(self.enable_repair(self.contract()))
        calls = []

        def runner(*args, **kwargs):
            calls.append(kwargs["job_id"])
            return self.verified_repair(*args, **kwargs)

        with mock.patch.object(m1, "calculate",
                               side_effect=ValueError("persistent fixture failure")):
            result = m1.run(self.contract_path, self.state, repair_runner=runner)
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(len(calls), 1)
        self.assertIn("did not resolve", result["last_error"]["reason"])

    def test_data_failure_never_enters_code_repair(self):
        contract = self.enable_repair(self.contract())
        contract["input_data"]["sha256"] = "0" * 64
        self.save(contract)
        result = m1.run(self.contract_path, self.state,
                        repair_runner=lambda *_args, **_kwargs: self.fail("must not repair data"))
        self.assertEqual(result["status"], "BLOCKED_DATA")
        self.assertEqual(result["repair_jobs"], {})

    def test_repair_resume_blocks_on_data_fingerprint_change(self):
        self.save(self.enable_repair(self.contract()))

        def mutate_data(*args, **kwargs):
            result = self.verified_repair(*args, **kwargs)
            with self.data.open("a") as stream:
                stream.write("2099-01-01,1\n")
            return result

        with mock.patch.object(m1, "calculate", side_effect=ValueError("fixture failure")):
            result = m1.run(self.contract_path, self.state, repair_runner=mutate_data)
        self.assertEqual(result["status"], "FAILED")
        self.assertFalse(next(iter(result["repair_jobs"].values()))["resume_verified"])

    def test_enabled_repair_requires_exact_two_call_budget(self):
        contract = self.enable_repair(self.contract())
        contract["repair_policy"]["max_model_calls"] = 1
        self.save(contract)
        with self.assertRaisesRegex(ValueError, "two-call"):
            m1.run(self.contract_path, self.state)

    def test_failed_and_unverified_children_do_not_resume_parent(self):
        for child_status, expected in (("FAILED", "FAILED"),
                                       ("UNVERIFIED", "BLOCKED_REPAIR")):
            with self.subTest(child_status=child_status):
                state_dir = self.root / ("state_" + child_status.lower())
                self.save(self.enable_repair(self.contract()))

                def runner(_state_dir, *, job_id, max_calls, parent_context):
                    return {"job_id": job_id, "status": child_status,
                            "final_outcome": "FAILED", "parent_context": parent_context,
                            "model_calls_reserved": 1, "actual_codex_calls": 1,
                            "final_test": {"passed": False}}

                with mock.patch.object(
                        m1, "calculate", side_effect=ValueError("fixture failure")):
                    result = m1.run(self.contract_path, state_dir, repair_runner=runner)
                self.assertEqual(result["status"], expected)
                self.assertFalse(next(iter(
                    result["repair_jobs"].values()))["resume_verified"])


if __name__ == "__main__":
    unittest.main()
