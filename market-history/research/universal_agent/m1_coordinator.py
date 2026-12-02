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
import statistics
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

from jsonschema import validate

from .engine import canonical, locked_state, now, write_state

SCHEMA = Path(__file__).with_name("m1_contract.schema.json")
REPO_ROOT = Path(__file__).resolve().parents[3]
STAGES = ("CREATED", "PLANNING", "DATA_CHECK", "RESEARCH", "VALIDATION", "REPORT",
          "COMPLETED")
TERMINAL = {"COMPLETED", "BLOCKED_DATA", "BLOCKED_PERMISSION", "FAILED",
            "BUDGET_EXHAUSTED"}
ERROR_POLICY = {
    "DATA_MISSING": {"retryable": False, "max_attempts": 1, "status": "BLOCKED_DATA"},
    "CODE_ERROR": {"retryable": True, "max_attempts": 2, "status": "FAILED"},
    "TEST_ERROR": {"retryable": True, "max_attempts": 2, "status": "FAILED"},
    "TIMEOUT": {"retryable": True, "max_attempts": 2, "status": "BUDGET_EXHAUSTED"},
    "ENVIRONMENT_ERROR": {"retryable": True, "max_attempts": 2, "status": "FAILED"},
}


class DataProblem(ValueError):
    """Reviewed input exists, but its identity, schema, or coverage is unusable."""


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
    return contract, hashlib.sha256(raw).hexdigest()


def _new_state(contract: dict, digest: str) -> dict:
    return {
        "schema_version": 1, "job_id": contract["job_id"], "contract_sha256": digest,
        "status": "CREATED", "stage_attempts": {}, "events": [], "evidence": {},
        "model_calls": 0, "retry_count": 0, "started_at_utc": now(),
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
        return {"ok": False, "status": pit["status"], "reason": pit["evidence"]}
    if pit["decision_lag_sessions"] < 1 or pit["feature_uses_through"] != "PRIOR_CLOSE":
        return {"ok": False, "status": "INVALID", "reason": "Feature timing is not lagged"}
    return {"ok": True, "status": "VERIFIED", "rows": len(rows),
            "decision_lag_sessions": pit["decision_lag_sessions"],
            "semantic_limit": "Verifies declared availability and lag, not assertion meaning"}


def _quantile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, math.ceil(q * len(ordered)) - 1))]


def calculate(contract: dict, rows: list[dict]) -> dict:
    spec = contract["experiment"]
    lookback, horizon = spec["lookback_sessions"], spec["horizon_sessions"]
    closes = [row["close"] for row in rows]
    returns = [b / a - 1 for a, b in zip(closes, closes[1:])]
    observations = []
    for i in range(lookback + 1, len(rows) - horizon):
        # Signal at row i uses returns ending at i-1; the outcome starts at i.
        volatility = statistics.pstdev(returns[i - lookback - 1:i - 1])
        outcome = int(closes[i + horizon] / closes[i] - 1 <= spec["decline_threshold"])
        observations.append((rows[i]["date"], volatility, outcome))
    train = [item for item in observations if item[0] <= spec["train_end"]]
    valid = [item for item in observations if spec["validation_start"] <= item[0]
             <= spec["validation_end"]]
    if len(train) < 252 or len(valid) < 100:
        raise ValueError("Chronological train or validation sample is insufficient")
    threshold = _quantile([item[1] for item in train], spec["signal_quantile"])
    prior = (1 + sum(item[2] for item in train)) / (2 + len(train))
    high = [item[2] for item in train if item[1] >= threshold]
    low = [item[2] for item in train if item[1] < threshold]
    probabilities = {
        False: (sum(low) + 2 * prior) / (len(low) + 2),
        True: (sum(high) + 2 * prior) / (len(high) + 2),
    }

    def score(sample: list[tuple[str, float, int]]) -> dict:
        predicted = [(probabilities[v >= threshold], y, v >= threshold, day)
                     for day, v, y in sample]
        labels = [(p >= spec["classification_cutoff"], y) for p, y, _, _ in predicted]
        tp = sum(p and y for p, y in labels); fp = sum(p and not y for p, y in labels)
        fn = sum(not p and y for p, y in labels); tn = len(labels) - tp - fp - fn
        yearly = {}
        for p, y, signal, day in predicted:
            entry = yearly.setdefault(day[:4], {"n": 0, "events": 0, "signals": 0})
            entry["n"] += 1; entry["events"] += y; entry["signals"] += signal
        return {
            "n": len(predicted), "events": tp + fn, "signals": sum(s for _, _, s, _ in predicted),
            "false_alarms": fp, "misses": fn,
            "false_alarm_rate": fp / (fp + tn) if fp + tn else None,
            "miss_rate": fn / (fn + tp) if fn + tp else None,
            "brier": statistics.fmean((p - y) ** 2 for p, y, _, _ in predicted),
            "baseline_brier": statistics.fmean((prior - y) ** 2 for _, y, _, _ in predicted),
            "yearly": yearly,
        }
    validation = score(valid)
    supported = validation["brier"] + spec["minimum_brier_improvement"] \
        <= validation["baseline_brier"]
    return {"indicator": "lagged_prior_close_volatility", "threshold": threshold,
            "training_n": len(train), "training_event_prior": prior,
            "validation": validation, "hypothesis_supported": supported,
            "conclusion": "SUPPORTED" if supported else "NOT_SUPPORTED"}


