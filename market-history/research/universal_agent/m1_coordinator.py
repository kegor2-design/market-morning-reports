"""Minimal, evidence-gated autonomous research job for one offline price study.

The Coordinator owns transitions and verdicts.  Codex may review a plan, but its
output cannot approve data, PIT, calculations, validation, or completion.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import random
import statistics
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

from jsonschema import validate

from .engine import canonical, locked_state, now, write_state

SCHEMA = Path(__file__).with_name("m1_contract.schema.json")
CODEX_REVIEW_SCHEMA = Path(__file__).with_name("m1_plan_review.schema.json")
REPO_ROOT = Path(__file__).resolve().parents[3]
STAGES = ("CREATED", "PLANNING", "DATA_CHECK", "RESEARCH", "VALIDATION", "REPORT",
          "COMPLETED")
TERMINAL = {"COMPLETED", "BLOCKED_DATA", "BLOCKED_PERMISSION", "FAILED",
            "BUDGET_EXHAUSTED", "BLOCKED_REPAIR"}
ERROR_POLICY = {
    "DATA_MISSING": {"retryable": False, "max_attempts": 1, "status": "BLOCKED_DATA"},
    "CODE_ERROR": {"retryable": True, "max_attempts": 2, "status": "FAILED"},
    "TEST_ERROR": {"retryable": True, "max_attempts": 2, "status": "FAILED"},
    "TIMEOUT": {"retryable": True, "max_attempts": 2, "status": "BUDGET_EXHAUSTED"},
    "ENVIRONMENT_ERROR": {"retryable": True, "max_attempts": 2, "status": "FAILED"},
}


class DataProblem(ValueError):
    """Reviewed input exists, but its identity, schema, or coverage is unusable."""


class PlanRevisionNeeded(ValueError):
    """A verified Codex review found a contract defect that must not be ignored."""


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_contract(path: Path) -> tuple[dict, str]:
    if path.is_symlink() or not path.is_file():
        raise ValueError("Contract must be a regular file")
    raw = path.read_bytes()
    contract = json.loads(raw)
    validate(contract, json.loads(SCHEMA.read_text()))
    source = Path(contract["input_data"]["path"])
    if not source.is_absolute() or ".." in source.parts:
        raise ValueError("Input path must be canonical and absolute")
    allowed = {Path(item).resolve() for item in contract["permissions"]["read_paths"]}
    if source.resolve(strict=False) not in allowed:
        raise ValueError("Input path is outside the reviewed read scope")
    if contract["budgets"]["max_model_calls"] == 0 and contract["planner_mode"] == "codex":
        raise ValueError("Codex planning requires a positive model-call budget")
    repair = contract.get("repair_policy", {})
    if repair.get("enabled") and (repair.get("max_model_calls") != 2 or
            repair.get("allowed_files") != [
                "market-history/research/universal_agent/autonomous_loop_fixture.py"]):
        raise ValueError("Enabled repair requires the reviewed two-call fixture boundary")
    evidence_path = contract["input_data"].get("evidence_path")
    if evidence_path:
        evidence = Path(evidence_path)
        if (not evidence.is_absolute() or evidence.is_symlink() or not evidence.is_file()
                or sha256(evidence) != contract["input_data"].get("evidence_sha256")
                or evidence.resolve() not in allowed):
            raise ValueError("Input evidence is missing, linked, or changed")
    review_evidence = contract.get("codex_review_evidence")
    if review_evidence:
        review_path = Path(review_evidence["path"])
        if (not review_path.is_absolute() or review_path.is_symlink() or not review_path.is_file()
                or sha256(review_path) != review_evidence["sha256"]):
            raise ValueError("Codex review evidence is missing, linked, or changed")
        review = json.loads(review_path.read_text())
        validate(review, json.loads(CODEX_REVIEW_SCHEMA.read_text()))
        if review["decision"] != review_evidence["decision"]:
            raise ValueError("Codex review decision binding changed")
    return contract, hashlib.sha256(raw).hexdigest()


def _new_state(contract: dict, digest: str) -> dict:
    return {
        "schema_version": 1, "job_id": contract["job_id"], "contract_sha256": digest,
        "status": "CREATED", "stage_attempts": {}, "events": [], "evidence": {},
        "model_calls": 0, "retry_count": 0, "started_at_utc": now(),
        "repair_jobs": {}, "repair_model_calls_reserved": 0,
        "deadline_epoch": time.time() + contract["budgets"]["max_seconds"],
        "final_outcome": None, "user_interventions": 0,
        "coordinator_sha256": sha256(Path(__file__)),
        "git_head": subprocess.check_output(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"], text=True).strip(),
    }


def _transition(state: dict, target: str, detail: str, evidence: dict | None = None) -> None:
    current = state["status"]
    if target in STAGES:
        if current not in STAGES or STAGES.index(target) != STAGES.index(current) + 1:
            raise ValueError(f"Invalid M1 transition {current} -> {target}")
    elif target not in TERMINAL | {"RETRYABLE"}:
        raise ValueError("Unknown M1 status")
    state["status"] = target
    state["events"].append({"at_utc": now(), "from": current, "to": target,
                            "detail": detail})
    if evidence is not None:
        state["evidence"][current] = evidence


def _rows(contract: dict) -> tuple[list[dict], dict]:
    source = Path(contract["input_data"]["path"])
    if source.is_symlink() or not source.is_file():
        raise FileNotFoundError("Reviewed input is missing or symlinked")
    actual = sha256(source)
    if actual != contract["input_data"]["sha256"]:
        raise DataProblem("Reviewed input SHA256 changed")
    rows = []
    with source.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        if not {"date", "close"} <= set(reader.fieldnames or []):
            raise DataProblem("Input schema lacks date and close")
        for raw in reader:
            value = float(raw["close"])
            if not math.isfinite(value) or value <= 0:
                raise DataProblem("Invalid close value")
            rows.append({"date": raw["date"], "close": value})
    if len(rows) < contract["input_data"]["minimum_rows"]:
        raise DataProblem("Input has too few observations")
    if any(rows[i]["date"] >= rows[i + 1]["date"] for i in range(len(rows) - 1)):
        raise DataProblem("Input dates are duplicate or unordered")
    period = contract["research_period"]
    selected = [row for row in rows if period["start"] <= row["date"] <= period["end"]]
    if len(selected) < 252:
        raise DataProblem("Research period has too few observations")
    evidence = {"path": str(source), "sha256": actual, "rows": len(rows),
                "selected_rows": len(selected), "first": selected[0]["date"],
                "last": selected[-1]["date"]}
    return selected, evidence


def _pit_gate(contract: dict, rows: list[dict]) -> dict:
    pit = contract["pit"]
    if pit["status"] != "VERIFIED":
        exploratory = contract.get("research_class", "STRICT_PIT") == "EXPLORATORY_NON_PIT"
        return {"ok": False, "ok_for_exploration": exploratory,
                "status": "EXPLORATORY_NON_PIT" if exploratory else pit["status"],
                "pit_verified": False, "reason": pit["evidence"],
                "historical_revision_risk": "UNRESOLVED"}
    if pit["decision_lag_sessions"] < 1 or pit["feature_uses_through"] != "PRIOR_CLOSE":
        return {"ok": False, "status": "INVALID", "reason": "Feature timing is not lagged"}
    return {"ok": True, "ok_for_exploration": True, "status": "VERIFIED",
            "pit_verified": True, "rows": len(rows),
            "decision_lag_sessions": pit["decision_lag_sessions"],
            "semantic_limit": "Verifies declared availability and lag, not assertion meaning"}


def _quantile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, math.ceil(q * len(ordered)) - 1))]


def calculate(contract: dict, rows: list[dict]) -> dict:
    spec = contract["experiment"]
    if spec.get("kind") == "kospi_decline_alert_utility_v1":
        from .kospi_alert_utility import calculate as calculate_alert_utility
        return calculate_alert_utility(contract, rows)
    if spec.get("kind") == "kospi_decline_walk_forward_v1":
        from .kospi_decline_research import calculate as calculate_walk_forward
        return calculate_walk_forward(contract, rows)
    lookback, horizon = spec["lookback_sessions"], spec["horizon_sessions"]
    closes = [row["close"] for row in rows]
    returns = [b / a - 1 for a, b in zip(closes, closes[1:])]
    observations = []
    for i in range(lookback + 1, len(rows) - horizon):
        # Signal at row i uses returns ending at i-1; the outcome starts at i.
        volatility = statistics.pstdev(returns[i - lookback - 1:i - 1])
        outcome = int(closes[i + horizon] / closes[i] - 1 <= spec["decline_threshold"])
        observations.append((rows[i]["date"], rows[i + horizon]["date"], volatility, outcome))
    train = [item for item in observations if item[1] <= spec["train_end"]]
    valid = [item for item in observations if spec["validation_start"] <= item[0]
             and item[1] <= spec["validation_end"]]
    if len(train) < 252 or len(valid) < 100:
        raise ValueError("Chronological train or validation sample is insufficient")
    threshold = _quantile([item[2] for item in train], spec["signal_quantile"])
    prior = (1 + sum(item[3] for item in train)) / (2 + len(train))
    high = [item[3] for item in train if item[2] >= threshold]
    low = [item[3] for item in train if item[2] < threshold]
    probabilities = {
        False: (sum(low) + 2 * prior) / (len(low) + 2),
        True: (sum(high) + 2 * prior) / (len(high) + 2),
    }

    def score(sample: list[tuple[str, str, float, int]]) -> dict:
        predicted = [(probabilities[v >= threshold], y, v >= threshold, day, end_day)
                     for day, end_day, v, y in sample]
        labels = [(p >= spec["classification_cutoff"], y) for p, y, _, _, _ in predicted]
        tp = sum(p and y for p, y in labels); fp = sum(p and not y for p, y in labels)
        fn = sum(not p and y for p, y in labels); tn = len(labels) - tp - fp - fn
        yearly = {}
        for p, y, signal, day, _ in predicted:
            entry = yearly.setdefault(day[:4], {"n": 0, "events": 0, "signals": 0})
            entry["n"] += 1; entry["events"] += y; entry["signals"] += signal
        event_rate = (tp + fn) / len(predicted)
        center = (event_rate + 1.96**2 / (2 * len(predicted))) / \
            (1 + 1.96**2 / len(predicted))
        radius = 1.96 * math.sqrt(event_rate * (1 - event_rate) / len(predicted)
            + 1.96**2 / (4 * len(predicted)**2)) / (1 + 1.96**2 / len(predicted))
        losses = [(prior - y) ** 2 - (p - y) ** 2 for p, y, _, _, _ in predicted]
        brier = statistics.fmean((p - y) ** 2 for p, y, _, _, _ in predicted)
        baseline_brier = statistics.fmean((prior - y) ** 2 for _, y, _, _, _ in predicted)
        def bootstrap_ci(block: int) -> list[float]:
            rng = random.Random(block)
            replicates = []
            for _ in range(spec.get("bootstrap_replicates", 500)):
                sampled = []
                while len(sampled) < len(losses):
                    start = rng.randrange(0, max(1, len(losses) - block + 1))
                    sampled.extend(losses[start:start + block])
                replicates.append(statistics.fmean(sampled[:len(losses)]))
            return [_quantile(replicates, 0.025), _quantile(replicates, 0.975)]
        block = spec.get("bootstrap_block_sessions", max(lookback, horizon))
        ci = bootstrap_ci(block)
        sensitivity = {str(value): bootstrap_ci(value)
                       for value in spec.get("bootstrap_sensitivity_blocks", [])}
        return {
            "n": len(predicted), "events": tp + fn,
            "high_volatility_regime_count": sum(s for _, _, s, _, _ in predicted),
            "predicted_alerts": sum(p for p, _ in labels),
            "false_alarms": fp, "misses": fn,
            "false_alarm_rate": fp / (fp + tn) if fp + tn else None,
            "miss_rate": fn / (fn + tp) if fn + tp else None,
            "event_rate": event_rate,
            "event_rate_95ci_wilson": [max(0, center - radius), min(1, center + radius)],
            "brier": brier, "baseline_brier": baseline_brier,
            "brier_improvement": baseline_brier - brier,
            "brier_improvement_block_bootstrap_95ci": ci,
            "brier_improvement_block_sensitivity_95ci": sensitivity,
            "bootstrap_block_sessions": block,
            "bootstrap_replicates": spec.get("bootstrap_replicates", 500),
            "yearly": yearly,
        }
    validation = score(valid)
    point_supported = validation["brier_improvement"] > spec["minimum_brier_improvement"]
    uncertainty_supported = validation["brier_improvement_block_bootstrap_95ci"][0] > 0
    supported = point_supported and (uncertainty_supported or
        not spec.get("require_positive_uncertainty_bound", False))
    conclusion = ("SUPPORTED" if supported else "INCONCLUSIVE" if point_supported
                  else "NOT_SUPPORTED")
    return {"indicator": "lagged_prior_close_volatility", "threshold": threshold,
            "training_n": len(train), "training_event_prior": prior,
            "validation": validation, "hypothesis_supported": supported,
            "conclusion": conclusion,
            "timing": {"feature_window": "returns ending at t-1",
                       "decision": "after t-1 close with one-session lag",
                       "outcome": "close t through close t+5",
                       "future_leakage_check": "PASS_BY_FIXED_INDEX_BOUNDS"},
            "uncertainty": {"historical_revision_risk": "UNRESOLVED_WHEN_NON_PIT",
                            "strategy_performance_claim": False,
                            "multiple_hypothesis_adjustment": "NOT_APPLICABLE_SINGLE_FIXED_TEST"}}


def _independent_verify(contract: dict, rows: list[dict], result: dict) -> dict:
    recomputed = calculate(contract, rows)
    left = hashlib.sha256(canonical(result)).hexdigest()
    right = hashlib.sha256(canonical(recomputed)).hexdigest()
    evidence = {"ok": left == right, "result_sha256": left,
                "recomputed_sha256": right,
                "assertion_semantics": "NOT_PROVEN_BY_EXECUTION; fixed contract reviewed separately"}
    if contract["experiment"].get("kind") == "kospi_decline_walk_forward_v1":
        from .kospi_decline_verifier import verify
        independent = verify(contract, rows, result)
        evidence["independent_arithmetic"] = independent
        evidence["ok"] = evidence["ok"] and independent["ok"]
    elif contract["experiment"].get("kind") == "kospi_decline_alert_utility_v1":
        from .kospi_alert_utility_verifier import verify
        independent = verify(contract, rows, result)
        evidence["independent_arithmetic"] = independent
        evidence["ok"] = evidence["ok"] and independent["ok"]
    return evidence


def _codex_review(contract: dict, state_dir: Path) -> dict:
    if contract["planner_mode"] != "codex":
        evidence = contract.get("codex_review_evidence")
        if evidence:
            review = json.loads(Path(evidence["path"]).read_text())
            return {"status": "VERIFIED_PRIOR_CODEX_REVIEW", "codex_calls": 0,
                    "response_sha256": evidence["sha256"], "decision": review["decision"],
                    "findings": review["findings"], "next_task": "DATA_CHECK_AFTER_REVISION",
                    "revision_response": evidence["revision_response"]}
        return {"status": "DETERMINISTIC_REVIEWED_CONTRACT", "codex_calls": 0}
    from .isolated_codex import _try_reserve_request, call_structured
    work = state_dir / "codex"
    work.mkdir(mode=0o700, parents=True, exist_ok=True)
    prompt = ("Review this fixed offline exploratory research contract. Identify timing, leakage, "
              "baseline, uncertainty, and non-PIT labeling issues. Do not use tools, write code, "
              "or claim PIT verification. Return only the requested JSON. Contract: "
              + json.dumps(contract, sort_keys=True))
    prompt_sha = hashlib.sha256(prompt.encode()).hexdigest()
    schema_sha = sha256(CODEX_REVIEW_SCHEMA)
    request_path, response_path = work / "m1_plan_request.json", work / "m1_plan_review.json"
    if request_path.exists():
        request = json.loads(request_path.read_text())
        if request.get("prompt_sha256") != prompt_sha or request.get("schema_sha256") != schema_sha:
            raise RuntimeError("Prior Codex review binding changed")
        if not response_path.is_file() or request.get("status") != "VERIFIED":
            raise RuntimeError("Prior Codex review outcome is uncertain")
    else:
        request = {"status": "RUNNING", "prompt_sha256": prompt_sha,
                   "schema_sha256": schema_sha, "called_at_utc": now(), "codex_calls": 1}
        if not _try_reserve_request(request_path, request):
            raise RuntimeError("Codex review reservation raced")
        try:
            completed = call_structured(prompt, CODEX_REVIEW_SCHEMA, response_path.name, work,
                                        timeout=min(90, contract["budgets"]["max_seconds"]))
        except Exception as exc:
            request.update(status="ENVIRONMENT_BLOCKED", reason=type(exc).__name__)
            write_state(request_path, request)
            raise RuntimeError("Codex review launch failed") from exc
        request.update(exit_code=completed.returncode,
                       status="RETURNED" if completed.returncode == 0 else "ENVIRONMENT_BLOCKED",
                       diagnostic=(completed.stderr or completed.stdout)[-2000:])
        write_state(request_path, request)
        if completed.returncode != 0 or not response_path.is_file():
            raise RuntimeError("Codex review did not return a structured artifact")
    review = json.loads(response_path.read_text())
    validate(review, json.loads(CODEX_REVIEW_SCHEMA.read_text()))
    response_sha = sha256(response_path)
    request.update(status="VERIFIED", response_sha256=response_sha)
    write_state(request_path, request)
    return {"status": "REAL_CODEX_REVIEW_VERIFIED", "codex_calls": 1,
            "prompt_sha256": prompt_sha, "response_sha256": response_sha,
            "decision": review["decision"], "findings": review["findings"],
            "next_task": "DATA_CHECK_WITH_CODEX_FINDINGS"}


def _fail(state: dict, category: str, message: str, max_retries: int) -> None:
    policy = ERROR_POLICY[category]
    attempts = state["stage_attempts"].get(state["status"], 0)
    allowed_attempts = min(policy["max_attempts"], max_retries + 1)
    state["last_error"] = {"category": category, "message": message, **policy,
                           "allowed_attempts": allowed_attempts}
    if policy["retryable"] and attempts < allowed_attempts:
        _transition(state, "RETRYABLE", message)
    else:
        _transition(state, policy["status"], message)


def _repair_checkpoint(state: dict, contract: dict, digest: str, stage: str,
                       category: str, message: str) -> dict:
    """Seal only the parent facts needed to decide whether a resume is safe."""
    from .autonomous_problem_loop import TARGET_REL, _test_command
    actual_input = sha256(Path(contract["input_data"]["path"]))
    snapshot = {
        "parent_research_job_id": state["job_id"],
        "research_objective": contract["objective"],
        "contract_sha256": digest,
        "stage": stage,
        "stage_attempt": state["stage_attempts"].get(stage, 0),
        "data_fingerprint": actual_input,
        "git_head": state["git_head"],
        "coordinator_sha256": state["coordinator_sha256"],
        "failure": {"category": category, "message": message},
        "reproduction_command": _test_command(),
        "allowed_files": [TARGET_REL],
    }
    return {"snapshot": snapshot,
            "checkpoint_sha256": hashlib.sha256(canonical(snapshot)).hexdigest()}


def _attempt_repair(contract_path: Path, state_dir: Path, state_path: Path,
                    state: dict, contract: dict, digest: str, stage: str,
                    category: str, message: str, repair_runner=None) -> bool:
    """Run the existing bounded repair loop and validate the parent resume gate."""
    policy = contract.get("repair_policy") or {}
    if not policy.get("enabled"):
        return False
    checkpoint = _repair_checkpoint(state, contract, digest, stage, category, message)
    failure_fingerprint = hashlib.sha256(canonical({
        "contract_sha256": digest, "stage": stage, "category": category,
        "message": message, "data_fingerprint": checkpoint["snapshot"]["data_fingerprint"],
    })).hexdigest()
    jobs = state.setdefault("repair_jobs", {})
    if jobs and failure_fingerprint not in jobs:
        state["status"] = "BLOCKED_REPAIR"
        state["final_outcome"] = "BLOCKED_ACTION_REQUIRED"
        state["last_error"] = {"category": category, "message": message,
                               "reason": "A distinct second repair exceeds the parent budget"}
        return False
    child_id = f"{state['job_id']}_repair_{failure_fingerprint[:12]}"
    resume_conditions = {
        "contract_sha256": digest,
        "data_fingerprint": checkpoint["snapshot"]["data_fingerprint"],
        "git_head": state["git_head"],
        "coordinator_sha256": state["coordinator_sha256"],
        "checkpoint_sha256": checkpoint["checkpoint_sha256"],
        "repair_status": "COMPLETE", "final_test_passed": True,
    }
    if failure_fingerprint in jobs:
        prior = jobs[failure_fingerprint]
        if prior.get("resume_verified"):
            state["status"] = "FAILED"
            state["final_outcome"] = "FAILED"
            state["last_error"] = {"category": category, "message": message,
                "reason": "Verified repair did not resolve the identical parent failure"}
        return False
    record = {
        "repair_job_id": child_id,
        "parent_research_job_id": state["job_id"],
        "failure_fingerprint": failure_fingerprint,
        **checkpoint,
        "resume_conditions": resume_conditions,
        "status": "RESERVED", "created_at_utc": now(),
    }
    jobs[failure_fingerprint] = record
    state["active_repair_job_id"] = child_id
    state["events"].append({"at_utc": now(), "from": stage, "to": "REPAIR_PENDING",
                            "detail": "Repair child checkpoint reserved"})
    write_state(state_path, state)
    from . import autonomous_problem_loop as repair_loop
    runner = repair_runner or repair_loop.run
    try:
        child_state = runner(
            state_dir / "repairs" / child_id, job_id=child_id,
            max_calls=policy["max_model_calls"], parent_context=checkpoint["snapshot"])
    except Exception as exc:
        record.update(status="UNVERIFIED", error_type=type(exc).__name__)
        state["status"] = "BLOCKED_REPAIR"
        state["final_outcome"] = "BLOCKED_ACTION_REQUIRED"
        state["last_error"] = {"category": category, "message": message,
                               "reason": "Repair execution ended uncertain"}
        return False
    record.update(status=child_state.get("status"),
                  final_outcome=child_state.get("final_outcome"),
                  model_calls_reserved=child_state.get("model_calls_reserved", 0),
                  actual_codex_calls=child_state.get("actual_codex_calls", 0),
                  child_report=child_state.get("report"),
                  child_report_sha256=child_state.get("report_sha256"))
    state["repair_model_calls_reserved"] = sum(
        item.get("model_calls_reserved", 0) for item in jobs.values())
    valid = (child_state.get("status") == "COMPLETE" and
             child_state.get("final_outcome") == "AUTONOMOUS_LOOP_VERIFIED" and
             child_state.get("job_id") == child_id and
             child_state.get("parent_context") == checkpoint["snapshot"] and
             child_state.get("model_calls_reserved", 3) <= policy["max_model_calls"] and
             child_state.get("final_test", {}).get("passed") is True and
             hashlib.sha256(canonical(checkpoint["snapshot"])).hexdigest() ==
                checkpoint["checkpoint_sha256"] and
             hashlib.sha256(contract_path.read_bytes()).hexdigest() == digest and
             sha256(Path(contract["input_data"]["path"])) ==
                resume_conditions["data_fingerprint"] and
             sha256(Path(__file__)) == resume_conditions["coordinator_sha256"] and
             subprocess.check_output(
                 ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"], text=True).strip() ==
                resume_conditions["git_head"] and
             child_state.get("final_target_sha256") ==
                sha256(REPO_ROOT / policy["allowed_files"][0]))
    record["resume_verified"] = valid
    record["resume_verified_at_utc"] = now()
    if not valid:
        state["status"] = ("BLOCKED_REPAIR" if child_state.get("status") in
                           {"BLOCKED", "UNVERIFIED"} else "FAILED")
        state["final_outcome"] = ("BLOCKED_ACTION_REQUIRED"
            if state["status"] == "BLOCKED_REPAIR" else "FAILED")
        state["last_error"] = {"category": category, "message": message,
                               "reason": "Repair or parent resume gate was not verified"}
        return False
    state["events"].append({"at_utc": now(), "from": "REPAIR_PENDING", "to": stage,
                            "detail": "Repair verified; parent checkpoint resumed"})
    state["retry_count"] += 1
    return True


def run(contract_path: Path, state_dir: Path, *, max_steps: int = 20,
        repair_runner=None) -> dict:
    contract, digest = load_contract(contract_path)
    if not 1 <= max_steps <= 20:
        raise ValueError("Step budget outside M1 limits")
    state_dir = state_dir.resolve()
    if state_dir.is_symlink() or state_dir == Path(contract["input_data"]["path"]).parent:
        raise ValueError("Unsafe M1 state directory")
    with locked_state(state_dir) as state_path:
        if state_path.exists():
            state = json.loads(state_path.read_text())
            if state["contract_sha256"] != digest or state["job_id"] != contract["job_id"]:
                raise ValueError("Contract changed after job creation")
            if state.get("coordinator_sha256") != sha256(Path(__file__)):
                raise ValueError("Coordinator changed after job creation; review before resume")
        else:
            state = _new_state(contract, digest)
            write_state(state_path, state)
        if state["status"] == "RETRYABLE":
            prior = state["events"][-1]["from"]
            state["status"] = prior
            state["retry_count"] += 1
        steps = 0
        while state["status"] not in TERMINAL and steps < max_steps:
            if time.time() > state["deadline_epoch"]:
                _fail(state, "TIMEOUT", "Persisted job deadline exhausted",
                      contract["budgets"]["max_retries"])
                write_state(state_path, state); break
            stage = state["status"]
            state["stage_attempts"][stage] = state["stage_attempts"].get(stage, 0) + 1
            try:
                if stage == "CREATED":
                    review = _codex_review(contract, state_dir)
                    calls = int(review.get("codex_calls") or 0)
                    if state["model_calls"] + calls > contract["budgets"]["max_model_calls"]:
                        raise RuntimeError("Model-call budget exceeded")
                    state["model_calls"] += calls
                    if (contract["planner_mode"] == "codex" and
                            review["status"] != "REAL_CODEX_REVIEW_VERIFIED"):
                        raise RuntimeError("Codex planning review unavailable: " + str(review))
                    if contract["planner_mode"] == "codex" and review["decision"] == "revise":
                        state["evidence"]["codex_revision_required"] = review
                        raise PlanRevisionNeeded("Verified Codex review requires contract revision")
                    _transition(state, "PLANNING", "Research contract and bounded plan accepted", review)
                elif stage == "PLANNING":
                    _transition(state, "DATA_CHECK", "Proceed to deterministic input and PIT checks",
                                {"plan_sha256": hashlib.sha256(canonical(contract["experiment"])).hexdigest()})
                elif stage == "DATA_CHECK":
                    rows, source = _rows(contract)
                    pit = _pit_gate(contract, rows)
                    state["evidence"]["input"] = source
                    state["evidence"]["pit"] = pit
                    if not pit["ok"] and not pit.get("ok_for_exploration"):
                        state["last_error"] = {"category": "DATA_MISSING",
                            "message": "PIT evidence is insufficient", **ERROR_POLICY["DATA_MISSING"]}
                        _transition(state, "BLOCKED_DATA", "PIT evidence is insufficient")
                    else:
                        _transition(state, "RESEARCH", "Input hash, schema, period and PIT checks passed")
                elif stage == "RESEARCH":
                    rows, _ = _rows(contract)
                    result = calculate(contract, rows)
                    state["research_result"] = result
                    _transition(state, "VALIDATION", "Deterministic experiment completed",
                                {"result_sha256": hashlib.sha256(canonical(result)).hexdigest()})
                elif stage == "VALIDATION":
                    rows, _ = _rows(contract)
                    verified = _independent_verify(contract, rows, state["research_result"])
                    if not verified["ok"]:
                        raise AssertionError("Independent result recomputation differs")
                    _transition(state, "REPORT", "Independent recomputation matched", verified)
                elif stage == "REPORT":
                    conclusion = state["research_result"]["conclusion"]
                    exploratory = contract.get("research_class", "STRICT_PIT") == \
                        "EXPLORATORY_NON_PIT"
                    outcome = ("COMPLETED_EXPLORATORY_NON_PIT" if exploratory else
                               "COMPLETED_VERIFIED" if conclusion == "SUPPORTED" else
                               "COMPLETED_NEGATIVE")
                    report = {"schema_version": 1, "job_id": state["job_id"], "outcome": outcome,
                              "contract_sha256": digest, "input": state["evidence"]["input"],
                              "pit": state["evidence"]["pit"], "result": state["research_result"],
                              "validation": state["evidence"]["VALIDATION"],
                              "model_calls": state["model_calls"],
                              "repair_model_calls_reserved":
                                  state["repair_model_calls_reserved"],
                              "repair_jobs": state["repair_jobs"],
                              "git_head": state["git_head"],
                              "coordinator_sha256": state["coordinator_sha256"],
                              "codex_review": state["evidence"].get("CREATED"),
                              "limitations": (["Historical first-availability and revision vintages "
                                  "are unverified; this is not PIT-validated strategy performance."]
                                  if exploratory else []),
                              "generated_at_utc": now()}
                    report_path = state_dir / "final_report.json"
                    write_state(report_path, report)
                    state["report"] = str(report_path)
                    state["report_sha256"] = sha256(report_path)
                    state["final_outcome"] = outcome
                    _transition(state, "COMPLETED", "Verified report persisted")
            except (FileNotFoundError, DataProblem) as exc:
                _fail(state, "DATA_MISSING", str(exc), contract["budgets"]["max_retries"])
            except AssertionError as exc:
                repaired = _attempt_repair(
                    contract_path, state_dir, state_path, state, contract, digest,
                    stage, "TEST_ERROR", str(exc), repair_runner)
                if not repaired and state["status"] not in TERMINAL:
                    _fail(state, "TEST_ERROR", str(exc), contract["budgets"]["max_retries"])
            except PlanRevisionNeeded as exc:
                _fail(state, "CODE_ERROR", str(exc), 0)
            except (ValueError, ArithmeticError, csv.Error) as exc:
                repaired = _attempt_repair(
                    contract_path, state_dir, state_path, state, contract, digest,
                    stage, "CODE_ERROR", str(exc), repair_runner)
                if not repaired and state["status"] not in TERMINAL:
                    _fail(state, "CODE_ERROR", str(exc), contract["budgets"]["max_retries"])
            except (OSError, RuntimeError) as exc:
                _fail(state, "ENVIRONMENT_ERROR", str(exc),
                      contract["budgets"]["max_retries"])
            write_state(state_path, state)
            steps += 1
            if state["status"] == "RETRYABLE":
                break
        if state["status"] == "BLOCKED_DATA":
            if state.get("final_outcome") != "BLOCKED_ACTION_REQUIRED":
                state["final_outcome"] = "BLOCKED_ACTION_REQUIRED"
                state["next_action"] = contract["pit"]["required_action"]
                report = {"schema_version": 1, "job_id": state["job_id"],
                    "outcome": state["final_outcome"], "contract_sha256": digest,
                    "git_head": state["git_head"],
                    "coordinator_sha256": state["coordinator_sha256"],
                    "input": state["evidence"].get("input"),
                    "pit": state["evidence"].get("pit"),
                    "reason": state.get("last_error"), "next_action": state["next_action"],
                    "model_calls": state["model_calls"], "generated_at_utc": now()}
                report_path = state_dir / "blocked_report.json"
                write_state(report_path, report)
                state["report"] = str(report_path)
                state["report_sha256"] = sha256(report_path)
                write_state(state_path, state)
        return state


def status(contract_path: Path, state_dir: Path) -> dict:
    contract, digest = load_contract(contract_path)
    path = state_dir.resolve() / "state.json"
    if not path.is_file() or path.is_symlink():
        return {"job_id": contract["job_id"], "status": "NOT_STARTED"}
    state = json.loads(path.read_text())
    if state["contract_sha256"] != digest:
        raise ValueError("Contract changed after job creation")
    return state


def main() -> int:
    parser = argparse.ArgumentParser(description="Autonomous Research Coordinator M1")
    parser.add_argument("command", choices=("start", "resume", "status", "result"))
    parser.add_argument("--contract", required=True, type=Path)
    parser.add_argument("--state-dir", required=True, type=Path)
    parser.add_argument("--max-steps", type=int, default=20)
    args = parser.parse_args()
    state = (run(args.contract, args.state_dir, max_steps=args.max_steps)
             if args.command in {"start", "resume"} else status(args.contract, args.state_dir))
    if args.command == "result" and state.get("status") == "COMPLETED":
        value = json.loads(Path(state["report"]).read_text())
    else:
        value = {key: state.get(key) for key in
                 ("job_id", "status", "final_outcome", "next_action", "model_calls",
                  "retry_count", "report", "report_sha256")}
    print(json.dumps(value, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
