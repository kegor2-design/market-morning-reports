"""Additional linked-worktree recovery cases using the PR's simulated roles."""
import json
import unittest

import test_bridge_handoff as handoff


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        self.case = handoff.HandoffTest()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()

    def test_revise_then_resume_once(self):
        f = self.case
        f.request["max_calls"] = 4
        f.grant.write_text(json.dumps(f.request))
        staged = f.stage()
        start = json.loads(f.record.read_bytes())
        env = f.models("source.write_text('answer = 42\\n' if 'Fix the constant' in prompt else 'answer = 40\\n')",
                       "dict(decision='revise', findings='Fix the constant') if 'AssertionError' in prompt else "
                       "dict(decision='accept', findings='Verified corrected answer')")
        f.cli("loop-resume", env=env)
        run = json.loads(f.record.read_bytes())
        self.assertEqual(run["run_id"], staged["run_id"])
        self.assertEqual(run["deadline"], start["deadline"])
        self.assertEqual((run["status"], run["calls"], run["retries"]), ("READY_FOR_PR", 4, 1))
        first, second = run["attempts"]
        self.assertEqual(first["failure_category"], "code")
        self.assertEqual(second["test"]["returncode"], 0)
        self.assertEqual(f.git("rev-parse", "HEAD^"), first["head"])
        f.cli("loop-resume", env=env)
        self.assertEqual(json.loads(f.record.read_bytes()), run)
        self.assertEqual(f.git("rev-parse", "HEAD"), run["head"])

    def test_deadline_change_stops_before_role(self):
        f = self.case
        f.stage()
        run = json.loads(f.record.read_bytes())
        run["deadline"] += 1
        f.record.write_text(json.dumps(run))
        self.assertNotEqual(f.cli_result("loop-resume", env=f.models()).returncode, 0)
        self.assertEqual(json.loads(f.record.read_bytes())["calls"], 0)
        self.assertEqual(f.git("rev-parse", "HEAD"), f.base)
