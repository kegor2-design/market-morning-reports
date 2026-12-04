import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from universal_agent import m2_collaboration as m2


class M2CollaborationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.state = Path(self.temp.name) / "state"
        self.contract = m2.HERE / "m2_kospi_collaboration.contract.json"

    def tearDown(self):
        self.temp.cleanup()

    @staticmethod
    def review(decision="ACCEPT", **changes):
        proposal = {
            "title": "Seal an independent chronological KOSPI validation sample",
            "hypothesis": "A frozen volatility probability mapping improves Brier score on new data.",
            "action": "EVALUATE_ON_SEALED_FUTURE_HOLDOUT",
            "data_requirement": "NEW_SEALED_POST_2025_KOSPI",
            "primary_metric": "BRIER_VS_FROZEN_TRAINING_PRIOR",
            "classification_cutoff_role": "DESCRIPTIVE_ONLY",
            "time_ordered_training": True,
            "reuse_2019_2025_for_selection_and_validation": False,
            "pit_status": "REQUIRES_VERIFICATION",
            "execution_authorized": False,
            "rejection_rule": "Reject unless the frozen forecast improves Brier score with uncertainty.",
            "next_task": "SEAL_INDEPENDENT_DATA",
            "reasons": ["The old holdout has already informed planning.",
                        "A 0.5 alert cutoff does not evaluate probability calibration."]}
        proposal.update(changes)
        text = "The observed fact requires a probability and time-order aware interpretation."
        return {"decision": decision, "assessment": {
            "low_event_rate": text, "cutoff_and_zero_alerts": text,
            "regime_vs_alert": text, "probability_vs_binary_metrics": text,
            "holdout_reuse": text, "independent_data": text,
            "time_order_and_pit": text}, "proposal": proposal}

    @staticmethod
    def caller_for(*reviews):
        calls = []
        def caller(_state, number, prompt, _timeout):
            calls.append((number, prompt))
            review = reviews[number - 1]
            return {"status": "VERIFIED", "actual_new_call": True,
                    "call_kind": "TEST_FAKE",
                    "review": review, "response_sha256": f"{number:064x}",
                    "request": {"session_id": f"session-{number}", "exit_code": 0,
                                "validation_result": "SCHEMA_VERIFIED"}}
        return calls, caller

    def test_real_and_mock_call_accounting_are_distinct_and_resume_is_idempotent(self):
        calls, caller = self.caller_for(self.review())
        first = m2.run(self.contract, self.state, model_caller=caller)
        self.assertEqual(first["status"], "BLOCKED_DATA")
        self.assertEqual(first["actual_codex_calls"], 0)
        self.assertEqual(first["model_calls_reserved"], 1)
        self.assertTrue(first["calls"][0]["actual_new_call"])
        before = (self.state / "state.json").read_bytes()
        second = m2.run(self.contract, self.state, model_caller=caller)
        self.assertEqual(len(calls), 1)
        self.assertEqual((self.state / "state.json").read_bytes(), before)
        self.assertEqual(second["collaboration_status"], "M2_COLLABORATION_VERIFIED")

    def test_revise_creates_one_followup_and_second_review(self):
        calls, caller = self.caller_for(self.review("REVISE"), self.review("ACCEPT"))
        state = m2.run(self.contract, self.state, model_caller=caller)
        self.assertEqual([number for number, _ in calls], [1, 2])
        self.assertEqual(state["revision_count"], 1)
        self.assertEqual(state["actual_codex_calls"], 0)
        self.assertEqual(state["remaining_model_calls"], 0)
        self.assertEqual(state["collaboration_status"], "M2_REPLAN_VERIFIED")
        self.assertEqual(state["research_status"], "BLOCKED_DATA")
        followup = json.loads(Path(state["approved_followup"]).read_text())
        self.assertFalse(followup["execution_authorized"])
        self.assertFalse(followup["strategy_validation_claim"])

    def test_one_call_contract_revise_stops_without_retry_and_preserves_plan(self):
        contract = m2.HERE / "m2_live_collaboration.contract.json"
        calls, caller = self.caller_for(self.review("REVISE"))
        state = m2.run(contract, self.state, model_caller=caller)
        self.assertEqual([number for number, _ in calls], [1])
        self.assertEqual(state["status"], "BLOCKED")
        self.assertEqual(state["actual_codex_calls"], 0)
        self.assertEqual(state["remaining_model_calls"], 0)
        self.assertEqual(state["collaboration_status"], "M2_COLLABORATION_VERIFIED")
        self.assertEqual(state["next_action"], "REVIEW_PROPOSED_FOLLOWUP_NO_MODEL_RETRY")
        followup = json.loads(Path(state["proposed_followup"]).read_text())
        self.assertEqual(followup["disposition"], "REVISE_REQUIRED_NO_MODEL_BUDGET")
        self.assertFalse(followup["execution_authorized"])

    def test_repeated_revise_stops_without_infinite_retry(self):
        calls, caller = self.caller_for(self.review("REVISE"), self.review("REVISE"))
        state = m2.run(self.contract, self.state, model_caller=caller)
        self.assertEqual(len(calls), 2)
        self.assertEqual(state["status"], "BLOCKED")
        self.assertEqual(state["remaining_model_calls"], 0)
        self.assertEqual(state["next_action"], "HUMAN_REVIEW_REPEATED_REVISION")

    def test_invalid_model_response_is_failed_and_not_executed(self):
        def caller(*_):
            return {"status": "INVALID_RESPONSE", "actual_new_call": True,
                    "reason": "schema rejected"}
        state = m2.run(self.contract, self.state, model_caller=caller)
        self.assertEqual(state["status"], "FAILED")
        self.assertEqual(state["final_outcome"], "FAILED")
        self.assertNotIn("approved_followup", state)

    def test_unapproved_or_promoting_proposal_is_rejected(self):
        contract, _ = m2.load_contract(self.contract)
        review = self.review(execution_authorized=True)
        with self.assertRaises(Exception):
            m2.validate_review_policy(contract, review)
        review = self.review()
        review["proposal"]["action"] = "RUN_ARBITRARY_MODEL_CODE"
        with self.assertRaises(Exception):
            m2.validate_review_policy(contract, review)

    def test_interruption_after_reservation_does_not_duplicate(self):
        calls = []
        def uncertain(_state, number, _prompt, _timeout):
            calls.append(number)
            return {"status": "UNVERIFIED", "actual_new_call": True,
                    "reason": "outcome uncertain"}
        first = m2.run(self.contract, self.state, model_caller=uncertain)
        self.assertEqual(first["status"], "BLOCKED")
        second = m2.run(self.contract, self.state, model_caller=uncertain)
        self.assertEqual(calls, [1])
        self.assertEqual(second["actual_codex_calls"], 0)

    def test_call_budget_is_reserved_before_side_effect(self):
        observed = []
        def caller(state_dir, *_):
            checkpoint = json.loads((state_dir / "state.json").read_text())
            observed.append((checkpoint["model_calls_reserved"],
                             checkpoint["remaining_model_calls"],
                             checkpoint["calls"][0]["status"]))
            return {"status": "VERIFIED", "actual_new_call": False,
                    "review": self.review(), "response_sha256": "a" * 64,
                    "request": {"session_id": None, "exit_code": 0,
                                "validation_result": "SCHEMA_VERIFIED"}}
        state = m2.run(self.contract, self.state, model_caller=caller)
        self.assertEqual(observed, [(1, 1, "RESERVED")])
        self.assertEqual(state["actual_codex_calls"], 0)
        self.assertEqual(state["model_calls_reserved"], 1)

    def test_failure_diagnostic_preserves_redacted_process_tail(self):
        diagnostic = m2._diagnostic(
            stderr="discarded-prefix-" * 400 + "\nERROR: output schema rejected",
            stdout="")
        self.assertIn("ERROR: output schema rejected", diagnostic["stderr_tail"])
        self.assertTrue(diagnostic["stderr_truncated"])
        self.assertEqual(diagnostic["max_chars_per_stream"], 4096)

    def test_unverified_evidence_continuation_is_blocked_and_idempotent(self):
        source = m2.REPO_ROOT / ".universal_private/m2-live-v2-20261205/state.json"
        before = source.read_bytes()
        out = Path(self.temp.name) / "continuation"
        digest = "f7da62db54f64893ed82ef4be360fde378b4a1884556f65c1a2e9dc6f6bcbcc3"
        plan = m2.continue_unverified_evidence(source, digest, out)
        again = m2.continue_unverified_evidence(source, digest, out)
        self.assertEqual(plan, again)
        self.assertEqual(plan["status"], "BLOCKED_ACTION_REQUIRED")
        self.assertIsNone(plan["followup_research_contract"])
        self.assertFalse(plan["automatic_checks"]["codex_output_promoted_pit"])
        self.assertTrue(all(item["classification"] for item in plan["evidence_items"]))
        self.assertEqual(source.read_bytes(), before)

    def test_unverified_evidence_continuation_rejects_changed_response(self):
        source = m2.REPO_ROOT / ".universal_private/m2-live-v2-20261205/state.json"
        with self.assertRaisesRegex(ValueError, "response hash"):
            m2.continue_unverified_evidence(source, "0" * 64,
                Path(self.temp.name) / "must-not-exist")

    def test_evidence_continuation_resume_requires_new_fingerprint(self):
        source = m2.REPO_ROOT / ".universal_private/m2-live-v2-20261205/state.json"
        out = Path(self.temp.name) / "continuation"
        digest = "f7da62db54f64893ed82ef4be360fde378b4a1884556f65c1a2e9dc6f6bcbcc3"
        m2.continue_unverified_evidence(source, digest, out)
        record = json.loads((out / "continuation.json").read_text())
        record["source_response_sha256"] = "different-evidence"
        (out / "continuation.json").write_text(json.dumps(record))
        with self.assertRaisesRegex(ValueError, "another task"):
            m2.continue_unverified_evidence(source, digest, out)


if __name__ == "__main__":
    unittest.main()
