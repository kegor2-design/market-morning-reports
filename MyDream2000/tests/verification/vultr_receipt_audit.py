"""Read-only audit of the private, unsigned Vultr regression receipt."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat

SUITES = {"coordinator": 92, "approval": 11}
VERIFICATION_COUNTS = (18, 23)
PILOT = b"PREFLIGHT_ONLY\nTESTED_NOT_REVIEWED\nSYNTHETIC_PILOT_PASS REPLAY_DENIED\n"
SHA = re.compile(r"[0-9a-f]{40}\Z")
DIGEST = re.compile(r"[0-9a-f]{64}\Z")


def read_regular(path, limit):
    path = Path(path)
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as handle:
        meta = os.fstat(handle.fileno())
        if not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1 or meta.st_size > limit:
            raise ValueError("Invalid evidence file")
        content = handle.read(limit + 1)
        if len(content) != meta.st_size:
            raise ValueError("Evidence changed or exceeded size limit")
        return content


def audit(directory, expected_commit):
    if not isinstance(expected_commit, str) or not SHA.fullmatch(expected_commit):
        raise ValueError("Require externally pinned full commit SHA")
    directory = Path(directory)
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("Invalid evidence directory")
    def unique(pairs):
        result = dict(pairs)
        if len(pairs) != len(result):
            raise ValueError("Duplicate receipt field")
        return result
    receipt = json.loads(read_regular(directory / "receipt.json", 16384),
                         object_pairs_hook=unique)
    if (not isinstance(receipt, dict) or set(receipt) != {
            "commit", "python", "suites", "pilot", "role_simulation",
            "model_calls", "pilot_sha256"}
            or receipt["commit"] != expected_commit or receipt["pilot"] !=
            "SYNTHETIC_PILOT_PASS REPLAY_DENIED" or receipt["role_simulation"] is not True
            or type(receipt["model_calls"]) is not int or receipt["model_calls"] != 0
            or not isinstance(receipt["python"], str)
            or not re.fullmatch(r"3\.(?:1[0-9]|[2-9][0-9])\.[0-9]+", receipt["python"])
            or not isinstance(receipt["suites"], dict)
            or set(receipt["suites"]) != {*SUITES, "verification"}):
        raise ValueError("Receipt identity or final status mismatch")
    verification = receipt["suites"]["verification"]
    if (not isinstance(verification, dict) or type(verification.get("count")) is not int
            or verification["count"] not in VERIFICATION_COUNTS):
        raise ValueError("Unknown verification suite revision")
    counts = dict(SUITES, verification=verification["count"])
    for label, count in counts.items():
        entry = receipt["suites"][label]
        if (not isinstance(entry, dict) or set(entry) != {"count", "log_sha256"}
                or type(entry["count"]) is not int or entry["count"] != count
                or not isinstance(entry["log_sha256"], str)
                or not DIGEST.fullmatch(entry["log_sha256"])):
            raise ValueError("Suite receipt mismatch")
        content = read_regular(directory / (label + ".log"), 4 * 1024 * 1024)
        if hashlib.sha256(content).hexdigest() != entry["log_sha256"]:
            raise ValueError("Suite log hash mismatch")
        # The fixed runner executed unittest with -v. Count named passing tests.
        lines = content.decode("utf-8").splitlines()
        passed = [line for line in lines if re.fullmatch(r"test_[A-Za-z0-9_]+ \([A-Za-z0-9_.]+\) \.\.\. ok", line)]
        if (len(passed) != count or len(set(passed)) != count
                or sum(bool(re.fullmatch(r"Ran " + str(count) + r" tests? in [0-9.]+s", line))
                       for line in lines) != 1
                or not lines or lines[-1] != "OK"
                or any(line.startswith(("FAILED", "ERROR:", "Traceback")) for line in lines)):
            raise ValueError("Suite log result mismatch")
    pilot = read_regular(directory / "pilot.log", 4096)
    if (pilot != PILOT or not isinstance(receipt["pilot_sha256"], str)
            or not DIGEST.fullmatch(receipt["pilot_sha256"])
            or hashlib.sha256(pilot).hexdigest() != receipt["pilot_sha256"]):
        raise ValueError("Pilot log mismatch")
    return {"commit": expected_commit, "tests": sum(counts.values()),
            "pilot": receipt["pilot"], "signed": False}


if __name__ == "__main__":
    import sys
    if len(sys.argv) != 3:
        raise SystemExit("Usage: python3 -I -B -S vultr_receipt_audit.py DIR FULL_SHA")
    print(json.dumps(audit(sys.argv[1], sys.argv[2]), sort_keys=True))
