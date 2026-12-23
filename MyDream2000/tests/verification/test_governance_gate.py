"""Bounded local regression tests for CLI governance startup gates."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "market-history" / "research"))
from universal_agent import governance_gate
from universal_agent.offline_worker import main as offline_main
from universal_agent.supervisor_cli import main as supervisor_main


class PolicyGateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.pins = {}
        for rel in governance_gate.PINNED_BLOBS:
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            content = ("fixture:" + rel + "\n").encode()
            path.write_bytes(content)
            self.pins[rel] = governance_gate._git_blob_sha(content)

    def test_all_canonical_documents_verified(self):
        result = governance_gate.verify_policy(self.root, expected=self.pins)
        self.assertEqual(result["status"], "POLICY_VERIFIED")
        self.assertEqual(result["documents_checked"], 5)
        self.assertFalse(result["work_authorized"])

    def test_real_pins_reject_fixture(self):
        with self.assertRaisesRegex(ValueError, "POLICY_HASH_MISMATCH"):
            governance_gate.verify_policy(self.root)

    def test_modified_document_blocked(self):
        (self.root / "AGENTS.md").write_text("modified", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "POLICY_HASH_MISMATCH"):
            governance_gate.verify_policy(self.root, expected=self.pins)

    def test_missing_document_blocked(self):
        (self.root / "AGENTS.md").unlink()
        with self.assertRaisesRegex(ValueError, "POLICY_FILE_UNAVAILABLE"):
            governance_gate.verify_policy(self.root, expected=self.pins)

    def test_symlink_blocked(self):
        (self.root / "AGENTS.md").unlink()
        (self.root / "AGENTS.md").symlink_to(self.root / "docs/agent-governance/EXECUTION.md")
        with self.assertRaisesRegex(ValueError, "POLICY_SYMLINK"):
            governance_gate.verify_policy(self.root, expected=self.pins)

    def test_incomplete_manifest_blocked(self):
        with self.assertRaisesRegex(ValueError, "POLICY_MANIFEST_INCOMPLETE"):
            governance_gate.verify_policy(self.root, expected={"AGENTS.md": self.pins["AGENTS.md"]})

    def test_relative_root_blocked(self):
        with self.assertRaisesRegex(ValueError, "POLICY_ROOT_NOT_ABSOLUTE"):
            governance_gate.verify_policy(Path("relative"), expected=self.pins)

    def test_missing_environment_blocked(self):
        with patch.dict(os.environ, {governance_gate.POLICY_ROOT_VARIABLE: ""}):
            with self.assertRaisesRegex(ValueError, "POLICY_ROOT_NOT_CONFIGURED"):
                governance_gate.require_policy_from_environment()

    def test_supervisor_execute_mode_fails_before_state(self):
        state = self.root / "supervisor-state"
        with patch.dict(os.environ, {governance_gate.POLICY_ROOT_VARIABLE: ""}), \
                patch.object(sys, "argv", ["supervisor", "run-once", "--state-dir", str(state)]):
            with contextlib.redirect_stderr(io.StringIO()) as errors:
                rc = supervisor_main()
        self.assertEqual(rc, 2)
        self.assertIn("POLICY_ROOT_NOT_CONFIGURED", errors.getvalue())
        self.assertFalse(state.exists())

    def test_supervisor_stop_still_available(self):
        state = self.root / "stop-state"
        with patch.dict(os.environ, {governance_gate.POLICY_ROOT_VARIABLE: ""}), \
                patch.object(sys, "argv", ["supervisor", "stop", "--state-dir", str(state)]):
            with contextlib.redirect_stdout(io.StringIO()) as result:
                rc = supervisor_main()
        self.assertEqual(rc, 0)
        self.assertTrue((state / "STOP").exists())
        self.assertTrue(json.loads(result.getvalue())["stop_requested"])

    def test_offline_worker_run_fails_before_state(self):
        state = self.root / "worker-state"
        with patch.dict(os.environ, {governance_gate.POLICY_ROOT_VARIABLE: ""}), \
                patch.object(sys, "argv", ["offline_worker", "run", "--state-dir", str(state),
                                           "--repo", str(self.root)]):
            with contextlib.redirect_stdout(io.StringIO()) as result:
                rc = offline_main()
        self.assertEqual(rc, 2)
        self.assertEqual(json.loads(result.getvalue())["error"], "BLOCKED_POLICY")
        self.assertFalse(state.exists())

    def test_offline_worker_stop_still_available(self):
        state = self.root / "worker-stop-state"
        with patch.dict(os.environ, {governance_gate.POLICY_ROOT_VARIABLE: ""}), \
                patch.object(sys, "argv", ["offline_worker", "stop", "--state-dir", str(state),
                                           "--repo", str(self.root)]):
            with contextlib.redirect_stdout(io.StringIO()) as output:
                rc = offline_main()
        self.assertEqual(rc, 0)
        self.assertTrue((state / "STOP").exists())
        self.assertTrue(json.loads(output.getvalue())["stop_requested"])


    def _make_evidence_fixture(self):
        data = {
            "strategy-research/strategy_queue.json": json.dumps({
                "classification": "NON_EXECUTABLE_RESEARCH_PLANNING_ONLY",
                "phase5a": "PIT_UNVERIFIED", "phase5b": "PROHIBITED", "tasks": []
            }).encode(),
            "inventory-evidence/HOST_AUTH_SSH_LEDGER_20261223.md":
                b"HOST-AUTH-01 HOST-AUTH-02 HOST-AUTH-03 HOST-SOURCE-03",
        }
        pins = {}
        for rel, raw in data.items():
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
            pins[rel] = governance_gate._git_blob_sha(raw)
        return pins

    def test_existing_host_auth_evidence_verified(self):
        pins = self._make_evidence_fixture()
        result = governance_gate.verify_prior_evidence(self.root, expected=pins)
        self.assertTrue(result["prior_host_auth_record_present"])
        self.assertFalse(result["work_authorized"])
        self.assertEqual(result["queue_gate"]["phase5a"], "PIT_UNVERIFIED")

    def test_changed_evidence_blocked(self):
        pins = self._make_evidence_fixture()
        (self.root / "strategy-research/strategy_queue.json").write_text("changed")
        with self.assertRaisesRegex(ValueError, "EVIDENCE_HASH_MISMATCH"):
            governance_gate.verify_prior_evidence(self.root, expected=pins)

    def test_missing_evidence_blocked(self):
        pins = self._make_evidence_fixture()
        (self.root / "strategy-research/strategy_queue.json").unlink()
        with self.assertRaisesRegex(ValueError, "POLICY_FILE_UNAVAILABLE"):
            governance_gate.verify_prior_evidence(self.root, expected=pins)

    def test_incomplete_evidence_manifest_blocked(self):
        pins = self._make_evidence_fixture()
        pins.pop("strategy-research/strategy_queue.json")
        with self.assertRaisesRegex(ValueError, "EVIDENCE_MANIFEST_INCOMPLETE"):
            governance_gate.verify_prior_evidence(self.root, expected=pins)

    def test_invalid_queue_blocked_even_if_hash_matches(self):
        pins = self._make_evidence_fixture()
        path = self.root / "strategy-research/strategy_queue.json"
        raw = b'{"classification":"WRONG","tasks":[]}'
        path.write_bytes(raw)
        pins["strategy-research/strategy_queue.json"] = governance_gate._git_blob_sha(raw)
        with self.assertRaisesRegex(ValueError, "EVIDENCE_QUEUE_UNTRUSTED"):
            governance_gate.verify_prior_evidence(self.root, expected=pins)

    def test_incomplete_host_auth_ledger_blocked(self):
        pins = self._make_evidence_fixture()
        path = self.root / "inventory-evidence/HOST_AUTH_SSH_LEDGER_20261223.md"
        raw = b"HOST-AUTH-01"
        path.write_bytes(raw)
        pins["inventory-evidence/HOST_AUTH_SSH_LEDGER_20261223.md"] = governance_gate._git_blob_sha(raw)
        with self.assertRaisesRegex(ValueError, "EVIDENCE_LEDGER_INCOMPLETE"):
            governance_gate.verify_prior_evidence(self.root, expected=pins)

    def test_worker_requires_evidence_even_when_policy_verified(self):
        state = self.root / "no-evidence-worker-state"
        with patch.dict(os.environ, {governance_gate.POLICY_ROOT_VARIABLE: str(self.root),
                                      governance_gate.EVIDENCE_ROOT_VARIABLE: ""}), \\
                patch.object(governance_gate, "verify_policy", return_value={"status": "POLICY_VERIFIED"}), \\
                patch.object(sys, "argv", ["offline_worker", "run", "--state-dir", str(state),
                                           "--repo", str(self.root)]):
            with contextlib.redirect_stdout(io.StringIO()) as output:
                rc = offline_main()
        self.assertEqual(rc, 2)
        self.assertEqual(json.loads(output.getvalue())["reason"], "EVIDENCE_ROOT_NOT_CONFIGURED")
        self.assertFalse(state.exists())

    def test_supervisor_requires_evidence_even_when_policy_verified(self):
        state = self.root / "no-evidence-supervisor-state"
        with patch.dict(os.environ, {governance_gate.POLICY_ROOT_VARIABLE: str(self.root),
                                      governance_gate.EVIDENCE_ROOT_VARIABLE: ""}), \\
                patch.object(governance_gate, "verify_policy", return_value={"status": "POLICY_VERIFIED"}), \\
                patch.object(sys, "argv", ["supervisor", "run-once", "--state-dir", str(state)]):
            with contextlib.redirect_stderr(io.StringIO()) as errors:
                rc = supervisor_main()
        self.assertEqual(rc, 2)
        self.assertIn("EVIDENCE_ROOT_NOT_CONFIGURED", errors.getvalue())
        self.assertFalse(state.exists())

    def test_runtime_attestation_does_not_grant_authorization(self):
        pins = self._make_evidence_fixture()
        with patch.dict(os.environ, {governance_gate.POLICY_ROOT_VARIABLE: str(self.root),
                                      governance_gate.EVIDENCE_ROOT_VARIABLE: str(self.root)}), \\
                patch.object(governance_gate, "verify_policy", return_value={"status": "POLICY_VERIFIED"}), \\
                patch.object(governance_gate, "EVIDENCE_BLOBS", pins):
            result = governance_gate.require_policy_from_environment()
        self.assertTrue(result["prior_evidence"]["evidence_loaded"])
        self.assertFalse(result["work_authorized"])


if __name__ == "__main__":
    unittest.main()
