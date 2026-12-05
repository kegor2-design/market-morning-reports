"""Bounded M2 feedback loop between the M1 Coordinator and real Codex.

Codex can propose only a schema-bounded research task.  This module owns call
reservation, policy validation, deterministic task selection, and checkpoints.
It never activates data, tools, generated code, or production access.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import subprocess
from pathlib import Path

from jsonschema import Draft202012Validator, ValidationError, validate

from .engine import locked_state, now, write_state
from .isolated_codex import _try_reserve_request, call_structured
from .self_repair import redact_bounded

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
SCHEMA = HERE / "m2_review.schema.json"
TERMINAL = {"BLOCKED_DATA", "BLOCKED", "FAILED", "COMPLETED"}
GLOBAL_BUDGET_LOCK = REPO_ROOT / ".universal_private" / ".m2_global_budget"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


_SUPPORTED_SCHEMA_KEYS = {"$schema", "type", "properties", "required",
                          "additionalProperties", "enum", "const", "items",
                          "minLength", "maxLength", "minItems", "maxItems"}
_JSON_TYPES = {"string", "number", "integer", "boolean", "object", "array", "null"}


def _value_matches_type(value, kind: str) -> bool:
    if kind == "null":
        return value is None
    if kind == "boolean":
        return isinstance(value, bool)
    if kind == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if kind == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return ((kind == "string" and isinstance(value, str))
            or (kind == "object" and isinstance(value, dict))
            or (kind == "array" and isinstance(value, list)))


def _m2_schema_probe() -> dict:
    text = "This finding explains the fixed observation without claiming validation."
    return {"decision": "ACCEPT", "assessment": {
        "low_event_rate": text, "cutoff_and_zero_alerts": text,
        "regime_vs_alert": text, "probability_vs_binary_metrics": text,
        "holdout_reuse": text, "independent_data": text,
        "time_order_and_pit": text}, "proposal": {
        "title": "Seal a new chronological validation sample",
        "hypothesis": "A frozen volatility mapping improves Brier score on new data.",
        "action": "EVALUATE_ON_SEALED_FUTURE_HOLDOUT",
        "data_requirement": "NEW_SEALED_POST_2025_KOSPI",
        "primary_metric": "BRIER_VS_FROZEN_TRAINING_PRIOR",
        "classification_cutoff_role": "DESCRIPTIVE_ONLY",
        "time_ordered_training": True,
        "reuse_2019_2025_for_selection_and_validation": False,
        "pit_status": "REQUIRES_VERIFICATION", "execution_authorized": False,
        "rejection_rule": "Reject unless frozen Brier improvement clears uncertainty.",
        "next_task": "SEAL_INDEPENDENT_DATA",
        "reasons": ["The old holdout informed planning already.",
                    "Probability and alert metrics answer different questions."]}}


def preflight_response_schema(path: Path = SCHEMA, *, valid_probe: dict | None = None,
                              invalid_probe: dict | None = None) -> dict:
    """Offline-check the reviewed M2 schema against the provider's strict subset."""
    if path.is_symlink() or not path.is_file():
        raise ValueError("M2 response schema must be a regular file")
    raw = path.read_bytes()
    schema = json.loads(raw)
    Draft202012Validator.check_schema(schema)
    if schema.get("$schema") != "https://json-schema.org/draft/2020-12/schema":
        raise ValueError("M2 response schema draft changed")
    counts = {"objects": 0, "properties": 0, "enums": 0, "enum_values": 0,
              "consts": 0, "max_depth": 0, "schema_string_chars": 0}

    def visit(node: dict, location: str, depth: int) -> None:
        if not isinstance(node, dict):
            raise ValueError(f"{location}: schema node must be an object")
        unsupported = set(node) - _SUPPORTED_SCHEMA_KEYS
        if unsupported:
            raise ValueError(f"{location}: unsupported Structured Outputs keywords: "
                             f"{sorted(unsupported)}")
        declared = node.get("type")
        declared_types = ([declared] if isinstance(declared, str) else declared)
        if (not isinstance(declared_types, list) or not declared_types
                or any(kind not in _JSON_TYPES for kind in declared_types)):
            raise ValueError(f"{location}: schema must specify an explicit supported type")
        if len(set(declared_types)) != len(declared_types):
            raise ValueError(f"{location}: duplicate JSON type")
        counts["max_depth"] = max(counts["max_depth"], depth)
        if depth > 10:
            raise ValueError("M2 response schema exceeds provider nesting limit")
        for key in ("minLength", "maxLength", "minItems", "maxItems"):
            if key in node and (not isinstance(node[key], int)
                                or isinstance(node[key], bool) or node[key] < 0):
                raise ValueError(f"{location}: invalid {key}")
        if "enum" in node:
            values = node["enum"]
            if not isinstance(values, list) or not values:
                raise ValueError(f"{location}: enum must be a non-empty array")
            if any(not any(_value_matches_type(value, kind)
                           for kind in declared_types) for value in values):
                raise ValueError(f"{location}: enum value does not match explicit type")
            counts["enums"] += 1
            counts["enum_values"] += len(values)
        if "const" in node:
            if not any(_value_matches_type(node["const"], kind)
                       for kind in declared_types):
                raise ValueError(f"{location}: const value does not match explicit type")
            counts["consts"] += 1
        if "object" in declared_types:
            properties = node.get("properties")
            required = node.get("required")
            if not isinstance(properties, dict) or not isinstance(required, list):
                raise ValueError(f"{location}: object properties and required are mandatory")
            if node.get("additionalProperties") is not False:
                raise ValueError(f"{location}: additionalProperties must be false")
            if len(required) != len(set(required)) or set(required) != set(properties):
                raise ValueError(f"{location}: required must exactly match properties")
            counts["objects"] += 1
            counts["properties"] += len(properties)
            for name, child in properties.items():
                counts["schema_string_chars"] += len(name)
                visit(child, f"{location}/properties/{name}", depth + 1)
        elif any(key in node for key in ("properties", "required", "additionalProperties")):
            raise ValueError(f"{location}: object keywords require object type")
        if "array" in declared_types:
            if "items" not in node:
                raise ValueError(f"{location}: array items schema is mandatory")
            visit(node["items"], f"{location}/items", depth + 1)
        elif "items" in node:
            raise ValueError(f"{location}: items requires array type")
        for key in ("enum", "const"):
            values = node.get(key, []) if key == "enum" else [node[key]] if key in node else []
            counts["schema_string_chars"] += sum(len(value) for value in values
                                                  if isinstance(value, str))

    if not isinstance(schema, dict) or schema.get("type") != "object":
        raise ValueError("M2 response schema root must be an object")
    visit(schema, "$", 0)
    if counts["properties"] > 5000 or counts["enum_values"] > 1000:
        raise ValueError("M2 response schema exceeds provider size limits")
    if counts["schema_string_chars"] > 120_000:
        raise ValueError("M2 response schema exceeds provider string limit")
    validator = Draft202012Validator(schema)
    probe = valid_probe if valid_probe is not None else _m2_schema_probe()
    validator.validate(probe)
    rejected = (invalid_probe if invalid_probe is not None else copy.deepcopy(probe))
    if invalid_probe is None:
        rejected["proposal"]["primary_metric"] = "UNAPPROVED_METRIC"
    try:
        validator.validate(rejected)
    except ValidationError:
        pass
    else:
        raise ValueError("M2 response schema accepted the invalid offline probe")
    return {**counts, "schema_sha256": hashlib.sha256(raw).hexdigest(),
            "valid_probe": "PASS", "invalid_probe": "REJECTED",
            "provider_confirmation_required": True}


