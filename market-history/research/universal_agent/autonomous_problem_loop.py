"""One bounded Coordinator for an end-to-end autonomous code repair demonstration."""
from __future__ import annotations

import argparse
import ast
import difflib
import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

from jsonschema import Draft202012Validator, ValidationError, validate

from .engine import locked_state, now, write_state
from .isolated_codex import (_inputs, _try_reserve_request, call_structured)
from .m2_collaboration import preflight_response_schema as _m2_schema_preflight, sha256
from .self_repair import probe_secure_runner, redact_bounded

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
SCHEMA = HERE / "autonomous_loop_response.schema.json"
TARGET_REL = "market-history/research/universal_agent/autonomous_loop_fixture.py"
TEST_REL = "market-history/research/universal_agent/tests/test_autonomous_loop_fixture.py"
TEST_ID = ("universal_agent.tests.test_autonomous_loop_fixture."
           "AutonomousLoopFixtureTests")
PRIVATE_ROOT = REPO_ROOT / ".universal_private"
GLOBAL_BUDGET_LOCK = PRIVATE_ROOT / ".autonomous_loop_v1_budget"
JOB_ID = "autonomous_problem_loop_v1_20261205"
MAX_CALLS = 4
TERMINAL = {"COMPLETE", "BLOCKED", "FAILED"}


def preflight_response_schema(path: Path = SCHEMA) -> dict:
    """Run the M2 byte/schema checks with loop-specific valid and invalid probes."""
    valid = {"role": "IMPLEMENT", "decision": "PATCH",
             "diagnosis": "Floor division truncates every positive fractional allocation.",
             "target_file": TARGET_REL,
             "replacement_source": "def normalize_allocations(weights):\n    return weights\n",
             "review": "The candidate must preserve validation and normalize with true division."}
    invalid = dict(valid, target_file="market-history/research/universal_agent/other.py")
    return _m2_schema_preflight(path, valid_probe=valid, invalid_probe=invalid)


def _digest(data: bytes | str) -> str:
    if isinstance(data, str):
        data = data.encode()
    return hashlib.sha256(data).hexdigest()


def _transition(state: dict, target: str, detail: str) -> None:
    state["events"].append({"at_utc": now(), "from": state["status"],
                            "to": target, "detail": detail})
    state["status"] = target


def _test_command() -> list[str]:
    return [str(Path("/home/kegor2/stock_env/bin/python")), "-m", "unittest",
            TEST_ID, "-v"]


def run_independent_test(*, timeout: int = 30) -> dict:
    started = now()
    try:
        result = subprocess.run(
            _test_command(), cwd=REPO_ROOT, capture_output=True, text=True,
            timeout=timeout, check=False,
            env={"PATH": "/usr/bin:/bin", "PYTHONPATH": "market-history/research"})
        return {"started_at_utc": started, "ended_at_utc": now(),
                "command": _test_command(), "cwd": str(REPO_ROOT),
                "timeout_seconds": timeout, "exit_code": result.returncode,
                "stdout": redact_bounded(result.stdout, max_chars=12000, keep_tail=True),
                "stderr": redact_bounded(result.stderr, max_chars=12000, keep_tail=True),
                "passed": result.returncode == 0}
    except subprocess.TimeoutExpired as exc:
        return {"started_at_utc": started, "ended_at_utc": now(),
                "command": _test_command(), "cwd": str(REPO_ROOT),
                "timeout_seconds": timeout, "exit_code": None,
                "stdout": redact_bounded(str(exc.stdout or ""), max_chars=12000),
                "stderr": redact_bounded(str(exc.stderr or ""), max_chars=12000),
                "passed": False, "timed_out": True}


def _cli_preflight(state_dir: Path) -> dict:
    preflight_response_schema(SCHEMA)
    state_dir, codex, _, _, _ = _inputs(state_dir)
    probe = probe_secure_runner()
    if probe.get("status") != "SECURE_RUNNER_VERIFIED":
        raise RuntimeError("SECURE_RUNNER_UNAVAILABLE: " + probe.get("reason", ""))
    version = subprocess.run([str(codex), "--version"], capture_output=True,
                             text=True, timeout=10, check=False)
    help_result = subprocess.run([str(codex), "exec", "--help"], capture_output=True,
                                 text=True, timeout=10, check=False)
    required = ("--sandbox", "--ephemeral", "--skip-git-repo-check",
                "--output-schema", "--output-last-message")
    if version.returncode or help_result.returncode or any(
            option not in help_result.stdout for option in required):
        raise RuntimeError("Codex CLI option preflight failed")
    if not os.access(REPO_ROOT, os.R_OK | os.X_OK):
        raise RuntimeError("Repository is not readable")
    target = REPO_ROOT / TARGET_REL
    test = REPO_ROOT / TEST_REL
    if any(path.is_symlink() or not path.is_file() for path in (target, test)):
        raise RuntimeError("Fixture or independent test is unsafe")
    return {"status": "PASS", "codex_version": version.stdout.strip(),
            "codex_binary_sha256": sha256(codex), "schema_sha256": sha256(SCHEMA),
            "schema_bytes": SCHEMA.stat().st_size, "required_options": list(required),
            "secure_runner": probe["status"], "cwd": str(REPO_ROOT),
            "target_mode": oct(target.stat().st_mode & 0o777),
            "test_mode": oct(test.stat().st_mode & 0o777),
            "python": _test_command()[0]}


