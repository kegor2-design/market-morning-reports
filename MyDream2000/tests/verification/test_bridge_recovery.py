"""Additional linked-worktree recovery cases using the PR's simulated roles."""
import json
import unittest

import test_bridge_handoff as handoff
import feedback_loop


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

    def assert_stopped(self, change):
        f = self.case
        f.stage()
        run = json.loads(f.record.read_bytes())
        change(run)
        f.record.write_text(json.dumps(run))
        result = f.cli_result("loop-resume", env=f.models())
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(f.git("rev-parse", "HEAD"), f.base)
        self.assertFalse((f.record.parent / "latest-dispatch.json").exists())

    def test_removed_binding_is_not_an_ordinary_run(self):
        self.assert_stopped(lambda r: r.pop("bridge"))

    def test_clock_shift_cannot_restore_time_budget(self):
        self.assert_stopped(lambda r: r.update(started_at=r["started_at"] + 60,
                                               deadline=r["deadline"] + 60))

    def test_missing_lease(self):
        self.assert_stopped(lambda _: (self.case.record.parent / feedback_loop.BRIDGE_LEASE).unlink())

    def test_reservation_survives_checkpoint_rollback(self):
        self.assert_stopped(lambda _: (self.case.record.parent / "bridge-call-1.json").write_text("{}"))

    def test_checkpoint_cannot_claim_a_call(self):
        self.assert_stopped(lambda r: r.update(calls=1))

    def test_revocation_and_removed_binding(self):
        def revoke(run):
            self.case.grant.unlink()
            run.pop("bridge")
        self.assert_stopped(revoke)

    def test_no_restaging_after_losing_checkpoint(self):
        f = self.case
        f.stage()
        f.record.unlink()
        with self.assertRaisesRegex(ValueError, "lease"):
            f.stage()

    def test_no_standalone_test_in_bridge_worktree(self):
        f = self.case
        f.stage()
        result = f.cli_result("test", f.request["branch"], str(f.root / "output"),
                              "--", "/usr/bin/true")
        self.assertIn("staged Bridge checkpoint", result.stderr)
