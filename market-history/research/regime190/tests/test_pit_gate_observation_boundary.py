import sys
import unittest
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from regime190.historical_evaluation import pit_gate


def verified_feature():
    return {
        'pit_status': 'PIT_VERIFIED',
        'source_id': 'boundary-fixture',
        'observation_date': '2020-01-01',
        'observed_at': '2020-01-01T15:30:00+09:00',
        'published_at': '2020-01-01T16:00:00+09:00',
        'available_at': '2020-01-01T16:01:00+09:00',
        'decision_at': '2020-01-02T09:00:00+09:00',
        'vintage_id': 'v1',
        'universe_snapshot_id': 'u1',
        'lineage_sha256': 'a' * 64,
        'calculation_sha256': 'b' * 64,
        'historical_membership_verified': True,
        'delisted_included': True,
        'revision_asof_verified': True,
        'security_price': False,
    }


class PitGateObservationBoundaryTests(unittest.TestCase):
    def test_observation_date_may_equal_observed_calendar_date(self):
        pit_gate([verified_feature()])

    def test_prior_observation_date_is_allowed(self):
        item = verified_feature()
        item['observation_date'] = '2019-12-31'
        pit_gate([item])

    def test_future_observation_date_is_blocked(self):
        item = verified_feature()
        item['observation_date'] = '2020-01-02'
        with self.assertRaisesRegex(ValueError, 'look-ahead observation date'):
            pit_gate([item])

    def test_observation_date_must_be_an_iso_calendar_date(self):
        item = verified_feature()
        item['observation_date'] = '2020-01-01T00:00:00'
        with self.assertRaisesRegex(ValueError, 'invalid observation date'):
            pit_gate([item])

    def test_actual_availability_after_decision_remains_blocked(self):
        item = verified_feature()
        item['available_at'] = '2020-01-02T09:00:00.000001+09:00'
        with self.assertRaisesRegex(ValueError, 'look-ahead timestamp'):
            pit_gate([item])


if __name__ == '__main__':
    unittest.main()
