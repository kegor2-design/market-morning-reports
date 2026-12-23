"""Fail-closed, stdlib-only, non-secret canonical policy verification.

This function does not grant work permission or trust evidence provenance.
It protects the CLI task dispatch boundary only when that CLI calls it.
The five canonical files must be provisioned by the approved operator.
"""
from __future__ import annotations

import hashlib
import json
import os
import stat
from pathlib import Path

CANONICAL_REPOSITORY = "kegor2-design/my-dream2000-project"
CANONICAL_BASELINE_COMMIT = "7d79567be82d69239b2992c29e46fdd991ac6e89"
POLICY_ROOT_VARIABLE = "MYDREAM2000_POLICY_ROOT"
EVIDENCE_ROOT_VARIABLE = "MYDREAM2000_EVIDENCE_ROOT"
EVIDENCE_BLOBS = {
    "inventory-evidence/HOST_AUTH_SSH_LEDGER_20261223.md": "181c9ace268f50306ba9d76be9750c59d84da867",
    "strategy-research/strategy_queue.json": "83360834013412019061842a38b61f541e89bf06",
}
PINNED_BLOBS = {
    "AGENTS.md": "ce4d93d458e74f335009b1258e8faf73bcee865a",
    "docs/agent-governance/ENVIRONMENT.md": "511d730b69dba2f025c1940ab5acfa5785c46684",
    "docs/agent-governance/INCIDENTS.md": "23fece694f86e3815e29f1cf990d8939cf252d13",
    "docs/agent-governance/RESEARCH.md": "879ff28f28e35c6f935e72370b49fef52690bce2",
    "docs/agent-governance/EXECUTION.md": "35034c3147c5c9bb5766cbc3b5d65bcd6062b6fc",
}
MAX_BYTES = 131072


def _git_blob_sha(payload: bytes) -> str:
    return hashlib.sha1(b"blob " + str(len(payload)).encode("ascii") + b"\0" + payload).hexdigest()


def _read_regular(root: Path, relative: str) -> bytes:
    # Refuse symlinked root or path segments; never follow a symlink into secrets.
    current = root / relative
    if root.is_symlink() or any(segment.is_symlink() for segment in (current, *current.parents) if segment != Path("/")):
        raise ValueError("POLICY_SYMLINK")
    try:
        fd = os.open(current, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    except OSError as exc:
        raise ValueError("POLICY_FILE_UNAVAILABLE") from exc
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("POLICY_FILE_NOT_REGULAR")
        if info.st_size > MAX_BYTES:
            raise ValueError("POLICY_FILE_TOO_LARGE")
        with os.fdopen(fd, "rb") as stream:
            fd = -1
            data = stream.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValueError("POLICY_FILE_TOO_LARGE")
        return data
    finally:
        if fd >= 0:
            os.close(fd)


def verify_policy(root: Path, *, expected: dict[str, str] | None = None) -> dict:
    """Return attestation only if every required canonical file matches a pin."""
    if not isinstance(root, Path) or not root.is_absolute():
        raise ValueError("POLICY_ROOT_NOT_ABSOLUTE")
    expected = PINNED_BLOBS if expected is None else expected
    if not expected or not all(isinstance(k, str) and k in PINNED_BLOBS for k in expected):
        raise ValueError("POLICY_MANIFEST_INVALID")
    if set(expected) != set(PINNED_BLOBS):
        raise ValueError("POLICY_MANIFEST_INCOMPLETE")
    for rel, pinned in expected.items():
        if not isinstance(pinned, str) or len(pinned) != 40 or any(c not in "0123456789abcdef" for c in pinned):
            raise ValueError("POLICY_PIN_INVALID")
        if _git_blob_sha(_read_regular(root, rel)) != pinned:
            raise ValueError("POLICY_HASH_MISMATCH")
    return {"status": "POLICY_VERIFIED", "canonical_repository": CANONICAL_REPOSITORY,
            "policy_baseline_commit": CANONICAL_BASELINE_COMMIT,
            "documents_checked": len(expected),
            "work_authorized": False}


def verify_prior_evidence(root: Path, *, expected: dict[str, str] | None = None) -> dict:
    """Verify the pinned *content*, not runtime freshness or approval authority.

    The evidence checkout must be separately provisioned from its approved
    private source. A self-supplied JSON receipt does not grant permission.
    """
    if not isinstance(root, Path) or not root.is_absolute():
        raise ValueError("EVIDENCE_ROOT_NOT_ABSOLUTE")
    pins = EVIDENCE_BLOBS if expected is None else expected
    if set(pins) != set(EVIDENCE_BLOBS):
        raise ValueError("EVIDENCE_MANIFEST_INCOMPLETE")
    blobs = {}
    for rel, pinned in pins.items():
        if not isinstance(pinned, str) or len(pinned) != 40 or any(c not in "0123456789abcdef" for c in pinned):
            raise ValueError("EVIDENCE_PIN_INVALID")
        content = _read_regular(root, rel)
        if _git_blob_sha(content) != pinned:
            raise ValueError("EVIDENCE_HASH_MISMATCH")
        blobs[rel] = content
    try:
        queue = json.loads(blobs["strategy-research/strategy_queue.json"])
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError("EVIDENCE_QUEUE_INVALID") from exc
    if not isinstance(queue, dict) or queue.get("classification") != "NON_EXECUTABLE_RESEARCH_PLANNING_ONLY":
        raise ValueError("EVIDENCE_QUEUE_UNTRUSTED")
    if not isinstance(queue.get("tasks"), list):
        raise ValueError("EVIDENCE_TASK_LIST_INVALID")
    ledger = blobs["inventory-evidence/HOST_AUTH_SSH_LEDGER_20261223.md"]
    if not all(tag in ledger for tag in (b"HOST-AUTH-01", b"HOST-AUTH-02", b"HOST-AUTH-03", b"HOST-SOURCE-03")):
        raise ValueError("EVIDENCE_LEDGER_INCOMPLETE")
    return {
        "evidence_loaded": True,
        "prior_host_auth_record_present": True,
        "prior_evidence_source": "kegor2-design/mydream2000-research-bridge:research/inventory-evidence",
        "records_checked": len(pins),
        "queue_gate": {"phase5a": queue.get("phase5a"), "phase5b": queue.get("phase5b")},
        "work_authorized": False,
    }


def require_policy_from_environment() -> dict:
    """Never fetch from network or infer secrets: require a preprovisioned policy."""
    value = os.environ.get(POLICY_ROOT_VARIABLE, "")
    if not value:
        raise ValueError("POLICY_ROOT_NOT_CONFIGURED")
    policy = verify_policy(Path(value))
    evidence_root = os.environ.get(EVIDENCE_ROOT_VARIABLE, "")
    if not evidence_root:
        raise ValueError("EVIDENCE_ROOT_NOT_CONFIGURED")
    evidence = verify_prior_evidence(Path(evidence_root))
    return {"policy": policy, "prior_evidence": evidence, "work_authorized": False}