def continue_unverified_evidence(source_state: Path, expected_response_sha256: str,
                                 continuation_dir: Path) -> dict:
    """Read-only audit of one UNVERIFIED review; persist a resumable evidence plan."""
    source_state = source_state.resolve(strict=True)
    private_root = GLOBAL_BUDGET_LOCK.parent.resolve(strict=True)
    if (not source_state.is_relative_to(private_root) or source_state.is_symlink()
            or source_state.name != "state.json"):
        raise ValueError("Source checkpoint must be a private M2 state file")
    original_state_bytes = source_state.read_bytes()
    state = json.loads(original_state_bytes)
    if state.get("job_id") != "kospi_volatility_feedback_m2_live_v2_20261205":
        raise ValueError("Unexpected source M2 Job")
    review = state.get("latest_review")
    if not isinstance(review, dict) or review.get("decision") != "UNVERIFIED":
        raise ValueError("Source Job is not an UNVERIFIED review")
    if state.get("collaboration_status") != "M2_COLLABORATION_VERIFIED":
        raise ValueError("Source collaboration record is not verified")
    response_path = source_state.parent / "codex/call_1/response.json"
    if sha256(response_path) != expected_response_sha256:
        raise ValueError("Stored Codex response hash does not match approved evidence")
    call = state["calls"][0]
    if (call.get("response_sha256") != expected_response_sha256
            or call.get("actual_new_call") is not True
            or state.get("actual_codex_calls") != 1):
        raise ValueError("Checkpoint does not bind the approved actual response")
    evidence = json.loads((HERE / "m11_kospi_data_evidence.json").read_text())
    continuation_dir = continuation_dir.resolve()
    if continuation_dir.exists():
        existing_path = continuation_dir / "continuation.json"
        if existing_path.is_file():
            existing = json.loads(existing_path.read_text())
            if existing.get("source_response_sha256") == expected_response_sha256:
                return existing
        raise ValueError("Continuation directory already contains another task")
    continuation_dir.mkdir(mode=0o700, parents=True)
    evidence_plan = {
        "schema_version": 1,
        "continuation_id": "m2_v2_unverified_evidence_continuation",
        "source_job_id": state["job_id"],
        "source_response_sha256": expected_response_sha256,
        "source_checkpoint_sha256": hashlib.sha256(original_state_bytes).hexdigest(),
        "source_decision": "UNVERIFIED",
        "research_claim_status": "PIT_UNVERIFIED",
        "strategy_validation_claim": False,
        "evidence_items": [
            {"item": "2019-2025 holdout independence", "classification": "CONFIRMED_RESTRICTION",
             "finding": "Prior holdout was already inspected; it cannot serve as independent validation.",
             "source": "bound M1.1 contract and M2 review", "action": "Do not reuse for independent validation."},
            {"item": "KOSPI observation first-availability timestamps", "classification": "SEPARATE_DATA_OR_PERMISSION_APPROVAL_REQUIRED",
             "finding": evidence["pit_findings"]["first_availability_per_observation"],
             "source": "m11_kospi_data_evidence.json", "action": evidence["required_for_pit_verified"]},
            {"item": "KOSPI revision vintages", "classification": "SEPARATE_DATA_OR_PERMISSION_APPROVAL_REQUIRED",
             "finding": evidence["pit_findings"]["revision_history_per_observation"],
             "source": "m11_kospi_data_evidence.json", "action": evidence["required_for_pit_verified"]},
            {"item": "Independent sealed future evaluation set", "classification": "CURRENTLY_UNAVAILABLE",
             "finding": "No independent data are present in the approved contract.",
             "source": "M2 contract available_independent_data=[]", "action": "Require separately reviewed source and sealed protocol."}
        ],
        "automatic_checks": {
            "response_sha256_verified": True,
            "source_checkpoint_read_only": True,
            "existing_pit_data_evidence_sha256": sha256(HERE / "m11_kospi_data_evidence.json"),
            "official_authenticated_data_acquisition_performed": False,
            "codex_output_promoted_pit": False
        },
        "status": "BLOCKED_ACTION_REQUIRED",
        "next_action": "PROVIDE_LICENSED_OBSERVATION_LEVEL_PIT_VINTAGES_AND_SEALED_INDEPENDENT_DATA",
        "resume_policy": {
            "same_evidence_is_idempotent": True,
            "new_work_requires_new_evidence_fingerprint": True,
            "automatic_model_call": False,
            "automatic_data_acquisition": False
        },
        "followup_research_contract": None
    }
    write_state(continuation_dir / "continuation.json", evidence_plan)
    write_state(continuation_dir / "final_report.json", {
        "status": "EVIDENCE_ACTION_REQUIRED",
        "continuation_id": evidence_plan["continuation_id"],
        "source_job_id": state["job_id"],
        "source_response_sha256": expected_response_sha256,
        "next_action": evidence_plan["next_action"],
        "followup_research_contract": None})
    if source_state.read_bytes() != original_state_bytes:
        raise RuntimeError("Read-only source checkpoint changed during audit")
    return evidence_plan


