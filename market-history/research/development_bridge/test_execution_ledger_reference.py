from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D
import unittest
from execution_ledger_reference import Fill, account


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.t = datetime(2026, 6, 17, tzinfo=timezone.utc)
        self.buy = Fill('b', self.t, 'BUY', 100, D(10000), D('140.527'), D(0))
        self.sell = Fill('s', self.t + timedelta(minutes=1), 'SELL', 60, D(10100),
                         D('85.159362'), D(909))
        self.mark = dict(mark_at=self.t+timedelta(minutes=2), mark_price=D(9800))

    def test_partial_inventory_counterexample(self):
        r = account([self.buy, self.sell], **self.mark)
        self.assertEqual(r['remaining_qty'], 40)
        self.assertEqual(r['return_on_gross_buys'], D('-0.003134686362'))
        self.assertEqual(r['status'], 'OPEN_MARKED')

    def test_full_exit(self):
        r = account([self.buy, replace(self.sell, qty=100, fee=D('141.93227'), tax=D(1515))])
        self.assertEqual(r['status'], 'CLOSED')
        self.assertEqual(r['remaining_qty'], 0)
        self.assertEqual(r['return_on_gross_buys'], D('0.00820254073'))

    def test_open_requires_mark(self):
        with self.assertRaises(ValueError): account([self.buy, self.sell])

    def test_stale_mark(self):
        with self.assertRaises(ValueError): account([self.buy, self.sell], mark_at=self.t, mark_price=D(9800))

    def test_oversold(self):
        with self.assertRaises(ValueError): account([self.buy, replace(self.sell, qty=101)])

    def test_duplicate(self):
        with self.assertRaises(ValueError): account([self.buy, self.buy], **self.mark)

    def test_out_of_order(self):
        with self.assertRaises(ValueError): account([self.buy, replace(self.sell, at=self.t-timedelta(seconds=1))], **self.mark)

    def test_invalid_fee_and_empty(self):
        with self.assertRaises(ValueError): account([replace(self.buy, fee=D('NaN'))], **self.mark)
        with self.assertRaises(ValueError): account([])

    def test_reject_fractional_shares(self):
        with self.assertRaises(ValueError): account([replace(self.buy, qty=1.5)], **self.mark)
