import base64
import copy
import importlib.util
from pathlib import Path
import unittest
from datetime import datetime, timedelta, timezone

ROOT = Path(__file__).resolve().parents[4]
spec = importlib.util.spec_from_file_location("continuation", ROOT / "market-history/research/development_bridge/research_continuation.py")
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)


class ContinuationTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 15, 15, 10, tzinfo=timezone.utc)
        self.scope = {"universe": "ALL", "start": "2026-12-12", "end": "2026-12-15"}
        self.request = {"job_id": "test_job", "job_type": "PRICE_DATA_COVERAGE", "parameters": self.scope,
                        "requested_at": (self.now - timedelta(days=1)).isoformat(),
                        "expires_at": (self.now + timedelta(minutes=5)).isoformat(),
                        "parent_goal": c.PARENT, "approval": {"approved_request_sha256": ""}, "request_sha256": ""}
        h = c.request_digest(self.request)
        self.request["request_sha256"] = h
        self.request["approval"]["approved_request_sha256"] = h

    def decision(self, requests, results, **kw):
        return c.decide(requests, results, now=self.now, desired_scope=self.scope,
                        fetched_at=kw.get("fetched_at", self.now))["action"]

    def test_missing_or_stale_listing_never_creates(self):
        self.assertEqual(self.decision(None, {}), "REFETCH")
        self.assertEqual(self.decision([], {}, fetched_at=self.now-timedelta(minutes=6)), "REFETCH")

    def test_pending_job_waits(self):
        self.assertEqual(self.decision([self.request], {}), "WAIT")

    def test_expired_job_requires_reconciliation(self):
        self.request["expires_at"] = (self.now-timedelta(seconds=1)).isoformat()
        self.assertEqual(self.decision([self.request], {}), "RECONCILE")

    def test_existing_result_must_be_verified(self):
        self.assertEqual(self.decision([self.request], {"test_job": {}}), "VERIFY_RESULT")

    def test_duplicate_and_orphan_block(self):
        self.assertEqual(self.decision([self.request]*2, {}), "BLOCK")
        self.assertEqual(self.decision([], {"unknown": {}}), "BLOCK")

    def test_new_scope_and_korea_daily_cap(self):
        self.assertEqual(self.decision([], {}), "PREPARE_REQUEST")
        self.request["parameters"] = {"universe": "ALL", "start": "2026-12-01", "end": "2026-12-05"}
        self.request["requested_at"] = "2026-12-15T15:01:00+00:00"
        self.assertEqual(self.decision([self.request], {"test_job": {}}), "WAIT")

    def test_recovery_is_bounded(self):
        self.assertEqual(c.recovery("READ_TIMEOUT", 0)["action"], "RETRY_READ")
        self.assertEqual(c.recovery("READ_TIMEOUT", 2)["action"], "BLOCK")
        self.assertEqual(c.recovery("PARENT_CHANGED", 0)["action"], "REFETCH_AND_REVALIDATE")
        self.assertEqual(c.recovery("WRITE_OUTCOME_UNKNOWN", 0)["action"], "READ_BACK_SAME_JOB")
        for error in ("HTTP_401", "HTTP_403", "SIGNATURE_INVALID", "APPROVAL_MISSING"):
            self.assertEqual(c.recovery(error, 0)["action"], "BLOCK")

    def test_signed_result_and_tamper(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        from cryptography.exceptions import InvalidSignature
        key = Ed25519PrivateKey.generate()
        public = key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
        payload = {"status": "COMPLETED"}
        result = dict(job_id="test_job", job_type="PRICE_DATA_COVERAGE", parent_goal=c.PARENT,
                      request_commit_sha="a"*40, request_sha256=self.request["request_sha256"],
                      result=payload, result_sha256=c.digest(payload), runtime_task_status="COMPLETED",
                      model_calls=0, network_calls=0, **{f: False for f in c.FLAGS})
        result["signature"] = {"algorithm": "Ed25519", "value_base64": base64.b64encode(key.sign(c.canonical(result))).decode()}
        self.assertEqual(c.verify_result(self.request, result, public, "a"*40), payload)
        with self.assertRaises(ValueError):
            c.verify_result(self.request, result, public, "b"*40)
        bad = copy.deepcopy(result); bad["model_calls"] = 1
        with self.assertRaises(InvalidSignature):
            c.verify_result(self.request, bad, public, "a"*40)
        bad.pop("signature")
        bad["signature"] = {"algorithm": "Ed25519", "value_base64": base64.b64encode(key.sign(c.canonical(bad))).decode()}
        with self.assertRaises(ValueError):
            c.verify_result(self.request, bad, public, "a"*40)


if __name__ == "__main__":
    unittest.main()
