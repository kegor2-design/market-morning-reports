import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D
from cohort_reference import Intent, evaluate
from execution_ledger_reference import Fill

T = datetime(2026, 1, 5, 0, tzinfo=timezone.utc)
END = T + timedelta(minutes=5)
B = Fill('b', T, 'BUY', 100, D('100'), D('10'), D('0'))
S = Fill('s', END, 'SELL', 60, D('101'), D('6'), D('12'))
A = Intent('a', T, 100, D('100'), (B, S), 'FILLED', END, D('98'))
N = Intent('n', T, 100, D('100'), (), 'NO_FILL')


class CohortTests(unittest.TestCase):
    def test_residual_and_no_fill(self):
        r = evaluate([A, N], cutoff=END)
        self.assertEqual(r['net_marked_pnl'], D('-48'))
        self.assertEqual(r['pnl_per_intended_notional'], D('-0.0024'))
        self.assertEqual(r['pnl_per_executed_buy_notional'], D('-0.0048'))
        self.assertEqual(r['residual_inventory_value'], D('3920'))
        self.assertEqual((r['no_fill'], r['open_marked']), (1, 1))
        self.assertIsNone(r['portfolio_return'])

    def test_all_no_fill(self):
        r = evaluate([N], cutoff=END)
        self.assertIsNone(r['pnl_per_executed_buy_notional'])
        self.assertEqual(r['net_marked_pnl'], 0)

    def test_partial(self):
        a = replace(A, requested_qty=200, terminal_status='PARTIAL')
        self.assertEqual(evaluate([a], cutoff=END)['partial_entry'], 1)

    def test_duplicate_order(self):
        with self.assertRaises(ValueError): evaluate([A, A], cutoff=END)

    def test_duplicate_fill(self):
        with self.assertRaises(ValueError): evaluate([A, replace(A, order_id='other')], cutoff=END)

    def test_missing_mark(self):
        with self.assertRaises(ValueError): evaluate([replace(A, mark_at=None, mark_price=None)], cutoff=END)

    def test_future_fill(self):
        with self.assertRaises(ValueError): evaluate([A], cutoff=T)

    def test_unresolved_intent(self):
        with self.assertRaises(ValueError): evaluate([replace(N, terminal_status='PARTIAL')], cutoff=END)

    def test_quantity_mismatch(self):
        with self.assertRaises(ValueError): evaluate([replace(A, requested_qty=90)], cutoff=END)

    def test_wrong_mark_time(self):
        with self.assertRaises(ValueError): evaluate([replace(A, mark_at=END+timedelta(seconds=1))], cutoff=END)

    def test_closed(self):
        s = replace(S, qty=100)
        a = replace(A, fills=(B,s), mark_at=None, mark_price=None)
        self.assertEqual(evaluate([a], cutoff=END)['closed'], 1)


if __name__ == '__main__':
    unittest.main()