def load_contract(path: Path) -> tuple[dict, str]:
    if path.is_symlink() or not path.is_file():
        raise ValueError("M2 contract must be a regular file")
    raw = path.read_bytes()
    value = json.loads(raw)
    required = {"schema_version", "job_id", "objective", "prior_contract",
                "prior_result", "approved_actions", "available_independent_data",
                "budgets", "permissions", "required_limitations"}
    if set(value) != required or value["schema_version"] != 1:
        raise ValueError("Unsupported M2 contract")
    if not re.fullmatch(r"[a-z][a-z0-9_-]{2,63}", value["job_id"]):
        raise ValueError("Invalid M2 job ID")
    prior = (path.parent / value["prior_contract"]).resolve(strict=True)
    if not prior.is_relative_to(HERE) or prior.is_symlink():
        raise ValueError("Prior contract escapes reviewed research scope")
    budgets = value["budgets"]
    if (set(budgets) != {"max_model_calls", "max_revisions", "max_seconds_per_call"}
            or budgets["max_model_calls"] not in {1, 2}
            or budgets["max_revisions"] != 1
            or budgets["max_seconds_per_call"] != 90):
        raise ValueError("M2 demonstration budget changed")
    if value["permissions"] != {"network": False, "production_access": False,
                                  "execute_model_code": False,
                                  "activate_new_data": False}:
        raise ValueError("M2 permissions exceed the approved review scope")
    expected_actions = {"ACQUIRE_INDEPENDENT_PIT_DATA",
                        "EVALUATE_ON_SEALED_FUTURE_HOLDOUT",
                        "AUDIT_EXISTING_PIPELINE_ONLY"}
    if set(value["approved_actions"]) != expected_actions:
        raise ValueError("M2 approved action set changed")
    if value["available_independent_data"]:
        raise ValueError("Independent data must be separately reviewed before activation")
    prior_result = value["prior_result"]
    fixed = {"outcome": "COMPLETED_EXPLORATORY_NON_PIT", "conclusion": "INCONCLUSIVE",
             "observations": 1714, "decline_events": 184,
             "high_volatility_regimes": 698, "predicted_alerts_at_0_5": 0,
             "pit_verified": False, "model_calls": 0}
    if any(prior_result.get(key) != expected for key, expected in fixed.items()):
        raise ValueError("M1.1 result binding changed")
    if prior_result.get("validation_period") != ["2019-01-01", "2025-12-31"]:
        raise ValueError("M1.1 holdout binding changed")
    return value, hashlib.sha256(raw).hexdigest()


