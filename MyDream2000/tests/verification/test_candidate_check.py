"""No live model. Simulated sandbox runs only the fixed synthetic test."""
import json
from pathlib import Path
import subprocess
import sys
import time
import unittest

import candidate_check as check
import test_bridge_handoff as bridge
import test_coordinator as fixture


class CandidateTest(unittest.TestCase):
    def setUp(self):
        f = self.f = bridge.HandoffTest()
        self.addCleanup(f.doCleanups)
        f.setUp()
        # Ordinary candidate checks use a separate worktree without a model grant.
        f.grant.unlink()
        test = str(Path(fixture.AGENT).parent / "tests/test_answer.py")
        p = f.repo / test
        p.parent.mkdir()
        p.write_text("import unittest, runpy\n"
                     f"answer = runpy.run_path({fixture.AGENT!r})['answer']\n"
                     "class Answer(unittest.TestCase):\n    def test_answer(self): self.assertEqual(answer, 42)\n")
        f.git("add", test)
        f.git("commit", "-qm", "pin test")
        base = f.git("rev-parse", "HEAD")
        f.scope.write_text(json.dumps(dict(json.loads(f.scope.read_bytes()), base=base)))
        (f.repo / fixture.AGENT).write_text("answer = 42\n")
        f.git("commit", "-qam", "child")
        self.grant = f.scope.parent / check.GRANT
        self.data = dict(issue_url=fixture.ISSUE, branch=fixture.BRANCH, base=base,
                         head=f.git("rev-parse", "HEAD"), test=test, expires_at=int(time.time())+300)
        self.grant.write_text(json.dumps(self.data))
        self.grant.chmod(0o600)
        self.env = f.models()

    def call(self, mode="--check"):
        return subprocess.run([sys.executable, "-I", "-B", "-S", check.__file__, mode],
                              cwd=self.f.repo, env=self.env, text=True, capture_output=True, timeout=15)

    def test_one_shot(self):
        self.assertIn("PREFLIGHT_ONLY", self.call().stdout)
        result = self.call("--test")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("TESTED_NOT_REVIEWED", result.stdout)
        self.assertIn("already attempted", self.call("--test").stderr)

    def test_invalid_policy(self):
        for patch in (dict(expires_at=0), dict(head="0"*40), dict(test=fixture.AGENT),
                      dict(argv=["other"]), dict(branch="research/other")):
            with self.subTest(patch=patch):
                self.grant.write_text(json.dumps(dict(self.data, **patch)))
                self.assertNotEqual(self.call().returncode, 0)

    def test_policy_permissions(self):
        self.grant.chmod(0o644)
        self.assertNotEqual(self.call().returncode, 0)

    def test_extra_change(self):
        f = self.f
        (f.repo / "extra").touch()
        f.git("add", "extra")
        f.git("commit", "--amend", "-q", "--no-edit")
        self.grant.write_text(json.dumps(dict(self.data, head=f.git("rev-parse", "HEAD"))))
        self.assertIn("exact changed", self.call().stderr)

    def test_no_sandbox_fallback(self):
        self.env["PATH"] = "/usr/bin:/bin"
        self.assertNotEqual(self.call("--test").returncode, 0)
        self.assertIn("already attempted", self.call().stderr)

    def test_failed_assertion(self):
        f = self.f
        (f.repo / fixture.AGENT).write_text("answer = 39\n")
        f.git("commit", "-qam", "incorrect", "--amend")
        self.grant.write_text(json.dumps(dict(self.data, head=f.git("rev-parse", "HEAD"))))
        result = self.call("--test")
        self.assertEqual(result.returncode, 1)
        self.assertIn("TEST_UNVERIFIED", result.stdout)

    def test_scope_revoked(self):
        self.f.scope.unlink()
        self.assertNotEqual(self.call().returncode, 0)

    def test_separate_from_model_grants(self):
        self.f.grant.write_text(json.dumps(self.f.request))
        self.assertIn("dedicated worktree", self.call().stderr)
