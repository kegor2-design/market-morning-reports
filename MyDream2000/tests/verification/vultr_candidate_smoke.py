"""Disposable synthetic pilot only. Run with python3 -I -B -S and the real sandbox."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
    raise SystemExit("Use python3 -I -B -S")
if os.getuid() == 0:
    raise SystemExit("Use an unprivileged research account")
os.umask(0o077)
source = Path(__file__).resolve().parents[3] / "market-history/research/development_coordinator"
names = ["agent_scope.py", "coordinator.py", "feedback_loop.py", "external_regression_gate.py", "candidate_check.py"]
env = {k: os.environ[k] for k in ("HOME", "PATH", "LANG", "CODEX_HOME") if k in os.environ}
env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null", GIT_ALLOW_PROTOCOL="")
if not shutil.which("codex"):
    raise SystemExit("BLOCKED: sandbox CLI unavailable")


def git(*args):
    return subprocess.check_output(["git", "-C", repo, *args], env=env, text=True, timeout=30).strip()


with tempfile.TemporaryDirectory(dir="/tmp", prefix="bridge-pilot-") as tmp:
    tmp = Path(tmp)
    env["TMPDIR"] = str(tmp)
    repo = tmp / "base"
    repo.mkdir()
    runtime = tmp / "runtime"
    runtime.mkdir()
    modules = repo / "market-history/research/development_coordinator"
    modules.mkdir(parents=True)
    for name in names:
        shutil.copyfile(source / name, runtime / name)
        shutil.copyfile(source / name, modules / name)
    agent = "market-history/research/universal_agent/engine.py"
    test = "market-history/research/universal_agent/tests/test_answer.py"
    (repo / test).parent.mkdir(parents=True)
    (repo / agent).write_text("answer = 41\n")
    (repo / test).write_text("import runpy, unittest\n"
                             "class Test(unittest.TestCase):\n"
                             f"    def test_value(self): self.assertEqual(runpy.run_path({agent!r})['answer'], 42)\n")
    git("init", "-q", "-b", "main")
    git("config", "user.name", "Synthetic pilot")
    git("config", "user.email", "pilot@example.invalid")
    git("add", ".")
    git("commit", "-qm", "Fixture")
    base = git("rev-parse", "HEAD")
    branch = "research/synthetic-only"
    git("worktree", "add", "-q", "-b", branch, str(tmp / "linked"), base)
    repo = tmp / "linked"
    (repo / agent).write_text("answer = 42\n")
    git("commit", "-qam", "Synthetic candidate")
    admin = Path(git("rev-parse", "--absolute-git-dir"))
    binding = dict(issue_url="https://github.com/kegor2-design/market-morning-reports/issues/123",
                   branch=branch, base=base)
    (admin / "agent-development-scope.json").write_text(json.dumps(dict(binding, allowed_files=[agent])))
    grant = admin / "candidate-check.json"
    grant.write_text(json.dumps(dict(binding, head=git("rev-parse", "HEAD"),
                                     test=test, expires_at=int(time.time())+600)))
    cmd = [sys.executable, "-I", "-B", "-S", str(runtime / "candidate_check.py")]

    def invoke(mode):
        return subprocess.run(cmd+[mode], cwd=repo, env=env, capture_output=True, text=True, timeout=360)

    grant.chmod(0o644)
    if "private" not in invoke("--check").stderr:
        raise SystemExit("BLOCKED: permission rejection unverified")
    grant.chmod(0o600)
    for mode, expected in [("--check", "PREFLIGHT_ONLY"), ("--test", "TESTED_NOT_REVIEWED")]:
        result = invoke(mode)
        if result.returncode or expected not in result.stdout:
            print("BLOCKED", mode, result.returncode, flush=True)
            if "sandbox probe failed" in result.stderr:
                print("SANDBOX_PROBE_FAILED")
            raise SystemExit(1)
        print(expected, flush=True)
    if "already attempted" not in invoke("--test").stderr:
        raise SystemExit("BLOCKED: replay denial unverified")
    print("SYNTHETIC_PILOT_PASS REPLAY_DENIED")
