import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from universal_agent import autonomous_problem_loop as loop


class AutonomousProblemLoopTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.state = Path(self.temp.name) / "state"

    def tearDown(self):
        self.temp.cleanup()

    @staticmethod
    def response(role, decision, source=""):
        return {"role": role, "decision": decision,
                "diagnosis": "The arithmetic operator truncates every normalized fraction to zero.",
                "target_file": loop.TARGET_REL, "replacement_source": source,
                "review": "The proposed change preserves validation and corrects normalization."}

    def test_schema_and_source_gate_reject_extra_scope(self):
        audit = loop.preflight_response_schema(loop.SCHEMA)
        self.assertEqual(audit["valid_probe"], "PASS")
        with self.assertRaisesRegex(ValueError, "cannot add imports"):
            loop._validate_source("import os\ndef normalize_allocations(weights): return weights\n")
        with self.assertRaisesRegex(ValueError, "API changed"):
            loop._validate_source("def other(weights): return weights\n")

    def test_feedback_enters_next_prompt_and_complete_resume_is_idempotent(self):
        fixed = ("\"\"\"fixture\"\"\"\n\ndef normalize_allocations(weights):\n"
                 "    values = list(weights)\n"
                 "    if not values or any(isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0 for v in values):\n"
                 "        raise ValueError('weights must be positive numbers')\n"
                 "    total = sum(values)\n    return [v / total for v in values]\n")
        calls = []
        def caller(_state, number, role, prompt):
            calls.append((number, role, prompt))
            response = (self.response(role, "PATCH", fixed) if role != "REVIEW"
                        else self.response(role, "APPROVE"))
            return {"status": "VERIFIED", "actual_new_call": True,
                    "response": response, "request": {"exit_code": 0,
                    "response_sha256": str(number) * 64,
                    "validation_result": "SCHEMA_AND_POLICY_VERIFIED"}}
        fail = {"passed": False, "exit_code": 1, "stdout": "", "stderr": "expected failure"}
        passed = {"passed": True, "exit_code": 0, "stdout": "OK", "stderr": ""}
        original = (loop.REPO_ROOT / loop.TARGET_REL).read_text()
        try:
            with patch.object(loop, "run_independent_test", side_effect=[fail, passed, passed]):
                state = loop.run(self.state, model_caller=caller)
            self.assertEqual(state["status"], "COMPLETE")
            self.assertEqual([role for _, role, _ in calls], ["IMPLEMENT", "REVIEW"])
            self.assertIn("expected failure", calls[0][2])
            before = (self.state / "state.json").read_bytes()
            again = loop.run(self.state, model_caller=caller)
            self.assertEqual(again["status"], "COMPLETE")
            self.assertEqual(len(calls), 2)
            self.assertEqual((self.state / "state.json").read_bytes(), before)
        finally:
            (loop.REPO_ROOT / loop.TARGET_REL).write_text(original)

    def test_uncertain_call_is_not_replayed(self):
        calls = []
        def caller(*_args):
            calls.append(1)
            return {"status": "UNVERIFIED", "actual_new_call": True,
                    "reason": "timeout", "request": {}}
        fail = {"passed": False, "exit_code": 1, "stdout": "", "stderr": "failure"}
        with patch.object(loop, "run_independent_test", return_value=fail):
            first = loop.run(self.state, model_caller=caller)
            second = loop.run(self.state, model_caller=caller)
        self.assertEqual(first["status"], "BLOCKED")
        self.assertEqual(second["status"], "BLOCKED")
        self.assertEqual(calls, [1])

    def test_invalid_json_and_budget_exhaustion_fail_closed(self):
        call_dir = self.state / "codex/call_1"
        call_dir.mkdir(parents=True)
        prompt = "fixed prompt"
        (call_dir / "request.json").write_text(json.dumps({
            "input_sha256": loop._digest(prompt), "schema_sha256": loop.sha256(loop.SCHEMA),
            "status": "VERIFIED", "response_sha256": loop._digest("not-json")}))
        (call_dir / "response.json").write_text("not-json")
        with self.assertRaises(json.JSONDecodeError):
            loop._call(self.state, 1, "IMPLEMENT", prompt)
        state = loop._new_state()
        state.update(status="REVISE", remaining_model_calls=0,
                     coordinator_sha256=loop.sha256(Path(loop.__file__)))
        self.state.mkdir(exist_ok=True)
        loop.write_state(self.state / "state.json", state)
        result = loop.run(self.state, model_caller=lambda *_: self.fail("must not call"))
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(result["model_calls_reserved"], 0)

    def test_parent_binding_and_two_call_budget_are_checkpointed(self):
        fixed = ("def normalize_allocations(weights):\n"
                 "    values = list(weights)\n"
                 "    if not values or any(isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0 for v in values):\n"
                 "        raise ValueError('weights must be positive numbers')\n"
                 "    return [v / sum(values) for v in values]\n")
        parent = {"parent_research_job_id": "parent", "checkpoint_sha256": "a" * 64}

        def caller(_state, number, role, _prompt):
            response = (self.response(role, "PATCH", fixed) if role == "IMPLEMENT"
                        else self.response(role, "APPROVE"))
            return {"status": "VERIFIED", "actual_new_call": False,
                    "response": response, "request": {"exit_code": 0}}

        fail = {"passed": False, "exit_code": 1, "stdout": "", "stderr": "failure"}
        passed = {"passed": True, "exit_code": 0, "stdout": "OK", "stderr": ""}
        original = (loop.REPO_ROOT / loop.TARGET_REL).read_text()
        try:
            with patch.object(loop, "run_independent_test", side_effect=[fail, passed, passed]):
                result = loop.run(self.state, model_caller=caller,
                                  job_id="parent_repair_123", max_calls=2,
                                  parent_context=parent)
            self.assertEqual(result["status"], "COMPLETE")
            self.assertEqual(result["job_id"], "parent_repair_123")
            self.assertEqual(result["parent_context"], parent)
            self.assertEqual(result["model_call_budget"], 2)
            self.assertEqual(result["remaining_model_calls"], 0)
            with self.assertRaisesRegex(RuntimeError, "binding changed"):
                loop.run(self.state, model_caller=caller,
                         job_id="different", max_calls=2, parent_context=parent)
        finally:
            (loop.REPO_ROOT / loop.TARGET_REL).write_text(original)


if __name__ == "__main__":
    unittest.main()
