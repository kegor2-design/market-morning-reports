"""Exercise the Issue-to-revision flow using real Git commits and a local Issue fixture."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("coordinator.py").resolve()
BRANCH = "research/coordinator-pilot"
ISSUE = "https://github.com/kegor2-design/market-morning-reports/issues/123"


class CoordinatorTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-b", BRANCH)
        self.git("config", "user.name", "Coordinator test")
        self.git("config", "user.email", "coordinator@example.invalid")
        self.git("commit", "--allow-empty", "-m", "Pinned base")
        self.base = self.git("rev-parse", "HEAD")
        self.issue = self.root / "issue.json"
        self.issue.write_text(json.dumps({
            "url": ISSUE,
            "state": "OPEN",
            "title": "Implement a checked answer",
            "body": "The program must print 42.",
        }))

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo, text=True).strip()

    def cli(self, *args, code=0):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), *map(str, args)],
            cwd=self.repo, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def commit_answer(self, answer):
        (self.repo / "answer.py").write_text(f"print({answer})\n")
        self.git("add", "answer.py")
        self.git("commit", "-m", f"Answer {answer}")
        return self.git("rev-parse", "HEAD")

    def test_issue_revision_and_retest(self):
        packet = self.cli("packet", self.issue, BRANCH, self.base)
        self.assertIn(ISSUE, packet)
        self.assertIn(self.base, packet)
        self.assertIn("The program must print 42.", packet)
        first = self.commit_answer(41)
        command = [
            sys.executable, "-c",
            "import subprocess, sys; sys.exit("
            "subprocess.check_output([sys.executable, 'answer.py']).strip() != b'42')",
        ]
        failed = self.root / "failed.json"
        self.cli("test", BRANCH, failed, "--", *command, code=1)
        self.assertIn("Fix failed tests", self.cli(
            "review", ISSUE, BRANCH, self.base, failed, "accept", "Approved", code=1,
        ))
        revision = self.cli(
            "review", ISSUE, BRANCH, self.base, failed, "revise", "Print 42 rather than 41.",
        )
        self.assertIn("Revision requested", revision)
        self.assertIn(first, revision)
        final = self.commit_answer(42)
        self.assertIn("stale", self.cli(
            "review", ISSUE, BRANCH, self.base, failed, "accept", "Approved", code=1,
        ))
        passed = self.root / "passed.json"
        self.cli("test", BRANCH, passed, "--", *command)
        acceptance = self.cli(
            "review", ISSUE, BRANCH, self.base, passed, "accept", "Confirmed output 42.",
        )
        self.assertIn("Ready for draft PR", acceptance)
        self.assertIn(final, acceptance)

    def test_rejects_wrong_issue_branch_and_dirty_worktree(self):
        issue = json.loads(self.issue.read_text())
        issue["url"] = "https://github.com/other/project/issues/123"
        self.issue.write_text(json.dumps(issue))
        self.assertIn("Expected an open issue", self.cli(
            "packet", self.issue, BRANCH, self.base, code=1,
        ))
        evidence = self.root / "evidence.json"
        self.assertIn("expected branch", self.cli(
            "test", "research/other", evidence, "--", sys.executable, "-V", code=1,
        ))
        (self.repo / "untracked").touch()
        self.assertIn("clean worktree", self.cli(
            "test", BRANCH, evidence, "--", sys.executable, "-V", code=1,
        ))
        self.assertFalse(evidence.exists())

    def test_rejects_test_that_leaves_changes(self):
        evidence = self.root / "evidence.json"
        self.assertIn("clean worktree", self.cli(
            "test", BRANCH, evidence, "--", sys.executable, "-c",
            "from pathlib import Path; Path('new_file').touch()", code=1,
        ))
        self.assertFalse(evidence.exists())


if __name__ == "__main__":
    unittest.main()
