"""Offline reference gate for derived historical context; no DB or execution access.

Caller must supply the actual selected versions of ALL contributing observations,
including rolling-window inputs. A date label or a guessed publication time is
not evidence. This is not an integrated mart builder or a PIT certification.
"""
from datetime import datetime, timezone
import unittest


def feature_available_at(inputs):
    """Return latest proven input availability, or None if provenance is missing."""
    times = []
    for item in inputs:
        stamp = item.get("available_at")
        if item.get("vintage_verified") is not True:
            return None
        if not isinstance(stamp, datetime) or stamp.utcoffset() is None:
            return None
        times.append(stamp.astimezone(timezone.utc))
    return max(times) if times else None


def eligible_for_decision(inputs, decision_at):
    if not isinstance(decision_at, datetime) or decision_at.utcoffset() is None:
        raise ValueError("Decision timestamp must be timezone-aware")
    available = feature_available_at(inputs)
    return available is not None and available <= decision_at


class PITInputAvailabilityTests(unittest.TestCase):
    def setUp(self):
        self.early = datetime.fromisoformat("2026-06-17T09:00:00+09:00")
        self.late = datetime.fromisoformat("2026-06-17T16:30:00+09:00")
        self.decision = datetime.fromisoformat("2026-06-17T10:00:00+09:00")

    def test_late_joined_input_blocks(self):
        price = {"available_at": self.early, "vintage_verified": True}
        investor = {"available_at": self.late, "vintage_verified": True}
        self.assertLessEqual(price["available_at"], self.decision)  # legacy price-only gate
        self.assertFalse(eligible_for_decision([price, investor], self.decision))
        self.assertTrue(eligible_for_decision([price, investor], self.late))

    def test_late_rolling_window_input_blocks(self):
        rows = [{"available_at": self.early, "vintage_verified": True}] * 19
        rows.append({"available_at": self.late, "vintage_verified": True})
        self.assertFalse(eligible_for_decision(rows, self.decision))

    def test_unverified_vintage_blocks(self):
        self.assertFalse(eligible_for_decision([{"available_at": self.early,
                                                "vintage_verified": False}], self.decision))

    def test_missing_availability_blocks(self):
        self.assertIsNone(feature_available_at([{"vintage_verified": True}]))

    def test_naive_timestamp_blocks(self):
        self.assertIsNone(feature_available_at([{"available_at": self.early.replace(tzinfo=None),
                                                 "vintage_verified": True}]))
        with self.assertRaises(ValueError):
            eligible_for_decision([], self.decision.replace(tzinfo=None))

    def test_empty_inputs_block(self):
        self.assertFalse(eligible_for_decision([], self.decision))


if __name__ == "__main__":
    unittest.main()
