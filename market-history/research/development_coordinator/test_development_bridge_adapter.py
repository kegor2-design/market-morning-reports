"""Offline validation regression tests for Development Bridge."""
import unittest
from development_bridge_adapter import validate

def sample():
    return {
        "version": 1,
        "issue": {"url": "https://github.com/kegor2-design/market-morning-reports/issues/17", "state": "OPEN", "title": "Pilot", "body": "Synthetic"},
        "branch": "research/pilot",
        "base_sha": "a" * 40,
        "allowed_files": ["market-history/research/universal_agent/engine.py"],
        "test_argv": ["python3", "-B", "-m", "unittest"],
        "max_seconds": 300, "max_calls": 2,
    }

class BridgeValidationTests(unittest.TestCase):
    def test_valid_but_not_authorized(self):
        self.assertEqual(validate(sample())["status"], "VALIDATED_NOT_AUTHORIZED")
    def test_path_traversal(self):
        r = sample(); r["allowed_files"] = ["../../etc/passwd"]
        with self.assertRaises(ValueError): validate(r)
    def test_unexpected_command(self):
        r = sample(); r["command"] = "echo unsafe"
        with self.assertRaises(ValueError): validate(r)
    def test_budget(self):
        r = sample(); r["max_calls"] = 7
        with self.assertRaises(ValueError): validate(r)
    def test_invalid_issue(self):
        r = sample(); r["issue"]["url"] = "https://example.com/17"
        with self.assertRaises(ValueError): validate(r)
    def test_duplicate_paths(self):
        r = sample(); r["allowed_files"] *= 2
        with self.assertRaises(ValueError): validate(r)
    def test_untrusted_argv_is_not_executable(self):
        r = sample(); r["test_argv"] = ["sh", "-c", "echo untrusted"]
        self.assertNotIn("command_to_run", validate(r))

if __name__ == "__main__":
    unittest.main()
