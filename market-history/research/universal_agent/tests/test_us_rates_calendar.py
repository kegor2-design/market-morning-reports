import unittest
from datetime import date

from universal_agent.us_rates_calendar import expected_observations, publication_metadata


class USRatesCalendarTests(unittest.TestCase):
    def test_both_apis_reject_unsupported_and_unhashable_series(self):
        class UnhashableSeries(str):
            __hash__ = None

        for series in ('UNKNOWN', None, 2, b'UST_2Y', ['UST_2Y'],
                       {'series': 'UST_2Y'}, {'UST_2Y'}, UnhashableSeries('UST_2Y')):
            with self.subTest(api='expected_observations', series=series):
                with self.assertRaises(ValueError):
                    expected_observations('2018-05-01', '2018-05-31', series)
            with self.subTest(api='publication_metadata', series=series):
                with self.assertRaises(ValueError):
                    publication_metadata(series)

    def test_both_bounds_require_canonical_dates(self):
        invalid_bounds = (
            '20180528', '2018-W22-1', '2018-5-28', '2018-05-1',
            ' 2018-05-28', '2018-05-28\n', '２０１８-０５-２８',
            '2018-02-29', '2018-04-31', None, True, False, 20180528,
            b'2018-05-28', date(2018, 5, 28),
        )
        for bound in invalid_bounds:
            for argument, start, end in (
                ('start', bound, '2018-05-31'),
                ('end', '2018-05-01', bound),
            ):
                with self.subTest(argument=argument, bound=bound):
                    with self.assertRaises(ValueError):
                        expected_observations(start, end, 'UST_2Y')

    def test_memorial_day_excluded_but_adjacent_observations_kept(self):
        for series in ('UST_2Y', 'UST_10Y', 'NYFED_SOFR'):
            dates, closed = expected_observations('2018-05-01', '2018-05-31', series)
            self.assertEqual(closed, ['2018-05-28'])
            self.assertIn('2018-05-25', dates)
            self.assertIn('2018-05-29', dates)
            self.assertEqual(len(dates), 22)

    def test_other_holidays_and_years_are_reviewed(self):
        _, closed_2018 = expected_observations('2018-07-02', '2018-07-31', 'NYFED_SOFR')
        _, closed_2019 = expected_observations('2019-05-01', '2019-05-31', 'UST_2Y')
        self.assertEqual(closed_2018, ['2018-07-04'])
        self.assertEqual(closed_2019, ['2019-05-27'])
        with self.assertRaisesRegex(ValueError, 'No reviewed'):
            expected_observations('2020-05-01', '2020-05-31', 'NYFED_SOFR')

    def test_sofr_publication_lag_is_separate_from_observation(self):
        self.assertEqual(publication_metadata('NYFED_SOFR')['publication_lag'],
                         'next_business_day')
        self.assertIsNone(publication_metadata('NYFED_SOFR')['first_accessible_at'])


if __name__ == '__main__':
    unittest.main()
