"""Verify a trusted, operator-pinned PR revision in a private Git cache. No model calls."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

ROOT = Path.cwd()
DC = "market-history/research/development_coordinator"
DB = "market-history/research/development_bridge"
VERIFY = "MyDream2000/tests/verification"
FILES = (
    "MyDream2000/tests/verification/test_bridge_recovery.py",
    "MyDream2000/tests/verification/test_candidate_check.py",
    "MyDream2000/tests/verification/test_vultr_receipt_audit.py",
    "MyDream2000/tests/verification/vultr_receipt_audit.py",
    "MyDream2000/tests/verification/vultr_candidate_smoke.py",
    "market-history/research/development_bridge/development_bridge_approval.py",
    "market-history/research/development_bridge/test_development_bridge_approval.py",
    "market-history/research/development_coordinator/agent_scope.py",
    "market-history/research/development_coordinator/bridge_handoff.py",
    "market-history/research/development_coordinator/candidate_check.py",
    "market-history/research/development_coordinator/coordinator.py",
    "market-history/research/development_coordinator/development_bridge_adapter.py",
    "market-history/research/development_coordinator/external_regression_gate.py",
    "market-history/research/development_coordinator/feedback_loop.py",
    "market-history/research/development_coordinator/test_bridge_handoff.py",
    "market-history/research/development_coordinator/test_coordinator.py",
    "market-history/research/development_coordinator/test_development_bridge_adapter.py",
    "market-history/research/development_coordinator/test_external_regression_gate.py",
    "market-history/research/development_coordinator/test_feedback_loop.py",
)


def main():
    if (not sys.flags.isolated or not sys.flags.no_site or not sys.dont_write_bytecode
            or not os.getuid() or len(sys.argv) != 2 or not re.fullmatch("[0-9a-f]{40}", sys.argv[1])):
        raise SystemExit("Use an unprivileged account and python3 -I -B -S - FULL_SHA")
    os.umask(0o077)
    if ROOT.stat().st_uid != os.getuid() or stat.S_IMODE(ROOT.stat().st_mode) != 0o700:
        raise SystemExit("Use an owner-only Git cache (0700)")
    sha = sys.argv[1]
    env = dict(PATH=os.environ["PATH"], HOME=os.environ["HOME"], LANG="C.UTF-8",
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null", GIT_ALLOW_PROTOCOL="",
               GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1", PYTHONDONTWRITEBYTECODE="1")
    evidence = Path(tempfile.mkdtemp(prefix=sha[:12] + "-", dir=ROOT))
    print("EVIDENCE", evidence.name, flush=True)
    report = dict(commit=sha, python=sys.version.split()[0], suites={}, pilot="PENDING",
                  role_simulation=True, model_calls=0)
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="bridge-suite-") as tmp:
        work = Path(tmp)
        env["TMPDIR"] = tmp
        for name in FILES:
            dest = work / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(subprocess.check_output(
                ["git", "--no-replace-objects", "cat-file", "blob", sha + ":" + name], env=env, timeout=15))
        sys.path.insert(0, str(work / DC))
        from external_regression_gate import _unittest_log

        def stop(label, reason):
            report["failure"] = {"stage": label, "reason": reason}
            if label == "pilot":
                report["pilot"] = "BLOCKED"
            else:
                report["suites"][label] = {"status": "BLOCKED"}
            save()
            raise SystemExit(f"{label} {reason}")

        def execute(label, args):
            try:
                result = subprocess.run([sys.executable, "-I", "-B", "-S", *args], cwd=work,
                                        env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=600)
            except (OSError, subprocess.TimeoutExpired) as error:
                stop(label, type(error).__name__)
            (evidence / (label + ".log")).write_bytes(result.stdout)
            if result.returncode:
                reason = "SANDBOX_PROBE_FAILED" if b"SANDBOX_PROBE_FAILED" in result.stdout else "FAILED"
                stop(label, f"{reason} (exit {result.returncode})")
            return result.stdout

        def save():
            draft = evidence / "pending"
            draft.write_text(json.dumps(report, sort_keys=True, indent=2) + "\n")
            draft.replace(evidence / "receipt.json")

        save()
        # Use the same pinned test directories and verbose result parser as the Coordinator.
        for label, folder, expected in (("coordinator", DC, 92), ("approval", DB, 11),
                                        ("verification", VERIFY, 23)):
            report["suites"][label] = {"status": "PENDING"}
            save()
            out = execute(label, ["-c", f"import sys,runpy; sys.path.insert(0,{str(work / DC)!r}); "
                                         "runpy.run_module('unittest',run_name='__main__')",
                                  "discover", "-s", folder, "-v"])
            try:
                ids = _unittest_log(out)
            except ValueError:
                stop(label, "Invalid test evidence")
            if len(ids) != expected:
                stop(label, f"count mismatch {len(ids)}/{expected}")
            report["suites"][label] = dict(count=len(ids), log_sha256=hashlib.sha256(out).hexdigest())
            save()
            print(label, len(ids), "OK", flush=True)
        result = execute("pilot", [VERIFY + "/vultr_candidate_smoke.py"])
        if result.splitlines() != [b"PREFLIGHT_ONLY", b"TESTED_NOT_REVIEWED",
                                   b"SYNTHETIC_PILOT_PASS REPLAY_DENIED"]:
            stop("pilot", "Unexpected synthetic pilot evidence")
        report.update(pilot="SYNTHETIC_PILOT_PASS REPLAY_DENIED",
                      pilot_sha256=hashlib.sha256(result).hexdigest())
        save()
        print("BRIDGE_REGRESSION_PASS", sha, report["pilot"], "MODEL_CALLS=0")


if __name__ == "__main__":
    main()
