import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from universal_agent import isolated_codex
from universal_agent import m2_collaboration as m2


class M21CodexExecutionAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.state = Path(self.temp.name) / "m2-audit"
        self.state.mkdir()
        self.prompt = "fixed audit prompt"

    def tearDown(self):
        self.temp.cleanup()

    @staticmethod
    def review():
        text = "This finding explains the fixed observation without claiming validation."
        return {"decision": "ACCEPT", "assessment": {
            "low_event_rate": text, "cutoff_and_zero_alerts": text,
            "regime_vs_alert": text, "probability_vs_binary_metrics": text,
            "holdout_reuse": text, "independent_data": text,
            "time_order_and_pit": text}, "proposal": {
            "title": "Seal a new chronological validation sample",
            "hypothesis": "A frozen volatility mapping improves Brier score on new data.",
            "action": "EVALUATE_ON_SEALED_FUTURE_HOLDOUT",
            "data_requirement": "NEW_SEALED_POST_2025_KOSPI",
            "primary_metric": "BRIER_VS_FROZEN_TRAINING_PRIOR",
            "classification_cutoff_role": "DESCRIPTIVE_ONLY",
            "time_ordered_training": True,
            "reuse_2019_2025_for_selection_and_validation": False,
            "pit_status": "REQUIRES_VERIFICATION", "execution_authorized": False,
            "rejection_rule": "Reject unless frozen Brier improvement clears uncertainty.",
            "next_task": "SEAL_INDEPENDENT_DATA",
            "reasons": ["The old holdout informed planning already.",
                        "Probability and alert metrics answer different questions."]}}

    def invoke(self, behavior):
        with patch.object(m2, "call_structured", side_effect=behavior):
            return m2.call_codex_review(self.state, 1, self.prompt, 30)

    def test_normal_exit_and_valid_structured_response(self):
        def behavior(_prompt, _schema, output_name, work_dir, **_):
            (work_dir / output_name).write_text(json.dumps(self.review()))
            (work_dir / "execution_manifest.json").write_text(json.dumps({
                "executed_schema_sha256": "schema-digest",
                "command_sha256": "command-digest",
                "codex_binary_sha256": "binary-digest",
            }))
            return SimpleNamespace(returncode=0, stdout="", stderr="thread id: session-ok")
        result = self.invoke(behavior)
        self.assertEqual(result["status"], "VERIFIED")
        self.assertTrue(result["actual_new_call"])
        self.assertEqual(result["request"]["exit_code"], 0)
        self.assertEqual(result["request"]["session_id"], "session-ok")
        self.assertEqual(result["request"]["executed_schema_sha256"], "schema-digest")
        self.assertEqual(result["request"]["command_sha256"], "command-digest")
        self.assertEqual(result["request"]["codex_binary_sha256"], "binary-digest")
        self.assertEqual(result["request"]["execution_manifest_sha256"], m2.sha256(
            self.state / "codex/call_1/execution_manifest.json"))
        self.assertEqual(result["response_sha256"], hashlib.sha256(
            (self.state / "codex/call_1/response.json").read_bytes()).hexdigest())

    def test_exit_one_with_empty_response_is_failed(self):
        def behavior(_prompt, _schema, output_name, work_dir, **_):
            (work_dir / output_name).touch()
            return SimpleNamespace(returncode=1, stdout="", stderr="")
        result = self.invoke(behavior)
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(result["request"]["exit_code"], 1)
        self.assertEqual((self.state / "codex/call_1/response.json").stat().st_size, 0)

    def test_exit_one_preserves_bounded_redacted_diagnostics(self):
        error = "prefix-" * 1000 + " token=super-secret ERROR: schema rejected"
        result = self.invoke(lambda *_args, **_kwargs: SimpleNamespace(
            returncode=1, stdout="stdout-tail", stderr=error))
        diagnostic = result["request"]["diagnostic"]
        self.assertIn("ERROR: schema rejected", diagnostic["stderr_tail"])
        self.assertNotIn("super-secret", diagnostic["stderr_tail"])
        self.assertIn("token=[REDACTED]", diagnostic["stderr_tail"])
        self.assertLessEqual(len(diagnostic["stderr_tail"]), 4096)
        self.assertTrue(diagnostic["stderr_truncated"])

    def test_bad_json_and_partial_json_are_invalid(self):
        for index, content in enumerate(("not-json", '{"decision":"ACCEPT"'), 1):
            with self.subTest(content=content):
                state = self.state.parent / f"invalid-{index}"
                state.mkdir()
                def behavior(_prompt, _schema, output_name, work_dir, **_):
                    (work_dir / output_name).write_text(content)
                    return SimpleNamespace(returncode=0, stdout="", stderr="")
                with patch.object(m2, "call_structured", side_effect=behavior):
                    result = m2.call_codex_review(state, 1, self.prompt, 30)
                self.assertEqual(result["status"], "INVALID_RESPONSE")
                self.assertEqual(result["request"]["status"], "INVALID_RESPONSE")

    def test_timeout_is_uncertain_and_preserves_partial_streams(self):
        def behavior(*_args, **_kwargs):
            raise subprocess.TimeoutExpired("fixed-runner", 30,
                output=b"partial stdout", stderr=b"token=secret timeout diagnostic")
        result = self.invoke(behavior)
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertEqual(result["request"]["execution_status"], "TIMED_OUT")
        self.assertEqual(result["request"]["error_type"], "TIMEOUT")
        self.assertIn("partial stdout", result["request"]["diagnostic"]["stdout_tail"])
        self.assertIn("token=[REDACTED]", result["request"]["diagnostic"]["stderr_tail"])

    def test_interrupted_timeout_resume_does_not_call_runner_again(self):
        first_calls = []
        def timeout(*_args, **_kwargs):
            first_calls.append(1)
            raise subprocess.TimeoutExpired("fixed-runner", 30)
        self.assertEqual(self.invoke(timeout)["status"], "UNVERIFIED")
        with patch.object(m2, "call_structured") as runner:
            second = m2.call_codex_review(self.state, 1, self.prompt, 30)
        self.assertEqual(second["status"], "UNVERIFIED")
        self.assertFalse(second["actual_new_call"])
        self.assertEqual(first_calls, [1])
        runner.assert_not_called()

    def test_verified_checkpoint_is_reused_without_runner(self):
        def behavior(_prompt, _schema, output_name, work_dir, **_):
            (work_dir / output_name).write_text(json.dumps(self.review()))
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        first = self.invoke(behavior)
        with patch.object(m2, "call_structured") as runner:
            second = m2.call_codex_review(self.state, 1, self.prompt, 30)
        self.assertEqual(second["status"], "VERIFIED")
        self.assertFalse(second["actual_new_call"])
        self.assertEqual(second["response_sha256"], first["response_sha256"])
        runner.assert_not_called()

    def test_schema_copy_is_byte_exact_and_command_is_read_only(self):
        source = m2.SCHEMA
        destination = self.state / "schema.json"
        digest = isolated_codex._write_exact_schema(source, destination)
        self.assertEqual(destination.read_bytes(), source.read_bytes())
        self.assertEqual(digest, hashlib.sha256(source.read_bytes()).hexdigest())
        fake = self.state / "fixed"
        fake.mkdir()
        (fake / "codex").write_bytes(b"audited-codex-binary")
        with patch.object(isolated_codex.shutil, "which", return_value="/usr/bin/bwrap"):
            command = isolated_codex.structured_command(
                fake / "codex", fake / "auth", fake / "config", fake / "rules",
                self.state, "response.json", self.prompt)
        self.assertIn("--sandbox", command)
        self.assertEqual(command[command.index("--sandbox") + 1], "read-only")
        self.assertIn("--ephemeral", command)
        self.assertIn("--output-schema", command)
        self.assertNotIn("--unshare-net", command)
        mount = command.index(str(destination))
        self.assertEqual(command[mount - 1:mount + 2],
                         ["--ro-bind", str(destination), "/work/schema.json"])
        isolated_codex._write_execution_manifest(
            self.state, command, fake / "codex", digest, self.prompt,
            "response.json", 30)
        isolated_codex._verify_execution_preflight(
            self.state, command, fake / "codex", digest, self.prompt,
            "response.json", 30)
        destination.write_text('{"type":"object"}')
        with self.assertRaisesRegex(RuntimeError, "schema changed"):
            isolated_codex._verify_execution_preflight(
                self.state, command, fake / "codex", digest, self.prompt,
                "response.json", 30)

    def test_m2_schema_is_provider_subset_compatible_offline(self):
        audit = m2.preflight_response_schema()
        self.assertEqual(audit["valid_probe"], "PASS")
        self.assertEqual(audit["invalid_probe"], "REJECTED")
        self.assertTrue(audit["provider_confirmation_required"])

    def test_missing_explicit_const_type_reproduces_provider_rejection(self):
        schema = json.loads(m2.SCHEMA.read_text())
        del schema["properties"]["proposal"]["properties"]["primary_metric"]["type"]
        path = self.state / "missing-type.schema.json"
        path.write_text(json.dumps(schema))
        with self.assertRaisesRegex(ValueError, "must specify an explicit supported type"):
            m2.preflight_response_schema(path)

    def test_invalid_schema_stops_before_request_or_runner(self):
        schema = json.loads(m2.SCHEMA.read_text())
        schema["properties"]["proposal"]["required"].remove("primary_metric")
        path = self.state / "invalid-required.schema.json"
        path.write_text(json.dumps(schema))
        call_state = self.state / "preflight-stop"
        with (patch.object(m2, "SCHEMA", path),
              patch.object(m2, "call_structured") as runner,
              self.assertRaisesRegex(ValueError, "required must exactly match properties")):
            m2.call_codex_review(call_state, 1, self.prompt, 30)
        self.assertFalse(call_state.exists())
        runner.assert_not_called()

    def test_global_budget_is_not_reset_by_a_new_state_directory(self):
        private = self.state.parent / "private"
        for index in (1, 2):
            prior = private / f"m2-prior-{index}"
            prior.mkdir(parents=True)
            (prior / "state.json").write_text(json.dumps({
                "job_id": "kospi_volatility_feedback_m2",
                "model_calls_reserved": 1}))
        new_state = private / "m2-new-attempt"
        with (patch.object(m2, "GLOBAL_BUDGET_LOCK", private / ".m2_global_budget"),
              patch.object(m2, "call_codex_review") as runner):
            result = m2.run(m2.HERE / "m2_kospi_collaboration.contract.json",
                            new_state)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["remaining_model_calls"], 0)
        self.assertEqual(result["model_calls_reserved"], 0)
        self.assertEqual(result["next_action"], "MODEL_BUDGET_REVIEW")
        runner.assert_not_called()


if __name__ == "__main__":
    unittest.main()
