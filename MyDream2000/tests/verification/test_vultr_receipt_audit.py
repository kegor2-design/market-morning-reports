"""Tampering and incomplete-evidence cases for the standalone receipt audit."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import vultr_receipt_audit as audit

COMMIT = "a" * 40


class ReceiptAuditTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        suites = {}
        for label, count in dict(audit.SUITES, verification=18).items():
            log = ("".join(f"test_{i} (module.Class) ... ok\n" for i in range(count)) +
                   f"\n----------------------------------------------------------------------\nRan {count} tests in 0.001s\n\nOK\n").encode()
            (self.root / (label + ".log")).write_bytes(log)
            suites[label] = dict(count=count, log_sha256=hashlib.sha256(log).hexdigest())
        (self.root / "pilot.log").write_bytes(audit.PILOT)
        self.receipt = dict(commit=COMMIT, python="3.12.3", suites=suites,
                            role_simulation=True, model_calls=0,
                            pilot="SYNTHETIC_PILOT_PASS REPLAY_DENIED",
                            pilot_sha256=hashlib.sha256(audit.PILOT).hexdigest())
        self.save()

    def save(self):
        (self.root / "receipt.json").write_text(json.dumps(self.receipt))

    def test_complete_evidence(self):
        self.assertEqual(audit.audit(self.root, COMMIT)["tests"], 121)
        self.assertFalse(audit.audit(self.root, COMMIT)["signed"])

    def test_next_verification_revision(self):
        path = self.root / "verification.log"
        content = path.read_text().replace("Ran 18 tests", "Ran 23 tests")
        content = "".join(f"test_new_{i} (module.Class) ... ok\n" for i in range(5)) + content
        path.write_text(content)
        self.receipt["suites"]["verification"] = {
            "count": 23, "log_sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        self.save()
        self.assertEqual(audit.audit(self.root, COMMIT)["tests"], 126)

    def test_changed_pin_and_incomplete_receipt(self):
        with self.assertRaisesRegex(ValueError, "identity"):
            audit.audit(self.root, "b" * 40)
        self.receipt["pilot"] = "PENDING"
        self.save()
        with self.assertRaisesRegex(ValueError, "status"):
            audit.audit(self.root, COMMIT)

    def test_tampered_log_and_rewritten_hash(self):
        path = self.root / "verification.log"
        path.write_bytes(path.read_bytes().replace(b"test_0 (", b"test_1 ("))
        with self.assertRaisesRegex(ValueError, "hash"):
            audit.audit(self.root, COMMIT)
        self.receipt["suites"]["verification"]["log_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        self.save()
        with self.assertRaisesRegex(ValueError, "result"):
            audit.audit(self.root, COMMIT)

    def test_symlink_and_duplicate_receipt(self):
        path = self.root / "pilot.log"
        path.rename(self.root / "saved.log")
        path.symlink_to(self.root / "saved.log")
        with self.assertRaises(OSError):
            audit.audit(self.root, COMMIT)
        path.unlink()
        path.write_bytes(audit.PILOT)
        (self.root / "receipt.json").write_text('{"commit":"a","commit":"b"}')
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            audit.audit(self.root, COMMIT)


if __name__ == "__main__":
    unittest.main()
