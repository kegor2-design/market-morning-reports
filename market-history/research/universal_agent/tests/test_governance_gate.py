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

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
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


if __name__ == "__main__":
    unittest.main()
