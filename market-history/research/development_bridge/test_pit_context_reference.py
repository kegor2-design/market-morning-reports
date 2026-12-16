import unittest
from dataclasses import replace
from datetime import date, datetime, timedelta
from pit_context_reference import Observation, PITBlocked, build_context


class ContextTests(unittest.TestCase):
    def setUp(self):
        self.sessions = tuple(date(2026, 6, 1) + timedelta(days=i) for i in range(30)
                              if (date(2026, 6, 1) + timedelta(days=i)).weekday() < 5)[-20:]
        self.day = self.sessions[-1]
        self.decision = datetime.fromisoformat(f"{self.day}T17:00:00+09:00")
        self.rows = []
        def add(src, day, vals):
            self.rows.append(Observation(src, "000001", day,
                datetime.fromisoformat(f"{day}T16:00:00+09:00"), f"{src}-{day}-v1", True, vals))
        for i, day in enumerate(self.sessions):
            add("price", day, {"close": 100+i, "volume": 100+i})
        for day in self.sessions[-5:]:
            add("investor", day, {"foreign_net_qty": 2, "institution_net_qty": -1})
        add("credit", self.day, {"credit_balance_rate": 3})
        add("short", self.day, {"short_ratio": 4})

    def build(self, **kwargs):
        args = dict(symbol="000001", sessions=self.sessions, context_date=self.day,
                    decision_at=self.decision, session_calendar_verified=True,
                    version_history_verified=True)
        args.update(kwargs)
        return build_context(self.rows, **args)

    def test_baseline_six_features_and_lineage(self):
        r = self.build()
        self.assertAlmostEqual(r['features']['ret_1d'], 119/118-1)
        self.assertAlmostEqual(r['features']['volume_ratio_20d'], 119/109.5)
        self.assertEqual(r['features']['foreign_net_qty_5d'], 10)
        self.assertEqual(r['features']['institution_net_qty_5d'], -5)
        self.assertEqual(r['features']['credit_balance_rate'], 3)
        self.assertEqual(r['features']['short_ratio'], 4)
        self.assertEqual(len(r['lineage']), 27)
        self.assertLessEqual(r['available_at'], self.decision)

    def test_future_revision_does_not_leak(self):
        original = self.rows[-2]
        self.rows.append(replace(original, available_at=self.decision+timedelta(hours=1),
                                 version_id='credit-v2', values={'credit_balance_rate': 99}))
        self.assertEqual(self.build()['features']['credit_balance_rate'], 3)
        self.assertEqual(self.build(decision_at=self.decision+timedelta(hours=1))['features']['credit_balance_rate'], 99)

    def test_late_rolling_input_blocks(self):
        self.rows[0] = replace(self.rows[0], available_at=self.decision+timedelta(seconds=1))
        with self.assertRaisesRegex(PITBlocked, 'missing as-of'): self.build()

    def test_late_flow_blocks(self):
        self.rows[-3] = replace(self.rows[-3], available_at=self.decision+timedelta(seconds=1))
        with self.assertRaises(PITBlocked): self.build()

    def test_missing_session_blocks(self):
        del self.rows[3]
        with self.assertRaises(PITBlocked): self.build()

    def test_unknown_vintage_blocks(self):
        self.rows[-1] = replace(self.rows[-1], vintage_verified=False)
        with self.assertRaisesRegex(PITBlocked, 'unverified version'): self.build()

    def test_ambiguous_version_blocks(self):
        self.rows.append(replace(self.rows[-1], version_id='conflict'))
        with self.assertRaisesRegex(PITBlocked, 'ambiguous'): self.build()

    def test_unknown_time_blocks(self):
        self.rows[-1] = replace(self.rows[-1], available_at=self.decision.replace(tzinfo=None))
        with self.assertRaisesRegex(PITBlocked, 'unknown time'): self.build()

    def test_missing_flow_not_zero(self):
        self.rows[-3] = replace(self.rows[-3], values={'foreign_net_qty': 2})
        with self.assertRaisesRegex(PITBlocked, 'invalid investor'): self.build()

    def test_calendar_and_version_gates(self):
        for flag in ('session_calendar_verified','version_history_verified'):
            with self.assertRaises(PITBlocked): self.build(**{flag: False})

    def test_other_symbol_cannot_fill_missing(self):
        self.rows[-1] = replace(self.rows[-1], symbol='000002')
        with self.assertRaises(PITBlocked): self.build()

    def test_future_context_blocks(self):
        with self.assertRaisesRegex(PITBlocked, 'future context'): self.build(decision_at=self.decision-timedelta(days=1))


if __name__ == '__main__': unittest.main()