def _prompt(role: str, source: str, test_source: str, evidence: dict,
            prior: dict | None = None, feedback: str = "") -> str:
    instruction = (
        "Return PATCH with the complete replacement fixture source. Preserve input validation "
        "and fix the production logic; do not modify or weaken tests."
        if role in {"IMPLEMENT", "REVISE"} else
        "Independently review the applied diff and passing test evidence. Return APPROVE only "
        "if the root cause is fixed without weakening validation; otherwise return REVISE or BLOCK.")
    payload = {"role": role, "allowed_target": TARGET_REL,
               "immutable_test": TEST_REL, "fixture_source": source,
               "test_source": test_source, "independent_test_evidence": evidence,
               "prior_model_result": prior, "coordinator_feedback": feedback}
    return ("You are the bounded Codex worker in an autonomous repair demonstration. "
            "Do not use tools. You may propose changes only to allowed_target. " + instruction +
            " For REVIEW use an empty replacement_source. Return only schema JSON. Input: " +
            json.dumps(payload, ensure_ascii=False, sort_keys=True))


def _call(state_dir: Path, number: int, role: str, prompt: str,
          *, timeout: int = 90, job_id: str = JOB_ID,
          max_calls: int = MAX_CALLS) -> dict:
    preflight_response_schema(SCHEMA)
    call_dir = state_dir / "codex" / f"call_{number}"
    call_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    request_path, response_path = call_dir / "request.json", call_dir / "response.json"
    input_sha, schema_sha = _digest(prompt), sha256(SCHEMA)
    if request_path.exists():
        request = json.loads(request_path.read_text())
        if request.get("input_sha256") != input_sha or request.get("schema_sha256") != schema_sha:
            raise RuntimeError("Prior Codex request binding changed")
        if request.get("status") != "VERIFIED" or not response_path.is_file():
            return {"status": "UNVERIFIED", "actual_new_call": False,
                    "reason": "Uncertain prior call; duplicate suppressed", "request": request}
        if request.get("response_sha256") != sha256(response_path):
            raise RuntimeError("Stored response hash changed")
        value = json.loads(response_path.read_text())
        validate(value, json.loads(SCHEMA.read_text()))
        return {"status": "VERIFIED", "actual_new_call": False,
                "response": value, "request": request}
    request = {"schema_version": 1, "job_id": job_id, "call_number": number,
               "role": role, "status": "RUNNING", "input_sha256": input_sha,
               "schema_sha256": schema_sha, "started_at_utc": now(),
               "call_budget_max": max_calls, "call_budget_reserved": number,
               "cost_budget": "EXISTING_CODEX_CLI_SUBSCRIPTION_NO_NEW_PAID_API"}
    if not _try_reserve_request(request_path, request):
        return {"status": "UNVERIFIED", "actual_new_call": False,
                "reason": "Call reservation raced"}
    try:
        completed = call_structured(prompt, SCHEMA, response_path.name, call_dir,
                                    timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        request.update(status="UNVERIFIED", ended_at_utc=now(), error_type="TIMEOUT",
                       diagnostic=redact_bounded(str(exc), max_chars=4096))
        write_state(request_path, request)
        return {"status": "UNVERIFIED", "actual_new_call": True,
                "reason": "Timed out; duplicate suppressed", "request": request}
    except Exception as exc:
        request.update(status="UNVERIFIED", ended_at_utc=now(),
                       error_type=type(exc).__name__,
                       diagnostic=redact_bounded(str(exc), max_chars=4096))
        write_state(request_path, request)
        return {"status": "UNVERIFIED", "actual_new_call": True,
                "reason": "Launch or local failure; duplicate suppressed", "request": request}
    manifest = call_dir / "execution_manifest.json"
    if manifest.is_file():
        bound = json.loads(manifest.read_text())
        request.update(executed_schema_sha256=bound.get("executed_schema_sha256"),
                       command_sha256=bound.get("command_sha256"),
                       codex_binary_sha256=bound.get("codex_binary_sha256"),
                       execution_manifest_sha256=sha256(manifest))
    request.update(ended_at_utc=now(), exit_code=completed.returncode)
    if completed.returncode != 0 or not response_path.is_file():
        request.update(status="FAILED", diagnostic=redact_bounded(
            (completed.stderr or "")[-4096:], max_chars=4096, keep_tail=True))
        write_state(request_path, request)
        return {"status": "FAILED", "actual_new_call": True,
                "reason": "Codex returned no successful response", "request": request}
    try:
        value = json.loads(response_path.read_text())
        validate(value, json.loads(SCHEMA.read_text()))
        _validate_role(value, role)
    except (OSError, ValueError, ValidationError) as exc:
        request.update(status="INVALID_RESPONSE", validation_result="REJECTED",
                       error_type=type(exc).__name__)
        write_state(request_path, request)
        return {"status": "INVALID_RESPONSE", "actual_new_call": True,
                "reason": "Structured response failed validation", "request": request}
    request.update(status="VERIFIED", validation_result="SCHEMA_AND_POLICY_VERIFIED",
                   response_sha256=sha256(response_path))
    write_state(request_path, request)
    return {"status": "VERIFIED", "actual_new_call": True,
            "response": value, "request": request}


def _validate_role(value: dict, expected: str) -> None:
    if value["role"] != expected or value["target_file"] != TARGET_REL:
        raise ValueError("Response role or target changed")
    if expected in {"IMPLEMENT", "REVISE"}:
        if value["decision"] != "PATCH" or not value["replacement_source"].strip():
            raise ValueError("Implementation response must contain a PATCH")
    elif value["decision"] not in {"APPROVE", "REVISE", "BLOCK"}:
        raise ValueError("Review decision is invalid")
    elif value["replacement_source"]:
        raise ValueError("Reviewer cannot supply code")


def _validate_source(source: str) -> None:
    if len(source.encode()) > 5000 or "\x00" in source:
        raise ValueError("Candidate source exceeds bounds")
    tree = ast.parse(source, filename=TARGET_REL)
    if any(isinstance(node, (ast.Import, ast.ImportFrom)) for node in ast.walk(tree)):
        raise ValueError("Fixture candidate cannot add imports")
    functions = [node.name for node in tree.body if isinstance(node, ast.FunctionDef)]
    if functions != ["normalize_allocations"]:
        raise ValueError("Fixture API changed")
    compile(tree, TARGET_REL, "exec")


def _apply_candidate(source: str) -> dict:
    _validate_source(source)
    target = REPO_ROOT / TARGET_REL
    before = target.read_text()
    before_sha = _digest(before)
    descriptor, temporary = tempfile.mkstemp(prefix=".autonomous-candidate-",
                                              dir=target.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            os.fchmod(stream.fileno(), 0o644)
            stream.write(source)
            if not source.endswith("\n"):
                stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    after = target.read_text()
    return {"target": TARGET_REL, "before_sha256": before_sha,
            "after_sha256": _digest(after), "changed": before != after,
            "diff": "".join(difflib.unified_diff(
                before.splitlines(True), after.splitlines(True),
                fromfile=TARGET_REL + ".before", tofile=TARGET_REL + ".after"))}


def _new_state(*, job_id: str = JOB_ID, max_calls: int = MAX_CALLS,
               parent_context: dict | None = None) -> dict:
    return {"schema_version": 1, "job_id": job_id, "status": "START",
            "base_git_sha": subprocess.check_output(
                ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"], text=True).strip(),
            "coordinator_sha256": sha256(Path(__file__)), "target": TARGET_REL,
            "immutable_test": TEST_REL, "test_id": TEST_ID, "events": [], "calls": [],
            "model_calls_reserved": 0, "actual_codex_calls": 0,
            "remaining_model_calls": max_calls, "model_call_budget": max_calls,
            "parent_context": parent_context, "user_interventions": 0,
            "started_at_utc": now()}


def run(state_dir: Path, *, model_caller=None, max_steps: int = 30,
        job_id: str = JOB_ID, max_calls: int = MAX_CALLS,
        parent_context: dict | None = None) -> dict:
    if not 1 <= max_steps <= 30:
        raise ValueError("Step budget outside bounds")
    if not 0 <= max_calls <= MAX_CALLS:
        raise ValueError("Repair model-call budget outside bounds")
    state_dir = state_dir.resolve()
    real_mode = model_caller is None
    if real_mode and (not state_dir.is_relative_to(PRIVATE_ROOT) or state_dir == PRIVATE_ROOT):
        raise ValueError("Real state must be under the private root")
    caller = model_caller or (lambda directory, number, role, prompt: _call(
        directory, number, role, prompt, job_id=job_id, max_calls=max_calls))
    with locked_state(state_dir) as state_path:
        if state_path.exists():
            state = json.loads(state_path.read_text())
            if (state.get("job_id") != job_id or
                    state.get("model_call_budget", MAX_CALLS) != max_calls or
                    state.get("parent_context") != parent_context):
                raise RuntimeError("Repair job binding changed after checkpoint creation")
            if state["coordinator_sha256"] != sha256(Path(__file__)):
                raise RuntimeError("Coordinator changed after checkpoint creation")
            if state["status"] in TERMINAL:
                return state
        else:
            state = _new_state(job_id=job_id, max_calls=max_calls,
                               parent_context=parent_context)
            write_state(state_path, state)
        steps = 0
        while state["status"] not in TERMINAL and steps < max_steps:
            status = state["status"]
            if status == "START":
                if real_mode:
                    state["preflight"] = _cli_preflight(state_dir)
                _transition(state, "DETECT", "Execution boundary and schema verified")
            elif status == "DETECT":
                evidence = run_independent_test()
                state["initial_test"] = evidence
                if evidence["passed"]:
                    _transition(state, "FAILED", "Demonstration defect was not reproduced")
                    state["final_outcome"] = "FAILED"
                else:
                    state["initial_target_sha256"] = sha256(REPO_ROOT / TARGET_REL)
                    _transition(state, "DIAGNOSE", "Independent test reproduced the defect")
            elif status in {"DIAGNOSE", "REVISE"}:
                if state["remaining_model_calls"] <= 0:
                    _transition(state, "FAILED", "Model-call budget exhausted")
                    state["final_outcome"] = "FAILED"
                    continue
                role = "IMPLEMENT" if status == "DIAGNOSE" else "REVISE"
                evidence = state["initial_test"] if role == "IMPLEMENT" else state["latest_test"]
                source = (REPO_ROOT / TARGET_REL).read_text()
                prompt = _prompt(role, source, (REPO_ROOT / TEST_REL).read_text(), evidence,
                                 state.get("latest_response"), state.get("revision_feedback", ""))
                number = state["model_calls_reserved"] + 1
                record = {"call_number": number, "role": role,
                          "input_sha256": _digest(prompt), "status": "RESERVED",
                          "reserved_at_utc": now()}
                state["calls"].append(record)
                state["model_calls_reserved"] += 1
                state["remaining_model_calls"] -= 1
                write_state(state_path, state)
                result = caller(state_dir, number, role, prompt)
                record.update(status=result["status"], actual_new_call=bool(
                    result.get("actual_new_call")), ended_at_utc=now())
                request = result.get("request") or {}
                for key in ("response_sha256", "exit_code", "validation_result",
                            "executed_schema_sha256", "command_sha256",
                            "codex_binary_sha256", "cost_budget"):
                    record[key] = request.get(key)
                if result.get("actual_new_call") and real_mode:
                    state["actual_codex_calls"] += 1
                if result["status"] != "VERIFIED":
                    _transition(state, "BLOCKED" if result["status"] == "UNVERIFIED"
                                else "FAILED", result.get("reason", "Codex call failed"))
                    state["final_outcome"] = ("BLOCKED_ACTION_REQUIRED"
                                                if state["status"] == "BLOCKED" else "FAILED")
                    continue
                response = result["response"]
                _validate_role(response, role)
                state["latest_response"] = response
                try:
                    state["latest_change"] = _apply_candidate(response["replacement_source"])
                except (SyntaxError, ValueError, OSError) as exc:
                    state["revision_feedback"] = "Candidate rejected before test: " + str(exc)
                    _transition(state, "REVISE", "Candidate failed deterministic source gate")
                    continue
                _transition(state, "CODEX_IMPLEMENT", "Validated candidate applied to fixture only")
            elif status == "CODEX_IMPLEMENT":
                _transition(state, "TEST", "Independent runner owns success evaluation")
            elif status == "TEST":
                evidence = run_independent_test()
                state["latest_test"] = evidence
                if evidence["passed"]:
                    _transition(state, "REVIEW", "Independent test passed; separate review required")
                else:
                    state["revision_feedback"] = (
                        "Independent test still fails. Exit=" + str(evidence["exit_code"]) +
                        "\n" + evidence["stderr"][-5000:] + evidence["stdout"][-5000:])
                    _transition(state, "REVISE", "New failure evidence routed to Codex")
            elif status == "REVIEW":
                if state["remaining_model_calls"] <= 0:
                    _transition(state, "FAILED", "No budget for mandatory independent review")
                    state["final_outcome"] = "FAILED"
                    continue
                prompt = _prompt("REVIEW", (REPO_ROOT / TARGET_REL).read_text(),
                                 (REPO_ROOT / TEST_REL).read_text(), state["latest_test"],
                                 state.get("latest_response"), state["latest_change"]["diff"])
                number = state["model_calls_reserved"] + 1
                record = {"call_number": number, "role": "REVIEW",
                          "input_sha256": _digest(prompt), "status": "RESERVED",
                          "reserved_at_utc": now()}
                state["calls"].append(record)
                state["model_calls_reserved"] += 1
                state["remaining_model_calls"] -= 1
                write_state(state_path, state)
                result = caller(state_dir, number, "REVIEW", prompt)
                request = result.get("request") or {}
                record.update(status=result["status"], actual_new_call=bool(
                    result.get("actual_new_call")), ended_at_utc=now())
                for key in ("response_sha256", "exit_code", "validation_result",
                            "executed_schema_sha256", "command_sha256",
                            "codex_binary_sha256", "cost_budget"):
                    record[key] = request.get(key)
                if result.get("actual_new_call") and real_mode:
                    state["actual_codex_calls"] += 1
                if result["status"] != "VERIFIED":
                    _transition(state, "BLOCKED" if result["status"] == "UNVERIFIED"
                                else "FAILED", result.get("reason", "Review failed"))
                    state["final_outcome"] = ("BLOCKED_ACTION_REQUIRED"
                                                if state["status"] == "BLOCKED" else "FAILED")
                    continue
                review = result["response"]
                _validate_role(review, "REVIEW")
                state["review"] = review
                if review["decision"] == "APPROVE":
                    final_test = run_independent_test()
                    state["final_test"] = final_test
                    if final_test["passed"]:
                        _transition(state, "COMPLETE", "Review approved and final independent test passed")
                        state.update(final_outcome="AUTONOMOUS_LOOP_VERIFIED",
                                     collaboration_status="MULTI_TURN_COLLABORATION_VERIFIED")
                    else:
                        state["revision_feedback"] = "Final verification regressed: " + final_test["stderr"]
                        _transition(state, "REVISE", "Final independent verification failed")
                elif review["decision"] == "REVISE":
                    state["revision_feedback"] = review["review"]
                    _transition(state, "REVISE", "Independent Codex review requested revision")
                else:
                    _transition(state, "FAILED", "Independent Codex review blocked completion")
                    state["final_outcome"] = "FAILED"
            write_state(state_path, state)
            steps += 1
        if state["status"] in TERMINAL and "report" not in state:
            state["final_target_sha256"] = sha256(REPO_ROOT / TARGET_REL)
            report = {key: state.get(key) for key in (
                "schema_version", "job_id", "status", "final_outcome",
                "collaboration_status", "base_git_sha", "coordinator_sha256", "target",
                "immutable_test", "test_id", "initial_target_sha256", "initial_test",
                "latest_change", "latest_test", "final_test", "preflight", "calls",
                "model_calls_reserved", "actual_codex_calls", "remaining_model_calls",
                "review", "events", "user_interventions", "parent_context",
                "model_call_budget", "final_target_sha256")}
            report["generated_at_utc"] = now()
            report_path = state_dir / "final_report.json"
            write_state(report_path, report)
            state["report"] = str(report_path)
            state["report_sha256"] = sha256(report_path)
            write_state(state_path, state)
        return state


def main() -> int:
    parser = argparse.ArgumentParser(description="Autonomous problem-solving loop V1")
    parser.add_argument("command", choices=("start", "resume", "status"))
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--job-id", default=JOB_ID)
    parser.add_argument("--max-calls", type=int, default=MAX_CALLS)
    args = parser.parse_args()
    if args.command == "status":
        path = args.state_dir.resolve() / "state.json"
        state = json.loads(path.read_text()) if path.is_file() else {"status": "NOT_STARTED"}
    else:
        state = run(args.state_dir, job_id=args.job_id, max_calls=args.max_calls)
    print(json.dumps({key: state.get(key) for key in (
        "job_id", "status", "final_outcome", "collaboration_status",
        "model_calls_reserved", "actual_codex_calls", "remaining_model_calls",
        "report", "report_sha256")}, sort_keys=True))
    return 0 if state.get("status") == "COMPLETE" else 2


if __name__ == "__main__":
    raise SystemExit(main())