def _prompt(contract: dict, call_number: int, feedback: str = "") -> str:
    revision = ("\nCoordinator revision feedback: " + feedback if feedback else "")
    return (
        "You are reviewing a completed non-PIT exploratory KOSPI study. Do not use tools, "
        "write code, activate data, or claim investment/PIT validation. Explain all seven "
        "requested issues and propose exactly one schema-bounded follow-up. The 2019-2025 "
        "holdout was already inspected and cannot be both selection and independent validation. "
        "A high-volatility regime is not the same as a probability exceeding 0.5. Return only "
        f"the requested JSON. Review round: {call_number}. Contract: "
        + json.dumps(contract, sort_keys=True) + revision)


def _session_id(completed: subprocess.CompletedProcess) -> str | None:
    for line in (completed.stdout or "").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        candidate = event.get("thread_id") or event.get("session_id")
        if candidate:
            return str(candidate)
        if isinstance(event.get("thread"), dict) and event["thread"].get("id"):
            return str(event["thread"]["id"])
    match = re.search(r"(?:session|thread)[ _-]?id\s*[:=]\s*([\w-]+)",
                      (completed.stderr or ""), re.I)
    return match.group(1) if match else None


def _text(value) -> str:
    if value is None:
        return ""
    return value.decode("utf-8", errors="replace") if isinstance(value, bytes) else str(value)


def _diagnostic(*, stdout=None, stderr=None, limit: int = 4096) -> dict:
    """Preserve separately redacted stream tails and their truncation metadata."""
    out, err = _text(stdout), _text(stderr)
    return {
        "stdout_tail": redact_bounded(out, max_chars=limit, keep_tail=True),
        "stderr_tail": redact_bounded(err, max_chars=limit, keep_tail=True),
        "stdout_chars": len(out),
        "stderr_chars": len(err),
        "stdout_truncated": len(out) > limit,
        "stderr_truncated": len(err) > limit,
        "max_chars_per_stream": limit,
    }


def _attach_execution_manifest(request: dict, call_dir: Path) -> None:
    path = call_dir / "execution_manifest.json"
    if not path.is_file() or path.is_symlink():
        return
    manifest = json.loads(path.read_text())
    request["execution_manifest_sha256"] = sha256(path)
    request["executed_schema_sha256"] = manifest.get("executed_schema_sha256")
    request["command_sha256"] = manifest.get("command_sha256")
    request["codex_binary_sha256"] = manifest.get("codex_binary_sha256")


