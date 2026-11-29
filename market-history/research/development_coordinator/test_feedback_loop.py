import hashlib
import io
import json
import os
import signal
import subprocess
import sys
import time
import unittest
from contextlib import ExitStack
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
        return dict(fixtures=fixtures or {}, test_ids=["prices.test_close"],
                    approved_new_test_ids=[], observer="raise SystemExit(1)")

    def test_phase33_approved_csv_bytes_and_sha256(self):
        data = b"date,close\n2020-01-02,10\n"
        digest = hashlib.sha256(data).hexdigest()
        directory = SimpleNamespace(st_dev=1, st_ino=2, st_mode=0o40700, st_uid=os.getuid())
        file = SimpleNamespace(st_mode=0o100600, st_uid=os.getuid(), st_nlink=1, st_size=len(data))
        root = Path("/candidate")
        for market in ("KOSPI", "KOSDAQ"):
            name = f"data/{market}.csv"
            source = f"/private/{market}.csv"
            for approved, verdict in ((digest, "verified"), ("0" * 64, "mismatch")):
                with self.subTest(market=market, verdict=verdict):
                    history = []
                    stream = io.BytesIO(data)
                    stream.fileno = lambda: 4
                    plan = self.plan({name: dict(source=source, sha256=approved)})
                    run = dict(worktree=str(root), recovery=plan)
                    with (patch.object(feedback_loop.c, "directory", return_value=root / ".git"),
                          patch.object(Path, "stat", return_value=directory),
                          patch.object(Path, "resolve", autospec=True, side_effect=lambda path: path),
                          patch.object(feedback_loop.os, "open", side_effect=[3, 4]) as opened,
                          patch.object(feedback_loop.os, "fstat", side_effect=[directory, file]),
                          patch.object(feedback_loop.os, "fdopen", return_value=stream),
                          patch.object(feedback_loop.os, "close")):
                        if verdict == "verified":
                            self.assertEqual(feedback_loop.approved_fixtures(run, history),
                                             ({name: data}, {name: digest}))
                        else:
                            with self.assertRaisesRegex(feedback_loop.Stop, "SHA256 mismatch") as failure:
                                feedback_loop.approved_fixtures(run, history)
                            self.assertFalse(failure.exception.retryable)
                        self.assertEqual(opened.call_args.kwargs["dir_fd"], 3)
                        self.assertTrue(opened.call_args.args[1] & os.O_NOFOLLOW)
                    self.assertEqual(history[0]["outcome"], verdict)
                    self.assertEqual(history[0]["actual_sha256"], digest)

    def test_phase33_missing_csv_without_approval(self):
        history = []
        run = dict(worktree="/candidate", recovery=self.plan({"data/KOSPI.csv": None}))
        with (patch.object(feedback_loop.c, "directory", return_value=Path("/git")),
              patch.object(feedback_loop.os, "open") as opened,
              self.assertRaisesRegex(feedback_loop.Stop, "No approved source") as failure):
            feedback_loop.approved_fixtures(run, history)
        opened.assert_not_called()
        self.assertEqual((failure.exception.category, history[0]["outcome"]), ("data", "missing"))

    def test_phase33_permission_and_unauthorized_destination(self):
        for target in ("../KOSPI.csv", "/KOSPI.csv", "code.py", "data/.git/KOSPI.csv"):
            with self.subTest(target=target), self.assertRaises(ValueError):
                feedback_loop.recovery_plan(self.plan({target: None}), Path("/candidate"), Path("/git"))
        plan = self.plan({"KOSPI.csv": dict(source="/candidate/KOSPI.csv", sha256="0" * 64)})
        with self.assertRaisesRegex(ValueError, "external CSV"):
            feedback_loop.recovery_plan(plan, Path("/candidate"), Path("/git"))
        plan["fixtures"]["KOSPI.csv"]["source"] = "/public/KOSPI.csv"
        directory = SimpleNamespace(st_uid=os.getuid(), st_mode=0o40755)
        with (patch.object(feedback_loop.c, "directory", return_value=Path("/git")),
              patch.object(Path, "stat", return_value=directory),
              patch.object(Path, "resolve", autospec=True, side_effect=lambda path: path),
              patch.object(feedback_loop.os, "open") as opened,
              self.assertRaises(feedback_loop.Stop) as failure):
            feedback_loop.approved_fixtures(dict(worktree="/candidate", recovery=plan), [])
        opened.assert_not_called()
        self.assertEqual(failure.exception.category, "permission")

    def result(self, report, code=0, output=""):
        return dict(test=dict(outcome="failed" if code else "passed", returncode=code,
                              output_tail=output, regression_diagnostic=output, regression_report=report),
                    diff_check=dict(outcome="passed", returncode=0))

    def test_phase33_exact_discovery_and_approved_additions(self):
        plan = self.plan()
        run = dict(recovery=plan)
        result = self.result({"prices.test_renamed": "pass"})
        self.assertEqual(feedback_loop.recovery_verdict(run, result, "HEAD"), "discovery")
        self.assertEqual(result["discovery"], dict(missing=["prices.test_close"],
                                                   unexpected=["prices.test_renamed"]))
        plan["approved_new_test_ids"] = ["prices.test_new"]
        self.assertIsNone(feedback_loop.recovery_verdict(
            run, self.result({"prices.test_close": "pass"}), "BASE"))
        self.assertIsNone(feedback_loop.recovery_verdict(
            run, self.result({"prices.test_close": "pass", "prices.test_new": "pass"}), "HEAD"))
        self.assertEqual(feedback_loop.recovery_verdict(
            run, self.result({"prices.test_close": "pass", "prices.test_new": "skip"}, 1), "HEAD"), "test")

    def test_phase33_head_code_routes_to_review_and_environment_blocks(self):
        run = dict(recovery=self.plan())
        for test_status, category in (("fail", "code"), ("environment", "environment"),
                                      ("permission", "permission"), ("data", "data")):
            with self.subTest(status=test_status):
                result = self.result({"prices.test_close": test_status}, 1)
                with patch.object(feedback_loop, "recovery_test"):
                    if category == "code":
                        feedback_loop.regression(Path("/state"), run, Path("/evidence"), result)
                        self.assertEqual(run["phase"], "review")
                    else:
                        with self.assertRaises(feedback_loop.Stop) as failure:
                            feedback_loop.regression(Path("/state"), run, Path("/evidence"), result)
                        self.assertEqual(failure.exception.category, category)
                self.assertEqual(result["failure_category"], category)

    def test_phase33_head_discovery_import_uses_real_regression_receipts(self):
        test_id = "test_prices.PriceTest.test_close"
        observer = """
import json
import os
import subprocess
import sys

# This fixture observer uses a controlled worker to exercise loader attribution.
fd = int(os.environ.pop("COORDINATOR_REPORT_FD"))
os.set_inheritable(fd, False)
result = subprocess.run(sys.argv[1:], capture_output=True, text=True, close_fds=True)
report = {} if result.returncode else {test_id: "pass"}
os.write(fd, json.dumps(dict(tests=report, diagnostic=result.stderr)).encode())
raise SystemExit(result.returncode)
"""
        manifest = {"data/KOSPI.csv": "0" * 64}
        scenarios = [
            ("import phase33_missing_dependency\n", ["prices.py"], "code"),
            ("import phase33_missing_dependency\n", ["unrelated.py"], "environment"),
            ("def broken(:\n", ["prices.py"], "code"),
            ("def broken(:\n", ["unrelated.py"], "discovery"),
        ]
        for failure_source, changed_files, expected in scenarios:
            with self.subTest(source=failure_source, changed_files=changed_files), TemporaryDirectory() as directory:
                root = Path(directory).resolve()
                state, evidence = root / "state", root / "evidence"
                state.mkdir()
                evidence.mkdir()
                current = dict(head="base", branch="research/example", status="", worktree=str(root / "checkout"))
                run = dict(base="base", head="base", worktree=current["worktree"], branch=current["branch"],
                           test_argv=[sys.executable, "-B", "-m", "unittest", "discover"],
                           run_id="loop", deadline=time.time() + 30, changed_files=changed_files,
                           recovery=dict(self.plan(manifest), test_ids=[test_id],
                                         observer=f"test_id = {test_id!r}\n" + observer))

                def prepare(run, evidence, result, argv, work, commit, fixtures):
                    (work / "test_prices.py").write_text(
                        "import unittest\nimport prices\n"
                        "class PriceTest(unittest.TestCase):\n"
                        "    def test_close(self):\n"
                        "        self.assertEqual(prices.close, 10)\n")
                    source = "close = 10\n" if commit == "base" else failure_source
                    (work / "prices.py").write_text(source)
                    return [sys.executable, "-B", "-c",
                            "import os, subprocess, sys; os.chdir(sys.argv[1]); "
                            "raise SystemExit(subprocess.call(sys.argv[2:]))", str(work), *argv], {}

                with (patch.object(feedback_loop.c, "snapshot", side_effect=lambda: current.copy()),
                      patch.object(feedback_loop.c, "directory", return_value=root / "git"),
                      patch.object(feedback_loop.c, "dispatch_scratch", return_value=root),
                      patch.object(feedback_loop, "approved_fixtures", return_value=({}, manifest)),
                      patch.object(feedback_loop, "sandbox_command", side_effect=prepare)):
                    feedback_loop.baseline(state, run, evidence)
                    self.assertEqual(run["baseline"]["test"]["regression_report"], {test_id: "pass"})
                    current["head"] = run["head"] = "head"
                    run["phase"] = "test"
                    attempt = dict(diff_check=dict(outcome="passed"))
                    if expected == "code":
                        feedback_loop.regression(state, run, evidence, attempt)
                        self.assertEqual(run["phase"], "review")
                        cause = (dict(path="prices.py", missing_module="phase33_missing_dependency")
                                 if failure_source.startswith("import") else
                                 dict(path="prices.py", line=1, error="SyntaxError: invalid syntax"))
                        self.assertEqual(attempt["discovery"]["import_failure"], cause)
                        log = json.loads(feedback_loop.feedback_test_log(run, attempt))
                        self.assertEqual(log["discovery"]["import_failure"], cause)
                    else:
                        with self.assertRaises(feedback_loop.Stop) as failure:
                            feedback_loop.regression(state, run, evidence, attempt)
                        self.assertEqual(failure.exception.status,
                                         "BLOCKED_ENV" if expected == "environment" else "BLOCKED")
                    self.assertEqual(attempt["failure_category"], expected)
                    self.assertEqual(attempt["discovery"]["missing"], [test_id])
                    self.assertEqual(attempt["test"]["regression_report"], {})

    def test_phase33_restores_and_consumes_approved_csvs_in_both_sandboxes(self):
        observer = """
import json
import os
import subprocess
import sys

fd = int(os.environ.pop("COORDINATOR_REPORT_FD"))
os.set_inheritable(fd, False)
result = subprocess.run(sys.argv[1:], capture_output=True, close_fds=True)
tests = {}
if result.returncode == 0:
    actual = json.loads(result.stdout)
    for market, expected in (("KOSPI", 10), ("KOSDAQ", 20)):
        tests["prices." + market] = "pass" if actual[market] == expected else "fail"
os.write(fd, json.dumps(dict(tests=tests, diagnostic="")).encode())
raise SystemExit(not tests or "fail" in tests.values())
"""
        worker = b"""
import csv
import json
from pathlib import Path

prices = {}
for market in ("KOSPI", "KOSDAQ"):
    with Path("data", market + ".csv").open(newline="") as stream:
        prices[market] = int(next(csv.DictReader(stream))["close"])
print(json.dumps(prices))
"""
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            state, evidence, private = (root / name for name in ("state", "evidence", "private"))
            for path in (state, evidence, private):
                path.mkdir(mode=0o700)
            (evidence / "issue.json").write_text("{}")
            approved = {}
            for market, close in (("KOSPI", 10), ("KOSDAQ", 20)):
                source = private / (market + ".csv")
                data = f"date,close\n2020-01-02,{close}\n".encode()
                source.write_bytes(data)
                approved["data/" + source.name] = dict(source=str(source), sha256=hashlib.sha256(data).hexdigest())

            checkout = dict(head="base", branch="research/example", status="", worktree=str(root / "checkout"))
            plan = dict(self.plan(approved), test_ids=["prices.KOSPI", "prices.KOSDAQ"], observer=observer)
            plan = feedback_loop.recovery_plan(plan, Path(checkout["worktree"]), root / "git")
            run = dict(base="base", head="base", worktree=checkout["worktree"], branch=checkout["branch"],
                       test_argv=["/usr/bin/python3", "-I", "-B", "prices.py"], run_id="loop",
                       started_at=time.time(), deadline=time.time() + 60, allowed_files=["prices.py"],
                       test_inputs=[], recovery=plan)
            with (patch.object(feedback_loop.c, "snapshot", side_effect=lambda: checkout.copy()),
                  patch.object(feedback_loop.c, "directory", return_value=root / "git"),
                  patch.object(feedback_loop.c, "dispatch_scratch", return_value=root),
                  patch.object(feedback_loop.scope, "source_modes", create=True),
                  patch.object(feedback_loop.scope, "git_bytes", create=True, return_value=worker)):
                feedback_loop.baseline(state, run, evidence)
                checkout["head"] = run["head"] = "head"
                head = dict(diff_check=dict(outcome="passed", returncode=0))
                feedback_loop.regression(state, run, evidence, head)
                baseline_id = feedback_loop.verify_recovery(state, run, checkout, head)
                feedback_loop.verify_check(state, checkout, head, run["test_argv"], recovery=plan)

            baseline = run["baseline"]
            self.assertEqual(baseline_id, baseline["test"]["run_id"])
            self.assertNotEqual(baseline["test"]["cwd"], head["test"]["cwd"])
            for result in (baseline, head):
                self.assertEqual(result["test"]["regression_report"],
                                 {"prices.KOSPI": "pass", "prices.KOSDAQ": "pass"})
                self.assertEqual(result["test"]["regression"]["fixtures"],
                                 {name: item["sha256"] for name, item in approved.items()})
                self.assertEqual([entry["outcome"] for entry in result["recovery_history"]],
                                 ["verified", "verified"])

    def test_phase33_requires_independent_equivalent_receipts(self):
        run = dict(recovery=self.plan(), run_id="loop", base="base", head="head",
                   started_at=1, deadline=10, test_argv=["tests"])
        def receipt(side, commit, start):
            sandbox = "/" + side
            result = self.result({"prices.test_close": "pass"})
            binding = dict(run_id=side, loop_id="loop", side=side, commit=commit,
                           fixtures={}, sandbox=sandbox + "/sources")
            result["test"].update(run_id=side, cwd=sandbox, argv=["runner", sandbox, "tests"],
                                  started_at=start, finished_at=start + 1, regression=binding)
            result["regression_launches"] = [dict(binding=binding, status="completed")]
            return result

        run["baseline"] = receipt("BASE", "base", 2)
        head = receipt("HEAD", "head", 4)
        with patch.object(feedback_loop, "verify_check", return_value="BASE") as verify:
            self.assertEqual(feedback_loop.verify_recovery(Path("/state"), run, {"head": "head"}, head),
                             "BASE")
            self.assertEqual(verify.call_args.args[1], {"head": "base"})
            head["test"]["argv"][-1] = "changed-tests"
            with self.assertRaisesRegex(feedback_loop.Stop, "independent, equivalent"):
                feedback_loop.verify_recovery(Path("/state"), run, {"head": "head"}, head)

    def test_phase33_interrupted_resume_and_completed_receipt_reuse(self):
        state, evidence = Path("/state"), Path("/evidence")
        run = dict(base="base", head="base", worktree="/candidate", branch="research/example",
                   test_argv=["tests"], run_id="loop", deadline=time.time() + 10, recovery=self.plan())
        result = {}
        current = dict(head="base", branch=run["branch"], status="")
        test = self.result({"prices.test_close": "pass"})["test"]
        calls = [patch.object(feedback_loop.c, "snapshot", return_value=current),
                 patch.object(feedback_loop.c, "directory", return_value=Path("/git")),
                 patch.object(feedback_loop.c, "dispatch_scratch", return_value=Path("/scratch")),
                 patch.object(feedback_loop.c, "write_record"),
                 patch.object(Path, "mkdir"),
                 patch.object(feedback_loop, "TemporaryDirectory"),
                 patch.object(feedback_loop, "approved_fixtures", return_value=({}, {})),
                 patch.object(feedback_loop, "sandbox_command", return_value=(["tests"], {}))]
        with ExitStack() as stack:
            for context in calls:
                stack.enter_context(context)
            feedback_loop.TemporaryDirectory.return_value.__enter__.return_value = "/sandbox"
            execute = stack.enter_context(patch.object(feedback_loop.c, "test_candidate",
                                                      side_effect=[KeyboardInterrupt, 0]))
            stack.enter_context(patch.object(feedback_loop, "recovered_receipt",
                                             side_effect=[None, test, test]))
            with self.assertRaises(KeyboardInterrupt):
                feedback_loop.recovery_test(state, run, evidence, result, "BASE")
            self.assertEqual(result["regression_launches"][0]["status"], "interrupted")
            run, result = json.loads(json.dumps([run, result]))
            feedback_loop.recovery_test(state, run, evidence, result, "BASE")
            feedback_loop.recovery_test(state, run, evidence, result, "BASE")
        self.assertEqual(execute.call_count, 2)
        self.assertEqual([entry["status"] for entry in result["regression_launches"]],
                         ["interrupted", "completed"])

if __name__ == "__main__":
    unittest.main()
