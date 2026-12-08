"""Two-stage adaptive Regime190 research using the existing isolated Codex caller.

This is a job-specific experiment, not a new coordinator or supervisor.  The
model chooses only between frozen, locally executable contracts.  Host code
owns data timing, execution, arithmetic verification, budgets and status.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import random
import statistics
from pathlib import Path

import numpy as np
from jsonschema import validate
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score
from sklearn.preprocessing import StandardScaler

from .engine import canonical, now, write_state
from .isolated_codex import _try_reserve_request, call_structured
from .adaptive_research_verifier import verify

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
PRIVATE_ROOT = REPO_ROOT / ".universal_private"
SCHEMA = HERE / "adaptive_research_response.schema.json"
JOB_ID = "regime190_adaptive_research_pilot_20261206"
BASE_SHA = "85a162353e36d8d52e3bfd73fce3d764857f88d8"
MAX_CALLS = 6
TIMEOUT = 90
KOSPI = REPO_ROOT / "market-history/research/daily-index-validation-20261021/naver_kospi_daily.csv"
KOSDAQ = REPO_ROOT / "market-history/research/daily-index-validation-20261021/naver_kosdaq_daily.csv"
EXPECTED_INPUTS = {
    "kospi": "b243b958aae4ac360527f8d85e38c2696b8be4379bd77a0833ef977ec2595ae3",
    "kosdaq": "a3cccdd46ef9b6eb3cb6edf69f753f3b4e888f2b887b7b26f4c2e31126ade9fd",
}
CANDIDATES = {"KOSPI_VOLATILITY_DRAWDOWN", "KOSDAQ_RELATIVE_WEAKNESS_INCREMENTAL"}
ALL_SAFE = {
    "prior_close_only", "chronological_folds", "purge_five_sessions",
    "event_cluster_evaluation", "no_posthoc_threshold_tuning", "exploratory_non_pit",
}
SPLITS = (
    {"fold": 1, "train_start": "2005-01-01", "train_end": "2011-12-31",
     "validation_start": "2012-01-01", "validation_end": "2014-12-31"},
    {"fold": 2, "train_start": "2005-01-01", "train_end": "2014-12-31",
     "validation_start": "2015-01-01", "validation_end": "2017-12-31"},
)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _read_prices(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as stream:
        rows = [{"date": row["date"], "close": float(row["close"])}
                for row in csv.DictReader(stream)]
    if rows != sorted(rows, key=lambda item: item["date"]):
        raise ValueError("Price input is not strictly date ordered")
    if len({row["date"] for row in rows}) != len(rows):
        raise ValueError("Duplicate price date")
    return rows


def inventory() -> dict:
    actual = {"kospi": _sha(KOSPI), "kosdaq": _sha(KOSDAQ)}
    if actual != EXPECTED_INPUTS:
        raise ValueError("Approved input SHA mismatch")
    kospi, kosdaq = _read_prices(KOSPI), _read_prices(KOSDAQ)
    paired = len(set(row["date"] for row in kospi) & set(row["date"] for row in kosdaq))
    return {
        "input_sha256": actual,
        "kospi": {"rows": len(kospi), "start": kospi[0]["date"], "end": kospi[-1]["date"]},
        "kosdaq": {"rows": len(kosdaq), "start": kosdaq[0]["date"], "end": kosdaq[-1]["date"]},
        "paired_dates": paired,
        "classification": "EXPLORATORY_NON_PIT",
        "previous_use": [
            "The completed pilot rejected a joint lower-tertile momentum20 and relative_kosdaq20 cell on 20-session crash labels.",
            "The prior autonomous decline study used a five-feature KOSPI logistic model for a 5-session -3% label; it did not isolate a two-feature volatility/drawdown contract.",
            "The 2019-2025 interval has already been inspected and is excluded here.",
            "Rate-spread vintage and historical availability evidence remain insufficient for executable PIT research.",
        ],
    }


def _observations(kospi: list[dict], kosdaq: list[dict]) -> list[dict]:
    kd = {row["date"]: row["close"] for row in kosdaq}
    closes = [row["close"] for row in kospi]
    returns = [b / a - 1 for a, b in zip(closes, closes[1:])]
    output = []
    for i in range(61, len(kospi) - 5):
        prior_date, old_date = kospi[i - 1]["date"], kospi[i - 21]["date"]
        if prior_date not in kd or old_date not in kd:
            continue
        prior_returns = returns[i - 21:i - 1]
        return20 = closes[i - 1] / closes[i - 21] - 1
        features = {
            "volatility20": statistics.pstdev(prior_returns),
            "return20": return20,
            "drawdown60": closes[i - 1] / max(closes[i - 60:i]) - 1,
            "relative_kosdaq20": kd[prior_date] / kd[old_date] - 1 - return20,
        }
        output.append({
            "origin_index": i, "date": kospi[i]["date"],
            "end_date": kospi[i + 5]["date"], "features": features,
            "label": int(closes[i + 5] / closes[i] - 1 <= -0.03),
        })
    return output


def _feature_sets(candidate: str) -> tuple[list[str], list[str]]:
    if candidate == "KOSPI_VOLATILITY_DRAWDOWN":
        return [], ["volatility20", "drawdown60"]
    if candidate == "KOSDAQ_RELATIVE_WEAKNESS_INCREMENTAL":
        return (["volatility20", "drawdown60", "return20"],
                ["volatility20", "drawdown60", "return20", "relative_kosdaq20"])
    raise ValueError("Unsupported frozen candidate")


def _fit_predict(train: list[dict], sample: list[dict], names: list[str]) -> tuple[list[float], list[float]]:
    prior = (sum(item["label"] for item in train) + 1) / (len(train) + 2)
    if not names:
        return [prior] * len(train), [prior] * len(sample)
    scaler = StandardScaler().fit([[item["features"][name] for name in names] for item in train])
    model = LogisticRegression(C=1.0, max_iter=2000, random_state=0,
                               solver="liblinear").fit(
        scaler.transform([[item["features"][name] for name in names] for item in train]),
        [item["label"] for item in train])
    return (model.predict_proba(scaler.transform(
                [[item["features"][name] for name in names] for item in train]))[:, 1].tolist(),
            model.predict_proba(scaler.transform(
                [[item["features"][name] for name in names] for item in sample]))[:, 1].tolist())


def _quantile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, math.ceil(len(ordered) * fraction) - 1))]


def _clusters(records: list[dict]) -> list[list[int]]:
    positives = [index for index, item in enumerate(records) if item["label"]]
    groups: list[list[int]] = []
    for index in positives:
        origin = records[index]["origin_index"]
        if not groups or origin > records[groups[-1][-1]]["origin_index"] + 5:
            groups.append([index])
        else:
            groups[-1].append(index)
    return groups


def _metrics(records: list[dict], model: str) -> dict:
    labels = [item["label"] for item in records]
    scores = [item[model] for item in records]
    alerts = [score >= item[f"{model}_threshold"] for score, item in zip(scores, records)]
    tp = sum(alert and label for alert, label in zip(alerts, labels))
    fp = sum(alert and not label for alert, label in zip(alerts, labels))
    fn = sum(not alert and label for alert, label in zip(alerts, labels))
    clusters = _clusters(records)
    captured = sum(any(alerts[index] for index in group) for group in clusters)
    return {
        "n": len(records), "events": sum(labels), "event_clusters": len(clusters),
        "brier": statistics.fmean((score - label) ** 2 for score, label in zip(scores, labels)),
        "auprc": float(average_precision_score(labels, scores)),
        "alerts": sum(alerts), "tp": tp, "fp": fp, "fn": fn,
        "tn": len(labels) - tp - fp - fn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else 0.0,
        "event_clusters_captured": captured,
        "event_cluster_recall": captured / len(clusters) if clusters else 0.0,
    }


def _uncertainty(records: list[dict], seed: int = 20261206) -> dict:
    losses = [((item["baseline"] - item["label"]) ** 2
               - (item["candidate"] - item["label"]) ** 2) for item in records]
    rng = random.Random(seed)
    estimates, block = [], 20
    for _ in range(1000):
        sample = []
        while len(sample) < len(losses):
            start = rng.randrange(0, max(1, len(losses) - block + 1))
            sample.extend(losses[start:start + block])
        estimates.append(statistics.fmean(sample[:len(losses)]))
    return {"brier_improvement": statistics.fmean(losses),
            "moving_block_95ci": [_quantile(estimates, .025), _quantile(estimates, .975)],
            "block_sessions": block, "replicates": 1000, "seed": seed}


def run_experiment(candidate: str) -> dict:
    if candidate not in CANDIDATES:
        raise ValueError("Candidate is not executable")
    kospi, kosdaq = _read_prices(KOSPI), _read_prices(KOSDAQ)
    observations = _observations(kospi, kosdaq)
    baseline_features, candidate_features = _feature_sets(candidate)
    all_records, folds = [], []
    for split in SPLITS:
        valid = [item for item in observations
                 if split["validation_start"] <= item["date"] <= split["validation_end"]]
        boundary = valid[0]["origin_index"]
        train = [item for item in observations
                 if split["train_start"] <= item["date"] <= split["train_end"]
                 and item["origin_index"] + 5 < boundary]
        baseline_train, baseline_valid = _fit_predict(train, valid, baseline_features)
        candidate_train, candidate_valid = _fit_predict(train, valid, candidate_features)
        baseline_threshold = _quantile(baseline_train, .90)
        candidate_threshold = _quantile(candidate_train, .90)
        records = []
        for item, base, score in zip(valid, baseline_valid, candidate_valid):
            records.append({
                "fold": split["fold"], "origin_index": item["origin_index"],
                "date": item["date"], "end_date": item["end_date"],
                "label": item["label"], "features": item["features"],
                "baseline": base, "candidate": score,
                "baseline_threshold": baseline_threshold,
                "candidate_threshold": candidate_threshold,
            })
        fold_metrics = {name: _metrics(records, name) for name in ("baseline", "candidate")}
        folds.append({**split, "train_n": len(train), "train_last_origin": train[-1]["date"],
                      "train_last_label_endpoint": train[-1]["end_date"],
                      "validation_n": len(valid), "validation_events": sum(x["label"] for x in valid),
                      "baseline_features": baseline_features, "candidate_features": candidate_features,
                      "metrics": fold_metrics})
        all_records.extend(records)
    metrics = {name: _metrics(all_records, name) for name in ("baseline", "candidate")}
    uncertainty = _uncertainty(all_records)
    support = (all(fold["metrics"]["candidate"]["brier"]
                   < fold["metrics"]["baseline"]["brier"] for fold in folds)
               and uncertainty["moving_block_95ci"][0] > 0
               and metrics["candidate"]["auprc"] > metrics["baseline"]["auprc"])
    result = {
        "job_id": JOB_ID, "candidate_id": candidate,
        "classification": "EXPLORATORY_NON_PIT", "horizon_sessions": 5,
        "decline_threshold": -0.03, "folds": folds, "metrics": metrics,
        "paired_uncertainty": uncertainty, "prediction_records": all_records,
        "success_rule": "candidate Brier better in both folds; pooled paired 20-session block-bootstrap lower bound > 0; pooled candidate AUPRC > baseline",
        "supported": support,
        "conclusion": "SUPPORTED_EXPLORATORY" if support else "INCONCLUSIVE",
        "pit_verified": False, "independent_holdout": False,
    }
    result["calculation_sha256"] = hashlib.sha256(canonical(result)).hexdigest()
    return result


def _prompt(role: str, context: dict) -> str:
    catalog = {
        "KOSPI_VOLATILITY_DRAWDOWN": (
            "Frozen experiment: prior-close KOSPI volatility20 and drawdown60 logistic risk model versus fold training prior for a t..t+5 <= -3% KOSPI label."),
        "KOSDAQ_RELATIVE_WEAKNESS_INCREMENTAL": (
            "Frozen experiment: add prior-close KOSDAQ-minus-KOSPI 20-session relative return to a KOSPI volatility/drawdown/return20 logistic baseline for the same label."),
        "RATE_SPREAD_LAG": "Not executable: local historical release/vintage availability is insufficient.",
    }
    role_rules = {
        "INITIAL_RESEARCHER": "Use decision SELECT with one executable candidate, or STOP/NONE only if no defensible experiment exists.",
        "INITIAL_REVIEWER": "Use APPROVE, REVISE, or REJECT and keep the reviewed candidate_id.",
        "CONTRACT_RESEARCHER": "Use FREEZE with the original candidate after addressing every review item, or STOP/NONE.",
        "FOLLOWUP_RESEARCHER": "Use RUN_FOLLOWUP with a distinct executable candidate tied to experiment 1 facts, or STOP/NONE.",
        "FOLLOWUP_REVIEWER": "Use APPROVE, REVISE, or REJECT for the proposed follow-up and keep its candidate_id.",
        "FINAL_REVIEWER": "Use VALID or INVALID with candidate_id NONE after checking both experiments and the limited claims.",
    }
    return (
        f"You are {role} in a bounded adaptive research job. Return only schema fields. "
        "Do not use tools and do not claim independent-model review, PIT verification, or untouched holdout evidence. "
        "No threshold search or redefinition is allowed. The 0.90 alert budget, 5-session -3% label, folds, features, models and success rule are host-frozen. "
        "Reviewer roles must independently criticize leakage, selection bias, post-hoc adaptation, overlapping events and uncertainty. "
        f"Role rule: {role_rules[role]} "
        f"Catalog: {json.dumps(catalog, ensure_ascii=False)}\n"
        f"Context: {json.dumps(context, ensure_ascii=False)}"
    )


def _model_result(result: dict) -> dict:
    """Bound model context to reviewed aggregates, never row-level predictions."""
    allowed = (
        "job_id", "candidate_id", "classification", "horizon_sessions",
        "decline_threshold", "folds", "metrics", "paired_uncertainty",
        "success_rule", "supported", "conclusion", "pit_verified",
        "independent_holdout", "calculation_sha256",
    )
    return {name: result[name] for name in allowed}


def _model_experiment(experiment: dict) -> dict:
    result = experiment["result"]
    verification = experiment["verification"]
    return {
        "result": _model_result(result),
        "verification": {
            "ok": verification["ok"],
            "errors": verification["errors"],
            "prediction_rows": verification["prediction_rows"],
            "events": verification["events"],
            "calculation_sha256": verification["calculation_sha256"],
            "input_sha256": verification["input_sha256"],
        },
    }


def _reviewer_execution_evidence(state_dir: Path, state: dict,
                                 roles: tuple[str, ...]) -> list[dict]:
    """Load and verify actual preceding-call evidence before exposing it to a reviewer."""
    calls = state.get("calls", [])
    if len(calls) < len(roles):
        raise ValueError("Required reviewer execution evidence is missing")
    output = []
    for number, role in enumerate(roles, 1):
        ledger = calls[number - 1]
        call_dir = state_dir / f"call_{number:02d}_{role.lower()}"
        request_path = call_dir / "request.json"
        manifest_path = call_dir / "execution_manifest.json"
        response_path = call_dir / "response.json"
        if not all(path.is_file() and not path.is_symlink()
                   for path in (request_path, manifest_path, response_path)):
            raise ValueError(f"Required reviewer evidence file missing for call {number}")
        request = json.loads(request_path.read_text())
        raw_manifest = manifest_path.read_bytes()
        manifest = json.loads(raw_manifest)
        manifest_sha = hashlib.sha256(raw_manifest).hexdigest()
        response_sha = _sha(response_path)
        if (ledger.get("call_number", number) != number or ledger.get("role") != role
                or ledger.get("status") != "VERIFIED" or ledger.get("exit_code") != 0
                or request.get("job_id") != JOB_ID or request.get("call_number") != number
                or request.get("role") != role or request.get("status") != "VERIFIED"
                or request.get("exit_code") != 0
                or request.get("execution_manifest_sha256") != manifest_sha
                or ledger.get("execution_manifest_sha256") != manifest_sha
                or request.get("response_sha256") != response_sha
                or ledger.get("response_sha256") != response_sha
                or request.get("input_sha256") != manifest.get("input_sha256")
                or ledger.get("input_sha256") != request.get("input_sha256")):
            raise ValueError(f"Reviewer evidence identity or SHA mismatch for call {number}")
        response = json.loads(response_path.read_text())
        validate(response, json.loads((call_dir / "schema.json").read_text()))
        if response.get("role") != role:
            raise ValueError(f"Reviewer evidence response role mismatch for call {number}")
        output.append({
            "job_id": JOB_ID, "call_number": number, "role": role,
            "exit_code": 0, "response_schema_validation": "PASS",
            "input_sha256": request["input_sha256"],
            "response_sha256": response_sha,
            "manifest_sha256": manifest_sha,
            "manifest": manifest,
        })
    return output


def _prelaunch_reservation(state_dir: Path, state: dict, role: str) -> tuple[int, Path] | None:
    """Reuse only a reservation proven not to have reached execution preflight."""
    number = state.get("calls_reserved", 0)
    if number != len(state.get("calls", [])) + 1:
        return None
    call_dir = state_dir / f"call_{number:02d}_{role.lower()}"
    request_path = call_dir / "request.json"
    if not request_path.is_file():
        return None
    request = json.loads(request_path.read_text())
    if (request.get("role") != role or request.get("status") not in {"RESERVED", "PRELAUNCH_BLOCKED"}
            or any((call_dir / name).exists()
                   for name in ("execution_manifest.json", "schema.json", "response.json"))):
        return None
    return number, call_dir


def _call(state_dir: Path, state: dict, role: str, context: dict) -> dict:
    prompt = _prompt(role, context)
    recovery = _prelaunch_reservation(state_dir, state, role)
    if recovery:
        number, call_dir = recovery
        previous = json.loads((call_dir / "request.json").read_text())
        prelaunch_failures = previous.get("prelaunch_failures", [])
        prelaunch_failures.append({
            "input_sha256": previous["input_sha256"],
            "status": previous["status"],
            "reason": previous.get("reason", "host validation rejected before execution manifest"),
        })
    else:
        number = state["calls_reserved"] + 1
        if number > MAX_CALLS:
            raise ValueError("Model call budget exhausted")
        call_dir = state_dir / f"call_{number:02d}_{role.lower()}"
        call_dir.mkdir(mode=0o700, parents=True, exist_ok=False)
        prelaunch_failures = []
    request = {"schema_version": 1, "job_id": JOB_ID, "call_number": number,
               "role": role, "budget_max": MAX_CALLS, "timeout_seconds": TIMEOUT,
               "input_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
               "status": "RESERVED", "reserved_at_utc": now()}
    if prelaunch_failures:
        request["prelaunch_failures"] = prelaunch_failures
        write_state(call_dir / "request.json", request)
    else:
        if not _try_reserve_request(call_dir / "request.json", request):
            raise RuntimeError("Call reservation collision")
        state["calls_reserved"] = number
    state["remaining_calls"] = MAX_CALLS - number
    write_state(state_dir / "state.json", state)
    try:
        completed = call_structured(prompt, SCHEMA, "response.json", call_dir, timeout=TIMEOUT)
    except ValueError as exc:
        if not any((call_dir / name).exists()
                   for name in ("execution_manifest.json", "schema.json", "response.json")):
            request["status"] = "PRELAUNCH_BLOCKED"
            request["reason"] = str(exc)
            write_state(call_dir / "request.json", request)
        raise
    request["exit_code"] = completed.returncode
    request["stdout"] = completed.stdout[-4000:]
    request["stderr"] = completed.stderr[-4000:]
    response = call_dir / "response.json"
    if completed.returncode != 0 or not response.is_file():
        request["status"] = "UNCERTAIN" if completed.returncode is None else "FAILED"
        write_state(call_dir / "request.json", request)
        state["status"] = "BLOCKED_MODEL_CALL"
        write_state(state_dir / "state.json", state)
        raise RuntimeError(f"Codex call {number} failed without retry")
    value = json.loads(response.read_text())
    validate(value, json.loads(SCHEMA.read_text()))
    if value["role"] != role:
        raise ValueError("Model role mismatch")
    request["status"] = "VERIFIED"
    request["response_sha256"] = _sha(response)
    request["execution_manifest_sha256"] = _sha(call_dir / "execution_manifest.json")
    write_state(call_dir / "request.json", request)
    state.setdefault("calls", []).append({k: request[k] for k in
        ("call_number", "role", "status", "input_sha256", "response_sha256",
         "execution_manifest_sha256", "exit_code", "timeout_seconds")})
    write_state(state_dir / "state.json", state)
    return value


def _safe(response: dict) -> bool:
    return all(response["safeguards"][name] for name in ALL_SAFE)


def _host_outcome_audit(state: dict) -> dict:
    """Derive workflow outcomes from host evidence, not model self-attestation."""
    expected_roles = [
        "INITIAL_RESEARCHER", "INITIAL_REVIEWER", "CONTRACT_RESEARCHER",
        "FOLLOWUP_RESEARCHER", "FOLLOWUP_REVIEWER", "FINAL_REVIEWER",
    ]
    calls = state.get("calls", [])
    decisions = state.get("model_decisions", {})
    exp1 = state.get("experiment_1", {})
    exp2 = state.get("experiment_2", {})
    call_chain_verified = (
        [item.get("role") for item in calls] == expected_roles
        and all(item.get("status") == "VERIFIED" and item.get("exit_code") == 0
                and item.get("response_sha256") and item.get("execution_manifest_sha256")
                for item in calls)
    )
    review_applied = (
        decisions.get("initial_reviewer", {}).get("decision") in {"APPROVE", "REVISE"}
        and decisions.get("contract_researcher", {}).get("decision") == "FREEZE"
        and state.get("experiment_1_contract", {}).get("reviewer_required_changes")
            == decisions.get("initial_reviewer", {}).get("required_changes")
    )
    first_verified = bool(exp1.get("verification", {}).get("ok"))
    followup_selected = (
        decisions.get("followup_researcher", {}).get("decision") == "RUN_FOLLOWUP"
        and decisions.get("followup_researcher", {}).get("candidate_id") in CANDIDATES
        and decisions.get("followup_researcher", {}).get("candidate_id")
            != state.get("experiment_1_contract", {}).get("candidate_id")
    )
    followup_reviewed = (
        decisions.get("followup_reviewer", {}).get("decision") == "APPROVE"
        and decisions.get("followup_reviewer", {}).get("candidate_id")
            == decisions.get("followup_researcher", {}).get("candidate_id")
    )
    second_verified = bool(exp2.get("verification", {}).get("ok"))
    collaboration = call_chain_verified and review_applied
    completed = collaboration and first_verified and bool(state.get("final_review"))
    adaptive = completed and followup_selected and followup_reviewed and second_verified
    return {
        "call_chain_verified": call_chain_verified,
        "review_applied": review_applied,
        "first_experiment_independently_recalculated": first_verified,
        "followup_selected_from_first_result": followup_selected,
        "followup_independently_reviewed": followup_reviewed,
        "second_experiment_independently_recalculated": second_verified,
        "final_reviewer_decision": state.get("final_review", {}).get("decision"),
        "AI_COLLABORATION_VERIFIED": collaboration,
        "AUTONOMOUS_RESEARCH_COMPLETED": completed,
        "ADAPTIVE_RESEARCH_VERIFIED": adaptive,
        "experiment_1_conclusion": exp1.get("result", {}).get("conclusion"),
        "experiment_2_conclusion": exp2.get("result", {}).get("conclusion"),
    }


def _finalize_state(state_path: Path, state: dict) -> dict:
    audit = _host_outcome_audit(state)
    state["host_outcome_audit"] = audit
    state["outcomes"] = {
        name: audit[name] for name in (
            "AI_COLLABORATION_VERIFIED", "AUTONOMOUS_RESEARCH_COMPLETED",
            "ADAPTIVE_RESEARCH_VERIFIED",
        )
    }
    state["outcomes"]["INCONCLUSIVE"] = (
        audit["experiment_1_conclusion"] == "INCONCLUSIVE"
        and audit["experiment_2_conclusion"] in {None, "INCONCLUSIVE"}
    )
    state["updated_at_utc"] = now()
    unhashed = dict(state)
    unhashed.pop("state_payload_sha256", None)
    state["state_payload_sha256"] = hashlib.sha256(canonical(unhashed)).hexdigest()
    write_state(state_path, state, update_timestamp=False)
    return state


def run(state_dir: Path) -> dict:
    state_dir = state_dir.resolve()
    if not state_dir.is_relative_to(PRIVATE_ROOT.resolve()) or state_dir == PRIVATE_ROOT.resolve():
        raise ValueError("State must be a dedicated private Job directory")
    state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    state_path = state_dir / "state.json"
    if state_path.exists():
        state = json.loads(state_path.read_text())
        if state.get("status") == "COMPLETED":
            return _finalize_state(state_path, state)
        expected_role = None
        if "initial_researcher" not in state.get("model_decisions", {}):
            expected_role = "INITIAL_RESEARCHER"
        elif "initial_reviewer" not in state.get("model_decisions", {}):
            expected_role = "INITIAL_REVIEWER"
        elif "contract_researcher" not in state.get("model_decisions", {}):
            expected_role = "CONTRACT_RESEARCHER"
        elif "followup_researcher" not in state.get("model_decisions", {}):
            expected_role = "FOLLOWUP_RESEARCHER"
        elif "followup_reviewer" not in state.get("model_decisions", {}):
            expected_role = "FOLLOWUP_REVIEWER"
        elif "final_reviewer" not in state.get("model_decisions", {}):
            expected_role = "FINAL_REVIEWER"
        if (state.get("calls_reserved") != len(state.get("calls", []))
                and (expected_role is None
                     or _prelaunch_reservation(state_dir, state, expected_role) is None)):
            raise RuntimeError("Incomplete Job requires manual checkpoint review; calls are never replayed")
    else:
        state = {"schema_version": 1, "job_id": JOB_ID, "base_git_sha": BASE_SHA,
                 "status": "STARTED", "calls_reserved": 0, "remaining_calls": MAX_CALLS,
                 "started_at_utc": now(), "inventory": inventory(), "calls": []}
        write_state(state_path, state)
    decisions = state.setdefault("model_decisions", {})
    initial = decisions.get("initial_researcher")
    if initial is None:
        initial = _call(state_dir, state, "INITIAL_RESEARCHER", state["inventory"])
        decisions["initial_researcher"] = initial
        write_state(state_path, state)
    if initial["decision"] != "SELECT" or initial["candidate_id"] not in CANDIDATES:
        state["status"] = "COMPLETED_INCONCLUSIVE"
        state["stop_reason"] = initial["reason"]
        write_state(state_path, state)
        return state
    reviewer = decisions.get("initial_reviewer")
    if reviewer is None:
        reviewer = _call(state_dir, state, "INITIAL_REVIEWER", {
            "inventory": state["inventory"], "proposal": initial})
        decisions["initial_reviewer"] = reviewer
        write_state(state_path, state)
    contract = decisions.get("contract_researcher")
    if contract is None:
        contract = _call(state_dir, state, "CONTRACT_RESEARCHER", {
            "proposal": initial, "review": reviewer})
    if (contract["decision"] != "FREEZE" or contract["candidate_id"] != initial["candidate_id"]
            or reviewer["decision"] not in {"APPROVE", "REVISE"}
            or reviewer["candidate_id"] != initial["candidate_id"] or not _safe(contract)):
        state["status"] = "COMPLETED_INCONCLUSIVE"
        state["stop_reason"] = "Initial contract was not safely frozen"
        write_state(state_path, state)
        return state
        decisions["contract_researcher"] = contract
        state["experiment_1_contract"] = {"candidate_id": contract["candidate_id"],
            "model_response_sha256": state["calls"][-1]["response_sha256"],
            "reviewer_decision": reviewer["decision"],
            "reviewer_required_changes": reviewer["required_changes"],
            "researcher_review_response": contract["evidence"],
            "host_frozen": {"splits": SPLITS, "horizon_sessions": 5,
                            "decline_threshold": -0.03, "alert_quantile": .90}}
        write_state(state_path, state)
    if "experiment_1" not in state:
        result1 = run_experiment(contract["candidate_id"])
        verified1 = verify(result1, KOSPI, KOSDAQ)
        if not verified1["ok"]:
            raise RuntimeError("Independent verification failed for experiment 1")
        state["experiment_1"] = {"result": result1, "verification": verified1}
        write_state(state_path, state)
    result1 = state["experiment_1"]["result"]
    followup = decisions.get("followup_researcher")
    if followup is None:
        followup = _call(state_dir, state, "FOLLOWUP_RESEARCHER", {
            "first_contract": state["experiment_1_contract"],
            "first_result": _model_result(result1),
            "rule": "Choose a distinct remaining executable cause or STOP; do not tune the first experiment."})
        decisions["followup_researcher"] = followup
        write_state(state_path, state)
    followup_review = decisions.get("followup_reviewer")
    if followup_review is None:
        followup_review = _call(state_dir, state, "FOLLOWUP_REVIEWER", {
            "first_contract": state["experiment_1_contract"],
            "first_result": _model_result(result1),
            "followup": followup})
        decisions["followup_reviewer"] = followup_review
        write_state(state_path, state)
    ran_second = (followup["decision"] == "RUN_FOLLOWUP"
                  and followup["candidate_id"] in CANDIDATES
                  and followup["candidate_id"] != contract["candidate_id"]
                  and followup_review["decision"] == "APPROVE"
                  and followup_review["candidate_id"] == followup["candidate_id"]
                  and _safe(followup) and _safe(followup_review))
    if ran_second and "experiment_2" not in state:
        state["experiment_2_contract"] = {"candidate_id": followup["candidate_id"],
            "researcher_response_sha256": state["calls"][-2]["response_sha256"],
            "reviewer_response_sha256": state["calls"][-1]["response_sha256"],
            "host_frozen": {"splits": SPLITS, "horizon_sessions": 5,
                            "decline_threshold": -0.03, "alert_quantile": .90}}
        result2 = run_experiment(followup["candidate_id"])
        verified2 = verify(result2, KOSPI, KOSDAQ)
        if not verified2["ok"]:
            raise RuntimeError("Independent verification failed for experiment 2")
        state["experiment_2"] = {"result": result2, "verification": verified2}
    elif not ran_second and "experiment_2" not in state:
        state["experiment_2"] = {"executed": False, "reason": followup_review["reason"]}
    write_state(state_path, state)
    final_review = decisions.get("final_reviewer")
    if final_review is None:
        final_review = _call(state_dir, state, "FINAL_REVIEWER", {
            "experiment_1": _model_experiment(state["experiment_1"]),
            "experiment_2": (_model_experiment(state["experiment_2"])
                             if ran_second else state["experiment_2"]),
            "verified_execution_evidence": _reviewer_execution_evidence(
                state_dir, state, ("INITIAL_RESEARCHER", "INITIAL_REVIEWER",
                                   "CONTRACT_RESEARCHER", "FOLLOWUP_RESEARCHER",
                                   "FOLLOWUP_REVIEWER")),
            "claims": ["AI_COLLABORATION_VERIFIED", "AUTONOMOUS_RESEARCH_COMPLETED",
                       "ADAPTIVE_RESEARCH_VERIFIED if and only if experiment 2 executed and verified",
                       "All scientific claims remain EXPLORATORY_NON_PIT"]})
    state["final_review"] = final_review
    decisions["final_reviewer"] = final_review
    state["status"] = "COMPLETED"
    state["completed_at_utc"] = now()
    return _finalize_state(state_path, state)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--state-dir", type=Path, default=PRIVATE_ROOT / JOB_ID)
    parser.add_argument("--inventory", action="store_true")
    args = parser.parse_args()
    value = inventory() if args.inventory else run(args.state_dir)
    print(json.dumps(value, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
