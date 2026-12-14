"""Offline Development Bridge handoff validation. No execution or authorization."""
import json
import re

ISSUE = re.compile(r"https://github\.com/kegor2-design/market-morning-reports/issues/[1-9][0-9]*\Z")
BRANCH = re.compile(r"research/[A-Za-z0-9][A-Za-z0-9._/-]*\Z")
SHA = re.compile(r"[0-9a-f]{40}\Z")
SOURCE = re.compile(r"market-history/research/universal_agent/(?:tests/)?[A-Za-z_][A-Za-z_0-9]*\.py\Z")

def validate(request):
    if not isinstance(request, dict) or set(request) != {"version", "issue", "branch", "base_sha", "allowed_files", "test_argv", "max_seconds", "max_calls"}:
        raise ValueError("Invalid request fields")
    issue = request["issue"]
    if not isinstance(issue, dict) or set(issue) != {"url", "state", "title", "body"} or not all(isinstance(v, str) for v in issue.values()):
        raise ValueError("Invalid issue snapshot")
    if not ISSUE.fullmatch(issue["url"]) or issue["state"] != "OPEN":
        raise ValueError("Invalid issue reference")
    if type(request["version"]) is not int or request["version"] != 1:
        raise ValueError("Unsupported version")
    if not isinstance(request["branch"], str) or not BRANCH.fullmatch(request["branch"]):
        raise ValueError("Invalid branch")
    if (".." in request["branch"] or request["branch"].endswith(".")
            or any(not part or part.startswith(".") or part.endswith(".lock")
                   for part in request["branch"].split("/"))):
        raise ValueError("Invalid Git ref")
    if not isinstance(request["base_sha"], str) or not SHA.fullmatch(request["base_sha"]):
        raise ValueError("Invalid base SHA")
    paths = request["allowed_files"]
    if not isinstance(paths, list) or not paths or not all(isinstance(p, str) and SOURCE.fullmatch(p) for p in paths) or len(paths) != len(set(paths)):
        raise ValueError("Invalid file scope")
    argv = request["test_argv"]
    if not isinstance(argv, list) or not argv or not all(isinstance(a, str) and a and "\x00" not in a for a in argv):
        raise ValueError("Invalid test arguments")
    if type(request["max_seconds"]) is not int or not 1 <= request["max_seconds"] <= 1800:
        raise ValueError("Invalid time budget")
    if type(request["max_calls"]) is not int or not 1 <= request["max_calls"] <= 6:
        raise ValueError("Invalid call budget")
    return {
        "status": "VALIDATED_NOT_AUTHORIZED",
        "issue_snapshot": dict(issue),
        "max_seconds": request["max_seconds"], "max_calls": request["max_calls"],
        "approval_binding": {"issue_url": issue["url"], "branch": request["branch"], "base": request["base_sha"], "allowed_files": sorted(paths)},
        "requested_test_argv_untrusted": list(argv),
        "next_gate": "Operator independently approves issue, exact files, test argv, and trusted runtime. No execution."
    }
