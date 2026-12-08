import json
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from universal_agent import adaptive_research
from universal_agent.adaptive_research_verifier import verify


class AdaptiveResearchTests(unittest.TestCase):
    def _evidence_fixture(self, directory):
        root = Path(directory)
        roles = ("INITIAL_RESEARCHER", "INITIAL_REVIEWER")
        state = {"calls": []}
        for number, role in enumerate(roles, 1):
            call_dir = root / f"call_{number:02d}_{role.lower()}"
            call_dir.mkdir()
            response = {"role": role}
            (call_dir / "schema.json").write_text(json.dumps({
                "type": "object", "properties": {"role": {"type": "string"}},
                "required": ["role"], "additionalProperties": False}))
            response_path = call_dir / "response.json"
            response_path.write_text(json.dumps(response))
            manifest = {"input_sha256": f"input-{number}", "command_sha256": f"cmd-{number}"}
            manifest_path = call_dir / "execution_manifest.json"
            manifest_path.write_text(json.dumps(manifest))
            manifest_sha = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
            response_sha = hashlib.sha256(response_path.read_bytes()).hexdigest()
            request = {"job_id": adaptive_research.JOB_ID, "call_number": number,
                       "role": role, "status": "VERIFIED", "exit_code": 0,
                       "input_sha256": f"input-{number}", "response_sha256": response_sha,
                       "execution_manifest_sha256": manifest_sha}
            (call_dir / "request.json").write_text(json.dumps(request))
            state["calls"].append({"call_number": number, "role": role, "status": "VERIFIED",
                                   "exit_code": 0, "input_sha256": f"input-{number}",
                                   "response_sha256": response_sha,
                                   "execution_manifest_sha256": manifest_sha})
        return root, state, roles

    def test_final_reviewer_evidence_complete_missing_tampered_and_wrong_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            root, state, roles = self._evidence_fixture(directory)
            evidence = adaptive_research._reviewer_execution_evidence(root, state, roles)
            self.assertEqual(len(evidence), 2)
            self.assertEqual([row["role"] for row in evidence], list(roles))
            self.assertTrue(all(row["response_schema_validation"] == "PASS" for row in evidence))
            (root / "call_02_initial_reviewer/execution_manifest.json").unlink()
            with self.assertRaisesRegex(ValueError, "missing"):
                adaptive_research._reviewer_execution_evidence(root, state, roles)

        with tempfile.TemporaryDirectory() as directory:
            root, state, roles = self._evidence_fixture(directory)
            manifest = root / "call_01_initial_researcher/execution_manifest.json"
            manifest.write_text(manifest.read_text() + " ")
            with self.assertRaisesRegex(ValueError, "SHA mismatch"):
                adaptive_research._reviewer_execution_evidence(root, state, roles)

        with tempfile.TemporaryDirectory() as directory:
            root, state, roles = self._evidence_fixture(directory)
            request = root / "call_02_initial_reviewer/request.json"
            value = json.loads(request.read_text())
            value["job_id"] = "another_job"
            request.write_text(json.dumps(value))
            with self.assertRaisesRegex(ValueError, "identity or SHA mismatch"):
                adaptive_research._reviewer_execution_evidence(root, state, roles)

        with tempfile.TemporaryDirectory() as directory:
            root, state, roles = self._evidence_fixture(directory)
            state["calls"][1]["role"] = "CONTRACT_RESEARCHER"
            with self.assertRaisesRegex(ValueError, "identity or SHA mismatch"):
                adaptive_research._reviewer_execution_evidence(root, state, roles)

    def test_inventory_matches_approved_local_snapshots(self):
        value = adaptive_research.inventory()
        self.assertEqual(value["input_sha256"], adaptive_research.EXPECTED_INPUTS)
        self.assertGreater(value["paired_dates"], 7000)
        self.assertEqual(value["classification"], "EXPLORATORY_NON_PIT")

    def test_both_frozen_experiments_recompute(self):
        for candidate in sorted(adaptive_research.CANDIDATES):
            result = adaptive_research.run_experiment(candidate)
            checked = verify(result, adaptive_research.KOSPI, adaptive_research.KOSDAQ)
            self.assertTrue(checked["ok"], checked["errors"])
            self.assertEqual(len(result["folds"]), 2)
            for fold in result["folds"]:
                self.assertLess(fold["train_last_label_endpoint"], fold["validation_start"])

    def test_event_clusters_merge_overlapping_five_session_windows(self):
        rows = [{"origin_index": index, "label": index in {1, 3, 9}}
                for index in range(10)]
        self.assertEqual(adaptive_research._clusters(rows), [[1, 3], [9]])

    def test_model_context_omits_row_level_predictions_and_stays_bounded(self):
        result = adaptive_research.run_experiment("KOSPI_VOLATILITY_DRAWDOWN")
        compact = adaptive_research._model_result(result)
        self.assertNotIn("prediction_records", compact)
        prompt = adaptive_research._prompt("FOLLOWUP_RESEARCHER", {
            "first_result": compact,
            "rule": "Choose a distinct frozen candidate or stop.",
        })
        self.assertLessEqual(len(prompt), 20_000)

    def test_host_audit_uses_execution_evidence_not_model_self_attestation(self):
        roles = [
            "INITIAL_RESEARCHER", "INITIAL_REVIEWER", "CONTRACT_RESEARCHER",
            "FOLLOWUP_RESEARCHER", "FOLLOWUP_REVIEWER", "FINAL_REVIEWER",
        ]
        state = {
            "calls": [{"role": role, "status": "VERIFIED", "exit_code": 0,
                       "response_sha256": "response", "execution_manifest_sha256": "manifest"}
                      for role in roles],
            "model_decisions": {
                "initial_reviewer": {"decision": "APPROVE", "required_changes": ["audit"]},
                "contract_researcher": {"decision": "FREEZE"},
                "followup_researcher": {"decision": "RUN_FOLLOWUP",
                    "candidate_id": "KOSDAQ_RELATIVE_WEAKNESS_INCREMENTAL"},
                "followup_reviewer": {"decision": "APPROVE",
                    "candidate_id": "KOSDAQ_RELATIVE_WEAKNESS_INCREMENTAL"},
            },
            "experiment_1_contract": {"candidate_id": "KOSPI_VOLATILITY_DRAWDOWN",
                                      "reviewer_required_changes": ["audit"]},
            "experiment_1": {"result": {"conclusion": "SUPPORTED_EXPLORATORY"},
                             "verification": {"ok": True}},
            "experiment_2": {"result": {"conclusion": "INCONCLUSIVE"},
                             "verification": {"ok": True}},
            "final_review": {"decision": "INVALID"},
        }
        audit = adaptive_research._host_outcome_audit(state)
        self.assertTrue(audit["AI_COLLABORATION_VERIFIED"])
        self.assertTrue(audit["AUTONOMOUS_RESEARCH_COMPLETED"])
        self.assertTrue(audit["ADAPTIVE_RESEARCH_VERIFIED"])
        self.assertEqual(audit["final_reviewer_decision"], "INVALID")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.json"
            finalized = adaptive_research._finalize_state(path, state)
            stored = finalized["state_payload_sha256"]
            unhashed = dict(json.loads(path.read_text()))
            unhashed.pop("state_payload_sha256")
            self.assertEqual(stored, hashlib.sha256(
                adaptive_research.canonical(unhashed)).hexdigest())


if __name__ == "__main__":
    unittest.main()
