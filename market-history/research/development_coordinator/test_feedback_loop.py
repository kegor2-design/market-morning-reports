import hashlib
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import feedback_loop
import test_coordinator as fixtures


class FeedbackLoopTest(unittest.TestCase):
    git = fixtures.CoordinatorTest.git
    linked_worktree = fixtures.CoordinatorTest.linked_worktree
    fake_codex = fixtures.CoordinatorTest.fake_codex
    cli = fixtures.CoordinatorTest.cli
    cli_result = fixtures.CoordinatorTest.cli_result

    def setUp(self):
        fixtures.CoordinatorTest.setUp(self)
        self.linked_worktree()
        self.record = self.scope.parent / "development-coordinator" / "feedback-loop.json"
        self.command = ["python3", "-B", "-c",
                        f"from pathlib import Path; assert Path({fixtures.AGENT!r}).read_text() == 'answer = 42\\n'"]

    def models(self, implementation=None, review=None):
        source = "source = Path(" + repr(fixtures.AGENT) + ")\n"
        if implementation is None:
            implementation = "source.write_text('answer = 42\\n')"
        review = review or "dict(decision='accept', findings='Checked the change and the acceptance test.')"
        body = ("prompt = sys.stdin.read()\n"
                "if '--output-last-message' in sys.argv:\n"
                "    assert 'Independently review' in prompt and 'test_log' in prompt\n"
                "    assert not list(Path('.').iterdir())\n"
                f"    Path(sys.argv[sys.argv.index('--output-last-message')+1]).write_text(json.dumps({review}))\n"
                "    sys.exit(0)\n" + source + implementation)
        env = self.fake_codex(body)
        # Execute the real pinned test program. Isolation itself needs the live kernel/CLI check.
        shim = self.root / "codex"
        shim.write_text(shim.read_text().replace(
            "if 'sandbox' in sys.argv[1:]: sys.exit(0)",
            "if 'sandbox' in sys.argv[1:]:\n"
            "    args = sys.argv[sys.argv.index('--')+1:]\n"
            "    if args[0] == '/usr/bin/env':\n"
            "        os.chdir(sys.argv[sys.argv.index('-C')+1]); os.execv(args[0], args)\n"
            "    sys.exit(0)"))
        return env

    def args(self, *options):
        return ("loop", self.issue, fixtures.BRANCH, self.base, "--worktree", self.repo,
                "--test-argv", json.dumps(self.command), *options)

    def launch(self, env, *options, code=0):
        self.cli(*self.args(*options), env=env, code=code)
        return json.loads(self.record.read_bytes())

    def test_first_pass_and_repeated_resume(self):
        env = self.models()
        run = self.launch(env)
        self.assertEqual((run["status"], run["calls"], run["retries"]), ("READY_FOR_PR", 2, 0))
        self.assertEqual(run["head"], self.git("rev-parse", "HEAD"))
        self.assertEqual(run["changed_files"], [fixtures.AGENT])
        self.assertEqual(run["attempts"][0]["test"]["returncode"], 0)
        self.cli("loop-resume", env=env)
        self.assertEqual(run, json.loads(self.record.read_bytes()))

    def test_failing_test_feedback_then_pass(self):
        env = self.models("source.write_text('answer = 42\\n' if 'Fix the constant' in prompt else 'answer = 40\\n')",
                          "dict(decision='revise', findings='Fix the constant') if 'AssertionError' in prompt else "
                          "dict(decision='accept', findings='Verified corrected answer')")
        run = self.launch(env)
        a, b = run["attempts"]
        self.assertEqual((run["calls"], run["retries"]), (4, 1))
        self.assertEqual(a["failure_category"], "code")
        self.assertEqual(b["test"]["outcome"], "passed")
        self.assertEqual(self.git("rev-parse", "HEAD^"), a["head"])
        self.assertEqual(json.loads(self.scope.read_text())["base"], self.base)

    def test_diff_check_forces_revision(self):
        self.command = ["python3", "-c", f"import runpy; assert runpy.run_path({fixtures.AGENT!r})['answer'] == 42"]
        env = self.models("source.write_text('answer = 42' + ('' if 'trailing whitespace' in prompt else '  ') + '\\n')")
        run = self.launch(env)
        first, second = run["attempts"]
        self.assertEqual(first["test"]["returncode"], 0)
        self.assertNotEqual(first["diff_check"]["returncode"], 0)
        self.assertEqual(second["diff_check"]["returncode"], 0)

    def test_missing_input(self):
        missing = str(Path(fixtures.AGENT).with_name("absent.py"))
        run = self.launch(self.models(), "--test-input", missing, code=1)
        self.assertEqual(run["status"], "BLOCKED_ENV")
        self.assertIn(missing, run["cause"]["reason"])
        self.assertEqual((run["calls"], run["head"]), (0, self.base))

    def test_scope_violation(self):
        run = self.launch(self.models("source.write_text('bad'); Path('forbidden').touch()"), code=1)
        self.assertEqual(run["cause"]["category"], "permission")
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)
        self.assertIn("forbidden", run["cause"]["reason"])
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_no_change(self):
        run = self.launch(self.models("print('PASS')"), code=1)
        self.assertEqual(run["status"], "FAILED")
        self.assertEqual(run["attempts"][0]["dispatch"]["outcome"], "TASK_NOT_COMPLETED")

    def test_failed_regressions_override_accept_and_exhaust_retries(self):
        run = self.launch(self.models("source.write_text(source.read_text() + '# wrong\\n')"), code=1)
        self.assertEqual((run["status"], run["calls"], run["retries"]), ("FAILED", 6, 2))
        self.assertTrue(all(a["test"]["returncode"] for a in run["attempts"]))

    def test_durable_receipt_and_scrubbed_test_environment(self):
        evidence = self.root / "private"
        evidence.mkdir(mode=0o700)
        self.command = ["python3", "-B", "-c", "import os; assert 'OPENAI_API_KEY' not in os.environ"]
        run = self.launch(self.models(), "--evidence-dir", str(evidence))
        self.assertTrue(Path(run["attempts"][0]["receipt"]).is_relative_to(evidence))
        self.assertEqual(run["status"], "READY_FOR_PR")

    def test_inference_process_failure(self):
        run = self.launch(self.models("print('model disconnected'); sys.exit(9)"), code=1)
        self.assertEqual(run["cause"]["category"], "model")
        self.assertEqual(run["attempts"][0]["dispatch"]["execution"]["returncode"], 9)

    def test_budget(self):
        run = self.launch(self.models(), "--max-calls", "1", code=1)
        self.assertEqual((run["calls"], run["cause"]["category"]), (1, "budget"))

    def test_completed_resume_checks_candidate_again(self):
        env = self.models()
        self.launch(env)
        (self.repo / fixtures.AGENT).write_text("answer = 0")
        self.cli("loop-resume", env=env, code=1)
        self.assertEqual(json.loads(self.record.read_bytes())["status"], "BLOCKED")

    def test_empty_regression_suite(self):
        self.command = ["python3", "-B", "-m", "unittest", "discover"]
        run = self.launch(self.models(), code=1)
        self.assertEqual(run["cause"]["category"], "test")

    def test_deadline(self):
        run = self.launch(self.models("time.sleep(10)"), "--timeout", "1", code=1)
        self.assertEqual(run["cause"]["category"], "budget")
        self.assertLess(time.time() - run["started_at"], 4)

    def test_invalid_review(self):
        run = self.launch(self.models(review="dict(decision='accept', allowed_files=['prod.py'])"), code=1)
        self.assertEqual(run["cause"]["category"], "model")

    def test_external_criterion_review_and_workflow_gate(self):
        name = "Independent workflow oracle"
        issue = json.loads(self.issue.read_bytes())
        issue["body"] += " Completion requires the Independent workflow oracle and READY_FOR_PR."
        self.issue.write_text(json.dumps(issue))
        review = ("dict(decision='accept', findings='Code verified, oracle pending') "
                  "if 'coordinator_checks' in prompt and 'Independent workflow oracle' in prompt "
                  "else dict(decision='block', findings='External evidence missing')")
        run = self.launch(self.models(review=review), "--workflow-check", name, json.dumps(self.command))
        result = run["attempts"][0]["workflow_results"][name]
        self.assertEqual(run["completion"]["workflow_run_ids"][name], result["test"]["run_id"])
        self.assertNotEqual(result["test"]["run_id"], run["completion"]["acceptance_run_id"])
        self.assertEqual(result["test"]["head"], run["completion"]["head"])
        self.assertEqual((run["calls"], run["retries"]), (2, 0))

    def test_unavailable_workflow_evidence_blocks_accepted_code(self):
        run = self.launch(self.models(), "--workflow-check", "Full system suite", "null", code=1)
        self.assertEqual((run["reviewer"]["decision"], run["cause"]["category"]), ("accept", "evidence"))
        self.assertIn("Full system suite", run["cause"]["reason"])
        self.assertNotIn("completion", run)
        args = ("review", fixtures.ISSUE, fixtures.BRANCH, self.base, run["attempts"][0]["receipt"], "accept", "OK")
        self.assertIn("loop-resume", self.cli(*args, code=1))

    def test_failing_workflow_receipt_blocks(self):
        cmd = ["python3", "-c", "raise SystemExit(9)"]
        run = self.launch(self.models(), "--workflow-check", "oracle", json.dumps(cmd), code=1)
        self.assertEqual(run["attempts"][0]["workflow_results"]["oracle"]["test"]["returncode"], 9)
        self.assertEqual((run["status"], run["cause"]["phase"]), ("BLOCKED", "complete"))

    def test_unmapped_evidence_cannot_be_accepted(self):
        env = self.models(review="dict(decision='unverified', findings='Unmapped requirement: full suite')")
        run = self.launch(env, code=1)
        self.assertEqual((run["status"], run["cause"]["category"]), ("BLOCKED", "evidence"))

    def test_genuine_code_block_is_preserved(self):
        env = self.models(review="dict(decision='block', findings='Required edge case is missing')")
        run = self.launch(env, code=1)
        self.assertEqual(run["status"], "BLOCKED")
        self.assertIn("edge case", run["cause"]["reason"])

    def test_resume_rejects_replaced_review_execution(self):
        env = self.models()
        run = self.launch(env)
        record = Path(run["attempts"][-1]["review_execution"])
        review = json.loads(record.read_bytes())
        review["head"] = self.base
        record.write_text(json.dumps(review))
        self.cli("loop-resume", env=env, code=1)
        final = json.loads(self.record.read_bytes())
        self.assertEqual((final["cause"]["category"], final["calls"]), ("evidence", 2))
        self.assertNotIn("completion", final)

    def test_resume_rejects_swapped_workflow_receipt(self):
        env = self.models()
        run = self.launch(env, "--workflow-check", "oracle", json.dumps(self.command))
        attempt = run["attempts"][0]
        Path(attempt["workflow_results"]["oracle"]["receipt"]).write_bytes(Path(attempt["receipt"]).read_bytes())
        self.cli("loop-resume", env=env, code=1)
        self.assertEqual(json.loads(self.record.read_bytes())["cause"]["category"], "evidence")

    def test_interrupted_review_resumes_with_original_test_and_budget(self):
        marker = self.root / "review-interrupted"
        # Hold the fake reviewer at a known boundary. Also reproduce shells that
        # start background commands with SIGINT ignored across exec.
        env = self.models(review=f"(Path({str(marker)!r}).touch(), time.sleep(12))[1]")
        old = signal.signal(signal.SIGINT, signal.SIG_IGN)
        try:
            proc = subprocess.Popen([sys.executable, "-B", fixtures.SCRIPT, *map(str, self.args("--timeout", "15"))],
                                    cwd=self.repo, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        finally:
            signal.signal(signal.SIGINT, old)
        try:
            deadline = time.monotonic() + 10
            while not marker.exists() and time.monotonic() < deadline and proc.poll() is None:
                time.sleep(0.01)
            self.assertTrue(marker.exists(), "Reviewer did not reach its execution barrier.")
            reserved = json.loads(self.record.read_bytes())
            self.assertEqual((reserved["phase"], reserved["calls"]), ("review", 2))
            proc.send_signal(signal.SIGINT)
            output, _ = proc.communicate(timeout=5)
            self.assertEqual(proc.returncode, 130, output)
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.communicate()
        partial = json.loads(self.record.read_bytes())
        self.assertEqual(partial, reserved)
        self.cli("loop-resume", env=self.models())
        run = json.loads(self.record.read_bytes())
        self.assertEqual((run["calls"], run["status"]), (3, "READY_FOR_PR"))
        self.assertEqual(partial["attempts"][0]["receipt"], run["attempts"][0]["receipt"])

    def prepare_self_development(self):
        directory = self.repo / feedback_loop.scope.COORDINATOR_DIRECTORY
        directory.mkdir(parents=True)
        runtime = Path(feedback_loop.__file__).parent
        for name in feedback_loop.scope.TRUSTED_RUNTIME_FILES:
            (directory / name).write_bytes((runtime / name).read_bytes())
        self.git("add", str(directory))
        self.git("commit", "-qm", "Fixture trusted Coordinator baseline")
        self.base = self.git("rev-parse", "HEAD")
        agent_grant = json.loads(self.scope.read_text())
        self.scope.write_text(json.dumps({**agent_grant, "base": self.base}))
        target = feedback_loop.scope.COORDINATOR_DIRECTORY + "feedback_loop.py"
        approval = self.scope.parent / feedback_loop.scope.SELF_DEVELOPMENT_APPROVAL
        approval.write_text(json.dumps({"issue_url": fixtures.ISSUE, "branch": fixtures.BRANCH,
                                        "base": self.base, "allowed_files": [target]}))
        approval.chmod(0o600)
        self.command = ["python3", "-B", "-c",
                        f"from pathlib import Path; assert Path({target!r}).read_text().endswith('# pilot change\\n')"]
        trusted = self.root / "trusted-runtime"
        trusted.mkdir(mode=0o700)
        for name in feedback_loop.scope.TRUSTED_RUNTIME_FILES:
            destination = trusted / name
            destination.write_bytes((runtime / name).read_bytes())
            destination.chmod(0o600)
        return target, approval, trusted

    def self_models(self, target):
        body = ("prompt = sys.stdin.read()\n"
                "if '--output-last-message' in sys.argv:\n"
                "    Path(sys.argv[sys.argv.index('--output-last-message')+1]).write_text("
                "json.dumps(dict(decision='accept', findings='Reviewed the isolated Coordinator pilot.')))\n"
                "    sys.exit(0)\n"
                f"source = Path({target!r})\n"
                "source.write_text(source.read_text() + '# pilot change\\n')\n")
        env = self.fake_codex(body)
        shim = self.root / "codex"
        shim.write_text(shim.read_text().replace(
            "if 'sandbox' in sys.argv[1:]: sys.exit(0)",
            "if 'sandbox' in sys.argv[1:]:\n"
            "    args = sys.argv[sys.argv.index('--')+1:]\n"
            "    if args[0] == '/usr/bin/env':\n"
            "        os.chdir(sys.argv[sys.argv.index('-C')+1]); os.execv(args[0], args)\n"
            "    sys.exit(0)"))
        return env

    def test_self_development_reuses_bounded_loop_and_trusted_runtime(self):
        target, _, trusted = self.prepare_self_development()
        env = self.self_models(target)
        launched = self.launch_trusted(
            trusted, *self.args("--approval-profile", "coordinator-self-development"), env=env)
        self.assertEqual(launched.returncode, 0, launched.stdout + launched.stderr)
        self.assertIn("TRUSTED_RUNTIME ", launched.stderr)
        run = json.loads(self.record.read_bytes())
        self.assertEqual((run["status"], run["calls"], run["retries"]), ("READY_FOR_PR", 2, 0))
        self.assertEqual(run["approval_profile"], "coordinator-self-development")
        self.assertEqual(run["changed_files"], [target])
        self.assertEqual(set(run["trusted_runtime"]), {
            feedback_loop.scope.COORDINATOR_DIRECTORY + name
            for name in feedback_loop.scope.TRUSTED_RUNTIME_FILES})
        direct_resume = self.cli_result("loop-resume", env=env)
        self.assertNotEqual(direct_resume.returncode, 0)
        self.assertIn("requires Python -I -B -S isolated mode", direct_resume.stderr)
        self.assertEqual(run, json.loads(self.record.read_bytes()))
        resumed = self.launch_trusted(trusted, "loop-resume", env=env)
        self.assertEqual(resumed.returncode, 0, resumed.stdout + resumed.stderr)
        self.assertEqual(run, json.loads(self.record.read_bytes()))

    def test_self_development_fails_closed_on_grant_or_runtime_change(self):
        target, approval, trusted = self.prepare_self_development()
        env = self.self_models(target)
        direct = self.cli_result(
            *self.args("--approval-profile", "coordinator-self-development"), env=env)
        self.assertNotEqual(direct.returncode, 0)
        self.assertIn("requires Python -I -B -S isolated mode", direct.stderr)
        self.assertFalse(self.record.exists())
        approval.unlink()
        missing = self.launch_trusted(
            trusted, *self.args("--approval-profile", "coordinator-self-development"), env=env)
        self.assertNotEqual(missing.returncode, 0)
        self.assertFalse(self.record.exists())

    def launch_trusted(self, trusted, *controller, base=None, env=None):
        return subprocess.run(
            [sys.executable, "-I", "-B", "-S", str(trusted / "agent_scope.py"),
             str(trusted), str(self.repo), base or self.base, "--", *map(str, controller)],
            cwd=self.repo, env=env, capture_output=True, text=True, timeout=20)

    def test_external_isolated_launcher_imports_only_four_pinned_modules(self):
        target, approval, trusted = self.prepare_self_development()
        injected = self.root / "candidate-injection"
        injected.mkdir()
        marker = self.root / "injected-module-loaded"
        for name in feedback_loop.scope.TRUSTED_RUNTIME_FILES:
            (injected / name).write_text(f"from pathlib import Path; Path({str(marker)!r}).touch()\n")
        env = {**os.environ, "PYTHONPATH": str(injected)}
        result = self.launch_trusted(trusted, "health", env=env)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(marker.exists())
        line = next(line for line in result.stderr.splitlines() if line.startswith("TRUSTED_RUNTIME "))
        attestation = json.loads(line.removeprefix("TRUSTED_RUNTIME "))
        self.assertEqual(attestation["baseline"], self.base)
        self.assertEqual(set(attestation["modules"]), {
            feedback_loop.scope.COORDINATOR_DIRECTORY + name
            for name in feedback_loop.scope.TRUSTED_RUNTIME_FILES})
        self.assertEqual({Path(path).parent for path in attestation["origins"].values()}, {trusted})

        gate = trusted / "external_regression_gate.py"
        original = gate.read_bytes()
        gate.write_bytes(original + b"\n# corrupt\n")
        blocked = self.launch_trusted(trusted, "health", env=env)
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("external_regression_gate.py", blocked.stderr)
        gate.write_bytes(original)

        extra = trusted / "candidate_module.py"
        extra.write_text("raise RuntimeError('must not load')\n")
        blocked = self.launch_trusted(trusted, "health", env=env)
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("unapproved modules", blocked.stderr)
        extra.unlink()

        blocked = self.launch_trusted(trusted, "health", base="0" * 40, env=env)
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("BLOCKED", blocked.stderr)

        grant = json.loads(approval.read_text())
        approval.write_text(json.dumps({**grant, "branch": "research/wrong"}))
        loop = self.launch_trusted(
            trusted, "loop", self.issue, fixtures.BRANCH, self.base,
            "--worktree", self.repo, "--approval-profile", "coordinator-self-development",
            "--test-argv", json.dumps(self.command), "--timeout", "10", "--max-calls", "2",
            env=env)
        self.assertNotEqual(loop.returncode, 0)
        self.assertIn("approval does not match", loop.stderr)
        self.assertFalse(marker.exists())

        approval.write_text(json.dumps(grant))
        candidate_gate = self.repo / feedback_loop.scope.COORDINATOR_DIRECTORY / "external_regression_gate.py"
        candidate_bytes = candidate_gate.read_bytes()
        candidate_gate.write_bytes(candidate_bytes + b"\n# candidate injection\n")
        try:
            loop = self.launch_trusted(
                trusted, "loop", self.issue, fixtures.BRANCH, self.base,
                "--worktree", self.repo, "--approval-profile", "coordinator-self-development",
                "--test-argv", json.dumps(self.command), "--timeout", "10", "--max-calls", "2",
                env=env)
            self.assertNotEqual(loop.returncode, 0)
            self.assertIn("clean worktree", loop.stderr)
        finally:
            candidate_gate.write_bytes(candidate_bytes)


class RecoveryTest(unittest.TestCase):
    def plan(self, fixtures=None):
        return dict(fixtures=fixtures or {}, test_ids=["prices.PriceTest.test_close"],
                    approved_new_test_ids=[])

    def identity(self):
        return dict(codex=dict(path="/bin/codex", sha256="a" * 64, owner=os.getuid(),
                               mode=0o755, device=1, inode=2),
                    observer_python=dict(path=sys.executable, sha256="b" * 64,
                                         owner=os.getuid(), mode=0o755, device=1, inode=3))

    def test_phase33_recovery_plan_is_data_only(self):
        malicious = {**self.plan(), "observer": "open('/etc/shadow').read()"}
        with self.assertRaisesRegex(ValueError, "fields"):
            feedback_loop.validate_plan(malicious, Path("/checkout"), Path("/git"))

    def test_phase33_plan_open_rejects_symlink_world_writable_and_worktree(self):
        with TemporaryDirectory() as directory:
            outer = Path(directory).resolve()
            root, common = outer / "worktree", outer / "git-common"
            root.mkdir(); common.mkdir()
            good = outer / "plan.json"
            good.write_text(json.dumps(self.plan()))
            good.chmod(0o600)
            self.assertEqual(feedback_loop.load_recovery_plan(good, root, common), self.plan())
            link = outer / "plan-link.json"
            link.symlink_to(good)
            with self.assertRaises(OSError):
                feedback_loop.load_recovery_plan(link, root, common)
            good.chmod(0o666)
            with self.assertRaisesRegex(ValueError, "mode-0600"):
                feedback_loop.load_recovery_plan(good, root, common)
            internal = root / "plan.json"
            internal.write_text(json.dumps(self.plan())); internal.chmod(0o600)
            with self.assertRaisesRegex(ValueError, "outside"):
                feedback_loop.load_recovery_plan(internal, root, common)

    def test_phase33_all_pass_report_without_worker_execution_fails_closed(self):
        run = dict(recovery=self.plan())
        result = self.record("head")
        result["test"]["observation"]["worker"].update(
            launched=False, pid=None, returncode=None, launch_error=False)
        self.assertEqual(feedback_loop.recovery_verdict(run, result, "HEAD"), "evidence")

    def test_phase33_fixed_observer_records_real_worker_and_csv_access(self):
        with TemporaryDirectory() as directory:
            work = Path(directory).resolve()
            fixture = work / "KOSPI.csv"
            fixture.write_text("date,close\n2020-01-02,10\n")
            worker = [sys.executable, "-I", "-B", "-S", "-c",
                      "from pathlib import Path; Path('KOSPI.csv').read_bytes(); "
                      "print('test_close (prices.PriceTest.test_close) ... ok'); raise SystemExit(173)"]
            command = feedback_loop.observer_command(
                worker, "run-id", "nonce", {"KOSPI.csv": "digest"}, work,
                ["prices.PriceTest.test_close"])
            result = feedback_loop.c.run_process(
                command, work, 5, observe_regression=True)
            self.assertEqual(result["outcome"], "passed")
            self.assertEqual(result["observation"]["tests"],
                             {"prices.PriceTest.test_close": "pass"})
            self.assertEqual(result["observation"]["fixture_access"], ["KOSPI.csv"])
            self.assertTrue(result["observation"]["worker"]["launched"])

    def test_phase33_false_pass_stdout_csv_access_and_zero_exit_is_rejected(self):
        """Regression for the independent Reviewer's High false-PASS attack."""
        with TemporaryDirectory() as directory:
            work = Path(directory).resolve()
            (work / "KOSPI.csv").write_text("date,close\n2020-01-02,10\n")
            for early_exit, expected in (("sys.exit(0)", 124), ("os._exit(0)", 0)):
                with self.subTest(early_exit=early_exit):
                    (work / "prices.py").write_text(
                        "from pathlib import Path\nimport os, sys\n"
                        "Path('KOSPI.csv').read_bytes()\n"
                        "print('test_close (prices.PriceTest.test_close) ... ok')\n"
                        f"{early_exit}\n")
                    worker = [sys.executable, "-B", "-c", feedback_loop.FIXED_UNITTEST_RUNNER]
                    command = feedback_loop.observer_command(
                        worker, "attack", "nonce", {"KOSPI.csv": "digest"}, work,
                        ["prices.PriceTest.test_close"])
                    result = feedback_loop.c.run_process(
                        command, work, 5, observe_regression=True)
                    self.assertEqual(result["outcome"], "failed")
                    self.assertEqual(result["observation"]["tests"],
                                     {"prices.PriceTest.test_close": "error"})
                    self.assertEqual(result["observation"]["fixture_access"], ["KOSPI.csv"])
                    self.assertEqual(
                        result["observation"]["worker"]["executions"][0]["returncode"], expected)
            with self.assertRaisesRegex(feedback_loop.Stop, "unittest selector"):
                feedback_loop.fixed_test_worker([], [sys.executable, "-c", "print('fake pass')"])

    def test_phase33_open_without_read_is_not_csv_consumption(self):
        with TemporaryDirectory() as directory:
            work = Path(directory).resolve()
            (work / "KOSPI.csv").write_text("data")
            worker = [sys.executable, "-B", "-c", "open('KOSPI.csv').close()"]
            result = feedback_loop.c.run_process(
                feedback_loop.observer_command(worker, "run", "nonce",
                    {"KOSPI.csv": "digest"}, work, ["id"]),
                work, 5, observe_regression=True)
            self.assertEqual(result["observation"]["fixture_access"], [])

    def test_phase33_observer_bounds_stdout_and_rejects_lingering_descendant(self):
        with TemporaryDirectory() as directory:
            work = Path(directory).resolve()
            worker = [sys.executable, "-B", "-c",
                      "import subprocess,sys; print('x'*2000000); "
                      "subprocess.Popen([sys.executable,'-c','import time;time.sleep(30)'])"]
            result = feedback_loop.c.run_process(
                feedback_loop.observer_command(worker, "run", "nonce", {}, work, ["id"]),
                work, 10, observe_regression=True)
            self.assertEqual(result["outcome"], "failed")
            self.assertTrue(result["observation"]["worker"]["descendants"])
            self.assertLessEqual(len(result["output_tail"].encode()), 8192)

    def test_phase33_executable_identity_change_invalidates_base_head(self):
        base, head = self.record("base")["test"], self.record("head")["test"]
        head["regression"]["executable_identities"]["codex"]["inode"] = 99
        self.assertFalse(feedback_loop.equivalent_regressions(base, head))

    def test_phase33_worker_126_127_are_not_launch_failures(self):
        run = dict(recovery=self.plan())
        for code in (126, 127):
            with self.subTest(code=code):
                result = self.record("head", code, {self.plan()["test_ids"][0]: "error"})
                self.assertEqual(feedback_loop.recovery_verdict(run, result, "HEAD"), "code")
                result["test"]["observation"]["diagnostic"] = {"kind": "environment"}
                self.assertEqual(feedback_loop.recovery_verdict(run, result, "HEAD"), "evidence")

    def test_version3_126_127_are_worker_failures_not_launch_failures(self):
        for code in (126, 127):
            record = dict(outcome="failed", returncode=code, output_tail="worker failed")
            with self.subTest(code=code):
                self.assertEqual(feedback_loop.test_failure(record, version=3), "test")
                self.assertEqual(feedback_loop.test_failure(record, version=4),
                                 "permission" if code == 126 else "environment")

    def test_phase33_unapproved_code_has_no_host_or_network_grant(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            home, work = root / "home", root / "work"
            home.mkdir(); work.mkdir()
            with (patch.dict(os.environ, {"HOME": str(home), "PATH": "/usr/bin", "LANG": "C.UTF-8"},
                             clear=True),
                  patch.object(feedback_loop.c.shutil, "which", return_value="/usr/bin/true")):
                executable, _, profile = feedback_loop.c.sandbox_profile(work, writable=False)
            self.assertEqual(executable, "/usr/bin/true")
            self.assertIn("permissions.agent_bridge.network.enabled=false", profile)
            filesystem = profile[profile.index("-c", 2) + 1]
            self.assertIn(str(work), filesystem)
            self.assertNotIn(str(home), filesystem)

    def test_phase33_recovers_both_exact_csvs_and_rejects_bad_hash(self):
        data = b"date,close\n2020-01-02,10\n"
        digest = hashlib.sha256(data).hexdigest()
        directory = SimpleNamespace(st_dev=1, st_ino=2, st_mode=0o40700, st_uid=os.getuid())
        file = SimpleNamespace(st_mode=0o100600, st_uid=os.getuid(), st_nlink=1, st_size=len(data))
        for expected in (digest, "0" * 64):
            with self.subTest(expected=expected):
                approvals = {f"data/{m}.csv": dict(source=f"/private/{m}.csv", sha256=expected)
                             for m in ("KOSPI", "KOSDAQ")}
                run = dict(worktree="/checkout", recovery=self.plan(approvals))
                result = {}

                def open_stream(*_):
                    stream = io.BytesIO(data)
                    stream.fileno = lambda: 4
                    return stream

                with (patch.object(feedback_loop.c, "directory", return_value=Path("/git")),
                      patch.object(Path, "stat", return_value=directory),
                      patch.object(Path, "resolve", autospec=True, side_effect=lambda path: path),
                      patch.object(feedback_loop.os, "open", side_effect=[3, 4, 3, 4]) as opened,
                      patch.object(feedback_loop.os, "fstat", side_effect=[directory, file] * 2),
                      patch.object(feedback_loop.os, "fdopen", side_effect=open_stream),
                      patch.object(feedback_loop.os, "close")):
                    if expected == digest:
                        payloads, manifest = feedback_loop.approved_fixtures(run, result)
                        self.assertEqual(payloads, dict.fromkeys(approvals, data))
                        self.assertEqual(manifest, dict.fromkeys(approvals, digest))
                    else:
                        with self.assertRaisesRegex(feedback_loop.Stop, "SHA256 mismatch") as error:
                            feedback_loop.approved_fixtures(run, result)
                        self.assertFalse(error.exception.retryable)
                    self.assertEqual(opened.call_args.kwargs["dir_fd"], 3)
                    self.assertTrue(opened.call_args.args[1] & os.O_NOFOLLOW)
                self.assertEqual(result["recovery_history"][-1]["actual_sha256"], digest)

    def test_phase33_no_approval_and_unavailable_source(self):
        for approval in (None, dict(source="/private/KOSPI.csv", sha256="0" * 64)):
            with self.subTest(approval=approval):
                run = dict(worktree="/checkout", recovery=self.plan({"data/KOSPI.csv": approval}))
                with (patch.object(feedback_loop.c, "directory", return_value=Path("/git")),
                      patch.object(Path, "resolve", autospec=True, side_effect=lambda path: path),
                      patch.object(Path, "stat", side_effect=FileNotFoundError),
                      patch.object(feedback_loop.os, "open") as opened,
                      self.assertRaises(feedback_loop.Stop) as error):
                    feedback_loop.approved_fixtures(run, {})
                opened.assert_not_called()
                self.assertEqual(error.exception.category, "data")
                self.assertEqual(error.exception.retryable, approval is not None)

    def test_phase33_rejects_unauthorized_csv_paths_and_source_permissions(self):
        for path in ("../KOSPI.csv", "/KOSDAQ.csv", "source.py", "data/.git/KOSPI.csv"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                feedback_loop.validate_plan(self.plan({path: None}), Path("/checkout"), Path("/git"))
        approval = dict(source="/public/KOSPI.csv", sha256="0" * 64)
        directory = SimpleNamespace(st_dev=1, st_ino=2, st_uid=os.getuid(), st_mode=0o40755)
        with (patch.object(feedback_loop.c, "directory", return_value=Path("/git")),
              patch.object(Path, "resolve", autospec=True, side_effect=lambda path: path),
              patch.object(Path, "stat", return_value=directory),
              patch.object(feedback_loop.os, "fstat", return_value=directory),
              patch.object(feedback_loop.os, "open", return_value=3) as opened,
              patch.object(feedback_loop.os, "close"),
              self.assertRaises(feedback_loop.Stop) as error):
            feedback_loop.approved_fixtures(
                dict(worktree="/checkout", recovery=self.plan({"KOSPI.csv": approval})), {})
        self.assertEqual(opened.call_count, 1)
        self.assertEqual(error.exception.category, "permission")

    def record(self, side, code=0, outcomes=None, diagnostic=None, plan=None):
        plan = plan or self.plan()
        workspace = f"/{side}/sources"
        base = side == "base"
        worker_argv = ["runner", workspace, "tests"]
        binding = dict(id=side, nonce=side + "-nonce", commit=side, workspace=workspace,
                       fixtures={}, test_ids=plan["test_ids"] + (plan["approved_new_test_ids"] if not base else []),
                       environment="env", worker_argv=worker_argv,
                       worker_argv_sha256=hashlib.sha256(json.dumps(worker_argv).encode()).hexdigest(),
                       executable_identities=self.identity())
        reported = dict.fromkeys(binding["test_ids"], "pass") if outcomes is None else outcomes
        return dict(test=dict(outcome="failed" if code else "passed", returncode=code,
                              run_id=side, cwd=f"/{side}", argv=["observer", side],
                              started_at=1 if base else 3, finished_at=2 if base else 4,
                              regression=binding,
                              observation=dict(tests=reported,
                                               diagnostic=diagnostic or {}, fixture_access=[],
                                               worker=dict(launched=True, pid=123,
                                                           argv_sha256=binding["worker_argv_sha256"],
                                                           returncode=code, run_id=side,
                                                           nonce=side + "-nonce", launch_error=False,
                                                           descendants=False,
                                                           executions=[
                                                               dict(test_id=test_id, launched=True,
                                                                    pid=123 + index,
                                                                    returncode=(feedback_loop.TRUSTED_TEST_SUCCESS
                                                                                if reported.get(test_id) == "pass"
                                                                                else code or 1))
                                                               for index, test_id in enumerate(
                                                                   binding["test_ids"])]))),
                    executable_identities=self.identity(),
                    diff_check=dict(outcome="passed", returncode=0))

    def test_phase33_discovery_requires_exact_ids_and_approved_additions(self):
        run = dict(recovery=self.plan())
        result = self.record("head", outcomes={"prices.PriceTest.test_renamed": "pass"})
        self.assertEqual(feedback_loop.recovery_verdict(run, result, "HEAD"), "discovery")
        self.assertEqual(result["discovery"], dict(missing=self.plan()["test_ids"],
                                                 unexpected=["prices.PriceTest.test_renamed"]))
        run["recovery"]["approved_new_test_ids"] = ["prices.PriceTest.test_new"]
        self.assertIsNone(feedback_loop.recovery_verdict(run, self.record("base"), "BASE"))
        missing_addition = self.record("head", plan=run["recovery"])
        missing_addition["test"]["observation"]["tests"].pop("prices.PriceTest.test_new")
        self.assertEqual(feedback_loop.recovery_verdict(run, missing_addition, "HEAD"), "evidence")
        result = self.record("head", outcomes=dict.fromkeys(
            run["recovery"]["test_ids"] + run["recovery"]["approved_new_test_ids"], "pass"),
            plan=run["recovery"])
        self.assertIsNone(feedback_loop.recovery_verdict(run, result, "HEAD"))

    def test_phase33_classifies_complete_discovery_csv_errors_as_data(self):
        run = dict(recovery=self.plan({"data/KOSPI.csv": None}))
        result = self.record("head", 1, dict.fromkeys(self.plan()["test_ids"], "error"),
                             dict(kind="missing_csv", path="data/KOSPI.csv"))
        self.assertEqual(feedback_loop.recovery_verdict(run, result, "HEAD"), "data")
        self.assertNotIn("discovery", result)

    def test_phase33_attributes_candidate_loader_errors_and_routes_to_review(self):
        run = dict(recovery=self.plan(), base="base", head="head", baseline=self.record("base"),
                   changed_files=["prices.py"])
        placeholder = "unittest.loader._FailedTest.prices"
        for kind, unrelated in (("SyntaxError", "discovery"), ("ModuleNotFoundError", "environment")):
            for outcomes in ({}, dict.fromkeys(self.plan()["test_ids"], "error"), {placeholder: "error"}):
                with self.subTest(kind=kind, outcomes=outcomes):
                    result = self.record("head", 1, outcomes, dict(kind=kind, path="/head/sources/prices.py"))
                    with patch.object(feedback_loop, "recovery_test"):
                        feedback_loop.regression(Path("/state"), run, Path("/evidence"), result)
                    self.assertEqual((run["phase"], result["failure_category"]), ("review", "code"))
                    self.assertEqual(result["root_cause"]["kind"], kind)
                    if placeholder in outcomes:
                        self.assertEqual(result["discovery"], dict(missing=self.plan()["test_ids"],
                                                                  unexpected=[placeholder]))
                        result["reviewer"] = dict(decision="block", findings="Genuine code block")
                        with self.assertRaisesRegex(feedback_loop.Stop, "Genuine code block"):
                            feedback_loop.decide(Path("/state"), run, result)
                    result["test"]["observation"]["diagnostic"]["path"] = "/head/sources/other.py"
                    self.assertEqual(feedback_loop.recovery_verdict(run, result, "HEAD"),
                                     ("environment" if kind == "ModuleNotFoundError" else "discovery") if placeholder in outcomes else unrelated)
            for outcomes in ({placeholder: "pass"}, {placeholder: "error", "test_new.case": "error"},
                             dict.fromkeys([*self.plan()["test_ids"], placeholder], "error")):
                with self.subTest(kind=kind, unapproved=outcomes):
                    result = self.record("head", 1, outcomes, dict(kind=kind, path="/head/sources/prices.py"))
                    self.assertEqual(feedback_loop.recovery_verdict(run, result, "HEAD"), "discovery")

    def test_phase33_attributes_transitive_missing_import_to_changed_importer(self):
        run = dict(recovery=self.plan(), base="base", head="head", baseline=self.record("base"),
                   changed_files=["prices.py"])
        diagnostic = dict(kind="ModuleNotFoundError", path="/head/sources/unchanged.py",
                          import_chain=["/head/sources/prices.py", "/head/sources/unchanged.py"])
        result = self.record("head", 1, {}, diagnostic)
        with patch.object(feedback_loop, "recovery_test"):
            feedback_loop.regression(Path("/state"), run, Path("/evidence"), result)
        self.assertEqual((run["phase"], result["failure_category"]), ("review", "code"))
        self.assertEqual(result["root_cause"], diagnostic)
        diagnostic["import_chain"] = ["/outside/prices.py", "/head/sources/unchanged.py"]
        self.assertEqual(feedback_loop.recovery_verdict(run, result, "HEAD"), "environment")
        diagnostic["import_chain"] = ["prices.py"]
        self.assertEqual(feedback_loop.recovery_verdict(run, result, "HEAD"), "evidence")

    def test_phase33_routes_syntax_error_in_approved_new_test_module_to_review(self):
        plan = self.plan()
        addition = "test_new.NewTest.test_price"
        plan["approved_new_test_ids"] = [addition]
        run = dict(recovery=plan, base="base", head="head", baseline=self.record("base"),
                   changed_files=["test_new.py"])
        placeholder = "unittest.loader._FailedTest.test_new"
        outcomes = dict.fromkeys(plan["test_ids"], "pass")
        outcomes[placeholder] = "error"
        result = self.record("head", 1, outcomes,
                             dict(kind="SyntaxError", path="/head/sources/test_new.py"), plan=plan)
        with patch.object(feedback_loop, "recovery_test"):
            feedback_loop.regression(Path("/state"), run, Path("/evidence"), result)
        self.assertEqual((run["phase"], result["failure_category"]), ("review", "code"))
        self.assertEqual(result["discovery"], dict(missing=[addition], unexpected=[placeholder]))
        outcomes["unittest.loader._FailedTest.unapproved"] = outcomes.pop(placeholder)
        self.assertEqual(feedback_loop.recovery_verdict(run, result, "HEAD"), "discovery")

    def test_phase33_code_assertions_route_to_review(self):
        run = dict(recovery=self.plan())
        result = self.record("head", 1, dict.fromkeys(self.plan()["test_ids"], "fail"))
        with patch.object(feedback_loop, "recovery_test"):
            feedback_loop.regression(Path("/state"), run, Path("/evidence"), result)
        self.assertEqual((run["phase"], result["failure_category"]), ("review", "code"))

    def test_phase33_completion_rejects_legacy_checkpoint(self):
        run = dict(issue_url=feedback_loop.c.PHASE33_ISSUE, version=3, base=feedback_loop.c.PHASE33_BASE)
        with (patch.object(feedback_loop.c, "snapshot") as snapshot,
              self.assertRaisesRegex(feedback_loop.Stop, "recovery plan")):
            feedback_loop.complete(Path("/state"), run, Path("/evidence"), {})
        snapshot.assert_not_called()

    def test_phase33_requires_both_independent_csv_checks_and_regressions(self):
        manifest = {"KOSPI.csv": "a" * 64}
        plan = self.plan({"KOSPI.csv": dict(source="/private/KOSPI.csv", sha256=manifest["KOSPI.csv"])})
        base, head = self.record("base"), self.record("head")
        run = dict(base="base", head="head", run_id="loop", started_at=0, deadline=10,
                   baseline=base, test_argv=["tests"], recovery=plan)
        for side, result in (("BASE", base), ("HEAD", head)):
            test = result["test"]
            binding = test["regression"]
            binding.update(id=test["run_id"], loop="loop", side=side, fixtures=manifest)
            test["observation"]["fixture_access"] = ["KOSPI.csv"]
            prefix = ["/operator/bin/codex", "sandbox", "-C", binding["workspace"], "--"]
            result["test_sandbox"] = dict(argv=prefix + ["probe"], started_at=0, finished_at=0)
            result["csv_check"] = dict(argv=feedback_loop.csv_command(prefix, manifest), cwd=binding["workspace"],
                                       outcome="passed", returncode=0, started_at=0, finished_at=0)
            result["receipt"] = f"/evidence/{side}.json"
            result["recovery_attempts"] = 1
            result["executable_identities"] = binding["executable_identities"]
            result["regression_launches"] = [dict(binding=binding, command=test["argv"],
                                                  receipt=result["receipt"], status="completed")]
        with patch.object(feedback_loop, "verify_check", return_value="base") as verify:
            self.assertEqual(feedback_loop.verify_recovery(Path("/state"), run, {"head": "head"}, head), "base")
            self.assertEqual(verify.call_args.args[1], {"head": "base"})
            check = head.pop("csv_check")
            with self.assertRaisesRegex(feedback_loop.Stop, "CSV integration"):
                feedback_loop.verify_recovery(Path("/state"), run, {"head": "head"}, head)
            head["csv_check"] = check
            head["test"]["regression"]["worker_argv"][-1] = "different"
            head["test"]["regression"]["worker_argv_sha256"] = hashlib.sha256(
                json.dumps(head["test"]["regression"]["worker_argv"]).encode()).hexdigest()
            head["test"]["observation"]["worker"]["argv_sha256"] = head["test"]["regression"]["worker_argv_sha256"]
            with self.assertRaisesRegex(feedback_loop.Stop, "independent, equivalent"):
                feedback_loop.verify_recovery(Path("/state"), run, {"head": "head"}, head)

    def test_phase33_host_resolves_codex_before_scrubbing_worker_path(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            host_bin, home, work = (root / name for name in ("bin", "home", "sources"))
            for path in (host_bin, home, work):
                path.mkdir()
            executable = host_bin / "codex"
            executable.write_text("#!/bin/sh\nprintf 'fixture launcher reached\\n'\nexit 1\n")
            executable.chmod(0o700)
            env = dict(PATH=str(host_bin), HOME=str(home), LANG="C.UTF-8")
            run = dict(worktree=str(root / "checkout"), allowed_files=[], test_inputs=[],
                       test_argv=["/bin/true"], deadline=time.time() + 10)
            result = {}
            with (patch.dict(os.environ, env, clear=True),
                  self.assertRaises(feedback_loop.Stop) as error):
                feedback_loop.sandbox_command(run, root / "evidence", result, work, "BASE", {})
            self.assertEqual(error.exception.category, "permission")
            probe = result["test_sandbox"]
            self.assertEqual(probe["argv"][0], str(executable))
            self.assertEqual(probe["output_tail"], "fixture launcher reached\n")
            command = feedback_loop.csv_command(feedback_loop.sandbox_prefix(probe), {})
            self.assertEqual(command[0], str(executable))
            self.assertIn("PATH=/usr/bin:/bin", command)

    def live_phase33_csv_sandbox(self):
        found = shutil.which("codex")
        self.assertIsNotNone(found, "Live sandbox test requires Codex on the host PATH.")
        executable = Path(found).resolve()
        # Codex deliberately refuses helper/socket placement below the shared /tmp tree.
        with TemporaryDirectory(dir=Path.cwd()) as directory:
            root = Path(directory).resolve()
            host_bin, home, private, runtime = (
                root / name for name in ("bin", "home", "private", "runtime"))
            for path in (host_bin, home, private, runtime):
                path.mkdir(mode=0o700)
            (home / ".codex").mkdir(mode=0o700)
            (host_bin / "codex").symlink_to(executable)
            host_path = os.pathsep.join((str(host_bin), os.environ.get("PATH", os.defpath)))
            env = dict(PATH=host_path, HOME=str(home), CODEX_HOME=str(home / ".codex"),
                       XDG_RUNTIME_DIR=str(runtime), TMPDIR=str(root), LANG="C.UTF-8")
            approvals = {}
            for market, close in (("KOSPI", 10), ("KOSDAQ", 20)):
                source = private / f"{market}.csv"
                data = f"date,close\n2020-01-02,{close}\n".encode()
                source.write_bytes(data)
                approvals[f"data/{source.name}"] = dict(
                    source=str(source), sha256=hashlib.sha256(data).hexdigest())
            run = dict(worktree=str(root / "checkout"), allowed_files=[], test_inputs=[],
                       test_argv=["/bin/true"], deadline=time.time() + 60,
                       recovery=self.plan(approvals))
            with (patch.dict(os.environ, env, clear=True),
                  patch.object(feedback_loop.c, "directory", return_value=root / "git")):
                for side in ("BASE", "HEAD"):
                    with self.subTest(side=side):
                        work = root / side / "sources"
                        work.mkdir(parents=True)
                        result = {}
                        payloads, manifest = feedback_loop.approved_fixtures(run, result)
                        try:
                            prefix, launch_env = feedback_loop.sandbox_command(
                                run, root / "evidence", result, work, side, payloads)
                        except feedback_loop.Stop as error:
                            self.fail(f"{error} {result.get('test_sandbox', {}).get('output_tail', '')}")
                        self.assertEqual(prefix[0], str(executable))
                        self.assertEqual(launch_env["PATH"], host_path)
                        command = feedback_loop.csv_command(prefix, manifest)
                        self.assertIn("PATH=/usr/bin:/bin", command)
                        check = feedback_loop.c.run_process(command, work, 20, env=launch_env)
                        self.assertTrue(feedback_loop.passed(check), check["output_tail"])
                        worker_env = feedback_loop.c.run_process(
                            prefix + feedback_loop.TEST_ENV + ["/usr/bin/printenv", "PATH"],
                            work, 20, env=launch_env)
                        self.assertTrue(feedback_loop.passed(worker_env), worker_env["output_tail"])
                        self.assertEqual(worker_env["output_tail"].splitlines()[-1], "/usr/bin:/bin")

    def test_phase33_ambiguous_pending_launch_never_reexecutes(self):
        state, evidence = Path("/state"), Path("/evidence")
        run = dict(base="base", head="base", branch="research/test")
        entry = dict(status="pending")
        result = dict(regression_launches=[entry])
        current = dict(head="base", branch=run["branch"], status="")
        with (patch.object(feedback_loop.c, "snapshot", return_value=current),
              patch.object(Path, "mkdir"),
              patch.object(feedback_loop, "recover_receipt", return_value=None),
              patch.object(feedback_loop.c, "test_candidate") as launch,
              self.assertRaisesRegex(feedback_loop.Stop, "lacks a completed receipt")):
            feedback_loop.recovery_test(state, run, evidence, result, "BASE")
        launch.assert_not_called()
        self.assertEqual(entry["status"], "pending")

    def test_phase33_interrupt_then_resume_once_without_duplicate_execution(self):
        state, evidence = Path("/state"), Path("/evidence")
        run = dict(base="base", head="base", worktree="/checkout", branch="research/test",
                   test_argv=["python3", "-m", "unittest"], run_id="loop",
                   deadline=time.time() + 30, recovery=self.plan())
        result = run.setdefault("baseline", {})
        result["executable_identities"] = self.identity()
        current = dict(head="base", branch=run["branch"], status="")
        record = self.record("base")["test"]
        c = feedback_loop.c
        with (patch.object(c, "snapshot", return_value=current),
              patch.object(c, "directory", return_value=Path("/git")),
              patch.object(c, "dispatch_scratch", return_value=Path("/scratch")),
              patch.object(c, "write_record"), patch.object(Path, "mkdir"),
              patch.object(feedback_loop, "TemporaryDirectory") as temporary,
              patch.object(feedback_loop, "approved_fixtures", return_value=({}, {})),
              patch.object(feedback_loop, "sandbox_command", return_value=(["sandbox", "--"], {})),
              patch.object(c, "test_candidate", side_effect=[KeyboardInterrupt, 0]) as execute,
              patch.object(feedback_loop, "recover_receipt", side_effect=[None, record, record])):
            temporary.return_value.__enter__.return_value = "/scratch/work"
            with self.assertRaises(KeyboardInterrupt):
                feedback_loop.recovery_test(state, run, evidence, result, "BASE")
            run = json.loads(json.dumps(run))
            result = run["baseline"]
            feedback_loop.recovery_test(state, run, evidence, result, "BASE")
            feedback_loop.recovery_test(state, run, evidence, result, "BASE")
        self.assertEqual(execute.call_count, 2)
        self.assertEqual([entry["status"] for entry in result["regression_launches"]],
                         ["interrupted", "completed"])


if __name__ == "__main__":
    unittest.main()