def _independent_verify(contract: dict, rows: list[dict], result: dict) -> dict:
    recomputed = calculate(contract, rows)
    left = hashlib.sha256(canonical(result)).hexdigest()
    right = hashlib.sha256(canonical(recomputed)).hexdigest()
    return {"ok": left == right, "result_sha256": left, "recomputed_sha256": right,
            "assertion_semantics": "NOT_PROVEN_BY_EXECUTION; fixed contract reviewed separately"}


def _codex_review(contract: dict, state_dir: Path) -> dict:
    if contract["planner_mode"] != "codex":
        return {"status": "DETERMINISTIC_REVIEWED_CONTRACT", "codex_calls": 0}
    from .isolated_codex import generate
    (state_dir / "codex").mkdir(mode=0o700, parents=True, exist_ok=True)
    result = generate(contract["objective"] + "\nHypothesis: " + contract["hypothesis"],
                      state_dir / "codex", timeout=min(90, contract["budgets"]["max_seconds"]))
    return {key: result.get(key) for key in
            ("status", "codex_calls", "model", "prompt_sha256", "response_sha256", "reason")}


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


def run(contract_path: Path, state_dir: Path, *, max_steps: int = 20) -> dict:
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
                    if contract["planner_mode"] == "codex" and review["status"] != "REAL_AI_VERIFIED":
                        raise RuntimeError("Codex planning review unavailable: " + str(review))
                    _transition(state, "PLANNING", "Research contract and bounded plan accepted", review)
                elif stage == "PLANNING":
                    _transition(state, "DATA_CHECK", "Proceed to deterministic input and PIT checks",
                                {"plan_sha256": hashlib.sha256(canonical(contract["experiment"])).hexdigest()})
                elif stage == "DATA_CHECK":
                    rows, source = _rows(contract)
                    pit = _pit_gate(contract, rows)
                    state["evidence"]["input"] = source
                    state["evidence"]["pit"] = pit
                    if not pit["ok"]:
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
                    outcome = "COMPLETED_VERIFIED" if conclusion == "SUPPORTED" else "COMPLETED_NEGATIVE"
                    report = {"schema_version": 1, "job_id": state["job_id"], "outcome": outcome,
                              "contract_sha256": digest, "input": state["evidence"]["input"],
                              "pit": state["evidence"]["pit"], "result": state["research_result"],
                              "validation": state["evidence"]["VALIDATION"],
                              "model_calls": state["model_calls"], "generated_at_utc": now()}
                    report_path = state_dir / "final_report.json"
                    write_state(report_path, report)
                    state["report"] = str(report_path)
                    state["report_sha256"] = sha256(report_path)
                    state["final_outcome"] = outcome
                    _transition(state, "COMPLETED", "Verified report persisted")
            except (FileNotFoundError, DataProblem) as exc:
                _fail(state, "DATA_MISSING", str(exc), contract["budgets"]["max_retries"])
            except AssertionError as exc:
                _fail(state, "TEST_ERROR", str(exc), contract["budgets"]["max_retries"])
            except (ValueError, ArithmeticError, csv.Error) as exc:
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
