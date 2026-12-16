"""Real linked worktrees and test subprocesses, simulated model and sandbox."""
import json
import shutil
import unittest
import os
from pathlib import Path

import agent_scope
import bridge_handoff
import test_coordinator as fixture
import test_feedback_loop as loop


class HandoffTest(unittest.TestCase):
    git = fixture.CoordinatorTest.git
    linked_worktree = fixture.CoordinatorTest.linked_worktree
    fake_codex = fixture.CoordinatorTest.fake_codex
    cli = fixture.CoordinatorTest.cli
    cli_result = fixture.CoordinatorTest.cli_result
    models = loop.FeedbackLoopTest.models

    def setUp(self):
        fixture.CoordinatorTest.setUp(self)
        directory = self.repo / agent_scope.COORDINATOR_DIRECTORY
        directory.mkdir(parents=True)
        for name in agent_scope.TRUSTED_RUNTIME_FILES:
            shutil.copyfile(Path(__file__).with_name(name), directory / name)
        self.git("add", ".")
        self.git("commit", "-qm", "Pin test runtime")
        self.linked_worktree()
        self.record = self.scope.parent / "development-coordinator" / "feedback-loop.json"
        self.grant = self.scope.parent / bridge_handoff.GRANT
        self.request = dict(version=1, issue=json.loads(self.issue.read_bytes()), branch=fixture.BRANCH,
                            base_sha=self.base, allowed_files=[fixture.AGENT], max_calls=2,
                            max_seconds=120, test_argv=["python3", "-B", "-c",
                            f"from pathlib import Path; assert Path({fixture.AGENT!r}).read_text() == 'answer = 42\\n'"])
        self.grant.write_text(json.dumps(self.request))
        self.grant.chmod(0o600)

    def stage(self, **changes):
        previous = Path.cwd()
        try:
            os.chdir(self.repo)
            return bridge_handoff.stage(json.dumps({**self.request, **changes}))
        finally:
            os.chdir(previous)

    def test_end_to_end(self):
        result = self.stage()
        self.assertEqual(result["status"], "STAGED")
        with self.assertRaises(ValueError):
            self.stage()
        env = self.models()
        self.cli("loop-resume", env=env)
        run = json.loads(self.record.read_bytes())
        self.assertEqual((run["status"], run["calls"], run["run_id"]), ("READY_FOR_PR", 2, result["run_id"]))
        self.assertEqual(run["attempts"][0]["test"]["returncode"], 0)
        self.assertEqual(self.git("diff", "--name-only", self.base, "HEAD"), fixture.AGENT)
        self.assertEqual((self.repo / fixture.AGENT).read_text(), "answer = 42\n")
        self.cli("loop-resume", env=env)
        self.assertEqual(run, json.loads(self.record.read_bytes()))

    def test_revoke(self):
        self.stage()
        self.grant.unlink()
        result = self.cli_result("loop-resume", env=self.models())
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(json.loads(self.record.read_bytes())["calls"], 0)

    def test_drift(self):
        for change in (dict(max_seconds=121), dict(max_calls=3), dict(base_sha="b"*40),
                       dict(issue=dict(self.request["issue"], body="changed")),
                       dict(test_argv=["false"]), dict(branch="research/../x")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.stage(**change)
        self.assertFalse(self.record.exists())

    def test_private(self):
        self.grant.chmod(0o644)
        with self.assertRaises(ValueError):
            self.stage()
        self.grant.unlink()
        self.grant.symlink_to(self.scope)
        with self.assertRaises(OSError):
            self.stage()

    def test_scope(self):
        self.scope.unlink()
        with self.assertRaises(FileNotFoundError):
            self.stage()

    def test_dirty(self):
        (self.repo / fixture.AGENT).write_text("changed")
        with self.assertRaises(ValueError):
            self.stage()

    def test_checkpoint_argv_drift(self):
        self.stage()
        run = json.loads(self.record.read_bytes())
        run["test_argv"] = ["false"]
        self.record.write_text(json.dumps(run))
        result = self.cli_result("loop-resume", env=self.models())
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(json.loads(self.record.read_bytes())["calls"], 0)

    def test_duplicate_grant(self):
        raw = self.grant.read_text()
        self.grant.write_text('{"version":1,' + raw[1:])
        with self.assertRaises(ValueError):
            self.stage()
