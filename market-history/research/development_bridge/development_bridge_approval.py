"""Offline approval binding for Development Bridge; never executes or grants server access."""
import hmac

def bind_approval(validated, approval):
    """Require an independent exact-scope approval; return non-executable handoff metadata."""
    if not isinstance(validated, dict) or validated.get("status") != "VALIDATED_NOT_AUTHORIZED":
        raise ValueError("Request was not validated")
    fields = {"issue_url", "branch", "base", "allowed_files", "test_argv", "max_seconds", "max_calls", "trusted_runtime", "approved"}
    if not isinstance(approval, dict) or set(approval) != fields:
        raise ValueError("Invalid approval fields")
    if approval["approved"] is not True or approval["trusted_runtime"] is not True:
        raise ValueError("Explicit approval and trusted runtime required")
    binding = validated["approval_binding"]
    for key in ("issue_url", "branch", "base"):
        value = approval[key]
        if not isinstance(value, str) or not hmac.compare_digest(value, binding[key]):
            raise ValueError("Approval binding mismatch: " + key)
    if approval["allowed_files"] != binding["allowed_files"]:
        raise ValueError("Approved files differ from validated scope")
    if approval["test_argv"] != validated["requested_test_argv_untrusted"]:
        raise ValueError("Approved test arguments differ")
    for key, ceiling in (("max_seconds", 1800), ("max_calls", 6)):
        if (type(validated.get(key)) is not int or type(approval[key]) is not int
                or not 1 <= approval[key] == validated[key] <= ceiling):
            raise ValueError("Invalid approved budget")
    # Offline comparison cannot establish operator identity; this is never an execution grant.
    return {"status": "APPROVED_OFFLINE_ONLY", "approval_binding": binding,
            "next_gate": "Trusted server-side dispatcher must independently authenticate approval and enforce budgets; no execution."}
