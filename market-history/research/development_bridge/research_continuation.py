"""Fail-closed continuation decisions for the existing read-only Research Bridge.

This module never submits requests, executes commands or installs server grants.
The caller must authenticate GitHub repository/actor/commit ancestry and supply
fresh request/result listings before acting on a decision. Missing listings are
not an empty queue. cryptography is required only when verifying signed results.
"""
import base64
import hashlib
import json
from datetime import datetime, timedelta, timezone

REPO = {"id": 1494708193, "full_name": "kegor2-design/mydream2000-research-bridge", "visibility": "private"}
PARENT = {"goal_id": "research_2fd6ef45cdc7", "plan_sha256": "ae33c22996fc2e6f6503d06cfd6cf84a71409f51e763de1271a2f51f7cec55b8", "contract_sha256": "bb7894153d299f4728ab416cfc176a2ca96755ace13aa233ba5b147941595f4c"}
FLAGS = ("production_order_access", "database_write", "arbitrary_command_execution", "external_provider_auto_call")


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def timestamp(value):
    result = datetime.fromisoformat(value)
    if result.tzinfo is None:
        raise ValueError("Timezone required")
    return result


def request_digest(request):
    body = json.loads(json.dumps(request))
    body.pop("request_sha256")
    body["approval"].pop("approved_request_sha256")
    return digest(body)


def verify_result(request, result, public_key_pem, request_commit):
    """Verify integrity against caller-pinned repository key and request commit."""
    from cryptography.hazmat.primitives.serialization import load_pem_public_key
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    key = load_pem_public_key(public_key_pem)
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("Expected Ed25519 key")
    unsigned = dict(result)
    signature = unsigned.pop("signature")
    if signature["algorithm"] != "Ed25519":
        raise ValueError("Unsupported signature")
    key.verify(base64.b64decode(signature["value_base64"], validate=True), canonical(unsigned))
    if not (request_digest(request) == request["request_sha256"] == request["approval"]["approved_request_sha256"] == result["request_sha256"]):
        raise ValueError("Request digest mismatch")
    if (result["request_commit_sha"] != request_commit or result["job_id"] != request["job_id"]
            or result["job_type"] != request["job_type"] or result["parent_goal"] != PARENT
            or request["parent_goal"] != PARENT or digest(result["result"]) != result["result_sha256"]):
        raise ValueError("Result identity mismatch")
    if (type(result["model_calls"]) is not int or result["model_calls"] != 0
            or type(result["network_calls"]) is not int or result["network_calls"] != 0
            or any(result.get(flag) is not False for flag in FLAGS)):
        raise ValueError("Result exceeds read-only boundary")
    if result["runtime_task_status"] != "COMPLETED" or result["result"]["status"] != "COMPLETED":
        raise ValueError("Result is not completed")
    return result["result"]


def decide(requests, results, *, now, desired_scope, fetched_at):
    """Choose a bounded action; never infer success from heartbeat or old results.

    Results here are untrusted envelopes. VERIFY_RESULT must precede acceptance.
    An expired missing result is uncertain, so it is NOT automatically resubmitted:
    the original worker may have executed before result publication failed.
    """
    if now.tzinfo is None or fetched_at.tzinfo is None:
        raise ValueError("Timezone required")
    age = (now - fetched_at).total_seconds()
    if requests is None or results is None or not 0 <= age <= 300:
        return {"action": "REFETCH", "reason": "MISSING_OR_STALE_LISTINGS"}
    ids = [r["job_id"] for r in requests]
    if len(ids) != len(set(ids)):
        return {"action": "BLOCK", "reason": "DUPLICATE_JOB_ID"}
    if set(results) - set(ids):
        return {"action": "BLOCK", "reason": "ORPHAN_RESULT"}
    for request in requests:
        if request["job_id"] not in results:
            action = "WAIT" if timestamp(request["expires_at"]) > now else "RECONCILE"
            return {"action": action, "job_id": request["job_id"], "reason": "RESULT_NOT_PUBLISHED"}
    for request in requests:
        if request["job_type"] == "PRICE_DATA_COVERAGE" and request["parameters"] == desired_scope:
            return {"action": "VERIFY_RESULT", "job_id": request["job_id"]}
    if any(timestamp(r["requested_at"]).astimezone(timezone(timedelta(hours=9))).date()
           == now.astimezone(timezone(timedelta(hours=9))).date() for r in requests):
        return {"action": "WAIT", "reason": "DAILY_REQUEST_LIMIT"}
    return {"action": "PREPARE_REQUEST", "reason": "NEW_SCOPE"}


def recovery(error, attempt):
    """Retry only reads and known lease conflicts, at most twice; no blind writes."""
    if type(attempt) is not int or attempt < 0:
        raise ValueError("Invalid attempt")
    if error in {"READ_TIMEOUT", "READ_502", "READ_503", "READ_504"} and attempt < 2:
        return {"action": "RETRY_READ", "delay_seconds": 15 * (attempt + 1)}
    if error == "PARENT_CHANGED" and attempt < 2:
        return {"action": "REFETCH_AND_REVALIDATE"}
    if error == "WRITE_OUTCOME_UNKNOWN":
        return {"action": "READ_BACK_SAME_JOB"}
    return {"action": "BLOCK", "reason": error}
