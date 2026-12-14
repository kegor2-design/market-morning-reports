"""Offline unit tests only. These do not authorize or execute development tasks."""
import unittest
from development_bridge_approval import bind_approval

BINDING = {"issue_url": "https://github.com/kegor2-design/market-morning-reports/issues/17",
           "branch": "research/example", "base": "a" * 40,
           "allowed_files": ["market-history/research/universal_agent/engine.py"]}
VALIDATED = {"status": "VALIDATED_NOT_AUTHORIZED",
             "approval_binding": BINDING,
             "max_seconds": 900, "max_calls": 3,
             "requested_test_argv_untrusted": ["python3", "-B", "-m", "unittest"]}
APPROVAL = dict(BINDING, test_argv=VALIDATED["requested_test_argv_untrusted"],
                max_seconds=900, max_calls=3, trusted_runtime=True, approved=True)

class ApprovalOfflineTests(unittest.TestCase):
    def test_exact_scope_remains_offline(self):
        self.assertEqual(bind_approval(VALIDATED, APPROVAL)["status"], "APPROVED_OFFLINE_ONLY")

    def test_rejects_unvalidated_request(self):
        with self.assertRaises(ValueError):
            bind_approval(dict(VALIDATED, status="FAILED"), APPROVAL)

    def test_rejects_missing_approval(self):
        with self.assertRaises(ValueError):
            bind_approval(VALIDATED, dict(APPROVAL, approved=False))

    def test_rejects_missing_runtime(self):
        with self.assertRaises(ValueError):
            bind_approval(VALIDATED, dict(APPROVAL, trusted_runtime=False))

    def test_rejects_changed_base(self):
        with self.assertRaises(ValueError):
            bind_approval(VALIDATED, dict(APPROVAL, base="b" * 40))

    def test_rejects_widened_file_scope(self):
        with self.assertRaises(ValueError):
            bind_approval(VALIDATED, dict(APPROVAL, allowed_files=BINDING["allowed_files"] + ["other.py"]))

    def test_rejects_changed_argv(self):
        with self.assertRaises(ValueError):
            bind_approval(VALIDATED, dict(APPROVAL, test_argv=["sh", "-c", "echo unsafe"]))

    def test_rejects_extra_fields(self):
        with self.assertRaises(ValueError):
            bind_approval(VALIDATED, dict(APPROVAL, extra=True))

    def test_rejects_noninteger_budget(self):
        with self.assertRaises(ValueError):
            bind_approval(VALIDATED, dict(APPROVAL, max_calls=True))

    def test_exact_requested_limits_required(self):
        for key, value in (("max_seconds", 901), ("max_calls", 4), ("max_calls", 2)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                bind_approval(VALIDATED, dict(APPROVAL, **{key: value}))
        with self.assertRaises(ValueError):
            bind_approval(dict(VALIDATED, max_calls=None), APPROVAL)

    def test_rejects_budget_above_hard_limits(self):
        for key, value in (("max_seconds", 1801), ("max_calls", 7)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                bind_approval(VALIDATED, dict(APPROVAL, **{key: value}))

if __name__ == "__main__":
    unittest.main()
