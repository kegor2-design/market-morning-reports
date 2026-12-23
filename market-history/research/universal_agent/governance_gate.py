"""Fail-closed, stdlib-only, non-secret canonical policy verification.

This function does not grant work permission or trust evidence provenance.
It protects the CLI task dispatch boundary only when that CLI calls it.
The five canonical files must be provisioned by the approved operator.
"""
from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path

CANONICAL_REPOSITORY = "kegor2-design/my-dream2000-project"
CANONICAL_BASELINE_COMMIT = "7d79567be82d69239b2992c29e46fdd991ac6e89"
POLICY_ROOT_VARIABLE = "MYDREAM2000_POLICY_ROOT"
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


def require_policy_from_environment() -> dict:
    """Never fetch from network or infer secrets: require a preprovisioned policy."""
    value = os.environ.get(POLICY_ROOT_VARIABLE, "")
    if not value:
        raise ValueError("POLICY_ROOT_NOT_CONFIGURED")
    return verify_policy(Path(value))