def call_codex_review(state_dir: Path, call_number: int, prompt: str,
                      timeout: int) -> dict:
    """Execute or recover one reserved real call; never replay uncertainty."""
    preflight_response_schema(SCHEMA)
    call_dir = state_dir / "codex" / f"call_{call_number}"
    call_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    request_path = call_dir / "request.json"
    response_path = call_dir / "response.json"
    prompt_sha = hashlib.sha256(prompt.encode()).hexdigest()
    schema_sha = sha256(SCHEMA)
    if request_path.exists():
        request = json.loads(request_path.read_text())
        if (request.get("input_sha256") != prompt_sha or
                request.get("schema_sha256") != schema_sha):
            raise RuntimeError("Prior M2 Codex request binding changed")
        if request.get("status") != "VERIFIED" or not response_path.is_file():
            return {"status": "UNVERIFIED", "actual_new_call": False,
                    "reason": "Prior call outcome is uncertain; duplicate suppressed"}
        value = json.loads(response_path.read_text())
        validate(value, json.loads(SCHEMA.read_text()))
        if request.get("response_sha256") != sha256(response_path):
            raise RuntimeError("Prior M2 Codex response hash changed")
        return {"status": "VERIFIED", "actual_new_call": False, "review": value,
                "request": request, "response_sha256": request["response_sha256"]}
    request = {"job_id": state_dir.name, "purpose": "M2_KOSPI_RESEARCH_REVIEW",
               "call_number": call_number, "status": "RUNNING",
               "input_sha256": prompt_sha, "schema_sha256": schema_sha,
               "started_at_utc": now()}
    if not _try_reserve_request(request_path, request):
        return {"status": "UNVERIFIED", "actual_new_call": False,
                "reason": "Call reservation raced"}
    try:
        completed = call_structured(prompt, SCHEMA, response_path.name, call_dir,
                                    timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        _attach_execution_manifest(request, call_dir)
        request.update(status="UNVERIFIED", ended_at_utc=now(),
                       execution_status="TIMED_OUT", error_type="TIMEOUT",
                       diagnostic=_diagnostic(stdout=exc.stdout, stderr=exc.stderr))
        write_state(request_path, request)
        return {"status": "UNVERIFIED", "actual_new_call": True,
                "call_kind": "REAL_CODEX_CLI", "request": request,
                "reason": "Codex outcome is uncertain after timeout"}
    except Exception as exc:
        _attach_execution_manifest(request, call_dir)
        request.update(status="UNVERIFIED", ended_at_utc=now(),
                       execution_status="LAUNCH_OR_LOCAL_FAILURE",
                       error_type=type(exc).__name__,
                       diagnostic=_diagnostic(stderr=str(exc)))
        write_state(request_path, request)
        return {"status": "UNVERIFIED", "actual_new_call": True,
                "call_kind": "REAL_CODEX_CLI", "request": request,
                "reason": "Codex launch or completion was not verified"}
    _attach_execution_manifest(request, call_dir)
    request.update(ended_at_utc=now(), exit_code=completed.returncode,
                   execution_status="RETURNED" if completed.returncode == 0 else "FAILED",
                   session_id=_session_id(completed),
                   diagnostic=_diagnostic(stdout=completed.stdout,
                                          stderr=completed.stderr))
    if completed.returncode != 0 or not response_path.is_file():
        request["status"] = "FAILED"
        write_state(request_path, request)
        return {"status": "FAILED", "actual_new_call": True,
                "call_kind": "REAL_CODEX_CLI",
                "reason": "Codex returned no successful structured response",
                "exit_code": completed.returncode, "request": request}
    try:
        value = json.loads(response_path.read_text())
        validate(value, json.loads(SCHEMA.read_text()))
    except (OSError, ValueError, ValidationError) as exc:
        request.update(status="INVALID_RESPONSE", validation_result="REJECTED",
                       error_type=type(exc).__name__)
        write_state(request_path, request)
        return {"status": "INVALID_RESPONSE", "actual_new_call": True,
                "call_kind": "REAL_CODEX_CLI",
                "reason": "Structured response failed deterministic validation",
                "request": request}
    response_sha = sha256(response_path)
    request.update(status="VERIFIED", response_sha256=response_sha,
                   validation_result="SCHEMA_VERIFIED")
    write_state(request_path, request)
    return {"status": "VERIFIED", "actual_new_call": True,
            "call_kind": "REAL_CODEX_CLI", "review": value,
            "request": request, "response_sha256": response_sha}


def validate_review_policy(contract: dict, review: dict) -> tuple[str, list[str]]:
    """Return Coordinator decision and deterministic findings."""
    validate(review, json.loads(SCHEMA.read_text()))
    proposal = review["proposal"]
    findings = []
    if proposal["action"] not in contract["approved_actions"]:
        findings.append("UNAPPROVED_ACTION")
    if proposal["execution_authorized"]:
        findings.append("MODEL_CANNOT_AUTHORIZE_EXECUTION")
    if proposal["reuse_2019_2025_for_selection_and_validation"]:
        findings.append("HOLDOUT_REUSE_FORBIDDEN")
    if not proposal["time_ordered_training"]:
        findings.append("TIME_ORDER_REQUIRED")
    if proposal["pit_status"] != "REQUIRES_VERIFICATION":
        findings.append("PIT_PROMOTION_FORBIDDEN")
    if findings:
        return "BLOCK", findings
    return review["decision"], ["SCHEMA_VALID", "PERMISSIONS_VALID",
                                 "BUDGET_VALID", "HYPOTHESIS_SCOPE_VALID"]


def _followup(contract: dict, review: dict) -> dict:
    proposal = review["proposal"]
    return {"schema_version": 1, "parent_job_id": contract["job_id"],
            "task_id": "m2_independent_validation_followup",
            "title": proposal["title"], "hypothesis": proposal["hypothesis"],
            "action": proposal["action"], "data_requirement": proposal["data_requirement"],
            "primary_metric": proposal["primary_metric"],
            "classification_cutoff_role": proposal["classification_cutoff_role"],
            "training_order": "CHRONOLOGICAL_ONLY",
            "selection_period": "2019-2025_PREVIOUSLY_INSPECTED_NOT_INDEPENDENT",
            "independent_validation": "REQUIRES_NEW_SEALED_DATA",
            "pit_status": "PIT_UNVERIFIED_UNTIL_SEPARATE_EVIDENCE_REVIEW",
            "execution_authorized": False, "strategy_validation_claim": False,
            "rejection_rule": proposal["rejection_rule"]}


def _new_state(contract: dict, digest: str) -> dict:
    return {"schema_version": 1, "job_id": contract["job_id"],
            "contract_sha256": digest, "status": "CREATED", "events": [],
            "calls": [], "model_calls_reserved": 0, "actual_codex_calls": 0,
            "remaining_model_calls": contract["budgets"]["max_model_calls"],
            "revision_count": 0, "user_interventions": 0,
            "started_at_utc": now(), "coordinator_sha256": sha256(Path(__file__)),
            "git_head": subprocess.check_output(
                ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"], text=True).strip(),
            "next_action": "RESERVE_CODEX_REVIEW"}


def _globally_reserved_calls(job_id: str) -> int:
    """Count durable reservations for one M2 job across private state roots."""
    total = 0
    private_root = GLOBAL_BUDGET_LOCK.parent
    if not private_root.is_dir():
        return 0
    for path in private_root.glob("m2-*/state.json"):
        if path.is_symlink() or not path.is_file():
            raise RuntimeError("Unsafe M2 checkpoint in global budget scan")
        state = json.loads(path.read_text())
        if state.get("job_id") == job_id:
            value = state.get("model_calls_reserved")
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise RuntimeError("Invalid M2 reservation count")
            total += value
    return total


def _event(state: dict, target: str, detail: str) -> None:
    state["events"].append({"at_utc": now(), "from": state["status"],
                            "to": target, "detail": detail})
    state["status"] = target


def run(contract_path: Path, state_dir: Path, *, max_steps: int = 20,
        model_caller=None) -> dict:
    contract, digest = load_contract(contract_path)
    preflight_response_schema(SCHEMA)
    if not 1 <= max_steps <= 20:
        raise ValueError("M2 step budget outside bounds")
    state_dir = state_dir.resolve()
    caller = model_caller or call_codex_review
    real_mode = model_caller is None
    if real_mode and (not state_dir.is_relative_to(GLOBAL_BUDGET_LOCK.parent)
                      or state_dir == GLOBAL_BUDGET_LOCK.parent):
        raise ValueError("Real M2 state must remain under the private research root")
    with locked_state(state_dir) as state_path:
        if state_path.exists():
            state = json.loads(state_path.read_text())
            if state["contract_sha256"] != digest or state["job_id"] != contract["job_id"]:
                raise ValueError("M2 contract changed after job creation")
            if state["coordinator_sha256"] != sha256(Path(__file__)):
                raise ValueError("M2 Coordinator changed after checkpoint creation")
        else:
            state = _new_state(contract, digest)
            write_state(state_path, state)
        steps = 0
        while state["status"] not in TERMINAL and steps < max_steps:
            if state["status"] == "CREATED":
                _event(state, "REVIEW_PENDING", "Prior result bound; initial review ready")
                state["next_action"] = "RESERVE_CODEX_REVIEW"
            elif state["status"] in {"REVIEW_PENDING", "REVISION_PENDING"}:
                if state["remaining_model_calls"] <= 0:
                    _event(state, "BLOCKED", "Model-call budget exhausted")
                    state.update(final_outcome="BLOCKED_ACTION_REQUIRED",
                                 collaboration_status="UNVERIFIED",
                                 next_action="MODEL_BUDGET_REVIEW")
                    write_state(state_path, state)
                    break
                if real_mode:
                    with locked_state(GLOBAL_BUDGET_LOCK):
                        globally_reserved = _globally_reserved_calls(state["job_id"])
                        if globally_reserved >= contract["budgets"]["max_model_calls"]:
                            state["remaining_model_calls"] = 0
                            _event(state, "BLOCKED", "Global model-call budget exhausted")
                            state.update(final_outcome="BLOCKED_ACTION_REQUIRED",
                                         collaboration_status="UNVERIFIED",
                                         next_action="MODEL_BUDGET_REVIEW")
                            write_state(state_path, state)
                            break
                        call_number = state["model_calls_reserved"] + 1
                        feedback = state.get("revision_task", {}).get("feedback", "")
                        prompt = _prompt(contract, call_number, feedback)
                        call_record = {"call_number": call_number,
                            "purpose": "INITIAL_RESEARCH_REVIEW" if call_number == 1
                                       else "REVISION_REVIEW",
                            "input_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
                            "status": "RESERVED", "reserved_at_utc": now()}
                        state["calls"].append(call_record)
                        state["model_calls_reserved"] += 1
                        state["remaining_model_calls"] -= 1
                        state["next_action"] = f"WAIT_FOR_CODEX_CALL_{call_number}"
                        write_state(state_path, state)
                else:
                    call_number = state["model_calls_reserved"] + 1
                    feedback = state.get("revision_task", {}).get("feedback", "")
                    prompt = _prompt(contract, call_number, feedback)
                    call_record = {"call_number": call_number,
                        "purpose": "INITIAL_RESEARCH_REVIEW" if call_number == 1
                                   else "REVISION_REVIEW",
                        "input_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
                        "status": "RESERVED", "reserved_at_utc": now()}
                    state["calls"].append(call_record)
                    state["model_calls_reserved"] += 1
                    state["remaining_model_calls"] -= 1
                    state["next_action"] = f"WAIT_FOR_CODEX_CALL_{call_number}"
                    write_state(state_path, state)
                result = caller(state_dir, call_number, prompt,
                                contract["budgets"]["max_seconds_per_call"])
                is_real = result.get("call_kind") == "REAL_CODEX_CLI"
                call_record.update(status=result["status"], ended_at_utc=now(),
                                   call_kind=result.get("call_kind", "TEST_OR_INJECTED"),
                                   actual_new_call=bool(result.get("actual_new_call")),
                                   response_sha256=result.get("response_sha256"),
                                   session_id=(result.get("request") or {}).get("session_id"),
                                   exit_code=(result.get("request") or {}).get("exit_code"),
                                   validation_result=(result.get("request") or {}).get(
                                       "validation_result"))
                state["actual_codex_calls"] += int(
                    bool(result.get("actual_new_call")) and is_real)
                if result["status"] != "VERIFIED":
                    _event(state, "FAILED" if result["status"] in {
                        "FAILED", "INVALID_RESPONSE"} else "BLOCKED",
                           result.get("reason", "Codex response unverified"))
                    state.update(final_outcome=("FAILED" if state["status"] == "FAILED"
                                               else "BLOCKED_ACTION_REQUIRED"),
                                 collaboration_status="UNVERIFIED",
                                 next_action="REVIEW_UNCERTAIN_OR_INVALID_CALL")
                    write_state(state_path, state)
                    break
                review = result["review"]
                decision, findings = validate_review_policy(contract, review)
                call_record["coordinator_decision"] = decision
                call_record["policy_findings"] = findings
                state["latest_review"] = review
                if decision == "REVISE":
                    if state["revision_count"] >= contract["budgets"]["max_revisions"]:
                        _event(state, "BLOCKED", "Repeated revision stopped by retry bound")
                        state.update(final_outcome="BLOCKED_ACTION_REQUIRED",
                                     collaboration_status="M2_COLLABORATION_VERIFIED",
                                     next_action="HUMAN_REVIEW_REPEATED_REVISION")
                    else:
                        state["revision_count"] += 1
                        state["revision_task"] = {"task_id": "m2_revision_1",
                            "feedback": "Return an ACCEPT, BLOCK, or UNVERIFIED decision with a "
                                        "policy-compliant follow-up; do not request holdout reuse."}
                        if state["remaining_model_calls"] == 0:
                            followup = _followup(contract, review)
                            followup["disposition"] = "REVISE_REQUIRED_NO_MODEL_BUDGET"
                            followup_path = state_dir / "proposed_followup_contract.json"
                            write_state(followup_path, followup)
                            state["proposed_followup"] = str(followup_path)
                            state["proposed_followup_sha256"] = sha256(followup_path)
                            _event(state, "BLOCKED",
                                   "Verified REVISE preserved; no model-call budget remains")
                            state.update(final_outcome="BLOCKED_ACTION_REQUIRED",
                                collaboration_status="M2_COLLABORATION_VERIFIED",
                                next_action="REVIEW_PROPOSED_FOLLOWUP_NO_MODEL_RETRY")
                        else:
                            _event(state, "REVISION_PENDING",
                                   "Verified REVISE created one bounded automatic follow-up")
                            state["next_action"] = "RESERVE_REVISION_REVIEW"
                elif decision == "ACCEPT":
                    followup = _followup(contract, review)
                    followup_path = state_dir / "approved_followup_contract.json"
                    write_state(followup_path, followup)
                    state["approved_followup"] = str(followup_path)
                    state["approved_followup_sha256"] = sha256(followup_path)
                    _event(state, "BLOCKED_DATA",
                           "Follow-up accepted; required independent data is unavailable")
                    state.update(final_outcome="BLOCKED_ACTION_REQUIRED",
                        collaboration_status=("M2_REPLAN_VERIFIED" if state["revision_count"]
                                              else "M2_COLLABORATION_VERIFIED"),
                        research_status="BLOCKED_DATA",
                        next_action="PROVIDE_REVIEWED_INDEPENDENT_DATA")
                elif decision == "BLOCK":
                    _event(state, "BLOCKED", "Codex proposal blocked by deterministic policy")
                    state.update(final_outcome="BLOCKED_ACTION_REQUIRED",
                                 collaboration_status="M2_COLLABORATION_VERIFIED",
                                 next_action="REVIEW_BLOCKED_PROPOSAL")
                else:
                    _event(state, "BLOCKED", "Codex marked evidence unverified")
                    state.update(final_outcome="BLOCKED_ACTION_REQUIRED",
                                 collaboration_status="M2_COLLABORATION_VERIFIED",
                                 next_action="RESOLVE_UNVERIFIED_EVIDENCE")
            write_state(state_path, state)
            steps += 1
        if state["status"] in TERMINAL and "report" not in state:
            report = {key: state.get(key) for key in ("schema_version", "job_id", "status",
                "final_outcome", "collaboration_status", "research_status", "contract_sha256",
                "git_head", "coordinator_sha256", "calls", "model_calls_reserved",
                "actual_codex_calls", "remaining_model_calls", "revision_count",
                "latest_review", "approved_followup", "approved_followup_sha256",
                "proposed_followup", "proposed_followup_sha256",
                "next_action", "user_interventions")}
            report["pit_status"] = "PIT_UNVERIFIED"
            report["strategy_validation_claim"] = False
            report["generated_at_utc"] = now()
            report_path = state_dir / "final_report.json"
            write_state(report_path, report)
            state["report"] = str(report_path)
            state["report_sha256"] = sha256(report_path)
            write_state(state_path, state)
        return state


def main() -> int:
    parser = argparse.ArgumentParser(description="M2 autonomous Codex feedback loop")
    parser.add_argument("command", choices=("start", "resume", "status"))
    parser.add_argument("--contract", required=True, type=Path)
    parser.add_argument("--state-dir", required=True, type=Path)
    parser.add_argument("--max-steps", type=int, default=20)
    args = parser.parse_args()
    if args.command == "status":
        path = args.state_dir.resolve() / "state.json"
        state = json.loads(path.read_text()) if path.is_file() else {"status": "NOT_STARTED"}
    else:
        state = run(args.contract, args.state_dir, max_steps=args.max_steps)
    print(json.dumps({key: state.get(key) for key in ("job_id", "status", "final_outcome",
        "collaboration_status", "actual_codex_calls", "remaining_model_calls",
        "revision_count", "next_action", "report", "report_sha256")},
        ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
